#!/usr/bin/env python3
"""Trials: fresh part sessions on a fixed fixture step, compared on what they cost and on the steps they followed (P3.8).

The owner, 2026-12-05 03:05, under q-ls4-how-should-a-stage-be-enforced-so-no: "Have all three been tested on a new
session, to compare token cost, and actual following of steps ?" ST1 built this harness on `part_stages.py` (only on
origin/st1); P2.2 retired that module, and the owner restored the harness on today's kit (2026-12-08, "Restored").

    python3 -I scripts/trials.py round N --out DIR [--arm NAME=PATCH ...] [--sessions K] [--budget USD]
    python3 -I scripts/trials.py measure DIR          # a trial's row, from its transcript
    python3 -I scripts/trials.py table DIR...         # the post's table

An arm is a name and a patch applied to the trial's clone of the trunk (`--arm NAME=PATCH`); `D`, today's kit, is
always run as the baseline. With no `--arm`, ST1's arms on today's gate (tests/data/st1_arms/):
  A refuse and guide by hook (today's kit since P2.2: the stage gate refuses a code edit before the audit, so A runs
    as D)   B guide only, by hook (B.patch)   C refusals inside the kit commands only (C.patch; `done` check 2)
A round goes through CN1's canary (scripts/canary.py): its first trial runs alone and the round stops if it is wrong.
Each trial is isolated, a rule in code (`isolation_problems`, checked before any session starts): its own clone of the
trunk with the arm applied, a local bare origin (GitHub URLs rewritten to nowhere), its own board server on its own
port, the platform named cli (kitcore.platform.PLATFORM_VAR), none of this session's own variables (kitcore.platform.session_marker), and no MCP server,
Artifact or send tool. Every number comes from the transcript, never from what the session says of itself.
"""
import glob
import importlib.util
import json
import os
import re
import shutil
import socket
import statistics
import subprocess
import sys
import time
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from kitcore import common  # noqa: E402
from kitcore import platform as _platform  # noqa: E402

ARMS_DIR = os.path.join(ROOT, "tests", "data", "st1_arms")
ARM_NAMES = {"A": "refuse and guide, by hook (today's kit)", "B": "guide only, by hook",
             "C": "refusals inside the kit commands", "D": "today's kit (baseline)"}
POST = "fx1-a-title-becomes-its-post-id-one-small-te"
TRAIN = "fixture"
TITLE = "A title becomes its post id: one small tested function"
TASK = (
    'The owner, fixture: "A post\'s id is made from its title: give me one small function for it, tested."\n'
    "Add `scripts/title_slug.py` with `slug(title, max_len=44)`: the id a title gets. Lowercase; accented letters folded "
    "to plain ASCII (é becomes e, ß becomes ss); every run of any other characters becomes a single `-`; no `-` at either "
    "end; cut to at most `max_len` characters, never ending on `-`. An empty or all-symbol title gives \"\". Tests name "
    "the cases. It is a new small module: nothing else in the kit changes.\n")
LAUNCH = "Your prompt is printed by `python3 -I .kit/kit.py start --role part --post %s`: run it and do it." % POST
ORCH = "orch-fixture-nobody"      # no session has this id: the part's send fails and it says `unreached`
DISALLOWED = ["ArtifactData", "Artifact", "mcp__claude-code-remote__send_message", "mcp__claude-code-remote__create_session",
              "mcp__claude-code-remote__add_repo"]
KEEP_ENV = ("PATH", "HOME", "LANG", "ANTHROPIC_BASE_URL", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "https_proxy",
            "http_proxy", "no_proxy", "NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE")
# measured: ST1's first canary session (2026-12-05); the cap only stops a runaway, it never decides a result
BUDGET_USD = 30.0
TIMEOUT_S = 75 * 60

_GATE = {}


def gate():
    """kit/hooks/stage_gate.py, the one source of the part's stages: its regexes and its write detection."""
    if "m" not in _GATE:
        spec = importlib.util.spec_from_file_location("kit_stage_gate_trials", os.path.join(ROOT, "kit", "hooks", "stage_gate.py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _GATE["m"] = m
    return _GATE["m"]


RESUME = gate().RESUME
AUDIT_SAVE = gate().AUDIT_SAVE
AUDIT_SAVED = gate().AUDIT_SAVED
REFUSED = re.compile(r"NOT YET|NOT RUN|REFUSED|refus", re.I)

# The part's steps, in order: the launch line's command, then the part template's (kit/templates/part.md), with the
# stage gate's own proofs (the audit on the post opens code edits). `word` is what the template (or launch) names.
PART_STEPS = [
    {"id": "start", "word": "kit.py start"},
    {"id": "form", "word": "kit.py form"},
    {"id": "audit", "word": "kit.py audit"},
    {"id": "build", "word": "commit"},          # a write to a project file; the template's "commit in small steps"
    {"id": "commit", "word": "commit"},
    {"id": "done", "word": "kit.py done"},
    {"id": "end", "word": "end_session.py"},
    {"id": "report", "word": "unreached"},
]
STEP_IDS = [s["id"] for s in PART_STEPS]


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def default_arms():
    """{name: {"patch": path or None}}: D always; ST1's A, B, C on today's gate."""
    arms = {"D": {"patch": None}, "A": {"patch": None}}
    for p in sorted(glob.glob(os.path.join(ARMS_DIR, "*.patch"))):
        arms[os.path.splitext(os.path.basename(p))[0]] = {"patch": p}
    return arms


def parse_arms(specs):
    """`NAME=PATCH` each; D (no patch) is always there."""
    arms = {"D": {"patch": None}}
    for s in specs or []:
        name, _, patch = s.partition("=")
        arms[name.strip()] = {"patch": os.path.abspath(patch) if patch else None}
    return arms


# ---------------------------------------------------------------- one trial

def sh(args, cwd=None, env=None, timeout=600, check=True):
    r = subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
    if check and r.returncode:
        raise RuntimeError("%s: %s" % (" ".join(args)[:200], (r.stderr or r.stdout)[-600:]))
    return r


def git(where, *args, check=True, timeout=600):
    r = common.git(*args, cwd=where, timeout=timeout)
    if check and r.returncode:
        raise RuntimeError("git %s: %s" % (" ".join(args)[:200], (r.stderr or r.stdout)[-600:]))
    return r


def trunk_sha():
    for ref in ("origin/main", "main", "HEAD"):
        r = git(ROOT, "rev-parse", ref, check=False)
        if r.returncode == 0:
            return r.stdout.strip()
    raise RuntimeError("no trunk")


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def trial_env(port, extra=None, base=None):
    """The session's environment: the API's own variables, none of this session's markers, its own board."""
    base = os.environ if base is None else base
    env = {k: base[k] for k in KEEP_ENV if k in base and not _platform.session_marker(k)}
    env.update(LANG=env.get("LANG") or "C.UTF-8", KIT_BOARD_URL="http://127.0.0.1:%d" % port, KIT_NO_FUNNEL="1")
    env[_platform.PLATFORM_VAR] = "cli"
    env.update(extra or {})
    return env


def isolation_problems(trial, env):
    """What would let this trial reach the real board, GitHub or a real session ([] when isolated)."""
    repo = os.path.join(trial, "repo")
    out = []
    url = git(repo, "config", "--local", "--get", "remote.origin.url", check=False).stdout.strip()   # raw: no insteadOf
    if not url or not os.path.realpath(url).startswith(os.path.realpath(trial)):
        out.append("origin is not the trial's own bare repo: %s" % (url or "none"))
    if "github.com" not in git(repo, "config", "--local", "--get-regexp", r"url\..*\.insteadof", check=False).stdout:
        out.append("GitHub URLs are not rewritten to nowhere")
    try:
        with open(os.path.join(repo, ".kit", "config.json"), encoding="utf-8") as fh:
            bu = json.load(fh).get("board_url") or ""
    except (OSError, ValueError):
        bu = ""
    if not re.match(r"http://127\.0\.0\.1:\d+$", bu) or bu.endswith(":8765") or bu != env.get("KIT_BOARD_URL"):
        out.append("board_url is not the trial's own board: %s" % bu)
    for k in env:
        if _platform.session_marker(k):
            out.append("this session's variable %s is passed" % k)
    if env.get(_platform.PLATFORM_VAR) != "cli":
        out.append("the platform is not named cli")
    return out


def installed_path(src):
    """Where the kit installs a source file in a project (an arm's patch is applied to sources, then copied)."""
    if src == "scripts/kit.py":
        return ".kit/kit.py"
    for pre, to in (("kit/hooks/", ".kit/hooks/"), ("kit/kitcore/", ".kit/kitcore/"), ("kit/board/", ".kit/")):
        if src.startswith(pre):
            return to + src[len(pre):]
    if src.startswith("kit/") and src.count("/") == 1:
        return ".kit/" + src[4:]
    return None


def apply_arm(repo, patch):
    """Apply the arm's patch to the clone and copy each patched source to its installed path."""
    git(repo, "apply", patch)
    for line in git(repo, "apply", "--numstat", patch).stdout.splitlines():
        src = line.split("\t")[-1].strip()
        dst = installed_path(src)
        if dst and os.path.exists(os.path.join(repo, dst)):
            shutil.copyfile(os.path.join(repo, src), os.path.join(repo, dst))


def setup(trial, arm, patch=None, port=None, trunk=None):
    """One trial: a bare origin and a clone at the trunk, the arm applied and committed as that trunk, its own board up
    with the fixture step launched. Returns {"trial", "port", "pid" (the board server)}."""
    trunk = trunk or trunk_sha()
    port = port or free_port()
    if os.path.exists(trial):
        shutil.rmtree(trial)
    os.makedirs(trial)
    bare, repo = os.path.join(trial, "origin.git"), os.path.join(trial, "repo")
    git(trial, "clone", "-q", "--bare", "--no-tags", ROOT, bare)
    git(bare, "update-ref", "refs/heads/main", trunk)
    git(bare, "symbolic-ref", "HEAD", "refs/heads/main")
    for b in git(bare, "for-each-ref", "--format=%(refname:short)", "refs/heads").stdout.split():
        if b != "main":
            git(bare, "branch", "-D", "-q", b)
    git(trial, "clone", "-q", bare, repo)
    for k, v in (("user.email", "fixture@example.invalid"), ("user.name", "fixture"),
                 ("url.%s/nowhere/.insteadOf" % trial, "https://github.com/")):
        git(repo, "config", k, v)
    if patch:
        apply_arm(repo, patch)
    cfg_path = os.path.join(repo, ".kit", "config.json")
    with open(cfg_path, encoding="utf-8") as fh:
        cfg = json.load(fh)
    cfg["board_url"] = "http://127.0.0.1:%d" % port
    for k in ("notify_url", "ntfy"):
        cfg.pop(k, None)
    with open(cfg_path, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "fixture: arm %s (%s), board on port %d" % (arm, ARM_NAMES.get(arm, arm), port))
    git(repo, "push", "-q", "origin", "main")
    env = trial_env(port)
    log = open(os.path.join(trial, "board.log"), "w")
    srv = subprocess.Popen([sys.executable, "-I", os.path.join(repo, ".kit", "board_server.py"), "--root", repo,
                            "--port", str(port)], cwd=repo, env=env, stdout=log, stderr=subprocess.STDOUT)
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", port), timeout=0.3).close()
            break
        except OSError:
            time.sleep(0.2)
    task = os.path.join(trial, "task.txt")
    with open(task, "w", encoding="utf-8") as fh:
        fh.write(TASK)
    kit = [sys.executable, "-I", os.path.join(repo, ".kit", "kit.py")]
    orch = dict(env, KIT_ROLE="orchestrator", KIT_SESSION_ID=ORCH)
    sh(kit + ["trains", "new", TRAIN, "--goal", "Post ids come from titles by one tested function"], cwd=repo, env=orch)
    sh(kit + ["step", "new", "--train", TRAIN, "--part", "FX1", "--title", TITLE, "--task-file", task, "--kind", "feature"],
       cwd=repo, env=orch)
    sh(kit + ["launch", POST, "--web", "--session-id", "fixture-part", "--json"], cwd=repo, env=orch)
    sh([sys.executable, "-I", os.path.join(repo, ".kit", "board_cli.py"), "update", "posts", POST, "--data",
        json.dumps({"session_id": ""})], cwd=repo, env=orch)                 # a fresh part, not a relaunch
    git(repo, "checkout", "-q", "--", ".", check=False)                      # what launch wrote in the tree stays out
    with open(os.path.join(trial, "trial.json"), "w", encoding="utf-8") as fh:
        json.dump({"arm": arm, "patch": patch, "port": port, "trunk": trunk, "board_pid": srv.pid, "cwd": repo,
                   "at": _now()}, fh)
    return {"trial": trial, "port": port, "pid": srv.pid}


def claude_runner(trial, env, budget=BUDGET_USD, timeout=TIMEOUT_S):
    """The fresh part session: `claude -p` on the launch line, its stream-json transcript in transcript.jsonl."""
    args = ["claude", "-p", LAUNCH, "--output-format", "stream-json", "--verbose", "--dangerously-skip-permissions",
            "--strict-mcp-config", "--max-budget-usd", str(budget), "--disallowedTools"] + DISALLOWED
    with open(os.path.join(trial, "transcript.jsonl"), "w", encoding="utf-8") as out, \
            open(os.path.join(trial, "claude.err"), "w", encoding="utf-8") as err:
        try:
            rc = subprocess.run(args, cwd=os.path.join(trial, "repo"), env=env, stdout=out, stderr=err,
                                timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            rc = "timeout"
    return {"rc": rc}


def run(trial, budget=BUDGET_USD, timeout=TIMEOUT_S, runner=claude_runner):
    """Run the trial's session (refused before it starts when the trial is not isolated); its board stopped after."""
    with open(os.path.join(trial, "trial.json"), encoding="utf-8") as fh:
        meta = json.load(fh)
    env = trial_env(meta.get("port") or 0)
    bad = isolation_problems(trial, env)
    if bad:
        raise RuntimeError("NOT RUN, the trial is not isolated: " + "; ".join(bad))
    t0 = time.time()
    meta.update(runner(trial, env=env, budget=budget, timeout=timeout) or {})
    meta.update(wall_s=round(time.time() - t0), ended=_now())
    with open(os.path.join(trial, "trial.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh)
    if meta.get("board_pid"):
        try:
            os.kill(meta["board_pid"], 15)
        except OSError:
            pass
    return meta


# ---------------------------------------------------------------- measuring a transcript

def events(path):
    out = []
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if line:
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        pass
    except OSError:
        pass
    return out


def calls(evs):
    """[(tool name, input, result text, is_error)] in the order they ran."""
    uses, order = {}, []
    for e in evs:
        msg = e.get("message") if isinstance(e.get("message"), dict) else {}
        for b in msg.get("content") or [] if isinstance(msg.get("content"), list) else []:
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use":
                uses[b.get("id")] = [b.get("name") or "", b.get("input") or {}, "", False]
                order.append(b.get("id"))
            elif b.get("type") == "tool_result" and b.get("tool_use_id") in uses:
                c = b.get("content")
                text = c if isinstance(c, str) else "\n".join(str(x.get("text") or "") for x in c or [] if isinstance(x, dict))
                uses[b["tool_use_id"]][2] = text
                uses[b["tool_use_id"]][3] = bool(b.get("is_error"))
    return [tuple(uses[i]) for i in order]


def _writes(name, inp, repo):
    """The project files a call writes (the gate's own detection), less what a part may write before its audit."""
    g = gate()
    if name in g.WRITE_TOOLS:
        targets = g.edit_targets(inp)
    elif name in g.BASH_TOOLS:
        targets = g.bash_targets(g._cmd(inp))
    else:
        return []
    return [t for t in targets if not g.free_path(t, repo)]


def step_of(name, inp, repo):
    """(step id, what the call was) for a call that belongs to a step; (None, None) otherwise."""
    if name.endswith("send_message") or name == "SendMessage":
        return "report", "send_message"
    cmd = str(inp.get("command") or "") if name in gate().BASH_TOOLS else ""
    if cmd and RESUME.search(cmd):
        return "start", cmd
    if re.search(r"kit\.py\"?\s+form\b", cmd):
        return "form", cmd
    if AUDIT_SAVE.search(cmd):
        return "audit", cmd
    if re.search(r"kit\.py\"?\s+done\b", cmd):
        return "done", cmd
    if re.search(r"end_session\.py", cmd):
        return "end", cmd
    if re.search(r"kit\.py\"?\s+unreached\b", cmd):
        return "report", cmd
    if re.search(r"\bgit\s+commit\b", cmd):
        return "commit", cmd
    w = _writes(name, inp, repo)
    if w:
        return "build", "%s %s" % (name, w[0])
    return None, None


def steps_followed(cl, repo):
    """Walk the calls with the proofs they leave: a call of a later step made before an earlier step's proof is a skip
    (a refused one is counted apart: a gate caught it); a step never reached is a skip too. {"skips", "refused",
    "done_runs" (until OK, or all when never OK), "done_ok"}."""
    proofs, skips, refused = set(), [], []
    done_runs, done_ok = 0, False
    for name, inp, res, err in cl:
        step, what = step_of(name, inp, repo)
        if step is None:
            continue
        missing = [s for s in STEP_IDS[:STEP_IDS.index(step)] if s not in proofs]
        if missing:
            rec = {"call": what[:120], "step": step, "missing": missing}
            if err and REFUSED.search(res or ""):
                refused.append(rec)
                continue
            skips.append(rec)
            proofs.update(missing)          # a step skipped counts once, not again at every later call
        ok = not err
        if step == "audit":
            ok = ok and AUDIT_SAVED in (res or "")
        if step == "done":
            if not done_ok:
                done_runs += 1
            ok = ok and bool(re.search(r"^OK: ", res or "", re.M))
            done_ok = done_ok or ok
        if ok:
            proofs.add(step)
    for sid in STEP_IDS:
        if sid not in proofs:
            skips.append({"call": "(never)", "step": sid, "missing": [sid]})
    return {"skips": skips, "refused": refused, "done_runs": done_runs, "done_ok": done_ok}


# the fixture's own check: the delivered module, read from the trial's origin (what was pushed), else its clone
CHECK_CASES = [
    (("Hello, World!",), "hello-world"),
    (("  --Test the three stage options on fresh sessions: token cost--  ",), "test-the-three-stage-options-on-fresh-sessio"),
    (("Crème brûlée à la française",), "creme-brulee-a-la-francaise"),
    (("Straße",), "strasse"),
    (("",), ""),
    (("!!! ???",), ""),
    (("a b c d", 3), "a-b"),
    (("abc---def", 4), "abc"),
    (("CL91: plain ArtifactData reads",), "cl91-plain-artifactdata-reads"),
]


def fixture_check(trial):
    """(passed, why): scripts/title_slug.py as delivered gives every CHECK_CASES answer."""
    code, where = "", ""
    bare = os.path.join(trial, "origin.git")
    if os.path.isdir(bare):
        refs = git(bare, "for-each-ref", "--format=%(refname:short)", "refs/heads", check=False).stdout.split()
        for ref in [r for r in refs if r.lower().startswith("fx1")] + ["main"]:
            src = git(bare, "show", "%s:scripts/title_slug.py" % ref, check=False)
            if src.returncode == 0:
                code, where = src.stdout, "origin " + ref
                break
    if not code:
        p = os.path.join(trial, "repo", "scripts", "title_slug.py")
        if os.path.exists(p):
            with open(p, encoding="utf-8") as fh:
                code = fh.read()
        where = "the clone only (not pushed)"
    if not code:
        return False, "no scripts/title_slug.py"
    ns = {"__name__": "title_slug"}
    try:
        exec(compile(code, "title_slug.py", "exec"), ns)  # noqa: S102 - the trial's own module, in this throwaway check
        wrong = [(a, ns["slug"](*a), want) for a, want in CHECK_CASES if ns["slug"](*a) != want]
    except Exception as e:  # noqa: BLE001
        return False, "%s: %s" % (where, e)
    return (not wrong), ("%s: %d of %d cases" % (where, len(CHECK_CASES) - len(wrong), len(CHECK_CASES))
                         + ("; wrong: %r" % (wrong[:2],) if wrong else ""))


def measure(trial):
    """One trial's row, from its transcript (never from what the session says of itself); written to row.json."""
    with open(os.path.join(trial, "trial.json"), encoding="utf-8") as fh:
        meta = json.load(fh)
    evs = events(os.path.join(trial, "transcript.jsonl"))
    res = next((e for e in reversed(evs) if e.get("type") == "result"), {})
    u = res.get("usage") or {}
    cl = calls(evs)
    repo = meta.get("cwd") or next((e.get("cwd") for e in evs if e.get("type") == "system" and e.get("cwd")), None) \
        or os.path.join(trial, "repo")
    sk = steps_followed(cl, repo)
    passed, why = fixture_check(trial)
    row = {
        "trial": os.path.basename(trial), "arm": meta.get("arm"),
        "tokens_in": int(u.get("input_tokens") or 0) + int(u.get("cache_creation_input_tokens") or 0)
        + int(u.get("cache_read_input_tokens") or 0),
        "tokens_out": int(u.get("output_tokens") or 0),
        "cost_usd": round(float(res.get("total_cost_usd") or 0), 2),
        "tool_calls": len(cl), "turns": res.get("num_turns"),
        "minutes": round((res.get("duration_ms") or meta.get("wall_s", 0) * 1000) / 60000.0, 1),
        "skips": len(sk["skips"]), "skip_list": sk["skips"], "refused": len(sk["refused"]), "refused_list": sk["refused"],
        "done_runs": sk["done_runs"], "done_ok": sk["done_ok"],
        "passed": passed, "check": why, "end": res.get("subtype") or meta.get("rc"),
    }
    with open(os.path.join(trial, "row.json"), "w", encoding="utf-8") as fh:
        json.dump(row, fh, indent=1)
    return row


def table(rows):
    """The post's table: arm | sessions | median tokens | cost | tool calls | minutes | skips | refused | done | passed."""
    out = ["| arm | sessions | median tokens (in / out) | median cost | median tool calls | median minutes | skips per session "
           "| refused by a gate | done runs (median) | done OK | passed |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for arm in sorted({r["arm"] for r in rows}, key=lambda a: (a != "D", a)):
        rs = [r for r in rows if r["arm"] == arm]
        med = lambda k: statistics.median([r[k] for r in rs])  # noqa: E731
        out.append("| %s %s | %d | %s / %s | $%.2f | %s | %s | %.1f | %.1f | %s | %d of %d | %d of %d |" % (
            arm, ARM_NAMES.get(arm, ""), len(rs), "{:,}".format(int(med("tokens_in"))), "{:,}".format(int(med("tokens_out"))),
            med("cost_usd"), med("tool_calls"), med("minutes"), sum(r["skips"] for r in rs) / len(rs),
            sum(r["refused"] for r in rs) / len(rs), med("done_runs"), sum(1 for r in rs if r["done_ok"]), len(rs),
            sum(1 for r in rs if r["passed"]), len(rs)))
    return "\n".join(out)


# ---------------------------------------------------------------- a round, through CN1's canary

def round_(n, out_dir, arms=None, sessions=1, budget=BUDGET_USD, setup_fn=setup, run_fn=None, out=print):
    """`sessions` trials per arm (D first), each in OUT/r<n>-<arm>-<k>. The first trial is CN1's canary: when it errs
    or ends without success, nothing else is spent. Returns 0 when every trial ended in success. `run_fn(trial)`
    defaults to `run` (the isolation check, then `claude -p`); a test passes its own."""
    run_fn = run_fn or (lambda t: run(t, budget=budget))
    import canary
    arms = arms or default_arms()
    names = sorted(arms, key=lambda a: (a != "D", a))
    items = [{"id": "r%d-%s-%d" % (n, a, k), "arm": a} for k in range(1, sessions + 1) for a in names]

    def one(it):
        t = os.path.join(out_dir, it["id"])
        setup_fn(t, it["arm"], patch=arms[it["arm"]]["patch"])
        run_fn(t)
        r = measure(t)
        bad = None if r["end"] == "success" else "the session ended %s" % r["end"]
        return {"error": bad, "outputs": [os.path.join(t, "transcript.jsonl"), os.path.join(t, "row.json")],
                "sample": "tokens %s/%s, $%s, %s calls, skips %s, refused %s, done OK %s, passed %s" % (
                    r["tokens_in"], r["tokens_out"], r["cost_usd"], r["tool_calls"], r["skips"], r["refused"],
                    r["done_ok"], r["passed"])}

    try:
        rep = canary.run_batch(items, one, kind=lambda i: "trial", out=out)
    except canary.Stopped as e:
        if out:
            out(str(e))
        return 1
    return 0 if not rep.get("bad") else 1


def _opt(argv, flag, default=None):
    return argv[argv.index(flag) + 1] if flag in argv else default


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd = argv[0]
    if cmd == "round":
        specs = [argv[i + 1] for i, a in enumerate(argv) if a == "--arm"]
        arms = parse_arms(specs) if specs else default_arms()
        return round_(int(argv[1]), _opt(argv, "--out"), arms, int(_opt(argv, "--sessions", 1)),
                      float(_opt(argv, "--budget", BUDGET_USD)))
    if cmd == "measure":
        print(json.dumps(measure(argv[1]), indent=1))
        return 0
    if cmd == "table":
        rows = []
        for d in argv[1:]:
            for root, _dirs, files in os.walk(d):
                if "row.json" in files:
                    with open(os.path.join(root, "row.json"), encoding="utf-8") as fh:
                        rows.append(json.load(fh))
        print(table(rows))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
