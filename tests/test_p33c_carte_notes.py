"""P3.3c (3): what MAP6's domain modules held that the generated carte cannot say (traps, claims not to believe) is
kept in .board/carte-notes.md, and `kit.py carte` prints it. Every trap names a guard that exists, or says "none now"
with the guard it had: a guard renamed or deleted without the note changing fails here."""
import os
import re
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
from kitcore import blueprint  # noqa: E402

NOTES = os.path.join(ROOT, blueprint.NOTES_REL)


def _traps():
    text = open(NOTES, encoding="utf-8").read()
    sec = text.split("## Traps", 1)[1].split("## Do not believe", 1)[0]
    return [ln for ln in sec.splitlines() if ln.startswith("- ")]


class CarteNotes(unittest.TestCase):
    def test_the_carte_prints_the_notes(self):
        out = blueprint.carte(root=ROOT)
        # C1 (GC1): each trap is printed under its module, never as one global "## Traps" list
        self.assertEqual(sum(1 for ln in out.splitlines() if ln.startswith("    trap (")) + out.count("\n- trap ("),
                         len(_traps()))
        self.assertIn("## Do not believe", out)
        self.assertIn("kit/kitcore/", out)

    def test_every_guard_exists_or_says_none_now(self):
        traps = _traps()
        self.assertGreaterEqual(len(traps), 17)
        for ln in traps:
            g = ln.split("*Guard:*", 1)[1].strip()
            if g.startswith("none now (was "):
                continue
            m = re.match(r"`(?:test:)?([^`:]+)(?:::([^`]+))?`", g)
            self.assertTrue(m, ln)
            path, name = m.group(1), m.group(2)
            self.assertTrue(os.path.isfile(os.path.join(ROOT, path)), "guard gone: %s" % ln[:120])
            if name:
                src = open(os.path.join(ROOT, path), encoding="utf-8").read()
                for part in name.split("."):
                    self.assertRegex(src, r"(?m)^\s*(class|def) %s\b" % re.escape(part), "guard gone: %s" % ln[:120])


if __name__ == "__main__":
    unittest.main()
