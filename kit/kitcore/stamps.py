"""kitcore.stamps (P3.1f, audit 2 #7; P3.9): a landed stamp is the step's own work, and a "built into PX" note is proved.

Audit 2 (2026-12-08) found five posts closed against something other than their own branch: ls1 "complete" at a merge
of the trunk into sw1, st1 "complete: landed at" EM3's commit, cl66, bg1 and r9 "held: built into PX" with none of their
branch's functions on the trunk. BT2's stamp check reads only the `landed` field and commit subjects; this reads the
branch itself. `check` gives the fields that correct one post, with the reason, or None; `follow_facts` (`kit.py
facts`) writes them. Every read is git's: the branch's own commits since it left the trunk, `git cherry` (a patch
taken by cherry-pick or rebase still counts as its own), and the branch's lines in the stamp's tree (a squash landing
keeps them, so it is never called false). P3.9 (owner, 2026-12-09): "built into PX" is proved by the plan, never by the
old branch's function names (a simpler rewrite read as "not built", `ow1`): PX is done on the trunk, its post complete
or on the trunk (`integrated`), or its row in the trunk's plan table done.
"""
import re

from kitcore import common
from kitcore import state as _state

STAMP_IN_STATUS = re.compile(r"landed at ([0-9a-f]{7,40})\b")
BUILT_INTO = re.compile(r"^held:\s*built into\s+([^(;,]+?)\s*(?:[(;,]|$)", re.I)
CORRECTED = ("stalled: its landed stamp", "held: not built into")
PLAN_FILES = ("docs/CLEANUP-PLAN.md", "PLAN.md", "docs/PLAN.md")   # the plan's status table, read at the trunk


def _git(root, *a):
    # signal: local git log and cherry (no network) over one step's commits; the number only cuts a hung git
    return common.git(*a, cwd=root, timeout=120)


def _ref(root, name):
    for r in ("refs/remotes/origin/%s" % name, "refs/heads/%s" % name):
        sha = _git(root, "rev-parse", "-q", "--verify", r + "^{commit}").stdout.strip()
        if sha:
            return sha
    return ""


_PART_SUBJ = re.compile(r"^(?:Land |Merge )?(?:review |checkpoint\()?(CR-[\w-]+|[A-Za-z]{1,4}\d{1,3}[a-z]?)\b")


def branch_work(root, br, trunk, pid="", part="", since=None):
    """(tip, base, [(own commit, its epoch)]) of the step's branch: its non-merge commits since it left the trunk, made after its
    launch (`since`, epoch), less what is another step's: its save-hook checkpoint (bt1's branch held ls4's after BT1
    had landed), a prompt(...) commit, a commit whose subject starts with another part or a review (on a branch several
    steps shared: feat/streamline-doctor-memory held R7's, A2's and CR-r5-2's after M5 to M8 had landed)."""
    tip, tref = _ref(root, br), _ref(root, trunk)
    if not (tip and tref):
        return "", "", []
    base = _git(root, "merge-base", tip, tref).stdout.strip()
    if not base:
        return tip, "", []
    own = []
    for ln in _git(root, "log", "--no-merges", "--format=%H%x09%ct%x09%s", "%s..%s" % (base, tip)).stdout.splitlines():
        sha, ct, subj = (ln.split("\t", 2) + ["", ""])[:3]
        m = re.match(r"^checkpoint\(([^)]*)\)", subj)
        if (m and m.group(1) != pid) or subj.startswith("prompt(") or (since is not None and ct.isdigit() and int(ct) < since):
            continue
        n = _PART_SUBJ.match(subj)
        if n and not m and part and n.group(1).lower() != part.lower():
            continue
        if not _named_for(br, part, pid) and not m and not _state._names(subj, {"part": part}, pid):
            continue                                 # a shared branch: only a commit naming the step is its own
        own.append((sha, int(ct) if ct.isdigit() else 0))
    return tip, base, own


def _named_for(br, part, pid):
    """The branch is the step's own: its name is the part's or the post's (cl66, red-resume-attached-boar)."""
    b, pt = br.lower().split("/")[-1], part.lower()
    return bool(b) and ((pt and (pt in b or b in pt)) or (pid and pid.lower().startswith(b)))


def held_in(root, sha, tip, base, own):
    """How many of the branch's own commits `sha` holds: reachable from it, or the same patch (`git cherry`)."""
    plus = {ln[2:].strip() for ln in _git(root, "cherry", sha, tip, base).stdout.splitlines() if ln.startswith("+ ")}
    return sum(1 for c, _ in own if c not in plus)


def before(root, sha, own):
    """The own commits made before the stamp's commit: a stamp is judged on them; later ones are newer work (BT2)."""
    t = _git(root, "show", "-s", "--format=%ct", sha).stdout.strip()
    return [c for c, ct in own if not t.isdigit() or ct <= int(t)]


def plan_status(root, trunk, step):
    """The status cell of `step`'s row in the trunk's plan table (`| P3.4 | ... | done |`), or "" when no plan names it."""
    tref = _ref(root, trunk)
    row = re.compile(r"^\|\s*%s\s*\|.*\|\s*([^|]*?)\s*\|\s*$" % re.escape(step), re.M | re.I)
    for f in PLAN_FILES:
        m = row.search(_git(root, "show", "%s:%s" % (tref, f)).stdout) if tref else None
        if m:
            return m.group(1)
    return ""


def built_done(root, trunk, px, posts=None):
    """(proved, what was read): PX is done on the trunk: its post complete or on the trunk, or its plan row done.
    "P4.1 + P5.2" is proved when each is; the first not done is named."""
    parts = [x.strip() for x in re.split(r"\s*(?:\+|&|\band\b)\s*", px) if x.strip()]
    if len(parts) > 1:
        for x in parts:
            ok, read = built_done(root, trunk, x, posts)
            if not ok:
                return False, "%s: %s" % (x, read)
        return True, ""
    for qid, q in (posts or {}).items():
        if isinstance(q, dict) and not q.get("removed") and px.lower() in (qid.lower(), str(q.get("part") or "").lower()):
            it = q.get("integrated") if isinstance(q.get("integrated"), dict) else {}
            ok = _state.parse_status(q).kind == _state.Status.COMPLETE or str(it.get("state") or "") == "on the trunk"
            return ok, "its post: %s" % (_state.parse_status(q).raw.strip()[:40] or "no status")
    st = plan_status(root, trunk, px)
    return st.lower().startswith("done"), ("the plan: %s" % st[:40]) if st else "neither the board nor the plan names it"


def lines_in(root, sha, base, tip):
    """(found, total): the lines the branch adds (12+ characters) that the same file holds at `sha`: a squash or a
    rebuild that kept the branch's text."""
    found = total = 0
    cur, text = None, None
    for ln in _git(root, "diff", "--unified=0", "%s..%s" % (base, tip)).stdout.splitlines():
        if ln.startswith("+++ "):
            cur = ln[6:] if ln.startswith("+++ b/") else None
            text = _git(root, "show", "%s:%s" % (sha, cur)).stdout if cur else ""
        elif ln.startswith("+") and cur and len(ln[1:].strip()) >= 12:
            total += 1
            found += ln[1:].strip() in (text or "")
    return found, total


def check(p, pid="", root=None, trunk=None, posts=None):
    """The fields that correct post `p`'s false landed stamp or unproved "built into" note, with the reason; or None.
    `posts`: the board, where PX of "built into PX" may be a step's post."""
    if not isinstance(p, dict) or p.get("removed"):
        return None
    st = _state.parse_status(p).raw.strip()
    if st.startswith(CORRECTED):
        return None
    it = p.get("integrated") if isinstance(p.get("integrated"), dict) else {}
    if str(it.get("state") or "") == "on the trunk":
        return None                                  # IA1 said where its work is, with the commit
    m = STAMP_IN_STATUS.search(st)
    stamp = str(p.get("landed") or "").strip() or (m.group(1) if m else "")
    built = BUILT_INTO.match(st)
    if not (stamp and _state.parse_status(p).kind == _state.Status.COMPLETE) and not built:
        return None
    br = str(p.get("branch") or "").strip() or str(p.get("work_branch") or "").strip()
    root = root or common.root()
    trunk = trunk or common.trunk()
    if built and not stamp:
        px = built.group(1).strip()
        ok, read = built_done(root, trunk, px, posts)
        if ok:
            return None
        why = "not built into %s: not done on the trunk (%s)%s" % (px, read, "; its work: branch %s" % br if br else "")
        return {"why": why, "fields": {"status": "held: " + why, "built_into_unproved": {"px": px, "at": common.now_z()}}}
    since = _state._epoch(p.get("launched_at") or p.get("created_at"))
    key = "p31f %s %s %s" % (pid, stamp, _ref(root, br) if br else "")   # P3.9: a stamp found true stays true for this tip
    if key in _state._stamps(root):                  # (BT2's cache): the branch is not read again
        return None
    tip, base, own = branch_work(root, br, trunk, pid, str(p.get("part") or ""), since) if br else ("", "", [])
    if not own:
        if tip:                                      # none of its own on this tip: the trunk only moves on, so it stays none
            _state._stamps(root, add=key)
        return None                                  # no branch here, or no work of its own on it: nothing to tell by
    sha = _git(root, "rev-parse", "-q", "--verify", stamp + "^{commit}").stdout.strip()
    if not sha:
        return None
    subj = _git(root, "show", "-s", "--format=%s", sha).stdout.strip()
    if held_in(root, sha, tip, base, own) or _state._names(subj, p, pid, strict=True):
        _state._stamps(root, add=key)
        return None                                  # a commit of its own is in it (a relaunch's later launch time too)
    found, total = lines_in(root, sha, base, tip)
    if total and found * 2 >= total:
        _state._stamps(root, add=key)
        return None                                  # a squash landing: the branch's text is in the stamp's tree
    t = _git(root, "show", "-s", "--format=%ct", sha).stdout.strip()
    if since is not None and t.isdigit() and int(t) < since:   # st1: EM3's commit, before st1 was launched
        why = "its landed stamp %s was made before the step was launched, so it holds none of its work (%d commits of %s)" % (
            stamp[:9], len(own), br)
    elif before(root, sha, own):
        why = "its landed stamp %s held none of its own work (git cherry: 0 of %d commits of %s; %d of %d of its lines there)" % (
            stamp[:9], len(before(root, sha, own)), br, found, total)
    else:
        return None                                  # every own commit came after it: newer work, BT2's to say
    return {"why": why, "fields": {"status": "stalled: %s; its work: branch %s" % (why, br), "landed": "",
                                   "landed_undone": {"sha": stamp[:9], "at": common.now_z(), "why": why}}}
