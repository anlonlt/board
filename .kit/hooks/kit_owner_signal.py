#!/usr/bin/env python3
"""M16: what the owner should never have to point out, said by the kit (Claude Code, web and computer).

UserPromptSubmit, on every session (M19: a part, a review, the clerk too, not only the orchestrator; the role from
    kit_orchestrator_guard.is_orchestrator, then kit_pre_compact.session_role, then KIT_ROLE): an owner message that
    corrects the session (a "why did / didn't you", an order it should already have followed, an insult) is written to
    the ledger as a `<role>-error` observation (`orchestrator-error`, `part-error`...), the role in its summary and
    source, his words as the quote, with no model call (the owner, 2026-11-30: "Why did I have to fucking tell you ? Isn't everything suppose
    to be marked automatically????"). A turn he did not type (a notice, a session's message, the clerk's forward) is
    never his correction. Every prompt starts a new turn for the count below.
PostToolUse (ArtifactData, Bash, Read): counts, per session and turn, the board calls, the runs of one test suite and
    the reads of one document; past WASTE_LIMITS the session is told ONCE per kind and turn, in one line, to say the
    cost to the owner and propose the cheaper rule, and the line goes to the ledger (theme `token-waste`) (the owner,
    2026-11-30: "Shouldn't you be aware of when your wasting away tokens and surface it ???????").
"""
import hashlib
import json
import os
import re
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kit_config import memory_dir, project_dir  # noqa: E402

WASTE_LIMITS = {"board": 6, "suite": 3, "reread": 3}     # more than 6 board calls; a suite or a document the 3rd time
# a correction of the orchestrator, in English (his chat language on this board); matched on his words alone
CORRECTION = re.compile("|".join((
    r"\bwhy (?:the \w+ )?(?:did|didn't|did not|do|don't|are|aren't|were|weren't|was|wasn't|have|haven't|has|hasn't|is|isn't|would|wouldn't)"
    r" (?:you|i|we|it|there|this|that|nobody|no one)\b",
    r"\bwhy (?:not|no|on earth|the hell|the fuck)\b",
    r"\b(?:isn't|aren't|wasn't|shouldn't|weren't|didn't|doesn't|don't|won't|can't)\s+(?:you|it|that|this|everything|anything|the \w+)\s+"
    r"(?:be |have |already |just |even |literally )?(?:suppose|supposed|meant|aware|marked|done|doing|know|knew|see|saw|check|a fucking|a failure)",
    r"\b(?:where|what) (?:the (?:hell|fuck) )?(?:is|was|are) (?:the |my |your )?[\w -]{0,40}?(?:part|step|check|rule|test)\b[^?]{0,40}\?",
    r"\b(?:i|we) (?:already |just )?(?:told|said|asked|showed) (?:you|this|that|it)\b|\bhow many times\b",
    r"\bshould (?:never|always|already)\b|\bnever (?:again|do that)\b|\bstop (?:doing|asking|making)\b",
    r"\b(?:fuck\w*|wtf|dumb|stupid|idiot\w*|moron\w*|useless|bullshit|shit\w*|lazy|incompetent)\b",
    # BL1 (the owner, 2026-12-05, none of them logged: "And so was all that logged ?", "I did specifically ask for
    # punishment", "No loops allowed", "did you launch the part o8 talked about ?"): blame with no "why did you"
    r"\b(?:i|we) (?:did |had )?(?:specifically|explicitly|clearly|already) (?:ask|asked|said|told|wanted|requested)\b",
    r"\b(?:was|were|is|are|has|have) (?:all |any of )?(?:that|this|it|everything|they|those|these) (?:\w+ )?(?:logged|recorded|"
    r"done|pushed|tested|fixed|launched|landed|merged)\s*\?",
    r"\bdid you (?:not |even |ever )?(?:launch|read|see|run|push|log|check|test|look|follow|listen)\b",
    r"\bno \w+ (?:are |is )?allowed\b|\bnot allowed\b|\b(?:it'?s|that'?s) (?:\w+ )?illegal\b|\bthat'?s (?:a |an )?(?:\w+ )?loop\b",
)), re.I)
THANKS = re.compile(r"^\s*(?:thanks?|thank you|ok(?:ay)?|great|perfect|nice|good|go|yes|no|launch\b|do it)\b[\s.!]*$", re.I)
NOT_HIS = ("Board comment from the owner", "[SYSTEM NOTIFICATION", "<task-notification>", "<cross-session", "<webhook-payload",
           "<child-session-event", "Your prompt is ", "Your prompt follows")   # IA1: a web launch's inline prompt (O89)
# a test run: a segment of the command that starts a runner (python, pytest, node, after env and timeout) on tests;
# a file that only names a test (sed, git add, cat) is no run
RUNNER = re.compile(r"^\s*(?:\w+=\S*\s+)*(?:timeout\s+\S+\s+)?((?:python3?|pytest|node)\b.*test.*)$", re.I)
REDIRECT = re.compile(r"\s+\d?>.*$")


def correction_of(prompt):
    """The owner's correction in this prompt (its first matching words), or "": a plain order, a thanks, a question
    that blames nobody, a turn he did not type all give ""."""
    p = str(prompt or "")
    if not p.strip() or any(m in p[:400] for m in NOT_HIS) or THANKS.match(p):
        return ""
    body = re.sub(r"```.*?```|^\s*>.*$", " ", p, flags=re.S | re.M)
    m = CORRECTION.search(body)
    return m.group(0).strip() if m else ""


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
    r"you (?:(?:fucking|fuckin|dumb|stupid|little|absolute|retarded|bloody|worthless|useless) )*(?:bitch|cunt|idiot|moron|retard|asshole|dumbass|pussy|whore)\w*|"
    r"(?:(?:you|a|an|the) )?(?:(?:fucking|useless|worthless|retarded|bloody|stupid|dumb|lazy) )*piece of (?:shit|crap|garbage|junk)|"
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


def _load(data):
    try:
        with open(_state_path(data), encoding="utf-8") as fh:
            s = json.load(fh)
            return s if isinstance(s, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(data, s):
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
        import kit_orchestrator_guard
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
        from kit_pre_compact import session_role
        role = session_role(data, project_dir(data))
    except Exception:  # noqa: BLE001 - without it, KIT_ROLE
        role = None
    role = role if role in ROLES else os.environ.get("KIT_ROLE")
    return role if role in ROLES else "session"


def _breach():
    """kit/breach.py (BL1), from the project's .kit or the kit repo's kit/, or None."""
    root_dirs = [os.path.dirname(os.path.dirname(os.path.abspath(__file__)))]
    for d in root_dirs + [os.path.join(os.path.dirname(d), "kit") for d in root_dirs]:
        if os.path.isfile(os.path.join(d, "breach.py")):
            if d not in sys.path:
                sys.path.insert(0, d)
            try:
                import breach  # noqa: E402
                return breach
            except Exception:  # noqa: BLE001 - a broken module never blocks a prompt
                return None
    return None


def _breach_prompt(data, prompt, hit):
    """BL1: a prompt the owner typed that corrects the session is one redo row (fault: its own), even when its ledger
    theme already names a check (EM2 kept those out of the ledger, so 2026-12-05 had no row at all); and a held part
    hears the orchestrator's `BREACH continue|relaunch` here. Never fails the prompt."""
    b = _breach()
    if b is None:
        return None
    root, sid = project_dir(data), str(data.get("session_id") or data.get("conversationId") or "")
    try:
        b.release_from_prompt(root, sid, prompt)
        row = b.owner_breach(prompt) if hit else None
        if not row:
            return None
        role, post = b.who(data)
        return b.write_rows(os.path.join(memory_dir(data), "redo"), [row], sid, role, post)
    except Exception:  # noqa: BLE001
        return None


def on_prompt(data):
    """A new turn; on every session (M19), his correction to the ledger with the role. Returns the entry written, or None."""
    p = str(data.get("prompt") or "")
    s = _load(data)
    s = {"turn": int(s.get("turn") or 0) + 1, "counts": {}, "told": [], "seen": s.get("seen", [])[-50:]}
    hit = correction_of(p)
    mistake = mistake_of(p) if hit else ""
    entry = None
    h = hashlib.sha256(p.encode("utf-8")).hexdigest()[:16]
    _breach_prompt(data, p, bool(hit))
    if hit and mistake and h not in s["seen"]:
        role = role_of(data)
        # EM2: a theme whose live entry already names a check (F27, orchestrator error) gets no second entry: the
        # 2026-12-03 corrections O83, O84, O85 each turned test_em2_ledger_checks red
        r = None if _theme_checked(data, "%s-error" % role) else _observe(
            data, "The owner corrected the %s: \"%s\"" % (role, mistake[:160]), re.sub(r"\s+", " ", p).strip()[:600],
            "%s-error" % role, role=role, refines=_live_on_theme(data, "%s-error" % role))
        s["seen"].append(h)
        entry = (r or {}).get("entry") if isinstance(r, dict) else None
    _save(data, s)
    return entry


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
            m = RUNNER.match(seg)
            if m:
                out.append(("suite", re.sub(r"\s+", " ", REDIRECT.sub("", m.group(1))).strip()))
    return out


def waste_line(kind, key, n):
    what = {"board": "%d board calls (ArtifactData) this turn" % n,
            "suite": "the same tests run %d times this turn (`%s`)" % (n, key[:60]),
            "reread": "the same document read %d times this turn (%s)" % (n, key[:60])}[kind]
    cheaper = {"board": "batch them: `kit.py resume` makes the one filtered read, `kit.py artifact post <id>` the one pinned write (CL91)",
               "suite": "run only the failing test until it passes, then the suite once (`run_all_tests.py` resumes at the first failure)",
               "reread": "read it once and keep what you need, or read only the part you need"}[kind]
    return ("WASTE: %s. Say the cost to the owner in one line and propose the cheaper rule (%s)." % (what, cheaper))


def on_tool(data):
    """The one-line waste notice to give the session now, or ""."""
    keys = _keys(data)
    if not keys:
        return ""
    s = _load(data)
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
            if not _theme_checked(data, "token-waste"):    # EM2: the hook saying it IS the check (ledger O18)
                _observe(data, line[:200], "", "token-waste")
    _save(data, s)
    return " ".join(said)


def main():
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0
    ev = data.get("hook_event_name") or data.get("hookEventName") or ""
    try:
        if ev == "UserPromptSubmit":
            on_prompt(data)
        elif ev == "PostToolUse":
            text = on_tool(data)
            if text:
                print(json.dumps({"hookSpecificOutput": {"hookEventName": ev, "additionalContext": text}}, ensure_ascii=False))
    except Exception:  # noqa: BLE001 - this hook only notes; it never stops a session
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
