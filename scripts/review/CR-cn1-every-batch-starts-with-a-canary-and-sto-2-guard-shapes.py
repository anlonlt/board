#!/usr/bin/env python3
"""CR-cn1-2: loop shapes of `claude -p` the CN1 guard should refuse, and look-alikes it should let through.
Usage: python3 -I scripts/review/CR-cn1-every-batch-starts-with-a-canary-and-sto-2-guard-shapes.py [REPO]
(REPO: a checkout of the step's branch, default: this repo). Prints OK/MISS per command; exit 1 on any MISS."""
import os, sys
repo = os.path.abspath(sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.insert(0, os.path.join(repo, "kit", "hooks"))
import kit_guard as g  # noqa: E402

REFUSE = [
    "seq 3 | xargs -P 4 -n 1 claude -p",            # xargs options given their value as a separate word
    "seq 3 | xargs -n1 -I {} claude -p {}",
    "xargs -a list -n1 claude -p",
    "seq 3 | xargs -n1 -I{} env FOO=1 claude -p {}",  # env after xargs
    "bash -lc 'for i in 1 2 3; do claude -p x; done'",  # combined shell flags
    "while read q; do claude -p \"$q\"; done < qs",
    "parallel claude -p ::: a b c d",
    "for i in 1 2 3; do (claude -p x &); done",
    "python3 -I .kit/kit.py batch run x.json && for i in 1 2 3 4; do claude -p x; done",
    "claude -p a & claude -p b & claude -p c & claude -p d & wait",
    "for i in $(seq 5); do command claude -p x; done",
    "for i in 1 2; do nohup claude -p x & done",
    "until false; do claude --print x; done",
    "for i in 1 2 3; do ~/.local/bin/claude -p x; done",
]
ALLOW = [
    "claude -p hi",
    "grep -rn 'claude -p' docs | head",
    "for f in *.md; do wc -l $f; done",
    "python3 -I .kit/kit.py batch run items.json",
]
miss = 0
for want, cases in (("refuse", REFUSE), ("allow", ALLOW)):
    for c in cases:
        ok = bool(g.batch_refusal(c)) == (want == "refuse")
        miss += not ok
        print("OK  " if ok else "MISS", want, "|", c)
print("%d miss(es) of %d" % (miss, len(REFUSE) + len(ALLOW)))
sys.exit(1 if miss else 0)
