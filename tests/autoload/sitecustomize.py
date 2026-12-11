"""CL52: run_all_tests.py puts this folder on every suite's PYTHONPATH, so every suite's own process removes the temp
folders it makes (tests/temp_cleanup.py) whether or not its file imports it. A suite never has to remember to.

Only the suite's own process: this folder is taken off PYTHONPATH as it loads, so the processes a suite starts (a board
server, a launcher, an install) keep their folders as they would anywhere else. The sitecustomize this one hides (the
python's own, further on sys.path) still runs first."""
import importlib.machinery
import importlib.util
import os
import sys

_here = os.path.dirname(os.path.abspath(__file__))
_rest = [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p and os.path.abspath(p) != _here]
if _rest:
    os.environ["PYTHONPATH"] = os.pathsep.join(_rest)
else:
    os.environ.pop("PYTHONPATH", None)
sys.path[:] = [p for p in sys.path if os.path.abspath(p or ".") != _here]
_next = importlib.machinery.PathFinder.find_spec("sitecustomize", sys.path)
if _next is not None and _next.origin and os.path.dirname(os.path.abspath(_next.origin)) != _here:
    _spec = importlib.util.spec_from_file_location("_kit_next_sitecustomize", _next.origin)
    _spec.loader.exec_module(importlib.util.module_from_spec(_spec))
_tests = os.path.dirname(_here)
sys.path.insert(0, _tests)
try:
    import temp_cleanup  # noqa: F401,E402
finally:
    sys.path.remove(_tests)
