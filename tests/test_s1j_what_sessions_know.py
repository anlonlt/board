#!/usr/bin/env python3
"""S1j, what sessions know: M1 (the start set by role, the rest just in time by theme and at its action), NL1 (an entry
landed after a session's start comes at its next turn, once) and NR1 (R17 judges a question by what it touches).

    python3 -m unittest tests.test_s1j_what_sessions_know -v
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
sys.path.insert(0, os.path.join(ROOT, "kit"))
import guard_rules as g  # noqa: E402
import ledger as led  # noqa: E402
import memory_jit as jit  # noqa: E402

MEM = os.path.join(ROOT, ".board", "memory")

LEDGER = """# Memory Ledger

## P1 (principle, active): Mobile first, nothing leaves the screen
scope: project

## D12 (decision, active): A part runs its step to done without stopping
scope: project

## D15 (decision, active): The orchestrator never works in the foreground
scope: project

## R6 (rule, active): Everything is pushed, always, without asking
scope: project
trigger: cmd:git push

## R22 (rule, active): Before a commit run only the runner's own selection
scope: project
trigger: cmd:git commit

## R23 (rule, active): Never overwrite a non-empty _dashboard with empty rows
scope: project

## R40 (rule, active): A drawer opens at the pointer's edge
scope: project
"""

THEMES = """# Themes

## working alone
words: ask, stop, owner
start: part, orchestrator
entries: D12

## orchestrating
words: launch, queue
start: orchestrator
entries: D15

## git and landing
words: git, branch, push, merge
start:
entries: R6, R22

## the board
words: board, dashboard, card, cards
start:
entries: R23

## design
words: drawer, page, phone
start:
entries: P1, R40
"""


class Tmp(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="s1j-")
        self.addCleanup(shutil.rmtree, self.root, True)
        self.mem = os.path.join(self.root, ".board", "memory")
        os.makedirs(self.mem)
        os.makedirs(os.path.join(self.root, ".kit"))
        shutil.copy(os.path.join(ROOT, "kit", "ledger.py"), os.path.join(self.root, ".kit", "ledger.py"))   # an install's
        self.write(LEDGER)
        with open(os.path.join(self.mem, "themes.md"), "w", encoding="utf-8") as fh:
            fh.write(THEMES)
        self.sid = "s1j-test-%s" % os.path.basename(self.root)
        env = mock.patch.dict(os.environ, {"KIT_ROLE": "part"})
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(self.forget)

    def write(self, text):
        with open(os.path.join(self.mem, "ledger.md"), "w", encoding="utf-8") as fh:
            fh.write(text)

    def forget(self):
        p = jit._seen_file(self.root, {"session_id": self.sid})
        if p and os.path.exists(p):
            os.remove(p)

    def prompt(self, text, task=""):
        return jit.prompt_note({"session_id": self.sid, "prompt": text, "cwd": self.root}, self.root, task=task)

    def tool(self, name, cmd=""):
        data = {"session_id": self.sid, "tool_name": name, "tool_input": {"command": cmd} if cmd else {}, "cwd": self.root}
        with mock.patch.object(jit, "NEWER_EVERY_S", 0):
            return jit.tool_note(data, self.root)


class M1Themes(Tmp):
    """I1: a prompt naming a theme prints its rules once; a second prompt on it prints nothing."""

    def test_I1_a_prompt_naming_a_theme_prints_its_rules_once(self):
        out = self.prompt("Why does the drawer cover the page on the phone?")
        self.assertIn("**R40** (design)", out)
        self.assertNotIn("**P1**", out)                     # a principle is in the start set: already seen
        self.assertNotIn("R23", out)                         # another theme
        self.assertEqual(self.prompt("And the drawer again?"), "")

    def test_stress_I1_words_inside_words_and_harness_prompts_bring_nothing(self):
        self.assertEqual(self.prompt("The cardinal pushover drawers-of-water"), "")   # card, push, drawer: not the words
        note = "[SYSTEM NOTIFICATION - NOT USER INPUT]\n<task-notification>the dashboard card</task-notification>"
        self.assertEqual(self.prompt(note), "")
        out = self.prompt("Is the DASHBOARD card right?")               # case and punctuation do not hide a word
        self.assertIn("**R23** (the board)", out)

    def test_I1_the_task_s_words_count_like_the_prompt(self):
        out = self.prompt("Your prompt is printed by `kit.py start`: run it.", task="Fix the board's dashboard rows")
        self.assertIn("**R23**", out)


class M1Start(Tmp):
    """I2: a role's start shows its rules and not another role's; the brief stays under its bar on the live ledger."""

    def test_I2_each_role_starts_with_its_own_rules(self):
        part = [i for i, _ in led.owner_titles(self.mem, "part")["rules"]]
        orch = [i for i, _ in led.owner_titles(self.mem, "orchestrator")["rules"]]
        self.assertEqual(part, ["D12"])
        self.assertEqual(orch, ["D12", "D15"])
        self.assertEqual([i for i, _ in led.owner_titles(self.mem, "part")["principles"]], ["P1"])

    def test_stress_I2_an_entry_no_theme_holds_still_comes_at_start(self):
        self.write(LEDGER + "\n## D30 (decision, active): Something no theme names yet\nscope: project\n")
        self.assertIn("D30", [i for i, _ in led.owner_titles(self.mem, "part")["rules"]])
        res = "\n".join(led.format_resume(self.mem, "part"))
        self.assertIn("D30", res)
        self.assertNotIn("**R6**", res)                    # it comes at `git push`, not in the full resume
        self.assertIn("come just in time", res)

    def test_I2_live_brief_under_its_bar_and_every_rule_has_a_theme(self):
        sys.path.insert(0, os.path.join(ROOT, "kit"))
        from kitcore import resume as R
        themes = led.load_themes(MEM)
        live = {e["id"] for e in led.load_entries(MEM) if e.get("status") == "active" and e.get("kind") in
                ("principle", "rule", "decision")}
        # TH1 (DS1): a rule no theme fits is shown uncategorized until the next pass, never a red suite
        from kitcore import grouping as G
        self.assertTrue(set(G.unplaced(MEM)) >= (live - led.themed_ids(themes)))
        self.assertEqual(sorted(led.themed_ids(themes) - {e["id"] for e in led.load_entries(MEM)}), [])
        for role in ("part", "orchestrator"):
            start = led.owner_titles(MEM, role, kit_root=ROOT)
            brief = R.orchestrator({}, rules=start) if role == "orchestrator" else R.part("p", {"task": "x"}, rules=start)
            self.assertLess(len(brief.encode("utf-8")), R.BRIEF_BYTES, role)
            self.assertNotIn("not shown", brief, role)                        # every start rule fits, by its id
        orch = {i for i, _ in led.owner_titles(MEM, "orchestrator", kit_root=ROOT)["rules"]}
        part = {i for i, _ in led.owner_titles(MEM, "part", kit_root=ROOT)["rules"]}
        self.assertIn("D15", orch)
        self.assertNotIn("D15", part)                                         # the orchestrator's alone
        self.assertNotIn("R30", part | orch)                                  # it comes at `kit.py land`


class M1Triggers(Tmp):
    """I3: a rule keyed to an action prints at that tool call, once a session."""

    def test_I3_git_push_brings_R6_once(self):
        self.assertEqual(self.tool("Bash", "git status"), "")
        out = self.tool("Bash", "cd /x && git push origin s1j")
        self.assertIn("**R6** (at Bash)", out)
        self.assertNotIn("R22", out)
        self.assertEqual(self.tool("Bash", "git push"), "")

    def test_stress_I3_a_command_that_only_names_the_words_is_not_the_action(self):
        self.assertEqual(self.tool("Bash", "echo git push; grep 'git commit' log.txt"), "")
        self.assertIn("**R22**", self.tool("Bash", "FOO=1 git -C /some/dir commit -m x"))

    def test_I3_a_kit_command_with_a_task_brings_its_themes(self):
        self.assertEqual(self.tool("Bash", "python3 -I .kit/kit.py sub p 5 --status done; grep -n dashboard x.md"), "")
        out = self.tool("Bash", "python3 -I .kit/kit.py sub p \"the dashboard rows\"")
        self.assertIn("**R23** (the board)", out)


class NL1Newer(Tmp):
    """I8: an entry landed after the session started is printed at its next turn, once; a refined one again."""

    def test_I8_an_entry_landed_mid_session_comes_at_the_next_turn_once(self):
        self.prompt("hello")                                                  # the session starts: nothing new
        self.write(LEDGER + "\n## D18 (decision, active): Land in parallel\nscope: project\n")
        out = self.prompt("next")
        self.assertIn("New in the ledger since your start", out)
        self.assertIn("**D18** (new)", out)
        self.assertEqual(self.prompt("again"), "")

    def test_stress_I8_on_the_trunk_not_in_the_checkout_and_a_refined_entry(self):
        def git(*a):
            subprocess.run(["git", "-C", self.root] + list(a), check=True, capture_output=True)
        git("init", "-q", "-b", "main")
        git("-c", "user.email=t@t", "-c", "user.name=t", "add", "-A")
        git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "base")
        git("update-ref", "refs/remotes/origin/main", "HEAD")
        self.tool("Bash", "ls")                                               # the first turn records what there is
        git("checkout", "-qb", "other")
        self.write(LEDGER.replace("Everything is pushed, always, without asking", "Everything is pushed at once") +
                   "\n## D19 (decision, active): Landed by another session\nscope: project\n")
        git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qam", "landed")
        git("update-ref", "refs/remotes/origin/main", "HEAD")
        git("checkout", "-q", "main")                                         # this checkout never saw it
        out = self.tool("Bash", "ls")
        self.assertIn("**D19** (new)", out)
        self.assertIn("**R6** (new): Everything is pushed at once", out)       # refined: its words changed
        self.assertEqual(self.tool("Bash", "ls"), "")


class NL1Review(Tmp):
    """The code review's findings on NL1 (2026-12-11), each kept fixed."""

    def test_stress_I8_a_shown_rule_whose_words_change_is_said_again(self):
        self.prompt("git push")                                                # R6 shown by its theme
        self.write(LEDGER.replace("Everything is pushed, always, without asking", "Everything is pushed at once"))
        self.assertIn("**R6** (new): Everything is pushed at once", self.prompt("next"))

    def test_stress_I8_past_the_cap_waits_for_the_next_turn_and_another_role_s_never_comes(self):
        self.prompt("hello")
        more = "".join("\n## D%d (decision, active): Landed %d\nscope: project\n" % (40 + i, i) for i in range(8))
        self.write(LEDGER + more + "\n## D60 (decision, active): Only the orchestrator's\nscope: role:orchestrator\n")
        first, second = self.prompt("a"), self.prompt("b")
        got = [l for l in (first + "\n" + second).split("\n") if "(new)" in l]
        self.assertEqual(len(got), 8)
        self.assertLessEqual(first.count("(new)"), jit.JIT_MAX)
        self.assertNotIn("D60", first + second)


class CrossEntry(Tmp):
    """[cross-entry] The hook itself, as Claude Code runs it: stage_gate's UserPromptSubmit and PreToolUse."""

    def run_hook(self, payload):
        env = dict(os.environ, KIT_ROLE="part", CLAUDE_PROJECT_DIR=self.root)
        env.pop("KIT_POST", None)
        r = subprocess.run([sys.executable, os.path.join(ROOT, "kit", "hooks", "stage_gate.py")], input=json.dumps(payload),
                           capture_output=True, text=True, env=env, cwd=self.root, timeout=60)
        return r.stdout

    def test_I1_cross_entry_the_hook_prints_the_theme_at_a_prompt_and_R6_at_a_push(self):
        base = {"session_id": self.sid, "cwd": self.root, "transcript_path": ""}
        out = self.run_hook(dict(base, hook_event_name="UserPromptSubmit", prompt="the drawer on the phone"))
        self.assertIn("R40", out)
        out = self.run_hook(dict(base, hook_event_name="PreToolUse", tool_name="Bash",
                                 tool_input={"command": "git push origin x"}))
        self.assertIn("R6", out)
        self.assertEqual(self.run_hook(dict(base, hook_event_name="UserPromptSubmit", prompt="the drawer")).strip(), "")


class NR1(unittest.TestCase):
    """I7: R17 judges a question by what its choice touches (the steps it names, read on the board), never its words."""
    POSTS = {"cl89": {"id": "cl89-x", "part": "CL89", "orchestrator": "o1", "launched_at": "t"},
             "k2": {"id": "k2-x", "part": "K2", "orchestrator": "o2", "launched_at": "t", "session_id": "p2"},
             "s1j": {"id": "s1j-x", "part": "S1j", "orchestrator": "o1", "launched_at": "t", "session_id": "p1"}}

    def own(self, text, role, sid, post=""):
        with mock.patch.dict(os.environ, {"KIT_POST": post}):
            return g.own_choice(text, {"session_id": sid}, posts=self.POSTS, role=role)

    def test_I7_its_own_step_is_its_own_choice_whatever_the_words(self):
        for t in ("Should I relaunch CL89?", "CL89: A or B?", "Je relance CL89 ?", "Two fixes for CL89. Which one?"):
            self.assertEqual(self.own(t, "orchestrator", "o1"), ("CL89", "orchestrator"), t)

    def test_stress_I7_what_it_did_not_start_or_does_not_name_is_his(self):
        for t in ("Should I stop K2? I did not start it.", "Which one do you want?", "Why did it loop? Because CL89 merged.",
                  "> Should I relaunch CL89?\nDone.", "`CL89?` is the string that broke."):
            self.assertIsNone(self.own(t, "orchestrator", "o1"), t)
        self.assertEqual(self.own("Should I add a case to S1j?", "part", "p1", post="s1j-x"), ("S1j", "part"))
        # another step is the orchestrator's: the part writes to it, never asks him
        self.assertEqual(self.own("Should CL89 be relaunched?", "part", "p1", post="s1j-x"), ("CL89", "orchestrator's"))

    def test_I7_no_regex_on_prose_is_left_in_R17(self):
        self.assertFalse(hasattr(g, "ASK_CHOICE_RE"))

    def test_I7_post_gate_asks_by_the_mark_not_the_words(self):
        sys.path.insert(0, os.path.join(ROOT, "kit", "board"))
        import post_gate as pg
        self.assertFalse(hasattr(pg, "ASK"))
        for t in ("Je relance CL89 ?", "A or B?", "Should I merge them?"):            # any language, any words
            self.assertIsNotNone(pg.check_comment("c", {"from": "orchestrator", "text": t}), t)
        for t in ("Want me to wait: no, done.", "> Should I?\nMerged.", "`A or B?` broke the parser."):
            self.assertIsNone(pg.check_comment("c", {"from": "orchestrator", "text": t}), t)


if __name__ == "__main__":
    unittest.main()


class CA6SayItOnce(unittest.TestCase):
    """I5: say it once in the commands: no hint that cannot apply, no command naming itself, a cap that holds still."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, os.path.join(ROOT, "tests"))
        from test_handoff import kit
        cls.kit = kit

    def test_I5_no_task_list_paragraph_with_no_open_step(self):
        ix = self.kit._index
        self.assertEqual(ix.task_list_lines("claude_task", 0, []), [])
        self.assertEqual(ix.task_list_lines("claude_task", 0, [{"id": "other"}]), [])
        self.assertTrue(any("TaskCreate" in x for x in ix.task_list_lines("claude_task", 2, [])))

    def test_stress_I5_the_runtime_s_own_paragraph_stays_and_lessons_check_never_names_itself(self):
        self.assertTrue(self.kit._index.task_list_lines("step_cli", 0, []))           # how steps are made, not a rebuild
        rows = [{"id": "K1", "status": "ok"}]
        self.assertIn("lessons check", led.memory_line(rows))
        self.assertNotIn("lessons check", led.memory_line(rows, pointer=False))

    def test_I5_no_delete_hint_with_none_to_delete(self):
        tmp = tempfile.mkdtemp(prefix="s1j-br-")
        self.addCleanup(shutil.rmtree, tmp, True)

        def git(*a, cwd=None):
            subprocess.run(["git"] + list(a), cwd=cwd, check=True, capture_output=True)
        git("init", "-q", "--bare", os.path.join(tmp, "o.git"))
        repo = os.path.join(tmp, "r")
        git("init", "-q", "-b", "main", repo)
        git("-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty", "-m", "a", cwd=repo)
        git("remote", "add", "origin", os.path.join(tmp, "o.git"), cwd=repo)
        git("push", "-q", "origin", "main", cwd=repo)
        with mock.patch.object(self.kit._steps, "_all_posts", return_value={}):
            text, rc = self.kit._sessions.merged_branches(repo)
            self.assertEqual(rc, 0)
            self.assertNotIn("--delete", text)
            git("push", "-q", "origin", "main:old-part", cwd=repo)                      # one branch fully on main
            text, _ = self.kit._sessions.merged_branches(repo)
            self.assertIn("--delete", text)

    def test_I5_no_keep_train_hint_for_a_train_that_does_not_exist(self):
        sn = self.kit._step_new
        with mock.patch.object(sn._steps, "_all_posts", return_value={}):
            r = sn.step_new("t2", "X1", "x", task="x")
        self.assertTrue(r.get("train_refused"), r)
        self.assertNotIn("--keep-train", r["error"])
        self.assertIn("trains new t2", r["error"])
        closed = {"_trains": {"trains": [{"id": "t3", "status": "closed", "why_closed": "met"}]}}
        with mock.patch.object(sn._steps, "_all_posts", return_value=closed), \
                mock.patch.object(sn._steps, "train_record", return_value={"id": "t3", "status": "closed"}), \
                mock.patch.object(sn._steps, "train_check", return_value="train t3 is closed (met)"):
            r = sn.step_new("t3", "X2", "x", task="x")
        self.assertIn("--keep-train", r.get("error", ""))

    def test_I5_the_device_cap_holds_still_within_a_boot(self):
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import device
        store = {}
        with mock.patch.object(device, "save_store"):
            self.assertEqual(device.boot_cap(store, 80, boot="b1"), 80)
            self.assertEqual([device.boot_cap(store, n, boot="b1") for n in (78, 79, 77, 76)], [80] * 4)
            self.assertEqual(device.boot_cap(store, 76, boot="b2"), 76)                # a new boot measures again
            self.assertEqual(device.boot_cap({}, 70, boot=""), 70)                     # no boot id: the live measure


def _read(rel):
    with open(os.path.join(ROOT, rel), encoding="utf-8") as fh:
        return fh.read()


def _hue_sat(hexcolor):
    import colorsys
    h = hexcolor.lstrip("#")
    r, g_, b = (int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    hh, ll, ss = colorsys.rgb_to_hls(r, g_, b)
    return hh * 360, ss


# signal: R32's "short", measured 2026-12-10: the longest first docstring line of kit/kitcore and kit/hooks is 197
DOC_LINE_MAX = 200
# signal: R27's "only relocates", measured on main's four move: commits (31275/31002, 2370/2228 lines added/deleted):
# a move adds what it deletes, give or take its imports
MOVE_SLACK = 0.15


def move_balanced(added, deleted):
    return max(added, deleted) == 0 or abs(added - deleted) <= MOVE_SLACK * max(added, deleted)


class CA8Rules(unittest.TestCase):
    """I6: rules in one place, the ledger: each entry that had only a `code:` anchor gets a check that can fail, and the
    copies elsewhere point to their ids."""
    PAGE = "kit/board/board.template.html"
    SHIM = "kit/board/shim.js"

    def test_I6_P2_a_gesture_never_gets_a_button(self):
        both = _read(self.PAGE) + _read(self.SHIM)
        self.assertIn("pinch", _read(self.SHIM))                                   # the gesture is there
        self.assertNotRegex(both, r'aria-label="[^"]*\b[Zz]oom')                   # and no zoom button

    def test_I6_P4_long_text_ends_with_see_more(self):
        self.assertIn("see more", _read(self.PAGE))

    def test_I6_P6_every_scrolling_window_drawer_pane_or_sheet_contains_its_scroll(self):
        import re
        bad = []
        for m in re.finditer(r"([^{}]+)\{([^{}]*overflow(?:-y)?:\s*auto[^{}]*)\}", _read(self.PAGE)):
            sel = m.group(1).strip().split("\n")[-1]
            if re.search(r"sheet|drawer|pane|modal|win", sel) and "overscroll-behavior" not in m.group(2):
                bad.append(sel.strip()[:80])
        self.assertEqual(bad, [])

    def test_I6_P7_windows_resize_from_eight_edges_and_corners(self):
        shim = _read(self.SHIM)
        for cur in ("ns-resize", "ew-resize", "nwse-resize", "nesw-resize"):     # 2 edges or 2 corners each
            self.assertIn(cur, shim)

    def test_I6_P11_the_reading_measure_and_leading(self):
        page = _read(self.PAGE)
        self.assertRegex(page, r"\.body, \.cmt \.txt\.md \{[^}]*line-height: 1\.65;[^}]*max-width: 72ch")

    def test_I6_P12_five_states_five_hues_in_both_themes(self):
        import re
        page = _read(self.PAGE)
        want = {"todo": (15, 40), "info": (190, 230), "question": (245, 290), "done": (120, 165)}
        for var, (lo, hi) in want.items():
            vals = re.findall(r"--%s:\s*(#[0-9a-fA-F]{6})" % var, page)
            self.assertGreaterEqual(len(vals), 2, var)                             # light and dark
            for v in vals:
                self.assertTrue(lo <= _hue_sat(v)[0] <= hi, (var, v))
        for v in re.findall(r"--later:\s*(#[0-9a-fA-F]{6})", page):
            self.assertLess(_hue_sat(v)[1], 0.25, v)                               # later is a gray

    def test_I6_P13_stdlib_and_vanilla_only(self):
        import ast
        import glob
        import re
        std, local, bad = set(sys.stdlib_module_names), {"kitcore"}, []
        files = [p for p in glob.glob(os.path.join(ROOT, "kit", "**", "*.py"), recursive=True) + glob.glob(
            os.path.join(ROOT, "scripts", "*.py")) + [os.path.join(ROOT, "install.py")] if "vendor" not in p]
        local |= {os.path.basename(p)[:-3] for p in files}
        for p in files:
            try:
                tree = ast.parse(_read(os.path.relpath(p, ROOT)))
            except SyntaxError:
                continue
            for n in ast.walk(tree):
                names = [a.name for a in n.names] if isinstance(n, ast.Import) else (
                    [n.module] if isinstance(n, ast.ImportFrom) and n.level == 0 and n.module else [])
                bad += ["%s: %s" % (os.path.relpath(p, ROOT), x) for x in names if x.split(".")[0] not in std | local]
        self.assertEqual(bad, [])
        for rel in (self.PAGE, self.SHIM):
            self.assertNotRegex(_read(rel), r"<script[^>]+src=\"https?:|<link[^>]+href=\"https?:")

    def test_I6_R26_one_baton_at_a_time(self):
        rows = [r.split("|") for r in _read("docs/CLEANUP-PLAN.md").split("\n") if r.startswith("| ") and r.count("|") >= 7]
        held = [r[1].strip() for r in rows if r[5].strip().startswith("yes") and
                r[6].strip().lower().startswith(("doing", "in progress"))]
        self.assertLessEqual(len(held), 1, held)

    def test_I6_R27_a_move_adds_what_it_deletes(self):
        out = subprocess.run(["git", "-C", ROOT, "log", "--since=2026-12-10", "-E", "--grep=^move:", "--format=%h"],
                             capture_output=True, text=True).stdout.split()
        for c in out:
            st = subprocess.run(["git", "-C", ROOT, "show", "--numstat", "--format=", c], capture_output=True, text=True).stdout
            a = sum(int(x.split()[0]) for x in st.splitlines() if x.split() and x.split()[0].isdigit())
            d = sum(int(x.split()[1]) for x in st.splitlines() if x.split() and x.split()[1].isdigit())
            self.assertTrue(move_balanced(a, d), (c, a, d))

    def test_stress_I6_R27_the_measure_tells_a_move_from_a_change(self):
        self.assertTrue(move_balanced(31275, 31002))
        self.assertFalse(move_balanced(526, 234))                                  # a move that also changed code

    def test_I6_R32_docstrings_stay_short(self):
        import ast
        import glob
        long_ = []
        for p in glob.glob(os.path.join(ROOT, "kit", "kitcore", "*.py")) + glob.glob(os.path.join(ROOT, "kit", "hooks", "*.py")):
            d = ast.get_docstring(ast.parse(_read(os.path.relpath(p, ROOT))))
            if d and len(d.split("\n")[0]) > DOC_LINE_MAX:
                long_.append(os.path.relpath(p, ROOT))
        self.assertEqual(long_, [])

    def test_I6_the_copies_point_to_ledger_ids(self):
        import re
        ids = {e["id"] for e in led.load_entries(MEM)}
        doc = _read("docs/KIT-SCRIPTS.md").split("## Rules held in code, and where", 1)[1].split("\n## ", 1)[0]
        named = re.findall(r"^\| ([A-Z]\d+) \|", doc, re.M)
        self.assertTrue(named)
        self.assertEqual([i for i in named if i not in ids], [])
        first = " ".join(r.split("|")[1].lower() for r in doc.split("|---|", 1)[1].split("\n") if r.startswith("|"))
        for words in ("search", "full test suite", "breach is logged"):              # the rule's words are gone from it
            self.assertNotIn(words, first)


class N4CodeReview(unittest.TestCase):
    """I3: a shared-module or milestone step lands only with /code-review's findings on its post (inside done's report
    check: no new check, R28)."""

    @classmethod
    def setUpClass(cls):
        sys.path.insert(0, os.path.join(ROOT, "tests"))
        from test_handoff import kit
        cls.D = kit._landing_core
        cls.F = kit._form

    def missing(self, p, files):
        return [e for e in self.D.report_missing(dict({"verdict": "v", "bars": ["b"], "not_checked": ["n"]}, **p), "p",
                                                 files=files) if "code_review" in e]

    def test_I3_a_shared_module_step_needs_the_findings(self):
        self.assertTrue(self.missing({}, ["kit/hooks/guard_rules.py", "tests/test_x.py"]))
        self.assertTrue(self.missing({"review_auto": True}, ["docs/x.md"]))
        self.assertEqual(self.missing({"code_review": ["none found"]}, ["kit/kitcore/form.py"]), [])

    def test_stress_I3_a_step_off_the_shared_paths_needs_none_and_the_findings_reach_the_post(self):
        self.assertEqual(self.missing({}, ["docs/x.md", "kit/board/board.template.html", "scripts/device.py"]), [])
        self.assertEqual(self.missing({"code_review": ["  "]}, ["install.py"])[0][:30], "report: code_review missing: i")
        form = ("## lead\nl\n## verdict\nv\n## bars\n- b\n## asked\n(nothing)\n## intent\nx\n## artifacts\n- a.py\n"
                "## not_checked\n- n\n## check\nc\n## breaks\nrevert\n## handoff\nh\n## code_review\n- guard.py:12 a None case\n"
                "## body\nb\n")
        empty = tempfile.mkdtemp(prefix="s1j-no-pillars-")                    # no pillars.md: P5.2's contribution
        self.addCleanup(shutil.rmtree, empty, True)                            # is test_pillars', not this one's
        self.enterContext(mock.patch.object(self.F, "_memory_dir", return_value=empty))
        f, err = self.F.read_form(form)
        self.assertEqual(err, [])
        self.assertEqual(f["code_review"], ["guard.py:12 a None case"])
        self.assertIn("### Code review", f["body"])
        after = form.replace("## code_review\n- guard.py:12 a None case\n", "") + "\n## code_review\n- none found\n"
        f, err = self.F.read_form(after)                                       # written after the body: still the field
        self.assertEqual((err, f["code_review"]), ([], ["none found"]))
        self.assertNotIn("## code_review", f["body"])
