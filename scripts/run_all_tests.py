#!/usr/bin/env python3
"""The board kit's tests, in one command: what the changes affect, in parallel, stopped at the first failure (D31).

TS1, the owner, 2026-12-05: "running a full test suite is punishable by death. The suite command doesn't work if keep
going is not added to it. Ever." So --all and a bare --fresh are refused, and so is any run without --keep-going; the
refusal prints the command to use. --list and --clean run no suite and need neither. D31 (the owner, 2026-12-12: "The
--keep going was so that suites continue from where they stopped when they resume"): a run stops at its first
failure, and running it again resumes there (the suites that passed are not run again); it never goes past a failure.

    python3 scripts/run_all_tests.py --keep-going              the suites whose files changed since they last passed here
    python3 scripts/run_all_tests.py --list                    what would run, and why; runs nothing
    python3 scripts/run_all_tests.py --keep-going access notify   the suites whose name has one of these words
    python3 scripts/run_all_tests.py --clean     the folders past test runs left in the temp folder (--yes removes them)
    --keep-going: required for every run (D31: it resumes where the last run stopped; a failure stops the run)    -j N: how many at once (default: the cores but one)
    --fresh WORDS: run the named suites even if they passed on these files (never alone: that would be a full run)
    --since REV: the suites the files changed since REV touch (what `land` runs on a merged tree, CL85)
    --main REV: where a failed suite is rerun alone (default origin/<trunk>); red there too, it is "red on main": the
                run goes on past it, and land stops until it is fixed (P3.1a: no board step for it)
    --max-seconds N: a suite over N s is rerun alone; over N alone too, it fails "too long" (land: 600)
    --as PLATFORM --list: what that platform's profile would leave not checked (T1); runs nothing

T1: a suite declares what it needs at its top level, read with ast (never imported): NEEDS = ("board_copy", ...) for
the whole suite, NEEDS_FOR = {"test_name": (...)} for some of its tests (they skip themselves when it is not met). A
need is a fact kitcore.probe observes, `git_ref:<name>` or `cap:<axis>=<value>`, never a platform's name. Unmet here,
the suite is "not checked here": not run, not counted as passed, never "red on main", and left pending (no record).

A suite is one test file. While it runs, scripts/test_trace.py notes the files of this repo that it and its child processes
read, and which functions they execute; its pass is remembered with their contents (.kit/run/tests.json, git-ignored). It
runs again when one of them changed: a Python file that was only executed counts by its top level and by the functions that
ran, any other by its whole text. A file install.py copied into a test's project counts by what that copy did; the
installer's own suites (test_install*) count every copy's text but a Python file's functions. A suite that failed runs
first the next time. A change that is not a file of the repo (a new commit, a tool updated, the time
of day) is not seen: name the suites it touches (never a full run, TS1)."""
import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tempfile
import time



def _suite_lines():
    """LQ1: kitcore.suite_lines, the verdict lines land reads, from kit/ or the installed .kit/; a runner copied alone
    into a scratch repo (the suites' own fixtures) gets the same lines from this fallback."""
    import importlib.util
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for base in ("kit", ".kit"):
        f = os.path.join(here, base, "kitcore", "suite_lines.py")
        if os.path.isfile(f):
            spec = importlib.util.spec_from_file_location("kit_suite_lines", f)
            m = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(m)
            return m

    class Fallback:
        """A project without kitcore/suite_lines.py: the lines the runner prints, the same shape. RED-SCOPE
        (2026-12-12): a copy kept by hand drifted (failure_why and flaky_words were missing, every failed suite crashed
        the run there): a name it does not define now says nothing rather than crash, and
        tests/test_red_scope.py fails when the module has a public function this does not define."""
        head = staticmethod(lambda kind, name, rest="": "[%s] %s%s" % (kind, name, rest))
        red_line = staticmethod(lambda name, sha, times: "  %s fails on %s too (rerun alone there %d times): red on main, "
                                "not this change's; the run goes on" % (name, sha, times))
        list_line = staticmethod(lambda kind, name, why="": "  %s %s%s" % (kind, name, (": " + why) if why else ""))
        flaky_words = staticmethod(lambda holder, new: "flaky (%s)" % (holder or "?"))
        failure_why = staticmethod(lambda text, limit=6: "")
        parse = staticmethod(lambda text: {"passed": [], "failed": [], "red": [], "slow": [], "not_checked": [],
                                           "flaky": [], "stray": [], "red_lines": {}, "summary": ""})
        unchecked = staticmethod(lambda text: [])
        unchecked_map = staticmethod(lambda text: {})

        REUSED_WHY = "passed on these very files already (D22), not run again"

        def __getattr__(self, name):
            return lambda *a, **k: ""
    return Fallback()


suite_lines = _suite_lines()

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MEMO = os.path.join(REPO_ROOT, ".kit", "run", "tests.json")
PAGE = ("kit/board", "kit/claude")          # a browser suite's files are not traced: the page's folders

SCRIPTS = [
    ("kit/board/test_board_local.py", [sys.executable, "kit/board/test_board_local.py"]),
    ("kit/board/test_strings.py", [sys.executable, "kit/board/test_strings.py"]),
    ("kit/board/test_kit_cards.py", [sys.executable, "kit/board/test_kit_cards.py"]),
    ("test_install.py", [sys.executable, "test_install.py"]),
    ("test_install_bd11.py", [sys.executable, "test_install_bd11.py"]),
    # CL12: the page in a real browser at a phone and a desktop width: no text off screen or cut by its box, the badge
    # clears once seen, a train lists its done steps (prints SKIP without a browser; KIT_REQUIRE_BROWSER=1 makes it fail)
    ("kit/board/test_page_layout.js", [shutil.which("node") or "node", "kit/board/test_page_layout.js"]),
    # CL23: a thread nested deep opens without freezing the page (it was nested grids: seconds per layout)
    ("kit/board/test_page_speed.js", [shutil.which("node") or "node", "kit/board/test_page_speed.js"]),
    ("kit/board/test_page_ux.js", [shutil.which("node") or "node", "kit/board/test_page_ux.js"]),
    # CL36: a post body draws a mermaid block, an svg block and an inline picture, as the document viewer does
    ("kit/board/test_page_body.js", [shutil.which("node") or "node", "kit/board/test_page_body.js"]),
    # B2j: the views framed as the V0.8 mock-up draws them, within P7 (a window on a computer, a full sheet on a phone)
    ("kit/board/test_page_mockup.js", [shutil.which("node") or "node", "kit/board/test_page_mockup.js"]),
    # P1.1: kit test scripts previously invisible to the runner
    ("kit/hooks/test_hooks.py", [sys.executable, "kit/hooks/test_hooks.py"]),
    ("kit/test_end_session.py", [sys.executable, "kit/test_end_session.py"]),
    ("kit/test_git_watch.py", [sys.executable, "kit/test_git_watch.py"]),
    ("kit/clerk/test_clerk_pending.py", [sys.executable, "kit/clerk/test_clerk_pending.py"]),
    ("kit/import/test_kit_import.py", [sys.executable, "kit/import/test_kit_import.py"]),
]
# T1: what a script suite of SCRIPTS needs that its own file cannot declare (a .js file is not read with ast)
PAGE_NEEDS = ("node", "browser")
SCRIPT_NEEDS = {n: PAGE_NEEDS for n, _ in SCRIPTS if n.endswith(".js")}


def suites(root=REPO_ROOT):
    """[(name, command, untraced folders or None)]: one per file of tests/, then the scripts."""
    out = []
    # CL80: KIT_TESTS_VERBOSE=1 (kit.py done sets it): each test's name and result printed (done counts an intent case only
    # when its named test ran). TS1: never unittest's -f either: inside a suite too, every test runs past a failure
    flags = ["-v"] if os.environ.get("KIT_TESTS_VERBOSE") else []
    for f in sorted(os.listdir(os.path.join(root, "tests"))):
        if re.match(r"^test_\w+\.py$", f):
            out.append(("tests/" + f, [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", f] + flags, None))
    return out + [(n, c, PAGE if n.endswith(".js") else None) for n, c in SCRIPTS if os.path.exists(os.path.join(root, n))]


# Variables a kit session exports (its role, a board token or url). Inherited, they make the
# suites depend on who runs them (KIT_ROLE=clerk fails the hook tests), so every suite runs without them.
# CL26: so are the runtime markers the launchers read (a suite run from a web session must not launch as one).
SESSION_VARS = ("KIT_ROLE", "KIT_BOARD_TOKEN", "KIT_BOARD_URL", "KIT_BOARD_REPO", "KIT_BREAKS_COPY", "CLAUDE_PROJECT_DIR",
                "KIT_CLI", "KIT_PLATFORM", "KIT_EMBED_PREVIEW", "KIT_STALE_OK", "LMARENA", "ARENA_SANDBOX",
                "CLAUDE_CODE_REMOTE", "CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "CLAUDE_PID", "AGY_PID",
                "ANTIGRAVITY_AGENT", "ANTIGRAVITY_CONVERSATION_ID", "ANTIGRAVITY_AGENTAPI_EXE", "ANTIGRAVITY_APP_DATA_DIR",
                "CLAUDE_CODE_REMOTE_SESSION_ID")   # CL37/R5: runtime and session markers stripped so suites are platform-neutral
# O5a: `--platform ROW` runs the suites under that row of the platform matrix (KIT_PLATFORM kept, not stripped), for
# land's owed run; '' is the platform-neutral run above.
PLATFORM_ROW = ""
# What a run writes, or what is not the kit's: never a reason to run again.
NOISE = re.compile(r"^(?:\.git|\.kit/run|\.kit/board_data|\.claude/worktrees)(?:/|$)|(?:^|/)__pycache__(?:/|$)|\.pyc$")
# D22 (the owner, 2026-12-11): the logs, ledgers and records the project writes as it works (redo rows, routing rows,
# the ledger and its archive, session state, each step's prompt, usage rows, the board copy). A pass rests on them
# only by the kit reading the live project: their change never makes a suite run again.
BY_DESIGN = re.compile(r"^(?:\.board/memory/(?:redo|archive|state|lessons|issues)(?:/|$)"
                       r"|\.board/memory/(?:ledger\.md|ledger/[^/]+\.md|routing\.jsonl|themes\.md)$"
                       r"|docs/prompts(?:/|$)|docs/CL37-sessions\.jsonl$|docs/cleanup/metrics\.jsonl$"
                       r"|usage(?:/|$)|board-mirror(?:/|$))")
# TR2 (the owner, 2026-12-12: three reds in a day, ledger.md, themes.md): the records some suites check as data. A
# change to one counts for a suite whose own text names it (its file name, or its word: "the real ledger"); its trace
# then decides, as for any file (it opened it). It replaced a hand list of three suites that missed s1j, cu1 and dy1.
RECORD_WORDS = {"ledger.md": "ledger", "ledger": "ledger", "themes.md": "themes", "archive": "archive", "lessons": "lessons",
                "issues": "issues", "routing.jsonl": "routing"}       # .board/memory/<key>: the redo and state logs never
_SUITE_TEXT = {}


def record_key(path):
    """The memory record a path is ('ledger.md', 'archive', ...), or ''."""
    m = re.match(r"^\.board/memory/([^/]+)", path)
    return m.group(1) if m and m.group(1) in RECORD_WORDS else ""


def _names_record(name, base, root=None):
    """True when suite `name`'s own text names record `base` (its file name or its word)."""
    key = (root or REPO_ROOT, name)
    if key not in _SUITE_TEXT:
        try:
            with open(os.path.join(key[0], name), encoding="utf-8", errors="replace") as fh:
                _SUITE_TEXT[key] = fh.read()
        except OSError:
            _SUITE_TEXT[key] = ""
    text = _SUITE_TEXT[key]
    return base in text or bool(re.search(r"(?i)\b%s\b" % re.escape(RECORD_WORDS[base]), text))


def counts(path, name="", root=None):
    """D22: True when a change to this path can change what suite `name` saw (TR2: a record it checks as data)."""
    if not BY_DESIGN.search(path):
        return True
    key = record_key(path)
    return bool(name) and bool(key) and _names_record(name, key, root)


def bin_snapshot(path):
    """{name: (size, mtime_ns, link target)} of the files in path; {} when it does not exist."""
    out = {}
    try:
        names = os.listdir(path)
    except OSError:
        return out
    for n in names:
        f = os.path.join(path, n)
        try:
            st = os.lstat(f)
        except OSError:
            continue
        out[n] = (st.st_size, st.st_mtime_ns, os.readlink(f) if os.path.islink(f) else "")
    return out


def bin_changes(before, after):
    """Names added, removed or rewritten between two bin_snapshot results."""
    return sorted(n for n in set(before) | set(after) if before.get(n) != after.get(n))


def used_names(node):
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(node) if isinstance(n, ast.Attribute)}


def set_names(n):
    """The names a top-level assignment or import sets; [] when it sets something else (a[0], x.y)."""
    if isinstance(n, (ast.Import, ast.ImportFrom)):
        return [(a.asname or a.name).split(".")[0] for a in n.names if a.name != "*"]
    out = []
    for t in n.targets if isinstance(n, ast.Assign) else [n.target]:
        e = list(t.elts) if isinstance(t, (ast.Tuple, ast.List)) else [t]
        if not all(isinstance(x, ast.Name) for x in e):
            return []
        out += [x.id for x in e]
    return out


def declared_needs(name, root=REPO_ROOT):
    """T1: (NEEDS, NEEDS_FOR) a suite declares at its top level, read with ast (no import); SCRIPT_NEEDS for a script."""
    if name in SCRIPT_NEEDS:
        return tuple(SCRIPT_NEEDS[name]), {}
    whole, part = (), {}
    try:
        with open(os.path.join(root, name), encoding="utf-8") as fh:
            tree = ast.parse(fh.read())
    except (OSError, ValueError, SyntaxError):
        return whole, part
    for n in tree.body:
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name) \
                and n.targets[0].id in ("NEEDS", "NEEDS_FOR"):
            try:
                v = ast.literal_eval(n.value)
            except ValueError:
                continue
            if n.targets[0].id == "NEEDS" and isinstance(v, (tuple, list)):
                whole = tuple(str(x) for x in v)
            elif n.targets[0].id == "NEEDS_FOR" and isinstance(v, dict):
                part = {str(k): tuple(str(x) for x in (w if isinstance(w, (tuple, list)) else (w,))) for k, w in v.items()}
    return whole, part


def load_probe(root=REPO_ROOT):
    """kitcore.probe from this repo's kit/, or None (a repo without the kit: needs are not judged)."""
    return kitcore_module("probe", root)


def remote_ref(ref):
    """kitcore.common.remote_ref: where a kit ref lives on the remote (a branch); as it is where the kit is absent."""
    c = kitcore_module("common")
    return c.remote_ref(ref) if c is not None and hasattr(c, "remote_ref") else ref


def kitcore_module(name, root=REPO_ROOT):
    """kitcore.<name> from the runner's own repo's kit/ (or `root`'s), or None (a runner copied alone into a scratch repo
    has no kit)."""
    base = os.path.join(root, "kit")
    if not os.path.isdir(os.path.join(base, "kitcore")):
        return None
    if base not in sys.path:
        sys.path.insert(0, base)
    try:
        import importlib
        return importlib.import_module("kitcore." + name)
    except Exception:  # noqa: BLE001
        return None


class Needs:
    """T1: what each suite needs and this run lacks. `platform`: judge by that profile's facts (--as), not here."""

    def __init__(self, root=REPO_ROOT, platform=None):
        self.root, self.platform, self._got, self.probe = root, platform, None, load_probe(root)

    def got(self):
        if self._got is None and self.probe:
            self._got = self.probe.profile_facts(self.platform) if self.platform else self.probe.facts(self.root)
        return self._got

    def _unmet(self, needs):
        if not needs or not self.probe:
            return []
        return self.probe.unmet(needs, self.got(), platform=self.platform)

    def __call__(self, name, cmd=None):
        """(whole: the needs unmet for the whole suite, part: {test: its unmet needs}, error: '' or why it fails)."""
        if cmd and not self.platform and not shutil.which(cmd[0]) and not os.path.exists(cmd[0]):
            return [os.path.basename(cmd[0])], {}, ""
        whole, part = declared_needs(name, self.root)
        try:
            w = self._unmet(whole)
            p = {t: u for t, u in ((t, self._unmet(n)) for t, n in sorted(part.items())) if u}
        except ValueError as e:
            return [], {}, str(e)
        return w, p, ""


def part_text(part):
    return "; ".join("%s needs %s" % (t, ", ".join(u)) for t, u in sorted(part.items()))


class Files:
    """The repo's files as they are now: contents hashed once, names looked up once."""

    def __init__(self, root=REPO_ROOT):
        self.root, self._h, self._p, self._words, self._names = root, {}, {}, {}, None

    def touched(self, names, since):
        """True when one of these was written after `since`: what the suite saw is not known."""
        for f in names:
            try:
                if os.stat(os.path.join(self.root, f)).st_mtime > since:
                    return True
            except OSError:
                pass
        return False

    def all(self):
        if self._names is None:
            r = subprocess.run(["git", "-C", self.root, "ls-files", "-co", "--exclude-standard"], capture_output=True, text=True)
            self._names = [f for f in r.stdout.splitlines() if f and not NOISE.search(f)]
        return self._names

    def under(self, *folders):
        return [f for f in self.all() if any(f == d or f.startswith(d + "/") for d in folders)]

    def hash(self, rel):
        if rel not in self._h:
            p = os.path.join(self.root, rel)
            try:
                with open(p, "rb") as fh:
                    self._h[rel] = hashlib.sha1(fh.read()).hexdigest()
            except IsADirectoryError:
                self._h[rel] = "dir"
            except OSError:
                self._h[rel] = "none"
        return self._h[rel]

    def parts(self, rel):
        """{"": the file without its functions and names, "f": function f, "C.m": a method, "=X": the name X its top level
        sets or imports}, hashed; {} when it does not parse. self._words[rel]: the words each of them uses."""
        if rel not in self._p:
            out, words = {}, {}
            try:
                with open(os.path.join(self.root, rel), encoding="utf-8") as fh:
                    text = fh.read()
                lines = text.splitlines(keepends=True)
                tree, cut = ast.parse(text), []

                def walk(body, pre):
                    for n in body:
                        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                            b = n.end_lineno
                            first = min([n.lineno] + [d.lineno for d in n.decorator_list])
                            q = pre + n.name
                            words.setdefault(q, set()).update(used_names(n))
                            out[q] = out.get(q, "") + "".join(lines[first - 1:b])
                            cut.append((first, b))
                        elif isinstance(n, ast.ClassDef):
                            out.setdefault(pre + n.name, "class")           # its body but for its methods is in the top level
                            walk(n.body, pre + n.name + ".")
                        elif not pre and n in tree.body and isinstance(n, (ast.Assign, ast.AnnAssign, ast.Import, ast.ImportFrom)):
                            for x in set_names(n):
                                out["=" + x] = out.get("=" + x, "") + (
                                    "".join(lines[n.lineno - 1:n.end_lineno]) if not isinstance(n, (ast.Import, ast.ImportFrom)) else
                                    " ".join([getattr(n, "module", None) or ""] + [al.name for al in n.names if (al.asname or al.name).split(".")[0] == x]))
                                words.setdefault("=" + x, set()).update(used_names(n) - {x})
                            if set_names(n):
                                cut.append((n.lineno, n.end_lineno))
                        else:
                            for k in ("body", "orelse", "finalbody"):
                                walk([x for x in getattr(n, k, []) if isinstance(x, ast.stmt)], pre)
                            for h in getattr(n, "handlers", []):
                                walk(h.body, pre)
                walk(tree.body, "")
                gone = {i for a, b in cut for i in range(a, b + 1)}
                out[""] = "".join(x for i, x in enumerate(lines, 1) if i not in gone and x.strip() and x.strip()[0] != "#")
                out = {k: hashlib.sha1(v.encode()).hexdigest() for k, v in out.items()}
            except (OSError, ValueError, SyntaxError):
                out = {}
            self._p[rel], self._words[rel] = out, words
        return self._p[rel]

    def words(self, rel, name):
        """The names this part of a file uses, and those its own top-level names are made of."""
        self.parts(rel)
        w, got, todo = self._words[rel], set(), [name]
        while todo:
            for x in w.get(todo.pop(), ()):
                if x not in got:
                    got.add(x)
                    todo.append("=" + x)
        return got

    def text_words(self, rel):
        try:
            with open(os.path.join(self.root, rel), encoding="utf-8") as fh:
                return set(re.findall(r"[A-Za-z_]\w*", fh.read()))
        except (OSError, UnicodeDecodeError):
            return set()

    def part(self, rel, name):
        """A function's hash; the whole file's when it has no such function now, or does not parse."""
        p = self.parts(rel)
        return p.get(name) or ("top" if p and name.rsplit(".", 1)[-1].startswith("<") else "gone:" + self.hash(rel))

    def names(self, folder):
        pre = "" if folder == "." else folder + "/"
        return sorted({f[len(pre):].split("/")[0] for f in self.all() if f.startswith(pre)})

    def named_in(self, rel, seen=None):
        """A script given to a process that is not listened to: it, and the kit's scripts it names, and theirs."""
        seen = set() if seen is None else seen
        if rel in seen:
            return seen
        seen.add(rel)
        if os.path.basename(rel) == "install.py":
            seen.update(self.under("kit", "scripts", "install.py"))
            return seen
        if not rel.endswith((".py", ".js", ".sh")):
            return seen
        try:
            with open(os.path.join(self.root, rel), encoding="utf-8") as fh:
                text = fh.read()
        except (OSError, UnicodeDecodeError):
            return seen
        words = set(re.findall(r"[\w.-]+\.(?:py|js|html|json|md|sh)\b", text))
        for f in self.under("kit", "scripts", "install.py"):
            if os.path.basename(f) in words and not os.path.basename(f).startswith("test_"):
                self.named_in(f, seen) if f.endswith((".py", ".js", ".sh")) else seen.add(f)
        return seen


def plain(name):
    """board.template.html and the board.html installed from it: one name."""
    return os.path.basename(name).replace(".template", "")


def read_trace(path, files, name=""):
    """What a suite's pass rests on, from its trace: {"files": whole texts, "fns": {file: functions run}, "lists"}."""
    got = {}
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            for line in fh.read().splitlines():
                kind, _, p = line.partition(" ")
                if not NOISE.search(p):
                    got.setdefault(kind, set()).add(p)
    except OSError:
        return None
    opened, fns = set(got.get("open", ())), {}
    for p in got.get("blind", ()):
        opened |= set(files.under(p)) if os.path.isdir(os.path.join(files.root, p)) else files.named_in(p)
    if "root" in got:
        opened.update(files.all())
    if got.get("served"):                         # every server hands out the page: it counts for the suites that name it
        try:
            with open(os.path.join(files.root, name), encoding="utf-8") as fh:
                text = fh.read()
        except OSError:
            text = "shim"
        if re.search(r"shim|board\.html|<script|board\.template", text):
            opened.update(p for p in got["served"])
    for p in got.get("mod", ()):
        fns.setdefault(p, set()).add("")
    for x in got.get("fn", ()):
        p, _, f = x.rpartition(":")
        fns.setdefault(p, set()).update(("", f))
    used = {plain(u) for u in got.get("use", ())}
    ran = {}
    for u in got.get("usemod", ()):
        ran.setdefault(plain(u), set()).add("")
    for x in got.get("usefn", ()):
        u, _, f = x.rpartition(":")
        ran.setdefault(plain(u), set()).update(("", f))
    own = "test_install" in name
    # a copy that ran, whoever made it (install.py, a test): by name, every file of the kit that has it
    for f in files.under("kit", "scripts", "install.py"):
        if f.endswith(".py") and plain(f) in ran and (f in got.get("copy", ()) or f in opened):
            fns.setdefault(f, set()).update(ran[plain(f)])
            if f in opened and f not in used:
                opened.discard(f)
    for c in got.get("copy", ()):
        if c.endswith(".py") and own:
            fns.setdefault(c, set()).add("")
        elif c.endswith(".py"):
            if plain(c) in used:                  # a test that reads an installed script's text: is it there, wired, the same
                fns.setdefault(c, set()).add("")
        elif plain(c) in used or own:
            opened.add(c)
    opened = {p for p in opened if os.path.isfile(os.path.join(files.root, p))}
    lists = set(got.get("list", ())) | (set(got.get("copylist", ())) if own else set())
    if name.startswith("tests/"):
        # TS1: `unittest discover -s tests` lists tests/ for every suite: counted, a new test file re-ran all 168
        # suites, a full run by another way (and refused). A suite's own reads of tests/ are files it opened.
        lists.discard("tests")
    return {"files": sorted(opened), "fns": {f: sorted(v) for f, v in sorted(fns.items()) if f not in opened},
            "lists": sorted(lists)}


def stamps(deps, files, name=""):
    """{what: its hash now} for everything a pass rests on (D22: not the logs and ledgers meant to change)."""
    out = {f: files.hash(f) for f in deps["files"] if counts(f, name)}
    # a top-level name counts for a suite whose code that ran, or whose own text, uses it
    words = set()
    for f, names in deps.get("fns", {}).items():
        for n in names:
            out["%s %s" % (f, n + "()" if n else "top level")] = files.part(f, n)
            words |= files.words(f, n)
    for f in deps["files"]:
        if f.endswith((".py", ".js")) and os.path.basename(f).startswith("test"):
            words |= files.text_words(f)
    for f in deps.get("fns", {}):
        for x in files.parts(f):
            if x[:1] == "=" and (x[1:] in words or x[1:].startswith("__")):
                out["%s %s" % (f, x[1:])] = files.parts(f)[x]
    for d in deps["lists"]:
        if counts(d, name):
            out["names in " + d] = hashlib.sha1(" ".join(files.names(d)).encode()).hexdigest()
    out["python"] = sys.version
    if PLATFORM_ROW:                    # O5a: a suite passed under one platform row is not reused for another (D22)
        out["platform"] = PLATFORM_ROW
    return out


def why(memo, name, files):
    """Why this suite runs ('' : it passed on these very files, here or in another worktree of this clone)."""
    m = memo.get(name) or {}
    if m.get("failed"):
        return "failed last time"
    if register_hit(name, files):
        return ""
    if not m.get("deps"):
        return "never passed here"
    if m.get("borrowed") and not m.get("stamps"):
        return "borrowed"                  # N6: the main checkout's trace: matched on what this branch changed (main)
    was, now = m.get("stamps") or {}, stamps(m["deps"], files, name)
    ch = [k for k in now if now[k] != was.get(k)]
    return "" if not ch else "changed: " + ", ".join(ch[:3]) + (" and %d more" % (len(ch) - 3) if len(ch) > 3 else "")


def changed_since(rev, root=REPO_ROOT):
    """The files of the working tree that differ from `rev` (tracked or new), or None when `rev` is not a commit."""
    r = subprocess.run(["git", "-C", root, "diff", "--name-only", rev, "--"], capture_output=True, text=True)
    if r.returncode:
        return None
    u = subprocess.run(["git", "-C", root, "ls-files", "-o", "--exclude-standard"], capture_output=True, text=True)
    return sorted({f for f in (r.stdout + u.stdout).splitlines() if f and not NOISE.search(f)})


DOC_EXT = (".md", ".txt", ".rst")
DOC_READ = re.compile(r"\bopen\(|\.read_text\(|\bread\(|\bPath\(")
GENERIC_STEMS = {"__init__", "README", "index", "config", "test", "tests", "main", "data", "util", "utils"}


def static_hit(name, changed, root=REPO_ROOT):
    """TS1: why a suite with no record here runs ('' : it does not), read from its own text: it is itself changed, or
    it names a changed file (its file name, as in a path, or its module, imported). A fresh container (every web session) has no
    record of any pass, and "not known, so run it" made every unnamed run a full run (168 of 168, 2026-12-05)."""
    if name in changed:
        return "changed: " + name
    try:
        with open(os.path.join(root, name), encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError:
        return ""
    aliases = kit_aliases(root)
    for f in sorted(changed):
        base = os.path.basename(f)
        stem = os.path.splitext(base)[0]
        if stem in GENERIC_STEMS:
            continue
        if base.endswith(DOC_EXT):  # LQ1: a document a suite only names is a mention; a line that opens it is a read
            if any(base in ln and DOC_READ.search(ln) for ln in text.splitlines()):
                return "reads " + base
            continue
        if re.search(r"(?<![\w-])%s(?![\w-])" % re.escape(base), text) or \
                re.search(r"\b(?:import|from)\s+%s\b" % re.escape(stem), text):
            return "names " + base
        if "/kitcore/" in "/" + f.replace(os.sep, "/"):
            # N6 (2026-12-09): a kitcore module is reached as kit.py names it (`kit._redo`), as `kitcore.redo`, or in an
            # import list (`from kitcore import a, redo`): a fresh clone picked 4 of the 11 suites a redo.py change reaches
            pats = [r"\bkitcore\.%s\b" % re.escape(stem), r"\bfrom\s+kitcore\s+import\s+[\w\s,()]*\b%s\b" % re.escape(stem)]
            pats += [r"\bkit\.%s\b" % re.escape(al) for al in aliases.get(stem, ())]
            if any(re.search(pt, text) for pt in pats):
                return "reaches " + base
    return ""


GRAPH_WORDS = "by the call graph: "      # CT1: an untraced suite picked by the carte's call graph
READ_WORDS = "by reading: "             # one picked by reading its text (a file the graph does not read)


def untraced_hit(name, changed, fns=None, root=REPO_ROOT):
    """CT1 (the owner, 2026-12-10: "And carte couldn't have been able to do this ?"): why a suite with no trace runs
    ('' : it does not). A Python suite the call graph reads is picked by the functions the change touches that it can
    reach; a changed file that is not Python (a doc, a page, data) and a suite the graph cannot read are matched by
    reading the suite's text (static_hit). `fns`: {file: changed function names}, None: each file counts whole."""
    cg = kitcore_module("callgraph")
    g = None
    if cg is not None:
        try:
            g = cg.graph(root)
        except Exception:  # noqa: BLE001 - no graph: the suite's text decides, as before
            g = None
    if g is None or not g.reads(name):
        hit = static_hit(name, changed, root)
        return (READ_WORDS + hit) if hit else ""
    py = [f for f in changed if f.endswith(".py")]
    hit = g.hit(name, py, fns)
    if hit:
        return GRAPH_WORDS + hit
    rest = [f for f in changed if not f.endswith(".py")]
    hit = static_hit(name, rest, root) if rest else ""
    return (READ_WORDS + hit) if hit else ""


# N6's I9: a clone where fewer suites than this have a trace that ran a module is cold for it (a fresh web clone,
# land's own clone): the call graph picks there, and it over-reaches, so a count of what it picked says nothing
WARM_TRACES = 5    # signal: whether a suite's trace ran the module decides; 5 only tells a cold store from a warm one
# measured: a fresh web clone has 0 of 242 suites traced (B1j, 2026-12-12); this clone after its lands 235 of 250 (94%);
# orch15's half-traced clone selected 131 of 250 for one function of redo.py: warm is at least half the suites traced
WARM_SHARE = 0.5
# measured: with every worktree's traces, one function of redo.py selected 65 of 233 suites (28%, CT1 2026-12-11): a
# one-function change that selects a third or more selects nearly every suite (TS1)
OVER_REACH_SHARE = 1 / 3


def traced_into(module, memo):
    """The suites whose trace in `memo` ran code of `module` (its top level included)."""
    return sorted(k for k, v in memo.items() if isinstance(v, dict) and module in ((v.get("deps") or {}).get("fns") or {}))


def over_reach(picked, total, module, memo):
    """TS1's cap on a one-function change to `module`: why the pick is too many ('' : it is not, or the clone is cold
    for `module`). `picked` is the suites' names (or a count, read as before); `total` the suites there are.

    RED-SCOPE (2026-12-12): with names, the cap judges only what the traces picked, out of the suites that have one:
    a suite with no trace is picked by the call graph, which over-reaches by design (it misses nothing), so counting
    it made every half-warm store red (127-131 of 250-253 at WARM_SHARE 0.5, cap 1/3: the band moved, never closed).
    A count still mixes both kinds, so it keeps the old thresholds."""
    memo = memo or {}
    traced_names = {k for k, m in memo.items() if isinstance(m, dict) and m.get("deps")}
    # too few traces to judge by (a fresh store, or one that took a few): cold, the call graph picks and no cap holds
    if len(traced_into(module, memo)) < WARM_TRACES or len(traced_names) < total * WARM_SHARE:
        return ""
    if isinstance(picked, int):
        if picked < total * OVER_REACH_SHARE:
            return ""
        return "%d of %d suites picked for one function of %s: a kitcore change never selects every suite (TS1)" % (
            picked, total, module)
    by_trace = len(set(picked) & traced_names)
    if by_trace < len(traced_names) * OVER_REACH_SHARE:
        return ""
    return "%d of %d traced suites picked by their trace for one function of %s: a kitcore change never selects " \
           "every suite (TS1)" % (by_trace, len(traced_names), module)


def guards(files, root=REPO_ROOT, memo=None):
    """G1: [(suite, why)] the suites that reach these files, as a run would pick them: a suite whose trace (this tree's,
    else the main checkout's) read one of them, else, with no trace, the call graph (CT1: untraced_hit)."""
    files = [f.replace(os.sep, "/") for f in files]
    memo = load_memo() if memo is None else memo
    out = []
    for name, _, _ in suites(root):
        deps = (memo.get(name) or {}).get("deps")
        if deps:
            hit = next((f for f in files if f in deps.get("files", ()) or f in deps.get("fns", {})), None)
            if hit:
                out.append((name, "traced: reads " + hit))
        else:
            why = untraced_hit(name, sorted(set(files)), None, root)
            if why:
                out.append((name, "static: " + why))
    return out


_KIT_ALIASES = {}


def kit_aliases(root=REPO_ROOT):
    """{kitcore module: [the names scripts/kit.py gives it]} (`from kitcore import redo as _redo` -> {"redo": ["_redo"]}),
    read once per root; {} when there is no scripts/kit.py."""
    if root in _KIT_ALIASES:
        return _KIT_ALIASES[root]
    out = {}
    try:
        with open(os.path.join(root, "scripts", "kit.py"), encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        text = ""
    for m in re.finditer(r"^from kitcore import ([^\n#]+)", text, re.M):
        for part in m.group(1).strip("() ").split(","):
            bits = part.split()
            if len(bits) == 3 and bits[1] == "as":
                out.setdefault(bits[0], []).append(bits[2])
            elif len(bits) == 1 and bits[0].isidentifier():
                out.setdefault(bits[0], []).append(bits[0])
    _KIT_ALIASES[root] = out
    return out


def here_base(root=REPO_ROOT):
    """Where this branch left the trunk (origin/<trunk>), else HEAD."""
    r = subprocess.run(["git", "-C", root, "merge-base", "HEAD", "origin/" + trunk_name(root)], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else "HEAD"


def changed_here(root=REPO_ROOT):
    """TS1: the files this branch changed: since where it left the trunk (origin/<trunk>), uncommitted and new ones
    included; since HEAD when there is no trunk here; every file when there is no commit yet."""
    base = here_base(root)
    got = changed_since(base, root)
    if got is None:
        u = subprocess.run(["git", "-C", root, "ls-files", "-co", "--exclude-standard"], capture_output=True, text=True)
        got = sorted({f for f in u.stdout.splitlines() if f and not NOISE.search(f)})
    return got


def changed_fns(rev, root=REPO_ROOT):
    """N6/D10: {python file: the names of the functions the diff since `rev` changes in it ('' : its top level)}, read
    from the diff's hunks and the file as it is now (the innermost function around each changed line). A file that
    cannot be read is left out: it is matched whole."""
    r = subprocess.run(["git", "-C", root, "diff", "-U0", rev, "--", "*.py"], capture_output=True, text=True)
    spans, cur = {}, None
    for ln in (r.stdout if r.returncode == 0 else "").splitlines():
        if ln.startswith("+++ "):
            cur = ln[6:] if ln.startswith("+++ b/") else None
            continue
        m = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", ln)
        if m and cur:
            a, n = int(m.group(1)), int(m.group(2) if m.group(2) is not None else 1)
            spans.setdefault(cur, []).append((a, a + max(n, 1) - 1, n == 0))
    out = {}
    for f, sp in spans.items():
        try:
            with open(os.path.join(root, f), encoding="utf-8") as fh:
                text = fh.read()
            tree = ast.parse(text)
        except (OSError, SyntaxError, ValueError):
            continue
        lines = text.splitlines()
        defs = [d for d in ast.walk(tree) if isinstance(d, (ast.FunctionDef, ast.AsyncFunctionDef))]
        names = set()
        for a, b, gone in sp:
            for k in range(a, b + 1):              # a blank or comment line added is no code (a deletion is: line a)
                if not gone and k - 1 < len(lines) and (not lines[k - 1].strip() or lines[k - 1].lstrip().startswith("#")):
                    continue
                around = [d for d in defs if d.lineno - len(d.decorator_list) <= k <= (d.end_lineno or d.lineno)]
                if around:
                    names.add(max(around, key=lambda d: d.lineno).name)
                    continue
                # a top-level constant is the name it defines: only the functions that use it change with it, and
                # they are changed lines too when the change uses it (NOTES = "kit-tests" picked every landing.py reader)
                put = [t.id for st in tree.body if isinstance(st, (ast.Assign, ast.AnnAssign))
                       and st.lineno <= k <= (st.end_lineno or st.lineno)
                       for t in (st.targets if isinstance(st, ast.Assign) else [st.target]) if isinstance(t, ast.Name)]
                names.update(put or [""])
        out[f] = names
    return out


def same_files(path):
    """N6: the paths one kit file is run from: kit/<x> is installed as .kit/<x> (kit/board/<x> as .kit/<x>), and
    scripts/kit.py as .kit/kit.py; a suite's trace names the copy it ran."""
    p = path.replace(os.sep, "/")
    out = {p}
    if p.startswith("kit/board/"):
        out.add(".kit/" + p[len("kit/board/"):])
    elif p.startswith("kit/"):
        out.add(".kit/" + p[len("kit/"):])
    elif p == "scripts/kit.py":
        out.add(".kit/kit.py")
    return out


def added_or_gone(rev, root=REPO_ROOT):
    """N6: the files added or deleted since `rev` (new untracked ones included): what changes a folder's listing."""
    r = subprocess.run(["git", "-C", root, "diff", "--name-only", "--diff-filter=AD", rev, "--"], capture_output=True, text=True)
    u = subprocess.run(["git", "-C", root, "ls-files", "-o", "--exclude-standard"], capture_output=True, text=True)
    return set((r.stdout + u.stdout).split()) if r.returncode == 0 else None


def why_since(memo, name, changed, fns=None, listing=None):
    """CL85: why this suite runs on files changed since a commit ('' : none of what it rests on changed). What it rests
    on is what its last pass here noted (.kit/run/tests.json); a suite never noted runs (not known is not safe)."""
    m = memo.get(name) or {}
    if name in changed:
        return "changed: " + name
    changed = [f for f in changed if counts(f, name)]                # D22: a log or ledger row is no change
    deps = m.get("deps") or {}
    if not deps:
        # land's own tree (/tmp/kit-land-*) has no record: what the suite rests on comes from the newest trace any
        # worktree of this clone wrote into the shared store (2026-12-11: a one-function fix picked 43 suites)
        reg = [x for x in register_read().get(name) or [] if isinstance(x, dict) and x.get("deps")]
        if reg:
            deps = max(reg, key=lambda x: str(x.get("at") or ""))["deps"]
    if not deps:
        return "never passed here"     # failed or not: its own text decides (static_hit), as for any suite never noted
    # LQ1: a suite that failed in another run of this clone, on files this change does not touch, is not this change's
    # (BG2's one docs line ran 11 such suites, 2026-12-10): what it rests on decides, as for any other
    own = set(deps.get("files") or []) | set(deps.get("fns") or {})
    ran = deps.get("fns") or {}
    wide = {}                                          # N6: a change to kit/<x> is one to the .kit/<x> a suite ran
    for f in changed:
        for g in same_files(f):
            wide.setdefault(g, f)
    if fns:
        fns = dict(fns, **{g: fns[f] for g, f in wide.items() if f in fns and g not in fns})
    changed = list(wide)
    # N6/D10: a python file this suite's trace ran functions of counts only when the change touches one of them (its
    # top level included): a one-function change to kitcore/steps.py picked every suite that imports kit.py
    hit = sorted({wide[f] for f in own & set(changed)
                  if not (fns and f in fns and f in ran and not (fns[f] & set(ran[f])))})
    # a folder it listed: its names change only when a file is added or deleted there (None: not known, any change)
    hit += sorted({wide[f] for f in changed for d in deps.get("lists") or [] if f.startswith(d.rstrip("/") + "/")
                   and (listing is None or wide[f] in listing)} - set(hit))
    if not hit:                                        # orch15 (a): a land whose selection missed this suite once
        gap = gaps_read()
        hit = sorted(f for f in changed if name in gap.get(f, {}))
        if hit:
            return "touches (a land's selection missed it once, at %s): %s" % (gap[hit[0]][name][:9], ", ".join(hit[:3]))
    return ("touches: " + ", ".join(hit[:3]) + (" and %d more" % (len(hit) - 3) if len(hit) > 3 else "")) if hit else ""


def gaps_read(root=REPO_ROOT):
    """{path: {suite: land}}: the selection gaps a red on main recorded (orch15 (a)), read once a run."""
    key = ("gaps", root)
    if key not in _REG:
        st, p = kitcore_module("suite_store"), register_path(root)
        _REG[key] = st.gaps(p) if st and p and hasattr(st, "gaps") else {}
    return _REG[key]


def pick_since(memo, name, files, changed, fns=None, listing=None):
    """A land's selection (--since): why this suite runs on the files changed since a commit, '' when none of what it
    rests on changed or (D22) it already passed on these very contents, here or in any worktree; None: not picked."""
    reason = why_since(memo, name, changed, fns, listing)
    if reason == "never passed here":
        hit = untraced_hit(name, [f for f in changed if counts(f, name)], fns)
        reason = ("never passed here; " + hit) if hit else None
    if reason and why(memo, name, files) == "":
        return ""
    return reason


def trunk_name(root=REPO_ROOT):
    try:
        with open(os.path.join(root, ".kit", "config.json"), encoding="utf-8") as fh:
            return str(((json.load(fh) or {}).get("kit") or {}).get("main_branch") or "main")
    except (OSError, ValueError):
        return "main"


def main_ref(root=REPO_ROOT, rev=None):
    """CL85: the commit a failed suite is rerun on: `rev`, else origin/<trunk>; None when there is none here."""
    rev = rev or "origin/" + trunk_name(root)
    r = subprocess.run(["git", "-C", root, "rev-parse", "-q", "--verify", rev + "^{commit}"], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None


def autoload(e, root=REPO_ROOT):
    """CL52: a suite's environment `e` (changed in place) makes its own process remove the temp folders it makes
    (tests/temp_cleanup.py, by `root`'s tests/autoload/sitecustomize.py), whether or not its file imports it."""
    d = os.path.join(root, "tests", "autoload")
    if os.path.isfile(os.path.join(d, "sitecustomize.py")):
        e["PYTHONPATH"] = os.pathsep.join([d] + [p for p in (e.get("PYTHONPATH") or "").split(os.pathsep) if p and p != d])
        e.pop("KIT_AUTOLOAD_SUITE", None)          # the suite is the first process to load it, wherever the run started
    return e


# RM1: what a main recheck keeps of the run's environment: the test guards the run sets, nothing of the part's session
MAIN_KEEP = ("KIT_TEST", "KIT_NO_FUNNEL", "KIT_BIN_DIR", "KIT_JOBS_DIR")
# signal: the bisect stops at the suite's last green note or its first commit; 40 trunk commits back only bounds a
# search with no note to stop it (6 runs of the suite at most)
CULPRIT_SCAN = 40


def main_env(env, tree):
    """RM1: the environment a suite is rerun in on main: the run's, without what a part's session or shell added (any
    KIT_ variable but the run's own guards, PYTHONPATH), and with main's own test guard."""
    e = {k: v for k, v in env.items() if k not in SESSION_VARS and k != "PYTHONPATH"
         and (not k.startswith("KIT_") or k in MAIN_KEEP)}
    guard = os.path.join(tree, "kit", "test_guard.py")
    if os.path.isfile(guard):
        e["KIT_TEST_GUARD"] = guard
    return e


# signal: git's own exit decides; the timeout only stops an unshallow fetch that hangs on the network
UNSHALLOW_S = 300


def full_history(root=REPO_ROOT):
    """RA1 (orchestrator 8, 2026-12-05: test_ia1_integrated failed on a web session's shallow clone, LW1's history cut,
    and passed on a full one, so RM1 confirmed a false red): True when this clone has its whole history, fetching it
    once (`--unshallow`) when it is shallow; False when it stays shallow: then nothing is confirmed red on main here."""
    shallow = lambda: _git(root, "rev-parse", "--is-shallow-repository").stdout.strip() == "true"
    if not shallow():
        return True
    _git(root, "fetch", "-q", "--unshallow", "origin", timeout=UNSHALLOW_S)
    return not shallow()


class MainCheck:
    """CL85: a failed suite rerun alone on the trunk as origin has it. Red there too, it is not this change's: it is
    "red on main" (2026-11-29: five suites were red on main and every part that met one called it pre-existing and
    moved on). One throwaway worktree for the whole run, removed at the end.

    RM1 (2026-12-04: tests/test_cl16_board_in_git.py filed four red steps in a day, three green again within hours): a
    suite is red on main only when it fails there `times` times in a row, each run alone (`run` starts it only when no
    other suite is running), in a clean worktree of origin/<trunk> fetched first, in a clean environment (main_env).
    A pass there is noted (`green`): resume then closes an open red step for it (`step_new.red_close_green`)."""

    # signal: the call's own exit decides; the timeout only stops a call that hangs; each suite is stopped at
    # SUITE_LIMIT 600 s first
    def __init__(self, sha, env, work, root=REPO_ROOT, timeout=1800, times=2, fetch=None):
        self.sha, self.env, self.work, self.root, self.timeout, self.tree, self.seen = sha, env, work, root, timeout, None, {}
        self.times, self.fetch, self.green, self.runs = max(1, times), fetch, [], []

    def _tree(self):
        if self.tree is None:
            if self.fetch:                                 # RM1: the trunk as origin has it now, not as last fetched
                t = trunk_name(self.root)
                # signal: git's own exit decides; the timeout only stops a git call that hangs on the network
                _git(self.root, "fetch", "-q", "--no-tags", "origin", "+refs/heads/%s:refs/remotes/origin/%s" % (t, t), timeout=30)
                self.sha = main_ref(self.root, self.fetch) or self.sha
            if not full_history(self.root):                 # RA1: a shallow clone's main is cut: no red confirmed on it
                self.tree = ""
                return self.tree
            d = os.path.join(self.work, "main-tree")
            r = subprocess.run(["git", "-C", self.root, "worktree", "add", "-q", "--detach", d, self.sha], capture_output=True, text=True)
            self.tree = d if r.returncode == 0 else ""
        return self.tree

    def _once(self, name, cmd, d):
        tmp = os.path.join(self.work, "main-tmp-" + re.sub(r"\W+", "-", name))
        os.makedirs(tmp, exist_ok=True)
        e = autoload(dict(main_env(self.env, d), TMPDIR=tmp, TMP=tmp, TEMP=tmp), d)
        own = os.path.join(d, "scripts", "run_all_tests.py")
        if os.path.isfile(own):
            # orch15 (the owner, 2026-12-12: "the red itself is a failure or done is a failure"): a red on main is
            # main's own, run by main's own runner and kit from main's checkout, nothing of this run's (its bin, jobs
            # and venv); R1j's own runner bug was called red on main when the merged tree's ran main's suite
            e = {k: v for k, v in e.items() if k not in ("KIT_BIN_DIR", "KIT_JOBS_DIR")}
            cmd = [sys.executable, own, "--main", "none", "--keep-going", name]
        try:
            res = subprocess.run(cmd, cwd=d, env=e, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                                 timeout=self.timeout, start_new_session=True).returncode != 0
        except (OSError, subprocess.SubprocessError):
            res = None
        shutil.rmtree(tmp, ignore_errors=True)
        self.runs.append((name, res))
        return res

    def red(self, name, cmd):
        """True: it fails on main every time; False: it passes there once, or main has no such suite; None: it could
        not be run there."""
        if name in self.seen:
            return self.seen[name]
        d = self._tree()
        if not d:
            res = None
        elif not os.path.exists(os.path.join(d, name)):
            res = False                                    # a suite the change adds: its failure is the change's
        else:
            for _ in range(self.times):
                res = self._once(name, cmd, d)
                if res is not True:
                    break
            if res is False:
                self.green.append(name)
        self.seen[name] = res
        return res

    def culprit(self, name, cmd, scan=CULPRIT_SCAN):
        """orch15 (a): the trunk commit that turned `name` red: bisected with main's own runner over the first-parent
        trunk commits since the last one it was noted green on (or since it was added), at most `scan` back. (sha,
        subject) or ("", why)."""
        line = _git(self.root, "rev-list", "--first-parent", "-n", str(scan), self.sha).stdout.split()
        cand = []
        for c in line:
            n = note_read(self.root, c, fetch=False)
            if name in (n.get("passed") or {}):
                break
            if _git(self.root, "cat-file", "-e", "%s:%s" % (c, name)).returncode:
                break                                     # before the suite existed: its first commit is the culprit
            cand.append(c)
        if not cand:
            return "", "no trunk commit since its last green to search"
        lo, hi = 0, len(cand) - 1                         # cand[0] (newest) is red; find the oldest red one
        while lo < hi:
            mid = (lo + hi + 1) // 2
            d = os.path.join(self.work, "bisect-%s" % cand[mid][:9])
            if _git(self.root, "worktree", "add", "-q", "--detach", d, cand[mid]).returncode:
                return "", "could not check out %s" % cand[mid][:9]
            try:
                red = self._once(name, cmd, d)
            finally:
                subprocess.run(["git", "-C", self.root, "worktree", "remove", "--force", d], capture_output=True)
            if red:
                lo = mid
            else:
                hi = mid - 1
        c = cand[lo]
        return c, _git(self.root, "log", "-1", "--format=%s", c).stdout.strip()

    def close(self):
        if self.tree:
            subprocess.run(["git", "-C", self.root, "worktree", "remove", "--force", self.tree], capture_output=True)
            self.tree = None


FLAKY_REF = "claims/flaky/"   # F1: one file a flaky suite on board-mirror (kitcore.land_claims FLAKY: who, which kit, when)


class Flaky:
    """F1 (the owner, 2026-12-10: "a flaky test is known once, not fixed by every session"): a suite that fails in a run
    and passes when rerun alone (on main, then on this tree) is flaky. The runner records it, no model call, as a claim
    file `claims/flaky/<suite>.json` on board-mirror (kitcore.land_claims, the same on every platform: FL1): the first
    writer wins. It names the session, which may fix it. A later run still runs the suite; a failure of a known one
    says "flaky (known, taken by S)" and never fails the run. A runner copied alone (no kitcore): no claim, said."""

    # signal: a suite's own pass or fail decides; 600 s is the one-suite cap (D5: a suite over 10 minutes goes)
    def __init__(self, root=REPO_ROOT, env=None, work=None, timeout=600):
        self.root, self.env, self.work, self.timeout = root, env or {}, work or tempfile.gettempdir(), timeout
        self._known = None
        self._lc = kitcore_module("land_claims", root) or kitcore_module("land_claims")

    def known(self, name):
        """The session that holds the claim on this suite, or None when it is not known flaky."""
        if self._known is None:                       # once a run: what origin's board branch knows
            self._known = {}
            for c in (self._lc.claims(self.root, self._lc.FLAKY) if self._lc else []):
                self._known[str(c.get("key"))] = c.get("session") or c.get("who") or "?"
        return self._known.get(name.replace(os.sep, "/"))

    def passes_alone(self, cmd):
        """True when the suite passes run alone on this tree now (its own temp folder)."""
        tmp = tempfile.mkdtemp(prefix="flaky-", dir=self.work)
        e = autoload(dict(self.env, TMPDIR=tmp, TMP=tmp, TEMP=tmp), self.root)
        try:
            return subprocess.run(cmd, cwd=self.root, env=e, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                  stdin=subprocess.DEVNULL, timeout=self.timeout, start_new_session=True).returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def claim(self, name, session=None):
        """(holder, new): the claim on this suite, made now by this session when no one holds it ((me, True)), else the
        one that does ((S, False))."""
        have = self.known(name)
        if have is not None:
            return have, False
        me = session or os.environ.get("CLAUDE_CODE_SESSION_ID") or os.environ.get("CLAUDE_CODE_REMOTE_SESSION_ID") or \
            os.environ.get("KIT_SESSION_ID") or "unknown"
        if self._lc is None:
            return me, True
        kit = _git(self.root, "rev-parse", "--short", "HEAD").stdout.strip() or "?"
        key = name.replace(os.sep, "/")
        taken, h = self._lc.claim(self.root, self._lc.FLAKY, key, who=me, session=me, kit=kit, flaky=key)
        self._known = None
        holder = me if taken else (h.get("session") or h.get("who") or "?")
        return holder, holder == me


def note_green(root, sha, names, skip=False, red=False):
    """RM1: suites seen passing on `sha` (main) noted on it, as a full run notes its passes: what resume reads to close a
    red step. `skip`: the full run on that very commit already notes them. `red`: seen red there instead (twice,
    alone): an older pass on the same commit no longer closes its step."""
    if skip or not sha or not names:
        return False
    n = note_read(root, sha, fetch=False)
    passed = dict(n.get("passed") or {})
    failed = [x for x in n.get("failed") or [] if x not in names]
    for x in names:
        if red:
            passed.pop(x, None)
        else:
            passed.setdefault(x, 0)
    n.update(passed=passed, failed=failed + (sorted(set(names)) if red else []))
    n.setdefault("commit", sha)
    return note_write(root, sha, n)


class Listeners:
    """Small venvs, one per suite at a time, whose every python loads scripts/test_trace.py (also `-I`, also with a clean
    environment) and writes to that suite's file."""

    def __init__(self, out=print):
        self.free, self.n, self.why = [], 0, ""
        self.out = out

    def take(self, trace):
        """(its python, itself) or ("", None) when a venv cannot be made or hears nothing."""
        d = self.free.pop() if self.free else self._make()
        if not d:
            return "", None
        with open(os.path.join(self._site(d), "kit_test_trace.txt"), "w", encoding="utf-8") as fh:
            fh.write(trace + "\n" + REPO_ROOT + "\n")
        return os.path.join(d, "bin", "python3"), d

    def _site(self, d):
        return os.path.join(d, "lib", "python%d.%d" % sys.version_info[:2], "site-packages")

    def _make(self):
        if self.why:
            return None
        self.n += 1
        d = os.path.join(REPO_ROOT, ".kit", "run", "test-venv-%d.%d-%d" % (sys.version_info[0], sys.version_info[1], self.n))
        py = os.path.join(d, "bin", "python3")
        try:
            if not os.path.exists(py):
                import venv
                venv.EnvBuilder(with_pip=False, symlinks=True, system_site_packages=True).create(d)
            shutil.copyfile(os.path.join(REPO_ROOT, "scripts", "test_trace.py"), os.path.join(self._site(d), "kit_test_trace.py"))
            with open(os.path.join(self._site(d), "kit_test_trace.pth"), "w", encoding="utf-8") as fh:
                fh.write("import kit_test_trace\n")
            heard = os.path.join(d, "heard")                   # it must hear an isolated child, or nothing it says counts
            with open(os.path.join(self._site(d), "kit_test_trace.txt"), "w", encoding="utf-8") as fh:
                fh.write(heard + "\n" + REPO_ROOT + "\n")
            with open(heard, "w"):
                pass
            # signal: the trace helper's own exit decides; the number only stops a hung child
            subprocess.run([py, "-I", os.path.join(REPO_ROOT, "scripts", "test_trace.py")], timeout=30, env={"PATH": os.defpath})
            with open(heard, encoding="utf-8") as fh:
                if "mod scripts/test_trace.py" not in fh.read():
                    raise RuntimeError("it hears nothing")
            return d
        except Exception as e:
            self.why = str(e) or type(e).__name__
            self.out("no listener (%s): every suite runs again next time" % self.why)
            return None


# The orchestrator, 2026-12-10: a fresh worktree borrowed only what main's suites read, never their passes, and picked 136
# suites. One register every worktree of the clone shares: a suite's pass keyed by the hashes of the files its trace read.
# CT1 (the owner: "Or find index ?"): it lives in the find index's SQLite file (kitcore.suite_store), with the traces and
# the call graph's facts: one store, not two.
REGISTER_KEEP = 4                  # signal: the last few passes a suite had (a branch and the trunk each keep theirs)
_REG = {}
_PENDING = []                      # passes the store could not take yet (a find catch-up held its lock): sent with the next
_PENDING_ERR = [""]


def register_path(root=REPO_ROOT):
    """The store's file (the main checkout's .kit/run/find.sqlite), '' without the kit or a git clone."""
    st = kitcore_module("suite_store")
    return st.path(root) if st else ""


def register_read(root=REPO_ROOT):
    """{suite: [{deps, stamps, at, tree}]}, read once a run."""
    if root not in _REG:
        p = register_path(root)
        st = kitcore_module("suite_store")
        # TR1: a fresh clone first takes the traces land wrote, into its own store only (a test's store never takes them)
        if p and st and hasattr(st, "pull") and traces_fresh() and os.path.abspath(p) == os.path.abspath(st.path(root) or "-"):
            said = st.pull(root, p)
            if said:
                print(said, file=sys.stderr, flush=True)
        _REG[root] = st.passes(p) if p and st else {}
    return _REG[root]


def traces_fresh():
    """TR1: True where the trace store lives one session (platform row `trace_store`; KIT_TRACES=pull forces it)."""
    if os.environ.get("KIT_TRACES") in ("pull", "off"):
        return os.environ["KIT_TRACES"] == "pull"
    if os.environ.get("KIT_TEST"):                     # a suite's own runner never fetches (its store is its fixture)
        return False
    pl = kitcore_module("platform")
    try:
        return bool(pl) and pl.rule("trace_store") == "fresh"
    except Exception:  # noqa: BLE001 - no answer: the store as it is
        return False


def register_hit(name, files, root=REPO_ROOT):
    """True when a pass of this suite was recorded on files whose contents are these, in any worktree."""
    for x in register_read(root).get(name) or []:
        # D22: the keys it counts now (a pass noted before a log was left out still matches)
        if isinstance(x, dict) and x.get("deps") and x.get("stamps") and all(
                x["stamps"].get(k) == v for k, v in stamps(x["deps"], files, name).items()):
            return True
    return False


def register_pass(name, deps, st, root=REPO_ROOT, wait=None):
    """A pass, written into the shared store with the ones it could not take before; '' when all are written, else
    what failed (they stay pending: register_flush says what is left at the end of a run)."""
    p = register_path(root)
    store = kitcore_module("suite_store")
    if st:
        _PENDING.append((name, deps, st, REPO_ROOT))
    if p and store and _PENDING:
        err = store.add_passes(p, list(_PENDING), keep=REGISTER_KEEP, wait=store.WRITE_WAIT if wait is None else wait)
        if not err:
            del _PENDING[:]
        _PENDING_ERR[0] = err
    _REG.pop(root, None)
    return _PENDING_ERR[0] if _PENDING else ""


def register_flush(root=REPO_ROOT):
    """At the end of a run: the passes still pending, one more try (a longer wait); a line saying what is not kept, or ''."""
    if not _PENDING:
        return ""
    n, err = len(_PENDING), register_pass(None, None, None, root, wait=60)
    return ("store: %d pass(es) not kept in %s (%s): those suites run again in another worktree" % (n, register_path(root), err)
            if err else "")


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def main_checkout_memo(root=REPO_ROOT):
    """N6/D10: the record of this clone's main checkout (a worktree's git common dir's parent), when `root` is another
    worktree of it: {} otherwise. A part's fresh worktree had no record, so 104 of 113 suites were picked by reading."""
    r = _git(root, "rev-parse", "--path-format=absolute", "--git-common-dir")
    common = r.stdout.strip() if r.returncode == 0 else ""
    main = os.path.dirname(common) if common.endswith(os.sep + ".git") else ""
    if not main or os.path.realpath(main) == os.path.realpath(root):
        return {}
    return _read_json(os.path.join(main, ".kit", "run", "tests.json"))


def load_memo():
    """This tree's record; a suite it never traced takes what the main checkout's trace says it reads (`deps` only,
    marked `borrowed`: it never says the suite passed here)."""
    d = _read_json(MEMO)
    for name, m in main_checkout_memo().items():
        if isinstance(m, dict) and m.get("deps") and not (d.get(name) or {}).get("deps"):
            d.setdefault(name, {}).update(deps=m["deps"], borrowed=True)
    # CT1: a suite neither traced here nor in the main checkout takes its newest trace from the store (any worktree's)
    for name, rows in register_read().items():
        if rows and isinstance(rows[-1], dict) and rows[-1].get("deps") and not (d.get(name) or {}).get("deps"):
            d.setdefault(name, {}).update(deps=rows[-1]["deps"], borrowed=True)
    return d


def save_memo(memo):
    try:
        os.makedirs(os.path.dirname(MEMO), exist_ok=True)
        with open(MEMO + ".tmp", "w", encoding="utf-8") as fh:
            json.dump(memo, fh, indent=1, sort_keys=True)
        os.replace(MEMO + ".tmp", MEMO)
    except OSError:
        pass


NOTES_REF = "kit-tests"   # git notes: the suites seen green (or red) on a trunk commit (RM1: a recheck there; pushed)


# signal: the call's own exit decides; the timeout only stops a call that hangs
def _git(root, *a, timeout=30):
    try:
        return subprocess.run(["git", "-C", root] + list(a), capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError) as e:
        return subprocess.CompletedProcess(a, 1, "", str(e))


def run_commit(root):
    """(commit, why_not): the commit a full run's passes count for, or None and why (uncommitted changes to tracked
    files: a pass is only worth something for code that is in a commit)."""
    head = _git(root, "rev-parse", "HEAD")
    if head.returncode != 0:
        return None, "no commit here"
    dirty = _git(root, "status", "--porcelain", "--untracked-files=no").stdout.strip()
    if dirty:
        return None, "uncommitted changes (%d files): this run starts fresh and is not saved" % len(dirty.splitlines())
    return head.stdout.strip(), ""


def note_read(root, commit, fetch=True):
    """What a full run on `commit` already did: {"passed": {suite: seconds}, "failed": [...], ...} ({} for none)."""
    if fetch:
        # signal: git's own exit decides; the number only stops a git hung on the network
        _git(root, "fetch", "-q", "origin", "+%s:refs/notes/%s" % (remote_ref("refs/notes/" + NOTES_REF), NOTES_REF), timeout=20)
    r = _git(root, "notes", "--ref", NOTES_REF, "show", commit)
    try:
        d = json.loads(r.stdout) if r.returncode == 0 else {}
    except ValueError:
        d = {}
    return d if isinstance(d, dict) else {}


def note_write(root, commit, note):
    """Record the run's progress on the commit (local at once; pushed by note_push)."""
    return _git(root, "-c", "user.name=board kit", "-c", "user.email=kit@localhost",
                "notes", "--ref", NOTES_REF, "add", "-f", "-m", json.dumps(note, sort_keys=True), commit).returncode == 0


def note_push(root, wait=False):
    """Push the notes so another session or device resumes the run; detached unless `wait`."""
    cmd = ["git", "-C", root, "push", "-q", "origin", "refs/notes/%s:%s" % (NOTES_REF, remote_ref("refs/notes/" + NOTES_REF))]
    try:
        if wait:
            # signal: git's own exit decides; the number only stops a git hung on the network
            return subprocess.run(cmd, capture_output=True, timeout=60).returncode == 0
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                         start_new_session=True)
        return True
    except (OSError, subprocess.SubprocessError):
        return False


FAIL_WHY = {}            # R8: {suite: its failing tests and why}, filled as each suite ends, said on its SUMMARY line


def tail(text, n=60):
    lines = text.rstrip().splitlines()
    i = next((k for k, x in enumerate(lines) if x.startswith(("ERROR: ", "FAIL: ", "FAIL "))), None)
    if i is not None:
        fails = [x for x in lines if x.startswith("FAIL ")]
        lines = fails[:20] if fails and not any(x.startswith("Traceback") for x in lines[i:]) else lines[max(0, i - 1):]
    return "\n".join(lines[:n] if i is not None else lines[-n:])


TOOL_DIRS = re.compile(r"^claude-\d+$")   # Claude Code's own folder ($TMPDIR/claude-<uid>), made by any `claude` it runs


def strays(tmp, pgid):
    """{pid: command} of the processes a finished suite left running: its process group, and (Linux) any process whose
    TMPDIR is the suite's own folder, even one that left the group (start_new_session)."""
    out = {}
    try:
        pids = [int(x) for x in os.listdir("/proc") if x.isdigit()]
    except OSError:
        pids = []
    mark = ("TMPDIR=" + tmp).encode()
    for pid in pids:
        try:
            with open("/proc/%d/environ" % pid, "rb") as fh:
                env = fh.read().split(b"\0")
            mine = mark in env
            if not mine and os.getpgid(pid) != pgid:
                continue
            with open("/proc/%d/cmdline" % pid, "rb") as fh:
                cmd = [x.decode("utf-8", "replace") for x in fh.read().split(b"\0") if x]
            with open("/proc/%d/stat" % pid, "rb") as fh:
                if fh.read().rsplit(b")", 1)[-1].split()[0] == b"Z":
                    continue                     # a zombie holds nothing
        except (OSError, ValueError, IndexError):
            continue
        out[pid] = " ".join(os.path.basename(c) if i == 0 else c for i, c in enumerate(cmd[:3]))[:80]
    if not pids:                                 # no /proc: the group alone
        try:
            os.killpg(pgid, 0)
            out[-pgid] = "process group %d" % pgid
        except OSError:
            pass
    return out


def leftovers(tmp, pgid):
    """CL52: (left, swept) of a finished suite: `left` what fails it, the folders it left in its own temp folder and its
    processes still running (killed here); `swept` the plain files the kit's scripts keep there by name (a lock, a
    flag), removed with the folder."""
    try:
        names = sorted(os.listdir(tmp))
    except OSError:
        names = []
    left = [n + "/" for n in names if os.path.isdir(os.path.join(tmp, n)) and not os.path.islink(os.path.join(tmp, n))
            and not TOOL_DIRS.match(n)]
    swept = [n for n in names if n + "/" not in left and not TOOL_DIRS.match(n)]
    procs = strays(tmp, pgid)
    for pid in procs:
        try:
            os.killpg(-pid, signal.SIGKILL) if pid < 0 else os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    left += ["process: " + c for c in procs.values()]
    return left, swept


# D5 (the owner, 2026-11-29): "no test run takes 20 minutes ... any single suite over 10 min goes at once". Every run,
# not only land's, stops a suite past SUITE_LIMIT, reruns it alone, and fails it "too long" if it is past it alone too.
# measured: the owner's rule D5 (ledger, 2026-11-29) after a 20-minute test run; the full suite run on 2026-12-04
# timed each suite (.kit/run/tests.json; measure_limits.py suites)
SUITE_LIMIT = 600


def suite_limit(given=0):
    """The seconds a suite may take: `--max-seconds` when it is lower, never more than SUITE_LIMIT (D5)."""
    try:
        g = float(given or 0)
    except (TypeError, ValueError):
        g = 0
    return min(g, SUITE_LIMIT) if g > 0 else SUITE_LIMIT


# D32 (the owner, 2026-12-12: "So red should never depend on a container ?"): every suite starts the same, wherever the
# runner runs: the markers a container sets are removed, a neutral platform is named (a suite that tests a platform
# names its own), and what the kit records about this checkout (the board tool it used) is the suite's own folder's
CONTAINER_ENV = ("CLAUDECODE", "CLAUDE_CODE_REMOTE", "CLAUDE_CODE_REMOTE_SESSION_ID", "CLAUDE_CODE_SESSION_ID", "CLAUDE_PID",
                 "CLAUDE_PROJECT_DIR", "CLAUDE_CODE_ENTRYPOINT", "AGY_PID", "AGY_WEB", "AGY_REMOTE", "ANTIGRAVITY_AGENT",
                 "ANTIGRAVITY_CONVERSATION_ID", "JULES_SESSION_ID", "CODEX_CLOUD_TASK_ID", "KIT_REMOTE", "KIT_HOST", "KIT_CLI",
                 "KIT_SESSION_ID", "KIT_POST", "KIT_ROLE", "KIT_ACTOR", "KIT_BOARD_URL", "KIT_BOARD_PORT", "KIT_BOARD_TOKEN",
                 "KIT_BOARD_REPO", "KIT_ARTIFACT_URL")
NO_PROBE = "KIT_NO_PROBE"   # kit/kitcore/platform.py NO_PROBE_VAR: no signal from the env is cli on a computer, everywhere


def same_start(e, run_dir):
    """D32: a suite's environment, the same in a fresh cloud container, a warm one and on a computer."""
    for k in CONTAINER_ENV:
        e.pop(k, None)
    if PLATFORM_ROW:
        e["KIT_PLATFORM"] = PLATFORM_ROW        # O5a: --platform ROW, the row land owes
    else:
        e.pop("KIT_PLATFORM", None)             # a suite that fakes a platform (CLAUDE_CODE_REMOTE=true) is never overruled
    e[NO_PROBE] = "1"
    e["KIT_ARTIFACT_DIR"] = os.path.join(run_dir, "artifact")
    return e


def run(todo, memo, files, jobs, env, out=print, listen=True, on_done=None, work=None, main=None, max_s=None,
        on_red=None, needs=None, unchecked=None, flaky=None, stop=True):
    """The results: the suites run, at most `jobs` at once, never held behind a canary; D31 (`stop`): after the first
    failure (a suite red here, or red on main) no other suite starts, each left is a result "not-run" (ok None), and a
    flaky or not-checked suite is no failure. `on_done(name, ok, seconds)` after each suite. CL52: each suite has its own temp
    folder (TMPDIR) under the run's folder `work`; what it leaves there fails it, named in its result line, and the
    run's folder is removed at the end, whatever happened. CL85: `main` (a MainCheck): a failed suite is rerun there
    alone; red there too, it is "red on main" (its result's third field is "red-main"): `on_red(name)` and the run goes
    on. `max_s`: a suite past it is stopped, its result "slow" (the caller reruns it alone). T1: `needs(name, cmd)` (a
    Needs): a suite whose needs are not met here is not started, its result "not-checked" (ok None); one checked in
    part passes with what was not checked named. `unchecked` ({name: (kind, text)}) is filled with both. F1: `flaky` (a
    Flaky): a failed suite known flaky, or one that passes rerun alone on main and then here, is "flaky": said with who
    holds its claim, never a failure of the run."""
    unchecked = {} if unchecked is None else unchecked
    parts = {}
    own_work = work is None
    work = work or tempfile.mkdtemp(prefix="kit-tests-")
    live, results, ears, pending = {}, [], Listeners(out), []
    fail_why = FAIL_WHY
    cmds = {n: c for n, c, _ in todo}
    queue = list(todo)

    def start(name, cmd, folders):
        base = os.path.join(work, re.sub(r"\W+", "-", name))
        log = open(base + ".log", "wb")
        e, venv = dict(env), None
        tmp = base + ".tmp"
        run_dir = base + ".run"
        os.makedirs(tmp, exist_ok=True)
        os.makedirs(run_dir, exist_ok=True)
        e["TMPDIR"] = e["TMP"] = e["TEMP"] = tmp
        e["KIT_RUN_DIR"] = run_dir
        same_start(e, run_dir)
        autoload(e)
        if folders is None and listen:
            py, venv = ears.take(base + ".trace")
            if py:
                cmd = [py] + cmd[1:]
                e["PATH"] = os.path.dirname(py) + os.pathsep + env.get("PATH", "")
        p = subprocess.Popen(cmd, cwd=REPO_ROOT, env=e, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, start_new_session=True)
        live[p] = (name, folders, base, log, time.monotonic(), venv, tmp)

    def kill(p):
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except OSError:
            pass
        p.wait()

    def finish(name, folders, base, dt, rc, left, text, red, holder=None):
        ok = rc == 0 and not left
        if holder is not None and not ok:              # F1: flaky, not this change's: said, never a failure
            results.append((name, False, dt, "flaky"))
            out(suite_lines.head("FLAKY", name, " (%.1f s): %s" % (dt, suite_lines.flaky_words(*holder))))
            memo.setdefault(name, {}).update(seconds=round(dt, 1), failed=True)
            save_memo(memo)
            if on_done:
                on_done(name, False, dt)
            return
        results.append((name, ok, dt, "red-main" if red else ""))
        if not ok:
            fail_why[name] = suite_lines.failure_why(text)  # R8: the SUMMARY line says which test and why
        n = re.search(r"^Ran (\d+) tests?", text, re.M)
        skip = re.findall(r"^SKIP.*$", text, re.M)
        part = parts.pop(name, None) if ok else None
        if part:
            unchecked[name] = ("part", part_text(part))
        out(suite_lines.head("PASS" if ok else ("RED ON MAIN" if red else "FAIL"), name, " (%s%.1f s)%s%s%s" % ((n.group(1) + " tests, ") if n else "", dt,
                                        (" " + skip[0][:90]) if skip else "",
                                        (" LEFT %d: %s%s" % (len(left), ", ".join(left[:4]),
                                         ", ..." if len(left) > 4 else "")) if left else "",
                                        (" partly not checked here: " + part_text(part)) if part else "")))
        if env.get("KIT_TESTS_VERBOSE"):           # CL80: the test names, for done to read
            out("\n".join(l for l in text.splitlines() if re.match(r"(?:test\w* \(|.* \.\.\. \w|(?:FAIL|ERROR): |(?:not )?ok \d+ - )", l)))
        m = memo.setdefault(name, {})
        m["seconds"] = round(dt, 1)
        m.pop("partly", None)
        if part:                                    # T1: what was not checked is remembered, so it runs again once it can
            m["partly"] = sorted({n for u in part.values() for n in u})
        if ok and (listen or folders is not None):
            deps = {"files": sorted(files.under(*folders)), "lists": []} if folders is not None else read_trace(base + ".trace", files, name)
            if deps:
                deps["files"] = sorted(set(deps["files"]) | ({name} if os.path.exists(os.path.join(REPO_ROOT, name)) else set()))
                fresh = not files.touched([f for f in deps["files"] if counts(f, name)] + list(deps.get("fns", {})),
                                          time.time() - dt)
                m.update(deps=deps, stamps=stamps(deps, files, name) if fresh else {}, failed=False)
                m.pop("borrowed", None)
                register_pass(name, deps, m["stamps"])
        elif ok:
            m["failed"] = False                     # not listened to: what it rests on stays as last noted
        else:
            m["failed"] = True
            if rc != 0:
                out("\n" + tail(text) + "\n")
            if red:                                 # CL85: not this change's: a step on the board, the run goes on
                out(suite_lines.red_line(name, main.sha[:9], main.times))
                if hasattr(main, "culprit"):        # orch15 (a): the land that turned it red, named
                    c, subj = main.culprit(name, [sys.executable, "-m", "unittest", "discover", "-s", "tests",
                                                  "-p", os.path.basename(name)])
                    out("  %s turned red at %s (%s): its land's selection missed it; the fix lands first (D9)" % (
                        name, c[:9], subj) if c else "  %s: the land that turned it red not found (%s)" % (name, subj))
                    if c:                           # its files select the suite from now on, here and on kit-traces
                        st = kitcore_module("suite_store")
                        its = _git(REPO_ROOT, "diff", "--name-only", c + "^", c).stdout.split()
                        if st and hasattr(st, "add_gaps") and not st.add_gaps(register_path(), [(f, name, c) for f in its]):
                            out("  %s: recorded, a change to %s selects it next time" % (name, ", ".join(its[:4]) or "?"))
                if on_red:
                    on_red(name)
        save_memo(memo)
        if on_done:
            on_done(name, ok, dt)

    stopped = []
    try:
        while queue or live or pending:
            # D31 (the owner, 2026-12-12: "The --keep going was so that suites continue from where they stopped when
            # they resume"): the first failure starts no other suite; the ones running end, the rest are "not-run", and
            # the passes kept so far make the same command resume from here
            first = next((r for r in results if r[1] is False and r[3] in ("", "red-main")), None) if stop else None
            if first and not stopped:
                stopped.append(first[0])
                if queue:
                    out("[STOP] %s %s: %d suite(s) not started (D31: a run stops at its first failure; the same command "
                        "resumes from here, the suites that passed are not run again)" % (
                            first[0], "is red on main" if first[3] == "red-main" else "failed", len(queue)))
                results.extend((n, None, 0.0, "not-run") for n, _, _ in queue)
                queue = []
            while queue and len(live) < jobs and not pending:   # RM1: a main recheck waits alone
                name, cmd, folders = queue.pop(0)
                whole, part, err = needs(name, cmd) if needs else (
                    ([os.path.basename(cmd[0])] if not shutil.which(cmd[0]) and not os.path.exists(cmd[0]) else []), {}, "")
                if err:                                    # T1: a need misspelled fails, never skips
                    results.append((name, False, 0.0, ""))
                    out("[FAIL] %s: %s (T1: a need is a fact of kitcore.probe.FACTS, git_ref:<name> or cap:<axis>=<value>)"
                        % (name, err))
                    continue
                if whole:                                  # T1: not run, not passed, never red on main, left pending
                    results.append((name, None, 0.0, "not-checked"))
                    unchecked[name] = ("whole", "needs " + ", ".join(whole))
                    out(suite_lines.head("NOT CHECKED", name, ": needs " + ", ".join(whole)))
                    continue
                if part:
                    parts[name] = part
                start(name, cmd, folders)
            if pending and not live:                   # RM1: no other suite runs now: each failed one is rerun on main
                for args in pending:
                    cmd = cmds.get(args[0]) or []
                    who = flaky.known(args[0]) if flaky is not None else None
                    if who is not None:                # F1: known flaky: still run, its failure said, never blocking
                        finish(*args, red=None, holder=(who, False))
                        continue
                    red = main.red(args[0], cmd) if main is not None else None
                    if red is False and flaky is not None and flaky.passes_alone(cmd):
                        finish(*args, red=None, holder=flaky.claim(args[0]))     # F1: failed once, passes alone twice
                        continue
                    finish(*args, red=red)
                pending = []
                continue
            done = [p for p in live if p.poll() is not None]
            slow = [p for p in live if max_s and p not in done and time.monotonic() - live[p][4] > max_s]
            for p in slow:                                 # CL85: past the limit: stopped here, rerun alone by the caller
                kill(p)
                name, folders, base, log, t0, venv, tmp = live.pop(p)
                log.close()
                leftovers(tmp, p.pid)
                shutil.rmtree(tmp, ignore_errors=True)
                if venv:
                    ears.free.append(venv)
                results.append((name, False, time.monotonic() - t0, "slow"))
                out("[SLOW] %s (over %d s: rerun alone)" % (name, max_s))
            if not done:
                time.sleep(0.05)
                continue
            for p in done:
                name, folders, base, log, t0, venv, tmp = live.pop(p)
                log.close()
                left, swept = leftovers(tmp, p.pid)
                shutil.rmtree(tmp, ignore_errors=True)
                if venv:
                    ears.free.append(venv)
                with open(base + ".log", encoding="utf-8", errors="replace") as fh:
                    text = fh.read()
                dt = time.monotonic() - t0
                if p.returncode != 0 and (main is not None or flaky is not None):
                    pending.append((name, folders, base, dt, p.returncode, left, text))
                    if live:
                        out("[WAIT] %s failed: rerun on main once the %d suite(s) running now end (alone)" % (name, len(live)))
                    continue
                finish(name, folders, base, dt, p.returncode, left, text, None)
    finally:
        for p in list(live):
            kill(p)
        if own_work:
            shutil.rmtree(work, ignore_errors=True)
    return results


# CL52: what test runs leave in the temp folder, by name. /tmp held about 5,600 such folders on a computer with little
# room, each with a project copy and its own board token. The kit's own prefixes are made only by its tests and its
# runner; Python's bare mkdtemp() ("tmp" and 8 letters) is anyone's, so such a folder counts only when it holds what a
# test makes there (a project copy, a board, a git repository).
TEST_PREFIXES = ("kit-tests-", "kit-test-bin-", "kit-test-jobs-", "kit-xdg-", "kit-cl11-", "kit-cl36-", "kit-body-", "kit-ux-",
                 "kit-page-", "kit-demo-", "kit-new-", "kit-back-", "kit-cheap-", "kit-compact-", "kit-mirror-", "kit-sync-db-",
                 "kit-update-board-", "kit-usage-index-", "kitmap-", "cl30-", "cl48-",
                 # the throwaway copies the kit's own commands make (done's breaks, land, pair, a wip save): gone when old
                 "kit-breaks-", "kit-land-", "kit-pair-", "kit-wip-",
                 "playwright-artifacts-", "playwright_chromiumdev_profile-")
TEST_MARKS = (".kit", ".git", ".board", ".claude", "board_data", "board.db", "AGENTS.md", "CLAUDE.md", "repo", "proj",
              "project", "home", "kit")
BARE_TMP = re.compile(r"^tmp[a-z0-9_]{8}$")
# what the kit's hooks keep in the temp folder for a live session (any session working now writes them): not a test's
SESSION_STATE = ("kit-orch-role-", "kit-handover-", "kit-memory-jit-", "kit-ledger-",
                 "kit-say-", "kit-stop-", "kit-post-", "kit-prompt-", "kit-queue-stop-", "kit-typing-",
                 "kit-signal-", "kit-orchestrator-session", "kit-cards-reminder-last")   # P2.4's observe_rules writes these too  # CL83: the hooks' marks of the session running the tests


# signal: a test's temp file that is still there after its suite ended is the stray; 3 s only lets a closing process
# finish deleting
# LQ1: another test run's work folder, or a land's throwaway tree, started beside this one: each removes its own
# (2026-12-10: k2's land gate made this run fail with "[FAIL] left in /tmp ...: kit-tests-mz7ftqj7")
OTHER_RUNS = ("kit-tests-", "kit-land-", "kit-done-")


# signal: a name still there after the settle is left behind; one gone in it was a live process's (CN1, 2026-12-04)
def stray_after(temp_root, temp_before, settle=3.0):
    """The new names in the temp folder that look like a test's and are still there after `settle` seconds: a file a
    live process holds for a moment (usage.py's kit-usage-index-*, made and removed by a push running beside the
    suites) is not left behind (2026-12-04: CN1 reran done three times over one such name)."""
    def look():
        return {n for n in set(os.listdir(temp_root)) - temp_before if (n.startswith(TEST_PREFIXES) or BARE_TMP.match(n)
                or re.match(r"^(?:kit|cl\d)", n)) and not n.startswith(SESSION_STATE)
                and not (n.startswith(OTHER_RUNS) and os.path.isdir(os.path.join(temp_root, n)))}
    first = look()
    if first and settle:
        time.sleep(settle)
        first &= look()
    return sorted(first)


def newest(path):
    """The latest mtime of a folder and of what it holds directly (a live run writes its logs one level down)."""
    t = os.lstat(path).st_mtime
    try:
        with os.scandir(path) as it:
            for e in it:
                try:
                    t = max(t, e.stat(follow_symlinks=False).st_mtime)
                except OSError:
                    pass
    except OSError:
        pass
    return t


def test_leftovers(root=None, older_h=2.0, now=None):
    """[(path, why)] of the folders past test runs left in `root` (the temp folder): a test's name and untouched for
    `older_h` hours (a run going on now is never one), owned by this user."""
    root, now = root or tempfile.gettempdir(), now or time.time()
    out = []
    try:
        entries = list(os.scandir(root))
    except OSError:
        return out
    for e in entries:
        try:
            if not e.is_dir(follow_symlinks=False) or e.stat(follow_symlinks=False).st_uid != os.getuid():
                continue
            if e.name.startswith(TEST_PREFIXES):
                why = "a test run's name (%s*)" % next(x for x in TEST_PREFIXES if e.name.startswith(x))
            elif BARE_TMP.match(e.name):
                inside = set(os.listdir(e.path))
                marks = sorted(inside & set(TEST_MARKS))
                if not marks:
                    continue
                why = "tmp* holding " + ", ".join(marks[:3])
            else:
                continue
            age = (now - newest(e.path)) / 3600
        except OSError:
            continue
        if age >= older_h:
            out.append((e.path, "%s, untouched for %.0f h" % (why, age)))
    return sorted(out)


def clean(argv):
    """`run_all_tests.py --clean [--yes] [--older H] [--root DIR]`: the leftovers of past test runs; a dry run (the list)
    unless --yes."""
    ap = argparse.ArgumentParser(prog="run_all_tests.py --clean")
    ap.add_argument("--clean", action="store_true")
    ap.add_argument("--yes", action="store_true", help="remove them (without it: only the list)")
    ap.add_argument("--older", type=float, default=2.0, help="hours untouched (default 2: a run going on is kept)")
    ap.add_argument("--root", default=None, help="the temp folder (default: this computer's)")
    a = ap.parse_args(argv)
    found = test_leftovers(a.root, a.older)
    for path, why in found:
        print("%s %s  (%s)" % ("removed" if a.yes else "would remove", path, why))
        if a.yes:
            shutil.rmtree(path, ignore_errors=True)
    left = [p for p, _ in found if os.path.exists(p)] if a.yes else []
    print("%d folder(s) of past test runs in %s%s%s" % (
        len(found), a.root or tempfile.gettempdir(), ": removed" if a.yes and found else
        (" (dry run: --yes removes them)" if found else ""), ("; %d could not be removed: %s" % (len(left), ", ".join(left[:5]))) if left else ""))
    return 1 if left else 0


LOGS = os.path.join(REPO_ROOT, ".kit", "run", "test-runs")
KEEP_LOGS = 20   # signal: each run prints its own log's path at its start; older logs only fill the run folder


def logged(argv):
    """BG2/LQ1 (the owner, 2026-12-10: "Anything that can be prebaked into a command ... should be done"): every run
    writes its whole output to a log as it runs, its path the first line printed, so a pipe after the command (`| tail`,
    `| grep`) never hides a run until it ends. The run itself is this script again, its lines copied to both."""
    os.makedirs(LOGS, exist_ok=True)
    path = os.path.join(LOGS, "%s-%d.log" % (time.strftime("%Y%m%d-%H%M%S"), os.getpid()))
    for old in sorted(os.listdir(LOGS))[:-KEEP_LOGS]:
        try:
            os.remove(os.path.join(LOGS, old))
        except OSError:
            pass
    kit = subprocess.run(["git", "-C", REPO_ROOT, "log", "-1", "--format=%h", "--", "kit/kitcore", ".kit/kitcore"],
                         capture_output=True, text=True).stdout.strip()
    print("log: %s (the whole run, written as it runs; kit %s)" % (path, kit or "?"), flush=True)
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))       # stopped: the run below is stopped too
    p = subprocess.Popen([sys.executable, os.path.abspath(__file__)] + list(argv), stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True, bufsize=1, env=dict(os.environ, KIT_TESTS_LOG=path, PYTHONUNBUFFERED="1"))
    try:
        echo = True
        with open(path, "w", encoding="utf-8") as fh:
            for line in p.stdout:
                fh.write(line)
                fh.flush()
                if echo:
                    try:
                        sys.stdout.write(line)
                        sys.stdout.flush()
                    except (BrokenPipeError, ValueError):    # `| head` closed early: the run and its log go on
                        echo = False
                        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return p.wait()
    finally:
        if p.poll() is None:
            p.terminate()
            p.wait()


def through_device(argv):
    """Every run goes through the device's gate (`device.py run --kind tests`): it waits until a test run fits in the
    memory free now and learns what a run takes, so no session puts the computer past what it holds. None when this
    run already is the device's job, or there is no device script; else the exit code of the run it started."""
    if os.environ.get("KIT_DEVICE_JOB") or "--list" in argv:
        return None
    dev = next((p for p in (os.path.join(REPO_ROOT, ".kit", "device.py"), os.path.join(REPO_ROOT, "scripts", "device.py"))
                if os.path.isfile(p)), None)
    if not dev:
        return None
    env = dict(os.environ, KIT_DEVICE_JOB="1")
    return subprocess.run([sys.executable, "-I", dev, "run", "--kind", "tests", "--", sys.executable,
                           os.path.abspath(__file__)] + list(argv), env=env).returncode


FULL_RUN_RULE = ('the owner, 2026-12-05: "running a full test suite is punishable by death. The suite command '
                 "doesn't work if keep going is not added to it. Ever.\"")


def refusal(a, argv):
    """TS1: why this run is refused, with the command to use, or "" when it may run. A full run (--all, or --fresh with
    no suite named) is refused whatever else is asked; any other run needs --keep-going; --list runs nothing."""
    words = [w for w in argv if w not in ("--all", "--fresh") and not w.startswith("--al")]
    if a.all or (a.fresh and not a.words):
        keep = [w for w in words if w != "--keep-going"]
        return ("REFUSED: a full run never runs (%s).\nRun the suites your change touches (it stops at the first failure, D31):\n"
                "    python3 scripts/run_all_tests.py --keep-going%s\n(--list: what that would run)"
                % (FULL_RUN_RULE, "".join(" " + w for w in keep)))
    if not a.keep_going and not a.list:
        return ("REFUSED: every run resumes where the last one stopped (D31): --keep-going is required (%s).\nRun:\n"
                "    python3 scripts/run_all_tests.py --keep-going%s" % (FULL_RUN_RULE, "".join(" " + w for w in words)))
    return ""


def unshallow(root):
    """TS1, the owner (via the orchestrator, 2026-12-05): a shallow clone is forbidden: tests and land never run on
    one. Delegates to kitcore.common.ensure_full_history() when available."""
    for base in (os.path.join(REPO_ROOT, "kit"), os.path.join(REPO_ROOT, ".kit")):
        if os.path.isdir(os.path.join(base, "kitcore")):
            if base not in sys.path:
                sys.path.insert(0, base)
            try:
                from kitcore import common as _kc_common
                return _kc_common.ensure_full_history(root)
            except Exception:
                break
    r = subprocess.run(["git", "-C", root, "rev-parse", "--is-shallow-repository"], capture_output=True, text=True)
    if r.returncode != 0 or r.stdout.strip() != "true":
        return ""
    try:
        # signal: git's own exit decides; the number only stops a git hung on the network (a whole history: the slowest fetch the runner makes)
        f = subprocess.run(["git", "-C", root, "fetch", "-q", "--unshallow", "origin"], capture_output=True, text=True,
                           timeout=900)
    except subprocess.TimeoutExpired:
        return "a shallow clone, and `git fetch --unshallow origin` gave no answer in 900 s"
    again = subprocess.run(["git", "-C", root, "rev-parse", "--is-shallow-repository"], capture_output=True, text=True)
    if f.returncode == 0 and again.stdout.strip() == "false":
        return ""
    return "a shallow clone, and `git fetch --unshallow origin` failed: %s" % ((f.stderr or f.stdout).strip() or "no reason given")


def list_as(platform, listing):
    """T1: `--as PLATFORM --list`: every suite that platform's profile would leave not checked, by its capabilities;
    runs nothing."""
    if not listing:
        print("--as needs --list: it says what a platform would leave not checked, and runs nothing", flush=True)
        return 2
    probe = load_probe()
    if not probe:
        print("--as: no kit/kitcore here to read a profile from", flush=True)
        return 2
    pl = probe.P.norm_platform(platform)
    if not pl:
        print("--as %s: no such platform (%s)" % (platform, ", ".join(probe.P.PLATFORMS)), flush=True)
        return 2
    needs = Needs(platform=pl)
    n = 0
    for name, cmd, _ in suites():
        whole, part, err = needs(name, cmd)
        if whole or part or err:
            n += 1
            print("%-44s %s" % (name, ("not checked on %s: needs %s" % (needs.platform, ", ".join(whole))) if whole else
                                ("partly not checked on %s: %s" % (needs.platform, part_text(part))) if part else "FAIL: " + err))
    print("%d suite(s) not checked, or checked only in part, on %s" % (n, needs.platform))
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "--clean" in argv:
        return clean(argv)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("words", nargs="*")
    ap.add_argument("--all", action="store_true", help="REFUSED (TS1): a full run never runs")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--keep-going", action="store_true", help="required for every run (TS1); it resumes where the last run stopped (D31)")
    ap.add_argument("--fresh", action="store_true", help="with names: run them even if they passed on these files (alone: refused, a full run)")
    ap.add_argument("-j", type=int, default=max(1, (os.cpu_count() or 2) - 1))
    ap.add_argument("--since", default="", help="CL85: the suites the files changed since this commit touch (land, on a merged tree)")
    ap.add_argument("--main", default="", help="CL85: where a failed suite is rerun alone (default origin/<trunk>; 'none': not rerun)")
    ap.add_argument("--max-seconds", type=float, default=0, help="CL85: a suite over this, alone too, fails as too long")
    ap.add_argument("--platform", dest="platform_row", default="", help="O5a: run the suites under this platform row (web, cli, agy)")
    ap.add_argument("--as", dest="as_platform", default="", help="T1, with --list: what this platform would leave not checked")
    a = ap.parse_args(argv)
    global PLATFORM_ROW
    PLATFORM_ROW = str(getattr(a, "platform_row", "") or "").strip()
    no = refusal(a, argv)
    if no:
        print(no, flush=True)
        return 2
    if a.as_platform:
        return list_as(a.as_platform, a.list)
    shallow = "" if a.list else unshallow(REPO_ROOT)
    if shallow:
        print("REFUSED: no test runs on %s (a shallow clone is forbidden: TS1). Make it whole, then run again:\n"
              "    git fetch --unshallow origin" % shallow, flush=True)
        return 2
    if not a.list and not os.environ.get("KIT_TESTS_LOG"):
        return logged(argv)
    rc = through_device(argv)
    if rc is not None:
        return rc
    a.max_seconds = suite_limit(a.max_seconds)          # D5: never past 10 min, whatever is asked
    t0, memo, files, todo, same = time.monotonic(), load_memo(), Files(), [], []
    since_files = None
    if a.since:
        since_files = changed_since(a.since)
        if since_files is None:
            print("--since %s: not a commit here" % a.since)
            return 2
    since_fns = changed_fns(a.since) if a.since else None
    since_listing = added_or_gone(a.since) if a.since else None
    here = []                                          # TS1: what this branch changed, read once, when needed
    needs = Needs()
    all_suites = suites()
    for s in all_suites:
        if since_files is not None:
            reason = pick_since(memo, s[0], files, since_files, since_fns, since_listing)
        elif a.words:
            # a named suite is skipped like any other when it passed on these very files (2026-11-29: CL79 named its
            # 30 suites six times, each run stopped on a suite red on main, and every run ran the passed ones again)
            if not any(w in s[0] for w in a.words):
                reason = None
            elif a.fresh:
                reason = "named"
            else:
                r = why(memo, s[0], files)
                reason = ("named: " + r) if r else ""
        else:
            reason = why(memo, s[0], files)
            if reason == "borrowed":
                if not here:
                    here.append(changed_here())
                if len(here) < 2:
                    here += [changed_fns(here_base()), added_or_gone(here_base())]
                reason = why_since(memo, s[0], here[0], here[1], here[2])
                reason = ("traced in the main checkout; " + reason) if reason else None
            if reason == "never passed here":
                if not here:
                    here.append(changed_here())
                if len(here) < 2:
                    here += [changed_fns(here_base()), added_or_gone(here_base())]
                hit = untraced_hit(s[0], [f for f in here[0] if counts(f, s[0])], here[1])
                reason = ("never passed here; " + hit) if hit else None
        if reason == "" and (memo.get(s[0]) or {}).get("partly"):
            try:                                       # T1: checked in part last time; its needs met here now: again
                if not needs._unmet(memo[s[0]]["partly"]):
                    reason = "checked in part last time; its needs (%s) are met here now" % ", ".join(memo[s[0]]["partly"])
            except ValueError:
                reason = "checked in part last time; a need it named is unknown now"
        if reason:
            todo.append((s, reason))
        elif reason == "":
            same.append(s[0])
    # what failed last time first (it tells soonest), then the long ones (the short ones fill the gaps)
    # signal: a suite's last measured time orders the run; a suite never timed counts as the longest, so it starts
    # first
    todo.sort(key=lambda x: (not (memo.get(x[0][0]) or {}).get("failed"), -float((memo.get(x[0][0]) or {}).get("seconds") or 999)))
    # TS1: a run that would start every suite, with none named, is a full run by another way: refused (a word every
    # suite's name has, "test" or "py", names none of them). Not land's --since run: there each suite was chosen for a
    # file the step changed (static_hit included), and land must keep working
    named = [w for w in a.words if sum(w in x[0] for x in all_suites) < len(all_suites)]
    full = not a.since and not named and len(all_suites) > 1 and len(todo) == len(all_suites)
    # N6: how many were picked by reading their code (no record of a pass here), said in both a list and a run; CT1:
    # one the call graph picked is not read
    read = sum(1 for _, r in todo if str(r).startswith("never passed here; " + READ_WORDS))
    read_line = ("%d of %d picked by reading their code (no record of a pass here)" % (read, len(todo))) if read else ""
    if a.list:
        for s, reason in todo:
            try:
                whole, part, err = needs(s[0], s[1])
            except Exception as e:  # noqa: BLE001
                whole, part, err = [], {}, str(e)
            print("%-44s %s%s" % (s[0], reason, (" (not checked here: needs %s)" % ", ".join(whole)) if whole else
                                  (" (partly not checked here: %s)" % part_text(part)) if part else
                                  (" (FAIL: %s)" % err) if err else ""))
        if a.since:                                    # DL1: the reused ones by name, as the run says them
            for n in sorted(same):
                print(suite_lines.list_line("REUSED", n, suite_lines.REUSED_WHY))
        print("%d to run, %d unchanged since they passed" % (len(todo), len(same)))
        if read_line:
            print(read_line)
        if full:
            print("that run would be refused: it starts every suite (a full run); name the suites it touches")
        return 0
    if full:
        print("REFUSED: this run would start all %d suites: a full run by another way (%s).\nName the suites your change "
              "touches:\n    python3 scripts/run_all_tests.py --keep-going <words of their names>\n(--list: what runs and why)"
              % (len(all_suites), FULL_RUN_RULE), flush=True)
        return 2
    env = {k: v for k, v in os.environ.items() if k not in SESSION_VARS}
    if PLATFORM_ROW:
        env["KIT_PLATFORM"] = PLATFORM_ROW
    env["KIT_NO_FUNNEL"] = "1"
    # CL48: a test run: every write to a board, a board's git copy or a remote outside a temp folder is refused
    # (kit/test_guard.py; the Tide Clock install test reached the real board-mirror on 11-20)
    env["KIT_TEST"] = "1"
    env["KIT_TEST_GUARD"] = os.path.join(REPO_ROOT, "kit", "test_guard.py")   # for a test's hand-made copy of a script
    env.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    # CL52: one folder for the whole run (each suite's TMPDIR, the launchers, the jobs, the logs), removed at the end,
    # also when the run is stopped (Ctrl-C, a kill)
    work = tempfile.mkdtemp(prefix="kit-tests-")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))
    # Every launcher a test install writes goes to a temp dir; the real ~/.local/bin is watched.
    tmp_bin = os.path.join(work, "bin")
    os.makedirs(tmp_bin)
    env["KIT_BIN_DIR"] = tmp_bin
    # the device's jobs the suites see: none (this run is one, and a test of the gate must not count it)
    env["KIT_JOBS_DIR"] = os.path.join(work, "jobs")
    os.makedirs(env["KIT_JOBS_DIR"])
    real_bin = os.path.expanduser("~/.local/bin")
    before = bin_snapshot(real_bin)
    # CL52: what a suite writes straight into the computer's temp folder, past its own TMPDIR (a path written as /tmp)
    temp_root = os.path.dirname(work)
    temp_before = set(os.listdir(temp_root))
    # CL85: a failed suite is rerun alone on the trunk as origin has it: red there too, it is not this change's (the
    # run goes on; land stops on it, P3.1a); not in a done's breaks copy (a fault planted there is the point)
    sha = None if a.main == "none" or os.environ.get("KIT_BREAKS_COPY") else main_ref(REPO_ROOT, a.main or None)
    check = MainCheck(sha, env, work, fetch=None if a.main else "origin/" + trunk_name(REPO_ROOT)) if sha else None
    # F1: a flaky suite is known once (claims/flaky/<suite>.json on board-mirror); not in a done's breaks copy (a planted fault is the point)
    flaky = None if os.environ.get("KIT_BREAKS_COPY") or a.main == "none" else Flaky(REPO_ROOT, env, work, a.max_seconds or 600)
    reds = []

    def on_red(name):
        reds.append(name)
        note_green(REPO_ROOT, check.sha, [name], red=True)          # P3.1a: no RED post; land stops on it

    say = lambda *x: print(*x, flush=True)  # noqa: E731
    if a.since:                                        # LQ1: land's run says what selected each suite, before it runs
        for s, reason in todo:
            say("[WHY] %s: %s" % (s[0], reason))
    if read_line:
        say(read_line)
    unchecked = {}
    try:
        results = run([s for s, _ in todo], memo, files, max(1, a.j), env, say,
                      work=work, main=check, max_s=a.max_seconds or None, on_red=on_red, needs=needs, unchecked=unchecked, flaky=flaky)
        slow = [r[0] for r in results if r[3] == "slow"]
        if slow:                                       # CL85: past the limit with others running: alone now, one at a time
            again = run([s for s in [x for x, _ in todo] if s[0] in slow], memo, files, 1, env, say,
                        listen=False, work=work, main=check, max_s=a.max_seconds, on_red=on_red, needs=needs,
                        unchecked=unchecked, flaky=flaky)
            results = [r for r in results if r[3] != "slow"] + [(n, ok, dt, "too long" if k == "slow" else k) for n, ok, dt, k in again]
            for n, ok, dt, k in again:
                if k == "slow":
                    print(suite_lines.head("FAIL", n, ": over %d s alone here: too long (the owner's rule, 2026-11-29: a suite "
                          "that long is deleted, a short one replaces it)" % a.max_seconds), flush=True)
    finally:
        if check:
            check.close()
        shutil.rmtree(work, ignore_errors=True)
    # RM1: what passed on main itself (a recheck there, or this run on main's own commit, clean) is noted on that commit
    # and closes the open red step for it, if any
    green = []
    if check:
        green = list(check.green)
        if run_commit(REPO_ROOT)[0] == check.sha:      # this run is on main's own commit, clean
            green += [r[0] for r in results if r[1]]
        if green:
            note_green(REPO_ROOT, check.sha, green)
    if green:
        note_push(REPO_ROOT, wait=True)
    changed = bin_changes(before, bin_snapshot(real_bin))
    if changed:
        print("[FAIL] files written to %s by the suites: %s" % (real_bin, ", ".join(changed)))
    strayed = stray_after(temp_root, temp_before)
    if strayed:
        print("[FAIL] left in %s past the suites' own temp folders: %s" % (temp_root, ", ".join(strayed[:8])))
        changed = changed + strayed
    failed = [r[0] for r in results if not r[1] and r[3] not in ("red-main", "not-checked", "flaky", "not-run")]
    not_run = [r[0] for r in results if r[3] == "not-run"]
    flakes = [r[0] for r in results if r[3] == "flaky"]
    red = [r[0] for r in results if r[3] == "red-main"]
    passed = [r[0] for r in results if r[1]]
    in_part = [n for n in passed if (unchecked.get(n) or ("",))[0] == "part"]
    nc = sorted(n for n in unchecked if n not in failed and n not in red and n not in not_run)
    lacking = sorted({w for n in nc for w in re.findall(r"needs ([^;]+)", unchecked[n][1]) for w in w.split(", ")})
    kept = register_flush()
    if kept:
        print(kept)
    print("=" * 60)
    print("SUMMARY: %d passed%s, %d failed%s%s%s, %d unchanged since they passed (%.0f s)" % (
        len(passed), (" (%d of them in part)" % len(in_part)) if in_part else "", len(failed) + bool(changed),
        (", %d red on main (not this change's; land stops until it is fixed)" % len(red)) if red else "",
        (", %d flaky (failed, then passed alone: not this change's, never a block)" % len(flakes)) if flakes else "",
        (", %d not checked here (needs: %s)" % (len(nc), ", ".join(lacking))) if nc else "",
        len(same), time.monotonic() - t0))
    if not_run:                                        # D31: stopped at the first failure; the same command resumes
        print("STOPPED at the first failure (D31): %d suite(s) not run; once it is fixed, the same command runs them "
              "(the %d that passed are not run again)" % (len(not_run), len(passed)))
    for n in failed:
        print(suite_lines.list_line("FAIL", n, FAIL_WHY.get(n, "")))
    for n in red:
        print(suite_lines.list_line("RED ON MAIN", n))
    for n in flakes:
        print(suite_lines.list_line("FLAKY", n, FLAKY_REF + n + ".json"))
    if a.since:                                        # DL1: each suite the change reaches that is not run again, by name
        for n in sorted(same):
            print(suite_lines.list_line("REUSED", n, suite_lines.REUSED_WHY))
    for n in nc:                                       # T1: land reads these lines into its merge commit
        print(suite_lines.list_line("NOT CHECKED" if unchecked[n][0] == "whole" else "PARTLY", n, unchecked[n][1]))
    old = test_leftovers()
    if old:
        print("%d folder(s) left in %s by past test runs: `python3 scripts/run_all_tests.py --clean` lists them, --yes removes them"
              % (len(old), tempfile.gettempdir()))
    return 1 if failed or changed or not_run else 0


if __name__ == "__main__":
    sys.exit(main())
