#!/usr/bin/env python3
"""P2.5: the task list mirrored onto the board, nothing more (was kit_task_train.py). Claude Code PostToolUse
(TaskCreate | TaskUpdate), agy PostToolUse (update_steps), UserPromptSubmit. Never blocks the tool.

The orchestrator's task list IS the train, a thin adapter over `kit.py step` (the commands an agy orchestrator runs by
hand):

  TaskCreate with metadata {train, part}  -> `kit.py step new`: the step's post (an existing one for that train + part
                                             is adopted, never duplicated) and its generated prompt
                                             docs/prompts/<post id>.md; the hook answers with the launch command
  TaskUpdate in_progress                  -> `kit.py step start` when the device has a free session slot
                                             (`kit.py capacity --gate`, CL15); else the step stays planned
  TaskUpdate deleted                      -> `kit.py step drop` (only while no part started it)
  TaskUpdate completed                    -> nothing on the board: the orchestrator completes and lands the step
                                             itself (`kit.py step complete <post>`); the hook only says so (P2.5: no
                                             land hidden in a background process, no TaskCompleted guard)
  UserPromptSubmit                        -> the open steps that have no task here, named (at most twice a session)

Metadata keys: train, part (required for a step), board (an attached board's id: the step goes on its train, CL25),
parent, sources (the owner's or a review's comment ids the step answers), model, review (false: no review; true or
"milestone": a milestone step, its own review at completion). A task without train and part stays the orchestrator's
own. Other sessions (the clerk, reviews) are ignored: KIT_ROLE, else the transcript's first prompt.

A part (KIT_POST, else a first prompt that names its post, else its branch): each task is one piece of its step, a line
on its post (`kit.py sub`), so the owner sees "3 of 5" and a session that replaces it goes on from there; agy's
update_steps checklist the same way. Nothing is said back.

The record (task id -> post) is .kit/run/tasks/<key>.json, key CLAUDE_CODE_TASK_LIST_ID when set (a shared task list
spans sessions), else the session id; one lock per key keeps parallel calls in order.
"""
import fcntl
import json
import os
import re
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from sessions import config, project_dir  # noqa: E402
from sessions import inspect_claude_transcript, role_marks, role_stale, session_role  # noqa: E402


# signal: the call's own exit decides; the timeout only stops a call that hangs
def kit(root, args, raw=False, timeout=15, env=None):   # P2.5: under the hook's 20 s
    """`kit.py step <args>` as JSON; raw=True runs `kit.py <args>` and returns (exit code, output), or None. `env`: extra
    variables for the call (RS1: KIT_STAGE_BY=task, the one caller that may tick the audit read)."""
    path = os.path.join(root, ".kit", "kit.py")
    if not os.path.isfile(path):
        return None if raw else {"error": "no .kit/kit.py"}
    if raw:
        try:
            r = subprocess.run([sys.executable, "-I", path] + args, capture_output=True, text=True, timeout=timeout, cwd=root,
                               env=dict(os.environ, **env) if env else None)
            return r.returncode, (r.stdout + r.stderr).strip()
        except (OSError, subprocess.SubprocessError):
            return None
    try:
        r = subprocess.run([sys.executable, "-I", path, "step"] + args, capture_output=True, text=True, timeout=timeout, cwd=root)
        return json.loads(r.stdout.strip().splitlines()[-1]) if r.stdout.strip() else {"error": r.stderr.strip()[-200:]}
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        return {"error": str(e)}


def artifact_board(cfg):
    """CL30: the board is an Artifact when board_url is one, or kit.artifact_url / kit.artifact.url names one (the kit
    repo's board, attached to Harmonize's: board_url stays the local copy). The push reminder used to read board_url only."""
    k = (cfg or {}).get("kit") or {}
    a = k.get("artifact") if isinstance(k.get("artifact"), dict) else {}
    return any("claude.ai/" in str(u or "") for u in (cfg.get("board_url"), k.get("artifact_url"), a.get("url")))


def on_web():
    """CL51: the Artifact is the Claude Code web session's; on a computer no hook asks for an `artifact post`."""
    return str(os.environ.get("CLAUDE_CODE_REMOTE") or "").lower() in ("1", "true", "yes")


def on_create(root, st, ti, tr):
    task = (tr or {}).get("task") if isinstance(tr, dict) else None
    tid = str((task or {}).get("id") or "")
    meta = ti.get("metadata") if isinstance(ti.get("metadata"), dict) else {}
    train, part = str(meta.get("train") or "").strip(), str(meta.get("part") or "").strip()
    if not tid or not train or not part:
        return None
    args = ["new", "--train", train, "--part", part, "--title", str(ti.get("subject") or part),
            "--task", str(ti.get("description") or "")]
    if meta.get("parent"):
        args += ["--parent", str(meta["parent"])]
    for src in meta.get("sources") or []:
        args += ["--source", str(src)]
    if meta.get("model"):
        args += ["--model", str(meta["model"])]
    if meta.get("review") is False:
        args.append("--no-review")
    elif meta.get("review") is True or str(meta.get("review") or "").lower() == "milestone":
        args.append("--milestone")                 # SW1: a milestone step gets its own review under kit.review.auto milestone
    if meta.get("board"):                      # CL25: an attached board's train (repos/<id>/ in the Artifact)
        args += ["--board", str(meta["board"])]
    res = kit(root, args)
    if res.get("error"):
        hint = ""
        cfg = {}
        try:
            cfg = json.load(open(os.path.join(root, ".kit", "config.json"), encoding="utf-8"))
        except (OSError, ValueError):
            pass
        if artifact_board(cfg) and on_web():
            hint = (" The board is an Artifact: start its local copy first (`python3 -I .kit/web_takeover.py`, then the "
                    "read `kit.py resume` prints), then TaskUpdate this task or create it again.")
        return "Task %s (train %s step %s): %s; it is only in your task list.%s" % (tid, train, part, res["error"], hint)
    st["tasks"][tid] = res["post"]
    if res.get("adopted"):
        return "Task %s is train %s step %s: its post %s already exists (adopted; nothing new written).%s" % (
            tid, train, part, res["post"],
            (" Its prompt: %s; launch: %s" % (res["prompt"], res["launch"])) if res.get("prompt") else "")
    if not res.get("prompt"):
        return "Task %s is train %s step %s: post %s created (planned); no prompt template (.kit/claude-cli/part.md)." % (
            tid, train, part, res["post"])
    sent = (" It is on the attached board %s: first %s." % (res["board"], res["next"])) if res.get("artifact_write") else ""
    n = res.get("pieces") or 0
    sent = (" Its %d numbered lines are its pieces: he sees them, and the part cannot end while one is open." % n if n else "") + sent
    return ("Task %s is train %s step %s: post %s created (planned), its task written once, on the post%s. Its prompt %s is "
            "generated from the post at launch and committed (CL54): to change the task, edit the post only. "
            "To launch: TaskUpdate %s in_progress, then: %s") % (
        tid, train, part, res["post"], sent, res["prompt"], tid, res["launch"])


# signal: a hint names at most this many steps or pieces, then counts the rest: the hint is read whole in one turn
NAMED = 12


def on_prompt(root, st):
    if st.get("asked", 0) >= 2:
        return None
    res = kit(root, ["open"])
    have = set(st["tasks"].values())
    miss = [x for x in res.get("steps") or [] if x["post"] not in have]
    if not miss:
        return None
    st["asked"] = st.get("asked", 0) + 1
    return ("%d open step%s of the trains %s no task in your list: %s. One TaskCreate each, subject \"<PART> <title>\", metadata "
            "{train, part%s}: the existing post is adopted. Without it, its completion, review and status never reach the board." % (
                len(miss), "" if len(miss) == 1 else "s", "has" if len(miss) == 1 else "have",
                "; ".join("%s (%s%s%s)" % (x["part"], x["train"], (", board " + x["board"]) if x["board"] else "",
                                           ", review due" if x["state"] == "review due" else "") for x in miss[:NAMED])
                + (" and %d more" % (len(miss) - NAMED) if len(miss) > NAMED else ""), ", board" if any(x["board"] for x in miss) else ""))


def _role_stages():
    """RS1: every role's stage names, lower case (kitcore/resume.ROLE_STAGES), else the part's five."""
    try:
        from sessions import kitcore as _kc
        r = _kc("", "resume")
        if r is not None:
            out = []
            for st in r.ROLE_STAGES.values():
                out += [x.lower() for x in st if x.lower() not in out]
            return tuple(out)
    except Exception:
        pass
    return ("brief", "survey", "build", "check", "land")


STAGES = _role_stages()      # V1a: a part's, kitcore/resume.ROLE_STAGES["part"]; RS1: every role's, lower case
SUBSTEP_TITLE = re.compile(r"^\s*([^:]+?)\s*:\s*(.+?)\s*$")      # agy (no metadata): "Survey: intent"


def stage_of(ti, by_title=False):
    """V1a: the stage a task is, or "": Claude Code marks it (`metadata: {"stage": ...}`); agy's update_steps has no
    metadata, so there (`by_title`) a step whose title is a stage's name is one. A Claude Code task titled "Check" with no
    mark stays a piece. RS1: a substep task ("stage" and "substep") is its stage's too: see substep_of."""
    meta = ti.get("metadata") if isinstance(ti.get("metadata"), dict) else {}
    title = str(ti.get("title") or "") if by_title else ""
    m = SUBSTEP_TITLE.match(title) if title else None
    if m and m.group(1).strip().lower() in STAGES:
        title = m.group(1)
    name = str(meta.get("stage") or title or "").strip().lower()
    return name if name in STAGES else ""


def substep_of(ti, by_title=False):
    """RS1: the substep a task is (`metadata: {"stage": ..., "substep": ...}`; agy: a title "<Stage>: <substep>"), or ""."""
    meta = ti.get("metadata") if isinstance(ti.get("metadata"), dict) else {}
    if meta.get("substep") and stage_of(ti):
        return str(meta["substep"]).strip()
    m = SUBSTEP_TITLE.match(str(ti.get("title") or "")) if by_title else None
    return m.group(2).strip() if m and m.group(1).strip().lower() in STAGES else ""


def stage_call(root, post, stage, substep="", done=False):
    """RS1: `kit.py stage` from the task hook (KIT_STAGE_BY=task); the refusal or failure as a line to say back, or None
    (R8: a stage that did not reach the post is said, never a quiet success)."""
    args = ["stage", post, stage] + (["--substep", substep] if substep else []) + (["--done"] if done else [])
    res = kit(root, args, raw=True, env={"KIT_STAGE_BY": "task"})
    if res is None:
        return "Stage %s%s did not reach post %s: `kit.py stage` could not run." % (stage, (" / " + substep) if substep else "", post)
    rc, out = res
    if not rc:
        return None
    try:
        why = json.loads(out.strip().splitlines()[-1]).get("error") or out
    except (ValueError, IndexError, AttributeError):
        why = out
    return "Stage %s%s not on post %s: %s" % (stage, (" / " + substep) if substep else "", post, str(why)[-600:])


def substep_event(root, st, post, stage, sub, event):
    """ST2: a substep task's create, start or tick, as `kit.py stage` calls (the refusals said back, joined, or None).
    The session's first substep created starts its stage (nothing else would: a stage with substeps has no task now);
    a substep going in progress starts its stage when it is not the one on (`st["stage_on"]`); a tick records the
    substep and, once every substep of that stage this session created is ticked, ends the stage."""
    stage, sub = str(stage or "").strip().lower(), str(sub or "").strip()
    made = st.setdefault("stage_subs", {})
    ticked = st.setdefault("stage_ticked", {})
    said = []

    def start():
        if st.get("stage_on") != stage:
            st["stage_on"] = stage
            said.append(stage_call(root, post, stage))

    if event == "create":
        if sub.lower() not in [x.lower() for x in made.setdefault(stage, [])]:
            made[stage].append(sub)
        if not st.get("stage_on"):
            start()
    elif event == "doing":
        start()
    elif event == "done":
        start()
        said.append(stage_call(root, post, stage, sub, done=True))
        got = ticked.setdefault(stage, [])
        if sub.lower() not in [x.lower() for x in got]:
            got.append(sub)
        if made.get(stage) and {x.lower() for x in made[stage]} <= {x.lower() for x in got}:
            said.append(stage_call(root, post, stage, done=True))
    return " ".join(x for x in said if x) or None


def seed_hint(root, st, pid, read=None):
    """W3/LQ1: a part whose task list holds nothing yet is given its post's open pieces at its first prompt, once, so its
    list starts from the post (LQ1's list was empty after a restart, and its post missed what it did). No hook can create
    a task, so the pieces come back as the TaskCreate calls to make. RS1 (LI1): after that, a piece added to the post
    later (an orchestrator's item) is named at the next prompt, once, with a survey task to make before its build (r1j's
    late items never reached its task list). None when there is nothing to say."""
    if st.get("tasks"):
        return None
    if read is None:
        def read():
            cli = os.path.join(root, ".kit", "board_cli.py")
            r = subprocess.run([sys.executable, "-I", cli, "get", "posts", pid], capture_output=True, text=True, timeout=10, cwd=root)
            d = json.loads(r.stdout or "{}")
            return d.get("data", d)
    first = not st.get("seeded")
    st["seeded"] = True
    try:
        post = read() or {}
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    rows = [x for x in (post.get("subtasks") or []) if isinstance(x, dict) and x.get("title")
            and x.get("status") not in ("done", "dropped")]
    seen = set(st.get("pieces_seen") or []) | set((st.get("subs") or {}).values())
    late = [x for x in rows if x["title"] not in seen]
    baseline = not first and "pieces_seen" not in st     # seeded before LI1 kept a baseline: this read is the baseline
    st["pieces_seen"] = sorted(seen | {x["title"] for x in (post.get("subtasks") or []) if isinstance(x, dict) and x.get("title")})
    if baseline:
        return None
    if not first:
        if not late:
            return None
        return ("Late items: your post %s has %d new piece%s since your task list was made: %s. For each: one TaskCreate "
                "\"Survey: <its title>\" with metadata {\"survey_of\": \"<its title>\"} (read its source, add its intent "
                "case, its audit query), then one TaskCreate with its whole title as the subject, TaskUpdate addBlockedBy the "
                "survey task: its build waits on its survey (RS1, LI1)." % (
                    pid, len(late), "s"[len(late) == 1:],
                    "; ".join("%s (%s)" % (x["title"], x.get("status") or "open") for x in late[:NAMED])
                    + (" and %d more" % (len(late) - NAMED) if len(late) > NAMED else "")))
    stages = ("First, one TaskCreate per substep, in order, each its own task (resume's \"Your stages\" lists them: "
              "\"Brief: start\" ... \"Land: Done message\", metadata {\"stage\", \"substep\"}; Build, which has none, is one "
              "task): a stage is their group label, never a task of its own, and never a piece (V1a, RS1, ST2). ")
    if not rows:
        return None                                  # resume's "Your stages" says the stages; nothing to add here
    return stages + ("Then your pieces: your task list is your post %s: %d of its pieces are open and none is in your list yet: %s. One TaskCreate each, "
            "its whole title as the subject (a planned one stays pending): each then reaches the post as you work." % (
                pid, len(rows), "; ".join("%s (%s)" % (x["title"], x.get("status") or "open") for x in rows[:NAMED])
                + (" and %d more" % (len(rows) - NAMED) if len(rows) > NAMED else "")))


def on_update(root, st, ti):
    pid = st["tasks"].get(str(ti.get("taskId") or ""))
    if not pid:
        return None
    status = str(ti.get("status") or "")
    if status == "in_progress":
        cap = kit(root, ["capacity", "--gate"], raw=True)
        if cap is not None and cap[0] == 1:
            return ("Post %s stays planned: %s. Do not launch it now (the guard refuses it); TaskUpdate it in_progress "
                    "again when a part ends." % (pid, cap[1].replace("NO FREE SLOT: ", "no free session slot on this device: ")))
        res = kit(root, ["start", pid])
        return "Post %s: status in progress." % pid if res.get("ok") else None
    if status == "completed":
        return ("Task %s completed in your list only: complete the step yourself, `python3 -I .kit/kit.py step complete "
                "%s` (its review, or its land)." % (ti.get("taskId"), pid))
    if status == "deleted":
        res = kit(root, ["drop", pid])
        return "Post %s: %s." % (pid, "removed" if res.get("ok") else res.get("why") or "kept")
    return None


PART_POST = re.compile(r"docs/prompts/([\w.-]+)\.md")
PART_POST_ARG = re.compile(r"--role part --post ([\w.-]+)")
PART_OPEN = re.compile(r"""^\s*Your prompt (?:is [`"']?(?:\S*/)?docs/prompts/|is printed by `|follows)""")  # CL77: the launch names resume only
AGY_USER_REQ = re.compile(r"<USER_REQUEST>\s*(.*?)\s*</USER_REQUEST>", re.S)
AGY_SUBAGENT_MSG = re.compile(r"\[Message\][^\n]*?\bcontent=(.*?)(?:\n</SYSTEM_MESSAGE>|\Z)", re.S)


def _first_prompt(data):
    """The opening prompt of this session, from a Claude Code or agy transcript, else agy's lastUserInput."""
    tp = str(data.get("transcriptPath") or data.get("transcript_path") or "")
    if not tp:
        cid = str(data.get("conversationId") or data.get("conversation_id") or "")
        if cid and re.fullmatch(r"[A-Za-z0-9._-]+", cid):
            cand = os.path.join(os.path.expanduser("~"), ".gemini", "antigravity-cli", "brain", cid,
                                ".system_generated", "logs", "transcript.jsonl")
            if os.path.isfile(cand):
                tp = cand
    try:
        if tp:
            with open(tp, encoding="utf-8") as fh:
                for line in fh:
                    try:
                        e = json.loads(line)
                    except ValueError:
                        continue
                    if not isinstance(e, dict):
                        continue
                    kind = e.get("type")
                    if kind == "user" and not e.get("isMeta") and not e.get("isSidechain"):
                        c = (e.get("message") or {}).get("content")
                        c = " ".join(x.get("text") or "" for x in c if isinstance(x, dict)) if isinstance(c, list) else str(c or "")
                        if c.strip() and not c.lstrip().startswith("<"):
                            return c
                    elif kind == "USER_INPUT":
                        c = str(e.get("content") or "")
                        m = AGY_USER_REQ.search(c)
                        if m:
                            c = m.group(1)
                        if c.strip():
                            return c
                    elif kind == "SYSTEM_MESSAGE":
                        c = str(e.get("content") or "")
                        m = AGY_SUBAGENT_MSG.search(c)
                        if m and m.group(1).strip():
                            return m.group(1).strip()
    except OSError:
        pass
    # MB (2026-12-10): at the first prompt's UserPromptSubmit the transcript does not hold that prompt yet; the hook's
    # own `prompt` does (MB's pieces were seeded a turn late, so its first turn had no task list)
    return str(data.get("lastUserInput") or data.get("prompt") or "")


def _part_post_from_branch(root):
    """Fallback when an agy subagent payload lacks transcriptPath: match branch name (e.g. subagent-Part--CL44-...)
    uniquely against docs/prompts/<post>.md."""
    try:
        br = subprocess.run(["git", "-C", root, "branch", "--show-current"], capture_output=True, text=True, timeout=5).stdout.strip().lower()
    except (OSError, subprocess.SubprocessError):
        return ""
    if not br:
        return ""
    pdir = os.path.join(root, "docs", "prompts")
    if not os.path.isdir(pdir):
        return ""
    hits = []
    for fn in sorted(os.listdir(pdir)):
        if not fn.endswith(".md"):
            continue
        pid = fn[:-3]
        if pid.lower().startswith("cr-"):
            continue
        part = pid.split("-", 1)[0].lower()
        if pid.lower() in br or (len(part) >= 2 and re.search(r"(^|[-/_])%s($|[-/_])" % re.escape(part), br)):
            hits.append(pid)
    return hits[0] if len(hits) == 1 else ""


def _landing(root):
    """The project's .kit/landing.py as a module (CL50: one reading of a worktree's step), or None."""
    f = os.path.join(root, ".kit", "landing.py")
    if not os.path.isfile(f):
        return None
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location("kit_landing_hook", f)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.ROOT = root
        return mod
    except Exception:
        return None


def own_step(root, branch_post=None):
    """CL50: (step, note): landing.own_step for `root`; `branch_post` (a value or a callable) is asked only when no step
    is recorded and KIT_POST is set. Without landing.py: KIT_POST, as before."""
    env = str(os.environ.get("KIT_POST") or "").strip()
    la = _landing(root)
    if la is None or not hasattr(la, "own_step"):
        return env, ""
    try:
        bp = ""
        if env and not la.recorded_step(root):
            bp = branch_post() if callable(branch_post) else (branch_post or "")
        return la.own_step(root, bp)
    except Exception:
        return env, ""


def part_post(data, st):
    """The post of the step this session is a part of, or "".
    Note (CL44): an agy part subagent inherits KIT_ROLE=orchestrator from `kit/up` in its parent process, so an explicit
    KIT_POST or a part opening prompt (`Your prompt is printed by `... resume --role part --post <post>``, or the older `Your prompt is docs/prompts/<post>.md`) overrides an inherited role."""
    role = str(os.environ.get("KIT_ROLE") or "").strip().lower()
    if os.environ.get("KIT_POST"):
        # CL50: the worktree's recorded step first (a `claude --bg` part can run in a process another launch made, its
        # KIT_POST that launch's); KIT_POST only when nothing is recorded or it agrees. A disagreement is said once.
        step, note = own_step(project_dir(data), lambda: _part_post_from_branch(project_dir(data)))
        if note:
            st["step_note"] = note
        return step
    if role not in ("", "part", "orchestrator"):
        return ""
    if role != "orchestrator":
        # LQ1: the worktree's recorded step (CL50) holds across a restarted session and a branch switch, where the first
        # prompt and the branch no longer name the post (LQ1's tasks stopped reaching its post after its restart)
        la = _landing(project_dir(data))
        try:
            rec = la.recorded_step(project_dir(data)) if la is not None and hasattr(la, "recorded_step") else ""
        except Exception:
            rec = ""
        if rec:
            st["part_post"] = rec
            return rec
    if st.get("part_post") is None or (not st["part_post"] and role == "part"):
        first = _first_prompt(data)
        m = None
        if first:
            m = (PART_POST.search(first) or PART_POST_ARG.search(first)) if PART_OPEN.match(first) else None
            if m is None and first.lstrip().startswith("You are part "):
                # CL41: a web part the orchestrator launched in its own words ("You are part CL41 ... resume --role part --post <id>")
                m = PART_POST_ARG.search(first)
        if m and not m.group(1).startswith("CR-"):
            st["part_post"] = m.group(1)
        elif not first:
            br_hit = _part_post_from_branch(project_dir(data)) if role != "orchestrator" else ""
            if br_hit:
                st["part_post"] = br_hit
            else:
                return ""                                    # not in the transcript yet: asked again
        else:
            st["part_post"] = ""
    return st["part_post"]


_AGY_STEP_NUM = re.compile(r"^\s*(?:(?:item|piece|step)\s+|#)?(\d+)(?:[.):\s-]+|$)", re.I)
_AGY_STEP_STATUS = {"pending": "open", "in_progress": "doing", "done": "done", "skipped": "drop", "failed": "open"}


def _agy_step_list(ti):
    raw = ti.get("steps")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            return []
    return [x for x in (raw or []) if isinstance(x, dict)]


def _post_subtasks(root, post):
    """Read current subtasks of `post` from board_cli.py (best-effort) so update_steps can match by title overlap or index."""
    cli = os.path.join(root, ".kit", "board_cli.py")
    if not os.path.isfile(cli):
        return []
    try:
        r = subprocess.run([sys.executable, "-I", cli, "get", "posts", post], capture_output=True, text=True, timeout=15, cwd=root)
        if r.returncode == 0 and r.stdout.strip():
            d = json.loads(r.stdout).get("data") or {}
            return [x for x in (d.get("subtasks") or []) if isinstance(x, dict)]
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return []


def _match_agy_piece(title, idx, total_steps, subtasks):
    """Resolve an agy update_steps item to a piece number or title for `kit.py sub`."""
    m = _AGY_STEP_NUM.match(title)
    if m:
        return m.group(1)
    tl = title.strip().lower()
    for row in subtasks:
        if str(row.get("title") or "").strip().lower() == tl:
            return str(row.get("n") or title)
    if subtasks:
        words = {w for w in re.findall(r"[a-z0-9_]{3,}", tl)}
        best_n, best_score = None, 0
        for row in subtasks:
            rw = {w for w in re.findall(r"[a-z0-9_]{3,}", str(row.get("title") or "").lower())}
            score = len(words & rw)
            if score > best_score:
                best_score, best_n = score, row.get("n")
        if best_score >= 2 and best_n is not None:
            return str(best_n)
        if total_steps == len(subtasks) and idx < len(subtasks) and subtasks[idx].get("n") is not None:
            return str(subtasks[idx]["n"])
    return title


def on_agy_steps(root, st, ti, post):
    """CL44 (item 8): mirror agy's `update_steps` checklist onto the step's post pieces (`kit.py sub`)."""
    steps = _agy_step_list(ti)
    if not steps:
        return
    prev = st.setdefault("agy_steps", {})
    subtasks = None
    for idx, item in enumerate(steps):
        title = str(item.get("title") or "").strip()
        raw_st = str(item.get("status") or "").strip().lower()
        mapped = _AGY_STEP_STATUS.get(raw_st)
        if not title or not mapped:
            continue
        key = "%d:%s" % (idx, title.lower())
        if prev.get(key) == mapped:
            continue
        if subtasks is None:
            subtasks = _post_subtasks(root, post)
        if stage_of({"title": title}, by_title=True):   # V1a: a stage sets the post's stage, never a piece
            sub = substep_of({"title": title}, by_title=True)   # RS1: "Survey: intent" is a substep, ticked when done
            name_ = stage_of({"title": title}, by_title=True)
            if sub:                                  # ST2: a substep starts its stage, its tick may end it
                substep_event(root, st, post, name_, sub, "create")
                if mapped in ("doing", "done"):
                    substep_event(root, st, post, name_, sub, mapped)
            elif mapped in ("doing", "done"):
                st["stage_on"] = name_
                stage_call(root, post, name_, sub, done=mapped == "done")
            prev[key] = mapped
            continue
        target = _match_agy_piece(title, idx, len(steps), subtasks)
        args = ["sub", post, target, "--status", mapped, "--known"]
        if mapped == "drop":
            args += ["--why", "skipped in agy step list"]
        kit(root, args, raw=True)
        prev[key] = mapped


def on_piece(root, st, name, ti, tr, post):
    subs = st.setdefault("subs", {})
    stages = st.setdefault("stages", {})
    st.setdefault("late_since", time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))   # D34: what came after is new
    meta = ti.get("metadata") if isinstance(ti.get("metadata"), dict) else {}
    if name == "TaskCreate" and (stage_of(ti) or meta.get("survey_of")):   # V1a: a stage task is no piece; RS1: nor a
        task = (tr or {}).get("task") if isinstance(tr, dict) else None   # substep, nor a late item's survey
        if (task or {}).get("id") and stage_of(ti):
            sub = substep_of(ti)
            stages[str(task["id"])] = stage_of(ti) + (("/" + sub) if sub else "")
            if sub:                                  # ST2: the first substep made starts its stage
                return substep_event(root, st, post, stage_of(ti), sub, "create")
        return None
    if name == "TaskUpdate" and str(ti.get("status") or ""):     # which pieces are in progress (a commit reads it)
        doing = st.setdefault("doing", [])
        tid_ = str(ti.get("taskId") or "")
        if str(ti.get("status")) == "in_progress" and tid_ not in stages and tid_ not in doing:
            doing.append(tid_)
        elif str(ti.get("status")) != "in_progress" and tid_ in doing:
            doing.remove(tid_)
    if name == "TaskUpdate" and str(ti.get("taskId") or "") in stages:
        status = str(ti.get("status") or "")
        stage, _, sub = stages[str(ti["taskId"])].partition("/")
        if sub and status in ("in_progress", "completed"):    # ST2: a substep starts its stage, its tick may end it
            return substep_event(root, st, post, stage, sub, "doing" if status == "in_progress" else "done")
        if status == "completed" or (status == "in_progress" and not sub):   # a stage of its own (no substeps)
            if not sub:
                st["stage_on"] = stage
            return stage_call(root, post, stage, sub, done=status == "completed")
        return None
    if name == "TaskCreate":
        task = (tr or {}).get("task") if isinstance(tr, dict) else None
        tid, title = str((task or {}).get("id") or ""), str(ti.get("subject") or "").strip()
        if not tid or not title:
            return
        subs[tid] = title
        args = [title]
    else:
        tid = str(ti.get("taskId") or "")
        was, title = subs.get(tid), str(ti.get("subject") or "").strip()
        status = {"pending": "open", "in_progress": "doing", "completed": "done", "deleted": "drop"}.get(str(ti.get("status") or ""))
        if not was or not (status or title):
            return
        subs[tid] = title or was
        args = [subs[tid]] + (["--status", status] if status else []) + (["--was", was] if title and title != was else [])
    kit(root, ["sub", post] + args + ["--known"], raw=True)


def _key(title):
    """A title's words, lower case, without punctuation or a closing (...) note: `form` and form are one title."""
    t = re.sub(r"\s*\([^()]*\)\s*$", "", str(title or ""))
    return " ".join(re.findall(r"[a-z0-9]+", t.lower()))[:80]


def _orchestrator_items(root, post):
    """(id, text) of the orchestrator's comments under `post`, oldest first; [] when the board does not answer."""
    from sessions import board_store
    try:
        docs = board_store(root).server_docs("comments", repo_root=root) or {}
    except Exception:  # noqa: BLE001
        return []
    rows = [(cid, c) for cid, c in docs.items() if (c or {}).get("post_id") == post and
            str(c.get("from") or c.get("author") or "").lower() == "orchestrator"]
    return [(cid, str(c.get("text") or ""), str(c.get("created_at") or ""))
            for cid, c in sorted(rows, key=lambda r: str(r[1].get("created_at") or r[0]))]


def late_path(root, post):
    d = os.environ.get("KIT_RUN_DIR") or os.path.join(root, ".kit", "run")
    return os.path.join(d, "late", re.sub(r"[^\w.-]", "_", str(post)) + ".json")


def late_write(root, post, items):
    p = late_path(root, post)
    try:
        with open(p, encoding="utf-8") as fh:
            have = json.load(fh)
    except (OSError, ValueError):
        have = []
    have += [x for x in items if x not in have]
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as fh:
            json.dump(have, fh)
    except OSError:
        pass


def late_items(root, st, post, subtasks=None, comments=None):
    """D34: at each task a part completes, what was added to its post that it has no task for (a piece on the post's
    list, an orchestrator comment), said once, so the part takes it with its own survey and goes on. What was on the
    post before the part started (its brief's) is named once as such, never as new work."""
    mine = {_key(x) for x in (st.get("subs") or {}).values()}
    seen = set(st.get("late_seen") or [])
    first = "late_seen" not in st
    since = str(st.get("late_since") or "")
    subtasks = _post_subtasks(root, post) if subtasks is None else subtasks
    comments = _orchestrator_items(root, post) if comments is None else comments
    new, before, dropped = [], [], []
    for x in subtasks:
        title, status = str(x.get("title") or "").strip(), str(x.get("status") or "")
        k = "s:" + _key(title)
        if not title or k in seen:
            continue
        if status == "drop" and _key(title) in mine:
            dropped.append(title)
        elif _key(title) not in mine and status not in ("done", "drop"):
            (before if first else new).append(title)
        else:
            continue
        seen.add(k)
    for c in comments:
        cid, text, at = (tuple(c) + ("",))[:3]
        if "c:" + cid in seen:
            continue
        line = "comment %s: %s" % (cid, re.sub(r"\s+", " ", text)[:100])
        (before if (at and since and at < since) else new).append(line)
        seen.add("c:" + cid)
    st["late_seen"] = sorted(seen)
    if new:                                  # I37: the stage gate holds code for these until the intent names them
        late_write(root, post, new)
    out = []
    if new:
        out.append("D34: added to your post %s with no task of yours: %s. For each, create its task and a survey task "
                   "(its intent cases on the post) blocking its build, then go on with them: never stop or ask." % (
                       post, "; ".join(new[:8]) + (" (+%d more)" % (len(new) - 8) if len(new) > 8 else "")))
    if before:
        out.append("On your post since before you started: %s. Check your survey covers each; a task for any it does "
                   "not." % ("; ".join(before[:8]) + (" (+%d more)" % (len(before) - 8) if len(before) > 8 else "")))
    if dropped:
        out.append("Dropped on the post but open in your list: %s. Say in your post whether you drop them." % "; ".join(dropped[:8]))
    return " ".join(out) or None


def is_orchestrator(data, st):
    tp = str(data.get("transcript_path") or "")
    if st.get("role") not in (None, "", "orchestrator"):
        # M13: kit_pre_compact's `role_stale`, the guard's rule: a takeover's mark in the new lines, 200 KB of growth,
        # the `_orchestrator` post naming another session (M12 waited for 200 KB only)
        stale, marks = role_stale(tp, project_dir(data), st.get("role_seen"))
        st["role_seen"] = marks
        if stale:
            st["role"] = ""
    if not st.get("role"):
        st["role_seen"] = role_marks(tp, project_dir(data))
        st.pop("role_size", None)
        # UserPromptSubmit comes before the first prompt is in the transcript: what it finds then is not the answer (2026-11-25:
        # "" was kept, and an orchestrator's whole task list never reached the board). "-": read since, and not an orchestrator.
        st["role"] = session_role(data, project_dir(data), inspect_claude_transcript(tp)[1]) or ""  # M12
        prefix = str((config(data).get("kit") or {}).get("orchestrator_branch_prefix") or "")
        if not st["role"] and prefix:
            # a project that names its orchestrators' branches (Harmonize: orchestrator-<n>)
            try:
                br = subprocess.run(["git", "-C", project_dir(data), "rev-parse", "--abbrev-ref", "HEAD"],
                                    capture_output=True, text=True, timeout=5).stdout.strip()
            except (OSError, subprocess.SubprocessError):
                br = ""
            st["role"] = "orchestrator" if br.startswith(prefix) else ""
        if not st["role"] and data.get("hook_event_name") != "UserPromptSubmit":
            st["role"] = "-"
    return st["role"] == "orchestrator"


def main():
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0
    tc = data.get("toolCall") if isinstance(data.get("toolCall"), dict) else {}
    name = str(data.get("tool_name") or tc.get("name") or "")
    event = str(data.get("hook_event_name") or data.get("hookEventName") or "")
    is_agy = bool(tc or data.get("hookEventName") or data.get("conversationId"))
    if name not in ("TaskCreate", "TaskUpdate", "update_steps") and event != "UserPromptSubmit":
        return 0
    # a list shared between sessions (CLAUDE_CODE_TASK_LIST_ID) has one record: its task ids are the same in each
    sid = re.sub(r"[^a-zA-Z0-9._-]", "_", str(
        os.environ.get("CLAUDE_CODE_TASK_LIST_ID") or data.get("session_id") or data.get("conversationId")
        or data.get("conversation_id") or "session"))
    d = os.path.join(project_dir(data), ".kit", "run", "tasks")
    try:
        os.makedirs(d, exist_ok=True)
    except OSError:
        d = tempfile.gettempdir()
    path = os.path.join(d, "%s.json" % sid)
    old = os.path.join(project_dir(data), ".kit", "run", "task-train", "kit-task-train-%s.json" % sid)
    if not os.path.exists(path) and os.path.exists(old):    # a session that ran kit_task_train before P2.5
        try:
            os.replace(old, path)
        except OSError:
            pass
    # Parallel tool calls run their hooks at once: one lock per session keeps every change in order.
    with open(path + ".lock", "a") as lk:
        fcntl.flock(lk, fcntl.LOCK_EX)
        try:
            with open(path, encoding="utf-8") as fh:
                st = json.load(fh)
        except (OSError, ValueError):
            st = {"tasks": {}}
        msg = None
        piece = part_post(data, st)
        msg = st.pop("step_note", None)                      # CL50: KIT_POST names another step: said once
        if piece:
            if event == "UserPromptSubmit" and not is_agy:
                msg = seed_hint(project_dir(data), st, piece) or msg
            if name == "update_steps":
                args = tc.get("args") if isinstance(tc.get("args"), dict) else (data.get("tool_input") or {})
                on_agy_steps(project_dir(data), st, args, piece)
            elif name in ("TaskCreate", "TaskUpdate") and event != "UserPromptSubmit":
                ti = data.get("tool_input") or {}
                msg = on_piece(project_dir(data), st, name, ti, data.get("tool_response"), piece) or msg
                if name == "TaskUpdate" and str(ti.get("status") or "") == "completed":   # D34: what came in since
                    msg = late_items(project_dir(data), st, piece) or msg
        elif not is_agy and is_orchestrator(data, st):
            root = project_dir(data)
            ti = data.get("tool_input") or {}
            if event == "UserPromptSubmit":
                msg = on_prompt(root, st)
            else:
                msg = on_create(root, st, ti, data.get("tool_response")) if name == "TaskCreate" else on_update(root, st, ti)
        try:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(st, fh)
        except OSError:
            pass
    if is_agy:
        return 0                                             # agy PostToolUse: never emit injectSteps
    if msg:
        if artifact_board(config(data)) and event != "UserPromptSubmit" and on_web():
            # an Artifact board: the step is on the local copy; its own pinned write carries it across (CL91)
            msg += (" The board is an Artifact: send the step's post with `python3 -I .kit/kit.py artifact post <its id>` "
                    "(one pinned ArtifactData update).")
        print(json.dumps({"hookSpecificOutput": {"hookEventName": event or "PostToolUse", "additionalContext": msg}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
