"""W1j, the Artifact board (docs/CLEANUP-PLAN.md § 0.3, rows A1a-A1e; measured in docs/cleanup/artifact-tool-2026-12-10.md).

- A1a: the owner's word is sealed where only the page writes (`owner`, `repos/<id>/owner`, pageOnly): a session's write
  there is refused by the guard in every store form; the kit counts a comment as his only with its seal; a publish or
  redeclare of the board that drops pageOnly is refused.
- A1b: the drop box: what goes up as is, as text/plain or in a stored zip (a real zip), and `artifact read`'s list.
- A1c: the declaration carries the owner's connectors' real tool names, never `send_message`; a reader takes its tool
  from listTools() (the page's JS, run in node).
- A1d: the start button finds the orchestrator's trigger and never fires while one runs.
- A1e: every form of the store's tools reaches the guard (an MCP write outside scope is refused, as ArtifactData is);
  after one "No such tool: ArtifactData", nothing the kit prints names ArtifactData.

Run via: python3 -m unittest tests.test_w1j_artifact_board -v
"""
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HOOK = ROOT / "kit" / "hook.py"
sys.path.insert(0, str(ROOT / "kit"))
sys.path.insert(0, str(ROOT / "kit" / "claude"))
from kitcore import board_store as BS  # noqa: E402
from kitcore import platform as P  # noqa: E402
import build_artifact_page as BAP  # noqa: E402

BOARD = "https://claude.ai/artifact/abc"
NODE = shutil.which("node")


def pre_tool(tool, ti, proj, url=BOARD):
    """The kit's hook dispatcher as Claude Code runs it before a tool call: (exit code, stderr)."""
    data = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": ti, "cwd": str(proj)}
    env = dict(os.environ, KIT_ARTIFACT_URL=url, CLAUDE_PROJECT_DIR=str(proj))
    r = subprocess.run([sys.executable, "-I", str(HOOK), "web", "PreToolUse"], input=json.dumps(data),
                       capture_output=True, text=True, env=env, timeout=60)
    return r.returncode, r.stderr


class Tmp(unittest.TestCase):
    def setUp(self):
        self.proj = Path(tempfile.mkdtemp())
        (self.proj / ".kit").mkdir()
        self.addCleanup(shutil.rmtree, self.proj, True)


class A1aOwnerSeals(Tmp):
    def test_a_session_never_writes_a_seal_in_any_form(self):
        for tool, ti in (("ArtifactData", {"action": "set", "url": BOARD, "collection": "owner", "doc_id": "c1", "data": {"post_id": "P"}}),
                         ("ArtifactData", {"action": "batch", "url": BOARD, "writes": [
                             {"op": "set", "collection": "repos/songs/owner", "doc_id": "c2", "data": {}}]}),
                         ("mcp__claude-artifacts__db_write", {"slug": BOARD, "path": "owner/c1", "data": {"post_id": "P"}})):
            rc, err = pre_tool(tool, ti, self.proj)
            self.assertEqual(rc, 2, (tool, err))
            self.assertIn("pageOnly", err)

    def test_an_unsealed_owner_comment_is_not_his(self):
        seals = {"c1": {"post_id": "P", "kind": "like"}}
        self.assertTrue(BS.is_his("c1", {"post_id": "P", "from": "owner", "like": True}, seals))
        self.assertFalse(BS.is_his("c2", {"post_id": "P", "from": "owner", "like": True}, seals))   # forged by a session
        self.assertFalse(BS.is_his("c1", {"post_id": "Q", "from": "owner"}, seals))                  # a seal moved to another post
        self.assertTrue(BS.is_his("c3", {"from": "owner"}, None))                                    # a local board: `from` says it

    def test_the_like_reader_reads_seals_on_an_artifact_board(self):
        import sqlite3
        db = self.proj / ".kit" / "board_data" / "board.db"
        db.parent.mkdir(parents=True)
        conn = sqlite3.connect(str(db))
        conn.execute("CREATE TABLE docs (collection TEXT, doc_id TEXT, data TEXT)")
        conn.execute("INSERT INTO docs VALUES ('owner', 'L1', ?)", (json.dumps({"post_id": "P", "kind": "like"}),))
        conn.commit()
        conn.close()
        old = os.environ.get("KIT_ARTIFACT_URL")
        os.environ["KIT_ARTIFACT_URL"] = BOARD
        try:
            seals = BS.owner_seals(cfg={}, repo_root=str(self.proj))
        finally:
            os.environ.pop("KIT_ARTIFACT_URL") if old is None else os.environ.__setitem__("KIT_ARTIFACT_URL", old)
        self.assertEqual(set(seals), {"L1"})
        coms = {"L1": {"post_id": "P", "from": "owner", "like": True}, "F1": {"post_id": "P", "from": "owner", "like": True}}
        self.assertEqual([k for k, c in coms.items() if BS.is_his(k, c, seals)], ["L1"])

    def test_a_declaration_that_drops_pageonly_is_refused(self):
        self.assertEqual(pre_tool("Artifact", {"url": BOARD, "capabilities": {"db": {}, "assets": {}}}, self.proj)[0], 2)
        self.assertEqual(pre_tool("mcp__claude-artifacts__declare_capabilities", {"slug": BOARD, "capabilities": {"db": {"pageOnly": []}}}, self.proj)[0], 2)
        self.assertEqual(pre_tool("Artifact", {"url": BOARD, "capabilities": BAP.board_capabilities(["gmail"])}, self.proj)[0], 0)
        self.assertEqual(pre_tool("Artifact", {"url": BOARD, "file_path": "page.html"}, self.proj)[0], 0)      # omitted: carried forward
        self.assertEqual(pre_tool("Artifact", {"url": "https://claude.ai/artifact/other", "capabilities": {}}, self.proj)[0], 0)
        self.assertEqual(BS.declaration_problems({"db": {"pageOnly": ["owner"]}}, ["songs"])[0][:28], "it drops pageOnly repos/song")


class A1cDeclaration(unittest.TestCase):
    def test_real_tool_names_and_no_send_message(self):
        caps = BAP.board_capabilities(["gmail", "gdrive"])
        servers = {s["server"]: s["tools"] for s in caps["mcp"]["servers"]}
        self.assertEqual(servers["Gmail"], ["get_thread", "get_message"])
        self.assertEqual(servers["Google Drive"], ["read_file_content"])
        self.assertEqual(servers["Claude Code Remote"], ["list_triggers", "fire_trigger"])
        self.assertNotIn("send_message", json.dumps(caps))
        self.assertEqual(caps["db"]["pageOnly"], ["owner"])
        self.assertTrue(BS.declaration_problems({"db": {"pageOnly": ["owner"]}, "mcp": {"servers": [
            {"server": "Claude Code Remote", "tools": ["send_message"]}]}}))
        self.assertRegex(BS.CONTRACT, r"^\d+\.\d+\.\d+$")


class A1eForms(Tmp):
    def test_every_form_matches_the_guard_and_normalises(self):
        guard = next(t for ev, t, f, g, s in __import__("hook").rows("web", "PreToolUse") if f == "guard.py")
        for name in ("ArtifactData", "mcp__claude-artifacts__db_write", "mcp__claude-artifacts__db_query", "Artifact",
                     "mcp__claude-artifacts__declare_capabilities"):
            self.assertTrue(re.fullmatch(guard, name), name)
        self.assertEqual(P.tool_pattern("board", "web"), P.tool_pattern("board", "cli"))
        c = BS.normalize("mcp__claude-artifacts__db_query", {"slug": BOARD, "collection": "posts",
                                                              "where": [{"field": "a", "op": "==", "value": 1}], "limit": 5})
        self.assertEqual((c["action"], c["collection"], c["query"]["where"], c["url"]), ("query", "posts", [["a", "==", 1]], BOARD))
        w = BS.normalize("mcp__claude-artifacts__db_write", {"slug": BOARD, "path": "repos/x/posts/P1", "data": {"a": 1}, "version": 3})
        self.assertEqual((w["action"], w["collection"], w["doc_id"], w["if_version"]), ("set", "repos/x/posts", "P1", 3))
        self.assertIsNone(BS.normalize("Bash", {}))

    def test_an_mcp_write_outside_scope_is_refused_as_artifactdata_is(self):
        cfg = self.proj / ".kit" / "config.json"
        cfg.write_text(json.dumps({"project": "mine", "kit": {"artifact": {"url": BOARD, "prefix": "repos/mine/"}}}))
        rc1, e1 = pre_tool("ArtifactData", {"action": "set", "url": BOARD, "collection": "repos/other/posts", "doc_id": "P", "data": {}}, self.proj)
        rc2, e2 = pre_tool("mcp__claude-artifacts__db_write", {"slug": BOARD, "path": "repos/other/posts/P", "data": {}}, self.proj)
        self.assertEqual((rc1, rc2), (2, 2), (e1, e2))

    def test_a_dead_form_is_said_once_and_never_printed_again(self):
        base = str(self.proj / "art")
        self.assertEqual(BS.form_seen("ArtifactData", None, base=base), "")
        said = BS.form_seen("ArtifactData", "No such tool available: ArtifactData", base=base)
        self.assertIn("mcp__claude-artifacts__db_write", said)
        self.assertEqual(BS.form_seen("ArtifactData", "No such tool available: ArtifactData", base=base), "")   # once
        call = {"action": "update", "url": BOARD, "collection": "posts", "doc_id": "P", "data": {"a": 1}, "if_version": 2}
        line = BS.printed(call, BS.live_form(base))
        self.assertTrue(line.startswith("`mcp__claude-artifacts__db_write`"), line)
        self.assertNotIn("ArtifactData", line)
        # a fresh kit process (each command is one) prints the live form everywhere WRITE_TOOL is named
        r = subprocess.run([sys.executable, "-I", "-c", "import sys; sys.path.insert(0, %r); from kitcore import board_store as b; "
                            "print(b.WRITE_TOOL, b.READ_TOOL)" % str(ROOT / "kit")], capture_output=True, text=True,
                           env=dict(os.environ, KIT_ARTIFACT_DIR=base), timeout=30)
        self.assertEqual(r.stdout.split(), ["mcp__claude-artifacts__db_write", "mcp__claude-artifacts__db_query"], r.stderr)


class A1bDrops(unittest.TestCase):
    def test_drops_text_names_each_file_and_its_url(self):
        from kitcore import artifact as A
        t = A.drops_text([("P1", {"id": "f" * 32, "name": "note.html", "type": "text/html", "size": 53, "sent": "as text/plain"})])
        self.assertIn("P1: note.html (text/html, 53 bytes, sent as text/plain) /_blob/" + "f" * 32, t)
        self.assertEqual(A.drops_text([]), "")


# The page's JS, run in node with a stub DOM: the readers (A1c), the drop box (A1b), the start button (A1d)
STUB = r"""
const fs = require('fs');
global.window = global; global.navigator = { userAgent: 'node' };
const el = () => ({ style: {}, setAttribute() {}, appendChild() {}, addEventListener() {}, querySelector: () => null, querySelectorAll: () => [] });
global.document = { addEventListener() {}, getElementById: () => null, querySelector: () => null, querySelectorAll: () => [],
  documentElement: el(), body: el(), createElement: el };
global.MutationObserver = class { observe() {} };
global.sessionStorage = { getItem: () => '' };
global.addEventListener = () => {};
window.claude = { use: async () => null };
eval(fs.readFileSync(process.argv[2], 'utf8'));
"""
CHECKS = r"""
(async () => {
  const out = {};
  const R = window.__KIT_MCP_READER__, gmail = R.adapters.find(a => a.id === 'gmail'), drive = R.adapters.find(a => a.id === 'gdrive');
  const calls = [];
  const mcp = (tools) => ({ listTools: async (s) => ({ servers: [{ server: s, tools: tools.map(n => ({ name: n })) }] }),
    describeTool: async () => { throw { code: 'bad_request' }; },
    callTool: async (s, t, i) => { calls.push([t, i]); return { content: [{ type: 'text', text: JSON.stringify({ subject: 'S' }) }] }; } });
  await gmail.read(mcp(['get_thread', 'get_message']), { id: 'abcdefgh12' });
  await drive.read(mcp(['read_file_content']), { id: 'D1234567890' });
  await gmail.read(mcp(['gmail_read_thread']), { id: 'abcdefgh12' });              // an older connector: its own name
  out.calls = calls;
  try { await R.pickForm(mcp(['list_labels']), 'Gmail', gmail.forms); out.none = 'picked'; } catch (e) { out.none = e.code; }
  const D = window.__KIT_DROP__;
  const how = async (name, type) => (await D.blob({ name, type, size: 3, arrayBuffer: async () => new Uint8Array([1, 2, 3]).buffer })).how;
  out.how = [await how('a.png', 'image/png'), await how('page.html', 'text/html'), await how('voice.m4a', 'audio/mp4')];
  const z = D.zip('voice.m4a', new Uint8Array([104, 105]));
  out.zip = Buffer.from(await z.arrayBuffer()).toString('base64');
  const O = window.__KIT_ORCH_START__;
  out.trigger = [O.trigger([{ triggers: [{ id: 't1', name: 'nightly report' }, { id: 't2', name: 'board orchestrator' }] }]),
                 O.trigger([{ id: 't9', name: 'something else' }])];
  const now = new Date().toISOString(), old = new Date(Date.now() - 3600e3).toISOString();
  const db = (d) => ({ doc: () => ({ get: async () => ({ exists: true, data: () => d }) }) });
  out.state = [(await O.state(db({ updated_at: now }))).running, (await O.state(db({ updated_at: old }))).running,
               (await O.state(db({ updated_at: old, start_requested_at: now }))).starting];
  console.log(JSON.stringify(out));
})().catch(e => { console.error(e && e.stack || e); process.exit(1); });
"""


@unittest.skipUnless(NODE, "no node")
class PageJs(unittest.TestCase):
    """[cross-entry] the page's own code, reached as the Artifact runs it (artifact_ui.js, not the Python builder)."""

    @classmethod
    def setUpClass(cls):
        d = tempfile.mkdtemp()
        cls.addClassCleanup(shutil.rmtree, d, True)
        p = Path(d) / "run.js"
        p.write_text(STUB + CHECKS)
        r = subprocess.run([NODE, str(p), str(ROOT / "kit" / "claude" / "artifact_ui.js")], capture_output=True, text=True, timeout=60)
        if r.returncode:
            raise AssertionError(r.stderr)
        cls.out = json.loads(r.stdout.strip().splitlines()[-1])

    def test_a1c_readers_take_their_tool_from_list_tools(self):
        self.assertEqual(self.out["calls"], [["get_thread", {"threadId": "abcdefgh12"}], ["read_file_content", {"fileId": "D1234567890"}],
                                             ["gmail_read_thread", {"thread_id": "abcdefgh12"}]])
        self.assertEqual(self.out["none"], "not_in_manifest")

    def test_a1b_types_and_a_real_zip(self):
        self.assertEqual(self.out["how"], ["as is", "as text/plain", "in a zip"])
        z = zipfile.ZipFile(io.BytesIO(__import__("base64").b64decode(self.out["zip"])))
        self.assertEqual(z.namelist(), ["voice.m4a"])
        self.assertEqual(z.read("voice.m4a"), b"hi")              # testzip checks the CRC too
        self.assertIsNone(z.testzip())

    def test_a1d_trigger_and_never_while_one_runs(self):
        self.assertEqual(self.out["trigger"], ["t2", ""])
        self.assertEqual(self.out["state"], [True, False, True])


if __name__ == "__main__":
    unittest.main()
