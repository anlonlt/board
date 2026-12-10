"""`board` (kit/up) updates the kit at launch (the owner, 2026-12-10: "shouldn't the board command run board updates
automatically?").

1. install.py records where the kit came from: kit.source in the project's .kit/config.json (install and --update).
2. `kit.py kit-update`: in the kit source, on its trunk with no tracked change, fetch + fast-forward; if HEAD moved,
   `install.py <project> --update`. One line says what it did or why not; it never blocks the launch.
3. kit/up runs it before it starts anything, and opens its fresh copy once the kit was installed.

Run via: python3 -m unittest tests.test_up_updates_kit -v
"""
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock
import tempfile as _tf, atexit as _ax, shutil as _sh; os.environ["XDG_CONFIG_HOME"] = _tf.mkdtemp(prefix="kit-xdg-"); _ax.register(_sh.rmtree, os.environ["XDG_CONFIG_HOME"], True)  # CL52  # CL11

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "kit"))
ENV = dict(os.environ, KIT_NO_FUNNEL="1")
GITENV = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")


def g(cwd, *a):
    return subprocess.run(["git", "-C", str(cwd)] + list(a), capture_output=True, text=True, env=GITENV, check=True).stdout.strip()


class InstallRecordsSource(unittest.TestCase):
    def test_install_and_update_record_the_kit_checkout(self):
        with tempfile.TemporaryDirectory() as d:
            t = Path(d) / "proj"
            t.mkdir()
            subprocess.run(["git", "init", "-q", str(t)], check=True)
            run = lambda *a: subprocess.run([sys.executable, "-I", str(ROOT / "install.py"), str(t), "--no-cmd", *a],
                                            capture_output=True, text=True, env=ENV, timeout=600)
            r = run("--quick", "--project", "Proj", "--runtime", "agy")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            cfg_p = t / ".kit" / "config.json"
            self.assertEqual(json.loads(cfg_p.read_text())["kit"]["source"], str(ROOT))
            cfg = json.loads(cfg_p.read_text())
            cfg["kit"]["source"] = "/somewhere/old"
            cfg_p.write_text(json.dumps(cfg))
            r = run("--update")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(json.loads(cfg_p.read_text())["kit"]["source"], str(ROOT))


class KitUpdate(unittest.TestCase):
    """A kit source with an origin, a project that records it, and a fake install.py that leaves a mark."""

    def setUp(self):
        from kitcore import kit_update
        self.ku = kit_update
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.origin = base / "origin.git"
        self.src = base / "kit"
        self.proj = base / "proj"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.origin)], check=True)
        subprocess.run(["git", "clone", "-q", str(self.origin), str(self.src)], check=True, capture_output=True)
        g(self.src, "checkout", "-q", "-B", "main")
        self.write_install("ok")
        g(self.src, "add", "-A"); g(self.src, "commit", "-qm", "one"); g(self.src, "push", "-q", "origin", "main")
        (self.proj / ".kit").mkdir(parents=True)
        (self.proj / ".kit" / "config.json").write_text(json.dumps({"kit": {"source": str(self.src)}}))
        self.env = mock.patch.dict(os.environ, {"KIT_SELF_UPDATE": "1"})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def write_install(self, how):
        body = ("import sys, pathlib\npathlib.Path(sys.argv[1], 'installed').write_text(' '.join(sys.argv[1:]))\n"
                if how == "ok" else
                "import sys\nfor i in range(60): print('line %d' % i)\nsys.exit(3)\n")
        (self.src / "install.py").write_text(body)

    def upstream(self, how="ok"):
        """A new commit on origin's main, made from another clone."""
        other = Path(self.tmp.name) / "other"
        if not other.exists():
            subprocess.run(["git", "clone", "-q", str(self.origin), str(other)], check=True, capture_output=True)
        else:
            g(other, "pull", "-q")
        (other / "install.py").write_text((self.src / "install.py").read_text() if how == "ok" else
                                          "import sys\nfor i in range(60): print('line %d' % i)\nsys.exit(3)\n")
        (other / "news.txt").write_text("news %s\n" % how)
        g(other, "add", "-A"); g(other, "commit", "-qm", "two"); g(other, "push", "-q", "origin", "main")
        return g(other, "rev-parse", "HEAD")

    def run_it(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = self.ku.run(str(self.proj))
        return rc, buf.getvalue()

    def test_fast_forwards_and_installs(self):
        before = g(self.src, "rev-parse", "HEAD")
        after = self.upstream()
        rc, out = self.run_it()
        self.assertEqual(rc, 10, out)                       # 10: installed (kit/up opens its fresh copy)
        self.assertEqual(g(self.src, "rev-parse", "HEAD"), after)
        self.assertIn("kit: updated %s -> %s, installed" % (before[:7], after[:7]), out)
        self.assertEqual((self.proj / "installed").read_text(), "%s --update" % self.proj)

    def test_up_to_date_says_so(self):
        rc, out = self.run_it()
        self.assertEqual(rc, 0)
        self.assertEqual(out.strip(), "kit: up to date (%s)" % g(self.src, "rev-parse", "--short=7", "HEAD"))
        self.assertFalse((self.proj / "installed").exists())

    def test_dirty_tree_names_the_files_and_touches_nothing(self):
        self.upstream()
        before = g(self.src, "rev-parse", "HEAD")
        (self.src / "install.py").write_text("# mine\n")
        rc, out = self.run_it()
        self.assertEqual(rc, 0)
        self.assertIn("kit: not updated", out)
        self.assertIn("install.py", out)
        self.assertEqual(g(self.src, "rev-parse", "HEAD"), before)
        self.assertEqual((self.src / "install.py").read_text(), "# mine\n")   # never stashed

    def test_not_on_trunk(self):
        self.upstream()
        g(self.src, "checkout", "-q", "-b", "work")
        rc, out = self.run_it()
        self.assertEqual(rc, 0)
        self.assertIn("not on main", out)
        self.assertIn("work", out)
        self.assertEqual(g(self.src, "rev-parse", "--abbrev-ref", "HEAD"), "work")

    def test_offline_says_gits_line(self):
        g(self.src, "remote", "set-url", "origin", str(Path(self.tmp.name) / "gone.git"))
        rc, out = self.run_it()
        self.assertEqual(rc, 0)
        self.assertIn("kit: not updated (fetch failed:", out)
        self.assertIn("gone.git", out)

    def test_no_source_recorded(self):
        (self.proj / ".kit" / "config.json").write_text(json.dumps({"kit": {}}))
        rc, out = self.run_it()
        self.assertEqual(rc, 0)
        self.assertIn("kit: not updated (no kit source recorded", out)

    def test_kit_own_repo_is_its_own_source(self):
        (self.src / ".kit").mkdir()
        (self.src / ".kit" / "config.json").write_text(json.dumps({"kit": {}}))
        (self.src / "kit" / "kitcore").mkdir(parents=True)
        (self.src / "kit" / "kitcore" / "x.py").write_text("")
        g(self.src, "add", "kit"); g(self.src, "commit", "-qm", "kit dir"); g(self.src, "push", "-q", "origin", "main")
        self.upstream()
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = self.ku.run(str(self.src))
        self.assertEqual(rc, 10, buf.getvalue())
        self.assertTrue((self.src / "installed").exists())

    def test_failed_install_prints_its_last_40_lines_and_goes_on(self):
        self.upstream(how="fail")
        rc, out = self.run_it()
        self.assertEqual(rc, 0, out)
        self.assertIn("line 59", out)
        self.assertIn("line 20", out)
        self.assertNotIn("line 19\n", out)
        self.assertIn("install FAILED", out)

    def test_a_project_under_temp_is_left_alone_unless_asked(self):
        self.upstream()
        before = g(self.src, "rev-parse", "HEAD")
        with mock.patch.dict(os.environ, {"KIT_SELF_UPDATE": ""}):
            rc, out = self.run_it()
        self.assertEqual(rc, 0)
        self.assertEqual(g(self.src, "rev-parse", "HEAD"), before)


class UpRunsItFirst(unittest.TestCase):
    def test_up_updates_before_it_starts_anything(self):
        text = (ROOT / "kit" / "up").read_text()
        at = text.index("kit.py kit-update")
        self.assertLess(at, text.index("board_server.py --host"))
        self.assertLess(at, text.index("command -v \"$CLI\""))

    def test_up_runs_the_helper_and_goes_on(self):
        """A project whose kit.py only records the call: up says its line, then carries on to the CLI check."""
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)
            (p / ".kit").mkdir()
            shutil.copy(str(ROOT / "kit" / "up"), str(p / ".kit" / "up"))
            (p / ".kit" / "config.json").write_text(json.dumps({"kit": {"cli": "claude"}}))
            (p / ".kit" / "kit.py").write_text("import sys\nprint('kit: CALLED ' + ' '.join(sys.argv[1:]))\nsys.exit(1)\n")
            env = dict(ENV, PATH="/usr/bin:/bin", KIT_CLI="nosuchcli")
            r = subprocess.run(["bash", str(p / ".kit" / "up")], capture_output=True, text=True, env=env, timeout=60)
            self.assertIn("kit: CALLED kit-update", r.stdout)
            self.assertIn("unknown CLI", r.stderr)                 # a failed update never blocks the launch


if __name__ == "__main__":
    unittest.main()
