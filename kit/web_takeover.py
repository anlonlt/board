#!/usr/bin/env python3
"""Web takeover (CL18): a Claude Code web session (or any fresh clone) continues the board's work where it stopped.

    python3 -I .kit/web_takeover.py            # board up from git + what to continue (run it first)
    python3 -I .kit/web_takeover.py save       # the board back into git (board-mirror), pushed; run before you stop
    python3 -I .kit/web_takeover.py --stop-hook   # the Stop hook: `save`, only in a web session, quiet when nothing changed

`start` (the default): fetches every branch; starts a board server on 127.0.0.1 seeded from `origin/board-mirror` (the
board's git copy) unless one answers already; reconciles it with git (`kit.py reconcile`: the newer copy of each post); prints `kit.py resume` and, for each step in progress whose session is
gone, the branch that holds its saved work and how to continue it.

Nothing here needs the computer that crashed: the board, the prompts (docs/prompts/) and each part's work (its branch)
are all in git. What lives only on that computer (an uncommitted edit made after the last save) is not here.
"""
import json
import os
import re
import secrets
import subprocess
import sys
import time
import urllib.request

def _test_guard():
    """CL48: in a test run (KIT_TEST set) a write to a board, a mirror or a remote outside a temp folder is refused
    (kit/test_guard.py, every git command checked first); None outside a test run."""
    if not os.environ.get("KIT_TEST"):
        return None
    if sys.modules.get("kit_test_guard"):
        return sys.modules["kit_test_guard"]
    import importlib.util
    here = os.path.dirname(os.path.abspath(__file__))
    for f in [os.path.join(d, "test_guard.py") for d in (here, os.path.join(here, "..", "kit"), os.path.join(here, ".."))] + \
            [os.environ.get("KIT_TEST_GUARD") or ""]:     # a test's hand-made copy of a few scripts: the runner's
        if f and os.path.isfile(f):
            spec = importlib.util.spec_from_file_location("kit_test_guard", f)
            mod = importlib.util.module_from_spec(spec)
            sys.modules["kit_test_guard"] = mod
            spec.loader.exec_module(mod)
            mod.install()
            return mod
    raise SystemExit("KIT_TEST: REFUSED: test_guard.py is not next to %s: a test run writes nothing without it" % __file__)


_TEST_GUARD = _test_guard()


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KIT = os.path.join(ROOT, ".kit")
RUN = os.path.join(KIT, "run")


# signal: the call's own exit decides; the timeout only stops a call that hangs on the network
def sh(args, timeout=120, cwd=ROOT):
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=timeout, cwd=cwd)
        return r.returncode, (r.stdout + r.stderr).strip()
    except (OSError, subprocess.SubprocessError) as e:
        return 1, str(e)


def cfg():
    try:
        with open(os.path.join(KIT, "config.json"), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def port():
    """CA3: the port of the one board every reader asks, `board_store.local_board_url()`: a board named by KIT_BOARD_URL
    first (never a second server on the default port beside it), then KIT_BOARD_PORT, then the config's."""
    m = re.search(r"://[^/:]+:(\d+)", _local_board_url())
    if m and os.environ.get("KIT_BOARD_URL"):
        return int(m.group(1))
    m = re.search(r":(\d+)", cfg().get("board_url") or "")
    return int(os.environ.get("KIT_BOARD_PORT") or (m.group(1) if m else 8765))


def _local_board_url():
    try:
        here = os.path.dirname(os.path.abspath(__file__))
        if here not in sys.path:
            sys.path.insert(0, here)
        from kitcore import board_store
        return board_store.local_board_url(cfg(), repo_root=ROOT)
    except Exception:  # noqa: BLE001 - a hand-made copy of this script without kitcore: the URL named here
        return os.environ.get("KIT_BOARD_URL") or ""


def healthy(p):
    try:
        with urllib.request.urlopen("http://127.0.0.1:%d/_api/health" % p, timeout=3) as r:
            return json.loads(r.read().decode()).get("ok")
    except Exception:
        return False


def mirror_branch():
    return (cfg().get("mirror") or {}).get("branch") or "board-mirror"


def mirror_path():
    p = (cfg().get("mirror") or {}).get("path") or "../board-mirror"
    return os.path.normpath(os.path.join(ROOT, p))


def is_web():
    return any(str(os.environ.get(v) or "").lower() in ("1", "true", "yes")
               for v in ("CLAUDE_CODE_REMOTE", "KIT_REMOTE", "AGY_REMOTE"))


def git_identity():
    """Commits fail without one (the cause of a two-day-stale mirror on 2026-11-22): borrow the last author's."""
    if sh(["git", "config", "user.email"])[1]:
        return
    rc, who = sh(["git", "log", "-1", "--format=%an\t%ae"])
    if rc == 0 and "\t" in who:
        n, e = who.split("\t", 1)
        sh(["git", "config", "user.name", n])
        sh(["git", "config", "user.email", e])


_LEADER = {}


def _leader_state():
    """CL82: the lease as kit.py reads it from board/leader.json (the board-mirror copy, no environment switch) and the
    leader_role row of this platform: {role, active, paused, due, why, sig, local_running}; {"error"} if it fails."""
    if "st" not in _LEADER:
        rc, out = sh([sys.executable, "-I", os.path.join(KIT, "kit.py"), "--mirror", mirror_path(), "leader", "state"],
                     timeout=60)
        try:
            st = json.loads(out.strip().splitlines()[-1]) if rc == 0 and out.strip() else None
        except ValueError:
            st = None
        _LEADER["st"] = st if isinstance(st, dict) else {"error": (out or "no output")[-300:]}
    return _LEADER["st"]


def _subordinate():
    """True while this platform's leader_role row is "subordinate" (web) and a local orchestrator's lease is fresh."""
    st = _leader_state()
    return st.get("role") == "subordinate" and bool(st.get("active"))


def owns_board():
    """(True, "") when this session may push this clone's board to its board-mirror, else (False, why) (CL32: an
    orchestrator's clone of anlonlt/board and a check's clone pushed seeded posts to its board-mirror on 11-23 22:04).
    A review or a check never pushes; a clone a launch from another project uses (KIT_ATTACHED_CLONE) never pushes;
    a clone that is not this session's project (CLAUDE_PROJECT_DIR names another) never pushes."""
    role = str(os.environ.get("KIT_ROLE") or "").strip().lower()
    if str(os.environ.get("KIT_NO_BOARD_PUSH") or "").lower() in ("1", "true", "yes"):
        return False, "KIT_NO_BOARD_PUSH is set"
    if role in ("review", "check", "consultant"):
        return False, "a %s never pushes a board" % role
    if os.environ.get("KIT_ATTACHED_CLONE"):
        return False, "this clone serves a launch from another project (%s)" % (os.environ.get("KIT_HOST_ROOT") or "?")
    # CL91: an Artifact board is no reason to keep git out of date any more: git is the record, and a web session's
    # local copy (the git seed, what its reads took in, its own writes) goes back to board-mirror like any board's
    proj = os.environ.get("CLAUDE_PROJECT_DIR")
    if proj and os.path.realpath(proj) != os.path.realpath(ROOT):
        return False, "this clone (%s) is not this session's project (%s)" % (ROOT, proj)
    return True, ""


def artifact_board():
    """The claude.ai Artifact this board lives in (kit.artifact.url, or a claude.ai board_url), '' for a git-only board."""
    c = cfg()
    a = (c.get("kit") or {}).get("artifact")
    for u in ((a or {}).get("url") if isinstance(a, dict) else "", os.environ.get("KIT_ARTIFACT_URL"), c.get("board_url"),
              (c.get("kit") or {}).get("artifact_url")):
        if u and "claude.ai/" in str(u):
            return str(u)
    return ""


BOARD_PID = "web-board.json"


def ensure_up(who):
    """BW1 (the owner, 2026-12-04: "a zero-token hook keeps the board server up"): the local board, checked before every
    prompt (observe.py's board-up part) and every kit command (kit.py), started again when it stopped, with no tool call of the
    session's. Only where this container took the board over (its board.db exists) and never in a test run. A stop is
    written to .kit/run/web-board.log with the process that is gone (on 12-04 the board stopped 3 times in the
    orchestrator's session with no line of its own: this line is the evidence the next time). "" when it was up."""
    if (os.environ.get("KIT_TEST") and not os.environ.get("KIT_BOARD_UP_TEST")) or os.environ.get("KIT_BOARD_URL") or \
            not os.path.exists(os.path.join(KIT, "board_data", "board.db")):   # a board named by URL is someone else's
        return ""
    p = port()
    if healthy(p):
        return ""
    try:
        with open(os.path.join(RUN, BOARD_PID), encoding="utf-8") as fh:
            last = json.load(fh)
    except (OSError, ValueError):
        last = {}
    gone = "process %s, started %s" % (last.get("pid"), last.get("started_at")) if last.get("pid") else "no record of it"
    try:
        os.makedirs(RUN, exist_ok=True)
        with open(os.path.join(RUN, "web-board.log"), "a", encoding="utf-8") as fh:
            fh.write("[board-up] %s found the board stopped on port %d (%s, alive: %s); started again by %s\n" % (
                time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), p, gone,
                _alive(last.get("pid")), who))
    except OSError:
        pass
    return "BOARD: the board server had stopped (%s); %s" % (gone, start_board())


def _alive(pid):
    try:
        os.kill(int(pid), 0)
    except (TypeError, ValueError):
        return "unknown"
    except OSError:
        return "no"
    try:
        with open("/proc/%d/stat" % int(pid), "rb") as fh:          # killed but not yet reaped: gone all the same
            if fh.read().rsplit(b")", 1)[-1].split()[0] in (b"Z", b"X"):
                return "no (killed, not reaped)"
    except (OSError, IndexError):
        pass
    return "yes, but not answering"


def start_board():
    p = port()
    if getattr(_TEST_GUARD, "check_port", None):      # EM2: a test's board never takes the real board's port
        try:
            _TEST_GUARD.check_port(p)
        except SystemExit as e:
            return "Board: DID NOT START (%s)." % e.code
    if healthy(p):
        return "Board: already running on port %d." % p
    if os.environ.get("KIT_BOARD_URL"):              # CA3: a board named by URL is someone else's: never started here
        return "Board: DID NOT START: the board KIT_BOARD_URL names (%s) does not answer; start it where it lives." % (
            os.environ["KIT_BOARD_URL"])
    os.makedirs(os.path.join(KIT, "board_data"), exist_ok=True)
    os.makedirs(RUN, exist_ok=True)
    tok_path = os.path.join(KIT, "board_data", "token")
    bt = os.path.join(KIT, "board_token.py")
    if os.path.exists(bt):   # one token per machine (CL11): the project's own, else the machine's
        sh([sys.executable, "-I", bt, "ensure", "--root", ROOT, "--quiet"])
    if not os.path.exists(tok_path):
        with open(tok_path, "w") as fh:
            fh.write(secrets.token_hex(16))
    with open(tok_path) as fh:
        tok = fh.read().strip()
    log = open(os.path.join(RUN, "web-board.log"), "a")
    seed = [] if os.path.exists(os.path.join(KIT, "board_data", "board.db")) else ["--seed-from-mirror"]
    own, why = owns_board()
    if os.environ.get("KIT_ATTACHED_CLONE"):
        seed = []          # the posts it needs come from the Artifact (the launch hands it the post), never a git seed
    sync = ["--auto-sync-interval", "15", "--auto-sync-push"] if own else ["--auto-sync-interval", "0"]
    env = dict(os.environ)
    if not own:
        env.pop("KIT_AUTO_SYNC_PUSH", None)
    proc = subprocess.Popen([sys.executable, "-I", os.path.join(KIT, "board_server.py"), "--host", "127.0.0.1", "--port",
                             str(p), "--root", ROOT, "--token", tok] + sync + seed,
                            stdin=subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True, cwd=ROOT, env=env)
    try:                                   # BW1: which process the board is, so the next one that finds it gone can say so
        with open(os.path.join(RUN, BOARD_PID), "w", encoding="utf-8") as fh:
            json.dump({"pid": proc.pid, "port": p, "started_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, fh)
    except OSError:
        pass
    for _ in range(60):
        if healthy(p):
            return "Board: started on 127.0.0.1:%d%s%s (log .kit/run/web-board.log)." % (
                p, ", seeded from origin/%s" % mirror_branch() if seed else "",
                "" if own else ", no push to origin/%s (%s)" % (mirror_branch(), why))
        time.sleep(0.5)
    return "Board: DID NOT START (see .kit/run/web-board.log)."


def ensure_mirror_worktree():
    if os.path.exists(os.path.join(mirror_path(), ".git")):
        return
    sh([sys.executable, "-I", os.path.join(KIT, "kit.py"), "init"])


def part_branches(remote_branches, part):
    """Branches that hold a part's work: worktree-cl8, cl8, wip-cl8, claude/...-cl8."""
    s = re.escape(part.lower())
    return [b for b in remote_branches if re.search(r"(^|[-/_])%s$" % s, b.lower())]


def continuation(resume_text, trunk="<trunk>"):
    rc, out = sh(["git", "branch", "-r", "--format=%(refname:short)"])
    remote = [b.split("/", 1)[1] for b in out.splitlines() if b.startswith("origin/") and "HEAD" not in b]
    lines = []
    for m in re.finditer(r"^- \[([~ ?!])\] (\S+) `([^`]+)` (.*)$", resume_text, re.M):
        box, part, pid, rest = m.groups()
        prompt = "docs/prompts/%s.md" % pid
        if not os.path.exists(os.path.join(ROOT, prompt)):
            continue  # no prompt: not a part's step (a card, a demo post)
        if re.search(r"· (complete|done)\b", rest):
            continue  # finished; it waits for the owner's Done, not for a session
        brs = part_branches(remote, part)
        crashed = "not running" in rest or "unknown" in rest
        if box == "~" or crashed:
            state = "in progress when its session died"
        elif brs:
            state = "planned, but has saved work"
        else:
            continue
        lines.append("- %s `%s` (%s): branch %s; prompt %s" % (
            part, pid, state, ", ".join("`%s`" % b for b in brs) or "(none: start from the trunk)", prompt))
    if not lines:
        return ""
    return ("\n## Steps to continue\n" + "\n".join(lines) +
            "\nContinue each as its own part (a subagent, or a new web session; no device cap in the cloud): \"You continue "
            "step <PART> (post <id>). git fetch origin && git checkout <branch>: it holds your earlier work (the last commit "
            "may be a checkpoint). `python3 -I .kit/kit.py resume --role part --post <id>` starts you from the newest of that branch and its last save (wip/<branch>) and says which. Your prompt is <prompt>: read it, compare with `git log origin/<trunk>..HEAD` and "
            "`git diff origin/<trunk>` to see what is done, finish it, push your branch (if a push to that branch is "
            "refused, push the branch you are allowed to and name it in your post), then `kit.py done`.\"\n").replace("<trunk>", trunk)


def cmd_start():
    git_identity()
    rc, out = sh(["git", "fetch", "--all", "--prune", "-q"], timeout=300)
    print("git fetch: %s" % ("ok" if rc == 0 else "FAILED: " + out[-300:]))
    rc, br = sh(["git", "branch", "--show-current"])
    print("Branch: %s" % br)
    print(start_board())
    ensure_mirror_worktree()
    # the board here against git: what the computer saved before it stopped (or crashed) comes in, newer copy wins
    own, why = owns_board()
    # CL91: git first (the record, newer copy wins); an Artifact board is then read by resume's one filtered query,
    # never pulled whole nor reconciled
    lst = _leader_state() if artifact_board() else {}
    if lst.get("error"):
        print("Leader lease: NOT read (%s): taken as if no local orchestrator led." % lst["error"])
    if artifact_board() and lst.get("role") == "subordinate" and lst.get("paused"):
        print("Local orchestrator leads and %s: using git (origin/%s) only." % (lst.get("why") or "a local part runs", mirror_branch()))
    rc, rec = sh([sys.executable, "-I", os.path.join(KIT, "kit.py"), "reconcile"] + ([] if own else ["--no-push"]),
                 timeout=240)
    print(rec.splitlines()[-1] if rec else "reconcile: no output")
    rc, res = sh([sys.executable, "-I", os.path.join(KIT, "kit.py"), "resume"], timeout=180)
    print()
    print(res)
    print(continuation(res, trunk=br or "<trunk>"))
    print("Before you stop: python3 -I .kit/web_takeover.py save (the Stop hook does it too, in a web session).")
    return 0


def cmd_save(quiet=False):
    git_identity()
    if not healthy(port()) and not os.path.exists(os.path.join(KIT, "board_data", "board.db")):
        if not quiet:
            print("save: no board here (run `python3 -I .kit/web_takeover.py` first).")
        return 0
    own, why = owns_board()
    if not own:
        if not quiet:
            print("save: not pushed: %s. This session's board is its own project's." % why)
        return 0
    ensure_mirror_worktree()
    # CL16: one path for every save (kit.py mirror-sync): sync-db + commit, push, and when both sides wrote (web +
    # computer) a merge post by post (the newer updated_at wins, nothing lost), then push again; never forced.
    sync_args = [sys.executable, "-I", os.path.join(KIT, "kit.py"), "mirror-sync", "--final"]
    if _subordinate():
        sync_args.append("--no-cards")
    rc, out = sh(sync_args, timeout=240)
    line = (out.strip().splitlines() or ["mirror-sync: no output"])[-1]
    if rc != 0 or "NOT DONE" in line:
        print("save: THE BOARD IS NOT ON GITHUB (origin/%s): %s\nIts changes are committed in %s; the next save or "
              "sync retries. If this web session may only push its own branch, tell the owner: the board cannot leave "
              "this session." % (mirror_branch(), line, mirror_path()))
        return 1
    if "not pushed" in line:                           # PL1: a refused push is never called "in git"
        print("save: THE BOARD IS NOT ON GITHUB (origin/%s): %s" % (mirror_branch(), line.split(": ", 1)[-1]))
        return 1
    if not quiet or "pushed" not in line:
        print("save: the board is in git (origin/%s): %s" % (mirror_branch(), line.split(": ", 1)[-1]))
    return 0


def main(argv):
    if "--stop-hook" in argv:
        if not is_web():
            return 0
        try:
            sys.stdin.read()
        except OSError:
            pass
        cmd_save(quiet=True)
        return 0
    if argv and argv[0] == "up":              # BW1: start the board only if it stopped; silent when it is up
        out = ensure_up("`web_takeover.py up`")
        if out:
            print(out)
        return 0
    if argv and argv[0] == "save":
        return cmd_save()
    return cmd_start()


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
