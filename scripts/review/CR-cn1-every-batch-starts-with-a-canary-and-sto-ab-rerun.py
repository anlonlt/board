#!/usr/bin/env python3
"""CR of CN1: map_ab on this repo's own key with a fake `claude` (no session spent): an erring runner stops at the
canary; then "fix it and run again" with a sound runner. Prints the sessions spent and which answers keep an error.
Usage: python3 THIS <worktree of the step> <scratch dir>"""
import glob, json, os, stat, subprocess, sys

src, w = sys.argv[1], sys.argv[2]
ERR = '{"type":"result","is_error":true,"subtype":"error_max_turns","duration_ms":100,"usage":{},"result":""}'
OK = ('{"type":"assistant","message":{"content":[{"type":"tool_use","input":{"file_path":"README.md"}}]}}\n'
      '{"type":"result","is_error":false,"duration_ms":100,"usage":{"input_tokens":5},"result":"ANSWER: x"}')


def fake(name, out):
    d = os.path.join(w, "bin_" + name); os.makedirs(d, exist_ok=True)
    p = os.path.join(d, "claude")
    open(p, "w").write("#!/bin/sh\necho x >> %s/calls_%s\ncat <<'J'\n%s\nJ\n" % (w, name, out))
    os.chmod(p, os.stat(p).st_mode | stat.S_IEXEC)
    return d


def calls(name):
    f = os.path.join(w, "calls_" + name)
    return sum(1 for _ in open(f)) if os.path.exists(f) else 0


ab = os.path.join(w, "ab")
subprocess.run([sys.executable, "-I", "scripts/map_ab.py", "plan", ab, "--seed", "8"], cwd=src, check=True)
for name, out in (("err", ERR), ("ok", OK)):
    env = dict(os.environ, PATH=fake(name, out) + os.pathsep + os.environ["PATH"])
    rc = subprocess.run([sys.executable, "-I", "scripts/map_ab.py", "run", ab], cwd=src, env=env,
                        capture_output=True, text=True).returncode
    print("%s runner: exit %d, %d sessions" % (name, rc, calls(name)))
errs = [json.load(open(f)) for f in sorted(glob.glob(os.path.join(ab, "answers", "*.json")))]
print("answers: %d, still with an error after the rerun: %s" % (len(errs), [a["trial"] for a in errs if a["error"]]))
