"""A train is one goal (the owner, 2026-11-26: "isn't the train kind of long?" - `cli` held 46 steps of a dozen goals).
`kit.py trains new <id> --goal` writes its record (`_train-<id>`); `trains close` stops new steps on it; `step new`
refuses a closed train, and a train with no record and no step yet (never a step count); the orchestrator's
resume names trains past their size or age and steps "in progress" nobody touched for a day.

Run via: python3 -m unittest tests.test_trains -v
"""
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_handoff import kit  # noqa: E402

NOW = "2026-11-26T12:00:00Z"


def steps(train, n, status="complete", day="2026-11-25"):
    return {"%s-%d" % (train, i): {"part": "S%d" % i, "train": train, "status": status, "created_at": day + "T00:00:%02dZ" % i}
            for i in range(n)}


class Board:
    def __init__(self, posts):
        self.posts = dict(posts)

    def __enter__(self):
        self.p = [mock.patch.object(kit._steps, "_all_posts", side_effect=lambda *a, **k: dict(self.posts)),
                  mock.patch.object(kit._steps, "_board_write", side_effect=self.write),
                  mock.patch.object(kit._steps, "_write_step_prompt", return_value=("docs/prompts/x.md", True))]
        for x in self.p:
            x.start()
        return self

    def write(self, cmd, coll, did, data, env=None):
        self.posts[did] = data
        return True

    def __exit__(self, *a):
        for x in self.p:
            x.stop()


class Trains(unittest.TestCase):
    def setUp(self):
        del kit._config_sync.BOARD_ERRORS[:]

    def test_a_new_train_needs_its_goal_first(self):
        with Board({}) as b:
            r = kit._step_new.step_new("agy", "A1", "x", task="one thing")
            self.assertIn("trains new agy --goal", r["error"])
            self.assertTrue(kit._steps.trains_new("agy", "agy runs the kit as Claude Code does")["ok"])
            r = kit._step_new.step_new("agy", "A1", "x", task="one thing")
            self.assertNotIn("error", r); self.assertEqual(r["train_goal"], "agy runs the kit as Claude Code does")
            self.assertIn("error", kit._steps.trains_new("agy", "again"))          # one record per train
            self.assertIn("error", kit._steps.trains_new("x", ""))                 # no goal, no train

    def test_a_closed_train_takes_no_step_and_is_never_closed_with_an_open_one(self):
        # CA2 (command audit 2026-12-10 § 2): a close says "its goal is met": never with a step open, never without why
        with Board(dict(steps("cli", 3), **{"cli-open": {"part": "CL9", "train": "cli", "status": "in progress"}})) as b:
            r = kit._steps.trains_close("cli", "its goal is met")
            self.assertIn("CL9", r["error"]); self.assertNotEqual(str((b.posts.get("_train-cli") or {}).get("status")), "closed")
            b.posts["cli-open"]["status"] = "dropped"
            self.assertIn("error", kit._steps.trains_close("cli", ""))
            self.assertTrue(kit._steps.trains_close("cli", "its goal is met")["closed"])
            self.assertIn("is closed (its goal is met)", kit._step_new.step_new("cli", "CL50", "x", task="t")["error"])

    def test_an_open_train_takes_a_step_whatever_its_count(self):
        # limit audit (2026-12-10): the 12-step cap matched agy's update_steps list, not a measure of trains (the owner:
        # "a sliding window, not a cap"); a train ends when its goal is met (trains close, LR1's autoclose), not at a count
        with Board(steps("cli", 40)) as b:
            r = kit._step_new.step_new("cli", "CL50", "x", task="t")
            self.assertNotIn("error", r); self.assertIn(r["post"], b.posts)
        self.assertFalse(hasattr(kit._steps, "TRAIN_MAX_STEPS"))

    def test_an_unreadable_board_is_an_error_not_an_empty_one(self):
        kit._config_sync.BOARD_ERRORS.append("the board server refused or failed: HTTP Error 401")
        with Board({}):
            self.assertIn("401", kit._steps.trains_new("agy", "g")["error"])
            self.assertIn("401", kit._step_new.step_new("agy", "A1", "x", task="t")["error"])


class OrchestratorSees(unittest.TestCase):
    def test_long_old_trains_and_untouched_steps_are_named(self):
        posts = dict(steps("cli", 14, day="2026-11-20"))
        posts["cli-live"] = {"part": "CL8", "train": "cli", "status": "in progress", "created_at": "2026-11-20T00:00:00Z",
                             "updated_at": "2026-11-22T00:00:00Z"}
        posts.update(steps("demo", 3))
        posts["demo-now"] = {"part": "D9", "train": "demo", "status": "in progress", "updated_at": "2026-11-26T11:00:00Z"}
        out = "\n".join(kit._steps.train_lines(posts, now=NOW))
        self.assertIn("train `cli`: open 6.5 days (at most 4); 1 open", out); self.assertNotIn("15 steps", out); self.assertNotIn("train `demo`", out)
        self.assertIn("`cli-live` (CL8)", out); self.assertNotIn("demo-now", out)

    def test_a_closed_train_is_not_named_again(self):
        posts = dict(steps("cli", 14, day="2026-11-20"), **{"_train-cli": {"kind": "train", "train": "cli", "status": "closed"}})
        self.assertNotIn("train `cli`", "\n".join(kit._steps.train_lines(posts, now=NOW)))


if __name__ == "__main__":
    unittest.main()
