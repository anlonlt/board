#!/usr/bin/env python3
"""Say it once (agy): a session's result lives in its board post, not in three copies.

One script, five agy events (dispatched by `hookEventName`):
  PreToolUse (matcher: send_message; Claude Code: SendMessage and mcp__claude-code-remote__send_message): a message
      over `kit.limits.message_chars` (a "Done." pointer: over `done_message_chars`), never more than 200 (CL38), or
      one holding a table, a quote or a code block, is denied: the detail goes in the post. The clerk's verbatim forward of the
      owner's words ("Board comment from the owner ...") is never cut.
  PreInvocation: when the owner typed a new prompt, injects a systemMessage reminder (once per prompt)
      to answer in at most `chat_answer_chars`, in `language.talk`.
  PostToolUse (matcher: send_message|run_command; Claude Code: SendMessage|Bash|ArtifactData): records a marker when `send_message` or a `board_cli.py`
      write (set/update/str-replace/batch) runs; outputs `{}` per agy's PostToolUse contract.
  PostInvocation: if PostToolUse recorded a board write or send_message, injects the reminder to end
      the turn with a single "·" (only on a turn the owner did not type: his own chat always gets words).
  Stop: parses agy's transcript.jsonl (`USER_INPUT` / `PLANNER_RESPONSE`) to enforce `chat_answer_chars`
      only on a non-human turn (a single "·" alone; text then "·" fails), blocking ONCE per turn via
      `{"decision": "continue"}`. Every turn of a background session (KIT_ROLE other than orchestrator: the clerk, a
      part, a consultant, the cards agent, a review) is non-human, and its "·" rule holds even while kit.setup is true. An answer to
      the owner is never retried: it is already on his screen; the limit is said before his turn starts.
"""
import hashlib
import json
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kit_config import config, in_setup, is_claude_payload, limit  # noqa: E402

FORWARD = "Board comment from the owner"
# measured: 2026-12-04, the owner's own board comments run p50 104, p90 263 characters (87 comments); sessions' chat
# messages p50 130 (usage ledger, 140 sessions; measure_limits.py messages): 200 holds a message as long as the ones he writes
MESSAGE_CEILING = 200
TABLE_RE = re.compile(r"^\s*\|.*\|\s*$", re.M)
QUOTE_RE = re.compile(r"^\s*>", re.M)


def message_shape(msg):
    """What a message between sessions must not carry (CL38): a table, a quoted block or a code block."""
    if TABLE_RE.search(msg):
        return "a table"
    if QUOTE_RE.search(msg):
        return "a quote"
    if "```" in msg:
        return "a code block"
    return ""
# Sessions the kit launches in the background (the clerk, parts, consultants, the cards agent, reviews): the owner never
# types in their chat, even though Claude Code marks their launch prompt with origin "human". Only the orchestrator
# (and a session started by hand, no KIT_ROLE) has the owner typing.
FOREGROUND_ROLES = ("", "orchestrator")
BOARD_WRITE_RE = re.compile(r"board_cli\.py\b.*\b(set|update|str-replace|batch)\b")
# CL60: a part's or a review's last steps. A Stop hook runs after the closing message is on screen (M12 wrote 2,696
# characters, then "·" on the retry), so the rule must reach the session right after these, before it writes.
# Only a command that runs one (at the start of the command or after ; & | && ( ), never a text that names one.
LAST_STEP_RE = re.compile(r"(?:^|[;&|(]\s*)(?:\w+=\S*\s+)*python3?(?:\s+-\w+)*\s+\"?\S*(?:kit\.py\"?\s+(?:done|unreached|"
                          r"artifact\s+sent)\b|end_session\.py\b|board_cli\.py\"?\s+set\s+comments\b)", re.M)
SEND_TOOLS = ("SendMessage", "mcp__claude-code-remote__send_message", "send_message")
LAST_LINE = "Your next and last message is a single \"\u00b7\": nothing before it, no summary (the post holds it)."


def talk(data):
    return config(data).get("language", {}).get("talk") or "the owner's language"


def closing_text(path):
    """The assistant's last message in agy or Claude Code transcript.jsonl: text after the last user entry and last tool call."""
    out = []
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                kind = e.get("type")
                if kind == "USER_INPUT":
                    out = []
                elif kind == "PLANNER_RESPONSE":
                    if e.get("tool_calls"):
                        out = []
                    txt = e.get("content") or ""
                    if txt:
                        out.append(txt)
                elif kind == "user":
                    content = (e.get("message") or {}).get("content")
                    if isinstance(content, str) or any(isinstance(c, dict) and c.get("type") == "text" for c in content or []):
                        out = []
                elif kind == "assistant":
                    content = (e.get("message") or {}).get("content")
                    if isinstance(content, list):
                        for c in content:
                            if isinstance(c, dict) and c.get("type") == "text":
                                out.append(c.get("text") or "")
                            elif isinstance(c, dict) and c.get("type") == "tool_use":
                                out = []
    except OSError:
        return ""
    return "\n".join(out)


def turn_opener(path):
    """(id, typed by the owner) of the last user entry in agy or Claude Code transcript.jsonl."""
    opener, human = "", True
    try:
        with open(path, encoding="utf-8") as f:
            for n, line in enumerate(f):
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                kind = e.get("type")
                if kind == "USER_INPUT":
                    c = str(e.get("content") or "")
                    src = str(e.get("source") or "")
                    opener = str(e.get("step_index", n))
                    if src and src != "USER_EXPLICIT":
                        human = False
                    else:
                        human = not (
                            c.lstrip().startswith("<task-notification>")
                            or "SYSTEM NOTIFICATION" in c[:300]
                            or "<cross-session" in c[:300]
                            or c.startswith(FORWARD)
                        )
                elif kind == "user" and not e.get("isMeta"):
                    c = (e.get("message") or {}).get("content")
                    if isinstance(c, list):
                        texts = [x.get("text") or "" for x in c if isinstance(x, dict) and x.get("type") == "text"]
                        if not texts:
                            continue
                        c = "\n".join(texts)
                    c = str(c or "")
                    okind = (e.get("origin") or {}).get("kind")
                    opener = str(e.get("uuid") or n)
                    human = (okind == "human" and not LAUNCH_RE.match(c)) if okind else not (
                        bool(LAUNCH_RE.match(c)) or c.lstrip().startswith("<task-notification>")
                        or "SYSTEM NOTIFICATION" in c[:300]
                        or "<cross-session" in c[:300]
                        or c.startswith(FORWARD)
                    )
    except OSError:
        pass
    return opener, human


def background():
    """True in a session the kit launched in the background (KIT_ROLE clerk, part, consultant, cards, review...)."""
    return os.environ.get("KIT_ROLE", "").strip().lower() not in FOREGROUND_ROLES


# The kit's launch line: "Your prompt is <file>: read it and do it." or (CL60) "Your prompt is <file>: run `python3 -I
# .kit/kit.py resume --role part ...`, which prints it, and do it. ..." (a web part's create_session prompt).
LAUNCH_RE = re.compile(r"^\s*Your prompt is (\S+: (read it and (do|follow) it\.?\s*$|run `[^`]*kit\.py\"? resume --role "
                       r"(part|review)\b)|printed by `[^`]*kit\.py\"? resume --role (part|review)\b)")  # CL77: the file-less form


def not_typed(prompt):
    """CL26: a turn the owner did not type, judged from its opening prompt alone (before the turn): a background
    session's, the clerk's forward, another session's message, a timer or task notice, or the kit's launch line (a web
    part, started by create_session, has no KIT_ROLE to tell it is in the background)."""
    head = prompt.lstrip()[:400]
    # CL60: a notice can open with reminder blocks (<system-reminder>, <tools-used-before-summary>) before its own
    # marker, so the harness's own markers count anywhere in the prompt
    return (background() or prompt.startswith(FORWARD) or "<cross-session" in head or "SYSTEM NOTIFICATION" in head
            or head.startswith("<task-notification>") or bool(LAUNCH_RE.match(prompt))
            or "[SYSTEM NOTIFICATION - NOT USER INPUT]" in prompt or "\n<task-notification>" in prompt)


def owner_typed(path):
    """True only when the transcript shows the owner typed this turn (no transcript: unknown, so False)."""
    if background():
        return False
    return bool(path) and os.path.isfile(path) and turn_opener(path)[1]


def chat_verbose(data):
    if os.environ.get("KIT_CHAT_VERBOSE", "").strip().lower() in ("1", "true", "yes"):
        return True
    return bool(config(data).get("kit", {}).get("limits", {}).get("chat_verbose"))


# CL89 (the owner, 2026-11-30: "everything should always be pushed"): no session asks him whether to push, merge or
# commit; the stop hook pushes by itself. A question of that shape is refused, in his chat too.
_VERB = r"(?:push|merge|commit|land)\b(?!\s+(?:message|strategy|page|request))"
_VERB_FR = r"(?:pousse|push|merge|fusionne|commit)\w*"
# CR-train-green-main-4: the push verb must be the thing asked for, right after the asking frame (not "explain how land
# works", not "the commit message"), in English and in French; a question that only starts with the verb counts too.
ASK_PUSH_RE = re.compile(
    r"(?:\b(?:should|shall|can|may|do)\s+(?:i|we)|\bwant\s+me\s+to|\bfor\s+me\s+to|\bok(?:ay)?\s+(?:if\s+i|to)|\bready\s+to)"
    r"\s+(?:go\s+ahead\s+and\s+)?" + _VERB + r"[^?]{0,80}\?"
    r"|^\s*" + _VERB + r"[^?]{0,40}\?"
    r"|\b(?:je|on)\s+(?:peux\s+|peut\s+|vais\s+|dois\s+)?(?:l[ea]\s+|les\s+|l')?" + _VERB_FR + r"[^?]{0,80}\?"
    r"|\b(?:puis-je|peut-on|est-ce\s+que\s+(?:je|j'|on))\s*(?:peux\s+|peut\s+|dois\s+)?(?:l[ea]\s+|les\s+|l')?" + _VERB_FR + r"[^?]{0,80}\?"
    r"|\b(?:dois-je|veux-tu\s+que\s+je|voulez-vous\s+que\s+je|tu\s+veux\s+que\s+je)\s+(?:\S+\s+){0,3}?" + _VERB_FR + r"[^?]{0,80}\?",
    re.I)


def asks_push(text):
    """True when a message asks the owner whether to push (merge, commit, land): a question the kit answers itself.
    Read sentence by sentence, so a statement before a question ("I pushed it. Next: should we add a test?") is not read
    as one."""
    for sent in re.split(r"(?<=[.!?])\s+|\n", str(text or "")):
        if sent.strip().endswith("?") and ASK_PUSH_RE.search(sent):
            return True
    return False


ASK_PUSH_REASON = ("REFUSED (CL89): your message asks the owner whether to push. Never ask: everything is always pushed "
                   "(the stop hook pushes your commits itself, or names why it cannot). Push now (`python3 -I "
                   ".kit/end_session.py`), and say that it is pushed, or why it could not be.")


# R17 (the owner, 2026-12-04: "Why the fuck are you asking be the question??? Are you not on fucking auto mode ????"):
# under full_auto no session asks him to choose what it can decide; it acts and reports. A choice only he can give
# (his ears, his taste, money, a licence, a change of direction, deleting his things, his access) is ONE question post
# (`kit.py ask --needs ...`), never a question in his chat. A question that asks nothing of him ("Why did it loop?
# Because ...") passes, and so does every question under balanced or gated.
ASK_CHOICE_RE = re.compile(
    r"(?<!why )(?<!how )\b(?:should|shall)\s+(?:i|we)\b"
    r"|\b(?:can|may)\s+i\s+(?:go\s+ahead|proceed|start|launch|relaunch|continue|do|fix|narrow|drop|skip)\b"
    r"|\b(?:do|would)\s+you\s+(?:want|prefer|like)\b|\bwant\s+me\s+to\b|\bor\s+(?:would\s+you|do\s+you)\b"
    r"|\bwhich\s+(?:one|option|way|path|of\s+(?:these|the|them)|do\s+you|would\s+you|should\s+(?:i|we))\b"
    r"|\b(?:your\s+call|up\s+to\s+you|let\s+me\s+know\s+(?:which|if|whether))\b"
    r"|\b(?:dois-je|veux-tu|voulez-vous|pr[eé]f[eéè]res?-tu|pr[eé]f[eéè]rez-vous|tu\s+pr[eé]f[eéè]res|lequel|laquelle)\b"
    r"|\b(?:je|on)\s+(?:fais|fait|lance|relance)\b[^?]{0,60}\bou\b",
    re.I)


def asks_choice(text):
    """True when a message asks the owner to choose or to allow what a full_auto session decides itself (R17). Read
    sentence by sentence: only a sentence that ends with "?" counts."""
    for sent in re.split(r"(?<=[.!?])\s+|\n", str(text or "")):
        if sent.strip().endswith("?") and ASK_CHOICE_RE.search(sent):
            return True
    return False


def full_auto(data):
    a = (config(data).get("kit") or {}).get("autonomy") or {}
    return bool(a.get("auto_defaults") or a.get("carry_on")) or str(a.get("level") or "") == "full_auto"


ASK_CHOICE_REASON = ("REFUSED (R17): you are on full_auto and your message asks the owner to choose what you decide "
                     "yourself. Never ask: pick the default or the best option, do it, and report what you did. A choice "
                     "only he can give (his ears or eyes, taste, money, a licence, a change of direction, deleting his "
                     "things, his access) is ONE question post: `python3 -I .kit/kit.py ask --needs ...`.")


def stop_verdict(text, human, data):
    t = text.strip()
    if t in ("", "\u00b7"):
        return None                              # nothing, or the single "·" alone: the only closing that passes
    if asks_push(t):
        return ASK_PUSH_REASON                   # CL89: refused on every turn, his own chat too
    if full_auto(data) and asks_choice(t):
        return ASK_CHOICE_REASON                 # R17: under full_auto, never ask him what you decide
    if human:
        # The owner has already read it: a Stop hook runs after the answer is on his screen, so a retry only sends
        # it a second time (his 2026-11-23 report). The limit is said BEFORE the turn (UserPromptSubmit) instead.
        return None
    return ("SAY IT ONCE: the owner did not write this turn (a session's message, a timer, a hook), and your closing "
            "message is %d characters. The result is in your board post: end the turn with a single \"·\"." % len(t))


def _kit_script(data):
    """The kit's command line script for this project: its installed .kit/kit.py, else the kit repo's scripts/kit.py."""
    try:
        from kit_config import project_dir
        root = project_dir(data)
    except Exception:  # noqa: BLE001
        root = os.getcwd()
    for rel in ((".kit", "kit.py"), ("scripts", "kit.py")):
        p = os.path.join(root, *rel)
        if os.path.isfile(p):
            return root, p
    return root, ""


def _who(data):
    """(role, post) of this session, read the way the other hooks read them (M19's role_of, the part's own step)."""
    post = role = ""
    try:
        import kit_task_train
        post = kit_task_train.part_post(data, {}) or ""
    except Exception:  # noqa: BLE001
        post = os.environ.get("KIT_POST") or ""
    try:
        import kit_owner_signal
        role = kit_owner_signal.role_of(data)
    except Exception:  # noqa: BLE001
        role = os.environ.get("KIT_ROLE") or ""
    if post and role in ("", "session"):
        role = "part"
    return role or "session", post


# measured: 2026-12-05, `kit.py redo show` runs in 0.35 s here; the row's write plus a board read for the hand-over stays
# well under this, and a hook that waits longer is a turn the session cannot end
LOG_TIMEOUT_S = 20


def log_block(data, cid, opener, chars):
    """M17: the block just said is one redo row (`kit.py redo say-once`), written here, never by hand. Never fails the
    hook: no kit script, a timeout or a refusal leaves the block as it was. -> the command's JSON, or {"skipped": why}."""
    root, script = _kit_script(data)
    if not script:
        return {"skipped": "no kit script in %s" % root}
    role, post = _who(data)
    cmd = [sys.executable, "-I", script, "redo", "say-once", "--session", str(cid), "--role", role, "--post", post,
           "--chars", str(int(chars)), "--limit", "1", "--turn", str(opener)]
    try:
        import subprocess
        p = subprocess.run(cmd, capture_output=True, text=True, cwd=root, timeout=LOG_TIMEOUT_S)
        try:
            return json.loads((p.stdout or "").strip().splitlines()[-1])
        except (ValueError, IndexError):
            return {"skipped": "no answer from the kit (%s)" % (p.stderr or "").strip()[-200:]}
    except Exception as e:  # noqa: BLE001
        return {"skipped": str(e)}


def inject(text):
    print(json.dumps({"injectSteps": [{"systemMessage": {"systemMessage": text}}]}, ensure_ascii=False))


def claude_context(event, text):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}, ensure_ascii=False))


def main():
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        print("{}")
        return 0
    claude = is_claude_payload(data)
    ev = data.get("hookEventName") or data.get("hook_event_name") or ""
    cid = str(data.get("conversationId") or data.get("session_id") or "x")

    # Setup turns the checks off, except the "·" rule where the owner is not the one talking: a background session's
    # Stop (the clerk talked unchecked in setup), and (CL60: Harmonize is in setup, and its parts never got the line)
    # the line after a last step and the rule on a turn the owner did not type.
    ti = data.get("tool_input") or {}
    tc0 = data.get("toolCall") or {}
    last_step = ev == "PostToolUse" and (
        str(data.get("tool_name") or tc0.get("name") or "") in SEND_TOOLS
        or bool(LAST_STEP_RE.search(str(ti.get("command") or (tc0.get("args") or {}).get("CommandLine") or ""))))
    if ev == "PostInvocation":
        try:
            last_step = open(os.path.join(tempfile.gettempdir(), "kit-post-%s" % cid), encoding="utf-8").read() == "last"
        except OSError:
            pass
    untyped = ev in ("PreInvocation", "UserPromptSubmit") and not_typed(str(data.get("lastUserInput") or data.get("prompt") or ""))
    if in_setup(data) and not (background() and ev == "Stop") and not last_step and not untyped and ev in ("PreInvocation", "UserPromptSubmit", "PostToolUse", "PostInvocation", "Stop"):
        if claude:
            return 0
        if ev == "Stop":
            print(json.dumps({"decision": "allow"}))
        else:
            print("{}")
        return 0

    if ev == "PreToolUse":
        tc = data.get("toolCall") or {}
        args = tc.get("args") or {}
        ti = data.get("tool_input") or {}
        msg = args.get("Message") or args.get("message") or ti.get("message") or ""
        if not isinstance(msg, str) or msg.startswith(FORWARD):
            if not claude:
                print(json.dumps({"decision": "allow"}))
            return 0
        # CL38 (the owner, 02:14: messages between sessions wasted his usage): every message between sessions is a
        # pointer, at most MESSAGE_CEILING characters whatever the config says, and never a table or a quote: the
        # detail is said once, in a post or a comment, and the message names where.
        cap = min(limit("done_message_chars", 240, data) if msg.lstrip().startswith("Done.") else limit("message_chars", 600, data),
                  MESSAGE_CEILING)
        if asks_push(msg):
            if claude:
                print(ASK_PUSH_REASON, file=sys.stderr)
                return 2
            print(json.dumps({"decision": "deny", "reason": ASK_PUSH_REASON}, ensure_ascii=False))
            return 0
        shape = message_shape(msg)
        if len(msg) > cap or shape:
            reason = ("REFUSED: this message %s. Say it once: put the detail in a board post or comment and send a "
                      "pointer (\"Done. Check post <id>.\", \"Gaps under your post.\")." % (
                          ("holds %s" % shape) if shape else "is %d characters (limit %d)" % (len(msg), cap)))
            if claude:
                print(reason, file=sys.stderr)
                return 2
            print(json.dumps({"decision": "deny", "reason": reason}, ensure_ascii=False))
            return 0
        if not claude:
            print(json.dumps({"decision": "allow"}))
        return 0

    if ev in ("PreInvocation", "UserPromptSubmit"):
        p = str(data.get("lastUserInput") or data.get("prompt") or "")
        cap = limit("chat_answer_chars", 600, data)
        if p and not_typed(p):
            # CL26: neither platform has a hook between the model's text and the screen (Claude Code: Stop and
            # SubagentStop run after the closing text is shown; agy: PostInvocation and Stop likewise), so a Stop
            # block always comes after a long relay was read. The earliest the rule can act is here, before the turn.
            rule = ("SAY IT ONCE: the owner did not type this turn (a session's message, a timer, a launch): end it "
                    "with a single \"\u00b7\" and nothing else; the result goes in your board post.")
            if claude and ev == "UserPromptSubmit":
                claude_context(ev, rule)
            else:
                inject(rule)
            return 0
        if not p or chat_verbose(data) or cap <= 0:
            if not claude:
                print("{}")
            return 0
        reminder = ("SAY IT ONCE: the owner typed this in your chat: answer what was asked in at most %d characters, "
                    "in %s; the detail goes in your board post." % (cap, talk(data)))
        if claude and ev == "UserPromptSubmit":
            claude_context(ev, reminder)
            return 0
        h = hashlib.sha256(p.encode("utf-8")).hexdigest()[:16]
        mark = os.path.join(tempfile.gettempdir(), "kit-prompt-%s" % cid)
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
        inject(reminder)
        return 0

    if ev == "PostToolUse":
        if claude and "toolCall" not in data:
            tool = str(data.get("tool_name") or "")
            cmd = str((data.get("tool_input") or {}).get("command") or "")
            last = tool in SEND_TOOLS or (tool == "Bash" and bool(LAST_STEP_RE.search(cmd)))
            # Claude Code: Bash fires on every command; only a board_cli.py write or a last step counts.
            if tool == "Bash" and not last and not BOARD_WRITE_RE.search(cmd):
                return 0
            if owner_typed(str(data.get("transcript_path") or "")):
                return 0                         # the owner typed this turn: he gets a short answer, not "·"
            if last:
                claude_context(ev, LAST_LINE)    # CL60: said before the closing message, not refused after it
                return 0
            claude_context(ev, "SAY IT ONCE: it is on the board or sent: if you end your turn now, end it with a single \"·\" "
                               "and nothing else.")
            return 0
        tc = data.get("toolCall") or {}
        name = tc.get("name") or ""
        args = tc.get("args") or {}
        cmd = str(args.get("CommandLine") or "")
        if name == "send_message" or (name == "run_command" and (BOARD_WRITE_RE.search(cmd) or LAST_STEP_RE.search(cmd))):
            mark = os.path.join(tempfile.gettempdir(), "kit-post-%s" % cid)
            try:
                last = name == "send_message" or bool(LAST_STEP_RE.search(cmd))
                open(mark, "w", encoding="utf-8").write("last" if last else str(data.get("stepIdx", "1")))
            except OSError:
                pass
        print("{}")
        return 0

    if ev == "PostInvocation":
        mark = os.path.join(tempfile.gettempdir(), "kit-post-%s" % cid)
        if os.path.exists(mark):
            try:
                last = open(mark, encoding="utf-8").read() == "last"
            except OSError:
                last = False
            try:
                os.remove(mark)
            except OSError:
                pass
            if owner_typed(str(data.get("transcriptPath") or data.get("transcript_path") or "")):
                print("{}")                      # the owner typed this turn: he gets a short answer, not "·"
                return 0
            inject(LAST_LINE if last else "SAY IT ONCE: it is on the board or sent: if you end your turn now, end it "
                   "with a single \"·\" and nothing else.")
            return 0
        print("{}")
        return 0

    if ev == "Stop":
        term = str(data.get("terminationReason") or "NO_TOOL_CALL")
        if term not in ("", "NO_TOOL_CALL"):
            if not claude:
                print(json.dumps({"decision": "allow"}))
            return 0
        tp = str(data.get("transcriptPath") or data.get("transcript_path") or "")
        opener, human = turn_opener(tp)
        human = human and not background()
        reason = stop_verdict(closing_text(tp), human, data)
        if reason is None:
            if not claude:
                print(json.dumps({"decision": "allow"}))
            return 0
        mark = os.path.join(tempfile.gettempdir(), "kit-say-%s" % cid)
        try:
            seen = open(mark, encoding="utf-8").read()
        except OSError:
            seen = ""
        if seen == opener:
            if not claude:
                print(json.dumps({"decision": "allow"}))
            return 0
        try:
            open(mark, "w", encoding="utf-8").write(opener)
        except OSError:
            pass
        if not human and reason not in (ASK_PUSH_REASON, ASK_CHOICE_REASON):
            log_block(data, cid, opener, len(closing_text(tp).strip()))     # M17: once a turn, by the hook itself
        if reason == ASK_PUSH_REASON:
            full = reason + ("\nYOUR RETRY: push, then tell the owner in words that it is pushed (or why not), no question."
                             if human else "\nYOUR RETRY: push, then a single \"\u00b7\".")
        elif reason == ASK_CHOICE_REASON:
            full = reason + ("\nYOUR RETRY: do it, then tell the owner in words what you did, no question." if human
                             else "\nYOUR RETRY: do it, then a single \"\u00b7\".")
        elif human:
            full = reason + ("\nYOUR RETRY: the same answer to the owner, shorter (at most %d characters), in words; never "
                             "a lone \"·\" to him." % limit("chat_answer_chars", 600, data))
        else:
            full = reason + "\nYOUR RETRY: a single \"·\" (the detail is already read; put anything missing in the post)."
        if claude:
            print(full, file=sys.stderr)
            return 2
        print(json.dumps({"decision": "continue", "reason": full}, ensure_ascii=False))
        return 0

    if not claude:
        print("{}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
