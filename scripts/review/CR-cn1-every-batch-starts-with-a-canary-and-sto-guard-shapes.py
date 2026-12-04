import sys, os
# CR of CN1: which shapes of a claude -p loop the guard refuses. Usage: python3 THIS <dir of kit_guard.py> (e.g. /tmp/review-cn1/kit/hooks)
sys.path.insert(0, sys.argv[1])
import kit_guard as g
cases = [
 ("for", 'for i in 1 2 3 4 5; do claude -p "t $i"; done'),
 ("while-read", 'seq 5 | while read i; do claude -p "t $i" & done'),
 ("xargs-direct", 'seq 5 | xargs -P4 -I{} claude -p "task {}"'),
 ("xargs-sh-c", "seq 5 | xargs -P4 -n1 sh -c 'claude -p \"task $0\"'"),
 ("xargs-bash-c", "ls briefs | xargs -I{} bash -c 'claude -p \"$(cat briefs/{})\"'"),
 ("find-exec", "find briefs -name '*.md' -exec claude -p {} \\\;"),
 ("parallel", "parallel claude -p {} ::: a b c d"),
 ("bash-c-for", "bash -c 'for i in 1 2 3 4; do claude -p x; done'"),
 ("eval", "eval 'for i in 1 2 3 4; do claude -p x; done'"),
 ("4-amp", 'claude -p a & claude -p b & claude -p c & claude -p d'),
 ("3-amp", 'claude -p a & claude -p b & claude -p c'),
 ("script-file", 'bash run_all.sh'),
 ("python-loop", "python3 -c 'import subprocess\nfor i in range(9): subprocess.run([\"claude\",\"-p\",str(i)])'"),
 ("claude-model-p", 'for i in 1 2 3 4; do claude --model haiku -p x; done'),
 ("npx", 'for i in 1 2 3 4; do npx @anthropic-ai/claude-code -p x; done'),
 ("ok-batch", 'python3 -I .kit/kit.py batch run items.json'),
 ("fp-commit", 'git commit -m "refuse for i in 1 2; do claude -p x; done"'),
 ("fp-grep", 'grep -rn "claude -p" scripts | head'),
 ("fp-for-echo", 'for f in a b c d e; do echo claude -p; done'),
 ("fp-single", 'claude -p "one task"'),
 ("fp-for-noclaude", 'for f in *.py; do python3 -m py_compile $f; done && claude -p x'),
 ("bypass-batch-word", 'echo kit.py batch; for i in 1 2 3 4 5; do claude -p x; done'),
 ("bypass-canary-arg", 'for i in 1 2 3 4 5; do claude -p "read canary.py"; done'),
]
for name, c in cases:
    r = g.batch_refusal(c)
    print("%-18s %s" % (name, "REFUSED" if r else "allowed"))
