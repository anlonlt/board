"""D21C: no test grows its asserts of a sentence; each suite's count is kept in a baseline that only shrinks.

The owner, 2026-12-12: "Didn't we establish that tests don't rely on text or row numbers?" (D21). A test asserts the
facts its own case makes (a --json field, a file present, its own row present), never a sentence of output, a doc or
the ledger, which any rewording or new rule changes.

A sentence, here: a string literal (or the literal parts of an f-string or a `%` format) of more than 12 characters
with a space inside, compared by an assert: the first two arguments of assertIn, assertNotIn, assertEqual,
assertNotEqual, assertRegex, assertNotRegex, assertMultiLineEqual, assertCountEqual, assertListEqual; the first of
assertTrue and assertFalse; the condition of a bare `assert`. An assert's message is never read. A sentence the same
file also writes outside its asserts (a title it sets, a line it puts in a fixture) is the test's own input: a fact
of its own case, not counted. A docstring is not input.

A read of this repo's own ledger or docs counts too, once a line: os.path.join(ROOT, ".board" | "docs" | "AGENTS.md" |
"CLAUDE.md" | "README.md", ...) or ROOT / one of them (ROOT, REPO or REPO_ROOT): any new rule or rewording there
changes what the test sees. A test builds the ledger or doc it needs in its own temp dir.

The baseline: tests/fixed_text/<suite>.txt holds the count a suite still has (no file: none allowed). A suite above
its baseline is refused with each line named; one below it is refused too, so the drop is written down:

    python3 -I tests/test_d21c_no_fixed_text.py --write      # rewrite the baseline from the tree
    python3 -m unittest tests.test_d21c_no_fixed_text -v
"""
import ast
import glob
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.path.join(ROOT, "tests", "fixed_text")
BEFORE = "9d5f6fd82"      # main before D21C
START = 1436            # sentence asserts and ledger/doc reads in tests/*.py on main at 9d5f6fd82 (2026-12-12), by this lint
MIN_LEN = 12
TWO = {"assertIn", "assertNotIn", "assertEqual", "assertNotEqual", "assertRegex", "assertNotRegex",
       "assertMultiLineEqual", "assertCountEqual", "assertListEqual"}
ONE = {"assertTrue", "assertFalse"}
# the suites red most often on main (LD's count, the task of D21C): converted first, none may come back
CONVERTED = ("test_em2_ledger_checks", "test_install_present_runtimes", "test_cl16_board_in_git",
             "test_lg3_done_iterations", "test_ia1_integrated", "test_cl54_prompt_from_post")


# calls that compare text (their literal is a sentence the test expects) or only gather the comparisons; any other call
# inside an assert takes its literal as input (`self.assertEqual(run(["a refusal of its own"]), [False])`)
COMPARE = {"startswith", "endswith", "find", "rfind", "index", "count", "search", "match", "fullmatch", "findall",
           "any", "all", "sorted", "set", "list", "tuple", "len", "str", "filter", "next", "join", "strip", "lower"}


def _texts(node):
    """The literal text pieces an assert compares under `node`: string constants, each f-string's literal parts
    joined; never one that is the argument of a call that is not a comparison (it is that call's input)."""
    todo = [node]
    while todo:
        c = todo.pop()
        if isinstance(c, ast.Call):
            f = c.func.attr if isinstance(c.func, ast.Attribute) else getattr(c.func, "id", "")
            if f not in COMPARE:
                todo.append(c.func)                     # `"x".join(...)`, `obj.method` itself: still read
                continue
        if isinstance(c, ast.Constant) and isinstance(c.value, str):
            yield c.value
        elif isinstance(c, ast.JoinedStr):
            yield "".join(v.value for v in c.values if isinstance(v, ast.Constant) and isinstance(v.value, str))
            continue
        todo.extend(ast.iter_child_nodes(c))


def _sentence(s):
    s = s.strip()
    return len(s) > MIN_LEN and " " in s


def _docstrings(tree):
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.body:
            first = n.body[0]
            if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
                out.add(id(first.value))
    return out


def _compared(tree):
    """[(node, the argument nodes an assert compares)] for every assert call and bare assert in the tree."""
    out = []
    for c in ast.walk(tree):
        if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute):
            if c.func.attr in TWO:
                out.append((c, c.args[:2]))
            elif c.func.attr in ONE:
                out.append((c, c.args[:1]))
        elif isinstance(c, ast.Assert):
            out.append((c, [c.test]))
    return out


ROOTS = {"ROOT", "REPO", "REPO_ROOT"}
SHARED_FILES = {".board", "docs", "AGENTS.md", "CLAUDE.md", "README.md"}


def _shared_reads(tree):
    """[(line, what)] of each join of a repo root with its ledger or docs (`os.path.join(ROOT, ".board", ...)`,
    `ROOT / "docs"`)."""
    out = []
    for c in ast.walk(tree):
        a = b = None
        if isinstance(c, ast.Call) and getattr(c.func, "attr", getattr(c.func, "id", "")) in ("join", "joinpath", "Path") \
                and len(c.args) >= 2:
            a, b = c.args[0], c.args[1]
        elif isinstance(c, ast.BinOp) and isinstance(c.op, ast.Div):
            a, b = c.left, c.right
        if isinstance(a, ast.Call) and getattr(a.func, "id", "") == "Path" and a.args:
            a = a.args[0]                                            # Path(ROOT) / "docs"
        if isinstance(a, ast.Name) and a.id in ROOTS and isinstance(b, ast.Constant) and b.value in SHARED_FILES:
            out.append((c.lineno, "reads %s/%s" % (a.id, b.value)))
    return out


def offences(path):
    """[(line, text)] of the sentences `path` asserts that it did not write itself, and its reads of the real ledger
    or docs."""
    with open(path, encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), path)
    asserts = _compared(tree)
    inside = {id(x) for node, _ in asserts for x in ast.walk(node)}
    docs = _docstrings(tree)
    own = [c.value for c in ast.walk(tree) if isinstance(c, ast.Constant) and isinstance(c.value, str)
           and id(c) not in inside and id(c) not in docs]
    out = set()
    for node, args in asserts:
        for a in args:
            for s in _texts(a):
                if _sentence(s) and not any(s in o for o in own):
                    out.add((node.lineno, s.strip()[:60]))
    out.update(_shared_reads(tree))
    return sorted(out)


def suites(root=ROOT):
    return sorted(glob.glob(os.path.join(root, "tests", "*.py")))


def counts(root=ROOT):
    return {os.path.basename(p)[:-3]: len({ln for ln, _ in offences(p)}) for p in suites(root)}


def baseline(base=BASE):
    out = {}
    for p in glob.glob(os.path.join(base, "*.txt")):
        with open(p, encoding="utf-8") as fh:
            out[os.path.basename(p)[:-4]] = int(fh.read().split()[0])
    return out


def write(root=ROOT, base=BASE):
    """Rewrite the baseline from the tree: one file per suite that still asserts a sentence."""
    os.makedirs(base, exist_ok=True)
    now = {k: v for k, v in counts(root).items() if v}
    for p in glob.glob(os.path.join(base, "*.txt")):
        if os.path.basename(p)[:-4] not in now:
            os.remove(p)
    for k, v in now.items():
        with open(os.path.join(base, k + ".txt"), "w", encoding="utf-8") as fh:
            fh.write("%d\n" % v)
    return now


def problems(root=ROOT, base=BASE):
    """What the lint refuses, as facts: {"suite", "kind": above|below|orphan, "count", "baseline", "lines"}: a suite
    above its baseline (each line named), one below it (the drop not written), a baseline of no suite."""
    now, was = counts(root), baseline(base)
    out = []
    for k, n in sorted(now.items()):
        b = was.get(k, 0)
        if n != b:
            lines = offences(os.path.join(root, "tests", k + ".py")) if n > b else []
            out.append({"suite": k, "kind": "above" if n > b else "below", "count": n, "baseline": b, "lines": lines})
    out += [{"suite": k, "kind": "orphan", "count": 0, "baseline": was[k], "lines": []} for k in sorted(set(was) - set(now))]
    return out


def say(p):
    """One problem in words, for the refusal."""
    if p["kind"] == "above":
        return "%s asserts %d sentence(s), baseline %d (D21: assert its own facts, not a sentence):\n%s" % (
            p["suite"], p["count"], p["baseline"], "\n".join("  %s:%d %r" % (p["suite"], ln, s) for ln, s in p["lines"]))
    if p["kind"] == "below":
        return ("%s is down to %d from its baseline %d: write the drop with "
                "`python3 -I tests/test_d21c_no_fixed_text.py --write`" % (p["suite"], p["count"], p["baseline"]))
    return "tests/fixed_text/%s.txt names no suite" % p["suite"]


def _tree(files):
    """A throwaway repo shape: tests/<name>.py for each {name: source}, and its baseline dir."""
    d = tempfile.mkdtemp(prefix="d21c-")
    os.makedirs(os.path.join(d, "tests"))
    for name, src in files.items():
        with open(os.path.join(d, "tests", name + ".py"), "w", encoding="utf-8") as fh:
            fh.write(src)
    return d, os.path.join(d, "tests", "fixed_text")


GROWN = '''
import unittest
class T(unittest.TestCase):
    def test_x(self):
        out = run()
        self.assertIn("the post is not on the board yet", out)
'''


class Lint(unittest.TestCase):
    def tmp(self, files):
        d, b = _tree(files)
        self.addCleanup(shutil.rmtree, d, True)
        return d, b

    def test_I1_a_new_sentence_assert_is_refused_with_its_line(self):
        d, b = self.tmp({"test_a": GROWN})
        p = problems(d, b)
        self.assertEqual([(x["suite"], x["kind"], [ln for ln, _ in x["lines"]]) for x in p], [("test_a", "above", [6])])
        write(d, b)
        self.assertEqual(problems(d, b), [])
        with open(os.path.join(d, "tests", "test_a.py"), "a") as fh:
            fh.write('        self.assertEqual(out, "a second sentence of output")\n')
        self.assertEqual(len(problems(d, b)), 1, "one more than its baseline")

    def test_stress_I1_every_shape_of_a_sentence_counts(self):
        src = '''
import unittest
class T(unittest.TestCase):
    def test_x(self):
        """the post is not on the board yet: this docstring is not input"""
        out, n = run(), 3
        assert "quiet 134 min since" in out
        self.assertTrue(out.startswith("prompt(CL99): regenerated"), "a message is never read, even a long one")
        self.assertIn(f"{n} commit(s) not in HEAD", out)
        self.assertIn("kit.py launch %s now" % n, out)
        self.assertIn("the post is not on the board yet", out)
        self.assertIn("short", out)
        self.assertIn("no_space_at_all_but_long", out)
        self.assertEqual(run(["an input of its own, not compared"]), [False])
        self.assertEqual(len(out), 3, "a long message, not compared")
'''
        d, b = self.tmp({"test_s": src})
        lines = [ln for ln, _ in offences(os.path.join(d, "tests", "test_s.py"))]
        self.assertEqual(lines, [7, 8, 9, 10, 11])

    def test_I2_a_sentence_the_test_wrote_itself_is_its_own_fact(self):
        src = '''
import unittest
class T(unittest.TestCase):
    def test_x(self):
        put({"title": "written where no server runs", "body": "line one\\nthe owner said go ahead"})
        self.assertEqual(get()["title"], "written where no server runs")
        self.assertIn("the owner said go ahead", get()["body"])
'''
        d, b = self.tmp({"test_own": src})
        self.assertEqual(offences(os.path.join(d, "tests", "test_own.py")), [])

    def test_stress_I2_a_sentence_only_in_a_message_or_docstring_is_not_input(self):
        src = '''
import unittest
class T(unittest.TestCase):
    """the read is not at the instant asked"""
    def test_x(self):
        self.assertTrue(ok(), "the read is not at the instant asked")
        self.assertIn("the read is not at the instant asked", out())
'''
        d, b = self.tmp({"test_msg": src})
        self.assertEqual([ln for ln, _ in offences(os.path.join(d, "tests", "test_msg.py"))], [7])

    def test_I1_a_read_of_the_real_ledger_or_a_doc_counts(self):
        src = '''
import os
from pathlib import Path
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MEM = os.path.join(ROOT, ".board", "memory")
DOC = Path(ROOT) / "docs"
PRINCIPLES = ROOT / "docs"
OWN = os.path.join(ROOT, "tests", "fixtures")
'''
        d, b = self.tmp({"test_r": src})
        self.assertEqual([ln for ln, _ in offences(os.path.join(d, "tests", "test_r.py"))], [5, 6, 7])

    def test_I3_a_drop_must_be_written_and_a_lost_suite_leaves_no_baseline(self):
        d, b = self.tmp({"test_a": GROWN, "test_b": GROWN})
        write(d, b)
        with open(os.path.join(d, "tests", "test_a.py"), "w") as fh:
            fh.write(GROWN.replace("the post is not on the board yet", "x"))
        os.remove(os.path.join(d, "tests", "test_b.py"))
        p = problems(d, b)
        self.assertEqual(sorted((x["suite"], x["kind"], x["count"]) for x in p),
                         [("test_a", "below", 0), ("test_b", "orphan", 0)])
        write(d, b)
        self.assertEqual((problems(d, b), os.listdir(b)), ([], []))

    def test_stress_I3_a_hand_raised_baseline_is_refused(self):
        d, b = self.tmp({"test_a": GROWN})
        write(d, b)
        with open(os.path.join(b, "test_a.txt"), "w") as fh:
            fh.write("5\n")
        self.assertEqual([x["kind"] for x in problems(d, b)], ["below"], "a baseline above the count hides growth")

    def test_I5_this_repo_is_at_its_baseline_and_below_the_start(self):
        """[goal] this repo's real tests: none above its baseline, the total down from the start, the red six at 0."""
        self.assertEqual([say(p) for p in problems()], [])
        now = counts()
        self.assertLess(sum(now.values()), START)
        self.assertEqual({k: now[k] for k in CONVERTED}, {k: 0 for k in CONVERTED})

    def test_stress_I5_each_converted_suite_has_no_baseline_file(self):
        """A converted suite has no baseline to hide behind: one sentence added there is refused at once, by line."""
        self.assertEqual([k for k in CONVERTED if os.path.exists(os.path.join(BASE, k + ".txt"))], [])
        self.assertTrue(set(CONVERTED) <= set(counts()), "a converted suite is gone")
        self.assertEqual({k: offences(os.path.join(ROOT, "tests", k + ".py")) for k in CONVERTED},
                         {k: [] for k in CONVERTED})


# FT1: the suites that grew past their baseline after D21C landed (each land since was merged on the owner's order
# without land's suite run, D17, so this lint never ran on them), with their count at D21C (none listed: 0)
LEAKED = ("test_dl1_done_land", "test_em5_one_rule_per_topic", "test_fl1_file_lease", "test_ld_land_only",
          "test_ledger_decide_conflicts", "test_lf2_entry_files", "test_lg4_loop_guard", "test_lr3_landed",
          "test_nr1_class_fix", "test_r1j_runtime_parity", "test_red_scope", "test_rg1_router_saves",
          "test_rs1_role_substeps", "test_ts1_no_full_suite")
AT_D21C = {"test_em5_one_rule_per_topic": 8, "test_ld_land_only": 20, "test_ts1_no_full_suite": 9}


class FT1Backport(unittest.TestCase):
    """FT1 (the owner, 2026-12-12: "shouldn't new rules and job always be backported when possible?"): the asserts
    that leaked in after D21C are converted first, so the ratchet holds on this tree again."""

    def test_I1_each_suite_that_grew_after_d21c_is_back_at_or_under_its_d21c_count(self):
        now = counts()
        self.assertEqual({k: now[k] for k in LEAKED if now[k] > AT_D21C.get(k, 0)}, {})

    def test_stress_I1_a_suite_at_zero_at_d21c_keeps_no_baseline_to_hide_behind(self):
        """A suite that had none at D21C has none now and no baseline file: one sentence added is refused by line."""
        now = counts()
        self.assertEqual(sorted(set(LEAKED) - set(now)), [], "a leaked suite is gone")
        zero = [k for k in LEAKED if not AT_D21C.get(k)]
        self.assertEqual({k: now[k] for k in zero if now[k]}, {})
        self.assertEqual([k for k in zero if os.path.exists(os.path.join(BASE, k + ".txt"))], [])


def _git(cwd, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"] + list(a),
                          cwd=cwd, capture_output=True, text=True)


class D30Backport(unittest.TestCase):
    """D30 (asked by orchestrator 15 for this step; the owner, 2026-12-12: "shouldn't new rules and job always be
    backported when possible?"): done refuses a branch that adds a new baseline of old cases and converts none of them,
    unless its post names the backport step."""

    def repo(self, convert=False, baseline=True):
        d = tempfile.mkdtemp(prefix="d30-")
        self.addCleanup(shutil.rmtree, d, True)
        _git(d, "init", "-q", "-b", "main")
        os.makedirs(os.path.join(d, "tests"))
        with open(os.path.join(d, "tests", "test_old.py"), "w") as fh:
            fh.write("x = 1\n")
        _git(d, "add", "-A")
        _git(d, "commit", "-q", "-m", "trunk")
        _git(d, "checkout", "-q", "-b", "lint9")
        with open(os.path.join(d, "tests", "test_new_lint.py"), "w") as fh:
            fh.write("y = 1\n")
        if baseline:
            os.makedirs(os.path.join(d, "tests", "new_baseline"))
            with open(os.path.join(d, "tests", "new_baseline", "test_old.txt"), "w") as fh:
                fh.write("3\n")
        if convert:
            with open(os.path.join(d, "tests", "test_old.py"), "w") as fh:
                fh.write("x = 2\n")
        _git(d, "add", "-A")
        _git(d, "commit", "-q", "-m", "lint")
        return d

    def missing(self, d, **post):
        sys.path.insert(0, os.path.join(ROOT, "kit"))
        try:
            from kitcore import landing
        finally:
            sys.path.remove(os.path.join(ROOT, "kit"))
        return landing.backport_missing(dict({"branch": "lint9"}, **post), d, "lint9-post")

    def test_I7_a_new_baseline_that_converts_nothing_is_refused(self):
        refusal = self.missing(self.repo())
        self.assertEqual(len(refusal), 1, refusal)
        self.assertIn("tests/new_baseline", refusal[0])
        self.assertIn("lint9-post", refusal[0])

    def test_stress_I7_a_conversion_or_a_named_backport_passes_and_no_baseline_is_not_asked(self):
        self.assertEqual(self.missing(self.repo(convert=True)), [])
        self.assertEqual(self.missing(self.repo(), backport="lint9-backport"), [])
        self.assertEqual(self.missing(self.repo(baseline=False)), [])
        self.assertEqual(len(self.missing(self.repo(), backport="  ")), 1, "a blank name opens nothing")

    def test_I7_this_step_passes_its_own_check(self):
        """[goal] this branch: it adds tests/fixed_text/ and converts six suites, so done lets it through."""
        if _git(ROOT, "rev-parse", "-q", "--verify", "d21c").returncode:
            self.skipTest("the d21c branch is not here")
        self.assertEqual(self.missing(ROOT, branch="d21c"), [])


# I4: rewordings a converted suite must survive, in kit/ and .kit/ of a copy: messages these suites read before D21C
REWORD = [
    ("FAILED at sync-db", "FAILED during sync-db"),
    ("not on branch", "missing from branch"),
    ("board read from its git copy", "board taken from its git copy"),
    ("quiet %d min", "silent %d min"),
    ("KEPT (not the kit's, or changed since)", "KEPT (changed by the project)"),
    ("changed since, so not removed", "changed by the project, left in place"),
    ("commit(s) not in HEAD", "commit(s) missing from HEAD"),
    ("no commit on any branch", "no commit on a branch"),
    ("left out: ", "skipped: "),
    ("prompt differs from its post", "prompt is not its post"),
    ("finished step(s)", "step(s) finished"),
    ("real board's port 8765", "port 8765 of the real board"),
    ("DID NOT START", "NOT STARTED"),
    ("NOT LAUNCH", "NO LAUNCH"),
    ("REFUSED (D6)", "D6 REFUSES"),
    ("NOT recorded", "not written"),
    ("nothing to revert", "no revert to do"),
    ("filled by the kit", "the kit filled"),
    ("never a third redo", "no third redo"),
    ("merged origin/board-mirror post by post", "merged each post of origin/board-mirror"),
    ("regenerated, the post changed", "rewritten, its post changed"),
    ("says a task its post", "holds a task its post"),
]


def edited_copy(dest):
    """A copy of this work tree (its git history too) with three unrelated edits: every live ledger entry reworded and
    one rule added, every doc given a line, and the messages of REWORD reworded in the kit's code."""
    shutil.copytree(ROOT, dest, symlinks=True, ignore=shutil.ignore_patterns("run", "board_data", "__pycache__"))
    sys.path.insert(0, os.path.join(dest, "kit"))
    try:
        import importlib
        led = importlib.import_module("ledger")
        importlib.reload(led)
        mem = os.path.join(dest, ".board", "memory")
        entries = led.load_entries(mem)
        for e in entries:
            if e.get("status") in led.LIVE and e.get("summary"):
                e["summary"] = "Reworded: " + e["summary"]
        led.save_entries(mem, entries)
        led.observe(mem, "An unrelated rule added by the D21C test", kind="rule", enforced_by="review")
    finally:
        sys.path.remove(os.path.join(dest, "kit"))
        sys.modules.pop("ledger", None)
    for p in glob.glob(os.path.join(dest, "docs", "**", "*.md"), recursive=True) + [os.path.join(dest, "AGENTS.md")]:
        with open(p, "a", encoding="utf-8") as fh:
            fh.write("\nAn unrelated line added by the D21C test.\n")
    changed = 0
    for top in ("kit", ".kit", "scripts"):
        for p in glob.glob(os.path.join(dest, top, "**", "*.py"), recursive=True):
            with open(p, encoding="utf-8") as fh:
                src = fh.read()
            new = src
            for old, rep in REWORD:
                new = new.replace(old, rep)
            if new != src:
                changed += 1
                with open(p, "w", encoding="utf-8") as fh:
                    fh.write(new)
    return changed


class UnrelatedEdits(unittest.TestCase):
    """I4 (the check of the task): each converted suite passes on a copy where the ledger, the docs and the wording
    of the messages it used to read were all changed; run there as its own process, the way the runner runs it."""

    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp(prefix="d21c-edit-")
        cls.tree = os.path.join(cls.d, "board")
        cls.changed = edited_copy(cls.tree)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.d, True)

    def run_suite(self, name):
        env = {k: v for k, v in os.environ.items() if not k.startswith("KIT_BOARD")}
        r = subprocess.run([sys.executable, "-m", "unittest", "tests." + name], cwd=self.tree, env=env,
                           capture_output=True, text=True, timeout=600)
        self.assertEqual(r.returncode, 0, "%s red after unrelated edits:\n%s" % (name, r.stderr[-3000:]))

    def test_I4_the_edits_reached_the_copy(self):
        self.assertGreater(self.changed, 0, "no message was reworded: REWORD no longer matches the kit")
        mem = os.path.join(self.tree, ".board", "memory")                  # LF2: one file per entry, or the one file
        files = glob.glob(os.path.join(mem, "ledger", "*.md")) or [os.path.join(mem, "ledger.md")]
        text = "".join(open(f, encoding="utf-8").read() for f in files)
        self.assertIn("Reworded: ", text)

    def test_stress_I4_the_old_suites_go_red_on_the_same_copy(self):
        """The copy is not toothless: main's versions from before D21C, which read sentences and the real ledger, fail
        there (install's and ia1's old faults, a new hook and the live board, are not among these edits)."""
        red = []
        for name in ("test_em2_ledger_checks", "test_lg3_done_iterations", "test_cl54_prompt_from_post"):
            old = subprocess.run(["git", "-C", ROOT, "show", "%s:tests/%s.py" % (BEFORE, name)], capture_output=True,
                                 text=True)
            if old.returncode:
                self.skipTest("%s is not in this clone's history" % BEFORE)
            with open(os.path.join(self.tree, "tests", "old_" + name + ".py"), "w", encoding="utf-8") as fh:
                fh.write(old.stdout)
            r = subprocess.run([sys.executable, "-m", "unittest", "tests.old_" + name], cwd=self.tree,
                               capture_output=True, text=True, timeout=600)
            red.append(r.returncode != 0)
        self.assertEqual(red, [True, True, True])

    def test_I4_em2(self):
        self.run_suite("test_em2_ledger_checks")

    def test_I4_install_present_runtimes(self):
        self.run_suite("test_install_present_runtimes")

    def test_I4_cl16(self):
        self.run_suite("test_cl16_board_in_git")

    def test_I4_lg3(self):
        self.run_suite("test_lg3_done_iterations")

    def test_I4_ia1(self):
        self.run_suite("test_ia1_integrated")

    def test_I4_cl54(self):
        self.run_suite("test_cl54_prompt_from_post")


if __name__ == "__main__":
    if "--write" in sys.argv:
        now = write()
        print("tests/fixed_text: %d suite(s), %d sentence assert(s)" % (len(now), sum(now.values())))
    else:
        unittest.main()
