"""kitcore.probe: the capability matrix measured, not only declared (P3.4e, R1's three tiers, 33bba337d).

A platform's profile (kitcore.platform) says what its runtime can do. A session observes what it can see of itself, and
a difference is a fact for the owner, never a silent change of behaviour (report, never replace): nothing here writes
PLATFORM_PROFILES, and caps() keeps answering from the profile (the local board answering stays its one live value).

  Tier 1, every session (the SessionStart hook; no network, no tokens): observe(), then tier1() writes
      session_dir(sid)/observed.json and returns one line per mismatch, none when the profile holds.
  Tier 2, cached per machine (`kit.py probe [--reprobe]`; the first run on a machine, after a capability's call failed,
      or asked): git push access and a real `gh api` read, in run_dir()/probe.json; a probe that cannot run says
      NOT_CHECKED, never a difference. The tools only the AI can see are recorded with record_tools() (step 0, P5.1b).
  Tier 3, the owner once per new platform: privacy and cost (OWNER_FIELDS), `unconfirmed` until he answers.
"""
import json
import os
import shutil
import socket
import subprocess
from datetime import datetime, timezone

from kitcore import common
from kitcore import platform as P

# measured: 2026-12-08, this Claude Code web container: observe() 0.32 ms median, 0.50 ms max (20 warm runs), tier1()
# with its file 0.69 ms; 20 ms is R1's budget for the whole tier, about 30 times what it takes
TIER1_BUDGET_MS = 20
# signal: a refused connect on 127.0.0.1 answers in microseconds; 50 ms only bounds a board server that hangs
LOCAL_BOARD_CONNECT_S = 0.05
AGENT_BINS = ("claude", "agy", "codex", "gemini")
BROWSER_BINS = ("chromium", "chromium-browser", "google-chrome", "chrome")
NOT_CHECKED = "not checked"

def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _write(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=1, sort_keys=True)
    os.replace(tmp, path)


def _read(path):
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


# ---------------------------------------------------------------- tier 1
def _tty():
    try:
        fd = os.open("/dev/tty", os.O_RDONLY | os.O_NOCTTY)
    except OSError:
        return False
    os.close(fd)
    return True


def _local_board():
    try:
        url = P._local_board_url()
        host, _, port = url.split("://", 1)[-1].partition(":")
        port = int(port.split("/")[0] or 8765)
    except (ValueError, Exception):  # noqa: BLE001
        return False
    if host not in ("127.0.0.1", "localhost"):
        return False
    try:
        with socket.create_connection((host, port), timeout=LOCAL_BOARD_CONNECT_S):
            return True
    except OSError:
        return False


def _browsers():
    out = [b for b in BROWSER_BINS if shutil.which(b)]
    for d in (os.environ.get("PLAYWRIGHT_BROWSERS_PATH") or "", "/opt/pw-browsers",
              os.path.expanduser("~/.cache/ms-playwright")):
        if d and os.path.isdir(d):
            out.append("playwright")
            break
    return out


def _mem_mb():
    try:
        with open("/proc/meminfo", encoding="utf-8") as fh:
            for ln in fh:
                if ln.startswith("MemAvailable:"):
                    return int(ln.split()[1]) // 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


def _siblings(root):
    try:
        cons = (common.config(root).get("kit") or {}).get("consumers") or []
    except Exception:  # noqa: BLE001
        cons = []
    out = {}
    for c in cons:
        name = c.get("name") if isinstance(c, dict) else str(c).split("/")[-1]
        if name:
            out[name] = os.path.isdir(os.path.join(os.path.dirname(os.path.abspath(root)), name, ".git"))
    return out


def observe(root, in_hook=True):
    """What this session sees of itself, with no network and no tokens (tier 1)."""
    return {
        "hooks": bool(in_hook),
        "owner_terminal": _tty(),
        "agent_bins": [b for b in AGENT_BINS if shutil.which(b)],
        "git": os.path.exists(os.path.join(root, ".git")),
        "siblings": _siblings(root),
        "local_board": _local_board(),
        "browser": _browsers(),
        "gh": bool(shutil.which("gh")),
        "node": bool(shutil.which("node")),
        "mem_mb": _mem_mb(),
    }


# ---------------------------------------------------------------- T1: the facts a test suite may need
# Each is a cheap local check (files only, no subprocess, no network). A suite names them in NEEDS (scripts/
# run_all_tests.py reads it with ast); a need that is not met here is "not checked here", never a pass.
FACTS = ("board_copy", "kit_installed", "full_history", "shallow", "node", "browser", "gh", "owner_terminal", "local_board")
GIT_REFS = ("trunk", "board-mirror")      # git_ref:<name>: origin/<the trunk> and origin/board-mirror


def _git_dir(root):
    """(this checkout's git dir, the common one) from the files alone: a worktree's .git is a file naming its dir."""
    g = os.path.join(root, ".git")
    if os.path.isfile(g):
        try:
            with open(g, encoding="utf-8") as fh:
                line = fh.read().strip()
        except OSError:
            return None, None
        if not line.startswith("gitdir:"):
            return None, None
        g = os.path.normpath(os.path.join(root, line[7:].strip()))
    if not os.path.isdir(g):
        return None, None
    common_dir = g
    try:
        with open(os.path.join(g, "commondir"), encoding="utf-8") as fh:
            common_dir = os.path.normpath(os.path.join(g, fh.read().strip()))
    except OSError:
        pass
    return g, common_dir


def _has_ref(common_dir, ref):
    if os.path.isfile(os.path.join(common_dir, ref)):
        return True
    try:
        with open(os.path.join(common_dir, "packed-refs"), encoding="utf-8") as fh:
            return any(ln.rstrip("\n").endswith(" " + ref) for ln in fh)
    except OSError:
        return False


def _trunk(root):
    try:
        return str((common.config(root).get("kit") or {}).get("main_branch") or "main")
    except Exception:  # noqa: BLE001
        return "main"


def git_facts(root):
    """{"shallow", "git_refs"} read from the checkout's git files."""
    g, cd = _git_dir(root)
    if not g:
        return {"shallow": False, "git_refs": []}
    names = {"trunk": _trunk(root), "board-mirror": "board-mirror"}
    return {"shallow": os.path.exists(os.path.join(cd, "shallow")),
            "git_refs": [k for k in GIT_REFS if _has_ref(cd, "refs/remotes/origin/" + names[k])]}


def facts(root, obs=None):
    """What a test suite may need, observed here (T1): observe()'s facts plus the board copy, the kit installed on
    itself, the history and the git refs."""
    obs = obs if obs is not None else observe(root, in_hook=False)
    gf = git_facts(root)
    return {
        "board_copy": os.path.isfile(os.path.join(root, ".kit", "board_data", "board.db")),
        "kit_installed": os.path.isfile(os.path.join(root, ".kit", "kit.py")),
        "shallow": gf["shallow"], "full_history": not gf["shallow"], "git_refs": gf["git_refs"],
        "node": bool(obs.get("node")), "browser": bool(obs.get("browser")), "gh": bool(obs.get("gh")),
        "owner_terminal": bool(obs.get("owner_terminal")), "local_board": bool(obs.get("local_board")),
    }


def profile_facts(platform):
    """The facts a platform's profile would give, computed from its capabilities, never from its name (D1): what
    `run_all_tests.py --as <platform>` lists as not checked there. The runner makes a clone whole before any suite,
    so history and refs follow git access alone."""
    c = P.PLATFORM_PROFILES[P.detect(platform)]
    git = c["repo_access"] != "none"
    local = c["board_io"] == "local_http"            # the board server keeps its copy in .kit/board_data
    return {
        "board_copy": local, "local_board": local, "kit_installed": git,
        "shallow": False, "full_history": git, "git_refs": list(GIT_REFS) if git else [],
        "node": c["host"] != "hosted_chat", "browser": c["browser"] != "none", "gh": git,
        "owner_terminal": bool(c["owner_terminal"]),
    }


def _cap_value(v):
    return {"true": True, "false": False}.get(v.lower(), v)


def unmet(needs, got, platform=None):
    """The needs `got` (facts() or profile_facts()) does not meet. A need is a fact's name, `git_ref:<name>`, or
    `cap:<axis>=<value>` (platform.has). An unknown need raises ValueError: a typo never skips a suite."""
    out = []
    for n in needs or ():
        n = str(n)
        if n.startswith("cap:"):
            axis, _, val = n[4:].partition("=")
            if axis not in P.CAPABILITIES or (val and _cap_value(val) not in P.CAPABILITIES[axis]):
                raise ValueError("unknown need " + n)
            ok = P.caps(platform, probe_local_board=False).get(axis) == (_cap_value(val) if val else True)
        elif n.startswith("git_ref:"):
            if n[8:] not in GIT_REFS:
                raise ValueError("unknown need " + n)
            ok = n[8:] in (got.get("git_refs") or [])
        elif n in FACTS:
            ok = bool(got.get(n))
        else:
            raise ValueError("unknown need " + n)
        if not ok:
            out.append(n)
    return out


def compare(declared, obs):
    """The capabilities this session can check from where it runs, as [{capability, declared, observed}]. Only what an
    observation can contradict is compared; everything else is recorded as a fact."""
    out = []

    def diff(cap, want, got):
        out.append({"capability": cap, "declared": want, "observed": got})

    if "hooks" in obs and declared.get("hooks") != obs["hooks"]:
        diff("hooks", declared.get("hooks"), obs["hooks"])
    if "owner_terminal" in obs and declared.get("owner_terminal") != obs["owner_terminal"]:
        diff("owner_terminal", declared.get("owner_terminal"), obs["owner_terminal"])
    if declared.get("spawn") == "local_process" and not obs.get("agent_bins"):
        diff("spawn", "local_process", "no agent command on PATH (%s)" % ", ".join(AGENT_BINS))
    br = declared.get("browser")
    if "browser" in obs:                                  # the owner's own Chrome is step 0's to see (record_tools)
        if br == "none" and obs["browser"]:
            diff("browser", "none", ", ".join(obs["browser"]))
        elif br == "headless" and not obs["browser"]:
            diff("browser", "headless", "no browser or Playwright here")
    repo = declared.get("repo_access")
    if "git" in obs:
        if repo in ("all_local", "attached_git", "read_only_git") and not obs["git"]:
            diff("repo_access", repo, "no git checkout here")
        elif repo == "none" and obs["git"]:
            diff("repo_access", "none", "a git checkout")
    return out


def mismatch_lines(rec):
    pl = rec.get("platform")
    return ["CAPABILITY (%s): %s declared %s, observed %s; the profile stays as declared until the owner settles it "
            "(`python3 -I .kit/kit.py probe`)." % (pl, m["capability"], json.dumps(m["declared"]), json.dumps(m["observed"]))
            for m in rec.get("mismatches") or []]


def tier1(root, sid, platform=None, in_hook=True):
    """Observe, compare with this platform's profile, write session_dir(sid)/observed.json. Returns (record, lines):
    no line when the profile holds, one per mismatch."""
    pl = P.detect(platform)
    declared = dict(P.PLATFORM_PROFILES[pl])
    obs = observe(root, in_hook=in_hook)
    rec = {"at": _now(), "platform": pl, "declared": declared, "observed": obs, "mismatches": compare(declared, obs)}
    _write(os.path.join(common.session_dir(sid, root), "observed.json"), rec)
    return rec, mismatch_lines(rec)


# ---------------------------------------------------------------- the hook markers (P4.1b)
# A hook that does not run cannot say so, and a profile's `hooks: True` does not prove this session's hooks loaded:
# each hook event marks session_dir(sid)/hooks.json, and the kit commands that run anyway check the marks once.
HOOK_EVENTS = ("SessionStart", "UserPromptSubmit", "Stop")
HOOKLESS_STEPS = (
    "Without hooks, their jobs are your steps:",
    "- at the start: `python3 -I .kit/kit.py start` (your brief; the capability check);",
    "- before you answer the owner: `python3 -I .kit/kit.py resume` (a reply on a stale read is refused) and "
    "`python3 -I .kit/kit.py find <words>` for what he refers to;",
    "- at the end: `python3 -I .kit/end_session.py` (your session record and chat log from your transcript "
    "when your runtime keeps one, then the save).",
)


def _hooks_path(root, sid):
    return os.path.join(common.session_dir(sid, root), "hooks.json")


def mark_hook(root, sid, event):
    """A hook event ran in this session: its mark, the first time (never fails)."""
    if not sid or event not in HOOK_EVENTS:
        return
    p = _hooks_path(root, sid)
    doc = _read(p)
    if event in doc:
        return
    doc[event] = _now()
    try:
        _write(p, doc)
    except OSError:
        pass


def hook_check(root, sid=None, platform=None):
    """Once a session, from a kit command: no SessionStart mark (or events without it) means this session's hooks did
    not all load. Then tier 1 runs here, the mismatch is recorded (which events fired), and the hookless steps are
    returned, once. [] when the marks hold, when already checked, or with no session id to look under."""
    sid = sid or os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("KIT_SESSION_ID") or ""
    if not sid:
        return []
    p = _hooks_path(root, sid)
    doc = _read(p)
    if doc.get("checked"):
        return []
    seen = [e for e in HOOK_EVENTS if e in doc]
    started = "SessionStart" in doc or (_read(os.path.join(os.path.dirname(p), "observed.json")).get("observed")
                                        or {}).get("hooks") is True
    doc["checked"] = _now()
    try:
        _write(p, doc)
    except OSError:
        pass
    if started:
        return []
    rec, lines = tier1(root, sid, platform=platform, in_hook=False)
    rec["hook_events"] = seen
    _write(os.path.join(common.session_dir(sid, root), "observed.json"), rec)
    head = "HOOKS: no SessionStart hook ran in this session (%s; the profile says hooks %s)." % (
        "events seen: " + ", ".join(seen) if seen else "no hook event seen",
        "on" if rec["declared"].get("hooks") else "off")
    return [head] + lines + list(HOOKLESS_STEPS)


# ---------------------------------------------------------------- tier 2
# signal: a push dry run or an auth check that has not answered in 20 s is a network problem, said as "not checked"
TIER2_TIMEOUT_S = 20
# Tier 3: what only the owner can say about a platform (R1 § 5): never guessed, `unconfirmed` until he answers
OWNER_FIELDS = {"privacy": ("private", "shared_public"), "cost": ("free", "included", "metered")}
UNCONFIRMED = "unconfirmed"


def _common_git():
    return common


def _machine():
    return socket.gethostname() or "unknown"


def _probe_path(root):
    return os.path.join(common.run_dir(root), "probe.json")


BEHIND_MARKS = ("non-fast-forward", "fetch first", "integrate the remote changes")


def _git_push_check(root):
    """`git push --dry-run` of this branch: ok | refused: <why> | not checked (no git, no branch, no answer)."""
    try:
        br = common.git("rev-parse", "--abbrev-ref", "HEAD", cwd=root, timeout=TIER2_TIMEOUT_S)
        name = (br.stdout or "").strip()
        if br.returncode != 0 or not name or name == "HEAD":
            return NOT_CHECKED
        r = common.git("push", "--dry-run", "-q", "origin", "HEAD:refs/heads/" + name, cwd=root, timeout=TIER2_TIMEOUT_S)
    except Exception:  # noqa: BLE001
        return NOT_CHECKED
    if r.returncode == 0:
        return "ok"
    why = " ".join(((r.stderr or "") + " " + (r.stdout or "")).split())
    if any(m in why for m in BEHIND_MARKS):           # the remote has commits this branch lacks: push access is there
        return "ok (behind its remote)"
    return "refused: " + why[-160:]


GH_REFUSED_MARKS = ("401", "403", "bad credentials", "authentication", "not logged", "requires authentication")


def _gh_check():
    """A real read (`gh api rate_limit`): ok | refused: <why> | not checked. Not `gh auth status`: behind a proxy
    that injects the token (the web), it says "not signed in" while every call works."""
    if not shutil.which("gh"):
        return NOT_CHECKED
    try:
        r = subprocess.run(["gh", "api", "rate_limit"], capture_output=True, text=True, timeout=TIER2_TIMEOUT_S)
    except (OSError, subprocess.SubprocessError):
        return NOT_CHECKED
    if r.returncode == 0:
        return "ok"
    why = " ".join(((r.stderr or "") + " " + (r.stdout or "")).split())
    if any(m in why.lower() for m in GH_REFUSED_MARKS):
        return "refused: " + why[-160:]
    return NOT_CHECKED                                   # no answer (network, DNS): never "different"


def _tier2_compare(declared, checks):
    out = []
    push = checks.get("git_push") or NOT_CHECKED
    if declared.get("board_io") == "git_mirror" and push.startswith("refused"):
        out.append({"capability": "board_io", "declared": "git_mirror", "observed": "git push " + push})
    if declared.get("repo_access") == "read_only_git" and push.startswith("ok"):
        out.append({"capability": "repo_access", "declared": "read_only_git", "observed": "git push " + push})
    return out


def _tool_evidence():
    from kitcore import board_store
    return {
        "create_session": ("spawn", "remote_session"),
        "Agent": ("delegate", "named_agent"),
        "invoke_subagent": ("delegate", "subagent"),
        "list_sessions": ("child_list", "session_api"),
        "TaskCreate": ("task_store", "runtime_todo"),
        "TodoWrite": ("task_store", "runtime_todo"),
        board_store.WRITE_TOOL: ("board_io", "artifact_mcp"),
    }


# the tool servers that drive the owner's own, signed-in Chrome (Claude in Chrome); Antigravity's Chrome is added when
# its verification run names its tools
USER_CHROME_TOOLS = ("claude-in-chrome",)


def _tools_compare(declared, names, complete):
    """The tools only the AI can see, as evidence of a capability: a tool whose value the profile does not declare
    contradicts it; with the complete list, a value the profile declares and no tool shows contradicts it too."""
    ev = _tool_evidence()
    seen = {}
    for n in names or []:
        if any(mark in str(n) for mark in USER_CHROME_TOOLS):   # a tool server driving the owner's own Chrome
            seen.setdefault("browser", set()).add("user_chrome")
            continue
        base = str(n).split("__")[-1]
        if base in ev:
            cap, val = ev[base]
            seen.setdefault(cap, set()).add(val)
    out = []
    for cap, vals in sorted(seen.items()):
        if declared.get(cap) not in vals:
            out.append({"capability": cap, "declared": declared.get(cap), "observed": sorted(vals)[0]})
    if complete:
        for cap in sorted(set(c for c, _ in ev.values())):
            want = declared.get(cap)
            if any(v == want for c, v in ev.values() if c == cap) and cap not in seen:
                out.append({"capability": cap, "declared": want, "observed": "no tool for it in this session"})
    return out


def _tier2_record(root, pl, checks, tools, failed):
    declared = dict(P.PLATFORM_PROFILES[pl])
    mism = _tier2_compare(declared, checks)
    if tools:
        mism += _tools_compare(declared, tools.get("names"), tools.get("complete"))
    return {"machine": _machine(), "platform": pl, "at": _now(), "checks": checks, "tools": tools or {},
            "failed": failed or [], "mismatches": mism}


def tier2(root, platform=None, reprobe=False):
    """The cached probes: git push access, gh's sign-in, the recorded tools. Probes again on a new machine, after a
    failure note, or when asked; otherwise reads run_dir()/probe.json."""
    pl = P.detect(platform)
    cur = _read(_probe_path(root))
    if cur and not reprobe and cur.get("machine") == _machine() and cur.get("platform") == pl and not cur.get("failed"):
        return cur
    checks = {"git_push": _git_push_check(root), "gh_auth": _gh_check()}
    rec = _tier2_record(root, pl, checks, cur.get("tools") if cur.get("machine") == _machine() else None, [])
    _write(_probe_path(root), rec)
    return rec


def note_failure(root, capability, why):
    """A capability's call failed: the next tier 2 run probes again (R1: re-checked only on failure)."""
    cur = _read(_probe_path(root))
    cur.setdefault("failed", []).append({"capability": capability, "why": str(why)[:200], "at": _now()})
    _write(_probe_path(root), cur)


def record_tools(root, names, platform=None, complete=False):
    """Step 0's entry point (P5.1b): the tools this AI session has, by name. `complete`: the whole list, so a tool the
    profile relies on and the list lacks is a mismatch too. Kept in run_dir()/probe.json under `tools`."""
    pl = P.detect(platform)
    cur = _read(_probe_path(root))
    checks = cur.get("checks") if cur.get("machine") == _machine() else None
    tools = {"names": sorted(set(str(n) for n in names or [])), "complete": bool(complete), "at": _now()}
    rec = _tier2_record(root, pl, checks or {"git_push": NOT_CHECKED, "gh_auth": NOT_CHECKED}, tools, cur.get("failed"))
    _write(_probe_path(root), rec)
    return rec


def cli(a, root):
    """`kit.py probe [--reprobe] [--tools a,b,c --complete] [--json]`."""
    if getattr(a, "tools", None):
        rec = record_tools(root, [t.strip() for t in a.tools.split(",") if t.strip()], complete=a.complete)
    else:
        rec = tier2(root, reprobe=a.reprobe)
    if getattr(a, "json", False):
        print(json.dumps(rec, indent=1, sort_keys=True))
        return 0
    print("probe (%s, %s, %s):" % (rec["platform"], rec["machine"], rec["at"]))
    for k, v in sorted((rec.get("checks") or {}).items()):
        print("- %s: %s" % (k, v))
    if rec.get("tools"):
        print("- tools recorded: %d (%s)" % (len(rec["tools"].get("names") or []),
                                             "the whole list" if rec["tools"].get("complete") else "part of the list"))
    print("\n".join(mismatch_lines(rec)) or "the profile holds")
    posted = post_mismatches([rec])
    if posted:
        print("posted for the owner: %s" % ", ".join(posted))
    return 0


# ---------------------------------------------------------------- tier 3
# R1's matrix (2026-12-02): the privacy of the platforms it placed; cost is left to the owner everywhere
KNOWN_PRIVACY = {"web": "private", "cli": "private", "agy": "private", "agy_web": "private", "cloud": "private",
                 "generic": "private", "arena": "shared_public"}


def policy(pl, cfg=None):
    """What only the owner says about a platform: config kit.platform_policy.<platform>.{privacy, cost}, else R1's
    privacy for a platform it placed, else `unconfirmed`. A value outside OWNER_FIELDS is no answer."""
    if cfg is None:
        try:
            cfg = common.config()
        except Exception:  # noqa: BLE001
            cfg = {}
    set_ = (((cfg or {}).get("kit") or {}).get("platform_policy") or {}).get(pl) or {}
    out = {}
    for field, vals in OWNER_FIELDS.items():
        v = set_.get(field) if field in set_ else (KNOWN_PRIVACY.get(pl) if field == "privacy" else None)
        out[field] = v if v in vals else UNCONFIRMED
    return out


def private_wait(post, pl, cfg=None):
    """'' when this step may run here; else why it waits: a step marked private runs only where the owner's privacy
    answer is `private` (R1 § 5: a new platform runs at once, private steps wait for his answer)."""
    if not (post or {}).get("private"):
        return ""
    pv = policy(pl, cfg)["privacy"]
    if pv == "private":
        return ""
    return ("this step is private and %s's privacy is %s: it waits until the owner sets "
            "kit.platform_policy.%s.privacy to \"private\" in .kit/config.json (or runs it on a private platform)" % (pl, pv, pl))


# ---------------------------------------------------------------- a mismatch is one board post for the owner
# signal: a question the owner has not answered in a week is still open on the board; its default only says what holds
MISMATCH_DEADLINE_DAYS = 7


def _board():
    """(read all posts, write one) through kit.py's board, or None where kit.py's board is not loaded."""
    try:
        from kitcore import steps as _steps
        return (lambda: _steps._all_posts(None)), _steps._board_write
    except Exception:  # noqa: BLE001
        return None


def _mismatch_post(pl, m):
    from datetime import timedelta
    keep = "Keep the profile as declared (the observation was wrong here)"
    return {
        "title": "%s: its profile says %s is %s, a session observed %s" % (pl, m["capability"], json.dumps(m["declared"]),
                                                                       json.dumps(m["observed"])),
        "body": ("P3.4e: a session on `%s` observed `%s` = %s; the platform's profile declares %s. The profile stays "
                 "as declared until you settle it: the profile was wrong (change its value in kitcore/platform.py), the "
                 "matrix lacks a value or a capability (add it), or the observation was wrong here."
                 % (pl, m["capability"], json.dumps(m["observed"]), json.dumps(m["declared"]))),
        "kind": "question", "column": "question", "status": "open", "from": "kit probe",
        "options": ["The profile was wrong: change it", "The matrix lacks a value or a capability: add it", keep],
        "default_option": keep,
        "deadline": (datetime.now(timezone.utc) + timedelta(days=MISMATCH_DEADLINE_DAYS)).strftime("%Y-%m-%d"),
        "platform": pl, "capability": m["capability"], "declared": m["declared"], "observed": m["observed"],
        "created_at": _now(),
    }


def post_mismatches(records):
    """One question post per (platform, capability) a record contradicts, id `cap-<platform>-<capability>`: never a
    second while one is open, never again once the owner settled it. Returns the ids written."""
    if not any(r.get("mismatches") for r in records or []):
        return []                                         # nothing to say: the board is not even read
    io = _board()
    if io is None:
        return []
    read, write = io
    try:
        have = read() or {}
    except Exception:  # noqa: BLE001
        return []
    out = []
    for rec in records or []:
        pl = rec.get("platform")
        for m in rec.get("mismatches") or []:
            pid = "cap-%s-%s" % (pl, m["capability"])
            if pid in have or pid in out:
                continue
            try:
                if write("set", "posts", pid, _mismatch_post(pl, m)):
                    out.append(pid)
            except Exception:  # noqa: BLE001
                continue
    return out


def post_pending(root, session=None):
    """`kit.py start`: the mismatches this session's tier 1 and this machine's tier 2 found, posted for the owner."""
    recs = [_read(_probe_path(root))]
    if session:
        recs.append(_read(os.path.join(common.session_dir(session, root), "observed.json")))
    return post_mismatches([r for r in recs if r.get("mismatches")])
