"""kitcore.sessions: sessions, owners, promises, loops and the hand-over (P3.4b piece 13; was kitpy_sessions.py)"""
import glob
import json
import os
import re
import urllib.request
import urllib.parse
import urllib.error
from datetime import datetime, timedelta, timezone
from kitcore import checkout as _checkout
from kitcore import common as _common
from kitcore import land_claims as _land_claims
from kitcore import platform as _platform_core
from kitcore import redo as _redo
from kitcore import state as _state
from kitcore.landing import K
from kitcore import config_sync as _config_sync
from kitcore import artifact as _artifact
from kitcore import board_store as _board_store
from kitcore import index as _index
from kitcore import guide as _guide
from kitcore import board_git as _board_git
from kitcore import posts as _posts
from kitcore import steps as _steps


# ---------------------------------------------------------------- CL38: branches fully on the trunk, swept
KEEP_BRANCHES = ("board-mirror", "kit-usage")


def merged_branches(root=None, delete=False):
    """`kit.py branches [--delete]`: origin's branches whose every commit is on origin/<trunk> (a part's `cl<N>`, an
    old `part-<post>`), listed; with --delete, removed from origin in one push. The trunk, the board mirror, the usage
    ledger and the branch checked out here are never touched; a branch with a commit not on the trunk is kept and
    named. Returns (text, rc)."""
    root = root or K("ROOT")

    def g(*a):
        return _common.git(*a, cwd=root, timeout=300)
    cfg = _board_git._read_json(os.path.join(root, ".kit", "config.json")) or {}
    trunk = str((cfg.get("kit") or {}).get("main_branch") or "main")
    keep = {trunk, "HEAD", (cfg.get("mirror") or {}).get("branch") or "board-mirror"} | set(KEEP_BRANCHES)
    keep.add(g("rev-parse", "--abbrev-ref", "HEAD").stdout.strip())
    try:              # a part still at work keeps its branch, even fully merged (it pushes there again)
        busy = {str(p.get("branch")) for p in _steps._all_posts().values() if isinstance(p, dict) and p.get("branch")
                and not _state.is_closed(_state.parse_status(p).raw)}
        keep |= busy | {"part-" + _posts._slug(pid, 60) for pid, p in _steps._all_posts().items() if isinstance(p, dict)
                        and not _state.is_closed(_state.parse_status(p).raw) and p.get("branch")}
    except Exception:
        pass
    if g("fetch", "-q", "--prune", "origin").returncode:
        return "branches: cannot fetch origin", 1
    names = [x[len("origin/"):] for x in g("for-each-ref", "--format=%(refname:short)", "refs/remotes/origin").stdout.split()
             if x.startswith("origin/")]
    done_, kept = [], []
    for b in sorted(names):
        if b in keep:
            continue
        (done_ if g("merge-base", "--is-ancestor", "origin/" + b, "origin/" + trunk).returncode == 0 else kept).append(b)
    out = ["# Branches on origin (%d): %d fully on %s, %d with work not on it" % (len(names), len(done_), trunk, len(kept)),
           "fully on %s: %s" % (trunk, " ".join(done_) or "none"),
           "kept (work not on %s): %s" % (trunk, " ".join(kept) or "none")]
    if not delete:
        if done_:                                # CA6: no delete hint with none to delete
            out.append("Delete those fully on %s: `python3 -I .kit/kit.py branches --delete` (the owner's go)." % trunk)
        return "\n".join(out), 0
    if not done_:
        return "\n".join(out + ["nothing to delete"]), 0
    r = g("push", "origin", "--delete", *done_)
    if r.returncode:
        return "\n".join(out + ["delete failed: %s" % (r.stderr or r.stdout).strip()[-300:]]), 1
    return "\n".join(out + ["deleted %d branch(es) from origin" % len(done_)]), 0


def whoami(name=""):
    """`kit.py whoami [name]`: the session id a post's session_id names. A Claude Code web session: `session_<id>`
    (from the remote session id `cse_<id>`, platform.remote_session_id(), the id send_message and get_session take); else KIT_SESSION_ID;
    else CLAUDE_CODE_SESSION_ID (a CLI session's real id); else the name given (`claude --bg -n <name>`, no id known);
    else nothing (O55: never a made-up id)."""
    rid = _platform_core.remote_session_id()
    if rid:
        return "session_" + rid.split("_", 1)[1] if rid.startswith("cse_") else rid
    return os.environ.get("KIT_SESSION_ID") or os.environ.get("CLAUDE_CODE_SESSION_ID") or name or ""


# CL49: a part reports to the orchestrator that started it, on the device that started it, unless another claimed it.
# A fixed name (`<slug>-orchestrator`) matched dead sessions on another computer; the post now records its owner.
OWNER_KEYS = ("orchestrator", "orchestrator_name", "orchestrator_device")
REVIEW_OWNER_KEYS = ("review_orchestrator", "review_orchestrator_name", "review_orchestrator_device")


def my_device():
    """The device this session runs on: `web` for a Claude Code cloud session (send_message reaches it by its id from
    anywhere), else KIT_DEVICE, else the host name."""
    if _platform_core.has("message", "session_api", _board_git._platform()):   # reached by its id from anywhere
        return "web"
    if os.environ.get("KIT_DEVICE"):
        return os.environ["KIT_DEVICE"]
    import socket
    return socket.gethostname() or "unknown"


def orchestrator_here():
    """This orchestrator's address as a post records it: {orchestrator: its id (whoami), orchestrator_name: the session
    name a CLI SendMessage takes, orchestrator_device}. Empty when no id is known (never a made-up one)."""
    slug = _posts._slug(_posts._kit_config().get("project") or "project")
    dev = my_device()
    name = "" if dev == "web" else "%s-orchestrator" % slug
    addr = whoami(name)
    if not addr:
        return {}
    return {"orchestrator": addr, "orchestrator_name": name or addr, "orchestrator_device": dev}


def board_orchestrator(o):
    """LS1 (P3.2d): the session that holds the board now, from its `_orchestrator` post. `kit.py claim _orchestrator`
    writes both `session_id` and `orchestrator`; a claim made before LS1 wrote only `orchestrator` (with `claimed_at`) and
    left `session_id` on the session it replaced: the claim wins when it is newer than the last hand-over or start."""
    o = o if isinstance(o, dict) else {}
    sid, claimed = str(o.get("session_id") or ""), str(o.get("orchestrator") or "")
    if claimed and o.get("claimed_at") and str(o.get("claimed_at")) >= str(o.get("started_at") or o.get("handed_over_at") or ""):
        return claimed
    return sid


HANDOVER_HEAD = re.compile(r"^\s*(?:\*\*)?hand[- ]?over\b", re.I)


def latest_handover(comments):
    """LS1: the newest hand-over comment under `_orchestrator` ("Hand-over: ..."), written by an orchestrator (never the
    owner's words, never the clerk's), as (id, comment), or None."""
    best = None
    for cid, c in (comments or {}).items():
        if not isinstance(c, dict) or c.get("post_id") != "_orchestrator":
            continue
        if str(c.get("from") or c.get("author") or "").lower() in ("owner", "you", "", "clerk", "board-clerk"):
            continue
        if not HANDOVER_HEAD.match(str(c.get("text") or c.get("body") or "")):
            continue
        if best is None or str(c.get("created_at") or "") > str(best[1].get("created_at") or ""):
            best = (cid, c)
    return best


# signal: orchestrator 12 (2026-12-11) posted its hand-over, then landed two branches over the next 20 minutes; its
# successor, told only "you take over", started landing the same ones. Its lands came minutes apart, so a last act this
# recent says the outgoing session is still at work; quieter than that (and no land claim of its open), it has stopped
STILL_WORKING_MIN = 20


def _sid_tail(s):
    """A session id without its runtime's prefix: `cse_<id>` (a land claim's) and `session_<id>` (the board's) match."""
    s = str(s or "").strip()
    return s.split("_", 1)[1] if s.startswith(("session_", "cse_")) else s


def same_session(a, b):
    return bool(_sid_tail(a)) and _sid_tail(a) == _sid_tail(b)


def _utc(t):
    try:
        d = datetime.fromisoformat(str(t or "").strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def handed_over(posts, comments):
    """(holder, hand-over comment id, its time) when the session the board names has posted a hand-over since it took
    the board (a hand-over older than its claim was its predecessor's); else None."""
    o = (posts or {}).get("_orchestrator")
    if not isinstance(o, dict):
        return None
    holder = board_orchestrator(o)
    since = max(str(o.get("started_at") or ""), str(o.get("claimed_at") or "") if holder == str(o.get("orchestrator") or "") else "")
    found = []
    h = latest_handover(comments)
    hs = (h[1].get("session_id") or h[1].get("session")) if h else ""
    if h and (not hs or same_session(hs, holder)):     # a hand-over that names another session is not the holder's
        found.append((str(h[1].get("created_at") or ""), "comment `%s`" % h[0]))
    for k in (HANDOVER_KEY, "handover_taken"):           # CL93: handover.py's own record (`kit.py handover-mark`)
        r = o.get(k)
        if isinstance(r, dict) and same_session(r.get("from"), holder) and r.get("at"):
            found.append((str(r["at"]), "`_orchestrator.%s`" % k))
    found = [f for f in found if _utc(f[0]) and not (since and _utc(since) and _utc(f[0]) < _utc(since))]
    if not holder or not found:
        return None
    at, where = min(found, key=lambda f: _utc(f[0]))   # the first word of leaving: everything after it is "still"
    return holder, where, at


def outgoing_acts(posts, comments, holder, since, claims=(), leader=None, now=None):
    """What `holder` did after its hand-over at `since`, newest first: [(time, what)]; `live` True when it is still at
    work now (a land claim of its open, or a last act within STILL_WORKING_MIN). Read from the board (comments and
    posts naming its session, steps it claimed), its land claims (claims/land/* on board-mirror naming its session) and its leader
    heartbeat: only acts that carry its id (a `Land ...` commit on the trunk names no session: the successor's own
    lands read as the outgoing one's, 2026-12-11)."""
    t0, now = _utc(since), now or datetime.now(timezone.utc)
    if t0 is None:
        return [], False
    acts, live = [], False
    for cid, c in (comments or {}).items():
        if isinstance(c, dict) and _utc(c.get("created_at")) and _utc(c.get("created_at")) > t0 and any(
                same_session(c.get(k), holder) for k in ("session_id", "session", "by", "author_session")):
            acts.append((str(c.get("created_at")), "wrote comment `%s` under `%s`" % (cid, c.get("post_id") or "?")))
    for pid, p in (posts or {}).items():
        if (isinstance(p, dict) and not str(pid).startswith("_") and same_session(p.get("orchestrator"), holder)
                and _utc(p.get("claimed_at")) and _utc(p.get("claimed_at")) > t0):
            acts.append((str(p.get("claimed_at")), "claimed post `%s`" % pid))
    for c in claims or ():
        if same_session(c.get("who") or c.get("session"), holder) and not _land_claims.stale(c):
            live = True
            acts.append((str(c.get("at") or "?"), "is landing `%s` (its claim `%s` is open)" % (c.get("key"), c.get("ref") or "?")))
    ld = leader if isinstance(leader, dict) else {}
    if same_session(ld.get("session_id"), holder) and _utc(ld.get("heartbeat")) and _utc(ld.get("heartbeat")) > t0:
        acts.append((str(ld["heartbeat"]), "renewed its leader lease"))
    acts.sort(key=lambda a: _utc(a[0]) or now, reverse=True)
    last = _utc(acts[0][0]) if acts else None
    live = live or bool(last and (now - last) <= timedelta(minutes=STILL_WORKING_MIN))
    return acts, live


def still_working(posts, comments, session=None, root=None, now=None, m=None):
    """The outgoing orchestrator still at work after its hand-over, for a session that is not it: {holder, handover_at,
    acts} or None. Only when the board given names a session that handed over does it read git (its land claims)."""
    h = handed_over(posts, comments)
    if not h or (session and same_session(h[0], session)):
        return None
    holder, _, at = h
    root = root or K("ROOT")
    claims, ldr = [], None
    try:
        claims = _land_claims.claims(root, _land_claims.LAND)
    except Exception:  # noqa: BLE001 - git unreadable: the board's signal alone
        pass
    try:
        ldr = _board_git.read_leader(m)
    except Exception:  # noqa: BLE001
        pass
    acts, live = outgoing_acts(posts, comments, holder, at, claims, ldr, now=now)
    return {"holder": holder, "handover_at": at, "acts": acts} if live else None


def still_working_lines(w):
    """The block a successor reads first while its predecessor still acts after the hand-over."""
    if not w:
        return []
    return (["## First: the outgoing orchestrator `%s` is STILL WORKING after its hand-over (%s UTC)" % (
                w["holder"], w["handover_at"][:16].replace("T", " ")),
             "What it did since, newest first:"]
            + ["- %s UTC: %s" % (a[:16].replace("T", " "), what) for a, what in w["acts"][:6]]
            + ["Until it stops, NOT: claim `_orchestrator`, land, or relaunch a step it holds (`kit.py claim _orchestrator` "
               "and `kit.py land` refuse while it acts; the owner's order passes: `--said \"<his words>\"`, D17).",
               "Meanwhile you MAY: read the board and git, prepare branches (merge main into a ready branch; fix agents "
               "on their own branches), and answer the owner.",
               "Run `python3 -I .kit/kit.py resume --role orchestrator` again in a few minutes; it says when it has stopped.", ""])


def board_docs_at(url, token=None):
    """(`_orchestrator` as {id: post}, comments) of the board server at `url` alone (the one a claim writes), never a
    fallback to another board: unreadable, ({}, {})."""
    try:
        tok = _config_sync._resolve_board_token(token)
        o = _config_sync._board_request(url, "doc/posts/_orchestrator", token=tok).get("data")
        r = _config_sync._board_request(url, "db/comments?limit=5000", token=tok)
    except Exception:  # noqa: BLE001 - no board there: no hand-over to wait on
        return {}, {}
    return ({"_orchestrator": o} if isinstance(o, dict) else {}), {d["id"]: d.get("data") or {} for d in r.get("docs") or []}


def still_working_refusal(cmd, posts, comments, session=None, said="", m=None):
    """`kit.py claim _orchestrator` / `kit.py land`: the refusal text while the outgoing orchestrator still acts, else "".
    `posts` and `comments` are the board the command was given (no hand-over there: never refused)."""
    if str(said or "").strip():
        return ""                                     # D17: the owner's own words pass
    try:
        w = still_working(posts or {}, comments or {}, session if session is not None else whoami(), m=m)
    except Exception:  # noqa: BLE001 - an unreadable board never blocks
        return ""
    if not w:
        return ""
    last = w["acts"][0]
    return ("%s: NOT DONE: the outgoing orchestrator `%s` is still working after its hand-over at %s (last: %s, %s). "
            "Wait until it stops (`kit.py resume --role orchestrator` says so); the owner's order passes with "
            "--said \"<his words>\" (D17)." % (cmd, w["holder"], w["handover_at"], last[1], last[0]))


def takeover_lines(posts, comments, session=None, working=None):
    """LS1: a session taking the board over from another one gets, before anything else, the latest hand-over comment in
    full and the claim that makes the board its own. Nothing for the session the board already names. `working`
    (still_working's result): the outgoing session acts after its hand-over, said above everything else."""
    o = (posts or {}).get("_orchestrator")
    if not isinstance(o, dict):
        return []
    holder, me = board_orchestrator(o), str(session or "")
    if not holder or (me and holder == me):
        return []
    out = still_working_lines(working)
    out += ["## First: you take over from `%s` (its hand-over, then your claim)" % holder]
    h = latest_handover(comments)
    if h:
        cid, c = h
        out += ["Its hand-over, %s UTC (comment `%s` under `_orchestrator`), in full:" % (
            str(c.get("created_at") or "?")[:16].replace("T", " "), cid)]
        out += ["> " + ln if ln.strip() else ">" for ln in str(c.get("text") or c.get("body") or "").splitlines()]
        out += ["It is what that session knew; where the board below says otherwise, the board wins (CL62)."]
    else:
        out += ["No hand-over comment under `_orchestrator` (the previous session wrote none, or crashed): the board below "
                "is the whole record."]
    out += ["Claim the board now: `python3 -I .kit/kit.py claim _orchestrator` (it writes your id as `session_id` on "
            "`_orchestrator`%s; on an Artifact board it prints that post's one pinned `%s` update: make it as "
            "printed), and `python3 -I .kit/kit.py address` (CL66: your own address, never another orchestrator's). Then "
            "post one line under `_orchestrator`: \"Orchestrator <N> took over.\"" % (
                "" if me else ", which needs your id: `get_session` with no id, then `KIT_SESSION_ID=<id>`",
                _board_store.WRITE_TOOL)]
    return out + [""]


def address(release=False, url=None, token=None, platform=None):
    """CL66 (P3.2d): `kit.py address [--release]`: this orchestrator writes (or gives back) its own address on
    `_orchestrator`, one field per runtime and device (post_gate.address_fields): a takeover replaces only its own
    runtime's entry, never the other orchestrator's; `session_id` moves to it only when no other live one holds it."""
    g, me = _posts._post_gate(), orchestrator_here()
    if not me:
        return {"ok": False, "error": "no session id here (kit.py whoami prints none): an address needs your own id"}
    if not g or not hasattr(g, "address_fields"):
        return {"ok": False, "error": "post_gate.py here has no address_fields: update the kit (install.py . --update)"}
    url = url or _board_git.local_board_url()
    token = _config_sync._resolve_board_token(token)
    pl, now, box = platform or _board_git._platform(), _steps._now_z(), {}

    def fields(data):
        box["fields"] = g.address_fields(data, me["orchestrator"], pl, me["orchestrator_device"],
                                         me["orchestrator_name"], now, release=release)
        return dict(box["fields"], updated_at=now)
    try:
        data = _checkout._local_update(url, token, "posts", "_orchestrator", fields)
    except Exception as e:  # noqa: BLE001 - said, never a guess
        return {"ok": False, "error": "cannot write the board at %s: %s" % (url, e)}
    if data is None:
        return {"ok": False, "error": "no _orchestrator post on this board"}
    out = {"ok": True, "key": g.address_key(pl, me["orchestrator_device"]), "me": me["orchestrator"], "release": release,
           "fields": box["fields"], "addresses": g.orchestrator_addresses(data), "session_id": data.get("session_id") or ""}
    if _board_git.artifact_here():
        try:
            out["post_calls"] = _artifact.artifact_fields([("_orchestrator", dict(box["fields"], updated_at=now), ())],
                                                          url=url, token=token)[0]
        except Exception as e:  # noqa: BLE001 - written here; the Artifact's write is said
            out["push_error"] = str(e)
    return out


def address_text(r):
    if not r.get("ok"):
        return "address: %s\n" % r.get("error")
    lines = ["address: %s %s as `%s` on _orchestrator" % (r["me"], "given back" if r["release"] else "written", r["key"]),
             "- the orchestrators the owner's words go to (a post's own owner first, CL49): " +
             (", ".join("%s (%s)" % (a["session_id"], a["key"][len("addr_"):]) for a in r["addresses"]) or "none"),
             "- session_id (older readers): %s" % (r["session_id"] or "none")]
    if r.get("post_calls"):
        lines += ["", r["post_calls"].rstrip()]
    if r.get("push_error"):
        lines.append("- the Artifact's write was not prepared: %s" % r["push_error"])
    return "\n".join(lines) + "\n"


def step_owner(p, posts=None, review=False):
    """Who a step's part (review=True: its review) reports to: {address, name, device, how}. The post's own record
    (written by `launch`, `review` or `claim`); a post from before CL49 has none: the board's `_orchestrator`."""
    p = p if isinstance(p, dict) else {}
    if review and p.get("review_orchestrator"):
        return {"address": str(p["review_orchestrator"]), "name": str(p.get("review_orchestrator_name") or p["review_orchestrator"]),
                "device": str(p.get("review_orchestrator_device") or ""), "how": "it launched the review"}
    if p.get("orchestrator"):
        return {"address": str(p["orchestrator"]), "name": str(p.get("orchestrator_name") or p["orchestrator"]),
                "device": str(p.get("orchestrator_device") or ""),
                "how": "it claimed the step" if p.get("claimed_at") else "it launched the step"}
    o = (posts or {}).get("_orchestrator") if isinstance(posts, dict) else None
    o = o if isinstance(o, dict) else {}
    sid = board_orchestrator(o)                       # LS1: a newer claim wins over a stale session_id
    dev = (o.get("orchestrator_device") if sid == str(o.get("orchestrator") or "") and sid != str(o.get("session_id") or "")
           else o.get("device"))
    return {"address": sid, "name": sid, "device": str(dev or ""),
            "how": "no owner on the post (launched before CL49): the board's orchestrator" if sid else "nobody named"}


def report_lines(pid, p, posts=None, review=False):
    """`resume`'s "Where you report": the step's owner now, how to reach that one session, and what to do when it fails."""
    o = step_owner(p, posts, review=review)
    who = "your review" if review else "your step"
    if not o["address"]:
        return ["", "## Where you report", "- No orchestrator owns %s and the board names none: `python3 -I .kit/kit.py unreached %s "
                "--why \"no owner named\"`, then say so in your post; do not wait." % (who, pid), LAST_MESSAGE_LINE]
    dev, here = o["device"], my_device()
    rfmt = _board_git._rule("reply_format")
    if dev == "web" or o["address"].startswith(("session_", "cse_")):
        how = "`send_message` (claude-code-remote) with `session_id` `%s`" % o["address"]
    elif rfmt == "agy":
        how = "`send_message` to `%s`" % o["address"]
    elif rfmt == "none":
        how = "the board post (no inter-session message tool on this platform)"
    elif dev and dev != here:
        how = ("`SendMessage` to `%s`, only the row of device `%s` (a Remote Control row of that machine); a row of another "
               "machine with the same name is NOT it" % (o["name"], dev))
    else:
        how = ("`SendMessage` to `%s`, the session on this computer (`%s`); a row of another machine, or a cloud row, with the "
               "same name is NOT it" % (o["name"], here))
    return ["", "## Where you report",
            "- The orchestrator that owns %s: `%s`%s, device `%s` (%s)." % (
                who, o["address"], (" (session name `%s`)" % o["name"]) if o["name"] != o["address"] else "", dev or "not recorded", o["how"]),
            "- Reach it with %s: `Done. Check post %s.`" % (how, pid),
            ] + ([PARENT_LINE % o["address"]] if _board_git._rule("parent_address") == "creator" else []) + [
            "- The send fails, or no live session matches (ListAgents shows none on that device, or only stale ones): "
            "`python3 -I .kit/kit.py unreached %s --why \"<what failed>\"`; your post then says so and every orchestrator's resume "
            "lists it to claim. Do not wait, do not send to a look-alike." % pid, LAST_MESSAGE_LINE]


# CM1 piece 2: where sessions start through the session API, `@parent` is the session that created this one; a
# hand-over leaves it behind, so a Done goes to the owner by id (guard_rules.send_main refuses a Done to @parent)
PARENT_LINE = ("- Never `@parent`: here it names the session that created yours, which a hand-over leaves behind; "
               "`%s` owns your step now.")


# CL60: said once, in the report section of a part's and a review's resume, before the closing message (a Stop hook only
# refuses it after it is on screen); the PostToolUse hook repeats it after each last step.
LAST_MESSAGE_LINE = ("- After that send (or `unreached`), your next and last chat message is a single \"\u00b7\": nothing "
                     "before it, no summary; the post holds the result.")


def _owner_write(pid, fields, url=None, token=None, drop=(), push=True, narrow=False):
    """Merge `fields` into a post of the local board (`drop`: written as null, which reads as absent); with an attached
    Artifact board on the web, the batch too. `narrow` (OF1, the orchestrator's own fields on a part's post): only
    these fields go, pinned to a read made just before (artifact_fields), never the whole post's delta."""
    url = url or _board_git.local_board_url()
    token = _config_sync._resolve_board_token(token)
    try:
        data = _checkout._local_update(url, token, "posts", pid, dict(fields, **{k: None for k in drop}))
    except Exception as e:
        return {"ok": False, "post": pid, "error": "cannot write the board at %s: %s" % (url, e)}
    if data is None:
        return {"ok": False, "post": pid, "error": "no post %s on this board" % pid}
    out = {"ok": True, "post": pid, "data": data}
    if push and _board_git.artifact_here():
        try:
            out["post_calls"] = (_artifact.artifact_fields([(pid, fields, drop)], url=url, token=token)[0] if narrow else
                                 _artifact.artifact_post(pid, url=url, token=token)[0])    # CL91: that post's own pinned write
        except Exception as e:
            out["push_error"] = str(e)
    return out


def claim(pid, url=None, token=None, said=""):
    """`kit.py claim <post>`: this orchestrator takes a step explicitly (CL49): writes its own address on the post (the
    part's and the review's owner) and says what to tell the part. Taking over the board alone claims nothing."""
    return claim_many([pid], url=url, token=token, said=said)


def running_posts(url=None, token=None):
    """CB1: the board's running steps (in progress, not done, held or closed): the ids `claim --all-running` takes."""
    try:                                              # the board this claim writes (the local server)
        r = _config_sync._board_request(url or _board_git.local_board_url(), "db/posts?limit=5000", token=_config_sync._resolve_board_token(token))
        posts = {d["id"]: d.get("data") or {} for d in r.get("docs") or []}
    except Exception:  # noqa: BLE001 - no board server: its git copy
        posts = _steps._all_posts()
    return sorted(pid for pid, p in (posts or {}).items() if isinstance(p, dict) and not str(pid).startswith("_")
                  and not p.get("removed") and _state.post_state(p) == "running")


def claim_many(pids, url=None, token=None, said=""):
    """CB1: `kit.py claim <post>... | --all-running`: each post written on the local board, then ONE Artifact read for
    those whose version is not known here and ONE batch write for all of them (artifact_posts), never a call per
    post. One post: the result `claim` always gave; several: {"ok", "posts": [results], "post_calls"}."""
    pids = list(dict.fromkeys(p for p in pids if p))
    me = orchestrator_here()
    if not me:
        err = "no session id here (kit.py whoami prints none): a claim needs your address"
        return {"ok": False, "post": " ".join(pids), "error": err}
    if not pids:
        return {"ok": False, "post": "", "error": "no post to claim (no running step on the board)"}
    url = url or _board_git.local_board_url()
    token = _config_sync._resolve_board_token(token)
    if "_orchestrator" in pids:                       # the outgoing orchestrator still acts after its hand-over
        bp, bc = board_docs_at(url, token)            # the board this claim writes, never another
        no = still_working_refusal("claim _orchestrator", bp, bc, me["orchestrator"], said)
        if no:
            return {"ok": False, "post": " ".join(pids), "error": no}
    rs = []
    for pid in pids:
        # CB1 (found on the real board): stamped, so a read made after it (a fresh container) never undoes it: with the
        # same updated_at as the Artifact's copy, keep_newer took theirs and the claim was lost, and so was its write
        now = _steps._now_z()
        fields = dict(me, claimed_at=now, updated_at=now, review_orchestrator=me["orchestrator"],
                      review_orchestrator_name=me["orchestrator_name"], review_orchestrator_device=me["orchestrator_device"])
        if pid == "_orchestrator":
            # the owner, 2026-12-04: a part whose post names no owner falls back to _orchestrator.session_id; a claim
            # that left it on the retired orchestrator sent QU1's Done there
            fields.update(session_id=me["orchestrator"], device=me["orchestrator_device"], started_at=now)   # LS1
        r = _owner_write(pid, fields, url=url, token=token, drop=("orchestrator_unreached",), push=False)
        r["fields"] = fields
        if r.get("ok") and pid == "_orchestrator":
            r["tell"] = ("the board is yours (`_orchestrator`.session_id = %s): tell the clerk and each running part with no "
                         "owner on its post your id, one line each." % me["orchestrator"])
        elif r.get("ok"):
            sid = str(r["data"].get("session_id") or "")
            r["tell"] = ("message the part%s: \"%s on %s claimed post %s: report to it from now on (`kit.py resume --role "
                         "part` names it).\"" % ((" (session `%s`)" % sid) if sid and not sid.startswith("pending") else "",
                                                 me["orchestrator"], me["orchestrator_device"], pid))
        rs.append(r)
    done = [r["post"] for r in rs if r.get("ok")]
    calls = ""
    if done and _board_git.artifact_here():
        try:
            # CB1: one read, one batch, for all of them; OF1: only the claim's fields, pinned to that fresh read
            calls = _artifact.artifact_fields([(r["post"], r["fields"], ("orchestrator_unreached",)) for r in rs if r.get("ok")],
                                    url=url, token=token)[0]
        except Exception as e:  # noqa: BLE001 - written here; the post's own write is printed again by hand
            for r in rs:
                if r.get("ok"):
                    r["push_error"] = str(e)
    if len(pids) == 1:
        if calls:
            rs[0]["post_calls"] = calls
        return rs[0]
    return {"ok": all(r.get("ok") for r in rs), "post": " ".join(pids), "posts": rs, "post_calls": calls}


def unreached(pid, why="", url=None, token=None):
    """`kit.py unreached <post>`: the part could not reach its owner (the send failed, or no live session matches): its
    post says so (`orchestrator_unreached`), and every orchestrator's resume lists it to claim (CL49)."""
    try:
        d = _config_sync._board_request(url or _board_git.local_board_url(), "doc/posts/" + urllib.parse.quote(pid, safe=""), token=_config_sync._resolve_board_token(token))
        p = d.get("data") if isinstance(d.get("data"), dict) else {}
        o = _config_sync._board_request(url or _board_git.local_board_url(), "doc/posts/_orchestrator", token=_config_sync._resolve_board_token(token)).get("data")
    except Exception:
        p, o = {}, None
    o = step_owner(p, {"_orchestrator": o} if isinstance(o, dict) else None)
    note = {"at": _steps._now_z(), "to": o["address"], "device": o["device"], "why": str(why or "the send failed")[:300]}
    return _owner_write(pid, {"orchestrator_unreached": note}, url=url, token=token)


def owner_text(cmd, r):
    if "posts" in r:                                  # CB1: several claimed at once, their writes printed once
        out = [owner_text(cmd, dict(x, post_calls="")).rstrip() for x in r["posts"]]
        if r.get("post_calls"):
            out.append(r["post_calls"].rstrip())
        return "\n".join(x for x in out if x) + "\n"
    if not r.get("ok"):
        return "Not %s: %s\n" % ("claimed" if cmd == "claim" else "written", r.get("error"))
    d = r["data"]
    if cmd == "claim":
        out = ["claimed: %s is yours (%s on %s)" % (r["post"], d.get("orchestrator"), d.get("orchestrator_device")), r.get("tell", "")]
    else:
        u = d.get("orchestrator_unreached") or {}
        out = ["written: %s could not reach %s (%s); every orchestrator's resume lists it to claim" % (
            r["post"], u.get("to") or "its orchestrator", u.get("why"))]
    if r.get("post_calls"):
        out.append(r["post_calls"].rstrip())
    if r.get("push_error"):
        out.append("the post's write was not built (%s): run `python3 -I .kit/kit.py artifact post %s`" % (r["push_error"], r["post"]))
    return "\n".join(x for x in out if x) + "\n"


# M16 (F30: orchestrator 4 never wrote the review-scope step it proposed, the owner assumed it existed; F44: it found a
# gap and only mentioned it): what an orchestrator says it will add, read from its own comments and posts.
PROMISE_RE = re.compile(
    r"\b(?:(?:I|we)(?:'ll| will| shall| am going to|'m going to| are going to|'re going to)|next,? I|(?:I|we)(?:'d| would))"
    r"\s+(?:also\s+|then\s+|now\s+|first\s+|soon\s+)?(?:add|plan|write|create|open|make|file|put|queue|propose)\b"
    r"[^.!?\n]{0,90}?\b(?:steps?|parts?|cards?)\b"
    r"|\b(?:(?:I|we)(?:'ll| will| shall| am going to|'m going to)|next,? I)\s+(?:also\s+|then\s+|now\s+)?"
    r"(?:add|plan|write|create|open|file|queue)\s+(?:step\s+|part\s+)?(?-i:[A-Z]{1,4}\d{1,3}[a-z]?)\b"
    r"|\b(?:propos(?:e|ing)|suggest(?:ing)?|planning)\s+(?:a|one|the|two|three)\s+(?:new\s+|separate\s+|follow-up\s+)?(?:steps?|parts?)\b"
    r"|\b(?:a|one|the)\s+(?:new\s+|follow-up\s+)?(?:step|part)\s+(?:for|to)\b[^.!?\n]{3,90}?\b(?:will follow|is next|comes next|follows)\b",
    re.I)
PART_ID_RE = re.compile(r"(?<![\w-])([A-Z]{1,4}\d{1,3}[a-z]?)(?![\w])")
PROMISE_STOP = set("about after again their there these those which while would should could with from into that this "
                   "will step steps part parts card plan add write create make also then next first owner board kit".split())


def _promise_words(text):
    return {w for w in re.findall(r"[a-z][a-z-]{3,}", str(text or "").lower()) if w not in PROMISE_STOP}


NOT_PROMISERS = ("owner", "kit")     # M19: his own words are asks, not promises; the kit's notices promise nothing


def _promiser(who, author=None):
    who = str(who or "").strip()
    if author:
        return who == author
    return bool(who) and who.lower() not in NOT_PROMISERS


# measured: 2026-12-04, a step goes from created to completed p50 2.2 h, p90 50 h (64 steps on the board): a promise
# older than 3 days that never became a step was dropped
def promised_steps(posts, comments, now=None, days=3, author=None):
    """The steps a session said it would add (in a comment or a post of its own, the last `days` days) that are not
    on the board: [{at, where, said, parts, who}]. M19: every role's (a part, a review, the clerk, the orchestrator),
    not only the orchestrator's; `author` narrows to one. A promise naming a part (CL80) is kept when no step has that
    part; one naming none, when no step made from a few minutes before it on shares two of its words with it."""
    now = now or datetime.now(timezone.utc)
    since = now - timedelta(days=days)
    steps = {k: v for k, v in (posts or {}).items() if isinstance(v, dict) and not str(k).startswith("_")
             and not v.get("removed") and v.get("train") and v.get("part")}
    parts = {str(v.get("part")).strip().lower() for v in steps.values()}
    said = []
    for cid, c in (comments or {}).items():
        if isinstance(c, dict) and _promiser(c.get("from"), author) and not c.get("like") and c.get("kind") != "conflict":
            said.append((str(c.get("created_at") or ""), "comment %s on %s" % (cid, c.get("post_id")), str(c.get("text") or ""),
                         str(c.get("from"))))
    for pid, p in (posts or {}).items():
        if isinstance(p, dict) and not p.get("removed") and _promiser(p.get("from"), author) and not (p.get("train") and p.get("part")):
            said.append((str(p.get("created_at") or ""), "post %s" % pid, " ".join(str(p.get(f) or "") for f in ("title", "body")),
                         str(p.get("from"))))
    out = []
    for at, where, text, who in said:
        try:
            t = _config_sync.iso(at)
        except (ValueError, TypeError, AttributeError):
            continue
        if t < since:
            continue
        plain = re.sub(r"```.*?```|`[^`\n]*`|^\s*>.*$", " ", text, flags=re.S | re.M)
        for m in PROMISE_RE.finditer(plain):
            a = max(plain.rfind(x, 0, m.start()) for x in (". ", "! ", "? ", "\n")) + 1
            ends = [i for i in (plain.find(x, m.end()) for x in (". ", "! ", "? ", "\n")) if i >= 0]
            sent = re.sub(r"\s+", " ", plain[a:min(ends) if ends else len(plain)]).strip()
            ids = [x for x in PART_ID_RE.findall(sent)]
            if ids:
                if any(x.lower() in parts for x in ids):
                    continue
            else:
                words = _promise_words(sent)
                hit = False
                for v in steps.values():
                    try:
                        made = _config_sync.iso(str(v.get("created_at") or ""))
                    except (ValueError, TypeError, AttributeError):
                        continue
                    if made >= t - timedelta(minutes=10) and len(words & _promise_words(
                            " ".join(str(v.get(f) or "") for f in ("title", "task", "body")))) >= 2:
                        hit = True
                        break
                if hit:
                    continue
            out.append({"at": at, "where": where, "said": sent, "parts": ids, "who": who})
    return sorted(out, key=lambda r: r["at"])


def promised_lines(posts, comments, now=None):
    rows = promised_steps(posts, comments, now=now)
    if not rows:
        return []
    out = ["", "## Steps you said you would add, not on the board (%d)" % len(rows),
           "(add each with `kit.py step new`, or say under it that it was dropped and why)"]
    for r in rows[-10:]:
        out.append("- %s, %s (%s): \"%s\"" % (r["at"][5:16].replace("T", " "), r["where"], r.get("who") or "?", _index._short(r["said"], 160)))
    return out


# M19: found work a post names (F82: MAP2 wrote "next: ..." in its handoff and planned none of it until he asked)
FOUND_RE = re.compile(
    r"\bnext\s*:|\bto ?do\b|\bstill to\b|\bfollow[- ]up\b|\bnot (?:made|built|done|tested|planned) yet\b"
    r"|\bshould\s+(?:also\s+|still\s+|then\s+|next\s+|later\s+|now\s+|first\s+)?(?:be\s+)?"
    r"(?:add|build|make|write|plan|test|measure|fix|run|cover|survey|try|compare|redo|split|replace|extend|get|give)\w*\b",
    re.I)
NOTHING_TO_DO_RE = re.compile(r"\b(?:nothing|no(?:thing)? more|not anything)\b[^.;:!?]{0,25}?\bto ?do\b", re.I)
NOT_A_STEP_RE = re.compile(r"\|\s*not a step\s*:\s*\S", re.I)
# ids that are never steps: an intent case (I1), a ledger entry (F82, O1, D4, K4, L2, E1), a piece (P1); R and M are steps too
NOT_STEP_ID_RE = re.compile(r"^(?:I|F|O|D|K|L|E|P|Q)\d{1,3}[a-z]?$")
NOTHING_LEFT_RE = re.compile(r"^\s*(?:-\s*)?(?:nothing(?: left)? (?:un)?checked|none|nothing)\s*\.?\s*$", re.I)


def found_work(p, parts, skip_ids=()):
    """M19 (P4.0: a record at land, no longer a refusal at done): the lines of a post's handoff, not_checked and body that
    name work to do ("next:", "to do", "should ...", a step id not on the board) and no step on the board holds:
    [{field, line, why}]. A line naming a step in `parts`, or ending `| not a step: <why>`, has its home."""
    parts = {x.upper() for x in parts or ()}
    own = str((p or {}).get("part") or "").strip().upper()
    skip = {x.upper() for x in skip_ids or ()} | ({own} if own else set())
    out = []
    for field in ("handoff", "not_checked", "body"):
        raw = (p or {}).get(field)
        text = "\n".join(str(x) for x in raw) if isinstance(raw, list) else str(raw or "")
        text = re.sub(r"(?ms)^\s*```.*?^\s*```\s*$", "", text)
        for line in text.splitlines():
            if not line.strip() or re.match(r"^\s*>", line) or NOTHING_LEFT_RE.match(line) or NOT_A_STEP_RE.search(line):
                continue
            plain = re.sub(r"`[^`\n]*`|\[[^\]\n]*\]\([^)\n]*\)|https?://\S+|\"[^\"\n]*\"|\u201c[^\u201d\n]*\u201d", " ", line)
            ids = {x.upper() for x in PART_ID_RE.findall(plain)}
            if (ids - {own}) & parts:
                continue                                 # it names a planned step: its home
            unknown = sorted(x for x in ids - parts - skip if not NOT_STEP_ID_RE.match(x))
            m = FOUND_RE.search(NOTHING_TO_DO_RE.sub(" ", plain))
            if unknown:
                why = "names %s, not a step on the board" % ", ".join(unknown[:3])
            elif m:
                why = "says %r and names no planned step" % m.group(0).strip()
            else:
                continue
            out.append({"field": field, "line": re.sub(r"\s+", " ", line).strip()[:200], "why": why})
    return out


# LG1: what the orchestrator weighs for each kind of loop (it decides: the part only stops, pushes and reports)
LOOP_DECIDE = {
    "trunk chase": "another step keeps landing under it: wait for the running steps that touch its files to land, then one rebase",
    "same refusal": "the kit refuses the same thing again: fix the kit (R5), or what the refusal names, then let it continue once",
    "refused again": "done keeps finding something new: read the refusals in the evidence; a kit gap is fixed at once, else continue it once",
    "cycle": "a few calls go round (sync, write refused, sync): another writer or a stale copy; wait for it, or fix the kit",
    "same call": "the same call over and over (a poll, a retry): tell it what it waits for, or hand to the owner",
    "relaunch": "launched again and again: hand to the owner, or fix what kills its sessions, before a new launch",
}
LOOP_DECISIONS = ("wait", "rebase", "owner", "fix-kit", "continue")


def _loop_found(pid, root=None):
    """The loop the hook found for this step (.kit/run/loop/post-<id>.json), else the kit's own refusal record."""
    base = root or K("ROOT")
    d = _board_git._read_json(os.path.join(base, ".kit", "run", "loop", "post-%s.json" % re.sub(r"[^\w.-]", "_", pid))) or {}
    if d.get("kind"):
        return d
    for path in sorted(glob.glob(os.path.join(base, ".kit", "run", "redo", re.sub(r"[^A-Za-z0-9._-]", "_", pid) + ".*.json"))):
        st = _board_git._read_json(path) or {}
        if st.get("loop"):
            return {"kind": st.get("loop_kind") or "same refusal", "why": "%s refused %d times" % (st.get("cmd"), st.get("refusals") or 0),
                    "evidence": st.get("texts") or [st.get("text") or ""]}
    return {}


def loop_write(pid, loop, url=None, token=None):
    """The post's `loop` field (LG1); the Artifact's own write printed where it is the board."""
    return _owner_write(pid, {"loop": loop}, url=url, token=token)


def loop_report(pid, kind="", why="", evidence=None, push=True, url=None, token=None, root=None):
    """`kit.py loop <post>` (LG1): a part stopped by a loop writes its kind and evidence in its post, checkpoints and pushes
    its branch, and gets the one line for the orchestrator. Nothing is decided here."""
    found = _loop_found(pid, root=root)
    loop = {"kind": kind or found.get("kind") or "same refusal", "why": why or found.get("why") or "",
            "evidence": [str(x)[:200] for x in (evidence or found.get("evidence") or [])][-6:],
            "at": _steps._now_z(), "session": os.environ.get("CLAUDE_SESSION_ID") or found.get("session") or "", "decision": "pending"}
    ck = _guide.checkpoint(post=pid, message="LG1 loop stop: %s" % loop["kind"], push=push, quiet=True, on_step_branch=True, stamp=True,
                    url=url, token=token) if push is not None else {}
    loop["checkpoint"] = {k: ck.get(k) for k in ("branch", "sha", "pushed") if ck.get(k) is not None}
    r = loop_write(pid, loop, url=url, token=token)
    try:
        if not _redo._redo_off(root):
            _redo._redo_write({"step": pid, "redone": "loop", "fault": "the kit" if loop["kind"] in ("same refusal", "relaunch") else "its own",
                         "kind": "loop: " + loop["kind"], "why": (loop["why"] + ": " + "; ".join(loop["evidence"][-2:]))[:240],
                         "refusals": 0, "minutes": 0.0, "tokens": 0, "at": loop["at"]}, root)
            loop_raised = _redo.redo_raise(root=root)       # DY1: a loop seen twice is a cause like any other: handed on (CL89)
        else:
            loop_raised = []
    except Exception:  # noqa: BLE001
        loop_raised = []
    for f in glob.glob(os.path.join(root or K("ROOT"), ".kit", "run", "loop", "*.json")):   # the hook's stop is lifted: reported
        d = _board_git._read_json(f) or {}
        if d.get("stopped") and (d.get("found") or {}).get("post") == pid:
            d["stopped"] = False
            _config_sync.write_doc(f, d)
    p = (r.get("data") or {}) if r.get("ok") else {}
    o = step_owner(p) if p else {}
    r.update({"loop": loop, "checkpoint": ck, "send": "Loop: check post %s" % pid, "to": (o or {}).get("address") or p.get("orchestrator")})
    if loop_raised:
        r["raised"] = loop_raised
    return r


def loop_decide(pid, decision, note="", url=None, token=None):
    """`kit.py loop <post> --decide <what>`: the orchestrator's decision on a loop, on the post."""
    if decision not in LOOP_DECISIONS:
        return {"ok": False, "post": pid, "error": "decide one of %s" % ", ".join(LOOP_DECISIONS)}
    try:
        d = _config_sync._board_request(url or _board_git.local_board_url(), "doc/posts/" + urllib.parse.quote(pid, safe=""), token=_config_sync._resolve_board_token(token))
        cur = (d.get("data") or {}).get("loop") or {}
    except Exception:
        cur = {}
    return _owner_write(pid, {"loop": dict(cur, decision=decision, note=str(note)[:300], decided_at=_steps._now_z())}, url=url,
                        token=token, narrow=True)     # OF1: the orchestrator's field only, pinned to a fresh read


def loop_read(pid, url=None, token=None, root=None):
    """OF1 (orchestrator 6 recorded 4 false loops with a bare `kit.py loop <post>`): a call with neither --kind nor
    --decide is a read. It prints the loop on the post and the one the hook found here, and writes nothing."""
    try:
        d = _config_sync._board_request(url or _board_git.local_board_url(), "doc/posts/" + urllib.parse.quote(pid, safe=""), token=_config_sync._resolve_board_token(token))
        cur = (d.get("data") or {}).get("loop") if d.get("exists") else None
    except Exception:  # noqa: BLE001 - no board here: only what the hook found
        cur = None
    return {"ok": True, "post": pid, "read": True, "loop": cur if isinstance(cur, dict) else {},
            "found": _loop_found(pid, root=root)}


def loop_text(r):
    if not r.get("ok"):
        return "Not written: %s\n" % r.get("error")
    if r.get("read"):                                  # OF1: a bare call wrote nothing
        lp, f = r.get("loop") or {}, r.get("found") or {}
        out = ["loop on %s: %s" % (r["post"], "%s (%s), decision %s" % (lp.get("kind"), lp.get("why"), lp.get("decision"))
                                   if lp else "none recorded")]
        if f.get("kind"):
            out.append("  the hook found here: %s (%s)" % (f.get("kind"), f.get("why") or ""))
        out.append("Nothing written (a bare call is a read). A part records its loop: `python3 -I .kit/kit.py loop %s --kind "
                   "\"%s\"`; the orchestrator decides: `--decide wait|rebase|owner|fix-kit|continue`." % (
                       r["post"], f.get("kind") or "<kind>"))
        return "\n".join(out) + "\n"
    lp = r.get("loop") or (r.get("data") or {}).get("loop") or {}
    out = ["loop on %s: %s (%s), decision %s" % (r["post"], lp.get("kind"), lp.get("why"), lp.get("decision"))]
    out += ["  evidence: " + e for e in lp.get("evidence") or []]
    ck = r.get("checkpoint") or {}
    if ck:
        out.append("  branch %s at %s%s" % (ck.get("branch"), ck.get("sha"), ", pushed" if ck.get("pushed") else ", NOT pushed: " + str(ck.get("error") or ck.get("reason") or "")))
    pc = r.get("post_calls") or []
    for c in ([pc] if isinstance(pc, str) else pc):                   # artifact_post prints its calls as one text
        out.append(c if isinstance(c, str) else "Make this call: " + json.dumps(c, ensure_ascii=False))
    if r.get("send"):
        out.append("Then send_message to the orchestrator%s: \"%s\" and end your turn." % (
            (" `%s`" % r["to"]) if r.get("to") else "", r["send"]))
    return "\n".join(out) + "\n"


def loop_lines(posts):
    """The orchestrator's resume (LG1): every open loop, its kind, evidence and what that kind calls for."""
    out = []
    for pid, p in sorted((posts or {}).items()):
        lp = p.get("loop") if isinstance(p, dict) else None
        if pid.startswith("_") or not isinstance(lp, dict) or lp.get("decision") not in (None, "", "pending"):
            continue
        if _state.is_closed(p):
            continue
        out.append("- `%s` (%s): LOOP %s at %s: %s. %s. Decide: `python3 -I .kit/kit.py loop %s --decide wait|rebase|owner|fix-kit|continue`" % (
            pid, p.get("part") or pid, lp.get("kind"), lp.get("at"), lp.get("why") or "?",
            LOOP_DECIDE.get(lp.get("kind"), "read the evidence"), pid))
        out += ["  - " + str(e)[:160] for e in (lp.get("evidence") or [])[-3:]]
    return ["", "## Loops: parts stopped, waiting for your decision"] + out if out else []


def unreached_lines(posts):
    """Every orchestrator's resume: the open steps whose part could not reach its owner, to claim (CL49)."""
    out = []
    for pid, p in sorted((posts or {}).items()):
        if pid.startswith("_") or not isinstance(p, dict) or not isinstance(p.get("orchestrator_unreached"), dict):
            continue
        if _state.is_closed(p):
            continue
        u = p["orchestrator_unreached"]
        out.append("- `%s` (%s): could not reach `%s`%s at %s (%s): `python3 -I .kit/kit.py claim %s`, then message its part" % (
            pid, p.get("part") or pid, u.get("to") or "?", (" on " + u["device"]) if u.get("device") else "", u.get("at") or "?",
            u.get("why") or "?", pid))
    return ["", "## Parts that could not reach their orchestrator (claim one to answer it)"] + out if out else []


HANDOVER_FROM = os.path.join(".kit", "run", "handover-from.json")
# CL93: the hand-over record also goes on the board (`_orchestrator.handover_from`): on the web the successor is a new
# session in a new container, where .kit/run/handover-from.json never arrives; the board does (handover.py syncs it to
# git last, the successor's container seeds from it). Orchestrator 5's parts kept reporting to it for that reason.
HANDOVER_KEY = "handover_from"
# signal: the successor's first resume runs within minutes of the hand-over (its prompt is that one command); a record
# still untaken after two days names an orchestrator long gone, whose parts are claimed by hand (`kit.py claim`)
HANDOVER_MAX_H = 48


def handover_mark(name="", url=None, token=None):
    """`kit.py handover-mark`, run by handover.py before its last board sync (CL93): this orchestrator is leaving; its
    address goes on `_orchestrator` so the successor's resume, on any machine of the same device, inherits its parts."""
    me = orchestrator_here()
    if not me:
        return {"ok": False, "error": "no session id here (kit.py whoami prints none): nothing to hand over"}
    rec = {"from": me["orchestrator"], "device": me["orchestrator_device"], "name": name or me["orchestrator_name"],
           "at": _steps._now_z()}
    r = _owner_write("_orchestrator", {HANDOVER_KEY: rec, "updated_at": rec["at"]}, url=url, token=token, narrow=True)
    r["record"] = rec
    return r


def _handover_records(posts):
    """The hand-overs to inherit from: this container's file (a CLI successor on the same computer) and the board's
    record (any successor, the web's included). [(record, where)]; a record older than HANDOVER_MAX_H is ignored."""
    out = []
    path = os.path.join(K("ROOT"), HANDOVER_FROM)
    if os.path.isfile(path):
        try:
            with open(path, encoding="utf-8") as fh:
                h = json.load(fh)
            if isinstance(h, dict):
                out.append((h, "file"))
        except (OSError, ValueError):
            pass
    o = (posts or {}).get("_orchestrator") if isinstance(posts, dict) else None
    h = o.get(HANDOVER_KEY) if isinstance(o, dict) else None
    if isinstance(h, dict) and h.get("from"):
        try:
            age = (datetime.now(timezone.utc) - datetime.strptime(
                str(h.get("at")), "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)).total_seconds() / 3600
        except ValueError:
            age = 0
        if age <= HANDOVER_MAX_H and not any(str(x.get("from")) == str(h["from"]) for x, _ in out):
            out.append((h, "board"))
        elif age > HANDOVER_MAX_H:
            out.append((dict(h, stale=True), "board"))
    return out


def _owes_move(p, old, dev):
    """CL93: what of a post moves from the outgoing orchestrator: its owner while the step is not finished, its review
    owner while no verdict is written. A finished step keeps who ran it."""
    f = {}
    if (str(p.get("orchestrator") or "") == old and str(p.get("orchestrator_device") or "") == dev
            and _state.post_state(p) not in ("done", "closed")):
        f["owner"] = True
    if (str(p.get("review_orchestrator") or "") == old and str(p.get("review_orchestrator_device") or "") == dev
            and not p.get("review")):
        f["review"] = True
    return f


def inherit_lines(posts, url=None, token=None):
    """A successor orchestrator on the same device, after a hand-over (handover.py wrote who it replaces, in this
    container and on the board), inherits every running part its predecessor owned there (CL49, CL93): their posts get
    its address, and resume prints the one message each part gets, once (`owner_told` on the post). Another device's
    parts are never taken."""
    recs = _handover_records(posts)
    if not recs:
        return []
    me = orchestrator_here()
    if not me:
        return []
    out = []
    for h, where in recs:
        old, dev = str(h.get("from") or ""), str(h.get("device") or "")
        if not old or old == me["orchestrator"]:
            continue
        if h.get("stale"):
            out += ["", "## Hand-over", "- the board's hand-over record from `%s` is older than %dh (%s): nothing inherited; "
                    "a part still naming it: `kit.py claim <post>`" % (old, HANDOVER_MAX_H, h.get("at"))]
            continue
        if dev != me["orchestrator_device"]:
            out += ["", "## Hand-over", "- %s names a predecessor on device `%s`, not this one (`%s`): nothing inherited" % (
                HANDOVER_FROM if where == "file" else "_orchestrator." + HANDOVER_KEY, dev, me["orchestrator_device"])]
            continue
        took, failed, tell = [], [], []
        for pid, p in sorted((posts or {}).items()):
            if pid.startswith("_") or not isinstance(p, dict) or p.get("_board") or p.get("removed"):
                continue
            m = _owes_move(p, old, dev)
            if not m:
                continue
            f = {}
            if m.get("owner"):
                f.update(me)
            if m.get("review"):
                f.update(review_orchestrator=me["orchestrator"], review_orchestrator_name=me["orchestrator_name"],
                         review_orchestrator_device=me["orchestrator_device"])
            now = _steps._now_z()
            r = _owner_write(pid, dict(f, inherited_from=old, inherited_at=now, owner_told=me["orchestrator"], updated_at=now),
                             url=url, token=token, drop=("orchestrator_unreached",), narrow=True)
            (took if r.get("ok") else failed).append(pid)
            sid = str(p.get("session_id") or "")
            if r.get("ok") and sid and not sid.startswith("pending") and str(p.get("owner_told") or "") != me["orchestrator"]:
                tell.append("- `%s`: send_message to `%s`: \"Orchestrator %s handed over: report to %s from now on (`kit.py "
                            "resume --role part` names it).\"" % (pid, sid, old, me["orchestrator"]))
        if not failed:
            if where == "file":
                try:
                    os.remove(os.path.join(K("ROOT"), HANDOVER_FROM))
                except OSError:
                    pass
            # consumed: a second resume (or another session) finds no record; who took it stays on the board
            _owner_write("_orchestrator", {"handover_taken": dict(h, by=me["orchestrator"], taken_at=_steps._now_z())},
                         url=url, token=token, drop=(HANDOVER_KEY,), narrow=True)
        out += ["", "## Hand-over: the parts your predecessor owned here are yours",
                "- from `%s` on `%s`: %s%s" % (old, dev, ", ".join("`%s`" % x for x in took) or "none open",
                                              ("; NOT written (run resume again): " + ", ".join(failed)) if failed else "")]
        if tell:
            out += ["- Tell each of them once, one line each (CL93; the post records it, a second resume does not repeat it):"] + tell
    return out




# H2 piece 7 (the owner, 2026-12-10/11): a running part whose post is behind its branch gets one reminder from the
# hand-over check, recorded on its post (`reminded`), so a second hand-over sends none until the post changes.
# signal: the 30 minutes the orchestrator's save-point rule already gives a running part to update its post
STALE_SLACK_S = 30 * 60
REMIND_TEXT = "Your post is behind your branch: update it (kit.py sub / form)"


def _post_epoch(p):
    """When a post last said where its part is: the newest of its checkpoint, heartbeat and update times."""
    ck = p.get("checkpoint") if isinstance(p.get("checkpoint"), dict) else {}
    got = [_state._epoch(x) for x in (ck.get("at"), p.get("heartbeat"), p.get("updated_at"))]
    got = [x for x in got if x]
    return max(got) if got else 0


def stale_parts(posts, alive=None, tip_epoch=None, slack=STALE_SLACK_S):
    """[{post, session, branch, behind_s, due}] of running parts whose branch's last commit is newer than their post by
    more than `slack`; `due`: no reminder recorded since the post last changed. `alive`: the running sessions' ids and
    names (None: not known, every running post counts); tip_epoch(branch) -> epoch or None (default: origin's tip)."""
    def tip(br):
        r = _common.git("log", "-1", "--format=%ct", "origin/%s" % br, cwd=K("ROOT"),
                        timeout=30)   # signal: a local git read; git's exit decides, 30 s only stops a hang
        return int(r.stdout.strip()) if r.returncode == 0 and r.stdout.strip().isdigit() else None
    tip_epoch = tip_epoch or tip
    out = []
    for pid, p in sorted((posts or {}).items()):
        if not isinstance(p, dict) or pid.startswith("_") or p.get("removed"):
            continue
        if _state.parse_status(p).kind != _state.Status.IN_PROGRESS:
            continue
        sid, br = str(p.get("session_id") or ""), _steps.step_branch(p)
        if not (sid and br) or (alive is not None and sid not in alive and str(p.get("session_name") or "") not in alive):
            continue
        t, at = tip_epoch(br), _post_epoch(p)
        if not t or t - at <= slack:
            continue
        rem = p.get("reminded") if isinstance(p.get("reminded"), dict) else {}
        out.append({"post": pid, "session": str(p.get("session_name") or sid), "branch": br, "behind_s": t - at,
                    "due": rem.get("post_at") != at})
    return out


def remind_stale(posts, alive=None, tip_epoch=None, write=None):
    """`kit.py stale-parts --remind`: for each stale part not yet reminded, the line to send it, and its post marked
    `reminded` {at, post_at, gap} so the next hand-over sends nothing until the post changes. -> [line]."""
    write = write or (lambda pid, fields: _owner_write(pid, fields, narrow=True))
    lines = []
    for s in stale_parts(posts, alive=alive, tip_epoch=tip_epoch):
        if not s["due"]:
            continue
        gap = "branch %s is %d min newer than the post" % (s["branch"], s["behind_s"] // 60)
        r = write(s["post"], {"reminded": {"at": _steps._now_z(), "post_at": _post_epoch(posts[s["post"]]), "gap": gap}})
        if isinstance(r, dict) and r.get("ok") is False:
            lines.append("stale part %s: its reminder was not recorded: %s" % (s["post"], r.get("error")))
            continue
        lines.append("stale part %s (%s): send %s once: \"%s\"" % (s["post"], gap, s["session"], REMIND_TEXT))
    return lines
