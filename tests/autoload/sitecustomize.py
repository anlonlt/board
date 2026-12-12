"""CL52: run_all_tests.py puts this folder on every suite's PYTHONPATH, so every suite's own process removes the temp
folders it makes (tests/temp_cleanup.py) whether or not its file imports it. A suite never has to remember to.

The suite's own process, and any test run it starts (`python -m unittest`, `-m pytest`, a test_*.py script: dy1 I6 runs
four goal tests that way and left their folders once the files stopped importing temp_cleanup). Every other process a
suite starts (a board server, a launcher, an install) keeps its folders as it would anywhere else: the folder stays on
PYTHONPATH for them, but loads nothing there. It is taken off sys.path as it loads, and the sitecustomize it hides (the
python's own, further on sys.path) still runs first."""
import importlib.machinery
import importlib.util
import os
import sys

_here = os.path.dirname(os.path.abspath(__file__))
sys.path[:] = [p for p in sys.path if os.path.abspath(p or ".") != _here]
_next = importlib.machinery.PathFinder.find_spec("sitecustomize", sys.path)
if _next is not None and _next.origin and os.path.dirname(os.path.abspath(_next.origin)) != _here:
    _spec = importlib.util.spec_from_file_location("_kit_next_sitecustomize", _next.origin)
    _spec.loader.exec_module(importlib.util.module_from_spec(_spec))


def _a_test_run(argv):
    """`argv` (sys.orig_argv) runs tests: -m unittest / pytest, or a test_*.py script."""
    args = list(argv[1:])
    while args and args[0].startswith("-") and args[0] != "-m":
        args.pop(0)                                     # -u, -I, -X dev ... ahead of the module or the script
    if len(args) >= 2 and args[0] == "-m":
        return args[1].split(".")[0] in ("unittest", "pytest")
    return bool(args) and os.path.basename(args[0]).startswith("test_") and args[0].endswith(".py")


_suite = not os.environ.get("KIT_AUTOLOAD_SUITE")
os.environ["KIT_AUTOLOAD_SUITE"] = "1"                  # the processes it starts are not the suite
if _suite or _a_test_run(getattr(sys, "orig_argv", sys.argv)):
    _tests = os.path.dirname(_here)
    sys.path.insert(0, _tests)
    try:
        import temp_cleanup  # noqa: F401,E402
    finally:
        sys.path.remove(_tests)
