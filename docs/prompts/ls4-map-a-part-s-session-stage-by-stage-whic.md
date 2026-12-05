Board, part LS4: Map a part's session stage by stage: which guidance and hook fire at which point. Train `lean-start`. Your step's post: `ls4-map-a-part-s-session-stage-by-stage-whic` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post ls4-map-a-part-s-session-stage-by-stage-whic`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
The owner, 2026-12-05 (chat): "resume might be giving a bit too much information, and the very fact that we've had to add hooks proves that. To what extent would it be possible to actually have turn-by-turn hooks instead of the whole list of things a part needs to do right from the start? ... Would it be possible to try and map out every part of a part's conversation to see in what sequence every hook should happen? Like, at what turn is that possible?"

## This step is the map, not the build
Deliver, on this post, the sequence of a part's session as it really runs, stage by stage, and what each stage needs to be told and when:
1. From real part transcripts (at least 5 recent parts: list_events of their sessions, the redo log, `kit.py usage audit`), the stages every part goes through in order: board read and train, intent (the question process), map, code, tests, done, push, report. Name where parts actually spend turns and where they go wrong.
2. For each stage: what `kit.py resume --role part` prints today that it needs, what it prints that only a later stage needs, and which existing hook already fires there (list every hook in kit/hooks/ with its event and what it injects).
3. Which Claude Code hook events can carry each stage's guidance: a part's session is mostly ONE user turn followed by many tool calls, so UserPromptSubmit fires once; PostToolUse (after a kit command ran) and Stop can inject the next stage. Say for each stage the trigger that is real (e.g. "after `kit.py resume` exits 0: inject the intent stage"), and what state file says which stage a session is in.
4. A table: stage | trigger event and condition | what is injected (with its size in characters) | what leaves resume | which hook it replaces or merges with. Plus a diagram of the sequence.
5. The measured gain: resume's size for a part today vs the first stage alone, from the real board.

Do not change resume or the hooks in this step: the owner decides the build from the map. One question post at the end if a choice is his.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
