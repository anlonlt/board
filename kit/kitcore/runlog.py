"""kitcore.runlog (RL1): every done and land run keeps its whole output, one file per run, readable from any clone.

The owner, 2026-12-12: "why does done not keep a log". Done kept a proof stamp and land only printed; their output lived
in a terminal or a file the caller chose, and was lost with the container. Now a run's output is written as it is
printed to .kit/run/logs/<id>.log (its path said first), kept on refs/kit/runs/<id> here and added as one file to
the kit-runlogs branch (one entry per run, D28; pushed to a branch, the only refs the web's git proxy takes). The id names its post, so `kit.py runlog --post <post>` lists a post's runs
from git; the post itself carries a run's id only inside the writes the run already makes (done's proof, land's stamp):
a field written after each run would change the post every time, and done would always have a write to send (NL1).
"""
import datetime
import io
import os
import re
import sys
import uuid

REF = "refs/kit/runs/"
KEEP_ON_POST = 10          # signal: the post names its last few runs; every run stays on its ref
REFUSED = re.compile(r"^\s*(?:NOT READY|NOT LANDED|REFUSED|fix:|.*: NOT LANDED)")


def new_id(cmd, post=""):
    """A run's id: when, what, its post, and a few random letters (two runs never share one)."""
    p = re.sub(r"[^a-z0-9-]+", "-", str(post or "").lower()).strip("-")[:48]
    return "%s-%s-%s%s" % (datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ"), cmd,
                           (p + "-") if p else "", uuid.uuid4().hex[:6])


def of_post(root, post, remote="origin"):
    """The ids of a post's runs, newest last, from the kit-runlogs branch (and this clone's own refs)."""
    from kitcore import common
    p = re.sub(r"[^a-z0-9-]+", "-", str(post or "").lower()).strip("-")[:48]
    _fetch(root, remote)
    ids = {n[:-4] for n in common.git("ls-tree", "--name-only", REMOTE_REF, cwd=root).stdout.split() if n.endswith(".log")}
    ids |= {n[len(REF):] for n in common.git("for-each-ref", "--format=%(refname)", REF, cwd=root).stdout.split()}
    return sorted(i for i in ids if re.match(r"^\d{8}T\d{6}Z-\w+-%s-[0-9a-f]{6}$" % re.escape(p), i))


def log_path(root, rid):
    return os.path.join(root, ".kit", "run", "logs", rid + ".log")


class Tee(io.TextIOBase):
    """What is printed goes to the terminal as before, and to the run's file."""

    def __init__(self, out, fh):
        self.out, self.fh = out, fh

    def write(self, s):
        self.fh.write(s)
        self.fh.flush()
        return self.out.write(s)

    def flush(self):
        self.out.flush()
        self.fh.flush()


def refused_lines(text):
    """The lines of a run that refused it (NOT READY, NOT LANDED, a fix line), as printed."""
    return [ln.strip()[:300] for ln in text.splitlines() if REFUSED.match(ln)][:12]


BRANCH = "kit-runlogs"       # orch15, 2026-12-12: the web's git proxy refuses refs outside refs/heads/ (HTTP 403)
REMOTE_REF = "refs/remotes/origin/" + BRANCH


def _fetch(root, remote):
    from kitcore import common
    # signal: a fetch of one branch; git's exit decides, the number only stops one that hangs on the network
    return common.git("fetch", "-q", remote, "+refs/heads/%s:%s" % (BRANCH, REMOTE_REF), cwd=root, timeout=120)


def store(root, rid, path, remote="origin", tries=3):
    """The run's file kept on refs/kit/runs/<id> here and added to the kit-runlogs branch (one file per run, D28),
    pushed never forced: a branch that moved meanwhile is read again. '' or what failed (never fatal)."""
    import tempfile
    from kitcore import common
    blob = common.git("hash-object", "-w", path, cwd=root).stdout.strip()
    tree = common.git("mktree", cwd=root, input="100644 blob %s\t%s.log\n" % (blob, rid)).stdout.strip()
    c = common.git("-c", "user.name=board kit", "-c", "user.email=kit@localhost", "commit-tree", tree, "-m",
                   "run " + rid, cwd=root).stdout.strip() if tree else ""
    if not c or common.git("update-ref", REF + rid, c, cwd=root).returncode:
        return "log: not kept on %s%s (git could not write it)" % (REF, rid)
    if os.environ.get("KIT_TEST"):                    # a suite's own run keeps its log in its clone, never pushed
        return ""
    why = ""
    for _ in range(tries):
        _fetch(root, remote)
        parent = common.git("rev-parse", "-q", "--verify", REMOTE_REF, cwd=root).stdout.strip()
        with tempfile.TemporaryDirectory(prefix="kit-runlog-") as d:
            env = dict(os.environ, GIT_INDEX_FILE=os.path.join(d, "index"))
            if parent:
                common.git("read-tree", parent, cwd=root, env=env)
            common.git("update-index", "--add", "--cacheinfo", "100644,%s,%s.log" % (blob, rid), cwd=root, env=env)
            t = common.git("write-tree", cwd=root, env=env).stdout.strip()
        cc = common.git("-c", "user.name=board kit", "-c", "user.email=kit@localhost", "commit-tree", t,
                        *(["-p", parent] if parent else []), "-m", "run " + rid, cwd=root).stdout.strip()
        # signal: git's exit decides; the number only stops a push that hangs on the network
        r = common.git("push", "-q", remote, "%s:refs/heads/%s" % (cc, BRANCH), cwd=root, timeout=120)
        if r.returncode == 0:
            common.git("update-ref", REMOTE_REF, cc, cwd=root)
            return ""
        why = (r.stderr or r.stdout).strip()[-160:]
    return "log: kept here on %s%s, not pushed to %s (%s)" % (REF, rid, BRANCH, why or "the branch kept moving")


def read(root, rid, remote="origin"):
    """(text, where) of run `rid`: this clone's file, its own ref, else the kit-runlogs branch (fetched first)."""
    from kitcore import common
    p = log_path(root, rid)
    if os.path.isfile(p):
        with open(p, encoding="utf-8", errors="replace") as fh:
            return fh.read(), p
    r = common.git("show", "%s%s:%s.log" % (REF, rid, rid), cwd=root)
    if r.returncode == 0:
        return r.stdout, REF + rid
    _fetch(root, remote)
    r = common.git("show", "%s:%s.log" % (REMOTE_REF, rid), cwd=root)
    return (r.stdout, "%s %s.log" % (BRANCH, rid)) if r.returncode == 0 else ("", "")


_ACTIVE = []           # the open log of the run under way (one at a time in a process)


def keep(title, text):
    """Text into the run's log only, never the terminal (done's check output: the refusal prints its tail, the log
    keeps it whole, RL1). False when no run is under way."""
    if not _ACTIVE or not text:
        return False
    _ACTIVE[-1].write("\n## %s\n%s%s" % (title, text, "" if str(text).endswith("\n") else "\n"))
    _ACTIVE[-1].flush()
    return True


def capture(root, cmd, run, post=""):
    """run() with its whole output kept (RL1): (its exit code, the run's record). The path is said first; the run sees
    its id as $KIT_RUN_ID (done's proof and land's stamp name it)."""
    rid = new_id(cmd, post)
    os.environ["KIT_RUN_ID"] = rid
    p = log_path(root, rid)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    out, err = sys.stdout, sys.stderr
    print("log: %s (run %s; any clone: `python3 -I .kit/kit.py runlog %s`)" % (os.path.relpath(p, root), rid, rid),
          flush=True)
    with open(p, "w", encoding="utf-8") as fh:
        sys.stdout, sys.stderr = Tee(out, fh), Tee(err, fh)
        _ACTIVE.append(fh)
        crash = None
        try:
            rc = run()
        except SystemExit as e:
            rc = 0 if e.code is None else e.code if isinstance(e.code, int) else 1
            if not isinstance(e.code, (int, type(None))):
                print(e.code, file=sys.stderr)
        except BaseException as e:                 # a crash is kept too: its traceback in the log, then raised
            import traceback
            traceback.print_exc()
            rc, crash = 1, e
        finally:
            sys.stdout, sys.stderr = out, err
            os.environ.pop("KIT_RUN_ID", None)
            _ACTIVE.remove(fh)
    with open(p, encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    rec = {"id": rid, "cmd": cmd, "rc": int(rc or 0), "at": rid[:16], "ref": REF + rid, "refused": refused_lines(text)}
    said = store(root, rid, p)
    if said:
        print(said)
    rec["text"] = text                             # for the caller only (the post's post, never written)
    if crash is not None:
        rec["crash"] = crash
    return rc, rec
