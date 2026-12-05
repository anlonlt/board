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
     ["_head", "Where to work", "The task", "This step", "What this step answers", "Its pieces"],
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
     ["2c", "2d", "3c"],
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


# ---------------------------------------------------------------- main

def real_resume(post):
    r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, ".kit", "kit.py"), "resume", "--role", "part",
                        "--post", post, "--full"], capture_output=True, text=True, timeout=300, cwd=ROOT,
                       env=dict(os.environ, KIT_STALE_OK="1"))
    return r.stdout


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
