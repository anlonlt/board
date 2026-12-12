"""kitcore.redo: the redo log, its week lines and the trunk-merged check (P3.4b piece 12; was kitpy_redo.py)"""
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone
from kitcore import common as _common
from kitcore import form as _form
from kitcore import launch as _launch
from kitcore import state as _state
from kitcore.landing import K
from kitcore import config_sync as _config_sync
from kitcore import artifact as _artifact
from kitcore import guide as _guide
from kitcore import board_git as _board_git
from kitcore import posts as _posts
from kitcore import steps as _steps


# ---------------------------------------------------------------- CL89: the redo log
# The owner, 2026-11-30: "Isn't that literally a fucking failure if a session needs to redo stuff and waste tokens
# because of some stupid shit?" Each time a part runs `done`, `artifact sync` or a push again after a refusal, or a step
# is relaunched, the kit writes one row by itself: {step, what was redone, whose fault, minutes, tokens}. The rows live
# in the memory (.board/memory/redo/<step>.jsonl, one file a step so two branches never write the same file; union
# merge); resume shows the week's redo by cause first; a cause seen twice goes by itself to the step that hit it
# (D6, kept by EM5's merge: never a new step; M10's count).
REDO_FAULTS = ("its own", "main red", "another step", "the orchestrator", "the kit")
# measured: 2026-12-04, 42 of 71 redo episodes took 2 or more refusals, 25 took 3 or more (redo log; measure_limits.py redo): the
# second redo of one cause is the point where a step pays
REDO_RAISE = 2                                       # the second redo of one cause plans its step: never a third
REDO_FAULT_RX = (                                    # first match wins; nothing matched: the part's own
    ("the kit", r"traceback|internal error|did not take it|could not be read|cannot fetch|timed out|timeout|"
                r"no runtime|kit bug|not found: .*\.py|"
                # RF1: the board down or unreadable is the kit's, never the part's (Harmonize, 2026-12-04)
                r"cannot read the board|board server (?:refused|failed|is down|did not answer|not running)|"
                r"board (?:is )?(?:down|unreachable|not reachable)|no board (?:server|at)|connection refused"),
    ("main red", r"fails merged|main is red|trunk is red|red on (?:the )?(?:main|trunk)|fails on (?:the )?(?:main|trunk)|"
                 r"suite .*red"),
    ("another step", r"carries (?:another )?step|carries step|conflict|trunk moved|merge it first|not reviewed yet|"
                     r"remote contains work|fetch first|non-fast-forward|"
                     r"a document changed there|holds step"),
    ("the orchestrator", r"no post \S+ on (?:the|this) board|post .* not on the board|held:|is taken|not launched|"
                         r"no prompt|prompt .*not committed|waits on the owner|from the orchestrator"),
)


# G2F-CL89: a refusal whose headline is one of done's own labels is the part's own, whatever its detail quotes (a
# piece's text naming a conflict made "pieces still open" a conflict with the trunk); a known kind names its fault.
_REDO_OWN_LABEL = re.compile(r"^\s*(pieces still open|plan|intent|breaks|check|map|bars|lead|verdict|artifacts|format|asked)"
                             r"(?=:\s)", re.I)
REDO_KIND_FAULT = {"stale board copy": "the orchestrator"}   # + BOARD_WRITE_REFUSED: "another step", at the call (P3.4b: never K() at import)


JUDGED = "judged on your merge"   # done's word when the trunk moved after the merge (a test compares it, D21)

def redo_fault(text):
    """CL89: whose fault a refusal is, from its text alone (no model call): one of REDO_FAULTS."""
    t = str(text or "")
    if _REDO_OWN_LABEL.match(t):
        return "its own"
    if re.search(REDO_FAULT_RX[0][1], t, re.I):
        return "the kit"
    k = _posts.refusal_kind(t)
    kinds = {_posts.BOARD_WRITE_REFUSED: "another step", **REDO_KIND_FAULT}
    if k in kinds:
        return kinds[k]
    for fault, rx in REDO_FAULT_RX:
        if re.search(rx, t, re.I):
            return fault
    return "its own"


def redo_kind(text):
    """The refusal's kind, stable across steps: refusal_kind's name, else its first words without ids, paths and numbers."""
    m = _REDO_OWN_LABEL.match(str(text or ""))
    if m:
        return m.group(1).lower()
    k = _posts.refusal_kind(text)
    if k:
        return k
    t = str(text or "").strip().splitlines()[0] if str(text or "").strip() else ""
    t = re.sub(r"`[^`]*`|\([^)]*\)|\"[^\"]*\"|(?<!\w)'[^']*'(?!\w)", " ", t)   # BD2: an apostrophe is not a quote
    t = re.split(r":\s", t, maxsplit=1)[0]           # the headline: what follows a colon is the detail of this one
    t = re.sub(r"\b(?:cl|m|r|d)-?\d+\w*\b|\b[\w.-]+/[\w./-]+|\b[0-9a-f]{7,}\b|\d+", " ", t, flags=re.I)
    t = re.sub(r"\b[a-z0-9]+(?:-[a-z0-9]+){3,}\b", " ", t, flags=re.I)        # a post id
    return " ".join(re.findall(r"[a-z]+(?:'[a-z]+)*", t.lower())[:7]) or "refused"


def redo_cause(fault, kind):
    return "%s: %s" % (fault, kind)


def _test_board(root=None):
    """RF1: why a row written here would land in this repo's memory from a unit test's temp board, else ''. A test board
    is a temp board (artifact dir or mirror under the temp dir) while the project itself is NOT under it: a real project
    copied under /tmp (Harmonize's CL89 run) has its board there too and is logged like anywhere else."""
    if root is not None and os.path.realpath(root) != os.path.realpath(K("ROOT")):
        return ""
    tmp = os.path.realpath(tempfile.gettempdir())

    def under(p):
        return os.path.realpath(p).startswith(tmp + os.sep)
    try:
        if under(K("ROOT")):
            return ""
        for name, p in (("artifact dir", _board_git._art_dir()), ("mirror", _form._mirror_path())):
            if under(p):
                return "a test board (its %s %s is a temp dir, this project %s is not)" % (name, p, K("ROOT"))
    except Exception:  # noqa: BLE001
        return ""
    return ""


def _redo_skip(root=None):
    """RF1: why no redo row may be written here ('' when it may): an env switch or a unit test's temp board."""
    for k in ("KIT_NO_LEDGER", "KIT_NO_REDO"):
        if os.environ.get(k):
            return "%s is set" % k
    return _test_board(root)


_REDO_SAID = set()


def _redo_off(root=None):
    """True where no row may be written; said once on stderr with its reason (RF1: never silent)."""
    why = _redo_skip(root)
    if why and why not in _REDO_SAID:
        _REDO_SAID.add(why)
        print("redo: no row written: %s" % why, file=sys.stderr)
    return bool(why)


def _redo_dir(root=None):
    if root is not None and os.path.realpath(root) != os.path.realpath(K("ROOT")):
        return os.path.join(root, ".board", "memory", "redo")
    return os.path.join(_artifact._resolve_memory_dir(), "redo")


def _redo_pending_path(root, pid, cmd):
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", "%s.%s" % (pid, cmd))
    return os.path.join(root or K("ROOT"), ".kit", "run", "redo", safe + ".json")


def _usage_total(row):
    tok = (row or {}).get("tokens_all") or (row or {}).get("tokens") or {}
    return sum(int(v or 0) for v in tok.values()) if isinstance(tok, dict) else 0


def redo_tokens(root=None, session=None):
    """This session's tokens so far, from the usage ledger's local row (.kit/run/usage/<session>.json, the Stop hook's
    and usage.py's); the newest row when the session is not known. 0 when there is none."""
    d = os.path.join(root or K("ROOT"), ".kit", "run", "usage")
    sid = str(session or os.environ.get("CLAUDE_SESSION_ID") or os.environ.get("KIT_SESSION_ID") or "")
    path = os.path.join(d, sid + ".json") if sid else ""
    if not (path and os.path.isfile(path)):
        rows = sorted(glob.glob(os.path.join(d, "*.json")), key=lambda p: os.path.getmtime(p))
        path = rows[-1] if rows else ""
    return _usage_total(_board_git._read_json(path)) if path else 0


def _session_tokens(root, sid):
    """A finished session's tokens in the usage ledger (its local row), 0 when it has none here."""
    if not sid:
        return 0
    for p in glob.glob(os.path.join(root or K("ROOT"), ".kit", "run", "usage", "*.json")):
        r = _board_git._read_json(p) or {}
        if sid in (r.get("session_id"), r.get("ccr_session_id"), os.path.basename(p)[:-5]):
            return _usage_total(r)
    return 0


# measured: LG1 on the real loops (post lg1-any-loop-is-caught-measured-on-the-real): 19 of 56 redo episodes were one
# command refused 3+ times; LG3 then replayed today's 7 false stops: a new item each round is never a loop by count
LOOP_REFUSALS = 3          # LG1: refusals kept per run; LG3: never a loop by count alone (a new item each round is done working)
# measured: LG1 replayed the real loops (post lg1-any-loop-is-caught-measured-on-the-real, scripts/loop_replay.py): 43
# of 43 caught at or before they were noticed, 1 false fire in 24 normal sessions, with this value; it caught both
# double relaunches
LOOP_RELAUNCHES = 2        # LG1: a step launched again this many times within LOOP_RELAUNCH_HOURS
# measured: LG1 replayed the real loops (post lg1-any-loop-is-caught-measured-on-the-real, scripts/loop_replay.py): 43
# of 43 caught at or before they were noticed, 1 false fire in 24 normal sessions, with this value; both double
# relaunches came within a day
LOOP_RELAUNCH_HOURS = 24


def _refusal_item(text):
    """LG3: one refusal item as the loop rules compare it: its hashes, times, versions and temp paths aside."""
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    t = re.sub(r"/tmp/[\w./-]+", "<tmp>", t)
    t = re.sub(r"\b[0-9a-f]{7,40}\b", "#", t)
    t = re.sub(r"\d{4}-\d\d-\d\dT[\d:.]+Z?|\b\d\d:\d\d(?::\d\d)?\b", "<time>", t)
    # other numbers stay: piece 1 is not piece 3, I2 is not I4, and "3 failed" then "2 failed" is progress
    return re.sub(r"\b(version|versions?|v|at|pid|port|pinned|pinned to|it is|now)\s*#?\d+\b", r"\1 #", t, flags=re.I)[:200]


def _no_progress(sets):
    """LG3: the last refusal (item set) repeats the one before with none of it fixed, or brings back an item an earlier
    refusal of the run asked and the one before no longer did. Sets: oldest first, one per refusal, no pass between."""
    if len(sets) < 2 or not sets[-1]:
        return False
    cur, prev = set(sets[-1]), set(sets[-2])
    if prev and prev <= cur:
        return True
    gone = set().union(*[set(x) for x in sets[:-2]]) - prev if len(sets) > 2 else set()
    return bool(cur & gone)


def redo_refused(pid, cmd, errors, root=None, now=None, tokens=None):
    """CL89: `cmd` (done, sync, push) was refused for `pid`: remembered (.kit/run/redo), so the run that passes next
    writes the row. The first refusal's cause is the row's cause; later ones are counted. Never fails its caller."""
    errs = [str(e) for e in _posts._as_list(errors) if str(e).strip()]
    if not pid or not errs or _redo_off(root):
        return None
    try:
        path = _redo_pending_path(root, pid, cmd)
        st = _board_git._read_json(path) or {}
        t = float(now if now is not None else time.time())
        if not st:
            # the one that cost the most is the one not the part's own: a part refused for its own fault and main red
            # together redoes because of main red
            first = next((e for e in errs if redo_fault(e) != "its own"), errs[0])
            st = {"step": pid, "cmd": cmd, "first_at": t, "fault": redo_fault(first), "kind": redo_kind(first),
                  "text": re.sub(r"\s+", " ", first)[:240], "refusals": 0,
                  "tokens_at": int(tokens if tokens is not None else redo_tokens(root))}
        st["refusals"] = int(st.get("refusals") or 0) + 1
        st["last_at"] = t
        same = sorted(dict.fromkeys(_refusal_item(e) for e in errs))
        # NL1, LG3: a loop is a refusal back with nothing of the last one fixed, or an item back that this run's refusals
        # had dropped (fixed, then broken again); refused for a new item each round is done working as designed (the
        # owner, 2026-12-04: "why is every single session running into a loop?": 8 parts stopped for it in one day)
        sets = [x for x in (st.get("sets") or ([st["last"]] if isinstance(st.get("last"), list) else [])) if isinstance(x, list)]
        sets = sets + [same]
        again = _no_progress(sets)
        st["loop"] = again
        st["loop_kind"] = "same refusal" if again else ""
        st["sets"] = sets[-LOOP_REFUSALS - 3:]
        st.setdefault("texts", [])
        st["texts"] = (st["texts"] + [re.sub(r"\s+", " ", errs[0])[:160]])[-LOOP_REFUSALS - 1:]
        st["last"] = same
        os.makedirs(os.path.dirname(path), exist_ok=True)
        _config_sync.write_doc(path, st)
        return st
    except Exception:  # noqa: BLE001
        return None


def _redo_write(row, root=None):
    row.setdefault("kit", _common.kit_commit(root or K("ROOT")))     # which kit the redo happened under
    d = _redo_dir(root)
    os.makedirs(d, exist_ok=True)
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", str(row.get("step") or "board"))
    with open(os.path.join(d, safe + ".jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, ensure_ascii=False, sort_keys=True) + "\n")
    _redo_gitattributes(root)
    return row


def _redo_gitattributes(root=None):
    """Two branches appending to the same step's file merge by union (git's built-in driver), never a conflict."""
    base = root or K("ROOT")
    rel = os.path.relpath(_redo_dir(root), base).replace(os.sep, "/")
    line = "%s/*.jsonl merge=union" % rel
    path = os.path.join(base, ".gitattributes")
    try:
        have = ""
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as fh:
                have = fh.read()
        if line not in have.splitlines():
            with open(path, "a", encoding="utf-8") as fh:
                fh.write(("" if not have or have.endswith("\n") else "\n") + line + "\n")
    except OSError:
        pass


def redo_passed(pid, cmd, root=None, now=None, tokens=None, db_path=None):
    """CL89: `cmd` passed for `pid`: when a refusal came before it, the redo is one row (minutes from the first refusal,
    tokens the session spent since), and a cause seen REDO_RAISE times plans its step. The row, or None."""
    if not pid or _redo_off(root):
        return None
    path = _redo_pending_path(root, pid, cmd)
    st = _board_git._read_json(path)
    if not st:
        return None
    try:
        t = float(now if now is not None else time.time())
        tok = int(tokens if tokens is not None else redo_tokens(root))
        row = {"step": pid, "redone": cmd, "fault": st.get("fault") or "its own", "kind": st.get("kind") or "refused",
               "why": st.get("text") or "", "refusals": int(st.get("refusals") or 1),
               "minutes": round(max(0.0, t - float(st.get("first_at") or t)) / 60.0, 1),
               "tokens": max(0, tok - int(st.get("tokens_at") or 0)), "at": _iso_at(t)}
        _redo_write(row, root)
        os.remove(path)
        row["raised"] = redo_raise(root=root, db_path=db_path, train=_redo_train(pid, db_path))
        return row
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}


def _iso_at(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(float(t)))


def redo_relaunch(pid, post=None, why="", root=None, now=None, db_path=None):
    """CL89: a step launched again (`launch --continue`, `--take`): one row, its fault from `why` (said by the
    orchestrator; none said: the kit, a session that died without done), minutes since its last launch, the dead
    session's tokens from the usage ledger."""
    if not pid or _redo_off(root):
        return None
    try:
        p = post if isinstance(post, dict) else (_posts._get_post(pid, db_path=db_path) or {})
        t = float(now if now is not None else time.time())
        since = _ts_of(p.get("launched_at"))
        why = str(why or "").strip() or "the part's session ended before done"
        fault = redo_fault(why) if str(why).strip() else "the kit"
        if fault == "its own" and not re.search(r"\bown\b|\bits\b", why, re.I):
            fault = "the kit"                        # a session that died is never the step's own work
        row = {"step": pid, "redone": "launch", "fault": fault, "kind": "relaunch: " + redo_kind(why), "why": why[:240],
               "refusals": 1, "minutes": round(max(0.0, t - since) / 60.0, 1) if since else 0.0,
               "tokens": _session_tokens(root, str(p.get("session_id") or "")), "at": _iso_at(t)}
        before = [r for r in redo_rows(root, since=t - LOOP_RELAUNCH_HOURS * 3600)
                  if r.get("step") == pid and r.get("redone") == "launch"]
        again = any(r.get("step") == pid and r.get("redone") == "launch" for r in redo_rows(root, since=t - 7 * 86400))
        _redo_write(row, root)
        if again:                                    # LS2: this step relaunched before: the cause's count, said now, once
            row["jit"] = redo_jit_line(redo_cause(fault, row["kind"]), root=root, now=t)
        if len(before) + 1 >= LOOP_RELAUNCHES:      # LG1: relaunched again and again: the orchestrator decides, not a third launch
            row["loop"] = {"kind": "relaunch", "why": "%s launched again %d times in %d h" % (pid, len(before) + 1, LOOP_RELAUNCH_HOURS),
                           "evidence": ["%s %s" % (r.get("at"), r.get("why")) for r in before][-4:] + ["%s %s" % (row["at"], why)],
                           "at": row["at"]}
        row["raised"] = redo_raise(root=root, db_path=db_path, train=str(p.get("train") or ""))
        return row
    except Exception as e:  # noqa: BLE001
        return {"error": str(e)}


def _ts_of(s):
    try:
        return datetime.strptime(str(s)[:19], "%Y-%m-%dT%H:%M:%S").replace(tzinfo=timezone.utc).timestamp()
    except (TypeError, ValueError):
        return 0.0


def redo_rows(root=None, since=None):
    """Every redo row (the designed marks aside), oldest first; `since`: an epoch time, rows from then on."""
    out = []
    for p in sorted(glob.glob(os.path.join(_redo_dir(root), "*.jsonl"))):
        if os.path.basename(p).startswith("_"):
            continue
        try:
            with open(p, encoding="utf-8") as fh:
                for line in fh:
                    try:
                        r = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(r, dict) and (since is None or _ts_of(r.get("at")) >= since):
                        out.append(r)
        except OSError:
            pass
    return sorted(out, key=lambda r: str(r.get("at") or ""))


def _redo_designed(root=None):
    out = {}
    try:
        with open(os.path.join(_redo_dir(root), "_designed.jsonl"), encoding="utf-8") as fh:
            for line in fh:
                try:
                    r = json.loads(line)
                    out[r["cause"]] = r.get("post") or ""
                except (ValueError, KeyError, TypeError):
                    pass
    except OSError:
        pass
    return out


def redo_classify(row):
    """G2F-CL89: the row's fault and kind as the kit names them now, from its own `why` (a refusal row); a relaunch row
    and a row with no text keep theirs. Rows logged before a kind was split (a refused board write filed as a conflict
    with the trunk) are counted under the right cause."""
    r = dict(row or {})
    why = str(r.get("why") or "").strip()
    # CU1: a loop row's cause is the loop guard's kind (`loop: <kind>`), written by loop_report; its `why` quotes the
    # refusal that looped, so re-reading it filed the loop under that refusal and CL89's goal never saw it handed on
    # a relaunch row and a loop row (DY1: LG1 names a loop's kind itself; read back from its evidence it became "its own:
    # refused" or "the trunk merged ... times", a cause the goal test saw unhanded) keep the kind they were written with
    # OW1: a failed outcome watch names its kind itself (`watch failed`); its `why` read back became "ow"
    if why and r.get("redone") not in ("launch", "loop", "watch"):
        r["fault"], r["kind"] = redo_fault(why), redo_kind(why)
    return r


def redo_reclassify(root=None):
    """Rewrite every redo file with its rows classified as redo_classify says: -> {file: rows changed}."""
    out = {}
    for p in sorted(glob.glob(os.path.join(_redo_dir(root), "*.jsonl"))):
        if os.path.basename(p).startswith("_"):
            continue
        with open(p, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
        new, n = [], 0
        for line in lines:
            try:
                r = json.loads(line)
            except ValueError:
                new.append(line)
                continue
            c = redo_classify(r) if isinstance(r, dict) else r
            if c != r:
                n += 1
                line = json.dumps(c, ensure_ascii=False, sort_keys=True)
            new.append(line)
        if n:
            with open(p, "w", encoding="utf-8") as fh:
                fh.write("\n".join(new) + "\n")
            out[os.path.basename(p)] = n
    return out


def _board_as_read():
    """{post id: post}: the local board.db and the git copy (board-mirror), the newer per post (CL16), {} on failure."""
    try:
        import argparse
        from kitcore import compact as _compact, config_sync as _config_sync
        posts, _c = _compact._load_board_docs(_config_sync.mirror_dir(argparse.Namespace(mirror=None)))
        return posts or {}
    except Exception:  # noqa: BLE001
        return {}


def _redo_post(post, db_path=None):
    """The post `post` as the kit reads it: the board, else (a worktree with no board, a stale local copy) the board as
    read (D4); None when there is none."""
    if not post:
        return None
    try:
        p = _posts._get_post(post, db_path=db_path)
    except Exception:  # noqa: BLE001
        p = None
    if not p and not db_path:
        p = _board_as_read().get(post)
    return p if isinstance(p, dict) else None


def _redo_on_board(post, db_path=None, open_only=False):
    """True when `post` is a post of the board that can carry the cause: not one made only on a lost local copy, not
    held or dropped (rd-relaunch-... was held for D6: no one works on it). `open_only`: nor finished (landed, merged)."""
    p = _redo_post(post, db_path)
    if not p:
        return False
    st = _state.parse_status(p).raw.lower() if isinstance(p, dict) else ""
    if re.match(r"(held|dropped|superseded|abandoned)\b", st):
        return False
    return not (open_only and _state.is_closed(st))


def redo_causes(root=None, since=None, db_path=None, board=False):
    """[{cause, fault, kind, count, minutes, tokens, steps, design}] most costly first. `board`: a design whose step is
    not on the board is dropped (G2F-CL89: four causes pointed at rd-* steps made on a web part's local copy only)."""
    by = {}
    designed = _redo_designed(root)
    if board:
        designed = {c: p for c, p in designed.items() if _redo_on_board(p, db_path)}
    for r in map(redo_classify, redo_rows(root, since=since)):
        c = redo_cause(r.get("fault") or "its own", r.get("kind") or "refused")
        d = by.setdefault(c, {"cause": c, "fault": r.get("fault") or "its own", "kind": r.get("kind") or "refused",
                              "count": 0, "minutes": 0.0, "tokens": 0, "steps": [], "design": designed.get(c, "")})
        d["count"] += 1
        d["last"] = r.get("at") or d.get("last") or ""     # rows are oldest first: the cause's latest row (D27)
        d["minutes"] += float(r.get("minutes") or 0)
        d["tokens"] += int(r.get("tokens") or 0)
        if r.get("step") and r["step"] not in d["steps"]:
            d["steps"].append(r["step"])
        for n in re.findall(r"\b[a-z0-9]+(?:-[a-z0-9]+){3,}\b", str(r.get("why") or "")):
            if n not in d.setdefault("named", []) and n not in d["steps"]:
                d["named"].append(n)               # the steps its refusals name (a merge branch's: the step it carries)
    return sorted(by.values(), key=lambda d: (-d["minutes"], -d["tokens"], d["cause"]))


def _redo_train(pid, db_path=None):
    try:
        return str((_posts._get_post(pid, db_path=db_path) or {}).get("train") or "")
    except Exception:  # noqa: BLE001
        return ""


def _redo_family(kind):
    """A cause's kind family: its words before the first colon ("relaunch: its session ended ..." -> "relaunch")."""
    return str(kind or "").split(":", 1)[0].strip().lower()


def _redo_kind_holder(kind, designed, db_path=None):
    """D6 (the owner, 2026-12-01, kept by EM5's merge): "you get the part with the most info to fix it". When every step
    that hit a cause is closed (gt1, superseded in P0.2), the live step already holding the most causes of the same
    kind family has the most on it; an open one first. "" when none: the cause is said, never made a step."""
    fam = _redo_family(kind)
    if not fam:
        return ""
    count = {}
    for cause, post in (designed or {}).items():
        if _redo_family(str(cause).split(": ", 1)[-1]) == fam and post:
            count[post] = count.get(post, 0) + 1
    ranked = sorted(count, key=lambda p: (-count[p], p))
    return next((p for p in ranked if _redo_on_board(p, db_path, open_only=True)), "") or \
        next((p for p in ranked if _redo_on_board(p, db_path)), "")


# D27 (the owner, 2026-12-11): "A fix names the class its failure belongs to and fixes the class at its shared code path,
# not the one case; a second failure in a class already fixed means the first fix was narrow: the class fix replaces
# it, never a third narrow one." measured: 2026-12-11, "stale board copy" was redone 14 times in a week after CL16,
# CL90, CL91, BD1, BD2 and the empty-read fix each patched one case of it. A cause back after a step fixed it (a `link`
# row, or a handed step that landed) is handed on as a class fix, and `done` on its step wants the class named.
CLASS_FIX_PIECE = "Class fix (D27)"


def redo_fixes(cause, root=None, db_path=None):
    """D27: the earlier fixes of `cause`, oldest first: each step `redo link` named for it, or a step it was handed to
    that landed. -> [{post, commit, at}] (at: when the fix was in: its landing, else the link)."""
    out = {}
    try:
        with open(os.path.join(_redo_dir(root), "_designed.jsonl"), encoding="utf-8") as fh:
            marks = [json.loads(x) for x in fh if x.strip()]
    except (OSError, ValueError):
        return []
    for m in marks:
        if not isinstance(m, dict) or m.get("cause") != cause or not m.get("post"):
            continue
        p = _redo_post(m["post"], db_path)
        if not p or not _redo_on_board(m["post"], db_path):
            continue
        commit = str(p.get("landed") or (p.get("proof") or {}).get("commit") or "")
        landed = bool(p.get("landed")) or _state.is_closed(p)
        if m.get("linked") or landed:
            out[m["post"]] = {"post": m["post"], "commit": commit[:9],
                              "at": str(p.get("landed_at") or m.get("at") or "") if landed else str(m.get("at") or "")}
    return sorted(out.values(), key=lambda f: _ts_of(f["at"]))


def class_fix_text(cause, fixes):
    """D27: the hand-off, said plainly."""
    return ("class fix (D27): %s came back after it was fixed by %s: name its class and fix it at the shared code path "
            "they all went through, replacing those narrow fixes (never a third narrow one); say it under `## class` in "
            "the form: `<class>: <the shared path fixed>`" % (
                cause, ", ".join("%s (%s)" % (f["post"], f["commit"] or "no commit on the post") for f in fixes)))


def class_fix_held(p):
    """D27: the class fix hand-off a post holds ('' when none): its `class_fix` field, or a piece the redo log handed."""
    cf = (p or {}).get("class_fix")
    if isinstance(cf, dict) and cf.get("text"):
        return str(cf["text"])
    return next((x["title"] for x in _guide.pieces_of(p or {}) if str(x["title"]).startswith(CLASS_FIX_PIECE)), "")


def class_named(p):
    """D27: the post names the class and the shared path it fixed: its `class` field (the form's `## class`) or a
    `class:` line of its body, as `<class>: <shared path>`."""
    v = str((p or {}).get("class") or "").strip()
    if not v:
        m = re.search(r"(?mi)^[ \t]*[-*]?[ \t]*class:[ \t]*(.+)$", str((p or {}).get("body") or ""))
        v = m.group(1).strip() if m else ""
    return bool(re.match(r"[^:\s][^:]*:\s*\S", v))


def redo_raise(root=None, db_path=None, train=""):
    """CL89 (M10's count on the redo rows), D6 (the owner, 2026-12-01: "A problem doesn't add a new part, you get the part
    with the most info to fix it"): each cause seen REDO_RAISE times with no one on it yet goes, once, to the step that
    knows most about it, the last step that hit it, as a piece on its post (`sub`), never as a new step; it is marked in
    _designed.jsonl with that step. `train` is kept for callers and unused: no step is made.
    D27: a cause back after the step it was linked or handed to landed goes on the same way as a class fix, its earlier
    fixes named (`class_fix` on the post, a piece).
    -> [{cause, post, handed: True[, class_fix]} | {cause, error}]."""
    out = []
    designed = _redo_designed(root)
    for c in redo_causes(root, db_path=db_path, board=True):
        fixes = redo_fixes(c["cause"], root, db_path) if c["design"] else []
        back = bool(fixes) and c["design"] in [f["post"] for f in fixes] and _ts_of(c.get("last")) > _ts_of(fixes[-1]["at"])
        if not back and (c["count"] < REDO_RAISE or c["design"]):
            continue
        # the last step that hit it AND is on the board (a branch name or a lost local post is nobody to hand it to)
        # an open step first (it can still act on the piece), else the last one that hit it
        cand = [s for s in list(reversed(c["steps"])) + list(reversed(c.get("named") or [])) if s != "board"]
        target = next((s for s in cand if _redo_on_board(s, db_path, open_only=True)), "") or \
            next((s for s in cand if _redo_on_board(s, db_path)), "")
        if not target:                                    # D6 via EM5: every hitter closed: the live step holding its kind
            target = _redo_kind_holder(c["kind"], designed, db_path)
        if not target:
            out.append({"cause": c["cause"], "error": "no step on the board hit it by name or holds a cause of its kind: "
                                                      "nobody to hand it to (D6: never a new step)"})
            continue
        piece = ("Redone %d times for one cause, %s: %s (%.0f min, %d tokens): make it impossible here (a check before the "
                 "work starts, a kit fix), never a third redo" % (c["count"], c["fault"], c["kind"], c["minutes"], c["tokens"]))
        cf = class_fix_text(c["cause"], fixes) if back else ""
        if back:                                          # D27: the piece says it first; the post carries it whole
            piece = "%s: %s, back after %s" % (CLASS_FIX_PIECE, c["cause"], ", ".join(f["post"] for f in fixes))
        try:
            made = _guide.subtask(target, piece, "open", db_path=db_path)
            if back and not made.get("error") and not _steps._board_write("update", "posts", target, {"class_fix": {
                    "cause": c["cause"], "fixes": fixes, "text": cf, "at": _steps._now_z()}}):
                made = {"error": "the board did not take the class fix on %s" % target}
        except Exception as e:  # noqa: BLE001
            made = {"error": str(e)}
        if made.get("error"):
            out.append({"cause": c["cause"], "error": made["error"]})
            continue
        d = _redo_dir(root)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, "_designed.jsonl"), "a", encoding="utf-8") as fh:
            fh.write(json.dumps(dict({"cause": c["cause"], "post": target, "handed": True, "at": _steps._now_z()},
                                     **({"class_fix": [f["post"] for f in fixes]} if back else {})), sort_keys=True) + "\n")
        hand = dict({"cause": c["cause"], "post": target, "handed": True}, **({"class_fix": cf} if back else {}))
        try:
            if _board_git.artifact_here():                    # G2F-CL89: a piece on the local copy only is not on the board
                hand["send"] = "python3 -I .kit/kit.py artifact post %s" % target
        except Exception:  # noqa: BLE001
            pass
        out.append(hand)
    return out


def redo_link(cause, post, root=None, db_path=None):
    """CU1: `kit.py redo link --cause "<fault>: <kind>" --post P`: the step that covers a cause the log counts (its
    design), marked in _designed.jsonl. Refused for a cause the log does not count or a post not on the board (held,
    dropped, or made on a lost local copy). -> {cause, post, linked} | {error}."""
    cause, post = str(cause or "").strip(), str(post or "").strip()
    known = {c["cause"]: c for c in redo_causes(root, db_path=db_path)}
    if cause not in known:
        return {"error": "no redo row has the cause %r (`kit.py redo show --json` lists them)" % cause}
    if not _redo_on_board(post, db_path):
        return {"error": "post %r is not a live post of the board (held, dropped, or only on a local copy)" % post}
    d = _redo_dir(root)
    os.makedirs(d, exist_ok=True)
    row = {"cause": cause, "post": post, "linked": True, "at": _steps._now_z()}
    with open(os.path.join(d, "_designed.jsonl"), "a", encoding="utf-8") as fh:
        fh.write(json.dumps(row, sort_keys=True) + "\n")
    return row


def _redo_post_for(post, db_path=None):
    """The step a branch name or post id means: a post id as given; a branch, the post whose branch it is."""
    post = str(post or "").strip()
    try:
        posts = _steps._all_posts(db_path) or {}
    except Exception:  # noqa: BLE001
        posts = {}
    if post in posts:
        return post
    hit = next((k for k, q in posts.items() if isinstance(q, dict) and post and str(q.get("branch") or "") == post), "")
    if not hit and post and posts:                    # CA4: the board was read and has no such post or branch
        return None
    return hit or post or "board"


def redo_cli(a):
    if a.action == "show":
        cs = redo_causes(since=time.time() - a.days * 86400)
        if a.json:
            print(json.dumps(cs, ensure_ascii=False, indent=1))
        else:
            skip = _redo_skip()
            print("\n".join(redo_week_lines(days=a.days)) or "No redo in the last %d day(s)." % a.days)
            if skip:
                print("(no row is written here: %s)" % skip)
        return 0
    if a.action == "jit":                            # LS2: a hook's repeat, said once with its cause's count and remedy
        line = redo_jit_line(a.cause, session=a.session)
        if line:
            print(line)
        return 0
    if a.action == "reclassify":
        print(json.dumps(redo_reclassify(), ensure_ascii=False))
        return 0
    if a.action == "link":
        r = redo_link(a.cause, a.post, db_path=a.db)
        print(json.dumps(r, ensure_ascii=False))
        return 1 if r.get("error") else 0
    if a.action == "raise":
        r = redo_raise(db_path=a.db)
        print(json.dumps(r, ensure_ascii=False))
        return 1 if any(x.get("error") for x in r) else 0
    pid = _redo_post_for(a.post, db_path=a.db)
    if pid is None and _redo_skip():                  # no row is written here anyway: the reason it is skipped says it
        pid = a.post
    elif pid is None:                                 # CA4: never a row for a post that does not exist (R8: exit 1)
        print(json.dumps({"redo": None, "error": "no post or branch %s on this board" % a.post}, ensure_ascii=False))
        return 1
    if a.action == "refused":
        r = redo_refused(pid, a.redo_cmd, [a.why or "%s refused" % a.redo_cmd])
    elif a.action == "passed":
        r = redo_passed(pid, a.redo_cmd, db_path=a.db)
    else:
        r = redo_relaunch(pid, why=a.why, db_path=a.db)
    if not r:                                         # RF1: a row not written says why, never a bare null
        skip = _redo_skip()
        r = {"redo": None, "skipped": skip} if skip else {"redo": None, "why": (
            "nothing refused before for %s %s" % (pid, a.redo_cmd) if a.action == "passed" else "no step")}
    print(json.dumps(r, ensure_ascii=False))
    return 1 if r.get("error") else 0


# LS2 (the owner, 2026-12-04: redo information "should be just in time, shown when a command or call is being repeated"):
# resume no longer opens with the week's redo; the moment a session repeats a command the log already counts for that
# cause (a relaunch of a step, a done refused again, a refused board write retried), that cause's count and remedy are
# said there, once per session and cause. The week stays one command away: `kit.py redo show`, `kit.py resume --redo`.
REDO_REMEDY = (                                      # the kind's words -> what to do instead of running it again
    (r"^relaunch", "do not launch it a third time: read its post's checkpoint and pieces, then continue only what is "
                   "left, or close it (`kit.py loop <step>` when it keeps dying)"),
    (r"board write refused", "send it once with `kit.py artifact post <step>`: it pins to the version the refusal named; "
                             "never resend the write by hand"),
    (r"stale board copy", "make the board reads resume prints first, then run it once"),
    (r"behind the trunk|conflict", "merge the trunk once (`git fetch origin main && git merge origin/main`), run the "
                                   "tests, then run it once"),
    (r"carries", "drop the other step's commits from your branch (CL78), then run it once"),
    (r"^intent", "fill `## intent` in the form (his goal, the cases, `real:`), then done"),
    (r"pieces still open|piece is marked", "mark each piece with `kit.py sub <step> \"<piece>\" --status done`, then done"),
    (r"^breaks", "make the break plant a fault the check sees (`breaks: revert` is the cheap one)"),
)
REDO_REMEDY_DEFAULT = "do what the refusal's fix lines say before running it again: never a third time for one cause"


def redo_remedy(kind):
    k = str(kind or "")
    return next((r for rx, r in REDO_REMEDY if re.search(rx, k, re.I)), REDO_REMEDY_DEFAULT)


def _redo_jit_seen_path(root=None):
    return os.path.join(root or K("ROOT"), ".kit", "run", "redo", "_jit_shown.json")


# signal: the same week the redo log's own summary counts (redo_week_lines, `kit.py redo show`): a cause older than that
# is not "again"
def redo_jit_line(cause, root=None, now=None, session=None, days=7, extra=0):
    """LS2: the one line said when a session repeats a command whose cause the redo log already counts this week, or ""
    (no row of that cause, or already said in this session). `cause`: "<fault>: <kind>"; `extra`: the occurrence under
    way, not yet a row. Marks the cause said for `session` (default: this session's id)."""
    try:
        t = float(now if now is not None else time.time())
        c = next((x for x in redo_causes(root, since=t - days * 86400) if x["cause"] == cause), None)
        if not c:
            return ""
        sid = str(session if session is not None else (os.environ.get("CLAUDE_SESSION_ID") or os.environ.get("KIT_SESSION_ID")
                                                       or "")) or "-"
        path = _redo_jit_seen_path(root)
        seen = _board_git._read_json(path) or {}
        said = seen.get(sid) or []
        if cause in said:
            return ""
        seen[sid] = said + [cause]
        os.makedirs(os.path.dirname(path), exist_ok=True)
        _config_sync.write_doc(path, seen)
        n = c["count"] + int(extra or 0)
        return "REDO, again: %s is counted %d time(s) this week (%.0f min, %s tokens; %s)%s. Remedy: %s." % (
            cause, n, c["minutes"], "{:,}".format(c["tokens"]), ", ".join(c["steps"][:3]),
            "; handed to step %s" % c["design"] if c.get("design") else "", redo_remedy(c["kind"]))
    except Exception:  # noqa: BLE001 - a line that cannot be made is never a failed command
        return ""


# signal: a week of redo, by cause, is what `kit.py redo show` and `resume --redo` show (LS2: no longer resume's opening); every older episode stays in the redo log and in
# `kit.py redo`
def redo_week_lines(root=None, now=None, days=7):
    """CL89: the first lines of resume: this week's redo minutes and tokens by cause ([] when there was none)."""
    t = float(now if now is not None else time.time())
    try:
        cs = redo_causes(root, since=t - days * 86400)
    except Exception as e:  # noqa: BLE001
        return ["## First: redo this week", "- the redo log could not be read: %s" % e, ""]
    if not cs:
        return []
    mins, toks, n = sum(c["minutes"] for c in cs), sum(c["tokens"] for c in cs), sum(c["count"] for c in cs)
    out = ["## First: redo this week (%d redo(s), %.0f min, %s tokens wasted)" % (n, mins, "{:,}".format(toks))]
    for c in cs[:8]:
        out.append("- %s: %d time(s), %.0f min, %s tokens (%s)%s" % (
            c["cause"], c["count"], c["minutes"], "{:,}".format(c["tokens"]), ", ".join(c["steps"][:4]),
            (" -> step %s" % c["design"]) if c["design"] else (" -> a step at the next one" if c["count"] < REDO_RAISE else "")))
    return out + [""]


def check_carried(root=None, pid=""):
    """CL78: a part's branch holds only its own work and the trunk: done refuses one that carries another open step's
    unlanded commits (a merge of its branch), naming it, before it reaches review."""
    if root is None:
        root = K("ROOT")
    la = _guide._landing_mod()
    if la is None or not hasattr(la, "carried"):
        return []
    br = _common.git("symbolic-ref", "--short", "-q", "HEAD", cwd=K("ROOT")).stdout.strip()
    if not br:
        return []
    try:
        la.ROOT = root
        found = la.carried(_common.git("rev-parse", "HEAD", cwd=K("ROOT")).stdout.strip(), br, pid, _launch.landing_steps(_steps._all_posts()))
    except Exception:  # noqa: BLE001
        return []
    return [la.carried_text(found, br, pid)] if found else []


def _merged_trunk_once(root, trunk):
    """NL1: the branch holds a merge of the trunk made since it forked (a merge commit, not on the trunk, whose other
    parent is a trunk commit): the part did its one merge."""
    def g(*a):
        return _common.git(*a, cwd=root, timeout=60)
    for line in g("rev-list", "--merges", "--parents", "origin/%s..HEAD" % trunk).stdout.splitlines():
        for par in line.split()[2:]:
            if not g("merge-base", "--is-ancestor", par, "origin/" + trunk).returncode:
                return True
    return False


def check_trunk_merged(root=None, check="", warn=None):
    """CL38: Done is judged by the kit as it is on the trunk now, not as it was when the part started (CL37 started
    before CL36's rule and skipped it): the work must contain origin/<trunk>. Only a repo with no origin at all is
    skipped (a local repo, a test); a fetch that fails or times out is refused (O55)."""
    if root is None:
        root = K("ROOT")
    # signal: the call's own exit decides; the timeout only stops a call that hangs
    def g(*a, timeout=60):
        return _common.git(*a, cwd=root, timeout=timeout)
    trunk = _common.trunk()
    try:
        if g("remote", "get-url", "origin").returncode:
            return []
        if g("rev-parse", "--abbrev-ref", "HEAD").stdout.strip() == trunk:
            return []
        fetched = g("fetch", "-q", "origin", trunk, timeout=180).returncode == 0
    except (OSError, subprocess.SubprocessError):
        fetched = False
    if not fetched:
        return ["cannot fetch origin/%s to check that your work contains it: fix the network or the remote, then done "
                "again (Done is never judged on an unknown trunk)" % trunk]
    if not g("merge-base", "--is-ancestor", "origin/" + trunk, "HEAD").returncode:
        return []
    # CL78: the trunk moved. Done merges it itself in a throwaway worktree and runs the check there; the part merges only
    # when that merge conflicts or the check fails merged (every landing used to send every running part into a merge loop).
    d = os.path.join(tempfile.mkdtemp(prefix="kit-done-"), "w")
    try:
        if g("worktree", "add", "-q", "--detach", d, "HEAD").returncode:
            return ["the trunk moved since you started and no throwaway worktree could be made to merge it: merge it yourself "
                    "(`git fetch origin %s && git merge --no-edit origin/%s`), then done again" % (trunk, trunk)]
        # CL92 (owner, 2026-11-30, M15): the file every part appends to (the ledger; map-added retired by MAP6) merges as land merges them,
        # both sides' entries kept: a branch behind the trunk passes when that merge is clean; only a real conflict sends
        # the part back (each refusal used to add a ledger entry, so the next merge conflicted again)
        la = _guide._landing_mod("_append_driver_args")
        if la:
            la.ROOT = root
        extra = la._append_driver_args(d) if la else []
        m = _common.git(*(["-c", "user.name=board kit", "-c", "user.email=kit@localhost"] + extra + ["merge", "-q", "--no-edit",
                            "origin/" + trunk]), cwd=d, timeout=180)
        if m.returncode and la and la._resolve_generated(d, trunk):
            m = subprocess.CompletedProcess(m.args, 0, m.stdout, m.stderr)
        once = _merged_trunk_once(root, trunk)
        if m.returncode and once:
            # NL1 (O17, M15): the part merged the trunk once already; the trunk that moved since is the land's to merge
            # (its conflict resolved once, there), never another round of merge -> done -> merge
            files = _common.git("diff", "--name-only", "--diff-filter=U", cwd=d, timeout=None).stdout.split()
            if warn is not None:
                warn.append(("the trunk moved again since your merge of it (%s would conflict): " + JUDGED + "; the land "
                             "merges the rest once") % (" ".join(files[:8]) or "?"))
            return []
        if m.returncode:
            files = _common.git("diff", "--name-only", "--diff-filter=U", cwd=d, timeout=None).stdout.split()
            return ["the trunk moved since you started and merging it conflicts in %s: merge it yourself (`git fetch origin %s && "
                    "git merge --no-edit origin/%s`), resolve, rerun the tests, then done again" % (" ".join(files[:8]) or "?", trunk, trunk)]
        cmd = str(check or "").strip()
        if cmd and not cmd.lower().startswith("manual:"):
            # signal: the check's own exit decides; 900 s only stops a check that hangs (a step's check is one suite
            # or less, and a suite is stopped at 600 s)
            lim = int((_posts._kit_config().get("kit") or {}).get("check_timeout_s") or 900)
            try:
                r = subprocess.run(cmd, shell=True, cwd=d, capture_output=True, text=True, timeout=lim,
                                   env=dict(os.environ, KIT_BREAKS_COPY="1", PYTHONDONTWRITEBYTECODE="1"))
                rc, tail = r.returncode, (r.stdout + r.stderr).strip()
            except subprocess.TimeoutExpired:
                rc, tail = 124, "no answer in %d s" % lim
            if rc and once:
                if warn is not None:
                    warn.append(("the trunk moved again since your merge of it and your check fails on the newer one (exit %d): "
                                 + JUDGED + "; the land runs it on the trunk") % rc)
                return []
            if rc:
                return ["the trunk moved since you started and your check fails merged with it (exit %d): %s. Merge it yourself "
                        "(`git fetch origin %s && git merge --no-edit origin/%s`), fix, then done again" % (rc, tail, trunk, trunk)]
        if warn is not None:
            warn.append("the trunk moved since you started: done merged origin/%s in a throwaway copy, cleanly%s; nothing to merge "
                        "here (the land merges it)" % (trunk, ", and your check passes there" if cmd and not cmd.lower().startswith("manual:") else ""))
        return []
    except (OSError, subprocess.SubprocessError) as e:
        return ["the trunk moved since you started and done could not merge it in a throwaway copy (%s): merge it yourself, then done again" % e]
    finally:
        g("worktree", "remove", "--force", d)
        shutil.rmtree(os.path.dirname(d), ignore_errors=True)


