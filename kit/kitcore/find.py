"""P4.1b: `kit.py find <words>`: one search over everywhere a past discussion can be, before anyone says it is absent.

It looks in: the board's posts and comments (the mirror branch now, and its history: a comment gone or filed under
another id still matches by its text), every branch's commit messages and the unmerged branches' files, the plan and
docs/, the code, the chat logs (the kit-usage branch and this machine's .kit/run/chats/), and the runtimes' own
transcript folders when this machine has them (Claude Code's ~/.claude/projects/, Antigravity's brain folder).
It prints each matching line with where it came from, then the places it searched. The words match as one phrase,
case-insensitive.
"""
import glob
import os
import subprocess

from kitcore import common as _common
from kitcore.landing import K

MIRROR = "board-mirror"
USAGE = "kit-usage"
# signal: the count of the rest is printed with the place; 8 lines only cut what one screen shows, never a hit lost
LIMIT = 8                                    # lines kept per place (the rest are counted)
TRANSCRIPTS = ("~/.claude/projects", "~/.gemini/antigravity-cli/brain", "~/.gemini/antigravity/brain")


def _git(root, *args):
    try:
        r = _common.git(*args, cwd=root, timeout=120)   # signal: git's own exit decides; 120 s only stops a hung call
    except (OSError, subprocess.SubprocessError):
        return 1, ""
    return r.returncode, r.stdout


def _ref(root, name):
    for r in ("refs/remotes/origin/" + name, "refs/heads/" + name):
        if _git(root, "rev-parse", "-q", "--verify", r)[0] == 0:
            return r
    return ""


def _short(line, n=220):
    line = " ".join(str(line).split())
    return line if len(line) <= n else line[:n - 3] + "..."


def _grep_refs(root, refs, phrase):
    """One `git grep` over several refs: lines `<ref>:<path>:<n>:<text>`."""
    if not refs:
        return []
    rc, out = _git(root, "grep", "-I", "-i", "-F", "-n", "-e", phrase, *refs)
    return [l for l in out.splitlines() if l] if rc == 0 else []


def _grep_ref(root, ref, phrase, paths=()):
    rc, out = _git(root, "grep", "-I", "-i", "-F", "-n", "-e", phrase, ref, "--", *paths)
    return [l for l in out.splitlines() if l] if rc == 0 else []


def find(words, root=None, home=None):
    """{phrase, hits: [(where, line)], searched: [places], more: {place: n}}."""
    root = root or K("ROOT")
    phrase = " ".join(words).strip()
    hits, searched, more = [], [], {}

    def add(place, rows):
        searched.append(place)
        for r in rows[:LIMIT]:
            hits.append((place, _short(r)))
        if len(rows) > LIMIT:
            more[place] = len(rows) - LIMIT

    if not phrase:
        return {"phrase": "", "hits": [], "searched": [], "more": {}}
    mirror = _ref(root, MIRROR)
    if mirror:
        add("the board now (%s)" % mirror.rsplit("/", 1)[-1], _grep_ref(root, mirror, phrase, ("board/",)))
        rc, out = _git(root, "log", mirror, "-i", "-S", phrase, "--format=%h %ad %s", "--date=short", "--", "board/")
        add("the board's history (comments and posts as they were)", out.splitlines() if rc == 0 else [])
    else:
        searched.append("the board: no %s branch here (`git fetch origin %s`)" % (MIRROR, MIRROR))
    rc, out = _git(root, "log", "--all", "-i", "-F", "--grep", phrase, "--format=%h %ad %D %s", "--date=short")
    add("every branch's commit messages", out.splitlines() if rc == 0 else [])
    trunk = _ref(root, "main") or "HEAD"
    rc, out = _git(root, "branch", "-r", "--no-merged", trunk, "--format=%(refname)")
    unmerged = [b for b in out.split() if not b.endswith(("/" + MIRROR, "/" + USAGE, "/HEAD"))] if rc == 0 else []
    # one git grep over every unmerged branch at once (the owner, 2026-12-10: "find is supposed to be like a web
    # search"): 129 branches one call each took 89 s; their trees share most objects, read once here
    rows = []
    for i in range(0, len(unmerged), 200):
        for l in _grep_refs(root, unmerged[i:i + 200], phrase):
            ref, _, rest = l.partition(":")
            rows.append("%s %s" % (ref.rsplit("/", 1)[-1], rest))
    add("the unmerged branches' files (%d branches)" % len(unmerged), rows)
    rc, out = _git(root, "grep", "-I", "-i", "-F", "-n", "-e", phrase, "--", "docs/")
    add("the plan and docs/", out.splitlines() if rc == 0 else [])
    rc, out = _git(root, "grep", "-I", "-i", "-F", "-n", "-e", phrase, "--", ".", ":!docs/", ":!.kit/", ":!.board/")
    add("the code (this checkout)", out.splitlines() if rc == 0 else [])
    usage = _ref(root, USAGE)
    rows = _grep_ref(root, usage, phrase, ("chats/",)) if usage else []
    local = sorted(glob.glob(os.path.join(root, ".kit", "run", "chats", "*.md")))
    for f in local:
        try:
            with open(f, encoding="utf-8", errors="replace") as fh:
                rows += ["%s:%d:%s" % (os.path.basename(f), i + 1, l.rstrip()) for i, l in enumerate(fh)
                         if phrase.lower() in l.lower()]
        except OSError:
            continue
    add("the chat logs (%s; .kit/run/chats/)" % (usage.rsplit("/", 1)[-1] if usage else "no %s branch here" % USAGE), rows)
    for d in TRANSCRIPTS:
        full = os.path.expanduser(d) if home is None else d.replace("~", home, 1)
        if not os.path.isdir(full):
            continue
        rows = []
        for f in glob.glob(os.path.join(full, "**", "*.jsonl"), recursive=True) + \
                glob.glob(os.path.join(full, "**", "*.md"), recursive=True):
            try:
                with open(f, encoding="utf-8", errors="replace") as fh:
                    for i, l in enumerate(fh):
                        if phrase.lower() in l.lower():
                            rows.append("%s:%d" % (os.path.relpath(f, full), i + 1))
                            break
            except OSError:
                continue
        add("the runtime's transcripts (%s)" % d, rows)
    return {"phrase": phrase, "hits": hits, "searched": searched, "more": more}


def find_text(res):
    out = ["find %r: %d line(s)" % (res["phrase"], len(res["hits"]))]
    for where, line in res["hits"]:
        out.append("- [%s] %s" % (where, line))
    for where, n in res["more"].items():
        out.append("- [%s] ... %d more" % (where, n))
    out.append("Searched: " + "; ".join(res["searched"]) + ".")
    if not res["hits"]:
        out.append("Not found in any of those: say \"not found in <places>\", never \"there is none\".")
    return "\n".join(out)
