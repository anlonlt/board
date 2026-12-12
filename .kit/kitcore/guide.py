"""kitcore.guide: the guide, keep, checkpoint and subtask lines a session reads (P3.4b piece 19, from kit.py)"""
import fnmatch
import json
import os
import re
import sqlite3
import subprocess
import sys
from kitcore import checkout as _checkout
from kitcore import common as _common
from kitcore import config_sync as _config_sync
from kitcore import landing as _landing_core
from kitcore import launch as _launch
from kitcore import state as _state
from kitcore.landing import K
from kitcore import board_git as _board_git
from kitcore import posts as _posts
from kitcore import steps as _steps


# ---------------------------------------------------------------- one prompt: resume prints what this session needs
_MARK = re.compile(r"^<!--\s*(start|case)\s*:\s*(.+?)\s*-->\s*$", re.M)


def orchestrator_guide(platform=None):
    """The orchestrator's guide of this platform (PLATFORM_RULES['orchestrator_guide']), or None."""
    for rel in _board_git._rule("orchestrator_guide", platform):
        p = os.path.join(K("ROOT"), ".kit", rel)
        if os.path.isfile(p):
            return p
    return None


def guide_parts(text):
    """(start [(situations, text)], cases [(id, title, text)]) of a guide: its blocks, each under its marker."""
    marks = list(_MARK.finditer(text))
    start, cases = [], []
    for k, mk in enumerate(marks):
        body = text[mk.end():marks[k + 1].start() if k + 1 < len(marks) else len(text)].strip("\n")
        if mk.group(1) == "start":
            start.append(([x.strip() for x in mk.group(2).split(",")], body))
        else:
            cid, _, title = mk.group(2).partition("|")
            cases.append((cid.strip(), title.strip(), body))
    return start, cases


# BG1 / P3.1g: the one sentence the guides print where the orchestrator's long calls run in the background
BACKGROUND_FORM = ("BG1: `kit.py land`, `kit.py done`, `step complete`, `end_session.py` and suites (`run_all_tests.py`) "
                   "run with `run_in_background: true` (the guard refuses the foreground).")


def guide(case=None):
    p = orchestrator_guide()
    if not p:
        return "no orchestrator guide for this platform (%s): install.py --update\n" % _board_git._platform()
    with open(p, encoding="utf-8") as fh:
        _, cases = guide_parts(fh.read())
    hit = [c for c in cases if c[0] == str(case or "").strip().lower()]
    if hit:
        bg = "\n" + BACKGROUND_FORM if hit[0][0] == "done" and _board_git._rule("long_calls") == "background" else ""
        return "# %s\n%s%s\n" % (hit[0][1], hit[0][2], bg)
    return "\n".join(["%s: %s" % (c, t) for c, t, _ in cases] or ["(this guide has no cases: read %s)" % os.path.relpath(p, K("ROOT"))]) + "\n"


def guide_cases():
    """The names of the guide's cases (CA4: `guide <case>` tells an unknown one); [] when there is no guide here."""
    p = orchestrator_guide()
    if not p:
        return []
    with open(p, encoding="utf-8") as fh:
        return [c[0] for c in guide_parts(fh.read())[1]]


def _sessions():
    from kitcore import sessions                       # sessions imports guide: read at call time
    return sessions


def situation(posts, comments, session=None, platform=None):
    """What this orchestrator session is: `first` (no welcome of this platform on the board), `takeover` (another session
    holds the board: a successor after a context limit, or the first here of a project running elsewhere), `same` (it
    started already and runs resume again; a compaction never makes one: the hooks hand over before it, save_on_stop.py). A platform has one first and any number of takeovers."""
    pl = platform or _board_git._platform()
    rt = _board_git._rule("welcome_runtime", pl)
    o = posts.get("_orchestrator") if isinstance(posts.get("_orchestrator"), dict) else {}
    named = _sessions().board_orchestrator(o)          # LS1 (P3.2d): the claim's holder, not a stale session_id
    # a board older than the welcome has none: the session it names says a session of this platform was here
    # P3.4d: the id's shape follows how sessions reach each other: a session API's id, or a local agent's name
    how = _board_git._platform_mod.caps(pl, probe_local_board=False)["message"]
    was_here = {"session_api": named.startswith(("session_", "cse_")), "local_agents": named.endswith("-orchestrator")}.get(how, False)
    out = [] if was_here or any(re.match(r"welcome-%s-\d+$" % re.escape(rt), str(k)) for k in comments) else ["first"]
    g = _posts._post_gate()
    if session and (named == session or (g and hasattr(g, "orchestrator_addresses")
                                         and session in {a["session_id"] for a in g.orchestrator_addresses(o)})):
        return out + ["same"]                          # CL66: named already, whatever runtime it was filed under
    return out + (["takeover"] if named or not out else [])


def split_lines(posts):
    """Open steps the split check flags (written before it, or grown by comments since): split before launching more."""
    out = []
    for pid, p in sorted(posts.items()):
        if pid.startswith("_") or not isinstance(p, dict) or p.get("kept_whole") or p.get("removed"):
            continue
        if _state.is_closed(p):
            continue
        why = _steps.split_check(p.get("subtasks"))
        if why:
            out.append("- `%s` (%s): %s" % (pid, p.get("part") or pid, why.replace("\n", "\n  ")))
    return ["", "## Steps that are several steps (split them: `kit.py step new` per group, then trim the step)"] + out if out else []


def start_lines(posts, comments, session=None):
    p = orchestrator_guide()
    if not p:
        return []
    with open(p, encoding="utf-8") as fh:
        start, cases = guide_parts(fh.read())
    if not start:
        return ["", "## Your start", "Read `%s` (this platform's guide has no sections)." % os.path.relpath(p, K("ROOT"))]
    sit = situation(posts, comments, session)
    say = {"first": "the first session on this platform here", "takeover": "taking over from another session",
           "same": "you already started: only what always holds"}
    out = ["", "## Your start (%s)" % ", ".join(say[x] for x in sit)]
    off = {x for x, on in ((_posts._kit_config().get("kit") or {}).get("parts") or {}).items() if on is False}
    out += [t for when, t in start if ("always" in when or set(when) & set(sit))
            and not {w[5:] for w in when if w.startswith("part:")} & off]   # a block for a part turned off (kit.parts) is left out
    if cases:
        out += ["", "## When a case comes up: `python3 -I .kit/kit.py guide <case>`"] + ["- %s: %s" % (c, t) for c, t, _ in cases]
    return out


def owner_lines(platform=None):
    """What the owner can do where he is (PLATFORM_RULES['owner_surface']), then the project's own (kit.owner_can, kit.owner_cannot)."""
    k = _posts._kit_config().get("kit") or {}
    can, cannot, how = _board_git._rule("owner_surface", platform)
    can = list(can) + [str(x) for x in _posts._as_list(k.get("owner_can"))]
    cannot = list(cannot) + [str(x) for x in _posts._as_list(k.get("owner_cannot"))]
    out = ["", "## What the owner can do here", "- He can: " + "; ".join(can) + "."]
    if cannot:
        out.append("- He cannot: " + "; ".join(cannot) + ". Never ask him to.")
    return out + (["- " + how] if how else [])


def autonomy_lines(role="orchestrator"):
    """The autonomy block of `role`'s resume (K2: a part's is its own, never the orchestrator's launch-and-plan lines)."""
    g = _posts._post_gate()
    return ["", "## How much you decide alone (kit.autonomy)"] + g.autonomy_lines(_posts._kit_config(), role=role) if g else []


def _board_answers():
    """The board server of this project answers (a part's worktree has no database of its own)."""
    try:
        return bool(_config_sync._board_request(_config_sync._resolve_board_url(os.environ.get("KIT_BOARD_URL") or _posts._kit_config().get("board_url")), "db/posts?limit=1", token=_config_sync._resolve_board_token(None)))
    except Exception:
        return False


def git_copy_lines(m, db_path=None, root=None):
    """How far git's copy of the board is behind what is here: git is the record, the Artifact and the local server are
    two ways to use it. Nothing is fetched; it reads this clone. A board attached to another project's Artifact is
    that project's session to save (web_takeover.owns_board): nothing here."""
    root = root or K("ROOT")
    a = _board_git.attached_board()
    if a and a.get("prefix"):
        return []
    db = db_path or os.path.join(root, ".kit", "board_data", "board.db")
    if not os.path.isfile(db):
        if _common.git("rev-parse", "--verify", "--quiet", "refs/remotes/origin/" + K("BRANCH"), cwd=root).returncode == 0 and not _board_answers():
            return ["git copy: THIS CLONE HAS NO BOARD YET and git has one (origin/%s): everything above is empty because it was not "
                    "read. `python3 -I .kit/web_takeover.py` first (on the owner's computer: `./.kit/up`), then this command again; "
                    "answer nothing before" % K("BRANCH")]
        return []
    if not os.path.isdir(os.path.join(m, "board")):
        return ["git copy: none in this clone (`python3 -I .kit/kit.py init`): what is written here is not in git yet"]
    out, here = [], {}
    conn = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=5)
    try:
        for coll, did, raw in conn.execute("SELECT collection, doc_id, data FROM docs WHERE collection IN ('posts','comments')"):
            here[(coll, did)] = json.loads(raw)
    except sqlite3.Error:
        return []
    finally:
        conn.close()
    there = {(c, i): d for c in ("posts", "comments") for i, d in _config_sync.load_dir(os.path.join(m, "board"), c).items()}
    behind = sum(1 for k, d in here.items() if there.get(k) != d)
    if behind:
        out.append("git copy: %d document(s) here are not in git (last copy %s): `python3 -I .kit/kit.py keep`" % (
            behind, _config_sync.read_state(m).get("cursor") or "never"))
    n = _unpushed(m)
    if n:
        out.append("git copy: %d commit(s) of the board not on the remote: `python3 -I .kit/kit.py keep`" % n)
    return out


def _unpushed(m):
    """Commits of the mirror its remote does not have, by this clone's remote-tracking ref (written by each push). No
    ref: 0, not a guess (a clone that fetches only main keeps an old one, or none)."""
    r = _common.git("rev-list", "--count", "refs/remotes/origin/%s..HEAD" % K("BRANCH"), cwd=m)
    return int(r.stdout.strip() or 0) if r.returncode == 0 else 0


def keep(m, db_path=None):
    """`kit.py keep`: the board here into git, committed and pushed, the same way the web's save does it (never for a
    board that is not this session's: web_takeover.owns_board). -> (text, ok)"""
    if not os.path.isfile(db_path or os.path.join(K("ROOT"), ".kit", "board_data", "board.db")):
        return "git copy: nothing to keep (no local copy of the board here)", True
    w = os.path.join(K("ROOT"), ".kit", "web_takeover.py")
    if not os.path.isfile(w):
        return "git copy: NOT KEPT (.kit/web_takeover.py is missing: install.py --update)", False
    try:
        r = subprocess.run([sys.executable, "-I", w, "save"], capture_output=True, text=True, timeout=330, cwd=K("ROOT"))
    except (OSError, subprocess.SubprocessError) as e:
        return "git copy: NOT KEPT (%s)" % e, False
    txt = (r.stdout + r.stderr).strip()
    return txt or "git copy: kept", r.returncode == 0


SUB_STATES = ("open", "doing", "done", "planned")      # planned (D8): next, after the land; never holds it


def task_pieces(text):
    """The pieces a task names itself: its lines numbered 1. 2. 3. (2 to 30, in order, not indented, not in a code block). Anything
    else is prose, and prose is never cut into pieces."""
    text = re.sub(r"(?ms)^\s*```.*?^\s*```\s*$", "", str(text or ""))
    rows = re.findall(r"(?m)^(\d{1,2})[.)][ \t]+(\S.*)$", text)
    if not 2 <= len(rows) <= 30 or [int(n) for n, _ in rows] != list(range(1, len(rows) + 1)):
        return []
    out = []
    for n, t in rows:
        line = t
        t = re.sub(r"\s+", " ", t.replace("**", "").replace("`", "")).strip()
        t = re.split(r"(?<=[^.\s]{3}[.:;])\s", t, maxsplit=1)[0].rstrip(" .:;") or t
        if len(t) > 100:
            t = t[:100].rsplit(" ", 1)[0] + "..."
        if any(t.lower() == x["title"].lower() for x in out):
            t = "%s (%s)" % (t, n)
        files = sorted(set(re.findall(r"(?<![\w/.-])(?:(?:[\w.-]+/)+[\w-][\w.-]*|[\w-][\w.-]+)\.[A-Za-z]\w{0,5}\b", re.sub(r"https?://\S+", "", line))))
        out.append(dict({"n": int(n), "title": t, "status": "open", "from": "task"}, **({"files": files[:6]} if files else {})))
    return out


def pieces_of(p):
    """A step's pieces, each with the number that names it (kept for good: a piece that goes never renumbers the others)."""
    rows = [dict(x) for x in _posts._as_list(p.get("subtasks")) if isinstance(x, dict) and x.get("title")]
    used = {x["n"] for x in rows if isinstance(x.get("n"), int) and x["n"] > 0}
    for i, x in enumerate(rows):
        if not (isinstance(x.get("n"), int) and x["n"] > 0):
            # CL41: never a number a later piece already holds (an unnumbered row before a numbered one made two "1.")
            x["n"] = max([i] + [y["n"] for y in rows[:i]] + list(used)) + 1
            used.add(x["n"])
    return rows


def pieces_open(p):
    return [x for x in pieces_of(p) if _state.row_status(x) not in ("done", "dropped")]


def pieces_holding(p):
    """D8: the pieces that hold `done`: open ones, not one planned for after the land."""
    return [x for x in pieces_open(p) if _state.row_status(x) != "planned"]


_PLAIN_WORDS = set("""that this with from what when where which while each every their there them they then than your have here
other about into over under only also just more most some such both does done make made must were will would could should after
before again once very much many like said says thing things time times part step post piece pieces run runs""".split())


def _words(t):
    return {w[:-1] if len(w) > 4 and w.endswith("s") and not w.endswith("ss") else w
            for w in re.findall(r"[a-z]{4,}", str(t or "").lower())} - _PLAIN_WORDS


def pieces_unchecked(p):
    """A piece marked done that the post's own not_checked names (CL42: piece 3 asked for "another repository, another environment,
    network off", and not_checked listed exactly those while the piece was done). Errors: finish it, or drop it with the reason."""
    task = re.sub(r"(?ms)^\s*```.*?^\s*```\s*$", "", str(p.get("task") or ""))
    lines = {int(n): t for n, t in re.findall(r"(?m)^(\d{1,2})[.)][ \t]+(\S.*)$", task)}
    out = []
    for x in pieces_of(p):
        if _state.row_status(x) != "done":
            continue
        mine = _words(lines.get(x["n"]) if x.get("from") == "task" and lines.get(x["n"]) else x.get("title"))
        for nc in _posts._as_list(p.get("not_checked")):
            both = mine & _words(nc)
            if len(both) >= 3 and len(both) >= 0.4 * len(mine):
                out.append("piece %d is marked done, but not_checked says %r (both name: %s). Do it, or say it is not done: "
                           "`python3 -I .kit/kit.py sub %s %d --status drop --why \"...\"`" % (
                               x["n"], str(nc)[:90], ", ".join(sorted(both)[:5]), p.get("id") or "<post>", x["n"]))
                break
    return out


def unchecked_now(pid, db_path=None):
    """D27 (class: a piece marked done while the form's not_checked still names it, found only at `done`): the same
    check as done's, on the form as it is now (its not_checked, not the post's older copy), said when a piece is marked."""
    p = dict(_posts._get_post(pid, db_path=db_path) or {}, id=pid)
    try:
        from kitcore import form as _form
        with open(_form.form_path(pid), encoding="utf-8") as fh:
            m = re.search(r"(?ms)^## not_checked[ \t]*\n(.*?)(?=^## \w+[ \t]*$|\Z)", fh.read())
        if m:
            p["not_checked"] = [re.sub(r"^[-*]\s+", "", x).strip() for x in m.group(1).splitlines() if x.strip()]
    except OSError:
        pass
    return pieces_unchecked(p)


def subtask(pid, title, status="open", was="", db_path=None, why="", known=False):
    """`kit.py sub <post> "<piece>" | <number>... [--status open|doing|done|drop]`: the pieces of a step, lines on its post (no post,
    prompt, review or proof of their own). A piece is its number or its title: the same title again is the same line, whichever session
    writes it. One that the task names is dropped with a reason he can read. `known`: from a task list, whose own tasks are no new piece
    where the task has named them."""
    names = [title] if isinstance(title, str) else [str(x) for x in title]
    if not all(x.isdigit() for x in names):
        names = [re.sub(r"\s+", " ", " ".join(names)).strip()[:120]]
    if not all(names) or not names or status not in SUB_STATES + ("drop",):
        return {"error": "a piece has a number or a title, and a status: %s or drop" % ", ".join(SUB_STATES)}
    p = _posts._get_post(pid, db_path=db_path)
    if not p:
        return {"error": "no post %s on the board" % pid}
    rows = pieces_of(p)
    same = lambda a, b: a.strip().lower() == b.strip().lower()  # noqa: E731

    def cut(t):
        """GC1: a title that is the start of exactly one piece's title, or whose start one piece's title is (a task
        subject shortened, or a piece cut at 120 characters), is that piece (GC1's list made pieces 7 and 8 twice)."""
        a = t.strip().lower()
        hits = [x for x in rows if len(a) >= 24 and len(x["title"].strip()) >= 24
                and (x["title"].strip().lower().startswith(a) or a.startswith(x["title"].strip().lower()))]
        return hits[0] if len(hits) == 1 else None

    def near(t):
        """D27 class `pieces still open`: a piece the kit wrote (done's class fixes) and the part's task for it in its
        own words: the one piece sharing most of the task's words (at least 4, and 60% of the shorter) is that piece."""
        w = set(re.findall(r"[a-z0-9]+", t.lower()))
        hits = []
        for x in rows:
            v = set(re.findall(r"[a-z0-9]+", x["title"].lower()))
            both = len(w & v)
            # signal: four shared words and most of the shorter title: the same piece, not a near one
            if both >= 4 and both >= 0.6 * min(len(w), len(v)):
                hits.append(x)
        return hits[0] if len(hits) == 1 else None
    for t in names:
        hit = next((x for x in rows if t.isdigit() and x["n"] == int(t)), None) or next(
            (x for x in rows if same(x["title"], was or t)), None) or next((x for x in rows if same(x["title"], t)), None) \
            or (None if t.isdigit() else (cut(was or t) or near(was or t)))
        if t.isdigit() and not hit:
            return {"error": "%s has no piece %s: %s" % (pid, t, ", ".join(str(x["n"]) for x in rows) or "none")}
        fixed = bool(hit) and hit.get("from") == "task"
        if status == "drop":
            if fixed and not str(why or "").strip():
                return {"error": "piece %d is the task's: drop it with --why \"<why it is not needed>\" (he reads it)" % hit["n"]}
            if fixed:
                hit.update(status="dropped", why=re.sub(r"\s+", " ", why).strip()[:200])
            else:
                rows = [x for x in rows if x is not hit]
        elif hit:
            # a piece named again by a session that takes over is not undone by it; the task's words for a piece stay
            longer = hit["title"].strip().lower().startswith(t.strip().lower())     # GC1: never cut to a shorter title
            hit.update(title=hit["title"] if fixed or t.isdigit() or longer else t, status=_state.row_status(hit) if status == "open" else status)
        elif known and any(x.get("from") == "task" for x in rows):
            continue
        elif len(rows) >= 30:
            return {"error": "%s has 30 pieces: a step that needs more is several steps" % pid}
        else:
            rows.append({"n": max([x["n"] for x in rows] + [0]) + 1, "title": t, "status": status})
    beat = {"heartbeat": _steps._now_z()} if status in ("doing", "done") else {}   # CL64: the part marks its own pieces
    if rows != _posts._as_list(p.get("subtasks")) and not _steps._board_write("update", "posts", pid, dict({"subtasks": rows}, **beat)):
        return {"error": "the board did not take it (is the board server running?)"}
    res = {"post": pid, "done": sum(_state.row_status(x) == "done" for x in rows), "of": len([x for x in rows if _state.row_status(x) != "dropped"])}
    # CL44 (item 10): auto-checkpoint on the step's own branch when a piece is finished so progress is committed in git.
    if (status == "done" and db_path is None and os.environ.get("KIT_AUTO_CHECKPOINT") != "0"
            and (_posts._kit_config().get("kit") or {}).get("auto_checkpoint", True) is not False):
        cur_br = _common.git("branch", "--show-current", cwd=K("ROOT")).stdout.strip()
        named_br = str(p.get("branch") or "").strip()
        part_slug = _posts._slug(str(p.get("part") or ""), 24)
        on_mine = bool(cur_br) and (
            (named_br and cur_br == named_br)
            or (len(part_slug) >= 2 and re.search(r"(^|[-/_])%s($|[-/_])" % re.escape(part_slug), cur_br, re.I))
        )
        if on_mine:
            ck = checkpoint(post=pid, message="piece %s done" % ", ".join(names), quiet=True, on_step_branch=True)
            if ck.get("committed"):
                res["checkpoint"] = ck["sha"]
    return res


_CK_SECRETS = (".env", ".env.*", "*.pem", "*.key", "*.p12", "*.pfx", "*.jks", "*.keystore", "keystore.properties",
               "id_rsa*", "id_ed25519*", "*credentials*.json", "*secret*", ".netrc", ".npmrc", ".pypirc")
# measured: 2026-12-04, this repo's largest tracked file is 1.2 MB, p99 854 KB (692 files, git ls-files): a file past
# 2 MiB is not one this kit has ever committed
_CK_MAX_FILE = 2 * 1024 * 1024


def checkpoint(post=None, message=None, push=False, quiet=False, on_step_branch=False, stamp=False, url=None, token=None):
    """CL44 (item 10 / CL17): commit in-progress work on the step's branch (never on the trunk or detached HEAD)
    so a session limit or crash never leaves work only uncommitted in a worktree. `stamp` (CL17, `kit.py checkpoint
    <post>`): the post then carries `checkpoint` {branch, sha, at, pushed}, what a relaunched part continues from."""
    res = _checkpoint_commit(post=post, message=message, push=push, on_step_branch=on_step_branch)
    if stamp and post and res.get("ok") and res.get("branch"):
        sha = res.get("sha") or _common.git("rev-parse", "--short", "HEAD", cwd=K("ROOT")).stdout.strip()
        pushed = res.get("pushed")
        if pushed is None and not res.get("committed"):          # a clean tree: is this commit on origin already?
            pushed = _common.git("branch", "-r", "--contains", "HEAD", "--list", "origin/" + res["branch"], cwd=K("ROOT")).stdout.strip() != ""
        ck = {"branch": res["branch"], "sha": sha, "at": _steps._now_z(), "pushed": bool(pushed)}
        fields = {"checkpoint": ck, "branch": res["branch"], "updated_at": ck["at"], "heartbeat": ck["at"]}
        try:
            done = _checkout._local_update(url or _board_git.local_board_url(), _config_sync._resolve_board_token(token), "posts", post, fields) is not None
        except Exception:
            done = False
        if not done and not url:       # LG2: a board named by the caller is the only one written, never the config's
            done = _steps._board_write("update", "posts", post, fields)
        res = dict(res, stamped=ck if done else False)
    return res


def _git_in_progress(cwd=None):
    """Active git multi-step op ('merge', 'rebase', 'cherry-pick', 'revert') if in progress, else ''."""
    for f, name in (("MERGE_HEAD", "merge"), ("REBASE_HEAD", "rebase"), ("rebase-merge", "rebase"),
                    ("rebase-apply", "rebase"), ("CHERRY_PICK_HEAD", "cherry-pick"), ("REVERT_HEAD", "revert")):
        r = _common.git("rev-parse", "--git-path", f, cwd=cwd or K("ROOT"))
        p = (r.stdout or "").strip() if r.returncode == 0 else ""
        if p and os.path.exists(p if os.path.isabs(p) else os.path.join(cwd or K("ROOT"), p)):
            return name
    return ""


def _kit_install_prefixes(root):
    """CA5: the paths install.py writes the kit's own files to (kit_manifest.PREFIXES), when this project has not
    committed its kit install (git tracks no file under .kit/); () when it has (this repo: .kit/ is tracked, its new
    files are the step's) or the list cannot be read."""
    if _common.git("ls-files", "--", ".kit/", cwd=root).stdout.strip():
        return ()
    import importlib.util
    for cand in (os.path.join(root, ".kit", "kit_manifest.py"), os.path.join(root, "kit", "kit_manifest.py")):
        if os.path.isfile(cand):
            try:
                spec = importlib.util.spec_from_file_location("kit_manifest_ck", cand)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                return tuple(mod.PREFIXES)
            except Exception:  # noqa: BLE001 - no list: nothing is left out for it
                return ()
    return (".kit/",)


def _checkpoint_commit(post=None, message=None, push=False, on_step_branch=False):
    cfg = _posts._kit_config()
    k = cfg.get("kit") or {}
    trunk = str(k.get("main_branch") or "main")
    br = _common.git("branch", "--show-current", cwd=K("ROOT")).stdout.strip()
    op = _git_in_progress(K("ROOT"))                # CL83: a stopped rebase has a detached HEAD, refused below with its files
    if not br and not op:
        return {"ok": False, "committed": False, "why": "detached HEAD: switch to your step branch first"}
    if br in (trunk, "main", "master", "board-mirror", "kit-usage") or br.startswith("wip/"):
        if on_step_branch:
            return {"ok": True, "committed": False, "why": "skipped on trunk/system branch %s" % br}
        return {"ok": False, "committed": False, "why": "refusing to checkpoint on branch %s (use a step branch)" % br}
    if op:
        la = _landing_mod()                    # CL83: nothing committed, but a file with markers is named
        marked = la.marked_files(K("ROOT")) if la and hasattr(la, "marked_files") else []
        why = la.in_progress_text(op, marked) if la and hasattr(la, "in_progress_text") else \
            "git %s is in progress: resolve and finish it before checkpointing" % op
        return {"ok": False, "committed": False, "refused": True, "branch": br, "why": why, "marked": marked}
    st = _common.git("status", "--porcelain", "--untracked-files=all", cwd=K("ROOT"))
    if st.returncode != 0 or not st.stdout.strip():
        res = {"ok": True, "committed": False, "branch": br, "why": "working tree clean"}
        if (push or k.get("checkpoint_push")) and _common.git("rev-list", "-1", "HEAD", "--not", "--remotes=origin", cwd=K("ROOT")).stdout.strip():
            pushed = _checkpoint_push(br, _landing_mod())
            return dict(res, **pushed) if isinstance(pushed, dict) else dict(res, pushed=pushed)
        return res
    never = tuple((k.get("guard") or {}).get("never_add") or ()) + _CK_SECRETS
    # Stage tracked modifications and safe untracked files (skip secrets, oversized files, .kit/run/, .kit/board_data/)
    # what is staged already is committed as it is (CL71: an ignored file staged for removal, `git rm --cached`, would
    # make `git add` fail); the rest is added
    staged = set(_common.git("diff", "--cached", "--name-only", cwd=K("ROOT")).stdout.splitlines())
    tracked = [x for x in _common.git("diff", "--name-only", cwd=K("ROOT")).stdout.splitlines() + sorted(staged)
               if x not in staged or os.path.exists(os.path.join(K("ROOT"), x)) and not _launch._git_ok("check-ignore", "-q", "--no-index", x)]
    untracked = _common.git("ls-files", "--others", "--exclude-standard", "-z", cwd=K("ROOT")).stdout.split("\0")
    to_add, left, kit_left = [], [], []
    # CA5 (command audit 2026-12-10 § 5): a checkpoint is the step's files: an uncommitted kit install (102 files) is
    # never swept into the step's branch
    install = _kit_install_prefixes(K("ROOT"))
    new = set(x for x in untracked if x)
    for f in sorted(set(x for x in tracked + untracked if x)):
        low = f.lower().replace("\\", "/")
        if low.startswith(".kit/run/") or low.startswith(".kit/board_data/"):
            continue
        if f in new and install and any(low == pre or low.startswith(pre) for pre in install):
            kit_left.append(f)
            continue
        if any(fnmatch.fnmatch(low, p.lower()) or fnmatch.fnmatch(os.path.basename(low), p.lower()) for p in never):
            if not low.startswith(".kit/"):
                left.append(f)
            continue
        fp = os.path.join(K("ROOT"), f)
        if os.path.isfile(fp):
            try:
                if os.path.getsize(fp) > _CK_MAX_FILE:
                    continue
            except OSError:
                continue
        to_add.append(f)
    if not to_add:
        return {"ok": True, "committed": False, "branch": br, "why": "nothing safe to stage"}
    add_r = _common.git("add", "--", *to_add, cwd=K("ROOT"))
    if add_r.returncode != 0:
        return {"ok": False, "committed": False, "branch": br, "why": add_r.stderr.strip() or "git add failed"}
    if not _common.git("diff", "--cached", "--name-only", cwd=K("ROOT")).stdout.strip():
        return {"ok": True, "committed": False, "branch": br, "why": "nothing staged"}
    la = _landing_mod()
    marks = la.conflict_hits("HEAD", cached=True, cwd=K("ROOT")) if la and hasattr(la, "conflict_hits") else []
    if marks:                                  # CL71: a file with a merge's conflict markers is never committed
        _common.git("reset", "-q", "--", *to_add, cwd=K("ROOT"))
        return {"ok": False, "committed": False, "refused": True, "branch": br, "why": la.conflict_text(marks)}
    if la and (push or k.get("checkpoint_push")):
        # CL55: what would leave for GitHub is read first; a secret-looking value commits nothing and pushes nothing
        hits = la.secret_hits(la.push_base("HEAD"), cached=True, cwd=K("ROOT"))
        if hits:
            _common.git("reset", "-q", "--", *to_add, cwd=K("ROOT"))
            return {"ok": False, "committed": False, "refused": True, "branch": br, "why": la.hits_text(hits)}
    note = ""
    if not post:                               # CL50: the worktree's recorded step, KIT_POST only when it agrees
        post, note = _own_step()
    label = str(post or br)
    msg = "checkpoint(%s): %s" % (label, str(message or "save progress").strip()[:120])
    if left:
        msg += "\n\nLeft out (secret-named, never committed): %s" % ", ".join(left[:20])
    if kit_left:
        msg += "\n\nLeft out (the kit's install, not committed in this project): %d file(s)" % len(kit_left)
    c_args = []
    if not _common.git("config", "user.name", cwd=K("ROOT")).stdout.strip():
        c_args += ["-c", "user.name=board kit"]
    if not _common.git("config", "user.email", cwd=K("ROOT")).stdout.strip():
        c_args += ["-c", "user.email=kit@localhost"]
    cr = _common.git(*c_args, "commit", "-q", "-m", msg, cwd=K("ROOT"))
    if cr.returncode != 0:
        return {"ok": False, "committed": False, "branch": br, "why": (cr.stderr or cr.stdout).strip() or "git commit failed"}
    sha = _common.git("rev-parse", "--short", "HEAD", cwd=K("ROOT")).stdout.strip()
    try:
        stamp = os.path.join(K("ROOT"), ".kit", "run", "checkpoint-last")
        os.makedirs(os.path.dirname(stamp), exist_ok=True)
        open(stamp, "a").close()
        os.utime(stamp, None)
    except OSError:
        pass
    pushed = _checkpoint_push(br, la) if (push or k.get("checkpoint_push")) else False
    if isinstance(pushed, dict):
        return dict(pushed, committed=True, sha=sha, message=msg, **({"step_note": note} if note else {}))
    res = {"ok": True, "committed": True, "branch": br, "sha": sha, "message": msg, "pushed": pushed, "left_out": left, "kit_left_out": len(kit_left)}
    return dict(res, step_note=note) if note else res


def _write_step(root, pid):
    """CL50: `.kit/run/step` in `root` names `pid`: the step this worktree is for."""
    try:
        path = os.path.join(root, ".kit", "run", "step")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(str(pid).strip() + "\n")
    except OSError:
        pass


def _own_step(branch_post=""):
    """CL50: (this worktree's step, a once-only note when KIT_POST names another), from .kit/landing.py; without it,
    KIT_POST as before."""
    la = _landing_mod()
    if la and hasattr(la, "own_step"):
        try:
            return la.own_step(K("ROOT"), branch_post)
        except Exception:
            pass
    return str(os.environ.get("KIT_POST") or branch_post or ""), ""


def _landing_mod(need=None):
    """P3.1a: kitcore.landing, working on this ROOT (it was .kit/landing.py loaded from disk; `need` is kept for its
    callers: the kit's own copy always has every function)."""
    _landing_core.ROOT = K("ROOT")
    return _landing_core


def _checkpoint_push(br, la=None):
    """The step's branch to origin, never forced; True, False (origin did not take it), or a refusal (a secret in commits
    origin lacks: the session's own, made before this checkpoint)."""
    if la:
        hits = la.secret_hits(la.push_base("HEAD"), "HEAD", cwd=K("ROOT"))
        if hits:
            return {"ok": False, "refused": True, "branch": br, "pushed": False, "why": la.hits_text(hits)}
    return _common.git("push", "-q", "-u", "origin", "HEAD:refs/heads/%s" % br, timeout=120, cwd=K("ROOT")).returncode == 0


def pieces_file(pid, p):
    """.kit/run/pieces/<post>.json: the files each piece names, for the activity hook (it shows the piece being worked on)."""
    rows = [{"n": x["n"], "files": x["files"]} for x in pieces_of(p) if x.get("files")]
    if rows:
        try:
            path = os.path.join(K("ROOT"), ".kit", "run", "pieces", pid + ".json")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(rows, fh)
        except OSError:
            pass


def subtask_lines(p, taking_over=False, task_shown=True):
    """A step's pieces under its resume. CL77: a piece cut from the task's own numbered line is printed as its number
    only (the task above holds its text: a part read each heading twice); a piece added by `sub` keeps its title.
    task_shown=False: no task printed above, so every piece keeps its title."""
    rows = pieces_of(p)
    if not rows:
        return []
    pieces_file(str(p.get("id") or ""), p)
    pid = p.get("id") or "<post>"
    n = [_state.row_status(x) for x in rows]
    mark = {"done": "x", "doing": "~", "dropped": "-", "planned": ">"}
    out = ["", "## Its pieces (%d of %d done)" % (n.count("done"), len(n) - n.count("dropped"))]
    task_lines = {int(k) for k, _ in re.findall(r"(?m)^(\d{1,2})[.)][ \t]+(\S.*)$", str(p.get("task") or ""))}
    from_task = [x for x in rows if task_shown and x.get("from") == "task" and x["n"] in task_lines]
    if from_task:
        out.append("- the task's numbered lines above: " + " · ".join("[%s] %d" % (mark.get(_state.row_status(x), " "), x["n"]) for x in from_task))
    out += ["- [%s] %d. %s" % (mark.get(_state.row_status(x), " "), x["n"], x["title"]) for x in rows if x not in from_task]
    if pieces_open(p):
        out.append("He sees these under your step. As each is finished: `python3 -I .kit/kit.py sub %s <number> --status done` (several numbers: "
                   "`1 2`). `done` refuses the step while one is open; one that is not needed: `--status drop --why \"...\"`; one for after "
                   "the land: `--status planned` (shown as next, never holds the land). Go on from the first that is not done." % pid)
    return out


