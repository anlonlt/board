"""EM3's clustering, kept by P4.1: each new entry filed under a theme, now at every landing (`distil.run`).

The owner, 2026-12-02: "the owner never has to ask 'why isn't this enforced'". P4.1 keeps the clustering (a script, no
model call) and moves it from every session's end to every landing; the routing to steps through the kit-route agent is
gone (its tests went with it): an unchecked entry and a repeat of an enforced one are the flow's steps 3-4
(tests/test_distil_auto.py).

- I1  a new entry on a theme that already has an open entry is filed under it and counted a repeat; an unthemed entry
      that shares a theme's words is filed under that theme
- I2  clustering twice with nothing new writes once
- I3  a new owner rule with no check is counted; one with a check is not, and the flow lists the unchecked one

Run via: python3 -m unittest tests.test_em3_distillation -v
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
_s = importlib.util.spec_from_file_location("ledger_em3", str(ROOT / "kit" / "ledger.py"))
led = importlib.util.module_from_spec(_s)
_s.loader.exec_module(led)
sys.path.insert(0, str(ROOT / "scripts"))
import kit  # noqa: E402

HOUR = 3600.0


def iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def step(now, title, task="", part="", complete=False, age_h=1):
    return {"complete": complete, "active_at": iso(now - age_h * HOUR), "branch": "", "title": title, "task": task,
            "part": part}


class Mem(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.m = os.path.join(self.t.name, "memory")
        os.makedirs(self.m)
        self.now = time.time()

    def fix(self, theme, summary, source):
        r = led.record_fix(self.m, theme, summary, source)
        self.assertTrue(r.get("ok"), r)
        return r["entry"]["id"]

    def obs(self, summary, theme=""):
        r = led.observe(self.m, summary, theme=theme)
        self.assertTrue(r.get("ok"), r)
        return r["entry"]["id"]


class I1Repeat(Mem):
    def test_I1_a_second_entry_on_an_open_theme_is_a_repeat(self):
        self.fix("lost write", "a write to the board was lost when two sessions saved", "A")
        led.cluster(self.m, now=self.now)
        second = self.fix("lost write", "a write lost again on save", "B")
        c = led.cluster(self.m, now=self.now)
        self.assertEqual(c["repeats"], [second])

    def test_stress_I1_an_unthemed_entry_matching_a_theme_is_filed_under_it_and_is_a_repeat(self):
        self.fix("stale board copy", "the post on the board is a stale copy of the local board", "A")
        led.cluster(self.m, now=self.now)
        o = self.obs("Done read a stale copy of the board post: the board copy was older than the local one")
        c = led.cluster(self.m, now=self.now)
        self.assertEqual(c["filed"][o], "stale board copy")
        self.assertIn(o, c["repeats"])
        led.mark_designed(self.m, "stale board copy", "some-step", at=iso(self.now))   # a young design: no repeat
        self.assertEqual(led.cluster(self.m, now=self.now)["repeats"], [])
        third = self.fix("stale board copy", "stale copy again", "C")
        self.assertEqual(led.cluster(self.m, now=self.now)["repeats"], [], third)


class I2Once(Mem):
    def test_I2_clustering_twice_with_nothing_new_writes_once(self):
        self.obs("the french dictionary lacks accents in imported words")
        led.cluster(self.m, now=self.now)
        rows = len(led.read_routing(self.m))
        self.assertFalse(led.cluster(self.m, now=self.now)["wrote"])
        self.assertEqual(len(led.read_routing(self.m)), rows)


class I3OwnerRule(Mem):
    def rule(self, summary, quote, theme, enforced=""):
        es = led.load_entries(self.m)
        es.append(dict(es[0] if es else {}, id="R%d" % (len(es) + 1), kind="rule", status="active", summary=summary,
                       quote=quote, theme=theme, enforced_by=enforced or "open", scope=["project"], design="",
                       design_at="", design_check="", design_breaks="", design_proved="", source="chat"))
        led.save_entries(self.m, es)
        return es[-1]["id"]

    def test_I3_an_unchecked_owner_rule_is_counted_and_the_flow_lists_it(self):
        self.obs("seed entry so the ledger exists")
        led.cluster(self.m, now=self.now)
        r = self.rule("Always push, never ask the owner whether to push", "Why are you asking me to push?", "always push")
        self.assertEqual(led.cluster(self.m, now=self.now)["owner_rules"], [r])
        sys.path.insert(0, str(ROOT / "kit"))
        from kitcore import distil
        with mock.patch.object(distil, "_led", return_value=led):
            self.assertIn(r, [x["id"] for x in distil.unchecked(self.m)])

    def test_stress_I3_a_rule_with_a_check_is_not_counted(self):
        self.obs("seed entry so the ledger exists")
        led.cluster(self.m, now=self.now)
        self.rule("Never hide an error", "Never hide an error", "never hide an error", enforced="test:tests/test_x.py")
        self.assertEqual(led.cluster(self.m, now=self.now)["owner_rules"], [])


if __name__ == "__main__":
    unittest.main()
