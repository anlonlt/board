"""kitcore.steps: steps and trains on the board: the step board, prompts, trains, cards, splits (P3.4b piece 22, from kit.py)"""
import argparse
import importlib
import json
import os
import re
from datetime import datetime, timezone
from kitcore import artifact as _artifact
from kitcore import board_facts as _board_facts
from kitcore import board_git as _board_git
from kitcore import board_store as _board_store
from kitcore import checkout as _checkout
from kitcore import common as _common
from kitcore import compact as _compact
from kitcore import config_sync as _config_sync
from kitcore import index as _index
from kitcore import launch as _launch
from kitcore import posts as _posts
from kitcore import resume_cmd as _resume_cmd
from kitcore import review as _review
from kitcore import sessions as _sessions
from kitcore import state as _state
from kitcore.landing import K


# ---------------------------------------------------------------- steps: the train is the task list (any CLI)
_now_z = _common.now_z


def _norm_train(t):
    t = str(t or "").strip().lower()
    return t[2:] if t.startswith("p-") else t


def _board_write(cmd, coll, doc_id, data, env=None):
    return _board_store.write(cmd, coll, doc_id, data, env=env, repo_root=K("ROOT"))


_board_store.register_hooks(board_write=lambda: _board_write)


def _all_posts(db_path=None):
    posts, _ = _compact._load_board_docs(os.path.join(K("ROOT"), "board-mirror-missing"), db_path=db_path)
    if not posts and not db_path and os.path.isfile(os.path.join(K("ROOT"), ".kit", "config.json")):
        try:                                      # a part's worktree (or empty local DB): the board server holds it
            r = _config_sync._board_request(_config_sync._resolve_board_url(os.environ.get("KIT_BOARD_URL") or _posts._kit_config().get("board_url")), "db/posts?limit=5000", token=_config_sync._resolve_board_token(None))
            posts = {d["id"]: d.get("data") or {} for d in r.get("docs") or []}
        except Exception as e:  # noqa: BLE001 - kept, never swallowed: resume --role part stops on it
            # CL16: no board server here (a fresh clone, another computer): the board's git copy, if there is one
            posts, _ = _compact._load_board_docs(_config_sync.mirror_dir(argparse.Namespace(mirror=None)))
            if not posts:
                _config_sync.BOARD_ERRORS.append("the board server refused or failed: %s" % e)
    return posts


def _all_comments(db_path=None):
    """The board's comments: the local copy, else (a part's worktree, an empty local DB) the board server, as
    `_all_posts` reads posts."""
    _, comments = _compact._load_board_docs(os.path.join(K("ROOT"), "board-mirror-missing"), db_path=db_path)
    if not comments and not db_path and os.path.isfile(os.path.join(K("ROOT"), ".kit", "config.json")):
        try:
            r = _config_sync._board_request(_config_sync._resolve_board_url(os.environ.get("KIT_BOARD_URL") or _posts._kit_config().get("board_url")),
                               "db/comments?limit=5000", token=_config_sync._resolve_board_token(None))
            comments = {d["id"]: d.get("data") or {} for d in r.get("docs") or []}
        except Exception as e:  # noqa: BLE001
            _config_sync.BOARD_ERRORS.append("the board server refused or failed: %s" % e)
    return comments


def _kit_cards_mod():
    """kit_cards (.kit/kit_cards.py, kit/board/kit_cards.py in the kit's own repo); None if missing."""
    here = os.path.dirname(os.path.abspath(K("__file__")))
    for path in (os.path.join(here, "kit_cards.py"), os.path.join(here, "..", "kit", "board", "kit_cards.py")):
        if os.path.isfile(path):
            spec = importlib.util.spec_from_file_location("kit_cards_cmd", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            mod.ROOT = K("ROOT")
            return mod
    return None


def cards(db_path=None, url=None, token=None, now=None):
    """`kit.py cards`: "Where we are" (_dashboard) and its trains (_trains) as the posts say now, and the sessions to
    archive, in one line. A script, not an agent: the local board server already rebuilds both cards at each write, so
    this writes only a card that differs (a board the server did not build, a copy); the list of posts never reaches
    the caller's context. (Was the kit-cards subagent on agy and the CLI: a model run at each launch and Done.)"""
    kc = _kit_cards_mod()
    if kc is None:
        return 2, "cards: FAILED no kit_cards.py here: reinstall the kit"
    now = now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    posts = _all_posts(db_path)
    real = {k: v for k, v in posts.items() if isinstance(v, dict) and not k.startswith("_")}
    dash = kc.build(now, board=dict(real))
    trains = kc.build_trains(dict(real), dash["rows"], now)
    for r in dash["rows"]:                       # same rule as kit_cards.main: a row whose train runs, runs
        if r["state"] in ("ready", "idle") and any(x["state"] == "running" for x in trains["rows"] if x["parent"] == r["train"]):
            r["state"] = "running"
    wrote = []
    for did, doc in (("_dashboard", dash), ("_trains", trains)):
        if (posts.get(did) or {}).get("rows") == doc.get("rows"):
            continue
        try:
            _config_sync._board_request(_config_sync._resolve_board_url(url or _posts._kit_config().get("board_url")), "db/posts/" + did, {"data": doc},
                           token=token or _config_sync._resolve_board_token(None), method="PUT")
            wrote.append(did)
        except Exception as e:  # noqa: BLE001
            return 1, "cards: FAILED writing %s: %s" % (did, e)
    try:
        done = set(open(os.path.join(K("ROOT"), ".kit", "archived.txt"), encoding="utf-8").read().split())
    except OSError:
        done = set()
    todo = []
    for p in real.values():                      # any platform's session id (agy's are not session_*)
        sid = str(p.get("session_id") or "")
        if p.get("column") == "done" and sid and not sid.startswith("pending") and sid not in done and sid not in todo:
            todo.append(sid)
    return 0, "cards: %d rows, trains %d (%s); to archive: %s" % (
        len(dash["rows"]), len(trains["rows"]), ("rewrote " + ", ".join(wrote)) if wrote else "already current",
        " ".join(todo) if todo else "none")


def cards_plan(out_dir=None):
    """P1.4: print and record the exact scoped board-tool calls for the kit-cards agent (`kit.py cards --plan`)."""
    return _board_store.cards_plan(out_dir=out_dir, repo_root=K("ROOT"))


def _device():
    """.kit/device.py (scripts/device.py in the kit's own repo): the device's session cap (CL15); None if missing."""
    path = os.path.join(os.path.dirname(os.path.abspath(K("__file__"))), "device.py")
    if not os.path.isfile(path):
        return None
    spec = importlib.util.spec_from_file_location("kit_device", path)
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except Exception:  # a broken probe never blocks the kit
        return None
    mod.AGENTS = _board_facts._claude_agents
    return mod


def device_line(survey=None):
    d = _device()
    if d is None:
        return None
    try:
        return d.summary(survey or d.survey())
    except Exception as e:
        return "Device: could not measure (%s)." % e


def permission_mode(k=None):
    """The permission mode the kit starts a Claude Code session in. `best` (the default): every check off
    (bypassPermissions) once the owner has accepted that mode himself (Claude Code records it in his settings as
    skipDangerousModePermissionPrompt; the kit never writes it), else auto. The kit's guard hooks and deny rules still apply in
    bypassPermissions (Claude Code's docs). Claude Code refuses it as root; Claude Code on the web ignores it."""
    k = k if k is not None else (_posts._kit_config().get("kit") or {})
    m = str(os.environ.get("KIT_CLAUDE_PERMISSION_MODE") or k.get("claude_permission_mode") or "best").strip()
    if m != "best":
        return m.rstrip("!")                   # "auto!": auto, kept by --update
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        return "auto"
    base = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    try:
        with open(os.path.join(base, "settings.json"), encoding="utf-8") as fh:
            ok = json.load(fh).get("skipDangerousModePermissionPrompt") is True
    except (OSError, ValueError, AttributeError):
        ok = False
    return "bypassPermissions" if ok else "auto"


def _agy_mode_args(k=None):
    """CLI mode flags when launching agy (reviews, etc.): honors KIT_AGY_MODE / kit.agy_mode, and falls back to
    --dangerously-skip-permissions under full_auto (or best) when the cached probe says --mode auto is unavailable."""
    k = k if k is not None else (_posts._kit_config().get("kit") or {})
    want = str(os.environ.get("KIT_AGY_MODE") or k.get("agy_mode") or "auto").strip()
    if want in ("skip-permissions", "bypass", "dangerously-skip-permissions"):
        return ["--dangerously-skip-permissions"]
    if want == "accept-edits":
        return ["--mode", "accept-edits"]
    if want in ("interactive", "default"):
        return []
    autonomy = str(((k.get("autonomy") or {}).get("level") or "")).strip()
    if want == "best" or autonomy == "full_auto":
        cache = os.environ.get("KIT_AGY_MODE_CACHE") or os.path.join(
            os.environ.get("XDG_CACHE_HOME") or os.path.join(os.path.expanduser("~"), ".cache"),
            "board-kit", "agy-mode-auto")
        try:
            with open(cache, encoding="utf-8") as fh:
                if json.load(fh).get("state") == "unavailable":
                    return ["--dangerously-skip-permissions"]
        except (OSError, ValueError, AttributeError):
            pass
    return ["--mode", "auto"]


def part_list(pid):
    return "%s-%s" % (_posts._slug(_posts._kit_config().get("project") or "project"), _posts._slug(pid, 60))


# CL77: a part's start message names one command and no file: resume prints the task (the file in git is a subset of
# it), so a part that opened the file it was pointed to read its task twice. The old form ("Your prompt is
# docs/prompts/<post>.md: ...") is still read by the hooks (PART_LAUNCH), for sessions launched before.
PART_LAUNCH = re.compile(r"^\s*Your prompt is (?:[`\"']?(?:\S*/)?docs/prompts/(?P<file>[\w.-]+)\.md\b|printed by "
                         r"`python3 -I \.kit/kit\.py (?:resume|start) --role part --post (?P<post>[\w.-]+)`)")  # P3.2b: start


def _launch_text(rel):
    """A part's start message: one command, which prints its task and how a part works here (`rel`: its post id, or
    docs/prompts/<post>.md, whose name is the post id). Never the file's path (CL77)."""
    pid = os.path.basename(rel)[:-3] if str(rel).endswith(".md") else str(rel)
    return "Your prompt is printed by `python3 -I .kit/kit.py start --role part --post %s`: run it and do it." % pid


def launch_post(text):
    """The post a part's start message names (either form, PART_LAUNCH), or None."""
    m = PART_LAUNCH.match(str(text or ""))
    return (m.group("file") or m.group("post")) if m else None


def _part_template(cli=None):
    """This platform's part prompt (PLATFORM_RULES['part_template']): its text, or None."""
    kit_dir = os.path.join(K("ROOT"), ".kit")
    for rel in _board_git._rule("part_template", cli):
        cand = os.path.join(kit_dir, rel)
        if os.path.isfile(cand):
            with open(cand, encoding="utf-8") as fh:
                return fh.read()
    return None


HOW_HEAD = "## How you work"


UNDER_CHARS = 160   # signal: the brief keeps a line to 100-200 characters (R18); the whole is one `board_cli.py get` away


def _comments_under(pid, skip=()):
    """[(id, author, first words)] of the comments under post `pid` that are not the part's own: the orchestrator's
    items and designs, a review's findings, his words. Every comment the board holds there, whatever fields it has
    (orch14-ds1-design had no created_at, so no time-filtered read could find it)."""
    out = []
    for i, c in sorted((_all_comments() or {}).items()):
        if not isinstance(c, dict) or str(c.get("post_id") or "") != pid or i in skip or c.get("removed") or c.get("like"):
            continue
        who = str(c.get("from") or c.get("author") or "")
        if who in ("part", "self") or not str(c.get("text") or "").strip():
            continue
        t = " ".join(str(c["text"]).split())
        out.append((i, who or "unknown", t if len(t) <= UNDER_CHARS else t[:UNDER_CHARS].rsplit(" ", 1)[0] + " …"))
    return out


def _fill_part(tpl, pid, doc):
    c = _posts._kit_config()
    orch_doc = _posts._get_post("_orchestrator") or {}
    sources = _posts._as_list(doc.get("sources"))
    src = ("\n".join("- comment `%s`: read it with `python3 -I .kit/board_cli.py get comments %s --out-dir /tmp/src`" % (x, x)
                      for x in sources) if sources else
           "(none named: the task is the orchestrator's; ask under your post if it is unclear)")
    under = _comments_under(pid, set(sources))
    if under:      # DS1 (the owner, 2026-12-12: "How come you missed design comments ?"): items and designs added under
        src += "\n\nUnder your post (each is part of your task; read every one whole before your intent):\n" + "\n".join(
            "- `%s` (%s): %s" % (i, who, text) for i, who, text in under)
    # a source is the owner's comment or a review's (a redirect becomes a step that answers it)
    vals = {"<PART>": str(doc.get("part") or pid), "<TITLE>": str(doc.get("title") or pid), "<TRAIN>": str(doc.get("train") or ""), "<POST_ID>": pid,
            "<AFTER>": (", after `%s`" % doc["parent"]) if doc.get("parent") else "",
            "<TASK>": str(doc.get("task") or doc.get("body") or "").strip() or str(doc.get("title") or pid), "<SOURCES>": src,
            "<ORCH_ID>": _sessions.step_owner(doc, {"_orchestrator": orch_doc})["address"] or "<orchestrator conversationId>",
            # CL38: the session_id a part writes is its real session (a web part: `session_<id>`), worked out by the
            # part's own shell at turn 1; the `<project>-<part>` name only where no session id exists (O54/O55)
            "<SESSION>": "'\"$(python3 -I .kit/kit.py whoami %s-%s)\"'" % (_posts._slug(c.get("project") or "project"), _posts._slug(str(doc.get("part") or pid), 24))}
    for kk, vv in vals.items():
        tpl = tpl.replace(kk, vv)
    return tpl


def _prompt_in_git(path, rel, p):
    """The prompt file: in this checkout, else on the step's branch on origin, else on origin/board-mirror (a fresh web
    clone of the trunk, where launch could not push it). "" when none has it."""
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            return fh.read().strip()
    for ref in [b for b in (p.get("branch"), p.get("work_branch")) if b] + ["board-mirror"]:
        # signal: git's own exit decides; the number only stops a fetch hung on the network
        _common.git("fetch", "-q", "--no-tags", "origin", str(ref), timeout=60, cwd=K("ROOT"))
        r = _common.git("show", "FETCH_HEAD:" + rel, cwd=K("ROOT"))
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
    return ""


def part_prompt(pid, p, cli=None):
    """What a part starts from: its task (docs/prompts/<pid>.md, in git) and how a part works on this platform (the kit's, never
    copied into the file). A file from before 2026-11-25 holds both."""
    rel = "docs/prompts/%s.md" % pid
    path, tpl = os.path.join(K("ROOT"), rel), _part_template(cli)
    task = ""
    if str(p.get("task") or "").strip():       # CL54: the post is where the task is written; the file is its copy
        task = (_render_step_prompt(pid, p, cli=cli, path=path if os.path.isfile(path) else None) or "").strip()
        task = re.sub(r"(?m)^Run `python3 -I \.kit/kit\.py resume --role part[^\n]*\n+", "", task)
    if not task:
        task = _prompt_in_git(path, rel, p)
        # the task in git, without the line that sends a reader of the file here
        task = re.sub(r"(?m)^Run `python3 -I \.kit/kit\.py resume --role part[^\n]*\n+", "", task)
    if not task and p.get("task"):
        task = "## The task\n%s" % str(p["task"]).strip()
    out = [task or "(`%s` is NOT in this clone and the post holds no task: fetch its branch)" % rel]
    if tpl and HOW_HEAD in tpl and HOW_HEAD not in task:
        out += ["", _fill_part(HOW_HEAD + tpl.split(HOW_HEAD, 1)[1], pid, p).strip()]
    return out


def _launch_line(part, rel, model=None, cli=None, post=None):
    c = _posts._kit_config()
    k = c.get("kit") or {}
    lmode = _board_git._rule("launcher", cli)
    mode = permission_mode(k)
    name = "%s-%s" % (_posts._slug(c.get("project") or "project"), _posts._slug(part, 24))
    post = post or (os.path.basename(rel)[:-3] if rel and rel.endswith(".md") else None)
    if lmode == "invoke_subagent":
        agy_model = str(model or ((k.get("roles") or {}).get("part") or {}).get("model") or "inherit")
        if post:   # CL13 / A2: one launch command writes the post, Trains row, runner=agy, branch and prints invoke_subagent
            return "python3 -I .kit/kit.py launch %s%s" % (post, (" --model %s" % agy_model) if agy_model != "inherit" else "")
        return ('invoke_subagent(TypeName="self", Role="Part: %s", Model="%s", Workspace="share", '
                'Prompt="%s")') % (part, agy_model, _launch_text(rel))
    if lmode == "self":
        return ("`python3 -I .kit/kit.py step prompt %s` (the prompt from its post, committed), then work on a branch of its own "
                "from %s (`python3 -I .kit/kit.py resume --role part --post %s`)" % (post or part, rel, post or part))
    model = str(model or ((k.get("claude_cli_roles") or {}).get("part") or {}).get("model") or "inherit")
    if post:   # CL13: one launch command writes the post and the Trains row, then starts the part (CLI or web)
        return "python3 -I .kit/kit.py launch %s%s" % (post, (" --model %s" % model) if model != "inherit" else "")
    gate = "python3 -I .kit/device.py --gate && " if (_board_git._platform_mod.device_cap_gate(cli) and _device() is not None) else ""
    return "%sCLAUDE_CODE_TASK_LIST_ID= KIT_ROLE=part claude --bg -n %s -w %s --permission-mode %s%s \"%s\"" % (
        gate, name, _posts._slug(part, 24), mode, (" --model %s" % model) if model != "inherit" else "", _launch_text(rel).replace("`", "\\`"))


def _render_step_prompt(pid, doc, cli=None, path=None):
    """CL54: the prompt a step's post makes, as text (None: no part template here). The task is written once, on the
    post; this file is generated from it at launch, never edited by hand. Its "What this does differently" is the
    post's `differs`, else the one an older file holds (`path`)."""
    tpl = _part_template(cli)
    if tpl is None:
        return None
    head, sep, _ = tpl.partition(HOW_HEAD)
    if sep:
        first, _, rest = head.partition("\n")
        head = ("%s\n\nRun `python3 -I .kit/kit.py resume --role part --post <POST_ID>`: it prints this and how a part works here. "
                "If it fails or prints STOP, do not start: do what it says.\n%s" % (first, rest))
    text = _fill_part(head.rstrip() + "\n", pid, dict(doc, sources=_posts._as_list(doc.get("sources"))))
    where = step_where(doc)
    if where and "\n## The task" in text:
        text = text.replace("\n## The task", "\n## Where to work\n%s\n\n## The task" % where, 1)
    differs = str(doc.get("differs") or "").strip() or (_index._differs_of({}, path) if path else "")
    if differs:
        text = text.rstrip() + "\n\n" + _index.CIRCLE_HEAD + "\n" + differs + "\n"
    return text


def step_branch(post):
    """CL87: the one branch a step works on: its own (`branch`, which launch and resume's first line use), else the
    branch it was planned from (`work_branch`). A plan made on the orchestrator's `orch-...` branch printed that branch
    under Where to work while resume's first line said to merge origin/<the step's branch>."""
    return str(post.get("branch") or "").strip() or str(post.get("work_branch") or "").strip()


def step_commits(ref, n=6):
    """CL87: (count, [the newest n "<sha> <subject>"]) of `ref`'s commits not on the trunk, read once against the same
    trunk ref (origin/<trunk> when the clone has it). A web clone has no local `main`: `main..ref` failed, read as 0,
    and resume said "no commits ahead of trunk" under the list of them."""
    tref = _launch._trunk_ref()
    base = ["^" + tref] if _launch._git_ok("rev-parse", "-q", "--verify", tref + "^{commit}") else []
    count = _common.git("rev-list", "--count", ref, *base, timeout=10, cwd=K("ROOT")).stdout.strip()
    log = _common.git("log", "--format=%h %s", "-%d" % n, ref, *base, cwd=K("ROOT")).stdout.strip().splitlines()
    return (int(count) if count.isdigit() else len(log)), log


def step_where(post):
    """CL54: where a step works, said first: its repo and branch, with the clone command ('' : the post names no branch).
    R1 and R2 said "clone the repo" with no branch; a session started by hand found the right one only by luck."""
    br = step_branch(post)
    if not br:
        return ""
    repo = str(post.get("repo") or "").strip()
    # CA7: only a bare `owner/name` is GitHub's; any other origin (GitLab, ssh, a local path) is cloned as it is
    url = ("https://github.com/%s" % repo) if re.match(r"^[\w.-]+/[\w.-]+$", repo) else repo
    if not url:
        return "Branch `%s` of this repo: `git fetch origin %s && git checkout %s`." % (br, br, br)
    name = url.rstrip("/").split("/")[-1].replace(".git", "")
    return ("Repo %s, branch `%s`: `git clone -b %s %s && cd %s` (already cloned: `git fetch origin %s && git checkout %s`)."
            % (url.replace("https://github.com/", ""), br, br, url, name, br, br))


def _write_step_prompt(pid, doc, sources, cli=None):
    """docs/prompts/<pid>.md written from the post (the step's task and his words); how a part works is the kit's
    (part_prompt prints it). Never overwrites one that exists: a launch regenerates it (sync_step_prompt)."""
    rel = "docs/prompts/%s.md" % pid
    path = os.path.join(K("ROOT"), rel)
    if os.path.exists(path):
        return rel, False
    text = _render_step_prompt(pid, dict(doc, sources=list(sources)), cli=cli)
    if text is None:
        return None, False
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return rel, True


def _prompt_task(text):
    """The `## The task` section of a prompt, its spaces folded (None: the text has none)."""
    m = re.search(r"(?ms)^## The task[ \t]*\n(.*?)(?=^## |\Z)", text or "")
    return re.sub(r"\s+", " ", m.group(1)).strip() if m else None


def post_task(post, pid=None):
    """CL54: a step's task as its post holds it (the one place it is written)."""
    return str(post.get("task") or post.get("body") or "").strip() or str(post.get("title") or pid or "")


def prompt_drift(pid, post, root=None):
    """CL54: None, or how docs/prompts/<pid>.md differs from its post's task: edited by hand, or the post changed and
    no launch has regenerated it yet."""
    rel = "docs/prompts/%s.md" % pid
    try:
        with open(os.path.join(root or K("ROOT"), rel), encoding="utf-8") as fh:
            have = _prompt_task(fh.read())
    except OSError:
        return None
    want = re.sub(r"\s+", " ", post_task(post, pid)).strip()
    if have is None or not want or have == want:
        return None
    return "%s says a task its post %s does not (%s); a prompt is generated from its post at launch, never edited by hand: " \
           "put the task on the post (or launch again to regenerate the file)" % (rel, pid, _index._short(have, 80))


def sync_step_prompt(pid, post, cli=None, commit=True):
    """CL54: docs/prompts/<pid>.md generated from the post as it is now, and committed (that path only) when it is new
    or differs: the record of what each part was told stays in git, each version its own commit. Returns {rel, written,
    commit, regenerated} or {rel, error}."""
    rel = "docs/prompts/%s.md" % pid
    path = os.path.join(K("ROOT"), rel)
    res = {"rel": rel, "written": False, "commit": None, "regenerated": False}
    if os.path.isfile(path) and not str(post.get("task") or "").strip():
        return res        # a post from before CL54 that holds no task: its file is the task, kept as it is
    text = _render_step_prompt(pid, post, cli=cli, path=path if os.path.isfile(path) else None)
    if text is None:
        return res if os.path.isfile(path) else dict(res, error="no part template here to generate %s from (reinstall the kit)" % rel)
    cur = _checkout._read_text(path) if os.path.isfile(path) else None
    if cur != text:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        res.update(written=True, regenerated=cur is not None)
    if not commit:
        return res
    tracked = _common.git("ls-files", "--error-unmatch", rel, cwd=K("ROOT")).returncode == 0
    if tracked and _common.git("diff", "--quiet", "HEAD", "--", rel, cwd=K("ROOT")).returncode == 0:
        return res
    _common.git("add", "--", rel, cwd=K("ROOT"))
    msg = "prompt(%s): %s from post %s" % (str(post.get("part") or pid), "regenerated, the post changed" if tracked else "generated", pid)
    r = _common.git("commit", "-q", "--no-verify", "-m", msg, "--", rel, cwd=K("ROOT"))
    if r.returncode != 0:
        return dict(res, error="could not commit %s: %s" % (rel, (r.stderr or r.stdout).strip()[:300]))
    res["commit"] = _common.git("rev-parse", "--short", "HEAD", cwd=K("ROOT")).stdout.strip()
    res["regenerated"] = tracked
    return res


def _step_board(train, posts, board=None):
    """CL25: the attached board a step goes on, as (id, its posts), or (None, None) for this repo's own board.
    `board` names it (`step new --board <id>`); else a train this board has no post of, found on exactly one attached
    board (Harmonize's orchestrator plans the kit's `cli` train, which lives under repos/board/ in the Artifact)."""
    own = any(_norm_train(p.get("train")) == _norm_train(train) for k, p in posts.items()
              if not k.startswith("_") and isinstance(p, dict))
    if not board and own:
        return None, None
    try:
        shown, _ = _index._attached_boards()
    except Exception:  # an unreadable attached board never blocks a step on this one
        shown = []
    if board:
        rid = _index._repo_id(board)
        b = next((x for x in shown if x["id"] == rid), None)
        return rid, dict((b or {}).get("posts") or {})
    hits = [b for b in shown if any(_norm_train((p or {}).get("train")) == _norm_train(train)
                                    for p in (b.get("posts") or {}).values() if isinstance(p, dict))]
    return (hits[0]["id"], dict(hits[0]["posts"])) if len(hits) == 1 else (None, None)


# No step count on a train (limit audit, 2026-12-10, docs/cleanup/limit-audit-2026-12-10.md): the 12 matched agy's
# update_steps list, not a measure of trains. A train is one goal and ends when that goal is met (`trains close`,
# trains_autoclose), never at a count.
# measured: 2026-12-04, trains on the board run p50 3.2, p90 11.6 days; 7 of 15 longer than 4 (measure_limits.py trains): the notice
# goes to the long half, with its open steps
TRAIN_MAX_DAYS = 4       # a train open longer than this, with steps still open, says so to the orchestrator
# measured: 2026-12-04, a step branch's longest quiet stretch is 4.1 h, p90 0.41 h (197 checkpoint gaps in git; measure_limits.py
# step_quiet): 24 h never calls a working part gone
STALE_STEP_HOURS = 24    # a step "in progress" with no change for this long: its session is likely gone


def train_record(posts, train):
    """The train's own record, `_train-<id>`: {goal, status open|closed, why}; None for a train started before records."""
    r = posts.get("_train-" + _norm_train(train))
    return r if isinstance(r, dict) else None


def _pillar_for(goal, pillar):
    """P5.2: (pillar id, assigned?, error). A named pillar must be a live one (never a fix); none named: the one the goal
    fits, marked assigned so the brief shows it. No pillars.md yet: whatever was named, unchecked."""
    from kitcore import pillars as _pillars
    from kitcore import landing as _landing
    if pillar and _pillars.banned(pillar):
        return "", False, _pillars.banned(pillar)
    data = _pillars.load(os.path.join(K("ROOT"), _landing._memory_rel()))
    if data is None:
        return _pillars.slug(pillar), False, ""
    if pillar:
        p = _pillars.find(data, pillar)
        if p is None or (p.get("state") or "active") != "active":
            return "", False, "no live pillar %r: one of %s (`kit.py pillars`)" % (pillar, ", ".join(x["id"] for x in _pillars.active(data)))
        return p["id"], False, ""
    m = _pillars.match(data, goal)
    return (m["id"] if m else ""), bool(m), ""


def trains_new(train, goal, db_path=None, pillar=""):
    """`kit.py trains new <id> --goal "..." [--pillar <id>]`: a train is one goal, said in one sentence, that it can
    finish, under one pillar (P5.2)."""
    t = _norm_train(train)
    if not t or not str(goal or "").strip():
        return {"error": "a train needs an id and a goal (--goal \"what is true when it is finished\")"}
    posts = _all_posts(db_path)
    if not posts and _config_sync.BOARD_ERRORS:
        return {"error": "cannot read the board: %s" % _config_sync.BOARD_ERRORS[-1]}
    if train_record(posts, t):
        return {"error": "train %s exists: %s" % (t, train_record(posts, t).get("goal"))}
    pil, assigned, why = _pillar_for(goal, str(pillar or "").strip())
    if why:
        return {"error": why}
    doc = {"title": "Train %s" % t, "kind": "train", "train": t, "goal": str(goal).strip(), "status": "open",
           "column": "info", "from": "orchestrator", "created_at": _now_z()}
    if pil:
        doc["pillar"] = pil
        if assigned:
            doc["pillar_assigned"] = True
    if not _board_write("set", "posts", "_train-" + t, doc):
        return {"error": "the board did not take train %s (is the board server running?)" % t}
    res = {"train": t, "goal": doc["goal"], "ok": True}
    if pil:
        res["pillar"] = pil + (" (assigned from its goal: `--pillar` to choose)" if assigned else "")
    return res


def trains_close(train, why="", db_path=None):
    """`kit.py trains close <id> --why "..."`: no new step goes on it; its open steps stay where they are."""
    t = _norm_train(train)
    posts = _all_posts(db_path)
    if not posts and _config_sync.BOARD_ERRORS:
        return {"error": "cannot read the board: %s" % _config_sync.BOARD_ERRORS[-1]}
    # CA2 (R8, command audit 2026-12-10 § 2): a close is the fact "its goal is met": never without its reason, never
    # with a step still open on it
    if not str(why or "").strip():
        return {"error": "train %s: say why it closes: `kit.py trains close %s --why \"...\"`" % (t, t)}
    still = [q.get("part") or pid for pid, q in train_steps(posts, t) if (not _state.is_closed(q))]
    if still:
        return {"error": "train %s has %d open step(s): %s; finish or drop each first (`kit.py step drop`)" % (
            t, len(still), ", ".join(still[:8]))}
    rec = dict(train_record(posts, t) or {"title": "Train %s" % t, "kind": "train", "train": t, "goal": "",
                                          "column": "info", "created_at": _now_z()})
    rec.update({"status": "closed", "why_closed": str(why).strip(), "closed_at": _now_z()})
    if not _board_write("set", "posts", "_train-" + t, rec):
        return {"error": "the board did not take the close of train %s" % t}
    return {"train": t, "ok": True, "closed": True, "why": str(why).strip()}


def train_check(posts, train):
    """Why a new step may not go on this train ("" when it may): closed, or not started (never its step count)."""
    t = _norm_train(train)
    rec = train_record(posts, t)
    if rec and str(_state.row_status(rec)) == "closed":
        return "train %s is closed (%s): start a train for this goal with `kit.py trains new <id> --goal \"...\"`" % (
            t, rec.get("why_closed") or "its goal is met")
    steps = train_steps(posts, t)
    if not steps and not rec:
        return ("train %s does not exist yet: start it with `kit.py trains new %s --goal \"what is true when it is "
                "finished\"`, then this step" % (t, t))
    return ""


def _age_h(ts, now):
    try:
        a = datetime.strptime(str(ts)[:19], "%Y-%m-%dT%H:%M:%S"); b = datetime.strptime(str(now)[:19], "%Y-%m-%dT%H:%M:%S")
        return (b - a).total_seconds() / 3600
    except ValueError:
        return None


def train_close_reason(posts, train, now=None):
    """LR1: why a train closes by itself ("" when it stays open): its goal is met, every step done and no review due.
    A train that still has an open step never closes by itself, whatever its size or age (the owner, 2026-12-04: closing
    12 of 16, board-data with 2 steps open, was a gap): `train_lines` names it, the orchestrator decides."""
    t = _norm_train(train)
    rec = train_record(posts, t)
    if rec and str(_state.row_status(rec)) == "closed":
        return ""
    steps = train_steps(posts, t)
    if not steps or [q for _, q in steps if (not _state.is_closed(q)) or review_due(q) or review_unjudged(q)]:
        return ""
    return "goal met: its %d step%s done" % (len(steps), "" if len(steps) == 1 else "s")


def review_unjudged(q):
    """LR1 (its review, CR-lr1): a step done but not judged yet: its review started with no verdict, or the verdict
    was redirect (the step is to be redone). Its train's goal is not met until the review says continue (or stop)."""
    verdict = str(q.get("review") or "").strip().lower()
    if verdict == "redirect":
        return True
    started = q.get("review_started") or q.get("review_id") or (verdict.startswith("cr-") and verdict)
    return bool(started) and verdict not in ("continue", "stop")


def train_size_reason(posts, train, now=None):
    """Why a train looks like several goals ("" when it does not): open past TRAIN_MAX_DAYS with steps still open.
    Said in resume, never acted on by itself."""
    t = _norm_train(train)
    rec = train_record(posts, t)
    if rec and str(_state.row_status(rec)) == "closed":
        return ""
    steps = train_steps(posts, t)
    opened = [q for _, q in steps if (not _state.is_closed(q)) or review_due(q)]
    if not opened:
        return ""
    first = min((str(q.get("created_at") or "") for _, q in steps if q.get("created_at")), default="")
    days = (_age_h(first, now or _now_z()) or 0) / 24 if first else 0
    why = []
    if days > TRAIN_MAX_DAYS:
        why.append("open %.1f days (at most %d)" % (days, TRAIN_MAX_DAYS))
    return ("; ".join(why) + "; %d open" % len(opened)) if why else ""


def trains_autoclose(posts, now=None, write=None):
    """LR1: close each train whose goal is met (every step done), by itself, at the orchestrator's resume (the
    owner, 2026-12-04: 7 trains were flagged "close it" and no orchestrator closed one). `write(doc_id, record)` -> bool
    writes the record (default: the board, as `trains close`); `posts` is updated in place so this resume already sees
    the trains closed. A closed train is never written again (one write per train). Returns [(train, why, written)]."""
    if write is None:
        write = lambda doc_id, rec: _board_write("set", "posts", doc_id, rec)
    names = sorted({_norm_train(q.get("train")) for pid, q in posts.items() if isinstance(q, dict) and not pid.startswith("_")
                    and not q.get("removed") and str(q.get("train") or "").strip()})
    done = []
    for t in names:
        rec0 = train_record(posts, t) or {}
        if str(_state.row_status(rec0)) == "closed" and rec0.get("closed_by") == "resume":
            # CR-lr1: a train the kit closed by itself opens again when one of its steps is open or unjudged again (a
            # review's redirect, a step put back): a train closed by hand stays closed
            back = [q.get("part") or i for i, q in train_steps(posts, t)
                    if (not _state.is_closed(q)) or review_due(q) or review_unjudged(q)]
            if back:
                rec = {k: v for k, v in rec0.items() if k not in ("why_closed", "closed_at", "closed_by")}
                rec.update({"status": "open", "reopened_at": now or _now_z(),
                            "why_reopened": "by itself: %s open or not judged" % ", ".join(map(str, back[:4]))})
                ok = bool(write("_train-" + t, rec))
                if ok:
                    posts["_train-" + t] = rec
                done.append((t, "reopened: " + rec["why_reopened"], ok))
            continue
        why = train_close_reason(posts, t, now=now)
        if not why:
            continue
        rec = dict(train_record(posts, t) or {"title": "Train %s" % t, "kind": "train", "train": t, "goal": "",
                                              "column": "info", "created_at": _now_z()})
        rec.update({"status": "closed", "why_closed": "by itself: " + why, "closed_at": now or _now_z(), "closed_by": "resume"})
        ok = bool(write("_train-" + t, rec))
        if ok:
            posts["_train-" + t] = rec
        done.append((t, why, ok))
    return done


def land_closes_trains(db_path=None):
    """P3.2b: land's record step closes each train whose goal its landing met (trains_autoclose), here and once: a
    read (resume) never changes the board. Lines to print."""
    posts = _all_posts(db_path)
    if not posts:
        return []
    closed = trains_autoclose(posts)
    out = autoclose_lines(closed)
    if closed and not db_path:
        out += autoclose_artifact_lines(closed)
    return out


def after_land_lines(m=None):
    """P3.2b: land's record step: the trains it finished close, and an orchestrator's landing renews its lease."""
    out = land_closes_trains()
    if os.environ.get("KIT_ROLE", "").strip().lower() == "orchestrator":
        out += _resume_cmd.lease_lines(m)
    return [x + "\n" for x in out]


def autoclose_lines(closed):
    """What resume says of the trains it closed: once, the resume that closed them."""
    if not closed:
        return []
    out = ["", "## Trains closed (or opened again) by themselves (a closed train's history leaves resume; `kit.py train <train>` still shows it)"]
    for t, why, ok in closed:
        out.append("- train `%s`: %s%s" % (t, why, "" if ok else
                                            " · NOT written (the board refused): `kit.py trains close %s --why \"%s\"`" % (t, why)))
    return out


def part_train_lines(posts, pid, p):
    """LR1: a part's train, from above: its goal, how many steps are done, and where their findings are, read when the
    part builds on one (the finished steps' text was 4.8 of 18.7 KB of M17's resume)."""
    tr = _norm_train(p.get("train") or "")
    if not tr:
        return []
    steps = train_steps(posts, tr)
    done = [q.get("part") or i for i, q in steps if i != pid and _state.post_state(q) == "done"]
    rec = train_record(posts, tr) or {}
    out = ["", "## Your train %s (%d of %d done)" % (tr, len(done), len(steps))]
    if str(rec.get("goal") or "").strip():
        out.append("- goal: %s" % _index._short(rec.get("goal"), 200))
    if done:
        out.append("- what they found, when you build on one: `python3 -I .kit/kit.py train %s --zoom %s` (two lines a "
                   "step), `--sections <PART>` (its bars, check, scripts), `--full <PART>` (all of it); never redo one "
                   "(done: %s)" % (tr, p.get("part") or pid, ", ".join(map(str, done[-12:]))))
    return out


def jit_lines():
    """LR1: resume is the bird's-eye view; what an answer or an act needs is looked up then, from the board and git (the
    owner, 2026-12-04: orchestrator 3 relaunched CN1 and GT1 and started a review twice from post fields it never
    checked)."""
    return ["", "## Look it up just in time (resume is the overview; before you answer or act, read what it needs)",
            "- Before you answer the owner: `python3 -I .kit/kit.py find <his words>` (the board and its history, git, "
            "the chat logs), then the "
            "train of what he asks about: `python3 -I .kit/kit.py train <train> --zoom <part>`.",
            "- Before you launch, relaunch or review a step: check its post against git, `git fetch origin && git log "
            "--oneline %s --grep <PART>` (landed already?) and `kit.py find <PART> review` (a review started "
            "already?): never start again what git or the board shows started." % _launch._trunk_ref()]


def autoclose_artifact_lines(closed, post=None):
    """LR1: on an Artifact board the records resume wrote are on the local copy only: the pinned write of each, so the
    page the owner reads shows them closed (K4). `post(pid)` -> (text, calls) is `artifact_post` (injected in tests)."""
    if not _board_git.artifact_url():
        return []
    post = post or _artifact.artifact_post
    out = []
    for t, _, ok in closed:
        if not ok:
            continue
        try:
            text, calls = post("_train-" + t)
        except Exception as e:  # noqa: BLE001 - said, never hidden
            out.append("- `_train-%s`: no write printed (%s): `python3 -I .kit/kit.py artifact post _train-%s`" % (t, e, t))
            continue
        got = [ln for ln in str(text).splitlines() if ln.startswith("- `%s`" % _board_store.WRITE_TOOL)]
        out += got
        if any('"action": "get"' in ln for ln in got):
            out.append("  then `python3 -I .kit/kit.py artifact post _train-%s`: it prints the write pinned to what it read" % t)
    return (["", "## Send the closed trains to the board page (each call as printed)"] + out) if out else []


def train_lines(posts, now=None):
    """For the orchestrator's resume: trains past their size or age (named, never closed by themselves: LR1), and steps
    "in progress" nobody has touched."""
    now = now or _now_z()
    age_h = lambda ts: _age_h(ts, now)
    names = sorted({_norm_train(q.get("train")) for pid, q in posts.items() if isinstance(q, dict) and not pid.startswith("_")
                    and str(q.get("train") or "").strip()})
    out, stale = [], []
    for t in names:
        why = train_size_reason(posts, t, now=now)
        if why:
            out.append("- train `%s`: %s: drop or finish its open steps (it then closes by itself), or close it "
                       "(`kit.py trains close %s --why ...`) and start one train per goal still open" % (t, why, t))
    for pid, q in sorted(posts.items()):
        if pid.startswith("_") or not isinstance(q, dict) or "progress" not in _state.parse_status(q).raw.lower():
            continue
        h = age_h(q.get("updated_at") or q.get("started_at") or q.get("created_at"))
        on = _state.landed(q, pid).open if h is not None and h > STALE_STEP_HOURS else ""
        if on:                                                                  # RA1: its work landed: say so
            stale.append("- `%s` (%s): \"in progress\" for %d h, its work is on the trunk (at %s): complete it "
                         "(`kit.py step complete %s`) or continue it" % (pid, q.get("part") or pid, h, on[:9], pid))
        elif h is not None and h > STALE_STEP_HOURS:
            stale.append("- `%s` (%s): \"in progress\" with no change for %d h: is its session alive? If not: status "
                         "stalled (continue it from its branch) or complete (its work landed)" % (pid, q.get("part") or pid, h))
    res = []
    if out:
        res += ["", "## Trains that are several goals"] + out
    if stale:
        res += ["", "## Steps marked in progress that nobody is working on"] + stale
    return res


# No piece count (limit audit, 2026-12-10): 6 was the board's own p90, and the 7 steps that held 7 to 19 pieces all
# ended complete or merged (board-mirror). What CL44 showed (14 unrelated items) is unrelated groups of files: that splits.
# signal: the step's own files decide: groups that share no file can run in parallel; past 2 groups the split is
# suggested, never forced
SPLIT_MAX_GROUPS = 2     # more separate groups of files than this: they can run as parallel steps


def split_groups(pieces):
    """The pieces in groups that share files ([[piece n, ...], ...]). A file most pieces name (a hub such as kit.py, when
    4+ pieces) joins nothing: different functions of one big file merge cleanly. A piece naming no file (run the tests, the
    live check) is the whole step's, not a group."""
    ps = [x for x in pieces or [] if isinstance(x, dict)]
    count = {}
    for x in ps:
        for fl in set(x.get("files") or []):
            count[fl] = count.get(fl, 0) + 1
    hub = {fl for fl, c in count.items() if len(ps) >= 4 and c * 2 > len(ps)}
    groups = []                                    # [(set of files, [n])]
    for x in ps:
        fs = set(x.get("files") or []) - hub
        if not fs:
            continue
        hit = [g for g in groups if g[0] & fs]
        merged = (set(fs), [x.get("n")])
        for g in hit:
            merged[0].update(g[0]); merged[1][:0] = g[1]
            groups.remove(g)
        groups.append(merged)
    return [sorted(n for n in g[1] if n is not None) for g in groups], hub


def split_check(pieces):
    """Why a step should be several steps ("" when it is fine): pieces in separate groups of files that parallel parts
    could take side by side (never a piece count). The proposal names the groups."""
    ps = [x for x in pieces or [] if isinstance(x, dict)]
    if not ps:
        return ""
    groups, hub = split_groups(ps)
    if len(groups) <= SPLIT_MAX_GROUPS:
        return ""
    title = {x.get("n"): str(x.get("title") or "")[:50] for x in ps}
    files = {x.get("n"): set(x.get("files") or []) - hub for x in ps}
    rows = ["  - pieces %s: %s%s" % (", ".join(map(str, g)), "; ".join(title[n] for n in g[:3]) + ("; ..." if len(g) > 3 else ""),
                                     (" (%s)" % ", ".join(sorted(set().union(*[files[n] for n in g]))[:4])) if any(files[n] for n in g) else "")
            for g in groups]
    return ("%d pieces in %d separate groups of files (at most %d groups a step): one step per group, run "
            "side by side where memory allows%s:\n%s" % (len(ps), len(groups), SPLIT_MAX_GROUPS,
                                                         (" (shared by most, ignored: %s)" % ", ".join(sorted(hub))) if hub else "",
                                                         "\n".join(rows)))


# ---------------------------------------------------------------- step states (CL28)
# A post's status says more than its column: Harmonize's HL1 (column info, status "done") showed as running, and a held
# part (status "held: waits for VR5") had no state of its own. P1.3a: one vocabulary, kitcore.state.post_state.
BOXES = {"done": "[x]", "closed": "[x]", "held": "[h]", "running": "[~]", "idle": "[ ]"}


def step_box(p):
    """The one tick of a step, in every view (the train view used to tick only the owner's Done column: the same train
    showed 21 open steps there and 6 in resume)."""
    col = str(p.get("column") or "").lower()
    if _state.post_state(p) == "you":
        return "[?]" if col == "question" else "[!]"
    return BOXES[_state.post_state(p)]


def review_due(p):
    """P1.5a: delegated to kitcore.review.review_due."""
    return _review.review_due(p)


def step_brief(pid, p, width=150):
    """A step in two lines: what it is, what it found and what the next one must know."""
    found = _index._short(p.get("verdict") or _compact._first_summary_line(p.get("body")), width)
    nxt = _index._short(p.get("handoff"), 110)
    line = "- %s %s `%s` %s" % (step_box(p), p.get("part") or pid, pid, _index._short(p.get("title"), 60))
    tail = " · next: ".join(x for x in (found, nxt) if x)
    return line + (("\n  " + tail) if tail else "")


def train_steps(posts, train):
    """[(id, post)] of a train's steps, oldest first."""
    rows = [(pid, q) for pid, q in posts.items() if not pid.startswith("_") and isinstance(q, dict) and not q.get("removed")
            and str(q.get("train") or "").strip() and _norm_train(q.get("train")) == _norm_train(train)]
    return sorted(rows, key=lambda x: (str(x[1].get("created_at") or ""), x[0]))


# signal: the caller passes its own limit; this default only cuts what one screen shows, the rest stays readable in
# full (the question posts themselves; 5 are open on the board on 2026-12-04)
def train_questions(posts, pid, post, limit=8):
    """The owner's open questions that bear on a step: on its train, or naming one of its train's parts. A part never
    decides one, and never works past it."""
    parts = {str(q.get("part") or i) for i, q in train_steps(posts, post.get("train") or "")} | {str(post.get("part") or pid)}
    parts = {x for x in parts if re.search(r"\d", x) and len(x) >= 2}        # a bare letter or word is no name
    wr = re.compile(r"(?<![\w-])(%s)(?![\w])" % "|".join(sorted(map(re.escape, parts), key=len, reverse=True))) if parts else None
    out = []
    for i, q in sorted(posts.items()):
        if i == pid or i.startswith("_") or not isinstance(q, dict) or q.get("removed") or q.get("column") != "question" or _state.post_state(q) != "you":
            continue
        same = str(q.get("train") or "").strip() and _norm_train(q["train"]) == _norm_train(post.get("train") or "")
        text = "%s %s" % (q.get("title") or "", str(q.get("body") or "")[:1200])
        if same or (wr and wr.search(text)):
            dflt = q.get("default_option") or ""
            out.append("- `%s` %s%s" % (i, re.sub(r"\s+", " ", str(q.get("title") or i)).strip(), (" · default: " + _index._short(dflt, 60)) if dflt else ""))
    return out[:limit] + (["- (%d more: `kit.py resume`)" % (len(out) - limit)] if len(out) > limit else [])


def found_so_far(posts, train, skip=None, last=8):
    """The last finished steps of a train, briefly, and how many came before them."""
    rows = [(pid, q) for pid, q in train_steps(posts, train) if pid != skip and _state.post_state(q) == "done"
            and (q.get("verdict") or q.get("body"))]
    if not rows:
        return []
    out = [step_brief(pid, q) for pid, q in rows[-last:]]
    if len(rows) > last:
        out.append("- (%d earlier: `python3 -I .kit/kit.py train %s --brief`)" % (len(rows) - last, _norm_train(train)))
    return out
