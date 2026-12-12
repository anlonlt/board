"""P4.1b: `kit.py find <words>`: one search over everywhere a past discussion can be, before anyone says it is absent.

It looks in: the board's posts and comments (the mirror branch now, and its history: a comment gone or filed under
another id still matches by its text), every branch's commit messages and the unmerged branches' files, the plan and
docs/, the code, the chat logs (the kit-usage branch and this machine's .kit/run/usage/chats/ and .kit/run/chats/), and the runtimes' own
transcript folders when this machine has them (Claude Code's ~/.claude/projects/, Antigravity's brain folder).
It prints each matching line with where it came from, then the places it searched. The words match as one phrase,
case-insensitive. GC1: it answers from an index (kitcore.find_index, SQLite FTS5) that first reads only what is new.
"""
import glob
import os
import subprocess
import time

from kitcore import common as _common
from kitcore import find_index as _fi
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


def unmerged_branches(root):
    trunk = _ref(root, "main") or "HEAD"
    rc, out = _git(root, "branch", "-r", "--no-merged", trunk, "--format=%(refname)")
    return [b for b in out.split() if not b.endswith(("/" + MIRROR, "/" + USAGE, "/HEAD"))] if rc == 0 else []


def catch_up(root, home=None, ix=None):
    """GC1: the index reads what is new since the last find, nothing else: each ref's tip, the board's history since
    its last read, every commit no find saw, each local file's size and time. Returns the index and what it read."""
    ix = ix or _fi.Index(root)
    mirror, usage = _ref(root, MIRROR), _ref(root, USAGE)
    if mirror:
        ix._tree("board", mirror, "board/")
        ix._history("board-history", mirror, "board/")
    ix._commits("commits")
    branches = unmerged_branches(root)
    for b in branches:
        ix._tree("branch:" + b, b)
    live = {"branch:" + b for b in branches}
    for (place,) in ix.db.execute("select place from tips where place like 'branch:%'").fetchall():
        if place not in live:                           # merged or deleted since: no longer an unmerged branch's file
            ix.db.execute("delete from refmap where place=?", (place,))
            ix.db.execute("delete from tips where place=?", (place,))
    ix._tree("checkout", "HEAD")
    rc, out = _git(root, "status", "--porcelain", "--untracked-files=all")
    changed = [ln[3:].split(" -> ")[-1] for ln in out.splitlines() if len(ln) > 3] if rc == 0 else []
    ix._files("checkout", [os.path.join(root, f) for f in changed if not f.startswith((".kit/", ".board/"))])
    if usage:
        ix._tree("usage", usage, "chats/")
    ix._files("chats", sorted(glob.glob(os.path.join(root, ".kit", "run", "chats", "*.md")) +   # IM1: save_chat writes
                              glob.glob(os.path.join(root, ".kit", "run", "usage", "chats", "*.md"))))  # here
    ix.transcripts = _fi.transcript_files(home, TRANSCRIPTS)
    for d, files in ix.transcripts:
        ix._files("transcripts:" + d, files)
    ix.commit()
    return ix, changed, branches, mirror, usage


def _line_of(text, n):
    lines = text.splitlines()
    return lines[n - 1] if 0 < n <= len(lines) else ""


def find(words, root=None, home=None):
    """{phrase, hits: [(where, line)], searched: [places], more: {place: n}, seconds, read}."""
    root = root or K("ROOT")
    phrase = " ".join(words).strip()
    if not phrase:
        return {"phrase": "", "hits": [], "searched": [], "more": {}}
    t0 = time.time()
    ix, changed, branches, mirror, usage = catch_up(root, home)
    caught = time.time() - t0
    ids = ix.lines_matching(phrase)
    occ = []
    for i in range(0, len(ids), 500):
        chunk = ids[i:i + 500]
        occ += ix.db.execute("select occ.line, occ.n, srcs.kind, srcs.key, srcs.label from occ join srcs on srcs.id = occ.src "
                             "where occ.line in (%s)" % ",".join("?" * len(chunk)), chunk).fetchall()
    places = {}                                         # place name -> [(sort key, loader of the line shown)]
    low = phrase.lower()
    board = "the board now (%s)" % MIRROR
    hist = "the board's history (comments and posts as they were)"
    commits = "every branch's commit messages"
    unm = "the unmerged branches' files (%d branches)" % len(branches)
    docs, code = "the plan and docs/", "the code (this checkout)"
    chats = "the chat logs (%s; .kit/run/usage/chats/)" % (usage.rsplit("/", 1)[-1] if usage else "no %s branch here" % USAGE)
    changed_set = set(changed)
    blobs, seen = {}, set()

    def blob_text(sha):
        if sha not in blobs:
            blobs[sha] = _git(root, "cat-file", "-p", sha)[1]
        return blobs[sha]

    for line, n, kind, key, label in sorted(set(occ)):
        if kind == "commit":
            k = (commits, key)
            if k not in seen:
                seen.add(k)
                places.setdefault(commits, []).append((label, lambda label=label: label))
            continue
        if kind == "file":
            k = (label, key)
            if k in seen:
                continue
            if label == "checkout":
                rel = os.path.relpath(key, root)
                where = docs if rel.startswith("docs/") else code
                places.setdefault(where, []).append(((rel, n), lambda key=key, n=n, rel=rel: "%s:%d:%s" % (rel, n, _file_line(key, n))))
            elif label == "chats":
                places.setdefault(chats, []).append(((key, n), lambda key=key, n=n: "%s:%d:%s" % (os.path.basename(key), n, _file_line(key, n))))
            else:                                       # a transcript: the file and its first matching line
                seen.add(k)
                d = label.split(":", 1)[1]
                full = os.path.expanduser(d) if home is None else d.replace("~", home, 1)
                places.setdefault("the runtime's transcripts (%s)" % d, []).append(((key, n), lambda key=key, n=n, full=full: "%s:%d" % (os.path.relpath(key, full), n)))
            continue
        rows = ix.db.execute("select place, ref, path from refmap where blob=?", (key,)).fetchall()
        rows = [r for r in rows if (r[0] == "board-history") == (kind == "hblob")]   # a version's own lines are history's
        for place, ref, path in rows:
            k = (place, ref, path, n)
            if k in seen:
                continue
            seen.add(k)
            if place == "board":
                places.setdefault(board, []).append(((path, n), lambda key=key, n=n, path=path: "%s:%d:%s" % (path, n, _line_of(blob_text(key), n))))
            elif place == "board-history":
                places.setdefault(hist, []).append(((ref, path, n), lambda key=key, n=n, path=path, ref=ref: "%s %s:%d:%s" % (ref, path, n, _line_of(blob_text(key), n))))
            elif place.startswith("branch:"):
                places.setdefault(unm, []).append(((ref, path, n), lambda key=key, n=n, path=path, ref=ref: "%s %s:%d:%s" % (ref.rsplit("/", 1)[-1], path, n, _line_of(blob_text(key), n))))
            elif place == "checkout":
                if path in changed_set or path.startswith((".kit/", ".board/")):
                    continue                            # its working copy differs: the file's own lines answer
                where = docs if path.startswith("docs/") else code
                places.setdefault(where, []).append(((path, n), lambda key=key, n=n, path=path: "%s:%d:%s" % (path, n, _line_of(blob_text(key), n))))
            elif place == "usage":
                places.setdefault(chats, []).append(((path, n), lambda key=key, n=n, path=path: "%s:%d:%s" % (path, n, _line_of(blob_text(key), n))))
    hits, searched, more = [], [], {}
    order = ([board, hist] if mirror else []) + [commits, unm, docs, code, chats] + \
        ["the runtime's transcripts (%s)" % d for d, _ in ix.transcripts]
    if not mirror:
        searched.append("the board: no %s branch here (`git fetch origin %s`)" % (MIRROR, MIRROR))
    for place in order:
        searched.append(place)
        rows, shown = sorted(places.get(place, []), key=lambda r: str(r[0])), 0
        for _, load in rows:
            text = load()
            if low not in text.lower() and place not in (commits,) and not place.startswith("the runtime's"):
                continue                                # a stale row (a file rewritten since): not a hit
            if shown < LIMIT:
                hits.append((place, _short(text)))
            shown += 1
        if shown > LIMIT:
            more[place] = shown - LIMIT
    return {"phrase": phrase, "hits": hits, "searched": searched, "more": more,
            "seconds": round(time.time() - t0, 2), "caught_up_s": round(caught, 2), "read": dict(ix.read)}


def _file_line(path, n):
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for i, ln in enumerate(fh, 1):
                if i == n:
                    return ln.rstrip("\n")
    except OSError:
        pass
    return ""


def find_text(res):
    out = ["find %r: %d line(s)" % (res["phrase"], len(res["hits"]))]
    for where, line in res["hits"]:
        out.append("- [%s] %s" % (where, line))
    for where, n in res["more"].items():
        out.append("- [%s] ... %d more" % (where, n))
    out.append("Searched: " + "; ".join(res["searched"]) + ".")
    if res.get("read") is not None:
        new = sum(res["read"].values())
        out.append("Index: %s new piece(s) read since the last find, answered in %.1f s." % (new, res.get("seconds") or 0))
    if not res["hits"]:
        out.append("Not found in any of those: say \"not found in <places>\", never \"there is none\".")
    return "\n".join(out)
