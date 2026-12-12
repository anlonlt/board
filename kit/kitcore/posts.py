"""kitcore.posts: a post's fields, sections, gate and refusals; the kit config; the pair runs (P3.4b piece 21, from kit.py)"""
import contextlib
import glob
import importlib
import json
import os
from datetime import datetime, timezone
import re
import shutil
import subprocess
import urllib.request
import urllib.parse
import urllib.error
from kitcore import artifact as _artifact
from kitcore import common as _common
from kitcore import compact as _compact
from kitcore import config_sync as _config_sync
from kitcore import form as _form
from kitcore import memory as _memory
from kitcore import redo as _redo
from kitcore import state as _state
from kitcore.landing import K
from kitcore import steps as _steps


# ---------------------------------------------------------------- the post format and reviews (Claude Code CLI)
DENOM = re.compile(r"\d\s*/\s*\d|\bof\b|\bout of\b|\bper\b|\bvs\.?\b|[<>=\u2264\u2265]")


_kit_config = _common.config


_slug = _common.slug


def _get_post(pid, db_path=None):
    """A post's data: from the board server (works from a part's worktree), else the local database."""
    try:
        r = _config_sync._board_request(_config_sync._resolve_board_url(os.environ.get("KIT_BOARD_URL") or _kit_config().get("board_url")), "doc/posts/" + urllib.parse.quote(pid, safe=""),
                           token=_config_sync._resolve_board_token(None))
        if r.get("exists") is not False and isinstance(r.get("data"), dict):
            return r["data"]
    except Exception:
        pass
    posts, _ = _compact._load_board_docs(os.path.join(K("ROOT"), "board-mirror-missing"), db_path=db_path)
    return posts.get(pid)


def _get_comment(cid, db_path=None):
    """A comment's data, from the board server or the local database; None when it is not on this board."""
    try:
        r = _config_sync._board_request(_config_sync._resolve_board_url(os.environ.get("KIT_BOARD_URL") or _kit_config().get("board_url")), "doc/comments/" + urllib.parse.quote(cid, safe=""),
                           token=_config_sync._resolve_board_token(None))
        if r.get("exists") is not False and isinstance(r.get("data"), dict):
            return r["data"]
    except Exception:
        pass
    _, comments = _compact._load_board_docs(os.path.join(K("ROOT"), "board-mirror-missing"), db_path=db_path)
    return comments.get(cid)


def _post_gate():
    for d in (os.path.join(K("ROOT"), ".kit"), os.path.join(K("ROOT"), "kit", "board")):
        p = os.path.join(d, "post_gate.py")
        if os.path.isfile(p):
            spec = importlib.util.spec_from_file_location("kit_post_gate", p)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    return None


def _post_comments(pid, db_path=None):
    """{id: comment} under a post: from the board server (a part's worktree has no database), else the local database."""
    try:
        r = _config_sync._board_request(_config_sync._resolve_board_url(os.environ.get("KIT_BOARD_URL") or _kit_config().get("board_url")),
                           "db/comments?" + urllib.parse.urlencode({"where": json.dumps([["post_id", "==", pid]]), "limit": "500"}),
                           token=_config_sync._resolve_board_token(None))
        if isinstance(r.get("docs"), list):
            return {d["id"]: d.get("data") or {} for d in r["docs"]}
    except Exception:
        pass
    try:
        _, comments = _compact._load_board_docs(os.path.join(K("ROOT"), "board-mirror-missing"), db_path=db_path)
    except Exception:
        return {}
    return {i: c for i, c in comments.items() if c.get("post_id") == pid}


def unanswered_under(comments):
    """His words under a post with no later word of anyone else in their thread: [(id, text)]."""
    out = []
    for i, c in comments.items():
        if c.get("from") != "owner" or c.get("like") or c.get("answer") or c.get("removed") or not str(c.get("text") or "").strip() or \
                str(c["text"]).startswith("Answer:") or str(c["text"]).strip() == "\U0001F44D":
            continue
        ids = {i, str(c.get("thread_id") or ""), str(c.get("reply_to") or "")} - {""}
        if not any(o.get("from") != "owner" and not o.get("like") and str(o.get("created_at") or "") >= str(c.get("created_at") or "") and
                   ids & {str(o.get("reply_to") or ""), str(o.get("thread_id") or "")} - {""} for o in comments.values()):
            out.append((i, re.sub(r"\s+", " ", str(c["text"])).strip()))
    return out


def _as_list(v):
    if v is None or v == "":
        return []
    return v if isinstance(v, list) else [v]


EMBED_RE = re.compile(r"`((?:\./)?docs/[^`\s]+\.md)\s*\u00a7[^`]*`")


def part_docs(root, part):
    """The repo docs/*.md files a part wrote: docs/<PART>.md (any case), and every docs/*.md added on this branch since
    it left main (committed or not yet), docs/prompts/ aside (the kit writes those)."""
    out = set()
    part = str(part or "").strip().lower()
    base = ""
    for ref in ("origin/main", "main"):
        r = _common.git("merge-base", "HEAD", ref, text=True, cwd=root)
        if r.returncode == 0 and r.stdout.strip():
            base = r.stdout.strip()
            break
    names = []
    if base:
        names += _common.git("diff", "--name-only", "--diff-filter=A", base, "HEAD", "--", "docs", text=True, cwd=root).stdout.split()
    names += _common.git("ls-files", "--others", "--exclude-standard", "--", "docs", text=True, cwd=root).stdout.split()
    for n in names:
        if n.endswith(".md") and not n.startswith("docs/prompts/"):
            out.add(n)
    for n in glob.glob(os.path.join(root, "docs", "*.md")):
        if part and os.path.splitext(os.path.basename(n))[0].lower() == part:
            out.add("docs/" + os.path.basename(n))
    return out


def check_body_in_post(p, root=None):
    """CL36 (the owner, 2026-11-24: "why sessions are writing out documents and linking them inside posts section by
    section instead of keeping everything in a post?"): a part's result lives in its post body; a body that is mostly
    `docs/X.md \u00a7 Section` embeds of a docs file the part wrote is refused. Embeds of files it did not write (the
    kit's guides, an earlier part's report) stay allowed, and so do posts written before this rule (done is not rerun)."""
    if root is None:
        root = K("ROOT")
    body = str(p.get("body") or "")
    hits = EMBED_RE.findall(body)
    if not hits:
        return []
    mine = part_docs(root, p.get("part"))
    own = [h for h in hits if h.lstrip("./") in mine]
    if not own:
        return []
    lines, infence = [], False
    for l in body.splitlines():
        t = l.strip()
        if t.startswith("```"):
            infence = not infence
            lines.append("fence")
            continue
        if infence or not t or re.match(r"#{1,6}\s", t):
            continue
        lines.append(t)
    embed_lines = [l for l in lines if any(o in l for o in own) and len(EMBED_RE.sub("", l).strip(" -*:.,;")) < 40]
    if len(own) >= 2 and len(embed_lines) * 2 >= len(lines):
        files = sorted({o.lstrip("./") for o in own})
        return ["body: %d of its %d lines only embed sections of %s, a docs file this step wrote: the result lives in "
                "the post body (CL36). Put the text in the body under ## sections, pictures as ![what](path.png), "
                "diagrams as ```mermaid or ```svg blocks; then drop the file" % (len(embed_lines), len(lines), ", ".join(files))]
    return []


def _on_branch(root, branch, path):
    """True when `path` is committed on the part's branch (origin/<branch>, else <branch>): the orchestrator
    runs done from its own checkout of main, where a part's new file is not yet (CL77, 2026-11-30)."""
    branch = str(branch or "").strip()
    if not branch or branch in ("main", "master"):
        return False
    for ref in ("origin/" + branch, branch):
        try:
            r = _common.git("cat-file", "-e", "%s:%s" % (ref, path), cwd=root, timeout=10, text=False)
        except Exception:
            return False
        if r.returncode == 0:
            return True
    return False


# measured: 2026-12-04, step post bodies run p50 1843, p90 4246 characters (215 posts on the board; measure_limits.py
# bodies): the nudge goes to the longest tenth
def check_done(p, root=None, body_max=4246):
    """(errors, warnings) of a post against the kit's post format (.kit/BOARD.md § The post format)."""
    if root is None:
        root = K("ROOT")
    err, warn = [], []
    verdict = str(p.get("verdict") or "").strip()
    if not verdict:
        err.append("verdict: missing (one plain sentence that answers the task; the train view and the card show it)")
    elif len(verdict) > 240 or "\n" in verdict:
        err.append("verdict: %d characters; one sentence of at most 240 (the detail goes in the body or docs/)" % len(verdict))
    bars = [str(b).strip() for b in _as_list(p.get("bars")) if str(b).strip()]
    if not bars:
        err.append("bars: missing (each measured number with its denominator, or [\"none: <why nothing was measured>\"])")
    for b in bars:
        if b.lower().startswith("none"):
            continue
        if not re.search(r"\d", b):
            err.append("bars: %r has no number" % b[:60])
        elif not DENOM.search(b):
            warn.append("bars: %r has no denominator or reference (n of N, x/y, per, vs, <= bar)" % b[:60])
    for a in _as_list(p.get("artifacts")):
        a = str(a).strip()
        if not a or a.startswith(("http://", "https://", "/_blob/")):
            continue
        path = a.split(" \u00a7 ")[0].split(" \u00a7")[0].strip().strip("`")
        if not os.path.exists(os.path.join(root, path)) and not _on_branch(root, p.get("branch"), path):
            err.append("artifacts: %s does not exist in the repo (commit it, or link it as /_blob/<id>)" % path)
    if not _as_list(p.get("not_checked")):
        err.append("not_checked: missing (what you did NOT check; [\"nothing left unchecked\"] if so)")
    body = str(p.get("body") or "")
    if len(body) > body_max:
        # Not an error: the post is where the detail goes. Only a nudge to keep the answer first and the sections clear.
        warn.append("body: %d characters (over %d): fine if it is the result itself, with ## sections (they fold); "
                    "pictures and diagrams go in it too" % (len(body), body_max))
    err += check_body_in_post(p, root=root)
    # Say it once: a body that embeds a repo doc points to its sections; it does not repeat them.
    docs = set(re.findall(r"`([^`\s]+\.md)(?:\s*\u00a7[^`]*)?`", body)) | {
        str(a).split(" \u00a7")[0].strip("` ") for a in _as_list(p.get("artifacts")) if str(a).split(" \u00a7")[0].strip("` ").endswith(".md")}
    blines = {l.strip() for l in body.splitlines() if len(l.strip()) >= 40}
    for doc in sorted(docs):
        try:
            with open(os.path.join(root, doc), encoding="utf-8") as fh:
                dlines = {l.strip() for l in fh if len(l.strip()) >= 40}
        except OSError:
            continue
        same = len(blines & dlines)
        if same >= 3:
            warn.append("body: %d lines repeat %s: point to its sections (`%s \u00a7 Section`) instead of copying them"
                        % (same, doc, doc))
    if len(body) > 1200 and not re.search(r"^#{2,4}\s", body, re.M):
        warn.append("body: %d characters and no ## sections: put what he must know first (the lead always shows), "
                    "the rest under ## headings (they fold; see `kit.py sections`)" % len(body))
    if any(re.search(r"\d", b) for b in bars if not b.lower().startswith("none")) and not str(p.get("check") or "").strip():
        pass                                             # said below: a step has a check
    if not str(p.get("check") or "").strip():
        err.append("check: missing (the one command that shows the task is done, or `manual: <what the review does and must see>`): "
                   "a step with no check proves nothing")
    if str(p.get("check") or "").strip() and not str(p.get("breaks") or "").strip():
        err.append("breaks: missing (how to make `check` fail: a command that plants a fault or feeds a bad input, e.g. "
                   "`sed -i 's/a + b/a - b/' calc.py`, or `manual: <what the review does>` for a browser step); "
                   "a check that cannot fail proves nothing")
    if not str(p.get("handoff") or "").strip():
        warn.append("handoff: missing (what the next step needs from yours)")
    return err, warn


def sections(db_path=None):
    """What the board learned from the owner's opening and folding of ## sections (posts/_prefs.sections)."""
    p = _get_post("_prefs", db_path=db_path) or {}
    secs = p.get("sections") or {}
    opens = sorted((k for k, v in secs.items() if (v.get("score") or 0) >= 2), key=lambda k: -secs[k]["score"])
    folds = sorted((k for k, v in secs.items() if (v.get("score") or 0) <= -2), key=lambda k: secs[k]["score"])
    if not secs:
        return ("Nothing learned yet: sections open by default; audit-like ones (What I checked, Not checked, Commits, "
                "Details, Log) fold; a heading ending in {fold} folds.")
    return "\n".join([
        "He opens (shown open everywhere): " + (", ".join(opens) or "none yet"),
        "He folds (folded everywhere): " + (", ".join(folds) or "none yet"),
        "Still learning: " + (", ".join(sorted(k for k in secs if k not in opens and k not in folds)) or "none"),
        "Put what he opens in the lead or in those sections; never put what he must know under a heading he folds."])


MANUAL = "manual:"


def _as_command(v):
    """A `check` or `breaks` value as a shell command, or None when it is `manual: ...` (the review performs it)."""
    s = str(v or "").strip()
    if len(s) >= 2 and s[0] == s[-1] == "`":
        s = s.strip("`").strip()
    if not s or s.lower().startswith(MANUAL):
        return None
    return s


# RS1 item 5: `done` reads which intent cases ran from the check's verbose output; a plain `python3 -m unittest <file>`
# ignores KIT_TESTS_VERBOSE, so SL1's cases counted 0 until it added -v by hand and ran done again
_UNITTEST_RUN = re.compile(r"(-m\s+unittest)(?=\s|$)(?![^;&|\n]*\s(?:-v|--verbose)\b)")


def verbose_check(cmd):
    """The check command with -v after each `-m unittest` that has none (RS1): its cases then count on the first run."""
    return _UNITTEST_RUN.sub(r"\1 -v", cmd) if cmd else cmd


def _part_branch(p):
    """The part's branch its post names (never proof.branch, the checkout done ran in); "" for none or the trunk."""
    br = _state.post_branch(p)
    return "" if br in ("main", "master") else br


def _part_ref(p, root=None):
    """The part's branch tip (origin/<branch>, else <branch>) when `done` runs from another checkout (the orchestrator's
    main): the check then runs on the part's work, never on the checker's tree (owner, 2026-11-30: "a part should never
    have to redo stuff"). None when root is on that branch already, or the post names none."""
    if root is None:
        root = K("ROOT")
    br = _part_branch(p)
    if not br:
        return None
    cur = _common.git("rev-parse", "--abbrev-ref", "HEAD", text=True, cwd=root)
    if cur.returncode == 0 and cur.stdout.strip() == br:
        return None
    for ref in ("origin/" + br, br):
        if _common.git("rev-parse", "--verify", "-q", ref + "^{commit}", cwd=root, text=False).returncode == 0:
            # a branch already merged into this checkout is checked here: its tip is older than the trunk's fixes
            # (MAP5, 2026-12-03: origin/map5, 83 commits behind main, failed a test main had fixed)
            if _common.git("merge-base", "--is-ancestor", ref, "HEAD", cwd=root, text=False).returncode == 0:
                return None
            return ref
    return None


def _copy_board_db(root, dst):
    """The local board (.kit/board_data/board.db, not in git) copied into a throwaway copy, consistent under WAL: a goal
    test on the real board reads it there too (2026-12-04: CL81's I9, run by done in a copy, skipped "no local
    board here"). A copy, so a test that writes it never touches the real board."""
    src = os.path.join(root, ".kit", "board_data", "board.db")
    out = os.path.join(dst, ".kit", "board_data", "board.db")
    if not os.path.isfile(src) or os.path.exists(out):
        return
    try:
        import sqlite3
        os.makedirs(os.path.dirname(out), exist_ok=True)
        a, b = sqlite3.connect("file:%s?mode=ro" % src, uri=True), sqlite3.connect(out)
        with b:
            a.backup(b)
        a.close(); b.close()
    except (OSError, sqlite3.Error):
        pass


@contextlib.contextmanager
def throwaway_copy(root=None, ref=None):
    """A copy of the work as it stands (commits, uncommitted edits and new files): a detached git worktree when root
    is a git checkout with a commit, else a plain directory copy. Removed afterwards; root itself is never touched.
    With `ref`, the copy is that commit alone (the part's branch), without root's own edits."""
    if root is None:
        root = K("ROOT")
    import tempfile
    tmp = tempfile.mkdtemp(prefix="kit-breaks-")
    dst = os.path.join(tmp, "work")
    top = _common.git("rev-parse", "--show-toplevel", text=True, cwd=root)
    use_git = (top.returncode == 0 and os.path.realpath(top.stdout.strip()) == os.path.realpath(root)
               and _common.git("rev-parse", "--verify", "-q", "HEAD", cwd=root, text=False).returncode == 0)
    try:
        if use_git:
            r = _common.git("worktree", "add", "--detach", "-q", dst, ref or "HEAD", text=True, cwd=root)
            if r.returncode != 0:
                raise RuntimeError("git worktree add failed: " + (r.stderr or "").strip()[-300:])
            diff = b"" if ref else _common.git("diff", "HEAD", "--binary", cwd=root, text=False).stdout
            if diff.strip():
                r = _common.git("apply", "--whitespace=nowarn", "-", cwd=dst, timeout=None, text=False, input=diff)
                if r.returncode != 0:
                    raise RuntimeError("could not carry uncommitted edits into the copy: "
                                       + r.stderr.decode("utf-8", "replace").strip()[-300:])
            new = "" if ref else _common.git("ls-files", "--others", "--exclude-standard", "-z", cwd=root, text=False).stdout.decode("utf-8", "replace")
            for rel in filter(None, new.split("\0")):
                src, out = os.path.join(root, rel), os.path.join(dst, rel)
                if os.path.isfile(src) or os.path.islink(src):
                    os.makedirs(os.path.dirname(out), exist_ok=True)
                    shutil.copy2(src, out, follow_symlinks=False)
        else:
            shutil.copytree(root, dst, symlinks=True, ignore=shutil.ignore_patterns(".git"))
        _copy_board_db(root, dst)
        yield dst
    finally:
        if use_git:
            _common.git("worktree", "remove", "--force", dst, cwd=root, text=False)
            _common.git("worktree", "prune", cwd=root, text=False)
        shutil.rmtree(tmp, ignore_errors=True)


def _run_in(cmd, cwd, timeout, extra_env=None, keep=None):
    """(exit code, last lines of its output) of a shell command run in cwd; a timeout counts as exit 124. `keep`: a list
    the whole output is appended to (CL80: the test names a check ran are read from it)."""
    env = dict(os.environ, KIT_BREAKS_COPY="1", **(extra_env or {}))
    try:
        r = subprocess.run(cmd, shell=True, cwd=cwd, capture_output=True, text=True, timeout=timeout, env=env,
                           stdin=subprocess.DEVNULL)
        rc, out = r.returncode, (r.stdout or "") + (r.stderr or "")
    except subprocess.TimeoutExpired:
        rc, out = 124, "timed out after %d s" % timeout
    if keep is not None:
        keep.append(out)
    tail = " / ".join([l.strip() for l in out.splitlines() if l.strip()][-3:])
    return rc, tail[-300:]


REVERT = re.compile(r"^revert(?:\s+(\S+))?\s*$", re.I)
def failure_detail(out, root=None):
    """R8: a failed check says more than its last lines: the runner's SUMMARY lines that name a suite (each with its
    failing tests and why, suite_lines.failure_why), else the tests the output names, and the whole output saved
    under .kit/run/logs (the throwaway copy it ran in is gone), its path named."""
    from kitcore import suite_lines
    named = [ln.strip() for ln in (out or "").splitlines() if re.match(r"^  (?:FAIL|RED ON MAIN) \S+: ", ln)]
    said = " / ".join(named)[:1500] or suite_lines.failure_why(out)
    path = ""
    if root and out:
        try:
            d = os.path.join(root, ".kit", "run", "logs")
            os.makedirs(d, exist_ok=True)
            path = os.path.join(d, "%s-check.log" % datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ"))
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(out)
        except OSError:
            path = ""
    return " | ".join(x for x in (said, ("whole output: " + os.path.relpath(path, root)) if path else "") if x)


def _revert_base(root, arg=None):
    """The commit a step's work started from: `arg` when given, else where HEAD left the trunk (kit.main_branch)."""
    if arg:
        return arg
    trunk = _common.trunk()
    for ref in ("origin/" + trunk, trunk):
        r = _common.git("merge-base", "HEAD", ref, text=True, cwd=root)
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
    return trunk


def _merged_change(root, ref):
    """(parent, merge) of the trunk merge that brought a merged part branch `ref` into HEAD: its net change is
    parent..merge. None when no such merge commit is on HEAD's first-parent line (a fast-forward)."""
    r = _common.git("rev-list", "--first-parent", "--merges", "--reverse", ref + "..HEAD", text=True, cwd=root)
    for m in (r.stdout.split() if r.returncode == 0 else []):
        if _common.git("merge-base", "--is-ancestor", ref, m + "^2", cwd=root, text=False).returncode == 0:
            return m + "^1", m
    return None


def _revert_merged_in(work, parent, merge):
    """Undo, in `work`, only what one trunk merge brought (parent..merge, its tests kept): a merged step checked on
    the trunk breaks by its own change, never by the trunk's later commits."""
    names = _common.git("diff", "--name-only", "-z", parent, merge, cwd=work, text=False).stdout.decode("utf-8", "replace").split("\0")
    code = [n for n in names if n and not _form.is_test_file(n)]
    if not code:
        return False, "breaks: revert has nothing to revert (the merge %s changed only tests)" % merge[:12]
    diff = _common.git("diff", "--binary", parent, merge, "--", *code, cwd=work, text=False).stdout
    r = _common.git("apply", "-R", "--3way", "--whitespace=nowarn", "-", cwd=work, timeout=None, text=False, input=diff)
    if r.returncode != 0:
        return False, "breaks: could not revert the merge's change: " + r.stderr.decode("utf-8", "replace").strip()[-300:]
    return True, "reverted the change merge %s brought (its tests kept)" % merge[:12]


def _revert_in(work, root, arg=None):
    """Undo the step's own change in the throwaway copy `work` (committed, uncommitted and new files alike), so the
    old version is the made-to-fail one: no new art, about 0 tokens. (ok, message). `arg` may be a (parent, merge)
    pair: a merged step's own change only (_merged_change)."""
    if not os.path.isdir(os.path.join(work, ".git")) and not os.path.isfile(os.path.join(work, ".git")):
        return False, "breaks: revert needs a git checkout (this work is not one)"
    if isinstance(arg, tuple):
        return _revert_merged_in(work, *arg)
    base = _revert_base(root, arg)
    if _common.git("rev-parse", "--verify", "-q", base + "^{commit}", cwd=work, text=False).returncode != 0:
        return False, "breaks: revert base %r is not a commit here (write `revert <base>`)" % base
    _common.git("add", "-A", cwd=work, text=False)
    # CL80: the step's own tests stay and only its other files go back, so a stress test is seen failing on the old
    # version (reverting the tests too would leave nothing to fail)
    names = _common.git("diff", "--cached", "--name-only", "-z", base, cwd=work, text=False).stdout.decode("utf-8", "replace").split("\0")
    code = [n for n in names if n and not _form.is_test_file(n)]
    if not code:
        return False, ("breaks: revert has nothing to revert (no change but tests since %s): commit the step on its branch, "
                       "or write `revert <base>`" % base[:12])
    diff = _common.git("diff", "--cached", "--binary", base, "--", *code, cwd=work, text=False).stdout
    r = _common.git("apply", "-R", "--index", "--whitespace=nowarn", "-", cwd=work, timeout=None, text=False, input=diff)
    if r.returncode != 0:
        return False, "breaks: could not revert the step's change: " + r.stderr.decode("utf-8", "replace").strip()[-300:]
    return True, "reverted to %s (its tests kept)" % base[:12]


def _head_sha(root=None):
    r = _common.git("rev-parse", "HEAD", cwd=root or K("ROOT"))
    return r.stdout.strip() if r.returncode == 0 else ""


def _keep_in_log(title, text):
    """RL1: the check's whole output into the run's log (the refusal says only its tail)."""
    try:
        from kitcore import runlog
        runlog.keep(title, text)
    except Exception:  # noqa: BLE001 - a log that cannot take it never fails done
        pass


def missed_guards(root, check, base):
    """D27 (class: a check that misses the code a later commit changed, found by `breaks: revert`): the suites that guard
    the code files changed since `base` and that `check` does not run, said with the refusal, so one round fixes it."""
    if not base:
        return ""
    try:
        import importlib.util
        changed = [f for f in _common.git("diff", "--name-only", base, "HEAD", cwd=root).stdout.split()
                   if f.endswith(".py") and not os.path.basename(f).startswith("test_") and not f.startswith(".kit/")]
        spec = importlib.util.spec_from_file_location("kit_guards_rat", os.path.join(root, "scripts", "run_all_tests.py"))
        rat = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(rat)
        named = set(re.findall(r"tests[./](test_\w+)", check))
        miss = sorted({s for s, _ in rat.guards(changed, root) if os.path.splitext(os.path.basename(s))[0] not in named})
    except Exception:  # noqa: BLE001 - a hint, never a reason the refusal is not said
        return ""
    return ("; the suites that guard what changed (%s) and check does not run: %s" % (
        ", ".join(changed[:4]), ", ".join(miss[:8]) + (" and %d more" % (len(miss) - 8) if len(miss) > 8 else ""))) if miss else ""


def start_commit(p, root=None):
    """LG3: the commit a step started from, for `breaks: revert` on a branch with no merge commit of its own: the
    `start_commit` its first session recorded (a relaunch never moves it), else the parent of its first commit since it
    was launched; None when neither is an ancestor of HEAD other than HEAD itself (nothing of the step to revert)."""
    if root is None:
        root = K("ROOT")
    head = _head_sha(root)
    cands = [str(p.get("start_commit") or "").strip()]
    since = min([x for x in (str(p.get("launched_at") or ""), str(p.get("started_at") or "")) if x] or [""])
    if since:
        cands.append(_form._since_base(root, since) or "")
    for c in cands:
        if not c:
            continue
        full = _common.git("rev-parse", "-q", "--verify", c + "^{commit}", cwd=root or K("ROOT")).stdout.strip()
        if full and full != head and _common.git("merge-base", "--is-ancestor", full, "HEAD", cwd=root or K("ROOT")).returncode == 0:
            return full
    return None


# signal: the call's own exit decides; the timeout only stops a call that hangs; a step's check is one suite or less,
# and a suite is stopped at 600 s
def prove_check(p, root=None, timeout=900, runs=None, ref=None, inspect=None, green=None):
    """(errors, notes) of running a post's `check` and `breaks` in a throwaway copy of the work: `check` must pass,
    then, after `breaks` is applied, it must fail. A `manual: ...` check or breaks is left to the review. CL80: `check`
    runs with KIT_TESTS_VERBOSE=1 (test runners print each test's name); `runs` gets its whole output, before breaks
    (`before`) and after (`after`), for intent_coverage. `green` (P3.9e): the output of a run that already passed the
    check's own tests on this same work (done's suites): the check is not run again before breaks."""
    if root is None:
        root = K("ROOT")
    err, notes = [], []
    runs = {} if runs is None else runs
    verbose = {"KIT_TESTS_VERBOSE": "1"}
    raw_check, raw_breaks = str(p.get("check") or "").strip(), str(p.get("breaks") or "").strip()
    if not raw_check or not raw_breaks:
        return err, notes  # check_done already says what is missing
    check, breaks = verbose_check(_as_command(raw_check)), _as_command(raw_breaks)
    if check is None:
        notes.append("check is manual: the review performs it, and the breaks, by hand")
        return err, notes
    if os.environ.get("KIT_BREAKS_COPY"):
        notes.append("check not run: already inside a breaks copy")
        return err, notes
    try:
        merged = None
        if ref is None:
            ref = _part_ref(p, root)
            br = _part_branch(p)
            if ref is None and br:
                for r in ("origin/" + br, br):
                    if _common.git("rev-parse", "--verify", "-q", r + "^{commit}", cwd=root, text=False).returncode == 0:
                        merged = _merged_change(root, r)
                        break
                if merged:
                    notes.append("check run on this checkout: %s is merged into it; breaks reverts that merge's change"
                                 % br)
                elif REVERT.match(breaks or "") and not REVERT.match(breaks).group(1) \
                        and _common.git("merge-base", "--is-ancestor", r, "HEAD", cwd=root, text=False).returncode == 0:
                    # LG3: the kit knows where the step started (recorded at its start, else found from its start
                    # time): breaks is filled with it, never asked of the part
                    start = start_commit(p, root)
                    if start:
                        merged = start
                        notes.append("breaks: revert %s, the commit %s started from (filled by the kit)" % (start[:12], br))
                    else:
                        err.append("breaks: %s is in this checkout with no merge commit of its own and the kit found no "
                                   "commit it started from: write `revert <the commit it started from>` on the post" % br)
                        return err, notes
        if ref:
            notes.append("check run on %s, not on this checkout" % ref)
        with throwaway_copy(root, ref=ref) as work:
            out = []
            if green is not None:
                rc, tail, runs["before"] = 0, "", green
                notes.append("check passed in the suites just run (its files green): not run again before breaks")
            else:
                rc, tail = _run_in(check, work, timeout, verbose, keep=out)
                runs["before"] = "".join(out)
                _keep_in_log("the check, before breaks (exit %d)" % rc, runs["before"])
            if rc != 0:
                where = ""
                if not ref:                     # D27 (class: a check that passes here and fails in done's copy)
                    rc_here, _ = _run_in(check, root, timeout)
                    if rc_here == 0:
                        where = ("; it passes in this checkout: a test depends on where it runs (a path under the temp "
                                 "folder, modules sharing one process, this clone's own state): run each module in its "
                                 "own process, never read the repo's own path or store")
                more = failure_detail(runs["before"], root)
                err.append("check: fails before breaks (exit %d) in a copy of the work: %s%s%s" % (
                    rc, tail or "no output", where, (" | " + more) if more else ""))
                return err, notes
            if inspect is not None:                  # P3.1d: done reads the tests the check printed, in this copy
                found = inspect(work, runs["before"])
                if found:
                    return err + found, notes
            if breaks is None:
                notes.append("check passes (exit 0); breaks is manual: the review performs it and sees check fail")
                return err, notes
            m_rev = REVERT.match(breaks)
            if m_rev:
                ok, msg = _revert_in(work, work if ref else root, m_rev.group(1) or merged)
                if not ok and not (m_rev.group(1) or merged) and "nothing to revert" in msg:
                    # a branch already on the trunk (end_session, a piece landed first) leaves no change since the
                    # merge-base: the kit knows where the step started (LG3), so it reverts from there, never asks
                    start = start_commit(p, root)
                    if start:
                        ok, msg = _revert_in(work, work if ref else root, start)
                        notes.append("breaks: revert %s, the commit the step started from (filled by the kit)" % start[:12])
                rc_b, tail_b = (0, msg) if ok else (1, msg)
                if not ok:
                    err.append(msg)
                    return err, notes
            else:
                rc_b, tail_b = _run_in(breaks, work, timeout)
            if rc_b != 0:
                err.append("breaks: did not apply (exit %d): %s. Write it as a command that plants the fault, "
                           "or as `manual: <what the review does>`" % (rc_b, tail_b or "no output"))
                return err, notes
            out = []
            rc2, _ = _run_in(check, work, timeout, verbose, keep=out)
            runs["after"] = "".join(out)
            _keep_in_log("the check, after breaks (exit %d)" % rc2, runs["after"])
            if rc2 == 0:
                err.append("check: still passes after breaks: a check that cannot fail is refused (make check test what "
                           "breaks plants, or make breaks plant a fault that check sees)" + (
                               missed_guards(root, check, m_rev.group(1) or merged or start_commit(p, root)) if m_rev else ""))
            else:
                notes.append("check passes (exit 0) and fails after breaks (exit %d): it can fail" % rc2)
    except (OSError, RuntimeError) as e:
        err.append("breaks: no throwaway copy of the work: %s" % e)
    return err, notes


# signal: the call's own exit decides; the timeout only stops a call that hangs; a step's check is one suite or less,
# and a suite is stopped at 600 s
def pair(pid, answer=None, db_path=None, root=None, timeout=900):
    """A blind before/after pair for a visual step (3 to 5k tokens for the reviewer, against 30k+ for a full review):
    the post's `shot` (a command that writes a PNG to $KIT_SHOT) renders the work as it is and as reverted (the old
    version, as `breaks: revert` does), saved as A and B in random order under .kit/run/pairs/<post>/, the key aside.
    The brief holds his quoted words and the two pictures, nothing else. `answer` scores the reviewer's pick."""
    import secrets
    root = root or K("ROOT")
    d = os.path.join(root, ".kit", "run", "pairs", _slug(pid, 60))
    key_path = os.path.join(d, "key.json")
    if answer:
        try:
            with open(key_path, encoding="utf-8") as fh:
                key = json.load(fh)
        except (OSError, ValueError):
            return 1, "no pair for %s yet: run `kit.py pair %s` first" % (pid, pid)
        pick = str(answer).strip().upper()
        ok = pick == key.get("new")
        key.setdefault("answers", []).append({"pick": pick, "right": ok, "at": _steps._now_z()})
        with open(key_path, "w", encoding="utf-8") as fh:
            json.dump(key, fh)
        if ok:
            return 0, "right: %s is the new version (the one his words asked for); %s is the old one" % (pick, key.get("old"))
        return 1, ("wrong: %s is the old version. The reviewer could not tell the new work from what was there before: "
                   "the change does not answer his words where it shows, or the reviewer did not look" % pick)
    p = _get_post(pid, db_path=db_path)
    if not p:
        return 1, "no post %s on the board" % pid
    shot = _as_command(p.get("shot"))
    if not shot:
        return 1, ("shot: missing on %s (a command that renders the step's picture and writes a PNG to $KIT_SHOT, e.g. "
                   "`node scripts/shot.js --scene night --out \"$KIT_SHOT\"`)" % pid)
    m_rev = REVERT.match(_as_command(p.get("breaks")) or "")
    base = m_rev.group(1) if m_rev else None
    import tempfile
    tmp = tempfile.mkdtemp(prefix="kit-pair-")
    new_png, old_png = os.path.join(tmp, "new.png"), os.path.join(tmp, "old.png")
    try:
        with throwaway_copy(root) as work:
            rc, tail = _run_in(shot, work, timeout, {"KIT_SHOT": new_png})
            if rc != 0 or not os.path.isfile(new_png):
                return 1, "shot: did not write a picture of the work (exit %d): %s" % (rc, tail or "no output")
            ok, msg = _revert_in(work, root, base)
            if not ok:
                return 1, msg
            rc, tail = _run_in(shot, work, timeout, {"KIT_SHOT": old_png})
            if rc != 0 or not os.path.isfile(old_png):
                return 1, "shot: did not write a picture of the old version (exit %d): %s" % (rc, tail or "no output")
        with open(new_png, "rb") as fh:
            nb = fh.read()
        with open(old_png, "rb") as fh:
            ob = fh.read()
        if nb == ob:
            return 1, ("the change is not visible: the step's picture is the same before and after (%s). A visual claim "
                       "needs a shot that shows it" % msg)
        os.makedirs(d, exist_ok=True)
        new = secrets.choice("AB")
        old = "B" if new == "A" else "A"
        for lab, data in ((new, nb), (old, ob)):
            with open(os.path.join(d, lab + ".png"), "wb") as fh:
                fh.write(data)
        with open(key_path, "w", encoding="utf-8") as fh:
            json.dump({"post": pid, "new": new, "old": old, "made_at": _steps._now_z()}, fh)
    except (OSError, RuntimeError) as e:
        return 1, "pair: no throwaway copy of the work: %s" % e
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    rel = os.path.relpath(d, root)
    lines = ["Blind pair for %s. Read only this, his words and the two pictures (not the code, not the board)." % pid]
    asked = [a for a in _as_list(p.get("asked")) if isinstance(a, dict)]
    if asked:
        lines.append("His words:")
        lines += ['- "%s" (comment %s)' % (str(a.get("quote") or "").strip(), a.get("id")) for a in asked]
    else:
        lines.append("His words: none on the post (add `asked` so the reviewer judges against them)")
    lines += ["Picture A: %s/A.png" % rel, "Picture B: %s/B.png" % rel,
              "Which picture answers his words? Answer: python3 -I .kit/kit.py pair %s --answer A|B" % pid,
              "Then say in the review what you saw. Whether it is what he meant stays his call."]
    return 0, "\n".join(lines)


REFUSAL_KINDS = (                                    # CL78 (M10): what a refusal's text says -> the kind it is counted under
    (r"carries step|carries another step", "branch carries another step"),
    (r"conflict", "conflict in generated files"),
    (r"after its review", "commits after review"),
    (r"trunk moved|merge it first|fails merged", "branch behind the trunk"),
    (r"not on the board yet|local copy differs|stale", "stale board copy"),
)


# The kinds of a `done` refusal that are counted by themselves. RED-EM2-LEDGER-CHECKS-2: each must have one live ledger
# entry naming its check (theme_checked), or every such refusal adds an open line and turns EM2 red on main (F84, F99: tests/test_red_em2_behind_trunk.py).
DONE_COUNTED_KINDS = ("branch carries another step", "branch behind the trunk", "conflict with the trunk", "stale board copy")


BOARD_WRITE_REFUSED = "board write refused (a batch or pinned update met another writer)"   # G2F-CL89: never "conflict with the trunk"
_BOARD_WRITE_RX = r"batch was refused|a document changed there|write was refused|refused write"


def refusal_kind(text):
    t = str(text or "")
    if re.search(_BOARD_WRITE_RX, t, re.I):          # a refused board write is not a git conflict
        return BOARD_WRITE_REFUSED
    if re.search(r"not on the board yet|local copy differs", t, re.I):
        return "stale board copy"
    if re.search(r"carries step|carries another step", t, re.I):
        return "branch carries another step"
    if "conflict" in t.lower():
        return "conflict in generated files" if re.search(r"manifest\.json|artifact-files", t) else "conflict with the trunk"
    for rx, kind in REFUSAL_KINDS:
        if re.search(rx, t, re.I):
            return kind
    return ""


def theme_checked(led, mdir, kind):
    """EM2: the live entry of this theme that names a check (its `enforced_by:` a test, hook, code or refusal), or None.
    A theme has one entry and one check: a refusal of a checked theme is that check doing its job, so it adds no new
    ledger line (17 "stale board copy" lines, 10 "conflict with the trunk" lines came that way); CL89's redo log still
    counts each one with its minutes and tokens."""
    k = theme_norm(kind)
    for e in led.load_entries(mdir):
        if _state.row_status(e) in ("active", "proposed") and k and theme_norm(e.get("theme")) == k \
                and led.check_specs(e.get("enforced_by")):
            return e
    return None


def theme_norm(theme):
    """One spelling per theme: 'Stale-board-copies', 'stale board copie' and 'stale board copy' are one theme. SW1: the
    rule is the ledger's kind_key (one place), so a refusal and the ledger's own counts agree."""
    led = _memory._load_ledger_mod()
    if led is not None and hasattr(led, "kind_key"):
        return led.kind_key(theme)
    return re.sub(r"\s+", " ", str(theme or "").strip().lower()).strip(" .:;")


def record_refusal(pid, text, kind=None, root=None):
    """CL78 (M10): a refusal of `land` / `done`, or a review's redirect, is one fix of its kind in the ledger, by itself (no
    model call), so the third of a kind raises "what keeps coming back". One per (kind, step). Never fails its caller."""
    kind = kind or refusal_kind(text)
    if not kind or not pid or os.environ.get("KIT_NO_LEDGER"):
        return None
    try:
        # Never let a unit test (temp root or temp artifact/mirror dir) pollute the real repo's .board/memory/ledger.md
        if root is not None and os.path.realpath(root) != os.path.realpath(K("ROOT")):
            mdir = os.path.join(root, ".board", "memory")
            if not os.path.isdir(mdir):
                return None
        else:
            if _redo._test_board():                        # RF1: the same rule as the redo log's
                return None
            mdir = _artifact._resolve_memory_dir()
        led = _memory._load_ledger_mod()
        if led is None or not hasattr(led, "record_fix"):
            return None
        if theme_checked(led, mdir, kind):           # EM2: the refusal is its check working; the redo log counts it
            return {"ok": True, "checked": True, "kind": kind}
        return led.record_fix(mdir, kind, re.sub(r"\s+", " ", str(text))[:200], pid)
    except Exception:  # noqa: BLE001
        return None


