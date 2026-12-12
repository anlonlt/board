"""M16: the orchestrator's repeated errors (ledger theme `orchestrator-error`: F27-F32, F44, F45) are kit refusals, each
replayed on a fixture board (a real board server, the real board_cli.py and kit.py):

- I1 (F32, F45): an update to a guessed post id, or a second post for one step, is refused; a real post still takes it.
- I2 (F27): `step new` whose words name an open step without `--after` is refused, the step named.
- I3 (F28): a non-empty `real_project` replaced by another result is refused unless the write says why.
- I4 (F30, F44): resume lists the steps an orchestrator said it would add and did not.
- I5 (F31): a successor orchestrator launched with no source_url is refused; handover's call carries one.
- I6 (F29): an orchestrator's reply under another orchestrator's post is refused until it claims it.
- I9 (piece 5): the owner's corrections of the orchestrator are written to the ledger, his words quoted.
- I10 (piece 6): board calls, reruns and re-reads past a limit are said once per turn, and written to the ledger.

Run via: python3 -m unittest tests.test_m16_orchestrator_errors -v
"""
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_handoff import ROOT, TOKEN, api_req  # noqa: E402

BOOT = ("import sys; sys.path.insert(0, sys.argv[1])\nfrom board_server import start_server\n"
        "s, store = start_server(sys.argv[2], port=0, token='%s')\nprint(s.server_port, flush=True)\ns.serve_forever()\n" % TOKEN)


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, str(ROOT / rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _Missing:
    """A module this step adds or changes that is not there (the work reverted): each test that uses it fails on its
    own, instead of the whole file failing to import and no test running."""
    def __init__(self, rel, err):
        self.rel, self.err = rel, err

    def __getattr__(self, k):
        raise AssertionError("%s has no %s (%s)" % (self.rel, k, self.err))


def load_or_missing(name, rel):
    try:
        return load(name, rel)
    except Exception as e:  # noqa: BLE001
        return _Missing(rel, e)


g = load("pg_m16", "kit/board/post_gate.py")
sys.path.insert(0, str(ROOT / "kit" / "hooks"))
sig = load_or_missing("sig_m16", "kit/hooks/observe_rules.py")
guard = load("guard_m16", "kit/hooks/guard.py")
hand = load("hand_m16", "kit/handover.py")
K = load("kit_m16", "scripts/kit.py")

# the owner's corrections of the orchestrator, his words as quoted on this post, its train and the ledger (2026-11-27..30)
CORRECTIONS = [
    "Why did I have to fucking tell you ?",
    "Isn't everything suppose to be marked automatically????",
    "Where is the dumb fuck agents punishment part ?",
    "Shouldn't you be aware of when your wasting away tokens and surface it ???????",
    "Isn't that literally a fucking failure if a session needs to redo stuff and waste tokens because of some stupid shit?",
    "Why are you taking over antigravity orchestrator messages?",
    "Why was there a handover instead of it just asking you to run the resume command?",
    "a part should never have to redo stuff",
]
PLAIN = ["Launch M16.", "Thanks", "ok go", "What is the status of CL80?", "Plan a step for the map readers.",
         "How does the ledger count fixes?", "Merge it when the review passes.", "thank you!"]



def answered(root):
    """NR1: a transcript where the session has spoken, so the next prompt is a turn after its message."""
    tp = os.path.join(root, "transcript.jsonl")
    with open(tp, "w", encoding="utf-8") as fh:
        fh.write('{"type": "assistant", "message": {"content": [{"type": "text", "text": "Done."}]}}\n')
    return tp


class Board(unittest.TestCase):
    """A fixture board: a temp project with the kit's scripts and a real board server."""

    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.d = Path(self.t.name)
        (self.d / ".kit").mkdir()
        for rel in ("kit/board/board_cli.py", "kit/board/post_gate.py", "kit/board/board_token.py", "scripts/kit.py"):
            shutil.copy(str(ROOT / rel), str(self.d / ".kit" / Path(rel).name))
        shutil.copytree(str(ROOT / "kit" / "kitcore"), str(self.d / ".kit" / "kitcore"), dirs_exist_ok=True)   # P3.4
        (self.d / ".kit" / "config.json").write_text(json.dumps({"project": "D", "kit": {"review": {"auto": "off"}}}))
        env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "KIT_", "AGY"))}
        for a in (["init", "-q", "-b", "main"], ["commit", "-q", "--allow-empty", "-m", "1"]):
            subprocess.run(["git", "-C", str(self.d), "-c", "user.name=t", "-c", "user.email=t@t"] + a, check=True, capture_output=True)
        self.srv = subprocess.Popen([sys.executable, "-I", "-c", BOOT, str(ROOT / "kit" / "board"), str(self.d / ".kit" / "board_data")],
                                    stdout=subprocess.PIPE, text=True, env=env)
        self.addCleanup(lambda: (self.srv.kill(), self.srv.wait(), self.srv.stdout.close()))
        self.url = "http://127.0.0.1:%s" % self.srv.stdout.readline().strip()
        self.env = dict(env, KIT_BOARD_URL=self.url, KIT_BOARD_TOKEN=TOKEN, KIT_NO_LAUNCH="1")
        self.assertEqual(self.run_("kit.py", "trains", "new", "t", "--goal", "the fixture's steps").returncode, 0)

    def run_(self, script, *a, env=None):
        return subprocess.run([sys.executable, "-I", str(self.d / ".kit" / script)] + list(a), capture_output=True, text=True,
                              env=dict(self.env, **(env or {})), cwd=str(self.d), timeout=120)

    def cli(self, *a, env=None):
        return self.run_("board_cli.py", *a, env=env)

    def put(self, coll, i, d):                                    # the page's (or a git copy's) way, past board_cli
        api_req(self.url, "db/%s/%s" % (coll, i), {"data": d}, token=TOKEN, method="PUT", gate="copy")

    def doc(self, coll, i):
        r = json.loads(self.cli("get", coll, i).stdout)
        return r.get("data") if r.get("exists", True) else None

    def ids(self):
        return sorted(d["id"] for d in json.loads(self.cli("list", "posts", "--limit", "500").stdout)["docs"])


class I1StrayIds(Board):
    STEP = {"title": "CL78 the step", "train": "t", "part": "CL78", "column": "info", "status": "in progress"}

    def setUp(self):
        super().setUp()
        self.put("posts", "cl78-the-step", self.STEP)

    def test_I1_update_to_a_guessed_id_is_refused(self):
        before = self.ids()
        r = self.cli("update", "posts", "cl78-the-step-a", "--data", json.dumps({"status": "complete"}))
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("no post cl78-the-step-a", r.stderr)
        self.assertIn("nearest: cl78-the-step", r.stderr)
        self.assertEqual(self.ids(), before)                          # no stray post made

    def test_I1_second_post_for_a_step_is_refused(self):
        r = self.cli("set", "posts", "cl78-the-step-second", "--data", json.dumps(dict(self.STEP, title="again")))
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("already has its post cl78-the-step", r.stderr)
        self.assertNotIn("cl78-the-step-second", self.ids())

    def test_I1_update_to_a_real_post_goes_through(self):
        self.assertEqual(self.cli("update", "posts", "cl78-the-step", "--data", json.dumps({"body": "more"})).returncode, 0)
        self.assertEqual(self.doc("posts", "cl78-the-step")["body"], "more")
        # a new post that is no second copy of a step is still a plain set
        self.assertEqual(self.cli("set", "posts", "news-1", "--data", json.dumps({"title": "news"})).returncode, 0)

    def test_stress_I1_batch_update_and_suffix_forms_are_refused(self):
        r = self.cli("batch", "--data", json.dumps([{"op": "update", "collection": "posts", "doc_id": "cl78-the-step-2",
                                                     "data": {"status": "planned"}}]))
        self.assertEqual(r.returncode, 2, r.stderr)
        for guess in ("cl78-the-step-b", "cl78-the-steps", "CL78"):
            r = self.cli("update", "posts", guess, "--data", json.dumps({"status": "x"}))
            self.assertEqual(r.returncode, 2, (guess, r.stderr))
        # a removed post's train and part are free again: step new's own set after a drop is no stray
        self.put("posts", "cl78-the-step", dict(self.STEP, removed=True))
        self.assertEqual(self.cli("set", "posts", "cl78-new", "--data", json.dumps(self.STEP)).returncode, 0)
        self.assertIn("cl78-the-step", self.ids())


class I2After(Board):
    def step(self, part, task, *extra):
        return self.run_("kit.py", "step", "new", "--train", "t", "--part", part, "--title", "the work", "--task", task, *extra)

    def setUp(self):
        super().setUp()
        self.put("posts", "m14-the-ledger-verdicts", {"title": "verdicts", "train": "t", "part": "M14", "status": "in progress", "column": "info"})
        self.put("posts", "m9-the-map", {"title": "map", "train": "t", "part": "M9", "status": "complete", "column": "done"})

    def test_I2_a_task_naming_a_running_step_without_after_is_refused(self):
        r = self.step("CL75", "Show the review verdicts per role from M14's numbers.")
        self.assertEqual(r.returncode, 1, r.stdout)
        res = json.loads(r.stdout)
        self.assertEqual([x["part"] for x in res["after_missing"]], ["M14"])
        self.assertIn("--after M14", res["error"])
        self.assertNotIn("cl75", " ".join(self.ids()))

    def test_I2_after_or_a_reason_lets_it_through(self):
        r = self.step("CL75", "Show the review verdicts per role from M14's numbers.", "--after", "M14")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(self.doc("posts", json.loads(r.stdout)["post"])["after"], ["M14"])
        r = self.step("CL76", "Unlike M14, count the clerk's turns.", "--no-after", "it only contrasts with M14")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(self.doc("posts", json.loads(r.stdout)["post"])["not_after"]["steps"], ["M14"])

    def test_I2_a_finished_step_or_its_own_part_is_not_flagged(self):
        self.assertEqual(self.step("CL77", "Read the map M9 drew.").returncode, 0)
        self.assertEqual(self.step("M15", "M15 counts its own runs.").returncode, 0)

    def test_stress_I2_post_id_and_look_alike_parts(self):
        r = self.step("CL80", "Build on m14-the-ledger-verdicts and its found_new field.")
        self.assertEqual(r.returncode, 1, r.stdout)                   # the post id names it too
        self.put("posts", "m1-x", {"title": "x", "train": "t", "part": "M1", "status": "in progress", "column": "info"})
        r = self.step("CL81", "Count CL140 and the rows of M140.")        # neither M1 nor M14
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertEqual(K._queue_order.after_missing({"a": {"train": "t", "part": "M1", "status": "in progress"}}, "the M1-data table", "Z1"),
                         [{"post": "a", "part": "M1", "state": "running"}])


class I3RealProject(Board):
    BROKEN = {"project": "harmonize", "command": "kit.py compact", "output": "BROKEN ON HARMONIZE: story checker red"}
    LIGHT = {"project": "harmonize", "command": "kit.py resume", "output": "no regression"}

    def setUp(self):
        super().setUp()
        self.put("posts", "cl60-x", {"title": "x", "train": "t", "part": "CL60", "status": "in progress", "real_project": self.BROKEN})

    def upd(self, d):
        return self.cli("update", "posts", "cl60-x", "--data", json.dumps(d))

    def test_I3_overwriting_a_real_run_is_refused(self):
        r = self.upd({"real_project": self.LIGHT})
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("already holds a real-project run", r.stderr)
        self.assertEqual(self.doc("posts", "cl60-x")["real_project"], self.BROKEN)

    def test_I3_with_a_reason_or_added_next_to_it_goes_through(self):
        self.assertEqual(self.upd({"real_project": [self.BROKEN, self.LIGHT]}).returncode, 0)
        self.assertEqual(self.upd({"real_project": self.LIGHT, "real_project_why": "the fix landed; rerun green"}).returncode, 0)
        self.assertEqual(self.doc("posts", "cl60-x")["real_project"], self.LIGHT)
        self.put("posts", "cl61-y", {"title": "y", "train": "t", "part": "CL61"})
        self.assertEqual(self.cli("update", "posts", "cl61-y", "--data", json.dumps({"real_project": self.LIGHT})).returncode, 0)

    def test_stress_I3_whole_set_and_batch_cannot_drop_it(self):
        old = self.doc("posts", "cl60-x")
        r = self.cli("set", "posts", "cl60-x", "--data", json.dumps(dict(old, real_project=dict(self.BROKEN, output="ok"))))
        self.assertEqual(r.returncode, 2, r.stderr)
        r = self.cli("batch", "--data", json.dumps([{"op": "update", "collection": "posts", "doc_id": "cl60-x",
                                                     "data": {"real_project": []}}]))
        self.assertEqual(r.returncode, 2, r.stderr)
        # the same run written again (a form's whole resend) passes; an old reason does not cover a new overwrite
        self.assertEqual(self.upd({"real_project": [self.BROKEN]}).returncode, 0)
        self.assertIsNotNone(g.check_real_project("p", {"real_project": self.LIGHT},
                                                  {"real_project": self.BROKEN, "real_project_why": "an older one"}))


def _z(minutes):
    return datetime(2026, 11, 30, 3, minutes, tzinfo=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


NOW = datetime(2026, 11, 30, 6, 0, tzinfo=timezone.utc)


class I4Promised(unittest.TestCase):
    def test_I4_a_promised_step_not_added_is_listed(self):
        comments = {"c1": {"post_id": "_orchestrator", "from": "orchestrator", "created_at": _z(1),
                           "text": "Good catch. I'll add a review-scope step so each review reads only its step's diff."},
                    "c2": {"post_id": "cl79-x", "from": "orchestrator", "created_at": _z(2), "text": "I will plan CL80 next."}}
        rows = K._sessions.promised_steps({}, comments, now=NOW)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1]["parts"], ["CL80"])
        lines = K._sessions.promised_lines({}, comments, now=NOW)
        self.assertIn("## Steps you said you would add, not on the board (2)", lines)
        self.assertTrue(any("review-scope" in x for x in lines))

    def test_I4_it_drops_once_the_step_exists(self):
        comments = {"c1": {"post_id": "_orchestrator", "from": "orchestrator", "created_at": _z(1),
                           "text": "I'll add a review-scope step so each review reads only its step's diff."},
                    "c2": {"post_id": "x", "from": "orchestrator", "created_at": _z(2), "text": "I will plan CL80 next."}}
        posts = {"cl80-a": {"train": "t", "part": "CL80", "title": "intent cases", "created_at": _z(9)},
                 "cl81-b": {"train": "t", "part": "CL81", "title": "A review reads only its step's diff (review scope)",
                            "created_at": _z(5)}}
        self.assertEqual(K._sessions.promised_steps(posts, comments, now=NOW), [])

    def test_stress_I4_not_a_promise_or_not_its_own(self):
        comments = {"q": {"post_id": "x", "from": "orchestrator", "created_at": _z(1), "text": "`I'll add a step` is the old phrasing."},
                    "o": {"post_id": "x", "from": "owner", "created_at": _z(1), "text": "I will add a step for that myself."},
                    "k": {"post_id": "x", "from": "kit", "created_at": _z(1), "text": "I'll add a step for the map."},
                    "old": {"post_id": "x", "from": "orchestrator", "created_at": "2026-11-20T00:00:00Z", "text": "I'll add a step for X."},
                    "f": {"post_id": "x", "from": "orchestrator", "created_at": _z(3), "text": "Good gap: the ledger drops repeats."}}
        self.assertEqual(K._sessions.promised_steps({}, comments, now=NOW), [])
        # an old step with the same words does not answer a new promise; a removed step does not either
        posts = {"a": {"train": "t", "part": "CL1", "title": "review scope diff only", "created_at": "2026-11-01T00:00:00Z"},
                 "b": {"train": "t", "part": "CL80", "title": "x", "removed": True, "created_at": _z(9)}}
        comments = {"c": {"post_id": "x", "from": "orchestrator", "created_at": _z(1), "text": "I'll write a step: review scope, diff only."},
                    "d": {"post_id": "x", "from": "orchestrator", "created_at": _z(1), "text": "Proposing a step CL80 for it."}}
        self.assertEqual(len(K._sessions.promised_steps(posts, comments, now=NOW)), 2)


class I5SourceUrl(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.root = self.t.name
        os.makedirs(os.path.join(self.root, ".kit"))
        with open(os.path.join(self.root, ".kit", "config.json"), "w") as fh:
            json.dump({"kit": {"github": "https://github.com/acme/board"}}, fh)
        self.prompt = "Start as the orchestrator: read .kit/claude-cli/orchestrator.md and run resume."

    def test_I5_a_successor_without_source_url_is_refused(self):
        why = guard.launch_verdict({"prompt": self.prompt, "tags": ["orchestrator"]}, self.root)
        self.assertIn("no `source_url`", why or "")
        self.assertIn("acme/board", why)

    def test_I5_with_source_url_it_passes_and_handover_puts_it_in(self):
        self.assertIsNone(guard.launch_verdict({"prompt": self.prompt, "tags": ["orchestrator"],
                                                "source_url": "https://github.com/acme/board"}, self.root))
        self.assertEqual(hand.source_url({"kit": {"github": "https://github.com/acme/board"}}), "https://github.com/acme/board")

    def test_stress_I5_empty_source_and_proxy_remote(self):
        self.assertIsNotNone(guard.launch_verdict({"prompt": self.prompt, "tags": ["orchestrator"], "source_url": ""}, self.root))
        self.assertIsNotNone(guard.launch_verdict({"prompt": self.prompt, "tags": ["orchestrator"], "source_url": "   "}, self.root))
        cwd = os.getcwd()
        subprocess.run(["git", "init", "-q", self.root], check=True)
        subprocess.run(["git", "-C", self.root, "remote", "add", "origin", "http://local_proxy@127.0.0.1:1/git/acme/board"], check=True)
        try:
            os.chdir(self.root)
            self.assertEqual(hand.source_url({}), "https://github.com/acme/board")
        finally:
            os.chdir(cwd)


class I6OtherOrchestrator(Board):
    def setUp(self):
        super().setUp()
        self.put("posts", "m3-x", {"title": "x", "train": "t", "part": "M3", "column": "info", "orchestrator": "agy-orch-1"})
        self.put("posts", "m4-y", {"title": "y", "train": "t", "part": "M4", "column": "info"})
        self.put("posts", "_orchestrator", {"title": "o", "split": {"agy-orch-1": ["M4"]}})
        (self.d / ".kit" / "run" / "brief").mkdir(parents=True)   # P4.1b: the orchestrator read the board first
        (self.d / ".kit" / "run" / "brief" / "last").write_text("2026-12-09T00:00:00Z\n")
        for c in ("h1", "h2"):
            self.put("comments", c, {"post_id": "m3-x" if c == "h1" else "m4-y", "from": "owner", "text": "which one?",
                                     "created_at": "2026-11-27T03:00:00Z"})

    def reply(self, post, cid, me):
        return self.cli("reply", post, "--comment-id", cid, "--from", "orchestrator", "--text", "Done.",
                        env={"KIT_SESSION_ID": me} if me else {})

    def test_I6_a_reply_under_another_orchestrators_post_is_refused(self):
        r = self.reply("m3-x", "h1", "session_web4")
        self.assertEqual(r.returncode, 2, r.stderr)
        self.assertIn("agy-orch-1", r.stderr)
        self.assertFalse(self.doc("comments", "h1").get("read"))      # not marked read either

    def test_I6_its_own_or_claimed_post_passes(self):
        self.assertEqual(self.reply("m3-x", "h1", "agy-orch-1").returncode, 0)
        self.put("posts", "m3-x", {"title": "x", "train": "t", "part": "M3", "column": "info", "orchestrator": "session_web4"})
        self.assertEqual(self.reply("m3-x", "h1", "session_web4").returncode, 0)

    def test_stress_I6_split_owner_and_no_id(self):
        r = self.reply("m4-y", "h2", "session_web4")
        self.assertEqual(r.returncode, 2, r.stderr)                   # the split on _orchestrator gives M4 to agy
        self.assertEqual(self.reply("m4-y", "h2", "").returncode, 0)  # no id here: never judged on a guess
        self.assertEqual(g.other_owner("m4-y", {"part": "M4"}, {"split": {"session_web4": ["M4"]}}, "session_web4"), "")


class I9Corrections(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.root = self.t.name
        os.makedirs(os.path.join(self.root, ".kit"))
        os.makedirs(os.path.join(self.root, ".board", "memory"))
        old = {k: os.environ.get(k) for k in ("KIT_ROLE", "KIT_SIGNAL_DIR", "HARMONIZE_ROLE")}
        self.addCleanup(lambda: [os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v) for k, v in old.items()])
        os.environ.pop("HARMONIZE_ROLE", None)
        os.environ["KIT_SIGNAL_DIR"] = self.root
        self.led = load("led_m16", "kit/ledger.py")

    def entries(self):
        return [e for e in self.led.load_entries(os.path.join(self.root, ".board", "memory")) if e.get("theme") == "orchestrator-error"]

    def say(self, prompt, sid="s1"):
        return sig.on_prompt({"hook_event_name": "UserPromptSubmit", "prompt": prompt, "session_id": sid, "cwd": self.root,
                              "transcript_path": answered(self.root)})

    def test_I9_his_eight_corrections_give_eight_entries(self):
        """Each of his eight corrections is recorded with his words; EM5: one live entry for the theme (the latest), the
        seven earlier wordings in the archive, each pointing to it."""
        os.environ["KIT_ROLE"] = "orchestrator"
        for p in CORRECTIONS:
            self.say(p)
        es = self.entries()
        old = [e for e in self.led.load_archive(os.path.join(self.root, ".board", "memory")) if e.get("theme") == "orchestrator-error"]
        self.assertEqual(len(es), 1, [e.get("summary") for e in es])
        self.assertEqual(len(old), 7)
        self.assertEqual(sorted(e.get("quote") for e in es + old), sorted(CORRECTIONS))
        self.assertTrue(all(e.get("replaced_by") == es[0]["id"] for e in old))
        self.assertTrue(all("session s1" in str(e.get("source")) for e in es + old))

    def test_I9_a_plain_order_or_thanks_is_a_row_too(self):
        """NR1: no word decides; a plain order is his turn after the message, the reader judges it corrects nothing."""
        os.environ["KIT_ROLE"] = "orchestrator"
        for p in PLAIN:
            self.say(p)
        es = self.entries()
        self.assertEqual(len(es), 1, es)                     # EM5: one live row, the rest archived
        self.assertIn("turn after the orchestrator's message", es[0]["summary"])
        self.assertNotIn("corrected", es[0]["summary"])

    def test_stress_I9_his_first_prompt_follows_no_message(self):
        os.environ["KIT_ROLE"] = "orchestrator"
        sig.on_prompt({"hook_event_name": "UserPromptSubmit", "prompt": "Why did you skip it?", "session_id": "new",
                       "cwd": self.root})
        self.assertEqual(self.entries(), [])

    def test_stress_I9_not_typed_quoted_or_repeated(self):
        os.environ["KIT_ROLE"] = "orchestrator"
        self.say("Board comment from the owner on post m16: \"Why did you skip it?\"")
        self.say("[SYSTEM NOTIFICATION - NOT USER INPUT] why did you stop")
        self.say("<agent-message from=\"a1\">Why did you skip it?</agent-message>")
        self.assertEqual(self.entries(), [])
        self.say("Why did I have to tell you again?")
        self.say("Why did I have to tell you again?")
        self.assertEqual(len(self.entries()), 1)
        arch = self.led.load_archive(os.path.join(self.root, ".board", "memory"))
        self.assertEqual([e for e in arch if e.get("theme") == "orchestrator-error"], [], "said twice: one row")


class I10Waste(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.root = self.t.name
        os.makedirs(os.path.join(self.root, ".kit"))
        os.makedirs(os.path.join(self.root, ".board", "memory"))
        old = os.environ.get("KIT_SIGNAL_DIR")
        self.addCleanup(lambda: os.environ.pop("KIT_SIGNAL_DIR", None) if old is None else os.environ.__setitem__("KIT_SIGNAL_DIR", old))
        os.environ["KIT_SIGNAL_DIR"] = self.root
        self.led = load("led_m16w", "kit/ledger.py")
        sig.on_prompt({"prompt": "go", "session_id": "w", "cwd": self.root})

    def tool(self, name, ti):
        return sig.on_tool({"hook_event_name": "PostToolUse", "tool_name": name, "tool_input": ti, "session_id": "w", "cwd": self.root})

    def waste(self):
        return [e for e in self.led.load_entries(os.path.join(self.root, ".board", "memory")) if e.get("theme") == "token-waste"]

    def test_I10_past_six_board_calls_it_is_said_once(self):
        said = [self.tool("ArtifactData", {"action": "get", "collection": "repos/board/posts", "doc_id": "p%d" % i}) for i in range(9)]
        self.assertEqual([bool(x) for x in said], [False] * 6 + [True, False, False])
        self.assertIn("7 board calls", said[6])
        self.assertIn("Say the cost to the owner", said[6])
        self.assertEqual(len(self.waste()), 1)

    def test_I10_a_suite_three_times_and_a_reread_three_times(self):
        cmd = "cd /x && python3 scripts/run_all_tests.py --keep-going cl85 2>&1 | tail -5"
        said = [self.tool("Bash", {"command": cmd}) for _ in range(3)]
        self.assertEqual([bool(x) for x in said], [False, False, True])
        self.assertIn("run_all_tests.py --keep-going cl85", said[2])
        self.assertEqual(sig._keys({"tool_name": "Bash", "tool_input": {"command": "timeout 60 python3 -m unittest tests.test_a 2>&1 | tail"}}),
                         [("suite", "python3 -m unittest tests.test_a")])
        said = [self.tool("Read", {"file_path": "/x/kit.py"}) for _ in range(3)]
        self.assertTrue(said[2] and "read 3 times" in said[2])
        self.assertEqual(len(self.waste()), 2)

    def test_stress_I10_a_new_turn_resets_and_different_suites_do_not_add_up(self):
        for _ in range(6):
            self.assertEqual(self.tool("ArtifactData", {"action": "query", "collection": "c"}), "")
        sig.on_prompt({"prompt": "next", "session_id": "w", "cwd": self.root})
        self.assertEqual(self.tool("ArtifactData", {"action": "query", "collection": "c"}), "")   # 1 of the new turn
        for s in ("tests/test_a.py", "tests/test_b.py", "kit/board/test_page.js"):
            self.assertEqual(self.tool("Bash", {"command": "python3 -m unittest %s" % s}), "")
        self.assertEqual(self.tool("Bash", {"command": "git status"}), "")
        for _ in range(3):                                            # naming a test file is not running it
            self.assertEqual(self.tool("Bash", {"command": "sed -i s/a/b/ tests/test_x.py && git add tests/test_x.py"}), "")
        self.assertEqual(self.waste(), [])


class I11ReviewsActed(Board):
    """The owner's order (ledger kind redirect-not-acted, 3rd time): a review's finding is acted on before the
    orchestrator stops; resume lists them first."""
    SUG = "Launch one fix step for seen_record before any other board-data step."

    def setUp(self):
        super().setUp()
        now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.now = now
        self.put("posts", "cl79-x", {"title": "x", "train": "t", "part": "CL79", "column": "info", "status": "in progress"})
        self.put("comments", "CR-train-t-12", {"post_id": "cl79-x", "from": "consultant", "kind": "review", "verdict": "redirect",
                                               "suggestion": self.SUG, "text": "**redirect**: " + self.SUG, "created_at": now})

    def gate(self):
        return self.run_("kit.py", "queue", "--gate")

    def stop_hook(self):
        payload = {"hook_event_name": "Stop", "session_id": "o-%s" % os.path.basename(str(self.d)), "cwd": str(self.d),
                   "stop_hook_active": False}                         # its own session: the refusal is once per turn
        env = dict(self.env, KIT_ROLE="orchestrator")
        env.pop("HARMONIZE_ROLE", None)
        return subprocess.run([sys.executable, "-I", str(ROOT / "kit" / "hooks" / "save_on_stop.py")], input=json.dumps(payload),
                              capture_output=True, text=True, env=env, cwd=str(self.d), timeout=120)

    def test_I11_a_redirect_with_no_step_refuses_the_stop(self):
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertIn("CR-train-t-12", r.stdout)
        self.assertIn("seen_record", r.stdout)
        h = self.stop_hook()                                          # the orchestrator's Stop hook runs that gate
        self.assertEqual(h.returncode, 0, h.stdout + h.stderr)        # P2.3: save_on_stop blocks with Claude's JSON
        self.assertEqual(json.loads(h.stdout).get("decision"), "block", h.stdout)
        self.assertIn("CR-train-t-12", json.loads(h.stdout)["reason"])
        r = self.run_("kit.py", "resume", "--role", "orchestrator", env={"KIT_STALE_OK": "1"})
        self.assertIn("## First: review findings nothing acted on", r.stdout)
        self.assertLess(r.stdout.index("CR-train-t-12"), r.stdout.index("# Resume"))

    def test_I11_a_step_a_recorded_message_or_a_landed_commit_clears_it(self):
        r = self.run_("kit.py", "step", "new", "--train", "t", "--part", "CL90", "--title", "seen_record versions",
                      "--task", "Read the structured reply's versions.", "--source", "CR-train-t-12")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertNotIn("review finding", self.gate().stdout)       # the new step's own launch is CL62's gate
        self.put("comments", "CR-cl79-x-2", {"post_id": "cl79-x", "from": "consultant", "kind": "review", "verdict": "continue",
                                             "suggestion": "Tell the part to add the reseed case.", "created_at": self.now})
        self.assertIn("review finding", self.gate().stdout)
        r = self.run_("kit.py", "acted", "CR-cl79-x-2", "--how", "told the CL79 part (send_message) to add the reseed case")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("review finding", self.gate().stdout)       # the new step's own launch is CL62's gate
        self.put("comments", "CR-cl79-x-3", {"post_id": "cl79-x", "from": "consultant", "kind": "review", "verdict": "stop",
                                             "text": "**stop**: revert it.", "created_at": self.now})
        self.assertIn("review finding", self.gate().stdout)
        subprocess.run(["git", "-C", str(self.d), "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty",
                        "-m", "Revert CL79's rule (CR-cl79-x-3)"], check=True, capture_output=True)
        self.assertNotIn("review finding", self.gate().stdout)       # the new step's own launch is CL62's gate

    def test_stress_I11_what_does_not_count(self):
        old = "2026-11-01T00:00:00Z"
        self.put("comments", "CR-old", {"post_id": "cl79-x", "from": "consultant", "kind": "review", "verdict": "redirect",
                                        "suggestion": "old", "created_at": old})
        self.put("comments", "CR-ok", {"post_id": "cl79-x", "from": "consultant", "kind": "review", "verdict": "continue",
                                       "text": "**continue**", "created_at": self.now})
        # a look-alike id, a part's own comment and the reviewed post's own text do not answer it
        self.put("comments", "p1", {"post_id": "cl79-x", "from": "cl79", "text": "Saw CR-train-t-12, on it.", "created_at": self.now})
        self.put("comments", "o1", {"post_id": "cl79-x", "from": "orchestrator", "text": "See CR-train-t-123.", "created_at": self.now})
        r = self.gate()
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("CR-train-t-12 ", r.stdout)
        self.assertNotIn("CR-old", r.stdout)
        self.assertNotIn("CR-ok", r.stdout)
        # "land it" and nothing more is answered by the land; "land it; then ..." still waits for the rest
        land = {"post_id": "cl79-x", "from": "consultant", "kind": "review", "verdict": "continue", "created_at": self.now}
        self.put("comments", "CR-land", dict(land, suggestion="Land it: the merge of main only fixes the markers."))
        self.put("comments", "CR-more", dict(land, suggestion="Land it; then confirm it on the Harmonize copy."))
        self.assertIn("CR-land ", self.gate().stdout)                 # not landed yet
        self.put("posts", "cl79-x", {"title": "x", "train": "t", "part": "CL79", "column": "info", "status": "in progress",
                                     "landed": "abc123"})
        out = self.gate().stdout
        self.assertNotIn("CR-land ", out)
        self.assertIn("CR-more ", out)
        self.assertEqual(self.run_("kit.py", "acted", "CR-train-t-12").returncode, 1)          # --how is required
        self.assertEqual(self.run_("kit.py", "acted", "CR-nope", "--how", "x").returncode, 1)  # an unknown review


if __name__ == "__main__":
    unittest.main()
