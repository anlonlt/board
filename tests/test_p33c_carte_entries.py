"""P3.3c: parts keep the carte true again. External entries live in workflow.md (`## Added sources`), added with
`kit.py carte add` (a check required, no secret, joined by a link: M3/M9/MAP5) and confirmed with `kit.py carte confirm`;
an entry unconfirmed past CONFIRM_DAYS is listed. Each case fails without P3.3c (the module and commands did not exist)."""
import argparse
import datetime
import json
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
from kitcore import carte_entries, map_scan  # noqa: E402

SVC = {"id": "svc:deploy", "kind": "external-service", "name": "the deploy",
       "check": {"probe": "Open the deploy dashboard and confirm the last deploy is green", "confirmed": None}}
LINK = {"from": "file:deploy.sh", "kind": "deploys", "check": {"exists": "deploy.sh"}}


def _project(t):
    with open(os.path.join(t, "deploy.sh"), "w") as fh:
        fh.write("echo deploy\n")
    return t


class Add(unittest.TestCase):
    def test_an_entry_with_its_check_and_link_lands_in_workflow_md(self):
        with tempfile.TemporaryDirectory() as t:
            carte_entries.add(_project(t), dict(SVC), [dict(LINK)])
            wf = carte_entries.workflow_path(t)
            text = open(wf, encoding="utf-8").read()
            self.assertIn(carte_entries.SECTION, text)
            got = carte_entries.load(t)
            self.assertEqual([x["id"] for x in got["things"]], ["svc:deploy"])
            self.assertEqual(got["links"][0]["to"], "svc:deploy")

    def test_no_check_is_refused(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaisesRegex(ValueError, "no valid check"):
                carte_entries.add(_project(t), {"id": "svc:x", "kind": "external-service"}, [dict(LINK)])

    def test_a_secret_is_refused(self):
        with tempfile.TemporaryDirectory() as t:
            bad = dict(SVC, token="sk-ant-api03-" + "a" * 40)
            with self.assertRaises(ValueError):
                carte_entries.add(_project(t), bad, [dict(LINK)])
            self.assertFalse(os.path.isfile(carte_entries.workflow_path(t)))

    def test_a_thing_no_link_joins_is_refused(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaisesRegex(ValueError, "no link"):
                carte_entries.add(_project(t), dict(SVC))

    def test_a_link_to_a_missing_file_is_refused(self):
        with tempfile.TemporaryDirectory() as t:
            with self.assertRaisesRegex(ValueError, "leads nowhere"):
                carte_entries.add(_project(t), dict(SVC), [dict(LINK, **{"from": "file:nope.sh"})])

    def test_regenerating_workflow_md_keeps_the_section(self):
        with tempfile.TemporaryDirectory() as t:
            carte_entries.add(_project(t), dict(SVC), [dict(LINK)])
            map_scan.write_workflow_md(t, external_data={"things": [], "links": []})
            self.assertEqual([x["id"] for x in carte_entries.load(t)["things"]], ["svc:deploy"])


class Confirm(unittest.TestCase):
    def test_confirm_records_the_date_and_an_old_one_is_listed(self):
        with tempfile.TemporaryDirectory() as t:
            carte_entries.add(_project(t), dict(SVC), [dict(LINK)])
            self.assertEqual([x[0] for x in carte_entries.unconfirmed(t)], ["svc:deploy"])
            carte_entries.confirm(t, "svc:deploy", "2026-12-08")
            got = carte_entries.load(t)["things"][0]
            self.assertEqual(got["check"]["confirmed"], "2026-12-08")
            self.assertEqual(carte_entries.unconfirmed(t, today=datetime.date(2026, 12, 10)), [])
            old = carte_entries.unconfirmed(t, today=datetime.date(2026, 12, 30))
            self.assertEqual([x[0] for x in old], ["svc:deploy"])

    def test_the_scan_reads_the_entries_from_workflow_md(self):
        with tempfile.TemporaryDirectory() as t:
            carte_entries.add(_project(t), dict(SVC), [dict(LINK)])
            rep = map_scan.check_external(t, network=False)
            self.assertIn("svc:deploy", json.dumps(rep))


class Commands(unittest.TestCase):
    def _kit(self, *args):
        import subprocess
        env = dict(os.environ, KIT_ROLE="owner")
        return subprocess.run([sys.executable, "-I", os.path.join(ROOT, "scripts", "kit.py")] + list(args),
                              capture_output=True, text=True, env=env, timeout=120)

    def test_carte_add_and_confirm_through_the_command(self):
        with tempfile.TemporaryDirectory() as t:
            _project(t)
            r = self._kit("carte", "add", "--root", t, "--id", "svc:deploy", "--kind", "external-service",
                          "--name", "the deploy", "--check", json.dumps(SVC["check"]), "--link", json.dumps(LINK))
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            r = self._kit("carte", "confirm", "svc:deploy", "--root", t, "--date", "2026-12-08")
            self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
            self.assertEqual(carte_entries.load(t)["things"][0]["check"]["confirmed"], "2026-12-08")
            r = self._kit("carte", "add", "--root", t, "--id", "svc:y", "--kind", "external-service", "--check", "{}")
            self.assertEqual(r.returncode, 1)
            self.assertIn("no valid check", r.stdout + r.stderr)

    def test_plain_carte_still_prints_the_index(self):
        r = self._kit("carte")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("kit/kitcore/", r.stdout)


def _git(t, *a):
    import subprocess
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false"] + list(a), cwd=t,
                   check=True, capture_output=True)


class DoneCheckSix(unittest.TestCase):
    """Done's check 6 (secrets_in_diff) also refuses a step that touched an added entry's anchor and left the entry
    as it was; confirming it in the same branch clears it. The done-check count stays 11 (rule 3)."""

    def _repo(self, t):
        _git(t, "init", "-q", "-b", "main")
        carte_entries.add(_project(t), dict(SVC), [dict(LINK)])
        _git(t, "add", "-A"); _git(t, "commit", "-q", "-m", "base")
        _git(t, "checkout", "-q", "-b", "step")
        with open(os.path.join(t, "deploy.sh"), "a") as fh:
            fh.write("echo again\n")
        _git(t, "commit", "-q", "-am", "touch the deploy")

    def test_touching_an_anchor_without_the_entry_is_refused_then_confirm_clears_it(self):
        from kitcore import _done
        with tempfile.TemporaryDirectory() as t:
            self._repo(t)
            warn = []
            err = _done.secrets_in_diff({"branch": "step"}, t, warn)
            self.assertEqual(len(err), 1, err)
            self.assertIn("svc:deploy", err[0]); self.assertIn("carte confirm", err[0])
            self.assertTrue(any("not confirmed" in w for w in warn), warn)
            carte_entries.confirm(t, "svc:deploy", datetime.date.today().isoformat())
            _git(t, "commit", "-q", "-am", "confirm the deploy")
            warn = []
            self.assertEqual(_done.secrets_in_diff({"branch": "step"}, t, warn), [])
            self.assertFalse(any("svc:deploy" in w for w in warn), warn)

    def test_the_done_check_count_is_still_eleven(self):
        sys.path.insert(0, os.path.join(ROOT, "scripts"))
        import cleanup_metrics
        self.assertEqual(cleanup_metrics._done_checks(ROOT), 11)


if __name__ == "__main__":
    unittest.main()
