"""kitcore.pillars (P5.2-P5.4): the project's pillars (`pillars.md`), what landed steps add to them, their distillation at
each landing, the queue's pillar order and the orchestrator's three signals (sprawl, fix takeover, identity drift).

A pillar is a lasting part of what the project must be good at; a train is one goal under it; a fix is `repairs` on
the pillar it repairs, never a pillar of its own. Strength is what was added (the `what` lines), never a count of
parts, and a count never raises a pillar's rank.
"""
import os
import re
from collections import Counter
from datetime import datetime, timedelta, timezone

from kitcore import state as _state

FILE = "pillars.md"
KINDS = ("strengthens", "repairs", "extends")
# the plan's fixed list (P5.2): a fix, a bug or a guard is what repairs a pillar, never one
NOT_PILLARS = ("bug", "bugs", "fix", "fixes", "fixing", "repair", "repairs", "guard", "guards", "kit guards", "kit-guards",
               "kit_guards", "hotfix", "hotfixes", "regression", "regressions")
MAX_PILLARS = 8          # signal: the plan's 3-8 (P5.2): more than 8 is no priority order
VIEW_DAYS = 30           # signal: the plan's window for pillar strength (P5.2)
RETIRE_DAYS = 60         # signal: the plan's: no contribution in 60 days proposes retiring (P5.3)
SEED_DAYS = 90           # signal: the plan's: the first run reads the last 90 days of trains (P5.3)
NEW_MIN, NEW_TRAINS = 3, 2   # signal: the plan's: a new pillar needs 3 contributions over 2 trains (P5.3)
LAST_KEEP = 5            # signal: the card shows the latest `what` lines, a handful is what fits a phone row
TOP = 5                  # signal: the plan's sprawl bar: a pillar outside the top 5 starting its third train this month
FIX_SHARE, FIX_DAYS = 0.4, 7     # signal: the plan's fix-takeover bar: repairs over 40% of contributions in 7 days (P5.4)
DRIFT_RANK = 3           # signal: the plan's identity drift: most contributions to a pillar he ranks below 3 (P5.4)
WEAK = 2                 # signal: fewer than 2 `strengthens` in the window is a weak pillar (queue lifts it)
STOP = set("""a an and are as at be been by for from has have in into is it its of on or that the this to was were
will with without never only each every when what which while who why how not no nor any all one two three
step steps part parts train trains kit board work owner them they their there here then than more most less
does done make makes made says said sees seen goes into onto over under after before""".split())


# ---------------------------------------------------------------- the file
def path(md):
    return os.path.join(md, FILE)


def _today(now=None):
    return (now or datetime.now(timezone.utc)).strftime("%Y-%m-%d")


def _when(s):
    """A date or ISO time as an aware datetime (None when it is not one)."""
    s = str(s or "").strip()
    m = re.match(r"(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2}(?::\d{2})?))?", s)
    if not m:
        return None
    try:
        d = datetime.strptime(m.group(1) + " " + (m.group(2) or "00:00")[:5], "%Y-%m-%d %H:%M")
    except ValueError:
        return None
    return d.replace(tzinfo=timezone.utc)


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", str(s or "").lower()).strip("-")[:32]


def banned(name):
    """Why a name may not be a pillar's ('' when it may): a fix is `repairs` on the pillar it repairs (P5.2)."""
    n = str(name or "").strip().lower()
    if n in NOT_PILLARS or slug(n) in NOT_PILLARS or (n.split() and n.split()[-1] in NOT_PILLARS and len(n.split()) <= 2):
        return "%r is not a pillar: a fix is `repairs` on the pillar it repairs" % name
    return ""


def parse(text):
    """pillars.md -> {pillars: [{id, name, means, modules, rank, owner_rank, since, state, proposal, last}], vetoed: []}."""
    out, cur, sect = {"pillars": [], "vetoed": []}, None, ""
    for ln in str(text or "").splitlines():
        m = re.match(r"^##\s+(.+?)\s*$", ln)
        if m:
            head = m.group(1)
            if head.lower() == "vetoed":
                sect, cur = "vetoed", None
                continue
            pid, _, name = head.partition(":")
            cur = {"id": slug(pid), "name": name.strip() or pid.strip(), "means": "", "modules": [], "rank": 0,
                   "owner_rank": 0, "since": "", "state": "active", "proposal": "", "last": [],
                   "trains": "", "moments": ""}
            out["pillars"].append(cur)
            sect = "pillar"
            continue
        m = re.match(r"^\s*-\s+(\w+):\s*(.*?)\s*$", ln)
        if sect == "vetoed":
            v = re.match(r"^\s*-\s+(\S+)", ln)
            if v:
                out["vetoed"].append(v.group(1))
        elif cur is not None and m:
            k, v = m.group(1), m.group(2)
            if k == "modules":
                cur["modules"] = [x.strip().strip("`") for x in v.split(",") if x.strip()]
            elif k in ("rank", "owner_rank"):
                cur[k] = int(v) if v.isdigit() else 0
            elif k == "last":
                cur["last"].append(v)
            elif k in cur:
                cur[k] = v
    return out


def render(data):
    L = ["# Pillars", "",
         "What this project must be good at, ranked. Each train serves one; a fix is `repairs` on the pillar it repairs. "
         "`owner_rank` is the owner's order and always wins; the kit keeps the rest (`kit.py pillars`).", ""]
    for p in data["pillars"]:
        L.append("## %s: %s" % (p["id"], p["name"]))
        L.append("- means: %s" % (p.get("means") or ""))
        L.append("- modules: %s" % ", ".join(p.get("modules") or []))
        L.append("- rank: %d" % int(p.get("rank") or 0))
        if p.get("owner_rank"):
            L.append("- owner_rank: %d" % int(p["owner_rank"]))
        L.append("- since: %s" % (p.get("since") or ""))
        L.append("- state: %s" % (p.get("state") or "active"))
        if p.get("proposal"):
            L.append("- proposal: %s" % p["proposal"])
        if p.get("trains"):                   # DS1: the trains the distiller grouped under it
            L.append("- trains: %s" % p["trains"])
        if p.get("moments"):                  # DS1: the meta moments it loads at
            L.append("- moments: %s" % p["moments"])
        for x in (p.get("last") or [])[-LAST_KEEP:]:
            L.append("- last: %s" % x)
        L.append("")
    if data.get("vetoed"):
        L += ["## Vetoed"] + ["- %s" % v for v in data["vetoed"]] + [""]
    return "\n".join(L)


def load(md):
    """The pillars of the memory `md`, or None when it has none yet."""
    p = path(md)
    if not os.path.isfile(p):
        return None
    with open(p, encoding="utf-8") as fh:
        return parse(fh.read())


def save(md, data):
    os.makedirs(md, exist_ok=True)
    with open(path(md), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(render(data))


def active(data):
    """The live pillars, in rank order (owner_rank first, then rank)."""
    ps = [p for p in (data or {}).get("pillars") or [] if (p.get("state") or "active") == "active"]
    return sorted(ps, key=lambda p: (p.get("owner_rank") or 999, p.get("rank") or 999, p["id"]))


def find(data, pid):
    pid = slug(pid)
    return next((p for p in (data or {}).get("pillars") or [] if p["id"] == pid), None)


# ---------------------------------------------------------------- contributions (P5.2)
def parse_contribution(text):
    """`<pillar>: <strengthens|repairs|extends>: <one line>` -> ({pillar, kind, what}, '') or (None, why)."""
    t = re.sub(r"^\s*[-*]\s+", "", str(text or "").strip())
    m = re.match(r"^`?([\w.-]+)`?\s*:\s*(\w+)\s*:\s*(.+)$", t, re.S)
    if not m:
        return None, "write it `<pillar>: strengthens|repairs|extends: <what it added, one line>`"
    pil, kind, what = slug(m.group(1)), m.group(2).lower(), re.sub(r"\s+", " ", m.group(3)).strip()
    if kind not in KINDS:
        return None, "the kind is one of %s, not %r" % (", ".join(KINDS), kind)
    if banned(pil):
        return None, banned(pil) + "; name the pillar it repairs"
    return {"pillar": pil, "kind": kind, "what": what[:200]}, ""


def check_contribution(md, c):
    """'' when `c` names a live pillar of the memory `md` (no pillars.md: anything well formed)."""
    data = load(md)
    if data is None or not c:
        return ""
    if not find(data, c["pillar"]) or find(data, c["pillar"]).get("state", "active") != "active":
        return "no live pillar %r: one of %s" % (c["pillar"], ", ".join(p["id"] for p in active(data)))
    return ""


def record(md, post_id, c, now=None):
    """At land: the contribution goes on its pillar's `last` lines (the newest LAST_KEEP). -> True when written."""
    data = load(md)
    if data is None or not isinstance(c, dict):
        return False
    p = find(data, c.get("pillar"))
    if p is None:
        return False
    line = "%s %s %s: %s" % (_today(now), post_id, c.get("kind"), c.get("what"))
    if any(x.split(" ", 2)[1:2] == [post_id] for x in p["last"]):
        return False
    p["last"] = (p["last"] + [line])[-LAST_KEEP:]
    save(md, data)
    return True


def contributions(posts):
    """[{post, pillar, kind, what, at, train, files}] of the landed posts that carry one (a post not landed adds nothing)."""
    out = []
    for pid, p in (posts or {}).items():
        if not isinstance(p, dict) or p.get("removed"):
            continue
        c = p.get("contribution")
        if not isinstance(c, dict) or not c.get("pillar") or not str(p.get("landed") or "").strip():
            continue
        out.append({"post": pid, "pillar": slug(c["pillar"]), "kind": str(c.get("kind") or "strengthens"),
                    "what": str(c.get("what") or ""), "at": _when(p.get("landed_at") or p.get("updated_at")),
                    "train": str(p.get("train") or ""), "files": [str(x) for x in p.get("artifacts") or []]})
    return out


def _words(t):
    return {w for w in re.findall(r"[a-z][a-z0-9]{3,}", str(t or "").lower()) if w not in STOP}


def _mod_hit(files, modules):
    """How many of `files` a pillar's modules own (a module is a path or a prefix)."""
    mods = [m.rstrip("*") for m in modules or [] if m]
    return sum(1 for f in files for m in mods if f == m or f.startswith(m.rstrip("/") + "/") or f.startswith(m))


def match(data, text="", files=()):
    """The live pillar a goal or a set of files fits best (None when nothing fits): its modules first, then its words."""
    best, score = None, 0
    words = _words(text)
    for p in active(data):
        s = 3 * _mod_hit(files, p.get("modules")) + len(words & (_words(p["name"]) | _words(p.get("means")) | {p["id"]}))
        if s > score:
            best, score = p, s
    return best


def effective(data, c):
    """The pillar a contribution counts for: its own when live; else (a fix, or a 'bugs' pillar) the one its files fit."""
    p = find(data, c["pillar"])
    if p is not None and p.get("state", "active") == "active":
        return p["id"]
    if p is not None and str(p.get("state") or "").startswith("merged into "):
        return slug(p["state"][len("merged into "):])
    m = match(data, c.get("what"), c.get("files") or ())
    return m["id"] if m else ""


def pillar_view(posts, data, days=VIEW_DAYS, now=None):
    """{pillar: {strengthens: [what], repairs: [what], extends: [what]}} over the last `days` days: what was added,
    never a count."""
    now = now or datetime.now(timezone.utc)
    out = {p["id"]: {k: [] for k in KINDS} for p in active(data)}
    for c in contributions(posts):
        if c["at"] and c["at"] < now - timedelta(days=days):
            continue
        e = effective(data, c)
        if e in out:
            out[e][c["kind"] if c["kind"] in KINDS else "strengthens"].append(c["what"])
    return out


def view_lines(posts, data, now=None):
    """The card's lines: each pillar with the `what` lines it gained, never counts."""
    v = pillar_view(posts, data, now=now)
    L = []
    for n, p in enumerate(active(data), 1):
        got = v.get(p["id"]) or {}
        bits = ["%s: %s" % (k, "; ".join(got[k][:3])) for k in KINDS if got.get(k)]
        L.append("%d. **%s** (%s): %s" % (n, p["name"], p["id"], " / ".join(bits) or "nothing added in %d days" % VIEW_DAYS))
    return L


# ---------------------------------------------------------------- distillation (P5.3), run by distil.run at each land
def _trains(posts):
    return {str(p.get("train") or ""): p for pid, p in (posts or {}).items()
            if isinstance(p, dict) and p.get("kind") == "train" and p.get("train")}


NOISE = (".board/", ".kit/", "docs/prompts/", "README", "CHANGELOG", "docs/CLEANUP-PLAN.md")   # every step touches these


def _top_dirs(files, n=3):
    """The files a set of steps touched most (a pillar's modules), what every step touches left out."""
    c = Counter(f for f in files if f and not f.startswith(NOISE) and not f.startswith("tests/"))
    return [d for d, _ in c.most_common(n)]


def seed(posts, arch_text="", readme_text="", now=None):
    """The first pillars (P5.3's first run): one per train of the last 90 days whose goal is not a fix, with the
    modules its steps touched (open trains first, the newest first, at most MAX_PILLARS); then architecture.md's top
    folders when fewer than 3. All vetoable."""
    now = now or datetime.now(timezone.utc)
    files_by_train = {}
    for pid, p in (posts or {}).items():
        if isinstance(p, dict) and p.get("train") and p.get("kind") != "train":
            files_by_train.setdefault(str(p["train"]), []).extend(str(x) for x in p.get("artifacts") or [])
    data = {"pillars": [], "vetoed": []}
    order = sorted(_trains(posts).items(), key=lambda kv: str(kv[1].get("created_at") or ""), reverse=True)
    order.sort(key=lambda kv: 1 if _state.is_closed(kv[1]) else 0)    # open trains first, the newest first
    for t, rec in order:
        at = _when(rec.get("created_at"))
        goal = str(rec.get("goal") or "").strip()
        if (at and at < now - timedelta(days=SEED_DAYS)) or not goal or banned(t) or banned(goal.split(":")[0]):
            continue
        if any(w in NOT_PILLARS for w in re.findall(r"[a-z]+", goal.lower())[:2]):
            continue
        data["pillars"].append({"id": slug(t), "name": goal[:80], "means": goal[:200],
                                "modules": _top_dirs(files_by_train.get(t, []), 4), "rank": 0, "owner_rank": 0,
                                "since": _today(now), "state": "active", "proposal": "seed:%s" % slug(t), "last": []})
    if len(data["pillars"]) < 3:
        for m in re.findall(r"`([\w./-]+/)`", arch_text or "")[:3 - len(data["pillars"])]:
            data["pillars"].append({"id": slug(m), "name": m, "means": "from architecture.md", "modules": [m], "rank": 0,
                                    "owner_rank": 0, "since": _today(now), "state": "active", "proposal": "seed:%s" % slug(m),
                                    "last": []})
    data["pillars"] = data["pillars"][:MAX_PILLARS]
    return data


def owner_words(comments, posts=None):
    """[(when, text)] of what the owner said: his comments, Likes and answered questions (P5.3's recency)."""
    out = []
    for d in list((comments or {}).values()) + list((posts or {}).values()):
        if isinstance(d, dict) and d.get("from") == "owner":
            t = " ".join(str(d.get(k) or "") for k in ("text", "title", "answer", "body"))
            at = _when(d.get("created_at") or d.get("updated_at"))
            if at and t.strip():
                out.append((at, t))
    return out


def rank(data, words=()):
    """Re-rank the live pillars: the owner's explicit order first, then how recently he talked about each, then the
    order they had. Part counts never enter. Writes `rank` 1..n."""
    last = {}
    for at, t in words or ():
        low = str(t).lower()
        for p in active(data):
            if re.search(r"\b%s\b" % re.escape(p["id"]), low) or (p["name"] and p["name"].lower() in low):
                last[p["id"]] = max(last.get(p["id"], at), at)
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    ps = sorted(active(data), key=lambda p: (p.get("owner_rank") or 999, -(last.get(p["id"], epoch) - epoch).total_seconds(),
                                             p.get("rank") or 999, p["id"]))
    for n, p in enumerate(ps, 1):
        p["rank"] = n
    return [p["id"] for p in ps]


def proposals(data, posts, now=None):
    """What the distillation proposes: [{key, kind: new|merge|retire, ...}], vetoed keys left out."""
    now = now or datetime.now(timezone.utc)
    vet = set(data.get("vetoed") or [])
    out = []
    cs = contributions(posts)
    goals = {t: str(r.get("goal") or "") for t, r in _trains(posts).items()}
    # a new pillar: 3+ contributions over 2+ trains that fit no live pillar, around one word; never a fix
    unfit = [c for c in cs if not effective(data, c) and c["kind"] != "repairs" and not banned(c["pillar"])]
    by_word = {}
    for c in unfit:
        for w in _words(c["what"]) | _words(goals.get(c["train"])) | {c["pillar"]}:
            by_word.setdefault(w, []).append(c)
    for w, group in sorted(by_word.items(), key=lambda kv: (-len(kv[1]), kv[0])):
        trains = {c["train"] for c in group}
        key = "new:%s" % slug(w)
        if len(group) >= NEW_MIN and len(trains) >= NEW_TRAINS and key not in vet and not banned(w) and not find(data, w):
            files = [f for c in group for f in c["files"]]
            what = Counter(c["what"] for c in group).most_common(1)[0][0]
            out.append({"key": key, "kind": "new", "id": slug(w), "name": w, "means": what, "modules": _top_dirs(files, 4),
                        "from": [c["post"] for c in group]})
            unfit = [c for c in unfit if c not in group]
            break                                   # one new pillar a landing: the next landing sees the rest
    # a merge: two live pillars sharing most modules (at least half of the smaller set)
    act = active(data)
    for i, a in enumerate(act):
        for b in act[i + 1:]:
            ma, mb = set(a.get("modules") or []), set(b.get("modules") or [])
            key = "merge:%s+%s" % (a["id"], b["id"])
            if len(ma) >= 2 and len(mb) >= 2 and len(ma & mb) * 2 > min(len(ma), len(mb)) and key not in vet:
                out.append({"key": key, "kind": "merge", "into": a["id"], "gone": b["id"]})
    # retire: a pillar older than 60 days with no contribution in 60 days
    recent = {effective(data, c) for c in cs if c["at"] and c["at"] >= now - timedelta(days=RETIRE_DAYS)}
    for p in act:
        since = _when(p.get("since"))
        key = "retire:%s" % p["id"]
        if since and since < now - timedelta(days=RETIRE_DAYS) and p["id"] not in recent and key not in vet:
            out.append({"key": key, "kind": "retire", "id": p["id"]})
    return out


def apply(data, prop, now=None):
    """One proposal applied at once (P5.3), marked with its key so one veto takes it back."""
    if prop["kind"] == "new":
        data["pillars"].append({"id": prop["id"], "name": prop["name"], "means": prop["means"], "modules": prop["modules"],
                                "rank": len(active(data)) + 1, "owner_rank": 0, "since": _today(now), "state": "active",
                                "proposal": prop["key"], "last": []})
    elif prop["kind"] == "merge":
        p = find(data, prop["gone"])
        p.update({"state": "merged into %s" % prop["into"], "proposal": prop["key"]})
    elif prop["kind"] == "retire":
        find(data, prop["id"]).update({"state": "retired", "proposal": prop["key"]})


def distil(md, posts, comments=None, now=None, root=None):
    """P5.3, the second job of distil.run at every landing: seed the first pillars, apply each proposal at once, re-rank.
    -> {wrote, said: [lines], applied: [keys]}."""
    res = {"wrote": False, "said": [], "applied": []}
    data = load(md)
    if data is None:
        if not posts:
            return res
        root = root or os.path.dirname(os.path.dirname(os.path.abspath(md)))
        arch = _read(os.path.join(md, "architecture.md"))
        data = seed(posts, arch, _read(os.path.join(root, "README.md")), now=now)
        if not data["pillars"]:
            return res
        res["applied"] += [p["proposal"] for p in data["pillars"]]
        res["said"].append("pillars seeded from the trains and architecture.md: %s (veto one with `kit.py pillars veto "
                           "<key>`)" % ", ".join(p["id"] for p in data["pillars"]))
    before = render(data)
    for prop in proposals(data, posts, now=now):
        if prop["kind"] == "new" and len(active(data)) >= MAX_PILLARS:
            res["said"].append("pillar %s not added: %d pillars is the most (merge or retire one)" % (prop["id"], MAX_PILLARS))
            continue
        apply(data, prop, now=now)
        res["applied"].append(prop["key"])
        res["said"].append("pillars: %s applied (veto: `kit.py pillars veto %s`)" % (prop["key"], prop["key"]))
    rank(data, owner_words(comments, posts))
    if render(data) != before or res["applied"]:
        save(md, data)
        res["wrote"] = True
    return res


def veto(md, key):
    """`kit.py pillars veto <key>`: the owner takes back an applied proposal; it is never proposed again."""
    data = load(md)
    if data is None:
        return {"ok": False, "error": "no pillars yet"}
    hit = [p for p in data["pillars"] if p.get("proposal") == key]
    if not hit:
        return {"ok": False, "error": "no applied proposal %s (the keys are on pillars.md's `proposal:` lines)" % key}
    for p in hit:
        if key.startswith(("new:", "seed:")):
            data["pillars"].remove(p)
        else:
            p.update({"state": "active", "proposal": ""})
    if key not in data["vetoed"]:
        data["vetoed"].append(key)
    save(md, data)
    return {"ok": True, "vetoed": key}


def set_owner_rank(md, pid, n, by=""):
    """The owner's drag on the card: pillar `pid` goes to place `n`; the others he ranked keep their order after it."""
    data = load(md)
    p = find(data, pid) if data else None
    if p is None:
        return {"ok": False, "error": "no pillar %s" % pid}
    ranked = [x for x in sorted(active(data), key=lambda x: x.get("owner_rank") or 999) if x.get("owner_rank") and x is not p]
    ranked.insert(max(0, int(n) - 1), p)
    for i, x in enumerate(ranked, 1):
        x["owner_rank"] = i
    rank(data)
    save(md, data)
    return {"ok": True, "pillar": p["id"], "owner_rank": p["owner_rank"], "by": by}


def _read(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return fh.read()
    except OSError:
        return ""


# ---------------------------------------------------------------- the queue (P5.4)
def train_pillar(posts, data, train):
    """The pillar of a train: its own field, else the one its goal fits (assigned, as the brief shows)."""
    rec = _trains(posts).get(str(train or ""))
    if rec and rec.get("pillar") and find(data, rec["pillar"]):
        return effective(data, {"pillar": rec["pillar"], "what": "", "files": []}) or slug(rec["pillar"])
    goal = str((rec or {}).get("goal") or "")
    m = match(data, goal) if goal else None
    return m["id"] if m else ""


def queue_key(post, posts, data, now=None, view=None):
    """The pillar part of a step's place in the queue: (owner priority, score, pillar, rank, weak). The owner's explicit
    priority always wins; then the pillar's rank, a weak pillar (fewer than WEAK `strengthens` lately) lifted one place
    and a half (ahead of the pillar above it); an unknown pillar goes after every known one."""
    op = post.get("owner_priority")
    op = int(op) if str(op or "").isdigit() else 999
    none = (op, 999.0, "", 999, False)
    if not data:
        return none
    pil = train_pillar(posts, data, post.get("train"))
    p = find(data, pil)
    if not p:
        return none
    view = pillar_view(posts, data, now=now) if view is None else view
    weak = len((view.get(pil) or {}).get("strengthens") or []) < WEAK
    r = int(p.get("rank") or 999)
    return (op, r - (1.5 if weak else 0.0), pil, r, weak)


# ---------------------------------------------------------------- the three signals (P5.4): one line each, never a refusal
def signals(posts, data, now=None):
    now = now or datetime.now(timezone.utc)
    if not data:
        return []
    out = []
    acts = active(data)
    top = {p["id"] for p in acts[:TOP]}
    trains = _trains(posts)
    # 1. sprawl
    loose = sorted(t for t, r in trains.items() if not _state.is_closed(r) and not train_pillar(posts, data, t))
    month = Counter()
    for t, r in trains.items():
        at = _when(r.get("created_at"))
        if at and at >= now - timedelta(days=30):
            month[train_pillar(posts, data, t)] += 1
    wide = sorted(p for p, n in month.items() if p and p not in top and n >= 3)
    if loose or wide:
        bits = []
        if loose:
            bits.append("train(s) with no pillar: %s" % ", ".join(loose[:5]))
        if wide:
            bits.append("pillar(s) outside the top %d with a third train this month: %s" % (TOP, ", ".join(wide)))
        out.append("- Sprawl: %s" % "; ".join(bits))
    # 2. fix takeover
    cs = contributions(posts)
    week = [c for c in cs if c["at"] and c["at"] >= now - timedelta(days=FIX_DAYS)]
    rep = [c for c in week if c["kind"] == "repairs"]
    two = []
    for p in acts:
        w = [[c for c in cs if c["at"] and now - timedelta(days=7 * (k + 1)) <= c["at"] < now - timedelta(days=7 * k)
              and effective(data, c) == p["id"]] for k in (0, 1)]
        if all(sum(1 for c in x if c["kind"] == "repairs") > sum(1 for c in x if c["kind"] == "strengthens") for x in w):
            two.append(p["id"])
    if (week and len(rep) > FIX_SHARE * len(week)) or two:
        mods = Counter(f for c in cs if c["kind"] == "repairs" for f in c["files"])
        most = mods.most_common(1)[0][0] if mods else "(no file named)"
        why = ("repairs are %d of %d contributions in %d days" % (len(rep), len(week), FIX_DAYS)) if week and \
            len(rep) > FIX_SHARE * len(week) else "repairs beat strengthens two weeks running on %s" % ", ".join(two)
        out.append("- Fix takeover: %s; most repaired: %s (the step 0 survey checks it again: "
                   "`python3 -I .kit/step0_scan.py . --architecture`)" % (why, most))
    # 3. identity drift
    month_cs = [c for c in cs if c["at"] and c["at"] >= now - timedelta(days=30)]
    low = {p["id"] for p in acts if (p.get("owner_rank") or p.get("rank") or 0) > DRIFT_RANK}
    drift = [c for c in month_cs if effective(data, c) in low]
    if month_cs and len(drift) * 2 > len(month_cs):
        out.append("- Identity drift: %d of %d contributions in 30 days went to pillars ranked below %d (%s)" % (
            len(drift), len(month_cs), DRIFT_RANK, ", ".join(sorted({effective(data, c) for c in drift}))))
    return out


def brief_lines(md, posts):
    """The orchestrator's brief: the signals, and each open train whose pillar was assigned, not chosen."""
    data = load(md)
    if not data:
        return []
    out = signals(posts, data)
    told = [(t, train_pillar(posts, data, t)) for t, r in _trains(posts).items()
            if not _state.is_closed(r) and (r.get("pillar_assigned") or not r.get("pillar")) and train_pillar(posts, data, t)]
    if told:
        out.append("- Pillars assigned (no `--pillar` given): %s" % ", ".join("%s -> %s" % x for x in told[:6]))
    return out
