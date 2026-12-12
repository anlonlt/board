"""V1: the owner-facing fields on each post and the view cards (`_now`, `_playbook`, `_blueprint`; V7c's `_limits`).

Every shown state is `state.view`'s; each card group holds at most 7 lines plus "N more"; a rebuild with nothing new
writes nothing; in all-boards mode each attached board keeps its own cards.

Run via: python3 -m unittest tests.test_view_fields -v
"""
import http.client
import importlib.util
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for p in (ROOT / "kit", ROOT / "kit" / "board"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))
os.environ["KIT_NO_FUNNEL"] = "1"

import kit_cards as kc  # noqa: E402
from kitcore import limits, state  # noqa: E402

FIX = ROOT / "tests" / "fixtures" / "v7a_limits"


def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, str(ROOT / rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


bs = _load("view_fields_board_server", "kit/board/board_server.py")

LEDGER = "".join("## R%d (rule, active): rule number %d\n- check: x\n\n" % (i, i) for i in range(1, 12)) + \
    "## D1 (decision, active): one decision\n\n## R99 (rule, retired): gone\n"


def _root(d, name, ledger=LEDGER):
    r = os.path.join(d, name)
    for sub in (".kit", ".board/memory", "kit/kitcore", "scripts"):
        os.makedirs(os.path.join(r, sub), exist_ok=True)
    with open(os.path.join(r, ".kit", "config.json"), "w") as fh:
        json.dump({"project": name}, fh)
    with open(os.path.join(r, ".kit", "board.html"), "w") as fh:
        fh.write("<html><head></head><body></body></html>")
    with open(os.path.join(r, ".board", "memory", "ledger.md"), "w") as fh:
        fh.write(ledger)
    with open(os.path.join(r, "kit", "kitcore", "mod_a.py"), "w") as fh:
        fh.write('"""Module A of %s."""\n' % name)
    limits.record(r, "claude", json.loads((FIX / "claude_web_list_events.json").read_text()), account="claude-main",
                  now="2026-12-10T12:00:00Z")
    return r


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = tempfile.mkdtemp()
        cls.roots = {"prim": _root(cls.d, "prim"), "other": _root(cls.d, "other", "## X1 (rule, active): other's rule\n")}
        cls.srv, cls.store = bs.start_server(cls.roots["prim"], port=0, token="T", attach={"other": cls.roots["other"]})
        cls.other = cls.srv._extra_stores["other"]["store"]
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        shutil.rmtree(cls.d, True)

    def setUp(self):
        for st in (self.store, self.other):
            with st.lock:
                for t in ("docs", "changes", "links"):
                    st.conn.execute("DELETE FROM " + t)
                st.conn.commit()

    def doc(self, did, st=None):
        return (st or self.store).get_doc("posts", did).get("data") or {}

    def ver(self, did, st=None):
        return (st or self.store).get_doc("posts", did).get("version")

    def rq(self, path):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", path, headers={"X-Kit-Token": "T"})
        r = c.getresponse()
        body = json.loads(r.read().decode())
        c.close()
        return body


POSTS = {
    "q1": {"title": "Pick a name", "column": "question"},
    "q2": {"title": "Pick a port", "column": "question", "default_option": "8765", "due": "2026-12-12"},
    "run1": {"title": "Running step", "train": "t", "part": "R1", "status": "in progress", "column": "info",
             "subtasks": [{"n": 1, "title": "one", "status": "done"}, {"n": 2, "title": "two", "status": "doing"},
                          {"n": 3, "title": "three", "status": "planned"}, {"n": 4, "title": "gone", "status": "dropped"}]},
    "wait1": {"title": "Waiting step", "train": "t", "part": "W1", "status": "planned", "column": "info", "after": ["R1"]},
    "done1": {"title": "Done step", "train": "t", "part": "D1", "status": "complete", "column": "done"},
}


class OwnerFields(Base):
    def put_all(self):
        for k, v in POSTS.items():
            self.store.set_doc("posts", k, dict(v))

    def test_I1_every_post_carries_the_owner_fields_equal_to_state_view(self):
        self.put_all()
        for k in POSTS:
            d = self.doc(k)
            for key in kc.OWNER_KEYS:
                self.assertIn(key, d, (k, key))
            self.assertEqual(d["view_state"], state.view(d), k)
        self.assertEqual(self.doc("q2")["view_state"], "default")
        self.assertEqual(self.doc("run1")["items"], {"done": 1, "total": 3, "now": "two"})
        self.assertEqual([w["ref"] for w in self.doc("wait1")["waits_on"]], ["R1"])
        self.assertEqual(self.doc("done1")["waits_on"], [])

    def test_stress_I1_an_update_and_a_dependency_closing_move_the_fields(self):
        self.put_all()
        self.store.update_doc("posts", "q1", {"column": "done", "status": "complete"})
        self.assertEqual(self.doc("q1")["view_state"], "done")
        # the step wait1 waits on closes: wait1 itself is not written, its waits_on still follows
        self.store.update_doc("posts", "run1", {"status": "complete", "column": "done"})
        self.assertEqual(self.doc("wait1")["waits_on"], [])
        # a caller that sends a stale view_state is overwritten by the truth
        self.store.set_doc("posts", "q3", {"title": "x", "column": "question", "view_state": "done"})
        self.assertEqual(self.doc("q3")["view_state"], "you")
        # special documents never get owner fields
        self.store.set_doc("posts", "_prefs", {"sections": {}})
        self.assertNotIn("view_state", self.doc("_prefs"))

    def test_I2_now_card_shows_each_open_post_in_its_view_group(self):
        self.put_all()
        now = self.doc("_now")
        self.assertEqual(now["card"], "now")
        shown = {ln["id"]: g for g, grp in now["groups"].items() for ln in grp["lines"]}
        for k in POSTS:
            v = state.view(self.doc(k))
            if v == "done":
                self.assertNotIn(k, shown)
            else:
                self.assertEqual(shown[k], v, k)
        later = [ln for ln in now["groups"]["later"]["lines"] if ln["id"] == "wait1"][0]
        self.assertEqual(later["why"], "Running step")

    def test_stress_I2_sizes_are_capped(self):
        long = "word " * 200
        for i in range(30):
            self.store.set_doc("posts", "q%02d" % i, {"title": long, "column": "question"})
        g = self.doc("_now")["groups"]["you"]
        self.assertEqual(len(g["lines"]), kc.GROUP_CAP)
        self.assertEqual(g["more"], 30 - kc.GROUP_CAP)
        self.assertTrue(all(len(ln["title"]) <= kc.LINE_CAP for ln in g["lines"]))
        pb = self.doc("_playbook")["groups"]["rule"]
        self.assertEqual((len(pb["lines"]), pb["more"]), (7, 4))
        self.assertNotIn("R99", json.dumps(self.doc("_playbook")))
        self.assertLess(len(json.dumps(self.doc("_now"))), 8000)

    def test_I3_rebuild_is_idempotent(self):
        self.put_all()
        vers = {c: self.ver(c) for c in kc.VIEW_CARDS}
        self.assertTrue(all(vers.values()), vers)
        self.store.update_doc("posts", "q1", {"title": "Pick a name"})       # nothing a card shows changed
        self.assertEqual({c: self.ver(c) for c in kc.VIEW_CARDS}, vers)
        self.store.update_doc("posts", "q1", {"title": "Pick a better name"})
        self.assertEqual(self.ver("_now"), vers["_now"] + 1)
        self.assertEqual(self.ver("_playbook"), vers["_playbook"])
        self.assertEqual(self.ver("_blueprint"), vers["_blueprint"])

    def test_stress_I3_playbook_rebuilds_only_when_the_ledger_changes(self):
        self.put_all()
        v = self.ver("_playbook")
        led = os.path.join(self.roots["prim"], ".board", "memory", "ledger.md")
        try:
            with open(led, "a") as fh:
                fh.write("## R50 (rule, active): a new rule\n")
            self.store.update_doc("posts", "q1", {"title": "again"})
            self.assertEqual(self.ver("_playbook"), v + 1)
            self.assertEqual(self.doc("_playbook")["groups"]["rule"]["more"], 5)   # R50 is the 12th rule: past the cap
        finally:
            with open(led, "w") as fh:
                fh.write(LEDGER)


class Limits(Base):
    def test_I7_limits_card_one_line_per_account_fullest_first(self):
        """V7c: the card names each window in words and keeps its highest one for the chip."""
        r = self.roots["prim"]
        limits.record(r, "agy", json.loads((FIX / "agy_usage.json").read_text()), account="agy", now="2026-12-10T12:00:00Z")
        try:
            self.store.set_doc("posts", "q1", {"title": "x", "column": "question"})
            card = self.doc("_limits")
            self.assertEqual(card["card"], "limits")
            self.assertEqual([a["account"] for a in card["accounts"]], ["agy", "claude-main"])
            cl = card["accounts"][1]
            self.assertEqual([(w["label"], w["pct"]) for w in cl["windows"]], [("5-hour", 6), ("Weekly", 21)])
            self.assertEqual((cl["top"]["label"], cl["top"]["pct"], cl["top"]["resets_at"]), ("Weekly", 21, "2026-12-13T17:00:00Z"))
            self.assertEqual(card["accounts"][0]["top"]["pct"], 100)
        finally:
            os.remove(os.path.join(limits.local_dir(r), "agy-agy.json"))

    def test_stress_I7_rebuilt_only_when_a_reading_changes(self):
        self.store.set_doc("posts", "q1", {"title": "x", "column": "question"})
        v = self.ver("_limits")
        self.assertTrue(v)
        self.store.update_doc("posts", "q1", {"title": "y"})
        self.assertEqual(self.ver("_limits"), v)
        f = os.path.join(limits.local_dir(self.roots["prim"]), "claude-claude-main.json")
        data = json.load(open(f))
        data["windows"][1]["used"] = 0.5
        with open(f, "w") as fh:
            json.dump(data, fh)
        st = os.stat(f)
        os.utime(f, ns=(st.st_atime_ns, st.st_mtime_ns + 10 ** 9))
        try:
            self.store.update_doc("posts", "q1", {"title": "z"})
            self.assertEqual(self.ver("_limits"), v + 1)
            self.assertEqual(self.doc("_limits")["accounts"][0]["top"]["pct"], 50)
        finally:
            limits.record(self.roots["prim"], "claude", json.loads((FIX / "claude_web_list_events.json").read_text()),
                          account="claude-main", now="2026-12-10T12:00:00Z")

    def test_I10_no_window_is_not_available_and_the_card_is_capped(self):
        card = kc.limits_card({"agy_web-x": {"platform": "agy_web", "account": "x", "windows": []}})
        self.assertEqual((card["accounts"][0]["available"], card["accounts"][0]["top"]), (False, None))
        many = {"c-%d" % i: {"platform": "claude", "account": "c%d" % i, "windows": [{"name": "five_hour", "used": i / 10}]}
                for i in range(10)}
        card = kc.limits_card(many)
        self.assertEqual((len(card["accounts"]), card["more"]), (kc.GROUP_CAP, 3))
        self.assertEqual(card["accounts"][0]["account"], "c9")
        self.assertEqual(kc.limits_card({})["accounts"], [])


class AllBoards(Base):
    def test_I4_all_boards_keep_each_repos_cards(self):
        """[cross-entry] through the HTTP route the page reads in all-boards mode."""
        self.store.set_doc("posts", "a", {"title": "prim question", "column": "question"})
        self.other.set_doc("posts", "b", {"title": "other question", "column": "question"})
        docs = {d["id"]: d["data"] for d in self.rq("/_api/db/posts?repo=all")["docs"]}
        self.assertIn("_now", docs)
        self.assertIn("_now@other", docs)
        self.assertEqual(docs["_now@other"]["_repo"], "other")
        ids = lambda d: [ln["id"] for ln in d["groups"]["you"]["lines"]]  # noqa: E731
        self.assertEqual(ids(docs["_now"]), ["a"])
        self.assertEqual(ids(docs["_now@other"]), ["b"])
        self.assertIn("X1", json.dumps(docs["_playbook@other"]))
        self.assertNotIn("X1", json.dumps(docs["_playbook"]))

    def test_stress_I4_the_primary_board_alone_has_no_suffixed_cards(self):
        self.store.set_doc("posts", "a", {"title": "prim question", "column": "question"})
        ids = [d["id"] for d in self.rq("/_api/db/posts")["docs"]]
        self.assertIn("_now", ids)
        self.assertFalse([i for i in ids if "@" in i], ids)


class Blueprint(unittest.TestCase):
    """B2j: the floor plan's rooms: each folder's size, module count, churn and biggest module, its modules biggest first."""

    def test_I1_a_room_carries_its_size_churn_and_biggest_module(self):
        rows = [{"path": "kit/a/one.py", "doc": "One", "lines": 120}, {"path": "kit/a/two.py", "doc": "Two", "lines": 900},
                {"path": "kit/b/three.py", "doc": "Three", "lines": 40}]
        churn = {"kit/a/one.py": 3, "kit/a/two.py": 2, "elsewhere.py": 7}
        g = kc.blueprint_card(rows, churn)["groups"]
        self.assertEqual(sorted(g), ["kit/a", "kit/b"])
        self.assertEqual(g["kit/a"]["size"], 120 + 900)
        self.assertEqual(g["kit/a"]["modules"], 2)
        self.assertEqual(g["kit/a"]["churn"], 3 + 2)
        self.assertEqual(g["kit/a"]["biggest"], {"id": "kit/a/two.py", "lines": 900})
        self.assertEqual([m["id"] for m in g["kit/a"]["lines"]], ["kit/a/two.py", "kit/a/one.py"])
        self.assertEqual(g["kit/b"]["churn"], 0)

    def test_I2_a_room_past_the_cap_keeps_its_whole_size(self):
        rows = [{"path": "d/m%d.py" % i, "doc": "m", "lines": i + 1} for i in range(kc.GROUP_CAP + 3)]
        g = kc.blueprint_card(rows)["groups"]["d"]
        self.assertEqual(len(g["lines"]), kc.GROUP_CAP)
        self.assertEqual(g["more"], 3)
        self.assertEqual(g["modules"], kc.GROUP_CAP + 3)
        self.assertEqual(g["size"], sum(r["lines"] for r in rows))


class MemoryGrouping(unittest.TestCase):
    """B2j after DS1: the principles, the distiller's open proposals and the unplaced entries come with the Memory card."""

    LED = "## R1 (rule, active): one\nenforced_by: test:tests/test_a.py\n\n## R2 (rule, active): two\n\n## R3 (rule, active): three\n"

    def test_I1_principles_say_how_many_of_their_entries_are_checked(self):
        c = kc.playbook_card(self.LED, principles=[{"id": "T1", "theme": "A", "load": "start", "wording": "w", "owner": [], "entries": ["R1", "R2"]}])
        self.assertEqual([(p["id"], p["entries"], p["checked"]) for p in c["principles"]], [("T1", ["R1", "R2"], 1)])

    def test_I2_a_proposal_carries_the_words_he_judges(self):
        props = [{"id": "G1", "change": "fit", "entry": "R3", "principle": "T1"},
                 {"id": "G2", "change": "reword", "principle": "T1", "wording": "better"}]
        c = kc.playbook_card(self.LED, principles=[{"id": "T1", "theme": "A", "wording": "old words", "entries": ["R1"]}], proposals=props, unplaced=["R3"])
        g1, g2 = c["proposals"]
        self.assertEqual((g1["id"], g1["entry_title"], g1["principle_was"]), ("G1", "three", "old words"))
        self.assertEqual((g2["id"], g2["wording"], g2["principle_was"]), ("G2", "better", "old words"))
        self.assertEqual(c["unplaced"], [{"id": "R3", "title": "three"}])

    def test_I3_a_ledger_folder_reads_as_one_ledger(self):
        d = tempfile.mkdtemp()
        try:
            for i in (2, 1):
                with open(os.path.join(d, "R%d.md" % i), "w") as fh:
                    fh.write("## R%d (rule, active): rule %d\n" % (i, i))
            self.assertEqual(kc.playbook_card(bs._ledger_text(d))["stages"]["total"], 2)
        finally:
            shutil.rmtree(d)


class MemoryAndPillars(unittest.TestCase):
    """B2j: Memory's opening groups, themes and redo summary; V4's pillars card."""

    def test_I1_a_capped_stage_keeps_its_rest_so_it_opens(self):
        led = "".join("## R%d (rule, active): rule %d\ntheme: t\n\n" % (i, i) for i in range(1, kc.GROUP_CAP + 4))
        st = kc.playbook_card(led)["stages"]["rules"]
        self.assertEqual(len(st["lines"]), kc.GROUP_CAP)
        self.assertEqual(len(st["rest"]), st["more"])
        self.assertEqual(len(st["lines"]) + len(st["rest"]), kc.GROUP_CAP + 3)

    def test_I2_themes_and_redo_come_with_the_card(self):
        themes = "# Themes\n\n## working alone\nwords: ask, stop\nentries: D12, R6\n"
        rows = [{"fault": "its own", "kind": "report", "minutes": 10, "tokens": 5, "step": "a"},
                {"fault": "its own", "kind": "report", "minutes": 2, "tokens": 1, "step": "b"},
                {"fault": "another step", "kind": "breaks", "minutes": 1, "tokens": 0, "step": "a"}]
        c = kc.playbook_card("## R1 (rule, active): r\n", None, themes, rows)
        self.assertEqual(c["themes"], [{"name": "working alone", "words": ["ask", "stop"], "entries": ["D12", "R6"]}])
        self.assertEqual(c["redo"]["n"], 3)
        top = c["redo"]["causes"]["lines"][0]
        self.assertEqual((top["kind"], top["n"], top["minutes"], top["steps"]), ("report", 2, 12.0, ["a", "b"]))

    def test_I3_pillars_card_keeps_their_order_what_each_gained_and_each_trains_pillar(self):
        live = [{"id": "web", "name": "Web", "means": "w", "proposal": "seed:web", "modules": ["kit/claude/"]},
                {"id": "know", "name": "Know", "means": "k", "modules": []}]
        view = {"know": {"strengthens": ["a"], "repairs": [], "extends": ["b"]}}
        c = kc.pillars_card(live, view, {"memory": "know", "none": ""})
        self.assertEqual([(p["n"], p["id"]) for p in c["pillars"]], [(1, "web"), (2, "know")])
        self.assertEqual(c["pillars"][1]["gained"], {"strengthens": ["a"], "repairs": [], "extends": ["b"]})
        self.assertEqual(c["pillars"][0]["proposal"], "seed:web")
        self.assertEqual(c["trains"], {"memory": "know"})


if __name__ == "__main__":
    unittest.main()
