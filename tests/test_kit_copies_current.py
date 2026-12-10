"""CL12 (orchestrator's check, 2026-11-23): the kit's own install (.kit/) must run the kit as it is in kit/.
P3.6 (D7): `AllInstalledFiles` compares every file `install.py . --update --dry-run` would write with what is there.

A fix merged into kit/board/ did not reach the owner's board because .kit/board.html, .kit/strings.py and
.kit/strings.en.json were older copies. This fails when any copy differs; the fix is `python3 -I install.py . --update`.
"""
import hashlib
import json
import os
import subprocess
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

COPIES = {  # .kit/<name> is a byte copy of kit/<path>
    "strings.py": "kit/board/strings.py",
    "strings.en.json": "kit/board/strings.en.json",
    "shim.js": "kit/board/shim.js",
    "board_cli.py": "kit/board/board_cli.py",
    "board_server.py": "kit/board/board_server.py",
}
# Runs install in its own process, with Installer.put recording what it would write (sha256 per path); --dry-run
# writes nothing.
_PROBE = r"""
import contextlib, hashlib, io, json, sys
root = sys.argv[1]
sys.path.insert(0, root)
import install
seen = {}
put = install.Installer.put
def record(self, rel, data, past=()):
    seen[rel] = hashlib.sha256(data.encode("utf-8") if isinstance(data, str) else data).hexdigest()
    return put(self, rel, data, past)
install.Installer.put = record
with contextlib.redirect_stdout(io.StringIO()):
    install.main([root, "--update", "--dry-run"])
print(json.dumps(seen))
"""
# T1: what these tests need; where it is not met they skip, and the runner says "not checked here"
NEEDS_FOR = {
    "KitCopiesCurrent": ("kit_installed",),
}
FIX = "rerun `python3 -I install.py . --update` and commit .kit/"


class _Args:
    def __getattr__(self, k):  # install.load_config reads optional flags; none is given here
        return None


def read(rel, mode="r"):
    with open(os.path.join(ROOT, rel), mode, **({} if "b" in mode else {"encoding": "utf-8"})) as fh:
        return fh.read()


@unittest.skipUnless(os.path.isfile(os.path.join(ROOT, ".kit", "config.json")), "the kit is not installed on its own repo")
class KitCopiesCurrent(unittest.TestCase):
    def test_byte_copies_match(self):
        for name, src in COPIES.items():
            if not os.path.isfile(os.path.join(ROOT, ".kit", name)):
                continue
            self.assertEqual(read(".kit/" + name, "rb"), read(src, "rb"), ".kit/%s differs from %s: %s" % (name, src, FIX))

    def test_board_page_is_the_rendered_template(self):
        import install
        c = install.load_config(ROOT, _Args())
        if (c.get("kit") or {}).get("palette") or os.path.exists(os.path.join(ROOT, ".kit", "strings.json")):
            self.skipTest("a palette or a translation changes the page; compare by install --update instead")
        page = install.render(read("kit/board/board.template.html"), c)
        self.assertTrue(page == read(".kit/board.html"), ".kit/board.html is not the current kit/board/board.template.html: " + FIX)


    def test_every_installed_file_is_current(self):
        out = subprocess.run([sys.executable, "-I", "-c", _PROBE, ROOT], capture_output=True, text=True,
                             timeout=120)  # measured: 0.4 s on web (2026-12-08)
        self.assertEqual(out.returncode, 0, out.stderr[-2000:])
        want = json.loads(out.stdout.strip().splitlines()[-1])
        self.assertTrue(any(r.startswith(".kit/") for r in want), "install --update --dry-run wrote nothing under .kit/")
        stale = []
        for rel, digest in sorted(want.items()):
            p = os.path.join(ROOT, rel)
            if not os.path.isfile(p):
                stale.append(rel + " (missing)")
            elif hashlib.sha256(read(rel, "rb")).hexdigest() != digest:
                stale.append(rel)
        self.assertEqual(stale, [], "%d installed file(s) differ from what the kit installs: %s. Run: "
                         "python3 -I install.py . --update" % (len(stale), ", ".join(stale)))


if __name__ == "__main__":
    unittest.main()


class NoRetiredHookLeftovers(unittest.TestCase):
    """The hook configs run only `.kit/hook.py` (unified hooks): a file left in .claude/hooks/kit/ or .agents/hooks/kit/
    that the kit no longer ships runs nowhere, and `install.py . --update` lists it every time."""

    def test_install_has_nothing_to_remove_or_keep(self):
        r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "install.py"), ROOT, "--update", "--dry-run"],
                           capture_output=True, text=True, timeout=120)
        left = [ln for ln in r.stdout.splitlines() if ln.startswith("removed ") or "the kit no longer ships it" in ln]
        self.assertEqual(left, [], "retired hook files still tracked: `git rm` them")
