"""P5.1b: step 0 reads the whole project, wherever it lives.

A fixture per route (a fake connector export, a fake browser capture, an owner-dropped folder): each reaches the
readers; a source nothing could read shows as a gap in workflow.md and in step 0's question, never as an empty section.
The route comes from the tools this session recorded (`probe.record_tools`), not from a fixed list.

Run via: python3 -m unittest discover -s tests -p test_step0_sources.py
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
import zlib
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "kit"))
import kit  # noqa: F401,E402
from kitcore import _map_sources as S  # noqa: E402
from kitcore import _map_render as R  # noqa: E402
from kitcore import probe as PR  # noqa: E402
import step0_scan  # noqa: E402

SHEET = "https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUv"      # the canonical link a source keeps
SHEET_AS_WRITTEN = SHEET + "/edit#gid=0"
NOTION = "https://www.notion.so/team/Roadmap-0123456789abcdef0123456789abcdef"
PROJECT = "https://claude.ai/project/0198-abcd-ef01-2345"
DRIVE_TOOLS = ["mcp__claude_ai_Google_Drive__download_file_content", "Bash", "Read"]
CHROME_TOOLS = ["mcp__claude-in-chrome__navigate", "Bash"]


def xlsx(path, header=("Song", "Key"), rows=3, external=True):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", '<workbook><sheets><sheet name="Songs" sheetId="1"/></sheets></workbook>')
        z.writestr("xl/sharedStrings.xml", "<sst>%s</sst>" % "".join("<si><t>%s</t></si>" % h for h in header))
        cells = "".join('<c r="%s1" t="s"><v>%d</v></c>' % (chr(65 + i), i) for i in range(len(header)))
        body = '<row r="1">%s</row>' % cells + "".join('<row r="%d"><c r="A%d"><v>%d</v></c>%s</row>' % (
            i + 2, i + 2, i, '<c r="B%d"><f>[budget.xlsx]Sheet1!A1</f></c>' % (i + 2) if external and i == 0 else "")
            for i in range(rows))
        z.writestr("xl/worksheets/sheet1.xml", "<worksheet><sheetData>%s</sheetData></worksheet>" % body)


def pdf(path, text="Hello from the roadmap"):
    stream = zlib.compress(("BT /F1 12 Tf 72 712 Td (%s) Tj ET" % text).encode())
    with open(path, "wb") as fh:
        fh.write(b"%PDF-1.4\n1 0 obj << /Type /Page >> endobj\n2 0 obj << /Length " + str(len(stream)).encode() +
                 b" /Filter /FlateDecode >>\nstream\n" + stream + b"\nendstream\nendobj\n%%EOF\n")


def pptx(path, slides=("Plan for Q1", "Risks")):
    with zipfile.ZipFile(path, "w") as z:
        for i, s in enumerate(slides, 1):
            z.writestr("ppt/slides/slide%d.xml" % i, "<p:sld><a:t>%s</a:t></p:sld>" % s)


class Repo(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="p51b-")
        self.addCleanup(shutil.rmtree, self.root, True)
        self.tmp = tempfile.mkdtemp(prefix="p51b-files-")
        self.addCleanup(shutil.rmtree, self.tmp, True)
        with open(os.path.join(self.root, "README.md"), "w") as fh:
            fh.write("# Demo\nSongs live in %s.\nRoadmap: %s\nNotes: %s\n" % (SHEET_AS_WRITTEN, NOTION, PROJECT))

    def survey(self, tools=(), **kw):
        return {r["kind"]: r for r in S.survey(self.root, tools=tools, **kw)}

    # -- the routes
    def test_I1_a_connector_export_reaches_the_spreadsheet_reader(self):
        rows = self.survey(DRIVE_TOOLS)
        self.assertEqual(rows["gsheet"]["route"], "connector")
        self.assertIn("Google_Drive", rows["gsheet"]["via"])
        x = os.path.join(self.tmp, "songs.xlsx")
        xlsx(x)
        S.record(self.root, rows["gsheet"], "connector", version="2026-12-09T10:00:00Z", files=[x])
        snap = S.read_snapshot(self.root, rows["gsheet"]["sid"])
        self.assertEqual(snap["manifest"]["origin"], SHEET)
        self.assertEqual(snap["manifest"]["version"], "2026-12-09T10:00:00Z")
        sheet = snap["files"]["songs.xlsx"]["sheets"][0]
        self.assertEqual((sheet["name"], sheet["header"], sheet["rows"]), ("Songs", ["Song", "Key"], 4))
        self.assertTrue(snap["files"]["songs.xlsx"]["external_refs"])            # a formula reaching another file
        self.assertFalse([g for g in self.survey(DRIVE_TOOLS)["gsheet"]["gaps"] if "not fetched" in g])

    def test_I1_a_browser_capture_reaches_the_pdf_reader(self):
        rows = self.survey(CHROME_TOOLS)
        self.assertEqual(rows["notion"]["route"], "browser")
        p = os.path.join(self.tmp, "roadmap.pdf")
        pdf(p)
        S.record(self.root, rows["notion"], "browser", files=[p])
        self.assertIn("Hello from the roadmap", S.read_snapshot(self.root, rows["notion"]["sid"])["files"]["roadmap.pdf"]["text"])

    def test_I1_an_owner_dropped_folder_reaches_the_readers_and_a_file_none_reads_is_a_gap(self):
        drop = os.path.join(self.tmp, "drop")
        os.makedirs(drop)
        pptx(os.path.join(drop, "plan.pptx"))
        open(os.path.join(drop, "model.bin"), "wb").write(b"\0\1")
        rows = self.survey(where=[drop])
        self.assertEqual(rows["folder"]["route"], "folder")
        self.assertEqual(rows["folder"]["snapshot"]["files"]["plan.pptx"]["slides"], ["Plan for Q1", "Risks"])
        self.assertTrue([g for g in rows["folder"]["gaps"] if g.startswith("model.bin: no reader")])

    def test_I1_the_route_comes_from_the_tools_this_session_recorded(self):
        with mock.patch.dict(os.environ, {"KIT_RUN_DIR": os.path.join(self.root, ".kit", "run")}):
            PR.record_tools(self.root, DRIVE_TOOLS, platform="cli", complete=True)
            ext = S.attach(self.root, {"things": []})
        self.assertEqual({r["kind"]: r["route"] for r in ext["sources"]}["gsheet"], "connector")
        self.assertTrue([t for t in ext["things"] if t["kind"] == "source" and t["refs"]["url"] == SHEET])

    # -- the gaps
    def test_I1_a_source_nothing_reads_is_a_gap_in_workflow_md_and_the_question(self):
        ext = S.attach(self.root, {"things": []}, tools=())
        md = R.render_workflow_md("demo", ext)
        sec = md.split("## Sources", 1)[1].split("\n## ", 1)[0]
        self.assertIn(PROJECT, sec)
        self.assertIn("nothing here can read it", sec)
        q = step0_scan.build_workflow_question("demo", ext)["body"]
        self.assertIn("needs you: Claude Project %s" % PROJECT, q)

    def test_I1_a_claude_project_is_read_only_in_part_and_says_so(self):
        rows = self.survey(["mcp__claude_ai_project__read"])
        man = S.record(self.root, rows["claude-project"], "connector")
        self.assertTrue([u for u in man["unread"] if "only in part" in u["why"]])
        self.assertTrue([g for g in self.survey(["mcp__claude_ai_project__read"])["claude-project"]["gaps"] if "only in part" in g])

    def test_stress_I1_no_source_is_said_never_an_empty_section(self):
        os.remove(os.path.join(self.root, "README.md"))
        ext = S.attach(self.root, {"things": []}, tools=())
        sec = R.render_workflow_md("demo", ext).split("## Sources", 1)[1].split("\n## ", 1)[0]
        self.assertIn("No source outside the repo was found", sec)
        self.assertIn("Where else does this project live", step0_scan.build_workflow_question("demo", ext)["body"])

    def test_stress_I1_a_damaged_or_scanned_file_is_a_gap_with_its_why(self):
        rows = self.survey(DRIVE_TOOLS)
        bad = os.path.join(self.tmp, "broken.xlsx")
        open(bad, "w").write("not a zip")
        scan = os.path.join(self.tmp, "scan.pdf")
        open(scan, "wb").write(b"%PDF-1.4\n%%EOF\n")
        S.record(self.root, rows["gsheet"], "connector", files=[bad, scan])
        why = {u["what"]: u["why"] for u in S.read_snapshot(self.root, rows["gsheet"]["sid"])["unread"]}
        self.assertIn("damaged", why["broken.xlsx"])
        self.assertIn("no text layer", why["scan.pdf"])

    def test_stress_I1_other_peoples_repositories_are_references_not_sources(self):
        with open(os.path.join(self.root, "NOTES.md"), "w") as fh:
            fh.write("We use https://github.com/someone/lib and https://huggingface.co/openai/whisper-tiny.\n"
                     "Our data: https://huggingface.co/datasets/me/our-data\nTemplate: https://github.com/<owner>/<repo>\n")
        things = [{"id": "remote:origin", "kind": "git-remote", "refs": {"url": "https://github.com/me/demo"}}]
        rows, refs = S.find_all(self.root, things)
        ids = {(r["kind"], r["id"]) for r in rows}
        self.assertIn(("huggingface", "datasets/me/our-data"), ids)
        self.assertIn(("github", "me/demo"), ids)
        self.assertNotIn(("github", "someone/lib"), ids)
        self.assertEqual(refs, 2)

    # -- the whole step 0 entry
    def test_I1_step0s_workflow_scan_writes_the_sources_cross_entry(self):
        subprocess.run(["git", "init", "-q", self.root], check=True)
        r = step0_scan.scan_workflow(self.root, network=False)
        self.assertIn("## Sources", r["workflow_md"])
        self.assertIn(SHEET, r["workflow_md"])
        self.assertIn("Sources outside the repo", r["confirm_question"]["body"])

    def test_I1_the_owner_answers_where_it_lives_once(self):
        os.makedirs(os.path.join(self.root, S.SOURCES_DIR))
        with open(os.path.join(self.root, S.SOURCES_DIR, S.WHERE), "w") as fh:
            json.dump({"answers": ["https://docs.google.com/document/d/9ZyXwVuTsRqPoNmLkJiH/edit"]}, fh)
        rows = self.survey()
        self.assertEqual(rows["gdoc"]["found_in"], "the owner's answer")


@unittest.skipUnless(os.path.isdir(os.path.expanduser("~/harmonize/.git")), "Harmonize is not on this computer")
class Harmonize(unittest.TestCase):
    """real: on Harmonize, step 0 lists its Hugging Face store and GitHub as sources with a route each, every gap named."""

    def test_I1_real_harmonize_lists_its_store_and_github_with_a_route_each(self):
        from kitcore import _map_workflow as W
        root = os.path.expanduser("~/harmonize")
        ext = S.attach(root, W.scan_external(root), tools=())
        by = {(r["kind"], r["id"]): r for r in ext["sources"]}
        self.assertEqual(by[("huggingface", "datasets/altoanon/harmonize-data")]["route"], "api")
        self.assertEqual(by[("github", "anlonlt/harmonize")]["route"], "api")
        self.assertTrue(all(r["gaps"] for r in ext["sources"] if r["route"] == "owner"))
        self.assertIn("## Sources", R.render_workflow_md("harmonize", ext))


if __name__ == "__main__":
    unittest.main()
