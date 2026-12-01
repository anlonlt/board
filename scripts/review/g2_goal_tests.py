#!/usr/bin/env python3
"""G2: nine landed steps re-tested by the owner's goal, on real data (not by their own checks).

The owner, 2026-12-01: "Isn't every part already supposed to extrapolate and extend the goals already? ... How is it
possible it kept working to a shit direction". Each step below gets one goal test that runs on what this repo really
holds now: the live Artifact board as this session read it (.kit/board_data/board.db plus the versions in
.kit/run/artifact/seen.json), origin/main and its redo log, this web session's own transcript, real merges of real
branches in a scratch clone, and the real installer on a scratch project laid out like Harmonize.

    python3 scripts/review/g2_goal_tests.py              the table (markdown), from the data as it is now
    python3 scripts/review/g2_goal_tests.py --json       the same as JSON
    python3 scripts/review/g2_goal_tests.py --fix-steps  also: one fix step per step that does not meet its goal
                                                         (adopted, never doubled, when it exists already)
    --suite-log PATH  the full run of the suites on main (run_all_tests.py --all --keep-going); without it the
                      newest .kit/run/g2/full_main.log for origin/main's commit, else the suites run now (long)

Each verdict is computed from the data at each run, never written in: the same function on data where the goal is
broken says "does not" (tests/test_g2_goal_review.py feeds it such data).
"""
import argparse
import glob
import json
import os
import shutil
import re
import sqlite3
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _data_root():
    """Where this checkout's live data is (the board copy, seen.json, the transcripts): here, or, in a worktree of it
    (done's throwaway copy), the main checkout git's common dir belongs to."""
    if os.path.isfile(os.path.join(ROOT, ".kit", "board_data", "board.db")):
        return ROOT
    r = subprocess.run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], cwd=ROOT,
                       capture_output=True, text=True)
    main = os.path.dirname(r.stdout.strip()) if r.returncode == 0 else ROOT
    return main if os.path.isdir(main) else ROOT


DATA = _data_root()
CARDS = re.compile(r"(?<![\w-])(_dashboard|_trains)\b")
BATCH = re.compile(r"batch was refused|a document changed", re.I)
APPEND = (".board/memory/ledger.md", ".board/map-added.json")
WORKS, PARTLY, NOT, WORSE = "works", "partly", "does not", "made it worse"


def git(*a, cwd=None, check=False, timeout=300):
    r = subprocess.run(("git",) + a, cwd=cwd or ROOT, capture_output=True, text=True, timeout=timeout)
    if check and r.returncode:
        raise RuntimeError("git %s: %s" % (" ".join(a), r.stderr.strip()))
    return r


# ---------------------------------------------------------------- the real data, gathered once

class World:
    """What the goal tests read. `real()` gathers it from this repo; a test builds one by hand to break a goal."""

    def __init__(self, **kw):
        self.posts = {}            # the board copy: id -> post
        self.live = set()          # ids read from (or written to) the live Artifact this session
        self.redo = []             # origin/main's redo log rows
        self.designed = []         # origin/main's redo _designed.jsonl rows (a cause made a step)
        self.seen = {}             # .kit/run/artifact/seen.json
        self.calls = []            # this session's ArtifactData calls: {action, doc, pinned, refused, out_dir, ...}
        self.guard = None          # fn(tool_name, tool_input) -> (rc, text)
        self.suites = None         # {"ran": n, "red": [suite, ...], "ref": sha} from the full run on main
        self.merges = None         # [{branch, with_driver: [files], without: [files]}]
        self.stopped = None        # {branch, files, head_moved, merge_head, text}
        self.install = None        # {layout, found, rc}
        self.__dict__.update(kw)

    @classmethod
    def real(cls, suite_log=None, scratch=None):
        w = cls()
        w.posts, w.live = board_posts()
        w.seen = _read_json(os.path.join(DATA, ".kit", "run", "artifact", "seen.json")) or {}
        w.live |= {k.rsplit("/", 1)[-1] for k in (w.seen.get("versions") or {}) if "/posts/" in k}
        w.redo, w.designed = redo_log("origin/main")
        w.calls = session_calls()
        w.guard = hook_guard
        scratch = scratch or tempfile.mkdtemp(prefix="g2-goal-")
        w.suites = suites_on_main(suite_log, scratch)
        clone = scratch_clone(scratch)
        w.merges = real_merges(clone)
        w.stopped = stopped_merge(clone, w.merges)
        w.install = harmonize_layout(scratch)
        return w


def _read_json(p):
    try:
        with open(p, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def board_posts(db=None):
    db = db or os.path.join(DATA, ".kit", "board_data", "board.db")
    posts = {}
    if os.path.isfile(db):
        c = sqlite3.connect(db)
        for did, data in c.execute("select doc_id, data from docs where collection='posts'"):
            try:
                posts[did] = json.loads(data)
            except ValueError:
                pass
        c.close()
    return posts, set()


def redo_log(ref):
    rows, designed = [], []
    ls = git("ls-tree", "--name-only", ref, ".board/memory/redo/").stdout.split()
    for path in ls:
        if not path.endswith(".jsonl"):
            continue
        for line in git("show", "%s:%s" % (ref, path)).stdout.splitlines():
            try:
                r = json.loads(line)
            except ValueError:
                continue
            (designed if path.endswith("_designed.jsonl") else rows).append(r)
    return rows, designed


def session_calls(paths=None):
    """This repo's Claude Code transcripts on this machine (~/.claude/projects/<repo>/*.jsonl): each ArtifactData call
    and whether its reply was a refusal."""
    if paths is None:
        key = re.sub(r"[^A-Za-z0-9]", "-", DATA)
        paths = glob.glob(os.path.join(os.path.expanduser("~"), ".claude", "projects", key, "*.jsonl"))
    calls = []
    for p in paths:
        uses, results = {}, {}
        try:
            fh = open(p, encoding="utf-8")
        except OSError:
            continue
        with fh:
            for line in fh:
                try:
                    ev = json.loads(line)
                except ValueError:
                    continue
                content = ((ev.get("message") or {}).get("content")) if isinstance(ev, dict) else None
                for c in content if isinstance(content, list) else []:
                    if not isinstance(c, dict):
                        continue
                    if c.get("type") == "tool_use" and c.get("name") == "ArtifactData":
                        uses[c.get("id")] = c.get("input") or {}
                    elif c.get("type") == "tool_result" and c.get("tool_use_id"):
                        t = c.get("content")
                        t = " ".join(x.get("text", "") for x in t if isinstance(x, dict)) if isinstance(t, list) else str(t or "")
                        results[c["tool_use_id"]] = (t, bool(c.get("is_error")))
        for uid, ti in uses.items():
            text, err = results.get(uid, ("", False))
            calls.append({"session": os.path.basename(p)[:-6], "action": ti.get("action"), "doc": ti.get("doc_id"),
                          "collection": ti.get("collection"), "pinned": "if_version" in ti,
                          "out_dir": bool(ti.get("out_dir")), "input": ti,
                          "refused": err or (ti.get("action") not in ("get", "list", "query") and not re.search(
                              r"\bcommitted\b(?!: false)", text) and bool(re.search(
                              r"version_mismatch|refused|not written|writes nothing|nothing was written", text, re.I))),
                          "reply": text[:300]})
    return calls


def hook_guard(tool, ti):
    payload = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": ti, "cwd": ROOT,
               "session_id": "g2-goal-test"}
    env = dict(os.environ, CLAUDE_PROJECT_DIR=ROOT)
    env.pop("KIT_ROLE", None)
    r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, ".kit", "hook.py"), "cli", "PreToolUse"],
                       input=json.dumps(payload), capture_output=True, text=True, env=env, timeout=60)
    return r.returncode, (r.stderr + r.stdout).strip()


def suites_on_main(log=None, scratch=None):
    """Every suite run on main's tip (a worktree of origin/main, --all --keep-going), or the log of such a run."""
    sha = git("rev-parse", "origin/main").stdout.strip()
    if not log:
        d = os.path.join(ROOT, ".kit", "run", "g2")
        log = os.path.join(d, "full_main.%s.log" % sha[:12])
        kept = os.path.join(ROOT, "scripts", "review", "g2", "full_main.%s.log" % sha[:12])   # a run kept in git
        if os.path.isfile(kept):
            log = kept
        if not os.path.isfile(log):
            os.makedirs(d, exist_ok=True)
            wt = os.path.join(scratch or tempfile.mkdtemp(prefix="g2-main-"), "main-wt")
            git("worktree", "add", "-f", "--detach", wt, sha, check=True)
            try:
                with open(log, "w", encoding="utf-8") as fh:
                    fh.write("ref %s\n" % sha)
                    fh.flush()
                    subprocess.run([sys.executable, os.path.join(wt, "scripts", "run_all_tests.py"), "--all", "--keep-going"],
                                   cwd=wt, stdout=fh, stderr=subprocess.STDOUT, timeout=7200)
            finally:
                git("worktree", "remove", "--force", wt)
    with open(log, encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    m = re.match(r"ref ([0-9a-f]{7,40})", text)
    return parse_suite_log(text, m.group(1) if m else sha)


def parse_suite_log(text, sha=""):
    """run_all_tests.py's lines: [PASS] / [FAIL] / [RED ON MAIN] <suite> per suite."""
    seen, red = {}, []
    for m in re.finditer(r"^\[(PASS|FAIL|RED ON MAIN)\] (\S+?)(?::| \(|$)", text, re.M):
        seen[m.group(2)] = m.group(1)
    for m in re.finditer(r"^  (?:FAIL|RED ON MAIN) (\S+)", text, re.M):
        seen[m.group(1)] = "FAIL"
    red = sorted(k for k, v in seen.items() if v != "PASS")
    return {"ref": sha, "ran": len(seen), "red": red, "finished": "SUMMARY:" in text}


def scratch_clone(scratch):
    """A clone of this repo whose origin/* are this repo's origin/* as last fetched (the real branches); its own origin
    is a bare copy in the scratch folder, so nothing it does can reach GitHub."""
    clone = os.path.join(scratch, "clone")
    if not os.path.isdir(os.path.join(clone, ".git")):
        bare = os.path.join(scratch, "origin.git")
        git("init", "-q", "--bare", bare, check=True)
        git("clone", "-q", bare, clone)
        git("config", "user.email", "g2@example.invalid", cwd=clone)
        git("config", "user.name", "g2 goal test", cwd=clone)
    git("fetch", "-q", "--prune", "--update-shallow", ROOT, "+refs/remotes/origin/*:refs/remotes/origin/*", cwd=clone, check=True)
    return clone


def _driver(clone, on):
    info = os.path.join(clone, ".git", "info", "attributes")
    if on:   # exactly what this session's start set in this repo (landing.py setup)
        for d in ("kit-append", "kit-copy"):      # G2F-CL83: the kit's own files' driver too
            for k in ("driver", "name"):
                v = git("config", "--get", "merge.%s.%s" % (d, k), cwd=DATA).stdout.strip()
                if v:
                    git("config", "merge.%s.%s" % (d, k), v, cwd=clone)
        src = git("rev-parse", "--git-path", "info/attributes", cwd=DATA).stdout.strip()   # and the clone's own attributes
        src = src if os.path.isabs(src) else os.path.join(DATA, src)
        if src and os.path.isfile(src):
            os.makedirs(os.path.dirname(info), exist_ok=True)
            shutil.copyfile(src, info)
    else:
        for d in ("kit-append", "kit-copy"):
            git("config", "--remove-section", "merge." + d, cwd=clone)
        if os.path.isfile(info):
            os.remove(info)


def _merge(clone, branch, on):
    _driver(clone, on)
    git("merge", "--abort", cwd=clone)
    git("checkout", "-q", "-f", "-B", "g2-merge", "origin/" + branch, cwd=clone, check=True)
    git("merge", "--no-commit", "--no-ff", "-q", "origin/main", cwd=clone)
    files = git("diff", "--name-only", "--diff-filter=U", cwd=clone).stdout.split()
    return files


def driver_landed(clone):
    """The commit on main that first gave the append files their merge driver (.gitattributes): CL92's landing."""
    r = git("log", "origin/main", "--reverse", "--format=%H", "-S", "merge=kit-append", "--", ".gitattributes", cwd=clone)
    return (r.stdout.split() or [""])[0]


def real_merges(clone, branches=None):
    """Every remote branch that changed an append file since it left main: origin/main merged into it, as a part does,
    with the merge driver this session set (CL92), then without it."""
    if branches is None:
        branches = []
        for ref in git("for-each-ref", "--format=%(refname)", "refs/remotes/origin/", cwd=clone).stdout.split():
            b = ref[len("refs/remotes/origin/"):]
            if b in ("HEAD", "main", "board-mirror", "kit-usage"):
                continue
            mb = git("merge-base", "origin/main", ref, cwd=clone).stdout.strip()
            if mb and git("diff", "--name-only", mb, ref, "--", *APPEND, cwd=clone).stdout.strip() \
                    and git("diff", "--name-only", mb, "origin/main", "--", *APPEND, cwd=clone).stdout.strip():
                branches.append(b)
    out = []
    for b in branches:
        try:
            with_d = _merge(clone, b, True)
            without = _merge(clone, b, False)
        except RuntimeError:
            continue
        cl92 = driver_landed(clone)
        after = bool(cl92) and git("merge-base", "--is-ancestor", cl92, "origin/" + b, cwd=clone).returncode == 0
        out.append({"branch": b, "with_driver": with_d, "without": without, "after_cl92": after})
    git("merge", "--abort", cwd=clone)
    _driver(clone, True)
    return out


def stopped_merge(clone, merges):
    """CL83 on real conflicts: each real merge that stops (with this session's driver), left stopped, then the kit's
    checkpoint run in that clone: did it commit, is the merge still open, which conflicted files does it name?"""
    out = []
    for m in merges:
        if not m["with_driver"]:
            continue
        files = _merge(clone, m["branch"], True)
        head = git("rev-parse", "HEAD", cwd=clone).stdout.strip()
        env = dict(os.environ, KIT_NO_LEDGER="1", KIT_NO_REDO="1")
        r = subprocess.run([sys.executable, "-I", os.path.join(clone, ".kit", "kit.py"), "checkpoint", "--no-push"],
                           cwd=clone, capture_output=True, text=True, env=env, timeout=300)
        text = (r.stdout + r.stderr).strip()
        out.append({"branch": m["branch"], "files": files, "rc": r.returncode, "text": text[:600],
                    "named": [f for f in files if f in text],
                    "crashed": r.returncode != 0 and bool(re.search(r"^\w*(?:Error|Exception)\b", text, re.M)),
                    "head_moved": git("rev-parse", "HEAD", cwd=clone).stdout.strip() != head,
                    "merge_head": os.path.exists(os.path.join(clone, ".git", "MERGE_HEAD"))})
        git("merge", "--abort", cwd=clone)
    return out


def harmonize_layout(scratch):
    """CL88: the real installer on an empty project for agy only (Harmonize's layout: hooks under .agents/hooks/kit),
    then the installed kit.py looks for kit_config.py the way every board command does."""
    proj = os.path.join(scratch, "agy-project")
    if not os.path.isdir(os.path.join(proj, ".git")):
        os.makedirs(proj, exist_ok=True)
        git("init", "-q", cwd=proj)
        git("-c", "user.email=g2@example.invalid", "-c", "user.name=g2", "commit", "-q", "--allow-empty", "-m", "init", cwd=proj)
    env = dict(os.environ, KIT_NO_LEDGER="1", HOME=os.path.join(scratch, "home"))
    os.makedirs(env["HOME"], exist_ok=True)
    r = subprocess.run([sys.executable, os.path.join(ROOT, "install.py"), proj, "--runtime", "agy", "--no-survey",
                        "G2 goal test scratch project"], capture_output=True, text=True, env=env, timeout=900,
                       stdin=subprocess.DEVNULL)
    probe = ("import importlib.util as u,sys;s=u.spec_from_file_location('k','.kit/kit.py');m=u.module_from_spec(s);"
             "s.loader.exec_module(m);print(m._kc(m.ROOT).__file__)")
    p = subprocess.run([sys.executable, "-I", "-c", probe], cwd=proj, capture_output=True, text=True, timeout=120)
    found = p.stdout.strip().splitlines()[-1] if p.returncode == 0 and p.stdout.strip() else ""
    return {"rc": r.returncode, "kit_hooks_dir": os.path.isdir(os.path.join(proj, ".kit", "hooks")),
            "agents_hooks": os.path.isdir(os.path.join(proj, ".agents", "hooks", "kit")),
            "found": os.path.relpath(found, proj) if found else "", "error": (p.stderr.strip().splitlines() or [""])[-1]}


# ---------------------------------------------------------------- the nine goal tests

def R(step, goal, test, data, verdict, fix=""):
    return {"step": step, "goal": goal, "test": test, "data": data, "verdict": verdict, "fix": fix}


def goal_cl67(w):
    rows = list(w.redo) + [dict(why=v.get("text", ""), at=v.get("at")) for v in (w.seen.get("refused") or {}).values()]
    refused = [r for r in rows if re.search(r"refus|changed there|version", str(r.get("why") or ""), re.I)]
    card = [r for r in rows if CARDS.search(str(r.get("why") or ""))]
    sent_cards = [c for c in w.calls if c["action"] in ("set", "update", "batch") and (
        CARDS.fullmatch(str(c["doc"] or "")) or any(CARDS.fullmatch(str(x.get("doc_id") or ""))
                                                  for x in (c["input"].get("writes") or [])))]
    data = "%d refusals on record (redo log on main + this container), %d of them on a card; %d card writes among %d calls" \
           " this session" % (len(refused), len(card), len(sent_cards), len(w.calls))
    v = NOT if card or sent_cards else WORKS if rows or w.calls else PARTLY
    return R("CL67", "\"why do you keep getting failed commands? Do you not learn?\": no write refused because of the "
             "two cards", "every refusal on record and every write this session: does any name _dashboard or _trains?",
             data, v, "" if v == WORKS else "a write path still carries a card")


def goal_cl72(w):
    own = [c for c in w.calls if c["collection"]]
    ok_printed = sum(1 for c in own if w.guard("ArtifactData", c["input"])[0] == 0)
    url = next((c["input"].get("url") for c in own if c["input"].get("url")), "https://claude.ai/artifact/x")
    unbounded = w.guard("ArtifactData", {"action": "list", "url": url, "collection": "repos/board/posts"})[0] != 0
    other = next((p for p in sorted(w.posts) if not p.startswith("_") and p != "g2-re-test-by-goal-board-data-and-green-mai"
                  and w.posts[p].get("train") and str(w.posts[p].get("status")) not in ("complete", "dropped")),
                 "cl67-the-orchestrator-s-push-never-sends-the")
    hand = w.guard("ArtifactData", {"action": "update", "url": url, "collection": "repos/board/posts", "doc_id": other,
                                    "data": {"status": "complete", "column": "done"}, "if_version": 1})[0] != 0
    data = "%d of %d kit-printed calls of this session pass; a raw whole-board list %s; a hand-written 'complete' on " \
           "another session's post (%s) %s" % (ok_printed, len(own), "refused" if unbounded else "PASSES",
                                               other.split("-")[0], "refused" if hand else "PASSES")
    if own and ok_printed == len(own) and unbounded and hand:
        v = WORKS
    elif own and ok_printed == len(own) and unbounded:
        v = PARTLY
    else:
        v = NOT
    return R("CL72", "\"No session may do anything by hand\" (narrowed by CL91, the owner's design, to one read rule "
             "and each session writing its own post)", "the guard, fed this session's real calls, a raw board list, "
             "and a hand-made 'complete' on another session's post", data, v,
             "" if v == WORKS else "a hand-written write that completes another session's step passes the guard "
             "(a subagent is refused the same write)")


def goal_cl83(w):
    st = w.stopped or []
    ran = [s for s in st if not s["crashed"]]
    crashed = [s for s in st if s["crashed"]]
    committed = [s for s in st if s["head_moved"]]
    fully = [s for s in ran if len(s["named"]) == len(s["files"]) and s["merge_head"] and not s["head_moved"]]
    data = "%d real merges of origin/main stopped on a conflict; checkpoint committed in %d; named every conflicted " \
           "file in %d of %d where it ran; crashed in %d (the kit's own file holds the markers: %s)" % (
               len(st), len(committed), len(fully), len(ran), len(crashed),
               ", ".join(s["branch"] for s in crashed) or "none")
    if not st:
        v = PARTLY
    elif committed:
        v = WORSE
    elif ran and len(fully) == len(ran) and not crashed:
        v = WORKS
    elif ran and len(fully) == len(ran):
        v = PARTLY
    else:
        v = NOT
    return R("CL83", "during a stopped merge nothing is committed and each file with markers is named (the owner sees "
             "which file blocks)", "every real branch merged with origin/main in a scratch clone, stopped on its "
             "conflict, then `kit.py checkpoint` there", data, v,
             "" if v == WORKS else "a merge that conflicts in the kit's own files (.kit/kit.py) crashes the checkpoint "
             "with a SyntaxError instead of naming the files")


def goal_cl85(w):
    s = w.suites or {}
    red = s.get("red") or []
    def has_step(suite):
        base = os.path.basename(suite).rsplit(".", 1)[0]
        return [p for p, d in w.posts.items() if p in w.live and str(d.get("status")) != "complete" and base in json.dumps(d)]
    missing = [x for x in red if not has_step(x)]
    data = "%d suites ran on main (%s); %d red: %s; %d red with no open step on the live board" % (
        s.get("ran", 0), (s.get("ref") or "")[:8], len(red), ", ".join(red) or "none", len(missing))
    if not s.get("finished") and s.get("ran"):
        data += " (the run did not finish: not a green main)"
    v = NOT if missing else WORKS if s.get("ran") and s.get("finished") else PARTLY
    return R("CL85", "\"If there's an error, why wouldn't the orchestrator automatically get a part that notices to fix "
             "it on first notice?\"", "every suite on main's tip, then: does each red one have an open step on the "
             "live board?", data, v, "" if v == WORKS else "a red suite on main has no step on the live board")


def goal_cl88(w):
    i = w.install or {}
    data = "install --runtime agy exit %s; .kit/hooks %s; .agents/hooks/kit %s; kit_config.py found at %s" % (
        i.get("rc"), "present" if i.get("kit_hooks_dir") else "absent", "present" if i.get("agents_hooks") else "absent",
        i.get("found") or "NOWHERE (%s)" % i.get("error", ""))
    v = WORKS if i.get("rc") == 0 and i.get("found") and not i.get("kit_hooks_dir") else \
        PARTLY if i.get("found") else NOT
    return R("CL88", "on Harmonize's layout (hooks under .agents/hooks/kit) the board commands find kit_config.py "
             "instead of looping on 'run install again'", "the real installer on an empty project for agy only, then "
             "the installed kit.py's lookup (Harmonize itself: the orchestrator's run)", data, v,
             "" if v == WORKS else "kit_config.py not found on an agy-only install")


def goal_cl89(w):
    causes = {}
    for r in w.redo:
        c = "%s: %s" % (r.get("fault") or "its own", r.get("kind") or "refused")
        causes.setdefault(c, []).append(r)
    twice = {c: rs for c, rs in causes.items() if len(rs) >= 2}
    designed = {d.get("cause"): d.get("post") for d in w.designed}
    on_board = {c: designed.get(c) for c in twice if designed.get(c) and designed.get(c) in w.posts}
    missing = sorted(c for c in twice if c not in on_board)
    wrong = [r for r in w.redo if BATCH.search(str(r.get("why") or "")) and "batch" not in str(r.get("kind") or "")]
    data = "%d redo rows on main, %d causes hit twice or more; %d have their step on the board, %d do not (%s); " \
           "%d of %d rows file a refused board write under another cause" % (
               len(w.redo), len(twice), len(on_board), len(missing),
               "; ".join("%s x%d%s" % (c, len(twice[c]), " -> %s missing" % designed[c] if designed.get(c) else "")
                         for c in missing) or "none", len(wrong), len(w.redo))
    v = WORKS if w.redo and not missing and not wrong else NOT if missing else PARTLY
    return R("CL89", "\"Isn't that literally a fucking failure if a session needs to redo stuff and waste tokens\": "
             "every redo logged with its cause, a cause seen twice becomes a step", "origin/main's redo log, its causes "
             "counted, each one hit twice looked up on the live board", data, v,
             "" if v == WORKS else "a cause hit twice has no step on the board (made on a web part's local copy only), "
             "and refused board writes are filed as conflicts with the trunk")


def goal_cl90(w):
    pinned = [c for c in w.calls if c["action"] in ("update", "set", "str_replace") and c["pinned"]]
    first = [c for c in pinned if not c["refused"]]
    vers = w.seen.get("versions") or {}
    recorded = [c for c in pinned if any(k.endswith("/" + str(c["doc"])) for k in vers)]
    data = "%d pinned write(s) to an existing post this session, %d accepted first time, %d refused; %d recorded " \
           "with the version the reply named" % (len(pinned), len(first), len(pinned) - len(first), len(recorded))
    v = WORKS if pinned and len(first) == len(pinned) and len(recorded) == len(pinned) else NOT if pinned else PARTLY
    return R("CL90", "a pinned update to an existing post goes through the first time", "this web session's own pinned "
             "writes to its post on the live board, from its transcript", data, v,
             "" if v == WORKS else "a pinned write to an existing post was refused")


def goal_cl91(w):
    by = {}
    for c in w.calls:
        by.setdefault(c["session"], []).append(c)
    rows = []
    for sid, cs in by.items():
        k = next((i for i, c in enumerate(cs) if c["action"] in ("update", "set") and c["pinned"] and not c["refused"]), None)
        rows.append((sid, k + 1 if k is not None else None, sum(1 for c in cs if c["refused"]),
                     sum(1 for c in cs if c["action"] in ("get", "list", "query") and not c["out_dir"])))
    worst = max((r[1] or 99 for r in rows), default=None)
    data = "%d session(s): ArtifactData calls until the post landed %s, refused %d, reads inline %d (CL91's bar: 7, was 29)" % (
        len(rows), ", ".join(str(r[1]) for r in rows) or "-", sum(r[2] for r in rows), sum(r[3] for r in rows))
    v = WORKS if rows and worst <= 7 and not any(r[3] for r in rows) else NOT if rows else PARTLY
    return R("CL91", "plain ArtifactData calls, a light guard, each session writes its own post pinned: a few calls "
             "instead of 29", "this web session's board calls from its transcript, start to its post on the board",
             data, v, "" if v == WORKS else "a session needs more than 7 board calls to land its post")


def goal_cl92(w):
    ms = [m for m in (w.merges or []) if m.get("after_cl92")]
    old = [m for m in (w.merges or []) if not m.get("after_cl92")]
    app_with = [(m["branch"], f) for m in ms for f in m["with_driver"] if f in APPEND]
    app_without = [(m["branch"], f) for m in ms for f in m["without"] if f in APPEND]
    code = [(m["branch"], f) for m in ms for f in m["with_driver"] if f not in APPEND]
    data = "%d real branches forked after the driver landed and touching the ledger or map-added, merged with " \
           "origin/main: append-file conflicts %d with the driver, %d without it; %d other files conflict (code, " \
           "refused as meant); %d older branches not counted (%d of their append files still conflict)" % (
               len(ms), len(app_with), len(app_without), len(code), len(old),
               sum(1 for m in old for f in m["with_driver"] if f in APPEND))
    v = NOT if app_with else WORKS if app_without else PARTLY
    return R("CL92", "\"no part redoes work for entries that are not code\": a conflict only in the ledger or the map's "
             "added things is merged by the kit", "origin/main merged into every real branch that changed those files "
             "(plain git merge, as a part does), with this session's driver and without", data, v,
             "" if v == WORKS else "the ledger or map-added still conflicts on a plain merge")


GOALS = [goal_cl67, goal_cl72, goal_cl83, goal_cl85, goal_cl88, goal_cl89, goal_cl90, goal_cl91, goal_cl92]


def run_all(w):
    return [g(w) for g in GOALS]


def table(rows):
    out = ["| step | goal | test run | data | verdict | fix step |", "|---|---|---|---|---|---|"]
    for r in rows:
        out.append("| %s |" % " | ".join(str(r.get(k) or "-").replace("|", "/").replace("\n", " ")
                                         for k in ("step", "goal", "test", "data", "verdict", "fix_step")))
    return "\n".join(out)


FIX_TRAIN = {"CL67": "board-data", "CL72": "board-data", "CL83": "green-main", "CL85": "green-main", "CL88": "green-main",
             "CL89": "green-main", "CL90": "green-main", "CL91": "green-main", "CL92": "green-main"}


def _kit_step_new(train, part, title, task):
    cmd = [sys.executable, "-I", os.path.join(DATA, ".kit", "kit.py"), "step", "new", "--train", train, "--part", part,
           "--title", title, "--task", task, "--no-after", "G2's fix steps each repair one landed step",
           "--keep-train", "a G2 fix step goes on the train of the step it repairs"]
    p = subprocess.run(cmd, cwd=DATA, capture_output=True, text=True, timeout=300)
    m = re.search(r"\"post\":\s*\"([^\"]+)\"", p.stdout) or re.search(r"\b(g2f-[\w-]+)", p.stdout + p.stderr)
    return m.group(1) if m else "FAILED: " + (p.stdout + p.stderr).strip()[-200:]


def existing_fix(posts, part):
    for pid, d in sorted((posts or {}).items()):
        if isinstance(d, dict) and (str(d.get("part") or "").upper() == part or pid.startswith(part.lower() + "-")):
            return pid
    return ""


def fix_steps(rows, posts=None, make=_kit_step_new):
    """One fix step per step whose goal fails (does not, made it worse, or partly with a named gap). Its part id is
    G2F-<step>: a step already on the board under that part is reused, so a second run makes none."""
    for r in rows:
        if r["verdict"] == WORKS or not r["fix"]:
            continue
        part = "G2F-" + r["step"]
        have = existing_fix(posts, part)
        if have:
            r["fix_step"] = have
            continue
        task = ("G2 goal test (scripts/review/g2_goal_tests.py): %s does not meet its goal on real data.\n\nGoal: %s\n"
                "Test: %s\nData: %s\nVerdict: %s\n\nFix: %s. Done when `python3 scripts/review/g2_goal_tests.py` says "
                "works for %s." % (r["step"], r["goal"], r["test"], r["data"], r["verdict"], r["fix"], r["step"]))
        r["fix_step"] = make(FIX_TRAIN.get(r["step"], "green-main"), part,
                             "%s on its goal: %s" % (r["step"], r["fix"][:90]), task)
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--fix-steps", action="store_true")
    ap.add_argument("--suite-log")
    ap.add_argument("--scratch")
    a = ap.parse_args(argv)
    w = World.real(a.suite_log, a.scratch)
    rows = run_all(w)
    if a.fix_steps:
        fix_steps(rows, board_posts()[0])
    print(json.dumps(rows, indent=1) if a.json else table(rows))
    return 0


if __name__ == "__main__":
    sys.exit(main())
