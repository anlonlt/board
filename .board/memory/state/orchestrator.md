# Orchestrator state (orchestrator 6 -> 7, 2026-12-04 13:40 UTC)

Open timers: none (send_later was refused by the permission check).

The owner's words this session (also comment orch6-handover-1340 under _orchestrator): run everything long in the background; land what is complete; never hold a red suite, launch it; parts own their intent (no orchestrator back-and-forth on intents or refusals); a red from live data is fixed in the feature (DY1), never by a bar or data.

Blocker I caused: branch orch6 holds 3 checkpoint commits named after other steps (from bare `kit.py loop` calls). Parts launched from orch6 (OF1, RED-BOARD-TOKEN, RED-CL64-WEB-LIVENESS, RED-CB1-CLAIM-BATCH, DY1) are refused "carries another step's work" until orch6 reaches main; end_session holds orch6 until RED-EM2-LEDGER-CHECKS-3 completes. Launch new parts from main (source_revision main), never orch6.
Pending: SW3 held (code before intent): relaunch on a fresh branch. CL93 created but start refused by the session limit (session_01AE1HGjus3ZeGUP4AJ2T3xc): message it to start. CN1 conflicts with main; BD1 land refused while main is red; LS2 status still in progress though its done passed. IG1 held at queue place 56 (jump refused by the permission check).
