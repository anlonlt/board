"""R9: a new step is compared with every open and running step by what it is about (title, task, goal: content words
weighted by rarity), not only by the names M16 sees; a close match needs `--after <PART>` or `--independent <PART>
"<why>"`. Replays 2026-11-27: CL75 (review only what a test cannot judge) planned while M14 (the ledger says what each
review found) was running; nothing linked them, the queue said "start now", the owner caught it.

The texts are the live board's (tests/data/r9_board_steps.json.gz, a snapshot of the Artifact board's steps on
2026-12-05). CL75's words "M14's ledger fields" become "The ledger's fields": M16's name check already refused the
named one; unnamed, only what CL75 is about links it to M14.

- I1: CL75 (unnamed) with M14 running is refused naming M14; with --after M14 it goes in and the queue puts it after M14.
- I2: an unrelated task (a board-page colour) passes with no match.
- I3: --independent M14 "<why>" lets it in, recorded; a short reason is refused; another step's independence covers nothing.
- I4: a finished step, a question post and the step's own part are never a match.
- I5: launch of a step planned before the check compares it; `step link` records the answer and the launch goes on.
- I6: TaskCreate metadata after / independent reach `step new`.
- I7: resume shows each recorded independence once.
- I8 [outside]: a step that builds on another with almost no shared words (CL64 after CL81) is not caught.
- I9 [goal]: on the live board's steps, CL75 matches M14 first; past steps are flagged at the measured rate.

Run via: python3 -m unittest tests.test_r9_similar_steps -v
"""
import gzip
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_handoff import ROOT, TOKEN, api_req  # noqa: E402

BOOT = ("import sys; sys.path.insert(0, sys.argv[1])\nfrom board_server import start_server\n"
        "s, store = start_server(sys.argv[2], port=0, token='%s')\nprint(s.server_port, flush=True)\ns.serve_forever()\n" % TOKEN)


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, str(ROOT / rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


K = load("kit_r9", "scripts/kit.py")
with gzip.open(str(ROOT / "tests" / "data" / "r9_board_steps.json.gz"), "rt", encoding="utf-8") as _fh:
    LIVE = json.load(_fh)
M14 = "m14-the-usage-ledger-says-what-each-review-f"
CL75 = "cl75-review-only-what-a-test-cannot-judge-no"
NAMING = "M14's ledger fields (verdict, found_new) measure it after."
assert NAMING in LIVE[CL75]["task"], "the snapshot's CL75 task changed"
CL75_TASK = LIVE[CL75]["task"].replace(NAMING, "The ledger's fields (verdict, found_new) measure it after.")
COLOUR = ("The board page's header bar is grey on dark mode; give it the accent colour of the light theme and keep "
          "the contrast of its icons above 4.5.")


def _end(p):
    got = [str(p[k]) for k in ("completed_at", "landed_at", "closed_at", "done_at") if p.get(k)]
    return min(got) if got else "9999"


def open_at(when, skip=()):
    """The live board's steps as they stood at `when`: open ones `in progress`, the rest complete, later ones absent."""
    out = {}
    for pid, p in LIVE.items():
        if pid in skip or str(p.get("created_at") or "") >= when:
            continue
        out[pid] = dict(p, status="in progress" if _end(p) > when else "complete",
                        column="info" if _end(p) > when else "done")
    return out


CL74 = "cl74-a-part-starts-its-own-review-at-done-a-r"


def then(m14="in progress"):
    """The live board when CL75 was planned, every other step finished: only M14 open (`m14` its status). CL74, planned
    a minute before as CL75's sibling (it records `after CL75`), is left out."""
    posts = {k: dict(v, status="complete", column="done") for k, v in open_at(LIVE[CL75]["created_at"], skip=(CL75, CL74)).items()}
    posts[M14] = dict(posts[M14], status=m14, column="info")
    return posts


class I9LiveBoard(unittest.TestCase):
    def test_I9_goal_cl75_unnamed_matches_m14_first_on_the_live_board(self):
        posts = open_at(LIVE[CL75]["created_at"], skip=(CL75,))
        self.assertEqual(K.step_state(posts[M14]), "running")
        m = K.similar_open(posts, LIVE[CL75]["title"], CL75_TASK, "CL75")
        self.assertTrue(m, "no match at all")
        self.assertEqual(m[0]["part"], "M14", m)
        self.assertGreaterEqual(m[0]["score"], K.SIMILAR_BAR)
        self.assertIn("review", m[0]["shared"])
        self.assertIn("CL74", [x["part"] for x in m])             # its sibling, planned a minute before, is alike too

    def test_stress_I9_past_steps_are_flagged_at_the_measured_rate_never_more_than_three(self):
        flagged = n = 0
        for pid, p in LIVE.items():
            if not p.get("part") or p.get("removed") or str(p.get("kind") or "") in ("question", "issue"):
                continue
            posts = open_at(str(p.get("created_at") or ""), skip=(pid,))
            if not any(K._step_open(q) for q in posts.values()):
                continue
            m = K.similar_open(posts, p.get("title"), p.get("task"), p.get("part"), p.get("goal") or "")
            self.assertLessEqual(len(m), K.SIMILAR_MAX)
            n += 1
            flagged += bool(m)
        self.assertGreater(n, 150)
        # measured 2026-12-05: 62 of 191; a bar that flags half the steps would make every plan an argument
        self.assertLess(flagged / float(n), 0.45, "%d of %d flagged" % (flagged, n))
        self.assertGreater(flagged / float(n), 0.15, "%d of %d flagged: the bar sees nothing" % (flagged, n))

    def test_I8_outside_a_step_sharing_almost_no_words_is_not_caught(self):
        p = LIVE["cl64-resume-sees-whether-a-web-part-is-alive"]
        posts = {k: dict(v, status="complete", column="done") for k, v in LIVE.items()}
        posts["cl81-a-part-is-refused-only-for-work-it-took"].update(status="in progress", column="info")
        m = K.similar_open(posts, p["title"], p["task"], "CL64")
        self.assertNotIn("CL81", [x["part"] for x in m])          # recorded as `after CL81`, yet words cannot see it


def step(part, title, task, status="in progress", **kw):
    return dict({"title": title, "task": task, "part": part, "train": "t", "status": status, "column": "info",
                 "created_at": "2026-11-27T08:00:00Z"}, **kw)


class I4NeverAMatch(unittest.TestCase):
    def test_I4_finished_question_and_own_part_are_never_a_match(self):
        self.assertEqual(K.similar_open(then("complete"), LIVE[CL75]["title"], CL75_TASK, "CL75"), [])
        q = then()
        q[M14].update(kind="question", column="question", status="open")
        self.assertEqual(K.similar_open(q, LIVE[CL75]["title"], CL75_TASK, "CL75"), [])
        self.assertEqual(K.similar_open(then(), LIVE[M14]["title"], LIVE[M14]["task"], "M14"), [])
        gone = then()
        gone[M14]["removed"] = True
        self.assertEqual(K.similar_open(gone, LIVE[CL75]["title"], CL75_TASK, "CL75"), [])

    def test_stress_I4_held_and_planned_steps_are_open_and_count(self):
        for st in ("planned", "held", "in progress"):
            m = K.similar_open(then(st), LIVE[CL75]["title"], CL75_TASK, "CL75")
            self.assertEqual([x["part"] for x in m], ["M14"], st)
        # a copy of M14's own text under another part is the closest a step can be
        m = K.similar_open(then(), LIVE[M14]["title"], LIVE[M14]["task"], "M99")
        self.assertGreater(m[0]["score"], 0.9)

    def test_stress_I4_a_board_too_small_to_weigh_words_is_not_compared(self):
        small = {k: v for k, v in list(then().items())[:K.SIMILAR_MIN_STEPS - 2]}
        small[M14] = then()[M14]
        self.assertLess(len(small), K.SIMILAR_MIN_STEPS)
        self.assertEqual(K.similar_open(small, LIVE[CL75]["title"], CL75_TASK, "CL75"), [])

    def test_stress_I2_names_alone_are_not_what_a_step_is_about(self):
        # M16 checks the names; R9 removes them, so a task that only names M14 is not alike by that
        self.assertEqual(K.similar_open(then(), "See M14", "M14 m14-the-usage-ledger-says-what-each-review-f", "X1"), [])
        self.assertEqual(K.similar_open(then(), "", "", "X1"), [])


class I7SaidOnce(unittest.TestCase):
    def test_I7_resume_shows_each_independence_once(self):
        posts = {"cl75-x": step("CL75", "t", "x", independent=[
            {"step": "M14", "why": "it reads only done's outcome, never the ledger's numbers", "score": 0.21, "at": "T1"}])}
        with tempfile.TemporaryDirectory() as d:
            first = K.independent_lines(posts, root=d)
            self.assertEqual(len(first), 1)
            self.assertIn("CL75 says it does not build on M14 (0.21 alike): it reads only done's outcome", first[0])
            self.assertEqual(K.independent_lines(posts, root=d), [])
            posts["cl75-x"]["independent"].append({"step": "CL74", "why": "another call, made later on the same step",
                                                   "at": "T2"})
            again = K.independent_lines(posts, root=d)
            self.assertEqual(len(again), 1)
            self.assertIn("CL74", again[0])

    def test_stress_I7_a_broken_seen_file_shows_them_again_never_crashes(self):
        posts = {"a": step("A1", "t", "x", independent=[{"step": "B1", "why": "w" * 40, "at": "T"}, "junk", {"why": "no step"}])}
        with tempfile.TemporaryDirectory() as d:
            os.makedirs(os.path.join(d, ".kit", "run"))
            with open(os.path.join(d, K.INDEPENDENT_SEEN), "w") as fh:
                fh.write("{not json")
            self.assertEqual(len(K.independent_lines(posts, root=d)), 1)
            self.assertEqual(K.independent_lines(posts, root=d), [])


class Board(unittest.TestCase):
    """A fixture board: a temp project with the kit's scripts, a real board server, M14 running on it."""

    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.addCleanup(self.t.cleanup)
        self.d = Path(self.t.name)
        (self.d / ".kit" / "hooks").mkdir(parents=True)
        for rel in ("kit/board/board_cli.py", "kit/board/post_gate.py", "kit/board/board_token.py", "scripts/kit.py"):
            shutil.copy(str(ROOT / rel), str(self.d / ".kit" / Path(rel).name))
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
        for pid, p in then().items():           # the live board as it stood when CL75 was planned, M14 running
            self.put("posts", pid, p)

    def run_(self, script, *a):
        return subprocess.run([sys.executable, "-I", str(self.d / ".kit" / script)] + list(a), capture_output=True, text=True,
                              env=self.env, cwd=str(self.d), timeout=120)

    def put(self, coll, i, d):
        api_req(self.url, "db/%s/%s" % (coll, i), {"data": d}, token=TOKEN, method="PUT", gate="copy")

    def posts(self):
        r = json.loads(self.run_("board_cli.py", "list", "posts", "--limit", "500").stdout)
        return {d["id"]: d.get("data") or {} for d in r["docs"]}

    def plan(self, part, title, task, *extra):
        r = self.run_("kit.py", "step", "new", "--train", "t", "--part", part, "--title", title, "--task", task, *extra)
        return r, (json.loads(r.stdout.strip().splitlines()[-1]) if r.stdout.strip() else {})


class I1Replay(Board):
    def test_I1_cl75_unnamed_is_refused_naming_m14_then_after_m14_goes_in_behind_it(self):
        r, res = self.plan("CL75", LIVE[CL75]["title"], CL75_TASK)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual([m["part"] for m in res["similar"]], ["M14"])
        self.assertIn("(R9)", res["error"])
        self.assertIn("--after M14", res["error"])
        self.assertIn("--independent M14", res["error"])
        self.assertFalse([k for k in self.posts() if k.startswith("cl75")])           # nothing planned
        r, res = self.plan("CL75", LIVE[CL75]["title"], CL75_TASK, "--after", "M14")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        posts = self.posts()
        doc = posts[res["post"]]
        self.assertEqual(doc["after"], ["M14"])
        self.assertEqual([m["step"] for m in doc["similar_checked"]["matches"]], ["M14"])
        rows = {x["part"]: x for x in K.queue_rank(posts, areas={}, modules={})}
        self.assertLess(rows["M14"]["place"], rows["CL75"]["place"])
        self.assertFalse(rows["CL75"]["can_start"])
        self.assertIn("M14", "; ".join(rows["CL75"]["waits"]))

    def test_stress_I1_reworded_without_any_name_is_still_refused(self):
        # another planner's words for CL75, no part named: the review's verdict and what it found are M14's subject
        task = ("Most reviews returned a continue verdict after rerunning the check and its breaks; few found anything "
                "new, and the redirects that mattered needed judgment. Cut the review to steps a test cannot judge.")
        r, res = self.plan("CL75", "Fewer reviews: only where a test cannot judge", task)
        self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
        self.assertEqual([m["part"] for m in res["similar"]], ["M14"])

    def test_I2_an_unrelated_task_passes_with_no_match(self):
        r, res = self.plan("UI9", "The board page's header takes the accent colour", COLOUR)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        doc = self.posts()[res["post"]]
        self.assertEqual(doc["similar_checked"]["matches"], [])
        self.assertNotIn("independent", doc)


class I3Independent(Board):
    WHY = "it changes when done asks for a review; it never reads the ledger's verdict rows"

    def test_I3_independent_with_a_reason_goes_in_recorded(self):
        r, res = self.plan("CL75", LIVE[CL75]["title"], CL75_TASK, "--independent", "M14", self.WHY)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        ind = self.posts()[res["post"]]["independent"]
        self.assertEqual([(x["step"], x["why"]) for x in ind], [("M14", self.WHY)])
        self.assertGreaterEqual(ind[0]["score"], K.SIMILAR_BAR)

    def test_stress_I3_a_short_reason_or_another_step_covers_nothing(self):
        r, res = self.plan("CL75", LIVE[CL75]["title"], CL75_TASK, "--independent", "M14", "not related")
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertIn("30 characters", res["error"])
        r, res = self.plan("CL75", LIVE[CL75]["title"], CL75_TASK, "--independent", "CL99", self.WHY)
        self.assertEqual(r.returncode, 1, r.stdout)
        self.assertEqual([m["part"] for m in res["similar"]], ["M14"])
        self.assertFalse([k for k in self.posts() if k.startswith("cl75")])


class I5Launch(Board):
    def test_I5_a_step_planned_before_the_check_is_compared_at_launch_and_link_lets_it_go(self):
        old = {"title": LIVE[CL75]["title"], "task": CL75_TASK, "part": "CL75", "train": "t", "status": "planned",
               "column": "info", "created_at": "2026-11-27T08:31:21Z"}
        self.put("posts", "cl75-old", old)
        why = K.similar_gate(self.posts(), "cl75-old", old)
        self.assertIn("M14", why)
        self.assertIn("`python3 -I .kit/kit.py step link cl75-old --after M14`", why)
        # through `kit.py launch` itself (its other gates stubbed, as R6's test does)
        k = load("kit_r9_launch", "scripts/kit.py")
        posts = self.posts()
        k._launch_posts = lambda post: posts
        k._prompt_problem = lambda rel: None
        k.circle_gate = lambda *a, **kw: None
        k.step_holder = lambda *a, **kw: None
        k.launch_mark = lambda *a, **kw: None
        k._kit_config = lambda: {}
        pf = self.d / "p.json"
        pf.write_text(json.dumps(old))
        got = k.launch("cl75-old", url="http://127.0.0.1:9", token="x", web=True, post_file=str(pf))
        self.assertFalse(got["ok"])
        self.assertIn("(R9)", got["error"])
        r = self.run_("kit.py", "step", "link", "cl75-old", "--after", "M14")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        posts = self.posts()
        self.assertEqual(posts["cl75-old"]["after"], ["M14"])
        self.assertIsNone(K.similar_gate(posts, "cl75-old", posts["cl75-old"]))

    def test_stress_I5_link_refuses_a_short_reason_and_a_checked_step_is_not_compared_again(self):
        self.put("posts", "cl75-old", {"title": LIVE[CL75]["title"], "task": CL75_TASK, "part": "CL75", "train": "t",
                                       "status": "planned", "column": "info"})
        r = self.run_("kit.py", "step", "link", "cl75-old", "--independent", "M14", "short")
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("30 characters", r.stdout)
        r = self.run_("kit.py", "step", "link", "cl75-old", "--independent", "M14", I3Independent.WHY)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        p = self.posts()["cl75-old"]
        self.assertIsNone(K.similar_gate(self.posts(), "cl75-old", p))
        self.assertEqual(p["independent"][0]["step"], "M14")
        self.assertIsNone(K.similar_gate({}, "x", {"similar_checked": {"at": "T"}, "title": "anything"}))


class I6TaskCreate(Board):
    def hook(self, meta):
        sys.path.insert(0, str(ROOT / "kit" / "hooks"))
        h = load("task_train_r9", "kit/hooks/kit_task_train.py")
        st = {"tasks": {}}
        ti = {"subject": "CL75 " + LIVE[CL75]["title"], "description": CL75_TASK, "metadata": dict({"train": "t", "part": "CL75"}, **meta)}
        with mock.patch.dict(os.environ, {"KIT_BOARD_URL": self.url, "KIT_BOARD_TOKEN": TOKEN, "KIT_NO_LAUNCH": "1"}):
            return h.on_create(str(self.d), st, ti, {"task": {"id": "7"}}), st

    def test_I6_task_metadata_after_reaches_step_new(self):
        msg, st = self.hook({})
        self.assertIn("(R9)", msg)
        self.assertIn("metadata `after:", msg)
        msg, st = self.hook({"after": ["M14"]})
        self.assertIn("created", msg)
        self.assertEqual(self.posts()[st["tasks"]["7"]]["after"], ["M14"])

    def test_stress_I6_task_metadata_independent_as_a_dict_or_pairs(self):
        msg, st = self.hook({"independent": {"M14": "short"}})
        self.assertIn("30 characters", msg)
        msg, st = self.hook({"independent": [["M14", I3Independent.WHY]]})
        self.assertIn("created", msg)
        self.assertEqual(self.posts()[st["tasks"]["7"]]["independent"][0]["step"], "M14")


if __name__ == "__main__":
    unittest.main()
