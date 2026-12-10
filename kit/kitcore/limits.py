"""V7b: each account's limits, read from what its platform reports (V7a's probes), one form, saved to git.

V7a measured, 2026-12-10 (fixtures in tests/fixtures/v7a_limits/):
  * Claude Code CLI: the status-line command's input holds `rate_limits` ({five_hour, seven_day}: used_percentage,
    resets_at) once a reply has come; `--output-format stream-json` prints a `rate_limit_event`. No model call for
    the first: `kit.py limits statusline` is that command.
  * Claude Code web: the `rate_limit_event` of the session's events (claude-code-remote `list_events`): only the model
    reads it (CLEANUP-PLAN V7, 2026-12-09).
  * Antigravity CLI: `agy usage --json`, each model group's weekly and 5-hour buckets (remaining_fraction,
    reset_time). No model call: `kit.py limits record --platform agy` runs it.
  * Antigravity web: not probed here (no agy_web on this machine): its chip says "not available".

One form: {platform, account, windows: [{name, used: 0..1, resets_at}], seen_at, source}. The newest reading of an
account goes to `.kit/run/usage/limits/<platform>-<account>.json`; `usage.py push` (at Stop and SessionEnd) carries it
to `limits/` on the `kit-usage` branch, so every clone reads every account with one fetch.
"""
import datetime
import glob
import json
import os
import re
import shutil
import subprocess

from kitcore import common as _common

LIMITS = "limits"
BRANCH = "kit-usage"
LABEL_RX = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")   # a label, never an address: the record is committed


def _iso(v):
    """An epoch (s) or an ISO time -> ISO UTC 'Z', else ''."""
    if v in (None, ""):
        return ""
    if isinstance(v, (int, float)):
        return datetime.datetime.fromtimestamp(float(v), datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return str(v)


def _walk(obj):
    if isinstance(obj, dict):
        yield obj
        for v in obj.values():
            yield from _walk(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _walk(v)


def windows(data):
    """Every shape V7a found -> (windows, source). A shape not known -> ([], "")."""
    found = None
    for d in _walk(data):                                   # Claude: stream-json event, list_events (the newest last)
        uw = (d.get("rate_limit_info") or {}).get("unifiedWindows") if isinstance(d.get("rate_limit_info"), dict) else None
        if isinstance(uw, dict):
            found = uw
    if found is not None:
        return [{"name": k, "used": float(w.get("utilization") or 0), "resets_at": _iso(w.get("resetsAt"))}
                for k, w in sorted(found.items()) if isinstance(w, dict)], "rate_limit_event"
    rl = data.get("rate_limits") if isinstance(data, dict) else None
    if isinstance(rl, dict):                                # Claude Code CLI: the status line's input
        return [{"name": k, "used": float(w.get("used_percentage") or 0) / 100.0, "resets_at": _iso(w.get("resets_at"))}
                for k, w in sorted(rl.items()) if isinstance(w, dict)], "statusline"
    groups = None
    for d in _walk(data):                                   # Antigravity: agy usage --json
        if isinstance(d.get("groups"), list) and any(isinstance(g, dict) and "buckets" in g for g in d["groups"]):
            groups = d["groups"]
    if groups is not None:
        out = []
        for g in groups:
            for b in g.get("buckets") or []:
                if b.get("disabled"):
                    continue
                out.append({"name": "%s %s" % (g.get("name") or "", b.get("window") or b.get("id") or ""),
                            "used": round(1.0 - float(b.get("remaining_fraction") or 0), 4),
                            "resets_at": _iso(b.get("reset_time"))})
        return out, "agy usage"
    return [], ""


def account_label(platform, account=None, cfg=None):
    """The label the reading is saved under: --account, else kit.limits.accounts[platform], else the platform."""
    if not account:
        acc = (((cfg or {}).get("kit") or {}).get("limits") or {}).get("accounts") or {}
        account = acc.get(platform) if isinstance(acc, dict) else None
    label = str(account or platform).strip().lower()
    if not LABEL_RX.match(label):
        raise ValueError("account label %r: lowercase letters, digits, - and _ only (never an email: it is committed)"
                         % label)
    return label


def local_dir(root):
    return os.path.join(root, ".kit", "run", "usage", LIMITS)


def reading(platform, account, data, now=None, source=None):
    w, src = windows(data)
    seen = now or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return {"platform": platform, "account": account, "windows": w, "seen_at": seen, "source": source or src,
            "available": bool(w)}


def record(root, platform, data, account=None, cfg=None, now=None, source=None):
    """One reading saved locally (the next usage push carries it). -> the reading. A shape with no window is not
    saved over a good reading: it is returned with available False."""
    label = account_label(platform, account, cfg)
    r = reading(platform, label, data, now=now, source=source)
    if r["available"]:
        os.makedirs(local_dir(root), exist_ok=True)
        p = os.path.join(local_dir(root), "%s-%s.json" % (platform, label))
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(r, fh, indent=1, sort_keys=True)
        os.replace(tmp, p)
    return r


# signal: agy's own exit decides; the timeout only stops a call that hangs (it answered in under a second, 2026-12-10)
def agy_usage(timeout=60):
    """`agy usage --json`, parsed, or None (no agy here, or it failed)."""
    exe = shutil.which("agy")
    if not exe:
        return None
    try:
        r = subprocess.run([exe, "usage", "--json"], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None
    try:
        return json.loads(r.stdout) if r.returncode == 0 else None
    except ValueError:
        return None


def readings(root, ref="refs/remotes/origin/" + BRANCH):
    """Every account: the branch's and this machine's; the newest seen_at wins. -> {platform-account: reading}."""
    out = {}

    def take(r):
        if isinstance(r, dict) and r.get("platform") and r.get("account"):
            k = "%s-%s" % (r["platform"], r["account"])
            if str(r.get("seen_at") or "") >= str((out.get(k) or {}).get("seen_at") or ""):
                out[k] = r
    ls = _common.git("ls-tree", "--name-only", ref, LIMITS + "/", cwd=root)
    if ls.returncode == 0:
        for name in ls.stdout.split():
            got = _common.git("show", "%s:%s" % (ref, name), cwd=root)
            try:
                take(json.loads(got.stdout))
            except ValueError:
                pass
    for f in sorted(glob.glob(os.path.join(local_dir(root), "*.json"))):
        try:
            take(json.load(open(f, encoding="utf-8")))
        except (OSError, ValueError):
            pass
    return out


def line(r):
    """One account in words: `claude-main: five_hour 42% · seven_day 46%`, or `not available`."""
    if not r.get("windows"):
        return "%s: not available" % r.get("account")
    return "%s: %s" % (r.get("account"), " · ".join("%s %d%%" % (w["name"], round(100 * w["used"])) for w in r["windows"]))


def cli(a, root, cfg=None):
    """`kit.py limits record --platform P [--account A] [--file F] [--push]` | `show [--json]` | `statusline`."""
    import sys
    if a.action == "statusline":                  # Claude Code CLI's status-line command: its input on stdin, one line out
        try:
            data = json.loads(sys.stdin.read() or "{}")
        except ValueError:
            data = {}
        r = record(root, "claude", data, account=a.account, cfg=cfg)
        print(line(r) if r["available"] else "limits: after the first reply")
        return 0
    if a.action == "record":
        if not a.platform:
            print("kit.py limits record: --platform (claude, agy, agy_web, ...)")
            return 2
        try:
            account_label(a.platform, a.account, cfg)
        except ValueError as exc:
            print("kit.py limits record: %s" % exc)
            return 2
        if a.file:
            try:
                data = json.load(sys.stdin if a.file == "-" else open(a.file, encoding="utf-8"))
            except (OSError, ValueError) as exc:
                print("kit.py limits record: %s: %s" % (a.file, exc))
                return 1
        elif a.platform == "agy":
            data = agy_usage()
            if data is None:
                print("kit.py limits record: `agy usage --json` did not answer here (no agy on PATH, or it failed)")
                return 1
        else:
            print("kit.py limits record: --file F (the platform's own report; `-` reads stdin)")
            return 2
        try:
            r = record(root, a.platform, data, account=a.account, cfg=cfg)
        except ValueError as exc:
            print("kit.py limits record: %s" % exc)
            return 2
        if not r["available"]:
            print("%s: not available (no limit window in that report; nothing saved)" % r["account"])
            return 1
        print(line(r))
        if a.push:
            here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            script = next((p for p in (os.path.join(here, "usage.py"), os.path.join(here, "..", "scripts", "usage.py"))
                           if os.path.isfile(p)), None)
            if script:
                import sys as _sys
                subprocess.call([_sys.executable, "-I", script, "push"], cwd=root)
        return 0
    if a.fetch:
        _common.git("fetch", "-q", "origin", "+refs/heads/%s:refs/remotes/origin/%s" % (BRANCH, BRANCH), cwd=root,
                    timeout=120)   # signal: git's own exit decides; the timeout only stops a fetch that hangs
    rs = readings(root)
    if a.json:
        print(json.dumps(rs, indent=1, sort_keys=True))
        return 0
    if not rs:
        print("no account limits recorded yet (`kit.py limits record`)")
    for k in sorted(rs):
        r = rs[k]
        print("- %s (%s, seen %s): %s" % (r["platform"], r.get("source") or "?", r.get("seen_at"), line(r)))
    return 0
