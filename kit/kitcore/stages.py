"""kitcore.stages: `kit.py stage`, a session's stage and substep ticks on its post (V1a, RS1), and done's reading of them.

RS1 (the owner, 2026-12-10/11: "how come in a tasklist, the survey substeps (intent, etc.) isn't shown?" and "what about
for an orchestrator, a clerk, and the reviewer?"): every role's stages (resume.ROLE_STAGES) carry their fixed substeps
(resume.ROLE_SUBSTEPS) as tasks; the task hook (hooks/task_sync.py) turns each start and tick into `kit.py stage`, which
keeps them on the post as `stage_log` ({"<stage>": {start, done}, "<stage>/<substep>": {done}}), so `done` can name one
skipped or ticked out of order. Two refusals live here:
  - IG2: a part's Build does not start while its form's intent has no filled case (IG1's refusal, lost in stage_gate;
    orchestrator 14 measured both parts of 2026-12-11 writing their intent after their code).
  - RS1 item 4: the audit read is ticked only by the session's own task (the hook sets KIT_STAGE_BY=task); a shell
    typing `kit.py stage ... --substep "audit read"` is refused (a scripted audit fill switched off every review).
"""
import os
import re

from kitcore import common as _common
from kitcore import resume as _resume

BY_TASK = "task"          # KIT_STAGE_BY's value when the task hook calls (hooks/task_sync.py)


def stage_names():
    """Every role's stage names, lower case, in order (the `kit.py stage` choices)."""
    out = []
    for st in _resume.ROLE_STAGES.values():
        out += [s.lower() for s in st if s.lower() not in out]
    return out


def _form_intent(pid, root):
    """The intent of the part's form file (.kit/run/form/<post>.md), parsed; None without a form."""
    from kitcore import form as _form
    path = os.path.join(root, ".kit", "run", "form", pid + ".md")
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return None
    m = re.search(r"(?ms)^## intent[ \t]*\n(.*?)(?=^## \w+[ \t]*$|\Z)", text)
    return _form.parse_intent(m.group(1) if m else "")


def _filled(s):
    return bool(str(s or "").strip()) and "<fill" not in str(s)


def build_refusal(pid, p, root):
    """IG2: why a part's Build may not start yet, or "". His goal and at least INTENT_MIN_CASES filled cases, from the
    form file (the post's intent when there is no form yet: a continued part's)."""
    from kitcore import form as _form
    it = _form_intent(pid, root)
    if it is None:
        it = p.get("intent") if isinstance(p.get("intent"), dict) else {}
    cases = [c for c in (it.get("cases") or []) if isinstance(c, dict) and _filled(c.get("text"))]
    need = _form.INTENT_MIN_CASES
    miss = []
    if not _filled(it.get("goal")):
        miss.append("his goal in his words (`goal:`)")
    if len(cases) < need:
        miss.append("%d filled case(s) of the %d needed (`- I1: ...`)" % (len(cases), need))
    if not miss:
        return ""
    return ("Build refused (IG2): the survey has no intent yet: %s, under `## intent` in .kit/run/form/%s.md. Write it "
            "first, then start Build again." % ("; ".join(miss), pid))


def record(pid, name, substep="", done=False, root=None, by=None, read=None, write=None):
    """`kit.py stage <post> <name> [--substep S] [--done]`: (exit code, JSON-able result). `read(pid)` and
    `write(pid, fields)` default to the board."""
    if root is None:
        from kitcore.landing import K
        root = K("ROOT")
    if read is None:
        from kitcore import posts as _posts
        read = lambda x: _posts._get_post(x) or {}  # noqa: E731
    if write is None:
        from kitcore import steps as _steps
        write = lambda x, f: _steps._board_write("update", "posts", x, f)  # noqa: E731
    by = os.environ.get("KIT_STAGE_BY", "") if by is None else by
    name = str(name or "").strip().lower()
    sub = str(substep or "").strip()
    if name not in stage_names():
        return 1, {"error": "no stage %r (stages: %s)" % (name, ", ".join(stage_names()))}
    if sub:
        if not _resume.substep_known(name, sub):
            known = {s: x for r in _resume.ROLE_SUBSTEPS.values() for s, x in r.items() if s.lower() == name}
            return 1, {"error": "no substep %r under %s (its substeps: %s)" % (
                sub, name, "; ".join(", ".join(x) for x in known.values()) or "none")}
        if sub.lower() in _resume.NO_SCRIPT_SUBSTEPS and by != BY_TASK:
            return 1, {"error": "refused: %r is ticked only by your own task (TaskUpdate it completed), never from a shell "
                       "or a script (RS1: a scripted audit fill switched off every automatic review)" % sub}
    p = read(pid) or {}
    if not p:
        return 1, {"error": "no post %s on the board" % pid}
    if not sub and not done and name == "build" and str(pid).lower()[:3] != "cr-":
        why = build_refusal(pid, p, root)
        if why:
            return 1, {"error": why, "refused": "build"}
    at = _common.now_z()
    log = dict(p.get("stage_log") or {}) if isinstance(p.get("stage_log"), dict) else {}
    key = "%s/%s" % (name, sub.lower()) if sub else name
    row = dict(log.get(key) or {})
    row["done" if done else "start"] = at
    log[key] = row
    fields = {"stage_log": log}
    if not sub:
        fields.update({"stage": name + (" done" if done else ""), "stage_at": at})
    if not write(pid, fields):
        return 1, {"error": "the board did not take it"}
    return 0, {"post": pid, "stage": fields.get("stage") or p.get("stage"), "substep": sub or None, "done": done}


def order_errors(p, role="part", upto=("Brief", "Survey")):
    """RS1: done's reading of the post's stage_log: each substep of the stages in `upto` ticked, and before the next
    stage started. [] when the post has no stage set at all (a session that made no stage task: said elsewhere)."""
    log = p.get("stage_log") if isinstance(p.get("stage_log"), dict) else {}
    if not log and not p.get("stage"):
        return []
    stages = list(_resume.ROLE_STAGES.get(role) or ())
    subs = _resume.substeps(role)
    err = []
    for s in upto:
        if s not in stages or not (log.get(s.lower()) or {}).get("start"):
            continue                    # a stage whose start the kit never recorded (begun before RS1): not judged
        nxt = next((x for x in stages[stages.index(s) + 1:] if (log.get(x.lower()) or {}).get("start")), None)
        nxt_at = (log.get(nxt.lower()) or {}).get("start") if nxt else None
        for x in subs.get(s, ()):
            got = (log.get("%s/%s" % (s.lower(), x.lower())) or {}).get("done")
            if not got:
                err.append("stages: %s's substep %r was skipped: never ticked (TaskUpdate its task completed)" % (s, x))
            elif nxt_at and str(got) > str(nxt_at):
                err.append("stages: %s's substep %r was ticked out of order: at %s, after %s started (%s)" % (
                    s, x, got, nxt, nxt_at))
    return err
