"""N6 (2026-12-09): `run_all_tests.py --since` in a fresh clone (no suite traced here) selects a suite that reaches a
changed kitcore module the way the kit names it: `kit._redo` (scripts/kit.py's alias), `kitcore.redo`, or an import
list. It picked 4 of the 11 suites a kitcore/redo.py change reaches, and rule 6's gate passed on a partial run."""
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import run_all_tests as rat  # noqa: E402


class SinceStatic(unittest.TestCase):
    def tree(self, files):
        d = tempfile.mkdtemp(prefix="n6-")
        self.addCleanup(__import__("shutil").rmtree, d, True)
        for rel, text in files.items():
            os.makedirs(os.path.dirname(os.path.join(d, rel)), exist_ok=True)
            with open(os.path.join(d, rel), "w") as fh:
                fh.write(text)
        rat._KIT_ALIASES.pop(d, None)
        return d

    def test_the_kit_alias_reaches_the_module(self):
        d = self.tree({"scripts/kit.py": "from kitcore import redo as _redo  # noqa\nfrom kitcore import common, state\n",
                       "tests/test_a.py": "import kit\nkit._redo.redo_rows()\n",
                       "tests/test_b.py": "from kitcore import common, redo\n",
                       "tests/test_c.py": "x = kitcore.redo.REDO_FAULTS\n",
                       "tests/test_d.py": "import kit\nkit._redone = 1\n"})
        ch = ["kit/kitcore/redo.py"]
        self.assertEqual(rat.static_hit("tests/test_a.py", ch, d), "reaches redo.py")
        self.assertEqual(rat.static_hit("tests/test_b.py", ch, d), "reaches redo.py")
        self.assertEqual(rat.static_hit("tests/test_c.py", ch, d), "reaches redo.py")
        self.assertEqual(rat.static_hit("tests/test_d.py", ch, d), "", "a longer name is not the alias")
        self.assertEqual(rat.kit_aliases(d), {"redo": ["_redo"], "common": ["common"], "state": ["state"]})

    def test_on_this_repo_the_redo_suites_and_not_every_suite(self):
        rat._KIT_ALIASES.pop(rat.REPO_ROOT, None)
        ch = ["kit/kitcore/redo.py"]
        for t in ("tests/test_cl89_redo.py", "tests/test_rf1_redo_log.py", "tests/test_cu1_one_pass.py"):
            self.assertTrue(rat.static_hit(t, ch), t)
        n = sum(1 for s in rat.suites() if rat.static_hit(s[0], ch))
        self.assertLess(n, len(rat.suites()) // 4, "a kitcore change never selects every suite (TS1)")


if __name__ == "__main__":
    unittest.main()
