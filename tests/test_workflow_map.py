"""M9: The workflow on the map — what lives outside the repo, with checks (scripts/kit_map.py & scripts/step0_scan.py).

Tests all 5 pieces of M9:
1. Step 0 writes the workflow's first version from what it finds (CLIs, runners, git remotes, deploy configs,
   services named in config/code, data sources, browser profiles) and builds one board question for the owner.
2. Each external thing is on the map with links to the code that uses it and a check (reachable, logged in,
   still exists; for browser-only things, a probe with its last confirmed date).
3. Direct references live there too (URLs, project/org/repo/app/artifact ids, account/profile, where a secret
   is kept — NEVER the secret value).
4. The workflow memory file keeps only what cannot be checked (the cycle of a change, limits, owner's habits),
   short with generated headings, pointing at the map for the rest, preserving owner edits on rerun.
5. A part that finds a new service or data source adds it with its check (M3's rule); missing checks and raw
   secrets are refused.
Bars: measured read-only on ~/french and ~/harmonize when present.
"""
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import kit_map  # noqa: E402
import step0_scan  # noqa: E402


def rd(p):
    with open(p, encoding="utf-8") as fh:
        return fh.read()


def _write(base, rel, text):
    p = os.path.join(base, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as fh:
        fh.write(text)


def _git_init_with_bare_remote(proj_dir, bare_dir):
    subprocess.run(["git", "init", "--bare", bare_dir], check=True, capture_output=True)
    subprocess.run(["git", "init", proj_dir], check=True, capture_output=True)
    subprocess.run(["git", "-C", proj_dir, "config", "user.email", "owner@example.com"], check=True)
    subprocess.run(["git", "-C", proj_dir, "config", "user.name", "Owner"], check=True)
    subprocess.run(["git", "-C", proj_dir, "add", "."], check=True, capture_output=True)
    subprocess.run(["git", "-C", proj_dir, "commit", "-m", "init"], check=True, capture_output=True)
    subprocess.run(["git", "-C", proj_dir, "remote", "add", "origin", bare_dir], check=True)
    subprocess.run(["git", "-C", proj_dir, "push", "-u", "origin", "HEAD"], check=True, capture_output=True)


PLANTED_SECRET_KEY = "sk_live_NEVERLEAK9876543210"
PLANTED_DB_PASS = "TOPSECRETDBPASS42"

SAMPLE_NEXT_PROJECT = {
    "package.json": json.dumps({
        "name": "demo-app",
        "dependencies": {"next": "16.0.0", "@neondatabase/serverless": "1.1.0", "drizzle-orm": "0.45.0"},
    }),
    "vercel.json": json.dumps({
        "framework": "nextjs",
        "crons": [{"path": "/api/cron/purge", "schedule": "0 6 1 * *"}],
    }),
    ".vercel/project.json": json.dumps({"projectId": "prj_demo123", "orgId": "team_abc99"}),
    "drizzle.config.ts": 'export default { dialect: "postgresql", dbCredentials: { url: process.env.DATABASE_URL ?? "" } };\n',
    "db/schema.ts": 'import { pgTable, text } from "drizzle-orm/pg-core";\nexport const items = pgTable("items", { id: text("id") });\n',
    "lib/bd.ts": 'import { neon } from "@neondatabase/serverless";\nexport const db = () => neon(process.env.DATABASE_URL!);\n',
    "app/api/cron/purge/route.ts": 'export async function GET() { const s = process.env.CRON_SECRET; return Response.json({ ok: !!s }); }\n',
    ".github/workflows/ci.yml": "name: CI\non: [push]\njobs:\n  test:\n    runs-on: ubuntu-latest\n    steps:\n      - run: echo hi\n        env:\n          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}\n",
    ".env.example": "DATABASE_URL=\nAUTH_SECRET=\nCRON_SECRET=\n",
    ".env.local": "DATABASE_URL=postgresql://app:%s@db.example.com/demo\nSTRIPE_SECRET_KEY=%s\n" % (PLANTED_DB_PASS, PLANTED_SECRET_KEY),
}


class WorkflowMapAndStep0(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="m9-wf-")
        self.home = os.path.join(self.tmp, "home")
        self.proj = os.path.join(self.tmp, "demo-app")
        self.bare = os.path.join(self.tmp, "remote.git")
        os.makedirs(self.home, exist_ok=True)
        for rel, txt in SAMPLE_NEXT_PROJECT.items():
            _write(self.proj, rel, txt)
        # Seed browser profiles (metadata only)
        _write(self.home, ".config/google-chrome/Local State", json.dumps({
            "profile": {"info_cache": {"Default": {"name": "Work", "user_name": "owner@example.com"}}}
        }))
        _write(self.home, ".config/google-chrome/Default/Preferences", "{}")
        _write(self.home, ".mozilla/firefox/profiles.ini", "[Profile0]\nName=dev-ff\nPath=abc.dev-ff\n")
        _git_init_with_bare_remote(self.proj, self.bare)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_1_step0_writes_workflow_map_memory_and_one_question(self):
        res = step0_scan.write_workflow_files(self.proj, home_dir=self.home, run_checks=True)
        self.assertTrue(os.path.isfile(res["workflow_md_path"]))
        self.assertTrue(os.path.isfile(os.path.join(res["map_out"], "areas", "workflow.md")))
        self.assertTrue(os.path.isfile(os.path.join(res["map_out"], "map.json")))

        # Piece 1: one board question for the owner to confirm or correct
        q = res["confirm_question"]
        self.assertIn("Confirm workflow", q["title"])
        self.assertGreaterEqual(len(q["options"]), 2)
        self.assertEqual(q["default_option"], q["options"][0])
        self.assertIn("Vercel", q["body"])
        self.assertIn("Neon Postgres", q["body"])

        # Step 0 profile JSON also exposes workflow + report section
        prof = step0_scan.build_step0_profile(self.proj, home_dir=self.home)
        self.assertIn("workflow", prof)
        self.assertIn("confirm_question", prof["workflow"])
        rep = step0_scan.render_markdown_report(prof)
        self.assertIn("External Workflow & Services", rep)

    def test_2_things_links_to_code_and_live_checks_including_probes(self):
        # CL83: hermetic: this computer's own `gh` (installed, logged in or not) is not the demo project's; without it
        # the GitHub Actions check is the demo's real local bare remote, which is what this test checks live
        real_which = shutil.which
        hide = mock.patch("shutil.which", side_effect=lambda n, *a, **k: None if n == "gh" else real_which(n, *a, **k))
        hide.start()
        self.addCleanup(hide.stop)
        d, out = kit_map.build(self.proj, run_gens=False, home_dir=self.home)
        by_id = {t["id"]: t for t in d["things"]}
        for expected in ("remote:origin", "cli:git", "service:vercel", "runner:scheduled",
                         "service:github-actions", "datasource:neon-postgres",
                         "browser:chrome-default", "browser:firefox-dev-ff", "secrets:env"):
            self.assertIn(expected, by_id, "missing external thing: %s" % expected)

        # Links to the code that uses each external thing
        links = {(l["from"], l["kind"], l["to"]) for l in d["links"]}
        self.assertIn(("file:vercel.json", "deploys-to", "service:vercel"), links)
        self.assertIn(("file:app/api/cron/purge/route.ts", "scheduled-by", "service:vercel"), links)
        self.assertIn(("file:drizzle.config.ts", "configures", "datasource:neon-postgres"), links)
        self.assertIn(("file:lib/bd.ts", "uses-datasource", "datasource:neon-postgres"), links)
        self.assertIn(("file:.github/workflows/ci.yml", "runs-on", "service:github-actions"), links)
        self.assertIn(("repo:demo-app", "pushes-to", "remote:origin"), links)

        # Live external checks pass against the real local bare remote
        rep = kit_map.check_external(self.proj, out=out, home_dir=self.home)
        res_by_id = {r["id"]: r for r in rep["results"]}
        self.assertEqual(res_by_id["remote:origin"]["status"], "pass")
        self.assertEqual(res_by_id["datasource:neon-postgres"]["status"], "pass")
        self.assertEqual(res_by_id["browser:chrome-default"]["status"], "probe_unconfirmed")
        self.assertEqual(rep["failed"], 0, rep["errors"])

        # Browser probe confirmation records date and turns probe_unconfirmed -> probe_confirmed
        today = datetime.date.today().isoformat()
        kit_map.confirm_probe(self.proj, "browser:chrome-default", confirmed_date=today)
        rep2 = kit_map.check_external(self.proj, out=out, home_dir=self.home)
        res2 = {r["id"]: r for r in rep2["results"]}
        self.assertEqual(res2["browser:chrome-default"]["status"], "probe_confirmed")

        # Stale probe (> 14 days old) goes back to probe_unconfirmed
        old_date = (datetime.date.today() - datetime.timedelta(days=30)).isoformat()
        kit_map.confirm_probe(self.proj, "browser:chrome-default", confirmed_date=old_date)
        rep3 = kit_map.check_external(self.proj, out=out, home_dir=self.home)
        res3 = {r["id"]: r for r in rep3["results"]}
        self.assertEqual(res3["browser:chrome-default"]["status"], "probe_unconfirmed")

        # Removing the bare remote makes remote:origin check FAIL honestly
        shutil.rmtree(self.bare)
        rep4 = kit_map.check_external(self.proj, out=out, home_dir=self.home)
        res4 = {r["id"]: r for r in rep4["results"]}
        self.assertEqual(res4["remote:origin"]["status"], "fail")

    def test_3_direct_references_and_never_the_secret(self):
        res = step0_scan.write_workflow_files(self.proj, home_dir=self.home, run_checks=True)
        d = json.loads(rd(os.path.join(res["map_out"], "map.json")))
        by_id = {t["id"]: t for t in d["things"]}

        # Direct references present
        self.assertEqual(by_id["service:vercel"]["refs"].get("project_id"), "prj_demo123")
        self.assertEqual(by_id["service:vercel"]["refs"].get("org_id"), "team_abc99")
        self.assertEqual(by_id["service:vercel"]["refs"].get("url"), "https://vercel.com")
        self.assertEqual(by_id["browser:chrome-default"]["refs"].get("account"), "owner@example.com")
        self.assertTrue(by_id["datasource:neon-postgres"]["refs"].get("secret_locations"))

        # Planted secret values NEVER appear anywhere in map, card, workflow.md, or board question
        blob = "\n".join([
            rd(os.path.join(res["map_out"], "map.json")),
            rd(os.path.join(res["map_out"], "areas", "workflow.md")),
            rd(res["workflow_md_path"]),
            json.dumps(res["confirm_question"]),
        ])
        self.assertNotIn(PLANTED_SECRET_KEY, blob)
        self.assertNotIn(PLANTED_DB_PASS, blob)
        # Secret locations ARE recorded
        self.assertIn("DATABASE_URL", blob)
        self.assertIn("STRIPE_SECRET_KEY", blob)

    def test_4_workflow_md_keeps_only_uncheckable_and_preserves_owner_edits(self):
        path, text = kit_map.write_workflow_md(self.proj, home_dir=self.home)
        lines = text.splitlines()
        self.assertLessEqual(len(lines), 40, "workflow.md should stay short")
        for heading in ("## Runners", "## The cycle of a change", "## Limits", "## The owner's habits"):
            self.assertIn(heading, text)
        self.assertIn(".board/map/areas/workflow.md", text)
        # Checkable direct refs live on the map, NOT duplicated into workflow.md
        self.assertNotIn("prj_demo123", text)
        self.assertNotIn("https://console.neon.tech", text)

        # Owner edits under uncheckable headings survive regeneration
        edited = text.replace(
            "- Branch -> tests -> commit -> push -> review -> merge to trunk (edit to match this project's cycle).",
            "- Trunk push allowed after pnpm verifier passes.",
        )
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(edited)
        _, text2 = kit_map.write_workflow_md(self.proj, home_dir=self.home)
        self.assertIn("Trunk push allowed after pnpm verifier passes.", text2)

    def test_5_part_adds_new_service_at_done_with_check_and_refuses_without(self):
        d, out = kit_map.build(self.proj, run_gens=False, home_dir=self.home)
        rc, msg = kit_map.check(self.proj, out=out, run_gens=False, home_dir=self.home)
        self.assertEqual(rc, 0, msg)

        # Refused without a check
        with self.assertRaises(ValueError):
            kit_map.add_external_thing(self.proj, {"id": "service:posthog", "kind": "external-service", "name": "PostHog"})

        # Refused with a literal secret
        with self.assertRaises(ValueError):
            kit_map.add_external_thing(self.proj, {
                "id": "service:stripe-bad", "kind": "external-service", "name": "Stripe",
                "api_key": "sk_live_FAKE123456789012345",
                "check": {"probe": "Open Stripe", "confirmed": None},
            })

        # Accepted with a valid check and link to code
        kit_map.add_external_thing(
            self.proj,
            {
                "id": "service:posthog", "kind": "external-service", "name": "PostHog Analytics",
                "refs": {"url": "https://app.posthog.com", "project_id": "ph_42",
                         "secret_locations": [{"name": "POSTHOG_KEY", "where": "Vercel env"}]},
                "check": {"exists": ["package.json"]},
            },
            links=[{"from": "file:package.json", "to": "service:posthog", "kind": "uses-service",
                    "check": {"file": "package.json", "contains": "demo-app"}}],
        )
        d2, out2 = kit_map.build(self.proj, out=out, run_gens=False, home_dir=self.home)
        self.assertIn("service:posthog", {t["id"] for t in d2["things"]})
        rc2, msg2 = kit_map.check(self.proj, out=out2, run_gens=False, home_dir=self.home)
        self.assertEqual(rc2, 0, msg2)

        # Hand-editing a module to add a thing with no check is caught by kit_map.check() (MAP6: modules, not map-added)
        added_path = os.path.join(self.proj, kit_map.ADDED_REL, "external.json")
        with open(added_path, encoding="utf-8") as fh:
            mod = json.load(fh)
        mod["things"].append({"id": "service:rogue", "kind": "external-service"})
        with open(added_path, "w", encoding="utf-8") as fh:
            json.dump(mod, fh)
        rc3, msg3 = kit_map.check(self.proj, out=out2, run_gens=False, home_dir=self.home)
        self.assertEqual(rc3, 1)
        self.assertIn("no check", msg3)

    def test_intent_I1_and_stress_I1_credentialed_remote_and_nested_secret_refused(self):
        """I1 / stress I1: strip credentials from git remote URLs and refuse nested secrets in map-added.json."""
        cred_token = "ghp_AbCdEfGhIjKlMnOpQrStUvWxYz123456"
        subprocess.run(
            ["git", "-C", self.proj, "remote", "add", "credtest",
             "https://alice:%s@github.com/org/secret-app.git" % cred_token],
            check=True,
        )
        ext = kit_map.scan_external(self.proj, home_dir=self.home)
        raw = json.dumps(ext)
        self.assertNotIn(cred_token, raw)
        self.assertNotIn("alice:", raw)
        r_cred = next(t for t in ext["things"] if t["id"] == "remote:credtest")
        self.assertEqual(r_cred["refs"]["url"], "https://github.com/org/secret-app")
        # Stress I1: nested secret token hidden inside refs is refused by add_external_thing
        with self.assertRaises(ValueError):
            kit_map.add_external_thing(self.proj, {
                "id": "service:nested-bad", "kind": "external-service", "name": "Bad",
                "refs": {"nested": {"bearer": cred_token}},
                "check": {"probe": "Open dashboard", "confirmed": None},
            })

    def test_intent_I2_and_stress_I2_worktree_remote_and_corrupt_added_json(self):
        """I2 / stress I2: linked git worktree (.git file) resolves remotes, and corrupt map-added.json fails cleanly."""
        wt_dir = os.path.join(self.tmp, "wt-branch")
        subprocess.run(["git", "-C", self.proj, "worktree", "add", "-b", "wt-test", wt_dir],
                       check=True, capture_output=True)
        self.assertTrue(os.path.isfile(os.path.join(wt_dir, ".git")))
        ext_wt = kit_map.scan_external(wt_dir, home_dir=self.home)
        self.assertIn("remote:origin", {t["id"] for t in ext_wt["things"]})
        # Stress I2: a corrupt domain module (MAP6: map-added.json folded into them) fails check() and check_external() cleanly
        _write(self.proj, kit_map.ADDED_REL + "/external.json", "{not valid json")
        d, out = kit_map.build(self.proj, run_gens=False, home_dir=self.home)
        rc, msg = kit_map.check(self.proj, out=out, run_gens=False, home_dir=self.home)
        self.assertEqual(rc, 1)
        self.assertIn("JSON", msg)
        rep = kit_map.check_external(self.proj, out=out, home_dir=self.home, network=False)
        self.assertTrue(any("JSON" in e for e in rep["errors"]))

    def test_intent_I3_and_stress_I3_browser_only_outside_service_cli(self):
        """I3 / stress I3: out-of-repo browser-only service added via CLI with probe, confirmed by date, invalid date refused."""
        km_py = os.path.join(ROOT, "scripts", "kit_map.py")
        # Refused without check
        r_bad = subprocess.run(
            [sys.executable, "-I", km_py, "--root", self.proj, "--add-external",
             json.dumps({"id": "service:admin-panel", "kind": "external-service", "name": "Admin Panel"})],
            capture_output=True, text=True,
        )
        self.assertEqual(r_bad.returncode, 1)
        self.assertIn("REFUSED", r_bad.stdout)
        # Accepted with browser probe
        r_ok = subprocess.run(
            [sys.executable, "-I", km_py, "--root", self.proj, "--add-external",
             json.dumps({
                 "id": "service:admin-panel", "kind": "external-service", "name": "Admin Panel",
                 "refs": {"url": "https://admin.example.com", "account": "owner@example.com"},
                 "check": {"probe": "Open https://admin.example.com in Chrome (Work)", "confirmed": None},
                 # MAP5: an added thing comes with its pipe to the rest of the map
                 "links": [{"from": "file:vercel.json", "kind": "deploys", "check": {"file": "vercel.json", "contains": "nextjs"}}],
             })],
            capture_output=True, text=True,
        )
        self.assertEqual(r_ok.returncode, 0, r_ok.stdout + r_ok.stderr)
        # Stress I3: invalid --date format refused; valid --date confirms the probe
        r_bad_date = subprocess.run(
            [sys.executable, "-I", km_py, "--root", self.proj, "--confirm", "service:admin-panel", "--date", "not-a-date"],
            capture_output=True, text=True,
        )
        self.assertEqual(r_bad_date.returncode, 1)
        today = datetime.date.today().isoformat()
        r_conf = subprocess.run(
            [sys.executable, "-I", km_py, "--root", self.proj, "--confirm", "service:admin-panel", "--date", today],
            capture_output=True, text=True,
        )
        self.assertEqual(r_conf.returncode, 0, r_conf.stdout + r_conf.stderr)
        rep = kit_map.check_external(self.proj, home_dir=self.home, network=False)
        res_by_id = {r["id"]: r for r in rep["results"]}
        self.assertEqual(res_by_id["service:admin-panel"]["status"], "probe_confirmed")

    def test_mcp_url_credentials_stripped_and_dotenv_only_keys_included(self):
        """CR-m9 redirect (I1): .mcp.json URL userinfo/query tokens never leak into map.json or workflow.md,
        and .env-only secret keys appear in secrets:env (keys/locations only, never values)."""
        with open(os.path.join(self.proj, ".mcp.json"), "w", encoding="utf-8") as fh:
            json.dump({"mcpServers": {
                "secured": {
                    "url": "https://user:MCPPASS@mcp.example.com/sse?token=TOK999#frag",
                    "env": {"MCP_API_KEY": "sk_live_MCPSECRET1234567890"},
                }
            }}, fh)
        with open(os.path.join(self.proj, ".env"), "w", encoding="utf-8") as fh:
            fh.write("ONLY_IN_DOTENV_SECRET=SUPERSECRET2\n")
        d, out = kit_map.build(self.proj, home_dir=self.home)
        wf_card = open(os.path.join(out, "areas", "workflow.md"), encoding="utf-8").read()
        blob = json.dumps(d) + "\n" + wf_card
        for leaked in ("MCPPASS", "TOK999", "sk_live_MCPSECRET1234567890", "SUPERSECRET2"):
            self.assertNotIn(leaked, blob)
        self.assertIn("https://mcp.example.com/sse", blob)
        self.assertIn("ONLY_IN_DOTENV_SECRET", blob)

    def test_workflow_md_preserves_prose_lists_and_custom_sections(self):
        """CR-m9 redirect: render_workflow_md preserves plain prose, * bullets, numbered lists, and custom ## sections."""
        ext = kit_map.scan_external(self.proj, home_dir=self.home)
        _, first = kit_map.write_workflow_md(self.proj, external_data=ext, home_dir=self.home)
        custom = (
            first.replace(
                "- Branch -> tests -> commit -> push -> review -> merge to trunk (edit to match this project's cycle).",
                "Push directly to main after pnpm check.\n* Also tag releases.",
            ).replace(
                "- Confirm or adjust language, autonomy, and review cadence in the Step 0 question (edit as preferences settle).",
                "1. Prefers French.\n- Short updates.",
            )
            + "\n## Custom Deploy Notes\nAlways verify Neon migrations before tagging.\n"
        )
        wf_path = os.path.join(self.proj, ".board", "memory", "workflow.md")
        with open(wf_path, "w", encoding="utf-8") as fh:
            fh.write(custom)
        _, second = kit_map.write_workflow_md(self.proj, external_data=ext, home_dir=self.home)
        for keep in ("Push directly to main after pnpm check.", "* Also tag releases.",
                     "1. Prefers French.", "- Short updates.",
                     "## Custom Deploy Notes", "Always verify Neon migrations before tagging."):
            self.assertIn(keep, second)

    def test_kit_py_map_forwards_m9_flags(self):
        """CR-m9 redirect: kit.py map forwards --check-external, --no-network, --write-workflow, --add-external, --confirm."""
        kit_py = os.path.join(ROOT, "scripts", "kit.py")
        r = subprocess.run(
            [sys.executable, "-I", kit_py, "map", "--root", self.proj, "--home", self.home,
             "--check-external", "--no-network"],
            capture_output=True, text=True,
        )
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("external:", r.stdout)
        r_wf = subprocess.run(
            [sys.executable, "-I", kit_py, "map", "--root", self.proj, "--home", self.home, "--write-workflow"],
            capture_output=True, text=True,
        )
        self.assertEqual(r_wf.returncode, 0, r_wf.stdout + r_wf.stderr)
        self.assertIn("workflow:", r_wf.stdout)


FRENCH = os.path.expanduser("~/french")
HARMONIZE = os.path.expanduser("~/harmonize")


class RealRepoBars(unittest.TestCase):
    @unittest.skipUnless(os.path.isfile(os.path.join(FRENCH, "vercel.json")), "~/french not present")
    def test_bar_french_read_only(self):
        before = subprocess.run(["git", "-C", FRENCH, "status", "--porcelain"], capture_output=True, text=True).stdout
        rep = kit_map.check_external(FRENCH, network=False)
        ids = {t["id"] for t in rep["things"]}
        for exp in ("remote:origin", "service:vercel", "runner:scheduled", "service:github-actions",
                    "datasource:neon-postgres", "secrets:env"):
            self.assertIn(exp, ids, ids)
        links = {(l["from"], l["kind"], l["to"]) for l in rep["links"]}
        self.assertIn(("file:drizzle.config.ts", "configures", "datasource:neon-postgres"), links)
        self.assertIn(("file:lib/bd.ts", "uses-datasource", "datasource:neon-postgres"), links)
        self.assertIn(("file:vercel.json", "deploys-to", "service:vercel"), links)
        after = subprocess.run(["git", "-C", FRENCH, "status", "--porcelain"], capture_output=True, text=True).stdout
        self.assertEqual(before, after, "must never write into ~/french")

    @unittest.skipUnless(os.path.isfile(os.path.join(HARMONIZE, "scripts", "hfdata.py")), "~/harmonize not present")
    def test_bar_harmonize_read_only(self):
        before = subprocess.run(["git", "-C", HARMONIZE, "status", "--porcelain"], capture_output=True, text=True).stdout
        rep = kit_map.check_external(HARMONIZE, network=False)
        ids = {t["id"] for t in rep["things"]}
        for exp in ("remote:origin", "datasource:huggingface/altoanon/harmonize-data",
                    "service:modal/harmonize-k2", "service:spotify", "service:board-server",
                    "service:claude-artifact", "service:mcp/board-kit"):
            self.assertIn(exp, ids, ids)
        links = {(l["from"], l["kind"], l["to"]) for l in rep["links"]}
        self.assertIn(("file:scripts/hfdata.py", "uses-datasource", "datasource:huggingface/altoanon/harmonize-data"), links)
        self.assertIn(("file:pipeline/modal/k2_modal.py", "deploys-to", "service:modal/harmonize-k2"), links)
        self.assertIn(("file:pipeline/billboard_spotify.py", "uses-service", "service:spotify"), links)
        after = subprocess.run(["git", "-C", HARMONIZE, "status", "--porcelain"], capture_output=True, text=True).stdout
        self.assertEqual(before, after, "must never write into ~/harmonize")


if __name__ == "__main__":
    unittest.main()
