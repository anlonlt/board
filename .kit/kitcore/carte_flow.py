"""kitcore.carte_flow: `kit.py carte flow`, find the leak, with memory's joints, in every project (P3.3d).

MAP1 ("pour water", the owner, 2026-12-01) and MAP2 (memory's joints on the same walk), deleted with
scripts/kit_map.py in P3.3 (`681f55d00`) and restored on carte: start at a thing, follow its links, run each link's
check live and name the first failing one as the leak. The things and links are the scanner's (kitcore.map_scan,
built into a temporary folder: nothing under .board/map) plus the entries parts add (kitcore.carte_entries). A browser
`probe` is never run: it is shown with its last confirmation date. `--memory` reads the ledger through kit/ledger.py.
"""
import difflib
import importlib.util
import json
import os
import re
import shutil
import tempfile
import unicodedata

from kitcore import carte_entries, common, map_scan
from kitcore import state as _state

MEM_SKIP = re.compile(r"^(\.board/|\.story/|docs/|\.kit/|\.claude/|\.agents/)|\.(md|json|jsonl|png|svg)$")
PART_RE = re.compile(r"\b([A-Za-z]{1,4}\d{1,3}[a-z]?)\b")
TEST_RE = re.compile(r"(^|/)test_[^/]*\.(py|js)$|\.(test|spec)\.[a-z]+$")


def _fold(text):
    return "".join(c for c in unicodedata.normalize("NFKD", text or "") if not unicodedata.combining(c)).lower()


def graph(root, home_dir=None):
    """{"things", "links", "flags"}: the scanner's, then the carte entries' (a thing's own check is an is-there link)."""
    root = os.path.abspath(root)
    tmp = tempfile.mkdtemp(prefix="kit-carte-flow-")
    try:
        d, _ = map_scan.build(root, out=tmp, run_gens=False, home_dir=home_dir)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    things = list(d.get("things") or [])
    links = list(d.get("links") or [])
    ent = carte_entries.load(root)
    known = {t.get("id") for t in things}
    for t in ent.get("things") or []:
        if t.get("id") and t["id"] not in known:
            things.append({k: v for k, v in t.items() if k != "links"})
            known.add(t["id"])
        links.append({"from": t.get("id"), "to": t.get("id"), "kind": "is-there", "check": t.get("check"), "added": True})
    links += [dict({k: v for k, v in ln.items() if k != "of"}, added=True) for ln in ent.get("links") or []]
    return {"things": things, "links": links, "flags": list(d.get("flags") or []), "error": ent.get("error")}


def _ids(g):
    ids = {t.get("id") for t in g["things"]}
    for ln in g["links"]:
        ids.add(ln.get("from"))
        ids.add(ln.get("to"))
    ids.discard(None)
    return ids


def resolve_start(g, point):
    """The ids a point names: an id, a file path, a route ("POST /api/x"), else the ids that hold it. [] for none."""
    ids = _ids(g)
    p = (point or "").strip()
    if not p:
        return []
    if p in ids:
        return [p]
    rel = p.replace("\\", "/").lstrip("./") if not p.startswith("/") else p
    for pre in ("file:", "doc:", "route:", "table:", "schema:"):
        if pre + rel in ids:
            return [pre + rel]
    if rel.startswith("/") or re.match(r"^(GET|POST|PUT|PATCH|DELETE)\s", rel, re.I):
        want = rel.split(None, 1)
        hits = [t["id"] for t in g["things"] if t.get("kind") == "route" and t.get("path") == want[-1]
                and (len(want) == 1 or str(t.get("method", "")).upper() == want[0].upper())]
        if hits:
            return hits
    f = _fold(rel)
    return sorted(i for i in ids if f in _fold(i))[:8]


def nearest(g, point, n=5):
    """The names closest to a point the carte does not know, for a typo."""
    keyed = {}
    for i in sorted(_ids(g)):
        keyed.setdefault(_fold(i.split(":", 1)[-1]), i)
        keyed.setdefault(_fold(os.path.basename(i.split(":", 1)[-1])), i)
    close = difflib.get_close_matches(_fold(point), list(keyed), n=n, cutoff=0.5)
    return list(dict.fromkeys(keyed[c] for c in close))


def _adj(links):
    adj = {}
    for i, ln in enumerate(links):
        adj.setdefault(ln.get("from"), []).append(i)
        if ln.get("to") != ln.get("from"):
            adj.setdefault(ln.get("to"), []).append(i)
    return adj


def _bfs(starts, links, depth):
    """(link index, hop) for each link reached from the starts within `depth` hops, both directions."""
    adj, seen, order, frontier, taken = _adj(links), set(starts), [], list(starts), set()
    for hop in range(1, depth + 1):
        nxt = []
        for node in frontier:
            for i in adj.get(node, []):
                if i in taken:
                    continue
                taken.add(i)
                order.append((i, hop))
                ln = links[i]
                other = ln.get("to") if ln.get("from") == node else ln.get("from")
                if other not in seen:
                    seen.add(other)
                    nxt.append(other)
        frontier = nxt
    return order


def _path_to(starts, targets, links, depth):
    """The link indexes of one shortest path from a start to a target (both directions), or None."""
    adj, prev, frontier = _adj(links), {s: None for s in starts}, list(starts)
    for _ in range(depth):
        nxt = []
        for node in frontier:
            for i in adj.get(node, []):
                ln = links[i]
                other = ln.get("to") if ln.get("from") == node else ln.get("from")
                if other in prev:
                    continue
                prev[other] = (node, i)
                if other in targets:
                    path, cur = [], other
                    while prev[cur]:
                        cur, li = prev[cur]
                        path.append(li)
                    return path[::-1]
                nxt.append(other)
        frontier = nxt
        if not frontier:
            break
    return None


def _result(root, c, run, cache, home_dir):
    """(result, why): ok | leak | probe | unchecked | skipped, as `done` check 6 runs a check (map_scan)."""
    c = c if isinstance(c, dict) else {}
    if c.get("probe"):
        return "probe", map_scan._run_single_check(root, c, cache, home_dir=home_dir)[1]
    if not any(c.get(k) for k in ("run", "contains", "exists")):
        return "unchecked", "no check"
    if c.get("run") and not run:
        return "skipped", "a run check (--no-run)"
    st, why = map_scan._run_single_check(root, c, cache, home_dir=home_dir)
    return ("ok", None) if st == "pass" else ("leak", why)


def flow(root, point=None, to=None, depth=2, run=True, memory=False, home_dir=None, posts=None, g=None):
    """Pour water at `point`: the things and links it reaches, each link's check run live, the first failing one
    named as the leak, the scanner's flags on the things passed, and with `memory` the ledger's joints. A dict."""
    root = os.path.abspath(root)
    g = g or graph(root, home_dir=home_dir)
    starts = resolve_start(g, point)
    res = {"root": root, "point": point, "starts": starts, "to": to, "depth": depth, "things": [], "links": [],
           "flags": [], "leak": None, "unknown": None, "nearest": [], "carte_error": g.get("error")}
    if not starts:
        res["unknown"] = point
        res["nearest"] = nearest(g, point or "")
        return res
    links = g["links"]
    if to:
        targets = resolve_start(g, to)
        if not targets:
            res["unknown"], res["nearest"] = to, nearest(g, to)
            return res
        res["to_ids"] = targets
        path = _path_to(starts, set(targets), links, max(depth, 8))
        res["no_path"] = path is None
        order = [(i, n + 1) for n, i in enumerate(path or [])]
    else:
        order = _bfs(starts, links, depth)
    cache, reached = {}, list(starts)
    for i, hop in order:
        ln = links[i]
        c = ln.get("check") if isinstance(ln.get("check"), dict) else {}
        status, why = _result(root, c, run, cache, home_dir)
        row = {"hop": hop, "from": ln.get("from"), "kind": ln.get("kind"), "to": ln.get("to"), "check": c,
               "result": status, "why": why}
        for k in ("field", "line", "added"):
            if ln.get(k) is not None:
                row[k] = ln[k]
        res["links"].append(row)
        if status == "leak" and res["leak"] is None:
            res["leak"] = row
        for x in (ln.get("from"), ln.get("to")):
            if x not in reached:
                reached.append(x)
    by_id = {t.get("id"): t for t in g["things"]}
    for x in reached:
        t = by_id.get(x) or {"id": x}
        res["things"].append({k: t[k] for k in ("id", "kind", "path", "file", "method") if k in t})
    rs = set(reached)
    res["flags"] = [dict(f) for f in g["flags"] if f.get("thing") in rs]
    if memory:
        files = [x[5:] for x in reached if str(x).startswith("file:")]
        near = {x[5:] for x in starts if str(x).startswith("file:")}
        for r in res["links"]:
            if r["hop"] == 1:
                near.update(str(y)[5:] for y in (r["from"], r["to"]) if str(y).startswith("file:"))
        mem = build_memory(root, posts=posts)
        res["memory"] = memory_for(mem, re.findall(r"[a-z0-9]+", _fold(point or "")), files, near=near)
        res["redo"] = mem.get("redo") or {}
    return res


# ---------------------------------------------------------------- MAP2: what memory knows, on the same walk
# The owner (2026-12-01): a trap is water stuck in a pipe or a leak where no water should come out. The walk shows a
# link that fails now; memory knows the joints that leaked before and are held by a patch, which way water must flow
# (decisions, rules), which joints keep leaking (themes) and where work was done twice (the redo log).

def _ledger_mod(root):
    """kit/ledger.py: the kit's own copy beside kitcore (kit/ or .kit/), else the project's. None when there is none."""
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for p in (os.path.join(here, "ledger.py"), os.path.join(root, ".kit", "ledger.py"), os.path.join(root, "kit", "ledger.py")):
        if os.path.isfile(p):
            spec = importlib.util.spec_from_file_location("kit_ledger_carte_flow", p)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    return None


def part_ids(*vals):
    ids = []
    for v in vals:
        for m in PART_RE.findall(v or ""):
            u = m.upper()
            if re.match(r"^[A-Z]{1,4}\d", u) and u not in ids:
                ids.append(u)
    return ids


def _commits_by_part(root):
    """part id -> {file: commits}: each commit's subject names its step (CL26, M16, ST7...); a bulk commit is skipped."""
    # signal: one local git log (no network) for the memory joints; the number only cuts a hung git
    r = common.git("log", "--no-merges", "--format=%x00%s", "--name-only", "-5000", cwd=root, timeout=60)
    by = {}
    for block in (r.stdout or "").split("\x00")[1:] if r.returncode == 0 else []:
        lines = [x for x in block.split("\n") if x.strip()]
        if not lines or len(lines) - 1 > 25:
            continue
        for pid in part_ids(lines[0]):
            d = by.setdefault(pid, {})
            for f in lines[1:]:
                d[f] = d.get(f, 0) + 1
    return by


def _redo(md):
    redo, rdir = {}, os.path.join(md, "redo")
    for fn in sorted(os.listdir(rdir)) if os.path.isdir(rdir) else []:
        if not fn.endswith(".jsonl") or fn.startswith("_"):
            continue
        with open(os.path.join(rdir, fn), encoding="utf-8") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                k = str(r.get("kind") or "redo").lower()
                x = redo.setdefault(k, {"n": 0, "tokens": 0, "why": str(r.get("why", ""))[:160]})
                x["n"] += 1
                x["tokens"] += int(r.get("tokens") or 0)
    return redo


def _placed(root, files):
    ranked = sorted(files, key=lambda f: (-files[f], f))
    code = [f for f in ranked if not MEM_SKIP.search(f) and os.path.exists(os.path.join(root, f))]
    guard = [f for f in code if TEST_RE.search(f)][:4]
    return [f for f in code if f not in guard][:6], guard


def build_memory(root, posts=None):
    """The joints memory knows, each placed on the files its step's commits touched: fixes (patched joints),
    decisions and rules, observations, and the steps on the board (`posts`); themes counted; the redo log."""
    root = os.path.abspath(root)
    md = carte_entries.memory_dir(root)
    led = _ledger_mod(root)
    if not led or not os.path.isfile(os.path.join(md, "ledger.md")):
        return {"joints": [], "themes": {}, "redo": {}, "hubs": []}
    with open(os.path.join(md, "ledger.md"), encoding="utf-8") as fh:
        entries = led.parse_ledger(fh.read(), source="ledger.md")
    by = _commits_by_part(root)
    themes = {}
    for e in entries:
        t = str(e.get("theme") or "").strip().lower().rstrip("s")
        if t:
            themes[t] = themes.get(t, 0) + 1
    joints = []
    for e in entries:
        if e.get("status", "active") not in ("", "active"):   # a ledger entry's own state, not a post's
            continue
        files = {}
        pids = part_ids(e.get("source"), e.get("design")) or part_ids(str(e.get("design") or "").split("-")[0])
        for pid in pids:
            for f, n in by.get(pid, {}).items():
                files[f] = files.get(f, 0) + n
        code, guard = _placed(root, files)
        eb = str(e.get("enforced_by") or "")
        if eb.startswith("test:"):
            g = eb[5:].split("::")[0]
            if g not in guard:
                guard.insert(0, g)
        theme = str(e.get("theme") or "").strip().lower().rstrip("s")
        joints.append({"id": e["id"], "kind": e.get("kind"), "text": e.get("summary") or e.get("text") or "",
                       "theme": e.get("theme") or "", "theme_count": themes.get(theme, 0), "source": e.get("source") or "",
                       "because": e.get("because") or "", "quote": str(e.get("quote") or "")[:200],
                       "files": code, "guard": guard})
    for p in posts or []:
        part = str(p.get("part") or "").upper()
        if not part or _state.parse_status(p).raw in ("planned", "held") or part.startswith("CR"):
            continue
        code, guard = _placed(root, by.get(part, {}))
        if code:
            joints.append({"id": part, "kind": "step", "text": p.get("title") or "", "theme": "", "theme_count": 0,
                           "source": p.get("id") or "", "because": str(p.get("verdict") or "")[:240], "quote": "",
                           "files": code, "guard": guard})
    count = {}
    for j in joints:
        for f in set(j["files"]):
            count[f] = count.get(f, 0) + 1
    hubs = sorted(f for f, n in count.items() if n > max(8, len(joints) // 5))   # a file in most joints says nothing
    return {"joints": joints, "themes": themes, "redo": _redo(md), "hubs": hubs}


def memory_for(mem, words, files, n=8, near=()):
    """The joints for this walk: those whose words the point holds, then those on the files the water passes."""
    W = set(words or [])
    hubs = set(mem.get("hubs") or []) - set(near or ())
    files = [f for f in (files or []) if f not in hubs]
    scored = []
    for j in mem.get("joints") or []:
        toks = set(re.findall(r"[a-z0-9]+", _fold(" ".join([j["text"], j.get("theme", ""), j.get("quote", ""),
                                                            " ".join(j["files"] + j["guard"])]))))
        hit = len([w for w in W if w in toks or (len(w) >= 4 and any(k.startswith(w) for k in toks))])
        on = len(set(j["files"] + j["guard"]) & set(files))
        if hit >= 2 or on:
            scored.append((-(hit * 2 + on), -j.get("theme_count", 0), j["id"], j))
    scored.sort(key=lambda x: x[:3])
    return [s[3] for s in scored[:n]]


def render_memory(joints, redo=None):
    L = []
    tag = {"fix": "PATCHED", "decision": "DECIDED", "rule": "RULE", "observation": "SEEN", "step": "BUILT"}
    for j in joints:
        extra = (["%s, %dx" % (j["theme"], j.get("theme_count", 0))] if j.get("theme") else []) + \
                ([j["source"]] if j.get("source") else [])
        L.append("%s %s (%s): %s" % (tag.get(j["kind"], str(j["kind"]).upper()), j["id"], "; ".join(extra), j["text"]))
        if j.get("because"):
            L.append("    because: %s" % j["because"][:200])
        if j["files"] or j["guard"]:
            L.append("    at: %s | guard: %s" % (", ".join(j["files"][:4]) or "-", ", ".join(j["guard"][:3]) or "review only"))
    for k, r in sorted((redo or {}).items(), key=lambda kv: -kv[1]["n"])[:2]:
        if any(k in (j.get("theme") or "").lower() for j in joints):
            L.append("REDONE %dx (%s, %s tokens): %s" % (r["n"], k, "{:,}".format(r["tokens"]), r["why"]))
    return L


def _short_check(c):
    if not c:
        return "no check"
    if c.get("probe"):
        return "probe"
    if c.get("run"):
        return "run `%s`" % c["run"]
    if "contains" in c:
        return "%s holds `%s`" % (c.get("file"), c["contains"])
    if c.get("exists"):
        ex = c["exists"] if isinstance(c["exists"], list) else [c["exists"]]
        return "there: %s" % ", ".join(map(str, ex[:3]))
    return "no check"


def render_flow(res, limit=None):
    """The walk as text, the leak first when there is one; `limit` lines at most."""
    L = []
    if res["unknown"] is not None:
        L.append("NOT ON THE CARTE: `%s`" % res["unknown"])
        if res["nearest"]:
            L.append("nearest: " + ", ".join(res["nearest"]))
        L.append("`kit.py carte` lists the modules; `kit.py carte add` puts what the scan cannot see on the carte.")
        return "\n".join(L)
    n_ok = sum(1 for r in res["links"] if r["result"] == "ok")
    n_leak = sum(1 for r in res["links"] if r["result"] == "leak")
    n_probe = sum(1 for r in res["links"] if r["result"] == "probe")
    L.append("water from %s%s: %d things, %d links (%d hold, %d leak%s), %d flags" % (
        ", ".join(res["starts"]), " to %s" % ", ".join(res.get("to_ids") or []) if res.get("to") else "",
        len(res["things"]), len(res["links"]), n_ok, n_leak, ", %d probe" % n_probe if n_probe else "", len(res["flags"])))
    if res.get("carte_error"):
        L.append("CARTE: %s" % res["carte_error"])
    if res.get("no_path"):
        L.append("NO PATH: nothing links %s to %s" % (", ".join(res["starts"]), ", ".join(res.get("to_ids") or [])))
    if res.get("memory"):
        L.extend(render_memory(res["memory"], res.get("redo")))
    if res["leak"]:
        lk = res["leak"]
        L.append("LEAK: %s -%s%s-> %s: %s" % (lk["from"], lk["kind"], " " + lk["field"] if lk.get("field") else "",
                                               lk["to"], lk["why"]))
    for f in res["flags"]:
        L.append("FLAG %s: %s" % (f.get("kind"), f.get("text")))
    mark = {"ok": "ok  ", "leak": "LEAK", "probe": "prb ", "unchecked": "--  ", "skipped": "skip"}
    rows = sorted(res["links"], key=lambda r: (r["result"] == "ok", r["hop"]))
    body = ["%s %d %s -%s%s-> %s   [%s]%s" % (mark[r["result"]], r["hop"], r["from"], r["kind"],
                                           " " + r["field"] if r.get("field") else "", r["to"], _short_check(r["check"]),
                                           " " + r["why"] if r["result"] == "probe" and r.get("why") else "")
            for r in rows]
    room = (limit - len(L) - 1) if limit else len(body)
    L.extend(body[:max(room, 0)])
    if len(body) > max(room, 0):
        L.append("... %d more links (--json for all; --depth 1 or --to <thing> for fewer)" % (len(body) - max(room, 0)))
    return "\n".join(L)
