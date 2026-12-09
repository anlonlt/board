"""The lessons are rows of the ledger (the owner, 2026-12-09: "go ahead": fold `kit.py lesson` / `lessons` into the ledger).

Goal 5 (docs/KIT-GOALS.md, no double copies): kit/lessons.md was a second memory store beside the ledger. Now:
1. `kit.py lesson add` writes a row of kind `lesson` into the memory's ledger.md, with its roles, files, `from` (its
   `source:`) and check (its `enforced_by:`); no lessons/<id>.md is written. `kit.py lessons --role R` and the role's
   resume section give it to the roles it names, and the JIT hook to a part editing its files; the ledger's own resume
   rows and `for_files` do not give it twice.
2. The kit's lessons K1..K9 are its ledger layer, kit/ledger.md: kit/lessons.md holds none.
3. A project's old lessons/*.md is still read (never dropped); a lesson the ledger holds is read once.
4. `lessons replace` / `lessons keep` work on a ledger lesson.

Run via: python3 -m unittest tests.test_lessons_in_ledger -v
"""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_handoff import ROOT, kit  # noqa: E402

led = kit._memory._load_ledger_mod()
PASSING = "import unittest\n\nclass T(unittest.TestCase):\n    def test_holds(self):\n        self.assertTrue(True)\n"


class Project(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.mdir = self.root / ".board" / "memory"
        self.mdir.mkdir(parents=True)
        (self.root / "tests").mkdir()
        (self.root / "tests" / "test_rule.py").write_text(PASSING)
        for k, v in (("ROOT", str(self.root)), ("CONFIG", {})):
            p = mock.patch.object(kit, k, v)
            p.start()
            self.addCleanup(p.stop)

    def cli(self, *argv):
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = kit.main(list(argv))
        return rc, buf.getvalue()

    def add(self, lid="L1", roles="part,review", files="src/*.py", check="test:tests/test_rule.py::T.test_holds"):
        rc, out = self.cli("lesson", "add", lid, "--roles", roles, "--title", "Run the rule test first",
                           "--text", "The rule test names what breaks.", "--files", files, "--from", "CL7 2026-12-01",
                           "--check", check)
        self.assertEqual(rc, 0, out)
        return json.loads(out)


class LessonAddWritesTheLedger(Project):
    def test_a_lesson_added_is_a_ledger_row_and_reaches_its_roles(self):
        r = self.add()
        self.assertEqual(r["path"], os.path.join(".board", "memory", "ledger.md"))
        self.assertFalse((self.mdir / "lessons").exists(), "no second store: no lessons/ written")
        row = next(e for e in led.load_entries(str(self.mdir)) if e["id"] == "L1")
        self.assertEqual((row["kind"], row["status"], row["roles"], row["files"], row["source"], row["enforced_by"]),
                         ("lesson", "active", ["part", "review"], ["src/*.py"], "CL7 2026-12-01", "test:tests/test_rule.py::T.test_holds"))
        # the roles it names get it, through the same lines resume prints
        self.assertEqual([x["id"] for x in kit._resume_delta.lessons_for("review")], ["L1"])
        self.assertEqual([x["id"] for x in kit._resume_delta.lessons_for("part", ["src/a.py"])], ["L1"])
        self.assertEqual(kit._resume_delta.lessons_for("part", ["docs/x.md"]), [])
        self.assertEqual(kit._resume_delta.lessons_for("orchestrator"), [])
        rc, out = self.cli("lessons", "--role", "review", "--enforced")
        self.assertIn("- **L1** Run the rule test first (files src/*.py): The rule test names what breaks.", out)
        # the ledger's own resume rows and its JIT rows leave it to the lessons: never said twice
        self.assertNotIn("L1", "\n".join(led.format_resume(str(self.mdir), "review", kit_root=str(self.root))))
        self.assertEqual(led.for_files(str(self.mdir), ["src/a.py"], kit_root=str(self.root), role="part"), [])
        self.assertEqual([x["id"] for x in kit._resume_delta.memory_entries()], ["L1"])

    def test_the_jit_hook_gives_it_at_the_edit(self):
        self.add()
        import importlib.util
        spec = importlib.util.spec_from_file_location("fold_jit", str(ROOT / "kit" / "hooks" / "memory_jit.py"))
        jit = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(jit)
        (self.root / ".kit").mkdir()
        (self.root / ".kit" / "ledger.py").write_text((ROOT / "kit" / "ledger.py").read_text())
        data = {"session_id": "fold-%s" % os.getpid(), "cwd": str(self.root), "hook_event_name": "PreToolUse",
                "tool_name": "Edit", "tool_input": {"file_path": str(self.root / "src" / "a.py")}}
        with mock.patch.dict(os.environ, {"CLAUDE_PROJECT_DIR": str(self.root), "KIT_ROLE": "part"}):
            out = jit.note(data, str(self.root))
        seen = jit._seen_file(str(self.root), data)
        if seen and os.path.exists(seen):
            os.unlink(seen)
        self.assertEqual(out.count("**L1** (lesson): Run the rule test first."), 1, out)

    def test_the_same_id_again_rewrites_it_and_another_entrys_id_is_refused(self):
        self.add()
        self.add(roles="orchestrator")
        rows = [e for e in led.load_entries(str(self.mdir)) if e["id"] == "L1"]
        self.assertEqual([r["roles"] for r in rows], [["orchestrator"]])
        led.observe(str(self.mdir), "Answer in English", kind="observation", entry_id="O1")
        rc, out = self.cli("lesson", "add", "O1", "--roles", "part", "--title", "t", "--text", "x",
                           "--check", "test:tests/test_rule.py::T.test_holds")
        self.assertEqual(rc, 1)
        self.assertIn("the ledger already holds that id", out)

    def test_replace_and_keep_work_on_a_ledger_lesson(self):
        self.add("L1")
        self.add("L2", roles="part")
        self.assertEqual(kit._memory.memory_keep("L1").get("entry"), "L1")
        r = kit._memory.memory_replace("L2", "L1")
        self.assertTrue(r.get("ok"), r)
        self.assertEqual([x["id"] for x in kit._resume_delta.all_lessons()], ["L2"])
        self.assertEqual(next(e for e in led.load_archive(str(self.mdir)) if e["id"] == "L1")["replaced_by"], "L2")


class OldLessonFilesStillRead(Project):
    def test_a_projects_lessons_md_is_read_and_a_lesson_the_ledger_holds_is_read_once(self):
        (self.mdir / "lessons").mkdir()
        (self.mdir / "lessons" / "old.md").write_text("## OL1: an old lesson\nroles: part\ncheck: test:tests/test_rule.py::T.test_holds\nText.\n")
        (self.mdir / "lessons" / "L1.md").write_text("## L1: the first wording\nroles: part\nOld text.\n")
        self.assertEqual([x["id"] for x in kit._resume_delta.all_lessons()], ["L1", "OL1"])
        self.add("L1")
        self.assertFalse((self.mdir / "lessons" / "L1.md").exists(), "its old file: the ledger holds it now")
        got = [(x["id"], x["title"]) for x in kit._resume_delta.all_lessons()]
        self.assertEqual(got, [("L1", "Run the rule test first"), ("OL1", "an old lesson")])
        self.assertEqual(kit._resume_delta.lessons_check(), [])


class TheKitsLessons(unittest.TestCase):
    def test_k1_to_k9_are_the_kits_ledger_layer_and_lessons_md_holds_none(self):
        rows = led.parse_ledger((ROOT / "kit" / "ledger.md").read_text(), "kit/ledger.md")
        self.assertEqual([e["id"] for e in rows], ["K%d" % n for n in range(1, 10)])
        self.assertTrue(all(e["kind"] == "lesson" and e["roles"] and e["text"] for e in rows))
        self.assertEqual(led.parse_lesson_md((ROOT / "kit" / "lessons.md").read_text()), [])
        self.assertEqual(led.parse_ledger((ROOT / "kit" / "lessons.md").read_text()), [])


if __name__ == "__main__":
    unittest.main()
