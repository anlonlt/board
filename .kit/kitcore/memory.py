"""kitcore.memory: the memory's review and conflicts, lessons kept and replaced, real-project areas, principles per role, the design check and the routing of the ledger."""
import glob
import json
import os
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from kitcore import board_store as _board_store
from kitcore import common as _common
from kitcore import doctor as _doctor
from kitcore import resume_delta as _resume_delta
from kitcore import state as _state
from kitcore.landing import K
from kitcore import config_sync as _config_sync
from kitcore import compact as _compact
from kitcore import artifact as _artifact
from kitcore import index as _index
from kitcore import guide as _guide
from kitcore import board_git as _board_git
from kitcore import platform as _platform_mod
from kitcore import posts as _posts
from kitcore import steps as _steps


# ---------------------------------------------------------------- M8: replacing and forgetting in memory
# measured: 2026-12-04, the memory's oldest commit is 2026-12-01 and the repo's 2026-11-26 (git): no entry is 90 days
# old, so this has fired 0 times; an entry with a check is judged by its check (M7), this lists only the unchecked
# ones
MEMORY_REVIEW_DAYS = 90
MEMORY_REVIEW_POST = "q-memory-to-review"


def _memory_review_days():
    mem = (_posts._kit_config().get("kit") or {}).get("memory") or {}
    try:
        return int(mem.get("review_days", MEMORY_REVIEW_DAYS))
    except (TypeError, ValueError):
        return MEMORY_REVIEW_DAYS


def _lesson_file(lid):
    """(path, lines, start, end) of the file holding lesson `lid`'s section, or None."""
    for p in _resume_delta._kit_lessons_paths():
        try:
            with open(p, encoding="utf-8") as fh:
                lines = fh.read().split("\n")
        except OSError:
            continue
        for i, line in enumerate(lines):
            m = _resume_delta.LESSON_HEAD.match(line)
            if m and m.group(1) == lid:
                j = next((k for k in range(i + 1, len(lines)) if _resume_delta.LESSON_HEAD.match(lines[k])), len(lines))
                return p, lines, i, j
    return None


def _write_lines(path, lines):
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines))


def _set_lesson_key(lid, key, value):
    """Put `key: value` among lesson `lid`'s meta lines (replacing one there). False: no file of the memory holds it."""
    hit = _lesson_file(lid)
    if not hit:
        return False
    p, lines, i, j = hit
    k = i + 1
    while k < j and re.match(r"^(roles|files|from|where|replaces|replaced_by|confirmed)\s*:", lines[k].strip(), re.I):
        if lines[k].strip().lower().startswith(key + ":"):
            lines[k] = "%s: %s" % (key, value)
            _write_lines(p, lines)
            return True
        k += 1
    lines.insert(k, "%s: %s" % (key, value))
    _write_lines(p, lines)
    return True


def memory_replace(winner, loser):
    """`winner` stays, `loser` leaves the memory for the archive with `replaced_by: winner` (a lesson or a ledger entry
    either side). A lesson leaves its file (the installed .kit/lessons.md keeps its text but `all_lessons` skips it)."""
    if not winner or not loser or winner == loser:
        return {"error": "replace needs two different ids: the one that wins, then the one that goes"}
    led, mdir = _load_ledger_mod(), _artifact._resolve_memory_dir()
    ledger_ids = {e["id"] for e in led.load_entries(mdir)} if led else set()
    lessons = {x["id"] for x in _resume_delta.all_lessons()}
    if winner not in ledger_ids | lessons:
        return {"error": "%s: no live lesson or ledger entry has that id" % winner}
    if loser in ledger_ids and winner in ledger_ids:
        return led.replace(mdir, winner, loser)
    if loser in ledger_ids:                                          # a lesson wins over a ledger row
        entries = led.load_entries(mdir)
        led._retire(mdir, entries, loser, winner)
        led.save_entries(mdir, entries)
    elif loser in lessons:
        hit = _lesson_file(loser)
        if not hit:
            return {"error": "%s: its file was not found" % loser}
        p, lines, i, j = hit
        section = [l for l in lines[i:j]]
        while section and not section[-1].strip():
            section.pop()
        section.insert(1, "replaced_by: %s" % winner)
        installed = os.path.normpath(p) == os.path.normpath(os.path.join(K("ROOT"), ".kit", "lessons.md")) and not _doctor._is_kit_source_repo(K("ROOT"))
        rest = lines[:i] + lines[j:]
        if not installed and not any(l.strip() for l in rest) and \
                os.path.realpath(p).startswith(os.path.realpath(_artifact._resolve_memory_dir()) + os.sep):
            os.remove(p)                                             # a memory file that held only it
        elif not installed:                                          # the kit's update would put it back: the archive hides it
            _write_lines(p, rest)
        arch = _resume_delta._lessons_archive()
        os.makedirs(os.path.dirname(arch), exist_ok=True)
        old = open(arch, encoding="utf-8").read().rstrip("\n") if os.path.isfile(arch) else \
            "# Lessons archive (replaced, each with its successor)"
        with open(arch, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(old + "\n\n" + "\n".join(section) + "\n")
    else:
        return {"error": "%s: no live lesson or ledger entry has that id" % loser}
    if winner in lessons:
        _set_lesson_key(winner, "replaces", loser)
    else:
        entries = led.load_entries(mdir)
        for e in entries:
            if e["id"] == winner:
                e["replaces"] = loser
        led.save_entries(mdir, entries)
    return {"ok": True, "kept": winner, "archived": loser}


def _blame_dates(path):
    """{line number: commit date (YYYY-MM-DD)} for a file, from one `git blame`; {} outside git."""
    r = _common.git("blame", "--line-porcelain", "--", os.path.relpath(path, K("ROOT")), cwd=K("ROOT"))
    out, n, when = {}, 0, ""
    for line in r.stdout.splitlines() if r.returncode == 0 else []:
        m = re.match(r"^[0-9a-f]{40} \d+ (\d+)", line)
        if m:
            n = int(m.group(1))
        elif line.startswith("committer-time "):
            when = datetime.fromtimestamp(int(line.split()[1]), tz=timezone.utc).strftime("%Y-%m-%d")
        elif line.startswith("\t"):
            out[n] = when
    return out


def memory_items():
    """Every live entry of the memory, lessons and ledger rows alike, as {id, text, files, theme, source, confirmed}:
    `confirmed` is its `confirmed:` date, else the date its `from:` names, else the day git last touched its heading."""
    out, blames = [], {}
    for x in _resume_delta.all_lessons():
        when = x.get("confirmed") or (x["from"] if re.search(r"\d{4}-\d{2}-\d{2}", x.get("from") or "") else "")
        if not when:
            p = os.path.join(K("ROOT"), x["source"])
            if p not in blames:
                blames[p] = _blame_dates(p)
            when = blames[p].get(x.get("line") or 0, "")
            if not when and os.path.isfile(p):                       # not committed yet: the day the file was written
                when = datetime.fromtimestamp(os.path.getmtime(p), tz=timezone.utc).strftime("%Y-%m-%d")
        out.append({"id": x["id"], "text": "%s. %s" % (x["title"], x["text"]), "files": x["files"], "theme": "",
                    "source": x["source"], "confirmed": when, "kind": "lesson"})
    led = _load_ledger_mod()
    if led:
        out += [dict(i, kind="ledger", source=os.path.relpath(i["source"], K("ROOT")) if i["source"] else "")
                for i in led.entry_items(led.load_entries(_artifact._resolve_memory_dir(), kit_root=K("ROOT")))]
    return out


def _guide_paths():
    """The guides and memory files that may say what ranks first: CLAUDE.md, AGENTS.md and the other top-level .md,
    docs/ (not the prompts), the kit's own guides (kit/ in the kit's repo, .kit/ in a project), the memory's .md."""
    ps = glob.glob(os.path.join(K("ROOT"), "*.md"))
    ps += [p for p in glob.glob(os.path.join(K("ROOT"), "docs", "**", "*.md"), recursive=True)
           if os.sep + "prompts" + os.sep not in p and os.sep + "posts" + os.sep not in p]
    kit_dir = os.path.join(K("ROOT"), "kit") if _doctor._is_kit_source_repo(K("ROOT")) else os.path.join(K("ROOT"), ".kit")
    ps += glob.glob(os.path.join(kit_dir, "*.md")) + glob.glob(os.path.join(kit_dir, "skills", "**", "*.md"), recursive=True)
    mdir = _artifact._resolve_memory_dir()
    ps += [p for p in glob.glob(os.path.join(mdir, "**", "*.md"), recursive=True) if os.sep + "archive" + os.sep not in p]
    return sorted(set(ps))


def memory_conflicts():
    """What the memory says twice in disagreement: [{kind, ids|where, why, ask}] (M8). `contradiction`: two live entries
    on the same subject, opposite verbs or one setting with two values; `still-live`: an entry another names in
    `replaces:`; `authority`: two docs each ranking first; `repeat`: one authority claimed in several files."""
    led = _load_ledger_mod()
    if not led:
        return []
    items = memory_items()
    out = []
    live = {i["id"] for i in items}
    for x in _resume_delta.all_lessons():
        if x.get("replaces") and x["replaces"] in live:
            out.append({"kind": "still-live", "ids": [x["id"], x["replaces"]],
                        "why": "%s replaces %s, which is still live" % (x["id"], x["replaces"]),
                        "ask": "python3 -I .kit/kit.py lessons replace %s %s" % (x["id"], x["replaces"])})
    for c in led.contradictions(items):
        out.append({"kind": "contradiction", "ids": [c["a"], c["b"]], "why": c["why"],
                    "where": [c["a_source"], c["b_source"]],
                    "ask": "which one wins? `python3 -I .kit/kit.py lessons replace %s %s` (%s wins) or `... replace %s %s`"
                           % (c["a"], c["b"], c["a"], c["b"], c["a"])})
    for c in led.authority_conflicts(led.authority_claims(_guide_paths(), root=K("ROOT"))):
        out.append({"kind": "authority" if c["kind"] == "conflict" else "repeat", "where": c["where"], "why": c["why"],
                    "ask": "which one ranks first? Keep that claim in one file, the others point to it"})
    return out


def memory_stale(days=None):
    days = _memory_review_days() if days is None else int(days)
    led = _load_ledger_mod()
    return days, (led.stale(memory_items(), days) if led else [])


def memory_keep(eid):
    """`eid` still holds: a lesson gets `confirmed: <today>`, a ledger row `confirmed_at`."""
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if any(x["id"] == eid for x in _resume_delta.all_lessons()):
        return {"ok": True, "entry": eid, "confirmed": today} if _set_lesson_key(eid, "confirmed", today) else \
            {"error": "%s: its file was not found" % eid}
    led = _load_ledger_mod()
    return led.keep(_artifact._resolve_memory_dir(), eid) if led else {"error": "ledger.py not found"}


def memory_review_post(days=None, db_path=None):
    """The entries nobody confirmed for more than `days` days, as one question post on the board (kept, not doubled:
    an open one is updated). Nothing is deleted: the default is to keep them."""
    days, old = memory_stale(days)
    if not old:
        return {"ok": True, "post": None, "count": 0, "days": days}
    body = ("%d memory entries nobody confirmed for more than %d days (kit config `kit.memory.review_days`). Nothing "
            "leaves the memory unless you say so.\n\n" % (len(old), days)) + "\n".join(
        "- **%s** (%s, %s): %s. Still true: `python3 -I .kit/kit.py lessons keep %s`; replaced: `python3 -I .kit/kit.py "
        "lessons replace <new> %s`" % (i["id"], i["source"] or i["kind"], ("%d days" % i["age"]) if i["age"] is not None
                                        else "never dated", _index._short(i["text"], 110), i["id"], i["id"]) for i in old)
    title = "Memory to review: %d entries unconfirmed for %d+ days" % (len(old), days)
    cur = _steps._all_posts(db_path).get(MEMORY_REVIEW_POST)
    if cur and (_state.parse_status(cur).raw or "open") == "open":
        ok = _steps._board_write("update", "posts", MEMORY_REVIEW_POST, {"title": title, "body": body, "updated_at": _steps._now_z()})
        return {"ok": ok, "post": MEMORY_REVIEW_POST, "count": len(old), "days": days, "updated": True}
    deadline = (datetime.now(timezone.utc) + timedelta(days=7)).strftime("%Y-%m-%d")
    g = _posts._post_gate()
    doc = {"title": title, "body": body, "kind": "question", "column": "question", "options": ["Keep them all", "Review each"],
           "default_option": "Keep them all", "deadline": deadline, "status": "open", "priority": 2, "train": "memory",
           "from": "orchestrator", "created_at": _steps._now_z(), "needs": "direction"}
    err = g.check_post("q", doc, None, _posts._kit_config())[2] if g else None
    if err:
        return {"error": err}
    ok = _steps._board_write("set", "posts", MEMORY_REVIEW_POST, doc)
    return {"ok": ok, "post": MEMORY_REVIEW_POST, "count": len(old), "days": days} if ok else \
        {"error": "the board did not take it (is the board server running?)"}


def memory_check_text(days=None):
    """`kit.py lessons check`'s report: refused lessons, then what disagrees (each with the question it asks), then the
    count of entries waiting for a review."""
    out = ["REFUSED: " + e for e in _resume_delta.lessons_check()]
    for c in memory_conflicts():
        label = {"contradiction": "CONTRADICTS", "still-live": "STILL LIVE", "authority": "AUTHORITY", "repeat": "SAID TWICE"}[c["kind"]]
        out.append("%s: %s. %s" % (label, c["why"], c["ask"][:1].upper() + c["ask"][1:]))
    days, old = memory_stale(days)
    if old:
        out.append("REVIEW: %d entries unconfirmed for more than %d days (%s): `python3 -I .kit/kit.py lessons review --post` "
                   "lists them on the board" % (len(old), days, ", ".join(i["id"] for i in old[:8]) + (", ..." if len(old) > 8 else "")))
    return out


def _changed_files(root=None, base=None):
    """The files this branch changes against the trunk (committed and not)."""
    if root is None:
        root = K("ROOT")
    files = set()
    trunk = _common.trunk()
    for ref in ([base] if base else []) + ["origin/" + trunk, trunk, "origin/main", "origin/master", "main"]:
        r = _common.git("merge-base", "HEAD", ref, cwd=root)
        if r.returncode == 0 and r.stdout.strip():
            d = _common.git("diff", "--name-only", r.stdout.strip(), cwd=root)
            files.update(x for x in d.stdout.splitlines() if x)
            break
    st = _common.git("status", "--porcelain", cwd=root).stdout
    files.update(l[3:].split(" -> ")[-1] for l in st.splitlines() if len(l) > 3)
    return sorted(files)


def real_project_areas(root=None, base=None):
    """Which of compact, install, resume, hooks, artifact this branch's change touches: by file (install.py,
    kit/hooks/, kit_artifact_sync.py...) and by the functions its diff of scripts/kit.py and kit/kitcore/ changes."""
    if root is None:
        root = K("ROOT")
    hit = set()
    files = _changed_files(root, base)
    for f in files:
        fl = f.lower()
        if fl.startswith("tests/") or fl.startswith("docs/"):
            continue
        for a in _resume_delta.REAL_PROJECT_AREAS:
            if a in fl:
                hit.add(a)
    if any(f.endswith("kit.py") or "kitcore/" in f for f in files):       # P3.4: kit's code is in kit/kitcore/ too
        r = _common.git("diff", "-U0", "origin/main", "--", "scripts/kit.py", ".kit/kit.py", "kit/kitcore", ".kit/kitcore",
                        cwd=root)
        for m in re.finditer(r"^@@[^@]*@@\s*def\s+(\w+)|^[+-]\s*def\s+(\w+)", r.stdout, re.M):
            name = (m.group(1) or m.group(2) or "").lower()
            for a in _resume_delta.REAL_PROJECT_AREAS:
                if a in name:
                    hit.add(a)
    return sorted(hit)


def check_real_project(p, root=None):
    """A post whose change touches compact, install, resume, hooks or artifact names a dry run on a real project:
    `real_project: {project, command, output}` (or a list of them), the command run in a clone of that project and
    what it printed. Who runs it comes from PLATFORM_RULES['real_project_run']."""
    if root is None:
        root = K("ROOT")
    areas = real_project_areas(root)
    if not areas:
        return []
    rp = p.get("real_project")
    rows = rp if isinstance(rp, list) else [rp] if rp else []
    good = [r for r in rows if isinstance(r, dict) and str(r.get("project") or "").strip()
            and str(r.get("command") or "").strip() and str(r.get("output") or "").strip()]
    if good:
        return []
    cons = ", ".join(c.get("github") or c.get("name") for c in consumers()) or "a project that uses the kit"
    who = _platform_mod.real_project_mode()
    if who == "orchestrator":
        return ["real_project: your change touches %s; the run on a real project (%s) is pending: the orchestrator runs it "
                "from its session (it holds both repos) and writes {\"project\", \"command\", \"output\"} in the post's "
                "real_project; a part never attaches a repo (CL38)" % (", ".join(areas), cons)]
    if who == "part":
        return ["real_project: your change touches %s; run the changed command on %s in a scratch local clone or read-only "
                "(never push) and write {\"project\", \"command\", \"output\"} in the post's real_project "
                "(`python3 -I .kit/board_cli.py update posts <post> --data '{\"real_project\": ...}'`) before Done"
                % (", ".join(areas), cons)]
    return ["real_project: your change touches %s; the dry run on a real project (%s) is pending: run it in a local clone "
            "(never push) and write {\"project\", \"command\", \"output\"} in the post's real_project"
            % (", ".join(areas), cons)]


def consumers(extra=None):
    """The projects a kit step is tested on (config kit.consumers: [{name, github, check}]), plus `extra` (the project
    that launched it)."""
    k = _posts._kit_config().get("kit") or {}
    out, seen = [], set()
    for c in list(k.get("consumers") or []) + list(extra or []):
        if isinstance(c, str):
            c = {"github": c}
        if not isinstance(c, dict):
            continue
        gh = str(c.get("github") or "").replace("https://github.com/", "").strip("/")
        key = (gh or str(c.get("name") or "")).lower()
        if key and key not in seen:
            seen.add(key)
            out.append(dict(c, github=gh, name=str(c.get("name") or gh.split("/")[-1])))
    return out


def _my_post(posts, post=None):
    """A part's own post: named, else KIT_POST, else the one whose branch is this branch (or whose part this branch
    names)."""
    if post:
        return post if post in posts else None
    mine, _ = _guide._own_step()                       # CL50: the worktree's recorded step first; KIT_POST only when it agrees
    if mine in posts:
        return mine
    br = _common.git("branch", "--show-current", cwd=K("ROOT")).stdout.strip().lower()
    if not br:
        return None
    hits = [pid for pid, p in posts.items() if isinstance(p, dict) and str(p.get("branch") or "").lower() == br]
    if not hits:
        hits = [pid for pid, p in posts.items() if isinstance(p, dict) and not pid.startswith("_") and (
            pid.lower() in br or (p.get("part") and re.search(r"(^|[-/_])%s($|[-/_])" % re.escape(_posts._slug(str(p["part"]), 24)), br)))]
    return hits[0] if len(hits) == 1 else None


def _acceptance(rel, post=None):
    """The acceptance lines of a step's task (`Acceptance:` or `bars`), for its review: from its post (CL54), else its prompt."""
    text = str((post or {}).get("task") or "").strip()
    if not text:
        try:
            with open(os.path.join(K("ROOT"), rel), encoding="utf-8") as fh:
                text = fh.read()
        except OSError:
            return []
    task = text.split("## How you work")[0]
    out = [l.strip() for l in task.splitlines() if re.match(r"^\s*(acceptance|bars?|must)\b", l.strip(), re.I)]
    return out


def _test_command():
    k = _posts._kit_config().get("kit") or {}
    if k.get("test_command"):
        return str(k["test_command"])
    for c in ("scripts/run_all_tests.py",):
        if os.path.isfile(os.path.join(K("ROOT"), c)):
            return "python3 -I .kit/device.py run --kind tests -- python3 %s --keep-going" % c   # TS1: never --all
    return "(none set: kit.test_command in .kit/config.json; the project's AGENTS.md names its tests)"


def _launch_workflow():
    """The orchestrator's launch workflow for its platform (read from PLATFORM_RULES), attached-board steps included."""
    pl = _board_git._platform()
    lmode = _board_git._rule("launcher", pl)
    tlist = _board_git._rule("task_list", pl)
    art = _platform_mod.has("board_io", "artifact_mcp", pl)
    cards_mode = _platform_mod.caps(pl, probe_local_board=False)["cards_builder"]
    alone = lmode == "self"
    head = {"create_session": "web: Claude Code on the web", "claude_bg": "claude", "invoke_subagent": "agy"}.get(
        lmode, "%s: no session can be started here" % pl)
    lines = ["## How you launch (%s)" % head]
    lines.append("1. Plan: %s`python3 -I .kit/kit.py step new --train T --part P --title ... --task-file F`: the task is written once, "
                 "on the post; its prompt is generated from the post at launch and committed (CL54): to change a task, edit the post only."
                 % ("TaskCreate {train, part} (the hook writes the post) or " if tlist == "claude_tasks" else ""))
    if lmode == "create_session":
        lines.append("2. `python3 -I .kit/kit.py launch <post>`: it marks the post and prints the `create_session` call "
                     "(claude-code-remote); make it, then `python3 -I .kit/kit.py launch <post> --session-id <its id>`.")
    elif alone:
        lines.append("2. You do the step yourself, from its prompt, on a branch of its own.")
    elif lmode == "invoke_subagent":
        lines.append("2. `python3 -I .kit/kit.py launch <post>`: it generates the prompt from the post, checks the device cap "
                     "(past it the step waits planned), prepares or adopts the branch, marks the post (`runner: \"agy\"`), "
                     "and prints the `invoke_subagent` call to make.")
    else:
        lines.append("2. `python3 -I .kit/kit.py launch <post>`: it marks the post and starts `claude --bg` in a worktree "
                     "(the device cap refuses past it: the step waits planned).")
    if _resume_delta._attaches_repos():
        real_note = (" The session never attaches a repo (CL38): the real-project run on the projects it tests on is yours."
                     if _platform_mod.real_project_mode(pl) == "orchestrator" else "")
        lines.append("3. A step on an attached board (another repo's train, e.g. the kit's `cli`): the same command from here. "
                 "launch finds the post on that board and runs the launch in that repo's clone next to this one (missing: it "
                 "says the `git clone`); that clone starts no seeded board and never auto-pushes a board-mirror. A public board is "
                 "cloned read-only, nothing to attach: when its push is refused, the create_session call launch prints carries the "
                 "prompt's text (CL40)." + real_note)
    if art and (_resume_delta._attaches_repos() or _board_git.attached_board()):
        lines.append("4. With an Artifact board (yours or an attached one), make the %s update launch prints (the post's own pinned write, CL91)."
                     % _board_store.WRITE_TOOL)
    if cards_mode == "agent":
        lines.append("5. Cards (`_dashboard`, `_trains`): rebuild with the `kit-cards` agent at each launch and Done.")
    else:
        lines.append("5. Cards (`_dashboard`, `_trains`): the local board server rebuilds them on each write (`python3 -I .kit/kit.py cards` checks them and lists sessions to archive).")
    lines.append("6. Done%s: `kit.py done <post>` must say OK%s; then %s: %s."
                 % ("" if alone else " comes as a message",
                    " (a change to compact, install, resume, hooks or artifact needs its real-project dry run)" if _resume_delta._attaches_repos() else "",
                    "TaskUpdate completed" if tlist == "claude_tasks" else "`python3 -I .kit/kit.py step complete <post>`",
                    "its review's prompt is written (`.kit/run`), and nothing else here can run it" if alone else "its review starts by itself"))
    if _board_git._rule("long_calls", pl) == "background":
        lines.append("7. " + _guide.BACKGROUND_FORM)
    return lines[:1] + [re.sub(r"^\d+\.", "%d." % n, x) for n, x in enumerate(lines[1:], 1)]


def principles_for(role, train=None):
    """The hook point a principles file plugs into (CL32; its format and flow are CL34's): lines of
    <memory>/principles.md whose `scope:` is all, this role, or this train. No file: nothing."""
    p = os.path.join(_artifact._resolve_memory_dir(), "principles.md")
    try:
        with open(p, encoding="utf-8") as fh:
            lines = [l.rstrip() for l in fh if l.strip().startswith(("-", "*"))]
    except OSError:
        return []
    out = []
    for l in lines:
        m = re.search(r"scope:\s*([\w ,.-]+)", l, re.I)
        scopes = {x.strip().lower() for x in re.split(r"[,\s]+", m.group(1)) if x.strip()} if m else {"all"}
        if scopes & {"all", role, str(train or "").lower()} - {""}:
            out.append(l)
    return out


def _carte_entry_cmd(a):
    """P3.3c: `kit.py carte add|confirm`: what the scan cannot see goes into workflow.md with its check (M3/M9/MAP5)."""
    from kitcore import carte_entries
    root = os.path.abspath(a.root or K("ROOT"))
    try:
        if a.action == "confirm":
            tid = a.id_ or a.id
            if not tid:
                raise ValueError("carte confirm needs the entry's id")
            carte_entries.confirm(root, tid, a.date, a.probe)
            print("confirmed %s on %s in %s" % (tid, (a.date or "today"), carte_entries.workflow_rel(root)))
            return 0
        tid = a.id or a.id_
        if not tid:
            raise ValueError("carte add needs --id")
        try:
            check = json.loads(a.check) if a.check else {}
            links = [json.loads(x) for x in a.link]
        except ValueError as e:
            raise ValueError("--check and --link take JSON (%s)" % e)
        thing = {"id": tid, "kind": a.kind, "name": a.name or tid, "check": check}
        carte_entries.add(root, thing, links)
        print("added %s to %s" % (tid, carte_entries.workflow_rel(root)))
        return 0
    except ValueError as e:
        print("refused: %s" % e)
        return 1


def _carte_flow_cmd(a):
    """P3.3d: `kit.py carte flow <point>`: the walk, the leak first; exit 1 on a leak, 2 on a point the carte lacks."""
    from kitcore import carte_flow
    if not a.id_:
        print("STOP: a starting point (a thing, a file, a route). `kit.py carte` lists the modules.")
        return 2
    posts = None
    if a.memory:
        try:
            from kitcore import steps as _steps
            posts = [dict(d, id=i) for i, d in (_steps._all_posts() or {}).items()]
        except Exception:  # noqa: BLE001 - no board here: the ledger's joints alone
            posts = None
    res = carte_flow.flow(a.root or K("ROOT"), a.id_, to=a.to, depth=a.depth or 2, run=not a.no_run,
                          memory=a.memory, posts=posts)
    print(json.dumps(res, indent=1, ensure_ascii=False, default=list) if a.json else carte_flow.render_flow(res))
    return 2 if res["unknown"] is not None else (1 if res["leak"] else 0)


def _carte_cmd(a):
    """P3.3: `kit.py carte`: one-line-per-module index via kitcore.blueprint (replaces kit.py map)."""
    if getattr(a, "action", None) == "flow":
        return _carte_flow_cmd(a)
    if getattr(a, "action", None):
        return _carte_entry_cmd(a)
    from kitcore import blueprint
    out = blueprint.carte(root=a.root or K("ROOT"), include_external=getattr(a, "external", False))
    if out:
        sys.stdout.write(out)
    return 0


def scan_fix_commits(since=None, root=None):
    """M10: the commits that say which kind of bug they fix (`Fix-kind: <kind>` in the message) go into the ledger, once
    each; {ok, recorded, unnamed}: `unnamed` the commits that say they fix a bug without naming its kind. `since`: a ref
    (default: this branch's own commits, from where it left the trunk)."""
    if root is None:
        root = K("ROOT")
    led = _load_ledger_mod()
    if led is None or not hasattr(led, "commit_fixes"):
        return {"error": "ledger.py has no fix kinds (an old copy)"}
    base = since
    if not base:
        trunk = _common.trunk()
        for ref in ("origin/" + trunk, trunk):
            r = _common.git("merge-base", "HEAD", ref, cwd=root)
            if r.returncode == 0 and r.stdout.strip():
                base = r.stdout.strip()
                break
    if not base:
        return {"ok": True, "recorded": [], "unnamed": [], "why": "no trunk to start from: --since <ref>"}
    r = _common.git("log", "--format=%H%x1f%B%x1e", "%s..HEAD" % base, cwd=root)
    if r.returncode != 0:
        return {"error": "git log %s..HEAD: %s" % (base, (r.stderr or "").strip()[:200])}
    named, unnamed = led.commit_fixes(r.stdout)
    rec = []
    for sha, kind, subject in named:
        res = led.record_fix(_artifact._resolve_memory_dir(), kind, subject, "commit " + sha[:9])
        if res.get("error"):
            return res
        if not res.get("existing"):
            rec.append(res["entry"]["id"])
    return {"ok": True, "recorded": rec, "unnamed": [{"commit": sha[:9], "subject": subj[:100]} for sha, subj in unnamed]}


class _DesignSteps(dict):
    """The board's steps as `ledger.theme_state` reads them, {post: {complete, active_at, branch}}, the git part (the
    last commit on the step's branch) read only for the posts a design names."""
    def __init__(self, posts, root=None):
        if root is None:
            root = K("ROOT")
        super().__init__()
        self._posts, self._root = posts or {}, root

    def get(self, pid, default=None):
        pid = str(pid or "").strip()
        if pid in self:
            return dict.get(self, pid)
        p = self._posts.get(pid)
        if not isinstance(p, dict):
            return default
        pr = p.get("proof") if isinstance(p.get("proof"), dict) else {}
        branch = str(p.get("work_branch") or p.get("branch") or pr.get("branch") or "").strip()
        status = _state.parse_status(p).raw.lower()
        done = bool(p.get("landed")) or any(status.startswith(x) for x in ("complete", "done", "closed", "landed", "answered"))
        cp = p.get("checkpoint") if isinstance(p.get("checkpoint"), dict) else {}
        times = [str(cp.get("at") or ""), str(p.get("started_at") or ""), str(p.get("created_at") or "")]
        if branch and branch not in ("main", "master"):
            for ref in ("origin/" + branch, "wip/" + branch, "origin/wip/" + branch, branch):
                r = _common.git("log", "-1", "--format=%cI", ref, text=True, cwd=self._root)
                if r.returncode == 0 and r.stdout.strip():
                    times.append(_commit_iso(r.stdout.strip()))
        st = {"complete": done, "active_at": max([t for t in times if t] or [""]), "branch": branch}
        self[pid] = st
        return st


def _commit_iso(v):
    try:
        return datetime.fromisoformat(v.replace("Z", "+00:00")).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return ""


def design_steps(db_path=None):
    """EM1: the board's steps for the design gate (an empty board: no step is known, so only a design under 24 h is
    pending)."""
    try:
        return _DesignSteps(_steps._all_posts(db_path))
    except Exception:  # noqa: BLE001 - no board here: every design step reads as missing
        return _DesignSteps({})


def design_check_command(spec):
    """The command `ledger design` proves under a break: the ledger's own run-check of `spec`, from the copy's root."""
    led_file = next((p for p in (os.path.join(K("ROOT"), ".kit", "ledger.py"), os.path.join(K("ROOT"), "kit", "ledger.py"),
                                 os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(K("__file__")))), "kit", "ledger.py"))
                     if os.path.isfile(p)), "kit/ledger.py")
    import shlex
    return " ".join(shlex.quote(x) for x in (sys.executable, "-I", "-B", led_file, "run-check", spec))


# signal: the call's own exit decides; the timeout only stops a call that hangs; a design's check is one test or less,
# and a suite is stopped at 600 s
def prove_design_check(spec, breaks, branch="", root=None, timeout=900):
    """EM1: (proof, errors) of a design's check: it exists on main or the step's branch (and a test is one the suites
    run), passes there, and fails once `breaks` is applied, in a throwaway copy (done's machinery). proof: '<sha> <ref>'."""
    if root is None:
        root = K("ROOT")
    led = _load_ledger_mod()
    why = led.check_error(spec)
    if why or not led.check_specs(spec):
        return "", [why or "--check names no check: test:<file>[::Class.test], hook:<name>, code:<file>#<text>, refusal:<file>#<text>"]
    if not _posts._as_command(breaks):
        return "", ["--breaks: a command that breaks what the check guards (a manual break proves nothing to a gate)"]
    ref, why = led.where_check(root, spec, branch)
    if ref is None:
        return "", ["--check %s: %s" % (spec, why)]
    err, notes = _posts.prove_check({"check": design_check_command(spec), "breaks": breaks}, root=root, timeout=timeout, ref=ref or None)
    if err:
        return "", err
    sha = ""
    if ref:
        r = _common.git("rev-parse", ref, text=True, cwd=root)
        sha = r.stdout.strip() if r.returncode == 0 else ""
    return ("%s %s" % (sha[:12], ref)).strip() if ref else "worktree", []


def plan_design(theme, post="", train="", db_path=None, check="", breaks="", now=None, root=None):
    """M10/EM1: the step for a kind fixed three times (or a rule he said twice). With `check` and `breaks`: the check is
    proved (on main or the step's branch, run by the suites, failing under the break) and the theme is enforced. With
    none: a pending design, accepted only onto a live step (D6: never a new one, `train` is refused); it stops covering the theme 24 h
    on if the step stalls or completes with no check. Bookkeeping never satisfies a gate (the owner, 2026-12-02)."""
    led = _load_ledger_mod()
    if led is None or not hasattr(led, "theme_state"):
        return {"error": "ledger.py has no theme states (an old copy)"}
    mdir, th = _artifact._resolve_memory_dir(), led.kind_key(theme)
    if not th:
        return {"error": "design needs the kind: `kit.py ledger design \"<kind>\" --post <step>`"}
    if not post:
        return {"error": "REFUSED (D6): a problem goes back to the step with the most information about it, never to a new "
                         "step: `kit.py ledger design \"%s\" --post <the step whose work it is, or the one that found it>`" % th}
    made = None
    steps = design_steps(db_path)
    st = steps.get(post) or {}
    proof = ""
    if check or breaks:
        if not (check and breaks):
            return {"error": "design: --check and --breaks go together (the check must be seen failing under the break)"}
        proof, err = prove_design_check(check, breaks, branch=st.get("branch", ""), root=root or K("ROOT"))
        if err:
            return {"error": "design NOT recorded: %s" % "; ".join(err)}
    elif not made:
        import time as _time
        phase = led.step_phase(st or None, _time.time() if now is None else now)
        if phase != "live":
            return {"error": ("design NOT recorded: step %s is %s, and no check is named. A design with no check onto it is "
                              "bookkeeping (EM1): name the check that fails under a break (--check ... --breaks ...), or a "
                              "live step that will write it" % (post, phase))}
    res = led.mark_designed(mdir, th, post, check=check if proof else "", breaks=breaks if proof else "", proved=proof)
    if made:
        res["step"] = made
    if res.get("ok"):
        res["state"] = "enforced" if proof else "pending: not handled until its check is recorded; %d h after, a stalled or complete step with no check reopens it" % led.DESIGN_GRACE_H
    return res


def route_steps(db_path=None, posts=None):
    """EM3: the board's steps as the routing reads them: {post: {complete, active_at, branch, title, task, part}}."""
    posts = _steps._all_posts(db_path) if posts is None else posts
    ds = _DesignSteps(posts)
    out = {}
    for pid, p in (posts or {}).items():
        if str(pid).startswith("_") or not isinstance(p, dict) or p.get("removed") or not p.get("part") or not p.get("train"):
            continue                       # a step is a train's: a question, a demo or a card owns no code
        st = dict(ds.get(pid) or {})
        st.update(title=str(p.get("title") or ""), task=str(p.get("task") or ""), part=str(p.get("part") or ""))
        out[pid] = st
    return out


ROUTE_AGENT_LINE = ("ROUTE: %s. Route the memory now: Agent tool, subagent_type \"kit-route\", prompt \"route the memory\" "
                    "(it runs `kit.py ledger route --apply` and reports one line); never route it yourself.")


def memory_route(apply=False, db_path=None, now=None, steps=None, force=False):
    """EM3 layer 2 (`kit.py ledger route [--apply] [--force]`): the routing the counter asks for. Not due: says why and
    does nothing. With --apply: each `route` theme becomes a pending design on its live step (EM1: the check is still
    required) and a piece on that step's post; a `propose` is left for the kit-route agent to plan as one step (never
    one per entry); the log row marks the counted entries routed. -> {due, themes, applied?, pieces?, error?}."""
    led = _load_ledger_mod()
    if led is None or not hasattr(led, "route_plan"):
        return {"error": "ledger.py has no routing (an old copy)"}
    mdir = _artifact._resolve_memory_dir()
    c = led.routing_counter(mdir, now=now)
    if not c["due"] and not force:
        return {"due": "", "themes": [], "line": "route: not due (%d new, 0 repeats, 0 owner rules since %s)"
                % (len(c["new"]), c["since"] or "the start")}
    if not c["due"]:
        c["due"] = "forced"
        c["new"] = list(c["new"])
    plan = led.route_plan(mdir, route_steps(db_path) if steps is None else steps, now=now, root=K("ROOT"), counter=c)
    if not apply:
        return plan
    rec = led.mark_routed(mdir, plan, at=(time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)) if now else None))
    pieces, sends = [], []
    for d in plan["themes"]:
        if d["action"] != "route":
            continue
        piece = ("Came back (%s): %s. Write the check that fails when it returns, then `kit.py ledger design \"%s\" --post %s "
                 "--check ... --breaks ...` (EM3 routed it here: %s)" % (", ".join(d["ids"][:6]), d["theme"], d["theme"],
                                                                         d["post"], d["why"]))
        try:
            made = _guide.subtask(d["post"], piece, "open", db_path=db_path)
        except Exception as e:  # noqa: BLE001
            made = {"error": str(e)}
        pieces.append({"post": d["post"], "theme": d["theme"], "error": made.get("error", "")})
        try:
            if not made.get("error") and _board_git.artifact_here():
                sends.append("python3 -I .kit/kit.py artifact post %s" % d["post"])
        except Exception:  # noqa: BLE001
            pass
    plan.update(applied=rec.get("designed", {}), pieces=pieces)
    if sends:
        plan["send"] = sorted(set(sends))
    return plan


def route_line(plan):
    """The kit-route agent's whole report: one line."""
    if plan.get("error"):
        return "route: FAILED %s" % plan["error"]
    if not plan.get("due"):
        return plan.get("line") or "route: not due"
    parts = []
    for d in plan.get("themes") or []:
        if d["action"] == "route":
            parts.append("%s -> %s" % (d["theme"], d["post"]))
        elif d["action"] == "propose":
            parts.append("%s -> PROPOSE one step" % d["theme"])
        elif d["action"] in ("owned", "enforced"):
            parts.append("%s already %s (%s)" % (d["theme"], d["action"], d.get("post") or "-"))
    return "route (%s): %s" % (plan["due"], "; ".join(parts) or "nothing to route")


def observe_rule(led, mdir, summary, kind, a, now=None):
    """`kit.py ledger observe|decide` (DY1): an owner's rule with no check enters only with `--post <step>`, a step live
    on the board that will write its check; the same write records that design (`ledger design`'s pending state), so it
    reopens by itself if the step stalls or completes with no check."""
    post = str(getattr(a, "post", "") or "").strip()
    planned = ""
    if post and kind == "rule" and not led.check_specs(a.enforced_by):
        import time as _time
        phase = led.step_phase(design_steps(getattr(a, "db", None)).get(post) or None, _time.time() if now is None else now)
        if phase != "live":
            return {"error": "REFUSED: --post %s: that step is %s; a rule of the owner's is planned onto a live step "
                             "(D6), or enters with its check (--enforced-by ...)" % (post, phase)}
        planned = post
    res = led.observe(mdir, summary, quote=a.quote, source=a.source, scope=a.scope or "project", theme=a.theme,
                      kind=kind, enforced_by=a.enforced_by, because=a.because, rejected=a.rejected,
                      replaces=a.replaces, refines=a.refines, topic=a.topic, planned=planned)
    if planned and res.get("ok"):
        e = res["entry"]
        res["design"] = led.mark_designed(mdir, led._rule_theme(e), planned)
    return res


def _load_ledger_mod():
    for d in (os.path.join(K("ROOT"), ".kit"), os.path.join(K("ROOT"), "kit"),
              os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(K("__file__")))), "kit")):
        p = os.path.join(d, "ledger.py")
        if os.path.isfile(p):
            if d not in sys.path:
                sys.path.insert(0, d)
            import ledger as _ledger  # noqa: E402
            return _ledger
    return None


def _not_his_yes(m, cid, db_path=None):
    """Why this comment is not the owner's yes to a principle (None: it is his, on the board's copy here)."""
    if not cid:
        return "confirm needs --by <id of the owner's comment or Like that says yes>"
    c = _compact._load_board_docs(m, db_path=db_path)[1].get(cid)
    if not isinstance(c, dict):
        return "no comment %s on the board's copy here (an Artifact board: pull it first)" % cid
    if c.get("from") != _config_sync.answer_delay().owner:
        return "comment %s is from %r, not the owner" % (cid, c.get("from"))
    said = re.sub(r"^\s*answer\s*:\s*", "", str(c.get("answer") or c.get("text") or ""), flags=re.I).strip()
    if re.match(r"(?:leave them|no|not yet|don't|stop)\b", said, re.I):           # `ledger moves --ask` offers "Leave them"
        return "comment %s is his no: %r" % (cid, said[:60])
    return None


def _principle_lines(role, train=None, files=None):
    lines = []
    led = _load_ledger_mod()
    if led is not None:
        lines.extend(led.format_resume(_artifact._resolve_memory_dir(), role, train=train, files=files, kit_root=K("ROOT")))
    pr = principles_for(role, train)
    if pr:
        lines += ["", "## Principles (scope: all, %s%s)" % (role, (", " + train) if train else "")] + pr
    return lines


