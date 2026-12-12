"""kitcore.runlog (RL1): every done and land run keeps its whole output, one file per run, readable from any clone.

The owner, 2026-12-12: "why does done not keep a log". Done kept a proof stamp and land only printed; their output lived
in a terminal or a file the caller chose, and was lost with the container. Now a run's output is written as it is
printed to .kit/run/logs/<id>.log (its path said first), kept on its own git ref refs/kit/runs/<id> (one entry per
run, D28; pushed, so another clone reads it), and named on the post with its exit and the lines that refused.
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


def new_id(cmd):
    """A run's id: when, what, and a few random letters (two runs never share one)."""
    return "%s-%s-%s" % (datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ"), cmd, uuid.uuid4().hex[:6])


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


def store(root, rid, path, remote="origin"):
    """The run's file on refs/kit/runs/<id>, pushed. '' or what failed (never a reason the run fails)."""
    from kitcore import common
    blob = common.git("hash-object", "-w", path, cwd=root).stdout.strip()
    tree = common.git("mktree", cwd=root, input="100644 blob %s\t%s.log\n" % (blob, rid)).stdout.strip()
    c = common.git("-c", "user.name=board kit", "-c", "user.email=kit@localhost", "commit-tree", tree, "-m",
                   "run " + rid, cwd=root).stdout.strip() if tree else ""
    if not c or common.git("update-ref", REF + rid, c, cwd=root).returncode:
        return "log: not kept on %s%s (git could not write it)" % (REF, rid)
    if os.environ.get("KIT_TEST"):                    # a suite's own run keeps its log in its clone, never pushed
        return ""
    # signal: git's exit decides; the number only stops a push that hangs on the network
    r = common.git("push", "-q", remote, "%s:%s%s" % (c, REF, rid), cwd=root, timeout=120)
    return "" if r.returncode == 0 else "log: kept here on %s%s, not pushed (%s)" % (
        REF, rid, (r.stderr or r.stdout).strip()[-160:])


def read(root, rid, remote="origin"):
    """(text, where) of run `rid`: this clone's file, else its ref (fetched from the remote first)."""
    from kitcore import common
    p = log_path(root, rid)
    if os.path.isfile(p):
        with open(p, encoding="utf-8", errors="replace") as fh:
            return fh.read(), p
    # signal: a fetch of one small ref; git's exit decides, the number only stops one that hangs on the network
    common.git("fetch", "-q", remote, "+%s%s:%s%s" % (REF, rid, REF, rid), cwd=root, timeout=120)
    r = common.git("show", "%s%s:%s.log" % (REF, rid, rid), cwd=root)
    return (r.stdout, REF + rid) if r.returncode == 0 else ("", "")


def capture(root, cmd, run, post=""):
    """run() with its whole output kept (RL1): (its exit code, the run's record). The path is said first."""
    rid = new_id(cmd)
    p = log_path(root, rid)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    out, err = sys.stdout, sys.stderr
    print("log: %s (run %s; any clone: `python3 -I .kit/kit.py runlog %s`)" % (os.path.relpath(p, root), rid, rid),
          flush=True)
    with open(p, "w", encoding="utf-8") as fh:
        sys.stdout, sys.stderr = Tee(out, fh), Tee(err, fh)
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


def on_post(pid, rec, get, write):
    """The run named on its post (`run_logs`, newest last, the last KEEP_ON_POST): True when written."""
    if not pid:
        return False
    cur = (get(pid) or {}).get("run_logs") or []
    return bool(write("update", "posts", pid, {"run_logs": ([x for x in cur if isinstance(x, dict)] + [rec])[-KEEP_ON_POST:]}))
