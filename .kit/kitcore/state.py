"""kitcore.state: single source of truth for step status, 5-state view, stall rule, and landed fact (P1.3a/b).

Every distinct status value found on board-mirror (336 posts, 2026-12-06) normalizes here:
  - complete, completed, complete: landed at <sha>, done, done: ..., finished, merged, checked: ... -> Status.COMPLETE
  - closed, closed ..., dropped, superseded, abandoned, archived                                    -> Status.CLOSED
  - held, held: ..., on hold, paused, parked                                                        -> Status.HELD
  - stalled, stalled: ...                                                                           -> Status.STALLED
  - in progress, running, working                                                                   -> Status.IN_PROGRESS
  - planned, open, queued, ready to merge, waiting..., ''                                           -> Status.PLANNED
"""
import re
from dataclasses import dataclass
from datetime import datetime, timezone

from kitcore import common


class Status:
    PLANNED = "planned"
    IN_PROGRESS = "in progress"
    STALLED = "stalled"
    HELD = "held"
    COMPLETE = "complete"
    CLOSED = "closed"


# DESIGN-PRINCIPLES § 12: the 5 owner-facing states (colours never disagree with status).
VIEW_STATES = ("you", "running", "default", "done", "later")

# Single stall threshold (minutes), unifying post_fact (120) and _train_lines (previously 30).
STALL_MIN = 120

_COMPLETE_RE = re.compile(
    r"^\s*(?:complete|completed|done|finished|merged|shipped|checked)\s*(?:$|[:;,.\-(])",   # "done step A; ..." is not
    re.I,
)
_LANDED_AT_RE = re.compile(r"complete:\s*landed\s+at\s+([0-9a-f]{7,40})\b", re.I)
_CLOSED_RE = re.compile(
    r"^\s*(?:closed|dropped|superseded|abandoned|archived|removed)\b",
    re.I,
)
_HELD_RE = re.compile(r"^\s*(?:held|on[ -]?hold|hold|paused|parked)\b", re.I)
_STALLED_RE = re.compile(r"^\s*stalled\b", re.I)
_PROGRESS_RE = re.compile(r"^\s*(?:in[ -]?progress|running|working)\b", re.I)


@dataclass(frozen=True)
class StatusInfo:
    kind: str
    landed_at: str = ""
    raw: str = ""


@dataclass(frozen=True)
class Landed:
    on_trunk: bool
    commit: str = ""
    how: str = ""
    newer: tuple = ()
    why_not: str = ""


def parse_status(post):
    """Normalize a post dict (or raw status string) into StatusInfo(kind, landed_at, raw)."""
    if isinstance(post, dict):
        raw = str(post.get("status") or "").strip()
        col = str(post.get("column") or "").strip().lower()
        landed_sha = str(post.get("landed") or "").strip()
    else:
        raw = str(post or "").strip()
        col = ""
        landed_sha = ""
    m_land = _LANDED_AT_RE.search(raw)
    sha = (m_land.group(1) if m_land else "") or landed_sha
    if col == "done" or _COMPLETE_RE.match(raw):
        return StatusInfo(Status.COMPLETE, landed_at=sha, raw=raw)
    if _CLOSED_RE.match(raw):
        return StatusInfo(Status.CLOSED, landed_at=sha, raw=raw)
    if _HELD_RE.match(raw):
        return StatusInfo(Status.HELD, landed_at="", raw=raw)
    if _STALLED_RE.match(raw):
        return StatusInfo(Status.STALLED, landed_at="", raw=raw)
    if _PROGRESS_RE.match(raw) or "progress" in raw.lower():
        return StatusInfo(Status.IN_PROGRESS, landed_at="", raw=raw)
    return StatusInfo(Status.PLANNED, landed_at="", raw=raw)


def status(post):
    """Return canonical Status constant for a post dict or raw status string."""
    return parse_status(post).kind


def is_complete_status(raw):
    """True when a raw status string means complete/done/merged/landed (ignoring column)."""
    return bool(_COMPLETE_RE.match(str(raw or "").strip()))


def is_complete(post):
    """True when the post is complete/done/merged/landed (including 'complete: landed at <sha>')."""
    return status(post) == Status.COMPLETE


def is_closed(post):
    """True when the post is finished or closed (complete, done, merged, closed, dropped, removed)."""
    if isinstance(post, dict) and post.get("removed"):
        return True
    return status(post) in (Status.COMPLETE, Status.CLOSED)


def status_rank(st):
    """Monotonic rank used by keep_newer() so a status is never lowered on merge (0=planned..3=closed)."""
    s = str(st or "").strip().lower()
    if not s:
        return None
    k = status(s)
    if k in (Status.COMPLETE, Status.CLOSED):
        return 3
    if "review" in s:
        return 2
    if k in (Status.IN_PROGRESS, Status.HELD, Status.STALLED) or s in ("doing", "blocked"):
        return 1
    return 0 if s in ("planned", "open", "todo", "queued") else None


def post_state(post):
    """Legacy 6-state label (done | closed | held | you | running | idle) backed by Status.
    Shared by kit.step_state() and kit_cards.post_state() so both always agree."""
    if not isinstance(post, dict):
        k = status(post)
        return {Status.COMPLETE: "done", Status.CLOSED: "closed", Status.HELD: "held",
                Status.IN_PROGRESS: "running"}.get(k, "idle")
    col = str(post.get("column") or "").strip().lower()
    raw = str(post.get("status") or "").strip()
    if col == "done" or _COMPLETE_RE.match(raw):
        return "done"
    if _CLOSED_RE.match(raw):
        return "closed"
    if _HELD_RE.match(raw):
        return "held"
    if _STALLED_RE.match(raw):
        return "idle"
    if col in ("question", "todo"):
        return "you"
    return "running" if _PROGRESS_RE.match(raw) or "progress" in raw.lower() else "idle"


def view(post):
    """DESIGN-PRINCIPLES § 12: map any post to one of the 5 owner-facing states:
    you | running | default | done | later."""
    if not isinstance(post, dict):
        return "done" if is_closed(post) else "later"
    if is_closed(post):
        return "done"
    col = str(post.get("column") or "").strip().lower()
    kind = str(post.get("kind") or "").strip().lower()
    if col in ("question", "todo") or kind == "question":
        has_default = bool(str(post.get("default_option") or post.get("default") or "").strip())
        has_due = bool(str(post.get("deadline") or post.get("due") or "").strip())
        return "default" if (has_default and has_due) else "you"
    st = status(post)
    if st == Status.IN_PROGRESS:
        return "running"
    if st == Status.STALLED:
        return "you"
    return "later"


def quiet_minutes(post, now=None, heartbeat_mins=None):
    """Minutes since the post's last activity (updated_at / created_at / optional heartbeat_mins)."""
    if not isinstance(post, dict):
        return None
    ts = common.utc(str(post.get("updated_at") or post.get("created_at") or ""))
    if not ts:
        return None
    ref_now = now or datetime.now(timezone.utc)
    if isinstance(ref_now, str):
        ref_now = common.iso(ref_now)
    dt = datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    mins = max(0, int((ref_now - dt).total_seconds() // 60))
    if heartbeat_mins is not None:
        mins = min(mins, int(heartbeat_mins))
    return mins


def stalled(post, now=None, session_state="unknown", heartbeat_mins=None, stall_min=STALL_MIN):
    """Single stall rule (P1.3b): replaces both 30-min (_train_lines) and 120-min (post_fact) rules.
    Returns (is_stalled, mins, reason)."""
    if not isinstance(post, dict) or status(post) != Status.IN_PROGRESS:
        return False, None, ""
    mins = quiet_minutes(post, now=now, heartbeat_mins=heartbeat_mins)
    if session_state in ("not running", "idle"):
        return True, mins, "its session ended (%s)" % session_state
    if session_state == "unknown" and mins is not None and mins >= stall_min:
        return True, mins, "no sign of its session for %d min" % mins
    return False, mins, ""


def trunk_merge_regex(branch):
    """Single canonical trunk-merge regex (keeps trunk_fact's `(?! into)` guard; retires landed_on_trunk's looser one)."""
    b = re.escape(str(branch or ""))
    return re.compile(
        r"^Merge (?:remote-tracking )?branch '(?:origin/)?%s'(?! into)"
        r"|^Merge pull request #\d+ from [^/\s]+/%s$" % (b, b)
    )
