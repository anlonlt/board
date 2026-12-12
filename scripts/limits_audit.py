#!/usr/bin/env python3
"""MS1: every number in the kit names its measurement; a guessed one is refused.

The owner, 2026-12-04: "Is the principle applied generally to everything? It's been something I've been asking to be
done quite often." This reads the kit's shipped code and its config and lists every limit, threshold and timer with
the source beside it. A source is a comment on the limit's line or in the comment block right above it:

    TRAIN_MAX_STEPS = 12   # measured: <the data it was measured on, and the number found>
    # signal: <what decides instead; the number only backs it up>

What counts as a limit (each kind has its test in tests/test_ms1_measured_limits.py):
  const     a named number: an UPPER_CASE name set to a number (or arithmetic of numbers), at module or class level
  leaf      a number inside an UPPER_CASE dict whose key reads like a limit (DEFAULT_KIT's context_limit_k: 380)
  fallback  a config read's numeric fallback: `.get("wait_minutes", 5)`, `.get("check_timeout_s") or 900`
  param     a function's numeric default for a limit-named parameter: `def check_done(p, body_max=1500)`
  config    a number in .kit/config.json: sourced when it equals a sourced default of the same key, or when
            kit.measured["<dotted path>"] says where it was measured
  timeout   a literal `timeout=N` on a call: the ones already there are a frozen count per file
            (tests/ms1_timeouts_baseline.json); one more without a source is refused
  inline    a bare number an ordering comparison rests on (`if gap < 300`, `picked < total // 3`: anywhere in its
            operands, 2 or more; `==`/`!=` name a shape or a code, not a limit): the ones already there are a frozen count per file (tests/ms1_inline_baseline.json); one more
            without a source is refused (the owner, 2026-12-12: a guessed "half" passed the lint)
Not read (said, not hidden): a number outside a comparison (a `[:120]` cut, an argument).

    python3 scripts/limits_audit.py            # the inventory, each limit with its source
    python3 scripts/limits_audit.py --check    # exit 1 naming each unsourced or guessed limit
    python3 scripts/limits_audit.py --json
"""
import ast
import io
import json
import os
import re
import subprocess
import sys
import tokenize

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASELINE = os.path.join("tests", "ms1_timeouts_baseline.json")
INLINE_BASELINE = os.path.join("tests", "ms1_inline_baseline.json")
# Not shipped and not run by the kit: one-off measuring tools and reviews (their numbers measure, they decide nothing).
EXTRA = ("install.py", "scripts/run_all_tests.py", "scripts/limits_audit.py", "scripts/measure_limits.py")
INSTALLED = (".kit/", ".claude/", ".agents/")

TAG_RX = re.compile(r"#.*?\b(measured|signal):\s*(.*)$")
CONST_RX = re.compile(r"^_?[A-Z][A-Z0-9_]*$")
LIMIT_KEY = re.compile(r"(max|min|limit|timeout|_s$|seconds|minutes|hours|days|every|ttl|keep|bytes|chars|_k$|wait|"
                       r"age|overlap|submissions|idle)", re.I)
# A source names the data it was measured on: one of these words, and a number.
DATA_WORDS = re.compile(r"(board|post|comment|git|commit|branch|ledger|usage|session|transcript|harmonize|redo|"
                        r"suite|run|api|artifact|live|device|log|owner|step|train|incident|merge|test|hook|turn|"
                        r"repo|refus|measured on|machine|rss|token|resume|queue|review|memory|page)", re.I)
GUESS_WORDS = re.compile(r"\b(guess\w*|arbitrar\w*|tbd|todo|fixme|placeholder|unmeasured|picked|for now|"
                         r"should be fine|seems? (fine|ok|right)|roughly|probably)\b", re.I)
# signal: a source is judged by the data it names and the number it holds; 20 characters only refuses an empty tag
MIN_SOURCE = 20
NOT_LIMIT = re.compile(r"(SCHEMA|VERSION)$")   # a format's version number: it names a format, it limits nothing


def _read(path):
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def judge(tag, text):
    """(ok, why) for one source: `measured:` names data and a number; `signal:` names what decides; no guess."""
    t = " ".join(str(text or "").split())
    if not tag:
        return False, "no `measured:` or `signal:` source beside it"
    g = GUESS_WORDS.search(t)
    if g:
        return False, "the source says %r: a guess is not a measurement" % g.group(0)
    if len(t) < MIN_SOURCE:
        return False, "the %s source is %d characters: name the data and what was found" % (tag, len(t))
    if tag == "measured":
        if not re.search(r"\d", t):
            return False, "the measured source holds no number: say what the data showed"
        if not DATA_WORDS.search(t):
            return False, "the measured source names no data (the board, git, the usage ledger, a session, a run...)"
    return True, ""


def shipped_files(root=ROOT):
    """The kit's code: every source file under scripts/ or kit/ the install copies (a file of that name is installed
    under .kit/ .claude/ .agents/),
    plus install.py and the test runner. Tests are not limits of the kit."""
    fs = subprocess.run(["git", "ls-files", "*.py"], cwd=root, capture_output=True, text=True).stdout.split()
    if not fs:      # a copy with no git (a test fixture): every .py under it
        fs = [os.path.relpath(os.path.join(d, f), root) for d, _, n in os.walk(root) for f in n if f.endswith(".py")]
    names = {os.path.basename(f) for f in fs if f.startswith(INSTALLED)}
    out = []
    for f in fs:
        if f.startswith(INSTALLED) or f.startswith("tests/") or os.path.basename(f).startswith("test_"):
            continue
        if f in EXTRA or (f.startswith(("scripts/", "kit/")) and os.path.basename(f) in names):
            out.append(f)
    return sorted(set(out))


def _comments(src):
    """{line: comment text} from the tokenizer (a '#' inside a string is not a comment)."""
    out = {}
    try:
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            if tok.type == tokenize.COMMENT:
                out[tok.start[0]] = tok.string
    except (tokenize.TokenError, IndentationError, SyntaxError):
        pass
    return out


def source_at(lines, comments, first, last):
    """The (tag, text) beside a limit spanning lines first..last: a tagged comment on those lines, else in the block
    of comment-only lines right above. The text runs on over the comment lines that follow the tag."""
    def tagged(ln):
        c = comments.get(ln)
        m = TAG_RX.search(c) if c else None
        return m

    def run_on(ln, m):
        text = [m.group(2)]
        k = ln + 1
        while k in comments and lines[k - 1].lstrip().startswith("#") and not TAG_RX.search(comments[k]):
            text.append(comments[k].lstrip("#").strip())
            k += 1
        return m.group(1), " ".join(text)

    for ln in range(first, last + 1):
        m = tagged(ln)
        if m:
            return run_on(ln, m)
    ln = first - 1
    block = []
    while ln >= 1 and lines[ln - 1].lstrip().startswith("#"):
        block.append(ln)
        ln -= 1
    for b in reversed(block):
        m = tagged(b)
        if m:
            return run_on(b, m)
    return None, ""


def _num(node):
    """The number a node holds (a literal, a sign, arithmetic of literals), else None."""
    try:
        if not all(isinstance(n, (ast.Constant, ast.UnaryOp, ast.BinOp, ast.operator, ast.unaryop)) for n in ast.walk(node)):
            return None
        v = ast.literal_eval(node) if not isinstance(node, ast.BinOp) else eval(compile(ast.Expression(node), "", "eval"), {})
    except Exception:
        return None
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _key_of(call):
    if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr == "get" and call.args \
            and isinstance(call.args[0], ast.Constant) and isinstance(call.args[0].value, str):
        return call.args[0].value
    return None


def scan_source(path, src):
    """(limits, timeouts, inline) of one file. A limit: {file, line, kind, name, value, tag, source, ok, why}."""
    tree = ast.parse(src)
    lines = src.splitlines()
    comments = _comments(src)
    found, timeouts, inline = [], [], []

    def add(node, kind, name, value, first=None, last=None):
        first = first or node.lineno
        last = last or getattr(node, "end_lineno", first)
        tag, text = source_at(lines, comments, first, last)
        ok, why = judge(tag, text)
        found.append({"file": path, "line": first, "kind": kind, "name": name, "value": value, "tag": tag,
                      "source": " ".join(text.split()), "ok": ok, "why": why})

    def top_level(body):
        for n in body:
            if isinstance(n, ast.ClassDef):
                top_level(n.body)
            if not isinstance(n, (ast.Assign, ast.AnnAssign)) or n.value is None:
                continue
            tg = n.targets[0] if isinstance(n, ast.Assign) else n.target
            if not (isinstance(tg, ast.Name) and CONST_RX.match(tg.id)) or NOT_LIMIT.search(tg.id):
                continue
            v = _num(n.value)
            if v is not None:
                add(n, "const", tg.id, v)
            elif isinstance(n.value, ast.Dict):
                leaves(n.value, tg.id)

    def leaves(d, prefix):
        for k, v in zip(d.keys, d.values):
            if not (isinstance(k, ast.Constant) and isinstance(k.value, str)):
                continue
            if isinstance(v, ast.Dict):
                leaves(v, prefix + "." + k.value)
                continue
            num = _num(v)
            if num is not None and LIMIT_KEY.search(k.value):
                add(v, "leaf", prefix + "." + k.value, num, first=k.lineno, last=v.end_lineno)

    top_level(tree.body)
    for n in ast.walk(tree):
        if isinstance(n, ast.Call):
            key = _key_of(n)
            if key and len(n.args) == 2 and LIMIT_KEY.search(key):
                v = _num(n.args[1])
                if v not in (None, 0):
                    add(n, "fallback", key, v)
            for kw in n.keywords:
                if kw.arg == "timeout" and _num(kw.value) is not None:
                    tag, text = source_at(lines, comments, kw.value.lineno, kw.value.lineno)
                    timeouts.append({"file": path, "line": kw.value.lineno, "value": _num(kw.value),
                                     "ok": judge(tag, text)[0]})
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            a = n.args
            pos = a.posonlyargs + a.args
            pairs = list(zip(pos[len(pos) - len(a.defaults):], a.defaults)) + \
                [(x, d) for x, d in zip(a.kwonlyargs, a.kw_defaults) if d is not None]
            for arg, d in pairs:
                v = _num(d)
                if v not in (None, 0) and LIMIT_KEY.search(arg.arg):
                    add(d, "param", "%s(%s=)" % (n.name, arg.arg), v, first=n.lineno, last=d.end_lineno)
        elif isinstance(n, ast.BoolOp) and isinstance(n.op, ast.Or) and len(n.values) >= 2:
            v = _num(n.values[-1])
            key = next((_key_of(x) for x in reversed(n.values[:-1]) if _key_of(x)), None)
            if v not in (None, 0) and key and LIMIT_KEY.search(key):
                add(n, "fallback", key, v)
        elif isinstance(n, ast.Compare) and any(isinstance(o, (ast.Lt, ast.LtE, ast.Gt, ast.GtE)) for o in n.ops):
            # a threshold orders (`gap < 300`); `len(parts) == 3` or `code != 409` names a shape or a code, not a limit
            for op in [n.left] + n.comparators:
                for c in ast.walk(op):           # `total // 3` too: a number in an operand's arithmetic
                    if isinstance(c, ast.Constant) and type(c.value) in (int, float) and abs(c.value) >= 2:
                        tag, text = source_at(lines, comments, n.lineno, getattr(n, "end_lineno", n.lineno))
                        inline.append({"file": path, "line": n.lineno, "value": c.value, "ok": judge(tag, text)[0]})
    return found, timeouts, inline


def _leaves(obj, path=()):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _leaves(v, path + (str(k),))
    elif isinstance(obj, (int, float)) and not isinstance(obj, bool):
        yield ".".join(path), obj


def scan_config(cfg, limits, path=".kit/config.json"):
    """Each number in the config: sourced by kit.measured[<path>], or equal to a sourced default of the same key."""
    measured = ((cfg.get("kit") or {}).get("measured") or {}) if isinstance(cfg, dict) else {}
    defaults = {}
    for lim in limits:
        if lim["ok"] and lim["kind"] in ("fallback", "leaf"):
            defaults.setdefault(lim["name"].split(".")[-1], set()).add(lim["value"])
    out = []
    for p, v in _leaves({k: x for k, x in cfg.items()}):
        if p.startswith("kit.measured."):
            continue
        key = p.split(".")[-1]
        if p in measured:
            tag, text = "measured", str(measured[p])
            ok, why = judge(tag, text)
        elif v in defaults.get(key, ()):
            tag, text, ok, why = "default", "equals the kit's sourced default for `%s`" % key, True, ""
        else:
            tag, text = None, ""
            ok, why = False, ("differs from the kit's default (%s): say where %s was measured in kit.measured[%r]"
                              % (", ".join(str(x) for x in sorted(defaults[key])), v, p) if key in defaults else
                              "no sourced default for `%s` and no kit.measured[%r]" % (key, p))
        out.append({"file": path, "line": 0, "kind": "config", "name": p, "value": v, "tag": tag, "source": text,
                    "ok": ok, "why": why})
    return out


COMPARES = ("assertLess", "assertLessEqual", "assertGreater", "assertGreaterEqual")
RESTATE_MIN = 1000   # signal: a restated bar is found by its value matching a named limit; below 1000 values like 3 or 24 match by chance


def restated(root, limits, files=None):
    """A test that holds a size (`len(...)`) against a named limit's number instead of reading it from the code: the
    bar would then live in two places (LR1's 20,000 lived only in two tests). -> [{file, line, name, value, ...}] refused."""
    named = {}
    for x in limits:
        if x["kind"] in ("const", "leaf") and isinstance(x["value"], (int, float)) and x["value"] >= RESTATE_MIN:
            named.setdefault(x["value"], x["name"])
    out = []
    if files is None:
        d = os.path.join(root, "tests")
        files = [os.path.join("tests", f) for f in sorted(os.listdir(d)) if f.endswith(".py")] if os.path.isdir(d) else []
    for f in files:
        try:
            tree = ast.parse(_read(os.path.join(root, f)))
        except (OSError, SyntaxError, UnicodeDecodeError):
            continue
        for n in ast.walk(tree):
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in COMPARES:
                two = n.args[:2]
                sized = any(isinstance(a, ast.Call) and isinstance(a.func, ast.Name) and a.func.id == "len" for a in two)
                for a in two:
                    v = _num(a)
                    if sized and v is not None and v in named:
                        out.append({"file": f, "line": n.lineno, "kind": "restated", "name": named[v], "value": v,
                                    "tag": None, "source": "", "ok": False,
                                    "why": "a test restates %s's number: read it from the code" % named[v]})
    return out


def baseline(root=ROOT, name=BASELINE):
    try:
        return json.loads(_read(os.path.join(root, name)))
    except (OSError, ValueError):
        return {}


def audit(root=ROOT, files=None, config=None):
    """The whole inventory: {limits, timeouts, inline, refused}. `refused` is what --check fails on."""
    limits, timeouts, inline = [], [], {}
    for f in (files if files is not None else shipped_files(root)):
        try:
            src = _read(os.path.join(root, f))
            a, b, c = scan_source(f, src)
        except (OSError, SyntaxError, UnicodeDecodeError):
            continue
        limits += a
        timeouts += b
        inline[f] = sum(1 for x in c if not x["ok"])
    if config is None:
        try:
            config = json.loads(_read(os.path.join(root, ".kit", "config.json")))
        except (OSError, ValueError):
            config = {}
    limits += scan_config(config, limits)
    refused = [x for x in limits if not x["ok"]] + (restated(root, limits) if files is None else [])
    base = baseline(root)
    per = {}
    for t in timeouts:
        if not t["ok"]:
            per[t["file"]] = per.get(t["file"], 0) + 1
    for f, n in sorted(per.items()):
        if n > int(base.get(f, 0)):
            refused.append({"file": f, "line": 0, "kind": "timeout", "name": "timeout=", "value": n, "tag": None,
                            "source": "", "ok": False,
                            "why": "%d literal timeouts with no source, %d before (tests/ms1_timeouts_baseline.json):"
                                   " give the new one a `measured:` or `signal:` source" % (n, int(base.get(f, 0)))})
    ib = baseline(root, INLINE_BASELINE)
    for f, n in sorted(inline.items()):
        if n > int(ib.get(f, 0)):
            refused.append({"file": f, "line": 0, "kind": "inline", "name": "a bare number in a comparison", "value": n,
                            "tag": None, "source": "", "ok": False,
                            "why": "%d bare numbers in comparisons with no source, %d before (%s): name the new one "
                                   "(a sourced UPPER_CASE limit) or give it a `measured:` or `signal:` source" % (
                                       n, int(ib.get(f, 0)), INLINE_BASELINE)})
    return {"limits": limits, "timeouts": timeouts, "unsourced_timeouts": per, "inline": inline, "refused": refused}


def render(rep):
    out = ["# Every limit in the kit, with where its number comes from (MS1)", ""]
    by = {}
    for x in rep["limits"]:
        by.setdefault(x["file"], []).append(x)
    for f in sorted(by):
        out.append("## " + f)
        for x in by[f]:
            where = ("%s:%d " % (f, x["line"])) if x["line"] else ""
            mark = "ok " if x["ok"] else "NO "
            out.append("- %s%s %s = %s [%s] %s%s" % (mark, x["kind"], x["name"], x["value"], where.strip() or "config",
                                                      ("%s: %s" % (x["tag"], x["source"])) if x["tag"] else "",
                                                      ("  <- " + x["why"]) if not x["ok"] else ""))
        out.append("")
    n_t = len(rep["timeouts"])
    n_u = sum(rep["unsourced_timeouts"].values())
    out.append("## Timeouts: %d literal `timeout=` on calls, %d without a source (frozen per file; one more is refused)"
               % (n_t, n_u))
    out.append("## Not read: %d bare numbers inside comparisons (`if gap < 300`), per file: %s" % (
        sum(rep["inline"].values()), ", ".join("%s %d" % (f, n) for f, n in sorted(rep["inline"].items(),
                                                                                    key=lambda kv: -kv[1]) if n)[:600]))
    ok = sum(1 for x in rep["limits"] if x["ok"])
    out.append("")
    out.append("%d limits, %d with a source, %d refused" % (len(rep["limits"]), ok, len(rep["refused"])))
    return "\n".join(out)


def main(argv=None):
    a = list(sys.argv[1:] if argv is None else argv)
    root = ROOT
    if "--root" in a:
        root = a[a.index("--root") + 1]
    rep = audit(root)
    if "--json" in a:
        print(json.dumps(rep, indent=1, default=str))
    elif "--check" in a:
        for x in rep["refused"]:
            print("REFUSED %s:%s %s %s = %s: %s" % (x["file"], x["line"], x["kind"], x["name"], x["value"], x["why"]))
        print("%d limits, %d refused" % (len(rep["limits"]), len(rep["refused"])))
    elif "--freeze-timeouts" in a:
        with open(os.path.join(root, BASELINE), "w") as fh:
            json.dump(rep["unsourced_timeouts"], fh, indent=1, sort_keys=True)
        print("froze %d unsourced timeouts in %s" % (sum(rep["unsourced_timeouts"].values()), BASELINE))
    else:
        print(render(rep))
    return 1 if (rep["refused"] and "--check" in a) else 0


if __name__ == "__main__":
    sys.exit(main())
