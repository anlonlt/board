"""LF1: BD1 and CN1 land on main with both sides' behaviours kept (the merge resolved by hand, then landed).

I1: the test runner keeps CN1's canary-first order AND main's recheck of a failed suite on main (RM1/CL85), in one run.
I2: the generated files main deleted stay out of git after CN1 lands.
I3: BD1's one order of two copies (newer by the document's own updated_at) is on main, next to main's own functions.
"""
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import kit  # noqa: E402
import run_all_tests  # noqa: E402

NAMES = ["tests/test_a.py", "tests/test_b.py", "tests/test_c.py", "kit/board/test_x.py", "kit/board/test_p.js"]


class FakeMain:
    """A MainCheck stand-in: `red` says what main would say, and notes when it was asked."""

    def __init__(self, red):
        self.answer, self.asked, self.sha, self.times, self.green = red, [], "0" * 40, 2, []

    def red(self, name, cmd):
        self.asked.append(name)
        return self.answer


def suites(fail=()):
    return [(n, [sys.executable, "-c", "import sys; sys.exit(%d)" % (1 if n in fail else 0)], None) for n in NAMES]


def run(todo, main=None):
    lines, saved = [], run_all_tests.save_memo
    run_all_tests.save_memo = lambda memo: None
    try:
        results = run_all_tests.run(todo, {}, None, 4, dict(os.environ), out=lines.append, listen=False, main=main)
    finally:
        run_all_tests.save_memo = saved
    return results, lines


class I1BothBehaviours(unittest.TestCase):
    def test_I1_a_red_on_main_suite_is_rechecked_there_and_the_rest_runs(self):
        main = FakeMain(red=True)
        results, lines = run(suites(fail={"tests/test_a.py"}), main=main)
        self.assertFalse(any(l.startswith("canary: ") for l in lines), lines)       # TS1: no canary holds the rest
        self.assertIn("tests/test_a.py", main.asked)                                  # RM1: rechecked on main
        tags = {r[0]: r[3] for r in results}
        self.assertEqual(tags.get("tests/test_a.py"), "red-main")
        self.assertEqual(set(tags), set(NAMES))                                       # and every other suite ran

    def test_stress_I1_a_suite_red_only_here_fails_and_every_other_suite_still_runs(self):
        main = FakeMain(red=False)
        results, lines = run(suites(fail={"tests/test_a.py"}), main=main)
        self.assertIn("tests/test_a.py", main.asked)
        ok = {r[0]: r[1] for r in results}
        self.assertFalse(ok["tests/test_a.py"])                                       # the branch's own failure
        self.assertEqual(set(ok), set(NAMES), "TS1: no suite is held back by a failure")

    def test_stress_I1_two_failures_each_wait_for_their_recheck_alone_and_the_rest_runs(self):
        main = FakeMain(red=False)
        results, _ = run(suites(fail={"tests/test_a.py", "kit/board/test_x.py"}), main=main)
        self.assertEqual(sorted(main.asked), ["kit/board/test_x.py", "tests/test_a.py"])
        self.assertEqual({r[0] for r in results}, set(NAMES))


class I2GeneratedStayOut(unittest.TestCase):
    def tracked(self):
        r = subprocess.run(["git", "-C", ROOT, "ls-files"], capture_output=True, text=True)
        if r.returncode != 0:
            self.skipTest("not a git checkout")
        return r.stdout.split("\n")

    def test_I2_map_added_and_the_french_map_page_are_not_in_git(self):
        files = set(self.tracked())
        self.assertNotIn(".board/map-added.json", files)
        self.assertNotIn("BOARD-CARTE.md", files)

    def test_stress_I2_no_copy_of_them_anywhere_in_the_tree(self):
        bad = [f for f in self.tracked() if os.path.basename(f) in ("map-added.json", "BOARD-CARTE.md")]
        self.assertEqual(bad, [])


class I3Bd1OnMain(unittest.TestCase):
    def test_I3_the_newer_copy_is_the_one_with_the_later_updated_at(self):
        old = {"id": "p", "updated_at": "2026-12-01T00:00:00Z", "created_at": "2026-11-01T00:00:00Z"}
        new = {"id": "p", "updated_at": "2026-12-04T00:00:00Z", "created_at": "2026-11-01T00:00:00Z"}
        self.assertEqual(kit._config_sync.newer_doc(new, old), 1)
        self.assertEqual(kit._config_sync.newer_doc(old, new), -1)
        self.assertTrue(callable(getattr(kit._form, "parser_commands_src", None)))          # main's side kept too

    def test_stress_I3_a_copy_seeded_late_without_its_own_time_is_older(self):
        stamped = {"id": "p", "updated_at": "2020-01-01T00:00:00Z"}
        bare = {"id": "p", "seeded_at": "2026-12-04T23:59:59Z"}                       # no updated_at nor created_at
        self.assertEqual(kit._config_sync.newer_doc(stamped, bare), 1)
        self.assertEqual(kit._config_sync.newer_doc(bare, stamped), -1)



class I5BothOnMain(unittest.TestCase):
    """I5: main holds both steps after their lands (the full run, 162 of 162 suites green, is in the post's bars)."""

    def git(self, *a):
        return subprocess.run(["git", "-C", ROOT] + list(a), capture_output=True, text=True)

    def test_I5_both_land_commits_are_in_this_tree(self):
        if self.git("rev-parse", "HEAD").returncode != 0:
            self.skipTest("not a git checkout")
        for sha, step in (("5112fa576", "BD1"), ("27303099b", "CN1")):
            r = self.git("merge-base", "--is-ancestor", sha, "HEAD")
            self.assertEqual(r.returncode, 0, "%s's land %s is not in HEAD: %s" % (step, sha, r.stderr))

    def test_stress_I5_no_merge_left_a_conflict_marker_and_the_map_resolves(self):
        files = [f for f in self.git("ls-files").stdout.split("\n")
                 if f.endswith((".py", ".json", ".md", ".js")) and not f.startswith(("docs/", "tests/data/"))]
        marked = []
        for f in files:
            try:
                with open(os.path.join(ROOT, f), encoding="utf-8", errors="replace") as fh:
                    if any(l.startswith(("<<<<<<< ", ">>>>>>> ")) for l in fh):
                        marked.append(f)
            except OSError:
                pass
        self.assertEqual(marked, [])
        # P3.3 retired `kit.py map --check` for the carte: it still builds, and every added entry keeps its check (P3.3c)
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "kit.py"), "carte"], capture_output=True,
                           text=True, cwd=ROOT, timeout=300)
        self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-800:])
        self.assertIn("kitcore", r.stdout)
        sys.path.insert(0, os.path.join(ROOT, "kit"))
        from kitcore import carte_entries
        self.assertEqual(carte_entries.validate(carte_entries.load(ROOT)), [])

if __name__ == "__main__":
    unittest.main()
