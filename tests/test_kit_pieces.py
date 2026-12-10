"""P3.4 (option A, owner 2026-12-08) cut kit.py into pieces run in its own namespace; P3.4b (option B) made each piece a
real kitcore module (kit.FROM_PIECES). kit.py is the loader and main(): test_no_piece_is_left fails if a kitpy_*.py comes
back or kit.py runs code in its namespace again; the byte check stays pinned to the P3.4 move commit."""
import ast
import glob
import os
import subprocess
import sys
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import kit  # noqa: E402

BEFORE, MOVE = "bbd66e9c3", "7e3d0bdaf"     # scripts/kit.py whole, and the move commit that cut it into pieces


# T1: what these tests need; where it is not met they skip, and the runner says "not checked here"
NEEDS_FOR = {
    "test_the_move_kept_every_line": ("full_history",),
}


def git_show(rev, path):
    r = subprocess.run(["git", "show", "%s:%s" % (rev, path)], cwd=ROOT, capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else None


class Pieces(unittest.TestCase):
    def test_no_piece_is_left(self):
        # P3.4b done: every piece of kit.py is a kitcore module; kit.py loads none and runs none in its namespace
        self.assertEqual(glob.glob(os.path.join(ROOT, "kit", "kitcore", "kitpy_*.py")), [])
        self.assertEqual(glob.glob(os.path.join(ROOT, ".kit", "kitcore", "kitpy_*.py")), [])
        self.assertFalse(hasattr(kit, "PIECES") or hasattr(kit, "piece_paths"))
        with open(os.path.join(ROOT, "scripts", "kit.py"), encoding="utf-8") as fh:
            self.assertNotIn("exec(", fh.read())
        self.assertEqual(len(set(kit.FROM_PIECES.values())), len(kit.FROM_PIECES))

    def test_every_piece_is_a_kitcore_module(self):
        # R18 (owner, 2026-12-09: "go ahead"): the 200-line kit.py and 900-line module caps had no measurement and no
        # owner signal, so they no longer fail a run; scripts/cleanup_metrics.py reports both sizes. kit.py holding no
        # logic is test_no_piece_is_left's and test_main_is_kits_entry's.
        mods = glob.glob(os.path.join(ROOT, "kit", "kitcore", "*.py"))
        self.assertTrue(set(os.path.join(ROOT, "kit", "kitcore", "%s.py" % m) for m in kit.FROM_PIECES.values()) <= set(mods))

    def test_main_is_kits_entry(self):
        # kit.main stays the command line's entry (tests and landing call it); the dispatch is kitcore.cli_main
        self.assertIs(kit.FROM_PIECES["cli"], "cli_main")
        with mock.patch.object(kit._cli_main, "main", return_value=7) as m:
            self.assertEqual(kit.main(["x"]), 7)
        m.assert_called_once_with(["x"])

    def test_a_patch_of_kit_reaches_another_piece(self):
        # board_docs is in kitcore/config_sync.py, _load_board_docs in kitcore/compact.py (both former pieces): config_sync
        # reads compact's name as _compact.<name>, so a test's patch of the owning module reaches it
        with mock.patch.object(kit._config_sync, "NAMED_DB", "x.db"), \
                mock.patch.object(kit._compact, "_load_board_docs", return_value=(["P"], ["C"])) as load:
            self.assertEqual(kit._config_sync.board_docs("m", "comments"), ["C"])
        load.assert_called_once_with("m", db_path="x.db")
        self.assertIs(kit._config_sync.board_docs.__globals__, vars(kit._config_sync))
        self.assertTrue(kit.__doc__.startswith("kit: a git copy of the board"))

    def test_the_move_kept_every_line(self):
        old = git_show(BEFORE, "scripts/kit.py")
        new = git_show(MOVE, "scripts/kit.py")
        if old is None or new is None:
            self.skipTest("a shallow clone: %s or %s is not here" % (BEFORE, MOVE))
        nl = new.split("\n")
        head, tail = nl[:136], nl[nl.index("del _piece, _fh, _DOC") + 1:]
        names = ast.literal_eval(new.split("PIECES = ", 1)[1].split("\n)\n", 1)[0] + "\n)")
        body = []
        for name in names:
            src = git_show(MOVE, "kit/kitcore/kitpy_%s.py" % name)
            doc_end = ast.parse(src).body[0].end_lineno
            body += src.split("\n")[doc_end:-1]
        self.assertEqual("\n".join(head + body + tail), old)


class PiecesMadeModules(unittest.TestCase):
    """P3.4b (option B): a piece made a real kitcore module is gone from PIECES, imports alone, and none of its names
    is patched through `kit` in a test (the byte check above stays pinned to the P3.4 move commit)."""

    def test_each_is_a_module_and_no_longer_a_piece(self):
        import importlib
        for piece, m in kit.FROM_PIECES.items():
            with self.subTest(piece):
                self.assertFalse(os.path.exists(os.path.join(ROOT, "kit", "kitcore", "kitpy_%s.py" % piece)))
                mod = importlib.import_module("kitcore.%s" % m)
                self.assertIsNot(vars(mod), vars(kit))

    def test_no_former_piece_reads_its_own___file__(self):
        # inside a piece, __file__ was kit.py's (scripts/kit.py, .kit/kit.py): the root and the ledger next to it, and
        # the test guard "never the real repo's ledger" were found from it. In a module it is kitcore/<m>.py: such a
        # path is read through K("__file__") (memory's ledger lookup and resume_delta's test guard missed it, P3.4b)
        import ast
        hits = []
        for m in kit.FROM_PIECES.values():
            f = os.path.join(ROOT, "kit", "kitcore", "%s.py" % m)
            with open(f, encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            hits += ["%s.py:%d" % (m, n.lineno) for n in ast.walk(tree)
                     if isinstance(n, ast.Name) and n.id == "__file__" and isinstance(n.ctx, ast.Load)]
        self.assertEqual(hits, [])

    def test_no_former_piece_calls_K_at_import(self):
        # K() at import runs before kit.py registers its globals: landing then loads a second whole .kit/kit.py, which
        # re-imports the kitcore modules half-way through their own import (resume_delta's RESUME_SECTIONS read
        # K("LAND_HEADING") at import; the start test's fresh kit failed on it once resume became a module, P3.4b)
        import ast
        hits = []

        def walk(node, in_fn):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "K" and not in_fn:
                hits.append("%s.py:%d" % (m, node.lineno))
            body_fn = isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda))
            for c in ast.iter_child_nodes(node):
                # a function's defaults and decorators run at import; its body does not
                inner = body_fn and not (c in getattr(node, "decorator_list", []) or
                                         (hasattr(node, "args") and c is node.args))
                walk(c, in_fn or inner)

        for m in kit.FROM_PIECES.values():
            with open(os.path.join(ROOT, "kit", "kitcore", "%s.py" % m), encoding="utf-8") as fh:
                walk(ast.parse(fh.read()), False)
        self.assertEqual(hits, [])

    def test_no_former_piece_sets_a_kit_global(self):
        # inside a piece, `global CONFIG` set kit.py's CONFIG; in a module it sets the module's own name and kit.py's
        # stays as it was (config_sync's configure(), P3.4b: it moved into kit.py, which owns those globals)
        import ast
        hits = []
        for m in kit.FROM_PIECES.values():
            with open(os.path.join(ROOT, "kit", "kitcore", "%s.py" % m), encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            own = set()
            for n in tree.body:
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    own.add(n.name)
                for t in (n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, (ast.AnnAssign, ast.AugAssign)) else []):
                    own |= {x.id for x in ast.walk(t) if isinstance(x, ast.Name)}
            hits += ["%s.py:%d %s" % (m, n.lineno, x) for n in ast.walk(tree) if isinstance(n, ast.Global)
                     for x in n.names if x not in own]
        self.assertEqual(hits, [])

    def test_no_piece_left_sets_a_moved_global(self):
        # the other way round: a piece still in kit.py's namespace that does `global X` for an X a module now owns sets
        # kit.X, which nothing reads (cli's `global NAMED_DB` after config_sync became a module: `--db` was ignored and
        # resume read the real board, cl16's leak marker, P3.4b)
        import ast
        files = [os.path.join(ROOT, "scripts", "kit.py")]
        own, trees = set(), []
        for f in files:
            with open(f, encoding="utf-8") as fh:
                tree = ast.parse(fh.read())
            trees.append((f, tree))
            for n in tree.body:
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    own.add(n.name)
                for t in (n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, (ast.AnnAssign, ast.AugAssign)) else []):
                    own |= {x.id for x in ast.walk(t) if isinstance(x, ast.Name)}
        hits = ["%s:%d %s" % (os.path.basename(f), n.lineno, x) for f, tree in trees for n in ast.walk(tree)
                if isinstance(n, ast.Global) for x in n.names if x not in own]
        self.assertEqual(hits, [])

    def test_every_global_a_former_piece_reads_exists(self):
        # a module made from a piece imports what it uses: a global its code reads that the module neither defines nor
        # imports raises NameError only when that line runs (a missed stdlib import, a kit name not read through K)
        import builtins
        import dis
        import importlib
        miss = []

        def codes(co):
            yield co
            for c in co.co_consts:
                if hasattr(c, "co_code"):
                    yield from codes(c)
        for m in kit.FROM_PIECES.values():
            mod = importlib.import_module("kitcore.%s" % m)
            with open(mod.__file__, encoding="utf-8") as fh:
                top = compile(fh.read(), mod.__file__, "exec")
            for co in codes(top):
                for ins in dis.get_instructions(co):
                    if ins.opname in ("LOAD_GLOBAL", "LOAD_NAME") and co is not top:
                        n = ins.argval if isinstance(ins.argval, str) else ins.argval[1] if isinstance(ins.argval, tuple) else str(ins.argval)
                        if n not in vars(mod) and not hasattr(builtins, n):
                            miss.append("%s: %s (%s)" % (m, n, co.co_name))
        self.assertEqual(sorted(set(miss)), [])

    def test_every_name_kit_py_reads_is_in_its_namespace(self):
        # kit.py's own code (its hooks' lambdas) read names of the pieces; one that went with a piece made a module is
        # read as _<module>.name, or the hook raises NameError at its call (_step_needs_review, P3.4b's launch)
        import ast
        import builtins
        with open(os.path.join(ROOT, "scripts", "kit.py"), encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
        loads = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
        local = {a.arg for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.Lambda)) for a in n.args.args}
        local |= {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
        self.assertEqual(sorted(x for x in loads - local - set(dir(builtins)) if x not in vars(kit)), [])

    def test_every_K_name_is_in_kits_namespace(self):
        # kitcore reads kit.py's names through landing.K("name"): a name that went with a piece made a module is read
        # from that module instead, or K raises KeyError at the call
        import re
        miss = []
        for f in glob.glob(os.path.join(ROOT, "kit", "kitcore", "*.py")) + glob.glob(os.path.join(ROOT, "kit", "*.py")):
            with open(f, encoding="utf-8") as fh:
                miss += ["%s: %s" % (os.path.basename(f), n) for n in sorted(set(re.findall(r'\bK\(\s*"(\w+)"\s*\)', fh.read())))
                         if n not in vars(kit)]
        self.assertEqual(miss, [])

    def test_their_names_are_patched_nowhere_through_kit(self):
        import re
        hits = []
        for m in kit.FROM_PIECES.values():
            with open(os.path.join(ROOT, "kit", "kitcore", "%s.py" % m), encoding="utf-8") as fh:
                names = [n.name for n in ast.parse(fh.read()).body if isinstance(n, (ast.FunctionDef, ast.ClassDef))]
            for f in glob.glob(os.path.join(ROOT, "tests", "*.py")):
                with open(f, encoding="utf-8") as fh:
                    text = fh.read()
                hits += ["%s: %s" % (os.path.basename(f), n) for n in names
                         if re.search(r"""patch\.object\(\s*(?:self\.)?kit\s*,\s*["']%s["']|kit\.%s\s*=[^=]"""
                                      r"""|setattr,\s*(?:self\.)?kit\s*,\s*["']%s["']""" % (n, n, n), text)]   # P3.4b: a cleanup put back on kit
                for m in re.finditer(r"patch\.multiple\(\s*(?:self\.)?kit\s*,(.*?)\)\s*(?:,|:|as)", text, re.S):
                    hits += ["%s: %s (patch.multiple)" % (os.path.basename(f), n) for n in names
                             if re.search(r"\b%s\s*=" % n, m.group(1))]
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
