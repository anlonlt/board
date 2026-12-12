"""LF2 (the owner, 2026-12-12: "why are data files being problematic? ... files meant to be modified ... are transformed
into a format that allows for this"): the ledger is one file per entry, a theme's member is a field of its entry, a new
entry's id is unique by itself and land gives the short number. Each test makes its own memory and checks its own
entries (D21), except I7, which reads this repo's migrated memory entry by entry."""
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
KIT = ROOT / "kit"
for p in (str(KIT), str(ROOT / "scripts")):
    if p not in sys.path:
        sys.path.insert(0, p)

import ledger as led  # noqa: E402
import append_merge  # noqa: E402
from kitcore import grouping  # noqa: E402
from kitcore import welcome  # noqa: E402

LEGACY = """# Memory Ledger

## R1 (rule, active): A session pushes everything without asking
scope: project
enforced_by: test:tests/test_x.py
quote: push it
created_at: 2026-12-01T00:00:00Z

## D1 (decision, active): Git is the one source of the board
scope: project
enforced_by: test:tests/test_y.py
created_at: 2026-12-01T00:00:00Z
"""

THEMES = """# Themes

## Session conduct
words: push, pushes, session, sessions, error

### T1 (start): A session works alone and pushes everything.
owner: "push it"
entries: R1

## The board
words: board, git, source, mirror

### T2 (topic): Git is the one source.
entries: D1
"""


def git(cwd, *a, check=True):
    r = subprocess.run(["git", "-C", str(cwd)] + list(a), capture_output=True, text=True)
    if check and r.returncode:
        raise AssertionError("git %s: %s%s" % (" ".join(a), r.stdout, r.stderr))
    return r


def memory(base, legacy=True, split=True):
    m = os.path.join(base, ".board", "memory")
    os.makedirs(m, exist_ok=True)
    if legacy:
        Path(m, "ledger.md").write_text(LEGACY, encoding="utf-8")
        Path(m, "themes.md").write_text(THEMES, encoding="utf-8")
    if split:
        led.migrate(m)
    return m


def repo(base):
    """A git repo whose memory keeps one file per entry, with the kit's merge driver set as install sets it."""
    memory(base)
    git(base, "init", "-q", "-b", "main")
    git(base, "config", "user.email", "t@t")
    git(base, "config", "user.name", "t")
    Path(base, ".gitattributes").write_text("\n".join(append_merge.attr_lines(".board/memory")) + "\n", encoding="utf-8")
    drv = '"%s" -I "%s" %%O %%A %%B %%P' % (sys.executable, KIT / "append_merge.py")
    git(base, "config", "merge.%s.driver" % append_merge.DRIVER, drv)
    git(base, "add", "-A")
    git(base, "commit", "-q", "-m", "base")
    return os.path.join(base, ".board", "memory")


def add_rule(m, summary, sid, when):
    """A session `sid` writes a rule at `when` and places it in a theme, as `ledger decide` does (TH1)."""
    with mock.patch.dict(os.environ, {"KIT_SESSION_ID": sid, "CLAUDE_CODE_SESSION_ID": "", "CLAUDE_CODE_REMOTE_SESSION_ID": ""}), \
            mock.patch.object(led, "datetime", wraps=datetime) as dt:
        dt.now.return_value = when
        r = led.observe(m, summary, kind="rule", enforced_by="test:tests/test_z.py")
    assert r.get("ok"), r
    grouping.place_new(m, r["entry"])
    return r["entry"]["id"]


def by(m, eid):
    return led.resolve(led.load_entries(m), eid)


AT = datetime(2026, 12, 12, 7, 30, 12, tzinfo=timezone.utc)


class Branches(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="lf2-")
        self.addCleanup(shutil.rmtree, self.t, True)
        self.m = repo(self.t)

    def branch(self, name, summary, sid):
        git(self.t, "checkout", "-q", "-b", name, "main")
        eid = add_rule(self.m, summary, sid, AT)
        git(self.t, "add", "-A")
        git(self.t, "commit", "-q", "-m", name)
        git(self.t, "checkout", "-q", "main")
        return eid

    def test_I1_two_branches_each_add_a_rule_and_a_member_and_both_land(self):
        """(asked: the task's check) two branches each add a rule and a theme member: both merge with no conflict, both
        show in `ledger show`, each with its own short number given at land."""
        a = self.branch("a", "A session pushes its own post every turn", "aaaa1111")
        b = self.branch("b", "A session pushes its board copy at every stop", "bbbb2222")
        self.assertNotEqual(a, b)
        for br in ("a", "b"):
            r = git(self.t, "merge", "--no-edit", "-q", br, check=False)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(git(self.t, "diff", "--name-only", "--diff-filter=U").stdout.strip(), "")
        got = led.number_pending(self.m)
        self.assertEqual(set(got), {a, b})
        self.assertEqual(len(set(got.values())), 2)
        for pend, short in got.items():
            self.assertTrue(re.match(r"^R\d+$", short), short)
            e = by(self.m, short)
            self.assertEqual(e["uid"], pend)
            self.assertEqual(e["in_theme"] or e["principle"], "Session conduct")
            self.assertIn(short, [x["id"] for x in led.parse_ledger(led.ledger_text(self.m))])   # its own entry, by id
        conduct = next(t for t in led.load_themes(self.m) if t["name"] == "Session conduct")
        self.assertTrue(set(got.values()) <= set(conduct["entries"]))
        self.assertIn("R1", conduct["principles"][0]["entries"])

    def test_stress_I1_themes_md_untouched_by_a_placed_entry(self):
        """a placed entry writes only its own file: themes.md and every other entry stay byte for byte."""
        before = {p: Path(p).read_bytes() for p in [os.path.join(self.m, "themes.md")] + led.entry_files(self.m)}
        add_rule(self.m, "A session pushes its branch after each piece", "cccc3333", AT)
        after = {p: Path(p).read_bytes() for p in [os.path.join(self.m, "themes.md")] + led.entry_files(self.m)}
        self.assertEqual({p: after[p] for p in before}, before)
        self.assertEqual(len(after), len(before) + 1)

    def test_I4_two_branches_change_two_fields_of_one_entry(self):
        """two branches change two fields of R1: its own file merges field by field, both changes kept."""
        for br, key, val in (("x", "because", "the owner said so"), ("y", "source", "chat 2026-12-12")):
            git(self.t, "checkout", "-q", "-b", br, "main")
            es = led.load_entries(self.m)
            led.resolve(es, "R1")[key] = val
            led.save_entries(self.m, es)
            git(self.t, "commit", "-q", "-am", br)
            git(self.t, "checkout", "-q", "main")
        for br in ("x", "y"):
            r = git(self.t, "merge", "--no-edit", "-q", br, check=False)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        e = by(self.m, "R1")
        self.assertEqual((e["because"], e["source"]), ("the owner said so", "chat 2026-12-12"))


class Ids(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="lf2-")
        self.addCleanup(shutil.rmtree, self.t, True)
        self.m = memory(self.t)

    def test_I2_same_second_two_sessions_two_ids_two_numbers(self):
        a = add_rule(self.m, "A session pushes its post", "s1aaaaaa", AT)
        b = add_rule(self.m, "A session pushes its form", "s2bbbbbb", AT)
        self.assertNotEqual(a, b)
        self.assertTrue(led.is_pending(a) and led.is_pending(b))
        got = led.number_pending(self.m)
        self.assertEqual(sorted(got.values()), ["R2", "R3"])

    def test_stress_I2_same_second_same_session_and_an_archived_number(self):
        """one session writes two entries in one second, and R2 is archived: the ids differ and R2 is never given."""
        Path(self.m, "archive").mkdir(exist_ok=True)
        Path(self.m, "archive", "ledger.md").write_text(
            "# Memory Ledger\n\n## R2 (rule, replaced): old\nscope: project\nreplaced_by: R1\n", encoding="utf-8")
        a = add_rule(self.m, "A session pushes its post", "samesess", AT)
        b = add_rule(self.m, "A session pushes its form", "samesess", AT)
        self.assertNotEqual(a, b)
        got = led.number_pending(self.m)
        self.assertNotIn("R2", got.values())
        self.assertEqual(len(set(got.values())), 2)

    def test_I3_a_pending_id_still_finds_its_entry_after_land(self):
        a = add_rule(self.m, "A session pushes its post", "s1aaaaaa", AT)
        r = led.observe(self.m, "A session pushes its post and its form", kind="rule", replaces=a,
                        enforced_by="test:tests/test_z.py")
        self.assertTrue(r.get("ok"), r)
        got = led.number_pending(self.m)
        self.assertIsNotNone(led.resolve(led.load_entries(self.m) + led.load_archive(self.m), a) or
                             next((e for e in led.load_archive(self.m) if e["id"] == a), None))
        new = by(self.m, r["entry"]["id"])
        self.assertEqual(new["id"], got[r["entry"]["id"]])
        self.assertEqual(by(self.m, r["entry"]["id"])["uid"], r["entry"]["id"])

    def test_stress_I3_references_rewritten_to_the_short_number(self):
        """an entry that names a pending one (`subsumes`) names its short number after land."""
        a = add_rule(self.m, "A session pushes its post", "s1aaaaaa", AT)
        es = led.load_entries(self.m)
        led.resolve(es, "D1")["subsumes"] = [a]
        led.save_entries(self.m, es)
        got = led.number_pending(self.m)
        self.assertEqual(by(self.m, "D1")["subsumes"], [got[a]])


class Legacy(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="lf2-")
        self.addCleanup(shutil.rmtree, self.t, True)

    def test_I6_a_one_file_memory_works_as_before_then_migrates(self):
        m = memory(self.t, split=False)
        r = led.observe(m, "A session never asks to push", kind="rule", enforced_by="test:tests/test_z.py")
        self.assertEqual(r["entry"]["id"], "R2")
        self.assertIn("R2", [x["id"] for x in led.parse_ledger(Path(m, "ledger.md").read_text(encoding="utf-8"))])
        self.assertFalse(led.uses_dir(m))
        res = led.migrate(m)
        self.assertEqual(res["moved"], 3)
        self.assertFalse(os.path.exists(os.path.join(m, "ledger.md")))
        self.assertEqual(by(m, "R1")["principle"], "T1")
        self.assertNotIn("entries:", Path(m, "themes.md").read_text(encoding="utf-8"))
        self.assertIn("R1", next(t for t in led.load_themes(m) if t["name"] == "Session conduct")["entries"])

    def test_stress_I6_a_stray_one_file_ledger_beside_the_folder_is_folded_in(self):
        """an older kit's branch brought ledger.md back beside the folder: its new entry is read, its stale copy of R1
        loses to R1's own file, and the next write folds it in and removes it."""
        m = memory(self.t)
        es = led.load_entries(m)
        led.resolve(es, "R1")["because"] = "the folder's word"
        led.save_entries(m, es)
        Path(m, "ledger.md").write_text(LEGACY + "\n## O9 (observation, active): from an old branch\nscope: project\n",
                                        encoding="utf-8")
        got = {e["id"]: e for e in led.load_entries(m)}
        self.assertEqual(got["R1"]["because"], "the folder's word")
        self.assertIn("O9", got)
        led.save_entries(m, list(got.values()))
        self.assertFalse(os.path.exists(os.path.join(m, "ledger.md")))
        self.assertTrue(os.path.isfile(os.path.join(m, "ledger", "O9.md")))


class RealMemory(unittest.TestCase):
    """I7 [goal]: this repo's own ledger and themes, migrated by this step. FT1 (D21): the facts that hold whatever a
    later rule or rewording does: one file per entry, its id its name, and no entry of the old one-file ledger lost
    (each is live or archived), never an old entry's words."""
    M = Path(welcome._resolve_memory_dir(repo_root=str(ROOT)))     # where the kit itself finds this repo's memory
    BEFORE = "9d5f6fd82"            # the trunk this step started from: the last one-file ledger

    def test_I7_the_real_ledger_is_one_file_per_entry_and_reads_back_the_same(self):
        m = str(self.M)
        self.assertTrue(led.uses_dir(m))
        self.assertFalse((self.M / "ledger.md").exists())
        for p in led.entry_files(m):
            es = led.parse_ledger(Path(p).read_text(encoding="utf-8"), p)
            self.assertEqual(len(es), 1, p)
            self.assertIn(os.path.basename(p)[:-3], (es[0]["id"], es[0].get("uid")))
        old = git(ROOT, "show", "%s:.board/memory/ledger.md" % self.BEFORE, check=False)
        if old.returncode:                                  # a shallow clone without it: the structure alone
            return
        kept = {e["id"] for e in led.load_entries(m) + led.load_archive(m)}
        self.assertEqual([e["id"] for e in led.parse_ledger(old.stdout) if e["id"] not in kept], [])

    def test_stress_I7_every_old_member_line_is_an_entry_field_now(self):
        old = git(ROOT, "show", "%s:.board/memory/themes.md" % self.BEFORE, check=False)
        if old.returncode:
            return                                          # a shallow clone without it
        cur, members = None, {}
        for ln in old.stdout.split("\n"):
            m = re.match(r"^### (T\d+) ", ln)
            if m:
                cur = m.group(1)
            if ln.startswith("entries:") and cur:
                for i in [x.strip() for x in ln[8:].split(",") if x.strip()]:
                    members[i] = cur
        self.assertNotIn("\nentries:", (self.M / "themes.md").read_text(encoding="utf-8"))
        es = led.load_entries(str(self.M))
        for eid, pid in members.items():
            e = led.resolve(es, eid)
            if e is not None:
                self.assertEqual(e["principle"], pid, eid)


class Land(unittest.TestCase):
    """[cross-entry] land's own record (landing.land_record, on the merged tree) numbers the pending entries."""

    def test_I1_land_record_numbers_and_commits(self):
        t = tempfile.mkdtemp(prefix="lf2-")
        self.addCleanup(shutil.rmtree, t, True)
        m = repo(t)
        a = add_rule(m, "A session pushes its post", "s1aaaaaa", AT)
        git(t, "add", "-A")
        git(t, "commit", "-q", "-m", "a")
        from kitcore import landing
        with mock.patch("kitcore.distil.run", return_value={"wrote": False, "said": [], "proposed": []}):
            said, sha = landing.land_record(t, {}, "lf2-test", "", "", parts=(), posts={})
        self.assertTrue(sha, said)
        self.assertTrue(any(a in s and "as R2" in s for s in said), said)
        self.assertEqual(by(m, a)["id"], "R2")
        self.assertEqual(git(t, "status", "--porcelain").stdout.strip(), "")


BREAKS = "sed -i '/^def late_items(/a\\    return None' kit/hooks/task_sync.py  .kit/hooks/task_sync.py"


class VerbatimBreaks(unittest.TestCase):
    """FT1 I2: a ledger write keeps an entry's design_breaks shell command byte for byte (a sed's indentation is
    what it plants: squeezed to one space it plants another fault), and leaves an entry it does not change alone."""

    def setUp(self):
        self.t = tempfile.mkdtemp(prefix="lf2-")
        self.addCleanup(shutil.rmtree, self.t, True)
        self.m = memory(self.t)
        es = led.load_entries(self.m)
        es[0]["design_breaks"] = BREAKS
        led.save_entries(self.m, es)
        self.path = led.load_entries(self.m)[0]["_file"]

    def test_I2_a_write_keeps_design_breaks_byte_for_byte(self):
        self.assertEqual(led.load_entries(self.m)[0]["design_breaks"], BREAKS)
        r = led.observe(self.m, "A third entry written beside it", kind="observation", theme="lf2 i2")
        self.assertTrue(r.get("ok"), r)
        self.assertEqual(led.load_entries(self.m)[0]["design_breaks"], BREAKS)

    def test_stress_I2_tabs_and_runs_of_spaces_survive_a_proved_design_and_later_writes(self):
        odd = "sed -i 's/^\t\tx  =  1$/\t\tx = 2/' a.py   b.py"          # tabs, runs of spaces: each one is meant
        es = led.load_entries(self.m)
        es[1]["design_breaks"] = odd
        led.save_entries(self.m, es)
        led.observe(self.m, "An entry written after it", kind="observation", theme="lf2 stress")
        self.assertEqual(led.resolve(led.load_entries(self.m), es[1]["id"])["design_breaks"], odd)
        before = (Path(self.path).read_bytes(), os.stat(self.path).st_mtime_ns)
        for n in range(3):
            led.observe(self.m, "Another entry number %d beside it" % n, kind="observation", theme="lf2 stress")
            led.save_entries(self.m, led.load_entries(self.m))
        self.assertEqual((Path(self.path).read_bytes(), os.stat(self.path).st_mtime_ns), before)


if __name__ == "__main__":
    unittest.main()
