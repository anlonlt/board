"""kitcore.index: the whole resume, the command index and the circle (P3.4b piece 18; was kitpy_index.py)"""
import glob
import json
import os
import re
import sqlite3
import subprocess
from datetime import datetime, timedelta, timezone
from kitcore import artifact as _artifact
from kitcore import board_facts as _board_facts
from kitcore import board_store as _board_store
from kitcore import checkout as _checkout
from kitcore import common as _common
from kitcore import compact as _compact
from kitcore import config_sync as _config_sync
from kitcore import landing as _landing_core
from kitcore import queue_order as _queue_order
from kitcore import state as _state
from kitcore import step_new as _step_new
from kitcore.landing import K
from kitcore import board_git as _board_git
from kitcore import platform as _platform_mod
from kitcore import posts as _posts
from kitcore import steps as _steps


# ---------------------------------------------------------------- the circle check: a step says what it does differently
CIRCLE_HEAD = "## What this does differently"


def _differs_of(post, rel):
    """What a step says it does differently: on its post, else in its prompt."""
    got = str(post.get("differs") or "").strip()
    if not got:
        try:
            with open(rel, encoding="utf-8") as fh:
                parts = fh.read().split(CIRCLE_HEAD, 1)
            got = parts[1].strip() if len(parts) == 2 else ""
        except OSError:
            pass
    return got


def differs_problem(text, rows):
    """None, or what is missing: a sentence that names at least one earlier step by its part, or says none of them bears on it."""
    if len(text) < 30:
        return "a sentence of at least 30 characters"
    named = [q for q, d in rows if re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(str(d.get("part") or q)), text, re.I)]
    if not named and not re.match(r"none of (them|these)\b", text, re.I):
        return "the earlier step it builds on or departs from, by its part (or a text that starts \"None of them\")"
    return None


def circle_gate(posts, pid, post, path):
    """None, or why a step is not launched yet: its train has finished steps, and it does not say which of them it
    builds on and what it does differently. Every earlier conclusion is shown, not the ones a script finds alike: the
    circle this is for (Harmonize's B14 left out what B9 and B12 had found, B16 found it again) shares no words with
    them. A step already started (a relaunch, a continuation) is not asked again."""
    rows = [(q, d) for q, d in _steps.train_steps(posts, post.get("train") or "") if q != pid and _state.post_state(d) == "done"
            and (d.get("verdict") or d.get("body"))]
    if len(rows) < 2 or post.get("launched_at") or post.get("session_id"):
        return None
    why = differs_problem(_differs_of(post, path), rows)
    if not why:
        return None
    return ("train %s has already found:\n%s\nBefore this step starts, say which of these it builds on and what it does differently "
            "(missing: %s): `python3 -I .kit/kit.py launch %s --differs \"<PART>: ...\"` (it goes on the post and launches, one call). If it "
            "repeats one of them, do not launch it." % (
                _steps._norm_train(post.get("train")), "\n".join("- %s: %s" % (d.get("part") or q, _short(
                    d.get("verdict") or _compact._first_summary_line(d.get("body")), 130)) for q, d in rows), why, pid))


def step_differs(pid, text, db_path=None):
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(text) < 30:
        return {"error": "step differs needs --task \"<PART it builds on>: what it does differently\" (a sentence at least)"}
    rel = "docs/prompts/%s.md" % pid
    path = os.path.join(K("ROOT"), rel)
    res = {"post": pid, "prompt": None}
    on_post = pid in _steps._all_posts(db_path) and _steps._board_write("update", "posts", pid, {"differs": text})
    if on_post:          # CL54: written once, on the post; the launch regenerates the prompt with it
        return dict(res, ok=True, next="launch it: the prompt is generated from the post")
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as fh:
            cur = fh.read().split("\n" + CIRCLE_HEAD, 1)[0].rstrip()
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(cur + "\n\n" + CIRCLE_HEAD + "\n" + text + "\n")
        res.update(prompt=rel, next="commit %s" % rel)
    res["ok"] = bool(res["prompt"])
    if not res["ok"]:
        res["error"] = "no post %s the board here takes, and no prompt %s" % (pid, rel)
    return res


def step_open(db_path=None):
    """Every step an orchestrator's task list holds, on this board and the attached ones: the open ones and the
    finished ones whose review never started. [{post, part, train, board, state, title}]"""
    out = []

    def add(posts, board):
        for pid, q in sorted(posts.items(), key=lambda x: (str(x[1].get("created_at") or "") if isinstance(x[1], dict) else "", x[0])):
            if pid.startswith("_") or not isinstance(q, dict) or q.get("removed") or not str(q.get("train") or "").strip():
                continue
            due = _steps.review_due(q)
            if _state.post_state(q) in ("idle", "running") or due:
                out.append({"post": pid, "part": str(q.get("part") or pid), "train": _steps._norm_train(q["train"]), "board": board,
                            "state": "review due" if due else str(_state.parse_status(q).raw or _state.post_state(q)), "title": str(q.get("title") or "")[:80]})
    add(_steps._all_posts(db_path), "")
    if not db_path:
        try:
            for b in _attached_boards():
                add(b["posts"], b["id"])
        except Exception:      # an attached board that cannot be read never hides this one's steps
            pass
    return out


def _train_key(pid, p):
    t = str(p.get("train") or "").strip()
    if t:
        return t[2:] if t.lower().startswith("p-") else t
    mm = re.match(r"^([A-Za-z]+)\d", str(p.get("part") or pid))
    return mm.group(1).upper() if mm else ""


def _age(stamp, now):
    try:
        d = now - _config_sync.iso(stamp)
    except (ValueError, TypeError, AttributeError):
        return "?"
    h = int(d.total_seconds() // 3600)
    return "%dd %dh" % (h // 24, h % 24) if h >= 24 else "%dh" % h if h else "%dmin" % max(0, int(d.total_seconds() // 60))


_short = _common.short


# measured: 2026-12-04, a step goes from created to completed p50 2.2 h, p90 50 h (64 steps on the board): 3 days of
# notes covers nine steps in ten; limit 12 only cuts the screen
def _resume_extras(posts, comments, now=None, days=3, limit=12, session=None):
    """CL28 (the owner: "fold them in to resume"): what the task list does not show. The `_orchestrator` post naming
    another session (the clerk sends his words there: a stale id made it start fresh orchestrators), each open
    question's age, default and the steps that name it, and the owner's decisions of the last `days` days (comments,
    Likes, answers; a chat decision is the comment the orchestrator wrote for it)."""
    now = now or datetime.now(timezone.utc)
    out = []
    orch = posts.get("_orchestrator") if isinstance(posts.get("_orchestrator"), dict) else {}
    named = str(orch.get("session_id") or "")
    if session and named != session:
        out += ["", "MISMATCH: `_orchestrator` names session %s, you are %s: write your id on it (and on each attached "
                "board's repos/<id>/posts/_orchestrator) before you answer." % (named or "none", session)]
    posts = {k: v for k, v in posts.items() if isinstance(v, dict) and not k.startswith("_") and not v.get("removed")}
    st = {k: _state.post_state(v) for k, v in posts.items()}
    part = {k: str(v.get("part") or k) for k, v in posts.items()}
    qs = sorted((k for k in posts if st[k] == "you"), key=lambda k: str(posts[k].get("created_at") or ""))
    out += ["", "## Open questions (%d)" % len(qs)]
    for k in qs:
        p, pt = posts[k], part[k]
        wr = re.compile(r"(?<![\w-])(%s|%s)(?![\w])" % (re.escape(pt), re.escape(k)))
        blocks = []
        for j, q in sorted(posts.items()):         # cl16: the same order from board.db and from the git copy
            if j == k or part[j] == pt or st[j] in ("done", "closed"):
                continue
            text = " ".join(str(q.get(f) or "") for f in ("parent", "status", "blocked_by", "title"))
            if str(q.get("parent") or "") in (pt, k) or wr.search(text):
                blocks.append("%s (%s)" % (part[j], _short(_state.parse_status(q).raw, 40) if _state.parse_status(q).raw else st[j]))
        dflt = p.get("default_option") or ""
        age = "date unknown" if p.get("date_unknown") else _age(str(p.get("created_at") or ""), now) + " old"
        out.append("- %s %s: %s%s%s" % ("`%s`" % k if pt == k else "%s `%s`" % (pt, k), age, _short(p.get("title"), 90),
                                               (" · default: " + _short(dflt, 60)) if dflt else "",
                                               (" · blocks " + ", ".join(list(dict.fromkeys(blocks))[:4])) if blocks else ""))
    if not qs:
        out.append("none")
    owner = K("CONFIG").get("fields", {}).get("owner", "owner")
    since_t = now - timedelta(days=days)
    his = []
    seals = _board_store.owner_seals()                 # A1a: on an Artifact board, his word only with the page's seal
    for cid, c in comments.items():
        if not _board_store.is_his(cid, c, seals, owner=owner) or not c.get("created_at"):
            continue
        try:
            if _config_sync.iso(c["created_at"]) < since_t:
                continue
        except ValueError:
            continue
        if c.get("like"):
            what = "Like" + ((" on comment " + str(c["comment_id"])) if c.get("comment_id") else "")
        elif c.get("answer"):
            what = "Answer: " + _short(c.get("answer"), 80)
        else:
            what = '"%s"' % _short(c.get("text"), 140)
        his.append((c["created_at"], "%s on %s: %s" % (c["created_at"][5:16].replace("T", " "), c.get("post_id"), what)))
    his.sort()
    out += ["", "## The owner's decisions, last %d days (%d)" % (days, len(his))]
    if len(his) > limit:
        out.append("(the %d most recent; the rest: `kit.py since %s`)" % (limit, _config_sync.zstamp(since_t)))
    out.extend("- " + line for _, line in his[-limit:])
    if not his:
        out.append("none")
    return out

def adopt_trains(url=None, token=None, dry_run=False, db_path=None, m=None):
    """CL28, once per board: a post made before the kit's trains has a `part` but no `train`, so neither `resume` nor
    the orchestrator's task list sees it (Harmonize: HL6, VR5, HL5, the A3 posts). Each gets its train from its part's
    letters (HL6 -> HL, A3-data -> A), written as `launch` writes a post: on the local board (started if needed, as
    a web session does), then each post's own pinned write (`artifact post`, CL91) when the board is an Artifact."""
    posts, _ = _compact._load_board_docs(m or K("ROOT"), db_path=db_path)
    plan = {}
    for pid, p in sorted(posts.items()):
        if pid.startswith("_") or not isinstance(p, dict) or p.get("removed") or str(p.get("train") or "").strip():
            continue
        t = _train_key(pid, p)
        if t:
            plan.setdefault(t, []).append(pid)
    if dry_run or not plan:
        return {"trains": plan, "written": 0}
    url = url or _board_git.local_board_url()
    if not _artifact._ensure_local_board(url):
        raise _config_sync.Conflict("no local board at %s (run `python3 -I .kit/web_takeover.py` first)" % url)
    token = _config_sync._resolve_board_token(token)
    n = 0
    for t, ids in plan.items():
        for pid in ids:
            if _checkout._local_update(url, token, "posts", pid, {"train": t}) is not None:
                n += 1
    out = {"trains": plan, "written": n}
    if _board_git.artifact_here():
        out["push"] = _artifact.artifact_posts([pid for ids in plan.values() for pid in ids], url=url, token=token)[0]   # CB1
    return out


def adopt_text(r):
    n = sum(len(v) for v in r["trains"].values())
    lines = ["%d post(s) without a train, in %d train(s): %s" % (n, len(r["trains"]), ", ".join(
        "%s (%d)" % (t, len(v)) for t, v in sorted(r["trains"].items())))]
    if r.get("written"):
        lines.append("%d written on the local board." % r["written"])
    if r.get("push"):
        lines.append(r["push"].rstrip())
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------- the command index (CL28)
# The owner, 2026-11-23: "Why are all the sessions skipping the kit's scripts???" A session asked to build something
# wrote new code before looking for the kit's own command (CL28 itself: a brief that repeated resume, an adoption that
# bypassed artifact load). `kit.py commands <word>` is the index; it comes to a session when it edits the kit's own files
# (lesson K3, resume and the JIT memory in stage_gate.py), never to every part (2026-11-25: six of six read 6,600 characters of it for
# a script that had nothing to do with the kit); a test
# keeps every kit.py command in it, so it cannot go stale.
COMMANDS = [
    # (need, command, what it does)
    ("read the board", "kit.py resume", "every train's open steps (the task list), live sessions, open questions (age, default, what each blocks), the owner's decisions of the last 3 days, the owner's unanswered comments, attached boards; run it before answering the owner; it is whole and writes nothing (`--brief`: the short read; `kit.py start`: what changed since the last start)"),
    ("read the board", "kit.py guide [case]", "one case of the orchestrator's guide, when it comes up (resume lists them)"),
    ("ask him", "kit.py ask --title T --option A --option B --default A --deadline D [--needs N]", "one question post in his lane, whole; never a question in a thread"),
    ("launch and finish", "kit.py acted <review id> --how H", "M16: what you did with a review's finding (a message to its part, or dropped: why); the orchestrator's Stop counts it"),
    ("launch and finish", "kit.py facts", "BT2: git writes the board: each step's status and landed stamp set from its own commits on the trunk (held and complete posts too); end_session and land run it after their trunk push"),
    ("launch and finish", "kit.py integrated <post>... [--state on the trunk|superseded|missing --commit SHA --why W --by P]", "IA1: where each step stands against the trunk (exit 1 naming any left out); with --state, said on its post: on the trunk with the commit that holds it, or superseded / missing with why"),
    ("launch and finish", "kit.py land <post>", "a reviewed step's branch onto the trunk, its check and every suite its changes touch run on the two together; never forced (CL85); held while its real-project run is pending unless the owner wrote `--anyway` under its post (G1); `land --all --said \"<his words>\"`: his \"merge everything\", each step landing without its real run named on the board first; `--take-over --said \"<his words>\"` (with a post or --branch): the owner says the land holding its claim died, so this one takes the claim now (D17)"),
    ("launch and finish", "kit.py reviewed <post> <continue|redirect|stop> --review-id <CR-...>",
     "a review's verdict on the post, with the commit it read (review_commit, and on its comment): land merges that one (CL71)"),
    ("read the board", "kit.py reds [--top N] [--json]", "each suite's reds with their cause (the change, main, the test itself), from the run logs and the red-on-main posts; a suite red 3 times not for the change is a test to fix"),
    ("launch and finish", "kit.py runlog <id> | --post <post>", "RL1: a done or land run's whole output, from any clone (each run is kept as runs/<id>.log on board-mirror, its id naming its post; done's proof and land's stamp carry it); --post lists a post's runs"),
    ("git copy", "kit.py trunk-gap", "RZ1: every step, branch and open plan row not on the trunk yet, each on its line (resume only counts them)"),
    ("git copy", "kit.py landing | save | checkpoint", "which steps may reach the trunk; save work in progress to wip/<branch> or checkpoint on the step's branch (CL17)"),
    ("save the board", "kit.py keep", "the board here into git, committed and pushed (git is the record)"),
    ("pillars", "kit.py pillars [veto <key> | rank <id> --to N --by W]", "P5.2-P5.4: the project's pillars, what each gained in 30 days, the sprawl, fix-takeover and identity-drift lines; veto an applied proposal for good; the owner's order"),
    ("step 0", "kit.py sources [record <sid> --route R --version V --file F --unread \"what: why\"]", "P5.1b: where the project lives beyond the repo, each source's route (connector, CLI or API, browser, owner) and its gaps; record what the AI fetched into .board/sources/<sid>/ (step0/sources.md)"),
    ("read the board", "kit.py resume --role orchestrator|part|clerk|review [--post P]", "what that role needs and nothing else: a session starts from it alone (lessons, launch workflow, tests, how to report)"),
    ("memory", "kit.py lessons [--role R] [--files F...] | lessons check [--ask]", "the lessons a role needs / refuse untagged ones, ones only a project doc holds, a \"be careful\" remedy, and run every entry's check (test:, hook:, code:, refusal:): flags one whose test is gone or fails or whose code no longer exists, lists the unchecked (M7); flags two live entries that contradict and a second claim of authority, and asks which wins (M8); SW3: closes a live rule, observation or fix whose check passes into the archive with the commit that fixed it, flags a dead file, function, command or config key named by the memory, the hooks, the guides or the workflow file, and an archived fix whose check fails again (the stop hook runs it too, printing only changes)"),
    ("memory", "kit.py lessons replace <wins> <goes> | lesson add ... --replaces <id> | ledger observe ... --replaces <id>", "an entry replaces another: the old one goes to the archive with a pointer to its successor"),
    ("memory", "kit.py lessons review [--post] [--days N] | lessons keep <id>", "entries unconfirmed for more than kit.memory.review_days, as a question post on the board (never deleted) / say one still holds"),
    ("memory", "kit.py lesson add <id> --roles R,.. --title T --text X [--files G,..] [--from \"doc id\"]", "a lesson into the memory's ledger (a row of kind lesson), tagged with its roles"),
    ("read the board", "kit.py train <train> [--zoom <part>] [--brief | --sections [PART..] | --full PART..]", "a train's steps at three depths: two lines each; their seven fields; a step whole"),
    ("read the board", "kit.py post <id> [--head N]", "one post and its comments"),
    ("plan", "kit.py trains [list | new <train> --goal G | close <train> --why W]", "the trains and their one goal each; a new train's goal before its first step; a train closed when its goal is met (step new refuses a closed or full one)"),
    ("read the board", "kit.py open [--since ISO]", "the owner's comments not answered yet"),
    ("read the board", "kit.py since <ISO>", "what changed on the board since a time"),
    ("read the board", "kit.py session <post>", "the session a post names, and what it left"),
    ("read the board", "kit.py search <words>", "find posts and comments by words"),
    ("launch and finish", "kit.py pick [--out FILE]", "the one board command's first question, before Claude or agy opens: lead or part, and which step (the steps marked for a computer runner first), on the installer's tile screen; .kit/up starts the part with `kit.py start --role part --post <id>`"),
    ("read the board", "kit.py parity [--suggest needs [--busy]]", "O5/O7 (R1j): the kit's verbs, hook events and page features by runtime, each gap named (exit 1 on one); --suggest: the platforms a step with those needs could run on, a cloud host first when this computer is busy (D5)"),
    ("write the board", "kit.py stage <post> <brief|survey|build|check|land> [--done]", "V1a: a part's stage on its post, set by task_sync from its stage tasks (metadata {\"stage\": ...}); a stage is never a piece"),
    ("launch and finish", "kit.py gates", "GC1: each land and done gate's refusals, how many caught a real fault (the branch changed before it landed) and how many held work that then landed unchanged; a gate that costs more than it catches is named for deletion"),
    ("launch and finish", "kit.py lease <post> --paths <glob>... [--shared] | <post> (renew) | --release | --list", "FL1: a step claims the files it changes (claims/lease/<post>.json on board-mirror, the same on every platform; 45 min, renewed at each piece and checkpoint): an overlapping exclusive lease is refused naming its holder; the PreToolUse gate refuses another step's write to a held file; done releases it"),
    ("launch and finish", "kit.py fix-claim <key> [--why W] | --release | --list", "GC1: claim a bug fix before fixing it (claims/fix/<key>.json on board-mirror, the suite or file:function): the first writer wins; held by another, it names the holder and you go on with your own work"),
    ("read the board", "kit.py find <words>", "P4.1b: one search everywhere a past discussion can be (the board now and its history, commits, unmerged branches, docs, code, chat logs, transcripts), and the list of places searched: run it before saying something is absent"),
    ("read the board", "kit.py status [--since-last] [--agent ROLE]", "W1: the owner's view in his words: what waits on him (default and due time), what runs (stage, items n of m), what is next per goal, the last landings; --since-last only what changed; --agent what a role reads first"),
    ("setup", "kit.py prefs [show | set talk=chat|board view=page|terminal|chat|none] [--platform P]", "W3: his ways per platform, ~/.config/board-kit/prefs.json, asked once (the installer's wizard), changed by saying so"),
    ("read the board", "kit.py queue [--runner R] [--gate]", "the steps waiting for a runner / --gate: the start-now steps not launched nor held (the orchestrator's Stop refuses on them, CL62)"),
    ("launch and finish", "kit.py link <post> [--hours H]", "the one link an outside AI (a runner card, LMArena, another account's app) gets for a post: its invite, scoped to the post: attach files to it (its drop box) and write its result, first (CL56)"),
    ("read the board", "kit.py sections", "which ## sections the owner opens and folds"),
    ("read the board", "kit.py report / doctor [--fix]", "the board's size, columns, oldest question, missing files / full install, hook parity, conflict & sync health"),
    ("sessions", "kit.py sessions record [--file F] / show", "CL64: the hook records each list_sessions / get_session reply by itself (record: a paste it missed), kept 30 min under .kit/run, so resume shows each part by its row (disconnected, idle, archived, completed or failed: not running, with its relaunch line); show: the record"),
    ("sessions", "kit.py permission-mode", "the mode the kit starts Claude Code sessions in: every check off once he accepted it, else auto"),
    ("read the board", "kit.py portfolio", "every project of this owner and where each stands"),
    ("write the board", "kit.py sub <post> <number>... | \"<piece>\" [--status doing|done|drop] [--why \"...\"]", "a step's pieces by number (the task's numbered lines) or title, lines on its post; done refuses an open one; a piece the task names drops only with --why"),
    ("launch and finish", "kit.py form <post> [--doing \"...\"]", "a step's result as a file, half filled; `done` sends and checks it"),
    ("launch and finish", "kit.py whoami [name]", "this session's id for a post's session_id (web: session_<id>; else the name given)"),
    ("this platform", "kit.py probe [--reprobe] [--tools a,b --complete]", "P3.4e tier 2: git push access and gh's sign-in, cached per machine; --tools records the tools this AI session has (step 0); each difference from the platform's profile is reported, never applied (tier 1, every session: the SessionStart hook's observed.json)"),
    ("git copy", "kit.py fresh [--again]", "fetch origin: say when it is behind its trunk or on a stale branch, move the trunk forward when clean (CL53; the SessionStart hook and the first resume run it once a session)"),
    ("launch and finish", "kit.py branches [--delete]", "origin's branches fully on the trunk (finished parts), and with --delete removes them"),
    ("launch and finish", "kit.py web-env [ask] [--id env_...]", "several repos on the web (CL39): the create_environment call (every repo, hooks at user level), its question post, its id for the hand-over"),
    ("launch and finish", "kit.py attach <owner/repo>", "attach another repo (web: the add_repo call, clone next to this project, register, record in the portfolio)"),
    ("read the board", "board_cli.py get|list|query <coll> ...", "raw documents of the local board (prefer the lookups above)"),
    ("read the board", "board_cli.py inbox", "unread owner comments, Likes and option taps, compact"),
    ("write the board", "TaskCreate {train, part} (Claude Code) / kit.py step new", "plan a step: its post (the task, written once); launch generates docs/prompts/<id>.md from it, never by hand"),
    ("write the board", "kit.py step start|complete|drop", "move a step on its train"),
    ("write the board", "kit.py adopt", "once: give posts made before the trains their train (from their part), then each post's pinned write"),
    ("write the board", "board_cli.py set|update|batch <coll> <id> --data JSON", "write a post or a comment on the local board"),
    ("write the board", "board_cli.py reply <post> <comment> --text T", "answer the owner's comment in the owner's thread (marks it read)"),
    ("write the board", "kit_cards.py (agent kit-cards)", "rebuild the Where we are card and the Trains card, never by hand"),
    ("launch and finish", "kit.py launch <post>", "start a part: post in progress, Trains row running, then claude --bg or the create_session call"),
    ("write the board", "kit.py address [--release]", "CL66: the orchestrator's own address on _orchestrator, one per runtime and device: a takeover replaces only its own, the clerk sends the owner's words to a post's owner, else to every live one; --release gives it back"),
    ("launch and finish", "kit.py claim <post>", "take a step explicitly: your address on its post; its part and review report to you (CL49); `claim _orchestrator` (and `land`) refuse while the outgoing orchestrator still acts after its hand-over, the owner's `--said` passes (D17)"),
    ("launch and finish", "kit.py handover-mark", "handover.py runs it before its last sync: your address on _orchestrator.handover_from; the successor's resume moves your running parts to it and tells each once (CL93)"),
    ("launch and finish", "kit.py stale-parts [--remind]", "H2: running parts whose post is behind their branch; --remind records one reminder on each post and prints the line to send (handover.py runs it)"),
    ("launch and finish", "kit.py hold <post> --why W [--release]", "a start-now step not launched yet, with the reason the owner reads (on the post, in resume and the queue, CL62)"),
    ("launch and finish", "kit.py loop <post> --kind K | --decide D", "LG1: a part stopped by a loop reports it with --kind (kind, evidence, branch pushed, \"Loop: check post <id>\"); the orchestrator decides with --decide; a bare call only reads (OF1)"),
    ("launch and finish", "kit.py unreached <post> --why W", "a part (or review) could not reach its orchestrator: the post says so, every orchestrator's resume lists it"),
    ("launch and finish", "kit.py batch run ITEMS.json [--after N --max-rate R --flag RX]", "CN1: a batch of sessions, sub-agents, trials or suites: one item per kind first (the canary), checked (no error, outputs present, no flag), stopped with what it saw; then the rest, stopped when errors or flags pass the threshold; the guard refuses a raw loop of claude -p"),
    ("launch and finish", "kit.py capacity / device.py run -- <cmd>", "the device's session cap / run a heavy job when it fits in memory"),
    ("launch and finish", "kit.py audit <post> --query P [--save] | --fill --change P --helper P [--out P] [--rest out] --test T [--save]", "P2.2 Stage 1, before any code edit: rg's hits for the code the step touches, each classed change/helper/out, and its tests (one [cross-entry]) onto the post; stage_gate refuses a part's code edits until then; SL1 --fill classes them and writes the tests in one call (P: path:line, path, glob or dir/; the most precise wins), never a script"),
    ("launch and finish", "kit.py goal-test <post>", "G1: runs the [goal] case's tests and records on the post whether they read real data (the board, this repo, another clone), not a fixture the step built; done runs it"),
    ("launch and finish", "kit.py done <post>", "a step's 8 checks (P3.1a): the post, its audit, the whole history, the trunk merged and only its own work, the scoped suites of its branch + boundaries, no secret in its diff, every piece done or dropped, the report filled; each refusal names one command"),
    ("launch and finish", "kit.py review <post> | --train T", "start the review of a step or a train"),
    ("launch and finish", "kit.py pair <post>", "a blind before/after picture pair for a visual step"),
    ("launch and finish", "end_session.py", "commit check, push, merge onto the trunk when allowed"),
    ("launch and finish", "handover.py --role R", "a context reset: a fresh session under the same name"),
    ("Artifact and web", "web_takeover.py [save]", "a web session: the board from git and the steps to continue / the board back to git"),
    ("Artifact and web", "kit.py artifact post <id> [--again]", "CL91: your own post (and your comments under it) to the Artifact: an update pinned to the version the last reply named; a refusal re-reads that one document and retries once"),
    ("Artifact and web", "kit.py artifact where", "the Artifact's url and its collection prefix (`<prefix>posts`, `<prefix>comments`): an attached board's documents live under repos/<id>/, never the host project's top-level posts"),
    ("Artifact and web", "kit.py artifact read", "CL91: the board read a session starts from (posts changed since this copy, comments since; filtered, to files), then what it saved into the local copy"),
    ("Artifact and web", "kit.py reconcile", "the board here vs its git copy: the newer copy of each document wins"),
    ("Artifact and web", "kit.py leader [status|claim|heartbeat|release]", "the local-leader lease (board/leader.json on board-mirror, 60 min): while a computer's orchestrator leads, the web one only takes steps it has not and writes git, not the Artifact"),
    ("Artifact and web", "kit_artifact_sync.py", "the repo's documents and files into the Artifact for its viewers"),
    ("Artifact and web", "install.py <project> --update (kit.page_out set)", "the Artifact's page rebuilt from the kit's current page (the kit repo's kit/claude/update_board.py; not installed under .kit/)"),
    ("git copy", "kit.py init|sync|sync-db|mirror-sync|reads|receive|publish|diff|push", "the board's git copy (board-mirror): make it, fill it, compare it, send it (mirror-sync: after every step change, debounced; --final at a session's end)"),
    ("memory", "kit.py compact", "post every open awaits point (a question post) and open issue (an issue post, never doubled) on the board, then archive the awaits file, the states and issues the board now holds, and old lessons; on an Artifact board nothing leaves memory until each post's pinned write landed (`artifact post`); refused if the project's memory checker goes red (--dry-run lists the posts)"),
    ("memory", "kit.py ledger (or playbook) show|observe|decide|distil|propose|broke|confirm|veto|check|init|fix|kinds|design|scan|group|migrate|number", "3-layer memory ledger: observations -> checks -> principles; LF2: one file per entry (`migrate` moves a one-file ledger, `number` gives pending ids their short number, as land does); DS1: `group run` is the distiller's one-command prompt; `group brief|apply|propose|status|due|moment` the distiller subagent's themes and principles (`confirm|veto G<n>` his answer to a later pass); P4.1: the flow runs at every landing (kitcore/distil.py): new entries clustered, a ripe cluster proposed as a principle (`veto` says no for good), entries with no check and checks to widen named in the orchestrator's brief"),
    ("setup", "kit.py welcome [--post]", "the welcome post: what the board does and what can run now"),
    ("setup", "install.py <project> [--update]", "install or update the kit in a project (every present runtime)"),
    ("setup", ".kit/board_token.py forget [--keep-file F]", "C14: old board tokens stop unlocking the board, at once; tokens in F (one a line, never an argument) are kept with no expiry; the current token always works"),
    ("setup", "kit_import.py / step0_scan.py", "a person's state from their chats / a project's step 0 profile"),
    ("measure", "scripts/trials.py round N --out DIR [--arm NAME=PATCH ...] [--sessions K] | measure DIR | table DIR...", "P3.8 (ST1 restored): fresh part sessions on a fixture step, isolated (own clone, origin, board, port), one arm per patch plus today's kit (D); each measured from its transcript: tokens, cost, calls, steps skipped, refusals, done runs, the fixture's check; the first trial is CN1's canary"),
    ("measure", "kit.py usage compare --before <kit commit|date> --after <...> [--role part|orchestrator|clerk|review]", "tokens, cost, turns, tool calls, board bytes per role, median and total with n, before vs after a kit change (CL37)"),
    ("measure", "kit.py usage show --commands [--role R] [--transcripts GLOB] / compare ... --commands", "cost per command: each result's size and its carry (tokens x calls after it, cache read price), top commands per role, runs of commands repeated in 3+ sessions as script candidates (M6)"),
    ("measure", "kit.py redo show [--days N] | refused|passed --cmd done --post P [--why W] | relaunch --post P --why W | link --cause C --post P", "CL89: the redo log, written by the kit itself (done, launch --continue, the stop hook's and end_session's pushes (RF1); its sync rows are from before CL91; a row not written says why): whose fault, minutes, tokens; a cause twice is handed to the step that hit it, or to the live holder of its kind (D6: never a new step); CU1: `link` names the step that covers a cause"),
    ("measure", "kit.py limits record --platform P [--account A] [--file F|-] [--push] | show [--fetch] [--json] | statusline", "V7b: each account's limit windows (5-hour, weekly) from its platform's own report (Claude's rate_limit_event or status-line input, `agy usage --json`), one file per account on kit-usage; `statusline` is Claude Code's status-line command (no model call)"),
    ("measure", "kit.py usage record|show|push|import-ccr", "one session's usage row from its transcript (the Stop/SessionEnd hook does it, no model call) / the rows / onto the ledger branch kit-usage / rows from saved get_session records"),
    ("read the code", "kit.py carte flow <point> [--to THING] [--depth N] [--memory] [--no-run] [--json]", "P3.3d: find the leak: from a file, a route or a carte entry, each link's check run live, the first failing one named; --memory adds the ledger's joints there (MAP1/MAP2 restored)"),
    ("read the code", "kit.py look <pattern> [path...] [--around N] [--def]", "SL1: each rg hit with N lines each side (3; overlaps merged) or its whole def or class, numbered: grep then sed in one call"),
    ("index", "kit.py library [word] [--seed]", "SL1: the script library: each command that replaces a script or a run sessions kept redoing (where its code is, to extend it there), the runs and scripts still repeated with no command (fix items), the project's own scripts; install seeds it from the usage rows"),
    ("read the code", "kit.py carte [--root DIR] [--external] [words]", "P3.3: generated module index (one line per module: docstring line 1 + public names) from kit/kitcore/, kit/board/, kit/hooks/ with no line cap; for non-Python consumer projects, delegates to kitcore.map_scan; CT1: with words, each module's suites by their traces (tested by)"),
    ("memory", "kit.py where [\"<the thing>\"]", "CT1: the memory router: where a thing is saved (ledger, preferences, its post, a question, an issue, workflow, timers, git), and the command that saves it; without words, its questions in order"),
    ("tests", "scripts/run_all_tests.py --keep-going [words] | --list | --clean [--yes] [--older H]", "the kit's tests a change touches, stopped at the first failure and resumed there by the same command (D31), each suite in its own temp folder that fails it if anything is left there (CL52); never a full run: --all, a bare --fresh, a run without --keep-going and one that would start every suite are refused (TS1) / the folders past test runs left in the temp folder: a dry run, --yes removes them"),
    ("index", "kit.py commands [word|all]", "the topics / the commands a word finds / every one"),
    ("index", "kit.py job | track | tracks | item | blueprint | playbook | inspect | inspected | backup", "P3.7 glossary names, each the same command as step, train, trains, sub, carte, ledger, review, reviewed, save"),
]


def commands_text(word=None):
    if not word:                                              # the topics; a word (or `all`) gives the commands
        topics = list(dict.fromkeys(n for n, _, _ in COMMANDS))
        return "# The kit's commands: `python3 -I .kit/kit.py commands <word>` (or `all`)\nTopics: %s\n" % ", ".join(topics)
    word = None if word == "all" else word
    rows = [r for r in COMMANDS if not word or word.lower() in " ".join(r).lower()]
    out = ["# The kit's commands (python3 -I .kit/<script>; reuse, never rebuild)"]
    need = None
    for n, cmd, what in rows:
        if n != need:
            out += ["", "## " + n]
            need = n
        out.append("- `%s`: %s" % (cmd, what))
    if not rows:
        out.append("nothing matches %r: `kit.py commands all` lists them" % word)
    return "\n".join(out) + "\n"

# ---------------------------------------------------------------- attached boards (cross-repo, kit_repos/_index)
def _repo_id(name):
    """Same id as board_server.py and kit_artifact_sync.py give an attached repo."""
    return re.sub(r"[^a-z0-9_-]+", "-", str(name).lower()).strip("-")


def _read_mirror_board(clone):
    """{posts, comments} of a clone's board: its local board database, else its board-mirror branch (git objects,
    nothing checked out), as kit_artifact_sync.py boards reads it."""
    out = {"posts": {}, "comments": {}}
    db = os.path.join(clone, ".kit", "board_data", "board.db")
    if os.path.isfile(db):
        try:
            p, c = _compact._load_board_docs(clone, db_path=db)
            if p or c:
                return {"posts": p, "comments": c}
        except sqlite3.Error:
            pass
    try:
        branch = json.load(open(os.path.join(clone, ".kit", "config.json"), encoding="utf-8")).get("mirror", {}).get("branch")
    except (OSError, ValueError, AttributeError):
        branch = None
    branch = branch or "board-mirror"

    def git(*args):   # bytes: the archive is a tar (9d77ad8bb had folded these as kit's git(m, ...); P3.4b restores them)
        return _common.git(*args, cwd=clone, text=False)
    try:
        git("fetch", "-q", "origin", "%s:refs/remotes/origin/%s" % (branch, branch))
        ref = next((r for r in ("origin/" + branch, branch) if git("rev-parse", "--verify", "--quiet", r).returncode == 0), None)
        if not ref:
            return out
        arc = git("archive", "--format=tar", ref, "board")
    except (OSError, subprocess.SubprocessError):
        return out
    if arc.returncode != 0 or not arc.stdout:
        return out
    import io
    import tarfile
    with tarfile.open(fileobj=io.BytesIO(arc.stdout), mode="r:*") as tf:
        for mem in tf.getmembers():
            parts = _config_sync.tar_name(mem.name).split("/")
            if not mem.isfile() or len(parts) != 3 or parts[0] != "board" or parts[1] not in out or not parts[2].endswith(".json"):
                continue
            try:
                data = json.loads(tf.extractfile(mem).read().decode("utf-8"))
            except (ValueError, UnicodeDecodeError, AttributeError):
                continue
            if isinstance(data, dict) and isinstance(data.get("data"), dict) and set(data) <= {"id", "data", "version", "updated_at"}:
                data = data["data"]
            if isinstance(data, dict):
                out[parts[1]][parts[2][:-5]] = data
    return out


def _attached_rows():
    """Which boards are attached to this one, without reading them: [{id, name, github, path}], from the config's
    portfolio, the Artifact's kit_repos/_index and the repos/<id>/ folders a pull saved in the local copy's in/."""
    cfg = _posts._kit_config()
    me = {_repo_id(cfg.get("project") or os.path.basename(K("ROOT")))}
    rows = []
    for item in cfg.get("portfolio") or []:
        if isinstance(item, dict):
            gh = str(item.get("github") or "")
            gh = gh[len("github:"):] if gh.startswith("github:") else gh
            rows.append({"name": str(item.get("name") or gh.split("/")[-1] or os.path.basename(str(item.get("path") or ""))),
                         "github": gh.strip("/"), "path": item.get("path")})
    in_dir = os.path.join(_board_git._art_dir(), "in")
    idx = _board_git._read_json(os.path.join(in_dir, "kit_repos", "_index.json")) or {}
    if isinstance(idx.get("data"), dict):
        idx = idx["data"]
    for r in idx.get("repos") or []:
        if isinstance(r, dict):
            rows.append({"name": str(r.get("name") or r.get("id") or ""), "id": r.get("id"), "github": str(r.get("github") or "")})
    for d in sorted(glob.glob(os.path.join(in_dir, "repos", "*")) + glob.glob(os.path.join(K("ROOT"), ".kit", "attached", "*"))):
        if os.path.isdir(d):
            rows.append({"name": os.path.basename(d), "id": os.path.basename(d), "github": ""})
    boards, seen = [], {}
    for r in rows:
        rid = _repo_id(r.get("id") or r.get("name") or "")
        if not rid or rid == "all" or rid in me:
            continue
        if rid in seen:
            b = seen[rid]
            b["github"] = b["github"] or r.get("github") or ""
            b["path"] = b.get("path") or r.get("path")
            continue
        seen[rid] = dict(r, id=rid)
        boards.append(seen[rid])
    return boards


def _attached_ids():
    return [b["id"] for b in _attached_rows()]


def _attached_boards():
    """The boards attached to this one: [{id, name, github, clone, posts, comments, source}]. Which boards: the
    config's portfolio and the Artifact's kit_repos/_index (when an Artifact data read saved it in the local copy's in/
    folder, CL91). Their posts and comments: the board's clone (its local board, else its board-mirror
    branch), with what the Artifact holds under repos/<id>/ laid over it (comments written on the page land there)."""
    boards = _attached_rows()
    in_dir = os.path.join(_board_git._art_dir(), "in")
    up = os.path.dirname(K("ROOT"))
    for b in boards:
        gh_name = b["github"].split("/")[-1] if b["github"] else ""
        cands = [b.get("path"), os.path.join(up, gh_name) if gh_name else None, os.path.join(up, b["name"]), os.path.join(up, b["id"])]
        b["clone"] = next((os.path.abspath(c) for c in cands if c and os.path.isdir(os.path.join(c, ".git"))
                           and os.path.abspath(c) != K("ROOT")), None)
        # CL32's store of a board with no clone here: only `artifact load` wrote it, and CL91 removed that command;
        # nothing writes it since (SW1), so it is read when an older container left one, never expected
        store = os.path.join(K("ROOT"), ".kit", "attached", b["id"])
        b["store"] = store if os.path.isfile(os.path.join(store, ".kit", "board_data", "board.db")) else None
        docs = _read_mirror_board(b["clone"]) if b["clone"] else {"posts": {}, "comments": {}}
        sources = ["its clone %s" % b["clone"]] if b["clone"] and (docs["posts"] or docs["comments"]) else []
        if b["store"]:
            try:
                sp_, sc_ = _compact._load_board_docs(b["store"], db_path=os.path.join(b["store"], ".kit", "board_data", "board.db"))
                for coll, got in (("posts", sp_), ("comments", sc_)):
                    for k, v in got.items():
                        docs[coll].setdefault(k, v)
                if sp_ or sc_:
                    sources.append("the Artifact's repos/%s loaded here (.kit/attached/%s)" % (b["id"], b["id"]))
            except sqlite3.Error:
                pass
        n_art = 0
        for coll in ("posts", "comments"):
            for f in sorted(glob.glob(os.path.join(in_dir, "repos", b["id"], coll, "*.json"))):
                d = _board_git._read_json(f)
                if isinstance(d, dict) and isinstance(d.get("data"), dict) and "id" in d:
                    d = d["data"]
                if isinstance(d, dict):
                    docs[coll][os.path.basename(f)[:-5]] = d
                    n_art += 1
        if n_art:
            sources.append("the Artifact's repos/%s (local copy)" % b["id"])
        b.update(docs)
        b["source"] = " + ".join(sources) or "nothing here"
        b["branches"] = []
        if b["clone"]:
            try:
                rb = _common.git("branch", "-r", "--format=%(refname:short)", cwd=b["clone"], timeout=30).stdout
                b["branches"] = [x.split("/", 1)[1] for x in rb.splitlines() if x.startswith("origin/") and "HEAD" not in x]
            except (OSError, subprocess.SubprocessError):
                pass
    shown = [b for b in boards if b["clone"] or b["store"] or b["posts"] or b["comments"]]
    skipped = [b["id"] for b in boards if b not in shown]
    return shown, skipped


def _attached_step_detail(board, pid, p, stopped):
    """Indented lines under an attached board's open step: branch, last checkpoint, relaunch line."""
    part = str(p.get("part") or "")
    s = re.escape(part.lower())
    brs = [x for x in board.get("branches") or [] if part and re.search(r"(^|[-/_])%s$" % s, x.lower())]
    if p.get("branch") and p["branch"] not in brs:
        brs.insert(0, str(p["branch"]))
    out = []
    if brs:
        ck = ""
        if board.get("clone"):
            try:
                ck = _common.git("log", "-1", "--format=%h %cI %s", "origin/" + brs[0], cwd=board["clone"], timeout=30).stdout.strip()
            except (OSError, subprocess.SubprocessError):
                ck = ""
        out.append("  branch %s%s" % (", ".join("`%s`" % x for x in brs), (" · last checkpoint %s" % ck[:100]) if ck else ""))
    elif p.get("updated_at"):
        out.append("  no branch found · last update %s" % str(p["updated_at"])[:16].replace("T", " "))
    st = _state.parse_status(p).raw.lower()
    if stopped and ("progress" in st or st == "planned") and str(p.get("column") or "info").lower() == "info":
        prompt = "docs/prompts/%s.md" % pid
        has = bool(board.get("clone")) and os.path.exists(os.path.join(board["clone"], prompt))
        where = "in %s's clone (%s)" % (board["id"], board["clone"]) if board.get("clone") else "in a clone of %s" % (board.get("github") or board["id"])
        if has or brs:
            out.append("  relaunch %s: %s" % (where, _steps._launch_line(part or pid, prompt) if has else
                       "continue from branch `%s` (no prompt file %s there)" % (brs[0], prompt)))
        elif p.get("session_id"):
            out.append("  relaunch %s: no prompt file and no branch for it; ask its orchestrator or the owner" % where)
    return out


def resume(m, db_path=None, alive=None, cli=None, session=None, now=None):
    """Everything a fresh orchestrator needs after a context reset, from the board alone: each active train's steps
    (the task list to rebuild, one TaskCreate each with metadata {train, part}), which part sessions still run, and
    what of the owner's waits for an answer; then the same for each attached board (kit_repos/_index), under its
    own heading, with its id so a reply goes to repos/<id>/comments."""
    pl = _board_git._platform(cli)
    posts, comments = _compact._load_board_docs(m, db_path=db_path)
    if alive is None:
        alive = _board_facts._alive_sessions() if _board_git._rule("alive_check", pl) == "claude_agents" else None
    out = ["# Resume (from the board; nothing else carries over)"]
    out += _step_new.red_main_lines(posts)                      # CL85: before any train
    out += _landing_core.bg_lines(K("ROOT"))               # BG1: each background land or done, once
    lines, n_active = _board_facts._train_lines(posts, alive)
    out.extend(lines)
    out.extend(unnamed_open_steps(posts, "\n".join(lines)))
    if not n_active:
        out.append("")
        out.append("No train has an open step.")
    else:
        out += _queue_order._resume_queue(posts)
    out.extend(_resume_extras(posts, comments, now=now, session=session))
    dl = _steps.device_line()
    if dl:
        out.append("")
        out.append("## This device")
        out.append(dl + ("" if (dl.startswith("Device: cloud") or not _platform_mod.device_cap_gate(pl)) else " A launch past the cap is refused "
                   "(`.kit/device.py --gate`, the guard): the step waits, planned, until a session ends; launch it then."))
    out.append("")
    out.append("## The owner's unanswered comments")
    try:
        out.append(_config_sync.open_(m))
    except Exception as e:  # the copy may be mid-sync; the orchestrator can rerun `kit.py open`
        out.append("(could not read: %s)" % e)
    try:
        boards, skipped = _attached_boards()
    except Exception as e:  # never lose the host's resume over an attached board
        boards, skipped = [], []
        out.append("")
        out.append("(attached boards: could not read: %s)" % e)
    for b in boards:
        out.append("")
        out.append("## Attached board %s%s" % (b["id"], (" (%s)" % b["github"]) if b.get("github") else ""))
        out.append("Read from %s." % b["source"] + ("" if b.get("clone") else
                   (" No clone here: %s is not in this session's environment; the orchestrator starts in the one holding "
                    "every repo (`kit.py web-env`)." % (b.get("github") or b["id"])) if _artifact.web_env() else
                   " No clone here: clone %s next to this repo (`kit.py web-env` on the web: one environment holding "
                   "every repo), run resume again." % (b.get("github") or b["id"])))
        lines, n = _board_facts._train_lines(b["posts"], alive, h="###", board=b)
        n_active += n or 0
        out.extend(lines)
        if not n:
            out.append("No train of %s has an open step." % b["id"])
        out.append("")
        out.append("### The owner's unanswered comments on %s (answer in repos/%s/comments)" % (b["id"], b["id"]))
        try:
            ol = _config_sync._open_of(b["comments"], empty=False)
        except Exception as e:
            ol = ["(could not read: %s)" % e]
        out.extend(["[repo %s] %s" % (b["id"], x) for x in ol] or ["nothing of his open on %s" % b["id"]])
    if skipped:
        out.append("")
        out.append("(Not read: %s: listed as attached, but no clone here and nothing of it in the local copy.)"
                   % ", ".join(skipped))
    if boards and _board_git.artifact_here() and not glob.glob(os.path.join(_board_git._art_dir(), "in", "repos", "*")):
        out.append("")
        out.append("(Comments written on the Artifact page on an attached board live only there: an %s `query` "
                   "of repos/<id>/comments with a `where` and `out_dir` brings them, then resume again.)" % _board_store.WRITE_TOOL)
    out.append("")
    out += task_list_lines(_board_git._rule("task_list", pl), n_active, boards)
    return "\n".join(out) + "\n"


def task_list_lines(tlist, n_active, boards):
    """The task-list paragraph of the orchestrator's resume for its runtime (P2.5); CA6: none to rebuild with no open
    step (say it once)."""
    out = []
    if tlist == "agy_step":
        out.append("Resume in agy: cross-check each session UUID above with `manage_subagents(Action=\"list\")`. "
                   "Plan and update steps with `python3 -I .kit/kit.py step new|start|complete|drop` (the train IS your "
                   "task list). A step whose session is not running and not done: check its branch (`git branch -a`) "
                   "and continue it with `python3 -I .kit/kit.py launch <post> --continue` (or `--take` from another runner) or ask the owner."
                   + (" Each step belongs to a board: this one (\"%s\") or the attached board named in its heading; "
                      "an attached board's step is planned, updated and continued in that board's clone (its relaunch "
                      "line), and a reply to the owner's comment there goes to repos/<id>/comments."
                      % _repo_id(_posts._kit_config().get("project") or os.path.basename(K("ROOT"))) if boards else ""))
    elif tlist == "step_cli":
        out.append("Manage steps with `python3 -I .kit/kit.py step new|start|complete|drop` (the train IS your task list; "
                   "no session can be started here): do the next open step yourself on a branch of its own.")
    elif not n_active:
        pass                                     # CA6: no open step, no task list to rebuild (say it once)
    elif boards:
        out.append("Rebuild your task list: one TaskCreate per open step above ([r] too: completing its task lands it, or starts its review on a milestone step), subject \"<PART> <title>\", metadata "
                   "{\"board\": \"<id>\", \"train\": \"<train>\", \"part\": \"<PART>\"} (board: this board's id \"%s\", or the "
                   "attached board's id from its heading; the existing post is adopted, not duplicated); TaskUpdate "
                   "in_progress for each [~]. A step whose session is \"not running\" and not done: relaunch it with its relaunch "
                   "line (`kit.py launch <post> --continue`; an attached board's step from its own clone), within the device "
                   "cap, without asking; only a step that waits on the owner waits for his answer (CL17)."
                   % (_repo_id(_posts._kit_config().get("project") or os.path.basename(K("ROOT")))))
    else:
        out.append("Rebuild your task list: one TaskCreate per open step above ([r] too: completing its task lands it, or starts its review on a milestone step), subject \"<PART> <title>\", metadata "
                   "{\"train\": \"<train>\", \"part\": \"<PART>\"} (the existing post is adopted, not duplicated); "
                   "TaskUpdate in_progress for each [~]. A step whose session is \"not running\" and not done: relaunch it with its "
                   "relaunch line (`kit.py launch <post> --continue`), within the device cap, without asking; only a step that "
                   "waits on the owner waits for his answer (CL17).")
    return out


# ---------------------------------------------------------------- DY1: every open step stays named
def unnamed_open_steps(posts, shown):
    """DY1: the open steps the trains' cap (RED-LR1-3) leaves out of `shown`, named by post id in one line: the cap keeps
    the trains part from growing, this keeps every open step named."""
    hidden = []
    for pid, p in sorted((posts or {}).items(), key=lambda kv: (str(kv[1].get("train") or "") if isinstance(kv[1], dict) else "", kv[0])):
        if pid.startswith("_") or not isinstance(p, dict) or p.get("removed") or not str(p.get("train") or "").strip():
            continue
        if (_state.post_state(p) not in ("done", "closed") or _steps.review_due(p)) and "`%s`" % pid not in shown:
            hidden.append(pid)
    return ["", "- open steps not shown above (%d): %s" % (len(hidden), " ".join("`%s`" % x for x in hidden))] if hidden else []


