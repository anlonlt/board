"""CL64: resume sees whether a web part is alive (scripts/kit.py: session_life, sessions_record, web_record,
heartbeat_mins, _train_lines, step_holder, launch --continue). `claude agents` lists only this machine's sessions: in a
cloud container a web part (session_...) is never in it, and resume called every one "not running", the quiet ones
"stalled". Each test is named for an intent case of the step's post."""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import temp_cleanup  # noqa: E402,F401  CL52: the folders this file makes go at exit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load():
    spec = importlib.util.spec_from_file_location("kit_cl64", os.path.join(ROOT, "scripts", "kit.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


kit = load()
LOCAL = {"7314a096-a6a7-5514-97cd-ad4c9fc9d097", "board-b6"}   # what `claude agents` lists in a cloud container: itself


def ago(mins):
    return (datetime.now(timezone.utc) - timedelta(minutes=mins)).strftime("%Y-%m-%dT%H:%M:%SZ")


def step(part, sess, quiet=600, **kw):
    p = {"title": "step %s" % part, "part": part, "train": "t", "status": "in progress", "column": "info",
         "session_id": sess, "created_at": ago(quiet + 60), "updated_at": ago(quiet), "launched_at": ago(quiet + 60)}
    p.update(kw)
    return p


class Base(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.path = os.path.join(self.d, "web-sessions.json")
        self.p = mock.patch.object(kit._board_facts, "web_sessions_path", return_value=self.path)
        self.p.start()
        self.addCleanup(self.p.stop)
        quiet = mock.patch.object(kit._board_facts, "_launch_traces", return_value=None)
        quiet.start()
        self.addCleanup(quiet.stop)

    def record(self, rows, at_mins=0):
        rc, msg = kit._board_facts.sessions_record(json.dumps({"sessions": rows}), now=ago(at_mins))
        self.assertEqual(rc, 0, msg)
        return msg

    def lines(self, posts, alive=LOCAL):
        with mock.patch.object(kit._board_facts, "_step_location_lines", return_value=[]):
            out, _ = kit._board_facts._train_lines(posts, alive)
        return {l.split("`")[1]: l for l in out if l.startswith("- [") and "`" in l}, "\n".join(out)

    def line_of(self, text, pid):
        return next(l for l in text.splitlines() if "`%s`" % pid in l)


class Recorded(Base):
    def test_I1_cloud_container_session_parts_show_their_recorded_bucket(self):
        buckets = ["working", "blocked", "review_ready", "completed", "failed"]
        posts = {"s%d-%s" % (i, b): step("S%d" % i, "session_01AAA%d" % i) for i, b in enumerate(buckets)}
        self.record([{"id": "session_01AAA%d" % i, "status_bucket": b} for i, b in enumerate(buckets)])
        got, text = self.lines(posts)
        for i, b in enumerate(buckets):
            ln = got["s%d-%s" % (i, b)]
            self.assertIn("web session %s at" % b, ln)
            if b == "failed":
                self.assertIn("stalled", ln, "only a failed session is dead")
            else:
                self.assertNotIn("stalled", ln)
                self.assertNotIn("not running", ln)
        self.assertEqual(text.count("relaunch: `python3 -I .kit/kit.py launch"), 1, "only the failed one is relaunched")
        self.assertIn("launch s4-failed --continue", text)

    def test_stress_I1_a_part_missing_from_the_record_or_an_odd_bucket_is_never_dead(self):
        posts = {"a-x": step("A", "session_01MISSING"), "b-x": step("B", "session_01BBB")}
        self.record([{"id": "session_01BBB", "status_bucket": "Review_Ready"},
                     {"id": "session_01ZZZ", "status_bucket": "working"}])
        got, text = self.lines(posts)
        self.assertIn(kit._board_facts.WEB_CHECK, got["a-x"], "not on this page of list_sessions: unknown, not dead")
        self.assertIn("web session review_ready", got["b-x"])
        self.assertNotIn("stalled", text)
        self.assertNotIn("not running", text)


class NoRecord(Base):
    def test_I2_no_record_or_an_old_one_prints_the_check_line(self):
        posts = {"w-x": step("W", "session_01WWW", quiet=900)}
        got, _ = self.lines(posts)
        self.assertIn(kit._board_facts.WEB_CHECK, got["w-x"])
        self.record([{"id": "session_01WWW", "status_bucket": "failed"}], at_mins=kit._board_facts.LIFE_MIN + 5)
        got, _ = self.lines(posts)
        self.assertIn(kit._board_facts.WEB_CHECK, got["w-x"], "a record older than 30 min is not trusted")
        self.assertNotIn("stalled", got["w-x"])

    def test_stress_I2_an_empty_local_list_never_makes_a_web_part_stalled(self):
        posts = {"%s-x" % c: step(c.upper(), "session_01%s" % c.upper(), quiet=q) for c, q in
                 (("a", 31), ("b", 615), ("c", 5000))}
        for alive in (set(), LOCAL):
            _, text = self.lines(posts, alive=alive)
            self.assertNotIn("stalled", text, alive)
            self.assertNotIn("not running", text, alive)
            self.assertEqual(text.count(kit._board_facts.WEB_CHECK), 3)
        self.assertEqual(kit._launch.step_holder("a-x", posts["a-x"], alive=set()).count("list_sessions"), 1)


class Heartbeat(Base):
    def test_I3_a_part_that_wrote_in_the_last_30_min_is_running_whatever_the_record(self):
        posts = {"h-x": step("H", "session_01HHH", heartbeat=ago(5)),
                 "k-x": step("K", "local-uuid-k", checkpoint={"sha": "abc1234", "at": ago(12), "pushed": True})}
        self.record([{"id": "session_01HHH", "status_bucket": "failed"}])
        got, text = self.lines(posts, alive=None)            # agy or a cloud VM: no claude agents to ask
        self.assertIn("wrote 5 min ago", got["h-x"])
        self.assertIn("wrote 12 min ago", got["k-x"], "no list to ask, the part saving: alive")
        got2, _ = self.lines(posts)                          # a cloud container: claude agents lists only itself
        self.assertIn("wrote 5 min ago", got2["h-x"], "a web part's heartbeat counts on the web too")
        self.assertNotIn("relaunch:", text)
        self.assertNotIn("quiet", text, "a part that wrote 5 min ago is not quiet")
        self.assertIn("is on it (wrote", kit._launch.step_holder("h-x", posts["h-x"], alive=set()))

    def test_stress_I3_updated_at_is_no_heartbeat_and_an_old_heartbeat_counts_for_nothing(self):
        posts = {"o-x": step("O", "session_01OOO", quiet=2, heartbeat=ago(kit._board_facts.LIFE_MIN + 1)),
                 "u-x": step("U", "local-uuid-u", quiet=1)}
        self.record([{"id": "session_01OOO", "status_bucket": "failed"}])
        got, _ = self.lines(posts)
        self.assertIn("web session failed", got["o-x"], "the orchestrator's write is not the part's life")
        self.assertIn("(not running)", got["u-x"])
        self.assertIsNone(kit._board_facts.heartbeat_mins({"updated_at": ago(1)}))
        crashed = {"c-x": step("C", "board-c1", checkpoint={"sha": "abc", "at": ago(1), "pushed": True})}
        got, _ = self.lines(crashed, alive={"board-other"})
        self.assertIn("(not running)", got["c-x"], "CL17: claude agents says a local part crashed after its checkpoint")


class Local(Base):
    def test_I4_a_local_claude_cli_part_still_uses_claude_agents(self):
        posts = {"l-x": step("L", "board-l1", quiet=60), "m-x": step("M", "board-m1", quiet=60)}
        got, _ = self.lines(posts, alive={"board-l1"})
        self.assertIn("(running)", got["l-x"])
        self.assertIn("(not running)", got["m-x"])
        self.assertIn("stalled", got["m-x"])

    def test_stress_I4_no_claude_agents_at_all_is_unknown_and_never_stalled(self):
        posts = {"m-x": step("M", "board-m1", quiet=600)}
        got, _ = self.lines(posts, alive=None)
        self.assertIn("(%s)" % kit._board_facts.WEB_CHECK, got["m-x"])
        self.assertNotIn("stalled", got["m-x"])
        self.record([{"id": "session_01XYZ", "status_bucket": "failed"}])   # a web record never speaks for a local id
        got, _ = self.lines(posts, alive={"other"})
        self.assertIn("(not running)", got["m-x"])


class RecordCommand(Base):
    def test_I5_the_record_takes_list_sessions_as_it_printed_it(self):
        for doc in ({"sessions": [{"id": "session_01A", "status_bucket": "working", "title": "CL1"}]},
                    [{"session_id": "session_01A", "status_bucket": "working"}],
                    {"data": [{"id": "session_01A", "status_bucket": "working"}], "has_more": False}):
            os.path.exists(self.path) and os.remove(self.path)
            rc, msg = kit._board_facts.sessions_record(json.dumps(doc))
            self.assertEqual(rc, 0, msg)
            self.assertEqual(kit._board_facts.web_record()["sessions"]["session_01A"]["bucket"], "working")
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "kit.py"), "sessions", "record"],
                           input="{not json", capture_output=True, text=True, cwd=self.d)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("nothing written", r.stdout)

    def test_stress_I5_a_malformed_paste_writes_nothing_and_a_second_page_adds_to_the_first(self):
        for bad in ("", "[]", '{"sessions": "x"}', '[{"id": "cse_1", "status_bucket": "working"}]',
                    '[{"id": "session_01A", "status_bucket": "asleep"}]', "[1, null]"):
            rc, msg = kit._board_facts.sessions_record(bad)
            self.assertEqual(rc, 1, bad)
            self.assertIn("nothing written", msg)
            self.assertFalse(os.path.exists(self.path), bad)
        self.record([{"id": "session_01P1", "status_bucket": "working"}])
        self.record([{"id": "session_01P2", "status_bucket": "failed"}])
        self.assertEqual(set(kit._board_facts.web_record()["sessions"]), {"session_01P1", "session_01P2"})
        self.record([{"id": "session_01P3", "status_bucket": "working"}], at_mins=-1)
        self.record([{"id": "session_01P4", "status_bucket": "working"}], at_mins=-(kit._board_facts.LIFE_MIN + 5))
        with open(self.path) as fh:
            self.assertNotIn("session_01P1", json.load(fh)["sessions"], "an old record is replaced, not grown")


class Continue(Base):
    def launch(self, post):
        f = os.path.join(self.d, "post.json")
        with open(f, "w") as fh:
            json.dump(post, fh)
        with mock.patch.object(kit._board_facts, "_alive_sessions", return_value=set(LOCAL)), \
                mock.patch.object(kit._launch, "_my_person", return_value=("owner", {"owner"})), \
                mock.patch.object(kit._steps, "_launch_text", return_value="prompt"), \
                mock.patch.object(kit._launch, "nothing_to_continue", return_value="STOP-HERE"):
            return kit._launch.launch("c-x", post_file=f, web=False, gate=False, cont=True)

    def test_I6_continue_is_refused_while_the_web_session_is_recorded_working(self):
        self.record([{"id": "session_01CCC", "status_bucket": "working"}])
        r = self.launch(step("C", "session_01CCC"))
        self.assertFalse(r["ok"])
        self.assertIn("is alive (web session working", r["error"])

    def test_stress_I6_a_fresh_heartbeat_refuses_and_a_failed_session_goes_on(self):
        r = self.launch(step("C", "session_01CCC", heartbeat=ago(3)))
        self.assertIn("is alive (wrote 3 min ago", r["error"])
        self.record([{"id": "session_01CCC", "status_bucket": "failed"}])
        r = self.launch(step("C", "session_01CCC"))
        self.assertNotIn("is alive", r.get("error", ""))
        self.assertIn("STOP-HERE", r.get("error", ""), "a dead web part goes on to the continue checks")


class OnTheLiveBoard(Base):
    """I8: the live board of this repo (its git copy, origin/board-mirror), read in a cloud container."""

    def live_posts(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        r = subprocess.run(["git", "-C", ROOT, "archive", "origin/board-mirror"], capture_output=True)
        self.assertEqual(r.returncode, 0, "no git copy of the board here (origin/board-mirror): %s" % r.stderr[:200])
        subprocess.run(["tar", "-x", "-C", d], input=r.stdout, check=True)
        posts, _ = kit._compact._load_board_docs(d)
        return posts

    @staticmethod
    def web_parts(posts):
        return {pid: p for pid, p in posts.items() if isinstance(p, dict) and not pid.startswith("_")
                and str(p.get("session_id") or "").startswith("session_") and "progress" in str(p.get("status") or "")}

    def test_I8_goal_on_the_live_board_no_web_part_is_stalled_from_the_empty_local_list(self):
        """I8 [goal], CU1 I3: the live board as it is, with no web part in progress (every one archived: the healthy
        state) or with several: none is ever said stalled from the empty local list."""
        posts = self.live_posts()
        self.assert_none_stalled(posts, self.web_parts(posts))

    def test_I3_live_board_every_web_part_reopened_none_stalled(self):
        """CU1 I3: the live board grown: every web step it ever ran marked in progress again, none said stalled."""
        posts = self.live_posts()
        ran = [pid for pid, p in posts.items() if isinstance(p, dict) and not pid.startswith("_")
               and str(p.get("session_id") or "").startswith("session_")]
        self.assertGreater(len(ran), 0, "the live board has run web steps")
        for pid in ran:
            posts[pid]["status"] = "in progress"
        web = self.web_parts(posts)
        self.assertEqual(sorted(web), sorted(ran))
        _, text = self.lines(posts)
        self.assertGreater(sum("`%s`" % w in text for w in web), 0, "resume names some of them")
        self.assert_none_stalled(posts, web)

    def test_stress_I3_live_board_with_no_web_part_in_progress(self):
        """CU1 I3 stress: the live board with every web part closed: resume has nothing to say of one, and fails nothing."""
        posts = self.live_posts()
        closed = list(self.web_parts(posts))
        for pid in closed:
            posts[pid]["status"] = "complete"
        self.assertEqual(self.web_parts(posts), {})
        got, text = self.lines(posts)
        # D20: only what this test set up is judged: a local part the live board holds may be stalled for real, and
        # that is the board's state, not this code's (it failed whenever any local step was quiet 30 minutes)
        said = [ln for ln in text.splitlines() if ": stalled" in ln and any("`%s`" % pid in ln for pid in closed)]
        self.assertEqual(said, [])
        self.assert_none_stalled(posts, {})

    def assert_none_stalled(self, posts, web):
        """CU1: a web part resume folds away (its train done or not shown, LR1) is not said at all, so never stalled:
        only the lines resume prints are read."""
        _, text = self.lines(posts)
        shown = {pid: p for pid, p in web.items() if "`%s`" % pid in text}
        web = shown
        for pid in web:
            ln = self.line_of(text, pid)
            self.assertNotIn("(not running)", ln, ln)
            self.assertNotIn(": stalled", ln, ln)
        if not web:
            return
        self.record([{"id": p["session_id"], "status_bucket": "failed"} for p in web.values()])
        _, text = self.lines(posts)
        dead = [pid for pid, p in web.items() if kit._board_facts.heartbeat_mins(p) is None or kit._board_facts.heartbeat_mins(p) >= kit._board_facts.LIFE_MIN]
        for pid in [x for x in dead if "`%s`" % x in text]:      # CU1: a line resume folds away says nothing
            self.assertIn("web session failed", self.line_of(text, pid))

    def test_stress_I8_the_live_board_with_every_web_part_silent_for_hours_still_has_none_stalled(self):
        posts = self.live_posts()
        for p in posts.values():                         # CU1: every web step it ran, whatever is in progress today
            if isinstance(p, dict) and str(p.get("session_id") or "").startswith("session_"):
                p["status"] = "in progress"
        web = list(self.web_parts(posts))
        self.assertGreater(len(web), 0)
        for pid in web:                                  # no heartbeat, no checkpoint, quiet 10 hours: the worst case
            p = posts[pid]
            p.pop("heartbeat", None)
            p.pop("checkpoint", None)
            p["updated_at"] = ago(600)
        for alive in (set(), LOCAL):
            _, text = self.lines(posts, alive=alive)
            for pid in [w for w in web if "`%s`" % w in text]:
                ln = self.line_of(text, pid)
                self.assertIn(kit._board_facts.WEB_CHECK, ln)
                self.assertNotIn("stalled", ln.split("`%s`" % pid, 1)[1].split(" · ", 2)[-1])


if __name__ == "__main__":
    unittest.main()
