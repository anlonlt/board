"""kitcore.cli_main: the command line's dispatch, main() (P3.4b piece 23, from kit.py; its parser is kitcore/cli.py)"""
import contextlib
import json
import os
import re
import sys
import urllib.request
import urllib.parse
import urllib.error
from datetime import datetime, timedelta, timezone
from kitcore import (
    artifact as _artifact, board_facts as _board_facts, board_git as _board_git, board_store as _board_store,
    checkout as _checkout, cli as _cli, common as _common, compact as _compact, config_sync as _config_sync,
    doctor as _doctor, form as _form, goal_audit as _goal_audit, guide as _guide, index as _index,
    landing as _landing_core, launch as _launch, memory as _memory, posts as _posts, probe as _probe, queue_order as _queue_order,
    redo as _redo, resume as _resume_core, resume_cmd as _resume_cmd, resume_delta as _resume_delta,
    sessions as _sessions, state as _state, step_new as _step_new, steps as _steps,
)
from kitcore.landing import K


# CA4: the lines a read command prints when what it was asked for does not exist
NOT_FOUND = re.compile(r"^no (?:post|session_id) \S+ (?:in the copy|on )")


def lease_done(pid):
    """FL1: the board says this step is done (done, landed, complete): its file lease is dropped."""
    p = _posts._get_post(str(pid or "")) or {}
    return str(p.get("status") or "").strip().lower().startswith(("done", "landed", "complete", "closed", "merged"))


def lease_beat(post, paths=None):
    """FL1: a piece started (`sub --status doing --paths ...`) claims its files; any piece or checkpoint renews the
    step's lease (its heartbeat). The line said, "" when the step holds no lease and claims none."""
    from kitcore import land_claims as _lc
    try:
        if paths:
            return _lc.lease_text(K("ROOT"), post, paths=paths, done=lease_done)[1] + "\n"
        return ("lease %s: renewed\n" % post) if _lc.renew(K("ROOT"), post) else ""
    except Exception as e:  # noqa: BLE001 - said, never silent
        return "lease %s: NOT renewed: %s\n" % (post, e)


def heartbeat_said(age_min):
    """CA4: a lease's heartbeat in words: "heartbeat 3m ago", or "no heartbeat yet" (never `None`)."""
    return "heartbeat %sm ago" % age_min if age_min is not None else "no heartbeat yet"


def _logged_run(a, argv):
    """RL1: `done` / `land` run with their whole output kept (kitcore.runlog), the run named on its post."""
    from kitcore import runlog as _runlog
    pid = getattr(a, "post", "") or getattr(a, "job", "") or (
        "land-" + _posts._slug(a.branch, 50) if a.cmd == "land" and getattr(a, "branch", "") else "")
    os.environ["KIT_RUNLOG_IN"] = "1"
    try:
        rc, rec = _runlog.capture(K("ROOT"), a.cmd, lambda: main(argv), post=pid)
    finally:
        os.environ.pop("KIT_RUNLOG_IN", None)
    if rec.get("crash") is not None:
        raise rec["crash"]
    return rc


def _merged_rerun(cmd, post, db, word):
    """D34 (the owner, 2026-12-12: "Done and land both run kit from merged tree"): the exit code of `cmd post` run
    again with the kit of the step's branch merged on the trunk (kitcore/merged_kit.py), or None to go on here."""
    if db or (os.environ.get("KIT_TEST") and not os.environ.get("KIT_MERGED_KIT_TEST")):
        return None
    from kitcore import merged_kit, state as _st
    root, t = K("ROOT"), _common.trunk()
    p = _posts._get_post(post) or {}
    br = _st.post_branch(p) or ""
    g = lambda *x: _common.git(*x, cwd=root, timeout=120)  # noqa: E731
    g("fetch", "-q", "origin", t, *([br] if br and cmd == "land" else []))
    trunk_ref = "origin/" + t if g("rev-parse", "-q", "--verify", "origin/" + t).returncode == 0 else t
    if cmd == "done":
        tip = g("rev-parse", "HEAD").stdout.strip()
    else:
        ref = next((r for r in ("origin/" + br, br) if br and g("rev-parse", "-q", "--verify", r).returncode == 0), "")
        tip = g("rev-parse", ref).stdout.strip() if ref else ""
    try:
        got = merged_kit.run([cmd, post], root, trunk_ref, tip, word=word)
    except Exception as e:  # noqa: BLE001 - the re-run could not be set up: said, and this checkout's kit goes on
        print("kit: the merged tree's kit could not be set up (%s: %s): this checkout's kit runs it" % (type(e).__name__, e))
        return None
    return None if got is None else got[0]


def _said_refused(a, root):
    """D33 (the owner, 2026-12-12: "shouldn't every command have a systematic flag ?"): a kit command's `--said` is read
    as the guard reads it (kitcore/owner_order.py): '' when it stands (recorded in owner-asked.jsonl), else the refusal."""
    from kitcore import owner_order
    cmd = "kit.py %s" % a.cmd
    no = owner_order.refusal(a.said, cmd)
    if no:
        return "%s: NOT DONE: %s" % (cmd, no)
    owner_order.record(root, cmd, a.said, " ".join(sys.argv[1:]), os.environ.get("CLAUDE_SESSION_ID", ""))
    return ""


def main(argv=None):
    _resume_cmd._usage_self()
    _argv = sys.argv[1:] if argv is None else list(argv)
    if _argv and _argv[0] == "batch":  # CN1: every batch starts with a canary (.kit/canary.py, scripts/canary.py here)
        import subprocess as _sp
        here = os.path.dirname(os.path.abspath(K("__file__")))
        script = next((p for p in (os.path.join(here, "canary.py"), os.path.join(here, "..", "scripts", "canary.py"))
                       if os.path.isfile(p)), None)
        if not script:
            print("kit.py batch: .kit/canary.py is missing (install.py --update puts it there)")
            return 1
        return _sp.call([sys.executable, "-I", script] + _argv[1:])
    if _argv and _argv[0] == "usage":  # CL37: the usage ledger lives in its own script (installed as .kit/usage.py)
        import subprocess as _sp
        here = os.path.dirname(os.path.abspath(K("__file__")))
        script = next((p for p in (os.path.join(here, "usage.py"), os.path.join(here, "..", "scripts", "usage.py"))
                       if os.path.isfile(p)), None)
        if not script:
            print("kit.py usage: .kit/usage.py is missing (install.py --update puts it there)")
            return 1
        return _sp.call([sys.executable, "-I", script] + _argv[1:])
    ap = _cli.kit_parser(_resume_delta.ROLES, _board_facts.INTEGRATED_STATES, _artifact.WELCOME_RUNTIMES)   # P3.4b: the parser is kitcore/cli.py
    a = ap.parse_args(argv)
    if a.cmd == "resume":
        _common.read_only()                           # P3.2c: one refusal for every write resume's code might reach
    if a.cmd in ("done", "land") and not getattr(a, "bg", False) and not os.environ.get("KIT_RUNLOG_IN") \
            and os.environ.get("KIT_RUNLOG") != "off":
        return _logged_run(a, argv)                   # RL1: the whole output kept, one file per run
    # P3.7: Glossary CLI aliases resolve to their canonical subcommands (old words stay working; no wire-key changes).
    _cmd_aliases = {
        "job": "step",
        "track": "train",
        "tracks": "trains",
        "item": "sub",
        "blueprint": "carte",
        "playbook": "ledger",
        "inspect": "review",
        "inspected": "reviewed",
        "backup": "save",
    }
    a.cmd = _cmd_aliases.get(a.cmd, a.cmd)
    if a.config:
        K("configure")(a.config)
    elif os.path.exists(os.path.join(K("ROOT"), ".kit", "config.json")):  # an installed kit: <project>/.kit/kit.py
        K("configure")(os.path.join(K("ROOT"), ".kit", "config.json"))
    if a.cmd != "fresh" and not getattr(a, "db", None) and _board_git._platform_mod.has("board_io", "artifact_mcp"):
        _artifact.board_up("kit.py " + str(a.cmd))
    if a.cmd in ("start", "resume", "done", "probe") and not getattr(a, "db", None) and (
            not os.environ.get("KIT_TEST") or os.environ.get("KIT_HOOK_CHECK")):
        hl = _probe.hook_check(K("ROOT"))                 # P4.1b: hooks that did not load, said once a session
        if hl:
            print("\n".join(hl) + "\n", file=sys.stderr)
    if a.cmd in ("start", "resume") or (a.cmd == "artifact" and a.action == "read"):
        _common.stamp_read(K("ROOT"))                      # the fresh read every runtime's reply to the owner needs
    if a.cmd == "artifact" and a.action == "post":
        why = _common.stale_read(K("ROOT"))
        if why:
            print(why, file=sys.stderr)
            return 2
    if a.cmd == "probe":
        return _probe.cli(a, K("ROOT"))
    if a.cmd == "limits":
        from kitcore import limits as _limits
        return _limits.cli(a, K("ROOT"), cfg={"kit": _posts._kit_config()})
    if a.cmd == "fresh":
        sess = a.session
        if not sess and not sys.stdin.isatty():      # a SessionStart line of its own: Claude Code's payload on stdin
            try:
                sess = str((json.loads(sys.stdin.read() or "{}") or {}).get("session_id") or "") or None
            except (ValueError, OSError, AttributeError):
                sess = None
        lines, _ = _checkout.checkout_fresh() if a.again and (not _board_git._platform_mod.has("host", "cloud_vm")) else _checkout.checkout_fresh_once(session=sess)
        if lines:
            print("\n".join(lines))
        sys.stdout.flush()
        _compact.start_fetch_board()                                # P3.2c: the board's git copy, which resume no longer fetches
        return 0
    if a.cmd == "start":                                   # P3.2b: the setup resume no longer makes, then the brief
        role = a.role or (os.environ.get("KIT_ROLE") or "").strip().lower() or "orchestrator"
        role = role if role in _resume_delta.ROLES else "orchestrator"
        a.role = role
        rc = _config_sync._startup_guard(a, _config_sync.mirror_dir(a))
        if rc:
            return rc
        if not a.db:                                       # P3.2c: the fetches resume no longer makes (once a session)
            try:
                fl, _ = _checkout.checkout_fresh_once(session=a.session)
            except Exception as e:  # noqa: BLE001 - M15: said, never swallowed
                fl = ["## FIRST: the check that this checkout is on the newest code failed: %s" % e]
            if fl:
                print("\n".join(fl) + "\n")
            note = _compact.start_fetch_board()
            if note:
                print("(%s)" % note)
        try:                                               # O5c: the first carte where install never ran (web)
            from kitcore import blueprint as _bp
            _bp.draw_if_missing()
        except Exception:  # noqa: BLE001 - never fails a start
            pass
        if not a.db:
            try:                                           # O5b: the debt by platform resume reads, fetched here
                from kitcore import landing as _ld
                _ld.platform_owed_fetch()
            except Exception:  # noqa: BLE001 - never fails a start
                pass
        try:
            lines = _resume_cmd.start_setup(_config_sync.mirror_dir(a), role, post=a.post, db_path=a.db, cli=a.cli, session=a.session)
        except _config_sync.PartStop as e:
            print("STOP: do not start the work. %s" % e)
            return 4
        if lines:
            print("\n".join(lines).rstrip("\n") + "\n")
        if not a.db:                                       # P3.4e: what tier 1 and tier 2 found, posted for the owner
            _probe.post_pending(K("ROOT"), session=a.session)
        brief = _resume_cmd.resume_brief(_config_sync.mirror_dir(a), role, post=a.post, db_path=a.db)
        print(brief, end="")
        if role == "part" and a.post and not a.db:         # P3.2c: CL87's measure, of what a part reads first now
            _resume_cmd.record_first_resume(a.post, brief)
        dl = _resume_delta.start_delta(_config_sync.mirror_dir(a), role, db_path=a.db, cli=a.cli)
        if dl:
            print("\n" + dl, end="")
        print("\n(the whole: `python3 -I .kit/kit.py resume --role %s%s`)" % (role, " --post %s" % a.post if a.post else ""))
        return 0
    if a.cmd == "resume" and getattr(a, "brief", False):   # P3.2: the baton reads only: no fetch, no stale gate
        print(_resume_cmd.resume_brief(_config_sync.mirror_dir(a), a.role or "orchestrator", post=a.post, db_path=a.db), end="")
        return 0
    if a.cmd == "resume" and not getattr(a, "db", None):
        # CL53, P3.2c: before anything else, whether this checkout is on the newest code; resume only looks (`start`
        # and SessionStart's `fresh` fetch and move)
        try:
            lines = _checkout.checkout_look(session=getattr(a, "session", None))
        except Exception as e:  # noqa: BLE001 - M15: said, never swallowed (the rest of resume still runs)
            lines = ["## FIRST: the check that this checkout is on the newest code failed: %s" % e]
        if lines:
            print("\n".join(lines) + "\n")
    m = _config_sync.mirror_dir(a)
    if a.cmd in _config_sync.STALE_GATED and not getattr(a, "db", None):   # --db: a named database, not the Artifact's copy
        # CL91: what the session's reads saved goes into the local copy first; then, if this copy was not read lately,
        # the one board read to make (filtered, bounded, to files), and this command again
        if _board_git.artifact_scope_refusal():          # P1.4 Case 6: the scope refusal, in its own words, never a traceback
            return print(_board_git.artifact_scope_refusal(), file=sys.stderr) or 2
        if _board_git.artifact_here() and _artifact._read_files():
            with contextlib.suppress(_config_sync.Conflict, OSError, ValueError, urllib.error.URLError):
                _artifact.artifact_ingest()
        why = _artifact.stale_copy()
        if why:
            if a.cmd == "resume" and getattr(a, "role", "") == "part" and getattr(a, "post", None):
                # a part starts before its board is read here: its task is in git, and how to read the board is in how it works
                print("\n".join(_steps.part_prompt(a.post, {})) + "\n\n## The board here")
            try:
                calls = _artifact.read_calls()
            except Exception:
                calls = []
            print("READ FIRST: %s. Make these %d %s call(s), exactly as printed (filtered, to files):\n" % (
                why, len(calls), _board_store.WRITE_TOOL))
            print(_artifact.calls_text(calls, "this command again (it takes what they saved into the local copy; "
                                    "KIT_STALE_OK=1 reads the old copy anyway)."), end="")
            return 3
    if a.cmd == "resume":
        rc = _config_sync._startup_guard(a, m)                     # M15: no git or no board here is said, and the command stops
        if rc:
            return rc
        if a.check:                                   # RA1: resume's accountability check, read-only
            bad = _step_new.resume_check(_compact._load_board_docs(m, db_path=a.db)[0])
            print("resume --check: %s" % ("%d line(s) of resume are false against git:\n" % len(bad) + "\n".join(
                "- " + x for x in bad) if bad else "every open step agrees with git"))
            return 1 if bad else 0
    if a.cmd == "init":
        msg = _artifact.init(m); print(msg)
        return 1 if msg.startswith("FAILED") else 0
    if a.cmd == "push":
        r = _common.git("push", "-u", "origin", K("BRANCH"), cwd=m)
        print((r.stdout + r.stderr).strip() or "pushed"); return r.returncode
    if a.cmd == "sync":
        with _artifact._sync_lock(m):
            r = _config_sync.sync(m, a.dir, a.at, a.full)
            print("sync %s: posts %d written, %d removed; comments %d new, %d changed, %d removed" % ((a.at,) + r))
            if a.commit:
                print(_resume_cmd.commit(m, "kit sync %s%s" % (a.at, " (full)" if a.full else "")))
        return 0
    if a.cmd == "mirror-sync":
        if a.worker:
            return _board_git.mirror_sync_worker(m)
        if not a.final:
            _board_git.mirror_sync_soon(db_path=a.db)
            print("mirror-sync: queued (debounced, in the background; log .kit/run/mirror-sync.log)")
            return 0
        if not _board_git._ms_enabled():
            print("mirror-sync: off here (KIT_MIRROR_SYNC=0, a test run, or mirror.auto false)")
            return 0
        res = _board_git.mirror_sync_now(m, db_path=a.db, no_cards=True if a.no_cards else None)
        _board_git._ms_record(res, quiet=True)
        print("mirror-sync: %s%s" % ("" if res.get("ok") else "NOT DONE: ", res.get("why")))
        return 0                                   # never blocks the caller on the network; the line says it
    if a.cmd == "sync-db":
        at_val = a.at or _config_sync.zstamp(datetime.now(timezone.utc))
        with _artifact._sync_lock(m):
            r = _config_sync.sync_db(m, db_path=a.db, at=at_val, full=a.full, with_blobs=a.with_blobs, no_cards=a.no_cards)
            print("sync-db %s: posts %d written, %d removed; comments %d new, %d changed, %d removed" % ((at_val,) + r))
            if a.commit:
                print(_resume_cmd.commit(m, "kit sync-db %s%s" % (at_val, " (full)" if a.full else "")))
        return 0
    if a.cmd == "leader":
        if a.action in ("claim", "heartbeat"):
            res = _board_git.leader_claim(m, session_id=a.session, active_parts=a.active_parts, push=not a.no_push)
            if not res.get("ok"):
                print(res["error"])
                return 1
        elif a.action == "release":
            res = _board_git.leader_release(m, push=not a.no_push, mine=(a.session or _sessions.whoami() or "") if a.mine else None)
            if a.mine and not res.get("released"):
                print("leader: %s" % res.get("note"))
                return 0
        elif a.action == "turn":
            res = _board_git.leader_turn(m, session=a.session, push=not a.no_push)
            print("leader turn: %s%s" % (res.get("action"), (" (%s)" % res["note"]) if res.get("note") else ""))
            if res.get("push_error"):
                print("leader: NOT pushed: %s" % res["push_error"])
            return 0
        elif a.action == "state":
            st = _board_git.artifact_sync_state(m)
            st = dict(st, role=_board_git._platform_mod.caps(None, probe_local_board=False)["leader"], active=bool(st["leader"].get("active")),
                      local_running=[p for p, _ in st["local_running"]])
            print(json.dumps(st, ensure_ascii=False, default=str))
            return 0
        elif a.action == "synced":
            res = _board_git.leader_synced(m, sig=a.sig if a.sig is not None else _board_git.artifact_sync_state(m)["sig"], push=not a.no_push)
        else:
            res = _board_git.read_leader(m, fetch=a.fetch)
        if res.get("push_error"):
            print("leader: NOT pushed to origin/%s: %s" % (K("BRANCH"), res["push_error"]))
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=1))
        elif res.get("active"):
            print("leader: local (%s on %s, %s, ttl %dm; web runs subordinate git-only, Artifact sync paused)" % (
                res.get("platform") or "local", res.get("device") or "?", heartbeat_said(res.get("age_min")),
                res.get("ttl_minutes") or _board_git.LEADER_TTL_MIN))
        elif res.get("artifact_sync_due"):
            print("leader: none (local released %s; Artifact sync due)" % (res.get("released_at") or "?"))
        elif res.get("stale"):
            print("leader: stale (local %s > %dm ttl; web may resume Artifact sync)" % (
                heartbeat_said(res.get("age_min")), res.get("ttl_minutes") or _board_git.LEADER_TTL_MIN))
        else:
            print("leader: none (single/web mode)")
        return 0
    if a.cmd == "carte":
        return _memory._carte_cmd(a)
    if a.cmd == "where":
        from kitcore import memory_router
        return memory_router.where_cmd(a)
    if a.cmd == "whoami":
        print(_sessions.whoami(a.name))
        return 0
    if a.cmd == "branches":
        out, rc = _sessions.merged_branches(delete=a.delete)
        print(out)
        return rc
    if a.cmd == "web-env":
        out, rc = _artifact.web_env_cmd(a.action, a.env_id)
        print(out)
        return rc
    if a.cmd == "attach":
        out, rc = _artifact.attach_repo(a.repo, clone=not a.no_clone)
        print(out)
        return rc
    if a.cmd == "doctor":
        out, rc = _doctor.doctor(m, db_path=a.db, fix=a.fix)
        print(out)
        return rc
    if a.cmd == "ledger":
        led = _memory._load_ledger_mod()
        if led is None:
            print(json.dumps({"error": "ledger.py not found in .kit/ or kit/"}))
            return 1
        mdir = _artifact._resolve_memory_dir()
        if a.action == "init":
            res = led.init_ledger(mdir)
        elif a.action == "migrate":                      # LF2: one file per entry, members on the entries
            res = led.migrate(mdir)
        elif a.action == "number":                       # LF2: land's numbering, by hand (land runs it on its merge)
            res = {"ok": True, "numbered": led.number_pending(mdir)}
        elif a.action == "show":
            if a.role:
                lines = led.format_resume(mdir, a.role, kit_root=K("ROOT"))
                print("\n".join(lines).strip() or "(empty ledger for role %s)" % a.role)
                return 0
            entries = led.load_entries(mdir, kit_root=K("ROOT"))
            if a.target:                                   # P4.1 step 5: the brief's one command for a title not shown
                want = {x.strip().upper() for x in re.split(r"[,\s]+", a.target) if x.strip()}
                entries = [e for e in entries if str(e.get("id") or "").upper() in want
                           or str(e.get("uid") or "").upper() in want]        # LF2: the id it was written under
                if not entries:
                    print("No ledger entry %s: `python3 -I .kit/kit.py ledger show` lists them all." % a.target)
                    return 1
                if not a.as_json:
                    print("\n".join(led.render_ledger(entries).split("\n")[5:]).strip())
                    return 0
            if a.as_json:
                print(json.dumps(entries, indent=2, ensure_ascii=False))
            else:
                print(led.render_ledger(entries) if entries else "(empty ledger)")
            return 0
        elif a.action in ("observe", "decide"):
            kind = "decision" if a.action == "decide" else a.kind
            summary = a.summary or a.target or ""
            from kitcore import memory_router as _router     # RG1: the router's question first, its store written
            planned = a.post if kind == "rule" else ""        # DY1: a rule planned onto the step that writes its check
            store, job = _router.pick("rule", post="" if planned else a.post, check=a.enforced_by or planned,
                                      topic=a.topic or a.theme, force=a.rule, db_path=a.db)
            if store == "context":
                ok, cid = _router.save_context(job, a.quote or summary, db_path=a.db)
                print(_router.context_line(job, cid) if ok else
                      "NOT saved: the board did not take the context comment on %s (is the board server running?)" % job)
                return 0 if ok else 1
            res = _memory.observe_rule(led, mdir, summary, kind, a)
            if res.get("refused"):                       # its first line names the conflicts, never buried in JSON
                print(res["error"])
                return 1
        elif a.action == "fix":                          # M10: one fix, its kind
            res = led.record_fix(mdir, a.theme or a.kind if a.kind != "observation" else a.theme, a.summary or a.target or "", a.source, quote=a.quote)
        elif a.action == "kinds":
            st = _memory.design_steps(a.db)
            res = {"fixes": led.fix_kinds(mdir, kit_root=K("ROOT"), steps=st, root=K("ROOT")), "rules": led.owner_rules(mdir, kit_root=K("ROOT"), steps=st, root=K("ROOT")),
                   "decisions": [{"id": d["id"], "summary": d["summary"], "check": d["check"], "files": d["files"]} for d in led.decisions(mdir, kit_root=K("ROOT"))]}
        elif a.action == "scan":
            res = _memory.scan_fix_commits(since=a.since or None)
        elif a.action == "design":
            res = _memory.plan_design(a.target or a.theme, post=a.post, train=a.train, db_path=a.db, check=a.design_check,
                              breaks=a.design_breaks)
        elif a.action == "distil":
            res = {"clusters": led.distil_candidates(mdir, min_cluster=a.min_cluster)}
        elif a.action == "propose":
            sub_ids = [x.strip() for x in a.subsumes.split(",") if x.strip()]
            res = led.propose_principle(mdir, a.summary or a.target or "", sub_ids, scope=a.scope, theme=a.theme, widen=a.widen,
                                        keeps=[x.strip() for x in a.keeps.split(",") if x.strip()], not_for=a.not_for, refines=a.refines)
        elif a.action == "broke":
            res = led.broke(mdir, a.target or "", a.source)
        elif a.action == "group":                        # DS1: themes hold principles, principles hold rules
            from kitcore import grouping as _grouping
            return _group_cmd(_grouping, mdir, a)
        elif a.action in ("veto", "confirm") and re.match(r"^G\d+$", str(a.target or "")):   # DS1: a grouping change
            from kitcore import grouping as _grouping
            why = _memory._not_his_yes(m, a.by, db_path=a.db) if a.action == "confirm" else ""
            res = {"ok": False, "error": why} if why else _grouping.answer(
                mdir, a.target, "kept" if a.action == "confirm" else "vetoed", by=a.by, why=a.because)
        elif a.action == "veto":                         # P4.1: the owner's no to a proposed principle, final
            from kitcore import distil as _distil
            res = _distil.veto(mdir, a.target or "", by=a.by)
        elif a.action == "confirm":
            why = _memory._not_his_yes(m, a.by, db_path=a.db)
            res = {"error": why} if why else led.confirm_principle(mdir, a.target or "", a.by, summary=a.summary or None)
        else:   # check
            res = led.check_ledger(mdir, root=K("ROOT"))
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 1 if res.get("error") or res.get("ok") is False else 0
    if a.cmd == "compact":
        print(_compact.compact_memory(days=a.days, dry_run=a.dry_run, board=False if a.no_board else None))
        return 0
    if a.cmd == "report":
        print(_compact.report_metrics(m, db_path=a.db), end="")
        return 0
    if a.cmd == "portfolio":
        txt = _compact.portfolio_summary(config_path=a.portfolio_config, roots=a.roots)
        print(txt, end="" if txt.endswith("\n") else "\n")
        return 1 if txt.startswith("portfolio: pass ") else 0  # CA4: nothing to read is a failure (R8)
    if a.cmd == "status":                                # W1: the owner's view, in his words (no model call, reads only)
        from kitcore import owner_view as _owner_view
        if a.agent:
            print(_resume_cmd.resume_brief(m, a.agent, db_path=a.db), end="")
            return 0
        posts = _steps._all_posts(a.db) or (_compact._load_board_docs(m, db_path=a.db)[0] if not a.db else {})
        if not posts:                                   # no board server and no git copy: say how to get one
            print("status: no board here: no board server answers at %s and no git copy of the board was found; start "
                  "it with `python3 -I .kit/web_takeover.py` (a web session) or `./.kit/up` (a computer), or fetch its "
                  "copy with `python3 -I .kit/kit.py start`" % _board_store.local_board_url(repo_root=K("ROOT")))
            return 1
        run = _common.run_dir(K("ROOT"))
        since = _owner_view.last_seen(run) if a.since_last else None
        print("\n".join(_owner_view.status_lines(posts, since=since)))
        if a.since_last:
            _owner_view.mark_seen(run)
        return 0
    if a.cmd == "prefs":                                 # W3: his ways, per platform, asked once
        from kitcore import owner_view as _owner_view
        plat = a.platform or _board_git._platform_mod.detect()
        if a.action == "set":
            vals = dict(v.split("=", 1) for v in a.values if "=" in v)
            ok, msg = _owner_view.prefs_set(plat, **vals)
            print(msg)
            return 0 if ok else 2
        print("\n".join(_owner_view.prefs_lines(plat)))
        return 0
    if a.cmd == "queue" and a.gate:                     # CL62: what the orchestrator's Stop hook asks
        allp = _steps._all_posts(a.db)
        allc = _steps._all_comments(a.db)
        txt = "\n\n".join(x for x in (_queue_order.unacted_refusal(_queue_order.unacted_reviews(allp, allc, _queue_order.trunk_messages())),
                                        _queue_order.start_now_refusal(_queue_order.start_now_unlaunched(allp)), _resume_delta.design_gate("stop")) if x)
        print(txt or "OK: every start-now step is launched or held, every review finding acted on.")
        return 1 if txt else 0
    if a.cmd == "acted":
        r = _queue_order.acted(a.review_id, a.how, db_path=a.db)
        print(json.dumps(r, ensure_ascii=False))
        return 0 if r.get("ok") else 1
    if a.cmd == "hold":
        r = _queue_order.hold(a.post, why=a.why, release=a.release, url=a.board_url, token=a.token)
        if not r.get("ok"):
            print("Not held: %s" % r.get("error"))
            return 1
        print("released: %s goes back in the queue" % a.post if a.release else
              "held: %s (%s); resume, the queue and the board show it" % (a.post, (r["data"].get("held") or {}).get("why")))
        if r.get("post_calls"):
            print(r["post_calls"], end="")
        return 0
    if a.cmd == "link":
        r = _launch.outside_link(a.post, a.url, a.token, hours=a.hours)
        if r.get("error"):
            print(r["error"])
            return 1
        print(r["link"] + (("\nWarning: " + r["warning"]) if r.get("warning") else ""))
        return 0
    if a.cmd == "queue":
        if not a.runner and not a.for_owner:          # R6: the steps, ranked, each place with its why
            posts = _steps._all_posts(a.db)
            fl = _board_facts.facts_lines(_board_facts.follow_facts(posts, _board_facts._alive_for()))    # BT1: a dead session is never counted running
            print(_queue_order.queue_text(posts), end="")
            if fl:
                print("\n".join(fl))
            qcards = _doctor.queue_cards(m, db_path=a.db, unblocked_only=a.unblocked)
            if not qcards.endswith(": 0 open cards"):
                print("\n# Cards for a runner or a person\n" + qcards)
            return 0
        print(_doctor.queue_cards(m, runner=a.runner, for_owner=a.for_owner, db_path=a.db, unblocked_only=a.unblocked))
        return 0
    if a.cmd == "find":                                 # P4.1b: search everywhere before saying it is absent
        from kitcore import find as _find
        res = _find.find(a.words)
        led = _memory._load_ledger_mod()              # the ledger by its words: summary and learned keywords
        if led is not None and res.get("phrase"):
            mdir = _artifact._resolve_memory_dir()
            res["hits"] += [("the ledger (summary and keywords)", "%s: %s" % (e["id"], e["summary"]))
                            for e in led.search(led.load_entries(mdir, kit_root=K("ROOT")), res["phrase"])]
            res["searched"].append("the ledger (summary and keywords)")
        print(_find.find_text(res))
        return 0 if res["hits"] else 1
    if a.cmd == "stage":                                # V1a: a stage task's start (or end) on the post; RS1: its substeps
        from kitcore import stages as _stages
        rc, res = _stages.record(a.post, a.name, substep=a.substep, done=a.done)
        print(json.dumps(res))
        return rc
    if a.cmd == "pick":                                 # the one board command asks lead or part (kit/up)
        from kitcore import pick as _pick
        rc, said = _pick.pick(K("ROOT"), _steps._all_posts(a.db), out=a.out)
        print(said)
        return rc
    if a.cmd == "parity":                               # O5/O7 (R1j): the runtimes side by side; where a step could run
        from kitcore import runtime_posts as _rp, platform as _pl
        if a.suggest is not None:
            needs = [x.strip() for x in a.suggest.split(",") if x.strip()]
            got = _pl.suggest_runner(needs, busy=a.busy)
            print("\n".join("- %s: %s" % g for g in got) or "no platform meets %s (known needs: %s)" % (
                ", ".join(needs), ", ".join(sorted(_pl.NEEDS))))
            return 0 if got else 1
        print(_rp.parity_table())
        rt = _pl.matrix_row()
        dead = _rp.never_ran(rt)
        print("\nHook rows never run on %s on this computer (O5e): %s" % (
            rt, "; ".join("%s %s" % d for d in dead) if dead else "none"))
        return 1 if _rp.parity_gaps() else 0
    if a.cmd == "gates":                                # GC1: each gate's cost against its catches
        from kitcore import gate_cost as _gc
        print(_gc.gates_text(_gc.measure(K("ROOT"), log=_landing_core.lands_log())))
        return 0
    if a.cmd == "fix-claim":                            # GC1: a bug fix claimed once (claims/fix/<key>.json)
        from kitcore import land_claims as _lc
        if a.list or not a.key:
            rows = _lc.fix_lines(K("ROOT"))
            print("\n".join(["fix claims: %d open" % len(rows)] + rows))
            return 0
        rc, txt = _lc.fix_claim_text(K("ROOT"), a.key, why=a.why, release_it=a.release)
        print(txt)
        return rc
    if a.cmd == "lease":                                # FL1: a step claims the files it changes (claims/lease/<post>.json on board-mirror)
        from kitcore import land_claims as _lc
        if not a.list and not a.post:
            print("lease: name the step's post (or --list)")
            return 1
        rc, txt = _lc.lease_text(K("ROOT"), a.post, paths=a.paths, mode="shared" if a.shared else "exclusive",
                                 release_it=a.release, show=a.list, done=lease_done)
        print(txt)
        return rc
    if a.cmd == "search":
        print(_resume_cmd.search_all(a.query, db_path=a.db, limit=a.limit))
        return 0
    if a.cmd == "step":
        if a.action == "new":
            if not a.train or not a.part:
                print(json.dumps({"error": "step new needs --train and --part"}))
                return 2
            task = a.task
            if a.task_file:
                with open(a.task_file, encoding="utf-8") as fh:
                    task = fh.read()
            res = _step_new.step_new(a.train, a.part, a.title or a.part, task=task, parent=a.parent, sources=a.source,
                           model=a.model, review=not a.no_review, db_path=a.db, cli=a.cli, board=a.board, keep_whole=a.keep_whole, keep_train=a.keep_train,
                           damage=a.damage, after=a.after, kind=a.kind, no_after=a.no_after, milestone=a.milestone)
        elif a.action == "open":
            res = {"steps": _index.step_open(a.db)}
        elif a.action == "find":
            res = _step_new.step_find(a.part or a.post, a.train, db_path=a.db)
        elif not a.post:
            res = {"error": "step %s needs a post id" % a.action}
        elif a.action == "differs":
            res = _index.step_differs(a.post, a.task, db_path=a.db)
        elif a.action == "start":
            res = _step_new.step_start(a.post)
        elif a.action == "drop":
            res = _step_new.step_drop(a.post, db_path=a.db)
        elif a.action == "prompt":     # CL54: the prompt generated from the post, committed (agy, a step done by hand)
            p = _posts._get_post(a.post, db_path=a.db)
            res = _steps.sync_step_prompt(a.post, p, cli=a.cli) if isinstance(p, dict) else {"error": "no post %s" % a.post}
            res["post"] = a.post
        elif a.action == "gate":
            why = _board_facts.step_gate(a.post, db_path=a.db)
            res = {"post": a.post, "ok": not why, "why": why}
        else:
            res = _board_facts.step_complete(a.post, db_path=a.db, cli=a.cli)
        print(json.dumps(res, ensure_ascii=False))
        bad = res.get("error") or res.get("ok") is False
        if not bad and a.action in ("new", "start", "complete", "drop") and not res.get("artifact_write"):
            _board_git.mirror_sync_soon(db_path=a.db)         # CL16: the git copy follows every step change
        return 1 if bad else 0
    if a.cmd == "sections":
        print(_posts.sections(db_path=a.db))
        return 0
    if a.cmd == "sessions":
        if a.action == "show":
            rec = _board_facts.web_record()
            print(json.dumps(rec, indent=1) if rec else "no list_sessions record under %d min old: %s" % (_board_facts.LIFE_MIN, _board_facts.WEB_CHECK))
            return 0
        try:
            text = open(a.file, encoding="utf-8").read() if a.file else sys.stdin.read()
        except OSError as e:
            print("sessions record: cannot read %s (%s): nothing written" % (a.file, e))
            return 1
        rc, msg = _board_facts.sessions_record(text)
        print(msg)
        return rc
    if a.cmd == "permission-mode":
        print(_steps.permission_mode())
        return 0
    if a.cmd == "sub":
        res = _guide.subtask(a.post, a.title, a.status, was=a.was, db_path=a.db, why=a.why, known=a.known)
        print(json.dumps(res, ensure_ascii=False))
        if not res.get("error") and a.status in ("doing", "done"):
            print(lease_beat(a.post, getattr(a, "paths", None)), end="")
        if not res.get("error") and a.status == "done":       # D27: what done would refuse, said now, not at done
            for ln in _guide.unchecked_now(a.post, db_path=a.db):
                print("check: " + ln)
        if not res.get("error") and a.status == "done" and _board_git.artifact_here() and not a.db:
            # the owner, 2026-12-01: a finished piece is on the board at once, never only in this copy until `done`
            try:
                print(_artifact.artifact_post(a.post)[0], end="")
            except Exception as e:  # noqa: BLE001 - said, never silent
                print("NOT SENT: %s: run `python3 -I .kit/kit.py artifact post %s`" % (e, a.post))
        return 1 if res.get("error") else 0
    if a.cmd == "checkpoint":
        res = _guide.checkpoint(post=a.post_id or a.post, message=a.message, push=(a.push or bool(a.post_id)) and not a.no_push,
                         quiet=a.quiet, on_step_branch=a.on_step_branch, stamp=bool(a.post_id))
        if not a.quiet:
            print(json.dumps(res, ensure_ascii=False))
        if res.get("ok") and a.post_id:
            print(lease_beat(a.post_id), end="")
        return 0 if res.get("ok") else 1
    if a.cmd == "form":
        rc, msg = _form.form(a.post, doing=a.doing, db_path=a.db)
        print(msg)
        return rc
    if a.cmd == "goal-test":
        rc, res = _goal_audit.goal_test(a.post, db_path=a.db, record=not a.no_record)
        print(_goal_audit.goal_test_text(a.post, res))
        return rc
    if a.cmd == "audit":
        if a.fill:                                     # SL1: --query (optional), the classes and tests, then --save
            if a.query:
                rc, msg = _goal_audit.audit(a.post, a.query, db_path=a.db)
                print(msg)
                if rc:
                    return rc
            rc, msg = _goal_audit.fill(a.post, a.change, a.helper, a.out, a.rest, a.test)
            print(msg)
            if rc or not a.save:
                return rc
        rc, msg = _goal_audit.audit(a.post, [] if a.fill else a.query, save=a.save, db_path=a.db)
        print(msg)
        return rc
    if a.cmd == "reds":                               # the owner, 2026-12-12: which tests cause red the most
        from kitcore import reds as _reds
        rows = _reds.read(K("ROOT"), _steps._all_posts(None))
        print(json.dumps(rows, ensure_ascii=False) if a.json else _reds.text(rows, a.top))
        return 0
    if a.cmd == "runlog":                             # RL1: a done or land run's whole output, from any clone
        from kitcore import runlog as _runlog
        if a.post:
            ids = _runlog.of_post(K("ROOT"), a.post)
            print("\n".join(ids) if ids else "runlog: no run of %s here or on origin" % a.post)
            return 0 if ids else 1
        if not a.id:
            print("runlog: name a run's id, or --post <post>")
            return 2
        text, where = _runlog.read(K("ROOT"), a.id)
        if not text:
            print("runlog: no run %s here or on origin (%s%s)" % (a.id, _runlog.REF, a.id))
            return 1
        print("# run %s (%s)\n%s" % (a.id, where, text), end="")
        return 0
    if a.cmd == "done":
        rc = _config_sync._startup_guard(a, m)                         # M15: no git or no board is said, never "no such post"
        if rc:
            return rc
        if a.bg:
            return _board_facts._bg_start("done", a.post)
        again = _merged_rerun("done", a.post, a.db, "NOT READY")      # D34: the merged tree's kit runs it
        if again is not None:
            return again
        try:
            rc, msg = _goal_audit.done(a.post, db_path=a.db)
        except Exception as e:  # noqa: BLE001 - D34: the kit's own crash is NOT READY, said, never a pass
            rc, msg = 1, "NOT READY: %s\n  fix: the kit's code crashed: %s: %s" % (a.post, type(e).__name__, e)
        _landing_core.bg_record("done", a.post, rc, msg)   # BG1: only in a detached run
        print(msg)
        if rc == 0 and not a.db:                           # FL1: a done step's files are free at once, not at expiry
            from kitcore import land_claims as _lc
            if any(c.get("post") == a.post for c in _lc.leases(K("ROOT"), fetch=None)):
                print("lease %s: %s" % (a.post, "released" if _lc.release_lease(K("ROOT"), a.post) else
                                        "NOT released (%s); it ends at its expiry" % (_lc.PUSH_ERR[0] or "refused")))
        if os.environ.get("KIT_ROLE", "").strip().lower() == "orchestrator":   # P3.2b: activity renews the lease
            print("\n".join(_resume_cmd.lease_lines(m)))
        if _board_git.artifact_here() and not a.db:
            # NL1: done sends its own post: its one write is the last thing it prints, never a "post, then done again"
            try:
                print("\n" + _artifact.artifact_post(a.post)[0], end="")
            except Exception as e:  # noqa: BLE001 - said, never silent
                print("NOT SENT: %s: run `python3 -I .kit/kit.py artifact post %s`" % (e, a.post))
        if rc == 0:
            _board_git.mirror_sync_soon(db_path=a.db)         # CL16
        return rc
    if a.cmd == "pair":
        rc, msg = _posts.pair(a.post, answer=a.answer, db_path=a.db)
        print(msg)
        return rc
    if a.cmd == "review":
        if not a.post and not a.train:
            print("kit.py review <post> | --train <train>")
            return 2
        if a.session_id and (a.post or a.train):
            # a train review's session goes on its train's post (_train-<train>), never on a step's post (2026-11-30: three
            # train reviews were recorded on the train's newest post)
            target = a.post if a.post and not a.train else "_train-" + a.train
            ok = _steps._board_write("update", "posts", target, {"review_started": _steps._now_z(), "review_session": a.session_id})
            print("review of %s: %s" % (target, "started (session %s)" % a.session_id if ok else "NOT RECORDED: the board did not take it"))
            return 0 if ok else 1
        rc, msg = _goal_audit.review(a.post, train=a.train, dry_run=a.dry_run, force=a.force, db_path=a.db, cli=a.cli)
        print(msg)
        return rc
    if a.cmd == "artifact":
        if not _board_git._platform_mod.has("board_io", "artifact_mcp") and not os.environ.get("KIT_ARTIFACT_ON_COMPUTER"):
            # CL51 / R5: the Artifact is Claude Code web's alone (PLATFORM_RULES['artifact_steps'])
            print("not on a computer: the Artifact is the Claude Code web session's. Here the local board is the board "
                  "(the git copy, board-mirror, carries it).")
            return 2
        if a.action == "where":
            # the kit-cards agent wrote Harmonize's top-level posts/_dashboard from the kit repo (prefix ignored)
            b = _board_git.attached_board()
            if not b:
                print("no Artifact board here (no kit.artifact and no claude.ai board_url)")
                return 1
            print("url %s\nprefix %s\nposts %sposts\ncomments %scomments" % (b["url"], b["prefix"] or "(none)",
                                                                       b["prefix"], b["prefix"]))
            return 0
        try:
            if a.action == "post":
                if not a.args:
                    print("kit.py artifact post <post id>... [--again]")
                    return 2
                txt, _ = _artifact.artifact_posts(a.args, url=a.board_url, token=a.token, again=a.again)   # CB1: one batch
                print(txt, end="")
                return 1 if txt.startswith("REFUSED TWICE") else 0
            if a.action == "read":
                if _artifact._read_files():
                    r = _artifact.artifact_ingest(url=a.board_url, token=a.token)
                    print("Read into the local copy: %d taken, %d merged field by field (changed here too)." % (
                        r["taken"], r["merged"]))
                    print(_artifact.drops_text(r.get("drops")), end="")
                    return 0
                print(_artifact.calls_text(_artifact.read_calls(token=a.token), "`python3 -I .kit/kit.py artifact read` again (it takes "
                                                            "what they saved into the local copy)."), end="")
                return 0
        except (_config_sync.Conflict, urllib.error.URLError, OSError) as e:
            print("artifact %s: NOT DONE (%s)" % (a.action, e))
            return 1
        return 0
    if a.cmd == "reconcile":
        try:
            with _artifact._sync_lock(m) if os.path.isdir(m) else contextlib.nullcontext():
                r = _board_git.reconcile(m, url=a.board_url, token=a.token, branch=a.branch, db_path=a.db, push=not a.no_push)
        except (_config_sync.Conflict, urllib.error.URLError, OSError) as e:
            print("reconcile: NOT DONE (%s); the board here is unchanged." % e)
            return 1
        print("Board vs git: %s; %d from git (newer there), %d new from git, %d kept from here (newer here); %s."
              % (_state.row_status(r), r["from_git"], r["added"], r["kept_here"], r.get("git", "")))
        return 0
    if a.cmd == "ask":
        from kitcore import memory_router as _router     # RG1: nothing for him to choose, about an open job: its context
        store, job = _router.pick("question", post=a.about, options=a.option, db_path=getattr(a, "db", None))
        if store == "context":
            ok, cid = _router.save_context(job, (a.title + (": " + a.body if a.body else "")), db_path=getattr(a, "db", None))
            print(_router.context_line(job, cid, "a question for him: two --option and a --default") if ok else
                  "NOT saved: the board did not take the context comment on %s" % job)
            return 0 if ok else 1
        res = _board_facts.ask(a.title, a.body, a.option, a.default, a.deadline, a.needs, a.about, a.train, a.priority)
        print(json.dumps(res, ensure_ascii=False))
        return 1 if res.get("error") else 0
    if a.cmd in ("launch", "land") and not getattr(a, "session_id", None):
        gate = _resume_delta.design_gate(a.cmd)
        if gate:
            print(gate)
            return 1
    if a.cmd in ("launch", "land"):
        rc = _config_sync._startup_guard(a, m)                     # M15: after the refusals that need neither git nor the board
        if rc:
            return rc
    if a.cmd == "reviewed":
        r = _board_facts.reviewed(a.post, a.verdict, a.review_id, a.commit)
        print(json.dumps(r, ensure_ascii=False))
        return 0 if r.get("ok") else 1
    if a.cmd in ("land", "claim") and str(getattr(a, "said", "") or "").strip():
        no = _said_refused(a, K("ROOT"))              # D33: his order, one form, one minimum, one record
        if no:
            print(no)
            return 2
    if a.cmd == "land":
        try:                                          # the board this land reads, never another one
            bp, bc = _compact._load_board_docs(m)
        except Exception:  # noqa: BLE001 - an unreadable board never blocks
            bp, bc = {}, {}
        no = _sessions.still_working_refusal("land", bp, bc, said=a.said, m=m)
        if no:                                        # the outgoing orchestrator still lands after its hand-over
            print(no)
            return 1
        over = ()
        if getattr(a, "take_over", False):
            if not a.said.strip() or a.all or a.bg:
                print("land --take-over: needs --said \"<the owner's words>\", with --branch or a post (not --all or --bg)")
                return 2
            over = ("--take-over", a.said)
        if getattr(a, "branch", ""):
            rc, txt = _board_facts._landing("land", "--branch", a.branch, "--verified-by", a.verified_by, "--title=" + a.title,
                                            *(("--post", a.job) if getattr(a, "job", "") else ()), *over,
                                            *(("--suites", " ".join(a.suites)) if getattr(a, "suites", None) else ()))
            print(txt)
            return rc
        if a.all:
            if not a.said.strip():
                print("land --all: NOT LANDED: --said \"<his words>\" (the owner's \"merge everything\") is required: the "
                      "steps that land without their real run are named on the board with them")
                return 1
            rc, txt = _board_facts._landing("land", "--all", "--said", a.said)
            print(txt)
            if not rc:
                print("\n".join(_steps.after_land_lines(m)), end="")
            return rc
        if not a.post:
            print("land: name a post, or --all --said \"<his words>\"")
            return 2
        if a.bg:
            return _board_facts._bg_start("land", a.post)
        again = None if over else _merged_rerun("land", a.post, a.db, "NOT LANDED")   # D34
        if again is not None:
            return again
        rc, txt = _board_facts._landing("land", a.post, *over)
        _landing_core.bg_record("land", a.post, rc, txt)  # BG1: only in a detached run
        if rc and "NOT LANDED" in txt:
            _posts.record_refusal(a.post, txt)                  # CL78 (M10): counted by its kind
        print(txt)
        if not rc:
            print("\n".join(_steps.after_land_lines(m)), end="")
        return rc
    if a.cmd == "save":
        rc, txt = _board_facts._landing("save")
        print(txt)
        return rc
    if a.cmd == "facts":                                 # BT2: run at each trunk push, so the board says what git says
        posts = _steps._all_posts(a.db)
        if not posts:
            print("facts: the board cannot be read here; nothing written")
            return 1
        ch = _board_facts.follow_facts(posts, _board_facts._alive_for(), write=not a.dry)
        print("\n".join(_board_facts.facts_lines(ch) if not a.dry else ["- %s `%s`: %s -> %s" % (c["part"], c["post"], c["from"], c["to"]) for c in ch])
              or "facts: the board already says what git says")
        return 1 if any(c["ok"] is False for c in ch) else 0
    if a.cmd == "integrated":                            # IA1: no step left out, each said where it stands
        if a.state:
            rc = 0
            for pid in a.posts:
                ok, txt = _board_facts.integrated_write(pid, a.by, a.state, a.commit, a.why, a.ref, db_path=a.db)
                print(txt)
                rc = rc or (0 if ok else 1)
            return rc
        rows = _board_facts.integration_report(a.posts, _steps._all_posts(a.db), a.ref)
        for r in rows:
            print("%-9s %-14s %s %s%s" % (r["part"] or "?", r["state"], (r["commit"] or "-")[:9], r["post"],
                                          (" - " + r["why"]) if r["why"] else ""))
        left = [r for r in rows if r["state"] == "left out"]
        print("%d of %d steps on %s or said why; left out: %s" % (len(rows) - len(left), len(rows), a.ref,
                                                                 ", ".join(r["post"] for r in left) or "none"))
        return 1 if left else 0
    if a.cmd == "trunk-gap":                            # RZ1: the lists resume only counts
        from kitcore import trunk_gap as _tg
        _board_facts.deepen_history()                   # BT2: never judge a landing on a cut history
        print("\n".join(["## " + _board_facts.LAND_HEADING] + (_board_facts.land_lines(_steps._all_posts(a.db)) or ["- no step"]) +
                        ["", "## Branches and plan rows not on the trunk"] +
                        (_tg.lines(K("ROOT"), _common.trunk(), shown=10 ** 6) or ["- none"])))
        return 0
    if a.cmd == "landing":
        if getattr(a, "all_anyway", None) is not None:      # G1: the owner's "merge everything", said on the board first
            got = [s for s in _launch.landing_steps(_steps._all_posts(a.db)) if s.get("held_real_only")]
            print(json.dumps({"noted": _goal_audit.merge_all_note(a.all_anyway, [s["post"] for s in got], db_path=a.db)}, ensure_ascii=False))
            return 0
        if a.mark and a.branch and not a.post:          # L1: a land with no post gets one, in Done, so the board shows it
            now = _steps._now_z()
            pid = "land-%s-%s" % (_posts._slug(a.branch, 50), a.mark[:7])       # one per land: a reused name keeps both
            doc = {"title": (a.title or "").strip() or "Landed %s" % a.branch, "column": "done",
                   "status": "complete: landed at %s" % a.mark[:9], "branch": a.branch, "landed": a.mark,
                   "landed_at": now, "done_at": now, "from": "kit land --branch", "created_at": now, "updated_at": now,
                   "body": "Landed with no post by `kit.py land --branch %s` at %s. Its merge commit holds the gate, "
                           "what was not checked here and the verdict." % (a.branch, a.mark[:9])}
            ok = _steps._board_write("set", "posts", pid, doc)
            print(json.dumps({"ok": ok, "post": pid, "steps": []}))
            return 0 if ok else 1
        if a.mark and a.post:
            cur = _posts._get_post(a.post, db_path=a.db) or {}
            fields = _state.landed_fields(cur, a.mark, _steps._now_z())   # LC1: planned pieces keep it in progress
            if cur.get("column") != "done" and not fields["continues"]:   # T1: a landed job leaves Updates for Done
                fields.update(column="done", done_at=cur.get("done_at") or fields["landed_at"])
            fields.update(_goal_audit.landed_without_real_fields(a.post, _posts._get_post(a.post, db_path=a.db) or {}))
            ok = _steps._board_write("update", "posts", a.post, fields)
            print(json.dumps({"ok": ok, "steps": [], "continues": len(_state.planned_pieces(cur))}))
            return 0 if ok else 1
        del _config_sync.BOARD_ERRORS[:]
        posts = _steps._all_posts(a.db)
        if not posts and _config_sync.BOARD_ERRORS:                    # M15: end_session reads this: "no step held" is never a guess
            print(json.dumps({"error": "cannot read the board: %s" % _config_sync.BOARD_ERRORS[-1]}, ensure_ascii=False))
            return 1
        got = _launch.landing_steps(posts)
        for s in got:
            if s.get("found"):
                _board_facts.mark_landed(s)                              # CL71: the step is on the trunk: marked, here too
        sel = [s for s in got if (not a.post or s["post"] == a.post) and (not a.branch or s["branch"] == a.branch)]
        res = {"steps": sel}
        if a.post and not sel:                    # CA4: what the post is, so land says "planned", never "no such step"
            p = posts.get(a.post) if isinstance(posts.get(a.post), dict) else None
            res["post_status"] = (_state.parse_status(p).raw or "planned") if p else None
            res["post_branch"] = _state.post_branch(p) if p else None
        print(json.dumps(res, ensure_ascii=False))
        return 0
    if a.cmd == "guide":
        txt = _guide.guide(a.case)
        known = _guide.guide_cases()
        if a.case and known and str(a.case).strip().lower() not in known:     # CA4: an unknown case says so, exits 1
            print("guide: no case %s; the cases:\n%s" % (a.case, txt), end="")
            return 1
        print(txt, end="")
        return 0
    if a.cmd == "keep":
        txt, ok = _guide.keep(m)
        print(txt)
        return 0 if ok else 1
    if getattr(a, "db", None):
        _config_sync.NAMED_DB = a.db               # CR-cl16: a named database is the whole board for this command
        os.environ["KIT_BOARD_GIT_READ"] = "0"
    if a.cmd in ("resume", "train") and not getattr(a, "db", None):
        # CL16: the board's git copy, fetched (now when this clone has no local board, else at most every 5 min)
        # CA3: ask the board at local_board_url() whether it answers, never whether a board.db file is here
        _no_db = not os.path.isfile(os.path.join(K("ROOT"), ".kit", "board_data", "board.db")) and not _board_store.board_answers(repo_root=K("ROOT"))
        # P3.2c: resume reads the copy that is here (`start` and SessionStart's `fresh` fetch it); `train` still fetches
        _fetch_note = _compact.fetch_board_copy(force=_no_db) if a.cmd == "train" and (
            not os.environ.get("KIT_TEST") or os.environ.get("KIT_MIRROR_FETCH")) else ""
        import atexit

        def _say_source():
            line = _compact.board_source_line()
            if line and _compact.BOARD_SOURCE.get("kind") != "db":
                print(line + (" [%s]" % _fetch_note if _fetch_note else ""), file=sys.stderr if getattr(a, "as_json", False) else sys.stdout)
            elif _no_db and not _compact.BOARD_SOURCE:
                print("(no board here: no local board and no git copy origin/%s%s)" % (K("BRANCH"), "; " + _fetch_note if _fetch_note else (
                    "; `python3 -I .kit/kit.py start` fetches it" if a.cmd == "resume" else "")))
        atexit.register(_say_source)
    if a.cmd == "resume":
        if getattr(a, "redo", False):                 # LS2: the week's redo, only when asked
            print("\n".join(_redo.redo_week_lines()) or "No redo in the last 7 day(s).\n")
        # the _orchestrator check is the orchestrator's (a part's own session is never named there)
        sess = a.session or (os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("KIT_SESSION_ID")
                             if os.environ.get("KIT_ROLE") == "orchestrator" else None)
        if getattr(a, "section", None):              # P3.2: one section of the whole resume, never a delta
            try:
                txt = (_resume_cmd.resume_role(m, a.role, post=a.post, db_path=a.db, cli=a.cli, session=sess) if a.role else
                       _index.resume(m, db_path=a.db, cli=a.cli, session=sess))
            except _config_sync.PartStop as e:
                print("STOP: %s" % e)
                return 4
            print(_resume_core.full(txt, a.section), end="")
            return 0
        # P3.2c: resume is whole and writes nothing: M5's delta is `start`'s (since this role's last start), and the
        # first-resume record is made by `start` (what a part reads first now)
        if a.role:
            try:
                txt = _resume_cmd.resume_role(m, a.role, post=a.post, db_path=a.db, cli=a.cli, session=sess)
                print(txt, end="")
            except _config_sync.PartStop as e:
                print("STOP: do not start the work. %s" % e)
                print("STOP: %s" % e, file=sys.stderr)
                return 4
        else:
            print(_index.resume(m, db_path=a.db, cli=a.cli, session=sess), end="")
        return 0
    if a.cmd == "lessons":
        if a.action == "check":
            err = _resume_delta.lessons_check()
            res = _resume_delta.memory_checks(run=True)
            bad = [r for r in res if _state.row_status(r) == "fail"]
            err += ["%s: its check fails or what it names is gone: %s" % (r["id"], r["why"]) for r in bad]
            odd = [l for l in _memory.memory_check_text(a.days) if not l.startswith("REFUSED: ")]
            print("\n".join(["REFUSED: " + e for e in err] + odd) if err or odd else
                  "OK: every lesson is in the memory, tagged with its roles, every check passes, nothing in it disagrees")
            for r in res:
                if _state.row_status(r) == "unchecked":
                    print("UNCHECKED: %s since %s: nothing runs it (add `check:` naming its test, hook, refusal or code)" % (r["id"], r["since"]))
            sw = _resume_delta.memory_sweep()                       # SW3: close what is fixed, flag dead names (the tests just ran)
            for line in sw:
                print(line)
            if res:
                print(_resume_delta.memory_line(pointer=False))      # CA6: never "run lessons check" from lessons check
            if a.ask:
                pairs = [c for c in _memory.memory_conflicts() if c["kind"] in ("contradiction", "authority")]
                if pairs:
                    deadline = (datetime.now(timezone.utc) + timedelta(days=7)).strftime("%Y-%m-%d")
                    body = "Two live rules that disagree: a session would meet both. Until you choose, both stay, flagged.\n\n" + \
                        "\n".join("- %s. %s" % (c["why"], c["ask"]) for c in pairs)
                    print(json.dumps(_board_facts.ask("Memory: %d pair(s) disagree, which one wins?" % len(pairs), body,
                                         ["Leave both flagged", "I answer under the post"], "Leave both flagged", deadline,
                                         needs="direction", train="memory", priority=2), ensure_ascii=False))
            return 1 if err or [l for l in odd if not l.startswith("REVIEW:")] or [l for l in sw if l.startswith(("DEAD", "COME BACK"))] else 0
        if a.action == "replace":
            if len(a.ids) != 2:
                print(json.dumps({"error": "lessons replace <the one that wins> <the one that goes>"}))
                return 2
            res = _memory.memory_replace(a.ids[0], a.ids[1])
            print(json.dumps(res, ensure_ascii=False))
            return 1 if res.get("error") else 0
        if a.action == "keep":
            res = [_memory.memory_keep(i) for i in a.ids] or [{"error": "lessons keep <id>...: the entries still true"}]
            print(json.dumps(res if len(res) > 1 else res[0], ensure_ascii=False))
            return 1 if any(r.get("error") for r in res) else 0
        if a.action == "review":
            if a.post:
                res = _memory.memory_review_post(a.days, db_path=a.db)
                print(json.dumps(res, ensure_ascii=False))
                return 1 if res.get("error") else 0
            days, old = _memory.memory_stale(a.days)
            print("\n".join("- %s (%s, %s): %s" % (i["id"], i["source"] or i["kind"], ("%d days" % i["age"]) if i["age"] is not None
                                                   else "never dated", _index._short(i["text"], 100)) for i in old)
                  or "(nothing unconfirmed for more than %d days)" % days)
            return 0
        les = _resume_delta.lessons_for(a.role, a.files) if a.role else _resume_delta.all_lessons()
        print("\n".join(_resume_delta._lesson_lines(les, a.role, a.enforced)))
        return 0
    if a.cmd == "lesson":
        from kitcore import memory_router as _router     # RG1: the router's question first, its store written
        store, job = _router.pick("rule", post=a.post, check=a.check, force=a.rule)
        if store == "context":
            ok, cid = _router.save_context(job, "%s: %s" % (a.title, a.text))
            print(_router.context_line(job, cid, "a lesson for every session: --check <check>, or --rule \"<why>\"") if ok
                  else "NOT saved: the board did not take the context comment on %s" % job)
            return 0 if ok else 1
        res = _resume_delta.lesson_add(a.id, a.roles.split(","), a.title, a.text, [f for f in a.files.split(",") if f.strip()], a.frm, a.check,
                         replaces=a.replaces)
        print(json.dumps(res, ensure_ascii=False))
        return 1 if res.get("error") else 0
    if a.cmd == "commands":
        print(_index.commands_text(a.word), end="")
        return 0
    if a.cmd in ("look", "library"):                                # SL1: the script library
        from kitcore import library as _library
        if a.cmd == "look":
            rc, out = _library.look(K("ROOT"), a.pattern, a.paths, around=max(0, a.around), whole_def=a.whole_def)
            print(out, end="" if out.endswith("\n") else "\n")
            return rc
        if a.seed:
            print(_library.save(K("ROOT")))
        print(_library.text(K("ROOT"), a.word), end="")
        return 0
    if a.cmd == "adopt":
        try:
            r = _index.adopt_trains(url=a.board_url if hasattr(a, "board_url") else None, dry_run=a.dry_run, db_path=a.db, m=m)
        except _config_sync.Conflict as e:
            print("adopt: %s" % e, file=sys.stderr)
            return 2
        print(_index.adopt_text(r), end="")
        return 0
    if a.cmd == "stale-parts":                         # H2: the hand-over check's part reminders; silent when clean
        posts, _ = _compact._load_board_docs(m)
        alive = _board_facts._alive_for()
        if a.remind:
            for ln in _sessions.remind_stale(posts, alive=alive):
                print(ln)
        else:
            for s in _sessions.stale_parts(posts, alive=alive):
                print("stale part %s (%s): branch %s, %d min newer than the post%s" % (
                    s["post"], s["session"], s["branch"], s["behind_s"] // 60, "" if s["due"] else "; reminded"))
        return 0
    if a.cmd == "handover-mark":
        r = _sessions.handover_mark(a.name, url=a.board_url, token=a.token)
        if not r.get("ok"):
            print("handover-mark: NOT written: %s" % r.get("error"))
            return 1
        print("handover-mark: _orchestrator.%s = %s; the successor's resume inherits its running parts" % (
            _sessions.HANDOVER_KEY, json.dumps(r["record"])))
        if r.get("post_calls"):
            print(r["post_calls"].rstrip())
        return 0
    if a.cmd == "address":                            # CL66 (P3.2d)
        r = _sessions.address(release=a.release, url=a.board_url, token=a.token)
        return print(json.dumps(r, default=str) if a.json else _sessions.address_text(r), end="\n" if a.json else "") or (0 if r.get("ok") else 1)
    if a.cmd in ("claim", "unreached"):
        if a.cmd == "claim" and not a.post and not a.all_running:
            print("kit.py claim <post>... | --all-running")
            return 2
        r = (_sessions.claim_many(list(a.post) + (_sessions.running_posts(a.board_url, a.token) if a.all_running else []), url=a.board_url, token=a.token,
                                  said=a.said)
             if a.cmd == "claim" else _sessions.unreached(a.post, why=a.why, url=a.board_url, token=a.token))
        print(json.dumps({k: v for k, v in r.items() if k != "data"}, ensure_ascii=False, indent=1) if a.json else _sessions.owner_text(a.cmd, r), end="")
        if a.json:
            print()
        return 0 if r.get("ok") else 1
    if a.cmd == "loop":
        r = (_sessions.loop_decide(a.post, a.decide, a.note, url=a.board_url, token=a.token) if a.decide else
             _sessions.loop_report(a.post, kind=a.kind, why=a.why, evidence=a.evidence or None, push=not a.no_push, url=a.board_url, token=a.token)
             if a.kind else _sessions.loop_read(a.post, url=a.board_url, token=a.token))   # OF1: a bare call only reads
        print(json.dumps({k: v for k, v in r.items() if k != "data"}, ensure_ascii=False, indent=1, default=str) if a.json else _sessions.loop_text(r), end="")
        if a.json:
            print()
        return 0 if r.get("ok") else 1
    if a.cmd == "redo":
        return _redo.redo_cli(a)
    if a.cmd == "launch":
        r = _launch.launch(a.post, url=a.board_url, token=a.token, web=a.web, session_id=a.session_id, model=a.model, reset=a.reset,
                   cli=a.cli, post_file=a.post_file, take=a.take, anyway=a.anyway, cont=a.cont, why=a.why,
                   differs=a.differs, recorded=a.recorded)
        print(json.dumps(r, ensure_ascii=False, indent=1) if a.json else _launch.launch_text(r), end="" if not a.json else "\n")
        return 0 if r.get("ok") else 1
    if a.cmd == "cards":
        if getattr(a, "plan", False):
            rc, line = _steps.cards_plan(out_dir=getattr(a, "out_dir", None))
        else:
            rc, line = _steps.cards(db_path=a.db)
        print(line)
        return rc
    if a.cmd == "trains":
        if a.action == "new":
            res = _steps.trains_new(a.train, a.goal, db_path=a.db, pillar=a.pillar)
        elif a.action == "close":
            res = _steps.trains_close(a.train, a.why, db_path=a.db)
        else:
            posts = _steps._all_posts(a.db)
            if not posts and _config_sync.BOARD_ERRORS:
                print(json.dumps({"error": "cannot read the board: %s" % _config_sync.BOARD_ERRORS[-1]}))
                return 1
            names = sorted({_steps._norm_train(q.get("train")) for k, q in posts.items() if isinstance(q, dict) and str(q.get("train") or "").strip()})
            res = {"trains": [{"train": t, "steps": len(_steps.train_steps(posts, t)),
                               "open": sum(1 for _, q in _steps.train_steps(posts, t) if (not _state.is_closed(q))),
                               "goal": (_steps.train_record(posts, t) or {}).get("goal") or "",
                               "status": _state.row_status(_steps.train_record(posts, t) or {}) or "open (no record)"} for t in names]}
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 1 if res.get("error") else 0
    if a.cmd == "sources":
        from kitcore import _map_sources as _src
        from kitcore import _map_workflow as _wf
        root = K("ROOT")
        ext = _src.attach(root, _wf.scan_external(root), cfg={"kit": _posts._kit_config()})
        rows = ext["sources"]
        if a.action == "record":
            src = next((r for r in rows if r["sid"] == a.sid), None)
            if src is None:
                print("no source %s: `kit.py sources` lists them (%s)" % (a.sid, ", ".join(r["sid"] for r in rows[:8])), file=sys.stderr)
                return 1
            unread = [tuple(x.split(":", 1)) if ":" in x else (x, "not said") for x in a.unread]
            man = _src.record(root, src, a.route or src["route"], version=a.version, unread=unread, files=a.file)
            got = _src.read_snapshot(root, src["sid"])
            print(json.dumps({"manifest": man, "read": sorted(got["files"]), "unread": got["unread"]}, ensure_ascii=False, indent=1))
            return 0
        if a.json:
            print(json.dumps([{k: r.get(k) for k in ("sid", "kind", "url", "route", "via", "gaps")} for r in rows], indent=1))
        else:
            print("\n".join(_src.lines(rows, ext.get("source_references") or 0)))
        return 0
    if a.cmd == "pillars":
        from kitcore import pillars as _pillars
        from kitcore import landing as _landing_mod
        md = os.path.join(K("ROOT"), _landing_mod._memory_rel())
        if a.action == "veto":
            res = _pillars.veto(md, a.target or "")
        elif a.action == "rank":
            res = _pillars.set_owner_rank(md, a.target or "", a.to, by=a.by)
        else:
            data = _pillars.load(md)
            if data is None:
                print("no pillars yet: the first landing seeds them from the trains (%s)" % _pillars.path(md))
                return 0
            posts = _steps._all_posts(a.db)
            print("\n".join(_pillars.view_lines(posts, data) + _pillars.brief_lines(md, posts)))
            return 0
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 0 if res.get("ok") else 1
    if a.cmd == "capacity":
        d = _steps._device()
        if d is None:
            print("no .kit/device.py: reinstall the kit", file=sys.stderr)
            return 2
        return d.main((["--gate"] if a.gate else []) + (["--json"] if a.json else []))
    if a.cmd == "train":
        lv, only = ("full", a.full) if a.full else ("sections", a.sections) if a.sections is not None else ("brief", ())
        print(_resume_cmd.train_context(m, a.target, zoom=a.zoom, db_path=a.db, as_json=a.as_json, level=lv, only=only,
                            me=_guide._own_step()[0] or None), end="")
        return 0
    if a.cmd == "receive":
        try:
            res = _config_sync.receive(m, url=a.board_url, branch=a.branch, token=a.token)
            print(json.dumps(res, ensure_ascii=False))
            return 0
        except _config_sync.Conflict as e:
            print("receive conflict: " + str(e), file=sys.stderr)
            return 2
    if a.cmd == "publish":
        try:
            res = _config_sync.publish(m, url=a.board_url, db_path=a.db, branch=a.branch, token=a.token, at=a.at)
            print(json.dumps(res, ensure_ascii=False))
            return 0
        except _config_sync.Conflict as e:
            print("publish conflict: " + str(e), file=sys.stderr)
            return 2
    if a.cmd == "welcome":
        if a.post:
            res = _artifact.post_welcome(
                runtime=a.runtime, url=a.board_url, token=a.token, project=a.project,
                memory_dir=a.memory_dir, cmd=a.launcher, talk=a.talk, at=a.at,
            )
            print(json.dumps(res, ensure_ascii=False))
        else:
            print(_artifact.render_welcome(
                runtime=a.runtime, project=a.project, board_url=a.board_url,
                memory_dir=a.memory_dir, cmd=a.launcher, talk=a.talk,
            ), end="")
        return 0
    if a.cmd == "diff":
        ds = _config_sync.diff(m, a.dump, a.window)
        for kind, coll, i, k in ds:
            print("%s %s %s%s" % (kind, coll, i, (" ." + k) if k else ""))
        print("%d differences (%d races)" % (len(ds), sum("race" in d[0] for d in ds)))
        return 1 if ds else 0
    txt = {"post": lambda: _config_sync.post(m, a.id, a.head), "open": lambda: _config_sync.open_(m, a.since), "since": lambda: _config_sync.since(m, a.t),
           "session": lambda: _config_sync.session(m, a.post), "reads": lambda: "\n".join(_config_sync.reads(m, a.at))}[a.cmd]()
    print(txt)
    return 1 if NOT_FOUND.match(str(txt or "")) else 0       # CA4: a post not found exits 1 (R8)


def _group_cmd(_grouping, mdir, a):
    """`kit.py ledger group brief|apply|propose|status|due|moment` (DS1): the distiller's brief, its file written or
    its later changes proposed, where things stand, whether a pass is due, the pillars of a meta moment."""
    sub = a.target or "status"
    root = K("ROOT")
    if sub == "brief":
        posts = {}
        try:
            posts = _steps._all_posts(a.db) or {}
        except Exception:  # noqa: BLE001 - no board: the brief goes without its trains
            posts = {}
        from kitcore import pillars as _pillars
        trains = sorted((t, str(p.get("goal") or "")) for t, p in _pillars._trains(posts).items())
        print(_grouping.brief(mdir, trains=trains, root=root), end="")
        return 0
    if sub == "run":                                     # the distiller's whole prompt, on every platform
        posts = {}
        try:
            posts = _steps._all_posts(a.db) or {}
        except Exception:  # noqa: BLE001 - no board: the brief goes without its trains
            posts = {}
        from kitcore import pillars as _pillars
        trains = sorted((t, str(p.get("goal") or "")) for t, p in _pillars._trains(posts).items())
        lines, rc = _grouping.run_lines(mdir, root=root, out_dir=a.group_file or None, trains=trains)
        print("\n".join(lines))
        return rc
    if sub == "status":
        print("\n".join(_grouping.status_lines(mdir, root=root)))
        return 0
    if sub == "due":
        d = _grouping.due(mdir, root=root)
        print(json.dumps(d, indent=2, ensure_ascii=False))
        return 0 if d["due"] else 3
    if sub == "moment":
        ps = _grouping.for_moment(mdir, a.moment)
        print("\n".join("- %s: %s" % (p["id"], p.get("means") or p["name"]) for p in ps) or "no pillar at %s" % a.moment)
        return 0
    if sub in ("apply", "propose"):
        try:
            with open(a.group_file, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError) as e:
            print(json.dumps({"ok": False, "error": "--file %r: %s" % (a.group_file, e)}))
            return 1
        res = _grouping.apply(mdir, data, by=a.by, model=a.group_model, root=root) if sub == "apply" else \
            _grouping.propose(mdir, data, model=a.group_model)
        print(json.dumps(res, indent=2, ensure_ascii=False))
        return 0 if res.get("ok") else 1
    print(json.dumps({"ok": False, "error": "group run|brief|apply|propose|status|due|moment, not %r" % sub}))
    return 1
