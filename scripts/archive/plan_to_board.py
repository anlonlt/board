#!/usr/bin/env python3
"""The cleanup plan onto the board (T2; the owner, 2026-12-10): the open rows of docs/CLEANUP-PLAN.md's status table
(§ 0.3) become the items of about ten jobs (§ 0.4 groups them, at most 6 items a job, never one job per row), and the
board posts Appendix F closes are hidden (`removed: true`, kept in git). A done row stays in the plan as history.

    python3 -I scripts/plan_to_board.py [--dry-run]     every call and every hide it would make (the default)
    python3 -I scripts/plan_to_board.py --apply         runs them: the kit's own commands, one batch of writes per track
    python3 -I scripts/plan_to_board.py --table         the status table, an open row's Status read from its job

Reuse, no new board I/O: tracks with `kit.py trains new`, jobs with `kit.py step new` (adopted, never duplicated; its
rows as numbered items, which the kit reads as the job's pieces), the rest with `board_cli.py batch`. A second --apply
changes nothing. Listed and left alone: an open row in no job, a job § 0.4 gets wrong, an Appendix F name that matches
no post or several, or that names no row; a hidden post's `superseded_by` is its row's job, or the row in the plan.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

ROOT = next((d for d in (os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
             if os.path.isdir(os.path.join(d, "kit", "kitcore"))), "")    # the kit's repo, from scripts/archive/ too
PLAN = os.path.join("docs", "CLEANUP-PLAN.md")
NO_AFTER = "a row of the cleanup plan: its order is the plan's table"
KEEP_WHOLE = "one row of docs/CLEANUP-PLAN.md: the plan already split it"
APPENDIX_F = ("**Built in:**", "**Superseded:**")


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------- reading the plan
def cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def rows(text):
    """The status table's rows: [{id, title, author, verifier, baton, status, done, after}] in the plan's order."""
    i = text.find("### 0.3")
    if i < 0:
        return []
    out = []
    for line in text[i:].splitlines()[1:]:
        if out and not line.startswith("|"):
            break
        if not line.startswith("|") or line.startswith("|---") or line.startswith("| PR |"):
            continue
        c = cells(line)
        if len(c) < 6:
            continue
        after = re.findall(r"\b(?:after|before)\s+([A-Z][A-Za-z0-9.\-]*\d[a-z]?)", c[4])
        out.append({"id": c[0], "title": c[1], "author": c[2], "verifier": c[3], "baton": c[4], "status": c[5],
                    "done": c[5].lower().startswith("done"),
                    "after": [a for a in after if re.search(r"\bafter\s+" + re.escape(a), c[4])]})
    return out


def entries(text):
    """{row id: its entry}: the `#### <id> ...` section, else the bullet that starts `**<id> `, else nothing."""
    out = {}
    heads = list(re.finditer(r"^(#{2,4}) (\S+)(.*)$", text, re.M))
    for k, m in enumerate(heads):
        if m.group(1) != "####":
            continue
        end = heads[k + 1].start() if k + 1 < len(heads) else len(text)
        out.setdefault(m.group(2), text[m.start():end].strip())
    for m in re.finditer(r"^(\s*)- \*\*([A-Z][A-Za-z0-9.\-]*\d[a-z]?) [^\n]*(?:\n\1  [^\n]*)*", text, re.M):
        out.setdefault(m.group(2), m.group(0).strip())
    return out


def tables(text, head):
    """The tables under the heading that starts `head`, each as [cells of a row], header and rule left out."""
    i = text.find(head)
    if i < 0:
        return []
    j = text.find("\n### ", i + 1)
    out, cur = [], None
    for line in text[i:j if j > 0 else len(text)].splitlines():
        if line.startswith("|"):
            if cur is None:
                cur = []
                out.append(cur)
                continue                                         # the header
            if not line.startswith("|---"):
                cur.append(cells(line))
        else:
            cur = None
    return out


def jobs(text):
    """(tracks {id: goal}, jobs [{part, track, title, rows}]) from § 0.4."""
    tb = tables(text, "### 0.4")
    if len(tb) < 2:
        return {}, []
    trk = {c[0]: c[1] for c in tb[0] if len(c) >= 2}
    out = [{"part": c[0], "track": c[1], "title": c[2], "rows": [x.strip(" `") for x in c[3].split(",") if x.strip(" `")]}
           for c in tb[1] if len(c) >= 4]
    return trk, out


def task_text(job, by_row, ent):
    """The job's task: its rows as numbered items (the kit's pieces), then each row's entry, quoted so its own numbered
    lines never become items."""
    items = ["%d. %s: %s" % (n, rid, by_row[rid]["title"]) for n, rid in enumerate(job["rows"], 1)]
    notes = []
    for rid in job["rows"]:
        r = by_row[rid]
        e = ent.get(rid) or r["title"]
        notes.append("> **%s** (author %s, verifier %s, %s)\n%s" % (
            rid, r["author"], r["verifier"], r["status"], "\n".join("> " + ln for ln in e.splitlines())))
    return "Items, one per row of docs/CLEANUP-PLAN.md § 0.3:\n\n%s\n\n%s\n" % ("\n".join(items), "\n>\n".join(notes))


def appendix_f(text):
    """[(post name, the row id it is closed by, or '' when none is named)] from Appendix F's Built in and Superseded tables."""
    i = text.find("## Appendix F")
    if i < 0:
        return []
    out = []
    for head in APPENDIX_F:
        j = text.find(head, i)
        if j < 0:
            continue
        seen_rows = False
        for line in text[j:].splitlines()[1:]:
            if not line.startswith("|"):
                if seen_rows:
                    break
                continue
            seen_rows = True
            if line.startswith("|---") or line.startswith("| Post |"):
                continue
            c = cells(line)
            by = re.search(r"\b(P\d\.\d+[a-z]?|[A-Z]\d+[a-z]?)\b", c[2] if len(c) > 3 else c[-1])   # Built in has a Done-when column (P0.5)
            for name in re.findall(r"`([^`]+)`", c[0]) or [c[0]]:
                out.append((name, by.group(1) if by else ""))
    return out


# ---------------------------------------------------------------- the trunk's commit for a done row
def kitcore(root):
    for base in (os.path.join(root, ".kit"), os.path.join(root, "kit"), os.path.join(ROOT, "kit")):
        if os.path.isdir(os.path.join(base, "kitcore")):
            if base not in sys.path:
                sys.path.insert(0, base)
            break
    from kitcore import common, posts
    return common, posts


# ---------------------------------------------------------------- the board, through the kit's own commands
def said_whole(text, n=300):
    """CA4: the last lines of a tool's words, cut only at a line's start, so a URL in them is never cut in two."""
    out = []
    for ln in reversed(text.splitlines()):
        if out and sum(len(x) + 1 for x in out) + len(ln) > n:
            break
        out.insert(0, ln)
    return "\n".join(out)


class Kit:
    def __init__(self, root):
        self.root = root
        self.kit = os.path.join(root, ".kit", "kit.py")
        self.cli = os.path.join(root, ".kit", "board_cli.py")

    def run(self, script, *a):
        r = subprocess.run([sys.executable, "-I", script] + list(a), capture_output=True, text=True, cwd=self.root,
                           timeout=300)
        return r.returncode, r.stdout, r.stderr

    def posts(self):
        rc, so, se = self.run(self.cli, "list", "posts", "--all")
        if rc:
            raise SystemExit("cannot read the board: %s" % said_whole((se or so).strip()))
        return {d["id"]: d.get("data") or {} for d in json.loads(so).get("docs") or []}


def job_id(posts, track, part, title, slug):
    """The job's post: the one the board has for (track, part), else the id `step new` will give it."""
    for pid, p in posts.items():
        if not pid.startswith("_") and not p.get("removed") and str(p.get("train") or "").lower() == track \
                and str(p.get("part") or "").lower() == part.lower():
            return pid, True
    t = re.sub(r"^\s*%s\b[\s:.-]*" % re.escape(part), "", title or part, flags=re.I) or title or part
    return "%s-%s" % (slug(part, 12), slug(t)), False


def match(posts, name):
    """The live posts Appendix F's name stands for: its id, or ids it starts (`bt2` -> `bt2-...`); a name cut with '…'
    is a prefix."""
    n = name.rstrip("…").rstrip(".").strip()
    if not re.match(r"^[a-z0-9][a-z0-9\-]*$", n):
        return None                                             # prose ("all 22 Red on main posts"): never guessed
    return sorted(pid for pid, p in posts.items() if (pid == n or pid.startswith(n + "-")) and not pid.startswith("_"))


def plan(root, text, posts, slug, plan_rel=PLAN):
    """What --apply would do: {"tracks", "jobs", "updates": {track: [writes]}, "hides", "listed"}. Open rows are items
    of § 0.4's jobs; done rows stay in the plan. Nothing already on the board is planned again."""
    rs = rows(text)
    by_row = {r["id"]: r for r in rs}
    ent = entries(text)
    trk, js = jobs(text)
    res = {"tracks": [], "jobs": [], "updates": {}, "hides": [], "listed": []}
    of_row, seen = {}, set()
    for j in js:
        bad = [x for x in j["rows"] if x not in by_row]
        done = [x for x in j["rows"] if x in by_row and by_row[x]["done"]]
        twice = [x for x in j["rows"] if x in seen]
        seen.update(j["rows"])
        if bad or done or twice or not j["rows"] or j["track"] not in trk:
            res["listed"].append("job %s: left out (%s)" % (j["part"], "; ".join(filter(None, [
                bad and "no such row: " + ", ".join(bad), done and "done rows: " + ", ".join(done),
                twice and "rows in another job too: " + ", ".join(twice),
                j["track"] not in trk and "no track %r in § 0.4" % j["track"], not j["rows"] and "no rows"]))))
            continue
        tid = j["track"].lower()
        if not any(pid == "_train-" + tid for pid in posts) and not any(t["track"] == tid for t in res["tracks"]):
            res["tracks"].append({"track": tid, "goal": trk[j["track"]]})
        pid, have = job_id(posts, tid, j["part"], j["title"], slug)
        for x in j["rows"]:
            of_row[x] = pid
        if not have:
            res["jobs"].append({"track": tid, "part": j["part"], "title": j["title"], "task": task_text(j, by_row, ent),
                                "after": [], "post": pid})
        cur = posts.get(pid) or {}
        want = {"plan": plan_rel, "plan_rows": j["rows"]}
        fields = {k: v for k, v in want.items() if cur.get(k) != v}
        if fields:
            res["updates"].setdefault(tid, []).append({"op": "update", "collection": "posts", "doc_id": pid, "data": fields})
    for r in rs:
        if not r["done"] and r["id"] not in seen:
            res["listed"].append("row %s: open and in no job of § 0.4: not on the board" % r["id"])
    for name, by in appendix_f(text):
        got = match(posts, name)
        to = of_row.get(by) or ("%s %s" % (plan_rel, by) if by in by_row else "")
        if got is None:
            res["listed"].append("Appendix F %r: not one post's id: left alone" % name)
        elif not got:
            res["listed"].append("Appendix F `%s`: no such post on the board" % name)
        elif len(got) > 1:
            res["listed"].append("Appendix F `%s`: several posts (%s): left alone" % (name, ", ".join(got[:5])))
        elif not to:
            res["listed"].append("Appendix F `%s`: closed by %r, which is no row of the plan: left alone" % (name, by))
        elif not posts[got[0]].get("removed"):
            res["hides"].append({"op": "update", "collection": "posts", "doc_id": got[0],
                                 "data": {"removed": True, "superseded_by": to, "removed_at": now()}})
    return res


def show(res):
    for t in res["tracks"]:
        print("kit.py trains new %s --goal %s" % (t["track"], json.dumps(t["goal"])))
    for j in res["jobs"]:
        print("kit.py step new --train %s --part %s --title %s --task-file <%d chars>%s  -> %s" % (
            j["track"], j["part"], json.dumps(j["title"]), len(j["task"]),
            "".join(" --after " + a for a in j["after"]), j["post"]))
    for tid, ws in res["updates"].items():
        print("board_cli.py batch (track %s): %d update(s): %s" % (tid, len(ws), ", ".join(
            "%s %s" % (w["doc_id"], ",".join(sorted(w["data"]))) for w in ws)))
    for h in res["hides"]:
        print("hide %s (superseded_by %s)" % (h["doc_id"], h["data"]["superseded_by"]))
    for x in res["listed"]:
        print("listed, not touched: " + x)
    n = len(res["tracks"]) + len(res["jobs"]) + sum(len(w) for w in res["updates"].values()) + len(res["hides"])
    print("%d change(s)%s" % (n, "" if n else ": the board already holds the plan"))
    return n


def apply(kit, res, replan):
    """Runs the plan: tracks, then jobs; then, planned again on the board as it now is (each job's real id), each
    track's batch and the hides. Returns the errors."""
    errs = []
    for t in res["tracks"]:
        rc, so, se = kit.run(kit.kit, "trains", "new", t["track"], "--goal", t["goal"])
        if rc:
            errs.append("trains new %s: %s" % (t["track"], (so + se).strip()[-300:]))
    for j in res["jobs"]:
        with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as fh:
            fh.write(j["task"])
        try:
            a = ["step", "new", "--train", j["track"], "--part", j["part"], "--title", j["title"], "--task-file", fh.name,
                 "--no-after", NO_AFTER, "--keep-whole", KEEP_WHOLE, "--keep-train", "the plan's own track", "--no-review"]
            for x in j["after"]:
                a += ["--after", x]
            rc, so, se = kit.run(kit.kit, *a)
        finally:
            os.unlink(fh.name)
        if rc:
            errs.append("step new %s: %s" % (j["part"], (so + se).strip()[-300:]))
    if res["tracks"] or res["jobs"]:
        res = replan()
    for tid, ws in res["updates"].items():
        rc, so, se = kit.run(kit.cli, "batch", "--data", json.dumps(ws))
        if rc or '"error"' in so:
            errs.append("batch %s: %s" % (tid, (so + se).strip()[-300:]))
    if res["hides"]:
        rc, so, se = kit.run(kit.cli, "batch", "--data", json.dumps(res["hides"]))
        if rc or '"error"' in so:
            errs.append("hides: %s" % (so + se).strip()[-300:])
    return errs


def table(text, posts):
    """The status table, an open row's Status read from its job on the board (rule 7: the status lives on the job)."""
    by = {}
    for pid, p in posts.items():
        if isinstance(p, dict) and not p.get("removed"):
            for rid in p.get("plan_rows") or []:
                by[rid] = (pid, p)
    lines = ["| PR | Title | Author | Verifier | Baton? | Status |", "|---|---|---|---|---|---|"]
    for r in rows(text):
        st = r["status"]
        if r["id"] in by:
            pid, p = by[r["id"]]
            piece = next((x for x in p.get("subtasks") or [] if isinstance(x, dict)
                          and str(x.get("title") or "").startswith(r["id"] + ":")), {})
            st = "done (%s)" % str(p.get("landed"))[:9] if p.get("column") == "done" and p.get("landed") else \
                "%s, item of %s (%s)" % (piece.get("status") or "open", pid, p.get("status") or "planned")
        elif not r["done"]:
            st += " (not on the board)"
        lines.append("| %s | %s | %s | %s | %s | %s |" % (r["id"], r["title"], r["author"], r["verifier"], r["baton"], st))
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    m = ap.add_mutually_exclusive_group()
    m.add_argument("--dry-run", action="store_true", help="print every call and every hide (the default)")
    m.add_argument("--apply", action="store_true", help="run them on the board")
    m.add_argument("--table", action="store_true", help="the status table from the board")
    ap.add_argument("--root", default=os.getcwd(), help="the project (default: here)")
    ap.add_argument("--plan", default=PLAN, help="the plan, relative to the root")
    a = ap.parse_args(argv)
    root = os.path.abspath(a.root)
    with open(os.path.join(root, a.plan), encoding="utf-8") as fh:
        text = fh.read()
    kit = Kit(root)
    try:
        posts = kit.posts()
    except SystemExit as e:
        if a.table or a.apply:
            raise
        posts = None                                  # CA1: a dry run lists the plan's rows with no board to compare
        print("board: not compared: no board copy here (%s)" % e)
    if a.table:
        print(table(text, posts))
        return 0
    _, pm = kitcore(root)
    res = plan(root, text, posts or {}, pm._slug, a.plan)
    if posts is None:
        res["hides"] = []
        res["listed"] = [x for x in res["listed"] if not x.startswith("Appendix F")] + [
            "Appendix F: not compared: no board copy"]
    n = show(res)
    if not a.apply or not n:
        return 0
    errs = apply(kit, res, lambda: plan(root, text, kit.posts(), pm._slug, a.plan))
    for e in errs:
        print("ERROR " + e)
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
