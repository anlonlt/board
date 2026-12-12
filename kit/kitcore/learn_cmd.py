"""kitcore.learn_cmd (LR2): `kit.py learn flags|orphans|run|report|flag|close|probes`: the learner's I/O around
kitcore.learner (the board read, the redo counts, the step's timeline and transcript, the fix written)."""
import glob
import json
import os
import tempfile

from kitcore import common as _common
from kitcore import learner as _learner
from kitcore.landing import K


def _md():
    from kitcore import artifact as _artifact
    return _artifact._resolve_memory_dir()


def _board(db=None):
    from kitcore import steps as _steps
    return _steps._all_posts(db) or {}, _steps._all_comments(db) or {}


def redo_rows(since=_learner.SINCE):
    """The redo log's causes (kitcore.redo counts them; the learner never counts again). A broken log is said."""
    from datetime import datetime, timezone
    from kitcore import redo as _redo
    try:
        t = datetime.strptime(since, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
        return _redo.redo_causes(K("ROOT"), since=t)
    except Exception as e:  # noqa: BLE001 - said (R8), the other flags still run
        print("learn: the redo log was not read: %s" % e)
        return []


def stages():
    from kitcore import resume as _resume
    subs = _resume.ROLE_SUBSTEPS.get("part") or {}
    return {s: tuple(subs.get(s) or ()) for s in _resume.ROLE_STAGES["part"]}


def _sessions(p):
    vals = [str(p.get(k) or "").strip() for k in ("session_id", "working_by", "runner", "review_session")]
    return [v for v in dict.fromkeys(vals) if len(v) >= 8 and " " not in v]


def transcript_for(posts):
    def find(flag):
        p = posts.get(flag["post"]) or {}
        out = []
        for sid in _sessions(p):
            hits = glob.glob(os.path.join(os.path.expanduser("~"), ".claude", "projects", "*", "%s.jsonl" % sid))
            out.append("- session %s: %s" % (sid, hits[0] if hits else "not on this machine: list_events "
                                              "(claude-code-remote) with this session_id, kinds [\"user\", \"assistant\"]"))
        return "\n".join(out)
    return find


def timeline_for(posts):
    """The step's own commits (its part code or post id in the subject), oldest first: when its code and its intent came."""
    import re

    def log(flag):
        p = posts.get(flag["post"]) or {}
        part = str(p.get("part") or "").strip()
        refs = [r for r in ("origin/%s" % str(p.get("branch") or p.get("work_branch") or part.lower()).strip(), "origin/main")
                if r != "origin/"]
        r = _common.git("log", "--reverse", "--format=%cI %h %s", "-n", "400",
                        "--since=%s" % (p.get("created_at") or "2000-01-01"), *refs)
        if r.returncode:
            return ["the commits were not read: %s" % (r.stderr or "").strip()[:200]]
        mine = re.compile(r"\b(%s)\b" % "|".join(re.escape(x) for x in (part, flag["post"]) if x), re.I)
        rows = [ln for ln in dict.fromkeys(r.stdout.splitlines()) if mine.search(ln.split(" ", 2)[-1])]
        return ["- %s" % ln for ln in rows[-40:]]
    return log


def _writers(db):
    from kitcore import guide as _guide
    from kitcore import steps as _steps
    from kitcore import grouping as _grouping
    from kitcore import step_new as _step_new
    md = _md()
    return dict(
        add_item=lambda post, title: _guide.subtask(post, title, "open", db_path=db),
        new_step=lambda train, part, title, task, sources: _step_new.step_new(train, part, title, task=task,
                                                                               sources=sources, db_path=db),
        write_comment=lambda cid, data: _steps._board_write("set", "comments", cid, data),
        propose=lambda changes: _grouping.propose(md, changes, model="kit-learner"))


def main(a):
    md = _md()
    if a.action == "flag":
        res = _learner.file_flag(md, a.target, a.why, kind=a.kind)
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res.get("ok") else 1
    if a.action == "close":
        res = _learner.close(md, a.target, a.why)
        print(json.dumps(res, ensure_ascii=False))
        return 0 if res.get("ok") else 1
    if a.action == "probes":
        print(json.dumps(_learner.probes(md), ensure_ascii=False, indent=1))
        return 0
    posts, comments = _board(a.db)
    if a.action == "orphans":
        print("\n".join(_learner.orphan_lines(md, posts)) or "learn: no orphan")
        return 0
    redo = redo_rows()
    if a.action == "flags":
        fl = _learner.flags(md, posts, comments, redo=redo)
        print("\n".join("- %s (%s): %s" % (f["id"], f["kind"], f["why"][:160]) for f in fl) or "learn: nothing flagged")
        return 0 if fl else 3
    if a.action == "run":
        lines, rc = _learner.run_lines(md, posts, comments, a.out or tempfile.mkdtemp(prefix="kit-learn-"), redo=redo,
                                       stages=stages(), transcript_for=transcript_for(posts),
                                       timeline_for=timeline_for(posts))
        print("\n".join(lines))
        return rc
    if a.action == "report":
        try:
            with open(a.learn_file, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError) as e:
            print(json.dumps({"ok": False, "error": "--file %r: %s" % (a.learn_file, e)}))
            return 1
        res = _learner.apply_report(md, data, posts, comments, model=a.model, redo=redo, **_writers(a.db))
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 0 if res.get("ok") else 1
    return 1
