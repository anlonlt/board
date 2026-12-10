"""kitcore.review: single source of truth for review mode, needs_review, briefs, and verdict records (P1.5a)."""
import os
import random

from kitcore import board_store, common, state

# SW1: the one default of kit.review.auto (install.py reads it from here; the guides say "milestone").
REVIEW_AUTO_DEFAULT = "milestone"
REVIEW_MODES = ("all", "milestone", "off")

_CFG_GETTER = None
_HOOKS = {
    "get_post": None,
    "get_comment": None,
    "post_comments": None,
    "board_write": None,
    "record_refusal": None,
    "refusal_kind": None,
    "needs_review": None,
}


def register_config_getter(fn):
    """Allow scripts/kit.py to share _kit_config patches with kitcore.review."""
    global _CFG_GETTER
    _CFG_GETTER = fn


def register_hooks(**kw):
    """Allow scripts/kit.py to keep legacy test patches visible to kitcore.review."""
    for k, v in kw.items():
        if k in _HOOKS:
            _HOOKS[k] = v


def _cfg(cfg=None):
    if cfg is not None:
        return cfg
    if _CFG_GETTER is not None:
        return _CFG_GETTER()
    return common.config()


def _as_list(v):
    if v is None:
        return []
    return list(v) if isinstance(v, (list, tuple)) else [v]


def review_mode(cfg=None):
    """kit.review.auto as the code acts on it: one of REVIEW_MODES; missing or unknown -> REVIEW_AUTO_DEFAULT."""
    rv = (_cfg(cfg).get("kit") or {}).get("review") or {}
    mode = str(rv.get("auto") or REVIEW_AUTO_DEFAULT).strip().lower()
    return mode if mode in REVIEW_MODES else REVIEW_AUTO_DEFAULT


def _audit_of(post):
    a = (post or {}).get("audit")
    return a if isinstance(a, dict) else {}


def _audit_has_manual(audit):
    if not isinstance(audit, dict) or not audit:
        return False
    if audit.get("manual"):
        return True
    cases = [c for c in _as_list(audit.get("cases")) if isinstance(c, dict)]
    return any(bool(c.get("manual")) for c in cases)


def _touches_other_pillar(post, audit, touched_pillars=None):
    p = post if isinstance(post, dict) else {}
    if audit.get("cross_pillar") or p.get("cross_pillar"):
        return True
    own = str(p.get("pillar") or p.get("domain") or audit.get("own_pillar") or "").strip().lower()
    pillars = [
        str(x).strip().lower()
        for x in (touched_pillars if touched_pillars is not None else (audit.get("pillars") or p.get("touched_pillars") or []))
        if str(x).strip()
    ]
    if not pillars:
        return False
    if own:
        return any(pl != own for pl in pillars)
    return len(set(pillars)) > 1


def needs_review_reason(post, cfg=None, touched_pillars=None):
    """CL75 / RV1 (P1.5b): why step `post` needs a review, or '' when `done` passing is enough.
    Under mode='milestone' (the default): review only when the step is a milestone, the audit marks a manual case,
    or it touches a module another pillar owns."""
    p = post if isinstance(post, dict) else {}
    mode = review_mode(cfg)
    if mode == "off":
        return ""
    if mode == "all":
        return "all" if p.get("review_auto") is not False else ""
    if p.get("review_auto") is False:
        return ""
    if p.get("review_auto") is True or p.get("milestone") is True:
        return "milestone"
    audit = _audit_of(p)
    if _audit_has_manual(audit):
        return "manual case in audit"
    if _touches_other_pillar(p, audit, touched_pillars=touched_pillars):
        return "cross-pillar touch"
    return ""


def needs_review(post, cfg=None, touched_pillars=None):
    """True when step `post` gets an automatic per-step review (CL75 / RV1)."""
    return bool(needs_review_reason(post, cfg=cfg, touched_pillars=touched_pillars))


def lands_after_review(cfg=None):
    """Work reaches the trunk after its review (kit.land), where the kit may push the trunk and reviews run."""
    k = _cfg(cfg).get("kit") or {}
    if k.get("land"):
        return k["land"] == "after_review"
    return bool(k.get("trunk_push")) and review_mode(cfg) != "off"


def review_due(post, cfg=None):
    """A finished step whose review never started: its orchestrator was replaced before it ticked the task (its task
    list dies with it) and the next one, shown open steps only, had nothing to tick. Only steps made since
    kit.review.since (install.py stamps it): a project's past is not reviewed again."""
    p = post if isinstance(post, dict) else {}
    c = _cfg(cfg)
    rv = (c.get("kit") or {}).get("review") or {}
    since = str(rv.get("since") or "")
    need_fn = _HOOKS["needs_review"]() if _HOOKS.get("needs_review") else needs_review
    return bool(
        since
        and review_mode(c) != "off"
        and str(p.get("created_at") or "") >= since
        and state.post_state(p) == "done"
        and str(p.get("column") or "") not in ("done", "question", "todo")
        and (p.get("session_id") or p.get("verdict"))
        and need_fn(p)
        and not (p.get("review") or p.get("review_id") or p.get("review_started"))
    )


def review_sample(bars, seed=None):
    """The bars a step review reruns: one in five picked at random (at least one), plus every bar marked [visual].
    The part cannot know which, so cutting corners on any claim does not pay; the review stays a few thousand tokens."""
    bars = [str(b).strip() for b in _as_list(bars) if str(b).strip()]
    if seed is None and os.environ.get("KIT_SAMPLE_SEED"):
        seed = int(os.environ["KIT_SAMPLE_SEED"])
    rng = random.Random(seed) if seed is not None else random.SystemRandom()
    visual = [b for b in bars if "[visual]" in b.lower()]
    rest = [b for b in bars if b not in visual]
    n = max(1, (len(rest) + 4) // 5) if rest else 0
    picked = set(rng.sample(rest, n)) if rest else set()
    return [b for b in bars if b in picked or b in visual]


# P4.1b, the owner's rule (2026-12-08): before saying something is absent, search everywhere and name the places
# searched; otherwise say "not found in ...". The review flags a claim of absence in a post that names no search.
ABSENT = __import__("re").compile(r"(?i)\b(never (?:planned|measured|built|done|asked|merged|recorded)|nothing (?:else )?"
                                  r"(?:checks|tests|covers|holds|records|does)|no (?:step|test|check|post|branch|commit|plan) "
                                  r"(?:for|holds|has|covers|does|exists)|does(?: not|n't) exist|is(?: not|n't) (?:there|anywhere)|"
                                  r"absent|no such)\b")
SEARCHED = __import__("re").compile(r"(?i)\b(searched|kit\.py find|not found in|grep|git log -S|looked in)\b")
ABSENCE_FIELDS = ("lead", "body", "handoff", "report", "not_checked", "result")


def absence_claims(post):
    """[sentence] of a post's text that says something is absent and names no search (P4.1b)."""
    import re
    out = []
    for f in ABSENCE_FIELDS:
        for s in re.split(r"(?<=[.!?])\s+|\n+", str((post or {}).get(f) or "")):
            if ABSENT.search(s) and not SEARCHED.search(s):
                out.append(" ".join(s.split())[:200])
    return out


def review_brief(post, seed=None):
    """What a step review rechecks, written into its prompt: RV1 reads inputs from `audit` first when present
    (queries, classified hits, tests, manual cases, cross-pillar touches), falling back to legacy `intent`."""
    p = post if isinstance(post, dict) else {}
    lines = []
    audit = _audit_of(p)
    if audit:
        lines.append(
            "Ask FIRST, before any rerun of the tests: does it do what the owner asked? Inputs come from the step's audit."
        )
        queries = [str(q).strip() for q in _as_list(audit.get("queries")) if str(q).strip()]
        if queries:
            lines.append("- audit queries: %s" % ", ".join(queries))
        hits = audit.get("hits")
        classes = audit.get("classes") if isinstance(audit.get("classes"), dict) else {}
        if hits is not None or classes:
            cls_txt = ", ".join("%s=%s" % (k, v) for k, v in sorted(classes.items())) if classes else ""
            lines.append("- audit hits: %s%s" % (len(hits) if isinstance(hits, list) else hits, (" (%s)" % cls_txt) if cls_txt else ""))
        tests = [str(t).strip() for t in _as_list(audit.get("tests")) if str(t).strip()]
        if tests:
            lines.append("- audit tests: %s" % ", ".join(tests))
        manual = audit.get("manual")
        if manual:
            lines.append("- manual case (perform by hand): %s" % (", ".join(map(str, manual)) if isinstance(manual, list) else str(manual)))
        for c in [c for c in _as_list(audit.get("cases")) if isinstance(c, dict) and c.get("manual")]:
            lines.append("- manual case %s: %s" % (c.get("id") or "?", str(c.get("manual") or c.get("text") or "").strip()))
        if _touches_other_pillar(p, audit):
            lines.append("- cross-pillar touch: verify boundaries with %s" % ", ".join(map(str, _as_list(audit.get("pillars") or p.get("touched_pillars") or ["other pillar"]))))
    else:
        it = p.get("intent") if isinstance(p.get("intent"), dict) else {}
        cases = [c for c in _as_list(it.get("cases")) if isinstance(c, dict) and c.get("id")]
        lines.append(
            "Ask FIRST, before any rerun of the tests: does it do what he meant? Try these cases as he would, the [outside] "
            "ones first, and one of your own that nothing below names; a miss is `redirect` whatever the tests say."
        )
        if it.get("goal"):
            lines.append("- his goal: %s" % str(it["goal"]).strip())
        lines += [
            "- %s%s: %s%s"
            % (
                c["id"],
                " [outside]" if c.get("outside") else "",
                str(c.get("text") or "").strip(),
                (" (not covered: %s)" % c["not_covered"])
                if c.get("not_covered")
                else (" (manual, do it by hand: %s)" % c["manual"])
                if c.get("manual")
                else "",
            )
            for c in cases
        ]
        if cases:
            lines.append(
                "- a case counts as tested only when a test named for it (test_I1_..., test_stress_I1_...) ran in the "
                "post's check and passed, and a stress test failed under breaks (CL80; done checked that): read those "
                "tests and judge whether they test what he meant; a `manual` case you perform yourself"
            )
        if it.get("real"):
            lines.append("- real data: %s" % str(it["real"]).strip())
        if not cases:
            lines.append("- (no intent written on the post: judge it against his words and the task's purpose, not its tests)")
    asked = [a for a in _as_list(p.get("asked")) if isinstance(a, dict)]
    if asked:
        lines.append("His words that started this step (judge the work against them, not against the post's summary):")
        lines += ['- "%s" (comment %s)' % (str(a.get("quote") or "").strip(), a.get("id")) for a in asked]
    claims = absence_claims(p)
    if claims:
        lines.append("Claims of absence that name no search (the owner's rule: search everywhere first, `kit.py find`, "
                     "and name the places; else \"not found in ...\"): each is a finding")
        lines += ["- absence claimed: %s" % c for c in claims[:5]]
    picked = review_sample(p.get("bars"), seed=seed)
    if picked:
        lines.append("Recheck these claims (a random sample: one bar in five, and every [visual] one); rerun, do not reread:")
        lines += ["- recheck: %s" % b for b in picked]
    if str(p.get("shot") or "").strip():
        lines.append(
            "Visual: run `python3 -I .kit/kit.py pair %s`, look at the two pictures blind, answer with "
            "`--answer A|B`, and say what you saw." % (p.get("_id") or "<post>")
        )
    return "\n" + "\n".join(lines) if lines else ""


def route_verdict(post, verdict):
    """CL74 (P1.5b): route a review verdict.
    - `redirect` returns directly to the part's own session (never wakes the orchestrator);
    - `continue` reaches the orchestrator to land;
    - `stop` escalates to the owner via the orchestrator."""
    p = post if isinstance(post, dict) else {}
    v = str(verdict or "").strip().lower()
    orch = str(p.get("review_orchestrator") or p.get("orchestrator") or "")
    part = str(p.get("session_id") or p.get("working_by") or "")
    if v == "redirect":
        return {
            "verdict": "redirect",
            "target": "part",
            "session_id": part,
            "notify_orchestrator": False,
            "action": "fix_and_recheck",
        }
    if v == "continue":
        return {
            "verdict": "continue",
            "target": "orchestrator",
            "session_id": orch,
            "notify_orchestrator": True,
            "action": "land",
        }
    return {
        "verdict": v or "stop",
        "target": "owner",
        "session_id": orch,
        "notify_orchestrator": True,
        "action": "owner_decides",
    }


def reviewed_commit(pid, post, seen=""):
    """CL71 / CL65: the commit the step's last review read: its post's review_commit, or the `commit` of its newest
    review comment (CR-<post>, CR-<post>-2, ...) when that one is newer (a re-review whose commit never reached the post)."""
    fn = _HOOKS["post_comments"]() if _HOOKS.get("post_comments") else None
    try:
        cs = fn(pid) if fn else {}
    except Exception:  # noqa: BLE001
        cs = {}
    rows = sorted(
        (str(c.get("created_at") or ""), str(c.get("commit") or ""))
        for i, c in (cs or {}).items()
        if isinstance(c, dict) and (str(i).startswith("CR-") or c.get("kind") == "review") and c.get("commit")
    )
    for _, c in reversed(rows):
        if common.git("cat-file", "-e", c + "^{commit}").returncode != 0:
            continue
        if not seen or (c != seen and common.git("merge-base", "--is-ancestor", seen, c).returncode == 0):
            return c
        break
    return seen


def commit_matches_review(post, target_commit, pid=None):
    """CL65 (P1.5b): verify that `target_commit` matches the exact commit recorded by `review.record(commit)`."""
    p = post if isinstance(post, dict) else {}
    seen = str(p.get("review_commit") or "").strip()
    if pid:
        seen = reviewed_commit(pid, p, seen=seen) or seen
    target = str(target_commit or "").strip()
    if not seen:
        return {"ok": False, "reviewed_commit": "", "target_commit": target, "why": "no review_commit recorded on post"}
    if not target:
        return {"ok": False, "reviewed_commit": seen, "target_commit": "", "why": "no target commit given"}
    match = target == seen or target.startswith(seen) or seen.startswith(target)
    return {
        "ok": match,
        "reviewed_commit": seen,
        "target_commit": target,
        "why": "" if match else ("target commit %s differs from reviewed commit %s" % (target[:12], seen[:12])),
    }


def record(pid, verdict, review_id, commit=None):
    """CL71 / CL65: a review's verdict on its step's post, with the commit it read, whatever started the review:
    `review_commit` on the post and `commit` on its comment, so `land` merges what was read."""
    get_post = _HOOKS["get_post"]() if _HOOKS.get("get_post") else None
    p = (get_post(pid) if get_post else None) or {}
    if not p:
        return {"ok": False, "why": "no post %s on this board" % pid}
    # CA2 (R8, command audit 2026-12-10 § 2): a verdict that read nothing routes a step to land: a review id with no
    # comment on the board, or a step that is not complete, is refused
    if not state.is_complete(p):
        return {"ok": False, "why": "%s is not complete (status %r): a review reads a step its part finished with `kit.py done`"
                % (pid, str(p.get("status") or ""))}
    get_cmt = _HOOKS["get_comment"]() if _HOOKS.get("get_comment") else None
    if get_cmt is not None and not get_cmt(review_id):
        return {"ok": False, "why": "no comment %s on this board: the review's verdict is its comment; post it first" % review_id}
    br = str((p.get("proof") or {}).get("branch") or p.get("branch") or "")
    sha = ""
    if commit:
        sha = common.git("rev-parse", "-q", "--verify", commit + "^{commit}").stdout.strip()
        if not sha:
            return {"ok": False, "why": "%s is no commit here (fetch it first)" % commit}
    elif br:
        # signal: a network fetch of one step branch from origin; the number only cuts a stalled fetch
        common.git("fetch", "-q", "origin", "+refs/heads/%s:refs/remotes/origin/%s" % (br, br), timeout=300)
        sha = common.git("rev-parse", "-q", "--verify", "refs/remotes/origin/%s^{commit}" % br).stdout.strip()
    fields = {"review": verdict, "review_id": review_id}
    if str(verdict or "").lower() == "redirect":
        get_cmt = _HOOKS["get_comment"]() if _HOOKS.get("get_comment") else None
        rec_ref = _HOOKS["record_refusal"]() if _HOOKS.get("record_refusal") else None
        ref_kind = _HOOKS["refusal_kind"]() if _HOOKS.get("refusal_kind") else None
        c = (get_cmt(review_id) if get_cmt else None) or {}
        if rec_ref:
            rec_ref(pid, c.get("text") or "", (ref_kind(c.get("text")) if ref_kind else None) or "review redirect")
    if sha:
        fields["review_commit"] = sha
    bw = _HOOKS["board_write"]() if _HOOKS.get("board_write") else board_store.write
    ok = bw("update", "posts", pid, fields)
    c_ok = bw("update", "comments", review_id, {"commit": sha}) if sha else False
    route = route_verdict(p, verdict)
    return {
        "ok": bool(ok),
        "post": pid,
        "review": verdict,
        "review_commit": sha,
        "comment_marked": bool(c_ok),
        "route": route,
        "why": "" if sha else "its post names no branch: no commit recorded",
    }


reviewed = record
