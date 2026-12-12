#!/usr/bin/env python3
"""kitcore.owner_order (D33): the owner's order in one form: `--said "<his words>"`, one minimum, one record.

The owner, 2026-12-12: "And shouldn't every command have a systematic flag ? Why is there a owner said flag on one, and a
--said flag on another ?" Before: the guard took `# owner said: <words>` (12 characters at least, recorded), while
`kit.py land --said`, `land --take-over --said` and `claim _orchestrator --said` took any words, unchecked and unrecorded.
Now every place reads his words with `words()`, refuses them with `refusal()` and records them with `record()`: a kit
command as its `--said` flag, a guarded shell command as a trailing `# --said "<his words>"`. Stdlib only: the hooks load
this file by its path.
"""
import json
import os
import re
import shlex
import time

FLAG = "--said"
# signal: his quote must name what he asked for; "yes" or "do it" names nothing, and 12 characters only refuses those
MIN = 12
RECORD = os.path.join(".kit", "run", "owner-asked.jsonl")
# the old guard form, refused with the one form named (D33: never two forms)
OLD = re.compile(r"#\s*owner said:", re.I)
_FLAG = re.compile(r"(?:^|\s)--said(?:=|\s+)(.+)$")


# what the guard says, by part (a test compares against these, D21)
TOO_SHORT = "under %d characters"
ONE_FORM = "the owner's order has one form now (D33)"

def form(cmd="<the command>"):
    """How his order is written, the one way, for a refusal's text."""
    return '%s %s "<his words, as he typed them>"' % (cmd, FLAG)


def words(command):
    """His words as given with `--said` on the command's last line (a kit flag, or after a `#` on a shell command); None
    when there are none. `--said "a b"`, `--said 'a b'`, `--said=a` and `# --said a b` all read."""
    text = str(command or "").rstrip()
    last = text.splitlines()[-1] if text else ""
    m = _FLAG.search(last)
    if not m:
        return None
    rest = m.group(1).strip()
    if rest[:1] in ("'", '"'):
        try:
            return (shlex.split(rest) or [""])[0]
        except ValueError:
            return rest.strip("'\"")
    return rest if "#" in last[:m.start() + 1] else rest.split()[0]


def norm(text):
    return " ".join(str(text or "").lower().replace("’", "'").strip("\"'` ").split())


def refusal(said, cmd="<the command>"):
    """'' when `said` can stand as his order; else why not, with the one form (D33)."""
    q = norm(said)
    if not q:
        return "his words are missing: %s" % form(cmd)
    if len(q) < MIN:
        return ("his words (%r) are " + TOO_SHORT + ": quote what he asked for, not a yes: %s") % (said, MIN, form(cmd))
    return ""


def old_form(command):
    """D33: the guard's old `# owner said:` form, named so it is rewritten, never taken: '' when not used."""
    if OLD.search(str(command or "")):
        return (ONE_FORM + ": end the command with `# %s \"<his words>\"`, not `# owner said:`") % FLAG
    return ""


def record(root, where, said, command="", session=""):
    """One row in .kit/run/owner-asked.jsonl for every place his order let something through. True when written."""
    try:
        p = os.path.join(root or ".", RECORD)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "session": session or "",
                                 "guard": where, "said": norm(said), "command": str(command)[:500]},
                                ensure_ascii=False) + "\n")
        return True
    except OSError:
        return False
