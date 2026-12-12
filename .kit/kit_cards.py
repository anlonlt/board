#!/usr/bin/env python3
"""kit cards: the board's "Where we are" card (posts/_dashboard) and its trains (posts/_trains), built, never hand-written.

    python3 -I .kit/kit_cards.py [--board DIR] [--write /tmp/kit-dashboard.json] [--trains /tmp/kit-trains.json] [--now ISO]

TRAINS (the owner, 2026-11-20: "shouldn't trains be built automatically, since it's integrated into the where we are
card?"): one train per project, its root the project (part `P-<id>`, its post the import's `P-<id>`); under it every
board post that names the project in `train` (each part's post carries `train: "<project id>"`, and `parent: "<part>"`
when it continues another part). A part's state comes from its post: column `done` or a status
"done ..." -> done (never running), status "closed ..." -> closed, "held" / "on hold" / "paused" -> held,
`question`/`todo` -> you, else running while `status` says "in progress", else idle. Its prompt: `docs/prompts/<part>*.md` when one exists.
DIR is a folder of posts as `ArtifactData` `list` `posts` saves them (`DIR/posts/<id>.json`), or the board's git
copy (`../<project>-board-mirror/board`). Each dashboard row names its train, so a tap on the row opens it.

One row per workstream, from .story/state/<id>.md: its `# title`, `Next:`, `Priority:`, and an optional `## Steps`
section ("- [x] done step" / "- [ ] step to come"; without it the steps are just the next one). A row is `you` when
.story/awaits.md has a line "- [<id>] ..." (those lines go into its note), else `ready` with a next step, `done`
when every step is ticked, `idle` otherwise: the page's own states. Rows go most urgent first. Then: `ArtifactData` `set`, collection
"posts", doc_id "_dashboard", `file_path` the written file (with `if_version` when it exists). The page shows it as
the card at the top; a tap on a row opens its post `P-<id>` (the import's) when there is one.
(The "Waiting for you" card is left out on purpose: what waits on the owner shows as the rows' `waits` mark and as
`question` posts.)
"""
import argparse
import glob
import json
import os
import tempfile
import re
import sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEYS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


def memory_dir(root=ROOT):
    try:
        with open(os.path.join(root, ".kit", "config.json"), encoding="utf-8") as fh:
            md = json.load(fh).get("kit", {}).get("memory_dir")
        if md:
            return os.path.join(root, md)
    except (OSError, ValueError):
        pass
    if os.path.isdir(os.path.join(root, ".story")):
        return os.path.join(root, ".story")
    if os.path.isdir(os.path.join(root, ".board", "memory")):
        return os.path.join(root, ".board", "memory")
    return os.path.join(root, ".story")


def _clean_title(raw_title, wid):
    m = re.match(r"^State\s*[—–\-:]\s*(.+)$", raw_title.strip(), re.I)
    if m:
        cleaned = m.group(1).strip()
        if cleaned and cleaned == cleaned.lower():
            cleaned = cleaned.replace("-", " ").capitalize()
        return cleaned or wid
    return raw_title.strip() or wid


def _section_text(text, heading_pattern):
    m = re.search(r"^##\s+" + heading_pattern + r"\s*$(.*?)(?=^## |\Z)", text, re.S | re.M | re.I)
    return m.group(1).strip() if m else ""


def _first_paragraph(section):
    if not section:
        return ""
    paras = []
    cur = []
    for line in section.splitlines():
        s = line.strip()
        if not s:
            if cur:
                paras.append(" ".join(cur))
                cur = []
        else:
            cur.append(re.sub(r"^[-*]\s+", "", s) if not cur else s)
    if cur:
        paras.append(" ".join(cur))
    return paras[0] if paras else ""


# signal: the card shows the step's title, cut at 120 characters; the post holds the whole of it
def _step_summary(nxt, max_len=120):
    if len(nxt) <= max_len:
        return nxt
    # Prefer first sentence/clause if concise
    m = re.match(r"^(.{15," + str(max_len) + r"}?)(?:\.\s|;\s)", nxt)
    if m:
        return m.group(1).strip()
    return nxt[: max_len - 3].rstrip() + "..."


_IDLE_NEXT_RE = re.compile(r"^(?:nothing\s+waits|none\s+queued|waiting:\s*nothing|held\b)", re.I)
_PLACEHOLDER_STEPS = {"next step", "later", "tbd", "todo", "none", ""}


def row(path, awaits):
    wid = os.path.basename(path)[:-3]
    text = open(path, encoding="utf-8").read()
    raw_title = next((l[2:].strip() for l in text.splitlines() if l.startswith("# ")), wid)
    title = _clean_title(raw_title, wid)
    nxt = next((l[5:].strip() for l in text.splitlines() if l.startswith("Next:")), "")
    if not nxt:
        nxt = _first_paragraph(_section_text(text, r"Next(?:\s+step)?"))
    if not nxt:
        nxt = _first_paragraph(_section_text(text, r"Where\s+it\s+stands"))
    m = re.search(r"^Priority:\s*([123])", text, re.M | re.I)
    prio = int(m.group(1)) if m else 2
    steps, done = [], 0
    sm = re.search(r"^## Steps\s*$(.*?)(?=^## |\Z)", text, re.S | re.M | re.I)
    if sm:
        for l in sm.group(1).splitlines():
            x = re.match(r"\s*- \[( |x|X)\]\s*(.+)", l)
            if x:
                steps.append(x.group(2).strip())
                done += x.group(1) != " "
    if not steps:
        done_sec = _section_text(text, r"Done")
        if done_sec:
            for l in done_sec.splitlines():
                x = re.match(r"\s*[-*]\s+(?:\[[xX]\]\s*)?(.+)", l)
                if x:
                    steps.append(x.group(1).strip())
                    done += 1
        if nxt:
            steps.append(_step_summary(nxt))
        elif not steps:
            steps = ["next step"]
    mine = [l[len("- [%s]" % wid):].strip() for l in awaits.splitlines() if l.startswith("- [%s]" % wid)]
    bm = re.search(r"^Blocked by:\s*(.+)$", text, re.M | re.I)
    blockers = [b.strip() for b in bm.group(1).split(",") if b.strip() and b.strip().lower() != "none"] if bm else []
    # the page's states (CHIP/ORDER in board.html): you (waits on the owner), blocked, running, ready, idle, done
    if mine:
        state = "you"
    elif blockers:
        state = "blocked"
    elif steps and done == len(steps):
        state = "done"
    elif nxt and not _IDLE_NEXT_RE.match(nxt):
        state = "ready"
    else:
        state = "idle"
    note = ("Next: " + nxt) if nxt else ""
    if blockers:
        note += "\n- Blocked by: " + ", ".join(blockers)
    if mine:
        note += "".join("\n- Waits on you: " + m for m in mine)
    out = {"key": wid, "name": title, "steps": steps, "at": min(done, len(steps) - 1), "state": state,
           "note": note.strip(), "post": "P-" + wid, "train": "P-" + wid}
    out["_explicit_steps"] = bool(sm)
    out["_next"] = _step_summary(nxt) if nxt else ""
    if blockers:
        out["blocked_by"] = blockers
    return prio, out


def _artifact_prefix(root=ROOT):
    env_pre = os.environ.get("KIT_ARTIFACT_PREFIX")
    if env_pre is not None:
        pre = env_pre.strip()
        return (pre.rstrip("/") + "/") if pre else ""
    try:
        with open(os.path.join(root, ".kit", "config.json"), encoding="utf-8") as fh:
            cfg = json.load(fh)
        a = (cfg.get("kit") or {}).get("artifact")
        if isinstance(a, dict):
            pre = a.get("prefix")
            if pre is None and a.get("repo"):
                pre = "repos/%s/" % re.sub(r"[^a-z0-9_-]+", "-", str(a["repo"]).lower()).strip("-")
            if pre:
                return str(pre).strip().rstrip("/") + "/"
    except (OSError, ValueError):
        pass
    return ""


def _posts_dir(board_dir, prefix=None, root=ROOT):
    if not board_dir:
        return ""
    pre = _artifact_prefix(root) if prefix is None else (str(prefix).strip().rstrip("/") + "/" if str(prefix).strip() else "")
    if pre:
        prefixed = os.path.join(board_dir, *pre.strip("/").split("/"), "posts")
        if os.path.isdir(prefixed):
            return prefixed
        # If ArtifactData wrote into a repos/ tree under board_dir, never silently fall back to bare posts/.
        if os.path.isdir(os.path.join(board_dir, "repos")):
            return prefixed
        # If bare posts/ does not exist either, report the expected prefixed directory.
        bare = os.path.join(board_dir, "posts")
        if not os.path.isdir(bare):
            return prefixed
    return os.path.join(board_dir, "posts")


def _dashboard_path(board_dir, prefix=None, root=ROOT):
    if not board_dir:
        return None
    pdir = _posts_dir(board_dir, prefix=prefix, root=root)
    cand = os.path.join(pdir, "_dashboard.json")
    if os.path.isfile(cand):
        return cand
    return None


def existing_dashboard_rows(board_dir, prefix=None, root=ROOT):
    if not board_dir:
        return []
    dash_path = _dashboard_path(board_dir, prefix=prefix, root=root)
    if not dash_path:
        return []
    try:
        doc = json.load(open(dash_path, encoding="utf-8"))
    except (OSError, ValueError):
        return []
    if isinstance(doc, dict):
        rows = doc.get("rows")
        if isinstance(rows, list):
            return rows
        data = doc.get("data")
        if isinstance(data, dict) and isinstance(data.get("rows"), list):
            return data["rows"]
    return []


def is_placeholder_row(r):
    name = str(r.get("name") or "").strip()
    if re.match(r"^State\s*[—–\-:]", name, re.I):
        return True
    steps = [str(s).strip().lower() for s in (r.get("steps") or [])]
    if not steps or all(s in _PLACEHOLDER_STEPS for s in steps):
        return True
    return False


def check_safety(board_dir, new_rows, force=False, prefix=None, posts_count=None, root=ROOT):
    if force or not board_dir:
        return None
    dash_path = _dashboard_path(board_dir, prefix=prefix, root=root)
    existing = existing_dashboard_rows(board_dir, prefix=prefix, root=root)
    if existing:
        if len(new_rows) == 0:
            extra = " (0 posts read in %s)" % _posts_dir(board_dir, prefix=prefix, root=root) if posts_count == 0 else ""
            return (
                "SAFETY REFUSAL: existing _dashboard in %s has %d rows; refusing to write 0 rows%s "
                "(pass --force to override)" % (board_dir, len(existing), extra)
            )
        placeholders = sum(1 for r in new_rows if is_placeholder_row(r))
        if placeholders * 2 > len(new_rows):
            return (
                "SAFETY REFUSAL: %d/%d generated rows (>50%%) are generic placeholders while existing "
                "_dashboard in %s has %d rows (pass --force to override)"
                % (placeholders, len(new_rows), board_dir, len(existing))
            )
    if posts_count == 0 and (dash_path or existing):
        return (
            "SAFETY REFUSAL: 0 posts read in %s while existing _dashboard exists (%s); "
            "check prefix/out_dir (pass --force to override)"
            % (_posts_dir(board_dir, prefix=prefix, root=root), dash_path or "existing rows")
        )
    return None


# CL28 / P1.3a: one status vocabulary, kitcore.state (installed beside this file in .kit/kitcore, or kit/kitcore).
FINISHED = ("done", "closed")


def _kitcore_state():
    here = os.path.dirname(os.path.realpath(__file__))
    for cand in (here, os.path.dirname(here)):
        if os.path.isdir(os.path.join(cand, "kitcore")):
            if cand not in sys.path:
                sys.path.insert(0, cand)
            break
    from kitcore import state
    return state


_state = _kitcore_state()


# ---------------------------------------------------------------- V1: owner-facing fields and the view cards
# The owner reads these, never the 150 bookkeeping keys: each post's state in the 5-state language (P12), its stage,
# its pieces and what it waits on; and three small cards across posts (P4: what matters now, the rest one gesture
# away). The board server writes them; nothing here writes.
OWNER_KEYS = ("view_state", "stage", "items", "waits_on")
VIEW_CARDS = ("_now", "_playbook", "_blueprint", "_limits", "_pillars")
GROUP_CAP = 7          # signal: P4 / DESIGN-PRINCIPLES § 12, the owner's rule: at most 7 lines a group, then "N more"
LINE_CAP = 120         # signal: one lead line, cut with an ellipsis (as _step_summary); the post holds the whole of it
NOW_GROUPS = ("you", "default", "running", "later")
ITEM_DONE = ("done", "complete", "completed")
ITEM_OFF = ("drop", "dropped", "removed")


def _cut(s, n=LINE_CAP):
    s = " ".join(str(s or "").split())
    return s if len(s) <= n else s[:n - 1].rstrip() + "…"


def post_items(post):
    """{done, total, now}: the post's pieces (subtasks); a dropped one does not count; `now` is the title of the piece
    being done, else the first one open; None when the post has no pieces."""
    subs = [s for s in (post.get("subtasks") or []) if isinstance(s, dict)]
    subs = [s for s in subs if str(s.get("status") or "").lower() not in ITEM_OFF]
    if not subs:
        return None
    done = [s for s in subs if str(s.get("status") or "").lower() in ITEM_DONE]
    doing = [s for s in subs if str(s.get("status") or "").lower() == "doing"]
    rest = [s for s in subs if s not in done and str(s.get("status") or "").lower() != "planned"]
    cur = (doing or rest or [None])[0]
    return {"done": len(done), "total": len(subs), "now": _cut(cur.get("title"), 80) if cur else ""}


def post_waits_on(post, parts=None):
    """What the post waits on, for the owner: [{kind, ref, text}]. kind: owner (a question for him), hold (held, with
    its reason), step (an `after` part or `blocked_by` post not finished yet). `parts`: {part or post id: post}."""
    if _state.is_closed(post):
        return []
    out, parts = [], parts or {}
    if _state.view(post) in ("you", "default"):
        out.append({"kind": "owner", "ref": "", "text": "your answer"})
    held = post.get("held") if isinstance(post.get("held"), dict) else None
    if held and _state.post_state(post) == "held":
        out.append({"kind": "hold", "ref": str(held.get("by") or ""), "text": _cut(held.get("why"))})
    for ref in list(post.get("after") or []) + list(post.get("blocked_by") or []):
        other = parts.get(str(ref))
        if other is None or not _state.is_closed(other):
            out.append({"kind": "step", "ref": str(ref), "text": _cut((other or {}).get("title") or ref)})
    return out


def owner_fields(post, parts=None):
    """The owner-facing fields of one post: {view_state, stage, items, waits_on} (V1)."""
    stage = str(post.get("stage") or "").strip()
    return {"view_state": _state.view(post), "stage": stage or None, "items": post_items(post),
            "waits_on": post_waits_on(post, parts)}


def apply_owner_fields(post, parts=None):
    """Write the owner fields onto `post` in place; True when one changed (a write that changes nothing stays one)."""
    if not isinstance(post, dict):
        return False
    new = owner_fields(post, parts)
    changed = any(post.get(k) != v for k, v in new.items())
    post.update(new)
    return changed


def parts_index(posts):
    """{part: post, post id: post} over a board's posts, for `waits_on`."""
    idx = {}
    for pid, p in (posts or {}).items():
        if isinstance(p, dict) and not str(pid).startswith("_"):
            idx[str(pid)] = p
            if p.get("part"):
                idx.setdefault(str(p["part"]), p)
    return idx


def _capped(lines):
    return {"lines": lines[:GROUP_CAP], "more": max(0, len(lines) - GROUP_CAP)}


def now_card(posts):
    """`_now`: the open posts by owner state (you, default, running, later), newest first, capped; never a done one."""
    groups = {g: [] for g in NOW_GROUPS}
    open_posts = [(pid, p) for pid, p in (posts or {}).items()
                  if isinstance(p, dict) and not str(pid).startswith("_") and not p.get("removed")]
    open_posts.sort(key=lambda x: str(x[1].get("updated_at") or x[1].get("created_at") or ""), reverse=True)
    idx = parts_index(posts)
    for pid, p in open_posts:
        v = _state.view(p)
        if v not in groups:
            continue
        f = owner_fields(p, idx)
        line = {"id": pid, "title": _cut(p.get("title") or pid), "train": str(p.get("train") or "")}
        if f["items"]:
            line["items"] = "%d/%d" % (f["items"]["done"], f["items"]["total"])
        if f["waits_on"] and v == "later":
            line["why"] = f["waits_on"][0]["text"]
        groups[v].append(line)
    return {"kind": "view_card", "card": "now", "groups": {g: _capped(v) for g, v in groups.items()}}


LEDGER_HEAD = re.compile(r"^## ([A-Z]+\d+[a-z]?) \(([a-z]+), ([a-z]+)\): (.+)$")


def _entry_fields(ledger_text):
    """{id: {theme, check, quote, source}} from each entry's `key: value` lines (the ledger's own format)."""
    out, cur = {}, None
    for line in str(ledger_text or "").splitlines():
        m = LEDGER_HEAD.match(line)
        if m:
            cur = out.setdefault(m.group(1), {})
            continue
        if cur is not None and ":" in line and not line.startswith(("#", "-", " ")):
            k, v = line.split(":", 1)
            if k.strip() in ("theme", "enforced_by", "quote", "source", "subsumes"):
                cur[k.strip()] = v.strip()
    return out


def _open(lines):
    """A capped group whose rest is kept (`rest`), so the page's "N more" opens on tap (progressive disclosure)."""
    g = _capped(lines)
    g["rest"] = lines[GROUP_CAP:]
    return g


def themes_list(text):
    """themes.md's themes: [{name, words, entries}] (M1), in the file's order."""
    out, cur = [], None
    for line in str(text or "").splitlines():
        if line.startswith("## "):
            cur = {"name": _cut(line[3:].strip(), 80), "words": [], "entries": []}
            out.append(cur)
        elif cur is not None and ":" in line:
            k, v = line.split(":", 1)
            if k.strip() in ("words", "entries"):
                cur[k.strip()] = [x.strip() for x in v.split(",") if x.strip()][:40]
    return out


def redo_summary(rows):
    """The redo log (kitcore.redo rows) by cause (fault, kind): times, minutes, tokens and the steps it hit, the costliest
    first; the steps that redid the most."""
    by, steps = {}, {}
    for r in rows or []:
        k = (str(r.get("fault") or "?"), str(r.get("kind") or "?"))
        g = by.setdefault(k, {"fault": k[0], "kind": k[1], "n": 0, "minutes": 0.0, "tokens": 0, "steps": []})
        g["n"] += 1
        g["minutes"] += float(r.get("minutes") or 0)
        g["tokens"] += int(r.get("tokens") or 0)
        st = str(r.get("step") or "")
        if st and st not in g["steps"]:
            g["steps"].append(st)
        if st:
            s = steps.setdefault(st, {"step": st, "n": 0, "minutes": 0.0})
            s["n"] += 1
            s["minutes"] += float(r.get("minutes") or 0)
    causes = sorted(by.values(), key=lambda g: (-g["minutes"], -g["n"]))
    for g in causes:
        g["minutes"] = round(g["minutes"], 1)
        g["steps"] = g["steps"][:GROUP_CAP]
    top = sorted(steps.values(), key=lambda s: (-s["minutes"], -s["n"]))
    for s in top:
        s["minutes"] = round(s["minutes"], 1)
    return {"n": sum(g["n"] for g in causes), "minutes": round(sum(g["minutes"] for g in causes), 1),
            "tokens": sum(g["tokens"] for g in causes), "causes": _open(causes), "steps": _open(top)}


def pillars_card(pillars, view, trains):
    """`_pillars` (V4): the project's live pillars in their order (`pillars`: kitcore.pillars.active rows), what each
    gained in the window by kind (`view`: pillars.pillar_view), and which pillar each train serves (`trains`)."""
    out = []
    for n, p in enumerate(pillars or [], 1):
        got = (view or {}).get(p.get("id")) or {}
        out.append({"id": str(p.get("id") or ""), "n": n, "name": _cut(p.get("name"), 120), "means": _cut(p.get("means"), 200),
                    "owner_rank": p.get("owner_rank") or None, "proposal": str(p.get("proposal") or ""),
                    "modules": [str(m) for m in p.get("modules") or [] if m][:GROUP_CAP],
                    "gained": {k: [_cut(x, 160) for x in got.get(k) or []][:GROUP_CAP] for k in ("strengthens", "repairs", "extends")}})
    return {"kind": "view_card", "card": "pillars", "pillars": out, "trains": {str(k): str(v) for k, v in (trains or {}).items() if v}}


def playbook_card(ledger_text, breaches=None, themes_text="", redo_rows=None, principles=None, proposals=None, unplaced=None):
    """`_playbook`: the ledger's active entries by kind (rule, decision, lesson, ...), capped, from its `## ` heads; and
    V5's four stages of how rules form: failures (the rules broken, from the usage rows: `breaches` {rule id: n}),
    groups (each theme filling 1/3 to 3/3), rules, and checks (an entry with a check, or none: a hollow tick)."""
    groups, fields, entries, proposed = {}, _entry_fields(ledger_text), [], []
    for line in str(ledger_text or "").splitlines():
        m = LEDGER_HEAD.match(line)
        if m and m.group(3) == "proposed":                      # distil's ripe group, waiting on his keep or undo
            proposed.append({"id": m.group(1), "title": _cut(m.group(4)), "theme": _cut((fields.get(m.group(1)) or {}).get("theme"), 80)})
        if m and m.group(3) == "active":
            f = fields.get(m.group(1)) or {}
            chk = [x.strip() for x in str(f.get("enforced_by") or "").split(";") if x.strip()]
            row = {"id": m.group(1), "title": _cut(m.group(4))}
            groups.setdefault(m.group(2), []).append(row)
            entries.append(dict(row, kind=m.group(2), theme=str(f.get("theme") or ""), check=_cut(chk[0], 80) if chk else "",
                                quote=_cut(f.get("quote"), 160), source=_cut(f.get("source"), 60)))
    principled = set()
    for e in entries:
        if e["kind"] == "principle":
            principled.update(x.strip() for x in str((fields.get(e["id"]) or {}).get("subsumes") or "").replace(",", " ").split())
    themes = {}
    for e in entries:
        if e["theme"]:
            themes.setdefault(e["theme"], []).append(e)
    tl = []
    for th, es in themes.items():
        ids = [e["id"] for e in es]
        st = ("learned" if principled & set(ids) else "enforced" if any(e["check"] for e in es)
              else "fix open" if len(es) >= 3 else "watching")
        tl.append({"theme": _cut(th, 80), "n": len(es), "fill": min(len(es), 3), "state": st, "ids": ids[:7]})
    tl.sort(key=lambda g: (-g["n"], g["theme"]))
    fl = sorted(({"id": k, "n": int(v)} for k, v in (breaches or {}).items() if v), key=lambda x: (-x["n"], x["id"]))
    ent = sorted(entries, key=lambda e: (-(breaches or {}).get(e["id"], 0), e["id"]))
    card = {"kind": "view_card", "card": "playbook", "groups": {k: _open(v) for k, v in sorted(groups.items())},
            "stages": {"failures": _open(fl), "groups": _open(tl),
                       "rules": _open([{k: e[k] for k in ("id", "kind", "title", "theme", "quote", "source")} for e in ent]),
                       "checks": _open([{"id": e["id"], "check": e["check"]} for e in ent]),
                       "unchecked": sum(1 for e in entries if not e["check"]), "total": len(entries),
                       "proposed": proposed[:GROUP_CAP]}}
    if themes_text:
        card["themes"] = themes_list(themes_text)
    if principles:                      # DS1: a theme's principles (T<n>) hold the entries; stage 2 shows them
        by_id = {e["id"]: e for e in entries}
        card["principles"] = [{"id": str(p.get("id")), "theme": _cut(p.get("theme"), 80), "load": str(p.get("load") or ""),
                               "wording": _cut(p.get("wording"), 240), "owner": [_cut(q, 200) for q in (p.get("owner") or [])][:2],
                               "entries": [str(x) for x in p.get("entries") or []],
                               "checked": sum(1 for x in p.get("entries") or [] if (by_id.get(x) or {}).get("check"))}
                              for p in principles]
    titles = {e["id"]: e["title"] for e in entries}
    words = {str(p.get("id")): _cut(p.get("wording"), 240) for p in principles or []}
    if proposals:                       # DS1: the distiller's later pass, each kept or vetoed by him (G<n>)
        card["proposals"] = [{"id": str(r.get("id")), "change": str(r.get("change") or ""), "entry": str(r.get("entry") or ""),
                              "entry_title": titles.get(str(r.get("entry") or ""), ""), "principle": str(r.get("principle") or ""),
                              "principle_was": words.get(str(r.get("principle") or ""), ""), "theme": _cut(r.get("theme"), 80),
                              "wording": _cut(r.get("wording"), 300), "at": str(r.get("at") or "")} for r in proposals]
    if unplaced:
        card["unplaced"] = [{"id": x, "title": titles.get(x, "")} for x in unplaced]
    if redo_rows:
        card["redo"] = redo_summary(redo_rows)
    return card


def blueprint_card(rows, churn=None):
    """`_blueprint`: the module index (blueprint.module_index rows) by directory, each module's first doc line, capped.
    B2j (the floor plan): each directory (a room) also carries its size in lines, its module count, its edits in the
    last days (`churn`: {path: commits}) and its biggest module; its lines are the biggest modules first."""
    groups, churn = {}, churn or {}
    for r in rows or []:
        path = str(r.get("path") or "")
        if not path:
            continue
        doc = r.get("doc")
        n = int(r.get("lines") or 0)
        groups.setdefault(os.path.dirname(path) or ".", []).append({"id": path, "title": _cut(doc or path), "lines": n,
                                                                    "churn": int(churn.get(path) or 0)})
    out = {}
    for k, v in sorted(groups.items()):
        v.sort(key=lambda m: -m["lines"])
        g = _capped(v)
        g.update({"size": sum(m["lines"] for m in v), "modules": len(v), "churn": sum(m["churn"] for m in v),
                  "biggest": {"id": v[0]["id"], "lines": v[0]["lines"]} if v else None})
        out[k] = g
    return {"kind": "view_card", "card": "blueprint", "groups": out}


WINDOW_LABELS = {"five_hour": "5-hour", "seven_day": "Weekly", "seven_day_opus": "Weekly Opus",
                 "seven_day_sonnet": "Weekly Sonnet"}


def _window(w):
    name = str(w.get("name") or "")
    used = max(0.0, min(1.0, float(w.get("used") or 0)))
    label = WINDOW_LABELS.get(name) or _cut(name.replace("_", " "), 40)
    return {"name": name, "label": label[:1].upper() + label[1:], "used": round(used, 4), "pct": int(round(100 * used)),
            "resets_at": str(w.get("resets_at") or "")}


def limits_card(readings):
    """`_limits` (V7c): one line per account from limits.readings, with its windows in words and its highest one
    (`top`, the chip's fill); an account with no window is `available` False. Capped like every card."""
    accounts = []
    for key in sorted(readings or {}):
        r = readings[key] if isinstance(readings[key], dict) else {}
        ws = [_window(w) for w in (r.get("windows") or []) if isinstance(w, dict)]
        top = max(ws, key=lambda w: w["used"]) if ws else None
        accounts.append({"key": str(key), "platform": str(r.get("platform") or ""), "account": str(r.get("account") or ""),
                         "available": bool(ws), "seen_at": str(r.get("seen_at") or ""), "source": str(r.get("source") or ""),
                         "top": top, "windows": ws[:GROUP_CAP]})
    accounts.sort(key=lambda a: (not a["available"], -(a["top"] or {}).get("used", 0)))   # the fullest first: a phone shows it
    return {"kind": "view_card", "card": "limits", "accounts": accounts[:GROUP_CAP],
            "more": max(0, len(accounts) - GROUP_CAP)}


def repo_card_id(card_id, repo_id):
    """In all-boards mode an attached repo's card is kept under `<card>@<repo>`, never over another repo's."""
    return "%s@%s" % (card_id, repo_id)


def _load_board_posts(board, prefix=None, root=ROOT):
    posts = {}
    if isinstance(board, dict):
        for k, v in board.items():
            if isinstance(v, dict):
                posts[k] = v
        return posts
    pdir = _posts_dir(board, prefix=prefix, root=root) if board else ""
    for f in glob.glob(os.path.join(pdir, "*.json")) if pdir else []:
        try:
            with open(f, encoding="utf-8") as fh:
                posts[os.path.basename(f)[:-5]] = json.load(fh)
        except (OSError, ValueError):
            pass
    return posts


def resolve_links(posts):
    """Build normalized link edges [{post_id, part, train, parent, title, column, status, priority, session_id, created_at}]
    where a post with `parent` pointing to an existing part/post inherits its `train` automatically."""
    raw = []
    by_part = {}
    by_post = {}
    for pid, p in (posts or {}).items():
        if pid.startswith("_") or p.get("removed"):
            continue
        part = str(p.get("part") or pid)
        train = str(p.get("train") or "").strip()
        if train.startswith("P-"):
            train = train[2:]
        parent = str(p.get("parent") or "").strip()
        item = {
            "post_id": pid,
            "part": part,
            "train": train,
            "parent": parent,
            "title": str(p.get("title") or pid),
            "column": str(p.get("column") or "info"),
            "status": str(p.get("status") or ""),
            "priority": int(p.get("priority")) if str(p.get("priority") or "") in ("1", "2", "3") else 2,
            "session_id": str(p.get("session_id") or ""),
            "created_at": str(p.get("created_at") or ""),
        }
        raw.append(item)
        by_part[part] = item
        by_post[pid] = item

    # Propagate train from parent chain if a post only specified parent
    for _ in range(10):
        changed = False
        for item in raw:
            if not item["train"] and item["parent"]:
                par_key = item["parent"][2:] if item["parent"].startswith("P-") else item["parent"]
                par = by_part.get(item["parent"]) or by_post.get(item["parent"]) or by_part.get(par_key) or by_post.get("P-" + par_key)
                if par and par["train"]:
                    item["train"] = par["train"]
                    changed = True
                elif item["parent"].startswith("P-"):
                    item["train"] = par_key
                    changed = True
        if not changed:
            break

    raw.sort(key=lambda x: (x["created_at"], x["post_id"]))
    return [x for x in raw if x["train"]]


def synthesize_linked_rows(board, existing_rows):
    """Synthesize dashboard rows for trains present in post links that do not have a .story/state/<train>.md file yet."""
    posts = _load_board_posts(board)
    if not posts:
        return []
    links = resolve_links(posts)
    known_trains = {str(r.get("train") or "") for r in existing_rows}
    by_train = {}
    for lk in links:
        t_root = "P-" + lk["train"]
        if t_root in known_trains:
            continue
        by_train.setdefault(lk["train"], []).append(lk)

    synth = []
    for wid in sorted(by_train.keys()):
        t_links = by_train[wid]
        root_pid = "P-" + wid
        root_doc = posts.get(root_pid) or {}
        raw_title = str(root_doc.get("title") or wid.replace("-", " ").capitalize())
        title = _clean_title(raw_title, wid)
        prio = min((lk["priority"] for lk in t_links), default=2)
        steps = []
        done_count = 0
        has_you = False
        has_running = False
        latest_active = None
        for lk in t_links:
            if lk["post_id"] == root_pid and len(t_links) > 1:
                continue
            step_label = _step_summary(lk["title"] or lk["part"], max_len=90)
            steps.append(step_label)
            st = _state.post_state({"column": lk["column"], "status": lk["status"]})
            if st in FINISHED:
                done_count += 1
            elif st == "you":
                has_you = True
                latest_active = lk
            elif st == "running":
                has_running = True
                if not latest_active:
                    latest_active = lk
            else:
                if not latest_active:
                    latest_active = lk
        if not steps:
            steps = [_step_summary(title)]
        if has_you:
            state = "you"
        elif has_running:
            state = "running"
        elif done_count == len(steps):
            state = "done"
        else:
            state = "ready"
        at_idx = min(done_count, len(steps) - 1)
        nxt_label = latest_active["title"] if latest_active else steps[at_idx]
        note = "Next: " + nxt_label
        primary_post = root_pid if root_pid in posts else (latest_active["post_id"] if latest_active else t_links[-1]["post_id"])
        synth.append((prio, {
            "key": wid,
            "name": title,
            "steps": steps,
            "at": at_idx,
            "state": state,
            "note": note,
            "post": primary_post,
            "train": root_pid,
        }))
    return synth


def build_trains(board, rows, now):
    posts = _load_board_posts(board)
    prompts = sorted(glob.glob(os.path.join(ROOT, "docs", "prompts", "*.md")))
    out, by = [], {}
    for r in rows:
        root = {"part": r["train"], "parent": "", "also": [], "children": [], "post": r["post"] if r["post"] in posts else "",
                "prompt": "", "session": "", "state": {"you": "you", "done": "done"}.get(r["state"], "idle"), "store": []}
        out.append(root)
        by[root["part"]] = root
    links = resolve_links(posts)
    for lk in links:
        pid = lk["post_id"]
        p = posts.get(pid) or {}
        part = lk["part"]
        root = "P-" + lk["train"]
        if root not in by:
            root_row = {"part": root, "parent": "", "also": [], "children": [], "post": root if root in posts else pid,
                        "prompt": "", "session": "", "state": "idle", "store": []}
            out.append(root_row)
            by[root] = root_row
        if part == root:
            by[root]["post"] = pid
            by[root]["state"] = _state.post_state(p)
            continue
        parent = str(lk["parent"] or root)
        row = {"part": part, "parent": parent if parent in by else root, "also": [], "children": [], "post": pid,
               "prompt": next((os.path.relpath(x, ROOT) for x in prompts if os.path.basename(x).startswith(part)), ""),
               "session": p.get("session_id") or "", "state": _state.post_state(p), "store": []}
        out.append(row)
        by[part] = row
    for row in out:
        if row["parent"] and row["parent"] in by:
            if row["part"] not in by[row["parent"]]["children"]:
                by[row["parent"]]["children"].append(row["part"])
    for row in out:  # a root runs while one of its parts does
        if not row["parent"] and row["state"] not in ("you", "done") and any(by[c]["state"] == "running" for c in row["children"]):
            row["state"] = "running"
    return {"title": "Trains", "column": "info", "rows": out, "updated_at": now, "created_at": now}


def steps_from_train(r, links_by_train):
    """A workstream with a state file but no `## Steps` section: its steps are its train's parts on the board, in
    order (done ones first, then the ones still open), then its Next if it is not one of them. So "Where we are"
    shows the same sequence as the train (the owner, 2026-11-22: "why doesn't Where we are follow the trains?").
    Say it once: the train is the plan (the orchestrator's task list puts every step on it), so when the train has
    steps they win over a state file's `## Steps`, which is only the fallback for a workstream with no step yet."""
    wid = str(r.get("train") or "")[2:]
    parts = [lk for lk in links_by_train.get(wid, []) if lk["post_id"] != "P-" + wid]
    if not parts:
        return r
    done = [lk for lk in parts if _state.post_state({"column": lk["column"], "status": lk["status"]}) in FINISHED]
    open_ = [lk for lk in parts if lk not in done]
    steps = [_step_summary(lk["title"] or lk["part"], max_len=90) for lk in done + open_]
    nxt = r.get("_next") or ""
    if nxt and nxt not in steps:
        steps.append(nxt)
    r["steps"] = steps
    r["at"] = min(len(done), len(steps) - 1)
    if any(_state.post_state({"column": lk["column"], "status": lk["status"]}) == "running" for lk in open_) and r.get("state") in ("ready", "idle"):
        r["state"] = "running"
    return r


def build(now, board=None):
    sd = memory_dir(ROOT)
    aw = os.path.join(sd, "awaits.md")
    awaits = open(aw, encoding="utf-8").read() if os.path.exists(aw) else ""
    scored_rows = [row(p, awaits) for p in sorted(glob.glob(os.path.join(sd, "state", "*.md")))]
    if board:
        existing_only = [r for _, r in scored_rows]
        scored_rows.extend(synthesize_linked_rows(board, existing_only))
    rows = [r for _, r in sorted(scored_rows, key=lambda x: x[0])]
    if board:
        by_train = {}
        for lk in resolve_links(_load_board_posts(board)):
            by_train.setdefault(lk["train"], []).append(lk)
        rows = [steps_from_train(r, by_train) for r in rows]
    for r in rows:
        r.pop("_explicit_steps", None)
        r.pop("_next", None)
    for i, r in enumerate(rows):
        r["key"] = KEYS[i] if i < len(KEYS) else str(i)
    return {"title": "Where we are", "column": "info", "rows": rows, "updated_at": now, "created_at": now}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--write", default=os.path.join(tempfile.gettempdir(), "kit-dashboard.json"))   # CL52: TMPDIR, not /tmp
    ap.add_argument("--trains", default=os.path.join(tempfile.gettempdir(), "kit-trains.json"))
    ap.add_argument("--board", help="posts saved by ArtifactData list (DIR/<prefix>posts/*.json) or the board's git copy")
    ap.add_argument("--prefix", default=None, help="Artifact collection prefix (e.g. repos/board/); defaults to .kit/config.json")
    ap.add_argument("--now", default=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    ap.add_argument("--force", action="store_true", help="allow overwriting a non-empty _dashboard with 0 or placeholder rows")
    a = ap.parse_args(argv)
    board_arg = a.board
    posts_count = None
    if board_arg:
        loaded = _load_board_posts(board_arg, prefix=a.prefix)
        posts_count = sum(1 for k, v in loaded.items() if not k.startswith("_") and isinstance(v, dict) and not v.get("removed"))
        board_for_build = loaded
    else:
        board_for_build = None
    d = build(a.now, board=board_for_build)
    err = check_safety(board_arg, d["rows"], force=a.force, prefix=a.prefix, posts_count=posts_count)
    if err:
        print(err, file=sys.stderr)
        return 2
    t = build_trains(board_for_build, d["rows"], a.now)
    for r in d["rows"]:  # a row whose project has a running part runs too
        if r["state"] in ("ready", "idle") and any(x["state"] == "running" for x in t["rows"] if x["parent"] == r["train"]):
            r["state"] = "running"
    with open(a.write, "w", encoding="utf-8") as fh:
        json.dump(d, fh, ensure_ascii=False, indent=1)
    with open(a.trains, "w", encoding="utf-8") as fh:
        json.dump(t, fh, ensure_ascii=False, indent=1)
    print("dashboard: %d rows -> %s; trains: %d rows -> %s" % (len(d["rows"]), a.write, len(t["rows"]), a.trains))
    # Sessions to archive (the owner, 2026-11-20: "no one's ever archived my sessions"): a post he moved to Done is
    # his acknowledgment; its session is listed once, unless .kit/archived.txt already has it.
    done = set()
    try:
        done = set(open(os.path.join(ROOT, ".kit", "archived.txt"), encoding="utf-8").read().split())
    except OSError:
        pass
    todo = []
    pdir = _posts_dir(board_arg, prefix=a.prefix) if board_arg else ""
    for f in sorted(glob.glob(os.path.join(pdir, "*.json"))) if pdir else []:
        try:
            p = json.load(open(f, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        sid = p.get("session_id") or ""
        if p.get("column") == "done" and sid.startswith("session_") and sid not in done and sid not in todo:
            todo.append(sid)
    print("to archive: %s" % (" ".join(todo) if todo else "none"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
