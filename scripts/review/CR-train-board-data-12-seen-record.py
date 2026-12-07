"""CR-train-board-data-12: does the PostToolUse hook's `seen_record` (kit/kitcore/board_store.py since P2.6, CL72) read the version
an ArtifactData reply names? Fed two shapes of the SAME reply: the structured tool_response a hook receives today
(`{"db_read": {..., "saved": {"files": [{"id", "path", "version"}]}}}`, copied from a real web session 2026-11-30)
and the text the model sees. Run from the repo: python3 -I scripts/review/CR-train-board-data-12-seen-record.py"""
import os, sys, tempfile
sys.path.insert(0, os.path.join(os.getcwd(), ".kit"))
from kitcore import board_store as kc

OUT = "/x/.kit/run/artifact/pin/live"
PATH = OUT + "/repos/board/posts/cl67-p.json"
TI = {"action": "get", "url": "https://claude.ai/artifact/X", "collection": "repos/board/posts", "doc_id": "cl67-p",
      "out_dir": OUT}
STRUCTURED = {"db_read": {"op": "get", "collection": "repos/board/posts", "doc_id": "cl67-p", "found": True,
                          "docs": [{"id": "cl67-p", "data": {}, "version": 17}],
                          "saved": {"dir": OUT + "/repos/board/posts",
                                    "files": [{"id": "cl67-p", "path": PATH, "bytes": 11347, "version": 17}]}}}
TEXT = ('1 document from collection "repos/board/posts" saved as JSON files under "%s/repos/board/posts":\n'
        '- "cl67-p"  11347 bytes  version 17  "%s"\n' % (OUT, PATH))
for name, resp in (("structured (what the hook gets)", STRUCTURED), ("text (what the model sees)", TEXT)):
    with tempfile.TemporaryDirectory() as d:
        got = kc.seen_record(d, TI, resp).get("versions")
        print("%-34s versions recorded: %d %s" % (name, len(got), {k: v["version"] for k, v in got.items()}))
