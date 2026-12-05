"""OW1: a part writes only its own post; a hook refuses every other board write, naming the one allowed write.

The owner, 2026-12-05 (chat): "How many times have we said they only write the new stuff they post - the post of their
part. Why are they touching other stuff?" BT2 (session_01AE1HGkNvEkdgYjnFzeqMx6) wrote 22 other step posts between
06:13:53 and 06:14:35, 8 more later, and rewrote two of the orchestrator's comments with `board_cli.py set`; nothing
refused it. tests/fixtures/ow1_bt2_writes.json holds every board write of that transcript (read once with list_events);
I6 replays it through the guard. The owner then narrowed it (07:27, through the orchestrator): the kit's own status
facts (follow_facts, written as kit-landed) pass; a part writing other posts or comments by hand is refused.

Run via: python3 -m unittest tests.test_ow1_own_post_only -v
"""
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOKS = ROOT / "kit" / "hooks"
sys.path.insert(0, str(HOOKS))
import kit_orchestrator_guard as guard  # noqa: E402

FIX = json.loads((ROOT / "tests" / "fixtures" / "ow1_bt2_writes.json").read_text())
OWN = FIX["post"]                                   # bt2-bt1-s-gaps-held-steps-follow-the-facts-o
URL = "https://claude.ai/artifact/test"
PRE = "repos/board/"
OTHER = "bw1-each-role-writes-only-its-own-fields-a-q"
ALLOWED = "kit.py artifact post %s" % OWN
PART_OPEN = "Your prompt is printed by `python3 -I .kit/kit.py resume --role part --post %s`: run it and do it." % OWN


class OwnPostOnly(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="ow1-")
        os.makedirs(os.path.join(self.root, ".kit", "board_data"))
        c = sqlite3.connect(os.path.join(self.root, ".kit", "board_data", "board.db"))
        c.execute("CREATE TABLE docs (collection TEXT NOT NULL, doc_id TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1,"
                  " data TEXT NOT NULL, updated_at TEXT NOT NULL, PRIMARY KEY (collection, doc_id))")
        rows = [("posts", OWN, {"train": "board-writes", "part": "BT2", "status": "in progress"}),
                ("posts", OTHER, {"train": "board-writes", "part": "BW1", "status": "complete"}),
                ("posts", "q-may-it-move", {"kind": "question", "title": "may it?", "column": "question"}),
                ("comments", "orch9-land-lies-0605", {"post_id": OWN, "from": "orchestrator", "text": "land lies"}),
                ("comments", "orch9-bt2-git-writes-0610", {"post_id": OWN, "from": "orchestrator", "text": "git"})]
        for coll, did, d in rows:
            c.execute("insert into docs values (?, ?, 1, ?, '2026-12-05')", (coll, did, json.dumps(d)))
        c.commit()
        c.close()

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    # ---- helpers
    def why(self, tool, ti, own=OWN):
        return guard.foreign_write({"tool_name": tool, "tool_input": ti}, self.root, own)

    def ad(self, **ti):
        return self.why("ArtifactData", dict({"url": URL}, **ti))

    def sh(self, cmd):
        return self.why("Bash", {"command": cmd})

    def transcript(self, first, name="t.jsonl"):
        p = os.path.join(self.root, name)
        with open(p, "w") as fh:
            fh.write(json.dumps({"type": "user", "message": {"role": "user", "content": first}}) + "\n")
        return p

    def hook(self, tool, ti, transcript=None, role=None, subagent=False):
        data = {"hook_event_name": "PreToolUse", "tool_name": tool, "tool_input": ti, "cwd": self.root,
                "session_id": "ow1-test-%s" % os.path.basename(transcript or "none")}
        if transcript:
            data["transcript_path"] = transcript
        if subagent:
            data["agent_id"] = "sub-1"
        env = {k: v for k, v in os.environ.items() if not k.startswith(("KIT_", "HARMONIZE_", "CLAUDE_CODE_REMOTE"))}
        env.update(CLAUDE_PROJECT_DIR=self.root, KIT_ARTIFACT_URL=URL)
        if role:
            env["KIT_ROLE"] = role
        return subprocess.run([sys.executable, "-I", str(HOOKS / "kit_orchestrator_guard.py")], input=json.dumps(data),
                              capture_output=True, text=True, env=env, timeout=60)

    # ---- I1: the 22 kit-printed updates of other posts
    def test_I1_kit_printed_update_of_another_post_is_refused_naming_the_one_write(self):
        """I1: an update of another step's post, even from a file under the kit's out folder, is refused when it is not
        the kit's status fact (here: no kit-landed change behind it), and the refusal names the one allowed write."""
        fp = os.path.join(self.root, ".kit", "run", "artifact", "out", "posts", OTHER + ".json")
        os.makedirs(os.path.dirname(fp))
        Path(fp).write_text(json.dumps({"landed": False}))
        why = self.ad(action="update", collection=PRE + "posts", doc_id=OTHER, file_path=fp, if_version=4)
        self.assertIsNotNone(why)
        self.assertIn(OTHER, why)
        self.assertIn(ALLOWED, why)

    def test_stress_I1_batch_str_replace_cards_and_lookalike_ids_are_refused(self):
        """I1 stress: a batch hiding one foreign post among its own, a str_replace, a delete, the generated cards, a
        collection without the repos prefix and a doc id that only looks like its own are all refused."""
        own_w = {"op": "update", "collection": PRE + "posts", "doc_id": OWN, "data": {"lead": "x"}, "if_version": 3}
        self.assertIsNotNone(self.ad(action="batch", writes=[own_w, dict(own_w, doc_id=OTHER)]))
        self.assertIsNotNone(self.ad(action="str_replace", collection=PRE + "posts", doc_id=OTHER, field="body",
                                     old_str="a", new_str="b", if_version=2))
        self.assertIsNotNone(self.ad(action="delete", collection=PRE + "posts", doc_id=OTHER, if_version=2))
        for card in ("_dashboard", "_trains", "_orchestrator"):
            self.assertIsNotNone(self.ad(action="update", collection=PRE + "posts", doc_id=card, data={"rows": []},
                                         if_version=9), card)
        self.assertIsNotNone(self.ad(action="update", collection="posts", doc_id=OTHER, data={}, if_version=1))
        for lookalike in (OWN.upper(), OWN + "-2", OWN[:-1]):
            self.assertIsNotNone(self.ad(action="update", collection=PRE + "posts", doc_id=lookalike, data={},
                                         if_version=1), lookalike)

    # ---- I2: others' comments, and the local board by hand
    def test_I2_rewriting_someone_elses_comment_is_refused_every_way(self):
        """I2: the orchestrator's comment under the part's own post is not the part's: an ArtifactData update or a set
        with a version, and BT2's own `board_cli.py set comments $f` loop, are refused."""
        self.assertIsNotNone(self.ad(action="update", collection=PRE + "comments", doc_id="orch9-land-lies-0605",
                                     data={"text": "x"}, if_version=1))
        self.assertIsNotNone(self.ad(action="set", collection=PRE + "comments", doc_id="orch9-land-lies-0605",
                                     data={"post_id": OWN, "text": "x"}, if_version=1))
        loop = [w for w in FIX["writes"] if w["tool_name"] == "Bash" and w["tool_input"]["command"].startswith("for f in orch9-")]
        self.assertEqual(len(loop), 1)
        why = self.sh(loop[0]["tool_input"]["command"])
        self.assertIsNotNone(why)
        self.assertIn(ALLOWED, why)
        self.assertIsNotNone(self.sh("python3 -I .kit/board_cli.py set comments orch9-land-lies-0605 --data '{\"post_id\": \"%s\"}'" % OWN))

    def test_stress_I2_raw_local_board_writes_are_refused_reads_pass(self):
        """I2 stress: a sqlite write (CLI or python), a hand PUT to the local board's API, a redirect or copy into
        .kit/board_data, a Write of board.db, a batch and a reply under another post are refused; the same files and
        API read, and the kit's own commands, pass."""
        refused = [
            "sqlite3 .kit/board_data/board.db \"UPDATE docs SET data='{}' WHERE doc_id='%s'\"" % OTHER,
            "python3 -c \"import sqlite3; sqlite3.connect('.kit/board_data/board.db').execute('delete from docs')\"",
            "curl -s -X PUT -H 'X-Board-Token: t' http://127.0.0.1:8765/_api/doc/posts/%s -d '{}'" % OTHER,
            "echo '{}' > .kit/board_data/posts.json",
            "cp /tmp/old.db .kit/board_data/board.db",
            "python3 -I .kit/board_cli.py batch --file /tmp/w.json",
            "python3 -I .kit/board_cli.py reply %s --text 'done for you'" % OTHER,
            "python3 -I .kit/board_cli.py update posts %s --data '{\"landed\": true}'" % OTHER,
            "true && python3 -I .kit/board_cli.py str-replace posts %s --field body --old a --new b" % OTHER,
        ]
        for cmd in refused:
            self.assertIsNotNone(self.sh(cmd), cmd)
        self.assertIsNotNone(self.why("Write", {"file_path": os.path.join(self.root, ".kit/board_data/board.db"),
                                                "content": ""}))
        passed = [
            "sqlite3 .kit/board_data/board.db 'select doc_id from docs'",
            "cp .kit/board_data/board.db /tmp/backup.db",
            "curl -s http://127.0.0.1:8765/_api/posts/%s" % OTHER,
            "python3 -I .kit/board_cli.py get posts %s" % OTHER,
            "python3 -I .kit/kit.py artifact post %s" % OWN,
            "python3 -I .kit/board_cli.py update posts %s --data '{}'" % OWN,
            "python3 -I .kit/board_cli.py reply %s --text 'answered'" % OWN,
            # found live (OW1's own form, 07:3x): a heredoc whose text names board.db, sqlite and "update" is no write
            "python3 - <<'EOF'\ntext = 'a raw sqlite write of board.db: an update by hand'\nopen('.kit/run/form/x.md', 'w').write(text)\nEOF",
            "grep -n 'sqlite3.connect' kit/hooks/*.py | grep board.db; echo update",
        ]
        for cmd in passed:
            self.assertIsNone(self.sh(cmd), cmd)
        self.assertIsNone(self.why("Write", {"file_path": os.path.join(self.root, "tests/x.py"), "content": ""}))

    # ---- I3: what a part must still do, and the other roles
    def test_I3_own_post_own_new_comment_and_own_question_pass(self):
        """I3: its own post (update, set, str_replace), a comment it creates under it (a set with no version, inline or
        from a file) and a question post its `kit.py ask` made pass."""
        for act in ("update", "set", "str_replace"):
            self.assertIsNone(self.ad(action=act, collection=PRE + "posts", doc_id=OWN, data={"lead": "x"}, if_version=3))
        self.assertIsNone(self.ad(action="set", collection=PRE + "comments", doc_id="bt2-new",
                                  data={"post_id": OWN, "text": "found"}))
        fp = os.path.join(self.root, "c.json")
        Path(fp).write_text(json.dumps({"post_id": OWN, "text": "from a file"}))
        self.assertIsNone(self.ad(action="set", collection=PRE + "comments", doc_id="bt2-new-2", file_path=fp))
        self.assertIsNone(self.ad(action="set", collection=PRE + "posts", doc_id="q-may-it-move",
                                  data={"kind": "question", "title": "may it?"}))
        self.assertIsNone(self.ad(action="query", collection=PRE + "posts", query={"limit": 5}, out_dir="/tmp/x"))

    def test_stress_I3_a_question_or_comment_that_only_looks_new_is_refused(self):
        """I3 stress: a `q-` set that is not a question, a question update with a version (someone's question), a new
        q- post the local copy never made, and a new comment under another post are refused."""
        self.assertIsNotNone(self.ad(action="set", collection=PRE + "posts", doc_id="q-may-it-move", data={"title": "x"}))
        self.assertIsNotNone(self.ad(action="update", collection=PRE + "posts", doc_id="q-may-it-move",
                                     data={"kind": "question"}, if_version=2))
        self.assertIsNotNone(self.ad(action="set", collection=PRE + "posts", doc_id="q-never-asked",
                                     data={"kind": "question"}))
        self.assertIsNotNone(self.ad(action="set", collection=PRE + "comments", doc_id="c-x",
                                     data={"post_id": OTHER, "text": "for you"}))

    def test_I3_roles_through_the_real_hook(self):
        """I3: through the hook process: a part (its opening prompt) is refused with exit 2 and the allowed write named;
        the orchestrator, the owner and a session that is no part pass the same write."""
        ti = {"action": "update", "url": URL, "collection": PRE + "posts", "doc_id": OTHER, "data": {"x": 1},
              "if_version": 4}
        r = self.hook("ArtifactData", ti, transcript=self.transcript(PART_OPEN))
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("OW1", r.stderr)
        self.assertIn(ALLOWED, r.stderr)
        mine = dict(ti, doc_id=OWN)
        self.assertEqual(self.hook("ArtifactData", mine, transcript=self.transcript(PART_OPEN, "p2.jsonl")).returncode, 0)
        self.assertEqual(self.hook("ArtifactData", ti, role="orchestrator").returncode, 0)
        self.assertEqual(self.hook("ArtifactData", ti, transcript=self.transcript(PART_OPEN, "o.jsonl"),
                                   role="owner").returncode, 0)
        self.assertEqual(self.hook("ArtifactData", ti, transcript=self.transcript("Fix the typo in the README.",
                                                                                   "n.jsonl")).returncode, 0)
        r = self.hook("Bash", {"command": "python3 -I .kit/board_cli.py set comments orch9-land-lies-0605 --data '{}'"},
                      transcript=self.transcript(PART_OPEN, "p3.jsonl"))
        self.assertEqual(r.returncode, 2, r.stderr)

    # ---- I4: a part's subagent
    def test_I4_a_parts_subagent_is_held_to_the_parts_post(self):
        """I4: a subagent of a part (its transcript under the part's /subagents/) is refused a foreign write."""
        parent = self.transcript(PART_OPEN, "part-s.jsonl")
        sub = os.path.join(self.root, "part-s", "subagents", "agent-1.jsonl")
        os.makedirs(os.path.dirname(sub))
        Path(sub).write_text(json.dumps({"type": "user", "message": {"content": "update the posts"}}) + "\n")
        ti = {"action": "update", "url": URL, "collection": PRE + "posts", "doc_id": OTHER, "data": {}, "if_version": 4}
        r = self.hook("ArtifactData", ti, transcript=sub, subagent=True)
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn(ALLOWED, r.stderr)
        self.assertTrue(parent)

    def test_stress_I4_the_orchestrators_subagent_still_writes_the_cards(self):
        """I4 stress: the orchestrator's subagent (the kit-cards agent) writing _dashboard is not a part: it passes."""
        self.transcript("You are the orchestrator. Start as the orchestrator: python3 -I .kit/kit.py resume --role "
                        "orchestrator", "orch-s.jsonl")
        sub = os.path.join(self.root, "orch-s", "subagents", "agent-2.jsonl")
        os.makedirs(os.path.dirname(sub))
        Path(sub).write_text(json.dumps({"type": "user", "message": {"content": "rebuild the cards"}}) + "\n")
        ti = {"action": "update", "url": URL, "collection": PRE + "posts", "doc_id": "_dashboard",
              "data": {"rows": [{"part": "BT2"}]}, "if_version": 92}
        r = self.hook("ArtifactData", ti, transcript=sub, subagent=True)
        self.assertEqual(r.returncode, 0, r.stderr)

    # ---- I6: BT2's real transcript. The owner, 2026-12-05 (through the orchestrator, 07:27): "the kit's own status
    # writes (BT1/BT2's follow_facts, as LANDED_ACTOR) must pass; refuse only a part writing other posts or comments by
    # hand". BT2's 27 updates of other posts from files the kit printed were its facts; 4 of its writes were by hand.
    def as_kit_printed(self, w):
        """A replayed write whose file the kit printed: the file rebuilt under this root's out/ with fact fields, and
        the local copy's last change of that post made by the kit (actor kit-landed), as follow_facts leaves it."""
        ti = dict(w["tool_input"])
        if w["tool_name"] != "ArtifactData" or not ti.get("file_path") or ti.get("doc_id") == OWN:
            return w
        did = ti["doc_id"]
        fp = os.path.join(self.root, ".kit", "run", "artifact", "out", "posts", did + ".json")
        os.makedirs(os.path.dirname(fp), exist_ok=True)
        Path(fp).write_text(json.dumps({"status": "landed on the trunk at 1234abcd", "landed": "1234abcd",
                                        "landed_at": "2026-12-05T06:13:50Z", "updated_at": "2026-12-05T06:13:50Z"}))
        self.actor(did, "owner (kit-landed)")
        ti["file_path"] = fp
        return dict(w, tool_input=ti)

    def actor(self, did, who):
        c = sqlite3.connect(os.path.join(self.root, ".kit", "board_data", "board.db"))
        c.execute("CREATE TABLE IF NOT EXISTS changes (seq INTEGER PRIMARY KEY AUTOINCREMENT, collection TEXT NOT NULL,"
                  " doc_id TEXT NOT NULL, op TEXT NOT NULL, version INTEGER NOT NULL, at TEXT NOT NULL,"
                  " actor TEXT NOT NULL DEFAULT '')")
        c.execute("insert into changes(collection, doc_id, op, version, at, actor) values ('posts', ?, 'update', 2,"
                  " '2026-12-05T06:13:50Z', ?)", (did, who))
        c.commit()
        c.close()

    def replay(self, kit_printed=True):
        out = []
        for w in FIX["writes"]:
            w = self.as_kit_printed(w) if kit_printed else w
            out.append((w, self.why(w["tool_name"], w["tool_input"])))
        return out

    HAND = {"bl1-every-breach-a-part-or-the-orchestrator", "ln1-launching-a-part-is-one-command-two-tool",
            "bt3-the-board-follows-the-facts-in-one-write"}

    def test_I6_bt2_real_transcript_hand_writes_refused_kit_facts_pass(self):
        """I6 [goal]: BT2's 42 board writes replayed: its 4 writes of others' documents by hand (bl1 and ln1 with inline
        data, a new post bt3, the board_cli rewrite of two of the orchestrator's comments) are refused, each naming
        `kit.py artifact post` of its own post; the kit's own status facts it sent (27, the 22-post burst included)
        pass, as the owner asked."""
        res = self.replay()
        refused = [(w, why) for w, why in res if why]
        self.assertEqual(len(refused), 4, [w["tool_input"].get("doc_id") for w, _ in refused])
        self.assertTrue(all(ALLOWED in why for _, why in refused))
        ids = {w["tool_input"].get("doc_id") for w, _ in refused if w["tool_name"] == "ArtifactData"}
        self.assertEqual(ids, self.HAND)
        self.assertEqual(sum(1 for w, _ in refused if w["tool_name"] == "Bash"), 1)
        facts = [w for w, why in res if not why and w["tool_name"] == "ArtifactData" and w["tool_input"].get("doc_id") != OWN
                 and "comments" not in w["tool_input"]["collection"]]
        self.assertEqual(len(facts), 27)
        burst = [why for w, why in res if "06:13:53" <= w["at"][11:19] <= "06:14:35"]
        self.assertEqual(burst, [None] * 22)

    def test_stress_I6_the_22_burst_written_by_hand_is_refused_22_of_22(self):
        """I6 stress: the same 22 posts written by hand are all refused, every way: the same fields inline, a file the
        kit never printed, a kit file carrying a field the facts never write, a kit file whose post the part (not the
        kit) changed last, a `set` in place of the update."""
        burst = [w for w in FIX["writes"] if "06:13:53" <= w["at"][11:19] <= "06:14:35"]
        self.assertEqual(len(burst), 22)
        fact = {"status": "landed on the trunk at 1234abcd", "landed": "1234abcd"}
        for w in burst:
            kit_w = self.as_kit_printed(w)["tool_input"]
            did = kit_w["doc_id"]
            inline = dict(kit_w, data=fact)
            inline.pop("file_path")
            self.assertIsNotNone(self.ad(**inline), did)
            self.assertIsNotNone(self.ad(**w["tool_input"]), did)             # BT2's own path: no kit file here
            body = os.path.join(self.root, ".kit", "run", "artifact", "out", "posts", "x-" + did + ".json")
            Path(body).write_text(json.dumps(dict(fact, body="rewritten by the part")))
            self.assertIsNotNone(self.ad(**dict(kit_w, file_path=body)), did)
            self.assertIsNotNone(self.ad(**dict(kit_w, action="set")), did)
            self.actor(did, "cse_bt2 (claude-web)")
            self.assertIsNotNone(self.ad(**kit_w), did)
        self.assertEqual(sum(1 for _, why in self.replay(kit_printed=False) if why), 31)

    def test_stress_I6_bt2_own_writes_all_pass(self):
        """I6 stress: everything BT2 wrote of its own passes: its post's 6 updates, the 2 comments it created under its
        post (ArtifactData and the local copies by board_cli)."""
        res = self.replay()
        own = [(w, why) for w, why in res if not why and (w["tool_input"].get("doc_id") == OWN or
                                                           "comments" in w["tool_input"].get("collection", "") or
                                                           w["tool_name"] == "Bash")]
        self.assertEqual(len(own), len(FIX["writes"]) - 4 - 27)
        for w, _ in own:
            ti = w["tool_input"]
            if w["tool_name"] == "ArtifactData":
                self.assertTrue(ti.get("doc_id") == OWN or (ti.get("data") or {}).get("post_id") == OWN, ti)
            else:
                self.assertIn("bt2-", ti["command"])
        self.assertEqual(len([w for w, _ in own if w["tool_input"].get("doc_id") == OWN]), 6)

    # ---- I8: the owner, 07:36 (through the orchestrator): "board_cli set (whole doc) by a part is refused"
    def test_I8_board_cli_set_of_a_whole_post_is_refused_even_its_own(self):
        """I8: `board_cli.py set posts <its own post>` (a whole document over what others wrote) is refused for a part;
        `update` of its own post passes."""
        why = self.sh("python3 -I .kit/board_cli.py set posts %s --data '{\"title\": \"x\"}'" % OWN)
        self.assertIsNotNone(why)
        self.assertIn("whole post", why)
        self.assertIn(ALLOWED, why)
        self.assertIsNone(self.sh("python3 -I .kit/board_cli.py update posts %s --data '{\"lead\": \"x\"}'" % OWN))

    def test_stress_I8_set_by_path_variable_or_file_is_refused_and_text_is_not(self):
        """I8 stress: the set run by its path, with a --file, after `cd`, in a loop, is refused; a heredoc or an echo
        that only quotes the words is no write."""
        for cmd in ("./.kit/board_cli.py set posts %s --file /tmp/p.json" % OWN,
                    "cd /home/user/board && python3 .kit/board_cli.py set posts %s --file p.json" % OWN,
                    "for p in %s; do python3 -I .kit/board_cli.py set posts $p --data '{}'; done" % OWN,
                    "/usr/bin/python3 -I /home/user/board/.kit/board_cli.py set posts %s --data '{}'" % OWN):
            self.assertIsNotNone(self.sh(cmd), cmd)
        for cmd in ("python3 - <<'EOF'\nprint('a part: `board_cli.py set posts x` is refused')\nEOF",
                    "echo 'never run `board_cli.py set posts %s`'" % OWN):
            self.assertIsNone(self.sh(cmd), cmd)


if __name__ == "__main__":
    unittest.main()
