"""P5.4: the queue ranks steps by pillar; three signals in the orchestrator's brief, one line each, never a refusal.

- ranking follows the pillar order (a weak pillar lifted) and the owner's explicit priority always wins;
- each signal (sprawl, fix takeover, identity drift) fires on a fixture of this week's real posts (2026-12-08..10,
  the board's own trains and steps), where meta trains dominate; none fires on a balanced week.

Run via: python3 -m unittest discover -s tests -p test_pillar_queue.py
"""
import os
import shutil
import sys
import tempfile
import unittest
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "kit"))
import kit  # noqa: F401,E402
from kitcore import pillars as P  # noqa: E402
from kitcore import queue_order as Q  # noqa: E402
from kitcore import distil  # noqa: E402

NOW = datetime(2026, 12, 10, 23, 0, tzinfo=timezone.utc)


def pillars():
    """The board's eight trains as pillars, in the owner's order (the product first, the kit's self-policing last)."""
    order = [("owner", "The owner sees and steers the work", ["kit/board/app.js"]),
             ("web", "The board works on the web", ["kit/claude/artifact_ui.js"]),
             ("know", "Each session knows what it needs", ["kit/kitcore/resume.py"]),
             ("pillars", "The board helps with the architecture", ["kit/kitcore/pillars.py"]),
             ("landing", "The trunk moves only through land", ["kit/kitcore/landing.py"]),
             ("checks", "The kit's checks test what they claim", ["kit/kitcore/_done.py", "kit/hooks/guard_rules.py"]),
             ("board-truth", "The board says what git says", ["kit/kitcore/board_facts.py"]),
             ("true-reds", "A red on main is filed only when main fails", ["scripts/run_all_tests.py"])]
    return {"pillars": [{"id": i, "name": n, "means": n, "modules": m, "rank": r, "owner_rank": r, "since": "2026-12-01",
                         "state": "active", "proposal": "", "last": []} for r, (i, n, m) in enumerate(order, 1)],
            "vetoed": []}


def train(t, goal, pillar="", created="2026-12-10T09:53:00Z", status="open"):
    d = {"kind": "train", "train": t, "goal": goal, "created_at": created, "status": status}
    if pillar:
        d["pillar"] = pillar
    return {"_train-" + t: d}


def landed(pid, train_, pillar, kind, what, at, files):
    return {pid: {"part": pid.split("-")[0].upper(), "train": train_, "title": what, "landed": "abc1234", "landed_at": at,
                  "artifacts": files, "contribution": {"pillar": pillar, "kind": kind, "what": what}, "status": "complete"}}


def real_week():
    """This week's real landed steps (titles and files from the board, 2026-12-08..10), each with the contribution its
    work was: the kit's guards and lands repaired, little added to what the project is for."""
    posts = {}
    for t, g, p in (("checks", "The kit's checks test what they claim", "checks"), ("web", "The board works on the web", "web"),
                    ("owner", "The owner sees and steers the work", "owner"), ("know", "Each session knows what it needs", "know"),
                    ("landing", "The trunk moves only through land", "landing"), ("pillars", "The board helps with the architecture", "pillars"),
                    ("green-main", "Main is green", ""), ("takeover", "Two orchestrators keep their address", ""),
                    ("lean-start", "A session starts with only what it needs", "")):
        posts.update(train(t, g, p))
    posts.update(train("guards", "The guards never refuse a good push", "checks", created="2026-12-03T09:00:00Z"))
    posts.update(train("saves", "Saves never lose work", "checks", created="2026-12-05T09:00:00Z"))
    for args in (
            ("lq1-lands-never-refuse", "landing", "landing", "repairs", "lands never refuse each other", "2026-12-10T12:54:19Z", ["kit/kitcore/landing.py"]),
            ("mb-merge-blockers", "landing", "landing", "repairs", "nothing stops a land that should pass", "2026-12-10T17:11:24Z", ["kit/kitcore/landing.py"]),
            ("gc1-gates-measured", "landing", "landing", "repairs", "a gate that costs more than it catches goes", "2026-12-10T23:36:36Z", ["kit/kitcore/landing.py", "kit/kitcore/gate_cost.py"]),
            ("k2-saves-loops", "checks", "checks", "repairs", "saves, loops and errors said", "2026-12-10T15:00:52Z", ["kit/kitcore/_save.py"]),
            ("tr-triage", "checks", "checks", "repairs", "the jobs' files, baton and order", "2026-12-10T13:22:15Z", ["kit/kitcore/queue_order.py"]),
            ("red-cl28-brief", "green-main", "checks", "repairs", "red on main: the brief test", "2026-12-11T00:07:40Z", ["tests/test_cl28_brief.py"]),
            ("bg1-never-blocks", "lean-start", "landing", "repairs", "land, done and test runs go to the background", "2026-12-09T05:11:02Z", ["kit/kitcore/landing.py"]),
            ("r2j-account-limits", "platforms", "owner", "strengthens", "each account's limits on the header", "2026-12-10T16:35:49Z", ["kit/kitcore/limits.py"])):
        posts.update(landed(*args))
    return posts


class Queue(unittest.TestCase):
    def rank(self, posts, data):
        return [r["part"] for r in Q.queue_rank(posts, areas={}, modules={}, pillars=data)]

    def steps(self, **extra):
        posts = {}
        for t, g, p in (("owner", "The owner steers", "owner"), ("landing", "Lands", "landing"), ("web", "Web", "web")):
            posts.update(train(t, g, p))
        posts["s-land"] = {"part": "SL", "title": "Land claims", "train": "landing", "status": "planned", "created_at": "2026-12-01T00:00:00Z"}
        posts["s-owner"] = {"part": "SO", "title": "One-row header", "train": "owner", "status": "planned", "created_at": "2026-12-09T00:00:00Z"}
        posts["s-web"] = {"part": "SW", "title": "Web clerk", "train": "web", "status": "planned", "created_at": "2026-12-05T00:00:00Z"}
        for k, v in extra.items():
            posts[k].update(v)
        return posts

    def test_I5_ranking_follows_the_pillar_order(self):
        self.assertEqual(self.rank(self.steps(), pillars()), ["SO", "SW", "SL"])
        rows = {r["part"]: r for r in Q.queue_rank(self.steps(), areas={}, modules={}, pillars=pillars())}
        self.assertIn("pillar owner (rank 1", str(rows["SO"]["why"]))

    def test_I5_the_owners_explicit_priority_always_wins(self):
        self.assertEqual(self.rank(self.steps(**{"s-land": {"owner_priority": 1}}), pillars())[0], "SL")

    def test_I5_a_weak_pillar_is_lifted_ahead_of_the_one_above_it(self):
        posts = self.steps()
        for i in range(3):                       # owner is strong this month: web, below it, goes first
            posts.update(landed("o%d" % i, "owner", "owner", "strengthens", "owner gain %d" % i, "2026-12-0%dT00:00:00Z" % (i + 2), []))
        self.assertEqual(self.rank(posts, pillars())[:2], ["SW", "SO"])

    def test_stress_I5_no_pillars_keeps_the_queue_as_it_was(self):
        self.assertEqual(self.rank(self.steps(), {}), ["SL", "SW", "SO"])        # by date, as before P5.4

    def test_stress_I5_a_count_of_steps_on_a_pillar_never_raises_it(self):
        posts = self.steps()
        for i in range(6):
            posts["more%d" % i] = {"part": "L%d" % i, "title": "land %d" % i, "train": "landing", "status": "planned",
                                   "created_at": "2026-11-0%dT00:00:00Z" % (i + 1)}
        self.assertEqual(self.rank(posts, pillars())[0], "SO")


class Signals(unittest.TestCase):
    def test_I5_each_signal_fires_on_this_weeks_real_posts(self):
        lines = P.signals(real_week(), pillars(), now=NOW)
        # each signal this week makes, by its name; another signal's line may sit beside them (D21)
        got = {ln.split(":")[0]: ln for ln in lines}
        for name in ("- Sprawl", "- Fix takeover", "- Identity drift"):
            self.assertIn(name, got, lines)
        self.assertIn("takeover", got["- Sprawl"])                       # a train no pillar fits
        self.assertIn("third train this month: checks", got["- Sprawl"])   # rank 6, outside the top 5
        self.assertIn("kit/kitcore/landing.py", got["- Fix takeover"])  # the module most repaired, for step 0 to survey again
        self.assertIn("step0_scan.py", got["- Fix takeover"])

    def test_stress_I5_a_balanced_week_fires_nothing(self):
        posts = {}
        for t, p in (("owner", "owner"), ("web", "web"), ("know", "know")):
            posts.update(train(t, t, p))
        for i, (p, k) in enumerate((("owner", "strengthens"), ("web", "strengthens"), ("know", "extends"), ("owner", "repairs"))):
            posts.update(landed("b%d-x" % i, p, p, k, "gain %d" % i, "2026-12-09T0%d:00:00Z" % i, []))
        fired = [ln for ln in P.signals(posts, pillars(), now=NOW) if ln.startswith(("- Sprawl", "- Fix takeover", "- Identity drift"))]
        self.assertEqual(fired, [])

    def test_I5_the_signals_reach_the_orchestrators_brief(self):
        md = tempfile.mkdtemp(prefix="p54-")
        self.addCleanup(shutil.rmtree, md, True)
        P.save(md, pillars())
        lines = P.brief_lines(md, real_week())
        self.assertTrue([x for x in lines if x.startswith("- Fix takeover:")])
        told = [x for x in lines if "Pillars assigned" in x]
        self.assertTrue(told and "green-main -> true-reds" in told[0], lines)   # no --pillar: the one its goal fits


if __name__ == "__main__":
    unittest.main()
