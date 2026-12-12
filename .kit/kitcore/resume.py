"""kitcore.resume: the baton (P3.2): brief(role, post) under BRIEF_BYTES, one fact a line, every status from state."""
import re

from kitcore import state as _state

# signal: the owner's answer to q-resume-s-size-bar (CLEANUP-PLAN P3.2, 2026-12-07): a brief of at most 3,000 bytes with
# no folding; the detail is one command away (`kit.py resume --section <heading>`), so the brief only names
BRIEF_BYTES = 3000
# signal: the brief's 3,000-byte bar (owner, P3.2) decides; the rest of a section is counted and one command away
SHOWN = 5          # items a section names; the rest are counted and one command away (no folding: nothing is cut later)
# signal: the brief's 3,000-byte bar (owner, P3.2) decides; a line's id comes first, so a cut never loses it
WIDTH = 100        # characters a line keeps (an id in backticks first, so a cut never loses it)
# signal: the brief's 3,000-byte bar (owner, P3.2) decides; the principles file is one command away (P4.1 routes them)
PRINCIPLES = 10    # the principle lines a part sees until P4.1 (`_principle_lines`)


def _cut(text, width=WIDTH):
    t = " ".join(str(text or "").split())
    return t if len(t) <= width else t[:width - 1].rstrip() + "…"


def _steps(posts):
    for pid, p in sorted((posts or {}).items()):
        if isinstance(p, dict) and not pid.startswith("_") and not p.get("removed"):
            yield pid, p


def _section(head, items, more):
    out = ["## %s (%d)" % (head, len(items))]
    out += items[:SHOWN] or ["- none"]
    if len(items) > SHOWN:
        out.append("- %d more: %s" % (len(items) - SHOWN, more))
    return out


def _blocked_by(p, posts):
    """The prerequisites `blocked_by` names that are not complete yet (a name no post has holds nothing, as in r8)."""
    out, raw = [], p.get("blocked_by") or ""
    for b in re.split(r"[,\s]+", " ".join(map(str, raw)) if isinstance(raw, list) else str(raw)):
        q = (posts or {}).get(b) or next((v for v in (posts or {}).values() if isinstance(v, dict) and b
                                          and str(v.get("part") or "").strip().lower() == b.lower()), None)
        if b and isinstance(q, dict) and not _state.is_closed(q):
            out.append(b)
    return out


def step_line(pid, p, extra=""):
    """`- `<id>` <state.status> · <title>`: the status is always state's word, never the raw text."""
    return _cut("- `%s` %s · %s%s" % (pid, _state.status(p), p.get("title") or p.get("part") or pid, extra), WIDTH)


def _size(lines):
    return len(("\n".join(lines) + "\n").encode("utf-8")) if lines else 0


def first_clause(text):
    """A title's first clause: up to its first `: `, `; `, `, `, `. `, ` (`, ` [` or ` — `."""
    t = " ".join(str(text or "").split())
    cut = [i for i in (t.find(s) for s in (": ", "; ", ", ", ". ", " (", " [", " — ")) if i > 0]
    return t[:min(cut)] if cut else t


RULES_HEAD = "## Start set: %d principles, %d of his rules and decisions (one: `kit.py ledger show <id>`)"
NOT_SHOWN = "- not shown (the brief's %d bytes): %s: `python3 -I .kit/kit.py ledger show <id>`"
REST = ("- %d more in the ledger come just in time (by theme from the prompt or task, at their action, by file at your "
        "first edit), never here")


def owner_lines(start, budget):
    """P4.1 step 5, the owner (2026-12-10): a session's start set within `budget` bytes: the distilled principles, then
    his rules and decisions (R*, D*) for this role, one line each (`- **R6**: <summary>`): whole titles cut to WIDTH;
    else each title's first clause; else the ids that do not fit, on one line with the command that prints them. One
    closing line counts the rest of the ledger, which comes just in time. The bar is never raised here."""
    start = start if isinstance(start, dict) else {"rules": list(start or ())}
    pr, ru = list(start.get("principles") or ()), list(start.get("rules") or ())
    rows = [(str(i), str(t or "")) for i, t in pr + ru]
    rest = int(start.get("rest") or 0)
    if not rows and not rest:
        return []
    head = RULES_HEAD % (len(pr), len(ru))
    tail = [REST % rest] if rest else []
    lines = [head]
    for short in (lambda t: t, first_clause):
        lines = [head] + [_cut("- **%s**: %s" % (i, short(t)), WIDTH) for i, t in rows]
        if _size(lines + tail) <= budget:
            return lines + tail
    for k in range(len(rows) - 1, -1, -1):
        lines = lines[:k + 1] + [NOT_SHOWN % (BRIEF_BYTES, ", ".join(i for i, _ in rows[k:]))]
        if _size(lines + tail) <= budget or k == 0:
            return lines + tail
    return lines + tail


# N5 (the owner, 2026-11-26): the scripting reflex, said in both briefs; usage.py's Stop read measures it (R34)
REFLEX = "reflex: a thing done twice by hand is scripted before the third (N5, R34)"
# V1a (the owner, 2026-12-09: "Yes, you can add it"): a part's task list starts with its stages, then its pieces
# Every role's stages, as docs/CLEANUP-PLAN.md's table names them ("Every role has its own Stages")
ROLE_STAGES = {
    "part": ("Brief", "Survey", "Build", "Check", "Land"),
    "orchestrator": ("Takeover", "Read the Board", "Plan", "Launch", "Watch", "Answer the owner", "Done check", "Inspect",
                     "Act on the verdict", "Land", "Handover"),
    "review": ("Read", "Survey the intent", "Does the Done hold", "Real-project check", "Verdict", "Record", "Report"),
    "clerk": ("Watch", "Forward", "Rotate"),
}
STAGES = ROLE_STAGES["part"]
# RS1 (the owner, 2026-12-10/11: "how come in a tasklist, the survey substeps (intent, etc.) isn't shown?" and "what
# about for an orchestrator, a clerk, and the reviewer?"): each stage's fixed substeps, by role. A stage left out has
# none (a part's Build holds its post's items; the clerk has none beyond its three stages).
ROLE_SUBSTEPS = {
    "part": {
        "Brief": ("start", "resume", "form at turn 1"),
        "Survey": ("the project's rules", "audit read", "restatement scan", "intent"),
        "Check": ("done", "outcome watch", "code review on a shared module"),
        "Land": ("commit", "push", "end_session", "Done message"),
    },
    "orchestrator": {
        # the shared checkout was 72 commits behind on 2026-12-10 and cost an hour (orch3-handover-0624)
        "Takeover": ("claim", "address", "checkout current with origin", "clerk", "stage and step tasks"),
        "Handover": ("gap check",),                   # H2's gap check (W2j: handover.successor_gaps)
    },
    "review": {
        "Read": ("its post", "its diff"),
        "Survey the intent": ("his words", "its intent cases"),
        "Does the Done hold": ("its check rerun", "its breaks"),
        "Real-project check": ("the run on a real project",),
        "Verdict": ("one verdict",),
        "Record": ("the verdict on its post",),
        "Report": ("the message to the orchestrator",),
    },
    "clerk": {},
}
# RS1 item 4: a substep only the session's own task tick may mark (a scripted audit fill marked no manual case, and on
# 2026-12-10 that switched off every automatic review: GC1, K1, PL, RED-CL28)
NO_SCRIPT_SUBSTEPS = ("audit read",)


def substeps(role, clerk=True):
    """RS1: {stage: (substep, ...)} for `role`, in stage order; the orchestrator's "clerk" substep only when a clerk
    runs (`clerk`: kit.parts.clerk on, i.e. the owner talks on the board)."""
    out = {}
    for s in ROLE_STAGES.get(role) or ():
        sub = tuple(x for x in (ROLE_SUBSTEPS.get(role) or {}).get(s, ()) if clerk or x != "clerk")
        if sub:
            out[s] = sub
    return out


def substep_known(name, sub, role=None):
    """RS1: (role, stage) whose substep `sub` is under stage `name` (any case), or None."""
    for r in ([role] if role else list(ROLE_STAGES)):
        for s, subs in (ROLE_SUBSTEPS.get(r) or {}).items():
            if s.lower() == str(name or "").strip().lower() and str(sub or "").strip().lower() in [x.lower() for x in subs]:
                return r, s
    return None


def stage_tasks(role, clerk=True):
    """ST2 (the owner, 2026-12-12: "how come sessions are still loading stages as tasks instead of their substeps as
    individual tasks?"): the tasks a role's session creates first, in order, as [(subject, metadata)]. Each substep is a
    task of its own ("Survey: intent", {"stage": "Survey", "substep": "intent"}); a stage with substeps is only their
    group label, never a task; a stage with none (a part's Build, most of the orchestrator's) is one task of its name."""
    subs = substeps(role, clerk)
    out = []
    for s in ROLE_STAGES.get(role) or ():
        if subs.get(s):
            out += [("%s: %s" % (s, x), {"stage": s, "substep": x}) for x in subs[s]]
        else:
            out.append((s, {"stage": s}))
    return out


def stage_line(role, clerk=True):
    """V1a/RS1/ST2: the first action of a role's session: one TaskCreate per substep (stage_tasks), in order, never a
    task for a stage that has substeps; the hook starts a stage from its substeps (hooks/task_sync.py)."""
    tasks = stage_tasks(role, clerk)
    if not tasks:
        return ""
    alone = [s for s, m in tasks if "substep" not in m]
    tail = ("; then your plan's Items (the form's `- item:` lines), one task each, right after the Build task"
            if role == "part" else "")
    own = (" A stage with no fixed substeps (%s) is one task of its name, metadata {\"stage\": \"<name>\"}." % ", ".join(alone)
           if alone and len(alone) < len(tasks) else
           " Each stage here has no fixed substeps: one task of its name, metadata {\"stage\": \"<name>\"}." if alone else "")
    return ("first, at turn 1: one TaskCreate per substep, in order, each its own task, subject \"<Stage>: <substep>\", "
            "metadata {\"stage\": \"<Stage>\", \"substep\": \"<substep>\"} (the tasks are listed below, one a line); a stage "
            "is a group label in that metadata, never a task of its own (a stage is never a piece).%s Your first substep "
            "task starts its stage on your post, a later stage starts when its first substep goes in progress, and the "
            "last substep ticked ends it%s" % (own, tail))


STAGE_LINE = stage_line("part")


def clerk_line(owner_talks, watching):
    """W2/A1f: the brief's first line when the owner talks on the board and no clerk is confirmed; '' otherwise."""
    if owner_talks != "board" or watching:
        return ""
    how = ("start it first (`kit.py guide sessions`)" if watching is False else
           "confirm it first: its \"board clerk ready, watching\" message, or start one")
    return ("FIRST: no clerk is confirmed and the owner talks on the board (`kit.owner_talks`: board): %s; launch "
            "nothing before it" % how)


def orchestrator(posts, open_comments=(), ready=(), rules=(), gap="", clerk=""):
    """The orchestrator's brief: his rules and decisions (R*, D*, every title), questions waiting on the owner, his
    unanswered comments, steps ready to land, held or blocked steps, and how much is not on the trunk (`gap`, H1)."""
    qs = [step_line(pid, p) for pid, p in _steps(posts) if _state.post_state(p) == "you"]
    cs = ["- " + _cut(c, WIDTH - 2) for c in open_comments]
    rd = [step_line(pid, posts[pid]) for pid in ready if isinstance((posts or {}).get(pid), dict)]
    hb = []
    for pid, p in _steps(posts):
        if _state.is_closed(p) or _state.post_state(p) == "you":
            continue
        bl = _blocked_by(p, posts)
        if _state.status(p) == _state.Status.HELD or bl:
            hb.append(step_line(pid, p, (" · waits on " + ", ".join(bl)) if bl else ""))
    out = ["# Brief: orchestrator (the detail: `kit.py resume --role orchestrator --section <heading>`)"]
    out += ([_cut(clerk, WIDTH + 100)] if clerk else []) + [REFLEX]   # RS1 item 6: the stages once, in resume's
    out += _section("Questions waiting on the owner", qs, "`kit.py resume --role orchestrator --section \"Open questions\"`")
    out += _section("The owner's unanswered comments", cs, "`kit.py open`")
    out += _section("Ready to land", rd, "`kit.py resume --role orchestrator --section \"Work not on the trunk\"`")
    out += _section("Held or blocked", hb, "`kit.py queue`")
    if gap:
        out.append(_cut(gap, WIDTH + 60))
    at = 2 if clerk else 1                            # the clerk line stays first, under the heading
    out[at:at] = owner_lines(rules, BRIEF_BYTES - _size(out))
    return "\n".join(out) + "\n"


def part(pid, p, train_goal="", modules=(), principles=(), rules=()):
    """A part's brief: its task, its train's goal, the modules it owns (carte), the owner's rules and decisions (R*, D*,
    every title, first claim on the bytes left), the other principles (what still fits), its audit's status."""
    p = p if isinstance(p, dict) else {}
    a = p.get("audit") if isinstance(p.get("audit"), dict) else {}
    out = [_cut("# Brief: part %s, post `%s`, train `%s`, status %s" % (
        p.get("part") or pid, pid, p.get("train") or "-", _state.status(p)), WIDTH + 40)]
    out.append("task: " + _cut(p.get("task") or p.get("title") or "(none: read your post)", 400))
    out.append("train goal: " + (_cut(train_goal, 200) if str(train_goal or "").strip() else "(none recorded)"))
    out.append("modules: " + (", ".join("`%s`" % m for m in list(modules)[:SHOWN]) or "(none named: `kit.py carte`)"))
    out.append(REFLEX)
    # RS1 item 6: the stage line is resume's "Your stages" alone (57450ed62 left CLI parts reading it twice)
    tail = []
    if str(a.get("at") or "").strip():
        tail.append("audit: saved %s (%d hits)" % (a.get("at"), (lambda h: len(h) if isinstance(h, (list, tuple)) else int(h or 0))(a.get("hits"))))
    else:
        tail.append("audit: not saved: `python3 -I .kit/kit.py audit %s --query '<rg pattern>'`, then `--save`" % pid)
    tail.append("detail: `python3 -I .kit/kit.py resume --role part --post %s`" % pid)
    pr = [ln for ln in principles if str(ln).strip() and not str(ln).startswith("#")][:PRINCIPLES]
    none = "principles: (none)" if not pr else "principles: %d, in the detail" % len(pr)
    rl = owner_lines(rules, BRIEF_BYTES - _size(out + tail + [none]))
    out += rl
    left = BRIEF_BYTES - _size(out + tail)
    got = ["principles:"]
    for ln in pr:
        nxt = got + ["- " + _cut(str(ln).lstrip("- "), WIDTH)]
        if _size(nxt) > left:
            break
        got = nxt
    out += got if len(got) > 1 else [none]
    return "\n".join(out + tail) + "\n"


def full(text, section=None):
    """The whole resume `text`, or its `## <section>` block (a heading that starts with `section`, case ignored)."""
    if not section:
        return text
    want = str(section).strip().lower().lstrip("#").strip()
    lines, out, on = text.split("\n"), [], False
    for ln in lines:
        if ln.startswith("#"):
            head = ln.lstrip("#").strip().lower()
            if on and ln.startswith("## "):
                break
            if ln.startswith("## ") and head.startswith(want):
                on = True
        if on:
            out.append(ln)
    return ("\n".join(out).rstrip("\n") + "\n") if out else "No section starts with %r.\n" % section
