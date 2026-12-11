"""P5.3: automatic pillar distillation, the second job of distil.run at every landing.

- a new pillar is proposed (and applied at once) after 3 contributions across 2 trains that fit no pillar;
- a "bugs" cluster is folded into the pillars it repairs;
- a veto is never re-proposed;
- rank ignores counts: the owner's order first, then how recently he talked about a pillar;
- the first run seeds the pillars from the trains; a landing records the contribution and commits pillars.md.

Run via: python3 -m unittest discover -s tests -p test_pillars_distil.py
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "kit"))
import kit  # noqa: F401,E402
from kitcore import pillars as P  # noqa: E402
from kitcore import distil, landing  # noqa: E402
from kitcore import memory as _mem  # noqa: E402

led = _mem._load_ledger_mod()
NOW = datetime(2026, 12, 10, 12, 0, tzinfo=timezone.utc)


def git(d, *a):
    return subprocess.run(["git", "-C", d, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"] + list(a),
                          capture_output=True, text=True, check=True).stdout.strip()


def base():
    mk = lambda i, n, m, mods, r: {"id": i, "name": n, "means": m, "modules": mods, "rank": r, "owner_rank": 0,  # noqa: E731
                                   "since": "2026-12-01", "state": "active", "proposal": "", "last": []}
    return {"pillars": [mk("board", "The board", "the owner sees the work", ["kit/board/app.js", "kit/board/server.py"], 1),
                        mk("memory", "The memory", "rules and lessons kept", ["kit/ledger.py", "kit/kitcore/distil.py"], 2),
                        mk("landing", "Landing", "the trunk moves through land", ["kit/kitcore/landing.py"], 3)],
            "vetoed": []}


def landed(pid, pillar, kind, what, train, files=(), at="2026-12-09T10:00:00Z"):
    return {"part": pid.upper(), "train": train, "landed": "abc1234", "landed_at": at, "artifacts": list(files),
            "contribution": {"pillar": pillar, "kind": kind, "what": what}}


def audio_posts():
    """Three contributions over two trains about audio, a thing no pillar covers."""
    return {"a1": landed("a1", "audio", "extends", "audio previews play inline", "media", ["kit/board/audio.js"]),
            "a2": landed("a2", "audio", "strengthens", "audio waveform drawn for each clip", "media", ["kit/board/audio.js"]),
            "a3": landed("a3", "audio", "extends", "audio transcripts searchable", "search", ["kit/kitcore/audio_index.py"])}


class Distil(unittest.TestCase):
    def setUp(self):
        self.md = tempfile.mkdtemp(prefix="p53-")
        self.addCleanup(shutil.rmtree, self.md, True)
        P.save(self.md, base())

    def test_I4_a_new_pillar_after_3_contributions_across_2_trains(self):
        posts = audio_posts()
        two = dict(list(posts.items())[:2])                      # 2 contributions, 1 train: not yet
        self.assertEqual([x for x in P.proposals(P.load(self.md), two, now=NOW) if x["kind"] == "new"], [])
        res = P.distil(self.md, posts, now=NOW)
        self.assertIn("new:audio", res["applied"])
        self.assertTrue(res["wrote"])
        d = P.load(self.md)
        self.assertEqual(P.find(d, "audio")["proposal"], "new:audio")
        self.assertIn("kit/board/audio.js", P.find(d, "audio")["modules"])

    def test_stress_I4_three_contributions_in_one_train_are_not_a_pillar(self):
        posts = {k: dict(v, train="media") for k, v in audio_posts().items()}
        self.assertEqual(P.distil(self.md, posts, now=NOW)["applied"], [])

    def test_I4_a_bugs_cluster_is_folded_into_the_pillars_it_repairs(self):
        posts = {"b%d" % i: landed("b%d" % i, "bugs", "repairs", "bugs in the land: memory commit lost %d" % i, t,
                                    ["kit/kitcore/landing.py"]) for i, t in enumerate(("x", "y", "z"))}
        res = P.distil(self.md, posts, now=NOW)
        self.assertEqual([k for k in res["applied"] if k.startswith("new:")], [])
        self.assertIsNone(P.find(P.load(self.md), "bugs"))
        self.assertEqual(len(P.pillar_view(posts, P.load(self.md), now=NOW)["landing"]["repairs"]), 3)

    def test_I4_a_veto_is_never_re_proposed(self):
        P.distil(self.md, audio_posts(), now=NOW)
        self.assertTrue(P.veto(self.md, "new:audio")["ok"])
        self.assertIsNone(P.find(P.load(self.md), "audio"))
        again = P.distil(self.md, audio_posts(), now=NOW)
        self.assertNotIn("new:audio", again["applied"])
        self.assertIn("new:audio", P.load(self.md)["vetoed"])

    def test_I4_merge_and_retire_apply_at_once_and_a_veto_takes_them_back(self):
        d = base()
        d["pillars"][1]["modules"] = ["kit/board/app.js", "kit/board/server.py", "kit/ledger.py"]   # shares most of board's
        d["pillars"][2]["since"] = "2026-09-01"                                                     # no contribution in 60 days
        P.save(self.md, d)
        res = P.distil(self.md, {}, now=NOW)
        self.assertIn("merge:board+memory", res["applied"])
        self.assertIn("retire:landing", res["applied"])
        self.assertEqual([p["id"] for p in P.active(P.load(self.md))], ["board"])
        P.veto(self.md, "retire:landing")
        self.assertIn("landing", [p["id"] for p in P.active(P.load(self.md))])
        self.assertNotIn("retire:landing", P.distil(self.md, {}, now=NOW)["applied"])

    def test_I4_rank_ignores_counts(self):
        many = {"m%d" % i: landed("m%d" % i, "landing", "strengthens", "land faster %d" % i, "t%d" % i) for i in range(12)}
        P.distil(self.md, many, now=NOW)
        self.assertEqual([p["id"] for p in P.active(P.load(self.md))], ["board", "memory", "landing"])
        words = {"c1": {"from": "owner", "text": "the landing must never lose work", "created_at": "2026-12-09T09:00:00Z"}}
        P.distil(self.md, many, comments=words, now=NOW)
        self.assertEqual(P.active(P.load(self.md))[0]["id"], "landing")          # his words, not the 12 parts
        P.set_owner_rank(self.md, "memory", 1, by="drag")
        self.assertEqual(P.active(P.load(self.md))[0]["id"], "memory")          # his explicit order always wins

    def test_stress_I4_a_count_of_one_line_contributions_never_beats_his_order(self):
        P.set_owner_rank(self.md, "memory", 1)
        P.set_owner_rank(self.md, "board", 2)
        many = {"m%d" % i: landed("m%d" % i, "landing", "strengthens", "x%d" % i, "t%d" % i) for i in range(40)}
        words = {"c": {"from": "owner", "text": "landing landing landing", "created_at": "2026-12-10T09:00:00Z"}}
        P.distil(self.md, many, comments=words, now=NOW)
        self.assertEqual([p["id"] for p in P.active(P.load(self.md))][:2], ["memory", "board"])

    def test_I4_the_first_run_seeds_from_the_trains_with_no_fix_pillar(self):
        empty = tempfile.mkdtemp(prefix="p53-seed-")
        self.addCleanup(shutil.rmtree, empty, True)
        posts = {"_train-web": {"kind": "train", "train": "web", "goal": "The board works on the web", "created_at": "2026-12-10T09:00:00Z", "status": "open"},
                 "_train-owner": {"kind": "train", "train": "owner", "goal": "The owner sees and steers the work", "created_at": "2026-12-10T09:00:00Z", "status": "open"},
                 "_train-bugs": {"kind": "train", "train": "bugs", "goal": "Bugs fixed", "created_at": "2026-12-10T09:00:00Z", "status": "open"},
                 "_train-old": {"kind": "train", "train": "old", "goal": "Something long gone", "created_at": "2026-06-01T09:00:00Z", "status": "closed"},
                 "s1": {"part": "W1", "train": "web", "artifacts": ["kit/claude/artifact_ui.js", ".board/memory/ledger.md"]}}
        res = P.distil(empty, posts, now=NOW)
        ids = [p["id"] for p in P.load(empty)["pillars"]]
        self.assertEqual(sorted(ids), ["owner", "web"])
        self.assertEqual(P.find(P.load(empty), "web")["modules"], ["kit/claude/artifact_ui.js"])
        self.assertIn("seed:web", res["applied"])


class AtLand(unittest.TestCase):
    """[cross-entry] the landing's own entry (`landing.land_record`, which `kit.py land` calls) records the contribution
    and runs the distillation, committed with the landing."""

    def setUp(self):
        self.w = tempfile.mkdtemp(prefix="p53-land-")
        self.addCleanup(shutil.rmtree, self.w, True)
        git(self.w, "init", "-q", "-b", "main")
        self.md = os.path.join(self.w, landing._memory_rel())
        led.init_ledger(self.md)
        P.save(self.md, base())
        git(self.w, "add", "-A")
        git(self.w, "commit", "-qm", "base")
        self.base = git(self.w, "rev-parse", "HEAD")
        open(os.path.join(self.w, "a.py"), "w").write("x = 1\n")
        git(self.w, "add", "a.py")
        git(self.w, "commit", "-qm", "S1: a change")
        self.tip = git(self.w, "rev-parse", "HEAD")

    def test_I4_land_records_the_contribution_and_commits_the_new_pillar(self):
        s = {"part": "S1", "contribution": {"pillar": "board", "kind": "strengthens", "what": "one-row phone header"}}
        said, sha = landing.land_record(self.w, s, "s1-a-change", self.base, self.tip, posts=audio_posts())
        self.assertTrue(sha, said)
        self.assertTrue([x for x in said if "contribution recorded on pillar board" in x])
        d = P.load(self.md)
        self.assertIn("s1-a-change strengthens: one-row phone header", P.find(d, "board")["last"][0])
        self.assertIsNotNone(P.find(d, "audio"))
        self.assertIn("pillars: new:audio", git(self.w, "log", "-1", "--format=%B"))
        self.assertIn("pillars.md", git(self.w, "show", "--name-only", "--format=", "HEAD"))

    def test_stress_I4_no_board_read_seeds_nothing(self):
        os.remove(P.path(self.md))
        git(self.w, "commit", "-qam", "no pillars")
        said, sha = landing.land_record(self.w, {"part": "S1"}, "s1", self.base, self.tip, posts=None)
        self.assertFalse(os.path.isfile(P.path(self.md)))


if __name__ == "__main__":
    unittest.main()
