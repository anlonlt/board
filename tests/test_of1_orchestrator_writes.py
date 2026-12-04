"""OF1: the orchestrator's commands do not fail.

Orchestrator 6, 2026-12-04, hit about 15 failed commands in 25 minutes; the owner: "you're hitting way too many command
failures. That is a huge problem". Three causes, each a test here:
  1. its own fields on a part's post (a loop decision, a claim, a hold) went as `artifact post`: the post's whole delta,
     pinned to the version its local copy last saw, minutes old while 18 parts write their posts: refused 6 times.
     Now: one fresh read and, right after it, an `update` of only its own fields pinned to the version that read names;
  2. a bare `kit.py loop <post>` recorded a new loop (4 false loops): now a bare call reads and writes nothing;
  3. hook refusals met by trial: the orchestrator's resume opens with the hooks' limits in one line.

Every ArtifactData call goes through the real guard and the real hook dispatcher, against the fake Artifact of BW1's
tests (it refuses with the live tool's words).

Run via: python3 -m unittest tests.test_of1_orchestrator_writes -v
"""
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack, redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_handoff import ROOT, TOKEN, kit  # noqa: E402
import test_bw1_role_writes as tbw  # noqa: E402
import test_cl91_no_sync_layer as t91  # noqa: E402

PRE, PID, URL = t91.PRE, t91.PID, t91.URL
sys.path.insert(0, str(ROOT / "kit" / "hooks"))
import kit_loop  # noqa: E402

ME = {"orchestrator": "session_orch7", "orchestrator_name": "orchestrator 7", "orchestrator_device": "web"}
PART_FIELDS = {"subtasks": [{"title": "1", "status": "done"}], "bars": ["3 of 3 the part's measure"],
               "checkpoint": {"branch": "x", "sha": "abc"}}


class Artifact(tbw.LiveArtifact):
    """BW1's live-refusing Artifact, with the `in` filter and the `batch` a claim of several posts uses."""

    def call(self, ti):
        if ti["action"] == "query":
            wh = (ti.get("query") or {}).get("where") or []
            if any(op == "in" for _, op, _ in wh):
                items = [(k.rsplit("/", 1)[1], v, d) for k, (v, d) in sorted(self.docs.items())
                         if k.rsplit("/", 1)[0] == ti["collection"] and all(d.get(f) in val for f, op, val in wh)]
                files = []
                for did, v, d in items:
                    p = Path(ti["out_dir"]) / ti["collection"] / (did + ".json")
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(json.dumps(d))
                    files.append({"id": did, "path": str(p), "version": v})
                return {"db_read": {"op": "query", "collection": ti["collection"], "saved": {"files": files},
                                    "docs": [{"id": d, "version": v} for d, v, _ in items]}}
        if ti["action"] == "batch":
            for w in ti["writes"]:                    # all or nothing
                cur = self.docs.get("%s/%s" % (w["collection"], w["doc_id"]), (0, None))[0]
                if cur and w.get("if_version") != cur:
                    raise t91.Refused(tbw.LIVE_REFUSAL % (w.get("if_version") or 0, cur))
            res = []
            for w in ti["writes"]:
                data = json.loads(Path(w["file_path"]).read_text())
                res.append({"doc_id": w["doc_id"], "version": self.write(w["collection"], w["doc_id"], data, merge=w["op"] == "update")})
            return {"db_batch": {"committed": True, "results": res}}
        return super().call(ti)


def version_of(reply, did):
    for d in (reply.get("db_read") or {}).get("docs") or []:
        if d["id"] == did:
            return d["version"]
    return None


class Orch(tbw.Role):
    """The orchestrator's session: makes the printed read, then the printed write with the version that read named."""

    def pair(self, calls, between=None):
        reads = [c for c in calls if c["action"] in ("get", "query")]
        writes = [c for c in calls if c["action"] in ("update", "batch")]
        self.case.assertEqual((len(reads) >= 1, len(writes)), (True, 1), calls)
        versions = {}
        for c in reads:
            with self:
                rep = self.live.call(c)
                tbw.hook("PostToolUse", c, rep, self.proj)
            self.calls.append(c)
            for d in rep["db_read"]["docs"]:
                versions[d["id"]] = d["version"]
        if between:
            between()
        w = json.loads(json.dumps(writes[0]))
        for x in ([w] if w["action"] == "update" else w["writes"]):
            self.case.assertEqual(x["if_version"], kit.OF1_PIN % x["doc_id"])      # the one value it fills in
            x["if_version"] = versions[x["doc_id"]]
        return self.make(w), w


class OrchestratorWrites(tbw.RoleWrites):
    """Reuses BW1's set-up (a local board per role, one shared Artifact); BW1's own tests are not run again here."""

    def setUp(self):
        super().setUp()
        self.live = Artifact()
        os.environ["KIT_SESSION_ID"] = ME["orchestrator"]
        self.addCleanup(lambda: os.environ.pop("KIT_SESSION_ID", None))

    def orch(self, post=tbw.POST):
        r = Orch(self, "orch", self.live)
        r.local("posts", PID, dict(post, updated_at="2026-11-01T00:00:00Z"))
        return r

    def live_post(self, pid=PID):
        return self.live.docs[PRE + "posts/" + pid][1]

    def part_writes(self, pid=PID, **fields):
        self.live.write(PRE + "posts", pid, dict(PART_FIELDS, **fields), merge=True)

    def decide(self, o, decision="continue"):
        with o, mock.patch.object(kit, "orchestrator_here", return_value=dict(ME)):
            r = kit.loop_decide(PID, decision, note="carry on", url=o.url, token=TOKEN)
        self.assertTrue(r.get("ok"), r)
        return r

    # ---- I1: a loop decision lands at the first try though the part wrote its post since the orchestrator's read
    def test_I1_loop_decision_lands_after_a_part_wrote_since_the_last_read(self):
        post = dict(tbw.POST, loop={"kind": "same call", "why": "a poll", "decision": "pending"})
        o = self.orch(post)
        self.started(o, post=post)                                                   # the orchestrator read: v1
        self.part_writes(); self.part_writes(status="in progress: piece 2")          # the part, twice: v3
        r = self.decide(o)
        self.assertIn("if_version", r["post_calls"])
        ok, w = o.pair(json.loads("[%s]" % ",".join(re.findall(r"`ArtifactData` (\{.*\})", r["post_calls"]))))
        self.assertTrue(ok, "the orchestrator's decision was refused")
        self.assertEqual(w["if_version"], 3)
        live = self.live_post()
        self.assertEqual(live["loop"]["decision"], "continue")
        for k, v in PART_FIELDS.items():
            self.assertEqual(live[k], v, k)                                          # the part's fields stand
        self.assertEqual(live["status"], "in progress: piece 2")
        sent = json.loads(Path(w["file_path"]).read_text())
        self.assertEqual(sorted(sent), ["loop"])                                     # only its own field went
        self.assertEqual([c["action"] for c in o.calls if c["action"] in ("set", "update", "batch")], ["update"])

    def test_stress_I1_the_old_whole_post_write_would_have_been_refused_and_overwritten(self):
        """The same race through a part-style `artifact post` of the orchestrator's copy: the pin is stale (refused),
        and its delta would carry fields the orchestrator never meant to write. The narrow pair is what avoids both."""
        post = dict(tbw.POST, loop={"kind": "same call", "why": "a poll", "decision": "pending"})
        o = self.orch(post)
        self.started(o, post=post)
        self.part_writes(status="the part's own status")
        r = self.decide(o)
        calls = json.loads("[%s]" % ",".join(re.findall(r"`ArtifactData` (\{.*\})", r["post_calls"])))
        self.assertEqual([c["action"] for c in calls], ["get", "update"], r["post_calls"])
        self.assertNotIn("status", json.loads(Path(calls[1]["file_path"]).read_text()))
        txt, ok, calls2 = o.post()                                                   # the old path: whole delta, old pin
        self.assertEqual(ok, [False], txt)
        self.assertEqual(self.live_post()["status"], "the part's own status")

    # ---- I2: a claim of several posts, and a hold: one read, one write, only the orchestrator's fields
    def test_I2_claim_of_several_posts_and_a_hold_land_without_touching_the_parts(self):
        pids = [PID, PID + "-b", PID + "-c"]
        o = self.orch()
        for i, pid in enumerate(pids):
            p = dict(tbw.POST, created_at="2026-12-04T0%d:00:00Z" % i, title="step %d" % i)
            self.live.write(PRE + "posts", pid, p)
            o.local("posts", pid, dict(p, updated_at="2026-11-01T00:00:00Z"))
        o.read()
        for pid in pids:
            self.part_writes(pid)                                                    # each part wrote since
        with o, mock.patch.object(kit, "orchestrator_here", return_value=dict(ME)):
            r = kit.claim_many(pids, url=o.url, token=TOKEN)
        calls = json.loads("[%s]" % ",".join(re.findall(r"`ArtifactData` (\{.*\})", r["post_calls"])))
        self.assertEqual([c["action"] for c in calls], ["query", "batch"], r["post_calls"])
        ok, w = o.pair(calls)
        self.assertTrue(ok)
        for pid in pids:
            live = self.live_post(pid)
            self.assertEqual((live["orchestrator"], live["subtasks"]), (ME["orchestrator"], PART_FIELDS["subtasks"]))
        with o:
            r = kit.hold(PID, why="waits for BW2 to land first", url=o.url, token=TOKEN)
        self.part_writes(status="in progress")                                       # the part again
        ok, w = o.pair(json.loads("[%s]" % ",".join(re.findall(r"`ArtifactData` (\{.*\})", r["post_calls"]))))
        self.assertTrue(ok)
        live = self.live_post()
        self.assertEqual((live["held"]["why"], live["bars"]), ("waits for BW2 to land first", PART_FIELDS["bars"]))
        self.assertEqual(sorted(json.loads(Path(w["file_path"]).read_text())), ["held", "held_prev_status", "status"])

    def test_stress_I2_release_deletes_only_its_own_fields(self):
        o = self.orch()
        self.started(o)
        with o:
            r = kit.hold(PID, why="waits for BW2 to land first", url=o.url, token=TOKEN)
        o.pair(json.loads("[%s]" % ",".join(re.findall(r"`ArtifactData` (\{.*\})", r["post_calls"]))))
        self.part_writes()
        with o:
            r = kit.hold(PID, release=True, url=o.url, token=TOKEN)
        ok, w = o.pair(json.loads("[%s]" % ",".join(re.findall(r"`ArtifactData` (\{.*\})", r["post_calls"]))))
        self.assertTrue(ok)
        live = self.live_post()
        self.assertNotIn("held", live)
        self.assertEqual(live["checkpoint"], PART_FIELDS["checkpoint"])

    # ---- I5 [outside]: a part writes between the printed read and write: refused once, the same pair lands
    def test_I5_a_write_between_the_read_and_the_write_is_refused_once_and_the_same_pair_lands(self):
        post = dict(tbw.POST, loop={"kind": "cycle", "why": "x", "decision": "pending"})
        o = self.orch(post)
        self.started(o, post=post)
        r = self.decide(o, "wait")
        calls = json.loads("[%s]" % ",".join(re.findall(r"`ArtifactData` (\{.*\})", r["post_calls"])))
        ok, _ = o.pair(calls, between=lambda: self.part_writes())
        self.assertFalse(ok)
        self.assertIn("same read and write again", r["post_calls"])
        ok, _ = o.pair(calls)                                                        # the same pair again
        self.assertTrue(ok)
        self.assertEqual((self.live_post()["loop"]["decision"], self.live_post()["bars"]), ("wait", PART_FIELDS["bars"]))

    # ---- I6 [goal]: LG1's real post from the board's git copy
    def test_I6_goal_real_lg1_post_replayed(self):
        rid = "lg1-any-loop-is-caught-measured-on-the-real"
        g = subprocess.run(["git", "show", "origin/board-mirror:board/posts/%s.json" % rid], cwd=str(ROOT),
                           capture_output=True, text=True)
        if g.returncode:
            self.skipTest("no board git copy here (origin/board-mirror)")
        real = json.loads(g.stdout)
        real["loop"] = dict(real["loop"], decision="pending")
        o = self.orch(real)
        self.started(o, post=real)
        for _ in range(12):                                                          # the part's minute-by-minute writes
            self.live.write(PRE + "posts", PID, {"checkpoint": {"branch": "lg1", "at": kit._now_z()}}, merge=True)
        r = self.decide(o)
        ok, w = o.pair(json.loads("[%s]" % ",".join(re.findall(r"`ArtifactData` (\{.*\})", r["post_calls"]))))
        self.assertTrue(ok)
        live = self.live_post()
        self.assertEqual(live["loop"]["decision"], "continue")
        self.assertEqual(live["loop"]["evidence"], real["loop"]["evidence"])
        for k in ("intent", "bars", "body", "verdict", "real_project"):
            self.assertEqual(live.get(k), real.get(k), k)


for _n in [n for n in dir(tbw.RoleWrites) if n.startswith("test")]:
    setattr(OrchestratorWrites, _n, None)            # BW1's own tests run in their own file


class BareLoop(unittest.TestCase):
    """I3: `kit.py loop <post>` alone reads; recording needs --kind (or --decide)."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", str(self.tmp)]))

    def run_cli(self, *argv):
        buf = io.StringIO()
        with redirect_stdout(buf), \
                mock.patch.object(kit, "loop_report", side_effect=AssertionError("a bare call recorded a loop")) as rep, \
                mock.patch.object(kit, "_owner_write", side_effect=AssertionError("a bare call wrote")), \
                mock.patch.object(kit, "_board_request", return_value={"exists": True, "data": {"title": "t"}}), \
                mock.patch.object(kit, "ROOT", str(self.tmp)):
            rc = kit.main(["loop", *argv])
        return rc, buf.getvalue(), rep

    def test_I3_a_bare_loop_call_writes_nothing(self):
        rc, out, _ = self.run_cli(PID)
        self.assertEqual(rc, 0, out)
        self.assertIn("Nothing written", out)
        self.assertFalse((self.tmp / ".kit" / "run" / "redo").exists())

    def test_stress_I3_a_bare_call_where_the_hook_found_a_loop_still_writes_nothing_and_names_kind(self):
        d = self.tmp / ".kit" / "run" / "loop"
        d.mkdir(parents=True)
        (d / ("post-%s.json" % PID)).write_text(json.dumps({"kind": "same call", "why": "a poll", "evidence": ["a"]}))
        rc, out, _ = self.run_cli(PID)
        self.assertEqual(rc, 0, out)
        self.assertIn('--kind "same call"', out)
        with mock.patch.object(kit, "loop_report", return_value={"ok": True, "post": PID, "loop": {}}) as rep, \
                redirect_stdout(io.StringIO()):
            kit.main(["loop", PID, "--kind", "same call", "--no-push"])
        self.assertEqual(rep.call_count, 1)                                          # --kind still records

    def test_stress_I3_the_hook_names_kind_and_a_bare_call_never_lifts_the_stop(self):
        det = {"kind": "same call", "why": "a poll"}
        self.assertIn('--kind "same call"', kit_loop.stop_line(PID, det))
        root = self.tmp
        st = kit_loop.state_path(str(root), {"session_id": "s1"})
        os.makedirs(os.path.dirname(st), exist_ok=True)
        Path(st).write_text(json.dumps({"stopped": True, "found": dict(det, post=PID), "calls": []}))
        for cmd, stopped in (("python3 -I .kit/kit.py loop %s" % PID, True),
                             ('python3 -I .kit/kit.py loop %s --kind "same call"' % PID, False)):
            kit_loop.on_post(str(root), {"session_id": "s1", "tool_name": "Bash", "tool_input": {"command": cmd},
                                         "tool_response": {"stdout": "ok", "exit_code": 0}}, "PostToolUse")
            self.assertEqual(json.loads(Path(st).read_text()).get("stopped"), stopped, cmd)
        Path(st).write_text(json.dumps({"stopped": True, "found": dict(det, post=PID), "calls": []}))
        self.assertIn('--kind "same call"', kit_loop.on_pre(str(root), {"session_id": "s1", "tool_name": "Edit",
                                                                        "tool_input": {"file_path": "x"}}))


class LimitsLine(unittest.TestCase):
    """I4: the orchestrator's resume opens with the hooks' limits, before its first command."""

    def resume(self):
        d = tempfile.mkdtemp()
        self.addCleanup(lambda: subprocess.run(["rm", "-rf", d]))
        return kit.resume_role(d + "/m", "orchestrator", db_path=d + "/x.db", cli="web", session="s-test").splitlines()

    def test_I4_the_limits_line_comes_before_the_first_command(self):
        lines = self.resume()
        i = next(n for n, l in enumerate(lines) if l.startswith("Hook limits"))
        first_cmd = next((n for n, l in enumerate(lines) if "python3 -I .kit/" in l), len(lines))
        self.assertLess(i, first_cmd)
        self.assertEqual(i, 0)
        for words in ("never piped", "200 characters", "`out_dir`", "a `where` or a `limit`", "alone only reads"):
            self.assertIn(words, lines[i])

    def test_stress_I4_each_limit_named_is_the_one_its_hook_enforces(self):
        import kit_say_it_once
        import kit_config
        line = self.resume()[0]
        self.assertIn("%d characters" % kit_say_it_once.MESSAGE_CEILING, line)
        with mock.patch.dict(os.environ, {"KIT_ARTIFACT_URL": URL, "KIT_ARTIFACT_PREFIX": PRE}):
            why = kit_config.read_refusal({"action": "get", "url": URL, "collection": PRE + "posts", "doc_id": "y"})
        self.assertIn("out_dir", str(why))
        brief = (ROOT / "kit" / "hooks" / "kit_brief_guard.py").read_text()
        self.assertIn("never cut by head, tail, grep or a redirect", brief)
        self.assertEqual(len([l for l in self.resume() if l.startswith("Hook limits")]), 1)   # one line, once


if __name__ == "__main__":
    unittest.main()
