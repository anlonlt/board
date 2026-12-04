"""RED-LR1-LEAN-RESUME-3: resume's trains part stops growing with the number of steps and trains (scripts/kit.py:
_train_lines, _cap_trains, _step_rank). Trimming once was not a fix: the live board grew from 19,089 to 21,527 bytes the
same day. Each test is named for an intent case of the step's post."""
import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import temp_cleanup  # noqa: E402,F401  CL52: the folders this file makes go at exit

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load():
    spec = importlib.util.spec_from_file_location("kit_rlr3", os.path.join(ROOT, "scripts", "kit.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


kit = load()


def step(train, i, status="planned", sess="", title=None):
    p = {"title": title or "step %d of train %s, a title as long as a real one is on the board" % (i, train),
         "part": "%s%d" % (train[:3].upper(), i), "train": train, "status": status, "column": "info",
         "created_at": "2026-12-04T%02d:%02d:00Z" % (i // 60 % 24, i % 60), "updated_at": "2026-12-04T01:00:00Z"}
    if sess:
        p["session_id"] = sess
    return p


def board(n_trains, per_train, running=0, prefix="t"):
    posts = {}
    for t in range(n_trains):
        name = "%s%02d" % (prefix, t)
        for i in range(per_train):
            st, sess = ("in progress", "session_web%d_%d" % (t, i)) if i < running else ("planned", "")
            posts["%s-s%d" % (name, i)] = step(name, i, st, sess)
    return posts


def trains_part(posts):
    with mock.patch.object(kit, "_step_location_lines", return_value=[]), \
            mock.patch.object(kit, "_launch_traces", return_value=None), \
            mock.patch.object(kit, "_board_write", side_effect=AssertionError("a test never writes the board")):
        lines, n = kit._train_lines(posts, set())
    return "\n".join(lines), n


class TrainsStopGrowing(unittest.TestCase):
    def test_I1_forty_trains_print_no_more_than_twelve(self):
        small, n12 = trains_part(board(12, 6, running=2))        # trains as the live board has them: two running each
        big, n40 = trains_part(board(40, 6, running=2))
        self.assertEqual((n12, n40), (12, 40))
        self.assertLessEqual(len(big), kit.TRAINS_BUDGET + 1500, len(big))
        self.assertLess(len(big) - len(small), 2500, (len(small), len(big)))    # the budget's last train and one line
        huge, _ = trains_part(board(80, 6, running=2))
        self.assertLessEqual(abs(len(huge) - len(big)), 4, (len(big), len(huge)))  # 40 more trains: only a count changes
        self.assertIn("Other trains (", big)
        self.assertIn("kit.py trains list", big)
        self.assertIn("and %d more" % (40 - kit.TRAINS_NAMED - big.count("## Train ")), big)

    def test_stress_I1_two_hundred_trains_with_long_names_stay_bounded(self):
        posts = board(200, 2, prefix="a-train-whose-name-is-much-longer-than-usual-")
        text, n = trains_part(posts)
        self.assertEqual(n, 200)
        self.assertLessEqual(len(text), kit.TRAINS_BUDGET + 2500, len(text))
        self.assertEqual(text.count("Other trains ("), 1)

    def test_I2_a_train_with_thirty_open_steps_prints_a_fixed_number(self):
        text, _ = trains_part(board(1, 30))
        self.assertEqual(text.count("- [ ] "), kit.TRAIN_STEPS_SHOWN)
        self.assertIn("- %d more open steps: `python3 -I .kit/kit.py train t00`" % (30 - kit.TRAIN_STEPS_SHOWN), text)
        ten, _ = trains_part(board(1, 10))
        self.assertEqual(len(text), len(ten) + len(str(30 - kit.TRAIN_STEPS_SHOWN)) - len(str(10 - kit.TRAIN_STEPS_SHOWN)))

    def test_stress_I2_held_and_planned_steps_by_the_hundred(self):
        posts = board(1, 300)
        for i, (pid, p) in enumerate(sorted(posts.items())):
            if i % 2:
                p["status"] = "held: waits on something else that is not yet landed"
        text, _ = trains_part(posts)
        self.assertEqual(text.count("\n- [") + text.startswith("- ["), kit.TRAIN_STEPS_SHOWN)
        self.assertLess(len(text), 2000, len(text))

    def test_I3_a_stalled_step_is_never_the_one_hidden(self):
        posts = board(1, 12)
        posts["t00-s11"].update(status="in progress", session_id="session_gone")   # the last one made: stalled
        text, _ = trains_part(posts)
        self.assertIn("T0011", text)
        self.assertIn("[~] T0011", text)
        self.assertEqual(text.count("- [ ] "), kit.TRAIN_STEPS_SHOWN - 1)

    def test_stress_I3_trains_with_running_steps_come_before_trains_of_planned_steps(self):
        posts = board(30, 3, prefix="a")                        # 30 trains of planned steps, sorted before "z"
        posts.update(board(3, 3, running=1, prefix="z"))       # 3 trains with a stalled step, sorted last by name
        text, _ = trains_part(posts)
        for t in ("z00", "z01", "z02"):
            self.assertIn("## Train %s" % t, text)
            self.assertIn("%s0" % t[:3].upper(), text)
        self.assertLess(text.index("## Train z00"), text.index("Other trains"))
        self.assertNotIn("## Train a29", text)

    def test_stress_I3_a_running_train_past_the_budget_is_named_running(self):
        posts = board(40, 6, running=3, prefix="r")
        text, _ = trains_part(posts)
        self.assertRegex(text, r"Other trains \(\d+\): r\d\d \(6 open, 3 running\)")


def live_copy(test):
    d = tempfile.mkdtemp()
    r = subprocess.run(["git", "-C", ROOT, "archive", "origin/board-mirror"], capture_output=True)
    test.assertEqual(r.returncode, 0, "no git copy of the board here (origin/board-mirror)")
    subprocess.run(["tar", "-x", "-C", d], input=r.stdout, check=True)
    return d


class OnTheLiveBoard(unittest.TestCase):
    def resume_with(self, extra):
        d = live_copy(self)
        real = kit._load_board_docs
        with mock.patch.object(kit, "_load_board_docs", side_effect=lambda *a, **k: (dict(real(*a, **k)[0], **extra),
                                                                                      real(*a, **k)[1])), \
                mock.patch.object(kit, "_board_write", side_effect=AssertionError("a test never writes the board")):
            return kit.resume(d, alive=set())

    def test_I5_goal_the_live_board_resume_is_under_the_bar(self):
        out = self.resume_with({})
        self.assertLess(len(out), kit.RESUME_BYTES, len(out))
        self.assertIn("## Train ", out)

    def test_stress_I5_goal_twenty_more_trains_of_planned_steps_keep_it_under_the_bar(self):
        out = self.resume_with(board(20, 4, prefix="new-train-"))
        self.assertLess(len(out), kit.RESUME_BYTES, len(out))
        self.assertIn("Other trains (", out)


if __name__ == "__main__":
    unittest.main()
