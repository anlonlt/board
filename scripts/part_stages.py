#!/usr/bin/env python3
"""LS4: a part's session, stage by stage: what each stage needs to be told, when, and by which hook.

The owner, 2026-12-05: "resume might be giving a bit too much information ... would it be possible to try and map out every
part of a part's conversation to see in what sequence every hook should happen?" This script is the map's measuring side
(it changes nothing): every number on the LS4 post is printed by it, from the live code and the live board.

  python3 -I scripts/part_stages.py [--post <id>] [--resume-file F] [--json]

- hooks(): every row of .kit/hook.py TABLE (the one list of which hook runs when), Claude Code web/cli and agy.
- STAGES: the stages a part goes through, in order, each with the trigger that can carry its guidance and the parts of
  `kit.py resume --role part` it needs; every resume section and every "How you work" item belongs to exactly one stage.
- slice_resume(text): the size of what each stage needs, from a real resume.
- stage_of(...): the stage a session is in, derived from files the kit already writes (no new state needed).
"""
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# (id, name, trigger: the Claude Code event and condition that can carry the stage's guidance, resume sections it needs,
#  "How you work" items it needs, the hook it merges with)
STAGES = [
    ("S0", "start: board read, resume",
     "the launch prompt (one command) + SessionStart; resume itself is the S1 injection",
     ["_head", "Where to work", "The task", "This step", "What this step answers", "Its pieces", "Waiting on the owner",
      "First", "FIRST", "This step names another session", "Your step", "Started from your step", "Memory:",
      "Web environment", "The record is git"],
     ["0"],
     "kit_session_start.py (SessionStart) keeps its 1.5k; resume shrinks to the task and S1"),
    ("S1", "post at turn 1",
     "inside resume's own output (it already knows the session has no post yet)",
     ["Your post now"],
     ["2"],
     "none: printed by resume while the form does not exist"),
    ("S2", "context: train and map",
     "PostToolUse Bash, `kit.py form` exited 0 (the post exists) and .kit/run/read/train.json lacks this session",
     ["Your train", "Not on the trunk yet"],
     ["1", "1a"],
     "kit_brief_guard.py PostToolUse Bash (already parses every kit.py call: add the stage line there)"),
    ("S3", "intent: reflect, cases, tests planned",
     "PostToolUse Bash, `kit.py map` or `kit.py train` exited 0 and both read stamps hold this session",
     ["What the owner can do here", "How much you decide alone"],
     ["2a", "2b"],
     "kit_brief_guard.py PostToolUse Bash; `kit.py intent` keeps refusing what it refuses today"),
    ("S4", "code and tests",
     "PostToolUse Bash, `kit.py intent` exited 0 (the post's intent has its `at`)",
     ["Lessons that touch your files", "Your tests"],
     ["2c", "2d", "3c", "6"],
     "kit_memory_jit.py PreToolUse Edit (lessons per file, already just in time) + kit_wip.py"),
    ("S5", "done: form, map check, breaks",
     "PostToolUse Bash, first `git commit` on the branch after the intent, or Stop with commits ahead of the trunk and no done",
     [],
     ["3", "3b"],
     "kit_stop.py / kit_board_guard.py Stop (one block per turn: 'done has not run')"),
    ("S6", "push, end, report",
     "PostToolUse Bash, `kit.py done` printed OK (the post's done_at is set)",
     ["Where you report", "When you are done"],
     ["4"],
     "kit_say_it_once.py PreToolUse send_message (the Done pointer's size) + Stop"),
    ("S7", "stay available",
     "PostToolUse send_message to the orchestrator, or `kit.py unreached` exited 0",
     [],
     ["5"],
     "kit_say_it_once.py UserPromptSubmit (a clerk-forwarded comment already gets its reply command)"),
]
STAGE_IDS = [s[0] for s in STAGES]

# Every kit hook: the stages of a part where it acts, and what it puts in the part's context today ("" = nothing:
# it refuses, records or saves silently). A hook added to .kit/hook.py TABLE without a line here fails test_I1.
HOOK_ROLES = {
    "kit_session_start.py": ("S0", "SessionStart: BOARD, SESSION, WEB, LANGUAGE, END, WHERE THINGS STAND, KIT COMMANDS (1.5k)"),
    "kit_guard.py": ("all", "PreToolUse refusal only: destroying gestures, sub-agent bursts"),
    "kit_memory_jit.py": ("S4", "PreToolUse Edit: the 1-3 ledger entries and lessons whose files: match the file edited"),
    "kit_say_it_once.py": ("S6 S7", "UserPromptSubmit 'SAY IT ONCE' line (0.2k); PreToolUse send refusal; Stop: summary refusal"),
    "kit_orchestrator_guard.py": ("all", "PreToolUse refusal only: board reads/writes not through the kit"),
    "kit_brief_guard.py": ("S0", "PreToolUse: refuses a cut first resume; PostToolUse Bash: stamps resume (silent for a part)"),
    "kit_cards_reminder.py": ("none", "orchestrator only"),
    "kit_notify.py": ("S1 S6", "PostToolUse ArtifactData: a line only when a phone notification failed"),
    "kit_task_train.py": ("S4", "PostToolUse TaskCreate/TaskUpdate: pieces; TaskCompleted guard; UserPromptSubmit"),
    "kit_board_guard.py": ("S1 S6", "PostToolUse ArtifactData: versions seen; a refused write's retry; Stop: unsent post"),
    "kit_activity.py": ("all", "silent: the activity line on the post"),
    "kit_loop.py": ("all", "PostToolUse: one line when a loop is caught (same call, refused again, trunk chase)"),
    "kit_wip.py": ("S4 S5", "silent WIP save; one line when a save was refused"),
    "kit_owner_signal.py": ("S7", "UserPromptSubmit: logs an owner correction (silent)"),
    "kit_board_typing.py": ("S7", "agy PreInvocation: typing dots on a forwarded comment"),
    "kit_board_up.py": ("all", "UserPromptSubmit: one line only when the board server had to restart"),
    "kit_stop.py": ("S4 S5 S6", "Stop: blocks once while work is uncommitted, pushes committed work"),
    "kit_queue_stop.py": ("none", "orchestrator only"),
    "kit_pre_compact.py": ("all", "Stop/PreCompact: snapshot; hand-over block for an orchestrator or clerk"),
    "kit_web_save.py": ("S6", "Stop, web: saves the board to git (silent)"),
    "kit_usage.py": ("all", "Stop/SessionEnd: the usage row (silent)"),
}


# ---------------------------------------------------------------- every role (asked orch8-ls4-scope-0215)
# role -> [(stage, the proof it leaves, its gate today: file::function, or "text only")]. From the roles' resume, templates
# and hooks (LS4 post, "Every role").
ROLE_STAGES = {
    "orchestrator": [
        ("takeover", "_orchestrator.session_id; local lease on a computer", "scripts/kit.py::leader_claim (computer); web: text only"),
        ("read the board", ".kit/run/brief/<sid>.orchestrator", "kit_brief_guard.py: refuses a reply to the owner only; launching before resume: text only"),
        ("cards", "_dashboard and _trains docs", "kit_cards_reminder.py: a reminder, no refusal"),
        ("task list", "one post per TaskCreate", "kit_task_train.py adopts a post; one task per open step: text only"),
        ("launch", ".kit/run/launch/<pid>.json; post session_id", "kit.py order_problem; kit_orchestrator_guard.py::launch_verdict; kit_queue_stop.py"),
        ("watch parts", "sessions record age", "text only"),
        ("owner's words", "reply comment", "kit_brief_guard.py (fresh delta); kit_say_it_once.py"),
        ("done", "post proof and status complete", "kit.py done; kit_task_train.py step_gate; kit_orchestrator_guard.py::hand_completion"),
        ("start the review", ".kit/run/CR-<pid>.md; review_orchestrator", "kit.py review; the create_session call itself: text only"),
        ("act on the verdict", "kit.py acted / a step citing it", "kit.py unacted_reviews via kit_queue_stop.py"),
        ("real project, land", "real_project; landed", "kit.py landing_steps; landing.py::land"),
        ("hand-over", "the successor's session", "kit_pre_compact.py (380k); launch_verdict (source_url); telling the parts: text only"),
    ],
    "review": [
        ("read prompt and resume", "none", "text only"),
        ("intent cases first", "the comment text", "text only"),
        ("does the Done hold", "scripts/review/<id>-*.py (optional)", "text only"),
        ("real-project check", "post real_project", "kit.py landing_steps (real_run_pending) holds the land"),
        ("verdict comment", "comment CR-<pid>", "post_gate.py exempts kind=review: text only"),
        ("record the verdict", "post review, review_commit", "land refused without a verdict; the commit: text only"),
        ("report", "send_message or unreached", "kit_say_it_once.py (size); that it was sent: text only"),
    ],
    "runner": [
        ("read workflow, preferences, BOARD", "none (no resume role)", "text only"),
        ("arm the watcher", "a background task", "text only"),
        ("pull cards", "/tmp/runner files", "kit_config.read_refusal via kit_orchestrator_guard.py"),
        ("do the card", "none", "text only (publish, send or pay only if approved: no gate)"),
        ("answer, card to done", "comment; post status", "board_cli.py -> post_gate.py check_target/check_post/check_comment"),
        ("state file, push", ".board/memory/state/<project>.md; commit", "kit_stop.py; kit_wip.py"),
        ("end with a dot", "none", "kit_say_it_once.py::stop_verdict"),
    ],
    "clerk": [
        ("set-up: watcher, clerk ready", "watcher flag on the board", "text only"),
        ("arm the waiter", "a background task", "text only"),
        ("route, mark read, ack", "comment read_at, ack, pending.txt", "board_cli.py comments next (writes 'Passed to' before the send)"),
        ("forward verbatim", "send_message", "kit_say_it_once.py never cuts it; verbatim: text only"),
        ("act on pending", "waiting_note, schedule", "clerk_pending.py computes; doing it: text only"),
        ("rotate at 80k", "message to the orchestrator", "kit_pre_compact.py (denies Stop once)"),
    ],
}


def role_gaps(roles=None):
    """[(role, stage)] whose proof or gate is missing (an empty field), and the count of text-only stages per role."""
    roles = ROLE_STAGES if roles is None else roles
    bad = [(r, s) for r, rows in roles.items() for s, proof, g in rows if not proof or not g]
    text_only = {r: sum(1 for _s, _p, g in rows if g and "text only" in g) for r, rows in roles.items()}
    return bad, text_only


# Every skip found in the record (redo log, ledger, reviews, loop labels, hook docstrings): (role, stage, the step skipped,
# times seen, gated today by). Counts overlap across sources: rough.
SKIPS = [
    ("part", "S1", "post not kept current while working", 2, "text only"),
    ("part", "S2", "train and map not read (run with output thrown away)", 6, "kit.py post_intent (ran, not read)"),
    ("part", "S2", "what exists not read before coding", 2, "kit.py check_intent (found: line)"),
    ("part", "S3", "found: and rule: lines not written", 5, "kit.py check_intent (warning, after the fact)"),
    ("part", "S3", "intent written after the code", 8, "kit.py check_intent (code_at)"),
    ("part", "S3", "wrong test plan, no [goal] case", 3, "kit.py check_intent"),
    ("part", "S3", "cases shrank to the instance: the [goal] case tests the few red tests, not the whole set the goal names "
     "(DY1: every live-data test; EM5: every rule in ledger, guides and code)", 2, "text only"),
    ("part", "S3", "a `not covered` line ends there, no step planned for it (EM5 I5)", 1, "text only"),
    ("part", "S4", "no canary before a batch", 1, "kit_guard.py::batch_refusal"),
    ("part", "S4", "carried another step's work", 7, "landing.py carried (pre-push)"),
    ("part", "S4", "trunk merged over and over", 12, "kit_loop.py trunk chase"),
    ("part", "S4", "step not committed on its own branch: breaks has nothing to revert", 12, "kit.py prove_check (at done)"),
    ("part", "S4", "map module not updated / over the 200-line cap", 6, "kit.py reach_map (at done)"),
    ("part", "S5", "pieces left open or marked done unchecked", 14, "kit.py done"),
    ("part", "S5", "verdict missing, artifact missing", 6, "kit.py check_done"),
    ("part", "S5", "no stress test that fails under breaks", 9, "kit.py prove_check (at done)"),
    ("part", "S5", "check output names no test (pytest -q)", 2, "kit.py done"),
    ("part", "S5", "found work not made into steps", 3, "kit.py found_work_errors"),
    ("part", "S5", "done retried blindly", 25, "kit_loop.py refused again"),
    ("part", "S5", "post not on the board before Done", 39, "done writes the post itself (F51)"),
    ("part", "S5", "real-project run not done", 9, "kit.py landing_steps real_run_pending"),
    ("part", "S6", "session ended before done or push", 9, "text only (work saved by kit_stop/kit_wip, end not prevented)"),
    ("part", "S6", "Done message over 200 characters", 3, "kit_say_it_once.py (refusal)"),
    ("part", "S6", "results never reported to the orchestrator", 2, "text only"),
    ("part", "S6", "end_session refused: done's redo row not committed", 2, "end_session.py (refusal)"),
    ("part", "S6", "long closing message instead of a dot", 3, "kit_say_it_once.py::stop_verdict"),
    ("part", "S7", "owner comment left unanswered", 1, "kit.py check_his_words"),
    ("orchestrator", "read the board", "no fresh resume before acting", 2, "kit_brief_guard.py (replies only)"),
    ("orchestrator", "launch", "start-now step not launched", 2, "kit_queue_stop.py"),
    ("orchestrator", "launch", "raw queries and inline launch prompts", 3, "kit_orchestrator_guard.py::launch_verdict"),
    ("orchestrator", "act on the verdict", "review redirect not acted on", 2, "kit.py unacted_reviews"),
    ("orchestrator", "cards", "cards not rebuilt after Done", 1, "text only (reminder)"),
    ("orchestrator", "owner's words", "hand-over comment unread", 2, "text only"),
    ("orchestrator", "start the review", "question post a review asked for never posted", 5, "text only"),
    ("orchestrator", "watch parts", "stalled part or unlaunched review not noticed", 2, "text only"),
    ("orchestrator", "real project, land", "real-project run it owed not done", 10, "kit.py landing_steps holds the land"),
    ("review", "does the Done hold", "reran what done proves instead of testing beyond", 35, "text only (measured by test_m14)"),
]


def skip_problems(skips=None):
    """Skips whose stage is not a stage of their role."""
    skips = SKIPS if skips is None else skips
    known = {r: {s for s, _p, _g in rows} for r, rows in ROLE_STAGES.items()}
    known["part"] = set(STAGE_IDS)
    return [(r, s, step) for r, s, step, _n, _g in skips if s not in known.get(r, set())]


def agy_carriers(rows):
    """The hooks that can put a stage's guidance in an agy part's context: PostInvocation (agy rejects context on
    PreToolUse/PostToolUse/Stop, CL44)."""
    return sorted({f for ev, f, on, _g in rows if ev == "PostInvocation" and "agy" in on})


def unmapped(rows):
    """Hook files of the TABLE rows that HOOK_ROLES does not describe."""
    return sorted({f for _ev, f, _on, _g in rows} - set(HOOK_ROLES))


# ---------------------------------------------------------------- hooks

def hooks(root=ROOT):
    """[(event, hook file, {runtime: tools}, guard)] from .kit/hook.py TABLE, read without running it."""
    with open(os.path.join(root, ".kit", "hook.py"), encoding="utf-8") as fh:
        src = fh.read()
    body = src.split("TABLE = [", 1)[1].split("\n]\n", 1)[0]
    ns = {"ANY": None, "PLAIN": False, "GUARD": True,
          "SEND": "mcp__claude-code-remote__send_message|SendMessage", "SESSION": "mcp__claude-code-remote__create_session"}
    rows = eval("[" + body + "]", {"__builtins__": {}}, ns)  # noqa: S307 (a literal table of the kit's own file)
    return [(ev, f, on, guard) for ev, f, on, guard, _sec in rows]


# ---------------------------------------------------------------- resume

def sections(text):
    """{section title prefix: text} of a resume; '_head' the lines before the first ##; 'How you work' split per item."""
    out = {}
    parts = re.split(r"(?m)^## ", text)
    out["_head"] = parts[0]
    for p in parts[1:]:
        title = p.split("\n", 1)[0]
        if title.startswith("How you work"):
            items = re.split(r"(?m)^(?=\d+[a-z]?\. \*\*)", p.split("\n", 1)[1] if "\n" in p else "")
            out["How you work"] = len("## How you work\n")
            for it in items:
                m = re.match(r"(\d+[a-z]?)\. ", it)
                if m:
                    out["how:" + m.group(1)] = it
            continue
        out[title] = "## " + p
    return out


def _owner(key):
    """The stage a resume section or How item belongs to (None: no stage claims it)."""
    for sid, _n, _t, secs, items, _h in STAGES:
        if key.startswith("how:") and key[4:] in items:
            return sid
        if not key.startswith("how:") and any(key == s or key.startswith(s) for s in secs):
            return sid
    return None


def slice_resume(text):
    """{'total': n, 'stages': {sid: chars}, 'orphans': [keys no stage claims]}"""
    secs = sections(text)
    sizes = {sid: 0 for sid in STAGE_IDS}
    orphans = []
    for k, v in secs.items():
        if k == "How you work":
            sizes["S0"] += v
            continue
        sid = _owner(k)
        if sid is None:
            orphans.append(k)
        else:
            sizes[sid] += len(v)
    return {"total": len(text), "stages": sizes, "orphans": orphans}


# ---------------------------------------------------------------- stage of a session

def stage_of(root, session, post):
    """The first stage whose guidance this session still needs, from what the kit already writes:
    the resume stamp (.kit/run/brief/<session>), the form, the train/map read stamps, the post's intent `at` and done_at,
    a send to the orchestrator (post['reported_at'] or 'unreached'). `post` is the post's dict (or {})."""
    run = os.path.join(root, ".kit", "run")
    post = post or {}
    pid = post.get("id") or ""

    def read_by_me(name):
        try:
            with open(os.path.join(run, "read", name + ".json"), encoding="utf-8") as fh:
                return json.load(fh).get("session") == session
        except (OSError, ValueError, AttributeError):
            return False

    if not os.path.exists(os.path.join(run, "brief", session)):
        return "S0"
    if not (pid and os.path.exists(os.path.join(run, "form", pid + ".md"))):
        return "S1"
    if not (read_by_me("train") and read_by_me("map")):
        return "S2"
    intent = post.get("intent") if isinstance(post.get("intent"), dict) else {}
    if not intent.get("at"):
        return "S3"
    if not post.get("done_at"):
        return "S5" if _commits_ahead(root) else "S4"
    if not (post.get("reported_at") or post.get("unreached")):
        return "S6"
    return "S7"


# ---------------------------------------------------------------- gates (the owner, 2026-12-05: "no part ever skips a step")

# The proof each stage leaves, which the next stage's commands need. Read by stage_of() above.
PROOF = {
    "S0": "resume ran in this session (.kit/run/brief/<session>)",
    "S1": "the post's form exists (.kit/run/form/<post>.md, made by `kit.py form`)",
    "S2": "train and map read by this session (.kit/run/read/train.json and map.json name it)",
    "S3": "the intent is on the post (its `at`, set by `kit.py intent`)",
    "S4": "a commit of this step on the branch, ahead of the trunk",
    "S5": "done said OK (the post's done_at)",
    "S6": "the Done message sent to the orchestrator, or `kit.py unreached` (reported_at / unreached)",
}

ROLE_STAGES["part"] = [(sid, PROOF.get(sid, "none (the last stage)"), "gate() / COMMAND_STAGE (the model; today: "
                        "kit.py intent and done refusals only)") for sid in STAGE_IDS]

# (pattern on a Bash command or a tool name, the stage that command belongs to). A command may run only once the
# session's stage has reached it: the stage before it has left its proof.
COMMAND_STAGE = [
    (r"kit\.py\s+form\b", "S1"),
    (r"kit\.py\s+(train|map)\b(?!.*--check)", "S2"),
    (r"kit\.py\s+intent\b", "S3"),
    (r"^Edit|^Write|^MultiEdit", "S4"),
    (r"\bgit\s+commit\b|kit\.py\s+checkpoint\b", "S4"),
    (r"kit\.py\s+map\s+--check\b|kit\.py\s+done\b", "S5"),
    (r"end_session\.py|send_message.*Done\. Check post|kit\.py\s+unreached\b", "S6"),
]


def intent_gaps(intent_text):
    """The intent stage's gate on its content (the owner, 2026-12-05, orch8-intent-gap-0330): the [goal] case names the
    whole set the goal covers, counted (`all N <things>`, `every ... (N)`, `N of N`), not the instance that was red; a
    `not covered` line names the step that covers it (a post id or a PART id). Returns the refusals, [] when it holds."""
    out = []
    lines = [ln.strip() for ln in intent_text.splitlines() if ln.strip().startswith("- I")]
    goal = [ln for ln in lines if re.match(r"- I\d+[a-z]?\s*(\[[a-z]+\]\s*)*\[goal\]", ln)]
    if not goal:
        out.append("no [goal] case")
    for ln in goal:
        if not re.search(r"\b(all|every|each)\b[^|]*\b\d+\b|\b(\d+) of \2\b", ln, re.I):
            out.append("the [goal] case does not count the whole set it covers (write: all N <things>, every <thing> (N), "
                       "N of N): " + ln[:80])
    for ln in lines:
        m = re.search(r"\|\s*not covered:(.*)$", ln)
        if m and not re.search(r"\b[a-z]+\d+[a-z]?-[a-z0-9-]+\b|\bstep\s+[A-Z]+\d+\b|\b[A-Z]{1,4}\d{1,3}\b", m.group(1)):
            out.append("a `not covered` line names no step that covers it: " + ln[:80])
    return out


def stage_of_command(cmd):
    """The stage a command belongs to (None: any stage may run it, e.g. reading code or running tests)."""
    for pat, sid in COMMAND_STAGE:
        if re.search(pat, cmd):
            return sid
    return None


def gate(current, cmd):
    """None when `cmd` may run in stage `current`; else the refusal, naming the proof that is missing.
    Edits are allowed from S4 on; reading, tests and the board's own calls are never gated."""
    need = stage_of_command(cmd)
    if need is None:
        return None
    order = STAGE_IDS.index
    if order(current) >= order(need):
        return None
    missing = [PROOF[s] for s in STAGE_IDS[order(current):order(need)] if s in PROOF]
    return "REFUSED (%s before %s): missing %s" % (need, current, "; ".join(missing))


def _commits_ahead(root):
    try:
        r = subprocess.run(["git", "-C", root, "rev-list", "--count", "origin/main..HEAD"],
                           capture_output=True, text=True, timeout=20)
        return int(r.stdout.strip() or 0) > 0
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


# ---------------------------------------------------------------- ST1: the three ways to enforce the stages, built to be tested

# ST1 (the owner, 2026-12-05 03:05: "Have all three been tested on a new session, to compare token cost, and actual
# following of steps ?"): kit.stage_mode in .kit/config.json picks one arm; "" (or absent) is today's kit (arm D).
#   A  refuse and guide, by hook: PreToolUse refuses a later stage's command, PostToolUse serves the next stage's text
#   B  guide only, by hook: the same texts served, nothing refused
#   C  refusals inside the kit commands only: no hook text, resume as today
STAGE_MODES = ("A", "B", "C")
SERVED_BY_HOOK = ("A", "B")      # their resume prints S0 and S1 only; the rest comes stage by stage


def stage_mode(root):
    try:
        with open(os.path.join(root, ".kit", "config.json"), encoding="utf-8") as fh:
            m = str(((json.load(fh).get("kit") or {}).get("stage_mode")) or "").strip().upper()
    except (OSError, ValueError, AttributeError):
        return ""
    return m if m in STAGE_MODES else ""


def stage_dir(root):
    return os.path.join(root, ".kit", "run", "stage")


def stage_now(root, post):
    """stage_of() for a session alone in its checkout (a fresh part): each proof counts whichever session id wrote it
    (the read stamps carry whoami(), the hooks the payload's id: they differ on some runtimes)."""
    run = os.path.join(root, ".kit", "run")
    post = post or {}
    pid = post.get("id") or ""
    try:
        briefed = bool([f for f in os.listdir(os.path.join(run, "brief")) if not f.startswith(".")])
    except OSError:
        briefed = False
    if not briefed:
        return "S0"
    if not (pid and os.path.exists(os.path.join(run, "form", pid + ".md"))):
        return "S1"
    if not all(os.path.exists(os.path.join(run, "read", k + ".json")) for k in ("train", "map")):
        return "S2"
    intent = post.get("intent") if isinstance(post.get("intent"), dict) else {}
    if not intent.get("at"):
        return "S3"
    if not post.get("done_at"):
        return "S5" if _commits_ahead(root) else "S4"
    if not (post.get("reported_at") or post.get("unreached") or post.get("orchestrator_unreached")):
        return "S6"
    return "S7"


def guidance(text):
    """{sid: the text of the resume sections and How items that stage owns}, from a whole part resume."""
    out = {sid: [] for sid in STAGE_IDS}
    for k, v in sections(text).items():
        if k == "How you work" or not isinstance(v, str):
            continue
        sid = _owner(k)
        if sid:
            out[sid].append(v.rstrip())
    return {sid: "\n\n".join(parts) for sid, parts in out.items()}


def first_stages(text):
    """What a part's resume prints under arms A and B: its S0 and S1 sections, in order, and a line saying the rest comes
    stage by stage."""
    g = guidance(text)
    head = text.split("\n## ", 1)[0].rstrip()
    body = "\n\n".join(x for x in (g["S0"], g["S1"]) if x)
    if head and head not in body:
        body = head + "\n\n" + body
    return (body.rstrip() + "\n\n## The next stages\nEach next stage's guidance is given to you when you reach it "
            "(after the command that leaves the previous stage's proof). Start with stage S1: your post.\n")


def stage_text(sid, text):
    names = {s[0]: s[1] for s in STAGES}
    g = guidance(text).get(sid) or ""
    return ("STAGE %s (%s), now that %s:\n\n%s" % (sid, names.get(sid, ""), PROOF.get(STAGE_IDS[STAGE_IDS.index(sid) - 1], "")
                                                  if sid != "S0" else "the session started", g)).rstrip()


def command_refusal(root, post, cmd):
    """Arm C: the refusal a kit command prints when the session has not reached its stage (None: it may run)."""
    if stage_mode(root) != "C":
        return None
    return gate(stage_now(root, post), cmd)


# ---------------------------------------------------------------- main

def real_resume(post):
    """`kit.py resume --role part --post <post> --full`, read in this process (the live board copy, this repo)."""
    import contextlib
    import io
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    import kit  # noqa: E402  (the kit's own commands, run here so the read is this process's)
    buf = io.StringIO()
    old = os.environ.get("KIT_STALE_OK")
    os.environ["KIT_STALE_OK"] = "1"
    try:
        with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(io.StringIO()):
            try:
                kit.main(["resume", "--role", "part", "--post", post, "--full"])
            except SystemExit:
                pass
    finally:
        if old is None:
            os.environ.pop("KIT_STALE_OK", None)
        else:
            os.environ["KIT_STALE_OK"] = old
    return buf.getvalue()


def main(argv):
    post = argv[argv.index("--post") + 1] if "--post" in argv else "ls4-map-a-part-s-session-stage-by-stage-whic"
    if "--resume-file" in argv:
        with open(argv[argv.index("--resume-file") + 1], encoding="utf-8") as fh:
            text = fh.read()
    else:
        text = real_resume(post)
    sl = slice_resume(text)
    hk = hooks()
    if "--json" in argv:
        print(json.dumps({"slice": sl, "hooks": [(e, f, g) for e, f, _o, g in hk]}, indent=1))
        return 0
    print("## Resume for a part: %d chars (post %s)" % (sl["total"], post))
    for sid, name, trig, _s, _i, merge in STAGES:
        print("- %s %s: %d chars | %s | %s" % (sid, name, sl["stages"][sid], trig, merge))
    first = sl["stages"]["S0"] + sl["stages"]["S1"]
    print("first stage (S0+S1) alone: %d chars, %d%% of today's resume" % (first, round(100 * first / max(1, sl["total"]))))
    if sl["orphans"]:
        print("no stage claims: " + ", ".join(sl["orphans"]))
    print("\n## Hooks (.kit/hook.py TABLE): %d rows" % len(hk))
    for ev, f, on, guard in hk:
        print("- %s %s%s: %s" % (ev, f, " (guard)" if guard else "",
                                 "; ".join("%s=%s" % (k, v or "*") for k, v in on.items())))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
