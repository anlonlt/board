"""kitcore.launch: launching a step's session (the runners, the launch line, create_session), the config modes, and the trunk refs a launch reads."""
import glob
import importlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import urllib.request
import urllib.parse
import urllib.error
from datetime import datetime, timezone
from kitcore import checkout as _checkout
from kitcore import common as _common
from kitcore import doctor as _doctor
from kitcore import goal_audit as _goal_audit
from kitcore import memory as _memory
from kitcore import queue_order as _queue_order
from kitcore import review as _review
from kitcore import state as _state
from kitcore import board_store as _board_store
from kitcore.landing import K
from kitcore import redo as _redo
from kitcore import sessions as _sessions
from kitcore import config_sync as _config_sync
from kitcore import board_facts as _board_facts
from kitcore import artifact as _artifact
from kitcore import index as _index
from kitcore import guide as _guide
from kitcore import board_git as _board_git
from kitcore import platform as _platform_mod
from kitcore import posts as _posts
from kitcore import steps as _steps


# The runners `kit.py launch` starts itself; any other (lmarena, claude-chrome, owner...) takes the step as its card.
LAUNCH_RUNNERS = ("", "agy", "claude", "claude-cli", "claude-web", "cli", "web", "local", "computer", "cloud", "scheduled")
# measured: 2026-12-04, the board's events come p90 10.7 minutes apart while people work, and step branches get a
# checkpoint p90 every 0.41 h (measure_limits.py board_gaps, step_quiet): 30 minutes with no sign is past both
CLAIM_MIN = 30           # a session that gave no sign of life for this long is quiet (as in resume)


def _my_person(url=None, token=None):
    """(the person this session works for, the people of this board): the board's own answer to this token, else
    $KIT_PERSON, else the owner."""
    me = {}
    try:
        me = _config_sync._board_request(url or _board_git.local_board_url(), "me", token=_config_sync._resolve_board_token(token)) or {}
    except Exception:
        pass
    people = {"owner"} | {str(c.get("id")) for c in me.get("collaborators") or [] if isinstance(c, dict) and c.get("id")}
    return str(os.environ.get("KIT_PERSON") or me.get("id") or "owner"), people


def _mins_since(stamp):
    last = _board_git._utc(str(stamp or ""))
    if not last:
        return None
    return max(0, int((datetime.now(timezone.utc) - datetime.strptime(last, "%Y-%m-%dT%H:%M:%SZ")
                       .replace(tzinfo=timezone.utc)).total_seconds() // 60))


def _saved_mins(branch):
    """Minutes since a session last saved its work on wip/<branch> at GitHub (None: never, or not reachable): the sign
    of life every platform shares, newer than this copy of the board."""
    # CL55: a part's saves are checkpoint commits on its branch itself, another session's on wip/<branch>: the newest counts
    best = None
    for src in ("wip/" + branch, branch):
        ref = "refs/remotes/origin/" + src
        try:
            _common.git("fetch", "-q", "--no-tags", "origin", "+refs/heads/%s:%s" % (src, ref), timeout=20, cwd=K("ROOT"))
            t = _common.git("log", "-1", "--format=%ct", ref, timeout=10, cwd=K("ROOT"))
            if t.returncode == 0 and t.stdout.strip() and (src != branch or _common.git("log", "-1", "--format=%s", ref, cwd=K("ROOT")).stdout.startswith("checkpoint(")):
                m = max(0, int((time.time() - int(t.stdout.strip())) // 60))
                best = m if best is None else min(best, m)
        except (OSError, ValueError, subprocess.SubprocessError):
            pass
    return best


def _public_board_base(url):
    """The board's address from outside this computer: $KIT_FUNNEL_URL, `kit.funnel_url`, the Tailscale funnel that
    points at this board's port, else the board's own address ('' when none)."""
    k = _posts._kit_config().get("kit") or {}
    got = str(os.environ.get("KIT_FUNNEL_URL") or k.get("funnel_url") or "").rstrip("/")
    if got:
        return got
    here = os.path.dirname(os.path.abspath(K("__file__")))
    for path in (os.path.join(here, "notify.py"), os.path.join(here, "..", "kit", "notify.py")):
        if os.path.isfile(path) and shutil.which("tailscale"):
            try:
                spec = importlib.util.spec_from_file_location("kit_notify_link", path)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                port = urllib.parse.urlsplit(url).port
                ft = mod.funnel_target(mod.funnel_status(max_age=0), port)
                if ft:
                    return ft[0]
            except Exception:
                pass
            break
    return str(url or "").rstrip("/")


# measured: 2026-12-04, a step goes from created to completed p50 2.2 h, p90 50 h (64 steps on the board): a link for
# an outside AI lasts 72 h, past nine steps in ten
def outside_link(pid, url=None, token=None, hours=72):
    """CL56: the one link an outside AI (a runner card: lmarena, antigravity-web, claude-chrome...) gets for a step:
    the board's invite scoped to its post, `/_invite/<token>.md`: how to attach files to the post (its drop box) and
    write its result come first. {"link": ...} or {"error": ...}."""
    url = url or _board_git.local_board_url()
    try:
        r = _config_sync._board_request(url, "shares", {"post_id": pid, "ttl_hours": hours, "allow_write": True, "max_submissions": 20},
                           token=_config_sync._resolve_board_token(token))
    except Exception as e:
        return {"error": "no link: the board at %s did not answer (%s)" % (url, str(e)[:120])}
    base = _public_board_base(url)
    out = {"link": base + (r.get("invite") or "/_invite/%s.md" % r.get("token")), "expires_at": r.get("expires_at")}
    if re.match(r"^https?://(127\.|localhost|0\.0\.0\.0|\[::1\])", base):
        out["warning"] = "this address is this computer's own: start the funnel (or set kit.funnel_url) so the runner can reach it"
    return out


def step_holder(pid, p, me=None, people=(), alive=None, saved=None, session=None):
    """Who holds this step besides the one asking, as text ('' : nobody). From what the post already carries: `for` and
    `working_by` (people), `runner` (who executes it), `session_id` (the session on it)."""
    runner = str(p.get("runner") or "").strip().lower()
    if runner not in LAUNCH_RUNNERS:
        return "it is %s's: its card, not a session to launch (`runner`)" % runner
    person, busy = _doctor.post_person(p), str(p.get("working_by") or "").strip()
    if me:
        if busy and busy != me:
            return "@%s is working on it (`working_by`)" % busy
        if person and person != me and person in people:          # a role (designer, reviewer) holds nothing
            return "it is @%s's (`for`)" % person
    sess = str(p.get("session_id") or "").strip()
    if session and sess == session:
        return ""
    quiet = [m for m in (_mins_since(p.get("updated_at")), _mins_since(p.get("launched_at")), saved) if m is not None]
    quiet = min(quiet) if quiet else None
    if _state.post_state(p) != "running" or not sess:
        return ("a session saved work on its branch %d min ago, though this copy of the board shows none on it: "
                "update the board first" % saved) if saved is not None and saved < CLAIM_MIN and _state.post_state(p) == "idle" else ""
    if sess.startswith("pending"):
        m = _mins_since(p.get("launched_at"))
        return ("its launch was prepared %d min ago: finish it with `launch %s --session-id <the id create_session returned>`"
                % (m, pid)) if m is not None and m < 10 else ""
    if alive is not None and sess in alive:
        return "session %s is running on this computer" % sess
    state, life = _board_facts.session_life(p, alive)                  # CL64: its heartbeat, or the web record of list_sessions
    if state in ("running", "idle"):
        return "session %s is on it (%s)" % (sess, life)
    if state == "not running" and (sess.startswith("session_") or alive is None) and (saved is None or saved >= CLAIM_MIN):
        return ""                            # list_sessions says it stopped or is disconnected: continue it or start again
    if saved is None or saved >= CLAIM_MIN:
        if alive is not None and not sess.startswith("session_") and _board_facts._launch_traces(pid, p):
            return ""                        # it started on this computer and no longer runs: continue or start again
    seen = "no sign of life dated" if quiet is None else "last sign of life %d min ago" % quiet
    return "session %s is on it (%s)%s" % (sess, seen, ": check it with list_sessions" if sess.startswith("session_") else "")


def _continue_worktree(branch, base):
    """CL17: a worktree on the part's own branch, as it was left (its commits, and its uncommitted files when the old
    worktree is still there): never reset. A branch only on origin is taken from there. No branch: a fresh one."""
    path = _checkout._worktree_for(branch)
    if path and os.path.isdir(path):
        return path, None
    _common.git("worktree", "prune", cwd=K("ROOT"))
    path = os.path.join(K("ROOT"), ".claude", "worktrees", branch)
    if _common.git("rev-parse", "--verify", "--quiet", "refs/heads/" + branch, cwd=K("ROOT")).returncode == 0:
        r = _common.git("worktree", "add", "-q", path, branch, cwd=K("ROOT"))
    else:
        _common.git("fetch", "-q", "origin", branch, timeout=120, cwd=K("ROOT"))
        if _common.git("rev-parse", "--verify", "--quiet", "refs/remotes/origin/" + branch, cwd=K("ROOT")).returncode != 0:
            return _checkout._make_worktree(branch, base)
        r = _common.git("worktree", "add", "-q", "-b", branch, path, "origin/" + branch, cwd=K("ROOT"))
    return (path, None) if r.returncode == 0 else (None, r.stderr.strip() or "git worktree add failed")


# signal: the session id `claude --cloud` prints decides; the number only stops a start that never prints one
CLOUD_START_SECONDS = 120


def _in_tests():
    """A test or the test runner is running: a real cloud session must never start from there."""
    return "unittest" in sys.modules or "pytest" in sys.modules or bool(os.environ.get("KIT_TESTS_LOG"))


def cloud_start(cs, timeout=CLOUD_START_SECONDS):
    """D13: start the create_session call's cloud session from this CLI: `claude --cloud` needs a terminal, so it runs
    under `script`'s pseudo-terminal; the session id is read from what it prints. (session id, None) or (None, why)."""
    if not (shutil.which("claude") and shutil.which("script")):
        return None, "no `claude` or `script` here to start a cloud session"
    src, out_b = cs.get("source_revision") or "main", cs.get("outcome_branch") or ""
    prompt = ("First: `git fetch origin %s && git checkout %s`: your work starts there%s.\n\n%s"
              % (src, src, ("; push it to branch `%s`" % out_b) if out_b and out_b != src else "", cs.get("prompt") or ""))
    cmd = "claude --cloud " + shlex.quote(prompt)
    try:
        r = subprocess.run(["script", "-q", "-c", cmd, "/dev/null"], stdin=subprocess.DEVNULL, capture_output=True,
                           text=True, timeout=timeout, cwd=K("ROOT"))
        said = (r.stdout or "") + (r.stderr or "")
    except subprocess.TimeoutExpired as e:
        said = "".join(x.decode(errors="replace") if isinstance(x, bytes) else (x or "") for x in (e.stdout, e.stderr))
    except OSError as e:
        return None, "could not start claude --cloud: %s" % e
    m = re.search(r"session_[A-Za-z0-9]{10,}", said)
    if not m:
        return None, "claude --cloud printed no session id: %s" % re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", said).strip()[-300:]
    return m.group(0), None


def start_ref(base, branch, trunk, trunk_pushed):
    """RS1 class fix (D27, "branch carries another step": CL78 refused it at done and push, then LW1, then RS1, launched
    from orchestrator 14's checkout `orch14-allow-test`, which held DS1's unlanded commits): the ref a new part session
    clones. Never the launcher's own branch: the trunk (when origin has it), else `base` as before; the trunk itself,
    a detached HEAD and the part's own branch stay as they are."""
    if base in (trunk, "HEAD", branch) or not trunk_pushed:
        return base
    return trunk


def prompt_off_trunk(commit, branch, wt=None, held=False):
    """CA5 (LQ1): launch's prompt commit never stays on the local trunk, where a later push of it would move the trunk
    past land (ff579d96f, 2026-12-10). Once the step's branch holds it (`held`: pushed there; else put there in its
    worktree `wt` when it lacks it), the trunk goes back to the commit before it. '' when done or nothing to do (a
    launch from a branch other than the trunk keeps it there); else what stays, said."""
    if not commit:
        return ""
    root = K("ROOT")
    trunk = str(_posts._kit_config().get("main_branch") or "main")
    if _common.git("rev-parse", "--abbrev-ref", "HEAD", cwd=root).stdout.strip() != trunk:
        return ""
    full = _common.git("rev-parse", "--verify", "--quiet", commit, cwd=root).stdout.strip()
    if not full or _common.git("rev-parse", "HEAD", cwd=root).stdout.strip() != full:
        return "the prompt commit %s is not the local %s's last commit: it stays there (`git reset --keep` it by hand)" % (commit, trunk)
    if not held and _common.git("merge-base", "--is-ancestor", full, "refs/heads/" + branch, cwd=root).returncode != 0:
        if not wt:
            return "branch %s lacks the prompt commit %s: it stays on the local %s" % (branch, commit, trunk)
        if _common.git("cherry-pick", "-q", full, cwd=wt).returncode != 0:
            _common.git("cherry-pick", "--abort", cwd=wt)
            return "the prompt commit %s does not apply on %s: it stays on the local %s" % (commit, branch, trunk)
    r = _common.git("reset", "-q", "--keep", "HEAD~1", cwd=root)
    return "" if r.returncode == 0 else "the prompt commit %s could not leave the local %s: %s" % (
        commit, trunk, (r.stderr or r.stdout).strip()[:200])


def checklist(p):
    """CL17: a part's checklist is its post's pieces (`kit.py sub`): {done, of, doing, next} or None (no pieces)."""
    rows = [x for x in _guide.pieces_of(p) if _state.parse_status(x).raw != "dropped"]
    if not rows:
        return None
    doing = [x for x in rows if _state.parse_status(x).raw == "doing"]
    todo = [x for x in rows if _state.parse_status(x).raw not in ("done", "doing")]
    return {"done": sum(_state.parse_status(x).raw == "done" for x in rows), "of": len(rows),
            "doing": ("%d. %s" % (doing[0]["n"], doing[0]["title"])) if doing else "",
            "next": ("%d. %s" % (todo[0]["n"], todo[0]["title"])) if todo else ""}


def checklist_text(p):
    c = checklist(p)
    if not c:
        return ""
    return "checklist %d/%d done%s%s" % (c["done"], c["of"], (" · doing: %s" % _index._short(c["doing"], 70)) if c["doing"] else "",
                                          (" · next: %s" % _index._short(c["next"], 70)) if c["next"] else "")


def continue_text(p, branch):
    """What a relaunched part is told after its prompt line (CL17). LC1: one short fixed sentence; the checklist's
    next item and the last checkpoint are printed by `kit.py start` (continue_line), never inlined here: a long item
    pushed the prompt past the create_session guard's PART_PROMPT_MAX and no call could pass."""
    return " You continue a stopped part: your branch `%s` has your work; start prints your checklist. Do not start again." % branch


def continue_line(p):
    """LC1: what `kit.py start` tells a continued part ('' : no checklist, no checkpoint): the checklist's done count,
    doing and next item, and its last checkpoint (they left the launch prompt for the length limit)."""
    ck = p.get("checkpoint") if isinstance(p.get("checkpoint"), dict) else {}
    c = checklist(p)
    if not (ck.get("sha") or (c and (c["done"] or c["doing"]))):
        return ""                                    # a fresh part: nothing to continue yet (code review)
    parts = [x for x in (checklist_text(p), ("last checkpoint %s, %s" % (ck.get("sha"), str(ck.get("at") or "")[:16].replace("T", " ")))
                                              if ck.get("sha") else "") if x]
    return ("continue: " + " · ".join(parts)) if parts else ""


def never_attach_text(cons):
    """CL38: the launch note that a web part never attaches the consumer repos (the orchestrator runs them)."""
    return (" Never attach a repo: the real-project run on %s is the orchestrator's (done says pending until then)."
            % ", ".join(c["github"] or c["name"] for c in cons))


def prompt_problem(text):
    """LC1: why the create_session guard would refuse this part prompt for its length ('' : it fits), so launch says
    so instead of printing a call no one can make."""
    n = len(str(text or "").strip())
    if n <= _common.PART_PROMPT_MAX:
        return ""
    return ("its start message is %d characters, over the create_session guard's limit of %d (PART_PROMPT_MAX): the call "
            "would be refused; nothing was launched" % (n, _common.PART_PROMPT_MAX))


WAIT_RE = re.compile(r"\b(wait(s|ing)? (on|for) (the )?owner|asks? the owner|held for (the )?owner|needs the owner)\b", re.I)


def waits_on_owner(pid, p, posts=None):
    """CL17: why this step is waiting on the owner ('' : it is not), so a crashed part is relaunched without asking only
    when nothing of his is pending: its column (question / todo), its status, or an open question post naming it."""
    if _state.post_state(p) == "you":
        return "its column is %s" % p.get("column")
    st = _state.parse_status(p).raw
    if WAIT_RE.search(st) or p.get("waits_on_owner"):
        return "its status: %s" % _index._short(st or "waits_on_owner", 60)
    part = str(p.get("part") or "")
    for qid, q in (posts or {}).items():
        if qid == pid or not isinstance(q, dict) or q.get("column") != "question" or _state.post_state(q) != "you" or q.get("removed"):
            continue
        if q.get("parent") == pid or q.get("post") == pid or (len(part) >= 3 and re.search(
                r"(?<![\w-])%s(?![\w])" % re.escape(part), str(q.get("title") or ""))):
            return "question `%s` is open" % qid
    return ""


def _transcript_of(sess):
    """A Claude Code transcript of this session id on this machine, or ''."""
    if not sess or not re.match(r"^[0-9a-f]{8}-[0-9a-f]{4}-", sess):
        return ""
    hits = glob.glob(os.path.join(os.path.expanduser("~"), ".claude", "projects", "*", sess + ".jsonl"))
    return hits[0] if hits else ""


def relaunch_lines(pid, p, posts=None, unknown=False):
    """CL17: under a step whose session is not running: its last checkpoint, its checklist, and the relaunch line (or why
    it waits on the owner). `unknown`: a web session whose life only get_session knows."""
    out = []
    ck = p.get("checkpoint") if isinstance(p.get("checkpoint"), dict) else None
    if ck and ck.get("sha"):
        out.append("  last checkpoint `%s` on `%s` (%s, %s)" % (ck["sha"], ck.get("branch") or p.get("branch") or "?",
                   str(ck.get("at") or "")[:16].replace("T", " "), "pushed" if ck.get("pushed") else "NOT pushed"))
    cl = checklist_text(p)
    out.append("  " + (cl or "no checklist: its branch's commits say where it is"))
    wait = waits_on_owner(pid, p, posts)
    if wait:
        out.append("  waits on the owner (%s): do not relaunch; his answer first" % wait)
        return out
    out.append("  relaunch: `python3 -I .kit/kit.py launch %s --continue`" % pid)   # RED-LR1: the web caveat is said
    #                                                       once, under the trains (TRAIN_NOTES), not under each step
    tr = _transcript_of(str(p.get("session_id") or ""))
    if tr:
        out.append("  or here, same machine, its transcript still exists: `claude --resume %s`" % p["session_id"])
    return out


def nothing_to_continue(post, branch, root=None):
    """Why a stopped step has no work left, or "": its branch is already in the trunk with no commit of its own, or
    every test file its post names is gone from the trunk (its code was replaced). The history is fetched whole first:
    a shallow clone says a landed commit is not in the trunk (2026-12-04)."""
    root = root or K("ROOT")
    if _state.post_state(post) == "done":                # LR1: the post says done; git is read below for what it says landed
        return "its post says %s: it is finished (start a new step for what is left)" % (_state.parse_status(post).raw or "done")
    trunk = "origin/" + _common.trunk()
    if _common.git("rev-parse", "--is-shallow-repository", text=True, cwd=root).stdout.strip() == "true":
        _common.git("fetch", "-q", "--unshallow", "origin", cwd=root, text=False)
    for key in ("landed", "review_commit"):       # LR1: a commit the post names, looked up in git, not taken on trust
        sha = str(post.get(key) or (post.get("proof") or {}).get("sha") or "").strip() if key == "landed" else str(post.get(key) or "").strip()
        if re.fullmatch(r"[0-9a-f]{7,40}", sha) and _common.git("merge-base", "--is-ancestor", sha, trunk, cwd=root, text=False).returncode == 0 \
                and _common.git("rev-list", "--count", "%s..%s" % (trunk, "origin/" + branch), text=True, cwd=root).stdout.strip() in ("", "0"):
            return "its %s commit %s is in %s and its branch has nothing newer (landed)" % (key, sha[:8], trunk)
    for ref in ("origin/" + branch, branch):
        if branch and _common.git("rev-parse", "--verify", "-q", ref + "^{commit}", cwd=root, text=False).returncode == 0:
            if _common.git("merge-base", "--is-ancestor", ref, trunk, cwd=root, text=False).returncode == 0:
                return "its branch %s is already in %s (landed)" % (branch, trunk)
            break
    arts = post.get("artifacts") if isinstance(post.get("artifacts"), list) else []
    tests = [str(a.get("path") if isinstance(a, dict) else a) for a in arts]
    tests = [t for t in tests if t.startswith("tests/") and t.endswith(".py")]
    has = lambda ref, t: _common.git("cat-file", "-e", "%s:%s" % (ref, t), cwd=root, text=False).returncode == 0  # noqa: E731
    own = next((r for r in ("origin/" + branch, branch) if branch and _common.git(
        "rev-parse", "--verify", "-q", r + "^{commit}", cwd=root, text=False).returncode == 0), "")

    def replaced(t):
        """LC1: gone from the trunk after being on it, or on neither the trunk nor the step's own branch. A test only
        on its unlanded branch (IM1's, 5 commits ahead) is work to continue, not replaced code."""
        if has(trunk, t):
            return False
        if _common.git("log", "-1", "--format=%H", trunk, "--", t, cwd=root, text=True).stdout.strip():
            return True
        return not (own and has(own, t))
    if tests and all(replaced(t) for t in tests):
        return "none of its tests is in %s any more (%s): its code was replaced" % (trunk, ", ".join(tests[:3]))
    return ""


def launch(pid, url=None, token=None, web=None, session_id=None, model=None, reset=False, gate=True, cli=None, post_file=None,
           take=False, anyway=None, cont=False, why="", differs=None, recorded=False):
    """`kit.py launch <post>`: the one way a part starts (CL13, CL17, R7). Writes status in progress, session_id, runner,
    launched_at and branch on its post and marks its Trains row running (the local copy; with an attached Artifact
    board, the batch that carries both there), then starts it: CLI, `claude --bg` inside a worktree made from the
    current branch; agy, checks device capacity, prepares or adopts the step branch, and prints `invoke_subagent`;
    web, the create_session call to make (a script cannot call it), and `launch <post> --session-id <id>` once it
    answered. Refuses a prompt that is not committed.
    LN1 (the owner, 2026-12-05: "Why is it so complicated for you to launch a part?"): on the web a launch is two tool
    calls, this command and create_session. `differs` writes the step's differs line in the same call; the post goes to
    git before create_session (the part's copy keeps it over the older Artifact post, and its turn-1 write carries it
    to the board: no write of the orchestrator's); the hook after create_session runs `--session-id <id> --recorded`
    (`recorded`: the local copy and git only, nothing printed to make)."""
    url = url or _board_git.local_board_url()
    token = _config_sync._resolve_board_token(token)
    pl = _board_git._platform(cli)
    lmode = _board_git._rule("launcher", pl)
    run = _goal_audit._launcher(cli)
    if web is True or (web is None and lmode == "create_session"):
        mode = "create_session"
    elif web is False and cli is None:
        mode = "claude_bg" if (run is not None or lmode != "self") else "self"
    elif lmode == "invoke_subagent":
        mode = "invoke_subagent"
    elif lmode == "claude_bg":
        mode = "claude_bg"
    else:
        mode = "self"
    web = (mode == "create_session")
    runner = {"create_session": "claude-web", "invoke_subagent": "agy", "claude_bg": "claude-cli"}.get(mode)
    given = _board_git._read_json(post_file) if post_file else None    # CL32: the host's copy of this board's post (from the Artifact)
    if isinstance(given, dict):
        # launched for another project: no board server here (none seeded, none to auto-push); the host writes the
        # post on the Artifact with the one board update it prints
        d, post = {"exists": True}, given
    else:
        try:
            d = _config_sync._board_request(url, "doc/posts/" + urllib.parse.quote(pid, safe=""), token=token)
        except Exception as e:
            d = {"exists": False, "_error": str(e)}
        post = d.get("data") if d.get("exists", True) else None
    if not isinstance(post, dict):
        b, ap = _checkout._find_attached_post(pid)                  # a step of another repo's train (the kit's cli from Harmonize)
        if b:
            return _checkout._launch_attached(pid, b, ap, session_id=session_id, model=model, web=web, reset=reset, cli=cli, take=take)
        return {"ok": False, "post": pid, "error": "no post %s on this board%s, nor on an attached board (%s), nor in the "
                "Artifact's files (.kit/run/artifact/in/repos/<id>/posts): read it with %s `get` (that post, "
                "`out_dir` .kit/run/artifact/in), then launch again" % (pid, (" (no local board at %s)" % url) if d.get("_error") else "",
                                              ", ".join(_index._attached_ids()) or "none attached", _board_store.WRITE_TOOL)}
    if not runner and session_id:
        runner = "claude-web" if str(session_id).startswith("session_") else str(post.get("runner") or "")
    part = str(post.get("part") or pid)
    rel = "docs/prompts/%s.md" % pid
    if differs and not session_id and not isinstance(given, dict):
        # LN1: the differs line in the launch call itself; a wording the circle gate refuses is refused here, once
        dtext = re.sub(r"\s+", " ", str(differs)).strip()
        rows = [(q, dd) for q, dd in _steps.train_steps(_checkout._launch_posts(post), post.get("train") or "") if q != pid
                and _state.post_state(dd) == "done" and (dd.get("verdict") or dd.get("body"))]
        bad = _index.differs_problem(dtext, rows) if rows else (None if len(dtext) >= 30 else "a sentence of at least 30 characters")
        if bad:
            return {"ok": False, "post": pid, "part": part, "error": "--differs refused (missing: %s). Accepted: a sentence "
                    "that names an earlier step of train %s by its part (%s), or one that starts \"None of them\"; nothing "
                    "was launched" % (bad, _steps._norm_train(post.get("train")), ", ".join(str(dd.get("part") or q) for q, dd in rows[-6:]) or "none done")}
        if str(post.get("differs") or "").strip() != dtext:
            _checkout._local_update(url, token, "posts", pid, {"differs": dtext})
            post = dict(post, differs=dtext)
    branch = str(post.get("branch") or "").strip() if (session_id or take or cont) else ""
    branch = branch or _posts._slug(part, 24)
    c = _posts._kit_config()
    name = "%s-%s" % (_posts._slug(c.get("project") or "project"), _posts._slug(part, 24))
    out = {"ok": True, "post": pid, "part": part, "branch": branch, "web": web, "prompt": rel}
    if runner:
        out["runner"] = runner
    from kitcore import loop_guard as _lg
    lg_head = _lg.heads(K("ROOT"), branch)[0] if not (_lg.off() or session_id or isinstance(given, dict)) else None
    if lg_head is not None:                                       # LG4: a cooldown and a hop cap on relaunching a post
        stop = _lg.launch_refusal(K("ROOT"), pid, head=lg_head, record_it=False)
        if stop:
            return dict(out, ok=False, error=stop, loop_guard=True)
    base = _common.git("rev-parse", "--abbrev-ref", "HEAD", cwd=K("ROOT")).stdout.strip() or "HEAD"
    text = _steps._launch_text(rel)
    me, people = _my_person(url, token)
    alive = _board_facts._alive_sessions() if (mode == "claude_bg" or _board_git._rule("alive_check", pl) == "claude_agents") else None
    if cont and not session_id:                     # CL17: a crashed part continues on its branch, from its post's checklist
        old = str(post.get("session_id") or "")
        if old and old in (alive or ()):
            return dict(out, ok=False, error="%s's session %s still runs: nothing to continue" % (pid, old))
        state, life = _board_facts.session_life(post, alive) if old else ("", "")
        if state in ("running", "idle") and not anyway:   # CL64: a live web part is not relaunched
            return dict(out, ok=False, error="%s's session %s is alive (%s): nothing to continue; message it instead"
                                             % (pid, old, life))
        wait = waits_on_owner(pid, post)
        if wait:
            return dict(out, ok=False, error="%s waits on the owner (%s): answer that, then continue it" % (pid, wait))
        gone = nothing_to_continue(post, branch)
        if gone and not anyway:
            return dict(out, ok=False, error="%s has nothing to continue: %s. Close or drop it instead (the owner, "
                                             "2026-12-04: CL81 and CL67 were relaunched with nothing to do)" % (pid, gone))
        text += continue_text(post, branch)
        out["continued"] = True
    if (cont or take) and not session_id and post.get("launched_at") and not isinstance(given, dict):
        rd = _redo.redo_relaunch(pid, post=post, why=why)       # CL89: a step launched again is a redo row, by itself
        if rd and not rd.get("error"):
            out["redo"] = {k: rd[k] for k in ("fault", "kind", "minutes", "tokens")}
            if rd.get("jit"):                     # LS2: just in time, in what the orchestrator reads back
                out["redo_now"] = rd["jit"]
            if rd.get("raised"):
                out["redo"]["raised"] = rd["raised"]
            if rd.get("loop"):                    # LG1: said to the orchestrator that launches it, and on the post
                out["loop"] = rd["loop"]
                _sessions._owner_write(pid, {"loop": dict(rd["loop"], decision="pending")}, narrow=True)   # OF1: the orchestrator's field
    if not session_id and not take and not cont:
        if _platform_mod.caps(pl, probe_local_board=False)["leader"] == "subordinate":
            # Local-leader precedence (CL82: the leader_role row, not the launch mode): while a local orchestrator's
            # lease is fresh, a step assigned to a local runner is its; and a step sharing files with a running local
            # part is refused even after the lease lapsed (a crashed local orchestrator's parts stay protected)
            prun = str(post.get("runner") or "").strip().lower()
            ldr = _board_git.read_leader()
            if ldr.get("active") and prun in _board_git.LOCAL_RUNNERS:
                return dict(out, ok=False, error="%s is assigned to local runner '%s' while the local orchestrator leads "
                            "(%s on %s): pick an unclaimed non-local step or pass --take" % (
                                pid, prun, ldr.get("platform") or "local", ldr.get("device") or "computer"))
            lp_chk = _checkout._launch_posts(post)
            for opid, op in lp_chk.items():
                if opid == pid or not isinstance(op, dict) or op.get("removed"):
                    continue
                if _state.post_state(op) == "running" and str(op.get("runner") or "").strip().lower() in _board_git.LOCAL_RUNNERS:
                    sh_files = _board_git._step_file_overlap(post, op)
                    if sh_files:
                        return dict(out, ok=False, error="%s shares files (%s) with running local step %s (`%s`%s): "
                                    "wait for the local orchestrator's part to finish (local takes precedence)" % (
                                        pid, ", ".join(sh_files[:4]), op.get("part") or opid, opid,
                                        "" if ldr.get("active") else "; its orchestrator's lease lapsed, the part still runs"))
        held = step_holder(pid, post, me=me, people=people, alive=alive, saved=_saved_mins(branch))
        if held:
            post_runner = str(post.get("runner") or "").strip().lower()
            if post_runner not in LAUNCH_RUNNERS and not isinstance(given, dict):
                lk = outside_link(pid, url, token)          # CL56: its card's runner gets one link, the post's invite
                if lk.get("link"):
                    return dict(out, ok=False, link_for_ai=lk["link"], error="%s is %s's card: give %s this one link (its post, "
                                "its drop box for files, its result): %s%s" % (pid, post_runner, post_runner, lk["link"],
                                (" (%s)" % lk["warning"]) if lk.get("warning") else ""))
            return dict(out, ok=False, error="%s is taken: %s. If that session ended or its person agrees, "
                        "`kit.py launch %s --take`" % (pid, held, pid))
    cons = _memory.consumers(post.get("consumers"))
    if cons:     # CL32 / R5 / R4: consumer note follows PLATFORM_RULES['real_project_run']
        rp_who = _platform_mod.real_project_mode(pl)
        if rp_who == "orchestrator":
            # CL38: a launched web session's classifier refuses add_repo unless the owner types it; parts never attach.
            text += never_attach_text(cons)
        out["consumers"] = [c["github"] or c["name"] for c in cons]
        out["real_project_run"] = rp_who
    mark = os.path.join(K("ROOT"), ".kit", "run", "launch", pid + ".json")
    marked = os.path.isfile(mark)
    if session_id:                                   # the second half of a web launch: create_session answered
        sess = session_id
        _artifact.launch_mark(pid, None)
    else:
        lp = _checkout._launch_posts(post)
        if not isinstance(given, dict) and not os.environ.get("KIT_ATTACHED_CLONE"):
            # CL54: the prompt is generated from the post as it is now and committed (a new commit when the post changed)
            sync = _steps.sync_step_prompt(pid, post, cli=cli)
            if sync.get("error"):
                return dict(out, ok=False, error=sync["error"])
            out["prompt_sync"] = sync
        why = _checkout._prompt_problem(rel) or _index.circle_gate(lp, pid, post, os.path.join(K("ROOT"), rel))
        if why:
            return dict(out, ok=False, error=why)
        # R6: launched from the top of the queue; out of order only with the reason recorded
        if not (post.get("launched_at") or take or cont):
            _board_facts.follow_facts({k: v for k, v in lp.items() if k != pid}, _board_facts._alive_for(cli))    # BT1: the queue reads the facts
        late = None if (post.get("launched_at") or take or cont) else _queue_order.order_problem(dict(lp, **{pid: post}), pid)
        if late and not anyway:
            return dict(out, ok=False, error="out of order: %s. (Launch it anyway: `kit.py launch %s --anyway \"<why>\"`, "
                                             "recorded on its post.)" % (late, pid), queue=True)
        if late:
            out["out_of_order"] = late
        if mode == "create_session":
            if _common.git("rev-parse", "--verify", "--quiet", "refs/remotes/origin/" + base, cwd=K("ROOT")).returncode != 0 and base != "HEAD":
                out["warning"] = "branch %s is not pushed: push it first, the new session clones it from GitHub" % base
            trunk = str(_posts._kit_config().get("main_branch") or "main")
            src = start_ref(base, branch, trunk, _common.git("rev-parse", "--verify", "--quiet", "refs/remotes/origin/" + trunk,
                                                              cwd=K("ROOT")).returncode == 0)
            if src != base:
                out["prompt_unpushed"] = {"reason": "launched from %s, not the trunk: the session starts from %s and its "
                                                    "`kit.py start` makes the prompt from its post" % (base, trunk)}
                out.pop("warning", None)                   # the launcher's branch is not what the session clones
            if cont and _common.git("rev-parse", "--verify", "--quiet", "refs/remotes/origin/" + branch, cwd=K("ROOT")).returncode == 0:
                src = branch                           # CL17: the new session clones the part's own branch, its work
            pc = (out.get("prompt_sync") or {}).get("commit")
            if pc and base != "HEAD" and not (src == trunk != base):   # RS1: from the trunk, the prompt comes from the post
                # CL54: the new session clones `src` from GitHub: the prompt commit goes there first; a continuation
                # from the part's own branch gets it in its start message. CA5: never on the trunk: on the step's branch
                if src == base and base == str(_posts._kit_config().get("main_branch") or "main"):
                    src = branch
                    pr = _common.git("push", "-q", "origin", "HEAD:refs/heads/%s" % branch, timeout=180, cwd=K("ROOT"))
                else:
                    # signal: git's own exit decides; the timeout only stops a push that hangs
                    pr = _common.git("push", "-q", "origin", "HEAD:refs/heads/%s" % base, timeout=180, cwd=K("ROOT")) if src == base else None
                if pr is None or pr.returncode != 0:      # the part's `kit.py start` makes the prompt from its post
                    out["prompt_unpushed"] = {"reason": ((pr.stderr or pr.stdout).strip()[:300] or "push refused") if pr is not None
                                              else "the session continues from branch %s, which lacks the regenerated prompt" % branch}
                else:
                    out.pop("warning", None)
                left = prompt_off_trunk(pc, branch, held=True)     # pushed to its branch, or riding in its start message
                if left:
                    out["prompt_on_trunk"] = left
            too_long = prompt_problem(text)              # LC1: never print a call the guard refuses
            if too_long:
                return dict(out, ok=False, error="%s %s" % (pid, too_long))
            out["create_session"] = {"title":("%s %s" % (part, str(post.get("title") or "")[:60])).strip(),
                                     "source_url": _checkout._github_url(), "source_revision": src, "outcome_branch": branch,
                                     "prompt": text}
            sess = "pending: create_session (%s)" % name
            # never from a test: a suite that launches with web=True created real cloud sessions waiting on the
            # owner (2026-12-10); the launch only starts one from the command line, never under unittest or the runner
            if not session_id and _board_git._rule("cloud_start", pl) == "cli_pty" and not _in_tests():
                sid, why = cloud_start(out["create_session"])     # D13: this CLI starts it itself
                if why:
                    return dict(out, ok=False, error=why)
                sess = session_id = sid
                out["cloud_session"] = "https://claude.ai/code/" + sid
                out.pop("create_session", None)
            _artifact.launch_mark(pid, text)                     # CL30: the orchestrator guard lets this create_session out
        elif mode == "invoke_subagent":
            if not shutil.which("agy"):                # CL26 / R7: never an OSError on an absent binary
                return dict(out, ok=False, error=(_goal_audit.NO_RUNTIME.replace("neither `claude` nor `agy`", "no `agy`") +
                            "; an agy orchestrator starts a part with: %s" % _steps._launch_line(part, rel, model, cli="agy")))
            if gate and _platform_mod.device_cap_gate(pl) and _steps._device() is not None:
                try:
                    ok, why = _steps._device().gate(_steps._device().survey())
                except Exception:
                    ok, why = True, ""
                if not ok:
                    return dict(out, ok=False, error="device cap: " + why)
            bstatus, why = _checkout._prepare_agy_branch(branch, base, reset=reset, take=take or cont)
            if why:
                return dict(out, ok=False, error=why)
            out["branch_status"] = bstatus
            left = prompt_off_trunk((out.get("prompt_sync") or {}).get("commit"), branch)     # CA5
            if left:
                out["prompt_on_trunk"] = left
            k = c.get("kit") or {}
            agy_model = str(model or ((k.get("roles") or {}).get("part") or {}).get("model") or "inherit")
            out["invoke_subagent"] = ('invoke_subagent(TypeName="self", Role="Part: %s", Model="%s", Workspace="share", '
                                      'Prompt="%s")') % (part, agy_model, text)
            sess = "pending: invoke_subagent (%s)" % name
        elif mode == "claude_bg":
            if not shutil.which("claude"):             # CL26 / R5: never an OSError on an absent binary
                return dict(out, ok=False, error=(_goal_audit.NO_RUNTIME.replace("neither `claude` nor `agy`", "no `claude`") +
                            "; an agy orchestrator starts a part with: %s" % _steps._launch_line(part, rel, model, cli="agy")))
            if gate and _platform_mod.device_cap_gate(pl) and _steps._device() is not None:
                try:
                    ok, why = _steps._device().gate(_steps._device().survey())
                except Exception:
                    ok, why = True, ""
                if not ok:
                    return dict(out, ok=False, error="device cap: " + why)
            fresh = not _checkout._worktree_for(branch) and _common.git(
                "rev-parse", "--verify", "--quiet", "refs/heads/" + branch, cwd=K("ROOT")).returncode != 0
            wt, why = _continue_worktree(branch, base) if cont and not reset else _checkout._make_worktree(branch, base, reset=reset)
            if why:
                return dict(out, ok=False, error=why)
            out["worktree"] = wt
            left = prompt_off_trunk((out.get("prompt_sync") or {}).get("commit"), branch, wt=wt)     # CA5
            if left:
                out["prompt_on_trunk"] = left
            # CL50: the worktree records its step before the session starts: `claude --bg` can run the work in a warm
            # process made for an earlier launch, whose KIT_POST is that launch's; the hooks read this file first
            _guide._write_step(wt, pid)
            k = c.get("kit") or {}
            m = str(model or ((k.get("claude_cli_roles") or {}).get("part") or {}).get("model") or "inherit")
            cmd = ["claude", "--bg", "-n", name, "--permission-mode", _steps.permission_mode(k)]
            if m != "inherit":
                cmd += ["--model", m]
            cmd.append(text)
            try:
                # its own task list, named after its step (the orchestrator's is in this environment): a session that
                # replaces it on this computer opens the same one
                r = subprocess.run(cmd, cwd=wt, capture_output=True, text=True, timeout=120,
                                   env=dict(os.environ, KIT_ROLE="part", KIT_POST=pid, CLAUDE_CODE_TASK_LIST_ID=_steps.part_list(pid)))
            except (OSError, subprocess.SubprocessError) as e:
                return dict(out, ok=False, error="could not start claude: %s" % e)
            if r.returncode != 0:
                undone = ""
                if fresh:                              # CA5: a failed start leaves no worktree or branch it made
                    gone = _common.git("worktree", "remove", "--force", wt, cwd=K("ROOT")).returncode == 0 and \
                        _common.git("branch", "-D", branch, cwd=K("ROOT")).returncode == 0
                    undone = " (its new worktree and branch %s %s)" % (branch, "removed" if gone else "could not be removed: remove them by hand")
                return dict(out, ok=False, error="claude --bg failed: %s%s" % ((r.stderr or r.stdout).strip()[:300], undone))
            sess = name
        else:
            return dict(out, ok=False, error=(_goal_audit.NO_RUNTIME.replace("neither `claude` nor `agy`", "no `claude`") +
                        "; an agy orchestrator starts a part with: %s" % _steps._launch_line(part, rel, model, cli="agy")))
    now = _steps._now_z()
    fields = {"status": "in progress", "session_id": sess, "branch": branch, "working_by": me, "updated_at": now}
    if runner:
        fields["runner"] = runner
    if take and not session_id:                       # CL63: a takeover sets the step's runner and says whose it was
        fields["taken"] = {"from": str(post.get("runner") or ""), "session": str(post.get("session_id") or ""),
                           "by": runner or "", "at": now}
        out["taken_from"] = fields["taken"]["from"]
    if out.get("out_of_order"):
        fields["launched_out_of_order"] = {"why": str(anyway), "was": out["out_of_order"], "at": now}
        out["launched_out_of_order"] = fields["launched_out_of_order"]
    owner = _sessions.orchestrator_here()       # CL49: the part reports to this session, on this device, unless another claims it
    if owner:
        fields.update(owner)
        out["orchestrator"] = owner
    else:
        out["warning_owner"] = "no session id here (kit.py whoami): the post names no owner; the part reports to `_orchestrator`"
    had = str(post.get("session_id") or "")
    if session_id and not take and had and had != session_id and not had.startswith("pending") and not marked:
        out["warning"] = "%s already named session %s: if it still runs, two are on this step; stop one" % (pid, had)
    if not session_id or not post.get("launched_at"):
        fields["launched_at"] = now
    if cont:
        fields["relaunched"] = {"at": now, "from": str(post.get("session_id") or ""), "n": int((post.get("relaunched") or {}).get("n") or 0) + 1
                                if isinstance(post.get("relaunched"), dict) else 1}
    out["session_id"] = sess
    if recorded:
        out["recorded"] = True                 # LN1: launch_text says it in one line, nothing to make
    if isinstance(given, dict):
        return dict(out, trains=False)
    if owner and post.get("orchestrator_unreached"):
        fields["orchestrator_unreached"] = None      # a fresh launch is reached by its launcher
    _checkout._local_update(url, token, "posts", pid, fields)
    tr = _checkout._local_update(url, token, "posts", "_trains", lambda t: _checkout._trains_mark(t, pid, dict(post, **fields), sess, rel))
    out["session_id"] = sess
    out["trains"] = tr is not None
    if lg_head is not None:                    # LG4: counted once the launch is written, never a launch that failed before
        _lg.launch_refusal(K("ROOT"), pid, head=lg_head)
    if _board_git.artifact_here():                        # CL51: on a computer, launch sends nothing to the Artifact
        if recorded:                           # LN1: the hook after create_session: the local copy and git, nothing to make
            out["git_copy"] = launch_git_copy(wait=False)
            return out
        if str(sess).startswith("pending: create_session"):
            # LN1: no write of the orchestrator's: the post goes to git now, before create_session, so the part's
            # container starts from it and its own turn-1 write carries it to the board
            out["git_copy"] = launch_git_copy(wait=True)
            out["post_deferred"] = "the part's own first write carries the post to the board"
            return out
        try:                                   # CL91: the post's own pinned write (CL67: the Trains card is the kit-cards rebuild's)
            out["post_calls"] = _artifact.artifact_post(pid, url=url, token=token)[0]
        except Exception as e:  # the local copy has it; `kit.py artifact post <id>` carries it later
            out["push_error"] = str(e)
    return out


def launch_git_copy(wait=True):
    """LN1: the board's git copy (board-mirror) follows the launch: `web_takeover.py save`, waited for before
    create_session (the part's container is seeded from it), in the background after it. A short word, never raises."""
    ok, why = _board_git.mirror_push_allowed()
    tool = os.path.join(K("ROOT"), ".kit", "web_takeover.py")
    if not ok or not os.path.isfile(tool) or os.environ.get("KIT_LAUNCH_NO_GIT"):
        return "not sent (%s)" % (why or ("no %s" % os.path.relpath(tool, K("ROOT")) if not os.path.isfile(tool) else "KIT_LAUNCH_NO_GIT"))
    cmd = [sys.executable, "-I", tool, "save"]
    try:
        if not wait:
            subprocess.Popen(cmd, cwd=K("ROOT"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
            return "sent in the background"
        # signal: the exit decides; the timeout only stops a hung push (git save of the board, 3.6 s measured 2026-12-05)
        r = subprocess.run(cmd, cwd=K("ROOT"), capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as e:
        return "not sent (%s)" % str(e)[:160]
    return "sent" if r.returncode == 0 else "not sent (%s)" % ((r.stderr or r.stdout).strip()[-200:] or "save failed")


def launch_text(r):
    if not r.get("ok"):
        return "Not launched: %s\n" % r.get("error")
    if r.get("recorded"):
        return "%s: session %s recorded on post %s (git copy %s). Nothing else to do: the part sends its post at its turn 1.\n" % (
            r["part"], r["session_id"], r["post"], r.get("git_copy") or "unchanged")
    runner_note = (", runner %s" % r["runner"]) if r.get("runner") else ""
    lines = ["%s launched: post %s in progress, session %s, branch %s%s%s." % (
        r["part"], r["post"], r["session_id"], r["branch"], runner_note,
        "" if r.get("trains") else " (no Trains card here to mark)")]
    if r.get("attached"):
        lines.append("It is a step of board %s: launched from its clone %s (no seeded board, no board-mirror push there)."
                     % (r["attached"]["id"], r["attached"]["clone"]))
    if r.get("consumers"):
        rp_who = r.get("real_project_run") or _platform_mod.real_project_mode()
        if rp_who == "orchestrator":
            lines.append("Its session tests on: %s; it never attaches them: their real-project run is yours (CL38)." % ", ".join(r["consumers"]))
        elif rp_who == "part":
            lines.append("Its session tests on: %s; the part runs its real-project check in a scratch local clone or read-only (never push) before Done." % ", ".join(r["consumers"]))
        else:
            lines.append("Its session tests on: %s; dry run in a local clone (never push) goes in `real_project`." % ", ".join(r["consumers"]))
    if r.get("redo_now"):                            # LS2: a step relaunched again: its cause's count and remedy, now
        lines.append(r["redo_now"])
    if r.get("loop"):
        lines.append("LOOP (relaunch): %s. Decide before launching it again (wait, rebase after another lands, hand to the "
                     "owner, fix the kit): `python3 -I .kit/kit.py loop %s --decide <what> --note \"...\"`." % (r["loop"]["why"], r["post"]))
    if r.get("worktree"):
        lines.append("claude --bg runs in %s (made from the current branch)." % r["worktree"])
    if r.get("warning"):
        lines.append("Warning: " + r["warning"])
    if r.get("prompt_unpushed"):
        lines.append("The prompt could not be pushed (%s): the part's `kit.py start` makes it from its post."
                     % r["prompt_unpushed"]["reason"][:160])
    if r.get("invoke_subagent"):
        lines.append("Now start it: %s" % r["invoke_subagent"])
    if r.get("cloud_session"):
        lines.append("Started in the cloud: %s (recorded on the post)." % r["cloud_session"])
    if r.get("create_session"):
        if r.get("post_deferred"):             # LN1: the hook after create_session records its id: that call is the last
            lines.append("Now start it, the launch's last call: the claude-code-remote `create_session` tool with %s. The hook "
                         "records the session it returns on the post; the part's first write carries the post to the board "
                         "(git copy %s)." % (json.dumps(r["create_session"], ensure_ascii=False), r.get("git_copy") or "-"))
        else:
            lines.append("Now start it: the claude-code-remote `create_session` tool with %s; then "
                         "`python3 -I .kit/kit.py launch %s --session-id <the session_id it returned>`."
                         % (json.dumps(r["create_session"], ensure_ascii=False), r["post"]))
    if r.get("artifact_write"):
        lines.append("Then the post on the Artifact: %s." % _board_store.printed(r["artifact_write"]))
    if r.get("post_deferred") and not r.get("create_session"):
        lines.append("The board: " + r["post_deferred"] + ".")
    if r.get("post_calls"):
        lines.append(r["post_calls"].rstrip())
    if r.get("push_error"):
        lines.append("The Artifact write was not built (%s): `python3 -I .kit/kit.py artifact post %s` later." % (
            r["push_error"], r.get("post")))
    return "\n".join(lines) + "\n"


# SW1 / P1.5a: single source of truth moved to kitcore/review.py (install.py reads kitcore/review.py).
REVIEW_AUTO_DEFAULT = _review.REVIEW_AUTO_DEFAULT
REVIEW_MODES = _review.REVIEW_MODES
# SW1: every mode a .kit/config.json switch may take; tests/test_sw1_switches.py has a probe for each, so a mode added
# here without the branch it selects being reached fails the suites.
CONFIG_MODES = {
    "review.auto": REVIEW_MODES,
    "land": ("after_review", "at_done"),
}


def review_mode(cfg=None):
    """P1.5a: delegated to kitcore.review.review_mode."""
    return _review.review_mode(cfg)


def needs_review(p, cfg=None):
    """P1.5a: delegated to kitcore.review.needs_review."""
    return _review.needs_review(p, cfg)


def _step_needs_review(p, cfg=None):
    return needs_review(p, cfg)


def lands_after_review():
    """P1.5a: delegated to kitcore.review.lands_after_review."""
    return _review.lands_after_review()


def landing_steps(posts, git=True):
    """P3.1a: kitcore.landing.landing_steps."""
    return _guide._landing_mod().landing_steps(posts, git=git)


def _git_ok(*a):
    return _common.git(*a, cwd=K("ROOT")).returncode == 0


def _trunk_ref():
    t = _common.trunk()
    return ("origin/" + t) if _git_ok("rev-parse", "-q", "--verify", "refs/remotes/origin/" + t) else t


def reviewed_commit(pid, p, seen=""):
    """P1.5a: delegated to kitcore.review.reviewed_commit."""
    return _review.reviewed_commit(pid, p, seen=seen)


def _epoch(ts):
    """An ISO time (Z or an offset) as Unix seconds, or None."""
    try:
        return int(datetime.fromisoformat(str(ts or "").strip().replace("Z", "+00:00")).timestamp())
    except (TypeError, ValueError):
        return None


