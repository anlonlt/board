"""SW2: a part's change reaches the commands index, the guides, the capability matrix, the map module and the config
defaults, checked by `kit.py done` on the step's diff against the trunk (kit.check_reach), each refusal naming the file
to update. One fixture diff per rule that is refused, the same diff fixed and accepted, and the real repo's history.

Run: python3 -m unittest -v tests.test_sw2_reach
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import kit  # noqa: E402

KIT_PY = '''import argparse
COMMANDS = [
    ("x", "kit.py alpha", "the first"),
    ("x", "kit.py beta show|list", "the second"),
]
PLATFORMS = ("web", "cli")
CAPABILITY_AXES = ("host", "hooks")
PLATFORM_PROFILES = {"web": {"host": "cloud", "hooks": True}, "cli": {"host": "local", "hooks": True}}
PLATFORM_RULES = {
    "artifact_steps": {"web": True, "cli": False},
    "hook_runtime": {"web": "web", "cli": "cli"},
    "leader": {pl: PLATFORM_PROFILES[pl]["host"] == "local" for pl in PLATFORMS},
}
REVIEW_MODES = ("all", "milestone", "off")
CONFIG_MODES = {"review.auto": REVIEW_MODES}


def _kit_config():
    return {}


def review_mode():
    rv = (_kit_config().get("kit") or {}).get("review") or {}
    return rv.get("auto") or "milestone"


def main(argv=None):
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd", required=True)
    sp.add_parser("alpha")
    s = sp.add_parser("beta"); s.add_argument("action", choices=["show", "list"])
    return ap.parse_args(argv)
'''

HOOK_PY = '''RUNTIMES = ("web", "cli")
TABLE = [("Stop", "stop.py", {"web": None, "cli": None}, False, 5)]


def rows(runtime, event=None):
    return [(ev, on[runtime], f, g, sec) for ev, f, on, g, sec in TABLE if runtime in on]
'''

MATRIX = '''EXPECTED_PLATFORM_RULES = {
    "artifact_steps": {"web": True, "cli": False},
    "hook_runtime": {"web": "web", "cli": "cli"},
    "leader": {"web": False, "cli": True},
}
'''

INSTALL = '''DEFAULT_KIT = {
    "review": {"auto": "milestone", "train_every": 4},
    "main_branch": "main",
}
'''

README = '''# Fixture
Run `python3 -I .kit/kit.py alpha`, then `kit.py beta show`.
The review switch: kit.review.auto: "milestone" (the default); "off" turns reviews off.
'''

GUIDE = '''# Part guide
List them with `kit.py beta list`.
'''

MODULE = '''{"about": "the fixture's kit", "files": ["scripts/kit.py"],
 "entries": [{"ask": "the parser", "read": ["scripts/kit.py::main"]}]}
'''


def git(d, *a):
    return subprocess.run(["git", "-C", d] + list(a), capture_output=True, text=True, check=True).stdout


def reach_fn(name="check_reach"):
    """kit's function, or an assertion failure (not an error) when the work that adds it is reverted."""
    fn = getattr(kit, name, None)
    if fn is None:
        raise AssertionError("kit.py has no %s: done does not check that a change reaches what states it" % name)
    return fn


class Fixture(unittest.TestCase):
    """A repo whose trunk `main` holds the kit's files; each test edits the working tree (the step's diff)."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="sw2-reach-")
        self.addCleanup(shutil.rmtree, self.d, True)
        files = {"scripts/kit.py": KIT_PY, "kit/hook.py": HOOK_PY, "tests/test_platform_matrix.py": MATRIX,
                 "tests/test_pl1_capabilities.py": "PROFILES = {}\n", "install.py": INSTALL, "README.md": README,
                 "kit/part.template.md": GUIDE, ".board/map/modules/core.json": MODULE}
        for rel, txt in files.items():
            self.write(rel, txt)
        subprocess.run(["git", "init", "-q", "-b", "main", self.d], check=True)
        git(self.d, "add", "-A")
        git(self.d, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "trunk")
        git(self.d, "checkout", "-qb", "step")

    def write(self, rel, txt):
        p = os.path.join(self.d, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w") as fh:
            fh.write(txt)

    def edit(self, rel, old, new):
        p = os.path.join(self.d, rel)
        with open(p) as fh:
            txt = fh.read()
        self.assertIn(old, txt, rel)
        self.write(rel, txt.replace(old, new, 1))

    def commit(self, msg):
        git(self.d, "add", "-A")
        git(self.d, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", msg)

    def reach(self, post=None):
        errs, _ = reach_fn()(self.d, base="main", post=post)
        return errs

    def refused(self, errs, *words):
        hit = [e for e in errs if all(w in e for w in words)]
        self.assertTrue(hit, "no refusal naming %s in:\n%s" % (words, "\n".join(errs) or "(none)"))
        return hit


# ------------------------------------------------------------------ I1: commands reach the index and the texts
class I1Commands(Fixture):
    def test_I1_a_new_command_missing_from_the_index_is_refused_naming_commands(self):
        self.edit("scripts/kit.py", 'sp.add_parser("alpha")', 'sp.add_parser("alpha")\n    sp.add_parser("gamma")')
        self.refused(self.reach(), "kit.py gamma", "COMMANDS", "scripts/kit.py")
        self.edit("scripts/kit.py", '("x", "kit.py alpha", "the first"),', '("x", "kit.py alpha", "the first"),\n    ("x", "kit.py gamma", "the third"),')
        self.assertEqual(self.reach(), [])

    def test_I1_a_renamed_command_still_named_by_a_guide_is_refused_naming_the_guide(self):
        self.edit("scripts/kit.py", 'sp.add_parser("alpha")', 'sp.add_parser("first")')
        self.edit("scripts/kit.py", '"kit.py alpha"', '"kit.py first"')
        errs = self.reach()
        self.refused(errs, "README.md:2", "kit.py alpha", "update README.md")
        self.edit("README.md", "kit.py alpha", "kit.py first")
        self.assertEqual(self.reach(), [])

    def test_stress_I1_a_removed_action_named_by_an_untouched_template_is_refused(self):
        self.edit("scripts/kit.py", 'choices=["show", "list"]', 'choices=["show"]')
        self.refused(self.reach(), "kit/part.template.md:2", "kit.py beta list", "this step removed it")

    def test_stress_I1_a_new_action_its_row_does_not_name_is_refused(self):
        self.edit("scripts/kit.py", 'choices=["show", "list"]', 'choices=["show", "list", "drop"]')
        self.refused(self.reach(), "kit.py beta drop", "COMMANDS")
        self.edit("scripts/kit.py", '"kit.py beta show|list"', '"kit.py beta show|list|drop"')
        self.assertEqual(self.reach(), [])

    def test_stress_I1_a_text_the_step_writes_naming_a_ghost_command_is_refused_but_prose_is_not(self):
        self.write("kit/skills/new.md", "Then `kit.py ghost` and `python3 -I .kit/kit.py beta purge`.\nthe kit.py file, kit.py itself.\n")
        errs = self.reach()
        self.refused(errs, "kit/skills/new.md:1", "kit.py ghost")
        self.refused(errs, "kit/skills/new.md:1", "kit.py beta purge")
        self.assertFalse([e for e in errs if ":2 " in e], errs)

    def test_stress_I1_the_static_parser_reads_the_real_kit_py_as_argparse_does(self):
        # the trunk's copy is read from source (no import), so the reading must match the live parser
        sys.path.insert(0, os.path.join(ROOT, "tests"))
        import test_sw1_switches as sw1  # noqa: E402
        live = sw1.parser_commands()
        with open(os.path.join(ROOT, "scripts", "kit.py")) as fh:
            static = reach_fn("parser_commands_src")(fh.read())
        self.assertEqual(set(static), set(live))
        for c, acts in live.items():
            self.assertEqual(sorted(static.get(c) or []), sorted(acts or []), c)


# ------------------------------------------------------------------ I2: the capability matrix follows the platforms
class I2Platforms(Fixture):
    def test_I2_a_rule_row_changed_without_the_matrix_is_refused_naming_the_matrix(self):
        self.edit("scripts/kit.py", '"artifact_steps": {"web": True, "cli": False}', '"artifact_steps": {"web": True, "cli": True}')
        self.refused(self.reach(), "PLATFORM_RULES['artifact_steps']", "cli", "tests/test_platform_matrix.py")
        self.edit("tests/test_platform_matrix.py", '"artifact_steps": {"web": True, "cli": False}', '"artifact_steps": {"web": True, "cli": True}')
        self.assertEqual(self.reach(), [])

    def test_I2_a_profile_changed_without_its_test_is_refused(self):
        self.edit("scripts/kit.py", '"web": {"host": "cloud", "hooks": True}', '"web": {"host": "cloud", "hooks": True, "x": 1}')
        self.refused(self.reach(), "PLATFORM_PROFILES", "web", "tests/test_pl1_capabilities.py")
        self.edit("tests/test_pl1_capabilities.py", "PROFILES = {}", "PROFILES = {'web': 'x'}")
        self.assertEqual(self.reach(), [])

    def test_stress_I2_a_row_computed_from_a_profile_changes_with_no_line_of_the_table_touched(self):
        self.edit("scripts/kit.py", '"web": {"host": "cloud"', '"web": {"host": "local"')
        self.edit("tests/test_pl1_capabilities.py", "PROFILES = {}", "PROFILES = {'web': 'local'}")
        self.refused(self.reach(), "PLATFORM_RULES['leader']", "web", "EXPECTED_PLATFORM_RULES['leader']")

    def test_stress_I2_a_runtime_that_loses_its_hooks_while_its_profile_says_hooks_is_refused(self):
        self.edit("kit/hook.py", '{"web": None, "cli": None}', '{"web": None}')
        self.refused(self.reach(), "runtime cli", "PLATFORM_PROFILES['cli']['hooks']", "scripts/kit.py")
        self.edit("scripts/kit.py", '"cli": {"host": "local", "hooks": True}', '"cli": {"host": "local", "hooks": False}')
        self.edit("tests/test_pl1_capabilities.py", "PROFILES = {}", "PROFILES = {'cli': False}")
        self.assertEqual(self.reach(), [])


# ------------------------------------------------------------------ I3: a new public function reaches its map module
class I3Map(Fixture):
    def test_I3_a_new_public_function_anchored_nowhere_is_refused_naming_the_module(self):
        self.edit("scripts/kit.py", "def main(", "def helper_new():\n    return 1\n\n\ndef main(")
        self.refused(self.reach(), "helper_new()", ".board/map/modules/core.json")
        self.edit(".board/map/modules/core.json", '"scripts/kit.py::main"', '"scripts/kit.py::main", "scripts/kit.py::helper_new"')
        self.assertEqual(self.reach(), [])

    def test_I3_map_none_with_its_why_in_a_commit_message_is_accepted(self):
        self.edit("scripts/kit.py", "def main(", "def helper_new():\n    return 1\n\n\ndef main(")
        self.commit("SW2 fixture: a helper\n\nmap: none: a one-off the parser alone calls")
        self.assertEqual(self.reach(), [])

    def test_stress_I3_private_helpers_pass_a_class_and_a_bare_map_none_do_not(self):
        self.edit("scripts/kit.py", "def main(", "def _private():\n    return 1\n\n\nclass Shape:\n    pass\n\n\ndef main(")
        errs = self.reach(post={"body": "map: none:"})            # no why: not a record
        self.refused(errs, "Shape()", "core.json")
        self.assertFalse([e for e in errs if "_private" in e], errs)
        self.assertEqual(self.reach(post={"handoff": "map: none: Shape is a fixture type"}), [])


# ------------------------------------------------------------------ I4: a config key has one default, guides follow it
class I4Config(Fixture):
    def test_I4_a_new_key_with_no_default_in_install_is_refused_naming_install(self):
        self.edit("scripts/kit.py", "def main(", 'def fresh():\n    k = _kit_config().get("kit") or {}\n    return k.get("fresh_key", 7)\n\n\ndef main(')
        self.edit(".board/map/modules/core.json", '"scripts/kit.py::main"', '"scripts/kit.py::main", "scripts/kit.py::fresh"')
        self.refused(self.reach(), "kit.fresh_key", "install.py DEFAULT_KIT")
        self.edit("install.py", '"main_branch": "main",', '"main_branch": "main",\n    "fresh_key": 7,')
        self.assertEqual(self.reach(), [])

    def test_I4_a_changed_default_still_named_by_a_guide_and_by_a_second_default_is_refused(self):
        self.edit("install.py", '"auto": "milestone"', '"auto": "all"')
        errs = self.reach()
        self.refused(errs, "README.md:3", "kit.review.auto", "milestone", "update README.md")
        self.refused(errs, "scripts/kit.py:", "second default", "kit.review.auto")
        self.edit("README.md", 'kit.review.auto: "milestone"', 'kit.review.auto: "all"')
        self.edit("scripts/kit.py", 'rv.get("auto") or "milestone"', 'rv.get("auto")')
        self.assertEqual(self.reach(), [])

    def test_stress_I4_a_removed_mode_named_by_a_guide_is_refused(self):
        self.edit("scripts/kit.py", 'REVIEW_MODES = ("all", "milestone", "off")', 'REVIEW_MODES = ("all", "milestone")')
        self.refused(self.reach(), "README.md:3", "mode `off`", "removed")

    def test_stress_I4_a_key_read_through_an_alias_with_two_defaults_is_refused(self):
        self.edit("scripts/kit.py", "def main(", 'def two():\n    c = _kit_config()\n    q = c.get("kit") or {}\n'
                  '    return q.get("depth", 3), (c.get("kit") or {}).get("depth", 5)\n\n\ndef main(')
        self.edit(".board/map/modules/core.json", '"scripts/kit.py::main"', '"scripts/kit.py::main", "scripts/kit.py::two"')
        errs = self.reach()
        self.refused(errs, "kit.depth", "install.py DEFAULT_KIT")
        self.refused(errs, "kit.depth has 2 different defaults")


# ------------------------------------------------------------------ I5: a clean diff is accepted
class I5Clean(Fixture):
    def test_I5_a_clean_diff_is_accepted(self):
        self.edit("README.md", "# Fixture", "# Fixture\nSee `kit.py beta list` and the kit.py file.")
        self.edit("scripts/kit.py", "def main(", "def _tidy():\n    return 0\n\n\ndef main(")
        self.write("tests/test_more.py", "def test_x():\n    assert `kit.py nothing`\n")
        self.assertEqual(self.reach(), [])

    def test_stress_I5_no_change_and_no_trunk_refuse_nothing(self):
        self.assertEqual(self.reach(), [])
        errs, notes = reach_fn()(self.d, base="no-such-ref")
        self.assertEqual(errs, [])


# ------------------------------------------------------------------ I7 [goal]: this repo's real history
CL91 = "0ac01d8ae7cd571c64b0006b02e41ba2b286db64"   # removed artifact push|pull|load|status while texts named them


def have(sha):
    if subprocess.run(["git", "-C", ROOT, "cat-file", "-e", sha + "^{commit}"], capture_output=True).returncode != 0:
        subprocess.run(["git", "-C", ROOT, "fetch", "-q", "--depth=2", "origin", sha], capture_output=True, timeout=300)
    return subprocess.run(["git", "-C", ROOT, "cat-file", "-e", sha + "^"], capture_output=True).returncode == 0


class I7Goal(unittest.TestCase):
    def test_I7_cl91_on_the_real_history_is_refused_naming_the_texts_it_left(self):
        if not have(CL91):
            self.fail("commit %s (CL91) is not reachable: `git fetch origin %s`" % (CL91[:8], CL91))
        errs, _ = reach_fn()(ROOT, base=CL91 + "^", head=CL91)
        named = {e.split(":")[1].strip() for e in errs if e.startswith("commands:")}
        for f in ("README.md", "kit/hooks/kit_orchestrator_guard.py", "kit/claude/orchestrator.template.md"):
            self.assertIn(f, named, "\n".join(errs))
        self.assertTrue(any("kit.py artifact push" in e and "this step removed it" in e for e in errs))
        # the repo as it is today, read here: the parser has no `artifact push` any more, and README (fixed by SW1)
        # names none of the commands the refusals list
        with open(os.path.join(ROOT, "scripts", "kit.py"), encoding="utf-8") as fh:
            cap = reach_fn("parser_commands_src")(fh.read())
        self.assertNotIn("push", cap["artifact"])
        with open(os.path.join(ROOT, "README.md"), encoding="utf-8") as fh:
            self.assertEqual(reach_fn("named_missing_commands")(fh.read(), cap), [])

    def test_stress_I7_this_branch_against_the_trunk_reaches_everything(self):
        base = reach_fn("_step_base")(ROOT)
        self.assertTrue(base, "no trunk to compare this branch with")
        errs, _ = reach_fn()(ROOT, base=base)
        self.assertEqual(errs, [])


if __name__ == "__main__":
    unittest.main()
