#!/usr/bin/env python3
"""M19: any role's correction is logged, and found work is planned before done.

F82 (MAP2, 2026-12-02): a part found work, wrote it in chat and in its post, and planned none of it until the owner
asked; nothing logged it, because the kit's two catches (kit_owner_signal.py's corrections, promised_steps) were for
the orchestrator only.

I1: the owner's correction of a part, a review, the clerk is logged with the role (kit/hooks/kit_owner_signal.py).
I3: promised_steps lists a part's or a review's promise, not only the orchestrator's.
P3.1a (2026-12-08): I2, I4 and I6 (done refusing a handoff that names unplanned work: found_work) are retired with
that check; done keeps 8 checks.
"""
import importlib.util
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "kit" / "hooks"))


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, str(ROOT / rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


sig = load("sig_m19", "kit/hooks/observe_rules.py")
K = load("kit_m19", "scripts/kit.py")
NOW = datetime(2026, 12, 2, 6, 0, tzinfo=timezone.utc)


def _z(h, m=0):
    return datetime(2026, 12, 2, h, m, tzinfo=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")



class _Ledger(unittest.TestCase):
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
        self.led = load("led_m19", "kit/ledger.py")

    def entries(self):
        return [e for e in self.led.load_entries(os.path.join(self.root, ".board", "memory"))
                if str(e.get("theme") or "").endswith("-error")]

    def say(self, prompt, role, sid):
        os.environ["KIT_ROLE"] = role
        return sig.on_prompt({"hook_event_name": "UserPromptSubmit", "prompt": prompt, "session_id": sid, "cwd": self.root})


sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__))))
from test_nr1_class_fix import turns  # noqa: E402  (NR1: his turns are usage rows now)


class I1Corrections(_Ledger):
    """NR1: the hook writes no `<role>-error` ledger entry in any role; his turns are usage rows, the row's `role` says
    whose chat (scripts/usage.py record)."""

    def test_I1_no_role_gets_a_ledger_entry_from_the_hook(self):
        for role in ("part", "review", "clerk", "orchestrator", ""):
            self.assertIsNone(self.say("Why didn't you plan the survey you found? You wrote it and planned nothing.", role,
                                       "s-" + role))
        self.assertEqual(self.entries(), [])

    def test_stress_I1_the_row_holds_his_typed_turns_only(self):
        got = turns(["Board comment from the owner on post m19: \"why did you stop\"",
                     "[SYSTEM NOTIFICATION - NOT USER INPUT] why did you stop",
                     "Your prompt is printed by kit.py resume: why did you ... no, run it",
                     "<agent-message from=\"a1\">why did you stop</agent-message>",
                     "thanks", "Run the tests and push."])
        self.assertEqual([t["quote"] for t in got], ["thanks", "Run the tests and push."])


POSTS = {"m19-x": {"train": "memory", "part": "M19", "title": "found work", "created_at": _z(1)},
         "map3-y": {"train": "map", "part": "MAP3", "title": "a better survey", "created_at": _z(2)},
         "cl91-z": {"train": "t", "part": "CL91", "title": "artifact", "created_at": _z(0)},
         "r7-w": {"train": "t", "part": "R7", "title": "runner", "created_at": _z(0)}}


def post(**kw):
    p = {"part": "M19", "train": "memory", "handoff": "", "not_checked": ["nothing left unchecked"], "body": ""}
    p.update(kw)
    return p


class I3Promises(unittest.TestCase):
    def test_I3_a_part_s_and_a_review_s_promise_are_listed(self):
        comments = {"a": {"post_id": "map2-x", "from": "part", "created_at": _z(3), "text": "Found it. I'll add a step for the valves."},
                    "b": {"post_id": "m16-x", "from": "consultant", "kind": "review", "created_at": _z(4),
                          "text": "Good work. We will plan a step to survey the readers."},
                    "c": {"post_id": "x", "from": "MAP2", "created_at": _z(4, 30), "text": "I'll add MAP9 next."}}
        rows = K._sessions.promised_steps({}, comments, now=NOW)
        self.assertEqual(sorted(r["who"] for r in rows), ["MAP2", "consultant", "part"])
        lines = K._sessions.promised_lines({}, comments, now=NOW)
        self.assertTrue(any("(part)" in x and "valves" in x for x in lines), lines)

    def test_I3_a_part_s_promise_in_its_own_post_is_listed(self):
        posts = {"note-1": {"from": "part", "created_at": _z(3), "title": "MAP2 notes", "body": "I'll write a step for the readers."}}
        self.assertEqual(len(K._sessions.promised_steps(posts, {}, now=NOW)), 1)

    def test_stress_I3_the_owner_the_kit_and_planned_promises_are_not_listed(self):
        comments = {"o": {"post_id": "x", "from": "owner", "created_at": _z(3), "text": "I will add a step for that myself."},
                    "k": {"post_id": "x", "from": "kit", "created_at": _z(3), "text": "I'll add a step for the conflict."},
                    "f": {"post_id": "x", "from": "kit", "kind": "conflict", "created_at": _z(3), "text": "we'll add a step"},
                    "p": {"post_id": "x", "from": "part", "created_at": _z(3), "text": "I'll add MAP3 for it."},
                    "q": {"post_id": "x", "from": "part", "created_at": _z(3), "text": "`I'll add a step` is the old phrasing."},
                    "old": {"post_id": "x", "from": "part", "created_at": "2026-11-20T00:00:00Z", "text": "I'll add a step for X."}}
        self.assertEqual(K._sessions.promised_steps(POSTS, comments, now=NOW), [])
        # narrowed to one author, as M16 called it
        comments = {"a": {"post_id": "x", "from": "part", "created_at": _z(3), "text": "I'll add a step for the valves."}}
        self.assertEqual(K._sessions.promised_steps({}, comments, now=NOW, author="orchestrator"), [])


    def test_stress_I3_a_part_s_promise_in_odd_wording_is_listed_with_who(self):
        comments = {"a": {"post_id": "map2-x", "from": "MAP2", "created_at": _z(5),
                          "text": "Valves found.\nNEXT, I WILL QUEUE MAP12"},
                    "b": {"post_id": "map2-x", "from": "review", "created_at": _z(5), "text": "We'd also propose a step: readers for documents."}}
        rows = K._sessions.promised_steps(POSTS, comments, now=NOW)
        self.assertEqual(sorted(r["who"] for r in rows), ["MAP2", "review"], rows)


if __name__ == "__main__":
    unittest.main()
