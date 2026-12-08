"""kitcore.resume_delta: the whole resume's sections, what changed since the last start (M5), the lessons and their checks, the design gate (D6)."""
import fnmatch
import glob
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from kitcore import doctor as _doctor
from kitcore import step_new as _step_new
from kitcore import state as _state
from kitcore.landing import K
from kitcore import memory as _memory
from kitcore import sessions as _sessions
from kitcore import config_sync as _config_sync
from kitcore import compact as _compact
from kitcore import board_facts as _board_facts
from kitcore import artifact as _artifact
from kitcore import index as _index
from kitcore import guide as _guide
from kitcore import board_git as _board_git
from kitcore import posts as _posts


# ---------------------------------------------------------------- M5: a resume prints only what changed
# A session that already ran `resume` gets what changed since its last one (steps, sessions, questions, the owner's
# comments, other writers), or one line; `--full` prints it whole. The first resume of a session, a hand-over (a new
# generation in .kit/handover-<role>.gen) and a takeover (a new session id) print it whole; a compaction clears the
# session's state (stage_gate.py's SessionStart), so the summary-holder reads it whole again.
# measured: 2026-12-04, the usage ledger's full orchestrator resumes (a session's first, 4 characters a token): 22,008
# 18,684, 20,180, 21,432, 16,364 bytes (11-27 to 12-04); a part's first resume p50 8,836, max 12,456 (93 sessions;
# measure_limits.py resume): no resume is larger than the largest one a session has worked from (R18: LR1's 20,000
# had no measurement behind it; half the real ones were past it). On 2026-12-04 the live board's resume is 22,633: past it, so its
# suite is red on main until resume is trimmed again.
RESUME_MAX_BYTES = 22008
RESUME_DELTA_ROLES = (None, "orchestrator")


def resume_state_path(session, role=None):
    sid = re.sub(r"[^A-Za-z0-9._-]", "_", str(session or ""))
    return os.path.join(K("ROOT"), ".kit", "run", "resume", "%s-%s.json" % (role or "orchestrator", sid)) if sid else ""


def _handover_gen(role=None):
    try:
        with open(os.path.join(K("ROOT"), ".kit", "handover-%s.gen" % (role or "orchestrator")), encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return ""


def _resume_snapshot(posts, comments, alive=None):
    """What a delta compares: per post its state, per comment who and what, his open comments, the running sessions."""
    ad = _config_sync.answer_delay()
    ps = {}
    for pid, p in (posts or {}).items():
        if not isinstance(p, dict):
            continue
        ps[pid] = {k: str(p.get(k) or "") for k in ("title", "part", "train", "status", "column", "kind", "session_id",
                                                     "updated_at", "done_at", "from", "_board")}
    cs = {}
    for cid, c in (comments or {}).items():
        if isinstance(c, dict) and c.get("post_id"):
            cs[cid] = {"post_id": str(c.get("post_id") or ""), "from": str(c.get("from") or ""),
                       "his": bool(ad.is_his(c)), "like": bool(c.get("like")), "answer": str(c.get("answer") or ""),
                       "text": (c.get("text") or "").replace("\n", " ")[:100], "board": str(c.get("_board") or "")}
    try:
        opn = sorted(x.split(" ", 1)[0] for x in _config_sync._open_of({k: v for k, v in (comments or {}).items()
                                                            if isinstance(v, dict)}, empty=False))
    except Exception:  # noqa: BLE001 - a malformed comment never loses the delta
        opn = []
    return {"posts": ps, "comments": cs, "open": opn, "alive": sorted(alive) if alive is not None else None}


# CL58: the orchestrator's resume sections that posts, comments and sessions do not hold, so a change in one shows in
# a delta (CL39's web environment record printed "nothing new"). Checked and left out: train_lines (it ages with the
# clock: every delta would show it), owner_lines and autonomy_lines (config text, no action), audit_lines and
# memory_line (reports, not something to act on), split/start/inherit lines (from posts and comments: covered).
RESUME_SECTIONS = (("red_main", "Red on main (fix these first: every part meets them)"),
                   ("web_env", "Web environment (several repos)"),
                   ("land", None),                  # _board_facts.LAND_HEADING, read when printed: never K() at import
                   ("unreached", "Parts that could not reach their orchestrator (to claim)"),
                   ("loops", "Loops: parts stopped, waiting for your decision"),
                   ("promised", "Steps you said you would add, not on the board"),
                   ("git_copy", "The record is git, and it is behind"))


def _resume_sections(m, posts, comments, db_path=None):
    """{key: [lines]} of RESUME_SECTIONS as the whole orchestrator resume would print them; a section that fails is
    left out (never lose the delta over one)."""
    out = {}
    makers = {"red_main": lambda: _step_new.red_main_lines(posts)[2:],
              "web_env": lambda: [x for x in [_artifact.web_env_state(posts, comments)[1]] if x],
              "land": lambda: _board_facts.land_lines(posts),
              "unreached": lambda: _sessions.unreached_lines(posts),
              "loops": lambda: _sessions.loop_lines(posts)[2:],
              "promised": lambda: _sessions.promised_lines(posts, comments)[3:],
              "git_copy": lambda: ["- " + x for x in _guide.git_copy_lines(m, db_path)]}
    for key, _ in RESUME_SECTIONS:
        try:
            out[key] = [str(x) for x in (makers[key]() or []) if str(x).strip()]
        except Exception:  # noqa: BLE001
            pass
    return out


def resume_section_lines(old, new):
    """The RESUME_SECTIONS whose text changed between two snapshots, each printed whole as it is now."""
    os_, ns = old.get("sections"), new.get("sections")
    if not isinstance(os_, dict) or not isinstance(ns, dict):
        return []                                       # a snapshot from before CL58: nothing to compare
    out = []
    for key, head in RESUME_SECTIONS:
        if key not in os_ or key not in ns or os_[key] == ns[key]:
            continue
        out += ["", "## %s" % (head or _board_facts.LAND_HEADING)] + (ns[key] or ["- (cleared since)"])
    return out


def _resume_docs(m, db_path=None):
    """The host's posts and comments, and each attached board's under `repo:<id>/` (so a change there shows too)."""
    posts, comments = _compact._load_board_docs(m, db_path=db_path)
    posts, comments = dict(posts or {}), dict(comments or {})
    try:
        for b in _index._attached_boards()[0]:
            for pid, p in (b.get("posts") or {}).items():
                posts["repo:%s/%s" % (b["id"], pid)] = dict(p, _board=b["id"])
            for cid, c in (b.get("comments") or {}).items():
                comments["repo:%s/%s" % (b["id"], cid)] = dict(c, _board=b["id"])
    except Exception:  # noqa: BLE001 - never lose the host's delta over an attached board
        pass
    return posts, comments


def _is_q(p):
    return p.get("kind") == "question" or p.get("column") == "question"


def resume_delta_lines(old, new, since_hhmm, me=None):
    """What changed between two snapshots, grouped; [] when nothing did."""
    op, np_ = old.get("posts") or {}, new.get("posts") or {}
    steps, qs, sess, his, others = [], [], [], [], []

    def name(pid, p):
        return "%s%s" % (("%s " % p["part"]) if p.get("part") else "", (p.get("title") or pid)[:70]) + " (`%s`)" % pid

    for pid in sorted(set(op) | set(np_)):
        a, b = op.get(pid), np_.get(pid)
        if a == b:
            continue
        p = b or a
        bucket = qs if _is_q(p) else steps if (p.get("part") or p.get("train")) and not pid.split("/")[-1].startswith("_") else others
        if a is None:
            bucket.append("- new: %s, %s" % (name(pid, b), _state.parse_status(b).raw or b.get("column") or "open"))
            continue
        if b is None:
            bucket.append("- gone: %s" % name(pid, a))
            continue
        what = []
        for k in ("status", "column"):
            if a.get(k) != b.get(k):
                what.append("%s %s -> %s" % (k, a.get(k) or "-", b.get(k) or "-"))
        if a.get("session_id") != b.get("session_id"):
            sess.append("- %s: session %s -> %s" % (name(pid, b), a.get("session_id") or "none", b.get("session_id") or "none"))
        if not what and a.get("updated_at") != b.get("updated_at"):
            what.append("updated%s" % ((" by %s" % b["from"]) if b.get("from") and b.get("from") != me else ""))
        if what:
            bucket.append("- %s: %s" % (name(pid, b), ", ".join(what)))
    oa, na = old.get("alive"), new.get("alive")
    if oa is not None and na is not None and oa != na:
        sess += ["- now running: %s" % x for x in sorted(set(na) - set(oa))]
        sess += ["- ended: %s" % x for x in sorted(set(oa) - set(na))]
    oc, nc = old.get("comments") or {}, new.get("comments") or {}
    per_post = {}
    for cid in sorted(set(nc) - set(oc)):
        c = nc[cid]
        if c["his"]:
            his.append("- %s on %s: %s" % (cid, c["post_id"], c["text"]))
        elif c["from"] == "owner":
            his.append("- %s on %s: %s" % (cid, c["post_id"], "a Like" if c["like"] else "answered %s" % c["answer"] if c["answer"] else c["text"]))
        else:
            per_post.setdefault((c["post_id"], c["from"]), []).append(cid)
    for (pid, frm), ids in sorted(per_post.items()):
        others.append("- %s wrote %d comment%s on %s (%s)" % (frm or "someone", len(ids), "" if len(ids) == 1 else "s", pid,
                                                               ", ".join(ids[:3]) + (", ..." if len(ids) > 3 else "")))
    gone_open = sorted(set(old.get("open") or []) - set(new.get("open") or []))
    if gone_open:
        his.append("- answered since: %s" % ", ".join(gone_open))
    still = sorted(set(new.get("open") or []) & set(old.get("open") or []))
    out = resume_section_lines(old, new)
    for head, rows in (("Steps", steps), ("Sessions", sess), ("Questions", qs), ("The owner's comments", his),
                       ("Other writers", others)):
        if rows:
            out += ["", "## %s" % head] + rows
    if out and still:
        out += ["", "Still unanswered of his (from before): %s" % ", ".join(still)]
    return out


def resume_delta(m, role=None, session=None, db_path=None, cli=None, full=False, now=None, alive=None):
    """-> the text to print instead of the whole resume, or None (print it whole). Saves this read's snapshot either
    way, so the next resume of this session prints only what changed since this one."""
    if role not in RESUME_DELTA_ROLES:
        return None
    path = resume_state_path(session, role)
    if not path:
        return None                                     # no session id: every resume is whole
    now = now or datetime.now(timezone.utc)
    posts, comments = _resume_docs(m, db_path=db_path)
    if alive is None:
        alive = _board_facts._alive_sessions() if _board_git._rule("alive_check", cli) == "claude_agents" else None
    snap = _resume_snapshot(posts, comments, alive)
    if role == "orchestrator":
        snap["sections"] = _resume_sections(m, posts, comments, db_path=db_path)
    try:
        with open(path, encoding="utf-8") as fh:
            old = json.load(fh)
    except (OSError, ValueError):
        old = None
    gen = _handover_gen(role)
    state = {"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "gen": gen, "db": db_path or "", "snap": snap}
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(state, fh, ensure_ascii=False)
        os.replace(path + ".tmp", path)
    except OSError:
        return None
    if full or not isinstance(old, dict) or old.get("gen", "") != gen or old.get("db", "") != (db_path or ""):
        return None                                     # the first of this session, a hand-over, or asked whole
    hhmm = str(old.get("at") or "")[11:16] or "?"
    rows = resume_delta_lines(old.get("snap") or {}, snap, hhmm, me=role or "orchestrator")
    if not rows:
        return "Resume: nothing new since %s UTC (the whole: `kit.py resume%s --full`).\n" % (
            hhmm, " --role %s" % role if role else "")
    return "\n".join(["# Resume: what changed since %s UTC (the whole: `kit.py resume%s --full`)" % (
        hhmm, " --role %s" % role if role else "")] + rows) + "\n"


def start_delta(m, role, db_path=None, cli=None, now=None, alive=None):
    """P3.2c: M5's delta, now `start`'s: what changed (steps, sessions, questions, the owner's comments, other writers)
    since this role's last `start` in this clone, after the brief; the snapshot is saved for the next one. Whole
    resume sections are left out (12.7 s on a 336-post board, past the first-prompt hook's timeout). None: nothing to
    compare with (the first start here), or not an orchestrator."""
    if role not in RESUME_DELTA_ROLES:
        return None
    key = (role or "orchestrator") + ("-db-" + hashlib.sha1(os.path.abspath(db_path).encode()).hexdigest()[:10] if db_path else "")
    path = os.path.join(K("ROOT"), ".kit", "run", "resume", "start-%s.json" % key)   # a named --db never touches the board's
    now = now or datetime.now(timezone.utc)
    try:
        posts, comments = _resume_docs(m, db_path=db_path)
    except Exception:  # noqa: BLE001 - a delta never stops a start
        return None
    if alive is None:
        alive = _board_facts._alive_sessions() if _board_git._rule("alive_check", cli) == "claude_agents" else None
    snap = _resume_snapshot(posts, comments, alive)
    try:
        with open(path, encoding="utf-8") as fh:
            old = json.load(fh)
    except (OSError, ValueError):
        old = None
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + ".tmp", "w", encoding="utf-8") as fh:
            json.dump({"at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "db": db_path or "", "snap": snap}, fh, ensure_ascii=False)
        os.replace(path + ".tmp", path)
    except OSError:
        return None
    if not isinstance(old, dict) or old.get("db", "") != (db_path or ""):
        return None
    hhmm = str(old.get("at") or "")[11:16] or "?"
    rows = resume_delta_lines(old.get("snap") or {}, snap, hhmm, me=role or "orchestrator")
    if not rows:
        return "Since the last start (%s UTC): nothing new.\n" % hhmm
    return "\n".join(["## Since the last start (%s UTC)" % hhmm] + rows) + "\n"


# ---------------------------------------------------------------- CL32: resume per role, the lessons, real-project tests
ROLES = ("orchestrator", "part", "clerk", "review")
LESSON_HEAD = re.compile(r"^##\s+([A-Za-z0-9][\w.-]*)\s*:\s*(.+?)\s*$")
DOC_LESSON = re.compile(r"(?im)(?:^\s*(?:[#>*_-]+\s*|\d+[.)]\s*)*(?:\*\*|__)?|\*\*|__)lesson\s+([0-9]+[a-z]?)\b")
# a change that touches one of these needs a dry run on a real project before `done` (CL32: CL29's compact passed the
# kit's suite and failed on Harmonize; a kit part's session had only anlonlt/board)
REAL_PROJECT_AREAS = ("compact", "install", "resume", "hook", "artifact")


def _kit_lessons_paths():
    """The kit's own lessons (shipped with the kit: kit/lessons.md here, .kit/lessons.md in a project), then this
    project's (the memory's lessons/*.md)."""
    out = [p for p in (os.path.join(K("ROOT"), "kit", "lessons.md"), os.path.join(K("ROOT"), ".kit", "lessons.md")) if os.path.isfile(p)]
    out = out[:1]                                    # the kit repo has both (the source and its install): read one
    out += sorted(glob.glob(os.path.join(_artifact._resolve_memory_dir(), "lessons", "*.md")))
    return out


def parse_lessons(text, source=""):
    """[{id, title, roles, files, from, where, check, text, source}] from lesson Markdown: `## <id>: <title>`, then `roles:`,
    optional `files:` (globs), `from:` (where it was first written), `where: attached` (only a project that has another
    repo attached, or the kit's own) and `check:` (what enforces it, M7: test:/hook:/code:/refusal:) lines, then the
    lesson itself."""
    out, cur = [], None
    for n, line in enumerate(text.splitlines(), 1):
        m = LESSON_HEAD.match(line)
        if m:
            cur = {"id": m.group(1), "title": m.group(2), "roles": [], "files": [], "from": "", "where": "", "check": "", "replaces": "",
                   "replaced_by": "", "confirmed": "", "text": [], "source": source, "_file": source, "line": n}
            out.append(cur)
            continue
        if cur is None:
            continue
        kv = re.match(r"^(roles|files|from|where|check|replaces|replaced_by|confirmed)\s*:\s*(.*)$", line.strip(), re.I)
        if kv and not cur["text"]:
            k, v = kv.group(1).lower(), kv.group(2).strip()
            cur[k] = [x.strip() for x in re.split(r"[,\s]+", v) if x.strip()] if k in ("roles", "files") else v
            continue
        if line.strip() or cur["text"]:
            cur["text"].append(line.rstrip())
    for c in out:
        c["roles"] = [r.lower() for r in c["roles"]]
        c["text"] = "\n".join(c["text"]).strip()
    return out


def all_lessons():
    """The live lessons: a lesson the archive holds as replaced is gone, even from an installed .kit/lessons.md (M8)."""
    out = []
    for p in _kit_lessons_paths():
        try:
            with open(p, encoding="utf-8") as fh:
                out += parse_lessons(fh.read(), os.path.relpath(p, K("ROOT")))
        except OSError:
            continue
    gone = {x["id"] for x in archived_lessons() if x.get("replaced_by")}
    return [x for x in out if x["id"] not in gone]


def _lessons_archive():
    return os.path.join(_artifact._resolve_memory_dir(), "archive", "lessons.md")


def archived_lessons():
    try:
        with open(_lessons_archive(), encoding="utf-8") as fh:
            return parse_lessons(fh.read(), os.path.relpath(_lessons_archive(), K("ROOT")))
    except OSError:
        return []


def _touches(globs, files):
    return any(fnmatch.fnmatch(f, g) or fnmatch.fnmatch(os.path.basename(f), g) for g in globs for f in files)


def _attaches_repos():
    """This project works on another repo too (one is attached), or it is the kit's own."""
    return bool(_doctor._is_kit_source_repo(K("ROOT")) or _posts._kit_config().get("portfolio") or os.path.isdir(os.path.join(K("ROOT"), ".kit", "attached")))


def lessons_for(role, files=None):
    """The lessons a role needs: tagged with it (or `all`); for a part with files, a lesson with `files:` only when it
    touches one of them (a lesson with no files applies to every part)."""
    out = []
    for les in all_lessons():
        if role not in les["roles"] and "all" not in les["roles"]:
            continue
        if les["where"] == "attached" and not _attaches_repos():
            continue
        if role == "part" and les["files"] and files is not None and not _touches(les["files"], files):
            continue
        out.append(les)
    return out


def lessons_check():
    """Errors: a lesson with no roles or an unknown role (refused: nobody would get it); a lesson a project doc
    names (`Lesson 51a` in docs/ORCHESTRATION.md) that the memory does not hold (refused: no resume reads docs)."""
    err = []
    les = all_lessons()
    for x in les:
        if not x["roles"]:
            err.append("lesson %s (%s): no roles: add `roles: %s` under its heading" % (x["id"], x["source"], "|".join(ROLES)))
        bad = [r for r in x["roles"] if r not in ROLES and r != "all"]
        if bad:
            err.append("lesson %s (%s): unknown role %s (roles: %s, all)" % (x["id"], x["source"], ", ".join(bad), ", ".join(ROLES)))
    for x in les:
        why = _led_call("check_error", x.get("check"))
        if why:
            err.append("lesson %s (%s): %s" % (x["id"], x["source"], why))
        vague = _led_call("vague_remedy", x["text"], x.get("check"))
        if vague:
            err.append("lesson %s (%s): its remedy is %r: a lesson names the test, hook, refusal or code that keeps the mistake "
                       "from coming back (`check:` under its heading)" % (x["id"], x["source"], vague))
    for i, rel in _doc_only_lessons(les):
        err.append("lesson %s lives only in %s: move it into the memory, tagged with its roles: "
                   "`python3 -I .kit/kit.py lesson add %s --roles <roles> --from \"%s %s\" --title ... --text ...`"
                   % (i, rel, i, rel, i))
    return err


def _led_call(name, *args, **kw):
    """A kit/ledger.py function, or None when this install has no ledger (an old copy)."""
    led = _memory._load_ledger_mod()
    f = getattr(led, name, None) if led is not None else None
    return f(*args, **kw) if f else None


def _whole_file_lessons():
    """The memory's lesson files written as one lesson a file (`lessons/<date>-<slug>.md`: symptom, cause, remedy; no
    `## <id>:` heading): each is an entry, its id the file's name, its check a `check:` line in it, its date in its name."""
    out = []
    for p in sorted(glob.glob(os.path.join(_artifact._resolve_memory_dir(), "lessons", "*.md"))):
        try:
            with open(p, encoding="utf-8") as fh:
                text = fh.read()
        except (OSError, UnicodeDecodeError):
            continue
        if parse_lessons(text):
            continue
        m = re.search(r"(?mi)^\s*check\s*:\s*(.+?)\s*$", text)
        t = re.search(r"(?m)^#+\s*(.+?)\s*$", text)
        out.append({"id": os.path.splitext(os.path.basename(p))[0], "title": t.group(1) if t else "", "roles": [], "files": [],
                    "from": "", "where": "", "check": m.group(1) if m else "", "text": text.strip(),
                    "source": os.path.relpath(p, K("ROOT")), "_file": os.path.relpath(p, K("ROOT"))})
    return out


def memory_entries():
    """M7: every memory entry a check can hold: the lessons (a heading each, or one a file), and the ledger's live rows
    (fields excepted)."""
    out = list(all_lessons()) + _whole_file_lessons()
    led = _memory._load_ledger_mod()
    if led is not None:
        try:
            rows = led.load_entries(_artifact._resolve_memory_dir(), kit_root=K("ROOT"))
        except (OSError, ValueError):
            rows = []
        out += [r for r in rows if _state.parse_status(r).raw == "active" and r.get("kind") in getattr(led, "CHECKED_KINDS", ())]
    return out


def memory_checks(run=False):
    """[{id, status: ok|fail|unchecked, why, since, checks}] for every memory entry; run=True runs the tests and keeps
    their results (.kit/run/memory-checks.json) for the resume and the hook, which never run one."""
    led = _memory._load_ledger_mod()
    if led is None or not hasattr(led, "check_entry"):
        return []
    ents = memory_entries()
    cache = led.read_checks_cache(K("ROOT"))
    res = [led.check_entry(K("ROOT"), e, run=run, cache=cache) for e in ents]
    if run:
        led.write_checks_cache(K("ROOT"), res, {e["id"]: led.entry_check_value(e) or "" for e in ents})
    return res


def memory_sweep(close=True):
    """SW3: the sweep's lines (kit/ledger.py sweep): live rows fixed in code closed to the archive with their commit,
    dead names in the memory, the hooks' and guides' rules and the workflow file, the unchecked, the come-backs. Never
    the unchecked again here: `lessons check` lists those itself."""
    led = _memory._load_ledger_mod()
    if led is None or not hasattr(led, "sweep"):
        return []
    md = _artifact._resolve_memory_dir()
    if not os.path.isdir(md):
        return []
    res = led.sweep(md, K("ROOT"), close=close)
    res["unchecked"] = []
    res["failing"] = []                          # `lessons check` says a failing check as REFUSED already
    return led.sweep_lines(res)


def alarm_lines():
    """M10: (first, then) lines for the orchestrator's resume; a broken ledger is said, never hidden."""
    try:
        r = _led_call("alarm_lines", _artifact._resolve_memory_dir(), kit_root=K("ROOT"), steps=_memory.design_steps(), root=K("ROOT"))
    except Exception as e:
        return ["- the ledger's fix kinds and rules could not be read: %s" % e], []
    first, then = r or ([], [])
    d6 = lambda ls: [l.replace("--train <train>", "--post <the step that knows most about it> (D6: never a new step)")  # noqa: E731
                     .replace("plan a design step, not a fourth patch", "hand it to the step that knows most, not a fourth patch")
                     for l in ls]
    return d6(first), d6(then)


def route_due_lines():
    """EM3: the orchestrator's resume (each Done, a hand-over's first one): one line when the session-end counter asks a
    routing, how this platform runs it (`memory_routing` row); [] when not due. A broken ledger is said."""
    md = _artifact._resolve_memory_dir()
    own = os.path.dirname(os.path.dirname(os.path.abspath(K("__file__"))))
    if os.environ.get("KIT_TEST") and os.path.abspath(md).startswith(own + os.sep):
        return []                            # a test run never reads the real repo's ledger
    try:
        due = (_led_call("routing_counter", md) or {}).get("due") or ""
    except Exception as e:  # noqa: BLE001
        return ["- the memory routing counter could not be read: %s" % e]
    if not due:
        return []
    how = _board_git._rule("memory_routing")
    if how == "agent":
        return ["- " + _memory.ROUTE_AGENT_LINE % due]
    if how == "subagent":
        return ["- ROUTE: %s. Route the memory now: invoke_subagent kit-route, \"route the memory\" (it runs `kit.py ledger "
                "route --apply` and reports one line); never route it yourself." % due]
    return ["- ROUTE: %s. Run `python3 -I .kit/kit.py ledger route --apply` (no subagent here): its one line is the "
            "report." % due]


def design_gate(cmd):
    """CL72: `kit.py launch` and `kit.py land` refuse while an item of resume's "First: what keeps coming back" has no
    `kit.py ledger design` entry: '' when none, else the refusal (each item, its ids, the command that records it)."""
    md = _artifact._resolve_memory_dir()
    own = os.path.dirname(os.path.dirname(os.path.abspath(K("__file__"))))
    if os.environ.get("KIT_TEST") and os.path.abspath(md).startswith(own + os.sep):
        return ""                            # a test run never reads the real repo's ledger (its own temp one: yes)
    try:
        items = _led_call("open_items", md, kit_root=K("ROOT"), steps=_memory.design_steps(), root=K("ROOT")) or []
    except Exception as e:                   # a broken ledger is said, never hidden; it blocks nothing by itself
        print("(the ledger could not be read for the design gate: %s)" % e, file=sys.stderr)
        return ""
    if not items:
        return ""
    lines = ["NOT %s: %d item(s) of \"First: what keeps coming back\" have no check that fails under a break, and no live "
             "design step (CL72, EM1: bookkeeping never satisfies a gate). Plan the step for each (TaskCreate {train, part}), "
             "record it, then %s again:" % (cmd.upper(), len(items), cmd)]
    for it in items:
        lines.append("- %s (%s): `%s`" % (it["what"], ", ".join(it["ids"]) or it["kind"], it["command"]))
    return "\n".join(lines)


def memory_line():
    """The orchestrator's one line: entries checked, failing, unchecked."""
    led = _memory._load_ledger_mod()
    if led is None or not hasattr(led, "memory_line"):
        return ""
    return led.memory_line(memory_checks(run=False), led.read_checks_cache(K("ROOT")).get("at", ""))


def _doc_only_lessons(les):
    """[(id, doc)] of the lessons a project doc names that the memory does not hold."""
    out = []
    known = {x["id"].lower() for x in les} | {x["from"].split()[-1].lower() for x in les if x["from"]}
    docs = [p for p in glob.glob(os.path.join(K("ROOT"), "docs", "**", "*.md"), recursive=True)
            if "%sprompts%s" % (os.sep, os.sep) not in p] + glob.glob(os.path.join(K("ROOT"), "*.md"))
    for p in sorted(set(docs)):
        try:
            with open(p, encoding="utf-8") as fh:
                ids = DOC_LESSON.findall(fh.read())
        except (OSError, UnicodeDecodeError):
            continue
        rel = os.path.relpath(p, K("ROOT"))
        for i in sorted(set(x.lower() for x in ids)):
            if i not in known:
                out.append((i, rel))
    return out


def _refused_lines():
    """What `resume` says of refused lessons: one line a doc (`kit.py lessons check` names each with its command)."""
    docs = {}
    for i, rel in _doc_only_lessons(all_lessons()):
        docs.setdefault(rel, []).append(i)
    out = ["- " + e for e in lessons_check() if " lives only in " not in e]
    for rel, ids in docs.items():
        out.append("- %d only in %s (%s): `python3 -I .kit/kit.py lessons check` gives the command for each" % (len(ids), rel, ", ".join(ids)))
    return out


def lesson_add(lid, roles, title, text, files=(), frm="", check="", replaces=""):
    res = _lesson_add(lid, roles, title, text, files, frm, check)
    if res.get("ok") and replaces:
        r = _memory.memory_replace(res["lesson"], replaces)
        res.update({"replaced": r} if r.get("ok") else {"error": r.get("error")})
    return res


def _lesson_add(lid, roles, title, text, files=(), frm="", check=""):
    """A lesson into the memory. It names its check (M7): without one it is written "unchecked" and the answer proposes
    one; a remedy that is only "be careful" with no check is refused."""
    roles = [r.strip().lower() for r in roles if r.strip()]
    if not roles:
        return {"error": "a lesson needs its roles (--roles %s): one no role reads is never read" % ",".join(ROLES)}
    bad = [r for r in roles if r not in ROLES and r != "all"]
    if bad:
        return {"error": "unknown role %s (roles: %s, all)" % (", ".join(bad), ", ".join(ROLES))}
    lid = re.sub(r"[^\w.-]+", "-", str(lid)).strip("-")
    if not lid or not str(title).strip() or not str(text).strip():
        return {"error": "a lesson needs an id, a title and its text"}
    check = str(check or "").strip()
    why = _led_call("check_error", check)
    if why:
        return {"error": why}
    proposed = "" if check else (_led_call("propose_check", K("ROOT"), title, text, list(files)) or "")
    vague = _led_call("vague_remedy", "%s %s" % (title, text), check)
    if vague:
        return {"error": "the remedy is %r: name what keeps the mistake from coming back (a test, a hook, a refusal in a "
                         "command, the code) with --check%s" % (vague, (", e.g. --check \"%s\"" % proposed) if proposed else ""),
                "proposed_check": proposed}
    if check:
        r = _led_call("check_entry", K("ROOT"), {"id": lid, "check": check}, run=False)
        if r and _state.parse_status(r).raw == "fail":
            return {"error": "--check %s: %s" % (check, r["why"])}
    d = os.path.join(_artifact._resolve_memory_dir(), "lessons")
    os.makedirs(d, exist_ok=True)
    path = os.path.join(d, "%s.md" % lid)
    body = ["## %s: %s" % (lid, title.strip()), "roles: %s" % ", ".join(roles)]
    if files:
        body.append("files: %s" % ", ".join(files))
    if frm:
        body.append("from: %s" % frm)
    if check:
        body.append("check: %s" % check)
    body.append("confirmed: %s" % datetime.now(timezone.utc).strftime("%Y-%m-%d"))     # M8: dated from the day it is written
    body += ["", text.strip(), ""]
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(body))
    out = {"ok": True, "lesson": lid, "path": os.path.relpath(path, K("ROOT"))}
    if not check:
        out["unchecked"] = ("nothing runs it: it is given to sessions as unchecked. Add its check: a `check:` line under its "
                            "heading%s" % ((", proposed: `check: %s`" % proposed) if proposed else ""))
        out["proposed_check"] = proposed
    return out


def lessons_enforced_cmd(role=None):
    """EM6: the one command that prints the lessons a check enforces (the ones resume and `kit.py lessons` leave out)."""
    return "python3 -I .kit/kit.py lessons%s --enforced" % ((" --role %s" % role) if role else "")


def _lesson_lines(les, role=None, enforced=False):
    """EM5 (the owner, 2026-12-04: "go ahead with the Gemini fixes"): a lesson a hook, test or refusal enforces, whose check
    holds, prints 0 lines (one count line says they exist); only the unenforced, the unchecked and the failing are printed.
    EM6 (EM5's real-project run: "the count line points at `kit.py lessons`, the command that hides them"): the count line
    names the command that prints them, `kit.py lessons [--role R] --enforced`; with `enforced` every lesson prints."""
    out, quiet = [], []
    led = _memory._load_ledger_mod()
    note = getattr(led, "check_note", None) if led is not None else None
    cache = led.read_checks_cache(K("ROOT")) if note else {}
    for x in les:
        why = note(K("ROOT"), x, cache) if note else ""
        if not enforced and led is not None and not why and led.is_hook_enforced({"enforced_by": x.get("check")}):
            quiet.append(x["id"])
            continue
        out.append("- **%s** %s%s: %s%s" % (x["id"], x["title"], (" (files %s)" % ", ".join(x["files"])) if x["files"] else "",
                                            x["text"].replace("\n", " "), why))
    if quiet:
        out.append("*(+ %d lessons a check enforces (%s): not repeated here; `%s` prints them)*"
                   % (len(quiet), ", ".join(quiet), lessons_enforced_cmd(role)))
    return out or ["- (none tagged for this role)"]


