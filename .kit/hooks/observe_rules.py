#!/usr/bin/env python3
"""P2.4: what observe.py does, one process for every event where the kit only watches (it never refuses a tool).

  - every call (PostToolUse / PostToolUseFailure): one JSONL line in .kit/run/observe/<session>.jsonl (tool, exit,
    error hash), and the loop breaker: the same call failing the same way REPEAT times in a row gets ONE line telling
    the session to stop (a part: `kit.py loop <post> --kind repeat`). It never denies a tool (LG1's lockout is gone);
  - a part's activity line on its step (PreToolUse, PostToolUse, Stop; at most every 15 s, detached);
  - the work in progress saved every `wip_minutes` (5) during a turn (P2.3b): `landing.py save --mid-turn`, detached,
    in its own index onto refs/wip/<branch> (pushed to wip/<branch>), so it never races the agent's own commits;
  - the owner's corrections into the ledger and the waste line, once a turn (M16, ledger O18);
  - the Artifact board's records: the versions its replies name, a refused write's next step, a web launch's second
    half (CL72, BW1, LN1);
  - each list_sessions / get_session reply recorded for resume (CL64; was `kit.py sessions record` by hand);
  - the board's side effects, kept here until board_store does them (P2.4 "merge first", the owner 2026-12-07): the
    phone notification of a write, the orchestrator's cards reminder, the board server kept up, the typing dots line.

Each part is the code of the hook it replaces, in its own section below (`<part>_main` reads the payload on stdin and
prints that hook's own output); `main()` runs, for the event, the parts its hook rows ran, one after the other, and
merges what they say. A part that fails is skipped and said; the others still run.
Replaces kit_activity, kit_loop, kit_owner_signal, kit_notify, kit_cards_reminder, kit_board_up, kit_board_typing and
kit_board_guard.
"""
import hashlib
import importlib.util
import io
import json
import os
import re
import subprocess
import sys
import time
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sessions import board_store, config, is_claude_payload, kitcore, memory_dir, project_dir  # noqa: E402

SEND = "mcp__claude-code-remote__send_message|SendMessage"
SESSION = "mcp__claude-code-remote__create_session"
LISTED = "mcp__claude-code-remote__(?:list_sessions|get_session)"


# ---------------------------------------------------------------- activity (was kit_activity.py)
# PreToolUse, PostToolUse, PostInvocation (agy) and Stop, a part's session: what it is doing now, on its step, for the owner to see.
# Works on Claude Code (CLI and web) and agy. On a computer the page reads it from the local board within seconds; on the web (CL41)
# the hook writes the same document to the container's local copy only (CL91: a session writes its own post to the Artifact,
# `kit.py artifact post`; the activity line is not mirrored there any more; a hook cannot call ArtifactData).
# The loop breaker that lived here (8 identical calls in a row) is kit_loop.py now (LG1): one guard for any loop.
#
# No model call. At most one write every 15 seconds (and one when a turn ends, a piece changes, or a loop is detected) of
# activity/<post> on the board: {at, actions, what, state, pieces}. `what` is the call starting (before it) or done (after), in the
# plain words of a Bash/run_command call's own description/toolSummary ("Run the tests"), or the file it edits/writes; `actions` the
# calls counted since the session began; `state` "working" or "stopped" (the turn ended). `pieces`: the numbers of the step's pieces
# whose file (a path the task names in that piece's line, `.kit/run/pieces/<post>.json`) changed last, which the page shows as "Now".
# It never writes a piece's status: the part ticks it done, since a file that exists proves nothing finished. The post is KIT_POST
# (set by `kit.py launch`), else a part's first prompt.
# The write is a detached `board_cli.py set` (activity/ is not a post: no gate, no git copy, no "new" mark).

# signal: the activity line is written when a piece moves, the session says something or stops; every 15 seconds only
# a still-working session's heartbeat is refreshed
EVERY = 15


KIT_WORDS = {"form": "Filling in its result", "done": "Checking its result", "resume": "Reading its task", "sub": "Ticking a piece",
             "train": "Reading the train", "ask": "Asking you a question", "commands": "Looking up a kit command",
             "artifact": "Sending its changes to the board"}


READ = {"grep", "rg", "cat", "head", "tail", "less", "wc", "ls", "find", "awk", "sed", "nl", "diff", "tree"}


def bash_words(cmd):
    """Plain words for a shell command the session gave no description of: the program and file names only, never its arguments
    (a token or a password can be one)."""
    c = str(cmd or "")
    base = lambda p: os.path.basename(p.rstrip("/")) or p  # noqa: E731
    m = re.search(r"\.kit/kit\.py\s+([\w-]+)", c)
    if m:
        return KIT_WORDS.get(m.group(1), "Running the kit's %s" % m.group(1))
    if re.search(r"\bgit\s+commit\b", c):
        return "Committing"
    if re.search(r"\bgit\s+push\b", c):
        return "Pushing"
    if re.search(r"\b(?:pytest|unittest|jest|vitest|node\s+--test|npm\s+(?:run\s+)?test|run_all_tests|cargo\s+test|go\s+test)\b|[\w-]*test[\w-]*\.(?:py|c?js|mjs|ts|sh)\b", c):
        return "Running the tests"
    m = re.search(r"(?:\bcat|\btee(?:\s+-a)?)\s*>{0,2}\s*([\w./-]+\.\w+)", c) or re.search(r">{1,2}\s*([\w./-]+\.\w+)", c)
    if m:
        return "Writing %s" % base(m.group(1))
    m = re.search(r"\bsed\s+-i\S*\s+(?:'[^']*'|\"[^\"]*\"|\S+)\s+([\w./-]+)", c)
    if m:
        return "Editing %s" % base(m.group(1))
    words = [w for w in re.split(r"[\s;&|()]+", c) if w and not re.match(r"^[A-Z_][A-Z0-9_]*=", w)]
    while words and words[0] in ("cd", "for", "do", "done", "then", "if", "time", "timeout", "env", "nohup", "sudo") or (words and re.match(r"^[\d.]+[smh]?$", words[0])):
        words = (words[words.index("do") + 1:] if "do" in words else []) if words[0] == "for" else words[2:] if words[0] == "cd" else words[1:]
    prog = base(words[0]) if words else ""
    if prog in ("python", "python3", "node", "bash", "sh") and len(words) > 1:
        f = next((w for w in words[1:] if re.search(r"\.(?:py|c?js|mjs|ts|sh)$", w)), "")
        return "Running %s" % base(f) if f else "Running a %s script" % ("Python" if prog.startswith("python") else prog)
    if prog == "git":
        return "Checking git"
    if prog in READ:
        f = next((w for w in words[1:] if re.search(r"\w\.\w{1,5}$", w) and not w.startswith("-")), "")
        return "Reading %s" % base(f) if f else "Reading the code"
    return ("Running %s" % prog[:30]) if re.match(r"^[\w.+-]+$", prog) else "Running a command"


def act_sid(data):
    return re.sub(r"[^\w.-]", "_", str(data.get("session_id") or data.get("conversationId") or data.get("conversation_id") or "session"))


def _file_path(ti):
    for k in ("file_path", "notebook_path", "Path", "TargetFile", "path"):
        v = ti.get(k)
        if isinstance(v, str) and v.strip():
            return v.strip()
    return ""


def _tool_and_input(data):
    tc = data.get("toolCall") if isinstance(data.get("toolCall"), dict) else {}
    name = str(data.get("tool_name") or tc.get("name") or "")
    raw = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else tc.get("args")
    return name, raw if isinstance(raw, dict) else {}


def what_of(name, ti):
    if name in ("Bash", "run_command"):
        d = re.sub(r"\s+", " ", str(ti.get("description") or ti.get("toolSummary") or "")).strip()
        return d[:90] or bash_words(ti.get("command") or ti.get("CommandLine"))
    if name in ("Edit", "Write", "MultiEdit", "NotebookEdit", "edit_file", "write_file"):
        verb = "Writing" if name == "write_file" else "Editing"
        return "%s %s" % (verb, os.path.basename(_file_path(ti) or "a file"))
    if name in ("SendMessage", "mcp__claude-code-remote__send_message", "send_message"):
        return "Sending a message"
    return ""


def changed_pieces(root, pieces, since, ti):
    """The numbers of the pieces whose file this call edits or that changed on disk since `since`."""
    edited = _file_path(ti)
    hit = []
    for x in pieces:
        for f in x.get("files") or []:
            p = os.path.join(root, f)
            try:
                new = os.path.getmtime(p) > since
            except OSError:
                new = False
            if new or (edited and (edited == p or edited.endswith("/" + f))):
                hit.append(x["n"])
                break
    return hit


def call_key(name, ti):
    return name + ":" + json.dumps(ti, sort_keys=True, ensure_ascii=False)[:4000]


def activity_main():
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0
    if not isinstance(data, dict):
        return 0
    role = str(os.environ.get("KIT_ROLE") or "").strip().lower()
    if os.environ.get("KIT_ACTIVITY") == "0":
        return 0
    root = project_dir(data)
    claude = is_claude_payload(data)
    ev = str(data.get("hook_event_name") or data.get("hookEventName") or "")
    if ev == "PostInvocation":
        return 0
    name, ti = _tool_and_input(data)
    said = ""
    # CL44: an agy part subagent inherits KIT_ROLE=orchestrator from `kit/up`; let part_post() check its own prompt.
    if role not in (("", "part") if claude else ("", "part", "orchestrator")):
        return act_say(said, claude)
    run = os.path.join(root, ".kit", "run", "activity")
    sid = act_sid(data)
    path = os.path.join(run, sid + ".json")
    try:
        with open(path, encoding="utf-8") as fh:
            st = json.load(fh)
    except (OSError, ValueError):
        st = {"since": time.time(), "actions": 0, "written": 0, "pieces": []}
    post = st.get("post")
    if os.environ.get("KIT_POST"):
        try:                                     # CL50: the worktree's recorded step first; KIT_POST when it agrees
            import task_sync
            post, note = task_sync.own_step(root, lambda: task_sync._part_post_from_branch(root))
        except Exception:
            post, note = os.environ["KIT_POST"], ""
        if note:
            said = (said + " " + note).strip() if said else note
    if post is None:
        try:
            import task_sync
            post = task_sync.part_post(data, st.setdefault("tt", {})) or ""
        except Exception:
            post = ""
        if post or role == "part":
            st["post"] = post
    if not post:
        if "post" in st:
            act_save(path, st)
        return act_say(said, claude)
    now = time.time()
    stop, before = ev == "Stop", ev == "PreToolUse"
    if not stop:
        if not before:
            st["actions"] = st.get("actions", 0) + 1
        # before a call: what it starts (a test run of minutes shows while it runs); after: what it did
        st["what"] = what_of(name, ti) or st.get("what") or ""
    pieces, pf = [], os.path.join(root, ".kit", "run", "pieces", post + ".json")
    try:
        with open(pf, encoding="utf-8") as fh:
            pieces = [x for x in json.load(fh) if isinstance(x, dict) and x.get("files")]
        if not st.get("checked"):                    # its first call: what changed since turn 1 wrote the file
            st["checked"] = os.path.getmtime(pf)
    except (OSError, ValueError):
        pass
    moved = changed_pieces(root, pieces, st.get("checked") or st["since"], ti) if pieces and not stop and not before else []
    st["checked"] = now
    if moved and moved != st.get("pieces"):
        st["pieces"] = moved
    if stop or moved or said or now - st.get("written", 0) >= EVERY:
        st["written"] = now
        doc = {"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)), "actions": st["actions"], "what": st.get("what") or "",
               "state": "stopped" if stop else "working", "pieces": st.get("pieces") or []}
        cli = os.path.join(root, ".kit", "board_cli.py")
        if os.path.isfile(cli):
            try:
                subprocess.Popen([sys.executable, "-I", cli, "set", "activity", post, "--data", json.dumps(doc, ensure_ascii=False)],
                                 cwd=root, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                 start_new_session=True)
            except OSError:
                pass
    act_save(path, st)
    return act_say(said, claude)


def act_say(text, claude=True):
    if text and claude:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": text}}))
    return 0


def act_save(path, st):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(st, fh)
    except OSError:
        pass


# ---------------------------------------------------------------- owner signal (was kit_owner_signal.py)
# M16: what the owner should never have to point out, said by the kit (Claude Code, web and computer).
#
# UserPromptSubmit, on every session (M19: a part, a review, the clerk too, not only the orchestrator; the role from
#     kit_orchestrator_guard.is_orchestrator, then kit_pre_compact.session_role, then KIT_ROLE): NR1 (2026-12-10:
#     "nothing should rely on regex to enforce stuff"): the CORRECTION and THANKS word lists are gone, and so is the
#     `<role>-error` ledger entry they wrote (the ledger holds rules only). Each turn he typed after a message of the
#     session is a row of the usage log (scripts/usage.py owner_turns: who typed, after what, in which role's chat),
#     which distil reads; whether a turn corrects is the reader's to judge, never a word's. owner_turn and mistake_of
#     stay here as the one definition of a turn he typed and of his words without the swearing.
#     Every prompt starts a new turn for the count below.
# PostToolUse (ArtifactData, Bash, Read): counts, per session and turn, the board calls, the runs of one test suite and
#     the reads of one document; past WASTE_LIMITS the session is told ONCE per kind and turn, in one line, to say the
#     cost to the owner and propose the cheaper rule, and the line goes to the ledger (theme `token-waste`) (the owner,
#     2026-11-30: "Shouldn't you be aware of when your wasting away tokens and surface it ???????").
#     TS1: a full run of the suites (run_all_tests.py --all, a bare --fresh, any run of it without --keep-going, or
#     `unittest discover` with no -p) is a breach the FIRST time: said at once and written to the ledger (theme
#     `full-suite`) (the owner, 2026-12-05: "running a full test suite is punishable by death").

WASTE_LIMITS = {"board": 6, "suite": 3, "reread": 3, "fullrun": 1}  # more than 6 board calls; a suite or a document the


# 3rd time; a full run of the suites the 1st (TS1)
NOT_HIS = ("Board comment from the owner", "[SYSTEM NOTIFICATION", "<task-notification>", "<cross-session", "<webhook-payload",
           "<child-session-event", "Your prompt is ", "Your prompt follows",   # IA1: a web launch's inline prompt (O89)
           # NR1 (2026-12-11): a subagent's report and another session's message arrive as user prompts, in the
           # harness's wrapper: the wrapper is the signal, never the words inside it
           "<agent-message", "Another Claude session sent a message")
# the roles whose chat the owner types in (guard_rules.FOREGROUND_ROLES): a background session's prompts are the kit's
FOREGROUND = ("", "orchestrator")


def typed_by_owner(prompt, role=None):
    """NR1: True when this prompt is the owner's own typing, read from its structure alone: a session the kit launched
    in the background (KIT_ROLE), a harness wrapper (NOT_HIS: an agent's or another session's message, a notification,
    a relayed board comment, a launch line) or an empty prompt is not his."""
    p = str(prompt or "")
    role = str((os.environ.get("KIT_ROLE") or "") if role is None else role).strip().lower()
    return bool(p.strip()) and role in FOREGROUND and not any(m in p[:400] for m in NOT_HIS)


# a test run: a segment of the command that starts a runner (python, pytest, node, after env and timeout) on tests;
# a file that only names a test (sed, git add, cat) is no run
RUNNER = re.compile(r"^\s*(?:\w+=\S*\s+)*(?:timeout\s+\S+\s+)?((?:python3?|pytest|node)\b.*test.*)$", re.I)


REDIRECT = re.compile(r"\s+\d?>.*$")


def full_run(seg):
    """TS1: this command segment runs the whole suite, or runs the runner without --keep-going (both refused by
    scripts/run_all_tests.py; a session that types one anyway is in breach, whatever the runner answers)."""
    seg = REDIRECT.sub("", str(seg or ""))
    if not re.match(r"^\s*(?:\S*=\S*\s+)*(?:timeout\s+\S+\s+)?python", seg):
        return False                                   # a text that only names a runner (a heredoc, an echo) runs nothing
    if re.search(r"\brun_all_tests(?:\.py)?\b", seg):
        if re.search(r"\bpython3?\s+(?:-\w+\s+)*-m\s+(?:py_compile|compileall|pyflakes|flake8|ast)\b", seg):
            return False                               # compiling or linting the runner's file runs no suite
        words = seg.split()
        if "--list" in words or "--clean" in words:
            return False
        tail = words[next(i for i, w in enumerate(words) if "run_all_tests" in w) + 1:]
        named = [w for i, w in enumerate(tail) if not w.startswith("-")
                 and not (i and tail[i - 1] in ("-j", "--since", "--main", "--max-seconds"))]
        return "--all" in tail or ("--fresh" in tail and not named) or "--keep-going" not in tail
    return bool(re.search(r"\bunittest\s+discover\b", seg) and not re.search(r"\s-p\s|\s--pattern\b", seg))


def follows_message(data, s=None):
    """NR1: True when this prompt answers a message of the session: its transcript holds an assistant message (Claude
    Code's `assistant`, agy's PLANNER_RESPONSE), read from the last 256 KB; with no transcript to read, an earlier turn
    of this session seen by this hook (`s`, its signal state)."""
    tp = str((data or {}).get("transcript_path") or (data or {}).get("transcriptPath") or "")
    try:
        with open(tp, "rb") as fh:
            fh.seek(max(0, os.path.getsize(tp) - 262144))
            tail = fh.read().decode("utf-8", "replace")
    except (OSError, ValueError):
        return int((s or {}).get("turn") or 0) > 0
    for line in tail.splitlines():
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if isinstance(e, dict) and e.get("type") in ("assistant", "PLANNER_RESPONSE"):
            return True
    return False


def owner_turn(prompt, data=None, s=None):
    """NR1: True when this prompt is a row: he typed it (no harness wrapper, NOT_HIS) and it follows a message of the
    session. No word in it decides."""
    p = str(prompt or "")
    return bool(p.strip()) and not any(m in p[:400] for m in NOT_HIS) and follows_message(data or {}, s)


# EM5 (the owner, 2026-12-04: "go ahead with the Gemini fixes"; O83..O85 were logged as "fuck", "fucking", "fuck"): the
# entry keeps the mistake in his words with the swearing taken out; a message that is only swearing is not logged
SWEAR = re.compile(r"\b(?:(?:a|an) (?=\w*(?:fuck|shit|bitch|cunt|dumb|stupid|idiot|moron|retard|puss|fag|ass)))?(?:the (?:fuck|hell)|fuck\w*|f\*+\w*|shit\w*|bullshit|wtf|bitch\w*|cunt\w*|dumb|stupid|idiot\w*|"
                   r"moron\w*|retard\w*|pussy|faggot\w*|damn\w*|ass(?:hole)?s?|crap|jesus|christ|omg|god ?damn\w*|"
                   r"like a|or what|literally)\b", re.I)


# EM6 (EM5's real-project run on harmonize, 2026-12-04: "the filter turns \"for fuck's sake\" into \"for 's sake\""): an oath
# goes whole, with what it holds ("for ...'s sake", "damn it", "holy shit", "oh my god", his French ones), before the single
# words go, so the sentence left reads as his ("Damn it, you pushed to main" -> "You pushed to main")
SWEAR_PHRASE = re.compile(
    r"(?<![\w'’])(?:"
    r"for (?:fuck|f\*+|feck|frig|god|christ|chris|pete|heaven|goodness)(?:['’]?s)? ?sakes?|for chrissakes?|for crying out loud|"
    r"(?:god ?)?(?:damn|dammit|damnit|goddammit|fuck|f\*+|screw|sod|bugger)(?:ed|ing)? (?:it|this|that|me|you|off|all)(?: all)?(?![\w'’])|"
    r"(?:god ?)?dam+n?it|goddam+n?it|"
    r"(?:holy|bloody|fucking|fuckin['’]?) (?:shit|crap|hell|cow|fuck|christ|god|moly)\w*|"
    r"you (?:(?:fucking|fuckin|dumb|stupid|little|absolute|retarded|bloody) )*(?:bitch|cunt|idiot|moron|retard|asshole|dumbass|pussy)\w*|"
    r"(?:oh )?my (?:fucking )?(?:god|gosh|lord)|oh (?:god|shit|fuck|crap|lord|man)|"
    r"(?:putain|bordel) de (?:merde|bordel|dieu)|nom d['’e] ?dieu|bon dieu(?: de merde)?|"
    r"putains? d['’e] ?|"
    r"[çc]a (?:me )?fait chier|fait chier|putain\w*|bordel|merde\w*|connard\w*|connasse\w*|abruti\w*"
    r")(?![\w'’])", re.I)


# measured: 2026-12-04, 11 of the owner's 87 board comments hold fewer than 3 words (a yes, an ok): what is left of a
# sentence after the swear words needs 3 words to be a request
MIN_WORDS = 3


# EM6 I7 (the owner, via orchestrator 6, 2026-12-04: "an insult or frustration-only sentence (\"why the fuck are you so
# slow\") is never logged as a rule. Only instructions or facts are"): a sentence made only of these words says how he
# feels, not what to do or what is so; it is skipped, and the next sentence that says something is the one kept
VENT_WORDS = frozenset((
    "you", "a", "an", "are", "what", "or", "i", "me", "it", "so", "then",
    "why", "how", "is", "was", "were", "be", "being", "am", "i'm", "you're", "your", "what's", "this", "that", "the", "of",
    "with", "at", "all", "just", "such", "really", "always", "still", "again", "today", "ever", "now", "yet", "even", "too",
    "very", "completely", "totally", "absolutely", "seriously", "honestly", "man", "come", "on", "do", "does", "don't",
    "doesn't", "never", "learn", "get", "time", "every", "wrong", "slow", "slowly", "useless", "lazy", "bad", "terrible",
    "awful", "annoying", "hopeless", "pathetic", "careless", "sloppy", "clueless", "incompetent", "ridiculous",
    "unbelievable", "insane", "joke", "kidding", "serious", "tired", "sick", "fed", "up", "frustrating", "exhausting",
    "useless", "worthless", "unreliable", "dense", "thick", "hard", "difficult", "impossible", "work", "with", "anything",
    "can't", "cannot", "believe", "god", "please", "oh", "ugh", "wow", "here", "we", "go", "same", "thing", "shit", "fuck"))


LINKS = frozenset(("so", "then", "and", "but", "ok", "okay", "well", "now", "also"))


def _vents(clause):
    """EM6 I7: a clause made only of VENT_WORDS, with at least one that is not a mere link ("so then," stays)."""
    ws = [w.lower().replace("’", "'") for w in re.findall(r"[A-Za-z][A-Za-z'’-]*", clause)]
    return bool(ws) and all(w in VENT_WORDS for w in ws) and not all(w in LINKS for w in ws)


def mistake_of(prompt):
    """The mistake he points out, in his words without the swearing: the first sentence that still says something
    (MIN_WORDS words or more once the swear words are out), or "" when nothing is left (a bare expletive, an insult)."""
    body = re.sub(r"```.*?```|^\s*>.*$", " ", str(prompt or ""), flags=re.S | re.M)
    for sent in re.findall(r"[^.!?\n]+[.!?]*", body):
        clean = re.sub(r"\s+", " ", SWEAR.sub(" ", SWEAR_PHRASE.sub(" ", sent)))
        clean = re.sub(r"(?<![\w])['’]s\b", " ", clean)          # EM6: never a possessive left without its word
        clean = re.sub(r"\s+([,?!.])", r"\1", clean)
        clean = re.sub(r",(?:\s*,)+", ",", clean).strip(" ,;:-")
        clean = re.sub(r"[,;:]+\s*([?!.])", r"\1", clean)          # EM6: "again, damn it." is "again.", never "again,."
        clean = re.sub(r"([?!.])[?!.]+", r"\1", clean)
        # EM6 I7: a clause that only vents ("You're hopeless, run the tests") goes, the instruction stays
        parts = re.split(r"(?<=[,;:])\s+", clean)
        keep = [c for c in parts if not _vents(c)]
        if keep and len(keep) < len(parts):
            clean = " ".join(keep).strip(" ,;:-")
            clean = re.sub(r"[,;:]+\s*$", "", clean)
            if parts[-1] not in keep and re.search(r"[?!.]$", parts[-1]) and not re.search(r"[?!.]$", clean):
                clean += parts[-1][-1]
        words = re.findall(r"[A-Za-z][A-Za-z'’-]*", clean)
        if len(words) >= MIN_WORDS and not all(w.lower().replace("’", "'") in VENT_WORDS for w in words):
            return clean[:1].upper() + clean[1:]
    return ""


def _state_path(data):
    sid = re.sub(r"[^A-Za-z0-9._-]", "_", str(data.get("session_id") or data.get("conversationId") or "x"))
    return os.path.join(os.environ.get("KIT_SIGNAL_DIR") or tempfile.gettempdir(), "kit-signal-%s.json" % sid)


def sig_load(data):
    try:
        with open(_state_path(data), encoding="utf-8") as fh:
            s = json.load(fh)
            return s if isinstance(s, dict) else {}
    except (OSError, ValueError):
        return {}


def sig_save(data, s):
    try:
        with open(_state_path(data), "w", encoding="utf-8") as fh:
            json.dump(s, fh)
    except OSError:
        pass


def _ledger(data):
    root = project_dir(data)
    for d in (os.path.join(root, ".kit"), os.path.join(root, "kit"), os.path.dirname(os.path.dirname(os.path.abspath(__file__)))):
        if os.path.isfile(os.path.join(d, "ledger.py")):
            sys.path.insert(0, d)
            try:
                import ledger  # noqa: E402
                return ledger
            except Exception:  # noqa: BLE001 - a broken ledger never blocks a prompt
                return None
            finally:
                sys.path.remove(d)
    return None


def _observe(data, summary, quote, theme, role="", refines=""):
    led = _ledger(data)
    if led is None:
        return None
    try:
        src = "session %s" % (data.get("session_id") or "?") + (" (%s)" % role if role else "")
        return led.observe(memory_dir(data), summary, quote=quote, source=src,
                           theme=theme, kind="observation", refines=refines)
    except Exception:  # noqa: BLE001
        return None


def _live_on_theme(data, theme):
    """EM5: the id of the live observation on this theme with no check (O86, O87 and O88 were three on `part-error`):
    the next correction rewrites it, its old wording goes to the archive; "" when there is none."""
    led = _ledger(data)
    if led is None:
        return ""
    norm = lambda s: re.sub(r"(?<=[a-z]{3})s$", "", re.sub(r"[\s_-]+", " ", str(s or "").strip().lower()))  # noqa: E731
    try:
        return next((e["id"] for e in led.load_entries(memory_dir(data)) if e.get("status") == "active"
                     and e.get("kind") == "observation" and norm(e.get("theme")) == norm(theme)), "")
    except Exception:  # noqa: BLE001
        return ""


def _theme_checked(data, theme):
    """EM2: a live ledger entry on this theme already names a check (the 15 WASTE lines were one theme, one check:
    this hook): the line is said in the turn, never added again to the ledger."""
    led = _ledger(data)
    if led is None:
        return False
    norm = lambda s: re.sub(r"(?<=[a-z]{3})s$", "", re.sub(r"[\s_-]+", " ", str(s or "").strip().lower()))  # noqa: E731
    try:
        return any(e.get("status") in ("active", "proposed") and norm(e.get("theme")) == norm(theme)
                   and led.check_specs(e.get("enforced_by")) for e in led.load_entries(memory_dir(data)))
    except Exception:  # noqa: BLE001
        return False


def _is_orchestrator(data):
    try:
        import guard as kit_orchestrator_guard
        return kit_orchestrator_guard.is_orchestrator(data)
    except Exception:  # noqa: BLE001 - the guard missing never blocks a prompt
        return (os.environ.get("KIT_ROLE") or "") == "orchestrator"


ROLES = ("orchestrator", "part", "review", "clerk")


def role_of(data):
    """M19: this session's role, for the entry: orchestrator (the one test), else what kit_pre_compact.session_role or
    KIT_ROLE says (part, review, clerk), else "session" (a role nothing names is still logged)."""
    if _is_orchestrator(data):
        return "orchestrator"
    role = None
    try:
        from sessions import session_role
        role = session_role(data, project_dir(data))
    except Exception:  # noqa: BLE001 - without it, KIT_ROLE
        role = None
    role = role if role in ROLES else os.environ.get("KIT_ROLE")
    return role if role in ROLES else "session"


def on_prompt(data):
    """A new turn: the per-turn counts start again. NR1: his turns are no longer judged or written here; the usage row
    (scripts/usage.py owner_turns, on the kit-usage branch) holds each turn he typed after a message of the session,
    and distil reads them (the ledger holds rules only). Returns None (it writes no entry)."""
    prev = sig_load(data)
    sig_save(data, {"turn": int(prev.get("turn") or 0) + 1, "counts": {}, "told": [], "seen": prev.get("seen", [])[-50:]})
    return None


def _keys(data):
    """What this tool call counts as: [(kind, key)]."""
    tool = str(data.get("tool_name") or "")
    ti = data.get("tool_input") or {}
    out = []
    if tool == "ArtifactData":
        out.append(("board", "calls"))
        if ti.get("action") == "get":
            out.append(("reread", "%s/%s" % (ti.get("collection"), ti.get("doc_id"))))
    elif tool == "Read":
        out.append(("reread", "%s:%s:%s" % (ti.get("file_path"), ti.get("offset") or "", ti.get("limit") or "")))
    elif tool == "Bash":
        for seg in re.split(r"&&|\|\||[;|&\n]", str(ti.get("command") or "")):
            if full_run(seg):
                out.append(("fullrun", re.sub(r"\s+", " ", REDIRECT.sub("", seg)).strip()))
            m = RUNNER.match(seg)
            if m and not re.search(r"\brun_all_tests\S*\s.*--(?:list|clean)\b", seg):
                out.append(("suite", re.sub(r"\s+", " ", REDIRECT.sub("", m.group(1))).strip()))
    return out


def waste_line(kind, key, n):
    what = {"board": "%d board calls (ArtifactData) this turn" % n,
            "suite": "the same tests run %d times this turn (`%s`)" % (n, key[:60]),
            "reread": "the same document read %d times this turn (%s)" % (n, key[:60]),
            "fullrun": "a full run of the suites (`%s`): a breach of the owner's rule (2026-12-05: \"running a full test "
                       "suite is punishable by death\")" % key[:80]}[kind]
    cheaper = {"board": "batch them: `kit.py resume` makes the one filtered read, `kit.py artifact post <id>` the one pinned write (CL91)",
               "suite": "run only the failing test until it passes, then the suites your change touches once, with --keep-going",
               "fullrun": "run none (D18): `kit.py land` runs the suites the change reaches",
               "reread": "read it once and keep what you need, or read only the part you need"}[kind]
    return ("WASTE: %s. Say the cost to the owner in one line and propose the cheaper rule (%s)." % (what, cheaper))


def on_tool(data):
    """The one-line waste notice to give the session now, or ""."""
    keys = _keys(data)
    if not keys:
        return ""
    s = sig_load(data)
    s.setdefault("counts", {})
    s.setdefault("told", [])
    said = []
    for kind, key in keys:
        k = "%s|%s" % (kind, key)
        n = s["counts"][k] = int(s["counts"].get(k) or 0) + 1
        over = n > WASTE_LIMITS[kind] if kind == "board" else n >= WASTE_LIMITS[kind]
        if over and kind not in s["told"]:
            s["told"].append(kind)
            line = waste_line(kind, key, n)
            said.append(line)
            theme = "full-suite" if kind == "fullrun" else "token-waste"
            if not _theme_checked(data, theme):           # EM2: the hook saying it IS the check (ledger O18)
                _observe(data, line[:200], "", theme)
    sig_save(data, s)
    return " ".join(said)


# LQ1 (D8), NR1 (the owner, 2026-12-10: "nothing should rely on regex to enforce stuff"): RULE_SHAPED matched "should,
# must, never..." in any prompt and told the session "The owner states a rule", agents' reports and other sessions'
# messages included. Now the hook never judges his words: on a turn he typed (typed_by_owner, its structure), it
# reminds the session once to route what should outlive the turn; the session judges whether there is any. And it
# never names the ledger (the owner, 2026-12-11: "You've put in rule ledger what belongs in post context... not the
# first time"): the router (`kit.py where`, CT1) says ledger, the job's post or his preferences.
# RG1: it hands the router's save, never an end store: the router writes where its questions say.
RULE_HINT = ("If the owner's message holds something that must outlive this turn (his design or context for a job, a "
             "rule, a preference), save it through the router: python3 -I .kit/kit.py where \"<the thing>\" --save "
             "[--post <the job's post>] [--check <its check>] [--owner] (a job's design goes on that job's post as "
             "context, not in the ledger). Nothing to keep: nothing to do.")


def rule_hint(prompt, role=None):
    """The context line for a prompt the owner typed, or "" (an agent's or session's message, a background session)."""
    return RULE_HINT if typed_by_owner(prompt, role) else ""


def signal_main():
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0
    ev = data.get("hook_event_name") or data.get("hookEventName") or ""
    try:
        if ev == "UserPromptSubmit":
            on_prompt(data)
            hint = rule_hint(data.get("prompt"))
            if hint:
                print(json.dumps({"hookSpecificOutput": {"hookEventName": ev, "additionalContext": hint}}, ensure_ascii=False))
        elif ev == "PostToolUse":
            text = on_tool(data)
            if text:
                print(json.dumps({"hookSpecificOutput": {"hookEventName": ev, "additionalContext": text}}, ensure_ascii=False))
    except Exception:  # noqa: BLE001 - this hook only notes; it never stops a session
        return 0
    return 0


# ---------------------------------------------------------------- board records (was kit_board_guard.py)
# Claude Code PostToolUse (ArtifactData, create_session), every session on an Artifact board.
#
# CL91 (the owner's design, 2026-11-29/30): the sync layer is gone; a session writes its own post with the plain
# ArtifactData calls, pinned to the version its last read or write reply gave. This hook only records what the replies
# say, so no session copies a number by hand:
#   - PostToolUse ArtifactData: each read document's version, each write's new version, and a refused write (its
#     current version) go to .kit/run/artifact/seen.json (board_store.seen_record); `kit.py artifact post <id>` reads it
#     to pin the next write, or to re-read the one document a refusal names;
#   - PostToolUse create_session: a part started from `kit.py launch <post>` (its mark .kit/run/launch/<post>.json): LN1,
#     the hook runs the second half itself, `kit.py launch <post> --session-id <id> --recorded` (the local copy and git;
#     the part's own turn-1 write carries the post to the board), so a web launch is two tool calls; it names the
#     command only when that run failed.
# The CL30 Stop check ("NOT ON THE LIVE BOARD YET") and the push reminder after a local write are removed with the layer
# they served. Silent on a local board and for the orchestrator's subagents. Never refuses a tool.

PART_PROMPT = re.compile(r"^Your prompt is (?:docs/prompts/([\w.-]+)\.md\b|printed by `python3 -I \.kit/kit\.py (?:resume|start) --role part --post ([\w.-]+)`)")  # CL77, P3.2b: every form


def artifact_board(data):
    if os.environ.get("KIT_ARTIFACT_URL"):
        return True
    c = config(data)
    k = c.get("kit") or {}
    a = k.get("artifact") if isinstance(k.get("artifact"), dict) else {}
    return any("claude.ai/" in str(u or "") for u in (c.get("board_url"), k.get("artifact_url"), a.get("url")))


def artifact_steps_here():
    """CL51 / R5: the Artifact steps are Claude Code web's alone (PLATFORM_RULES['artifact_steps'] in scripts/kit.py:
    web True, every other platform False), decided from where this session runs, never from the config. On a computer
    the local board is the board, and nothing here records Artifact versions."""
    if os.environ.get("KIT_ARTIFACT_ON_COMPUTER"):
        return True
    p = str(os.environ.get("KIT_PLATFORM") or "").strip().lower()
    if p:
        return p == "web"
    return (str(os.environ.get("CLAUDE_CODE_REMOTE") or "").lower() in ("1", "true", "yes")
            or bool(os.environ.get("CLAUDE_CODE_REMOTE_SESSION_ID")))


def art_dir(root):
    return os.environ.get("KIT_ARTIFACT_DIR") or os.path.join(root, ".kit", "run", "artifact")


def launch_dir(root):
    return os.path.join(root, ".kit", "run", "launch")


def say(event, text):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}))


def session_of(resp):
    m = re.search(r"\bsession_[A-Za-z0-9]{4,}\b", json.dumps(resp) if not isinstance(resp, str) else resp)
    return m.group(0) if m else ""


def on_create_session(root, ti, resp):
    m = PART_PROMPT.match(str(ti.get("prompt") or "").strip())
    if not m:
        return
    pid = m.group(1) or m.group(2)
    p = os.path.join(launch_dir(root), pid + ".json")
    try:
        with open(p, encoding="utf-8") as fh:
            mark = json.load(fh)
    except (OSError, ValueError):
        return
    sid = session_of(resp)
    mark.update(called=True, session_id=sid)
    try:
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(mark, fh)
    except OSError:
        pass
    done, why = record_launch(root, pid, sid)
    if done:                                     # LN1: the launch's last call was create_session; nothing else to make
        say("PostToolUse", "LAUNCHED %s: %s" % (pid, why))
        return
    say("PostToolUse", "LAUNCH, second half (the hook could not record it: %s): run `python3 -I .kit/kit.py launch %s "
        "--session-id %s` now: the post and its Trains row then carry this session (then `kit.py artifact post %s` "
        "writes it to the Artifact)." % (why, pid, sid or "<the session_id>", pid))


def record_launch(root, pid, sid):
    """LN1: `kit.py launch <pid> --session-id <sid> --recorded`, run here. (True, its line) or (False, why)."""
    if not sid:
        return False, "create_session returned no session id"
    tool = os.path.join(root, ".kit", "kit.py")
    if not os.path.isfile(tool):
        return False, "no .kit/kit.py"
    try:
        cmd = [sys.executable, "-I", tool, "launch", pid, "--session-id", sid, "--recorded"]
        # signal: the call's own exit decides; the timeout only stops a launch record that hangs (local writes, ~1 s)
        r = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        return False, str(e)[:160]
    line = (r.stdout or "").strip().splitlines()
    if r.returncode != 0 or not line:
        return False, ((r.stdout or "") + (r.stderr or "")).strip()[-200:] or "exit %d" % r.returncode
    return True, line[-1][:300]


def records_main():
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0
    if data.get("agent_id") or data.get("agent_type") or "/subagents/" in str(data.get("transcript_path") or ""):
        return 0
    if not artifact_board(data) or not artifact_steps_here():
        return 0
    root = project_dir(data)
    ev = str(data.get("hook_event_name") or "")
    name = str(data.get("tool_name") or "")
    ti = data.get("tool_input") or {}
    said = store_form_news(root, data, ev, str(data.get("kit_store_tool") or name))   # A1e: the form this session has
    if said:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": ev, "additionalContext": said}}))
    if ev == "PostToolUse" and name.endswith("create_session"):
        on_create_session(root, ti, data.get("tool_response"))
    elif ev in ("PostToolUse", "PostToolUseFailure") and name == "ArtifactData":
        # CL72: the versions and the batch outcome this reply names, read here so no session copies a number by hand
        resp = data.get("tool_response")
        err = isinstance(resp, dict) and bool(resp.get("is_error") or resp.get("isError"))
        if ev == "PostToolUseFailure":               # BW1: a refused write arrives only here, its text in "error"
            resp, err = data.get("error") if data.get("error") is not None else resp, True
        kc = board_store(root)
        if hasattr(kc, "seen_record") and kc.board_call(ti):
            try:
                seen = kc.seen_record(art_dir(root), ti, resp, error=err)
            except (OSError, ValueError):
                seen = None
            say = refused_next(ti, seen) if err and seen else ""
            if say and retried(ti, seen):             # LS2: a refused write retried and refused again: its cause, now
                jit = redo_now(root, BOARD_WRITE_CAUSE, data.get("session_id"))
                say = "%s\n%s" % (say, jit) if jit else say
            if say:
                print(json.dumps({"hookSpecificOutput": {"hookEventName": ev, "additionalContext": say}}))
    return 0


def sessions_main():
    """PostToolUse list_sessions / get_session: the reply goes to board_facts.sessions_record, the one record resume
    reads (the owner, 2026-12-11: the orchestrator never ran `kit.py sessions record` by hand). Silent."""
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0
    resp = data.get("tool_response")
    if resp is None or (isinstance(resp, dict) and (resp.get("is_error") or resp.get("isError"))):
        return 0
    bf = kitcore(project_dir(data), "board_facts")
    if bf is not None:
        bf.sessions_record(resp)
    return 0


NO_SUCH_TOOL = re.compile(r"No such tool available: (ArtifactData|mcp__claude-artifacts__\w+)")


def store_form_news(root, data, ev, name):
    """A1e: record the store tool's form this call shows (it went through, or it is dead: "No such tool" or a failed
    input validation), and the line to say once when a form has just died, else "". A call to a tool the session lacks
    may reach no hook, so the transcript's tail is read too (64 KiB, on a store call or a failure only)."""
    kc = board_store(root)
    if not hasattr(kc, "form_seen"):
        return ""
    base = art_dir(root)
    if ev in ("PostToolUse", "PostToolUseFailure") and kc.store_form(name):
        resp = data.get("error") if ev == "PostToolUseFailure" else data.get("tool_response")
        err = ev == "PostToolUseFailure" or (isinstance(resp, dict) and bool(resp.get("is_error") or resp.get("isError")))
        said = kc.form_seen(name, json.dumps(resp, ensure_ascii=False)[:2000] if err else None, base=base)
        if said or not err:
            return said
    tp = str(data.get("transcript_path") or "")
    if not tp or not os.path.isfile(tp):
        return ""
    try:
        with open(tp, "rb") as fh:
            fh.seek(max(0, os.path.getsize(tp) - 65536))
            tail = fh.read().decode("utf-8", "replace")
    except OSError:
        return ""
    dead = set(kc.forms_read(base).get("dead") or [])
    for m in NO_SUCH_TOOL.finditer(tail):
        if kc.store_form(m.group(1)) not in dead:
            return kc.form_seen(m.group(1), m.group(0), base=base)
    return ""


BOARD_WRITE_CAUSE = "another step: board write refused (a batch or pinned update met another writer)"  # kit.py's redo cause


def retried(ti, seen):
    """LS2: this write is a retry of one already refused (the same document refused twice or more)."""
    key = "%s/%s" % (ti.get("collection"), ti.get("doc_id"))
    return int((((seen or {}).get("refused") or {}).get(key) or {}).get("n") or 0) >= 2


# signal: the call's own exit decides; the timeout only stops a `kit.py redo jit` that hangs (it reads one log file)
def redo_now(root, cause, session=None, timeout=20):
    """LS2: the redo log's line for `cause`, said once a session (`kit.py redo jit`), or "" (none counted, said already,
    no kit here). The kit owns the log and the once; a hook only asks."""
    import subprocess
    kit = os.path.join(root, ".kit", "kit.py")
    if not os.path.isfile(kit):
        return ""
    a = [sys.executable, "-I", kit, "redo", "jit", "--cause", cause]
    if session:
        a += ["--session", str(session)]
    try:
        r = subprocess.run(a, cwd=root, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return ""
    return r.stdout.strip() if r.returncode == 0 else ""


def refused_next(ti, seen):
    """BW1: what the session does after a refused board write, said once: its own post goes again at once, pinned to the
    version the refusal named (no re-read); a comment is never sent again (it is there already, or not this session's)."""
    act, coll, did = str(ti.get("action") or ""), str(ti.get("collection") or ""), str(ti.get("doc_id") or "")
    if act not in ("set", "update", "str_replace") or not did:
        return ""
    rec = ((seen or {}).get("refused") or {}).get("%s/%s" % (coll, did)) or {}
    if coll.endswith("/comments"):
        return ("BOARD: the Artifact refused comment %s (it is there already): the kit never sends it again; do not "
                "retry it by hand." % did)
    if not coll.endswith("/posts"):
        return ""
    if int(rec.get("n") or 0) >= 2:
        return ("BOARD: post %s was refused twice; `python3 -I .kit/kit.py artifact post %s --again` re-reads it once "
                "more." % (did, did))
    cur = rec.get("current")
    return ("BOARD: post %s was written by another session (%s): run `python3 -I .kit/kit.py artifact post %s` now: it "
            "sends only your changed fields, %s, with no re-read." % (
                did, "now at version %s" % cur if cur else "its version not named", did,
                "pinned to version %s" % cur if cur else "after one read of that document"))


# ---------------------------------------------------------------- phone notifications (was kit_notify.py)
# Claude Code hook (PostToolUse ArtifactData): phone notifications for an Artifact board.
#
# The local board's server notifies by itself; an Artifact has none, so the session that writes a post or an answer there
# does it, by the same rules and to the same topic (.kit/notify.py). A post's lane before the write is what the last sync
# saw (.kit/run/artifact/base). Off while no topic is set. Never blocks; a notification that did not leave is told to the
# session (a web environment whose network does not allow the ntfy host).

def notify_module(root):
    here = os.path.dirname(os.path.abspath(__file__))
    up3 = os.path.dirname(os.path.dirname(os.path.dirname(here)))           # .claude/hooks/kit -> the project
    for p in (os.path.join(root, ".kit", "notify.py"), os.path.join(os.path.dirname(here), "notify.py"),
              os.path.join(up3, ".kit", "notify.py")):
        if os.path.isfile(p):
            spec = importlib.util.spec_from_file_location("kit_notify_rules", p)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    return None


def notify_writes(ti):
    items = ti.get("writes") if ti.get("action") == "batch" else [ti]
    out = []
    for w in items or []:
        if not isinstance(w, dict) or w.get("op", ti.get("action")) not in ("set", "update"):
            continue
        data = w.get("data")
        if data is None and w.get("file_path"):
            try:
                with open(w["file_path"], encoding="utf-8") as fh:
                    data = json.load(fh)
            except (OSError, ValueError):
                data = {}
        out.append((str(w.get("collection") or ""), str(w.get("doc_id") or ""), data if isinstance(data, dict) else {}))
    return out


def lane_before(n, root, project, coll, doc_id):
    """The lane the last sync saw for this post, or None. This project's own board is saved without its repos/<id>/."""
    parts = [x for x in coll.split("/") if x and x != ".."]
    if len(parts) == 3 and parts[1] in (n.slug(project), n.slug(os.path.basename(root))):
        parts = parts[2:]
    p = os.path.join(root, ".kit", "run", "artifact", "base", *parts, os.path.basename(doc_id) + ".json")
    try:
        with open(p, encoding="utf-8") as fh:
            return (json.load(fh) or {}).get("column")
    except (OSError, ValueError, AttributeError):
        return None


def notify_main():
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        data = {}
    out = {}
    if isinstance(data, dict) and data.get("tool_name") == "ArtifactData":
        try:
            root = project_dir(data)
            n = notify_module(root)
            cfg = n.settings(root) if n else {}
            why, sent = "", 0
            for coll, doc_id, d in notify_writes(data.get("tool_input") or {}) if cfg.get("url") else []:
                if sent >= 5:
                    break
                ok, w = n.announce(root, cfg, coll, doc_id, d, prev=lane_before(n, root, cfg["project"], coll, doc_id))
                sent += ok
                why = why or w
                if w:
                    break                       # the same host again would cost its timeout each time
            if why:
                out = {"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext":
                       "The phone notification did not leave (%s): the owner was not told of this write." % why}}
        except Exception:  # never fail the tool call for a notification
            out = {}
    print(json.dumps(out))
    return 0


# ---------------------------------------------------------------- cards reminder (was kit_cards_reminder.py)
# Claude Code hook: remind the ORCHESTRATOR to rebuild the "Where we are" card and the trains (the kit-cards agent)
# at the moments they go stale, so the card no longer depends on its memory of .kit/orchestrator.md (the owner,
# 2026-11-22: the card was a day old because no Done had called kit-cards).
#
# Fires (PostToolUse / UserPromptSubmit), only in the orchestrator's session (it writes its id to
# /tmp/kit-orchestrator-session at start, .kit/orchestrator.md step 1; or KIT_ROLE=orchestrator):
#   - a part reports back: the prompt holds "Done. Check post <id>";
#   - a post is written with column "done" or priority 1 (ArtifactData set/update/batch on posts);
#   - a train with several steps is planned: one ArtifactData batch writes 2+ posts naming a train, or a post with
#     `parent` (a step that continues another);
#   - (LN1: no longer at a launch: a web launch is two tool calls, the card follows at the next Done).
# Silent otherwise. At most once per 2 minutes, so a burst of writes gives one reminder.

MARK = os.path.join(tempfile.gettempdir(), "kit-orchestrator-session")


LAST = os.path.join(tempfile.gettempdir(), "kit-cards-reminder-last")


# signal: the reminder fires on the orchestrator's own Done and launch; 120 seconds only keeps two of them in one turn
# from reminding twice
QUIET_S = 120


REMINDER = ("CARDS: %s. Rebuild \"Where we are\" and the trains now: Agent tool, subagent_type \"kit-cards\", prompt "
            "\"rebuild the cards\" (.kit/orchestrator.md step 2); never list the posts yourself.")


def is_orchestrator(data=None):
    """M12: the mark this session wrote, else the guard's test, `session_role` (a takeover mid-session counts;
    KIT_ROLE only when nothing says)."""
    if not data and os.environ.get("KIT_ROLE"):
        return os.environ.get("KIT_ROLE") == "orchestrator"
    try:
        mine = open(MARK, encoding="utf-8").read().strip()
    except OSError:
        mine = ""
    cur = os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if mine and (not cur or mine == cur or mine.endswith(cur) or cur.endswith(mine)):
        return True
    # CL30: the orchestrator guard's own test (<PROJECT>_ROLE, branch prefix, the first prompt): an orchestrator that
    # never wrote the mark (every web one) was never reminded
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import guard as kit_orchestrator_guard
        return bool(data) and kit_orchestrator_guard.is_orchestrator(data)
    except Exception:  # noqa: BLE001 - a missing guard never breaks the reminder
        return False


def post_writes(tool_input):
    """[(doc_id, data)] of the posts an ArtifactData call writes (data read from file_path when given)."""
    ti = tool_input or {}
    items = ti.get("writes") if ti.get("action") == "batch" else [ti]
    out = []
    for w in items or []:
        if not isinstance(w, dict) or w.get("collection") != "posts" or w.get("op", ti.get("action")) not in ("set", "update"):
            continue
        data = w.get("data")
        if data is None and w.get("file_path"):
            try:
                data = json.load(open(w["file_path"], encoding="utf-8"))
            except (OSError, ValueError):
                data = {}
        if str(w.get("doc_id") or "").startswith("_"):
            continue
        out.append((w.get("doc_id"), data if isinstance(data, dict) else {}))
    return out


def why(event, data):
    if event == "UserPromptSubmit":
        m = re.search(r"Done\. Check post (\S+?)[.\s]", str(data.get("prompt") or "") + " ")
        return "part %s reported Done" % m.group(1) if m else ""
    name = str(data.get("tool_name") or "")
    if name.endswith("create_session"):
        return ""          # LN1: a launch is two calls; the Trains card follows at the next Done (it was one more per launch)
    if name != "ArtifactData":
        return ""
    ws = post_writes(data.get("tool_input"))
    done = [d for d, x in ws if x.get("column") == "done"]
    p1 = [d for d, x in ws if str(x.get("priority")) == "1"]
    trains = [d for d, x in ws if x.get("train")]
    cont = [d for d, x in ws if x.get("parent")]
    if done:
        return "post %s moved to Done" % ", ".join(done)
    if len(trains) >= 2 or cont:
        return "a train with several steps was planned (%s)" % ", ".join(trains or cont)
    if p1:
        return "priority-1 post %s written" % ", ".join(p1)
    return ""


def cards_main():
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        print("{}")
        return 0
    event = str(data.get("hook_event_name") or "")
    reason = why(event, data) if is_orchestrator(data) else ""
    sid = re.sub(r"[^A-Za-z0-9._-]", "_", str(data.get("session_id") or ""))
    last = "%s-%s" % (LAST, sid) if sid else LAST          # CL30: one quiet time per session
    if not reason:
        print("{}")
        return 0
    try:
        if time.time() - os.path.getmtime(last) < QUIET_S:
            print("{}")
            return 0
    except OSError:
        pass
    try:
        open(last, "w").write(reason)
    except OSError:
        pass
    text = REMINDER % reason
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}))
    return 0


# ---------------------------------------------------------------- board up (was kit_board_up.py)
# Claude Code UserPromptSubmit, a web session on an Artifact board (BW1).
#
# The owner, 2026-12-04: "a zero-token hook keeps the board server up". Before every prompt the local board server is
# checked and, when it stopped, started again by this script (.kit/web_takeover.py ensure_up), so no kit command fails
# on a stopped board and no turn spends a tool call to restart it. Silent when the board is up; when it had to start it,
# one line of context says so. The stop is logged in .kit/run/web-board.log with the process that is gone.
#
# Only where the Artifact steps run (PLATFORM_RULES['artifact_steps']: Claude Code web) and where this container took the
# board over (web_takeover made its board.db). Never refuses anything.

def takeover(root):
    """The project's web_takeover.py (it knows the project's board), else the kit's own source next to this hook."""
    here = os.path.dirname(os.path.abspath(__file__))
    for p in (os.path.join(root, ".kit", "web_takeover.py"), os.path.join(os.path.dirname(here), "web_takeover.py")):
        if os.path.isfile(p):
            spec = importlib.util.spec_from_file_location("kit_web_takeover_up", p)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            if hasattr(mod, "ensure_up"):
                return mod
    return None


def up_main():
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        data = {}
    if data.get("agent_id") or data.get("agent_type"):
        return 0
    if not artifact_steps_here() or not artifact_board(data):
        return 0
    try:
        mod = takeover(project_dir(data))
        out = mod.ensure_up("the prompt hook (kit_board_up.py)") if mod else ""
    except Exception as e:  # noqa: BLE001 - a hook that informs: said, never a block
        out = "BOARD: the check that the board server is up failed: %s: %s" % (type(e).__name__, e)
    if out:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": str(data.get("hook_event_name") or "UserPromptSubmit"),
                                                 "additionalContext": out}}))
    return 0


# ---------------------------------------------------------------- typing dots (was kit_board_typing.py)
# agy PreInvocation: when the owner's forwarded comment reaches a session, remind it to set the typing dots first.
# Silent on every other prompt (and fires at most once per distinct prompt).

TYPING_PAT = re.compile(r"Board comment from the owner on your post (\S+?),")


def typing_main():
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        print("{}")
        return 0
    claude = is_claude_payload(data)
    prompt = str(data.get("lastUserInput") or data.get("prompt") or "")
    m = TYPING_PAT.search(prompt)
    if not m:
        if not claude:
            print("{}")
        return 0
    if claude:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit", "additionalContext":
              "TYPING: before you write the answer, `ArtifactData` `set` `typing/%s` {from: \"<your part>\", at: <now>} "
              "(.kit/BOARD.md § Comments); the owner sees dots until your comment lands." % m.group(1)}}))
        return 0
    cid = str(data.get("conversationId") or "x")
    h = hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:16]
    mark = os.path.join(tempfile.gettempdir(), "kit-typing-%s" % cid)
    try:
        if open(mark, encoding="utf-8").read() == h:
            print("{}")
            return 0
    except OSError:
        pass
    try:
        open(mark, "w", encoding="utf-8").write(h)
    except OSError:
        pass
    msg = ("TYPING: before you write the answer, set `typing/%s` with "
           "`python3 -I .kit/board_cli.py set typing %s --data '{\"from\":\"<your part>\",\"at\":\"<now>\"}'` "
           "(.kit/BOARD.md § Comments); the owner sees dots until your comment lands." % (m.group(1), m.group(1)))
    print(json.dumps({"injectSteps": [{"systemMessage": {"systemMessage": msg}}]}, ensure_ascii=False))
    return 0


# ---------------------------------------------------------------- every call, and the loop breaker (was kit_loop.py)
# P2.4 kept the exact repeat; P2.4b brings LG1's other kinds back (loop_kinds.detect: same refusal, refused again,
# cycle, trunk chase) as one-line notices: no tool is ever refused and a part is never locked out (the owner chose
# notices only, 2026-12-08). Replayed on LG1's recorded loops: 79 of 79 caught, 1 false fire in 24 normal sessions.

# measured: LG1's replay of 43 real loops (scripts/loop_replay.py): the same call 5 times in a row caught every
# repeat loop with 1 false fire in 24 normal sessions; here it must also fail the same way each time
REPEAT = 5


def obs_sid(data):
    return re.sub(r"[^\w.-]", "_", str(data.get("session_id") or data.get("conversationId") or data.get("conversation_id") or "session"))


def _tool_of(data):
    tc = data.get("toolCall") if isinstance(data.get("toolCall"), dict) else {}
    name = str(data.get("tool_name") or tc.get("name") or "")
    ti = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else tc.get("args") if isinstance(tc.get("args"), dict) else {}
    return name, ti


def _resp_text(data, ev):
    if ev == "PostToolUseFailure":
        e = data.get("error")
        return e if isinstance(e, str) else json.dumps(e)[:2000] if e is not None else ""
    r = data.get("tool_response")
    if isinstance(r, dict):
        for k in ("stdout", "output", "content", "text", "error", "stderr"):
            v = r.get(k)
            if isinstance(v, str) and v.strip():
                return v
            if isinstance(v, list):
                return " ".join(str(x.get("text") if isinstance(x, dict) else x) for x in v)[:2000]
        return ""
    return str(r or "")


def _resp_failed(data, ev):
    if ev == "PostToolUseFailure":
        return True
    r = data.get("tool_response")
    if isinstance(r, dict):
        if r.get("is_error") or r.get("isError") or r.get("interrupted"):
            return True
        code = r.get("exit_code", r.get("exitCode", r.get("returnCode")))
        return isinstance(code, int) and code != 0
    return False


def err_hash(text):
    """The error with what changes from one run to the next taken out (numbers, hashes, times, temp paths), hashed."""
    t = re.sub(r"/tmp/[\w./-]+", "<tmp>", str(text or ""))
    t = re.sub(r"\b[0-9a-f]{7,40}\b", "#", t)
    t = re.sub(r"\d+(?:[.:]\d+)*", "#", t)
    t = re.sub(r"\s+", " ", t).strip().lower()[:2000]
    return hashlib.sha256(t.encode("utf-8")).hexdigest()[:12]


def _jload(path):
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _jsave(path, st):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(st, fh)
        os.replace(tmp, path)
    except OSError:
        pass


def post_of(root, data):
    """The step this session works on: KIT_POST, else what the activity part recorded for it; '' when none."""
    if os.environ.get("KIT_POST"):
        return os.environ["KIT_POST"]
    return str(_jload(os.path.join(root, ".kit", "run", "activity", obs_sid(data) + ".json")).get("post") or "")


def stop_line(post, n, tool):
    return ("LOOP (repeat): the same %s call failed the same way %d times in a row. Stop here, do not retry: run "
            "`python3 -I .kit/kit.py loop %s --kind repeat` (it writes the evidence in your post, checkpoints and pushes "
            "your branch, and prints the one line for the orchestrator), make the calls it prints, and end your turn."
            % (tool, n, post))


def say_line(n, tool):
    return ("LOOP (repeat): the same %s call failed the same way %d times in a row: it is not getting anywhere. Change "
            "the approach, or stop and say what blocks you." % (tool, n))


def kind_line(det):
    return "LOOP (%s): %s: it is not getting anywhere. Change the approach, or stop and say what blocks you." % (
        det["kind"], det["why"])


def loop_kinds(root, st, name, ti, text, failed, now):
    """P2.4b: the call fed to LG1's kinds (the session's last WINDOW calls kept in `st`); the notice of a loop newly
    found, else ''. The exact repeat is observe_call's own, so `same call` is left to it."""
    import loop_kinds as LK
    rec = LK.record(name, ti, text, failed, t=now)
    st["calls"] = ((st.get("calls") or []) + [rec])[-LK.WINDOW:]
    if any(rec["cls"].startswith(p) for p in ("git:", "kit:")):
        st["merges"] = LK.trunk_merges(root)
    if "edit:" in rec["cls"]:
        st["quiet"] = False                       # an edit is an attempt: a loop found after it is a new one
    det = LK.detect(st["calls"], st.get("merges") or [], now=now)
    if not det or det["kind"] == "same call" or det["sig"] in (st.get("seen") or []):
        return ""
    st["seen"] = ((st.get("seen") or []) + [det["sig"]])[-20:]
    if st.get("quiet"):
        return ""                                 # one loop, one notice: its other kinds are not said again
    st["quiet"] = True
    return kind_line(det)


def observe_call(root, data, ev, claude=True):
    """PostToolUse / PostToolUseFailure: the call's JSONL line; the loop line the first time a repeat reaches REPEAT,
    and a notice when one of LG1's other kinds closes (P2.4b)."""
    name, ti = _tool_of(data)
    if not name:
        return ""
    text, failed = _resp_text(data, ev), _resp_failed(data, ev)
    key = hashlib.sha256((name + ":" + json.dumps(ti, sort_keys=True, ensure_ascii=False, default=str)).encode("utf-8")).hexdigest()[:16]
    err = err_hash(text) if failed else ""
    now = time.time()
    line = {"t": round(now, 3), "event": ev, "tool": name, "key": key, "exit": 1 if failed else 0, "err": err}
    try:
        d = os.path.join(root, ".kit", "run", "observe")
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, obs_sid(data) + ".jsonl"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(line) + "\n")
    except OSError:
        pass
    path = os.path.join(root, ".kit", "run", "loop", obs_sid(data) + ".json")
    st = _jload(path)
    same = failed and st.get("key") == key and st.get("err") == err
    n = int(st.get("n") or 0) + 1 if same else (1 if failed else 0)
    st.update(key=key, err=err, n=n)
    if not same:
        st.pop("evidence", None)
        st["said"] = False
    if failed:
        first = next((x.strip() for x in str(text).splitlines() if x.strip()), "")[:110]
        st["evidence"] = ((st.get("evidence") or []) + ["%s %s -> %s" % (time.strftime("%H:%M:%S", time.gmtime(now)), name, first)])[-6:]
    msg = ""
    if n >= REPEAT and not st.get("said"):
        st["said"] = True
        post = post_of(root, data)
        det = {"kind": "repeat", "why": "the same %s call failed the same way %d times in a row" % (name, n),
               "evidence": st.get("evidence") or [], "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)),
               "post": post, "session": str(data.get("session_id") or data.get("conversationId") or "")}
        if post:
            _jsave(os.path.join(root, ".kit", "run", "loop", "post-%s.json" % re.sub(r"[^\w.-]", "_", post)), det)
            msg = stop_line(post, n, name)
        else:
            msg = say_line(n, name)
    try:
        kind = loop_kinds(root, st, name, ti, text, failed, now)
    except Exception as e:  # noqa: BLE001 - the notice is best effort; its failure is said once a session (R8)
        kind = "" if st.get("kinds_failed") else "observe.py: the loop kinds failed: %s: %s" % (type(e).__name__, str(e)[:120])
        st["kinds_failed"] = True
    msg = "\n".join(x for x in (msg, kind) if x)
    if msg and not claude:
        st["pending"] = msg                      # agy: injected at PostInvocation
    _jsave(path, st)
    return msg


def loop_main():
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0
    if not isinstance(data, dict) or os.environ.get("KIT_LOOP") == "0":
        return 0
    root, claude = project_dir(data), is_claude_payload(data)
    ev = str(data.get("hook_event_name") or data.get("hookEventName") or "")
    if ev == "PostInvocation":
        path = os.path.join(root, ".kit", "run", "loop", obs_sid(data) + ".json")
        st = _jload(path)
        msg = str(st.pop("pending", "") or "")
        if msg:
            _jsave(path, st)
            print(json.dumps({"injectSteps": [{"systemMessage": {"systemMessage": msg}}]}, ensure_ascii=False))
        return 0
    msg = observe_call(root, data, ev, claude)
    if msg and claude:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": ev, "additionalContext": msg}}))
    return 0


# ---------------------------------------------------------------- work in progress, mid-turn (P2.3b)
# P2.3 saved only at Stop, so a session cut mid-turn lost the whole turn ("impossible to do 25 minutes and not save
# anything"). This save is the snapshot in its own index (GIT_INDEX_FILE) onto refs/wip/<branch>: it never touches the
# working index or the branch, so it cannot meet the agent's own `git add`/`commit` (tests/test_k2_saves_loops_errors.py
# runs it 50 times while the agent commits). Stop still makes a part's checkpoint commit.

# measured: CL55's kit_wip saved every 5 minutes (wip_minutes, its config default) in git history from 2026-11-24 to
# P2.3; audit 2 round 2 (R4) names it as the bound to restore
WIP_MINUTES = 5


def wip_due(root, now=None):
    """True once every `kit.wip_minutes` (5) per clone: the stamp .kit/run/wip-last is moved on. The first call only
    starts the clock."""
    now = time.time() if now is None else now
    try:
        with open(os.path.join(root, ".kit", "config.json"), encoding="utf-8") as fh:
            every = float(((json.load(fh) or {}).get("kit") or {}).get("wip_minutes") or WIP_MINUTES) * 60
    except (OSError, TypeError, ValueError, AttributeError):
        every = WIP_MINUTES * 60
    stamp = os.path.join(root, ".kit", "run", "wip-last")
    try:
        last = os.path.getmtime(stamp)
    except OSError:
        last = None
    if last is not None and now - last < every:
        return False
    try:
        os.makedirs(os.path.dirname(stamp), exist_ok=True)
        with open(stamp, "w", encoding="utf-8") as fh:
            fh.write(str(now))
        os.utime(stamp, (now, now))
    except OSError:
        return False
    return last is not None


def wip_main():
    """PostToolUse: the mid-turn save, detached (the hook never waits on a push). KIT_WIP=0 skips it (tests)."""
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0
    if not isinstance(data, dict) or os.environ.get("KIT_WIP") == "0":
        return 0
    root = project_dir(data)
    script = os.path.join(root, ".kit", "landing.py")
    if not os.path.isfile(script) or not wip_due(root):
        return 0
    env = dict(os.environ, GIT_OPTIONAL_LOCKS="0")
    log = os.path.join(root, ".kit", "run", "wip-mid-turn.log")
    with open(log, "a", encoding="utf-8") as fh:            # its words kept (O3): a failed save is also in wip-status.json
        subprocess.Popen([sys.executable, "-I", script, "save", "--quiet", "--mid-turn"], cwd=root, env=env,
                         stdin=subprocess.DEVNULL, stdout=fh, stderr=fh, start_new_session=True)
    return 0


# ---------------------------------------------------------------- the event: which parts run, their outputs merged

EDITS = "Bash|Edit|Write|MultiEdit"
AGY_EDITS = "run_command|edit_file|write_file"
ALL = {"web": None, "cli": None, "agy": None}
# event -> [(part, {runtime: the tools it runs on, None = every call})]: the rows of the hooks it replaces, as they were
def timer_note(root, data, write=None, read=None):
    """N3 (R1j): a timer this session sets (ScheduleWakeup, CronCreate, a remote trigger) is one Default post under its
    step or `_orchestrator`, with its due time and owning session; a cancel closes it. A crash, a compaction or a
    hand-over no longer loses it. Returns the post id written ('' : none)."""
    rp = kitcore(root, "runtime_posts")
    if rp is None:
        return ""
    name, ti = _tool_of(data)
    hook_sid = str(data.get("session_id") or data.get("conversationId") or "")
    ks = kitcore(root, "sessions")
    try:
        sid = (ks.whoami() if ks else "") or hook_sid        # the id resume compares with (web: session_<id>)
    except Exception:  # noqa: BLE001
        sid = hook_sid
    if write is None:
        bs = kitcore(root, "board_store")
        write = (lambda cmd, i, d: bool(bs and bs.write(cmd, "posts", i, d, repo_root=root)))
    targets = rp.close_targets(read() if read else _timer_posts(root), name, ti, sid)
    if targets:
        at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        done = [i for i in targets if write("update", i, {"status": "closed", "closed_at": at})]
        return done[0] if done else ""
    got = rp.timer_post(name, ti, sid, owner_post=post_of(root, data) or "_orchestrator",
                        tool_response=data.get("tool_response"), hook_session=hook_sid)
    if not got or got[1] is None:
        return ""
    pid, doc, _ = got
    return pid if write("set", pid, doc) else ""


def _timer_posts(root):
    """The board's open timer posts ({} when the board cannot be read): a cancel finds its post by job."""
    cli = os.path.join(root, ".kit", "board_cli.py")
    if not os.path.isfile(cli):
        return {}
    try:
        # measured (IG1, 2026-12-05): a board read takes 0.07 to 0.09 s; 10 s keeps the hook inside its 90 s row
        # signal: the call's own exit decides; the timeout only stops a call that hangs
        r = subprocess.run([sys.executable, "-I", cli, "list", "posts"], capture_output=True, text=True, timeout=10, cwd=root)
        docs = json.loads(r.stdout).get("docs") or [] if r.returncode == 0 and r.stdout.strip() else []
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}
    return {d["id"]: d.get("data") or {} for d in docs if isinstance(d, dict) and (d.get("data") or {}).get("kind") == "timer"}


def timers_end(root, data, write=None, read=None):
    """N3, SessionEnd: a session that ends cleanly closes its own wakeups (they die with it); a crash leaves them open
    for the next session to re-arm. The ids closed."""
    rp = kitcore(root, "runtime_posts")
    if rp is None:
        return []
    hook_sid = str(data.get("session_id") or data.get("conversationId") or "")
    ks = kitcore(root, "sessions")
    try:
        sid = ks.whoami() if ks else ""
    except Exception:  # noqa: BLE001
        sid = ""
    if write is None:
        bs = kitcore(root, "board_store")
        write = (lambda cmd, i, d: bool(bs and bs.write(cmd, "posts", i, d, repo_root=root)))
    at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    return [i for i in rp.session_end_targets(read() if read else _timer_posts(root), (sid, hook_sid))
            if write("update", i, {"status": "closed", "closed_at": at, "closed_by": "session end"})]


def timers_main():
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0
    if isinstance(data, dict):
        timer_note(project_dir(data), data)
    return 0


TIMERS = "ScheduleWakeup|CronCreate|CronDelete|mcp__claude-code-remote__(?:create|update)_trigger"   # platform.TOOLS "scheduled" + the cancel

ROUTES = {
    "PreToolUse": [(activity_main, {"web": EDITS, "cli": EDITS, "agy": AGY_EDITS})],
    "PostToolUse": [
        (records_main, {"web": "Bash|ArtifactData|" + SESSION, "cli": "Bash|ArtifactData"}),
        (sessions_main, {"web": LISTED, "cli": LISTED}),
        (notify_main, {"web": "ArtifactData"}),
        (cards_main, {"web": "ArtifactData|" + SESSION}),
        (activity_main, {"web": EDITS + "|mcp__claude-code-remote__send_message", "cli": EDITS + "|SendMessage",
                         "agy": AGY_EDITS + "|send_message"}),
        (signal_main, {"web": "ArtifactData|Bash|Read", "cli": "ArtifactData|Bash|Read"}),
        (wip_main, {"web": EDITS, "cli": EDITS, "agy": AGY_EDITS}),
        (timers_main, {"web": TIMERS, "cli": TIMERS}),          # N3: agy has no timer tool (runtime_posts.EQUIVALENTS)
        (loop_main, ALL)],
    "PostToolUseFailure": [(records_main, {"web": "ArtifactData", "cli": "ArtifactData"}), (loop_main, {"web": None, "cli": None})],
    "UserPromptSubmit": [(signal_main, {"web": None, "cli": None}), (typing_main, {"web": None, "cli": None}),
                         (up_main, {"web": None, "cli": None}), (cards_main, {"web": None})],
    "PreInvocation": [(typing_main, {"agy": None})],
    "PostInvocation": [(loop_main, {"agy": None})],
    "Stop": [(activity_main, ALL)],
}


def runtime_of(data):
    """The runtime .kit/hook.py was called for (KIT_HOOK_RUNTIME), else read from the payload and the environment."""
    rt = os.environ.get("KIT_HOOK_RUNTIME")
    if rt in ("web", "cli", "agy"):
        return rt
    if not is_claude_payload(data):
        return "agy"
    return "web" if artifact_steps_here() else "cli"


def run_part(fn, raw):
    """(what the part printed, why it failed or '')."""
    old_in, old_out = sys.stdin, sys.stdout
    sys.stdin, sys.stdout = io.StringIO(raw), io.StringIO()
    why = ""
    try:
        fn()
    except SystemExit:
        pass
    except Exception as e:  # noqa: BLE001 - a part that fails never stops the others, and is said
        why = "%s: %s" % (type(e).__name__, str(e)[:200])
    finally:
        out = sys.stdout.getvalue()
        sys.stdin, sys.stdout = old_in, old_out
    return out, why


def merge(ev, outs, failed, claude):
    """One output for the event: the parts' context lines joined (Claude Code), or their injected steps (agy)."""
    ctx, steps = [], []
    for out in outs:
        for chunk in [out.strip()] if out.strip() else []:
            try:
                d = json.loads(chunk)
            except ValueError:
                ctx.append(chunk)                   # plain text: context where Claude Code reads it so
                continue
            if not isinstance(d, dict):
                continue
            t = (d.get("hookSpecificOutput") or {}).get("additionalContext")
            if t:
                ctx.append(str(t))
            steps += [s for s in d.get("injectSteps") or [] if isinstance(s, dict)]
    if claude:
        o = {}
        if ctx:
            o["hookSpecificOutput"] = {"hookEventName": ev, "additionalContext": "\n\n".join(ctx)}
        if failed:
            o["systemMessage"] = "observe.py: " + "; ".join(failed)
        return json.dumps(o, ensure_ascii=False) if o else ""
    steps += [{"systemMessage": {"systemMessage": t}} for t in ctx]
    if failed:
        print("observe.py: " + "; ".join(failed), file=sys.stderr)
    return json.dumps({"injectSteps": steps}, ensure_ascii=False) if steps else ""


def main():
    raw = sys.stdin.read()
    try:
        data = json.loads(raw or "{}")
    except ValueError:
        return 0
    if not isinstance(data, dict):
        return 0
    ev = str(data.get("hook_event_name") or data.get("hookEventName") or "")
    rt = runtime_of(data)
    name, _ = _tool_of(data)
    if name and name != "ArtifactData" and isinstance(data.get("tool_input"), dict):
        kc = board_store(project_dir(data))             # A1e: every form of the store's tools, as the call it is
        canon = kc.normalize(name, data["tool_input"]) if hasattr(kc, "normalize") else None
        if canon is not None:
            data = dict(data, tool_name="ArtifactData", tool_input=canon, kit_store_tool=name)
            raw, name = json.dumps(data, ensure_ascii=False), "ArtifactData"
    outs, failed = [], []
    for fn, on in ROUTES.get(ev, []):
        if rt not in on:
            continue
        if on[rt] is not None and name and not re.fullmatch(on[rt], name):
            continue
        out, why = run_part(fn, raw)
        outs.append(out)
        if why:
            failed.append("%s failed: %s" % (fn.__name__.replace("_main", ""), why))
    text = merge(ev, outs, failed, is_claude_payload(data))
    if text:
        print(text)
    return 0
