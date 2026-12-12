"""kitcore.board_facts: what the board says of steps, trains, landing and liveness (P3.4b piece 16; was kitpy_board_facts.py)"""
import contextlib
import glob
import importlib.util
import io
import json
import os
import re
import subprocess
import time
from datetime import datetime, timezone
from kitcore import (
    artifact as _artifact, board_git as _board_git, board_store as _board_store, checkout as _checkout,
    common as _common, compact as _compact, doctor as _doctor, goal_audit as _goal_audit, guide as _guide,
    index as _index, landing as _landing_core, launch as _launch, posts as _posts, review as _review,
    state as _state, steps as _steps,
)
from kitcore.landing import K
from kitcore import stamps as _stamps


# ---------------------------------------------------------------- BT2: only the step's own work lands it, held or not
# measured 2026-12-05, the live board against origin/main: a web clone starts shallow (326 of 1982 trunk commits), so
# every older commit read "not on the trunk" and RA1's check called 72 complete posts' stamps false; with the full
# history 44, of which most are true landings ("Land CL48 (...)", a trunk merge holding the step's checkpoint).
_HISTORY = {}


def history_full(root=None):
    """BT2: whether this clone holds the trunk's whole history (a shallow clone's ancestry stops at its boundary, so a
    commit there reads off the trunk though it is on it). Read once per clone."""
    k = root or K("ROOT")
    if k not in _HISTORY:
        _HISTORY[k] = _common.git("rev-parse", "--is-shallow-repository", cwd=root or K("ROOT")).stdout.strip() != "true"
    return _HISTORY[k]


def deepen_history(root=None):
    """BT2: (full, why) after one `git fetch --unshallow` of the trunk when the clone is shallow; nothing to do else."""
    if history_full(root):
        return True, ""
    t = _common.trunk()
    try:
        # signal: git's own exit decides; the timeout only stops a fetch that hangs (about 10 s for 1982 commits here)
        r = _common.git("fetch", "-q", "--unshallow", "origin", t, cwd=root or K("ROOT"), timeout=240)
    except (OSError, subprocess.SubprocessError) as e:
        r = None
        err = str(e)
    else:
        err = (r.stderr or r.stdout).strip()[:160]
    _HISTORY.pop(root or K("ROOT"), None)
    if history_full(root):
        _state.forget()                                 # what was read on the cut history is read again
        return True, ""
    return False, "this clone is shallow and `git fetch --unshallow` did not deepen it (%s)" % (err or "no reason given")



def ready_label(p):
    """SW1: what a step that may land is, said as it is: reviewed only when a review said `continue`; else complete, with
    why no review held it (not a milestone step under kit.review.auto milestone, or reviews off)."""
    if str(p.get("review") or "").lower() == "continue":
        return "reviewed (continue)"
    if _launch.review_mode() == "off":
        return "complete (reviews are off)"
    return "complete (not a milestone step: no review of its own)" if not _launch._step_needs_review(p) else "complete"


LAND_HEADING = "Work not on the trunk yet (it lands once its step is complete; a milestone step after its review)"


def land_lines(posts, train=None, skip=None):
    """P3.1a: kitcore.landing.land_lines."""
    return _guide._landing_mod().land_lines(posts, train=train, skip=skip)


def land_summary(posts, gap=None):
    """RZ1: kitcore.landing.land_summary: counts and the steps ready to land now; the lists are `kit.py trunk-gap`."""
    return _guide._landing_mod().land_summary(posts, gap=gap)


def _manifest(root):
    """CL71: .kit/manifest.json, rebuilt from the tree when this clone has none (it is not in git)."""
    for cand in (os.path.join(root, ".kit", "kit_manifest.py"), os.path.join(root, "kit", "kit_manifest.py")):
        if os.path.isfile(cand):
            try:
                spec = importlib.util.spec_from_file_location("kit_manifest", cand)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                return mod.load(root)
            except Exception:  # noqa: BLE001
                break
    return _doctor._read_json_file(os.path.join(root, ".kit", "manifest.json"))


def reviewed(pid, verdict, review_id, commit=None):
    """P1.5a: delegated to kitcore.review.record."""
    return _review.record(pid, verdict, review_id, commit=commit)


LANDED_ACTOR = "kit-landed"     # CL90: the label of the stamp a read command leaves: no session's id


INTEGRATED_STATES = ("on the trunk", "superseded", "missing")


def integration_state(p, ref="HEAD", root=None):
    """IA1 (the owner, 2026-12-04: "I literally asked Orchestrator 7 or 6 to integrate all of them. Why are you leaving
    parts out?"): where one step stands against `ref`, as {state, commit, why}. "on the trunk": the commit its post names
    (`integrated.commit`, else `landed`) is in `ref`; "superseded" / "missing": said on its post with the reason
    (`integrated.why`), never silently; "left out": none of these, the case this command exists to refuse."""
    root = root or K("ROOT")
    it = p.get("integrated") if isinstance(p.get("integrated"), dict) else {}
    st, why = str(it.get("state") or ""), str(it.get("why") or "").strip()
    if st in ("superseded", "missing"):
        return {"state": st if why else "left out", "commit": str(it.get("commit") or ""),
                "why": why or "marked %s with no reason" % st}
    c = str(it.get("commit") or p.get("landed") or "").strip()
    if not it.get("commit") and c and root == K("ROOT") and _state.landed(p).stamp is False:
        c = ""                                         # RA1: a false landed stamp (CL66's: the hand-over commit)
    br = str(p.get("branch") or "").strip()
    if not it.get("commit") and br:                    # landed once, newer work on its branch since: not integrated
        tip = _common.git("rev-parse", "-q", "--verify", "refs/remotes/origin/%s^{commit}" % br, cwd=root or K("ROOT")).stdout.strip()
        if tip and _common.git("merge-base", "--is-ancestor", tip, ref, cwd=root or K("ROOT")).returncode != 0:
            n = _common.git("rev-list", "--count", tip, "^" + ref, cwd=root or K("ROOT")).stdout.strip()
            return {"state": "left out", "commit": c, "why": "branch %s has %s commit(s) not in %s" % (br, n or "?", ref)}
    if c and _common.git("cat-file", "-e", c + "^{commit}", cwd=root or K("ROOT")).returncode == 0 and \
            _common.git("merge-base", "--is-ancestor", c, ref, cwd=root or K("ROOT")).returncode == 0:
        return {"state": "on the trunk", "commit": c, "why": why}
    return {"state": "left out", "commit": c, "why": ("%s is not in %s" % (c[:9], ref)) if c else "no commit and no reason on its post"}


def integration_report(pids, posts, ref="HEAD", root=None):
    """[{post, part, state, commit, why}] for each of `pids` (a post not on the board is "left out")."""
    out = []
    for pid in pids:
        p = posts.get(pid)
        r = integration_state(p, ref, root) if p else {"state": "left out", "commit": "", "why": "no such post on the board"}
        out.append(dict(r, post=pid, part=str((p or {}).get("part") or "")))
    return out


def integrated_write(pid, by, state, commit="", why="", ref="HEAD", db_path=None):
    """IA1: an integration's word on a step's post: `integrated` {by, state, commit, why, at}. "on the trunk" needs a
    commit that is in `ref`; "superseded" and "missing" need a reason. Returns (ok, text)."""
    if state not in INTEGRATED_STATES:
        return False, "state is one of: %s" % ", ".join(INTEGRATED_STATES)
    p = _steps._all_posts(db_path).get(pid) or _posts._get_post(pid, db_path=db_path)
    if not p:
        return False, "%s: no such post on the board" % pid
    if state == "on the trunk":
        commit = commit or str(p.get("landed") or "")
        if not commit or _common.git("merge-base", "--is-ancestor", commit, ref, cwd=K("ROOT")).returncode != 0:
            return False, "%s: %s is not in %s: integrate it first, then mark it" % (pid, (commit or "no commit")[:9], ref)
        commit = _common.git("rev-parse", commit, cwd=K("ROOT")).stdout.strip() or commit
    elif not str(why or "").strip():
        return False, "%s: a step marked %s says why (--why)" % (pid, state)
    doc = {"integrated": {"by": by, "state": state, "commit": commit, "why": str(why or "").strip(), "at": _steps._now_z()}}
    ok = _steps._board_write("update", "posts", pid, doc)
    return ok, "%s: %s%s%s" % (pid, state, (" at " + commit[:9]) if commit else "", (" (%s)" % why) if why else "")


def unstamp_landed(pid, p, sha):
    """RA1: a false landed stamp taken off the post (and off `p`, so the rest of this read sees it open), with what it
    said kept as `landed_undone`. Written under no session's id, as mark_landed writes the stamp (CL90)."""
    fields = {"landed": "", "landed_at": "", "landed_undone": {"sha": sha, "at": _steps._now_z(),
                                                               "why": "no commit of the step's own on the trunk (RA1)"}}
    p.update(fields)
    return _steps._board_write("update", "posts", pid, fields, env={"KIT_ACTOR": LANDED_ACTOR})


def mark_landed(s):
    """CL71: a step found on the trunk is stamped landed. CL90: a read command (resume, landing) does it, so it is
    written under no session's id (LANDED_ACTOR): the changes log never makes the session that read the board own the
    post, and its Stop never waits on a stamp it did not mean to write (CR-train-board-data-12)."""
    fields = {"landed": s["landed"], "landed_at": _steps._now_z()}
    if s.get("newer"):
        fields["landed_newer"] = [c[:9] for c in s["newer"]]
    return _steps._board_write("update", "posts", s["post"], fields, env={"KIT_ACTOR": LANDED_ACTOR})


# ---------------------------------------------------------------- the board follows the facts (BT1)
# The owner, 2026-12-05: "The board needs to reflect the current state of work [...] The board should not be slowing
# down the work, the board should not be limiting the work, the board should not be lying either." 17 steps IA1 put on
# the trunk still read "in progress"; the queue counted them as running and refused EM3 and IA2. A post's status now
# follows the facts, written by the kit's own reads (orchestrator resume, queue, launch): on the trunk -> complete,
# landed with that commit; its session dead with work not on the trunk -> stalled; its session alive -> in progress.
# measured: 2026-12-05, the live board's 21 in-progress posts: the one live part (EM3) wrote 22 min ago, the dead ones
# 498 to 881 min ago; a session with no list to ask (web, no fresh list_sessions record) is dead past this quiet time
STALL_MIN = _state.STALL_MIN
LANDED_STATUS = _state.LANDED_STATUS
STALLED_STATUS = _state.STALLED_STATUS


def _fact_candidate(p):
    """A launched step whose status the facts decide: in progress, or stalled (by the kit or by hand)."""
    st = _state.parse_status(p).raw.lower()
    g = _posts._post_gate()
    is_step = g.is_step(p) if g is not None else bool(p.get("train") and p.get("part"))
    return is_step and not p.get("removed") and (_state.post_state(p) in ("running", "held") or st.startswith("stalled"))


def post_fact(p, alive=None, record=False, now=None, root=None):
    """BT1: {state: landed | held | stalled | running, commit, why, fields}: what the post's status must say now, and the
    fields that say it (empty when it already does). The landed fact is state.landed's, the stall rule state.stalled's
    (P1.3b); alive: `claude agents`, a heartbeat under LIFE_MIN, or the web record."""
    st = _state.parse_status(p).raw
    fact = _state.landed(p, root=root)
    commit, how = fact.commit, fact.how or fact.why_not
    fields = {}
    going_on = bool(commit and _state.planned_pieces(p) and str(p.get("landed") or "") == commit)
    if going_on:
        commit = ""                                      # LC1: landed and stamped, it goes on: its life decides below
    elif commit:
        if not (st.lower().startswith("complete") and str(p.get("landed") or "") == commit):
            fields = _state.landed_fields(p, commit, _steps._now_z(),
                                          landed_by="kit: the work is on the trunk (%s)" % how)
        return {"state": "landed", "commit": commit, "why": how, "fields": fields}
    if _state.post_state(p) == "held":                   # BT2: a held step lands on its own work, else it stays held
        return {"state": "held", "commit": "", "why": how, "fields": {}}
    if p.get("landed") and not going_on:                 # BT2: git says its work is not on the trunk, so no stamp holds
        lc = str(p.get("landed"))                        # (BL1 stamped at 06:51 with 18 commits off main)
        if history_full(root) or _state.PROMPT_COMMIT.match(_common.git("show", "-s", "--format=%s", lc, cwd=root or K("ROOT")).stdout.strip()):
            fields["landed"] = ""
    life, label = session_life(p, alive, record=record, now=now)
    quiet = heartbeat_mins(p, now)
    if quiet is None:
        quiet = _mins_since_at(p.get("launched_at") or p.get("started_at") or p.get("created_at"), now or _steps._now_z())
    dead, quiet, reason = _state.stalled(p, now=now, session_state=life, mins=quiet)
    if dead:
        br = str(p.get("branch") or "").strip()
        ck = p.get("checkpoint") if isinstance(p.get("checkpoint"), dict) else {}
        work = ("its work: branch %s, %s" % (br, how) + (", checkpoint %s" % str(ck.get("sha"))[:9] if ck.get("sha") else "")) \
            if br else "no branch, no work on the trunk"
        why = "%s (%s)" % (reason, label)
        if not st.lower().startswith("stalled"):
            fields.update(status=STALLED_STATUS + why + "; " + work)
            fields["stalled_at"] = _steps._now_z()
        return {"state": "stalled", "commit": "", "why": why, "fields": fields}
    if not st.lower().startswith(("in progress", "in-progress")):
        fields.update(status="in progress")
    return {"state": "running", "commit": "", "why": label, "fields": fields}


def follow_facts(posts, alive=None, record=False, now=None, write=True, root=None, deepen=True):
    """BT1: each launched step's status set to the facts, in `posts` (so what reads them next, the queue included, sees
    them) and on the board (written as LANDED_ACTOR: no session owns the change). [{post, part, from, to, why, ok}].
    P3.2c: write=False is resume's read: the facts in `posts` only (`kit.py facts`, the queue, launch and land write
    them); RZ1: resume deepens a shallow clone too (deepen=True), and one that cannot be deepened is said, not judged."""
    out = []
    g = _posts._post_gate()
    stamped = lambda q: bool(q.get("landed")) and not q.get("removed") and (   # noqa: E731
        g.is_step(q) if g is not None else bool(q.get("train") and q.get("part")))
    full, why = True, ""
    if any(isinstance(q, dict) and not k.startswith("_") and stamped(q) for k, q in (posts or {}).items()):
        full, why = deepen_history(root) if deepen else (   # BT2: never judge a landing on a cut history
            (True, "") if history_full(root) else (False, "this clone is shallow: `python3 -I .kit/kit.py facts` deepens it"))
        if not full:
            out.append({"post": "-", "part": "BT2", "from": "", "to": "landed stamps not checked: " + why,
                        "state": "", "why": why, "ok": None})
    if full and not why:
        full = history_full(root)                    # P3.1f reads every closed step's branch: never on a cut history
    for pid, p in sorted((posts or {}).items()):
        if pid.startswith("_") or not isinstance(p, dict) or p.get("_board"):
            continue
        sf = None
        if full and (not _fact_candidate(p) or _stamps.BUILT_INTO.match(_state.parse_status(p).raw.strip())):
            try:                                     # P3.1f: a stamp of another's commit, a "built into" that built nothing
                sf = _stamps.check(p, pid, root=root, posts=posts)
            except (OSError, subprocess.SubprocessError):
                sf = None
        if sf:
            f = {"fields": sf["fields"], "state": "stamp", "why": sf["why"]}
        elif not _fact_candidate(p):
            if not (full and stamped(p)):
                continue
            try:                                         # BT2: a complete, held or planned post's stamp follows git too
                f = {"fields": _state.landed(p, pid, root).restamp, "state": "stamp", "why": "its landed stamp held none of its own work"}
            except (OSError, subprocess.SubprocessError):
                continue
        else:
            try:
                f = post_fact(p, alive, record=record, now=now, root=root)
            except (OSError, subprocess.SubprocessError):
                continue
        if not f["fields"]:
            continue
        old = _state.parse_status(p).raw
        p.update(f["fields"])
        to = _state.parse_status(p).raw
        if to == old and f["fields"].get("landed") == "" and f["state"] == "running":
            to += " (its landed stamp cleared: its own work is not on the trunk)"
        elif to == old and "landed" in f["fields"] and f["state"] == "stamp":
            lw = f["fields"]["landed"]
            to += (" (landed stamp re-set at its own commit %s)" % lw[:9]) if lw else \
                " (its landed stamp held none of its own work: cleared)"
        elif to == old and f["fields"].get("landed") == "":
            to += " (its landed stamp named the trunk's prompt commit, no work of its own: cleared)"
        ok = _steps._board_write("update", "posts", pid, f["fields"], env={"KIT_ACTOR": LANDED_ACTOR}) if write else None
        out.append({"post": pid, "part": str(p.get("part") or pid), "from": old, "to": to,
                    "state": f["state"], "why": f["why"], "ok": ok})
    return out


def facts_lines(changes, post=None, written=True):
    """What follow_facts changed, for resume and the queue, then (Artifact board) the pinned write of each changed post,
    so the page the owner reads says it too. written=False (P3.2c, resume): what git says and the board does not yet,
    with the command that writes it, and no write printed."""
    if not changes:
        return []
    if not written:
        return ["", "## The board is behind the facts (what git says; `python3 -I .kit/kit.py facts` writes it)"] + [
            "- %s `%s`: %s -> %s" % (c["part"], c["post"], _index._short(c["from"], 30) or "-", _index._short(c["to"], 110)) for c in changes]
    out = ["", "## The board follows the facts (written now, by the kit)"]
    out += ["- %s `%s`: %s -> %s%s" % (c["part"], c["post"], _index._short(c["from"], 30) or "-", _index._short(c["to"], 110),
                                       "" if c["ok"] is not False else " (the board did not take it)") for c in changes]
    if _board_git.artifact_url():
        post = post or _artifact.artifact_post
        calls = []
        for c in changes:
            if c["post"] == "-" or c["ok"] is None and not c.get("state"):
                continue                                 # a line said, no post changed
            try:
                text, _ = post(c["post"])
            except Exception as e:  # noqa: BLE001 - said, never hidden
                calls.append("- `%s`: no write printed (%s): `python3 -I .kit/kit.py artifact post %s`" % (c["post"], e, c["post"]))
                continue
            calls += [ln for ln in str(text).splitlines() if ln.startswith("- `%s`" % _board_store.WRITE_TOOL)]
        if calls:
            out += ["", "## Send those posts to the board page (each call as printed)"] + calls
    return out


def _alive_for(cli=None):
    return _alive_sessions() if _board_git._rule("alive_check", _board_git._platform(cli)) == "claude_agents" else None


def _bg_start(cmd, pid):
    """BG1: `kit.py <cmd> <post> --bg`: the same command, detached; said in one line, its result in the next resume."""
    proc, path = _landing_core.bg_start(cmd, pid, os.path.abspath(K("__file__")), K("ROOT"))
    print("%s %s: running in the background (process %d); `kit.py resume` shows its result once (%s)" % (
        cmd, pid, proc, os.path.relpath(path, K("ROOT"))))
    return 0


def _landing(*args):
    """P3.1a: kitcore.landing's main() in this process (was `.kit/landing.py` in a subprocess)."""
    la = _guide._landing_mod()
    o, e = io.StringIO(), io.StringIO()
    try:
        with contextlib.redirect_stdout(o), contextlib.redirect_stderr(e):
            rc = la.main(list(args))
    except Exception as ex:                              # said, as the subprocess's crash was; D34: never a success
        return 1, "land: NOT LANDED: the kit's code crashed: %s: %s" % (type(ex).__name__, ex)
    return rc, (o.getvalue() + e.getvalue()).strip()


def step_gate(pid, db_path=None):
    """Why this step cannot be completed yet, or "": the proof `kit.py done` left is for the post as it is, and no word of
    his under it waits. Cheap: nothing is rerun (the part's own machine ran the check and its break)."""
    p = _steps._all_posts(db_path).get(pid) or _posts._get_post(pid, db_path=db_path)
    if not p:
        return ("no post %s on this board (a step of an attached board is completed in its own clone, or by its part's `done` and the "
                "%s update of its post)" % (pid, _board_store.WRITE_TOOL))
    g = _posts._post_gate()
    if g is None:
        return ".kit/post_gate.py is missing, so nothing can say this step is proved: `install.py . --update`"
    if not g.is_step(p) or _state.is_complete_status(_state.parse_status(p).raw):                 # complete already (an older step): its review may still be due
        return ""
    if (p.get("proof") or {}).get("key") == g.proof_key(p) and not g.proved(p):
        return ("%s: its run on a real project is pending: run it and write {\"project\", \"command\", \"output\"} in its `real_project`" % pid)
    if not g.proved(p):
        return ("%s: `python3 -I .kit/kit.py done %s` must say OK first, where the work is (its part runs it); %s" % (
            pid, pid, "the post changed since it did" if p.get("proof") else "it never did"))
    left = _posts.unanswered_under(_posts._post_comments(pid, db_path=db_path))
    if left:
        return "%s: %d comment(s) of his under it have no answer: %s" % (pid, len(left), "; ".join("%s %r" % (i, t[:60]) for i, t in left[:3]))
    return ""


def ask(title, body="", options=(), default="", deadline="", needs="", about="", train="", priority=1, db_path=None):
    """One question post, in his lane, whole: what he chooses between, what happens if he does not answer, and by when."""
    g = _posts._post_gate()
    if len(options) < 2 or default not in options:
        return {"error": "a question has at least two --option, and a --default that is one of them"}
    if not deadline:
        return {"error": "a question has a --deadline (a date or time): then its default applies"}
    doc = {"title": title, "body": (body or title) + ("\n\nAbout `%s`." % about if about else ""), "kind": "question", "column": "question",
           "options": list(options), "default_option": default, "deadline": deadline, "status": "open", "priority": int(priority),
           "from": "orchestrator", "created_at": _steps._now_z()}
    if train:
        doc["train"] = train
    if needs:
        doc["needs"] = needs
    err = g.check_post("q", doc, None, _posts._kit_config())[2] if g else None
    if err:
        return {"error": err}
    posts, n = _steps._all_posts(db_path), 2
    pid = base = "q-" + _posts._slug(title, 40)
    while pid in posts:
        pid, n = "%s-%d" % (base, n), n + 1
    return {"post": pid, "ok": True} if _steps._board_write("set", "posts", pid, doc) else {"error": "the board did not take it (is the board server running?)"}


def step_complete(pid, db_path=None, cli=None):
    """Status complete (the owner moves it to Done), then its review when the step needs one (_step_needs_review:
    kit.review.auto all, or milestone with review_auto) else it lands, and, every kit.review.train_every completed
    steps of its train, a cross review. Reviews are idempotent (one per step, one per count). P2.5: run by the
    orchestrator itself (`kit.py step complete`), never by a hook: no land hidden in a background process."""
    br0 = _state.post_branch(_steps._all_posts(db_path).get(pid) or {})
    if br0:                                                         # LG4: a loop of refusals on one head stops here, at once
        la = _guide._landing_mod()
        la._LAST.clear()
        stop = la._loop_breaker(pid, br0, la.trunk(), "complete", fetch=True)
        la._LAST.clear()
        if stop:
            return {"post": pid, "ok": False, "why": stop, "reviews": [], "breaker": True}
    why = step_gate(pid, db_path=db_path)
    if why:
        return {"post": pid, "ok": False, "why": why, "reviews": []}
    fields = {"status": "complete", "completed_at": _steps._now_z()}
    before = _steps._all_posts(db_path).get(pid) or {}
    br = _state.post_branch(before)
    if br and _launch.lands_after_review():                          # what the review reads, so nothing after it lands unread
        _common.git("fetch", "-q", "origin", "+refs/heads/%s:refs/remotes/origin/%s" % (br, br), cwd=K("ROOT"))
        tip = _common.git("rev-parse", "-q", "--verify", "refs/remotes/origin/" + br, cwd=K("ROOT")).stdout.strip()
        if tip:
            fields["review_commit"] = tip
    out = {"post": pid, "ok": _steps._board_write("update", "posts", pid, fields), "reviews": []}
    if out["ok"] and _launch.lands_after_review() and not _launch._step_needs_review(before):
        lrc, out["landed"] = _landing("land", pid)
        if lrc:                                                      # D34: a land that did not land is no ok
            out["ok"], out["why"] = False, "the step is complete; its land did not land: %s" % out["landed"][:300]
    rv = (_posts._kit_config().get("kit") or {}).get("review") or {}
    if _launch.review_mode() == "off":
        return out
    posts = _steps._all_posts(db_path)
    p = posts.get(pid) or {}
    if _launch._step_needs_review(p) and not (p.get("review") or p.get("review_id") or p.get("review_started")):
        rc, msg = _goal_audit.review(pid, db_path=db_path, cli=cli)
        out["reviews"].append(msg)
        if rc == 0 and "NOT STARTED" not in msg and "already started" not in msg and not os.environ.get("KIT_NO_LAUNCH"):
            _steps._board_write("update", "posts", pid, {"review_started": _steps._now_z()})    # on the post: the next orchestrator sees it
    # signal: 0 is off: the owner, 2026-12-04 (RV1), only milestone reviews, one per step, no train cross-review
    train, every = p.get("train"), int(rv.get("train_every") or 0)
    if train and every > 0:
        n = sum(1 for q in posts.values() if not q.get("removed") and _steps._norm_train(q.get("train")) == _steps._norm_train(train)
                and (_state.parse_status(q).raw == "complete" or q.get("column") == "done"))
        if n and n % every == 0:
            rc, msg = _goal_audit.review(None, train=str(train), db_path=db_path, cli=cli)
            out["reviews"].append(msg)
    return out


_agents = {"at": None, "out": None}


def _claude_agents(fresh=5.0):
    """What `claude agents --json` prints ('' : nothing, or no `claude`). It takes about a second, up to five when cold,
    and one `resume` needs it twice: asked once, kept a few seconds."""
    now = time.monotonic()
    if _agents["at"] is None or now - _agents["at"] > fresh:
        try:
            out = subprocess.run(["claude", "agents", "--json"], capture_output=True, text=True, timeout=20).stdout
        except (OSError, subprocess.SubprocessError):
            out = None
        _agents.update(at=time.monotonic(), out=out)
    return _agents["out"] or ""


def _alive_sessions():
    """Names (and ids) of the Claude Code sessions running on this computer, from `claude agents --json`."""
    out = _claude_agents()
    if _agents["out"] is None:
        return None
    try:
        rows = json.loads(out or "[]")
    except ValueError:
        return None
    alive = set()
    for r in rows:
        for k in ("name", "id", "sessionId"):
            if r.get(k):
                alive.add(str(r[k]))
    return alive


# CL64: whether a part's session is alive, the same answer for resume, the claim guard and launch --continue.
# `claude agents` lists the sessions of THIS machine: a web part (session_...) is never in it, so on the web that list
# says nothing about it. Two signs that travel instead: the orchestrator's record of list_sessions (`kit.py sessions
# record`, under .kit/run, trusted for LIFE_MIN) and the part's own heartbeat on its post (form, sub and checkpoint
# stamp it: the orchestrator writes updated_at too, so updated_at is no heartbeat).
# measured: 2026-12-04, the board's events come p90 10.7 minutes apart while people work, and step branches get a
# checkpoint p90 every 0.41 h (measure_limits.py board_gaps, step_quiet): a record of list_sessions 30 minutes old is
# past both
LIFE_MIN = 30
WEB_BUCKETS = {"working": "running", "blocked": "running", "review_ready": "idle", "completed": "idle",
               "failed": "not running"}
WEB_CHECK = "not checked: call list_sessions"
# The owner, 2026-12-11: "can you fix resume so disconnected sessions show as not running". A Claude Code session on his
# computer (environment_kind bridge) that is disconnected, or one idle, archived, completed or failed, reads nothing sent
# to it: resume calls it not running and prints its relaunch line.
DEAD_STATUS = ("idle", "archived", "completed", "failed")
ENDED_STATUS = ("archived", "completed", "failed")


def _enum(v, prefix):
    """list_sessions' enum as it prints it (SESSION_STATUS_BUCKET_WORKING) or short (working) -> working."""
    v = str(v or "").strip().lower()
    return v[len(prefix):] if v.startswith(prefix) else v


def web_sessions_path():
    return os.path.join(K("ROOT"), ".kit", "run", "web-sessions.json")


def _mcp_text(doc):
    """An MCP tool's reply as a hook gets it ([{type: text, text}] or {content: [...]}) -> its text; else the reply."""
    blocks = doc.get("content") if isinstance(doc, dict) and isinstance(doc.get("content"), list) else doc
    if isinstance(blocks, list) and blocks and all(isinstance(b, dict) and b.get("type") == "text" for b in blocks):
        return "".join(str(b.get("text") or "") for b in blocks)
    return doc


def sessions_record(text, now=None):
    """The one way list_sessions or get_session reaches resume: the PostToolUse hook passes each reply, `kit.py sessions
    record` a paste. Its JSON as printed ({ccr: {data: [...]}}, {sessions: [...]}, a bare list, or one session), or the
    reply itself -> (rc, message). A reply with no usable row writes nothing."""
    doc = _mcp_text(text)
    try:
        doc = json.loads(doc or "") if isinstance(doc, str) else doc
    except ValueError as e:
        return 1, "sessions record: not JSON (%s): nothing written; paste list_sessions' result as it printed it" % e
    doc = doc.get("ccr", doc) if isinstance(doc, dict) else doc
    if isinstance(doc, dict) and (doc.get("id") or doc.get("session_id")) and "status_bucket" in doc:
        doc = [doc]                                           # get_session: one session
    rows = doc.get("sessions", doc.get("data")) if isinstance(doc, dict) else doc
    if not isinstance(rows, list):
        return 1, "sessions record: no list of sessions in it (a `sessions` list, or a bare list): nothing written"
    got, bad = {}, 0
    for r in rows:
        sid = str((r or {}).get("id") or (r or {}).get("session_id") or "") if isinstance(r, dict) else ""
        bucket = _enum(r.get("status_bucket"), "session_status_bucket_") if isinstance(r, dict) else ""
        if not sid.startswith("session_") or bucket not in WEB_BUCKETS:
            bad += 1
            continue
        got[sid] = {"bucket": bucket, "title": str(r.get("title") or "")[:80], "updated_at": str(r.get("updated_at") or ""),
                    "created_at": str(r.get("created_at") or ""),
                    "session_status": _enum(r.get("session_status"), "session_status_"),
                    "connection": str(r.get("connection_status") or "").strip().lower(),
                    "kind": str(r.get("environment_kind") or "").strip().lower()}
    if not got:
        return 1, "sessions record: %d row(s), none with a session_ id and a status_bucket (%s): nothing written" % (
            bad, "/".join(WEB_BUCKETS))
    rec = {"at": now or _steps._now_z(), "sessions": got}
    path = web_sessions_path()
    try:
        with open(path, encoding="utf-8") as fh:
            old = json.load(fh)
        if _mins_since_at(old.get("at"), rec["at"]) is not None and _mins_since_at(old.get("at"), rec["at"]) < LIFE_MIN:
            for k, v in (old.get("sessions") or {}).items():        # a second page of the same listing adds to it
                got.setdefault(k, v)
    except (OSError, ValueError, AttributeError):
        pass
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + ".tmp", "w", encoding="utf-8") as fh:
        json.dump(rec, fh, ensure_ascii=False, indent=1)
    os.replace(path + ".tmp", path)
    n = {}
    for v in got.values():
        n[v["bucket"]] = n.get(v["bucket"], 0) + 1
    return 0, "sessions record: %d web session(s) at %s UTC (%s)%s; resume trusts it for %d min" % (
        len(got), rec["at"][11:16], ", ".join("%d %s" % (c, b) for b, c in sorted(n.items())),
        (", %d row(s) skipped" % bad) if bad else "", LIFE_MIN)


def _mins_since_at(stamp, now_z):
    a, b = _board_git._utc(str(stamp or "")), _board_git._utc(str(now_z or ""))
    if not a or not b:
        return None
    f = "%Y-%m-%dT%H:%M:%SZ"
    return max(0, int((datetime.strptime(b, f) - datetime.strptime(a, f)).total_seconds() // 60))


def web_record(now=None):
    """The list_sessions record when it is under LIFE_MIN old, else None."""
    try:
        with open(web_sessions_path(), encoding="utf-8") as fh:
            rec = json.load(fh)
    except (OSError, ValueError):
        return None
    age = _mins_since_at(rec.get("at"), now or _steps._now_z()) if isinstance(rec, dict) else None
    return rec if age is not None and age < LIFE_MIN and isinstance(rec.get("sessions"), dict) else None


def heartbeat_mins(p, now=None):
    """Minutes since the part itself last wrote (its heartbeat, its checkpoint), None: never."""
    ck = p.get("checkpoint") if isinstance(p.get("checkpoint"), dict) else {}
    ms = [_mins_since_at(t, now or _steps._now_z()) for t in (p.get("heartbeat"), ck.get("at")) if t]
    ms = [m for m in ms if m is not None]
    return min(ms) if ms else None


def session_life(p, alive, record=False, now=None):
    """(state, label) of the post's session: state running | idle | not running | unknown. `record`: the web record
    (False: read it here). `claude agents` decides for a local id when it answered (a part crashed just after its
    checkpoint is dead: CL17); where it cannot speak (a session_ id, or no list at all: agy, a cloud VM) a recorded end
    (row_ended) is not running, else a heartbeat under LIFE_MIN is running, on any platform; a session_ id is never
    'not running' from `claude agents` alone."""
    sess = str(p.get("session_id") or "").strip()
    web = sess.startswith(("session_", "pending"))
    if alive is not None and sess in alive:
        return "running", "running"
    if alive is not None and not web:                     # a local id claude agents answered for: it decides (CL17)
        return "not running", "not running"
    rec = web_record(now) if record is False else record
    row = record_row(p, rec)
    if row and row_ended(row):                            # the owner, 2026-12-11: a recorded end is a fact, over any heartbeat
        return row_life(row, rec)
    hb = heartbeat_mins(p, now)
    if hb is not None and hb < LIFE_MIN:
        return "running", "wrote %d min ago" % hb
    if row:
        return row_life(row, rec)
    return "unknown", WEB_CHECK + ("; it wrote %d min ago" % hb if hb is not None else "")


def row_ended(row):
    """A row that says the session can no longer read anything: disconnected, archived, completed or failed. An idle
    session still connected is not ended: a heartbeat under LIFE_MIN wins over it."""
    return (row.get("connection") == "disconnected" or row.get("session_status") in ENDED_STATUS
            or row.get("bucket") == "failed")


def record_row(p, rec):
    """The list_sessions row of the post's session: by its id, or, for a Claude Code session on a computer (whose post
    holds the CLI's own id), the newest row titled as launch names it (<project>-<part>)."""
    rows = (rec or {}).get("sessions") or {}
    sess = str(p.get("session_id") or "").strip()
    if sess in rows:
        return rows[sess]
    if not sess or sess.startswith(("session_", "pending")):
        return None
    name = "%s-%s" % (_posts._slug(_posts._kit_config().get("project") or "project"), _posts._slug(str(p.get("part") or ""), 24))
    named = [r for r in rows.values() if str(r.get("title") or "") == name]
    return max(named, key=lambda r: str(r.get("created_at") or "")) if named else None


def row_life(row, rec):
    """(state, label) from a list_sessions row: disconnected, or idle / archived / completed / failed, is not running."""
    since = str(row.get("updated_at") or "")[:16].replace("T", " ")
    status, bucket = row.get("session_status") or "", row.get("bucket") or ""
    if row.get("connection") == "disconnected":
        return "not running", "disconnected since %s UTC" % since
    if status == "running" or bucket == "working":
        return "running", "web session %s at %s UTC" % (bucket, str(rec.get("at") or "")[11:16])
    if status in DEAD_STATUS:
        return "not running", "%s (%s) since %s UTC" % (status, bucket, since)
    return WEB_BUCKETS.get(bucket, "unknown"), "web session %s at %s UTC" % (bucket, str(rec.get("at") or "")[11:16])


def _step_work_locations(pid, p):
    """CL44 (item 11): find where a step's work actually lives: matching local/remote branches, last checkpoint commit,
    and any worktree (including agy subagent worktrees) holding uncommitted changes for this step."""
    trunk = _common.trunk()
    part_slug = _posts._slug(str(p.get("part") or ""), 24)
    named_br = str(p.get("branch") or "").strip()
    pat = re.compile(r"(^|[-/_])%s($|[-/_])" % re.escape(part_slug), re.I) if len(part_slug) >= 2 else None

    def _matches(br):
        b = str(br or "").strip()
        if not b or b in (trunk, "main", "master", "HEAD", "board-mirror", "kit-usage") or b.startswith("wip/"):
            return False
        if named_br and b == named_br:
            return True
        if pid and pid.lower() in b.lower():
            return True
        return bool(pat and pat.search(b))

    branches = []
    seen_br = set()
    try:
        r = _common.git("for-each-ref", "--sort=-committerdate", "--format=%(refname:short)\t%(objectname:short)\t%(committerdate:iso-strict)\t%(subject)",
                     "refs/heads", "refs/remotes/origin", timeout=15, cwd=K("ROOT"))
        for line in (r.stdout or "").splitlines():
            parts = line.split("\t", 3)
            if len(parts) < 4:
                continue
            ref, sha, when, subj = parts
            short_br = ref[len("origin/"):] if ref.startswith("origin/") else ref
            if not _matches(short_br) or short_br in seen_br:
                continue
            seen_br.add(short_br)
            # Only report last checkpoint if the branch has at least one commit beyond trunk (or is the named branch)
            has_own = _steps.step_commits(ref, 1)[0] > 0                 # CL87: the same count continues_lines lists
            if has_own or (named_br and short_br == named_br):
                branches.append({"ref": ref, "branch": short_br, "sha": sha, "when": when[:16].replace("T", " "),
                                 "subject": subj[:80], "has_own": has_own})
    except (OSError, subprocess.SubprocessError):
        pass

    worktrees = []
    try:
        r = _common.git("worktree", "list", "--porcelain", timeout=15, cwd=K("ROOT"))
        cur_wt, cur_br = None, ""
        entries = []
        for line in (r.stdout or "").splitlines() + [""]:
            if line.startswith("worktree "):
                cur_wt, cur_br = line[9:].strip(), ""
            elif line.startswith("branch refs/heads/"):
                cur_br = line[len("branch refs/heads/"):].strip()
            elif not line.strip() and cur_wt:
                entries.append((cur_wt, cur_br))
                cur_wt, cur_br = None, ""
        for wt, br in entries:
            if not (_matches(br) or (part_slug and pat and pat.search(os.path.basename(wt)))):
                continue
            if not os.path.isdir(wt):
                continue
            st = _common.git("status", "--porcelain", "--untracked-files=all", cwd=wt or K("ROOT"), timeout=15).stdout
            dirty = [ln[3:].strip() for ln in st.splitlines() if ln.strip()]
            if dirty:
                worktrees.append({"path": wt, "branch": br, "dirty": dirty})
    except (OSError, subprocess.SubprocessError):
        pass
    return {"branches": branches, "worktrees": worktrees}


def _step_location_lines(pid, p, skip_wt=None):
    """Formatted lines naming a step's branch, last checkpoint commit, and dirty worktrees."""
    loc = _step_work_locations(pid, p)
    out = []
    for b in loc["branches"][:3]:
        subj = _index._short(str(b["subject"] or "").replace("checkpoint(%s): " % pid, "checkpoint: ", 1), 72)   # RED-LR1: the
        ck = (" · last checkpoint `%s` (%s): %s" % (b["sha"], b["when"], subj)) if b["has_own"] else " · no commits ahead of trunk yet"
        #                                                                     step's id is already on the line above
        out.append("  branch `%s`%s" % (b["ref"], ck))
    abs_skip = os.path.abspath(skip_wt) if skip_wt else None
    for w in loc["worktrees"]:
        if abs_skip and os.path.abspath(w["path"]) == abs_skip:
            continue
        rel = os.path.relpath(w["path"], K("ROOT"))
        shown_path = rel if not rel.startswith("..") else w["path"]
        out.append("  worktree `%s` (branch `%s`): %d uncommitted file(s): %s" % (
            shown_path, w["branch"] or "?", len(w["dirty"]), ", ".join(w["dirty"][:6]) + (" ..." if len(w["dirty"]) > 6 else "")))
    return out


def _launch_traces(pid, p):
    """What a launched part leaves behind (CL13): its branch, its worktree (and what is uncommitted there), its
    transcript. None when it left nothing (never launched)."""
    branch = str(p.get("branch") or "") or _posts._slug(p.get("part") or pid, 24)
    found, out = [], {}
    try:
        if _common.git("rev-parse", "--verify", "--quiet", "refs/heads/" + branch, timeout=10, cwd=K("ROOT")).returncode == 0:
            found.append("branch %s" % branch)
        wt = _checkout._worktree_for(branch)
        if wt:
            found.append("worktree %s" % os.path.relpath(wt, K("ROOT")))
            out["worktree"] = os.path.relpath(wt, K("ROOT"))
            st = _common.git("status", "--porcelain", "--untracked-files=all", cwd=wt or K("ROOT"), timeout=20).stdout
            out["dirty"] = [line[3:] for line in st.splitlines() if line.strip()]
    except (OSError, subprocess.SubprocessError):
        pass
    sess = str(p.get("session_id") or "")
    if sess and not sess.startswith("pending"):
        hits = glob.glob(os.path.join(os.path.expanduser("~"), ".claude", "projects", "*", sess + ".jsonl"))
        agy_hit = os.path.join(os.path.expanduser("~"), ".gemini", "antigravity-cli", "brain", sess,
                               ".system_generated", "logs", "transcript.jsonl")
        if os.path.isfile(agy_hit):
            hits.append(agy_hit)
        if hits:
            found.append("transcript")
    if not found:
        return None
    out["found"] = found
    return out


def _train_lines(posts, alive, h="##", board=None):
    """(lines, number of active trains) for the trains of one board's posts. `board`: an attached board
    {id, clone, branches}, whose open steps also carry their branch, last checkpoint and relaunch line."""
    trains = {}
    for pid, p in posts.items():
        if pid.startswith("_") or p.get("removed") or not str(p.get("train") or "").strip():
            continue
        t = str(p["train"]).strip()
        t = t[2:] if t.lower().startswith("p-") else t
        trains.setdefault(t, []).append((pid, p))
    blocks = []                                   # RED-LR1-3: (rank, train, lines, open steps): the cap picks from these
    nat = lambda v: [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", str(v).lower())]
    wrec = web_record()                                   # CL64: list_sessions' record, read once
    for t in sorted(trains):
        steps = sorted(trains[t], key=lambda x: (str(x[1].get("created_at") or ""), nat(x[1].get("part") or x[0])))
        open_steps = [x for x in steps if _state.post_state(x[1]) not in ("done", "closed") or _steps.review_due(x[1])]
        if not open_steps:
            continue
        out = []
        out.append("")
        out.append("%s Train %s (%d/%d done)" % (h, t, len(steps) - len(open_steps), len(steps)))
        rec = _steps.train_record(posts, t)
        if rec and str(rec.get("goal") or "").strip():
            out.append("goal: %s%s" % (_index._short(rec.get("goal"), 120), " · closed to new steps" if _state.parse_status(rec).raw == "closed" else ""))
        ranked = sorted(open_steps, key=lambda x: _step_rank(x[1]))
        urgent = [x for x in ranked if _step_rank(x[1]) <= 2][:TRAIN_URGENT_SHOWN]
        shown = urgent + [x for x in ranked if _step_rank(x[1]) > 2][:max(0, TRAIN_STEPS_SHOWN - len(urgent))]
        keep = {pid for pid, _ in shown}
        for pid, p in steps:
            if pid not in keep:
                continue
            col = str(p.get("column") or "info").lower()
            st = _state.parse_status(p).raw.lower()
            if _steps.review_due(p):
                out.append("- [r] %s `%s` %s · finished, its review never started: `python3 -I .kit/kit.py step complete %s`"
                           " (it starts it), or its task completed" % (p.get("part") or pid, pid, str(p.get("title") or "")[:80], pid))
                continue
            if _state.post_state(p) in ("done", "closed"):
                continue                                 # what it found is under "Found so far"
            box = _steps.step_box(p)
            sess = str(p.get("session_id") or "")
            state = "unknown"
            if sess:
                state, life = session_life(p, alive, record=wrec)          # CL64: a list_sessions row decides
                who = " · session %s (%s)" % (sess, life)
            else:
                who = " · planned, not launched" if st == "planned" else ""
            if board is None and st in ("planned", "in progress") and state not in ("running", "idle"):
                traces = _launch_traces(pid, p)
                if traces and (state == "not running" or not sess.startswith(("session_", "pending"))):
                    who = " · launched, died (%s; no live session)%s" % (", ".join(traces["found"]), (
                        ": uncommitted in %s: %s" % (traces["worktree"], ", ".join(traces["dirty"][:8]))
                        if traces.get("dirty") else ""))
            quiet = ""
            if "progress" in st:
                mins = _state.quiet_minutes(p, now=datetime.now(timezone.utc), heartbeat_mins=heartbeat_mins(p))
                if mins is not None:
                    if state == "not running" and _state.stalled(p, session_state=state, mins=mins)[0]:
                        quiet = " · quiet %d min: stalled" % mins      # P1.3b's one rule: a session that ended is stalled
                    elif mins >= STALL_MIN and state == "unknown":     # CL64 / P1.3b: single 120-min threshold
                        quiet = " · quiet %d min" % mins
                    elif mins >= STALL_MIN:
                        quiet = " · quiet %d min: send it a save point (commit and push now)" % mins
            on_trunk = _state.landed(p, pid).open if board is None else ""
            it = p.get("integrated") if isinstance(p.get("integrated"), dict) else {}
            if on_trunk:                                 # RA1: landed and still open: never quiet, stalled or relaunched
                quiet = " · its work is on the trunk (at %s): complete it (`kit.py step complete %s`) or continue it" % (
                    on_trunk[:9], pid)
            elif board is None and it.get("state") == "on the trunk" and "progress" in st:
                on_trunk = "claimed"                     # RA1: an integration's word git cannot prove (LW1, GT1)
                quiet = " · %s marked it on the trunk (%s), git shows no commit of its own there: complete it " \
                        "(`kit.py step complete %s`) or continue it" % (it.get("by", "an integration")[:12].upper().split("-")[0],
                                                                         _index._short(it.get("why"), 70), pid)
            out.append("- %s %s `%s` %s%s%s%s" % (box, p.get("part") or pid, pid, _index._short(p.get("title"), 64),
                                                  (" · " + _index._short(st, 70)) if st and st != "planned" else "", who, quiet))
            if on_trunk:
                continue
            if board is not None:
                out.extend(_index._attached_step_detail(board, pid, p, "running" not in who or "not running" in who))
            elif st in ("planned", "in progress") or "progress" in st:
                loc = _step_location_lines(pid, p)
                ck = p.get("checkpoint") if isinstance(p.get("checkpoint"), dict) else {}
                ck_sha = str(ck.get("sha") or "")
                relaunch = "progress" in st and sess and not sess.startswith("pending") and state not in ("running", "idle")
                if relaunch and ck_sha:                  # RED-LR1: the branch tip is the post's checkpoint: said once
                    loc = [ln for ln in loc if not _same_checkpoint(ln, ck_sha)]
                out.extend(loc)
                if "progress" in st and sess and not sess.startswith("pending"):
                    if state == "not running":
                        out.extend(_launch.relaunch_lines(pid, p, posts))
                    elif state == "unknown":                     # a web session with no fresh record: ask the platform
                        out.extend(_launch.relaunch_lines(pid, p, posts, unknown=True))
        if len(open_steps) > len(shown):          # RED-LR1-3: a train's size stops growing with its open steps
            out.append("- %d more open step%s: `python3 -I .kit/kit.py train %s`"
                       % (len(open_steps) - len(shown), "" if len(open_steps) - len(shown) == 1 else "s", t))
        n_done = len(steps) - len(open_steps)
        if n_done:                                # LR1: a bird's-eye view: the history is looked up when it is needed
            cur = next((x for x in open_steps if _state.post_state(x[1]) == "running"), open_steps[0])
            out.append("- history (%d done): `python3 -I .kit/kit.py train %s --zoom %s`" % (n_done, t, cur[1].get("part") or cur[0]))
        blocks.append((min(_step_rank(p) for _, p in open_steps), t, out, open_steps))
    return _cap_trains(blocks), len(blocks)


# measured: 2026-12-04, a train holds p50 4 steps (23 trains on the board; measure_limits.py trains): resume shows a
# median train's open steps whole, `kit.py train` shows the rest
TRAIN_STEPS_SHOWN = 4         # RED-LR1-3: the open steps one train prints in resume, the most urgent first
# signal: a step's rank (review due, running or stalled) picks what resume shows first; 10 urgent lines is where a
# train's list stops, `kit.py train` shows the rest
TRAIN_URGENT_SHOWN = 10       # RED-LR1-3: its running, stalled, review-due or owner's steps, each shown (a relaunch line)
# signal: RESUME_MAX_BYTES (measured on the usage ledger) bounds the whole resume; the trains get 12000 of its 22008
# bytes, the rest is the queue, the notes and the steps to continue
TRAINS_BUDGET = 12000         # RED-LR1-3: bytes for the trains printed whole; the others are one line, by name
# signal: the trains with open work come first (_step_rank); one line names 12 and counts the rest, `kit.py train`
# lists every one
TRAINS_NAMED = 12             # RED-LR1-3: the trains that one line names; past them a count


def _step_rank(p):
    """RED-LR1-3: which open steps a cap keeps first: a review due, then running or stalled (a relaunch line), the
    owner's, planned, held last."""
    if _steps.review_due(p):
        return 0
    return {"running": 1, "you": 2, "idle": 3, "held": 4}.get(_state.post_state(p), 3)


def _cap_trains(blocks):
    """RED-LR1-3: resume's trains part stops growing with the number of trains: the most urgent trains whole (a running
    or stalled step first), while they fit TRAINS_BUDGET (the first always), the others in one line naming
    TRAINS_NAMED of them and counting the rest, each one `kit.py train <name>` away."""
    blocks = sorted(blocks, key=lambda b: (b[0], b[1]))
    out, used, rest = [], 0, []
    for rank, t, lines, open_steps in blocks:
        size = sum(len(x) + 1 for x in lines)
        if not rest and (not out or used + size <= TRAINS_BUDGET):
            out.extend(lines)
            used += size
        else:
            rest.append((t, open_steps))
    if rest:
        named = ["%s (%d open%s)" % (t, len(o), ", %d running" % sum(1 for _, p in o if _state.post_state(p) == "running")
                                     if any(_state.post_state(p) == "running" for _, p in o) else "") for t, o in rest[:TRAINS_NAMED]]
        more = len(rest) - len(named)
        out.extend(["", "Other trains (%d): %s%s. Each: `python3 -I .kit/kit.py train <name>`; all: `python3 -I .kit/kit.py "
                    "trains list`." % (len(rest), ", ".join(named), (", and %d more" % more) if more > 0 else "")])
    if blocks:                                    # RED-LR1: what each train's lines share is said once, not per train
        out.extend(["", TRAIN_NOTES])
    return out


TRAIN_NOTES = ("Each train's history: look it up before you act on that train or answer about it, not now. A web step's "
               "relaunch line: run it once list_sessions says its session failed (the hook records each list_sessions).")


def _same_checkpoint(line, sha):
    """RED-LR1: a branch line whose last checkpoint is this commit (either sha a prefix of the other)."""
    m = re.match(r"\s*branch `[^`]+` · last checkpoint `([0-9a-f]+)`", line)
    return bool(m) and bool(sha) and (m.group(1).startswith(sha) or sha.startswith(m.group(1)))
