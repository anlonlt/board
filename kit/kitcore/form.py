"""kitcore.form: the step's form (lead, verdict, bars, intent cases, handoff), the plain-words check, test runs read back, the found-since line, the tool cap (R18)."""
import hashlib
import os
import re
import time
import subprocess
from datetime import datetime, timedelta, timezone
from kitcore import common as _common
from kitcore import state as _state
from kitcore import goal_audit as _goal_audit
from kitcore.landing import K
from kitcore import memory as _memory
from kitcore import sessions as _sessions
from kitcore import guide as _guide
from kitcore import board_git as _board_git
from kitcore import posts as _posts
from kitcore import steps as _steps


# ---------------------------------------------------------------- the form: a step's result, filled in and sent by `done`
FORM_PARTS = ("lead", "verdict", "bars", "asked", "intent", "artifacts", "not_checked", "check", "breaks", "handoff", "body")
FORM_LISTS = ("bars", "artifacts", "not_checked")
_BLANK = re.compile(r"<fill[^>]*>")
# OW1: optional, never refused when left blank (`done` then says none was named)
WATCH_FILL = ("<fill: what later sessions must show once this lands, one line: `first <Tool> <k> | role part | sessions 3 | "
              "pass 3` or `no-breach <breach kind words> | role part | sessions 3`; or `none: <why>`>")


CODE_REVIEW_FILL = ("<fill: Claude Code's `/code-review` findings on your branch's diff, each `- fixed: ...` or `- not fixed: "
                    "...`, or `- none found`; needed when the step changes what every step shares (scripts/kit.py, "
                    "kit/kitcore/, kit/hook.py, kit/hooks/, install.py) or is a milestone>")
CLASS_FILL = "<fill: `<the failure's class>: <the shared code path fixed>`, which replaces the narrow fixes>"


def owed_sections(p):
    """D27 (class: a report field `done` asks for that the form never showed): every optional section `done` can ask of
    this step, as [(name, fill, after)], so the form shows it from the start, and again when it is asked later."""
    from kitcore import redo as _redo
    out = [("code_review", CODE_REVIEW_FILL, "body")]
    if _redo.class_fix_held(p):                          # D27: a class fix names its class and the shared path it fixed
        out.append(("class", CLASS_FILL, "watch"))
    return out


def add_owed(path, p):
    """The owed sections an existing form lacks, written in before `## body` (never over what is there): their names."""
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    have = set(re.findall(r"(?m)^## (\w+)[ \t]*$", text))
    new = [(k, fill) for k, fill, _ in owed_sections(p) if k not in have]
    if not new:
        return []
    add = "".join("## %s\n%s\n\n" % kv for kv in new)
    cut = re.search(r"(?m)^## body[ \t]*$", text)
    text = text[:cut.start()] + add + text[cut.start():] if cut else text.rstrip("\n") + "\n\n" + add
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    return [k for k, _ in new]


def form_path(pid):
    return os.path.join(K("ROOT"), ".kit", "run", "form", pid + ".md")


def form(pid, doing="", db_path=None):
    """`kit.py form <post>`: the step's result as a file with what the kit knows filled in; `kit.py done <post>` sends and
    checks it. `doing`: the step is in progress, in this session's name (turn 1). An existing form is never overwritten."""
    p = _posts._get_post(pid, db_path=db_path)
    if not p:
        return 1, "no post %s on the board" % pid
    out = []
    if doing:
        prj = "%s-%s" % (_posts._slug(_posts._kit_config().get("project") or "project"), _posts._slug(p.get("part") or pid, 24))
        fields = {"session_id": _sessions.whoami(prj), "status": "in progress", "body": doing, "started_at": _steps._now_z(), "heartbeat": _steps._now_z()}
        if not p.get("start_commit") and _posts._head_sha():
            fields["start_commit"] = _posts._head_sha()     # LG3: where the step starts, for done's `breaks: revert`; never moved
        ok = _steps._board_write("update", "posts", pid, fields)
        out.append("post: in progress, yours" if ok else "post: NOT updated (is the board server running?)")
    _guide.pieces_file(pid, p)
    path, rel = form_path(pid), os.path.relpath(form_path(pid), K("ROOT"))
    if os.path.isfile(path):
        added = add_owed(path, p)                        # D27: a field asked since the form was made shows in it
        return 0, "\n".join(out + (["%s: added %s (now asked of this step): fill %s" % (
            rel, ", ".join("`## %s`" % k for k in added), "them" if len(added) > 1 else "it")] if added else []) +
            ["%s exists: fill it, then `python3 -I .kit/kit.py done %s`" % (rel, pid)])
    asked = []
    for s in [str(x) for x in _posts._as_list(p.get("sources"))]:
        c = _posts._get_comment(s, db_path=db_path)
        if c and c.get("from") == "owner" and not c.get("like"):
            asked.append("- %s: %s" % (s, re.sub(r"\s+", " ", str(c.get("text") or "")).strip()))
    ids = " ".join("(asked %s)" % a[2:].split(":")[0] for a in asked)
    test = _memory._test_command()
    say = {
        "lead": "<fill: what he must know or do, 1 to 3 sentences in his words: what changed for him; done refuses a file name, hash, command or `code` here and in the verdict>",
        "verdict": "<fill: ONE plain sentence that answers the task, at most 240 characters>",
        "bars": "- <fill: one measured number a line, with its denominator or reference: 41 of 50 takes> %s" % ids,
        "asked": "\n".join(asked) or "(nothing of his named as this step's source)",
        "intent": seeded_intent(p),
        "artifacts": "- auto",
        "not_checked": "- <fill: what you did NOT check, or: nothing left unchecked>",
        "check": "<fill: one command that passes only if the task is done%s>" % ("" if test.startswith("(") else "; the project's tests: " + test),
        "breaks": "<fill: a command that plants a fault so that check fails, or `revert`, or `manual: what the review does`>",
        "handoff": "<fill: what the next step needs from yours>",
        "body": "<fill: the rest, under ### headings (they fold). Picture ![what](path.png), diagram a mermaid block, audio its path in a "
                "code span. A choice for him is not here: kit.py ask>"}
    parts = list(FORM_PARTS)
    ask = contribution_ask(p)
    if ask:                                              # P5.2: what the step adds to a pillar, asked once pillars exist
        say["contribution"] = ask
        parts.insert(parts.index("handoff") + 1, "contribution")
    say["watch"] = WATCH_FILL                           # OW1: optional, before the body
    parts.insert(parts.index("body"), "watch")
    for k, fill, before in owed_sections(p):             # D27: every field done can ask, shown from turn 1
        say[k] = fill
        parts.insert(parts.index(before), k)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("Replace each <fill...>, keep the ## lines (artifacts `auto`: the files your branch changes). Then: python3 -I .kit/kit.py done %s (it sends this and checks it).\n\n%s" % (
            pid, "".join("## %s\n%s\n\n" % (k, say[k]) for k in parts)))
    return 0, "\n".join(out + ["%s: fill it as you go, then `python3 -I .kit/kit.py done %s`" % (rel, pid)])


def _memory_dir():
    from kitcore import landing as _landing
    return os.path.join(K("ROOT"), _landing._memory_rel())


def contribution_ask(p):
    """P5.2: the form's `## contribution` line ('' while the project has no pillars.md), naming the pillar the step's
    train serves when one is known."""
    from kitcore import pillars as _pillars
    data = _pillars.load(_memory_dir())
    if data is None:
        return ""
    pil = _pillars.train_pillar(_steps._all_posts(), data, (p or {}).get("train")) if (p or {}).get("train") else ""
    return ("<fill: `<pillar>: strengthens|repairs|extends: <what it added, one line>`; a fix is `repairs` on the pillar "
            "it repairs; pillars: %s%s>" % (", ".join(x["id"] for x in _pillars.active(data)),
                                             "; this train's: %s" % pil if pil else ""))


def read_contribution(got):
    """(contribution or None, errors) from a form's sections: asked once pillars.md exists, checked against it."""
    from kitcore import pillars as _pillars
    md = _memory_dir()
    have = _pillars.load(md) is not None
    raw = got.get("contribution")
    if raw is None or not raw.strip():
        return None, (["form: `## contribution` is missing: `<pillar>: strengthens|repairs|extends: <what it added>` "
                       "(pillars: `kit.py pillars`)"] if have else [])
    if _BLANK.search(raw):
        return None, ["form: `## contribution` still has <fill...>"] if have else []
    c, why = _pillars.parse_contribution(raw)
    if c is None:
        return None, ["form: `## contribution`: %s" % why]
    why = _pillars.check_contribution(md, c)
    return (None, ["form: `## contribution`: %s" % why]) if why else (c, [])


def _guide_open(p):
    from kitcore import guide
    return guide.pieces_open(p)


def seeded_intent(p):
    """mb-intent-1455 (D8: prebake, never a new refusal): the intent starts from the post: its title as the goal, one
    case per open piece of its task list; what only the part can say ([outside], real data, findings) stays to fill.
    No pieces: the plain template (INTENT_FILL)."""
    rows = [x for x in _guide_open(p) if x.get("title")]
    if not rows:
        return INTENT_FILL
    lines = ['goal: "%s" <fill: his own words, from the task, the train goal and his comments>' % str(p.get("title") or "").strip()]
    lines += ["- I%d: %s <fill: the case he would expect to work, one line>" % (i, re.sub(r"\s+", " ", str(x["title"]))[:120])
              for i, x in enumerate(rows, 1)]
    lines += ["- I%d [outside]: <fill: a case your mechanism would NOT cover>" % (len(rows) + 1),
              "- found: <fill: what you measured before writing this>",
              "- rule: <fill: a rule of the project's that bears on the task, `- rule: <file>: <the rule>`>",
              "real: <fill: the live board, the real project, or none: why>"]
    return "\n".join(lines)


def read_form(text):
    """(fields, errors) of a form. The body is everything after its `## body` line."""
    cut = re.search(r"(?m)^## body[ \t]*$", text)
    head, body = (text[:cut.start()], text[cut.end():].strip()) if cut else (text, "")
    cr = re.search(r"(?ms)^## code_review[ \t]*\n(.*?)(?=^## \w+[ \t]*$|\Z)", body)
    if cr:                                     # N4: a code_review written after `## body` is still the field
        head, body = head + "## code_review\n" + cr.group(1), (body[:cr.start()] + body[cr.end():]).strip()
    got = {k: v.strip() for k, v in re.findall(r"(?ms)^## (\w+)[ \t]*\n(.*?)(?=^## \w+[ \t]*$|\Z)", head)}
    got["body"] = body
    err = ["form: `## %s` is missing" % k for k in FORM_PARTS if not got.get(k)]
    err += ["form: `## %s` still has %s" % (k, _BLANK.search(got[k]).group(0)[:40] + "...") for k in FORM_PARTS if _BLANK.search(got.get(k) or "")]
    if err:
        return None, err
    items = lambda t: [re.sub(r"^[-*]\s+", "", x).strip() for x in re.split(r"(?m)^(?=[-*]\s)", t) if x.strip()]  # noqa: E731
    f = {k: items(got[k]) if k in FORM_LISTS else got[k] for k in ("verdict", "bars", "artifacts", "not_checked", "check", "breaks", "handoff")}
    for k in ("check", "breaks"):
        f[k] = re.sub(r"\A```\w*\n(.*?)\n?```\Z", r"\1", f[k], flags=re.S).strip()
        if re.match(r"\A`[^`\n]+`\Z", f[k]):
            f[k] = f[k][1:-1]
    if "auto" in f["artifacts"]:                              # the files this branch changes, known when it is sent
        skip = ("docs/prompts/", ".kit/", ".claude/", ".agents/")
        f["artifacts"] = [x for x in f["artifacts"] if x != "auto"] + [
            x for x in _memory._changed_files() if not x.startswith(skip) and x not in f["artifacts"] and os.path.isfile(os.path.join(K("ROOT"), x))]
    if got.get("code_review") and not _BLANK.search(got["code_review"]):   # N4: /code-review's findings, `- none found`
        f["code_review"] = items(got["code_review"])
    if got.get("watch") and not _BLANK.search(got["watch"]):     # OW1, optional: the job's outcome watch
        from kitcore import watch as _watch
        w, why = _watch.parse(got["watch"])
        if why:
            return None, ["form: `## %s`" % why]
        if w:
            f["watch"] = dict(w, since=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                              session=str(os.environ.get("CLAUDE_CODE_SESSION_ID") or ""))
    if got.get("fixes") and not _BLANK.search(got["fixes"]):     # M10, optional: `<kind>: <what was broken>`
        f["fixes"] = re.sub(r"\s+", " ", got["fixes"]).strip()
    if got.get("class") and not _BLANK.search(got["class"]):     # D27, asked of a class fix: `<class>: <shared path>`
        f["class"] = re.sub(r"\s+", " ", got["class"]).strip()
    contrib, cerr = read_contribution(got)                    # P5.2: recorded on its pillar at land
    if cerr:
        return None, cerr
    if contrib:
        f["contribution"] = contrib
    if got.get("intent") and not _BLANK.search(got["intent"]):   # CL76: parsed here, judged by `done` (check_intent)
        f["intent"] = parse_intent(got["intent"])
    f["verdict"] = re.sub(r"\s+", " ", f["verdict"])
    f["body"] = got["lead"] + "\n\n" + got["body"]
    if f.get("code_review"):                                   # N4: the findings show on the post, under their heading
        f["body"] += "\n\n### Code review (Claude Code's /code-review, N4)\n" + "\n".join("- " + x for x in f["code_review"])
    asked = [re.match(r"([\w.-]+):\s*(.+)", x, re.S) for x in items(got["asked"]) if not x.startswith("(nothing")]
    if any(m is None for m in asked):
        return None, ["form: `## asked`: each line is `- <his comment's id>: <his words>`"]
    if asked:
        f["asked"] = [{"id": m.group(1), "quote": re.sub(r"\s+", " ", m.group(2)).strip()} for m in asked]
    return f, []


def send_form(pid):
    """The filled form onto the post, once for each state of it: errors, or [] (also when there is no form)."""
    path = form_path(pid)
    if not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    key = hashlib.sha256(text.encode("utf-8")).hexdigest()
    try:
        with open(path + ".sent", encoding="utf-8") as fh:
            if fh.read().strip() == key:
                return []
    except OSError:
        pass
    f, err = read_form(text)
    if err:
        return err
    if f.get("intent"):
        f["intent"] = stamp_intent(f["intent"], (_posts._get_post(pid) or {}).get("intent"))
    if not _steps._board_write("update", "posts", pid, f):
        return ["form: the board did not take it (is the board server running?)"]
    with open(path + ".sent", "w", encoding="utf-8") as fh:
        fh.write(key)
    return []


_TECH = re.compile(r"`[^`\n]+`|\b(?=[0-9a-f]*\d)(?=[0-9a-f]*[a-f])[0-9a-f]{7,40}\b|[\w./-]*\w\.(?:py|js|cjs|mjs|ts|tsx|jsx|css|html|md|sh|json|yml|yaml|toml|kt)\b")
_PRODUCT = re.compile(r"\b(?:Node|Next|Nuxt|Vue|Three|Chart|Express|Ember|Backbone|Socket|D3|P5|Pixi|Paper)\.js\b")   # CL41: a name, not a file
_MEDIA = re.compile(r"`[^`\n]+\.(?:wav|mp3|ogg|m4a|flac|mp4|webm|png|jpe?g|gif|svg|webp)`", re.I)



def plain_notes(p):
    """P3.1c (CL9b's, restored; DESIGN-PRINCIPLES §9): what in a post's first words is for agents, not for him: errors.
    A name he used himself (the title, his quoted words), a link's target, a product name and a picture or a sound to
    open are not."""
    out = []
    lead = re.split(r"(?m)^#{1,4} ", str(p.get("body") or ""), maxsplit=1)[0]
    lead = re.sub(r"(?ms)^\s*```mermaid.*?^\s*```\s*$", "", lead)
    his = " ".join([str(p.get("title") or "")] + [str(a.get("quote") or "") for a in _posts._as_list(p.get("asked"))
                                                  if isinstance(a, dict)]).lower()
    for k, t in (("verdict", str(p.get("verdict") or "")), ("lead", lead)):
        t = re.sub(r"!\[[^\]]*\]\([^)]*\)|\]\([^)]*\)|https?://\S+", " ", _PRODUCT.sub(" ", _MEDIA.sub(" ", t)))
        hit = [h for h in dict.fromkeys(_TECH.findall(t)) if h.strip("`").strip().lower() not in his]
        if hit:
            out.append("%s: he reads this first, and it names %s: say what that does for him in plain words, the name "
                       "goes under a heading of the body" % (k, ", ".join(hit)[:120]))
    return out

def _mirror_path():
    mp = (K("CONFIG").get("mirror") or {}).get("path")
    from kitcore import common as _cm
    base = _cm.main_checkout(K("ROOT"))
    return os.environ.get("KIT_MIRROR") or (os.path.join(base, mp) if mp else os.path.join(os.path.dirname(base), "board-mirror"))


def git_copy_has(pid, p, strip, m=None):
    """CL51: done on a computer: the post as the local board has it is in the board's git copy (board-mirror); if not,
    it is kept there now (`kit.py keep`, what end_session does) and read again. [] when it is there, or when this clone
    has no git copy (said by `resume`); else why not."""
    m = m or _mirror_path()
    f = os.path.join(m, "board", "posts", pid + ".json")
    if not os.path.isdir(os.path.join(m, "board")):
        return []
    if strip(_board_git._read_json(f)) == strip(p):
        return []
    txt, ok = _guide.keep(m)
    if strip(_board_git._read_json(f)) == strip(p):
        return []
    return ["the post is not in the board's git copy yet (%s): `python3 -I .kit/kit.py keep` said: %s; then done again"
            % (K("BRANCH"), (txt or "nothing")[-200:])]


def _step_changed(root):
    """M3: the files this step changed: its commits since it left the trunk, and what is not committed yet. None when
    there is no trunk to compare with (a repo with no trunk ref, the trunk itself)."""
    g = lambda *a: _common.git(*a, cwd=root, timeout=60)  # noqa: E731  (B1)
    trunk = _common.trunk()
    try:
        if g("rev-parse", "--abbrev-ref", "HEAD").stdout.strip() == trunk:
            return None
        base = ""
        for ref in ("origin/" + trunk, trunk):
            r = g("merge-base", "HEAD", ref)
            if r.returncode == 0 and r.stdout.strip():
                base = r.stdout.strip()
                break
        if not base:
            return None
        names = g("diff", "--name-only", base, "HEAD").stdout.splitlines()
        names += g("diff", "--name-only", "HEAD").stdout.splitlines()
        names += g("ls-files", "--others", "--exclude-standard").stdout.splitlines()
    except (OSError, subprocess.SubprocessError):
        return None
    return sorted({n.strip() for n in names if n.strip()})


def _step_base(root, head=None):
    """The commit this step left the trunk at (merge-base of HEAD, or `head`, and the trunk); None when on trunk or missing."""
    trunk = _common.trunk()
    if head is None:
        r = _common.git("rev-parse", "--abbrev-ref", "HEAD", cwd=root or K("ROOT"))
        if r.returncode == 0 and r.stdout.strip() == trunk:
            return None
    for ref in ("origin/" + trunk, trunk):
        r = _common.git("merge-base", head or "HEAD", ref, cwd=root or K("ROOT"))
        if r.returncode == 0 and r.stdout.strip():
            return r.stdout.strip()
    return None


def parser_commands_src(src):
    """{command: [its actions] or None} of a kit.py's argparse, read from its source (no import: the trunk's copy too).
    An action is a positional `action` with choices, or a subcommand's own subparsers; `argv[0] == "x"` before the
    parser (kit.py usage) counts as a command."""
    import ast
    try:
        tree = ast.parse(src or "")
    except SyntaxError:
        return {}
    nodes = sorted((n for n in ast.walk(tree) if isinstance(n, (ast.Assign, ast.Call, ast.Compare))),
                   key=lambda n: (n.lineno, n.col_offset, 0 if isinstance(n, ast.Assign) else 1))
    top, cmds, subs, cap = set(), {}, {}, {}

    def meth(c, name):
        return isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == name \
            and isinstance(c.func.value, ast.Name)

    def first_str(c):
        return c.args[0].value if c.args and isinstance(c.args[0], ast.Constant) and isinstance(c.args[0].value, str) else None

    def aliases_of(c):
        for k in c.keywords:
            if k.arg == "aliases" and isinstance(k.value, (ast.List, ast.Tuple)):
                return [e.value for e in k.value.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
        return []

    alias_map = {}
    for n in nodes:
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            t, v = n.targets[0].id, n.value
            if meth(v, "add_subparsers"):
                if any(k.arg == "dest" and getattr(k.value, "value", None) == "cmd" for k in v.keywords):
                    top.add(t)
                elif v.func.value.id in cmds:
                    subs[t] = cmds[v.func.value.id]
            elif meth(v, "add_parser") and v.func.value.id in top and first_str(v):
                cmds[t] = first_str(v)
                for al in aliases_of(v):
                    alias_map[al] = first_str(v)
        elif isinstance(n, ast.Call):
            if meth(n, "add_parser") and first_str(n):
                owner = n.func.value.id
                if owner in top:
                    cap.setdefault(first_str(n), None)
                    for al in aliases_of(n):
                        alias_map[al] = first_str(n)
                elif owner in subs:
                    cap[subs[owner]] = (cap.get(subs[owner]) or []) + [first_str(n)]
            elif meth(n, "add_argument") and n.func.value.id in cmds and first_str(n) == "action":
                for k in n.keywords:
                    if k.arg == "choices" and isinstance(k.value, (ast.List, ast.Tuple)):
                        cap[cmds[n.func.value.id]] = [e.value for e in k.value.elts if isinstance(e, ast.Constant)]
        elif isinstance(n, ast.Compare) and isinstance(n.left, ast.Subscript) and len(n.comparators) == 1:
            s, c = n.left.slice, n.comparators[0]
            if isinstance(s, ast.Constant) and s.value == 0 and isinstance(c, ast.Constant) and isinstance(c.value, str) \
                    and isinstance(n.left.value, ast.Name) and "argv" in n.left.value.id and re.match(r"^[a-z][\w-]*$", c.value):
                cap.setdefault(c.value, None)
    for al, target in alias_map.items():
        cap.setdefault(al, cap.get(target))
    return cap


# ---------------------------------------------------------------- CL76: intent first, tested from the intent
# The owner, 2026-11-27: "Every part needs to extrapolate, needs to stress test the shit out of things, needs to get the
# idea of what I'm saying." R6 tested what it built (links by names, `after`, shared files) and missed the plain case he
# meant (two steps on one subject naming nothing in common). So a part writes, on its post and before any code, his goal
# in his words and at least 3 cases beyond the literal task, one of them marked [outside] (its likely mechanism would not
# cover it); tests named for each case (`test_I1_...`) and a stress variant (`test_stress_I1_...`), run by the post's
# check (CL80); `done` refuses what is missing.
# measured: 2026-12-04, the intents on the board hold p50 6 cases, 2 of 60 hold 3 (board posts' intent): 3 is the
# least a real intent held (a literal case, one beyond, one [outside])
INTENT_MIN_CASES = 3
INTENT_FILL = ("<fill (`done` sends it with the form): his goal in his own words, then at least 3 cases "
               "beyond the literal task that he would expect to work, one marked [outside] (your likely mechanism would NOT "
               "cover it), then the real-data case:\n"
               "goal: \"<his words>\"\n- I1: <case>\n- I2: <case>\n- I3 [outside]: <case>\n- I4: <case> | not covered: <why the plan "
               "leaves it>\n- I5 [goal]: <his goal itself, tested on real data: the live board, this repo, Harmonize, the French "
               "repo; never only a fixture the step built>\nreal: <the live board, the real project... or none: why>\n"
               "Tests named test_I1_... and test_stress_I1_... (an adversarial variant), run by your check; a hand-only "
               "case: `| manual: <what the review does>`>")
_INTENT_CASE = re.compile(r"^[-*]\s*(I\d+)\s*((?:\[(?:outside|goal)\]\s*)*)\s*[:.)-]\s*(.+)$", re.I)


def parse_intent(text):
    """{goal, cases: [{id, text, outside, not_covered}], real, found} of a form's `## intent` (lenient: `done` judges it).
    `found`: the part's own findings before the intent (`- found: ...`, the owner 2026-12-04: reflect, do not only fill)."""
    goal, real, cases, found, rules, items = "", "", [], [], [], []
    for line in str(text or "").splitlines():
        s = line.strip()
        m = _INTENT_CASE.match(s)
        it = re.match(r"(?i)[-*]\s*item\s*:\s*(.+)$", s)
        if it:                                                    # V1a: the plan, its Items in order
            parts = [x.strip() for x in it.group(1).split("|")]
            cs = next((x.split(":", 1)[1] for x in parts[1:] if x.lower().startswith("cases")), "")
            ts = next((x.split(":", 1)[1].strip() for x in parts[1:] if x.lower().startswith("test")), "")
            items.append({"title": parts[0], "cases": re.findall(r"\bI\d+\b", cs.upper()), "test": ts})
        elif m:
            body = m.group(3).strip()
            nc = re.search(r"(?:^|\|)\s*not covered\s*:\s*(.*)$", body, re.I)
            mn = None if nc else re.search(r"(?:^|\|)\s*manual\s*:\s*(.*)$", body, re.I)   # CL80: a hand-only step covers it
            cut = nc or mn
            cases.append({"id": m.group(1).upper(), "text": body[:cut.start()].strip(" |") if cut else body,
                          "outside": "outside" in (m.group(2) or "").lower(), "not_covered": nc.group(1).strip() if nc else None,
                          "manual": mn.group(1).strip() if mn else None})
            if "goal" in (m.group(2) or "").lower():
                cases[-1]["goal"] = True                          # G1: the case that tests his goal itself, on real data
        elif re.match(r"(?i)goal\s*:", s):
            goal = s.split(":", 1)[1].strip()
        elif re.match(r"(?i)real\s*:", s):
            real = s.split(":", 1)[1].strip()
        elif re.match(r"(?i)[-*]\s*found\s*:", s):
            found.append(s.split(":", 1)[1].strip())
        elif re.match(r"(?i)[-*]\s*rules?\s*:", s):
            rules.append(s.split(":", 1)[1].strip())
        elif cases and s and not s.startswith(("-", "*")):
            cases[-1]["text"] += " " + s                          # a case written over two lines
    return {"goal": goal, "cases": cases, "real": real, "found": found, "rules": rules, "items": items}


def plan_errors(p):
    """V1a: the plan's Items (`- item: <title> | cases: I1 I2 | test: <name>` under `## intent`), each a piece of the post
    that is done, each naming cases the intent has. [] when the form has no plan (the pieces alone are checked)."""
    it = p.get("intent") if isinstance(p.get("intent"), dict) else {}
    items = it.get("items") or []
    ids = {c["id"] for c in _intent_cases(it)} if it else set()
    rows = [x for x in (p.get("subtasks") or []) if isinstance(x, dict)]
    err = []
    for x in items:
        t = str(x.get("title") or "").strip().lower()
        hit = next((r for r in rows if str(r.get("title") or "").strip().lower() == t), None) or next(
            (r for r in rows if len(t) >= 24 and str(r.get("title") or "").strip().lower().startswith(t)), None)
        if not hit:
            err.append("plan: item %r is no piece of the post: a TaskCreate with its title makes it one" % x.get("title"))
        elif str(_state.row_status(hit) or "") not in ("done", "dropped"):
            err.append("plan: item %r is not ticked (piece %s is %s)" % (x.get("title"), hit.get("n"), _state.row_status(hit) or "open"))
        if not x.get("cases"):
            err.append("plan: item %r names no case (`| cases: I1`)" % x.get("title"))
        for c in x.get("cases") or []:
            if c not in ids:
                err.append("plan: item %r names %s, which the intent has not" % (x.get("title"), c))
    return err


# R18 (the owner, 2026-12-04: "Then measure what size actually fits, don't guess"): what a session can read in one
# call. measured: CU1, 2026-12-04, this repo's web session (Claude Code's Bash tool): 29,991 characters of output came
# back inline whole; 39,900 came back as a 2,000-character preview and a file the session must Read in parts.
# The tool's documented default cap (BASH_MAX_OUTPUT_LENGTH) is 30,000 characters. A resume bar over it is refused
# (tests/test_cu1_one_pass.py::R18Measured).
TOOL_OUTPUT_FITS_CHARS = 30000


def stamp_intent(new, old):
    """The intent with its dates: `at` is when an intent was first on the post (kept across edits), `updated_at` the last change."""
    old = old if isinstance(old, dict) else {}
    keep = lambda d: {k: d.get(k) for k in ("goal", "cases", "real")}  # noqa: E731
    out = dict(new)
    out["at"] = old.get("at") or _steps._now_z()
    out["updated_at"] = old.get("updated_at") or out["at"]
    if old and keep(old) != keep(new):
        out["updated_at"] = _steps._now_z()
    return out


_NOT_CODE = ("docs/", ".kit/", ".board/", ".claude/", ".agents/")


def _since_base(root, since):
    """A part that works on the trunk itself: its base is the parent of its first commit after `since` (the step's start);
    HEAD when it has committed nothing since."""
    start = _iso_utc(since)
    if not start:
        return None
    # strictly after the start: a trunk commit made in the very second the step started is not the step's
    r = _common.git("rev-list", "--first-parent", "--reverse", "--since=%s" % (start + timedelta(seconds=1)).strftime("%Y-%m-%d %H:%M:%S +0000"), "HEAD", cwd=root or K("ROOT"))
    first = (r.stdout or "").split()
    if r.returncode != 0:
        return None
    if not first:
        h = _common.git("rev-parse", "HEAD", cwd=root or K("ROOT"))
        return h.stdout.strip() if h.returncode == 0 else None
    par = _common.git("rev-parse", "-q", "--verify", first[0] + "^", cwd=root or K("ROOT"))
    if par.returncode != 0:                              # the repo's first commit is the step's: compare with nothing
        e = _common.git("hash-object", "-t", "tree", "/dev/null", cwd=root or K("ROOT"))
        return e.stdout.strip() if e.returncode == 0 else None
    return par.stdout.strip()


_TEST_NAME = re.compile(r"(?:^|/)(?:tests?|__tests__)/|(?:^|/)test[_.-][^/]*$|[_.-](?:test|spec)\.\w+$")


def is_test_file(rel):
    """A file of tests by its path: under tests/ or test/, or named test_*, *_test.*, *.test.*, *.spec.* (CL80: what
    `breaks: revert` keeps; run_all_tests.py is not one)."""
    rel = str(rel).replace(os.sep, "/")
    return not rel.startswith(_NOT_CODE) and bool(_TEST_NAME.search(rel))


def _code_predates_intent_rule(root, since=None, marker="def check_intent(", head="HEAD"):
    """True when this step's first code commit landed before CL76 existed in the repo's kit (so a mid-flight step that
    backfills intent and tests is not permanently blocked by a retroactive timestamp check). `marker`: the rule's own
    function (G1: `def goal_test(`), so a later rule is judged the same way."""
    base = _step_base(root) or _since_base(root, since)
    if not base:
        return False
    r = _common.git("log", "--first-parent", "--no-merges", "--format=%H", "%s..%s" % (base, head), "--", ".",
                 *[":!%s" % d.rstrip("/") for d in _NOT_CODE], cwd=root or K("ROOT"))
    shas = [s.strip() for s in (r.stdout or "").splitlines() if s.strip()]
    if not shas:
        return False
    parent = shas[-1] + "^"
    for path in ("scripts/kit.py", ".kit/kit.py"):
        show = _common.git("show", "%s:%s" % (parent, path), cwd=root or K("ROOT"))
        if show.returncode == 0 and show.stdout:
            return marker not in show.stdout
    return False


def _iso_utc(s):
    try:
        return datetime.fromisoformat(str(s).replace("Z", "+00:00")).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


# The owner, 2026-12-04: an intent first written from now on carries the part's own findings (`- found:`); older
# intents are judged as they were written.
FOUND_SINCE = "2026-12-04T08:00:00Z"


def check_intent(p, root=None, code_at=None):
    """CL76: errors for a post whose intent is missing or thin. Whether each case is tested is judged from the check's run
    (intent_coverage, CL80). `code_at`: "" judges it as new (the G1 [goal] rule applies whatever the branch's age).
    P2.2: what comes before the code is the audit (`kit.py audit`, stage_gate), so the intent's date is no longer judged."""
    if root is None:
        root = K("ROOT")
    pid = p.get("_id") or "<post>"
    how = ("write `## intent` in the form (`.kit/run/form/%s.md`): his goal in his words, at least %d cases beyond the literal task "
           "(I1, I2, ...; one marked [outside]: what your mechanism would not cover) and `real:`; `done` sends it with the "
           "form" % (pid, INTENT_MIN_CASES))
    it = p.get("intent") if isinstance(p.get("intent"), dict) else None
    if not it or not (it.get("goal") or it.get("cases")):
        return ["intent: missing: the post never said what he meant beyond the literal task, so nothing tested it. " + how]
    err = []
    cases = _intent_cases(it)
    if not str(it.get("goal") or "").strip():
        err.append("intent: no `goal:` line (his goal in his own words, from the task, the train goal and his comments)")
    if len(cases) < INTENT_MIN_CASES:
        err.append("intent: %d case(s); at least %d that he would expect to work beyond the literal task" % (len(cases), INTENT_MIN_CASES))
    if cases and not any(c.get("outside") for c in cases):
        err.append("intent: no case marked [outside]: name one your likely mechanism would NOT cover (R6 tested only the "
                   "links it built and missed the plain case)")
    if not str(it.get("real") or "").strip():
        err.append("intent: no `real:` line (the real data case: the live board, the real project; or `none: <why>`)")
    if not [x for x in (it.get("found") or []) if str(x).strip()] and str(it.get("at") or "9") >= FOUND_SINCE:
        err.append("intent: no `- found:` line: reflect before the intent (the owner, 2026-12-04; EM5 wrote 6 cases a minute "
                   "after launch and measured nothing): where the goal came from, your own measure of the problem, what a "
                   "reviewer would ask (the bar a test checks, open work your change could hide, a text rule that must be a "
                   "refusal in code, the same problem elsewhere); each finding a `- found: ...` line under `## intent`")
    if not [x for x in (it.get("rules") or []) if str(x).strip()] and str(it.get("at") or "9") >= FOUND_SINCE:
        err.append("intent: no `- rule:` line (prompt step 0): the project's rules that bear on this task (CLAUDE.md, "
                   "AGENTS.md and what they name), one `- rule: <file>: <the rule>` line each, or `- rule: none: <why>`")
    ids = [c["id"] for c in cases]
    dup = sorted({i for i in ids if ids.count(i) > 1})
    if dup:
        err.append("intent: case id(s) used twice: %s" % ", ".join(dup))
    since = p.get("started_at") or p.get("launched_at")
    if cases and all(c.get("not_covered") for c in cases):
        err.append("intent: every case is `not covered`: the plan covers none of what he meant; test at least one")
    goals = [c for c in cases if c.get("goal")]
    if not goals and cases and _goal_audit.goal_case_required(root) and (code_at == "" or not _code_predates_intent_rule(root, since, _goal_audit.GOAL_RULE)):
        err.append("intent: no case marked [goal]: one case tests his goal itself on real data (the live board, this repo, "
                   "Harmonize or the French repo; an agent doing one of his real tasks when the step is for agents), never only "
                   "a fixture the step built: `- I<n> [goal]: <case>`, a test test_I<n>_... that reads that data, then "
                   "`python3 -I .kit/kit.py goal-test %s` (G1: MAP1 passed done on its own fixtures and failed him)" % pid)
    for c in goals:
        if c.get("not_covered") is not None or c.get("manual") is not None:
            err.append("intent: %s is the [goal] case and says `%s`: his goal is the one case a run must prove, on real data" % (
                c["id"], "not covered" if c.get("not_covered") is not None else "manual"))
    for c in cases:
        if c.get("not_covered") == "":
            err.append("intent: %s says `not covered` without a reason: say why the plan leaves it, or test it" % c["id"])
        elif c.get("manual") == "":
            err.append("intent: %s says `manual:` without what the review does by hand (a browser or Microsoft 365 step: "
                       "what to open, what to see)" % c["id"])
    return err


def _intent_cases(it):
    return [c for c in _posts._as_list((it or {}).get("cases")) if isinstance(c, dict) and c.get("id")]


# ---------------------------------------------------------------- CL80: a case counts when its named test RUNS
# Review CR-cl76-posthoc: check_intent matched ids in the lines a step added to test files, so a comment `# I1 stress I1`
# passed and `done` never read the post's check. Now a case counts only when a test whose NAME carries I<n> (and another
# carrying stress_I<n>) is run by the post's own `check`, read from its verbose output, and passes; at least one stress
# test is seen failing once `breaks` is applied; a test that passes but proves nothing (a `pass` body, only `assert True`)
# does not count; a hand-only case is covered by `| manual: <what the review does>` on its line.
_UT_HEAD = re.compile(r"^(test\w*) \(([\w.]+)\)", re.M)                          # unittest -v
_UT_BAD = re.compile(r"^(?:FAIL|ERROR|UNEXPECTED SUCCESS): (test\w*) \(([\w.]+)\)", re.M)
_UT_STATUS = re.compile(r" \.\.\. (ok|FAIL|ERROR|skipped|expected failure|unexpected success)\b|^(ok|FAIL|ERROR)$", re.M)
_PY_TEST = re.compile(r"^(\S+?\.py)::(?:([\w:]+)::)?(test\w*)(?:\[[^\]\n]*\])? (PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS)\b", re.M)
_TAP = re.compile(r"^\s*(not ok|ok) \d+ - (.+?)(?:\s+#\s*(SKIP|TODO)\b.*)?$", re.M)   # node --test, TAP


def _carries(name, cid):
    return bool(re.search(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(cid), name))


def _stress_of(name, cid):
    return bool(re.search(r"(?<![A-Za-z0-9])(?i:stress)[_\s-]*%s(?![A-Za-z0-9])" % re.escape(cid), name))


def cases_line(p, text):
    """CA2 (mb-intent-1455, D8: no new refusal; R8: never a bare OK): how many of the post's intent cases a test carrying
    the case's id ran and passed in `text` (a run's verbose output): "cases: 2 of 5 proved ...", "0 cases checked: ..."."""
    from kitcore import hollow
    cases = _intent_cases(p.get("intent") if isinstance(p.get("intent"), dict) else None)
    if not cases:
        return "0 cases checked: the post has no intent cases"
    passed = [v["name"] for v in hollow.test_results(text).values() if v.get("result") == "pass"]
    proved = [c["id"] for c in cases if any(_carries(n, c["id"]) for n in passed)]
    rest = [c["id"] for c in cases if c["id"] not in proved]
    return "cases: %d of %d proved by a named test that ran and passed%s" % (
        len(proved), len(cases), ("; not by a run here: %s" % ", ".join(rest[:10])) if rest else "")


def _test_files(root):
    out = []
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if not d.startswith(".") and d not in ("node_modules", "__pycache__")]
        out += [os.path.relpath(os.path.join(dp, f), root).replace(os.sep, "/") for f in fns if f.endswith(".py")]
    return out


# CL87: what a test can name without reaching the project's code (review CR-train-reviews-4's probe: a file exists,
# `x = True; assert x`, a letter in the file's name). unittest's own methods on self are its asserts and plumbing.
_TEST_PLUMBING = {"self", "cls", "__file__", "__name__"}
_UNITTEST_SELF = re.compile(r"^(?:assert\w*|fail\w*|skipTest|subTest|addCleanup|maxDiff|id|shortDescription)$")


