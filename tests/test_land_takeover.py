"""Land claims taken over when origin refuses forced updates and deletes (a web session's git proxy), and on the owner's
order (D17: `land --take-over --said "<his words>"`).

Run via: python3 tests/test_land_takeover.py
"""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "kit"))
from test_landing import Repo  # noqa: E402
from kitcore import common, land_claims  # noqa: E402

LAND = land_claims.LAND
LIVE, DEAD = "2999-01-01T00:00:00Z", "2000-01-01T00:00:00Z"


# git's receive.denyDeletes and denyNonFastForwards guard only refs/heads/: this hook refuses, as the proxy does, any
# change to an existing ref outside refs/heads/ (a forced update, a delete); creating a ref passes
HOOK = """#!/bin/sh
while read old new ref; do
  case "$ref" in refs/heads/kit-refs/*) [ "$old" = 0000000000000000000000000000000000000000 ] || exit 1 ;;
    refs/heads/*) ;; *) [ "$old" = 0000000000000000000000000000000000000000 ] || exit 1 ;; esac
done
"""


class ProxyBase(Repo):
    def setUp(self):
        super().setUp()
        for k in ("receive.denyNonFastForwards", "receive.denyDeletes"):
            subprocess.run(["git", "-C", self.o, "config", k, "true"], check=True)
        hook = Path(self.o, "hooks", "pre-receive")
        hook.write_text(HOOK)
        hook.chmod(0o755)
        self.e = self.clone("e")



class Proxy(ProxyBase):
    """Origin refuses what the proxy refuses: a forced update and a delete."""

    def claim(self, d, who, **kw):
        with mock.patch.dict(os.environ, {"KIT_SESSION_ID": who}):
            return land_claims.claim(d, LAND, "b", **kw)

    def refs(self):
        return land_claims.mirror_names(self.d, LAND)

    def test_a_live_claim_without_the_order_is_refused(self):
        self.assertTrue(self.claim(self.e, "dead", ends=LIVE)[0])
        ok, h = self.claim(self.d, "next", ends=LIVE)
        self.assertFalse(ok)
        self.assertEqual(h["who"], "dead")
        self.assertEqual(self.refs(), [LAND + "b.json"])

    def test_the_owners_order_takes_a_live_claim(self):
        self.assertTrue(self.claim(self.e, "dead", ends=LIVE)[0])
        ok, h = self.claim(self.d, "next", ends=LIVE, said="they crashed, take over")
        self.assertTrue(ok, h)
        self.assertEqual(h["took_over"]["who"], "dead")
        self.assertEqual(land_claims.holder(self.e, LAND, "b")["who"], "next")
        self.assertEqual(land_claims.holder(self.e, LAND, "b")["said"], "they crashed, take over")
        self.assertEqual([c["who"] for c in land_claims.claims(self.e, LAND)], ["next"])
        # a third land, without the order, still meets the newest holder
        ok, h = self.claim(self.e, "third", ends=LIVE)
        self.assertFalse(ok)
        self.assertEqual(h["who"], "next")

    def test_a_stale_claim_is_taken_and_released_without_a_delete(self):
        self.assertTrue(self.claim(self.e, "dead", ends=DEAD)[0])
        ok, h = self.claim(self.d, "next", ends=LIVE)
        self.assertTrue(ok, h)
        self.assertEqual(h["took_over"]["who"], "dead")
        self.assertTrue(land_claims.release(self.d, LAND, "b", h["sha"]))
        self.assertIsNone(land_claims.holder(self.e, LAND, "b"))
        self.assertEqual(land_claims.claims(self.e, LAND), [])
        ok, h = self.claim(self.e, "later", ends=LIVE)          # free again: a plain claim takes it
        self.assertTrue(ok, h)
        self.assertNotIn("took_over", h)
        self.assertEqual(len(self.refs()), 4)

    def test_the_proxy_refuses_a_forced_update(self):
        self.assertTrue(self.claim(self.e, "dead", ends=LIVE)[0])
        # the claim is a file on board-mirror: a forced push that would erase it is refused (not a fast-forward)
        self.assertNotEqual(self.g("push", "-q", "--force", "origin", "main:refs/heads/board-mirror").returncode, 0)
        self.assertEqual(land_claims.holder(self.d, LAND, "b")["who"], "dead")

    def test_an_old_holder_cannot_release_a_newer_claim(self):
        _, old = self.claim(self.e, "dead", ends=DEAD)
        self.assertTrue(self.claim(self.d, "next", ends=LIVE)[0])
        self.assertFalse(land_claims.release(self.e, LAND, "b", old["sha"]))
        self.assertEqual(land_claims.holder(self.d, LAND, "b")["who"], "next")


class OpenOrigin(Repo):
    def test_a_release_ends_every_file_of_the_key(self):
        e = self.clone("e")
        with mock.patch.dict(os.environ, {"KIT_SESSION_ID": "dead"}):
            land_claims.claim(e, LAND, "b", ends=LIVE)
        ok, h = land_claims.claim(self.d, LAND, "b", ends=LIVE, said="take it")
        self.assertTrue(ok, h)
        self.assertTrue(land_claims.release(self.d, LAND, "b", h["sha"]))
        self.assertIsNone(land_claims.holder(e, LAND, "b"))
        self.assertEqual(land_claims.claims(e, LAND), [])


class LandBranch(ProxyBase):
    def land(self, *extra):
        return subprocess.run([sys.executable, "-I", os.path.join(self.d, ".kit", "landing.py"), "land", "--branch", "w", *extra],
                              capture_output=True, text=True, cwd=self.d, env=dict(self.env, KIT_SESSION_ID="next"))

    def test_land_branch_takes_over_on_the_order_only(self):
        self.g("checkout", "-q", "-b", "w")
        self.put("new.py", "x = 1\n")
        self.g("push", "-q", "origin", "w")
        self.g("checkout", "-q", "main")
        with mock.patch.dict(os.environ, {"KIT_SESSION_ID": "dead"}):
            self.assertTrue(land_claims.claim(self.e, LAND, "w", ends=LIVE)[0])
        tip = self.g("rev-parse", "w").stdout.strip()
        self.land()
        self.assertNotEqual(self.g("ls-remote", "origin", "main").stdout.split()[0], tip)
        self.g("fetch", "-q", "origin", "main")
        self.assertNotEqual(self.g("merge-base", "--is-ancestor", tip, "origin/main").returncode, 0)
        r = self.land("--take-over", "the old lands crashed")
        self.g("fetch", "-q", "origin", "main")
        self.assertEqual(self.g("merge-base", "--is-ancestor", tip, "origin/main").returncode, 0, r.stdout + r.stderr)
        self.assertIsNone(land_claims.holder(self.e, LAND, "w"))
        log = Path(self.g("rev-parse", "--git-common-dir").stdout.strip())
        log = log if log.is_absolute() else Path(self.d, log)
        rows = [json.loads(ln) for ln in (log / "kit-lands.jsonl").read_text().splitlines()]
        self.assertEqual([r.get("said") for r in rows], [None, "the old lands crashed"])


class NoClaimRefs(Proxy):
    """The real web proxy: origin refuses every ref outside branches (refs/kit/* got 403, FL1). The claims are files on
    board-mirror, a branch, so the owner's order still takes the claim, and a branch it cannot push says why."""

    def test_the_owners_order_takes_the_claim_where_only_branches_push(self):
        Path(self.o, "hooks", "pre-receive").write_text("#!/bin/sh\nwhile read old new ref; do\n"
                                                         "  case \"$ref\" in refs/heads/*) ;; *) exit 1 ;; esac\ndone\n")
        self.assertTrue(self.claim(self.e, "dead", ends=LIVE)[0])
        ok, h = self.claim(self.d, "next", ends=LIVE, said="they crashed, take over")
        self.assertTrue(ok, h)
        self.assertEqual(h["took_over"]["who"], "dead")
        ok, h = self.claim(self.e, "third", ends=LIVE)               # without the order, the holder still stops it
        self.assertFalse(ok)
        self.assertEqual(h["who"], "next")

    def test_stress_a_board_branch_that_cannot_be_pushed_says_why_and_the_order(self):
        self.assertTrue(self.claim(self.e, "dead", ends=LIVE)[0])
        Path(self.o, "hooks", "pre-receive").write_text("#!/bin/sh\necho 'no pushes today' >&2\nexit 1\n")
        ok, h = self.claim(self.d, "next", ends=LIVE, said="they crashed, take over")
        self.assertFalse(ok)
        self.assertEqual(h["who"], "?")                           # take_claim reads this as: the land goes on unclaimed
        self.assertIn("they crashed, take over", h["error"])
        self.assertIn("no pushes today", h["error"])


if __name__ == "__main__":
    unittest.main()
