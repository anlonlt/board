"""kitcore.reds: each suite's reds counted, with their cause, from what already records them (the owner, 2026-12-12).

"do we have a test failure counter? Do we know which tests cause red the most? Because then it's a test failure." No
new record is written: a red is already kept where it happened, in each done and land run's log (the kit-runlogs
branch, RL1) and in each red-on-main post on the board. This reads both, one red per (suite, where), each with its
cause: the change (failed on the merged tree), main (failed on a clean main), or the test itself (flaky: failed, then
passed alone). A suite red TEST_FAULT times or more for causes other than the change is a test to fix (what it reads,
a data file it pins, a shared temp), never another red step.
"""
import re

# signal: the owner's own number (2026-12-12: "a suite red 3x without a real fault is a test failure to fix")
TEST_FAULT = 3
SUITE = r"((?:tests|kit)/[\w./-]+\.(?:py|js))"
LINES = (                                            # a run's lines that say a suite was red, and why (the runner's own)
    (re.compile(r"^\[RED ON MAIN\] " + SUITE), "main"),
    (re.compile(r"^\s*" + SUITE + r" fails on \w+ too"), "main"),
    (re.compile(r"^\[FAIL\] " + SUITE), "change"),
    (re.compile(r"^\s*FLAKY " + SUITE), "test"),
    (re.compile(r"flaky, not a block \(refs/kit/flaky/\): " + SUITE), "test"),
)
POST_TITLE = re.compile(r"^Red on main: " + SUITE)


def from_log(rid, text):
    """[(suite, cause, where)] of one run's log: one row a suite (its strongest word: main, then test, then change)."""
    rank = {"main": 0, "test": 1, "change": 2}
    got = {}
    for ln in str(text or "").splitlines():
        for rx, cause in LINES:
            m = rx.search(ln)
            if m and rank[cause] < rank.get(got.get(m.group(1)), len(rank)):
                got[m.group(1)] = cause
    return [(s, c, rid) for s, c in sorted(got.items())]


def from_posts(posts):
    """[(suite, "main", post id)] of the board's red-on-main posts (the reds filed before the run logs existed)."""
    out = []
    for pid, p in sorted((posts or {}).items()):
        m = POST_TITLE.match(str((p or {}).get("title") or "")) if isinstance(p, dict) else None
        if m:
            out.append((m.group(1), "main", pid))
    return out


def tally(rows):
    """{suite: {"reds", "by": {cause: n}, "where": [...], "newest", "test_fault"}}, most reds first (a list)."""
    out = {}
    for suite, cause, where in rows:
        r = out.setdefault(suite, {"suite": suite, "reds": 0, "by": {}, "where": [], "newest": ""})
        r["reds"] += 1
        r["by"][cause] = r["by"].get(cause, 0) + 1
        r["where"].append(where)
        r["newest"] = cause
    for r in out.values():
        r["test_fault"] = r["reds"] - r["by"].get("change", 0) >= TEST_FAULT
    return sorted(out.values(), key=lambda r: (-r["reds"], r["suite"]))


def read(root, posts):
    """Every red the kit knows: the run logs on kit-runlogs (fetched) and the board's red-on-main posts."""
    from kitcore import common, runlog
    runlog._fetch(root, "origin")
    rows = []
    for name in common.git("ls-tree", "--name-only", runlog.REMOTE_REF, cwd=root).stdout.split():
        if name.endswith(".log"):
            text = common.git("show", "%s:%s" % (runlog.REMOTE_REF, name), cwd=root).stdout
            rows += from_log(name[:-4], text)
    return tally(rows + from_posts(posts))


def text(rows, top=20):
    """`kit.py reds`: each suite's reds, its causes and where; the tests to fix first."""
    fix = [r for r in rows if r["test_fault"]]
    out = ["# Reds by suite (%d suites, %d reds; the run logs on kit-runlogs and the red-on-main posts)" % (
        len(rows), sum(r["reds"] for r in rows))]
    if fix:
        out.append("Tests to fix (red %d or more times for causes other than the change): %s" % (
            TEST_FAULT, ", ".join("%s (%d)" % (r["suite"], r["reds"]) for r in fix)))
    for r in rows[:top]:
        out.append("- %s: %d red (%s); newest: %s; %s%s" % (
            r["suite"], r["reds"], ", ".join("%s %d" % kv for kv in sorted(r["by"].items())), r["newest"],
            ", ".join(r["where"][-3:]), " - a test to fix" if r["test_fault"] else ""))
    return "\n".join(out)
