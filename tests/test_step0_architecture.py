#!/usr/bin/env python3
"""P5.1 Step 0 mechanical architecture survey tests (scripts/step0_scan.py).

Verifies:
  1. Fixture git repo with planted monolith, hotspot, churn-without-growth, duplicate concepts, and twin copy.
  2. `.board/memory/architecture.md` output is <= 40 lines and includes seed module owners.
  3. Acceptance check: run on `board` at pre-cleanup commit `05e7ddea`, it names `scripts/kit.py` as top problem.
"""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import step0_scan as s0  # noqa: E402


# T1: what these tests need; where it is not met they skip, and the runner says "not checked here"
NEEDS_FOR = {
    "test_accept_pre_cleanup_commit_names_scripts_kit_py_top_problem": ("full_history",),
}


def _git(cwd, *args):
    r = subprocess.run(
        ["git", "-C", str(cwd)] + list(args),
        capture_output=True, text=True, check=True,
        env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t"),
    )
    return r.stdout


class Step0ArchitectureTest(unittest.TestCase):
    def test_fixture_monolith_hotspot_churn_duplicates_and_twins(self):
        with tempfile.TemporaryDirectory() as d:
            repo = Path(d)
            _git(repo, "init", "-b", "main")

            # Small normal modules so median is small (~25 lines)
            for i in range(6):
                p = repo / "src" / "core" / f"mod_{i}.py"
                p.parent.mkdir(parents=True, exist_ok=True)
                dup = 'STATUS = ("complete", "completed", "done")\n' if i < 4 else ""
                p.write_text(f"# module {i}\n" + dup + "".join(f"x_{j} = {j}\n" for j in range(25)), encoding="utf-8")

            # Planted monolith (>2000 lines) + twin copy under .kit/
            mono = repo / "src" / "app" / "monolith.py"
            mono.parent.mkdir(parents=True, exist_ok=True)
            mono_body = "".join(f"def fn_{j}(): return {j}\n" for j in range(2100))
            mono.write_text(mono_body, encoding="utf-8")
            twin = repo / ".kit" / "monolith.py"
            twin.parent.mkdir(parents=True, exist_ok=True)
            twin.write_text(mono_body, encoding="utf-8")

            # Churn-without-growth file: edited 4 times with ~equal adds & deletes
            churn = repo / "src" / "app" / "churner.py"
            churn.write_text("".join(f"v_{j} = {j}\n" for j in range(60)), encoding="utf-8")

            _git(repo, "add", ".")
            _git(repo, "commit", "-m", "initial")

            # Touch monolith 5 times (hotspot) and keep twin mirrored, plus rewrite churner 4 times with 0 net growth
            for k in range(5):
                cur = mono_body + f"# touch {k}\n"
                mono.write_text(cur, encoding="utf-8")
                twin.write_text(cur, encoding="utf-8")
                if k < 4:
                    churn.write_text("".join(f"v_{j} = {j + k + 1}\n" for j in range(60)), encoding="utf-8")
                _git(repo, "add", ".")
                _git(repo, "commit", "-m", f"edit {k}")

            arch = s0.scan_architecture(str(repo), days=30)
            self.assertEqual(arch["top_problem"]["path"], "src/app/monolith.py")
            self.assertTrue(any(x["path"] == "src/app/monolith.py" for x in arch["size_outliers"]))
            self.assertEqual(arch["hotspots"][0]["path"], "src/app/monolith.py")
            self.assertTrue(any("status words" == x["concept"] for x in arch["duplicate_concepts"]))
            self.assertTrue(any(x["path"] == "src/app/churner.py" for x in arch["churn_without_growth"]))
            self.assertTrue(
                any("src/app/monolith.py" in x["paths"] and ".kit/monolith.py" in x["paths"] for x in arch["twin_copies"]),
                arch["twin_copies"],
            )
            self.assertTrue(any(m["module"] == "src/app" for m in arch["module_owners"]))

            # Write .board/memory/architecture.md and enforce <= 40 lines cap
            out_path, text, _ = s0.write_architecture_md(str(repo))
            self.assertTrue(os.path.isfile(out_path))
            self.assertLessEqual(len(text.splitlines()), 40, text)
            self.assertIn("src/app/monolith.py", text)

    def test_accept_pre_cleanup_commit_names_scripts_kit_py_top_problem(self):
        """P5.1 accept: on `board` at pre-cleanup commit 05e7ddea, scripts/kit.py is the top problem."""
        r = subprocess.run(["git", "-C", str(ROOT), "cat-file", "-e", "05e7ddea^{commit}"], capture_output=True)
        if r.returncode != 0:
            self.skipTest("pre-cleanup commit 05e7ddea not present in shallow clone")
        arch = s0.scan_architecture(str(ROOT), days=30, ref="05e7ddea")
        self.assertIsNotNone(arch["top_problem"])
        self.assertEqual(arch["top_problem"]["path"], "scripts/kit.py")
        self.assertEqual(arch["size_outliers"][0]["path"], "scripts/kit.py")
        self.assertTrue(any("scripts/kit.py" in x["paths"] and ".kit/kit.py" in x["paths"] for x in arch["twin_copies"]))
        md = s0.render_architecture_md(arch, project_name="board")
        self.assertLessEqual(len(md.splitlines()), 40)


if __name__ == "__main__":
    unittest.main()
