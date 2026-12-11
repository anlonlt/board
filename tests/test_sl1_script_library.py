"""SL1: the script library. The scripts and runs sessions kept redoing become kit commands: the audit fill
(`kit.py audit --fill`), grep then sed (`kit.py look`); install seeds the library from the usage rows and the project's
own scripts; a throwaway script written again is read from the transcript as an R34 breach (Grow); each command names
the code that holds it, so a part extends it there (Refine).

    KIT_ROLE=owner python3 scripts/run_all_tests.py --keep-going test_sl1_script_library
"""
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "kit"))
import kit  # noqa: E402
import usage  # noqa: E402
try:                                         # under breaks (revert) the module is gone: each test fails, not the import
    from kitcore import library  # noqa: E402
except ImportError:
    library = None

PID = "p-sl1"
# the K1 audit-fill script of 2026-12-10, as its transcript holds it (trimmed to the parts that sign it)
K1_FILL = ("python3 - <<'EOF'\nimport re\np='.kit/run/form/k1-checks-that-check.audit.md'\nt=open(p).read()\n"
           "t=re.sub(r'x','y',t)\nopen(p,'w').write(t)\nprint(t.count('???'))\nEOF\n")
PL_FILL = ("cd /home/a/board/.claude/worktrees/pl && python3 - <<'EOF'\np='.kit/run/form/pl-pillars.audit.md'\n"
           "t=open(p).read()\nopen(p,'w').write(t)\nEOF\n")


def git(cwd, *a):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"] + list(a),
                          cwd=cwd, capture_output=True, text=True, check=True)


def need(t):
    if library is None:
        t.fail("no script library (kit/kitcore/library.py)")


class Repo(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="sl1-")
        self.addCleanup(shutil.rmtree, self.root, True)
        files = {
            "src/calc.py": "def add(a, b):\n    return a + b\n\n\ndef mul(a, b):\n    c = a\n    return c * b\n",
            "src/use.py": "from calc import mul\nprint(mul(2, 3))\n",
            "tests/test_calc.py": "from calc import mul\nassert mul(2, 3) == 6\n",
            ".kit/kitcore/calc.py": "def mul(a, b):\n    return a * b\n",
            "docs/notes.md": "mul is multiplication\n",
            ".gitignore": ".kit/run/\n",
        }
        for p, body in files.items():
            os.makedirs(os.path.dirname(os.path.join(self.root, p)) or self.root, exist_ok=True)
            with open(os.path.join(self.root, p), "w") as fh:
                fh.write(body)
        git(self.root, "init", "-q")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-qm", "init")
        self.writes = []
        for p in (mock.patch.object(kit, "ROOT", self.root),
                  mock.patch.object(kit._posts, "_get_post", lambda pid, db_path=None: {"title": pid}),
                  mock.patch.object(kit._steps, "_board_write", lambda *a, **k: self.writes.append(a) or True)):
            p.start()
            self.addCleanup(p.stop)

    def audit_text(self):
        with open(kit._goal_audit.audit_path(PID), encoding="utf-8") as fh:
            return fh.read()

    def run_kit(self, *argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = kit.main(list(argv))
        return rc, out.getvalue()


# ---------------------------------------------------------------- I1: the audit fill, one call

class Fill(Repo):
    def test_I1_fill_classes_every_hit_and_writes_the_tests_then_saves(self):
        """the K1/PL/S1j script in one call, through kit.py's command line (the cross entry)"""
        rc, out = self.run_kit("audit", PID, "--query", r"\bmul\b", "--fill", "--change", "src/calc.py",
                               "--helper", "tests/", "--rest", "out", "--test", "tests/test_calc.py::Mul [cross-entry]",
                               "--save")
        self.assertEqual(rc, 0, out)
        _q, hits, tests = kit._goal_audit._audit_parse(self.audit_text())
        cls = {(p, n): c for p, n, c, _ in hits}
        self.assertEqual(cls[("src/calc.py", 5)], "change")
        self.assertEqual(cls[("tests/test_calc.py", 1)], "helper")
        self.assertEqual(cls[(".kit/kitcore/calc.py", 1)], "out")       # the installed copy is out by default
        self.assertEqual(cls[("src/use.py", 1)], "out")                  # --rest
        self.assertNotIn("???", self.audit_text())
        self.assertEqual(tests, [("tests/test_calc.py::Mul", True)])
        self.assertEqual(len(self.writes), 1)                            # saved on the post
        self.assertEqual(self.writes[0][3]["audit"]["classes"], {"change": 1, "helper": 2, "out": 4})

    def test_stress_I1_path_line_beats_path_beats_glob_and_leftovers_refuse(self):
        kit._goal_audit.audit(PID, [r"\bmul\b"])
        rc, msg = kit._goal_audit.fill(PID, change=["src/*"], helper=["src/use.py"], out=["src/use.py:2"])
        self.assertEqual(rc, 1)                                          # tests/ and docs/ hits match nothing
        self.assertIn("left unclassed", msg)
        cls = {(p, n): c for p, n, c, _ in kit._goal_audit._audit_parse(self.audit_text())[1]}
        self.assertEqual(cls[("src/use.py", 2)], "out")                  # path:line
        self.assertEqual(cls[("src/use.py", 1)], "helper")               # exact path over the glob
        self.assertEqual(cls[("src/calc.py", 5)], "change")              # the glob
        self.assertEqual(cls[("tests/test_calc.py", 1)], "???")
        self.assertNotEqual(kit._goal_audit.audit(PID, save=True)[0], 0)  # still refused: nothing saved half classed
        self.assertEqual(self.writes, [])

    def test_stress_I1_a_query_added_later_keeps_classes_and_tests(self):
        kit._goal_audit.audit(PID, [r"\bmul\b"])
        kit._goal_audit.fill(PID, change=["src/"], rest="out", tests=["t::A [cross-entry]", "t::B"])
        kit._goal_audit.fill(PID, tests=["t::A [cross-entry]"])           # given twice: written once
        kit._goal_audit.audit(PID, [r"\bmul\b", r"\badd\b"])
        _q, hits, tests = kit._goal_audit._audit_parse(self.audit_text())
        self.assertEqual(tests, [("t::A", True), ("t::B", False)])
        cls = {(p, n): c for p, n, c, _ in hits}
        self.assertEqual(cls[("src/calc.py", 5)], "change")
        self.assertEqual(cls[("src/calc.py", 1)], "???")                  # the new query's hit is new
        self.assertEqual(kit._goal_audit.fill(PID, rest="helper")[0], 0)
        self.assertEqual(kit._goal_audit.fill(PID, rest="maybe")[0], 1)


# ---------------------------------------------------------------- I1: grep then sed, one call

class Look(Repo):
    def test_I1_look_prints_each_hit_with_its_lines(self):
        need(self)
        rc, out = self.run_kit("look", r"\bmul\b", "src", "--around", "1")
        self.assertEqual(rc, 0, out)
        self.assertIn("== src/calc.py (1 hit)", out)
        self.assertIn("     5: def mul(a, b):", out)
        self.assertIn("     6      c = a", out)                          # the line after
        self.assertIn("     4  ", out)                                   # the line before
        self.assertNotIn("tests/test_calc.py", out)                      # only under the paths given
        self.assertIn("== src/use.py (2 hits)", out)

    def test_stress_I1_look_def_overlaps_limit_and_nothing(self):
        need(self)
        rc, out = library.look(self.root, r"return c", ["src/calc.py"], whole_def=True)
        self.assertEqual(rc, 0)
        self.assertIn("     5  def mul(a, b):", out)
        self.assertIn("     7: ", out)
        self.assertNotIn("def add", out)                                 # the whole def, not its neighbour
        rc, out = library.look(self.root, r"mul|add", ["src/calc.py"], around=5)
        self.assertEqual(out.count("== src/calc.py"), 1)
        self.assertEqual(out.count("     5: "), 1)                       # overlapping spans merged, each line once
        rc, out = library.look(self.root, r".", [], around=0, limit=3)
        self.assertIn("stopped at 3 lines", out)
        rc, out = library.look(self.root, r"no_such_name_here", [])
        self.assertEqual(rc, 1)


# ---------------------------------------------------------------- I1: the seed at install and step 0

class Seed(Repo):
    ROWS = [{"session_id": "s%d" % i, "cmd_seq": [["sh:grep", 0.01], ["sh:sed", 0.01], ["kit.py done", 0]] +
             ([["git log", 0], ["git show", 0]] if i < 3 else []),
             "script_sigs": {".kit/run/form/*.audit.md": 1, "/tmp/*.csv": 1} if i < 2 else {}} for i in range(4)]

    def test_I1_seed_counts_the_covered_work_and_lists_the_rest(self):
        need(self)
        with open(os.path.join(self.root, "package.json"), "w") as fh:
            json.dump({"scripts": {"build": "tsc -p ."}}, fh)
        with open(os.path.join(self.root, "Makefile"), "w") as fh:
            fh.write("test:\n\tpytest\nX := 1\n")
        os.makedirs(os.path.join(self.root, "scripts"))
        with open(os.path.join(self.root, "scripts", "sync.py"), "w") as fh:
            fh.write('"""Sync the data folder."""\n')
        said = library.save(self.root, self.ROWS)
        self.assertIn("library:", said)
        lib = library.load(self.root)
        look = next(c for c in lib["commands"] if c["command"].startswith("kit.py look"))
        self.assertEqual(look["sessions"], 4)                            # grep > sed in 4 sessions
        self.assertEqual(look["by_hand"], 4)
        todo = [t.get("seq") for t in lib["todo"]]
        self.assertTrue(any(s and "git log > git show" in " > ".join(s) for s in todo), todo)   # 3 sessions: a fix item
        self.assertNotIn(["sh:grep", "sh:sed"], todo)                    # covered by look: never a fix item
        self.assertIn({"script": "/tmp/*.csv", "sessions": 2}, lib["todo"])
        self.assertNotIn(".kit/run/form/*.audit.md", [t.get("script") for t in lib["todo"]])   # covered by --fill
        cmds = [p["command"] for p in lib["project"]]
        self.assertEqual(cmds, ["npm run build", "make test", "scripts/sync.py"])
        rc, out = self.run_kit("library", "sync")
        self.assertEqual(rc, 0)
        self.assertIn("scripts/sync.py", out)
        self.assertNotIn("npm run build", out)

    def test_stress_I1_a_project_with_no_usage_rows_gets_the_kit_commands(self):
        need(self)
        t = os.path.join(self.root, "proj")
        os.makedirs(t)
        git(t, "init", "-q")
        said = library.save(t)                                           # as install calls it: rows read, none there
        self.assertTrue(said.startswith("library: %d commands, 0 fix items from 0 usage rows" % len(library.LIBRARY)), said)
        lib = library.load(t)
        self.assertEqual([c["sessions"] for c in lib["commands"]], [0] * len(library.LIBRARY))
        self.assertEqual(lib["project"], [])
        os.remove(os.path.join(t, library.LIBRARY_REL))
        self.assertIn("kit.py look", library.text(t))                    # read with no seed yet: drawn then


# ---------------------------------------------------------------- I2: grow, read from the transcript

def transcript(path, commands):
    with open(path, "w") as fh:
        for i, c in enumerate(commands):
            name, inp = c if isinstance(c, tuple) else ("Bash", {"command": c})
            fh.write(json.dumps({"type": "assistant", "timestamp": "2026-12-11T00:%02d:00Z" % i, "message": {
                "content": [{"type": "tool_use", "id": "t%d" % i, "name": name, "input": inp}]}}) + "\n")
            fh.write(json.dumps({"type": "user", "message": {"content": [
                {"type": "tool_result", "tool_use_id": "t%d" % i, "content": "ok"}]}}) + "\n")


class Grow(Repo):
    def test_I2_the_audit_fill_written_again_is_a_breach_on_the_usage_row(self):
        need(self)
        tp = os.path.join(self.root, "t.jsonl")
        transcript(tp, ["ls", K1_FILL, PL_FILL])
        row = usage.record(self.root, tp, role="part", session_id="sess-1")
        kinds = [b["kind"] for b in row.get("breaches") or []]
        self.assertEqual(kinds.count("a kit command redone by hand"), 1)  # once a session, the command named
        b = next(b for b in row["breaches"] if b["kind"] == "a kit command redone by hand")
        self.assertEqual(b["rule_id"], "R34")
        self.assertIn("audit <post> --fill", b["command"])
        self.assertEqual(row["script_sigs"], {".kit/run/form/*.audit.md": 2})

    def test_stress_I2_a_new_script_is_free_twice_and_a_breach_the_third_session(self):
        need(self)
        csv = ("python3 - <<'EOF'\nimport json\nout = '/tmp/job-%d/report.csv'\nwith open(out, 'w') as fh:\n"
               "    fh.write('x')\nEOF\n")
        for i in range(3):
            tp = os.path.join(self.root, "t%d.jsonl" % i)
            transcript(tp, [csv % i, ("Write", {"file_path": "/tmp/x/fix%d.py" % i,
                                                "content": "import pathlib\npathlib.Path('/tmp/q/r.csv').write_text('1')"})])
            row = usage.record(self.root, tp, role="part", session_id="sess-%d" % i)
            again = [b for b in row.get("breaches") or [] if b["kind"] == "a script written again"]
            self.assertEqual(len(again), 1 if i == 2 else 0, (i, row.get("breaches")))
        self.assertEqual(again[0]["shape"], "/tmp/*.csv")
        self.assertEqual(again[0]["sessions"], 3)
        self.assertEqual(again[0]["rule_id"], "R34")
        # an edit of the project's own source by a script is an edit, never a throwaway script
        self.assertEqual(library.script_sig("Bash", {"command": "python3 - <<'EOF'\np='kit/x.py'\nopen(p,'w')\nEOF"}), "")
        # a script under a worktree's prefix signs as the same file
        self.assertEqual(library.norm_path("/h/b/.claude/worktrees/k1/.kit/run/form/k1-a.audit.md"),
                         ".kit/run/form/*.audit.md")


# ---------------------------------------------------------------- I3: refine, each command where its code is

class Refine(unittest.TestCase):
    def test_I3_each_library_command_names_live_code_and_the_index_finds_it(self):
        need(self)
        idx = kit._index.commands_text("all")
        for row in library.LIBRARY:
            f, anchor = row["where"].split("#", 1)
            with open(os.path.join(ROOT, f), encoding="utf-8") as fh:
                self.assertIn(anchor, fh.read(), row["where"])
            self.assertIn(" ".join(row["command"].split()[:2]), idx)
        self.assertIn("--fill", kit._index.commands_text("audit"))
        self.assertIn("kit.py look", kit._index.commands_text("grep"))

    def test_stress_I3_a_run_is_covered_only_by_its_whole_set_of_keys(self):
        need(self)
        self.assertEqual(library.covering(["sh:grep", "sh:sed", "sh:grep"])["command"].split()[1], "look")
        self.assertIsNone(library.covering(["sh:grep", "tests"]))         # a key the command does not replace
        self.assertIsNone(library.covering(["sh:grep", "sh:grep"]))       # one key alone is no run
        self.assertIsNotNone(library.covering_script(".kit/run/form/*.audit.md"))
        self.assertIsNone(library.covering_script(".kit/run/form/*.md"))


if __name__ == "__main__":
    unittest.main()
