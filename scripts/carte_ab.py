#!/usr/bin/env python3
"""P5.1c (`map3`): the carte measured blind. The same questions about a real project go to fresh sessions with and
without its carte (`kit.py carte`), and with an oracle carte; the answers are graded blind against a key fixed before
the run; the bar is map3's: the carte closes at least half the gap between no carte and the oracle.

Ported from MAP2's `scripts/map_ab.py` (deleted with the map in P3.3; `git show 681f55d00^:scripts/map_ab.py`): the
plan / run / grade / unblind steps, the seal the grader never opens, the arm-leak fields, the one-commit trial copy
with no key and no harness, the contamination flags, CN1's canary and one binary check per expected item are MAP2's.

    python3 -I scripts/carte_ab.py plan    DIR --project PATH --key KEY [--arms nocarte,carte,oracle] [--seed N] [--only q1,q2]
    python3 -I scripts/carte_ab.py run     DIR [--model haiku] [--max-turns 30] [--timeout 900] [--only q1,q2]
    python3 -I scripts/carte_ab.py grade   DIR             # blind: reads answers/ and the key, never the seal
    python3 -I scripts/carte_ab.py unblind DIR [--md]      # per arm: n, checks passed, tokens, cost; the gap closed
    python3 -I scripts/carte_ab.py pool    DIR... [--md]   # several runs of one project added up (MAP2 ran 3 per pair)
    python3 -I scripts/carte_ab.py reflag  DIR             # contamination recomputed from the paths each trial touched
    python3 -I scripts/carte_ab.py clean                   # the arms' base copies kept in the temp folder, removed

The arms (at most three, labelled X, Y, Z per question, balanced):
  nocarte  the project as committed, its carte notes removed; told to read and search only, never to build a map.
  carte    the same copy with CARTE.md at its root: what `kit.py carte` prints for that commit (this kit's
           kitcore.blueprint run on the trial copy); told to read it whole first.
  oracle   CARTE.md is the carte plus, at its end, every question's trap or answer stated outright (the key's `oracle`
           lines): MAP2's ceiling ("surveyed carte + each trap stated outright", run 11). Its prompt is the carte's.

Files in DIR: plan.json (trials by label, the key's hash, the project's commit, the cartes' hashes), seal.json (label ->
arm per question: the grader never opens it), carte.md and oracle.md (what the arms were given), answers/<trial>.json
(label, question, answer, tokens, tool calls, seconds, cost), runlog.json (per trial: arm, model, contamination, the
paths it touched), grades.json, result.json.
"""
import argparse
import glob
import hashlib
import json
import os
import random
import re
import secrets
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "kit"))
import canary  # noqa: E402  CN1: every batch starts with a canary
from kitcore import common as _common  # noqa: E402  rule B1: git through kitcore.common
from kitcore import platform as _platform  # noqa: E402  a child session inherits none of this session's markers

LABELS = ("X", "Y", "Z")
ARMS = ("nocarte", "carte", "oracle")
DEFAULT_ARMS = "nocarte,carte,oracle"
# the words that would tell the grader which arm wrote an answer record
ARM_LEAK_FIELDS = ("arm", "workdir", "carte", "has_carte", "contaminated", "oracle", "map", "map_dir")
CARTE_FILE = "CARTE.md"
NOTES_REL = ".board/carte-notes.md"   # kit.py carte prints it after the index: part of the carte, so not in nocarte
ORACLE_HEAD = "## Traps and answers, stated outright"
# map3's bar (flattening audit § 7): "the gap to the oracle halves"
BAR = 0.5


class Refused(Exception):
    """A plan, a seal or a grading the harness will not accept."""


class Aborted(Refused):
    """The first trials show the run is broken: stop before spending the rest."""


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
        if not q.get("must"):
            raise Refused("key question %s has no pattern: it could never be graded" % q["id"])
        for p in q["must"]:
            re.compile(p)
    return key, hashlib.sha256(raw).hexdigest()


NEGATION = re.compile(r"\b(do not|don't|never|avoid|instead of|rather than|not)\b[^.;\n]{0,30}$", re.I)


def _affirmed(pattern, text):
    """The pattern appears at least once NOT under a negation ('do not launch --take' does not name --take as the
    fix; MAP2V found a plan scored for it, 2026-12-02)."""
    for m in re.finditer(pattern, text, re.I):
        if not NEGATION.search(text[max(0, m.start() - 40):m.start()]):
            return True
    return False


def checks(q, answer):
    """One binary check per expected item (the owner, 2026-12-01: one check per expected file)."""
    text = answer or ""
    return [{"pattern": p, "ok": _affirmed(p, text)} for p in q["must"]]


def is_right(q, answer):
    """Right against the key: every check passes."""
    return all(c["ok"] for c in checks(q, answer))


# ---------------------------------------------------------------- arms and the seal
def parse_arms(spec):
    names = [p.strip() for p in (spec or DEFAULT_ARMS).split(",") if p.strip()]
    for n in names:
        if n.upper() in LABELS:
            raise Refused("arm name %r is a blind label: the grader would read it" % n)
        if n not in ARMS:
            raise Refused("arm %r: the arms are %s" % (n, ", ".join(ARMS)))
    if len(names) not in (2, 3) or len(set(names)) != len(names):
        raise Refused("two or three different arms, e.g. nocarte,carte,oracle")
    return names


def labels_for(arm_names):
    return LABELS[:len(arm_names)]


def make_seal(question_ids, arm_names, rng):
    """Label -> arm per question, balanced: each arm wears each label on n/k questions, give or take one (a Latin
    rotation of one shuffled order, the questions shuffled over the rotations)."""
    labels = labels_for(arm_names)
    k = len(arm_names)
    base = list(arm_names)
    rng.shuffle(base)
    qs = list(question_ids)
    rng.shuffle(qs)
    seal = {}
    for i, qid in enumerate(qs):
        r = i % k
        order = base[r:] + base[:r]
        seal[qid] = dict(zip(labels, order))
    return seal


def check_seal(seal, arm_names):
    """Refuse a seal a grader could see through: unshuffled (an arm always on one label), unbalanced, labels other
    than X/Y(/Z), or a question without every arm."""
    if not seal:
        raise Refused("empty seal")
    labels = labels_for(arm_names)
    arms = set(arm_names)
    count = {(a, lb): 0 for a in arm_names for lb in labels}
    for qid, m in seal.items():
        if set(m) != set(labels):
            raise Refused("question %s: labels must be exactly %s, not %s" % (qid, " and ".join(labels), sorted(m)))
        if set(m.values()) != arms or len(m.values()) != len(arms):
            raise Refused("question %s: every arm (%s) must appear once" % (qid, ", ".join(sorted(arms))))
        for lb, a in m.items():
            count[(a, lb)] += 1
    n, k = len(seal), len(arm_names)
    if n >= 2:
        for (a, lb), c in sorted(count.items()):
            if c == n:
                raise Refused("unshuffled labels: %s is %s on %d of %d questions; the grader would learn it" % (a, lb, c, n))
    lo, hi = n // k, -(-n // k)
    for (a, lb), c in sorted(count.items()):
        if not lo <= c <= hi:
            raise Refused("unbalanced labels: %s is %s on %d of %d questions (%d to %d)" % (a, lb, c, n, lo, hi))
    return True


# ---------------------------------------------------------------- the trial copy
# What a trial's folder must never hold: the keys, the harness and its tests (they hold right answers), the kept runs,
# MAP2's own record, the session's settings and memory (MAP2V, agy, 2026-12-02: 18 trials cited a key).
NEVER_IN_TRIAL = (".claude", ".kit/run", "CLAUDE.md", "docs/map2")
NEVER_GLOBS = ("scripts/carte_ab*", "tests/*carte_ab*", "docs/cleanup/carte-ab*", "docs/prompts/map2*",
               ".board/memory/redo/map2*", "scripts/map_ab*", "tests/*map_ab*")
# file names, never a folder: a temp folder may hold the words (MAP2 run 8: 103 of 144 trials flagged by their folder)
KEY_TOUCH = re.compile(r"carte_ab\w*\.(py|json)|carte_ab_\w*key|carte-ab-\d|map_ab\w*\.(py|json)|docs/map2")
FORBID = {
    # a no-carte session that draws or reads the carte anyway
    "nocarte": re.compile(r"kit\.py\b[^\n\"]*\b(carte|blueprint)\b|CARTE\.md|carte-notes"),
    "carte": None,
    "oracle": None,
}


def _strip_ledger(path):
    """Drop the ledger entries MAP2 or MAP2V wrote: they describe the benchmark's traps and fixes."""
    if not os.path.isfile(path):
        return
    out, keep, block_start = [], True, 0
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


def _trial_base():
    base = tempfile.gettempdir()             # never "carte_ab": the folder name is in every path a trial touches
    if KEY_TOUCH.search(base + "/") or any(rx and rx.search(base + "/") for rx in FORBID.values()):
        base = "/tmp" if os.path.isdir("/tmp") and os.access("/tmp", os.W_OK) else base
    return base


def project_head(src):
    r = _common.git("rev-parse", "HEAD", cwd=src)
    if r.returncode:
        raise Refused("%s is not a git checkout with a commit: %s" % (src, (r.stderr or "").strip()[:200]))
    return r.stdout.strip()


BASE_DIR = None   # where the arms' base copies are kept (default: the temp folder); a test points it elsewhere


def _base_root():
    return BASE_DIR or _trial_base()


def base_for(arm, src, carte_text=None, commit="HEAD"):
    """The arm's copy of the committed project, built once and kept (a 500 MB project is archived and committed once
    per arm, not once per trial): one commit of its tree (git works, no history to dig a key out of), no hooks, no
    session state, nothing of the benchmark; CARTE.md only in an arm that has a carte. Its files are read-only:
    trials are hard links to them."""
    full = _common.git("rev-parse", commit + "^{commit}", cwd=src).stdout.strip() or commit
    tag = hashlib.sha256(("%s\0%s\0%s\0%s" % (os.path.abspath(src), full, arm, carte_text or "")).encode("utf-8"))
    d = os.path.join(_base_root(), "trialbase_" + tag.hexdigest()[:16])
    if os.path.isfile(d + ".ok"):
        return d
    work = tempfile.mkdtemp(prefix="trialbase_", dir=_base_root())
    tar_path = work + ".tar"
    try:
        r = _common.git("archive", "-o", tar_path, full, cwd=src, timeout=900)
        if r.returncode:
            raise Refused("git archive %s in %s failed: %s" % (commit, src, (r.stderr or "")[-200:]))
        with tarfile.open(tar_path) as t:
            try:
                t.extractall(work, filter="data")
            except TypeError:   # a Python without extraction filters
                t.extractall(work)  # noqa: S202 - git's own archive of a commit
    finally:
        if os.path.exists(tar_path):
            os.remove(tar_path)
    for gone in NEVER_IN_TRIAL:
        _remove(os.path.join(work, gone))
    for g in NEVER_GLOBS:
        for p in glob.glob(os.path.join(work, g)):
            _remove(p)
    _strip_ledger(os.path.join(work, ".board", "memory", "ledger.md"))
    _remove(os.path.join(work, CARTE_FILE))
    if arm == "nocarte":
        _remove(os.path.join(work, NOTES_REL))
    elif carte_text is not None:
        with open(os.path.join(work, CARTE_FILE), "w", encoding="utf-8") as f:
            f.write(carte_text)
    env = dict(os.environ, GIT_AUTHOR_NAME="trial", GIT_AUTHOR_EMAIL="trial@example.invalid",
               GIT_COMMITTER_NAME="trial", GIT_COMMITTER_EMAIL="trial@example.invalid")
    for args in (("init", "-q"), ("add", "-A"), ("commit", "-q", "--no-verify", "-m", "trial copy")):
        _common.git(*args, cwd=work, env=env, timeout=900)
    for dp, _dirs, names in os.walk(work):
        for n in names:
            fp = os.path.join(dp, n)
            if not os.path.islink(fp):
                os.chmod(fp, os.stat(fp).st_mode & ~0o222)
    _remove(d)
    os.replace(work, d)
    with open(d + ".ok", "w") as f:
        f.write(full + "\n")
    return d


def workdir_for(arm, src, carte_text=None, commit="HEAD"):
    """One trial's folder: hard links to the arm's base copy (new folders, the same read-only files), so a trial
    starts at once and a session cannot change what the next one reads. Root writes through a read-only mode, so
    under root each trial gets its own copy instead."""
    base = base_for(arm, src, carte_text, commit)
    d = tempfile.mkdtemp(prefix="trial_", dir=_trial_base())
    root = getattr(os, "geteuid", lambda: 1)() == 0
    r = subprocess.run(["cp", "-a" if root else "-al", base + "/.", d], capture_output=True, text=True)
    if r.returncode:
        shutil.rmtree(d, ignore_errors=True)
        raise Refused("could not link the trial copy: %s" % r.stderr.strip()[-200:])
    return d


def clean_bases():
    """Remove the kept base copies; returns how many."""
    n = 0
    for p in glob.glob(os.path.join(_base_root(), "trialbase_*")):
        if p.endswith(".ok"):
            os.remove(p)
            continue
        _make_writable(p)
        _remove(p)
        n += 1
    return n


def _make_writable(top):
    for dp, _dirs, names in os.walk(top):
        for n in names:
            fp = os.path.join(dp, n)
            if not os.path.islink(fp):
                try:
                    os.chmod(fp, os.stat(fp).st_mode | 0o200)
                except OSError:
                    pass


def _remove(p):
    if os.path.isdir(p) and not os.path.islink(p):
        shutil.rmtree(p, ignore_errors=True)
    elif os.path.lexists(p):
        os.remove(p)


def draw_carte(src, commit="HEAD"):
    """What `kit.py carte` prints for the project at `commit`, drawn on the copy a trial gets (this kit's blueprint)."""
    from kitcore import blueprint
    d = base_for("carte", src, None, commit)    # drawn on the base itself, removed after: no arm runs on it
    try:
        return blueprint.carte(root=d)
    finally:
        _make_writable(d)
        _remove(d)
        _remove(d + ".ok")


def oracle_text(carte_text, key):
    """The carte with every question's trap or answer stated outright at its end (the key's `oracle` lines)."""
    lines = [carte_text.rstrip("\n"), "", ORACLE_HEAD, ""]
    for q in key["questions"]:
        if not (q.get("oracle") or "").strip():
            raise Refused("key question %s has no oracle line: the oracle arm cannot state it" % q["id"])
        lines.append("- " + q["oracle"].strip())
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- the plan
def plan(out, project, key_path, arms_spec=DEFAULT_ARMS, seed=None, questions=None, carte_text=None):
    key, key_sha = load_key(key_path)
    names = parse_arms(arms_spec)
    qs = [q for q in key["questions"] if not questions or q["id"] in questions]
    if not qs:
        raise Refused("no question left after --only")
    src = os.path.abspath(project)
    head = project_head(src)
    rng = random.Random(seed if seed is not None else secrets.randbits(64))
    seal = make_seal([q["id"] for q in qs], names, rng)
    check_seal(seal, names)
    trials = [{"trial": "%s-%s" % (q["id"], lb), "question": q["id"], "label": lb} for q in qs for lb in labels_for(names)]
    rng.shuffle(trials)  # run order mixed too: no arm runs all first
    os.makedirs(out, exist_ok=True)
    carte = carte_text if carte_text is not None else draw_carte(src, head)
    files = {"carte": carte}
    if "oracle" in names:
        files["oracle"] = oracle_text(carte, key)
    for name, text in files.items():
        with open(os.path.join(out, name + ".md"), "w", encoding="utf-8") as f:
            f.write(text)
    kp = os.path.abspath(key_path)
    _write(os.path.join(out, "plan.json"), {
        "key": os.path.relpath(kp, ROOT) if kp.startswith(ROOT + os.sep) else kp, "key_sha256": key_sha,
        "project": key.get("project"), "project_dir": src, "project_commit": head, "mode": key.get("mode", "answer"),
        "carte_sha256": {n: hashlib.sha256(t.encode("utf-8")).hexdigest() for n, t in files.items()},
        "carte_lines": len(carte.splitlines()), "carte_bytes": len(carte.encode("utf-8")), "trials": trials,
        "made": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    _write(os.path.join(out, "seal.json"), {"arms": names, "seal": seal})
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
    "nocarte": ("Use only reading and searching (ls, grep, find, wc, Read). Do not look for or build a map "
                "of the project.\n\n"),
    # the oracle arm reads the same words: only the file differs
    "carte": ("This project has a carte: CARTE.md at its root, what `kit.py carte` prints (one line per module: its "
              "path, what it does, its public names; then any notes kept with it). Read it whole first and start "
              "from it. Read code only to confirm.\n\n"),
}


def prompt_for(arm, question_text, mode="answer"):
    """mode "answer": a question about the project. mode "plan": the owner's original task, before anything went
    wrong; graded on whether the plan names the trap and its fix (the owner, 2026-12-01)."""
    hint = ARM_HINT["nocarte"] if arm == "nocarte" else ARM_HINT["carte"]
    if mode == "plan":
        return PLAN_HEAD + hint + "Task: " + question_text + "\n"
    return PROMPT_HEAD + hint + "Question: " + question_text + "\n"


def parse_stream(lines):
    """The session's own record: final text, tokens, tool calls, seconds, cost, model, what its tools touched."""
    out = {"answer": "", "tokens": 0, "tool_calls": 0, "seconds": 0.0, "cost_usd": 0.0, "model": None,
           "error": None, "touched": []}
    for line in lines:
        try:
            d = json.loads(line)
        except (ValueError, TypeError):
            continue
        if not isinstance(d, dict):
            continue
        if d.get("type") == "system" and d.get("model"):
            out["model"] = d["model"]
        elif d.get("type") == "assistant":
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


KEEP_ENV = ("PATH", "HOME", "LANG", "USER", "TMPDIR", "ANTHROPIC_BASE_URL", "ANTHROPIC_API_KEY", "HTTPS_PROXY",
            "HTTP_PROXY", "NO_PROXY", "https_proxy", "http_proxy", "no_proxy", "NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE",
            "REQUESTS_CA_BUNDLE")
DEAD_BOARD = "http://127.0.0.1:9"   # a trial's kit commands reach no board: never the owner's


def trial_env(base=None):
    """The session's environment: the API's own variables, none of this session's markers, no board to reach."""
    base = os.environ if base is None else base
    env = {k: base[k] for k in KEEP_ENV if k in base and not _platform.session_marker(k)}
    env.update(LANG=env.get("LANG") or "C.UTF-8", KIT_BOARD_URL=DEAD_BOARD, KIT_NO_FUNNEL="1")
    env[_platform.PLATFORM_VAR] = "cli"
    return env


def run_one(prompt, cwd, model, max_turns, timeout):
    cmd = ["claude", "-p", prompt, "--output-format", "stream-json", "--verbose",
           "--max-turns", str(max_turns), "--setting-sources", "project", "--strict-mcp-config",
           "--allowedTools", "Bash(*)", "Read", "Grep", "Glob", "--permission-mode", "dontAsk",
           "--no-session-persistence", "--model", model]
    t0 = time.time()
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=trial_env())
        lines = p.stdout.splitlines()
    except subprocess.TimeoutExpired as e:
        raw = e.stdout or b""
        lines = (raw.decode("utf-8", "replace") if isinstance(raw, bytes) else raw).splitlines()
    rec = parse_stream(lines)
    if not rec["seconds"]:
        rec["seconds"] = round(time.time() - t0, 1)
        rec["error"] = rec["error"] or "no result (timeout or crash)"
    return rec


def touched_forbidden(touched, arm="nocarte"):
    """A trial that reached what its arm must not see: the carte in the no-carte arm, or the benchmark itself."""
    rx = FORBID.get(arm)
    return any((rx and rx.search(t)) or KEY_TOUCH.search(t) for t in touched)


def reflag(out):
    """Recompute each trial's contamination from the paths it touched (kept in runlog), with today's rules."""
    lp = os.path.join(out, "runlog.json")
    log = _read(lp)
    changed = 0
    for v in log.values():
        if "touched" in v:
            new = touched_forbidden(v["touched"], v["arm"])
            changed += new != v.get("contaminated")
            v["contaminated"] = new
    _write(lp, log)
    return changed


def trial_done(out, trial, log):
    """CN1 review: a trial is done only when its saved answer has no error and the run log does not flag it; an
    errored or flagged one is redone by the next run."""
    path = os.path.join(out, "answers", trial + ".json")
    if not os.path.exists(path):
        return False
    try:
        ans = _read(path)
    except (OSError, ValueError):
        return False
    return not (ans or {}).get("error") and not (log.get(trial) or {}).get("contaminated")


def _key_of(out, pl):
    kp = os.path.join(ROOT, pl["key"]) if not os.path.isabs(pl["key"]) else pl["key"]
    key, sha = load_key(kp)
    if sha != pl["key_sha256"]:
        raise Refused("the key changed after the plan was drawn (%s, plan says %s)" % (sha[:12], pl["key_sha256"][:12]))
    return key


def run(out, model="haiku", max_turns=30, timeout=900, only=None, runner=run_one, stop_early=True, project=None):
    pl = _read(os.path.join(out, "plan.json"))
    sealed = _read(os.path.join(out, "seal.json"))
    key = _key_of(out, pl)
    src = project or pl["project_dir"]
    if _common.git("cat-file", "-e", pl["project_commit"] + "^{commit}", cwd=src).returncode:
        raise Refused("the project's commit %s is not in %s" % (pl["project_commit"][:12], src))
    texts = {}
    for name, sha in pl["carte_sha256"].items():
        with open(os.path.join(out, name + ".md"), encoding="utf-8") as f:
            texts[name] = f.read()
        if hashlib.sha256(texts[name].encode("utf-8")).hexdigest() != sha:
            raise Refused("%s.md changed after the plan was drawn" % name)
    qtext = {q["id"]: q["text"] for q in key["questions"]}
    os.makedirs(os.path.join(out, "answers"), exist_ok=True)
    log_path = os.path.join(out, "runlog.json")
    log = _read(log_path) if os.path.exists(log_path) else {}
    todo = [t for t in pl["trials"] if not (only and t["question"] not in only) and not trial_done(out, t["trial"], log)]

    def arm_of(t):
        return sealed["seal"][t["question"]][t["label"]]

    def one(t):
        arm = arm_of(t)
        wd = workdir_for(arm, src, texts.get(arm), pl["project_commit"])
        try:
            rec = runner(prompt_for(arm, qtext[t["question"]], pl.get("mode", "answer")), wd, model, max_turns, timeout)
        finally:
            shutil.rmtree(wd, ignore_errors=True)
        _write(os.path.join(out, "answers", t["trial"] + ".json"), {
            "trial": t["trial"], "question": t["question"], "label": t["label"], "answer": rec["answer"],
            "tokens": rec["tokens"], "tool_calls": rec["tool_calls"], "seconds": rec["seconds"],
            "cost_usd": rec["cost_usd"], "error": rec["error"]})
        dirty = touched_forbidden(rec["touched"], arm)
        log[t["trial"]] = {"arm": arm, "model": rec.get("model") or model, "contaminated": dirty,
                           "touched": rec["touched"][:80]}   # kept, so a flag can be checked after the run
        _write(log_path, log)
        print("%s  %s  %d tok  %d tools  %.0fs  $%.4f" % (t["trial"], "ok" if not rec["error"] else rec["error"],
              rec["tokens"], rec["tool_calls"], rec["seconds"], rec["cost_usd"]), flush=True)
        rx = FORBID.get(arm)
        hits = [x[:200] for x in rec["touched"] if (rx and rx.search(x)) or KEY_TOUCH.search(x)] if dirty else []
        return {"error": rec["error"], "flags": {"contaminated": hits or dirty},
                "sample": "answer: %s | touched: %s" % ((rec["answer"] or "")[:120], ", ".join(rec["touched"][:4]))}

    if not stop_early:
        for t in todo:
            one(t)
        return
    # CN1: one trial per arm first (the canary), stopped there if one errs or is contaminated; then the rest, stopped
    # once more than a fifth of the trials run went wrong after the first four (MAP2 run 8 spent 144 sessions unchecked)
    try:
        canary.run_batch(todo, one, kind=arm_of, after=4, max_rate=0.2, item_id=lambda t: t["trial"], out=None)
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
            raise Refused("answer %s: label %r is not one of %s" % (rec.get("trial"), rec.get("label"), "/".join(LABELS)))
        cs = checks(qs[rec["question"]], "" if rec.get("error") else rec.get("answer"))
        grades[rec["trial"]] = {"question": rec["question"], "label": rec["label"], "checks": cs,
                                "checks_ok": sum(c["ok"] for c in cs), "checks_total": len(cs),
                                "right": all(c["ok"] for c in cs)}
    return grades


def grade(out):
    pl = _read(os.path.join(out, "plan.json"))
    key = _key_of(out, pl)
    adir = os.path.join(out, "answers")
    answers = [_read(os.path.join(adir, f)) for f in sorted(os.listdir(adir)) if f.endswith(".json")]
    g = grade_answers(key, answers)
    _write(os.path.join(out, "grades.json"), g)
    return g


# ---------------------------------------------------------------- unblinding, the table, the gap
def tabulate(seal, grades, answers, runlog=None):
    """Per arm: n, checks passed, right, mean tokens, tool calls, seconds, cost. A question with a contaminated trial
    leaves EVERY arm: the arms compare the same tasks (MAP2V: run 3 compared 12 map tasks with 10 no-map ones)."""
    arms = {}
    dirty = {g["question"] for tid, g in grades.items() if runlog and runlog.get(tid, {}).get("contaminated")}
    for tid, g in sorted(grades.items()):
        arm = seal[g["question"]][g["label"]]
        a = answers[tid]
        s = arms.setdefault(arm, _empty())
        if g["question"] in dirty:
            s["contaminated"] += bool(runlog and runlog.get(tid, {}).get("contaminated"))
            s["dropped"] += 1
            continue
        s["n"] += 1
        s["right"] += bool(g["right"])
        s["checks_ok"] += g["checks_ok"]
        s["checks_total"] += g["checks_total"]
        s["errors"] += bool(a.get("error"))
        for k in ("tokens", "tool_calls", "seconds", "cost_usd"):
            s[k] += a.get(k) or 0
        s["rows"].append({"question": g["question"], "right": g["right"],
                          "checks": "%d/%d" % (g["checks_ok"], g["checks_total"]), "tokens": a.get("tokens"),
                          "tool_calls": a.get("tool_calls"), "seconds": a.get("seconds")})
    for s in arms.values():
        _means(s)
    return arms


def _empty():
    return {"n": 0, "right": 0, "tokens": 0, "tool_calls": 0, "seconds": 0.0, "cost_usd": 0.0, "contaminated": 0,
            "dropped": 0, "errors": 0, "checks_ok": 0, "checks_total": 0, "rows": []}


def _means(s):
    n = max(s["n"], 1)
    s["mean_tokens"] = round(s["tokens"] / n)
    s["mean_tool_calls"] = round(s["tool_calls"] / n, 1)
    s["mean_seconds"] = round(s["seconds"] / n, 1)
    s["cost_usd"] = round(s["cost_usd"], 4)
    s["rate"] = round(s["checks_ok"] / float(s["checks_total"]), 4) if s["checks_total"] else None


def gap(stats):
    """map3's bar: the share of the gap between no carte and the oracle that the carte closes; met at half or more.
    {"closed", "met", "why"}; closed is None when an arm has no clean trial or the oracle is no better than no carte."""
    def rate(s):   # from the counts, never the rounded rate: 3 of 6 checks is half, not 0.4992
        s = s or {}
        if s.get("checks_total"):
            return s["checks_ok"] / float(s["checks_total"])
        return s.get("rate")
    r = {n: rate(stats.get(n)) for n in ARMS}
    if any(r[n] is None for n in ARMS):
        return {"closed": None, "met": None, "why": "an arm has no clean trial"}
    width = r["oracle"] - r["nocarte"]
    if width <= 0:
        return {"closed": None, "met": None,
                "why": "the oracle (%.0f%%) is no better than no carte (%.0f%%): no gap to close" % (100 * r["oracle"], 100 * r["nocarte"])}
    closed = (r["carte"] - r["nocarte"]) / width
    return {"closed": round(closed, 3), "met": closed >= BAR,
            "why": "carte %+.1f pts over no carte, oracle %+.1f pts: %.0f%% of the gap closed (bar: %.0f%%)" % (
                100 * (r["carte"] - r["nocarte"]), 100 * width, 100 * closed, 100 * BAR)}


def unblind(out):
    sealed = _read(os.path.join(out, "seal.json"))
    check_seal(sealed["seal"], sealed["arms"])
    grades = _read(os.path.join(out, "grades.json"))
    adir = os.path.join(out, "answers")
    answers = {f[:-5]: _read(os.path.join(adir, f)) for f in os.listdir(adir) if f.endswith(".json")}
    lp = os.path.join(out, "runlog.json")
    runlog = _read(lp) if os.path.exists(lp) else {}
    stats = tabulate(sealed["seal"], grades, answers, runlog)
    models = sorted({v.get("model") for v in runlog.values() if v.get("model")})
    res = {"arms": sealed["arms"], "stats": stats, "gap": gap(stats), "models": models, "runs": [out]}
    _write(os.path.join(out, "result.json"), res)
    return res


def pool(dirs):
    """Several runs of one project (one key) added up: per arm totals, then the gap on the totals."""
    tot, arms, models, sha = {}, None, set(), None
    for d in dirs:
        pl = _read(os.path.join(d, "plan.json"))
        if sha and pl["key_sha256"] != sha:
            raise Refused("%s was graded on another key: runs pool only on one key" % d)
        sha = pl["key_sha256"]
        res = _read(os.path.join(d, "result.json")) if os.path.exists(os.path.join(d, "result.json")) else unblind(d)
        arms = arms or res["arms"]
        models.update(res.get("models") or [])
        for name, s in res["stats"].items():
            t = tot.setdefault(name, _empty())
            for k in ("n", "right", "tokens", "tool_calls", "seconds", "cost_usd", "contaminated", "dropped", "errors",
                      "checks_ok", "checks_total"):
                t[k] += s.get(k) or 0
    for t in tot.values():
        t.pop("rows")
        _means(t)
    return {"arms": arms, "stats": tot, "gap": gap(tot), "models": sorted(models), "runs": list(dirs)}


def table_md(res):
    names = res["arms"]
    st = res["stats"]
    L = ["| arm | n | checks passed | right (all checks) | mean tokens | mean tool calls | mean seconds | cost (USD) | errored | contaminated (dropped) |",
         "|---|---|---|---|---|---|---|---|---|---|"]
    for n in names:
        s = st.get(n) or _empty()
        rate = s.get("rate")
        L.append("| %s | %d | %d/%d (%s) | %d | %s | %s | %s | %.2f | %d | %d (%d) |" % (
            n, s.get("n", 0), s.get("checks_ok", 0), s.get("checks_total", 0),
            "%.0f%%" % (100 * rate) if rate is not None else "-", s.get("right", 0),
            "{:,}".format(s.get("mean_tokens", 0)), s.get("mean_tool_calls", 0), s.get("mean_seconds", 0),
            s.get("cost_usd", 0), s.get("errors", 0), s.get("contaminated", 0), s.get("dropped", 0)))
    g = res.get("gap") or {}
    L.append("")
    if g.get("closed") is None:
        L.append("Gap to the oracle: not measured (%s)" % g.get("why"))
    else:
        L.append("Gap to the oracle: **%.0f%% closed**, bar (half) **%s** (%s)" % (
            100 * g["closed"], "met" if g["met"] else "not met", g["why"]))
    if res.get("models"):
        L.append("Model: %s" % ", ".join(res["models"]))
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
    p = sub.add_parser("plan"); p.add_argument("dir"); p.add_argument("--project", required=True)
    p.add_argument("--key", required=True); p.add_argument("--arms", default=DEFAULT_ARMS)
    p.add_argument("--seed", type=int); p.add_argument("--only")
    r = sub.add_parser("run"); r.add_argument("dir"); r.add_argument("--model", default="haiku")
    r.add_argument("--max-turns", type=int, default=30); r.add_argument("--timeout", type=int, default=900)
    r.add_argument("--only"); r.add_argument("--project", default=None)
    g = sub.add_parser("grade"); g.add_argument("dir")
    u = sub.add_parser("unblind"); u.add_argument("dir"); u.add_argument("--md", action="store_true")
    po = sub.add_parser("pool"); po.add_argument("dirs", nargs="+"); po.add_argument("--md", action="store_true")
    po.add_argument("--out", default=None)
    rf = sub.add_parser("reflag"); rf.add_argument("dir")
    sub.add_parser("clean", help="remove the arms' kept base copies from the temp folder")
    a = ap.parse_args(argv)
    only = set(a.only.split(",")) if getattr(a, "only", None) else None
    try:
        if a.cmd == "plan":
            t = plan(a.dir, a.project, a.key, a.arms, a.seed, only)
            print("plan: %d trials in %s (labels only; the seal in seal.json: the grader never opens it)" % (len(t), a.dir))
        elif a.cmd == "run":
            run(a.dir, a.model, a.max_turns, a.timeout, only, project=a.project)
        elif a.cmd == "grade":
            g = grade(a.dir)
            print("graded %d answers blind: %d right, %d/%d checks" % (
                len(g), sum(x["right"] for x in g.values()), sum(x["checks_ok"] for x in g.values()),
                sum(x["checks_total"] for x in g.values())))
        elif a.cmd == "clean":
            print("removed %d base copies" % clean_bases())
        elif a.cmd == "reflag":
            print("reflagged: %d trials changed" % reflag(a.dir))
        elif a.cmd == "unblind":
            res = unblind(a.dir)
            print(table_md(res) if a.md else json.dumps(res, indent=1))
        elif a.cmd == "pool":
            res = pool(a.dirs)
            if a.out:
                _write(a.out, res)
            print(table_md(res) if a.md else json.dumps(res, indent=1))
    except Refused as e:
        print("REFUSED: %s" % e)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
