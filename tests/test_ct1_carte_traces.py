"""CT1, the owner (2026-12-10): "And carte couldn't have been able to do this ? Or find index ?" Traces stay the truth
for land's selection; the carte's call graph picks a suite with no trace, the carte names the suites that test a
module, one store (the find index's) holds passes, traces and the graph's facts, and one lookup says where a thing is
saved.

Run via: python3 -m unittest tests.test_ct1_carte_traces -v
"""
import importlib.util
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
from kitcore import callgraph, find_index, memory_router, suite_store  # noqa: E402


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _write(root, rel, text):
    p = os.path.join(root, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(text)


def git(cwd, *a):
    return subprocess.run(["git", "-C", cwd] + list(a), capture_output=True, text=True)


A = '''"""kitcore.a: a fixture module."""


def f():
    return g()


def g():
    return 1


def h():
    return 2
'''
B = '''"""kitcore.b: calls a.f, names no file."""
from kitcore import a


def run():
    return a.f()
'''


class Temp(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="kit-ct1-")
        self.addCleanup(shutil.rmtree, self.t, True)
        callgraph._GRAPHS.clear()
        self.addCleanup(callgraph._GRAPHS.clear)

    def project(self):
        """kit/kitcore/a.py, kit/kitcore/b.py (calls a.f), and three suites: one through b, one calling a.h, one that
        only says a dict's get."""
        _write(self.t, "kit/kitcore/__init__.py", "")
        _write(self.t, "kit/kitcore/a.py", A)
        _write(self.t, "kit/kitcore/b.py", B)
        _write(self.t, "tests/test_via_b.py", "import unittest\nfrom kitcore import b\n\n\nclass T(unittest.TestCase):\n"
               "    def test_run(self):\n        self.assertEqual(b.run(), 1)\n")
        _write(self.t, "tests/test_h.py", "import unittest\nfrom kitcore import a\n\n\nclass T(unittest.TestCase):\n"
               "    def test_h(self):\n        self.assertEqual(a.h(), 2)\n")
        _write(self.t, "tests/test_dict.py", "import unittest\n\n\nclass T(unittest.TestCase):\n"
               "    def test_get(self):\n        self.assertEqual({}.get('f'), None)\n")
        return callgraph.Graph(self.t, store=False)


class Untraced(Temp):
    def test_I1_untraced_suite_picked_by_call_graph(self):
        """A suite with no trace is picked by the call graph from the changed function, through a module that never
        names the changed file (reading the suite's text finds nothing there)."""
        g = self.project()
        ch, fns = ["kit/kitcore/a.py"], {"kit/kitcore/a.py": {"g"}}
        self.assertIn("kit/kitcore/a.py g()", g.hit("tests/test_via_b.py", ch, fns))
        self.assertEqual(g.hit("tests/test_h.py", ch, fns), "")                  # it runs h, not g
        R = _load("rat_ct1", "scripts/run_all_tests.py")
        self.assertEqual(R.static_hit("tests/test_via_b.py", ch, self.t), "", "its text names no a.py")
        why = R.untraced_hit("tests/test_via_b.py", ch, fns, self.t)
        self.assertTrue(why.startswith(R.GRAPH_WORDS), why)
        self.assertFalse(why.startswith(R.READ_WORDS))

    def test_stress_I1_unreached_function_not_picked(self):
        """A change to a function no suite reaches picks none; a dict's get is no edge to any def; a top-level change
        reaches every suite that loads the module; a changed doc is matched by reading, and said so."""
        g = self.project()
        _write(self.t, "kit/kitcore/c.py", "def get():\n    return 3\n")
        callgraph._GRAPHS.clear()
        g = callgraph.Graph(self.t, store=False)
        for s in ("tests/test_via_b.py", "tests/test_h.py", "tests/test_dict.py"):
            self.assertEqual(g.hit(s, ["kit/kitcore/c.py"], {"kit/kitcore/c.py": {"get"}}), "", s)
        top = {s for s in ("tests/test_via_b.py", "tests/test_h.py", "tests/test_dict.py")
               if g.hit(s, ["kit/kitcore/a.py"], {"kit/kitcore/a.py": {""}})}
        self.assertEqual(top, {"tests/test_via_b.py", "tests/test_h.py"})
        self.assertTrue(g.hit("tests/test_h.py", [".kit/kitcore/a.py"], {".kit/kitcore/a.py": {"h"}}))  # installed copy
        _write(self.t, "docs/n.md", "x")
        _write(self.t, "tests/test_doc.py", "import unittest\nOPEN = open('docs/n.md').read\n")
        R = _load("rat_ct1s", "scripts/run_all_tests.py")
        why = R.untraced_hit("tests/test_doc.py", ["docs/n.md"], None, self.t)
        self.assertTrue(why.startswith(R.READ_WORDS), why)

    def test_stress_I1_a_command_line_reaches_only_the_commands_a_suite_passes(self):
        """A script run by its path dispatches on `a.cmd`: a suite that passes "one" reaches one's function, not two's;
        a suite that passes no command reaches neither (kit.py's 90 branches made every kit.py suite reach all)."""
        self.project()
        _write(self.t, "scripts/tool.py", "import argparse\nfrom kitcore import a\n\n\ndef main():\n"
               "    p = argparse.ArgumentParser()\n    p.add_argument('cmd')\n    x = p.parse_args()\n"
               "    if x.cmd == 'one':\n        return a.g()\n    elif x.cmd in ('two', 'deux'):\n        return a.h()\n"
               "    return 0\n\n\nif __name__ == '__main__':\n    main()\n")
        _write(self.t, "tests/test_one.py", "import subprocess, sys\nTOOL = 'scripts/tool.py'\n\n\ndef test_one():\n"
               "    subprocess.run([sys.executable, TOOL, 'one'])\n")
        _write(self.t, "tests/test_none.py", "import subprocess, sys\n\n\ndef test_bare():\n"
               "    subprocess.run([sys.executable, 'scripts/tool.py', '--help'])\n")
        callgraph._GRAPHS.clear()
        g = callgraph.Graph(self.t, store=False)
        ch = ["kit/kitcore/a.py"]
        self.assertTrue(g.hit("tests/test_one.py", ch, {"kit/kitcore/a.py": {"g"}}))
        self.assertEqual(g.hit("tests/test_one.py", ch, {"kit/kitcore/a.py": {"h"}}), "")
        self.assertEqual(g.hit("tests/test_none.py", ch, {"kit/kitcore/a.py": {"g", "h"}}), "")
        self.assertTrue(g.hit("tests/test_none.py", ["scripts/tool.py"], {"scripts/tool.py": {"main"}}))

    def test_I1_facts_kept_in_the_store_and_read_again_only_when_changed(self):
        """The graph's facts go into the store; a second build reads no file; an edited file is read again."""
        self.project()
        first = callgraph.Graph(self.t)
        self.assertGreater(first.read, 0)
        self.assertEqual(callgraph.Graph(self.t).read, 0)
        with open(os.path.join(self.t, "kit/kitcore/a.py"), "a", encoding="utf-8") as fh:
            fh.write("\n\ndef k():\n    return h()\n")
        again = callgraph.Graph(self.t)
        self.assertEqual(again.read, 1)
        self.assertTrue(again.hit("tests/test_h.py", ["kit/kitcore/a.py"], {"kit/kitcore/a.py": {"h"}}))


class TestedBy(Temp):
    def _pass(self, suite, fns, files=()):
        p = suite_store.path(self.t)
        self.assertTrue(suite_store.add_pass(p, suite, {"files": list(files), "fns": fns, "lists": []}, {"s": suite}, self.t))

    def test_I2_cross_entry_kit_carte_names_suites(self):
        """`kit.py carte <module>` names the suites whose traces ran each of its functions, and the ones none ran."""
        self.project()
        self._pass("tests/test_via_b.py", {".kit/kitcore/a.py": ["", "f", "g"]})
        self._pass("tests/test_h.py", {"kit/kitcore/a.py": ["h"]})
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "kit.py"), "carte", "--root", self.t,
                            "kitcore.a"], capture_output=True, text=True, timeout=120, cwd=self.t)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        lines = r.stdout.splitlines()
        on = lambda suite, fn: any(suite in ln and fn in ln for ln in lines)  # noqa: E731
        self.assertTrue(on("tests/test_via_b.py", "f()") and on("tests/test_via_b.py", "g()"), r.stdout)
        self.assertTrue(on("tests/test_h.py", "h()"), r.stdout)
        self.assertFalse(on("tests/test_h.py", "f()"), r.stdout)

    def test_stress_I2_no_store_and_an_untested_function(self):
        """No pass anywhere: the carte still prints the module and says no suite; a function no trace ran is named."""
        self.project()
        from kitcore import blueprint
        out = blueprint.carte(root=self.t, words=["kitcore.a"])
        self.assertIn("kit/kitcore/a.py", out)
        self.assertNotIn("tests/", out)
        self._pass("tests/test_h.py", {"kit/kitcore/a.py": ["h"]})
        lines = blueprint.tested_lines(self.t, "kit/kitcore/a.py", blueprint.tested_map(self.t))
        untested = [ln for ln in lines if "tests/" not in ln and "f()" in ln]
        self.assertTrue(untested and "g()" in untested[0], lines)
        self.assertTrue(blueprint.blocks(self.t, ["kit/kitcore/a.py"])["kit/kitcore/a.py"][1:], "Survey's block has it")


class OneStore(Temp):
    def test_I3_passes_in_find_store(self):
        """Passes and traces live in the find index's file, shared by every worktree; the find index opens beside them
        and a version change of the index keeps them."""
        repo = os.path.join(self.t, "repo")
        os.makedirs(repo)
        git(repo, "init", "-q")
        git(repo, "-c", "user.email=k@x", "-c", "user.name=k", "commit", "-q", "--allow-empty", "-m", "x")
        git(repo, "worktree", "add", "-q", os.path.join(self.t, "wt"))
        R = _load("rat_ct1_store", "scripts/run_all_tests.py")
        a, b = R.register_path(repo), R.register_path(os.path.join(self.t, "wt"))
        self.assertEqual(a, b)
        self.assertEqual(a, find_index.db_path(repo))
        suite_store.add_pass(a, "tests/test_a.py", {"files": ["a.py"], "fns": {}, "lists": []}, {"a.py": "1"}, repo)
        ix = find_index.Index(repo, path=a)
        ix.db.execute("update meta set v='old' where k='version'")
        ix.db.commit()
        ix.db.close()
        find_index.Index(repo, path=a).db.close()                            # another version: the index is rebuilt
        self.assertEqual(list(suite_store.passes(a)), ["tests/test_a.py"])
        self.assertEqual(suite_store.traces(a)["tests/test_a.py"]["files"], ["a.py"])
        with sqlite3.connect(a) as db:
            names = {r[0] for r in db.execute("select name from sqlite_master where type='table'")}
        self.assertTrue({"suite_pass", "graph_file", "lines", "meta"} <= names, names)

    def test_stress_I3_old_register_imported_once(self):
        """K1's kit-tests.json is imported once and renamed; a second read adds nothing; the newest passes are kept."""
        repo = os.path.join(self.t, "repo")
        os.makedirs(repo)
        git(repo, "init", "-q")
        old = os.path.join(repo, ".git", "kit-tests.json")
        rows = [{"deps": {"files": ["a.py"], "lists": []}, "stamps": {"a.py": str(i)}, "at": i, "tree": repo} for i in range(3)]
        with open(old, "w", encoding="utf-8") as fh:
            json.dump({"tests/test_a.py": rows, "tests/test_bad.py": [{"deps": {}}]}, fh)
        p = suite_store.path(repo)
        self.assertEqual(len(suite_store.passes(p)["tests/test_a.py"]), 3)
        self.assertFalse(os.path.exists(old))
        self.assertTrue(os.path.exists(old + ".imported"))
        self.assertEqual(len(suite_store.passes(p)["tests/test_a.py"]), 3)
        for i in range(6):
            suite_store.add_pass(p, "tests/test_a.py", rows[0]["deps"], {"a.py": "n%d" % i}, repo, keep=4)
        got = suite_store.passes(p)["tests/test_a.py"]
        self.assertEqual(len(got), 4)
        self.assertEqual(got[-1]["stamps"], {"a.py": "n5"})
        self.assertNotIn("tests/test_bad.py", suite_store.passes(p))


    def test_stress_I3_a_held_lock_neither_stalls_nor_loses_a_pass(self):
        """A find catch-up holding the store's write lock: a pass waits WRITE_WAIT at most, stays pending, and is
        written with the next one once the lock is free; a read meanwhile is not blocked."""
        import time
        from unittest import mock
        p = os.path.join(self.t, "store", "find.sqlite")
        suite_store.add_pass(p, "tests/test_0.py", {"files": [], "lists": []}, {"x": "0"}, self.t)
        R = _load("rat_ct1_lock", "scripts/run_all_tests.py")
        self.addCleanup(R._PENDING.clear)
        holder = sqlite3.connect(p)
        holder.execute("begin immediate")
        with mock.patch.object(R, "register_path", lambda root=None: p), mock.patch.object(suite_store, "WRITE_WAIT", 0.2):
            t0 = time.monotonic()
            err = R.register_pass("tests/test_a.py", {"files": [], "lists": []}, {"a": "1"})
            self.assertLess(time.monotonic() - t0, 5)
            self.assertTrue(err)
            self.assertEqual(list(suite_store.passes(p)), ["tests/test_0.py"])     # a read is not blocked
            holder.rollback()
            holder.close()
            self.assertEqual(R.register_pass("tests/test_b.py", {"files": [], "lists": []}, {"b": "1"}), "")
            self.assertEqual(R.register_flush(), "")
        self.assertEqual(sorted(suite_store.passes(p)), ["tests/test_0.py", "tests/test_a.py", "tests/test_b.py"])


    def test_stress_I3_a_locked_store_still_reads_the_old_register(self):
        """Item 6 (2026-12-11): a find holding the lock kept the import from running, and land's tree read no pass at
        all; until the import succeeds, the passes are read from K1's file itself."""
        from unittest import mock
        repo = os.path.join(self.t, "repo")
        os.makedirs(repo)
        git(repo, "init", "-q")
        with open(os.path.join(repo, ".git", "kit-tests.json"), "w", encoding="utf-8") as fh:
            json.dump({"tests/test_a.py": [{"deps": {"files": ["a.py"], "lists": []}, "stamps": {"a.py": "1"}, "at": 1}]}, fh)
        p = suite_store.path(repo)
        with mock.patch.object(suite_store, "_write", lambda *a, **k: "OperationalError: database is locked"):
            got = suite_store.passes(p)
        self.assertEqual(got["tests/test_a.py"][0]["stamps"], {"a.py": "1"})
        self.assertTrue(os.path.exists(os.path.join(repo, ".git", "kit-tests.json")))
        suite_store._TRIED.discard(p)
        self.assertEqual(len(suite_store.passes(p)["tests/test_a.py"]), 1)      # imported now: once, not twice


class Router(unittest.TestCase):
    def test_I4_where_is_it_saved(self):
        """One lookup answers where a thing is saved; the memory skill's table is the router's list."""
        w = lambda s: (memory_router.where(s) or ("none",))[0]  # noqa: E731
        self.assertEqual(w("a lesson for every session, with a test that checks it"), "rule")
        self.assertEqual(w("the owner prefers short answers"), "preference")
        self.assertEqual(w("a bug found that this step does not fix"), "issue")
        self.assertEqual(w("which runner and device runs this project"), "outside")
        # orchestrator's item 5 (the owner, 2026-12-11): a thing outside git goes to workflow.md, not a ledger rule
        self.assertEqual(w("a Power BI report URL the owner opens every session, with a check"), "outside")
        for skill in ("kit/skills/memory/SKILL.md", ".claude/skills/memory/SKILL.md"):
            with open(os.path.join(ROOT, skill), encoding="utf-8") as fh:
                text = fh.read()
            self.assertIn("kit.py where", text, skill)
            for rid, q, place, _, _ in memory_router.ROUTES:
                self.assertTrue(any(q in ln and place in ln for ln in text.splitlines()), (skill, rid))
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "kit.py"), "where", "a", "lesson", "with",
                            "a", "check"], capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn(dict((x[0], x[2]) for x in memory_router.ROUTES)["rule"], r.stdout)

    def test_stress_I4_no_words_and_a_tie(self):
        """No matching word: no route (the questions are printed, exit 1); a tie goes to the first question in order."""
        self.assertIsNone(memory_router.where("zzz qqq"))
        self.assertIsNone(memory_router.where(""))
        self.assertEqual(memory_router.where("a rule about his taste")[0], "rule")
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "kit.py"), "where", "zzz"],
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 1)
        self.assertTrue(all(q in r.stdout for _, q, _, _, _ in memory_router.ROUTES))


if __name__ == "__main__":
    unittest.main()
