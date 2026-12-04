#!/usr/bin/env python3
"""CL92: the files every part appends to merge by keeping both sides' entries, never a conflict to redo work for.

    append_merge.py BASE OURS THEIRS [PATH]     git's merge driver (`merge=kit-append` in .gitattributes): the merged
                                                file is written over OURS; exit 0 merged, 1 left with conflict markers

The append files: the memory ledger (`<memory_dir>/ledger.md`, one entry per id) and the map's added things
(`.board/map-added.json`, things and links by id). Merged three ways, entry by entry:
- an entry one side added is kept; an entry both added under the same id is one entry when its text is the same (the
  newest fields: its later `confirmed_at`/`created_at`), or two when it differs (the incoming one under the next free id,
  unless the very same entry is kept under another id already: a second merge never adds a renamed entry twice);
- a field one side changed takes that change; a field both changed takes the newest side's (ledger) or the incoming
  side's (map); an entry one side deleted and the other left alone stays deleted.
A side that does not read (broken JSON, a ledger heading the parser cannot read) is never merged by guess: the driver
leaves git's own conflict markers (`git merge-file`), and `land` refuses as before. `land` (landing.py) uses the same
merge on its own merge, so it needs no driver set in the clone.
"""
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)        # -I leaves the script's folder off the path: ledger.py sits next to this file

DRIVER = "kit-append"
MAP_ADDED = ".board/map-added.json"
LEDGER = "ledger.md"
# git runs the driver from the top of the work tree; a checkout without this file falls back to git's own text merge
DRIVER_CMD = ('f=.kit/append_merge.py; if [ -f "$f" ]; then python3 -I "$f" %O %A %B %P; '
              'else git merge-file -L ours -L base -L theirs %A %O %B; fi')


# G2F-CL83: the kit's own Python files (copies install writes; in the kit's repo, copies of scripts/ and kit/). A merge
# that leaves markers in one of them makes it unreadable to Python, so `kit.py checkpoint` could not even start to name
# the conflict. Their driver merges as git does; on a conflict it keeps the incoming copy (it still runs: when a part
# merges the trunk, that is the trunk's, with every landed fix) and exits 1, so git still lists the file as unmerged
# and the save names it. Self-contained: it reads no kit file, so it works when the working tree holds an older kit.
COPY_DRIVER = "kit-copy"
COPY_CMD = 'git merge-file -L ours -L base -L theirs %A %O %B || { cp %B %A; exit 1; }'
COPY_PATTERNS = (".kit/**/*.py", ".claude/hooks/kit/*.py", ".agents/hooks/kit/*.py")
INFO_OPEN, INFO_CLOSE = "# kit: begin (append_merge.py setup)", "# kit: end"


def copy_attr_lines():
    """The attribute lines that route the kit's own Python files to the kit-copy driver."""
    return ["%s merge=%s" % (p, COPY_DRIVER) for p in COPY_PATTERNS]


def is_copy(path):
    """True for a path the kit-copy driver keeps runnable (the kit's own Python files)."""
    p = str(path or "").replace(os.sep, "/")
    while p.startswith("./"):
        p = p[2:]
    if not p.endswith(".py"):
        return False
    return p.startswith(".kit/") or any(p.startswith(d) and "/" not in p[len(d):]
                                         for d in (".claude/hooks/kit/", ".agents/hooks/kit/"))


def kind_of(path, memory_rel=None):
    """'ledger', 'map' or None: which append file `path` (relative to the repository) is."""
    p = str(path or "").replace(os.sep, "/")
    while p.startswith("./"):
        p = p[2:]
    if p == MAP_ADDED:
        return "map"
    dirs = [memory_rel] if memory_rel else [".board/memory", ".story"]
    if any(p == "%s/%s" % (str(d).strip("/"), LEDGER) for d in dirs if d):
        return "ledger"
    return None


def attr_lines(memory_rel=None):
    """The .gitattributes lines that route the append files to the driver."""
    return ["%s/%s merge=%s" % (str(memory_rel or ".board/memory").strip("/"), LEDGER, DRIVER), "%s merge=%s" % (MAP_ADDED, DRIVER)]


# ---------------------------------------------------------------- three-way, entry by entry
def _three(b, o, t, both):
    """One value: the side that changed it, or `both(o, t)` when both did."""
    if o == t:
        return o
    if b is not None and o == b:
        return t
    if b is not None and t == b:
        return o
    return both(o, t)


_MISS = object()   # a key a side does not have (in a base that has the entry: a real value, so a field one side adds is kept)


def _fields(b, o, t, both):
    """A dict merged key by key. MAP5: a key the base entry lacks and only one side adds is that side's (the other
    side's absence was not a change); it used to fall to `both`, the incoming side, and lose map-added's links."""
    has_b = b is not None
    b = b or {}
    out = {}
    for k in list(o) + [k for k in t if k not in o]:
        bv = b.get(k, _MISS) if has_b else None
        ov, tv = o.get(k, _MISS), t.get(k, _MISS)
        if bv is not None and _MISS in (ov, tv) and not (ov is _MISS and tv is _MISS):
            v = _three(bv, ov, tv, lambda x, y: y if x is _MISS else x)   # one side added it, or changed what the other deleted
        else:
            v = _three(bv if bv is not _MISS else None, None if ov is _MISS else ov, None if tv is _MISS else tv, both)
        if v is not None and v is not _MISS:
            out[k] = v
    return out


def _entries(base, ours, theirs, key, same, both, fresh_id, twin=None):
    """Lists of dict entries merged by `key(entry)`. `same(o, t)`: both sides added this id for the same thing;
    `fresh_id(entry, taken)`: the incoming entry again under a free id, when they are two things under one id;
    `twin(a, b)`: b is a, kept under another id already (renamed by an earlier merge): not added twice."""
    bm = {key(e): e for e in base}
    om = {key(e): e for e in ours}
    tm = {key(e): e for e in theirs}
    order = [key(e) for e in ours] + [key(e) for e in theirs if key(e) not in om]
    out, renamed = [], []
    for k in order:
        b, o, t = bm.get(k), om.get(k), tm.get(k)
        if o is not None and t is not None:
            if o == t:
                out.append(o)
            elif b is None and not same(o, t):
                out.append(o)
                renamed.append(t)                      # two things under one id: both kept, the incoming renamed below
            else:
                out.append(_fields(b, o, t, both(o, t)))
        elif o is not None:
            if b is None or o != b:                    # ours added it, or changed what theirs deleted: kept
                out.append(o)
        elif t is not None:
            if b is None or t != b:
                out.append(t)
    for t in renamed:
        if twin and any(twin(e, t) for e in out):
            continue
        out.append(fresh_id(t, {key(e) for e in out}))
    return out


# ---------------------------------------------------------------- the ledger
def _stamp(e):
    return max(str(e.get("confirmed_at") or ""), str(e.get("created_at") or ""))


def _ledger_entries(text):
    """The entries of a ledger, or None when one of its headings does not read (merged by guess it would be lost)."""
    import ledger
    text = text or ""
    heads = [ln for ln in text.split("\n") if ln.startswith("## ")]
    got = ledger.parse_ledger(text)
    if len(got) != len(heads):
        return None
    for e in got:
        e.pop("_file", None)
    return got


def merge_ledger(base, ours, theirs):
    """The merged ledger text, or None when a side does not read."""
    import ledger
    sides = [_ledger_entries(x) for x in (base, ours, theirs)]
    if any(s is None for s in sides):
        return None
    b, o, t = sides

    def newest(o1, t1):                                # a field both changed: the side whose entry is newer
        pick_t = _stamp(t1) >= _stamp(o1)
        return lambda x, y: y if pick_t else x

    def fresh(e, taken):
        prefix = re.match(r"^([A-Za-z]+)", e["id"]).group(1)
        n = 1 + max([int(m.group(1)) for m in (re.match(r"^%s(\d+)$" % re.escape(prefix), x) for x in taken) if m] or [0])
        return dict(e, id="%s%d" % (prefix, n))

    body = lambda e: {k: v for k, v in e.items() if k != "id"}         # noqa: E731
    merged = _entries(b, o, t, lambda e: e["id"], lambda x, y: x.get("summary") == y.get("summary"), newest, fresh,
                      lambda x, y: body(x) == body(y))
    return ledger.render_ledger(merged)


# ---------------------------------------------------------------- the map's added things
def _map_doc(text):
    if not (text or "").strip():
        return {}
    try:
        d = json.loads(text)
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def _link_key(e):
    if not isinstance(e, dict):
        return json.dumps(e, sort_keys=True)
    return e.get("id") or json.dumps([e.get("from"), e.get("to"), e.get("kind")])


def _indent(text):
    m = re.search(r"\n( +)\S", text or "")
    return len(m.group(1)) if m else 2


def merge_map(base, ours, theirs):
    """The merged map-added text, or None when a side does not read."""
    sides = [_map_doc(x) for x in (base, ours, theirs)]
    if any(s is None for s in sides):
        return None
    b, o, t = sides
    incoming = lambda x, y: y                          # noqa: E731  a field both changed: the incoming side's
    out = {}
    for k in list(o) + [k for k in t if k not in o]:
        if k in ("things", "links") and isinstance(o.get(k, []), list) and isinstance(t.get(k, []), list):
            key = (lambda e: e.get("id") if isinstance(e, dict) and e.get("id") else _link_key(e))
            # a thing is one id: both sides adding it are one thing, its fields merged
            out[k] = _entries(b.get(k) or [], o.get(k) or [], t.get(k) or [], key, lambda x, y: True,
                              lambda x, y: incoming, lambda e, taken: e)
        else:
            v = _three(b.get(k), o.get(k), t.get(k), incoming)
            if v is not None:
                out[k] = v
    return json.dumps(out, indent=_indent(ours or theirs), ensure_ascii=False) + "\n"


def merge_text(kind, base, ours, theirs):
    return {"ledger": merge_ledger, "map": merge_map}[kind](base, ours, theirs)


# ---------------------------------------------------------------- git's driver
def _read(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


def driver(base_p, ours_p, theirs_p, path=""):
    """Exit code for git: 0 merged into `ours_p`, else git's own conflict markers left in it."""
    kind = "map" if str(path).endswith(".json") else "ledger"
    try:
        got = merge_text(kind, _read(base_p), _read(ours_p), _read(theirs_p))
    except Exception:  # noqa: BLE001  never a crash in the middle of a merge: git's own markers instead
        got = None
    if got is None:
        return 1 if subprocess.run(["git", "merge-file", "-L", "ours", "-L", "base", "-L", "theirs", ours_p, base_p, theirs_p],
                                   capture_output=True).returncode else 0
    with open(ours_p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(got)
    return 0


def setup(root, memory_rel=None, attributes=True):
    """The driver in this clone's git config, and (`attributes`) its lines in .gitattributes. Text for the caller."""
    r = subprocess.run(["git", "-C", root, "config", "merge.%s.driver" % DRIVER, DRIVER_CMD], capture_output=True, text=True)
    if r.returncode:
        return "merge driver: NOT SET: %s" % (r.stderr.strip() or "not a git checkout")
    subprocess.run(["git", "-C", root, "config", "merge.%s.name" % DRIVER, "board kit: the ledger and the map's added things, both sides kept"],
                   capture_output=True)
    subprocess.run(["git", "-C", root, "config", "merge.%s.driver" % COPY_DRIVER, COPY_CMD], capture_output=True)
    subprocess.run(["git", "-C", root, "config", "merge.%s.name" % COPY_DRIVER,
                    "board kit: its own files stay runnable in a conflict (the incoming copy kept, still unmerged)"],
                   capture_output=True)
    info_attributes(root)
    if attributes:
        p = os.path.join(root, ".gitattributes")
        have = _read(p)
        add = [ln for ln in attr_lines(memory_rel) + copy_attr_lines() if ln not in have.splitlines()]
        if add:
            with open(p, "a", encoding="utf-8", newline="\n") as fh:
                fh.write(("" if not have or have.endswith("\n") else "\n") + "\n".join(add) + "\n")
    return "merge driver: set"


def info_attributes(root):
    """G2F-CL83: the kit-copy lines in this clone's own attributes (.git/info/attributes). Git reads .gitattributes from
    the branch being merged INTO, so a branch made before the line was committed would not route its kit files to the
    driver; the clone's own file applies to every branch. A block between two marker lines, rewritten in place."""
    r = subprocess.run(["git", "-C", root, "rev-parse", "--git-path", "info/attributes"], capture_output=True, text=True)
    rel = r.stdout.strip() if r.returncode == 0 else ""
    if not rel:
        return ""
    p = rel if os.path.isabs(rel) else os.path.join(root, rel)
    have = _read(p)
    keep, inside = [], False
    for ln in have.splitlines():
        if ln == INFO_OPEN:
            inside = True
        elif ln == INFO_CLOSE and inside:
            inside = False
        elif not inside:
            keep.append(ln)
    text = "\n".join(keep + [INFO_OPEN] + copy_attr_lines() + [INFO_CLOSE]) + "\n"
    if text != have:
        try:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(text)
        except OSError:
            return ""
    return p


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) < 3:
        print(__doc__)
        sys.exit(2)
    sys.exit(driver(*a[:4]))
