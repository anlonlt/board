"""SW1: a switch reaches every text, hook and default that states or feeds it, and a config mode is proved reachable.

The task (post `sw1-switched-behaviours-reach-every-text-hoo`): "Fix five places where a switch changed one function and
left the rest stating or feeding the old behaviour, and add the check that stops it coming back." Each test is named for
its intent case (I1..I9 on the post) and each case has a stress variant. Nothing here writes the real board or the real
memory: every write goes to a throwaway folder or a mock.

    python3 -m unittest tests.test_sw1_switches -v
"""
import glob
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
import kit  # noqa: E402
import task_sync as ktt  # noqa: E402


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(ROOT, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


led = load("sw1_ledger", "kit/ledger.py")


def landing_mod():
    """P3.1a: the landing is kitcore.landing; kit/landing.py only forwards to it."""
    from kitcore import landing
    return landing


def read(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        return fh.read()


def cfg(**k):
    return {"kit": k}


def tmpdir(test):
    d = tempfile.mkdtemp(prefix="sw1-")
    test.addCleanup(shutil.rmtree, d, True)
    return d


STEP = {"title": "t", "train": "tr", "part": "P1", "status": "complete", "column": "info", "proof": {"branch": "p1", "sha": "abc"}}


# ------------------------------------------------------------------ I1: no land hidden in the task hook (P2.5)
class I1TaskHookLands(unittest.TestCase):
    """SW1 started the land from the hook (`step complete --land-bg`) and relayed its end; P2.5 removed it: a task
    completed in the list runs nothing, and the orchestrator's own `kit.py step complete` lands, inline."""

    def test_I1_a_completed_task_runs_nothing_and_names_step_complete(self):
        calls = []
        with mock.patch.object(ktt, "kit", lambda r, args, raw=False, timeout=15: calls.append(list(args)) or {"ok": True}):
            msg = ktt.on_update(tmpdir(self), {"tasks": {"7": "s1"}}, {"taskId": "7", "status": "completed"})
        self.assertEqual(calls, [])
        self.assertIn("kit.py step complete s1", msg)
        self.assertFalse(hasattr(ktt, "land_relay") or hasattr(kit, "land_in_background"))

    def test_stress_I1_step_complete_lands_inline_and_has_no_background_switch(self):
        landed = []
        with mock.patch.object(kit._board_facts, "step_gate", return_value=""), \
                mock.patch.object(kit._steps, "_all_posts", return_value={"s1": dict(STEP)}), \
                mock.patch.object(kit._steps, "_board_write", return_value=True), \
                mock.patch.object(kit._common, "git", return_value=mock.Mock(stdout="")), \
                mock.patch.object(kit._posts, "_kit_config", return_value=cfg(trunk_push=True, review={"auto": "milestone", "train_every": 0})), \
                mock.patch.object(kit._board_facts, "_landing", side_effect=lambda *a: landed.append(a) or (0, "land s1: on main")):
            out = kit._board_facts.step_complete("s1")
        self.assertEqual((landed, out.get("landed"), out.get("landing")), ([("land", "s1")], "land s1: on main", None))
        with self.assertRaises(TypeError):
            kit._board_facts.step_complete("s1", land_bg=True)


# ------------------------------------------------------------------ I2: each text says the real hold
class I2RealHold(unittest.TestCase):
    def end_session(self, steps):
        es = load("sw1_end_session", "kit/end_session.py")
        root = tmpdir(self)
        os.makedirs(os.path.join(root, ".kit"))
        for f in ("kit.py", "landing.py"):
            open(os.path.join(root, ".kit", f), "w").close()
        es.ROOT = root
        with mock.patch.object(es.subprocess, "run", return_value=mock.Mock(stdout=json.dumps({"steps": steps}))):
            return es.waits_for_review("p1")

    def test_I2_a_branch_held_because_its_step_is_not_complete_says_so(self):
        held = self.end_session([{"post": "s1", "held": True, "why": "it is not complete yet (status in progress)"}])
        self.assertEqual(held, ("s1", "it is not complete yet (status in progress)"))
        src = read(os.path.join(ROOT, "kit", "end_session.py"))
        self.assertNotIn("waits for the review of", src)
        self.assertIn("is held: %s", src)
        # land_lines: a complete step with no review needed is complete, not "reviewed"
        p = dict(STEP)
        with mock.patch.object(kit._launch, "landing_steps", return_value=[{"post": "s1", "part": "P1", "branch": "p1", "found": False,
                                                                    "landed": "", "held": False, "ready": True, "why": ""}]), \
                mock.patch.object(kit._posts, "_kit_config", return_value=cfg(trunk_push=True, review={"auto": "milestone"})):
            line = kit._board_facts.land_lines({"s1": p})[0]
        self.assertIn("complete (not a milestone step: no review of its own)", line)
        self.assertNotIn("reviewed", line)

    def test_stress_I2_every_hold_text_matches_its_state(self):
        self.assertIsNone(self.end_session([{"post": "s1", "held": False, "why": ""}]))
        held = self.end_session([{"post": "s2", "held": True, "why": "its review has not said `continue` (it said redirect)"}])
        self.assertEqual(held[1], "its review has not said `continue` (it said redirect)")
        with mock.patch.object(kit._posts, "_kit_config", return_value=cfg(review={"auto": "milestone"})):
            self.assertEqual(kit._board_facts.ready_label(dict(STEP, review="continue")), "reviewed (continue)")
            self.assertEqual(kit._board_facts.ready_label(dict(STEP, review_auto=True)), "complete")
        with mock.patch.object(kit._posts, "_kit_config", return_value=cfg(review={"auto": "off"})):
            self.assertEqual(kit._board_facts.ready_label(dict(STEP)), "complete (reviews are off)")
        # the guard no longer refuses a way round a hook that refuses nothing, and says nothing about it
        kg = load("sw1_kg", "kit/hooks/guard.py")
        for c in ("git push --no-verify origin main", "git config core.hooksPath /dev/null"):
            self.assertIsNone(kg.verdict(c.split()), c)
        la = landing_mod()
        self.assertEqual(la.pre_push(["refs/heads/main abc refs/heads/main def"]), (0, ""))
        for rel in ("kit/hooks/guard_rules.py", "kit/landing.py", "kit/kitcore/landing.py", "kit/kitcore/_save.py"):
            self.assertNotIn("keeps unreviewed work off the trunk", read(os.path.join(ROOT, rel)), rel)
        self.assertIn("refuses nothing since 854a059d", la.__doc__)
        self.assertNotIn("it lands after its review)", kit.source_text())


# ------------------------------------------------------------------ I3: one review default, in one place
REVIEW_READ = re.compile(r"""\.get\(\s*["']auto["']\s*,\s*["'](all|milestone|off)["']""")


class I3OneDefault(unittest.TestCase):
    def test_I3_a_config_without_auto_gets_the_one_default(self):
        with mock.patch.object(kit._posts, "_kit_config", return_value=cfg(review={"train_every": 4})):
            self.assertEqual(kit._launch.review_mode(), "milestone")
            self.assertFalse(kit._launch._step_needs_review(dict(STEP)))
            self.assertTrue(kit._launch._step_needs_review(dict(STEP, review_auto=True)))
        ins = read(os.path.join(ROOT, "install.py"))
        self.assertIn('"review": {"auto": _review_auto_default()', ins)
        self.assertEqual(kit._launch.REVIEW_AUTO_DEFAULT, "milestone")

    def test_I3_install_update_adds_a_missing_auto_key(self):
        t = os.path.join(tmpdir(self), "proj")
        os.makedirs(t)
        subprocess.run(["git", "init", "-q", t], check=True)
        env = dict(os.environ, KIT_NO_FUNNEL="1")
        run = lambda *a: subprocess.run([sys.executable, "-I", os.path.join(ROOT, "install.py"), t, "--no-cmd", *a],  # noqa: E731
                                        capture_output=True, text=True, env=env, timeout=600, stdin=subprocess.DEVNULL)
        r = run("--quick", "--project", "Proj", "--runtime", "agy")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        p = os.path.join(t, ".kit", "config.json")
        c = json.loads(read(p))
        self.assertEqual(c["kit"]["review"]["auto"], kit._launch.REVIEW_AUTO_DEFAULT)
        self.assertNotIn("auto_consultant", c["kit"]["autonomy"])       # item 4: keys read by nothing are not written
        self.assertNotIn("park_tangents", c["kit"]["autonomy"])
        c["kit"]["review"] = {"train_every": 3, "since": "2026-01-01"}
        c["kit"]["autonomy"].update(auto_consultant=True, park_tangents=False)
        with open(p, "w") as fh:
            json.dump(c, fh)
        r = run("--update")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        k = json.loads(read(p))["kit"]
        self.assertEqual(k["review"], {"train_every": 3, "since": "2026-01-01", "auto": "milestone"}, "added, the rest kept")
        self.assertEqual(sorted(k["autonomy"]), ["auto_defaults", "carry_on", "level"])
        self.assertIn("REMOVED kit.autonomy.auto_consultant", r.stdout)

    def test_stress_I3_no_code_writes_a_key_nothing_reads(self):
        # item 4 (the owner's question, default "remove"): auto_consultant and park_tangents are gone from every writer
        for rel in ("install.py", "scripts/step0_scan.py", ".kit/step0_scan.py", ".kit/config.json", "config/example.json"):
            path = os.path.join(ROOT, rel)
            if os.path.isfile(path):
                text = read(path)
                for key in ("auto_consultant", "park_tangents"):
                    self.assertFalse(re.search(r'"%s"\s*:' % key, text), "%s writes %s" % (rel, key))
        ins = load("sw1_install_keys", "install.py")
        self.assertEqual(set(ins.DEFAULT_KIT["autonomy"]), {"level", "auto_defaults", "carry_on"})
        for gone in ("park new feature tangents", "state/<new-workstream>", "auto-spawn the Consultant", "Auto-spawn Consultant",
                     "Auto-Consultant"):
            for rel in ("install.py", "scripts/step0_scan.py"):
                self.assertNotIn(gone, read(os.path.join(ROOT, rel)), "%s still says %r" % (rel, gone))

    def test_stress_I3_no_review_read_names_a_default_of_its_own(self):
        hits = []
        for f in ["scripts/kit.py", "install.py", "kit/landing.py", "kit/kitcore/landing.py", "kit/kitcore/_save.py", "kit/end_session.py"] + sorted(glob.glob(os.path.join(ROOT, "kit", "hooks", "*.py"))):
            path = f if os.path.isabs(f) else os.path.join(ROOT, f)
            for n, line in enumerate(open(path, encoding="utf-8"), 1):
                if REVIEW_READ.search(line):
                    hits.append("%s:%d" % (os.path.relpath(path, ROOT), n))
        self.assertEqual(hits, [], "a review mode read with its own default: use kit.review_mode()")
        with mock.patch.object(kit._posts, "_kit_config", return_value=cfg(review={"auto": "Bogus"})):
            self.assertEqual(kit._launch.review_mode(), "milestone", "an unknown mode is the default, never 'all'")
        with mock.patch.object(kit._posts, "_kit_config", return_value=cfg(review={"auto": " OFF "})):
            self.assertEqual(kit._launch.review_mode(), "off")


# ------------------------------------------------------------------ I4: a step can be made a milestone
class I4Milestone(unittest.TestCase):
    def test_I4_step_new_milestone_marks_the_post_and_the_hook_passes_it(self):
        written = []
        with mock.patch.object(kit._steps, "_all_posts", return_value={"x": {"title": "x"}}), \
                mock.patch.object(kit._steps, "_board_write", side_effect=lambda *a, **k: written.append(a) or True), \
                mock.patch.object(kit._steps, "_step_board", return_value=(None, None)):
            try:
                kit._step_new.step_new("tr", "M1", "a milestone", task="do it", milestone=True, keep_train="a test train")
            except Exception:  # noqa: BLE001 (what follows the write needs a board; the write is what is tested)
                pass
        sets = [a for a in written if a[0] == "set" and a[1] == "posts"]
        self.assertTrue(sets, written)
        self.assertIs(sets[0][3].get("review_auto"), True)
        calls = []
        with mock.patch.object(ktt, "kit", lambda r, args, raw=False, timeout=60: calls.append(args) or {"error": "stop"}):
            ktt.on_create(tmpdir(self), {"tasks": {}}, {"subject": "M1 x", "metadata": {"train": "tr", "part": "M1", "review": True}},
                          {"task": {"id": "1"}})
        self.assertIn("--milestone", calls[0])
        with mock.patch.object(kit._posts, "_kit_config", return_value=cfg(review={"auto": "milestone"})):
            self.assertTrue(kit._launch._step_needs_review(sets[0][3]))

    def test_stress_I4_an_existing_step_is_made_a_milestone_once(self):
        written = []
        posts = {"m1-old": {"title": "old", "train": "tr", "part": "M1", "created_at": "2026-01-01"}}
        with mock.patch.object(kit._steps, "_all_posts", return_value=posts), \
                mock.patch.object(kit._steps, "_board_write", side_effect=lambda *a, **k: written.append(a) or True), \
                mock.patch.object(kit._steps, "_step_board", return_value=(None, None)):
            res = kit._step_new.step_new("tr", "m1", "again", milestone=True)
            self.assertTrue(res.get("adopted"))
            self.assertEqual(written, [("update", "posts", "m1-old", {"review_auto": True})])
            posts["m1-old"]["review_auto"] = True
            kit._step_new.step_new("tr", "m1", "again", milestone=True)
            self.assertEqual(len(written), 1, "already one: nothing written")
            kit._step_new.step_new("tr", "m1", "again")
            self.assertEqual(len(written), 1, "without --milestone an adopted step is left as it is")


# ------------------------------------------------------------------ I5: every config mode reaches its branch
def _probe_review(mode):
    """(needs review for a plain step, for a milestone step, for a step with review: false, review started at complete)"""
    c = cfg(trunk_push=True, review={"auto": mode, "train_every": 0})
    reviews = []
    with mock.patch.object(kit._posts, "_kit_config", return_value=c):
        flags = tuple(kit._launch._step_needs_review(p) for p in (dict(STEP), dict(STEP, review_auto=True), dict(STEP, review_auto=False)))
        with mock.patch.object(kit._board_facts, "step_gate", return_value=""), \
                mock.patch.object(kit._steps, "_all_posts", return_value={"s1": dict(STEP, review_auto=True)}), \
                mock.patch.object(kit._steps, "_board_write", return_value=True), \
                mock.patch.object(kit._common, "git", return_value=mock.Mock(stdout="")), \
                mock.patch.object(kit._board_facts, "_landing", return_value=(0, "")), \
                mock.patch.object(kit._goal_audit, "review", side_effect=lambda *a, **k: reviews.append(a) or (0, "review started")):
            kit._board_facts.step_complete("s1")
    return flags + (bool(reviews),)


def _probe_land(mode):
    """(lands after review, an incomplete step with a proof is held)"""
    c = cfg(trunk_push=True, land=mode, review={"auto": "milestone"})
    p = dict(STEP, status="in progress")
    with mock.patch.object(kit._posts, "_kit_config", return_value=c), mock.patch.object(kit._goal_audit, "real_run_pending", return_value=False):
        s = kit._launch.landing_steps({"s1": p}, git=False)
    return (_lands(c), s[0]["held"])


def _lands(c):
    with mock.patch.object(kit._posts, "_kit_config", return_value=c):
        return kit._launch.lands_after_review()


def _probe_wip(mode):
    """What landing.save does in a fresh clone with an origin: off / kept here / pushed."""
    d = tempfile.mkdtemp(prefix="sw1-wip-")
    try:
        bare, work = os.path.join(d, "o.git"), os.path.join(d, "w")
        g = lambda *a, cwd=work: subprocess.run(["git", "-C", cwd] + list(a), capture_output=True, text=True)  # noqa: E731
        subprocess.run(["git", "init", "-q", "--bare", bare], check=True)
        subprocess.run(["git", "init", "-q", "-b", "feat", work], check=True)
        g("config", "user.email", "t@t"), g("config", "user.name", "t")
        os.makedirs(os.path.join(work, ".kit"))
        json.dump({"kit": {"wip": mode, "main_branch": "main"}}, open(os.path.join(work, ".kit", "config.json"), "w"))
        open(os.path.join(work, "a.txt"), "w").write("a\n")
        g("add", "."), g("commit", "-qm", "a"), g("remote", "add", "origin", bare)
        open(os.path.join(work, "a.txt"), "w").write("changed\n")
        la = landing_mod()
        with mock.patch.object(la, "ROOT", work), mock.patch.dict(os.environ, {"KIT_POST": "", "KIT_NO_REDO": "1"}):
            rc, txt = la.save()
        pushed = bool(g("ls-remote", "--heads", bare, "refs/heads/wip/feat", cwd=work).stdout.strip())
        local = bool(g("rev-parse", "-q", "--verify", "refs/wip/feat").stdout.strip())
        return ("off" if "kit.wip is off" in txt else "pushed" if pushed else "kept here" if local else "?" + txt)
    finally:
        shutil.rmtree(d, True)


# what each mode must select: a probe per mode of every key in kit.CONFIG_MODES
EXPECT = {
    "review.auto": {"all": (True, True, False, True), "milestone": (False, True, False, True), "off": (False, False, False, False)},
    "land": {"after_review": (True, True), "at_done": (False, False)},
    "wip": {"auto": "pushed", "push": "pushed", "local": "kept here", "off": "off"},
}
PROBES = {"review.auto": _probe_review, "land": _probe_land, "wip": _probe_wip}


def unprobed(modes, expect=EXPECT, probes=PROBES):
    """The (key, mode) pairs of a registry that no probe reaches."""
    return [(k, m) for k, ms in modes.items() for m in ms if k not in probes or m not in expect.get(k, {})]


class I5EveryMode(unittest.TestCase):
    def test_I5_every_mode_of_every_switch_reaches_its_branch(self):
        self.assertEqual(unprobed(kit._launch.CONFIG_MODES), [])
        got = {k: {m: PROBES[k](m) for m in ms} for k, ms in kit._launch.CONFIG_MODES.items()}
        self.assertEqual(got, EXPECT)

    def test_stress_I5_a_mode_without_a_probe_fails_and_modes_differ(self):
        grown = dict(kit._launch.CONFIG_MODES, **{"review.auto": kit._launch.CONFIG_MODES["review.auto"] + ("weekly",), "new.key": ("a",)})
        self.assertEqual(unprobed(grown), [("review.auto", "weekly"), ("new.key", "a")])
        # each review mode selects a branch of its own (no two modes act the same)
        rv = [EXPECT["review.auto"][m] for m in kit._launch.REVIEW_MODES]
        self.assertEqual(len(set(rv)), len(rv))
        # the milestone default really is reached by a config that names no mode
        with mock.patch.object(kit._posts, "_kit_config", return_value=cfg(trunk_push=True)):
            self.assertEqual(tuple(kit._launch._step_needs_review(p) for p in (dict(STEP), dict(STEP, review_auto=True))), (False, True))
        # every value install writes is a mode the code knows
        ins = load("sw1_install", "install.py")
        self.assertIn(ins.DEFAULT_KIT["review"]["auto"], kit._launch.CONFIG_MODES["review.auto"])


# ------------------------------------------------------------------ I6: no text names a command the parser lacks
import argparse  # noqa: E402

TEXT_GLOBS = ("kit/**/*.md", "kit/**/*.py", "kit/**/*.json", "install.py", "README.md", "AGENTS.md", "scripts/kit.py",
              "scripts/step0_scan.py", "docs/KIT-SCRIPTS.md")
from kitcore import reach as _reach  # noqa: E402  (P3.1e: SW2 restored in kitcore/reach.py)
WORDS = _reach.REACH_WORDS


def parser_commands():
    """{subcommand: [its actions] or None}, read from kit.py's own parser."""
    cap = {}

    def grab(self, args=None, namespace=None):
        for a in self._actions:
            if isinstance(a, argparse._SubParsersAction):
                for n, p in a.choices.items():
                    ch = None
                    for b in p._actions:
                        if b.dest == "action" and b.choices:
                            ch = list(b.choices)
                        if isinstance(b, argparse._SubParsersAction):
                            ch = list(b.choices)
                    cap[n] = ch
        raise SystemExit(0)

    with mock.patch.object(argparse.ArgumentParser, "parse_args", grab):
        try:
            kit.main(["commands"])
        except SystemExit:
            pass
    # kit.py hands some commands on before its parser (`usage` to usage.py, CN1's `batch` to canary.py): the same
    # source reader done uses (parser_commands_src) counts each `argv[0] == "x"` as a command
    for k, v in kit._form.parser_commands_src(kit.source_text()).items():
        cap.setdefault(k, v)
    return cap


def missing_commands(text, cap):
    """SW2: the scan lives in kitcore/reach.py (done runs it on a step's diff, P3.1e); the test reads every text with it."""
    scan = getattr(_reach, "named_missing_commands", None)
    assert scan, "kitcore.reach has no named_missing_commands (SW2)"
    return [hit for _, hit in scan(text, cap)]


class I6NamedCommands(unittest.TestCase):
    def test_I6_guides_hooks_and_messages_name_only_commands_kit_has(self):
        cap = parser_commands()
        self.assertIn("post", cap["artifact"])
        bad = []
        for pat in TEXT_GLOBS:
            for f in sorted(glob.glob(os.path.join(ROOT, pat), recursive=True)):
                if "/vendor/" in f or os.path.basename(f).startswith("test_"):
                    continue
                text = read(f)
                if f.endswith("KIT-SCRIPTS.md"):
                    text = text.split("\n", 3)[2]              # the record keeps its history; its head says today's commands
                for hit in missing_commands(text, cap):
                    bad.append("%s: %s" % (os.path.relpath(f, ROOT), hit))
        self.assertEqual(bad, [])

    def test_stress_I6_the_scan_catches_the_removed_commands(self):
        cap = parser_commands()
        # the real files that named them before (the orchestrator guard's docstring, the sync's comment, README)
        for rel in ("kit/hooks/guard_rules.py", "kit/claude/kit_artifact_sync.py", "README.md"):
            self.assertEqual(missing_commands(read(os.path.join(ROOT, rel)), cap), [], rel)
        for t in ("then `python3 -I .kit/kit.py artifact push` and its batch", "after `kit.py artifact pull` / `load`",
                  "`kit.py artifact status` says what is unsent", "run `python3 -I .kit/kit.py sync-now`"):
            self.assertTrue(missing_commands(t, cap), t)
        for t in ("`kit.py artifact post <id>`", "`python3 -I .kit/kit.py usage audit --since x`", "the kit.py the clone has",
                  "`kit.py step complete`", "`kit.py redo show`"):
            self.assertEqual(missing_commands(t, cap), [], t)


# ------------------------------------------------------------------ I8: one spelling per theme
class I8Themes(unittest.TestCase):
    def test_I8_spellings_of_one_theme_count_as_one_kind(self):
        for a, b in (("Stale-board-copies", "stale board copy"), ("platform leaks", "platform leak"),
                     ("conflict_with_the_trunk", "conflict with the trunk")):
            self.assertEqual(led.kind_key(a), led.kind_key(b), (a, b))
        self.assertEqual(kit._posts.theme_norm("Stale-board-copies"), led.kind_key("stale board copy"))
        src = read(os.path.join(ROOT, "kit", "ledger.py"))
        self.assertNotIn('--train <train>`', src, "D6: a kind goes back to a step: --post")
        self.assertIn('ledger design \\"%s\\" --post <step>', src)

    def test_stress_I8_a_fix_recorded_under_two_spellings_is_one_theme(self):
        d = tmpdir(self)
        m = os.path.join(d, ".board", "memory")
        os.makedirs(m)
        led.record_fix(m, "Stale-board-copies", "one", "s1")
        led.record_fix(m, "stale board copy", "two", "s2")
        led.record_fix(m, "stale_board_copie.", "three", "s3")
        kinds = led.fix_kinds(m, kit_root=d, steps={}, root=d)
        self.assertEqual([(k["kind"], k["count"]) for k in kinds], [("stale board copy", 3)])
        self.assertTrue(kinds[0]["raised"])
        first, _ = led.alarm_lines(m, kit_root=d, steps={}, root=d)
        said = " ".join(first)
        self.assertIn("stale board copy", said)
        self.assertIn('--post <step>', said)
        self.assertNotIn("--train", said)


# ------------------------------------------------------------------ I9 [goal]: this repo's own config, texts and board
class I9Goal(unittest.TestCase):
    def test_I9_the_real_config_texts_and_board_say_the_real_state(self):
        real = json.loads(read(os.path.join(ROOT, ".kit", "config.json")))
        named = ((real.get("kit") or {}).get("review") or {}).get("auto")
        with mock.patch.object(kit._posts, "_kit_config", return_value=real):
            self.assertEqual(kit._launch.review_mode(), named or kit._launch.REVIEW_AUTO_DEFAULT)
        self.assertIn(kit._launch.review_mode(real), kit._launch.REVIEW_MODES)
        # the real guide names the default the code has
        self.assertIn('kit.review.auto: "%s"' % kit._launch.REVIEW_AUTO_DEFAULT, read(os.path.join(ROOT, "kit", "templates", "orchestrator.md")))
        # the real board's steps that may land: none is called reviewed unless a review said continue
        posts = {}
        for f in glob.glob(os.path.join(ROOT, ".kit", "run", "artifact", "base", "posts", "*.json")):
            d = json.loads(read(f))
            posts[os.path.basename(f)[:-5]] = d.get("data", d)
        with mock.patch.object(kit._posts, "_kit_config", return_value=real):
            for pid, p in posts.items():
                if isinstance(p, dict) and not pid.startswith("_"):
                    lab = kit._board_facts.ready_label(p)
                    self.assertEqual(lab.startswith("reviewed"), str(p.get("review") or "").lower() == "continue", pid)

    def test_stress_I9_the_installed_copies_carry_the_change(self):
        # this repo's own config holds no key that nothing reads, and its review mode is one the code knows
        real = json.loads(read(os.path.join(ROOT, ".kit", "config.json")))["kit"]
        self.assertFalse({"auto_consultant", "park_tangents"} & set(real.get("autonomy") or {}), real.get("autonomy"))
        self.assertIn(kit._launch.review_mode({"kit": real}), kit._launch.CONFIG_MODES["review.auto"])
        # the kit's own repo runs its installed copies (.kit/): a fix only in the source would sleep here
        for src, inst in (("scripts/kit.py", ".kit/kit.py"), ("kit/landing.py", ".kit/landing.py"), ("kit/kitcore/landing.py", ".kit/kitcore/landing.py"),
                          ("kit/kitcore/_save.py", ".kit/kitcore/_save.py"), ("kit/ledger.py", ".kit/ledger.py"),
                          ("kit/end_session.py", ".kit/end_session.py"), ("kit/hooks/task_sync.py", ".kit/hooks/task_sync.py"),
                          ("kit/hooks/guard.py", ".kit/hooks/guard.py"), ("kit/hooks/guard_rules.py", ".kit/hooks/guard_rules.py")):
            a, b = os.path.join(ROOT, src), os.path.join(ROOT, inst)
            if os.path.isfile(b):
                self.assertEqual(read(a), read(b), "%s differs from %s" % (inst, src))


if __name__ == "__main__":
    unittest.main()
