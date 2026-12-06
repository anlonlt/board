"""What a post or a comment an agent writes must be, checked by the script that writes it (board_cli.py), not by a guide.

- A post's lane follows what it is: options or kind question -> question (he chooses), minutes or runner owner -> todo (he
  does something); an unknown lane is refused. Nothing he must choose or do waits in the news lane or in a thread.
- An agent's comment never asks him for a choice (a Like, "should I", "which one"): that is a question post (`kit.py ask`).
- Under `full_auto` a question says which of the few things only he can give it needs.
- A step is complete only with the proof `kit.py done` left on it, for the very fields it proved.
The owner's own writes (the page) do not come through here. Wording is matched in English; a Like's sign in any language.
"""
import hashlib
import json
import re

LANES = ("todo", "question", "info", "done")
NEEDS = {"senses": "his ears, eyes or phone", "taste": "a taste only he can judge", "money": "money", "licence": "a licence or a gate",
         "direction": "a change of direction", "delete": "deleting something of his", "access": "an account or access only he has"}
PROVED = ("verdict", "bars", "check", "breaks", "asked", "not_checked", "artifacts", "body")
ASK = re.compile("|".join((
    r"\b(?:an?|one|tap|your)\s+(?:\U0001F44D|thumbs?[ -]?up|like)\s*(?:here|below|if|to\b|=|means|launches|on (?:this|it|my)|on proposal)",
    r"\b(?:an?|one)\s+(?:\U0001F44D|thumbs?[ -]?up|like)\s+is\b",
    r"\btap\s+\U0001F44D", r"\U0001F44D\s*(?:if|=|here|means|launches)", r"\blike (?:this|it|here) (?:to|and|if)\b",
    r"\b(?:should|shall|may) I\b[^.?!\n]*\?", r"\b(?:do you|would you(?: like)?) want\b[^.?!\n]*\?", r"(?:^|[.!?:]\s+|\byou\s+)want me to\b",
    r"\bis it ok(?:ay)? (?:if|to)\b", r"\bconfirm (?:before|and) (?:I|we)\b", r"\bgive me (?:the|a|your) (?:go|green light|ok|okay|yes)\b",
    r"^\s*(?:please )?(?:pick|choose) (?:between |one\b|[A-Z1-9]\b)", r"\btell me which\b", r"\blet me know (?:which|if you(?:'d| would)? (?:want|like)|whether)\b",
    r"^\s*(?:\*\*)?question(?:\*\*)?\s*:", r"\bon your (?:yes|go),?\s+(?:I|we|it)\b")), re.I | re.M)
QUOTED = re.compile(r"^\s*>.*$|```.*?```|`[^`\n]*`|\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d", re.M | re.S)


def autonomy(cfg):
    a = ((cfg or {}).get("kit") or {}).get("autonomy") or {}
    if a.get("auto_defaults") or a.get("carry_on"):
        return "full_auto"
    return str(a.get("level") or "balanced")


def autonomy_lines(cfg):
    lvl = autonomy(cfg)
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


def _state_mod():
    import os
    import sys
    here = os.path.dirname(os.path.realpath(__file__))
    for cand in (here, os.path.dirname(here)):
        if os.path.isdir(os.path.join(cand, "kitcore")):
            if cand not in sys.path:
                sys.path.insert(0, cand)
            try:
                from kitcore import state
                return state
            except ImportError:
                pass
    return None


def is_complete(p):
    st_mod = _state_mod()
    if st_mod is not None:
        return st_mod.is_complete_status((p or {}).get("status") if isinstance(p, dict) else p)
    raw = str((p or {}).get("status") or "").strip().lower() if isinstance(p, dict) else str(p or "").strip().lower()
    return raw in ("complete", "completed", "done") or raw.startswith(LANDED_WORD)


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
    if (is_step(p) or is_step(old)) and is_complete(p) and not is_complete(old) and not proved(p):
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
    if (is_complete(p) or p.get("column") == "done") and p.get("working_by"):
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
STEP_STATE = re.compile(r"\b[A-Z]{1,4}\d+[a-z]?(?:\s*(?:,|and|&|\+)\s*[A-Z]{1,4}\d+[a-z]?)*\s+(?:still\s+)?"
                        r"(?:waits?|waiting|are waiting|is waiting|stays? behind|(?:is |are )?blocked|(?:is |are )?held|go(?:es)? after|come?s? after)"
                        r"\s+(?:on|for|behind|by|until)?\s*[A-Z]{1,4}\d+[a-z]?\b")


def check_comment(doc_id, c, post=None):
    """Why this agent's comment is refused, or None."""
    if not isinstance(c, dict) or c.get("from") == "owner" or c.get("like"):          # no `from`: an agent that left it out
        return None
    if c.get("post_id") == "_orchestrator":
        hit = STEP_STATE.search(QUOTED.sub("", str(c.get("text") or "")))
        if hit:
            return ("a step's state under _orchestrator (%r) is a hand-over line, and there is none (CL62): resume computes what "
                    "waits on what from the board, and a successor runs `python3 -I .kit/kit.py resume --role orchestrator` and "
                    "nothing else. A step that should not start: `python3 -I .kit/kit.py hold <post> --why \"...\"`; the owner's "
                    "decision: a comment under the post it concerns, quoting him." % hit.group(0).strip()[:60])
    if str(doc_id).startswith("welcome-") or c.get("kind") == "review" or (post or {}).get("column") == "question":
        return None
    hit = ASK.search(QUOTED.sub("", str(c.get("text") or "")))
    if not hit:
        return None
    return ("this asks him in a thread (%r): a choice of his is a question post: `python3 -I .kit/kit.py ask --title ... --option A "
            "--option B --default A --deadline <date>`, and this comment points to it. A step in his direction needs no asking: do it, "
            "then say so." % hit.group(0).strip()[:60])
