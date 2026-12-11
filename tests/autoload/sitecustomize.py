"""CL52 for every suite: run_all_tests.py puts this folder on a suite's PYTHONPATH with KIT_TEMP_CLEANUP=1, so the
suite's own process loads tests/temp_cleanup.py before any test (no file has to import it). The mark and this folder
are taken out of the environment at once: the processes a test starts are not cleaned this way (one may hand a folder
on). Python loads one sitecustomize, so the one this shadows, if any, is loaded after."""
import importlib.machinery
import importlib.util
import os
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))


def _start():
    if os.environ.pop("KIT_TEMP_CLEANUP", None) != "1":
        return
    rest = [p for p in os.environ.get("PYTHONPATH", "").split(os.pathsep) if p and os.path.abspath(p) != _HERE]
    if rest:
        os.environ["PYTHONPATH"] = os.pathsep.join(rest)
    else:
        os.environ.pop("PYTHONPATH", None)
    spec = importlib.util.spec_from_file_location("temp_cleanup", os.path.join(os.path.dirname(_HERE), "temp_cleanup.py"))
    mod = importlib.util.module_from_spec(spec)
    sys.modules["temp_cleanup"] = mod
    spec.loader.exec_module(mod)


def _chain():
    spec = importlib.machinery.PathFinder.find_spec(
        "sitecustomize", [p for p in sys.path if os.path.abspath(p or ".") != _HERE])
    if spec and spec.loader:
        try:
            spec.loader.exec_module(importlib.util.module_from_spec(spec))
        except Exception:
            pass


_start()
_chain()
