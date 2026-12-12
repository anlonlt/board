"""kitcore._done (P3.1a): `done(post)` with its 8 checks, and the landing list (`landing_steps`, `land_lines`). Part of
kitcore.landing, which re-exports every name here; import it through kitcore.landing.

done's checks, in order; each refusal names one command (Appendix B gives the fate of every older check):
  1. the post exists                       5. the scoped suites of the step's branch, plus `boundaries`, are green; its check fails once `breaks` is applied
  2. its audit is recorded (`kit.py audit`) 6. no secret in the branch's diff; it reaches index, texts, matrix, defaults
  3. this clone has the trunk's whole history 7. every piece is done or dropped
  4. the branch contains the trunk, and only its own work   8. the report (the form: verdict, bars, not_checked) is filled, answers his words and leads in plain words (P3.1c)
6b (D30, the owner 2026-12-12: "shouldn't new rules and job always be backported when possible?"): a branch that
adds a new baseline under tests/ (a lint that keeps the old cases it refuses) also converts some of them in the same
change, or its post names the step that will (`backport`). Two more where the platform says so: the real-project run (`real_project_run: part`) and the git copy of the post
(`board_io=git_mirror`). A refusal is counted by its kind (F40) and remembered by the redo log (R7).

The kit's own helpers (the board, the redo log, the pieces) are kit.py's, read through landing's `K()`: kit.py registers
its globals, so a test's patch of `kit.x` is the one done sees. They move here in P3.4.
"""
import glob
import json
import os
import re
import subprocess
import sys
import time

from kitcore import common
from kitcore import platform

DONE_CHECKS = ("post", "audit", "history", "trunk", "suites", "secrets", "pieces", "report")
REPORT_FIELDS = (("verdict", "one plain sentence that answers the task"),
                 ("bars", "each measured number with its denominator, or [\"none: <why>\"]"),
                 ("not_checked", "what you did NOT check, or [\"nothing left unchecked\"]"))


def _say(cmd):
    return "`%s`" % cmd


def audit_recorded(p):
    """Check 2: `kit.py audit <post> --save` put `audit.at` on the post (stage_gate opens code edits on the same)."""
    a = p.get("audit") if isinstance(p, dict) else None
    return isinstance(a, dict) and bool(str(a.get("at") or "").strip())


# N4 (the owner, 2026-12-09: "Yes"): a change to what every step shares (R26's old baton paths), or a milestone step, lands
# only with Claude Code's /code-review findings on its post; inside check 8, the report (R28: no new check)
SHARED = ("scripts/kit.py", "kit/kitcore/", "kit/hook.py", "kit/hooks/", "install.py")


def needs_code_review(p, files):
    """Why this step needs /code-review's findings on its post ("" when it does not): its files that every step shares,
    or its being a milestone (a review of its own)."""
    shared = sorted(f for f in files or () if f.startswith(SHARED))
    if shared:
        return "it changes what every step shares (%s%s)" % (", ".join(shared[:3]), ", ..." if len(shared) > 3 else "")
    return "it is a milestone step" if p.get("review_auto") is True else ""


def report_missing(p, pid, files=None, root=None):
    """Check 8: the report fields the post lacks, each with the one command that fills it."""
    out = []
    why = needs_code_review(p, _memory()._changed_files(root) if files is None else files)
    if why and not [x for x in (p.get("code_review") or []) if str(x).strip()]:
        out.append("report: code_review missing: %s: run Claude Code's `/code-review` on your branch's diff (an agy part: "
                   "from a Claude Code session) and put its findings, or `- none found`, under `## code_review` above `## body` in %s; done "
                   "sends them to the post" % (why, _say("python3 -I .kit/kit.py form %s" % pid)))
    for k, what in REPORT_FIELDS:
        v = p.get(k)
        empty = not str(v or "").strip() if not isinstance(v, list) else not [x for x in v if str(x).strip()]
        if empty:
            out.append("report: %s missing (%s): fill it in %s; done sends it" % (k, what, _say("python3 -I .kit/kit.py form %s" % pid)))
    cf = _redo().class_fix_held(p)                   # D27: a step handed a class fix names the class it fixed
    if cf and not _redo().class_named(p):
        out.append("report: class missing: this step holds a %s; put `<class>: <the shared code path fixed>` under "
                   "`## class` in %s; done sends it" % (cf if cf.lower().startswith("class fix") else "class fix (D27): " + cf,
                                                        _say("python3 -I .kit/kit.py form %s" % pid)))
    verdict = str(p.get("verdict") or "").strip()
    if verdict and (len(verdict) > 240 or "\n" in verdict):
        out.append("report: verdict is %d characters; one sentence of at most 240: shorten it in %s" % (
            len(verdict), _say("python3 -I .kit/kit.py form %s" % pid)))
    return out



def owner_words(pid, p, db_path=None):
    """Check 8, the owner's words (P3.1c restores CL9b's `check_asked` and `check_his_words`): (errors, notes). Each
    comment of his that started the step (`sources`) is in `asked`; each `asked` item is named by a bar or a not_checked
    item ("(asked <id>)") and its quote is in his comment; each comment of his under the post has an answer. A step
    that proves its own test and misses what he asked is what this refuses."""
    P = _posts()
    err, notes = [], []
    asked = [a if isinstance(a, dict) else {"quote": str(a)} for a in P._as_list(p.get("asked"))]
    ids = {str(a.get("id") or "") for a in asked}
    for s in [str(x) for x in P._as_list(p.get("sources"))]:
        c = P._get_comment(s, db_path=db_path)
        if c is None:
            notes.append("source %s: not on this board, not checked" % s)
        elif c.get("from") == "owner" and s not in ids and not c.get("like"):
            err.append("asked: his comment %s started this step and nothing answers it: add it under `## asked` in %s and "
                       "name it in the bar that shows it done (\"... (asked %s)\"): %r" % (
                           s, _say("python3 -I .kit/kit.py form %s" % pid), s, str(c.get("text") or "")[:80]))
    said = " \n ".join(str(x) for x in P._as_list(p.get("bars")) + P._as_list(p.get("not_checked")))
    norm = lambda t: re.sub(r"\s+", " ", str(t or "")).strip().lower()  # noqa: E731
    for a in asked:
        cid, quote = str(a.get("id") or "").strip(), str(a.get("quote") or "").strip()
        if not cid or not quote:
            err.append("asked: each entry needs his comment's id and his words (`- <id>: <his words>`)")
            continue
        if not re.search(r"asked\s+%s\b" % re.escape(cid), said):
            err.append("asked %s: answered by no bar and no not_checked (name it: \"... (asked %s)\"): %r" % (cid, cid, quote[:80]))
        c = P._get_comment(cid, db_path=db_path)
        if c is None:
            notes.append("asked %s: comment not on this board, the quote is not verified" % cid)
        elif norm(quote) not in norm(c.get("text")):
            err.append("asked %s: the quote is not in that comment (copy his words as he wrote them): %r" % (cid, quote[:80]))
    for i, t in P.unanswered_under(P._post_comments(pid, db_path=db_path)):
        err.append("his comment %s has no answer: `python3 -I .kit/board_cli.py reply %s --comment-id %s --from %s --text ...`: %r" % (
            i, pid, i, p.get("part") or "agent", t[:80]))
    return err, notes

def step_ref(p, root):
    """O12: the ref of the step's own branch here (origin/<branch>, else <branch>), or '' when it names none."""
    br = L.state.post_branch(p)
    for r in (("origin/" + br) if br else "", br):
        if r and common.git("rev-parse", "--verify", "-q", r + "^{commit}", cwd=root).returncode == 0:
            return r
    return ""


def suites_green(p, pid, root, timeout=None, out=None):
    """Check 5: on the step's own branch (O12: never the caller's checkout), every suite its changes since the trunk
    touch, then `boundaries`: '' when green (or no runner here), else the refusal. `out` (a list) gets the runs' output,
    each test named (P3.9e: the step's check need not run again when these ran its files)."""
    t = common.trunk()
    ref = step_ref(p, root) or "HEAD"
    base_ref = "origin/" + t if common.git("rev-parse", "-q", "--verify", "origin/" + t, cwd=root).returncode == 0 else t
    base = common.git("merge-base", base_ref, ref, cwd=root).stdout.strip()
    if not base:
        return ""
    head = common.git("rev-parse", "HEAD", cwd=root).stdout.strip()
    tip = common.git("rev-parse", ref + "^{commit}", cwd=root).stdout.strip()

    def run(w):
        cmd = L.suites_cmd(w, base)
        if not cmd:
            return ""
        memo = os.path.join(root, ".kit", "run", "tests.json")    # LQ1: what each suite reads, as land copies it
        if w != root and os.path.isfile(memo):
            try:
                os.makedirs(os.path.join(w, ".kit", "run"), exist_ok=True)
                L.shutil.copyfile(memo, os.path.join(w, ".kit", "run", "tests.json"))
            except OSError:
                pass
        cmds = [cmd]
        if os.path.isfile(os.path.join(w, "tests", "test_boundaries.py")) and "run_all_tests.py" in cmd:
            cmds.append(cmd.split(" --since ")[0] + " --keep-going boundaries")
        for c in cmds:
            whole = []
            # signal: the suites' own pass or fail decides the land; 3600 s only stops a hung run, and each suite is
            # already stopped at SUITE_MAX_S
            rc, text = L._check(c, w, int(timeout or L.kit_cfg().get("land_suites_timeout_s") or 3600), out=whole,
                                env={"KIT_TESTS_VERBOSE": "1"})
            if out is not None:
                out.extend(whole)
            if not rc and c is cmds[0]:
                L.gate_record(w, base, "".join(whole))   # DG1: land merging to this very tree runs them no second time
            if rc:
                failed = re.findall(r"(?m)^  FAIL (\S+)$", text) or [text.strip()[-160:]]
                return ("suites: red on %s's branch (%s): fix them, then %s" % (
                    pid, ", ".join(failed[:4]), _say(c.replace(L.sys.executable, "python3"))))
        return ""
    trunk_tip = common.git("rev-parse", base_ref, cwd=root).stdout.strip()
    if trunk_tip and tip and trunk_tip != base:
        # LQ1: the trunk moved past where the branch left it: the branch's diff from that old base carries the trunk's
        # own changes too (LQ1's done picked 98 suites for files it never touched). As land does: the branch merged on
        # the trunk as it is now, in a throwaway tree, and only what differs from that trunk selects suites
        with L._Tree(trunk_tip, cwd=root) as w:
            if common.git("-c", "user.name=board kit", "-c", "user.email=kit@localhost", "merge", "-q", "--no-edit", tip,
                          cwd=w).returncode == 0:
                base = trunk_tip
                return run(w)
            common.git("merge", "--abort", cwd=w)        # a conflict: land says it; the branch alone is checked here
    if tip and tip == head:
        return run(root)
    with L._Tree(tip or ref, cwd=root) as w:
        return run(w)


def backport_missing(p, root, pid=""):
    """D30: [refusal] when the branch adds a new baseline directory under tests/ (count files of the old cases a new
    lint lets through) and neither changes an existing test (a conversion) nor names a `backport` step on its post."""
    ref = step_ref(p, root)
    if not ref:
        return []
    trunk = L.state._trunk_ref(root)
    r = common.git("diff", "--name-status", "%s...%s" % (trunk, ref), cwd=root)
    if r.returncode != 0:
        return []
    rows = [l.split("\t") for l in r.stdout.splitlines() if "\t" in l]
    added = [f[-1] for f in rows if f[0] == "A"]
    new_dirs = sorted({os.path.dirname(f) for f in added if f.startswith("tests/") and f.count("/") == 2
                       and f.endswith(".txt")})
    new_dirs = [d for d in new_dirs if common.git("cat-file", "-e", "%s:%s" % (trunk, d), cwd=root).returncode != 0]
    if not new_dirs:
        return []
    converted = [f[-1] for f in rows if f[0] == "M" and re.match(r"tests/test_[^/]+\.py$", f[-1])]
    if converted or str(p.get("backport") or "").strip():
        return []
    return ["backport (D30): %s is a new baseline of the old cases a new rule lets through: convert some in this "
            "change, or open the backport step and name it on the post: %s" % (", ".join(new_dirs), _say(
                "python3 -I .kit/board_cli.py update posts %s --data '{\"backport\": \"<its post>\"}'" % (pid or "<post>")))]


def secrets_in_diff(p, root, warn=None):
    """Check 6: a secret-looking value in a line the branch adds over the trunk; (P3.3c) the added sources whose
    anchors the branch touched without confirming or updating their entry in workflow.md (notes go to `warn`); and
    (P3.1e, SW2) what the change must reach: the commands index and texts, the capability matrix, the config defaults."""
    t = common.trunk()
    ref = step_ref(p, root) or "HEAD"
    base_ref = "origin/" + t if common.git("rev-parse", "-q", "--verify", "origin/" + t, cwd=root).returncode == 0 else t
    base = common.git("merge-base", base_ref, ref, cwd=root).stdout.strip()
    if not base:
        return []
    hits = L.secret_hits(base, ref, cwd=root)
    changed = common.git("diff", "--name-only", base, ref, cwd=root).stdout.split("\n")
    from kitcore import carte_entries
    from kitcore import reach
    r_err, r_notes = reach.check_reach(root, base=base, head=None if ref == "HEAD" else ref, post=p)   # P3.1e: SW2
    if warn is not None:
        warn += r_notes
    return (["secrets: %s; then %s" % (L.hits_text(hits), _say("git commit --amend"))] if hits else []) + \
        carte_entries.sources_in_diff(root, changed, warn) + r_err



def check_can_fail(p, pid, root, timeout=None, suites_text="", runs=None):
    """Check 5, after the suites (P3.1d restores CL9's prove_check and CL87's hollow tests): (errors, notes). The post's
    `check` passes on the step's own branch, fails once `breaks` is applied, and no test it printed passes while proving
    nothing. A `manual:` check is the review's; a post with no check is said, not refused (Appendix B #3). P3.9e: when
    the suites just ran every file of the check green on the same branch, it is not run again before `breaks`: the
    hollow tests are read from those suites' own lines."""
    from kitcore import hollow
    raw_check, raw_breaks = str(p.get("check") or "").strip(), str(p.get("breaks") or "").strip()
    if not raw_check:
        return [], ["no check on the post: nothing shows the step can fail (`## check` and `## breaks` in %s)" %
                    _say("python3 -I .kit/kit.py form %s" % pid)]
    if not raw_breaks:
        return ["breaks: missing: how to make `check` fail (a command that plants a fault, `revert`, or `manual: <what "
                "the review does>`) in %s; a check that cannot fail proves nothing" % _say("python3 -I .kit/kit.py form %s" % pid)], []

    def inspect(work, output):
        bad = hollow.hollow_tests(hollow.test_results(output), work)
        return ["check: %s passes but proves nothing (%s): make it call the code it is about" % (k, why)
                for k, why in sorted(bad.items())]
    green = L.suites_ran(raw_check, suites_text)
    return _posts().prove_check(p, root=root, timeout=timeout or 900, ref=step_ref(p, root) or None, inspect=inspect,
                                green=green, runs=runs)

def runs_suites(cfg):
    """DL1: True unless the project set kit.done_runs_suites false: done runs the merged-tree suites by default."""
    return ((cfg or {}).get("kit") or {}).get("done_runs_suites", True) is not False


def land_after_done(pid, root):
    """D8/D9 (the owner, 2026-12-10: "Aren't you supposed to land it immediately"): a done that says OK pushes the step's
    branch and lands it in the same call, so nothing waits between green and landed. Not when the tree has work not
    committed (said), on the trunk itself, or with KIT_DONE_NO_LAND set. The land's own refusals (a
    milestone review, no permission to push the trunk) are said as they are: never a reason to undo the OK."""
    if os.environ.get("KIT_DONE_NO_LAND") or (os.environ.get("KIT_TEST") and not os.environ.get("KIT_DONE_LAND")):
        return ""                                    # a test's done lands nothing unless the test asks (KIT_DONE_LAND)
    g = lambda *a, **k: common.git(*a, cwd=root, **k)
    br = g("symbolic-ref", "--short", "-q", "HEAD").stdout.strip()
    trunk = str(((_posts()._kit_config().get("kit") or {}).get("main_branch")) or "main")
    if not br or br == trunk:
        return ""
    if g("status", "--porcelain", "--untracked-files=no").stdout.strip():
        return "land: not now: this tree has changes not committed: commit them, then `python3 -I .kit/kit.py land %s`" % pid
    # signal: git's own exit decides; the timeout only stops a push that hangs
    if g("push", "-q", "origin", "HEAD:refs/heads/%s" % br, timeout=180).returncode:
        return "land: not now: the push of %s was refused: push it, then `python3 -I .kit/kit.py land %s`" % (br, pid)
    rc, txt = L.land(pid)
    return txt


def _done_loop_row(pid, p, root, err):
    """LG4: done's outcome on the step's heads (its branch as here or as fetched, the trunk): a pass closes the breaker,
    refusals count toward it. done itself is never refused by it (LG3)."""
    try:
        from kitcore import loop_guard as lg
        if lg.off():
            return
        from kitcore import state as _state
        br = _state.post_branch(p) or common.git("symbolic-ref", "--short", "-q", "HEAD", cwd=root).stdout.strip()
        if br:
            L._loop_record(pid, "done", 1 if err else 0, err[0] if err else "OK", heads=lg.heads(root, br, L.trunk()))
    except Exception:  # noqa: BLE001 - a row not written never changes done's answer
        pass


def done(pid, db_path=None, root=None):
    K = L.K
    kroot = K("ROOT")
    rroot = None if (root is None or root == kroot) else root
    root = root or kroot
    p = _posts()._get_post(pid, db_path=db_path)
    if not p:                                                            # 1
        _redo().redo_refused(pid, "done", ["no post %s on the board" % pid], root=rroot)
        return 1, "NOT READY: no post %s on the board" % pid
    if os.path.isfile(_form().form_path(pid)):           # D27: a field asked since the form was made is written in it
        _form().add_owed(_form().form_path(pid), p)
    form_err = _form().send_form(pid)                    # the form is the report: onto the post first (its errors: check 8)
    p = _posts()._get_post(pid, db_path=db_path) or p
    err, warn = [], []
    if not audit_recorded(p):                                            # 2
        err.append("audit: none on the post: %s, then `--save`" % _say("python3 -I .kit/kit.py audit %s --query '<rg pattern>'" % pid))
    shallow = common.ensure_full_history(root)                           # 3
    if shallow:
        err.append("history: %s: %s" % (shallow, _say("git fetch --unshallow origin")))
    trunk_err = _redo().check_trunk_merged(root, p.get("check"), warn) + _redo().check_carried(root, pid)   # 4
    err += trunk_err
    pending_real = _memory().check_real_project(p, root=root)               # where the platform says it is the part's job
    if platform.real_project_mode() == "part":      # the row real_project_run, asked directly (P3.4b)
        err += pending_real
    else:
        warn += pending_real
    if platform.has("board_io", "git_mirror"):          # Appendix B #18: the post's git copy, where git carries the board
        strip = lambda d: {k: v for k, v in (d or {}).items() if k not in ("proof", "updated_at")}  # noqa: E731
        err += _form().git_copy_has(pid, p, strip)
    err += secrets_in_diff(p, root, warn)                                # 6 (and the added sources, P3.3c)
    err += backport_missing(p, root, pid)                                # 6b, D30: a new rule converts the old cases
    left = _guide().pieces_holding(p)                                        # 7 (D8: a planned piece is next, not open)
    pieces = _guide().pieces_unchecked(p)
    if left:
        pieces.append("pieces still open: %s: finished: %s; not needed: `--status drop --why \"...\"`" % (
            "; ".join("%d. %s" % (x["n"], x["title"][:60]) for x in left)[:300],
            _say("python3 -I .kit/kit.py sub %s %s --status done" % (pid, " ".join(str(x["n"]) for x in left)))))
    from kitcore import stages as _stages                               # 7, RS1: Brief's and Survey's substeps ticked, in order
    err += pieces + _form().plan_errors(p) + _stages.order_errors(p)    # 7, V1a: each plan Item ticked, its cases named
    err += ["report: the form does not read: %s: fix it in %s" % (e, _say("python3 -I .kit/kit.py form %s" % pid)) for e in form_err]
    if not (p.get("watch") or {}).get("query"):                          # OW1: asked, never refused (D8)
        warn.append("watch: none named: what should the next sessions show once this lands? `## watch` in the form "
                    "(`first <Tool> <k> | role part | sessions 3 | pass 3`), or `none: <why>`")
    e_w, n_w = owner_words(pid, p, db_path=db_path)                      # 8, with his words (P3.1c)
    warn += n_w
    err += report_missing(p, pid, root=root) + ["report: " + e for e in e_w + _form().plain_notes(p)]   # 8
    ran, runs = [], {}
    if not err:                                                          # 5, last: the slow one
        lim = int((_posts()._kit_config().get("kit") or {}).get("check_timeout_s") or 0) or None
        sg = None
        if runs_suites(_posts()._kit_config()):
            # DL1 (the owner, 2026-12-12: "done running relevant tests, part applying general fixing, and then
            # automatically running land that tests only what changed between the two"): the suites the change reaches,
            # on the branch merged with the trunk, while the part still holds it; land reuses each pass (D22)
            sg = suites_green(p, pid, root, timeout=lim, out=ran)
        else:
            # D35: a switch that is off is said with where it is set; land still runs them on the merged tree
            warn.append("suites: not run by done: kit.done_runs_suites is false in .kit/config.json (DL1 turns it on); "
                        "land runs them on the merged tree")
        e_c, n_c = ([], []) if sg else check_can_fail(       # 5: the step's own check can fail (P3.1d)
            p, pid, root, timeout=lim, suites_text="".join(ran), runs=runs)
        warn += n_c
        err += [sg] if sg else e_c
    g = _posts()._post_gate()
    gr = lambda *a: common.git(*a, cwd=K("ROOT"))                       # P3.4b: kit.py's _git_run, folded
    # LC1: a proof names the commit it proved: work after it (a step that goes on past its land) is proved again
    same = str((p.get("proof") or {}).get("sha") or "") == gr("rev-parse", "HEAD").stdout.strip()
    if not err and g and not (g.proved(p) and same and (p.get("proof") or {}).get("needs_real") == bool(pending_real)):
        head = gr("rev-parse", "--short", "HEAD").stdout.strip()
        if not _steps()._board_write("update", "posts", pid, {"proof": {"key": g.proof_key(p), "at": _steps()._now_z(), "commit": head,
                                                                   "sha": gr("rev-parse", "HEAD").stdout.strip(),
                                                                   "branch": gr("symbolic-ref", "--short", "-q", "HEAD").stdout.strip(),
                                                                   "needs_real": bool(pending_real),
                                                                   "run": os.environ.get("KIT_RUN_ID", "")}}, env={"KIT_GATE": "done"}):
            warn.append("proof: the board did not take it (is the board server running?): the step cannot be completed without it")
    for e in err:                                                        # F40: each kind of refusal is counted, by itself
        if _posts().refusal_kind(e) in _posts().DONE_COUNTED_KINDS:
            _posts().record_refusal(pid, e, root=root)
    if err:                                                              # R7: a refused done is remembered; a pass logs the redo
        st = _redo().redo_refused(pid, "done", err, root=rroot)
        if st and int(st.get("refusals") or 0) >= 2:
            jl = _redo().redo_jit_line(_redo().redo_cause(st.get("fault") or "its own", st.get("kind") or "refused"), root=rroot, extra=1)
            if jl:
                err.insert(0, jl)
        if st and st.get("loop"):
            err.insert(0, "LOOP (%s): done refused %s (%s). Stop here: do not run done again; run `python3 -I .kit/kit.py "
                          "loop %s` (the kind and the evidence go in your post, your branch is pushed, the orchestrator decides)" % (
                              st.get("loop_kind") or "same refusal", "again with nothing of its last refusal fixed",
                              re.sub(r"\s+", " ", err[0])[:120], pid))
    else:
        rd = _redo().redo_passed(pid, "done", root=rroot, db_path=db_path)
        if rd and not rd.get("error"):
            warn.append("redo logged: done again after %d refusal(s), %s: %s (%.0f min, %d tokens)%s" % (
                rd["refusals"], rd["fault"], rd["kind"], rd["minutes"], rd["tokens"], "".join(
                    "; handed to %s, the step that hit it (D6: never a new step)%s%s" % (
                        x["post"], "; " + x["class_fix"] if x.get("class_fix") else "", "; on the board copy only until its post is sent: `%s` (that step's session or the "
                        "orchestrator: a part sends only its own post)" % x["send"] if x.get("send") else "")
                    if x.get("post") else "; not handed: %s" % x.get("error")
                    for x in rd.get("raised") or [])))
    # CA2 (mb-intent-1455, D8): an OK says what it proved, never a bare OK (R8): its intent's cases, each counted only
    # when a test carrying its id ran and passed in this done's runs
    _done_loop_row(pid, p, root, err)                                     # LG4: never refuses done, only counts it
    lines = (["NOT READY: %s" % pid] if err else ["OK: %s is done; %s" % (pid, _form().cases_line(p, "".join(ran) + str(runs.get("before") or "")))])
    lines += ["  fix: " + e for e in err] + ["  note: " + w for w in warn]
    landed = land_after_done(pid, root or L.ROOT) if not err else None
    if landed:
        lines.append(landed)
    if not err:
        tool = _board_git()._platform_mod.message_tool()     # CA7: the runtime's own tool, from platform.py
        if not tool:
            lines.append("Next: commit and push, run .kit/end_session.py (post %s is complete on the board)." % pid)
        else:
            lines.append("Next: commit and push, run .kit/end_session.py, then %s the orchestrator: Done. Check post %s." % (tool, pid))
    return (1 if err else 0), "\n".join(lines)


# ---------------------------------------------------------------- the landing list (moved from kit.py)
# D9 (the owner, 2026-12-11): among waiting lands, the one that unblocks or speeds up the rest goes first. LQ2 (the owner,
# 2026-12-12: "Is it ordered so that things that stop main from being constantly red are first?"): a fix for a suite red
# on main first, then a change to how land selects or runs suites, then the rest; ties keep the post order.
LANDING_PATH = ("scripts/run_all_tests.py", "kit/kitcore/landing.py", "kit/kitcore/land_claims.py",
                "kit/kitcore/suite_store.py", ".kit/kitcore/landing.py", ".kit/kitcore/land_claims.py",
                ".kit/kitcore/suite_store.py")
# LQ2: the functions of those files that select or run the suites, take a land's claim or keep the passes; an edit
# elsewhere in them (a text, a docstring, another command) is no landing-path change (B2j ranked first for a line)
_SELECT = {"run_all_tests.py": ("suites", "why", "why_since", "pick_since", "static_hit", "untraced_hit", "traced_into",
                                "changed_since", "changed_fns", "counts", "stamps", "register_hit", "register_read",
                                "register_pass", "same_files", "added_or_gone", "run", "main", "refusal", "suite_limit"),
           "landing.py": ("suites_cmd", "suites_gate", "gate_record", "gate_seen", "new_suites", "stream", "land",
                          "land_branch", "land_all", "merged_check", "take_claim", "_pass_gate", "owed_gate"),
           "land_claims.py": ("claim", "release", "lease", "renew", "release_lease", "holder", "overlap", "live", "stale"),
           "suite_store.py": ("passes", "add_passes", "add_pass", "traces", "tested_by", "pull", "push", "migrate")}
RANK_RED, RANK_PATH, RANK_REST = 0, 1, 2


def changed_functions(root, base, ref, path):
    """LQ2: the names of the functions of `path` (as at `ref`) that the change `base`...`ref` edits; None when git or the
    file cannot say (a deleted or unparsable file)."""
    import ast
    d = common.git("diff", "-U0", "%s...%s" % (base, ref), "--", path, cwd=root)
    src = common.git("show", "%s:%s" % (ref, path), cwd=root)
    if d.returncode or src.returncode:
        return None
    lines = []
    for m in re.finditer(r"(?m)^@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", d.stdout):
        start, n = int(m.group(1)), int(m.group(2) or 1)
        lines += list(range(start, start + max(n, 1)))
    try:
        tree = ast.parse(src.stdout)
    except (SyntaxError, ValueError):
        return None
    spans = [(f.lineno, getattr(f, "end_lineno", f.lineno), f.name) for f in ast.walk(tree)
             if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))]
    out = set()
    for ln in lines:
        inner = [sp for sp in spans if sp[0] <= ln <= sp[1]]
        if inner:
            out.add(min(inner, key=lambda sp: sp[1] - sp[0])[2])
    return out


def landing_path_hits(files, fns):
    """LQ2: the landing-path files whose selecting or running functions the change edits, each `file (fn, ...)`.
    `fns`: {file: set of changed function names} (changed_functions); a file with none known counts for nothing."""
    out = []
    for f in LANDING_PATH:
        if f not in files:
            continue
        hit = sorted(set((fns or {}).get(f) or ()) & set(_SELECT.get(os.path.basename(f), ())))
        if hit:
            out.append("%s (%s)" % (f, ", ".join(hit[:4])))
    return out


def _suite_name(x):
    return os.path.splitext(os.path.basename(str(x or "").strip()))[0]


def rank(pid, files, red, fns=None):
    """LQ2: (rank, why) of a waiting land: RANK_RED a fix for a suite red on main, RANK_PATH a change to how land selects
    or runs suites, RANK_REST the others (why '')."""
    files = set(files)
    names = {_suite_name(f) for f in files if f.endswith(".py")}
    hit = sorted(s for s, rp in red.items() if pid in rp or s in names)
    if hit:
        return RANK_RED, "fixes %s, red on main" % ", ".join(hit)
    path = landing_path_hits(files, fns)
    return (RANK_PATH, "changes how land selects or runs suites: %s" % "; ".join(path)) if path else (RANK_REST, "")


def unblocks(pid, files, red, fns=None):
    """D9: why a waiting land goes ahead of the others, or ''. `files`: what its branch changes since the trunk; `red`:
    {suite: [its red-on-main posts]} of the suites red on main now; `fns`: {file: changed function names} (LQ2)."""
    return rank(pid, files, red, fns)[1]


def red_suites(posts):
    """{suite: [its red-on-main posts]} of the suites red on main: every red post not dropped (RM1 drops one once its suite
    passes on main), a complete one still waiting to land included, unlike `red_steps`. A landed stamp is not read: git's
    word on it is landing_steps' own."""
    out = {}
    for pid, p in sorted((posts or {}).items()):
        suite = _step_new()._red_suite(p) if isinstance(p, dict) and not str(pid).startswith("_") else ""
        if suite and not p.get("removed") and "dropped" not in str(L.state.parse_status(p).raw or "").lower():
            out.setdefault(_suite_name(suite), []).append(pid)
    return out


def land_order(rows):
    """D9, LQ2: red-on-main fixes first, then landing-path changes, then the rest (`rank`; a row with only `first` set
    counts as a landing-path one); each group keeps its order."""
    return sorted(rows, key=lambda r: r.get("rank", RANK_PATH if r.get("first") else RANK_REST))


def _branch_fns(p, root, files):
    """LQ2: {landing-path file: the functions the step's branch changes in it}."""
    ref = step_ref(p, root)
    if not ref:
        return {}
    base = L.state._trunk_ref(root)
    out = {}
    for f in files:
        if f in LANDING_PATH and f.endswith(".py"):
            fn = changed_functions(root, base, ref, f)
            if fn:
                out[f] = fn
    return out


def trunk_passes(root):
    """LQ2: {suite: when the newest trunk commit that noted it passed was made (ISO)}, from the runner's notes
    (RM1's kit-tests ref) on the trunk's own commits; {} when there are none here."""
    ref = L.state._trunk_ref(root)
    r = common.git("notes", "--ref", _step_new().RED_NOTES_REF, "list", cwd=root)
    out = {}
    for ln in (r.stdout.splitlines() if r.returncode == 0 else []):
        c = ln.split()[-1] if ln.split() else ""
        if not c or common.git("merge-base", "--is-ancestor", c, ref, cwd=root).returncode:
            continue
        try:
            d = json.loads(common.git("notes", "--ref", _step_new().RED_NOTES_REF, "show", c, cwd=root).stdout or "{}")
        except ValueError:
            continue
        at = common.git("log", "-1", "--format=%cI", c, cwd=root).stdout.strip()
        for suite in (d.get("passed") or {}) if isinstance(d, dict) else {}:
            if at and _iso(at) > _iso(out.get(suite, "")):
                out[suite] = at
    return out


def _iso(t):
    """An ISO time as UTC 'YYYY-MM-DDTHH:MM:SS' (git's %cI carries an offset), '' when none."""
    from datetime import datetime, timezone
    try:
        return datetime.fromisoformat(str(t).replace("Z", "+00:00")).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    except ValueError:
        return ""


def stale_red(p, green, root=None, git=True):
    """LQ2: why a red-on-main post is no longer a fix to land ('' when it still is): its suite passed on the trunk's
    commit (RM1's note), or on a trunk commit made after the post was filed (`green` a {suite: when} map, trunk_passes),
    or the trunk has no such suite file any more."""
    suite = _step_new()._red_suite(p)
    if not suite:
        return ""
    name = _suite_name(suite)
    if isinstance(green, dict):
        when = max((v for k, v in green.items() if _suite_name(k) == name), key=_iso, default="")
        filed = str(p.get("created_at") or "")
        if when and filed and _iso(when) > _iso(filed):
            return ("its suite %s passed on the trunk at %s, after this post was filed (%s): nothing left to fix; drop it "
                    "(`kit.py step drop`)" % (name, _iso(when), _iso(filed)))
    elif name in {_suite_name(x) for x in green or ()}:
        return "its suite %s passes on main now (RM1's note on the trunk): nothing left to fix; drop it (`kit.py step drop`)" % name
    if git and "/" in suite and common.git("cat-file", "-e", "%s:%s" % (L.state._trunk_ref(root), suite), cwd=root).returncode:
        return "its suite %s is no longer on the trunk: nothing left to fix; drop it (`kit.py step drop`)" % suite
    return ""


def _branch_files(p, root):
    """The files a step's branch changes since it left the trunk ([] when git cannot say)."""
    ref = step_ref(p, root)
    if not ref:
        return []
    r = common.git("diff", "--name-only", "%s...%s" % (L.state._trunk_ref(root), ref), cwd=root)
    return r.stdout.split() if r.returncode == 0 else []


def continued_done(p, pr, br):
    """LC1: a step that landed once and goes on (`continues`, or its status says so) is ready again when `done` passed
    on its branch's tip and no piece is open or doing (the planned ones are for after this land)."""
    st = str(L.state.parse_status(p).raw or "")
    if not (p.get("continues") or st.startswith("in progress: landed at")) or not pr.get("sha"):
        return False
    if any(str(x.get("status") or "").lower() in ("open", "doing") for x in p.get("subtasks") or [] if isinstance(x, dict)):
        return False
    root, sha = L.K("ROOT"), str(pr["sha"])
    tip = common.git("rev-parse", "-q", "--verify", "refs/remotes/origin/" + br, cwd=root).stdout.strip()
    if not tip or common.git("merge-base", "--is-ancestor", sha, tip, cwd=root).returncode:
        return False
    since = common.git("diff", "--name-only", sha, tip, cwd=root).stdout.split()
    return all(f.startswith(".board/memory/redo/") for f in since)     # only done's own redo rows after its proof


def landing_steps(posts, git=True):
    """[{post, part, branch, commit, seen, check, review, landed, held, why, first}] of the steps that have work of their own
    on a branch: which may reach the trunk, and why one may not yet. In landing order (D9): `first` says why a step goes
    ahead of the rest."""
    K = L.K
    _state = L.state
    g, hold, out = _posts()._post_gate(), _launch().lands_after_review(), []
    # RZ1: a shallow clone's ancestry stops at its boundary, so a commit there reads off the trunk though it is on it
    # (85 stamps called false on a web clone, 26 after its fetch): no stamp is judged off the trunk on a cut history
    full = bool(git) and _board_facts().history_full()
    for pid, p in sorted(posts.items()):
        if pid.startswith("_") or not isinstance(p, dict) or p.get("removed") or g is None or not g.is_step(p):
            continue
        pr = p.get("proof") if isinstance(p.get("proof"), dict) else {}
        br = _state.post_branch(p)
        st, rv = str(_state.parse_status(p).raw or "").lower(), str(p.get("review") or "").lower()
        if not br or p.get("landed") or str(p.get("column") or "") == "done" or st in ("done", "dropped", "planned"):
            if not (br and p.get("landed")):
                continue
        why = ""
        cont = bool(hold and br and continued_done(p, pr, br))   # LC1: landed once, its new work done proved: it lands
        if hold and not p.get("landed") and not cont:
            if not _state.is_complete_status(_state.parse_status(p).raw):
                # a step from before the proofs is nobody's to hold: only one under way, or one `done` proved
                why = "it is not complete yet (status %s)" % (_state.parse_status(p).raw or "?") if pr or "progress" in st else ""
            elif not pr:
                why = ""                                     # complete before this rule: its work landed the old way
            elif not _launch()._step_needs_review(p):
                why = ""
            elif not rv:
                why = "its milestone review has no verdict yet"
            elif rv == "stop":
                why = "its review said stop: the owner decides"
            elif rv == "redirect" and str(pr.get("sha") or "") and str(pr.get("sha")) == str(p.get("review_commit") or ""):
                why = "its review said redirect and nothing was fixed since: fix what it asked (no second review)"
        seen, landed, newer = str(p.get("review_commit") or ""), str(p.get("landed") or ""), []
        undone = ""
        fact = _state.landed(p, pid)
        if landed and git and not _state.is_complete_status(_state.parse_status(p).raw) and fact.stamp is False:
            undone, landed = landed, ""                  # RA1: a stamp with no commit of the step's own is undone
            _board_facts().unstamp_landed(pid, p, undone)
        if landed and git:                               # BT2: complete or not, the stamp land reads is git's word
            fx = fact.restamp                            # (land said "already on the trunk" for RA1, IG1, CL93)
            if fx:
                undone = landed
                p.update(fx)
                _steps()._board_write("update", "posts", pid, fx, env={"KIT_ACTOR": _board_facts().LANDED_ACTOR})
                landed = str(p.get("landed") or "")
            if landed and full and _state.landed(p, pid).off:    # its own work since is not there: land it, whatever the stamp
                undone, landed = undone or landed, ""
                if not _state.is_complete_status(_state.parse_status(p).raw):
                    _board_facts().unstamp_landed(pid, p, undone)  # an open step's stamp is no fact then (BL1, 18 commits off main)
        if cont and full and common.git("merge-base", "--is-ancestor", str(pr["sha"]), _state._trunk_ref(),
                                       cwd=K("ROOT")).returncode:
            undone, landed, seen = undone or landed, "", str(pr["sha"])   # LC1: the old stamp is not this work's
        elif not landed and git:
            seen = _launch().reviewed_commit(pid, p, seen)
            now_fact = _state.landed(p, pid, seen=seen)
            landed, newer = now_fact.commit, now_fact.newer
            if landed:
                why = ""                                 # on the trunk is landed, however it got there
        real_pending, anyway, why_first = False, None, why
        if pr and not landed and _goal_audit().real_run_pending(p):    # G1: a real-project run still owed holds it, unless the owner said so
            real_pending = True
            anyway = _goal_audit().owner_anyway(pid, p)
            if not anyway:
                why = "; ".join(x for x in (why, "its real-project run is pending (`real_project` %s): the orchestrator runs it and "
                                            "writes {\"project\", \"command\", \"output\"} there; or the owner writes `--anyway <why>` "
                                            "under its post" % ("says pending" if p.get("real_project") else "missing")) if x)
        out.append({"post": pid, "part": p.get("part"), "branch": br, "commit": pr.get("sha") or "", "seen": seen,
                    "check": p.get("check") or "", "review": rv, "landed": landed, "held": bool(why), "why": why,
                    "found": bool(landed and not p.get("landed")), "newer": newer, "real_pending": real_pending, "undone": undone,
                    "anyway": anyway, "held_real_only": bool(real_pending and not anyway and not why_first),
                    "ready": bool(hold and pr and _state.is_complete_status(_state.parse_status(p).raw) and not why and not landed)})
    green = trunk_passes(L.ROOT) if git else {}
    for s in out:                                   # LQ2: a red post whose suite is green on main or gone is not ready
        why_stale = "" if s["landed"] else stale_red(posts[s["post"]], green, L.ROOT, git)
        if why_stale:
            s.update(ready=False, held=True, why="; ".join(x for x in (s["why"], why_stale) if x), stale=True)
    red = red_suites({k: v for k, v in posts.items() if not any(s["post"] == k and s.get("stale") for s in out)})
    for s in out:
        files = _branch_files(posts[s["post"]], L.ROOT) if git else []
        r, why = (RANK_REST, "") if s["landed"] or s.get("stale") else rank(
            s["post"], files, red, _branch_fns(posts[s["post"]], L.ROOT, files) if git else {})
        s["rank"], s["first"] = r, why
    return land_order(out)


def land_lines(posts, train=None, skip=None):
    """The steps whose work is not on the trunk yet, for a session that would build on it or has to land it."""
    K = L.K
    nt = _steps()._norm_train
    out, undone = [], []
    for s in _launch().landing_steps(posts):
        if s.get("undone") and not (train and nt(posts[s["post"]].get("train")) != nt(train)):
            undone.append(s)
        if s.get("found") and not (train and nt(posts[s["post"]].get("train")) != nt(train)):
            _board_facts().mark_landed(s)                           # CL71: on the trunk already, said once and marked
            out.append("- %s (`%s`) is on the trunk (at %s): marked landed%s" % (
                s["part"], s["post"], s["landed"][:9], "; %d newer commit(s) on `%s`, not reviewed" % (len(s["newer"]), s["branch"])
                if s["newer"] else ""))
            continue
        if s["landed"] or s["post"] == skip or not (s["held"] or s["ready"]) or (train and nt(posts[s["post"]].get("train")) != nt(train)):
            continue
        out.append("- %s (`%s`) on branch `%s`: %s%s" % (s["part"], s["post"], s["branch"], s["why"] if s["held"] else
                                                        "%s: `python3 -I .kit/kit.py land %s`" % (_board_facts().ready_label(posts[s["post"]]), s["post"]),
                                                        "; lands first (D9: %s)" % s["first"] if s.get("first") else ""))
    if len(undone) == 1:
        s = undone[0]
        out.insert(0, "- %s (`%s`): its landed stamp (at %s) was false, no commit of its own is on the trunk: undone (RA1)" % (
            s["part"], s["post"], s["undone"][:9]))
    elif undone:                    # M1, say it once: one line for them all, each by its part name (its post: `kit.py post`)
        out.insert(0, "- %d steps' landed stamps were false, no commit of their own is on the trunk: undone (RA1): %s" % (
            len(undone), ", ".join(sorted({str(s["part"]) for s in undone}))))
    return out



def _short(text, n):
    t = " ".join(str(text or "").split())
    return t if len(t) <= n else t[:n - 1].rstrip() + "…"


SHALLOW_LINE = ("- landed stamps not checked: this clone is shallow and could not be deepened (`python3 -I .kit/kit.py "
                "facts` deepens it)")


def land_summary(posts, gap=None):
    """RZ1 (the owner, 2026-12-12: "Why is resume so long now?"): the orchestrator resume's view of the work not on the
    trunk: what was found landed, the steps ready to land now (one line each, in landing order), and the rest counted,
    each list behind `kit.py trunk-gap`. `gap` is (branches, open plan rows) from kitcore.trunk_gap, or None."""
    found, ready, held, undone = [], [], 0, 0
    for s in _launch().landing_steps(posts):
        undone += bool(s.get("undone"))
        if s.get("found"):
            _board_facts().mark_landed(s)                           # CL71: on the trunk already, said once and marked
            found.append("- %s (`%s`) is on the trunk (at %s): marked landed" % (s["part"], s["post"], s["landed"][:9]))
        elif not s["landed"] and s["ready"]:
            ready.append("- %s `%s`: %s%s" % (s["part"], s["post"], _board_facts().ready_label(posts[s["post"]]).split(" (")[0],
                                              "; lands first (D9: %s)" % _short(s["first"], 60) if s.get("first") else ""))
        elif not s["landed"] and s["held"]:
            held += 1
    out = ([] if _board_facts().history_full() else [SHALLOW_LINE]) + found
    if ready:
        out += ["- %d ready to land now, in landing order (each: `python3 -I .kit/kit.py land <post>`):" % len(ready)] + \
            ["  " + x for x in ready]
    rest = ["%d held (not complete, a review, a real-project run or a stale red)" % held] if held else []
    rest += ["%d landed stamps undone (RA1)" % undone] if undone else []
    if gap:
        rest += ["%d branches and %d open plan rows not on the trunk" % gap]
    if rest:
        out.append("- %s: `python3 -I .kit/kit.py trunk-gap` lists each" % ", ".join(rest))
    return out


# BG1: `kit.py land --bg` and `done --bg` run detached, so the orchestrator never waits on a merge or the suites. The
# result is a file the next `kit.py resume` shows once; nothing is triggered by a task checkbox.
BG_ENV = "KIT_BG_RESULT"


def bg_file(pid, root=None):
    """run_dir()/land/<post>.json: where a background land or done leaves its result."""
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", str(pid or "")).strip("_") or "step"
    return os.path.join(common.run_dir(root), "land", safe + ".json")


def bg_start(cmd, pid, kit_path, root):
    """`kit.py <cmd> <post>` again, detached from this session: (process id, result file). An older result for the same
    post is replaced."""
    path = bg_file(pid, root)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.isfile(path):
        os.remove(path)
    p = subprocess.Popen([sys.executable, "-I", kit_path, cmd, pid], cwd=root, env=dict(os.environ, **{BG_ENV: path}),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
    return p.pid, path


def bg_record(cmd, pid, rc, text):
    """In the detached run: its result, written where `bg_start` said (nothing when this run is not a background one)."""
    path = os.environ.get(BG_ENV)
    if not path:
        return None
    os.makedirs(os.path.dirname(path), exist_ok=True)
    row = {"cmd": cmd, "post": pid, "rc": int(rc), "ok": rc == 0, "text": str(text or ""), "process": os.getpid(),
           "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(row, fh, ensure_ascii=False)
    os.replace(tmp, path)
    return path


def bg_results(root=None):
    """Every finished background result, each read once: the file goes once it is read (`resume` says it)."""
    d = os.path.join(common.run_dir(root), "land")
    out = []
    for f in sorted(glob.glob(os.path.join(d, "*.json"))):
        try:
            with open(f, encoding="utf-8") as fh:
                row = json.load(fh)
        except (OSError, ValueError):
            continue
        out.append(row)
        try:
            os.remove(f)
        except OSError:
            pass
    return out


def bg_lines(root=None):
    """The resume's lines for the background results: one per land or done that finished since the last resume."""
    rows = bg_results(root)
    if not rows:
        return []
    out = ["", "## Background results (shown once)"]
    for r in rows:
        lines = [x for x in str(r.get("text") or "").strip().splitlines() if x.strip()] or ["(no output)"]
        out.append("- %s %s: %s at %s: %s" % (r.get("cmd"), r.get("post"), "ok" if r.get("ok") else "FAILED (rc %s)" % r.get("rc"),
                                              r.get("at"), lines[-1][:200]))
        if not r.get("ok"):                      # O3: a failure is said whole (its last 40 lines), never its last line
            out += ["    " + x for x in lines[-40:]]
    return out

def _goal_audit():
    """kitcore.goal_audit, imported at the call (P3.4b: a piece of kit.py made a module; it imports landing, which
    imports this module)."""
    from kitcore import goal_audit
    return goal_audit


def _form():
    """kitcore.form, imported at the call (as _goal_audit: it imports landing, which imports this module)."""
    from kitcore import form
    return form


def _memory():
    """kitcore.memory, imported at the call (it imports landing, which imports this module)."""
    from kitcore import memory
    return memory


def _launch():
    """kitcore.launch, imported at the call (it imports landing, which imports this module)."""
    from kitcore import launch
    return launch


def _redo():
    """kitcore.redo, imported at the call (it imports landing, which imports this module)."""
    from kitcore import redo
    return redo


def _board_facts():
    """kitcore.board_facts, imported at the call (it imports landing, which imports this module)."""
    from kitcore import board_facts
    return board_facts


def _guide():
    """kitcore.guide, imported at the call (it imports landing, which imports this module)."""
    from kitcore import guide
    return guide


def _board_git():
    """kitcore.board_git, imported at the call (it imports landing, which imports this module)."""
    from kitcore import board_git
    return board_git


def _step_new():
    """kitcore.step_new, imported at the call (it imports landing, which imports this module)."""
    from kitcore import step_new
    return step_new


def _posts():
    """kitcore.posts, imported at the call (it imports landing, which imports this module)."""
    from kitcore import posts
    return posts


def _steps():
    """kitcore.steps, imported at the call (it imports landing, which imports this module)."""
    from kitcore import steps
    return steps


from kitcore import landing as L  # noqa: E402  (last: landing re-exports these names, so either imports first)
