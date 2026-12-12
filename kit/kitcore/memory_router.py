"""kitcore.memory_router: one lookup answers where a thing is saved (`kit.py where "<the thing>"`, CT1).

The memory skill's table "What lives where" said it in prose, and sessions still saved a rule in a post or a step's state
in memory. Here it is one ordered list of questions, the first yes wins: a rule that holds for every future session and
has a check goes to the ledger; about the owner, to his preferences; where a step stands, to its post; and so on. The
skill's table is checked against this list (tests/test_ct1_carte_traces.py), so the two never drift.

RG1 (the owner, 2026-12-11: sessions put his designs for a job in the ledger three times; "narrow or global fix?"): every
save goes through `pick`, the same questions answered by what the caller states and the board holds, never by its words
(NR1). `kit.py where "<the thing>" --save` writes to the store it picks; `ledger observe|decide` and `ask` ask it first
and, when it picks another store, write there and say so in one line (D8). `--rule "<why>"` (where: `--force`) keeps
the caller's own store.
"""
import argparse
import os
import re
from datetime import datetime, timezone

# (id, the question, where it is saved, the command that saves it, the words that say it)
ROUTES = (
    # the owner, 2026-12-11: "logs workflow, url, sources, basically anything and everything that an agent would need from
    # the outside of git to reproduce the workflow ... like for my friend that builds Power BI apps": asked first
    ("outside", "Does it reach outside git: a URL, a connector, an app (Power BI), an account, a tool, a manual step?",
     "the workflow (<memory dir>/workflow.md), with its check",
     "kit.py carte add --id <id> --kind external-service --check '{\"exists\": ...}' (a manual step: --check "
     "'{\"probe\": \"<what to open and see>\"}')",
     "url urls http https link site connector app apps power bi dashboard account login manual browser runner tool tools "
     "device machine limit quota install service api outside source sources"),
    # the owner, 2026-12-11: "You've put in rule ledger what belongs in post context... not the first time" (R35 the
    # first, 2026-12-10): his idea or design for one job is that job's context, asked before the ledger's question
    ("context", "Is it the owner's idea, design or context for a job (what to build or how)?",
     "a context comment on that job's post",
     "kit.py where \"<his words>\" --save --post <post> (writes \"Context from the owner (chat, <date>), for this job's "
     "intent, not a rule: <his words>\" on it)",
     "idea ideas design designs context job jobs build built feature features intent layout look approach how plan "
     "screen page mockup"),
    ("rule", "Does it hold for every future session, with a check?", "the ledger (<memory dir>/ledger/, one file per entry)",
     "kit.py where \"<it>\" --save --check <test|hook|code|refusal> (or ledger observe|decide, which ask the same), "
     "or kit.py lesson add <id> ... --check <check>",
     "rule always never every session lesson mistake must check enforce guard decision principle"),
    ("preference", "Is it about the owner: how he wants things?", "his preferences (<memory dir>/preferences.md)",
     "kit.py where \"<how he wants it>\" --save --owner (a \"- \" line in <memory dir>/preferences.md; commit it)",
     "prefers preference likes wants taste style owner"),
    ("step", "Is it where a step stands, its result or what is next?", "its board post",
     "kit.py sub <post> <piece> --status ...; kit.py form <post>; kit.py checkpoint <post>",
     "status progress done result next piece step stands handoff verdict"),
    ("question", "Does it wait on the owner?", "a question post (with its default)",
     "kit.py where \"<it>\" --save --option A --option B --default A --deadline D (or kit.py ask)", "question ask decide choose approve waits wait answer"),
    ("issue", "Is it a defect found and not fixed now?", "a board post, kind issue, status open",
     "kit.py where \"<it>\" --save --defect (a post, kind issue, status open; then \"closed (<commit>)\")", "bug defect broken issue fails failing error found fix fixed"),
    ("chat", "Is it a decision the owner gave in chat?", "a comment on the post it concerns (or _orchestrator)",
     "board_cli.py reply / a comment with his words and the date", "said told chat decided message comment"),
    ("timer", "Is it one of the orchestrator's open timers?", "<memory dir>/state/orchestrator.md",
     "a line in <memory dir>/state/orchestrator.md", "timer wake remind later schedule cron"),
    ("code", "Is it something sessions run or build from: code, the kit, a prompt, a report?", "git (a commit, pushed)",
     "git commit and push (docs/prompts/ for prompts, docs/ for reports)", "code script prompt report doc file test commit"),
)


def _words(text):
    return set(re.findall(r"[a-z]+", (text or "").lower()))


def where(text):
    """The route for a thing described in words: the first route (in order) with the most of its words in the text;
    None when no word matches (then the questions are asked in order)."""
    got = _words(text)
    best, score = None, 0
    for r in ROUTES:
        n = len(got & set(r[4].split()))
        if n > score:
            best, score = r, n
    return best


def render(route=None):
    """The answer: one route, or the questions in order when none matched."""
    if route:
        rid, q, place, how, _ = route
        return "saved in: %s\nhow: %s\n(%s: %s)" % (place, how, rid, q)
    out = ["Ask in order; the first yes says where it is saved:"]
    out += ["%d. %s -> %s (%s)" % (i + 1, q, place, how) for i, (_, q, place, how, _) in enumerate(ROUTES)]
    return "\n".join(out)


# ---------------------------------------------------------------- RG1: the questions answered by structure, and the writes
SAVES = ("context", "rule", "preference", "question", "issue")     # the stores `where --save` writes itself


def _steps():
    from kitcore import steps
    return steps


def open_job(pid, posts):
    """A job's post, open: on the board, not a question, an issue or a board document (`_...`), not closed."""
    from kitcore import state
    p = posts.get(pid) if pid else None
    return isinstance(p, dict) and not str(pid).startswith("_") and p.get("kind") not in ("question", "issue") \
        and not state.is_closed(p)


def _flat(text):
    return " ".join(str(text or "").lower().split())


def job_of(topic, posts, comments):
    """The one open job whose own task, or a comment on its post, holds `topic` as given (one phrase, any case, as
    `kit.py find` matches); "" for none or for several (then nothing is guessed)."""
    t = _flat(topic)
    if not t:
        return ""
    hits = {pid for pid, p in posts.items() if open_job(pid, posts) and t in _flat(p.get("task"))}
    hits |= {c.get("post_id") for c in comments.values() if isinstance(c, dict) and open_job(c.get("post_id"), posts)
             and t in _flat(c.get("text"))}
    return next(iter(hits)) if len(hits) == 1 else ""


def pick(own, post="", check="", topic="", options=(), defect=False, owner=False, force="", db_path=None):
    """(store, post): the router's questions answered by what the caller states, in ROUTES' order where they meet. A check
    makes it a rule (the ledger); choices for him, a question; an open job's post (named, or the one whose task or
    comments hold the topic), that job's context; a defect, an issue; about him, his preferences; else `own`, the
    caller's store. `force` (the caller's why) keeps `own`."""
    if force:
        return own, post
    if check:
        return "rule", post
    if options:
        return "question", post
    if post or topic:
        st = _steps()
        posts = st._all_posts(db_path) or {}
        if open_job(post, posts):
            return "context", post
        job = "" if post else job_of(topic, posts, st._all_comments(db_path) or {})
        if job:
            return "context", job
    if defect:
        return "issue", post
    if owner:
        return "preference", post
    return own, post


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _slug(text, n=40):
    return re.sub(r"[^a-z0-9]+", "-", str(text or "").lower()).strip("-")[:n] or "x"


def save_context(post, words, db_path=None):
    """The owner's words as a context comment on his job's post. Returns (ok, comment id)."""
    now = _now()
    cid = "context-%s-%s" % (_slug(post, 30), re.sub(r"[^0-9]", "", now)[2:])
    text = "Context from the owner (chat, %s), for this job's intent, not a rule: %s" % (now[:10], words)
    doc = {"post_id": post, "from": "orchestrator", "kind": "context", "text": text, "created_at": now}
    ok = _steps()._board_write("set", "comments", cid, doc)
    if ok and not db_path:
        _SAVED[cid] = doc                                # LC1: context_line sends it to the Artifact
    return bool(ok), cid


_SAVED = {}


def online_write(coll, did, doc):
    """LC1 (the owner, 2026-12-12, D8): on an Artifact board a save is not done until it is on the Artifact: the one
    create that puts this new document there, to make in the same turn ('' : no Artifact board, or no document saved
    here: the local board is the board). The local copy alone is never reported as saved online."""
    from kitcore import artifact, board_git, board_store
    if not doc or not board_git.artifact_here():
        return ""
    try:
        f = os.path.join(board_git._art_dir(), "out", coll, did + ".json")
        os.makedirs(os.path.dirname(f), exist_ok=True)
        artifact._config_sync.write_doc(f, doc)
        sent = artifact._sent_path(coll, did)                # artifact post never sends it a second time
        os.makedirs(os.path.dirname(sent), exist_ok=True)
        artifact._config_sync.write_doc(sent, doc)
        call = {"action": "set", "url": board_git.artifact_url(), "collection": board_git._art_prefix() + coll,
                "doc_id": did, "file_path": f}
        return ". Only in the local copy until you make this one call, now: %s" % board_store.printed(call)
    except Exception as e:  # noqa: BLE001 - said, never a quiet local-only save
        return ". NOT on the Artifact yet (%s): `python3 -I .kit/kit.py artifact post %s`" % (e, did)


RULE_TAIL = "a rule for every session, with its check: --rule \"<why>\" --enforced-by <check>"


def context_line(post, cid, tail=RULE_TAIL):
    """The one line a save diverted to a job's post prints: where it went, and how to force the other store."""
    line = "saved as context on post %s (comment %s), the owner's design for that job, not the ledger; %s" % (post, cid, tail)
    online = online_write("comments", cid, _SAVED.pop(cid, None))
    return line + online if online else line


def save(store, text, a, post="", mdir=None):
    """`where --save`: write `text` to `store`. Returns (rc, the one line that says where it went)."""
    words = str(getattr(a, "quote", "") or text)
    if store == "context":
        ok, cid = save_context(post, words, db_path=getattr(a, "db", None))
        return (0, context_line(post, cid, "a rule for every session: --check <check>, or --as rule --force \"<why>\"")) if ok else \
            (1, "NOT saved: the board did not take the context comment on %s (is the board server running?)" % post)
    if store == "question":
        from kitcore import board_facts
        r = board_facts.ask(text, getattr(a, "quote", "") or "", a.option, a.default, a.deadline, a.needs, post,
                            db_path=getattr(a, "db", None))
        return (1, "NOT saved: %s" % r["error"]) if r.get("error") else (0, "saved as question post %s" % r["post"])
    if store == "issue":
        pid = "issue-" + _slug(text, 48)
        doc = {"title": text[:160], "kind": "issue", "column": "todo", "status": "open", "from": "orchestrator",
               "body": words + ("\n\nAbout `%s`." % post if post else ""), "created_at": _now()}
        ok = _steps()._board_write("set", "posts", pid, doc)
        return (0, "saved as issue post %s" % pid) if ok else (1, "NOT saved: the board did not take issue post %s" % pid)
    from kitcore import artifact, memory
    mdir = mdir or artifact._resolve_memory_dir()
    if store == "preference":
        path = os.path.join(mdir, "preferences.md")
        os.makedirs(mdir, exist_ok=True)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write("- %s\n" % " ".join(str(text).split()))
        return 0, "saved in %s (a preference line; commit it)" % path
    led = memory._load_ledger_mod()
    ns = dict(quote=getattr(a, "quote", ""), source=getattr(a, "source", "") or "", scope="project", theme="",
              enforced_by=getattr(a, "check", ""), because="", rejected="", replaces="", refines="",
              topic=getattr(a, "topic", ""), post="", db=getattr(a, "db", None))
    r = memory.observe_rule(led, mdir, text, "rule", argparse.Namespace(**ns))
    if r.get("error"):
        return 1, r["error"]
    return 0, "saved in the ledger as %s%s" % (r["entry"]["id"], "" if ns["enforced_by"] else " (open: no check yet)")


def where_cmd(a):
    """`kit.py where ["<the thing>"]`: where it is saved; without words, every question in order. Exit 1: no route.
    With --save, `pick` decides from the flags and the board, and the thing is written there."""
    text = " ".join(getattr(a, "words", None) or [])
    if getattr(a, "save", False) and text.strip():
        store, post = pick(a.as_store, post=a.post, check=a.check, topic=a.topic, options=a.option, defect=a.defect,
                           owner=a.owner, force=a.force, db_path=a.db)
        if store not in SAVES:
            print("NOT saved: nothing says where. Say it with a flag: --post <open job> (its context), --check <check> "
                  "(the ledger), --owner (his preferences), --option ... (a question), --defect (an issue), or --as "
                  "<store>.\n" + render())
            return 1
        rc, line = save(store, text, a, post=post)
        print(line)
        return rc
    if not text.strip():
        print(render())
        return 0
    r = where(text)
    print(render(r) if r else "no route matched those words.\n" + render())
    return 0 if r else 1
