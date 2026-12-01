Board, part MAP2: Agents judge the map: a blind A/B test, map vs no map, picks the format; the owner is never asked. Train `map`. Your step's post: `map2-agents-judge-the-map-a-blind-a-b-test-ma` (it exists already).

Run `python3 -I .kit/kit.py resume --role part --post map2-agents-judge-the-map-a-blind-a-b-test-ma`: it prints this and how a part works here. If it fails or prints STOP, do not start: do what it says.

## The task
The owner's rule (m1-owner-no-question, 2026-11-26; again 2026-11-27 08:36 and 2026-11-30): the map is for agents, so agents judge it, never the owner. The A/B test was recorded on 11-27 but never planned; this step runs it.

1. A blind A/B harness in scripts/map_ab.py: the same 6 questions about a real project (where is X, what breaks if Y changes, find the join bug), each given to fresh agent sessions in two arms: (A) map only (`kit.py map flow` once MAP1 lands, else the cards), (B) no map. Arms are labelled X/Y; the grader does not know which is which.
2. Scored per answer: right or wrong against a key written before the run, tokens, tool calls, seconds. Result: a table in the post with n per arm and the difference.
3. When two map formats are proposed, the same harness picks the winner; the owner is never asked to choose.
4. Tests in tests/test_map_ab.py: the grader's key and the label shuffle (break: unshuffled labels are refused).

## What this step answers (the owner's words, or a review's)
- comment `m1-owner-no-question`: read it with `python3 -I .kit/board_cli.py get comments m1-owner-no-question --out-dir /tmp/src`
