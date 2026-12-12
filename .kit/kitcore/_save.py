"""kitcore._save (P3.1a): the save half of kitcore.landing (a snapshot on wip/<branch>, a part's checkpoint, the
secret check before anything leaves for GitHub, the step this worktree is for). Split from landing to keep each
kitcore module under 900 lines; import it through kitcore.landing, which re-exports every name here."""
import fnmatch
import json
import os
import re
import tempfile
import time

from kitcore import landing as L


# ---------------------------------------------------------------- save
def push_base(head="HEAD"):
    """What origin already has of `head`: the parent of its oldest commit no origin branch holds (`head` itself when all
    of it is there, the empty tree when none is)."""
    new = L.out("rev-list", "--reverse", head, "--not", "--remotes=origin").split()
    if not new:
        return L.out("rev-parse", "-q", "--verify", head) or L.EMPTY_TREE
    return L.out("rev-parse", "-q", "--verify", new[0] + "^") or L.EMPTY_TREE


def secret_hits(base, target=None, cached=False, cwd=None):
    """[(file, line, what)]: the secret-looking values in the lines `target` (a commit or a tree; the index when `cached`)
    adds to `base`. Only added lines: what origin has already is not this save's to refuse."""
    args = ["diff", "--no-color", "--no-ext-diff", "--no-renames", "-U0"] + (["--cached", base] if cached else [base, target])
    r = L.git(*args, cwd=cwd, timeout=120)
    hits, f, n = [], "", 0
    for ln in r.stdout.splitlines():
        if ln.startswith("+++ "):
            f = ln[6:] if ln.startswith("+++ b/") else ""
        elif ln.startswith("@@"):
            m = re.match(r"@@ -\S+ \+(\d+)", ln)
            n = int(m.group(1)) if m else 0
        elif ln.startswith("+") and f:
            if L.NOT_SECRET not in ln:
                for what, rx in L.VALUES:
                    if re.search(rx, ln):
                        hits.append((f, n, what))
                        break
            n += 1
    return hits


MARK_OPEN, MARK_CLOSE = re.compile(r"^<{7}(?: |$)"), re.compile(r"^>{7}(?: |$)")


def conflict_hits(base, target=None, cached=False, cwd=None):
    """CL71: [files] this save would commit with a merge's conflict markers in them: a file still unmerged in the index,
    or one whose added lines hold both a `<<<<<<<` and a `>>>>>>>` line (the save hook committed the manifest so, twice)."""
    bad = [x for x in L.git("diff", "--name-only", "--diff-filter=U", cwd=cwd).stdout.split() if x]
    args = ["diff", "--no-color", "--no-ext-diff", "--no-renames", "-U0"] + (["--cached", base] if cached else [base, target])
    f, seen = "", {}
    for ln in L.git(*args, cwd=cwd, timeout=120).stdout.splitlines():
        if ln.startswith("+++ "):
            f = ln[6:] if ln.startswith("+++ b/") else ""
        elif ln.startswith("+") and f:
            if MARK_OPEN.match(ln[1:]):
                seen.setdefault(f, set()).add("<")
            elif MARK_CLOSE.match(ln[1:]):
                seen.setdefault(f, set()).add(">")
    bad += [x for x, m in sorted(seen.items()) if m == {"<", ">"} and x not in bad]
    return bad


def marked_files(cwd=None):
    """CL83: the files in the working tree that still hold a conflict: unmerged in the index, or changed (tracked or new)
    with both a `<<<<<<<` and a `>>>>>>>` line. Read while a merge, rebase or cherry-pick is stopped, so the refusal
    names which file blocks; it commits nothing and touches nothing."""
    root = cwd or L.ROOT
    bad = sorted(set(x for x in L.git("diff", "--name-only", "--diff-filter=U", cwd=cwd).stdout.splitlines() if x))
    cand = L.git("diff", "--name-only", "HEAD", cwd=cwd).stdout.splitlines()
    cand += L.git("ls-files", "--others", "--exclude-standard", cwd=cwd).stdout.splitlines()
    for f in sorted(set(x for x in cand if x and x not in bad)):
        fp = os.path.join(root, f)
        try:
            if not os.path.isfile(fp) or os.path.getsize(fp) > 4 * 1024 * 1024:
                continue
            with open(fp, encoding="utf-8", errors="replace") as fh:
                lines = fh.read().splitlines()
        except OSError:
            continue
        if any(MARK_OPEN.match(x) for x in lines) and any(MARK_CLOSE.match(x) for x in lines):
            bad.append(f)
    return bad


def in_progress_text(op, files):
    """CL83 (CL55 + CL71): during a stopped merge nothing is committed, and a file that still holds markers is named."""
    txt = "git %s is in progress (resolve and finish it first)" % op
    if files:
        txt += "; nothing committed: " + conflict_text(files)[len("REFUSED: nothing committed: "):]
        am = L._append_merger()
        kept = [f for f in files if am and hasattr(am, "is_copy") and am.is_copy(f)]
        if kept:   # G2F-CL83: the kit-copy driver kept the incoming copy (no markers, still unmerged): say so
            txt += ("; %s: the kit's own file%s, the incoming copy kept so the kit still runs (your side's changes "
                    "are not in it): once its source is resolved, copy the merged source over it, or keep it as it is, "
                    "and `git add` it" % (", ".join(kept[:6]), "" if len(kept) == 1 else "s"))
    return txt


def conflict_text(files):
    return ("REFUSED: nothing committed: %s still hold%s a merge's conflict markers (<<<<<<< ... >>>>>>>): resolve %s, "
            "then the next save commits" % (", ".join(files[:6]) + (" and %d more" % (len(files) - 6) if len(files) > 6 else ""),
                                            "s" if len(files) == 1 else "", "it" if len(files) == 1 else "them"))


def hits_text(hits):
    shown = ", ".join("%s:%d (%s)" % h for h in hits[:4]) + (" and %d more" % (len(hits) - 4) if len(hits) > 4 else "")
    return ("REFUSED: not pushed, it would carry a secret: %s. Take it out (or, if it is none, end its line with `%s`); "
            "the next save pushes" % (shown, L.NOT_SECRET))


def said(rc, txt):
    """The last save, for the save hook to tell the session (a refusal is never silent)."""
    path = os.path.join(L.ROOT, ".kit", "run", "wip-status.json")
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump({"at": time.time(), "rc": rc, "text": txt, "told": rc == 0}, fh)
    except OSError:
        pass
    return rc, txt


STEP_FILE = os.path.join(".kit", "run", "step")
STEP_SAID = os.path.join(".kit", "run", "step-disagree.json")


def recorded_step(root=None):
    """CL50: the step this worktree is for, as recorded on disk: `.kit/run/step` (written by `kit.py launch` before
    `claude --bg`, and by `resume --role part --post`), else the post `resume --role part` marked for this branch
    (part-branch.json), else ''. Never the environment: `claude --bg` can hand the work to a warm spare process whose
    environment came from another launch (CL44's part carried M1's KIT_POST)."""
    root = root or L.ROOT
    try:
        with open(os.path.join(root, STEP_FILE), encoding="utf-8") as fh:
            first = (fh.read().strip().splitlines() or [""])[0].strip()
        if first:
            return first
    except OSError:
        pass
    try:
        with open(os.path.join(root, ".kit", "run", "part-branch.json"), encoding="utf-8") as fh:
            d = json.load(fh) or {}
        if d.get("post") and d.get("branch") and d["branch"] == L.out("symbolic-ref", "--short", "-q", "HEAD", cwd=root):
            return str(d["post"])
    except (OSError, ValueError, AttributeError):
        pass
    return ""


def write_step(root, pid):
    """CL50: record `pid` as this worktree's step (`.kit/run/step`). True when written."""
    try:
        path = os.path.join(root, STEP_FILE)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(str(pid).strip() + "\n")
        return True
    except OSError:
        return False


def own_step(root=None, branch_post=""):
    """CL50: (step, note). The step recorded for this worktree wins (recorded_step, else `branch_post`, the post whose
    branch this is, when the caller knows it); KIT_POST only when nothing is recorded, or when it agrees. When the two
    disagree the note says so, once per (environment, step) pair in this worktree; afterwards it is ''."""
    root = root or L.ROOT
    env = str(os.environ.get("KIT_POST") or "").strip()
    rec = recorded_step(root) or str(branch_post or "").strip()
    if not rec:
        return env, ""
    if not env or env == rec:
        return rec, ""
    pair = {"env": env, "step": rec}
    path = os.path.join(root, STEP_SAID)
    try:
        with open(path, encoding="utf-8") as fh:
            if json.load(fh) == pair:
                return rec, ""
    except (OSError, ValueError):
        pass
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(pair, fh)
    except OSError:
        pass
    return rec, ("STEP: this session's environment names step %s (KIT_POST), but this worktree is step %s (%s): "
                 "working as %s, its saves are labelled %s. A `claude --bg` launch can start in a process made for "
                 "another launch; nothing to do (said once)." % (env, rec, STEP_FILE, rec, rec))


def part_branch():
    """This clone's branch when a part works on it (its recorded step, KIT_POST, or `resume --role part` marked it), else ''."""
    br = L.out("symbolic-ref", "--short", "-q", "HEAD")
    if not br or br == L.trunk() or br.startswith("wip/") or br in ("main", "master", "board-mirror", "kit-usage"):
        return ""
    if os.environ.get("KIT_POST") or recorded_step():
        return br
    try:
        with open(os.path.join(L.ROOT, ".kit", "run", "part-branch.json"), encoding="utf-8") as fh:
            return br if (json.load(fh) or {}).get("branch") == br else ""
    except (OSError, ValueError, AttributeError):
        return ""


def checkpoint_save(br):
    """A part's save: CL44's checkpoint on its step's branch, pushed there. (rc, text, fall back to wip/)."""
    kit = os.path.join(L.ROOT, ".kit", "kit.py")
    if not os.path.isfile(kit):
        return 1, "", True
    try:
        so = L._kit("checkpoint", "--on-step-branch", "--push", "--message", "saved by the save hook")[1]
        res = json.loads((so.strip().splitlines() or ["{}"])[-1])
    except (OSError, ValueError):
        return 1, "", True
    note = (" " + res["step_note"]) if res.get("step_note") else ""      # CL50: said once, with the save
    if res.get("refused"):
        return 1, "save: %s on %s: %s%s" % ("checkpoint " + res["sha"] if res.get("sha") else "nothing committed", br, res["why"], note), False
    if res.get("pushed"):
        return 0, "save: %s on origin/%s (%s)%s" % (res.get("sha") or "HEAD", br, "a checkpoint commit" if res.get("committed") else "its commits", note), False
    if not res.get("ok"):
        return 1, "", True
    return 1, "", True                                   # committed or clean but origin did not take it: wip/ keeps it


def wip_name():
    br = L.out("symbolic-ref", "--short", "-q", "HEAD")
    if not br or br.startswith("wip/"):
        return ""
    if br == L.trunk():
        sid = os.environ.get("CLAUDE_CODE_REMOTE_SESSION_ID") or os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("KIT_SESSION_ID") or ""
        return "wip/%s-%s" % (br, re.sub(r"\W", "", sid)[-8:] or "here")
    return "wip/" + br


def _untracked(env, left=None):
    never = tuple((L.kit_cfg().get("guard") or {}).get("never_add") or ()) + L.SECRETS
    keep = []
    for f in L.git("ls-files", "--others", "--exclude-standard", "-z", env=env).stdout.split("\0"):
        low = f.lower()
        if not f:
            continue
        if any(fnmatch.fnmatch(low, p.lower()) or fnmatch.fnmatch(os.path.basename(low), p.lower()) for p in never):
            if left is not None and not low.startswith(".kit/"):
                left.append(f)
            continue
        try:
            if os.path.getsize(os.path.join(L.ROOT, f)) <= L.MAX_FILE:
                keep.append(f)
        except OSError:
            pass
    return keep


def _git_in_progress(cwd=None):
    """Return active git multi-step op name ('merge', 'rebase', 'cherry-pick', 'revert') if in progress, else ''."""
    for f, name in (("MERGE_HEAD", "merge"), ("REBASE_HEAD", "rebase"), ("rebase-merge", "rebase"),
                    ("rebase-apply", "rebase"), ("CHERRY_PICK_HEAD", "cherry-pick"), ("REVERT_HEAD", "revert")):
        p = L.out("rev-parse", "--git-path", f, cwd=cwd)
        if p and os.path.exists(p if os.path.isabs(p) else os.path.join(cwd or L.ROOT, p)):
            return name
    return ""


def save(mid_turn=False, local=False):
    """(exit code, text). One commit on wip/<branch>: parents HEAD and the last save, so nothing is ever forced.
    `mid_turn` (P2.3b, the observe hook every `wip_minutes`): only this snapshot, built in its own index and kept on
    refs/wip/, never a part's checkpoint, which commits on the branch and could race the agent's own commits."""
    name = wip_name()
    head = L.out("rev-parse", "-q", "--verify", "HEAD")
    op = _git_in_progress() if head else ""
    if op:                                     # CL83: before the branch test, a stopped rebase has a detached HEAD
        return said(1, "save: skipped: " + in_progress_text(op, marked_files()))
    if not name or not head:                   # P4.3: kit.wip is gone; the backup always runs
        return 0, "save: nothing (no branch here)"
    left = []
    with tempfile.TemporaryDirectory(prefix="kit-wip-") as d:
        env = {"GIT_INDEX_FILE": os.path.join(d, "index")}
        if L.git("read-tree", "HEAD", env=env).returncode or L.git("add", "-u", env=env).returncode:
            return 1, "save: FAILED: could not read the working tree"
        new = _untracked(env, left)
        if new:
            L.git("update-index", "--add", "-z", "--stdin", env=env, data="\0".join(new) + "\0")
        tree = L.out("write-tree", env=env)
    if not tree:
        return 1, "save: FAILED: could not write the tree"
    marks = conflict_hits(head, tree)                          # CL71: never a commit with conflict markers in it
    if marks:
        return said(1, "save: %s" % conflict_text(marks))
    pb = "" if mid_turn else part_branch()
    if pb:
        hits = secret_hits(push_base(head), tree)             # read here too, whatever kit.py this clone has
        if hits:
            return said(1, "save: nothing committed on %s; %s" % (pb, hits_text(hits)))
        rc, txt, fall = checkpoint_save(pb)
        if not fall:
            return said(rc, txt)
    last = L.out("rev-parse", "-q", "--verify", "refs/" + name)
    if tree == L.out("rev-parse", "HEAD^{tree}") and L.out("branch", "-r", "--contains", head):
        return 0, "save: nothing (all of it is committed and on origin)"
    if not (last and L.out("rev-parse", last + "^{tree}") == tree and L.contains(head, last)):
        parents = ["-p", head] + (["-p", last] if last and not L.contains(last, head) else [])
        msg = "wip: unfinished work on %s" % name[4:] + ("\n\nLeft out (secret-named, never saved): %s" % ", ".join(left[:20]) if left else "")
        c = L.out("-c", "user.name=board kit", "-c", "user.email=kit@localhost", "commit-tree", tree, *parents, "-m", msg)
        if not c or L.git("update-ref", "refs/" + name, c).returncode:
            return 1, "save: FAILED: could not write refs/%s" % name
        last = c
    if local:                                                  # SV1: before a discard, no network wait
        return said(0, "save: %s kept in this clone (refs/%s); the Stop hook pushes it" % (last[:9], name))
    hits = secret_hits(push_base(head), tree)
    if hits:
        return said(1, "save: %s kept in this clone (refs/%s); %s" % (last[:9], name, hits_text(hits)))
    lo = (" (left out: %s)" % ", ".join(left[:6])) if left else ""
    for _ in range(2):
        if L.git("push", "-q", "origin", "%s:refs/heads/%s" % (last, name), timeout=120, env={"KIT_WIP_PUSH": "1"}).returncode == 0:
            L.git("update-ref", "refs/remotes/origin/" + name, last)
            return said(0, "save: %s on origin/%s%s" % (last[:9], name, lo))
        if not L._fetch(name):                                     # another clone saved there: keep its save too, under ours
            break
        theirs = L.out("rev-parse", "origin/" + name)
        if not theirs or L.contains(theirs, last):
            break
        last = L.out("-c", "user.name=board kit", "-c", "user.email=kit@localhost", "commit-tree", last + "^{tree}", "-p", last, "-p", theirs, "-m", "wip")
        L.git("update-ref", "refs/" + name, last)
    return said(1, "save: %s kept in this clone; origin did not take it" % last[:9])


def wip_lines(branch):
    """What a session that continues `branch` finds saved beyond its last commit."""
    name = "wip/" + branch
    if L.out("ls-remote", "--heads", "origin", "refs/heads/" + name):
        L._fetch(name)
    ref = next((r for r in ("refs/remotes/origin/" + name, "refs/" + name) if L.out("rev-parse", "-q", "--verify", r)), "")
    tip = next((r for r in ("refs/remotes/origin/" + branch, "refs/heads/" + branch) if L.out("rev-parse", "-q", "--verify", r)), "")
    if not ref or (tip and L.out("diff", "--stat", tip, ref) == ""):
        return []
    when = L.out("log", "-1", "--format=%cI", ref)
    what = L.out("diff", "--shortstat", tip, ref) if tip else ""
    return ["- unfinished work saved %s on `%s`%s: on that branch, `git restore --source %s --worktree -- .`, read the diff, then commit what holds"
            % (when[:16], ref.replace("refs/remotes/", "").replace("refs/", ""), (" (%s)" % what.strip()) if what else "", ref)]


