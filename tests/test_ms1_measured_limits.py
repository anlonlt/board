#!/usr/bin/env python3
"""MS1: every number in the kit names its measurement; a guessed one is refused.

The owner, 2026-12-04 (asked chat 2026-12-04): "Is the principle applied generally to everything? It's been something
I've been asking to be done quite often." Each case of the step's intent has a test named for it and a stress variant.
scripts/limits_audit.py reads the limits; scripts/archive/measure_limits.py recomputes the measurements they cite.
O1 (2026-12-10) restored it after P4.2 deleted it with no reason; its recompute of the measurements on the live usage
rows stays out: that is archived measure_limits.py, a one-off whose rows have changed shape since.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "scripts", "archive"))   # measure_limits.py, one-off (P4.2)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import limits_audit as la  # noqa: E402

GOOD = "measured: 2026-12-04, trains on the board hold p50 4, p90 20 steps (23 trains)"


def scan(src):
    return la.scan_source("x.py", textwrap.dedent(src))


def by_name(found):
    return {x["name"]: x for x in found}


class Root:
    """A throwaway project: files and a config, scanned as audit() scans the kit."""

    def __init__(self, files, config=None, baseline=None, inline_baseline=None):
        self.d = tempfile.mkdtemp(prefix="ms1-")
        for f, body in files.items():
            p = os.path.join(self.d, f)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w") as fh:
                fh.write(textwrap.dedent(body))
        os.makedirs(os.path.join(self.d, "tests"), exist_ok=True)
        with open(os.path.join(self.d, la.BASELINE), "w") as fh:
            json.dump(baseline or {}, fh)
        with open(os.path.join(self.d, la.INLINE_BASELINE), "w") as fh:
            json.dump(inline_baseline or {}, fh)
        self.files = list(files)
        self.config = config if config is not None else {}

    def audit(self):
        return la.audit(self.d, files=self.files, config=self.config)

    def close(self):
        shutil.rmtree(self.d, ignore_errors=True)


class I1NamedLimit(unittest.TestCase):
    def test_I1_a_named_limit_with_no_source_is_refused_naming_file_line_and_name(self):
        r = Root({"scripts/kit.py": "import os\n\nTRAIN_MAX_STEPS = 12\n"})
        try:
            rep = r.audit()
        finally:
            r.close()
        self.assertEqual([(x["file"], x["line"], x["name"], x["value"]) for x in rep["refused"]],
                         [("scripts/kit.py", 3, "TRAIN_MAX_STEPS", 12)])
        self.assertIsNone(rep["refused"][0]["tag"])

    def test_I1_a_source_beside_it_or_right_above_it_passes(self):
        f = by_name(scan("""
            TRAIN_MAX_STEPS = 12     # %s
            # %s
            # it goes on over a second line
            TRAIN_MAX_DAYS = 4
            STALE = 24   # a step quiet this long; signal: its session's own end marks it gone, this only backs it up
        """ % (GOOD, GOOD.replace("steps", "days")))[0])
        self.assertTrue(f["TRAIN_MAX_STEPS"]["ok"], f["TRAIN_MAX_STEPS"])
        self.assertTrue(f["TRAIN_MAX_DAYS"]["ok"], f["TRAIN_MAX_DAYS"])
        self.assertIn("second line", f["TRAIN_MAX_DAYS"]["source"])
        self.assertEqual(f["STALE"]["tag"], "signal")

    def test_stress_I1_shapes_of_a_limit_and_sources_that_are_not_beside_it(self):
        f = by_name(scan('''
            class Store:
                MAX_LOG = 10000
            BLOB = 20 * 1024 * 1024
            NEG: int = -5
            # %s

            AFTER_BLANK = 3
            IN_STRING = 7; NOTE = "# %s"
            # %s
            SOURCED = 1
            APPENDED = 2
            ENABLED = True
            NAME = "x"
        ''' % (GOOD, GOOD, GOOD))[0])
        self.assertEqual(f["MAX_LOG"]["value"], 10000)                  # a class's limit is a limit
        self.assertEqual(f["BLOB"]["value"], 20971520)                  # arithmetic of literals
        self.assertEqual(f["NEG"]["value"], -5)                         # annotated, signed
        self.assertFalse(f["AFTER_BLANK"]["ok"])                        # a blank line between: not beside it
        self.assertFalse(f["IN_STRING"]["ok"])                          # a '#' inside a string is no comment
        self.assertTrue(f["SOURCED"]["ok"])
        self.assertFalse(f["APPENDED"]["ok"])                           # a new limit under a sourced one inherits nothing
        self.assertNotIn("ENABLED", f)                                  # a switch is not a number
        self.assertNotIn("NAME", f)


class I2Config(unittest.TestCase):
    CODE = {"kit/hooks/h.py": '''
        def limit(c):
            # %s
            return c.get("message_chars", 200)
    ''' % GOOD}

    def run_cfg(self, cfg):
        r = Root(self.CODE, config=cfg)
        try:
            return [x for x in r.audit()["limits"] if x["kind"] == "config"]
        finally:
            r.close()

    def test_I2_a_config_number_equal_to_the_sourced_default_passes_a_changed_one_is_refused(self):
        same = self.run_cfg({"kit": {"limits": {"message_chars": 200}}})
        self.assertEqual([(x["name"], x["ok"]) for x in same], [("kit.limits.message_chars", True)])
        changed = self.run_cfg({"kit": {"limits": {"message_chars": 350}}})
        self.assertFalse(changed[0]["ok"])
        self.assertTrue(changed[0]["why"])
        said = self.run_cfg({"kit": {"limits": {"message_chars": 350}, "measured": {
            "kit.limits.message_chars": "measured: 2026-12-04, this project's owner writes p90 340 characters (60 board comments)"}}})
        self.assertEqual([(x["name"], x["ok"]) for x in said], [("kit.limits.message_chars", True)])

    def test_stress_I2_an_unknown_key_and_a_guessed_measured_entry_are_refused(self):
        unknown = self.run_cfg({"kit": {"clerk": {"poll_minutes": 7}}})
        self.assertFalse(unknown[0]["ok"])
        self.assertIsNone(unknown[0]["tag"])
        guessed = self.run_cfg({"kit": {"limits": {"message_chars": 350},
                                        "measured": {"kit.limits.message_chars": "measured: a guess, 350 felt right"}}})
        self.assertFalse(guessed[0]["ok"])
        as_float = self.run_cfg({"kit": {"limits": {"message_chars": 200.0}}})
        self.assertTrue(as_float[0]["ok"])
        bools = self.run_cfg({"kit": {"funnel": True, "limits": {"chat_verbose": False}}})
        self.assertEqual(bools, [])                                     # a switch is not a limit


class I3Fallbacks(unittest.TestCase):
    def test_I3_a_config_fallback_or_a_parameter_default_counts_like_a_constant(self):
        found = by_name(scan('''
            def wait(c):
                return c.get("wait_minutes", 5)
            def check(k):
                return int(k.get("check_timeout_s") or 900)
            def check_done(p, body_max=1500):
                return p
            def sourced(c):
                # %s
                return c.get("context_limit_k", 380)
        ''' % GOOD)[0])
        self.assertFalse(found["wait_minutes"]["ok"])
        self.assertEqual(found["wait_minutes"]["kind"], "fallback")
        self.assertFalse(found["check_timeout_s"]["ok"])
        self.assertEqual(found["check_timeout_s"]["value"], 900)
        self.assertFalse(found["check_done(body_max=)"]["ok"])
        self.assertEqual(found["check_done(body_max=)"]["kind"], "param")
        self.assertTrue(found["context_limit_k"]["ok"])

    def test_stress_I3_what_is_not_a_limit_stays_out_and_a_split_line_is_still_read(self):
        found = by_name(scan('''
            def f(d, k, priority=2, *, timeout=30):
                a = d.get("priority", 3)
                b = d.get("posts", 0)
                c = d.get("version") or 1
                lim = int(
                    k.get("land_suites_timeout_s")
                    or 3600)
                return a, b, c, lim
        ''')[0])
        self.assertNotIn("priority", found)                             # a priority is a rank, not a limit
        self.assertNotIn("posts", found)                                # a count's 0 is no limit
        self.assertNotIn("version", found)
        self.assertEqual(found["land_suites_timeout_s"]["value"], 3600)
        self.assertEqual(found["f(timeout=)"]["value"], 30)             # keyword-only defaults too


class I4Guesses(unittest.TestCase):
    def test_I4_a_guess_dressed_as_a_source_is_refused(self):
        for text in ("guess", "TBD", "picked by LR1, 20 KB", "arbitrary but 15 minutes on the board",
                     "15 minutes, seems fine for the board"):
            ok, why = la.judge("measured", text)
            self.assertFalse(ok, text)
        self.assertTrue(la.judge("measured", GOOD[len("measured: "):])[0])

    def test_stress_I4_a_source_with_no_data_or_no_number_or_too_short_is_refused(self):
        self.assertFalse(la.judge("measured", "the board showed it was about right in practice")[0])   # no number
        self.assertFalse(la.judge("measured", "15 of 20 were faster than 3 minutes")[0])               # no data named
        self.assertFalse(la.judge("measured", "board 15")[0])                                            # too short
        self.assertFalse(la.judge("signal", "TBD later on, for now")[0])
        self.assertFalse(la.judge(None, GOOD)[0])
        f = by_name(scan("X = 5  # measured: roughly 5 sessions on the board, probably fine\n")[0])
        self.assertFalse(f["X"]["ok"])


class I5ResumeBar(unittest.TestCase):
    def test_stress_I5_a_test_that_restates_a_limit_s_number_is_refused(self):
        limits = [{"kind": "const", "name": "RESUME_MAX_BYTES", "value": 22008, "ok": True},
                  {"kind": "const", "name": "MAX_LOG", "value": 10000, "ok": True}]
        d = tempfile.mkdtemp(prefix="ms1-")
        try:
            os.makedirs(os.path.join(d, "tests"))
            with open(os.path.join(d, "tests", "test_x.py"), "w") as fh:
                fh.write(textwrap.dedent('''
                class T:
                    def test(self):
                        self.assertLess(len(out), 22008)
                        self.assertGreater(old, 10000)
                        self.assertLess(len(out), kit.RESUME_MAX_BYTES)
            '''))
            got = la.restated(d, limits)
        finally:
            shutil.rmtree(d, ignore_errors=True)
        self.assertEqual([(x["line"], x["name"]) for x in got], [(4, "RESUME_MAX_BYTES")])


class I6Timeouts(unittest.TestCase):
    SRC = '''
        import subprocess
        subprocess.run(["git"], timeout=60)
        subprocess.run(["git"], timeout=5 * 60)
    '''

    def test_I6_one_more_literal_timeout_than_the_frozen_count_is_refused(self):
        for base, refused in ((2, False), (1, True)):
            r = Root({"kit/a.py": self.SRC}, baseline={"kit/a.py": base})
            try:
                rep = r.audit()
            finally:
                r.close()
            self.assertEqual(bool([x for x in rep["refused"] if x["kind"] == "timeout"]), refused, base)
            self.assertEqual(len(rep["timeouts"]), 2)

    def test_stress_I6_a_sourced_timeout_passes_a_new_file_starts_at_zero(self):
        sourced = self.SRC + '''
        # signal: git's own exit decides; the timeout only stops a git call that hangs
        subprocess.run(["git"], timeout=120)
        '''
        r = Root({"kit/a.py": sourced, "kit/b.py": "import subprocess\nsubprocess.run(['x'], timeout=9)\n"},
                 baseline={"kit/a.py": 2})
        try:
            rep = r.audit()
        finally:
            r.close()
        self.assertEqual([x["file"] for x in rep["refused"]], ["kit/b.py"])
        self.assertEqual(rep["unsourced_timeouts"], {"kit/a.py": 2, "kit/b.py": 1})


class I7Inline(unittest.TestCase):
    """The owner, 2026-12-12: a guessed "half" (`traced < total // 2`) passed the lint, which only counted bare numbers.
    Every number of 2 or more in a comparison's operands is read; past the frozen count, one with no source is refused."""
    SRC = '''
        def active(gap, s, total):
            if gap < 300:
                return s[:120]
            return s < 7200 or gap < total // 3
    '''

    def test_I13_a_bare_number_in_a_comparison_is_read_its_arithmetic_too(self):
        found, timeouts, inline = scan(self.SRC)
        self.assertEqual(found, [])
        self.assertEqual(sorted(x["value"] for x in inline), [3, 300, 7200])     # the [:120] cut is no comparison
        self.assertFalse(any(x["ok"] for x in inline))
        _, _, eq = scan('''
            def shape(parts, code):
                return len(parts) == 3 and code != 409
        ''')
        self.assertEqual(eq, [])                  # an equality names a shape or a code, not a threshold

    def test_stress_I13_one_more_unsourced_than_the_frozen_count_is_refused_a_sourced_one_passes(self):
        for base, refused in ((3, False), (2, True)):
            r = Root({"kit/a.py": self.SRC}, inline_baseline={"kit/a.py": base})
            try:
                rep = r.audit()
            finally:
                r.close()
            self.assertEqual(bool([x for x in rep["refused"] if x["kind"] == "inline"]), refused, base)
        sourced = self.SRC + '''
        def warm(traced, total):
            # measured: a fresh clone has 0 of 242 suites traced, a warm one 235 of 250: half tells them apart
            return traced >= total // 2
        '''
        r = Root({"kit/a.py": sourced}, inline_baseline={"kit/a.py": 3})
        try:
            self.assertEqual([x for x in r.audit()["refused"] if x["kind"] == "inline"], [])
        finally:
            r.close()


_LIVE = []


def live():
    """The kit's own inventory, scanned once for this file (a scan of the kit takes 15 s of CPU)."""
    if not _LIVE:
        _LIVE.append(la.audit(ROOT))
    return _LIVE[0]


class I8Goal(unittest.TestCase):
    # DEFAULT_MAX_AGE_MIN went with kit_brief_guard (P2.2); TRUNK_MERGES/TRUNK_MINUTES with kit_loop (P2.4), and come
    # back here with P2.4b's trunk-chase notice (docs/CLEANUP-PLAN.md P2.4b)
    HEADLINE = ("RESUME_MAX_BYTES", "MESSAGE_CEILING",
                "TRAIN_MAX_DAYS", "DEFAULT_KIT.orchestrator.context_limit_k",
                "DEFAULT_KIT.limits.message_chars", "kit.orchestrator.context_limit_k")

    def test_I8_goal_every_named_limit_and_config_number_of_the_kit_has_a_source(self):
        rep = live()
        self.assertEqual([(x["file"], x["line"], x["name"], x["why"]) for x in rep["refused"]], [])
        self.assertGreaterEqual(len(rep["limits"]), 150)
        names = {x["name"] for x in rep["limits"]}
        for h in self.HEADLINE:
            self.assertIn(h, names)
        self.assertGreaterEqual(sum(1 for x in rep["limits"] if x["tag"] == "measured"), 80)
        # the command's own exit on the live tree: tests/test_limits_record.py I5 (one scan each, not two here)

    def test_stress_I8_every_measure_limits_section_a_source_cites_exists(self):
        import measure_limits as ml
        sections = {n[2:] for n in dir(ml) if n.startswith("m_")}
        cited = set()
        for x in live()["limits"]:
            for m in re.finditer(r"measure_limits\.py ([a-z_]+(?:, [a-z_]+)*)", x["source"]):
                cited |= {s.strip() for s in m.group(1).split(",")}
        self.assertTrue(cited)
        self.assertEqual(sorted(cited - sections), [])


if __name__ == "__main__":
    unittest.main()
