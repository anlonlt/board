"""kitcore.learner (LR2): what code flags as a miss, and the learner subagent's brief, report and fix for each flag.

The owner, chat 2026-12-12: "when will the learner subagent run?" and "Why are all these being missed?". The design
(comments orch14-rs1-fu-audit point 2, orch14-rs1-learner-split): code where the work is mechanical, a model only where
it judges. Code flags; only on a flag does one learner subagent (`.claude/agents/kit-learner.md`, model haiku or
flash, like kit-distiller) read the session against its stages, say why it was missed, and open the fix.

Flags, all read from the board and the memory, no model call:
- miss: a step landed with no intent, or with more than half of its pieces (2 or more) still open (RS1: intent null,
  0 of 7 items done); or one filed by hand, `kit.py learn flag <post> --why` (a miss that leaves no trace);
- repeat: a redo cause counted 2+ times by the redo log (kitcore.redo.redo_causes: counted there, never here);
- correction: the owner's word under a step after it landed (his comment, or a "Context from the owner" comment).
Orphans, a promised job with no step (the owner's context comment of 12-12 13:40), are not the learner's: resume names
each at the top until a step names it or `kit.py learn close` closes it: a question open past its deadline, a landed
post's "Not done" / "To plan" / "Next" line that names no step.

A report closes its flag: the fix is an item of the open job of that train (R31, D6), a new step only when none is;
the full report is a comment under that job; a principle reword goes to the owner as a grouping proposal (DS1); a stage
change or a probe is kept in `learn/probes.jsonl`, which IT1 reads (`probes()`). Nothing here edits ROLE_STAGES or the
ledger itself. Files live under the memory directory, `learn/`.
"""
import json
import os
import re
from datetime import datetime, timedelta, timezone

from kitcore import state as _state

SINCE = "2026-12-10T00:00:00Z"          # the learner's start: older steps were audited by hand (R1j), never re-flagged
LEARNER_KINDS = ("miss", "correction", "repeat")
CHANGE_KINDS = ("stage", "principle", "probe")
ORPHAN_HEAD = re.compile(r"^\s*(?:#+\s*|\*\*)?(not done|to plan|next)\b[^\n]*$", re.I | re.M)
PART_CODE = re.compile(r"\b([A-Z]{1,4}\d+[a-z]?)\b")
AGENT_LINE = ("- Learner: %d flag(s) open (%s): a subagent `kit-learner` (model: haiku or flash) with the prompt "
              "`python3 -I .kit/kit.py learn run`, and nothing else")


# ---------------------------------------------------------------- files

def learn_dir(md):
    return os.path.join(md, "learn")


def _rows(path):
    out = []
    try:
        with open(path, encoding="utf-8") as fh:
            for ln in fh:
                ln = ln.strip()
                if ln:
                    try:
                        out.append(json.loads(ln))
                    except ValueError:
                        continue
    except OSError:
        pass
    return out


def _append(path, row):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "a", encoding="utf-8", newline="\n") as fh:
        fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")


def _now(now=None):
    if hasattr(now, "strftime"):
        return now.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if now.tzinfo else now.strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(now, (int, float)):
        return datetime.fromtimestamp(now, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def closed_ids(md):
    return {r.get("flag") for r in _rows(os.path.join(learn_dir(md), "closed.jsonl"))}


def probes(md):
    """IT1 reads the learner's output here: [{flag, post, kind, target, wording, at}], oldest first."""
    return _rows(os.path.join(learn_dir(md), "probes.jsonl"))


# ---------------------------------------------------------------- the flags (code, no model)

def _landed(p, since):
    at = str(p.get("landed_at") or "")
    return bool(at) and at >= since and _state.is_complete(p)


def _a_step(pid, p):
    """A launched step's post: not a question, a land or red-on-main record, nor the board's own rows."""
    return not (pid.startswith(("_", "land-", "red-", "q-")) or p.get("kind") == "question" or p.get("removed")
                or not str(p.get("part") or "").strip())


def _pieces(p):
    rows = [x for x in (p.get("subtasks") or []) if isinstance(x, dict)]
    return [x for x in rows if _state.row_status(x) not in ("done", "dropped", "drop")], rows


def _miss_why(p):
    why = []
    if not p.get("intent"):
        why.append("landed with no intent")
    open_, rows = _pieces(p)
    if len(open_) >= 2 and len(open_) * 2 > len(rows):
        why.append("landed with %d of %d pieces still open" % (len(open_), len(rows)))
    return why


def _owner_word(c):
    who = str(c.get("from") or c.get("author") or "").strip().lower()
    return who == "owner" or (c.get("kind") == "context" and "the owner" in str(c.get("text") or "")[:80].lower())


def flags(md, posts, comments, root=None, since=SINCE, redo=None):
    """The open flags the learner runs on, by kind (miss, correction, repeat), the freshest first: [{id, kind, post, why}].
    `redo`: kitcore.redo.redo_causes' rows (read by the caller; a test passes its own)."""
    done = closed_ids(md)
    out = []
    for r in _rows(os.path.join(learn_dir(md), "flags.jsonl")):     # filed by hand: a miss with no trace
        if r.get("id") and r["id"] not in done and r["id"] not in {x["id"] for x in out}:
            out.append({"id": r["id"], "kind": r.get("kind") or "miss", "post": r.get("post") or "",
                        "why": r.get("why") or "filed by hand"})
    for pid, p in sorted(posts.items()):
        if not isinstance(p, dict) or not _a_step(pid, p) or not _landed(p, since):
            continue
        why = _miss_why(p)
        if why and "miss:%s" % pid not in done:
            out.append({"id": "miss:%s" % pid, "kind": "miss", "post": pid, "why": "; ".join(why),
                        "at": str(p.get("landed_at") or "")})
    for cid, c in sorted(comments.items()):
        p = posts.get(str(c.get("post_id") or "")) if isinstance(c, dict) else None
        if not p or not _a_step(c["post_id"], p) or not _landed(p, since) or not _owner_word(c):
            continue
        if str(c.get("created_at") or "") > str(p.get("landed_at") or "") and "correction:%s" % cid not in done:
            out.append({"id": "correction:%s" % cid, "kind": "correction", "post": c["post_id"],
                        "why": "the owner's word after it landed: %s" % str(c.get("text") or "")[:160],
                        "at": str(c.get("created_at") or "")})
    for r in redo or []:
        if int(r.get("count") or 0) < 2 or r.get("design"):
            continue                                 # a cause already handed to its step (redo_raise) is not re-learned
        fid = "repeat:%s" % re.sub(r"[^a-z0-9]+", "-", str(r.get("cause") or "").lower()).strip("-")[:80]
        if fid not in done and str(r.get("last") or "") >= since:
            out.append({"id": fid, "kind": "repeat", "post": (r.get("steps") or [""])[-1],
                        "why": "%s, %d times (%s)" % (r.get("cause"), r["count"], ", ".join((r.get("steps") or [])[:4]))})
    order = {k: i for i, k in enumerate(("miss", "correction", "repeat"))}
    out = sorted(out, key=lambda f: (f.get("at") or "", f["id"]), reverse=True)        # the freshest first
    return sorted(out, key=lambda f: order.get(f["kind"], 9))                         # stable: by kind, then fresh


def file_flag(md, post, why, kind="miss", by="", now=None):
    """`kit.py learn flag <post> --why W`: a miss code cannot see (I7), filed by hand (the orchestrator's audit)."""
    if kind not in LEARNER_KINDS:
        return {"ok": False, "error": "kind is one of %s" % ", ".join(LEARNER_KINDS)}
    if not str(why or "").strip():
        return {"ok": False, "error": "--why: what was missed, in one line"}
    fid = "%s:%s:%s" % (kind, post, _now(now)[:16].replace(":", ""))
    _append(os.path.join(learn_dir(md), "flags.jsonl"), {"id": fid, "kind": kind, "post": post, "why": why, "by": by,
                                                         "at": _now(now)})
    return {"ok": True, "flag": fid}


def close(md, fid, why, report="", fix="", now=None):
    if not str(why or "").strip():
        return {"ok": False, "error": "--why: why it closes (a step that names it, or why nothing is owed)"}
    _append(os.path.join(learn_dir(md), "closed.jsonl"), {"flag": fid, "why": why, "report": report, "fix": fix,
                                                          "at": _now(now)})
    return {"ok": True, "closed": fid}


# ---------------------------------------------------------------- orphans: promised work with no step

def _deadline(p):
    d = str(p.get("deadline") or "").strip()
    m = re.match(r"^(\d+)\s*h$", d)
    try:
        if m:
            t = datetime.strptime(str(p.get("created_at") or "")[:19], "%Y-%m-%dT%H:%M:%S")
            return (t + timedelta(hours=int(m.group(1)))).strftime("%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return ""
    if re.match(r"^\d{4}-\d{2}-\d{2}$", d):
        return d + "T23:59:59Z"
    return d if re.match(r"^\d{4}-\d{2}-\d{2}T", d) else ""


def _named_elsewhere(qid, posts):
    for pid, p in posts.items():
        if pid == qid or not isinstance(p, dict) or p.get("kind") == "question":
            continue
        if qid in json.dumps({k: p.get(k) for k in ("task", "body", "sources", "parent", "after", "handoff")},
                             ensure_ascii=False):
            return True
    return False


def orphans(md, posts, now=None, since=SINCE):
    """[{id, post, why}]: a question open past its deadline that no step names; a landed post's Not done / To plan /
    Next line that names no step on the board. Closed by `kit.py learn close <id> --why`."""
    done, now = closed_ids(md), _now(now)
    parts = {str(p.get("part") or "").strip() for p in posts.values() if isinstance(p, dict)} - {""}
    out = []
    for pid, p in sorted(posts.items()):
        if not isinstance(p, dict) or p.get("removed"):
            continue
        if p.get("kind") == "question" and not _state.is_closed(p):
            dl = _deadline(p)
            if dl and dl < now and not _named_elsewhere(pid, posts) and "orphan:%s" % pid not in done:
                out.append({"id": "orphan:%s" % pid, "post": pid,
                            "why": "question open past its deadline (%s), no step names it" % dl[:16]})
            continue
        if not _landed(p, since):
            continue
        for field in ("body", "handoff", "result"):
            txt = p.get(field)
            if not isinstance(txt, str):
                continue
            for m in ORPHAN_HEAD.finditer(txt):
                block = txt[m.end():].split("\n#", 1)[0]
                for n, ln in enumerate(re.findall(r"^\s*[-*]\s+(.+)$", block, re.M)[:12], 1):
                    if set(PART_CODE.findall(ln)) & parts:
                        continue
                    oid = "orphan:%s:%s:%d" % (pid, field, n)
                    if oid not in done:
                        out.append({"id": oid, "post": pid, "why": "%s, never a step: %s" % (m.group(1), ln[:140])})
    return out


def orphan_lines(md, posts, now=None):
    o = orphans(md, posts, now=now)
    return ["- %s: %s (`kit.py learn close %s --why <the step that names it, or why none is owed>`)" % (
        x["post"], x["why"], x["id"]) for x in o[:12]] + (["- %d more: `kit.py learn orphans`" % (len(o) - 12)]
                                                          if len(o) > 12 else [])


# ---------------------------------------------------------------- the brief, the report

def _open_jobs(posts, train):
    return sorted(pid for pid, p in posts.items() if isinstance(p, dict) and _a_step(pid, p)
                  and str(p.get("train") or "") == str(train or "") and not _state.is_closed(p))


def brief(md, flag, posts, comments, stages=None, transcript="", timeline=()):
    """The learner's brief for one flag: the flag, the step's post and comments, its timeline, its stages, where its
    transcript is, the open jobs a fix can go to, and what to write."""
    p = posts.get(flag["post"]) or {}
    L = ["# Learner brief: flag %s" % flag["id"], "", "kind: %s" % flag["kind"], "why code flagged it: %s" % flag["why"],
         "step: %s (%s), train %s" % (flag["post"], p.get("part") or "?", p.get("train") or "?"), "",
         "## Its task", str(p.get("task") or p.get("body") or "(none)")[:3000], "",
         "## Its intent", json.dumps(p.get("intent"), ensure_ascii=False)[:2000], "",
         "## Its pieces"] + ["- [%s] %s" % (_state.row_status(x), x.get("title")) for x in (p.get("subtasks") or [])
                             if isinstance(x, dict)][:20] + ["", "## Comments under it (oldest first)"]
    cs = sorted((c for c in comments.values() if isinstance(c, dict) and c.get("post_id") == flag["post"]),
                key=lambda c: str(c.get("created_at") or ""))
    L += ["- %s %s: %s" % (c.get("created_at") or "?", c.get("from") or c.get("author") or "?",
                           str(c.get("text") or "").replace("\n", " ")[:600]) for c in cs[-15:]]
    part = str(p.get("part") or "").strip()
    named = [c for c in comments.values() if isinstance(c, dict) and c.get("post_id") != flag["post"]
             and (flag["post"] in str(c.get("text") or "")
                  or (part and re.search(r"\b%s audit\b" % re.escape(part), str(c.get("text") or ""))))]
    if named:
        L += ["", "## Comments elsewhere that name it (an audit of it may be here)"]
        L += ["- %s %s under %s: %s" % (c.get("created_at") or "?", c.get("from") or c.get("author") or "?",
                                        c.get("post_id"), str(c.get("text") or "").replace("\n", " ")[:900])
              for c in sorted(named, key=lambda c: str(c.get("created_at") or ""))[-6:]]
    L += ["", "## Its timeline (commits naming it, oldest first)"] + (list(timeline) or ["(none found)"])
    L += ["", "## The stages it should have followed (resume.ROLE_STAGES / ROLE_SUBSTEPS, role part)"]
    for st, subs in (stages or {}).items():
        L.append("- %s: %s" % (st, ", ".join(subs) or "(its post's pieces)"))
    L += ["", "## Its transcript", transcript or "none found here: if a session id is named above, read it with "
          "list_events (claude-code-remote, kinds [\"user\", \"assistant\"], limit 100) into a file; else judge from the "
          "post, its comments and its timeline, and say so in `evidence`", "",
          "## Open jobs on train %s (the fix goes to one of them, R31)" % (p.get("train") or "?")]
    jobs = _open_jobs(posts, p.get("train"))
    L += ["- %s: %s" % (j, str(posts[j].get("title") or "")[:100]) for j in jobs] or ["(none: the fix is a new step)"]
    L += ["", "## Write", "One JSON object: {\"flag\": \"%s\", \"why_missed\": \"<the root cause, in plain words, at least "
          "a sentence>\", \"evidence\": [\"<a fact with its time or file:line>\", ...], \"change\": {\"kind\": "
          "\"stage\" | \"principle\" | \"probe\", \"target\": \"<the stage and substep, the principle id, or the kind of "
          "change the probe is for>\", \"wording\": \"<the new substep, principle words or probe>\"}, \"fix\": {\"post\": "
          "\"<one of the open jobs above>\"} or {\"new_step\": {\"part\": \"<code>\", \"title\": \"<title>\"}}, "
          "\"item\": \"<the fix item's title, at most 110 characters>\"}" % flag["id"]]
    return "\n".join(L) + "\n"


def validate(data, flag, posts):
    errs = []
    if not isinstance(data, dict):
        return ["the report is one JSON object"]
    if data.get("flag") != flag["id"]:
        errs.append("flag: %r, not %r" % (data.get("flag"), flag["id"]))
    if len(str(data.get("why_missed") or "").strip()) < 30:
        errs.append("why_missed: the root cause in at least a sentence")
    ev = data.get("evidence")
    if not isinstance(ev, list) or not [e for e in ev if str(e).strip()]:
        errs.append("evidence: a list of at least one fact")
    ch = data.get("change") if isinstance(data.get("change"), dict) else {}
    if ch.get("kind") not in CHANGE_KINDS or not str(ch.get("target") or "").strip() or not str(ch.get("wording") or "").strip():
        errs.append("change: {kind: %s, target, wording}" % " | ".join(CHANGE_KINDS))
    fx = data.get("fix") if isinstance(data.get("fix"), dict) else {}
    train = (posts.get(flag["post"]) or {}).get("train")
    if fx.get("post"):
        if fx["post"] not in _open_jobs(posts, train):
            errs.append("fix.post %r is not an open job on train %s (R31): one of the brief's list" % (fx["post"], train))
    elif isinstance(fx.get("new_step"), dict):
        if _open_jobs(posts, train):
            errs.append("fix.new_step: train %s has open jobs; the fix is an item of one of them (R31)" % train)
        elif not str(fx["new_step"].get("part") or "").strip() or not str(fx["new_step"].get("title") or "").strip():
            errs.append("fix.new_step: {part, title}")
    else:
        errs.append("fix: {post} or {new_step}")
    item = str(data.get("item") or "").strip()
    if not item or len(item) > 110:
        errs.append("item: the fix item's title, 1 to 110 characters")
    return errs


def apply_report(md, data, posts, comments, model="", now=None, add_item=None, new_step=None,
                 write_comment=None, propose=None, redo=None):
    """`kit.py learn report --file F`: validate the learner's report, open the fix, keep the probe, close the flag.
    The writers are the kit's own (guide.subtask, step_new.step_new, the board write, grouping.propose); a test passes
    its own."""
    fl = {f["id"]: f for f in flags(md, posts, comments, redo=redo)}
    fid = data.get("flag") if isinstance(data, dict) else None
    if fid not in fl:
        return {"ok": False, "error": "no open flag %r (open: %s)" % (fid, ", ".join(fl) or "none")}
    flag = fl[fid]
    errs = validate(data, flag, posts)
    if errs:
        return {"ok": False, "errors": errs}
    fx, ch, now = data["fix"], data["change"], _now(now)
    title = "%s (learner)" % data["item"].strip()          # at most 120 characters: guide.subtask cuts there
    if fx.get("post"):
        target = fx["post"]
        res = add_item(target, title)
        if res.get("error"):
            return {"ok": False, "error": "the fix item was not written: %s" % res["error"]}
    else:
        ns = fx["new_step"]
        res = new_step((posts.get(flag["post"]) or {}).get("train"), ns["part"], ns["title"],
                       "%s\n\nFrom the learner's report on flag %s: %s" % (data["item"], fid, data["why_missed"]), [flag["post"]])
        if res.get("error"):
            return {"ok": False, "error": "the fix step was not planned: %s" % res["error"]}
        target = res.get("post") or ""
    text = "Learner report on flag %s (%s, model %s).\n\nWhy it was missed: %s\n\nEvidence:\n%s\n\nChange (%s, %s): %s" % (
        fid, flag["why"], model or "?", data["why_missed"], "\n".join("- %s" % e for e in data["evidence"]),
        ch["kind"], ch["target"], ch["wording"])
    cid = "learn-%s" % re.sub(r"[^a-z0-9]+", "-", fid.lower()).strip("-")[:90]
    write_comment(cid, {"post_id": target, "from": "learner", "kind": "learner", "created_at": now, "text": text,
                        "flag": fid, "source_post": flag["post"]})
    d = learn_dir(md)
    os.makedirs(os.path.join(d, "reports"), exist_ok=True)
    with open(os.path.join(d, "reports", "%s.json" % cid), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(dict(data, model=model, at=now, fix_post=target, comment=cid), fh, ensure_ascii=False, indent=1)
    out = {"ok": True, "flag": fid, "fix": target, "item": title, "comment": cid}
    if ch["kind"] in ("stage", "probe"):
        _append(os.path.join(d, "probes.jsonl"), {"flag": fid, "post": flag["post"], "kind": ch["kind"],
                                                  "target": ch["target"], "wording": ch["wording"], "at": now})
        out["probe"] = True
    elif propose is not None:
        pr = propose([{"change": "reword", "principle": ch["target"], "wording": ch["wording"]}])
        out["proposal"] = pr
    close(md, fid, "learner report %s" % cid, report=cid, fix=target, now=now)
    return out


def run_lines(md, posts, comments, out_dir, redo=None, stages=None, transcript_for=None, timeline_for=None):
    """`kit.py learn run`: the learner's whole prompt. Nothing flagged: one line and exit 3 (no run, I5)."""
    fl = flags(md, posts, comments, redo=redo)
    if not fl:
        return ["learn: nothing flagged"], 3
    f = fl[0]
    os.makedirs(out_dir, exist_ok=True)
    bp = os.path.join(out_dir, "brief.md")
    with open(bp, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(brief(md, f, posts, comments, stages=stages,
                       transcript=transcript_for(f) if transcript_for else "",
                       timeline=timeline_for(f) if timeline_for else ()))
    ans = os.path.join(out_dir, "report.json")
    return ["learn: flag %s (%s; %d open)" % (f["id"], f["why"][:120], len(fl)),
            "1. read %s whole" % bp,
            "2. write what its `## Write` asks to %s" % ans,
            "3. python3 -I .kit/kit.py learn report --file %s --model <your model>" % ans,
            "4. errors: fix the JSON and run 3 again, at most twice; never edit the ledger, ROLE_STAGES or a post by "
            "hand, never commit",
            "report one line: `learn: <flag> -> item on <post>` | `learn: FAILED <the last error>`"], 0


def brief_lines(md, posts, comments, redo=None):
    """The orchestrator's resume: the one Agent call while a flag is open; nothing at all when none is (I5)."""
    fl = flags(md, posts, comments, redo=redo)
    return [AGENT_LINE % (len(fl), ", ".join(f["id"] for f in fl[:4]) + (", ..." if len(fl) > 4 else ""))] if fl else []
