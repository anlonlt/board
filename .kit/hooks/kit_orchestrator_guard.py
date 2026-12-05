#!/usr/bin/env python3
"""Claude Code PreToolUse (ArtifactData, create_session): every session works the board through the kit.

Orchestrators 48 to 50 read the board by raw queries, wrote step posts by hand and launched parts with inline prompts,
although the kit scripts all of it for a fraction of the tokens (the owner, 2026-11-23: "we've literally taken the
time to script everything for token efficiency"). What this hook refuses today (SW1: the rules CL91 replaced are gone
from this text; their history is in git):
  - every session, one board rule (CL91, kit_config.read_refusal): a read of posts or comments goes to files
    (`out_dir`), and a `list` or `query` is bounded (a `where` or a `limit`); targeted reads and writes pass (each write
    is pinned to the version its last reply gave). The audit (usage.py) counts by the same rule;
  - every session but the owner (subagents too): a step completed by hand (G2F-CL72, hand_completion): a write to a
    step post carrying status complete/done, the Done lane or `proof`, unless its document is a file the kit wrote
    (.kit/run/artifact/out);
  - the orchestrator's subagents are exempt by design from the read rule (they exist to keep a dump out of its
    context, so they may read raw, CL24); what they write
    under the owner's eyes is gated like anyone's (subagent_verdict: an unknown lane, a completion without proof);
  - the orchestrator's launches (`create_session`): a part starts with `Your prompt is printed by `python3 -I
    .kit/kit.py resume --role part --post <id>`` (CL77; the older `Your prompt is docs/prompts/<id>.md` still passes),
    at most 400 characters, only after `kit.py launch <post>` (its mark .kit/run/launch/<post>.json), from the step's
    repo (CL26); a tagged launch (`orchestrator`, `board-clerk`, `review`) only with the kit's prompt for its tag, and a
    successor orchestrator with its `source_url` (F31). The title is never read for this (CL24).
  - a part (and its subagents): any board write outside its own post (OW1, foreign_write): ArtifactData writes, the
    `board_cli.py` writes, a raw sqlite or HTTP write of the local board, a file written under .kit/board_data; its
    own post, a comment it creates under it and a question post it creates pass, and the refusal names that one write.
The owner's own sessions: KIT_ROLE=owner. Exit 2 with the reason on stderr.
"""
import glob
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kit_config import config, project_dir  # noqa: E402
import kit_config as kc  # noqa: E402

BOARD_COLL = re.compile(r"^(repos/[^/]+/)?(posts|comments)$")
PART_PROMPT = re.compile(r"^Your prompt is (?:docs/prompts/(?P<file>[\w.-]+)\.md\b|printed by `python3 -I \.kit/kit\.py resume "
                         r"--role part --post (?P<post>[\w.-]+)`)")   # CL77: the launch names resume only (old form still read)


def part_of(prompt):
    m = PART_PROMPT.match(prompt)
    return (m.group("file") or m.group("post")) if m else None
# measured: 2026-12-04, the launch prompts in the usage ledger run p50 261, max 300 characters (134 sessions): 400
# lets every real launch line through and refuses a pasted prompt
PROMPT_MAX = 400
PASS_TAGS = ("orchestrator", "board-clerk", "review")
# CL30: what each tag's prompt must be (a tag alone used to let any prompt through)
TAG_PROMPTS = {
    "orchestrator": (re.compile(r"\.kit/(?:claude-cli/|claude/)?(?:orchestrator|takeover)\.md\b"), 1200,
                     "names the kit's guide (.kit/claude-cli/orchestrator.md, .kit/orchestrator.md or takeover.md): "
                     "`python3 -I .kit/handover.py --role orchestrator` prints the call"),
    "board-clerk": (re.compile(r"^Your prompt is \.kit/(?:claude-cli/|claude/)?clerk\.md\b"), PROMPT_MAX,
                    "starts `Your prompt is .kit/claude-cli/clerk.md` (or .kit/clerk.md): `python3 -I .kit/handover.py "
                    "--role clerk` prints the call"),
    "review": (re.compile(r"^Your prompt is (?:\.kit/run|docs/prompts)/[\w.-]+\.md\b"), PROMPT_MAX,
               "starts `Your prompt is .kit/run/<review id>.md`: `python3 -I .kit/kit.py review <post>` writes it and "
               "prints the call"),
}
WRITE_OPS = ("set", "update", "str_replace", "delete")
# fields with no kit command on the Artifact: the clerk's marks on a comment, a new session on _orchestrator
MARK_FIELDS = {"read", "read_at", "seen", "seen_at", "waiting_note", "acked", "acked_at"}
ORCH_FIELDS = {"session_id", "started_by", "started_at"}
# measured: 2026-12-04, a launched part starts p50 1.0, p90 3.9 minutes after its launch (75 posts with launched_at
# and started_at): a launch mark 6 h old has no part still coming
LAUNCH_MAX_AGE_S = 6 * 3600
ORCH_TEXT = re.compile(r"start as the orchestrator|claude-cli/orchestrator\.md|\.kit/orchestrator\.md|"
                       r"you are the [\w-]+ orchestrator|you are the orchestrator", re.I)


def first_prompt(path):
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                try:
                    e = json.loads(line)
                except ValueError:
                    continue
                if e.get("type") == "user" and not e.get("isMeta") and not e.get("isSidechain"):
                    c = (e.get("message") or {}).get("content")
                    if isinstance(c, list):
                        c = " ".join(x.get("text") or "" for x in c if isinstance(x, dict))
                    c = str(c or "")
                    if c and not c.lstrip().startswith("<"):
                        return c[:4000]
    except OSError:
        pass
    return ""


# M12: what in a transcript's new lines can make a session the orchestrator (a takeover mid-session): only then is the
# transcript read again by the one role function
def is_orchestrator(data):
    """M12: THE orchestrator test of every hook (this guard, kit_brief_guard, kit_cards_reminder): kit_pre_compact's
    `session_role` (usage.py `role_of`, the usage row's): the `_orchestrator` post's session_id, a hand-over, a takeover
    mid-session all count, KIT_ROLE when nothing says. Plus HARMONIZE_ROLE and the orchestrator branch prefix. A yes is
    kept for the session; M13: a no is read again by kit_pre_compact's `role_stale` (a takeover's mark in the new lines,
    200 KB of growth, the `_orchestrator` post naming another session), the rule kit_task_train keeps too."""
    data = data or {}
    if os.environ.get("HARMONIZE_ROLE") == "orchestrator":
        return True
    tp = str(data.get("transcript_path") or data.get("transcriptPath") or "")
    env = os.environ.get("KIT_ROLE") or ""
    if not tp or not os.path.isfile(tp):
        if env:
            return env == "orchestrator"
    root = project_dir(data)
    sid = re.sub(r"[^A-Za-z0-9._-]", "_", str(data.get("session_id") or "x"))
    cache = os.path.join(tempfile.gettempdir(), "kit-orch-role-%s.json" % sid)
    try:
        from kit_pre_compact import role_marks, role_stale
    except Exception:  # noqa: BLE001 - without it, read every time
        role_marks = role_stale = None
    try:
        with open(cache, encoding="utf-8") as fh:
            seen = json.load(fh)
    except (OSError, ValueError):
        seen = {}
    seen = seen if isinstance(seen, dict) else {}
    if seen.get("env") == env and seen.get("root") == root:
        if seen.get("role") == "orchestrator":
            return True
        if seen.get("role") == "other" and role_stale:
            stale, marks = role_stale(tp, root, seen.get("marks"))
            if not stale:
                if marks != seen.get("marks"):
                    _write_cache(cache, dict(seen, marks=marks))
                return False
    marks = role_marks(tp, root) if role_marks else {}
    found = False
    prefix = str((config(data).get("kit") or {}).get("orchestrator_branch_prefix") or "")
    if prefix:
        try:
            br = subprocess.run(["git", "-C", root, "rev-parse", "--abbrev-ref", "HEAD"],
                                capture_output=True, text=True, timeout=5).stdout.strip()
            found = br.startswith(prefix)
        except (OSError, subprocess.SubprocessError):
            pass
    if not found:
        first = "orchestrator" if ORCH_TEXT.search(first_prompt(tp)) else None
        try:
            from kit_pre_compact import session_role
            found = session_role(data, root, first) == "orchestrator"
        except Exception:  # noqa: BLE001 - the role function failing falls back to the first prompt, then KIT_ROLE
            found = (env or first) == "orchestrator"
    _write_cache(cache, {"role": "orchestrator" if found else "other", "env": env, "root": root, "marks": marks})
    return found


def _write_cache(path, obj):
    try:
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(obj, fh)
    except OSError:
        pass


def under(path, root, *parts):
    if not path:
        return False
    base = os.path.realpath(os.path.join(root, *parts))
    p = os.path.realpath(path if os.path.isabs(path) else os.path.join(root, path))
    return p == base or p.startswith(base + os.sep)


STEP_WAY = ("plan the step with TaskCreate, metadata {\"train\": ..., \"part\": ...}: the task-train hook writes its post "
            "(the task, written once) and answers with the launch line; `kit.py launch` generates docs/prompts/<id>.md from it; the post goes to the Artifact "
            "with `python3 -I .kit/kit.py artifact post <id>`")
LAUNCH_WAY = ("launch a part from its prompt file: TaskCreate {train, part} first (the hook writes "
              "its post), `python3 -I .kit/kit.py launch <id>` (it generates and commits docs/prompts/<id>.md from the post, and prints the call), then create_session with the prompt it prints (\"Your prompt is printed by "
              "`python3 -I .kit/kit.py resume --role part --post <id>`: run it and do it.\") (at most %d characters, starting so; a successor orchestrator: tag `orchestrator`; a clerk: "
              "tag `board-clerk`; a review: tag `review`; the title is not read)" % PROMPT_MAX)


def gh_repo(u):
    """owner/name of a GitHub URL or slug (lower case), '' if none."""
    u = str(u or "").strip()
    m = re.search(r"(?:github\.com[/:])?([\w.-]+/[\w.-]+?)(?:\.git)?/?$", u)
    return m.group(1).lower() if u and m else ""


def _read(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def known_repos(root):
    """{owner/name: local clone or None}: this repo, the config's portfolio and the Artifact's kit_repos/_index (as an
    ArtifactData read saved it in the local copy's in/ folder, CL91), with a clone next to this repo when there is one."""
    cfg = _read(os.path.join(root, ".kit", "config.json")) or {}
    k = cfg.get("kit") or {}
    own = gh_repo(k.get("github") or cfg.get("github"))
    if not own:
        try:
            own = gh_repo(subprocess.run(["git", "-C", root, "remote", "get-url", "origin"], capture_output=True,
                                         text=True, timeout=5).stdout)
        except (OSError, subprocess.SubprocessError):
            own = ""
    repos, ids = {}, {}
    if own:
        repos[own] = root
    rows = [r for r in (cfg.get("portfolio") or []) if isinstance(r, dict)]
    idx = _read(os.path.join(art_in(root), "kit_repos", "_index.json")) or {}
    idx = idx.get("data") if isinstance(idx.get("data"), dict) else idx
    rows += [r for r in (idx.get("repos") or []) if isinstance(r, dict)]
    up = os.path.dirname(os.path.abspath(root))
    for r in rows:
        gh = gh_repo(str(r.get("github") or "").replace("github:", ""))
        if not gh:
            continue
        cands = [r.get("path"), os.path.join(up, gh.split("/")[1])]
        clone = next((c for c in cands if c and os.path.isdir(os.path.join(c, ".git"))), None)
        repos[gh] = repos.get(gh) or clone
        for key in (r.get("id"), r.get("name")):
            if key:
                ids[re.sub(r"[^a-z0-9_-]+", "-", str(key).lower()).strip("-")] = gh
    return own, repos, ids


def kit_roots(root):
    """This repo and the clones of the boards attached to it (K1: a step or an answer on an attached board runs the kit
    from that board's clone, so its pull and push live under the clone's .kit/run/artifact)."""
    try:
        clones = [c for c in known_repos(root)[1].values() if c]
    except Exception:
        clones = []
    return [root] + [c for c in clones if os.path.abspath(c) != os.path.abspath(root)]


def art_in(root):
    return os.path.join(os.environ.get("KIT_ARTIFACT_DIR") or os.path.join(root, ".kit", "run", "artifact"), "in")


def launch_repo(prompt, src, root):
    """CL26: a part's session clones the repo of its step. None, or why this source_url is the wrong one."""
    m = PART_PROMPT.match(prompt)
    if not m:
        return None
    pid = m.group("file") or m.group("post")
    rel = "docs/prompts/%s.md" % pid
    own, repos, ids = known_repos(root)
    target = gh_repo(src) or own
    if not target:
        return None
    # the step's board: its post in the local copy of an attached board (repos/<id>/posts/<pid>.json)
    for f in glob.glob(os.path.join(art_in(root), "repos", "*", "posts", pid + ".json")):
        step = ids.get(os.path.basename(os.path.dirname(os.path.dirname(f))))
        if step and step != target:
            return ("step %s is on the board of %s, so its session clones that repo: source_url "
                    "\"https://github.com/%s\" (its prompt %s must be committed there: write it with `kit.py step "
                    "new` run in that repo's clone)" % (pid, step, step, rel))
        if step:
            return None
    holders = [r for r, c in repos.items() if c and os.path.isfile(os.path.join(c, rel))]
    if holders and target not in holders and repos.get(target):
        return ("its prompt %s is in %s, not in %s: launch from %s" % (rel, ", ".join(holders), target, holders[0]))
    return None


def board_verdict(ti, root=None, orch=False):
    """CL91 (the owner's design, 2026-11-29/30): the one board rule, every role: a read goes to files and is bounded
    (kit_config.read_refusal). Writes, targeted reads and everything else pass: the printed-call ledger (CL72) is gone,
    except one write (G2F-CL72): a step completed by hand (hand_completion)."""
    why = kc.read_refusal(ti)
    if why:
        return "%s: %s." % (why, kc.READ_WAY)
    return hand_completion(ti, root) or hand_loop(ti, root)


LOOP_WAY = ("a loop's report and decision go only through the kit: `python3 -I .kit/kit.py loop <post>` (the part) and "
            "`python3 -I .kit/kit.py loop <post> --decide wait|rebase|owner|fix-kit|continue` (the orchestrator), then the call "
            "`kit.py artifact post <post>` prints. A guard of the kit that misfires is fixed in the kit, never worked around (R16)")


def hand_loop(ti, root):
    """R16 (the owner, 2026-12-04: "why are you skipping over the broken loop guard instead of fixing it?"): why this
    ArtifactData write sets a post's `loop` (LG1's report or decision) by hand, or None. Every write op counts (set, update,
    str_replace, batch); a document the kit wrote (.kit/run/artifact/out of this repo or an attached board's clone) and
    a `_` card pass. The way is `kit.py loop`, never a raw write."""
    act = str(ti.get("action") or "")
    if act not in ("set", "update", "str_replace", "batch"):
        return None
    roots = None
    for w in (ti.get("writes") if act == "batch" else [dict(ti, op=act)]) or []:
        if not isinstance(w, dict):
            continue
        m = BOARD_COLL.match(str(w.get("collection") or ""))
        did = str(w.get("doc_id") or "")
        if not m or m.group(2) != "posts" or not did or did.startswith("_"):
            continue
        op = str(w.get("op") or w.get("action") or "")
        if op == "str_replace":
            hit = str(w.get("field") or "").strip() == "loop"
        elif op in ("set", "update"):
            fp = str(w.get("file_path") or "")
            if fp:
                if roots is None:
                    roots = kit_roots(root) if root else []
                if any(under(fp, r, ".kit", "run", "artifact", "out") for r in roots):
                    continue
                art = os.environ.get("KIT_ARTIFACT_DIR")      # IA1: the kit's artifact dir moved (kit._art_dir): its out/ too
                if art and under(fp, art, "out"):
                    continue
                d = _read(fp)
            else:
                d = w.get("data")
            hit = isinstance(d, dict) and "loop" in d
        else:
            continue
        if hit:
            return "%s/%s: a hand-written `loop` on a post: %s" % (w.get("collection"), did, LOOP_WAY)
    return None


DONE_STATUS = ("complete", "completed", "done")
COMPLETE_WAY = ("a step completes only through the kit: `python3 -I .kit/kit.py done <id>` (its check and break), then "
                "`kit.py step complete <id>`; a post goes to the Artifact by the call `python3 -I .kit/kit.py artifact post <id>` "
                "prints (a file under .kit/run/artifact/out)")


def _local_post(root, did):
    """The post as the local copy holds it (.kit/board_data/board.db), {} when unknown."""
    import sqlite3
    db = os.path.join(root or "", ".kit", "board_data", "board.db")
    if not root or not did or not os.path.isfile(db):
        return {}
    try:
        c = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=2)
        try:
            row = c.execute("select data from docs where collection='posts' and doc_id=?", (did,)).fetchone()
        finally:
            c.close()
        d = json.loads(row[0]) if row else {}
    except Exception:
        return {}
    return d if isinstance(d, dict) else {}


def _completes(d):
    """The completion fields this write itself carries (never what the post already holds)."""
    got = []
    if str(d.get("status") or "").strip().lower() in DONE_STATUS:
        got.append("status %r" % d["status"])
    if str(d.get("column") or "").strip().lower() == "done":
        got.append("the Done lane")
    if "proof" in d:
        got.append("`proof`")
    return got


def hand_completion(ti, root, attached_files_pass=False):
    """G2F-CL72 (G2 found on the live board: a hand-written 'complete' on another session's post passed the guard): why
    this ArtifactData write completes a step by hand, or None. A write to posts (or repos/<id>/posts) that itself carries
    a completion (status complete/done, the Done lane, or `proof`) on a step post (train and part, by the write or the
    local copy; a post the local copy does not know counts as one unless the write calls it a question or an issue) is
    refused, whoever owns the post, unless its document is a file the kit wrote (.kit/run/artifact/out of this repo or
    an attached board's clone). `_` cards pass. `attached_files_pass`: a subagent's sync of an attached board's files."""
    act = str(ti.get("action") or "")
    if act not in ("set", "update", "str_replace", "batch"):
        return None
    roots = None
    for w in (ti.get("writes") if act == "batch" else [dict(ti, op=act)]) or []:
        if not isinstance(w, dict):
            continue
        m = BOARD_COLL.match(str(w.get("collection") or ""))
        did = str(w.get("doc_id") or "")
        if not m or m.group(2) != "posts" or not did or did.startswith("_"):
            continue
        op = str(w.get("op") or w.get("action") or "")
        if op == "str_replace":
            field, val = str(w.get("field") or ""), str(w.get("new_str") or "")
            d = {field: val.strip()} if field in ("status", "column", "proof") else {}
            if field in ("status", "column") and re.search(r"\b(complete|completed|done)\b", val, re.I):
                d = {"status": "complete"} if field == "status" else {"column": "done"}
        elif op in ("set", "update"):
            fp = str(w.get("file_path") or "")
            if fp:
                if roots is None:
                    roots = kit_roots(root) if root else []
                if any(under(fp, r, ".kit", "run", "artifact", "out") for r in roots):
                    continue
                if attached_files_pass and m.group(1):
                    continue
                d = _read(fp)
            else:
                d = w.get("data")
        else:
            continue
        if not isinstance(d, dict):
            continue
        got = _completes(d)
        if not got:
            continue
        old = _local_post(root, did)
        # a post the local copy knows is judged as it is there: the write cannot relabel a step a question to close it
        base = old if old else d
        step = bool(base.get("train") and base.get("part")) and base.get("kind") not in ("question", "issue") \
            if old or d.get("train") or d.get("kind") else True
        if not step:
            continue
        who = str(old.get("session_id") or old.get("working_by") or "")
        return ("%s/%s: a hand-written write that completes a step (%s)%s: %s" % (
            w.get("collection"), did, ", ".join(got), " on a post of session %s" % who[:12] if who else "", COMPLETE_WAY))
    return None


# OW1 (the owner, 2026-12-05: "How many times have we said they only write the new stuff they post - the post of their
# part. Why are they touching other stuff?"): a part (BT2) wrote 22 other step posts in 42 s, then 8 more, and rewrote two
# of the orchestrator's comments. Every one of those writes is refused now, whatever printed it (the 22 were files the
# kit printed: a write is judged by the document it names, never by where its file came from).
BOARD_FILES = re.compile(r"(?:^|[\s'\"=/])\.kit/board_data/")
# board_cli as a command runs it (python, or the script by its path), never text that only names it (this part's own
# heredoc quoting "`board_cli.py set posts %s`" was refused, 07:41)
CLI_WRITE = re.compile(r"(?:\bpython3?(?:\.\d+)?\s+(?:-\S+\s+)*['\"]?|(?:^|[;&|(\s])['\"]?(?:\.{0,2}/)?)"
                       r"(?:[\w.~/-]*/)?board_cli\.py['\"]?\s+(set|update|str-replace|batch|reply)\b((?:\s+(?:'[^']*'|\"[^\"]*\"|\S+))*)")
# a sqlite write of board.db as a command runs it (the sqlite3 CLI, or python's sqlite3 with a writing statement), never
# text that only mentions the words (a heredoc writing the part's form said "board.db", "sqlite" and "update")
SQL_VERB = r"['\"]?\s*(?:insert|update|delete|replace|drop|alter)\b"
SQL_CLI_WRITE = re.compile(r"\bsqlite3\s+(?:-\S+\s+)*['\"]?\S*board\.db['\"]?\s+" + SQL_VERB, re.I)
SQL_PY_WRITE = re.compile(r"sqlite3\.connect\([^)]*board\.db[^)]*\)[^\n]*?\.execute(?:many|script)?\(\s*" + SQL_VERB, re.I)
HTTP_WRITE = re.compile(r"(?:-X\s*|--request\s+)(PUT|POST|PATCH|DELETE)\b|\s(?:-d|--data(?:-raw|-binary)?|--json)\s", re.I)


def own_way(own):
    return ("a part writes only its own post: the one allowed write is the call `python3 -I .kit/kit.py artifact post %s` "
            "prints (that post, and the comments this session creates under it); a question for the owner: `python3 -I "
            ".kit/kit.py ask`; work another post needs: say it under your own post (OW1)" % own)


def _parent_data(data):
    """A subagent's hook input -> its parent session's (the transcript before /subagents/)."""
    tp = str(data.get("transcript_path") or "")
    i = tp.find("/subagents/")
    if i < 0:
        return None
    return dict(data, transcript_path=tp[:i] + ".jsonl", agent_id=None, agent_type=None)


def own_post(data):
    """OW1: the post of the part this session is (a part's subagent: its parent's), or "" for every other role: the
    owner, the orchestrator and its subagents, a clerk, a review. kit_task_train.part_post reads the opening prompt
    (`Your prompt is printed by ... resume --role part --post <id>`), KIT_POST, or the branch."""
    if (os.environ.get("KIT_ROLE") or "") == "owner":
        return ""
    sub = data.get("agent_id") or data.get("agent_type") or "/subagents/" in str(data.get("transcript_path") or "")
    if sub:
        data = _parent_data(data)
        if not data:
            return ""
    if is_orchestrator(data):
        return ""
    try:
        import kit_task_train
        return str(kit_task_train.part_post(data, {}) or "")
    except Exception:  # noqa: BLE001 - no part known: nothing to hold it to
        return ""


def _local_doc(root, coll, did):
    """The document as the local copy holds it, or None when it is not there."""
    import sqlite3
    db = os.path.join(root or "", ".kit", "board_data", "board.db")
    if not root or not did or not os.path.isfile(db):
        return None
    try:
        c = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=2)
        try:
            row = c.execute("select data from docs where collection=? and doc_id=?", (coll, did)).fetchone()
        finally:
            c.close()
        return json.loads(row[0]) if row else None
    except Exception:
        return None


def _write_doc(w):
    """The document a set/update carries (inline data or its file), {} when unreadable."""
    d = w.get("data")
    if d is None and w.get("file_path"):
        d = _read(str(w.get("file_path")))
    return d if isinstance(d, dict) else {}


# The owner, 2026-12-05 (relayed by the orchestrator): "the kit's own status writes (BT1/BT2's follow_facts, as
# LANDED_ACTOR) must pass; refuse only a part writing other posts or comments by hand". A fact write is the kit's when
# its file is one the kit printed, it carries only the fields the facts write, and the local copy's last change of that
# post was the kit's (actor kit-landed, scripts/kit.py LANDED_ACTOR).
LANDED_ACTOR = "kit-landed"
FACT_FIELDS = {"status", "landed", "landed_at", "landed_by", "landed_newer", "landed_undone", "stalled_at", "updated_at"}


def _last_actor(root, coll, did):
    import sqlite3
    db = os.path.join(root or "", ".kit", "board_data", "board.db")
    if not root or not os.path.isfile(db):
        return ""
    try:
        c = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=2)
        try:
            row = c.execute("select actor from changes where collection=? and doc_id=? order by seq desc limit 1",
                            (coll, did)).fetchone()
        finally:
            c.close()
        return str(row[0] or "") if row else ""
    except Exception:
        return ""


def kit_fact_write(w, root):
    """True when this post write is the kit's own status fact (follow_facts, mark_landed, unstamp), not a hand write."""
    fp, op = str(w.get("file_path") or ""), str(w.get("op") or w.get("action") or "")
    if op != "update" or not fp or w.get("data") is not None:
        return False
    if not any(under(fp, r, ".kit", "run", "artifact", "out") for r in kit_roots(root)) and \
            not (os.environ.get("KIT_ARTIFACT_DIR") and under(fp, os.environ["KIT_ARTIFACT_DIR"], "out")):
        return False
    d = _read(fp)
    if not isinstance(d, dict) or not d or not set(d) <= FACT_FIELDS:
        return False
    return LANDED_ACTOR in _last_actor(root, "posts", str(w.get("doc_id") or ""))


def foreign_artifact_write(ti, root, own):
    """OW1: why this ArtifactData write touches a board document that is not the part's own, or None. Passes: its own
    post (any write op); a comment it creates under its own post (a `set` with no version, post_id its own); a question
    post it creates (`kit.py ask`: a `set` with no version of a new `q-` post, kind question). Everything else on posts
    and comments, `_` cards included, is refused."""
    act = str(ti.get("action") or "")
    if act not in WRITE_OPS + ("batch",):
        return None
    for w in (ti.get("writes") if act == "batch" else [dict(ti, op=act)]) or []:
        if not isinstance(w, dict):
            continue
        m = BOARD_COLL.match(str(w.get("collection") or ""))
        if not m:
            continue
        kind, did, op = m.group(2), str(w.get("doc_id") or ""), str(w.get("op") or w.get("action") or "")
        create = op == "set" and not w.get("if_version")
        if kind == "posts":
            if did == own:
                continue
            if create and did.startswith("q-") and _write_doc(w).get("kind") == "question" and \
                    _local_doc(root, "posts", did) is not None:
                continue                              # its `kit.py ask` made it in the local copy first
            if kit_fact_write(w, root):
                continue                              # the kit's own status fact, printed by the kit (BT1/BT2)
            return "%s/%s is not your post %s (%s)" % (w.get("collection"), did, own, op)
        if create and str(_write_doc(w).get("post_id") or "") == own:
            continue
        return "%s/%s is not a comment you create under your post %s (%s)" % (w.get("collection"), did, own, op)
    return None


def _cli_args(rest):
    out = []
    for t in re.findall(r"'[^']*'|\"[^\"]*\"|\S+", rest or ""):
        if t in ("|", "||", "&&", ";", ">", ">>") or t.startswith((";", "|", "&")):
            break
        out.append(t[1:-1] if t[:1] in "'\"" and t[-1:] == t[:1] else t)
    return out


def _files_name(cmd, own):
    """The JSON file a board_cli write takes (`--file f`, `--data "$(cat f)"`) carries post_id `own`."""
    for f in re.findall(r"(?:--file\s+|\$\(cat\s+)['\"]?([^\s'\")]+)", cmd):
        d = _read(f)
        if isinstance(d, dict) and str(d.get("post_id") or "") == own:
            return True
    return False


def foreign_shell_write(cmd, root, own):
    """OW1: why this shell command writes a board document that is not the part's own, or None: `board_cli.py set |
    update | str-replace | batch | reply` (a document id in a shell variable counts as foreign: it cannot be shown to be
    the part's), a raw sqlite write of the board, a write to the local board's HTTP API, a file written under
    .kit/board_data. The kit's own commands (kit.py, board_cli.py reads, comment replies) pass."""
    cmd = str(cmd or "")
    for m in CLI_WRITE.finditer(cmd):
        sub, args = m.group(1), _cli_args(m.group(2))
        if sub == "batch":
            return "`board_cli.py batch` writes documents by hand"
        if sub == "reply":
            target = args[0] if args else ""
            if target != own:
                return "`board_cli.py reply %s` comments under a post that is not yours (%s)" % (target, own)
            continue
        coll, did = (args + ["", ""])[:2]
        if coll == "posts" and sub == "set":
            # the owner, 2026-12-05: a whole-document set by a part is refused, its own post included (it puts back
            # every field of an old copy over what others wrote since)
            return "a whole post replaced by hand (board_cli set posts %s)" % did
        if coll == "posts" and did == own:
            continue
        if coll == "comments" and sub == "set" and re.fullmatch(r"[\w.-]+", did or "") and \
                _local_doc(root, "comments", did) is None and (own in cmd or _files_name(cmd, own)):
            continue                                  # a create of its own comment, under its own post
        if coll in ("posts", "comments"):
            return "`board_cli.py %s %s %s` writes a document that is not yours (%s)" % (sub, coll, did, own)
    if SQL_CLI_WRITE.search(cmd) or SQL_PY_WRITE.search(cmd):
        return "a raw sqlite write of the board (board.db)"
    if re.search(r"\bcurl\b", cmd) and re.search(r"(127\.0\.0\.1|localhost):\d+/_api/", cmd) and HTTP_WRITE.search(cmd):
        if not re.search(r"/_api/(?:doc/)?posts/%s(?:[/?'\"\s]|$)" % re.escape(own), cmd):
            return "a write to the local board's API by hand"
    m = re.search(r"(?:>>?|\btee(?:\s+-a)?)\s*['\"]?(\S*\.kit/board_data/[^\s'\"]*)", cmd) or \
        re.search(r"\b(?:cp|mv)\b[^|;&]*\s['\"]?(\S*\.kit/board_data/[^\s'\"|;&]*)['\"]?\s*(?:$|[|;&])", cmd)
    if m:
        return "a file write of the board (%s)" % m.group(1)
    return None


def foreign_write(data, root, own):
    """OW1: the refusal of a part's write outside its own post, or None."""
    name = str(data.get("tool_name") or "")
    ti = data.get("tool_input") or {}
    if name == "ArtifactData":
        why = foreign_artifact_write(ti, root, own)
    elif name == "Bash":
        why = foreign_shell_write(ti.get("command"), root, own)
    elif name in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        fp = str(ti.get("file_path") or ti.get("notebook_path") or "")
        why = "a file write of the board (%s)" % fp if BOARD_FILES.search(fp) else None
    else:
        why = None
    return "%s: %s." % (why, own_way(own)) if why else None


INLINE = re.compile(r"^Your prompt follows; first commit it to docs/prompts/([\w.-]+)\.md on your branch")


def launch_marked(pid, prompt, root, inline=False):
    """CL30: `kit.py launch <post>` ran for this part (its mark in .kit/run/launch/ of this repo or the step's clone)."""
    _, repos, _ = known_repos(root)
    for r in [root] + [c for c in repos.values() if c and c != root]:
        d = _read(os.path.join(r, ".kit", "run", "launch", pid + ".json"))
        if not isinstance(d, dict):
            continue
        try:
            fresh = time.time() - float(d.get("at") or 0) <= LAUNCH_MAX_AGE_S
        except (TypeError, ValueError):
            fresh = False
        if fresh and str(d.get("prompt") or "").strip() == prompt and bool(d.get("inline")) == inline:
            return True
    return False


def launch_verdict(ti, root):
    prompt = str(ti.get("prompt") or "").strip()
    tags = [str(t) for t in (ti.get("tags") or [])]
    for t in tags:
        if t in TAG_PROMPTS:
            rx, cap, way = TAG_PROMPTS[t]
            if rx.search(prompt) and len(prompt) <= cap:
                if t == "orchestrator" and not gh_repo(ti.get("source_url")) and known_repos(root)[0]:
                    # M16 (F31): orchestrator 4 started orchestrator 5 with no source_url: no checkout, nothing landed
                    return ("a successor orchestrator with no `source_url`: its session would have no checkout and could "
                            "land nothing (F31). Use the call `python3 -I .kit/handover.py --role orchestrator` prints "
                            "(it carries source_url \"https://github.com/%s\")" % known_repos(root)[0])
                return None
            return "a launch tagged `%s` whose prompt is not the kit's (the tag no longer lets any prompt through): it " \
                   "%s, at most %d characters." % (t, way, cap)
    if PART_PROMPT.match(prompt) and len(prompt) <= PROMPT_MAX:
        why = launch_repo(prompt, ti.get("source_url"), root)
        if why:
            return "a part launched from the wrong repo: %s." % why
        pid = part_of(prompt)
        if not launch_marked(pid, prompt, root):
            return ("a part started without the kit's launch: run `python3 -I .kit/kit.py launch %s` first (it puts the "
                    "post in progress and its Trains row running, and prints this create_session call; the hook after it records "
                    "the session: two calls in all)." % pid)
        return None
    m = INLINE.match(prompt)          # CL40: the board could not be pushed, `kit.py launch` wrote this text and marked it
    if m and launch_marked(m.group(1), prompt, root, inline=True):
        return None
    return "a part launched with an inline prompt: %s." % LAUNCH_WAY


def subagent_verdict(ti, root):
    """A subagent reads and writes the board raw (it keeps a dump out of the orchestrator's context), but what it writes
    by hand under the owner's eyes is gated like anyone's: a question in a thread, an unknown lane, a step completed
    without proof. A sync's files of an attached board (history, copied as it is) pass."""
    p = next((x for x in (os.path.join(root, ".kit", "post_gate.py"), os.path.join(root, "kit", "board", "post_gate.py")) if os.path.isfile(x)), None)
    if not p:
        return None
    spec = importlib.util.spec_from_file_location("kit_post_gate", p)
    g = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(g)
    act = str(ti.get("action") or "")
    for w in (ti.get("writes") if act == "batch" else [dict(ti, op=act)]) or []:
        m = isinstance(w, dict) and BOARD_COLL.match(str(w.get("collection") or ""))
        if not m or str(w.get("op") or w.get("action") or "") not in ("set", "update"):
            continue
        fp = str(w.get("file_path") or "")
        if fp and (m.group(1) or any(under(fp, r, ".kit", "run", "artifact", "out") for r in kit_roots(root))):
            continue
        d = w.get("data") if isinstance(w.get("data"), dict) else _read(fp) if fp else None
        if not isinstance(d, dict):
            continue
        did = str(w.get("doc_id") or "")
        if m.group(2) == "comments":
            why = g.check_comment(did, d) if "text" in d else None
        else:
            why = None if did.startswith("_") else "lane %r does not exist: %s" % (d["column"], ", ".join(g.LANES)) if d.get("column") and d["column"] not in g.LANES \
                else "a step is completed by `kit.py step complete`, after `kit.py done`" if g.is_complete(d) and not g.proved(d) and d.get("column") != "done" \
                else "`proof` is what `kit.py done` leaves, never written by hand" if "proof" in d and act != "batch" else None
        if why:
            return "%s/%s: %s" % (w.get("collection"), did, why)
    return None


def _artifact_board(data):
    if os.environ.get("KIT_ARTIFACT_URL"):
        return True
    c = config(data)
    k = c.get("kit") or {}
    a = k.get("artifact") if isinstance(k.get("artifact"), dict) else {}
    return any("claude.ai/" in str(u or "") for u in (c.get("board_url"), k.get("artifact_url"), a.get("url")))


def verdict(data, root, orch=True):
    name = str(data.get("tool_name") or "")
    ti = data.get("tool_input") or {}
    if name == "ArtifactData":
        return board_verdict(ti, root, orch)
    if name.endswith("create_session") and orch:
        return launch_verdict(ti, root)
    return None


def main():
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0
    # a subagent of the orchestrator (board-cards, board-publish, a check) exists to keep a dump out of its context
    if data.get("agent_id") or data.get("agent_type") or "/subagents/" in str(data.get("transcript_path") or ""):
        ti, root = data.get("tool_input") or {}, project_dir(data)
        owner = (os.environ.get("KIT_ROLE") or "") == "owner"
        why = ((None if owner else (hand_completion(ti, root, attached_files_pass=True) or hand_loop(ti, root))) or subagent_verdict(ti, root)) \
            if data.get("tool_name") == "ArtifactData" else None
        own = "" if owner or why else own_post(data)          # OW1: a part's subagent writes with the part's rights
        why = why or (foreign_write(data, root, own) if own else None)
        if why:
            print("REFUSED: " + why, file=sys.stderr)
        return 2 if why else 0
    if (os.environ.get("KIT_ROLE") or "") == "owner":
        return 0
    orch = is_orchestrator(data)
    why = verdict(data, project_dir(data), orch)
    if not why and not orch:
        own = own_post(data)                                   # OW1: a part writes only its own post
        why = foreign_write(data, project_dir(data), own) if own else None
        if why:
            print("REFUSED (a part's write outside its own post, OW1): " + why, file=sys.stderr)
            return 2
    if not why:
        return 0
    print("REFUSED%s: " % (" for the orchestrator" if orch else " (the one board rule, every session, CL91)") + why +
          " The kit does this for a fraction of the tokens (README § Artifact mode).", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
