"""kitcore.step_new: a new step and its post, finding and starting a step, dropping one, red on main as steps, and the suite recheck."""
import json
import os
import re
import subprocess
import sys
import time
from kitcore import board_store as _board_store
from kitcore import checkout as _checkout
from kitcore import common as _common
from kitcore import queue_order as _queue_order
from kitcore import state as _state
from kitcore.landing import K
from kitcore import launch as _launch
from kitcore import config_sync as _config_sync
from kitcore import board_facts as _board_facts
from kitcore import artifact as _artifact
from kitcore import guide as _guide
from kitcore import board_git as _board_git
from kitcore import posts as _posts
from kitcore import steps as _steps


def owning_jobs(posts, train, q):
    """R31 at the action (LC1): the open jobs that own a new bug step's area: on its train, or touching a file it names.
    [{post, part, state, why}], oldest first; [] for a step that is not a bug fix."""
    me = _queue_order.step_facts("", q)
    if not me["bug"]:
        return []
    out = []
    for pid, p in sorted(posts.items(), key=lambda x: str(x[1].get("created_at") or "") if isinstance(x[1], dict) else ""):
        if pid.startswith("_") or not isinstance(p, dict) or p.get("removed") or not str(p.get("part") or "").strip():
            continue
        if _state.post_state(p) not in ("idle", "running"):
            continue
        same = _steps._norm_train(p.get("train")) == _steps._norm_train(train)
        files = sorted(me["files"] & _queue_order.step_facts(pid, p)["files"])
        if same or files:
            out.append({"post": pid, "part": str(p.get("part")), "state": _state.parse_status(p).raw or _state.post_state(p),
                        "why": "on train %s" % _steps._norm_train(train) if same else "touches %s" % ", ".join(files[:3])})
    return sorted(out, key=lambda o: not o["why"].startswith("on train"))     # its own train's job first


def add_as_item(o, part, title, task, posts, db_path=None):
    """R31 + D8 (LC1): a bug fix whose area an open job owns goes on that job as an item: a piece on its post, the fix's
    task appended to the job's task, and the call that tells the job's session. No new job; one line says so."""
    jid = o["post"]
    item = re.sub(r"\s+", " ", "%s: %s" % (part, title or part)).strip()[:120]
    r = _guide.subtask(jid, item, "open", db_path=db_path)
    if r.get("error"):
        return {"error": "step %s: its fix could not go on open job %s as an item: %s" % (part, o["part"], r["error"])}
    p = _posts._get_post(jid, db_path=db_path) or dict(posts.get(jid) or {})
    old = str(p.get("task") or "").rstrip()
    add = "Item %s (added by `step new`, %s, R31): %s" % (item, _steps._now_z()[:10], (task or title or part).strip())
    fields = {"task": (old + "\n\n" + add) if old else add}
    _steps._board_write("update", "posts", jid, fields)
    rows = [x for x in _guide.pieces_of(dict(p, **fields)) if x.get("title")]
    n = next((x["n"] for x in rows if x["title"].strip().lower() == item.lower()), None)
    res = {"post": jid, "item_of": jid, "item": n, "adopted": True, "owned_by": o,
           "said": "%s is not a job of its own: it is item %s of open job %s (`%s`, %s) (R31; a job of its own: --own-job "
                   "\"<why>\")" % (part, n or "?", o["part"], jid, o["why"])}
    if _board_git.artifact_here():
        try:
            fields["subtasks"] = p.get("subtasks") or rows
            res["artifact_write"] = _artifact.artifact_fields([(jid, fields, ())])[0]
        except Exception as e:  # noqa: BLE001 - said, never a quiet local-only write
            res["artifact_write"] = "NOT SENT: %s: `python3 -I .kit/kit.py artifact post %s`" % (e, jid)
    sess = str(p.get("session_id") or "")
    if sess and not sess.startswith("pending"):
        res["message"] = {"session_id": sess, "message": "New item %s on your post %s: %s. Check post %s." % (
            n or "", jid, item[:80], jid)}
    return res


def step_new(train, part, title, task="", parent=None, sources=(), model=None, review=True, db_path=None, cli=None,
             board=None, keep_whole=None, keep_train=None, damage=None, after=(), kind=None, no_after=None, milestone=False,
             own_job=None):
    """A train step: its post (adopted when the train already has one for that part, never duplicated) and its
    generated prompt. Returns {post, adopted, prompt, prompt_written, launch} or {error}. On an attached board (CL25)
    also {board, artifact_write}: the post is a file under .kit/run/artifact/out/repos/<id>/posts/, sent by the one
    board call `artifact_write` names (the orchestrator guard lets that file through)."""
    posts = _steps._all_posts(db_path)
    if not posts and _config_sync.BOARD_ERRORS:
        return {"error": "cannot read the board: %s" % _config_sync.BOARD_ERRORS[-1]}
    att, att_posts = _steps._step_board(train, posts, board)
    if att:
        posts = att_posts
    found = None
    for pid, p in posts.items():
        if pid.startswith("_") or p.get("removed"):
            continue
        if _steps._norm_train(p.get("train")) == _steps._norm_train(train) and str(p.get("part") or "").strip().lower() == part.lower():
            if found is None or str(p.get("created_at") or "") > str(posts[found].get("created_at") or ""):
                found = pid
    if found and milestone and not att and posts[found].get("review_auto") is not True:
        _steps._board_write("update", "posts", found, {"review_auto": True})   # SW1: an existing step made a milestone
    if found:
        rel = "docs/prompts/%s.md" % found      # CL54: written from the post at launch
        res = {"post": found, "adopted": True, "prompt": rel, "prompt_written": False,
               "launch": _steps._launch_line(part, rel, model, cli=cli)}
        if att:
            res["board"] = att
        return res
    why_train = _steps.train_check(posts, train) if not keep_train else ""
    if why_train:
        # CA6: --keep-train only where it applies (a closed train); a train that does not exist is started, never kept
        closed = bool(_steps.train_record(posts, train)) or bool(_steps.train_steps(posts, train))
        return {"error": "step %s: %s.%s" % (part, why_train, " (A step that must go on this train anyway: --keep-train "
                                                                 "\"<why>\".)" if closed else ""), "train_refused": True}
    why_split = _steps.split_check(_guide.task_pieces(task))
    if why_split and not keep_whole:
        return {"error": "step %s is several steps: %s\nPlan one `step new` per group, or keep it whole with --keep-whole "
                         "\"<why these must be one part>\" (recorded on the post)." % (part, why_split), "split": True}
    if not str(own_job or "").strip() and not att:
        # R31 (the owner, 2026-12-12: "there's clearly nothing forcing it, since every new orchestrator does the same";
        # then "That's against the prebaked rule", D8): the fix becomes an item of the job that owns its area, by itself
        owners = owning_jobs(posts, train, {"title": title, "task": task, "body": task, "kind": kind, "damage": damage,
                                            "part": part, "train": train})
        if owners:
            return add_as_item(owners[0], part, title, task, posts, db_path=db_path)
    named = _queue_order.after_missing(posts, task, part, after, title=title)
    if named and not str(no_after or "").strip():
        return {"error": "step %s names open step%s %s in its words and does not wait on %s (F27): add %s, or say why it "
                         "does not build on %s with --no-after \"<why>\"." % (
                             part, "" if len(named) == 1 else "s", ", ".join("%s (%s, `%s`)" % (r["part"], r["state"], r["post"]) for r in named),
                             "it" if len(named) == 1 else "them", " ".join("--after %s" % r["part"] for r in named),
                             "it" if len(named) == 1 else "them"), "after_missing": named}
    title = re.sub(r"^\s*%s\b[\s:.-]*" % re.escape(part), "", title or part, flags=re.I) or title or part
    base = "%s-%s" % (_posts._slug(part, 12), _posts._slug(title))
    pid, n = base, 2
    while pid in posts:
        pid = "%s-%d" % (base, n)
        n += 1
    doc = {"title": title, "part": part, "train": train, "column": "info", "status": "planned", "body": task or "", "task": task or "",
           "from": "orchestrator", "planned_by": "orchestrator", "created_at": _steps._now_z()}
    if _guide.task_pieces(task):
        doc["subtasks"] = _guide.task_pieces(task)
    if parent:
        doc["parent"] = parent
    if why_split and keep_whole:
        doc["kept_whole"] = str(keep_whole)
    if keep_train:
        doc["kept_on_train"] = str(keep_train)
    if sources:
        doc["sources"] = list(sources)
    if review is False:
        doc["review_auto"] = False
    elif milestone:                                # SW1: under kit.review.auto milestone (the default), it gets its review
        doc["review_auto"] = True
    if damage:                                     # R6: what was lost or put at risk, and who found it
        doc["damage"] = str(damage)
    if after:
        doc["after"] = [str(x) for x in after]
    if named and str(no_after or "").strip():          # M16: named open steps it does not wait on, and why
        doc["not_after"] = {"steps": [r["part"] for r in named], "why": str(no_after)}
    if kind in ("bug", "feature"):
        doc["kind"] = kind
    if str(own_job or "").strip():                     # R31: why this bug fix is a job of its own, not an item
        doc["own_job"] = str(own_job)
    if not att:                                    # CL54: where to work, in the post and so in its prompt
        here = _common.git("rev-parse", "--abbrev-ref", "HEAD", cwd=K("ROOT")).stdout.strip()
        if here and here != "HEAD":
            doc["work_branch"] = here
            gh = _checkout._github_url()
            if gh:
                doc["repo"] = gh.replace("https://github.com/", "")
    write = None
    if att:
        fp = os.path.join(os.path.abspath(_board_git._art_dir()), "out", "repos", att, "posts", pid + ".json")
        os.makedirs(os.path.dirname(fp), exist_ok=True)
        _config_sync.write_doc(fp, doc)
        write = {"action": "set", "url": _board_git.artifact_url() or str(K("CONFIG").get("board_url") or ""),
                 "collection": _board_store.repo_collection(att), "doc_id": pid, "file_path": fp}
    elif not _steps._board_write("set", "posts", pid, doc):
        return {"error": "the board did not take step %s (is the board server running?)" % part}
    elif _board_git.artifact_here():
        _artifact.mark_new_post(pid)
    # CL54: the task is written once, on the post; `kit.py launch` generates docs/prompts/<pid>.md from it and commits it
    rel, made = "docs/prompts/%s.md" % pid, False
    rec = _steps.train_record(posts, train)
    res = {"post": pid, "adopted": False, "pieces": len(doc.get("subtasks") or []), "prompt": rel, "prompt_written": made,
           "train_goal": (rec or {}).get("goal") or "(none written: `kit.py trains new`)",
           "launch": _steps._launch_line(part, rel, model, cli=cli) if rel else None}
    # R6: the new step against every open one: the whole queue re-ranked, and the running steps it would undo told to pause
    ranked = dict(posts, **{pid: doc})
    res["queue"] = _queue_order.queue_lines(ranked, limit=12)
    pauses = _queue_order.pause_messages(ranked, pid)
    if pauses:
        res["pause"] = pauses
        rfmt = _board_git._rule("reply_format", cli)
        pause_how = {
            "claude_remote": "send_message (claude-code-remote) to its session_id",
            "claude_cli": "SendMessage to its session_id",
            "agy": "send_message to its conversation",
            "none": "post a comment on its step (no inter-session message on this platform)",
        }[rfmt]
        res["next_pause"] = "for each `pause` entry: %s with its message; it pauses at its next save point" % pause_how
    if att:
        res.update({"board": att, "artifact_write": write,
                    "next": "send the post: %s" % _board_store.printed(write)})
    return res


# ---------------------------------------------------------------- CL85: a suite red on main is a step at once
RED_TITLE = "Red on main: %s"
RED_TRAIN = "green-main"


def _red_suite(p):
    """The suite a red-on-main step is for, or ''."""
    m = re.match(r"^Red on main: (\S+)$", str((p or {}).get("title") or "").strip())
    return str((p or {}).get("red_on_main") or (m.group(1) if m else ""))


def red_steps(posts):
    """[(post id, suite, post)] of the open red-on-main steps, oldest first (CL85)."""
    rows = [(pid, _red_suite(p), p) for pid, p in (posts or {}).items()
            if isinstance(p, dict) and not str(pid).startswith("_") and _red_suite(p) and (not _state.is_closed(p))]
    return sorted(rows, key=lambda r: (str(r[2].get("created_at") or ""), r[0]))


RED_NOTES_REF = "kit-tests"      # run_all_tests.py's NOTES_REF: what passed on a trunk commit (a recheck on main; TS1: never a full run)


def _main_green(root=None):
    """RM1: (origin/<trunk>'s commit, the suites noted as passed on it), or ("", set()). Local only: no fetch."""
    root = root or K("ROOT")
    trunk = _common.trunk()
    try:
        sha = _common.git("rev-parse", "-q", "--verify", "origin/%s^{commit}" % trunk, cwd=root, timeout=10).stdout.strip()
        if not sha:
            return "", set()
        # signal: git's own exit decides; the timeout only stops a git call that hangs
        r = _common.git("notes", "--ref", RED_NOTES_REF, "show", sha, cwd=root, timeout=10)
        d = json.loads(r.stdout) if r.returncode == 0 and r.stdout.strip() else {}
    except (OSError, subprocess.SubprocessError, ValueError):
        return "", set()
    return sha, set((d.get("passed") or {}) if isinstance(d, dict) else {})


def red_close_green(posts, suites=None, sha="", root=None):
    """RM1: the open red-on-main steps whose suite passed on main close themselves (the owner, 2026-12-04: tests/
    test_cl16_board_in_git.py filed four red steps in a day, and two were dropped by hand once green again).
    `suites`: the ones seen passing on `sha`; None: what origin/<trunk>'s commit has noted as passed. Each closed post
    is updated in `posts` too, so the rest of a resume reads it closed. Returns [(post id, suite)]."""
    if suites is None:
        sha, suites = _main_green(root)
    suites, closed = set(suites or ()), []
    for pid, suite, p in red_steps(posts):
        if suite not in suites:
            continue
        fields = {"removed": True, "status": "dropped",
                  "result": "Closed by itself: %s passed on main%s (RM1)." % (suite, (" at %s" % sha[:9]) if sha else "")}
        if _steps._board_write("update", "posts", pid, fields):
            p.update(fields)
            closed.append((pid, suite))
    return closed


def resume_check(posts, alive=None):
    """RA1 (the owner, 2026-12-04: "Is there any accountability check for commands like resume, to make sure it's
    showing the proper stuff?"): what resume's trains and red list say, checked against git, read-only. Returns the
    problems, one line each: an open step whose own commits are on the trunk shown without saying so (CL89, BW1, CL81,
    GT1, LW1 were called stalled), a step shown on the trunk with no commit of its own there, a landed stamp holding no
    commit of the step's own (RA1's own, at its first resume). The truth is read from each branch's own commits, not
    from the stamp resume reads. Red-on-main entries are dated in resume itself (red_age): a rerun is `step drop`."""
    g, tref, out = _posts._post_gate(), _launch._trunk_ref(), []
    text = "\n".join(_board_facts._train_lines(posts, alive)[0])
    shown = {}
    for ln in text.splitlines():
        m = re.match(r"^- \[.\] \S+ `([^`]+)`", ln)
        if m:
            shown[m.group(1)] = ln
    for pid, p in sorted(posts.items()):
        if pid.startswith("_") or not isinstance(p, dict) or p.get("removed") or g is None or not g.is_step(p):
            continue
        st = _state.parse_status(p).raw.lower()
        if _state.post_state(p) in ("done", "closed", "held") or not ("progress" in st or st == "planned"):
            continue
        part, br, stamp = p.get("part") or pid, _steps.step_branch(p), str(p.get("landed") or "")
        fact = _state.landed(p, pid)
        if stamp and fact.stamp is False:
            out.append("%s (`%s`): stamped landed at %s, which %s" % (part, pid, stamp[:9], "holds no commit of its own"
                       if _launch._git_ok("merge-base", "--is-ancestor", stamp, tref) else "is not on the trunk"))
        on = [c for c in (fact.own, fact.integrated) if c]   # a squash (IA1) leaves its record only
        ln = shown.get(pid)
        if ln is None:
            continue                                     # not in the trains (past a cap): nothing said to check
        says = "its work is on the trunk" in ln
        if on and not says:
            out.append("%s (`%s`): its own work is on the trunk (at %s), resume shows it %s" % (
                part, pid, on[0][:9], "stalled" if "stalled" in ln else "open, with no word of it"))
        elif says and not on and fact.stamp is not None:
            out.append("%s (`%s`): resume says its work is on the trunk, no commit of its own is there" % (part, pid))
    return out


def red_age(pid, p, now=None):
    """RA1: how old a red-on-main entry is and how many trunk commits came since, so a stale one shows (the owner,
    2026-12-04: three suites listed red were green on main): ", filed 5 h ago, 12 trunk commit(s) since, not
    rechecked: `kit.py step drop <post>` reruns it and closes it if green" ('' when nothing to tell)."""
    since = _launch._epoch(p.get("created_at"))
    if since is None:
        return ""
    now = _launch._epoch(now) if now else int(time.time())
    h = max(0, (now - since) // 3600)
    n = _common.git("rev-list", "--count", "--first-parent", "--since=%d" % since, _launch._trunk_ref(), cwd=K("ROOT")).stdout.strip()
    n = int(n) if n.isdigit() else 0
    return ", filed %d h ago%s" % (h, (", %d trunk commit(s) since, not rechecked: `kit.py step drop %s` reruns it and "
                                      "closes it if green" % (n, pid)) if n else "")


def red_main_lines(posts, close=True):
    """CL85: the open red-on-main steps, for the top of the orchestrator's resume (before any train). RM1: a step whose
    suite has passed on main since closes itself first, said in one line."""
    try:
        closed = red_close_green(posts) if close else []
    except Exception:  # noqa: BLE001  never lose the resume over it
        closed = []
    rows = red_steps(posts)
    if not rows and not closed:
        return []
    out = ["", "## Red on main (fix these first: every part meets them)"]
    out += ["- closed by itself: `%s` %s passed on main" % (pid, suite) for pid, suite in closed]
    if not rows:
        return out
    for pid, suite, p in rows:
        st = _state.parse_status(p).raw or "planned"
        out.append("- `%s` %s: %s (%s%s)" % (pid, p.get("part") or pid, suite, st, red_age(pid, p)))
    out.append("Launch each not running now (`kit.py launch <post>`): a red suite on main stops every part's run.")
    return out


def step_find(part, train=None, db_path=None):
    """The post of a step by its part (and train): how a task finds its step again without the session that made it."""
    part = str(part or "").strip().lower()
    hits = [x for x in [(pid, q) for pid, q in _steps._all_posts(db_path).items() if not pid.startswith("_") and not q.get("removed")]
            if part and str(x[1].get("train") or "").strip() and str(x[1].get("part") or "").strip().lower() == part
            and (not train or _steps._norm_train(x[1].get("train")) == _steps._norm_train(train))]
    if len(hits) != 1:
        return {"error": "%d steps with part %s%s" % (len(hits), part, (" on train %s" % train) if train else "")}
    return {"post": hits[0][0], "train": _steps._norm_train(hits[0][1]["train"])}


def step_start(pid):
    return {"post": pid, "ok": _steps._board_write("update", "posts", pid, {"status": "in progress"})}


# signal: the suite's own pass or fail decides the drop; 1800 s is the test runner's own cap for one suite run alone
# (MainCheck), so the recheck never stops one the runner would let finish
SUITE_RECHECK_S = 1800     # step drop's recheck of a red suite: run_all_tests' own cap for one suite alone


def _suite_green(suite, root=None):
    """True when run_all_tests says this one suite passes here (it reuses its record of suites that passed on these
    very files, so a green suite costs seconds)."""
    root = root or K("ROOT")
    name = os.path.splitext(os.path.basename(str(suite or "")))[0]
    if not name:
        return False
    r = subprocess.run([sys.executable, os.path.join(root, "scripts", "run_all_tests.py"), "--keep-going", name], cwd=root,
                       capture_output=True, text=True, timeout=SUITE_RECHECK_S)
    return r.returncode == 0 and " 0 failed" in (r.stdout or "")


def step_drop(pid, db_path=None, root=None, say=None):
    p = _steps._all_posts(db_path).get(pid) or {}
    suite = str(p.get("red_on_main") or "").strip()
    if suite and not _state.is_closed(_state.parse_status(p).raw):
        # the owner, 2026-12-04: an open post is read at every resume; a red-on-main step whose suite is green again
        # has nothing left to do, whoever started it
        # RM1: the recheck can take as long as the suite (up to 1800 s): said first, so it does not look hung
        head = _common.git("rev-parse", "--short", "HEAD", text=True, cwd=root or K("ROOT")).stdout.strip()
        say = say or (lambda m: print(m, file=sys.stderr, flush=True))
        say("step drop: rechecking %s: running it on %s here (up to %d s; it is working, not hung)..." % (
            suite, head or "this checkout", SUITE_RECHECK_S))
        if not _suite_green(suite, root):
            return {"post": pid, "ok": False, "why": "kept: %s is not green here yet" % suite}
        return {"post": pid, "ok": _steps._board_write("update", "posts", pid, {
            "removed": True, "status": "dropped", "result": "Dropped: %s is green again on %s." % (suite, head)})}
    st = _state.parse_status(p).raw
    unstarted = st == "planned" or (st.startswith("held") and str(p.get("held_prev_status") or "") == "planned")
    if not unstarted or p.get("session_id"):        # a held step that never ran is dropped like a planned one
        return {"post": pid, "ok": False, "why": "kept: a part already started it"}
    return {"post": pid, "ok": _steps._board_write("update", "posts", pid, {"removed": True})}


