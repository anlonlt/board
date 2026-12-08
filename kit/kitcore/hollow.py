"""kitcore.hollow (P3.1d restores CL87, deleted by P3.1a): which tests a run printed (`test_results`) and which of the
passing ones prove nothing (`hollow_tests`): a `pass` body, only constant assertions, or nothing of the project touched.
`done`'s check 5 reads the step's own check output with them (`_done.check_can_fail`)."""
import os
import re
import sys

_UT_HEAD = re.compile(r"^(test\w*) \(([\w.]+)\)", re.M)                          # unittest -v
_UT_BAD = re.compile(r"^(?:FAIL|ERROR|UNEXPECTED SUCCESS): (test\w*) \(([\w.]+)\)", re.M)
_UT_STATUS = re.compile(r" \.\.\. (ok|FAIL|ERROR|skipped|expected failure|unexpected success)\b|^(ok|FAIL|ERROR)$", re.M)
_PY_TEST = re.compile(r"^(\S+?\.py)::(?:([\w:]+)::)?(test\w*)(?:\[[^\]\n]*\])? (PASSED|FAILED|ERROR|SKIPPED|XFAIL|XPASS)\b", re.M)
_TAP = re.compile(r"^\s*(not ok|ok) \d+ - (.+?)(?:\s+#\s*(SKIP|TODO)\b.*)?$", re.M)   # node --test, TAP


def test_results(text):
    """{test id: {name, where, result: pass|fail|skip}} of the tests a run printed (unittest -v, pytest -v, TAP): only
    tests a runner reports as run count; a name in a comment, a docstring or a data literal is never printed as one."""
    text = str(text or "")
    out = {}

    def put(key, name, where, status):
        old = out.get(key)
        if old and (old["result"] == "fail" or status == "skip"):
            return                                            # run twice: a failure anywhere stays a failure
        out[key] = {"name": name, "where": where, "result": status}

    heads = list(_UT_HEAD.finditer(text))
    for i, m in enumerate(heads):
        name, dotted = m.group(1), m.group(2)
        key = dotted if dotted.endswith("." + name) else dotted + "." + name
        seg = text[m.end(): heads[i + 1].start() if i + 1 < len(heads) else len(text)]
        st = _UT_STATUS.search(seg)
        word = (st.group(1) or st.group(2)) if st else ""
        put(key, name, key, "pass" if word == "ok" else "skip" if word in ("skipped", "expected failure") else "fail")
    for m in _UT_BAD.finditer(text):
        name, dotted = m.group(1), m.group(2)
        key = dotted if dotted.endswith("." + name) else dotted + "." + name
        put(key, name, key, "fail")
    for m in _PY_TEST.finditer(text):
        key = "::".join(x for x in m.groups()[:3] if x)
        st = m.group(4)
        put(key, m.group(3), key, "pass" if st == "PASSED" else "skip" if st in ("SKIPPED", "XFAIL") else "fail")
    for m in _TAP.finditer(text):
        name = m.group(2).strip()
        put("tap:" + name, name, "", "skip" if m.group(3) else "pass" if m.group(1) == "ok" else "fail")
    return out


def _carries(name, cid):
    return bool(re.search(r"(?<![A-Za-z0-9])%s(?![A-Za-z0-9])" % re.escape(cid), name))


def _stress_of(name, cid):
    return bool(re.search(r"(?<![A-Za-z0-9])(?i:stress)[_\s-]*%s(?![A-Za-z0-9])" % re.escape(cid), name))


def _test_files(root):
    out = []
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if not d.startswith(".") and d not in ("node_modules", "__pycache__")]
        out += [os.path.relpath(os.path.join(dp, f), root).replace(os.sep, "/") for f in fns if f.endswith(".py")]
    return out


def _hollow_why(fn):
    """Why a test function proves nothing (a `pass` body, only constant assertions), or ""."""
    import ast
    body = list(fn.body)
    if body and isinstance(body[0], ast.Expr) and isinstance(getattr(body[0], "value", None), ast.Constant):
        body = body[1:]                                          # its docstring
    const = lambda n: isinstance(n, ast.Constant)                # noqa: E731
    empty = lambda s: isinstance(s, ast.Pass) or (isinstance(s, ast.Expr) and const(s.value))  # noqa: E731
    if all(empty(s) for s in body):
        return "a `pass` body"

    def const_assert(s):
        if isinstance(s, ast.Assert):
            return const(s.test)
        if isinstance(s, ast.Expr) and isinstance(s.value, ast.Call):
            f = s.value.func
            n = f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""
            return n.lower().startswith("assert") and all(const(a) for a in s.value.args) and all(const(k.value) for k in s.value.keywords)
        return empty(s)
    if all(const_assert(s) for s in body):
        return "only constant assertions (`assert True`): it restates the task and tests nothing"
    if not _touches_project(fn):
        return ("it touches nothing of the project (only constants, builtins, the standard library and its own file): "
                "it would pass whatever the code does")
    return ""


# CL87: what a test can name without reaching the project's code (review CR-train-reviews-4's probe: a file exists,
# `x = True; assert x`, a letter in the file's name). unittest's own methods on self are its asserts and plumbing.
_TEST_PLUMBING = {"self", "cls", "__file__", "__name__"}
_UNITTEST_SELF = re.compile(r"^(?:assert\w*|fail\w*|skipTest|subTest|addCleanup|maxDiff|id|shortDescription)$")


def _touches_project(fn):
    """CL87: True when the test function reaches something that is not a builtin, a standard-library module or its
    own locals: a project module or helper, a fixture, a method of its own test class."""
    import ast
    import builtins
    std = set(getattr(sys, "stdlib_module_names", ())) | set(sys.builtin_module_names) | {"unittest", "mock"}
    local = {a.arg for a in fn.args.args + fn.args.kwonlyargs}
    for n in ast.walk(fn):
        if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store):
            local.add(n.id)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            mod = (getattr(n, "module", None) or "").split(".")[0]
            for al in n.names:
                if (mod or al.name.split(".")[0]) not in std:
                    return True                                  # imports the project inside the test
                local.add((al.asname or al.name).split(".")[0])
        elif isinstance(n, (ast.ExceptHandler,)) and n.name:
            local.add(n.name)
    for n in ast.walk(fn):
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in ("self", "cls"):
            if not _UNITTEST_SELF.match(n.attr):
                return True                                      # its class's own helper or fixture
        elif isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load):
            if n.id in local or n.id in _TEST_PLUMBING or n.id in std or hasattr(builtins, n.id):
                continue
            return True                                          # a module-level name: the project, a helper, a constant
    return False


def hollow_tests(results, root):
    """{test id: why} of the Python tests among `results` that passed but prove nothing, found by their module path."""
    import ast
    files, parsed, out = None, {}, {}
    for key, r in results.items():
        if key.startswith("tap:") or r["result"] != "pass":
            continue
        if "::" in key:
            parts = key.split("::")
            cands, cls = [parts[0]], (parts[1] if len(parts) > 2 else None)
        else:
            files = files if files is not None else _test_files(root)
            parts, cands, cls = key.split("."), [], None
            for k in range(len(parts) - 1, 0, -1):
                rel = "/".join(parts[:k]) + ".py"
                hit = [f for f in files if f == rel or f.endswith("/" + rel)]
                if hit:
                    cands, cls = hit, (parts[k] if k < len(parts) - 1 else None)
                    break
        for rel in cands:
            if rel not in parsed:
                try:
                    with open(os.path.join(root, rel), encoding="utf-8") as fh:
                        parsed[rel] = ast.parse(fh.read())
                except (OSError, SyntaxError, ValueError):
                    parsed[rel] = None
            tree = parsed[rel]
            if tree is None:
                continue
            scope = tree.body
            if cls:
                scope = next((n.body for n in ast.walk(tree) if isinstance(n, ast.ClassDef) and n.name == cls), [])
            fn = next((n for n in scope if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name == r["name"]), None)
            if fn is not None:
                why = _hollow_why(fn)
                if why:
                    out[key] = why
                break
    return out
