#!/usr/bin/env python3
"""End a session's work ON the trunk (origin: anlonlt/harmonize .claude/skills/story/scripts/end-session.sh).

    python3 -I .kit/end_session.py [--branch-only]

Every session starts from the trunk (`kit.main_branch`, default main) and ends on it, so the next session, the board
and the owner see one history, not a pile of branches. In order, stopping at the first fault (nothing is pushed then):
  1. no uncommitted change (commit by name first);
  2. push this branch (`-u`), with retries;
  3. a step's branch (or a part's session) stops here: `kit.py land` is the one way onto the trunk (RG1);
  4. otherwise, unless --branch-only: the branch lands through `kit.py land --branch` (R30: merged on the trunk as it is
     now, its suites run on the merged tree, pushed never forced, the branch dropped once landed); commits made on
     the trunk itself land from a branch of their own (`land/<trunk>-<commit>`).
The owner's standing permission to push the trunk is asked once at install (README step 2) and written in CLAUDE.md;
without it, --branch-only is the default (`kit.trunk_push: false` in .kit/config.json).
"""
import json
import os
import subprocess
import sys
import time

def _test_guard():
    """CL48: in a test run (KIT_TEST set) a write to a board, a mirror or a remote outside a temp folder is refused
    (kit/test_guard.py, every git command checked first); None outside a test run."""
    if not os.environ.get("KIT_TEST"):
        return None
    if sys.modules.get("kit_test_guard"):
        return sys.modules["kit_test_guard"]
    import importlib.util
    here = os.path.dirname(os.path.abspath(__file__))
    for f in [os.path.join(d, "test_guard.py") for d in (here, os.path.join(here, "..", "kit"), os.path.join(here, ".."))] + \
            [os.environ.get("KIT_TEST_GUARD") or ""]:     # a test's hand-made copy of a few scripts: the runner's
        if f and os.path.isfile(f):
            spec = importlib.util.spec_from_file_location("kit_test_guard", f)
            mod = importlib.util.module_from_spec(spec)
            sys.modules["kit_test_guard"] = mod
            spec.loader.exec_module(mod)
            mod.install()
            return mod
    raise SystemExit("KIT_TEST: REFUSED: test_guard.py is not next to %s: a test run writes nothing without it" % __file__)


_TEST_GUARD = _test_guard()


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KEEP = ("board-mirror", "kit-usage", "kit-traces", "kit-runlogs")


def final_board_sync():
    """CL16: the board's last state to its git copy (board-mirror) before this session ends; never blocks on the
    network (the line says what happened; a failure is retried by the next sync)."""
    kit = os.path.join(ROOT, ".kit", "kit.py")
    if not os.path.isfile(kit):
        return ""
    try:
        r = subprocess.run([sys.executable, "-I", kit, "mirror-sync", "--final"], capture_output=True, text=True,
                           timeout=150, cwd=ROOT)
        return (r.stdout.strip().splitlines() or [r.stderr.strip()[-200:] or "mirror-sync: no output"])[-1]
    except (OSError, subprocess.SubprocessError) as e:
        return "mirror-sync: NOT DONE: %s" % e


def git(*a, check=False):
    r = subprocess.run(["git", "-C", ROOT] + list(a), capture_output=True, text=True)
    if check and r.returncode:
        raise SystemExit("end-session: git %s failed: %s" % (" ".join(a), (r.stderr or r.stdout).strip()[-300:]))
    return r


def push(*a):
    for i in range(5):
        r = git("push", *a)
        if r.returncode == 0:
            redo_push(0, "")
            return True
        time.sleep(2 ** i)
    why = (r.stderr or r.stdout).strip()[-300:]
    print(why)
    redo_push(1, why or "push refused")
    return False


def write_facts():
    """BT2 (the owner, 2026-12-05: "If the board reflects git at all times, there would never be problems with the
    commands giving outdated information"): the steps this push carried are written on the board now (`kit.py facts`),
    its lines printed (an Artifact board: the writes to make). Never fails the end."""
    kp = os.path.join(ROOT, ".kit", "kit.py")
    if not os.path.isfile(kp):
        return
    try:
        git("fetch", "-q", "origin")
        # signal: its own exit decides; the timeout only stops a facts pass that hangs (0.85 s on the live board)
        r = subprocess.run([sys.executable, "-I", kp, "facts"], cwd=ROOT, capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.SubprocessError) as e:
        print("end-session: the board was not written from git (%s): `python3 -I .kit/kit.py facts`" % e)
        return
    txt = (r.stdout or r.stderr).strip()
    if txt:
        print("end-session: " + txt.replace("\n", "\n  "))


def redo_push(code, why):
    """RF1: the redo log hears the push's real result (`landing.py redo-push`): a refused push remembered, the push
    that passes next written as one row. Best effort: never changes the end of the session."""
    lp = os.path.join(ROOT, ".kit", "landing.py")
    if not os.path.isfile(lp):
        return
    try:
        subprocess.run([sys.executable, "-I", lp, "redo-push", str(code)] + ([why] if why else []), cwd=ROOT,
                       # signal: the call's own exit decides; the timeout only stops a `landing.py redo-push` that hangs
                       capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        pass


def waits_for_review(branch, seen=None):
    """(step, why): the step whose work this branch is, while it is held (not complete yet, a milestone step's review
    not `continue`, a real-project run pending: `why` says which); None: land now. A board that cannot be read holds the
    branch of a part (its work is on origin either way), never anyone else's. SW1: the reason is the real one.
    `seen` (a list) gets every step of this branch, held or not: RG1 reads it."""
    kit = os.path.join(ROOT, ".kit", "kit.py")
    if not os.path.isfile(kit) or not os.path.isfile(os.path.join(ROOT, ".kit", "landing.py")):
        return None
    try:
        r = subprocess.run([sys.executable, "-I", kit, "landing", "--branch", branch], capture_output=True, text=True, timeout=60, cwd=ROOT)
        got = json.loads(r.stdout)["steps"]
        if seen is not None:
            seen.extend(s["post"] for s in got)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as e:
        why = ""                                      # M15: a board it cannot read is said, never a quiet "nothing held"
        try:
            why = json.loads(r.stdout).get("error") or ""
        except Exception:  # noqa: BLE001
            why = why or str(e)
        held = ("its step", "the board cannot be read here") if os.environ.get("KIT_ROLE") == "part" else None
        print("end-session: cannot tell whether %s is held (%s): %s" % (
            branch, why or e, "held, as a part's branch is" if held else "it lands; `kit.py land` holds none it cannot read"))
        return held
    return next(((s["post"], s.get("why") or "held") for s in got if s["held"]), None)


def release_lease():
    """CL82: an orchestrator signing out releases its local-leader lease (board/leader.json), so the web session makes
    the Artifact sync; `--mine`: a part's or anyone else's end leaves a lease it does not hold untouched."""
    kit = os.path.join(ROOT, ".kit", "kit.py")
    if not os.path.isfile(kit):
        return
    try:
        r = subprocess.run([sys.executable, "-I", kit, "leader", "release", "--mine"], capture_output=True, text=True,
                           timeout=150, cwd=ROOT)
    except (OSError, subprocess.SubprocessError) as e:
        print("end-session: leader lease NOT released (%s)" % e)
        return
    out = (r.stdout or r.stderr).strip()
    if r.returncode or "not released" not in out:
        print("end-session: " + (out.splitlines()[-1] if out else "leader release failed (%d)" % r.returncode))


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    try:
        k = json.load(open(os.path.join(ROOT, ".kit", "config.json"), encoding="utf-8")).get("kit", {})
    except (OSError, ValueError):
        k = {}
    trunk = k.get("main_branch", "main")
    branch_only = "--branch-only" in argv or not k.get("trunk_push", False)
    head = git("rev-parse", "--abbrev-ref", "HEAD")
    if head.returncode or not head.stdout.strip():    # M15 (R4): git hidden or broken is said, nothing is pushed
        print("end-session: STOP: git does not work in this checkout (%s): %s. Nothing was pushed. On agy: run it again "
              "with BypassSandbox: true." % (ROOT, (head.stderr or head.stdout).strip()[-300:] or "exit %d" % head.returncode))
        return 1
    branch = head.stdout.strip()
    if branch == "HEAD":
        raise SystemExit("end-session: detached HEAD: nothing to push")
    st = git("status", "--porcelain")
    if st.returncode:
        print("end-session: STOP: git status failed: %s. Nothing was pushed." % (st.stderr or st.stdout).strip()[-300:])
        return 1
    dirty = st.stdout.strip()
    if dirty:
        print("end-session: changes are not committed; commit them by name, then run again:\n" + "\n".join(
            "    " + l for l in dirty.splitlines()[:20]))
        return 1
    usage = os.path.join(ROOT, ".kit", "usage.py")
    if os.path.isfile(usage):  # CL37: this session's usage rows onto the ledger branch (the working tree is untouched)
        try:  # this session's own row first (a two-repo session runs no project hook), then the ledger push
            subprocess.run([sys.executable, "-I", usage, "--root", ROOT, "self", "--no-push"], capture_output=True,
                           text=True, timeout=60)
            u = subprocess.run([sys.executable, "-I", usage, "--root", ROOT, "push"], capture_output=True, text=True,
                               timeout=120)
            print("end-session: usage ledger: " + (u.stdout.strip() or u.stderr.strip()[-200:] or "?"))
        except (OSError, subprocess.SubprocessError):
            pass
    print("end-session: board: " + final_board_sync())
    release_lease()
    if branch == trunk and branch_only:
        print("end-session: refusing to push directly to trunk '%s' (--branch-only, or no standing permission: kit.trunk_push is false). Commit on a feature branch instead." % trunk)
        return 1
    if branch != trunk:
        if not push("-u", "origin", branch):
            print("end-session: pushing %s failed; nothing else done" % branch)
            return 1
        print("end-session: %s pushed (%s)" % (branch, git("rev-parse", "--short", "HEAD").stdout.strip()))
        steps = []
        held = None if branch_only else waits_for_review(branch, steps)
        if held:
            print("end-session: %s is not on %s yet: %s is held: %s. It lands once that is resolved (`kit.py land %s`)"
                  % (branch, trunk, held[0], held[1], held[0]))
            return 0
        if branch_only:
            print("end-session: the trunk is not moved (--branch-only, or no standing permission: kit.trunk_push)")
            return 0
        if steps or os.environ.get("KIT_ROLE") == "part":
            # RG1: a step's branch reaches the trunk only through `kit.py land` (its suites run on the merged tree there);
            # end-session pushes it and stops, whatever `kit.land` says
            print("end-session: %s is a step's branch: it reaches %s only through `kit.py land %s`; nothing merged"
                  % (branch, trunk, steps[0] if steps else "<post>"))
            return 0
    return land_through_land(branch, trunk)


def land_through_land(branch, trunk):
    """TR2 (R30: `kit.py land` is the only way onto the trunk; orch14-lf2-rule reached main with no suites run): this
    branch, or the trunk's own new commits on a branch of their own, lands through `land --branch`: merged on the trunk
    as it is now, the suites it reaches run on the merged tree, pushed never forced, the branch dropped once landed."""
    if branch in KEEP:                                # the board's copy and the usage ledger never go onto the trunk
        print("end-session: %s is the kit's own branch: pushed, never landed" % branch)
        return 0
    if git("fetch", "-q", "origin", trunk).returncode:
        print("end-session: cannot fetch %s; the trunk is not moved" % trunk)
        return 1
    if git("merge-base", "--is-ancestor", "HEAD", "origin/" + trunk).returncode == 0:
        print("end-session: nothing to land: all of %s is on %s" % (branch, trunk))
        return 0
    br = branch
    if branch == trunk:                               # commits made on the trunk itself: a branch of their own first
        br = "land/%s-%s" % (trunk, git("rev-parse", "--short", "HEAD").stdout.strip())
        if not push("origin", "HEAD:refs/heads/" + br):
            print("end-session: pushing %s failed; the trunk is not moved" % br)
            return 1
    kit = os.path.join(ROOT, ".kit", "kit.py")
    if not os.path.isfile(kit):
        print("end-session: no .kit/kit.py here, so no `kit.py land`: %s is pushed, the trunk is not moved (R30)" % branch)
        return 1
    tip = git("rev-parse", "HEAD").stdout.strip()
    print("end-session: %s reaches %s through `kit.py land --branch %s` (R30)" % (branch, trunk, br), flush=True)
    # signal: land's own exit decides; its output goes to this terminal as it runs (D19), never cut; RL1 keeps its log
    rc = subprocess.run([sys.executable, "-I", kit, "land", "--branch", br, "--title=end-session: " + branch],
                        cwd=ROOT).returncode
    git("fetch", "-q", "origin", trunk)
    # a land that said 0 without landing (another land held the claim) is not a land: the trunk must hold the tip
    landed = rc == 0 and git("merge-base", "--is-ancestor", tip, "origin/" + trunk).returncode == 0
    if not landed:
        print("end-session: %s is NOT on %s: land refused it (above); %s keeps it" % (branch, trunk, br))
        return 1
    if branch == trunk:
        git("merge", "-q", "--ff-only", "origin/" + trunk)        # this checkout's trunk follows the landed one
    write_facts()                                     # BT2: git writes the board once the land took, never before
    return 0

if __name__ == "__main__":
    sys.exit(main())
