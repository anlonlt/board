"""P5.2: pillars and contributions.

- `.board/memory/pillars.md` holds 3-8 pillars (id, name, what it means, modules, rank, last contributions);
- every train gets a pillar (`trains new --pillar`; none named: the one its goal fits, marked assigned);
- `done`'s form asks `<pillar>: strengthens|repairs|extends: <what>`; a fix is `repairs` on a pillar, never a pillar;
- `land` records it on its pillar; strength is what was added (the `what` lines), never a count.

Run via: python3 -m unittest discover -s tests -p test_pillars.py
"""
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "kit"))
import kit  # noqa: F401,E402  (registers kit's globals for the kitcore modules)
from kitcore import pillars as P  # noqa: E402
from kitcore import form as F  # noqa: E402
from kitcore import steps as S  # noqa: E402

NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


def three():
    return {"pillars": [
        {"id": "board", "name": "The board", "means": "the owner sees and steers the work", "modules": ["kit/board/", "kit/kitcore/board_store.py"],
         "rank": 1, "owner_rank": 0, "since": "2026-12-01", "state": "active", "proposal": "", "last": []},
        {"id": "memory", "name": "The memory", "means": "sessions keep rules and lessons", "modules": ["kit/ledger.py", "kit/kitcore/distil.py"],
         "rank": 2, "owner_rank": 0, "since": "2026-12-01", "state": "active", "proposal": "", "last": []},
        {"id": "landing", "name": "Landing", "means": "the trunk moves only through land", "modules": ["kit/kitcore/landing.py"],
         "rank": 3, "owner_rank": 0, "since": "2026-12-01", "state": "active", "proposal": "", "last": []}], "vetoed": []}


def landed(pid, pillar, kind, what, at="2026-12-09T10:00:00Z", train="t", files=()):
    return {"part": pid.upper(), "train": train, "landed": "abc1234", "landed_at": at, "artifacts": list(files),
            "contribution": {"pillar": pillar, "kind": kind, "what": what}}


class Pillars(unittest.TestCase):
    def setUp(self):
        self.md = tempfile.mkdtemp(prefix="p52-")
        self.addCleanup(shutil.rmtree, self.md, True)
        P.save(self.md, three())

    def test_I3_pillars_md_round_trips_and_a_landed_contribution_lands_on_its_pillar(self):
        d = P.load(self.md)
        self.assertEqual([p["id"] for p in P.active(d)], ["board", "memory", "landing"])
        c, why = P.parse_contribution("- board: strengthens: the owner sees each pillar's gains on the card")
        self.assertEqual(why, "")
        self.assertEqual(P.check_contribution(self.md, c), "")
        self.assertTrue(P.record(self.md, "pl-pillars", c, now=NOW))
        self.assertFalse(P.record(self.md, "pl-pillars", c, now=NOW))          # once per post
        last = P.find(P.load(self.md), "board")["last"]
        self.assertEqual(len(last), 1)
        self.assertIn("pl-pillars strengthens: the owner sees", last[0])

    def test_I3_a_fix_is_repairs_on_a_pillar_never_a_pillar(self):
        for name in ("bugs", "fixes", "kit guards", "Kit-Guards"):
            self.assertTrue(P.banned(name), name)
        self.assertIsNone(P.parse_contribution("bugs: repairs: the guard refused a good push")[0])
        self.assertIsNone(P.parse_contribution("board: fixed: x")[0])            # the three kinds only
        c, _ = P.parse_contribution("landing: repairs: the land no longer loses the memory commit")
        self.assertEqual(c["kind"], "repairs")
        self.assertIn("no live pillar", P.check_contribution(self.md, {"pillar": "nowhere", "kind": "repairs", "what": "x"}))

    def test_I3_strength_is_what_was_added_not_a_count(self):
        posts = {"a": landed("a", "board", "strengthens", "one-row phone header"),
                 "b": landed("b", "board", "repairs", "the drawer no longer scrolls the page"),
                 "c": landed("c", "memory", "extends", "pillars distilled at land"),
                 "old": landed("old", "board", "strengthens", "long ago", at="2026-10-01T00:00:00Z"),
                 "open": dict(landed("open", "board", "strengthens", "not landed yet"), landed="")}
        v = P.pillar_view(posts, P.load(self.md), now=NOW)
        self.assertEqual(v["board"]["strengthens"], ["one-row phone header"])
        self.assertEqual(v["board"]["repairs"], ["the drawer no longer scrolls the page"])
        self.assertEqual(v["memory"]["extends"], ["pillars distilled at land"])
        lines = P.view_lines(posts, P.load(self.md), now=NOW)
        self.assertIn("one-row phone header", lines[0])
        self.assertNotRegex(lines[0], r"\b\d+ (strengthens|contributions)")     # what, not how many
        self.assertIn("nothing added", lines[2])

    def test_stress_I3_a_bugs_contribution_counts_as_repairs_on_the_pillar_its_files_fit(self):
        posts = {"x": landed("x", "bugs", "repairs", "the land lost its memory commit", files=["kit/kitcore/landing.py"])}
        v = P.pillar_view(posts, P.load(self.md), now=NOW)
        self.assertEqual(v["landing"]["repairs"], ["the land lost its memory commit"])
        self.assertNotIn("bugs", v)

    def test_I3_the_form_asks_for_it_once_pillars_exist_and_checks_it(self):
        base = "".join("## %s\n%s\n\n" % (k, "(nothing of his named)" if k == "asked" else "x") for k in F.FORM_PARTS
                       if k not in ("body",)) + "## body\nx\n"
        with mock.patch.object(F, "_memory_dir", return_value=self.md):
            f, err = F.read_form(base)
            self.assertIsNone(f)
            self.assertTrue([e for e in err if "contribution" in e])
            f, err = F.read_form(base.replace("## body", "## contribution\nmemory: strengthens: pillars kept at land\n\n## body"))
            self.assertEqual(err, [])
            self.assertEqual(f["contribution"], {"pillar": "memory", "kind": "strengthens", "what": "pillars kept at land"})
            _, err = F.read_form(base.replace("## body", "## contribution\nbugs: repairs: x\n\n## body"))
            self.assertTrue(err)
        empty = tempfile.mkdtemp(prefix="p52-none-")
        self.addCleanup(shutil.rmtree, empty, True)
        with mock.patch.object(F, "_memory_dir", return_value=empty):        # no pillars.md: nothing asked
            f, err = F.read_form(base)
            self.assertEqual(err, [])
            self.assertNotIn("contribution", f)

    def test_I3_a_train_gets_the_pillar_named_or_the_one_its_goal_fits(self):
        with mock.patch("kitcore.landing._memory_rel", return_value=self.md):
            self.assertEqual(S._pillar_for("anything", "memory"), ("memory", False, ""))
            pil, assigned, why = S._pillar_for("The owner sees and steers the board from the phone", "")
            self.assertEqual((pil, assigned, why), ("board", True, ""))
            self.assertIn("no live pillar", S._pillar_for("g", "nowhere")[2])
            self.assertIn("repairs", S._pillar_for("g", "fixes")[2])
            writes = []
            with mock.patch.object(S, "_all_posts", return_value={}), \
                    mock.patch.object(S, "_board_write", side_effect=lambda *a, **k: writes.append(a) or True):
                res = S.trains_new("phone", "The owner steers the board from the phone")
            self.assertTrue(res["ok"])
            self.assertEqual(writes[0][3]["pillar"], "board")
            self.assertTrue(writes[0][3]["pillar_assigned"])
            self.assertIn("assigned", res["pillar"])


if __name__ == "__main__":
    unittest.main()
