"""P3.3b (`m2`, owner 2026-12-08): install draws the first carte and says its health in one line.

The post `m2-install-draws-the-first-map` asked for three things: install builds the first map once and `--update` says
what changed; the welcome and resume name the map's health in one line; a test. The map is the carte since P3.3.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))


def _project():
    d = tempfile.mkdtemp(prefix="p33b-")
    os.makedirs(os.path.join(d, "app"))
    with open(os.path.join(d, "app", "main.py"), "w") as fh:
        fh.write('"""The entry point."""\n\ndef run():\n    return 1\n')
    with open(os.path.join(d, "app", "broken.py"), "w") as fh:
        fh.write('"""Half written."""\ndef x(:\n')
    with open(os.path.join(d, "tool.go"), "w") as fh:
        fh.write("package main\n")
    subprocess.run(["git", "init", "-q", "-b", "main", d], check=True)
    subprocess.run(["git", "-C", d, "-c", "user.email=t@t", "-c", "user.name=t", "add", "-A"], check=True)
    subprocess.run(["git", "-C", d, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "-m", "init"], check=True)
    return d


def _install(d, *extra):
    env = dict(os.environ, KIT_NO_FUNNEL="1", XDG_CONFIG_HOME=os.path.join(d, ".xdg"))
    return subprocess.run([sys.executable, "-I", os.path.join(ROOT, "install.py"), d, "--runtime", "generic",
                           "--no-board", "--no-survey", "a test project"] + list(extra), capture_output=True, text=True, timeout=300, env=env)


class Health(unittest.TestCase):
    def test_the_health_line_says_what_was_read_and_what_could_not_be(self):
        from kitcore import blueprint
        d = _project()
        self.addCleanup(shutil.rmtree, d, True)
        line = blueprint.health_line(blueprint.health(d))
        self.assertTrue(line.startswith("carte: "), line)
        self.assertIn("1 module read (py 1)", line)
        self.assertIn("1 could not be parsed (app/broken.py)", line)
        self.assertIn("not read: 1 Go (no reader)", line)

    def test_saved_line_before_any_carte_names_the_command(self):
        from kitcore import blueprint
        d = tempfile.mkdtemp(prefix="p33b-empty-")
        self.addCleanup(shutil.rmtree, d, True)
        self.assertIn("kit.py carte", blueprint.saved_line(d))


class Install(unittest.TestCase):
    def test_a_fresh_install_draws_the_first_carte_and_update_says_what_changed(self):
        d = _project()
        self.addCleanup(shutil.rmtree, d, True)
        r = _install(d)
        self.assertEqual(r.returncode, 0, r.stdout[-1500:] + r.stderr[-1500:])
        snap = os.path.join(d, ".kit", "run", "carte.json")
        self.assertTrue(os.path.isfile(snap), r.stdout[-1500:])
        self.assertIn("carte: drawn", r.stdout)
        self.assertIn("1 module read", r.stdout)
        with open(os.path.join(d, "app", "store.py"), "w") as fh:
            fh.write('"""Where data goes."""\n\ndef save():\n    return 1\n')
        os.remove(os.path.join(d, "app", "broken.py"))
        r2 = _install(d, "--update")
        self.assertEqual(r2.returncode, 0, r2.stdout[-1500:] + r2.stderr[-1500:])
        self.assertIn("carte: since the last install: 1 added (app/store.py), 1 removed (app/broken.py)", r2.stdout)
        r3 = _install(d, "--update")
        self.assertIn("carte: no module changed since the last install", r3.stdout)

    def test_a_dry_run_draws_nothing(self):
        d = _project()
        self.addCleanup(shutil.rmtree, d, True)
        _install(d, "--dry-run")
        self.assertFalse(os.path.exists(os.path.join(d, ".kit", "run", "carte.json")))


class Said(unittest.TestCase):
    def test_the_welcome_and_the_orchestrators_resume_name_the_health(self):
        from test_handoff import kit  # noqa: E402
        bp = sys.modules["kitcore.blueprint"]
        d = tempfile.mkdtemp(prefix="p33b-said-")
        self.addCleanup(shutil.rmtree, d, True)
        os.makedirs(os.path.join(d, ".kit", "run"))
        with open(os.path.join(d, ".kit", "run", "carte.json"), "w") as fh:
            json.dump({"line": "carte: 7 modules read (py 7)", "modules": {}}, fh)
        with mock.patch.object(bp, "snapshot_root", return_value=d):
            text = kit._artifact.render_welcome(runtime="generic", project="Demo", board_url="http://127.0.0.1:8765",
                                                memory_dir=d, cmd="x")
            self.assertIn("carte: 7 modules read (py 7)", text)
            with mock.patch.object(kit._compact, "_load_board_docs", return_value=({"_orchestrator": {}}, {})), \
                    mock.patch.object(kit._index, "_attached_boards", return_value=([], [])), \
                    mock.patch.object(kit._index, "resume", return_value="# Resume\n"):
                out = kit._resume_cmd.resume_role(None, "orchestrator")
            self.assertIn("carte: 7 modules read (py 7)", out)


if __name__ == "__main__":
    unittest.main()
