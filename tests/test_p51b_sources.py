"""P5.1b: step 0 reads the whole project, wherever it lives (kitcore/sources.py, step0/sources.md).

A fixture project (a git clone of acme/widget) whose files link to a Google Doc, a Sheet, a Claude Project, its own
Hugging Face store and someone else's model. Each route reaches the readers through a snapshot (a connector export, a
browser capture, a folder the owner dropped), and a source nothing could read is a gap in workflow.md and in step 0's
question, never an empty section.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from kitcore import map_scan, sources  # noqa: E402
import step0_scan  # noqa: E402

DOC = "https://docs.google.com/document/d/1AbCdEfGhIjKlMnOpQrStUv/edit"
SHEET = "https://docs.google.com/spreadsheets/d/1ZyXwVuTsRqPoNmLkJiHgFe/edit#gid=0"
PROJECT = "https://claude.ai/project/0193a1b2-c3d4-e5f6-a7b8-c9d0e1f2a3b4"


def git(d, *a):
    subprocess.run(["git", "-C", d] + list(a), check=True, capture_output=True, text=True)


def xlsx(path, headers, rows, formula=None):
    """A real .xlsx (inline strings), with an optional formula pointing at another workbook."""
    cells = lambda r, vals: "".join('<c r="%s%d" t="inlineStr"><is><t>%s</t></is></c>' % (chr(65 + i), r, v) for i, v in enumerate(vals))
    data = ['<row r="1">%s</row>' % cells(1, headers)]
    for n, row in enumerate(rows, 2):
        data.append('<row r="%d">%s</row>' % (n, cells(n, row)))
    if formula:
        data.append('<row r="%d"><c r="A%d"><f>%s</f><v>1</v></c></row>' % (len(rows) + 2, len(rows) + 2, formula))
    ws = ('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>%s</sheetData></worksheet>'
          % "".join(data))
    wb = ('<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
          'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
          '<sheet name="Budget" sheetId="1" r:id="rId1"/></sheets></workbook>')
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("xl/workbook.xml", wb)
        z.writestr("xl/worksheets/sheet1.xml", ws)


def pptx(path, slides):
    with zipfile.ZipFile(path, "w") as z:
        for i, (title, body) in enumerate(slides, 1):
            z.writestr("ppt/slides/slide%d.xml" % i,
                       '<p:sld xmlns:p="http://schemas.openxmlformats.org/presentationml/2006/main" '
                       'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><p:cSld><p:spTree>'
                       '<p:sp><p:txBody><a:p><a:r><a:t>%s</a:t></a:r></a:p><a:p><a:r><a:t>%s</a:t></a:r></a:p>'
                       '</p:txBody></p:sp></p:spTree></p:cSld></p:sld>' % (title, body))


def pdf(path, text):
    """A minimal one-page PDF with a text layer (offsets computed, so pdftotext reads it)."""
    stream = "BT /F1 12 Tf 72 720 Td (%s) Tj ET" % text
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            "<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream),
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offs = "%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += "%d 0 obj\n%s\nendobj\n" % (i, o)
    x = len(out)
    out += "xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + "".join("%010d 00000 n \n" % o for o in offs)
    out += "trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, x)
    with open(path, "w", encoding="latin-1") as fh:
        fh.write(out)


class Project(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="p51b-")
        self.addCleanup(shutil.rmtree, self.d, True)
        git(self.d, "init", "-q")
        git(self.d, "remote", "add", "origin", "https://github.com/acme/widget.git")
        os.makedirs(os.path.join(self.d, "docs"))
        with open(os.path.join(self.d, "docs", "PLAN.md"), "w") as fh:
            fh.write("Spec: %s\nBudget: %s\nChat: %s\nData: https://huggingface.co/datasets/acme/widget-data\n"
                     "Model: https://huggingface.co/openai/whisper-tiny.en\nSee https://github.com/someone/else\n" % (DOC, SHEET, PROJECT))
        with open(os.path.join(self.d, "upload.py"), "w") as fh:
            fh.write("from huggingface_hub import HfApi\nHfApi().upload_folder(repo_id='acme/widget-data', folder_path='x')\n")
        git(self.d, "add", "-A")
        git(self.d, "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init")

    def scan(self, connectors=None, clis=()):
        return map_scan.scan_external(self.d, cfg={"connectors": connectors, "clis": list(clis)})

    def srcs(self, ext):
        return {t["id"]: t for t in ext["things"] if t.get("kind") == "source"}

    def snapshot(self, slug, files):
        d = os.path.join(self.d, sources.SNAP_DIR, slug)
        os.makedirs(d, exist_ok=True)
        for name, make in files.items():
            make(os.path.join(d, name))
        return d


class WhereItLives(Project):
    def test_its_remote_its_store_and_its_documents_are_sources_and_dependencies_are_not(self):
        s = self.srcs(self.scan())
        self.assertIn("source:github/acme/widget", s)
        self.assertEqual(s["source:github/acme/widget"]["snapshot"]["fetched_at"], "this clone")   # read: it is here
        self.assertIn("source:huggingface/datasets/acme/widget-data", s)                           # its code uploads to it
        for kind in ("gdoc", "gsheet", "claude-project"):
            self.assertTrue(any(k.startswith("source:%s/" % kind) for k in s), kind)
        self.assertFalse(any("openai" in k or "someone/else" in k for k in s), "a dependency is not where it lives")

    def test_the_route_follows_the_plans_order(self):
        self.assertEqual(sources.pick_route("gdoc", ["google_drive_fetch"], [], DOC, "x")["via"], "connector")
        self.assertEqual(sources.pick_route("huggingface", [], ["python3"], "u", "datasets/a/b")["via"], "export")
        self.assertIn("/api/datasets/a/b", sources.pick_route("huggingface", [], ["python3"], "u", "datasets/a/b")["how"])
        self.assertEqual(sources.pick_route("gdoc", ["claude-in-chrome"], [], DOC, "x")["via"], "browser")
        self.assertEqual(sources.pick_route("gdoc", [], [], DOC, "x")["via"], "owner")
        self.assertEqual(sources.pick_route("notion", ["notion-fetch", "claude-in-chrome"], [], "u", "x")["tool"], "notion-fetch")

    def test_a_connector_named_by_the_session_is_the_route_a_guess_from_text_is_not(self):
        s = self.srcs(self.scan(connectors="google_drive"))
        doc = next(v for k, v in s.items() if k.startswith("source:gdoc/"))
        self.assertEqual(doc["route"]["via"], "connector")
        s = self.srcs(self.scan(connectors=""))
        doc = next(v for k, v in s.items() if k.startswith("source:gdoc/"))
        self.assertEqual(doc["route"]["via"], "owner")
        self.assertTrue(any("nothing here can read it" in g for g in doc["gaps"]))

    def test_the_owners_answer_is_a_source(self):
        from kitcore import carte_entries
        os.makedirs(os.path.join(self.d, ".board", "memory"), exist_ok=True)
        carte_entries.add(self.d, {"id": "source:drive-folder", "kind": "source", "name": "Shared Drive",
                                   "refs": {"url": "https://drive.google.com/drive/folders/1QwErTyUiOpAsDfGhJkL"},
                                   "check": {"probe": "Open it: still where this project lives?"}}, need_link=False)
        s = self.srcs(self.scan())
        d = next(v for k, v in s.items() if k.startswith("source:gdrive/"))
        self.assertEqual(d["owner"], "declared")


class EachRouteReachesTheReaders(Project):
    def test_connector_export_spreadsheet_and_markdown(self):
        slug = sources._slug("gsheet-1ZyXwVuTsRqPoNmLkJiHgFe")
        self.snapshot(slug, {"budget.xlsx": lambda p: xlsx(p, ["Item", "Cost"], [["Rent", "900"], ["Food", "300"]],
                                                           "[rates.xlsx]Sheet1!A1*2"),
                             "notes.md": lambda p: open(p, "w").write("# Budget notes\nRent is fixed.\n")})
        man = sources.record_snapshot(self.d, slug, SHEET, "connector", version="2026-12-01T10:00:00Z")
        self.assertEqual(man["files"], ["budget.xlsx", "notes.md"])
        r = sources.sources_reader(self.d)
        sheet = next(t for t in r["things"] if t["kind"] == "spreadsheet")
        self.assertEqual(sheet["sheets"], [{"name": "Budget", "headers": ["Item", "Cost"], "rows": 3}])
        self.assertEqual(sheet["external"], ["rates.xlsx"])
        others = map_scan.run_other_readers(self.d, ".board/map", {})
        self.assertIn("sources", others)
        files = [f for r in others.values() for f in (r.get("files") or [])]
        self.assertTrue(any(f.endswith("notes.md") for f in files), "the M4 readers run on the snapshot unchanged")
        s = self.srcs(self.scan(connectors="google_drive"))
        sh = next(v for k, v in s.items() if k.startswith("source:gsheet/"))
        self.assertEqual(sh["snapshot"]["version"], "2026-12-01T10:00:00Z")
        self.assertFalse(sh["gaps"], "read and recorded: no gap")

    @unittest.skipUnless(shutil.which("pdftotext"), "pdftotext (poppler-utils) not installed")
    def test_browser_capture_pdf_text(self):
        slug = sources._slug("gdoc-1AbCdEfGhIjKlMnOpQrStUv")
        self.snapshot(slug, {"spec.pdf": lambda p: pdf(p, "Widget spec version 3")})
        sources.record_snapshot(self.d, slug, DOC, "browser")
        t = next(x for x in sources.sources_reader(self.d)["things"] if x["kind"] == "pdf")
        self.assertIn("Widget spec version 3", t["head"])

    def test_owner_dropped_folder_slides_and_an_unreadable_file(self):
        slug = "owner-drop"
        self.snapshot(slug, {"deck.pptx": lambda p: pptx(p, [("Roadmap", "Q1 ship"), ("Risks", "data rights")]),
                             "broken.xlsx": lambda p: open(p, "w").write("not a zip")})
        sources.record_snapshot(self.d, slug, "owner's folder", "owner",
                                unreadable=["video.mp4: no reader for video"])
        r = sources.sources_reader(self.d)
        sl = next(t for t in r["things"] if t["kind"] == "slides")
        self.assertEqual(sl["titles"], ["Roadmap", "Risks"])
        gaps = " | ".join(f["text"] for f in r["flags"])
        self.assertIn("video.mp4: no reader for video", gaps)
        self.assertIn("broken.xlsx", gaps)

    def test_record_refuses_a_missing_folder_or_route(self):
        with self.assertRaises(ValueError):
            sources.record_snapshot(self.d, "nothing-here", DOC, "connector")
        self.snapshot("x", {})
        with self.assertRaises(ValueError):
            sources.record_snapshot(self.d, "x", DOC, "telepathy")


class GapsAreNamed(Project):
    def test_gaps_show_in_workflow_md_and_in_the_question(self):
        ext = self.scan(connectors="")
        md = map_scan.render_workflow_md("widget", ext)
        self.assertIn("## Sources (where this project lives)", md)
        self.assertIn("### What could not be read (gaps)", md)
        self.assertIn("read in part only", md)                      # a Claude Project, always
        self.assertIn("nothing here can read it", md)
        q = step0_scan.build_workflow_question("widget", ext)["body"]
        self.assertIn("Where does this project live?", q)
        self.assertIn("could not be read", q)
        self.assertIn("Claude Project", q)

    def test_no_source_is_said_never_an_empty_section(self):
        d = tempfile.mkdtemp(prefix="p51b-empty-")
        self.addCleanup(shutil.rmtree, d, True)
        md = map_scan.render_workflow_md("empty", map_scan.scan_external(d))
        sec = md.split("## Sources (where this project lives)", 1)[1].split("\n## ", 1)[0]
        self.assertIn("none found", sec)

    def test_the_cli_records_and_reads_back(self):
        slug = "owner-drop"
        self.snapshot(slug, {"deck.pptx": lambda p: pptx(p, [("One", "two")])})
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "step0_scan.py"), self.d, "--record-source",
                            slug, "--origin", "owner", "--route", "owner", "--unreadable", "a.mov: video"],
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        self.assertEqual(out["manifest"]["unreadable"], [{"what": "a.mov", "why": "video"}])
        self.assertEqual(out["read"]["files"]["deck.pptx"]["slides"][0]["title"], "One")
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "step0_scan.py"), self.d, "--sources"],
                           capture_output=True, text=True, timeout=120)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("GitHub repository (acme/widget)", r.stdout)


class BackToTheSource(unittest.TestCase):
    def test_changed_since_the_snapshot(self):
        c = sources.changed_check("github", "acme/widget", "https://github.com/acme/widget", "abc123")
        self.assertIn("ls-remote https://github.com/acme/widget HEAD", c["run"])
        self.assertIn("'abc123'", c["run"])
        c = sources.changed_check("huggingface", "datasets/acme/widget-data", "u", "f00")
        self.assertIn("/api/datasets/acme/widget-data", c["run"])
        self.assertIn("probe", sources.changed_check("gdoc", "x", DOC, "v1"))
        self.assertIn("no version", sources.changed_check("gdoc", "x", DOC, None)["probe"])

    def test_classify(self):
        self.assertEqual(sources.classify("https://huggingface.co/api/datasets/a/b"), ("huggingface", "datasets/a/b"))
        self.assertEqual(sources.classify("https://huggingface.co/datasets/a/b/resolve/main/x"), ("huggingface", "datasets/a/b"))
        self.assertEqual(sources.classify("https://github.com/a/b.git"), ("github", "a/b"))
        self.assertEqual(sources.classify("https://example.com/x"), (None, None))


if __name__ == "__main__":
    unittest.main()
