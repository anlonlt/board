"""P3.3d (owner, 2026-12-08: "Why isn't it in kit then?"): `kit.py carte flow` finds the leak, with memory's joints,
in every project. MAP1's walk and MAP2's memory joints, deleted with scripts/kit_map.py in P3.3, ported onto carte:
the scanner's links (kitcore.map_scan) plus the entries parts add (kitcore.carte_entries), each link's check run live,
the first failing one named as the leak.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "kit"))


def _git(root, *args):
    subprocess.run(["git", "-C", str(root), "-c", "user.email=t@t", "-c", "user.name=t"] + list(args),
                   check=True, capture_output=True)


def _entries(root, stored):
    mem = Path(root) / ".board" / "memory"
    mem.mkdir(parents=True, exist_ok=True)
    (mem / "workflow.md").write_text(
        "# Workflow\n\n## Added sources (kit.py carte add)\n\nEntries.\n\n```json\n%s\n```\n" % json.dumps(stored, indent=1),
        encoding="utf-8")


class Fixture(unittest.TestCase):
    def make(self, leak=True):
        td = tempfile.mkdtemp(prefix="p33d-")
        self.addCleanup(shutil.rmtree, td, True)
        r = Path(td)
        (r / "app").mkdir()
        (r / "app" / "__init__.py").write_text("", encoding="utf-8")
        (r / "app" / "main.py").write_text('"""The entry point."""\nfrom app.store import save\n\nSVC_URL = "https://svc"\n\n'
                                           'def run():\n    return save()\n', encoding="utf-8")
        (r / "app" / "store.py").write_text('"""Where data goes."""\n\ndef save():\n    return 1\n', encoding="utf-8")
        (r / "svc.cfg").write_text("svc\n", encoding="utf-8")
        if not leak:
            (r / "dash.json").write_text("{}\n", encoding="utf-8")
        _entries(r, {"things": [
            {"id": "svc", "kind": "external-service", "check": {"exists": ["svc.cfg"]},
             "links": [{"from": "file:app/main.py", "kind": "reads", "check": {"file": "app/main.py", "contains": "SVC_URL"}}]},
            {"id": "dash", "kind": "dashboard", "check": {"probe": "Open the dashboard and see today's row"},
             "links": [{"from": "svc", "kind": "feeds", "check": {"exists": ["dash.json"]}}]},
        ]})
        _git(r, "init", "-q", "-b", "main")
        _git(r, "add", "-A")
        _git(r, "commit", "-q", "-m", "init")
        return r


class TestCarteFlow(Fixture):
    def setUp(self):
        from kitcore import carte_flow
        self.cf = carte_flow

    def test_the_second_links_failing_check_is_named_the_leak(self):
        r = self.make(leak=True)
        res = self.cf.flow(str(r), "app/main.py", depth=2)
        self.assertIsNone(res["unknown"])
        self.assertEqual(res["starts"], ["file:app/main.py"])
        self.assertIsNotNone(res["leak"], res["links"])
        self.assertEqual((res["leak"]["from"], res["leak"]["to"]), ("svc", "dash"))
        self.assertEqual(res["leak"]["hop"], 2)
        first = [x for x in res["links"] if x["from"] == "file:app/main.py" and x["to"] == "svc"]
        self.assertEqual(first[0]["result"], "ok")
        text = self.cf.render_flow(res)
        self.assertIn("LEAK: svc -feeds-> dash", text)

    def test_no_leak_when_every_check_holds(self):
        r = self.make(leak=False)
        res = self.cf.flow(str(r), "app/main.py", depth=2)
        self.assertIsNone(res["leak"])

    def test_the_scanners_links_are_walked(self):
        r = self.make(leak=False)
        res = self.cf.flow(str(r), "app/main.py", depth=1)
        kinds = {(x["from"], x["kind"], x["to"]) for x in res["links"]}
        self.assertIn(("file:app/main.py", "imports", "file:app/store.py"), kinds)

    def test_from_a_package_import_a_module_reaches_the_module(self):
        r = self.make(leak=False)
        (r / "app" / "cli.py").write_text("from app import store\n\nstore.save()\n", encoding="utf-8")
        res = self.cf.flow(str(r), "app/cli.py", depth=1)
        self.assertIn(("file:app/cli.py", "file:app/store.py"), [(x["from"], x["to"]) for x in res["links"]])

    def test_to_gives_the_path(self):
        r = self.make(leak=True)
        res = self.cf.flow(str(r), "app/main.py", to="dash")
        self.assertEqual([(x["from"], x["to"]) for x in res["links"]], [("file:app/main.py", "svc"), ("svc", "dash")])
        self.assertIsNotNone(res["leak"])

    def test_a_probe_is_not_run_it_shows_its_last_confirmation(self):
        r = self.make(leak=False)
        res = self.cf.flow(str(r), "svc", depth=2)
        probe = [x for x in res["links"] if x["result"] == "probe"]
        self.assertTrue(probe, res["links"])
        self.assertIn("never confirmed", probe[0]["why"])

    def test_a_point_that_names_nothing_prints_the_nearest(self):
        r = self.make()
        res = self.cf.flow(str(r), "app/mian.py")
        self.assertEqual(res["unknown"], "app/mian.py")
        self.assertIn("file:app/main.py", res["nearest"])
        self.assertIn("NOT ON THE CARTE", self.cf.render_flow(res))

    def test_memory_shows_a_ledger_joint_on_a_passed_file(self):
        r = self.make(leak=False)
        led = r / ".board" / "memory" / "ledger.md"
        led.write_text("# Memory Ledger\n\n## F1 (fix, active): The store saves once per run\nsource: ST7\n"
                       "theme: double write\nbecause: two saves lost a row\n", encoding="utf-8")
        (r / "app" / "store.py").write_text('"""Where data goes."""\n\ndef save():\n    return 2\n', encoding="utf-8")
        _git(r, "add", "-A")
        _git(r, "commit", "-q", "-m", "ST7: save once")
        res = self.cf.flow(str(r), "app/main.py", depth=1, memory=True)
        ids = [j["id"] for j in res.get("memory") or []]
        self.assertIn("F1", ids, res.get("memory"))
        text = self.cf.render_flow(res)
        self.assertIn("PATCHED F1", text)
        self.assertIn("app/store.py", text)

    def test_a_ts_project_walks_the_scanners_links(self):
        td = tempfile.mkdtemp(prefix="p33d-ts-")
        self.addCleanup(shutil.rmtree, td, True)
        r = Path(td)
        (r / "src").mkdir()
        (r / "src" / "a.ts").write_text("import { b } from './b';\nexport const a = b + 1;\n", encoding="utf-8")
        (r / "src" / "b.ts").write_text("export const b = 1;\n", encoding="utf-8")
        _git(r, "init", "-q", "-b", "main")
        _git(r, "add", "-A")
        _git(r, "commit", "-q", "-m", "init")
        res = self.cf.flow(str(r), "src/a.ts", depth=1)
        self.assertIn(("file:src/a.ts", "file:src/b.ts"), [(x["from"], x["to"]) for x in res["links"]])
        self.assertIsNone(res["leak"])

    def test_the_kit_s_own_carte_walks_from_done(self):
        res = self.cf.flow(str(ROOT), "kit/kitcore/_done.py", depth=1)
        self.assertIsNone(res["unknown"], res.get("nearest"))
        self.assertTrue(res["links"])

    def test_the_command_runs_and_exits_1_on_a_leak(self):
        r = self.make(leak=True)
        p = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "kit.py"), "carte", "flow", "app/main.py",
                            "--root", str(r)], capture_output=True, text=True, timeout=120, cwd=str(r))
        self.assertEqual(p.returncode, 1, p.stdout[-800:] + p.stderr[-800:])
        self.assertIn("LEAK: svc -feeds-> dash", p.stdout)


if __name__ == "__main__":
    unittest.main()
