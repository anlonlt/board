# Orchestrator state (orchestrator 6 -> 7, 2026-12-04 13:44 UTC)

Open timers: send_later trig_01VzxotMiigk3Zxn1aiZzAfa at 21:16 UTC (orchestrator 7's check on LF1; then continue DY1 from branch dy1).

Not yet on the Artifact (local board only; send with `kit.py artifact post <id>`): cl64 real_project (local v14) and comment orch5-cl64-real-bugs.
In flight when handed over: an in-process helper launching GT2, EM6, BD2, SW3 (check each post's session_id; launch any still planned). CL64 is done with its real run: `kit.py step complete cl64-...` after sending its post. BD1/LS2 completion was running (`step complete`); check they landed.
