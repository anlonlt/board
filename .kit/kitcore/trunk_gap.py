"""kitcore.trunk_gap (H1): what is not on the trunk yet, read from git alone: the branches on origin not merged into it
and the plan's status rows not done. A fresh session reads it in `resume`; no hand-over document is needed."""
import re
import subprocess

from kitcore import common as _common
from kitcore import stamps as _stamps

# copies and backups, never work of their own: the board's mirror, the usage ledger, the save hook's wip branches
SKIP = ("board-mirror", "kit-usage", "HEAD")
SKIP_PREFIX = ("wip/",)
# signal: R18, resume's size: 62 branches and 61 rows measured 2026-12-10 would add about 11 KB; the rest is counted
SHOWN = 15
# a status cell that means done: "done", "done (to verify ...)", "done, verified ..."
DONE = re.compile(r"^\s*done\b", re.I)


def _git(root, *args):
    try:
        r = _common.git(*args, cwd=root, timeout=60)   # signal: git's own exit decides; 60 s only stops a hung call
    except (OSError, subprocess.SubprocessError):
        return 1, ""
    return r.returncode, r.stdout


def _trunk_ref(root, trunk):
    for r in ("refs/remotes/origin/" + trunk, "refs/heads/" + trunk):
        if _git(root, "rev-parse", "-q", "--verify", r)[0] == 0:
            return r
    return ""


def branches(root, trunk="main"):
    """[(name, date, title)] of origin's branches not merged into the trunk, newest first, less copies and backups."""
    tref = _trunk_ref(root, trunk)
    if not tref:
        return []
    rc, out = _git(root, "for-each-ref", "--no-merged=" + tref, "--sort=-committerdate",
                   "--format=%(refname:lstrip=3)%09%(committerdate:short)%09%(subject)", "refs/remotes/origin")
    got = []
    for ln in out.splitlines() if rc == 0 else []:
        name, date, title = (ln.split("\t", 2) + ["", ""])[:3]
        if not name or name in SKIP or name == trunk or name.startswith(SKIP_PREFIX):
            continue
        got.append((name, date, title))
    return got


def plan_rows(root, trunk="main"):
    """[(id, title, status)] of the plan's status table rows (read at the trunk) whose status is not done."""
    tref = _trunk_ref(root, trunk)
    text = ""
    for f in _stamps.PLAN_FILES:
        rc, out = _git(root, "show", "%s:%s" % (tref or "HEAD", f))
        if rc == 0 and out:
            text = out
            break
    rows, on = [], False
    for ln in text.splitlines():
        if ln.startswith("#"):
            on = "status table" in ln.lower()
            continue
        if not on or not ln.startswith("|"):
            continue
        cells = [c.strip() for c in ln.strip().strip("|").split("|")]
        if len(cells) < 3 or set(cells[0]) <= set("-: ") or cells[0].lower() in ("pr", "id", "row"):
            continue
        if not DONE.match(cells[-1]):
            rows.append((cells[0], cells[1], cells[-1]))
    return rows


def _cut(text, n=90):
    t = " ".join(str(text or "").split())
    return t if len(t) <= n else t[:n - 1].rstrip() + "…"


def lines(root, trunk="main", shown=SHOWN):
    """The resume section's lines: one per unlanded branch, then one per open plan row; past `shown` each is counted."""
    br, rows = branches(root, trunk), plan_rows(root, trunk)
    out = []
    for name, date, title in br[:shown]:
        out.append("- branch `%s` (%s): %s" % (name, date, _cut(title)))
    if len(br) > shown:
        out.append("- %d more branches: `git branch -r --no-merged origin/%s`" % (len(br) - shown, trunk))
    for rid, title, st in rows[:shown]:
        out.append("- plan row %s (%s): %s" % (rid, _cut(st, 40), _cut(title)))
    if len(rows) > shown:
        out.append("- %d more open plan rows: the plan's status table" % (len(rows) - shown))
    return out


def counts(root, trunk="main"):
    """RZ1: (branches, open plan rows) not on the trunk: what resume says; `kit.py trunk-gap` lists them."""
    return len(branches(root, trunk)), len(plan_rows(root, trunk))


def count_line(root, trunk="main"):
    """The brief's one line: how many branches and plan rows are not on the trunk, and where the list is."""
    nb, nr = len(branches(root, trunk)), len(plan_rows(root, trunk))
    if not (nb or nr):
        return ""
    return ("not on the trunk: %d branches, %d open plan rows (`kit.py resume --role orchestrator --section \"Work not "
            "on the trunk\"`)" % (nb, nr))
