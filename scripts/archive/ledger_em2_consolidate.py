#!/usr/bin/env python3
"""EM2: the ledger's backlog becomes checks (one run, kept for the record and its test).

Each repeated theme keeps ONE live entry that names the check enforcing it (a test, a hook, a refusal); the entries it
stands for go to the archive (.board/memory/archive/ledger.md) with `replaced_by` (that entry) and `because` (why it
could go). A one-off that nothing in the kit can check goes to the archive with its reason and no successor.

    python3 -I scripts/ledger_em2_consolidate.py [--memory .board/memory] [--dry-run]

Idempotent: an id already gone from the live ledger is skipped; a winner's fields are set, not appended.
"""
import argparse
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))   # scripts/archive/ (P4.2)
sys.path.insert(0, os.path.join(ROOT, "kit"))
import ledger as led  # noqa: E402

T = "tests/test_em2_ledger_checks.py"

# winner id -> (kind, summary, theme, enforced_by, losers, because)
GROUPS = {
    "F1": ("fix", "A rule made for one platform applies to that platform only: every platform check is a row of PLATFORM_RULES",
           "platform leak", "test:tests/test_platform_matrix.py::TableContract",
           ["F2", "F3", "F4", "F5", "F6", "F7", "F8"],
           "one more case of a rule made for one platform leaking to another; PLATFORM_RULES and its test refuse an un-rowed check"),
    "R8": ("rule", None, "never hide an error", "test:tests/test_m15_startup_errors.py::StartupErrors",
           ["R9", "F11", "F12", "F13", "F69", "F90"],
           "one more case of an error said as a quiet success; M15's startup-error tests fail when one is hidden again"),
    "D4": ("decision", None, "git is the one source",
           "test:tests/test_cl16_board_in_git.py::Board; test:tests/test_kit_copies_current.py::KitCopiesCurrent",
           ["R1", "R2", "F15", "F16", "F17", "F18", "F19"],
           "the same decision (git is the one source, every other copy follows it) said again or one case of a copy "
           "drifting; CL16's board-in-git tests and the kit-copies test fail when a copy stops following git"),
    "F51": ("fix", "A part's post is never a stale board copy: done writes it as a plain overwrite and prints the write "
                   "(NL1), no 'not on the board yet' refusal, no resend loop", "stale board copy",
            "test:tests/test_nl1_no_loops.py::Posts; test:tests/test_cl91_no_sync_layer.py::NoSyncLayer",
            ["F14", "F20", "F41", "F42", "F54", "F55", "F56", "F58", "F62", "F63", "F67", "F68", "F70", "F71", "F73",
             "F74", "F75", "F76", "F78", "F80", "F81", "F82", "F85", "F86", "F87", "F89", "F93", "F94", "F95", "F96",
             "F97"],
            "one more refusal of a stale board copy: the refusal is the check doing its job (counted in the redo log, "
            "never again as a ledger line: record_refusal skips a checked theme)"),
    "F47": ("fix", "Merging a trunk that moved never loops: a conflict only in an append file (ledger, map) is merged by "
                   "the kit, a real conflict names its file", "conflict with the trunk",
            "test:tests/test_cl92_append_merge.py::Merge; test:tests/test_cl83_conflict_named.py::ConflictNamed; "
            "test:tests/test_cl71_no_merge_friction.py",
            ["F22", "F23", "F53", "F57", "F59", "F61", "F64", "F65", "F84"],
            "one more conflict with the trunk; CL92 merges append files by itself, CL83 names a real conflict, CL71 "
            "ends the must-merge-main loop: their tests fail when one comes back"),
    "F24": ("fix", "A step is proved on the owner's intent, not its literal task: cases before code, each proved by a "
                   "named test that can fail, one on real data", "literal task not intent",
            "test:tests/test_intent_first.py::Cases; test:tests/test_cl87_intent_gate.py::HollowRefused",
            ["F25", "F26", "F50", "F66", "F77", "F79", "F83", "F88"],
            "one more step that met its words and missed his goal (or done's intent refusal doing its job); the intent "
            "gate refuses a case not proved by a named, failing-able test"),
    "O1": ("observation", None, "branch carries another step", "test:tests/test_landing.py::Carried",
           ["F21", "F46", "F48", "F98"],
           "one more branch refused for carrying another step's work: the refusal is the check (CL78)"),
    "F27": ("fix", "The orchestrator's repeated errors are refusals, not memory lines (M16): a guessed post id, a "
                   "running step not named in after, a real run overwritten, a promised step never written, a session "
                   "without source_url, another orchestrator's question, a review finding not acted on",
            "orchestrator error", "test:tests/test_m16_orchestrator_errors.py",
            ["F28", "F29", "F30", "F31", "F32", "F39", "F44", "F45", "O2", "O3", "O4", "O5", "O6", "O7", "O8", "O9",
             "O10", "O20", "O21", "O23", "O29", "O31", "O32", "O33", "O36", "O41", "O42", "F92", "O49", "O50", "O52", "O53", "O54", "O55", "O56", "O57", "O58", "O59", "O60", "O61", "O62", "O63", "O64", "O65", "O66", "O67", "O68", "O69", "O70", "O71", "O72", "O73", "O74", "O75", "O79", "O80", "O81", "O82"],
            "one orchestrator error, or a fragment of the owner's correction with no rule of its own: M16 makes the "
            "kinds that repeat refusals and logs each correction; a quoted swear word holds no lesson to keep"),
    "O18": ("observation", "Waste is said by the hook, in one line, once a turn: a board call past 6, a suite or a "
                           "document read the third time, with the cheaper rule", "token waste",
            "hook:observe.py; test:tests/test_m16_orchestrator_errors.py::I10Waste",
            ["O11", "O19", "O22", "O24", "O25", "O26", "O27", "O28", "O30", "O34", "O35", "O37", "O38", "O39", "O40", "O43", "O44", "O45", "O19-em2", "F91", "O46", "O47", "O48", "O51", "O76", "O77", "O78"],
            "one more WASTE line the hook wrote: the hook saying it is the check; the line itself teaches nothing new"),
    "R7": ("rule", None, "redo is logged as a failure", "test:tests/test_cl89_redo.py::I1",
           ["O13", "O14", "O15", "O16", "O17"],
           "one session's redo, now written by the kit itself in the redo log (CL89) with its cause, minutes and tokens"),
    "F33": ("fix", "A review's redirect or a start-now step is acted on before the orchestrator ends its turn",
            "redirect not acted", "test:tests/test_cl62_start_now_stop.py::StartNowGate; "
            "test:tests/test_m16_orchestrator_errors.py::I11ReviewsActed",
            ["F34"], "one more redirect left unlaunched; the stop gate refuses a turn that leaves one"),
    "F40": ("fix", "A refusal of land or done counts as one fix of its kind by itself, and a repeat is counted, never "
                   "dropped", "repeat counter manual", "test:tests/test_m10_fix_kinds.py::FixKinds",
            ["F43"], "the same counter bug from its other side; M10's fix-kind tests fail when a repeat is dropped"),
    "R5": ("rule", "A kit bug the orchestrator finds is fixed at once, never only logged and never planned as a step "
                   "instead (R10: the '(or planned as a step)' let it ask)", None,
           "code:scripts/kit.py#def design_gate(; test:tests/test_m10_fix_kinds.py::FixKinds",
           ["R10"], "the same rule said again, with the loophole it closes; R5 now says it"),
}

# a one-off kept live, given the check that enforces it
CHECKS = {
    "F35": "test:tests/test_m14_review_outcomes.py::ReviewOutcomes",
    "F38": "test:tests/test_cl77_task_once.py",
    "F49": "test:tests/test_cl90_structured_versions.py::Replies",
    "F60": "hook:kit_say_it_once.py; test:tests/test_cl60_last_message.py::LastSteps",
    "O12": "test:tests/test_done_runs_part_branch.py",
    "F72": "test:%s::I8Goal" % T,
    # the owner's rules after EM2: D6's refinements and NL1's design, each named to the test that fails when broken
    "R11": "test:%s::D6NoNewStep" % T,
    "R12": "test:tests/test_cl17_crash_continue.py::CrashedPartContinues.test_a_relaunched_part_continues_from_the_checkpoint",
    "R13": "test:tests/test_cl17_crash_continue.py::CrashedPartContinues.test_a_running_part_is_not_relaunched",
    "R14": "test:tests/test_nl1_no_loops.py::Posts; test:tests/test_nl1_no_loops.py::Trunk",
    "R15": "test:tests/test_nl1_no_loops.py::Trunk; test:tests/test_nl1_no_loops.py::LedgerLoop",
    # EM1 counts an owner rule's check only once it exists on main: R5 and R6 name checks main holds (this step's own
    # tests, R5FoundBugsFixed and I3AsksPush, add to them and can be named once it lands)
    "R5": "code:scripts/kit.py#def design_gate(; test:tests/test_m10_fix_kinds.py::FixKinds",
    "R6": "hook:kit_say_it_once.py; test:tests/test_asks_push_cases.py",
    "D5": "test:%s::D5ShortTests" % T,
    "D6": "test:%s::D6NoNewStep" % T,
}

# a one-off nothing in the kit can check: archived with its reason, no successor
RETIRE = {
    "F37": "the platform's classifier refused create_session: outside the kit, nothing here can check it; the redo log "
           "counts the time it cost",
}


def plan(entries):
    by = {e["id"]: e for e in entries}
    moves, sets = [], []
    for wid, (kind, summary, theme, enf, losers, because) in GROUPS.items():
        if wid not in by:
            continue
        sets.append((wid, {k: v for k, v in (("summary", summary), ("theme", theme), ("enforced_by", enf)) if v}))
        moves += [(lid, wid, because) for lid in losers if lid in by]
    sets += [(i, {"enforced_by": c}) for i, c in CHECKS.items() if i in by]
    moves += [(i, "", why) for i, why in RETIRE.items() if i in by]
    return moves, sets


def apply(mdir, dry=False):
    with led._locked(mdir):
        entries = led.load_entries(mdir)
        moves, sets = plan(entries)
        before = len([e for e in entries if e["status"] in led.LIVE])
        if dry:
            return {"before": before, "archived": len(moves), "set": len(sets)}
        by = {e["id"]: e for e in entries}
        for i, fields in sets:
            by[i].update(fields)
        arch = led.load_archive(mdir)
        have = {e["id"] for e in arch}
        for lid, wid, because in moves:
            old = by[lid]
            entries.remove(old)
            gone = dict(old, status="replaced", replaced_by=wid, because=(old.get("because") + " | " if old.get("because") else "")
                        + "EM2: " + because)
            arch = [e for e in arch if e["id"] != lid] + [gone]
            have.add(lid)
        p = led.archive_path(mdir)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(led.render_ledger(arch).replace("# Memory Ledger", "# Memory archive (replaced entries, each with its successor)", 1))
        led.save_entries(mdir, entries)
        return {"before": before, "after": len([e for e in entries if e["status"] in led.LIVE]), "archived": len(moves)}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--memory", default=os.path.join(ROOT, ".board", "memory"))
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    print(json.dumps(apply(a.memory, a.dry_run)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
