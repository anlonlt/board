"""kitcore.compact: the board's posts read compact, search, and the board source and its git copy (P3.4b piece 15; was kitpy_compact.py)"""
import argparse
import json
import os
import re
import shutil
import sqlite3
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from kitcore import common as _common
from kitcore import config_sync as _config_sync
from kitcore import doctor as _doctor
from kitcore import state as _state
from kitcore.landing import K
from kitcore import board_git as _board_git
from kitcore import board_store as _board_store
from kitcore import posts as _posts
from kitcore import steps as _steps


# ---------------------------------------------------------------- CL33: open work goes to the board before it leaves memory
_DEFAULT = re.compile(r"\bDefault:\s*(.*?)(?:\s+·\s+deadline\s+(\d{4}-\d\d-\d\d))?\s*$", re.S)
_DEADLINE = re.compile(r"·\s*deadline\s+(\d{4}-\d\d-\d\d)\s*$")


def _norm_text(s):
    return re.sub(r"[^a-z0-9]+", " ", str(s or "").lower()).strip()


class _LocalBoard:
    """The board compact posts to: this repo's board through board_cli (the local copy on an Artifact board, written
    to the Artifact by `kit.py artifact post <id>`, CL91)."""

    def __init__(self, db_path=None):
        self.db_path = db_path
        self.artifact = bool(_board_git.artifact_here())

    def posts(self):
        return _steps._all_posts(self.db_path)

    def write(self, pid, doc):
        return _steps._board_write("set", "posts", pid, doc)

    def comment(self, cid, doc):
        return _steps._board_write("set", "comments", cid, doc)

    def has_comment(self, cid):
        return cid in _load_board_docs(os.path.join(K("ROOT"), "board-mirror-missing"), db_path=self.db_path)[1]

    def sent(self, pid):
        if not self.artifact:
            return True
        posts, comments = _load_board_docs(os.path.join(K("ROOT"), "board-mirror-missing"), db_path=self.db_path)
        if pid in comments:
            return _board_git._read_json(_board_git._base_path("comments", pid)) == comments.get(pid)
        return _board_git._read_json(_board_git._base_path("posts", pid)) == posts.get(pid)

    def push_hint(self):
        return ("`python3 -I .kit/kit.py artifact post <id>` for each (its pinned write, CL91)") if self.artifact else ""


def _await_point(lines, mem_rel, fname, today, since=None):
    """One awaits point -> its question post (CL33): its text, default (the one-tap answer), deadline, workstream,
    the date the point was written (`since`), and for an OVERDUE point that the default applies and where.
    The workstream is a field, never the part or train: as a part it made pseudo-trains and false 'blocks' (O54)."""
    import hashlib
    s = " ".join(x.strip() for x in lines)
    m = _doctor._AWAIT_POINT.match(s)
    ws = m.group(1).strip() if m else ""
    rest = s[m.end():].strip() if m else s[2:].strip()
    md = _DEFAULT.search(rest)
    text = rest[:md.start()].strip() if md else rest
    default = (md.group(1).strip() if md else "")
    dl = _DEADLINE.search(rest)
    deadline = dl.group(1) if dl else ""
    if not md and dl:
        text = rest[:dl.start()].strip()
    ref = ""
    mref = re.search(r"\s+[\u2014\u2013]\s+(.*)$", default)   # its trailing reference: "— board E11-window", "— `docs/..` §"
    if mref:
        default, ref = default[:mref.start()].strip(), mref.group(1).strip()
    overdue = bool(deadline and deadline < today)
    where = "%s/state/%s.md" % (mem_rel, ws) if ws else "%s/%s" % (mem_rel, fname)
    body = [text, "", "Default: %s · deadline %s%s" % (default or "(none written)", deadline or "(none)",
                                                      " · workstream %s" % ws if ws else "")]
    if overdue:
        body += ["", "**OVERDUE** (deadline %s passed): the default applies (%s); record it where it acts: `%s`."
                 % (deadline, default or "none written", where)]
    if ref:
        body += ["", "Reference: %s" % ref]
    if not since:
        body += ["", "Written: date unknown (no commit dates this line in this clone)."]
    body += ["", "The point as written in `%s/%s` (archived by `kit.py compact`; answer here):" % (mem_rel, fname),
             "", "> " + s]
    now = _steps._now_z()
    title = text or s
    if len(title) > 200:
        title = title[:200].rsplit(" ", 1)[0]
        if title.count("(") > title.count(")"):
            title = title[:title.rfind("(")].rstrip()
        title += "\u2026"
    doc = {"title": title, "kind": "question", "column": "question", "status": "open",
           "workstream": ws, "default": default, "deadline": deadline, "body": "\n".join(body),
           "source": "%s/%s" % (mem_rel, fname), "source_key": hashlib.sha1(_norm_text(s).encode()).hexdigest()[:12],
           "from": "kit compact", "created_at": since or now, "posted_at": now}
    if not since:
        doc["date_unknown"] = True     # never now, never a date guessed from the text (O54)
    if default:
        doc["default_option"] = default
        doc["options"] = [default, "Something else (reply under this post)"]
    if overdue:
        doc["overdue"] = True
    pid = "aw-%s-%s" % (_posts._slug(ws or "point", 16), _posts._slug(text, 32))
    return pid, doc, s


_STOP = set("the a an of in on at to for and or is are be it its this that with by from as do does did not no yes "
            "which what when how who why should can will we he she they them his her our your my me i you yours it's "
            "there here then than but so if into onto out up down over under about also just only".split())


def _sig_words(s):
    return {w for w in _norm_text(s).split() if len(w) >= 3 and w not in _STOP}


def _point_dates(base, path):
    """Each line of an awaits file -> the ISO date its last change was committed (git blame); {} outside git."""
    try:
        r = _common.git("blame", "--line-porcelain", "--", os.path.relpath(path, base), cwd=base, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return {}
    if r.returncode != 0:
        return {}
    # a shallow clone's cut is not when a line was written (O54: every point "17h old"); nor is an uncommitted line
    cut = set()
    try:
        sp = _common.git("rev-parse", "--git-path", "shallow", cwd=base, timeout=10).stdout.strip()
        sp = sp if os.path.isabs(sp) else os.path.join(base, sp)
        if os.path.isfile(sp):
            cut = {x.strip() for x in open(sp, encoding="utf-8") if x.strip()}
    except (OSError, subprocess.SubprocessError):
        pass
    out, t, sha = {}, None, ""
    for ln in r.stdout.split("\n"):
        if re.match(r"^[0-9a-f]{40} \d+ \d+", ln):
            sha, t = ln.split()[0], None
        elif ln.startswith("author-time "):
            t = int(ln.split()[1])
        elif ln.startswith("\t"):
            if t is not None and sha not in cut and sha.strip("0"):
                out.setdefault(ln[1:], datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    return out


def _issue_post(fn, text, mem_rel):
    lines = text.split("\n")
    title = (lines[0] if lines else fn).lstrip("# ").strip()[:160] or fn
    rest = "\n".join(lines[1:]).strip()
    doc = {"title": title, "kind": "issue", "column": "todo", "status": "open",
           "body": rest + "\n\nFrom `%s/issues/%s`, archived by `kit.py compact`." % (mem_rel, fn),
           "source": "%s/issues/%s" % (mem_rel, fn), "from": "kit compact", "created_at": _steps._now_z(),
           "posted_at": _steps._now_z()}
    m = re.search(r"^status:\s*open\W+(\d{4}-\d\d-\d\d)", text, re.I | re.M)   # the date the issue was opened
    if m:
        doc["created_at"] = m.group(1) + "T00:00:00Z"
    else:
        doc["date_unknown"] = True
    return "issue-%s" % _posts._slug(fn[:-3], 48), doc


def _is_open_question(pid, p):
    """An open question post: kind question or the question column, not done, closed or removed. A step or report
    post a point names is never its match (O54: 9 points matched step posts and were archived with no question)."""
    if pid.startswith("_") or not isinstance(p, dict) or p.get("removed"):
        return False
    if not (p.get("kind") == "question" or p.get("column") == "question"):
        return False
    return p.get("column") != "done" and _state.post_state(p) not in ("done", "closed")


_NAMED_ID = re.compile(r"`([A-Za-z][A-Za-z0-9]*(?:-[A-Za-z0-9]+)+)`|(?<![\w/.-])([A-Za-z]+\d+[a-z]?(?:-[a-z0-9]+)+|"
                       r"[a-z][a-z0-9]*(?:-[a-z0-9]+){2,})(?![\w/-])")


def _id_words(pid):
    return _sig_words(pid.replace("-", " ").replace("_", " "))


def _match_post(posts, doc, kind, stem=None, text=""):
    """A post already on the board for this point or issue (CL33, never doubled). A point: the same source_key; an
    open question post it names; one whose id or title words (2 or more) are all in a post id the point names
    (`q-look-aids-in-the-night` -> F5-aids-in-the-night); or one whose title words are all in the point. An issue:
    an issue post naming the file or with the same title."""
    nt = _norm_text(doc.get("title"))
    words = _sig_words(text or doc.get("title"))
    for pid, p in posts.items():
        if pid.startswith("_") or not isinstance(p, dict) or p.get("removed"):
            continue
        if doc.get("source_key") and p.get("source_key") == doc["source_key"]:
            return pid
    if kind == "question":
        named = [a or b for a, b in _NAMED_ID.findall(text or "")]
        opens = {k: p for k, p in posts.items() if _is_open_question(k, p)}
        for n in named:
            if n in opens:
                return n
        for n in named:
            nw = _id_words(n)
            for k, p in opens.items():
                for cand in (_id_words(k), _sig_words(p.get("title"))):
                    if len(cand & nw) >= 2 and (cand <= nw or nw <= cand):
                        return k
        for k, p in opens.items():
            if nt and _norm_text(p.get("title")) == nt:
                return k
            tw = _sig_words(p.get("title"))
            if len(tw) >= 2 and tw <= words:
                return k
        return None
    for pid, p in posts.items():
        if pid.startswith("_") or not isinstance(p, dict) or p.get("removed"):
            continue
        if not (p.get("kind") == "issue" or re.match(r"^(issue|iss)[-_]", pid)):
            continue
        if stem and (stem in str(p.get("source") or "") or stem in pid or stem in str(p.get("body") or "")):
            return pid
        if nt and _norm_text(p.get("title")) == nt:
            return pid
    return None


def _possible_doubles(posts, planned):
    """Planned posts that look like a post already there by a looser test (half their significant words shared):
    listed for a look by hand, never posted silently twice."""
    out = []
    for pid, d in planned:
        w = _sig_words(d.get("title"))
        for k, p in posts.items():
            if k.startswith("_") or not isinstance(p, dict) or p.get("removed"):
                continue
            if p.get("kind") not in ("question", "issue") and p.get("column") != "question":
                continue
            for tw in (_sig_words(p.get("title")), _id_words(k)):
                if w and tw and len(w & tw) >= 2 and len(w & tw) * 2 >= min(len(w), len(tw)):
                    break
            else:
                continue
            if True:
                out.append("%s ~ %s" % (pid, k))
                break
    return out


# measured: 2026-12-04, the memory's oldest commit is 2026-12-01 and the repo's 2026-11-26 (git): nothing is 30 days
# old, so this archive has moved 0 entries; it only takes what is settled
def compact_memory(days=30, dry_run=False, root_dir=None, board=None):
    """Archive into <memory_dir>/archive/ (+ digest.md) only what is settled (CL28, CL29):
    - a workstream state file, but state/orchestrator.md, a state whose next step is not settled (done, closed...), and a
      state whose workstream still has an open point in an awaits file (`awaits*.md`, config `kit.awaits_files`);
      an awaits point is open until it is removed, so it is never moved, and an awaits file is archived only empty;
    - a closed issue, unless a file that stays cites it; lessons past the 15 newest older than `days`.
    The plan is checked first on a shadow copy of the repo by the project's memory checker; red: nothing moves. A dry
    run prints the plan and the checker's result and never touches the tree. An open issue stays, listed."""
    import time
    base = os.path.abspath(root_dir or K("ROOT"))
    cfg_kit = {}
    try:
        with open(os.path.join(base, ".kit", "config.json"), encoding="utf-8") as fh:
            cfg_kit = json.load(fh).get("kit") or {}
    except (OSError, ValueError):
        pass

    def read(p):
        with open(p, encoding="utf-8", errors="ignore") as fh:
            return fh.read()

    if board is None and root_dir is None:
        board = _LocalBoard()
    elif board is False:
        board = None
    rel_m = cfg_kit.get("memory_dir")
    if not rel_m:
        rel_m = ".story" if os.path.isdir(os.path.join(base, ".story")) else ".board/memory"
    mdir = os.path.join(base, rel_m)
    if not os.path.isdir(mdir):
        return "compact: no memory directory at %s" % mdir
    cutoff = time.time() - max(0, int(days)) * 86400
    state_dir = os.path.join(mdir, "state")
    lessons_dir = os.path.join(mdir, "lessons")
    digest_path = os.path.join(mdir, "archive", "digest.md")
    existing_digest = read(digest_path) if os.path.isfile(digest_path) else ""
    # Awaits files: every open point protects its workstream's state
    names = sorted(fn for fn in os.listdir(mdir) if fn.startswith("awaits") and fn.endswith(".md"))
    for n in cfg_kit.get("awaits_files") or []:
        n = os.path.basename(str(n))
        if n not in names and os.path.isfile(os.path.join(mdir, n)):
            names.append(n)
    open_points = {}  # workstream -> count
    n_points = 0
    to_move = []  # (kind, file name, summary)
    points = []  # (awaits file, point lines)
    for n in names:
        blocks = _doctor._awaits_points(read(os.path.join(mdir, n)))
        pts = [b for b in blocks if b[0] is not False]
        n_points += len(pts)
        for b in pts:
            points.append((n, b[1]))
            if b[0]:
                open_points[b[0]] = open_points.get(b[0], 0) + 1
        if not pts:
            to_move.append((".", n, "an awaits file with no open point"))
    issues_dir = os.path.join(mdir, "issues")
    open_issue_files = []  # (file name, text)
    if os.path.isdir(issues_dir):
        for fn in sorted(os.listdir(issues_dir)):
            if fn.endswith(".md"):
                t = read(os.path.join(issues_dir, fn))
                if not re.search(r"^status:\s*closed", t, re.I | re.M):
                    open_issue_files.append((fn, t))
    # CL33: every open awaits point and open issue becomes a board post first; then it no longer holds memory
    on_board = False
    planned, matched, post_lines, issue_post, notes = [], [], [], {}, []
    if board is not None and (points or open_issue_files):
        existing = board.posts()
        taken = set(existing)
        today = datetime.now(timezone.utc).date().isoformat()
        dates = {}
        for n, lines in points:
            if n not in dates:
                dates[n] = _point_dates(base, os.path.join(mdir, n))
            pid, doc, s = _await_point(lines, rel_m.replace(os.sep, "/"), n, today, since=dates[n].get(lines[0]))
            hit = _match_post(existing, doc, "question", text=s)
            if hit:
                matched.append(hit)
                if existing[hit].get("from") == "kit compact" or existing[hit].get("source_key") == doc["source_key"]:
                    continue                    # its own post from an earlier run: nothing to add
                # what the point adds (its reference, default, deadline) goes under that post as one comment, never
                # into its body (O54: F5's matched point left its refs and deadline on no post)
                ref = re.search(r"^Reference: (.*)$", doc["body"], re.M)
                note = ["From `%s/%s` (archived by `kit.py compact`), the open point this post answers:" % (
                    rel_m.replace(os.sep, "/"), n), "", "> " + s, "",
                    "Default: %s · deadline %s%s" % (doc.get("default") or "(none written)",
                                                     doc.get("deadline") or "(none)",
                                                     " · reference: " + ref.group(1) if ref else "")]
                if doc.get("overdue"):
                    note += ["", "**OVERDUE**: the default applies."]
                notes.append(("cmt-%s" % doc["source_key"], {"post_id": hit, "text": "\n".join(note),
                                                             "from": "kit compact", "created_at": _steps._now_z(),
                                                             "delivered": False, "read": False}))
                continue
            base_id, k = pid, 2
            while pid in taken:
                pid, k = "%s-%d" % (base_id, k), k + 1
            taken.add(pid)
            planned.append((pid, doc))
            post_lines.append("  - %s: %s%s" % (pid, s[2:][:150], "  [OVERDUE: the default applies]"
                                                 if doc.get("overdue") else ""))
        n_q = len(planned)
        for fn, t in open_issue_files:
            pid, doc = _issue_post(fn, t, rel_m.replace(os.sep, "/"))
            hit = _match_post(existing, doc, "issue", stem=fn[:-3])
            if hit:
                matched.append(hit)
                issue_post[fn] = hit
                continue
            base_id, k = pid, 2
            while pid in taken:
                pid, k = "%s-%d" % (base_id, k), k + 1
            taken.add(pid)
            planned.append((pid, doc))
            issue_post[fn] = pid
            post_lines.append("  - %s: issue %s" % (pid, doc["title"][:150]))
        n_i = len(planned) - n_q
        doubles = _possible_doubles(existing, planned)
        posts_head = ("\n%d question post(s) %s (one per open awaits point), %d issue post(s) %s, %d already on the "
                      "board (matched, not posted again: %s), %d possible double(s) to check by hand%s" % (
                          n_q, "planned" if dry_run else "posted", n_i, "planned" if dry_run else "posted",
                          len(matched), ", ".join(matched) or "none", len(doubles),
                          (": " + "; ".join(doubles)) if doubles else ""))
        on_board = True
        for n in names:
            if any(pn == n for pn, _ in points):
                k = sum(1 for pn, _ in points if pn == n)
                to_move.append((".", n, "%d open point(s), each now a board question post" % k))
        open_points = {}
    else:
        posts_head = ""
    # 1. State files
    kept_states = []
    if os.path.isdir(state_dir):
        for fn in sorted(os.listdir(state_dir)):
            if not fn.endswith(".md") or fn == "orchestrator.md":
                continue
            ws, text = fn[:-3], read(os.path.join(state_dir, fn))
            step = _doctor._next_step(text)
            if open_points.get(ws):
                kept_states.append("  - state/%s: %d open awaits point(s)" % (fn, open_points[ws]))
            elif not _doctor._settled(step):
                kept_states.append("  - state/%s: next step not settled (%s)" % (fn, (step or "none written")[:70]))
            else:
                to_move.append(("state", fn, (text.splitlines() or [fn])[0].strip()))
    # 2. Aged lessons (keep 15 newest; archive older than `days`)
    if os.path.isdir(lessons_dir):
        lfiles = [os.path.join(lessons_dir, fn) for fn in os.listdir(lessons_dir) if fn.endswith(".md")]
        lfiles.sort(key=lambda p: os.path.getmtime(p), reverse=True)
        for fp in lfiles[15:]:
            if os.path.getmtime(fp) < cutoff:
                first = next((ln.strip().lstrip("# ").strip()[:120] for ln in read(fp).splitlines() if ln.strip()), "")
                to_move.append(("lessons", os.path.basename(fp), first or os.path.basename(fp)))
    # 3. Issues: closed ones go, unless a file that stays cites it
    open_issues, closed = [], []
    issue_writes = []  # CL33: an open issue now on the board is marked closed, then archived like a closed one
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if os.path.isdir(issues_dir):
        for fn in sorted(os.listdir(issues_dir)):
            if not fn.endswith(".md"):
                continue
            text = read(os.path.join(issues_dir, fn))
            title = (text.splitlines() or [fn])[0].lstrip("# ").strip()[:120]
            if re.search(r"^status:\s*closed", text, re.I | re.M):
                closed.append((fn, title))
            elif on_board and fn in issue_post:
                line = "Status: closed — %s, posted as board post %s" % (stamp, issue_post[fn])
                new, k = re.subn(r"^status:.*$", line, text, count=1, flags=re.I | re.M)
                if not k:
                    ls = text.split("\n")
                    new = "\n".join(ls[:1] + [line] + ls[1:])
                issue_writes.append(("write", os.path.join("issues", fn), new))
                closed.append((fn, title))
            else:
                open_issues.append("  - issues/%s: %s" % (fn, title))
    # A settled state or closed issue that a staying file cites stays (the checker reports a dead pointer otherwise);
    # repeated until nothing changes, since a state kept so may cite another
    closed_paths = {os.path.join(issues_dir, fn) for fn, _ in closed}
    while True:
        moving = {os.path.normpath(os.path.join(mdir, k, fn)) for k, fn, _ in to_move}
        staying_text = ""
        for r, ds, fs in os.walk(mdir):
            ds[:] = [x for x in ds if os.path.join(r, x) != os.path.join(mdir, "archive")]
            for f in fs:
                p = os.path.normpath(os.path.join(r, f))
                if f.endswith(".md") and p not in moving and p not in closed_paths:
                    staying_text += read(p) + "\n"
        cited = [t for t in to_move if t[0] == "state" and re.search(r"state/%s\b" % re.escape(t[1]), staying_text)]
        if not cited:
            break
        for t in cited:
            to_move.remove(t)
            kept_states.append("  - state/%s: settled, but cited by a file that stays" % t[1])
    kept_cited = []
    for fn, title in closed:
        if fn[:-3] in staying_text:
            kept_cited.append("  - issues/%s: cited by a file that stays" % fn)
        else:
            to_move.append(("issues", fn, title))
    tail = posts_head
    if post_lines:
        tail += ":\n" + "\n".join(post_lines)
    if kept_states:
        tail += "\n%d state(s) stay (open work):\n" % len(kept_states) + "\n".join(kept_states)
    if n_points and not on_board:
        tail += "\n%d open awaits point(s) stay in %s" % (n_points, ", ".join(names))
    if open_issues:
        tail += ("\n%d open issue(s) stay: post each on the board (`kind: \"issue\"`, `status: \"open\"`), then mark the "
                 "file `Status: closed (posted as <post id>)` and compact again:\n" % len(open_issues) + "\n".join(open_issues))
    if kept_cited:
        tail += "\n%d closed issue(s) stay, cited by a file that stays:\n" % len(kept_cited) + "\n".join(kept_cited)
    if not to_move:
        return "compact: nothing settled to archive" + tail
    ops = issue_writes + [("move", os.path.join(k, fn), os.path.join("archive", k, fn)) for k, fn, _ in to_move]
    added = ["- `%s` (%s): %s" % (os.path.normpath(os.path.join(k, fn)), stamp, s) for k, fn, s in to_move
             if os.path.normpath(os.path.join(k, fn)) not in existing_digest]
    if added:
        ops.append(("write", os.path.join("archive", "digest.md"),
                    (existing_digest or "# Archived Memory Digest\n\n") + "\n".join(added) + "\n"))
    plan = "\n".join("  - %s: %s" % (os.path.normpath(os.path.join(k, fn)), s) for k, fn, s in to_move)
    # Check the plan on a shadow copy: the real tree is touched only once the checker is green
    tmp = tempfile.mkdtemp(prefix="kit-compact-")
    try:
        _doctor._shadow_tree(base, rel_m, tmp)
        _doctor._apply_compaction(os.path.join(tmp, rel_m), ops)
        cmd = _doctor._memory_checker(base, cfg_kit, tmp)
        if cmd:
            try:
                r = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True, timeout=300)
                ok, res = r.returncode == 0, ((r.stdout or "") + (r.stderr or "")).strip().replace(tmp, ".")
            except (OSError, subprocess.SubprocessError) as e:
                ok, res = False, "the checker did not run: %s" % e
            check = "memory checker (%s): %s" % (os.path.relpath(cmd[-2], tmp) if cmd[-2].startswith(tmp) else
                                                 " ".join(cmd), res or ("green" if ok else "red"))
        else:
            ok, check = True, "no memory checker (kit.memory_check in .kit/config.json names one)"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if not ok:
        return ("%s, the project's memory checker is red on the compacted tree (nothing moved); fix what it names and "
                "compact again:\n%s\n%s" % ("compact (dry-run): would be REFUSED" if dry_run else "compact: REFUSED",
                                            check, plan)) + tail
    if dry_run:
        return "compact (dry-run): would archive %d file(s):\n%s\n%s" % (len(to_move), plan, check) + tail
    if on_board:
        # the posts first: nothing leaves memory until every point and issue is on the board (and sent there)
        failed = [pid for pid, doc in planned if not board.write(pid, doc)]
        has = getattr(board, "has_comment", None)
        failed += [cid for cid, c in notes if not (has and has(cid)) and not board.comment(cid, c)]
        if failed:
            return ("compact: the board did not take %d post(s) (%s); nothing archived: is the board server running?"
                    % (len(failed), ", ".join(failed[:5]))) + tail
        unsent = [pid for pid in [p for p, _ in planned] + matched + [c for c, _ in notes] if not board.sent(pid)]
        if unsent:
            return ("compact: %d post(s) or comment(s) are in the board's local copy, not yet on the Artifact; nothing archived. Send "
                    "them: %s; then `kit.py compact` again." % (len(unsent), board.push_hint() or "kit.py artifact post <id>")
                    ) + tail
    _doctor._apply_compaction(mdir, ops)
    return "compact: archived %d file(s) into %s (updated archive/digest.md)\n%s" % (
        len(to_move), os.path.relpath(os.path.join(mdir, "archive"), base), check) + tail


def report_metrics(m, db_path=None):
    """Compute weekly ROI & board self-audit metrics (posts, open questions, owner wait p50/p95, DB/blob health)."""
    db = db_path or os.path.join(K("ROOT"), ".kit", "board_data", "board.db")
    posts, comments = {}, []
    db_kb = 0
    blob_count = missing_blobs = 0
    if os.path.isfile(db):
        db_kb = round(os.path.getsize(db) / 1024.0, 1)
        blob_dir = os.path.join(os.path.dirname(db), "blobs")
        if os.path.isdir(blob_dir):
            blob_count = sum(1 for fn in os.listdir(blob_dir) if re.fullmatch(r"[a-fA-F0-9]{16,64}", fn))
        conn = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=5)
        try:
            ref_blobs = set()
            for coll, did, raw in conn.execute("SELECT collection, doc_id, data FROM docs WHERE collection IN ('posts','comments')"):
                for bid in re.findall(r"/_blob/([a-fA-F0-9]{16,64})", raw or ""):
                    ref_blobs.add(bid)
                try:
                    d = json.loads(raw)
                except ValueError:
                    continue
                if coll == "posts" and not did.startswith("_"):
                    posts[did] = d
                elif coll == "comments":
                    d["_id"] = did
                    comments.append(d)
            missing_blobs = sum(1 for b in ref_blobs if not os.path.isfile(os.path.join(blob_dir, b)))
        finally:
            conn.close()
    by_col = {"todo": 0, "question": 0, "info": 0, "done": 0}
    oldest_q_age_h = 0.0
    oldest_q_id = ""
    now_dt = datetime.now(timezone.utc)
    for pid, p in posts.items():
        if p.get("removed"):
            continue
        col = str(p.get("column") or "info")
        by_col[col] = by_col.get(col, 0) + 1
        if col == "question" and p.get("created_at"):
            try:
                age_h = (now_dt - _config_sync.iso(str(p["created_at"]))).total_seconds() / 3600.0
                if age_h > oldest_q_age_h:
                    oldest_q_age_h, oldest_q_id = age_h, pid
            except ValueError:
                pass
    by_post = {}
    owner_cmts = 0
    for c in comments:
        by_post.setdefault(str(c.get("post_id") or ""), []).append(c)
        if c.get("from") in ("owner", "viewer"):
            owner_cmts += 1
    waits_min = []
    for cs in by_post.values():
        cs.sort(key=lambda x: str(x.get("created_at") or ""))
        pending_t = None
        for c in cs:
            ts = str(c.get("created_at") or "")
            if not ts:
                continue
            try:
                dt = _config_sync.iso(ts)
            except ValueError:
                continue
            if c.get("from") in ("owner", "viewer") and not c.get("like"):
                if pending_t is None:
                    pending_t = dt
            elif c.get("from") not in ("owner", "viewer", "clerk") and pending_t is not None:
                diff = (dt - pending_t).total_seconds() / 60.0
                if 0 <= diff <= 1440:
                    waits_min.append(diff)
                pending_t = None
    waits_min.sort()
    def pct(arr, q):
        if not arr:
            return None
        idx = min(len(arr) - 1, int(round((len(arr) - 1) * q)))
        return round(arr[idx], 1)
    p50, p95 = pct(waits_min, 0.5), pct(waits_min, 0.95)
    st = _config_sync.read_state(m)
    last_sync = st.get("last_sync") or "(never)"
    lines = [
        "# Board Self-Audit & ROI Report",
        "",
        "| Metric | Value |",
        "|---|---|",
        "| Posts (Action / Decisions / Updates / Done) | %d (%d / %d / %d / %d) |" % (sum(by_col.values()), by_col["todo"], by_col["question"], by_col["info"], by_col["done"]),
        "| Comments (total / owner) | %d / %d |" % (len(comments), owner_cmts),
        "| Owner reply wait (p50 / p95, n=%d) | %s / %s min |" % (len(waits_min), p50 if p50 is not None else "n/a", p95 if p95 is not None else "n/a"),
        "| Oldest open question | %s |" % (("%s (%.1fh)" % (oldest_q_id, oldest_q_age_h)) if oldest_q_id else "none"),
        "| SQLite DB size | %.1f KB |" % db_kb,
        "| Blobs (local / missing refs) | %d / %d |" % (blob_count, missing_blobs),
        "| Mirror last sync | %s |" % last_sync,
    ]
    return "\n".join(lines) + "\n"


def portfolio_summary(config_path=None, roots=None):
    """Aggregate open counts across multiple project boards (multi-project federation, issue #3)."""
    projects = []
    if config_path and os.path.isfile(config_path):
        cfg = json.load(open(config_path, encoding="utf-8"))
        for item in cfg.get("projects") or []:
            if isinstance(item, dict) and item.get("path"):
                projects.append((item.get("name") or os.path.basename(item["path"]), item["path"]))
            elif isinstance(item, str):
                projects.append((os.path.basename(item), item))
    for r in (roots or []):
        ap = os.path.abspath(r)
        projects.append((os.path.basename(ap), ap))
    if not projects:
        return "portfolio: pass --config portfolio.json or --roots <dir1> <dir2> ..."
    now_dt = datetime.now(timezone.utc)
    lines = ["# Portfolio Board Index", "", "| Project | Action | Decisions | Updates | Done | Aging >24h |", "|---|---|---|---|---|---|"]
    tot = [0, 0, 0, 0, 0]
    for name, root in projects:
        db = os.path.join(root, ".kit", "board_data", "board.db")
        c_todo = c_q = c_info = c_done = c_age = 0
        if os.path.isfile(db):
            conn = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=5)
            try:
                for did, raw in conn.execute("SELECT doc_id, data FROM docs WHERE collection='posts'"):
                    if did.startswith("_"):
                        continue
                    try:
                        d = json.loads(raw)
                    except ValueError:
                        continue
                    if d.get("removed"):
                        continue
                    col = str(d.get("column") or "info")
                    if col == "todo": c_todo += 1
                    elif col == "question": c_q += 1
                    elif col == "done": c_done += 1
                    else: c_info += 1
                    if col in ("todo", "question") and d.get("created_at"):
                        try:
                            if (now_dt - _config_sync.iso(str(d["created_at"]))).total_seconds() >= 86400:
                                c_age += 1
                        except ValueError:
                            pass
            finally:
                conn.close()
        tot[0] += c_todo; tot[1] += c_q; tot[2] += c_info; tot[3] += c_done; tot[4] += c_age
        lines.append("| %s | %d | %d | %d | %d | %d |" % (name, c_todo, c_q, c_info, c_done, c_age))
    lines.append("| **Total** | **%d** | **%d** | **%d** | **%d** | **%d** |" % tuple(tot))
    return "\n".join(lines) + "\n"


BOARD_SOURCE = {}       # CL16: where the last read of the board came from, and its age (resume and train say it)
_GIT_COPY_CACHE = {}


def _git_ref_time(repo, ref):
    r = _common.git("log", "-1", "--format=%cI", ref, "--", cwd=repo, timeout=10)
    return _board_git._utc(r.stdout.strip()) if r.returncode == 0 else ""


def _git_copy_docs(m):
    """The board as its git copy holds it: the newer of origin/<branch> and the local <branch> (git objects only, no
    network), with the mirror worktree's files on top where they are newer. -> (posts, comments, info)."""
    key = os.path.abspath(str(m or ""))
    if key in _GIT_COPY_CACHE:
        return _GIT_COPY_CACHE[key]
    import io
    import tarfile
    branch = str((K("CONFIG").get("mirror") or {}).get("branch") or K("BRANCH") or "board-mirror")
    posts, comments, info = {}, {}, {"ref": "", "at": ""}

    def put(coll, did, data):
        tgt = posts if coll == "posts" else comments
        if did not in tgt or _config_sync._doc_time(data) > _config_sync._doc_time(tgt[did]):
            tgt[did] = data
    try:
        refs = [(r, _git_ref_time(K("ROOT"), r)) for r in ("origin/" + branch, branch)
                if _common.git("rev-parse", "--verify", "--quiet", r + "^{commit}", cwd=K("ROOT"), text=False,
                               timeout=5).returncode == 0]
        for ref, at in sorted(refs, key=lambda x: x[1]):          # the newer ref last: it wins a same-time tie
            arc = _common.git("archive", "--format=tar", ref, "board", cwd=K("ROOT"), text=False, timeout=30)
            if arc.returncode != 0 or not arc.stdout:
                continue
            if at >= info["at"]:
                info.update(ref=ref, at=at)
            with tarfile.open(fileobj=io.BytesIO(arc.stdout), mode="r:*") as tf:
                for mem in tf.getmembers():
                    parts = _config_sync.tar_name(mem.name).split("/")
                    if not mem.isfile() or len(parts) != 3 or parts[0] != "board" or parts[1] not in ("posts", "comments") \
                            or not parts[2].endswith(".json"):
                        continue
                    try:
                        data = json.loads(tf.extractfile(mem).read().decode("utf-8"))
                    except (ValueError, UnicodeDecodeError, AttributeError):
                        continue
                    if isinstance(data, dict) and isinstance(data.get("data"), dict) and set(data) <= {"id", "data", "version", "updated_at"}:
                        data = data["data"]
                    if isinstance(data, dict):
                        put(parts[1], parts[2][:-5], data)
    except (OSError, subprocess.SubprocessError):
        pass
    for coll in ("posts", "comments"):
        d = os.path.join(str(m or ""), "board", coll)
        if not os.path.isdir(d):
            continue
        if not info["ref"]:
            info.update(ref=d, at=_git_ref_time(str(m), "HEAD") if os.path.exists(os.path.join(str(m), ".git")) else "")
        for fn in sorted(os.listdir(d)):
            if fn.endswith(".json"):
                try:
                    with open(os.path.join(d, fn), encoding="utf-8") as fh:
                        put(coll, fn[:-5], json.load(fh))
                except (OSError, ValueError):
                    pass
    _GIT_COPY_CACHE[key] = (posts, comments, info)
    return posts, comments, info


def _copy_age(at):
    t = _board_git._utc(at)
    if not t:
        return "age unknown"
    s = (datetime.now(timezone.utc) - datetime.strptime(t, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)).total_seconds()
    s = max(0, int(s))
    return "%d s old" % s if s < 120 else "%d min old" % (s // 60) if s < 7200 else "%d h old" % (s // 3600) if s < 172800 \
        else "%d days old" % (s // 86400)


def fetch_board_copy(force=False):
    """CL16: bring origin/board-mirror here (at most every 5 minutes, or now when there is no local board), so a fresh
    clone or a web session reads the board everyone writes. Never blocks long: 20 s, a failure only noted."""
    branch = str((K("CONFIG").get("mirror") or {}).get("branch") or K("BRANCH") or "board-mirror")
    stamp = os.path.join(K("ROOT"), ".kit", "run", "mirror-fetch.stamp")
    if not force and os.path.exists(stamp) and time.time() - os.path.getmtime(stamp) < 300:
        return ""
    try:
        r = _common.git("fetch", "-q", "--no-tags", "origin", "+refs/heads/%s:refs/remotes/origin/%s" % (branch, branch),
                        cwd=K("ROOT"), timeout=20)
        os.makedirs(os.path.dirname(stamp), exist_ok=True)
        open(stamp, "a").close()
        os.utime(stamp, None)
        _GIT_COPY_CACHE.clear()
        return "" if r.returncode == 0 else "fetch of origin/%s failed: %s" % (branch, (r.stderr or r.stdout).strip()[-160:])
    except (OSError, subprocess.SubprocessError) as e:
        return "fetch of origin/%s failed: %s" % (branch, e)


def start_fetch_board():
    """P3.2c: the board copy's fetch, made by `start` and SessionStart's `fresh` (resume only reads what is here): now
    when this clone has no local board, else at most every 5 minutes. A test run skips it unless KIT_MIRROR_FETCH."""
    if os.environ.get("KIT_TEST") and not os.environ.get("KIT_MIRROR_FETCH"):
        return ""
    return fetch_board_copy(force=not os.path.isfile(os.path.join(K("ROOT"), ".kit", "board_data", "board.db")))


def board_source_line():
    s = BOARD_SOURCE
    if not s:
        return ""
    return "(board read from %s)" % s.get("text", "?")


def _load_board_docs(m, db_path=None):
    """Load posts and comments from the local SQLite board.db and, for the project's own board, its git copy
    (board-mirror: origin's and the local branch, and the worktree): per document the newer copy wins (updated_at),
    so a post made elsewhere (web, another computer) is read here before the board server imports it, and nothing is
    lost. With no board.db (a fresh clone), the git copy alone. BOARD_SOURCE says which and how old (CL16)."""
    posts, comments, served = {}, {}, ""
    db_path = db_path or _config_sync.NAMED_DB
    db = db_path or os.path.join(K("ROOT"), ".kit", "board_data", "board.db")
    gone = set()
    if os.path.isfile(db):
        try:
            conn = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=5)
            try:
                for coll, did, raw in conn.execute("SELECT collection, doc_id, data FROM docs WHERE collection IN ('posts','comments')"):
                    try:
                        doc = json.loads(raw)
                    except ValueError:
                        continue
                    if coll == "posts":
                        posts[did] = doc
                    else:
                        comments[did] = doc
                try:
                    gone = {(c, i) for c, i in conn.execute(
                        "SELECT DISTINCT collection, doc_id FROM changes WHERE op='delete' AND collection IN ('posts','comments')")}
                except sqlite3.Error:
                    gone = set()
            finally:
                conn.close()
        except sqlite3.Error as e:                   # M15: a refused read is said (BOARD_ERRORS), never an empty board
            posts, comments = {}, {}
            _config_sync.BOARD_ERRORS.append("the board's database %s cannot be read: %s" % (os.path.relpath(db, K("ROOT")), e))
    elif db_path is None and os.path.basename(str(m or "")) != "board-mirror-missing":
        # CA3: no board.db here (a worktree, or a server rooted elsewhere): the board at local_board_url(), when it answers
        try:
            posts = _board_store.server_docs("posts", repo_root=K("ROOT"))
            comments = _board_store.server_docs("comments", repo_root=K("ROOT")) if posts else {}
        except Exception as e:  # noqa: BLE001 - M15: said, never an empty board in silence
            _config_sync.BOARD_ERRORS.append("the board server refused or failed: %s" % e)
        if posts:
            served = _board_store.local_board_url(repo_root=K("ROOT"))
    # the project's own git copy is read only for the project's own board: never for an explicit --db, a caller's
    # folder (m other than the configured mirror), the sentinel, or KIT_BOARD_GIT_READ=0 (CR-cl16: a read pointed at
    # a temp folder showed the owner's real comments from origin/board-mirror)
    own_board = db_path is None and os.path.basename(str(m or "")) != "board-mirror-missing" \
        and str(os.environ.get("KIT_BOARD_GIT_READ") or "1") != "0"
    if own_board:
        try:
            own_board = os.path.realpath(str(m)) == os.path.realpath(_config_sync.mirror_dir(argparse.Namespace(mirror=None)))
        except (OSError, TypeError):
            own_board = False
    if posts or comments:
        BOARD_SOURCE.clear()
        BOARD_SOURCE.update(kind="db", text=("the board server %s" % served) if served else
                            "the local board (%s)" % os.path.relpath(db, K("ROOT")))
        if not own_board:
            return posts, comments
        gp, gc, info = _git_copy_docs(m)
        newer = 0
        for tgt, src, coll in ((posts, gp, "posts"), (comments, gc, "comments")):
            for did, gdoc in src.items():
                if (coll, did) in gone and did not in tgt:
                    continue                       # deleted on this board: its git copy does not bring it back
                if did not in tgt or _config_sync._doc_time(gdoc) > _config_sync._doc_time(tgt[did]):
                    newer += 1
                    tgt[did] = gdoc
        if info.get("ref"):
            BOARD_SOURCE.update(kind="db+git", text="the local board and its git copy %s (%s): %d document(s) newer in git" % (
                info["ref"], _copy_age(info["at"]), newer) if newer else "the local board (git copy %s, %s, adds nothing newer)" % (
                info["ref"], _copy_age(info["at"])))
        return posts, comments
    if not own_board:
        # an explicit --db, a caller's folder, or a caller that asks the board server next: m's files only (no git)
        for coll, target in (("posts", posts), ("comments", comments)):
            d = os.path.join(m, "board", coll)
            if not os.path.isdir(d):
                continue
            for fn in sorted(os.listdir(d)):
                if fn.endswith(".json"):
                    try:
                        target[fn[:-5]] = json.load(open(os.path.join(d, fn), encoding="utf-8"))
                    except (OSError, ValueError):
                        pass
        return posts, comments
    gp, gc, info = _git_copy_docs(m)
    if gp or gc:
        BOARD_SOURCE.clear()
        BOARD_SOURCE.update(kind="git", text="its git copy %s (%s; no local board here)" % (info.get("ref") or "?", _copy_age(info.get("at"))))
    return dict(gp), dict(gc)


def _first_summary_line(body):
    for line in str(body or "").splitlines():
        s = line.strip().lstrip("#").strip()
        if s and not s.startswith("|") and not s.startswith("```"):
            return s[:160]
    return ""


