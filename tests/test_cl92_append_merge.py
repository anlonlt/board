"""CL92: a conflict only in the file every part appends to (the memory ledger) is merged by the kit, keeping both sides'
entries: no part redoes work for entries that are not code. Found on CL89's land (2026-11-30), which refused on
.board/memory/ledger.md and .board/map-added.json alone; the orchestrator merged them by hand (e54574c4). MAP6 retired
map-added.json: the map is domain modules, one file each, so each side here writes its own module and nothing clashes.

Run via: python3 -m unittest tests.test_cl92_append_merge -v
"""
import json
import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_landing import Board, Repo, ROOT  # noqa: E402

sys.path.insert(0, str(ROOT / "kit"))
import ledger  # noqa: E402
try:
    import append_merge as am  # noqa: E402
except ImportError:                                   # the work undone (breaks: revert): each test fails on its own
    am = None

LEDGER = ".board/memory/ledger.md"
MAP = ".board/map-added.json"                         # retired by MAP6: kind_of no longer knows it
MODS = ".board/map/modules/"
EXTRA = ("kit/append_merge.py", "kit/ledger.py")      # what land and the driver read next to landing.py


# T1: what these tests need; where it is not met they skip, and the runner says "not checked here"
NEEDS_FOR = {
    "test_real_CL89_hand_merge_is_what_the_kit_merges": ("full_history",),
}


def entry(eid, summary, status="active", created="2026-11-30T01:00:00Z", kind="observation", **f):
    e = ledger.parse_ledger("## %s (%s, %s): %s\nscope: project\n" % (eid, kind, status, summary))[0]
    e.pop("_file", None)
    e.update(created_at=created, **f)
    return e


def led(*entries):
    return ledger.render_ledger(list(entries))


def thing(tid, **f):
    return dict({"id": tid, "kind": "script", "files": ["x/%s.py" % tid], "check": {"exists": ["x/%s.py" % tid]}, "by": "s"}, **f)


def mapdoc(*things):
    """A domain module holding these external things (MAP6)."""
    return json.dumps({"about": "added things", "entries": [{"ask": "x", "read": ["calc.py"]}], "pipes": [], "traps": [],
                       "known_false": [], "things": list(things)}, indent=1, ensure_ascii=False) + "\n"


def ids(text):
    return [e["id"] for e in ledger.parse_ledger(text)]


def summaries(text):
    return {e["summary"] for e in ledger.parse_ledger(text)}


def thing_ids(text):
    return [t["id"] for t in json.loads(text)["things"]]


F1 = entry("F1", "the first fix")


# ---------------------------------------------------------------- the merge itself
class Merge(unittest.TestCase):
    def test_I3_same_new_id_with_different_text_keeps_both(self):
        base = led(F1)
        ours = led(F1, entry("F2", "trunk's observation"))
        theirs = led(F1, entry("F2", "branch's observation"))
        got = am.merge_ledger(base, ours, theirs)
        self.assertEqual(ids(got), ["F1", "F2", "F3"])
        self.assertEqual(summaries(got), {"the first fix", "trunk's observation", "branch's observation"})

    def test_I3_same_new_id_with_the_same_text_is_one_entry_with_the_newest_fields(self):
        base = led(F1)
        ours = led(F1, entry("F55", "the post is not on the board yet", source="cl88", created="2026-11-30T03:23:46Z"))
        theirs = led(F1, entry("F55", "the post is not on the board yet", source="cl89", created="2026-11-30T03:16:43Z"))
        got = ledger.parse_ledger(am.merge_ledger(base, ours, theirs))
        self.assertEqual([e["id"] for e in got], ["F1", "F55"])
        self.assertEqual((got[1]["source"], got[1]["created_at"]), ("cl88", "2026-11-30T03:23:46Z"))

    def test_stress_I3_colliding_ids_take_numbers_free_on_both_sides(self):
        base = led(F1)
        ours = led(F1, entry("F2", "a"), entry("O7", "obs a"), entry("F9", "trunk's late one"))
        theirs = led(F1, entry("F2", "b"), entry("O7", "obs b"), entry("F4", "c"))
        got = am.merge_ledger(base, ours, theirs)
        self.assertEqual(len(set(ids(got))), len(ids(got)), ids(got))
        self.assertEqual(summaries(got), {"the first fix", "a", "obs a", "trunk's late one", "b", "obs b", "c"})
        self.assertIn("F10", ids(got))                 # past F9, the highest either side holds
        self.assertIn("O8", ids(got))
        self.assertEqual(am.merge_ledger(base, theirs, ours) is not None, True)

    def test_stress_I3_a_second_merge_against_a_newer_copy_never_adds_a_renamed_entry_twice(self):
        base = led(F1)
        mine, board56 = entry("F56", "mine"), entry("F56", "the board's", created="2026-11-30T02:00:00Z")
        first = am.merge_ledger(base, led(F1, mine), led(F1, board56))                 # the board's F56 kept as F57
        self.assertEqual(ids(first), ["F1", "F56", "F57"])
        newer = led(F1, board56, entry("F57", "the board's next one"))                # the board moved on meanwhile
        got = am.merge_ledger(base, first, newer)
        self.assertEqual(sorted(summaries(got)), sorted({"the first fix", "mine", "the board's", "the board's next one"}))
        self.assertEqual(len(ids(got)), 4, ids(got))
        self.assertEqual(len(set(ids(got))), 4, ids(got))

    def test_I4_an_edit_and_an_addition_are_both_kept(self):
        f2 = entry("F2", "second")
        base = led(F1, f2)
        ours = led(F1, dict(f2, status="archived"))
        theirs = led(F1, f2, entry("F3", "third"))
        got = ledger.parse_ledger(am.merge_ledger(base, ours, theirs))
        self.assertEqual([(e["id"], e["status"]) for e in got], [("F1", "active"), ("F2", "archived"), ("F3", "active")])

    def test_I4_a_deletion_on_one_side_stays_deleted(self):
        f2 = entry("F2", "second")
        got = am.merge_ledger(led(F1, f2), led(F1), led(F1, f2, entry("F3", "third")))
        self.assertEqual(ids(got), ["F1", "F3"])

    def test_I6_both_change_one_field_the_newest_wins(self):
        f2 = entry("F2", "second")
        ours = led(F1, dict(f2, status="archived", confirmed_at="2026-11-30T05:00:00Z"))
        theirs = led(F1, dict(f2, status="dropped", confirmed_at="2026-11-30T04:00:00Z"))
        got = ledger.parse_ledger(am.merge_ledger(led(F1, f2), ours, theirs))
        self.assertEqual(got[1]["status"], "archived")                 # the trunk's change is the newer one here
        got = ledger.parse_ledger(am.merge_ledger(led(F1, f2), theirs, ours))
        self.assertEqual(got[1]["status"], "archived")                 # either way round

    def test_stress_I6_a_tie_takes_the_incoming_side_one_value_only(self):
        f2 = entry("F2", "second")
        got = am.merge_ledger(led(F1, f2), led(F1, dict(f2, theme="x")), led(F1, dict(f2, theme="y")))
        self.assertEqual([e["theme"] for e in ledger.parse_ledger(got)], ["", "y"])
        self.assertEqual(ids(got), ["F1", "F2"])                     # one value survives, not kept twice

    def test_I7_a_side_that_does_not_read_is_not_merged(self):
        self.assertIsNone(am.merge_ledger(led(F1), led(F1, entry("F2", "b")), "## not a heading the parser reads\n"))

    def test_stress_I7_a_ledger_heading_the_parser_cannot_read_is_not_merged(self):
        bad = led(F1, entry("F2", "x")) + "\n## a heading with no id or kind\nscope: project\n"
        self.assertIsNone(am.merge_ledger(led(F1), led(F1, entry("F3", "y")), bad))

    def test_kind_of_the_append_files_only(self):
        self.assertEqual(am.kind_of(LEDGER), "ledger")
        self.assertEqual(am.kind_of(".story/ledger.md"), "ledger")
        self.assertIsNone(am.kind_of(MAP))                                  # MAP6: retired, a module is a plain file
        self.assertIsNone(am.kind_of(MODS + "landing.json"))
        self.assertIsNone(am.kind_of("kit/ledger.md"))
        self.assertIsNone(am.kind_of("calc.py"))
        self.assertEqual(am.kind_of("mem/ledger.md", "mem"), "ledger")

    def test_real_CL89_hand_merge_is_what_the_kit_merges(self):
        """real: CL89's land (e54574c4), merged by hand by the orchestrator: the kit merges its two parents the same."""
        def show(rev, f):
            r = subprocess.run(["git", "-C", str(ROOT), "show", "%s:%s" % (rev, f)], capture_output=True, text=True)
            return r.stdout if r.returncode == 0 else None
        # the three sides by full name: in a shallow clone `git merge-base` can come back empty, and `git show :<path>`
        # then reads the index (today's ledger) as the base: red-cl92, 2026-12-02
        base, ours, theirs, hand = "cefab1da4b37aa6b8532248b868b61d916725320", "f652cee7", "3b848509", "e54574c4"
        sides = {(rev, f): show(rev, f) for rev in (base, ours, theirs, hand) for f in (LEDGER,)}
        if any(v is None for v in sides.values()):
            self.skipTest("CL89's land and its parents are not all in this clone's history (a shallow clone)")
        for f, kind in ((LEDGER, "ledger"),):
            self.assertEqual(am.merge_text(kind, sides[(base, f)], sides[(ours, f)], sides[(theirs, f)]), sides[(hand, f)], f)

# ---------------------------------------------------------------- land
class Land(Board):
    """I1, I5, I7 on a real board and real repositories: the step's branch and the trunk each add to both files."""

    def setUp(self):
        super().setUp()
        for rel in EXTRA:
            if (ROOT / rel).exists():
                shutil.copy(str(ROOT / rel), os.path.join(self.d, ".kit", Path(rel).name))
        self.g("checkout", "-q", "main")                         # the files as they were when the step branched off
        self.put(LEDGER, led(F1))
        self.put(MODS + "base.json", mapdoc(thing("base")))
        self.g("push", "-q", "origin", "main")
        self.g("checkout", "-q", "s1")
        self.g("merge", "-q", "--no-edit", "main")

    def branch_adds(self, ledger_text, map_text, code=None):
        self.put(LEDGER, ledger_text)
        self.put(MODS + "step.json", map_text)                  # MAP6: the step's own domain module
        if code:
            self.put("calc.py", code)
        self.g("push", "-q", "origin", "s1")

    def trunk_adds(self, ledger_text, map_text, code=None):
        o = self.clone("other")
        self.put(LEDGER, ledger_text, d=o)
        self.put(MODS + "trunk.json", map_text, d=o)            # another domain's module
        if code:
            self.put("calc.py", code, d=o)
        self.g("push", "-q", "origin", "main", d=o)

    def trunk_file(self, f):
        self.g("fetch", "-q", "origin", "+refs/heads/*:refs/remotes/origin/*")
        return self.g("show", "origin/main:" + f).stdout

    def trunk_things(self):
        return sorted(t for f in ("step.json", "trunk.json") for t in thing_ids(self.trunk_file(MODS + f) or '{"things": []}'))

    def test_I1_two_steps_each_adding_an_entry_and_a_thing_land_without_a_refusal(self):
        self.branch_adds(led(F1, entry("F2", "the step's lesson")), mapdoc(thing("base"), thing("step")))
        self.complete("continue")
        self.trunk_adds(led(F1, entry("F2", "another step's lesson")), mapdoc(thing("base"), thing("other")))
        r = self.land()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("NOT LANDED", r.stdout)
        self.assertTrue(self.has("new.txt"))
        got = self.trunk_file(LEDGER)
        self.assertEqual(summaries(got), {"the first fix", "the step's lesson", "another step's lesson"})
        self.assertEqual(len(set(ids(got))), 3)
        self.assertEqual(self.trunk_things(), ["base", "base", "other", "step"])
        self.assertNotIn("<<<<<<<", got + self.trunk_file(MODS + "step.json") + self.trunk_file(MODS + "trunk.json"))

    def test_stress_I1_many_entries_both_sides_and_a_code_change_that_merges_cleanly(self):
        mine = [entry("F%d" % n, "step lesson %d" % n, quote="line one\nline two") for n in range(2, 7)]
        theirs = [entry("F%d" % n, "trunk lesson %d" % n) for n in range(2, 5)] + [dict(F1, status="archived")]
        self.branch_adds(led(F1, *mine), mapdoc(thing("base"), *[thing("s%d" % n) for n in range(4)]))
        self.complete("continue")
        self.trunk_adds(led(theirs[-1], *theirs[:-1]), mapdoc(*[thing("t%d" % n) for n in range(3)]),     # the trunk dropped "base"
                        code="def add(a, b):\n    return a + b\n\n\ndef sub(a, b):\n    return a - b\n")
        r = self.land()
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        got = [e for e in ledger.parse_ledger(self.trunk_file(LEDGER)) if e["kind"] != "principle"]   # P4.1: the landing's flow may propose
        self.assertEqual(len(got), 9)
        self.assertEqual(len({e["id"] for e in got}), 9)
        self.assertEqual(got[0]["status"], "archived")
        self.assertIn("line two", [e for e in got if e["summary"] == "step lesson 6"][0]["quote"])
        self.assertEqual(self.trunk_things(), ["base", "s0", "s1", "s2", "s3", "t0", "t1", "t2"])
        self.assertIn("def sub", self.trunk_file("calc.py"))

    def test_I5_a_code_conflict_next_to_them_still_refuses_and_names_the_code(self):
        self.branch_adds(led(F1, entry("F2", "mine")), mapdoc(thing("base"), thing("step")), code="def add(a, b):\n    return b + a\n")
        self.complete("continue")
        before = self.remote()
        self.trunk_adds(led(F1, entry("F2", "theirs")), mapdoc(thing("base"), thing("other")), code="def add(a, b):\n    return a+b  # trunk\n")
        r = self.land()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("NOT LANDED: conflict", r.stdout)
        self.assertIn("calc.py", r.stdout)
        self.assertNotEqual(self.remote(), before)               # the other clone's push is the trunk, untouched by land
        self.assertFalse(self.has("new.txt"))

    def test_stress_I5_only_a_code_conflict_refuses_as_before(self):
        self.branch_adds(led(F1), mapdoc(thing("base")), code="def add(a, b):\n    return b + a\n")
        self.complete("continue")
        self.trunk_adds(led(F1), mapdoc(thing("base")), code="def add(a, b):\n    return a+b  # trunk\n")
        r = self.land()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("calc.py", r.stdout)
        self.assertNotIn("ledger.md", r.stdout)
        self.assertFalse(self.has("new.txt"))

    def test_I7_a_ledger_that_does_not_read_on_one_side_refuses_land_as_before(self):
        self.branch_adds(led(F1, entry("F2", "mine")) + "\n## a heading with no id or kind\n", mapdoc(thing("step")))
        self.complete("continue")
        self.trunk_adds(led(F1, entry("F2", "theirs")), mapdoc(thing("base"), thing("other")))
        r = self.land()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("ledger.md", r.stdout)
        self.assertFalse(self.has("new.txt"))


# ---------------------------------------------------------------- a part merging the trunk (git's merge driver)
class PartMergesTrunk(Repo):
    """I2: a part's own `git merge origin/main` stops on neither file, once install (attributes) and the session start
    (`landing.py setup`, the clone's git config) have run."""

    def setUp(self):
        super().setUp()
        for rel in EXTRA:
            if (ROOT / rel).exists():
                shutil.copy(str(ROOT / rel), os.path.join(self.d, ".kit", Path(rel).name))
        Path(self.d, ".gitattributes").write_text(".board/memory/ledger.md merge=kit-append\n")
        self.g("add", ".gitattributes")
        self.put(LEDGER, led(F1))
        self.put(MODS + "base.json", mapdoc(thing("base")))
        self.g("push", "-q", "origin", "main")
        self.o2 = self.clone("other")                            # another part lands on the trunk meanwhile
        self.put(LEDGER, led(F1, entry("F2", "landed meanwhile")), d=self.o2)
        self.put(MODS + "landed.json", mapdoc(thing("landed")), d=self.o2)
        self.g("push", "-q", "origin", "main", d=self.o2)
        self.g("checkout", "-q", "-b", "part")                   # this part's own entries
        self.put(LEDGER, led(F1, entry("F2", "this part's lesson")))
        self.put(MODS + "mine.json", mapdoc(thing("mine")))
        self.g("fetch", "-q", "origin")

    def test_I2_a_parts_merge_of_the_trunk_keeps_both_sides(self):
        r = self.run_("landing.py", "setup")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("append_merge.py", self.g("config", "--get", "merge.kit-append.driver").stdout)
        m = self.g("merge", "--no-edit", "origin/main")
        self.assertEqual(m.returncode, 0, m.stdout + m.stderr)
        got = Path(self.d, LEDGER).read_text()
        self.assertEqual(summaries(got), {"the first fix", "landed meanwhile", "this part's lesson"})
        self.assertEqual(sorted(t for f in ("base", "landed", "mine") for t in thing_ids(Path(self.d, MODS + f + ".json").read_text())),
                         ["base", "landed", "mine"])
        self.assertEqual(self.g("status", "--porcelain").stdout.strip(), "")

    def test_stress_I2_without_the_script_or_on_a_broken_side_git_keeps_its_markers(self):
        self.run_("landing.py", "setup")
        os.remove(os.path.join(self.d, ".kit", "append_merge.py"))      # a checkout from before CL92: git's own merge
        m = self.g("merge", "--no-edit", "origin/main")
        self.assertNotEqual(m.returncode, 0, m.stdout)
        self.assertIn("<<<<<<<", Path(self.d, LEDGER).read_text())     # never silently one side
        self.g("merge", "--abort")
        self.assertTrue((ROOT / "kit" / "append_merge.py").exists(), "no merge driver")
        shutil.copy(str(ROOT / "kit" / "append_merge.py"), os.path.join(self.d, ".kit", "append_merge.py"))
        self.put(LEDGER, led(F1, entry("F2", "this part's lesson")) + "\n## a heading with no id or kind\n")
        m = self.g("merge", "--no-edit", "origin/main")
        self.assertNotEqual(m.returncode, 0, m.stdout)
        self.assertIn(LEDGER, self.g("diff", "--name-only", "--diff-filter=U").stdout)
        self.assertIn("<<<<<<<", Path(self.d, LEDGER).read_text())                    # never merged by guess


class Install(unittest.TestCase):
    def test_install_writes_the_attributes_and_the_driver(self):
        import tempfile
        t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, t, True)
        subprocess.run(["git", "init", "-q", t], check=True)
        sys.path.insert(0, str(ROOT))
        import importlib.util
        spec = importlib.util.spec_from_file_location("install_mod", str(ROOT / "install.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        log = []
        Path(t, ".gitattributes").write_text("*.png binary\n.board/map-added.json merge=kit-append\n")   # an older install
        mod.append_merge_setup(t, ".story", False, log)
        mod.append_merge_setup(t, ".story", False, log)                # twice: the lines once
        lines = Path(t, ".gitattributes").read_text().splitlines()
        sys.path.insert(0, str(ROOT / "kit"))
        import append_merge
        for want in append_merge.attr_lines(".story"):            # each line once (LF2 added the ledger folder's)
            self.assertEqual(lines.count(want), 1, want)
        self.assertNotIn("map-added", Path(t, ".gitattributes").read_text())          # MAP6: its line retired
        self.assertIn("*.png binary", Path(t, ".gitattributes").read_text())
        self.assertIn(".story/ledger.md merge=kit-append", Path(t, ".gitattributes").read_text())
        r = subprocess.run(["git", "-C", t, "config", "--get", "merge.kit-append.driver"], capture_output=True, text=True)
        self.assertIn("append_merge.py", r.stdout)


class DoneBehindTheTrunk(unittest.TestCase):
    """The owner, 2026-11-30 (M15): parts looped on "trunk moved, merge, done again". done accepts a branch behind the
    trunk when it merges cleanly, the ledger and the map's added things merged as land merges them; only a real conflict
    sends the part back."""

    def setUp(self):
        import tempfile
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.remote, self.t = os.path.join(self.tmp, "r.git"), os.path.join(self.tmp, "w")
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", self.remote], check=True)
        subprocess.run(["git", "clone", "-q", self.remote, self.t], check=True, capture_output=True)
        self.git("checkout", "-q", "-B", "main")
        Path(self.t, ".kit").mkdir()
        Path(self.t, ".kit", "config.json").write_text(json.dumps({"kit": {"main_branch": "main", "trunk_push": True}}))
        self.put(LEDGER, led(F1))
        self.put(MODS + "base.json", mapdoc(thing("base")))
        self.put("calc.py", "x = 1\n")
        self.git("push", "-q", "origin", "main")
        self.git("checkout", "-q", "-b", "cl99")
        self.put(LEDGER, led(F1, entry("F2", "the part's")))
        self.put(MODS + "part.json", mapdoc(thing("part")))
        self.git("checkout", "-q", "main")
        self.put(LEDGER, led(F1, entry("F2", "landed meanwhile")))
        self.put(MODS + "landed.json", mapdoc(thing("landed")))

    def git(self, *a):
        return subprocess.run(["git", "-C", self.t, "-c", "user.email=t@t", "-c", "user.name=t"] + list(a), capture_output=True, text=True)

    def put(self, f, text):
        p = Path(self.t, f)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text)
        self.git("add", f)
        self.git("commit", "-q", "-m", f)

    def kit(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("kit_cl92", str(ROOT / "scripts" / "kit.py"))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_I1_done_accepts_a_branch_behind_the_trunk_when_only_the_append_files_clash(self):
        self.git("push", "-q", "origin", "main")
        self.git("checkout", "-q", "cl99")
        warn = []
        self.assertEqual(self.kit()._redo.check_trunk_merged(self.t, warn=warn), [])
        self.assertTrue(any("cleanly" in w for w in warn), warn)
        self.assertEqual(self.git("rev-list", "--count", "HEAD..origin/main").stdout.strip(), "2")    # nothing merged here

    def test_stress_I1_done_accepts_append_clashes_with_clean_code_changes_on_both_sides(self):
        self.put("trunk.py", "t = 1\n")
        self.put(LEDGER, led(F1, entry("F2", "landed meanwhile"), entry("F3", "and another")))
        self.git("push", "-q", "origin", "main")
        self.git("checkout", "-q", "cl99")
        self.put("part.py", "p = 1\n")
        self.put(MODS + "part.json", mapdoc(thing("part"), thing("part2")))
        warn = []
        self.assertEqual(self.kit()._redo.check_trunk_merged(self.t, warn=warn), [])
        self.assertTrue(any("cleanly" in w for w in warn), warn)

    def test_stress_done_still_sends_the_part_back_on_a_code_conflict(self):
        self.put("calc.py", "x = 2  # trunk\n")
        self.git("push", "-q", "origin", "main")
        self.git("checkout", "-q", "cl99")
        self.put("calc.py", "x = 3  # part\n")
        err = self.kit()._redo.check_trunk_merged(self.t)
        self.assertEqual(len(err), 1, err)
        self.assertIn("calc.py", err[0])
        self.assertNotIn("ledger.md", err[0])


if __name__ == "__main__":
    unittest.main()
