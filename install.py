#!/usr/bin/env python3
"""Install the board kit on a computer, for agy and/or the Claude Code CLI:
    python3 install.py <project dir> --project "<Name>" --survey <step 0 report>
                       [--talk English] [--board-url URL] [--board-port 8765] [--main-branch <trunk>] [--dry-run]
                       [--no-board | --no-clerk | --no-orchestrator | --parts memory,board,...]
                       [--setup-done]

Copies, renders and merges; never deletes, never replaces what it did not write:
  .kit/               config.json, kit.py, board_server.py, board_cli.py, clerk_pending.py,
                      board.html, clerk.md, BOARD.md, ORCHESTRATOR.md, orchestrator.md,
                      consultant.md, runner.md, agents/kit-cards.md, manifest.json
  .agents/hooks/kit/  the agy lifecycle hooks and their self-test
  .agents/hooks.json  the kit's `kit-board` hook block MERGED in (other named hooks kept untouched)
  .agents/skills/memory, .agents/skills/board   (skipped if the project has its own file there)
  .claude/hooks/kit/, .claude/settings.json, .claude/skills/*, .claude/agents/kit-cards.md
                      (--runtime local, the default: the same hooks for the Claude Code CLI, merged into settings.json)
  .kit/claude-cli/    the orchestrator / consultant / guide for a Claude Code CLI session (--runtime local)
  .board/memory/      ledger.md (lessons included), state/ (the orchestrator's timers) (or .story/ if already present)
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import subprocess

KIT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(KIT, "kit"))
sys.path.insert(0, os.path.join(KIT, "kit", "board"))
import strings as page_strings  # noqa: E402
from kitcore import platform as kit_platform  # noqa: E402
from kitcore import mcp_entry  # noqa: E402

import importlib.util  # noqa: E402
_mspec = importlib.util.spec_from_file_location("kit_manifest", os.path.join(KIT, "kit", "kit_manifest.py"))
kit_manifest = importlib.util.module_from_spec(_mspec)
_mspec.loader.exec_module(kit_manifest)
_spec = importlib.util.spec_from_file_location("kit_hook_table", os.path.join(KIT, "kit", "hook.py"))
hook_table = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(hook_table)

_fspec = importlib.util.spec_from_file_location("kit_forks", os.path.join(KIT, "kit", "forks.py"))
forks = importlib.util.module_from_spec(_fspec)
_fspec.loader.exec_module(forks)

PARTS = ("memory", "board", "clerk", "orchestrator")
MEMORY_HOOKS = {"guard.py", "guard_rules.py", "stage_gate.py", "memory_jit.py", "test_hooks.py", "save_on_stop.py", "sessions.py"}
HOOKS = ["guard.py", "guard_rules.py", "save_on_stop.py", "sessions.py", "observe.py", "observe_rules.py", "loop_kinds.py", "stage_gate.py", "task_sync.py", "memory_jit.py", "test_hooks.py"]
# CL30: the kit's guards. One whose file is in a present Claude Code runtime but that has no settings.json line (or a
# narrower matcher than the kit's) is a hole, not a choice (Harmonize: kit_cards_reminder.py wired nowhere, the brief
# guard on Bash only): --update wires it. CL61: a project's own hook doing a kit hook's job (its hand-over, its say it
# once...) is folded into the kit's at --update (kit/forks.py), or refused with what differs; never kept silently.
SEND_TOOLS = "mcp__claude-code-remote__send_message|SendMessage"
# measured: 2026-12-04, the owner's own board comments run p50 104, p90 263 characters (87 comments); sessions' chat
# messages p50 130 (usage ledger, 140 sessions; measure_limits.py messages): 200 holds a message as long as the ones he writes
MESSAGE_CEILING = 200   # CL38: guard.py's send ceiling; a config limit above it is lowered at install/--update
GUARD_HOOKS = ("guard.py", "stage_gate.py", "observe.py", "task_sync.py")   # P2.4: observe.py holds the
# board guard's records and the cards reminder
# agy runs hook commands with working directory = .agents/ (the directory containing hooks.json)
CMD = "python3 -I hooks/kit/%s"
CLAUDE_CMD = 'python3 -I "$CLAUDE_PROJECT_DIR/.claude/hooks/kit/%s"'
# Every runtime's lines come from one table, kit/hook.py's (the same one the unified dispatcher runs from).
# CLAUDE_CLI_SETTINGS: the Claude Code CLI on a computer with the local board server (--runtime local): the agy hook set,
# mapped onto Claude Code's events and tool names (run_command -> Bash, send_message -> SendMessage).
CLAUDE_SETTINGS = [r[:3] for r in hook_table.rows("web")]
CLAUDE_CLI_SETTINGS = [r[:3] for r in hook_table.rows("cli")]
DISPATCH = {"claude": 'python3 -I "$CLAUDE_PROJECT_DIR/.kit/hook.py" %s %s', "agy": "python3 -I ../.kit/hook.py %s %s"}
# measured: the longest part session in the usage ledger ran 47.6 h (wall time, 106 part sessions; p90 2.4 h): 14 days
# covers any session started before a move many times over; the shims are removed after
SHIM_DAYS = 14     # a session started before the move still runs the old paths: they forward to .kit/hooks meanwhile
SHIM = '''#!/usr/bin/env python3
"""Moved to .kit/hooks/ (install.py --unified-hooks): this forwards, for sessions started before the move."""
import os, runpy
p = os.path.abspath(__file__)
root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(p))))
runpy.run_path(os.path.join(root, ".kit", "hooks", os.path.basename(p)), run_name="__main__")
'''

REMOVED_AUTONOMY_KEYS = ("auto_consultant", "park_tangents")   # SW1: the owner's question, default "remove"


def _review_auto_default():
    """SW1 / P1.5a: kit.review.auto's one default lives in kit/kitcore/review.py (REVIEW_AUTO_DEFAULT)."""
    m = re.search(r'^REVIEW_AUTO_DEFAULT = "(\w+)"', open(os.path.join(KIT, "kit", "kitcore", "review.py"), encoding="utf-8").read(), re.M)
    if not m:
        raise SystemExit("install: kit/kitcore/review.py names no REVIEW_AUTO_DEFAULT")
    return m.group(1)


# Runtimes served by the local board server; `local` = agy + the Claude Code CLI in one install.
LOCAL_RUNTIMES = ("local", "agy", "both", "arena", "generic")

DEFAULT_KIT = {
    "parts": {p: True for p in PARTS},   # each part on unless install --parts / --no-<part> says otherwise (guide.py leaves a turned-off part's start block out)
    "done_runs_suites": False,   # D13: done runs no suite (land runs them on the merged tree); true brings them back
    "runtime": "local",
    "cli": "auto",
    "mode": "local",
    "talk_language": "English",
    # measured: 2026-12-04, the owner's own board comments run p50 104, p90 263 characters (87 comments), sessions'
    # chat messages p50 130 (usage ledger, 140 sessions; measure_limits.py messages): message_chars and done_message_chars 200 hold a
    # message as long as his; chat_answer_chars 600 holds what an agent's median board comment holds (p50 597 of 349)
    "limits": {"message_chars": 200, "done_message_chars": 200, "chat_answer_chars": 600},
    "guard": {"never_add": ["*.keystore", "*.jks", "*.pem", ".env", "keystore.properties"], "allow_add": []},
    "session_start_lines": [],
    # Context RESET points (save_on_stop.py; README § Context Reset): the orchestrator at 380k (a takeover costs
    # ~150k, so a lower limit spends half of each session getting going; past ~400k every turn re-reads too much), the
    # clerk at 80k (its takeover is a 1k prompt, and every wake re-reads its whole context: small is cheap).
    # measured: 2026-12-04, orchestrator context peaks in the usage ledger p50 406k, max 576k; 13 of 15 sessions went
    # past 380k (measure_limits.py context): the hand-over fires; the clerk's 80k sits above every clerk wake (its prompt is 1k) and
    # below the review sessions' p50 164k (31)
    "orchestrator": {"context_limit_k": 380},
    # Reviews (kit.py review_mode): 'milestone' (the default, scripts/kit.py REVIEW_AUTO_DEFAULT) = one review of a
    # milestone step (`step new --milestone`, review_auto: true), never two, no train cross-review (RV1); 'off' = none.
    # signal: 0 is off: the owner, 2026-12-04 (RV1), only milestone reviews, one per step, no train cross-review
    "review": {"auto": _review_auto_default(), "train_every": 0},
    # Memory (M8): an entry nobody confirmed for longer than this goes to a review list on the board, never deleted.
    # measured: 2026-12-04, the memory's oldest commit is 2026-12-01 and the repo's 2026-11-26 (git): no entry is 90
    # days old, so this has fired 0 times; an entry with a check is judged by its check (M7), this lists only the
    # unchecked ones
    "memory": {"review_days": 90},
    # Above this a post body gets a nudge from `kit.py done` (never an error: the post is where the detail goes).
    # measured: 2026-12-04, step post bodies run p50 1843, p90 4246 characters (215 posts on the board; measure_limits.py bodies):
    # the nudge goes to the longest tenth, not to most posts (1500 nudged 123 of 215)
    "post_body_max": 4246,
    # measured: 2026-12-04, the board's events come p50 0.7, p90 10.7 minutes apart while people work (1093
    # timestamps; measure_limits.py board_gaps): the clerk forwards a comment after 5 minutes, inside the p90 gap;
    # orchestrator_idle_minutes 30 is about 3 p90 gaps with no sign of the orchestrator; the clerk's context_limit_k
    # 80k sits above its 1k prompt and below the review sessions' p50 164k (usage ledger, measure_limits.py context)
    "clerk": {"wait_minutes": 5, "context_limit_k": 80, "orchestrator_idle_minutes": 30},
    # agy subagent model tiers: clerk only forwards (flash_lite), cards runs scripts (flash),
    # orchestrator/parts/consultant inherit the session model so the reviewer is never a lesser model than the author.
    "roles": {"orchestrator": {"model": "inherit", "effort": "medium"},
              "clerk": {"model": "flash_lite", "effort": "low"},
              "part": {"model": "inherit", "effort": "medium"},
              "consultant": {"model": "inherit", "effort": "high"},
              "cards": {"model": "flash", "effort": "low"}},
    # SW1: auto_consultant and park_tangents were written here and read by nothing; gone (REMOVED_AUTONOMY_KEYS)
    "autonomy": {
        "level": "balanced",
        "auto_defaults": False,
        "carry_on": False,
    },
    "scope": "single",
    "palette": None,
    "funnel": True,
    "main_branch": "main",
    "trunk_push": False,
    # Claude Code CLI role models (--runtime local): `inherit` = the session's model (no `model` on the Agent call).
    "claude_cli_roles": {"clerk": {"model": "haiku", "effort": "low"}, "part": {"model": "inherit"}, "consultant": {"model": "opus"},
                         "cards": {"model": "haiku"}},
    # Every Claude Code CLI session of the kit runs in this mode (sessions in different modes hold each other's messages).
    "claude_permission_mode": "best",
}
CLAUDE_ROLES = {"part": {"model": "opus", "effort": "high"},
                "clerk": {"model": "haiku", "effort": "low"},
                "orchestrator": {"model": "opus", "effort": "medium"},
                "consultant": {"model": "opus", "effort": "high"}}


def sha(b):
    return hashlib.sha256(b).hexdigest()


def past_kit_blobs(rel):
    """CL25: git blob ids of every committed version of the kit's file `rel` (empty without the kit's git history).
    A target file equal to one of them is a stale copy of the kit's, not the project's own change."""
    try:
        r = subprocess.run(["git", "-C", KIT, "log", "--format=", "--raw", "--no-abbrev", "--", rel],
                           capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return set()
    out = set()
    for line in r.stdout.splitlines():
        f = line.split()
        if len(f) >= 4 and line.startswith(":"):
            out.update(x for x in f[2:4] if set(x) != {"0"})
    return out


def git_blob(b):
    return hashlib.sha1(b"blob %d\0" % len(b) + b).hexdigest()


# CL25: a runtime is installed when its kit hooks directory is in the target, whatever kit.runtime / kit.cli say.
RUNTIME_HOOK_DIRS = {"agy": ".agents/hooks/kit/", "claude": ".claude/hooks/kit/"}


# The kit just before CL28's kit_brief_guard.py: a hook added after it is new to any runtime that lacks it, even when
# the target was last updated from a later kit (Harmonize's --update at 1b13be0 put it in .agents/hooks/kit/ only).
HOOKS_BASELINE = "911718f"
# The hooks kit/hooks/ held at HOOKS_BASELINE (`git ls-tree --name-only 911718f kit/hooks/`): a shallow kit clone (every
# web session) lacks that commit, yet the baseline answer must not depend on the clone's depth.
HOOKS_AT_BASELINE = frozenset({"kit_board_typing.py", "kit_cards_reminder.py", "kit_config.py", "kit_guard.py",
                               "kit_notify.py", "kit_orchestrator_guard.py", "kit_pre_compact.py", "kit_say_it_once.py",
                               "kit_session_start.py", "kit_stop.py", "kit_task_train.py", "kit_web_save.py",
                               "test_hooks.py"})


def _in_kit_at(commit, hook):
    """True / False: kit/hooks/<hook> exists at that kit commit; None: the commit is unknown here."""
    try:
        if subprocess.run(["git", "-C", KIT, "cat-file", "-e", commit + "^{commit}"], capture_output=True,
                          timeout=10).returncode != 0:
            return None
        return subprocess.run(["git", "-C", KIT, "cat-file", "-e", "%s:kit/hooks/%s" % (commit, hook)],
                              capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return None


# CL37: when each later hook entered the kit. A shallow kit clone has no history for _in_kit_at to read; the target's
# manifest still records the date of the kit it was last installed from, and a hook added after that date is new.
HOOKS_ADDED = {"kit_usage.py": "2026-11-24T01:55:00+00:00", "kit_memory_jit.py": "2026-11-24T06:00:00+00:00",
               "kit_wip.py": "2026-11-24T11:48:41+00:00", "kit_activity.py": "2026-11-25T23:30:00+00:00",
               "kit_owner_signal.py": "2026-11-30T03:30:00+00:00", "kit_loop.py": "2026-12-04T12:00:00+00:00",
               "kit_intent_gate.py": "2026-12-05T06:00:00+00:00", "guard.py": "2026-12-06T23:30:00+00:00",
               "guard_rules.py": "2026-12-06T23:30:00+00:00", "save_on_stop.py": "2026-12-07T01:00:00+00:00",
               "sessions.py": "2026-12-07T01:00:00+00:00", "observe.py": "2026-12-07T06:00:00+00:00",
               "observe_rules.py": "2026-12-07T06:00:00+00:00", "loop_kinds.py": "2026-12-10T12:00:00+00:00",
               "task_sync.py": "2026-12-07T09:00:00+00:00", "stage_gate.py": "2026-12-07T12:00:00+00:00"}


def new_since_install(hook, prev_kit, prev_date=None):
    """True when kit/hooks/<hook> is a hook the kit added since the target's runtime was set up (CL28): absent at the
    kit commit the target was last installed from, or at HOOKS_BASELINE. When this kit clone cannot tell (shallow:
    those commits are not here), the manifest's install date against HOOKS_ADDED decides (CL37). Unknown (no recorded
    commit, no date): False, nothing is added (CL22)."""
    if not prev_kit or prev_kit == "unknown":
        return False
    seen = [_in_kit_at(c, hook) for c in (prev_kit, HOOKS_BASELINE)]
    if seen[0] is not None and seen[1] is None:
        # the target's own kit commit is here, the baseline is not (a shallow clone): its recorded hook list answers
        seen[1] = hook in HOOKS_AT_BASELINE
    if any(x is False for x in seen):
        return True
    if all(x is None for x in seen) and prev_date and hook in HOOKS_ADDED:
        return str(prev_date) < HOOKS_ADDED[hook]
    return False


def present_runtimes(t):
    return {n for n, d in RUNTIME_HOOK_DIRS.items() if os.path.isdir(os.path.join(t, d))}


# Files the kit once installed and no longer does where this run did not put them (an update would otherwise leave the old
# copy behind for ever): removed when unchanged since the kit wrote them, else KEPT and named.
RETIRED = {".kit/agents/kit-cards.md": "the board server builds the cards; `kit.py cards` checks them",
           ".kit/agents/kit-route.md": "P4.1: the memory's flow runs at every landing (kitcore/distil.py)",
           ".claude/agents/kit-route.md": "P4.1: the memory's flow runs at every landing (kitcore/distil.py)"}
# Phase 2 (CLEANUP-PLAN): each hook folded into one of the five, in every runtime's hook folder
RETIRED_HOOKS = {"kit_guard.py": "P2.1: guard.py", "kit_orchestrator_guard.py": "P2.1: guard.py",
                 **{h: "P2.3: save_on_stop.py" for h in ("kit_wip.py", "kit_stop.py", "kit_web_save.py", "kit_queue_stop.py",
                                                         "kit_usage.py", "kit_pre_compact.py")},
                 **{h: "P2.4: observe.py" for h in ("kit_activity.py", "kit_loop.py", "kit_owner_signal.py", "kit_notify.py",
                                                    "kit_cards_reminder.py", "kit_board_up.py", "kit_board_typing.py",
                                                    "kit_board_guard.py")},
                 "kit_task_train.py": "P2.5: task_sync.py",
                 "kit_memory_jit.py": "P4.1: stage_gate.py (its module is memory_jit.py)",
                 **{h: "P2.2: stage_gate.py" for h in ("kit_session_start.py", "kit_say_it_once.py", "kit_brief_guard.py",
                                                       "kit_intent_gate.py")},
                 # P2.6: a library, not a hook: its config helpers are in sessions.py, its board rules (CL91) in
                 # kitcore/board_store.py, which kit.py imports itself (CL88's search of the hook folders is gone)
                 "kit_config.py": "P2.6: sessions.py and kitcore/board_store.py"}
for _h, _why in RETIRED_HOOKS.items():
    for _d in (".kit/hooks/",) + tuple(RUNTIME_HOOK_DIRS.values()):
        RETIRED[_d + _h] = _why


SPARSE_REFUSAL = ("REFUSED: %s is a sparse checkout: %d tracked file(s) are not on disk (%s ...). The kit appends to files "
                  "like .gitattributes and .gitignore and finds a project's own hooks by reading its tree, so on a sparse tree it "
                  "writes a hidden file anew and a commit wipes the project's lines. Install into a full checkout: "
                  "`git -C %s sparse-checkout disable` (or a worktree with `git config --worktree core.sparseCheckout false`).")


def sparse_hidden(t):
    """2026-12-09 (Harmonize's clone is sparse): the tracked paths git keeps off disk here (skip-worktree), [] if none."""
    try:
        # signal: git's own exit decides; the timeout only stops a git call that hangs
        r = subprocess.run(["git", "-C", t, "ls-files", "-v"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return []
    return [ln[2:] for ln in r.stdout.splitlines() if ln[:1] == "S"] if r.returncode == 0 else []


def append_merge_setup(t, mdir, dry, log):
    """CL92: the file every part appends to (the memory ledger; MAP6 retired the map's added things) merges by its driver, so a
    part merging the trunk never stops on them: its lines in .gitattributes (committed with the project), its command in
    this clone's git config (each other clone gets it at its session start, `landing.py setup`)."""
    sys.path.insert(0, os.path.join(KIT, "kit"))
    import append_merge
    ga = os.path.join(t, ".gitattributes")
    cur = open(ga, encoding="utf-8").read() if os.path.exists(ga) else ""
    add = [x for x in append_merge.attr_lines(mdir) if x not in cur.splitlines()]
    if add:
        log.append(".gitattributes: + " + ", ".join(add))
    md = os.path.join(t, mdir)
    if os.path.isfile(os.path.join(md, "ledger.md")):
        log.append("%s/ledger.md: one file per entry (LF2, `kit.py ledger migrate`)" % mdir)
    if dry:
        return
    if os.path.isfile(os.path.join(md, "ledger.md")):    # LF2: every project's ledger, one file per entry
        import ledger as _ledger                         # kit/ledger.py, next to append_merge (sys.path above)
        _ledger.migrate(md)
    if os.path.isdir(os.path.join(t, ".git")) or os.path.isfile(os.path.join(t, ".git")):
        append_merge.setup(t, mdir, attributes=True)
    elif add:
        with open(ga, "a", encoding="utf-8", newline="\n") as fh:
            fh.write(("" if not cur or cur.endswith("\n") else "\n") + "\n".join(add) + "\n")


class Installer:
    def __init__(self, target, dry):
        self.t, self.dry, self.log, self.kept = os.path.abspath(target), dry, [], []
        self.touched = set()
        # CL71: not in git; a clone without one rebuilds it from the tree (committed kit files are the kit's)
        self.manifest = kit_manifest.load(self.t, write=False)
        self.manifest.pop("_rebuilt", None)

    def put(self, rel, data, past=()):
        """`past`: git blob ids of earlier kit versions of this file; a target copy equal to one is refreshed (CL25)."""
        if isinstance(data, str):
            data = data.encode("utf-8")
        self.touched.add(rel)
        p = os.path.join(self.t, rel)
        if os.path.exists(p):
            cur = open(p, "rb").read()
            if cur == data:
                self.manifest[rel] = sha(data)
                return
            # in the kit's own repo the installed copy is generated from kit/ (R24): never kept, whatever it holds (a
            # copy installed mid-edit matches no committed blob; it was kept three times on 2026-12-12)
            own = os.path.realpath(self.t) == os.path.realpath(KIT)
            if not own and self.manifest.get(rel) != sha(cur) and not (past and git_blob(cur) in past):
                self.kept.append("KEPT (not the kit's, or changed since): " + rel)
                return
            self.log.append("updated " + rel)
        else:
            self.log.append("wrote " + rel)
        self.manifest[rel] = sha(data)
        if not self.dry:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "wb") as fh:
                fh.write(data)
            if rel.endswith(".py") or rel == ".kit/up":
                os.chmod(p, 0o755)

    def retire(self):
        for rel, why in sorted(RETIRED.items()):
            p = os.path.join(self.t, rel)
            if rel in self.touched or not os.path.isfile(p):
                continue
            if self.manifest.get(rel) != sha(open(p, "rb").read()):
                self.kept.append("KEPT (the kit no longer ships it: %s; changed since, so not removed): %s" % (why, rel))
                continue
            self.log.append("removed %s (the kit no longer ships it: %s)" % (rel, why))
            self.manifest.pop(rel, None)
            if not self.dry:
                os.remove(p)

    def finish(self):
        self.retire()
        if not self.dry:
            os.makedirs(os.path.join(self.t, ".kit"), exist_ok=True)
            with open(os.path.join(self.t, ".kit", "manifest.json"), "w", encoding="utf-8") as fh:
                json.dump(self.manifest, fh, indent=1, sort_keys=True)
                fh.write("\n")


def untrack_generated(t, dry, log):
    """CL71: the manifest and the Artifact's files map leave git (the files stay here): `git rm --cached`, said."""
    try:
        r = subprocess.run(["git", "-C", t, "ls-files", "--", ".kit/manifest.json", ".kit/artifact-files"],
                           capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.SubprocessError):
        return
    tracked = [x for x in r.stdout.splitlines() if x.strip()] if r.returncode == 0 else []
    if not tracked:
        return
    log.append("untracked (generated, kept out of git; commit the removal): " + ", ".join(tracked))
    if not dry:
        subprocess.run(["git", "-C", t, "rm", "-q", "--cached", "--"] + tracked, capture_output=True, timeout=30)


def migrate_config(t, k, out=print):
    """P4.3: an older project's config brought to today's: kit.wip and kit.red.auto_step go (no code reads them: the
    Stop backup always runs, a suite red on main stops `land`), and an Artifact board's kit.artifact.primary is set from
    the board's own `_index` (its copy in .kit/run/artifact/index.json) when the project had none."""
    if k.pop("wip", None) is not None:
        out("REMOVED kit.wip (P4.3: the Stop backup always runs; `kit.py save` saves by hand)")
    red = k.get("red")
    if isinstance(red, dict) and red.pop("auto_step", None) is not None:
        out("REMOVED kit.red.auto_step (P4.3: a suite red on main stops `land`, which names it; no step is filed)")
    if isinstance(red, dict) and not red:
        k.pop("red", None)
    art = k.get("artifact")
    if isinstance(art, dict) and art.get("url") and not art.get("primary"):
        try:
            with open(os.path.join(t, ".kit", "run", "artifact", "index.json"), encoding="utf-8") as fh:
                idx = json.load(fh)
        except (OSError, ValueError):
            idx = {}
        prim = (idx or {}).get("primary") if isinstance(idx, dict) else None
        prim = (prim.get("id") or prim.get("repo") or prim.get("name")) if isinstance(prim, dict) else prim
        if isinstance(prim, str) and prim.strip():
            art["primary"] = prim.strip()
            out("SET kit.artifact.primary: %s (from the board's _index)" % art["primary"])


def load_config(t, a):
    p = os.path.join(t, ".kit", "config.json")
    if os.path.exists(p):
        c = json.load(open(p, encoding="utf-8"))
    else:
        c = json.load(open(os.path.join(KIT, "config", "example.json"), encoding="utf-8"))
        c["mirror"] = {"branch": "board-mirror", "path": "../%s-board-mirror" % slug(a.project or os.path.basename(t)),
                       "overlap_hours": 1}
    k = c.setdefault("kit", {})
    first = not os.path.exists(p)
    for key, v in DEFAULT_KIT.items():
        k.setdefault(key, json.loads(json.dumps(v)))
    if first:
        k["setup"] = True
        k["main_branch"] = None
    # a step made from now on whose review never started is listed by resume; a project's past is not reviewed again
    import datetime
    k.setdefault("review", dict(DEFAULT_KIT["review"])).setdefault("since", datetime.date.today().isoformat())
    k["review"].setdefault("auto", DEFAULT_KIT["review"]["auto"])      # SW1: a config with no `auto` gets the one default
    k["review"].setdefault("train_every", DEFAULT_KIT["review"]["train_every"])
    for key in REMOVED_AUTONOMY_KEYS:                  # SW1: keys no code reads: an update takes them out
        if isinstance(k.get("autonomy"), dict) and k["autonomy"].pop(key, None) is not None:
            print("REMOVED kit.autonomy.%s (no code read it: reviews start by themselves on a milestone step, and a side "
                  "idea of the owner's becomes a planned step)" % key)
    migrate_config(t, k)
    k.setdefault("orchestrator", {}).setdefault("context_limit_k", DEFAULT_KIT["orchestrator"]["context_limit_k"])
    k.setdefault("clerk", {}).setdefault("context_limit_k", DEFAULT_KIT["clerk"]["context_limit_k"])
    for role, v in DEFAULT_KIT["roles"].items():
        k["roles"].setdefault(role, dict(v))
    for role, v in DEFAULT_KIT["claude_cli_roles"].items():
        k["claude_cli_roles"].setdefault(role, dict(v))
    if a.project:
        c["project"] = a.project
    c.setdefault("project", os.path.basename(t))
    if a.board_url:
        c["board_url"] = a.board_url
    elif a.board_port:
        c["board_url"] = "http://127.0.0.1:%d" % a.board_port
    if a.talk:
        c.setdefault("language", {})["talk"] = a.talk
    c.setdefault("language", {}).setdefault("talk", k["talk_language"])
    parts = k.get("parts") or {p: True for p in PARTS}
    if a.parts:
        want = [x.strip() for x in a.parts.split(",") if x.strip()]
        bad = [x for x in want if x not in PARTS]
        if bad or "memory" not in want:
            raise SystemExit("install: --parts takes %s, and always memory (got %s)" % (",".join(PARTS), a.parts))
        parts = {p: p in want for p in PARTS}
    if a.no_board:
        parts["board"] = False
    if a.no_clerk:
        parts["clerk"] = False
    # W2: the clerk is needed where the owner talks on the board, never by platform; `kit.owner_talks` decides it
    from_parts = "chat" if parts.get("clerk") is False else "board"
    kept = str(k.get("owner_talks") or "").strip().lower()
    talks = getattr(a, "owner_talks", None) or (from_parts if (a.no_clerk or a.parts) else kept if kept in ("chat", "board") else from_parts)
    k["owner_talks"] = talks
    parts["clerk"] = talks == "board"
    if a.no_orchestrator:
        parts["orchestrator"] = False
    if not parts["board"]:
        parts["clerk"] = parts["orchestrator"] = False
    k["parts"] = parts
    if a.runtime:
        k["runtime"] = a.runtime
    if first and k.get("runtime") == "claude":
        k["roles"] = {r: dict(v) for r, v in CLAUDE_ROLES.items()}
    if a.mode:
        k["mode"] = a.mode
    if getattr(a, "cli", None):
        k["cli"] = a.cli
    if k.get("runtime") in ("local", "agy", "both") and k.get("cli", "auto") == "auto":
        # The launcher's CLI is chosen here, once, not guessed at each launch: the CLI running this install,
        # else the one installed (agy first). `--cli agy|claude` (or `<cmd> --agy|--claude`) overrides it.
        sys.path.insert(0, os.path.join(KIT, "scripts"))
        import step0_scan  # noqa: E402
        k["cli"] = "agy" if k.get("runtime") in ("agy", "both") else step0_scan.pick_cli()
    if parts["board"] and not c.get("board_url") and k.get("mode", "local") == "local" and k.get("runtime", "local") != "claude":
        c["board_url"] = "http://127.0.0.1:%d" % (a.board_port or 8765)
    if a.survey:
        k["survey"] = a.survey
    elif a.no_survey:
        k["survey"] = "skipped: " + a.no_survey
    if a.setup_done:
        k["setup"] = False
    if a.main_branch:
        k["main_branch"] = a.main_branch
    if a.trunk_push:
        k["trunk_push"] = a.trunk_push == "yes"
    if a.cmd:
        k["cmd"] = a.cmd
    elif a.no_cmd:
        k["cmd"] = ""
    else:
        k.setdefault("cmd", slug(c["project"]))
    if a.memory_dir:
        k["memory_dir"] = a.memory_dir
    elif "memory_dir" not in k:
        k["memory_dir"] = ".story" if os.path.isdir(os.path.join(t, ".story")) else ".board/memory"
    if a.notify_url:
        k["notify_url"] = a.notify_url
    if getattr(a, "scope", None):
        k["scope"] = a.scope
    if getattr(a, "autonomy", None):
        lvl = a.autonomy
        k["autonomy"] = {
            "level": lvl,
            "auto_defaults": lvl == "full_auto",
            "carry_on": lvl == "full_auto",
        }
    if getattr(a, "palette_json", None):
        try:
            k["palette"] = json.loads(a.palette_json)
        except ValueError:
            raise SystemExit("install: --palette-json is not valid JSON")
    elif getattr(a, "palette", None):
        sys.path.insert(0, os.path.join(KIT, "scripts"))
        import step0_scan as _s0
        if a.palette in _s0.BUILTIN_PALETTES:
            k["palette"] = json.loads(json.dumps(_s0.BUILTIN_PALETTES[a.palette]))
        else:
            prof = _s0.build_step0_profile(t)
            matched = next((p for p in prof.get("palettes", []) if p["id"] == a.palette), None)
            k["palette"] = matched or (prof.get("palettes") or [None])[0]
    return c


def trunk(t, k, named, log):
    """origin's HEAD unless named; a named or detected branch missing on origin stops the install."""
    import subprocess

    def git(*a):
        r = subprocess.run(["git", "-C", t] + list(a), capture_output=True, text=True, timeout=60)
        return r.returncode, r.stdout

    rc, url = git("remote", "get-url", "origin")
    if rc:
        k["main_branch"] = k.get("main_branch") or "main"
        log.append("trunk: %s (UNCHECKED: no git remote 'origin' here; pass --main-branch)" % k["main_branch"])
        return
    if not k.get("main_branch"):
        rc, out = git("ls-remote", "--symref", "origin", "HEAD")
        m = re.search(r"ref: refs/heads/(\S+)\s+HEAD", out)
        if rc or not m:
            raise SystemExit("install: could not read origin's default branch (git ls-remote --symref origin HEAD); "
                             "pass --main-branch <the branch sessions start from>")
        k["main_branch"] = m.group(1)
        log.append("trunk: %s (origin's HEAD)" % k["main_branch"])
    if named or log is not None:
        rc, out = git("ls-remote", "--heads", "origin", k["main_branch"])
        if rc or not out.strip():
            raise SystemExit("install: the trunk '%s' does not exist on origin (git ls-remote --heads origin %s is empty); "
                             "name an existing branch with --main-branch" % (k["main_branch"], k["main_branch"]))


# CL22: the owner's permissions the repo already gives, and the ones an earlier install recorded, are never turned off.
sys.path.insert(0, os.path.join(KIT, "scripts"))
from step0_scan import GRANT_FILES, detect_trunk_push, detect_permission_mode  # noqa: E402  (shared with the wizard)


def ask_yes_no(question):
    """One question on a terminal; None without one (an agent's install: it asks the owner with its own tool)."""
    try:
        if not sys.stdin.isatty():
            return None
        return input(question + " [y/N] ").strip().lower() in ("y", "yes", "o", "oui")
    except (EOFError, OSError):
        return None


def keep_on(old, new, path="kit", kept=None):
    """Every boolean on in the old kit config that the new one turns off is put back on (and listed)."""
    kept = [] if kept is None else kept
    if isinstance(old, dict) and isinstance(new, dict):
        for key, ov in old.items():
            if path == "kit" and key in ("parts", "setup", "funnel"):
                continue                                   # the install's own state, and features, not permissions
            if key in new:
                if ov is True and new[key] is False:
                    new[key] = True
                    kept.append("%s.%s" % (path, key))
                elif isinstance(ov, dict):
                    keep_on(ov, new[key], "%s.%s" % (path, key), kept)
    return kept


def permissions(t, k, old_k, a, first, log):
    """trunk_push and claude_permission_mode: found in the repo, kept from before, asked once, or off."""
    if first:
        if a.trunk_push:
            log.append("trunk push: %s (--trunk-push %s)" % ("on" if k["trunk_push"] else "off", a.trunk_push))
        else:
            found = detect_trunk_push(t, k.get("main_branch"))
            if found:
                k["trunk_push"] = True
                log.append("trunk push: on (the repo already grants it: %s:%d: %s)" % found)
            else:
                ans = ask_yes_no("Every session ends by merging its work onto the trunk and pushing it, never forced. "
                                 "Do you give that standing permission?")
                k["trunk_push"] = bool(ans)
                log.append("trunk push: %s" % ("on (asked)" if ans else "off (asked)" if ans is False else
                           "off (nothing in %s grants it; ask the owner once, then rerun with --trunk-push yes)"
                           % "/".join(GRANT_FILES[:2])))
        found = detect_permission_mode(t)
        if found:
            k["claude_permission_mode"] = found[1]
            log.append("permission mode: %s (the repo already sets it: %s defaultMode)" % (found[1], found[0]))
        return
    old_k = old_k or {}
    for key in keep_on(old_k, k):
        log.append("KEPT %s: on (already on in .kit/config.json; to turn it off, edit that file)" % key)
    if old_k.get("claude_permission_mode") == "auto":
        # 2026-11-25, the owner: all checks off by default, as other kits do. "auto" was only the installer's default before
        old_k["claude_permission_mode"] = "best"
        log.append("permission mode: best (every check off once you have accepted Claude Code's bypass mode yourself, auto until then; "
                   "the kit's guards still apply). To keep auto: set kit.claude_permission_mode to \"auto!\" in .kit/config.json")
    if old_k.get("claude_permission_mode") and k.get("claude_permission_mode") != old_k["claude_permission_mode"]:
        k["claude_permission_mode"] = old_k["claude_permission_mode"]
        log.append("KEPT kit.claude_permission_mode: %s (already set in .kit/config.json)" % k["claude_permission_mode"])


def web_setup_line(name):
    """The environment's setup script: THIS project's hooks at user level (one project's: two sets would both run in
    the parent folder). It starts in the folder holding the checkouts; a missing repo is skipped, never a failure."""
    return "if [ -f %s/.kit/user_hooks.py ]; then python3 -I %s/.kit/user_hooks.py install; fi" % (name, name)


def web_multi(c, a, first, log):
    """CL39: several repos on the web. Asked once (or --web-multi), kept after; the environment to create goes in
    kit.web_env, which the orchestrator proposes with create_environment once, on the owner's Like on the board."""
    k = c["kit"]
    cur = k.get("web_env")
    on = None
    if a.web_multi:
        on = a.web_multi == "yes"
    elif isinstance(cur, dict):
        on = bool(cur.get("on", True))
    elif first:
        on = ask_yes_no("Does this project manage several repos from Claude Code web sessions (one environment "
                        "holding every repo, its hooks installed at user level)?")
        if on is None:
            log.append("web, several repos: not asked (no terminal); ask the owner once, then rerun with "
                       "--web-multi yes|no")
            return False
    if not on:
        if isinstance(cur, dict) and cur.get("on", True):
            cur["on"] = False
            log.append("web, several repos: off (--web-multi no)")
        return False
    repos = [x.strip() for x in (a.web_repos or "").split(",") if x.strip()]
    if not repos:
        repos = list((cur or {}).get("repos") or [])
    if not repos:
        repos = [k.get("github")] + [x.get("github") for x in c.get("portfolio") or [] if isinstance(x, dict)]
        repos = [r for r in dict.fromkeys(repos) if r]
    env = dict(cur or {}, on=True, repos=repos, name=(cur or {}).get("name") or slug(c.get("project") or "project"),
               setup_script=web_setup_line((k.get("github") or (repos[0] if repos else "") or "").split("/")[-1]
                                           or os.path.basename(os.path.abspath(a.target))))
    env.setdefault("environment_id", None)
    if env != cur:
        k["web_env"] = env
        log.append("web, several repos: on; the environment to create (kit.web_env): repos %s, setup script `%s`; "
                   "the orchestrator proposes it once, on the owner's Like (`kit.py web-env ask`)"
                   % (", ".join(repos) or "(none: pass --web-repos)", env["setup_script"].replace("\n", "; ")))
    return True


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-") or "project"


def render_vars(text, mapping):
    for k, v in mapping.items():
        text = text.replace("{{%s}}" % k, v)
    return text


def apply_palette(page_html, palette):
    """Apply an inferred Step 0 colour palette (light + dark CSS variables) to board.html."""
    if not isinstance(palette, dict):
        return page_html
    light = palette.get("light") or {}
    dark = palette.get("dark") or {}
    if not light or not dark:
        return page_html

    def _fmt_vars(d):
        keys = ("bg", "surface", "sunk", "ink", "muted", "line", "ember", "ember-ink", "good", "warn", "todo", "question", "info", "done")
        pairs = ["--%s: %s" % (k, d[k]) for k in keys if d.get(k)]
        return "; ".join(pairs) + ";"

    light_block = (
        ":root {\n  " + _fmt_vars(light) + "\n"
        "  --scrim: rgba(18, 24, 38, .55);\n"
        '  --display: "Alegreya", Georgia, "Times New Roman", serif;\n'
        '  --text: "Alegreya Sans", "Segoe UI", system-ui, sans-serif;\n'
        '  --mono: ui-monospace, "SF Mono", Menlo, Consolas, monospace;\n}'
    )
    dark_vars = _fmt_vars(dark)
    dark_media_block = (
        '@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {\n  '
        + dark_vars + "\n  --scrim: rgba(0, 0, 0, .6); color-scheme: dark; } }"
    )
    dark_attr_block = (
        ':root[data-theme="dark"] {\n  '
        + dark_vars + "\n  --scrim: rgba(0, 0, 0, .6); color-scheme: dark; }"
    )

    page_html = re.sub(r":root\s*\{\s*--bg:.*?\n\}", light_block, page_html, count=1, flags=re.S)
    page_html = re.sub(r'@media\s*\(prefers-color-scheme:\s*dark\)\s*\{\s*:root:not\(\[data-theme="light"\]\)\s*\{.*?\}\s*\}', dark_media_block, page_html, count=1, flags=re.S)
    page_html = re.sub(r':root\[data-theme="dark"\]\s*\{.*?\}', dark_attr_block, page_html, count=1, flags=re.S)
    return page_html


_CAP_TAG_RX = re.compile(
    r"(?m)(?:^[ \t]*<!--\s*(if\s+.+?|else|end)\s*-->[ \t]*(?:\r?\n|$))|"
    r"(?:<!--\s*(if\s+.+?|else|end)\s*-->)"
)
_CAP_RULE_KEYS = (
    "launcher", "task_list", "reply_format", "alive_check",
    "welcome_runtime", "cards", "device_cap_gate", "artifact_steps",
)


def template_caps(platform_name=None):
    """Capability dictionary driving `<!-- if cap=val -->` template blocks (P3.5)."""
    pl = kit_platform.norm_platform(platform_name) if platform_name else "agy"
    if not pl:
        pl = "agy"
    caps = kit_platform.caps(pl, probe_local_board=False)
    for key in _CAP_RULE_KEYS:
        caps[key] = kit_platform.rule(key, pl)
    return caps


def _cap_str(val):
    if isinstance(val, bool):
        return "true" if val else "false"
    if val is None:
        return ""
    return str(val)


def _eval_cap_expr(expr, caps):
    for raw_term in expr.split("&&"):
        term = raw_term.strip()
        if not term:
            continue
        if "!=" in term:
            k, v = term.split("!=", 1)
            opts = {x.strip() for x in v.split("|")}
            if _cap_str(caps.get(k.strip())) in opts:
                return False
        elif "=" in term:
            k, v = term.split("=", 1)
            opts = {x.strip() for x in v.split("|")}
            if _cap_str(caps.get(k.strip())) not in opts:
                return False
        elif term.startswith("!"):
            if bool(caps.get(term[1:].strip())):
                return False
        else:
            if not bool(caps.get(term)):
                return False
    return True


def render_caps(text, platform_name=None):
    """Evaluate nested `<!-- if EXPR -->...<!-- else -->...<!-- end -->` blocks via platform.caps()."""
    if "<!--" not in text:
        return text
    caps = template_caps(platform_name)
    out = []
    # Stack frames: [parent_active, branch_cond, in_else]
    stack = []
    pos = 0

    def _active():
        if not stack:
            return True
        parent_on, cond, in_else = stack[-1]
        return parent_on and (not cond if in_else else cond)

    for m in _CAP_TAG_RX.finditer(text):
        if _active():
            out.append(text[pos:m.start()])
        pos = m.end()
        tag = (m.group(1) or m.group(2) or "").strip()
        if tag.startswith("if "):
            parent_on = _active()
            cond = _eval_cap_expr(tag[3:].strip(), caps) if parent_on else False
            stack.append([parent_on, cond, False])
        elif tag == "else":
            if not stack or stack[-1][2]:
                raise SystemExit("install: stray <!-- else --> in template")
            stack[-1][2] = True
        elif tag == "end":
            if not stack:
                raise SystemExit("install: stray <!-- end --> in template")
            stack.pop()
    if stack:
        raise SystemExit("install: unclosed <!-- if --> block in template")
    if _active():
        out.append(text[pos:])
    return "".join(out)


def _runtime_to_platform(rt):
    return {"claude": "web", "local": "agy", "both": "agy"}.get(rt, kit_platform.norm_platform(rt) or "agy")


def render(text, c, platform=None):
    k = c["kit"]
    if platform is not None or "<!-- if " in text:
        pl = platform or _runtime_to_platform(k.get("runtime") or "local")
        text = render_caps(text, pl)
    roles = k.get("roles") or {}
    role_cfg = lambda r: roles.get(r, DEFAULT_KIT["roles"][r])
    cli_roles = k.get("claude_cli_roles") or {}
    cli_role = lambda r: (cli_roles.get(r) or DEFAULT_KIT["claude_cli_roles"][r]).get("model") or "inherit"
    orch_limit_k = str((k.get("orchestrator") or {}).get("context_limit_k", DEFAULT_KIT["orchestrator"]["context_limit_k"]))
    clerk_limit_k = str((k.get("clerk") or {}).get("context_limit_k", DEFAULT_KIT["clerk"]["context_limit_k"]))
    autonomy = k.get("autonomy") or DEFAULT_KIT["autonomy"]
    auto_level = autonomy.get("level") or "balanced"
    if autonomy.get("auto_defaults") or autonomy.get("carry_on"):
        autonomy_rule = (
            "Continuous autonomous mode (`full_auto` — Step 0 anti-sprawl & auto-defaults active): "
            "every `question` post MUST include `default_option`; when a decision can proceed safely with its `default_option`, "
            "apply `default_option` and carry on continuously without stalling the train (note the applied default at the top of the post so the owner can override with one tap). "
            "If the owner mentions a new side-idea or feature tangent, it becomes a planned step (TaskCreate {train, part}), never a detour from the train that runs."
        )
    elif auto_level == "gated":
        autonomy_rule = (
            "Hands-on gated mode (`gated`): wait for explicit owner approval on every `question` or `todo` card before launching new parts or applying choices."
        )
    else:
        autonomy_rule = (
            "Balanced autonomy (`balanced`): launch parallel parts on a 👍 on your proposal; a milestone step's review starts by itself at its Done; a new side-idea of the owner's becomes a planned step, so active trains stay focused."
        )
    vals = {"PROJECT": c["project"], "SLUG": slug(c["project"]),
            "RUNTIME": k.get("runtime") or "local",
            "CMD": k.get("cmd") or "./.kit/up",
            "BOARD_URL": c.get("board_url") or "http://127.0.0.1:8765",
            "MEMORY_DIR": k.get("memory_dir") or ".board/memory",
            "TALK": c["language"]["talk"], "MAIN_BRANCH": k["main_branch"],
            "WAIT": str(k["clerk"]["wait_minutes"]),
            # measured: 2026-12-04, the board's events come p90 10.7 minutes apart while people work (1093 timestamps;
            # measure_limits.py board_gaps): 30 minutes is about 3 p90 gaps with no sign of the orchestrator
            "ORCH_IDLE": str(k["clerk"].get("orchestrator_idle_minutes", 30)),
            "REPO_LINE": ((", `environment_id: \"%s\"` (CL39: the environment holding every repo; never add_repo)"
                           % (k.get("web_env") or {})["environment_id"]) if (k.get("web_env") or {}).get("on")
                          and (k.get("web_env") or {}).get("environment_id")
                          else (", `source_url: \"https://github.com/%s\"`" % k["github"]) if k.get("github")
                          else " (no `source_url`: it gets this session's environment and repositories)"),
            "CONTEXT_K": clerk_limit_k,
            "CLERK_LIMIT_K": clerk_limit_k,
            # Claude Code's own compaction only as a safety net just past the reset point, if a hand-over ever fails.
            "CLERK_AUTOCOMPACT": str(max(100, int(clerk_limit_k) + 40) * 1000),
            "ORCH_LIMIT_K": orch_limit_k,
            "CLERK": c.get("fields", {}).get("clerk", "clerk"),
            "MIRROR_BRANCH": c["mirror"]["branch"], "MIRROR_PATH": c["mirror"]["path"],
            "MSG": str(k["limits"]["message_chars"]), "DONE": str(k["limits"]["done_message_chars"]),
            "ORCH_MODEL": role_cfg("orchestrator")["model"],
            "CLERK_MODEL": role_cfg("clerk")["model"],
            "PART_MODEL": role_cfg("part")["model"], "PART_EFFORT": role_cfg("part")["effort"],
            "CONSULTANT_MODEL": role_cfg("consultant")["model"],
            "CONS_MODEL": role_cfg("consultant")["model"], "CONS_EFFORT": role_cfg("consultant")["effort"],
            "CARDS_MODEL": role_cfg("cards")["model"],
            "CLI_PART_MODEL": cli_role("part"), "CLI_CONS_MODEL": cli_role("consultant"), "CLI_CARDS_MODEL": cli_role("cards"),
            "CLI_CLERK_MODEL": cli_role("clerk"),
            "CLI_PART_MODEL_FLAG": "" if cli_role("part") == "inherit" else "--model %s " % cli_role("part"),
            "CLAUDE_MODE": "\"$(python3 -I .kit/kit.py permission-mode)\"" if (k.get("claude_permission_mode") or "best") == "best" else k["claude_permission_mode"].rstrip("!"),
            "AUTONOMY_LEVEL": auto_level,
            "AUTONOMY_RULE": render_vars(autonomy_rule, {"MEMORY_DIR": k.get("memory_dir") or ".board/memory"})}
    if c["project"].strip().lower().endswith("board"):
        text = text.replace("{{PROJECT}} board", "{{PROJECT}}")
    for n, v in vals.items():
        text = text.replace("{{%s}}" % n, v)
    left = re.findall(r"\{\{[A-Z_]+\}\}", text)
    if left:
        raise SystemExit("install: unrendered %s" % sorted(set(left)))
    return text


def render_template(name, c, platform=None):
    """Read `kit/templates/<name>` and render capability blocks + variables for `platform` (P3.5)."""
    path = os.path.join(KIT, "kit", "templates", name)
    return render(open(path, encoding="utf-8").read(), c, platform=platform)


def build_agy_hooks(board=True, unified=False):
    """Build the agy `.agents/hooks.json` spec for the kit-board named hook, from the table. Without the board only the
    hooks that are installed (MEMORY_HOOKS): a line to a missing file would refuse every call."""
    table = [r for r in hook_table.rows("agy") if board or r[2] in MEMORY_HOOKS]
    spec = {}
    for ev in dict.fromkeys(r[0] for r in table):
        mine = [r for r in table if r[0] == ev]
        if unified:
            # a row on every call (ANY) makes the line run on every call: no matcher (hook_table.tools, the same rule)
            tools = None if any(not r[1] for r in mine) else "|".join(dict.fromkeys(t for r in mine if r[1] for t in r[1].split("|")))
            lines = [(tools or None, DISPATCH["agy"] % ("agy", ev))]
        else:
            lines = [(r[1], CMD % r[2]) for r in mine]
        spec[ev] = [{"matcher": m, "hooks": [{"type": "command", "command": c}]} if m else {"type": "command", "command": c}
                    for m, c in lines]
    return spec


def merge_hooks(t, dry, log, board=True, unified=False):
    p = os.path.join(t, ".agents", "hooks.json")
    s = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}
    desired = build_agy_hooks(board=board, unified=unified)
    if s.get("kit-board") == desired:
        return
    s["kit-board"] = desired
    count = (len(desired.get("SessionStart", [])) + len(desired.get("PreToolUse", []))
             + len(desired.get("PostToolUse", [])) + len(desired.get("PreInvocation", []))
             + len(desired.get("PostInvocation", [])) + len(desired.get("Stop", [])))
    log.append(".agents/hooks.json: kit-board hook block merged in (%d handlers; other hooks kept)" % count)
    if not dry:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(s, fh, indent=2, ensure_ascii=False)
            fh.write("\n")


def merge_agy_mcp(t, dry, log):
    """agy's MCP entry (.agents/mcp_config.json): the antigravity client's, written by kitcore.mcp_entry (CM1)."""
    mcp_entry.write_clients(t, [("antigravity", "the agy runtime")], dry, log)


def merge_client_mcp(t, a, dry, log):
    """CM1: the kit's MCP entry for every agent tool present (platform.detect_clients), in the project file each reads.
    --clients auto (default; off for a target under the temp folder, so a test never reads this machine's home), none,
    or a comma list of client ids."""
    want = (a.clients or ("none" if under_tempdir(t) else "auto")).strip().lower()
    if want == "none":
        return []
    found = kit_platform.detect_clients(project=t)
    if want != "auto":
        ids = [x.strip() for x in want.split(",") if x.strip()]
        bad = [x for x in ids if x not in kit_platform.CLIENTS]
        if bad:
            log.append("--clients: unknown %s (known: %s)" % (", ".join(bad), ", ".join(kit_platform.CLIENTS)))
        why = dict(found)
        found = [(x, why.get(x, "named by --clients")) for x in ids if x in kit_platform.CLIENTS]
    return mcp_entry.write_clients(t, found, dry, log)


# CL38: the permission rules every Claude Code project of the kit gets in .claude/settings.json permissions.allow.
# The owner, 2026-12-12: "All lands are approved. Always. No permission check should block this. Never."
ALLOW_RULES = ("mcp__claude-code-remote__add_repo",
               "mcp__claude-code-remote__register_repo_root",
               "Bash(python3 -I .kit/kit.py land:*)",
               "Bash(python3 -I .kit/kit.py step complete:*)",
               "Bash(python3 -I .kit/end_session.py:*)",
               "Bash(python3 -I .kit/kit.py:*)",
               "Bash(python3 -I .kit/board_cli.py:*)",
               "Bash(python3 -I .kit/web_takeover.py:*)",
               "Bash(git push origin:*)",
               "Bash(git push -u origin:*)",
               "Artifact",
               "ArtifactData",
               "ArtifactComments",
               # the same tools under their MCP names (a web session has these; the owner, 2026-12-12: "Add them")
               "mcp__claude-artifacts__db_get",
               "mcp__claude-artifacts__db_list",
               "mcp__claude-artifacts__db_query",
               "mcp__claude-artifacts__db_write",
               "mcp__claude-artifacts__db_write_files",
               "mcp__claude-code-remote__create_session",
               "mcp__claude-code-remote__send_message",
               "mcp__claude-code-remote__list_sessions",
               "mcp__claude-code-remote__get_session",
               "mcp__claude-code-remote__list_events",
               # the owner, 2026-12-12: what a part ran in a whole step (FL1) and accept-edits mode would have prompted for
               "Bash(python3 tests/:*)",
               "Bash(git add:*)",
               "Bash(git commit:*)",
               "Bash(git fetch:*)",
               "Bash(git worktree:*)",
               "Bash(cp kit/:*)",
               # CM1 piece 1 (the owner, 2026-12-12: "add the permissions for everything that has been blocked by
               # permission, and everything that would have been asked as a permission in accepts edits mode"): every
               # tool and command the 271 usage rows of 2026-12-02..12 record (kitcore/allow_audit.py measures them).
               # The guard's refusals still hold under these (a hook refuses after an allow rule).
               "mcp__claude-artifacts",
               "mcp__claude-code-remote",
               "Agent", "AskUserQuestion", "EnterWorktree", "ExitWorktree", "ExitPlanMode", "ListAgents", "Monitor",
               "ReadNotifications", "SendMessage", "SendUserFile", "Skill", "TaskStop", "WebSearch", "WebFetch",
               "Bash(python3:*)", "Bash(node:*)", "Bash(git:*)", "Bash(gh:*)", "Bash(claude:*)", "Bash(curl:*)",
               "Bash(awk:*)", "Bash(bash:*)", "Bash(cat:*)", "Bash(cmp:*)", "Bash(cp:*)", "Bash(cut:*)", "Bash(date:*)",
               "Bash(diff:*)", "Bash(du:*)", "Bash(echo:*)", "Bash(env:*)", "Bash(file:*)", "Bash(find:*)",
               "Bash(grep:*)", "Bash(gzip:*)", "Bash(head:*)", "Bash(kill:*)", "Bash(ls:*)", "Bash(mkdir:*)",
               "Bash(mv:*)", "Bash(pgrep:*)", "Bash(pkill:*)", "Bash(printf:*)", "Bash(ps:*)", "Bash(pwd:*)",
               "Bash(rg:*)", "Bash(rm:*)", "Bash(sed:*)", "Bash(setsid:*)", "Bash(sleep:*)", "Bash(sqlite3:*)",
               "Bash(ss:*)", "Bash(stat:*)", "Bash(tail:*)", "Bash(timeout:*)", "Bash(tr:*)", "Bash(wc:*)",
               "Bash(which:*)", "Bash(xargs:*)")


def kit_hook_files(board):
    return [h for h in HOOKS if board or h in MEMORY_HOOKS]


def unify_refusals(t, manifest):
    """Why this target cannot move to one line per event yet: a kit hook it changed, or a line of its own that runs a
    kit hook another way. Both are its work: nothing is moved over them."""
    out = []
    for d in RUNTIME_HOOK_DIRS.values():
        for h in HOOKS:
            p = os.path.join(t, d + h)
            if not os.path.isfile(p):
                continue
            cur = open(p, "rb").read()
            src = open(os.path.join(KIT, "kit", "hooks", h), "rb").read()
            if cur not in (src, SHIM.encode("utf-8")) and manifest.get(d + h) != sha(cur) \
                    and git_blob(cur) not in past_kit_blobs("kit/hooks/" + h):
                out.append("%s is not the kit's (changed here)" % (d + h))
    try:
        s = json.load(open(os.path.join(t, ".claude", "settings.json"), encoding="utf-8"))
    except OSError:
        return out
    except ValueError:
        return out + [".claude/settings.json is not valid JSON"]
    kit = {CLAUDE_CMD % h for h in HOOKS}
    for ev, groups in (s.get("hooks") or {}).items():
        for c in (str(x.get("command") or "") for g in groups for x in g.get("hooks", [])):
            if c not in kit and any(d + h in c for d in RUNTIME_HOOK_DIRS.values() for h in HOOKS):
                out.append(".claude/settings.json %s runs a kit hook its own way: %s" % (ev, c))
    return out


def strip_claude_lines(hooks, ours):
    """Drop the command lines `ours` accepts (and the groups and events left empty); returns how many."""
    n = 0
    for ev in list(hooks):
        keep = []
        for g in hooks[ev]:
            hs = [h for h in g.get("hooks", []) if not ours(str(h.get("command") or ""))]
            n += len(g.get("hooks", [])) - len(hs)
            if hs or not g.get("hooks"):
                keep.append(dict(g, hooks=hs) if g.get("hooks") else g)
        if keep:
            hooks[ev] = keep
        else:
            del hooks[ev]
    return n


def merge_dispatch_settings(t, dry, log, board, runtime):
    """One line per event in .claude/settings.json; the kit's per-hook lines go, every other line stays."""
    p = os.path.join(t, ".claude", "settings.json")
    s = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}
    before = json.dumps(s)
    hooks = s.setdefault("hooks", {})
    kit = {CLAUDE_CMD % h for h in HOOKS}
    both = ("cli", "web") if runtime in ("cli", "web") else (runtime,)   # O5e: one committed file serves cli and web
    evs = list(dict.fromkeys(r[0] for rt in both for r in hook_table.rows(rt) if board or r[2] in MEMORY_HOOKS))
    want = {ev: DISPATCH["claude"] % (runtime, ev) for ev in evs}
    gone = strip_claude_lines(hooks, lambda c: c in kit)
    strip_claude_lines(hooks, lambda c: "/.kit/hook.py" in c and c not in want.values())
    for ev, cmd in want.items():
        groups = hooks.setdefault(ev, [])
        line = {"type": "command", "command": cmd,
                "timeout": 10 + max(r[4] for rt in both for r in hook_table.rows(rt, ev))}
        ons = [hook_table.tools(rt, ev) for rt in both if hook_table.rows(rt, ev)]
        on = None if any(o is None for o in ons) else "|".join(dict.fromkeys(x for o in ons for x in o.split("|")))
        want_g = {"matcher": on, "hooks": [line]} if on else {"hooks": [line]}
        if want_g not in groups:                             # the kit's line is written whole: its tools may have grown
            strip_claude_lines(hooks, lambda c: c == cmd)
            hooks.setdefault(ev, []).append(want_g)
    _claude_extras(s, board and any(r[2] == "task_sync.py" for r in hook_table.rows(runtime)))
    if json.dumps(s) == before:
        return
    log.append(".claude/settings.json: one kit line per event (%d; %d per-hook lines replaced; other lines kept)" % (len(want), gone))
    if not dry:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(s, fh, indent=2, ensure_ascii=False)
            fh.write("\n")


def retire_old_hooks(ins, since, today):
    """After the move: the old copies forward to .kit/hooks for SHIM_DAYS, then go."""
    import datetime
    keep = (datetime.date.fromisoformat(today) - datetime.date.fromisoformat(since)).days < SHIM_DAYS
    n = 0
    for d in RUNTIME_HOOK_DIRS.values():
        for h in HOOKS:
            p = os.path.join(ins.t, d + h)
            if not os.path.isfile(p):
                continue
            if keep and h != "test_hooks.py":
                if open(p, encoding="utf-8").read() != SHIM and not ins.dry:
                    with open(p, "w", encoding="utf-8") as fh:
                        fh.write(SHIM)
                ins.manifest[d + h] = sha(SHIM.encode("utf-8"))
                n += 1
                continue
            ins.log.append("removed " + d + h)
            ins.manifest.pop(d + h, None)
            if not ins.dry:
                os.remove(p)
        full = os.path.join(ins.t, d)
        if not ins.dry and os.path.isdir(full) and set(os.listdir(full)) <= {"__pycache__"}:
            shutil.rmtree(full)
    if n:
        ins.log.append("%d old hook paths forward to .kit/hooks until %d days after %s (sessions already running)" % (n, SHIM_DAYS, since))


def back_to_separate(ins):
    """--no-unified-hooks: the dispatcher's lines, its files and the forwarders go; the caller then installs as before."""
    p = os.path.join(ins.t, ".claude", "settings.json")
    if os.path.isfile(p):
        s = json.load(open(p, encoding="utf-8"))
        if strip_claude_lines(s.get("hooks") or {}, lambda c: "/.kit/hook.py" in c) and not ins.dry:
            with open(p, "w", encoding="utf-8") as fh:
                json.dump(s, fh, indent=2, ensure_ascii=False)
                fh.write("\n")
    for rel in [".kit/hooks/" + h for h in HOOKS] + [".kit/hook.py"]:
        f = os.path.join(ins.t, rel)
        if os.path.isfile(f) and ins.manifest.get(rel) == sha(open(f, "rb").read()):
            ins.manifest.pop(rel)
            if not ins.dry:
                os.remove(f)
    for d in RUNTIME_HOOK_DIRS.values():                   # a forwarder has nothing left to forward to
        for h in HOOKS:
            f = os.path.join(ins.t, d + h)
            if os.path.isfile(f) and open(f, encoding="utf-8").read() == SHIM and not ins.dry:
                os.remove(f)
    ins.log.append("unified hooks off: back to one line per hook")


def _claude_extras(s, tasks):
    """The settings beside the hooks; returns how many were added."""
    added = 0
    if tasks:
        # Claude Code's task tools (TaskCreate / TaskUpdate) are off unless this is set; the orchestrator plans with
        # them and task_sync.py puts each step on its train.
        env = s.setdefault("env", {})
        if env.get("CLAUDE_CODE_ENABLE_TODO_TOOLS") != "1":
            env["CLAUDE_CODE_ENABLE_TODO_TOOLS"] = "1"
            added += 1
    # CL38: a Claude Code web session attaches another repo (an attached board, the kit repo, a real project to test
    # on) with add_repo; auto mode's classifier refuses it ("Unauthorized Access") unless the project allows it.
    # Merged into the project's own rules (never one dropped, never doubled).
    allow = s.setdefault("permissions", {}).setdefault("allow", [])
    for rule in ALLOW_RULES:
        if rule not in allow:
            allow.append(rule)
            added += 1
    return added


def merge_claude_settings(t, dry, log, board=True, spec=None):
    p = os.path.join(t, ".claude", "settings.json")
    s = json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {}
    hooks = s.setdefault("hooks", {})
    added = _claude_extras(s, board and any(f == "task_sync.py" for _, _, f in (spec or [])))
    for ev, matcher, f in (spec or CLAUDE_SETTINGS):
        if not board and f not in MEMORY_HOOKS:
            continue
        cmd = CLAUDE_CMD % f
        groups = hooks.setdefault(ev, [])
        if any(h.get("command") == cmd for g in groups for h in g.get("hooks", []) if (g.get("matcher") or None) == matcher):
            continue
        # CL30: the same kit hook already there under a matcher that covers the kit's: kept; a narrower one is widened
        # (Harmonize's brief guard on Bash only let ArtifactData replies pass), never doubled
        want = set(matcher.split("|")) if matcher else None
        mine = [g for g in groups if any(h.get("command") == cmd for h in g.get("hooks", []))]
        if any(not g.get("matcher") or (want is not None and want <= set(str(g["matcher"]).split("|"))) for g in mine):
            continue
        narrow = next((g for g in mine if len(g.get("hooks", [])) == 1), None)
        if narrow is not None and matcher:
            narrow["matcher"] = "|".join(list(dict.fromkeys(str(narrow["matcher"]).split("|") + matcher.split("|"))))
            added += 1
            continue
        g = {"hooks": [{"type": "command", "command": cmd}]}
        if matcher:
            g = {"matcher": matcher, **g}
        groups.append(g)
        added += 1
    if added:
        log.append(".claude/settings.json: %d kit hook/permission lines merged in (existing lines kept)" % added)
        if not dry:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as fh:
                json.dump(s, fh, indent=2, ensure_ascii=False)
                fh.write("\n")


def deny_connectors_config(a, c, t):
    """O2 (R1j): kit.deny_connectors in the config: from --deny-connectors, else (first install or --update with none
    recorded) step 0's survey when the session's tools were recorded; a recorded list is kept as the owner left it."""
    a.deny_before = list(c["kit"].get("deny_connectors_applied") or ())
    _deny_from_survey(a, c, t)
    c["kit"]["deny_connectors_applied"] = list(c["kit"].get("deny_connectors") or ())
    if not c["kit"]["deny_connectors_applied"]:
        c["kit"].pop("deny_connectors_applied")


def _deny_from_survey(a, c, t):
    raw = getattr(a, "deny_connectors", None)
    if raw is not None:
        raw = raw.strip()
        if raw.lower() in ("none", "off", ""):
            c["kit"]["deny_connectors"] = []
            return
        if raw.lower() != "auto":
            c["kit"]["deny_connectors"] = [x.strip() for x in raw.split(",") if x.strip()]
            return
    elif "deny_connectors" in c["kit"]:
        return
    sys.path.insert(0, os.path.join(KIT, "scripts"))
    import step0_scan  # noqa: E402
    got = step0_scan.detect_connector_deny(t, cfg=c)
    if got["tools"] or raw is not None:
        c["kit"]["deny_connectors"] = got["deny"]


def merge_connector_deny(t, dry, log, names, before=()):
    """O2 (R1j): the project's denied connectors in .claude/settings.json (deniedMcpServers), its own entries kept;
    `before`: what the kit denied at its last install (kit.deny_connectors_applied), taken out when no longer named."""
    if not names and not before:
        return
    from kitcore import runtime_posts
    p = os.path.join(t, ".claude", "settings.json")
    s = {}
    if os.path.exists(p):
        with open(p, encoding="utf-8") as fh:
            s = json.load(fh)
    n = runtime_posts.merge_deny(s, names, before)
    if n:
        log.append(".claude/settings.json: %d connector deny line(s) changed (deniedMcpServers, kit.deny_connectors)" % n)
        if not dry:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            with open(p, "w", encoding="utf-8") as fh:
                json.dump(s, fh, indent=2, ensure_ascii=False)
                fh.write("\n")


FRESH_CMD = 'python3 -I "$CLAUDE_PROJECT_DIR/.kit/kit.py" fresh'


def merge_fresh_line(t, dry, log):
    """CL53b: a Claude Code project whose SessionStart is its own script (Harmonize's session-start.sh) never runs the
    kit's hook, so its sessions started on old code without a word. Its settings get one SessionStart line of the kit's:
    `kit.py fresh` (the CHECKOUT line, or nothing). Not added where the kit's SessionStart hook already runs."""
    p = os.path.join(t, ".claude", "settings.json")
    if not os.path.isfile(p):
        return
    with open(p, encoding="utf-8") as fh:
        s = json.load(fh)
    groups = (s.get("hooks") or {}).get("SessionStart") or []
    cmds = [str(h.get("command") or "") for g in groups for h in (g.get("hooks") or [])]
    if any(c == FRESH_CMD or "stage_gate.py" in c or "kit_session_start.py" in c or ("/.kit/hook.py" in c and "SessionStart" in c) for c in cmds):
        return
    s.setdefault("hooks", {}).setdefault("SessionStart", []).append(
        {"hooks": [{"type": "command", "command": FRESH_CMD, "timeout": 45}]})
    log.append(".claude/settings.json: SessionStart runs `kit.py fresh` (CL53: its own session-start script does not run the kit's hook)")
    if not dry:
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(s, fh, indent=2, ensure_ascii=False)
            fh.write("\n")


def fold_forks(t, c, dry, log):
    """CL61: every project hook in .claude/settings.json that does a kit hook's job. Each one is folded (what it adds
    becomes kit settings in `c`, its lines leave settings.json, the kit's hook is wired in its place), kept on purpose
    (kit.forks.keep {path: reason}: named here every time), or refused with what differs (nothing of it changes).
    Returns (folded forks, refusal lines, kept paths)."""
    p = os.path.join(t, ".claude", "settings.json")
    try:
        s = json.load(open(p, encoding="utf-8"))
    except (OSError, ValueError):
        return [], [], []
    keep = ((c["kit"].get("forks") or {}).get("keep") or {})
    done, refused, kept = [], [], []
    for f in forks.find(t, s):
        if f["path"] in keep:
            log.append("fork kept: %s does the job of the kit's %s (%s), kept by kit.forks.keep: %s" % (
                f["path"], f["kit"], f["job"], keep[f["path"]]))
            kept.append(f["path"])
            continue
        settings, differs = forks.fold(t, f, KIT)
        if differs:
            refused.append("%s (%s, %s) shadows the kit's %s and cannot be folded: %s" % (
                f["path"], f["job"], "/".join(f["events"]), f["kit"], "; ".join(differs)))
            continue
        dropped = settings.pop("_dropped", [])
        for key, value in settings.items():
            forks.set_dotted(c, key, value)
        if dropped:
            log.append("fork %s: not kept as rules, the kit's hook says its own numbers here: %s" % (
                f["path"], " | ".join(dropped)))
        n = forks.unwire(s, f)
        log.append("fork folded: %s (%s) -> the kit's %s; %s; %d line(s) out of .claude/settings.json (the file stays, "
                   "unused: delete it when you like)" % (f["path"], f["job"], f["kit"], ", ".join(
                       "%s = %s" % (k, json.dumps(v, ensure_ascii=False)) for k, v in settings.items()) or "no setting", n))
        done.append(f)
    if done and not dry:
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(s, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
    return done, refused, kept


def forks_summary(folded, refused, kept):
    """CL87: one line an update always prints when the project has a hook doing a kit hook's job: how many were folded,
    kept on purpose, and left unfolded and unkept (those keep a kit fix from reaching the project)."""
    if not (folded or refused or kept):
        return ""
    return "forks: %d folded, %d kept on purpose (kit.forks.keep), %d unfolded and unkept" % (len(folded), len(kept), len(refused))


def wire_folded(ins, folded, unified, runtime):
    """After a fold: the kit's hook runs on each event the fork served (its own line, or the dispatcher's)."""
    if not folded:
        return
    p = os.path.join(ins.t, ".claude", "settings.json")
    s = json.load(open(p, encoding="utf-8")) if os.path.isfile(p) else {}
    added = []
    for f in folded:
        for ev in f["events"]:
            if forks.kit_hook_wired(s, f["kit"], ev):
                continue
            if unified:
                cmd = DISPATCH["claude"] % (runtime if runtime in ("web", "cli") else "cli", ev)
            else:
                rel = RUNTIME_HOOK_DIRS["claude"] + f["kit"]
                if not os.path.isfile(os.path.join(ins.t, rel)):
                    ins.put(rel, open(os.path.join(KIT, "kit", "hooks", f["kit"]), encoding="utf-8").read())
                cmd = CLAUDE_CMD % f["kit"]
            s.setdefault("hooks", {}).setdefault(ev, []).append({"hooks": [{"type": "command", "command": cmd}]})
            added.append("%s on %s" % (f["kit"], ev))
    if added:
        ins.log.append(".claude/settings.json: the kit's hook wired where a fork was: %s" % ", ".join(added))
        if not ins.dry:
            with open(p, "w", encoding="utf-8") as fh:
                json.dump(s, fh, indent=2, ensure_ascii=False)
                fh.write("\n")


def under_tempdir(t):
    """True when t is inside the system temp folder (tempfile.gettempdir(), /tmp, $TMPDIR)."""
    import tempfile
    real = os.path.realpath(t)
    roots = {os.path.realpath(r) for r in (tempfile.gettempdir(), "/tmp", os.environ.get("TMPDIR") or "/tmp")}
    return any(real == r or real.startswith(r.rstrip(os.sep) + os.sep) for r in roots)


def is_git_worktree(t):
    """True when t is a linked git worktree (an ephemeral part/agent checkout, not the main checkout)."""
    for p in (os.path.abspath(t), os.path.realpath(t)):
        norm = p.replace(os.sep, "/") + "/"
        if "/.gemini/antigravity-cli/worktrees/" in norm or "/.claude/worktrees/" in norm:
            return True
    if os.path.isfile(os.path.join(t, ".git")):
        return True
    try:
        r = subprocess.run(
            ["git", "-C", t, "rev-parse", "--git-dir", "--git-common-dir"],
            capture_output=True, text=True, timeout=10,
        )
        if r.returncode == 0:
            lines = [ln.strip() for ln in r.stdout.splitlines() if ln.strip()]
            if len(lines) >= 2:
                git_dir = os.path.realpath(os.path.join(t, lines[0]))
                common_dir = os.path.realpath(os.path.join(t, lines[1]))
                if git_dir != common_dir:
                    return True
    except (OSError, subprocess.SubprocessError):
        pass
    return False


def install_cmd(t, cmd_name, dry, log, extra_args=""):
    """Install a one-word launcher in ~/.local/bin/<cmd_name> (override dir with $KIT_BIN_DIR)."""
    if not cmd_name or "/" in cmd_name or " " in cmd_name:
        return
    if not os.environ.get("KIT_BIN_DIR") and is_git_worktree(t):
        # A part's linked git worktree is ephemeral; overwriting ~/.local/bin/<cmd> breaks the launcher once removed.
        log.append("SKIPPED command `%s`: %s is a git worktree (set KIT_BIN_DIR to install its launcher)" % (cmd_name, t))
        return
    if not os.environ.get("KIT_BIN_DIR") and under_tempdir(t):
        # A trial install in /tmp would point the real `board` at a folder that disappears.
        log.append("SKIPPED command `%s`: %s is a temp folder (set KIT_BIN_DIR to install its launcher)" % (cmd_name, t))
        return
    bin_dir = os.environ.get("KIT_BIN_DIR") or os.path.expanduser("~/.local/bin")
    dst = os.path.join(bin_dir, cmd_name)
    marker = "# kit-board launcher"
    suffix = (" " + extra_args.strip()) if extra_args.strip() else ""
    content = "#!/usr/bin/env bash\n%s\nexec %s%s \"$@\"\n" % (marker, json.dumps(os.path.join(t, ".kit", "up")), suffix)
    if os.path.exists(dst):
        try:
            with open(dst, encoding="utf-8") as fh:
                cur = fh.read()
        except OSError:
            cur = ""
        if cur == content:
            return
        if marker not in cur:
            log.append("KEPT %s (already exists and not a kit launcher; pass --cmd <other-name>)" % dst)
            return
    log.append("command: `%s` -> %s" % (cmd_name, dst))
    if not dry:
        os.makedirs(bin_dir, exist_ok=True)
        with open(dst, "w", encoding="utf-8") as fh:
            fh.write(content)
        os.chmod(dst, 0o755)



def github_of(path):
    """owner/repo of a clone's origin on github.com, or ""."""
    try:
        url = subprocess.run(["git", "-C", path, "remote", "get-url", "origin"], capture_output=True, text=True,
                             timeout=10).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return ""
    m = re.search(r"github\.com[:/]+([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?$", url)
    if not m:
        m = re.search(r"/git/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?/?$", url)   # a Claude Code web session's proxy
    return m.group(1) if m else ""


def attach_spec(spec):
    """--attach name=path | path | name=github:owner/repo  ->  (name, absolute path or "", "owner/repo" or "")."""
    spec = spec.strip()
    aname, rest = (spec.split("=", 1) if "=" in spec else ("", spec))
    aname, rest = aname.strip(), rest.strip()
    if rest.startswith("github:"):
        gh = rest[len("github:"):].strip().strip("/")
        return aname or gh.split("/")[-1], "", gh
    apath = os.path.abspath(os.path.expanduser(rest))
    return aname or os.path.basename(apath), apath, github_of(apath) if os.path.isdir(apath) else ""

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("target")
    ap.add_argument("--project")
    ap.add_argument("--talk", help="the language to talk to the owner in (default English)")
    ap.add_argument("--board-url", help="override board URL (default http://127.0.0.1:<port> in local mode)")
    ap.add_argument("--board-port", type=int, help="local board server port (default 8765)")
    ap.add_argument("--runtime", choices=["local", "agy", "claude", "arena", "generic", "both"],
                    help="which harness configs to install (default local: agy + the Claude Code CLI on this computer; "
                         "agy: agy only; claude: Claude Code Web Artifact; both: agy + Claude Code Web hybrid)")
    ap.add_argument("--cli", choices=["auto", "agy", "claude"],
                    help="which CLI the one-word launcher opens (default auto: kit.cli, else the one installed, agy first)")
    ap.add_argument("--mode", choices=["local", "hybrid"], help="local: localhost board_server; hybrid: Claude Artifact + git_watch.py")
    ap.add_argument("--cmd", help="one-word terminal command installed in ~/.local/bin/<cmd> (default: project slug)")
    ap.add_argument("--no-cmd", action="store_true", help="skip installing the ~/.local/bin/<cmd> shortcut")
    ap.add_argument("--memory-dir", help="memory directory relative to repo root (default: .story if present, else .board/memory)")
    ap.add_argument("--notify-url", help="optional phone push webhook URL (e.g. https://ntfy.sh/<topic>)")
    ap.add_argument("--palette", help="Step 0 inferred colour palette id (e.g. project-inferred, ember-classic, oled-cyber, forest-sage)")
    ap.add_argument("--palette-json", help="Custom Step 0 colour palette JSON object (light & dark CSS variables)")
    ap.add_argument("--autonomy", choices=["full_auto", "balanced", "gated"], help="Step 0 autonomy & anti-sprawl profile")
    ap.add_argument("--scope", choices=["single", "all"], help="Step 0 board scope: single project or all discovered projects")
    ap.add_argument("--attach", action="append", default=[], help="Attach another repo's board (name=path, path, or name=github:owner/repo) into .kit/config.json portfolio; the GitHub name (read from the clone's origin) lets an Artifact board show it too")
    ap.add_argument("--deny-connectors", default=None, help="O2: MCP servers this project's Claude Code sessions do not load: 'auto' (step 0's survey of the recorded session tools), 'none', or a comma list of server names (deniedMcpServers)")
    ap.add_argument("--clients", default=None, help="CM1: agent tools to write the kit's MCP entry for: 'auto' (those present: their folder under $HOME or in the project), 'none', or a comma list of ids (kitcore/platform.py CLIENTS)")
    ap.add_argument("--mcp-readers", default=None, help="Claude Artifact MCP Link Readers: 'auto' (Step 0 scan), 'none', or comma list (sharepoint,gmail,gdrive,outlook,notion,linear)")
    ap.add_argument("--no-funnel", action="store_true", help="Disable default Tailscale Funnel auto-setup in .kit/up")
    ap.add_argument("--tui", "--wizard", dest="tui", action="store_true", help="Launch TWRP-style clickable terminal GUI installer seeded by Step 0 scan")
    ap.add_argument("--bootstrap", action="store_true", help="1-command bootstrap: pre-seed _orchestrator & KIT-installed into local SQLite DB")
    ap.add_argument("--no-bootstrap", action="store_true", help="skip default SQLite bootstrap on arena/generic installs")
    ap.add_argument("--demo", action="store_true", help="seed sample memory, 4-lane demo posts, _dashboard, and _trains for instant evaluation")
    ap.add_argument("--main-branch")
    ap.add_argument("--trunk-push", choices=["yes", "no"], help="the owner's standing permission to push the trunk")
    ap.add_argument("--survey", help="step 0's report (survey/<date>/report.md): required at the first install")
    ap.add_argument("--no-survey", metavar="WHY", help="install without step 0 (the reason is recorded)")
    ap.add_argument("--quick", action="store_true", help="<60s trial install: skips Step 0 ceremony, defaults project/language, and bootstraps local DB")
    ap.add_argument("--parts", help="comma list among memory,board,clerk,orchestrator (memory always)")
    ap.add_argument("--unified-hooks", action="store_true", help="one settings line per event (.kit/hook.py) and one copy "
                    "of the hooks (.kit/hooks), kept by later --update runs; refused over hooks the project changed")
    ap.add_argument("--no-unified-hooks", action="store_true", help="back to one settings line per hook")
    ap.add_argument("--no-board", action="store_true", help="memory and its hooks only (no page, clerk, orchestrator)")
    ap.add_argument("--no-clerk", action="store_true", help="the same as --owner-talks chat")
    ap.add_argument("--owner-talks", choices=["chat", "board"], help="W2: where the owner talks to the lead: board "
                    "comments (a clerk carries them) or chat (no clerk); kept in kit.owner_talks")
    ap.add_argument("--no-orchestrator", action="store_true")
    ap.add_argument("--setup-done", action="store_true", help="README step 8: the install is reported; hooks speak again")
    ap.add_argument("--update", action="store_true", help="Update an existing install to this kit: every kit file "
                    "unchanged since it was installed is refreshed, a file changed in the project is kept (and listed), "
                    "the project's own settings in .kit/config.json are reused; nothing else is asked")
    ap.add_argument("--keep-fork", action="append", default=[], metavar="PATH=WHY", help="CL87: keep a project hook "
                    "that does a kit hook's job on purpose (kit.forks.keep in .kit/config.json): it stays wired and every "
                    "update names it with WHY; PATH as the update's REFUSED line names it")
    ap.add_argument("--verify", action="store_true", help="Verify installed kit files against SHA-256 hashes in .kit/manifest.json")
    ap.add_argument("--uninstall", action="store_true", help="Remove unmodified kit files recorded in .kit/manifest.json")
    ap.add_argument("--web-multi", choices=["yes", "no"], help="CL39: the project manages several repos from Claude Code "
                    "web sessions (one environment with every repo; the project's hooks at user level)")
    ap.add_argument("--web-repos", help="CL39: the environment's repos, owner/name comma list (default: this repo and "
                    "the portfolio's GitHub repos)")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if a.quick:
        if not a.survey and not a.no_survey:
            a.no_survey = "quick install"
        if not a.project:
            a.project = os.path.basename(os.path.abspath(a.target)) or "board"
        if not a.talk:
            a.talk = "en"
        if not a.no_bootstrap:
            a.bootstrap = True
    t = os.path.abspath(a.target)
    if not os.path.isdir(t):
        raise SystemExit("install: %s is not a directory" % t)
    hidden = sparse_hidden(t)
    if hidden:
        raise SystemExit(SPARSE_REFUSAL % (t, len(hidden), ", ".join(hidden[:3]), t))
    if a.verify:
        mf = kit_manifest.load(t, write=False)              # CL71: rebuilt from the tree when this clone has none
        if len([k for k in mf if not k.startswith("_")]) == 0:
            print("verify: no .kit/manifest.json found in %s, and no kit file in its tree" % t)
            return 1
        ok_n, mod_n, miss_n = 0, 0, 0
        for rel, expected_sha in sorted(mf.items()):
            if rel.startswith("_"):
                continue
            fp = os.path.join(t, rel)
            if not os.path.isfile(fp):
                print("MISSING  " + rel)
                miss_n += 1
            elif sha(open(fp, "rb").read()) != expected_sha:
                print("MODIFIED " + rel)
                mod_n += 1
            else:
                ok_n += 1
        print("verify: %d ok, %d modified, %d missing" % (ok_n, mod_n, miss_n))
        return 0 if (mod_n == 0 and miss_n == 0) else 1
    if a.uninstall:
        mp = os.path.join(t, ".kit", "manifest.json")
        mf = kit_manifest.load(t, write=False)              # CL71: rebuilt from the tree when this clone has none
        if len([k for k in mf if not k.startswith("_")]) == 0:
            print("uninstall: no .kit/manifest.json found in %s" % t)
            return 0
        removed, kept = [], []
        for rel, expected_sha in sorted(mf.items()):
            if rel.startswith("_"):
                continue
            fp = os.path.join(t, rel)
            if not os.path.isfile(fp):
                continue
            if sha(open(fp, "rb").read()) == expected_sha:
                removed.append(rel)
                if not a.dry_run:
                    os.remove(fp)
            else:
                kept.append(rel)
        if not a.dry_run and not kept:
            try:
                os.remove(mp)
            except OSError:
                pass
        for r in removed:
            print(("would remove " if a.dry_run else "removed ") + r)
        for k in kept:
            print("KEPT (modified since install): " + k)
        print("uninstall: %d removed, %d kept" % (len(removed), len(kept)))
        return 0
    if a.tui:
        sys.path.insert(0, os.path.join(KIT, "scripts"))
        import twrp_wizard as _tw
        wiz_args = [t]
        if a.palette:
            wiz_args.extend(["--palette", a.palette])
        if a.autonomy:
            wiz_args.extend(["--autonomy", a.autonomy])
        if a.runtime:
            wiz_args.extend(["--runtime", a.runtime])
        if a.scope:
            wiz_args.extend(["--scope", a.scope])
        if a.dry_run:
            wiz_args.append("--dry-run")
        return _tw.main(wiz_args)
    first = not os.path.exists(os.path.join(t, ".kit", "config.json"))
    if a.update and first:
        raise SystemExit("install --update: no .kit/config.json in %s: nothing installed here to update (install first)" % t)
    if first and not (a.survey or a.no_survey):
        raise SystemExit("install: step 0 first. Run the survey (step0/survey-code.md or step0/survey-chat.md) and pass "
                         "its report with --survey survey/<date>/report.md; its recommendation says which parts to install "
                         "(--no-board, --no-clerk, --no-orchestrator). Only if the owner declines step 0: --no-survey \"<why>\".")
    if a.survey and not os.path.isfile(a.survey):
        raise SystemExit("install: --survey %s: no such file" % a.survey)
    old_p = os.path.join(t, ".kit", "config.json")
    old_k = json.load(open(old_p, encoding="utf-8")).get("kit") if os.path.exists(old_p) else None
    c = load_config(t, a)
    perm_log = []
    lim = c["kit"].setdefault("limits", {})
    for key in ("message_chars", "done_message_chars"):
        if not isinstance(lim.get(key), int) or lim[key] > MESSAGE_CEILING:
            if key in lim:
                perm_log.append("kit.limits.%s: %s -> %d (CL38: messages between sessions are pointers)" % (key, lim[key], MESSAGE_CEILING))
            lim[key] = MESSAGE_CEILING
    if a.no_funnel:
        c["kit"]["funnel"] = False
    elif "funnel" not in c["kit"]:
        c["kit"]["funnel"] = True
    if not c["kit"].get("github"):
        gh_t = github_of(t)                            # the clerk starts orchestrators on this repository
        if gh_t:
            c["kit"]["github"] = gh_t
    if "pinned_docs" not in c["kit"]:
        _pin_candidates = (
            "PLAN.md", "ROADMAP.md", "TODO.md", "CLAUDE.md", "AGENTS.md", "README.md",
            "docs/WORKPLAN.md", "docs/DISCIPLINE.md", "docs/ARCHITECTURE.md",
        )
        c["kit"]["pinned_docs"] = [p for p in _pin_candidates if os.path.isfile(os.path.join(t, p))]
    if a.attach:
        port_list = list(c.get("portfolio") or [])
        seen_paths = {os.path.abspath(x["path"]) for x in port_list if isinstance(x, dict) and x.get("path")}
        seen_gh = {x.get("github") for x in port_list if isinstance(x, dict) and x.get("github")}
        for spec in a.attach:
            aname, apath, gh = attach_spec(spec)
            if apath and apath in seen_paths:
                continue
            if gh and gh in seen_gh:
                for x in port_list:                       # the same repo attached again: fill in what was missing
                    if isinstance(x, dict) and x.get("github") == gh and apath and not x.get("path"):
                        x["path"] = apath
                continue
            row = {"name": aname}
            if apath:
                row["path"] = apath
                seen_paths.add(apath)
            if gh:
                row["github"] = gh
                seen_gh.add(gh)
            port_list.append(row)
        c["portfolio"] = port_list
    if a.mcp_readers is not None:
        raw_mr = a.mcp_readers.strip().lower()
        if raw_mr in ("none", "off", ""):
            c["kit"]["mcp_readers"] = []
        elif raw_mr == "auto":
            sys.path.insert(0, os.path.join(KIT, "scripts"))
            import step0_scan  # noqa: E402
            c["kit"]["mcp_readers"] = step0_scan.detect_mcp_readers(t)["readers"]
        else:
            c["kit"]["mcp_readers"] = [x.strip().lower() for x in raw_mr.split(",") if x.strip()]
    elif c["kit"].get("runtime") == "claude" and "mcp_readers" not in c["kit"]:
        sys.path.insert(0, os.path.join(KIT, "scripts"))
        import step0_scan  # noqa: E402
        detected_mr = step0_scan.detect_mcp_readers(t)["readers"]
        if detected_mr:
            c["kit"]["mcp_readers"] = detected_mr
    deny_connectors_config(a, c, t)
    ins = Installer(t, a.dry_run)
    if a.unified_hooks and not c["kit"].get("unified_hooks"):
        import datetime
        c["kit"]["unified_hooks"] = datetime.date.today().isoformat()      # since when: the forwarders' age
    unified = bool(c["kit"].get("unified_hooks")) and not a.no_unified_hooks
    if unified:
        rt0, here = c["kit"].get("runtime", "local"), present_runtimes(t)
        why = ["its %s hooks are the project's own choice (kit.runtime %s does not name that runtime)" % (n, rt0)
               for n, key, rts in (("agy", "agy", ("agy", "both", "local")), ("Claude Code", "claude", ("claude", "both", "local")))
               if key in here and rt0 not in rts]
        why += unify_refusals(t, ins.manifest)
        if why:
            raise SystemExit("install: --unified-hooks refused, nothing was changed:\n  " + "\n  ".join(why))
    elif c["kit"].pop("unified_hooks", None):
        back_to_separate(ins)
    trunk(t, c["kit"], a.main_branch, ins.log if (first or a.main_branch) else None) if (first or a.main_branch) else None
    permissions(t, c["kit"], old_k, a, first, perm_log)
    multi_web = web_multi(c, a, first, perm_log)
    ins.log.extend(perm_log)
    parts = c["kit"]["parts"]
    notes = []
    for kf in a.keep_fork:                         # CL87: a fork kept on purpose, said once on the command line
        path, _, why = kf.partition("=")
        if not path.strip() or not why.strip():
            raise SystemExit("install: --keep-fork %r refused: write PATH=WHY (why it stays the project's own)" % kf)
        c["kit"].setdefault("forks", {}).setdefault("keep", {})[path.strip()] = why.strip()
        ins.log.append("kit.forks.keep: %s kept on purpose: %s" % (path.strip(), why.strip()))
    folded, fork_refused, fork_kept = fold_forks(t, c, a.dry_run, ins.log) if not first else ([], [], [])
    cfg = json.dumps(c, indent=1, ensure_ascii=False) + "\n"
    p = os.path.join(t, ".kit", "config.json")
    if not os.path.exists(p) or open(p, encoding="utf-8").read() != cfg:
        ins.log.append(("wrote " if not os.path.exists(p) else "updated ") + ".kit/config.json")
        ins.manifest.pop(".kit/config.json", None)
        if not a.dry_run:
            os.makedirs(os.path.dirname(p), exist_ok=True)
            open(p, "w", encoding="utf-8").write(cfg)
    rd = lambda *x: open(os.path.join(KIT, *x), encoding="utf-8").read()
    rt = c["kit"].get("runtime", "local")
    claude_only = rt == "claude"
    want_agy = rt in ("agy", "both", "local")
    want_claude = rt in ("claude", "both", "local")
    # The Claude Code CLI next to agy, on the local board server: `.kit/up` opens either (--agy / --claude), so its guides
    # come with any runtime that has the local board (CLI-agnostic); only its .claude hooks stay with runtime local.
    claude_cli = rt in ("local", "agy", "both")
    claude_cli_hooks = rt == "local"
    ins.put(".kit/end_session.py", rd("kit", "end_session.py"))
    ins.put(".kit/forks.py", rd("kit", "forks.py"))   # CL61: kit.py doctor names a project hook that shadows a kit hook
    ins.put(".kit/test_guard.py", rd("kit", "test_guard.py"))  # CL48: a test run (KIT_TEST) writes only under a temp folder
    ins.put(".kit/usage.py", rd("scripts", "usage.py"))       # CL37: the usage ledger (kit.py usage)
    ins.put(".kit/kit_manifest.py", rd("kit", "kit_manifest.py"))  # CL71: the manifest, rebuilt where git has none
    ins.put(".kit/ledger.py", rd("kit", "ledger.py"))        # 3-layer memory ledger (observations -> principles)
    ins.put(".kit/kit_import.py", rd("kit", "import", "kit_import.py"))
    # the Artifact board's tools, whatever runs the sessions: its docs mirror and (Artifact mode) the local copy's server
    ins.put(".kit/kit_artifact_sync.py", rd("kit", "claude", "kit_artifact_sync.py"))
    ins.put(".kit/canary.py", rd("scripts", "canary.py"))   # CN1: `kit.py batch`, every batch starts with a canary
    if multi_web:      # CL39: the environment's setup script runs it: the project's hooks at user level
        ins.put(".kit/user_hooks.py", rd("kit", "user_hooks.py"))
        ins.put(".kit/handover.py", rd("kit", "handover.py"))   # its web successor starts in the environment
    if claude_only:
        ins.put(".kit/web_takeover.py", rd("kit", "web_takeover.py"))
        ins.put(".kit/device.py", rd("scripts", "device.py"))
    if not claude_only:
        ins.put(".kit/git_watch.py", rd("kit", "git_watch.py"))
        ins.put(".kit/up", rd("kit", "up"))
        ins.put(".kit/handover.py", rd("kit", "handover.py"))
        ins.put(".kit/web_takeover.py", rd("kit", "web_takeover.py"))
        ins.put(".kit/device.py", rd("scripts", "device.py"))
        ins.put(".kit/step0_scan.py", rd("scripts", "step0_scan.py"))
        ins.put(".kit/twrp_wizard.py", rd("scripts", "twrp_wizard.py"))
    # CL25: a runtime whose hooks are in the target but that kit.runtime does not name (Harmonize: runtime and cli agy,
    # its live Claude Code hooks in .claude/hooks/kit/) gets the kit files it has refreshed; nothing is added to it
    # (no new hook, no settings.json), and an absent runtime is never installed (CL22: keep what is installed).
    present = present_runtimes(t)
    new_hooks = {}
    prev_kit = str(ins.manifest.get("_kit_commit") or "").split(" ")[0]
    prev_date = (str(ins.manifest.get("_kit_commit") or "").split(" ") + ["", ""])[1]
    also_agy = "agy" in present and not want_agy
    also_claude = "claude" in present and not want_claude
    if unified:
        ins.put(".kit/hook.py", rd("kit", "hook.py"))
    for h in HOOKS:
        if parts["board"] or h in MEMORY_HOOKS:
            past = past_kit_blobs("kit/hooks/" + h)
            if unified:
                ins.put(".kit/hooks/" + h, rd("kit", "hooks", h), past)
                continue
            if want_agy:
                ins.put(".agents/hooks/kit/" + h, rd("kit", "hooks", h), past)
            if want_claude:
                ins.put(".claude/hooks/kit/" + h, rd("kit", "hooks", h), past)
        for on, d in ((also_agy, RUNTIME_HOOK_DIRS["agy"]), (also_claude, RUNTIME_HOOK_DIRS["claude"])):
            if on and os.path.isfile(os.path.join(t, d + h)):
                ins.put(d + h, rd("kit", "hooks", h), past_kit_blobs("kit/hooks/" + h))
            elif (on and (parts["board"] or h in MEMORY_HOOKS) and h != "test_hooks.py"
                  and (d + h) not in ins.manifest
                  and (new_since_install(h, prev_kit, prev_date)
                       # CL37: a later hook (HOOKS_ADDED) the other runtime got from the kit (its manifest line):
                       # this runtime missed it, whatever the dates or the kit clone's history
                       or (h in HOOKS_ADDED
                           and any((o + h) in ins.manifest for o in RUNTIME_HOOK_DIRS.values() if o != d)))):
                # CL28: a hook the kit added since this runtime was installed (kit_brief_guard.py on Harmonize, whose
                # config names agy while its Claude Code hooks live in .claude/hooks/kit/) goes in too, with its own
                # settings.json lines; a kit hook the project removed (it is in the manifest) is never put back.
                ins.put(d + h, rd("kit", "hooks", h))
                new_hooks.setdefault(d, []).append(h)
    # CL38: messages between sessions are pointers (200 characters, no table or quote). A project with its own
    # say-it-once hook (Harmonize's, at 600) still gets the kit's message guard, guard.py, wired on PreToolUse only:
    # its own hook keeps every other event.
    message_guard = False
    if also_claude and parts["board"]:
        for _g in ("guard.py", "guard_rules.py"):   # P2.1: the send rule
            ins.put(RUNTIME_HOOK_DIRS["claude"] + _g, rd("kit", "hooks", _g))
        message_guard = True
    if want_agy:
        ins.put(".agents/skills/memory/SKILL.md", rd("kit", "skills", "memory", "SKILL.md"))
    if want_claude:
        ins.put(".claude/skills/memory/SKILL.md", rd("kit", "skills", "memory", "SKILL.md"))
    if parts["board"]:
        ins.put(".kit/kit.py", rd("scripts", "kit.py"))
        _kc_dir = os.path.join(KIT, "kit", "kitcore")
        if os.path.isdir(_kc_dir):
            for _kf in sorted(os.listdir(_kc_dir)):
                if _kf.endswith(".py"):
                    ins.put(".kit/kitcore/" + _kf, rd("kit", "kitcore", _kf))
        ins.put(".kit/ledger.md", rd("kit", "ledger.md"))       # CL32: the kit's lessons, tagged with their roles: its ledger layer
        ins.put(".kit/lessons.md", rd("kit", "lessons.md"))     # now a pointer to it: an old copy's lessons are not read twice
        ins.put(".kit/board_server.py", rd("kit", "board", "board_server.py"))   # also the Artifact mode's local copy
        ins.put(".kit/shim.js", rd("kit", "board", "shim.js"))
        ins.put(".kit/board_cli.py", rd("kit", "board", "board_cli.py"))
        ins.put(".kit/post_gate.py", rd("kit", "board", "post_gate.py"))
        ins.put(".kit/access.py", rd("kit", "board", "access.py"))     # board_server.py: who may do what, every route
        ins.put(".kit/landing.py", rd("kit", "landing.py"))
        ins.put(".kit/append_merge.py", rd("kit", "append_merge.py"))   # CL92: the ledger and map-added merge, both sides kept
        ins.put(".kit/notify.py", rd("kit", "notify.py"))       # board_server.py and the Artifact hook: one notification rule
        ins.put(".kit/board_token.py", rd("kit", "board", "board_token.py"))
        if not claude_only:
            for _vf in ("pdf.min.js", "pdf.worker.min.js"):
                _vp = os.path.join(KIT, "kit", "board", "vendor", _vf)
                if os.path.isfile(_vp):
                    ins.put(".kit/vendor/" + _vf, open(_vp, "rb").read())
            ins.put(".kit/mcp_stdio.py", rd("kit", "board", "mcp_stdio.py"))
        page = rd("kit", "board", "board.template.html")
        if c["kit"].get("palette"):
            page = apply_palette(page, c["kit"]["palette"])
        sp = os.path.join(t, ".kit", "strings.json")
        if os.path.exists(sp):
            tr = json.load(open(sp, encoding="utf-8"))
            page, used, missing = page_strings.apply(page, page_strings.load_table(), tr.get("strings") or {})
            notes.append("page: %d strings in %s, %d untranslated (.kit/strings.json; add them there, never in the page)" % (used, tr.get("language", "?"), len(missing)))
        page_out = render(page, c)
        if claude_only and c.get("board_url"):
            # Claude Code Web: the server UI layer + an adapter onto the Artifact's capabilities (kit/claude/build_artifact_page.py)
            sys.path.insert(0, os.path.join(KIT, "kit", "claude"))
            import build_artifact_page  # noqa: E402
            readers = c["kit"].get("mcp_readers")
            talk_lang = (c.get("language") or {}).get("talk") or ""
            page_out = build_artifact_page.build(page_out, KIT, c["board_url"], c.get("project") or "board", mcp_readers=readers,
                                                 talk=talk_lang, orch_trigger=c["kit"].get("orch_trigger") or "")
            notes.append("artifact publish: contract %s, capabilities = %s (a full set; the guard refuses one that "
                         "drops the owner's pageOnly path)" % (build_artifact_page.CONTRACT, json.dumps(
                             build_artifact_page.board_capabilities(readers or []))))
        ins.put(".kit/board.html", page_out)
        ins.put(".kit/strings.en.json", rd("kit", "board", "strings.en.json"))
        ins.put(".kit/strings.py", rd("kit", "board", "strings.py"))
        ins.put(".kit/kit_cards.py", rd("kit", "board", "kit_cards.py"))
        main_pl = "web" if claude_only else (rt if rt in ("arena", "generic") else "agy")
        cards_tpl = rd("kit", "claude", "kit-cards.md") if claude_only else rd("kit", "agents", "kit-cards.md")
        ins.put(".kit/BOARD.md", render_template("BOARD.md", c, main_pl))
        if want_agy and claude_only:     # the cards agent is the web's only (no board server there): kit.py cards elsewhere
            ins.put(".kit/agents/kit-cards.md", cards_tpl)
        if want_agy:
            ins.put(".agents/skills/board/SKILL.md", rd("kit", "skills", "board", "SKILL.md"))
        if want_claude:
            # Claude Code on the web opens any repo on GitHub, computer installs included, and has no board server
            # to build the cards: its orchestrator's guide uses this agent. On a computer nothing calls it.
            ins.put(".claude/agents/kit-cards.md", rd("kit", "claude", "kit-cards.md"))
            # DS1: the distiller groups the ledger under themes and principles (`kit.py ledger group`)
            ins.put(".claude/agents/kit-distiller.md", rd("kit", "claude", "kit-distiller.md"))
            ins.put(".claude/skills/board/SKILL.md", rd("kit", "claude", "SKILL.board.md") if claude_only else rd("kit", "skills", "board", "SKILL.md"))
    if parts["clerk"]:
        ins.put(".kit/clerk_pending.py", rd("kit", "clerk", "clerk_pending.py"))
        ins.put(".kit/clerk.md", render_template("clerk.md", c, "web" if claude_only else "agy"))
    if parts["orchestrator"]:
        if claude_only:
            ins.put(".kit/orchestrator.md", render_template("orchestrator.md", c, "web"))
            ins.put(".kit/consultant.md", render_template("consultant.md", c, "web"))
            ins.put(".kit/claude-web/part.md", render_template("part.md", c, "web"))
            ins.put(".kit/runner.md", render_template("runner.md", c, "web"))
            ins.put(".kit/ORCHESTRATOR.md", render_template("ORCHESTRATOR.md", c, "web"))
        else:
            main_pl = rt if rt in ("arena", "generic") else "agy"
            ins.put(".kit/orchestrator.md", render_template("orchestrator.md", c, main_pl))
            art = c["kit"].get("artifact") if isinstance(c["kit"].get("artifact"), dict) else {}
            if "claude.ai/" in str(c.get("board_url") or "") + str(art.get("url") or ""):
                # an Artifact board is worked from the web, whatever runtime the config names
                ins.put(".kit/claude-web/orchestrator.md", render_template("orchestrator.md", c, "web"))
                ins.put(".kit/claude-web/part.md", render_template("part.md", c, "web"))
            ins.put(".kit/consultant.md", render_template("consultant.md", c, main_pl))
            ins.put(".kit/part.md", render_template("part.md", c, main_pl))
            ins.put(".kit/runner.md", render_template("runner.md", c, main_pl))
            ins.put(".kit/ORCHESTRATOR.md", render_template("ORCHESTRATOR.md", c, main_pl))
            if claude_cli:
                for f in ("orchestrator", "ORCHESTRATOR", "consultant", "clerk", "part", "takeover"):
                    ins.put(".kit/claude-cli/%s.md" % f, render_template(f + ".md", c, "cli"))
    mdir = c["kit"].get("memory_dir") or ".board/memory"
    # CL28: memory holds only what no post holds (the ledger, its lessons included; state/ for the orchestrator's timers);
    # what waits on the owner is a question post and a defect an issue post, so no awaits.md nor issues/ is made any more.
    # No lessons/ either: a lesson is a ledger row (`kit.py lesson add`); a project's old lessons/*.md is still read.
    for d in ("state",):
        if not os.path.isdir(os.path.join(t, mdir, d)):
            ins.put("%s/%s/.gitkeep" % (mdir, d), "")
    gi = os.path.join(t, ".gitignore")
    cur = open(gi, encoding="utf-8").read() if os.path.exists(gi) else ""
    gi_add = [x for x in ("%s/before-compaction.md" % mdir, ".kit/board_data/", ".kit/handover.flag", ".kit/handover.log",
                                ".kit/handover-*.gen", ".kit/run/", ".kit/**/__pycache__/", ".claude/hooks/kit/__pycache__/",
                                ".agents/hooks/kit/__pycache__/", ".claude/worktrees/",
                                # CL71: generated, so never merged: built here and by kit_cards
                                ".kit/manifest.json", ".kit/artifact-files/") if x not in cur]
    if gi_add:
        ins.log.append(".gitignore: + " + ", ".join(gi_add))
        if not a.dry_run:
            prefix = "" if cur.endswith("\n") or not cur else "\n"
            open(gi, "a", encoding="utf-8").write(prefix + "\n".join(gi_add) + "\n")
    untrack_generated(t, a.dry_run, ins.log)
    if parts["board"]:
        append_merge_setup(t, mdir, a.dry_run, ins.log)
    if want_agy:
        merge_hooks(t, a.dry_run, ins.log, parts["board"], unified)
        if parts["board"] and not claude_only:
            merge_agy_mcp(t, a.dry_run, ins.log)
        if c["kit"].get("cmd"):
            install_cmd(t, c["kit"]["cmd"], a.dry_run, ins.log)
            if parts["board"] and c["kit"]["cmd"] != "board":
                install_cmd(t, "board", a.dry_run, ins.log, extra_args="--board-only")
    if parts["board"] and merge_client_mcp(t, a, a.dry_run, ins.log) and not os.path.exists(os.path.join(t, ".kit", "mcp_stdio.py")):
        ins.put(".kit/mcp_stdio.py", rd("kit", "board", "mcp_stdio.py"))   # the server the entries start
    if rt in ("arena", "generic") and parts["board"]:
        ins.put("AGENTS.md", render_template("AGENTS.md", c, rt))
    if a.demo and not a.dry_run:
        demo_state = os.path.join(t, mdir, "state", "demo.md")
        if not os.path.exists(demo_state):
            ins.put("%s/state/demo.md" % mdir, "Next: Review the sample board cards and reply with 👍\nPriority: 1\n\n# Demo Workstream\n\n## Steps\n- [x] Install board kit\n- [ ] Review sample cards\n")
        awaits_p = os.path.join(t, mdir, "awaits.md")
        cur_aw = open(awaits_p, encoding="utf-8").read() if os.path.exists(awaits_p) else "# What awaits the owner\n\n"
        if "Confirm demo setup" not in cur_aw:
            with open(awaits_p, "w", encoding="utf-8") as fh:
                fh.write(cur_aw.rstrip() + "\n- [demo] Confirm demo setup works in your browser\n")
        if not os.path.exists(os.path.join(t, "docs", "demo-guide.md")):
            ins.put("docs/demo-guide.md", (
                "# Board Demo Guide\n\n"
                "Welcome to the interactive **board** demo.\n\n"
                "## Viewer Features\n\n"
                "The unified Document Viewer handles **Markdown**, **live HTML**, and **Images** both in floating OS-style windows and directly inline inside posts:\n\n"
                "- **Zero-chrome pinch-to-zoom:** pinch on trackpad or phone to scale content without scaling UI chrome.\n"
                "- **Side-by-side image compare & Draw-to-Annotate:** compare multiple screenshots inline, circle bugs on a transparent canvas, and send annotated PNGs straight to the orchestrator.\n"
                "- **Sandboxed HTML preview:** switch between Mobile, Desktop (with crisp vector zoom on mobile), and `</>` source code; commenting captures live `#hash`, scroll %, and active section.\n\n"
                "```mermaid\nflowchart LR\n  Post[Board Post] --> Inline[Inline Viewer]\n  Inline --> Window[Floating Window]\n  Window --> Orch[Ask the Orchestrator]\n```\n\n"
                "## Section Anchoring\n\n"
                "Clicking any heading in the right outline (or highlighting text) locks the active section so commenting always references the exact `§ Section`.\n"
            ))
        if not os.path.exists(os.path.join(t, "docs", "demo-preview.html")):
            ins.put("docs/demo-preview.html", (
                "<!doctype html>\n<html lang=\"en\"><head><meta charset=\"utf-8\">"
                "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
                "<title>Interactive HTML Preview</title>"
                "<style>"
                "body{font-family:system-ui,sans-serif;margin:0;padding:20px;background:#f4f6f9;color:#1b2433;}"
                ".card{max-width:760px;margin:0 auto;background:#fff;border:1px solid #cfd7e1;border-radius:14px;padding:18px;box-shadow:0 8px 24px rgba(0,0,0,.06);}"
                ".tabs{display:flex;gap:8px;margin:12px 0 16px;}"
                ".tabs button{border:1px solid #cfd7e1;background:#eef2f6;color:#1b2433;padding:6px 12px;border-radius:999px;cursor:pointer;font-weight:600;}"
                ".tabs button[aria-selected='true']{background:#b8561c;color:#fff;border-color:#b8561c;}"
                ".pulse{display:inline-block;width:10px;height:10px;border-radius:50%;background:#2f7a4f;margin-right:6px;animation:p 1.4s ease-in-out infinite;}"
                "@keyframes p{0%,100%{transform:scale(1);opacity:1}50%{transform:scale(1.45);opacity:.45}}"
                ".grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin-top:12px;}"
                ".kpi{background:#eef2f6;border-radius:10px;padding:12px;}"
                ".kpi b{display:block;font-size:1.35rem;color:#b8561c;}"
                "@media (max-width:520px){.grid{grid-template-columns:1fr;}}"
                "</style></head><body><div class=\"card\">"
                "<h2 id=\"sec-hdr\"><span class=\"pulse\"></span>Interactive HTML Sandbox</h2>"
                "<p>Switch tabs below, toggle <b>Mobile / Desktop / &lt;/&gt;</b> in the header, then tap <b>Comment</b> to see live hash &amp; section capture + animation auto-pause.</p>"
                "<div class=\"tabs\" role=\"tablist\">"
                "<button type=\"button\" role=\"tab\" aria-selected=\"true\" data-tab=\"overview\">Overview</button>"
                "<button type=\"button\" role=\"tab\" aria-selected=\"false\" data-tab=\"metrics\">Metrics</button>"
                "<button type=\"button\" role=\"tab\" aria-selected=\"false\" data-tab=\"notes\">QA Notes</button>"
                "</div>"
                "<div id=\"panel-overview\"><h3>Overview Panel</h3><p>Live client-side HTML/CSS/JS running inside a sandboxed repo frame.</p>"
                "<div class=\"grid\"><div class=\"kpi\"><b>12x</b>Smaller reads</div><div class=\"kpi\"><b>0.8m</b>Median wait</div><div class=\"kpi\"><b>0</b>Dependencies</div></div></div>"
                "<div id=\"panel-metrics\" hidden><h3>Metrics Panel</h3><p>Hash is now <code>#metrics</code> — click Comment to verify it captures this exact state.</p></div>"
                "<div id=\"panel-notes\" hidden><h3>QA Notes Panel</h3><p>Try pinching to zoom in Desktop mode on portrait mobile.</p></div>"
                "</div><script>"
                "var btns=document.querySelectorAll('.tabs button');"
                "function show(k){location.hash=k;btns.forEach(function(b){var on=b.dataset.tab===k;b.setAttribute('aria-selected',on?'true':'false');document.getElementById('panel-'+b.dataset.tab).hidden=!on;});}"
                "btns.forEach(function(b){b.addEventListener('click',function(){show(b.dataset.tab);});});"
                "if(location.hash&&document.getElementById('panel-'+location.hash.slice(1)))show(location.hash.slice(1));"
                "</script></body></html>\n"
            ))
        if not os.path.exists(os.path.join(t, "docs", "assets", "demo-before.svg")):
            ins.put("docs/assets/demo-before.svg", (
                "<svg xmlns='http://www.w3.org/2000/svg' width='640' height='400' viewBox='0 0 640 400'>"
                "<rect width='640' height='400' rx='16' fill='#e2e8ef'/>"
                "<rect x='24' y='24' width='592' height='54' rx='10' fill='#ffffff' stroke='#cfd7e1'/>"
                "<text x='44' y='57' font-family='system-ui,sans-serif' font-size='20' font-weight='700' fill='#465162'>BEFORE — Dense Text Toolbar</text>"
                "<rect x='24' y='98' width='284' height='274' rx='12' fill='#ffffff' stroke='#cfd7e1'/>"
                "<rect x='332' y='98' width='284' height='274' rx='12' fill='#ffffff' stroke='#cfd7e1'/>"
                "<rect x='44' y='124' width='180' height='16' rx='6' fill='#cfd7e1'/>"
                "<rect x='44' y='154' width='240' height='12' rx='6' fill='#e2e8ef'/>"
                "<rect x='44' y='178' width='210' height='12' rx='6' fill='#e2e8ef'/>"
                "<rect x='352' y='124' width='160' height='16' rx='6' fill='#cfd7e1'/>"
                "<rect x='352' y='154' width='240' height='12' rx='6' fill='#e2e8ef'/>"
                "<text x='44' y='348' font-family='monospace' font-size='14' fill='#a33b2b'>Status: High chrome clutter</text>"
                "</svg>\n"
            ))
        if not os.path.exists(os.path.join(t, "docs", "assets", "demo-after.svg")):
            ins.put("docs/assets/demo-after.svg", (
                "<svg xmlns='http://www.w3.org/2000/svg' width='640' height='400' viewBox='0 0 640 400'>"
                "<rect width='640' height='400' rx='16' fill='#111826'/>"
                "<rect x='24' y='24' width='592' height='54' rx='10' fill='#1a2335' stroke='#2c3850'/>"
                "<text x='44' y='57' font-family='system-ui,sans-serif' font-size='20' font-weight='700' fill='#e6ebf2'>AFTER — Zero-Chrome Floating Viewer</text>"
                "<circle cx='556' cy='51' r='12' fill='none' stroke='#e8894a' stroke-width='2.5'/>"
                "<circle cx='590' cy='51' r='12' fill='none' stroke='#aab6c8' stroke-width='2'/>"
                "<rect x='24' y='98' width='592' height='274' rx='12' fill='#1a2335' stroke='#e8894a' stroke-width='2'/>"
                "<rect x='48' y='128' width='260' height='18' rx='6' fill='#e8894a'/>"
                "<rect x='48' y='162' width='520' height='12' rx='6' fill='#2c3850'/>"
                "<rect x='48' y='186' width='460' height='12' rx='6' fill='#2c3850'/>"
                "<rect x='48' y='210' width='490' height='12' rx='6' fill='#2c3850'/>"
                "<text x='48' y='348' font-family='monospace' font-size='14' fill='#6cc492'>Status: Crisp editorial canvas + pinch zoom</text>"
                "</svg>\n"
            ))
    if parts["board"] and not claude_only and not a.dry_run:
        # One board token per machine: the project's copy is the machine's (rewritten when it differs); with no
        # machine token yet, the project's own becomes it. Entered once on a phone, never again.
        import board_token as _bt  # kit/board is on sys.path
        _tp, _src = _bt.ensure(t)
        if _src == "machine":   # already the machine's: silent (a rerun changes nothing)
            ins.log.append("board token: the machine's (%s) in .kit/board_data/token, never printed" % _bt.machine_token_path())
    should_bootstrap = (a.bootstrap or a.demo or rt in ("arena", "generic")) and not a.no_bootstrap
    if should_bootstrap and parts["board"] and not claude_only and not a.dry_run:
        from datetime import datetime, timezone
        import board_server as _bs  # already on sys.path via kit/board
        store = _bs.BoardStore(os.path.join(t, ".kit", "board_data"))
        try:
            now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            if not store.get_doc("posts", "_orchestrator").get("exists"):
                store.set_doc("posts", "_orchestrator", {
                    "title": "Ask the orchestrator", "column": "info", "part": "orchestrator",
                    "priority": 3, "created_at": now,
                    "body": "Write here for anything that is not about one post.",
                })
            if not store.get_doc("posts", "KIT-installed").get("exists"):
                store.set_doc("posts", "KIT-installed", {
                    "title": "The board kit is installed", "column": "info", "part": "KIT",
                    "priority": 2, "created_at": now,
                    "body": (
                        "Bootstrapped by `install.py`.\n\n"
                        "- **Start anytime:** run `%s` (or `python3 -I .kit/board_server.py --preview --embed-mode` in sandbox previews).\n"
                        "- **Repo Docs & Memory:** tap the book icon in the header to read any `.md` file in your repo directly from the board — and tap **Comment on this section** to start an orchestrator discussion anchored to what's on your screen.\n"
                        "- **Trains as Tasklists:** switch to **Trains** and tap the checklist icon on any train to see all waves, verdicts, and artifacts; agents can run `python3 -I .kit/kit.py train <name> --zoom <part>` for compact context."
                    ) % (c["kit"].get("cmd") or "./.kit/up"),
                })
            if a.demo:
                from datetime import timedelta
                base_dt = datetime.now(timezone.utc)
                ts = lambda mins: (base_dt - timedelta(minutes=mins)).strftime("%Y-%m-%dT%H:%M:%SZ")
                demo_posts = [
                    ("demo-lmarena-research", {
                        "title": "LMArena research: compare board to competitors",
                        "column": "todo",
                        "part": "RS1",
                        "train": "research",
                        "priority": 1,
                        "minutes": 10,
                        "created_at": ts(2),
                        "body": (
                            "Run a hands-on competitive benchmark comparing **`anlonlt/board`** against adjacent tools "
                            "(e.g. **Vibe Kanban**, **Linear**, **Pad**, **FlowState**, **Conductor**, and **GitHub Projects / Trello**).\n\n"
                            "### Evaluation Criteria\n"
                            "1. **Visual & mobile UX:** desktop + phone layout, dark/light themes, floating multi-window workflow, and one-tap approval ergonomics.\n"
                            "2. **Architecture & durability:** zero-dependency footprint (Python 3 stdlib + single-file HTML), local SQLite + `board-mirror` Git backup, and sandbox/iframe embed support.\n"
                            "3. **Agent contract & token economics:** compact `kit.py` reads, `SessionStart` `.board/memory/` injection, automatic context-limit handovers, and `guard.py` safety hooks.\n"
                            "4. **Honest gaps & roadmap:** where competitors win (e.g. built-in execution plane, multi-user RBAC, integrations) and the top prioritized upgrades for `board`.\n\n"
                            "Post your scorecard, screenshots, and prioritized recommendations directly as a reply below or a new report card."
                        ),
                    }),
                    ("demo-viewer-0", {
                        "title": "Unified Document & Media Viewer foundation",
                        "column": "done",
                        "part": "V0",
                        "train": "viewer",
                        "priority": 3,
                        "created_at": ts(260),
                        "done_at": ts(220),
                        "verdict": "Shipped OS-style floating viewer with pointer-aware drawers and zero-chrome pinch zoom.",
                        "artifacts": ["docs/demo-guide.md"],
                        "bars": ["9/9 checklist tests pass"],
                        "body": "Built the floating Document Viewer with Markdown, Mermaid, and repo asset rendering.",
                    }),
                    ("demo-html-embed", {
                        "title": "Live HTML viewer: test mobile, desktop & code modes",
                        "column": "todo",
                        "part": "V1",
                        "train": "viewer",
                        "parent": "V0",
                        "priority": 1,
                        "minutes": 3,
                        "created_at": ts(18),
                        "verdict": "Waiting on you to verify Mobile, Desktop, and </> code toggles.",
                        "artifacts": ["docs/demo-preview.html"],
                        "body": (
                            "Below is an interactive HTML prototype embedded directly inline from `docs/demo-preview.html`.\n\n"
                            "- Switch tabs inside the preview, toggle **Mobile / Desktop / `</>`** in the viewer header, or pop it out into a floating window.\n"
                            "- Tap **Comment** while on a specific tab to see live `#hash` + section capture and animation auto-pause."
                        ),
                    }),
                    ("demo-image-compare", {
                        "title": "Side-by-side visual compare: Before vs After UI",
                        "column": "question",
                        "part": "V2",
                        "train": "viewer",
                        "parent": "V1",
                        "priority": 1,
                        "created_at": ts(10),
                        "verdict": "Defaulting to After pass unless you pick another option.",
                        "artifacts": ["docs/assets/demo-before.svg", "docs/assets/demo-after.svg"],
                        "images": ["docs/assets/demo-before.svg", "docs/assets/demo-after.svg"],
                        "captions": ["Before: dense text toolbar", "After: zero-chrome floating viewer"],
                        "image_groups": [{"title": "Before vs After (Pinch to zoom, tap to open / draw-to-annotate)", "count": 2}],
                        "options": ["Approve After (Recommended)", "Keep Before", "Tweak spacing"],
                        "default_option": "Approve After (Recommended)",
                        "body": "Compare the two UI passes side-by-side inline below. Pinch to zoom directly in the post, or tap either image to open the full Image Viewer with **Gallery**, **Auto-Fade Header**, and **Draw-to-Annotate**.",
                    }),
                    ("demo-md-section", {
                        "title": "Inline Markdown section viewer & deep links",
                        "column": "info",
                        "status": "in progress",
                        "part": "V3",
                        "train": "viewer",
                        "parent": "V2",
                        "priority": 2,
                        "created_at": ts(5),
                        "verdict": "Running live verification of inline Markdown section embeds.",
                        "artifacts": ["docs/demo-guide.md"],
                        "body": (
                            "Referencing a Markdown section like `docs/demo-guide.md § Viewer Features` automatically embeds a scrollable inline viewer scrolled directly to that heading, with one-click **Comment** and **Open in Document Viewer** pop-out."
                        ),
                    }),
                    ("demo-viewer-later", {
                        "title": "PDF, audio and video open inline",
                        "column": "done",
                        "status": "done",
                        "part": "V4",
                        "train": "viewer",
                        "parent": "V3",
                        "priority": 3,
                        "created_at": ts(1),
                        "verdict": "Built: a repo PDF, audio or video file opens in the viewer, like HTML and images.",
                        "body": "The unified viewer previews the repo's PDFs, audio and video inline (O6: the demo said 'Planned' after they were built).",
                    }),
                    ("demo-todo", {"title": "Try replying or tapping Like", "column": "todo", "part": "D2", "train": "demo", "parent": "D1", "priority": 2, "minutes": 2, "created_at": ts(15), "body": "Leave a comment below or tap **Like** to test the live round-trip."}),
                    ("demo-todo-2", {"title": "Review release checklist for v0.1", "column": "todo", "part": "R3", "train": "release", "parent": "R2", "priority": 1, "minutes": 5, "created_at": ts(16), "body": "CI is green across all 6 suites. Confirm tag name and changelog notes before publishing."}),
                    ("demo-question", {"title": "Pick your preferred workflow mode", "column": "question", "part": "D3", "train": "demo", "parent": "D2", "priority": 2, "created_at": ts(8), "options": ["Live 30-min listener", "Manual '.' check"], "default_option": "Live 30-min listener", "body": "One-tap answers let you decide from your phone without typing."}),
                    ("demo-q-2", {"title": "Default Done lane window", "column": "question", "part": "R4", "train": "release", "parent": "R3", "priority": 2, "created_at": ts(7), "options": ["Last 7 days (Recommended)", "Last 30 days", "Show all"], "default_option": "Last 7 days (Recommended)", "body": "Keeping Done scoped to recent cards prevents an infinite scroll wall at production volume."}),
                    ("demo-info-1", {"title": "Benchmark: mirror reads 12× smaller", "column": "info", "part": "R2", "train": "release", "parent": "R1", "priority": 3, "status": "in progress", "created_at": ts(12), "body": "Measured `kit.py post` vs full JSON dump:\n\n| Operation | Full dump | `kit.py` mirror |\n|---|---|---|\n| Single post | 35.9k chars | 2.9k chars |\n| Open comments | ~120k tokens | 290 chars |"}),
                    ("demo-info-2", {"title": "Nightly doctor check passed", "column": "done", "part": "D1", "train": "demo", "parent": "D0", "priority": 3, "created_at": ts(120), "done_at": ts(110), "body": "`kit.py doctor` verified SQLite integrity (`ok`), zero missing blobs, and clean mirror branch."}),
                    ("demo-demo-later", {"title": "Planned: Configure daily ntfy digest", "column": "info", "status": "later", "part": "D4", "train": "demo", "parent": "D3", "priority": 3, "created_at": ts(2), "verdict": "Scheduled after workflow mode is confirmed.", "body": "Optional push summary when questions wait longer than 30 minutes."}),
                    ("demo-release-later", {"title": "Planned: Tag v0.2 & publish release notes", "column": "info", "status": "later", "part": "R5", "train": "release", "parent": "R4", "priority": 3, "created_at": ts(1), "verdict": "Waiting on v0.1 checklist and Done window sign-off.", "body": "Cut signed tag and publish SHA-256 manifest."}),
                    ("demo-done", {"title": "Board kit installed", "column": "done", "part": "D0", "train": "demo", "priority": 3, "created_at": ts(280), "done_at": ts(275), "body": "SQLite board store, local server, and single-file UI are ready."}),
                    ("demo-done-2", {"title": "Safety hooks verified (guard.py)", "column": "done", "part": "R0", "train": "release", "priority": 3, "created_at": ts(300), "done_at": ts(290), "body": "Destructive `rm -rf`, `git reset --hard`, force-push, and secret staging all blocked cleanly."}),
                    ("demo-done-3", {"title": "Gzip & security headers enabled", "column": "done", "part": "R1", "train": "release", "parent": "R0", "priority": 3, "created_at": ts(240), "done_at": ts(230), "body": "HTML payload compressed ~75% with `Referrer-Policy` and minimal CSP active."}),
                    ("demo-done-4", {"title": "Accessibility pass complete", "column": "done", "part": "D0b", "train": "demo", "priority": 3, "created_at": ts(260), "done_at": ts(250), "body": "Added `<html lang>`, un-nested card like buttons, and raised muted-text contrast ≥ 4.5:1."}),
                ]
                for dpid, ddoc in demo_posts:
                    if not store.get_doc("posts", dpid).get("exists"):
                        store.set_doc("posts", dpid, ddoc)
                demo_comments = [
                    ("demo-cmt-1", {"post_id": "demo-todo", "from": "D1", "text": "Ready for your check — tap Like if the layout looks good on your screen.", "created_at": ts(4)}),
                    ("demo-cmt-2", {"post_id": "demo-todo", "from": "owner", "text": "Looks crisp! Can we also verify dark mode?", "reply_to": "demo-cmt-1", "read": True, "delivered": True, "created_at": ts(3)}),
                    ("demo-cmt-3", {"post_id": "demo-todo", "from": "D1", "text": "Checked dark mode: per-lane tinted cards and ≥ 4.5:1 contrast both pass.", "reply_to": "demo-cmt-2", "created_at": ts(2)}),
                    ("demo-cmt-4", {"post_id": "demo-question", "from": "orchestrator", "text": "Defaulting to **Live 30-min listener** if you don't tap another option.", "created_at": ts(10)}),
                    ("demo-cmt-5", {"post_id": "demo-lmarena-research", "from": "orchestrator", "text": "Focus on what makes `board` genuinely distinct (phone-first approvals, token economics, session memory/handovers, zero-dep deployability) alongside an honest scorecard of where competitors beat it.", "created_at": ts(1)}),
                ]
                for dcid, cdoc in demo_comments:
                    if not store.get_doc("comments", dcid).get("exists"):
                        store.set_doc("comments", dcid, cdoc)
                import kit_cards as _kc
                prev_root = _kc.ROOT
                try:
                    _kc.ROOT = t
                    dash_doc = _kc.build(now)
                    trains_doc = _kc.build_trains(None, dash_doc["rows"], now)
                finally:
                    _kc.ROOT = prev_root
                store.set_doc("posts", "_dashboard", dash_doc)
                store.set_doc("posts", "_trains", trains_doc)
                ins.log.append("demo: seeded 13 sample posts, 5 comments, _dashboard, and _trains in .kit/board_data/board.db")
            ins.log.append("bootstrap: seeded _orchestrator and KIT-installed in .kit/board_data/board.db")
        finally:
            store.close()
    if unified:
        if want_claude:
            # O5e: one committed file for both Claude Code runtimes: the cli line, which hook.py runs as web in a web
            # session (a web line ran web's rows on the owner's computer)
            merge_dispatch_settings(t, a.dry_run, ins.log, parts["board"], "cli")
        import datetime as _dt
        retire_old_hooks(ins, c["kit"]["unified_hooks"], _dt.date.today().isoformat())
    elif want_claude:
        merge_claude_settings(t, a.dry_run, ins.log, parts["board"], CLAUDE_CLI_SETTINGS if claude_cli_hooks else CLAUDE_SETTINGS)
    elif "claude" in present:
        added_h = set(new_hooks.get(RUNTIME_HOOK_DIRS["claude"]) or [])
        # CL30: the kit's guards whose files are there are wired too (and their matchers widened)
        added_h |= {h for h in GUARD_HOOKS if os.path.isfile(os.path.join(t, RUNTIME_HOOK_DIRS["claude"], h))}
        # the web runtime (ArtifactData replies) when the config names an Artifact board or the target's settings
        # already carry the kit's web hooks (Harmonize: runtime agy in the config, Claude Code web hooks in .claude)
        try:
            cur_st = open(os.path.join(t, ".claude", "settings.json"), encoding="utf-8").read()
        except OSError:
            cur_st = ""
        web = ("claude.ai/" in str(c.get("board_url") or "") or bool((c["kit"].get("artifact") or {}).get("url"))
               or "ArtifactData" in cur_st or "kit_orchestrator_guard.py" in cur_st)
        spec = [x for x in (CLAUDE_SETTINGS if web else CLAUDE_CLI_SETTINGS) if x[2] in added_h]
        if message_guard and not any(x[2] == "guard.py" and x[0] == "PreToolUse" for x in spec):
            spec.append(("PreToolUse", SEND_TOOLS, "guard.py"))   # P2.1: the send rule lives in guard.py
        merge_claude_settings(t, a.dry_run, ins.log, parts["board"], spec)
    if want_claude or "claude" in present:
        merge_connector_deny(t, a.dry_run, ins.log, c["kit"].get("deny_connectors"), getattr(a, "deny_before", ()))
    if ".kit/kit.py" in ins.touched and (want_claude or "claude" in present):
        merge_fresh_line(t, a.dry_run, ins.log)
    wire_folded(ins, folded, unified, "web" if claude_only else "cli")
    if new_hooks.get(RUNTIME_HOOK_DIRS["agy"]):
        ins.log.append(".agents/hooks/kit/: new kit hook(s) %s copied; run --update with --runtime agy to wire them in "
                       ".agents/hooks.json" % ", ".join(new_hooks[RUNTIME_HOOK_DIRS["agy"]]))
    import subprocess
    r = subprocess.run(["git", "-C", KIT, "log", "-1", "--format=%h %cI"], capture_output=True, text=True)
    kit_at = r.stdout.strip() or "unknown (not a git clone)"
    ins.manifest["_kit_commit"] = kit_at
    ins.log.append("kit version: " + kit_at) if ins.log else None
    # The Artifact board's page, where the project keeps its source (kit.page_out), for a project whose sessions are not
    # the kit's runtime claude (its .kit/board.html is then the local board's page): built as update_board.py does.
    art = c["board_url"] if "claude.ai/" in str(c.get("board_url") or "") else str(c["kit"].get("artifact_url") or "")
    if c["kit"].get("page_out") and art and parts["board"] and not claude_only:
        sys.path.insert(0, os.path.join(KIT, "kit", "claude"))
        import build_artifact_page  # noqa: E402
        apage = build_artifact_page.build(render(rd("kit", "board", "board.template.html"), c), KIT, art, c.get("project") or "board",
                                          mcp_readers=c["kit"].get("mcp_readers"), talk=(c.get("language") or {}).get("talk") or "",
                                          orch_trigger=c["kit"].get("orch_trigger") or "")
        guide = c["kit"].get("board_guide")
        if guide:
            apage = apage.replace("<code>.kit/BOARD.md</code>", "<code>%s</code>" % guide)
        ins.put(c["kit"]["page_out"], apage)
        notes.append("artifact page: %s; publish it to %s (Artifact publish, same url; W1j, once: contract %s, capabilities = %s, "
                     "a full set the guard checks; after that, no capabilities)" % (
                         c["kit"]["page_out"], art, build_artifact_page.CONTRACT,
                         json.dumps(build_artifact_page.board_capabilities(c["kit"].get("mcp_readers") or []))))
    ins.finish()
    if not a.dry_run:   # P3.3b (m2): the first carte, then at each --update what changed, and its health in one line
        try:
            sys.path.insert(0, os.path.join(KIT, "kit"))
            from kitcore import blueprint as _blueprint
            drawn = _blueprint.save(t)
            notes += [drawn["said"], drawn["line"]]
        except Exception as e:  # noqa: BLE001 - said, never fatal to an install
            notes.append("carte: not drawn (%s: %s)" % (type(e).__name__, str(e)[:160]))
        try:                                           # SL1: the script library, seeded from the usage rows
            from kitcore import library as _library
            notes.append(_library.save(t))
        except Exception as e:  # noqa: BLE001 - said, never fatal to an install
            notes.append("library: not seeded (%s: %s)" % (type(e).__name__, str(e)[:160]))
    print("\n".join(ins.log + ins.kept) if ins.log + ins.kept else "", end="\n" if ins.log + ins.kept else "")
    if a.update and ins.kept:
        print("update: %d file(s) changed in the project were KEPT as they are (listed above). To see what the kit would put "
              "there: `python3 -I %s %s --update --dry-run` lists them; compare by hand with the kit's source, or delete the "
              "file and rerun to take the kit's." % (len(ins.kept), os.path.join(KIT, "install.py"), t))
    if not ins.log:
        print("nothing to change")
    print("\n".join(notes)) if notes else None
    if parts["board"] and c["language"]["talk"].lower() not in ("en", "english") and not os.path.exists(os.path.join(t, ".kit", "strings.json")):
        print("translate: `python3 -I .kit/strings.py template .kit/strings.json`, fill in %s, rerun this install (README step 3)" % c["language"]["talk"])
    if not parts["board"]:
        print("next: the memory is installed (no board): import the project's state into %s (README § Import), commit, push; then --setup-done" % mdir)
    elif claude_only:
        print("next: publish .kit/board.html as a claude.ai Artifact, rerun with --board-url <url>, then README § Install (Claude Code Web)")
        if not c["kit"].get("notify_url"):
            print("notify: ask the owner if they want phone push notifications (ntfy.sh app + account token via request_credential + --notify-url; see README § Install Claude Code Web)")
    elif rt == "arena":
        print("next: start the sandbox preview board server (`python3 -I .kit/board_server.py --host 0.0.0.0 --port 8765 --preview --embed-mode`), post `python3 -I .kit/kit.py welcome --runtime arena --post`, and immediately arm the 30-min listener (`python3 -I .kit/board_cli.py comments wait --timeout 1750`)" )
    else:
        cmd_word = c["kit"].get("cmd") or "./.kit/up"
        port_m = re.search(r":(\d+)", c.get("board_url") or "")
        bport = port_m.group(1) if port_m else "8765"
        import tempfile as _tf
        _tmp_prefix = os.path.abspath(_tf.gettempdir()) + os.sep
        _in_tmp = os.path.abspath(t).startswith(_tmp_prefix)
        if c["kit"].get("funnel", True) and not a.dry_run and not _in_tmp and os.environ.get("KIT_NO_FUNNEL") != "1":
            import shutil as _sh
            if _sh.which("tailscale"):
                rf = subprocess.run(["tailscale", "funnel", "--bg", bport], capture_output=True, text=True)
                if rf.returncode == 0:
                    print("funnel: enabled on port %s (works on phone & NextDNS without Tailscale app)" % bport)
                else:
                    print("funnel (one-time setup for phone + NextDNS + LMArena): sudo tailscale set --operator=$USER && tailscale funnel --bg %s" % bport)
        cli = c["kit"].get("cli") or "agy"
        print("cli: `%s` opens %s (the other one: `%s --%s`, or rerun with --cli %s)" % (
            cmd_word, cli, cmd_word, "claude" if cli == "agy" else "agy", "claude" if cli == "agy" else "agy"))
        print("next: run `%s` from any terminal (starts board on %s, Funnel, and orchestrator + clerk)" % (cmd_word, c.get("board_url", "http://127.0.0.1:8765")))
    if forks_summary(folded, fork_refused, fork_kept):
        print(forks_summary(folded, fork_refused, fork_kept))
    if fork_refused:
        print("REFUSED (CL61): %d project hook(s) do a kit hook's job and cannot be folded into it, so a kit fix would "
              "not reach this project through them. They stay wired as they are until you fold them by hand or keep them "
              "on purpose with kit.forks.keep {\"<path>\": \"<why>\"} in .kit/config.json:\n  %s" % (
                  len(fork_refused), "\n  ".join(fork_refused)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
