#!/usr/bin/env python3
"""The kit's one watching hook (P2.4): every call, the owner's prompts, a part's activity, the board's records and side
effects, said in observe_rules.py, which this runs. It never refuses a tool.

The code lives in a module so Python caches its bytecode: a script is compiled at every call, and this runs on every
tool call of every session.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import observe_rules  # noqa: E402
from observe_rules import *  # noqa: E402,F401,F403  (`import observe` is observe_rules: tests read its names)

if __name__ == "__main__":
    sys.exit(observe_rules.main())
sys.modules[__name__] = observe_rules
