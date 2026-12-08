"""kitcore.probe: the capability matrix measured, not only declared (P3.4e, R1's three tiers, 33bba337d).

A platform's profile (kitcore.platform) says what its runtime can do. A session observes what it can see of itself, and
a difference is a fact for the owner, never a silent change of behaviour (report, never replace): nothing here writes
PLATFORM_PROFILES, and caps() keeps answering from the profile (the local board answering stays its one live value).

  Tier 1, every session (the SessionStart hook; no network, no tokens): observe(), then tier1() writes
      session_dir(sid)/observed.json and returns one line per mismatch, none when the profile holds.
  Tier 2, cached per machine (`kit.py probe [--reprobe]`; the first run on a machine, after a capability's call failed,
      or asked): git push access and `gh auth status`, in run_dir()/probe.json; a probe that cannot run says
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
    repo = declared.get("repo_access")
    if "git" in obs:
        if repo in ("all_local", "attached_git") and not obs["git"]:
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
