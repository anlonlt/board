"""QU1: the queue orders and runs steps by MAP6's domain modules, the commands they change and the shared ground.

On fixture modules and a fixture board (no real board is written):
- two steps on one anchor of a module wait one behind the other, the wait naming the module and the anchor (I1);
- two steps on different functions of one file and one module run side by side (I2);
- a step on a whole file of a module waits behind a step on one of its functions (I3);
- two steps on one command never run at once, a function of the command's entry counting as the command (I4);
- a step on the shared ground a module marks (hooks, landing) runs alone (I5);
- a command named only as an instruction counts as changed (I6, outside: the text cannot tell);
- a module that does not read, or no module, leaves the queue working from files (I7);
- this repo's real modules and its board rank without error, waits naming the map (I8, goal).

Run via: python3 -m unittest discover -s tests -p test_qu1_queue_map.py
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def load_kit():
    spec = importlib.util.spec_from_file_location("kit_qu1_queue_map", str(ROOT / "scripts" / "kit.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def step(part, title, task="", created="2026-12-04T10:00:00Z", status="planned", files=(), kind="feature", **kw):
    d = {"part": part, "title": title, "task": task, "train": "t", "status": status, "created_at": created,
         "column": "info", "kind": kind}
    if files:
        d["subtasks"] = [{"n": 1, "title": title, "files": list(files)}]
    d.update(kw)
    return d


MODULES = {
    "store": {
        "about": "the store",
        "files": ["scripts/store.py", "tests/test_store.py"],
        "entries": [
            {"ask": "saving a post", "read": ["scripts/store.py::save_post", "test:tests/test_store.py"]},
            {"ask": "loading a post", "read": ["scripts/store.py::Store.load_post"]},
            {"ask": "the store's verbs", "read": ["scripts/store.py::run", "scripts/store.py::get"]},
        ],
        "pipes": [], "traps": [],
    },
    "queue": {
        "about": "the queue",
        "files": ["scripts/kit.py"],
        "entries": [{"ask": "the queue's order", "read": ["scripts/kit.py::queue_text", "cmd:kit.py queue"]}],
        "pipes": [], "traps": [],
    },
    "hooks": {
        "about": "the hooks",
        "files": ["kit/hooks/*.py"],
        "entries": [{"ask": "the stop hook", "read": ["kit/hooks/kit_stop.py::main_stop"]}],
        "pipes": [], "traps": [],
        "shared": {"name": "hooks", "files": ["kit/hooks/*.py", ".kit/hooks/*.py"], "why": "every session runs them"},
    },
    "landing": {
        "about": "landing",
        "files": ["kit/landing.py"],
        "entries": [{"ask": "landing a branch", "read": ["kit/landing.py::land_all"]}],
        "pipes": [], "traps": [],
        "shared": {"name": "landing", "files": ["kit/landing.py", ".kit/landing.py"], "why": "one landing at a time"},
    },
}


class QueueMap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kit = load_kit()

    def rows(self, posts, modules=MODULES):
        return {r["part"]: r for r in self.kit.queue_rank(posts, areas={}, modules=modules)}

    # I1 ---------------------------------------------------------------------------------------------------------------
    def test_I1_two_steps_on_one_anchor_wait_and_the_wait_names_module_and_anchor(self):
        posts = {
            "a": step("A1", "Saving", "Change `save_post` so it keeps the order.", status="in progress"),
            "b": step("B1", "Saving too", "save_post also writes a log.", created="2026-12-04T11:00:00Z"),
        }
        r = self.rows(posts)
        self.assertFalse(r["B1"]["can_start"])
        self.assertIn("A1 runs (shares module store: store.py::save_post)", "; ".join(r["B1"]["waits"]))

    def test_stress_I1_a_method_anchor_named_by_its_dotted_name_still_waits(self):
        posts = {
            "a": step("A1", "Loading", "Store.load_post() reads the cache first.", status="in progress"),
            "b": step("B1", "Loading too", "Make `load_post` stream.", created="2026-12-04T11:00:00Z"),
            "c": step("C1", "Elsewhere", "A page tweak.", created="2026-12-04T12:00:00Z", files=["page.html"]),
        }
        r = self.rows(posts)
        self.assertIn("module store: store.py::load_post", "; ".join(r["B1"]["waits"]))
        self.assertTrue(r["C1"]["can_start"])

    # I2 ---------------------------------------------------------------------------------------------------------------
    def test_I2_two_steps_on_different_functions_of_one_file_run_side_by_side(self):
        posts = {
            "a": step("A1", "Saving", "save_post keeps the order.", status="in progress", files=["scripts/store.py"]),
            "b": step("B1", "Loading", "load_post streams.", created="2026-12-04T11:00:00Z", files=["scripts/store.py"]),
        }
        r = self.rows(posts)
        self.assertTrue(r["B1"]["can_start"], r["B1"]["waits"])

    def test_stress_I2_a_short_english_word_is_not_an_anchor(self):
        # `store.py::run` and `::get` are short words: "run" and "get" in a text that names no store file are not them
        posts = {
            "a": step("A1", "Runner", "Run the tests and get the numbers.", status="in progress", files=["tools/x.py"]),
            "b": step("B1", "Other", "We run it again to get more.", created="2026-12-04T11:00:00Z", files=["tools/y.py"]),
        }
        r = self.rows(posts)
        self.assertTrue(r["B1"]["can_start"], r["B1"]["waits"])
        # once the step names the file, the short name is the anchor
        posts["a"] = step("A1", "Runner", "store.py: run gets a flag.", status="in progress")
        posts["b"] = step("B1", "Other", "store.py: run prints less.", created="2026-12-04T11:00:00Z")
        self.assertIn("module store: store.py::run", "; ".join(self.rows(posts)["B1"]["waits"]))

    # I3 ---------------------------------------------------------------------------------------------------------------
    def test_I3_a_whole_file_waits_behind_a_function_of_it(self):
        posts = {
            "a": step("A1", "Saving", "save_post keeps the order.", status="in progress"),
            "b": step("B1", "Rewrite", "Rewrite the store.", created="2026-12-04T11:00:00Z", files=["scripts/store.py"]),
        }
        r = self.rows(posts)
        self.assertFalse(r["B1"]["can_start"])
        self.assertIn("store.py (store.py::save_post)", "; ".join(r["B1"]["waits"]))

    def test_stress_I3_whole_file_named_in_text_with_another_path_prefix(self):
        posts = {
            "a": step("A1", "Rewrite", "Rewrite .kit/store.py from scratch.", status="in progress"),
            "b": step("B1", "Saving", "save_post keeps the order.", created="2026-12-04T11:00:00Z"),
        }
        self.assertFalse(self.rows(posts)["B1"]["can_start"])

    # I4 ---------------------------------------------------------------------------------------------------------------
    def test_I4_two_steps_on_one_command_never_run_at_once(self):
        posts = {
            "a": step("A1", "Queue words", "`kit.py queue` shows the module of each wait.", status="in progress"),
            "b": step("B1", "Queue colour", "Make kit.py queue print the places in bold.", created="2026-12-04T11:00:00Z"),
        }
        r = self.rows(posts)
        self.assertFalse(r["B1"]["can_start"])
        self.assertIn("command kit.py queue", "; ".join(r["B1"]["waits"]))
        # a function of the entry that holds the command changes the command
        posts["b"] = step("B1", "Queue text", "queue_text prints a header.", created="2026-12-04T11:00:00Z")
        self.assertIn("command kit.py queue", "; ".join(self.rows(posts)["B1"]["waits"]))

    def test_stress_I4_words_after_a_script_name_are_not_commands(self):
        posts = {
            "a": step("A1", "One", "kit.py and board_cli.py read the same config.", status="in progress"),
            "b": step("B1", "Two", "Both kit.py and install.py change.", created="2026-12-04T11:00:00Z"),
        }
        r = self.rows(posts, modules={})
        self.assertNotIn("command", "; ".join(r["B1"]["waits"]))

    # I5 ---------------------------------------------------------------------------------------------------------------
    def test_I5_a_hook_step_runs_alone(self):
        posts = {
            "h": step("H1", "Stop hook", "The Stop hook says why.", status="in progress", files=["kit/hooks/kit_stop.py"]),
            "x": step("X1", "Page", "A page tweak.", created="2026-12-04T11:00:00Z", files=["page.html"]),
            "y": step("Y1", "Docs", "A guide.", created="2026-12-04T12:00:00Z", files=["guide.txt"]),
        }
        r = self.rows(posts)
        for p in ("X1", "Y1"):
            self.assertFalse(r[p]["can_start"])
            self.assertIn("H1 runs (shares the hooks ground", "; ".join(r[p]["waits"]))
        # planned first, nothing running: it starts, and nothing starts beside it
        posts["h"]["status"] = "planned"
        posts["h"]["created_at"] = "2026-12-04T09:00:00Z"
        r = self.rows(posts)
        self.assertTrue(r["H1"]["can_start"])
        self.assertFalse(r["X1"]["can_start"] or r["Y1"]["can_start"])
        # landing is shared ground too
        posts = {"l": step("L1", "Land", "land_all retries.", status="in progress"),
                 "x": step("X1", "Page", "A page tweak.", created="2026-12-04T11:00:00Z", files=["page.html"])}
        self.assertIn("the landing ground", "; ".join(self.rows(posts)["X1"]["waits"]))

    def test_stress_I5_the_word_hooks_alone_is_not_the_hooks_ground(self):
        posts = {
            "a": step("A1", "Queue", "The shared ground (hooks, landing, board data) serialises.", status="in progress",
                      files=["scripts/queue.py"]),
            "b": step("B1", "Page", "A page tweak.", created="2026-12-04T11:00:00Z", files=["page.html"]),
        }
        self.assertTrue(self.rows(posts)["B1"]["can_start"])
        # the .kit copy of a hook is the same ground
        posts["a"] = step("A1", "Hook", "Fix it.", status="in progress", files=[".kit/hooks/kit_board_guard.py"])
        self.assertFalse(self.rows(posts)["B1"]["can_start"])

    # I6 [outside] -----------------------------------------------------------------------------------------------------
    def test_I6_a_command_named_as_an_instruction_counts_as_changed(self):
        posts = {
            "a": step("A1", "One", "Then run kit.py done.", status="in progress", files=["a.txt"]),
            "b": step("B1", "Two", "kit.py done refuses less.", created="2026-12-04T11:00:00Z", files=["b.txt"]),
        }
        self.assertIn("command kit.py done", "; ".join(self.rows(posts, modules={})["B1"]["waits"]))

    def test_stress_I6_a_command_in_backticks_or_before_punctuation_still_counts(self):
        posts = {
            "a": step("A1", "One", "(see `kit.py done`), then stop.", status="in progress", files=["a.txt"]),
            "b": step("B1", "Two", "What kit.py done's output says; kit.py done.", created="2026-12-04T11:00:00Z",
                      files=["b.txt"]),
        }
        self.assertIn("command kit.py done", "; ".join(self.rows(posts, modules={})["B1"]["waits"]))

    # I7 ---------------------------------------------------------------------------------------------------------------
    def test_I7_no_module_or_a_broken_one_leaves_the_queue_on_files(self):
        with tempfile.TemporaryDirectory() as d:
            md = os.path.join(d, ".board", "map", "modules")
            os.makedirs(md)
            with open(os.path.join(md, "bad.json"), "w") as fh:
                fh.write("{not json")
            with open(os.path.join(md, "good.json"), "w") as fh:
                fh.write('{"about": "x", "entries": [{"ask": "a", "read": ["x.py::do_it"]}]}')
            mods = self.kit.queue_modules(d)
            self.assertEqual(sorted(mods), ["good"])
            self.assertEqual(self.kit.queue_modules(os.path.join(d, "nowhere")), {})
        posts = {
            "a": step("A1", "One", "A.", status="in progress", files=["store.py"]),
            "b": step("B1", "Two", "B.", created="2026-12-04T11:00:00Z", files=["store.py"]),
        }
        self.assertIn("A1 runs (shares store.py)", "; ".join(self.rows(posts, modules={})["B1"]["waits"]))

    def test_stress_I7_modules_of_the_wrong_shape_do_not_crash(self):
        odd = {"m": {"entries": [{"ask": "a", "read": "scripts/store.py::save_post"}, "not a dict",
                                 {"ask": "b", "read": [None, 3, "", "probe:look at it", "route:/_api/x", "cmd:"]}],
                     "pipes": ["x", {"from": "a.py::save_post"}], "traps": [{"guard": "test:t.py::T.test_x"}],
                     "files": [None, "*.py"], "shared": [{"files": ["*.js"]}, "x", {"name": "ui", "files": "page.html"}]}}
        posts = {
            "a": step("A1", "One", "save_post and /_api/x.", status="in progress", files=["page.html"]),
            "b": step("B1", "Two", "save_post too.", created="2026-12-04T11:00:00Z"),
        }
        r = self.rows(posts, modules=odd)
        self.assertIn("the ui ground", "; ".join(r["B1"]["waits"]))

    # I8 [goal] --------------------------------------------------------------------------------------------------------
    def real_posts(self):
        """The live board as it travels in git (the board-mirror branch), read only."""
        ref = None
        for r in ("origin/board-mirror", "board-mirror"):
            if subprocess.run(["git", "rev-parse", "--verify", "-q", r], cwd=str(ROOT), capture_output=True).returncode == 0:
                ref = r
                break
        if ref is None:
            self.skipTest("no board-mirror branch here")
        names = subprocess.run(["git", "ls-tree", "--name-only", ref, "board/posts/"], cwd=str(ROOT),
                               capture_output=True, text=True).stdout.split()
        posts = {}
        for n in names:
            try:
                posts[os.path.basename(n)[:-5]] = json.loads(subprocess.run(
                    ["git", "show", "%s:%s" % (ref, n)], cwd=str(ROOT), capture_output=True, text=True).stdout)
            except ValueError:
                continue
        return posts

    def test_I8_real_modules_and_board_rank_with_waits_naming_the_map(self):
        mods = self.kit.queue_modules(str(ROOT))
        self.assertGreaterEqual(len(mods), 10)
        f = self.kit.step_facts("x", step("X1", "x", "x", files=["kit/hooks/kit_stop.py", "kit/landing.py"]), {}, mods)
        self.assertEqual(sorted(f["shared"]), ["hooks", "landing"])
        posts = self.real_posts()
        rows = self.kit.queue_rank(posts, areas={}, modules=mods)
        self.assertGreaterEqual(len(rows), 5)
        waits = "; ".join("; ".join(r["waits"]) for r in rows)
        self.assertRegex(waits, r"module [\w-]+: |command [\w.]+ \w|the [\w ]+ ground")

    def test_stress_I8_a_hook_step_added_to_the_real_board_holds_every_other_start(self):
        mods = self.kit.queue_modules(str(ROOT))
        posts = self.real_posts()
        before = [r for r in self.kit.queue_rank(posts, areas={}, modules=mods) if r["can_start"]]
        posts["zz-hook"] = step("ZZ9", "A hook change", "The Stop hook says why.", status="in progress",
                                files=["kit/hooks/kit_stop.py"])
        after = {r["id"]: r for r in self.kit.queue_rank(posts, areas={}, modules=mods)}
        for r in before:
            self.assertFalse(after[r["id"]]["can_start"], r["id"])
            self.assertIn("ZZ9 runs (shares the hooks ground", "; ".join(after[r["id"]]["waits"]))


if __name__ == "__main__":
    unittest.main()
