"""RZ1: resume is short again (the owner, 2026-12-12: "Why is resume so long now?" / "with the memory flow and principles
and themes, resume should have gotten even shorter"). The trunk gap is counts plus the steps ready to land now, the lists
are `kit.py trunk-gap`, and a shallow clone never lists true stamps as false (85 on a web clone, 26 after its fetch).
Each test is named for an intent case of the step's form."""
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kit  # noqa: E402
from test_bt1_board_follows_facts import GATE, Repo, git  # noqa: E402
from kitcore import _done, trunk_gap  # noqa: E402

CREATED = "2026-01-01T00:00:00Z"


def step(**kw):
    p = {"part": "S1", "train": "t", "title": "a step", "status": "complete", "session_id": "loc-1",
         "created_at": CREATED, "launched_at": CREATED, "branch": "s1"}
    p.update(kw)
    return p


def fresh_caches():
    kit._state.forget()
    kit._board_facts._HISTORY.clear()


def section(text, head=None):
    """The lines of one `## head` section of a resume."""
    head = head or kit._board_facts.LAND_HEADING
    out, on = [], False
    for ln in text.splitlines():
        if ln.startswith("## "):
            on = ln[3:] == head
            continue
        if on and ln.strip():
            out.append(ln)
    return out


class Shallow(unittest.TestCase):
    """I2, I5: a web clone is shallow; a landed step whose own commit is older than the boundary reads off the trunk."""

    def setUp(self):
        self.r = Repo()
        self.writes = []
        fresh_caches()
        self.patches = [mock.patch.object(kit._posts, "_post_gate", return_value=GATE),
                        mock.patch.object(kit._posts, "_kit_config", return_value={}),
                        mock.patch.object(kit._board_git, "artifact_url", return_value=""),
                        mock.patch.object(kit._steps, "_board_write", side_effect=lambda *a, **k: self.writes.append((a, k)) or True)]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in self.patches:
            p.stop()
        fresh_caches()
        self.r.close()

    def shallow_clone(self, n=3):
        """n steps landed by a merge on main, each branch with more of its own work after, then newer trunk commits and
        a clone of depth 1: every landing commit is past its boundary."""
        posts = {}
        for i in range(1, n + 1):
            br = "s%d" % i
            self.r.branch(br, "S%d: the work" % i)
            git(self.r.w, "merge", "-q", "--no-ff", "-m", "Land S%d (%s-a-step), reviewed" % (i, br), "origin/" + br)
            self.r.push("main")
            land = self.r.head()
            git(self.r.w, "checkout", "-q", br)
            self.r.commit("more%d.txt" % i, "S%d: more work after its landing" % i)
            self.r.push(br)
            git(self.r.w, "checkout", "-q", "main")
            posts[br] = step(part="S%d" % i, branch=br, landed=land)
        for i in range(4):
            self.r.commit("later.txt", "later %d" % i)
        self.r.push("main")
        sh = os.path.join(self.r.d, "shallow")
        git(self.r.d, "clone", "-q", "--depth", "1", "-b", "main", "file://" + self.r.origin, sh)
        for br in posts:
            git(sh, "fetch", "-q", "--depth", "1", "origin", "%s:refs/remotes/origin/%s" % (br, br))
            git(sh, "fetch", "-q", "--depth", "1", "origin", posts[br]["landed"])
        self.assertEqual(git(sh, "rev-parse", "--is-shallow-repository").stdout.strip(), "true")
        return sh, posts

    def cut_off(self, sh):
        git(sh, "remote", "set-url", "origin", os.path.join(self.r.d, "gone.git"))     # no origin to deepen from

    def landing(self, sh, posts, fn):
        with mock.patch.object(kit, "ROOT", sh), mock.patch.object(kit._launch, "lands_after_review", return_value=False):
            fresh_caches()
            return fn({k: dict(v) for k, v in posts.items()})

    def test_I2_shallow_clone_lists_no_false_stamp(self):
        """[cross-entry] through `landing_steps`, the list land, the queue and launch read, then resume's section."""
        sh, posts = self.shallow_clone()
        self.cut_off(sh)
        steps_ = self.landing(sh, posts, kit._launch.landing_steps)
        got = self.landing(sh, posts, kit._board_facts.land_summary)
        self.assertEqual([s["post"] for s in steps_ if s.get("undone")], [])
        self.assertEqual([x for x in got if "landed stamps" in x], [_done.SHALLOW_LINE])
        self.assertFalse(any("undone" in x for x in got), got)
        self.assertEqual(self.writes, [])

    def test_stress_I2_the_full_list_never_says_false_on_a_cut_history_either(self):
        sh, posts = self.shallow_clone(n=5)
        self.cut_off(sh)
        full = self.landing(sh, posts, kit._board_facts.land_lines)
        self.assertFalse(any("were false" in x or "was false" in x for x in full), full)
        self.assertEqual(self.writes, [])

    def test_I2_resume_s_read_deepens_a_shallow_clone(self):
        sh, posts = self.shallow_clone()
        with mock.patch.object(kit, "ROOT", sh):
            fresh_caches()
            kit._board_facts.follow_facts({k: dict(v) for k, v in posts.items()}, alive=set(), write=False, deepen=True)
        self.assertEqual(git(sh, "rev-parse", "--is-shallow-repository").stdout.strip(), "false")

    def test_I5_the_same_steps_with_the_whole_history_are_still_judged(self):
        """[outside] the guard only skips a cut history: with the whole history, work after a landing still shows."""
        sh, posts = self.shallow_clone()
        git(sh, "fetch", "-q", "--unshallow", "origin", "main")
        steps_ = self.landing(sh, posts, kit._launch.landing_steps)
        self.assertEqual(sorted(s["post"] for s in steps_ if s.get("undone")), sorted(posts))


def row(pid, part, **kw):
    r = {"post": pid, "part": part, "branch": pid, "landed": "", "ready": True, "held": False, "found": False,
         "undone": "", "first": ""}
    r.update(kw)
    return r


class Summary(unittest.TestCase):
    """I1, I4: counts plus the steps ready to land now; the lists are `kit.py trunk-gap`."""

    def rows(self):
        out = [row("r%d" % i, "R%d" % i) for i in range(3)]
        out += [row("h%d" % i, "H%d" % i, ready=False, held=True, why="its review " * 30) for i in range(40)]
        out += [row("u%d" % i, "U%d" % i, ready=False, undone="abc%d" % i) for i in range(20)]
        return out

    def summary(self, rows, gap=(81, 55)):
        posts = {r["post"]: {"part": r["part"], "review": ""} for r in rows}
        with mock.patch.object(kit._launch, "landing_steps", return_value=rows), \
                mock.patch.object(kit._board_facts, "history_full", return_value=True), \
                mock.patch.object(kit._launch, "review_mode", return_value="milestone"), \
                mock.patch.object(kit._launch, "_step_needs_review", return_value=False):
            return kit._board_facts.land_summary(posts, gap=gap)

    def test_I1_the_section_is_counts_and_the_ready_steps_one_line_each(self):
        got = self.summary(self.rows())
        self.assertEqual(len(got), 1 + 3 + 1, got)
        self.assertTrue(got[0].startswith("- 3 ready to land now"), got[0])
        self.assertEqual([x.split("`")[1] for x in got[1:4]], ["r0", "r1", "r2"])
        self.assertIn("40 held", got[-1])
        self.assertIn("20 landed stamps undone", got[-1])
        self.assertIn("81 branches and 55 open plan rows", got[-1])
        self.assertIn("kit.py trunk-gap", got[-1])

    def test_stress_I1_a_hundred_more_held_steps_and_branches_add_no_line(self):
        rows = self.rows() + [row("x%d" % i, "X%d" % i, ready=False, held=True, why="w" * 400) for i in range(100)]
        small, big = self.summary(self.rows()), self.summary(rows, gap=(999, 999))
        self.assertEqual(len(big), len(small))
        self.assertLess(len("\n".join(big)), 1200)
        self.assertNotIn("w" * 40, "\n".join(big))

    def test_stress_I1_a_long_lands_first_reason_is_cut(self):
        got = self.summary([row("r0", "R0", first="changes how land runs suites: " + "kit/kitcore/x.py (f, g); " * 20)])
        self.assertTrue(all(len(x) <= 200 for x in got), got)

    def test_I4_trunk_gap_lists_every_branch_and_plan_row(self):
        with mock.patch.object(trunk_gap, "branches", return_value=[("b%d" % i, "2026-12-12", "t") for i in range(40)]), \
                mock.patch.object(trunk_gap, "plan_rows", return_value=[("P%d" % i, "row", "todo") for i in range(30)]):
            out = trunk_gap.lines(ROOT, "main", shown=10 ** 6)
            self.assertEqual(trunk_gap.counts(ROOT, "main"), (40, 30))
        self.assertEqual(len(out), 70)
        self.assertFalse(any(" more " in x for x in out))

    def test_I4_the_trunk_gap_command_is_in_the_index(self):
        self.assertTrue(any(c[1] == "kit.py trunk-gap" for c in kit._index.COMMANDS))


def live_copy(test):
    d = tempfile.mkdtemp()
    r = subprocess.run(["git", "-C", ROOT, "archive", "origin/board-mirror"], capture_output=True)
    if r.returncode != 0:
        test.skipTest("no git copy of the board here (origin/board-mirror)")
    subprocess.run(["tar", "-x", "-C", d], input=r.stdout, check=True)
    return d


class LiveBoard(unittest.TestCase):
    """I3 [real]: the whole `resume --role orchestrator` on the live board's copy (origin/board-mirror)."""

    def resume(self):
        d = live_copy(self)
        fresh_caches()
        posts, _ = kit._compact._load_board_docs(d)
        named = kit._sessions.board_orchestrator(posts.get("_orchestrator") or {})
        with mock.patch.object(kit._steps, "_board_write", return_value=True), \
                mock.patch.object(kit._board_facts, "_alive_for", return_value=set()):
            return kit._resume_cmd.resume_role(d, "orchestrator", alive=set(), session=named)

    # measured 2026-12-12 on this board: 48,104 bytes on a shallow clone, 33,829 after its fetch; with RZ1 23,938, of
    # which the sections RZ1 does not own (the launch guide, the memory checks) keep it 1.9 KB over RESUME_MAX_BYTES
    WAS_FULL_HISTORY = 33829

    def test_I3_whole_orchestrator_resume_on_live_board_falls_by_a_quarter(self):
        out = self.resume()
        self.assertLess(len(out), self.WAS_FULL_HISTORY * 3 // 4, "the whole orchestrator resume: %d bytes" % len(out))

    def test_I1_live_board_trunk_gap_section_is_short_and_names_the_command(self):
        sec = section(self.resume())
        self.assertTrue(sec, "no trunk-gap section")
        self.assertLess(len("\n".join(sec)), 2500, sec)
        self.assertFalse(any(x.startswith("- branch `") or x.startswith("- plan row ") for x in sec), sec)
        self.assertIn("kit.py trunk-gap", "\n".join(sec))
        self.assertFalse(any("stamps were false" in x for x in sec), sec)


if __name__ == "__main__":
    unittest.main()
