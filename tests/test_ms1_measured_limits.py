#!/usr/bin/env python3
"""MS1: every number in the kit names its measurement; a guessed one is refused.

The owner, 2026-12-04 (asked chat 2026-12-04): "Is the principle applied generally to everything? It's been something
I've been asking to be done quite often." Each case of the step's intent has a test named for it and a stress variant.
scripts/limits_audit.py reads the limits; scripts/measure_limits.py recomputes the measurements they cite.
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
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import temp_cleanup  # noqa: E402,F401  CL52: the folders this file makes go at exit
import limits_audit as la  # noqa: E402

GOOD = "measured: 2026-12-04, trains on the board hold p50 4, p90 20 steps (23 trains)"


def scan(src):
    return la.scan_source("x.py", textwrap.dedent(src))


def by_name(found):
    return {x["name"]: x for x in found}


class Root:
    """A throwaway project: files and a config, scanned as audit() scans the kit."""

    def __init__(self, files, config=None, baseline=None):
        self.d = tempfile.mkdtemp(prefix="ms1-")
        for f, body in files.items():
            p = os.path.join(self.d, f)
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w") as fh:
                fh.write(textwrap.dedent(body))
        os.makedirs(os.path.join(self.d, "tests"), exist_ok=True)
        with open(os.path.join(self.d, la.BASELINE), "w") as fh:
            json.dump(baseline or {}, fh)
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
        self.assertIn("no `measured:` or `signal:` source", rep["refused"][0]["why"])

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
        self.assertIn("differs from the kit's default (200)", changed[0]["why"])
        said = self.run_cfg({"kit": {"limits": {"message_chars": 350}, "measured": {
            "kit.limits.message_chars": "measured: 2026-12-04, this project's owner writes p90 340 characters (60 board comments)"}}})
        self.assertEqual([(x["name"], x["ok"]) for x in said], [("kit.limits.message_chars", True)])

    def test_stress_I2_an_unknown_key_and_a_guessed_measured_entry_are_refused(self):
        unknown = self.run_cfg({"kit": {"clerk": {"poll_minutes": 7}}})
        self.assertFalse(unknown[0]["ok"])
        self.assertIn("no sourced default for `poll_minutes`", unknown[0]["why"])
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
        self.assertIn("no number", la.judge("measured", "the board showed it was about right in practice")[1])
        self.assertIn("names no data", la.judge("measured", "15 of 20 were faster than 3 minutes")[1])
        self.assertIn("characters", la.judge("measured", "board 15")[1])
        self.assertFalse(la.judge("signal", "TBD later on, for now")[0])
        self.assertFalse(la.judge(None, GOOD)[0])
        f = by_name(scan("X = 5  # measured: roughly 5 sessions on the board, probably fine\n")[0])
        self.assertFalse(f["X"]["ok"])


class I5ResumeBar(unittest.TestCase):
    def test_I5_the_resume_bar_is_a_named_measured_limit_and_the_tests_read_it(self):
        rep = la.audit(ROOT)
        bar = [x for x in rep["limits"] if x["name"] == "RESUME_MAX_BYTES"]
        self.assertEqual(len(bar), 1, "scripts/kit.py names RESUME_MAX_BYTES")
        self.assertTrue(bar[0]["ok"] and bar[0]["tag"] == "measured", bar[0])
        self.assertIn("usage ledger", bar[0]["source"])
        with open(os.path.join(ROOT, "tests", "test_lr1_lean_resume.py")) as fh:
            lr1 = fh.read()
        self.assertGreaterEqual(lr1.count("kit.RESUME_MAX_BYTES"), 3)
        self.assertNotRegex(lr1, r"assertLess\(len\(out\), 20000")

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
    def test_I7_outside_a_bare_number_in_a_comparison_is_counted_not_refused(self):
        found, timeouts, inline = scan('''
            def active(gap, s):
                if gap < 300:
                    return s[:120]
                return s < 7200
        ''')
        self.assertEqual(found, [])
        self.assertEqual(inline, 2)


class I8Goal(unittest.TestCase):
    HEADLINE = ("RESUME_MAX_BYTES", "DEFAULT_MAX_AGE_MIN", "MESSAGE_CEILING", "TRUNK_MERGES", "TRUNK_MINUTES",
                "TRAIN_MAX_STEPS", "TRAIN_MAX_DAYS", "DEFAULT_KIT.orchestrator.context_limit_k",
                "DEFAULT_KIT.limits.message_chars", "kit.orchestrator.context_limit_k")

    def test_I8_goal_every_named_limit_and_config_number_of_the_kit_has_a_source(self):
        rep = la.audit(ROOT)
        self.assertEqual([(x["file"], x["line"], x["name"], x["why"]) for x in rep["refused"]], [])
        self.assertGreaterEqual(len(rep["limits"]), 150)
        names = {x["name"] for x in rep["limits"]}
        for h in self.HEADLINE:
            self.assertIn(h, names)
        self.assertGreaterEqual(sum(1 for x in rep["limits"] if x["tag"] == "measured"), 80)
        out = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "limits_audit.py"), "--check"],
                             cwd=ROOT, capture_output=True, text=True, timeout=120)
        self.assertEqual(out.returncode, 0, out.stdout[-2000:])

    def test_I8_goal_the_measurements_recompute_on_the_real_data(self):
        import measure_limits as ml
        rows = ml.usage_rows(ROOT)
        if not rows:
            self.skipTest("no usage ledger here (origin/kit-usage not fetched)")
        res = ml.m_resume(rows)
        self.assertGreaterEqual(res["all"]["n"], 100)
        tm = ml.m_trunk_merges(ROOT)
        self.assertGreaterEqual(tm["branches_3_or_more"], 10)          # the trunk chases LG1 measured are in git
        ctx = ml.m_context(rows)
        self.assertGreaterEqual(ctx["by_role"]["orchestrator"]["n"], 10)

    def test_stress_I8_every_measure_limits_section_a_source_cites_exists(self):
        import measure_limits as ml
        sections = {n[2:] for n in dir(ml) if n.startswith("m_")}
        cited = set()
        for x in la.audit(ROOT)["limits"]:
            for m in re.finditer(r"measure_limits\.py ([a-z_]+(?:, [a-z_]+)*)", x["source"]):
                cited |= {s.strip() for s in m.group(1).split(",")}
        self.assertTrue(cited)
        self.assertEqual(sorted(cited - sections), [])


if __name__ == "__main__":
    unittest.main()
