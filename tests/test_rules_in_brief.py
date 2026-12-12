"""P4.1 step 5 (CLEANUP-PLAN, m12): "Nothing is hidden because a test exists. The brief always shows every active `R*` and
`D*` title, one line each." Refined by the owner, 2026-12-10: the brief holds a session's start set, the distilled
principles first, then the R*/D* its role needs at start (the ledger's own scoping, ledger.owner_titles), one line each,
within BRIEF_BYTES; one closing line counts the rest, which comes just in time. The full resume puts them right after
its first section, never past the 30,000 characters a tool result shows inline (R18)."""
import importlib.util
import json
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import ledger  # noqa: E402
from kitcore import resume as R  # noqa: E402
from test_resume_brief import board, comments  # noqa: E402


def load_kit():
    spec = importlib.util.spec_from_file_location("kit_rules_brief", os.path.join(ROOT, "scripts", "kit.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


kit = load_kit()
LONG = "and a reason that goes on, " * 12
INLINE = 30000     # kitcore.form.TOOL_OUTPUT_FITS_CHARS (R18): past it a session reads a 2,000-char preview


def fixture_ledger(n_rules=14, n_dec=6):
    """A ledger with his rules and decisions for every role, some only for a part or the orchestrator, one for a file,
    each enforced by a test (P4.1: a test hides nothing), plus a fix and an observation the brief never names."""
    d = tempfile.mkdtemp(prefix="rules-brief-")
    rows = []
    for i in range(1, n_dec + 1):
        rows.append({"id": "D%d" % i, "kind": "decision", "status": "active", "scope": ["project"],
                     "summary": "Decision %d is settled: %s" % (i, LONG), "enforced_by": "test:tests/test_x.py::D%d" % i})
    for i in range(1, n_rules + 1):
        rows.append({"id": "R%d" % i, "kind": "rule", "status": "active", "scope": ["project"],
                     "summary": "Rule %d, always: %s" % (i, LONG), "enforced_by": "test:tests/test_x.py::R%d" % i})
    rows += [
        {"id": "P1", "kind": "principle", "status": "active", "scope": ["project"], "summary": "Say it once: %s" % LONG},
        {"id": "P2", "kind": "principle", "status": "active", "scope": ["project"], "summary": "Git is the record"},
        {"id": "P3", "kind": "principle", "status": "proposed", "scope": ["project"], "summary": "Not confirmed yet"},
        {"id": "R90", "kind": "rule", "status": "active", "scope": ["role:part"], "summary": "Only a part reads this"},
        {"id": "R91", "kind": "rule", "status": "active", "scope": ["role:orchestrator"], "summary": "Only the orchestrator"},
        {"id": "D90", "kind": "decision", "status": "active", "scope": ["files:kit/board/x.py"], "summary": "Only x.py's step"},
        {"id": "R92", "kind": "rule", "status": "replaced", "scope": ["project"], "summary": "Gone"},
        {"id": "F1", "kind": "fix", "status": "active", "scope": ["project"], "summary": "A fix, not his rule"},
        {"id": "O1", "kind": "observation", "status": "active", "scope": ["project"], "summary": "An observation"},
    ]
    with open(ledger.ledger_path(d), "w", encoding="utf-8") as fh:
        fh.write(ledger.render_ledger(rows))
    return d


def named(text):
    """The ids the brief names: one `- **<id>**:` line each, or the not-shown line."""
    ids = set(re.findall(r"^- \*\*([A-Z]+\d+)\*\*: ", text, re.M))
    for ln in text.splitlines():
        if ln.startswith("- not shown"):
            ids |= set(re.findall(r"\b([A-Z]+\d+)\b", ln.split("`")[0]))
            assert "kit.py ledger show <id>" in ln, ln
    return ids


def folder_board(posts):
    d = tempfile.mkdtemp(prefix="rules-brief-board-")
    for coll in ("posts", "comments"):
        os.makedirs(os.path.join(d, "board", coll))
    for pid, p in posts.items():
        with open(os.path.join(d, "board", "posts", pid + ".json"), "w") as fh:
            json.dump(p, fh)
    return d


def brief(role, mdir, posts, post=None, files=None):
    m = folder_board(posts)
    no_db = os.path.join(tempfile.gettempdir(), "rules-brief-no-such-board.db")
    patches = [mock.patch.object(kit._config_sync, "NAMED_DB", no_db),
               mock.patch.object(kit._steps, "_board_write", side_effect=AssertionError("the brief never writes"))]
    if mdir:
        patches.append(mock.patch.object(kit._artifact, "_resolve_memory_dir", return_value=mdir))
    if files is not None:
        patches.append(mock.patch.object(kit._board_git, "_step_file_set", return_value=set(files)))
    for p in patches:
        p.start()
    try:
        return kit._resume_cmd.resume_brief(m, role, post=post, db_path=no_db)
    finally:
        for p in reversed(patches):
            p.stop()


def rest_count(text):
    m = re.search(r"^- (\d+) more in the ledger come just in time", text, re.M)
    return int(m.group(1)) if m else 0


class OnAFixtureLedger(unittest.TestCase):
    def test_each_roles_brief_holds_its_start_set_principles_first_and_counts_the_rest(self):
        mdir = fixture_ledger()
        common = {"D%d" % i for i in range(1, 7)} | {"R%d" % i for i in range(1, 15)}
        posts = {"s1": {"title": "S", "part": "S1", "train": "t", "status": "in progress", "task": "do S"}}
        want = {"orchestrator": common | {"R91"}, "part": common | {"R90"}}
        active = 2 + 6 + 14 + 3 + 2           # P1 P2, D1-6, R1-14, R90 R91 D90, F1 O1
        for role, post in (("orchestrator", None), ("part", "s1")):
            out = brief(role, mdir, posts, post=post, files=[])
            self.assertLessEqual(len(out.encode("utf-8")), R.BRIEF_BYTES, (role, len(out.encode("utf-8"))))
            self.assertEqual(named(out), want[role] | {"P1", "P2"}, (role, out))
            self.assertIn("## Start set: 2 principles, %d of his rules and decisions" % len(want[role]), out)
            self.assertLess(out.index("- **P1**:"), out.index("- **D1**:"))        # the principles come first
            self.assertLess(out.index("- **P2**:"), out.index("- **D1**:"))
            self.assertEqual(rest_count(out), active - 2 - len(want[role]), (role, out))
            for gone in ("P3", "R92", "F1", "O1"):
                self.assertNotIn("**%s**" % gone, out)
            self.assertNotIn("A fix, not his rule", out)
        out = brief("part", mdir, posts, post="s1", files=["kit/board/x.py"])     # the file's decision reaches its step
        self.assertIn("D90", named(out))

    def test_stress_a_huge_board_squeezes_titles_never_the_bar(self):
        mdir = fixture_ledger(n_rules=40, n_dec=20)
        posts = board(400)
        out = brief("orchestrator", mdir, posts)
        self.assertLessEqual(len(out.encode("utf-8")), R.BRIEF_BYTES, len(out.encode("utf-8")))
        ids = {e["id"] for e in ledger.load_entries(mdir) if e["status"] == "active" and e["kind"] in ("rule", "decision", "principle")
               and ledger._matches_scope(e, "orchestrator")}
        self.assertEqual(named(out), ids)                     # shown or on the not-shown line: none dropped silently
        self.assertTrue(rest_count(out))
        self.assertIn("Questions waiting on the owner (40)", out)

    def test_owner_lines_whole_then_first_clause_then_not_shown(self):
        rows = [("R%d" % i, "Rule %d first: then %s" % (i, LONG)) for i in range(1, 9)]
        whole = R.owner_lines(rows, R.BRIEF_BYTES)
        self.assertIn("then and a reason", whole[1])
        clause = R.owner_lines(rows, R._size([R.RULES_HEAD % (0, 8)] + ["- **R%d**: Rule %d first" % (i, i) for i in range(1, 9)]))
        self.assertEqual(clause[1], "- **R1**: Rule 1 first")
        # the tightest budget that still holds the head, every id on the not-shown line and the closing count
        budget = R._size([R.RULES_HEAD % (0, 8), R.NOT_SHOWN % (R.BRIEF_BYTES, ", ".join(i for i, _ in rows)), R.REST % 3])
        tight = R.owner_lines({"rules": rows, "rest": 3}, budget)
        self.assertLessEqual(R._size(tight), budget)
        self.assertTrue(tight[-2].startswith("- not shown"), tight)
        self.assertEqual(rest_count("\n".join(tight)), 3)
        self.assertEqual(named("\n".join(tight)), {i for i, _ in rows})
        self.assertEqual(R.owner_lines({}, 3000), [])
        self.assertEqual(R.first_clause("Git is the one source: the board"), "Git is the one source")

    def test_ledger_show_prints_one_entry(self):
        mdir = fixture_ledger()
        import io
        from contextlib import redirect_stdout
        with mock.patch.object(kit._artifact, "_resolve_memory_dir", return_value=mdir):
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = kit.main(["ledger", "show", "R3"])
        self.assertEqual(rc, 0)
        self.assertIn("## R3 (rule, active): Rule 3, always", buf.getvalue())
        self.assertNotIn("## R4 ", buf.getvalue())


class OnThisRepo(unittest.TestCase):
    def test_the_orchestrator_brief_names_every_active_rule_and_decision(self):
        mdir = kit._artifact._resolve_memory_dir()
        live = [e for e in ledger.load_entries(mdir, kit_root=ROOT) if e["status"] == "active"]
        ids = {e["id"] for e in live if e["kind"] in ("rule", "decision", "principle") and ledger._matches_scope(e, "orchestrator")}
        themes = ledger.load_themes(mdir)
        if themes:      # M1 (S1j): a rule or decision a theme holds comes at start only when a start theme of the role holds it
            keep, themed = set(ledger.start_ids(themes, "orchestrator")), ledger.themed_ids(themes)
            grouped = any(t.get("principles") for t in themes)   # DS1: a principle too, then the start principles
            ids = {e["id"] for e in live if e["id"] in ids and (e["kind"] == "principle" and not grouped or e["id"] in keep
                                                                 or e["id"] not in themed)}
            ids |= {i for i, _ in ledger.start_principles(themes, "orchestrator")}
        his = [e for e in ledger.load_entries(mdir) if e["status"] == "active"]     # the rest counts his ledger, not the kit's
        self.assertTrue(ids, mdir)
        out = brief("orchestrator", None, board(120))
        self.assertLessEqual(len(out.encode("utf-8")), R.BRIEF_BYTES, len(out.encode("utf-8")))
        self.assertEqual(named(out), ids, out)
        self.assertEqual(rest_count(out), sum(1 for e in his if e["id"] not in ids), out)


class FullResume(unittest.TestCase):
    def test_his_decisions_come_before_char_30000(self):
        mdir = fixture_ledger()
        big = "# Resume\n" + "\n".join("- a line of the bird's-eye view, %05d" % i for i in range(1500)) + "\n"
        with mock.patch.object(kit._compact, "_load_board_docs", return_value=({}, {})), \
                mock.patch.object(kit._index, "resume", return_value=big), \
                mock.patch.object(kit._index, "_attached_boards", return_value=([], [])), \
                mock.patch.object(kit._artifact, "_resolve_memory_dir", return_value=mdir), \
                mock.patch.object(kit._steps, "_board_write", side_effect=AssertionError("a test never writes the board")):
            out = kit._resume_cmd.resume_role(tempfile.mkdtemp(), "orchestrator", db_path=os.path.join(tempfile.mkdtemp(), "x.db"))
        self.assertGreater(len(out), INLINE)
        self.assertLess(out.index("## Settled Decisions"), INLINE)
        self.assertLess(out.index("## Active Rules"), INLINE)
        self.assertLess(out.index("## Settled Decisions"), out.index("# Resume\n"))
        self.assertEqual(out.count("## Settled Decisions"), 1)


if __name__ == "__main__":
    unittest.main()
