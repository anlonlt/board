"""kitcore.owner_view: W1/W3, the owner's view in his words (`kit.py status`) and his ways per platform (`kit.py prefs`).

W1 (the owner, 2026-12-10: "how could a user know then what resume and everything tells its agent, and whats next as a
job, train, etc."): one read of the board in plain words and the 5 states of DESIGN-PRINCIPLES § 12 (state.view): what
waits on him (each question's default and when it applies), what runs (step, stage, items n of m), what is next per
goal, the last landings and their verdicts. The page's Home reads the same fields, so page and command never disagree.
W3 (the owner, 2026-12-10: "automatically saved preferences on how a user likes to work on each platform"): his ways,
one file per machine beside the board token (D3), keyed by platform; asked once, changed by saying so."""
import json
import os
import re
from datetime import datetime, timedelta, timezone

from kitcore import state as _state

# signal: W1's bar (CLEANUP-PLAN W1: "under 40 lines on the live board"); each section names this many, the rest counted
SHOWN = 6
# signal: the owner's phone (W3's measure: 12 items show in a drawer); a line he reads at a glance
WIDTH = 110
LAST = 3            # signal: W1 names "the last landings": the newest three, the rest are on the board

WORDS = {           # DESIGN-PRINCIPLES § 12, in his words
    "you": "waits on you",
    "default": "default applies by itself",
    "running": "running",
    "done": "done",
    "later": "later",
}


def _cut(text, width=WIDTH):
    t = " ".join(str(text or "").split())
    return t if len(t) <= width else t[:width - 1].rstrip() + "…"


def _ts(text):
    try:
        return datetime.strptime(str(text or "")[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _now(now=None):
    if isinstance(now, datetime):
        return now
    return _ts(now) or datetime.now(timezone.utc)


_REL = re.compile(r"^\s*(\d+)\s*(min|m|h|d)\w*\s*$", re.I)


def due_at(q):
    """When a question's default applies: its deadline as an ISO time, or `N min|h|d` after the question was asked;
    None when the board gives no time to tell by (I6: said plainly, never guessed)."""
    raw = str((q or {}).get("deadline") or (q or {}).get("due") or "").strip()
    if not raw:
        return None
    at = _ts(raw)
    if at:
        return at
    m = _REL.match(raw)
    born = _ts((q or {}).get("created_at"))
    if not m or not born:
        return None
    n, unit = int(m.group(1)), m.group(2).lower()
    return born + {"min": timedelta(minutes=n), "m": timedelta(minutes=n), "h": timedelta(hours=n),
                   "d": timedelta(days=n)}[unit]


def _when(at, now):
    if at is None:
        return "no due time on the board"
    mins = int((at - now).total_seconds() // 60)
    stamp = at.strftime("%m-%d %H:%M UTC")
    if mins < 0:
        return "%s (passed: applies at the lead's next turn)" % stamp
    return "%s (in %s)" % (stamp, ("%d min" % mins) if mins < 120 else ("%d h" % (mins // 60)))


def _steps(posts):
    for pid, p in sorted((posts or {}).items()):
        if isinstance(p, dict) and not str(pid).startswith("_") and not p.get("removed"):
            yield pid, p


def _name(pid, p):
    part = str(p.get("part") or "").strip()
    title = str(p.get("title") or pid).strip()
    return ("%s %s" % (part, title)) if part and not title.startswith(part) else title


def _items(p):
    subs = [s for s in (p.get("subtasks") or []) if isinstance(s, dict)]
    if not subs:
        return ""
    done = sum(1 for s in subs if str(_state.row_status(s) or "").lower() in ("done", "drop", "dropped"))
    return "items %d of %d" % (done, len(subs))


def _changed(p, since):
    return since is None or (_ts(p.get("updated_at") or p.get("created_at")) or since) > since


def _section(head, rows, more):
    out = ["## %s (%d)" % (head, len(rows))]
    out += rows[:SHOWN] or ["- nothing"]
    if len(rows) > SHOWN:
        out.append("- %d more: %s" % (len(rows) - SHOWN, more))
    return out


def status_lines(posts, now=None, since=None, goals=None):
    """W1: the owner's view as lines. `since`: only what changed after it (W3's `--since-last`). `goals`: {train: goal}
    (default: each `_train-<id>` record's goal)."""
    now = _now(now)
    posts = posts or {}
    if goals is None:
        goals = {str(k)[len("_train-"):]: str(v.get("goal") or "") for k, v in posts.items()
                 if str(k).startswith("_train-") and isinstance(v, dict) and _state.row_status(v) != "closed"}
    wait, run, landed = [], [], []
    by_train = {}
    for pid, p in _steps(posts):
        v = _state.view(p)
        fresh = _changed(p, since)
        if v in ("you", "default") and fresh:
            if str(p.get("column") or "") == "question" or str(p.get("kind") or "") == "question":
                d = str(p.get("default_option") or p.get("default") or "").strip()
                tail = (" · %s, default \"%s\"" % (_when(due_at(p), now), _cut(d, 45))) if d else " · no default: needs your answer"
                wait.append("- [%s] %s%s" % (WORDS[v], _cut(p.get("title") or pid, 55), tail))
            else:
                wait.append(_cut("- [%s] %s: stopped, needs a relaunch or your word" % (WORDS[v], _name(pid, p))))
        elif v == "running" and fresh:
            bits = [b for b in (("stage " + str(p.get("stage"))) if p.get("stage") else "", _items(p)) if b]
            run.append(_cut("- [running] %s%s" % (_name(pid, p), (" · " + ", ".join(bits)) if bits else "")))
        if v == "done" and (p.get("landed_at") or p.get("landed")) and fresh:
            landed.append((str(p.get("landed_at") or p.get("done_at") or ""), pid, p))
        t = str(p.get("train") or "").strip().lower()
        if t and v not in ("done",):
            by_train.setdefault(t, []).append((str(p.get("created_at") or ""), pid, p, v))
    nxt = []
    for t in sorted(by_train):
        rows = sorted(by_train[t])
        ahead = [r for r in rows if r[3] == "later"]
        busy = sum(1 for r in rows if r[3] == "running")
        if since is not None and not any(_changed(r[2], since) for r in rows):
            continue                                     # --since-last: a goal none of whose steps changed is not said
        goal = _cut(goals.get(t) or t, 50)
        what = ("next: %s" % _cut(_name(ahead[0][1], ahead[0][2]), 50)) if ahead else "nothing planned next"
        nxt.append(_cut("- [later] %s: %s%s" % (goal, what, (" (%d running)" % busy) if busy else "")))
    landed.sort(reverse=True)
    lands = []
    for at, pid, p in landed[:LAST]:
        verdict = str(p.get("verdict") or "").strip()
        lands.append(_cut("- [done] %s %s%s" % (at[5:10] or "", _name(pid, p), (" · " + verdict) if verdict else "")))
    head = "# Where things stand, %s" % now.strftime("%Y-%m-%d %H:%M UTC")
    if since is not None:
        head += " (what changed since %s)" % since.strftime("%m-%d %H:%M UTC")
    out = [head]
    out += _section("Waits on you", wait, "the board's questions, or `kit.py resume`")
    out += _section("Running", run, "`kit.py resume`")
    out += _section("Next, per goal", nxt, "`kit.py trains list`")
    out += _section("Last landings", lands[:LAST], "the board's Done") if lands or since is None else []
    return out


# ---------------------------------------------------------------- W3: his ways, per platform

PREF_KEYS = {"talk": ("chat", "board"), "view": ("page", "terminal", "chat", "none")}


def prefs_path():
    """~/.config/board-kit/prefs.json (machine-level, beside the board token, D3)."""
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "board-kit", "prefs.json")


def prefs_read():
    try:
        with open(prefs_path(), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def prefs_for(platform):
    """His ways on one platform: {talk, view, clerk} (clerk derived: on only where he talks on the board), or {}
    when never asked there."""
    d = (prefs_read().get(str(platform or "")) or {})
    if not isinstance(d, dict) or not d:
        return {}
    out = {k: d[k] for k in PREF_KEYS if d.get(k) in PREF_KEYS[k]}
    if "talk" in out:
        out["clerk"] = out["talk"] == "board"
    return out


def prefs_asked(platform):
    """True once his ways were recorded on this platform: never asked twice."""
    return bool(prefs_for(platform))


def prefs_set(platform, **values):
    """Record his ways on `platform` (he said so, or the wizard asked once). Returns (ok, message)."""
    platform = str(platform or "").strip()
    if not platform:
        return False, "prefs: no platform to record under"
    bad = ["%s=%s (one of %s)" % (k, v, "|".join(PREF_KEYS.get(k, ()))) for k, v in values.items()
           if k not in PREF_KEYS or v not in PREF_KEYS[k]]
    if bad:
        return False, "prefs: not recorded: " + ", ".join(bad)
    d = prefs_read()
    cur = d.get(platform) if isinstance(d.get(platform), dict) else {}
    cur.update(values)
    d[platform] = cur
    path = prefs_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(d, fh, indent=2, sort_keys=True)
    os.replace(tmp, path)
    return True, "prefs: on %s, %s" % (platform, ", ".join("%s %s" % kv for kv in sorted(cur.items())))


def prefs_lines(platform):
    got = prefs_for(platform)
    if not got:
        return ["prefs: nothing recorded on %s yet (asked once: `kit.py prefs set talk=chat|board view=page|terminal|chat|none`)"
                % platform]
    return ["prefs on %s: he talks in %s, views on %s, clerk %s" % (platform, got.get("talk", "-"), got.get("view", "-"),
                                                                     "on" if got.get("clerk") else "off")]


# ---------------------------------------------------------------- W3: --since-last

def seen_path(run_dir):
    return os.path.join(run_dir, "status-seen.json")


def last_seen(run_dir):
    try:
        with open(seen_path(run_dir), encoding="utf-8") as fh:
            return _ts(json.load(fh).get("at"))
    except (OSError, ValueError, AttributeError):
        return None


def mark_seen(run_dir, now=None):
    os.makedirs(run_dir, exist_ok=True)
    with open(seen_path(run_dir), "w", encoding="utf-8") as fh:
        json.dump({"at": _now(now).strftime("%Y-%m-%dT%H:%M:%SZ")}, fh)
