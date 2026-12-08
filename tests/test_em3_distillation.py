"""EM3: distillation runs by itself: clustering at every session end, routing by a subagent when repeats appear.

The owner, 2026-12-02: "the owner never has to ask 'why isn't this enforced'". Three layers: clustering at every session
end (a script, no model call), routing by the orchestrator's kit-route agent only when the counter says so, the check
written by the owning part.

- I1  a new entry on a theme that already has an open entry (a repeat) makes a routing due at once
- I2  one or two plain one-offs after a recent routing are not due; five are; one, 24 h after the last routing, is
- I3  a new owner rule with no check is due at once; routed onto a live step it is pending, never enforced (EM1)
- I4  a theme owned by a live step or enforced by a proved check is never routed to a second step
- I5  the owner: the live step that names the theme (title/task) and that its rows name; else one proposed step
- I6  the session end runs it: end_session.py commits the log alone, the Stop hook writes it, a broken ledger fails neither
- I8  [goal] the real ledger of 2026-12-02 02:37 and the board's real posts as they stood: stale board copy and the port
      8765 leak each end on one live owning step with a pending design (its check required), by cluster and route only;
      then one more non-repeat entry starts no routing

Run via: python3 -m unittest tests.test_em3_distillation -v
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
_s = importlib.util.spec_from_file_location("ledger_em3", str(ROOT / "kit" / "ledger.py"))
led = importlib.util.module_from_spec(_s)
_s.loader.exec_module(led)
sys.path.insert(0, str(ROOT / "scripts"))
import kit  # noqa: E402

HOUR = 3600.0


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def step(now, title, task="", part="", complete=False, age_h=1):
    return {"complete": complete, "active_at": iso(now - age_h * HOUR), "branch": "", "title": title, "task": task,
            "part": part}


class Mem(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.m = os.path.join(self.t.name, "memory")
        os.makedirs(self.m)
        self.now = time.time()

    def fix(self, theme, summary, source):
        r = led.record_fix(self.m, theme, summary, source)
        self.assertTrue(r.get("ok"), r)
        return r["entry"]["id"]

    def obs(self, summary, theme=""):
        r = led.observe(self.m, summary, theme=theme)
        self.assertTrue(r.get("ok"), r)
        return r["entry"]["id"]

    def baseline(self, at=None):
        """The first clustering, then a routing row, `at` (default: now)."""
        led.cluster(self.m, now=self.now)
        led.mark_routed(self.m, {"entries": [], "themes": []}, at=iso(at if at is not None else self.now))

    def due(self, now=None):
        return led.cluster(self.m, now=now or self.now)["due"]


class I1Repeat(Mem):
    def test_I1_a_second_entry_on_an_open_theme_is_due_at_once(self):
        self.fix("lost write", "a write to the board was lost when two sessions saved", "A")
        self.baseline()
        self.assertEqual(self.due(), "")
        second = self.fix("lost write", "a write lost again on save", "B")
        led.cluster(self.m, now=self.now)
        c = led.routing_counter(self.m, now=self.now)
        self.assertEqual(c["repeats"], [second])
        self.assertIn("1 repeat", c["due"])

    def test_stress_I1_an_unthemed_entry_matching_a_theme_is_filed_under_it_and_is_a_repeat(self):
        self.fix("stale board copy", "the post on the board is a stale copy of the local board", "A")
        self.baseline()
        o = self.obs("Done read a stale copy of the board post: the board copy was older than the local one")
        led.cluster(self.m, now=self.now)
        c = led.routing_counter(self.m, now=self.now)
        self.assertEqual(c["themes"][o], "stale board copy")
        self.assertIn(o, c["repeats"])
        # a theme a young design already covers (a live step owns it) is no repeat
        led.mark_designed(self.m, "stale board copy", "some-step", at=iso(self.now))
        led.mark_routed(self.m, {"entries": [o], "themes": []}, at=iso(self.now))
        self.fix("stale board copy", "stale copy again", "C")
        self.assertEqual(self.due(), "")


class I2Threshold(Mem):
    ONE_OFFS = ["the french dictionary lacks accents in imported words", "a screenshot was taken at the wrong width",
                "harmonize's readme names an old folder", "the clerk answered in the wrong language once",
                "a resume printed a duplicate heading", "the token file had windows line endings"]

    def test_I2_one_or_two_one_offs_are_not_due_five_are_and_one_after_24_h_is(self):
        self.baseline()
        self.obs(self.ONE_OFFS[0])
        self.assertEqual(self.due(), "")
        self.obs(self.ONE_OFFS[1])
        self.assertEqual(self.due(), "")
        for s in self.ONE_OFFS[2:5]:
            self.obs(s)
        self.assertIn("5 new unrouted", self.due())

    def test_stress_I2_one_entry_a_day_after_the_last_routing_is_due_and_clustering_twice_writes_once(self):
        self.baseline(at=self.now - 25 * HOUR)
        self.assertEqual(self.due(), "")                               # nothing new: never due, however old
        self.obs(self.ONE_OFFS[0])
        self.assertIn("24 h", self.due())
        rows = len(led.read_routing(self.m))
        self.assertFalse(led.cluster(self.m, now=self.now)["wrote"])   # a second stop with nothing new writes nothing
        self.assertEqual(len(led.read_routing(self.m)), rows)


class I3OwnerRule(Mem):
    def rule(self, summary, quote, theme, enforced=""):
        es = led.load_entries(self.m)
        es.append(dict(es[0] if es else {}, id="R%d" % (len(es) + 1), kind="rule", status="active", summary=summary,
                       quote=quote, theme=theme, enforced_by=enforced or "open", scope=["project"], design="",
                       design_at="", design_check="", design_breaks="", design_proved="", source="chat"))
        led.save_entries(self.m, es)
        return es[-1]["id"]

    def test_I3_an_unchecked_owner_rule_is_due_at_once_and_routes_to_a_pending_design(self):
        self.obs("seed entry so the ledger exists")
        self.baseline()
        r = self.rule("Always push, never ask the owner whether to push", "Why are you asking me to push?", "always push")
        self.assertIn("owner rule", self.due())
        steps = {"push-step": step(self.now, "Always push: a session never asks the owner whether to push",
                                   "every session pushes its work")}
        plan = led.route_plan(self.m, steps, now=self.now)
        d = next(x for x in plan["themes"] if r in x["ids"])
        self.assertEqual((d["action"], d["post"]), ("route", "push-step"))
        led.mark_routed(self.m, plan, at=iso(self.now))
        mem = [e for e in led.load_entries(self.m) if e["id"] == r]
        st = led.theme_state(mem, steps=steps, now=self.now)
        self.assertEqual(st["state"], "pending")                       # EM1: not handled until its check is proved
        stalled = dict(steps, **{"push-step": step(self.now, "x", age_h=30)})
        self.assertEqual(led.theme_state(mem, steps=stalled, now=self.now + 25 * HOUR)["state"], "open")

    def test_stress_I3_a_rule_with_a_check_is_not_counted(self):
        self.obs("seed entry so the ledger exists")
        self.baseline()
        self.rule("Never hide an error", "Never hide an error", "never hide an error", enforced="test:tests/test_x.py")
        self.assertEqual(led.routing_counter(self.m, now=self.now)["owner_rules"], [])


class I4NeverTwoSteps(Mem):
    def test_I4_a_theme_a_live_step_owns_is_not_routed_to_another(self):
        self.fix("platform leak", "a web rule leaked to the cli", "A")
        self.baseline()
        led.mark_designed(self.m, "platform leak", "owner-step", at=iso(self.now - 30 * HOUR))   # old: open w/o steps
        b = self.fix("platform leak", "an agy rule leaked to the web", "B")
        led.cluster(self.m, now=self.now)
        self.assertIn(b, led.routing_counter(self.m, now=self.now)["repeats"])
        steps = {"owner-step": step(self.now, "Rules per platform"),
                 "better-words": step(self.now, "Platform leak: every platform rule is a row", "platform leak web cli agy")}
        plan = led.route_plan(self.m, steps, now=self.now)
        d = next(x for x in plan["themes"] if x["theme"] == "platform leak")
        self.assertEqual((d["action"], d["post"]), ("owned", "owner-step"))

    def test_stress_I4_routing_twice_gives_one_owner_and_an_enforced_theme_is_left(self):
        self.fix("silent error", "an error was swallowed", "A")
        self.baseline()
        self.fix("silent error", "another error swallowed silently", "B")
        led.cluster(self.m, now=self.now)
        steps = {"errors-step": step(self.now, "Never a silent error", "silent error said")}
        led.mark_routed(self.m, led.route_plan(self.m, steps, now=self.now), at=iso(self.now))
        self.assertEqual(self.due(), "")
        c = led.routing_counter(self.m, now=self.now)
        c.update(due="forced", new=[e["id"] for e in led.load_entries(self.m)])
        again = led.route_plan(self.m, dict(steps, other=step(self.now, "silent error everywhere", "silent error")),
                               now=self.now, counter=c)
        self.assertEqual([(d["action"], d["post"]) for d in again["themes"]], [("owned", "errors-step")])
        es = led.load_entries(self.m)
        for e in es:
            e.update(design_check="test:tests/test_x.py", design_proved="abc main")
        led.save_entries(self.m, es)
        third = led.route_plan(self.m, steps, now=self.now, counter=c)
        self.assertEqual(third["themes"][0]["action"], "enforced")


class I5Owner(Mem):
    def test_I5_the_step_naming_the_theme_wins_else_one_step_is_proposed(self):
        a = self.fix("conflict with the trunk", "merge of main conflicted in the map", "CL92")
        self.baseline()
        self.fix("conflict with the trunk", "the trunk conflicted again on the ledger", "LF1")
        led.cluster(self.m, now=self.now)
        steps = {"cl92-x": step(self.now, "A conflict only in the ledger or the map is merged", "conflict trunk merge",
                                part="CL92"),
                 "ui-step": step(self.now, "The board's header rows on a phone", "tap highlight", part="CL27")}
        plan = led.route_plan(self.m, steps, now=self.now)
        d = plan["themes"][0]
        self.assertEqual((d["action"], d["post"]), ("route", "cl92-x"))
        self.assertIn("named by", d["why"])
        none = led.route_plan(self.m, {"ui-step": steps["ui-step"]}, now=self.now)
        self.assertEqual([x["action"] for x in none["themes"]], ["propose"])        # one step for the theme
        self.assertIn(a, none["themes"][0]["task"])

    def test_stress_I5_many_entries_one_proposal_and_questions_or_demos_own_nothing(self):
        self.fix("token waste", "seven board calls in one turn", "A")
        self.baseline()
        for i in range(6):
            self.fix("token waste", "the same tests ran three times %d" % i, "B%d" % i)
        led.cluster(self.m, now=self.now)
        plan = led.route_plan(self.m, {}, now=self.now)
        self.assertEqual([(x["theme"], x["action"]) for x in plan["themes"]], [("token waste", "propose")])
        posts = {"q-ask": {"part": "", "title": "token waste question", "task": "token waste"},
                 "demo-1": {"part": "D1", "title": "token waste demo", "task": "token waste"},
                 "s1": {"part": "S1", "train": "t", "title": "Token waste is said once", "task": "token waste"}}
        self.assertEqual(sorted(kit._memory.route_steps(posts=posts)), ["s1"])


class I6SessionEnd(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.root = Path(self.t.name) / "p"
        (self.root / ".kit" / "hooks").mkdir(parents=True)
        (self.root / ".board" / "memory").mkdir(parents=True)
        shutil.copy(ROOT / "kit" / "ledger.py", self.root / ".kit" / "ledger.py")
        shutil.copy(ROOT / "kit" / "end_session.py", self.root / ".kit" / "end_session.py")
        shutil.copy(ROOT / "kit" / "test_guard.py", self.root / ".kit" / "test_guard.py")
        # the kit.py end_session calls: its `ledger cluster` on this project's memory (the real kit.py reads the real repo)
        (self.root / ".kit" / "kit.py").write_text(
            "import os, sys\nsys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))\nimport ledger\n"
            "r = ledger.cluster(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '.board', 'memory'))\n"
            "print('cluster: ' + (r['due'] or 'no routing due'))\n")
        led.record_fix(str(self.root / ".board" / "memory"), "lost write", "a write lost", "A")
        (self.root / ".gitignore").write_text("__pycache__/\n")
        for a in (["init", "-q", "-b", "e"], ["add", "-A"], ["-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "s"]):
            subprocess.run(["git", "-C", str(self.root)] + a, check=True, capture_output=True)

    def load(self, path, name):
        spec = importlib.util.spec_from_file_location(name, str(path))
        mod = importlib.util.module_from_spec(spec)
        with mock.patch.dict(os.environ, {"KIT_TEST": "1"}):
            spec.loader.exec_module(mod)
        return mod

    def test_I6_end_session_clusters_and_commits_its_log_alone(self):
        es = self.load(self.root / ".kit" / "end_session.py", "em3_end_session")
        line = es.memory_cluster()
        self.assertIn("cluster:", line)
        log = self.root / ".board" / "memory" / "routing.jsonl"
        self.assertTrue(log.is_file())
        st = subprocess.run(["git", "-C", str(self.root), "status", "--porcelain"], capture_output=True, text=True).stdout
        self.assertEqual(st.strip(), "")                                    # committed: it rides with the push
        msg = subprocess.run(["git", "-C", str(self.root), "log", "-1", "--format=%s", "--name-only"],
                             capture_output=True, text=True).stdout
        self.assertIn("session-end clustering", msg)
        self.assertIn(".board/memory/routing.jsonl", msg)
        self.assertEqual(sorted(msg.strip().splitlines()[2:]),                # its log and its merge rule, nothing else
                         [".board/memory/.gitattributes", ".board/memory/routing.jsonl"])

    def test_stress_I6_the_stop_hook_writes_the_log_and_a_broken_ledger_fails_neither(self):
        hooks = ROOT / "kit" / "hooks"
        sys.path.insert(0, str(hooks))
        stop = self.load(hooks / "save_on_stop.py", "em3_save_on_stop")
        data = {"cwd": str(self.root)}
        with mock.patch.object(stop, "memory_dir", return_value=str(self.root / ".board" / "memory")):
            self.assertEqual(stop.memory_cluster(str(self.root), data), "")
            self.assertTrue((self.root / ".board" / "memory" / "routing.jsonl").is_file())
            (self.root / ".kit" / "ledger.py").write_text("def cluster(md):\n    raise RuntimeError('broken ledger')\n")
            self.assertIn("broken ledger", stop.memory_cluster(str(self.root), data))
            # the clustering's log is one of the files hooks write: the Stop asks no commit for it alone
            self.assertEqual(stop.hook_written(str(self.root), data, " M .board/memory/routing.jsonl"), "")
        es = self.load(self.root / ".kit" / "end_session.py", "em3_end_session_b")
        (self.root / ".kit" / "kit.py").write_text("import sys\nsys.exit('ledger broken')\n")
        self.assertIn("failed", es.memory_cluster())


# ------------------------------------------------------------------- I8: the goal, on the real ledger and board
LEDGER_AT = "0531a5ab"                 # 2026-12-02 02:37: the ledger when EM3 was planned, before the hand routing
REPLAY_T = "2026-12-02T02:40:00Z"


def _git(*args):
    return subprocess.run(["git", "-C", str(ROOT)] + list(args), capture_output=True, text=True)


def real_ledger():
    if _git("cat-file", "-e", LEDGER_AT + "^{commit}").returncode:
        _git("fetch", "-q", "--unshallow", "origin")      # whole history: a partial deepen cuts other commits off
    r = _git("show", LEDGER_AT + ":.board/memory/ledger.md")
    return r.stdout if r.returncode == 0 else None


def real_posts():
    ref = next((x for x in ("origin/board-mirror", "board-mirror") if _git("rev-parse", "-q", "--verify", x).returncode == 0), "")
    if not ref:
        _git("fetch", "-q", "origin", "board-mirror:refs/remotes/origin/board-mirror")
        ref = "origin/board-mirror"
    names = _git("ls-tree", "--name-only", ref + ":board/posts").stdout.split()
    if not names:
        return None
    blob = subprocess.run(["git", "-C", str(ROOT), "cat-file", "--batch"], input="".join(
        "%s:board/posts/%s\n" % (ref, n) for n in names).encode(), capture_output=True).stdout
    posts, i = {}, 0
    for n in names:
        head_end = blob.index(b"\n", i)
        size = int(blob[i:head_end].split()[-1])
        body = blob[head_end + 1: head_end + 1 + size]
        i = head_end + 1 + size + 1
        try:
            d = json.loads(body.decode("utf-8"))
        except ValueError:
            continue
        posts[n[:-5]] = d.get("data", d) if isinstance(d, dict) else {}
    return posts


def steps_as_of(posts, t):
    """The board's steps as they stood at `t`: made by then, live unless done by then (done: completed_at; else a landing
    after its start; else its last update)."""
    out = {}
    for pid, p in posts.items():
        if str(pid).startswith("_") or not p.get("part") or not p.get("train"):
            continue
        c = led._ts(p.get("created_at"))
        s = led._ts(p.get("started_at")) or c
        if c is None or c > t:
            continue
        done = led._ts(p.get("completed_at"))
        if done is None:
            la = led._ts(p.get("landed_at"))
            done = la if (la and s and la > s + 600) else led._ts(p.get("updated_at"))
        complete = done is not None and done <= t
        out[pid] = {"complete": complete, "active_at": iso(t - 600) if (not complete and s and s <= t) else "",
                    "branch": "", "title": str(p.get("title") or ""), "task": str(p.get("task") or ""),
                    "part": str(p.get("part") or "")}
    return out


class I8Goal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.text, cls.posts = real_ledger(), real_posts()

    def setUp(self):
        if not self.text or not self.posts:
            self.skipTest("the real ledger at %s or the board-mirror posts are not reachable from this clone" % LEDGER_AT)
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.m = os.path.join(self.t.name, "memory")
        os.makedirs(self.m)
        with open(os.path.join(self.m, "ledger.md"), "w", encoding="utf-8") as fh:
            fh.write(self.text)
        es = led.load_entries(self.m)
        for e in es:                     # before the orchestrator's hand routing of stale board copy to CL90 (77c71635)
            if led.kind_key(e.get("theme")) == "stale board copy":
                e.update(design="", design_at="", design_check="", design_breaks="", design_proved="")
        led.save_entries(self.m, es)
        self.T = led._ts(REPLAY_T)
        self.steps = steps_as_of(self.posts, self.T)
        led.cluster(self.m, now=self.T - 3 * HOUR)                    # the stops before tonight: the baseline
        led.mark_routed(self.m, {"entries": led.routing_counter(self.m, now=self.T)["repeats"] +
                                 led.routing_counter(self.m, now=self.T)["owner_rules"], "themes": []},
                        at=iso(self.T - 3 * HOUR))
        # tonight: a stale board copy comes back (F78, the real entry of 2026-12-02, filed again here as new), and the
        # m15 suite run leaks a test board onto the real board's port 8765 after CL48's (two fixes a session logs)
        es = led.load_entries(self.m)
        es = [e for e in es if e["id"] != "F78"] + [e for e in es if e["id"] == "F78"]
        self.f78 = next(e for e in es if e["id"] == "F78")
        self.f78["id"] = "F900"
        led.save_entries(self.m, es)
        led.record_fix(self.m, "test board on the real port", "a test run wrote to the real board on port 8765", "CL48")
        led.record_fix(self.m, "test board on the real port",
                       "a test's board server leaked onto port 8765 and outlived the test (m15 suite run)", "M15")
        self.pieces = []

    def route(self):
        sub = lambda pid, piece, status="open", **k: self.pieces.append((pid, piece)) or {"ok": True}   # noqa: E731
        with mock.patch.object(kit._artifact, "_resolve_memory_dir", return_value=self.m), \
                mock.patch.object(kit._guide, "subtask", side_effect=sub), mock.patch.object(kit._board_git, "artifact_here", return_value=False):
            return kit._memory.memory_route(apply=True, steps=self.steps, now=self.T)

    def owners(self, th):
        return {e.get("design") for e in led.load_entries(self.m) if e.get("status") == "active" and (
            led.kind_key(e.get("theme")) == th or led.routing_counter(self.m, now=self.T)["themes"].get(e["id"]) == th)}

    def test_I8_goal_both_repeats_end_on_one_owning_step_by_cluster_and_route_only(self):
        c = led.cluster(self.m, now=self.T)
        self.assertTrue(c["due"], c)                                      # the session end alone says it is due
        self.assertIn("F900", c["repeats"])
        plan = self.route()                                               # what the kit-route agent runs: no design typed
        by = {d["theme"]: d for d in plan["themes"]}
        for th in ("stale board copy", "test board on the real port"):
            self.assertEqual(by[th]["action"], "route", by[th])
            post = by[th]["post"]
            self.assertFalse(self.steps[post]["complete"], post)          # a live step, never a landed one (EM1's I8)
            self.assertEqual(self.owners(th), {post}, th)                  # one owner for the whole theme
            mem = [e for e in led.load_entries(self.m) if e.get("design") == post and (
                led.kind_key(e.get("theme")) == th)]
            st = led.theme_state(mem, steps=self.steps, now=self.T)
            self.assertEqual((st["state"], st["check"]), ("pending", ""))    # its check is still required
            self.assertEqual(sum(1 for p, piece in self.pieces if p == post and th in piece), 1)
        self.assertEqual(by["stale board copy"]["post"], "em2-the-ledger-s-backlog-becomes-checks-dupl")
        self.assertEqual(led.routing_counter(self.m, now=self.T)["due"], "")
        led.observe(self.m, "the french dictionary export lacks accents in three imported words")
        self.assertEqual(led.cluster(self.m, now=self.T + 60)["due"], "")   # one non-repeat entry: no subagent run

    def test_stress_I8_a_third_repeat_after_routing_starts_nothing_and_a_forced_rerun_keeps_one_owner(self):
        led.cluster(self.m, now=self.T)
        first = {d["theme"]: d["post"] for d in self.route()["themes"] if d["action"] == "route"}
        led.record_fix(self.m, "stale board copy", "the post is not on the board yet, again", "LW1")
        led.record_fix(self.m, "test board on the real port", "a third test bound port 8765", "CL52")
        self.assertEqual(led.cluster(self.m, now=self.T + 120)["due"], "")   # owned by a live step: no repeat
        with mock.patch.object(kit._artifact, "_resolve_memory_dir", return_value=self.m):
            again = kit._memory.memory_route(apply=False, steps=self.steps, now=self.T + 180, force=True)
        acts = {d["theme"]: (d["action"], d["post"]) for d in again["themes"]}
        for th in ("stale board copy", "test board on the real port"):
            self.assertEqual(acts.get(th, ("owned", first[th])), ("owned", first[th]))


if __name__ == "__main__":
    unittest.main()
