"""kitcore.doctor: kit.py doctor (install, hooks, conflicts, forks, sync health), the queue cards, the awaits points and the
memory checker (P3.4b: a piece of kit.py made a real module; names of kit.py and its pieces are read through landing.K(),
so a test's patch of kit.<name> is seen)."""
import glob
import hashlib
import importlib
import json
import os
import re
import shutil
import sqlite3
import sys
from kitcore import common as _common
from kitcore import state as _state
from kitcore.landing import K
from kitcore import config_sync as _config_sync
from kitcore import compact as _compact
from kitcore import board_facts as _board_facts
from kitcore import artifact as _artifact
from kitcore import guide as _guide
from kitcore import posts as _posts
from kitcore import steps as _steps


def _is_kit_source_repo(root):
    return os.path.isfile(os.path.join(root, "install.py")) and os.path.isdir(os.path.join(root, "kit", "hooks"))


def _read_json_file(path):
    if not os.path.isfile(path):
        return {}
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {}


def _read_bytes_file(path):
    with open(path, "rb") as fh:
        return fh.read()


def _doctor_unified(root, issues, lines):
    """--unified-hooks: the settings hold exactly one dispatcher line per event of the table, and no per-hook line."""
    spec = importlib.util.spec_from_file_location("kit_hook_table", os.path.join(root, ".kit", "hook.py"))
    try:
        table = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(table)
    except (OSError, SyntaxError) as e:
        lines.append("hooks: .kit/hook.py cannot be read (%s)" % e)
        issues.append("unified hooks without a working .kit/hook.py: run `install.py . --update`")
        return
    bad = []
    for rel, runtimes in ((os.path.join(".claude", "settings.json"), ("web", "cli")), (os.path.join(".agents", "hooks.json"), ("agy",))):
        s = _read_json_file(os.path.join(root, rel))
        groups = (s.get("kit-board") if runtimes == ("agy",) else s.get("hooks")) or {}
        if not groups and not os.path.isfile(os.path.join(root, rel)):
            continue
        cmds = [(ev, str(h.get("command") or "")) for ev, gs in groups.items() for g in gs for h in (g.get("hooks") or [g])]
        rt = next((r for r in runtimes if any(".kit/hook.py" in c and (" %s " % r) in c for _, c in cmds)), None)
        if rt is None:
            bad.append("%s runs no .kit/hook.py" % rel)
            continue
        for ev in table.events(rt):
            n = sum(e == ev and c.rstrip().endswith(".kit/hook.py\" %s %s" % (rt, ev) if rt != "agy" else ".kit/hook.py agy %s" % ev) for e, c in cmds)
            # without the board an event whose hooks are all the board's has no line: nothing of it is installed
            if n != 1 and (n or any(os.path.isfile(os.path.join(root, ".kit", "hooks", r[2])) for r in table.rows(rt, ev))):
                bad.append("%s: %d lines for %s" % (rel, n, ev))
        for ev, gs in groups.items():                        # a tool missing from the line is a hook that never runs
            for g in gs:
                if any(".kit/hook.py" in str(h.get("command") or "") for h in (g.get("hooks") or [g])):
                    both = ("cli", "web") if rt in ("cli", "web") else (rt,)   # O5e: one file serves cli and web
                    ons = [table.tools(x, ev) for x in both if table.rows(x, ev)]
                    want = None if any(o is None for o in ons) else "|".join(x for o in ons for x in o.split("|"))
                    if want is None and g.get("matcher") and ev in ("PreToolUse", "PostToolUse", "PostToolUseFailure"):
                        bad.append("%s %s runs only on %s (its hooks run on every tool)" % (rel, ev, g["matcher"]))
                        continue
                    miss = set((want or "").split("|")) - set(str(g.get("matcher") or "").split("|"))
                    if g.get("matcher") and miss:
                        bad.append("%s %s misses %s" % (rel, ev, ", ".join(sorted(miss))))
        # any kit hook file run on its own line (Phase 2's guard.py, observe.py, save_on_stop.py, task_sync.py too)
        bad += ["%s %s still runs %s" % (rel, e, c) for e, c in cmds if re.search(r"hooks/kit/[\w.-]+\.py", c)]
    lines.append("hooks: one line per event (.kit/hook.py)%s" % ("" if not bad else ": " + "; ".join(bad[:5])))
    if bad:
        issues.append("unified hooks miswired: %s (run `install.py . --update`)" % "; ".join(bad[:5]))


def _doctor_hook_parity(root, issues, lines, fix=False):
    """Check cross-runtime hook parity (.claude/hooks/kit vs .agents/hooks/kit) and guard registration."""
    if (_read_json_file(os.path.join(root, ".kit", "config.json")).get("kit") or {}).get("unified_hooks"):
        return _doctor_unified(root, issues, lines)
    c_dir = os.path.join(root, ".claude", "hooks", "kit")
    a_dir = os.path.join(root, ".agents", "hooks", "kit")
    has_c, has_a = os.path.isdir(c_dir), os.path.isdir(a_dir)
    if has_c and has_a:
        c_files = {f for f in os.listdir(c_dir) if f.endswith(".py") and f != "test_hooks.py"}
        a_files = {f for f in os.listdir(a_dir) if f.endswith(".py") and f != "test_hooks.py"}
        drifted, fixed = [], []
        manifest = _board_facts._manifest(root)
        for f in sorted(c_files | a_files):
            cp, ap = os.path.join(c_dir, f), os.path.join(a_dir, f)
            if not os.path.isfile(cp) or not os.path.isfile(ap):
                # a hook one runtime does not have is the project's choice (CL30), unless the kit installed it there
                here = cp if not os.path.isfile(cp) else ap
                if os.path.relpath(here, root).replace(os.sep, "/") not in manifest:
                    continue
            elif _read_bytes_file(cp) == _read_bytes_file(ap):
                continue
            # The kit's own copy is the one whose hash the manifest records, never the newest (a checkout sets any date):
            # with exactly one such copy the other is restored from it, else nothing is touched.
            good = [p for p in (cp, ap) if os.path.isfile(p) and hashlib.sha256(_read_bytes_file(p)).hexdigest()
                    == manifest.get(os.path.relpath(p, root).replace(os.sep, "/"))]
            if fix and len(good) == 1:
                shutil.copy2(good[0], ap if good[0] == cp else cp)
                fixed.append(f)
            else:
                drifted.append(f)
        if fixed:
            lines.append("hooks parity: FIXED %d drifted file(s) from the kit's recorded copy (%s)" % (len(fixed), ", ".join(fixed[:5])))
        if drifted:
            if fix:
                lines.append("hooks parity: NOT FIXED %d file(s) (%s): no single copy is the kit's recorded one" % (len(drifted), ", ".join(drifted[:5])))
            else:
                lines.append("hooks parity: DRIFT in %d file(s) (%s)" % (len(drifted), ", ".join(drifted[:5])))
            issues.append("hook drift between .claude/hooks/kit and .agents/hooks/kit (%s); run `install.py . --update`%s" % (
                ", ".join(drifted[:5]), "" if fix else " or `kit.py doctor --fix`"))
        elif not fixed:
            lines.append("hooks parity: ok (.claude and .agents match)")
    # Check Claude Code settings.json guard wiring when .claude/hooks/kit exists
    s_path = os.path.join(root, ".claude", "settings.json")
    if has_c and os.path.isfile(s_path):
        s = _read_json_file(s_path)
        hooks = s.get("hooks") or {}
        all_cmds = []
        for groups in hooks.values():
            for g in (groups or []):
                for h in (g.get("hooks") or []):
                    all_cmds.append((str(g.get("matcher") or ""), str(h.get("command") or "")))
        cfg = _read_json_file(os.path.join(root, ".kit", "config.json"))
        is_art = any("claude.ai/" in str(u or "") for u in (
            cfg.get("board_url"), (cfg.get("kit") or {}).get("artifact_url"),
            ((cfg.get("kit") or {}).get("artifact") or {}).get("url")))
        # the installer wires the orchestrator guard for the web hooks only (never in --runtime local)
        web = is_art and (cfg.get("kit") or {}).get("runtime") != "local"
        guards = ("stage_gate.py", "observe.py") + (("guard.py",) if web else ())   # P2.4: observe.py holds the board guard
        missing_g = [g for g in guards if os.path.isfile(os.path.join(c_dir, g))
                     and not any(g in cmd for _, cmd in all_cmds)]
        if missing_g:
            lines.append("hooks wiring: MISSING in .claude/settings.json (%s)" % ", ".join(missing_g))
            issues.append("unwired kit guard(s) in .claude/settings.json: %s (run `install.py . --update`)" % ", ".join(missing_g))


def _doctor_conflicts(root, issues, lines):
    """Detect legacy/shadow scripts and hooks when installed onto an existing project."""
    if not _is_kit_source_repo(root):
        if os.path.isfile(os.path.join(root, ".kit", "kit.py")) and os.path.isfile(os.path.join(root, "scripts", "kit.py")):
            lines.append("conflicts: legacy scripts/kit.py alongside .kit/kit.py")
            issues.append("legacy scripts/kit.py shadows .kit/kit.py (remove or archive scripts/kit.py)")
    s_path = os.path.join(root, ".claude", "settings.json")
    if os.path.isfile(s_path):
        s = _read_json_file(s_path)
        overlaps = []
        for ev, groups in (s.get("hooks") or {}).items():
            cmds = [str(h.get("command") or "") for g in (groups or []) for h in (g.get("hooks") or [])]
            has_kit = any("/hooks/kit/" in c or "/.kit/hook.py" in c for c in cmds)
            legacy = [c for c in cmds if has_kit and any(x in c for x in ("stop.sh", "session-start.sh", "end-session.sh"))]
            if legacy:
                overlaps.append("%s (%s)" % (ev, ", ".join(os.path.basename(x.split()[-1].strip('"\'')) for x in legacy)))
        if overlaps:
            lines.append("conflicts: overlapping legacy hooks: %s" % "; ".join(overlaps))
            issues.append("overlapping legacy hooks alongside kit hooks: %s" % "; ".join(overlaps))
    _doctor_forks(root, issues, lines)
    # Archived awaits file still referenced by custom hooks/skills (the kit's own files, in its manifest, are not)
    manifest = _board_facts._manifest(root)
    for mrel in (".story", os.path.join(".board", "memory")):
        arch = glob.glob(os.path.join(root, mrel, "archive", "awaits*.md"))
        live = glob.glob(os.path.join(root, mrel, "awaits*.md"))
        if arch and not live:
            stale_refs = []
            for pat in (".claude/hooks/*.sh", ".claude/skills/**/*.md"):
                for fp in glob.glob(os.path.join(root, pat), recursive=True):
                    if os.path.relpath(fp, root).replace(os.sep, "/") in manifest:
                        continue
                    try:
                        with open(fp, encoding="utf-8", errors="ignore") as fh:
                            if "awaits" in fh.read().lower():
                                stale_refs.append(os.path.relpath(fp, root))
                    except OSError:
                        pass
            if stale_refs:
                lines.append("conflicts: archived awaits still referenced in %s" % ", ".join(stale_refs[:4]))
                issues.append("archived awaits file still referenced by %s" % ", ".join(stale_refs[:4]))


def _forks_module(root):
    """kit/forks.py: the project's copy (.kit/forks.py), else the kit's beside this script."""
    here = os.path.dirname(os.path.abspath(K("__file__")))
    for p in (os.path.join(root, ".kit", "forks.py"), os.path.join(here, "forks.py"), os.path.join(here, "..", "kit", "forks.py")):
        if os.path.isfile(p):
            spec = importlib.util.spec_from_file_location("kit_forks", p)
            mod = importlib.util.module_from_spec(spec)
            try:
                spec.loader.exec_module(mod)
                return mod
            except (OSError, SyntaxError):
                continue
    return None


def _doctor_forks(root, issues, lines):
    """CL61: a project hook that shadows a kit hook (does its job on its event): a kit fix does not reach the project
    while it is wired. Kept on purpose (kit.forks.keep) is said, never an issue."""
    mod = _forks_module(root)
    if mod is None:
        return
    keep = ((_read_json_file(os.path.join(root, ".kit", "config.json")).get("kit") or {}).get("forks") or {}).get("keep") or {}
    for f in mod.find(root):
        what = "%s shadows the kit's %s (%s, on %s)" % (f["path"], f["kit"], f["job"], "/".join(f["events"]))
        if f["path"] in keep:
            lines.append("forks: %s, kept by kit.forks.keep: %s" % (what, keep[f["path"]]))
            continue
        lines.append("forks: SHADOW %s" % what)
        issues.append("%s: a kit fix to %s does not reach this project while it is wired; `install.py . --update` folds "
                      "it into the kit's hook (or says what differs)" % (what, f["kit"]))


def _doctor_portfolio_and_sync(root, issues, lines, fix=False):
    """Check portfolio portability (hardcoded local paths) and unsent Artifact batches."""
    cfg_p = os.path.join(root, ".kit", "config.json")
    if os.path.isfile(cfg_p):
        cfg = _read_json_file(cfg_p)
        port = cfg.get("portfolio") or []
        changed = False
        bad_paths = []
        for item in port:
            if not isinstance(item, dict) or not item.get("path"):
                continue
            p = str(item["path"])
            if os.path.isdir(p):
                continue
            name = str(item.get("name") or os.path.basename(p.rstrip("/")))
            sib = os.path.join(os.path.dirname(os.path.abspath(root)), name)
            att = os.path.join(root, ".kit", "attached", name)
            if os.path.isdir(sib):
                if fix:
                    item["path"] = sib
                    changed = True
                else:
                    bad_paths.append("%s (%s -> sibling %s)" % (name, p, sib))
            elif not os.path.isdir(att):
                bad_paths.append("%s (%s)" % (name, p))
        if changed and fix:
            with open(cfg_p, "w", encoding="utf-8") as fh:
                json.dump(cfg, fh, indent=1, ensure_ascii=False)
                fh.write("\n")
            lines.append("portfolio: FIXED stale local path(s) to sibling clone(s)")
        elif bad_paths:
            lines.append("portfolio: stale local path(s): %s" % ", ".join(bad_paths))
            issues.append("hardcoded/stale portfolio path(s): %s (run `kit.py doctor --fix` or `kit.py attach`)" % ", ".join(bad_paths))


def doctor(m, db_path=None, fix=False, root=None):
    """Verify SQLite integrity, mirror worktree health, blobs, hook parity, legacy conflicts, and sync health."""
    root = os.path.abspath(root or K("ROOT"))
    issues = []
    lines = []
    db = db_path or os.path.join(root, ".kit", "board_data", "board.db")
    blob_dir = os.path.join(os.path.dirname(db), "blobs")
    if os.path.isfile(db):
        conn = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=5)
        try:
            ic = conn.execute("PRAGMA integrity_check").fetchone()
            ok = bool(ic and str(ic[0]).lower() == "ok")
            lines.append("db: %s (%s)" % (db, "ok" if ok else str(ic)))
            if not ok:
                issues.append("db integrity_check failed: %s" % (ic,))
            counts = dict(conn.execute("SELECT collection, COUNT(*) FROM docs GROUP BY collection").fetchall())
            lines.append("docs: %d posts, %d comments" % (counts.get("posts", 0), counts.get("comments", 0)))
            missing_blobs = []
            for coll, did, raw in conn.execute("SELECT collection, doc_id, data FROM docs WHERE collection IN ('posts','comments')"):
                for bid in set(re.findall(r"/_blob/([a-fA-F0-9]{16,64})", raw or "")):
                    if not os.path.isfile(os.path.join(blob_dir, bid)):
                        missing_blobs.append("%s/%s -> %s" % (coll, did, bid))
            if missing_blobs:
                issues.append("%d missing blob(s)" % len(missing_blobs))
                lines.append("blobs: MISSING %d (%s)" % (len(missing_blobs), ", ".join(missing_blobs[:5])))
            else:
                lines.append("blobs: ok")
        finally:
            conn.close()
    else:
        lines.append("db: not found at %s" % db)
    if os.path.exists(os.path.join(m, ".git")):
        br = _common.git("symbolic-ref", "--short", "HEAD", cwd=m).stdout.strip()
        st = _config_sync.read_state(m)
        last = st.get("last_sync") or "(never)"
        lines.append("mirror: %s (branch %s, last_sync %s)" % (m, br or "?", last))
        if br != K("BRANCH"):
            issues.append("mirror branch is %r, expected %r" % (br, K("BRANCH")))
    else:
        lines.append("mirror: not initialized at %s (run: python3 -I .kit/kit.py init)" % m)
    need, has = _artifact.add_repo_allowed(root)
    if need:
        if not has and fix:
            s_path = os.path.join(root, ".claude", "settings.json")
            s = _read_json_file(s_path)
            allow = s.setdefault("permissions", {}).setdefault("allow", [])
            if _artifact.ADD_REPO_RULE not in allow:
                allow.append(_artifact.ADD_REPO_RULE)
            os.makedirs(os.path.dirname(s_path), exist_ok=True)
            with open(s_path, "w", encoding="utf-8") as fh:
                json.dump(s, fh, indent=2, ensure_ascii=False)
                fh.write("\n")
            has = True
            lines.append("add_repo: FIXED (added %s to .claude/settings.json)" % _artifact.ADD_REPO_RULE)
        else:
            lines.append("add_repo: %s" % ("allowed" if has else "NOT allowed in .claude/settings.json permissions.allow"))
        if not has:
            issues.append("%s missing from .claude/settings.json permissions.allow: web sessions cannot attach repos "
                          "(install.py --update or `kit.py doctor --fix` adds it; start a new session after)" % _artifact.ADD_REPO_RULE)
    _doctor_hook_parity(root, issues, lines, fix=fix)
    _doctor_conflicts(root, issues, lines)
    _doctor_portfolio_and_sync(root, issues, lines, fix=fix)
    lines += _guide.git_copy_lines(m, db_path, root)
    _doctor_prompts(root, issues, lines, db_path)
    g = _posts._post_gate()
    if g and root == os.path.abspath(K("ROOT")):
        k = _posts._kit_config().get("kit") or {}
        skipped = str(k.get("survey") or "").startswith("skipped")
        lines.append("autonomy: %s%s" % (g.autonomy(_posts._kit_config()), " (the default: step 0 was skipped, nobody chose it; `install.py . --update "
                     "--autonomy full_auto|balanced|gated`)" if skipped and g.autonomy(_posts._kit_config()) == "balanced" else ""))
    lines.append("doctor: %s" % ("OK" if not issues else ("%d issue(s): %s" % (len(issues), "; ".join(issues)))))
    return "\n".join(lines), (1 if issues else 0)


def _doctor_prompts(root, issues, lines, db_path=None):
    """CL54: a prompt file that says a task its post does not: an issue for an open step (its next launch would tell the
    part something else), a line for a finished one (history: what it was told then)."""
    try:
        posts = _steps._all_posts(db_path)
    except Exception:
        return
    open_, old = [], 0
    for pid, p in sorted(posts.items()):
        if pid.startswith("_") or not isinstance(p, dict) or p.get("removed") or not str(p.get("task") or "").strip():
            continue
        why = _steps.prompt_drift(pid, p, root=root)
        if not why:
            continue
        if _state.post_state(p) in ("idle", "running"):
            open_.append(why)
        else:
            old += 1
    for why in open_:
        issues.append("prompt differs from its post: " + why)
    lines.append("prompts: %s%s" % ("%d differ from their open step's post" % len(open_) if open_ else "ok (each open step's prompt says its post's task)",
                                   "; %d finished step(s) were told a task their post no longer says (history, kept)" % old if old else ""))


def _is_card_blocked(doc, posts):
    """Return True if doc declares blocked_by items that are not yet done in posts."""
    raw = doc.get("blocked_by")
    if not raw:
        return False
    items = [raw] if isinstance(raw, str) else (list(raw) if isinstance(raw, (list, tuple)) else [])
    for b in items:
        s = str(b or "").strip()
        if not s:
            continue
        ref = posts.get(s)
        if not ref:
            # Also match by part id (case-insensitive)
            sl = s.lower()
            ref = next((p for p in posts.values() if str(p.get("part") or "").strip().lower() == sl), None)
        if ref is None or not _state.is_closed(ref):
            return True
    return False


def post_person(d):
    """The person a post is for: `for` (the menu on the page, the queue, MCP); `assignee` and `assigned_to` are its old names."""
    return str(d.get("for") or d.get("assignee") or d.get("assigned_to") or "").strip()


def queue_cards(m, runner=None, for_owner=None, db_path=None, unblocked_only=False):
    """List open cards and planned/in-progress train steps attributed to a runner or person/role from SQLite, live server, or mirror."""
    rf = (runner or "").strip().lower()
    ff = (for_owner or "").strip().lower()
    posts = {}
    db = db_path or os.path.join(K("ROOT"), ".kit", "board_data", "board.db")
    has_local_db = os.path.isfile(db)
    has_mirror_dir = bool(m) and os.path.isdir(os.path.join(m, "board", "posts"))
    # In a worktree with no local board.db and no checked-out mirror dir, prefer the live board server when reachable,
    # then fall back to _load_board_docs (which reads local SQLite -> mirror worktree -> git board-mirror).
    if db_path is None and not has_local_db and not has_mirror_dir and os.path.isfile(os.path.join(K("ROOT"), ".kit", "config.json")):
        try:
            r = _config_sync._board_request(_config_sync._resolve_board_url(os.environ.get("KIT_BOARD_URL") or _posts._kit_config().get("board_url")), "db/posts?limit=5000", token=_config_sync._resolve_board_token(None))
            posts = {d["id"]: d.get("data") or {} for d in r.get("docs") or [] if not str(d.get("id") or "").startswith("_")}
        except Exception:
            posts = {}
    if not posts:
        loaded_posts, _ = _compact._load_board_docs(m, db_path=db_path)
        posts = {did: doc for did, doc in loaded_posts.items() if not str(did).startswith("_")}
        trains_doc = loaded_posts.get("_trains")
    else:
        trains_doc = None
    # Inherit runner from _trains rows if a step post omits it
    train_runners = {}
    if isinstance(trains_doc, dict):
        for trow in trains_doc.get("rows") or []:
            if isinstance(trow, dict) and trow.get("post") and trow.get("runner"):
                train_runners[str(trow["post"]).strip()] = str(trow["runner"]).strip()
    rows = []
    for pid, d in posts.items():
        if d.get("removed") or _state.is_closed(d):
            continue
        if unblocked_only and _is_card_blocked(d, posts):
            continue
        pr = str(d.get("runner") or train_runners.get(pid) or "").strip()
        pf = post_person(d)
        if rf and pr.lower() != rf:
            continue
        if ff and pf.lower() != ff:
            continue
        if not rf and not ff and not pr and not pf:
            continue
        prio = int(d.get("priority") or 3)
        col = str(d.get("column") or "todo")
        st = _state.parse_status(d).raw          # B3: status through state.py (the raw text, shown)
        train = str(d.get("train") or "").strip()
        part = str(d.get("part") or "").strip()
        rows.append((prio, pid, pr, pf, col, st, train, part, str(d.get("title") or "(untitled)"), str(d.get("body") or ""),
                     _steps.step_where(d) if pr else ""))
    rows.sort(key=lambda x: (x[0], x[1]))
    if not rows:
        who = ("runner=%s" % runner if runner else "") + (" for=%s" % for_owner if for_owner else "")
        return "queue%s: 0 open cards" % ((" (" + who.strip() + ")") if who.strip() else "")
    out = []
    for prio, pid, pr, pf, col, st, train, part, title, body, where in rows:
        tags = []
        if pr:
            tags.append("@" + pr)
        if pf:
            tags.append("for:" + pf)
        if train:
            tags.append("train:" + train + ("/" + part if part else ""))
        elif part:
            tags.append(part)
        col_label = "%s/%s" % (col, st) if (train and st) else col
        first = body.strip().splitlines()[0][:100] if body.strip() else ""
        out.append("P%d [%s] %s (%s) — %s%s" % (prio, col_label, pid, " ".join(tags) or "unassigned", title, (" | " + first) if first else ""))
        if where:                                  # CL54: a card a platform started by hand works from says where first
            out.append("    where: " + where)
    return "\n".join(out) + "\n(%d card%s)" % (len(rows), "" if len(rows) == 1 else "s")


_AWAIT_POINT = re.compile(r"^- \[([^\]]+)\]")
_SETTLED = re.compile(r"^(done|closed|archived|finished|merged|completed?|shipped|nothing|none|obsolete|abandoned|"
                      r"superseded|dropped)\b", re.I)


def _awaits_points(text):
    """Split an awaits file into blocks [workstream | None | False, [lines]]: a point is its `- ` line and the indented
    lines under it (None: no [workstream] tag); False marks any other line, as a project's own checker reads it (O4:
    the layout came from Harmonize's; nothing here is Harmonize's)."""
    blocks, cur = [], None
    for ln in text.split("\n"):
        if ln.startswith("- "):
            m = _AWAIT_POINT.match(ln)
            cur = [m.group(1) if m else None, [ln]]
            blocks.append(cur)
        elif ln.startswith("  ") and cur is not None:
            cur[1].append(ln)
        else:
            cur = None
            blocks.append([False, [ln]])
    return blocks


def _next_step(text):
    """A state's next step: a project's `## Next step` section (its first line), else the kit's `Next:` line."""
    lines = text.split("\n")
    for i, ln in enumerate(lines):
        if ln.strip().lower().startswith("## next step"):
            for x in lines[i + 1:]:
                if x.startswith("## "):
                    break
                if x.strip():
                    return x.strip()
            return ""
    for ln in lines:
        if ln.strip().lower().startswith("next:"):
            return ln.strip()[5:].strip()
    return ""


def _settled(step):
    return bool(_SETTLED.match(re.sub(r"^[\s>*_`\-–—:]+", "", step or "")))


def _memory_checker(base, cfg_kit, root):
    """O4: the project's OWN memory checker, run on `root`: `kit.memory_check` in its config (a command; {root} becomes
    the tree to check; the way to name one, README "Your own memory checker"), else a story/memory skill's
    scripts/check.py when the project has one; None when it has neither: then nothing is run. The kit ships no checker."""
    import shlex
    cmd = cfg_kit.get("memory_check")
    if cmd:
        return [a.replace("{root}", root) for a in (shlex.split(cmd) if isinstance(cmd, str) else list(cmd))]
    for rt in (".claude", ".agents", ".agent"):
        for sk in ("story", "memory"):
            p = os.path.join(rt, "skills", sk, "scripts", "check.py")
            if os.path.isfile(os.path.join(base, p)):
                return [sys.executable, "-I", os.path.join(root, p), root]
    return None


def _shadow_tree(base, rel_m, tmp):
    """A copy of the repo at `tmp` for the checker: the memory dir copied, every other entry a symlink to the real one,
    so the plan is checked against the real files without touching them."""
    parts = os.path.normpath(rel_m).split(os.sep)
    src, dst = base, tmp
    for i, part in enumerate(parts):
        for e in os.listdir(src):
            if e != part:
                os.symlink(os.path.join(src, e), os.path.join(dst, e))
        src, dst = os.path.join(src, part), os.path.join(dst, part)
        if i == len(parts) - 1:
            shutil.copytree(src, dst, symlinks=True)
        else:
            os.makedirs(dst)


def _apply_compaction(mdir, ops):
    for op in ops:
        if op[0] == "move":
            os.makedirs(os.path.dirname(os.path.join(mdir, op[2])), exist_ok=True)
            os.replace(os.path.join(mdir, op[1]), os.path.join(mdir, op[2]))
        elif op[0] == "write":
            os.makedirs(os.path.dirname(os.path.join(mdir, op[1])), exist_ok=True)
            with open(os.path.join(mdir, op[1]), "w", encoding="utf-8") as fh:
                fh.write(op[2])


