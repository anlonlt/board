"""P3.4c: a platform is only a name for a set of capability values. Every PLATFORM_RULES row is computed from a
profile's capabilities (labels apart), so a new platform is one profile row and every rule follows with no code change."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "kit"))
from kitcore import platform as P  # noqa: E402

NEW_AXES = ("spawn", "delegate", "child_list", "task_store", "message", "owner_terminal")


class EveryRuleFromCapabilities(unittest.TestCase):
    def test_new_axes_are_declared_and_every_profile_uses_a_declared_value(self):
        for ax in NEW_AXES:
            self.assertIn(ax, P.CAPABILITIES)
        for pl, prof in P.PLATFORM_PROFILES.items():
            for ax, vals in P.CAPABILITIES.items():
                with self.subTest(platform=pl, axis=ax):
                    self.assertIn(ax, prof)
                    self.assertIn(prof[ax], vals)

    def test_every_row_but_the_labels_is_derived_from_the_profile(self):
        self.assertEqual(set(P.LABEL_ROWS), {"welcome_runtime"})   # P3.4d: hook_runtime is derived
        for name in P.PLATFORM_RULES:
            if name in P.LABEL_ROWS:
                continue
            with self.subTest(row=name):
                self.assertIn(name, P.ROW_FROM_CAPS)
                self.assertEqual(P.PLATFORM_RULES[name], P._cap_row(P.ROW_FROM_CAPS[name]))

    def test_a_new_platform_is_one_profile_row(self):
        codex_like = {"host": "local", "board_io": "local_http", "repo_access": "all_local", "hooks": True,
                      "leader": "local", "cards_builder": "server", "notify_from": "server", "shallow_clone": False,
                      "spawn": "local_process", "delegate": "none", "child_list": "none", "task_store": "kit_cli",
                      "message": "none", "owner_terminal": True, "hook_format": "claude_settings"}
        rows = {name: fn(codex_like) for name, fn in P.ROW_FROM_CAPS.items()}
        self.assertEqual(set(rows), set(P.PLATFORM_RULES) - set(P.LABEL_ROWS))
        self.assertEqual(rows["launcher"], "claude_bg")
        self.assertEqual(rows["memory_routing"], "command")
        self.assertEqual(rows["task_list"], "step_cli")
        self.assertEqual(rows["reply_format"], "none")

    def test_two_platforms_with_the_same_values_get_the_same_rules(self):
        for a in P.PLATFORMS:
            for b in P.PLATFORMS:
                if a < b and P.PLATFORM_PROFILES[a] == P.PLATFORM_PROFILES[b]:
                    for name in set(P.PLATFORM_RULES) - set(P.LABEL_ROWS):
                        self.assertEqual(P.PLATFORM_RULES[name][a], P.PLATFORM_RULES[name][b], (name, a, b))


if __name__ == "__main__":
    unittest.main()


class LabelRowsDecideNothing(unittest.TestCase):
    def test_label_rows_are_read_only_where_they_name_something(self):
        here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "kit")
        reads = []
        for d, _, fs in os.walk(here):
            for f in fs:
                if f.endswith(".py") and f != "platform.py":
                    text = open(os.path.join(d, f), encoding="utf-8").read()
                    for row in P.LABEL_ROWS:
                        if ('"%s"' % row) in text:
                            reads.append((os.path.relpath(os.path.join(d, f), here), row))
        # guide.situation: the welcome comment's id (`welcome-<label>-N`); nothing else reads a label row
        self.assertEqual(sorted(reads), [("kitcore/guide.py", "welcome_runtime")])
