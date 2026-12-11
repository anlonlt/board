"""D21: no test checks the total or the exact set of rows of a shared log, only its own case's rows.

A shared log is one that other rules also write: the breach rows (scripts/usage.py, FL1) and this repo's live redo log.
A log the test writes whole in its own temp dir (usage rows it recorded, redo rows of its own steps) is its own.
The lint reads tests/*.py with ast and names file:line of each assertEqual-like call (or assertFalse) whose argument
reads one of SHARED, unless that argument keeps only the test's own rows (a comprehension with an `if` that is not a
`not in`). It follows local names and local functions that return such a read.
"""
import ast
import glob
import os
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# the readers of a shared log: each returns rows that other rules also write
SHARED = {
    "breaches", "_turn_breaches", "_runs_and_filters", "_closing_breaches",   # scripts/usage.py: every breach kind
    "breaches_read", "breach_lines",                                          # kit/kitcore/distil.py: FL1's read
}
LIVE = {"redo_rows", "redo_causes", "redo_week_lines"}                        # kit/kitcore/redo.py, with no root
SHARED_KEYS = {"breaches"}                                    # row["breaches"] or row.get("breaches") of a usage row
ASSERTS = {"assertEqual", "assertListEqual", "assertCountEqual", "assertSetEqual", "assertTupleEqual",
           "assertDictEqual", "assertFalse"}


def _name(f):
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""


def _own_filter(node):
    """A comprehension that keeps rows by what they are (`if k in OWN`, `if b["kind"] == ...`), not one that only drops
    some (`not in`), keeps the test's own rows; so does `rows.count(<its kind>)`."""
    for c in ast.walk(node):
        if isinstance(c, ast.Call) and _name(c.func) == "count" and c.args and isinstance(c.args[0], ast.Constant):
            return True
        if isinstance(c, (ast.ListComp, ast.SetComp, ast.GeneratorExp, ast.DictComp)):
            for g in c.generators:
                for cond in g.ifs:
                    if not (isinstance(cond, ast.UnaryOp) and isinstance(cond.op, ast.Not)) and not (
                            isinstance(cond, ast.Compare) and any(isinstance(o, ast.NotIn) for o in cond.ops)):
                        return True
    return False


def _reads(node, names, funcs, clean=frozenset()):
    """Does the expression read a shared log, directly or through a tainted local name or function, without keeping
    only its own rows (an own filter, or a local function that is one)?"""
    if _own_filter(node):
        return False
    todo = [node]
    while todo:
        c = todo.pop()
        if isinstance(c, ast.Call) and _name(c.func) in clean:
            continue
        if isinstance(c, ast.Call) and (_name(c.func) in SHARED | funcs or _live(c)):
            return True
        if isinstance(c, ast.Name) and c.id in names:
            return True
        if isinstance(c, ast.Subscript) and isinstance(c.slice, ast.Constant) and c.slice.value in SHARED_KEYS:
            return True
        if (isinstance(c, ast.Call) and _name(c.func) == "get" and c.args and isinstance(c.args[0], ast.Constant)
                and c.args[0].value in SHARED_KEYS):
            return True
        todo.extend(ast.iter_child_nodes(c))
    return False


def _live(call):
    """A redo reader called with no root reads this repo's live log, which every step writes."""
    return _name(call.func) in LIVE and not call.args and not any(k.arg == "root" for k in call.keywords)


def _clean_funcs(tree):
    """Local functions that keep only their caller's own rows: `def own(rows): return [r for r in rows if ...]`."""
    return {fn.name for fn in ast.walk(tree) if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef))
            and any(isinstance(r, ast.Return) and r.value is not None and _own_filter(r.value) for r in ast.walk(fn))}


def _tainted_names(fn, funcs, clean=frozenset()):
    names, grew = set(), True
    while grew:
        grew = False
        for n in ast.walk(fn):
            if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value is not None and _reads(n.value, names, funcs, clean):
                for t in (n.targets if isinstance(n, ast.Assign) else [n.target]):
                    for x in ast.walk(t):
                        if isinstance(x, ast.Name) and x.id not in names:
                            names.add(x.id)
                            grew = True
    return names


def _tainted_funcs(tree, clean=frozenset()):
    """Local functions and methods whose return reads a shared log (e.g. a `kinds()` helper over usage.breaches)."""
    fns = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    funcs, grew = set(), True
    while grew:
        grew = False
        for fn in fns:
            if fn.name in funcs:
                continue
            names = _tainted_names(fn, funcs, clean)
            if any(isinstance(r, ast.Return) and r.value is not None and _reads(r.value, names, funcs, clean)
                   for r in ast.walk(fn)):
                funcs.add(fn.name)
                grew = True
    return funcs


def offences(path):
    """[(line, assert name)] of the asserts in `path` that fix a shared log's rows."""
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), path)
    clean = _clean_funcs(tree)
    funcs = _tainted_funcs(tree, clean)
    out = []
    for fn in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
        if fn.name in funcs and not fn.name.startswith("test"):
            continue                                       # the helper itself is fine: its callers' asserts are read
        names = _tainted_names(fn, funcs, clean)
        for c in ast.walk(fn):
            if isinstance(c, ast.Call) and _name(c.func) in ASSERTS:
                if any(_reads(a, names, funcs, clean) for a in c.args[:2]):
                    out.append((c.lineno, _name(c.func)))
    return sorted(set(out))


class NoFixedCounts(unittest.TestCase):
    def test_no_test_fixes_a_shared_logs_rows(self):
        found = []
        for p in sorted(glob.glob(os.path.join(ROOT, "tests", "*.py"))):
            if os.path.basename(p) == os.path.basename(__file__):
                continue
            found += ["%s:%d %s" % (os.path.relpath(p, ROOT), ln, a) for ln, a in offences(p)]
        self.assertFalse(found, "D21: check the case's own rows, not every row of a shared log:\n" + "\n".join(found))

    def test_it_finds_a_planted_one(self):
        planted = '''
import unittest
from scripts import usage

class T(unittest.TestCase):
    def kinds(self, tp):
        return [b["kind"] for b in usage.breaches(tp)]

    def kinds_but_k1(self, tp):
        return [b["kind"] for b in usage.breaches(tp) if b["kind"] not in {"x"}]

    def test_exact(self):
        self.assertEqual(self.kinds("t"), ["suite rerun with nothing changed"])

    def test_none(self):
        b = usage.breaches("t")
        self.assertEqual(len(b), 0)

    def test_dropped_some(self):
        self.assertEqual(self.kinds_but_k1("t"), [])

    def test_row(self):
        row = usage.record("r", "t")
        self.assertEqual([b["kind"] for b in row["breaches"]], ["a"])

    def test_row_get(self):
        self.assertEqual(len(row.get("breaches") or []), 1)

    def test_live_redo_log(self):
        self.assertEqual(len(redo.redo_rows()), 7)

    def test_own_is_fine(self):
        self.assertEqual([k for k in self.kinds("t") if k in {"same test rerun"}], [])
        self.assertIn("same test rerun", self.kinds("t"))
        self.assertEqual(own(usage.breaches("t")), [])
        self.assertEqual(len(redo.redo_rows(self.d)), 1)
        self.assertEqual(self.kinds("t").count("same test rerun"), 1)


def own(rows):
    return [r for r in rows if r["kind"] in {"same test rerun"}]
'''
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "test_planted.py")
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(planted)
            got = offences(p)
        self.assertEqual([ln for ln, _a in got], [13, 17, 20, 24, 27, 30])


if __name__ == "__main__":
    unittest.main()
