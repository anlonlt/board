"""kitcore.checkout: a session starts on the newest code (CL53): the fresh checkout, worktrees, attached repos, a launch
in a clone, a step's prompt (P3.4b: a piece of kit.py made a real module; names of kit.py and its pieces are read through
landing.K(), so a test's patch of kit.<name> is seen)."""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
import urllib.parse
import urllib.error
from kitcore import board_store as _board_store
from kitcore import common as _common
from kitcore.landing import K
from kitcore import memory as _memory
from kitcore import resume_cmd as _resume_cmd
from kitcore import config_sync as _config_sync
from kitcore import artifact as _artifact
from kitcore import index as _index
from kitcore import board_git as _board_git
from kitcore import platform as _platform_mod
from kitcore import posts as _posts
from kitcore import steps as _steps


# ---------------------------------------------------------------- launch (CL13): a launched part is always on the board
# ---------------------------------------------------------------- CL53: a session starts on the newest code from GitHub
# measured: ~/harmonize sat 2 days on a merged branch while its trunk moved (2026-11-22 to 11-24, git on harmonize)
STALE_BRANCH_DAYS = 2      # ~/harmonize sat two days on a merged branch while its trunk moved (11-22 to 11-24)


def checkout_fresh(root=None, trunk=None, fetch=True, move=True, days=None, now=None):
    """Fetch origin; say in one line when this checkout is behind its trunk, or on a stale branch; move it forward by
    itself only when that loses nothing: clean, on the trunk itself, with no commit of its own (CR-cl53). Returns
    (lines, blocked): `blocked` is True when it stays behind and the session has something to do first."""
    root = root or K("ROOT")
    k = _posts._kit_config().get("kit") or {}
    trunk = trunk or str(k.get("main_branch") or "main")
    days = STALE_BRANCH_DAYS if days is None else days
    now = now or time.time()

    def g(*a, **kw):
        try:
            # signal: git's own exit decides; the timeout only stops a git call that hangs on the network
            r = _common.git(*a, cwd=root, timeout=kw.get("timeout", 30))
            return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()
        except (OSError, subprocess.SubprocessError) as e:
            return 1, "", str(e)

    if g("rev-parse", "--is-inside-work-tree")[1] != "true" or g("remote", "get-url", "origin")[0]:
        return [], False
    up = "refs/remotes/origin/" + trunk
    if fetch:
        rc, _, err = g("fetch", "-q", "--no-tags", "origin", "+refs/heads/%s:%s" % (trunk, up), timeout=25)
        if rc:
            return ["CHECKOUT: could not fetch origin (%s): this checkout may be on old code." % (err.splitlines() or ["?"])[-1][:160]], False
    if g("rev-parse", "-q", "--verify", up)[0]:
        return [], False
    branch = g("symbolic-ref", "-q", "--short", "HEAD")[1]
    behind = int(g("rev-list", "--count", "HEAD.." + up)[1] or 0)
    own = int(g("rev-list", "--count", up + "..HEAD")[1] or 0)
    if not behind:
        return [], False
    newest = g("log", "-1", "--format=%h %cs %s", up)[1][:90]
    what = "%d newer commit%s on origin/%s (newest %s)" % (behind, "" if behind == 1 else "s", trunk, newest)
    dirty = bool(g("status", "--porcelain", "--untracked-files=no")[1]) or any(
        os.path.exists(os.path.join(g("rev-parse", "--absolute-git-dir")[1] or os.path.join(root, ".git"), f)) for f in ("MERGE_HEAD", "REBASE_HEAD", "rebase-merge", "rebase-apply"))
    here = "branch %s" % branch if branch else "a detached HEAD"
    if not own:                                   # the trunk itself, or a branch merged into it: nothing of its own
        if dirty:
            return ["CHECKOUT: %s is behind: %s. Not moved: it has uncommitted changes; commit or stash them, then "
                    "`git checkout %s && git merge --ff-only origin/%s`." % (here, what, trunk, trunk)], True
        if branch != trunk:
            # CR-cl53: no commit of its own is not "merged": a part's new worktree branch or a review's detached HEAD
            # looks the same, and switching it would put its work on the trunk. Only the trunk moves by itself.
            return ["CHECKOUT: %s is behind: %s; it has no commit of its own: `git checkout %s && git merge --ff-only "
                    "origin/%s` if it is done (not switched: it may be a new branch)." % (here, what, trunk, trunk)], False
        if not move or "/.claude/worktrees/" in os.path.abspath(root).replace(os.sep, "/") + "/":
            return ["CHECKOUT: %s is behind: %s." % (here, what)], True
        rc, _, err = g("merge", "-q", "--ff-only", up)
        if rc:
            return ["CHECKOUT: %s is behind (%s) and could not be moved (`git merge --ff-only origin/%s`: %s): do it by "
                    "hand." % (here, what, trunk, (err.splitlines() or ["?"])[-1][:160])], True
        return ["CHECKOUT: moved %s forward: %s." % (trunk, what)], False
    last = int(g("log", "-1", "--format=%ct", "HEAD")[1] or now)
    trunk_last = int(g("log", "-1", "--format=%ct", up)[1] or 0)
    age = int((now - last) // 86400)
    if branch == trunk:
        return ["CHECKOUT: %s has %d commit%s of its own not on origin, and is behind: %s. Not moved: `git pull --no-rebase`, "
                "then push." % (trunk, own, "" if own == 1 else "s", what)], True
    if age >= days and trunk_last > last:
        return ["CHECKOUT: %s is stale: no commit for %d days while %s moved: %s. Not moved (%d commit%s of its own%s): merge "
                "the trunk (`git merge --no-edit origin/%s`) or finish it, before you work here." % (
                    here, age, trunk, what, own, "" if own == 1 else "s", ", uncommitted changes" if dirty else "", trunk)], True
    return ["CHECKOUT: %s is behind its trunk: %s; its %d commit%s are its own: merge `origin/%s` before you build on what "
            "changed there." % (here, what, own, "" if own == 1 else "s", trunk)], False


def checkout_fresh_once(session=None, root=None, now=None):
    """Once a session (the SessionStart hook or its first resume, whichever comes first): fetch and move. Later calls
    look again without fetching and repeat only a line that still asks something. A web clone is fresh: nothing."""
    if not (not _platform_mod.has("host", "cloud_vm")) or str(os.environ.get("KIT_REMOTE") or os.environ.get("AGY_REMOTE") or "").lower() in ("1", "true", "yes"):
        return [], False
    root = root or K("ROOT")
    now = now or time.time()
    sid = re.sub(r"[^A-Za-z0-9._-]", "_", str(session or os.environ.get("CLAUDE_CODE_SESSION_ID")
                                                  or os.environ.get("KIT_SESSION_ID") or ""))
    d = os.path.join(root, ".kit", "run", "fresh")
    mark = os.path.join(d, (sid or "_nosession") + ".done")
    try:
        first = not os.path.exists(mark) or (not sid and now - os.path.getmtime(mark) > 600)
    except OSError:
        first = True
    if not first:
        lines, blocked = checkout_fresh(root=root, fetch=False, move=False, now=now)
        return (lines, blocked) if blocked else ([], False)
    lines, blocked = checkout_fresh(root=root, now=now)
    try:
        os.makedirs(d, exist_ok=True)
        with open(mark, "w", encoding="utf-8") as fh:
            fh.write("\n".join(lines) + "\n")
    except OSError:
        pass
    return lines, blocked


def checkout_look(session=None, root=None, now=None):
    """P3.2c: what `resume` says about this checkout, reading only: no fetch, no move, no mark. Against the origin ref
    this clone already has; when this session has not fetched yet (`kit.py start` or SessionStart's `fresh` do), one
    line says so and names the command."""
    if not (not _platform_mod.has("host", "cloud_vm")) or str(os.environ.get("KIT_REMOTE") or os.environ.get("AGY_REMOTE") or "").lower() in ("1", "true", "yes"):
        return []
    root = root or K("ROOT")
    sid = re.sub(r"[^A-Za-z0-9._-]", "_", str(session or os.environ.get("CLAUDE_CODE_SESSION_ID")
                                                  or os.environ.get("KIT_SESSION_ID") or ""))
    mark = os.path.join(root, ".kit", "run", "fresh", (sid or "_nosession") + ".done")
    lines, _ = checkout_fresh(root=root, fetch=False, move=False, now=now)
    if not os.path.exists(mark):
        lines = ["CHECKOUT: this session has not fetched origin yet, so what follows may be old: `python3 -I .kit/kit.py "
                 "start` fetches and moves this checkout forward."] + lines
    return lines


# signal: the call's own exit decides; the timeout only stops a call that hangs on the network
def _trains_mark(trains, pid, post, session, prompt_rel):
    """The Trains card's rows with this part running (its row made under its train's root when missing)."""
    rows = [dict(r) for r in (trains.get("rows") or []) if isinstance(r, dict)]
    by = {str(r.get("part")): r for r in rows}
    part = str(post.get("part") or pid)
    root = "P-" + _steps._norm_train(post.get("train") or "") if str(post.get("train") or "").strip() else ""
    if root and root not in by:
        by[root] = {"part": root, "parent": "", "also": [], "children": [], "post": "", "prompt": "", "session": "",
                    "state": "idle", "store": []}
        rows.append(by[root])
    row = by.get(part)
    if row is None:
        row = {"part": part, "parent": root, "also": [], "children": [], "post": pid, "prompt": "", "session": "",
               "state": "idle", "store": []}
        rows.append(row)
        by[part] = row
    row.update({"post": pid, "session": session, "state": "running", "prompt": prompt_rel or row.get("prompt") or ""})
    if post.get("runner"):
        row["runner"] = post["runner"]
    par = by.get(str(row.get("parent") or ""))
    if par is not None:
        par["children"] = list(par.get("children") or [])
        if part not in par["children"]:
            par["children"].append(part)
        if par.get("state") not in ("you", "done"):
            par["state"] = "running"                     # a root runs while one of its parts does (kit_cards rule)
    out = dict(trains)
    out["rows"] = rows
    out["updated_at"] = _steps._now_z()
    return out


def _local_update(url, token, coll, did, fields):
    """Merge fields into a document of the local board (pinned to the version read): the copy the scripts use."""
    d = _config_sync._board_request(url, "doc/%s/%s" % (coll, urllib.parse.quote(did, safe="")), token=token)
    if not d.get("exists", True) or not isinstance(d.get("data"), dict):
        return None
    data = dict(d["data"])
    data.update(fields(data) if callable(fields) else fields)
    _config_sync._board_request(url, "db/batch", {"writes": [{"op": "set", "collection": coll, "doc_id": did, "data": data,
                                                 "if_version": d.get("version", 0)}]}, token=token)
    return data


def _prompt_problem(rel):
    if not os.path.isfile(os.path.join(K("ROOT"), rel)):
        return "no prompt %s: write it (kit.py step new writes it) and commit it" % rel
    if _common.git("ls-files", "--error-unmatch", rel, cwd=K("ROOT")).returncode != 0:
        return "the prompt %s is not committed: commit it first (a part starts from git, not from this folder)" % rel
    if _common.git("diff", "--quiet", "HEAD", "--", rel, cwd=K("ROOT")).returncode != 0:
        return "the prompt %s has changes not committed: commit them first" % rel
    return None


def _worktree_for(branch):
    """The worktree path of a branch, from `git worktree list`, or None."""
    r = _common.git("worktree", "list", "--porcelain", cwd=K("ROOT"))
    cur = None
    for line in (r.stdout or "").splitlines():
        if line.startswith("worktree "):
            cur = line[9:]
        elif line.strip() == "branch refs/heads/%s" % branch and cur:
            return cur
    return None


def _make_worktree(branch, base, reset=False):
    """A worktree for the part on `branch`, made from the current branch (which carries .kit, the hooks and the
    prompt; `claude -w` would start from main). An existing one is reset to the current branch only when it is clean
    and holds no commit of its own (or --reset). Returns (path, error)."""
    path = _worktree_for(branch)
    if path:
        if _common.git("status", "--porcelain", cwd=path or K("ROOT")).stdout.strip():
            return None, "worktree %s (branch %s) has uncommitted work: commit or keep it, then launch again" % (path, branch)
        own = _common.git("rev-list", "--count", "%s..%s" % (base, branch), cwd=K("ROOT")).stdout.strip()
        if own not in ("", "0") and not reset:
            return None, ("branch %s has %s commits of its own: continue that part from its branch, or launch with "
                          "--reset to start it again from %s" % (branch, own, base))
        r = _common.git("reset", "-q", "--hard", base, cwd=path or K("ROOT"))
        return (path, None) if r.returncode == 0 else (None, r.stderr.strip())
    path = os.path.join(K("ROOT"), ".claude", "worktrees", branch)
    exists = _common.git("rev-parse", "--verify", "--quiet", "refs/heads/" + branch, cwd=K("ROOT")).returncode == 0
    if exists:
        own = _common.git("rev-list", "--count", "%s..%s" % (base, branch), cwd=K("ROOT")).stdout.strip()
        if own not in ("", "0") and not reset:
            return None, ("branch %s has %s commits of its own: continue that part from its branch, or launch with "
                          "--reset to start it again from %s" % (branch, own, base))
    r = _common.git("worktree", "add", "-q", "-B", branch, path, base, cwd=K("ROOT"))
    return (path, None) if r.returncode == 0 else (None, r.stderr.strip() or "git worktree add failed")


def _prepare_agy_branch(branch, base, reset=False, take=False):
    """R7: prepare or adopt `branch` for an agy subagent (`Workspace=\"share\"`) without switching the orchestrator's
    working tree or locking `branch` in a `.claude/worktrees/` checkout. Returns (status, error)."""
    if _common.git("remote", "get-url", "origin", cwd=K("ROOT")).returncode == 0:
        _common.git("fetch", "-q", "origin", branch, timeout=20, cwd=K("ROOT"))
    has_local = _common.git("rev-parse", "--verify", "--quiet", "refs/heads/" + branch, cwd=K("ROOT")).returncode == 0
    has_remote = _common.git("rev-parse", "--verify", "--quiet", "refs/remotes/origin/" + branch, cwd=K("ROOT")).returncode == 0
    wt = _worktree_for(branch)
    if reset:
        if wt:
            dirty = [ln for ln in _common.git("status", "--porcelain", cwd=wt or K("ROOT")).stdout.splitlines()
                     if not ln[3:].strip().startswith(".kit/run/")]
            if dirty:
                return None, "worktree %s (branch %s) has uncommitted work: commit or keep it, then launch again" % (wt, branch)
            r = _common.git("reset", "-q", "--hard", base, cwd=wt or K("ROOT"))
        else:
            r = _common.git("branch", "-f", branch, base, cwd=K("ROOT"))
        return ("reset", None) if r.returncode == 0 else (None, (r.stderr or r.stdout).strip() or "git branch reset failed")
    if not has_local:
        start = ("origin/" + branch) if has_remote else base
        r = _common.git("branch", branch, start, cwd=K("ROOT"))
        if r.returncode != 0:
            return None, (r.stderr or r.stdout).strip() or "git branch failed"
        return ("adopted_remote" if has_remote else "created"), None
    if has_remote and not wt:
        loc_sha = _common.git("rev-parse", "refs/heads/" + branch, cwd=K("ROOT")).stdout.strip()
        rem_sha = _common.git("rev-parse", "refs/remotes/origin/" + branch, cwd=K("ROOT")).stdout.strip()
        if loc_sha != rem_sha and _common.git("merge-base", "--is-ancestor", "refs/heads/" + branch, "refs/remotes/origin/" + branch, cwd=K("ROOT")).returncode == 0:
            r = _common.git("branch", "-f", branch, "refs/remotes/origin/" + branch, cwd=K("ROOT"))
            if r.returncode != 0:
                return None, (r.stderr or r.stdout).strip() or "git branch fast-forward failed"
            return "adopted_remote", None
    own = _common.git("rev-list", "--count", "%s..%s" % (base, branch), cwd=K("ROOT")).stdout.strip()
    if own in ("", "0") and not wt:
        r = _common.git("branch", "-f", branch, base, cwd=K("ROOT"))
        if r.returncode != 0:
            return None, (r.stderr or r.stdout).strip() or "git branch update failed"
        return "prepared", None
    return "adopted", None


def _github_url():
    c = _posts._kit_config()
    gh = str((c.get("kit") or {}).get("github") or c.get("github") or "")
    if gh:
        return gh if gh.startswith("http") else "https://github.com/%s" % gh
    u = _common.git("remote", "get-url", "origin", cwd=K("ROOT")).stdout.strip()
    m = re.search(r"github\.com[:/]([^/]+/[^/]+?)(?:\.git)?$", u) or re.search(r"/git/([^/]+/[^/]+?)(?:\.git)?$", u)
    return "https://github.com/%s" % m.group(1) if m else u


def _find_attached_post(pid):
    """(board row, post) of a post on an attached board, else (None, None) (CL32: O53's launch from Harmonize found no
    post for a step under repos/board/posts)."""
    try:
        shown, _ = _index._attached_boards()
    except Exception:
        shown = []
    for rid in sorted(os.path.basename(d) for d in glob.glob(os.path.join(_board_git._art_dir(), "in", "repos", "*"))):
        f = os.path.join(_board_git._art_dir(), "in", "repos", rid, "posts", pid + ".json")   # the pulled Artifact copy itself
        doc = _board_git._read_json(f)
        if isinstance(doc, dict) and isinstance(doc.get("data"), dict) and "id" in doc:
            doc = doc["data"]
        if isinstance(doc, dict) and _index._repo_id(rid) not in {_index._repo_id(_posts._kit_config().get("project") or "")}:
            b = next((x for x in shown if x["id"] == _index._repo_id(rid)), None)
            if b is None:
                row = next((r for r in _index._attached_rows() if r["id"] == _index._repo_id(rid)), {"id": _index._repo_id(rid), "name": rid, "github": ""})
                up = os.path.dirname(K("ROOT"))
                gh = (row.get("github") or "").split("/")[-1]
                clone = next((os.path.abspath(c) for c in (row.get("path"), os.path.join(up, gh) if gh else None,
                              os.path.join(up, rid)) if c and os.path.isdir(os.path.join(c, ".git")) and os.path.abspath(c) != K("ROOT")), None)
                b = dict(row, clone=clone, posts={pid: doc})
            return b, doc
    for b in shown:
        p = (b.get("posts") or {}).get(pid)
        if isinstance(p, dict):
            return b, p
    return None, None


def _prompt_branch(clone, pid, g):
    """CL38: the prompt goes on the clone's trunk when its owner gave the standing permission to push it (no
    `part-<post>` branch left behind, 40 of them on anlonlt/board by CL38); else on `part-<post>` as before. Never
    when the clone's local trunk holds commits origin does not have (checkout -B would drop them)."""
    k = (_board_git._read_json(os.path.join(clone, ".kit", "config.json")) or {}).get("kit") or {}
    trunk = str(k.get("main_branch") or "main")
    if k.get("trunk_push"):
        g("fetch", "-q", "origin", trunk)
        local = g("rev-parse", "--verify", "--quiet", "refs/heads/" + trunk).returncode == 0
        if g("rev-parse", "--verify", "--quiet", "refs/remotes/origin/" + trunk).returncode == 0 and (
                not local or g("merge-base", "--is-ancestor", trunk, "origin/" + trunk).returncode == 0):
            return trunk
    return "part-%s" % _posts._slug(pid, 60)


def _launch_attached(pid, b, post, session_id=None, model=None, web=None, reset=False, cli=None, take=False):
    """Launch a step of an attached board from its own clone (the kit way, no hand step): the prompt this project
    wrote goes on a `part-<post>` branch of that clone (committed, pushed), then that clone's kit.py launch runs with
    the post, no seeded board and no board-mirror push (KIT_ATTACHED_CLONE), and the consuming projects to test on."""
    out = {"ok": False, "post": pid, "board": b["id"], "part": str(post.get("part") or pid)}
    clone = b.get("clone")
    if not clone or not os.path.isfile(os.path.join(clone, ".kit", "kit.py")):
        gh = b.get("github") or "<owner>/%s" % b["id"]
        return dict(out, error="step %s is on board %s, which has no clone here with the kit: `git clone https://github.com/%s "
                    "%s` (read-only is enough, nothing to attach: a launch whose push is refused carries the prompt in its start message, "
                    "CL40), then launch again" % (pid, b["id"], gh, os.path.join(os.path.dirname(K("ROOT")), gh.split("/")[-1])))
    rel = "docs/prompts/%s.md" % pid
    mine = os.path.join(K("ROOT"), rel)

    def g(*a, **kw):
        # signal: git's own exit decides; the timeout only stops a git call that hangs on the network
        return _common.git(*a, cwd=clone, timeout=kw.get("timeout", 120))
    branch = _prompt_branch(clone, pid, g)
    if not session_id:
        has_task = bool(str(post.get("task") or "").strip()) or not os.path.isfile(mine)
        text = _steps._render_step_prompt(pid, post, cli=cli, path=mine if os.path.isfile(mine) else None) if has_task else None
        if text is not None and (not os.path.isfile(mine) or _read_text(mine) != text):   # CL54: from the post as it is now
            os.makedirs(os.path.dirname(mine), exist_ok=True)
            with open(mine, "w", encoding="utf-8") as fh:
                fh.write(text)
        why = _index.circle_gate(b.get("posts") or {}, pid, post, mine if os.path.isfile(mine) else os.path.join(clone, rel))
        if why:
            return dict(out, error=why)
    restore = []      # the branch the clone was on: it goes back there whatever happens
    try:
        return _launch_in_clone(pid, b, post, clone, rel, mine, branch, g, out, restore, session_id, model, web, reset, take, cli=cli)
    finally:
        if restore:
            g("checkout", "-q", restore[0])


# CL40: a push refused for want of access (the session's repository set, GitHub 403, no credentials), not a network fault
_PUSH_DENIED = re.compile(r"authorized repository set|permission to \S+ denied|permission denied|"
                          r"(?:returned error|http|status)\W{0,3}403\b|\b403 forbidden|not authorized|"
                          r"authentication failed|could not read username|access denied|write access", re.I)


def _read_text(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def _inline_prompt(text, rel, body):
    """CL40: the create_session prompt that carries the prompt's full text (the board could not be pushed): the new
    session commits it to `rel` on its branch first, so the step still starts from git."""
    m = re.match(r"Your prompt is (?:%s: .*?do it|printed by `[^`]*`: run it and do it)\.\s*" % re.escape(rel), text)
    rest = text[m.end():].strip() if m else ""
    return ("Your prompt follows; first commit it to %s on your branch (it could not be pushed to the board), then read "
            "it and do it.%s\n\n<prompt path=\"%s\">\n%s\n</prompt>" % (rel, (" " + rest) if rest else "", rel, body.rstrip()))


def _launch_in_clone(pid, b, post, clone, rel, mine, branch, g, out, restore, session_id, model, web, reset, take=False, cli=None):
    inline = None

    def stale():   # CL54: the clone's prompt is missing or differs from the one this post makes now
        there = os.path.join(clone, rel)
        return os.path.isfile(mine) and (not os.path.isfile(there) or _read_text(there) != _read_text(mine))
    if not session_id and (not os.path.isfile(os.path.join(clone, rel)) or stale()):
        if not os.path.isfile(mine):
            return dict(out, error="no prompt %s here or in %s: plan the step first (`kit.py step new --board %s`)" % (rel, clone, b["id"]))
        dirty = g("status", "--porcelain", "--untracked-files=no").stdout.strip()
        if dirty:     # O53: never switch a checkout that holds someone's work
            return dict(out, error="the clone %s has uncommitted changes (%s): commit or stash them there, then launch "
                        "again; the launch puts the prompt on its own branch and comes back" % (clone, dirty.splitlines()[0][:80]))
        orig = g("symbolic-ref", "-q", "--short", "HEAD").stdout.strip() or g("rev-parse", "HEAD").stdout.strip()
        g("fetch", "-q", "origin")
        trunk = next((r for r in ("origin/main", "origin/master") if g("rev-parse", "--verify", "--quiet", r).returncode == 0), "HEAD")
        has = g("rev-parse", "--verify", "--quiet", "refs/remotes/origin/" + branch).returncode == 0
        r = g("checkout", "-B", branch, ("origin/" + branch) if has else trunk)
        restore.append(orig)
        if r.returncode != 0:
            return dict(out, error="could not check out %s in %s: %s" % (branch, clone, (r.stderr or r.stdout).strip()[:300]))
        made = stale()
        if made:
            os.makedirs(os.path.dirname(os.path.join(clone, rel)), exist_ok=True)
            shutil.copyfile(mine, os.path.join(clone, rel))
            g("add", rel)
            r = g("commit", "-q", "-m", "prompt(%s): generated from post %s" % (out["part"], pid))
            if r.returncode != 0:
                return dict(out, error="could not commit the prompt in %s: %s" % (clone, (r.stderr or r.stdout).strip()[:300]))
        r = g("push", "-q", "-u", "origin", branch, timeout=180)
        if r.returncode != 0:
            why = (r.stderr or r.stdout).strip()
            if not _PUSH_DENIED.search(why):
                if made:          # O57: a failed push never leaves the clone's branch ahead of origin
                    g("reset", "-q", "--hard", "HEAD~1")
                return dict(out, error="could not push %s of %s (the new session clones it): %s" % (
                    branch, b.get("github") or clone, why[:300]))
            # CL40: a read-only clone (a public board, no push access): the prompt rides in the start message
            inline = {"denied": why[:300], "made": made, "text": _read_text(mine),
                      # O57: the session starts from origin/<branch> when it exists (it may hold earlier work), else the trunk
                      "trunk": branch if has else (trunk.split("/", 1)[-1] if trunk.startswith("origin/") else "main")}
    pf = os.path.join(clone, ".kit", "run", "launch-post-%s.json" % _posts._slug(pid, 60))
    os.makedirs(os.path.dirname(pf), exist_ok=True)
    me = _github_url().replace("https://github.com/", "")
    _config_sync.write_doc(pf, dict(post, consumers=[c.get("github") or c.get("name") for c in _memory.consumers(post.get("consumers"))] +
                       ([me] if me and "/" in me and me not in (post.get("consumers") or []) else [])))
    cmd = [sys.executable, "-I", os.path.join(clone, ".kit", "kit.py"), "launch", pid, "--json", "--post-file", pf]
    if session_id:
        cmd += ["--session-id", session_id]
    if model:
        cmd += ["--model", model]
    if reset:
        cmd.append("--reset")
    if take:
        cmd.append("--take")
    if cli:
        cmd += ["--cli", cli]
    if web is True:
        cmd.append("--web")
    elif web is False:
        cmd.append("--cli-run")
    env = dict(os.environ, KIT_ATTACHED_CLONE="1", KIT_HOST_ROOT=K("ROOT"))
    for k in ("KIT_BOARD_URL", "KIT_BOARD_TOKEN", "KIT_BOARD_REPO"):
        env.pop(k, None)               # the clone's own local copy, never this project's board
    try:
        r = subprocess.run(cmd, cwd=clone, capture_output=True, text=True, timeout=600, env=env)
    except (OSError, subprocess.SubprocessError) as e:
        return dict(out, error="the launch in %s did not run: %s" % (clone, e))
    finally:
        if inline and inline["made"]:   # the prompt commit could not leave this clone: never keep it on a branch origin lacks
            g("reset", "-q", "--hard", "HEAD~1")
    try:
        res = json.loads(r.stdout[r.stdout.index("{"):])
    except ValueError:
        return dict(out, error="the launch in %s answered no result: %s" % (clone, (r.stderr or r.stdout).strip()[-400:]))
    res["attached"] = {"id": b["id"], "clone": clone}
    for k in ("batches", "need_pin", "push_error", "board", "dropped", "files"):
        res.pop(k, None)              # the clone's own copy was never loaded: its push text would only mislead
    if not res.get("ok"):
        return res
    if inline:
        res["prompt_inline"] = {"reason": inline["denied"]}
        res.pop("warning", None)      # "branch not pushed": expected, the session starts from the trunk
        cs = res.get("create_session")
        if isinstance(cs, dict):
            cs["source_revision"] = inline["trunk"]
            cs["prompt"] = _inline_prompt(cs.get("prompt") or "", rel, inline["text"])
            _artifact.launch_mark(pid, cs["prompt"], inline=rel)      # the orchestrator guard lets out this very text and no other
    # the post on the Artifact (repos/<id>/posts) and this copy of it: one board update, pinned to the version
    # the last pull saw, so the board shows the launch (the orchestrator guard lets this file through)
    fields = {"status": "in progress", "session_id": res.get("session_id"), "branch": res.get("branch"),
              "updated_at": _steps._now_z()}
    if res.get("runner"):
        fields["runner"] = res["runner"]
    if not post.get("launched_at"):
        fields["launched_at"] = fields["updated_at"]
    pulled = _board_git._read_json(os.path.join(_board_git._art_dir(), "in", "repos", b["id"], "posts", pid + ".json")) or {}
    fp = os.path.join(os.path.abspath(_board_git._art_dir()), "out", "repos", b["id"], "posts", pid + ".json")
    os.makedirs(os.path.dirname(fp), exist_ok=True)
    _config_sync.write_doc(fp, fields)
    w = {"action": "update", "url": _board_git.artifact_url() or "<the Artifact's url>", "collection": _board_store.repo_collection(b["id"]),
         "doc_id": pid, "file_path": fp}
    if isinstance(pulled.get("version"), int):
        w["if_version"] = pulled["version"]
    res["artifact_write"] = w
    try:
        url, token = _board_git.local_board_url(), _config_sync._resolve_board_token(None)
        cur = _config_sync._board_request(url, "doc/posts/%s?repo=%s" % (urllib.parse.quote(pid, safe=""), urllib.parse.quote(b["id"])), token=token)
        if cur.get("exists"):
            _config_sync._board_request(url, "doc/posts/%s?repo=%s" % (urllib.parse.quote(pid, safe=""), urllib.parse.quote(b["id"])),
                           {"data": dict(cur["data"], **fields)}, token=token, method="PUT")
    except Exception:
        pass
    return res


def _launch_posts(post):
    """The posts the circle check reads: the board's copy here (none: nothing to show, the launch goes on)."""
    try:
        return _steps._all_posts()
    except Exception:
        return {}


def branch_hint(p, pid, session=None):
    """P3.2b: resume only reads: what `_take_branch` would say of the step's branch, without taking it, and the one
    command (`kit.py start`) that takes it."""
    br = str(p.get("branch") or "")
    if not br:
        return []
    refs = [x for x in ("origin/" + br, br) if _common.git("rev-parse", "--verify", "--quiet", x, cwd=K("ROOT")).returncode == 0]
    if not refs and _resume_cmd._fresh_branch(p, session):
        return ["Your branch `%s` is new: `git checkout -b %s` before your first commit." % (br, br), ""]
    if not refs:
        return ["## FIRST: your post names branch `%s`, and this checkout has no such branch (nor origin/%s)" % (br, br),
                "- if the step was started before, its work is there: find it (`git fetch origin %s`, another clone, the "
                "orchestrator) before you write anything; a new step: create it with `git checkout -b %s`" % (br, br), ""]
    cur = _common.git("branch", "--show-current", cwd=K("ROOT")).stdout.strip()
    mine = cur == br or (_posts._slug(str(p.get("part") or ""), 24) or "\0") in cur.lower()
    lacks = [x for x in refs if _common.git("merge-base", "--is-ancestor", x, "HEAD", cwd=K("ROOT")).returncode == 1]
    if mine and not lacks:
        return []
    why = ("this checkout lacks your step's work on `%s`" % lacks[0]) if mine else (
        "this checkout is on `%s`, not your step's branch `%s`" % (cur or "a detached HEAD", br))
    return ["## FIRST: %s: run `python3 -I .kit/kit.py start --role part --post %s` (it brings the step's work in)" % (
        why, pid), ""]
