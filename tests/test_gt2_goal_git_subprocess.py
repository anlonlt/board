"""GT2: goal-test counts a git subprocess on this repo (or a clone of it) as reading real data.

LG2's done refusal, 2026-12-04: its goal tests read this repo's history only through `git -C ROOT cat-file` and a
`git clone --shared` of it; goal-test saw those as processes, counted no real data, and refused the case. The owner's
task: "a case that reads real git only through a subprocess passes; a fixture-only case still fails".

Each test is named for its case of GT2's intent (I1..I6); the stress tests are the ways round it that must not work
(plumbing on this repo, a clone of a temporary repo) or the spellings that must (a shell string, a file:// URL, a clone
of a clone)."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import kit  # noqa: E402

BASE_INTENT = 'goal: "his goal"\n- I1: a\n- I2: b\n- I3 [outside]: c\nreal: this repo\n'
GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]


def git(cwd, *a):
    return subprocess.run(GIT + list(a), cwd=cwd, capture_output=True, text=True, check=True)


# A goal test of the demo project: HERE is the project; BODY reads what it reads, only through git processes.
TEST_TEMPLATE = '''import os
import shutil
import subprocess
import tempfile
import unittest
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"]


def run(args, **kw):
    return subprocess.run(args, capture_output=True, text=True, check=True, **kw).stdout


class Goal(unittest.TestCase):
    def test_I9_reads_through_git(self):
%s
'''


class Demo(unittest.TestCase):
    """A project with a trunk (main) holding data/posts.json, and a step branch that adds only its goal test."""

    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.root = os.path.realpath(self.td.name)
        git(self.root, "init", "-q", "-b", "main")
        os.makedirs(os.path.join(self.root, "data"))
        with open(os.path.join(self.root, "data", "posts.json"), "w") as fh:
            json.dump({"cl1": "a landed step"}, fh)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "trunk: a landed step")
        git(self.root, "checkout", "-q", "-b", "step")

    def tearDown(self):
        self.td.cleanup()

    def goal(self, body):
        """goal-test's own run (its probe in another process) of a goal test whose body is `body`."""
        path = os.path.join(self.root, "tests", "test_goal.py")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(TEST_TEMPLATE % "\n".join("        " + ln for ln in body.strip("\n").splitlines()))
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "step: its goal test")
        p = {"_id": "demo", "intent": kit._form.parse_intent(BASE_INTENT + "- I9 [goal]: his goal on real data\n")}
        p["intent"]["at"] = "2000-01-01T00:00:00Z"
        code, res = kit._goal_audit.goal_test("demo", root=self.root, p=p, record=False)
        row = res["cases"]["I9"]
        self.assertTrue(row.get("tests_pass"), row)              # the test itself passed: only the data decides
        return code, row


class I1GitOnThisRepo(Demo):
    def test_I1_cat_file_on_this_repo_by_dash_c_passes(self):
        code, row = self.goal('''
out = run(["git", "-C", HERE, "cat-file", "-p", "main:data/posts.json"])
self.assertIn("a landed step", out)
''')
        self.assertEqual(code, 0, row)
        self.assertIn("this repo through git (cat-file)", row["real"])

    def test_I1_log_in_its_working_directory_passes(self):
        code, row = self.goal('''
self.assertIn("a landed step", run(["git", "log", "--format=%s", "main"], cwd=HERE))
''')
        self.assertEqual(code, 0, row)
        self.assertIn("this repo through git (log)", row["real"])

    def test_stress_I1_a_shell_string_an_absolute_git_and_an_env_prefix_still_count(self):
        git_path = shutil.which("git")
        code, row = self.goal('''
out = run("cd %%s && LC_ALL=C %s show main:data/posts.json" %% HERE, shell=True)
self.assertIn("a landed step", out)
''' % git_path)
        self.assertEqual(code, 0, row)
        self.assertIn("this repo through git (show)", row["real"])


class I2CloneOfThisRepo(Demo):
    def test_I2_clone_shared_then_git_in_the_clone_passes(self):
        code, row = self.goal('''
with tempfile.TemporaryDirectory() as td:
    c = os.path.join(td, "c")
    run(["git", "clone", "-q", "--shared", "--no-checkout", HERE, c])
    run(GIT + ["-C", c, "update-ref", "refs/heads/x", "origin/main"])
    self.assertIn("a landed step", run(["git", "-C", c, "log", "--format=%s", "x"]))
''')
        self.assertEqual(code, 0, row)
        self.assertTrue(any("clone of it" in r for r in row["real"]), row)

    def test_stress_I2_a_file_url_clone_then_a_clone_of_that_clone(self):
        code, row = self.goal('''
with tempfile.TemporaryDirectory() as td:
    a, b = os.path.join(td, "a"), os.path.join(td, "b")
    run(["git", "clone", "-q", "-o", "up", "--branch", "main", "file://" + HERE, a])
    run(["git", "clone", "-q", "--shared", a, b], cwd=td)
    self.assertIn("a landed step", run(["git", "cat-file", "-p", "HEAD:data/posts.json"], cwd=b))
''')
        self.assertEqual(code, 0, row)
        self.assertIn("this repo through git (cat-file in a clone of it)", row["real"])


class I3FixtureOnly(Demo):
    def test_I3_a_temporary_repo_the_test_built_is_still_refused(self):
        code, row = self.goal('''
with tempfile.TemporaryDirectory() as td:
    run(GIT + ["init", "-q", td])
    with open(os.path.join(td, "posts.json"), "w") as fh:
        fh.write("a landed step")
    run(GIT + ["-C", td, "add", "-A"])
    run(GIT + ["-C", td, "commit", "-q", "-m", "fixture"])
    self.assertIn("a landed step", run(["git", "-C", td, "cat-file", "-p", "HEAD:posts.json"]))
''')
        self.assertEqual(code, 1, row)
        self.assertEqual(row["real"], [], row)

    def test_stress_I3_a_shared_clone_of_the_fixture_named_like_this_repo(self):
        code, row = self.goal('''
with tempfile.TemporaryDirectory() as td:
    src = os.path.join(td, os.path.basename(HERE))
    run(GIT + ["init", "-q", src])
    with open(os.path.join(src, "posts.json"), "w") as fh:
        fh.write("a landed step")
    run(GIT + ["-C", src, "add", "-A"])
    run(GIT + ["-C", src, "commit", "-q", "-m", "fixture"])
    c = os.path.join(td, "c")
    run(["git", "clone", "-q", "--shared", src, c])
    self.assertIn("a landed step", run(["git", "-C", c, "log", "-p"]))
''')
        self.assertEqual(code, 1, row)
        self.assertEqual(row["real"], [], row)


class I3ClassifierFixtures(unittest.TestCase):
    """The classifier on its own, with what the probe records: paths only, nothing on disk needed."""

    def test_stress_I3_a_sibling_named_like_this_repo_and_a_clone_of_a_temp_repo_read_nothing_real(self):
        root = os.path.realpath(ROOT)
        gits = [
            {"argv": ["git", "-C", root + "-copy", "cat-file", "-p", "HEAD:x"], "cwd": "/"},   # a prefix, not this repo
            {"argv": ["git", "clone", "-q", "--shared", "/tmp/fixture", "/tmp/c"], "cwd": "/"},
            {"argv": ["git", "log", "-p"], "cwd": "/tmp/c"},
            {"argv": ["git", "clone", "https://github.com/x/y", "/tmp/r"], "cwd": root},      # a remote, not on disk
            {"argv": ["git", "show", "HEAD"], "cwd": "/tmp/r"},
        ]
        self.assertEqual(kit._goal_audit.git_reads(root, gits), [])
        self.assertEqual(kit._goal_audit.git_reads(root, gits + [{"argv": ["git", "show", "HEAD"], "cwd": root}]),
                         ["this repo through git (show)"])


class I4PlumbingIsNotData(Demo):
    def test_I4_rev_parse_status_and_config_on_this_repo_with_a_fixture_is_refused(self):
        code, row = self.goal('''
self.assertTrue(run(["git", "-C", HERE, "rev-parse", "HEAD"]).strip())
run(["git", "status", "--short"], cwd=HERE)
run(["git", "-C", HERE, "config", "--get", "core.bare"])
with tempfile.TemporaryDirectory() as td:
    with open(os.path.join(td, "f.json"), "w") as fh:
        fh.write("a landed step")
    with open(os.path.join(td, "f.json")) as fh:
        self.assertIn("step", fh.read())
''')
        self.assertEqual(code, 1, row)
        self.assertEqual(row["real"], [], row)

    def test_stress_I4_option_values_that_look_like_reads_are_not_the_subcommand(self):
        code, row = self.goal('''
run(["git", "-C", HERE, "-c", "log.showSignature=false", "rev-parse", "--git-dir"])
run(["git", "--git-dir", os.path.join(HERE, ".git"), "-c", "show.x=1", "symbolic-ref", "HEAD"])
run(["git", "-C", HERE, "help", "-a"])
''')
        self.assertEqual(code, 1, row)
        self.assertEqual(row["real"], [], row)


class I4ClassifierPlumbing(unittest.TestCase):
    def test_stress_I4_plumbing_spelled_every_way_on_this_repo_reads_nothing(self):
        root = os.path.realpath(ROOT)
        gits = [
            {"argv": ["git", "rev-parse", "HEAD"], "cwd": root},
            {"argv": ["git", "-C", root, "-c", "log.showSignature=false", "status"], "cwd": "/"},
            {"argv": ["/bin/sh", "-c", "cd %s && git config --get core.bare" % root], "cwd": "/"},
            {"argv": ["git --git-dir=%s/.git update-ref refs/x HEAD" % root], "cwd": "/"},           # a shell string
            {"argv": ["GIT_TRACE=0", "git", "-C", root, "init", "-q"], "cwd": "/"},
            {"argv": ["python3", "-c", "print('git log')"], "cwd": root},                          # not git at all
        ]
        self.assertEqual(kit._goal_audit.git_reads(root, gits), [])
        self.assertEqual(kit._goal_audit.git_reads(root, [{"argv": ["/bin/sh", "-c", "cd %s && git log -1" % root], "cwd": "/"}]),
                         ["this repo through git (log)"])


class I6Goal(unittest.TestCase):
    """His goal on the real thing: this repo's own history, read only through a git subprocess."""

    def test_I6_this_repos_history_read_only_through_a_shared_clone(self):
        # its git dir, not its checkout: in a worktree (done's copy) `.git` is a file and a shared clone of the checkout
        # finds no objects; HEAD is read here (plumbing), the history in the clone
        gd = subprocess.run(["git", "-C", ROOT, "rev-parse", "--path-format=absolute", "--git-common-dir"], check=True,
                            capture_output=True, text=True).stdout.strip()
        with tempfile.TemporaryDirectory() as td:
            c = os.path.join(td, "c")
            subprocess.run(["git", "clone", "-q", "--shared", "--no-checkout", gd, c], check=True, capture_output=True)
            # the trunk as the clone holds it: a clone copies refs, never a detached HEAD (done's merged copy)
            head = next(r.stdout.strip() for r in (
                subprocess.run(["git", "-C", c, "rev-parse", "--verify", "-q", ref + "^{commit}"], capture_output=True,
                               text=True) for ref in ("refs/remotes/origin/main", "HEAD")) if r.returncode == 0)
            log = subprocess.run(["git", "-C", c, "log", "--format=%H %s", "-n", "400", head], check=True,
                                 capture_output=True, text=True).stdout
            self.assertGreater(len(log.splitlines()), 1, log)    # its real history, not one commit a test made
            # P3.4/P3.4b moved goal_test into kit/kitcore/goal_audit.py; a trunk from before the move has it in kit.py
            body = "".join(subprocess.run(["git", "-C", c, "cat-file", "-p", head + ":" + f], capture_output=True,
                                          text=True).stdout for f in ("kit/kitcore/goal_audit.py", "scripts/kit.py"))
            self.assertIn("def goal_test(", body)

    def test_stress_I6_goal_tests_own_probe_counts_it_on_this_repo(self):
        """The real probe, on this repo, runs the I6 test: what it saw is real only through git, and nothing else."""
        with tempfile.TemporaryDirectory() as td:
            probe, out = os.path.join(td, "probe.py"), os.path.join(td, "seen.json")
            with open(probe, "w", encoding="utf-8") as fh:
                fh.write(kit._goal_audit._GOAL_PROBE)
            target = "tests/test_gt2_goal_git_subprocess.py::I6Goal.test_I6_this_repos_history_read_only_through_a_shared_clone"
            r = subprocess.run([sys.executable, "-I", probe, ROOT, out, target], capture_output=True, text=True, cwd=ROOT,
                               timeout=300)
            with open(out, encoding="utf-8") as fh:
                seen = json.load(fh)
        self.assertTrue(seen.get("ok"), r.stdout + r.stderr)
        real, _fix = kit._goal_audit.classify_data(ROOT, seen, base=None, board=set())
        self.assertTrue(real, seen)
        self.assertTrue(all(x.startswith("this repo through git") for x in real), real)
        self.assertIn("this repo through git (log in a clone of it)", real)
        real0, _ = kit._goal_audit.classify_data(ROOT, dict(seen, git=[]), base=None, board=set())
        self.assertEqual(real0, [], "without its git processes the same run reads nothing real")


if __name__ == "__main__":
    unittest.main()
