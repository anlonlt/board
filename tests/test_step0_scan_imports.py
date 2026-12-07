"""P3.3 tests: step0_scan imports kitcore.map_scan on a fixture TS/Next.js/Zod repo,
and `kit.py carte` / `kitcore.blueprint` generates the module index for both the kit repo and consumer repos.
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
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "kit"))


class TestStep0ScanImports(unittest.TestCase):
    def _make_ts_repo(self):
        td = tempfile.mkdtemp(prefix="p33-ts-repo-")
        self.addCleanup(shutil.rmtree, td, True)
        root = Path(td)
        (root / "package.json").write_text(json.dumps({
            "name": "fixture-app",
            "dependencies": {"next": "15.0.0", "zod": "3.23.0"},
        }), encoding="utf-8")
        (root / "tsconfig.json").write_text(json.dumps({
            "compilerOptions": {"paths": {"@/*": ["./src/*"]}},
        }), encoding="utf-8")
        (root / "vercel.json").write_text(json.dumps({
            "crons": [{"path": "/api/health", "schedule": "0 0 * * *"}],
        }), encoding="utf-8")
        (root / "src" / "lib").mkdir(parents=True)
        (root / "src" / "lib" / "schema.ts").write_text(
            "/** User payload validation schema. */\n"
            "import { z } from 'zod';\n"
            "export const UserSchema = z.object({ name: z.string(), email: z.string() });\n",
            encoding="utf-8",
        )
        (root / "src" / "app" / "api" / "users").mkdir(parents=True)
        (root / "src" / "app" / "api" / "users" / "route.ts").write_text(
            "/** Users API handler. */\n"
            "import { UserSchema } from '@/lib/schema';\n"
            "export async function POST(req: Request) {\n"
            "  requireUser(req);\n"
            "  checkCsrf(req);\n"
            "  const body = UserSchema.parse(await req.json());\n"
            "  return Response.json(body);\n"
            "}\n",
            encoding="utf-8",
        )
        (root / "src" / "app" / "users").mkdir(parents=True)
        (root / "src" / "app" / "users" / "page.tsx").write_text(
            "/** Users page component. */\n"
            "export default function UsersPage() {\n"
            "  fetch('/api/users', { method: 'POST', body: JSON.stringify({ name: 'a', email: 'b' }) });\n"
            "  return null;\n"
            "}\n",
            encoding="utf-8",
        )
        home = root / "_home"
        home.mkdir()
        return root, home

    def test_step0_scan_loads_kitcore_map_scan_on_ts_fixture(self):
        import step0_scan
        root, home = self._make_ts_repo()
        km = step0_scan._load_map_scan()
        self.assertIsNotNone(km, "step0_scan must import kitcore.map_scan")
        res = step0_scan.write_workflow_files(
            str(root), home_dir=str(home), run_checks=False, network=False, write_map=True,
        )
        self.assertTrue(os.path.isfile(res["workflow_md_path"]))
        self.assertIn(root.name, res["workflow_md"])
        self.assertIn("/api/health", res["workflow_md"])
        map_json = root / ".board" / "map" / "map.json"
        self.assertTrue(map_json.is_file(), "map_scan.build must write map.json for consumer TS repo")
        data = json.loads(map_json.read_text(encoding="utf-8"))
        routes = [j["route"] for j in data.get("joins") or []]
        self.assertIn("route:POST /api/users", routes)
        self.assertTrue(any(t.get("kind") == "external-service" for t in res["things"]))

    def test_blueprint_carte_on_kit_repo_and_consumer_ts_repo(self):
        from kitcore import blueprint
        out = blueprint.carte(str(ROOT))
        lines = [l for l in out.splitlines() if l.strip()]
        self.assertGreaterEqual(len(lines), 10)
        self.assertTrue(any("kit/kitcore/state.py" in l and "landed" in l for l in lines))
        self.assertTrue(any("kit/kitcore/blueprint.py" in l and "carte" in l for l in lines))
        self.assertTrue(any("kit/hooks/guard.py" in l for l in lines))
        self.assertTrue(any("kit/board/board_server.py" in l for l in lines))

        # CLI entry point: kit.py carte
        r = subprocess.run(
            [sys.executable, "-I", str(ROOT / "scripts" / "kit.py"), "carte"],
            cwd=str(ROOT), capture_output=True, text=True, timeout=30,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("kit/kitcore/blueprint.py", r.stdout)

        # Consumer TS repo uses map_scan via blueprint.carte
        ts_root, _ = self._make_ts_repo()
        ts_out = blueprint.carte(str(ts_root), include_external=True)
        self.assertIn("src/app/api/users/route.ts", ts_out)
        self.assertIn("POST /api/users", ts_out)
        self.assertIn("UserSchema", ts_out)


if __name__ == "__main__":
    unittest.main()
