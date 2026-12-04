"""MAP6: the map is one whole made of domain modules that parts update, anchored by name, rendered on demand.

The owner, 2026-12-04: "the map stays one whole, but modular, so each part updates the map for what it worked on; it is
code that hooks itself to the code by name, never a committed Markdown file whose line numbers go stale."
Each test is named for the intent case it proves (I1..I8 on the post); the real-data ones run on this repository.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
try:
    import map_modules as mm  # noqa: E402
except ImportError:                     # the work undone (breaks: revert): each test then fails on its own
    mm = None

KIT = os.path.join(ROOT, "scripts", "kit.py")
MODULES_REL = ".board/map/modules"
MODS = os.path.join(ROOT, MODULES_REL)


def git(cwd, *a):
    return subprocess.run(["git", "-C", cwd] + list(a), capture_output=True, text=True,
                          env=dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t",
                                   GIT_COMMITTER_EMAIL="t@t"))


def module(about="a domain", read=("a.py::f",), **kw):
    m = {"about": about, "files": [], "entries": [{"ask": "a request", "read": list(read)}], "pipes": [], "traps": [],
         "known_false": []}
    m.update(kw)
    return m


class RealCopy:
    """The files this repository's modules name, copied to a temp folder (the modules with them), to change freely."""

    def __init__(self):
        self.d = tempfile.mkdtemp(prefix="map6-")
        res = mm.Resolver(ROOT)
        files = set()
        for name in mm.domains(ROOT):
            m, _ = mm.load(ROOT, name)
            for _, a in mm.anchors_of(m):
                f = mm.anchor_file(a, res)
                if f:
                    files.add(f)
        for f in files:
            src, dst = os.path.join(ROOT, f), os.path.join(self.d, f)
            if os.path.isdir(src):
                shutil.copytree(src, dst, dirs_exist_ok=True)
            elif os.path.isfile(src):
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                shutil.copy2(src, dst)
        shutil.copytree(MODS, os.path.join(self.d, mm.MODULES_REL))

    def edit(self, rel, fn):
        p = os.path.join(self.d, rel)
        with open(p, encoding="utf-8") as fh:
            s = fh.read()
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(fn(s))

    def close(self):
        shutil.rmtree(self.d, ignore_errors=True)


def lines_of(root, anchor_prefix):
    res = mm.Resolver(root)
    out = {}
    for name in mm.domains(root):
        m, _ = mm.load(root, name)
        for _, a in mm.anchors_of(m):
            if a.startswith(anchor_prefix):
                out[a] = res.resolve(a)["line"]
    return out


def failing_modules(root):
    fails, _ = mm.check(root)
    return {f.split(":", 1)[0] for f in fails}, fails


class ModulesTest(unittest.TestCase):
    """The proofs the task names: lines moved stay green; a rename fails that module only; two modules merge."""

    def setUp(self):
        self.copy = RealCopy()

    def tearDown(self):
        self.copy.close()

    def test_I1_lines_moved_every_module_stays_green(self):
        before = lines_of(self.copy.d, "scripts/kit.py::")
        self.assertTrue(before, "a module names a function of scripts/kit.py")
        self.copy.edit("scripts/kit.py", lambda s: "# moved\n" * 57 + s)
        bad, fails = failing_modules(self.copy.d)
        self.assertEqual(fails, [], "lines moved, nothing renamed: every module stays green")
        after = lines_of(self.copy.d, "scripts/kit.py::")
        for a, ln in before.items():
            self.assertEqual(after[a], ln + 57, "%s follows its function" % a)

    def test_stress_I1_a_function_moved_to_the_end_and_lines_cut_above(self):
        # every double blank line between definitions cut, and one named function moved to the end: a reorder, not a rename
        def move(s):
            m = re.search(r"^def artifact_post\(.*?(?=^def |\Z)", s, re.M | re.S)
            body = m.group(0)
            s = s[:m.start()] + s[m.end():]
            return s.replace("\n\n\n", "\n\n") + "\n\n" + body
        self.copy.edit("scripts/kit.py", move)
        self.assertEqual(failing_modules(self.copy.d)[1], [])
        r = mm.resolve(self.copy.d, "scripts/kit.py::artifact_post")
        with open(os.path.join(self.copy.d, "scripts/kit.py"), encoding="utf-8") as fh:
            total = fh.read().count("\n")
        self.assertGreater(r["line"], total - 400, "found where it went: near the end")

    def test_I2_rename_fails_that_module_only(self):
        anchor = "scripts/kit.py::artifact_post"
        naming = {n for n in mm.domains(self.copy.d) if anchor in [a for _, a in mm.anchors_of(mm.load(self.copy.d, n)[0])]}
        self.assertTrue(naming)
        self.copy.edit("scripts/kit.py", lambda s: s.replace("def artifact_post(", "def artifact_post_renamed("))
        bad, fails = failing_modules(self.copy.d)
        self.assertEqual(bad, naming, "only the module(s) naming it fail: %s" % fails)
        self.assertTrue(all("artifact_post" in f for f in fails))
        self.assertTrue(any("no longer defines `artifact_post`" in f for f in fails))

    def test_stress_I2_a_name_left_in_calls_and_comments_still_fails(self):
        # the def is renamed, but every call site and comment still says the old name: the definition is what counts
        self.copy.edit("kit/landing.py", lambda s: s.replace("def land_all(", "def land_all_v2(") + "\n# land_all( is gone\n")
        bad, fails = failing_modules(self.copy.d)
        self.assertEqual(bad, {"landing"}, fails)
        self.copy.edit("kit/landing.py", lambda s: s.replace("def land_all_v2(", "def land_all("))
        self.assertEqual(failing_modules(self.copy.d)[1], [])

    def test_I3_two_branches_two_modules_merge_clean(self):
        d = tempfile.mkdtemp(prefix="map6-git-")
        try:
            git(d, "init", "-q", "-b", "main")
            with open(os.path.join(d, "a.py"), "w") as fh:
                fh.write("def f():\n    return 1\n\ndef g():\n    return 2\n")
            mm.save(d, "one", module())
            mm.save(d, "two", module(read=("a.py::g",)))
            git(d, "add", "-A"); git(d, "commit", "-qm", "base")
            git(d, "checkout", "-qb", "b1")
            m = mm.load(d, "one")[0]; m["entries"].append({"ask": "b1 adds", "read": ["a.py::g"]}); mm.save(d, "one", m)
            git(d, "commit", "-qam", "b1")
            git(d, "checkout", "-q", "main"); git(d, "checkout", "-qb", "b2")
            m = mm.load(d, "two")[0]; m["traps"].append({"symptom": "s", "cause": "c", "guard": "a.py::f"}); mm.save(d, "two", m)
            git(d, "commit", "-qam", "b2")
            r = git(d, "merge", "--no-edit", "b1")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(git(d, "diff", "--name-only", "--diff-filter=U").stdout.strip(), "")
            self.assertEqual(len(mm.load(d, "one")[0]["entries"]), 2)
            self.assertEqual(len(mm.load(d, "two")[0]["traps"]), 1)
            self.assertEqual(mm.check(d)[0], [])
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_stress_I3_new_modules_and_moved_code_on_both_branches(self):
        d = tempfile.mkdtemp(prefix="map6-git-")
        try:
            git(d, "init", "-q", "-b", "main")
            with open(os.path.join(d, "a.py"), "w") as fh:
                fh.write("def f():\n    return 1\n")
            mm.save(d, "one", module())
            git(d, "add", "-A"); git(d, "commit", "-qm", "base")
            git(d, "checkout", "-qb", "b1")
            mm.save(d, "alpha", module(read=("a.py::f",)))
            with open(os.path.join(d, "a.py"), "w") as fh:
                fh.write("import os\n\n\ndef f():\n    return 1\n")
            git(d, "add", "-A"); git(d, "commit", "-qm", "b1")
            git(d, "checkout", "-q", "main"); git(d, "checkout", "-qb", "b2")
            mm.save(d, "beta", module(read=("a.py",)))
            m = mm.load(d, "one")[0]; m["known_false"].append({"claim": "x", "why": "y"}); mm.save(d, "one", m)
            git(d, "add", "-A"); git(d, "commit", "-qm", "b2")
            r = git(d, "merge", "--no-edit", "b1")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(mm.domains(d), ["alpha", "beta", "one"])
            self.assertEqual(mm.check(d)[0], [])
            self.assertEqual(mm.resolve(d, "a.py::f")["line"], 4)
        finally:
            shutil.rmtree(d, ignore_errors=True)


class AnchorsTest(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="map6-a-")
        def w(rel, s):
            os.makedirs(os.path.dirname(os.path.join(self.d, rel)), exist_ok=True)
            with open(os.path.join(self.d, rel), "w") as fh:
                fh.write(s)
        w("scripts/kit.py", "import argparse\nLIMIT = 3\n\n\nclass Box:\n    def open(self):\n        def inner():\n            pass\n\n"
                            "def main():\n    sp = argparse.ArgumentParser().add_subparsers()\n    s = sp.add_parser(\"done\")\n"
                            "    s.add_argument(\"--check\")\n    # def ghost(): only a comment\n")
        w("kit/board/board_server.py", "class H:\n    def do_GET(self):\n        if path == \"/_api/health\":\n            pass\n"
                                       "        if path.startswith(\"/_api/posts/\"):\n            pass\n")
        w("kit/board/page.js", "const ROWS = 3;\nfunction draw(a) {}\nlet x = async () => 1;\nconst onTap = (e) => e;\n")
        w("tests/test_x.py", "class T:\n    def test_one(self):\n        pass\n")
        w("docs/guide.md", "# Title\n\nConfirm your stretch of the map\n")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def r(self, a):
        return mm.resolve(self.d, a)

    def test_I4_every_anchor_kind_resolves_by_name(self):
        want = {"scripts/kit.py::main": 10, "scripts/kit.py::Box": 5, "scripts/kit.py::Box.open": 6, "scripts/kit.py::LIMIT": 2,
                "kit/board/page.js::draw": 2, "kit/board/page.js::ROWS": 1, "cmd:kit.py done": 12, "route:/_api/health": 3,
                "test:tests/test_x.py::T.test_one": 2, "test:tests/test_x.py": 1, "text:docs/guide.md::stretch of the map": 3,
                "scripts/kit.py": 1, "docs/guide.md::Title": 1}
        for a, ln in want.items():
            r = self.r(a)
            self.assertTrue(r["ok"], "%s: %s" % (a, r["why"]))
            self.assertEqual(r["line"], ln, a)
        self.assertTrue(self.r("probe:the page shows the trains")["ok"])

    def test_stress_I4_malformed_and_unknown_anchors_fail_with_a_reason(self):
        bad = {"scripts/kit.py:12": "line number", "scripts/kit.py::ghost": "no longer defines", "nosuch.py::f": "not there",
               "cmd:kit.py nosub": "no subcommand", "cmd:nosuch.py": "no script", "route:/_api/nowhere": "no code writes",
               "route:_api/health": "starts with /", "text:docs/guide.md::not in it": "no longer holds",
               "test:docs/guide.md": "names a test file", "": "empty", "docs::x": "is a folder"}
        for a, why in bad.items():
            r = self.r(a)
            self.assertFalse(r["ok"], a)
            self.assertIn(why, r["why"], a)
        for a in ("./scripts/kit.py::main", "scripts/kit.py::inner", "route:GET /_api/posts", "cmd:kit.py done --check",
                  "kit/board/page.js::x", "kit/board/page.js::onTap", "docs"):
            self.assertTrue(self.r(a)["ok"], "%s: %s" % (a, self.r(a)["why"]))
        mm.save(self.d, "broken", {"about": "", "entries": "x"})
        fails, _ = mm.check(self.d)
        self.assertTrue(any("no `about`" in f for f in fails) and any("not a list" in f for f in fails), fails)
        with open(os.path.join(self.d, mm.MODULES_REL, "bad.json"), "w") as fh:
            fh.write("{ not json")
        self.assertTrue(any("does not read as JSON" in f for f in mm.check(self.d)[0]))

    def test_I6_done_checks_only_the_touched_modules(self):
        mm.save(self.d, "server", module(read=("route:/_api/health",)))
        mm.save(self.d, "cli", module(read=("cmd:kit.py done", "scripts/kit.py::main")))
        mm.save(self.d, "docs", module(read=("docs/guide.md",), files=["docs/*.md"]))
        self.assertEqual(mm.touched(self.d, ["scripts/kit.py"]), ["cli"])
        self.assertEqual(mm.touched(self.d, ["kit/board/board_server.py"]), ["server"])
        self.assertEqual(mm.touched(self.d, ["docs/other.md"]), ["docs"])
        self.assertEqual(mm.touched(self.d, [mm.MODULES_REL + "/server.json"]), ["server"])
        self.assertEqual(mm.touched(self.d, ["README.md"]), [])

    def test_stress_I6_stretch_refuses_a_broken_touched_module_not_an_untouched_one(self):
        import kit_map
        git(self.d, "init", "-q", "-b", "main")
        mm.save(self.d, "cli", module(read=("scripts/kit.py::main",), files=["scripts/*.py"]))
        mm.save(self.d, "elsewhere", module(read=("kit/board/page.js::gone",), files=["kit/board/*"]))   # broken, untouched
        mm.save(self.d, "docs", module(read=("docs/guide.md", "tests/test_x.py"), files=["docs/*", "tests/*"]))
        errors, notes, _ = kit_map.stretch(self.d, ["scripts/kit.py"], out=os.path.join(self.d, ".board", "map"), run_gens=False)
        self.assertFalse([e for e in errors if "map module" in e], errors)
        self.assertTrue(any("modules touched: cli" in n for n in notes), notes)
        with open(os.path.join(self.d, "scripts/kit.py"), "a") as fh:
            fh.write("\ndef main_renamed():\n    pass\n")
        self.copy_replace("scripts/kit.py", "def main():", "def main2():")
        errors, notes, _ = kit_map.stretch(self.d, ["scripts/kit.py"], out=os.path.join(self.d, ".board", "map"), run_gens=False)
        mod_errs = [e for e in errors if "map module" in e]
        self.assertTrue(mod_errs and all("cli" in e for e in mod_errs), errors)
        errors, _, _ = kit_map.stretch(self.d, ["README.md"], out=os.path.join(self.d, ".board", "map"), run_gens=False)
        self.assertFalse(any("elsewhere" in e for e in errors), "an untouched module is not checked: %s" % errors)

    def copy_replace(self, rel, a, b):
        p = os.path.join(self.d, rel)
        with open(p) as fh:
            s = fh.read().replace(a, b)
        with open(p, "w") as fh:
            fh.write(s)


class RealRepoTest(unittest.TestCase):
    """On this repository: the folded pieces, the removals, and the whole map rendered on demand."""

    def test_I5_map_added_folded_into_domain_modules(self):
        self.assertFalse(os.path.exists(os.path.join(ROOT, ".board", "map-added.json")))
        with open(os.path.join(ROOT, ".gitattributes"), encoding="utf-8") as fh:
            ga = fh.read()
        self.assertNotIn("map-added", ga)
        import importlib
        sys.path.insert(0, os.path.join(ROOT, "kit"))
        am = importlib.import_module("append_merge")
        self.assertNotIn("map", " ".join(am.attr_lines()))
        self.assertIsNone(am.kind_of(".board/map-added.json"))
        names = mm.domains(ROOT)
        self.assertTrue(10 <= len(names) <= 20, names)
        was = [e.get("was") for n in names for e in mm.load(ROOT, n)[0]["entries"] if e.get("was")]
        carte = [k for n in names for k in mm.load(ROOT, n)[0]["known_false"] if "BOARD-CARTE" in k["claim"]]
        self.assertEqual(len(was) + len(carte), 46, "the 46 pieces of map-added.json, each in one domain")
        self.assertEqual(len(set(was)), len(was))
        pipes = sum(len(mm.load(ROOT, n)[0]["pipes"]) for n in names)
        self.assertGreaterEqual(pipes, 80, "their links became pipes")
        for gone in ("BOARD-CARTE.md", "scripts/carte_du_board.py", "tests/test_carte_du_board.py"):
            self.assertFalse(os.path.exists(os.path.join(ROOT, gone)), gone)

    def test_stress_I5_modules_are_domains_not_parts_and_anchor_no_line(self):
        for n in mm.domains(ROOT):
            self.assertIsNone(re.match(r"^(cl|map|m|r|g|em|o)\d", n), "%s is a part, not a domain" % n)
            m = mm.load(ROOT, n)[0]
            self.assertEqual(mm.shape_errors(n, m), [])
            for _, a in mm.anchors_of(m):
                self.assertIsNone(re.search(r"\.(py|js|md|html|json):\d+", a), "%s: a line number in %s" % (n, a))
        import kit_map
        self.assertFalse(hasattr(kit_map, "build_flows") or hasattr(kit_map, "ask_flows") or hasattr(kit_map, "ask_starts"))
        self.assertTrue(hasattr(kit_map, "joins_md") and hasattr(kit_map, "_py_http_routes"), "the join checker stays")
        guides = [os.path.join(ROOT, "kit", p) for p in ("part.template.md", "claude/part.template.md", "claude-cli/part.template.md")]
        for g in guides:
            with open(g, encoding="utf-8") as fh:
                s = fh.read()
            self.assertNotIn("map flow", s); self.assertNotIn("BOARD-CARTE", s); self.assertNotIn("map-added", s)
            self.assertIn("kit.py map", s)

    def test_I8_goal_the_whole_map_on_demand_every_anchor_resolved(self):
        import contextlib
        import io
        import kit_map
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):                  # `kit.py map` on this repo, read in this process
            rc = kit_map.main(["--root", ROOT])
        self.assertEqual(rc, 0)
        out = buf.getvalue().splitlines()
        self.assertLess(len(out), 200, "under 200 lines")
        self.assertNotIn("MISSING", buf.getvalue())
        self.assertRegex(out[0], r"^map: \d+ modules, \d+ anchors resolved now")
        m = re.search(r"scripts/kit\.py::done @(\d+)", buf.getvalue())
        with open(os.path.join(ROOT, "scripts", "kit.py"), encoding="utf-8") as fh:
            kit_lines = fh.read().split("\n")
        self.assertTrue(m and kit_lines[int(m.group(1)) - 1].startswith("def done("), "the live line of done")
        fails, counts = mm.check(ROOT)
        self.assertEqual(fails, [])
        self.assertEqual(counts["resolved"], counts["anchors"])
        tracked = subprocess.run(["git", "-C", ROOT, "ls-files", ".board/map"], capture_output=True, text=True).stdout.split()
        self.assertTrue(tracked and all(t.startswith(MODULES_REL + "/") for t in tracked),
                        "the modules are committed, never a rendered view: %s" % tracked)

    def test_stress_I8_one_domain_and_an_unknown_one(self):
        r = subprocess.run([sys.executable, "-I", KIT, "map", "--root", ROOT, "map", "--check"], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn("1 module(s)", r.stdout)
        r = subprocess.run([sys.executable, "-I", KIT, "map", "--root", ROOT, "nosuch"], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 2)
        self.assertIn("no module nosuch", r.stdout)
        one = subprocess.run([sys.executable, "-I", KIT, "map", "--root", ROOT, "landing"], capture_output=True, text=True, timeout=60)
        self.assertIn("## landing:", one.stdout)
        self.assertNotIn("## memory:", one.stdout)


if __name__ == "__main__":
    unittest.main()
