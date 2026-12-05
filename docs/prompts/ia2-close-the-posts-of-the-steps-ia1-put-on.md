Board, part IA2: Close the posts of the steps IA1 put on main, so the queue stops counting them as running. Train `integrate`. Your step's post: `ia2-close-the-posts-of-the-steps-ia1-put-on` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post ia2-close-the-posts-of-the-steps-ia1-put-on`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## Where to work
Repo anlonlt/board, branch `main`: `git clone -b main https://github.com/anlonlt/board && cd board` (already cloned: `git fetch origin main && git checkout main`).

## The task
IA1 put the work of these steps on main, but their posts still read "in progress", so the queue counts them as running and refuses every launch behind them (EM3 was refused 2026-12-05 for BD2 and RG2). Close each post against the trunk: QU1, OF1, EM6, RG2, MS1, DY1, RF1, LG3, LG2, BD2, GT1, GT2, LS2, SW2, SW3, LW1, CL59 (`kit.py integrated <posts>` says where each stands).

## What done means
For each: `kit.py done <post>` says OK on main (fill the fields its refusal names from what IA1's post and the step's own post say: verdict, bars, check, not_checked; mark finished pieces done or dropped with why), then `kit.py step complete <post>`: it marks it landed (its work is already on the trunk). After this, `kit.py queue` shows none of them as running and `kit.py launch em3-distillation-runs-by-itself-at-every-ses` is no longer refused for any of them. No review is started (RV1). Nothing else in the code changes; a step whose check fails on main is said on its post, with the failure, and left open.

## What this step answers (the owner's words, or a review's)
(none named: the task is the orchestrator's; ask under your post if it is unclear)
