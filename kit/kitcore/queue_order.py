"""kitcore.queue_order: the queue's order, holds and pauses, the trunk's messages, unacted reviews and hand-overs (P3.4b: a
piece of kit.py made a real module, named so it is never the standard library's queue; names of kit.py and its pieces
are read through landing.K(), so a test's patch of kit.<name> is seen)."""
import fnmatch
import json
import os
import re
import urllib.request
import urllib.parse
import urllib.error
from datetime import datetime, timedelta, timezone
from kitcore import common as _common
from kitcore import state as _state
from kitcore.landing import K
from kitcore import launch as _launch
from kitcore import sessions as _sessions
from kitcore import config_sync as _config_sync
from kitcore import index as _index
from kitcore import board_git as _board_git
from kitcore import posts as _posts
from kitcore import steps as _steps


# ---------------------------------------------------------------- R6: the queue, re-ranked at each new step
# The owner, 2026-11-26: every new step is measured against every open step, for its place in the queue and for what can
# run beside it; never ordered by date. On 11-26 M5 to M8 (features) were launched while CL51 waited, and CL51's bug then
# overwrote 11 posts. Facts per pair: does one repair damage; does one wait on the other; do they share files or an area;
# is one a bug in what the other builds. Order: damage first, then what unblocks the most, then bugs before features, date
# only to break a tie. Two steps that share files or an area never run at the same time.
QUEUE_DAMAGE = re.compile(r"\b(overwr(?:o|i)te\w*|overwrit\w*|data (?:loss|lost|at risk)|(?:lost|loses?|losing|dropp?(?:ed|s)?) "
                          r"(?:data|posts?|comments?|work|rows?|cards?|answers?)|corrupt\w*|wiped?|wipes|erased?|erases|"
                          r"deleted? (?:posts?|comments?|data|rows?)|wrong data|damage[sd]?|"
                          r"(?:posts?|comments?|data|rows?|work|cards?|answers?) (?:were |was |are |is |got )?"
                          r"(?:lost|overwritten|wiped|erased|deleted|dropped))\b", re.I)
QUEUE_NOT = re.compile(r"\b(?:never|not|no|without|nor|cannot|can't|won't|doesn't|don't)\b(?:\s+\S+){0,2}\s*$", re.I)
QUEUE_BLOCKS_ALL = re.compile(r"\b(?:every|all|each)\s+(?:other\s+)?steps?\b[^.]{0,60}\bwait|\bnothing\s+(?:reaches|lands|merges|"
                              r"goes)\b[^.]{0,40}\buntil\b", re.I)
QUEUE_BUG = re.compile(r"\b(bug|bugs|fix|fixe[sd]|broken|regress\w*|crash\w*|wrong|wrongly|leaks?)\b", re.I)
# GC1 (the owner, 2026-12-10): a kit fix is ranked by how many jobs it slows, not by its after-links: a bug in what
# every job runs through (the gates of done and land, the carte, find) slows all of them
EVERY_JOB_FILES = {"kitcore/landing.py", "kitcore/_done.py", "run_all_tests.py", "stage_gate.py", "kitcore/blueprint.py",
                   "kitcore/find.py", "kitcore/goal_audit.py", "kitcore/suite_lines.py", "landing.py"}
EVERY_JOB_WORDS = re.compile(r"\b(?:gates?|carte|find|land|lands|landing|done)\b", re.I)
QUEUE_PATH = re.compile(r"(?<![\w/.-])((?:[\w.-]+/)*[\w-]+\.(?:py|js|json|md|html|sh|ts|css|toml|ya?ml))\b")


def _q_text(q):
    return "%s\n%s" % (q.get("title") or "", q.get("task") or q.get("body") or "")


def _q_files(q):
    """The files a step touches, by name (kit.py, .kit/kit.py and scripts/kit.py are one file: the kit copies it)."""
    fs = set()
    for x in q.get("subtasks") or []:
        if isinstance(x, dict):
            fs.update(str(f) for f in x.get("files") or [])
    fs.update(str(f) for f in q.get("files") or [])
    fs.update(QUEUE_PATH.findall(_q_text(q)))
    return {_q_module(f.strip().strip("`")) for f in fs if f.strip()}


# P3.1a: the landing is kitcore/landing.py; kit/landing.py only forwards to it
QUEUE_FORWARDERS = {"landing.py": "kitcore/landing.py"}


def _q_module(path):
    """P3.1a: the module a path is, for the queue's overlap: `kitcore/<name>` for a kitcore module (kit/kitcore/x.py
    and .kit/kitcore/x.py are one, and never kit.py), its module for a forwarder, else the file's name as before
    (kit.py, .kit/kit.py and scripts/kit.py are one file: the kit copies it)."""
    path = path.replace("\\", "/")
    if "kitcore/" in path:
        return "kitcore/" + os.path.basename(path)
    base = os.path.basename(path)
    return QUEUE_FORWARDERS.get(base, base)


def _q_paths(q):
    fs = set()
    for x in q.get("subtasks") or []:
        if isinstance(x, dict):
            fs.update(str(f) for f in x.get("files") or [])
    fs.update(str(f) for f in q.get("files") or [])
    fs.update(QUEUE_PATH.findall(_q_text(q)))
    return {f.strip().strip("`") for f in fs if f.strip()}


def _q_areas(q, areas=None):
    """The areas of the map (M1: `map.areas` globs in .kit/config.json) a step's files fall in; without a map, none
    (the shared files alone decide)."""
    if areas is None:
        areas = ((_posts._kit_config().get("map") or {}).get("areas") or {}) if os.path.isfile(os.path.join(K("ROOT"), ".kit", "config.json")) else {}
    out = set()
    for f in _q_paths(q):
        for name, globs in (areas or {}).items():
            if any(fnmatch.fnmatch(f, g) or fnmatch.fnmatch(os.path.basename(f), g) for g in ([globs] if isinstance(globs, str) else globs or [])):
                out.add(str(name))
    return out


QUEUE_WAIT_BEFORE = (r"(?:after|builds? on|built on|on top of|waits? (?:on|for|behind)|waiting (?:on|for|behind)|once|needs|"
                     r"requires|depends on|until|blocked by|behind)\s+(?:the\s+|step\s+|part\s+)?")
QUEUE_WAIT_AFTER = r"(?:'s)?\s+(?:first|lands|landed|is done|must land|merges|is merged)\b"


def _q_names(q, part):
    """Does this step say it waits on that part ("waits on M1", "after CL51", "builds on M3", "once CL47 lands")? A mere
    mention is history (CL51's task tells what CL44's part did), not a wait. A part has a digit and two characters."""
    part = str(part or "")
    if not re.search(r"\d", part) or len(part) < 2:
        return False
    p = r"(?<![\w-])%s(?![\w-])" % re.escape(part)
    return re.search(QUEUE_WAIT_BEFORE + p + "|" + p + QUEUE_WAIT_AFTER, _q_text(q), re.I) is not None


def _q_lead(q):
    """The title and the task's first two sentences: what the step is for, not the history it tells."""
    t = re.sub(r"\s+", " ", str(q.get("task") or q.get("body") or "")).strip()
    return "%s. %s" % (q.get("title") or "", " ".join(re.split(r"(?<=[.!?])\s+", t)[:2]))


def _q_damage(text):
    """The first damage word the text says happened (not "never overwrites": a negation two words before it is none)."""
    for m in QUEUE_DAMAGE.finditer(text):
        if not QUEUE_NOT.search(text[max(0, m.start() - 40):m.start()]):
            return m.group(0)
    return ""


# QU1 (the owner, 2026-12-04, to orchestrator 4): the queue reads MAP6's domain modules, not only file names. A step
# touches the anchors of a module its files or text name (a function, a command, a route; a whole file when it names no
# function in it); two steps on one anchor, or one on a whole file and the other on a function of it, never run side by
# side, and two on different anchors of one module do. Two steps naming one command never run at once. A module's
# `shared` ground (hooks, landing, board data: `{"name", "files", "why"}`) serialises: a step on it runs alone.
QUEUE_CMD = re.compile(r"(?<![\w/.-])((?:[\w-]+/)*([\w-]+\.py))\s+([a-z][a-z0-9-]{1,30})(?![\w-]|\.\w)")
QUEUE_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_QUEUE_MAP_CACHE = {}


def queue_modules(root=None):
    """{domain: module} from <root>/.board/map/modules/*.json (MAP6); a module that does not read is left out (the
    queue then decides from files, as before). Cached on the files' mtimes."""
    d = os.path.join(root or K("ROOT"), ".board", "map", "modules")
    try:
        names = sorted(f for f in os.listdir(d) if f.endswith(".json"))
    except OSError:
        return {}
    key = (d, tuple((n, os.path.getmtime(os.path.join(d, n))) for n in names))
    if key in _QUEUE_MAP_CACHE:
        return _QUEUE_MAP_CACHE[key]
    out = {}
    for n in names:
        try:
            with open(os.path.join(d, n), encoding="utf-8") as fh:
                m = json.load(fh)
        except (OSError, ValueError):
            continue
        if isinstance(m, dict):
            out[n[:-5]] = m
    _QUEUE_MAP_CACHE.clear()
    _QUEUE_MAP_CACHE[key] = out
    return out


def _q_anchor(a):
    """(kind, file basename or "", name or ""): `scripts/kit.py::queue_rank` -> ("code", "kit.py", "queue_rank");
    `cmd:kit.py queue` -> ("cmd", "kit.py", "kit.py queue"); `route:/_api/x` -> ("route", "", "/_api/x"); a file or
    test file alone -> ("file", basename, "")."""
    a = str(a or "").strip()
    m = re.match(r"^(cmd|route|test|text|probe|file):(?!:)\s*(.*)$", a)
    kind, rest = (m.group(1), m.group(2).strip()) if m else ("file", a)
    if kind == "probe":
        return ("probe", "", "")
    if kind == "cmd":
        w = rest.split()
        return ("cmd", os.path.basename(w[0]) if w else "", " ".join([os.path.basename(w[0])] + w[1:2]) if w else "")
    if kind == "route":
        return ("route", "", rest.split()[-1] if rest.split() else "")
    f, _, name = rest.partition("::")
    base = os.path.basename(f.strip())
    if kind == "text" or not name.strip():
        return ("file", base, "")
    name = name.strip().split(".")[-1].split("(")[0].strip()
    return ("code", base, name) if QUEUE_IDENT.fullmatch(name or "") else ("file", base, "")


def _q_cmd_known(script, sub, root=None):
    """Is `sub` a subcommand of `script` (its name in quotes in the script, as MAP6's cmd: anchors resolve)? Unknown
    script: taken as said."""
    root = root or K("ROOT")
    for home in ("scripts", "kit/board", "kit", ".kit", "."):
        p = os.path.join(root, home, script)
        if os.path.isfile(p):
            try:
                with open(p, encoding="utf-8", errors="replace") as fh:
                    src = fh.read()
            except OSError:
                return True
            if script == "kit.py":                      # P3.4b: kit.py's parsers live in kitcore/cli.py
                for cli in (os.path.join(root, home, "kitcore", "cli.py"), os.path.join(root, "kit", "kitcore", "cli.py"),
                            os.path.join(root, ".kit", "kitcore", "cli.py")):
                    if os.path.isfile(cli):
                        with open(cli, encoding="utf-8", errors="replace") as fh:
                            src += "\n" + fh.read()
                        break
            if "add_parser(" in src:                    # IA1: a parser script: only its parsers and choices are commands
                q = r"[\"']%s[\"']" % re.escape(sub)
                return re.search(r"add_parser\(\s*" + q, src) is not None or \
                    re.search(r"choices=\s*[\[(][^\])]*" + q, src) is not None
            return re.search(r"[\"']%s[\"']" % re.escape(sub), src) is not None
    return True


def _q_commands(q, root=None):
    """The commands a step's text names (`kit.py queue`, `board_cli.py reply`), each checked against its script."""
    out = set()
    for m in QUEUE_CMD.finditer(_q_text(q)):
        if _q_cmd_known(m.group(2), m.group(3), root):
            out.add("%s %s" % (m.group(2), m.group(3)))
    out.update(str(c).strip() for c in _posts._as_list(q.get("commands")) if str(c).strip())
    return out


def _q_map(q, modules):
    """What a step touches on the map: {"anchors": {(domain, kind, file, name)}, "files": {(domain, basename)},
    "commands": {"kit.py queue"}, "shared": {name: domain}}. An anchor is named by its function or route in the text,
    or by its command; a module's file the step names, with no function of it named, is touched whole."""
    text = _q_text(q)
    words = set(QUEUE_IDENT.findall(text))
    paths = _q_paths(q)
    bases = {os.path.basename(f) for f in paths}
    cmds = _q_commands(q)
    anchors, files, shared = set(), set(), {}
    for dom, m in (modules or {}).items():
        named_in = set()
        entries = [e for e in m.get("entries") or [] if isinstance(e, dict)]
        groups = [[str(x) for x in e.get("read")] for e in entries if isinstance(e.get("read"), list)]
        groups += [[p.get(k) for k in ("from", "to", "check") if p.get(k)] for p in m.get("pipes") or [] if isinstance(p, dict)]
        groups += [[t.get("guard")] for t in m.get("traps") or [] if isinstance(t, dict) and t.get("guard")]
        for g in groups:
            hit = []
            for a in g:
                kind, base, name = _q_anchor(a)
                if kind == "code" and name in words and ("_" in name or len(name) >= 6 or base in bases):
                    hit.append((dom, kind, base, name))
                elif kind == "cmd" and name in cmds:
                    hit.append((dom, kind, base, name))
                elif kind == "route" and name and name in text:
                    hit.append((dom, kind, base, name))
            if any(h[1] == "code" for h in hit):    # a function of an entry that holds a command changes that command
                for a in g:
                    kind, base, name = _q_anchor(a)
                    if kind == "cmd":
                        cmds.add(name)
            anchors.update(hit)
            named_in.update(h[2] for h in hit if h[2])
        globs = [g for g in m.get("files") or [] if isinstance(g, str)]
        afiles = {_q_anchor(a)[1] for g in groups for a in g} - {""}
        for f in paths:
            b = os.path.basename(f)
            if b in named_in:
                continue
            if b in afiles or any(fnmatch.fnmatch(f, g) or os.path.basename(g) == b for g in globs):
                files.add((dom, b))
        sh = m.get("shared")
        for s_ in (sh if isinstance(sh, list) else [sh] if isinstance(sh, dict) else []):
            if not isinstance(s_, dict) or not s_.get("name"):
                continue
            sg = [g for g in _posts._as_list(s_.get("files")) if isinstance(g, str)]
            # a path the step names on it (a bare file name only when the glob names that file, not `*.py`), or an
            # anchor of this module the step names whose file is on it
            on = any(fnmatch.fnmatch(f, g) or ("/" not in f and not re.search(r"[*?\[]", os.path.basename(g)) and
                                                os.path.basename(f) == os.path.basename(g)) for f in paths for g in sg)
            on = on or any(h[0] == dom and h[2] and any(fnmatch.fnmatch(h[2], os.path.basename(g)) for g in sg)
                           for h in anchors)
            if on:
                shared[str(s_["name"])] = dom
    return {"anchors": anchors, "files": files, "commands": cmds, "shared": shared}


def step_facts(pid, q, areas=None, modules=None):
    """The facts the queue reads about one step: damage, bug, files, areas, the parts it says it comes after, and (QU1)
    what it touches on the map: module anchors, whole files of a module, commands, shared ground."""
    text = _q_lead(q)
    kind = str(q.get("kind") or "").lower()
    said = _q_damage(text) if kind != "feature" else ""
    damage = bool(q.get("damage")) or bool(said)
    bug = damage or kind == "bug" or (kind != "feature" and QUEUE_BUG.search(text) is not None)
    after = q.get("after") or q.get("blocked_by") or []
    after = [after] if isinstance(after, str) else list(after)
    mp = _q_map(q, queue_modules() if modules is None else modules)
    return {"id": pid, "part": str(q.get("part") or pid), "damage": damage, "bug": bug, "files": _q_files(q),
            "areas": _q_areas(q, areas), "after": [str(x) for x in after], "created": str(q.get("created_at") or ""),
            "running": _state.status(_state.parse_status(q).raw) == _state.Status.IN_PROGRESS, "damage_why": str(q.get("damage") or said), "held": step_hold(q),
            "blocks_all": QUEUE_BLOCKS_ALL.search(_q_text(q)) is not None,
            "every_job": bug and kind != "feature" and bool(_q_files(q) & EVERY_JOB_FILES or
                                                           EVERY_JOB_WORDS.search(str(q.get("title") or ""))),
            "anchors": mp["anchors"], "mfiles": mp["files"], "commands": mp["commands"], "shared": mp["shared"]}


def _q_map_clash(a, b):
    """What two steps share on the map, each said for `kit.py queue`: ["module orchestrator: kit.py::queue_rank",
    "command kit.py queue", "the hooks ground (module hooks-guards: a step on it runs alone)"]."""
    out = []
    for nm in sorted(set(a.get("shared") or {}) | set(b.get("shared") or {})):
        out.append("the %s ground (module %s: a step on it runs alone)" % (nm, (a.get("shared") or {}).get(nm) or (b.get("shared") or {}).get(nm)))
    for c in sorted(set(a.get("commands") or ()) & set(b.get("commands") or ())):
        out.append("command %s" % c)
    seen = set()
    aa, ba = a.get("anchors") or set(), b.get("anchors") or set()
    af, bf = a.get("mfiles") or set(), b.get("mfiles") or set()
    for x in sorted(aa & ba):
        if x[1] == "cmd":
            continue                                   # said once, as a command
        k = (x[0], "%s::%s" % (x[2], x[3]) if x[1] == "code" else x[3])
        seen.add(k)
    for (dom, base) in sorted(af & bf):
        seen.add((dom, base))
    for one, other_a in ((af, ba), (bf, aa)):          # a whole file against a function of it
        for (dom, base) in one:
            for x in other_a:
                if x[2] == base and x[1] == "code":
                    seen.add((dom, "%s (%s::%s)" % (base, base, x[3])))
    out += ["module %s: %s" % k for k in sorted(seen)]
    return out


def step_pair(a, b, qa, qb):
    """What two open steps are to each other, from facts: {first: id that must go first or None, why, shares: files,
    areas: areas, map: module anchors, commands, shared ground}. One waits on the other when it says so
    (after/blocked_by), names the other's part (it builds on it), or is a feature on the files of the other's bug fix."""
    first, why = None, ""
    a_on_b = b["part"] in a["after"] or b["id"] in a["after"] or _q_names(qa, b["part"])
    b_on_a = a["part"] in b["after"] or a["id"] in b["after"] or _q_names(qb, a["part"])
    if a_on_b and b_on_a:                     # each names the other: the older one is what the newer builds on
        a_on_b, b_on_a = a["created"] > b["created"], a["created"] <= b["created"]
    mp = _q_map_clash(a, b)
    # QU1: a file both name is decided by the map when the map names a function of it for each (different anchors run
    # side by side); otherwise the file itself is shared, as before
    by_anchor = {x[2] for x in (a.get("anchors") or ()) if x[1] == "code"} & \
                {x[2] for x in (b.get("anchors") or ()) if x[1] == "code"}
    whole = {x[1] for x in (a.get("mfiles") or ())} | {x[1] for x in (b.get("mfiles") or ())}
    shares = sorted(f for f in a["files"] & b["files"] if not (f in by_anchor and f not in whole))
    areas = sorted(a["areas"] & b["areas"])
    if b_on_a:
        first, why = a["id"], "%s builds on it (names %s)" % (b["part"], a["part"])
    elif a_on_b:
        first, why = b["id"], "%s builds on it (names %s)" % (a["part"], b["part"])
    elif (shares or areas or mp) and a["bug"] != b["bug"]:
        bug, feat = (a, b) if a["bug"] else (b, a)
        first, why = bug["id"], "a bug in what %s builds (%s)" % (feat["part"], ", ".join(shares or areas or mp)[:60])
    return {"first": first, "why": why, "shares": shares, "areas": areas, "map": mp}


def _q_is_step(q):
    """A step, not a question, an issue or a report filed under a train (Harmonize's F5, VR5, HL5, O56 are questions)."""
    return str(q.get("kind") or "").lower() not in ("question", "issue", "report", "awaits") and \
        str(q.get("column") or "").lower() != "question"


def queue_facts(posts, areas=None, modules=None):
    """(open steps, their facts, the hub): a file or area most open steps name (more than half, 4 steps or more: kit.py
    here), or any Markdown file, is not shared by itself, as in the split check (different functions of one big file merge cleanly);
    `kit.queue.strict_files: true` in .kit/config.json counts it too."""
    open_ = {pid: q for pid, q in posts.items() if isinstance(q, dict) and not pid.startswith("_") and not q.get("removed")
             and str(q.get("train") or "").strip() and (not _state.is_closed(q)) and _q_is_step(q)}
    modules = queue_modules() if modules is None else modules
    f = {pid: step_facts(pid, q, areas, modules) for pid, q in open_.items()}
    strict = bool(((_posts._kit_config().get("kit") or {}).get("queue") or {}).get("strict_files")) if os.path.isfile(
        os.path.join(K("ROOT"), ".kit", "config.json")) else False
    count = {}
    for x in f.values():
        for k in x["files"] | {"area " + a for a in x["areas"]}:
            count[k] = count.get(k, 0) + 1
    hub = set() if strict else {k for k, c in count.items() if len(f) >= 4 and c * 2 > len(f)}
    # D13: a Markdown file steps name (a plan, an audit they read) is no clash by itself: its sections merge cleanly
    hub |= set() if strict else {k for k in count if k.endswith(".md")}
    for x in f.values():
        x["files"] -= hub
        x["areas"] -= {k[5:] for k in hub if k.startswith("area ")}
        x["mfiles"] = {(d, b) for d, b in x["mfiles"] if b not in hub}     # QU1: a hub file whole is no clash either
    return open_, f, hub


def _unlanded_before(q, posts, open_):
    """R8: the parts this step's `blocked_by` names that are finished but not on the trunk yet (complete, no `landed`
    stamp). An open prerequisite is ranked by `step_pair`; a closed (dropped) one, or a name no post has, holds nothing."""
    raw = q.get("blocked_by") if isinstance(q, dict) else None
    names = [raw] if isinstance(raw, str) else (list(raw) if isinstance(raw, (list, tuple)) else [])
    out = []
    for n in (str(x or "").strip() for x in names):
        if not n:
            continue
        ref = (posts or {}).get(n)
        if ref is None:
            ref = next((p for p in (posts or {}).values() if isinstance(p, dict)
                        and str(p.get("part") or "").strip().lower() == n.lower()), None)
        if not isinstance(ref, dict) or ref.get("removed") or any(ref is x for x in open_.values()):
            continue
        if _state.is_complete(ref) and not str(ref.get("landed") or "").strip() and \
                not _state.parse_status(ref).raw.startswith(_state.LANDED_STATUS):
            out.append(str(ref.get("part") or n))
    return out


def _pillars_data(pillars):
    """P5.4: the pillars the queue ranks by (None: the project's pillars.md, when it has one)."""
    if pillars is not None:
        return pillars or None
    from kitcore import pillars as _pillars
    from kitcore import landing as _landing
    try:
        return _pillars.load(os.path.join(K("ROOT"), _landing._memory_rel()))
    except Exception:  # noqa: BLE001 - no pillars is the queue as before
        return None


def _leases_now(posts=None):
    """FL1: {post: [globs]} of the live file leases, on refs and on the board's `_claims` ({} without git or lease
    code); `posts` given: its `_claims` is read, not the board's again."""
    from kitcore import land_claims as _lc
    try:
        if not isinstance((posts or {}).get("_claims"), dict):
            return _lc.lease_files(K("ROOT"))
        was = dict(_lc.BOARD)
        _lc.use_board(lambda: posts["_claims"], was["write"])
        try:
            return _lc.lease_files(K("ROOT"))
        finally:
            _lc.use_board(was["read"], was["write"])
    except Exception:  # noqa: BLE001 - no leases read is the queue as before
        return {}


def lease_clash(a, b, f, held):
    """FL1: why steps a and b cannot run side by side, read from the leases: a held glob the other holds or names
    ("" when none overlaps). The text's guess is not read for a pair where either holds a lease."""
    from kitcore import land_claims as _lc
    out = []
    for x, y in ((a, b), (b, a)):
        mine = held.get(x)
        if not mine:
            continue
        if held.get(y):
            out += ["lease %s" % g for g in mine if any(_lc.overlap(g, h) for h in held[y])]
        else:
            out += ["lease %s" % g for g in mine if any(_lc.names_overlap(n, [g]) for n in f[y]["files"])]
    return ", ".join(dict.fromkeys(out))


def queue_rank(posts, areas=None, modules=None, pillars=None):
    """Every open train step, ranked: [{id, part, place, why, running, can_start, waits}] (place 1 is launched first).
    Re-ranked whole at each call: nothing is kept between two rankings. P5.4: the owner's explicit priority
    (`owner_priority`) first after damage, then what unblocks most, bugs, then the rank of the step's pillar (a weak
    pillar first), never a count of parts."""
    from kitcore import pillars as _pillars
    open_, f, _hub = queue_facts(posts, areas, modules)
    pdata = _pillars_data(pillars)
    view = _pillars.pillar_view(posts, pdata) if pdata else {}
    pk = {pid: _pillars.queue_key(open_[pid], posts, pdata, view=view) for pid in open_}
    held = _leases_now(posts)
    deps = {pid: {} for pid in open_}          # pid -> {id it waits on: why}
    clash = {pid: {} for pid in open_}         # pid -> {id it cannot run beside: files/areas}
    ids = sorted(open_)
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            p = step_pair(f[a], f[b], open_[a], open_[b])
            if p["first"]:
                later = b if p["first"] == a else a
                deps[later][p["first"]] = p["why"]
            if a in held or b in held:         # FL1 (D13): a leased step's file wait reads its lease, not its text
                why = lease_clash(a, b, f, held)
                if why:
                    clash[a][b] = clash[b][a] = why
            elif p["shares"] or p["areas"] or p["map"]:
                clash[a][b] = clash[b][a] = ", ".join(p["map"] + p["shares"] + ["area " + x for x in p["areas"]])
    waiters = {pid: set() for pid in open_}    # who waits on pid, directly or not
    for pid in open_:
        seen, todo = set(), list(deps[pid])
        while todo:
            x = todo.pop()
            if x in seen:
                continue
            seen.add(x)
            todo.extend(deps.get(x) or [])
        for x in seen:
            waiters[x].add(pid)
    for pid in open_:                          # "every step since 11-24 waits behind it" (CL47): it unblocks them all
        if f[pid]["blocks_all"]:
            waiters[pid] |= set(open_) - {pid}
    unlanded = {pid: _unlanded_before(open_[pid], posts, open_) for pid in open_}   # R8: done is not landed
    # GC1: how many jobs each slows: a kit fix to what every job runs through slows them all; else those after it
    slows = {pid: (len(open_) - 1) if f[pid].get("every_job") else len(waiters[pid]) for pid in open_}
    key = lambda pid: (0 if f[pid]["damage"] else 1, pk[pid][0], -slows[pid], 0 if f[pid]["bug"] else 1, pk[pid][1],  # noqa: E731
                       f[pid]["created"], pid)
    order, left = [], set(open_)
    while left:
        ready = [p for p in left if not (set(deps[p]) & left)] or list(left)    # a cycle: the best of what is left
        nxt = min(ready, key=key)
        order.append(nxt)
        left.discard(nxt)
    running = {p for p in open_ if f[p]["running"]}
    rows, started = [], set(running)
    for n, pid in enumerate(order, 1):
        why = []
        if f[pid]["damage"]:
            why.append("repairs damage (%s)" % _index._short(f[pid]["damage_why"], 40))
        before = [x for x in order[n:] if pid in deps[x]]
        if before:
            why.append("before %s: %s" % (", ".join(f[x]["part"] for x in before[:4]) + (" ..." if len(before) > 4 else ""),
                                           deps[before[0]][pid]))
        if deps[pid]:
            why.append("after %s" % ", ".join(f[x]["part"] for x in deps[pid] if x in open_))
        if f[pid]["blocks_all"]:
            why.append("every other step waits behind it (its task says so)")
        elif f[pid].get("every_job"):
            why.append("a kit fix every job runs through: slows all %d open steps" % (len(open_) - 1))
        if pk[pid][0] < 999:
            why.append("the owner's priority %d" % pk[pid][0])
        if pk[pid][2]:
            why.append("pillar %s (rank %d%s)" % (pk[pid][2], pk[pid][3], ", weak lately: lifted" if pk[pid][4] else ""))
        if not why:
            why.append("bug before features" if f[pid]["bug"] else "feature, by date (no fact sets it apart)")
        waits = []
        if pid not in running and not f[pid]["held"]:
            waits += ["%s has not landed (its blocked_by)" % x for x in unlanded[pid]]
            waits += ["%s first (%s)" % (f[x]["part"], deps[pid][x]) for x in deps[pid] if x in open_]
            waits += ["%s %s (shares %s)" % (f[x]["part"], "runs" if x in running else "goes first", clash[pid][x])
                      for x in clash[pid] if x in started]
        can = pid not in running and not waits and not f[pid]["held"]   # CL62: a held step starts nothing, blocks nothing
        if can:
            started.add(pid)                   # what can run beside it is measured against it from here on
        rows.append({"id": pid, "part": f[pid]["part"], "place": n, "why": "; ".join(why), "running": pid in running,
                     "can_start": can, "waits": waits, "damage": f[pid]["damage"], "bug": f[pid]["bug"],
                     "held": f[pid]["held"]})
    return rows


# signal: the caller passes its own limit; this default only cuts what one screen shows, the rest stays readable in
# full (`kit.py queue`)
def queue_lines(posts, areas=None, limit=40, modules=None):
    rows = queue_rank(posts, areas, modules)
    if not rows:
        return ["No open step."]
    out = []
    for r in rows[:limit]:
        tag = "running" if r["running"] else ("held: " + r["held"][:120] if r.get("held") else
                                              "start now" if r["can_start"] else "waits: " + "; ".join(r["waits"])[:160])
        out.append("%d. %s `%s` [%s] %s" % (r["place"], r["part"], r["id"], tag, r["why"]))
    if len(rows) > limit:
        out.append("(%d more)" % (len(rows) - limit))
    return out


def _resume_queue(posts):
    """R6, the orchestrator's resume: launch from the top; every new step re-ranks it."""
    rows = queue_lines(posts, limit=10 ** 6)
    if rows == ["No open step."]:
        return ["", "## The queue", "No open step."]
    running = [ln for ln in rows if " [running] " in ln]     # RED-LR1: a running or held step is already under its
    held = [ln for ln in rows if " [held: " in ln]           # train, and neither is launched from here
    rest = [ln for ln in rows if ln not in running and ln not in held and not re.match(r"\(\d+ more\)$", ln)]
    out = [_index._short(ln, 120) for ln in rest[:12]]               # the whole line is in `kit.py queue`
    tail = [("%d more" % (len(rest) - 12)) if len(rest) > 12 else "",
            ("%d running and %d held, under their trains" % (len(running), len(held))) if running or held else ""]
    if any(tail):
        out.append("(%s)" % "; ".join(x for x in tail if x))
    return ["", "## The queue (launch from the top; `kit.py queue` for all of it, a launch out of order is refused)"] + out


def queue_text(posts, areas=None, modules=None):
    hub = queue_facts(posts, areas, modules)[2]
    return "\n".join(["# The queue (every open step against every other: damage first, then what unblocks the most, "
                      "then bugs before features, date only for a tie; launch from the top; a wait names the module anchor, "
                      "command, shared ground or file it shares)"] + queue_lines(posts, areas, modules=modules)
                     + (["(Named by most open steps, not a clash by itself: %s; `kit.queue.strict_files` counts it.)"
                         % ", ".join(sorted(hub))] if hub else [])) + "\n"


def order_problem(posts, pid, areas=None, modules=None):
    """None, or why launching this step now is out of order: a step ranked before it could start now, it waits on an
    open step, or it shares files with a running one. The step to launch instead is named."""
    rows = queue_rank(posts, areas, modules)
    me = next((r for r in rows if r["id"] == pid), None)
    if me is None or me["running"] or me["can_start"]:
        return None                    # LN1: a step the queue says [start now] is never refused, whatever its place
    first = next((r for r in rows if r["place"] < me["place"] and r["can_start"]), None)
    if me["waits"]:
        return "%s waits: %s%s" % (me["part"], "; ".join(me["waits"]), ("; launch `%s` (%s, start now)" % (first["id"], first["part"]))
                                    if first else "")
    if first:
        return "%s goes first (place %d, %s is %d): %s; launch `%s`" % (first["part"], first["place"], me["part"], me["place"],
                                                                      first["why"], first["id"])
    return None


# CL62: "start now" is enforced, not read. Orchestrator 2 on the web read [start now] for M2, M3, M4 at 02:28, followed
# a stale hand-over line ("M2 and M3 wait on M1", M1 had landed at 02:19) and launched them at 03:09 when the owner
# asked. The orchestrator's Stop is refused once while a start-now step is neither launched nor held with a reason.
def step_hold(q):
    """Why this step is held ("" when it is not): `kit.py hold` records {why, at, by} in `held`; a status "held: ..."
    written by hand counts too."""
    h = q.get("held") if isinstance(q, dict) else None
    if isinstance(h, dict) and str(h.get("why") or "").strip():
        return str(h["why"]).strip()
    if isinstance(h, str) and h.strip():
        return h.strip()
    st = _state.parse_status(q or {}).raw
    if _state.status(st) == _state.Status.HELD:
        return st.split(":", 1)[1].strip() if ":" in st else st.strip()
    return ""


def split_owners(posts, me=""):
    """{post id or part (lower case): the other orchestrator that owns it} from the split recorded on `_orchestrator`:
    `split: {<orchestrator address>: [<post id or part>, ...]}`. What this orchestrator (`me`) owns is not in it."""
    o = (posts or {}).get("_orchestrator")
    sp = o.get("split") if isinstance(o, dict) else None
    out = {}
    for who, items in (sp.items() if isinstance(sp, dict) else []):
        if me and str(who) == str(me):
            continue
        for x in _posts._as_list(items):
            out[str(x).strip().lower()] = str(who)
    return out


def _launch_marked(pid, root=None):
    return os.path.isfile(os.path.join(root or K("ROOT"), ".kit", "run", "launch", pid + ".json"))


def start_now_unlaunched(posts, me=None, areas=None, root=None):
    """The queue's [start now] steps that this orchestrator has neither launched nor held: [{id, part, place, why}].
    Launched: running on the board, or `kit.py launch` marked it here (the board copy may lag). Held: `kit.py hold`.
    A step the split on `_orchestrator` gives another orchestrator counts as held for this one."""
    me = _sessions.orchestrator_here().get("orchestrator", "") if me is None else me
    others = split_owners(posts, me)
    out = []
    for r in queue_rank(posts, areas):
        if not r["can_start"] or r["running"] or r.get("held"):
            continue
        if r["id"].lower() in others or r["part"].lower() in others or _launch_marked(r["id"], root):
            continue
        out.append({"id": r["id"], "part": r["part"], "place": r["place"], "why": r["why"]})
    return out


# M16 (the owner's order, ledger kind redirect-not-acted, 3rd time: F33 M12's redirect sat ~6 h unlaunched, F34 CL59's
# redirect never split out): a review's suggestion or finding is acted on, or the orchestrator does not stop.
# measured: M16 on the ledger (2026-11-27): F33 M12's redirect sat about 6 h unlaunched, F34 CL59's was never split
# out; 15 of 59 reviews on the board redirect (2026-12-04 board)
REVIEW_ACT_DAYS = 3


def review_findings(comments, now=None, days=REVIEW_ACT_DAYS):
    """The reviews of the last `days` days that ask for something: a redirect or stop, or a `suggestion`. [{id, post,
    verdict, suggestion, at}], oldest first."""
    now = now or datetime.now(timezone.utc)
    out = []
    for cid, c in (comments or {}).items():
        if not isinstance(c, dict) or not (str(cid).startswith("CR-") or c.get("kind") == "review"):
            continue
        v = str(c.get("verdict") or "").strip().lower()
        sug = str(c.get("suggestion") or "").strip()
        if not sug and v not in ("redirect", "stop"):
            continue
        try:
            if _config_sync.iso(str(c.get("created_at") or "")) < now - timedelta(days=days):
                continue
        except (ValueError, TypeError, AttributeError):
            continue
        out.append({"id": str(cid), "post": str(c.get("post_id") or ""), "verdict": v or "?",
                    "suggestion": sug or _index._short(c.get("text"), 160), "at": str(c.get("created_at") or "")})
    return sorted(out, key=lambda r: r["at"])


def _cites(rid, text):
    return bool(re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(rid), str(text or "")))


def unacted_reviews(posts, comments, landed="", now=None, days=REVIEW_ACT_DAYS):
    """The review findings nothing answers yet: no step citing the review's id (its task, body, title, sources, damage),
    no orchestrator comment citing it (a message to a part recorded with `kit.py acted`), and no commit on the trunk
    citing it (`landed`: the trunk's commit messages). [{id, post, verdict, suggestion, at}]."""
    rows = review_findings(comments, now=now, days=days)
    if not rows:
        return []
    texts = []
    for pid, p in (posts or {}).items():
        if isinstance(p, dict) and not str(pid).startswith("_") and not p.get("removed"):
            texts.append(" ".join(str(p.get(f) or "") for f in ("title", "task", "body", "damage", "parent")) +
                         " " + " ".join(str(x) for x in _posts._as_list(p.get("sources")) + _posts._as_list(p.get("after"))))
    for cid, c in (comments or {}).items():
        if isinstance(c, dict) and str(c.get("from") or "") == "orchestrator":
            texts.append(str(c.get("text") or "") + " " + str(c.get("acted_on") or ""))
    texts.append(str(landed or ""))

    def landed_only(r):
        """A continue whose one ask is to land the step, and the step landed (its post says so, or a trunk commit
        names its post): the land is the act. One that asks more (then, next, once, after) still waits."""
        if r["verdict"] != "continue" or not LAND_ONLY.match(r["suggestion"]):
            return False
        p = (posts or {}).get(r["post"]) or {}
        return bool(p.get("landed")) or _cites(r["post"], landed)
    return [r for r in rows if not landed_only(r) and not any(_cites(r["id"], t) for t in texts)]


LAND_ONLY = re.compile(r"^\s*land(?: it| now| the step| onto main| on main)?\b(?![^.]*\b(?:then|next|once|after|before|and run|and ask|proceed)\b)"
                       r"(?:[^.;]*)(?:[.:]|$)(?!\s*\S*\s*(?:then|next|once|after)\b)", re.I)


def trunk_messages(n=600):
    """The trunk's last `n` commit messages, one text (a landed fix cites its review id there)."""
    return _common.git("log", _launch._trunk_ref(), "-n", str(n), "--format=%B", cwd=K("ROOT")).stdout


def unacted_refusal(rows):
    if not rows:
        return ""
    out = ["Before you stop (M16, redirect-not-acted): %d review finding(s) have no step, no message to a part and no "
           "landed commit citing them:" % len(rows)]
    for r in rows:
        out.append("- %s on %s (%s, %s): %s" % (r["id"], r["post"], r["verdict"], r["at"][5:16].replace("T", " "),
                                                _index._short(r["suggestion"], 140)))
    out.append("Act on each: a step that cites it (`kit.py step new ... --source <review id>`), a message to its part "
               "recorded with `python3 -I .kit/kit.py acted <review id> --how \"<what you told whom>\"`, or a landed "
               "commit whose message names it. Dropping one is a decision you say: `kit.py acted <review id> --how "
               "\"dropped: <why>\"`.")
    return "\n".join(out)


def acted(review_id, how, db_path=None):
    """`kit.py acted <review id> --how "..."`: what the orchestrator did with a review's finding (a message to the part,
    a decision to drop it), as its comment under the reviewed post, citing the review: the Stop gate counts it."""
    how = str(how or "").strip()
    if not how:
        return {"ok": False, "error": "acted needs --how \"<what you told whom, or dropped: why>\""}
    c = (_steps._all_comments(db_path) or {}).get(review_id) or _posts._get_comment(review_id) or {}
    if not c:
        return {"ok": False, "error": "no review comment %s on this board" % review_id}
    cid = "acted-%s-%s" % (_posts._slug(review_id, 40), datetime.now(timezone.utc).strftime("%H%M%S"))
    doc = {"post_id": c.get("post_id"), "from": "orchestrator", "text": "Acted on %s: %s" % (review_id, how),
           "acted_on": review_id, "reply_to": review_id, "created_at": _steps._now_z()}
    ok = _steps._board_write("set", "comments", cid, doc)
    return {"ok": bool(ok), "comment": cid, "post": c.get("post_id"), "review": review_id}


def start_now_refusal(rows):
    """The Stop hook's text for these unlaunched start-now steps: the list and the exact commands ("" when none)."""
    if not rows:
        return ""
    out = ["Before you stop (CL62): the queue says start now and you have neither launched nor held these:"]
    for r in rows:
        out.append("- %s `%s` (place %d, %s): `python3 -I .kit/kit.py launch %s`" % (r["part"], r["id"], r["place"],
                                                                                  _index._short(r["why"], 80), r["id"]))
    out.append("Launch each (on the web `launch` prints the one create_session call to make, the launch's last; a step "
               "asked what it does differently: `launch <post> --differs \"<PART>: ...\"`), "
               "or hold it with the reason the owner will read: `python3 -I .kit/kit.py hold <post> --why \"...\"`. "
               "A hand-over line or your own plan never overrides the queue.")
    return "\n".join(out)


# signal: the owner reads the reason; "later" or "wait" says nothing, 8 characters is the shortest that names a cause
HOLD_WHY_MIN = 8


def hold(pid, why="", release=False, url=None, token=None):
    """`kit.py hold <post> --why "..."`: the orchestrator does not launch this start-now step yet, and says why. It is
    recorded on the post (`held`, status "held: <why>", shown on the board, in resume and the queue); `--release` undoes it."""
    url = url or _board_git.local_board_url()
    token = _config_sync._resolve_board_token(token)
    try:
        d = _config_sync._board_request(url, "doc/posts/" + urllib.parse.quote(pid, safe=""), token=token)
        p = d.get("data") if isinstance(d.get("data"), dict) else None
    except Exception as e:
        return {"ok": False, "post": pid, "error": "cannot read the board at %s: %s" % (url, e)}
    if p is None:
        return {"ok": False, "post": pid, "error": "no post %s on this board" % pid}
    if release:
        prev = str(p.get("held_prev_status") or "planned")
        return _sessions._owner_write(pid, {"status": prev}, url=url, token=token, drop=("held", "held_prev_status"), narrow=True)
    why = re.sub(r"\s+", " ", str(why or "")).strip()
    if len(why) < HOLD_WHY_MIN:                  # CA4: the rule it failed, and what was given
        return {"ok": False, "post": pid, "error": "a hold's reason is at least %d characters, in words the owner reads "
                "(%s): --why \"what it waits on, and why\"" % (HOLD_WHY_MIN, ("got %d: \"%s\"" % (len(why), why)) if why else "none given")}
    st = _state.parse_status(p).raw or "planned"
    fields = {"held": {"why": why[:300], "at": _steps._now_z(), "by": _sessions.orchestrator_here().get("orchestrator", "")},
              "status": "held: " + why[:120]}
    if not _state.status(st) == _state.Status.HELD:
        fields["held_prev_status"] = st
    return _sessions._owner_write(pid, fields, url=url, token=token, narrow=True)


HANDOVER_WAIT = re.compile(r"((?:[A-Z]{1,4}\d+[a-z]?)(?:\s*(?:,|and|&|\+)\s*(?:[A-Z]{1,4}\d+[a-z]?))*)\s+(?:still\s+)?"
                           r"(?:waits?|waiting|are waiting|is waiting|stay(?:s)? behind|blocked)\s+(?:on|for|behind|by)\s+"
                           r"([A-Z]{1,4}\d+[a-z]?)\b")


def _hhmm(z):
    m = re.search(r"T(\d\d:\d\d)", str(z or ""))
    return m.group(1) if m else str(z or "?")


# measured: 2026-12-04, a step goes from created to completed p50 2.2 h, p90 50 h (64 steps on the board): a hand-over
# line older than 48 h is past most steps' whole life; the limit 40 only cuts the screen
def stale_handover_lines(posts, comments, limit=40, hours=48, areas=None):
    """CL62: a hand-over line never overrides the queue. Each "X waits on Y" in the orchestrators' comments under
    `_orchestrator` (the last `hours` before the newest, at most `limit`) is compared with the board; a claim whose Y
    has landed (or is complete) is printed, first. A claim that still holds prints nothing."""
    notes = sorted((c for c in (comments or {}).values() if isinstance(c, dict) and c.get("post_id") == "_orchestrator"
                    and str(c.get("from") or c.get("author") or "").lower() not in ("owner", "you", "")),
                   key=lambda c: str(c.get("created_at") or ""))[-limit:]
    if notes:
        try:
            newest = _config_sync.iso(str(notes[-1].get("created_at")))
            notes = [c for c in notes if (newest - _config_sync.iso(str(c.get("created_at")))).total_seconds() <= hours * 3600]
        except Exception:
            pass
    by_part = {}
    for pid, p in (posts or {}).items():
        if isinstance(p, dict) and not pid.startswith("_") and p.get("part"):
            by_part.setdefault(str(p["part"]).lower(), (pid, p))
    rank = {r["part"].lower(): r for r in queue_rank(posts, areas)}
    out, seen = [], set()
    for c in reversed(notes):
        for m in HANDOVER_WAIT.finditer(str(c.get("text") or c.get("body") or "")):
            on = m.group(2)
            hit = by_part.get(on.lower())
            if not hit:
                continue
            _pid, y = hit
            if (not _state.is_closed(y)) and not y.get("landed"):
                continue                                    # the claim still holds
            gone = ("landed %s" % _hhmm(y.get("landed_at") or y.get("completed_at") or y.get("updated_at"))) if y.get("landed") \
                else "%s %s" % ((_state.parse_status(y).raw or "done").split(":")[0], _hhmm(y.get("completed_at") or y.get("updated_at")))
            for x in re.findall(r"[A-Z]{1,4}\d+[a-z]?", m.group(1)):
                if (x, on) in seen:
                    continue
                seen.add((x, on))
                r = rank.get(x.lower())
                now = ("start now: `python3 -I .kit/kit.py launch %s`" % r["id"]) if r and r["can_start"] else \
                    ("running" if r and r["running"] else ("held: " + r["held"]) if r and r.get("held") else
                     ("waits: " + "; ".join(r["waits"])[:120]) if r else "not an open step")
                out.append("- %s waits on %s (said %s): %s %s, %s" % (x, on, _hhmm(c.get("created_at")), on, gone, now))
    return ["## First: hand-over lines the board contradicts (the queue wins)"] + out if out else []


def pause_messages(posts, new_pid, areas=None):
    """A new damage step: the running steps it would undo or redo (they build on it, or share its files) are asked to
    pause at their next save point. [{post, part, session_id, message}]."""
    q = posts.get(new_pid) or {}
    open_, f, _hub = queue_facts(posts, areas)
    fn = f.get(new_pid) or step_facts(new_pid, q, areas)
    if not fn["damage"]:
        return []
    out = []
    for pid, r in open_.items():
        fr = f[pid]
        if pid == new_pid or not fr["running"]:
            continue
        p = step_pair(fn, fr, q, r)
        if p["first"] == new_pid or p["shares"] or p["areas"] or p["map"]:
            why = p["why"] or "it shares %s" % ", ".join(p["map"] + p["shares"] + p["areas"])
            out.append({"post": pid, "part": fr["part"], "session_id": str(r.get("session_id") or ""),
                        "message": "Pause at your next save point (commit and push your branch, update your post): %s repairs "
                                   "damage (%s) and %s. Continue when it is done; `kit.py queue` shows the order."
                                   % (fn["part"], _index._short(fn["damage_why"], 50), why)})
    return out


def after_missing(posts, task, part, after=(), title=""):
    """M16 (F27: orchestrator 4 planned CL75, which needs M14's numbers, with no link to running M14): the open steps
    (running, planned or held, not done) whose part or post id the new step's words name, and that `--after` does not
    list: [{post, part, state}]. The step's own part, a finished step and a removed one are never named."""
    words = " ".join(str(x or "") for x in (title, task))
    if not words.strip():
        return []
    have = {str(x).strip().lower() for x in (after or ()) if str(x).strip()}
    me = str(part or "").strip().lower()
    out = []
    for pid, q in (posts or {}).items():
        if not isinstance(q, dict) or str(pid).startswith("_") or q.get("removed") or not q.get("train"):
            continue
        pt = str(q.get("part") or "").strip()
        if not pt or pt.lower() == me or pt.lower() in have or str(pid).lower() in have:
            continue
        st = _state.post_state(q)
        if st in ("done", "closed", "you"):
            continue
        rx = re.compile(r"(?<![\w-])(?:%s|%s)(?![\w-]*\d)(?!\w)" % (re.escape(pt), re.escape(str(pid))))
        if rx.search(words):
            out.append({"post": pid, "part": pt, "state": st})
    return sorted(out, key=lambda r: r["part"])


