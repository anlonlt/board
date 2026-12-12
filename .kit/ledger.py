#!/usr/bin/env python3
"""3-layer Episodic -> Semantic memory ledger for the board kit (CL34 + distillation).

Layers:
  1. Observations (kind=observation|rule|lesson): silently logged with verbatim owner quote + source ID,
     active immediately in their narrow scope (zero approval friction).
  2. Mechanical invariants (enforced_by=hook:<name>|test:<name>): enforced silently by hooks/tests;
     never dumped into `kit.py resume` (only a 1-line count is shown, keeping startup tokens bounded).
  3. Distilled Principles (kind=principle): when ~3+ observations cluster around a theme, `distil`
     surfaces them and `propose` creates 1 compact Principle citing all underlying quotes. When the
     owner confirms (`confirm`), the Principle becomes active everywhere and the granular observations
     are marked `subsumed_by: <pid>` — staying in git as traceable evidence while disappearing from
     startup prompts. A row the principle `keeps` (an exact line: "never a link in chat") stays, printed under it: a
     principle says why and covers what no row names, it does not replace an exact line. `--refines P1` offers a
     principle new rows in its vein: its wording hardens, the owner confirms, the old one is replaced.
  P4.1: the flow from entries to principles and checks runs by itself at every landing (kitcore/distil.py). The
  field layer (0 entries ever), `moves` and EM3's routing to steps through the kit-route agent are gone.

Also supports `kind=decision` (with `because:` and `rejected:`) so settled architectural/product
choices are never re-litigated.

A row never goes to the clerk: it only routes, and its rules are the kit's own prompt (kit/*/clerk.template.md).

Storage: Markdown, one file per entry at `<memory_dir>/ledger/<id>.md` (LF2, the owner 2026-12-12: "files meant to be
modified ... are transformed into a format that allows for this"): two branches that each add an entry add two files,
never two lines of one file. A new entry's id is unique by itself (`D-<UTC time>-<session>`, like a comment's id); its
short number (D28) is given by `land` on the merged tree (`number_pending`), never by the writer. A theme's member is a
field of the entry (`principle: T<n>`, or `in_theme: <name>` under no principle yet), not a line of themes.md. A memory
with no `ledger/` folder still reads and writes the one file `<memory_dir>/ledger.md` as before; `kit.py ledger migrate`
moves it (install does it for each project). The kit's own layer stays one file (`kit/ledger.md` / `.kit/ledger.md`).
No external dependencies (stdlib only).
"""
import contextlib
import fnmatch
import hashlib
import json
import os
import re
import tempfile
from datetime import datetime, timezone

try:
    import fcntl
except ImportError:      # Windows
    fcntl = None
    import msvcrt

KINDS = ("observation", "rule", "decision", "principle", "lesson", "fix")
MOMENTS = ("ask", "report", "launch", "review")
# EM1 (the owner, 2026-12-02): an entry with no check is "open", shown as such; `review` (the old default) reads the same
OPEN = "open"
NO_CHECK = ("open", "review")
STATUSES = ("active", "proposed", "subsumed", "replaced", "archived", "dropped", "closed")   # SW3: closed = fixed in code
LIVE = ("active", "proposed")
# Scope precedence: more specific scopes sort first when resolving overlaps.
SCOPE_RANK = {"files": 4, "train": 3, "role": 2, "project": 1, "all": 0}
STOP_WORDS = frozenset({
    "the", "and", "for", "that", "this", "with", "from", "into", "when", "only", "never", "always",
    "must", "should", "not", "are", "was", "were", "have", "has", "had", "not", "all", "any", "each",
    "every", "use", "using", "used", "make", "keep", "run", "runs", "its", "their", "your", "our",
    "you", "they", "them", "she", "his", "her", "one", "two", "new", "old", "also", "then", "than",
})
ENTRY_HEAD = re.compile(r"^##\s+([A-Za-z0-9][A-Za-z0-9_.-]*)\s*\(([^)]+)\)\s*:\s*(.+?)\s*$")   # a lesson id may start with a digit
KV_LINE = re.compile(r"^([a-z_]+)\s*:\s*(.*)$")
ID_RE = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]*$")
MULTILINE = ("quote", "because", "rejected", "text")     # kept line by line: "  | <line>" under the first
CONT = "  |"
SCOPE_ROLES = ("orchestrator", "part", "review")


def _lines(value):
    """Verbatim text as lines: every line break a file or an editor could read as one becomes \\n."""
    return re.sub(r"\r\n|[\r\v\f\x1c-\x1e\x85\u2028\u2029]", "\n", str(value or "")).strip().split("\n")


def _flat(value):
    return re.sub(r"\s+", " ", str(value or "")).strip()


@contextlib.contextmanager
def _locked(memory_dir):
    """One writer at a time: read, change and write happen under this lock (a machine-local file, never in git)."""
    key = hashlib.sha1(os.path.realpath(memory_dir).encode("utf-8")).hexdigest()[:16]
    fh = open(os.path.join(tempfile.gettempdir(), "kit-ledger-%s.lock" % key), "a+")
    try:
        if fcntl is not None:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        else:
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_LOCK, 1)
        yield
    finally:
        fh.close()                                # closing frees the lock


def scope_error(scope):
    """Why a scope is refused (None: fine). An unknown scope would reach every role: it is never guessed."""
    for s in (x for g in scope_groups(scope) for x in g):
        head, _, val = s.partition(":")
        head, val = head.strip().lower(), val.strip()
        if head == "role" and val.lower() == "clerk":
            return ("scope role:clerk refused: the clerk only routes and reads no ledger; its rules are the kit's "
                    "(kit/*/clerk.template.md)")
        if head in ("all", "project") and not val:
            continue
        if head == "role" and val.lower() in SCOPE_ROLES:
            continue
        if head in ("train", "files") and val:
            continue
        return "unknown scope %r (all, project, role:%s, train:<name>, files:<glob>)" % (s, "|".join(SCOPE_ROLES))
    return None


def _reach(scope):
    """A scope as a comparable set; `project` and `all` reach the same sessions of one project."""
    return frozenset(frozenset("all" if s.lower() == "project" else s.lower() if s.lower().startswith(("role:", "all")) else s
                               for s in g) for g in scope_groups(scope))


def _now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def scope_groups(scope):
    """A scope as its alternatives, each a list that must hold together: `role:orchestrator | train:bd, role:part` is
    the orchestrator, or a part of train bd."""
    text = ", ".join(str(x) for x in scope) if isinstance(scope, (list, tuple, set)) else str(scope or "project")
    out = []
    for alt in text.split("|"):
        g = [t.strip() for t in re.split(r"[,;]+", alt) if t.strip()]
        if g:
            out.append(list(dict.fromkeys(g)))
    return out or [["project"]]


def _norm_scopes(scope):
    """The scope as it is kept: its terms, with "|" between alternatives."""
    out = []
    for g in scope_groups(scope):
        out += (["|"] if out else []) + g
    return out


def scope_text(scope):
    return " | ".join(", ".join(g) for g in scope_groups(scope))


def _is_files_group(g):
    return any(s.lower().startswith("files:") for s in g)


def scope_priority(scopes):
    best = 0
    for s in _norm_scopes(scopes):
        head = s.split(":", 1)[0].strip().lower()
        best = max(best, SCOPE_RANK.get(head, 1))
    return best


def _norm_word(w):
    """One word however it is inflected: "lands" is "land" (the plural or verb "s" _norm_topic drops too)."""
    return re.sub(r"(?<=[a-z]{3})s$", "", str(w or "").lower())


def _keywords(text):
    words = re.findall(r"[a-z0-9]{3,}", str(text or "").lower())
    return {_norm_word(w) for w in words if w not in STOP_WORDS} - STOP_WORDS


def entry_keywords(e):
    """An entry's words: its summary's and its `keywords:` (the words of the decisions that met it, see learn_keywords)."""
    return _keywords(e.get("summary")) | {_norm_word(k) for k in e.get("keywords") or []}


def learn_keywords(entry, text):
    """The words of `text` the entry lacks join its `keywords:`, so a search with them finds it. Returns them."""
    new = sorted(_keywords(text) - entry_keywords(entry))
    if new:
        entry["keywords"] = sorted(set(entry.get("keywords") or []) | set(new))
    return new


def search(entries, text):
    """The live entries whose words (summary and keywords) hold every word of `text`."""
    want = _keywords(text)
    return [e for e in entries if want and e.get("status") in LIVE and want <= entry_keywords(e)]


def ledger_path(memory_dir):
    return os.path.join(memory_dir, "ledger.md")


def parse_ledger(text, source=""):
    """Parse Markdown ledger into list of entry dicts."""
    entries = []
    cur = None
    last = None
    for line in str(text or "").split("\n"):
        if cur is not None and last in MULTILINE and line.startswith(CONT):
            rest = line[len(CONT):]
            cur[last] += "\n" + (rest[1:] if rest.startswith(" ") else rest)
            continue
        m = ENTRY_HEAD.match(line)
        if m:
            meta = [x.strip().lower() for x in m.group(2).split(",")]
            kind = meta[0] if meta and meta[0] in KINDS else "observation"
            status = meta[1] if len(meta) > 1 and meta[1] in STATUSES else "active"
            cur = {
                "id": m.group(1),
                "kind": kind,
                "status": status,
                "summary": m.group(3).strip(),
                "scope": ["project"],
                "enforced_by": OPEN,
                "quote": "",
                "source": "",
                "theme": "",
                "topic": "",
                "because": "",
                "rejected": "",
                "subsumes": [],
                "subsumed_by": "",
                "replaces": "",
                "replaced_by": "",
                "confirmed_by": "",
                "confirmed_at": "",
                "keeps": [],
                "keywords": [],
                "opens": "",
                "not_for": "",
                "broke": "",
                "design": "",
                "design_at": "",
                "design_check": "",
                "design_breaks": "",
                "design_proved": "",
                "created_at": "",
                "rewritten_at": "",
                "said": "",
                "uid": "",               # LF2: the id it was written under, before land gave it its short number
                "principle": "",         # LF2: the principle it is a member of (themes.md defines the principle)
                "in_theme": "",          # LF2: the theme it is placed in under no principle yet (TH1)
                "closed_by": "",
                "closed_at": "",
                "trigger": "",           # M1: the actions that bring it (`tool:<Name>`, `cmd:<words>`), `;` between
                "roles": [],             # a lesson (`kit.py lesson add`): the roles resume gives it to,
                "where": "",             # `attached` (only a project with another repo attached, or the kit's own),
                "files": [],             # the files that bring it to a part (and the JIT hook), and its words
                "text": "",
                "_file": source,
            }
            entries.append(cur)
            last = None
            continue
        if cur is None:
            continue
        kv = KV_LINE.match(line.rstrip())
        if not kv:
            continue
        k, v = kv.group(1).lower(), kv.group(2).strip()
        last = k
        if k == "scope":
            cur["scope"] = _norm_scopes(v)
        elif k in ("subsumes", "keeps", "roles", "files", "keywords"):
            cur[k] = [x.strip() for x in re.split(r"[,\s]+", v) if x.strip()]
        elif k in cur:
            cur[k] = v
    return entries


LEDGER_HEADER = [
    "# Memory Ledger",
    "",
    "Three-layer memory: silent scoped observations -> mechanical invariants (hooks) -> distilled principles.",
    "Managed by `python3 -I .kit/kit.py ledger ...`.",
    "",
]


def render_ledger(entries, header=True):
    """Serialize entry dicts back to clean, deterministic Markdown (`header`: the one-file ledger's title lines; an entry's
    own file has none)."""
    out = list(LEDGER_HEADER) if header else []
    for e in entries:
        out.append("## %s (%s, %s): %s" % (e["id"], e["kind"], e["status"], _flat(e["summary"])))
        out.append("scope: %s" % scope_text(e.get("scope")))
        if e.get("enforced_by"):
            out.append("enforced_by: %s" % e["enforced_by"])
        if e.get("roles"):
            out.append("roles: %s" % ", ".join(e["roles"]))
        if e.get("where"):
            out.append("where: %s" % e["where"])
        if e.get("files"):
            out.append("files: %s" % ", ".join(e["files"]))
        if e.get("theme"):
            out.append("theme: %s" % e["theme"])
        if e.get("topic"):
            out.append("topic: %s" % e["topic"])
        if e.get("keywords"):
            out.append("keywords: %s" % ", ".join(e["keywords"]))
        if e.get("trigger"):
            out.append("trigger: %s" % e["trigger"])
        if e.get("principle"):
            out.append("principle: %s" % e["principle"])
        if e.get("in_theme"):
            out.append("in_theme: %s" % _flat(e["in_theme"]))
        for k in ("quote", "source", "because", "rejected", "text", "opens", "not_for", "broke", "design", "design_at", "design_check",
                  "design_breaks", "design_proved", "confirmed_by"):
            if not e.get(k):
                continue
            if k not in MULTILINE:
                out.append("%s: %s" % (k, _flat(e[k])))
                continue
            first, *more = _lines(e[k])
            out.append("%s: %s" % (k, first))
            out += [(CONT + " " + x) if x else CONT for x in more]
        if e.get("subsumes"):
            out.append("subsumes: %s" % ", ".join(e["subsumes"]))
        if e.get("keeps"):
            out.append("keeps: %s" % ", ".join(e["keeps"]))
        if e.get("subsumed_by"):
            out.append("subsumed_by: %s" % e["subsumed_by"])
        if e.get("replaces"):
            out.append("replaces: %s" % e["replaces"])
        if e.get("replaced_by"):
            out.append("replaced_by: %s" % e["replaced_by"])
        if e.get("created_at"):
            out.append("created_at: %s" % e["created_at"])
        if e.get("rewritten_at"):
            out.append("rewritten_at: %s" % e["rewritten_at"])
        if e.get("said"):
            out.append("said: %s" % e["said"])
        if e.get("uid"):
            out.append("uid: %s" % e["uid"])
        if e.get("confirmed_at"):
            out.append("confirmed_at: %s" % e["confirmed_at"])
        if e.get("closed_by"):
            out.append("closed_by: %s" % _flat(e["closed_by"]))
        if e.get("closed_at"):
            out.append("closed_at: %s" % e["closed_at"])
        out.append("")
    return "\n".join(out)


LEDGER_DIR = "ledger"
PENDING_RE = re.compile(r"^([A-Z])-(\d{14})-([a-z0-9]+)(?:-\d+)?$")   # LF2: an id land has not numbered yet


def ledger_dir(memory_dir):
    """LF2: the folder that holds one file per entry."""
    return os.path.join(memory_dir, LEDGER_DIR)


def uses_dir(memory_dir):
    """LF2: this memory keeps one file per entry (its `ledger/` folder exists; `kit.py ledger migrate` makes it)."""
    return os.path.isdir(ledger_dir(memory_dir))


def has_ledger(memory_dir):
    """The memory has a ledger at all: its one file, or its folder of entries."""
    return os.path.isfile(ledger_path(memory_dir)) or uses_dir(memory_dir)


def entry_files(memory_dir):
    """LF2: the entries' files, by name."""
    d = ledger_dir(memory_dir)
    try:
        return sorted(os.path.join(d, f) for f in os.listdir(d) if f.endswith(".md") and not f.startswith("."))
    except OSError:
        return []


def ledger_files(memory_dir):
    """Every file that holds this project's entries: the one file (if any), then each entry's file."""
    lp = ledger_path(memory_dir)
    return ([lp] if os.path.isfile(lp) else []) + entry_files(memory_dir)


def is_own(entry, memory_dir):
    """The entry is this project's (its one file or an entry file), not the kit's layer."""
    f = str(entry.get("_file") or "")
    if f in ("", ledger_path(memory_dir)):
        return True
    return os.path.normpath(os.path.dirname(f)) == os.path.normpath(ledger_dir(memory_dir))


def ledger_text(memory_dir):
    """The whole ledger as one text, as the one file read before LF2 (`kit.py ledger show` prints it)."""
    return render_ledger(load_entries(memory_dir))


def is_pending(eid):
    """LF2: an id written by a session, waiting for land to give it its short number."""
    return bool(PENDING_RE.match(str(eid or "")))


def _session_word():
    """The session part of a new id: the runtime's session id (kitcore.platform), else a random word."""
    sid = ""
    try:
        import sys
        here = os.path.dirname(os.path.abspath(__file__))
        if here not in sys.path:
            sys.path.insert(0, here)
        from kitcore import platform as _platform
        sid = _platform.session_id_from_env()
    except Exception:  # noqa: BLE001 - a copy without kitcore: a random word
        sid = ""
    word = re.sub(r"[^a-z0-9]", "", str(sid).lower())
    word = word[len("session"):] if word.startswith("session") else word
    return (word[:8] or hashlib.sha1(os.urandom(16)).hexdigest()[:8])


def pending_id(prefix, taken=(), now=None):
    """LF2: a new entry's id, unique by itself: its kind's letter, the UTC time to the second and the session
    (`D-20261212073012-4be1757c`); land replaces it by the next short number (`number_pending`)."""
    when = (now or datetime.now(timezone.utc)).strftime("%Y%m%d%H%M%S")
    base = "%s-%s-%s" % (prefix, when, _session_word())
    taken = {str(x) for x in taken}
    eid, n = base, 1
    while eid in taken:
        n += 1
        eid = "%s-%d" % (base, n)
    return eid


def new_id(memory_dir, entries, prefix):
    """The id a writer gives a new entry: a pending one where the memory keeps one file per entry, else the next number
    (the one-file ledger, as before)."""
    if uses_dir(memory_dir):
        return pending_id(prefix, {e.get("id") for e in entries})
    return _next_id(entries, prefix)


def resolve(entries, eid):
    """The entry an id names: its id, or the pending id it was written under (`uid`), case aside."""
    want = str(eid or "").strip().upper()
    for e in entries:
        if str(e.get("id") or "").upper() == want:
            return e
    for e in entries:
        if want and str(e.get("uid") or "").upper() == want:
            return e
    return None


REF_LIST_KEYS = ("subsumes", "keeps")
REF_KEYS = ("subsumed_by", "replaces", "replaced_by", "refines")


def number_pending(memory_dir):
    """LF2: land gives every pending entry its short number, on the merged tree: the next free one of its letter, in the
    order the entries were written (their pending ids hold the time), counting the archive's too (EM2: never an archived
    entry's id). The pending id stays as the entry's `uid`, so what named it still finds it; the references other
    entries hold (`replaces`, `subsumes`, ...) are rewritten. -> {pending id: short id}."""
    with _locked(memory_dir):
        entries = load_entries(memory_dir)
        pend = sorted((e for e in entries if is_pending(e.get("id"))), key=lambda e: PENDING_RE.match(e["id"]).group(2) + e["id"])
        if not pend:
            return {}
        taken = list(entries) + load_archive(memory_dir)
        got = {}
        for e in pend:
            short = _next_id([x for x in taken if not is_pending(x.get("id"))], e["id"][0])
            got[e["id"]] = short
            e["uid"] = e.get("uid") or e["id"]
            e["id"] = short
        for e in entries:
            for k in REF_LIST_KEYS:
                if e.get(k):
                    e[k] = [got.get(x, x) for x in e[k]]
            for k in REF_KEYS:
                if e.get(k) in got:
                    e[k] = got[e[k]]
        save_entries(memory_dir, entries)
        return got


def migrate(memory_dir):
    """LF2: the one-file ledger moved to one file per entry (each named by its id), and themes.md's member lines moved to
    the entries (`principle:` / `in_theme:`); themes.md keeps the themes and principles. Nothing is renumbered.
    -> {ok, entries, members, path} (`moved: 0` when there was nothing to move). themes.md is then written once as the
    distiller writes it (its members now in id order), so placing an entry later never rewrites it."""
    res = _migrate(memory_dir)
    if res.get("moved"):
        try:
            import sys
            here = os.path.dirname(os.path.abspath(__file__))
            if here not in sys.path:
                sys.path.insert(0, here)
            from kitcore import grouping as _grouping
            if os.path.isfile(os.path.join(memory_dir, THEMES_FILE)):
                _grouping._edit_themes(memory_dir, lambda themes: "")
        except Exception as e:  # noqa: BLE001 - said, the move itself is done
            res["themes"] = "not rewritten: %s" % e
    return res


def _migrate(memory_dir):
    with _locked(memory_dir):
        themes = load_themes(memory_dir)
        lp = ledger_path(memory_dir)
        if not os.path.isfile(lp) and uses_dir(memory_dir) and not _theme_member_lines(memory_dir):
            return {"ok": True, "moved": 0, "path": ledger_dir(memory_dir), "note": "already one file per entry"}
        entries = load_entries(memory_dir)
        os.makedirs(ledger_dir(memory_dir), exist_ok=True)
        members = _members(themes)
        for e in entries:
            pid, name = members.get(e["id"], ("", ""))
            if pid or name:
                e["principle"], e["in_theme"] = pid, ("" if pid else name)
        save_entries(memory_dir, entries)
        _drop_member_lines(memory_dir)
        return {"ok": True, "moved": len(entries), "members": len(members), "path": ledger_dir(memory_dir)}


def _members(themes):
    """{entry id: (principle id, theme name)} of a themes list: under a principle, else loose in its theme."""
    out = {}
    for t in themes:
        for i in t.get("loose") or []:
            out.setdefault(i, ("", t["name"]))
        for p in t.get("principles") or []:
            for i in p["entries"]:
                out[i] = (p["id"], t["name"])
    return out


def set_members(memory_dir, themes):
    """LF2: a grouping's membership written on the entries themselves (only the entries whose membership changes are
    rewritten); themes.md then holds no member lines. -> the ids whose file changed."""
    members = _members(themes)
    changed = []
    with _locked(memory_dir):
        entries = load_entries(memory_dir)
        for e in entries:
            pid, name = members.get(e["id"], ("", ""))
            name = "" if pid else name
            if (e.get("principle") or "", e.get("in_theme") or "") != (pid, name):
                e["principle"], e["in_theme"] = pid, name
                changed.append(e["id"])
        if changed:
            save_entries(memory_dir, entries)
    return changed


def _theme_member_lines(memory_dir):
    try:
        with open(os.path.join(memory_dir, THEMES_FILE), encoding="utf-8") as fh:
            return [ln for ln in fh.read().split("\n") if ln.startswith("entries:")]
    except OSError:
        return []


def _drop_member_lines(memory_dir):
    """themes.md without its `entries:` lines (LF2: the members are on the entries)."""
    p = os.path.join(memory_dir, THEMES_FILE)
    try:
        with open(p, encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return
    lines = text.split("\n")
    keep = [ln for ln in lines if not ln.startswith("entries:")]
    if keep != lines:
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write("\n".join(keep))


def _entry_path(memory_dir, e):
    f = str(e.get("_file") or "")
    if f and os.path.normpath(os.path.dirname(f)) == os.path.normpath(ledger_dir(memory_dir)):
        return f
    return os.path.join(ledger_dir(memory_dir), "%s.md" % (e.get("uid") or e["id"]))


def _write_atomic(path, text, dir_):
    fd, tmp = tempfile.mkstemp(prefix=".ledger-", dir=dir_)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)
        os.chmod(tmp, (os.stat(path).st_mode & 0o777) if os.path.exists(path) else 0o644)
        os.replace(tmp, path)                     # a reader sees the old file or the new one, never half
    except BaseException:
        if os.path.exists(tmp):
            os.remove(tmp)
        raise


def load_entries(memory_dir, kit_root=None):
    """Load project ledger entries (plus kit-global ledger if present). LF2: the one file, then each entry's file; an
    entry in both (a branch of an older kit wrote the one file) is its own file's."""
    out = []
    paths = []
    if kit_root:
        for rel in (os.path.join("kit", "ledger.md"), os.path.join(".kit", "ledger.md")):
            p = os.path.join(kit_root, rel)
            if os.path.isfile(p):
                paths.append(p)
                break
    lp = ledger_path(memory_dir)
    if os.path.isfile(lp):
        paths.append(lp)
    for p in paths:
        try:
            with open(p, encoding="utf-8") as fh:
                out.extend(parse_ledger(fh.read(), source=p))
        except OSError:
            continue
    files = entry_files(memory_dir)
    if files:
        mine = []
        for p in files:
            try:
                with open(p, encoding="utf-8") as fh:
                    mine.extend(parse_ledger(fh.read(), source=p))
            except OSError:
                continue
        ids = {e["id"] for e in mine}
        out = [e for e in out if not (e.get("_file") == lp and e["id"] in ids)] + mine
    return out


def save_entries(memory_dir, entries):
    """Write the project's entries. LF2: where the memory keeps one file per entry, each entry is its own file (only a
    file whose text changes is written; the file of an entry no longer given is removed, as the one file dropped it), and
    a one-file ledger left beside it is folded in and removed. Else the one file, as before. -> the path written."""
    os.makedirs(memory_dir, exist_ok=True)
    p = ledger_path(memory_dir)
    if not uses_dir(memory_dir):
        _write_atomic(p, render_ledger(entries), memory_dir)
        return p
    d = ledger_dir(memory_dir)
    keep = set()
    for e in entries:
        path = _entry_path(memory_dir, e)
        keep.add(os.path.normpath(path))
        text = render_ledger([e], header=False)
        if _read(path) != text:
            _write_atomic(path, text, d)
        e["_file"] = path
    for path in entry_files(memory_dir):
        if os.path.normpath(path) not in keep:
            os.remove(path)
    if os.path.isfile(p):
        os.remove(p)                              # its entries were all given (load_entries read them): now in their files
    return d


# ---------------------------------------------------------------- the lessons, rows of the ledger (owner, 2026-12-09)
# Goal 5 (no double copies): a lesson is a ledger row of kind `lesson` that carries its routing: `roles:` (who resume
# gives it to), `where: attached`, `files:` (what brings it to a part and to the JIT hook) and its words in `text:`; its
# check is the ledger's `enforced_by:`, `from:` is the row's `source:`. The kit's own are its kit layer (kit/ledger.md,
# installed as .kit/ledger.md), a project's are in its ledger.md (`kit.py lesson add`). A lesson in the old Markdown
# (`## <id>: <title>` then `roles:` ...: the memory's lessons/*.md, an old kit/lessons.md) is still read, unless the
# ledger holds its id: nothing written before is dropped.
LESSON_HEAD = re.compile(r"^##\s+([A-Za-z0-9][\w.-]*)\s*:\s*(.+?)\s*$")
LESSON_KEYS = ("roles", "files", "from", "where", "check", "replaces", "replaced_by", "confirmed")


def parse_lesson_md(text, source=""):
    """[{id, title, roles, files, from, where, check, text, source}] from lesson Markdown in the old file format: `## <id>:
    <title>`, then `roles:`, `files:` (globs), `from:`, `where:`, `check:` lines, then the lesson itself."""
    out, cur = [], None
    for n, line in enumerate(str(text or "").splitlines(), 1):
        m = LESSON_HEAD.match(line)
        if m:
            cur = {"id": m.group(1), "title": m.group(2), "roles": [], "files": [], "from": "", "where": "", "check": "", "replaces": "",
                   "replaced_by": "", "confirmed": "", "created_at": "", "text": [], "source": source, "_file": source, "line": n}
            out.append(cur)
            continue
        if cur is None:
            continue
        kv = re.match(r"^(%s)\s*:\s*(.*)$" % "|".join(LESSON_KEYS), line.strip(), re.I)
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


def is_routed_lesson(entry):
    """A ledger row resume gives by role (a lesson with `roles:`), not by scope: `for_resume` and `for_files` leave it to
    the lessons' own sections (`kit.py lessons`, resume's "Lessons for ...", the JIT hook)."""
    return entry.get("kind") == "lesson" and bool(entry.get("roles"))


def kit_ledger_path(root):
    """The kit's layer of the ledger: kit/ledger.md in the kit's repo, .kit/ledger.md where it is installed (one of them)."""
    for rel in (os.path.join("kit", "ledger.md"), os.path.join(".kit", "ledger.md")):
        p = os.path.join(root, rel)
        if os.path.isfile(p):
            return p
    return None


def legacy_lesson_paths(root, memory_dir, kit=True, project=True):
    """The lesson files of the old format still read: an old kit/lessons.md (.kit/lessons.md), the memory's lessons/*.md."""
    import glob as _g
    own = [p for p in (os.path.join(root, "kit", "lessons.md"), os.path.join(root, ".kit", "lessons.md")) if os.path.isfile(p)][:1]
    return (own if kit else []) + (sorted(_g.glob(os.path.join(memory_dir, "lessons", "*.md"))) if project else [])


def _heading_lines(path):
    """{id: line number} of a file's `## <id>` headings."""
    out = {}
    for n, line in enumerate((_read(path) or "").splitlines(), 1):
        m = re.match(r"^##\s+([A-Za-z0-9][\w.-]*)", line)
        if m:
            out.setdefault(m.group(1), n)
    return out


def lesson_of_entry(entry, root):
    """A ledger lesson row as the lessons' readers take it (the old file format's fields): `check` is its `enforced_by`."""
    src = str(entry.get("_file") or "")
    rel = (os.path.relpath(src, root) if os.path.isabs(src) and root else src).replace(os.sep, "/")
    chk = str(entry.get("enforced_by") or "").strip()
    return {"id": entry["id"], "title": entry.get("summary", ""), "roles": [r.lower() for r in entry.get("roles") or []],
            "files": list(entry.get("files") or []), "from": entry.get("source", ""), "where": entry.get("where", ""),
            "check": "" if chk.lower() in NO_CHECK else chk, "replaces": entry.get("replaces", ""),
            "replaced_by": entry.get("replaced_by", ""), "confirmed": str(entry.get("confirmed_at") or "")[:10],
            "created_at": str(entry.get("created_at") or "")[:10], "text": str(entry.get("text") or "").strip(),
            "source": rel, "_file": rel, "line": _heading_lines(src).get(entry["id"], 0) if src else 0}


def lessons(memory_dir, root):
    """Every live lesson, in the order resume gives them: the kit's (its ledger layer, then an old kit/lessons.md), then
    the project's (its ledger, then the memory's lessons/*.md). A lesson file's id the ledger holds is the ledger's."""
    rel = lambda p: os.path.relpath(p, root).replace(os.sep, "/") if root else p      # noqa: E731
    rows = load_entries(memory_dir, kit_root=root)
    held = {e["id"] for e in rows}
    kit_p = kit_ledger_path(root) if root else None
    live = [e for e in rows if is_routed_lesson(e) and e.get("status") == "active"]
    kit_rows = [lesson_of_entry(e, root) for e in live if kit_p and e.get("_file") == kit_p]
    own_rows = [lesson_of_entry(e, root) for e in live if not (kit_p and e.get("_file") == kit_p)]

    def files(paths):
        out = []
        for p in paths:
            out += [x for x in parse_lesson_md(_read(p) or "", rel(p)) if x["id"] not in held]
        return out
    return (kit_rows + files(legacy_lesson_paths(root, memory_dir, project=False)) + own_rows
            + files(legacy_lesson_paths(root, memory_dir, kit=False)))


def archived_lessons(memory_dir, root=None):
    """The lessons the archive holds (the ledger's archive, then the old archive/lessons.md), each with its successor."""
    out = [lesson_of_entry(e, root) for e in load_archive(memory_dir) if e.get("kind") == "lesson"]
    p = os.path.join(memory_dir, "archive", "lessons.md")
    return out + parse_lesson_md(_read(p) or "", os.path.relpath(p, root) if root else p)


def add_lesson(memory_dir, root, lid, roles, title, text, files=(), frm="", check="", when=None):
    """Write lesson `lid` into the project's ledger (a row of kind `lesson`; the same id again rewrites it). Refused: an
    id another entry of the ledger holds (the kit's layer included). A lessons/<id>.md that held only it is removed."""
    with _locked(memory_dir):
        entries = load_entries(memory_dir)
        if kit_root_holds(root, lid):
            return {"error": "%s is the kit's own lesson (%s): give yours another id" % (lid, os.path.relpath(kit_ledger_path(root), root))}
        cur = next((e for e in entries if e["id"] == lid), None)
        if cur is not None and cur.get("kind") != "lesson":
            return {"error": "%s: the ledger already holds that id (%s, %s): give the lesson another id" % (lid, cur["kind"], cur["status"])}
        row = parse_ledger("## %s (lesson, active): x" % lid)[0]
        row.update({"summary": _flat(title), "roles": list(roles), "files": list(files), "source": frm or "",
                    "enforced_by": check or OPEN, "text": str(text).strip(),
                    "created_at": (cur or {}).get("created_at") or _now_iso(), "confirmed_at": when or _now_iso()[:10]})
        row.pop("_file", None)
        if cur is not None:
            entries[entries.index(cur)] = row
        else:
            entries.append(row)
        path = save_entries(memory_dir, entries)
    old = os.path.join(memory_dir, "lessons", "%s.md" % lid)
    if os.path.isfile(old) and [x["id"] for x in parse_lesson_md(_read(old) or "")] == [lid]:
        os.remove(old)                                 # its old file: the ledger holds it now
    return {"ok": True, "path": path}


def kit_root_holds(root, eid):
    """The kit's layer of the ledger has a row `eid`."""
    p = kit_ledger_path(root) if root else None
    return bool(p) and any(e["id"] == eid for e in parse_ledger(_read(p) or "", source=p))


def _next_id(entries, prefix):
    mx = 0
    pat = re.compile(r"^%s(\d+)$" % re.escape(prefix))
    for e in entries:
        m = pat.match(str(e.get("id") or ""))
        if m:
            mx = max(mx, int(m.group(1)))
    return "%s%d" % (prefix, mx + 1)


def _scopes_overlap(s1, s2):
    a, b = set(_norm_scopes(s1)) - {"|"}, set(_norm_scopes(s2)) - {"|"}
    if "all" in a or "all" in b:
        return True
    if a & b:
        return True
    return False


def find_conflicts(entries, summary, scope, theme=""):
    """Find active entries with overlapping scope and strong keyword or theme overlap."""
    kw = _keywords(summary)
    conflicts = []
    for e in entries:
        if e.get("status") != "active" or e.get("kind") == "fix":      # a fix is a count, never a rule to conflict with
            continue
        if not _scopes_overlap(e.get("scope"), scope):
            continue
        ekw = entry_keywords(e)
        overlap = kw & ekw
        if len(overlap) >= 2 or (theme and e.get("theme") == theme and len(overlap) >= 1):
            conflicts.append({"id": e["id"], "kind": e["kind"], "summary": e["summary"],
                              "scope": e["scope"], "overlap": sorted(overlap)})
    return conflicts


# EM5 (the owner, 2026-12-04: "go ahead with the Gemini fixes"): one topic, one live rule. A rule or decision on a topic
# that already has one rewrites it in place (same id, new wording); the old wording goes to the archive.
RULE_KINDS = ("rule", "decision")
ENFORCING = ("test", "hook", "refusal")      # what runs and stops a mistake; `code:` only points at code


def _norm_topic(s):
    return re.sub(r"(?<=[a-z]{3})s$", "", re.sub(r"[^a-z0-9]+", " ", str(s or "").strip().lower()).strip())


def is_correction(entry):
    """EM5: a rule or decision that is a correction: it carries the owner's words (`quote`) or names its `topic`. The exact
    rows a principle's field gathers (no quote, no topic) share a theme on purpose and are never merged by it."""
    return bool(str(entry.get("quote") or "").strip() or str(entry.get("topic") or "").strip())


def topic_of(entry):
    """An entry's topic: its `topic:` line, else its theme (normalized; '' when it has neither)."""
    return _norm_topic(entry.get("topic") or entry.get("theme"))


def _merge_specs(old, new):
    out = []
    for x in ("%s:%s" % kt for kt in check_specs(old) + check_specs(new)):
        if x not in out:
            out.append(x)
    return "; ".join(out) if out else (str(new or "").strip() or str(old or "").strip() or OPEN)


def _rewrite(memory_dir, entries, target, new):
    """EM5: `target` (a live rule or decision) takes `new`'s wording; a copy of its old wording goes to the archive as
    `<id>.<n>`, replaced by `<id>`. Its checks are the union of both. Returns the archived copy's id."""
    arch = load_archive(memory_dir)
    n = 1 + max([int(m.group(1)) for m in (re.match(r"^%s\.(\d+)$" % re.escape(target["id"]), e["id"]) for e in arch) if m] or [0])
    old = dict(target, id="%s.%d" % (target["id"], n), status="replaced", replaced_by=target["id"])
    old.pop("_file", None)
    arch = arch + [old]
    p = archive_path(memory_dir)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    text = render_ledger(arch).replace("# Memory Ledger", "# Memory archive (replaced entries, each with its successor)", 1)
    fd, tmp = tempfile.mkstemp(prefix=".archive-", dir=os.path.dirname(p))
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, p)
    target["summary"] = new["summary"]
    for k in ("quote", "source", "because", "rejected"):
        if new.get(k):
            target[k] = new[k]
    target["enforced_by"] = _merge_specs(target.get("enforced_by"), new.get("enforced_by"))
    target["topic"] = target.get("topic") or new.get("topic") or ""
    target["theme"] = target.get("theme") or new.get("theme") or ""
    if new["kind"] == "decision":
        target["kind"] = "decision"
    target["rewritten_at"] = _now_iso()
    target["said"] = str(said_count(target) + 1)      # EM1: a rule said again still counts as said again (raised)
    return old["id"]


def said_count(entry):
    """How many times this entry was said: 1, plus one for each rewrite by a correction (EM5 keeps one entry)."""
    try:
        return max(1, int(str(entry.get("said") or "1").strip()))
    except ValueError:
        return 1


def topic_clashes(entries):
    """[(topic, [ids])]: two or more live rules or decisions on one topic (EM5: there is one)."""
    by = {}
    for e in entries:
        if e.get("status") == "active" and e.get("kind") in RULE_KINDS and is_correction(e) and topic_of(e):
            by.setdefault(topic_of(e), []).append(e["id"])
    return [(t, ids) for t, ids in sorted(by.items()) if len(ids) > 1]


# DY1 (the owner, 2026-12-04: "they use real data, but they don't actually work with real data"): a rule of his (kind
# rule, his words in `quote`) enters the ledger only with what enforces it: a check, or the live step planned to write
# one (`kit.py ledger observe ... --post <step>`, which records the design). R16, R17 and R18 entered with nothing and
# turned two suites red on main the moment he spoke.
OWNER_RULE_NO_CHECK = ("REFUSED: a rule of the owner's enters the ledger with its check: --enforced-by test:<file>[::<Class>], "
                       "hook:<name>, code:<file>#<text> or refusal:<file>#<text>, or --post <the live step that will write it> "
                       "(its design is recorded); `open` is not a check")


def owner_rule_unchecked(kind, quote, enforced_by, planned=""):
    """DY1: the refusal when an owner's rule (kind rule, his words in `quote`) would enter with no check and no planned
    step, else ''."""
    if str(kind or "").strip().lower() != "rule" or not str(quote or "").strip():
        return ""
    if check_specs(enforced_by) or str(planned or "").strip():
        return ""
    return OWNER_RULE_NO_CHECK


def observe(memory_dir, summary, quote="", source="", scope="project", theme="", kind="observation",
            enforced_by="", because="", rejected="", replaces="", entry_id=None, refines="", topic="", planned="",
            refuse_conflicts=False):
    """Silently log an observation/rule/decision/lesson as active immediately (zero approval friction).
    A rule or decision that `refines` a live one, or a correction (the owner's words in `quote`, or a `topic`) that shares
    a live correction's topic (its `topic:`, else its theme), rewrites that one instead of adding a second (EM5). Returns {ok, entry, conflicts, path} (+ rewrote, archived).
    With `refuse_conflicts` (`ledger decide`), a live entry it conflicts with (other than the one it `replaces`) refuses
    it: no new entry, only its words added to that entry's keywords (conflict_refusal)."""
    kind = str(kind or "observation").strip().lower()
    if kind not in KINDS:
        return {"error": "unknown kind %r (one of %s)" % (kind, ", ".join(KINDS))}
    summary = _flat(summary)
    if not summary:
        return {"error": "summary is required"}
    err = scope_error(scope)
    if err:
        return {"error": err}
    if entry_id and not ID_RE.match(str(entry_id)):
        return {"error": "bad id %r" % entry_id}
    why = check_error(enforced_by)
    if why:
        return {"error": why}
    vague = vague_remedy("%s %s" % (summary, because), enforced_by) if kind in ("lesson", "rule") else ""
    if vague:
        return {"error": "the remedy is %r: name what keeps it from coming back (--enforced-by test:<file>[::Class.test], "
                         "hook:<name>, code:<file>[#text], refusal:<file>#<text>)" % vague}
    with _locked(memory_dir):
        return _observe(memory_dir, summary, quote, source, scope, theme, kind, enforced_by, because, rejected,
                        replaces, entry_id, refines=refines, topic=topic, planned=planned,
                        refuse_conflicts=refuse_conflicts)


def nearest_conflict(conflicts, by_id):
    """LR3 (D26's design, the owner 2026-12-11: "overloading the user with choices isn't the right design"): the one
    live entry a conflicting decision is nearest to: the most shared words, then the largest share of that entry's own
    words (a short rule all of whose words are met beats a long one that shares as many), then ledger order."""
    def key(i_c):
        i, c = i_c
        n = len(c.get("overlap") or ())
        own = len(entry_keywords(by_id.get(c["id"]) or {"summary": c.get("summary", "")})) or 1
        return (-n, -n / own, i)
    return min(enumerate(conflicts), key=key)[1]


REFINES = "rewrite it: --refines"   # the one way forward a conflict refusal names (tests compare against it, D21)
OTHERS = "(%d more live entr%s share%s fewer of its words: %s is the nearest)"


def conflict_refusal(conflicts, others=0):
    """The refusal of a decision that conflicts with a live entry: its id and summary on the first line, in full, and
    the one way forward (EM5: one topic, one live rule): rewrite it. `others`: how many more share words with it (a
    count, never a list to choose from)."""
    out = ["REFUSED: nothing written: this conflicts with live %s" % "; ".join(
        "%s (%s)" % (c["id"], c["summary"]) for c in conflicts)]
    for c in conflicts:
        out += ["", "%s (%s): %s" % (c["id"], c["kind"], c["summary"])]
        out += ["quote: %s" % x for x in _lines(c.get("quote"))[:1]] + ["  %s" % x for x in _lines(c.get("quote"))[1:]]
        out += ["enforced_by: %s" % (c.get("enforced_by") or OPEN), "%s %s" % (REFINES, c["id"])]
    if others:
        out += [OTHERS % (others, "y" if others == 1 else "ies", "s" if others == 1 else "", conflicts[0]["id"])]
    return "\n".join(out)


def _observe(memory_dir, summary, quote, source, scope, theme, kind, enforced_by, because, rejected, replaces, entry_id,
             refines="", topic="", planned="", refuse_conflicts=False):
    entries = load_entries(memory_dir)
    refines = str(refines or "").strip()
    if refines or kind in RULE_KINDS:
        new = {"kind": kind, "summary": summary, "quote": "\n".join(_lines(quote)), "source": _flat(source),
               "because": "\n".join(_lines(because)), "rejected": "\n".join(_lines(rejected)),
               "enforced_by": str(enforced_by or "").strip(), "theme": str(theme or "").strip().lower(),
               "topic": _flat(topic).lower()}
        if refines:
            target = next((e for e in entries if e["id"] == refines and e["status"] in LIVE), None)
            if target is None:
                return {"error": "refines %s: no live entry has that id (`kit.py ledger show`)" % refines}
            if target["kind"] not in RULE_KINDS and not (target["kind"] == kind == "observation"):
                return {"error": "refines %s: a %s; only a rule or a decision is rewritten, or an observation by an observation "
                                 "(a principle: `ledger propose --refines`)" % (refines, target["kind"])}
        else:
            t = topic_of(new) if is_correction(new) else ""
            target = next((e for e in entries if t and e["status"] == "active" and e["kind"] in RULE_KINDS
                           and is_correction(e) and topic_of(e) == t), None)
        if target is not None:
            why = owner_rule_unchecked(target["kind"], target.get("quote") or quote,
                                       _merge_specs(target.get("enforced_by"), new.get("enforced_by")), planned)
            if why:
                return {"error": why}
            if entry_id and entry_id != target["id"]:
                return {"error": "%s is the live rule on this topic: rewrite it (--refines %s), never a second one"
                                 % (target["id"], target["id"])}
            old = target["summary"]
            arch_id = _rewrite(memory_dir, entries, target, new)
            learn_keywords(target, old)          # the new wording is its summary; its old words still find it
            path = save_entries(memory_dir, entries)
            return {"ok": True, "entry": target, "rewrote": target["id"], "archived": arch_id, "conflicts": [], "path": path}
    why = owner_rule_unchecked(kind, quote, enforced_by, planned)
    if why:
        return {"error": why}
    scopes = _norm_scopes(scope)
    conflicts = find_conflicts(entries, summary, scopes, theme=theme.strip().lower())
    prefix = {"observation": "O", "rule": "R", "decision": "D", "principle": "P", "lesson": "L", "fix": "F"}[kind]
    eid = entry_id or new_id(memory_dir, entries + load_archive(memory_dir), prefix)   # EM2: never an archived entry's id; LF2: land numbers it
    if any(e["id"] == eid for e in entries):
        return {"error": "entry %s already exists" % eid}
    replaces = str(replaces or "").strip()
    if replaces and not any(e["id"] == replaces and e["status"] in LIVE for e in entries):
        return {"error": "replaces %s: no live entry has that id (`kit.py ledger show`)" % replaces}
    open_ = [c for c in conflicts if c["id"] != replaces]
    if refuse_conflicts and open_:
        by_id = {e["id"]: e for e in entries}
        c = nearest_conflict(open_, by_id)       # LR3: one way forward, never a menu (on the real ledger a decision met 12)
        full = [dict(c, quote=by_id[c["id"]].get("quote", ""), enforced_by=by_id[c["id"]].get("enforced_by", ""),
                     learned=learn_keywords(by_id[c["id"]], summary))]
        if full[0]["learned"]:
            save_entries(memory_dir, entries)
        return {"error": conflict_refusal(full, others=len(open_) - 1), "refused": "conflict", "conflicts": full}
    entry = {
        "id": eid,
        "kind": kind,
        "status": "proposed" if kind == "principle" else "active",
        "summary": summary,
        "scope": scopes,
        "enforced_by": str(enforced_by or OPEN).strip(),
        "quote": "\n".join(_lines(quote)),
        "source": _flat(source),
        "theme": str(theme or "").strip().lower(),
        "topic": _flat(topic).lower(),
        "because": "\n".join(_lines(because)),
        "rejected": "\n".join(_lines(rejected)),
        "subsumes": [],
        "subsumed_by": "",
        "replaces": str(replaces or "").strip(),
        "created_at": _now_iso(),
    }
    entries.append(entry)
    if replaces:
        _retire(memory_dir, entries, replaces, eid)
        conflicts = [c for c in conflicts if c["id"] != replaces]
    path = save_entries(memory_dir, entries)
    return {"ok": True, "entry": entry, "conflicts": conflicts, "path": path}


# measured: M10 on the ledger (2026-11-28): the kinds fixed three times each came back a fourth time when patched
# again; 3 entries of one kind is where FIX_RAISE asks for a check, and a cluster is distilled at the same count
def distil_candidates(memory_dir, min_cluster=3):
    """Find clusters of active, un-subsumed observations/rules ready to distil into a Principle.

    Only rows of the same scope cluster together (by `theme`, else by keyword overlap): one principle replaces
    them, and it reaches exactly the sessions they reached.
    """
    entries = load_entries(memory_dir)
    pool = [e for e in entries if e.get("status") == "active" and e.get("kind") in ("observation", "rule", "lesson")
            and not e.get("subsumed_by") and not str(e.get("enforced_by") or "").startswith(("hook:", "test:"))]
    by_theme = {}
    unthemed = []
    for e in pool:
        th = (e.get("theme") or "").strip().lower()
        if th:
            by_theme.setdefault((th, _reach(e["scope"])), []).append(e)
        else:
            unthemed.append(e)

    clusters = []
    for (th, _), items in sorted(by_theme.items(), key=lambda kv: (kv[0][0], sorted(sorted(g) for g in kv[0][1]))):
        if len(items) >= min_cluster:
            clusters.append({
                "theme": th,
                "count": len(items),
                "ids": [x["id"] for x in items],
                "items": [{"id": x["id"], "summary": x["summary"], "quote": x.get("quote", ""),
                           "source": x.get("source", "")} for x in items],
            })

    # Greedy keyword clustering for unthemed observations
    used = set()
    for i, a in enumerate(unthemed):
        if a["id"] in used:
            continue
        akw = _keywords(a["summary"] + " " + a.get("quote", ""))
        if not akw:
            continue
        grp = [a]
        shared = set(akw)
        for b in unthemed[i + 1:]:
            if b["id"] in used:
                continue
            if _reach(b["scope"]) != _reach(a["scope"]):
                continue
            bkw = _keywords(b["summary"] + " " + b.get("quote", ""))
            if len(akw & bkw) >= 2:
                grp.append(b)
                shared &= bkw
        if len(grp) >= min_cluster:
            for x in grp:
                used.add(x["id"])
            tag = "-".join(sorted(shared)[:2]) or "general"
            clusters.append({
                "theme": tag,
                "count": len(grp),
                "ids": [x["id"] for x in grp],
                "items": [{"id": x["id"], "summary": x["summary"], "quote": x.get("quote", ""),
                           "source": x.get("source", "")} for x in grp],
            })
    return clusters


def _note(root, r, cache):
    """M7: why a row is not certain (unchecked since <date>, or its check fails), or ''."""
    return check_note(root, r, cache) if root else ""


def _grouped(rows, root=None):
    """Principles first, each with the exact rows it keeps under it, then the rest."""
    cache = read_checks_cache(root) if root else {}
    ids = {r["id"]: r for r in rows}
    kept = {k for r in rows if r["kind"] == "principle" for k in r.get("keeps") or [] if k in ids}
    out = []
    for r in rows:
        if r["kind"] == "principle":
            out.append("- **%s**: %s%s%s" % (r["id"], r["summary"], (" Not for: %s." % r["not_for"].rstrip(".")) if r.get("not_for") else "",
                                             _note(root, r, cache)))
            out += ["  - exactly: **%s**: %s%s" % (k, ids[k]["summary"], _note(root, ids[k], cache)) for k in r.get("keeps") or [] if k in ids]
    out += ["- **%s**: %s%s%s" % (r["id"], r["summary"], (" (`%s`)" % r["source"]) if r["kind"] == "lesson" and r.get("source") else "",
                                  _note(root, r, cache))
            for r in rows if r["kind"] != "principle" and r["id"] not in kept]
    return out


def broke(memory_dir, eid, source):
    """A row was broken again: where (the owner's comment, a review). Twice, and it wants a hook, not firmer words."""
    if not _flat(source):
        return {"error": "broke needs its source: the comment or review that says so"}
    with _locked(memory_dir):
        entries = load_entries(memory_dir)
        e = next((x for x in entries if x["id"] == eid and x["status"] == "active"), None)
        if not e:
            return {"error": "%s is not an active row" % eid}
        seen = [x.strip() for x in str(e.get("broke") or "").split(",") if x.strip()]
        if _flat(source) not in seen:
            seen.append(_flat(source))
        e["broke"] = ", ".join(seen)
        save_entries(memory_dir, entries)
        return {"ok": True, "id": eid, "broke": seen}


def propose_principle(memory_dir, summary, subsumes_ids, scope=None, theme="", pid=None, widen=False, keeps=(), not_for="", refines=""):
    """Create a `proposed` Principle citing all quotes/sources of `subsumes_ids`.
    Underlying rows remain active until the owner confirms the principle. Its scope is theirs; another one is refused
    unless `widen` (a files: or role: rule spread to every session is noise there, and lost to the JIT hook)."""
    err = scope and scope_error(scope)
    if err:
        return {"error": err}
    if not _flat(summary):
        return {"error": "summary is required"}
    with _locked(memory_dir):
        return _propose(memory_dir, summary, subsumes_ids, scope, theme, pid, widen, list(keeps), not_for, refines)


def _propose(memory_dir, summary, subsumes_ids, scope, theme, pid, widen, keeps=(), not_for="", refines=""):
    entries = load_entries(memory_dir)
    by_id = {e["id"]: e for e in entries}
    old = by_id.get(refines) if refines else None
    if refines and not (old and old["kind"] == "principle" and old["status"] == "active"):
        return {"error": "%s is not an active principle" % refines}
    stray = [k for k in keeps if k not in subsumes_ids]
    if stray:
        return {"error": "keeps a row it does not stand on: %s" % ", ".join(stray)}
    missing = [i for i in subsumes_ids if i not in by_id]
    if missing:
        return {"error": "unknown observation/rule id(s): %s" % ", ".join(missing)}
    if not subsumes_ids:
        return {"error": "subsumes_ids must name at least one underlying observation or rule"}
    gone = [i for i in subsumes_ids if by_id[i]["status"] != "active"]
    if gone:
        return {"error": "not active: %s" % ", ".join(gone)}
    reaches = {_reach(by_id[i]["scope"]) for i in subsumes_ids}
    if old:
        reaches.add(_reach(old["scope"]))
    if scope is None:
        if len(reaches) > 1:
            return {"error": "the rows have different scopes: one principle per scope, or name --scope with --widen"}
        scope = by_id[subsumes_ids[0]]["scope"]
    elif reaches != {_reach(scope)} and not widen:
        return {"error": "scope %s is not the scope of %s: keep theirs, or --widen" % (
            ", ".join(_norm_scopes(scope)), ", ".join(i for i in subsumes_ids if _reach(by_id[i]["scope"]) != _reach(scope)))}
    before = [i for i in (old or {}).get("subsumes") or [] if i in by_id and i not in subsumes_ids]
    subsumes_ids = before + list(subsumes_ids)
    keeps = list(dict.fromkeys(list((old or {}).get("keeps") or []) + list(keeps)))
    quotes = [by_id[i]["quote"] for i in subsumes_ids if by_id[i].get("quote")]
    sources = [by_id[i]["source"] for i in subsumes_ids if by_id[i].get("source")]
    pid = pid or new_id(memory_dir, entries + load_archive(memory_dir), "P")
    if pid in by_id:
        return {"error": "principle %s already exists" % pid}
    entry = {
        "id": pid,
        "kind": "principle",
        "status": "proposed",
        "summary": _flat(summary),
        "scope": _norm_scopes(scope),
        "enforced_by": OPEN,
        "quote": " | ".join(quotes),
        "source": ", ".join(dict.fromkeys(sources)),
        "theme": str(theme or (old or {}).get("theme") or by_id[subsumes_ids[0]].get("theme") or "").strip().lower(),
        "because": "",
        "rejected": "",
        "subsumes": list(subsumes_ids),
        "keeps": keeps,
        "not_for": _flat(not_for) or (old or {}).get("not_for") or "",
        "subsumed_by": "",
        "replaces": refines,
        "created_at": _now_iso(),
    }
    entries.append(entry)
    path = save_entries(memory_dir, entries)
    return {"ok": True, "principle": entry, "path": path}


def confirm_principle(memory_dir, pid, by, summary=None):
    """Owner confirms (and optionally refines) a proposed Principle.
    Marks the principle active and retires its `subsumes` rows (`status=subsumed`, `subsumed_by=pid`)
    so they stay in git as evidence and stop loading into `resume`. `by`: the id of the owner's comment or Like that
    says yes (kit.py checks it is his), kept on the row."""
    if not _flat(by):
        return {"error": "confirm needs the owner's yes: the id of his comment or Like"}
    with _locked(memory_dir):
        return _confirm(memory_dir, pid, _flat(by), summary)


def _confirm(memory_dir, pid, by, summary):
    entries = load_entries(memory_dir)
    target = next((e for e in entries if e["id"] == pid), None)
    if not target:
        return {"error": "principle %s not found" % pid}
    if target["kind"] != "principle":
        return {"error": "%s is %s, not a principle" % (pid, target["kind"])}
    if target["status"] != "proposed":
        return {"error": "%s is %s, not proposed" % (pid, target["status"])}
    if _flat(summary):
        target["summary"] = _flat(summary)
    target["status"] = "active"
    target["confirmed_by"] = by
    subsumed = []
    old = target.get("replaces")
    for e in entries:
        if old and e["id"] == old and e["kind"] == target["kind"]:
            pass                                                                    # retired below, to the archive
        elif old and e.get("subsumed_by") == old:
            e["subsumed_by"] = pid
    if old and any(e["id"] == old and e["kind"] == target["kind"] for e in entries):
        _retire(memory_dir, entries, old, pid)
    want = set(target.get("subsumes") or []) - set(target.get("keeps") or [])
    for e in entries:
        if e["id"] in want and e["status"] == "active":
            e["status"] = "subsumed"
            e["subsumed_by"] = pid
            subsumed.append(e["id"])
    path = save_entries(memory_dir, entries)
    return {"ok": True, "principle": target, "subsumed": subsumed, "path": path}


def _matches_scope(entry, role, train=None, files=None, resume=False):
    """Check whether entry's scope applies to (role, train, files): one of its alternatives holds whole. `resume`: a
    `files:` alternative is the JIT hook's, at the edit, and does not count."""
    role_l, train_l = str(role or "").lower(), str(train or "").lower()
    if role_l == "clerk":
        return False
    for g in scope_groups(entry.get("scope")):
        low = [s.lower() for s in g]
        if resume and _is_files_group(g):
            continue
        roles = [s for s in low if s.startswith("role:")]
        if roles and "role:" + role_l not in roles:
            continue
        trains = [s for s in low if s.startswith("train:")]
        if trains and "train:" + train_l not in trains:
            continue
        globs = [s.split(":", 1)[1].strip() for s in g if s.lower().startswith("files:")]
        if globs and not any(fnmatch.fnmatch(f, x) or fnmatch.fnmatch(os.path.basename(f), x) for x in globs for f in files or []):
            continue
        return True
    return False


def is_hook_enforced(entry):
    """EM5: a hook, a test or a command's refusal enforces it (any of its specs, not only the first: R5 is `code:...; test:...`):
    it prints 0 lines in resume, only the count. `code:` alone points at code, it stops nothing: such a row still prints."""
    return any(k in ENFORCING for k, _ in check_specs(entry.get("enforced_by")))


def for_files(memory_dir, file_paths, kit_root=None, role=None, train=None):
    """Return active `files:<glob>` entries matching any path in `file_paths` (for JIT PreToolUse injection). A row also
    scoped to a role or a train comes only to that role or train: a session whose role is not known gets neither."""
    if not file_paths:
        return []
    entries = load_entries(memory_dir, kit_root=kit_root)
    hits = []
    for e in entries:
        if e.get("status") != "active" or is_hook_enforced(e) or is_routed_lesson(e):   # a lesson: memory_jit.lessons
            continue
        groups = [g for g in scope_groups(e.get("scope")) if _is_files_group(g)]
        if groups and _matches_scope({"scope": " | ".join(", ".join(g) for g in groups)}, role, train=train, files=file_paths):
            hits.append(e)
    hits.sort(key=lambda x: (x.get("kind") != "decision", -scope_priority(x.get("scope")), x["id"]))   # M10: his decisions first
    return hits


def for_resume(memory_dir, role, train=None, files=None, kit_root=None, skip_file_scoped=False):
    """Build compact, bounded resume sections from the ledger.

    - Hook/test-enforced rows are counted in one line, never printed, except his rules and decisions (P4.1).
    - Subsumed/replaced/archived/dropped rows are NEVER printed.
    - Active Distilled Principles come first, then Decisions, then un-subsumed Observations/Rules.
    - Proposed Principles are surfaced to the orchestrator for owner confirmation.
    """
    entries = load_entries(memory_dir, kit_root=kit_root)
    if not entries:
        return {"principles": [], "decisions": [], "active": [], "proposed_principles": [], "hook_enforced_count": 0}

    principles, decisions, active, proposed = [], [], [], []
    hook_count = 0
    for e in entries:
        st = e.get("status")
        if st == "proposed" and e.get("kind") == "principle":
            if role == "orchestrator":
                proposed.append(e)
            continue
        if st != "active" or e.get("kind") == "fix" or is_routed_lesson(e):    # a lesson: resume's "Lessons for ..."
            continue
        if is_hook_enforced(e) and e.get("kind") not in ("rule", "decision", "principle"):   # P4.1: his principles, rules and decisions always show
            hook_count += 1
            continue
        if not _matches_scope(e, role, train=train, files=files, resume=skip_file_scoped):
            continue
        if e["kind"] == "principle":
            principles.append(e)
        elif e["kind"] == "decision":
            decisions.append(e)
        else:
            active.append(e)

    for bucket in (principles, decisions, active):
        bucket.sort(key=lambda x: (-scope_priority(x.get("scope")), x["id"]))

    return {
        "principles": principles,
        "decisions": decisions,
        "active": active,
        "proposed_principles": proposed,
        "hook_enforced_count": hook_count,
    }


def _id_key(eid):
    m = re.match(r"([A-Za-z]*)(\d*)", str(eid))
    return (m.group(1), int(m.group(2)) if m.group(2) else 0, str(eid))


THEMES_FILE = "themes.md"
THEME_HEAD = re.compile(r"^##\s+(.+?)\s*$")
PRINCIPLE_HEAD = re.compile(r"^###\s+(T\d+)\s+\((start(?::\s*[a-z]+(?:\s*,\s*[a-z]+)*)?|topic)\)\s*:\s*(.+?)\s*$", re.I)


def load_themes(memory_dir):
    """M1: the memory's themes (`<memory>/themes.md`): [{"name", "words", "start", "entries", "principles"}], [] when
    there is none. `words` pull the theme in from a prompt or a task; `start` names the roles that get a theme with no
    principles at session start. DS1: a theme holds principles (`### T<n> (start|topic): <wording>`, then `owner:` and
    `entries:` lines): {"id", "load", "wording", "owner", "entries"}; the theme's `entries` are then all of theirs."""
    try:
        with open(os.path.join(memory_dir, THEMES_FILE), encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return []
    out, cur, pr = [], None, None
    for line in text.split("\n"):
        m = PRINCIPLE_HEAD.match(line)
        if m and cur is not None:
            pr = {"id": m.group(1), "load": re.sub(r"\s+", "", m.group(2).lower()), "wording": m.group(3).strip(), "owner": [], "entries": []}
            cur["principles"].append(pr)
            continue
        m = THEME_HEAD.match(line)
        if m and not line.startswith("###"):
            cur, pr = {"name": m.group(1), "words": set(), "start": set(), "entries": [], "principles": [], "loose": []}, None
            out.append(cur)
            continue
        kv = KV_LINE.match(line.strip()) if cur is not None else None
        if not kv:
            continue
        key, val = kv.group(1), kv.group(2)
        if pr is not None and key in ("owner", "entries"):
            if key == "owner":
                pr["owner"].append(val.strip().strip('"'))
            else:
                pr["entries"] = [x.strip() for x in val.split(",") if x.strip()]
                cur["entries"] += [x for x in pr["entries"] if x not in cur["entries"]]
            continue
        if key not in ("words", "start", "entries"):
            continue
        vals = [x.strip() for x in val.split(",") if x.strip()]
        if key == "words":
            cur["words"] = {x.lower() for x in vals}
        elif key == "start":
            cur["start"] = {x.lower() for x in vals}
        else:
            cur["entries"] += [x for x in vals if x not in cur["entries"]]
            cur["loose"] += [x for x in vals if x not in cur["loose"]]   # DS1: in the theme, under no principle yet
    if uses_dir(memory_dir):
        _entry_members(memory_dir, out)
    return out


def _entry_members(memory_dir, themes):
    """LF2: the members the entries name (`principle: T<n>`, `in_theme: <name>`) added to their principle and theme, in
    id order; an entry's field wins over a member line an older themes.md still holds."""
    pr = {p["id"]: (t, p) for t in themes for p in t["principles"]}
    by_name = {t["name"].lower(): t for t in themes}
    rows = sorted((e for e in load_entries(memory_dir) if e.get("principle") or e.get("in_theme")), key=lambda e: _id_key(e["id"]))
    named = {e["id"] for e in rows}
    for t in themes:                                     # a member line for an entry that names its own place elsewhere
        t["loose"] = [i for i in t["loose"] if i not in named]
        for p in t["principles"]:
            p["entries"] = [i for i in p["entries"] if i not in named]
    for e in rows:
        hit = pr.get(e.get("principle") or "")
        if hit:
            hit[1]["entries"].append(e["id"])
            continue
        t = by_name.get(str(e.get("in_theme") or "").lower())
        if t is not None:
            t["loose"].append(e["id"])
    for t in themes:
        t["entries"] = [i for p in t["principles"] for i in p["entries"]] + [i for i in t["loose"]]
        t["entries"] = list(dict.fromkeys(t["entries"]))


def text_words(text):
    """The words of a prompt or a task, lower case (a word is letters, digits, `_`, `-` or `.` inside it)."""
    return {w.strip(".-_") for w in re.findall(r"[a-z0-9][a-z0-9_.-]*", str(text or "").lower())} - {""}


def themes_in(themes, text):
    """M1: the themes whose words are in this text, in the file's order."""
    words = text_words(text)
    return [t for t in themes if t["words"] & words]


def themed_ids(themes):
    return {i for t in themes for i in t["entries"]}


def starts_for(load, role):
    """DS1: does a principle of this `load` come at this role's start? `start`: every role; `start:<role>,..`: those."""
    load = str(load or "")
    if load == "start":
        return True
    return load.startswith("start:") and str(role or "").lower() in load[6:].split(",")


def start_ids(themes, role):
    """The entries a role gets at its start. DS1: those of the principles that start for it (`start`, or
    `start:<role>`), and of a theme with no principles whose `start:` names the role (M1); the rest come with their
    theme, by the prompt or the task."""
    role = str(role or "").lower()
    out = []
    for t in themes:
        if t.get("principles"):
            out += [i for p in t["principles"] if starts_for(p["load"], role) for i in p["entries"]]
        elif role in t["start"]:
            out += t["entries"]
    return out


def start_principles(themes, role=""):
    """DS1: the principles a role gets at its start, as (id, wording)."""
    return [(p["id"], p["wording"]) for t in themes for p in t.get("principles") or [] if starts_for(p["load"], role)]


def triggers(entry):
    """M1: an entry's triggers as (kind, words): `tool:AskUserQuestion` -> ("tool", ["askuserquestion"]);
    `cmd:git push` -> ("cmd", ["git", "push"])."""
    out = []
    for spec in str(entry.get("trigger") or "").split(";"):
        kind, _, val = spec.strip().partition(":")
        if kind.strip() in ("tool", "cmd") and val.strip():
            out.append((kind.strip(), val.strip().lower().split()))
    return out


def command_words(cmd):
    """The command's words, segment by segment (`&&`, `;`, `|`), each a path's base name, flags dropped: what a `cmd:`
    trigger is matched against. A command is a format the shell defines, never prose."""
    import shlex
    segs = []
    for seg in re.split(r"&&|\|\||;|\||\n", str(cmd or "")):
        try:
            words = shlex.split(seg)
        except ValueError:
            words = seg.split()
        keep, skip = [], False
        for w in words:
            if skip or not w:
                skip = False
                continue
            if w in ("-C", "-c"):            # git -C <dir>, -c <key=value>: the value is no word of the command
                skip = True
            elif not w.startswith("-"):
                keep.append(os.path.basename(w.rstrip("/")).lower())
        segs.append(keep)
    return [s for s in segs if s]


# what may stand before a command's own words: an interpreter or a wrapper (`python3 -I .kit/kit.py ask`, `env X=1 git
# push`), never another command (`echo git push` runs echo)
LEADS = frozenset({"python", "python3", "env", "sudo", "nohup", "time", "timeout", "exec", "command"})


def _has_run(seq, run):
    """True when the segment runs `run`: its words are at the segment's start, after leads alone."""
    for i in range(len(seq) - len(run) + 1):
        if seq[i:i + len(run)] == run:
            return True
        if not (seq[i] in LEADS or "=" in seq[i] or seq[i].isdigit()):
            return False
    return False


def trigger_hits(entry, tool="", cmd=""):
    """True when this tool call is one of the entry's triggers (a tool by its name; a command by consecutive words)."""
    tool_l = str(tool or "").lower()
    segs = command_words(cmd) if cmd else []
    for kind, words in triggers(entry):
        if kind == "tool" and tool_l and words == [tool_l]:
            return True
        if kind == "cmd" and any(_has_run(s, words) for s in segs):
            return True
    return False


def _jit_rows(memory_dir, role, kit_root=None):
    """The active principles, rules, decisions, fixes and observations a role may be shown (its scope holds)."""
    return [e for e in load_entries(memory_dir, kit_root=kit_root)
            if e.get("status") == "active" and not is_routed_lesson(e) and _matches_scope(e, role, resume=True)]


def for_themes(memory_dir, names, role, kit_root=None):
    """M1: the active entries of these themes this role may be shown, in the themes' order."""
    allt = load_themes(memory_dir)
    themes = {t["name"]: t for t in allt}
    rows = {e["id"]: e for e in _jit_rows(memory_dir, role, kit_root)}
    out, seen = [], set()
    for n in names:
        for p in (themes.get(n) or {}).get("principles") or []:      # DS1: a topic's principle, then the rules it holds
            if starts_for(p["load"], role):              # its brief showed it
                continue
            out.append({"id": p["id"], "kind": "principle", "summary": p["wording"], "_theme": n})
            for i in p["entries"]:
                if i in rows and i not in seen:
                    seen.add(i)
                    out.append(dict(rows[i], _theme="%s, %s" % (n, p["id"])))
        for i in (themes.get(n) or {}).get("entries", []):
            if i in rows and i not in seen:
                seen.add(i)
                out.append(dict(rows[i], _theme=n))
    return out


def for_action(memory_dir, role, tool="", cmd="", kit_root=None):
    """M1: the active entries whose trigger is this tool call (R6 at `git push`, R17 at a question to the owner)."""
    return [e for e in _jit_rows(memory_dir, role, kit_root) if e.get("trigger") and trigger_hits(e, tool, cmd)]


def owner_titles(memory_dir, role, train=None, files=None, kit_root=None):
    """P4.1 step 5 and the owner (2026-12-10): a session's start set: the active distilled principles, then his rules and
    decisions (R*, D*) this role needs at start, by the ledger's own scoping (`for_resume`), as (id, summary), each by
    number; and how many other active entries the ledger holds (they come just in time: by file at the first edit).
    M1: with themes, a rule or decision comes at start only when a theme of the role's start holds it (or no theme
    does): the rest come by theme from the prompt, at their trigger, or by file."""
    d = for_resume(memory_dir, role, train=train, files=files, kit_root=kit_root)
    pr = sorted(d["principles"], key=lambda e: _id_key(e["id"]))
    rows = [e for e in d["decisions"] + d["active"] if e.get("kind") in ("rule", "decision")]
    themes = load_themes(memory_dir)
    lead = []
    if themes:
        keep, themed = set(start_ids(themes, role)), themed_ids(themes)
        rows = [e for e in rows if e["id"] in keep or e["id"] not in themed]
        if any(t.get("principles") for t in themes):     # DS1: only the start principles, and what no theme holds
            pr = [e for e in pr if e["id"] in keep or e["id"] not in themed]
            lead = start_principles(themes, role)
    rows.sort(key=lambda e: (e["kind"] != "decision", _id_key(e["id"])))
    shown = {e["id"] for e in pr + rows} | {i for i, _ in lead}
    # the rest is his ledger alone: the kit's own folded lessons (PR #7) are not his rules, so they are not counted here
    rest = sum(1 for e in load_entries(memory_dir) if e.get("status") == "active" and e["id"] not in shown)
    return {"principles": lead + [(e["id"], _flat(e.get("summary") or "")) for e in pr],
            "rules": [(e["id"], _flat(e.get("summary") or "")) for e in rows], "rest": rest}


# signal: R18's measured 22,008-byte bar on the orchestrator's full resume (2026-12-10: 36,293 with the ledger whole);
# a principle keeps its first 140 characters there (the brief keeps 100), the rest one `ledger show` away
PRINCIPLE_CHARS = 140


def _cut_words(text, n):
    t = " ".join(str(text or "").split())
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0].rstrip(",;:") + " …"


def format_resume(memory_dir, role, train=None, files=None, kit_root=None, skip_file_scoped=False):
    """Render compact Markdown lines for `kit.py resume --role <role>`."""
    data = for_resume(memory_dir, role, train=train, files=files, kit_root=kit_root,
                      skip_file_scoped=skip_file_scoped)
    themes = load_themes(memory_dir)
    later = 0
    if themes:                   # M1: what comes just in time (by theme, at its trigger) leaves the full resume too
        keep, themed = set(start_ids(themes, role)), themed_ids(themes)
        for k in ("decisions", "active"):
            kept = [e for e in data[k] if e["id"] in keep or e["id"] not in themed]
            later += len(data[k]) - len(kept)
            data[k] = kept
        if any(t.get("principles") for t in themes):     # DS1: a topic principle's entries come with its theme
            kept = [e for e in data["principles"] if e["id"] in keep or e["id"] not in themed]
            later += len(data["principles"]) - len(kept)
            data["principles"] = kept
        # the full resume names each principle and decision by its title; its words, reasons and rejections are one
        # `kit.py ledger show <id>` away (M1: under the measured bar, R18)
        title = lambda e: dict(e, summary=str(e.get("summary") or "").split(": ", 1)[0], because="", rejected="")  # noqa: E731
        data["principles"] = [dict(e, summary=_cut_words(e.get("summary"), PRINCIPLE_CHARS)) for e in data["principles"]]
        data["decisions"] = [title(e) for e in data["decisions"]]
    lines = []
    lead = start_principles(themes, role) if themes else []
    if lead:
        lines += ["", "## Start principles (DS1: the rest come with their theme)"]
        lines += ["- **%s**: %s" % (i, w) for i, w in lead]
    root = kit_root
    cache = read_checks_cache(root) if root else {}
    if data["principles"]:
        lines.append("")
        lines.append("## Distilled Principles (User Model)")
        lines += _grouped(data["principles"] + [r for r in data["active"] if any(r["id"] in (p.get("keeps") or []) for p in data["principles"])], root)
        kept = {k for p in data["principles"] for k in p.get("keeps") or []}
        data["active"] = [r for r in data["active"] if r["id"] not in kept]
    if data["decisions"]:
        lines.append("")
        lines.append("## Settled Decisions")
        for d in data["decisions"]:
            extra = []
            if d.get("because"):
                extra.append("because: %s" % d["because"])
            if d.get("rejected"):
                extra.append("rejected: %s" % d["rejected"])
            tail = (" [%s]" % "; ".join(extra)) if extra else ""
            lines.append("- **%s**: %s%s%s" % (d["id"], d["summary"], tail, _note(root, d, cache)))
    if data["active"]:
        lines.append("")
        lines.append("## Active Rules & Observations (un-subsumed)")
        for r in data["active"]:                # the rule alone: its words and source stay in the ledger (`kit.py ledger show`)
            lines.append("- **%s**: %s%s%s" % (r["id"], r["summary"], (" (`%s`)" % r["source"]) if r["kind"] == "lesson" and r.get("source") else "",
                                               _note(root, r, cache)))
    if data["principles"] and (data["active"] or data["decisions"]):
        lines += ["", "*When two disagree: a decision, then the exact rule, then the principle; between two of a kind, his newest word.*"]
    if data["proposed_principles"]:
        lines.append("")
        lines.append("## Proposed, waiting on the owner (keep: `kit.py ledger confirm <id> --by <his yes>`; no: `kit.py ledger veto <id>`)")
        for p in data["proposed_principles"]:
            lines.append("- **%s**: %s (subsumes %s)" % (p["id"], p["summary"], ", ".join(p.get("subsumes") or [])))
    if data["hook_enforced_count"]:
        lines.append("")
        lines.append("*(+ %d hook/test-enforced invariants active silently; not repeated here)*" % data["hook_enforced_count"])
    if later:
        lines.append("")
        lines.append("*(+ %d come just in time: by theme from the prompt or task, at their action; `kit.py ledger show "
                     "<id>`)*" % later)
    return lines


def check_ledger(memory_dir, root=None, comments=None):
    """Validate ledger integrity:
    1. Every `enforced_by: hook:<name>` exists in installed hooks (turns red if missing).
    2. Every `quote` whose `source` is a board comment ID present in `comments` appears in that comment.
    3. Every `subsumed` entry points to an existing active Principle.
    """
    entries = load_entries(memory_dir, kit_root=root)
    by_id = {e["id"]: e for e in entries}
    gone = {e["id"]: e for e in load_archive(memory_dir)}
    errors = []
    warnings = []
    for e in entries:
        old = e.get("replaces") or ""
        if e["status"] in LIVE and old and (by_id.get(old) or {}).get("status") in LIVE and old != e["id"]:
            errors.append("%s replaces %s, which is still live: `kit.py lessons replace %s %s` moves it to the archive"
                          % (e["id"], old, e["id"], old))
        if e["status"] == "replaced":
            errors.append("%s is replaced but still in the ledger: `kit.py lessons replace %s %s` moves it to the archive"
                          % (e["id"], e.get("replaced_by") or "<successor>", e["id"]))
    for t, ids in topic_clashes(entries):
        errors.append("%s are live rules on one topic (%r): one rule per topic (EM5): rewrite the first with the others' "
                      "wording (`kit.py ledger observe ... --refines %s`), then `kit.py lessons replace %s <each other>`"
                      % (", ".join(ids), t, ids[0], ids[0]))
    hook_dirs = []
    if root:
        for rel in (".kit/hooks", ".claude/hooks/kit", ".agents/hooks/kit", "kit/hooks", ".kit"):
            d = os.path.join(root, rel)
            if os.path.isdir(d):
                hook_dirs.append(d)
    for e in entries:
        err = scope_error(e.get("scope"))
        if err and e["status"] in ("active", "proposed"):
            errors.append("%s: %s" % (e["id"], err))
        for k, hname in check_specs(e.get("enforced_by")) if e["status"] == "active" else []:    # each spec, not the whole line
            if k == "hook" and hook_dirs and not any(os.path.isfile(os.path.join(d, hname)) for d in hook_dirs):
                errors.append("%s: enforced_by hook:%s not found in installed hooks" % (e["id"], hname))
        if e["status"] == "subsumed":
            pid = e.get("subsumed_by") or ""
            if pid not in by_id or by_id[pid].get("status") != "active":
                errors.append("%s: subsumed_by %r is not an active principle" % (e["id"], pid))
        if comments and e.get("quote") and e.get("source"):
            src = e["source"].split(",")[0].strip()
            if src in comments:
                body = str((comments[src] or {}).get("body") or (comments[src] or {}).get("text") or "")
                q = _flat(e["quote"].split("|")[0])
                if q and q.lower() not in _flat(body).lower():
                    errors.append("%s: quote not found verbatim in comment %s" % (e["id"], src))
        for k in (e.get("keeps") or []) if e["status"] == "active" else []:
            if (by_id.get(k) or {}).get("status") != "active" and (gone.get(k) or {}).get("status") != "replaced":
                errors.append("%s: keeps %s, which is not active" % (e["id"], k))
        if e["status"] == "proposed" and e["kind"] == "principle":
            warnings.append("%s: proposed principle waiting on owner confirmation" % e["id"])
    # P0.6: a check is known to test its rule only once its break was seen making it fail; the others are listed
    no_breaks = [e["id"] for e in entries if e["status"] == "active" and check_specs(e.get("enforced_by"))
                 and not str(e.get("design_breaks") or "").strip()]
    return {"ok": not errors, "errors": errors, "warnings": warnings, "count": len(entries), "no_breaks": no_breaks,
            "restated": restatements(entries, root) if root else []}


# P0.6 (audit 2 #28): a rule restated outside the ledger outlives its merge (CL89's "a cause seen twice becomes a step"
# against D6). These texts are read for each live rule's "never/not X": a sentence that says X with no negation is
# listed, for the part to correct or the owner to rule on. Lexical only (no model call): a restatement in other words
# is not seen.
RESTATED_IN = ("kit/templates/*.md", "kit/kitcore/index.py", "scripts/review/g2_goal_tests.py", "kit/**/*.py",
               "scripts/*.py")
_NEG_PHRASE = re.compile(r"\b(?:never|not|no)\s+(?=((?:[a-z]+\s+){1,5}[a-z]+))", re.I)
_ANY_NEG = re.compile(r"\b(?:never|not|no|don't|doesn't|cannot|can't|without|nor|unless|instead of|rather than)\b", re.I)


_ARTICLES = ("a", "an", "the")


def _phrase(words):
    return [_stem(w) for w in words if w not in _ARTICLES]


def negated_phrases(entry):
    """Each `never X` / `not X` a live rule or decision says, as X's first four words (articles left out, stemmed):
    at least two words of its own (not stop words)."""
    out = []
    for m in _NEG_PHRASE.finditer(str(entry.get("summary") or "")):
        c = _phrase(_words(re.split(r"[,;:.()]|\s(?:and|or|but|never|not)\s", m.group(1))[0]))[:4]
        if sum(1 for w in c if len(w) >= 3 and w not in STOP_WORDS) >= 2 and c not in out:
            out.append(c)
    return out


def _says(words, phrase):
    """The phrase, word for word, somewhere in the sentence."""
    n = len(phrase)
    return any(words[i:i + n] == phrase for i in range(len(words) - n + 1))


def restated_texts(root):
    """[(path:line, sentence)] of the texts a rule is restated in: templates, index.py's command texts, the goal lines,
    and the comments of the kit's code."""
    import glob as _glob
    out, seen = [], set()
    for pat in RESTATED_IN:
        for p in sorted(_glob.glob(os.path.join(root, pat), recursive=True)):
            rel = os.path.relpath(p, root)
            if rel in seen or "/archive/" in rel or os.path.basename(rel).startswith("test_"):
                continue
            seen.add(rel)
            try:
                with open(p, encoding="utf-8", errors="replace") as fh:
                    lines = fh.read().splitlines()
            except OSError:
                continue
            whole = rel.endswith(".md") or rel.endswith(("index.py", "g2_goal_tests.py"))
            for n, ln in enumerate(lines, 1):
                text = ln if whole else (ln.split("#", 1)[1] if "#" in ln else "")
                for sent in re.split(r"(?<=[.;!?])\s+", text.strip()):
                    if len(sent) >= 20:
                        out.append(("%s:%d" % (rel, n), sent))
    return out


def restatements(entries, root, texts=None):
    """[{rule, where, text, words}]: a sentence outside the ledger that says what a live rule says never to."""
    rules = [(e, negated_phrases(e)) for e in entries if e.get("status") == "active" and e.get("kind") in RULE_KINDS]
    rules = [(e, ps) for e, ps in rules if ps]
    out = []
    for where, sent in restated_texts(root) if texts is None else texts:
        sent = re.sub(r"\"[^\"]*\"", "", sent)            # his words quoted are the rule's own source, not a restatement
        if _ANY_NEG.search(sent):
            continue
        have = _phrase(_words(sent))
        for e, ps in rules:
            hit = next((p for p in ps if _says(have, p)), None)
            if hit:
                out.append({"rule": e["id"], "where": where, "text": sent[:200], "words": " ".join(hit)})
                break
    return out


def init_ledger(memory_dir):
    """Bootstrap `<memory_dir>/ledger.md`, importing any legacy `<memory_dir>/principles.md` lines. Its scopes are bare
    words (`part`, a train): a role becomes role:<r>, another word train:<w>; a clerk line is named in `skipped`."""
    with _locked(memory_dir):
        return _init(memory_dir)


def _init(memory_dir):
    p = ledger_path(memory_dir)
    if os.path.isfile(p):
        return {"ok": True, "path": p, "imported": 0, "note": "ledger already exists"}
    entries = []
    legacy = os.path.join(memory_dir, "principles.md")
    imported, skipped = 0, []
    if os.path.isfile(legacy):
        try:
            with open(legacy, encoding="utf-8") as fh:
                for line in fh:
                    s = line.strip()
                    if not s.startswith(("-", "*")):
                        continue
                    text = s.lstrip("-* ").strip()
                    m = re.search(r"\(scope:\s*([^)]+)\)", text, re.I)
                    scopes = []
                    for w in (_norm_scopes(m.group(1)) if m else ["all"]):
                        lw = w.lower()
                        scopes.append(lw if lw in ("all", "project") else "role:" + lw if lw in SCOPE_ROLES + ("clerk",)
                                      else w if ":" in w else "train:" + lw)
                    scopes = [x for x in scopes if x != "role:clerk"]
                    if not scopes or scope_error(scopes):
                        skipped.append(text)
                        continue
                    clean = re.sub(r"\s*\(scope:\s*[^)]+\)", "", text, flags=re.I).strip()
                    if clean:
                        imported += 1
                        entries.append({
                            "id": "P%d" % imported,
                            "kind": "principle",
                            "status": "active",
                            "summary": clean,
                            "scope": scopes,
                            "enforced_by": OPEN,
                            "quote": "",
                            "source": "principles.md",
                            "theme": "",
                            "because": "",
                            "rejected": "",
                            "subsumes": [],
                            "subsumed_by": "",
                            "replaces": "",
                            "created_at": _now_iso(),
                        })
        except OSError:
            pass
    save_entries(memory_dir, entries)
    return {"ok": True, "path": p, "imported": imported, "skipped": skipped}


# ---------------------------------------------------------------- M8: replacing and forgetting
# An entry that replaces another names it (`replaces: <id>`); the old one leaves the memory for the archive, with a pointer
# to its successor, so a session never meets two rules that disagree. Then three checks with no model: two live entries
# on the same subject that contradict each other, a second claim of authority in the guides, an entry nobody has
# confirmed for longer than the kit config's days (a review list on the board, never a silent delete).

def archive_path(memory_dir):
    return os.path.join(memory_dir, "archive", "ledger.md")


def load_archive(memory_dir):
    p = archive_path(memory_dir)
    try:
        with open(p, encoding="utf-8") as fh:
            return parse_ledger(fh.read(), source=p)
    except OSError:
        return []


def _retire(memory_dir, entries, old_id, new_id):
    """Take `old_id` out of `entries` (the live ledger) and append it to the archive, replaced by `new_id`."""
    old = next((e for e in entries if e["id"] == old_id), None)
    if old is None:
        return None
    entries.remove(old)
    old = dict(old, status="replaced", replaced_by=new_id)
    arch = [e for e in load_archive(memory_dir) if e["id"] != old_id] + [old]
    p = archive_path(memory_dir)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    text = render_ledger(arch).replace("# Memory Ledger", "# Memory archive (replaced entries, each with its successor)", 1)
    fd, tmp = tempfile.mkstemp(prefix=".archive-", dir=os.path.dirname(p))
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, p)
    return old


def replace(memory_dir, new_id, old_id):
    """`new_id` wins: `old_id` goes to the archive with `replaced_by: new_id`, and `new_id` says `replaces: old_id`."""
    with _locked(memory_dir):
        entries = load_entries(memory_dir)
        by = {e["id"]: e for e in entries}
        if new_id == old_id:
            return {"error": "an entry cannot replace itself"}
        if (by.get(new_id) or {}).get("status") not in LIVE:
            return {"error": "%s: no live entry has that id" % new_id}
        if old_id not in by:
            return {"error": "%s: no entry in the ledger has that id" % old_id}
        by[new_id]["replaces"] = old_id
        _retire(memory_dir, entries, old_id, new_id)
        for e in entries:                                     # what pointed at the old one now points at its successor
            if e.get("subsumed_by") == old_id:
                e["subsumed_by"] = new_id
        return {"ok": True, "kept": new_id, "archived": old_id, "path": save_entries(memory_dir, entries),
                "archive": archive_path(memory_dir)}


def keep(memory_dir, eid, when=None):
    """The owner (or a check against reality) says `eid` still holds: its `confirmed_at` is now."""
    with _locked(memory_dir):
        entries = load_entries(memory_dir)
        e = next((x for x in entries if x["id"] == eid and x["status"] in LIVE), None)
        if e is None:
            return {"error": "%s: no live entry has that id" % eid}
        e["confirmed_at"] = when or _now_iso()
        return {"ok": True, "entry": eid, "confirmed_at": e["confirmed_at"], "path": save_entries(memory_dir, entries)}


def _when(text):
    """The first date in a text (2026-11-23, 2026-11-23T10:00:00Z), as a UTC datetime; None when there is none."""
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", str(text or ""))
    if not m:
        return None
    try:
        return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), tzinfo=timezone.utc)
    except ValueError:
        return None


def stale(items, days, now=None):
    """The items (each {id, confirmed, ...}: `confirmed` its last confirmation or, failing one, its writing) unconfirmed
    for more than `days` days, oldest first; an item with no date at all is listed too (nobody ever confirmed it)."""
    now = now or datetime.now(timezone.utc)
    out = []
    for it in items:
        d = _when(it.get("confirmed"))
        age = None if d is None else (now - d).days
        if age is None or age > int(days):
            out.append(dict(it, age=age))
    out.sort(key=lambda x: (x["age"] is not None, -(x["age"] or 0), x["id"]))
    return out


def entry_items(entries):
    """Live ledger entries as the generic items the checks read: {id, text, files, theme, source, confirmed}."""
    out = []
    for e in entries:
        if e.get("status") not in LIVE or e.get("kind") == "fix" or is_routed_lesson(e):   # a lesson: kitcore's memory_items
            continue
        files = [s.split(":", 1)[1].strip() for g in scope_groups(e.get("scope")) for s in g if s.lower().startswith("files:")]
        out.append({"id": e["id"], "text": e.get("summary", ""), "files": files, "theme": e.get("theme", ""),
                    "source": e.get("_file", ""), "confirmed": e.get("confirmed_at") or e.get("created_at") or ""})
    return out


# -- two live entries that contradict each other
NEG = re.compile(r"^(never|not|no|don't|dont|doesn't|cannot|can't|without|nor|ne|pas|jamais|aucun|sans)$")
POS = frozenset({"always", "must", "do", "should", "only", "toujours", "doit"})
OPPOSITE = (("add", "remove"), ("enable", "disable"), ("allow", "refuse"), ("allow", "forbid"), ("allow", "deny"),
            ("keep", "drop"), ("keep", "delete"), ("show", "hide"), ("include", "exclude"), ("open", "close"),
            ("first", "last"), ("before", "after"), ("push", "never-push"), ("ajouter", "supprimer"),
            ("garder", "supprimer"), ("afficher", "masquer"), ("avant", "après"), ("premier", "dernier"))
_OPP = {}
for _a, _b in OPPOSITE:
    _OPP.setdefault(_a, set()).add(_b)
    _OPP.setdefault(_b, set()).add(_a)
SETTING = re.compile(r"`?\b([a-z][a-z0-9]*(?:[_.][a-z0-9]+)+)`?\s*(?:=|:|to|is|à)\s*`?(-?[\w./%-]+)`?", re.I)
MEASURE = re.compile(r"\b([a-z]{3,})\s+(?:is|are|of|at|to|=|est|de|à)?\s*(\d+(?:\.\d+)?)\s*(px|days?|hours?|minutes?|seconds?|%|ms|jours?|heures?)\b", re.I)


def _stem(w):
    w = w.lower()
    for suf in ("ing", "ed", "es", "s"):
        if len(w) > len(suf) + 2 and w.endswith(suf):
            return w[:-len(suf)]
    return w


def _words(text):
    return re.findall(r"[a-zà-ÿ0-9']+", str(text or "").lower())


def _claims(text):
    """{verb stem: polarity} of a text's directives: `never X` and `do not X` are -1, `always X`, `must X`, and a
    sentence that starts with X are +1."""
    out = {}
    for sent in re.split(r"[.;:!?\n]+|\s[-–—]\s", str(text or "")):
        w = _words(sent)
        for i, t in enumerate(w):
            if NEG.match(t) and i + 1 < len(w):
                j = i + 2 if w[i + 1] in ("to", "be") and i + 2 < len(w) else i + 1
                out[_stem(w[j])] = out.get(_stem(w[j]), 0) | 2          # bit 2: said negatively
            elif t in POS and i + 1 < len(w) and not NEG.match(w[i + 1]):
                out[_stem(w[i + 1])] = out.get(_stem(w[i + 1]), 0) | 1  # bit 1: said positively
        if w and not NEG.match(w[0]) and w[0] not in POS:
            out[_stem(w[0])] = out.get(_stem(w[0]), 0) | 1
    return out


def _settings(text):
    out = {}
    for k, v in SETTING.findall(str(text or "")):
        out.setdefault(k.lower(), set()).add(v.lower().rstrip(".,"))
    for noun, n, unit in MEASURE.findall(str(text or "")):
        if noun.lower() not in STOP_WORDS:
            out.setdefault("%s (%s)" % (_stem(noun), _stem(unit.lower())), set()).add(n)
    return out


def _same_subject(a, b, common=frozenset()):
    """Why two items speak of the same thing ('' when they do not): a file they both name, their theme, or three
    words of their own in common (words most entries use, like the project's name, do not count)."""
    fa, fb = set(a.get("files") or []), set(b.get("files") or [])
    shared = sorted(x for x in fa for y in fb if x == y or fnmatch.fnmatch(x, y) or fnmatch.fnmatch(y, x))
    if shared:
        return "both on %s" % shared[0]
    if a.get("theme") and a.get("theme") == b.get("theme"):
        return "both on theme %s" % a["theme"]
    ka = {_stem(w) for w in _keywords(a.get("text"))} - set(common)
    kb = {_stem(w) for w in _keywords(b.get("text"))} - set(common)
    both = ka & kb
    return ("both on %s" % ", ".join(sorted(both)[:4])) if len(both) >= 3 and len(both) * 5 >= len(ka | kb) else ""


def _common_words(items):
    """The words more than a third of the items use (at least 6 items): they name the project, not a subject."""
    if len(items) < 6:
        return frozenset()
    df = {}
    for it in items:
        for w in {_stem(x) for x in _keywords(it.get("text"))}:
            df[w] = df.get(w, 0) + 1
    return frozenset(w for w, n in df.items() if n * 3 > len(items))


def contradiction(a, b, common=frozenset()):
    """Why two items contradict each other (None: they do not): the same subject, and opposite verbs on it, or one
    setting with two values."""
    subj = _same_subject(a, b, common)
    if not subj:
        return None
    sa, sb = _settings(a.get("text")), _settings(b.get("text"))
    for k in sorted(set(sa) & set(sb)):
        if sa[k] and sb[k] and not (sa[k] & sb[k]):
            return "%s: %s says %s = %s, %s says %s" % (subj, a["id"], k, "/".join(sorted(sa[k])), b["id"], "/".join(sorted(sb[k])))
    ca, cb = _claims(a.get("text")), _claims(b.get("text"))
    for v in sorted(set(ca) & set(cb)):
        if len(v) < 3 or v in STOP_WORDS:
            continue
        if (ca[v] == 1 and cb[v] == 2) or (ca[v] == 2 and cb[v] == 1):
            pos, neg = (a, b) if ca[v] == 1 else (b, a)
            return "%s: %s says %s, %s says never %s" % (subj, pos["id"], v, neg["id"], v)
    for v in sorted(ca):
        for o in sorted(_OPP.get(v, ())):
            if o in cb and ca[v] & 1 and cb[o] & 1:
                return "%s: %s says %s, %s says %s" % (subj, a["id"], v, b["id"], o)
    return None


def contradictions(items):
    """[{a, b, why}] for every pair of live items that contradict each other, each pair once."""
    out, common = [], _common_words(items)
    for i, a in enumerate(items):
        for b in items[i + 1:]:
            if a["id"] == b["id"]:
                continue
            why = contradiction(a, b, common)
            if why:
                out.append({"a": a["id"], "b": b["id"], "why": why, "a_source": a.get("source", ""), "b_source": b.get("source", "")})
    return out


# -- a second claim of authority
AUTHORITY = re.compile(
    r"(single source of truth|source of truth|the one record|is the authority|authoritative|takes? precedence over|"
    r"ranks? first|wins over|overrides? (?:every|all|any|the other)|supersedes|"
    r"source de v[ée]rit[ée]|fait foi|fait autorit[ée]|prime sur|pr[ée]vaut sur|r[ée]f[ée]rence unique|seule r[ée]f[ée]rence|"
    r"document de r[ée]f[ée]rence)", re.I)
# a claim of authority about documents, not prose: Harmonize's music docs say "the reference pitch", "the tonic comes first"
DOC_NOUN = re.compile(r"\b(docs?|documents?|files?|guides?|rules?|readme|memory|lessons?|ledger|board|prompts?|"
                      r"fichiers?|r[èe]gles?|m[ée]moire|consignes?)\b|\.md\b", re.I)
SELF = re.compile(r"\b(this (?:file|doc|document|guide|page)|ce (?:fichier|document|guide)|le pr[ée]sent (?:fichier|document)|"
                  r"celui-ci)\b", re.I)
FILE_REF = re.compile(r"`?([\w./-]+\.(?:md|json|txt|py|yml|yaml))`?|\b(the board|le tableau|CLAUDE\.md|AGENTS\.md)\b", re.I)


def authority_claims(paths, root=""):
    """[{file, line, authority, text}]: each line of a guide or memory file that says something is the authority (ranks
    first, the source of truth, takes precedence). `authority` is what it names: a file or the board, else the file the
    line is in (a doc claiming first rank for itself)."""
    out = []
    for p in paths:
        try:
            with open(p, encoding="utf-8") as fh:
                lines = fh.read().splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        rel = os.path.relpath(p, root) if root else p
        fence = False
        for n, line in enumerate(lines, 1):
            if line.lstrip().startswith("```"):
                fence = not fence
            if fence or not AUTHORITY.search(line):
                continue
            m = AUTHORITY.search(line)
            near = line[max(0, m.start() - 120):m.end() + 60]
            if not DOC_NOUN.search(near):
                continue                                            # music, physics, a recipe: not about documents
            refs = [(x or y) for x, y in FILE_REF.findall(near)]
            if SELF.search(near):
                who = rel
            elif not refs:
                continue                                            # names no document: nothing to compare
            else:
                who = min(refs, key=lambda r: abs(near.find(r) - (m.start() - max(0, m.start() - 120))))
            who = who.lower().replace("le tableau", "the board")
            out.append({"file": rel, "line": n, "authority": who, "text": _flat(line)[:200], "claim": m.group(1).lower()})
    return out


def authority_conflicts(claims):
    """Authority said in one place only: [{kind, authority, where, why}]. Two different things each claimed first (two
    docs each ranking first) is a `conflict`; the same authority claimed again in another file is a `repeat`."""
    out = []
    selfs = [c for c in claims if c["authority"] == c["file"].lower()]
    by_file = {}
    for c in selfs:
        by_file.setdefault(c["file"], c)
    if len(by_file) > 1:
        where = ["%s:%d" % (c["file"], c["line"]) for c in by_file.values()]
        out.append({"kind": "conflict", "authority": ", ".join(sorted(by_file)), "where": where,
                    "why": "%d files each claim to rank first: %s" % (len(by_file), "; ".join(
                        "%s:%d \"%s\"" % (c["file"], c["line"], c["text"][:90]) for c in by_file.values()))})
    named = {}
    for c in claims:
        if c not in selfs:
            named.setdefault(c["authority"], {}).setdefault(c["file"], c)
    for who, files in sorted(named.items()):
        if len(files) > 1:
            where = ["%s:%d" % (c["file"], c["line"]) for c in files.values()]
            out.append({"kind": "repeat", "authority": who, "where": where,
                        "why": "%s is called the authority in %d files (%s): say it in one, point to it from the others"
                               % (who, len(files), ", ".join(where))})
    return out


# ---------------------------------------------------------------- M7: every entry is checked against reality
# A lesson (`check:` line) or a ledger row (`enforced_by:`) names what enforces it, `;` between several:
#   test:<path>[::<Class>[.<method>]]   a test (python unittest, or a .js run with node): it must exist and pass
#   hook:<name>                         a hook file in the installed hooks
#   code:<path>[#<text>]                the code that implements it: the file (a glob) exists, and holds <text>
#   refusal:<path>#<text>               the refusal a command prints: <text> is still in that file
# An entry with none is "unchecked since <date>" wherever it is given to a session, never presented as certain.
CHECK_KINDS = ("test", "hook", "code", "refusal")
CHECKED_KINDS = ("lesson", "decision", "rule", "principle", "observation")
VAGUE_REMEDY = re.compile(r"(?i)\b(be (?:more |extra )?careful|pay (?:more |close )?attention|remember to|try to remember|"
                          r"keep in mind|don'?t forget|do not forget|double[- ]check|be vigilant|stay alert|take care to)\b")
CHECKS_CACHE = os.path.join(".kit", "run", "memory-checks.json")
HOOK_DIRS = (".kit/hooks", ".claude/hooks/kit", ".agents/hooks/kit", "kit/hooks", ".kit")


def check_specs(value):
    """[(kind, target)] from a `check:` / `enforced_by:` value; `open` (`review` in older rows, or nothing) is none."""
    out = []
    for part in re.split(r"\s*;\s*", str(value or "").strip()):
        k, _, t = part.partition(":")
        k = k.strip().lower()
        if k in CHECK_KINDS and t.strip():
            out.append((k, t.strip()))
    return out


def check_error(value):
    """Why a `check:` value is malformed, or ''."""
    v = str(value or "").strip()
    if not v or v.lower() in NO_CHECK:
        return ""
    for part in re.split(r"\s*;\s*", v):
        k, _, t = part.partition(":")
        if k.strip().lower() not in CHECK_KINDS or not t.strip():
            return "check %r: each part is one of %s followed by `:` and its target" % (part, ", ".join(k + ":" for k in CHECK_KINDS))
        if k.strip().lower() == "refusal" and "#" not in t:
            return "check %r: a refusal names its text: refusal:<file>#<the words it prints>" % part
    return ""


def vague_remedy(text, check=""):
    """The "be careful" words when a lesson's remedy is only that (no check names what enforces it), else ''."""
    if check_specs(check):
        return ""
    m = VAGUE_REMEDY.search(str(text or ""))
    return m.group(0) if m else ""


def _globbed(root, pat):
    import glob as _g
    return sorted(_g.glob(os.path.join(root, pat))) if any(c in pat for c in "*?[") else (
        [os.path.join(root, pat)] if os.path.exists(os.path.join(root, pat)) else [])


def _read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except OSError:
        return None


def _test_cmd(root, path, name):
    import sys as _sys
    if path.endswith(".js"):
        return ["node", path]
    code = ("import importlib.util,sys,unittest;sys.path.insert(0,'.');p,n=sys.argv[1],sys.argv[2];"
            "s=importlib.util.spec_from_file_location('m7_check',p);m=importlib.util.module_from_spec(s);s.loader.exec_module(m);"
            "L=unittest.defaultTestLoader;t=L.loadTestsFromName(n,m) if n else L.loadTestsFromModule(m);"
            "r=unittest.TextTestRunner(stream=sys.stderr,verbosity=0).run(t);"
            "sys.exit(0 if r.wasSuccessful() and r.testsRun else 1)")
    return [_sys.executable, "-I", "-B", "-c", code, path, name or ""]   # -B: a break of the same size is never hidden by a stale .pyc


def defines(src, name, path=""):
    """True when `src` (a file's text) defines `name`: a def, class, function or top-level assignment, and in a .js page
    test the `t('name', ...)` it registers (kit/board/test_page_*.js). The one answer for every check that names a test."""
    n = re.escape(name)
    if re.search(r"(?m)^\s*(?:async\s+)?(?:def|class|function)\s+%s\b|^\s*(?:const\s+|let\s+|var\s+)?%s\s*=" % (n, n), src):
        return True
    return path.endswith(".js") and re.search(r"\bt\(\s*['\"]%s['\"]" % n, src) is not None


def _class_body(src, cls):
    """The lines of `class <cls>` (top level or nested), up to the next line at its indent or less; None when absent."""
    lines = src.splitlines()
    for i, line in enumerate(lines):
        m = re.match(r"^(\s*)class\s+%s\b" % re.escape(cls), line)
        if not m:
            continue
        ind, body = len(m.group(1)), []
        for nxt in lines[i + 1:]:
            if nxt.strip() and len(nxt) - len(nxt.lstrip()) <= ind and not nxt.lstrip().startswith(("#", ")", "]", "}")):
                break
            body.append(nxt)
        return "\n".join(body)
    return None


def _nesting_gone(src, path, name):
    """SW3: `Class.method` names a method that class holds ('' when it does, else where the method is now). A test the
    loader cannot find under its class is a dead name, not a failing test."""
    pieces = name.split(".")
    for cls, member in zip(pieces, pieces[1:]):
        body = _class_body(src, cls)
        if body is None or re.search(r"(?m)^\s*(?:def|class)\s+%s\b" % re.escape(member), body):
            continue
        now = [c for c in re.findall(r"(?m)^\s*class\s+(\w+)", src)
               if re.search(r"(?m)^\s*(?:def|class)\s+%s\b" % re.escape(member), _class_body(src, c) or "")]
        return "%s: class %s has no %s any more%s" % (path, cls, member, (" (it is in %s now)" % ", ".join(now)) if now else "")
    return ""


# signal: the call's own exit decides; the timeout only stops a call that hangs; a memory check is one test or less,
# and a suite is stopped at 600 s
def run_check(root, kind, target, run=True, timeout=600):
    """{status: ok|fail|gone|present, why}: `gone` when what it names no longer exists, `present` when a test exists
    but was not run (run=False)."""
    import subprocess
    if kind == "hook":
        dirs = [os.path.join(root, d) for d in HOOK_DIRS if os.path.isdir(os.path.join(root, d))]
        if any(os.path.isfile(os.path.join(d, target)) for d in dirs):
            return {"status": "ok", "why": ""}
        return {"status": "gone", "why": "hook %s is in no hooks folder" % target}
    if kind in ("code", "refusal"):
        pat, _, needle = target.partition("#")
        files = _globbed(root, pat.strip())
        if not files:
            return {"status": "gone", "why": "%s no longer exists" % pat.strip()}
        if needle.strip() and not any(needle.strip() in (_read(f) or "") for f in files):
            return {"status": "gone", "why": "%s no longer holds %r" % (pat.strip(), needle.strip())}
        return {"status": "ok", "why": ""}
    path, _, name = target.partition("::")
    path, name = path.strip(), name.strip()
    full = os.path.join(root, path)
    if not os.path.isfile(full):
        return {"status": "gone", "why": "test %s no longer exists" % path}
    if name:
        src = _read(full) or ""
        for piece in name.split("."):
            if not defines(src, piece, path):
                return {"status": "gone", "why": "%s has no %s any more" % (path, piece)}
        nest = _nesting_gone(src, path, name)       # SW3: K5 named a method its class no longer holds
        if nest:
            return {"status": "gone", "why": nest}
    if not run:
        return {"status": "present", "why": ""}
    try:
        r = subprocess.run(_test_cmd(root, path, name), cwd=root, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return {"status": "fail", "why": "%s ran over %ds" % (target, timeout)}
    except OSError as e:
        return {"status": "fail", "why": "%s could not run: %s" % (target, e)}
    if r.returncode == 0:
        return {"status": "ok", "why": ""}
    return {"status": "fail", "why": "%s fails: %s" % (target, _said((r.stderr or "") + (r.stdout or "")) or "exit %d" % r.returncode)}


def _said(text):
    """R8: the cause first and the whole output in a log (kitcore.common.said); a copy without kitcore: all of it."""
    try:
        import sys
        here = os.path.dirname(os.path.abspath(__file__))
        if here not in sys.path:
            sys.path.insert(0, here)
        from kitcore import common as _c
        return _c.said(text)
    except ImportError:
        return str(text or "").strip()


def entry_check_value(entry):
    """What an entry names as its check: a lesson's `check:`, a ledger row's `enforced_by:`."""
    return entry.get("check") if "check" in entry else entry.get("enforced_by")


KIT_SHIPPED = ("kit/lessons.md", ".kit/lessons.md", "kit/ledger.md", ".kit/ledger.md")


def is_kit_repo(root):
    return os.path.isfile(os.path.join(root, "install.py")) and os.path.isdir(os.path.join(root, "kit", "hooks"))


def kit_shipped(root, entry):
    """An entry the kit ships (its lessons.md, its ledger.md): in a project its checks name the kit's own tests, which
    the kit's suite runs in the kit's repo, not here."""
    src = str(entry.get("_file") or "")
    rel = os.path.relpath(src, root) if os.path.isabs(src) else src
    return rel.replace(os.sep, "/") in KIT_SHIPPED and not is_kit_repo(root)


def check_entry(root, entry, run=True, cache=None):
    """{id, status: ok|fail|unchecked|kit, checks, why, since}. A test not run here takes the cached run's result;
    `kit`: the kit ships it and checks it in its own repo (not counted in a project)."""
    specs = check_specs(entry_check_value(entry))
    if specs and kit_shipped(root, entry):
        return {"id": entry["id"], "status": "kit", "checks": ["%s:%s" % s for s in specs], "why": "", "since": ""}
    if not specs:
        return {"id": entry["id"], "status": "unchecked", "checks": [], "why": "", "since": entry_date(root, entry)}
    whys, stale = [], False
    for kind, target in specs:
        r = run_check(root, kind, target, run=run)
        if r["status"] == "present":
            prev = ((cache or {}).get("entries") or {}).get(entry["id"]) or {}
            if prev.get("status") == "fail" and prev.get("check") == entry_check_value(entry):
                whys.append(prev.get("why") or "%s failed when last run" % target)
            elif prev.get("status") != "ok":
                stale = True
            continue
        if r["status"] != "ok":
            whys.append(r["why"])
    status = "fail" if whys else "ok"
    return {"id": entry["id"], "status": status, "checks": ["%s:%s" % s for s in specs], "why": "; ".join(whys),
            "since": "", "not_run": stale}


def entry_date(root, entry):
    """The day an entry was written: its created_at, a date in its `from:`, else the day git added its heading line,
    else its file's date."""
    for v in (entry.get("created_at"), entry.get("from"), os.path.basename(str(entry.get("_file") or ""))):
        m = re.search(r"\d{4}-\d{2}-\d{2}", str(v or ""))
        if m:
            return m.group(0)
    src = entry.get("_file") or entry.get("source") or ""
    path = src if os.path.isabs(src) else os.path.join(root, src)
    if os.path.isfile(path):
        import subprocess
        head = "## %s" % entry["id"]
        text = _read(path) or ""
        for n, line in enumerate(text.splitlines(), 1):
            if line.startswith(head):
                r = subprocess.run(["git", "-C", root, "blame", "-L", "%d,%d" % (n, n), "--porcelain", "--", path],
                                   capture_output=True, text=True)
                m = re.search(r"(?m)^committer-time (\d+)", r.stdout or "")
                if r.returncode == 0 and m and not re.search(r"(?m)^0{40}", r.stdout):
                    return datetime.fromtimestamp(int(m.group(1)), timezone.utc).strftime("%Y-%m-%d")
                break
        return datetime.fromtimestamp(os.path.getmtime(path), timezone.utc).strftime("%Y-%m-%d")
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def read_checks_cache(root):
    try:
        with open(os.path.join(root, CHECKS_CACHE), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def write_checks_cache(root, results, values):
    p = os.path.join(root, CHECKS_CACHE)
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        d = {"at": _now_iso(), "entries": {r["id"]: {"status": r["status"], "why": r["why"], "check": values.get(r["id"], "")}
                                         for r in results}}
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(d, fh, indent=1, sort_keys=True)
    except OSError:
        pass


def check_note(root, entry, cache=None):
    """What follows an entry where a session is given it: '' when its check holds, else why it is not certain."""
    r = check_entry(root, entry, run=False, cache=cache if cache is not None else read_checks_cache(root))
    if r["status"] == "unchecked":
        return " (unchecked since %s: nothing runs it, not certain)" % r["since"]
    if r["status"] == "fail":
        return " (its check FAILS: %s; not certain)" % r["why"]
    return ""


def memory_line(results, cache_at="", pointer=True):
    """The one line the orchestrator's resume carries (`pointer`: it names `lessons check`, which `lessons check` itself
    never prints)."""
    kit = [r for r in results if r["status"] == "kit"]
    results = [r for r in results if r["status"] != "kit"]
    n = len(results)
    ok = [r for r in results if r["status"] == "ok"]
    bad = [r for r in results if r["status"] == "fail"]
    un = [r for r in results if r["status"] == "unchecked"]
    stale = [r for r in ok if r.get("not_run")]
    tail = ""
    if stale:
        tail = "; %d whose tests have not run here" % len(stale)
    elif cache_at:
        tail = "; tests as of %s" % cache_at[:16].replace("T", " ")
    if kit:
        tail += "; the kit's own %d checked lessons are run in the kit's repo, not here" % len(kit)
    # CA6: `lessons check` printed this line naming itself as what runs them: the pointer only where another command reads it
    run = ": `python3 -I .kit/kit.py lessons check` runs them" if pointer else ""
    return ("Memory: %d entries: %d checked, %d failing%s, %d unchecked%s%s"
            % (n, len(ok) + len(bad), len(bad), (" (%s)" % ", ".join(r["id"] for r in bad)) if bad else "", len(un), tail, run))


def propose_check(root, title, text, files=()):
    """A check for a new lesson: the test whose name shares most words with it (a file it names first), else its code."""
    import glob as _g
    words = _keywords("%s %s" % (title, text))
    best, score = "", 0
    tests = sorted(set(_g.glob(os.path.join(root, "tests", "test_*.py")) + _g.glob(os.path.join(root, "kit", "**", "test_*.py"), recursive=True)))
    for t in tests:
        src = _read(t) or ""
        stem = set(os.path.splitext(os.path.basename(t))[0].split("_")[1:]) - STOP_WORDS
        named = 2 if any(os.path.splitext(os.path.basename(f))[0] in src for f in files) else 0
        cls = ""
        for line in src.splitlines():
            mc = re.match(r"^class\s+(\w+)", line)
            if mc:
                cls = mc.group(1)
            mt = re.match(r"^\s+def\s+(test_\w+)", line)
            if not mt:
                continue
            tw = set(mt.group(1).split("_")[1:]) - STOP_WORDS
            s = len(tw & words) + len(stem & words) + named
            if s > score:
                best, score = "test:%s::%s" % (os.path.relpath(t, root), (cls + "." if cls else "") + mt.group(1)), s
    if score >= 1:
        return best
    for g in files:
        hits = _globbed(root, g)
        if hits:
            return "code:%s" % os.path.relpath(hits[0], root)
    return ""


# -- M10: a kind of bug fixed three times, a rule the owner says twice, a decision of his: each becomes a check
# measured: M10 on the ledger (2026-11-28): the kinds fixed three times (merge loops, stale board copies) each came
# back a fourth time when patched again; the third fix is where a check was missing
FIX_RAISE = 3           # the third fix of one kind is a design question, never a fourth patch
# measured: M10 on the ledger: the owner's rules said twice (R16, R17 on 2026-12-04, the trunk rule) had no check the
# first time; the second statement is the evidence nothing enforces it
RULE_RAISE = 2          # the owner's second statement of one rule: nothing enforces it
FIX_TRAILER = re.compile(r"(?mi)^fix-kind\s*:\s*(.+?)\s*$")
SAYS_FIX = re.compile(r"(?i)^(?:fix(?:es|ed)?\b|[\w-]+\s*:\s*fix(?:es|ed)?\b|.*\bfix(?:es|ed)?\s+(?:a|the)\s+(?:bug|regression|leak)\b)")


def kind_key(kind):
    """The theme a kind is counted under, one spelling per theme (SW1: the rule kit.py's theme_norm had, so a refusal and
    the ledger count one theme the same way): lower case, hyphens and underscores as spaces, single spaces, the last
    word's plural dropped ('platform leaks' = 'platform leak', 'Stale-board-copies' = 'stale board copy'; 'two copies
    out of sync' stays as it is)."""
    words = re.sub(r"[\s_-]+", " ", str(kind or "").strip().lower()).strip(" .:;").split()
    if words:
        w = re.sub(r"(?<=[a-z]{3})s$", "", words[-1])
        words[-1] = re.sub(r"ies$", "y", re.sub(r"ie$", "y", w)) if len(w) > 4 else w
    return " ".join(words)


def record_fix(memory_dir, kind, summary, source, quote="", scope="project"):
    """One fix of one kind (`kit.py done` for a step that fixes a bug, a commit with a `Fix-kind:` line, or the seed).
    Its source (a post id, a commit) records it once: a second call with the same kind and source changes nothing."""
    th = kind_key(kind)
    if not th:
        return {"error": "a fix names its kind: a short theme (platform leak, silent error, two copies out of sync)"}
    src = _flat(source)
    if not src:
        return {"error": "a fix names its source: the post or the commit that fixed it"}
    with _locked(memory_dir):
        for e in load_entries(memory_dir):
            if e["kind"] == "fix" and kind_key(e.get("theme")) == th and e.get("source") == src:
                return {"ok": True, "entry": e, "existing": True}
        return _observe(memory_dir, summary or src, quote, src, scope, th, "fix", OPEN, "", "", "", None)


def commit_fixes(log_text):
    """[(sha, kind, subject)] of the commits in `git log --format=%H%x1f%B%x1e` output whose message names the kind of bug
    it fixes (`Fix-kind: <kind>`), and [(sha, subject)] of those that say they fix one without naming its kind."""
    named, unnamed = [], []
    for rec in str(log_text or "").split("\x1e"):
        if "\x1f" not in rec:
            continue
        sha, msg = rec.strip("\n").split("\x1f", 1)
        subject = (msg.strip().splitlines() or [""])[0].strip()
        kinds = FIX_TRAILER.findall(msg)
        if kinds:
            named += [(sha.strip(), kind_key(k), subject) for k in kinds]
        elif SAYS_FIX.match(subject):
            unnamed.append((sha.strip(), subject))
    return named, unnamed


def _checked(e, root=None):
    """The entry names a check (and, given the project's root, that check exists on main: a name alone is bookkeeping)."""
    spec = e.get("enforced_by")
    if not check_specs(spec):
        return False
    return root is None or where_check(root, spec)[0] is not None


def _theme_checked(entries, th, root=None):
    """The check that enforces a theme: a live rule, decision or principle on it that names one ('' when none)."""
    for e in entries:
        if e.get("status") in LIVE and e.get("kind") in ("rule", "decision", "principle", "lesson") and kind_key(e.get("theme")) == th and _checked(e, root):
            return e["enforced_by"]
    return ""


# ---------------------------------------------------------------- EM1: a design counts only with a check that fails
# The owner, 2026-12-02: "no entry, fix kind or owner rule counts as handled until a named test, hook or refusal exists,
# runs in the suites, and fails under a break of the thing it guards. Bookkeeping can never satisfy a gate."
# A theme (a kind of fix, a rule's theme) is in one of three states:
#   enforced  a design names a check (`design_check`) proved to fail under its break (`design_proved`: the commit it ran
#             on), and that check still exists on main or on the design step's branch, read from git at each gate
#   pending   a design names a step and no check yet: the step is live, or the design is under 24 h old; not handled
#   open      nothing, or a design on a stalled, complete or unknown step whose check never appeared in 24 h
# The launch, land and Stop gates refuse an open theme; resume counts open entries by theme.
# measured: 2026-12-04, a step session's wall time runs p50 0.7 h, p90 2.4 h (106 part sessions, usage ledger): a
# design whose check has not appeared in 24 h was not being written
DESIGN_GRACE_H = 24
DONE_STATUSES = ("complete", "done", "closed", "landed", "answered")


def _ts(v):
    from datetime import datetime, timezone
    try:
        return datetime.strptime(str(v or "").strip()[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
    except ValueError:
        return None


def step_phase(step, now):
    """'live' | 'stalled' | 'complete' | 'missing' of the step a design names. `step`: {complete, active_at (its own last
    activity: a checkpoint, a commit on its branch, its start; never a board stamp someone else wrote), branch}."""
    if not step:
        return "missing"
    if step.get("complete"):
        return "complete"
    t = _ts(step.get("active_at"))
    if t is None or now - t > DESIGN_GRACE_H * 3600:
        return "stalled"
    return "live"


def _git(root, *args):
    import subprocess
    try:
        r = subprocess.run(["git", "-C", root] + list(args), capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


def is_git(root):
    return bool(root) and _git(root, "rev-parse", "--verify", "-q", "HEAD") is not None


def check_refs(root, branch=""):
    """The git refs a check may live on: the trunk (origin/main, else main or master), then the design step's branch."""
    out = []
    for b in ("main", "master"):
        hit = next((r for r in ("origin/" + b, b) if _git(root, "rev-parse", "--verify", "-q", r + "^{commit}")), None)
        if hit:
            out.append(hit)
            break
    br = str(branch or "").strip()
    if br and br not in ("main", "master"):
        hit = next((r for r in ("origin/" + br, br) if _git(root, "rev-parse", "--verify", "-q", r + "^{commit}")), None)
        if hit:
            out.append(hit)
    return out


def _show(root, ref, path):
    """A file's text at a git ref, or at the worktree when ref is None; None when it is not there."""
    if ref is None:
        return _read(os.path.join(root, path))
    return _git(root, "show", "%s:%s" % (ref, path))


def _files_at(root, ref, pat):
    if ref is None:
        return [os.path.relpath(f, root).replace(os.sep, "/") for f in _globbed(root, pat)]
    names = (_git(root, "ls-tree", "-r", "--name-only", ref) or "").splitlines()
    return [n for n in names if fnmatch.fnmatch(n, pat)]


def suite_runs(root, ref, path):
    """A test the suites run: a tests/test_*.py file (scripts/run_all_tests.py runs each), or a script it names."""
    if re.match(r"^tests/test_\w+\.py$", path):
        return True
    runner = _show(root, ref, "scripts/run_all_tests.py") or ""
    return ('"%s"' % path) in runner


def check_at(root, spec, ref):
    """'' when every check of `spec` exists at `ref` (a git ref; None: the worktree), and each test is one the suites
    run; else why not."""
    specs = check_specs(spec)
    if not specs:
        return "names no check (test:, hook:, code: or refusal:)"
    where = ref or "this checkout"
    for kind, target in specs:
        if kind == "test":
            path, _, name = target.partition("::")
            path, name = path.strip(), name.strip()
            src = _show(root, ref, path)
            if src is None:
                return "test %s is not on %s" % (path, where)
            for piece in [x for x in name.split(".") if x]:
                if not defines(src, piece, path):
                    return "%s has no %s on %s" % (path, piece, where)
            if not suite_runs(root, ref, path):
                return "%s is not run by the suites (a tests/test_*.py file, or a script scripts/run_all_tests.py names)" % path
        elif kind == "hook":
            if not any(_show(root, ref, "%s/%s" % (d, target)) is not None for d in HOOK_DIRS):
                return "hook %s is in no hooks folder on %s" % (target, where)
        else:
            pat, _, needle = target.partition("#")
            files = _files_at(root, ref, pat.strip())
            if not files:
                return "%s is not on %s" % (pat.strip(), where)
            if needle.strip() and not any(needle.strip() in (_show(root, ref, f) or "") for f in files):
                return "%s does not hold %r on %s" % (pat.strip(), needle.strip(), where)
    return ""


def where_check(root, spec, branch=""):
    """(ref, '') of the first place `spec`'s checks all exist: main, then the design step's branch (a project with no
    git: the worktree, ref ''); (None, why) when none holds them."""
    if not is_git(root):
        why = check_at(root, spec, None)
        return ("", "") if not why else (None, why)
    whys = []
    for ref in check_refs(root, branch):
        why = check_at(root, spec, ref)
        if not why:
            return ref, ""
        whys.append(why)
    return None, "; ".join(whys) or "no main branch here"


def _proof_ok(root, proved):
    p = str(proved or "").strip()
    if not p:
        return False
    if not is_git(root):
        return True
    return _git(root, "cat-file", "-e", p.split()[0] + "^{commit}") is not None


def theme_state(members, steps=None, now=None, root=None):
    """{state: enforced|pending|open, post, check, why} of a theme from its live entries (see above). `steps`: the board's
    steps by post ({complete, active_at, branch}); None: unknown, so only a design under 24 h old is pending. `root`:
    the project, whose git the check is read from (None: the record is taken as it is, for a ledger read alone)."""
    import time as _time
    now = _time.time() if now is None else now
    designs = [e for e in members if str(e.get("design") or "").strip()]
    whys = []
    for e in designs:
        if not (e.get("design_check") and e.get("design_proved")):
            continue
        if root is None:
            return {"state": "enforced", "post": e["design"], "check": e["design_check"], "why": ""}
        st = (steps.get(e["design"]) if steps is not None else None) or {}
        ref, why = where_check(root, e["design_check"], st.get("branch", ""))
        if ref is not None and _proof_ok(root, e["design_proved"]):
            return {"state": "enforced", "post": e["design"], "check": e["design_check"], "why": "", "ref": ref}
        whys.append("its check %s: %s" % (e["design_check"], why or "the commit it was proved on is gone"))
    plans = [e for e in designs if not e.get("design_check")]      # a proved design whose check is gone is no plan
    if not plans and whys:
        return {"state": "open", "post": designs[-1]["design"].strip(), "check": "", "why": "; ".join(whys)}
    if plans:
        designs = plans
        e = designs[0]
        for x in designs[1:]:                      # the latest design (the last in the ledger when none says when)
            if (_ts(x.get("design_at")) or 0) >= (_ts(e.get("design_at")) or 0):
                e = x
        post = e["design"].strip()
        phase = step_phase(steps.get(post), now) if steps is not None else "unknown"
        t = _ts(e.get("design_at"))
        young = t is not None and now - t < DESIGN_GRACE_H * 3600
        if phase == "live" or young:
            return {"state": "pending", "post": post, "check": "", "phase": phase,
                    "why": "design step %s is %s, no check yet" % (post, phase if phase != "unknown" else "under 24 h old")}
        whys.append("the design names %s (%s) and no check that fails under a break appeared in %d h" % (
            post, phase, DESIGN_GRACE_H))
        return {"state": "open", "post": post, "check": "", "phase": phase, "why": "; ".join(whys)}
    return {"state": "open", "post": "", "check": "", "why": "; ".join(whys) or "no check and no design step"}


def _rule_theme(e):
    return kind_key(e.get("theme")) or kind_key(e["summary"])


def theme_members(entries, th):
    """The ledger's live fixes and rules of one theme (what a design covers)."""
    return [e for e in entries if e.get("status") in ("active", "subsumed") and (
        e["kind"] == "fix" and kind_key(e.get("theme")) == th or e["kind"] == "rule" and _rule_theme(e) == th)]


def fix_kinds(memory_dir, kit_root=None, threshold=FIX_RAISE, steps=None, now=None, root=None):
    """[{kind, count, ids, sources, raised, design, state, why}] per kind of fix: `count` the fixes no valid design covers
    (a fix whose design is enforced or pending is covered; an open design covers nothing), `raised` when it reaches
    `threshold`. Most first."""
    entries = load_entries(memory_dir, kit_root=kit_root)
    by = {}
    for e in entries:
        if e.get("kind") != "fix" or e.get("status") != "active":
            continue
        th = kind_key(e.get("theme"))
        by.setdefault(th, {"kind": th, "count": 0, "total": 0, "ids": [], "sources": [], "design": "", "_m": []})["_m"].append(e)
    for th, d in by.items():
        st = theme_state(theme_members(entries, th), steps=steps, now=now, root=root)
        d.update(state=st["state"], why=st["why"], design=st.get("post") or "", check=st.get("check") or "")
        for e in d.pop("_m"):
            d["total"] += 1
            if e.get("design") and st["state"] != "open":
                continue
            d["count"] += 1
            d["ids"].append(e["id"])
            d["sources"].append(e.get("source") or e["id"])
    out = sorted(by.values(), key=lambda d: (-d["count"], d["kind"]))
    for d in out:
        d["raised"] = d["count"] >= threshold
    return out


def owner_rules(memory_dir, kit_root=None, steps=None, now=None, root=None):
    """[{theme, count, ids, quotes, check, design, state, raised, plan}] the owner's rules (kind rule, his words in
    `quote`), grouped by theme (a rule with none is its own theme). `check`: what enforces the theme, if anything (given
    `root`, a check that exists on main). `design`: a design step that is enforced or pending (an open one is no
    design). `plan` (said once, nothing enforces it): plan its check now; `raised` (said `RULE_RAISE` times or more,
    nothing enforces it): the orchestrator's resume says so first."""
    entries = load_entries(memory_dir, kit_root=kit_root)
    by = {}
    for e in entries:
        if e.get("kind") != "rule" or e.get("status") not in ("active", "subsumed") or not str(e.get("quote") or "").strip():
            continue
        th = _rule_theme(e)
        d = by.setdefault(th, {"theme": th, "count": 0, "ids": [], "quotes": [], "check": "", "design": "", "summary": e["summary"]})
        d["count"] += said_count(e)
        d["ids"].append(e["id"])
        d["quotes"].append(_flat(e["quote"].splitlines()[0]))
        d["check"] = d["check"] or (e["enforced_by"] if _checked(e, root) else "")
    out = []
    for th, d in by.items():
        d["check"] = d["check"] or _theme_checked(entries, th, root)
        st = theme_state(theme_members(entries, th), steps=steps, now=now, root=root)
        d["state"] = "enforced" if d["check"] else st["state"]
        d["why"] = st["why"]
        d["design"] = st.get("post") if st["state"] != "open" else ""
        open_ = d["state"] == "open"
        d["raised"] = open_ and d["count"] >= RULE_RAISE
        d["plan"] = open_ and d["count"] < RULE_RAISE
        out.append(d)
    return sorted(out, key=lambda d: (-d["count"], d["theme"]))


def decisions(memory_dir, kit_root=None):
    """[entry] the owner's live decisions, each with `check` (what enforces it, '' when nothing does) and `files`."""
    out = []
    for e in load_entries(memory_dir, kit_root=kit_root):
        if e.get("kind") != "decision" or e.get("status") != "active":
            continue
        files = [s.split(":", 1)[1].strip() for g in scope_groups(e.get("scope")) for s in g if s.lower().startswith("files:")]
        out.append(dict(e, check=e["enforced_by"] if _checked(e) else "", files=files))
    return out


def decisions_for_files(memory_dir, paths, kit_root=None):
    """The live decisions whose `files:` scope covers one of `paths` (what a step that changed them must not break)."""
    return [d for d in decisions(memory_dir, kit_root=kit_root)
            if d["files"] and any(fnmatch.fnmatch(f, g) or fnmatch.fnmatch(os.path.basename(f), g) for g in d["files"] for f in paths)]


def mark_designed(memory_dir, theme, post, check="", breaks="", proved="", at=None):
    """A design step is planned for a kind (or a check step for a rule): its fixes and rules name it, with when
    (`design_at`) and, once proved, the check that fails under its break (`design_check`, `design_breaks`,
    `design_proved`: the commit it ran on). It replaces an unproved design of the theme; a proved one stays. Whether
    the design counts is `theme_state`'s to say, never this record's: `kit.py ledger design` proves the check first."""
    th = kind_key(theme)
    if not th or not str(post or "").strip():
        return {"error": "design needs the kind (or the rule's theme) and the post of the step planned for it"}
    if bool(check) != bool(proved):
        return {"error": "a design's check is recorded with its proof (the commit it failed under its break on): "
                         "`kit.py ledger design` runs it"}
    with _locked(memory_dir):
        entries = load_entries(memory_dir)
        mine = [e for e in entries if is_own(e, memory_dir) and e.get("_file")]
        hit = []
        for e in theme_members(mine, th):
            if e.get("design_proved") and not proved:
                continue
            e["design"] = str(post).strip()
            e["design_at"] = at or _now_iso()
            e["design_check"], e["design_breaks"], e["design_proved"] = str(check or ""), str(breaks or ""), str(proved or "")
            hit.append(e["id"])
        if not hit:
            return {"error": "no open fix or rule of kind %r (`kit.py ledger kinds`)" % th}
        save_entries(memory_dir, mine)
        return {"ok": True, "theme": th, "post": str(post).strip(), "ids": hit, "check": check, "proved": proved}


def open_counts(memory_dir, kit_root=None, steps=None, now=None, root=None):
    """EM1: [(theme, open entries, state)] of the live entries with no check (resume counts them by theme): an entry
    whose theme a proved design enforces is not open. Most first; a theme-less entry counts under '(no theme)'."""
    entries = load_entries(memory_dir, kit_root=kit_root)
    by, states = {}, {}
    for e in entries:
        if e.get("status") != "active" or e.get("kind") == "principle" or check_specs(e.get("enforced_by")):
            continue
        th = (_rule_theme(e) if e["kind"] == "rule" else kind_key(e.get("theme"))) or "(no theme)"
        if th not in states:
            states[th] = theme_state(theme_members(entries, th), steps=steps, now=now, root=root) if th != "(no theme)" \
                else {"state": "open", "why": ""}
        if states[th]["state"] == "enforced":
            continue
        by[th] = by.get(th, 0) + 1
    return sorted(((th, n, states[th]) for th, n in by.items()), key=lambda x: (-x[1], x[0]))


def open_lines(memory_dir, kit_root=None, steps=None, now=None, root=None, top=8):
    """The resume's lines: how many entries are open, by theme."""
    rows = open_counts(memory_dir, kit_root=kit_root, steps=steps, now=now, root=root)
    if not rows:
        return []
    total = sum(n for _, n, _ in rows)
    out = ["## Memory: %d entries open (no check that runs and fails under a break), by theme" % total]
    for th, n, st in rows[:top]:
        note = "pending: %s" % st["why"] if st["state"] == "pending" else (st.get("why") or "")
        out.append("- %s: %d%s" % (th, n, (" (%s)" % note[:160]) if note and th != "(no theme)" else ""))
    if len(rows) > top:
        out.append("- %d more theme(s): %d entries" % (len(rows) - top, sum(n for _, n, _ in rows[top:])))
    return out


def design_task(kind):
    """The task of the design step for a kind raised by `fix_kinds` (`kit.py ledger design`)."""
    return ("Fixed %d times, the same kind of bug: %s (%s). A fourth patch is refused: find what all of them share, and "
            "make the change that makes this kind impossible (a check that fails on it: a test, a hook, a refusal), then "
            "record it: `kit.py ledger observe --kind rule --theme \"%s\" --enforced-by <check> ...`."
            % (kind["count"], kind["kind"], ", ".join(kind["sources"]), kind["kind"]))


def alarm_lines(memory_dir, kit_root=None, steps=None, now=None, root=None):
    """(first, then) for the orchestrator's resume: `first` the owner's rules said twice that nothing enforces and the
    kinds of fixes that reached three, said before anything else; `then` his rules said once with no check yet, and his
    decisions with none (one line each). Empty lists when the ledger has nothing to say."""
    first, then = [], []
    for r in owner_rules(memory_dir, kit_root=kit_root, steps=steps, now=now, root=root):
        if r["raised"]:
            first.append("- The owner said it %d times and nothing enforces it: \"%s\" (%s). Plan a step that makes it a check "
                         "(a hook, a refusal, a test), never another memory line; then `kit.py ledger design \"%s\" --post <step>`."
                         % (r["count"], min(r["quotes"], key=len)[:140], ", ".join(r["ids"]), r["theme"]))
        elif r["plan"]:
            then.append("- His rule, said once, has no check yet: \"%s\" (%s): plan its check now (`kit.py ledger design \"%s\" --post <step>`)."
                        % (r["quotes"][-1][:140], r["ids"][0], r["theme"]))
    for k in fix_kinds(memory_dir, kit_root=kit_root, steps=steps, now=now, root=root):
        if k["raised"]:
            first.append("- Fixed %d times, one kind of bug: %s (%s): plan a design step, not a fourth patch: `kit.py ledger design \"%s\" --post <step>` (D6: the step whose work it is)."
                         % (k["count"], k["kind"], ", ".join(k["sources"])[:200], k["kind"]))
    for d in decisions(memory_dir, kit_root=kit_root):
        if not d["check"] and not d.get("design"):
            then.append("- His decision %s has no check: %s: give it one (`--enforced-by test:...|hook:...|refusal:...`)." % (d["id"], d["summary"][:140]))
    return first, then


DESIGN_CMD = ("python3 -I .kit/kit.py ledger design \"%s\" --post <step> --check test:<file>[::Class.test] "
              "--breaks \"<a command that breaks what it guards>\" (no --check: only a live step, and for 24 h)")


def _why(d):
    w = str(d.get("why") or "")
    return " (%s)" % w[:200] if w and w != "no check and no design step" else ""


def open_items(memory_dir, kit_root=None, steps=None, now=None, root=None):
    """CL72 (the owner, 2026-11-27: "Why do you skip stuff? It's not the first time."): the items of resume's "First:
    what keeps coming back" that no design step covers yet, each with the command that records one. `kit.py launch`
    and `kit.py land` refuse while this list is not empty: a section of text was skipped, a gate is not. EM1: a design
    covers its theme only while `theme_state` calls it enforced or pending; the Stop gate (`queue --gate`) reads it too.
    -> [{"kind": "rule"|"fix", "theme", "ids", "what", "command"}]."""
    out = []
    for r in owner_rules(memory_dir, kit_root=kit_root, steps=steps, now=now, root=root):
        if r["raised"]:
            out.append({"kind": "rule", "theme": r["theme"], "ids": r["ids"],
                        "what": "the owner said it %d times and nothing enforces it: \"%s\"%s" % (
                            r["count"], min(r["quotes"], key=len)[:140], _why(r)),
                        "command": DESIGN_CMD % r["theme"]})
    for k in fix_kinds(memory_dir, kit_root=kit_root, steps=steps, now=now, root=root):
        if k["raised"]:
            out.append({"kind": "fix", "theme": k["kind"], "ids": k["ids"],
                        "what": "fixed %d times, one kind of bug: %s%s" % (k["count"], k["kind"], _why(k)),
                        "command": DESIGN_CMD % k["kind"]})
    return out


# ---------------------------------------------------------------- SW3: memory that names what a part fixed
# The owner, 2026-12-04: "Memory that names something a part already fixed is noise that steers sessions wrong." The
# sweep reads the live ledger and its archive, the lessons, the rules the hooks and guides print and the workflow file:
#   closed    a live observation, rule or fix whose check passes (the problem is fixed in code) goes to the archive,
#             stamped with the commit that brought its check. A theme's one checked entry stays (EM2: it holds the
#             theme, a refusal of that kind is its check working); decisions, principles and lessons are the design.
#   dead      an entry or printed rule names a file, function, `kit.py` command or config key that no longer exists
#   unchecked a live entry with no check
#   back      an archived (closed) entry whose check fails again
# It never runs a test (the stop hook calls it: zero model tokens, seconds): a test's result is the last run's
# (.kit/run/memory-checks.json, `kit.py lessons check` writes it). `sweep_report` prints only what changed.
SWEEP_STATE = os.path.join(".kit", "run", "memory-sweep.json")
CLOSE_KINDS = ("observation", "rule", "fix")
REF_EXT = ("py", "md", "js", "json", "html", "sh", "txt", "yml", "yaml", "toml", "css", "jsonl")
_PATH_RX = re.compile(r"(?<![\w/.~$<{-])((?:\.?[A-Za-z0-9_][\w.-]*/)+[\w.-]+\.(?:%s))(?![\w/-])" % "|".join(REF_EXT))
_ANCHOR_RX = re.compile(r"((?:\.?[\w.-]+/)*[\w.-]+\.(?:py|js))::([A-Za-z_][\w.]*)")
_CMD_RX = re.compile(r"(?:^|[\s(/`])kit\.py[ \t]+([a-z][a-z0-9_-]*)")
_FUNC_RX = re.compile(r"^([A-Za-z_][\w]*_[\w]*)\(\)$")
_PROSE = frozenset("and or is the to in on of from with itself script file reads writes runs does did has had was "
                   "itself's then as at by for if it its not now so this that".split())
_KEY_RX = re.compile(r"^kit\.([a-z_]+(?:\.[a-z_]+)+)$")
_SKIP_SPAN = re.compile(r"[<>{}*?$…\[\]]|\.\.\.")
_RUNTIME_DIRS = (".kit/run/", ".kit/attached/", ".kit/board_data/", "run/", "/tmp/", "docs/prompts/", ".kit/up/")


def _ls_files(root):
    import subprocess
    try:
        # signal: the call's own exit decides; the timeout only stops a `git ls-files` that hangs
        r = subprocess.run(["git", "-C", root, "ls-files", "-co", "--exclude-standard"], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        r = None
    files = set((r.stdout if r is not None and r.returncode == 0 else "").split("\n")) - {""}
    if not files:
        for d, subs, fs in os.walk(root):
            subs[:] = [x for x in subs if x not in (".git", "node_modules", "__pycache__")]
            files.update(os.path.relpath(os.path.join(d, f), root).replace(os.sep, "/") for f in fs)
    return files


def ref_index(root):
    """What exists in this checkout, read once a sweep: files, the kit.py subcommands, the functions and classes the
    code defines, the config keys the code reads."""
    files = _ls_files(root)
    kit_src = next((p for p in ("scripts/kit.py", ".kit/kit.py") if p in files or os.path.isfile(os.path.join(root, p))), "")
    ksrc = (_read(os.path.join(root, kit_src)) or "") if kit_src else ""
    if kit_src:  # P3.4: kit.py's commands live in its kitcore pieces (kitpy_*.py) and the modules made from them (cli.py)
        kdir = os.path.join(root, "kit" if kit_src.startswith("scripts/") else ".kit", "kitcore")
        if os.path.isdir(kdir):
            m = re.search(r"^FROM_PIECES = \{([^}]*)\}", ksrc, re.M)     # P3.4b: the pieces made real modules
            mods = {v + ".py" for v in re.findall(r":\s*\"(\w+)\"", m.group(1))} if m else {"cli.py"}
            for f in sorted(os.listdir(kdir)):
                if (f.startswith("kitpy_") and f.endswith(".py")) or f in mods:
                    ksrc += "\n" + (_read(os.path.join(kdir, f)) or "")
    cmds = set(re.findall(r"add_parser\(\s*[\"']([a-z][a-z0-9_-]*)[\"']", ksrc))
    # a command handed on before the parser (`usage`, CN1's `batch`): `argv[0] == "x"`, as kit.parser_commands_src reads it
    cmds |= set(re.findall(r"argv\[0\]\s*==\s*[\"']([a-z][a-z0-9_-]*)[\"']", ksrc))
    names, quoted, named = set(), set(), set()
    for f in files:
        if not f.endswith((".py", ".js")) or "/vendor/" in f or f.startswith(("node_modules/", ".git/")):
            continue
        src = _read(os.path.join(root, f)) or ""
        names.update(re.findall(r"(?m)^\s*(?:async\s+)?(?:def|class|function)\s+([A-Za-z_]\w*)", src))
        names.update(re.findall(r"(?m)^\s*(?:const|let|var)?\s*([A-Za-z_]\w*)\s*=", src))
        quoted.update(re.findall(r"[\"']([a-z_][a-z0-9_]*)[\"']", src))
        named.update(x.rsplit("/", 1)[-1] for x in re.findall(r"[\"']([\w./-]+\.(?:%s))[\"']" % "|".join(REF_EXT), src))
    for f in files:
        if f.endswith(".json") and ("config" in f or f.startswith(".kit/")):
            quoted.update(re.findall(r"\"([a-z_][a-z0-9_]*)\"\s*:", _read(os.path.join(root, f)) or ""))
    return {"root": root, "files": files, "cmds": cmds, "names": names, "quoted": quoted, "kit_repo": is_kit_repo(root),
            "named": named}


def _file_exists(idx, path):
    p = path.lstrip("./") if path.startswith("./") else path
    if p in idx["files"] or os.path.exists(os.path.join(idx["root"], p)):
        return True
    alts = []
    if p.startswith(".kit/"):                       # an installed copy names its source in the kit's repo, and back
        rest = p[5:]
        alts += ["kit/" + rest, "kit/claude/" + rest, "kit/board/" + rest, "scripts/" + rest, "kit/hooks/" + rest]
    if p.startswith(("kit/", "scripts/")):
        alts += [".kit/" + p.split("/", 1)[1], ".kit/" + p.rsplit("/", 1)[-1]]
    if p.startswith((".claude/", ".agents/")):
        alts += ["kit/" + p.split("/", 1)[1], "kit/hooks/" + p.rsplit("/", 1)[-1]]
    if any(a in idx["files"] or os.path.exists(os.path.join(idx["root"], a)) for a in alts):
        return True
    if any(f.endswith("/" + p) for f in idx["files"]):      # a path written from a folder down (skills/board/SKILL.md)
        return True
    return p.rsplit("/", 1)[-1] in idx["named"]               # a file the code writes or reads (.kit/strings.json, board/leader.json)


def _skip_path(p):
    return p.startswith(("/", "~", "http")) or any(d in p for d in _RUNTIME_DIRS) or "example" in p.lower()


KIT_PATHS = (".kit/", "kit/", "scripts/", "tests/", ".claude/", ".agents/", ".board/", "install.py")


def dead_refs(idx, text, spans_only=False, kit_paths_only=False):
    """[(kind, name, why)]: what `text` names that this checkout no longer has. `spans_only`: read only `code spans`
    (a hook's source: its printed rules are in backticks, the rest is code). `kit_paths_only` (a guide or a hook, which
    every project gets): a path is checked only in the kit's own folders; `docs/<part>/pic.png` names the project's."""
    out, seen = [], set()
    spans = re.findall(r"`([^`\n]+)`", str(text or ""))
    bodies = spans if spans_only else spans + [re.sub(r"`[^`\n]+`", " ", str(text or ""))]

    def add(kind, name, why):
        if (kind, name) not in seen:
            seen.add((kind, name))
            out.append((kind, name, why))
    for i, body in enumerate(bodies):
        is_span = i < len(spans)
        if is_span and _SKIP_SPAN.search(body) and not _ANCHOR_RX.search(body):
            continue
        for m in _ANCHOR_RX.finditer(body):
            f, fn = m.group(1), m.group(2)
            if _skip_path(f) or not _file_exists(idx, f):
                continue
            path = next((x for x in [f, ".kit/" + f.split("/", 1)[-1], "kit/" + f.split("/", 1)[-1]] if x in idx["files"]), f)
            src = _read(os.path.join(idx["root"], path)) or ""
            last = fn.split(".")[-1]
            if src and not defines(src, last, path):
                add("function", "%s::%s" % (f, fn), "%s defines no %s" % (f, last))
        for m in _PATH_RX.finditer(body):
            p = m.group(1)
            if _skip_path(p) or not ("/" in p) or (kit_paths_only and not p.startswith(KIT_PATHS)):
                continue
            if not _file_exists(idx, p):
                add("file", p, "no file %s" % p)
        if idx["cmds"]:
            for m in _CMD_RX.finditer(" " + body):
                c = m.group(1)
                after = (" " + body)[m.end():]
                if c in _PROSE or not re.match(r"\s+--|\s+<|\s*$|[`'\"),.;:]|\s+[a-z0-9_-]+(\s|$)", after) or (
                        not is_span and not re.match(r"\s+--|\s*$|[`'\"),.;:]", after)):
                    continue                   # prose ("kit.py and install.py"): only `kit.py <sub>` or `kit.py <sub> --flag`
                if c not in idx["cmds"]:
                    add("command", "kit.py " + c, "kit.py has no command %s" % c)
        if is_span:
            s = body.strip()
            m = _FUNC_RX.match(s)
            if m and m.group(1) not in idx["names"]:
                add("function", s, "no code defines %s" % m.group(1))
            m = _KEY_RX.match(s)
            if m:
                gone = [seg for seg in m.group(1).split(".") if seg not in idx["quoted"]]
                if gone:
                    add("config", s, "no code reads the config key %s" % ".".join(gone))
    return out


def _split_entries(text):
    """[(id, line, text)] of a lessons or ledger file: one per `## ` heading (the line it starts on)."""
    out, cur = [], None
    for n, line in enumerate(str(text or "").splitlines(), 1):
        m = re.match(r"^##\s+([A-Za-z0-9][\w.-]*)", line)
        if m:
            cur = [m.group(1), n, [line]]
            out.append(cur)
        elif cur is not None:
            cur[2].append(line)
    return [(i, n, "\n".join(ls)) for i, n, ls in out]


def _without_quotes(text):
    """An entry's text without the owner's own words (a quote names what he said then, not what exists now)."""
    keep, inq = [], False
    for line in text.splitlines():
        if re.match(r"^quote\s*:", line):
            inq = True
            continue
        if inq and line.startswith(CONT):
            continue
        inq = False
        keep.append(line)
    return "\n".join(keep)


def rule_sources(root, memory_dir):
    """[(rel path, spans_only)] of what prints rules to a session: the hooks, the guides, the workflow file. In the kit's
    repo its sources; in a project its installed copies."""
    import glob as _g
    rel = lambda p: os.path.relpath(p, root).replace(os.sep, "/")       # noqa: E731
    if is_kit_repo(root):
        hooks = _g.glob(os.path.join(root, "kit", "hooks", "*.py"))
        guides = (_g.glob(os.path.join(root, "kit", "templates", "*.md"))
                  + _g.glob(os.path.join(root, "kit", "*.template.md")) + _g.glob(os.path.join(root, "kit", "*", "*.template.md"))
                  + _g.glob(os.path.join(root, "kit", "skills", "*", "SKILL.md")) + _g.glob(os.path.join(root, "kit", "claude", "SKILL.*.md")))
    else:
        hooks = _g.glob(os.path.join(root, ".kit", "hooks", "*.py"))
        guides = (_g.glob(os.path.join(root, ".kit", "*.md")) + _g.glob(os.path.join(root, ".claude", "skills", "*", "SKILL.md"))
                  + _g.glob(os.path.join(root, ".agents", "skills", "*", "SKILL.md")))
        guides = [g for g in guides if os.path.basename(g) not in ("BOARD.md", "lessons.md", "ledger.md")]
    out = [(rel(p), True) for p in sorted(hooks) if not os.path.basename(p).startswith("test_")]
    out += [(rel(p), False) for p in sorted(set(guides))]
    wf = os.path.join(memory_dir, "workflow.md")
    if os.path.isfile(wf):
        out.append((rel(wf), False))
    return out


def lesson_paths(root, memory_dir):
    """The files holding lessons the project ledger does not: the kit's ledger layer, the old-format lesson files."""
    kit = kit_ledger_path(root)
    return ([kit] if kit else []) + legacy_lesson_paths(root, memory_dir)


def fixing_commit(root, spec):
    """The commit that brought an entry's check: the oldest that added its test's name, its code's words or its hook."""
    import subprocess
    for kind, target in check_specs(spec):
        if kind == "hook":
            paths, needle = [p for d in HOOK_DIRS for p in [d + "/" + target] if os.path.isfile(os.path.join(root, p))][:1], ""
        elif kind in ("code", "refusal"):
            pat, _, needle = target.partition("#")
            paths = [os.path.relpath(p, root) for p in _globbed(root, pat.strip())][:3]
        else:
            path, _, name = target.partition("::")
            paths, needle = [path.strip()], ("def " + name.split(".")[-1].strip()) if name.strip() else ""
        if not paths:
            continue
        args = ["git", "-C", root, "log", "--format=%h %ad", "--date=short", "--reverse"]
        args += (["-S", needle.strip()] if needle.strip() else ["--diff-filter=A"]) + ["--"] + paths
        try:
            # signal: the call's own exit decides; the timeout only stops a git command that hangs
            r = subprocess.run(args, capture_output=True, text=True, timeout=20)
        except (OSError, subprocess.SubprocessError):
            continue
        first = (r.stdout or "").strip().splitlines()[:1]
        if r.returncode == 0 and first:
            return "%s (%s:%s)" % (first[0], kind, target)
    return ""


def _holders(entries):
    """EM2: per theme, the first live entry naming a check (it stays: the theme's one check)."""
    out = {}
    for e in entries:
        if e.get("status") in LIVE and check_specs(e.get("enforced_by")):
            k = kind_key(e.get("theme"))
            if k:
                out.setdefault(k, e["id"])
    return out


def _archive_add(memory_dir, rows):
    p = archive_path(memory_dir)
    have = load_archive(memory_dir)
    ids = {r["id"] for r in rows}
    arch = [e for e in have if e["id"] not in ids] + rows
    os.makedirs(os.path.dirname(p), exist_ok=True)
    text = render_ledger(arch).replace("# Memory Ledger", "# Memory archive (replaced entries, each with its successor)", 1)
    fd, tmp = tempfile.mkstemp(prefix=".archive-", dir=os.path.dirname(p))
    with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)
    os.replace(tmp, p)


def sweep(memory_dir, root, close=True, cache=None, now=None):
    """SW3: {closed, dead, unchecked, back}: see the section's head. `close`: move the closed rows (else only say them).
    Never runs a test: a test's status is the last run's (the cache), a code, hook or refusal check is read now."""
    cache = cache if cache is not None else read_checks_cache(root)
    idx = ref_index(root)
    res = {"closed": [], "dead": [], "unchecked": [], "back": []}
    with _locked(memory_dir):
        entries = load_entries(memory_dir)
        holders = _holders(entries)
        keep, closing = [], []
        for e in entries:
            if e.get("status") != "active" or e.get("kind") not in CHECKED_KINDS:
                keep.append(e)
                continue
            r = check_entry(root, e, run=False, cache=cache)
            if r["status"] == "unchecked":
                res["unchecked"].append({"id": e["id"], "where": rel_of(root, e), "since": r["since"], "summary": e["summary"]})
            ok = r["status"] == "ok" and not r.get("not_run")
            if ok and e["kind"] in CLOSE_KINDS and holders.get(kind_key(e.get("theme"))) != e["id"]:
                by = fixing_commit(root, e.get("enforced_by")) or ("its check %s" % e.get("enforced_by"))
                closing.append(dict(e, status="closed", closed_by=by, closed_at=(now or _now_iso())[:10]))
                res["closed"].append({"id": e["id"], "by": by, "summary": e["summary"]})
                continue
            keep.append(e)
        if closing and close:
            _archive_add(memory_dir, closing)
            save_entries(memory_dir, keep)
    for e in load_archive(memory_dir):
        if e.get("status") != "closed" or not check_specs(e.get("enforced_by")):
            continue
        r = check_entry(root, e, run=False, cache=cache)
        if r["status"] == "fail":
            res["back"].append({"id": e["id"], "why": r["why"], "summary": e["summary"]})
    res["failing"] = []
    for e in entries:
        if e.get("status") in LIVE and e.get("kind") in CHECKED_KINDS:
            r = check_entry(root, e, run=False, cache=cache)
            if r["status"] == "fail":
                res["failing"].append({"id": e["id"], "where": rel_of(root, e), "why": r["why"]})
    for path in lesson_paths(root, memory_dir):
        rel = os.path.relpath(path, root).replace(os.sep, "/")
        if rel in KIT_SHIPPED and not idx["kit_repo"]:
            continue
        for eid, line, body in _split_entries(_read(path) or ""):
            m = re.search(r"(?mi)^(?:check|enforced_by)\s*:\s*(.+?)\s*$", body)
            ent = {"id": eid, "check": m.group(1) if m else "", "_file": rel}
            r = check_entry(root, ent, run=False, cache=cache)
            if r["status"] == "unchecked":
                res["unchecked"].append({"id": eid, "where": "%s:%d" % (rel, line), "since": r["since"], "summary": ""})
            elif r["status"] == "fail":
                res["failing"].append({"id": eid, "where": "%s:%d" % (rel, line), "why": r["why"]})
    dead = res["dead"]
    for path in ledger_files(memory_dir) + [archive_path(memory_dir)] + lesson_paths(root, memory_dir):
        text = _read(path)
        if text is None:
            continue
        rel = os.path.relpath(path, root).replace(os.sep, "/")
        if rel in KIT_SHIPPED and not idx["kit_repo"]:
            continue                           # the kit's lessons name the kit's repo: checked there
        archived = path == archive_path(memory_dir)
        for eid, line, body in _split_entries(text):
            if archived and not re.search(r"^##[^\n]*\(\w+, closed\)", body):
                continue                       # replaced rows are history; a closed one still claims its fix
            for kind, name, why in dead_refs(idx, _without_quotes(body)):
                dead.append({"where": "%s:%d" % (rel, line), "id": eid, "kind": kind, "name": name, "why": why})
    for rel, spans_only in rule_sources(root, memory_dir):
        text = _read(os.path.join(root, rel)) or ""
        for kind, name, why in dead_refs(idx, text, spans_only=spans_only, kit_paths_only=not rel.endswith("workflow.md")):
            n = next((i for i, l in enumerate(text.splitlines(), 1) if name.split("::")[-1] in l or name in l), 0)
            dead.append({"where": "%s:%d" % (rel, n), "id": rel, "kind": kind, "name": name, "why": why})
    return res


def rel_of(root, e):
    src = str(e.get("_file") or "")
    return os.path.relpath(src, root).replace(os.sep, "/") if os.path.isabs(src) else src


def sweep_lines(res):
    """Every line of a sweep (the `lessons check` report)."""
    out = ["CLOSED: %s (fixed in code: %s): %s" % (c["id"], c["by"], _flat(c["summary"])[:120]) for c in res["closed"]]
    out += ["COME BACK: %s (archived as fixed, its check fails again: %s): %s" % (b["id"], b["why"], _flat(b["summary"])[:100])
            for b in res["back"]]
    out += ["%s: %s (%s): %s" % ("DEAD CHECK" if re.search(r"no longer|any more|is in no", f["why"]) else "CHECK FAILS",
                                  f["id"], f["where"], f["why"]) for f in res.get("failing", [])]
    out += ["DEAD NAME: %s (%s) names %s %s: %s" % (d["where"], d["id"], d["kind"], d["name"], d["why"]) for d in res["dead"]]
    out += ["UNCHECKED: %s (%s) since %s: nothing runs it" % (u["id"], u["where"], u["since"]) for u in res["unchecked"]]
    return out


def _sweep_key(line):
    return re.sub(r":\d+ \(", " (", line)          # a line number moving is not a change


def sweep_report(root, res):
    """SW3: only what changed since the last sweep (its lines are kept in .kit/run/memory-sweep.json): each line once;
    a dead name fixed and broken again is said again."""
    p = os.path.join(root, SWEEP_STATE)
    try:
        with open(p, encoding="utf-8") as fh:
            seen = set(json.load(fh).get("seen") or [])
    except (OSError, ValueError):
        seen = set()
    lines = sweep_lines(res)
    keys = [_sweep_key(l) for l in lines]
    new = [l for l, k in zip(lines, keys) if k not in seen]
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            json.dump({"at": _now_iso(), "seen": sorted(set(keys))}, fh, indent=1)
    except OSError:
        pass
    return new


# ---------------------------------------------------------------- EM3: clustering, now at every landing (P4.1)
# Each new live entry is filed under a theme (its own, else the theme whose name and rows share its words, else none: a
# one-off). The log is `<memory>/routing.jsonl`: union-merged in git (the memory's own .gitattributes, written with it),
# out of the redo log's folder. kitcore/distil.py reads it for steps 2-4 of the flow.
ROUTE_LOG = "routing.jsonl"
ROUTE_KINDS = ("observation", "rule", "fix", "lesson")   # decisions, principles and fields are design, not problems


def routing_log_path(memory_dir):
    return os.path.join(memory_dir, ROUTE_LOG)


def read_routing(memory_dir):
    """The routing log's rows, oldest first (a union merge may interleave two sessions' lines: sorted by `at`)."""
    out = []
    try:
        with open(routing_log_path(memory_dir), encoding="utf-8") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict) and r.get("kind") in ("cluster", "route"):
                    out.append(r)
    except OSError:
        pass
    return sorted(out, key=lambda r: str(r.get("at") or ""))


def _append_routing(memory_dir, row):
    p = routing_log_path(memory_dir)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    ga, line = os.path.join(memory_dir, ".gitattributes"), "%s merge=union" % ROUTE_LOG
    try:                                     # two branches appending merge by keeping both sides' rows
        have = open(ga, encoding="utf-8").read() if os.path.isfile(ga) else ""
        if line not in have.splitlines():
            with open(ga, "a", encoding="utf-8", newline="\n") as fh:
                fh.write(("" if not have or have.endswith("\n") else "\n") + line + "\n")
    except OSError:
        pass
    with open(p, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n")
    return p


def _own_entries(memory_dir):
    """This project's ledger rows (never the kit-global one) and its archive."""
    return [e for e in load_entries(memory_dir) if is_own(e, memory_dir)], load_archive(memory_dir)


def _entry_own_theme(e):
    return _rule_theme(e) if e.get("kind") == "rule" else kind_key(e.get("theme"))


def _theme_index(entries):
    """{theme: {"name": words of its name, "rows": words of its rows, "ids": [ids]}} of every themed entry given."""
    idx = {}
    for e in entries:
        th = kind_key(e.get("theme")) or (_rule_theme(e) if e.get("kind") == "rule" and e.get("theme") else "")
        if not th:
            continue
        d = idx.setdefault(th, {"name": _keywords(th.replace("-", " ")) | {_stem(w) for w in _keywords(th)},
                                "rows": set(), "ids": []})
        d["rows"] |= {_stem(w) for w in _keywords("%s %s" % (e.get("summary"), e.get("quote")))}
        d["ids"].append(e["id"])
    return idx


def entry_theme(e, index):
    """(theme, how) of an entry: its own theme ('own'); else the theme whose name it shares a word with and whose rows
    share at least two more ('matched'); else ('', 'one-off')."""
    th = _entry_own_theme(e)
    if th and (e.get("theme") or e.get("kind") != "rule"):
        return th, "own"
    words = {_stem(w) for w in _keywords("%s %s" % (e.get("summary"), e.get("quote")))}
    best, score = "", 0
    for name, d in sorted(index.items()):
        named = len(words & d["name"])
        sc = 2 * named + len(words & d["rows"])
        if named >= 1 and sc >= 4 and sc > score:
            best, score = name, sc
    if best:
        return best, "matched"
    return (th, "own") if th else ("", "one-off")


def _theme_live_members(entries, th, filed=None):
    """The live entries of one theme (its own, or filed under it by the clustering)."""
    filed = filed or {}
    return [e for e in entries if e.get("status") in ("active", "subsumed") and e.get("kind") in ROUTE_KINDS and (
        _entry_own_theme(e) == th or filed.get(e["id"]) == th)]


def _filed_map(rows):
    out = {}
    for r in rows:
        if r.get("kind") == "cluster":
            out.update(r.get("filed") or {})
    return out


def _theme_state3(members, now=None, steps=None, root=None):
    """EM1's state of a theme, where a live entry of it that names its own check (EM2: one live entry and its check per
    theme) also counts as enforced."""
    named = next((e for e in members if e.get("status") == "active" and check_specs(e.get("enforced_by"))), None)
    if named is not None:
        return {"state": "enforced", "post": named.get("design") or "", "check": named["enforced_by"], "why": ""}
    return theme_state(members, steps=steps, now=now, root=root)


def _theme_open(members, now=None, steps=None, root=None):
    return _theme_state3(members, steps=steps, now=now, root=root)["state"] == "open"


def cluster(memory_dir, now=None):
    """EM3 layer 1, at every landing (P4.1, `distil.run`): file each live entry the log has not seen under a theme, and
    write one log row naming the new ones, the repeats among them and the owner's rules with no check. The first run is
    a baseline: every entry is filed. -> {wrote, filed, repeats, owner_rules}. No model call, no test run, no git."""
    import time as _time
    now = _time.time() if now is None else now
    with _locked(memory_dir):
        rows = read_routing(memory_dir)
        filed = _filed_map(rows)
        entries, arch = _own_entries(memory_dir)
        live = [e for e in entries if e.get("status") == "active" and e.get("kind") in ROUTE_KINDS]
        new = [e for e in live if e["id"] not in filed]
        baseline = not rows                      # the very first clustering of this memory (even an empty one)
        if not new and not baseline:
            return {"wrote": False, "filed": {}, "repeats": [], "owner_rules": []}
        known = [e for e in entries + arch if e["id"] not in {x["id"] for x in new}]
        index = _theme_index(known + new)
        got = {}
        for e in new:
            got[e["id"]] = entry_theme(e, index)[0]
        allf = dict(filed, **got)
        repeats, rules = [], []
        for e in new:
            th = got[e["id"]]
            mem = _theme_live_members(entries, th, allf) if th else [e]
            if e.get("kind") == "rule" and str(e.get("quote") or "").strip() and not check_specs(e.get("enforced_by")) \
                    and _theme_open(mem, now=now):
                rules.append(e["id"])
                continue
            if not th or not _theme_open(mem, now=now):
                continue
            others = [x for x in index.get(th, {}).get("ids", []) if x != e["id"]] + \
                [i for i, t in allf.items() if t == th and i != e["id"]]
            if others:
                repeats.append(e["id"])
        row = {"at": datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "kind": "cluster",
               "filed": got, "repeats": repeats, "owner_rules": rules}
        if baseline:
            row["baseline"] = True
        _append_routing(memory_dir, row)
        return {"wrote": True, "filed": got, "repeats": repeats, "owner_rules": rules}






if __name__ == "__main__":       # EM1: `ledger.py run-check <spec>`, the command `kit.py ledger design` proves under a break
    import sys as _sys
    if len(_sys.argv) == 3 and _sys.argv[1] == "run-check":
        _specs = check_specs(_sys.argv[2])
        _bad = [run_check(os.getcwd(), k, t, run=True) for k, t in _specs]
        _bad = [r["why"] for r in _bad if r["status"] != "ok"]
        print("\n".join(_bad) or "ok: %s" % _sys.argv[2])
        _sys.exit(1 if _bad or not _specs else 0)
    print("usage: ledger.py run-check <test:...|hook:...|code:...|refusal:...>", file=_sys.stderr)
    _sys.exit(2)
