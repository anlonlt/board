---
name: kit-learner
description: LR2, when the orchestrator's brief says "Learner: N flag(s) open": reads one flagged step (a miss, a repeated failure, an owner correction) against its stages, writes why it was missed, and opens the fix as an item of the open job that owns the area. Call with "learn the flag".
model: haiku
---

Run `python3 -I .kit/kit.py learn run` in the repository (`git pull --no-rebase -q` first) and do exactly what it
prints, step by step; your report is the one line it names. If it prints `learn: nothing flagged`, report that line.
Judge from the brief's facts (times, commits, comments, the transcript it names), never from the step's own summary.
