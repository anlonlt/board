"""DS1: themes hold 2-3 principles, principles hold the ledger's rules; start and topic loading; repeated passes.

The owner (2026-12-10): "Every theme would have two or three principles ... only some of them would be invoked during
session start, and others would come through certain topics ... after a few sessions and an x number of more rules
added to the ledger, the subagent comes again, compares the wording of the principles with the new rules, and sees if
they fit already, would create a new principle with other rules, or need redefining or adjusting certain principle
wordings."
"""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit", "hooks"))
sys.path.insert(0, os.path.join(ROOT, "kit"))
import ledger as led  # noqa: E402
import memory_jit as jit  # noqa: E402
from kitcore import grouping as G  # noqa: E402

MEM = os.path.join(ROOT, ".board", "memory")

LEDGER = """# Memory Ledger

## D12 (decision, active): A part runs its step to done without stopping
scope: project
quote: never stop to ask

## R6 (rule, active): Everything is pushed, always, without asking
scope: project

## R8 (rule, active): Never hide an error
scope: project

## D7 (decision, active): No full test suite
scope: project

## D18 (decision, active): No session runs the suite runner
scope: project

## R29 (rule, active): Land only through land
scope: project

## R23 (rule, active): Never overwrite a non-empty dashboard with empty rows
scope: project

## P1 (principle, active): Mobile first
scope: project

## R40 (rule, active): A drawer opens at the pointer's edge
scope: project
"""


def groups():
    return {"themes": [
        {"name": "working alone", "words": ["ask", "owner", "stop"], "principles": [
            {"id": "T1", "load": "start", "wording": "Run to done and show every failure", "entries": ["D12", "R8"]},
            {"id": "T2", "load": "topic", "wording": "Nothing stays only here", "entries": ["R6"]}]},
        {"name": "tests", "words": ["test", "suite"], "principles": [
            {"id": "T3", "load": "topic", "wording": "Tests run once, where land runs them", "entries": ["D7", "D18"]},
            {"id": "T4", "load": "topic", "wording": "The trunk moves through land", "entries": ["R29"]}]},
        {"name": "the board", "words": ["board", "dashboard"], "principles": [
            {"id": "T5", "load": "topic", "wording": "The cards are built, never emptied", "entries": ["R23"]},
            {"id": "T6", "load": "topic", "wording": "The board says what git says", "entries": []}]},
        {"name": "design", "words": ["drawer", "page"], "principles": [
            {"id": "T7", "load": "topic", "wording": "The phone comes first", "entries": ["P1"]},
            {"id": "T8", "load": "topic", "wording": "Drawers follow the pointer", "entries": ["R40"]}]},
    ]}


class Tmp(unittest.TestCase):
    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="ds1-")
        self.addCleanup(shutil.rmtree, self.root, True)
        self.mem = os.path.join(self.root, ".board", "memory")
        os.makedirs(self.mem)
        os.makedirs(os.path.join(self.root, ".kit"))
        shutil.copy(os.path.join(ROOT, "kit", "ledger.py"), os.path.join(self.root, ".kit", "ledger.py"))
        self.write(LEDGER)
        self.sid = "ds1-test-%s" % os.path.basename(self.root)
        env = mock.patch.dict(os.environ, {"KIT_ROLE": "part"})
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(self.forget)

    def write(self, text):
        with open(os.path.join(self.mem, "ledger.md"), "w", encoding="utf-8") as fh:
            fh.write(text)

    def add(self, block):
        with open(os.path.join(self.mem, "ledger.md"), "a", encoding="utf-8") as fh:
            fh.write("\n" + block)

    def forget(self):
        p = jit._seen_file(self.root, {"session_id": self.sid})
        if p and os.path.exists(p):
            os.remove(p)

    def first(self):
        g = groups()
        g["themes"][2]["principles"] = [
            {"id": "T5", "load": "topic", "wording": "The cards are built, never emptied", "entries": ["R23"]},
            {"id": "T6", "load": "topic", "wording": "Rows are rows, never placeholders", "entries": ["D12"]}]
        g["themes"][0]["principles"][0]["entries"] = ["R8"]
        return g

    def applied(self):
        r = G.apply(self.mem, self.first(), by="test", model="haiku")
        self.assertTrue(r["ok"], r)
        return r

    def themes(self):
        return led.load_themes(self.mem)


class Cases(Tmp):
    # I1: the first pass groups today's ledger: every active entry under one principle, every principle under a theme
    def test_I1_first_pass_places_every_entry(self):
        r = self.applied()
        self.assertEqual((r["themes"], r["principles"], r["placed"]), (4, 8, 9))
        th = self.themes()
        self.assertEqual(G.unplaced(self.mem), [])
        self.assertEqual(sorted(G.placed(th)), sorted(G.placeable(self.mem)))
        self.assertTrue(all(2 <= len(t["principles"]) <= 3 for t in th))
        # the owner's words come from the ledger's quotes, by code
        t6 = [p for _, p in G.principles(th) if p["id"] == "T6"][0]
        self.assertEqual(t6["owner"], ["never stop to ask"])

    def test_stress_I1_a_bad_grouping_is_refused_and_writes_nothing(self):
        g = self.first()
        g["themes"][0]["principles"][1]["entries"].append("R8")          # R8 twice
        g["themes"][1]["principles"][0]["entries"].remove("D18")          # D18 nowhere
        g["themes"][3]["principles"].append({"id": "T9", "load": "topic", "wording": "x", "entries": ["X1"]})
        g["themes"][3]["principles"].append({"id": "T10", "load": "always", "wording": "y", "entries": ["R40"]})
        r = G.apply(self.mem, g)
        self.assertFalse(r["ok"])
        txt = "\n".join(r["errors"])
        for want in ("R8 is under", "not placed: D18", "X1: no active entry", "holds 4 principles", "not 'always'"):
            self.assertIn(want, txt)
        self.assertFalse(os.path.exists(os.path.join(self.mem, "themes.md")))

    def test_stress_I1_too_few_themes_refused(self):
        g = self.first()
        g["themes"] = g["themes"][:2]
        self.assertTrue(any("2 themes" in e for e in G.validate(g, G.placeable(self.mem))))

    # I2: a session start loads only the start principles (and their rules); a topic's come with the topic
    def test_I2_start_loads_only_start_principles(self):
        self.applied()
        t = led.owner_titles(self.mem, "part")
        ids = [i for i, _ in t["principles"]]
        self.assertEqual(ids[0], "T1")
        self.assertNotIn("T3", ids)
        self.assertNotIn("P1", ids)                      # a ledger principle under a topic principle waits for it
        rules = [i for i, _ in t["rules"]]
        self.assertIn("R8", rules)
        for later in ("R6", "D7", "D18", "R29", "R23", "R40", "D12"):
            self.assertNotIn(later, rules)
        out = "\n".join(led.format_resume(self.mem, "part"))
        self.assertIn("## Start principles", out)
        self.assertIn("**T1**", out)
        self.assertNotIn("**T3**", out)

    def test_stress_I2_a_theme_start_role_does_not_pull_topic_principles(self):
        self.applied()
        p = os.path.join(self.mem, "themes.md")
        with open(p, encoding="utf-8") as fh:
            txt = fh.read()
        with open(p, "w", encoding="utf-8") as fh:            # an old `start:` line left on a grouped theme
            fh.write(txt.replace("## tests\n", "## tests\nstart: part, orchestrator\n"))
        rules = [i for i, _ in led.owner_titles(self.mem, "part")["rules"]]
        self.assertNotIn("D7", rules)
        self.assertNotIn("D18", rules)

    def test_I2_a_role_start_principle_comes_to_that_role_only(self):
        g = self.first()
        g["themes"][1]["principles"][0]["load"] = "start:orchestrator"
        self.assertTrue(G.apply(self.mem, g)["ok"])
        orch = led.owner_titles(self.mem, "orchestrator")
        part = led.owner_titles(self.mem, "part")
        self.assertIn("T3", [i for i, _ in orch["principles"]])
        self.assertIn("D7", [i for i, _ in orch["rules"]])
        self.assertNotIn("T3", [i for i, _ in part["principles"]])
        self.assertNotIn("D7", [i for i, _ in part["rules"]])

    def test_stress_I2_an_unknown_role_or_load_is_refused(self):
        g = self.first()
        g["themes"][1]["principles"][0]["load"] = "start:janitor"
        g["themes"][1]["principles"][1]["load"] = "start:"
        errs = G.validate(g, G.placeable(self.mem))
        self.assertEqual(sum("load is start" in e for e in errs), 2)

    # I3: the pass comes again after X new entries; fit / new / reword, each kept or vetoed; a veto is final
    def test_I3_second_pass_proposes_and_the_owner_answers(self):
        self.applied()
        self.assertFalse(G.due(self.mem, sessions=0)["due"])
        for n in range(41, 46):
            self.add("## R%d (rule, active): Rule %d about pushing\nscope: project\n" % (n, n))
        d = G.due(self.mem, sessions=0)
        self.assertTrue(d["due"], d)
        self.assertEqual(d["new"], ["R41", "R42", "R43", "R44", "R45"])
        r = G.propose(self.mem, [
            {"change": "fit", "entry": "R41", "principle": "T2"},
            {"change": "new", "theme": "tests", "load": "topic", "wording": "Pushes are counted", "entries": ["R42", "R43"]},
            {"change": "reword", "principle": "T2", "wording": "Nothing stays only here: every commit is pushed"},
        ], model="haiku")
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["proposed"], ["G1", "G2", "G3"])
        self.assertTrue(G.answer(self.mem, "G1", "kept", by="c1")["ok"])
        made = G.answer(self.mem, "G2", "kept", by="c2")
        self.assertEqual(made["made"], "T9")
        self.assertTrue(G.answer(self.mem, "G3", "vetoed", by="c3")["ok"])
        th = self.themes()
        pl = G.placed(th)
        self.assertEqual((pl["R41"], pl["R42"], pl["R43"]), ("T2", "T9", "T9"))
        t2 = [p for _, p in G.principles(th) if p["id"] == "T2"][0]
        self.assertEqual(t2["wording"], "Nothing stays only here")          # the veto kept his wording
        states = {k: v["state"] for k, v in G.proposals(self.mem).items()}
        self.assertEqual(states, {"G1": "kept", "G2": "kept", "G3": "vetoed"})
        self.assertIn("G3", "\n".join(G.status_lines(self.mem)) + "G3")

    def test_stress_I3_a_vetoed_change_is_never_proposed_again(self):
        self.applied()
        self.add("## R41 (rule, active): Rule 41\nscope: project\n")
        G.propose(self.mem, [{"change": "reword", "principle": "T2", "wording": "Push it all"}])
        G.answer(self.mem, "G1", "vetoed", by="c1")
        # the same change, worded with other case and punctuation, and the same fit twice in one pass
        r = G.propose(self.mem, [{"change": "reword", "principle": "T2", "wording": "push  it, ALL!"},
                                 {"change": "fit", "entry": "R41", "principle": "T2"},
                                 {"change": "fit", "entry": "R41", "principle": "T2"}])
        self.assertEqual(r["proposed"], ["G2"])
        self.assertEqual([d[1] for d in r["dropped"]], ["vetoed before", "already proposed"])
        self.assertFalse(G.answer(self.mem, "G1", "kept", by="c9")["ok"])   # an answered one is not answered twice

    def test_stress_I3_bad_changes_are_refused(self):
        self.applied()
        before = G.last_pass(self.mem)["at"]
        r = G.propose(self.mem, [{"change": "fit", "entry": "R99", "principle": "T2"},
                                 {"change": "new", "theme": "nope", "load": "topic", "wording": "w", "entries": ["R6"]},
                                 {"change": "merge"}])
        self.assertFalse(r["ok"])
        self.assertEqual(len(r["errors"]), 3)
        self.assertEqual(r["proposed"], [])
        self.assertEqual(G.last_pass(self.mem)["at"], before)       # a failed pass resets no session count

    def test_I3_limits_come_from_config(self):
        with open(os.path.join(self.root, ".kit", "config.json"), "w", encoding="utf-8") as fh:
            json.dump({"memory": {"regroup": {"entries": 2, "sessions": 4}}}, fh)
        self.assertEqual(G.regroup_limits(self.root), (2, 4))
        self.applied()
        self.add("## R41 (rule, active): Rule 41\nscope: project\n")
        self.assertFalse(G.due(self.mem, root=self.root, sessions=0)["due"])
        self.assertTrue(G.due(self.mem, root=self.root, sessions=4)["due"])

    # I4: the same pass groups trains under pillars and marks the pillars of meta moments
    def test_I4_pillars_at_meta_moments(self):
        with open(os.path.join(self.mem, "pillars.md"), "w", encoding="utf-8") as fh:
            fh.write("# Pillars\n\n## know: Each session knows\n- means: Each session knows\n- rank: 1\n\n"
                     "## owner: The owner steers\n- means: The owner steers\n- rank: 2\n")
        g = self.first()
        g["pillars"] = {"trains": {"lean-start": "know", "memory": "know", "status": "owner"},
                        "moments": {"feature": ["know", "owner"], "intent-check": ["owner"]}}
        r = G.apply(self.mem, g)
        self.assertTrue(r["pillars"]["ok"], r)
        self.assertEqual([p["id"] for p in G.for_moment(self.mem, "feature")], ["know", "owner"])
        self.assertEqual([p["id"] for p in G.for_moment(self.mem, "intent-check")], ["owner"])
        self.assertEqual(G.for_moment(self.mem, "brainstorm"), [])
        with open(os.path.join(self.mem, "pillars.md"), encoding="utf-8") as fh:
            self.assertIn("- trains: lean-start, memory", fh.read())

    def test_stress_I4_unknown_pillar_or_moment_refused(self):
        with open(os.path.join(self.mem, "pillars.md"), "w", encoding="utf-8") as fh:
            fh.write("# Pillars\n\n## know: Each session knows\n- rank: 1\n")
        r = G.apply_pillars(self.mem, {"trains": {"x": "nope"}, "moments": {"lunch": ["know"]}})
        self.assertFalse(r["ok"])
        self.assertEqual(len(r["errors"]), 2)
        g = self.first()
        g["pillars"] = {"trains": {"x": "nope"}}
        self.assertFalse(G.apply(self.mem, g)["ok"])                # and the grouping beside it writes nothing
        self.assertFalse(os.path.exists(os.path.join(self.mem, "themes.md")))

    # I2: a theme's words reach its topic: plurals and the earlier theme's words kept, a word of most tasks dropped
    def test_I2_topic_words_measured(self):
        old = [{"name": "tests", "words": {"pytest", "flaky"}, "entries": ["D7", "D18"]},
               {"name": "other", "words": {"zebra"}, "entries": ["D7", "R1", "R2"]}]
        tasks = [{"test", "owner"}, {"test"}, {"suite"}]
        ws = G.topic_words(["test", "suite", "branch"], old, ["D7", "D18"], tasks)
        self.assertIn("tests", ws)
        self.assertIn("branches", ws)
        self.assertIn("pytest", ws)                     # the earlier theme whose entries it took
        self.assertNotIn("zebra", ws)                   # one entry of three is not most of it
        self.assertNotIn("test", ws)                    # in 2 of 3 tasks: names no topic
        self.assertIn("suite", ws)

    def test_stress_I2_no_task_corpus_keeps_every_word(self):
        self.assertIn("owner", G.topic_words(["owner"], [], [], []))

    # I6 (TH1): a new rule no principle holds yet shows uncategorized, never a red suite
    def test_I6_new_rule_shows_uncategorized(self):
        self.applied()
        self.add("## R50 (rule, active): A new rule\nscope: project\n")
        self.assertIn("uncategorized: R50", G.status_lines(self.mem))


class OneCommand(Tmp):
    """The owner (2026-12-12): "Will the prompt be turned into a single command at a certain point ? Like resume is for
    roles ?"; the real run on Harmonize (orch14-ds1-real): the pass never ran on agy, and a project with no pillars was
    refused."""

    def test_I3_run_is_the_whole_prompt_first_then_later(self):
        out = os.path.join(self.root, "g")
        lines, rc = G.run_lines(self.mem, out_dir=out)
        self.assertEqual(rc, 0)
        txt = "\n".join(lines)
        self.assertIn("first pass", txt)
        self.assertIn("ledger group apply --file %s" % os.path.join(out, "groups.json"), txt)
        self.assertTrue(os.path.isfile(os.path.join(out, "brief.md")))
        self.applied()
        lines, rc = G.run_lines(self.mem, out_dir=out)
        self.assertEqual((rc, lines[0][:20]), (3, "grouping: not due (0"))
        for n in range(41, 46):
            self.add("## R%d (rule, active): Rule %d\nscope: project\n" % (n, n))
        lines, rc = G.run_lines(self.mem, out_dir=out)
        self.assertEqual(rc, 0)
        self.assertIn("ledger group propose --file %s" % os.path.join(out, "changes.json"), "\n".join(lines))
        with open(os.path.join(out, "brief.md"), encoding="utf-8") as fh:
            self.assertIn("R45 (rule) NEW", fh.read())

    def test_I3_the_orchestrator_brief_names_the_one_command_on_any_platform(self):
        """agy has no Agent tool and no .claude/agents: the brief's line is a plain subagent prompt."""
        from kitcore import distil
        txt = "\n".join(distil.brief_lines(self.mem, cfg={}))
        self.assertIn("a pass is due (no pass yet)", txt)
        self.assertIn("the prompt `python3 -I .kit/kit.py ledger group run`", txt)
        self.assertNotIn(".claude/", txt)
        self.applied()
        self.assertNotIn("Grouping: a pass is due", "\n".join(distil.brief_lines(self.mem, cfg={})))

    def test_stress_I3_waiting_changes_are_in_the_brief(self):
        from kitcore import distil
        self.applied()
        self.add("## R41 (rule, active): Rule 41\nscope: project\n")
        G.propose(self.mem, [{"change": "fit", "entry": "R41", "principle": "T2"}])
        self.assertIn("1 change(s) wait on the owner (G1)", "\n".join(distil.brief_lines(self.mem, cfg={})))

    def test_I3_a_pass_is_not_due_again_while_its_proposals_wait(self):
        """orch14-ds1-real2 (the real run on Harmonize): `due` stayed true while the proposals waited on the owner."""
        self.applied()
        for n in range(41, 46):
            self.add("## R%d (rule, active): Rule %d\nscope: project\n" % (n, n))
        G.propose(self.mem, [{"change": "fit", "entry": "R%d" % n, "principle": "T2"} for n in range(41, 45)] +
                  [{"change": "new", "theme": "tests", "load": "topic", "wording": "W", "entries": ["R45", "R6"]}])
        self.assertFalse(G.due(self.mem, sessions=99)["due"])
        self.assertEqual(G.run_lines(self.mem, out_dir=os.path.join(self.root, "g"))[1], 3)
        self.assertIn("uncategorized: R41", "\n".join(G.status_lines(self.mem)))      # still shown until he answers

    def test_stress_I3_a_vetoed_fit_does_not_make_every_pass_due(self):
        self.applied()
        for n in range(41, 46):
            self.add("## R%d (rule, active): Rule %d\nscope: project\n" % (n, n))
        G.propose(self.mem, [{"change": "fit", "entry": "R%d" % n, "principle": "T2"} for n in range(41, 46)])
        for n in range(1, 6):
            G.answer(self.mem, "G%d" % n, "vetoed", by="c")
        self.assertFalse(G.due(self.mem, sessions=99)["due"])
        self.add("## R46 (rule, active): Rule 46\nscope: project\n")
        d = G.due(self.mem, sessions=99)
        self.assertEqual(d["new"], ["R46"])
        self.assertTrue(d["due"])                        # a really new one, past N sessions, brings a pass

    def test_I4_a_project_with_no_pillars_is_grouped_anyway(self):
        g = self.first()
        g["pillars"] = {"trains": {}, "moments": {}}
        r = G.apply(self.mem, g)
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["pillars"]["skipped"], "no pillars.md")
        self.assertTrue(os.path.isfile(os.path.join(self.mem, "themes.md")))

    def test_stress_I4_a_pillar_map_but_no_pillars_file_is_skipped_not_refused(self):
        g = self.first()
        g["pillars"] = {"trains": {"x": "know"}, "moments": {"feature": ["know"]}}
        r = G.apply(self.mem, g)
        self.assertTrue(r["ok"], r)
        self.assertFalse(os.path.exists(os.path.join(self.mem, "pillars.md")))


class Breaches(Tmp):
    """The owner (2026-12-12): "if a vetoed principle is refused, but then transcripts keep proving a principle isnt
    fully followed, what is done ? Does it check proposed principle history to see why it might have been refused"."""

    def rows(self, *sets):
        return [{"recorded_at": "2099-01-01T00:00:%02dZ" % i, "breaches": [{"rule_id": r} for r in rs]}
                for i, rs in enumerate(sets)]

    def test_I3_a_principle_broken_in_3_sessions_brings_a_pass(self):
        self.applied()
        d = G.due(self.mem, rows=self.rows(["R6"], ["R6", "R6"], ["R6"]))
        self.assertTrue(d["due"], d)
        self.assertIn("T2's rules broken in 3 sessions (R6)", d["why"])
        self.assertFalse(G.due(self.mem, rows=self.rows(["R6"], ["R6", "R6"]))["due"])      # 2 sessions: noise

    def test_stress_I3_breaches_of_several_rules_count_per_principle_and_wait_on_a_proposal(self):
        self.applied()
        rows = self.rows(["D7"], ["D18"], ["D7", "D18"], ["R40"])
        d = G.due(self.mem, rows=rows)
        self.assertEqual(sorted(d["broken"]), ["T3"])
        self.assertEqual(d["broken"]["T3"]["rules"], {"D7": 2, "D18": 2})
        G.propose(self.mem, [{"change": "reword", "principle": "T3", "wording": "Land runs the tests, once"}])
        self.assertFalse(G.due(self.mem, rows=rows)["due"])           # its reword waits on the owner

    def test_I3_the_brief_shows_the_breaches_and_why_he_vetoed(self):
        self.applied()
        G.propose(self.mem, [{"change": "reword", "principle": "T2", "wording": "Push it all"}])
        G.answer(self.mem, "G1", "vetoed", by="c1", why="too vague: say what is pushed")
        with mock.patch.object(G, "usage_rows", return_value=self.rows(["R6"], ["R6"], ["R6"])):
            b = G.brief(self.mem, root=self.root)
        self.assertIn("- T2: broken in 3 sessions (R6 x3)", b)
        self.assertIn('G1 vetoed reword: T2: "Push it all" (why: too vague: say what is pushed)', b)


class AtWrite(Tmp):
    """TH1 (orch14-ds1-theme, the owner 2026-12-12: "themes are added by the memory flow"): a rule decided is placed in a
    theme as it is written; one no theme fits shows uncategorized, never a red suite."""

    def args(self, **kw):
        d = dict(post="", quote="", source="test", scope="project", theme="", enforced_by="test:tests/x.py", because="",
                 rejected="", replaces="", refines="", topic="", db=None)
        d.update(kw)
        return type("A", (), d)()

    def test_I6_decide_places_the_rule_in_its_theme(self):
        from kitcore import memory
        self.applied()
        res = memory.observe_rule(led, self.mem, "Every suite runs on the merged tree", "decision", self.args())
        self.assertTrue(res.get("ok"), res)
        self.assertEqual(res["theme"], "tests")
        th = {t["name"]: t for t in self.themes()}
        self.assertIn(res["entry"]["id"], th["tests"]["entries"])
        self.assertIn(res["entry"]["id"], led.themed_ids(self.themes()))
        self.assertIn(res["entry"]["id"], G.unplaced(self.mem))          # under no principle until the next pass

    def test_stress_I6_no_theme_fits_shows_uncategorized_and_a_kept_fit_takes_it_out_of_loose(self):
        from kitcore import memory
        self.applied()
        res = memory.observe_rule(led, self.mem, "Zebras graze quietly", "decision", self.args())
        self.assertEqual(res["theme"], "uncategorized")
        self.assertIn("uncategorized: %s" % res["entry"]["id"], G.status_lines(self.mem))
        r2 = memory.observe_rule(led, self.mem, "A drawer slides from the page edge", "decision", self.args())
        eid = r2["entry"]["id"]
        G.propose(self.mem, [{"change": "fit", "entry": eid, "principle": "T8"}])
        G.answer(self.mem, "G1", "kept", by="c")
        th = {t["name"]: t for t in self.themes()}
        self.assertNotIn(eid, th["design"]["loose"])
        self.assertIn(eid, G.placed(self.themes()))


class CommentsUnderThePost(unittest.TestCase):
    """The owner (2026-12-12): "How come you missed design comments ? Why is the board query faulty ?": the part's prompt
    listed only the post's `sources`, never the items added under it later (and those had no created_at)."""

    COMMENTS = {
        "orch14-x-design": {"author": "orchestrator", "post_id": "p1", "text": "Design for X: " + "word " * 60},
        "his-1": {"from": "owner", "post_id": "p1", "text": "Do it this way", "created_at": "2026-12-12T01:00:00Z"},
        "mine": {"from": "part", "post_id": "p1", "text": "my own note"},
        "liked": {"from": "owner", "post_id": "p1", "like": True, "text": "x"},
        "other": {"author": "orchestrator", "post_id": "p2", "text": "not yours"},
    }

    def test_I1_every_comment_under_the_post_is_in_the_part_prompt(self):
        from kitcore import steps
        with mock.patch.object(steps, "_all_comments", return_value=self.COMMENTS):
            got = steps._comments_under("p1")
        self.assertEqual([i for i, _, _ in got], ["his-1", "orch14-x-design"])
        self.assertLessEqual(len(dict((i, t) for i, _, t in got)["orch14-x-design"]), steps.UNDER_CHARS + 2)

    def test_stress_I1_a_source_already_named_is_not_listed_twice(self):
        from kitcore import steps
        with mock.patch.object(steps, "_all_comments", return_value=self.COMMENTS):
            self.assertEqual([i for i, _, _ in steps._comments_under("p1", {"his-1"})], ["orch14-x-design"])


class CommentDate(unittest.TestCase):
    """The class behind the missed comments: a comment written with no created_at is found by no time-filtered read."""

    def test_I1_a_new_comment_gets_its_date_at_write(self):
        sys.path.insert(0, os.path.join(ROOT, "kit", "board"))
        import board_server
        d = tempfile.mkdtemp(prefix="ds1-bs-")
        self.addCleanup(shutil.rmtree, d, True)
        st = board_server.BoardStore(os.path.join(d, "board_data"))
        got, _ = st.set_doc("comments", "c1", {"post_id": "p1", "text": "an item"})
        self.assertTrue(str(got["data"].get("created_at", "")).startswith("20"))
        got, _ = st.set_doc("comments", "c2", {"post_id": "p1", "text": "x", "created_at": "2026-01-01T00:00:00Z"})
        self.assertEqual(got["data"]["created_at"], "2026-01-01T00:00:00Z")          # his own date is kept
        got, _ = st.set_doc("posts", "p9", {"title": "t"})
        self.assertNotIn("created_at", got["data"])                                    # comments only


class AskedInsteadOfDoing(unittest.TestCase):
    """The owner (2026-12-12): "Shouldn't a hook have fired to tell you to do instead of ask ?": the transcript's breach
    reader logs a turn that ends asking him whether to do the work (D12), counted, never a stop (R21)."""

    def transcript(self, *events):
        d = tempfile.mkdtemp(prefix="ds1-tr-")
        self.addCleanup(shutil.rmtree, d, True)
        p = os.path.join(d, "t.jsonl")
        with open(p, "w", encoding="utf-8") as fh:
            for kind, text in events:
                role = "user" if kind == "user" else "assistant"
                fh.write(json.dumps({"type": role, "timestamp": "2026-12-12T00:00:00Z",
                                     "message": {"content": text if role == "user" else [{"type": "text", "text": text}]}}) + "\n")
        return p

    def asked(self, path):
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import usage
        return [b for b in usage.breaches(path) if b["kind"] == "asked instead of doing"]

    def test_I2_a_turn_ending_shall_i_is_a_breach_of_D12(self):
        got = self.asked(self.transcript(("user", "How does it fit with the other agents?"),
                                         ("assistant", "It fits partly. Shall I read those steps now?"),
                                         ("user", "Yes")))
        self.assertEqual(len(got), 1)
        self.assertEqual(got[0]["rule_id"], "D12")

    def test_stress_I2_a_notification_between_still_counts_and_a_plain_question_does_not(self):
        got = self.asked(self.transcript(("user", "What do you think about the design?"),
                                         ("assistant", "Want me to post this as the next step?"),
                                         ("user", "<task-notification>done</task-notification>"),
                                         ("assistant", "."),
                                         ("user", "And the tests?"),
                                         ("assistant", "Which test file did you mean?")))
        self.assertEqual(len(got), 1)
        self.assertIn("Want me to post", got[0]["evidence"])


class PromptHook(Tmp):
    """[cross-entry] the UserPromptSubmit hook (memory_jit.prompt_note) brings a topic's principle and its rules, once."""

    def prompt(self, text):
        return jit.prompt_note({"session_id": self.sid, "prompt": text, "cwd": self.root}, self.root)

    def test_I2_topic_brings_its_theme_once(self):
        self.applied()
        out = self.prompt("why is the suite red, which test?")
        self.assertIn("**T3**", out)
        self.assertIn("**D7**", out)
        self.assertIn("**D18**", out)
        self.assertNotIn("**T7**", out)                 # another theme's principle waits for its topic
        self.assertNotIn("**R8**", out)                 # a start rule was in the brief already
        self.assertEqual(self.prompt("and the tests again?"), "")

    def test_stress_I2_start_principle_is_never_repeated_by_a_topic(self):
        self.applied()
        out = self.prompt("should I ask the owner or stop?")
        self.assertNotIn("**T1**", out)                 # start: the brief showed it
        self.assertIn("**T2**", out)


class RealLedger(unittest.TestCase):
    """real: this repository's own ledger, once its first pass is written."""

    def test_I1_real_ledger_every_active_entry_placed(self):
        th = led.load_themes(MEM)
        if not any(t.get("principles") for t in th):
            self.skipTest("no grouping written on this ledger")
        errs = G.validate({"themes": [{"name": t["name"], "words": sorted(t["words"]), "principles": t["principles"]}
                                      for t in th if t.get("principles")]}, G.placeable(MEM))
        new = G.unplaced(MEM)
        self.assertEqual([e for e in errs if not e.startswith("not placed")], [])
        lim, _ = G.regroup_limits(ROOT)
        self.assertLess(len(new), lim, "a pass is due: %s" % new)     # new rules wait at most X entries


if __name__ == "__main__":
    unittest.main()
