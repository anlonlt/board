"""kitcore.state: single source of truth for step status, 5-state view, stall rule, and landed fact (P1.3a/b).

Every distinct status value found on board-mirror (336 posts, 2026-12-06) normalizes here:
  - complete, completed, complete: landed at <sha>, done, done: ..., finished, merged, checked: ... -> Status.COMPLETE
  - closed, closed ..., dropped, superseded, abandoned, archived                                    -> Status.CLOSED
  - held, held: ..., on hold, paused, parked                                                        -> Status.HELD
  - stalled, stalled: ...                                                                           -> Status.STALLED
  - in progress, running, working                                                                   -> Status.IN_PROGRESS
  - planned, open, queued, ready to merge, waiting..., ''                                           -> Status.PLANNED
"""
import json
import os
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
# measured: 2026-12-05, the live board's 21 in-progress posts: the one live part (EM3) wrote 22 min ago, the dead ones
# 498 to 881 min ago; a session with no list to ask (web, no fresh list_sessions record) is dead past this quiet time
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


def row_status(row):
    """The stored status of a row that is not a post: a step's piece (a line of its `subtasks`: open, doing, done,
    dropped) or a ledger entry (active, proposed, ...); None if it has none. Kept here so every read of a `status`
    field is in state.py (B3, P3.4b)."""
    return row.get("status") if isinstance(row, dict) else None


def status(post):
    """Return canonical Status constant for a post dict or raw status string."""
    return parse_status(post).kind


def is_complete_status(raw):
    """True when a raw status string means complete/done/merged/landed (ignoring column)."""
    return bool(_COMPLETE_RE.match(str(raw or "").strip()))


def is_complete(post):
    """True when the post is complete/done/merged/landed (including 'complete: landed at <sha>')."""
    return status(post) == Status.COMPLETE


def post_branch(post):
    """The branch a post names in its own `branch` field, "" for none. Never proof.branch: that is the checkout `done`
    ran in (an orchestrator's step complete wrote its own branch there and land merged that)."""
    return str(post.get("branch") or "").strip() if isinstance(post, dict) else ""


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
    if kind == "timer":                       # N3 (R1j): a timer applies by itself at its time: a Default
        return "default"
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


def stalled(post, now=None, session_state="unknown", heartbeat_mins=None, stall_min=STALL_MIN, mins=None):
    """Single stall rule (P1.3b): replaces both 30-min (_train_lines) and 120-min (post_fact) rules. An open step (in
    progress, or stalled already) is stalled when its session ended, or when nothing says it lives (`unknown`: a web part
    with no fresh record) and it has been quiet `stall_min` or more, or there is no time to tell by. `mins`: the quiet
    time when the caller has a better one (a heartbeat). Returns (is_stalled, mins, reason)."""
    if not isinstance(post, dict) or status(str(post.get("status") or "")) not in (Status.IN_PROGRESS, Status.STALLED):
        return False, None, ""
    if mins is None:
        mins = quiet_minutes(post, now=now, heartbeat_mins=heartbeat_mins)
    if session_state in ("not running", "idle"):
        return True, mins, "its session ended"
    if session_state == "unknown" and (mins is None or mins >= stall_min):
        return True, mins, "no sign of its session for %s min" % (mins if mins is not None else "?")
    return False, mins, ""


def trunk_merge_regex(branch):
    """Single canonical trunk-merge regex (keeps trunk_fact's `(?! into)` guard; retires landed_on_trunk's looser one)."""
    b = re.escape(str(branch or ""))
    return re.compile(
        r"^Merge (?:remote-tracking )?branch '(?:origin/)?%s'(?! into)"
        r"|^Merge pull request #\d+ from [^/\s]+/%s$" % (b, b)
    )


# ---------------------------------------------------------------- the landed fact (P1.3b)
# One answer to "is this step's work on the trunk?", read from git, never from what a post says of itself. Resume, land,
# the facts pass, integrations and the trains all ask landed(); it replaced 15 functions in kit.py and kit/landing.py
# that answered it each their own way (Appendix D): the board said landed in one place and open in another.
LANDED_STATUS = "complete: landed at "       # the kit's word; post_gate allows it only with the `landed` commit
STALLED_STATUS = "stalled: "
CONTINUES_STATUS = "in progress: landed at %s, continues with %d planned piece%s"   # LC1
PROMPT_COMMIT = re.compile(r"^prompt\(")


def planned_pieces(post):
    """LC1: the pieces a step keeps for after its land (`kit.py sub <post> <n> --status planned`)."""
    subs = post.get("subtasks") if isinstance(post, dict) else None
    return [s for s in subs or [] if isinstance(s, dict) and str(s.get("status") or "").strip().lower() == "planned"]


def landed_fields(post, commit, now, **more):
    """LC1 (the owner, 2026-12-12: a part with planned pieces never ends at its land): the fields that stamp a step
    landed at `commit`. With no planned piece it is complete, in Done; with one it stays in progress, `continues` set,
    and its session goes on (gone: the stall rule makes resume print its relaunch line)."""
    n = len(planned_pieces(post))
    f = dict(more, landed=commit, landed_at=now)
    if os.environ.get("KIT_RUN_ID"):                     # RL1: the land run that stamped it (`kit.py runlog <id>`)
        f["landed_run"] = os.environ["KIT_RUN_ID"]
    if n:
        f.update(status=CONTINUES_STATUS % (commit[:9], n, "" if n == 1 else "s"), continues=True)
    else:
        f.update(status=LANDED_STATUS + commit[:9], continues=False)
    return f
GENERATED = (".kit/manifest.json", ".kit/artifact-files/")      # CL71: out of git; never a reason to review again
# measured: 2026-12-05, the live board: 8 of the 14 open steps stamped landed had no commit of their own (RA1)
OWN_COMMITS_SCAN = 200       # RA1: a branch's first-parent commits read to find the step's own (a part makes tens)
STAMPS_OK = os.path.join(".kit", "run", "stamps-ok-2.json")   # BT2: stamps found true (bump with the rule)
_CACHE = {}


def forget():
    """Drop what landed() read from git (after a fetch or an unshallow, or a test's new repository)."""
    _CACHE.clear()


# signal: the call's own exit decides; the timeout only stops a git call that hangs on the network
def _git(*a, root=None, timeout=60):
    return common.git(*a, cwd=root or common.root(), timeout=timeout)


def _trunk_ref(root=None):
    t = common.trunk()
    return ("origin/" + t) if _git("rev-parse", "-q", "--verify", "refs/remotes/origin/" + t, root=root).returncode == 0 else t


def _once(key, read):
    if key not in _CACHE:
        _CACHE[key] = read()
    return _CACHE[key]


def _epoch(ts):
    try:
        return int(datetime.fromisoformat(str(ts or "").strip().replace("Z", "+00:00")).timestamp())
    except (TypeError, ValueError):
        return None


def _subject(sha, root=None):
    return _git("show", "-s", "--format=%s", sha, root=root).stdout.strip()


def _names(subj, p, pid="", strict=False):
    """The commit subject names the step. Loose (RA1): its part as a word (CL89, LW1) or its post id. Strict (BT2): it
    starts with its part ("CL48: ...", "Land CL48 (...)", "Merge cl44: ..."), never inside a longer name (LR1 in
    "RED-LR1-LEAN-RESUME-3: ..."), or it is the save hook's checkpoint(<its post>)."""
    part = str(p.get("part") or "").strip()
    if strict:
        if subj.startswith("checkpoint(") and pid and subj.startswith("checkpoint(%s)" % pid):
            return True
        return bool(part) and re.match(r"^(?:Land |Merge )?%s(?![A-Za-z0-9]|-[A-Za-z0-9])" % re.escape(part), subj, re.I) is not None
    if part and re.search(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(part), subj, re.I):
        return True
    return bool(pid) and pid in subj


def _trunk_reads(kind, root=None):
    """The trunk reads every step shares, once per trunk tip: its merges [(merged, subject)], its own first-parent line
    {sha}, its non-merge commits [(sha, epoch, subject)], and whether this clone holds its whole history."""
    if kind == "full":   # BT2: a shallow clone's ancestry stops at its boundary, so an older commit reads off the trunk
        return _once(("full", root), lambda: _git("rev-parse", "--is-shallow-repository", root=root).stdout.strip() != "true")
    tref = _trunk_ref(root)
    tip = _git("rev-parse", "-q", "--verify", tref + "^{commit}", root=root).stdout.strip()

    def read():
        if not tip:
            return [] if kind != "line" else set()
        if kind == "merges":
            rows = [ln.partition("\t") for ln in _git("log", tip, "--merges", "--first-parent", "-n", "3000",
                                                      "--format=%P%x09%s", root=root).stdout.splitlines()]
            return [(par.split()[1], subj) for par, _, subj in rows if len(par.split()) >= 2]
        if kind == "line":
            return set(_git("rev-list", "--first-parent", "-n", "3000", tip, root=root).stdout.split())
        rows = []   # signal: git's own exit decides; the timeout only stops a log that hangs (0.1 s for 1982 commits)
        # signal: a local git log (no network) of one branch tip; the number only cuts a hung git
        for ln in _git("log", "--no-merges", "--format=%H%x09%ct%x09%s", tip, root=root, timeout=120).stdout.splitlines():
            sha, ct, subj = (ln.split("\t", 2) + ["", ""])[:3]
            if ct.isdigit():
                rows.append((sha, int(ct), subj))
        return rows
    return _once((kind, root, tip), read)


def landed(post, pid="", root=None, seen=None):
    """P1.3b: the landed fact of one step (`post`, its id `pid`) in this repository, or in the checkout at `root`.
    `seen`: the commit its review read (default: the post's `review_commit`). Each part is read from git on first use."""
    return Landed(post, pid, root, seen)


class Landed:
    """What git says of one step's work. The fact: `on_trunk`, `commit`, `how` (or `why_not`), `newer` (its own commits
    after the commit its review read, not on the trunk). Its stamp: `stamp` (True / False / None: the post's `landed`
    stamp holds a commit of its own / holds none / nothing here to tell by), `restamp` (the fields that correct a false
    stamp, or {}). The rest: `off` (its own commits on its branch the trunk lacks), `own` (its branch's newest own
    commit when on the trunk), `integrated` (an integration's commit holding its work), `open` (an open step's commit
    on the trunk: shown landed in the trains, never stalled)."""

    def __init__(self, post, pid="", root=None, seen=None):
        self.p = post if isinstance(post, dict) else {}
        self.pid = str(pid or "")
        self.root = root
        self.here = root is None or os.path.realpath(root) == os.path.realpath(common.root())
        self.seen = str(self.p.get("review_commit") or "") if seen is None else str(seen or "")
        self._got = {}

    # ---- git, for this step
    def _on(self, c):
        return bool(c) and _git("cat-file", "-e", c + "^{commit}", root=self.root).returncode == 0 and \
            _git("merge-base", "--is-ancestor", c, _trunk_ref(self.root), root=self.root).returncode == 0

    def _tip(self, br):
        if not br:
            return ""
        return _git("rev-parse", "-q", "--verify", "refs/remotes/origin/%s^{commit}" % br, root=self.root).stdout.strip() \
            or _git("rev-parse", "-q", "--verify", "refs/heads/%s^{commit}" % br, root=self.root).stdout.strip()

    def _branch(self):
        """CL87: the one branch a step works on: its own, else the one it was planned from (`work_branch`)."""
        return str(self.p.get("branch") or "").strip() or str(self.p.get("work_branch") or "").strip()

    def _saved(self, k):
        return str((self.p.get(k) if isinstance(self.p.get(k), dict) else {}).get("sha") or "").strip()

    def _own_commits(self, ref, br="", named=None):
        """RA1: the step's own commits in `ref` ([sha]), or None when the post has no launch time to tell them by. Own:
        on `ref`'s first-parent line, no merge, made after the launch, naming the step, never a prompt(...) commit. On a
        shared branch (the trunk, an orch-... branch, the one it was planned from) only a commit naming it is its own."""
        p = self.p
        since = _epoch(p.get("launched_at") or p.get("created_at"))
        if since is None or not ref:
            return None
        br = br or self._branch()
        if named is None:
            trunk = common.trunk()
            named = (not br or br in (trunk, "main", "master") or br.startswith("orch")
                     or br != str(p.get("branch") or "").strip())
        saved = set()                                   # what the part saved itself (checkpoint, done's proof) is its own
        for k in ("checkpoint", "proof"):
            c = self._saved(k)
            if c and _git("cat-file", "-e", c + "^{commit}").returncode == 0:
                saved |= set(_git("rev-list", "--first-parent", "--no-merges", "-n", str(OWN_COMMITS_SCAN), c).stdout.split())
        own = []
        rows = _git("log", "--first-parent", "--no-merges", "-n", str(OWN_COMMITS_SCAN), "--format=%H%x09%ct%x09%s", ref).stdout
        for ln in rows.splitlines():
            sha, ct, subj = (ln.split("\t", 2) + ["", ""])[:3]
            if not ct.isdigit() or int(ct) <= since or subj.startswith("prompt("):
                continue
            if _names(subj, p, self.pid) or sha in saved or not (named or sha in _trunk_reads("line")):
                own.append(sha)                         # on the trunk's own line (committed there): named only
        return own

    def _own_on(self):
        """BT2: the step's own commits on the trunk, newest first: what it saved itself (checkpoint, proof, the commit its
        review read, an integration's commit naming it) and every trunk commit naming it since its launch."""
        if "own_on" not in self._got:
            p, root, out = self.p, self.root, []
            for c in (self._saved("checkpoint"), self._saved("proof")):
                if c and self._on(c) and not PROMPT_COMMIT.match(_subject(c, root)):   # IG1's proof: a prompt commit
                    out.append(_git("rev-parse", c + "^{commit}", root=root).stdout.strip() or c)
            ic = str((p.get("integrated") if isinstance(p.get("integrated"), dict) else {}).get("commit") or "").strip()
            if ic and self._on(ic):
                subj = _subject(ic, root)
                if subj and not PROMPT_COMMIT.match(subj) and _names(subj, p, self.pid):
                    out.append(_git("rev-parse", ic + "^{commit}", root=root).stdout.strip() or ic)
            rc = str(p.get("review_commit") or "").strip()
            if rc and self._on(rc) and not PROMPT_COMMIT.match(_subject(rc, root)):
                out.append(rc)
            since = _epoch(p.get("launched_at") or p.get("created_at"))
            if since is not None:
                out += [sha for sha, ct, subj in _trunk_reads("commits", root)
                        if ct > since and not PROMPT_COMMIT.match(subj) and _names(subj, p, self.pid, strict=True)]
            uniq = list(dict.fromkeys(c for c in out if c))
            when = lambda c: int(_git("show", "-s", "--format=%ct", c, root=root).stdout.strip() or 0)   # noqa: E731
            self._got["own_on"] = sorted(uniq, key=when, reverse=True)
        return self._got["own_on"]

    def _holds_own(self, sha):
        """BT2: a commit on the trunk holds the step's work: it names the step ("Land CL48 (...)"), never a prompt(...)
        one; or it is an integration's squash naming it; or its history holds a commit of the step's own (BW1 was
        stamped at its own launch's prompt commit, before any work)."""
        subj = _subject(sha, self.root)
        if subj and not PROMPT_COMMIT.match(subj) and _names(subj, self.p, self.pid, strict=True):
            return True
        it = self.p.get("integrated") if isinstance(self.p.get("integrated"), dict) else {}
        if str(it.get("commit") or "").strip() and sha.startswith(str(it["commit"]).strip()[:9]) and \
                subj and not PROMPT_COMMIT.match(subj) and _names(subj, self.p, self.pid):
            return True                                 # an integration's squash naming it ("IA1: integrate OF1 ...")
        return any(c == sha or _git("merge-base", "--is-ancestor", c, sha, root=self.root).returncode == 0
                   for c in self._own_on())

    def _own_work(self, sha):
        """BT1: never the trunk's prompt commit a new branch starts from, nor a commit made before its post was."""
        if not sha:
            return False
        when, _, subj = _git("show", "-s", "--format=%cI%x09%s", sha, root=self.root).stdout.strip().partition("\t")
        if not when or PROMPT_COMMIT.match(subj):
            return False
        made = common.utc(str(self.p.get("created_at") or ""))
        return not made or (common.utc(when) or "") >= made

    # ---- the fact
    def _fact(self):
        """(commit, how or why not, newer). Any way counts: an integration's commit (IA1's squash), the commit its review
        read (CL70), the landed stamp, its branch's tip (a hand merge), a trunk merge naming its branch; never while its
        branch holds own commits after them the trunk lacks (EM3: landed once, worked on since), unless its review said
        `continue` (CL71) or an integration said its work is in."""
        if "fact" in self._got:
            return self._got["fact"]
        p, root, here = self.p, self.root, self.here
        res = None
        it = p.get("integrated") if isinstance(p.get("integrated"), dict) else {}
        if str(it.get("state") or "") == "on the trunk" and self._on(str(it.get("commit") or "")) and \
                (not here or self.integrated):          # RA1: IA1 took BD2's prompt commit as its work
            res = (str(it["commit"]), "integrated (%s)" % (it.get("by") or "an integration"), [])
        br = post_branch(p)
        tip = self._tip(br)
        seen = self.seen if self.seen and self._on(self.seen) and (not here or self._holds_own(self.seen)) else ""
        if res is None and tip and not self._on(tip):
            anchor, how = (seen, "the commit its review read is on the trunk") if seen else \
                (self._named_merge(br), "a trunk merge names %s" % br)
            if anchor:                                  # CL71: on the trunk at what was reviewed or merged
                tref = _trunk_ref(root)
                newer = [c for c in _git("rev-list", "--no-merges", tip, "^" + anchor, "^" + tref, root=root).stdout.split()
                         if c and not self._generated_only(c)]
                if not newer or str(p.get("review") or "").strip().lower() == "continue":
                    res = (anchor, how, newer)
                else:
                    res = ("", "%d commit(s) on %s after %s, not on the trunk" % (len(newer), br, anchor[:9]), newer)
            else:
                n = _git("rev-list", "--count", tip, "^" + _trunk_ref(root), root=root).stdout.strip()
                res = ("", "branch %s has %s commit(s) not on the trunk" % (br, n or "?"), [])
        if res is None:
            res = self._fact_on_trunk(br, tip, seen)
        self._got["fact"] = res
        return res

    def _fact_on_trunk(self, br, tip, seen):
        p, here = self.p, self.here
        ck = self._saved("checkpoint")
        if ck and not self._on(ck):                     # its own last saved work is not there (a branch at another's commit)
            return "", "its checkpoint %s is not on the trunk" % ck[:9], []
        stamp = str(p.get("landed") or "").strip()
        if stamp and self._on(stamp) and self._own_work(stamp) and (not here or self.stamp is not False):
            return stamp, "landed", []
        if seen and self._own_work(seen):
            return seen, "the commit its review read is on the trunk", []
        mine = lambda c: not here or self._own_commits(c, br) != []   # noqa: E731  RA1: the step's own commits
        worked = p.get("proof") or p.get("checkpoint") or p.get("review_commit")
        if tip and worked and self._own_work(tip) and mine(tip):
            return tip, "its branch %s is on the trunk" % br, []
        merged = self._named_merge(br)
        if merged:
            return merged, "a trunk merge names %s" % br, []
        return "", "no commit of its own on the trunk", []

    def _named_merge(self, br):
        """The newest trunk merge whose subject names the step's branch and that holds its own work, or ""."""
        if not br:
            return ""
        rx = trunk_merge_regex(br)
        for merged, subj in _trunk_reads("merges", self.root):
            if rx.search(subj) and self._own_work(merged) and (not self.here or self._own_commits(merged, br) != []):
                return merged
        return ""

    def _generated_only(self, sha):
        """CL71: the commit changes only generated files: never a reason to review again."""
        files = _git("diff-tree", "--no-commit-id", "--name-only", "-r", "--root", sha, root=self.root).stdout.split()
        return all(any(f == g or (g.endswith("/") and f.startswith(g)) for g in GENERATED) for f in files if f)

    @property
    def commit(self):
        return self._fact()[0]

    @property
    def on_trunk(self):
        return bool(self.commit)

    @property
    def how(self):
        return self._fact()[1] if self.commit else ""

    @property
    def why_not(self):
        return "" if self.commit else self._fact()[1]

    @property
    def newer(self):
        return list(self._fact()[2])

    # ---- the stamp
    @property
    def stamp(self):
        """RA1: whether the post's `landed` stamp holds a commit of the step's own (None: no stamp, or nothing to tell
        by). A false stamp is one resume wrote when the branch had nothing of its own yet. Read once per post and stamp."""
        p = self.p
        sha = str(p.get("landed") or "").strip()
        if not sha:
            return None

        def read():
            if _git("cat-file", "-e", sha + "^{commit}").returncode != 0:
                return None                             # this clone cannot tell: kept as written
            if _git("merge-base", "--is-ancestor", sha, _trunk_ref()).returncode != 0:
                # not on the trunk at all (LW1's, 2026-12-05); BT2: a shallow clone cannot tell (its history stops)
                return False if _trunk_reads("full") else None
            if str(p.get("review_commit") or "") == sha and not PROMPT_COMMIT.match(_subject(sha)):
                return True                             # the commit its review read (BT2: IG1's review read a prompt commit)
            br = self._branch()                         # off its branch's own line (a trunk commit): named only
            tip = self._tip(br)
            line = tip and sha in _git("rev-list", "--first-parent", "-n", str(OWN_COMMITS_SCAN), tip).stdout.split()
            own = self._own_commits(sha, br, named=None if line else True)
            return None if own is None else (bool(own) or self._holds_own(sha))
        return _once(("stamp", self.pid, str(p.get("part") or ""), sha), read)

    @property
    def restamp(self):
        """BT2: the fields that undo a false landed stamp on a post the status facts do not read (complete, held,
        planned), or {}: re-stamped at the step's newest own commit on the trunk, cleared when it has none; a status
        naming the false commit names the true one (or says stalled). Never on a shallow clone."""
        p, root = self.p, self.root
        sha = str(p.get("landed") or "").strip()
        ok = _stamps(root)
        key = "%s %s" % (self.pid, sha)
        if not sha or key in ok or not _trunk_reads("full", root):
            return {}                                   # a commit holding its work on the trunk always will
        if _git("cat-file", "-e", sha + "^{commit}", root=root).returncode != 0:
            return {}                                   # this clone cannot tell: kept as written
        if self._on(sha) and self._holds_own(sha):
            _stamps(root, add=key)
            return {}
        own = self._own_on()
        new = own[0] if own else ""
        fields = {"landed": new}
        st = str(p.get("status") or "").strip()
        if st.lower().startswith(LANDED_STATUS):
            fields["status"] = (LANDED_STATUS + new[:9]) if new else \
                STALLED_STATUS + "its landed stamp %s held none of its own work; no commit of its own on the trunk" % sha[:9]
        if new:
            fields["landed_by"] = "kit: re-stamped at its own newest commit on the trunk (the stamp %s held none of its work)" % sha[:9]
            fields["landed_at"] = common.now_z()
        return fields

    # ---- the rest
    @property
    def off(self):
        """BT2: the step's own commits on its branch the trunk lacks: work done since a landing, or never landed."""
        br = self._branch()
        tip = self._tip(br) if self.here else ""
        if not tip or self._on(tip):
            return []
        return [c for c in (self._own_commits(tip, br) or []) if not self._on(c)]

    @property
    def own(self):
        """RA1: its branch's newest own commit when on the trunk (all its own work landed), else "". On a shared branch
        (GT2 on orch6) the tip never lands whole, its own commits do."""
        br = self._branch()

        def read():
            tip = self._tip(br)
            own = (self._own_commits(tip, br) or []) if tip else []
            return own[0] if own and _git("merge-base", "--is-ancestor", own[0], _trunk_ref()).returncode == 0 else ""
        return _once(("own", self.pid, br), read)

    @property
    def integrated(self):
        """RA1: the trunk commit an integration (IA1) recorded for the step, when on the trunk and holding its work: a
        squash leaves no ancestry to read (QU1 was integrated squashed), so its post's record is the word for it."""
        it = self.p.get("integrated") if isinstance(self.p.get("integrated"), dict) else {}
        c = str(it.get("commit") or "").strip()
        if it.get("state") != "on the trunk" or not c:
            return ""
        if not (_git("cat-file", "-e", c + "^{commit}").returncode == 0 and
                _git("merge-base", "--is-ancestor", c, _trunk_ref()).returncode == 0):
            return ""
        subj = _git("log", "-1", "--format=%s", c).stdout.strip()
        named = _names(subj, self.p) and not subj.startswith("prompt(")     # IA1's "integrate QU1 ... squashed"
        return c if named or Landed(self.p)._holds_own(c) else ""   # BT2: GT1's at a CL16 commit

    @property
    def open(self):
        """RA1: the trunk commit of a step whose own work is on the trunk while its post is still open (in progress or
        planned), or "": shown as such in the trains, never as quiet, stalled or to relaunch (the owner, 2026-12-04:
        CL89, BW1, CL81, GT1, LW1 had landed and resume called them stalled)."""
        p = self.p
        st = str(p.get("status") or "").lower()
        if post_state(p) in ("done", "closed", "held") or not ("progress" in st or st == "planned"):
            return ""
        stamp = str(p.get("landed") or "")
        if stamp and self.stamp is not False:
            return stamp                                # None: nothing here to tell by, kept as written
        return self.integrated or (self.own if "progress" in st else "")   # trains print before land stamps it


def _stamps_path(root=None):
    return os.path.join(common.run_dir(), "stamps-ok-2.json") if root is None else os.path.join(root, STAMPS_OK)


def _stamps(root=None, add=""):
    """BT2: the stamps found true, kept in run_dir() (a cache: a lost file only means they are checked again)."""
    path = _stamps_path(root)
    ok = _once(("stamps", path), lambda: _read_stamps(path))
    if add and add not in ok:
        ok.add(add)
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w") as fh:
                json.dump({"ok": sorted(ok)}, fh)
        except OSError:
            pass
    return ok


def _read_stamps(path):
    try:
        with open(path) as fh:
            return set(json.load(fh).get("ok") or [])
    except (OSError, ValueError, AttributeError):
        return set()
