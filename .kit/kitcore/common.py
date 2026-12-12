"""kitcore.common: paths, config reads, time/text helpers, one git wrapper, run_dir(), ensure_full_history() (P1.1)."""
import glob
import json
import os
import re
import subprocess
from datetime import datetime, timedelta, timezone

_PKG_DIR = os.path.dirname(os.path.abspath(__file__))
_PARENT = os.path.dirname(_PKG_DIR)
# When installed under .kit/kitcore/, parent is .kit and repo root is one level up.
# When imported from source kit/kitcore/, parent is kit and repo root is one level up.
# D34: a kit run from the merged tree's copy (kitcore/merged_kit.py) works on the repository it was started in
ROOT = os.environ.get("KIT_REPO_ROOT") or os.path.dirname(_PARENT)
CONFIG = {}
BRANCH = "board-mirror"
STAMPS = ("created_at", "read_at", "delivered_at", "arrived_at", "updated_at")
OVERLAP = timedelta(hours=1)

_root_getter = None
_config_getter = None


RESUME_WRITES_NOTHING = "resume writes nothing"   # read_only()'s refusal names it (a test compares it, D21)

def register_root_getter(fn):
    """Allow scripts/kit.py to keep legacy `kit.ROOT` test patches visible to kitcore modules."""
    global _root_getter
    _root_getter = fn


def register_config_getter(fn):
    """Allow scripts/kit.py to keep legacy `kit.CONFIG` test patches visible to kitcore modules."""
    global _config_getter
    _config_getter = fn


def root():
    return _root_getter() if _root_getter is not None else ROOT


def configure(path):
    """Load config JSON (`--config <path>`) and update BRANCH, STAMPS, OVERLAP."""
    global CONFIG, BRANCH, STAMPS, OVERLAP
    with open(path, encoding="utf-8") as fh:
        CONFIG = json.load(fh)
    f, mi = CONFIG.get("fields", {}), CONFIG.get("mirror", {})
    BRANCH = mi.get("branch", BRANCH)
    STAMPS = tuple([f.get("created", "created_at")] + list(f.get("later_stamps", STAMPS[1:])))
# signal: a sync re-reads from one hour before its cursor; docs are keyed by id, so a re-read doc replaces itself
# and the overlap only covers a write stamped late by a clock or a slow request
    OVERLAP = timedelta(hours=mi.get("overlap_hours", 1))
    return CONFIG


def config(repo_root=None):
    """Read `.kit/config.json` from repo_root (default `root()`), falling back to CONFIG."""
    r = repo_root or root()
    try:
        with open(os.path.join(r, ".kit", "config.json"), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        c = _config_getter() if _config_getter is not None else CONFIG
        return c or {}


def cfg(path, default=None, repo_root=None):
    """Read a dotted config path like 'kit.main_branch' from `.kit/config.json`."""
    cur = config(repo_root)
    for part in str(path).split("."):
        if not isinstance(cur, dict) or part not in cur:
            return default
        cur = cur[part]
    return default if cur is None else cur


def trunk(cfg_dict=None, repo_root=None):
    """The configured trunk branch name (default 'main')."""
    c = config(repo_root) if cfg_dict is None else (cfg_dict or {})
    k = c.get("kit") if isinstance(c, dict) else None
    val = (k.get("main_branch") if isinstance(k, dict) else None) or "main"
    return str(val)


OWNER_TALKS = ("chat", "board")


def owner_talks(cfg_dict=None, repo_root=None):
    """W2: where the owner talks to the lead: `board` (comments, so a clerk carries them) or `chat` (no clerk).
    `kit.owner_talks` when set, else what `kit.parts.clerk` said before it (off: chat)."""
    c = config(repo_root) if cfg_dict is None else (cfg_dict or {})
    k = c.get("kit") if isinstance(c, dict) and isinstance(c.get("kit"), dict) else {}
    v = str(k.get("owner_talks") or "").strip().lower()
    if v in OWNER_TALKS:
        return v
    parts = k.get("parts") if isinstance(k.get("parts"), dict) else {}
    return "chat" if parts.get("clerk") is False else "board"


def run_dir(repo_root=None):
    """Decision D6: shared run state directory ($KIT_RUN_DIR or <root>/.kit/run)."""
    env_dir = os.environ.get("KIT_RUN_DIR")
    if env_dir:
        return env_dir
    return os.path.join(repo_root or root(), ".kit", "run")


def session_dir(sid, repo_root=None):
    """Decision D6: per-session state directory under run_dir()/s/<session_id>/."""
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", str(sid or "default")).strip("_") or "default"
    return os.path.join(run_dir(repo_root), "s", safe)


# measured: 2026-12-04, the board changes inside 92 of 100 fifteen-minute stretches while people work (1093 timestamps;
# measure_limits.py board_gaps): a read older than 15 minutes has most likely missed a change
READ_MAX_AGE_MIN = 15


def read_stamp(repo_root=None):
    """CL28/CL30, audit 2 #12: run_dir()/brief/last, written by every read of the board (`kit.py resume`, `start`,
    `artifact read`)."""
    return os.path.join(run_dir(repo_root), "brief", "last")


def stamp_read(repo_root=None):
    """A read of the board ran: stamp it (never fails)."""
    p = read_stamp(repo_root)
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(now_z() + "\n")
    except OSError:
        pass


def stale_read(repo_root=None, role=""):
    """The orchestrator answers the owner only from a fresh read of the board, on every runtime (P4.1b): the reason a
    reply is refused, or "" (not the orchestrator, or a read younger than kit.brief.max_age_min)."""
    role = str(role or os.environ.get("KIT_ROLE") or "").strip().lower()
    if role != "orchestrator":
        return ""
    try:
        cap = float(cfg("kit.brief.max_age_min", READ_MAX_AGE_MIN, repo_root))
    except (TypeError, ValueError):
        cap = float(READ_MAX_AGE_MIN)
    try:
        import time
        age = (time.time() - os.path.getmtime(read_stamp(repo_root))) / 60.0
    except OSError:
        age = None
    if age is not None and age <= cap:
        return ""
    return ("NOT SENT: you answer the owner only from a fresh read of the board (CL28, P4.1b). Last read: %s. Run "
            "`python3 -I .kit/kit.py resume --role orchestrator` (agy: board_resume) first, answer from it, and "
            "`python3 -I .kit/kit.py find <words>` for what he refers to; then send again." % (
                "never" if age is None else "%d min ago (more than %d)" % (age, cap)))


def read_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def load_dir(d, coll):
    out = {}
    for f in glob.glob(os.path.join(d, coll, "*.json")):
        with open(f, encoding="utf-8") as fh:
            out[os.path.basename(f)[:-5]] = json.load(fh)
    return out


def write_doc(path, doc):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1, sort_keys=True)
        fh.write("\n")


def iso(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00")[:19]).replace(tzinfo=timezone.utc)


def zstamp(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def kit_commit(root):
    """The kit in force in `root` (owner, 2026-12-10: "track kit version in use and in the failure logs"): the
    manifest's `_kit_commit` sha, as install.py wrote it; else the last commit that changed .kit/kitcore; '' if none."""
    try:
        with open(os.path.join(root, ".kit", "manifest.json"), encoding="utf-8") as fh:
            v = str(json.load(fh).get("_kit_commit") or "").split()
        if v:
            return v[0][:12]
    except (OSError, ValueError):
        pass
    r = git("log", "-1", "--format=%h", "--", ".kit/kitcore", ".kit/kit.py", cwd=root)
    return r.stdout.strip() if r.returncode == 0 else ""


# R8 (the owner, 2026-12-12: "Output should never be cut"): a failure's output keeps its cause in front and its whole
# text in a log whose path is said (D8, D19); a message is never a blind tail
SAID_CHARS = 600   # signal: the longest message a session reads whole at a glance (the send cap is 600 too)
SAID_CAUSE_MIN = 200   # signal: room kept for the cause lines beside a long log path; the cause decides, never the path
CAUSE = re.compile(r"(?i)^\s*(?:\[?(?:FAIL|ERROR|RED ON MAIN|STOP)\]?\b|  FAIL |remote:|error:|fatal:|refused|"
                   r"[A-Za-z_.]*(?:Error|Exception)\b|AssertionError|NOT (?:LANDED|READY)|STOPPED)")


def said(text, cap=SAID_CHARS, where=None):
    """`text` as a message: itself when it fits in `cap`; else its cause lines first (failures, errors, the server's
    `remote:` lines, an exception), then where the whole output is (written to `where`, by default a log under
    .kit/run/logs/). Never a tail that drops the cause."""
    text = str(text or "").strip()
    if len(text) <= cap:
        return text
    lines = text.splitlines()
    cause = [ln.strip() for ln in lines if CAUSE.match(ln)] or [ln.strip() for ln in lines if ln.strip()][-1:]
    path = where or os.path.join(os.environ.get("KIT_RUN_DIR") or os.path.join(root(), ".kit", "run"), "logs",
                                 "said-%s-%d.log" % (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"), os.getpid()))
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")
        whole = "the whole output (%d lines): %s" % (len(lines), path)
    except OSError as e:
        whole = "the whole output could not be written (%s): %d lines" % (e, len(lines))
    head, out = "", []
    for c in dict.fromkeys(cause):            # each cause line once, in order, as many as fit beside the path
        if len(head) + len(c) + len(" | ") > max(cap - len(whole), SAID_CAUSE_MIN) and out:
            out.append("(+%d more cause lines in the log)" % (len(dict.fromkeys(cause)) - len(out)))
            break
        out.append(c)
        head = " | ".join(out)
    return "%s; %s" % (" | ".join(out), whole)


def now_z():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def utc(ts):
    """An ISO time as UTC 'YYYY-MM-DDTHH:MM:SSZ' (comparable as text); '' if unreadable."""
    try:
        t = datetime.fromisoformat(str(ts).strip().replace("Z", "+00:00"))
    except ValueError:
        return ""
    if t.tzinfo is None:
        t = t.replace(tzinfo=timezone.utc)
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def slug(s, n=40):
    return re.sub(r"[^a-z0-9]+", "-", str(s).lower()).strip("-")[:n].strip("-") or "x"


def short(s, n):
    s = re.sub(r"\s+", " ", str(s or "")).strip()
    return s if len(s) <= n else s[:n - 1].rstrip() + "\u2026"


# orch15 (2026-12-12): the web's git proxy takes pushes to refs/heads/ only (HTTP 403 on refs/kit/*, refs/notes/*), so the
# kit's own refs (claims, flaky marks, green notes) live on the remote as branches under this prefix; locally they keep
# their own names. Every push and fetch of one goes through remote_ref (tests/test_ld_land_only.py's lint holds it).
REMOTE_REFS = "refs/heads/kit-refs/"


def remote_ref(ref):
    """Where a kit ref lives on the remote: refs/kit/land/x -> refs/heads/kit-refs/kit/land/x (a branch every git host
    and proxy takes); any other ref as it is."""
    return REMOTE_REFS + ref[len("refs/"):] if ref.startswith(("refs/kit/", "refs/notes/")) else ref


# P3.2c, made one refusal (R1j, the owner 2026-12-12: "why an observation instead of action ?"): `resume` writes
# nothing. Twice a change made it fetch or draw anyway; read_only() makes every git call that would write refuse, here,
# the one path kitcore's git goes through (B1), whatever new code resume reaches.
READ_ONLY = {"on": False}
_READS = {"rev-parse", "log", "show", "diff", "status", "for-each-ref", "ls-tree", "ls-files", "merge-base", "rev-list",
          "cat-file", "ls-remote", "describe", "blame", "grep", "shortlog", "show-ref", "name-rev", "var", "symbolic-ref",
          "check-ignore", "diff-tree", "diff-index", "count-objects", "remote", "branch", "config", "notes", "worktree",
          "stash", "version", "help", "--version", "cherry", "check-ref-format", "archive", "hash-object", "merge-tree"}
_WRITE_FORMS = {"branch": ("-d", "-D", "-m", "-M", "-c", "-C", "-f", "--force", "--delete", "--move", "--set-upstream-to",
                           "-u", "--unset-upstream"),
                "config": ("--add", "--unset", "--unset-all", "--replace-all", "--rename-section", "--remove-section"),
                "notes": ("add", "append", "copy", "edit", "merge", "remove", "prune"),
                "worktree": ("add", "remove", "prune", "move", "lock", "unlock", "repair"),
                "stash": ("push", "pop", "apply", "drop", "clear", "save", "store", "create"),
                "remote": ("add", "remove", "rm", "rename", "set-url", "set-head", "set-branches", "prune", "update"),
                "symbolic-ref": ("-d", "--delete")}


def read_only():
    """From now on in this process, a git call that writes refuses (resume)."""
    READ_ONLY["on"] = True


def git_writes(args):
    """True when this git command line would write: a command outside the read set, or a write form of one in it."""
    a = [x for x in args if x]
    while a and a[0] in ("-c",):
        a = a[2:]
    if not a:
        return False
    cmd, rest = a[0], a[1:]
    if cmd not in _READS:
        return True
    if cmd == "hash-object":
        return "-w" in rest
    if cmd == "archive":
        return any(x == "-o" or x.startswith("--output") for x in rest)
    if cmd == "config":
        # signal: a name and a value: `git config k v` (two operands) writes, `git config k` reads
        return any(x in _WRITE_FORMS["config"] for x in rest) or len([x for x in rest if not x.startswith("-")]) >= 2
    if cmd == "symbolic-ref":
        # signal: a name and a value: `git config k v` (two operands) writes, `git config k` reads
        return any(x in _WRITE_FORMS[cmd] for x in rest) or len([x for x in rest if not x.startswith("-")]) >= 2
    if cmd == "branch":
        return any(x in _WRITE_FORMS[cmd] for x in rest) or (bool(rest) and not any(x.startswith("-") for x in rest))
    if cmd in ("notes", "worktree", "stash", "remote"):
        words = [x for i, x in enumerate(rest) if not x.startswith("-") and not (i and rest[i - 1] == "--ref")]
        sub = words[0] if words else ""
        return sub in _WRITE_FORMS[cmd]
    return False


# signal: the call's own exit decides; the timeout only stops a git call that hangs on the network
def git(*args, cwd=None, check=False, timeout=60, text=True, **kw):
    """Single git subprocess wrapper for kitcore modules. Under read_only(), a call that writes is refused (exit 1)."""
    if READ_ONLY["on"] and git_writes(args):
        err = "refused: %s (P3.2c); `kit.py start` makes this call: git %s" % (RESUME_WRITES_NOTHING, " ".join(args))
        if check:
            raise subprocess.CalledProcessError(1, ["git"] + list(args), "", err)
        return subprocess.CompletedProcess(["git"] + list(args), 1, "" if text else b"", err if text else err.encode())
    target = cwd if cwd is not None else root()
    argv = ["git", "-C", target] + list(args)
    return subprocess.run(argv, capture_output=True, text=text, check=check, timeout=timeout, **kw)


def git_stream(*args, cwd=None):
    """A git process with pipes both ways (`cat-file --batch`): the caller feeds stdin from a thread and reads stdout."""
    target = cwd if cwd is not None else root()
    return subprocess.Popen(["git", "-C", target] + list(args), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL)


# signal: the unshallow fetch's own exit decides; the number only stops a fetch that stalls, and the message says so
def ensure_full_history(repo_root=None, timeout=900):
    """TS1: ensure this clone has full git history (unshallow if shallow).
    Returns '' when full or successfully unshallowed, else an error message."""
    target = repo_root or root()
    # signal: a local git query (no network) that answers at once in a sound repo; the number only cuts a hung one
    r = git("rev-parse", "--is-shallow-repository", cwd=target, timeout=30)
    if r.returncode != 0 or r.stdout.strip() != "true":
        return ""
    try:
        f = git("fetch", "-q", "--unshallow", "origin", cwd=target, timeout=timeout)
    except subprocess.TimeoutExpired:
        return "a shallow clone, and `git fetch --unshallow origin` gave no answer in %d s" % timeout
    # signal: the same local git query after the unshallow fetch; the number only cuts a hung one
    again = git("rev-parse", "--is-shallow-repository", cwd=target, timeout=30)
    if f.returncode == 0 and again.stdout.strip() == "false":
        return ""
    return "a shallow clone, and `git fetch --unshallow origin` failed: %s" % (
        (f.stderr or f.stdout).strip() or "no reason given"
    )
