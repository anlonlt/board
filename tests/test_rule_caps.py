"""P3.4b: kit.py asks capabilities (has()/caps()) where a PLATFORM_RULES row was computed from them; each form
gives the row's value on every platform, so the rows and the direct questions cannot drift apart."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "kit"))
from kitcore import platform as P  # noqa: E402

DIRECT = {
    "artifact_steps": lambda pl: P.has("board_io", "artifact_mcp", pl),
    "stale_gate": lambda pl: P.has("board_io", "artifact_mcp", pl),
    "leader_role": lambda pl: P.caps(pl, probe_local_board=False)["leader"],
    "cards": lambda pl: P.caps(pl, probe_local_board=False)["cards_builder"],
    "checkout_refetch": lambda pl: (not P.has("host", "cloud_vm", pl)),
    "device_cap_gate": lambda pl: P.device_cap_gate(pl),
    "real_project_run": lambda pl: P.real_project_mode(pl),
}


class CapabilityRowsAreAskedDirectly(unittest.TestCase):
    def test_each_direct_question_gives_the_rows_value_on_every_platform(self):
        for row, ask in DIRECT.items():
            for pl in P.PLATFORMS:
                with self.subTest(row=row, platform=pl):
                    self.assertEqual(ask(pl), P.rule(row, pl))

    def test_kit_pieces_no_longer_read_the_capability_rows_through_rule(self):
        here = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "kit", "kitcore")
        hits = []
        for f in sorted(os.listdir(here)):
            if f.endswith(".py"):       # P3.4b: kit.py's pieces are kitcore modules now (kitpy_*.py was all of them)
                text = open(os.path.join(here, f), encoding="utf-8").read()
                hits += ["%s: _rule(%r" % (f, r) for r in DIRECT if '_rule("%s"' % r in text]
        self.assertEqual(hits, [])


if __name__ == "__main__":
    unittest.main()
