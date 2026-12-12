#!/usr/bin/env python3
"""kitcore.suite_lines (LQ1): the test runner's verdict lines, written and read in one place.

scripts/run_all_tests.py prints its per-suite lines and its SUMMARY with these functions; `kit.py land` reads the
runner's output with parse(). Land refused cleanup/BG2-prebake (2026-12-10) with "did not run (exit 1)" while the runner
had said "red on main, not this change's": land read only two of the runner's line shapes. Every shape is here now.
"""
import re

SUITE = r"(\S+?\.(?:py|js))"                     # a suite is one test file
RED_WORDS = "red on main, not this change's; the run goes on"
_HEAD = re.compile(r"^\[(PASS|FAIL|RED ON MAIN|NOT CHECKED|FLAKY)\] %s(?=[:\s]|$)(.*)$" % SUITE)
_SLOW = re.compile(r"^\[FAIL\] %s: over (\d+) s alone" % SUITE)
_RED = re.compile(r"^  %s fails on (\S+) too \(rerun alone there (\d+) times?\): red on main" % SUITE)
_LIST = re.compile(r"^  (FAIL|RED ON MAIN|FLAKY) %s(?:$|: )" % SUITE)
_NOT = re.compile(r"^  (NOT CHECKED|PARTLY) %s: (.+)$" % SUITE)
_REUSED = re.compile(r"^  REUSED %s: (.+)$" % SUITE)
# DL1 (D22): what a reused suite's line says: it reached the change, and passed on these very files before (done's run)
REUSED_WHY = "passed on these very files already (D22: done's run on the merged tree, or an earlier land), not run again"
_STRAY = re.compile(r"^\[FAIL\] ((?:files written to|left in) .+)$")


def head(kind, name, rest=""):
    """One suite's result line: `[PASS] tests/test_x.py (3 tests, 1.0 s)`."""
    return "[%s] %s%s" % (kind, name, rest)


def red_line(name, sha, times):
    """The runner's verdict on a suite that failed here and on the trunk too."""
    return "  %s fails on %s too (rerun alone there %d times): %s" % (name, sha, times, RED_WORDS)


def flaky_words(holder, new):
    """F1: what a flaky suite's line says: who holds its claim (claims/flaky/<suite>.json on board-mirror)."""
    return "flaky (%s, taken by %s): not this change's, never a block" % ("claimed now" if new else "known", holder)


_FAILED_TEST = re.compile(r"^(?:FAIL|ERROR): (\S+)(?: \(([^)]+)\))?")
_WHY_LINE = re.compile(r"^(?:\w+(?:Error|Exception)|AssertionError)\b.*")


# signal: a SUMMARY line is read whole by done and land; 6 failing tests name the cause, the rest are counted
def failure_why(text, limit=6):
    """R8 (the owner, 2026-12-12: "It's literally a rule that output should always give detail"): what a failed
    suite's own output says failed: each failing test with the line that says why, one string ('' when it names no
    test). The one reader of it: the runner's SUMMARY line and everything that reads that (done, land)."""
    lines = str(text or "").splitlines()
    got = []
    for i, l in enumerate(lines):
        m = _FAILED_TEST.match(l.strip())
        if not m:
            continue
        why = next((x.strip() for x in lines[i + 1:i + 40] if _WHY_LINE.match(x.strip())), "")
        test = m.group(2) or m.group(1)              # unittest: "test_a (mod.Class.test_a)": the dotted name
        item = "%s: %s" % (test, why[:160]) if why else test
        if item not in got:
            got.append(item)
    return "; ".join(got[:limit]) + (" (+%d more)" % (len(got) - limit) if len(got) > limit else "")


def list_line(kind, name, why=""):
    """A SUMMARY list line: `  FAIL <suite>`, `  RED ON MAIN <suite>`, `  NOT CHECKED <suite>: needs x`."""
    return "  %s %s%s" % (kind, name, (": " + why) if why else "")


def parse(text):
    """What the runner said, from its whole output: {passed, failed, red, slow, not_checked, flaky, stray, red_lines,
    reused, summary}.
    Each suite's own line counts, so a run cut off before its SUMMARY is still read; `summary` is "" then."""
    v = {"passed": [], "failed": [], "red": [], "slow": [], "not_checked": [], "flaky": [], "stray": [], "red_lines": {},
         "reused": [], "summary": ""}

    def add(key, name):
        if name not in v[key]:
            v[key].append(name)

    for ln in str(text or "").splitlines():
        m = _SLOW.match(ln)
        if m:
            add("slow", m.group(1))
            continue
        m = _HEAD.match(ln)
        if m:
            kind, name = m.group(1), m.group(2)
            add({"PASS": "passed", "FAIL": "failed", "RED ON MAIN": "red", "NOT CHECKED": "not_checked", "FLAKY": "flaky"}[kind], name)
            continue
        m = _RED.match(ln)
        if m:
            add("red", m.group(1))
            v["red_lines"][m.group(1)] = ln.strip()
            continue
        m = _LIST.match(ln)
        if m:
            add({"FAIL": "failed", "RED ON MAIN": "red", "FLAKY": "flaky"}[m.group(1)], m.group(2))
            continue
        m = _NOT.match(ln)
        if m:
            if m.group(1) == "NOT CHECKED":
                add("not_checked", m.group(2))
            continue
        m = _STRAY.match(ln)
        if m:
            v["stray"].append(m.group(1))
            continue
        m = _REUSED.match(ln)
        if m:
            add("reused", m.group(1))
            continue
        if ln.startswith("SUMMARY:"):
            v["summary"] = ln.strip()
    v["failed"] = [n for n in v["failed"] if n not in v["red"] and n not in v["slow"] and n not in v["flaky"]]
    v["passed"] = [n for n in v["passed"] if n not in v["failed"] and n not in v["red"]]
    return v


def unchecked(text):
    """T1: what the run left not checked here: ["<suite> (needs x)", "<suite> (in part: ...)"]."""
    out = []
    for ln in str(text or "").splitlines():
        m = _NOT.match(ln)
        if m:
            out.append("%s (%s%s)" % (m.group(2), "in part: " if m.group(1) == "PARTLY" else "", m.group(3).strip()))
    return out


def unchecked_map(text):
    """F2: {suite: why} of what the run left not checked here ("needs x", "in part: ...")."""
    out = {}
    for ln in str(text or "").splitlines():
        m = _NOT.match(ln)
        if m:
            out[m.group(2)] = ("in part: " if m.group(1) == "PARTLY" else "") + m.group(3).strip()
    return out
