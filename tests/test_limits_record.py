#!/usr/bin/env python3
"""V7b: each account's limits, from its platform's own report (V7a's fixtures), saved on the kit-usage branch.

The owner, 2026-12-09: "multiple account limits, with maybe a logo of the platform ... shown at the same time in the
bar", saved to git "so the other platforms usage is known from anywhere".
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import temp_cleanup  # noqa: E402,F401
from kitcore import limits as L  # noqa: E402

FIX = os.path.join(ROOT, "tests", "fixtures", "v7a_limits")
spec = importlib.util.spec_from_file_location("kit_usage_v7b", os.path.join(ROOT, "scripts", "usage.py"))
usage = importlib.util.module_from_spec(spec)
spec.loader.exec_module(usage)


def fx(name):
    with open(os.path.join(FIX, name + ".json"), encoding="utf-8") as fh:
        return json.load(fh)


def g(d, *a):
    return subprocess.run(["git", "-C", d] + list(a), capture_output=True, text=True, timeout=60)


class Clones:
    """A bare origin and N clones, each a project with the kit linked in (.kit/kit.py -> scripts/kit.py)."""

    def __init__(self, n=2):
        self.d = tempfile.mkdtemp(prefix="v7b-")
        self.origin = os.path.join(self.d, "origin.git")
        g(self.d, "init", "-q", "--bare", "-b", "main", self.origin)
        seed = os.path.join(self.d, "seed")
        g(self.d, "init", "-q", "-b", "main", seed)
        with open(os.path.join(seed, ".gitignore"), "w") as fh:
            fh.write(".kit/run/\n")
        for k, v in (("user.email", "t@localhost"), ("user.name", "t")):
            g(seed, "config", k, v)
        g(seed, "add", "-A")
        g(seed, "commit", "-q", "-m", "seed")
        g(seed, "push", "-q", self.origin, "main")
        self.clones = []
        for i in range(n):
            c = os.path.join(self.d, "c%d" % i)
            g(self.d, "clone", "-q", self.origin, c)
            os.makedirs(os.path.join(c, ".kit"))
            os.symlink(os.path.join(ROOT, "scripts", "kit.py"), os.path.join(c, ".kit", "kit.py"))
            os.symlink(os.path.join(ROOT, "scripts", "usage.py"), os.path.join(c, ".kit", "usage.py"))
            with open(os.path.join(c, ".git", "info", "exclude"), "a") as fh:
                fh.write(".kit/kit.py\n.kit/usage.py\n")
            self.clones.append(c)

    def kit(self, c, *a, stdin=None):
        return subprocess.run([sys.executable, "-I", os.path.join(c, ".kit", "kit.py")] + list(a), cwd=c, input=stdin,
                              capture_output=True, text=True, timeout=120, env=dict(os.environ, KIT_USAGE_PUSH="1", KIT_USAGE_SELF="0"))   # no row of the session running the test

    def close(self):
        shutil.rmtree(self.d, ignore_errors=True)


class I1EachPlatformsShape(unittest.TestCase):
    def test_I1_each_v7a_fixture_becomes_one_form(self):
        got = {n: L.windows(fx(n)) for n in ("claude_cli_statusline", "claude_cli_stream_json",
                                              "claude_web_list_events", "agy_usage")}
        self.assertEqual([(w["name"], w["used"]) for w in got["claude_cli_statusline"][0]],
                         [("five_hour", 0.42), ("seven_day", 0.46)])
        self.assertEqual([(w["name"], w["used"]) for w in got["claude_cli_stream_json"][0]],
                         [("five_hour", 0.4), ("seven_day", 0.45)])
        self.assertEqual([w["used"] for w in got["claude_web_list_events"][0]], [0.06, 0.21])
        agy = {w["name"]: w for w in got["agy_usage"][0]}
        self.assertEqual(agy["Gemini Models weekly"]["used"], 1.0)              # 0% remaining: spent
        self.assertEqual(agy["Gemini Models weekly"]["resets_at"], "2026-12-12T23:06:12Z")
        self.assertNotIn("Gemini Models 5h", agy)                              # disabled: not a window that limits
        self.assertEqual(agy["Claude and GPT models 5h"]["used"], 0.0)
        for n, (w, src) in got.items():
            self.assertTrue(src, n)
            for x in w:
                self.assertTrue(0.0 <= x["used"] <= 1.0, (n, x))
        self.assertTrue(got["claude_cli_stream_json"][0][0]["resets_at"].endswith("Z"))   # epoch -> ISO UTC

    def test_stress_I1_an_unknown_shape_is_not_available_and_never_overwrites_a_reading(self):
        d = tempfile.mkdtemp(prefix="v7b-")
        try:
            self.assertTrue(L.record(d, "claude", fx("claude_cli_statusline"), now="2026-12-10T10:00:00Z")["available"])
            for junk in ({}, {"rate_limits": None}, [], {"events": []}, {"type": "result", "usage": {"input_tokens": 3}}):
                r = L.record(d, "claude", junk, now="2026-12-10T11:00:00Z")
                self.assertFalse(r["available"], junk)
                self.assertEqual(L.line(r), "claude: not available")
            kept = L.readings(d)["claude-claude"]
            self.assertEqual(kept["seen_at"], "2026-12-10T10:00:00Z")
            self.assertEqual([w["used"] for w in kept["windows"]], [0.42, 0.46])
            many = {"events": [fx("claude_web_list_events")["events"][0], fx("claude_cli_stream_json")]}
            self.assertEqual([w["used"] for w in L.windows(many)[0]], [0.4, 0.45])   # the newest (last) event wins
        finally:
            shutil.rmtree(d, ignore_errors=True)

    def test_stress_I1_a_label_that_is_not_a_label_is_refused(self):
        for bad in ("me@example.com", "Claude Main", "../x", ""):
            if bad == "":
                self.assertEqual(L.account_label("claude", bad), "claude")      # no label: the platform's name
                continue
            with self.assertRaises(ValueError, msg=bad):
                L.account_label("claude", bad)
        self.assertEqual(L.account_label("claude", None, {"kit": {"limits": {"accounts": {"claude": "claude-2"}}}}),
                         "claude-2")


class I2SavedToGit(unittest.TestCase):
    def setUp(self):
        self.c = Clones(2)

    def tearDown(self):
        self.c.close()

    def test_I2_record_push_leaves_the_tree_clean_and_the_file_on_kit_usage(self):
        a = self.c.clones[0]
        before = g(a, "status", "--porcelain").stdout
        r = self.c.kit(a, "limits", "record", "--platform", "claude", "--account", "claude-main",
                       "--file", os.path.join(FIX, "claude_cli_stream_json.json"), "--push")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertEqual(g(a, "status", "--porcelain").stdout, before)
        self.assertEqual(g(a, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip(), "main")
        names = g(self.c.origin, "ls-tree", "-r", "--name-only", "kit-usage").stdout.split()
        self.assertEqual(names, ["limits/claude-claude-main.json"])
        saved = json.loads(g(self.c.origin, "show", "kit-usage:limits/claude-claude-main.json").stdout)
        self.assertEqual((saved["platform"], saved["account"], [w["used"] for w in saved["windows"]]),
                         ("claude", "claude-main", [0.4, 0.45]))

    def test_I2_statusline_reads_the_status_line_input_with_no_model_call(self):
        a = self.c.clones[0]
        r = self.c.kit(a, "limits", "statusline", stdin=json.dumps(fx("claude_cli_statusline")))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("42%", r.stdout)
        self.assertEqual(L.readings(a)["claude-claude"]["source"], "statusline")
        r = self.c.kit(a, "limits", "statusline", stdin="{}")                  # before the first reply: no window
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(L.readings(a)["claude-claude"]["windows"][0]["used"], 0.42)

    def test_stress_I2_a_later_usage_push_keeps_the_limits_on_the_branch(self):
        a = self.c.clones[0]
        self.c.kit(a, "limits", "record", "--platform", "agy", "--file", os.path.join(FIX, "agy_usage.json"), "--push")
        for f in usage.local_limits(a):
            os.unlink(f)                                    # another session, this machine's file gone
        row = {"session_id": "s1", "source": "transcript", "started": "2026-12-10T10:00:00Z",
               "recorded_at": "2026-12-10T10:05:00Z"}
        self.assertIn("pushed", usage.push(a, rows=[row]))
        names = g(self.c.origin, "ls-tree", "-r", "--name-only", "kit-usage").stdout.split()
        self.assertIn("limits/agy-agy.json", names)
        self.assertIn("usage/2026-12-10.jsonl", names)


class I3EveryAccountFromAnywhere(unittest.TestCase):
    def setUp(self):
        self.c = Clones(2)

    def tearDown(self):
        self.c.close()

    def test_I3_two_accounts_from_two_clones_both_appear_after_a_fetch(self):
        a, b = self.c.clones
        r1 = self.c.kit(a, "limits", "record", "--platform", "claude", "--account", "claude-main",
                        "--file", os.path.join(FIX, "claude_cli_stream_json.json"), "--push")
        r2 = self.c.kit(b, "limits", "record", "--platform", "agy",
                        "--file", os.path.join(FIX, "agy_usage.json"), "--push")
        self.assertEqual((r1.returncode, r2.returncode), (0, 0), r1.stdout + r2.stdout)
        for c in (a, b):
            r = self.c.kit(c, "limits", "show", "--fetch", "--json")
            self.assertEqual(sorted(json.loads(r.stdout)), ["agy-agy", "claude-claude-main"], (c, r.stdout, r.stderr))

    def test_stress_I3_an_older_reading_of_one_account_never_replaces_a_newer_one(self):
        a, b = self.c.clones
        L.record(a, "claude", fx("claude_cli_statusline"), account="claude-main", now="2026-12-10T12:00:00Z")
        self.assertIn("pushed", usage.push(a, rows=[]))
        L.record(b, "claude", fx("claude_web_list_events"), account="claude-main", now="2026-12-10T09:00:00Z")
        usage.push(b, rows=[])                              # the older machine pushes last
        saved = json.loads(g(self.c.origin, "show", "kit-usage:limits/claude-claude-main.json").stdout)
        self.assertEqual(saved["seen_at"], "2026-12-10T12:00:00Z")
        L.record(b, "claude", fx("claude_web_list_events"), account="claude-main", now="2026-12-10T13:00:00Z")
        usage.push(b, rows=[])
        saved = json.loads(g(self.c.origin, "show", "kit-usage:limits/claude-claude-main.json").stdout)
        self.assertEqual((saved["seen_at"], saved["windows"][0]["used"]), ("2026-12-10T13:00:00Z", 0.06))


class I5Goal(unittest.TestCase):
    def test_I5_goal_no_limit_in_the_kit_is_a_guess(self):
        """O1 on this repo: every named limit of the kit names its measure (scripts/limits_audit.py --check)."""
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "limits_audit.py"), "--check"],
                           cwd=ROOT, capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stdout[-3000:])

    def test_stress_I5_a_new_unsourced_limit_in_kit_is_refused(self):
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import limits_audit as la
        found = la.scan_source("kit/kitcore/x.py", "PARTS_A_DAY = 1\nOK_MAX = 3  # signal: the owner's answer decides\n")[0]
        self.assertEqual([(x["name"], x["ok"]) for x in found], [("PARTS_A_DAY", False), ("OK_MAX", True)])
        self.assertIn("kit/kitcore/limits.py", la.shipped_files(ROOT))       # a new kit module is read too


if __name__ == "__main__":
    unittest.main()
