#!/usr/bin/env python3
"""The cleanup plan onto the board (T1 part 2, the owner, 2026-12-10): every row of docs/CLEANUP-PLAN.md's status table
(§ 0.3) becomes a job on a track, and the board posts Appendix F closes are hidden (`removed: true`, kept in git).

    python3 -I scripts/plan_to_board.py [--dry-run]     every call and every hide it would make (the default)
    python3 -I scripts/plan_to_board.py --apply         runs them: the kit's own commands, one batch of writes per track
    python3 -I scripts/plan_to_board.py --table         the status table, its Status column read from the board

Reuse, no new board I/O: tracks with `kit.py trains new`, jobs with `kit.py step new` (adopted, never duplicated), the
rest with `board_cli.py batch`. A second --apply changes nothing.
  - Tracks: one per phase or letter group (P0-P5, V, N, A, ...); past TRAIN_MAX_STEPS rows, `<group>-1`, `<group>-2`.
  - A done row: its job in Done, `complete: landed at <commit>` where the commit that marked it done in the plan is
    found on the trunk; else in Done with its plan status (listed).
  - An open row stays planned; its verifier goes into the job's body.
  - Appendix F's "Built in" and "Superseded" posts: hidden with `superseded_by` the job of the row named first. A name
    that matches no post, or several, or a row with no job, is listed and left alone.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLAN = os.path.join("docs", "CLEANUP-PLAN.md")
TRAIN_MAX_STEPS = 12          # kitcore/steps.py TRAIN_MAX_STEPS: a track past it is several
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


def group(rid):
    """P3.1a -> P3; V1b-2 -> V; A1f -> A."""
    m = re.match(r"P(\d)", rid)
    return "P" + m.group(1) if m else re.match(r"[A-Z]+", rid).group(0) if re.match(r"[A-Z]", rid) else "other"


def goals(text):
    """{group: its phase's goal line} from `### Phase <X>: <goal>`."""
    return {("P" + m.group(1) if m.group(1).isdigit() else m.group(1)): m.group(2).strip()
            for m in re.finditer(r"^### Phase (\w+): (.+)$", text, re.M)}


def tracks(rs, text):
    """[(track id, goal, [rows])]: one per group in the plan's order, split past TRAIN_MAX_STEPS."""
    order, by = [], {}
    for r in rs:
        g = group(r["id"])
        if g not in by:
            order.append(g)
            by[g] = []
        by[g].append(r)
    gl = goals(text)
    out = []
    for g in order:
        chunks = [by[g][i:i + TRAIN_MAX_STEPS] for i in range(0, len(by[g]), TRAIN_MAX_STEPS)]
        goal = gl.get(g) or "the cleanup plan's %s rows are done (docs/CLEANUP-PLAN.md § 0.3)" % g
        for n, ch in enumerate(chunks, 1):
            tid = g.lower() if len(chunks) == 1 else "%s-%d" % (g.lower(), n)
            out.append((tid, goal if len(chunks) == 1 else "%s (%d of %d)" % (goal, n, len(chunks)), ch))
    return out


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
            by = re.search(r"\b(P\d\.\d+[a-z]?|[A-Z]\d+[a-z]?)\b", c[-1])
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


def landed(root, rid, plan_rel=PLAN):
    """(commit, its date) where the plan first marked this row done on the trunk, or ('', '')."""
    common, _ = kitcore(root)
    trunk = "main"
    try:
        trunk = str((common.config(root).get("kit") or {}).get("main_branch") or "main")
    except Exception:  # noqa: BLE001
        pass
    for ref in ("origin/" + trunk, trunk, "HEAD"):
        if common.git("rev-parse", "-q", "--verify", ref + "^{commit}", cwd=root).returncode == 0:
            break
    else:
        return "", ""
    pat = r"^\| %s \|.*\| done" % re.escape(rid).replace("\\-", "-")
    r = common.git("log", "--reverse", "--format=%H %cI", "--extended-regexp", "-G", pat, ref, "--", plan_rel, cwd=root)
    first = (r.stdout or "").split("\n", 1)[0].split()
    if r.returncode or len(first) < 2:
        return "", ""
    return first[0], datetime.fromisoformat(first[1]).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------- the board, through the kit's own commands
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
            raise SystemExit("cannot read the board: %s" % (se or so).strip()[-300:])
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
    """What --apply would do: {"tracks": [...], "jobs": [...], "updates": {track: [writes]}, "hides": [...],
    "listed": [why]}. Nothing already on the board is planned again."""
    rs = rows(text)
    ent = entries(text)
    res = {"tracks": [], "jobs": [], "updates": {}, "hides": [], "listed": []}
    jobs = {}
    for tid, goal, chunk in tracks(rs, text):
        if not any(pid == "_train-" + tid for pid in posts):
            res["tracks"].append({"track": tid, "goal": goal})
        for r in chunk:
            pid, have = job_id(posts, tid, r["id"], r["title"], slug)
            jobs[r["id"]] = pid
            task = ent.get(r["id"]) or r["title"]
            if not r["done"]:
                task += "\n\nVerifier: %s" % r["verifier"]
            if not have:
                res["jobs"].append({"track": tid, "part": r["id"], "title": r["title"], "task": task, "after": r["after"],
                                    "post": pid})
            cur = posts.get(pid) or {}
            want = {"plan": plan_rel, "plan_row": r["id"], "author": r["author"], "verifier": r["verifier"]}
            if r["done"]:
                sha, at = landed(root, r["id"], plan_rel)
                want.update(column="done", done_at=cur.get("done_at") or at or now())
                if sha:
                    want.update(status="complete: landed at %s" % sha[:9], landed=sha)
                else:
                    want["plan_status"] = r["status"]
                    res["listed"].append("%s: done in the plan, no trunk commit marks it done: in Done, status kept" % r["id"])
            fields = {k: v for k, v in want.items() if cur.get(k) != v and not (k == "done_at" and cur.get(k))}
            if fields:
                res["updates"].setdefault(tid, []).append({"op": "update", "collection": "posts", "doc_id": pid, "data": fields})
    for name, by in appendix_f(text):
        got = match(posts, name)
        if got is None:
            res["listed"].append("Appendix F %r: not one post's id: left alone" % name)
        elif not got:
            res["listed"].append("Appendix F `%s`: no such post on the board" % name)
        elif len(got) > 1:
            res["listed"].append("Appendix F `%s`: several posts (%s): left alone" % (name, ", ".join(got[:5])))
        elif not jobs.get(by):
            res["listed"].append("Appendix F `%s`: closed by %r, which is no row of the plan: left alone" % (name, by))
        elif not posts[got[0]].get("removed"):
            res["hides"].append({"op": "update", "collection": "posts", "doc_id": got[0],
                                 "data": {"removed": True, "superseded_by": jobs[by], "removed_at": now()}})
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
    """The status table with its Status column from the board (rule 7: the status lives on the job)."""
    by = {p.get("plan_row"): p for pid, p in posts.items() if isinstance(p, dict) and p.get("plan_row") and not p.get("removed")}
    lines = ["| PR | Title | Author | Verifier | Baton? | Status |", "|---|---|---|---|---|---|"]
    for r in rows(text):
        p = by.get(r["id"])
        st = r["status"] + " (not on the board)" if p is None else (
            "done" + ((" (%s)" % str(p["landed"])[:9]) if p.get("landed") else "") if p.get("column") == "done"
            else str(p.get("status") or "planned"))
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
    posts = kit.posts()
    if a.table:
        print(table(text, posts))
        return 0
    _, pm = kitcore(root)
    res = plan(root, text, posts, pm._slug, a.plan)
    n = show(res)
    if not a.apply or not n:
        return 0
    errs = apply(kit, res, lambda: plan(root, text, kit.posts(), pm._slug, a.plan))
    for e in errs:
        print("ERROR " + e)
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main())
