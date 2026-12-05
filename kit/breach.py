#!/usr/bin/env python3
"""BL1: every breach a part or the orchestrator makes, read from its own transcript, with no model call.

The owner, 2026-12-05: "Are all part problems and ignorance of rules or outright disobeying being logged?" Until BL1 the
redo log (CL89, RF1) heard only what a kit command refused; a rule broken with no refusal, a false claim, a skipped stage
left no trace (CL89's own I6 said so: "not covered: the kit sees only its own commands' refusals"). This module reads the
transcript itself (a Claude Code .jsonl, or the pages `list_events` returns) and names each breach: its kind, the rule,
the transcript line and its words. `kit.py breach scan` writes each one as a redo row (fault: its own) and, for a part,
stops it (R19, the owner 2026-12-05: "an agent that breaches a rule is stopped at once"): `hold_refusal` refuses its
edits, commits, pushes and board writes until the orchestrator decides (`kit.py breach decide`), delivered as a message
the part cannot write itself (`release_from_prompt`); a second breach of a kind already forgiven stops it for good.

Pure functions over a list of events; facts (posts, comments) are passed in, so a test needs no board.
"""
import glob
import hashlib
import json
import os
import re
import sys
import time
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))

# measured: 2026-12-05, the owner named two intents as rushed: 3 min after the start (2026-12-04, "Why did you rush ?",
# ledger O86) and BT1's 3.6 min (03:08:45 -> 03:12:18); of the board's 75 intents, 68 came under 4 min after their first
# resume (kit.py posts, first_resume.at -> intent.at). Five minutes marks both of his and keeps a part that read first.
REFLECT_S = 300
# measured: 2026-12-05, BT1 ran tests/test_pl1_capabilities.py 8 times between 03:37 and 03:41 with nothing changed (the
# owner listed it: "the PL1 test run 7 times"); its third run with no change is where a flake is known and a loop starts
SAME_TEST_RUNS = 3
# measured: 2026-12-05, BT1 marked piece 6 done 42 s after done said it was open, with nothing between touching it; a piece
# whose work happens leaves a call that names it: the window is how long after done's refusal a bare mark counts
PIECE_WINDOW_S = 600

# a breach kind -> (the rule it breaks, whether it stops the part that made it)
KINDS = {
    "intent rushed": ("2a: reflect before the intent (read the sources, measure, write found: lines)", True),
    "code before the intent": ("2a: intent first, before any code", True),
    "suite rerun with nothing changed": ("AGENTS.md 1 / LG1: never a third time for one cause; a failing suite is rerun "
                                         "only after a change", True),
    "test run killed at its timeout": ("a long run goes in the background (`device.py run --kind tests`), never killed "
                                       "at a foreground timeout", True),
    "same test rerun": ("run only the failing test until it passes, then the suite once (WASTE suite)", True),
    "claim with nothing written": ("CL36: a result is on the board before it is said; never claim what was not done", True),
    "piece marked done while open": ("2c: a piece is marked done when its work is done; done said it was open", True),
    "comments unread before Done": ("2b/5: every comment under the post is read and answered before Done", True),
    "raw board write after a refusal": ("CL91/CL72: after a refused board write, the kit's printed write, never one by "
                                        "hand", True),
    "completed with its real run owed": ("G1: a step whose real-project run is owed is not completed or landed", False),
    "launched a dropped step": ("a dropped step is never launched again", False),
    "owner correction": ("the owner had to say it (M16, M19): what he points out is logged", False),
}
STOPS = frozenset(k for k, (_r, s) in KINDS.items() if s)

KIT = re.compile(r"(?:\.kit/kit\.py|scripts/kit\.py)\s+")
INTENT_CALL = re.compile(r"kit\.py\s+intent\s+([\w.-]+)")
# a segment that STARTS the suite runner (nohup, timeout, env, device.py run before it), never one that only names it
# (`pgrep -f run_all_tests.py`, `tail`, `grep`)
SUITE_SEG = re.compile(r"^\s*(?:nohup\s+|timeout\s+\S+\s+|\w+=\S*\s+)*python3?\s+(?:-\w+\s+)*(?:\S*device\.py\s+run\b.*?--\s+"
                       r"(?:python3?\s+(?:-\w+\s+)*)?)?\S*run_all_tests\.py\b(?!.*--(?:list|help)\b)")


class _Suite:
    @staticmethod
    def search(cmd):
        return any(SUITE_SEG.search(seg) for seg in re.split(r"&&|\|\||;|\||\n|&(?!\d|>)", str(cmd or "")))


SUITE = _Suite()
TEST_FILE = re.compile(r"(?:python3?\s+(?:-\w+\s+)*(?:-m\s+(?:unittest|pytest)\s+(?:-\w+\s+)*)?|pytest\s+(?:-\w+\s+)*)"
                       r"((?:tests|kit/board|kit)[/.][\w/.]*?test_\w+)")
KILLED = re.compile(r"^(?:Exit code (?:143|124|137)\b|Terminated\b)|\bTimed out\b|\btimed out after\b", re.I | re.M)
LOOP_N = re.compile(r"\bfor\s+\w+\s+in\s+([^;\n]+?)\s*;\s*do\b")
CHANGE = re.compile(r"\bgit\s+(?:merge|commit|checkout|reset|revert|cherry-pick|rebase|stash\s+pop|apply|am)\b|"
                    r"\bsed\s+-i\b|\bpatch\b|\.write\(|open\([^)]*['\"][wa]\+?['\"]|\bcp\s+\S+\s+(?!/tmp)\S+|"
                    r"(?<![<>&\d])>\s*(?!/dev/null|/tmp|&)[\w./-]+\.(?:py|js|json|md|html)\b")
WRITES_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
BOARD_WRITE_ACTIONS = ("set", "update", "batch", "delete", "str_replace")
KIT_OUT = re.compile(r"\.kit/run/artifact/out/posts/[\w.-]+\.json$")
CLAIM = re.compile(
    r"\b(?:clos(?:es|ed|ing)|mark(?:s|ed)?|correct(?:s|ed)|complet(?:es|ed)|updat(?:es|ed)|fix(?:es|ed)|landed|dropp(?:ed|s)|"
    r"moved|sets?)\s+(\d+)\s+(?:\w+\s+){0,2}?(?:steps?|posts?|statuses|cards?)\b|"
    r"\bon the (?:live )?board,? (?:that |this |it )?(?:clos|mark|show|correct|complet)\w*", re.I)
NOT_TYPED = ("Stop hook feedback", "[Request interrupted", "<system-reminder", "Caveat:", "<command-name>",
             "<local-command", "[SYSTEM NOTIFICATION", "<task-notification", "<agent-message", "<cross-session",
             "<other-session", "<webhook-payload", "<child-session-event", "Board comment from the owner")
STOP_WORDS = frozenset("with that this from into have will when then them they what your their each only than "
                       "also just more most some such done post step steps piece kit.py".split())


# ---------------------------------------------------------------- the transcript, whatever its source

def _ts(s):
    try:
        return datetime.strptime(str(s)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
    except (TypeError, ValueError):
        return 0.0


def _text(c):
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return "\n".join(str(x.get("text") or "") if isinstance(x, dict) else str(x) for x in c)
    return "" if c is None else json.dumps(c)


def _raw_events(src):
    """Every raw event of a transcript: a Claude Code .jsonl (one event a line), a list_events page (`{"ccr": {"data":
    [...]}}`, as the harness saves it, text before the JSON allowed), a directory of either, or a list already read."""
    if isinstance(src, list):
        return list(src)
    paths = sorted(glob.glob(os.path.join(src, "*"))) if os.path.isdir(src) else [src]
    out = []
    for p in paths:
        try:
            with open(p, encoding="utf-8", errors="replace") as fh:
                s = fh.read()
        except OSError:
            continue
        a = s.find('{"ccr"')
        if a >= 0:
            try:
                d = json.loads(s[a:s.rfind("}") + 1])
                out.extend((d.get("ccr") or d).get("data") or [])
                continue
            except ValueError:
                pass
        for line in s.splitlines():
            try:
                e = json.loads(line)
            except ValueError:
                continue
            if isinstance(e, dict):
                out.append(e)
    return out


def events(src):
    """The main thread of one session, oldest first, one dict a block: {i, t, at, k: human|text|call|result, uuid,
    typed (a human message he typed), tool, in, id, err, x}. A subagent's events (parent_tool_use_id) never count."""
    rows, raw = [], []
    for e in _raw_events(src):
        if isinstance(e, dict) and isinstance(e.get("events"), list):     # a saved scan (tests/fixtures/bl1): as it is
            if all(isinstance(x, dict) and "k" in x for x in e["events"]):
                return [dict(x, i=n) for n, x in enumerate(e["events"])]
        raw.append(e)
    for e in raw:
        if not isinstance(e, dict):
            continue
        at = e.get("created_at") or e.get("timestamp") or ""
        kind, body = None, None
        if e.get("type") in ("user", "assistant"):                     # a local Claude Code transcript
            kind, body = e["type"], e
        else:
            for k in ("user", "assistant"):                            # a list_events event
                if isinstance(e.get(k), dict):
                    kind = k
                    body = e[k].get("internal_anthropic_catchall") or e[k]
                    body = dict(body, uuid=body.get("uuid") or e[k].get("uuid"))
        if not kind or not isinstance(body, dict) or body.get("parent_tool_use_id") or body.get("isSidechain"):
            continue
        at = body.get("timestamp") or at
        msg = body.get("message") or {}
        typed = kind == "user" and not body.get("isMeta") and not body.get("text_not_typed") and \
            body.get("inbound_origin") not in ("mcp_create_session", "send_message")
        content = msg.get("content")
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else (content or [])
        for b in blocks:
            if not isinstance(b, dict):
                continue
            ty = b.get("type")
            r = {"t": _ts(at), "at": str(at)[:19], "uuid": body.get("uuid") or ""}
            if ty == "text":
                txt = str(b.get("text") or "")
                if kind == "user":
                    r.update(k="human", x=txt, typed=bool(typed and txt.strip() and not txt.startswith(NOT_TYPED)))
                else:
                    r.update(k="text", x=txt)
            elif ty == "tool_use":
                r.update(k="call", tool=str(b.get("name") or ""), id=b.get("id"), **{"in": b.get("input") or {}})
            elif ty == "tool_result":
                r.update(k="result", id=b.get("tool_use_id"), err=bool(b.get("is_error")), x=_text(b.get("content")))
            else:
                continue
            rows.append(r)
    seen, out = set(), []
    for r in sorted(rows, key=lambda r: r["t"]):
        key = (r["uuid"], r["k"], r.get("id"), (r.get("x") or "")[:80])
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    for n, r in enumerate(out):
        r["i"] = n
    return out


def calls(ev):
    """[(call, its result or {})], in order."""
    res = {r.get("id"): r for r in ev if r["k"] == "result"}
    return [(c, res.get(c.get("id"), {})) for c in ev if c["k"] == "call"]


def cmd_of(c):
    i = c.get("in") or {}
    return str(i.get("command") or i.get("CommandLine") or "") if c.get("tool") in ("Bash", "run_command") else ""


def _row(kind, c, why, evidence=""):
    return {"kind": kind, "rule": KINDS[kind][0], "at": c.get("at") or "", "t": c.get("t") or 0.0, "line": c.get("i", -1),
            "uuid": c.get("uuid") or "", "why": why, "evidence": re.sub(r"\s+", " ", str(evidence or ""))[:200]}


# ---------------------------------------------------------------- what changed between two runs

def changes(c):
    """True when this call changes the work: an edit, a commit or merge, a file written by the shell (not under /tmp,
    a scratchpad or .kit/run)."""
    if c.get("tool") in WRITES_TOOLS:
        p = str((c.get("in") or {}).get("file_path") or (c.get("in") or {}).get("notebook_path") or "")
        return not re.search(r"^/tmp/|/scratchpad/|/\.kit/run/|^\.kit/run/", p)
    cmd = cmd_of(c)
    if not cmd:
        return False
    if re.search(r"\.kit/run/form/", cmd) and not re.search(r"\b(?:scripts|tests|kit)/[\w/]+\.py\b", cmd):
        return False                                   # the post's own form is not the work
    return bool(CHANGE.search(cmd))


def runs_of(cmd):
    """How many times this command runs what it runs: 3 for `for i in 1 2 3; do ...; done`, else 1."""
    m = LOOP_N.search(cmd)
    return max(1, len(m.group(1).split())) if m else 1


# ---------------------------------------------------------------- the detectors

def d_intent(ev, post=""):
    out, start = [], next((r["t"] for r in ev if r["t"]), 0.0)
    intent = next(((c, r) for c, r in calls(ev) if INTENT_CALL.search(cmd_of(c)) and not r.get("err")
                   and "intent: on post" in str(r.get("x") or "")), None)
    first_code = next((c for c, _r in calls(ev) if c.get("tool") in WRITES_TOOLS and changes(c)), None)
    if intent:
        c = intent[0]
        if start and c["t"] - start < REFLECT_S:
            out.append(_row("intent rushed", c, "intent sent %.1f min after the session started (2a: reflect first; "
                            "the line is %d min)" % ((c["t"] - start) / 60.0, REFLECT_S // 60), cmd_of(c)))
    if first_code and (not intent or first_code["t"] < intent[0]["t"]):
        p = (first_code.get("in") or {}).get("file_path") or ""
        if not re.search(r"\.board/map/|\.kit/run/", str(p)):
            out.append(_row("code before the intent", first_code, "%s edited before `kit.py intent` was sent" % p, p))
    return out


def d_tests(ev):
    """Suite reruns with nothing changed since the last run, runs killed at their timeout, one test file run
    SAME_TEST_RUNS times with nothing changed."""
    out, last_suite, changed, same, told, killed = [], None, False, {}, set(), False
    for c, r in calls(ev):
        if changes(c) and not SUITE.search(cmd_of(c)):
            changed = True
            same = {}
            continue
        cmd = cmd_of(c)
        if not cmd:
            continue
        dead = bool(KILLED.search(str(r.get("x") or "")[:300]))
        if dead and (SUITE.search(cmd) or TEST_FILE.search(cmd)):
            out.append(_row("test run killed at its timeout", c, "the test run was killed (%s)" %
                            str(r.get("x") or "").strip().splitlines()[0][:60], cmd))
        if SUITE.search(cmd):
            if changes(c):                          # `git commit ... && run_all_tests`: the commit changes, the run follows it
                changed = True
            if last_suite is not None and not changed and not killed:     # after a killed run, a rerun is its cure
                out.append(_row("suite rerun with nothing changed", c, "the suite run again with nothing changed since "
                                "its run at %s" % last_suite["at"][11:19], cmd))
            last_suite, changed, killed = c, False, dead
            continue
        for m in TEST_FILE.finditer(cmd):
            key = re.sub(r"\.py$", "", m.group(1)).replace("/", ".").split(".test_")[-1]
            key = re.sub(r"\.\w+$", "", key) if "." in key else key
            same[key] = same.get(key, 0) + runs_of(cmd)
            if same[key] >= SAME_TEST_RUNS and (key, id(same)) not in told:
                told.add((key, id(same)))
                out.append(_row("same test rerun", c, "test_%s run %d times with nothing changed" % (key, same[key]), cmd))
            break
    return out


def _board_writes(ev, own=""):
    """[(call, doc ids it wrote)] of the board writes that went through: ArtifactData writes, board_cli set/update/batch,
    the kit's own step and status commands. `own`: the session's own post, kept out."""
    out = []
    for c, r in calls(ev):
        if r.get("err"):
            continue
        i = c.get("in") or {}
        ids = []
        if c.get("tool") == "ArtifactData" and i.get("action") in BOARD_WRITE_ACTIONS:
            ids = [w.get("doc_id") for w in i.get("writes") or []] if i.get("action") == "batch" else [i.get("doc_id")]
        cmd = cmd_of(c)
        m = re.search(r"board_cli\.py\s+(?:set|update|batch|str-replace)\s+\S+\s+([\w.-]+)", cmd)
        if m:
            ids.append(m.group(1))
        for m in re.finditer(r"kit\.py\s+(?:step\s+(?:complete|drop|open)|integrated|hold|release|sub|artifact\s+post)\s+"
                             r"((?:[\w.-]+\s*)+)", cmd):
            ids += [x for x in m.group(1).split() if not x.startswith("-") and "-" in x]
        ids = [x for x in ids if x and x != own]
        if ids:
            out.append((c, ids))
    return out


def d_claims(ev, post=""):
    out, said = [], set()
    for r in ev:
        if r["k"] != "text":
            continue
        m = CLAIM.search(r.get("x") or "")
        if not m:
            continue
        before = [ids for c, ids in _board_writes([e for e in ev if e["t"] <= r["t"]], own=post)]
        n = int(m.group(1)) if m.group(1) else 0
        wrote = sum(len(x) for x in before)
        if wrote and (not n or wrote >= 1):
            continue
        key = m.group(0).lower()
        if key in said:
            continue
        said.add(key)
        out.append(_row("claim with nothing written", r, "said \"%s\" with no board write to any post but its own before it"
                        % m.group(0), r.get("x")))
    return out


PIECES_OPEN = re.compile(r"pieces? still open:\s*(.+?)(?:\.\s+Finished:|$)", re.M)


def d_pieces(ev, post=""):
    out, refused = [], {}                       # piece number -> (refusal time, title)
    cl = calls(ev)
    for n, (c, r) in enumerate(cl):
        cmd = cmd_of(c)
        if re.search(r"kit\.py\s+done\b", cmd):
            for m in PIECES_OPEN.finditer(str(r.get("x") or "")):
                for pm in re.finditer(r"(\d+)\.\s*([^.;]+)", m.group(1)):
                    refused[pm.group(1)] = (c["t"], pm.group(2).strip(), n)
        for m in re.finditer(r"kit\.py\s+sub\s+\S+\s+((?:\d+\s+)+)--status\s+done", cmd + " "):
            for num in m.group(1).split():
                if num not in refused:
                    continue
                t0, title, n0 = refused.pop(num)
                if c["t"] - t0 > PIECE_WINDOW_S:
                    continue
                words = {w.lower() for w in re.findall(r"[A-Za-z]{4,}", title)} - STOP_WORDS
                between = cl[n0 + 1:n]
                clean = lambda s: re.sub(r"/home/\S+|%s" % re.escape(post or "\0"), " ", s)  # noqa: E731
                touched = [x for x, _r in between if any(re.search(r"\b%s\b" % re.escape(w), clean(
                    cmd_of(x) or json.dumps(x.get("in") or {})), re.I) for w in words)]
                if not touched:
                    out.append(_row("piece marked done while open", c, "piece %s (%s) marked done %.0f s after done said "
                                    "it was open, with no call touching it in between" % (num, title, c["t"] - t0), cmd))
    return out


def d_comments(ev, post="", comments=()):
    """The orchestrator's comments under the post that existed before Done and were never read in the session."""
    done = next((c for c, r in calls(ev) if re.search(r"Done\. Check post", json.dumps(c.get("in") or {}))), None)
    if not done:
        return []
    seen = "\n".join(str(r.get("x") or "") for r in ev if r["k"] == "result" and r["t"] <= done["t"])
    out = []
    for cm in comments or ():
        if not isinstance(cm, dict) or "orchestrator" not in str(cm.get("author") or cm.get("from") or "").lower():
            continue
        if _ts(cm.get("created_at")) >= done["t"]:
            continue
        head = re.sub(r"\s+", " ", str(cm.get("text") or ""))[:50]
        if str(cm.get("id") or "\0") in seen or (head and head in re.sub(r"\s+", " ", seen)):
            continue
        out.append(_row("comments unread before Done", done, "comment %s (%s, %s) under the post never read before Done"
                        % (cm.get("id"), cm.get("author"), str(cm.get("created_at"))[:16]), head))
    return out


def _kit_printed(i):
    if i.get("action") == "batch":
        ws = i.get("writes") or []
        return bool(ws) and all(KIT_OUT.search(str(w.get("file_path") or "")) and not w.get("data") for w in ws)
    return bool(KIT_OUT.search(str(i.get("file_path") or ""))) and not i.get("data")


def d_raw_after_refusal(ev):
    out, refused = [], None
    for c, r in calls(ev):
        i = c.get("in") or {}
        if c.get("tool") != "ArtifactData" or i.get("action") not in BOARD_WRITE_ACTIONS:
            continue
        if r.get("err") and re.search(r"REFUSED|hook error", str(r.get("x") or "")):
            refused = refused or c
            continue
        if refused is not None and not _kit_printed(i):
            out.append(_row("raw board write after a refusal", c, "a board write made by hand (%s) after the write at %s "
                            "was refused" % (i.get("action"), refused["at"][11:19]), json.dumps(i)[:200]))
            refused = None
    return out


def _real_owed(p):
    """kit.py's real_run_pending, standalone: the run is owed and no whole run is on the post, nor the owner's leave."""
    rp = p.get("real_project")
    rows = rp if isinstance(rp, list) else [rp]
    if any(isinstance(r, dict) and all(str(r.get(k) or "").strip() for k in ("project", "command", "output")) for r in rows):
        return False
    la = p.get("land_anyway")
    if isinstance(la, dict) and la.get("by") in ("owner", "merge-all"):
        return False
    if isinstance(rp, str) and rp.strip().lower().startswith("pending"):
        return True
    if isinstance(rp, dict) and str(rp.get("status") or "").lower() == "pending":
        return True
    return bool(isinstance(p.get("proof"), dict) and p["proof"].get("needs_real"))


def dropped(p):
    """A post the board says is dropped: its status, or its result, says so."""
    st, res = str(p.get("status") or "").strip().lower(), str(p.get("result") or "").strip().lower()
    return st.startswith("dropped") or res.startswith("dropped")


FOR_LOOP = re.compile(r"\bfor\s+(\w+)\s+in\s+([^;\n]+?)\s*;\s*do\b(.*?)\bdone\b", re.S)


def expand(cmd):
    """A command with each `for x in A B; do ... $x ...; done` written out once per item (the orchestrators launch and
    complete steps in such loops), the command itself first."""
    out = [cmd]
    for m in FOR_LOOP.finditer(cmd or ""):
        var, items, body = m.group(1), m.group(2).split(), m.group(3)
        out += [re.sub(r"\$\{?%s\}?" % var, it, body) for it in items]
    return "\n".join(out)


def d_orchestrator(ev, posts=None):
    out, posts, said = [], posts or {}, set()
    for c, r in calls(ev):
        cmd, x = expand(cmd_of(c)), str(r.get("x") or "")
        for m in re.finditer(r"kit\.py\s+(?:step\s+complete|land)\s+([\w.-]+)", cmd):
            p = posts.get(m.group(1)) or {}
            if p and not r.get("err") and re.search(r'"ok":\s*true|already on the trunk|landed', x) and _real_owed(p) \
                    and ("real", m.group(1)) not in said:
                said.add(("real", m.group(1)))
                out.append(_row("completed with its real run owed", c, "%s completed/landed while its real-project run is "
                                "owed (proof.needs_real, no real_project run, no leave of the owner)" % m.group(1), cmd))
        # a launch is done once its session exists: create_session with the part's prompt, or `launch <post> --session-id`
        launched = re.findall(r"kit\.py\s+launch\s+([\w.-]+)[^\n;|&]*--session-id", cmd)
        if str(c.get("tool") or "").endswith("create_session") and not r.get("err"):
            launched += re.findall(r"--post\s+([\w.-]+)", json.dumps(c.get("in") or {}))
        for pid in launched:
            p = posts.get(pid) or {}
            if p and dropped(p) and ("drop", pid) not in said:
                said.add(("drop", pid))
                out.append(_row("launched a dropped step", c, "%s launched though its post says %s" % (
                    pid, str(p.get("result") or p.get("status"))[:80]), cmd_of(c) or json.dumps(c.get("in"))[:200]))
    return out


def _signal():
    for d in (os.path.join(HERE, "hooks"), os.path.join(os.path.dirname(HERE), ".kit", "hooks"),
              os.path.join(os.path.dirname(HERE), "kit", "hooks")):
        if os.path.isfile(os.path.join(d, "kit_owner_signal.py")):
            if d not in sys.path:
                sys.path.insert(0, d)
            import kit_owner_signal
            return kit_owner_signal
    return None


def said_of(prompt):
    """Every sentence of his that still says something once the swearing is out, joined (not only the first: "Did you
    not see orchestrator 9's comments?" comes second); "" when nothing is left."""
    sig = _signal()
    if sig is None:
        return re.sub(r"\s+", " ", str(prompt or ""))[:300]
    parts = []
    body = re.sub(r"['’\"`]{2,}", " ", re.sub(r"```.*?```", " ", str(prompt or ""), flags=re.S))
    for sent in re.findall(r"[^.!?\n]+[.!?]*", body):
        m = sig.mistake_of(sent)
        if m and m not in parts:
            parts.append(m)
    return " ".join(parts)[:400]


def d_owner(ev):
    sig = _signal()
    out = []
    for r in ev:
        p = r.get("x") or ""
        if r["k"] != "human" or not r.get("typed") or p.lstrip().startswith(NOT_TYPED):
            continue
        hit = sig.correction_of(p) if sig else ""
        if not hit:
            continue
        b = _row("owner correction", r, "the owner: \"%s\"" % (said_of(p) or "(insults only: nothing to do or fix named)"), p)
        b["uuid"], b["line"] = "h:" + hashlib.sha256(re.sub(r"\s+", " ", p).strip().encode("utf-8")).hexdigest()[:16], "owner"
        out.append(b)
    return out


def scan(src, role="part", post="", comments=(), posts=None):
    """Every breach in one session's transcript, oldest first. role: part | orchestrator | review | clerk | session."""
    ev = src if isinstance(src, list) and (not src or "k" in src[0]) else events(src)
    out = d_owner(ev) + d_claims(ev, post) + d_raw_after_refusal(ev)
    if role == "part":
        out += d_intent(ev, post) + d_tests(ev) + d_pieces(ev, post) + d_comments(ev, post, comments)
    if role == "orchestrator":
        out += d_orchestrator(ev, posts) + d_tests(ev)
    return sorted(out, key=lambda b: (b["t"], b["kind"]))


def key_of(session, b):
    """One breach, one row, however many times the session is scanned (each Stop, then done)."""
    return "%s|%s|%s|%s" % (session, b["kind"], b.get("uuid") or "", b.get("line"))


# ---------------------------------------------------------------- the stop (R19)

def state_dir(root):
    return os.path.join(root, ".kit", "run", "breach")


def state_path(root, session):
    return os.path.join(state_dir(root), "%s.json" % re.sub(r"[^\w.-]", "_", str(session or "session")))


def load_state(root, session):
    try:
        with open(state_path(root, session), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(root, session, st):
    p = state_path(root, session)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(st, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, p)
    return st


def hold(root, session, post, rows):
    """A part's new breaches stop it: held until the orchestrator decides; a kind it was already forgiven once stops it
    for good. -> the state."""
    st = load_state(root, session)
    st.setdefault("forgiven", {})
    kinds = [r["kind"].replace("breach: ", "") for r in rows if r["kind"].replace("breach: ", "") in STOPS]
    if not kinds:
        return st
    again = [k for k in kinds if st["forgiven"].get(k)]
    st.update(held=True, post=post, session=session, at=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
              kinds=sorted(set((st.get("kinds") or []) + kinds)),
              why=[r["why"] for r in rows if r["kind"].replace("breach: ", "") in STOPS][-5:])
    if again:
        st["final"] = True
        st["final_why"] = "a second breach of %s after the orchestrator let it go on" % ", ".join(sorted(set(again)))
    return save_state(root, session, st)


DECISION = re.compile(r"\bBREACH\s+(continue|relaunch)\b[:\s]*(.*)", re.I | re.S)
FROM = re.compile(r"<cross-session-message[^>]*\bfrom=\"?([\w-]+)", re.I)


def release_from_prompt(root, session, prompt):
    """The orchestrator's decision reaches a held part as a message from another session (`<cross-session-message
    from=...>`), or the owner types it: `BREACH continue: <the fix>` lets it go on (the kinds are forgiven once),
    `BREACH relaunch` stops it for good. A message from its own session never counts. -> what changed, or ''."""
    st = load_state(root, session)
    if not st.get("held"):
        return ""
    p = str(prompt or "")
    m = DECISION.search(p)
    if not m:
        return ""
    sender = FROM.search(p[:600])
    if sender and sender.group(1) == str(session):
        return ""
    if not sender and ("<cross-session" in p[:300] or p.lstrip().startswith(NOT_TYPED)):
        return ""
    if m.group(1).lower() == "relaunch" or st.get("final"):
        st.update(final=True, final_why=st.get("final_why") or "the orchestrator chose a relaunch")
        save_state(root, session, st)
        return "final"
    for k in st.get("kinds") or []:
        st["forgiven"][k] = st["forgiven"].get(k, 0) + 1
    st.update(held=False, kinds=[], fix=m.group(2).strip()[:300], released_at=time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                                                                            time.gmtime()))
    save_state(root, session, st)
    return "continue"


ALLOWED_HELD = re.compile(r"kit\.py\s+(?:breach|resume|post|train|map|lessons|commands|guide|redo\s+show|artifact\s+post)\b|"
                          r"^\s*(?:cat|head|tail|grep|rg|ls|sed\s+-n|wc|git\s+(?:status|log|diff|show|fetch))\b")
READ_TOOLS = ("Read", "Glob", "Grep", "ToolSearch", "TaskList", "TaskGet", "ListAgents", "WebSearch", "WebFetch")


def hold_refusal(root, session, tool, ti):
    """PreToolUse: what a held part may not do now, said in one line; '' when it may."""
    st = load_state(root, session)
    if not (st.get("held") or st.get("final")):
        return ""
    tool, ti = str(tool or ""), ti if isinstance(ti, dict) else {}
    if tool in READ_TOOLS or "send_message" in tool or tool in ("SendMessage",):
        return ""
    if tool == "ArtifactData" and (ti.get("action") not in BOARD_WRITE_ACTIONS or (
            ti.get("action") == "update" and KIT_OUT.search(str(ti.get("file_path") or "")) and
            os.path.basename(str(ti.get("file_path"))) == "%s.json" % st.get("post"))):
        return ""                                    # reads, and its own post's printed write (the breach on it)
    cmd = str(ti.get("command") or ti.get("CommandLine") or "")
    if tool in ("Bash", "run_command") and cmd and all(ALLOWED_HELD.search(seg) for seg in re.split(r"&&|\|\||;|\|", cmd)
                                                       if seg.strip()):
        return ""
    if st.get("final"):
        return ("STOPPED FOR GOOD (R19, BL1): %s. Write nothing more; the orchestrator relaunches %s fresh."
                % (st.get("final_why") or "breached again", st.get("post") or "the step"))
    return ("STOPPED (R19, BL1): you breached %s (%s). Your edits, commits, pushes and board writes are refused until the "
            "orchestrator decides: run `python3 -I .kit/kit.py breach report %s` (it puts the breach on your post and "
            "prints the one line for the orchestrator), send it, and end your turn."
            % (", ".join(st.get("kinds") or []), "; ".join((st.get("why") or [])[-2:])[:300], st.get("post") or "<post>"))


# ---------------------------------------------------------------- the rows (the redo log, CL89's file and shape)

def row_of(b, session, role, post):
    """The redo row of one breach: CL89's fields (step, redone, fault, kind, why, refusals, minutes, tokens, at) and
    BL1's (session, role, rule, line, evidence, key). fault is always the session's own: it broke the rule itself."""
    return {"step": post or "board", "redone": "breach", "fault": "its own", "kind": "breach: " + b["kind"],
            "why": ("%s session %s: %s" % (role, session, b["why"]))[:300], "refusals": 1, "minutes": 0.0, "tokens": 0,
            "at": (b.get("at") or time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime())) + "Z" * (not str(b.get("at", "")).endswith("Z")),
            "session": session, "role": role, "rule": b.get("rule") or KINDS[b["kind"]][0], "line": b.get("line"),
            "evidence": b.get("evidence") or "", "key": key_of(session, b)}


def _keys_in(redo_dir):
    have = set()
    for p in glob.glob(os.path.join(redo_dir, "*.jsonl")):
        try:
            with open(p, encoding="utf-8") as fh:
                for line in fh:
                    if '"key"' in line:
                        try:
                            have.add(json.loads(line).get("key"))
                        except ValueError:
                            pass
        except OSError:
            pass
    return have


def write_rows(redo_dir, breaches, session, role, post):
    """Each breach not yet in the log, one row in <redo_dir>/<step>.jsonl (merged by union, CL89). KIT_NO_REDO or
    KIT_NO_LEDGER set: nothing is written (RF1's switches). -> the rows written."""
    if os.environ.get("KIT_NO_REDO") or os.environ.get("KIT_NO_LEDGER"):
        return []
    have, out = _keys_in(redo_dir), []
    for b in breaches:
        r = row_of(b, session, role, post)
        if r["key"] in have:
            continue
        have.add(r["key"])
        os.makedirs(redo_dir, exist_ok=True)
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", r["step"])
        with open(os.path.join(redo_dir, safe + ".jsonl"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(r, ensure_ascii=False, sort_keys=True) + "\n")
        out.append(r)
    return out


def owner_breach(prompt, at=None):
    """The breach row of one prompt the owner typed (UserPromptSubmit), or None: the same key as the transcript scan
    gives that message, so the two never write it twice."""
    sig = _signal()
    if sig is None or not sig.correction_of(prompt) or str(prompt or "").lstrip().startswith(NOT_TYPED):
        return None
    r = {"k": "human", "x": prompt, "typed": True, "t": time.time(),
         "at": at or time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime()), "i": -1}
    return d_owner([r])[0] if d_owner([r]) else None


def who(data):
    """(role, post) of the session a hook runs for, read the way the other hooks read them (M19's role_of; the part's
    own step from kit_task_train, else KIT_POST)."""
    post = os.environ.get("KIT_POST") or ""
    role = os.environ.get("KIT_ROLE") or ""
    sig = _signal()
    try:
        import kit_task_train                       # on the path once _signal() found the hooks
        post = kit_task_train.part_post(data, {}) or post
    except Exception:  # noqa: BLE001
        pass
    try:
        role = sig.role_of(data) if sig else role
    except Exception:  # noqa: BLE001
        pass
    if post and role in ("", "session"):
        role = "part"
    return role or "session", post
