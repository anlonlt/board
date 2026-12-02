"""M1: `kit.py map`, a map of any project generated from its code (scripts/kit_map.py).

Fixtures are small Python and TypeScript projects that carry, in miniature, the three join bugs the 2026-11-25 audit
of the owner's French repo found and no hand-written doc showed: a field the UI sends that the Zod schema drops, a
field the server sends that no screen reads, a write route with no CSRF check. The map must flag each, fit its
overview in one screen, and refuse to pass `--check` once the code moved.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import kit_map  # noqa: E402

KIT = os.path.join(ROOT, "scripts", "kit.py")

TS_FILES = {
    "tsconfig.json": '{ "compilerOptions": { "paths": { "@/*": ["./*"] } } }',
    "db/schema.ts": '''import { pgTable, integer, text } from "drizzle-orm/pg-core";
export const equipe = pgTable("equipe", { id: integer("id"), nom: text("nom") });
export const partie = pgTable("partie", { id: integer("id"), etat: text("etat") });
''',
    "lib/auth.ts": '''/* Who is asking, and from where. */
export function utilisateurCourant() { return null; }
export function origineValide(req: Request) { return true; }
''',
    "lib/moteur/faussaire.ts": '''/* The engine: pure rules of the game. */
export const COUT = 3;
export function appliquer(etat: unknown) { return etat; }
''',
    "lib/moteur/index.ts": '''export * from "./faussaire";
''',
    "lib/jeu.ts": '''/* The game's persistence. */
import { partie } from "@/db/schema";
export async function lirePartie(bd: any, id: number) { return bd.select().from(partie); }
''',
    "app/api/jeu/action/route.ts": '''import { z } from "zod";
import { origineValide, utilisateurCourant } from "@/lib/auth";
import { lirePartie } from "@/lib/jeu";
const Corps = z.object({
  partieId: z.number(),
  action: z.discriminatedUnion("type", [
    z.object({ type: z.literal("corrompre"), domaine: z.string() }),
    z.object({ type: z.literal("voter"), cible: z.number() }),
  ]),
});
export async function POST(req: Request) {
  if (!origineValide(req)) return Response.json({}, { status: 403 });
  const moi = utilisateurCourant();
  const corps = Corps.safeParse(await req.json());
  await lirePartie(null, 1);
  return Response.json({ ok: true });
}
''',
    "app/api/jeu/[id]/etat/route.ts": '''import { utilisateurCourant } from "@/lib/auth";
export async function GET(req: Request) {
  utilisateurCourant();
  return Response.json({ joueurs: [], activiteParFenetre: {} });
}
''',
    "app/api/equipes/route.ts": '''import { z } from "zod";
import { equipe } from "@/db/schema";
import { utilisateurCourant } from "@/lib/auth";
const Corps = z.object({ groupeId: z.number(), equipes: z.array(z.string()) });
export async function POST(requete: Request) {
  const moi = utilisateurCourant();
  const c = Corps.safeParse(await requete.json());
  await bd.delete(equipe);
  return Response.json({ ok: true });
}
''',
    "app/api/vieux/route.ts": '''export async function GET() { return Response.json({}); }
''',
    "app/jeu/ronde.tsx": '''"use client";
/* The round screen: what a player sees and does during a round. */
import { COUT } from "@/lib/moteur";
type Vue = {
  joueurs: number[];
  activiteParFenetre: Record<string, number[]>;
};
export function Ronde({ partieId, lot }: { partieId: number; lot: number }) {
  async function agir(action: Record<string, unknown>) {
    await fetch("/api/jeu/action", {
      method: "POST",
      body: JSON.stringify({ partieId, action }),
    });
  }
  async function sonder(vue: Vue) {
    const r = await fetch(`/api/jeu/${partieId}/etat`);
    return vue.joueurs.length + COUT;
  }
  return <button onClick={() => agir({ type: "corrompre", domaine: "x", ...(lot > 1 ? { feuilles: lot } : {}) })} />;
}
''',
    "app/equipes/composer.tsx": '''export async function composer(groupeId: number) {
  await fetch("/api/equipes", { method: "POST", body: JSON.stringify({ groupeId, equipes: [] }) });
}
''',
    "tests/unit/faussaire.test.ts": '''import { appliquer } from "@/lib/moteur/faussaire";
test("x", () => appliquer({}));
''',
    "app/big.ts": "export const A = 1;\n" + "// filler\n" * 1501,
}

PY_FILES = {
    "pkg/__init__.py": '"""The package: a tiny shop."""\n',
    "pkg/store.py": '''"""Where the goods are kept."""
import json
from pkg import util


class Store:
    pass


def add(item):
    return util.clean(item)


def _private():
    pass
''',
    "pkg/util.py": '''"""Small helpers for the store."""


def clean(x):
    return x.strip()
''',
    "app.py": '''"""The web front of the shop."""
from flask import Flask
from pkg.store import add
app = Flask(__name__)


@app.route("/items", methods=["POST"])
def new_item():
    return add("x")


if __name__ == "__main__":
    app.run()
''',
    "tests/test_store.py": '''import unittest
from pkg.store import add


class T(unittest.TestCase):
    def test_add(self):
        self.assertEqual(add(" a "), "a")
''',
}


def rd(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def make(files, git=True):
    d = tempfile.mkdtemp(prefix="kitmap-")
    for rel, text in files.items():
        p = os.path.join(d, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(text)
    if git:
        env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
        for cmd in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "fixture"]):
            subprocess.run(["git", "-C", d] + cmd, check=True, capture_output=True, env=env)
    return d


class TypeScriptJoins(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = make(TS_FILES)
        cls.out = os.path.join(cls.root, ".board", "map")
        cls.d, _ = kit_map.build(cls.root, run_gens=False)
        cls.kinds = [f["kind"] for f in cls.d["flags"]]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, ignore_errors=True)

    def flag(self, kind, word):
        return [f for f in self.d["flags"] if f["kind"] == kind and word in f["text"]]

    def test_a_field_sent_inside_a_union_member_but_dropped_by_the_schema_is_flagged(self):
        hit = self.flag("dropped-field", "action.feuilles")
        self.assertEqual(len(hit), 1, self.d["flags"])
        self.assertIn("app/jeu/ronde.tsx", hit[0]["text"])
        self.assertIn('type "corrompre"', hit[0]["text"])
        self.assertIn("silently drops", hit[0]["text"])
        self.assertFalse(self.flag("dropped-field", "domaine"))

    def test_a_write_route_with_no_csrf_check_is_flagged_and_one_with_it_is_not(self):
        self.assertTrue(self.flag("no-csrf", "POST /api/equipes"))
        self.assertFalse([f for f in self.d["flags"] if f["kind"].startswith("no-") and "/api/jeu/action" in f["text"]])

    def test_a_field_the_server_sends_that_no_screen_reads_is_flagged(self):
        self.assertTrue(self.flag("never-read", "activiteParFenetre"))
        self.assertFalse(self.flag("never-read", "joueurs"))

    def test_a_handler_nothing_calls_and_a_big_file_are_flagged(self):
        self.assertTrue(self.flag("uncalled", "GET /api/vieux"))
        self.assertFalse(self.flag("uncalled", "/api/jeu/action"))
        self.assertTrue(self.flag("big-file", "app/big.ts"))

    def test_the_joins_row_has_sent_accepted_handler_tables_tests(self):
        row = next(j for j in self.d["joins"] if j["route"] == "route:POST /api/jeu/action")
        self.assertIn("partieId", row["sent"])
        self.assertIn("action.feuilles", row["sent"])
        self.assertIn("action[type=corrompre].domaine", row["accepts"])
        self.assertEqual(row["handler"], "app/api/jeu/action/route.ts")
        self.assertIn("partie (via lib/jeu.ts)", row["tables"])
        self.assertTrue(any(c.startswith("app/jeu/ronde.tsx:") for c in row["callers"]))
        eq = next(j for j in self.d["joins"] if j["route"] == "route:POST /api/equipes")
        self.assertIn("equipe", eq["tables"])
        self.assertEqual(eq["guards"], {"csrf": False, "auth": True})
        etat = next(j for j in self.d["joins"] if j["path"] == "/api/jeu/[id]/etat")
        self.assertTrue(etat["callers"], "a template URL `/api/jeu/${id}/etat` reaches the [id] route")

    def test_the_overview_fits_one_screen_and_names_the_flags(self):
        ov = rd(os.path.join(self.out, "overview.md"))
        self.assertLessEqual(ov.count("\n"), kit_map.MAX_OVERVIEW)
        for word in ("action.feuilles", "POST /api/equipes writes with no CSRF", "activiteParFenetre"):
            self.assertIn(word, ov)
        self.assertIn("built from", ov)

    def test_a_feature_card_names_the_engine_the_screen_and_the_route(self):
        self.assertIn("jeu", [f["feature"] for f in self.d["features"]])
        card = rd(os.path.join(self.out, "areas", "feature-jeu.md"))
        self.assertIn("app/jeu/ronde.tsx", card)
        self.assertIn("POST /api/jeu/action", card)
        self.assertIn("lib/moteur/faussaire.ts", card, "the barrel @/lib/moteur resolves to the file that exports COUT")
        self.assertIn("Start here:", card)

    def test_map_json_is_things_links_flags_and_every_link_has_a_check(self):
        d = json.loads(rd(os.path.join(self.out, "map.json")))
        for key in ("things", "links", "flags", "commit", "fingerprint", "joins", "areas"):
            self.assertIn(key, d)
        self.assertTrue(d["links"])
        self.assertTrue(all(ln.get("check") for ln in d["links"]))
        kinds = {ln["kind"] for ln in d["links"]}
        self.assertTrue({"imports", "calls", "validates", "touches", "tests", "handled-by"} <= kinds, kinds)

    def test_check_passes_fresh_and_refuses_once_the_code_changed(self):
        rc, msg = kit_map.check(self.root)
        self.assertEqual(rc, 0, msg)
        p = os.path.join(self.root, "app", "equipes", "composer.tsx")
        old = rd(p)
        try:
            with open(p, "a", encoding="utf-8") as fh:
                fh.write("\nexport const Y = 2;\n")
            rc, msg = kit_map.check(self.root)
            self.assertEqual(rc, 1)
            self.assertIn("STALE", msg)
            self.assertIn("app/equipes/composer.tsx", msg)
        finally:
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(old)

    def test_check_reruns_each_link_and_fails_when_one_no_longer_holds(self):
        mp = os.path.join(self.out, "map.json")
        orig = rd(mp)
        try:
            d = json.loads(orig)
            ln = next(x for x in d["links"] if x["kind"] == "calls")
            ln["check"]["contains"] = "/api/never-written-anywhere"
            with open(mp, "w", encoding="utf-8") as fh:
                json.dump(d, fh)
            rc, msg = kit_map.check(self.root)
            self.assertEqual(rc, 1)
            self.assertIn("link checks fail", msg)
        finally:
            with open(mp, "w", encoding="utf-8") as fh:
                fh.write(orig)


class PythonAreas(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = make(PY_FILES, git=False)
        cls.out = os.path.join(cls.root, "mapout")
        cls.d, _ = kit_map.build(cls.root, cls.out, run_gens=False)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, ignore_errors=True)

    def test_python_reader_functions_classes_imports(self):
        f = kit_map.read_py("pkg/store.py", PY_FILES["pkg/store.py"])
        self.assertEqual(f["exports"], ["Store", "add()"])
        self.assertIn("pkg", [i["from"] for i in f["imports"]])
        self.assertEqual(f["doc"], "Where the goods are kept.")
        app = kit_map.read_py("app.py", PY_FILES["app.py"])
        self.assertEqual(app["routes"], [{"method": "POST", "path": "/items", "handler": "new_item"}])
        self.assertTrue(app["main"])

    def test_area_card_files_exports_imports_both_ways_and_tests(self):
        card = rd(os.path.join(self.out, "areas", "pkg.md"))
        self.assertIn("For: The package: a tiny shop.", card)
        self.assertIn("| pkg/store.py |", card)
        self.assertIn("Store, add()", card)
        self.assertIn("app.py ((root)) x1", card)        # what imports it
        self.assertIn("tests/test_store.py", card)        # its tests
        self.assertNotIn("_private", card)

    def test_without_git_the_map_still_builds_and_checks(self):
        self.assertIsNone(self.d["commit"])
        rc, msg = kit_map.check(self.root, self.out)
        self.assertEqual(rc, 0, msg)


class Generators(unittest.TestCase):
    def test_the_projects_own_generators_run_are_linked_and_rerun_by_check(self):
        root = make(PY_FILES, git=False)
        try:
            os.makedirs(os.path.join(root, ".kit"))
            gen = [{"name": "carte", "run": "%s -c \"print('CARTE: a jour')\"" % sys.executable, "area": "pkg"}]
            with open(os.path.join(root, ".kit", "config.json"), "w") as fh:
                json.dump({"map": gen}, fh)
            d, out = kit_map.build(root)
            self.assertEqual(d["generators"][0]["rc"], 0)
            self.assertIn("CARTE: a jour", rd(os.path.join(out, "gen", "carte.txt")))
            self.assertIn("[output](../gen/carte.txt)", rd(os.path.join(out, "areas", "pkg.md")))
            self.assertIn("Generators:", rd(os.path.join(out, "overview.md")))
            self.assertEqual(kit_map.check(root)[0], 0)
            gen[0]["run"] = "%s -c \"import sys; sys.exit(1)\"" % sys.executable
            with open(os.path.join(root, ".kit", "config.json"), "w") as fh:
                json.dump({"map": {"generators": gen}}, fh)
            d, out = kit_map.build(root)
            self.assertIn("generator-failed", [f["kind"] for f in d["flags"]])
            rc, msg = kit_map.check(root)
            self.assertEqual(rc, 1)
            self.assertIn("fails", msg)
        finally:
            shutil.rmtree(root, ignore_errors=True)


class WhatItCannotRead(unittest.TestCase):
    """Harmonize (2026-11-26): 568 Kotlin files, no reader, and an overview that said "flags: none"."""

    def test_unread_languages_are_named_first_and_flagged(self):
        files = dict(PY_FILES)
        for i in range(3):
            files["android/app/src/Main%d.kt" % i] = "package x\nclass Main%d\n" % i
        files["db/migr.sql"] = "create table t (id int);\n"
        root = make(files, git=False)
        try:
            d, out = kit_map.build(root, os.path.join(root, "o"), run_gens=False)
            self.assertEqual(len(d["unread"]["Kotlin"]), 3)
            ov = rd(os.path.join(out, "overview.md")).splitlines()
            head = "\n".join(ov[:4])
            self.assertIn("NOT READ: 4 source file(s)", head)
            self.assertIn("3 Kotlin", head)
            self.assertIn("covers 5 of 9 source files", head)
            kt = [f for f in d["flags"] if f["kind"] == "unread" and "Kotlin" in f["text"]]
            self.assertTrue(kt and "android/ 3" in kt[0]["text"], d["flags"])
            self.assertNotIn("flags at the joins: none", "\n".join(ov).lower())
        finally:
            shutil.rmtree(root, ignore_errors=True)


class KitCommand(unittest.TestCase):
    def test_kit_py_map_runs_and_is_in_the_command_index(self):
        root = make(TS_FILES)
        try:
            out = os.path.join(root, "o")
            r = subprocess.run([sys.executable, "-I", KIT, "map", "--root", root, "--out", out], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertIn("overview", r.stdout)
            for f in ("overview.md", "joins.md", "map.json"):
                self.assertTrue(os.path.isfile(os.path.join(out, f)), f)
            r = subprocess.run([sys.executable, "-I", KIT, "map", "--root", root, "--out", out, "--check"], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, r.stdout)
            r = subprocess.run([sys.executable, "-I", KIT, "commands", "map"], capture_output=True, text=True)
            self.assertIn("kit.py map", r.stdout)
        finally:
            shutil.rmtree(root, ignore_errors=True)


FRENCH = os.path.expanduser("~/french")


@unittest.skipUnless(os.path.isfile(os.path.join(FRENCH, "app", "jeu", "ronde.tsx")), "the owner's French repo is not on this computer")
class TheRealCase(unittest.TestCase):
    """~/french, read-only: the audit's three join bugs flagged, the overview in one screen, nothing written there."""

    def test_french(self):
        before = subprocess.run(["git", "-C", FRENCH, "status", "--porcelain"], capture_output=True, text=True).stdout
        out = tempfile.mkdtemp(prefix="kitmap-french-")
        try:
            d, _ = kit_map.build(FRENCH, out, run_gens=False)
            texts = [f["text"] for f in d["flags"]]
            hits = [any("action.feuilles" in t and "/api/jeu/action" in t for t in texts),
                    any("activiteParFenetre" in t and "/api/jeu/[id]/etat" in t for t in texts),
                    any("POST /api/enseignant/jeu/equipes writes with no CSRF" in t for t in texts)]
            self.assertEqual(sum(hits), 3, hits)
            ov = rd(os.path.join(out, "overview.md"))
            self.assertLessEqual(ov.count("\n"), kit_map.MAX_OVERVIEW)
            card = rd(os.path.join(out, "areas", "feature-jeu.md"))
            for name in ("lib/moteur/faussaire.ts", "app/jeu/ronde.tsx", "POST /api/jeu/action"):
                self.assertIn(name, card)
        finally:
            shutil.rmtree(out, ignore_errors=True)
        after = subprocess.run(["git", "-C", FRENCH, "status", "--porcelain"], capture_output=True, text=True).stdout
        self.assertEqual(before, after, "the map wrote in ~/french")


# ── MAP5: a plain http.server project's routes, and map-added.json as connected pipes ──────────────────────────

HTTP_FILES = {
    "server.py": '''"""A tiny board server: GET /_api/health, the items, a page."""
import http.server
import urllib.parse

HELP = "POST /_api/orphan is documented here, which is not a call"


class Handler(http.server.BaseHTTPRequestHandler):
    def _require_auth(self):
        return True

    def _match_token(self, t):
        return t == "s"

    def do_GET(self):
        path = urllib.parse.urlsplit(self.path).path
        if path == "/_api/health":
            return self.ok()
        if path.startswith("/_api/items/"):
            return self.ok()
        if path in ("/", "/index.html"):
            return self.page()
        if path != "/_api/not-a-route":
            pass
        if "/_api/also-not" in path:
            pass

    def do_HEAD(self):
        req_path = self.path
        if req_path == "/_api/health":
            return self.ok()

    def do_POST(self):
        parsed = urllib.parse.urlsplit(self.path)
        path = parsed.path
        if path == "/_api/open":
            return self.write()
        if path == "/_api/unlock":
            if not self._match_token("x"):
                return
            return self.write()
        if path == "/_api/early":
            self._require_auth()
            return self.write()
        if path == "/_api/after-early":
            return self.write()
        if self._require_auth() is None:
            return
        if path == "/_api/items":
            return self.write()
        if path.startswith("/_api/items/") and path.endswith("/done"):
            return self.write()
        if path == "/_api/orphan":
            return self.write()
        if path == "/_api/tested":
            return self.write()
''',
    "client.py": '''"""A client of the board."""
import urllib.request


def call(method, path, body=None):
    return urllib.request.urlopen("http://127.0.0.1:8765" + path)


def main(i, port):
    call("GET", "/_api/items/%s" % i)
    call("POST", "/_api/items", {"title": "x"})
    call("POST", "/_api/items/%s/done" % i)
    call("POST", "/_api/open")
    call("POST", "/_api/unlock")
    call("POST", "/_api/early")
    call("POST", "/_api/after-early")
    urllib.request.urlopen("http://127.0.0.1:%d/_api/health" % port)
''',
    "page.js": '''/* The page. */
export function show(id) { return fetch("/_api/items/" + id); }
''',
    "tests/test_server.py": '''import client
def test_tested():
    client.call("POST", "/_api/tested")
''',
}


def _routes(d):
    return {j["route"]: j for j in d["joins"]}


class HttpServerRoutes(unittest.TestCase):
    """MAP5 I1-I3: a do_GET/do_POST server's path branches are routes; the join checks cover them."""

    @classmethod
    def setUpClass(cls):
        cls.root = make(HTTP_FILES)
        cls.out = tempfile.mkdtemp(prefix="kitmap-http-")
        cls.d, _ = kit_map.build(cls.root, cls.out, run_gens=False)
        cls.j = _routes(cls.d)
        cls.flags = [f["text"] for f in cls.d["flags"]]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.root, ignore_errors=True)
        shutil.rmtree(cls.out, ignore_errors=True)

    def calls(self, route):
        return {ln["from"] for ln in self.d["links"] if ln["to"] == route and ln["kind"] == "calls"}

    # I1: each branch is a route with its method and handler file; the client and the page that call it are linked
    def test_I1_path_branches_are_routes_called_by_client_and_page(self):
        for r in ("route:GET /_api/health", "route:HEAD /_api/health", "route:GET /_api/items/[...rest]",
                  "route:POST /_api/items", "route:POST /_api/items/[...mid]/done", "route:GET /"):
            self.assertIn(r, self.j, sorted(self.j))
            self.assertEqual(self.j[r]["handler"], "server.py")
        self.assertEqual(self.calls("route:GET /_api/items/[...rest]"), {"file:client.py", "file:page.js"})
        self.assertEqual(self.calls("route:POST /_api/items/[...mid]/done"), {"file:client.py"})
        self.assertIn("file:client.py", self.calls("route:GET /_api/health"))   # "http://127.0.0.1:%d/_api/health"
        rc, msg = kit_map.check(self.root, self.out, run_gens=False)
        self.assertEqual(rc, 0, msg)                                             # every calls/handled-by check holds

    def test_stress_I1_negated_or_contains_tests_are_not_routes_and_the_server_never_calls_itself(self):
        self.assertFalse([r for r in self.j if "not-a-route" in r or "also-not" in r], sorted(self.j))
        self.assertNotIn("file:server.py", self.calls("route:POST /_api/orphan"))   # its own help text
        self.assertEqual(self.calls("route:POST /_api/items"), {"file:client.py"})  # exact, not the prefix route

    # I2: a write before the handler's auth call is flagged; after it, or with an auth call in its branch, it is not
    def test_I2_a_write_before_the_auth_call_is_flagged(self):
        self.assertEqual(self.j["route:POST /_api/open"]["guards"], {"auth": False})
        self.assertTrue(any("POST /_api/open writes with no auth" in t for t in self.flags), self.flags)
        for ok in ("route:POST /_api/items", "route:POST /_api/unlock", "route:POST /_api/early"):
            self.assertEqual(self.j[ok]["guards"], {"auth": True}, ok)
        self.assertFalse([t for t in self.flags if "GET /_api/health" in t and "auth" in t])   # a read is not a write

    def test_stress_I2_an_auth_call_inside_another_routes_branch_covers_only_that_route(self):
        self.assertEqual(self.j["route:POST /_api/after-early"]["guards"], {"auth": False})
        self.assertTrue(any("POST /_api/after-early writes with no auth" in t for t in self.flags), self.flags)

    # I3: nothing calls it -> uncalled; called by a Python client -> not flagged
    def test_I3_uncalled_route_flagged_client_called_route_not(self):
        self.assertTrue(any(t.startswith("POST /_api/orphan: nothing in the code calls it") for t in self.flags), self.flags)
        for called in ("POST /_api/items:", "POST /_api/unlock:", "GET /_api/health:"):
            self.assertFalse([t for t in self.flags if t.startswith(called) and "nothing" in t], called)

    def test_stress_I3_tests_only_is_said_and_pages_and_head_twins_are_not_uncalled(self):
        self.assertTrue(any(t.startswith("POST /_api/tested: nothing in the code calls it (only tests)") for t in self.flags), self.flags)
        for quiet in ("GET /:", "GET /index.html:", "HEAD /_api/health:"):
            self.assertFalse([t for t in self.flags if t.startswith(quiet)], quiet)

    # I6 [outside]: a route served from a table lookup has no path literal in a branch: not on the map
    def test_I6_outside_a_dispatch_table_is_not_read(self):
        root = make({"srv.py": '''import http.server
ROUTES = {"/_api/table": lambda h: None}
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        ROUTES[self.path](self)
'''}, git=False)
        out = tempfile.mkdtemp(prefix="kitmap-i6-")
        try:
            d, _ = kit_map.build(root, out, run_gens=False)
            self.assertEqual(d["joins"], [])
        finally:
            shutil.rmtree(root, ignore_errors=True)
            shutil.rmtree(out, ignore_errors=True)


class AddedAsPipes(unittest.TestCase):
    """MAP5 I4: map-added.json's things are joined to the map by links; done (stretch) refuses one with none."""

    def setUp(self):
        self.root = make({"app/core.py": '"""The core."""\ndef run():\n    return 1\n', "docs/guide.md": "Run app/core.py\n"})

    def tearDown(self):
        shutil.rmtree(self.root, ignore_errors=True)

    def added(self, things, links=()):
        p = os.path.join(self.root, kit_map.ADDED_REL)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            json.dump({"things": things, "links": list(links)}, fh)

    def errs(self):
        return kit_map.stretch(self.root, [], run_gens=False)[0]

    GUIDE = {"id": "doc:guide", "kind": "doc", "files": ["docs/guide.md"], "check": {"file": "docs/guide.md", "contains": "Run"}}

    def test_I4_a_thing_with_no_link_is_refused_inner_and_top_links_both_join_it(self):
        self.added([dict(self.GUIDE)])
        self.assertTrue(any("doc:guide is on the map with no link" in e for e in self.errs()), self.errs())
        self.added([dict(self.GUIDE, links=[{"to": "file:app/core.py", "kind": "names",
                                             "check": {"file": "docs/guide.md", "contains": "app/core.py"}}])])
        self.assertEqual(self.errs(), [])
        a = kit_map.load_added(self.root)
        self.assertEqual([(ln["from"], ln["to"]) for ln in a["links"]], [("doc:guide", "file:app/core.py")])
        self.added([dict(self.GUIDE)], [{"from": "file:app/core.py", "to": "doc:guide", "kind": "named-by",
                                         "check": {"file": "docs/guide.md", "contains": "app/core.py"}}])
        self.assertEqual(self.errs(), [])
        d = json.load(open(os.path.join(self.root, ".board", "map", "map.json"), encoding="utf-8"))
        self.assertIn(("file:app/core.py", "doc:guide"), {(ln["from"], ln["to"]) for ln in d["links"]})   # on the map

    def test_stress_I4_a_link_to_itself_to_a_missing_file_or_to_nothing_known_leads_nowhere(self):
        chk = {"file": "docs/guide.md", "contains": "Run"}
        self.added([dict(self.GUIDE, links=[{"to": "doc:guide", "kind": "is", "check": chk}])])
        self.assertTrue(any("doc:guide is on the map with no link" in e for e in self.errs()), self.errs())
        self.added([dict(self.GUIDE, links=[{"to": "file:app/gone.py", "kind": "names", "check": chk}])])
        self.assertTrue(any("leads nowhere: app/gone.py is not there" in e for e in self.errs()), self.errs())
        self.added([dict(self.GUIDE, links=[{"to": "cli:app.py nope", "kind": "runs", "check": chk}])])
        self.assertTrue(any("leads nowhere: `cli:app.py nope`" in e for e in self.errs()), self.errs())
        with self.assertRaises(ValueError):   # --add-external refuses it too
            kit_map.add_external_thing(self.root, {"id": "svc:x", "kind": "external-service", "check": {"probe": "open x"}})
        kit_map.add_external_thing(self.root, {"id": "svc:x", "kind": "external-service", "check": {"probe": "open x"}},
                                   links=[{"from": "file:app/core.py", "kind": "calls", "check": {"file": "app/core.py", "contains": "run"}}])

    def test_stress_I4_a_things_links_survive_a_merge_where_the_other_side_added_a_thing(self):
        sys.path.insert(0, os.path.join(ROOT, "kit"))
        import append_merge
        base = {"things": [dict(self.GUIDE)], "links": []}
        ours = {"things": [dict(self.GUIDE, links=[{"to": "file:app/core.py", "kind": "names",
                                                    "check": {"file": "docs/guide.md", "contains": "app/core.py"}}])], "links": []}
        theirs = {"things": [dict(self.GUIDE), {"id": "rule:new", "kind": "rule", "check": {"exists": ["app"]}}], "links": []}
        for a, b in ((ours, theirs), (theirs, ours)):          # whichever side merges the other
            out = json.loads(append_merge.merge_map(json.dumps(base), json.dumps(a), json.dumps(b)))
            g = next(t for t in out["things"] if t["id"] == "doc:guide")
            self.assertEqual(len(g.get("links") or []), 1, out)
            self.assertIn("rule:new", [t["id"] for t in out["things"]])
        gone = {"things": [{k: v for k, v in ours["things"][0].items() if k != "links"}], "links": []}   # a side that removes them
        out = json.loads(append_merge.merge_map(json.dumps(ours), json.dumps(ours), json.dumps(gone)))
        self.assertNotIn("links", out["things"][0])


class Map5OnThisRepo(unittest.TestCase):
    """MAP5 I7 [goal], on this repo: board's routes on the map, every added thing a connected pipe that holds."""

    def test_I7_goal_board_routes_on_the_map_and_every_added_thing_joined(self):
        out = tempfile.mkdtemp(prefix="kitmap-map5-")
        try:
            d, _ = kit_map.build(ROOT, out, run_gens=False)
            board = [j for j in d["joins"] if j["handler"] == "kit/board/board_server.py" and "/_api/" in j["path"]]
            self.assertGreaterEqual(len(board), 40, len(board))
            j = _routes(d)
            self.assertIn("file:kit/board/board_cli.py", {c.rsplit(":", 1)[0] and "file:" + c.rsplit(":", 1)[0]
                                                          for c in j["route:POST /_api/db/batch"]["callers"]})
            self.assertIn("file:kit/board/shim.js", {"file:" + c.rsplit(":", 1)[0] for c in j["route:GET /_api/me"]["callers"]})
        finally:
            shutil.rmtree(out, ignore_errors=True)
        added = kit_map.load_added(ROOT)
        self.assertGreater(len(added["things"]), 30)
        self.assertEqual(kit_map.unlinked(added, ROOT, {t["id"] for t in d["things"] if not t.get("added")}), [])
        cache = {}
        for ln in added["links"]:
            if not ln["check"].get("probe"):
                self.assertIsNone(kit_map.run_check(ROOT, ln["check"], cache), (ln["from"], ln["to"]))

    def test_stress_I7_goal_real_added_file_keeps_every_link_across_a_merge_of_a_flat_main(self):
        """The real map-added.json merged with a main that never had links (and added a thing): no link lost."""
        sys.path.insert(0, os.path.join(ROOT, "kit"))
        import append_merge
        with open(os.path.join(ROOT, kit_map.ADDED_REL), encoding="utf-8") as fh:
            ours = json.load(fh)
        flat = {"about": ours.get("about"), "links": ours.get("links") or [],
                "things": [{k: v for k, v in t.items() if k != "links"} for t in ours["things"]]}
        main = dict(flat, things=flat["things"] + [{"id": "rule:from-main", "kind": "rule", "check": {"exists": ["kit"]}}])
        out = json.loads(append_merge.merge_map(json.dumps(flat), json.dumps(ours), json.dumps(main)))
        n = sum(1 for t in out["things"] if t.get("links"))
        self.assertEqual(n, len(ours["things"]), n)
        self.assertIn("rule:from-main", [t["id"] for t in out["things"]])


if __name__ == "__main__":
    unittest.main()
