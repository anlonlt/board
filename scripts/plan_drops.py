"""P0.5: the cleanup plan's silent drops, listed: a "retire" with no reason, a closed Appendix F row that does not name
its source's Done-when items (or "none, because ..."), and a "none" said for a post whose Done-when list exists.

    python3 -I scripts/plan_drops.py [--plan docs/CLEANUP-PLAN.md] [--mirror origin/board-mirror]

Prints one line a drop and exits 1 when there is any; 0 and nothing otherwise.
"""
import argparse
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "kit"))
from kitcore import common  # noqa: E402  (B1: git only through common.git)
PLAN = os.path.join(ROOT, "docs", "CLEANUP-PLAN.md")
ROW_ID = re.compile(r"\bP\d\.\d+[a-z]?\b")
DONE_WHEN = re.compile(r"done when", re.I)
NO_LIST = "has no Done-when list"


def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def rows(text, head, stop=None):
    """The data rows (cells) of the first table after `head`, before `stop`."""
    i = text.find(head)
    if i < 0:
        return []
    j = text.find(stop, i + len(head)) if stop else -1
    out, seen = [], False
    for ln in text[i:j if j > 0 else len(text)].splitlines()[1:]:
        if not ln.startswith("|"):
            if seen:
                break
            continue
        seen = True
        c = cells(ln)
        if ln.startswith("|---") or c[0] in ("#", "Post", "PR", "Question"):
            continue
        out.append(c)
    return out


def status_table(text):
    """{row id: its status} from § 0.3."""
    return {c[0]: c[-1] for c in rows(text, "### 0.3", "### 0.4") if len(c) >= 6}


def is_done(rid, status):
    """A plan row is done; an id with no row of its own stands for its lettered rows (P1.5 = P1.5a, P1.5b)."""
    if rid in status:
        return status[rid].startswith("done")
    sub = [k for k in status if re.match(re.escape(rid) + r"[a-z]$", k)]
    return bool(sub) and all(status[k].startswith("done") for k in sub)


def reason_of(fate):
    """The words a "retire" cell gives after the word itself, a bare row id or punctuation left out."""
    rest = re.sub(r"(?i)^\s*retire\b", "", fate)
    rest = ROW_ID.sub("", rest)
    return re.findall(r"[A-Za-z]{3,}", rest)


def retire_drops(text):
    out = []
    for c in rows(text, "## Appendix B", "## Appendix C"):
        fate = c[-1]
        if re.match(r"(?i)\s*retire\b", fate) and len(reason_of(fate)) < 3:
            out.append("Appendix B #%s %s: retired with no reason" % (c[0], c[1]))
    return out


def built_in_drops(text, lists=None):
    """Closed Built-in rows (every plan row they name done) that do not name the source's Done-when items. `lists`:
    {post name: True when its post has a Done-when list}, from the board's git copy; None: not checked."""
    status = status_table(text)
    i = text.find("## Appendix F")
    out = []
    for c in rows(text[i:] if i >= 0 else "", "**Built in:**", "**Superseded:**"):
        name = (re.findall(r"`([^`]+)`", c[0]) or [c[0]])[0]
        ids = ROW_ID.findall(c[2] if len(c) > 2 else "")
        closed = bool(ids) and all(is_done(x, status) for x in ids)
        dw = c[3] if len(c) > 3 else ""
        if closed and not re.match(r"(?i)\s*(met\b|not met\b|none, because\b)", dw):
            out.append("Appendix F `%s`: closed by %s, names no Done-when items of its source" % (name, "+".join(ids)))
        elif lists is not None and NO_LIST in dw and lists.get(name):
            out.append("Appendix F `%s`: says its post has no Done-when list, and it has one" % name)
    return out


def superseded_drops(text):
    i = text.find("## Appendix F")
    out = []
    for c in rows(text[i:] if i >= 0 else "", "**Superseded:**", "**Owner questions:**"):
        if len(c) < 2 or len(re.findall(r"[A-Za-z]{3,}", c[1])) < 3:
            out.append("Appendix F superseded %s: closed with no reason" % c[0])
    return out


def mirror_lists(names, ref="origin/board-mirror", root=ROOT):
    """{name: the post has a Done-when list} for the names whose post the board's git copy holds (one post a name, its id
    or the ids it starts); None when there is no git copy here."""
    r = common.git("ls-tree", "--name-only", ref, "board/posts/", cwd=root)
    if r.returncode != 0:
        return None
    files = [os.path.basename(f) for f in r.stdout.split()]
    out = {}
    for n in names:
        hit = [f for f in files if f == n + ".json" or f.startswith(n + "-")]
        if len(hit) != 1:
            continue
        s = common.git("show", "%s:board/posts/%s" % (ref, hit[0]), cwd=root)
        try:
            p = json.loads(s.stdout)
        except ValueError:
            continue
        out[n] = any(DONE_WHEN.search(str(p.get(k) or "")) for k in ("task", "body"))
    return out


def drops(text, lists=None):
    return retire_drops(text) + built_in_drops(text, lists) + superseded_drops(text)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--plan", default=PLAN)
    ap.add_argument("--mirror", default="origin/board-mirror", help="the board's git copy ('' : not read)")
    a = ap.parse_args(argv)
    with open(a.plan, encoding="utf-8") as fh:
        text = fh.read()
    lists = None
    if a.mirror:
        i = text.find("## Appendix F")
        names = [(re.findall(r"`([^`]+)`", c[0]) or [c[0]])[0]
                 for c in rows(text[i:] if i >= 0 else "", "**Built in:**", "**Superseded:**")]
        lists = mirror_lists(names, a.mirror)
        if lists is None:
            print("plan_drops: no %s here: the Done-when lists are not compared with the posts" % a.mirror)
    found = drops(text, lists)
    for d in found:
        print(d)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
