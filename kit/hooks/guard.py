#!/usr/bin/env python3
"""The kit's one PreToolUse guard (P2.1): what it refuses is said in guard_rules.py, which this runs.

The rules live in a module so Python caches their bytecode: a script is compiled at every call, and the guard runs on
every Bash, Agent, ArtifactData, send and launch call (P2.1's bar: a median under 50 ms).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import guard_rules  # noqa: E402
from guard_rules import *  # noqa: E402,F401,F403  (`import guard` is guard_rules: tests and hooks read its names)

if __name__ == "__main__":
    sys.exit(guard_rules.main())
sys.modules[__name__] = guard_rules
