"""kitcore.runlog (RL1): every done and land run keeps its whole output, one file per run, readable from any clone.

The owner, 2026-12-12: "why does done not keep a log". Done kept a proof stamp and land only printed; their output lived
in a terminal or a file the caller chose, and was lost with the container. Now a run's output is written as it is
printed to .kit/run/logs/<id>.log (its path said first) and kept as one file `runs/<id>.log` on board-mirror (one
entry per run, D28; kitcore.mirror_entries, the same on every platform: refs/kit/* got 403 from the web proxy, FL1;
pushed, so another clone reads it). The id names its post, so `kit.py runlog --post <post>` lists a post's runs
from git; the post itself carries a run's id only inside the writes the run already makes (done's proof, land's stamp):
a field written after each run would change the post every time, and done would always have a write to send (NL1).
"""
import datetime
import io
import os
import re
import sys
import uuid

REF = "runs/"              # FL1: the folder of the run files on board-mirror (was the ref namespace refs/kit/runs/)
KEEP_ON_POST = 10          # signal: the post names its last few runs; every run stays on its ref
REFUSED = re.compile(r"^\s*(?:NOT READY|NOT LANDED|REFUSED|fix:|.*: NOT LANDED)")


def new_id(cmd, post=""):
    """A run's id: when, what, its post, and a few random letters (two runs never share one)."""
    p = re.sub(r"[^a-z0-9-]+", "-", str(post or "").lower()).strip("-")[:48]
    return "%s-%s-%s%s" % (datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ"), cmd,
                           (p + "-") if p else "", uuid.uuid4().hex[:6])


def of_post(root, post, remote="origin"):
    """The ids of a post's runs, newest last, from origin's board-mirror (and this clone's logs)."""
    from kitcore import mirror_entries as _me
    p = re.sub(r"[^a-z0-9-]+", "-", str(post or "").lower()).strip("-")[:48]
    ids = {n[len(REF):-4] for n in _me.names(root, REF) if n.endswith(".log")}
    d = os.path.join(root, ".kit", "run", "logs")
    ids |= {f[:-4] for f in (os.listdir(d) if os.path.isdir(d) else []) if f.endswith(".log")}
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


def store(root, rid, path, remote="origin"):
    """The run's file `runs/<id>.log` on board-mirror, pushed. '' or what failed (never a reason the run fails)."""
    from kitcore import mirror_entries as _me
    if os.environ.get("KIT_TEST"):                    # a suite's own run keeps its log in its clone, never pushed
        return ""
    with open(path, encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    ok, why = _me.write(root, "%s%s.log" % (REF, rid), text, create=True, message="run " + rid)
    return "" if ok else "log: kept here only (.kit/run/logs/%s.log), not on board-mirror: %s" % (rid, why[-160:])


def read(root, rid, remote="origin"):
    """(text, where) of run `rid`: this clone's file, else its file on board-mirror (fetched from origin first)."""
    from kitcore import mirror_entries as _me
    p = log_path(root, rid)
    if os.path.isfile(p):
        with open(p, encoding="utf-8", errors="replace") as fh:
            return fh.read(), p
    t = _me.read(root, "%s%s.log" % (REF, rid))
    return (t, "board-mirror:%s%s.log" % (REF, rid)) if t is not None else ("", "")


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
    rec = {"id": rid, "cmd": cmd, "rc": int(rc or 0), "at": rid[:16], "ref": "%s%s.log" % (REF, rid), "refused": refused_lines(text)}
    said = store(root, rid, p)
    if said:
        print(said)
    rec["text"] = text                             # for the caller only (the post's post, never written)
    if crash is not None:
        rec["crash"] = crash
    return rc, rec
