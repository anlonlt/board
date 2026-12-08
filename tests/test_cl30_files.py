#!/usr/bin/env python3
"""CL30, the owner's item (10:3x, via O52) and Harmonize's parity check (docs/BOARD-PARITY.md): every file a post
names opens on the Artifact board as it does on a local board, and the other way round.

On the Artifact the viewers read a mirrored document from <prefix>kit_docs/<docId(path)> and a picture from
<prefix>kit_docs/_index.assets {path: /_blob/<id>} (kit/claude/artifact_adapter.js, artifact_ui.js); on a local board
from the repo itself and the local blob store (/_blob/<id>). Before (kit main 0a45d26):
  1. `artifact push` planned the files of the posts it was sending only: an unchanged post never got its files
     (Harmonize: 130 of 196 posts name repo files, its kit_docs empty);
  2. a document was mirrored only by a second command (`kit_artifact_sync.py files-sent`), not by the push;
  3. on an attached board the steps named the host's kit_docs/_index and no --into;
  4. a local copy loaded from the Artifact had none of its pictures (/_blob 404);
  5. the files state lived in .kit/run/ (not in git), so a new container mirrored everything again without versions;
  6. a § embed whose document is not there vanished without a word.
python3 -m unittest tests.test_cl30_files -v
"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
import urllib.request
from contextlib import ExitStack
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_handoff import BOOT, ROOT, TOKEN, api_req  # noqa: E402

ART = "https://claude.ai/artifact/X"
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 64


def load_kit(root):
    spec = importlib.util.spec_from_file_location("kit_cl30_files_%d" % id(root), str(ROOT / "scripts" / "kit.py"))
    k = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(k)
    k.ROOT = str(root)
    return k


class Base(unittest.TestCase):
    prefix = ""

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.tmp = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.repo = self.tmp / "repo"
        (self.repo / "docs").mkdir(parents=True)
        (self.repo / "pics").mkdir()
        (self.repo / ".kit").mkdir()
        (self.repo / "docs" / "a.md").write_text("# A\n\n## Part one\nhello\n")
        (self.repo / "pics" / "p.png").write_bytes(PNG)
        (self.repo / "board").mkdir()
        self.proc = subprocess.Popen([sys.executable, "-I", "-c", BOOT, str(ROOT / "kit" / "board"), str(self.repo / "board")],
                                     stdout=subprocess.PIPE, text=True)
        stack.callback(lambda: (self.proc.terminate(), self.proc.wait(timeout=60), self.proc.stdout.close()))
        self.url = "http://127.0.0.1:" + self.proc.stdout.readline().strip()
        self.art = self.tmp / "art"
        saved = {k: os.environ.get(k) for k in ("KIT_ARTIFACT_DIR", "KIT_ARTIFACT_URL", "KIT_ARTIFACT_PREFIX",
                                                "KIT_ARTIFACT_FILES_DIR")}
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
                                 for k, v in saved.items()])
        os.environ.update(KIT_ARTIFACT_DIR=str(self.art), KIT_ARTIFACT_URL=ART, KIT_ARTIFACT_PREFIX=self.prefix)
        os.environ.pop("KIT_ARTIFACT_FILES_DIR", None)
        self.k = load_kit(self.repo)

    def remote(self, coll, did, data):
        d = self.art / "in" / Path(*(self.prefix + coll).split("/"))
        d.mkdir(parents=True, exist_ok=True)
        (d / (did + ".json")).write_text(json.dumps(data))

    def entries(self, r):
        return [e for p in r["batches"] for e in json.load(open(p))]

    def loaded_post(self, **extra):
        post = dict({"title": "Old step", "column": "info", "body": "See `docs/a.md § Part one` and the picture.",
                     "images": ["pics/p.png"]}, **extra)
        self.remote("posts", "P1", post)
        self.k.artifact_load(url=self.url, token=TOKEN)
        return post


class APartMirrorsOnlyItsOwnFiles(Base):
    """CL83: a part's push sent the kit's ledger, named by another post, over the orchestrator's newer live copy: a part
    mirrors only the files its own documents name; the orchestrator's push still mirrors every post's."""

    def two_posts(self):
        (self.repo / "docs" / "b.md").write_text("# B\n\nmine\n")
        self.remote("posts", "OTHER", {"title": "orchestrator's", "column": "info", "body": "See `docs/a.md` (the ledger)."})
        self.remote("posts", "MINE", {"title": "my step", "column": "info", "body": "See `docs/b.md`."})
        self.k.artifact_load(url=self.url, token=TOKEN)

    def mirrored(self, r):
        return sorted(e["doc_id"] for e in self.entries(r) if e["collection"] == self.prefix + "kit_docs")

class AttachedBoard(Base):
    prefix = "repos/board/"

class LocalCopyGetsThePictures(Base):
    A, B, C = "a" * 32, "b" * 32, "c" * 32

    def blob(self, bid):
        try:
            with urllib.request.urlopen(self.url + "/_blob/" + bid + "?token=" + TOKEN, timeout=10) as res:
                return res.read()
        except Exception:  # noqa: BLE001
            return None

class RefsKeepTheirDot(unittest.TestCase):
    """O52's check of 0448fa0 (Harmonize, 91 of 119 files): `lstrip("./")` made `.story/x` into `story/x` (27 refs
    missed), and a path inside a code span with other words was not a reference."""

    def kas(self):
        spec = importlib.util.spec_from_file_location("kas_cl30_refs", str(ROOT / "kit" / "claude" / "kit_artifact_sync.py"))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m

    def test_post_refs(self):
        refs = self.kas().post_refs({"body": "See `.story/state/x.md`, `.claude/hooks/a.py`, `./docs/a.md` and "
                                             "`read docs/prompts/O44-orchestrator.md first`.",
                                     "images": [".kit/shot.png"]})
        for r in (".story/state/x.md", ".claude/hooks/a.py", "docs/a.md", "docs/prompts/O44-orchestrator.md", ".kit/shot.png"):
            self.assertIn(r, refs)
        self.assertNotIn("story/state/x.md", refs)

    def test_tar_names(self):
        k = load_kit(ROOT)
        bs_spec = importlib.util.spec_from_file_location("bs_cl30_refs", str(ROOT / "kit" / "board" / "board_server.py"))
        bs = importlib.util.module_from_spec(bs_spec)
        bs_spec.loader.exec_module(bs)
        for f in (k._config_sync.tar_name, bs.tar_name, self.kas().tar_name):
            self.assertEqual(f("./board/posts/a.json"), "board/posts/a.json")
            self.assertEqual(f(".story/x.md"), ".story/x.md")


class EmbedSaysWhatIsMissing(unittest.TestCase):
    def test_a_missing_embed_is_named_not_removed(self):
        js = (ROOT / "kit" / "board" / "shim.js").read_text(encoding="utf-8")
        i = js.index('var uM = "/_api/repo-doc?path="')
        seg = js[i:i + 2500]
        self.assertNotIn("function () { card.remove(); }", seg)
        self.assertIn("kit-embed-missing", seg)


if __name__ == "__main__":
    unittest.main()
