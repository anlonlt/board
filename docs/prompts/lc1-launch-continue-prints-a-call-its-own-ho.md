Board, part LC1: launch --continue prints a call its own hook accepts, and sees a branch's tests. Train `landing`. Your step's post: `lc1-launch-continue-prints-a-call-its-own-ho` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post lc1-launch-continue-prints-a-call-its-own-ho`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
Two launch bugs found by orchestrator 17 on 2026-12-12; both block relaunching stalled parts (D13: a kit bug is fixed at once).

1. `kit.py launch cm1-every-agent-tool-agent-hub-supports-beco --continue` prints a create_session prompt of about 520 characters (it inlines the checklist's next item). The orchestrator's PreToolUse create_session hook refuses it ("a part launched with an inline prompt", at most 400 characters), and a shortened prompt is then refused as "a part started without the kit's launch". No call the orchestrator can make passes. Fix: the --continue prompt stays within the hook's limit (the next item belongs in `kit.py start`'s output, not the prompt); launch and the hook share one length constant. Test: launch --continue on a post whose next checklist item is long prints a prompt the hook's own check accepts.

2. `kit.py launch im1-every-past-cloud-session-s-chat-is-in-th --continue` refuses: "nothing to continue: none of its tests is in origin/main any more (tests/test_im1_ccr_chats.py): its code was replaced". That test was never on main: it is on origin/im1 (5 unlanded commits). Fix: the "code was replaced" refusal fires only for a test that was once on the trunk and is gone, or that is missing from the step's own branch too. Test: a step whose test exists only on its unlanded branch is continued, not refused.

Done when both tests fail without the fix and pass with it, on the merged tree.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)

## What this does differently
None of them: LC1 fixes the --continue path, where launch's printed prompt exceeds the hook's 400-char limit and a branch-only test is wrongly read as replaced code
