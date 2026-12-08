"""kitcore.carte_entries: what parts add to the carte by hand, kept true (P3.3c: M3/M9/MAP5 restored on workflow.md).

The scanner sees the code; a part adds what it cannot see (a service, a dashboard, data, a deploy) with `kit.py carte
add`, and records a browser part's look with `kit.py carte confirm`. Each entry needs a check a script can rerun or a
browser part can perform (`contains`+file, `exists`, `run`, `probe`), holds no secret, and is joined to the rest by a
link (MAP5). The entries live in the project's workflow.md, the one page of sources, as one JSON block under
`## Added sources (kit.py carte add)`; `write_workflow_md` keeps that section whole when step 0 regenerates the file.
"""
import datetime
import fnmatch
import glob
import json
import os
import re

from kitcore._map_workflow import CHECK_KINDS, CONFIRM_DAYS, _contains_secret_value

SECTION = "## Added sources (kit.py carte add)"
_INTRO = ("Entries a part added by hand, each with its check: `kit.py carte add` adds or updates one, `kit.py carte "
          "confirm <id>` records a browser check's date. Edit them through those commands; the JSON below is theirs.")
_BLOCK_RE = re.compile(r"```json\n(.*?)\n```", re.S)


def memory_dir(root):
    """The project's memory directory (`kit.memory_dir` in .kit/config.json, else .board/memory, else .story)."""
    root = os.path.abspath(root)   # as _map_render.write_workflow_md resolves it, so both name one file
    cfg = os.path.join(root, ".kit", "config.json")
    rel = ".board/memory"
    if os.path.isfile(cfg):
        try:
            with open(cfg, encoding="utf-8") as fh:
                rel = ((json.load(fh).get("kit") or {}).get("memory_dir")) or rel
        except (OSError, ValueError):
            pass
    elif os.path.isdir(os.path.join(root, ".story")) and not os.path.isdir(os.path.join(root, ".board", "memory")):
        rel = ".story"
    return os.path.join(root, rel)


def workflow_path(root):
    return os.path.join(memory_dir(root), "workflow.md")


def workflow_rel(root):
    return os.path.relpath(workflow_path(root), os.path.abspath(root)).replace(os.sep, "/")


def _read(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return None


def _section_span(text):
    """(start, end) of the section in `text`, or None."""
    i = text.find(SECTION)
    if i < 0:
        return None
    m = re.search(r"(?m)^## ", text[i + len(SECTION):])
    return i, (i + len(SECTION) + m.start()) if m else len(text)


def entries_from(d):
    """{"things", "links"}: a thing's own `links` become links with the thing at their missing end."""
    things = [t for t in (d.get("things") or []) if isinstance(t, dict)]
    out = {"things": things, "links": [ln for ln in (d.get("links") or []) if isinstance(ln, dict)]}
    for t in things:
        for ln in t.get("links") or []:
            if isinstance(ln, dict) and t.get("id"):
                ln = dict(ln, of=t["id"])
                if not ln.get("from") and ln.get("to") != t["id"]:
                    ln["from"] = t["id"]
                elif not ln.get("to") and ln.get("from") != t["id"]:
                    ln["to"] = t["id"]
                out["links"].append(ln)
    return out


def _stored(root):
    """The section's JSON as stored ({"things": [...]}, each thing carrying its own links), or {"error": ...}."""
    text = _read(workflow_path(root))
    if not text:
        return {"things": []}
    span = _section_span(text)
    if not span:
        return {"things": []}
    m = _BLOCK_RE.search(text[span[0]:span[1]])
    if not m:
        return {"things": []}
    try:
        d = json.loads(m.group(1))
    except ValueError as e:
        return {"things": [], "error": "%s: the JSON under %r does not read (%s)" % (workflow_rel(root), SECTION, e)}
    return d if isinstance(d, dict) else {"things": []}


def load(root):
    """{"things", "links"[, "error"]}: the entries parts added, from workflow.md."""
    d = _stored(root)
    out = entries_from(d)
    if d.get("error"):
        out["error"] = d["error"]
    return out


def _save(root, stored):
    path = workflow_path(root)
    body = "%s\n\n%s\n\n```json\n%s\n```\n" % (SECTION, _INTRO, json.dumps(stored, indent=1, sort_keys=True))
    text = _read(path)
    if text is None:
        name = os.path.basename(os.path.abspath(root).rstrip(os.sep)) or "project"
        text = "# Workflow — %s\n\n%s" % (name, body)
    else:
        span = _section_span(text)
        if span:
            text = text[:span[0]] + body + ("\n" + text[span[1]:].lstrip("\n") if span[1] < len(text) else "")
        else:
            text = text.rstrip("\n") + "\n\n" + body
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)


def entry_name(e):
    return e.get("id") or "%s -%s-> %s" % (e.get("from"), e.get("kind") or "link", e.get("to"))


def _has_check(e):
    c = e.get("check") if isinstance(e.get("check"), dict) else {}
    return any(c.get(k) for k in CHECK_KINDS) and not ("contains" in c and not c.get("file"))


def unchecked(entries):
    return [entry_name(e) for e in entries.get("things", []) + entries.get("links", []) if not _has_check(e)]


def unlinked(entries, root=None, known=None):
    """MAP5: a thing no link joins to the rest (no link from or to it, or only to itself), and a link whose other end
    leads nowhere: a `file:` that is not there, or an id that is neither an entry nor one the map holds (`known`)."""
    errs = []
    ids = {t.get("id") for t in entries.get("things", []) if t.get("id")}
    joined = set()
    for ln in entries.get("links", []):
        a, b = ln.get("from"), ln.get("to")
        if a and b and a != b:
            joined.update({a, b})
        for end in (a, b):
            if not end or end in ids:
                continue
            if end.startswith("file:") and root is not None:
                rel = end[5:]
                if not (os.path.exists(os.path.join(root, rel)) or glob.glob(os.path.join(root, rel))):
                    errs.append("%s leads nowhere: %s is not there" % (entry_name(ln), rel))
            elif not end.startswith("file:") and known is not None and end not in known:
                errs.append("%s leads nowhere: `%s` is neither an entry nor on the map" % (entry_name(ln), end))
    for t in entries.get("things", []):
        if t.get("id") and t["id"] not in joined and not (known and t["id"] in known):
            errs.append("%s is on the carte with no link: name where it reads from or feeds (`--link '{\"from\" or "
                        "\"to\": \"<an entry, or file:path>\", \"kind\": \"reads\", \"check\": {...}}'`)" % t["id"])
    return errs


def validate(entries):
    """Every entry has a check and holds no secret (M3/M9)."""
    errs = [entries["error"]] if entries.get("error") else []
    errs += ["%s is on the carte with no check: give it one (contains+file, exists, run, or probe for a browser)" % n
             for n in unchecked(entries)]
    for e in entries.get("things", []) + entries.get("links", []):
        sec = _contains_secret_value(e, entry_name(e))
        if sec:
            errs.append(sec)
    return errs


def add(root, thing, links=None, need_link=True):
    """Add or update one entry and its links in workflow.md; ValueError names what is missing (nothing is written)."""
    root = os.path.abspath(root)
    if not isinstance(thing, dict) or not thing.get("id"):
        raise ValueError("an entry needs an `id`")
    if not _has_check(thing):
        raise ValueError("%s has no valid check (needs contains+file, exists, run, or probe)" % thing["id"])
    sec = _contains_secret_value(thing, thing["id"])
    if sec:
        raise ValueError(sec)
    new_links = []
    for ln in links or []:   # MAP5: a link given with the thing has the thing at its missing end
        ln = dict(ln) if isinstance(ln, dict) else {}
        if not ln.get("from") and ln.get("to") != thing["id"]:
            ln["from"] = thing["id"]
        elif not ln.get("to") and ln.get("from") != thing["id"]:
            ln["to"] = thing["id"]
        if not _has_check(ln):
            raise ValueError("%s has no valid check" % entry_name(ln))
        sec = _contains_secret_value(ln, entry_name(ln))
        if sec:
            raise ValueError(sec)
        new_links.append(ln)
    stored = _stored(root)
    if stored.get("error"):
        raise ValueError(stored["error"])
    things = [dict(t) for t in stored.get("things") or [] if isinstance(t, dict)]
    old = next((t for t in things if t.get("id") == thing["id"]), {})
    keys = {(x.get("from"), x.get("to"), x.get("kind")) for x in new_links}
    kept = []
    for ln in old.get("links") or []:
        full = dict(ln)
        if not full.get("from") and full.get("to") != thing["id"]:
            full["from"] = thing["id"]
        elif not full.get("to") and full.get("from") != thing["id"]:
            full["to"] = thing["id"]
        if (full.get("from"), full.get("to"), full.get("kind")) not in keys:
            kept.append(ln)
    own = []
    for ln in new_links:
        ln = {k: v for k, v in ln.items() if k != "of"}
        if ln.get("from") == thing["id"]:
            ln.pop("from")
        elif ln.get("to") == thing["id"]:
            ln.pop("to")
        own.append(ln)
    t = {k: v for k, v in thing.items() if k != "links"}
    if kept or own or thing.get("links"):
        t["links"] = kept + own if (kept or own) else thing.get("links")
    things = [x for x in things if x.get("id") != thing["id"]] + [t]
    new = dict(stored, things=things)
    new.pop("error", None)
    if need_link:
        mine = entries_from({"things": [t]})
        errs = [e for e in unlinked(entries_from(new), root) if thing["id"] in e or any(entry_name(x) in e for x in mine["links"])]
        if errs:
            raise ValueError(errs[0])
    _save(root, new)
    return load(root)


def confirm(root, thing_id, confirmed_date=None, probe_text=None):
    """Record the date (YYYY-MM-DD) a browser part confirmed an entry; one the scan found is taken in with its date."""
    root = os.path.abspath(root)
    when = (confirmed_date or datetime.date.today().isoformat())[:10]
    datetime.date.fromisoformat(when)
    stored = _stored(root)
    if stored.get("error"):
        raise ValueError(stored["error"])
    existing = next((dict(t) for t in stored.get("things") or [] if t.get("id") == thing_id), None)
    if existing is None:
        from kitcore._map_workflow import scan_external
        disc = next((t for t in scan_external(root)["things"] if t.get("id") == thing_id), None)
        existing = json.loads(json.dumps(disc)) if disc else {
            "id": thing_id, "kind": "external-service", "name": thing_id,
            "check": {"probe": probe_text or "Confirm %s in a browser" % thing_id}}
    chk = dict(existing.get("check")) if isinstance(existing.get("check"), dict) else {}
    if not chk.get("probe"):
        chk = dict(chk, probe=probe_text or "Confirm %s in a browser" % thing_id)
    chk["confirmed"] = when
    existing["check"] = chk
    return add(root, existing, need_link=False)   # a date, not a new thing


def _age(c, today=None):
    try:
        d = datetime.date.fromisoformat(str(c.get("confirmed") or "")[:10])
    except ValueError:
        return None
    return ((today or datetime.date.today()) - d).days


def unconfirmed(root, days=CONFIRM_DAYS, today=None):
    """[(name, probe, confirmed or None)]: each probe never confirmed, or confirmed more than `days` ago."""
    out = []
    ent = load(root)
    for e in ent.get("things", []) + ent.get("links", []):
        c = e.get("check") if isinstance(e.get("check"), dict) else {}
        if c.get("probe"):
            age = _age(c, today)
            if age is None or age > days:
                out.append((entry_name(e), c["probe"], c.get("confirmed") or None))
    return out


def anchors(entry):
    """The files an entry is anchored to: its check's file, its `exists` path, and the `file:` ends of its links."""
    out = set()
    c = entry.get("check") if isinstance(entry.get("check"), dict) else {}
    for k in ("file", "exists"):
        if isinstance(c.get(k), str) and c[k].strip():
            out.add(c[k].strip().lstrip("./"))
    for end in (entry.get("from"), entry.get("to")):
        if isinstance(end, str) and end.startswith("file:"):
            out.add(end[5:].lstrip("./"))
    return out


def _anchored(entries, changed):
    out = []
    for e in entries:
        hit = sorted({f for f in changed for a in anchors(e) if f == a or fnmatch.fnmatch(f, a)})
        if hit:
            out.append((entry_name(e), hit))
    return out


def touched_without_update(root, changed):
    """P3.3c, inside done's diff check: [(entry, files)] for each added entry anchored to a changed file, when
    workflow.md itself did not change in the same diff (the entry was neither confirmed nor updated)."""
    changed = {c[2:] if c.startswith("./") else c for c in changed if c}
    if workflow_rel(root) in changed:
        return []
    ent = load(root)
    return _anchored(ent.get("things", []) + ent.get("links", []), changed)


def sources_in_diff(root, changed, warn=None, today=None):
    """P3.3c, folded into done's check 6: a step that touched an added entry's anchors confirms or updates it (an error
    to fix, naming the command); a discovered source checked only in a browser, its anchor touched, and an added probe
    unconfirmed past CONFIRM_DAYS are notes (`warn`): the scan re-checks the rest itself."""
    changed = {c[2:] if c.startswith("./") else c for c in changed if c}
    errs = ["sources: this step changed %s, which %s is anchored to, and left its entry as it was: `python3 -I .kit/kit.py carte confirm "
            "%s` (or `carte add` to update it)" % (", ".join(fs[:3]), name, name)
            for name, fs in touched_without_update(root, changed)]
    if warn is not None:
        if workflow_rel(root) not in changed:
            try:
                from kitcore._map_workflow import scan_external
                ext = scan_external(root)
            except Exception:   # a note, never a refusal: the scan failing says nothing about this step
                ext = {"things": [], "links": []}
            added = {t.get("id") for t in load(root).get("things", [])}
            probes = {t["id"] for t in ext.get("things", []) if (t.get("check") or {}).get("probe") and t["id"] not in added}
            anchored = {}
            for ln in ext.get("links", []):
                for a, b in ((ln.get("from"), ln.get("to")), (ln.get("to"), ln.get("from"))):
                    if b in probes and isinstance(a, str) and a.startswith("file:") and a[5:] in changed:
                        anchored.setdefault(b, set()).add(a[5:])
            warn += ["sources: %s changed, and %s is checked only in a browser: `python3 -I .kit/kit.py carte confirm %s` once it is"
                     % (", ".join(sorted(fs)[:3]), tid, tid) for tid, fs in sorted(anchored.items())]
        warn += ["sources: %s not confirmed in %d days (%s): `python3 -I .kit/kit.py carte confirm %s` after the check" % (
            name, CONFIRM_DAYS, when or "never", name) for name, _probe, when in unconfirmed(root, today=today)]
    return errs
