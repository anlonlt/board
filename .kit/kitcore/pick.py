"""kitcore.pick: the one board command asks, before Claude or agy opens, whether this session leads or takes a part,
and which step: the steps marked for a computer (CLI) runner first, then the queue's own order (the owner,
2026-12-11: "see if there would be a way for the single board command to ask if the user wants to run as lead or
part, and then list the jobs, with the ones marked for cli runners first"; "using the touch interface of the
installer"). `kit.py pick --out <file>` shows the installer's tile screen and writes the choice for `.kit/up`."""
import importlib.util
import os
import shlex

CLI_RUNNERS = ("cli", "computer", "local", "claude-cli", "claude_cli")


# what pick says (a test compares against these, D21)
NO_TILES = "pick: the tile screen is not installed here: lead"

def runner_of(pid, p, trains=None):
    """A step's runner: its post's `runner`, else its row in _trains."""
    r = str((p or {}).get("runner") or "").strip()
    if not r:
        for row in ((trains or {}).get("rows") or (trains or {}).get("trains") or []):
            if isinstance(row, dict) and str(row.get("post") or "") == pid and row.get("runner"):
                r = str(row["runner"]).strip()
                break
    return r.lower()


def steps(posts, rank=None):
    """[(id, label, badge, desc, extra)] of the open steps no session runs: CLI-marked first, then the queue's order;
    the ones the orchestrator holds last, said as held."""
    if rank is None:
        from kitcore import queue_order
        rank = queue_order.queue_rank(posts)
    trains = posts.get("_trains") or {}
    rows = []
    for i, r in enumerate(rank):
        pid = str(r.get("id") or "")
        if not pid or r.get("running"):
            continue
        held = bool(r.get("held"))
        p = posts.get(pid) or {}
        run = runner_of(pid, p, trains)
        cli = run in CLI_RUNNERS
        title = str(p.get("title") or r.get("part") or pid)
        why = str(r.get("why") or "")
        if held:
            why = "held by the orchestrator" + ((": " + why) if why else "")
        elif not r.get("can_start", True):
            why = "waits: " + (", ".join(sorted(r.get("waits") or {})) or why)
        rows.append(((1 if held else 0, 0 if cli else 1, i),
                     (pid, "%s  %s" % (r.get("part") or pid, title)[:70], "CLI" if cli else "", why[:120], run or "")))
    return [x for _, x in sorted(rows)]


def sections(posts, rank=None):
    """The tile screen's sections: the role, then the step a part takes."""
    roles = [("lead", "Lead: the orchestrator (plans, launches parts, lands)", "", "", ""),
             ("part", "Part: take one step below and work it here", "", "", "")]
    st = steps(posts, rank)
    return [("role", "1. RUN AS", roles),
            ("post", "2. THE STEP A PART TAKES (marked for a computer first)", st or [
                ("", "no open step to take", "", "", "")])]


def shell(choice):
    """The lines `.kit/up` sources: KIT_PICK_ROLE and KIT_PICK_POST, quoted."""
    role = choice.get("role") if choice.get("confirmed") else ""
    post = choice.get("post") if role == "part" else ""
    return "KIT_PICK_ROLE=%s\nKIT_PICK_POST=%s\n" % (shlex.quote(role or ""), shlex.quote(post or ""))


def _tiles(root):
    for p in (os.path.join(root, ".kit", "twrp_wizard.py"), os.path.join(root, "scripts", "twrp_wizard.py")):
        if os.path.isfile(p):
            spec = importlib.util.spec_from_file_location("kit_twrp_wizard", p)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            return mod
    return None


def pick(root, posts, out=None, tiles=None, rank=None):
    """Shows the installer's tile screen with the role and the steps; writes the choice for `.kit/up` to `out`.
    -> (exit code, text). No terminal or no tile screen: lead, said."""
    secs = sections(posts, rank)
    first = (secs[1][2][0][0] if secs[1][2] else "")
    tiles = tiles or _tiles(root)
    if tiles is None:
        choice = {"role": "lead", "confirmed": True}
        said = NO_TILES
    else:
        choice = tiles.run_tiles(" BOARD: LEAD OR PART ", " %d open step(s) to take " % len(secs[1][2]), secs,
                                 {"role": "lead", "post": first}, "▶ START",
                                 "Mouse: click | Keys: ↑/↓/Tab move, Space picks, I or START starts, Q quits", None)
        if choice.get("role") == "part" and not choice.get("post"):
            choice["role"] = "lead"
        said = "pick: %s" % (("part %s" % choice.get("post")) if choice.get("role") == "part" else
                             ("lead" if choice.get("confirmed") else "cancelled"))
    text = shell(choice)
    if out:
        with open(out, "w", encoding="utf-8") as fh:
            fh.write(text)
    return (0 if choice.get("confirmed") else 1), said
