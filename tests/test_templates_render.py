"""P3.5: render every template in kit/templates/ for every platform and verify invariants.

Replaces the per-guide prose meta-tests (§ 5.3) with one structural render test:
  - Exactly 9 templates in kit/templates/ (4 roles + 5 shared docs), 0 legacy *.template.md, no kit/skills/story/.
  - Every template renders cleanly for every canonical platform and alias with no unrendered {{...}} or leaked <!-- if/else/end -->.
  - Every `kit.py <cmd>` (and sub-action where defined) named in any rendered template is a real command in scripts/kit.py.
  - Every rendered orchestrator guide has valid <!-- start: --> and <!-- case: --> blocks, no `same` start, and valid `kit.py guide <case>` targets.
  - Every `BOARD.md § <section>` referenced in rendered part.md exists in rendered BOARD.md.
  - Unit tests for install.render_caps() (nesting, else, !=, |, &&, !flag, and syntax error guards).
"""
import atexit
import copy
import glob
import importlib.util
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Keep install.py's machine-token helper isolated from ~/.config and clean it at exit (CL52)
_xdg = tempfile.mkdtemp(prefix="kit-xdg-tpl-")
os.environ["XDG_CONFIG_HOME"] = _xdg
atexit.register(shutil.rmtree, _xdg, True)

_saved_path = list(sys.path)
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "kit"))
import install  # noqa: E402
from kitcore import platform as kit_platform  # noqa: E402
sys.path[:] = _saved_path

_kspec = importlib.util.spec_from_file_location("kit_tpl_test", str(ROOT / "scripts" / "kit.py"))
kit = importlib.util.module_from_spec(_kspec)
_kspec.loader.exec_module(kit)

EXPECTED_TEMPLATES = (
    "AGENTS.md",
    "BOARD.md",
    "ORCHESTRATOR.md",
    "clerk.md",
    "consultant.md",
    "orchestrator.md",
    "part.md",
    "runner.md",
    "takeover.md",
)

ALL_PLATFORMS = tuple(kit_platform.PLATFORMS) + ("agy_web", "default")
KIT_CMD_RX = re.compile(r"(?:^|[\s`\"'(\[])(?:\.kit/|scripts/)?kit\.py\s+([a-z][a-z0-9_-]*)(?:\s+([a-z][a-z0-9_-]*))?", re.M)
CAP_LEAK_RX = re.compile(r"<!--\s*(?:if\s+|else\s*-->|end\s*-->)")


def sample_config(runtime="local"):
    c = {
        "project": "Demo",
        "language": {"talk": "English"},
        "board_url": "https://claude.ai/artifact/DEMO" if runtime == "claude" else "http://127.0.0.1:8765",
        "mirror": {"branch": "board-mirror", "path": "../demo-board-mirror"},
        "fields": {},
        "kit": copy.deepcopy(install.DEFAULT_KIT),
    }
    c["kit"]["main_branch"] = "main"
    c["kit"]["runtime"] = runtime
    c["kit"]["github"] = "owner/demo"
    return c


class TemplateInventoryTest(unittest.TestCase):
    def test_exactly_nine_templates_and_no_legacy_copies(self):
        got = tuple(sorted(p.name for p in (ROOT / "kit" / "templates").glob("*.md")))
        self.assertEqual(got, EXPECTED_TEMPLATES)
        legacy = sorted(glob.glob(str(ROOT / "kit" / "**" / "*.template.md"), recursive=True))
        self.assertEqual(legacy, [], "legacy *.template.md files remain: %r" % legacy)
        self.assertFalse((ROOT / "kit" / "skills" / "story").exists(), "kit/skills/story/ should be deleted")


class RenderCapsUnitTest(unittest.TestCase):
    def test_nested_else_or_not_and_inline_blocks(self):
        tpl = (
            "head\n"
            "<!-- if board_io=artifact_mcp -->\n"
            "WEB\n"
            "<!-- else -->\n"
            "<!-- if launcher=claude_bg|invoke_subagent && hooks -->\n"
            "LOCAL-HOOKS<!-- if launcher=invoke_subagent -->-AGY<!-- end -->\n"
            "<!-- else -->\n"
            "SIMPLE<!-- if !hooks -->-NOHOOKS<!-- end -->\n"
            "<!-- end -->\n"
            "<!-- end -->\n"
            "<!-- if board_io!=artifact_mcp -->\n"
            "NON-WEB\n"
            "<!-- end -->\n"
        )
        self.assertEqual(install.render_caps(tpl, "web"), "head\nWEB\n")
        self.assertEqual(install.render_caps(tpl, "agy"), "head\nLOCAL-HOOKS-AGY\nNON-WEB\n")
        self.assertEqual(install.render_caps(tpl, "cli"), "head\nLOCAL-HOOKS\nNON-WEB\n")
        self.assertEqual(install.render_caps(tpl, "generic"), "head\nSIMPLE-NOHOOKS\nNON-WEB\n")

    def test_malformed_blocks_fail_loudly(self):
        with self.assertRaises(SystemExit):
            install.render_caps("<!-- if hooks -->unclosed", "agy")
        with self.assertRaises(SystemExit):
            install.render_caps("stray <!-- end -->", "agy")
        with self.assertRaises(SystemExit):
            install.render_caps("stray <!-- else -->", "agy")
        with self.assertRaises(SystemExit):
            install.render_caps("<!-- if hooks -->a<!-- else -->b<!-- else -->c<!-- end -->", "agy")


class TemplatesRenderMatrixTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.kit_cmds = kit._form.parser_commands_src(kit.source_text())

    def test_all_templates_render_cleanly_for_every_platform_and_name_only_real_commands(self):
        bad_cmds = []
        for pl in ALL_PLATFORMS:
            rt = "claude" if pl == "web" else ("arena" if pl == "arena" else ("generic" if pl in ("generic", "default") else "local"))
            cfg = sample_config(rt)
            for name in EXPECTED_TEMPLATES:
                out = install.render_template(name, cfg, pl)
                self.assertTrue(out.strip(), (pl, name))
                self.assertNotRegex(out, r"\{\{[A-Z_]+\}\}", (pl, name))
                self.assertIsNone(CAP_LEAK_RX.search(out), "leaked capability directive in (%s, %s)" % (pl, name))
                for m in KIT_CMD_RX.finditer(out):
                    cmd, sub = m.group(1), m.group(2)
                    if cmd not in self.kit_cmds:
                        bad_cmds.append((pl, name, "kit.py %s" % cmd))
                        continue
                    actions = self.kit_cmds[cmd]
                    if actions and sub and sub not in actions and not sub.startswith("-"):
                        # Allow free positional arguments (e.g. `kit.py guide hand-over`, `kit.py post <id>`)
                        if cmd not in ("guide", "post", "train", "session", "diff", "done", "launch", "review",
                                       "reviewed", "land", "claim", "hold", "unreached", "form", "audit", "sub",
                                       "checkpoint", "pair", "attach", "commands", "since", "sync", "map", "redo"):
                            bad_cmds.append((pl, name, "kit.py %s %s (valid: %s)" % (cmd, sub, actions)))
        self.assertEqual(bad_cmds, [], "Templates name unknown kit.py commands:\n  " + "\n  ".join(map(str, bad_cmds)))

    def test_rendered_orchestrator_guides_have_valid_start_and_case_markers(self):
        cfg = sample_config("local")
        for pl in ("web", "cli", "agy", "arena", "generic", "cloud"):
            out = install.render_template("orchestrator.md", cfg, pl)
            start, cases = kit._guide.guide_parts(out)
            self.assertEqual(len(re.findall(r"^<!--", out, re.M)), len(start) + len(cases), pl)
            for when, body in start:
                self.assertTrue(body and {w for w in when if not w.startswith("part:")} <= {"first", "takeover", "same", "always"}, (pl, when))
                self.assertNotIn("same", when, pl)
            ids = [c for c, _, _ in cases]
            self.assertEqual(len(ids), len(set(ids)), pl)
            for c in re.findall(r"kit\.py guide ([a-z-]+)", out):
                self.assertIn(c, ids, "%s names guide case %s which is missing" % (pl, c))
            if pl in ("web", "cli", "agy"):
                for need in ("like", "words", "done", "away", "archive", "hand-over", "runners"):
                    self.assertIn(need, ids, (pl, need))
                always = "\n".join(b for w, b in start if "always" in w)
                self.assertIn("Before you answer the owner", always, pl)
                self.assertRegex(always, r"30.min", pl)

    def test_rendered_part_references_only_existing_board_sections(self):
        for pl in ("web", "cli", "agy"):
            cfg = sample_config("claude" if pl == "web" else "local")
            part_txt = install.render_template("part.md", cfg, pl)
            board_txt = install.render_template("BOARD.md", cfg, pl)
            heads = re.findall(r"(?m)^## (.+)$|^\*\*(Sections fold)", board_txt)
            have = " | ".join(a or b for a, b in heads)
            for sec in re.findall(r"BOARD\.md` \u00a7 ([A-Z][\w ]+)", part_txt):
                self.assertIn(sec.strip(), have, (pl, sec))


if __name__ == "__main__":
    unittest.main()
