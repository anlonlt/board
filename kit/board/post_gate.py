"""What a post or a comment an agent writes must be, checked by the script that writes it (board_cli.py), not by a guide.

- A post's lane follows what it is: options or kind question -> question (he chooses), minutes or runner owner -> todo (he
  does something); an unknown lane is refused. Nothing he must choose or do waits in the news lane or in a thread.
- An agent's comment never asks him (a sentence that ends with "?"): a choice of his is a question post (`kit.py ask`).
- Under `full_auto` a question says which of the few things only he can give it needs.
- A step is complete only with the proof `kit.py done` left on it, for the very fields it proved.
The owner's own writes (the page) do not come through here. No wording is matched (NR1).
"""
import hashlib
import json
import re

LANES = ("todo", "question", "info", "done")
NEEDS = {"senses": "his ears, eyes or phone", "taste": "a taste only he can judge", "money": "money", "licence": "a licence or a gate",
         "direction": "a change of direction", "delete": "deleting something of his", "access": "an account or access only he has"}
PROVED = ("verdict", "bars", "check", "breaks", "asked", "not_checked", "artifacts", "body")
QUOTED = re.compile(r"^\s*>.*$|```.*?```|`[^`\n]*`|\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d", re.M | re.S)


def autonomy(cfg):
    a = ((cfg or {}).get("kit") or {}).get("autonomy") or {}
    if a.get("auto_defaults") or a.get("carry_on"):
        return "full_auto"
    return str(a.get("level") or "balanced")


# K2 (the owner, 2026-12-10: "Isn't resume supposed to be role scoped?"): a part read the orchestrator's lines ("launch
# the next step", "a side idea becomes a planned step"), tried to make a step and then wrote the idea in its handoff
PART_IDEA = ("- A side idea of his is the orchestrator's to plan, never yours to start or to put in your handoff: write it as "
             "a comment under your own post, addressed to the orchestrator, with his words; your step's task stays the same.")


def autonomy_lines(cfg, role="orchestrator"):
    """What a session decides alone under the project's autonomy level, for its role: the orchestrator launches and
    plans; a part only does its own step's work, and passes a side idea on."""
    lvl = autonomy(cfg)
    if role == "part":
        lines = ["- `%s`: do your own step's work without asking; launching, landing and planning steps are the "
                 "orchestrator's." % lvl]
        if lvl != "gated":
            lines.append("- Ask only for: %s. Then ONE question post (`python3 -I .kit/kit.py ask --needs %s ...`); never "
                         "a question in a thread." % ("; ".join(NEEDS.values()), "|".join(NEEDS)))
        return lines + [PART_IDEA]
    if lvl == "full_auto":
        return ["- `full_auto`: do it, don't ask. Launch the next step, act on a review's continue or redirect, apply a question's default "
                "at its deadline, and carry on with all that does not wait.",
                "- Ask only for: %s. Then ONE question post (`python3 -I .kit/kit.py ask --needs %s ...`); never a Like under a message, "
                "never a question in a thread (both are refused)." % ("; ".join(NEEDS.values()), "|".join(NEEDS)),
                "- A side idea of his becomes a planned step, not a detour from the train that runs."]
    if lvl == "gated":
        return ["- `gated`: wait for his answer on each question or todo post before you launch a part or apply a choice; ask with "
                "`python3 -I .kit/kit.py ask`, never in a thread."]
    return ["- `balanced`: launch what he said yes to; a choice of his is a question post (`python3 -I .kit/kit.py ask`), never a Like "
            "asked for under a message; a side idea becomes a planned step. (Change it: `install.py . --update --autonomy full_auto|gated`.)"]


def proof_key(p):
    """What `kit.py done` proved, as one key: any of these fields changed since, and the proof is void."""
    return hashlib.sha256(json.dumps({k: p.get(k) for k in PROVED}, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:16]


def proved(p):
    pr = p.get("proof")
    return isinstance(pr, dict) and pr.get("key") == proof_key(p) and not (pr.get("needs_real") and not real_runs(p))


def real_runs(p):
    """The real-project runs a post names whole: on the web the orchestrator writes them after its part's `done` (on a
    computer the part writes them before `done`), so they are not in the key; a proof that waits for one (`needs_real`)
    is no proof without it."""
    rp = p.get("real_project")
    return [r for r in (rp if isinstance(rp, list) else [rp]) if isinstance(r, dict)
            and all(str(r.get(k) or "").strip() for k in ("project", "command", "output"))]


def is_step(p):
    return bool(p.get("train") and p.get("part")) and p.get("kind") not in ("question", "issue")


LANDED_WORD = "complete: landed at "     # BT1: kit.py LANDED_STATUS; allowed with its `landed` commit, no proof needed


def _kitcore_state():
    import os
    import sys
    here = os.path.dirname(os.path.realpath(__file__))
    for cand in (here, os.path.dirname(here)):
        if os.path.isdir(os.path.join(cand, "kitcore")):
            if cand not in sys.path:
                sys.path.insert(0, cand)
            break
    from kitcore import state
    return state


state = _kitcore_state()      # P1.3a: the one status vocabulary (callers use post_gate.state.is_complete_status)


def _done(p):
    return state.is_complete_status((p or {}).get("status"))


def check_proof(doc_id, p, old=None, may_prove=False):
    """Why this write of a whole post is refused, or None: the proof is `kit.py done`'s, and a step completes only with it. The
    board server asks it for every write that is not a copy from git, so a write past board_cli.py meets it too. It stops a
    step closed by mistake or by a short cut; whoever holds the board's token and means to forge one still can."""
    old = old or {}
    if str(doc_id).startswith("_") or not isinstance(p, dict):
        return None
    if p.get("proof") and p["proof"] != old.get("proof") and not may_prove:
        return "`proof` is what `python3 -I .kit/kit.py done %s` leaves when it says OK, never written by hand" % doc_id
    st = str(p.get("status") or "").strip().lower()
    has_landed_word = st.startswith(LANDED_WORD)
    has_landed_sha = bool(str(p.get("landed") or old.get("landed") or "").strip())
    if has_landed_word and st != str(old.get("status") or "").strip().lower() and not has_landed_sha:
        # BT1: the kit's own word for a step whose work is on the trunk; it names that commit, or it is no fact
        return ("\"complete: landed at <commit>\" is the kit's word for a step whose work is on the trunk: it is "
                "written with that commit in `landed`, never alone")
    if has_landed_word and has_landed_sha:
        return None
    if (is_step(p) or is_step(old)) and _done(p) and not _done(old) and not proved(p):
        return ("a step is complete only after `python3 -I .kit/kit.py done %s` says OK on the post as it is now "
                "(its check passes, its break makes it fail, his comments are answered)" % doc_id)
    return None


KIT_FROM = ("kit compact", "kit web-env")


def check_post(doc_id, new, old=None, cfg=None, may_prove=False):
    """(data to write, notes, error or None). `new`: the fields written; `old`: the post as it is (None: new)."""
    notes = []
    if str(doc_id).startswith("_") or not isinstance(new, dict):
        return new, notes, None
    old = old or {}
    new, p = dict(new), dict(old, **new)
    kit = p.get("from") in KIT_FROM                              # the kit's own posts (an import, the web environment)
    if "proof" in new and new["proof"] != old.get("proof") and not may_prove:
        return new, notes, check_proof(doc_id, dict(p, proof=new["proof"] or True), old)
    fresh = lambda k: bool(p.get(k)) and not old.get(k)          # noqa: E731 - given by this write
    want = None
    if fresh("options") or (p.get("kind") == "question" and not old):
        want = "question"
    elif fresh("minutes") or (p.get("runner") == "owner" and not old):
        want = "todo"
    if want and p.get("column") not in (want, "done"):
        if p.get("column"):
            notes.append("lane: %s -> %s (%s)" % (p["column"], want, "he chooses" if want == "question" else "he does something"))
        new["column"] = p["column"] = want
    if not old and not p.get("column"):
        new["column"] = p["column"] = "info"
    if "column" in new and p["column"] not in LANES:
        return new, notes, "lane %r does not exist: %s" % (p["column"], ", ".join(LANES))
    if p.get("column") == "question" and old.get("column") != "question" and not kit and not is_step(p):
        if not p.get("default_option") and not p.get("default"):
            return new, notes, ("a question has a default (`default_option`), used when he does not answer: `python3 -I .kit/kit.py ask "
                                "--title ... --option A --option B --default A --deadline <date>` writes it whole")
        if autonomy(cfg) == "full_auto" and p.get("needs") not in NEEDS:
            return new, notes, ("full_auto: apply the default and go on. A question is only for %s: name which (`needs`: %s)"
                                % ("; ".join(NEEDS.values()), ", ".join(NEEDS)))
    err = check_proof(doc_id, p, old, may_prove=True) or check_real_project(doc_id, new, old)
    if err:
        return new, notes, err
    if (_done(p) or p.get("column") == "done") and p.get("working_by"):
        new["working_by"] = ""                                   # finished: nobody is on it any more
    return new, notes, None


def _runs_key(runs):
    return sorted(json.dumps({k: str(r.get(k) or "").strip() for k in ("project", "command", "output")}, sort_keys=True)
                  for r in runs)


def check_real_project(doc_id, new, old):
    """M16 (F28: an orchestrator replaced CL60's and CL61's BROKEN ON HARMONIZE runs with a lighter no-regression one):
    a write that drops or changes a run already in `real_project` is refused unless the same write says why in
    `real_project_why`. A first run, the same runs again, or a run added next to the old ones go through."""
    if "real_project" not in (new or {}):
        return None
    was = real_runs(old or {})
    if not was:
        return None
    now = real_runs({"real_project": new.get("real_project")})
    kept = set(_runs_key(now))
    if all(k in kept for k in _runs_key(was)):
        return None
    if str(new.get("real_project_why") or "").strip():
        return None
    return ("post %s already holds a real-project run (%s: %s); this write drops or changes it. Add your run next to it "
            "(a list keeps both), or say in the same write why it replaces the old one: `real_project_why`" % (
                doc_id, str(was[0].get("project") or "?"), str(was[0].get("output") or "")[:80]))


STRAY_SUFFIX = re.compile(r"^(?P<base>.+?)-(?:[a-z]|\d{1,2}|second|third|new|copy|bis|dup)$")


def closest_posts(doc_id, ids, n=3):
    """The real post ids nearest a missing one: one it extends (`cl78-x-a` for `cl78-x`), then the same leading part."""
    did = str(doc_id)
    m = STRAY_SUFFIX.match(did)
    out = [i for i in ids if m and i == m.group("base")]
    head = did.split("-", 1)[0]
    out += sorted(i for i in ids if i not in out and (i.startswith(did[:24]) or did.startswith(i[:24]) or i.split("-", 1)[0] == head))
    return out[:n]


def check_target(doc_id, op, new, old, posts=None):
    """M16 (F32, F45: an orchestrator updated a guessed id, `cl78-...-a`, `cl80-...-second`, and the board made a stray
    post of it): why this write to posts/<doc_id> is refused, or None.
    - `update` / `str-replace` change a post that exists; on a missing id they would make a stray post: refused, with
      the real ids nearest it (a new post is `kit.py step new`, `kit.py ask`, or a whole `set`).
    - a whole new post for a step (train and part) whose step already has a live post: refused, that post named
      (`step new` adopts it; it never makes a second one).
    `posts`: {id: post} of the board, read only when needed (a callable is called once)."""
    did = str(doc_id or "")
    if not did or did.startswith("_") or old:
        return None
    if op in ("update", "str_replace", "str-replace"):
        ids = list((posts() if callable(posts) else posts) or {})
        near = closest_posts(did, ids)
        return ("no post %s: an %s changes a post that exists, and this one would make a stray copy (F32/F45). Use the "
                "id `kit.py step new` returned%s; a new post is `kit.py step new`, `kit.py ask` or a whole `set`" % (
                    did, op.replace("_", "-"), (" (nearest: %s)" % ", ".join(near)) if near else ""))
    p = new if isinstance(new, dict) else {}
    if op == "set" and is_step(p):
        allp = (posts() if callable(posts) else posts) or {}
        tr, pt = str(p.get("train") or "").strip().lower(), str(p.get("part") or "").strip().lower()
        for i, q in allp.items():
            if i == did or str(i).startswith("_") or not isinstance(q, dict) or q.get("removed"):
                continue
            if str(q.get("train") or "").strip().lower() == tr and str(q.get("part") or "").strip().lower() == pt and is_step(q):
                return ("step %s on train %s already has its post %s: write to that id (`kit.py step new` adopts it and "
                        "never makes a second one); a second post for one step is a stray (F32/F45)" % (p.get("part"), p.get("train"), i))
    return None


# CL66 (the owner, 2026-11-27: "Why are you taking over antigravity orchestrator messages?"): two orchestrators can run
# at once (agy on a computer, one on the web). `_orchestrator.session_id` was one field each new orchestrator overwrote,
# so the clerk sent the agy one's words to the web one. Each orchestrator now keeps its own address, one top-level field
# per runtime and device (`addr_web`, `addr_agy_<device>`, `addr_cli_<device>`): an update merges top-level fields, so
# writing one's own never drops the other's, whatever version the writer read. Ported by P3.2d from origin/cl66.
ADDR_PREFIX = "addr_"


def address_key(platform, device=""):
    """The `_orchestrator` field holding one orchestrator's address: one per runtime, and per device off the web (two
    computers' CLI orchestrators are two addresses; a cloud session is reached by its id from anywhere: one `web`)."""
    pl = re.sub(r"[^a-z0-9]+", "-", str(platform or "generic").lower()).strip("-") or "generic"
    dev = re.sub(r"[^A-Za-z0-9]+", "-", str(device or "")).strip("-").lower()
    return ADDR_PREFIX + (pl if not dev or dev == pl else "%s_%s" % (pl, dev))


def legacy_key(orch):
    """The address field a board from before CL66 means by its lone `session_id`, read from the id's own shape: a cloud
    session id is the web's, `<slug>-orchestrator` a computer CLI's, anything else (an agy conversation id) `addr_legacy`.
    Its own `addr_legacy_*` key, never the runtime's: a write made from a stale read never replaces a newer real one."""
    o = orch if isinstance(orch, dict) else {}
    sid = str(o.get("session_id") or "")
    if not sid:
        return ""
    if sid.startswith(("session_", "cse_")):
        return ADDR_PREFIX + "legacy_web"
    if sid.endswith("-orchestrator"):
        return ADDR_PREFIX + "legacy_cli"
    return ADDR_PREFIX + "legacy"


def _runtime_of(key, entry):
    k = str(key)
    if k.startswith(ADDR_PREFIX + "legacy"):
        return k[len(ADDR_PREFIX + "legacy_"):] if k != ADDR_PREFIX + "legacy" else ""
    return str((entry or {}).get("platform") or "")


def orchestrator_addresses(orch, live=True):
    """[{key, session_id, platform, device, name, at, released_at}] from `_orchestrator`, oldest first; `live`: without
    the released ones. A lone `session_id` no entry holds is listed as its legacy entry, never dropped on a takeover."""
    o = orch if isinstance(orch, dict) else {}
    out = []
    for k, v in sorted(o.items()):
        if str(k).startswith(ADDR_PREFIX) and isinstance(v, dict) and str(v.get("session_id") or "").strip():
            out.append(dict(v, key=str(k), session_id=str(v["session_id"]).strip()))
    sid = str(o.get("session_id") or "").strip()
    if sid and not any(a["session_id"] == sid for a in out) and legacy_key(o) not in {a["key"] for a in out}:
        out.append({"key": legacy_key(o), "session_id": sid, "device": str(o.get("device") or ""), "legacy": True})
    if live:
        gone = {a["session_id"] for a in out if a.get("released_at")}
        out = [a for a in out if not a.get("released_at") and a["session_id"] not in gone]
        real = {_runtime_of(a["key"], a) for a in out if not str(a["key"]).startswith(ADDR_PREFIX + "legacy")}
        out = [a for a in out if not (str(a["key"]).startswith(ADDR_PREFIX + "legacy_") and _runtime_of(a["key"], a) in real)]
    return sorted(out, key=lambda a: str(a.get("at") or ""))


def address_fields(orch, me, platform, device="", name="", now="", release=False):
    """The fields `kit.py address` writes on `_orchestrator` for orchestrator `me`: its own `addr_*` field (set, or
    released), the lone legacy `session_id` kept as its own entry when it is another runtime's, and `session_id` (what
    older readers use) moved to `me` only when it named nobody, its own predecessor or a released address. Release:
    `session_id` passes to another live orchestrator, if any."""
    o = orch if isinstance(orch, dict) else {}
    me = str(me or "").strip()
    if not me:
        raise ValueError("no session id: an address needs this orchestrator's own id")
    key = address_key(platform, device)
    prev = o.get(key) if isinstance(o.get(key), dict) else {}
    sid = str(o.get("session_id") or "").strip()
    fields = {}
    lk = legacy_key(o)
    held = {str(v.get("session_id") or "") for k, v in o.items() if str(k).startswith(ADDR_PREFIX) and isinstance(v, dict)}
    if sid and sid != me and sid not in held and lk and _runtime_of(lk, {}) != str(platform or "") \
            and not isinstance(o.get(lk), dict):
        fields[lk] = {"session_id": sid, "device": str(o.get("device") or ""), "at": str(o.get("updated_at") or now),
                      "legacy": True}
    if release:
        fields[key] = dict(prev or {"session_id": me}, released_at=now)
        if sid == me:
            others = [a for a in orchestrator_addresses(o) if a["key"] != key and a["session_id"] != me]
            fields["session_id"] = others[-1]["session_id"] if others else ""
        return fields
    fields[key] = {"session_id": me, "platform": str(platform or ""), "device": str(device or ""),
                   "name": str(name or me), "at": now}
    released = {str(v.get("session_id") or "") for k, v in o.items()
                if str(k).startswith(ADDR_PREFIX) and isinstance(v, dict) and v.get("released_at")}
    mine_legacy = sid not in held and _runtime_of(lk, {}) == str(platform or "")
    if not sid or sid == me or sid == str(prev.get("session_id") or "") or sid in released or mine_legacy:
        fields["session_id"] = me
    return fields


def orchestrator_targets(post_id, post, orch):
    """The session ids the owner's words for "the orchestrator" go to, for a comment on `post_id`: the orchestrator that
    owns the post (its `orchestrator`, CL49, else the split on `_orchestrator`), else every live orchestrator listed.
    `_orchestrator` itself is everyone's: its own `orchestrator` field (a claim's mark) never narrows it."""
    p = post if isinstance(post, dict) else {}
    o = orch if isinstance(orch, dict) else {}
    if str(post_id) != "_orchestrator":
        own = str(p.get("orchestrator") or "").strip()
        if own:
            return [own]
        sp = o.get("split")
        keys = {str(post_id).lower(), str(p.get("part") or "").strip().lower()} - {""}
        for who, items in (sp.items() if isinstance(sp, dict) else []):
            lst = items if isinstance(items, list) else [items]
            if keys & {str(x).strip().lower() for x in lst}:
                return [str(who)]
    return list(dict.fromkeys(a["session_id"] for a in orchestrator_addresses(o)))


def other_owner(post_id, post, orch=None, me=""):
    """M16 (F29: orchestrator 4 answered the owner's question meant for the Antigravity orchestrator and marked it read):
    the address of the other orchestrator that owns this post (its `orchestrator`, CL49, or the split on `_orchestrator`),
    or "" when it is this one's (`me`), nobody's, or `me` is unknown (no id: never judged on a guess)."""
    me = str(me or "").strip()
    if not me:
        return ""
    p = post if isinstance(post, dict) else {}
    own = str(p.get("orchestrator") or "").strip()
    if own:
        return "" if own == me else own
    sp = (orch or {}).get("split") if isinstance(orch, dict) else None
    keys = {str(post_id).lower(), str(p.get("part") or "").strip().lower()} - {""}
    for who, items in (sp.items() if isinstance(sp, dict) else []):
        if str(who) == me:
            continue
        lst = items if isinstance(items, list) else [items]
        if keys & {str(x).strip().lower() for x in lst}:
            return str(who)
    return ""


# CL62 (the owner, 2026-11-27 03:15 and 03:18: "Why was there a handover instead of it just asking you to run the resume
# command?"): no free-text hand-over. A step-state claim ("M2 and M3 wait on M1") under _orchestrator went stale within
# minutes and a successor followed it over the queue; resume computes step state from the board, so it is never written.
# NR1 (the owner, 2026-12-10: "nothing should rely on regex to enforce stuff"): the claim is read by what it names, not
# by its verbs (the old STEP_STATE matched "waits on", "is blocked by", "goes after"...): an agent's comment under
# _orchestrator that names two steps or more by their part names (the names `kit.py step new` writes, as guard_rules'
# STEP_NAME) states how steps stand to each other, which is the board's to compute; one step's news goes on its post.
STEP_NAME = re.compile(r"\b[A-Z][A-Z0-9]{0,5}\d+[a-z]?\b")
# signal: CL62's rule is about how steps stand to each other, which takes two steps; one is that step's own news
HANDOVER_STEPS = 2


def step_names(text):
    """The distinct part names in a comment's own words (QUOTED taken out first), in order."""
    out = []
    for n in STEP_NAME.findall(QUOTED.sub("", str(text or ""))):
        if n not in out:
            out.append(n)
    return out


def check_comment(doc_id, c, post=None, parts=None):
    """Why this agent's comment is refused, or None. `parts`: a callable giving the board's part names (read only for a
    comment under _orchestrator), so a ledger id (R6, NR1) is not taken for a step; without it every name counts."""
    if not isinstance(c, dict) or c.get("from") == "owner" or c.get("like"):          # no `from`: an agent that left it out
        return None
    if c.get("post_id") == "_orchestrator":
        names = step_names(c.get("text"))
        if len(names) >= HANDOVER_STEPS and parts is not None:
            try:
                known = {str(x).upper() for x in (parts() or ())}
            except Exception:  # noqa: BLE001 - a board that cannot be read: every name counts
                known = None
            names = names if known is None else [n for n in names if n.upper() in known]
        if len(names) >= HANDOVER_STEPS:
            return ("a comment under _orchestrator naming steps %s is a hand-over line, and there is none (CL62): resume computes what "
                    "waits on what from the board, and a successor runs `python3 -I .kit/kit.py resume --role orchestrator` and "
                    "nothing else. A step that should not start: `python3 -I .kit/kit.py hold <post> --why \"...\"`; the owner's "
                    "decision: a comment under the post it concerns, quoting him." % ", ".join(names[:4]))
    if str(doc_id).startswith("welcome-") or c.get("kind") == "review" or (post or {}).get("column") == "question":
        return None
    hit = next(iter(questions(QUOTED.sub("", str(c.get("text") or "")))), None)
    if not hit:
        return None
    return ("this asks him in a thread (%r): a choice of his is a question post: `python3 -I .kit/kit.py ask --title ... --option A "
            "--option B --default A --deadline <date>`, and this comment points to it. A step in his direction needs no asking: do it, "
            "then say so." % hit[:60])


def questions(text):
    """NR1 (the owner, 2026-12-10: "nothing should rely on regex to enforce stuff"): the sentences that ask, by their
    mark alone (a "?" ends them), never by a list of phrases: under a step's post, an agent's question is about that
    step, which its side decides (the orchestrator launches and lands, a part does its own), so it is never his to
    answer in a thread. Only the last sentence counts ("Why did it loop? The trunk moved." answers itself). Quoted text
    and code are taken out before (QUOTED). A request with no question mark ("A Like here launches it") is not caught:
    the price of matching no words."""
    sents = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n", str(text or "")) if s.strip()]
    return sents[-1:] if sents and sents[-1].endswith("?") else []      # a question the comment answers asks nothing
