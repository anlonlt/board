Board, part CL87: CL77 on the real thing: Harmonize's hooks folded or kept, the next part's first resume measured, resume's branch lines agree. Train `reviews`, after `cl77-a-part-reads-its-task-once-the-launch-pr`. Your step's post: `cl87-cl77-on-the-real-thing-harmonize-s-hooks` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post cl87-cl77-on-the-real-thing-harmonize-s-hooks`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## The task
Review CR-train-reviews-4 (redirect): no part has yet started under CL77 on a real project, and Harmonize's own hooks shadow CL77's say_it_once change.
1. Harmonize's four shadowing hooks (.claude/hooks say_it_once.py, stop.sh, session-start.sh, pre-compact.sh): fold each into the kit's hook (install's fold settings) or keep it on purpose with kit.forks.keep, so a kit fix reaches Harmonize; run `install.py --update` on a scratch clone and show it reports none unfolded and unkept.
2. The first part launched after this one (any step) is CL77's live trial: record in CL77's post its first `resume --role part` bytes and that neither false alarm (own session named as another's, "no such branch" for its new branch) fired.
3. resume --role part's own contradictions the review found (Where to work names `orch-...` while line 1 says merge origin/<branch>; "no commits ahead of trunk" after listing commits): one source for the branch and the commits; tested on a fixture post.

## What this step answers (the owner's words, or a review's)
- comment `CR-train-reviews-4`: read it with `python3 -I .kit/board_cli.py get comments CR-train-reviews-4 --out-dir /tmp/src`

## What this does differently
CL77: builds on it; CL77 changed the launch line and resume, this proves it on a real project (Harmonize hooks folded or kept, a real part's first resume measured) and fixes resume's contradicting branch lines the review found.
