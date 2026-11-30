"""CL79: the stop check (`kit.py artifact status`), `artifact_unsent` and `artifact push` count only what THIS session wrote.

Review CR-cl73-posthoc: CL73's `_written_here()` took any write to the local board after the mark as "written here":
another session's write, the server's own card rebuild (F41) and a reseed from git all counted, so the 300-document
block came back. The one rule now is `kit.change_is_mine`: a change in the board's changes log whose actor carries this
session's id (the X-Kit-Actor board_cli and kit.py send). Each test names the intent case it covers (I1..I6).

Run via: python3 -m unittest tests.test_cl79_stop_counts_mine -v
"""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_handoff import ROOT, TOKEN, api_req, kit  # noqa: E402

POST = "cl79-x"
SEEDED = 20       # the owner's 300 run in test_cl73 (its owner case); 20 keeps this suite fast
ME = "cl79-me"
OTHER = "cl79-other"

# the board server, plus a stdin line of [[collection, id, data], ...] that the server itself writes (store.set_doc on
# its main thread, no request: actor ''), exactly as seed_from_mirror seeds or reseeds from git
BOOT_SEED = (
    "import sys, json, threading\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "from board_server import start_server\n"
    "s, store = start_server(sys.argv[2], port=0, token='test-only')\n"
    "print(s.server_port, flush=True)\n"
    "threading.Thread(target=s.serve_forever, daemon=True).start()\n"
    "for line in sys.stdin:\n"
    "    for coll, did, data in json.loads(line):\n"
    "        store.set_doc(coll, did, data)\n"
    "    print('ok', flush=True)\n"
)


class StopCountsMine(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.tmp = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        (self.tmp / "proj").mkdir()
        self.proc = subprocess.Popen([sys.executable, "-I", "-c", BOOT_SEED, str(ROOT / "kit" / "board"),
                                      str(self.tmp / "proj")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        stack.callback(lambda: (self.proc.stdin.close(), self.proc.terminate(), self.proc.wait(timeout=60),
                                self.proc.stdout.close()))
        self.url = "http://127.0.0.1:" + self.proc.stdout.readline().strip()
        self.art = self.tmp / "art"
        env = {"KIT_ARTIFACT_DIR": str(self.art), "KIT_ARTIFACT_PREFIX": "", "KIT_BOARD_URL": self.url}
        for k in kit.ACTOR_ENV:
            env[k] = None                  # this session is ME, whatever session runs the tests
        env["KIT_ACTOR"] = ME
        for k, v in env.items():
            old = os.environ.get(k)
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
            self.addCleanup(lambda k=k, old=old: os.environ.pop(k, None) if old is None else os.environ.__setitem__(k, old))
        # the git seed (board-mirror), written by the server at its start: 300 posts and a comment
        self.seed({"title": "old", "updated_at": "2026-11-20T00:00:00Z"})

    # --- writers -----------------------------------------------------------------------------------------------
    def seed(self, data, n=SEEDED):
        """The server writes the seeded posts and their comment itself (a seed or a reseed from git)."""
        w = [["posts", "old-%03d" % i, dict(data, title="%s %d" % (data["title"], i))] for i in range(n)]
        w.append(["comments", "old-c", {"post_id": "old-001", "text": data["title"], "created_at": data["updated_at"]}])
        # and one under this session's post: in a part's read scope, so only the rule keeps it out
        w.append(["comments", "seed-c", {"post_id": POST, "text": data["title"], "created_at": data["updated_at"]}])
        self.proc.stdin.write(json.dumps(w) + "\n")
        self.proc.stdin.flush()
        self.assertEqual(self.proc.stdout.readline().strip(), "ok")

    def mine(self, path, data):
        return api_req(self.url, "doc/" + path, {"data": data}, TOKEN, "PUT", actor=ME)

    def other(self, path, data, actor=OTHER):
        return api_req(self.url, "doc/" + path, {"data": data}, TOKEN, "PUT", actor=actor)

    def remote(self, coll, did, data):
        d = self.art / "in" / coll
        d.mkdir(parents=True, exist_ok=True)
        (d / (did + ".json")).write_text(json.dumps(data))

    def status(self):
        return kit.artifact_unsent(url=self.url, token=TOKEN)["changed"]

    def pushed(self, **kw):
        r = kit.artifact_push(url=self.url, token=TOKEN, **kw)
        return [(e["collection"], e["doc_id"]) for p in r["batches"] for e in json.loads(Path(p).read_text())], r

    def load_post(self):
        """The part's turn 1: `pull --post`, the Artifact's copy of its post loaded."""
        kit.artifact_pull(post=POST)
        post = {"title": "CL79", "status": "in progress", "updated_at": "2026-11-29T01:00:00Z"}
        self.remote("posts", POST, post)
        kit.artifact_load(url=self.url, token=TOKEN, versions=["posts/%s=2" % POST])
        return post

    def load_all(self):
        """A whole-copy load (an orchestrator's, no `--post`): every document is in scope, only the rule decides."""
        post = {"title": "CL79", "status": "in progress", "updated_at": "2026-11-29T01:00:00Z"}
        self.remote("posts", POST, post)
        kit.artifact_load(url=self.url, token=TOKEN)
        return post

    def changes(self):
        return api_req(self.url, "changes?since=0&limit=5000", None, TOKEN)["changes"]

    # --- I1: the owner's case ----------------------------------------------------------------------------------
    def test_I1_seeded_pull_one_edit_it_counts_one(self):
        """I1: the seeded posts from git, pull one, edit it: 0 then 1, and the push sends only that post."""
        post = self.load_post()
        self.assertEqual(self.status(), 0)
        self.mine("posts/" + POST, dict(post, body="done", updated_at="2026-11-29T02:00:00Z"))
        self.assertEqual(self.status(), 1)
        got, _ = self.pushed()
        self.assertEqual(got, [("posts", POST)])

    def test_stress_I1_sent_then_another_writes_it(self):
        """stress I1: edit, push, sent -> 0; another session then edits the same post -> still 0 (the old write of
        this session is not kept against it); this session edits it again -> 1."""
        post = self.load_post()
        self.mine("posts/" + POST, dict(post, body="v1", updated_at="2026-11-29T02:00:00Z"))
        got, r = self.pushed()
        self.assertEqual(got, [("posts", POST)])
        for b in r["batches"]:
            kit.artifact_sent(b)
        self.assertEqual(self.status(), 0)
        self.other("posts/" + POST, dict(post, body="theirs", updated_at="2026-11-29T03:00:00Z"))
        self.assertEqual(self.status(), 0)
        self.mine("posts/" + POST, dict(post, body="v2", updated_at="2026-11-29T04:00:00Z"))
        self.assertEqual(self.status(), 1)

    # --- I2: another writer --------------------------------------------------------------------------------------
    def test_I2_another_writer_after_the_mark_counts_zero(self):
        """I2: after the mark, another session adds a post and a comment and edits this session's post: 0, and the
        push sends none of it."""
        post = self.load_post()
        self.other("posts/theirs", {"title": "another step", "updated_at": "2026-11-29T02:00:00Z"})
        self.other("comments/theirs-c", {"post_id": POST, "text": "a comment", "created_at": "2026-11-29T02:00:00Z"})
        self.other("posts/" + POST, dict(post, body="theirs", updated_at="2026-11-29T02:30:00Z"))
        self.assertEqual(self.status(), 0)
        got, _ = self.pushed()
        self.assertEqual(got, [])
        out = subprocess.run([sys.executable, "-I", str(ROOT / "scripts" / "kit.py"), "artifact", "status",
                              "--board-url", self.url, "--token", TOKEN], capture_output=True, text=True,
                             env=dict(os.environ))
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)       # the Stop is not blocked

    def test_stress_I2_look_alike_ids_and_a_shared_post(self):
        """stress I2: writers whose id is a prefix, a suffix or a case variant of this session's count 0; one write of
        this session among theirs counts 1."""
        post = self.load_all()
        for i, who in enumerate((ME[:-1], ME + "x", ME.upper(), "x" + ME, "")):
            self.other("posts/look-%d" % i, {"title": who, "updated_at": "2026-11-29T02:00:00Z"}, actor=who)
        self.assertEqual(self.status(), 0)
        self.mine("comments/mine-c", {"post_id": POST, "text": "mine", "created_at": "2026-11-29T02:10:00Z"})
        self.other("posts/" + POST, dict(post, body="theirs", updated_at="2026-11-29T02:20:00Z"))
        self.assertEqual(self.status(), 1)
        got, _ = self.pushed()
        self.assertEqual(got, [("comments", "mine-c")])

    # --- I3: a reseed --------------------------------------------------------------------------------------------
    def test_I3_reseed_after_the_mark_counts_zero(self):
        """I3: the seeded posts written again by the server after the mark (a reseed from git): 0."""
        post = self.load_post()
        self.seed({"title": "newer from git", "updated_at": "2026-11-29T05:00:00Z"})
        self.assertEqual(self.status(), 0)
        self.mine("posts/" + POST, dict(post, body="done", updated_at="2026-11-29T06:00:00Z"))
        self.assertEqual(self.status(), 1)

    def test_stress_I3_reseed_over_posts_read_from_the_artifact(self):
        """stress I3: the seeded posts were read from the Artifact (each has a base), then a reseed brings other data
        over all of them: 0 (CL73's base != data counted each), and the push sends none."""
        for i in range(SEEDED):
            self.remote("posts", "old-%03d" % i, {"title": "old %d" % i, "updated_at": "2026-11-20T00:00:00Z"})
        kit.artifact_load(url=self.url, token=TOKEN)
        self.seed({"title": "reseeded", "updated_at": "2026-11-29T05:00:00Z"})
        self.assertEqual(self.status(), 0)
        got, _ = self.pushed()
        self.assertEqual(got, [])

    # --- I4: the server's card rebuild ---------------------------------------------------------------------------
    def test_I4_card_rebuild_counts_zero(self):
        """I4: another session's post on a train makes the server rebuild _dashboard/_trains (op auto_links): 0."""
        self.load_all()
        self.other("posts/train-step", {"title": "a step", "part": "CL900", "train": "board-data", "column": "doing",
                                        "status": "in progress", "updated_at": "2026-11-29T02:00:00Z"})
        rebuilt = [c for c in self.changes() if c["op"] == "auto_links"]
        self.assertTrue(rebuilt, "the server rebuilt no card: the case is not exercised")
        self.assertEqual(self.status(), 0)
        got, _ = self.pushed()
        self.assertEqual(got, [])

    def test_stress_I4_own_post_on_a_train_counts_only_the_post(self):
        """stress I4: this session's own post on a train: the server's card rebuild in the same request is not this
        session's, so 1 (the post), and a card this session writes with the Artifact's rows alone is 0 (F41)."""
        self.remote("posts", "_dashboard", {"title": "Where we are", "updated_at": "2026-11-29T00:00:00Z", "rows": []})
        post = self.load_all()
        self.mine("posts/_dashboard", {"title": "Where we are", "updated_at": "2026-11-29T09:00:00Z", "rows": []})
        self.assertEqual(self.status(), 0)
        self.mine("posts/" + POST, dict(post, part="CL79", train="board-data", updated_at="2026-11-29T02:00:00Z"))
        mine_cards = [c for c in self.changes() if c["doc_id"] in kit.GENERATED_CARDS and c["op"] == "auto_links"]
        self.assertTrue(mine_cards, "no card rebuild in this session's own request: the case is not exercised")
        self.assertEqual(self.status(), 1)
        got, r = self.pushed()          # a whole-copy load names no version: the post waits for its pin, the cards never
        self.assertEqual((got, r["need_pin"]), ([], ["posts/" + POST]))

    # --- I5: a kit command's write -------------------------------------------------------------------------------
    def test_I5_a_kit_command_write_counts(self):
        """I5: a kit command of this session (kit.py's own board request, as form/sub/checkpoint write) counts 1."""
        post = self.load_post()
        kit._board_request(self.url, "doc/posts/" + POST, {"data": dict(post, body="by kit")}, token=TOKEN, method="PUT")
        self.assertEqual(self.status(), 1)

    def test_stress_I5_kit_of_another_session_counts_zero(self):
        """stress I5: kit.py run by another session (its own KIT_ACTOR) writes this post: 0 here."""
        post = self.load_post()
        code = ("import sys, json; sys.path.insert(0, sys.argv[1]); import kit; "
                "kit._board_request(sys.argv[2], 'doc/posts/%s', {'data': json.loads(sys.argv[3])}, token=sys.argv[4], "
                "method='PUT')" % POST)
        env = dict(os.environ, KIT_ACTOR=OTHER)
        subprocess.run([sys.executable, "-I", "-c", code, str(ROOT / "scripts"), self.url,
                        json.dumps(dict(post, body="theirs")), TOKEN], check=True, env=env)
        self.assertEqual(self.status(), 0)

    # --- I6: unlabelled writes -----------------------------------------------------------------------------------
    def test_I6_unlabelled_page_write_is_not_this_sessions(self):
        """I6 [outside]: the page's write (no session id) is not a session's that has one: 0."""
        self.load_all()
        self.other("posts/from-page", {"title": "owner on the page", "updated_at": "2026-11-29T02:00:00Z"}, actor="")
        self.assertEqual(self.status(), 0)

    def test_stress_I6_a_session_with_no_id_owns_unlabelled_writes(self):
        """stress I6: a session with no id at all owns only unlabelled writes (as before CL79), never a labelled one."""
        os.environ.pop("KIT_ACTOR", None)
        self.assertEqual(kit.session_actor(), "")
        self.load_all()
        self.other("posts/labelled", {"title": "another session", "updated_at": "2026-11-29T02:00:00Z"})
        self.assertEqual(self.status(), 0)
        self.other("posts/unlabelled", {"title": "this one", "updated_at": "2026-11-29T02:00:00Z"}, actor="")
        self.assertEqual(self.status(), 1)

    def test_seeded_load_one_post_edit_it_counts_one(self):
        """The owner's case at full size (moved from CL73's suite): 300 posts seeded from git by the server, `pull
        --post` one, the 300 and the comment under the post reseeded after the mark: 0; edit the one: 1, and the push
        sends only it. Fails when `_counts_as_changed` goes back to `base != data`."""
        self.seed({"title": "old", "updated_at": "2026-11-20T00:00:00Z"}, n=300)
        post = self.load_post()
        self.assertEqual(self.status(), 0)
        self.seed({"title": "newer from git", "updated_at": "2026-11-29T05:00:00Z"}, n=300)
        self.assertEqual(self.status(), 0)
        self.mine("posts/" + POST, dict(post, body="done", updated_at="2026-11-29T06:00:00Z"))
        self.assertEqual(self.status(), 1)
        got, _ = self.pushed()
        self.assertEqual(got, [("posts", POST)])

    def test_f42_live_kit_docs_never_blind_set_without_version(self):
        """F42 (moved from CL73's suite): a doc already listed in live kit_docs/_index.docs with unknown local version
        goes to need_pin, never a blind set without if_version; untouched git-seeded posts never trigger doc mirroring."""
        kit.artifact_pull(post=POST)
        post = {"title": "CL73", "body": "Read `README.md`.", "updated_at": "2026-11-27T01:00:00Z"}
        self.remote("posts", POST, post)
        self.remote("kit_docs", "_index", {"docs": [{"path": "README.md"}], "assets": {}})
        kit.artifact_load(url=self.url, token=TOKEN, versions=["posts/%s=2" % POST])
        self.remote("kit_docs", "_index", {"docs": [{"path": "README.md"}], "assets": {}})
        r = kit.artifact_push(url=self.url, token=TOKEN)
        writes = [e for p in r["batches"] for e in json.loads(Path(p).read_text())]
        blind_kit_docs = [e for e in writes if e["collection"].endswith("kit_docs") and "if_version" not in e]
        self.assertEqual(blind_kit_docs, [], writes)
        self.assertIn("kit_docs/README.md", r["need_pin"])

    def test_change_is_mine_rule(self):
        """The one rule, on its own: ops and actors."""
        rule = kit.change_is_mine
        self.assertTrue(rule({"op": "set", "actor": "owner (%s)" % ME}, ME))
        self.assertTrue(rule({"op": "update", "actor": "owner (%s)" % ME}, ME))
        self.assertTrue(rule({"op": "str_replace", "actor": "owner (%s)" % ME}, ME))
        self.assertFalse(rule({"op": "auto_links", "actor": "owner (%s)" % ME}, ME))     # the server's card rebuild
        self.assertFalse(rule({"op": "delete", "actor": "owner (%s)" % ME}, ME))
        self.assertFalse(rule({"op": "set", "actor": ""}, ME))                           # a seed from git
        self.assertFalse(rule({"op": "set", "actor": ""}, ""))
        self.assertFalse(rule({"op": "set", "actor": "owner (%s)" % OTHER}, ME))
        self.assertFalse(rule({"op": "set", "actor": "owner"}, ME))
        self.assertTrue(rule({"op": "set", "actor": "owner"}, ""))


if __name__ == "__main__":
    unittest.main()
