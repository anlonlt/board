"""kitcore.library: SL1, the script library: each kit command that replaces a script or a run of commands sessions kept
redoing by hand, seeded at install from the usage rows and the project's own scripts, grown from transcripts, refined
in place by the part that needs it; and `kit.py look`, the first such command (grep then sed, in one call)."""
import fnmatch
import json
import os
import re
from datetime import datetime, timezone

from kitcore import board_store as _board_store

# the built-in store tool's name, as scripts/usage.py bash_key keys its calls: board_store holds it (lint B4, R25)
_STORE = _board_store.FORM_TOOLS["artifactdata"]["read"]

# The library: one row per kit command, what it replaces and the code that holds it (`where`: a part that needs the
# command changed edits it there, as the carte names a module; a test keeps every `where` real).
#   seqs:    the usage rows' command keys (scripts/usage.py bash_key) whose runs it replaces: a run made only of them
#   scripts: the files a throwaway script writes (normalised by script_sig) that it replaces
LIBRARY = [
    {"command": "kit.py look <pattern> [path...] [--around N] [--def]",
     "what": "each hit with the lines around it (or its whole def): one call, never grep then sed",
     "seqs": [("sh:grep", "sh:sed", "sh:rg", "sh:nl")], "scripts": [],
     "where": "kit/kitcore/library.py#def look("},
    {"command": "kit.py audit <post> --fill --change P --helper P [--rest out] --test T [--save]",
     "what": "the Stage 1 audit classed and its tests written in one call (P: path:line, path, glob or dir/)",
     "seqs": [], "scripts": [".kit/run/form/*.audit.md"],
     "where": "kit/kitcore/goal_audit.py#def fill("},
    {"command": "kit.py artifact read | post <id>",
     "what": "the Artifact board's read and write; the store call itself is an MCP tool no script can make",
     "seqs": [(_STORE + " get", _STORE + " batch", "kit.py artifact")], "scripts": [],
     "where": "kit/kitcore/artifact.py#def read_calls(", "retired": "the board moved to git on 2026-12-05: no session since"},
]
LIBRARY_REL = os.path.join(".kit", "run", "library.json")
# measured: M10 on the ledger (2026-11-28): a thing done three times is where a check (or a script) pays; R34 says a
# task is scripted before its third time, so a script seen in 2 earlier sessions is due in the third
SCRIPT_SESSIONS = 3
SEED_TOP = 10           # signal: the repeated runs the seed lists; usage.py show --commands gives the whole list
LOOK_AROUND = 3         # signal: lines shown each side of a hit, as `grep -C3` reads
LOOK_MAX = 400          # signal: lines printed at most; the rest is one narrower pattern away, said with its count


# ---------------------------------------------------------------- which command covers a run or a script

def covering(seq):
    """The library row whose keys make up the whole run `seq` (2 or more different keys), or None."""
    keys = set(seq)
    if len(keys) < 2:
        return None
    for row in LIBRARY:
        for s in row["seqs"]:
            if keys <= set(s):
                return row
    return None


def covering_script(sig):
    for row in LIBRARY:
        if any(fnmatch.fnmatchcase(t, pat) for pat in row["scripts"] for t in sig.split(" + ") if t):
            return row
    return None


_ROOTS = (".kit/", ".board/", "kit/", "scripts/", "tests/", "docs/", "src/")
_LIT = r"(?:'([^'\n]+)'|\"([^\"\n]+)\")"         # a string literal: its text is one of two groups


def norm_path(p):
    """A written file as the library compares it: from the project's own top folder on (a worktree's or clone's prefix
    dropped); a scratch or run file's name is `*` with its extensions kept (.kit/run/form/k1-x.audit.md ->
    .kit/run/form/*.audit.md, /tmp/a/fix.py -> /tmp/*.py)."""
    p = re.sub(r"^.*?/\.claude/worktrees/[^/]+/", "", str(p or "").strip().replace("\\", "/"))
    if not p.startswith(_ROOTS):
        for r in _ROOTS:
            i = p.find("/" + r)
            if i >= 0:
                p = p[i + 1:]
                break
    scratch = re.match(r"^(?:/tmp/|/var/tmp/)|.*/(?:tmp|scratchpad)/", p)
    if not scratch and not p.startswith(".kit/run/"):
        return p
    d, b = os.path.split(p)
    dot = b.find(".", 1)
    b = "*" + (b[dot:] if dot > 0 else "")
    return ("/tmp" if scratch else d) + "/" + b


def script_targets(code):
    """The files a piece of Python or Node writes: `open(<literal or name>, 'w'|'a')`, `<x>.write_text(`,
    `fs.writeFileSync(`; a name is read back to its literal assignment."""
    code = str(code or "")
    names = {m.group(1): m.group(2) or m.group(3) for m in re.finditer(r"\b(\w+)\s*=\s*" + _LIT, code)}
    out = []

    def add(x):
        x = names.get(x, x) if re.fullmatch(r"\w+", x or "") else x
        if x and ("/" in x or "." in x) and not re.fullmatch(r"\w+", x):
            out.append(norm_path(x))
    for rx in (r"open\(\s*(?:" + _LIT + r"|(\w+))\s*,\s*['\"][wa]",
               r"(?:Path\(\s*" + _LIT + r"\s*\)|\b(\w+))\.write_(?:text|bytes)\(",
               r"writeFileSync\(\s*(?:" + _LIT + r"|(\w+))"):
        for m in re.finditer(rx, code):
            add(m.group(1) or m.group(2) or m.group(3))
    return sorted(set(out))


# what a throwaway script writes: a run or scratch file (an edit of the project's own source by a script is an edit, like
# Edit; measured 2026-12-10 on this machine's 94 transcripts: source files patched by script in 3 to 11 sessions each)
_THROWAWAY = ("/tmp/", ".kit/run/")
_HEREDOC = re.compile(r"<<-?\s*['\"]?(\w+)['\"]?\n(.*?)(?:\n\1\b|$)", re.S)
_INLINE = re.compile(r"\b(?:python[0-9.]*|node)\s+(?:-\w+\s+)*-[ce]\s+(['\"])(.*?)\1", re.S)


def script_sig(name, inp):
    """One tool call -> the signature of the throwaway script it is ('' for none): the run or scratch files it writes,
    normalised and joined by ' + '. A script is inline Python/Node (heredoc or -c) in a shell call, or a .py/.sh/.js
    file written to a scratch place (its content read the same way)."""
    inp = inp if isinstance(inp, dict) else {}
    code = ""
    if name in ("Bash", "run_command"):
        cmd = str(inp.get("command") or inp.get("CommandLine") or "")
        m = _HEREDOC.search(cmd)
        if m and re.search(r"\b(?:python[0-9.]*|node)\b", cmd[:m.start()]):
            code = m.group(2)
        else:
            c = _INLINE.search(cmd)
            code = c.group(2) if c else ""
    elif name == "Write":
        p = str(inp.get("file_path") or "")
        if re.search(r"\.(?:py|sh|js|mjs)$", p) and norm_path(p).startswith(("/tmp/", ".kit/run/")):
            code = str(inp.get("content") or "")
    t = [x for x in (script_targets(code) if code else []) if x.startswith(_THROWAWAY)]
    return " + ".join(t)


def grow(calls, earlier=None, kinds=None):
    """SL1 Grow, read from a transcript's tool calls [(n, at, name, inp)], never by the session: each throwaway script
    is signed by the files it writes; one a library command covers is `a kit command redone by hand`, one whose
    signature `earlier` sessions ({sig: sessions}) wrote SCRIPT_SESSIONS - 1 times is `a script written again` (a fix
    item: add or extend a command). -> (breach rows, {sig: scripts here}) for the usage row."""
    rules = kinds or {}
    out, sigs, told = [], {}, set()
    for n, at, name, inp in calls:
        sig = script_sig(name, inp)
        if not sig:
            continue
        sigs[sig] = sigs.get(sig, 0) + 1
        if sig in told:
            continue
        row = covering_script(sig)
        before = int((earlier or {}).get(sig) or 0)
        if row:
            kind, extra = "a kit command redone by hand", {"command": row["command"]}
        elif before + 1 >= SCRIPT_SESSIONS:
            kind, extra = "a script written again", {"sessions": before + 1}
        else:
            continue
        told.add(sig)
        ev = str((inp or {}).get("command") or (inp or {}).get("content") or "")
        out.append(dict({"kind": kind, "rule": rules.get(kind, kind), "at": at, "line": n, "shape": sig,
                         "evidence": re.sub(r"\s+", " ", ev)[:200]}, **extra))
    return out, sigs


def earlier_sigs(rows, session_id=""):
    """{sig: sessions} over earlier usage rows (their `script_sigs`), this session's own row left out."""
    got, seen = {}, set()
    for r in rows:
        sid = r.get("session_id")
        if sid == session_id or (sid and sid in seen):       # a row both pushed and kept here counts once
            continue
        seen.add(sid)
        for k in (r.get("script_sigs") or {}):
            got[k] = got.get(k, 0) + 1
    return got


# ---------------------------------------------------------------- Seed: install and step 0

def project_scripts(root):
    """The project's own entry points (its sources): package.json scripts, Makefile targets, and scripts/ files with a
    first docstring or comment line. -> [{"command", "what"}]."""
    out = []
    try:
        with open(os.path.join(root, "package.json"), encoding="utf-8") as fh:
            for k, v in sorted((json.load(fh).get("scripts") or {}).items()):
                out.append({"command": "npm run " + k, "what": str(v)[:120]})
    except (OSError, ValueError, AttributeError):
        pass
    try:
        with open(os.path.join(root, "Makefile"), encoding="utf-8") as fh:
            for m in re.finditer(r"^([A-Za-z][\w.-]*):(?!=)", fh.read(), re.M):
                out.append({"command": "make " + m.group(1), "what": "a Makefile target"})
    except OSError:
        pass
    d = os.path.join(root, "scripts")
    for f in sorted(os.listdir(d)) if os.path.isdir(d) else []:
        if not re.search(r"\.(?:py|sh|js|mjs)$", f) or f.startswith(("test_", "_")):
            continue
        try:
            with open(os.path.join(d, f), encoding="utf-8", errors="replace") as fh:
                head = fh.read(4000)
        except OSError:
            continue
        m = re.search(r'^(?:#!.*\n)?(?:"""|\'\'\')\s*(.+)', head) or re.search(r"^(?:#!.*\n)?#\s*(\S.+)", head) \
            or re.search(r"^(?:#!.*\n)?//\s*(\S.+)", head)
        if m:
            out.append({"command": "scripts/" + f, "what": m.group(1).strip()[:120]})
    return out


def _stretches(keys, allowed):
    """The longest runs of consecutive keys all in `allowed`."""
    out, cur = [], []
    for k in keys + [None]:
        if k in allowed:
            cur.append(k)
        elif cur:
            out.append(cur)
            cur = []
    return out


def _usage(root):
    """scripts/usage.py (this repo) or .kit/usage.py (installed), or None."""
    import sys
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))           # .kit/ installed, kit/ in this repo
    for d in (here, os.path.join(os.path.dirname(here), "scripts"), os.path.join(root, ".kit")):
        if os.path.isfile(os.path.join(d, "usage.py")) and d not in sys.path:
            sys.path.append(d)
    try:
        import usage
        return usage
    except ImportError:
        return None


def seed(root, rows):
    """The library at install and step 0: each command with how often the usage rows still show its work done by hand,
    the repeated runs and scripts no command covers yet (each a fix item), and the project's own scripts."""
    _u = _usage(root)
    runs = _u.repeated_sequences(rows, min_sessions=3, top=SEED_TOP) if _u and rows else []
    lib = [dict(r, seqs=[list(s) for s in r["seqs"]], by_hand=0, sessions=0) for r in LIBRARY]
    for x in lib:                                          # each stretch of a row's commands the command replaces
        keys = set().union(*x["seqs"]) if x["seqs"] else set()
        for r in rows or []:
            n = sum(1 for s in _stretches([c[0] for c in r.get("cmd_seq") or []], keys) if len(set(s)) >= 2)
            x["by_hand"] += n
            x["sessions"] += 1 if n else 0
    todo = [{"seq": run["seq"], "sessions": run["sessions"], "times": run["times"]} for run in runs
            if not covering(run["seq"])]
    sigs = earlier_sigs(rows)
    for sig, n in sorted(sigs.items(), key=lambda kv: -kv[1]):
        row = covering_script(sig)
        if row:
            x = lib[LIBRARY.index(row)]
            x["sessions"] = max(x["sessions"], n)
        elif n >= SCRIPT_SESSIONS - 1:
            todo.append({"script": sig, "sessions": n})
    return {"at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "rows": len(rows or []),
            "commands": lib, "todo": todo, "project": project_scripts(root)}


def save(root, rows=None):
    """Seed the library into .kit/run/library.json (install and step 0 call it) -> the one line they print."""
    if rows is None:
        try:
            _u = _usage(root)
            rows = _u.ledger_rows(root) + _u.local_rows(root) if _u else []
        except Exception:  # noqa: BLE001 - no usage rows yet: the library is the kit's commands and the project's scripts
            rows = []
    lib = seed(root, rows)
    path = os.path.join(root, LIBRARY_REL)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(lib, fh, indent=1, sort_keys=True)
    return "library: %d commands, %d fix items from %d usage rows, %d project scripts (`kit.py library` prints it)" % (
        len(lib["commands"]), len(lib["todo"]), lib["rows"], len(lib["project"]))


def load(root):
    try:
        with open(os.path.join(root, LIBRARY_REL), encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def text(root, word=None):
    """`kit.py library [word]`: the library as the last seed drew it (drawn now when none is saved)."""
    lib = load(root)
    if lib is None:
        save(root)
        lib = load(root) or {"commands": [], "todo": [], "project": []}
    w = (word or "").lower()

    def hit(*xs):
        return not w or any(w in str(x).lower() for x in xs)
    L = ["# The script library (SL1): a script you are about to write again is one of these; extend it in its `where`",
         "(seeded %s from %s usage rows)" % (lib.get("at", "?"), lib.get("rows", 0)), ""]
    for c in lib["commands"]:
        if hit(c["command"], c["what"]):
            seen = ("; still by hand %d times in %d sessions" % (c["by_hand"], c["sessions"]) if c.get("by_hand") else
                    "; its script written by hand in %d sessions" % c["sessions"] if c.get("sessions") else "")
            L.append("- `%s`: %s%s (where: %s%s)" % (c["command"], c["what"], seen, c["where"],
                                                    "; retired: " + c["retired"] if c.get("retired") else ""))
    todo = [t for t in lib.get("todo") or [] if hit(t.get("seq"), t.get("script"))]
    if todo:
        L += ["", "## Fix items: repeated by hand, no command yet (add or extend one)"]
        L += ["- %s in %d sessions%s" % ("`%s`" % " > ".join(t["seq"]) if t.get("seq") else "a script writing `%s`" %
                                         t["script"], t["sessions"], ", %d times" % t["times"] if t.get("times") else "")
              for t in todo]
    proj = [p for p in lib.get("project") or [] if hit(p["command"], p["what"])]
    if proj:
        L += ["", "## The project's own scripts"] + ["- `%s`: %s" % (p["command"], p["what"]) for p in proj]
    return "\n".join(L) + "\n"


# ---------------------------------------------------------------- kit.py look: grep then sed, one call

def _enclosing(lines, i):
    """The (start, end) 1-based of the def or class holding line i (1-based), by indentation; None outside one."""
    for j in range(i - 1, -1, -1):
        m = re.match(r"^(\s*)(?:async\s+def|def|class)\s", lines[j])
        if m and (j == i - 1 or len(m.group(1)) < len(re.match(r"^\s*", lines[i - 1]).group(0)) or not lines[i - 1].strip()):
            ind = len(m.group(1))
            k = j + 1
            while k < len(lines) and (not lines[k].strip() or len(re.match(r"^\s*", lines[k]).group(0)) > ind):
                k += 1
            while k > j + 1 and not lines[k - 1].strip():
                k -= 1
            return j + 1, k
    return None


def look(root, pattern, paths=(), around=LOOK_AROUND, whole_def=False, limit=LOOK_MAX):
    """`kit.py look <pattern> [path...]`: rg's hits, each shown with `around` lines each side (overlaps merged), or with
    `--def` the whole def or class it is in; numbered as `sed -n` would print them. -> (rc, text)."""
    from kitcore import goal_audit as _ga
    try:
        hits = _ga._rg_hits([pattern], root, paths=list(paths) or None)
    except (OSError, RuntimeError) as e:
        return 1, "look: rg failed: %s" % e
    if not hits:
        return 1, "look: no line matches %r under %s" % (pattern, " ".join(paths) or ".")
    by = {}
    for p, n, _t in hits:
        by.setdefault(p, []).append(n)
    out, shown, files = [], 0, 0
    for p in sorted(by):
        try:
            with open(os.path.join(root, p), encoding="utf-8", errors="replace") as fh:
                lines = fh.read().splitlines()
        except OSError:
            continue
        spans = []
        for n in by[p]:
            s = _enclosing(lines, n) if whole_def else None
            a, b = s if s else (max(1, n - around), min(len(lines), n + around))
            if spans and a <= spans[-1][1] + 1:
                spans[-1][1] = max(spans[-1][1], b)
            else:
                spans.append([a, b])
        files += 1
        out.append("== %s (%d hit%s)" % (p, len(by[p]), "" if len(by[p]) == 1 else "s"))
        for a, b in spans:
            for k in range(a, b + 1):
                if shown >= limit:
                    rest = sum(len(v) for v in by.values())
                    out.append("... stopped at %d lines (%d hits in %d files): narrow the pattern or the paths" % (
                        limit, rest, len(by)))
                    return 0, "\n".join(out) + "\n"
                out.append("%6d%s %s" % (k, ":" if k in by[p] else " ", lines[k - 1]))
                shown += 1
            out.append("--")
    return 0, "\n".join(out) + "\n"
