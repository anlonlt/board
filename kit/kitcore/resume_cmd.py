"""kitcore.resume_cmd: resume, start and the role's setup (P3.4b piece 11; was kitpy_resume.py)"""
import importlib.util
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from kitcore import (
    artifact as _artifact, blueprint as _blueprint, board_facts as _board_facts, board_git as _board_git, board_store as _board_store,
    checkout as _checkout, common as _common, compact as _compact, config_sync as _config_sync, guide as _guide,
    index as _index, launch as _launch, memory as _memory, platform as _platform_core, platform as _platform_mod,
    posts as _posts, queue_order as _queue_order, resume as _resume_core, resume_delta as _resume_delta,
    sessions as _sessions, state as _state, steps as _steps, trunk_gap as _trunk_gap,
)
from kitcore.landing import K
from kitcore import runtime_posts as _runtime_posts


def my_session_ids(p=None, session=None):
    """CL77: every id this session goes by on a post: whoami (a web `session_<id>`), the CLI's own id, KIT_SESSION_ID,
    the remote `cse_<id>`, and the name `kit.py launch` wrote for a CLI part (`<project>-<part>`), which a session
    holds only when launch started it for this very post (KIT_POST). A fresh part found its own id called "another
    session" and was told to continue its work."""
    ids = {str(session or ""), _sessions.whoami(), os.environ.get("CLAUDE_CODE_SESSION_ID") or "", os.environ.get("KIT_SESSION_ID") or "",
           _platform_core.remote_session_id()}
    p = p if isinstance(p, dict) else {}
    pid = str(p.get("id") or "")
    if p.get("part") and pid and os.environ.get("KIT_POST") == pid:
        ids.add("%s-%s" % (_posts._slug(_posts._kit_config().get("project") or "project"), _posts._slug(str(p["part"]), 24)))
    return {x for x in ids if x}


def _fresh_branch(p, session=None):
    """CL77: the post's branch is the one its launch is about to create: nothing was saved under it (no checkpoint, no
    wip save here) and the session the post names is this one (or none yet)."""
    br = str(p.get("branch") or "")
    if not br or p.get("checkpoint"):
        return False
    if _common.git("rev-parse", "--verify", "--quiet", "refs/remotes/origin/wip/" + br, cwd=K("ROOT")).returncode == 0:
        return False
    sess = str(p.get("session_id") or "")
    return not sess or sess.startswith("pending") or sess in my_session_ids(p, session)


def take_step_branch(p, session=None):
    """The step's branch brought in (`_take_branch`), then its last save looked at (CL55)."""
    lines = _take_branch(p, session=session)
    br = str(p.get("branch") or "")
    cur = _common.git("branch", "--show-current", cwd=K("ROOT")).stdout.strip()
    if br and not any(x.startswith("## FIRST") for x in lines) and (cur == br or (_posts._slug(str(p.get("part") or ""), 24) or "\0") in cur.lower()):
        try:
            lines += take_last_save(br)
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return lines


def lease_lines(m, cli=None, session=None):
    """P3.2b (CL82): a local orchestrator claims or renews the leader lease: at `kit.py start`, `land` and `done`."""
    if _platform_mod.caps(cli, probe_local_board=False)["leader"] != "local" or not _board_git._may_write_mirror(m):
        return []
    try:
        got = _board_git.leader_claim(m, session_id=session, platform=cli)
    except Exception as e:  # noqa: BLE001 - said, never hidden (R3)
        return ["Leader: lease NOT claimed (%s): a web orchestrator would not see that you lead." % e]
    return ["Leader: local, this orchestrator (`%s`, lease renewed %s, %dm; %s). The web orchestrator only takes steps "
            "you have not and writes git; the Artifact waits until no local part runs or you sign out "
            "(`end_session.py`)." % (got.get("device") or "computer", got.get("heartbeat"),
                                     got.get("ttl_minutes") or _board_git.LEADER_TTL_MIN,
                                     "pushed to origin/%s" % K("BRANCH") if got.get("pushed") else
                                     ("NOT pushed: %s" % got.get("push_error") if got.get("push_error") else
                                      "no git copy to push"))]


def start_setup(m, role, post=None, db_path=None, cli=None, session=None):
    """P3.2b: `kit.py start`: the writes a session's start makes (resume makes none): a part's step branch, an
    orchestrator's lease. Lines to print; PartStop when a part cannot see git or its post."""
    if role == "orchestrator":
        return lease_lines(m, cli=cli, session=session)
    if role != "part":
        return []
    g = _common.git("rev-parse", "--verify", "HEAD", cwd=K("ROOT"))
    if g.returncode != 0:
        raise _config_sync.PartStop("git does not work in this checkout (%s): %s %s" % (K("ROOT"), (g.stderr or g.stdout).strip()[:300], _config_sync._sandbox_hint()))
    posts = _compact._load_board_docs(m, db_path=db_path)[0] or _steps._all_posts(db_path)
    pid = _memory._my_post(posts, post)
    if not pid:
        raise _config_sync.PartStop("cannot read your post `%s`, so its branch was not taken: %s" % (
            post or "?", "; ".join(_config_sync.BOARD_ERRORS[-2:]) or "name it with --post (your prompt names it)"))
    from kitcore import probe as _probe                   # P3.4e tier 3: a private step waits on the owner's answer
    why = _probe.private_wait(posts[pid], _board_git._platform(cli))
    if why:
        raise _config_sync.PartStop(why)
    took = take_step_branch(dict(posts[pid], id=pid), session=session)
    if db_path is None:                                   # a test's board never marks this clone
        mark_part_branch(pid, posts[pid])
    return took


def _take_branch(p, session=None):
    """A part starts on the newest work of its step (CL44 item 13), whatever started it (agy, claude --bg -w, the web):
    when the post names a branch whose commits this checkout lacks, bring them in now (fast-forward, else a merge);
    when that cannot be done safely (uncommitted changes, a conflict), the first lines say so and what to run."""
    br = str(p.get("branch") or "")
    if not br:
        return []
    have = lambda x: _common.git("rev-parse", "--verify", "--quiet", x, cwd=K("ROOT")).returncode == 0  # noqa: E731
    if have("origin/" + br):
        _common.git("fetch", "-q", "origin", br, timeout=60, cwd=K("ROOT"))
    refs = [x for x in ("origin/" + br, br) if have(x)]
    if not refs and _fresh_branch(p, session):
        # CL77: a new step's branch, not yet made: no alarm, just the line that makes it
        return ["Your branch `%s` is new: `git checkout -b %s` before your first commit." % (br, br), ""]
    if not refs:
        return ["## FIRST: your post names branch `%s`, and this checkout has no such branch (nor origin/%s)" % (br, br),
                "- if the step was started before, its work is there: find it (`git fetch origin %s`, another clone, the "
                "orchestrator) before you write anything; a new step: create it with `git checkout -b %s`" % (br, br), ""]
    missing = []
    for x in refs:
        r = _common.git("merge-base", "--is-ancestor", x, "HEAD", cwd=K("ROOT"))
        if r.returncode not in (0, 1):
            raise _config_sync.PartStop("git could not compare `%s` with this checkout: %s %s" % (x, (r.stderr or "").strip()[:300], _config_sync._sandbox_hint()))
        if r.returncode == 1:
            missing.append(x)
    if not missing:
        return []
    ref = missing[0] if len(missing) == 1 or _common.git("merge-base", "--is-ancestor", missing[1], missing[0], cwd=K("ROOT")).returncode == 0 else missing[1]
    head = _common.git("rev-parse", "--short", "HEAD", cwd=K("ROOT")).stdout.strip()
    stop = lambda why: ["## FIRST: this checkout lacks your step's work on `%s` (%s)" % (ref, why),  # noqa: E731
                        "- run `git merge --no-edit %s` (commit or stash your changes first) before anything else; "
                        "never redo what it holds" % ref, ""]
    cur = _common.git("branch", "--show-current", cwd=K("ROOT")).stdout.strip()
    mine = cur == br or (_posts._slug(str(p.get("part") or ""), 24) or "\0") in cur.lower()
    if not mine:
        return stop("this checkout is on `%s`, not the part's own branch, so nothing was changed here" % (cur or "a detached HEAD"))
    if _common.git("status", "--porcelain", "--untracked-files=no", cwd=K("ROOT")).stdout.strip():
        return stop("uncommitted changes here, so it was not merged for you")
    r = _common.git("merge", "--ff-only", "-q", ref, timeout=60, cwd=K("ROOT"))
    how = "fast-forward"
    if r.returncode != 0:
        r = _common.git("merge", "--no-edit", "-q", ref, timeout=60, cwd=K("ROOT"))
        how = "merge"
        if r.returncode != 0:
            _common.git("merge", "--abort", cwd=K("ROOT"))
            return stop("a merge conflict, so nothing was changed")
    return ["## Your step's work is here: `%s` brought into this checkout (%s, %s -> %s)" % (
        ref, how, head, _common.git("rev-parse", "--short", "HEAD", cwd=K("ROOT")).stdout.strip()), ""]


def mark_part_branch(pid, p):
    """CL55: this clone's branch is a part's: the save hook commits its work there (CL44's checkpoint) and pushes it,
    instead of a snapshot on wip/<branch>."""
    cur = _common.git("branch", "--show-current", cwd=K("ROOT")).stdout.strip()
    trunk = _common.trunk()
    if not cur or cur in (trunk, "main", "master", "board-mirror", "kit-usage") or cur.startswith("wip/"):
        return
    try:
        path = os.path.join(K("ROOT"), ".kit", "run", "part-branch.json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"branch": cur, "post": pid, "step_branch": str(p.get("branch") or "")}, fh)
    except OSError:
        pass
    _guide._write_step(K("ROOT"), pid)                       # CL50: the part named its own step: the hooks read it before KIT_POST


def take_last_save(br):
    """CL55: a takeover starts from the newest of the step's branch and its last save (wip/<branch>, at origin or in this
    clone), and says which. A save that continues this checkout's commit and is newer is put in the working tree."""
    have = lambda x: _common.git("rev-parse", "--verify", "--quiet", x, cwd=K("ROOT")).returncode == 0  # noqa: E731
    _common.git("fetch", "-q", "--no-tags", "origin", "+refs/heads/wip/%s:refs/remotes/origin/wip/%s" % (br, br), timeout=30, cwd=K("ROOT"))
    saves = [x for x in ("refs/remotes/origin/wip/" + br, "refs/wip/" + br) if have(x)]
    when = lambda x: int(_common.git("log", "-1", "--format=%ct", x, cwd=K("ROOT")).stdout.strip() or 0)  # noqa: E731
    stamp = lambda x: datetime.fromtimestamp(when(x), timezone.utc).strftime("%Y-%m-%d %H:%M UTC")  # noqa: E731
    head = _common.git("rev-parse", "--short", "HEAD", cwd=K("ROOT")).stdout.strip()
    tree = _common.git("rev-parse", "HEAD^{tree}", cwd=K("ROOT")).stdout.strip()
    if not saves:
        return []                                         # no save of this step anywhere: its branch is all there is
    fresh = [x for x in saves if _common.git("rev-parse", x + "^{tree}", cwd=K("ROOT")).stdout.strip() != tree and when(x) > when("HEAD")]
    if not fresh:
        last = max(saves, key=when)
        return ["## Started from your step's branch `%s` (%s, %s): the newest; its last save: %s" % (
            br, head, stamp("HEAD"), "`%s`, %s, older or the same" % (last.replace("refs/remotes/", "").replace("refs/", ""), stamp(last))), ""]
    s = max(fresh, key=when)
    name = s.replace("refs/remotes/", "").replace("refs/", "")
    cont = _common.git("merge-base", "--is-ancestor", "HEAD", s, cwd=K("ROOT")).returncode == 0
    clean = not _common.git("status", "--porcelain", "--untracked-files=no", cwd=K("ROOT")).stdout.strip()
    if cont and clean and _common.git("restore", "--source", s, "--worktree", "--", ".", cwd=K("ROOT")).returncode == 0:
        stat = _common.git("diff", "--shortstat", cwd=K("ROOT")).stdout.strip()
        return ["## Started from your step's last save `%s` (%s), newer than its branch `%s` (%s, %s): its changes are in this "
                "working tree, not committed (%s): read `git diff`, then commit what holds" % (name, stamp(s), br, head, stamp("HEAD"), stat or "?"), ""]
    why = "uncommitted changes here" if not clean else "the branch has commits the save lacks"
    return ["## Your step's last save `%s` (%s) is newer than its branch `%s` (%s, %s), and was not put in (%s): read "
            "`git diff HEAD %s`, then `git restore --source %s --worktree -- <files>` for what holds" % (
                name, stamp(s), br, head, stamp("HEAD"), why, s, s), ""]


def continues_lines(p, session=None, pid=None):
    """A part that continues a step another session started (a context limit, a crash): what is already there,
    including its branch, last checkpoint commit, and any worktree with uncommitted changes (CL44 item 11)."""
    prev = str(p.get("session_id") or "")
    if not prev or prev in my_session_ids(dict(p, id=pid or p.get("id")), session) or prev.startswith("pending"):
        return []
    br = str(p.get("branch") or "")
    have = lambda x: _common.git("rev-parse", "--verify", "--quiet", x, cwd=K("ROOT")).returncode == 0  # noqa: E731
    ref = next((x for x in ("origin/" + br, br) if br and have(x)), "")
    out = []
    if ref:
        log = _steps.step_commits(ref)[1]                        # CL87: one count with _step_location_lines
        out += (["- its branch `%s` holds:" % br] + ["  - " + _index._short(x, 110) for x in log]) if log else [
            "- its branch `%s` holds no commit of its own yet" % br]
    elif "progress" not in _state.parse_status(p).raw:
        return []
    for line in _board_facts._step_location_lines(pid or str(p.get("id") or ""), p, skip_wt=K("ROOT")):
        s = line.strip()
        if not (ref and (s.startswith("branch `%s`" % br) or s.startswith("branch `origin/%s`" % br))):
            out.append("- " + s)                          # CL87: its own branch is listed above, once
    if br:
        rc, w = _board_facts._landing("wip", br)
        out += [x for x in w.splitlines() if x.startswith("- ")] if rc == 0 else []
    return ["", "## This step names another session (%s): if that is not you, continue its work, never restart it" % prev] + out + [
        "- its post's body says where it stopped; put your own session id on the post first"]


def held_lines(pid, p, session=None):
    """A part about to work on a step that a session of ANOTHER platform still holds (a web session and one on the
    owner's computer): every platform reads this, agy too, which starts its parts without `kit.py launch`. On one
    platform a new session under a step is a hand-over, and its id may be a name here and an id there: never compared."""
    sess = str(p.get("session_id") or "")
    if not sess or sess.startswith("pending") or _state.post_state(p) != "running":
        return []
    web = _board_git._platform_mod.has("message", "session_api", _board_git._platform()) or str(session or "").startswith("session_")
    if sess.startswith("session_") == web:
        return []
    mins = [m for m in (_launch._mins_since(p.get("updated_at")), _launch._saved_mins(str(p.get("branch") or "") or _posts._slug(p.get("part") or pid, 24)))
            if m is not None]
    if not mins or min(mins) >= _launch.CLAIM_MIN:
        return []
    return ["", "## First: session %s (%s) gave a sign of life %d min ago" % (
        sess, "on the web" if sess.startswith("session_") else "on a computer", min(mins)),
            "- It ended (a usage limit, closed, replaced on purpose): go on. It still runs: stop here and tell the "
            "orchestrator; two sessions never work on one step."]


# CL87: the two false alarms CL77 removed from a part's first resume, as resume prints them
FIRST_RESUME_ALARMS = (
    ("own session named as another's", re.compile(r"(?m)^## This step names another session \(")),
    ("no such branch for its new branch", re.compile(r"this checkout has no such branch")),
)


def first_resume_record(text, now=None):
    """CL87: what a part's first `resume --role part` cost and which false alarm it raised: {bytes, alarms, at}.
    CL77's live trial is the first part launched after CL87: the review asked for its bytes and that neither fired."""
    return {"bytes": len(text.encode("utf-8")), "alarms": [n for n, rx in FIRST_RESUME_ALARMS if rx.search(text)],
            "at": now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")}


def record_first_resume(pid, text, posts=None, write=None):
    """CL87: the measure goes on the part's own post once, as `first_resume` (a later resume never overwrites it), so
    the orchestrator reads CL77's trial off the board. Returns the record written, or None."""
    if posts is None:
        try:
            posts = _steps._all_posts()
        except Exception:  # noqa: BLE001 - a measure never stops a resume
            return None
    p = posts.get(pid)
    if not isinstance(p, dict) or p.get("first_resume"):
        return None
    rec = first_resume_record(text)
    (write or (lambda d: _steps._board_write("update", "posts", pid, d)))({"first_resume": rec})
    return rec


def first_resume_lines(posts, n=3):
    """CL87: the newest parts' first resume, for the orchestrator (CL77's live trial: record it in CL77's post)."""
    rows = sorted(((str(p["first_resume"].get("at") or ""), pid, p) for pid, p in posts.items()
                   if isinstance(p, dict) and isinstance(p.get("first_resume"), dict)), reverse=True)[:n]
    if not rows:
        return []
    return ["", "## Parts' first resume (CL77: a part reads its task once, with no false alarm)"] + [
        "- %s `%s`: %s bytes, %s (%s)" % (p.get("part") or pid, pid, r.get("bytes"), (
            "false alarm: " + ", ".join(r["alarms"])) if r.get("alarms") else "no false alarm", at[:16].replace("T", " "))
        for at, pid, p in rows for r in [p["first_resume"]]]


def hook_limits_line():
    """OF1 (orchestrator 6 met these refusals by trial, 2026-12-04): what the hooks refuse, in one line, said before the
    orchestrator's first command."""
    try:
        # signal: the message guard's own cap (kit.limits.message_chars) is what a message meets; the line never says more than 200
        n = min(int((_posts._kit_config().get("kit") or {}).get("limits", {}).get("message_chars") or 200), 200)
    except Exception:  # noqa: BLE001
        n = 200
    return ("Hook limits (each refused, never retried by trial): a send_message is at most %d characters (a pointer to a post, no table or code block); an "
            "%s get, list or query names an `out_dir`, and a list or query a `where` or a `limit`; "
            "`kit.py loop <post>` alone only reads." % (n, _board_store.WRITE_TOOL))


def resume_brief(m, role, post=None, db_path=None):
    """P3.2: the baton, under kitcore.resume.BRIEF_BYTES: a part's task, train goal, modules, principles and audit; the
    orchestrator's questions, the owner's unanswered comments, steps ready to land, held or blocked steps. Reads only."""
    posts, comments = _compact._load_board_docs(m, db_path=db_path)
    posts = posts or {}
    if role == "part":
        pid = _memory._my_post(posts, post)
        if not pid or not isinstance(posts.get(pid), dict):
            return "No post found for this session: `kit.py resume --brief --role part --post <your post id>`.\n"
        p = posts[pid]
        rec = _steps.train_record(posts, str(p.get("train") or "")) or {}
        files = _board_git._step_file_set(p)
        keys = {_board_git._kit_copy_key(f) for f in files}
        try:
            from kitcore import blueprint
            mods = [r["path"] for r in blueprint.module_index(K("ROOT")) if _board_git._kit_copy_key(r["path"]) in keys]
        except Exception:  # noqa: BLE001 - no carte here: the brief says none
            mods = []
        rules = _owner_rules("part", train=p.get("train"), files=sorted(files))
        try:                                          # the ledger's start set is `rules`; the rest comes just in time
            pr = _memory.principles_for("part", p.get("train"))
        except Exception as e:  # noqa: BLE001 - said, never hidden
            pr = ["the principles could not be read: %s" % e]
        return _resume_core.part(pid, p, train_goal=rec.get("goal") or "", modules=mods, principles=pr, rules=rules)
    try:
        ready = [x["post"] for x in _launch.landing_steps(posts, git=False) if x.get("ready")]
    except Exception:  # noqa: BLE001 - no landing read: none ready is said, never a crash
        ready = []
    try:                                              # H1: the count; the list is in the whole resume
        gap = _trunk_gap.count_line(K("ROOT"), _common.trunk())
    except Exception as e:  # noqa: BLE001 - said, never hidden
        gap = "not on the trunk: not read: %s" % e
    talks = _common.owner_talks()                    # W2/A1f: a clerk only where the owner talks on the board
    clerk = _resume_core.clerk_line(talks, _board_store.clerk_watching() if talks == "board" else None)
    return _resume_core.orchestrator(posts, open_comments=_config_sync._open_of(comments or {}, empty=False), ready=ready,
                                     rules=_owner_rules(role), gap=gap, clerk=clerk)


def _owner_rules(role, train=None, files=None):
    """P4.1 step 5: the brief's start set (principles, R*/D*, the rest counted); a ledger that cannot be read is said, never hidden (M15)."""
    try:
        return _memory.owner_rule_rows(role, train=train, files=files)
    except Exception as e:  # noqa: BLE001
        return {"rules": [("ledger", "the owner's rules and decisions could not be read: %s" % e)]}


def timer_lines(posts, owner, me, now=None, alive=None):
    """N3 (R1j): the timers under `owner` (a step, or `_orchestrator`) that are due, and those another session set:
    gone (by `alive`, the live session ids where this runtime lists them), whoever holds `owner` now re-arms them;
    with no list, each is named with its session, to re-arm only once that session is seen gone."""
    mine = {k: v for k, v in (posts or {}).items() if isinstance(v, dict) and v.get("parent") == owner}
    due = _runtime_posts.due_timer_lines(mine, now=now)
    other = _runtime_posts.orphan_timer_lines(mine, me, alive=alive)
    out = (["", "## Timers due (N3)"] + due) if due else []
    head = ("## Timers set by a session that is gone: re-arm them (N3)" if alive is not None else
            "## Timers another session set (N3): re-arm one only once its session is gone")
    return out + ((["", head] + other) if other else [])


def _live_ids(alive, cli=None):
    """The live session ids for timer_lines: the `alive` given, else this machine's list where the runtime has one."""
    if alive is not None:
        return {str(x) for x in alive}
    try:
        got = _board_facts._alive_for(cli)
    except Exception:  # noqa: BLE001
        got = None
    return None if got is None else {str(x) for x in got}


def resume_role(m, role, post=None, db_path=None, alive=None, cli=None, session=None, now=None):
    """`kit.py resume --role R`: what that role needs and nothing else (CL32), so a session starts from this alone."""
    if role not in _resume_delta.ROLES:
        return "Unknown role %r: one of %s.\n" % (role, ", ".join(_resume_delta.ROLES))
    posts, comments = _compact._load_board_docs(m, db_path=db_path)
    posts = posts or _steps._all_posts(db_path)
    comments = comments or _steps._all_comments(db_path)
    try:
        for b in _index._attached_boards()[0]:
            for pid, p in (b.get("posts") or {}).items():
                posts.setdefault(pid, dict(p, _board=b["id"]))
    except Exception:
        pass
    out = []
    if role == "orchestrator":
        out += [hook_limits_line(), _blueprint.saved_line(), ""]   # OF1: the hooks' limits; P3.3b: the carte's health
        lrole = _platform_mod.caps(cli, probe_local_board=False)["leader"]
        ldr = _board_git.read_leader(m)
        if lrole == "local":                          # P3.2b: read only; `start`, `land` and `done` claim the lease
            out += ["Leader: local (%s); `kit.py start` claims the lease, `land` and `done` renew it." % (
                "heartbeat %sm ago" % ldr.get("age_min") if ldr.get("age_min") is not None else "no lease yet"), ""]
        if lrole == "subordinate" and ldr.get("active"):
            out += [
                "## Subordinate mode: local orchestrator leads (%s on `%s`, %s)" % (
                    ldr.get("platform") or "local", ldr.get("device") or "computer",
                    "heartbeat %sm ago" % ldr.get("age_min") if ldr.get("age_min") is not None else "no heartbeat yet"),
                "- The local orchestrator takes precedence: it owns `_orchestrator`, `_dashboard`, `_trains`, and owner Q&A.",
                "- Do NOT overwrite `_orchestrator.session_id`, do NOT rebuild/push `_dashboard`/`_trains`, and do NOT write to the Artifact while a local part runs.",
                "- Launch ONLY unclaimed non-local steps that share no files with running local parts, and push updates to git (`origin/%s`) via `web_takeover.py save`." % K("BRANCH"),
                "",
            ]
        if lrole == "subordinate" and ldr.get("stale"):
            rn = _board_git.local_parts_running(posts)
            out += ["Leader: the local lease lapsed (%sm ago)%s." % (ldr.get("age_min"), (
                "; its running parts stay protected: %s" % ", ".join(p for p, _ in rn[:6])) if rn else ""), ""]
        working = None
        if not (lrole == "subordinate" and ldr.get("active")):     # LS1 (P3.2d): the hand-over and the claim, first
            me_ = session or _sessions.whoami()
            try:                                      # the outgoing one still acting after its hand-over: said first
                working = _sessions.still_working(posts, comments, me_, m=m)
            except Exception:  # noqa: BLE001 - never fails a resume
                working = None
            out += _sessions.takeover_lines(posts, comments, me_, working=working)
        out += timer_lines(posts, "_orchestrator", session or _sessions.whoami(), now=now, alive=_live_ids(alive, cli))  # N3
        out += chat_push_lines()                                                                         # O5f
        out += owed_platform_lines()                                                                     # O5b
        stale = _queue_order.stale_handover_lines(posts, comments)
        if stale:                                     # CL62: before anything else, a hand-over never overrides the queue
            out += stale + [""]
        try:                                          # FL1: the breach log, one line: the rule broken most this week
            from kitcore import distil as _distil
            from kitcore import carte_entries as _ce
            bl = _distil.breach_lines(K("ROOT"), _memory._load_ledger_mod(), _ce.memory_dir(K("ROOT")))
            if bl:
                out += ["Breaches (FL1, the usage rows): %s%s" % (bl[0], " (+%d more lines at the next land)" % (len(bl) - 1)
                                                                  if len(bl) > 1 else ""), ""]
        except Exception:                             # never fails a resume
            pass
        try:                                          # OW1: a failed outcome watch, one line each; a settled one is written once
            from kitcore import watch as _watch
            from kitcore import redo as _redo
            rows = _watch.usage_rows(K("ROOT"))
            wl = _watch.failed_lines(posts, rows)
            _watch.settle(posts, rows, write=lambda pid, f: _steps._board_write("update", "posts", pid, f),
                          reopen=lambda pid, item, why: _guide.subtask(pid, item, "open", why=why),
                          redo=lambda row: _redo._redo_write(row))
            if wl:
                out += wl + [""]
        except Exception as e:                        # never fails a resume, never hidden (R8)
            out += ["- Watches (OW1) not read: %s: %s" % (type(e).__name__, e), ""]
        # P4.1 step 5: his rules and decisions right after the first section, never past the 30,000 characters a tool
        # result shows inline (TOOL_OUTPUT_FITS_CHARS, R18), where a session never reads
        pl = _memory._principle_lines("orchestrator")
        if pl:
            out += pl[1:] if not str(pl[0]).strip() else pl
            out.append("")
        # LS2: no redo block here any more (the owner, 2026-12-04: history a taking-over session cannot act on); a
        # repeat of a counted cause is said just in time (redo_jit_line), the week by `resume --redo` or `redo show`
        try:
            ur = _queue_order.unacted_reviews(posts, comments, _queue_order.trunk_messages(), now=now)
        except Exception:  # noqa: BLE001 - a git or board hiccup never loses the resume
            ur = []
        if ur:                                        # M16: a review's finding nothing acted on comes first
            out += ["## First: review findings nothing acted on (your Stop is refused until each is)"] + \
                _queue_order.unacted_refusal(ur).splitlines()[1:] + [""]
        try:                                          # LR2 (the owner, 12-12: "Why are all these being missed?")
            from kitcore import learner as _learner
            orph = _learner.orphan_lines(_resume_delta._artifact._resolve_memory_dir(), posts, now=now)
        except Exception as e:  # noqa: BLE001 - said, never hidden
            orph = ["- the orphans were not read: %s" % e]
        if orph:                                      # a promised job with no step: named first, until a step or a close
            out += ["## First: promised work with no step (plan it, or `kit.py learn close`)"] + orph + [""]
        first, then = _resume_delta.alarm_lines()
        if first:                                     # M10: his rule said twice, a kind fixed three times: first
            out += ["## First: what keeps coming back (a check to plan, never another patch or memory line)"] + first + [""]
        rdl = _resume_delta.distil_lines()
        if rdl:                                       # P4.1: the memory's flow, steps 2-4, while parts are off
            out += ["## Memory: what the flow asks (P4.1)"] + rdl + [""]
        try:                                          # BT1, P3.2c: the facts read, never written here
            facts = _board_facts.follow_facts(posts, _board_facts._alive_for(cli) if alive is None else alive, now=now, write=False, deepen=False)
        except Exception as e:  # noqa: BLE001 - said, never hidden
            facts = [{"post": "-", "part": "BT1", "from": "", "to": "the facts were not read: %s" % e, "state": "",
                      "why": "", "ok": False}]
        out.append(_index.resume(m, db_path=db_path, alive=alive, cli=cli, session=session, now=now).rstrip("\n"))
        out += _board_facts.facts_lines(facts, written=False)
        st, txt = _artifact.web_env_state(posts, comments)
        if txt:                                       # CL39: several repos on the web
            out += ["", "## Web environment (several repos)", txt]
        nl = _board_facts.land_lines(posts)
        try:                                          # H1: from git alone, the branches and plan rows not landed
            nl += _trunk_gap.lines(K("ROOT"), _common.trunk())
        except Exception as e:  # noqa: BLE001 - said, never hidden
            nl.append("- the branches and plan rows not on the trunk were not read: %s" % e)
        if nl:
            out += ["", "## " + _board_facts.LAND_HEADING] + nl
        gl = _guide.git_copy_lines(m, db_path)
        if gl:
            out += ["", "## The record is git, and it is behind"] + ["- " + x for x in gl]
        out += _guide.split_lines(posts) + _steps.train_lines(posts) + _steps.jit_lines()
        out += _guide.start_lines(posts, comments, session or _sessions.whoami())
        inherit = (_sessions.inherit_lines(posts) if not working else   # CL93: its parts move once it has stopped
                   ["", "## Hand-over", "- `%s` is still working: its parts stay its own until it stops (the next resume "
                    "moves them)" % working["holder"]])
        out += inherit + _sessions.loop_lines(posts) + _sessions.unreached_lines(posts) + _sessions.promised_lines(posts, comments, now=now)
        out += _guide.owner_lines() + _guide.autonomy_lines()
        out += [""] + _memory._launch_workflow()
        out += ["", "## Parts: their context and the save points",
                "- A part reads only `kit.py resume --role part` (its post, prompt, lessons, tests, how to report); never "
                "paste a reading list into a prompt.",
                "- At each check (your timer, a hand-over, a wake): a running part whose post has not changed for 30 min: "
                "message it \"Save point: commit and push your work now, write in your post where you stopped.\" A part "
                "not running and not complete: post status stalled, continue it from its branch.",
                "- Before you answer the owner: this resume, under 15 minutes old; `kit.py resume --brief` is the short read, and "
                "`kit.py start` adds what changed since the last start."]
        al = audit_lines()
        if al:
            out += ["", "## Kit commands skipped (last 24 h; all of it: `kit.py usage audit --since <time>`)"] + al
        out += ["", "## Lessons for the orchestrator"] + _resume_delta._lesson_lines(_resume_delta.lessons_for("orchestrator"), "orchestrator")
        ml = _resume_delta.memory_line()
        if ml:
            out += ["", ml]
        try:                                          # EM1: the entries no check closes, counted by theme
            ol = _resume_delta._led_call("open_lines", _artifact._resolve_memory_dir(), kit_root=K("ROOT"), steps=_memory.design_steps(db_path), root=K("ROOT")) or []
        except Exception as e:  # noqa: BLE001 - a broken ledger is said, never hidden
            ol = ["- the ledger's open entries could not be counted: %s" % e]
        if ol:
            out += [""] + ol
        if then:
            out += ["", "## His rules and decisions with no check yet (plan each check now)"] + then[:8]
        pref = os.path.join(_artifact._resolve_memory_dir(), "preferences.md")
        if os.path.isfile(pref):
            with open(pref, encoding="utf-8") as fh:
                out += ["", "## The owner's preferences (%s)" % os.path.relpath(pref, K("ROOT")), fh.read().strip()]
        bad = _resume_delta._refused_lines()
        if bad:
            out += ["", "## Lessons refused (fix: they reach no role)"] + bad
        try:
            odd = [l for l in _memory.memory_check_text() if not l.startswith("REFUSED: ")]
        except Exception as e:                       # a broken check never stops the orchestrator's resume
            odd = ["- memory check failed: %s" % e]
        if odd:
            out += ["", "## Memory that disagrees or waits for a review (M8)"] + ["- " + l for l in odd[:8]]
        out += first_resume_lines(posts)
    elif role == "part":
        g = _common.git("rev-parse", "--verify", "HEAD", cwd=K("ROOT"))
        if g.returncode != 0:
            raise _config_sync.PartStop("git does not work in this checkout (%s): %s %s" % (K("ROOT"), (g.stderr or g.stdout).strip()[:300], _config_sync._sandbox_hint()))
        pid = _memory._my_post(posts, post)
        if not pid:
            if post:
                why = ("; ".join(_config_sync.BOARD_ERRORS[-2:]) + ". " + _config_sync._sandbox_hint()) if _config_sync.BOARD_ERRORS else (
                    "the board answered but holds no post `%s`: load it (`python3 -I .kit/web_takeover.py` where no board "
                    "runs), or ask the orchestrator which post is yours" % post)
                raise _config_sync.PartStop("cannot read your post `%s`, so you would start without its branch, its saved work and its "
                               "comments: %s" % (post, why))
            return ("No post found for this session: `kit.py resume --role part --post <your post id>` (your prompt names "
                    "it), or KIT_POST=<id>.\n")
        p = posts[pid]
        rel = "docs/prompts/%s.md" % pid
        took = _checkout.branch_hint(dict(p, id=pid), pid, session=session)   # P3.2b: read only; `kit.py start` takes the branch
        files = sorted(set(_memory._changed_files()) | {str(a).split(" §")[0].strip("` ") for a in _posts._as_list(p.get("artifacts"))})
        prompt = _steps.part_prompt(pid, p)
        # CL77: the prompt's own first line names the title and train already: the header says only what it lacks
        named = bool(prompt) and str(p.get("title") or pid) in prompt[0].split("\n", 1)[0]
        out += took + ["# Resume: part %s (post `%s`)" % (p.get("part") or pid, pid),
                ("status %s" % (_state.parse_status(p).raw or "?") if named else "%s · train `%s` · status %s" % (
                    p.get("title") or pid, p.get("train") or "?", _state.parse_status(p).raw or "?")) + (
                    (" · board %s" % p["_board"]) if p.get("_board") else ""),
                ""] + prompt + ["", "## Your post now"]
        for k in ("verdict", "bars", "check", "handoff"):
            if p.get(k):
                out.append("- %s: %s" % (k, "; ".join(map(str, _posts._as_list(p[k])))[:400]))
        if len(out) and out[-1] == "## Your post now":
            out.append("- (nothing yet)")
        o = _sessions.step_owner(p, posts)
        out.append("- your Done goes to the orchestrator that owns your step, `%s`%s (see Where you report)" % (
            o["address"] or "named by no post yet", (" on `%s`" % o["device"]) if o["device"] else ""))
        if isinstance(p.get("orchestrator_unreached"), dict):
            out.append("- orchestrator_unreached: %s (%s): wait for a claim; a message from the new owner names it" % (
                p["orchestrator_unreached"].get("at"), p["orchestrator_unreached"].get("why")))
        out += _sessions.report_lines(pid, p, posts)
        out += held_lines(pid, p, session or _sessions.whoami())
        out += continues_lines(p, session or _sessions.whoami(), pid=pid)
        out += _guide.subtask_lines(dict(p, id=post))
        out += _guide.owner_lines() + _guide.autonomy_lines(role="part")
        out += ["", "## Lessons that touch your files (%d files changed)" % len(files)] + _resume_delta._lesson_lines(_resume_delta.lessons_for("part", files), "part")
        out += _memory._principle_lines("part", p.get("train"), files=files)
        out += _steps.part_train_lines(posts, pid, p)
        sq = _runtime_posts.step_question_lines(posts, comments, pid, now=now)            # N1 (R1j): the answers outlive the asker
        if sq:
            out += ["", "## Your questions (asked with the question tool, filed under your step)"] + sq
        out += timer_lines(posts, pid, session or _sessions.whoami(), now=now, alive=_live_ids(alive, cli))
        qs = _steps.train_questions(posts, pid, p) if p.get("train") else []
        if qs:
            out += ["", "## Waiting on the owner, on this train (never decide one, never work past it)"] + qs
        nl = _board_facts.land_lines(posts, train=p.get("train"), skip=pid) if p.get("train") else []
        if nl:
            out += ["", "## Not on the trunk yet (if you build on one: `git fetch origin <branch> && git merge --no-edit origin/<branch>`)"] + nl
        if p.get("differs") and _index.CIRCLE_HEAD not in "\n".join(prompt):     # CL77: once (the prompt may hold it)
            out += ["", _index.CIRCLE_HEAD, str(p["differs"])]
        out += ["", "## Your tests", "- none to run by hand (D18): `kit.py done` runs the suites your change reaches on your branch "
                "merged with the trunk (fix a red one it names), then lands by itself; land reruns only what changed since"]
        areas = _memory.real_project_areas()
        cons = _memory.consumers(p.get("consumers"))
        if areas or cons:
            touched = ("your change touches " + ", ".join(areas)) if areas else "nothing of compact/install/resume/hooks/artifact touched yet"
            cnames = ", ".join(c["github"] or c["name"] for c in cons) or "a project that uses the kit"
            if _platform_mod.real_project_mode() == "orchestrator":
                out.append("- Real project: %s. A change to %s gets a dry run on %s, run by the orchestrator from its session "
                           "(it holds both repos) and written in your post's `real_project`; you never attach a repo (CL38). "
                           "A file of that project you need: the Artifact's `kit_docs` (`%s get`, doc_id = its "
                           "path with `/` written `+2F~`), else ask under your post." % (touched, "/".join(_resume_delta.REAL_PROJECT_AREAS), cnames, _board_store.WRITE_TOOL))
            elif _platform_mod.real_project_mode() == "part":
                out.append("- Real project: %s. A change to %s gets a dry run on %s: run the changed command yourself in a "
                           "scratch local clone or read-only (never push) and write `{\"project\", \"command\", \"output\"}` "
                           "in your post's `real_project` before `kit.py done` (done refuses without it)."
                           % (touched, "/".join(_resume_delta.REAL_PROJECT_AREAS), cnames))
            else:
                out.append("- Real project: %s. A change to %s gets a dry run on %s in a local clone (never push), "
                           "written in your post's `real_project`." % (touched, "/".join(_resume_delta.REAL_PROJECT_AREAS), cnames))
        if _launch.lands_after_review():
            out += ["", "## When you are done", "- your branch reaches the trunk once your step is complete (a milestone step: "
                    "after its review says `continue`): `end_session.py` pushes it, never onto the trunk"]
    elif role == "clerk":
        od = posts.get("_orchestrator") or {}
        orch = od.get("session_id") or "(none on _orchestrator)"
        here = _sessions.orchestrator_here()   # CL49: the clerk reports to the orchestrator that started it, on its own device
        out += ["# Resume: the clerk (comment routing only)", "",
                "A comment on a post goes to the session that post names; none or not reachable: to the orchestrator.",
                "", "## Session ids", "- orchestrator: %s%s" % (orch, (" (device `%s`)" % od["device"]) if od.get("device") else ""),
                "- reach it on this device (`%s`) only: a row with the same name on another machine, or a stale one, is not it; "
                "the send fails: reply in the comment's thread \"Not passed: no orchestrator reached\" (`board_cli.py comments reply`) and go on" % (
                    here.get("orchestrator_device") or _sessions.my_device())]
        for pid, p in sorted(posts.items()):
            if pid.startswith("_") or not isinstance(p, dict) or not p.get("session_id"):
                continue
            if _state.is_closed(p):
                continue
            out.append("- %s%s -> %s" % (pid, (" [repo %s]" % p["_board"]) if p.get("_board") else "", p["session_id"]))
        out += ["", "Watch: `python3 -I .kit/board_cli.py comments next --timeout 300` (run_in_background); forward the "
                "message unchanged; re-arm. Nothing else enters your context."]
    else:   # review
        pid = post or _memory._my_post(posts, None)
        if not pid or pid not in posts:
            return "Review: name the step: `kit.py resume --role review --post <post id>`.\n"
        p = posts[pid]
        rel = "docs/prompts/%s.md" % pid
        out += ["# Resume: review of %s (post `%s`)" % (p.get("part") or pid, pid),
                "%s · train `%s`" % (p.get("title") or pid, p.get("train") or "?"), "", "## The step"]
        for k in ("verdict", "bars", "check", "breaks", "not_checked"):
            if p.get(k):
                out.append("- %s: %s" % (k, "; ".join(map(str, _posts._as_list(p[k])))[:600]))
        acc = _memory._acceptance(rel, p)
        out += ["", "## Its acceptance conditions (from its post's task)" if str(p.get("task") or "").strip() else
                "## Its acceptance conditions (from `%s`)" % rel] + (["- " + a for a in acc] or ["- (none written: judge against the task)"])
        rp = p.get("real_project")
        cons = _memory.consumers(p.get("consumers"))
        cnames = ", ".join(c["github"] or c["name"] for c in cons) or "a project that uses the kit"
        if _platform_mod.real_project_mode() == "orchestrator":
            how_real = ("from the orchestrator's session (it holds both repos; a launched session cannot attach one), "
                        "by subagent; write the run in the post's real_project.")
        else:
            how_real = "in a scratch local clone or read-only (never push); write the run in the post's real_project."
        out += ["", "## The real-project check",
                "- Rerun its `check`, then its claim on a real project: %s, %s" % (cnames, how_real),
                "- Its post says: %s" % (json.dumps(rp, ensure_ascii=False)[:500] if rp else "NO real-project result")]
        out += _sessions.report_lines(pid, p, posts, review=True)
        out += _guide.owner_lines()
        out += ["", "## Lessons for a review"] + _resume_delta._lesson_lines(_resume_delta.lessons_for("review"), "review")
        out += _memory._principle_lines("review", p.get("train"))
    if role in ("review", "clerk", "part", "orchestrator"):  # V1a: every role's stages; a web session never runs `start`
        from kitcore import resume as _brief
        clerk_on = _common.owner_talks() == "board"     # RS1: the orchestrator's clerk substep only when a clerk runs
        out += ["", "## Your stages", "- " + _brief.stage_line(role, clerk=clerk_on)]
        out += ["  - %s: %s" % (s, ", ".join(x)) for s, x in _brief.substeps(role, clerk=clerk_on).items()]
    return "\n".join(out) + "\n"


def train_context(m, target, zoom=None, db_path=None, as_json=False, level="brief", only=(), me=None):
    """A train as a task list, at the depth asked for. `brief` (two lines a step) and the current step; `sections` (the
    seven fields of each step, or of the steps in `only`); `full` (the steps in `only`, whole, with their comments).
    `me`: the reader's own step (a part): its task and body are in its resume, so here it is one pointer line (CL77)."""
    posts, comments = _compact._load_board_docs(m, db_path=db_path)
    me = str(me or "").strip()
    own_line = ("- `%s` is your own step: its task is in `python3 -I .kit/kit.py resume --role part --post %s`, not repeated "
                "here" % (me, me)) if me else ""
    tq = (target or "").strip()
    tql = tq.lower()
    tql = tql[2:] if tql.startswith("p-") else tql  # a prefix, not a character set: "planner" stays "planner"
    matched = []
    for pid, p in posts.items():
        if pid.startswith("_") or p.get("removed"):
            continue
        tr = str(p.get("train") or "").strip().lower()
        tr_clean = tr[2:] if tr.startswith("p-") else tr
        part = str(p.get("part") or "").strip()
        part_l = part.lower()
        pid_l = pid.lower()
        fam = re.match(r"^([a-z]+)", part_l)
        fam_s = fam.group(1) if fam else ""
        if (
            tr_clean == tql or tr == tq.lower()
            or pid_l == tq.lower() or part_l == tq.lower()
            or (len(tql) >= 2 and fam_s == tql)
            or pid_l.startswith(tql + "-")
        ):
            matched.append((pid, p))
    if not matched:
        if as_json:
            return json.dumps({"train": tq, "steps": [], "zoom": None}, ensure_ascii=False, indent=2)
        return "train %r: no matching posts found" % tq
    matched.sort(key=lambda x: (str(x[1].get("created_at") or ""), x[0]))

    # Index comments by post_id
    by_post = {}
    for cid, c in comments.items():
        if c.get("removed") or c.get("like"):
            continue
        pid = str(c.get("post_id") or "")
        if pid:
            by_post.setdefault(pid, []).append((cid, c))
    for lst in by_post.values():
        lst.sort(key=lambda x: str(x[1].get("created_at") or ""))

    # Pick zoom target: explicit --zoom, else latest non-done post, else latest post
    zoom_pid = None
    zoom_missing = None
    if zoom:
        zl = zoom.strip().lower()
        for pid, p in matched:
            if pid.lower() == zl or str(p.get("part") or "").strip().lower() == zl:
                zoom_pid = pid
                break
        # A part asking before its own first post: do not zoom onto a sibling's post.
        if not zoom_pid:
            zoom_missing = zoom.strip()
    if not zoom_pid and not zoom_missing:
        for pid, p in reversed(matched):
            if _state.post_state(p) not in ("done", "closed"):
                zoom_pid = pid
                break
    if not zoom_pid and not zoom_missing:
        zoom_pid = matched[-1][0]

    steps_out = []
    for pid, p in matched:
        col = str(p.get("column") or "info").lower()
        st = _state.parse_status(p).raw.lower()
        box = _steps.step_box(p)
        verdict = str(p.get("verdict") or "").strip() or _compact._first_summary_line(p.get("body"))
        bars = p.get("bars") or []
        artifacts = p.get("artifacts") or []
        issues = p.get("issues") or []
        steps_out.append({
            "id": pid,
            "part": str(p.get("part") or pid),
            "title": str(p.get("title") or pid),
            "column": col,
            "status": st,
            "box": box,
            "verdict": verdict,
            "bars": bars if isinstance(bars, list) else [str(bars)],
            "artifacts": artifacts if isinstance(artifacts, list) else [str(artifacts)],
            "issues": issues if isinstance(issues, list) else [str(issues)],
            "check": str(p.get("check") or "").strip(),
            "breaks": str(p.get("breaks") or "").strip(),
            "handoff": str(p.get("handoff") or "").strip(),
            "comments_count": len(by_post.get(pid, [])),
            "is_zoom": pid == zoom_pid,
        })

    if zoom_missing:
        zoom_pid = zoom_missing
        zpost = {"part": zoom_missing, "title": "%s (no post yet: this is its first turn)" % zoom_missing, "column": "info"}
    else:
        zpost = posts[zoom_pid]
    zpart = str(zpost.get("part") or zoom_pid)
    # Find matching prompt file if present
    prompt_file = ""
    pdir = os.path.join(K("ROOT"), "docs", "prompts")
    if os.path.isdir(pdir):
        for fn in sorted(os.listdir(pdir)):
            if fn.lower().startswith(zpart.lower() + "-") or fn.lower() == (zoom_pid.lower() + ".md"):
                prompt_file = "docs/prompts/" + fn
                break

    z_cmts = [
        {"id": cid, "from": str(c.get("from") or "?"), "kind": str(c.get("kind") or ""), "at": str(c.get("created_at") or "")[:16], "text": str(c.get("text") or "")[:600]}
        for cid, c in by_post.get(zoom_pid, [])[-12:]
    ]

    if as_json:
        return json.dumps({
            "train": tq,
            "steps": steps_out,
            "zoom": {
                "id": zoom_pid,
                "part": zpart,
                "title": str(zpost.get("title") or zoom_pid),
                "column": str(zpost.get("column") or "info"),
                "prompt_file": prompt_file,
                "body": str(zpost.get("body") or ""),
                "comments": z_cmts,
            },
        }, ensure_ascii=False, indent=2)

    want = {str(x).strip().lower() for x in only or () if str(x).strip()}
    picked = [s for s in steps_out if not want or s["id"].lower() in want or s["part"].lower() in want]
    if want and not picked:
        return "train %r: no step %s (its steps: %s)\n" % (tq, ", ".join(sorted(want)), ", ".join(s["part"] for s in steps_out))
    mine = [x for x in picked if me and x["id"] == me]
    if want and mine and len(mine) == len(picked) and level in ("full", "sections"):
        return own_line + "\n"
    picked = [x for x in picked if not (level in ("full", "sections") and x in mine)]
    if level == "full":
        if not want:
            return "train --full needs the step: kit.py train %s --full <PART>\n" % tq
        out = [own_line, ""] if mine else []
        for s in picked:
            q = posts[s["id"]]
            out += ["# %s `%s` %s %s" % (s["part"], s["id"], s["box"], s["title"])]
            for k in ("status", "verdict", "bars", "artifacts", "issues", "not_checked", "check", "breaks", "handoff", "differs",
                      "parent", "branch", "session_id"):
                v = [str(x) for x in _posts._as_list(q.get(k)) if str(x).strip()]
                if v:
                    out.append("- %s: %s" % (k, "; ".join(v)))
            out += ["", str(q.get("body") or "").strip(), ""]
            for cid, c in by_post.get(s["id"], []):
                out.append("- **%s%s** (%s, `%s`): %s" % (c.get("from") or "?", (" [%s]" % c["kind"]) if c.get("kind") else "",
                                                          str(c.get("created_at") or "")[:16], cid, str(c.get("text") or "").strip()))
            out.append("")
        return "\n".join(out).rstrip() + "\n"
    if level == "brief":
        lines = ["# Train: %s (%d steps · zoom: %s)" % (tq, len(steps_out), zoom_pid), "",
                 "## Tasklist (brief; `--sections <PART>` the seven fields, `--full <PART>` all of it)"]
        for s in steps_out:
            if me and s["id"] == me:                    # CL77: the own step's second line is its task's first: once
                lines.append(_steps.step_brief(s["id"], posts[s["id"]]).split("\n", 1)[0] + (" **← CURRENT**" if s["is_zoom"] else ""))
                continue
            lines.append(_steps.step_brief(s["id"], posts[s["id"]]) .replace("\n", " **← CURRENT**\n", 1) if s["is_zoom"]
                         and "\n" in _steps.step_brief(s["id"], posts[s["id"]]) else _steps.step_brief(s["id"], posts[s["id"]]) + (" **← CURRENT**" if s["is_zoom"] else ""))
        picked = []
    else:
        lines = ["# Train: %s (%d of %d steps · zoom: %s)" % (tq, len(picked), len(steps_out), zoom_pid), "", "## Tasklist (sections)"]
    for s in picked:
        mark = " **← CURRENT**" if s["is_zoom"] else ""
        line = "- %s **%s** (`%s`): %s%s" % (s["box"], s["part"], s["id"], s["title"], mark)
        if s["verdict"]:
            line += "\n  - *Verdict:* %s" % s["verdict"]
        meta_bits = []
        if s["bars"]:
            meta_bits.append("bars: " + ", ".join(str(x) for x in s["bars"][:5]))
        if s["artifacts"]:
            meta_bits.append("artifacts: " + ", ".join(str(x) for x in s["artifacts"][:6]))
        if s["issues"]:
            meta_bits.append("issues: " + ", ".join(str(x) for x in s["issues"][:4]))
        if s["check"]:
            meta_bits.append("check: `%s`" % s["check"])
        if meta_bits:
            line += "\n  - " + " | ".join(meta_bits)
        if s["breaks"]:
            line += "\n  - *Breaks:* %s" % s["breaks"]
        if s["handoff"]:
            line += "\n  - *Handoff:* %s" % s["handoff"]

        lines.append(line)

    if mine and level == "sections":
        lines.append(own_line)
    if level == "sections" and want:
        return "\n".join(lines) + "\n"
    if me and zoom_pid == me:
        return "\n".join(lines + ["", own_line]) + "\n"
    lines.extend(["", "## Current Focus (Zoom-in: `%s`)" % zoom_pid])
    if prompt_file:
        lines.append("- **Prompt:** `%s`" % prompt_file)
    lines.append("- **Column:** %s | **Title:** %s" % (zpost.get("column") or "info", zpost.get("title") or zoom_pid))
    body_txt = str(zpost.get("body") or "").strip()
    if body_txt:
        lines.extend(["", body_txt[:4000] + ("\n...(cut; all of it: `kit.py train %s --full %s`)" % (tq, zpart) if len(body_txt) > 4000 else "")])
    if z_cmts:
        lines.extend(["", "### Recent Comments & Reviews (%d)" % len(z_cmts)])
        for c in z_cmts:
            tag = (" [%s]" % c["kind"]) if c["kind"] else ""
            lines.append("- **%s%s** (%s): %s" % (c["from"], tag, c["at"], c["text"].replace("\n", " ")))
    return "\n".join(lines) + "\n"


# signal: the caller passes its own limit; this default only cuts what one screen shows, the rest stays readable in
# full (`kit.py search --limit`)
def search_all(query, db_path=None, limit=25):
    """Search posts, comments (SQLite) and committed memory markdown files."""
    q = (query or "").strip()
    if not q:
        return "search: empty query"
    ql = q.lower()
    hits = []
    db = db_path or os.path.join(K("ROOT"), ".kit", "board_data", "board.db")
    if os.path.isfile(db):
        conn = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=5)
        try:
            for coll, did, raw in conn.execute("SELECT collection, doc_id, data FROM docs WHERE collection IN ('posts','comments') ORDER BY updated_at DESC"):
                if ql not in (raw or "").lower():
                    continue
                try:
                    doc = json.loads(raw)
                except ValueError:
                    continue
                if coll == "posts":
                    txt = str(doc.get("title") or "") + " — " + str(doc.get("body") or "")
                    idx = txt.lower().find(ql)
                    snip = txt[max(0, idx - 30): idx + 90].replace("\n", " ") if idx >= 0 else txt[:100].replace("\n", " ")
                    hits.append("[post %s] %s" % (did, snip))
                else:
                    txt = str(doc.get("text") or "")
                    idx = txt.lower().find(ql)
                    snip = txt[max(0, idx - 30): idx + 90].replace("\n", " ") if idx >= 0 else txt[:100].replace("\n", " ")
                    hits.append("[comment %s on %s] %s" % (did, doc.get("post_id") or "?", snip))
                if len(hits) >= limit:
                    break
        finally:
            conn.close()
    mem_dir = K("CONFIG").get("kit", {}).get("memory_dir") or ".story"
    mem_root = os.path.join(K("ROOT"), mem_dir)
    if os.path.isdir(mem_root) and len(hits) < limit:
        for dirpath, _, files in os.walk(mem_root):
            for fn in sorted(files):
                if not fn.endswith(".md"):
                    continue
                fp = os.path.join(dirpath, fn)
                try:
                    with open(fp, encoding="utf-8", errors="replace") as fh:
                        for lineno, line in enumerate(fh, 1):
                            if ql in line.lower():
                                rel = os.path.relpath(fp, K("ROOT"))
                                hits.append("[memory %s:%d] %s" % (rel, lineno, line.strip()[:110]))
                                if len(hits) >= limit:
                                    break
                except OSError:
                    pass
                if len(hits) >= limit:
                    break
    if not hits:
        return "search %r: 0 matches" % q
    return "\n".join(hits) + ("\n(%d match%s)" % (len(hits), "" if len(hits) == 1 else "es"))


def commit(m, msg, branch=None):
    target_branch = branch or K("BRANCH")
    if _common.git("symbolic-ref", "--short", "HEAD", cwd=m).stdout.strip() != target_branch:
        raise SystemExit("kit: %s is not on branch %s; refusing to commit the copy anywhere else" % (m, target_branch))
    _common.git("add", "-A", "board", cwd=m)
    if _common.git("diff", "--cached", "--quiet", "--", "board", cwd=m).returncode == 0:
        return "nothing to commit"
    r = _common.git("commit", "-q", "-m", msg, cwd=m)
    out = (r.stdout + r.stderr).strip()
    if r.returncode != 0:   # CL16: a refused commit (no identity, a lock, a merge in progress) is an error, never "committed"
        raise SystemExit("kit: the commit in %s failed: %s" % (m, out[-300:] or "git exit %d" % r.returncode))
    return out or "committed"


def _usage_self():
    """CL37: a session whose project hooks do not run (started on two repos) still records its usage row: every kit
    command offers it, detached and at most once a minute (.kit/usage.py self). No model call; never in the way."""
    try:
        if not os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("KIT_USAGE_SELF") == "0":
            return
        root = os.path.dirname(os.path.dirname(os.path.abspath(K("__file__"))))
        script = os.path.join(root, ".kit", "usage.py")
        if not os.path.isfile(script):
            return
        stamp = os.path.join(root, ".kit", "run", "usage", ".self")
        if os.path.exists(stamp) and time.time() - os.path.getmtime(stamp) < 60:
            return
        import subprocess as _sp
        _sp.Popen([sys.executable, "-I", script, "--root", root, "self"], stdin=_sp.DEVNULL, stdout=_sp.DEVNULL,
                  stderr=_sp.DEVNULL, start_new_session=True, cwd=root)
    except Exception:
        pass


_ORCH_WORDS = re.compile(r"resume|claim|land|handover|hand_over|takeover|orchestrator", re.I)


def owed_platform_lines(debt=None, row=None, trunk=None):
    """O5b (D25): what this platform owes, in its orchestrator's brief: each suite red under its row that passed where
    it was built. One that touches the orchestrator (resume, claim, land, hand-over) starts as a fix agent's step now."""
    from kitcore import landing as _landing
    row = row or _landing.platform_here()
    if debt is None:
        try:
            debt = _landing.platform_owed_read("origin/" + (trunk or _landing.trunk()), fetch=False)   # P3.2c: start fetched it
        except Exception:  # noqa: BLE001 - never fails a resume
            return []
    mine = dict(sorted((debt or {}).get(row, {}).items()))
    if not mine:
        return []
    now = [n for n in mine if _ORCH_WORDS.search(n)]
    out = ["## Owed on %s (D25: built elsewhere, red here; adapt it and land it with your job)" % row]
    out += ["- %s: %s%s" % (n, why, "  [orchestrator's own: a fix agent's step now]" if n in now else "")
            for n, why in list(mine.items())[:10]]
    return out + [""]


def chat_push_lines(root=None, mod=None):
    """O5f (R8: never hide an error): the chats this computer keeps that kit-usage lacks, when its push is off, said
    once in the brief with the switch that holds them ([] when they all went, or none wait)."""
    root = root or K("ROOT")
    if mod is None:
        here = os.path.dirname(os.path.abspath(K("__file__")))
        script = next((p for p in (os.path.join(here, "usage.py"), os.path.join(here, "..", "scripts", "usage.py"))
                       if os.path.isfile(p)), None)
        if not script:
            return []
        try:
            spec = importlib.util.spec_from_file_location("kit_usage_chats", script)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
        except Exception:  # noqa: BLE001
            return []
    try:
        if mod.push_allowed(root, mod.kit_conf(root)):
            return []
        waiting = mod.unpushed_chats(root)
    except Exception:  # noqa: BLE001
        return []
    if not waiting:
        return []
    why = "KIT_USAGE_PUSH=0" if str(os.environ.get("KIT_USAGE_PUSH", "")).lower() in ("0", "false", "no") else "usage.push off"
    return ["Chats: %d of this computer's chat logs are not on kit-usage (%s), so `kit.py find` on web cannot read "
            "them; the owner's switch: unset it, then `python3 -I .kit/usage.py push`." % (len(waiting), why), ""]


# signal: the usage ledger's rows of the last day are what resume audits; the whole ledger stays readable with
# `usage.py show --commands`
def audit_lines(n=3, hours=24):
    """M11: resume --role orchestrator: the top n manual actions where a kit command exists, from the usage ledger
    (`kit.py usage audit`), the last `hours`. [] when the ledger has none or cannot be read."""
    here = os.path.dirname(os.path.abspath(K("__file__")))
    script = next((p for p in (os.path.join(here, "usage.py"), os.path.join(here, "..", "scripts", "usage.py"))
                   if os.path.isfile(p)), None)
    if not script:
        return []
    try:
        spec = importlib.util.spec_from_file_location("kit_usage_audit", script)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        since = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M")
        return mod.audit_top(mod.all_rows(K("ROOT")), n=n, since=since, conf=mod.kit_conf(K("ROOT")))
    except Exception:
        return []


