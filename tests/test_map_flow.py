"""MAP1: `kit.py map flow`, water run through the map from one point (scripts/kit_map.py flow).

The fixture is test_map's miniature of the owner's French repo: the round screen (app/jeu/ronde.tsx) posts its action
to /api/jeu/action, whose Zod schema keeps partieId and action and silently drops `feuilles`, and whose handler reads
the `partie` table through lib/jeu.ts. Each test is named for the intent case it proves (I1..I7 on the post).
"""
import json
import os
import re
import shutil
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import kit_map  # noqa: E402
from test_map import TS_FILES, make  # noqa: E402

KIT = os.path.join(ROOT, "scripts", "kit.py")
SCREEN = "app/jeu/ronde.tsx"
ROUTE = "route:POST /api/jeu/action"
SCHEMA = "schema:app/api/jeu/action/route.ts#Corps"
TABLE = "table:partie"


def edit(root, rel, old, new):
    p = os.path.join(root, rel)
    with open(p, encoding="utf-8") as fh:
        s = fh.read()
    assert old in s, (old, rel)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(s.replace(old, new))


def kit(root, *args):
    r = subprocess.run([sys.executable, "-I", KIT, "map", "flow"] + list(args) + ["--root", root],
                       capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout + r.stderr


class Flow(unittest.TestCase):
    def setUp(self):
        self.root = make(TS_FILES, git=False)
        kit_map.build(self.root, run_gens=False)   # the plumbing as install draws it

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def reached(self, res):
        return {t["id"] for t in res["things"]}

    # I1: poured at a screen, the water reaches its route, the schema and the table, each check run live
    def test_I1_walk_from_the_round_screen_reaches_route_schema_and_table(self):
        res = kit_map.flow(self.root, SCREEN)
        self.assertEqual(res["starts"], ["file:" + SCREEN])
        self.assertTrue({ROUTE, SCHEMA, TABLE} <= self.reached(res), self.reached(res))
        self.assertIsNone(res["leak"])
        kinds = {r["kind"] for r in res["links"]}
        self.assertTrue({"calls", "validates", "touches", "sends", "accepts"} <= kinds, kinds)
        self.assertTrue(all(r["status"] == "ok" for r in res["links"]), [r for r in res["links"] if r["status"] != "ok"])
        rc, out = kit(self.root, SCREEN)
        self.assertEqual(rc, 0, out)
        self.assertIn(ROUTE, out)
        self.assertIn(TABLE, out)

    def test_stress_I1_water_runs_upstream_from_the_table_back_to_the_screen(self):
        res = kit_map.flow(self.root, TABLE, depth=2)   # links are followed against their direction too
        self.assertIn("file:" + SCREEN, self.reached(res))
        res = kit_map.flow(self.root, "POST /api/jeu/action", depth=1)   # a route as the method and path he types
        self.assertEqual(res["starts"], [ROUTE])
        self.assertTrue({"file:" + SCREEN, SCHEMA, TABLE} <= self.reached(res))

    # I2: a field renamed on one side is the leak: the first link whose live check fails, and a non-zero exit
    def test_I2_a_field_renamed_in_the_schema_is_named_as_the_leak(self):
        edit(self.root, "app/api/jeu/action/route.ts", "partieId: z.number()", "idPartie: z.number()")
        res = kit_map.flow(self.root, SCREEN)
        self.assertIsNotNone(res["leak"], res["links"])
        self.assertEqual((res["leak"]["kind"], res["leak"]["field"]), ("accepts", "partieId"))
        self.assertIn("partieId", res["leak"]["why"])
        rc, out = kit(self.root, SCREEN)
        self.assertEqual(rc, 1, out)
        self.assertIn("LEAK: %s -accepts partieId-> %s" % (SCHEMA, ROUTE), out)
        self.assertLess(out.index("LEAK"), out.index("ok  "))   # the leak comes before what holds

    def test_stress_I2_a_field_renamed_on_the_screen_side_and_a_map_never_rebuilt(self):
        edit(self.root, SCREEN, "JSON.stringify({ partieId, action })", "JSON.stringify({ idPartie: partieId, action })")
        edit(self.root, SCREEN, "export function Ronde({ partieId, lot }: { partieId: number; lot: number })",
             "export function Ronde({ idp, lot }: { idp: number; lot: number })")
        edit(self.root, SCREEN, "`/api/jeu/${partieId}/etat`", "`/api/jeu/${idp}/etat`")
        edit(self.root, SCREEN, "{ idPartie: partieId, action }", "{ idPartie: idp, action }")
        res = kit_map.flow(self.root, SCREEN, depth=1)   # the old map, the new code: the water finds the break
        leaks = [r for r in res["links"] if r["status"] == "leak"]
        self.assertTrue(any(r["kind"] == "sends" and r.get("field") == "partieId" for r in leaks), res["links"])
        self.assertEqual(res["leak"], leaks[0])
        os.remove(os.path.join(self.root, "lib/jeu.ts"))   # a pipe gone altogether
        res = kit_map.flow(self.root, ROUTE, to=TABLE)
        self.assertEqual(res["leak"]["kind"], "touches")

    # I3: a question in plain words finds its starting things by name, accents ignored, in one screen
    def test_I3_ask_starts_at_the_named_things_and_fits_one_screen(self):
        res = kit_map.flow(self.root, ask="where does the ronde screen send its action")
        self.assertIn("file:" + SCREEN, res["starts"])
        self.assertIn(ROUTE, self.reached(res))
        rc, out = kit(self.root, "--ask", "where does the ronde screen send its action")
        self.assertEqual(rc, 0, out)
        self.assertLessEqual(len(out.strip().splitlines()), kit_map.FLOW_SCREEN, out)
        self.assertIn("feuilles", out)

    def test_stress_I3_ask_with_accents_capitals_and_words_hidden_inside_other_names(self):
        res = kit_map.flow(self.root, ask="Où la RONDE envoie-t-elle son ACTION ?")
        self.assertIn("file:" + SCREEN, res["starts"])
        self.assertNotIn("file:tsconfig.json", res["starts"])   # "son" is inside "json", not one of its words
        big = make(dict(TS_FILES, **{"lib/extra%d.ts" % i: "export const action%d = %d;\n" % (i, i) for i in range(60)}), git=False)
        try:
            kit_map.build(big, run_gens=False)
            rc, out = kit(big, "--ask", "action ronde partie schema", "--depth", "3")
            self.assertLessEqual(len(out.strip().splitlines()), kit_map.FLOW_SCREEN, out)
        finally:
            shutil.rmtree(big, ignore_errors=True)

    # I4: --to gives only the path between two points
    def test_I4_to_gives_only_the_path_from_the_screen_to_the_table(self):
        res = kit_map.flow(self.root, SCREEN, to=TABLE)
        self.assertEqual([(r["from"], r["kind"], r["to"]) for r in res["links"]],
                         [("file:" + SCREEN, "calls", ROUTE), (ROUTE, "touches", TABLE)])

    def test_stress_I4_no_path_between_unlinked_points_says_so(self):
        res = kit_map.flow(self.root, "app/big.ts", to=TABLE)
        self.assertTrue(res.get("no_path"))
        self.assertEqual(res["links"], [])
        self.assertIn("NO PATH", kit_map.render_flow(res))

    # I5: the flags on things the water passes come with it (the dropped `feuilles` field)
    def test_I5_the_dropped_feuilles_field_is_flagged_on_the_walk(self):
        res = kit_map.flow(self.root, SCREEN)
        hit = [f for f in res["flags"] if f["kind"] == "dropped-field" and "feuilles" in f["text"]]
        self.assertEqual(len(hit), 1, res["flags"])
        self.assertTrue(hit[0]["still"])
        self.assertIn("FLAG dropped-field", kit_map.render_flow(res))

    def test_stress_I5_a_flag_comes_even_on_a_bare_path_and_says_when_it_is_gone(self):
        res = kit_map.flow(self.root, SCREEN, to=ROUTE)
        self.assertTrue(any("feuilles" in f["text"] for f in res["flags"]))
        edit(self.root, SCREEN, "...(lot > 1 ? { feuilles: lot } : {})", "")
        res = kit_map.flow(self.root, SCREEN, to=ROUTE)
        f = [f for f in res["flags"] if "feuilles" in f["text"]][0]
        self.assertFalse(f["still"])
        self.assertIn("no longer in the code", kit_map.render_flow(res))

    # I6 [outside]: a point the map does not know says so and names the nearest
    def test_I6_an_unknown_point_lists_the_nearest_names(self):
        rc, out = kit(self.root, "app/jeu/rond.tsx")
        self.assertEqual(rc, 2, out)
        self.assertIn("NOT ON THE MAP", out)
        self.assertIn("file:" + SCREEN, out)

    def test_stress_I6_a_question_of_only_small_words_and_no_map_yet(self):
        res = kit_map.flow(self.root, ask="what is it and how")
        self.assertIsNotNone(res["unknown"])
        shutil.rmtree(os.path.join(self.root, ".board"))   # no map: flow builds it first
        res = kit_map.flow(self.root, SCREEN)
        self.assertTrue(res["built_now"])
        self.assertIn(ROUTE, self.reached(res))

    # I7 [outside]: a link drawn in by hand that only a browser sees is a probe, never run nor called a leak
    def test_I7_an_added_browser_probe_is_shown_but_never_a_leak(self):
        added = {"things": [{"id": "page:ronde", "kind": "page", "name": "the round page",
                             "check": {"probe": "open /jeu and see the round"}}],
                 "links": [{"from": "file:" + SCREEN, "to": "page:ronde", "kind": "renders",
                            "check": {"probe": "the round screen shows on /jeu"}}]}
        with open(os.path.join(self.root, ".board", "map-added.json"), "w", encoding="utf-8") as fh:
            json.dump(added, fh)
        res = kit_map.flow(self.root, SCREEN, depth=1)
        probes = [r for r in res["links"] if r["status"] == "probe"]
        self.assertTrue(any(r["to"] == "page:ronde" for r in probes), res["links"])
        self.assertIsNone(res["leak"])

    def test_stress_I7_an_added_link_whose_real_check_fails_is_a_leak(self):
        added = {"things": [], "links": [{"from": "file:" + SCREEN, "to": TABLE, "kind": "reads",
                                          "check": {"file": SCREEN, "contains": "colonneDisparue"}}]}
        with open(os.path.join(self.root, ".board", "map-added.json"), "w", encoding="utf-8") as fh:
            json.dump(added, fh)
        res = kit_map.flow(self.root, SCREEN, depth=1)
        self.assertEqual((res["leak"]["kind"], res["leak"]["to"]), ("reads", TABLE))

    def test_json_output_carries_every_link_with_its_check(self):
        rc, out = kit(self.root, SCREEN, "--json")
        self.assertEqual(rc, 0, out)
        d = json.loads(out)
        self.assertTrue(all("check" in r and "status" in r for r in d["links"]))
        self.assertIn(TABLE, {t["id"] for t in d["things"]})



# ── MAP5: `map flow --flows <file>` on a file with subcommands lists them ─────────────────────────────────────

CLI_FILES = {
    "tool.py": '''"""A tool with subcommands."""
import argparse
import subprocess


def add_item(name):
    """Add one item to the list file."""
    with open("items.txt", "a") as fh:
        fh.write(name)


def remove_item(name):
    subprocess.run(["rm", name])


def main():
    ap = argparse.ArgumentParser()
    sp = ap.add_subparsers(dest="cmd")
    a = sp.add_parser("add", help="add an item to the list")
    a.add_argument("name")
    r = sp.add_parser("remove")
    r.add_argument("name")
    args = ap.parse_args()
    if args.cmd == "add":
        add_item(args.name)
    elif args.cmd == "remove":
        remove_item(args.name)


if __name__ == "__main__":
    main()
''',
    "store.py": '''"""Saves things."""


def save(x):
    """Write x to disk."""
    with open("x.txt", "w") as fh:
        fh.write(x)
''',
    "pure.py": '''"""Pure helpers."""


def double(x):
    return 2 * x
''',
}


class FlowsOnAFile(unittest.TestCase):
    """MAP5 I5: `--flows <file>` names the file's commands (with their help) instead of NO FLOW."""

    @classmethod
    def setUpClass(cls):
        cls.root = make(CLI_FILES, git=False)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, ignore_errors=True)

    def test_I5_a_file_with_subcommands_lists_them_with_their_help(self):
        rc, out = kit(self.root, "tool.py", "--flows")
        self.assertEqual(rc, 0, out)
        self.assertNotIn("NO FLOW", out)
        self.assertIn("COMMANDS in tool.py (2)", out)
        self.assertIn("tool.py add: add an item to the list", out)
        self.assertIn("tool.py remove", out)
        rc, out = kit(self.root, "tool.py add", "--flows")        # the next call names one: its flow
        self.assertEqual(rc, 0, out)
        self.assertIn("FLOW cli:tool.py add", out)
        self.assertIn("add_item()", out)

    def test_stress_I5_any_spelling_of_the_path_and_a_file_with_no_command(self):
        for spelling in ("./tool.py", os.path.join(self.root, "tool.py")):
            rc, out = kit(self.root, spelling, "--flows")
            self.assertEqual(rc, 0, out)
            self.assertIn("COMMANDS in tool.py (2)", out)
        rc, out = kit(self.root, "store.py", "--flows")           # no command: the functions that land water
        self.assertEqual(rc, 0, out)
        self.assertIn("FUNCTIONS in store.py that land water (1", out)
        self.assertIn("save(): Write x to disk.", out)
        rc, out = kit(self.root, "pure.py", "--flows")            # nothing at all: said, with what to do instead
        self.assertEqual(rc, 2, out)
        self.assertIn("NO FLOW: pure.py holds no command", out)
        self.assertIn("`map flow pure.py`", out)
        rc, out = kit(self.root, "nothing-here", "--flows")       # not a file: the words search, as before
        self.assertEqual(rc, 2, out)
        self.assertIn("NO FLOW: nothing the words name", out)


class FlowsOnThisRepo(unittest.TestCase):
    """MAP5 I7 [goal]: on this repo, `kit.py map flow scripts/kit.py --flows` lists kit.py's commands."""

    def test_I7_goal_kit_py_lists_its_commands(self):
        r = subprocess.run([sys.executable, "-I", KIT, "map", "flow", "scripts/kit.py", "--flows"], cwd=ROOT,
                           capture_output=True, text=True, timeout=300)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("NO FLOW", r.stdout)
        m = re.search(r"COMMANDS in scripts/kit.py \((\d+)\)", r.stdout)
        self.assertTrue(m and int(m.group(1)) >= 40, r.stdout[:400])
        for cmd in ("kit.py checkpoint:", "kit.py ask:"):
            self.assertIn(cmd, r.stdout)
        r = subprocess.run([sys.executable, "-I", KIT, "map", "flow", "kit/board/board_server.py", "--flows"], cwd=ROOT,
                           capture_output=True, text=True, timeout=300)
        self.assertIn("ROUTES in kit/board/board_server.py", r.stdout)


if __name__ == "__main__":
    unittest.main()
