"""CL52: a test removes what it makes. Imported by a test file, it makes every folder that file's process creates with
tempfile.mkdtemp go away when the process ends, a failure or an error included (atexit runs on unittest's exit). A
process killed outright leaves its folders to run_all_tests.py, which gives each suite its own TMPDIR and removes it.
run_all_tests.py loads it into every suite (tests/autoload/sitecustomize.py), so a suite need not import it.
A folder a straggler still writes in (a git push a killed board server started) is removed again until it stays gone.

/tmp held about 5,600 folders left by test runs, each with a project copy and its own board token."""
import atexit
import os
import shutil
import tempfile
import time

_made = []
_real = getattr(tempfile.mkdtemp, "kit_real", tempfile.mkdtemp)


def mkdtemp(*a, **k):
    d = _real(*a, **k)
    _made.append(d)
    return d


mkdtemp.kit_real = _real


@atexit.register
def _remove():
    left, end = [], time.monotonic() + 10
    while _made:
        left.append(_made.pop())
    while left:
        for d in left:
            shutil.rmtree(d, ignore_errors=True)
        left = [d for d in left if os.path.lexists(d)]
        if not left or time.monotonic() > end:
            break
        time.sleep(0.2)


tempfile.mkdtemp = mkdtemp
