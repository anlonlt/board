"""kitcore.grouping (DS1): themes hold 2-3 principles, principles hold the ledger's rules; the distiller's brief, its
check, its file, and the passes that follow (fit / new / reword, each kept or vetoed by the owner).

The owner (2026-12-10): "Every theme would have two or three principles ... only some of them would be invoked during
session start, and others would come through certain topics ... after a few sessions and an x number of more rules
added to the ledger, the subagent comes again, compares the wording of the principles with the new rules, and sees if
they fit already, would create a new principle with other rules, or need redefining or adjusting certain principle
wordings."

The grouping itself is a model's (`.claude/agents/kit-distiller.md`); everything here is code: what the subagent is
shown (`brief`), what it may write (`validate`: every active entry under exactly one principle, every principle under
one theme), the file it writes (`<memory>/themes.md`, read by `ledger.load_themes`), when it comes again (`due`), and
the owner's answer to each later change (`<memory>/grouping.jsonl`: a vetoed change is never proposed again).
"""
import hashlib
import json
import os
import re
from datetime import datetime, timezone

from kitcore import common as _common
from kitcore import state as _state
from kitcore import memory as _memory

LOG = "grouping.jsonl"
LOADS = ("start", "topic")
THEMES = (4, 6)            # signal: the owner's "about 4-5 themes"; one more is room for a pass's new principle
PER_THEME = (2, 3)         # signal: the owner's "two or three principles" a theme
PLACED_KINDS = ("rule", "decision", "fix", "observation", "principle")
# signal: measured 2026-12-12 on this repo: 258 sessions (kit-usage, 11-24..12-12) and 77 live entries (+190 archived)
# created 11-27..12-12: about one new entry every 3 sessions, a median 2 a day outside the 12-10 import. 5 new entries
# is a principle's worth (the first pass put 7 a principle); 15 sessions bring about 5. Overridden by config
# `memory.regroup: {"entries": X, "sessions": N}`.
REGROUP_ENTRIES, REGROUP_SESSIONS = 5, 15
# signal: measured 2026-12-12 on the 196 step tasks in docs/prompts: owner 59%, test 57%, board 55%, post 52% of them;
# a word in over half the tasks names no topic, and would bring its theme to almost every session
COMMON_SHARE = 0.5
DATE = len("YYYY-MM-DD")   # a usage file is named by its day
MOST = 0.5                 # signal: "most of" an earlier theme's entries: more than half, the plain meaning
QUOTE_CHARS = 200          # signal: the brief keeps a principle to 100-140 characters (R18); a quote is twice that
MOMENTS = ("feature", "brainstorm", "job-start", "intent-check")
CHANGES = ("fit", "new", "reword")
PID = re.compile(r"^T\d+$")


def _led():
    return _memory._load_ledger_mod()


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def log_path(md):
    return os.path.join(md, LOG)


def read_log(md):
    try:
        with open(log_path(md), encoding="utf-8") as fh:
            return [json.loads(x) for x in fh if x.strip()]
    except (OSError, ValueError):
        return []


def _append(md, row):
    os.makedirs(md, exist_ok=True)
    with open(log_path(md), "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def placeable(md, led=None):
    """The ledger's active entries a principle holds: {id: entry}, in the ledger's order."""
    led = led or _led()
    return {e["id"]: e for e in led.load_entries(md) if _state.row_status(e) == "active" and e.get("kind") in PLACED_KINDS}


def principles(themes):
    """[(theme name, principle)] of the themes file, in its order."""
    return [(t["name"], p) for t in themes for p in t.get("principles") or []]


def placed(themes):
    """{entry id: principle id} of the themes file."""
    return {i: p["id"] for _, p in principles(themes) for i in p["entries"]}


def unplaced(md, led=None):
    """TH1: the active entries no principle holds yet (shown as uncategorized, never a red suite)."""
    led = led or _led()
    have = placed(led.load_themes(md))
    return [i for i in placeable(md, led) if i not in have]


def owner_words(entries, ids, cap=3):
    """The owner's words under a principle: the quotes of its entries, as they are (code, never the model's)."""
    out = []
    for i in ids:
        q = " ".join(str((entries.get(i) or {}).get("quote") or "").split())
        if len(q) > QUOTE_CHARS:            # his words as said, cut at a word: the whole is one `ledger show` away
            q = q[:QUOTE_CHARS].rsplit(" ", 1)[0] + " … (%s)" % i
        if q and q not in out:
            out.append(q)
    return out[:cap]


ROLES = ("part", "orchestrator", "review", "clerk", "consultant")


def load_ok(load):
    load = str(load or "")
    return load in LOADS or load.startswith("start:") and bool(load[6:]) and all(r in ROLES for r in load[6:].split(","))


def validate(groups, entries):
    """The subagent's grouping -> the list of what is wrong with it ([] when it may be written). `entries`: placeable."""
    errs = []
    themes = groups.get("themes") if isinstance(groups, dict) else None
    if not isinstance(themes, list) or not themes:
        return ["no themes: write {\"themes\": [{name, words, principles: [{id, load, wording, entries}]}]}"]
    if not THEMES[0] <= len(themes) <= THEMES[1]:
        errs.append("%d themes: the owner's design is about 4-5 (%d-%d)" % (len(themes), THEMES[0], THEMES[1]))
    where, pids, names = {}, set(), set()
    for t in themes:
        name = str(t.get("name") or "").strip()
        if not name or name.lower() in names:
            errs.append("a theme with no name or a repeated one: %r" % name)
        names.add(name.lower())
        if not [w for w in t.get("words") or [] if str(w).strip()]:
            errs.append("theme %s has no words (a topic reaches it by them)" % name)
        ps = t.get("principles") or []
        if not PER_THEME[0] <= len(ps) <= PER_THEME[1]:
            errs.append("theme %s holds %d principles: two or three" % (name, len(ps)))
        for p in ps:
            pid = str(p.get("id") or "")
            if not PID.match(pid) or pid in pids:
                errs.append("principle id %r: T<n>, once" % pid)
            pids.add(pid)
            if not load_ok(p.get("load")):
                errs.append("%s: load is start, start:<role>[,<role>] or topic, not %r" % (pid, p.get("load")))
            if not " ".join(str(p.get("wording") or "").split()):
                errs.append("%s has no wording" % pid)
            if not p.get("entries"):
                errs.append("%s holds no entry" % pid)
            for i in p.get("entries") or []:
                if i not in entries:
                    errs.append("%s holds %s: no active entry of the ledger" % (pid, i))
                elif i in where:
                    errs.append("%s is under %s and %s: one principle each" % (i, where[i], pid))
                else:
                    where[i] = pid
    missing = [i for i in entries if i not in where]
    if missing:
        errs.append("not placed: %s" % ", ".join(missing))
    return errs


def task_words(root):
    """The words of each step's task (`docs/prompts/<post>.md`, its `## The task` section), one set a task."""
    import glob
    led = _led()
    out = []
    for f in sorted(glob.glob(os.path.join(root or "", "docs", "prompts", "*.md"))):
        try:
            with open(f, encoding="utf-8") as fh:
                m = re.search(r"## The task\n(.*?)\n## ", fh.read(), re.S)
        except OSError:
            continue
        if m:
            out.append(led.text_words(m.group(1)))
    return out


def topic_words(words, old_themes, entry_ids, tasks):
    """A theme's words: the distiller's, their plurals, and those of an earlier theme most of whose entries it took;
    minus a word found in over half the step tasks (it names no topic)."""
    ws = {str(w).strip().lower() for w in words if str(w).strip()}
    ws |= {w + ("es" if w.endswith(("ch", "sh", "x")) else "s") for w in ws
           if w.isalpha() and not w.endswith(("s", "ed", "ing", "y"))}
    mine = set(entry_ids)
    for t in old_themes:
        if t.get("entries") and len(mine & set(t["entries"])) > MOST * len(t["entries"]):
            ws |= set(t["words"])
    if tasks:
        ws = {w for w in ws if sum(1 for d in tasks if w in d) <= COMMON_SHARE * len(tasks)}
    return sorted(ws)


def render(themes, entries, members=True):
    """themes.md from a validated grouping (the owner's words come from the ledger, by code). LF2: `members` False (a
    memory that keeps one file per entry) writes no `entries:` lines: each member names its place on itself."""
    L = ["# Themes", "",
         "The subjects the ledger revolves around (DS1; the owner, 2026-12-10: \"Every theme would have two or three",
         "principles ... only some of them would be invoked during session start, and others would come through certain",
         "topics\"). A theme holds 2-3 principles (`### T<n> (start|topic): <wording>`); a principle holds the ledger's",
         "entries. A `start` principle comes at every session start; a `topic` one when a theme's `words` are in the",
         "owner's prompt or the step's task, once a session. `owner:` lines are his words, from the entries' quotes.",
         "Written by the distiller (`kit.py ledger group apply`), read by `kit/ledger.py` (`load_themes`); later",
         "changes come as proposals he keeps or vetoes (`kit.py ledger confirm|veto G<n>`).", ""]
    for t in themes:
        L.append("## %s" % " ".join(str(t["name"]).split()))
        L.append("words: %s" % ", ".join(sorted({str(w).strip().lower() for w in t.get("words") or [] if str(w).strip()})))
        loose = [i for i in t.get("loose") or [] if i in entries and not any(i in p["entries"] for p in t["principles"])]
        if loose and members:         # TH1: placed in the theme at write, under no principle until the next pass
            L.append("entries: %s" % ", ".join(loose))
        L.append("")
        for p in t["principles"]:
            L.append("### %s (%s): %s" % (p["id"], p["load"], " ".join(str(p["wording"]).split())))
            for q in owner_words(entries, p["entries"]):
                L.append("owner: \"%s\"" % q.replace('"', "'"))
            if members:
                L.append("entries: %s" % ", ".join(p["entries"]))
            L.append("")
    return "\n".join(L).rstrip() + "\n"


def _themes_path(md, led):
    return os.path.join(md, led.THEMES_FILE)


def apply(md, groups, by="", model="", root=None):
    """The first pass (or a full regroup): validate the subagent's grouping, write themes.md, log the pass.
    -> {ok, themes, principles, placed} or {ok: False, errors}."""
    led = _led()
    entries = placeable(md, led)
    errs = validate(groups, entries)
    if errs:
        return {"ok": False, "errors": errs}
    if _pillar_spec(md, groups.get("pillars")):   # checked before anything is written: a bad pillar map writes nothing
        perr = apply_pillars(md, groups["pillars"], dry=True).get("errors")
        if perr:
            return {"ok": False, "errors": perr}
    old, tasks = led.load_themes(md), task_words(root)
    themes = [dict(t, words=topic_words(t.get("words") or [], old, [i for p in t["principles"] for i in p["entries"]], tasks))
              for t in groups["themes"]]
    _write_themes(md, led, themes, entries)
    pls = [p for t in groups["themes"] for p in t["principles"]]
    _append(md, {"at": _now(), "kind": "pass", "full": True, "model": str(model or ""), "by": str(by or ""),
                 "entries": sorted(entries)})
    res = {"ok": True, "themes": len(groups["themes"]), "principles": len(pls), "placed": len(entries)}
    if _pillar_spec(md, groups.get("pillars")):
        res["pillars"] = apply_pillars(md, groups["pillars"])
    else:                             # a project with no pillars yet (or none mapped): the grouping alone, said
        res["pillars"] = {"ok": True, "skipped": "no pillars.md" if not os.path.isfile(os.path.join(md, "pillars.md"))
                          else "no trains or moments given"}
    return res


def _pillar_spec(md, spec):
    """A pillar map worth checking: the project has pillars.md and the map names a train or a moment."""
    return bool(isinstance(spec, dict) and (spec.get("trains") or spec.get("moments"))
                and os.path.isfile(os.path.join(md, "pillars.md")))


# -- at write time (TH1) ---------------------------------------------------------------------------------------------

def place_new(md, entry):
    """TH1 (the owner, 2026-12-12: "themes are added by the memory flow"): `ledger decide|observe` places the new entry in
    the theme whose words its own words share most, under no principle until the next pass puts it under one (or makes
    one). -> the theme's name, or "uncategorized" (no theme shares a word: `ledger group status` shows it)."""
    led = _led()
    themes = led.load_themes(md)
    if not principles(themes):
        return "uncategorized (no grouping yet)"
    words = led.text_words("%s %s %s" % (entry.get("summary"), entry.get("quote"), entry.get("theme")))
    best, score = None, 0
    for t in themes:
        sc = len(words & t["words"])
        if sc > score:
            best, score = t, sc
    if best is None:
        return "uncategorized"
    eid = entry["id"]

    def fn(ts):
        for t in ts:
            if t["name"] == best["name"] and eid not in t["loose"]:
                t["loose"].append(eid)
        return ""
    _edit_themes(md, fn)
    return best["name"]


# -- the passes that follow ---------------------------------------------------------------------------------------

def regroup_limits(root=None):
    c = (_common.config(root).get("memory") or {}).get("regroup") or {}
    return int(c.get("entries") or REGROUP_ENTRIES), int(c.get("sessions") or REGROUP_SESSIONS)


def last_pass(md):
    rows = [r for r in read_log(md) if r.get("kind") == "pass"]
    return rows[-1] if rows else None


# signal: measured 2026-12-12 on the 19 sessions whose usage rows log breaches: each rule was broken in 2 sessions
# (noise: R22, D8, D18, D20) or in 7 to 13 (repeats: F60, D12, R34, D9, D19), none in 3 to 6; 3 sits in that gap
BREACH_SESSIONS = 3


def usage_rows(root, since):
    """The usage ledger's rows (branch kit-usage) recorded since `since`, or None when it cannot be read."""
    day = str(since or "")[:DATE]
    r = _common.git("ls-tree", "--name-only", "origin/kit-usage", "usage/", cwd=root)
    if r.returncode:
        return None
    rows = []
    for f in r.stdout.split():
        if os.path.basename(f)[:DATE] < day:
            continue
        for ln in _common.git("show", "origin/kit-usage:%s" % f, cwd=root).stdout.splitlines():
            try:
                row = json.loads(ln)
            except ValueError:
                continue
            if str(row.get("recorded_at") or "") >= str(since or ""):
                rows.append(row)
    return rows


def broken(themes, rows):
    """{principle id: {"sessions": n, "rules": {rule id: sessions}}}: the sessions that broke a principle's rules (the
    breaches the transcript hook logs, R21). A principle is measured by its rules' breaches (orch3-ds1-checks)."""
    of = placed(themes)
    out = {}
    for row in rows or []:
        hit = {}
        for b in row.get("breaches") or []:
            pid = of.get(str(b.get("rule_id") or ""))
            if pid:
                hit.setdefault(pid, set()).add(b["rule_id"])
        for pid, rules in hit.items():
            d = out.setdefault(pid, {"sessions": 0, "rules": {}})
            d["sessions"] += 1
            for r in rules:
                d["rules"][r] = d["rules"].get(r, 0) + 1
    return out


def due(md, root=None, sessions=None, rows=None):
    """Is a pass due? -> {due, why, new: [ids], sessions, limits}. `sessions`: counted since the last pass (None:
    read from the usage ledger)."""
    led = _led()
    lim_e, lim_s = regroup_limits(root)
    lp = last_pass(md)
    asked = proposed_ids(md)            # a rule a proposal names waits on the owner, not on another pass
    new = [i for i in unplaced(md, led) if i not in asked]
    if lp is None:
        return {"due": True, "why": "no pass yet", "new": new, "sessions": None, "limits": [lim_e, lim_s], "broken": {}}
    if rows is None and root:
        try:
            rows = usage_rows(root, lp["at"])
        except (ValueError, OSError):
            rows = None
    if sessions is None and rows is not None:
        sessions = len(rows)
    waiting = {p.get("principle") for p in proposals(md).values() if p["state"] == "proposed"}
    hurt = {pid: d for pid, d in broken(led.load_themes(md), rows).items()
            if d["sessions"] >= BREACH_SESSIONS and pid not in waiting}
    why = []
    if hurt:
        why.append("; ".join("%s's rules broken in %d sessions (%s)" % (pid, d["sessions"], ", ".join(sorted(d["rules"])))
                             for pid, d in sorted(hurt.items())))
    if len(new) >= lim_e:
        why.append("%d new entries (>= %d)" % (len(new), lim_e))
    if sessions is not None and sessions >= lim_s and new:
        why.append("%d sessions since the last pass (>= %d)" % (sessions, lim_s))
    return {"due": bool(why), "why": "; ".join(why) or "%d new of %d, %s sessions of %d" % (len(new), lim_e, sessions, lim_s),
            "new": new, "sessions": sessions, "limits": [lim_e, lim_s], "broken": hurt}


def change_key(ch):
    """The same change, however it is worded twice: what a veto holds."""
    kind = ch.get("change")
    if kind == "fit":
        return "fit:%s:%s" % (ch.get("entry"), ch.get("principle"))
    if kind == "new":
        return "new:%s:%s" % (" ".join(str(ch.get("theme") or "").lower().split()), ",".join(sorted(ch.get("entries") or [])))
    w = " ".join(re.findall(r"[a-z0-9]+", str(ch.get("wording") or "").lower()))
    return "reword:%s:%s" % (ch.get("principle"), hashlib.sha1(w.encode("utf-8")).hexdigest()[:12])


def proposals(md):
    """{G<n>: proposal row with its latest state (proposed | kept | vetoed) and `by`}."""
    out = {}
    for r in read_log(md):
        if r.get("kind") == "proposal":
            out[r["id"]] = dict(r, state="proposed")
        elif r.get("kind") == "answer" and r.get("id") in out:
            out[r["id"]].update(state=r["state"], by=r.get("by", ""), why=r.get("why", ""), answered_at=r.get("at", ""))
    return out


def proposed_ids(md):
    """The entries a proposal names (open or answered): a pass already looked at them."""
    out = set()
    for p in proposals(md).values():
        if p.get("entry"):
            out.add(p["entry"])
        out |= set(p.get("entries") or [])
    return out


def vetoed_keys(md):
    return {p["key"] for p in proposals(md).values() if p["state"] == "vetoed"}


def _check_change(ch, themes, entries, new_ids):
    kind = ch.get("change")
    pids = {p["id"]: (tn, p) for tn, p in principles(themes)}
    if kind not in CHANGES:
        return "change is fit, new or reword, not %r" % kind
    if kind == "fit":
        if ch.get("entry") not in entries:
            return "fit %s: no active entry" % ch.get("entry")
        if ch.get("principle") not in pids:
            return "fit %s: no principle %s" % (ch.get("entry"), ch.get("principle"))
    elif kind == "new":
        if not [t for t in themes if t["name"].lower() == str(ch.get("theme") or "").lower()]:
            return "new: no theme %r" % ch.get("theme")
        if not load_ok(ch.get("load")) or not str(ch.get("wording") or "").strip():
            return "new: load start|topic and a wording"
        bad = [i for i in ch.get("entries") or [] if i not in entries]
        if bad or not ch.get("entries"):
            return "new: entries %s are not active ones" % (", ".join(bad) or "(none)")
        if not set(ch["entries"]) & set(new_ids):
            return "new: a new principle holds at least one new entry"
    else:
        if ch.get("principle") not in pids or not str(ch.get("wording") or "").strip():
            return "reword: an existing principle and its new wording"
    return ""


def propose(md, changes, model=""):
    """A later pass: the subagent's changes for the new entries -> proposals G<n> the owner keeps or vetoes. A change
    he vetoed before is dropped, never proposed again; one already open is not proposed twice.
    -> {ok, proposed: [ids], dropped: [(key, why)], errors}."""
    led = _led()
    themes = led.load_themes(md)
    entries = placeable(md, led)
    new_ids = unplaced(md, led)
    have = proposals(md)
    veto, open_ = vetoed_keys(md), {p["key"] for p in have.values() if p["state"] == "proposed"}
    n = max([int(i[1:]) for i in have if i[1:].isdigit()] or [0])
    res = {"ok": True, "proposed": [], "dropped": [], "errors": []}
    for ch in changes if isinstance(changes, list) else []:
        why = _check_change(ch, themes, entries, new_ids)
        if why:
            res["errors"].append(why)
            continue
        key = change_key(ch)
        if key in veto:
            res["dropped"].append([key, "vetoed before"])
            continue
        if key in open_:
            res["dropped"].append([key, "already proposed"])
            continue
        n += 1
        row = {k: ch[k] for k in ("change", "entry", "principle", "theme", "load", "wording", "entries") if k in ch}
        row.update(at=_now(), kind="proposal", id="G%d" % n, key=key, model=str(model or ""))
        _append(md, row)
        open_.add(key)
        res["proposed"].append(row["id"])
    res["ok"] = not res["errors"]
    if res["ok"]:                     # a pass that failed resets no count: `due` still says it is due
        _append(md, {"at": _now(), "kind": "pass", "full": False, "model": str(model or ""), "proposed": res["proposed"],
                     "entries": sorted(entries)})
    return res


def _edit_themes(md, fn):
    """Re-read themes.md, apply fn(themes) to its parsed form, and write it back (validated against the ledger)."""
    led = _led()
    themes = led.load_themes(md)
    groups = {"themes": [{"name": t["name"], "words": sorted(t["words"]), "loose": list(t.get("loose") or []),
                          "principles": [dict(p, entries=list(p["entries"])) for p in t.get("principles") or []]}
                         for t in themes]}
    err = fn(groups["themes"])
    if err:
        return err
    _write_themes(md, led, groups["themes"], placeable(md, led))
    return ""


def _write_themes(md, led, themes, entries):
    """themes.md, and LF2: where the memory keeps one file per entry, the members on the entries (only an entry whose
    place changes is rewritten) and themes.md only when its own text changes (a placed entry leaves it as it was)."""
    split = hasattr(led, "uses_dir") and led.uses_dir(md)
    if split:
        led.set_members(md, themes)
    text = render(themes, entries, members=not split)
    p = _themes_path(md, led)
    try:
        with open(p, encoding="utf-8") as fh:
            if fh.read() == text:
                return
    except OSError:
        pass
    with open(p, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def _apply_change(md, p):
    def fn(themes):
        allp = {x["id"]: x for t in themes for x in t["principles"]}
        moved = [p["entry"]] if p["change"] == "fit" else list(p.get("entries") or [])
        for t in themes:
            t["loose"] = [i for i in t.get("loose") or [] if i not in moved]
        if p["change"] == "fit":
            for x in allp.values():
                if p["entry"] in x["entries"]:
                    x["entries"].remove(p["entry"])
            allp[p["principle"]]["entries"].append(p["entry"])
        elif p["change"] == "reword":
            allp[p["principle"]]["wording"] = p["wording"]
        else:
            t = next(t for t in themes if t["name"].lower() == p["theme"].lower())
            nid = "T%d" % (max([int(i[1:]) for i in allp] or [0]) + 1)
            for x in allp.values():
                x["entries"] = [i for i in x["entries"] if i not in p["entries"]]
            t["principles"].append({"id": nid, "load": p["load"], "wording": p["wording"], "entries": list(p["entries"])})
            p["made"] = nid
        return ""
    return _edit_themes(md, fn)


def answer(md, gid, state, by="", why=""):
    """The owner's keep (`ledger confirm G<n> --by`) or veto (`ledger veto G<n>`) of a proposal; a kept one is
    applied to themes.md. -> {ok, id, state} or {ok: False, error}."""
    p = proposals(md).get(gid)
    if not p:
        return {"ok": False, "error": "%s is no grouping proposal" % gid}
    if p["state"] != "proposed":
        return {"ok": False, "error": "%s was %s already (%s)" % (gid, p["state"], p.get("by") or "no id")}
    if state == "kept":
        err = _apply_change(md, p)
        if err:
            return {"ok": False, "error": err}
    row = {"at": _now(), "kind": "answer", "id": gid, "state": state, "by": str(by or ""), "why": " ".join(str(why or "").split())}
    if p.get("made"):
        row["made"] = p["made"]
    _append(md, row)
    return {"ok": True, "id": gid, "state": state, "change": p["change"], "made": p.get("made", "")}


# -- pillars at meta moments (task item 4) ------------------------------------------------------------------------

def apply_pillars(md, spec, dry=False):
    """The same pass's pillars: {trains: {train: pillar}, moments: {moment: [pillar]}} written onto pillars.md
    (`- trains:` and `- moments:` lines). -> {ok, trains, moments} or {ok: False, errors}."""
    from kitcore import pillars as _pillars
    data = _pillars.load(md)
    if data is None:
        return {"ok": False, "errors": ["no pillars.md"]}
    ids = {p["id"] for p in data["pillars"]}
    errs = []
    trains = spec.get("trains") or {}
    moments = spec.get("moments") or {}
    for t, pil in trains.items():
        if pil not in ids:
            errs.append("train %s: no pillar %s" % (t, pil))
    for m, pils in moments.items():
        if m not in MOMENTS:
            errs.append("moment %s: one of %s" % (m, ", ".join(MOMENTS)))
        errs += ["moment %s: no pillar %s" % (m, x) for x in pils if x not in ids]
    if errs or dry:
        return {"ok": not errs, "errors": errs}
    for p in data["pillars"]:
        p["trains"] = ", ".join(sorted(t for t, pil in trains.items() if pil == p["id"]))
        p["moments"] = ", ".join(m for m in MOMENTS if p["id"] in (moments.get(m) or []))
    _pillars.save(md, data)
    return {"ok": True, "trains": len(trains), "moments": {m: list(v) for m, v in moments.items()}}


def for_moment(md, moment):
    """The pillars that load at this meta moment (adding a feature, brainstorming, starting a job, checking intent)."""
    from kitcore import pillars as _pillars
    data = _pillars.load(md) or {"pillars": []}
    return [p for p in data["pillars"] if moment in [x.strip() for x in str(p.get("moments") or "").split(",")]]


# -- the subagent's brief -----------------------------------------------------------------------------------------

def brief(md, trains=(), root=None):
    """What the distiller reads: the entries, the grouping so far, the vetoed changes, and the exact output to write."""
    led = _led()
    entries = placeable(md, led)
    themes = led.load_themes(md)
    first = not principles(themes)
    new = unplaced(md, led)
    L = ["# Distiller brief (%s pass)" % ("first" if first else "later"), ""]
    L.append("## Entries (%d active)" % len(entries))
    for i, e in entries.items():
        mark = " NEW" if (not first and i in new) else ""
        L.append("- %s (%s)%s: %s" % (i, e["kind"], mark, " ".join(str(e.get("summary") or "").split())[:200]))
    if not first:
        L += ["", "## The grouping so far"]
        for t in themes:
            L.append("- theme %s (words: %s)" % (t["name"], ", ".join(sorted(t["words"]))))
            for p in t["principles"]:
                L.append("  - %s (%s): %s [%s]" % (p["id"], p["load"], p["wording"], ", ".join(p["entries"])))
        d = due(md, root=root)
        if d.get("broken"):
            L += ["", "## Broken since the last pass (its rules' breaches, read from the transcripts): reword the "
                  "principle so the rules under it are followed, or split it"]
            L += ["- %s: broken in %d sessions (%s)" % (pid, x["sessions"], ", ".join(
                "%s x%d" % (r, n) for r, n in sorted(x["rules"].items()))) for pid, x in sorted(d["broken"].items())]
        hist = [p for p in proposals(md).values() if p["state"] != "proposed"]
        if hist:
            L += ["", "## The owner's answers so far (a vetoed change is never proposed again as it was; read why before "
                  "proposing another for the same principle)"]
            for p in sorted(hist, key=lambda x: int(x["id"][1:])):
                L.append("- %s %s %s: %s%s (%s)" % (p["id"], p["state"], p["change"], p.get("entry") or p.get("principle")
                                                  or p.get("theme"), (": \"%s\"" % p["wording"]) if p.get("wording") else "",
                                                  ("why: " + p["why"]) if p.get("why") else "no reason given"))
    from kitcore import pillars as _pillars
    pdata = _pillars.load(md) or {"pillars": []}
    if pdata["pillars"]:
        L += ["", "## Pillars"] + ["- %s: %s" % (p["id"], p.get("means") or p["name"]) for p in pdata["pillars"]]
    if trains:
        L += ["", "## Trains"] + ["- %s: %s" % (t, g) for t, g in trains]
    L += ["", "## Write"]
    if first:
        L.append("One JSON object: {\"themes\": [{\"name\", \"words\": [topic words], \"principles\": [{\"id\": \"T<n>\", "
                 "\"load\": \"start\"|\"start:<role>\"|\"topic\", \"wording\": one sentence, \"entries\": [ids]}]}], \"pillars\": "
                 "{\"trains\": {train: pillar}, \"moments\": {\"feature\"|\"brainstorm\"|\"job-start\"|\"intent-check\": "
                 "[pillars]}}} (\"pillars\" only when Pillars are listed above). %d-%d themes, %d-%d principles each, every entry above under exactly one principle. "
                 "A principle is one sentence its rules read as cases of. `start` only for what every session needs before its first action, `start:orchestrator` (or another role: %s) for what "
                 "that role alone needs before it; the rest `topic`."
                 % (THEMES[0], THEMES[1], PER_THEME[0], PER_THEME[1], ", ".join(ROLES)))
    else:
        L.append("One JSON list of changes, one for each NEW entry and a reword for each broken principle: {\"change\": \"fit\", \"entry\", \"principle\"} | "
                 "{\"change\": \"new\", \"theme\", \"load\", \"wording\", \"entries\"} | {\"change\": \"reword\", "
                 "\"principle\", \"wording\"} (a reword when the new rules no longer fit the principle's words).")
    return "\n".join(L) + "\n"


def status_lines(md, root=None):
    """`kit.py ledger group status`: the grouping, what is uncategorized, what waits for the owner, whether a pass is due."""
    led = _led()
    themes = led.load_themes(md)
    ps = principles(themes)
    out = ["grouping: %d themes, %d principles (%d start), %d entries placed" % (
        len([t for t in themes if t.get("principles")]), len(ps), sum(1 for _, p in ps if p["load"].startswith("start")),
        len(placed(themes)))]
    un = unplaced(md, led)
    out.append("uncategorized: %s" % (", ".join(un) if un else "none"))
    for gid, p in sorted(proposals(md).items(), key=lambda kv: int(kv[0][1:])):
        if p["state"] == "proposed":
            out.append("waits for the owner: %s %s %s: keep `kit.py ledger confirm %s --by <his yes>`, veto `kit.py "
                       "ledger veto %s`" % (gid, p["change"], p.get("entry") or p.get("principle") or p.get("theme"), gid, gid))
    d = due(md, root=root)
    out.append("next pass: %s (%s)" % ("due" if d["due"] else "not due", d["why"]))
    return out


# -- the one command (the owner, 2026-12-12: "Will the prompt be turned into a single command ... Like resume is for
# roles ?") --------------------------------------------------------------------------------------------------------

def run_lines(md, root=None, out_dir=None, trains=()):
    """`kit.py ledger group run`: whether a pass is due and, when it is, the brief written to a file and the exact
    command that takes the answer. The distiller's whole prompt is this one command, on every platform."""
    d = due(md, root=root)
    if not d["due"]:
        return ["grouping: not due (%s)" % d["why"]], 3
    import tempfile
    out_dir = out_dir or tempfile.mkdtemp(prefix="kit-group-")
    os.makedirs(out_dir, exist_ok=True)
    first = not principles(_led().load_themes(md))
    bp = os.path.join(out_dir, "brief.md")
    with open(bp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(brief(md, trains=trains, root=root))
    ans = os.path.join(out_dir, "groups.json" if first else "changes.json")
    act = "apply" if first else "propose"
    return ["grouping: due (%s), %s pass" % (d["why"], "first" if first else "later"),
            "1. read %s whole" % bp,
            "2. write what its `## Write` asks to %s" % ans,
            "3. python3 -I .kit/kit.py ledger group %s --file %s --model <your model>" % (act, ans),
            "4. errors: fix the JSON and run 3 again, at most twice; never edit themes.md or the ledger by hand, never "
            "commit",
            "report one line: `grouping: <N> themes, <M> principles (<S> start), <E> entries` | `grouping: proposed <ids>` "
            "| `grouping: FAILED <the last error>`"], 0


def brief_lines(md, root=None):
    """The orchestrator's brief (every platform): a pass that is due, and the changes that wait for the owner."""
    led = _led()
    if led is None or not (led.has_ledger(md) if hasattr(led, "has_ledger") else os.path.isfile(led.ledger_path(md))):
        return []
    out = []
    d = due(md, root=root)
    if d["due"]:
        out.append("- Grouping: a pass is due (%s): a subagent (model: haiku or flash) with the prompt `python3 -I "
                   ".kit/kit.py ledger group run`, and nothing else" % d["why"])
    wait = [g for g, p in proposals(md).items() if p["state"] == "proposed"]
    if wait:
        out.append("- Grouping: %d change(s) wait on the owner (%s): keep `kit.py ledger confirm <G> --by <his yes>`, "
                   "veto `kit.py ledger veto <G>`" % (len(wait), ", ".join(wait[:6])))
    return out
