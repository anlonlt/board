"""P4.1: the memory's flow, run by `land` after every landing (D8): failures -> clusters -> entries -> checks.

1. Each new ledger entry is filed under a theme (`ledger.cluster`, its routing log; no model call). This runs at the
   landing only: nothing is written to git at a session's end any more.
2. A ripe cluster (3 entries, `ledger.distil_candidates`) becomes a proposed principle at once; the owner keeps it
   (`ledger confirm`) or vetoes it (`ledger veto`), and a vetoed cluster is never proposed again.
3. An active entry with no check wants a fix part; 4. a new entry filed under a theme that already has a check wants
   that check widened. Parts open only with config `kit.distil.open_parts` (off until P4.4; then at most one a day,
   in the `repairs` train); until then both are one line in the orchestrator's brief.
"""
import json
import os
import time
from datetime import datetime, timezone

from kitcore import memory as _memory
from kitcore import state as _state

# measured: M10 on the ledger (2026-11-28): the kinds fixed three times each came back a fourth time when patched again;
# the same count as ledger.distil_candidates(min_cluster=3), which this passes on
MIN_CLUSTER = 3
REPAIRS = "repairs"
OPENED = "distil-opened.json"          # the last automatic part opened (the run folder, never git)


def _led():
    return _memory._load_ledger_mod()


def _proposed_before(led, md):
    """Every id set a principle already stands on, live or archived (a vetoed one included)."""
    out = []
    for e in led.load_entries(md) + led.load_archive(md):
        if e.get("kind") == "principle":
            out.append(set(e.get("subsumes") or []))
    return out


def ripe(md, led=None):
    """The clusters of 3+ entries that no principle stands on yet."""
    led = led or _led()
    seen = _proposed_before(led, md)
    return [c for c in led.distil_candidates(md, min_cluster=MIN_CLUSTER) if not any(set(c["ids"]) <= s for s in seen)]


def unchecked(md, led=None):
    """[{id, kind, summary}] of the active entries with no check (each wants a fix part, owner rule D6)."""
    led = led or _led()
    return [{"id": e["id"], "kind": e["kind"], "summary": e["summary"]} for e in led.load_entries(md)
            if _state.row_status(e) == "active" and not led.check_specs(e.get("enforced_by"))]


def _widen(led, md, before, after, baseline):
    """[{id, widen}]: each entry filed by this clustering under a theme one of whose other entries has a check."""
    if baseline:
        return []
    entries = {e["id"]: e for e in led.load_entries(md) if _state.row_status(e) == "active"}
    out = []
    for i, th in after.items():
        if i in before or not th or i not in entries:
            continue
        named = [x for x, t in after.items() if t == th and x != i and x in entries
                 and led.check_specs(entries[x].get("enforced_by"))]
        named += [e["id"] for e in entries.values() if e["id"] != i and e["id"] not in named
                  and (e.get("theme") or "").strip().lower() == th and led.check_specs(e.get("enforced_by"))]
        if named:
            out.append({"id": i, "widen": sorted(named)[0]})
    return out


# FL1: the ledger entry each breach kind breaks (scripts/usage.py tags its rows with it; older rows are read by kind)
BREACH_IDS = {"suite rerun with nothing changed": "D18", "same test rerun": "D20", "test run killed at its timeout": "D12",
              "a kill that matched its own command": "D12", "a test run's output hidden by a pipe": "D8",
              "his rule not recorded": "D12", "said, not done": "D9", "asked instead of doing": "D12", "a closing summary where '·' was due": "F60",
              "a test-runner run outside land": "D18",
              "output filtered through a pipe": "D19", "work done by hand again": "R34", "a script written again": "R34",
              "a kit command redone by hand": "R34",
              # H2 piece 7: what a session held open and the board lacked at its hand-over (D4: git and the board are the record)
              "hand-over gap": "D4", "post behind its branch": "D4"}
BREACH_DAYS = 7        # signal: FL1's window; a week of sessions shows a rule broken again, not one bad day
BREACH_RIPE = 3        # measured: M10 on the ledger (2026-11-28), the same 3 as MIN_CLUSTER: a kind fixed three times becomes a check; a rule broken three times, a fix item


def breaches_read(root, days=BREACH_DAYS, today=None):
    """FL1: the breaches the usage rows hold (P4.1c's Stop read, on the kit-usage branch every clone fetches), the last
    `days` days: ({rule id: [breach]}, [his rules not recorded, each a breach]). ({}, []) when there is no such branch."""
    import datetime
    from kitcore import common
    day = today or datetime.date.today()
    by, drafts = {}, []
    for i in range(days):
        d = (day - datetime.timedelta(days=i)).isoformat()
        r = common.git("show", "origin/kit-usage:usage/%s.jsonl" % d, cwd=root)
        if r.returncode:
            continue
        for ln in r.stdout.splitlines():
            try:
                row = json.loads(ln)
            except ValueError:
                continue
            for b in row.get("breaches") or []:
                b = dict(b, session=row.get("session_id"), part=row.get("part"))
                by.setdefault(b.get("rule_id") or BREACH_IDS.get(b.get("kind"), "D12"), []).append(b)
                if b.get("kind") == "his rule not recorded":
                    drafts.append(b)
    return by, drafts


def owner_turns_read(root, days=BREACH_DAYS, today=None):
    """NR1: the owner's turns after a session's message, from the usage rows (scripts/usage.py owner_turns; they were
    `<role>-error` ledger entries): [{at, said, quote, role, session, part}], the last `days` days. Which correct the
    session is the reader's to judge."""
    import datetime
    from kitcore import common
    day = today or datetime.date.today()
    out = []
    for i in range(days):
        d = (day - datetime.timedelta(days=i)).isoformat()
        r = common.git("show", "origin/kit-usage:usage/%s.jsonl" % d, cwd=root)
        if r.returncode:
            continue
        for ln in r.stdout.splitlines():
            try:
                row = json.loads(ln)
            except ValueError:
                continue
            for t in row.get("owner_turns") or []:
                out.append(dict(t, role=row.get("role"), session=row.get("session_id"), part=row.get("part")))
    return out


def owner_turn_lines(root, **kw):
    """One line: how many turns he typed after a session's message, by role, and the latest few, for the reader."""
    turns = sorted(owner_turns_read(root, **kw), key=lambda t: str(t.get("at") or ""))
    if not turns:
        return []
    by = {}
    for t in turns:
        by[t.get("role") or "session"] = by.get(t.get("role") or "session", 0) + 1
    return ["his turns after a session's message (%d: %s), the latest: %s; judge which correct the session (a rule: "
            "`kit.py where`)" % (len(turns), ", ".join("%s %d" % kv for kv in sorted(by.items())),
                                 "; ".join('"%s"' % str(t.get("said") or "")[:80] for t in turns[-3:]))]


def breach_lines(root, led=None, md=None, **kw):
    """FL1: one line per rule broken BREACH_RIPE times or more (a fix item for the job that owns its check), and his rules
    not recorded (each a ledger draft to write with its check), at most 3 of them named."""
    by, drafts = breaches_read(root, **kw)
    checks = {}
    if led is not None and md:
        checks = {e["id"]: e.get("enforced_by") or "no check" for e in led.load_entries(md)}
    out = []
    for rid, bs in sorted(by.items(), key=lambda x: -len(x[1])):
        if len(bs) >= BREACH_RIPE:
            kinds = sorted({b.get("kind") for b in bs})
            out.append("%s broken %d times in %d sessions (%s): a fix item for the job that owns its check (%s)" % (
                rid, len(bs), len({b.get("session") for b in bs}), ", ".join(kinds)[:120], checks.get(rid, "?")[:80]))
    seen = []
    for b in drafts:
        e = str(b.get("evidence") or "")[:140]
        if e and e not in seen:
            seen.append(e)
    if seen:
        out.append("his rules said in chat and not recorded (%d): %s%s: each a ledger draft with its check" % (
            len(seen), "; ".join('"%s"' % x for x in seen[:3]), " and %d more" % (len(seen) - 3) if len(seen) > 3 else ""))
    return out


def _comments(comments):
    """The board's comments (his words rank the pillars); {} when they cannot be read."""
    if comments is not None:
        return comments
    try:
        from kitcore import compact as _compact
        return _compact._load_board_docs(os.path.join(_memory.K("ROOT"), "board-mirror-missing"))[1]
    except Exception:  # noqa: BLE001 - comments only rank pillars by his recent words
        return {}


def pillar_job(md, posts=None, comments=None, now=None):
    """P5.3, the second job at every landing: the pillars distilled from what landed (kitcore.pillars.distil). `posts`:
    the board as the landing read it (None: no board was read, so nothing is seeded)."""
    from kitcore import pillars as _pillars
    if posts is None:
        return {"wrote": False, "applied": [], "said": []}
    try:
        comments = _comments(comments)
        when = datetime.fromtimestamp(now, timezone.utc) if isinstance(now, (int, float)) else now
        return _pillars.distil(md, posts, comments, now=when)
    except Exception as e:  # noqa: BLE001 - said, never fails the land (R8)
        return {"wrote": False, "applied": [], "said": ["the pillars could not be distilled: %s" % e]}


def run(md, now=None, posts=None, comments=None):
    """Steps 1-4 on the memory `md`, then the pillars (P5.3). -> {wrote, filed, proposed: [ids], fix: [...],
    widen: [...], pillars: [keys applied], said: [lines]}."""
    led = _led()
    res = {"wrote": False, "filed": 0, "proposed": [], "fix": [], "widen": [], "pillars": [], "said": []}
    pj = pillar_job(md, posts, comments, now)
    res["pillars"], res["wrote"], res["said"] = pj["applied"], pj["wrote"], list(pj["said"])
    if led is None or not led.has_ledger(md):
        return res
    rows = led.read_routing(md)
    before = led._filed_map(rows)
    live = [e for e in led.load_entries(md) if _state.row_status(e) == "active" and e.get("kind") in led.ROUTE_KINDS]
    c = led.cluster(md, now=now) if [e for e in live if e["id"] not in before] else {"wrote": False}
    after = led._filed_map(led.read_routing(md))
    res["filed"] = len(set(after) - set(before))
    res["wrote"] = res["wrote"] or bool(c.get("wrote"))
    for cl in ripe(md, led):
        first = cl["items"][0]["summary"]
        summary = "%s (%d entries): %s" % (cl["theme"], cl["count"], first)
        r = led.propose_principle(md, summary[:240], cl["ids"], theme=cl["theme"])
        if r.get("ok"):
            pid = r["principle"]["id"]
            res["proposed"].append(pid)
            res["wrote"] = True
            res["said"].append("proposed %s from %s (%s): keep `kit.py ledger confirm %s --by <his yes>`, veto `kit.py "
                               "ledger veto %s`" % (pid, ", ".join(cl["ids"]), cl["theme"], pid, pid))
        else:
            res["said"].append("cluster %s not proposed: %s" % (cl["theme"], r.get("error")))
    try:                                                 # FL1: what happened, read beside what should hold
        res["said"] += breach_lines(os.path.dirname(os.path.dirname(os.path.abspath(md))), led, md)
        res["said"] += owner_turn_lines(os.path.dirname(os.path.dirname(os.path.abspath(md))))
    except Exception as e:  # noqa: BLE001 - said, never fails the land
        res["said"].append("the breach log could not be read: %s" % e)
    res["fix"] = unchecked(md, led)
    res["widen"] = _widen(led, md, before, after, baseline=not rows)
    return res


def veto(md, pid, by=""):
    """`kit.py ledger veto <id>`: the owner says no to a proposed principle. It goes to the archive as dropped (with
    who said no), and its cluster is never proposed again."""
    led = _led()
    with led._locked(md):
        entries = led.load_entries(md)
        e = next((x for x in entries if x["id"] == pid), None)
        if e is None or e.get("kind") != "principle" or _state.row_status(e) != "proposed":
            return {"ok": False, "error": "%s is not a proposed principle" % pid}
        entries.remove(e)
        arch = [x for x in led.load_archive(md) if x["id"] != pid] + [dict(e, status="dropped", vetoed_by=str(by or ""))]
        p = led.archive_path(md)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(led.render_ledger(arch).replace("# Memory Ledger", "# Memory archive (replaced entries, each with its successor)", 1))
        led.save_entries(md, entries)
    return {"ok": True, "vetoed": pid, "by": by}


def _parts_on(cfg):
    return bool(((cfg or {}).get("kit") or {}).get("distil", {}).get("open_parts"))


def brief_lines(md, cfg=None):
    """The orchestrator's brief: proposed principles waiting on the owner; steps 3-4 while parts are off."""
    led = _led()
    if led is None or not led.has_ledger(md):
        return []
    out = []
    prop = [e for e in led.load_entries(md) if e.get("kind") == "principle" and _state.row_status(e) == "proposed"]
    if prop:
        out.append("- Memory: %d proposed principle(s) wait on the owner (%s): keep `kit.py ledger confirm <id> --by "
                   "<his yes>`, veto `kit.py ledger veto <id>`" % (len(prop), ", ".join(e["id"] for e in prop[:6])))
    try:                                                 # DS1: the grouping pass, on every platform: one command
        from kitcore import grouping as _grouping
        out += _grouping.brief_lines(md, root=os.path.dirname(os.path.dirname(os.path.abspath(md))))
    except Exception as e:  # noqa: BLE001 - said (R8), never a failure of the brief
        out.append("- Grouping: could not be read: %s" % e)
    try:                                                 # LR2: the learner's one Agent call, only while a flag is open
        from kitcore import learner as _learner
        from kitcore import learn_cmd as _learn_cmd
        from kitcore import steps as _steps
        out += _learner.brief_lines(md, _steps._all_posts() or {}, _steps._all_comments() or {}, redo=_learn_cmd.redo_rows())
    except Exception as e:  # noqa: BLE001 - said (R8), never a failure of the brief
        out.append("- Learner: the flags could not be read: %s" % e)
    try:                                                 # P5.4: the three signals, one line each, never a refusal
        from kitcore import pillars as _pillars
        if _pillars.load(md) is not None:
            from kitcore import steps as _steps
            out += _pillars.brief_lines(md, _steps._all_posts())
    except Exception as e:  # noqa: BLE001 - said (R8), never a failure of the brief
        out.append("- Pillars: could not be read: %s" % e)
    if _parts_on(cfg):
        return out
    fix = unchecked(md, led)
    if fix:
        out.append("- Memory: %d entries have no check (%s%s): each wants a fix part; `kit.distil.open_parts` is off "
                   "until P4.4, so open one by hand when it matters" % (len(fix), ", ".join(x["id"] for x in fix[:6]),
                                                                       ", ..." if len(fix) > 6 else ""))
    wid = widen_pending(md, led)
    if wid:
        out.append("- Memory: %s" % "; ".join("widen the check for %s (%s came back)" % (w["widen"], w["id"]) for w in wid[:4]))
    try:
        out += usage_lines()
    except Exception:  # noqa: BLE001 - the usage rows are a help, never a failure of the brief
        pass
    return out


def _usage_mod(root):
    import importlib.util
    for p in (os.path.join(root, ".kit", "usage.py"), os.path.join(root, "scripts", "usage.py")):
        if os.path.isfile(p):
            spec = importlib.util.spec_from_file_location("kit_usage_distil", p)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    return None


def usage_lines(root=None, rows=None, top=3):
    """P4.1b: usage read across sessions: a run of commands repeated in 3+ sessions wants a kit command (or a ledger
    entry), whatever its commands (N5: not only the kit's). One line, from the usage rows (`usage.py show --commands`
    gives the whole list); [] when none."""
    root = root or _memory.K("ROOT")
    u = _usage_mod(root)
    if u is None:
        return []
    rows = u.ledger_rows(root) if rows is None else rows
    seqs = u.repeated_sequences(rows, min_sessions=3, top=top)        # N5: every command, not only the kit's
    if not seqs:
        return []
    return ["- Usage: %s; each run repeated in 3+ sessions wants a kit command, or a ledger entry if it is a waste "
            "(`usage.py show --commands`)" % "; ".join("`%s` in %d sessions" % (" -> ".join(s["seq"]), s["sessions"])
                                                     for s in seqs)]


def widen_pending(md, led=None):
    """The widen asks of every clustering so far (the routing log): entries filed under a theme that has a check."""
    led = led or _led()
    rows = led.read_routing(md)
    out, before = [], {}
    for r in rows:
        if r.get("kind") != "cluster":
            continue
        after = dict(before, **(r.get("filed") or {}))
        out += _widen(led, md, before, after, baseline=bool(r.get("baseline")))
        before = after
    return out


def _open_part(train, part, title, task):
    from kitcore import step_new as _step_new
    return _step_new.step_new(train, part, title, task=task, review=False)


def _still_open(pid, get_post=None):
    """LA2: is the automatic part `pid` still running? A post closed, done or gone from the board is not."""
    if not pid:
        return False
    if get_post is None:
        from kitcore import posts as _posts
        get_post = _posts._get_post
    p = get_post(pid)
    if not isinstance(p, dict):
        return False
    return _state.parse_status(p).kind not in (_state.Status.COMPLETE, _state.Status.CLOSED)


def open_parts(md, cfg=None, now=None, state_dir=None, get_post=None):
    """Steps 3-4 with `kit.distil.open_parts` on: one automatic part open at a time, in `repairs` (P5.4 counts them;
    LA2: no pile of automatic parts, whatever the day). -> the post opened, or None."""
    if not _parts_on(cfg):
        return None
    now = time.time() if now is None else now
    p = os.path.join(state_dir or os.path.join(_memory.K("ROOT"), ".kit", "run"), OPENED)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    try:
        last = json.load(open(p, encoding="utf-8")).get("post") or ""
    except (OSError, ValueError, AttributeError):
        last = ""
    if _still_open(last, get_post):
        return None
    led = _led()
    wid = widen_pending(md, led)
    fix = unchecked(md, led)
    if wid:
        w = wid[0]
        title, task = "Widen the check for %s" % w["widen"], "%s came back under %s's theme: widen its check" % (w["id"], w["widen"])
    elif fix:
        f = fix[0]
        title, task = "A check for %s" % f["id"], "%s (%s) has no check: write the test or code that fails when it breaks, " \
            "and point its enforced_by at it" % (f["id"], f["summary"])
    else:
        return None
    made = _open_part(REPAIRS, "MEM", title, task)
    with open(p, "w", encoding="utf-8") as fh:
        json.dump({"at": now, "post": (made or {}).get("post", "")}, fh)
    return made
