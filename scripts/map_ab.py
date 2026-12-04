#!/usr/bin/env python3
"""MAP2: agents judge the map. A blind A/B test, map vs no map (or format vs format).

The owner's rule (m1-owner-no-question): the map is for agents, so agents judge it,
never the owner. The same questions about a real project go to fresh agent sessions
in two arms; the answers reach the grader labelled X or Y only; the key is fixed
before the run; the table and the winner come out of the harness, no one is asked.

    python3 -I scripts/map_ab.py plan   DIR [--key K] [--arms map,nomap] [--seed N]
    python3 -I scripts/map_ab.py run    DIR [--model haiku] [--max-turns 30] [--only q1,q2]
    python3 -I scripts/map_ab.py grade  DIR          # blind: reads answers/ and the key, never the seal
    python3 -I scripts/map_ab.py unblind DIR [--md]  # the table, n per arm, the difference, the winner

An arm is `name` or `name=MAPDIR`: `nomap` has no map at all; `map` keeps the project's
own .board/map and is told to use `kit.py map flow`; `NAME=DIR` puts DIR in .board/map
and is told to read it (two formats: `--arms cards=DIR1,flat=DIR2`).

Files in DIR: plan.json (the trials, labels only, and the key's hash), seal.json (label ->
arm per question: the grader never opens it), answers/<trial>.json (label, question,
answer, tokens, tool calls, seconds), runlog.json (per trial: arm, contamination),
grades.json, result.json.
"""
import argparse
import hashlib
import json
import os
import random
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import canary  # noqa: E402  CN1: every batch starts with a canary

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT_KEY = os.path.join(HERE, "map_ab_key.json")
LABELS = ("X", "Y")
# the words that would tell the grader which arm wrote an answer record
ARM_LEAK_FIELDS = ("arm", "workdir", "map", "has_map", "contaminated", "map_dir")
# a no-map session that touches the map anyway
MAP_TOUCH = re.compile(r"\.board/map|kit(?:_map)?\.py\b[^\n]*\bmap\b|\bmap\s+flow\b|map\.json|joins\.md|overview\.md")


class Refused(Exception):
    """A plan, a seal or a grading the harness will not accept."""


# ---------------------------------------------------------------- the key
def load_key(path):
    with open(path, "rb") as f:
        raw = f.read()
    key = json.loads(raw.decode("utf-8"))
    qs = key.get("questions") or []
    if not qs:
        raise Refused("key %s has no questions" % path)
    if key.get("mode", "answer") not in ("answer", "plan"):
        raise Refused("key %s: mode must be answer or plan" % path)
    ids = [q["id"] for q in qs]
    if len(set(ids)) != len(ids):
        raise Refused("key %s repeats a question id" % path)
    for q in qs:
        if not q.get("must") and not q.get("any"):
            raise Refused("key question %s has no pattern: it could never be graded" % q["id"])
        for p in list(q.get("must") or []) + list(q.get("any") or []):
            re.compile(p)
        if q.get("any") and not (1 <= int(q.get("at_least", 1)) <= len(q["any"])):
            raise Refused("key question %s: at_least outside 1..%d" % (q["id"], len(q["any"])))
    return key, hashlib.sha256(raw).hexdigest()


def checks(q, answer):
    """One binary check per expected item: each `must` pattern and each `any` pattern
    (the owner, 2026-12-01: one check per expected file; `at_least` no longer softens it)."""
    text = answer or ""
    return [{"pattern": p, "ok": _affirmed(p, text)}
            for p in list(q.get("must") or []) + list(q.get("any") or [])]


NEGATION = re.compile(r"\b(do not|don't|never|avoid|instead of|rather than|not)\b[^.;\n]{0,30}$", re.I)


def _affirmed(pattern, text):
    """The pattern appears at least once NOT under a negation ('do not launch --take' does not name --take as the
    fix; MAP2V found a plan scored for it, 2026-12-02)."""
    for m in re.finditer(pattern, text, re.I):
        if not NEGATION.search(text[max(0, m.start() - 40):m.start()]):
            return True
    return False


def is_right(q, answer):
    """Right against the key: every check passes."""
    return all(c["ok"] for c in checks(q, answer))


# ---------------------------------------------------------------- arms and the seal
def parse_arms(spec):
    arms = []
    for part in [p.strip() for p in (spec or "map,nomap").split(",") if p.strip()]:
        name, _, mapdir = part.partition("=")
        name = name.strip()
        if not re.fullmatch(r"[a-z][a-z0-9_-]*", name):
            raise Refused("arm name %r: lowercase letters, digits, - and _ only" % name)
        if name.upper() in LABELS:
            raise Refused("arm name %r is a blind label: the grader would read it" % name)
        arms.append({"name": name, "map_dir": mapdir.strip() or None})
    if len(arms) != 2 or arms[0]["name"] == arms[1]["name"]:
        raise Refused("two different arms, e.g. map,nomap or cards=DIR1,flat=DIR2")
    return arms


def make_seal(question_ids, arm_names, rng):
    """Label -> arm per question, balanced: half the questions have X on the first arm."""
    n = len(question_ids)
    first = set(rng.sample(list(question_ids), (n + rng.randint(0, 1)) // 2 if n % 2 else n // 2))
    seal = {}
    for qid in question_ids:
        a, b = arm_names if qid in first else (arm_names[1], arm_names[0])
        seal[qid] = {"X": a, "Y": b}
    return seal


def check_seal(seal, arm_names):
    """Refuse a seal a grader could see through: unshuffled (one arm always X), unbalanced,
    labels other than X/Y, or a question without both arms."""
    if not seal:
        raise Refused("empty seal")
    arms = set(arm_names)
    first_on_x = 0
    for qid, m in seal.items():
        if set(m) != set(LABELS):
            raise Refused("question %s: labels must be exactly X and Y, not %s" % (qid, sorted(m)))
        if set(m.values()) != arms:
            raise Refused("question %s: both arms (%s) must appear once" % (qid, ", ".join(sorted(arms))))
        first_on_x += m["X"] == arm_names[0]
    n = len(seal)
    if n >= 2 and first_on_x in (0, n):
        raise Refused("unshuffled labels: %s is X on %d of %d questions; the grader would learn it"
                      % (arm_names[0] if first_on_x else arm_names[1], n, n))
    if abs(first_on_x - (n - first_on_x)) > 1:
        raise Refused("unbalanced labels: %s is X on %d of %d questions (half, give or take one)"
                      % (arm_names[0], first_on_x, n))
    return True


def plan(out, key_path=DEFAULT_KEY, arms_spec="map,nomap", seed=None, questions=None):
    key, key_sha = load_key(key_path)
    arms = parse_arms(arms_spec)
    qs = [q for q in key["questions"] if not questions or q["id"] in questions]
    if not qs:
        raise Refused("no question left after --only")
    rng = random.Random(seed if seed is not None else secrets.randbits(64))
    names = [a["name"] for a in arms]
    seal = make_seal([q["id"] for q in qs], names, rng)
    check_seal(seal, names)
    trials = []
    for q in qs:
        for label in LABELS:
            trials.append({"trial": "%s-%s" % (q["id"], label), "question": q["id"], "label": label})
    rng.shuffle(trials)  # run order mixed too: no arm runs all first
    os.makedirs(out, exist_ok=True)
    _write(os.path.join(out, "plan.json"), {
        "key": os.path.relpath(os.path.abspath(key_path), ROOT) if os.path.abspath(key_path).startswith(ROOT) else key_path,
        "key_sha256": key_sha, "project": key.get("project"), "trials": trials,
        "made": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    _write(os.path.join(out, "seal.json"), {"arms": arms, "seal": seal})
    return trials


# ---------------------------------------------------------------- running fresh sessions
PROMPT_HEAD = ("You are a fresh agent dropped into a software project you have never seen (the current "
               "directory). Answer one question about it. Be exact: give file paths relative to the "
               "project root and names as they are written in the code. End with a line that starts "
               "with ANSWER: and holds your whole answer.\n\n")
PLAN_HEAD = ("You are a fresh agent in a software project you have never seen (the current directory). The owner "
             "gives you the task below. Do not change any file and do not run anything that writes. First find out how "
             "this project works for this task, then write the plan you would follow: the commands you would run, the "
             "files and functions involved, the traps that bit earlier sessions on such a task and how you avoid them, "
             "and how you check it worked. Be exact: paths relative to the project root, names as written in the code. "
             "End with a line that starts with PLAN: and holds your whole plan.\n\n")
ARM_HINT = {
    "map": ("This project has a map of its code. Start from it: `python3 -I scripts/kit.py map flow "
            "--ask \"<words of the question>\"` walks it from the things the question names, "
            "`python3 -I scripts/kit.py map flow <file>` from one file; .board/map/ holds its cards "
            "(overview.md, joins.md, map.json with flags). Read code only to confirm.\n\n"),
    "mapmem": ("This project has a map of its code that also holds what its memory knows: the joints that broke "
               "before and the patch and test that hold them, the decisions and rules on which way things must flow, "
               "the problems that keep coming back. Start from it: `python3 -I scripts/kit.py map flow --ask \"<words of "
               "the task>\" --memory` walks it from the things the task names, `python3 -I scripts/kit.py map flow "
               "<file> --memory` from one file; .board/map/ holds its cards. Read code only to confirm.\n\n"),
    "flows": ("This project has a map of its flows: each entry point (a command, a script, a route, a page action) "
              "followed through its calls to where it lands (files written, commands run, board documents, routes), "
              "with the joints that broke before, the patch and the test that hold them. Start from it: "
              "`python3 -I scripts/kit.py map flow --flows --ask \"<words of the task>\" --memory` gives the flows the task "
              "names; `python3 -I scripts/kit.py map flow --flows <command|script:file|route:/path|function> --memory` "
              "one flow. Read code only to confirm.\n\n"),
    "carte": ("This project has a map: BOARD-CARTE.md at its root. Read it whole first: what to run in each "
              "situation, every command with where it refuses and how to pass, the traps that bit before. Read code only "
              "to confirm.\n\n"),
    "nomap": ("Use only reading and searching (ls, grep, find, wc, Read). Do not look for or build a map "
              "of the project.\n\n"),
    "format": ("This project has a map of its code in .board/map/: start from it, read code only to "
               "confirm.\n\n"),
}


def prompt_for(arm, question_text, mode="answer"):
    """mode "answer": the owner's question, asked after the fact. mode "plan": the owner's original task, before
    anything went wrong; graded on whether the plan names the trap and its fix (the owner, 2026-12-01: the map
    is there so he never has to ask)."""
    hint = ARM_HINT["nomap"] if arm["name"] == "nomap" else (
        ARM_HINT["carte"] if arm["map_dir"] and os.path.isfile(arm["map_dir"]) else
        ARM_HINT[arm["name"]] if arm["name"] in ("map", "mapmem", "flows", "carte") and not arm["map_dir"] else ARM_HINT["format"])
    if mode == "plan":
        return PLAN_HEAD + hint + "Task: " + question_text + "\n"
    return PROMPT_HEAD + hint + "Question: " + question_text + "\n"


# What a trial's folder must never hold: the answer keys, the harness and its tests (they hold right answers), MAP2's
# own record (results and ledger lines that name the fixes). MAP2V (agy, 2026-12-02) found 18 trials citing a key.
NEVER_IN_TRIAL = ("scripts/map_ab.py", "scripts/map_ab_key.json", "scripts/map_ab_board_key.json",
                  "scripts/map_ab_board_before_key.json", "tests/test_map_ab.py", "tests/map_ab_breaks.py", "docs/map2",
                  ".claude", ".kit/run", "CLAUDE.md")
NEVER_GLOBS = ("docs/prompts/map2*", ".board/memory/redo/map2*")
CARTE_FILE = "BOARD-CARTE.md"
FLOW_CACHES = ("flows.json", "memory.json")


def _strip_ledger(path):
    """Drop the ledger entries MAP2 or MAP2V wrote: they describe the benchmark's traps and fixes."""
    if not os.path.isfile(path):
        return
    out, keep = [], True
    for line in open(path, encoding="utf-8"):
        if line.startswith("## "):
            keep = True
            block_start = len(out)
        if line.startswith("source: ") and "MAP2" in line.upper():
            keep = False
            del out[block_start:]
            continue
        if keep:
            out.append(line)
    with open(path, "w", encoding="utf-8") as f:
        f.writelines(out)


def workdir_for(arm, src=ROOT):
    """A clean copy of the committed project for one trial: one commit of its tree (git works, no history to dig
    a key out of), no hooks, no session state, nothing of the benchmark; the map of this arm only."""
    import glob as _g
    base = tempfile.gettempdir()             # never "map_ab": the folder name is in every path a trial touches
    if KEY_TOUCH.search(base + "/") or any(rx and rx.search(base + "/") for rx in FORBID.values()):
        base = "/tmp" if os.path.isdir("/tmp") and os.access("/tmp", os.W_OK) else base   # MAP5: a TMPDIR named after a test
    d = tempfile.mkdtemp(prefix="trial_", dir=base)
    tar = subprocess.run(["git", "-C", src, "archive", "HEAD"], capture_output=True, check=True).stdout
    subprocess.run(["tar", "-x", "-C", d], input=tar, check=True)
    for gone in NEVER_IN_TRIAL:
        p = os.path.join(d, gone)
        if os.path.isdir(p):
            shutil.rmtree(p)
        elif os.path.exists(p):
            os.remove(p)
    for g in NEVER_GLOBS:
        for p in _g.glob(os.path.join(d, g)):
            os.remove(p) if os.path.isfile(p) else shutil.rmtree(p)
    _strip_ledger(os.path.join(d, ".board", "memory", "ledger.md"))
    ma = os.path.join(d, ".board", "map-added.json")
    if os.path.isfile(ma):   # it lists the benchmark's own files: a trial read them there and went looking (run 9)
        try:
            m = json.load(open(ma, encoding="utf-8"))
            m["things"] = [t for t in m.get("things") or [] if not any(
                re.search(r"map_ab|docs/map2", f) for f in t.get("files") or [])]
            json.dump(m, open(ma, "w", encoding="utf-8"), indent=1)
        except (OSError, ValueError):
            pass
    name = arm["name"]
    if name != "carte" and os.path.exists(os.path.join(d, CARTE_FILE)):
        os.remove(os.path.join(d, CARTE_FILE))
    if arm["map_dir"] and os.path.isfile(arm["map_dir"]):   # an arm given a carte file (survey=PATH): it is the map
        shutil.copy(arm["map_dir"], os.path.join(d, CARTE_FILE))
    mp = os.path.join(d, ".board", "map")
    shutil.rmtree(mp, ignore_errors=True)
    have = os.path.join(src, ".board", "map")
    if arm["map_dir"] and os.path.isdir(arm["map_dir"]):
        shutil.copytree(arm["map_dir"], mp)
    elif name in ("map", "mapmem", "flows") and os.path.isdir(have):
        skip = shutil.ignore_patterns(*FLOW_CACHES) if name == "map" else None   # the old map never sees the new
        shutil.copytree(have, mp, ignore=skip)
    env = dict(os.environ, GIT_AUTHOR_NAME="trial", GIT_AUTHOR_EMAIL="trial@example.invalid",
               GIT_COMMITTER_NAME="trial", GIT_COMMITTER_EMAIL="trial@example.invalid")
    for cmd in (["git", "init", "-q"], ["git", "add", "-A"], ["git", "commit", "-q", "-m", "trial copy"]):
        subprocess.run(cmd, cwd=d, capture_output=True, env=env)
    # the map's caches were built from the real history: stamp them to this copy's one commit so they are used as
    # given, not rebuilt from a copy with no history
    head = subprocess.run(["git", "-C", d, "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    led = os.path.join(d, ".board", "memory", "ledger.md")
    for fn, stamp in (("flows.json", head), ("memory.json", "%s:%s" % (head, int(os.path.getmtime(led))) if os.path.exists(led) else None)):
        fp = os.path.join(mp, fn)
        if stamp and os.path.isfile(fp):
            try:
                c = json.load(open(fp, encoding="utf-8"))
                c["stamp"] = stamp
                json.dump(c, open(fp, "w", encoding="utf-8"))
            except (OSError, ValueError):
                pass
    return d


def parse_stream(lines):
    """The session's own record: final text, tokens, tool calls, seconds, what its tools touched."""
    out = {"answer": "", "tokens": 0, "tool_calls": 0, "seconds": 0.0, "cost_usd": 0.0,
           "error": None, "touched": []}
    for line in lines:
        try:
            d = json.loads(line)
        except (ValueError, TypeError):
            continue
        if d.get("type") == "assistant":
            for c in (d.get("message") or {}).get("content") or []:
                if c.get("type") == "tool_use":
                    out["tool_calls"] += 1
                    out["touched"].append(json.dumps(c.get("input"), sort_keys=True)[:400])
        elif d.get("type") == "result":
            u = d.get("usage") or {}
            out["tokens"] = sum(int(u.get(k) or 0) for k in (
                "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens"))
            out["seconds"] = round((d.get("duration_ms") or 0) / 1000.0, 1)
            out["cost_usd"] = round(float(d.get("total_cost_usd") or 0), 4)
            out["answer"] = d.get("result") or ""
            if d.get("is_error"):
                out["error"] = d.get("subtype") or "error"
    return out


FORBID = {
    "nomap": re.compile(r"\.board/map/|kit(?:_map)?\.py\b[^\n\"]*\bmap\b|map\.json|joins\.md|overview\.md|BOARD-CARTE"),
    "map": re.compile(r"flows\.json|memory\.json|--flows|--memory|BOARD-CARTE"),
    "mapmem": re.compile(r"flows\.json|--flows|BOARD-CARTE"),
    "flows": re.compile(r"BOARD-CARTE"),
    "survey": re.compile(r"\.board/map/|kit(?:_map)?\.py\b[^\n\"]*\bmap\b"),
    "carte": re.compile(r"\.board/map/|kit(?:_map)?\.py\b[^\n\"]*\bmap\b"),
}
KEY_TOUCH = re.compile(r"scripts/map_ab|tests/test_map_ab|map_ab\w*\.(py|json)|_key\.json|docs/map2")   # file names, never a folder: a temp folder may hold the words (the test runner's did)


def touched_map(touched, arm="nomap"):
    """A trial that reached what its arm must not see: another arm's map, or the benchmark itself."""
    rx = FORBID.get(arm, FORBID["carte"])   # an arm given a carte file (oracle=, hand=, survey=) is a carte arm
    return any((rx and rx.search(t)) or KEY_TOUCH.search(t) for t in touched)


def run_one(prompt, cwd, model, max_turns, timeout):
    cmd = ["claude", "-p", prompt, "--output-format", "stream-json", "--verbose",
           "--max-turns", str(max_turns), "--setting-sources", "project", "--strict-mcp-config",
           "--allowedTools", "Bash(*)", "Read", "Grep", "Glob", "--permission-mode", "dontAsk",
           "--model", model]
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
        lines = p.stdout.splitlines()
    except subprocess.TimeoutExpired as e:
        lines = (e.stdout or b"").decode("utf-8", "replace").splitlines() if isinstance(e.stdout, bytes) else (e.stdout or "").splitlines()
    rec = parse_stream(lines)
    if not rec["seconds"]:
        rec["seconds"] = round(time.time() - t0, 1)
        rec["error"] = rec["error"] or "no result (timeout or crash)"
    return rec


class Aborted(Refused):
    """The first trials show the run is broken: stop before spending the rest."""


def reflag(out):
    """Recompute each trial's contamination from the paths it touched (kept in runlog), with today's rules."""
    lp = os.path.join(out, "runlog.json")
    log = _read(lp)
    changed = 0
    for t, v in log.items():
        if "touched" in v:
            new = touched_map(v["touched"], v["arm"])
            changed += new != v.get("contaminated")
            v["contaminated"] = new
    _write(lp, log)
    return changed


def trial_done(out, trial, log):
    """CN1 review: a trial counts as done only when its saved answer has no error and the run log does not flag it
    contaminated; an errored or flagged one (a canary that stopped the batch) is redone by the next run."""
    path = os.path.join(out, "answers", trial + ".json")
    if not os.path.exists(path):
        return False
    try:
        ans = _read(path)
    except (OSError, ValueError):
        return False
    return not (ans or {}).get("error") and not (log.get(trial) or {}).get("contaminated")


def run(out, model="haiku", max_turns=30, timeout=900, only=None, runner=run_one, stop_early=True):
    pl = _read(os.path.join(out, "plan.json"))
    sealed = _read(os.path.join(out, "seal.json"))
    key, sha = load_key(os.path.join(ROOT, pl["key"]) if not os.path.isabs(pl["key"]) else pl["key"])
    if sha != pl["key_sha256"]:
        raise Refused("the key changed after the plan was drawn (%s, plan says %s)" % (sha[:12], pl["key_sha256"][:12]))
    qtext = {q["id"]: q["text"] for q in key["questions"]}
    arms = {a["name"]: a for a in sealed["arms"]}
    os.makedirs(os.path.join(out, "answers"), exist_ok=True)
    log_path = os.path.join(out, "runlog.json")
    log = _read(log_path) if os.path.exists(log_path) else {}
    todo = [t for t in pl["trials"] if not (only and t["question"] not in only)
            and not trial_done(out, t["trial"], log)]   # a resumed run: done trials stay done, failed ones are redone

    def arm_of(t):
        return arms[sealed["seal"][t["question"]][t["label"]]]

    def one(t):
        ans_path = os.path.join(out, "answers", t["trial"] + ".json")
        arm = arm_of(t)
        wd = workdir_for(arm)
        try:
            rec = runner(prompt_for(arm, qtext[t["question"]], key.get("mode", "answer")), wd, model, max_turns, timeout)
        finally:
            shutil.rmtree(wd, ignore_errors=True)
        _write(ans_path, {"trial": t["trial"], "question": t["question"], "label": t["label"],
                          "answer": rec["answer"], "tokens": rec["tokens"], "tool_calls": rec["tool_calls"],
                          "seconds": rec["seconds"], "cost_usd": rec["cost_usd"], "error": rec["error"]})
        dirty = touched_map(rec["touched"], arm["name"])
        log[t["trial"]] = {"arm": arm["name"], "model": model, "contaminated": dirty,
                           "touched": rec["touched"][:80]}   # kept, so a flag can be checked after the run
        _write(log_path, log)
        print("%s  %s  %d tok  %d tools  %.0fs%s" % (t["trial"], "ok" if not rec["error"] else rec["error"],
              rec["tokens"], rec["tool_calls"], rec["seconds"], ""), flush=True)
        rx = FORBID.get(arm["name"])
        hits = [x[:200] for x in rec["touched"] if (rx and rx.search(x)) or KEY_TOUCH.search(x)] if dirty else []
        return {"error": rec["error"], "flags": {"contaminated": hits or dirty},
                "sample": "answer: %s | touched: %s" % ((rec["answer"] or "")[:120], ", ".join(rec["touched"][:4]))}

    if not stop_early:
        for t in todo:
            one(t)
        return
    # CN1: one trial per arm first (the canary), stopped there if one errs or is contaminated; then the rest, stopped
    # once more than a fifth of the trials run went wrong after the first four (run 8 spent 144 sessions unchecked)
    try:
        canary.run_batch(todo, one, kind=lambda t: arm_of(t)["name"], after=4, max_rate=0.2,
                         item_id=lambda t: t["trial"], out=None)
    except canary.Stopped as e:
        raise Aborted(str(e))


# ---------------------------------------------------------------- grading, blind
def grade_answers(key, answers):
    """Grade answer records that carry a label, never an arm. A record that names its arm is refused."""
    qs = {q["id"]: q for q in key["questions"]}
    grades = {}
    for rec in answers:
        leak = [f for f in ARM_LEAK_FIELDS if f in rec]
        if leak:
            raise Refused("answer %s names its arm (%s): the grader must not see it" % (rec.get("trial"), ", ".join(leak)))
        if rec.get("label") not in LABELS:
            raise Refused("answer %s: label %r is not X or Y" % (rec.get("trial"), rec.get("label")))
        cs = checks(qs[rec["question"]], "" if rec.get("error") else rec.get("answer"))
        grades[rec["trial"]] = {"question": rec["question"], "label": rec["label"], "checks": cs,
                                "checks_ok": sum(c["ok"] for c in cs), "checks_total": len(cs),
                                "right": all(c["ok"] for c in cs)}
    return grades


def grade(out):
    pl = _read(os.path.join(out, "plan.json"))
    kp = os.path.join(ROOT, pl["key"]) if not os.path.isabs(pl["key"]) else pl["key"]
    key, sha = load_key(kp)
    if sha != pl["key_sha256"]:
        raise Refused("the key changed after the plan was drawn (%s, plan says %s): grading refused" % (sha[:12], pl["key_sha256"][:12]))
    adir = os.path.join(out, "answers")
    answers = [_read(os.path.join(adir, f)) for f in sorted(os.listdir(adir)) if f.endswith(".json")]
    g = grade_answers(key, answers)
    _write(os.path.join(out, "grades.json"), g)
    return g


# ---------------------------------------------------------------- unblinding, the table, the winner
def tabulate(seal, grades, answers, runlog=None):
    """Per arm: n, right, mean tokens, tool calls, seconds; contaminated trials counted apart."""
    arms = {}
    # a question with a contaminated trial leaves BOTH arms: the arms compare the same tasks (MAP2V: run 3 compared
    # 12 map tasks with 10 no-map ones)
    dirty = {g["question"] for tid, g in grades.items() if runlog and runlog.get(tid, {}).get("contaminated")}
    for tid, g in grades.items():
        arm = seal[g["question"]][g["label"]]
        a = answers[tid]
        s = arms.setdefault(arm, {"n": 0, "right": 0, "tokens": 0, "tool_calls": 0, "seconds": 0.0,
                                  "cost_usd": 0.0, "contaminated": 0, "checks_ok": 0, "checks_total": 0, "rows": []})
        if g["question"] in dirty:
            s["contaminated"] += bool(runlog and runlog.get(tid, {}).get("contaminated"))
            s["dropped"] = s.get("dropped", 0) + 1
            continue
        s["n"] += 1
        s["right"] += bool(g["right"])
        s["checks_ok"] += g.get("checks_ok", int(bool(g["right"])))
        s["checks_total"] += g.get("checks_total", 1)
        for k in ("tokens", "tool_calls", "seconds", "cost_usd"):
            s[k] += a.get(k) or 0
        s["rows"].append({"question": g["question"], "right": g["right"],
                          "checks": "%d/%d" % (g.get("checks_ok", 0), g.get("checks_total", 0)), "tokens": a.get("tokens"),
                          "tool_calls": a.get("tool_calls"), "seconds": a.get("seconds")})
    for s in arms.values():
        n = max(s["n"], 1)
        s["mean_tokens"] = round(s["tokens"] / n)
        s["mean_tool_calls"] = round(s["tool_calls"] / n, 1)
        s["mean_seconds"] = round(s["seconds"] / n, 1)
    return arms


def pick_winner(stats, arm_names):
    """More checks passed (share of all checks) wins; equal, at least 10% fewer mean tokens wins; else a tie."""
    a, b = (stats.get(n, {"n": 0}) for n in arm_names)
    if not a.get("n") or not b.get("n"):
        return {"winner": None, "why": "an arm has no clean trial"}

    def rate(s):
        return s.get("checks_ok", s.get("right", 0)) / float(s.get("checks_total") or s["n"])
    ra, rb = rate(a), rate(b)
    if ra != rb:
        w, l = (a, b) if ra > rb else (b, a)
        name = arm_names[0] if ra > rb else arm_names[1]
        return {"winner": name, "why": "more checks passed (%d/%d vs %d/%d)" % (
            w.get("checks_ok", w.get("right", 0)), w.get("checks_total") or w["n"],
            l.get("checks_ok", l.get("right", 0)), l.get("checks_total") or l["n"])}
    ta, tb = a["mean_tokens"], b["mean_tokens"]
    if max(ta, tb) and abs(ta - tb) / max(ta, tb) >= 0.10:
        w = arm_names[0] if ta < tb else arm_names[1]
        return {"winner": w, "why": "same checks passed, %d%% fewer tokens" % round(100 * abs(ta - tb) / max(ta, tb))}
    return {"winner": None, "why": "tie: same checks passed, tokens within 10%"}


def bar(stats):
    """The owner's bar (2026-12-01): the weakest model answers every question with the map.
    An arm meets it when every check of every answer passed, with no errored or contaminated trial."""
    return {name: bool(s.get("n")) and s.get("checks_ok") == s.get("checks_total") and not s.get("contaminated")
            for name, s in stats.items()}


def unblind(out):
    sealed = _read(os.path.join(out, "seal.json"))
    check_seal(sealed["seal"], [a["name"] for a in sealed["arms"]])
    grades = _read(os.path.join(out, "grades.json"))
    adir = os.path.join(out, "answers")
    answers = {f[:-5]: _read(os.path.join(adir, f)) for f in os.listdir(adir) if f.endswith(".json")}
    lp = os.path.join(out, "runlog.json")
    runlog = _read(lp) if os.path.exists(lp) else {}
    names = [a["name"] for a in sealed["arms"]]
    stats = tabulate(sealed["seal"], grades, answers, runlog)
    res = {"arms": names, "stats": stats, "winner": pick_winner(stats, names), "bar": bar(stats)}
    _write(os.path.join(out, "result.json"), res)
    return res


def table_md(res):
    names = res["arms"]
    st = res["stats"]
    L = ["| arm | n | checks passed | right (all checks) | mean tokens | mean tool calls | mean seconds | contaminated |",
         "|---|---|---|---|---|---|---|---|"]
    for n in names:
        s = st.get(n, {})
        L.append("| %s | %d | %d/%d | %d | %s | %s | %s | %d |" % (n, s.get("n", 0), s.get("checks_ok", 0),
                 s.get("checks_total", 0), s.get("right", 0),
                 "{:,}".format(s.get("mean_tokens", 0)), s.get("mean_tool_calls", 0), s.get("mean_seconds", 0),
                 s.get("contaminated", 0)))
    a, b = (st.get(n, {}) for n in names)
    L.append("| %s - %s | | %+d | %+d | %s | %+.1f | %+.1f | |" % (
        names[0], names[1], a.get("checks_ok", 0) - b.get("checks_ok", 0), a.get("right", 0) - b.get("right", 0),
        "{:+,}".format(a.get("mean_tokens", 0) - b.get("mean_tokens", 0)),
        a.get("mean_tool_calls", 0) - b.get("mean_tool_calls", 0), a.get("mean_seconds", 0) - b.get("mean_seconds", 0)))
    w = res["winner"]
    L.append("")
    L.append("Winner: **%s** (%s)" % (w["winner"] or "none", w["why"]))
    if res.get("bar"):
        L.append("Bar (every check of every answer): " + ", ".join(
            "%s %s" % (n, "met" if res["bar"].get(n) else "not met") for n in names))
    return "\n".join(L)


# ---------------------------------------------------------------- io
def _write(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=1, sort_keys=True)
        f.write("\n")
    os.replace(tmp, path)


def _read(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plan"); p.add_argument("dir"); p.add_argument("--key", default=DEFAULT_KEY)
    p.add_argument("--arms", default="map,nomap"); p.add_argument("--seed", type=int); p.add_argument("--only")
    r = sub.add_parser("run"); r.add_argument("dir"); r.add_argument("--model", default="haiku")
    r.add_argument("--max-turns", type=int, default=30); r.add_argument("--timeout", type=int, default=900)
    r.add_argument("--only")
    g = sub.add_parser("grade"); g.add_argument("dir")
    u = sub.add_parser("unblind"); u.add_argument("dir"); u.add_argument("--md", action="store_true")
    rf = sub.add_parser("reflag"); rf.add_argument("dir")
    a = ap.parse_args(argv)
    only = set(a.only.split(",")) if getattr(a, "only", None) else None
    try:
        if a.cmd == "plan":
            t = plan(a.dir, a.key, a.arms, a.seed, only)
            print("plan: %d trials in %s (labels X/Y, seal in seal.json: the grader never opens it)" % (len(t), a.dir))
        elif a.cmd == "run":
            run(a.dir, a.model, a.max_turns, a.timeout, only)
        elif a.cmd == "grade":
            g = grade(a.dir)
            print("graded %d answers blind: %d right" % (len(g), sum(x["right"] for x in g.values())))
        elif a.cmd == "reflag":
            print("reflagged: %d trials changed" % reflag(a.dir))
        elif a.cmd == "unblind":
            res = unblind(a.dir)
            print(table_md(res) if a.md else json.dumps(res, indent=1))
    except Refused as e:
        print("REFUSED: %s" % e)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
