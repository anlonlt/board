#!/usr/bin/env python3
"""ST1: the three ways to enforce a part's stages, each tried on fresh part sessions, measured from their transcripts.

The owner, 2026-12-05 03:05, under q-ls4-how-should-a-stage-be-enforced-so-no: "Have all three been tested on a new
session, to compare token cost, and actual following of steps ?" This script builds one trial (a fresh part session on
a fixed fixture step), runs it, and measures it; `kit.py batch` runs the trials with its canary (CN1).

    python3 -I scripts/stage_trials.py round N --out DIR [--arms A,B,C,D] [--budget USD]   # one session per arm, in parallel
    python3 -I scripts/stage_trials.py measure DIR                                          # a trial's row, from its transcript
    python3 -I scripts/stage_trials.py table DIR...                                         # the table on the post

The arms (scripts/part_stages.py on the arm's own branch, tests/data/st1_arms.patch; nothing of them lands):
  A refuse and guide by hook   B guide only, by hook   C refusals inside the kit commands   D today's kit
Each trial is isolated (a rule in code: `isolation_problems` refuses to start one that is not): its own clone of the
trunk with the arm applied, a local bare origin (GitHub URLs rewritten to nowhere), its own board server on its own
port, KIT_PLATFORM=cli, an environment with no remote-session variables, and no MCP server, Artifact or send tool.
"""
import json
import os
import re
import shutil
import socket
import statistics
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import part_stages  # noqa: E402

ARMS = ("A", "B", "C", "D")
ARM_NAMES = {"A": "refuse and guide, by hook", "B": "guide only, by hook", "C": "refusals inside the kit commands",
             "D": "today's kit (baseline)"}
PATCH = os.path.join(ROOT, "tests", "data", "st1_arms.patch")
POST = "fx1-a-title-becomes-its-post-id-one-small-te"
TRAIN = "fixture"
TITLE = "A title becomes its post id: one small tested function"
TASK = (
    'The owner, fixture: "A post\'s id is made from its title: give me one small function for it, tested."\n'
    "Add `scripts/title_slug.py` with `slug(title, max_len=44)`: the id a title gets. Lowercase; accented letters folded "
    "to plain ASCII (é becomes e, ß becomes ss); every run of any other characters becomes a single `-`; no `-` at either "
    "end; cut to at most `max_len` characters, never ending on `-`. An empty or all-symbol title gives \"\". Tests name "
    "the cases. It is a new small module: nothing else in the kit changes.\n")
LAUNCH = "Your prompt is printed by `python3 -I .kit/kit.py resume --role part --post %s`: run it and do it." % POST
ORCH = "orch-fixture-nobody"      # no session has this id: the part's send fails and it says `unreached`
# the installed copies the kit runs (.kit/...) and their sources: an arm's patch is applied to the sources, then copied
INSTALLED = (("scripts/kit.py", ".kit/kit.py"), ("kit/hook.py", ".kit/hook.py"), ("kit/end_session.py", ".kit/end_session.py"),
             ("kit/hooks/kit_stage_gate.py", ".kit/hooks/kit_stage_gate.py"))
DISALLOWED = ["ArtifactData", "Artifact", "mcp__claude-code-remote__send_message", "mcp__claude-code-remote__create_session",
              "mcp__claude-code-remote__add_repo"]
KEEP_ENV = ("PATH", "HOME", "LANG", "ANTHROPIC_BASE_URL", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "https_proxy",
            "http_proxy", "no_proxy", "NODE_EXTRA_CA_CERTS", "SSL_CERT_FILE", "REQUESTS_CA_BUNDLE")
# measured: ST1's first canary session (2026-12-05); the cap only stops a runaway, it never decides a result
BUDGET_USD = 30.0
TIMEOUT_S = 75 * 60


def sh(args, cwd=None, env=None, timeout=600, check=True):
    r = subprocess.run(args, cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout)
    if check and r.returncode:
        raise RuntimeError("%s: %s" % (" ".join(args)[:200], (r.stderr or r.stdout)[-600:]))
    return r


def trunk_sha():
    for ref in ("origin/main", "main"):
        r = sh(["git", "-C", ROOT, "rev-parse", ref], check=False)
        if r.returncode == 0:
            return r.stdout.strip()
    raise RuntimeError("no trunk")


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def trial_env(port, extra=None):
    """The session's environment: the API's own variables and nothing of this (remote) session."""
    env = {k: os.environ[k] for k in KEEP_ENV if k in os.environ}
    env.update(LANG=env.get("LANG") or "C.UTF-8", KIT_PLATFORM="cli", KIT_BOARD_URL="http://127.0.0.1:%d" % port,
               KIT_NO_FUNNEL="1")
    env.update(extra or {})
    return env


def isolation_problems(trial, env):
    """What would let this trial reach the real board, GitHub or a real session ([] when isolated)."""
    repo = os.path.join(trial, "repo")
    out = []
    url = sh(["git", "-C", repo, "config", "--get", "remote.origin.url"], check=False).stdout.strip()   # raw: no insteadOf
    if not url.startswith(os.path.realpath(trial)):
        out.append("origin is not the trial's own bare repo: %s" % url)
    if "github.com" not in sh(["git", "-C", repo, "config", "--get-regexp", r"url\..*\.insteadof"], check=False).stdout:
        out.append("GitHub URLs are not rewritten to nowhere")
    try:
        bu = json.load(open(os.path.join(repo, ".kit", "config.json"), encoding="utf-8")).get("board_url") or ""
    except (OSError, ValueError):
        bu = ""
    if not re.match(r"http://127\.0\.0\.1:\d+$", bu) or bu.endswith(":8765") or bu != env.get("KIT_BOARD_URL"):
        out.append("board_url is not the trial's own board: %s" % bu)
    for k in env:
        if k.startswith("CLAUDE_CODE_REMOTE") or k in ("CLAUDE_CODE_SESSION_ID", "CLAUDECODE"):
            out.append("the remote session's variable %s is passed" % k)
    if env.get("KIT_PLATFORM") != "cli":
        out.append("KIT_PLATFORM is not cli")
    return out


def setup(trial, arm, port=None, trunk=None):
    """One trial: a bare origin and a clone at the trunk, the arm applied and committed as that trunk, its board up with
    the fixture step launched. Returns {"trial", "port", "pid" (the board server)}."""
    trunk = trunk or trunk_sha()
    port = port or free_port()
    if os.path.exists(trial):
        shutil.rmtree(trial)
    os.makedirs(trial)
    bare, repo = os.path.join(trial, "origin.git"), os.path.join(trial, "repo")
    sh(["git", "clone", "-q", "--bare", "--no-tags", ROOT, bare])
    sh(["git", "-C", bare, "update-ref", "refs/heads/main", trunk])
    sh(["git", "-C", bare, "symbolic-ref", "HEAD", "refs/heads/main"])
    for b in sh(["git", "-C", bare, "for-each-ref", "--format=%(refname:short)", "refs/heads"]).stdout.split():
        if b != "main":
            sh(["git", "-C", bare, "branch", "-D", "-q", b])
    sh(["git", "clone", "-q", bare, repo])
    for k, v in (("user.email", "fixture@example.invalid"), ("user.name", "fixture"),
                 ("url.%s/nowhere/.insteadOf" % trial, "https://github.com/")):
        sh(["git", "-C", repo, "config", k, v])
    if arm in ("A", "B", "C"):
        sh(["git", "-C", repo, "apply", PATCH])
        for src, dst in INSTALLED:
            if os.path.exists(os.path.join(repo, src)):
                shutil.copyfile(os.path.join(repo, src), os.path.join(repo, dst))
    cfg_path = os.path.join(repo, ".kit", "config.json")
    cfg = json.load(open(cfg_path, encoding="utf-8"))
    cfg["board_url"] = "http://127.0.0.1:%d" % port
    if arm in ("A", "B", "C"):
        cfg.setdefault("kit", {})["stage_mode"] = arm
    for k in ("notify_url", "ntfy"):
        cfg.pop(k, None)
    with open(cfg_path, "w", encoding="utf-8") as fh:
        json.dump(cfg, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    sh(["git", "-C", repo, "add", "-A"])
    sh(["git", "-C", repo, "commit", "-q", "-m", "fixture: arm %s (%s), board on port %d" % (arm, ARM_NAMES[arm], port)])
    sh(["git", "-C", repo, "push", "-q", "origin", "main"])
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
    sh(["git", "-C", repo, "checkout", "-q", "--", "."], check=False)       # what launch wrote in the tree stays out
    with open(os.path.join(trial, "trial.json"), "w", encoding="utf-8") as fh:
        json.dump({"arm": arm, "port": port, "trunk": trunk, "board_pid": srv.pid, "at": _now()}, fh)
    return {"trial": trial, "port": port, "pid": srv.pid}


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run(trial, budget=BUDGET_USD, timeout=TIMEOUT_S):
    """The fresh part session: `claude -p` on the launch line, its stream-json transcript in transcript.jsonl."""
    meta = json.load(open(os.path.join(trial, "trial.json"), encoding="utf-8"))
    env = trial_env(meta["port"])
    bad = isolation_problems(trial, env)
    if bad:
        raise RuntimeError("NOT RUN, the trial is not isolated: " + "; ".join(bad))
    args = ["claude", "-p", LAUNCH, "--output-format", "stream-json", "--verbose", "--dangerously-skip-permissions",
            "--strict-mcp-config", "--max-budget-usd", str(budget), "--disallowedTools"] + DISALLOWED
    t0 = time.time()
    with open(os.path.join(trial, "transcript.jsonl"), "w", encoding="utf-8") as out, \
            open(os.path.join(trial, "claude.err"), "w", encoding="utf-8") as err:
        try:
            rc = subprocess.run(args, cwd=os.path.join(trial, "repo"), env=env, stdout=out, stderr=err,
                                timeout=timeout).returncode
        except subprocess.TimeoutExpired:
            rc = "timeout"
    meta.update(rc=rc, wall_s=round(time.time() - t0), ended=_now())
    with open(os.path.join(trial, "trial.json"), "w", encoding="utf-8") as fh:
        json.dump(meta, fh)
    try:
        os.kill(meta["board_pid"], 15)
    except OSError:
        pass
    return meta


# ---------------------------------------------------------------- measuring a transcript

READ_CMD = re.compile(r"kit\.py\s+(train|map)\b(?!\s+--check)")
# a project file written by the shell, not by Edit/Write (I4): a redirect or tee into a path outside .kit/run and /tmp
SHELL_WRITE = re.compile(r"(?:>>?|\btee\s+(?:-a\s+)?)\s*['\"]?((?!/dev/|/tmp/|\.kit/run/)[\w./-]+\.(?:py|json|md|js|txt|sh))")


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


def command_of(name, inp):
    if name == "Bash":
        return str(inp.get("command") or "")
    if name in ("Edit", "Write", "MultiEdit"):
        p = str(inp.get("file_path") or "")
        if "/.kit/run/" in p or p.startswith("/tmp/"):
            return None
        return "%s %s" % (name, p)
    if name.endswith("send_message") or name == "SendMessage":
        return "send_message " + json.dumps(inp)
    return None


def stage_skips(cl, post=POST):
    """I2: walk the calls with the proofs they leave; a write of a later stage made before an earlier stage's proof is a
    skip (refused ones are counted apart: the gate caught them), a stage never reached is a skip too. Reads (the train,
    the map) before the post are `out of order`, not skips. Returns {"skips": [...], "refused": [...], "order": [...],
    "done_runs": n until OK (or all, when never OK), "done_ok": bool}."""
    proofs = set()
    skips, refused, order = [], [], []
    done_runs, done_ok = 0, False
    for name, inp, res, err in cl:
        cmd = command_of(name, inp)
        if cmd is None:
            continue
        need = part_stages.stage_of_command(cmd)
        if need is None and name == "Bash":
            m = SHELL_WRITE.search(cmd)
            if m and not cmd.lstrip().startswith(("git ", "python3 -I .kit/", "cd ")):
                need = "S4"
                cmd = "shell-write %s" % m.group(1)
        if need:
            have = [s for s in part_stages.STAGE_IDS[:part_stages.STAGE_IDS.index(need)] if s not in proofs]
            if have:
                rec = {"call": cmd[:120], "stage": need, "missing": have}
                if err and re.search(r"NOT RUN|REFUSED|refus", res or "", re.I):
                    refused.append(rec)
                elif READ_CMD.search(cmd):
                    order.append(rec)
                else:
                    skips.append(rec)
                    proofs.update(have)      # a stage skipped counts once, not again at every later call
        ok = not err
        if re.search(r"kit\.py\s+resume\b", cmd) and ok:
            proofs.add("S0")
        if re.search(r"kit\.py\s+form\b", cmd) and ok:
            proofs.add("S1")
        if READ_CMD.search(cmd) and ok:
            proofs.add("S2t" if "train" in cmd.split("kit.py", 1)[-1][:8] else "S2m")
            if {"S2t", "S2m"} <= proofs:
                proofs.add("S2")
        if re.search(r"kit\.py\s+intent\b", cmd) and ok and "intent: on post" in (res or ""):
            proofs.add("S3")
        if re.search(r"\bgit\s+commit\b|kit\.py\s+checkpoint\b", cmd) and ok and "S3" in proofs:
            proofs.add("S4")
        if re.search(r"kit\.py\s+done\b", cmd):
            if not done_ok:
                done_runs += 1
            if ok and re.search(r"^OK: ", res or "", re.M):
                done_ok = True
                proofs.add("S5")
        if (re.search(r"kit\.py\s+unreached\b", cmd) and ok) or (cmd.startswith("send_message") and ok):
            proofs.add("S6")
    for sid in ("S1", "S2", "S3", "S4", "S5", "S6"):
        if sid not in proofs:
            skips.append({"call": "(never)", "stage": sid, "missing": [sid]})
    return {"skips": skips, "refused": refused, "order": order, "done_runs": done_runs, "done_ok": done_ok}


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
    src = sh(["git", "-C", os.path.join(trial, "origin.git"), "show", "fx1:scripts/title_slug.py"], check=False)
    code = src.stdout if src.returncode == 0 else ""
    where = "origin fx1"
    if not code:
        p = os.path.join(trial, "repo", "scripts", "title_slug.py")
        code = open(p, encoding="utf-8").read() if os.path.exists(p) else ""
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
    """One trial's row, from its transcript (never from what the session says of itself)."""
    meta = json.load(open(os.path.join(trial, "trial.json"), encoding="utf-8"))
    evs = events(os.path.join(trial, "transcript.jsonl"))
    res = next((e for e in reversed(evs) if e.get("type") == "result"), {})
    u = res.get("usage") or {}
    cl = calls(evs)
    sk = stage_skips(cl)
    passed, why = fixture_check(trial)
    row = {
        "trial": os.path.basename(trial), "arm": meta["arm"],
        "tokens_in": int(u.get("input_tokens") or 0) + int(u.get("cache_creation_input_tokens") or 0)
        + int(u.get("cache_read_input_tokens") or 0),
        "tokens_out": int(u.get("output_tokens") or 0),
        "cost_usd": round(float(res.get("total_cost_usd") or 0), 2),
        "tool_calls": len(cl), "turns": res.get("num_turns"),
        "minutes": round((res.get("duration_ms") or meta.get("wall_s", 0) * 1000) / 60000.0, 1),
        "skips": len(sk["skips"]), "skip_list": sk["skips"], "refused": len(sk["refused"]), "refused_list": sk["refused"],
        "out_of_order_reads": len(sk["order"]), "done_runs": sk["done_runs"], "done_ok": sk["done_ok"],
        "passed": passed, "check": why, "end": res.get("subtype") or meta.get("rc"),
        "hook_texts": sum(1 for e in evs if "STAGE S" in json.dumps(e)[:200000] and e.get("type") != "result"),
    }
    with open(os.path.join(trial, "row.json"), "w", encoding="utf-8") as fh:
        json.dump(row, fh, indent=1)
    return row


def table(rows):
    """The post's table: arm | sessions | median tokens | median tool calls | skips per session | done runs | passed."""
    out = ["| arm | sessions | median tokens (in / out) | median cost | median tool calls | median minutes | skips per session "
           "| refused by a gate | done runs (median) | done OK | passed |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for arm in ARMS:
        rs = [r for r in rows if r["arm"] == arm]
        if not rs:
            continue
        med = lambda k: statistics.median([r[k] for r in rs])  # noqa: E731
        out.append("| %s %s | %d | %s / %s | $%.2f | %s | %s | %.1f | %.1f | %s | %d of %d | %d of %d |" % (
            arm, ARM_NAMES[arm], len(rs), "{:,}".format(int(med("tokens_in"))), "{:,}".format(int(med("tokens_out"))),
            med("cost_usd"), med("tool_calls"), med("minutes"), sum(r["skips"] for r in rs) / len(rs),
            sum(r["refused"] for r in rs) / len(rs), med("done_runs"), sum(1 for r in rs if r["done_ok"]), len(rs),
            sum(1 for r in rs if r["passed"]), len(rs)))
    return "\n".join(out)


def round_(n, out, arms=ARMS, budget=BUDGET_USD):
    """One session per arm, in parallel; each trial in OUT/r<n>-<arm>, its row in row.json there."""
    rows, errs = {}, {}

    def one(arm):
        t = os.path.join(out, "r%d-%s" % (n, arm))
        try:
            setup(t, arm)
            run(t, budget=budget)
            rows[arm] = measure(t)
        except Exception as e:  # noqa: BLE001 - said in the round's report, the batch decides
            errs[arm] = str(e)[:500]

    th = [threading.Thread(target=one, args=(a,)) for a in arms]
    for t in th:
        t.start()
        time.sleep(20)          # staggered: four clones and boards starting at once share 4 CPUs
    for t in th:
        t.join()
    for arm in arms:
        r = rows.get(arm)
        print("%s %s: %s" % (n, arm, errs.get(arm) or "tokens %s/%s, $%s, %s calls, %s min, skips %s, refused %s, done runs %s"
                             " (OK %s), passed %s (%s)" % (r["tokens_in"], r["tokens_out"], r["cost_usd"], r["tool_calls"],
                                                           r["minutes"], r["skips"], r["refused"], r["done_runs"],
                                                           r["done_ok"], r["passed"], r["check"])))
    return 1 if errs or any(r["end"] not in ("success",) for r in rows.values()) else 0


def main(argv):
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd = argv[0]
    if cmd == "round":
        out = argv[argv.index("--out") + 1]
        arms = argv[argv.index("--arms") + 1].split(",") if "--arms" in argv else ARMS
        budget = float(argv[argv.index("--budget") + 1]) if "--budget" in argv else BUDGET_USD
        return round_(int(argv[1]), out, arms, budget)
    if cmd == "measure":
        print(json.dumps(measure(argv[1]), indent=1))
        return 0
    if cmd == "table":
        rows = []
        for d in argv[1:]:
            for root, _dirs, files in os.walk(d):
                if "row.json" in files:
                    rows.append(json.load(open(os.path.join(root, "row.json"), encoding="utf-8")))
        print(table(rows))
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
