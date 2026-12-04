# Orchestrator state (orchestrator 5 -> 6, 2026-12-04 12:48 UTC)

Open timers: send_later trig_014x68thpP4qxaRiZB9VowFq at 12:55 UTC (30-min check, fires into orchestrator 5's session; the successor sets its own).

Not yet on the Artifact (local board only; send with `kit.py artifact post <id>`): cl64 real_project (local v14) and comment orch5-cl64-real-bugs.
In flight when handed over: an in-process helper launching GT2, EM6, BD2, SW3 (check each post's session_id; launch any still planned). CL64 is done with its real run: `kit.py step complete cl64-...` after sending its post. BD1/LS2 completion was running (`step complete`); check they landed.
