"""The owner, 2026-12-04: open posts are read at every resume. A red-on-main step a part had started is dropped once
its suite is green again, and kept while it is red. Break: drop the `suite` branch in step_drop and the first test
fails ("kept: a part already started it")."""
import importlib.util
import os
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location("kit_red_drop", os.path.join(ROOT, "scripts", "kit.py"))
kit = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kit)


class RedStepDrop(unittest.TestCase):
    def setUp(self):
        self.writes = []
        self.post = {"status": "in progress", "session_id": "s1", "red_on_main": "tests/test_x.py"}
        self.saved = (kit._steps._all_posts, kit._steps._board_write, kit._step_new._suite_green)
        kit._steps._all_posts = lambda db_path=None: {"r1": self.post}
        kit._steps._board_write = lambda *a, **k: self.writes.append(a) or True
        self.addCleanup(lambda: setattr(kit._steps, "_all_posts", self.saved[0]) or setattr(kit._steps, "_board_write", self.saved[1])
                        or setattr(kit._step_new, "_suite_green", self.saved[2]))

    def test_a_started_red_step_whose_suite_is_green_is_dropped(self):
        kit._step_new._suite_green = lambda suite, root=None: True
        r = kit._step_new.step_drop("r1")
        self.assertTrue(r["ok"], r)
        self.assertTrue(self.writes and self.writes[0][3].get("removed"), self.writes)

    def test_stress_still_red_is_kept_and_a_plain_started_step_too(self):
        kit._step_new._suite_green = lambda suite, root=None: False
        self.assertFalse(kit._step_new.step_drop("r1")["ok"])
        self.post.pop("red_on_main")
        self.assertIn("already started", kit._step_new.step_drop("r1")["why"])
        self.assertEqual(self.writes, [])

    def test_a_held_step_that_never_ran_is_dropped(self):
        """MAP3, 2026-12-04: held, then replaced by MAP6; drop refused it as started (its status was not "planned")."""
        self.post.clear(); self.post.update({"status": "held: waits", "held_prev_status": "planned"})
        self.assertTrue(kit._step_new.step_drop("r1")["ok"])
        self.post.update({"held_prev_status": "in progress"})
        self.assertIn("already started", kit._step_new.step_drop("r1")["why"])


if __name__ == "__main__":
    unittest.main()
