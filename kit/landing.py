#!/usr/bin/env python3
"""Forwarder, kept one release (P3.1a): the landing is kitcore/landing.py. The pre-push hook and older callers run this."""
import os
import sys
_k = os.path.dirname(os.path.abspath(__file__))
_p = next((d for d in (_k, os.path.dirname(os.path.realpath(os.environ.get("KIT_TEST_GUARD") or _k))) if os.path.isdir(os.path.join(d, "kitcore"))), _k)
sys.path.insert(0, _p) if _p not in sys.path else None
from kitcore import landing as _m  # noqa: E402
_m.ROOT = os.environ.get("KIT_LANDING_ROOT") or os.path.dirname(_k)
globals().update({k: v for k, v in vars(_m).items() if not k.startswith("__")}), (sys.exit(_m.main()) if __name__ == "__main__" else sys.modules.update({__name__: _m}))
