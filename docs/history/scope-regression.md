# Scope regression: test_I1 (mb, n6) red on origin/main 9d5f6fd82

## Pass or fail depends on how warm the trace store is
- Warm (this machine, worktree of /home/user/board, 249 of 252 suites traced through find.sqlite): test_I1 PASSES at 9d5f6fd82, and passes at every first-parent commit I tried. The pick is 50 suites ("50 to run, 196 unchanged").
- Cold (a `git clone` with no store, KIT_TRACES=off): the call graph picks 238 of 238 ("never passed here; by the call graph: reaches kit/kitcore/redo.py _redo_dir()"). The test passes at main only because over_reach waives the cap for a cold store.
- Half-warm (the same cold clone, with 149 of 249 traces planted in .kit/run/tests.json, 60%): it FAILS at 9d5f6fd82 with `'127 of 252 suites picked for one function ... (TS1)' != ''`. This reproduces the reported "130 of 253".

## Bisect (first-parent of origin/main, cold clone)
- 62c83285a passes. The first failure is 158823053 `checkpoint(ct1-carte-and-traces-untraced-suites-picked): save progress`. The next commits fail too: 85e6c9357 and 6bdb4909d (WIP CT1), then 13948f0f7 ("CT1: untraced suites by the call graph", 225 picked, cap 79).
  - Step: CT1, board post `ct1-carte-and-traces-untraced-suites-picked`.
  - CT1's branch commits are on main's first-parent line directly; refs/kit/land/ct1 recorded a land.
- It stays red when cold through aa03f3654 (232 picked, cap 82).
- 0f5ffe273 "Land cleanup/cold-trace-cap" (I9) turns it green when cold, by waiving the cap below WARM_TRACES=5.
- 52cd9e592 "TS1's cap: a half-warm trace store is cold (main red: mb, n6)" (LD session) adds WARM_SHARE=0.5. It came to main through 46e3a20aa and then the ds1 merge 33c93c1e6.

## Mechanism
1. The call graph is coarse (kit/kitcore/callgraph.py).
   - Graph.reach (lines 296-320) takes the attribute name of any unknown object as "any def of that name in any loaded module" (`by_name`, lines 307-309, 315-316).
   - A file named by a string path counts as run as `__main__` (lines 253-257).
   - So any suite that names scripts/kit.py reaches everything. Example: tests/test_templates_render.py runs `scripts/kit.py __main__`, then `main`, then `cli_main.main`, then `?resume@837`, then `resume_cmd.resume_role`, then `redo._redo_write`, then `redo._redo_dir`.
   - Another: tests/test_ts1_no_full_suite.py runs `run_all_tests.main`. The attribute `.main` then matches `install.py main`, which leads to `merge_dispatch_settings`, then `_claude_extras`, then `ALLOW_RULES`.
   - That is why a cold clone picks about 95% of suites for any kitcore or install.py function.
2. The cap's thresholds conflict (scripts/run_all_tests.py:597-621).
   - WARM_SHARE=0.5 means the store counts as warm once half the suites are traced, but OVER_REACH_SHARE=1/3 still applies.
   - In a store with 50-67% traced, the untraced 33-50% are all picked by the coarse graph, so the pick goes over 1/3 and the cap fires.
   - The 52cd9e592 fix only moved the edge: 131 of 250 then, 127-130 of 252-253 now.

## Did the land stop it?
- CT1's land ran 26 suites (refs/kit/land/ct1, scoped by traces on a warm machine). Neither tests/test_mb_merge_blockers.py nor tests/test_n6_function_level.py was among them, so the cold case was never checked.
- 52cd9e592 and the DS1 commits reached main without a "Land <step>" merge on the first-parent line. origin/main fast-forwarded to the DS1 branch tip (reflog 07:05:56). No run of mb or n6 is recorded for them in refs/kit/runs or .kit/run/logs. In a warm store mb and n6 pass anyway, so a warm land would not have caught it.

## Is D22 reuse lost in fresh containers? Yes.
- Pass and trace records live in the main checkout's .kit/run/find.sqlite (suite_store), and in refs/kit/traces for travel (TR1, f43eae678 on main).
- origin has no refs/kit/traces. The web proxy refuses refs/kit/* pushes with a 403, and `ls-remote` shows none.
- The fix, 051430798 "TR1, RL1: traces and run logs travel on branches (HTTP 403 on the web)", is NOT on origin/main; it is only on origin/ld and wip/ld. origin/kit-traces ("traces: 236 suites") exists, but main's suite_store.pull still fetches refs/kit/traces.
- So a fresh container starts cold. Every suite shows "never passed here" and the coarse call graph picks 195-235.
