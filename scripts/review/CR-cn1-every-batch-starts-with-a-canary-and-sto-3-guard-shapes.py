#!/usr/bin/env python3
"""CN1 review 3: feed the branch's guard hook (kit/hooks/kit_guard.py) a Bash PreToolUse, as a session would,
with shapes neither the task nor the two earlier reviews named. Usage: this.py <checkout of cn1>.
Prints each miss; exit 1 when one shape is judged wrongly."""
import json, os, shutil, subprocess, sys, tempfile

REFUSE = [
    "seq 4 | parallel -j4 'claude -p {}'",                    # parallel's usual quoted command
    "parallel -j 4 \"claude -p {}\" ::: a b c d",
    "seq 4 | xargs -P 4 -I % sh -c \"claude -p %\"",
    "seq 4 | xargs -0 -r -P 4 -n 1 claude -p",
    "seq 4 | xargs --max-procs=4 -n 1 claude -p",
    "seq 4 | xargs -P 4 -n 1 -- claude -p",
    "seq 4 | xargs -d '\\n' -P 4 claude -p",
    "seq 4 | xargs -P 4 -n 1 timeout 600 claude -p",
    "seq 4 | xargs -P4 -I{} sudo -u bob claude -p {}",
    "for q in a b c d; do echo \"$q\" | claude -p; done",
    "printf '%s\\n' a b | while IFS= read -r q; do claude -p \"$q\"; done",
    "for i in {1..5}; do claude --model sonnet --print x; done",
    "for i in 1 2 3 4; do claude -p x > out$i & done; wait",
    "claude -p a; claude -p b; claude -p c; claude -p d",
    "for i in 1 2 3 4; do time claude -p x; done",
    r"""find briefs -name '*.md' -exec sh -c 'claude -p "$1"' _ {} \;""",
    "bash -c \"for i in 1 2 3; do claude -p x; done\"",
    "for i in 1 2 3; do agy -p x; done",
    "parallel ::: 'claude -p a' 'claude -p b' 'claude -p c' 'claude -p d'",   # parallel runs its arguments
]
ALLOW = [
    "git commit -m 'guard: refuse for i in 1 2 3 4; do claude -p x; done'",
    "echo 'xargs -P 4 -n 1 claude -p'",
    "parallel -j 4 gzip ::: a.log b.log",
    "seq 4 | xargs -P 4 -n 1 echo",
    "claude -p one && claude -p two",
    "ls | xargs -n1 wc -l",
]

def verdict(hook, cmd, proj):
    payload = {"session_id": "cr3", "hook_event_name": "PreToolUse", "tool_name": "Bash",
               "tool_input": {"command": cmd}, "cwd": proj}
    env = dict(os.environ, CLAUDE_PROJECT_DIR=proj)
    r = subprocess.run([sys.executable, "-I", hook], input=json.dumps(payload), capture_output=True, text=True,
                       env=env, cwd=proj, timeout=60)
    return r.returncode == 2 or '"deny"' in r.stdout

def main():
    root = os.path.abspath(sys.argv[1])
    hook = os.path.join(root, "kit/hooks/kit_guard.py")
    proj = tempfile.mkdtemp(prefix="cr3_guard_")
    misses = 0
    try:
        for want, cmds in ((True, REFUSE), (False, ALLOW)):
            for c in cmds:
                got = verdict(hook, c, proj)
                ok = got == want
                misses += not ok
                print("%s %-8s %s" % ("ok  " if ok else "MISS", "refused" if got else "allowed", c))
    finally:
        shutil.rmtree(proj, ignore_errors=True)        # LF1: a test runs it; it leaves nothing behind
    print("%d misses of %d" % (misses, len(REFUSE) + len(ALLOW)))
    return 1 if misses else 0

if __name__ == "__main__":
    sys.exit(main())
