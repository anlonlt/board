#!/usr/bin/env python3
"""CN1: every batch proves itself on its first items before it spends the rest.

The owner (2026-12-02, after MAP2 run 8 spent 144 sessions on a check that matched itself): "That should come standard
in board". A batch is anything that starts many items of the same work: fresh agent sessions, sub-agents, A/B trials,
a test run over many suites. Each goes through this module:

1. the canary: one item of each kind runs first (one per arm, one per agent brief, one per kind of suite); each is
   checked against the batch's own expectations (no error, the outputs it names are present, no flag raised) and the
   batch stops there, printing what each canary did and a sample of what it touched, if one of them is wrong;
2. the rest: it runs on, and stops again once at least `after` items have run and the errors and flags among them pass
   `max_rate` (or reach `max_bad`).

    python3 -I .kit/kit.py batch run ITEMS.json [--after 4] [--max-rate 0.25] [--max-bad N] [--flag REGEX]
                                                 [--report FILE] [--timeout S] [--dry-run]

ITEMS.json is a list of {"id", "kind", "cmd", "outputs": [paths]}: `cmd` runs in a shell; a non-zero exit is an error,
a missing output is a problem, a line of its output that `--flag` finds raises a flag. In Python:

    import canary
    canary.run_batch(items, run_item, kind=..., expect={"outputs": [...]})   # raises canary.Stopped with the report

`run_item(item)` returns {"error": str|None, "outputs": [paths it wrote], "flags": {name: bool|list}, "touched": [...],
"sample": "what a reviewer reads"}; any field may be left out.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time

# measured: CR-cn1 reviews 1-3 (2026-12-04), this repo's MAP2 key, 12 trials: a run erring from its 3rd trial stopped
# after 4 (2 of 4 wrong), one stray error of 12 (8%) ran to the end, a sound run ran all 12; MAP2 run 8 had no threshold
# and spent 144 sessions
AFTER = 4          # the rest is judged once this many items have run (canaries included)
MAX_RATE = 0.25    # measured: the same review runs: 2 wrong of 4 (50%) stopped, 1 stray of 12 (8%) passed, under 0.25
SAMPLE = 300       # measured: map_ab's sample on this repo's key: 120 answer characters + 4 touched paths (~40 each in CR-cn1 review 1's runs) + labels


class Stopped(Exception):
    """The batch stopped itself: `phase` is "canary" or "threshold", `report` what it saw (printable with str())."""

    def __init__(self, phase, report):
        self.phase, self.report = phase, report
        super().__init__(render(report))


def plan(items, kind=lambda i: "all"):
    """(canaries, rest): the first item of each kind, in order, then everything else in its order."""
    seen, canaries, rest = set(), [], []
    for it in items:
        k = kind(it)
        if k in seen:
            rest.append(it)
        else:
            seen.add(k)
            canaries.append(it)
    return canaries, rest


def problems(result, expect=None):
    """What is wrong with one item's result against the batch's expectations ([] when it is sound)."""
    expect = expect or {}
    out = []
    if result.get("error"):
        out.append("error: %s" % str(result["error"])[:200])
    for p in expect.get("outputs") or []:
        have = result.get("outputs")
        if (p not in have) if have is not None else (not os.path.exists(p)):
            out.append("missing output: %s" % p)
    for p in result.get("missing") or []:
        out.append("missing output: %s" % p)
    if expect.get("no_flags", True):
        for name, v in sorted((result.get("flags") or {}).items()):
            if v:
                out.append("flag %s%s" % (name, (": " + "; ".join(str(x)[:120] for x in v[:3])) if isinstance(v, (list, tuple)) else ""))
    for name, test in (expect.get("checks") or {}).items():   # the batch's own: name -> fn(result) -> True when sound
        try:
            ok = test(result)
        except Exception as e:  # noqa: BLE001 - a check that crashes is a problem, said with its error
            ok, name = False, "%s (crashed: %s)" % (name, e)
        if not ok:
            out.append("check failed: %s" % name)
    return out


def _row(item_id, k, phase, result, probs):
    sample = result.get("sample")
    if sample is None and result.get("touched"):
        sample = ", ".join(str(t) for t in result["touched"][:6])
    return {"id": item_id, "kind": k, "phase": phase, "ok": not probs, "problems": probs,
            "sample": (str(sample or "")[:SAMPLE])}


def run_batch(items, run_item, kind=lambda i: "all", expect=None, after=AFTER, max_rate=MAX_RATE, max_bad=None,
              item_id=lambda i: str(i.get("id") if isinstance(i, dict) else i), skip=lambda i: False,
              on_item=None, out=print):
    """Run `items`: one per kind first, stop if one is wrong; then the rest, stopped by the threshold. Returns the
    report ({"canary": rows, "rest": rows, "stopped": None, "ran": n, "bad": n}); raises Stopped with it.
    `skip(item)`: an item already done (a resumed run) is neither run nor counted. `on_item(row)` after each."""
    canaries, rest = plan(items, kind)
    report = {"canary": [], "rest": [], "stopped": None, "ran": 0, "bad": 0, "kinds": len(canaries),
              "after": after, "max_rate": max_rate, "max_bad": max_bad, "total": len(items)}

    def one(it, phase):
        t0 = time.time()
        try:
            res = run_item(it) or {}
        except Exception as e:  # noqa: BLE001 - an item that crashes is an error of that item, never of the batch
            res = {"error": "%s: %s" % (type(e).__name__, e)}
        res.setdefault("seconds", round(time.time() - t0, 1))
        row = _row(item_id(it), kind(it), phase, res, problems(res, expect))
        report[phase].append(row)
        report["ran"] += 1
        report["bad"] += not row["ok"]
        if on_item:
            on_item(row)
        if out:
            out("%s %-9s %s  %s%s" % ("ok  " if row["ok"] else "BAD ", phase, row["id"], row["kind"],
                                      ("  " + "; ".join(row["problems"])) if row["problems"] else ""))
        return row

    for it in canaries:
        if skip(it):
            continue
        one(it, "canary")
    if any(not r["ok"] for r in report["canary"]):
        report["stopped"] = "canary"
        raise Stopped("canary", report)
    for it in rest:
        if skip(it):
            continue
        one(it, "rest")
        n, bad = report["ran"], report["bad"]
        if (max_bad is not None and bad >= max_bad) or (n >= after and bad / float(n) > max_rate):
            report["stopped"] = "threshold"
            raise Stopped("threshold", report)
    return report


def render(report):
    """What a person reads when a batch stops: why, then every item that ran, its problems and its sample."""
    st = report.get("stopped")
    if st == "canary":
        bad = [r for r in report["canary"] if not r["ok"]]
        head = ("STOPPED at the canary: %d of the %d first item(s) (one per kind) went wrong; the other %d were not "
                "started. Fix what they show, then run the batch again." % (
                    len(bad), len(report["canary"]), report["total"] - report["ran"]))
    elif st == "threshold":
        head = ("STOPPED by the threshold: %d of %d items went wrong (over %d%% after the first %d%s); %d not started." % (
            report["bad"], report["ran"], round(report["max_rate"] * 100), report["after"],
            ("" if report.get("max_bad") is None else ", or %d at most" % report["max_bad"]),
            report["total"] - report["ran"]))
    else:
        head = "batch ran: %d items, %d went wrong" % (report.get("ran", 0), report.get("bad", 0))
    lines = [head]
    for r in report.get("canary", []) + report.get("rest", []):
        lines.append("- %s %s [%s, %s]%s" % ("ok " if r["ok"] else "BAD", r["id"], r["kind"], r["phase"],
                                             (": " + "; ".join(r["problems"])) if r["problems"] else ""))
        if r.get("sample"):
            lines.append("    sample: %s" % r["sample"].replace("\n", " | ")[:SAMPLE])
    return "\n".join(lines)


# ---------------------------------------------------------------- shell items (`kit.py batch run ITEMS.json`)
def shell_runner(flag=None, timeout=None, cwd=None):
    rx = re.compile(flag) if flag else None

    def run_item(it):
        try:
            p = subprocess.run(it["cmd"], shell=True, capture_output=True, text=True, timeout=timeout, cwd=cwd)
            text, rc = (p.stdout or "") + (p.stderr or ""), p.returncode
        except subprocess.TimeoutExpired as e:
            text, rc = str(e.stdout or ""), "timeout after %ss" % timeout
        flags = [l for l in text.splitlines() if rx and rx.search(l)]
        miss = [o for o in it.get("outputs") or [] if not os.path.exists(os.path.join(cwd or ".", o))]
        return {"error": None if rc == 0 else ("exit %s" % rc), "missing": miss,
                "flags": {"flag": flags} if flags else {}, "sample": text.strip()[-SAMPLE:]}
    return run_item


def main(argv=None):
    ap = argparse.ArgumentParser(prog="kit.py batch", description=__doc__.split("\n\n")[0])
    sp = ap.add_subparsers(dest="cmd", required=True)
    s = sp.add_parser("run", help="run ITEMS.json: one per kind first, then the rest under the threshold")
    s.add_argument("items")
    s.add_argument("--after", type=int, default=AFTER)
    s.add_argument("--max-rate", type=float, default=MAX_RATE)
    s.add_argument("--max-bad", type=int, default=None)
    s.add_argument("--flag", default=None, help="a regex: an output line it finds raises a flag on that item")
    s.add_argument("--timeout", type=float, default=None)
    s.add_argument("--report", default=None, help="write the report here as JSON")
    s.add_argument("--dry-run", action="store_true", help="print the canaries and the rest, run nothing")
    a = ap.parse_args(argv)
    with open(a.items, encoding="utf-8") as fh:
        items = json.load(fh)
    if not isinstance(items, list) or not all(isinstance(i, dict) and i.get("cmd") for i in items):
        print("kit.py batch: %s must be a list of {\"id\", \"kind\", \"cmd\", \"outputs\"}" % a.items)
        return 2
    for n, it in enumerate(items):
        it.setdefault("id", "item%d" % (n + 1))
    kind = lambda i: str(i.get("kind") or "all")  # noqa: E731
    if a.dry_run:
        c, r = plan(items, kind)
        print("canary (%d, one per kind): %s\nthen (%d): %s" % (len(c), ", ".join(i["id"] for i in c), len(r),
                                                                ", ".join(i["id"] for i in r) or "-"))
        return 0
    rc = 0
    try:
        report = run_batch(items, shell_runner(a.flag, a.timeout), kind=kind, after=a.after, max_rate=a.max_rate,
                           max_bad=a.max_bad)
    except Stopped as e:
        report, rc = e.report, 1
    print(render(report))
    if a.report:
        with open(a.report, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=1)
    return rc


if __name__ == "__main__":
    sys.exit(main())
