"""P3.1c (owner, 2026-12-08; restores CL9b's `check_asked`, `check_his_words` and `plain_notes`, deleted by P3.1a):
done's check 8, the report, also checks the owner's words, with no new check (rule 3: the count stays 8).

- each owner comment that started the step (`sources`) is in `asked`;
- each `asked` item is named by a bar or a not_checked item ("(asked <id>)"), and its quote is in his comment's text;
- each owner comment under the post has an answer in its thread;
- the post's lead and verdict, which he reads first, name no file, hash or `code` (DESIGN-PRINCIPLES §9), except a
  name he used himself (the title, his quotes), a link's target, a product name (Node.js) and a picture or sound.
"""
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_done_checks as T  # noqa: E402
from test_done_checks import kit, D, home  # noqa: E402

HIS = {"c1": {"post_id": "elsewhere", "from": "owner", "text": "Make the  lead plain, please", "created_at": "2026-12-08T01:00:00Z"},
       "c2": {"post_id": "elsewhere", "from": "agent", "text": "ok", "created_at": "2026-12-08T01:01:00Z"}}


class OwnerWords(T.Stubbed):
    def setUp(self):
        super().setUp()
        self.under = {}
        for name, f in (("_get_comment", lambda cid, db_path=None: HIS.get(cid)),
                        ("_post_comments", lambda pid, db_path=None: dict(self.under))):
            p = mock.patch.object(home(name), name, f)
            p.start()
            self.addCleanup(p.stop)

    def refusals(self):
        rc, txt = self.done()
        return rc, [l for l in txt.splitlines() if l.startswith("  fix: ")], txt

    def test_a_source_of_his_missing_from_asked_is_refused(self):
        self.post["sources"] = ["c1"]
        rc, fx, txt = self.refusals()
        self.assertEqual(rc, 1, txt)
        self.assertTrue(any("c1 started this step" in l for l in fx), txt)
        self.assertTrue(all(l.startswith("  fix: report:") for l in fx), fx)

    def test_an_agents_source_is_not_his(self):
        self.post["sources"] = ["c2"]
        self.assertEqual(self.done()[0], 0)

    def test_an_asked_item_no_bar_names_is_refused_then_named_passes(self):
        self.post.update(sources=["c1"], asked=[{"id": "c1", "quote": "make the lead plain"}])
        rc, fx, txt = self.refusals()
        self.assertEqual(rc, 1, txt)
        self.assertTrue(any("asked c1: answered by no bar" in l for l in fx), txt)
        self.post["bars"] = ["3 of 3 leads plain (asked c1)"]
        rc, txt = self.done()
        self.assertEqual(rc, 0, txt)
        self.post["bars"], self.post["not_checked"] = ["none: nothing measured"], ["the lead on a phone (asked c1)"]
        self.assertEqual(self.done()[0], 0)

    def test_a_quote_not_in_his_comment_is_refused(self):
        self.post.update(asked=[{"id": "c1", "quote": "make everything plain"}], bars=["x (asked c1)"])
        rc, fx, txt = self.refusals()
        self.assertEqual(rc, 1, txt)
        self.assertTrue(any("quote is not in that comment" in l for l in fx), txt)

    def test_a_comment_not_on_this_board_is_a_note_not_a_refusal(self):
        self.post.update(asked=[{"id": "gone", "quote": "anything"}], bars=["x (asked gone)"])
        rc, txt = self.done()
        self.assertEqual(rc, 0, txt)
        self.assertIn("not verified", txt)

    def test_an_asked_entry_without_id_or_quote_is_refused(self):
        self.post["asked"] = [{"id": "c1"}]
        self.assertEqual(self.done()[0], 1)

    def test_his_comment_under_the_post_with_no_answer_is_refused_answered_passes(self):
        self.under = {"o1": {"post_id": T.PID, "from": "owner", "text": "why this?", "created_at": "2026-12-08T02:00:00Z"}}
        rc, fx, txt = self.refusals()
        self.assertEqual(rc, 1, txt)
        self.assertTrue(any("o1 has no answer" in l for l in fx), txt)
        self.under["a1"] = {"post_id": T.PID, "from": "agent", "text": "because", "reply_to": "o1", "created_at": "2026-12-08T02:01:00Z"}
        self.assertEqual(self.done()[0], 0)

    def test_a_like_or_an_answer_card_needs_no_answer(self):
        self.under = {"o1": {"post_id": T.PID, "from": "owner", "text": "\U0001F44D", "created_at": "2026-12-08T02:00:00Z"},
                      "o2": {"post_id": T.PID, "from": "owner", "text": "Answer: yes", "created_at": "2026-12-08T02:00:00Z"}}
        self.assertEqual(self.done()[0], 0)

    def test_the_lead_and_verdict_name_no_file_hash_or_code(self):
        for field, text in (("body", "Changed `done` in done.py.\n\n## How\nx"), ("body", "Landed as 5112fa576.\n"),
                            ("verdict", "It works with `--enforced`.")):
            self.post = dict(T.GOOD, **{field: text})
            rc, fx, txt = self.refusals()
            self.assertEqual(rc, 1, (field, text, txt))
            self.assertTrue(any("he reads this first" in l for l in fx), txt)

    def test_names_below_the_lead_his_own_links_products_and_media_are_fine(self):
        ok = ["The page loads faster.\n\n## Under the hood\n`done` in done.py, 5112fa576.",
              "Built on Node.js; listen to the take `a.wav`; see [the plan](docs/PLAN.md).",
              "The kit.py file you named is split."]
        for body in ok:
            self.post = dict(T.GOOD, body=body, title="split kit.py")
            rc, txt = self.done()
            self.assertEqual(rc, 0, (body, txt))

    def test_still_8_checks(self):
        self.assertEqual(len(D.DONE_CHECKS), 8)


if __name__ == "__main__":
    unittest.main()
