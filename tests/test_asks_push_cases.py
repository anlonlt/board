"""R6 / CL89, judged by NR1 (the owner, 2026-12-10: "nothing should rely on regex to enforce stuff"): a message that
asks (its "?") while HEAD holds commits no remote has is refused, whatever its words; once pushed, nothing is refused.
The words are never read: the same push question passes when the work is pushed, and an ordinary question is refused
while it is not. Break: bring back a word list (ASK_PUSH_RE) and test_the_words_decide_nothing fails."""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kit", "hooks"))
import guard_rules as k  # noqa: E402

ASKS = ["Want me to push this?", "Je pousse sur main ?", "Any thoughts on the merge strategy?",
        "Can I see the landing page?", "I pushed it. Next: should we add a test?"]
SAYS = ["Pushed to origin/work.", "Should I push? No: the stop hook does.", "`push?` is what it printed."]


def git(d, *a):
    return subprocess.run(["git", "-C", d] + list(a), capture_output=True, text=True, check=True)


def repo(d, remote=True):
    """A checkout with one commit; with `remote`, a bare origin that does not hold it yet."""
    p = os.path.join(d, "p")
    os.makedirs(p)
    git(p, "init", "-q", "-b", "work")
    git(p, "config", "user.email", "t@t")
    git(p, "config", "user.name", "t")
    if remote:
        bare = os.path.join(d, "bare.git")
        subprocess.run(["git", "init", "-q", "--bare", bare], check=True)
        git(p, "remote", "add", "origin", bare)
    with open(os.path.join(p, "f.txt"), "w") as fh:
        fh.write("1")
    git(p, "add", "f.txt")
    git(p, "commit", "-qm", "work")
    return p


class AsksPush(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="nr1-push-")
        self.p = repo(self.d)

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def test_cases(self):
        """Unpushed: every question is refused, a statement is not."""
        data = {"cwd": self.p}
        self.assertEqual([t for t in ASKS if not k.asks_push(t, data)], [])
        self.assertEqual([t for t in SAYS if k.asks_push(t, data)], [])

    def test_the_words_decide_nothing(self):
        """Pushed: the very push question passes; a checkout with no remote has nothing to push."""
        git(self.p, "push", "-q", "origin", "work")
        self.assertEqual([t for t in ASKS if k.asks_push(t, {"cwd": self.p})], [])
        os.makedirs(os.path.join(self.d, "solo"))
        solo = repo(os.path.join(self.d, "solo"), remote=False)
        self.assertFalse(k.asks_push("Want me to push this?", {"cwd": solo}))


if __name__ == "__main__":
    unittest.main()
