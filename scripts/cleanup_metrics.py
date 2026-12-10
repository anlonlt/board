#!/usr/bin/env python3
"""Read-only baseline and progress metrics for the kit cleanup (P0.1).

Prints one JSON line with:
  at, commit, kit_py_lines, kitcore_lines, hook_scripts, hook_rows,
  done_checks, status_functions, resume_bytes, resume_unread (CA2: a resume that read no board), refusals_per_step,
  red_posts_open, templates, tests, test_seconds.
"""
import argparse
import ast
import glob
import json
import os
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# Appendix D status and "landed" functions tracked across P0..P4 (updated in P1.3).
STATUS_FUNCTION_NAMES = (
    "_status_rank", "_is_card_done", "_step_open", "_open_step", "step_state",
    "step_box", "post_state", "is_complete", "is_step", "proved",
    "merged_branches", "step_facts", "landed_stamp_true", "own_on_trunk",
    "own_off_trunk", "stamp_holds_own", "stamp_fact", "integrated_commit",
    "landed_open", "own_landed", "landed_on_trunk", "integration_state",
    "_on_trunk", "own_work", "trunk_fact", "post_fact", "_landed",
    "status", "is_closed", "view", "landed", "stalled",
)

RESUME_ROLES = ("orchestrator", "part", "clerk", "review")
FIXED_TEST_WORDS = ("cleanup_metrics", "no_emoji", "kit_cards")


def _line_count(path):
    if not os.path.isfile(path):
        return 0
    with open(path, encoding="utf-8", errors="replace") as fh:
        return sum(1 for _ in fh)


def _kitcore_lines(root):
    total = 0
    for p in sorted(glob.glob(os.path.join(root, "kit", "kitcore", "*.py"))):
        total += _line_count(p)
    return total


def _hook_counts(root):
    hooks_dir = os.path.join(root, "kit", "hooks")
    scripts = [
        p for p in glob.glob(os.path.join(hooks_dir, "*.py"))
        if os.path.basename(p) not in ("guard_rules.py", "sessions.py", "observe_rules.py", "test_hooks.py", "__init__.py")   # libraries, not hooks
        and not os.path.basename(p).startswith("test_")
    ]
    rows = 0
    hook_py = os.path.join(root, "kit", "hook.py")
    if os.path.isfile(hook_py):
        try:
            tree = ast.parse(open(hook_py, encoding="utf-8").read())
            for node in tree.body:
                if isinstance(node, ast.Assign):
                    for t in node.targets:
                        if isinstance(t, ast.Name) and t.id == "TABLE" and isinstance(node.value, (ast.List, ast.Tuple)):
                            rows = len(node.value.elts)
        except (OSError, SyntaxError):
            pass
    return len(scripts), rows


def _done_checks(root):
    """Count distinct error-producing checks in done() (kit/kitcore/_done.py, landing.py or scripts/kit.py)."""
    candidates = [
        os.path.join(root, "kit", "kitcore", "_done.py"),
        os.path.join(root, "kit", "kitcore", "landing.py"),
        os.path.join(root, "scripts", "kit.py"),
    ]
    for path in candidates:
        if not os.path.isfile(path):
            continue
        try:
            tree = ast.parse(open(path, encoding="utf-8").read())
        except (OSError, SyntaxError):
            continue
        for node in tree.body:
            if isinstance(node, ast.FunctionDef) and node.name == "done":
                count = 0
                for sub in ast.walk(node):
                    if isinstance(sub, ast.AugAssign) and isinstance(sub.target, ast.Name) and sub.target.id == "err":
                        count += 1
                    elif isinstance(sub, ast.Call) and isinstance(sub.func, ast.Attribute):
                        if sub.func.attr in ("append", "extend") and isinstance(sub.func.value, ast.Name) and sub.func.value.id == "err":
                            count += 1
                    elif isinstance(sub, ast.Assign):
                        for t in sub.targets:
                            if isinstance(t, ast.Tuple) and any(isinstance(e, ast.Name) and e.id == "err" for e in t.elts):
                                count += 1
                return count
    return 0


def _status_functions(root):
    """Count definitions of Appendix D status/landed functions across kit/ and scripts/."""
    targets = set(STATUS_FUNCTION_NAMES)
    files = (
        glob.glob(os.path.join(root, "scripts", "kit.py"))
        + glob.glob(os.path.join(root, "kit", "*.py"))
        + glob.glob(os.path.join(root, "kit", "kitcore", "*.py"))
        + glob.glob(os.path.join(root, "kit", "board", "*.py"))
        + glob.glob(os.path.join(root, "kit", "hooks", "*.py"))
    )
    found = 0
    for path in files:
        if os.path.basename(path).startswith("test_"):
            continue
        try:
            tree = ast.parse(open(path, encoding="utf-8").read())
        except (OSError, SyntaxError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef) and node.name in targets:
                found += 1
    return found


def _resume_bytes(root, unread=None):
    """{role: bytes of `resume --role <role>`}. CA2 (command audit 2026-12-10 § 2): a resume that did not read a board
    (its refusal, exit not 0) is no measure of resume: None, and `unread` gets {role: why}."""
    kit_py = os.path.join(root, "scripts", "kit.py")
    out = {}
    unread = {} if unread is None else unread
    if not os.path.isfile(kit_py):
        return {r: 0 for r in RESUME_ROLES}
    env = dict(os.environ, KIT_ROLE="owner")
    with tempfile.TemporaryDirectory(prefix="kit-metrics-") as tmp:
        for role in RESUME_ROLES:
            dest = os.path.join(tmp, f"resume-{role}.txt")
            try:
                proc = subprocess.run(
                    [sys.executable, "-I", kit_py, "resume", "--role", role],
                    cwd=root, env=env, capture_output=True, timeout=30,
                )
                if proc.returncode != 0:
                    out[role] = None
                    unread[role] = "resume exit %d: %s" % (proc.returncode, (proc.stdout or proc.stderr or b"").decode(
                        "utf-8", "replace").strip().splitlines()[:1])
                    continue
                with open(dest, "wb") as fh:
                    fh.write(proc.stdout or b"")
                out[role] = os.path.getsize(dest)
            except (OSError, subprocess.SubprocessError):
                out[role] = -1
    return out


def _percentile(vals, pct):
    if not vals:
        return 0.0
    s = sorted(vals)
    idx = (len(s) - 1) * pct
    lo = int(idx)
    hi = min(lo + 1, len(s) - 1)
    frac = idx - lo
    return round(s[lo] * (1.0 - frac) + s[hi] * frac, 2)


def _refusals_per_step(root):
    totals = []
    for path in sorted(glob.glob(os.path.join(root, ".board", "memory", "redo", "*.jsonl"))):
        step_total = 0
        try:
            with open(path, encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    step_total += int(row.get("refusals") or 0)
        except OSError:
            continue
        totals.append(step_total)
    return {"steps": len(totals), "median": _percentile(totals, 0.5), "p90": _percentile(totals, 0.9)}


def _is_closed_status(st):
    s = str(st or "").strip().lower()
    return any(s.startswith(p) for p in ("done", "closed", "complete", "archived", "superseded", "dropped"))


def _red_posts_open(root):
    posts = []
    # Prefer local mirror folder if present, else read origin/board-mirror or board-mirror git ref.
    cfg_path = os.path.join(root, ".kit", "config.json")
    mirror_dir = None
    if os.path.isfile(cfg_path):
        try:
            cfg = json.load(open(cfg_path, encoding="utf-8"))
            mp = (cfg.get("mirror") or {}).get("path")
            if mp:
                cand = os.path.normpath(os.path.join(root, mp, "board", "posts"))
                if os.path.isdir(cand):
                    mirror_dir = cand
        except (OSError, ValueError):
            pass
    if mirror_dir:
        for f in glob.glob(os.path.join(mirror_dir, "*.json")):
            try:
                posts.append((os.path.basename(f)[:-5], json.load(open(f, encoding="utf-8"))))
            except (OSError, ValueError):
                pass
    else:
        for ref in ("origin/board-mirror", "board-mirror"):
            p = subprocess.run(
                ["git", "-C", root, "ls-tree", "-r", "--name-only", ref, "board/posts"],
                capture_output=True, text=True,
            )
            if p.returncode != 0 or not p.stdout.strip():
                continue
            rels = [r for r in p.stdout.splitlines() if r.endswith(".json")]
            if not rels:
                break
            batch_in = "".join(f"{ref}:{r}\n" for r in rels).encode("utf-8")
            cat = subprocess.run(
                ["git", "-C", root, "cat-file", "--batch"],
                input=batch_in, capture_output=True,
            )
            if cat.returncode == 0:
                buf = cat.stdout
                pos = 0
                n = len(buf)
                idx = 0
                while pos < n and idx < len(rels):
                    nl = buf.find(b"\n", pos)
                    if nl < 0:
                        break
                    hdr = buf[pos:nl].decode("utf-8", "replace").split()
                    pos = nl + 1
                    pid = os.path.basename(rels[idx])[:-5]
                    idx += 1
                    if len(hdr) >= 3 and hdr[1] == "blob":
                        sz = int(hdr[2])
                        body = buf[pos:pos + sz]
                        pos += sz + 1
                        try:
                            posts.append((pid, json.loads(body.decode("utf-8", "replace"))))
                        except ValueError:
                            pass
            break
    open_red = 0
    for pid, post in posts:
        if not isinstance(post, dict) or post.get("removed"):
            continue
        pid = str(post.get("id") or pid)
        col = str(post.get("column") or "").lower()
        if post.get("red_on_main") or pid.startswith("red-"):
            if col != "done" and not _is_closed_status(post.get("status")):
                open_red += 1
    return open_red


def _test_count(root):
    pats = [
        os.path.join(root, "tests", "test_*.py"),
        os.path.join(root, "tests", "test_*.js"),
        os.path.join(root, "kit", "**", "test_*.py"),
        os.path.join(root, "kit", "**", "test_*.js"),
        os.path.join(root, "scripts", "test_*.py"),
        os.path.join(root, "test_*.py"),
    ]
    seen = set()
    for pat in pats:
        for p in glob.glob(pat, recursive=True):
            seen.add(os.path.abspath(p))
    return len(seen)


def _test_seconds(root, words=FIXED_TEST_WORDS):
    runner = os.path.join(root, "scripts", "run_all_tests.py")
    if not os.path.isfile(runner):
        return None
    t0 = time.monotonic()
    try:
        subprocess.run(
            [sys.executable, runner, "--keep-going", "--fresh", *words],
            cwd=root, capture_output=True, timeout=120,
        )
    except (OSError, subprocess.SubprocessError):
        return -1.0
    return round(time.monotonic() - t0, 2)


def _git_head(root):
    p = subprocess.run(["git", "-C", root, "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
    return p.stdout.strip() if p.returncode == 0 else "unknown"


def collect(root=ROOT, run_tests=True):
    hooks, hook_rows = _hook_counts(root)
    unread = {}
    sizes = _resume_bytes(root, unread)
    return {
        "at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "commit": _git_head(root),
        "kit_py_lines": _line_count(os.path.join(root, "scripts", "kit.py")),
        "kitcore_lines": _kitcore_lines(root),
        "hook_scripts": hooks,
        "hook_rows": hook_rows,
        "done_checks": _done_checks(root),
        "status_functions": _status_functions(root),
        "resume_bytes": sizes,
        "resume_unread": unread,
        "refusals_per_step": _refusals_per_step(root),
        "red_posts_open": _red_posts_open(root),
        "templates": len(
            set(glob.glob(os.path.join(root, "kit", "templates", "*.md")))
            | set(glob.glob(os.path.join(root, "kit", "**", "*.template.md"), recursive=True))
        ),
        "tests": _test_count(root),
        "test_words": list(FIXED_TEST_WORDS),
        "test_seconds": _test_seconds(root) if run_tests else None,
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="Print one JSON line of cleanup metrics (read-only).")
    ap.add_argument("--root", default=ROOT, help="Repository root to measure")
    ap.add_argument("--skip-tests", action="store_true", help="Skip timing the fixed scoped test run")
    args = ap.parse_args(argv)
    print(json.dumps(collect(os.path.abspath(args.root), run_tests=not args.skip_tests), sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
