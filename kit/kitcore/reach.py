"""kitcore.reach (P3.1e restores SW2, deleted with the map in 681f55d00): a part's change reaches what states or routes it.

The owner, 2026-12-04 (train no-sleeping-work): "Nothing a step built sleeps: a change reaches every text, default, flag
and hook that states or feeds it." `done` (check 6, the branch's diff) reads the step's diff against the trunk and
refuses, naming the file to update: (1) a kit.py command or action added and not in the COMMANDS index, or removed
while a guide, template, skill or hook message still names it, and a text the step changed naming a command kit.py
lacks; (2) a platform rule, profile or runtime hook table changed without the capability matrix rows it feeds; (3) a kit
config key added without its one default in install.py's DEFAULT_KIT, a second literal default in the code, or a guide
still naming a changed default or a removed mode. SW2's fourth rule (a new public function anchored by a map module)
went with the map; carte's anchored-diff check (P3.3c) holds its place.
"""
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

from kitcore import common as _common

REACH_TEXT_GLOBS = ("kit/*.md", "kit/*.py", "kit/*.json", "kit/*.sh", "install.py", "README.md", "AGENTS.md",
                    "CLAUDE.md", "docs/*.md", "scripts/*.py", ".claude/*.md")
REACH_GUIDE_GLOBS = ("kit/*.md", "README.md", "AGENTS.md", "CLAUDE.md", "docs/*.md", ".claude/*.md")
REACH_SKIP = ("docs/prompts/", "/vendor/", "docs/KIT-SCRIPTS.md", "docs/cleanup/", "docs/CLEANUP-PLAN.md")   # generated prompts; records keep their history
REACH_WORDS = {"the", "a", "an", "its", "for", "and", "or", "to", "on", "in", "is", "as", "with", "it", "that", "from",
               "prints", "says", "again", "then", "when", "of", "this", "your", "his", "one", "each", "no", "not", "by",
               "at", "be", "has", "runs", "run", "can", "itself", "only", "first", "now", "here", "after", "before",
               "once", "if", "names", "found", "loaded"}
# P3.4b: kit.py's parser is kitcore/cli.py, its argv[0] commands are in kitcore/cli_main.py, its index kitcore/index.py,
# the platform tables kitcore/platform.py, the config modes kitcore/launch.py
REACH_PARSER = ("kit/kitcore/cli.py", ".kit/kitcore/cli.py")
REACH_MAIN = ("kit/kitcore/cli_main.py", ".kit/kitcore/cli_main.py")
REACH_INDEX = ("kit/kitcore/index.py", ".kit/kitcore/index.py")
REACH_KITCORE = ("kit/kitcore/", ".kit/kitcore/")
# CA1: the kit's own sources only: a project's installed copy (.kit/) has no capability matrix to follow it
REACH_TABLES = ("kit/kitcore/platform.py", "kit/kitcore/launch.py")
REACH_HOOK_PY = ("kit/hook.py", ".kit/hook.py")
REACH_MATRIX = "tests/test_platform_matrix.py"         # EXPECTED_PLATFORM_RULES: the capability matrix, row by row
REACH_PROFILES_TEST = "tests/test_pl1_capabilities.py"  # the capability profiles it pins
REACH_DEFAULTS = "install.py"                           # DEFAULT_KIT: each kit config key's one default


def _rgit(root, *a):
    # signal: the call's own exit decides; the timeout only stops a git command on this repo that hangs
    r = _common.git(*a, cwd=root, timeout=120)
    return r.stdout if r.returncode == 0 else None


def _step_base(root, head=None):
    """The commit this step left the trunk at (merge-base of HEAD, or `head`, and the trunk); None when on trunk or missing."""
    trunk = _common.trunk()
    if head is None:
        cur = _rgit(root, "rev-parse", "--abbrev-ref", "HEAD")
        if cur and cur.strip() == trunk:
            return None
    for ref in ("origin/" + trunk, trunk):
        b = _rgit(root, "merge-base", head or "HEAD", ref)
        if b and b.strip():
            return b.strip()
    return None


class _Tree:
    """One side of the diff: a commit (`ref`) or, with ref None, the working tree as it is now."""

    def __init__(self, root, ref):
        self.root, self.ref, self._cache = root, ref, {}

    def read(self, path):
        if path not in self._cache:
            if self.ref is None:
                f = os.path.join(self.root, path)
                try:
                    with open(f, encoding="utf-8", errors="replace") as fh:
                        self._cache[path] = fh.read()
                except OSError:
                    self._cache[path] = None
            else:
                self._cache[path] = _rgit(self.root, "show", "%s:%s" % (self.ref, path))
        return self._cache[path]

    def files(self):
        if self.ref is None:
            out = (_rgit(self.root, "ls-files") or "") + (_rgit(self.root, "ls-files", "--others", "--exclude-standard") or "")
            return sorted({x for x in out.splitlines() if x and os.path.isfile(os.path.join(self.root, x))})
        return sorted(x for x in (_rgit(self.root, "ls-tree", "-r", "--name-only", self.ref) or "").splitlines() if x)


def _reach_match(path, globs):
    return any(fnmatch.fnmatch(path, g) for g in globs) and not any(s in "/" + path for s in REACH_SKIP) \
        and not os.path.basename(path).startswith("test_")


def _reach_changed(root, base, head):
    if head is None:
        out = (_rgit(root, "diff", "--name-only", base) or "") + (_rgit(root, "ls-files", "--others", "--exclude-standard") or "")
    else:
        out = _rgit(root, "diff", "--name-only", base, head) or ""
    return sorted({x for x in out.splitlines() if x})


def parser_commands_src(src):
    """{command: [its actions] or None} of a kit.py's argparse, read from its source (no import: the trunk's copy too).
    An action is a positional `action` with choices, or a subcommand's own subparsers; `argv[0] == "x"` before the
    parser (kit.py usage) counts as a command."""
    import ast
    try:
        tree = ast.parse(src or "")
    except SyntaxError:
        return {}
    nodes = sorted((n for n in ast.walk(tree) if isinstance(n, (ast.Assign, ast.Call, ast.Compare))),
                   key=lambda n: (n.lineno, n.col_offset, 0 if isinstance(n, ast.Assign) else 1))
    top, cmds, subs, cap = set(), {}, {}, {}

    def meth(c, name):
        return isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == name \
            and isinstance(c.func.value, ast.Name)

    def first_str(c):
        return c.args[0].value if c.args and isinstance(c.args[0], ast.Constant) and isinstance(c.args[0].value, str) else None

    alias_of = {}

    def note_aliases(c, name):
        """P3.7: `add_parser("ledger", aliases=["playbook"])`: each alias is the same command."""
        for k in c.keywords:
            if k.arg == "aliases" and isinstance(k.value, (ast.List, ast.Tuple)):
                for e in k.value.elts:
                    if isinstance(e, ast.Constant) and isinstance(e.value, str):
                        alias_of[e.value] = name

    for n in nodes:
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            t, v = n.targets[0].id, n.value
            if meth(v, "add_subparsers"):
                if any(k.arg == "dest" and getattr(k.value, "value", None) == "cmd" for k in v.keywords):
                    top.add(t)
                elif v.func.value.id in cmds:
                    subs[t] = cmds[v.func.value.id]
            elif meth(v, "add_parser") and v.func.value.id in top and first_str(v):
                cmds[t] = first_str(v)
                note_aliases(v, first_str(v))
        elif isinstance(n, ast.Call):
            if meth(n, "add_parser") and first_str(n):
                owner = n.func.value.id
                if owner in top:
                    cap.setdefault(first_str(n), None)
                    note_aliases(n, first_str(n))
                elif owner in subs:
                    cap[subs[owner]] = (cap.get(subs[owner]) or []) + [first_str(n)]
            elif meth(n, "add_argument") and n.func.value.id in cmds and first_str(n) == "action":
                for k in n.keywords:
                    if k.arg == "choices" and isinstance(k.value, (ast.List, ast.Tuple)):
                        cap[cmds[n.func.value.id]] = [e.value for e in k.value.elts if isinstance(e, ast.Constant)]
        elif isinstance(n, ast.Compare) and isinstance(n.left, ast.Subscript) and len(n.comparators) == 1:
            s, c = n.left.slice, n.comparators[0]
            if isinstance(s, ast.Constant) and s.value == 0 and isinstance(c, ast.Constant) and isinstance(c.value, str) \
                    and isinstance(n.left.value, ast.Name) and "argv" in n.left.value.id and re.match(r"^[a-z][\w-]*$", c.value):
                cap.setdefault(c.value, None)
    for a, name in alias_of.items():
        cap[a] = cap.get(name)
    return cap


def _literal_of(src, name):
    """The literal assigned to module-level `name` in `src`, or None."""
    import ast
    try:
        tree = ast.parse(src or "")
    except SyntaxError:
        return None
    for n in tree.body:
        if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in n.targets):
            try:
                return ast.literal_eval(n.value)
            except ValueError:
                return None
    return None


def named_missing_commands(text, cap):
    """[(line number, "kit.py <command> [action]")] that `text` names and `cap` (parser_commands_src) does not have. A word
    after `kit.py` counts only as typed (after `.kit/` or a backtick), never prose that mentions the file."""
    out = []
    for m in re.finditer(r"kit\.py ([a-z][\w-]*)(?: ([a-z][\w-]*))?", text or ""):
        w, act = m.group(1), m.group(2)
        if w in REACH_WORDS:
            continue
        line = text.count("\n", 0, m.start()) + 1
        if w not in cap:
            if text[max(0, m.start() - 5):m.start()] == ".kit/" or text[max(0, m.start() - 1):m.start()] == "`":
                out.append((line, "kit.py " + w))
            continue
        if cap[w] and act and act not in cap[w] and act not in REACH_WORDS:
            out.append((line, "kit.py %s %s" % (w, act)))
    return out


def _indexed(rows, cmd, act=None):
    """`cmd` (and `act`) is in the COMMANDS index: a row's command names the word (as test_cl28_brief reads it)."""
    for row in rows or []:
        if not isinstance(row, (list, tuple)) or len(row) < 3:
            continue
        c, what = str(row[1]), str(row[2])
        if re.search(r"\b%s\b" % re.escape(cmd), c) and (act is None or re.search(r"\b%s\b" % re.escape(act), c + " " + what)):
            return True
    return False


def _first(tree, paths):
    return next((p for p in paths if tree.read(p) is not None), None)


def commands_of(tree):
    """{command: [its actions] or None} of kit.py on one side: its parser (kitcore/cli.py) and the argv[0] commands its
    dispatch takes before the parser (kitcore/cli_main.py: batch, usage)."""
    cap = {}
    for paths in (REACH_PARSER, REACH_MAIN):
        p = _first(tree, paths)
        if p:
            cap.update({k: v for k, v in parser_commands_src(tree.read(p)).items() if k not in cap or v})
    return cap


def reach_commands(old, new, changed):
    """(1) A command or action added is in COMMANDS; one removed is named by no guide, template, skill or hook message;
    a text this step changed names only commands kit.py has."""
    errs = []
    a_cap, b_cap = commands_of(old), commands_of(new)
    if not b_cap:
        return errs
    index = _first(new, REACH_INDEX) or REACH_INDEX[0]
    rows = _literal_of(new.read(index), "COMMANDS") or []
    if a_cap and a_cap != b_cap:
        for c in sorted(set(b_cap) - set(a_cap)):
            if not _indexed(rows, c):
                errs.append("commands: `kit.py %s` is new in kit.py's parser and not in the COMMANDS index: add its row to "
                            "COMMANDS in %s (`kit.py commands %s` must find it)" % (c, index, c))
        for c in sorted(set(b_cap) & set(a_cap)):
            for act in sorted(set(b_cap[c] or []) - set(a_cap[c] or [])):
                if not _indexed(rows, c, act):
                    errs.append("commands: `kit.py %s %s` is a new action and its COMMANDS row does not name it: add `%s` "
                                "to the `kit.py %s` row of COMMANDS in %s" % (c, act, act, c, index))
    gone = {"kit.py " + c for c in set(a_cap) - set(b_cap)}
    gone |= {"kit.py %s %s" % (c, a) for c in set(a_cap) & set(b_cap) for a in set(a_cap[c] or []) - set(b_cap[c] or [])
             if b_cap[c]}
    for f in new.files():
        if not _reach_match(f, REACH_TEXT_GLOBS):
            continue
        mine = f in changed
        if not (gone or mine):
            continue
        for line, hit in sorted(set(named_missing_commands(new.read(f), b_cap))):
            if hit in gone or (mine and f not in REACH_PARSER + REACH_MAIN):
                errs.append("commands: %s:%d names `%s`, which kit.py no longer has%s: update %s" % (
                    f, line, hit, " (this step removed it)" if hit in gone else "", f))
    return errs


_REACH_PROBE = r'''
import importlib.util, json, sys
def load(p, n):
    s = importlib.util.spec_from_file_location(n, p); m = importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
out = {}
if sys.argv[1]:
    sys.path.insert(0, sys.argv[1])
    try:
        import kitcore.platform as P
        for n in ("PLATFORMS", "CAPABILITY_AXES", "PLATFORM_PROFILES", "PLATFORM_RULES"):
            out[n] = getattr(P, n, None)
    except BaseException as e:
        out["error"] = "kitcore/platform.py: %s" % e
    if len(sys.argv) > 3 and sys.argv[3]:
        try:
            import ast
            msrc = open(sys.argv[3], encoding="utf-8").read()
            env = {"sys": sys, "_P": P}
            for n in ast.parse(msrc).body:
                seg = ast.get_source_segment(msrc, n) or ""
                if isinstance(n, (ast.Assign, ast.For)) and "EXPECTED" in seg:
                    exec(compile(ast.Module(body=[n], type_ignores=[]), "<matrix>", "exec"), env)
            out["EXPECTED"] = env.get("EXPECTED_PLATFORM_RULES")
        except BaseException as e:
            out["EXPECTED"] = None
            out["expected_error"] = str(e)[:200]
    try:
        import kitcore.launch as Lm
        out["CONFIG_MODES"] = getattr(Lm, "CONFIG_MODES", None)
    except BaseException as e:
        out["CONFIG_MODES"] = None
if sys.argv[2]:
    try:
        h = load(sys.argv[2], "hook_reach_probe")
        rts = list(getattr(h, "RUNTIMES", ()) or ())
        out["RUNTIMES"] = rts
        out["HOOK_ROWS"] = {rt: [repr(r) for r in h.rows(rt)] for rt in rts} if hasattr(h, "rows") else {}
    except BaseException as e:
        out["error"] = "hook.py: %s" % e
print(json.dumps(out, default=repr))
'''


def _reach_probe(tree, hook_py, tables=True):
    """What the platform tables (kitcore/platform.py, launch.py's CONFIG_MODES) and hook.py's table hold on one side,
    loaded in a process of its own from that side's files."""
    d = tempfile.mkdtemp(prefix="kit-reach-")
    try:
        kc = ""
        if tables:
            kcore = [f for f in tree.files() if f.endswith(".py") and f.startswith(REACH_KITCORE[0])] or \
                [f for f in tree.files() if f.endswith(".py") and f.startswith(REACH_KITCORE[1])]
            if kcore:
                kc = d
                os.makedirs(os.path.join(d, "kitcore"))
                for krel in kcore:
                    ksrc = tree.read(krel)
                    if ksrc is not None and "/" not in krel.split("kitcore/", 1)[1]:
                        with open(os.path.join(d, "kitcore", os.path.basename(krel)), "w", encoding="utf-8") as kfh:
                            kfh.write(ksrc)
        hp = ""
        src = tree.read(hook_py) if hook_py else None
        if src is not None:
            os.makedirs(os.path.join(d, "hook"))
            hp = os.path.join(d, "hook", "hook.py")
            with open(hp, "w", encoding="utf-8") as fh:
                fh.write(src)
        mp = ""
        msrc = tree.read(REACH_MATRIX) if (tables and kc) else None
        if msrc is not None:
            mp = os.path.join(d, "matrix.py")
            with open(mp, "w", encoding="utf-8") as fh:
                fh.write(msrc)
        if not (kc or hp):
            return {}
        r = subprocess.run([sys.executable, "-I", "-c", _REACH_PROBE, kc, hp, mp], capture_output=True, text=True,
                           # signal: the call's own exit decides; the timeout only stops a probe that hangs (an import)
                           timeout=120, cwd=d, env=dict(os.environ, KIT_REACH_PROBE="1"))
        try:
            return json.loads(r.stdout.strip().splitlines()[-1])
        except (ValueError, IndexError):
            return {"error": (r.stderr or "no output").strip()[-200:]}
    finally:
        shutil.rmtree(d, True)


def _expected_rows(src):
    """EXPECTED_PLATFORM_RULES of the matrix test: its module-level EXPECTED assignments run alone."""
    import ast
    try:
        tree = ast.parse(src or "")
    except SyntaxError:
        return None
    env = {}
    for n in tree.body:
        if isinstance(n, ast.Assign) and all(isinstance(t, ast.Name) and "EXPECTED" in t.id for t in n.targets):
            try:
                exec(compile(ast.Module(body=[n], type_ignores=[]), "<matrix>", "exec"), {}, env)   # noqa: S102
            except Exception:                                    # noqa: BLE001
                return None
    return env.get("EXPECTED_PLATFORM_RULES")


def _json_norm(x):
    return json.loads(json.dumps(x, default=repr, sort_keys=True))


def reach_platforms(old, new, changed, hook_py, probes=None):
    """(2) A platform's abilities changed (PLATFORM_RULES, PLATFORM_PROFILES, CAPABILITY_AXES, a runtime's hook table):
    the capability matrix rows they feed follow. (errors, notes)"""
    kit_py = "kit/kitcore/platform.py"
    if not (set(REACH_TABLES) | {hook_py}) & set(changed) or new.read(kit_py) is None:
        return [], []                                    # CA1: only in the kit's own repo, where its matrix lives
    a = (probes or {}).get("old") or _reach_probe(old, hook_py)
    b = (probes or {}).get("new") or _reach_probe(new, hook_py)
    if (probes is not None):
        probes.update(old=a, new=b)
    if a.get("error") or b.get("error"):
        return [], ["capability matrix not compared: %s" % (a.get("error") or b.get("error"))]
    errs = []
    ra, rb = _json_norm(a.get("PLATFORM_RULES") or {}), _json_norm(b.get("PLATFORM_RULES") or {})
    if ra != rb and rb:
        exp = b.get("EXPECTED") if "EXPECTED" in b else _expected_rows(new.read(REACH_MATRIX))
        if exp is None:
            errs.append("capability matrix: PLATFORM_RULES changed and %s has no EXPECTED_PLATFORM_RULES to follow it: "
                        "add the rows there" % REACH_MATRIX)
        else:
            exp = _json_norm(exp)
            for row in sorted(set(ra) | set(rb)):
                if ra.get(row) == rb.get(row):
                    continue
                if row not in rb and row in exp:
                    errs.append("capability matrix: PLATFORM_RULES['%s'] is gone from %s and %s still has its row: remove "
                                "it from EXPECTED_PLATFORM_RULES" % (row, kit_py, REACH_MATRIX))
                elif row in rb and exp.get(row) != rb[row]:
                    diff = [pl for pl in sorted(rb[row]) if (exp.get(row) or {}).get(pl) != rb[row].get(pl)]
                    errs.append("capability matrix: PLATFORM_RULES['%s'] changed in %s (%s) and its row in %s does not "
                                "say so: update EXPECTED_PLATFORM_RULES['%s']" % (
                                    row, kit_py, ", ".join(diff) or "new row", REACH_MATRIX, row))
    pa, pb = _json_norm(a.get("PLATFORM_PROFILES") or {}), _json_norm(b.get("PLATFORM_PROFILES") or {})
    xa, xb = a.get("CAPABILITY_AXES"), b.get("CAPABILITY_AXES")
    if (pa != pb or xa != xb) and pb and REACH_PROFILES_TEST not in changed:
        what = [pl for pl in sorted(set(pa) | set(pb)) if pa.get(pl) != pb.get(pl)]
        errs.append("capability matrix: %s changed in %s (%s) and %s, which pins the profiles, did not: update it" % (
            "CAPABILITY_AXES" if xa != xb else "PLATFORM_PROFILES", kit_py, ", ".join(what) or "axes", REACH_PROFILES_TEST))
    ha, hb = (a.get("RUNTIMES"), a.get("HOOK_ROWS")), (b.get("RUNTIMES"), b.get("HOOK_ROWS"))
    if ha != hb and hb[0] is not None and rb:
        runtime_of = rb.get("hook_runtime") or {}
        if set(hb[0]) != {v for v in runtime_of.values() if v}:
            errs.append("capability matrix: %s's RUNTIMES (%s) and PLATFORM_RULES['hook_runtime'] in %s (%s) differ: "
                        "update the row" % (hook_py, ", ".join(hb[0]), kit_py,
                                            ", ".join(sorted({v for v in runtime_of.values() if v}))))
        for pl, rt in sorted(runtime_of.items()):
            if not rt or pl not in pb:
                continue
            has = bool((hb[1] or {}).get(rt))
            if bool(pb[pl].get("hooks")) != has:
                errs.append("capability matrix: runtime %s now has %s hooks in %s, and PLATFORM_PROFILES['%s']['hooks'] in "
                            "%s still says %s: update the profile (and %s)" % (
                                rt, "its" if has else "no", hook_py, pl, kit_py, pb[pl].get("hooks"), REACH_PROFILES_TEST))
    return errs, []


def _flat(d, pre=()):
    """{("a", "b"): value} of a nested dict; a dict is also its own key (so a read of `review` finds it)."""
    out = {}
    for k, v in (d or {}).items():
        out[pre + (k,)] = v
        if isinstance(v, dict):
            out.update(_flat(v, pre + (k,)))
    return out


def _default_kit(src):
    """DEFAULT_KIT of install.py as {path: literal or "<expr>"} (a value computed elsewhere, like REVIEW_AUTO_DEFAULT)."""
    import ast
    try:
        tree = ast.parse(src or "")
    except SyntaxError:
        return None
    for n in tree.body:
        if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "DEFAULT_KIT" for t in n.targets):
            def conv(v):
                if isinstance(v, ast.Dict):
                    return {getattr(k, "value", None): conv(x) for k, x in zip(v.keys, v.values)}
                try:
                    return ast.literal_eval(v)
                except ValueError:
                    return "<expr>"
            return _flat(conv(n.value))
    return None


_NO_DEFAULT = object()


def config_reads(src):
    """[(path under `kit`, default literal or _NO_DEFAULT, line)] of a script's reads of the kit config: chains of
    `.get("key")` (and `["key"]`) from `_kit_config()`, through `x or {}` and through a name assigned from one."""
    import ast
    try:
        tree = ast.parse(src or "")
    except SyntaxError:
        return []
    found = {}

    def scope(body_nodes):
        env = {}

        def cfg(n):
            if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", None)) == "_kit_config":
                return ()
            if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", None)) == "kit_cfg":
                return ("kit",)                                  # landing.kit_cfg(): the `kit` section itself
            if isinstance(n, ast.Call) and getattr(n.func, "id", None) == "K" and n.args and \
                    getattr(n.args[0], "value", None) == "CONFIG":
                return ()                                        # K("CONFIG"): kit.py's whole config
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get" and n.args \
                    and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str):
                b = cfg(n.func.value)
                return None if b is None else b + (n.args[0].value,)
            if isinstance(n, ast.Subscript) and isinstance(n.slice, ast.Constant) and isinstance(n.slice.value, str):
                b = cfg(n.value)
                return None if b is None else b + (n.slice.value,)
            if isinstance(n, ast.BoolOp) and isinstance(n.op, ast.Or):
                for v in n.values:
                    p = cfg(v)
                    if p is not None:
                        return p
            if isinstance(n, ast.Name):
                return env.get(n.id)
            return None

        def lit(v):
            try:
                return ast.literal_eval(v)
            except ValueError:
                return _NO_DEFAULT

        nodes = sorted((n for n in body_nodes if hasattr(n, "lineno")), key=lambda n: (n.lineno, n.col_offset))
        for n in nodes:
            if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
                p = cfg(n.value)
                if p is not None:
                    env[n.targets[0].id] = p
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr == "get":
                p = cfg(n)
                if p and p[0] == "kit" and len(p) > 1:
                    key = (n.lineno, n.col_offset)
                    dflt = lit(n.args[1]) if len(n.args) > 1 else _NO_DEFAULT
                    if key not in found or found[key][1] is _NO_DEFAULT:
                        found[key] = (p[1:], dflt, n.lineno)
            if isinstance(n, ast.BoolOp) and isinstance(n.op, ast.Or) and len(n.values) == 2:
                g, v = n.values
                p = cfg(g) if isinstance(g, ast.Call) and len(g.args) == 1 else None   # `.get(k, 4) or 0` keeps its 4
                d = lit(v) if isinstance(v, ast.Constant) else _NO_DEFAULT
                if p and p[0] == "kit" and len(p) > 1 and d is not _NO_DEFAULT and d not in ({}, [], "", None):
                    found[(g.lineno, g.col_offset)] = (p[1:], d, g.lineno)

    funcs = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    inner = set()
    for f in funcs:
        inner |= {id(x) for x in ast.walk(f)}
        scope(list(ast.walk(f)))
    scope([n for n in ast.walk(tree) if id(n) not in inner])
    return sorted(found.values(), key=lambda r: r[2])


def _reach_code_files(tree):
    return [f for f in tree.files() if f.endswith(".py") and (f in (REACH_DEFAULTS, "scripts/kit.py") or f.startswith("kit/"))
            and not os.path.basename(f).startswith("test_") and "/vendor/" not in f]


def _val_token(v):
    return v if isinstance(v, str) else json.dumps(v)


def reach_config(old, new, changed, kit_probe=None):
    """(4) A kit config key the step adds has its default in install.py DEFAULT_KIT (its one place) and no second literal
    default in the code; a changed default or a removed mode is named by no guide."""
    da, db = _default_kit(old.read(REACH_DEFAULTS)), _default_kit(new.read(REACH_DEFAULTS))
    if db is None:
        return []
    da = da or {}
    errs, touched = [], {}
    code = _reach_code_files(new)
    code_changed = [f for f in changed if f in set(code)]
    reads_before = set()
    for f in code_changed:
        reads_before |= {p for p, _, _ in config_reads(old.read(f))}
    for f in code_changed:
        for path, _, line in config_reads(new.read(f)):
            if path in reads_before or path in da or path in db or path in touched:
                continue
            if any(path[:i] in db and not isinstance(db[path[:i]], dict) for i in range(1, len(path))):
                continue                                         # under a leaf DEFAULT_KIT holds whole (a list, a None)
            touched[path] = "new"
            errs.append("config: kit.%s is read (%s:%d) and has no default in %s DEFAULT_KIT: add it there, its one place" % (
                ".".join(path), f, line, REACH_DEFAULTS))
    for path in sorted(set(da) & set(db)):
        if da[path] != db[path] and not isinstance(db[path], dict) and "<expr>" not in (da[path], db[path]):
            touched[path] = ("default", da[path], db[path])
    ma = ((kit_probe or {}).get("old") or {}).get("CONFIG_MODES") or {}
    mb = ((kit_probe or {}).get("new") or {}).get("CONFIG_MODES") or {}
    for key in sorted(set(ma) & set(mb)):
        gone = [m for m in ma[key] if m not in mb[key]]
        if gone:
            touched[tuple(key.split("."))] = ("modes", gone, mb[key])
    reads_now = {}
    for f in (code if touched else []):                     # every read of a touched key, in every script
        src = new.read(f) or ""
        if not any('"%s"' % p[-1] in src for p in touched):
            continue
        for path, d, line in config_reads(src):
            reads_now.setdefault(path, []).append((f, line, d))
    for path, why in sorted(touched.items()):
        want = db.get(path, _NO_DEFAULT)
        lits = [(f, line, d) for f, line, d in reads_now.get(path, []) if d is not _NO_DEFAULT]
        for f, line, d in lits:
            if want not in (_NO_DEFAULT, "<expr>") and d != want:
                errs.append("config: %s:%d holds a second default for kit.%s (%s; %s DEFAULT_KIT says %s): read it without "
                            "a default of its own" % (f, line, ".".join(path), _val_token(d), REACH_DEFAULTS, _val_token(want)))
        if want is _NO_DEFAULT and len({json.dumps(d, sort_keys=True) for _, _, d in lits}) > 1:
            errs.append("config: kit.%s has %d different defaults in the code (%s): one, in %s DEFAULT_KIT" % (
                ".".join(path), len(lits), ", ".join("%s:%d" % (f, l) for f, l, _ in lits[:4]), REACH_DEFAULTS))
        if why == "new":
            continue
        stale = [_val_token(why[1])] if why[0] == "default" else [_val_token(m) for m in why[1]]
        fresh = [_val_token(why[2])] if why[0] == "default" else [_val_token(m) for m in why[2]]
        names = ["kit." + ".".join(path)] + ([".".join(path)] if len(path) > 1 else ['"%s":' % path[-1]])
        for f in new.files():
            if not _reach_match(f, REACH_GUIDE_GLOBS):
                continue
            for i, ln in enumerate((new.read(f) or "").splitlines(), 1):
                if not any(n in ln for n in names):
                    continue
                for s in stale:
                    if re.search(r"""["'`:= ]%s(?:["'`,.;) ]|$)""" % re.escape(s), ln) and not any(
                            re.search(r"""["'`]%s["'`]""" % re.escape(x), ln) for x in fresh if why[0] == "default"):
                        errs.append("config: %s:%d still names kit.%s %s `%s` (%s): update %s" % (
                            f, i, ".".join(path), "default" if why[0] == "default" else "mode", s,
                            "now `%s`" % fresh[0] if why[0] == "default" else "removed", f))
                        break
    return errs


def check_reach(root, base=None, head=None, post=None):
    """SW2's reach rules on the step's diff (base..head; head None = the working tree). (errors, notes)."""
    base = base or _step_base(root)
    if not base:
        return [], ["reach: no trunk to compare with: commands, capability matrix and config not checked"]
    old, new = _Tree(root, base), _Tree(root, head)
    changed = _reach_changed(root, base, head)
    if not changed:
        return [], []
    hook_py = _first(new, REACH_HOOK_PY)
    errs, notes, probes = [], [], {}
    errs += reach_commands(old, new, changed)
    e, n = reach_platforms(old, new, changed, hook_py, probes)
    errs += e
    notes += n
    if set(REACH_TABLES) & set(changed) and not probes:
        probes.update(old=_reach_probe(old, None), new=_reach_probe(new, None))
    errs += reach_config(old, new, changed, probes)
    return errs, notes
