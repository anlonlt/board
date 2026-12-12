"""kitcore.loop_guard (LG4): the circuit loop guard: a breaker on done, land and step complete, a hop cap and a debounce on messages between sessions, a cooldown on relaunching a post.

The owner, chat 2026-12-12: "Implement the file lease and the circuit loop guard." The model is agent-hub's
src/auto-wake.mjs: max_hops 6 reset by a human message, a 5 s cold-wake cooldown per agent, a circuit breaker after 3
consecutive failed or empty wakes, debounce of bursts. Our loops: a Done to the orchestrator, done or step complete
refused, the part told, Done again (DS1 and RS1 ran 3 rounds each, each a full land); sessions messaging each other; a
part rewriting its post.

  Breaker: done, land and step complete each record their outcome against the post's (branch head, trunk head). After
      BREAKER_AT refusals in a row on one pair of heads, land and step complete refuse at once (no merge, no suite),
      naming the loop and what closes it: a new commit on the step's branch, the trunk moving, or done passing. done
      itself is never refused (LG3: a part iterating on done is never stopped). The opening is said once on the post
      (R21: nothing stops a session or needs the owner).
  Hop cap: the messages one session sends another about one post, with no owner word (typed in the session or a
      comment under the post) and no new commit since: the HOP_CAP + 1st is refused, naming the loop. Debounce: the same
      text to the same session inside DEBOUNCE_S is refused as a duplicate.
  Cooldown: a post launched again inside COOLDOWN_S is refused; HOP_CAP launches of one post on one head too.

Where every session sees it: rows in git's common folder (every worktree of a clone), and each breaker row also as a
new ref on origin, refs/kit/loops/<post>/<row> (its name holds the row: only plain pushes of new refs, which a web
session's git proxy lets through, the way land claims go: kitcore/land_claims.py). Standard library only: the guard
hook loads this file by its path.
"""
import hashlib
import json
import os
import re
import sys
import time

# measured: agent-hub src/auto-wake.mjs (the owner's model, chat 2026-12-12): max_hops 6, reset by a human message
HOP_CAP = 6
# measured: agent-hub src/auto-wake.mjs: the circuit opens after 3 consecutive failed or empty wakes; tonight's board
# loops (DS1, RS1) each ran 3 full land rounds before anyone stopped them
BREAKER_AT = 3
# measured: agent-hub src/auto-wake.mjs: a 5 s cold-wake cooldown per agent (one relaunch of a post, the same session)
COOLDOWN_S = 5
# signal: a message equal to the one sent this minute to the same session adds nothing; the text's hash decides, the
# 60 s only bounds how long a repeat counts as the same burst (auto-wake debounces bursts; its own window is not read here)
DEBOUNCE_S = 60
# signal: git's own exit decides; these only stop a git hung on the network (as land_claims' 60 s) or on a local
# query (no network: a sound repo answers at once)
NET_S = 30
# signal: a local git read answers at once; the number only stops one that hangs
LOCAL_S = 10
REF = "refs/kit/loops/"
CMDS = ("done", "land", "complete")
POST_RX = re.compile(r"\bpost\s+`?([a-z0-9][a-z0-9-]{2,})`?", re.I)


# LG4's refusals, by part: what a test compares (D21: its own facts, never a copy of the sentence)
BREAKER = "LOOP (breaker open, LG4)"
HOP = "LOOP (hop cap, LG4)"
REFUSED_N = "refused %d times in a row"
CLOSES = "It closes by itself on a new commit on the step's branch"
MESSAGES_N = "%d messages"
LAUNCHED_N = "launched %d times"

def _git(root, *a, timeout=NET_S):
    """One git call; None when git cannot run."""
    try:
        from kitcore import common
        return common.git(*a, cwd=root or ".", timeout=timeout)
    except Exception:  # noqa: BLE001 - a git that cannot run reads as nothing recorded, never a refusal
        return None


def off():
    """Off where asked (KIT_LOOP_GUARD=off), and under the test runner unless a test turns it on (KIT_LOOP_GUARD=1):
    other suites run done and land on one post many times in this clone, and a test never writes the real store (CL48)."""
    v = os.environ.get("KIT_LOOP_GUARD", "")
    if v == "off":
        return True
    if v:
        return False
    return "unittest" in sys.modules or "pytest" in sys.modules or bool(os.environ.get("KIT_TESTS_LOG"))


def safe(post):
    return re.sub(r"[^a-z0-9-]+", "-", str(post or "").lower()).strip("-")[:80] or "none"


def store_dir(root):
    """git's common folder of `root` (every worktree of the clone shares it), else root/.kit/run."""
    r = _git(root, "rev-parse", "--git-common-dir", timeout=LOCAL_S)
    d = (r.stdout.strip() if r is not None and r.returncode == 0 else "") or os.path.join(".kit", "run")
    return os.path.join(os.path.normpath(os.path.join(root or ".", d)), "kit-loops")


def _path(root, name):
    return os.path.join(store_dir(root), safe(name) + ".jsonl")


def _rows(root, name):
    out = []
    try:
        with open(_path(root, name), encoding="utf-8") as fh:
            for ln in fh:
                try:
                    out.append(json.loads(ln))
                except ValueError:
                    continue
    except OSError:
        pass
    return out


def _append(root, name, row):
    p = _path(root, name)
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(row, sort_keys=True) + "\n")
    except OSError:
        pass


def _has_origin(root):
    r = _git(root, "remote", timeout=LOCAL_S)
    return r is not None and "origin" in r.stdout.split()


def _sha(root, ref):
    r = _git(root, "rev-parse", "-q", "--verify", ref + "^{commit}", timeout=LOCAL_S)
    return r.stdout.strip() if r is not None and r.returncode == 0 else ""


def heads(root, branch, trunk="main"):
    """(branch head, trunk head): the branch as checked out when it is this checkout's, else as fetched, else local."""
    cur = _git(root, "symbolic-ref", "--short", "-q", "HEAD", timeout=LOCAL_S)
    here = cur is not None and cur.stdout.strip() == branch and branch
    bh = _sha(root, "HEAD") if here else (_sha(root, "refs/remotes/origin/" + branch) or _sha(root, "refs/heads/" + branch)) if branch else ""
    th = _sha(root, "refs/remotes/origin/" + trunk) or _sha(root, "refs/heads/" + trunk)
    return bh, th


# ---------------------------------------------------------------- the breaker
def _ref_row(name):
    """A row from its ref's name: <ms>-<cmd>-<r|p>-<head12>-<trunk12>."""
    m = re.match(r"^(\d+)-(\w+)-([rp])-([0-9a-f]{0,12})-([0-9a-f]{0,12})$", name)
    if not m:
        return None
    return {"at": int(m.group(1)) / 1000.0, "cmd": m.group(2), "ok": m.group(3) == "p", "head": m.group(4),
            "trunk": m.group(5), "id": name}


def _remote_rows(root, post):
    """The post's rows other clones pushed (one listing of refs on origin; nothing when there is no origin)."""
    if not _has_origin(root):
        return []
    r = _git(root, "ls-remote", "origin", REF + safe(post) + "/*")
    if r is None or r.returncode != 0:
        return []
    out = []
    for ln in r.stdout.splitlines():
        parts = ln.split("\t")
        if len(parts) == 2 and parts[1].startswith(REF + safe(post) + "/"):
            row = _ref_row(parts[1].rsplit("/", 1)[1])
            if row:
                out.append(row)
    return out


def _key(head, trunk):
    return (str(head or "")[:12], str(trunk or "")[:12])


def state(root, post, head, trunk, remote=True):
    """{"open", "refusals", "last": the last refusal's row}: refusals in a row on these heads since the last pass."""
    rows = {}
    for row in _rows(root, post) + (_remote_rows(root, post) if remote else []):
        rows[row.get("id") or json.dumps(row, sort_keys=True)] = row
    run, last = 0, None
    k = _key(head, trunk)
    for row in sorted(rows.values(), key=lambda x: float(x.get("at") or 0)):
        if row.get("ok"):
            run, last = 0, None
        elif _key(row.get("head"), row.get("trunk")) == k:
            run, last = run + 1, row
    return {"open": run >= BREAKER_AT, "refusals": run, "last": last, "head": k[0], "trunk": k[1]}


def record(root, post, cmd, ok, head, trunk, why="", now=None, push=True):
    """done, land or step complete ended (`ok`) on these heads: one row here and one ref on origin. Returns the state
    after it, with `opened` True on the refusal that opened the breaker (said once on the post by the caller)."""
    if off() or not post or cmd not in CMDS:
        return None
    t = float(now if now is not None else time.time())
    k = _key(head, trunk)
    rid = "%d-%s-%s-%s-%s" % (int(t * 1000), cmd, "p" if ok else "r", k[0], k[1])
    before = state(root, post, head, trunk, remote=False)
    _append(root, post, {"at": t, "cmd": cmd, "ok": bool(ok), "head": k[0], "trunk": k[1], "id": rid,
                         "why": re.sub(r"\s+", " ", str(why or ""))[:200]})
    if push and _has_origin(root):
        c = _git(root, "-c", "user.name=kit", "-c", "user.email=kit@board", "-c", "commit.gpgsign=false", "commit-tree", "4b825dc642cb6eb9a060e54bf8d69288fbee4904", "-m",
                 json.dumps({"post": post, "cmd": cmd, "ok": bool(ok), "why": str(why or "")[:200]}), timeout=LOCAL_S)
        if c is not None and c.returncode == 0 and c.stdout.strip():
            _git(root, "push", "-q", "origin", "%s:%s%s/%s" % (c.stdout.strip(), REF, safe(post), rid))
    after = state(root, post, head, trunk, remote=False)
    after["opened"] = after["open"] and not before["open"]
    return after


def refusal(root, post, head, trunk, cmd):
    """The breaker's refusal for land or step complete, or None. Never for done (LG3)."""
    if off() or not post or cmd == "done":
        return None
    st = state(root, post, head, trunk)
    if not st["open"]:
        return None
    last = st["last"] or {}
    return ((BREAKER + ": %s " + REFUSED_N + " on branch head %s and trunk %s (last: %s %s); %s "
             "refuses at once, nothing merged and no suite run. " + CLOSES + ", the trunk moving, or `kit.py done %s` passing") % (
                post, st["refusals"], st["head"][:9] or "?", st["trunk"][:9] or "?", last.get("cmd") or "?",
                ("(%s)" % last["why"][:120]) if last.get("why") else "", "step complete" if cmd == "complete" else cmd, post))


def opened_note(post, st, cmd):
    """The one line the post carries when the breaker opens (R21: said once, nothing to do for the owner)."""
    return {"open": True, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "head": st["head"], "trunk": st["trunk"],
            "refusals": st["refusals"], "cmd": cmd,
            "text": "Loop breaker open: %d refusals in a row on one head; land and step complete refuse at once until "
                    "a new commit, a moved trunk or a passing done" % st["refusals"]}


# ---------------------------------------------------------------- the hop cap, the debounce, the cooldown
def post_of(text):
    m = POST_RX.search(str(text or ""))
    return m.group(1).lower() if m else ""


def owner_comment_at(root, post):
    """The newest comment of the owner under `post` in this clone's board copies (the Artifact's local copy, the git
    mirror): '' when none is here."""
    import glob
    root = os.path.abspath(root or ".")
    pats = [os.path.join(root, ".kit", "run", "artifact", "base", "comments", "*.json"),
            os.path.join(root, ".kit", "run", "artifact", "in", "repos", "*", "comments", "*.json"),
            os.path.join(os.path.dirname(root), "*-board-mirror", "board", "comments", "*.json"),
            os.path.join(root, ".kit", "run", "loops-comments", "*.json")]
    best = ""
    for pat in pats:
        for f in glob.glob(pat):
            try:
                with open(f, encoding="utf-8") as fh:
                    c = json.load(fh)
            except (OSError, ValueError):
                continue
            if isinstance(c, dict) and c.get("from") == "owner" and str(c.get("post_id") or "") == post and not c.get("like"):
                best = max(best, str(c.get("created_at") or ""))
    return best


def step_head(root, post):
    """This checkout's HEAD and the step's branch as fetched (its branch read from this clone's board copies): either
    moving is a new commit for the hop count."""
    import glob
    root = os.path.abspath(root or ".")
    br = ""
    for f in [os.path.join(root, ".kit", "run", "artifact", "base", "posts", post + ".json")] + glob.glob(
            os.path.join(os.path.dirname(root), "*-board-mirror", "board", "posts", post + ".json")):
        try:
            with open(f, encoding="utf-8") as fh:
                br = str((json.load(fh) or {}).get("branch") or "")
        except (OSError, ValueError, AttributeError):
            continue
        if br:
            break
    bh = (_sha(root, "refs/remotes/origin/" + br) or _sha(root, "refs/heads/" + br)) if br else ""
    return "%s+%s" % (_sha(root, "HEAD")[:12], bh[:12])


def _iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def hop_refusal(root, sender, receiver, text, head="", owner_n=0, owner_at=None, now=None, record_it=True):
    """A message from `sender` to `receiver` (its post read from the text): the refusal, or None (then recorded).
    Hops count since the owner's last word (`owner_n` messages he typed in the sending session; `owner_at` his newest
    comment under the post) and on `head` (the step's branch head): either moving resets the count."""
    if off() or not receiver:
        return None
    t = float(now if now is not None else time.time())
    post = post_of(text)
    oat = owner_at if owner_at is not None else (owner_comment_at(root, post) if post else "")
    h = hashlib.sha1(re.sub(r"\s+", " ", str(text or "")).strip().encode("utf-8")).hexdigest()[:12]
    mine = [r for r in _rows(root, "_hops") if r.get("from") == sender and r.get("to") == receiver and r.get("post") == post]
    live = [r for r in mine if int(r.get("owner_n") or 0) == int(owner_n or 0) and str(r.get("head") or "") == str(head or "")
            and (not oat or _iso(float(r.get("at") or 0)) > oat)]
    dup = [r for r in live if r.get("hash") == h and t - float(r.get("at") or 0) < DEBOUNCE_S]
    if dup:
        return ("LOOP (debounce, LG4): the same message to %s %d s ago: it is sent once; the post holds the rest" % (
            receiver, int(t - float(dup[-1]["at"]))))
    if len(live) >= HOP_CAP:
        return ((HOP + ": " + MESSAGES_N + " from this session to %s%s with no word of the owner and no new commit "
                 "since: this one is not sent. It resets when the owner comments under the post or types here, or a new "
                 "commit lands on the step's branch; write what is stuck under the post instead") % (
                    len(live), receiver, (" about post %s" % post) if post else ""))
    if record_it:
        _append(root, "_hops", {"at": t, "from": sender, "to": receiver, "post": post, "head": head,
                                "owner_n": int(owner_n or 0), "hash": h})
    return None


def launch_refusal(root, post, head="", now=None, record_it=True):
    """A launch of `post`: refused inside COOLDOWN_S of the last one, or after HOP_CAP launches on one head; else None
    (then recorded)."""
    if off() or not post:
        return None
    t = float(now if now is not None else time.time())
    rows = [r for r in _rows(root, "_launches") if r.get("post") == post]
    if rows and t - float(rows[-1].get("at") or 0) < COOLDOWN_S:
        return ("LOOP (cooldown, LG4): %s was launched %.0f s ago (cooldown %d s): one launch is enough; if it did not "
                "start, wait and launch it once more" % (post, t - float(rows[-1]["at"]), COOLDOWN_S))
    same = [r for r in rows if str(r.get("head") or "") == str(head or "")]
    if head and len(same) >= HOP_CAP:
        return ((HOP + ": %s " + LAUNCHED_N + " on branch head %s with nothing new: not launched again; the "
                 "orchestrator decides under its post (`kit.py loop %s`)") % (post, len(same), str(head)[:9], post))
    if record_it:
        _append(root, "_launches", {"at": t, "post": post, "head": head})
    return None
