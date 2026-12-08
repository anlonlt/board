"""kitcore.map_scan: consumer project scanners (TS/Next.js/Zod, M9 workflow, build) moved from kit_map.py (P3.3)."""
import datetime
import fnmatch
import glob
import hashlib
import json
import os
import re
import subprocess
import time

from kitcore._map_code import (
    BIG_FILE, CODE_EXT, HTTP_METHODS, MAX_OVERVIEW, PUBLIC_RE, PY_EXT, READERS, SKIP_DIRS,
    STOP_SEGMENTS, TS_EXT, WRITE_METHODS, CSRF_RE, AUTH_RE,
    _git, _is_test, _is_ui, _read, list_all, list_files, list_unread,
    next_page_path, next_route_path, read_py, read_ts, strip_ts,
)
from kitcore._map_workflow import (
    ADDED_REL, CHECK_KINDS, CONFIRM_DAYS, EXTERNAL_KINDS,
    _contains_secret_value, _expand_home, _sanitize_url, scan_external,
)
from kitcore._map_readers import docx_text, documents_reader, folder_reader, powerbi_reader
from kitcore._map_render import (
    _card_name, _schema_fields, _write, area_card, joins_md, overview_md,
    reader_card, render_workflow_md, workflow_card, write_workflow_md,
)


def _text_of(root, p):
    """The text a reader reads in p (Word unzipped, others as they are): also what a link's `contains` checks."""
    if p.endswith(".docx"):
        return docx_text(os.path.join(root, p))[1]
    return _read(os.path.join(root, p))


def workflow_reader(root, all_files, cfg, home_dir=None):
    """Map reader for everything outside the repo (M9): CLIs, runners, browsers, remotes, services, data sources."""
    if cfg.get("workflow") is False:
        return None
    r = scan_external(root, all_files=all_files, cfg=cfg, home_dir=home_dir)
    return r if r["things"] else None


def load_added(root):
    """Load optional hand-added external entries from .board/map-added.json if present."""
    p = os.path.join(root, ".board", "map-added.json")
    if not os.path.isfile(p):
        return {"things": [], "links": []}
    try:
        return load_added_from(json.load(open(p, encoding="utf-8")))
    except (OSError, ValueError) as e:
        return {"things": [], "links": [], "error": str(e)}


def load_added_from(d):
    """load_added's shape from a map-added document already in memory."""
    things = [t for t in (d.get("things") or []) if isinstance(t, dict)]
    out = {"things": things, "links": [ln for ln in (d.get("links") or []) if isinstance(ln, dict)]}
    for t in things:
        for ln in t.get("links") or []:
            if isinstance(ln, dict) and t.get("id"):
                ln = dict(ln, of=t["id"])
                if not ln.get("from") and ln.get("to") != t["id"]:
                    ln["from"] = t["id"]
                elif not ln.get("to") and ln.get("from") != t["id"]:
                    ln["to"] = t["id"]
                out["links"].append(ln)
    return out


def _entry_name(e):
    return e.get("id") or "%s -%s-> %s" % (e.get("from"), e.get("kind") or "link", e.get("to"))


def unchecked(added):
    """Added things and links that carry no check a script can rerun or a browser part can perform."""
    out = []
    for e in added.get("things", []) + added.get("links", []):
        c = e.get("check") if isinstance(e.get("check"), dict) else {}
        if not any(c.get(k) for k in CHECK_KINDS) or ("contains" in c and not c.get("file")):
            out.append(_entry_name(e))
    return out


def validate_added(added):
    """Validate .board/map-added.json entries: every thing/link needs a check (M3/M9 rule) and zero literal secrets."""
    errs = []
    if added.get("error"):
        errs.append(added["error"])
    for name in unchecked(added):
        errs.append("%s is on the map with no check: give it one in %s (contains, exists, run, or probe for a browser)" % (name, ADDED_REL))
    for e in added.get("things", []) + added.get("links", []):
        sec = _contains_secret_value(e, _entry_name(e))
        if sec:
            errs.append(sec)
    return errs


def _probe_age(c, today=None):
    try:
        d = datetime.date.fromisoformat(str(c.get("confirmed") or "")[:10])
    except ValueError:
        return None
    return ((today or datetime.date.today()) - d).days


# signal: the call's own exit decides; the timeout only stops a call that hangs (an external check is one probe)
def _run_single_check(root, c, cache=None, home_dir=None, timeout=10):
    """Run one check dict: returns (status, detail) where status is pass|fail|probe_confirmed|probe_unconfirmed."""
    cache = {} if cache is None else cache
    if not isinstance(c, dict):
        return "fail", "missing check"
    if c.get("probe"):
        age = _probe_age(c)
        if age is not None and age <= CONFIRM_DAYS:
            return "probe_confirmed", "confirmed %s (%dd ago)" % (c.get("confirmed"), age)
        when = ("last confirmed %s (%dd ago)" % (c.get("confirmed"), age)) if age is not None else "never confirmed"
        return "probe_unconfirmed", "%s — %s" % (when, c["probe"])
    if c.get("run"):
        env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
        if home_dir:
            env["HOME"] = os.path.abspath(home_dir)
        try:
            r = subprocess.run(c["run"], shell=True, cwd=root, capture_output=True, text=True, timeout=timeout, env=env)
            if r.returncode == 0:
                return "pass", "ok"
            err = (r.stderr or r.stdout or "").strip().splitlines()
            return "fail", ("exit %d: %s" % (r.returncode, err[0][:100])) if err else ("exit %d" % r.returncode)
        except subprocess.TimeoutExpired:
            return "fail", "timed out after %ds" % timeout
        except (OSError, subprocess.SubprocessError) as e:
            return "fail", str(e)
    fp = c.get("file")
    if fp and "contains" in c:
        if fp not in cache:
            cache[fp] = strip_ts(_read(os.path.join(root, fp))) if fp.endswith(TS_EXT) else _text_of(root, fp)
        if c["contains"] in (cache[fp] or ""):
            return "pass", "ok"
        return "fail", "`%s` is no longer in %s" % (c["contains"], fp)
    if c.get("exists"):
        gone = []
        for x in c["exists"]:
            full = _expand_home(x, home_dir) if x.startswith("~") else os.path.join(root, x)
            if not os.path.exists(full):
                gone.append(x)
        return ("pass", "ok") if not gone else ("fail", "gone: %s" % ", ".join(gone))
    return "fail", "no runnable check"


# signal: the call's own exit decides; the timeout only stops a call that hangs (an external check is one probe)
def check_external(root, out=None, config_path=None, home_dir=None, network=True, timeout=10):
    """Run every external workflow check (discovered + .board/map-added.json) and return a structured report."""
    root = os.path.abspath(root)
    home = os.path.abspath(home_dir or os.path.expanduser("~"))
    cfg = load_config(root, config_path)
    out_rel = None
    if out:
        out_abs = os.path.abspath(out)
        if out_abs.startswith(root + os.sep):
            out_rel = os.path.relpath(out_abs, root).replace("\\", "/")
    ext = scan_external(root, all_files=list_all(root, out_rel), cfg=cfg, home_dir=home)
    added = load_added(root)
    errors = validate_added(added)
    by_id = {t["id"]: t for t in ext["things"]}
    for t in added.get("things", []):
        tid = t.get("id")
        if tid:
            if tid in by_id and isinstance(t.get("check"), dict) and t["check"].get("confirmed") and isinstance(by_id[tid].get("check"), dict) and by_id[tid]["check"].get("probe"):
                by_id[tid]["check"]["confirmed"] = t["check"]["confirmed"]
            elif tid not in by_id:
                by_id[tid] = t
    all_things = list(by_id.values())
    all_links = list(ext["links"]) + [l for l in added.get("links", []) if l not in ext["links"]]

    results, notes, cache = [], [], {}
    passed = failed = probes_confirmed = probes_unconfirmed = skipped = 0
    for t in all_things:
        c = t.get("check") or {}
        if not network and isinstance(c.get("run"), str) and any(k in c["run"] for k in ("ls-remote", "https://", "http://", "gh auth")):
            results.append({"id": t["id"], "kind": t.get("kind"), "name": t.get("name", t["id"]),
                            "status": "skipped", "detail": "network disabled", "check": c})
            skipped += 1
            continue
        status, detail = _run_single_check(root, c, cache=cache, home_dir=home, timeout=timeout)
        results.append({"id": t["id"], "kind": t.get("kind"), "name": t.get("name", t["id"]),
                        "status": status, "detail": detail, "check": c})
        if status == "pass":
            passed += 1
        elif status == "fail":
            failed += 1
            errors.append("%s: %s" % (t["id"], detail))
        elif status == "probe_confirmed":
            probes_confirmed += 1
        elif status == "probe_unconfirmed":
            probes_unconfirmed += 1
            notes.append("probe: %s (%s)" % (t["id"], detail))

    link_passed = link_failed = 0
    for ln in all_links:
        lc = ln.get("check") or {}
        if not network and isinstance(lc.get("run"), str) and any(k in lc["run"] for k in ("ls-remote", "https://", "http://")):
            continue
        st, det = _run_single_check(root, lc, cache=cache, home_dir=home, timeout=timeout)
        if st in ("pass", "probe_confirmed"):
            link_passed += 1
        elif st == "fail":
            link_failed += 1
            errors.append("link %s -%s-> %s: %s" % (ln.get("from"), ln.get("kind"), ln.get("to"), det))

    runnable = passed + failed
    probes_total = probes_confirmed + probes_unconfirmed
    return {
        "total": len(all_things),
        "runnable": runnable,
        "passed": passed,
        "failed": failed,
        "skipped": skipped,
        "probes_total": probes_total,
        "probes_confirmed": probes_confirmed,
        "probes_unconfirmed": probes_unconfirmed,
        "links_total": len(all_links),
        "links_passed": link_passed,
        "links_failed": link_failed,
        "results": results,
        "errors": errors,
        "notes": notes,
        "things": all_things,
        "links": all_links,
    }


def run_other_readers(root, out_rel, cfg, home_dir=None):
    """{reader: result} for the readers beyond code, each only when the project has something for it."""
    all_files = list_all(root, out_rel)
    res, taken = {}, set()
    pb = powerbi_reader(root, all_files, cfg)
    if pb:
        res["powerbi"] = pb; taken |= set(pb["files"])
    dc = documents_reader(root, [f for f in all_files if f not in taken], cfg)
    if dc:
        res["documents"] = dc; taken |= set(dc["files"])
    if cfg.get("folder", True):
        fo = folder_reader(root, all_files, cfg, taken)
        if fo:
            res["folder"] = fo
    wf = workflow_reader(root, all_files, cfg, home_dir=home_dir)
    if wf:
        res["workflow"] = wf
    return res


# ── resolution: an import to a file ────────────────────────────────────────────────────────────────────────────

def _tsconfig_paths(root):
    for name in ("tsconfig.json", "jsconfig.json"):
        txt = _read(os.path.join(root, name))
        if not txt:
            continue
        txt = re.sub(r"//[^\n]*", "", strip_ts(txt))
        txt = re.sub(r",(\s*[}\]])", r"\1", txt)
        try:
            co = (json.loads(txt).get("compilerOptions") or {})
        except ValueError:
            continue
        base = co.get("baseUrl", ".")
        return {k: [os.path.normpath(os.path.join(base, v)).replace("\\", "/") for v in vs]
                for k, vs in (co.get("paths") or {}).items()}
    return {}


class Resolver:
    def __init__(self, root, files):
        self.files = set(files)
        self.paths = _tsconfig_paths(root)
        self.py_mods = {}
        for p in files:
            if p.endswith(".py"):
                mod = p[:-3].replace("/", ".")
                if mod.endswith(".__init__"):
                    mod = mod[:-9]
                for pre in ("", "src.", "scripts.", "lib."):
                    if mod.startswith(pre):
                        self.py_mods.setdefault(mod[len(pre):], p)
                self.py_mods.setdefault(mod.split(".")[-1], p) if "/" in p and p.split("/")[0] in ("scripts", "kit") else None

    def _ts_file(self, base):
        base = os.path.normpath(base).replace("\\", "/")
        if base in self.files:
            return base
        stem = re.sub(r"\.(js|mjs|cjs|jsx)$", "", base)
        for ext in TS_EXT:
            if stem + ext in self.files:
                return stem + ext
        for ext in TS_EXT:
            if base + "/index" + ext in self.files:
                return base + "/index" + ext
        return None

    def resolve(self, frm, spec, lang):
        if lang == "py":
            if spec in self.py_mods:
                return self.py_mods[spec]
            parts = spec.split(".")
            while parts:
                if ".".join(parts) in self.py_mods:
                    return self.py_mods[".".join(parts)]
                parts.pop()
            return None
        if spec.startswith("."):
            return self._ts_file(os.path.join(os.path.dirname(frm), spec))
        for pat, targets in self.paths.items():
            if pat.endswith("*") and spec.startswith(pat[:-1]):
                for t in targets:
                    r = self._ts_file(t.replace("*", spec[len(pat) - 1:]))
                    if r:
                        return r
            elif spec == pat:
                for t in targets:
                    r = self._ts_file(t)
                    if r:
                        return r
        return None


def _through_barrel(facts, res, target, names, seen=None):
    """`import {X} from "@/lib/moteur"` lands on an index that re-exports: the file that really holds X."""
    seen = seen or set()
    f = facts.get(target)
    if not f or target in seen or not f.get("reexports") or not names:
        return [target]
    seen.add(target)
    out = []
    for n in names:
        if n in f["exports"]:
            out.append(target); continue
        for rx in f["reexports"]:
            sub = res.resolve(target, rx["from"], f["lang"])
            if not sub:
                continue
            if n in rx["names"] or (rx["star"] and n in (facts.get(sub) or {}).get("exports", [])):
                out.append(sub); break
            if rx["star"] and (facts.get(sub) or {}).get("reexports"):
                deeper = _through_barrel(facts, res, sub, [n], seen)
                if deeper and deeper != [sub]:
                    out.extend(deeper); break
        else:
            out.append(target)
    return sorted(set(out))


# ── areas and features ─────────────────────────────────────────────────────────────────────────────────────────

# measured: 2026-12-04, this repo's 692 files make 28 areas with 3, 38 with 1 (the 10 more are subfolders of 1 or 2
# files, git ls-files): 3 keeps the areas a list of places
def make_areas(files, split_over=30, min_sub=3):
    """An area is a top folder; a big one (over `split_over` files) is split into its subfolders, the small ones
    gathered as `<top>/*`. Files at the root form `(root)`."""
    tops = {}
    for p in files:
        parts = p.split("/")
        tops.setdefault(parts[0] if len(parts) > 1 else "(root)", []).append(p)
    areas = {}
    for top, fs in tops.items():
        if top == "(root)" or len(fs) <= split_over:
            areas[top] = fs; continue
        subs = {}
        for p in fs:
            parts = p.split("/")
            subs.setdefault(parts[1] if len(parts) > 2 else "", []).append(p)
        rest = []
        for sub, sfs in subs.items():
            if sub and len(sfs) >= min_sub:
                areas[top + "/" + sub] = sfs
            else:
                rest.extend(sfs)
        if rest:
            areas[top + "/*"] = rest
    return {a: sorted(fs) for a, fs in sorted(areas.items())}


def area_of(areas_index, path):
    return areas_index.get(path)


# signal: a feature is a word that crosses areas in the repo's own names; 4 files in 2 areas is the least that is a
# crossing and not one folder
def make_features(files, areas_index, min_files=4, min_areas=2, cap=10):
    """A feature is a word in folder or file names that crosses areas (`jeu`: app/jeu, app/api/jeu, lib/jeu.ts...)."""
    by_seg = {}
    tops = {p.split("/")[0] for p in files if "/" in p}
    for p in files:
        parts = p.split("/")
        words = set()
        for d in parts[:-1]:
            words.add(d.lower())
        stem = os.path.splitext(parts[-1])[0]
        stem = re.sub(r"\.(test|spec)$", "", stem)
        words.update(w.lower() for w in re.split(r"[-_.]", stem) if w)
        for w in words:
            if len(w) < 3 or w in STOP_SEGMENTS or w in tops or w.startswith(("[", "(")) or w.isdigit():
                continue
            by_seg.setdefault(w, set()).add(p)
    feats = {}
    for w, fs in by_seg.items():
        code = [p for p in fs if not _is_test(p)]
        if len(code) >= min_files and len({areas_index[p] for p in code}) >= min_areas:
            feats[w] = sorted(fs)
    best = sorted(feats.items(), key=lambda kv: (-len({areas_index[p] for p in kv[1]}), -len(kv[1]), kv[0]))[:cap]
    return dict(best)


# ── the build ──────────────────────────────────────────────────────────────────────────────────────────────────

def _route_regex(path):
    pat = re.sub(r"\\\[\\\.\\\.\\\.[^/]*?\\\]", ".+", re.escape(path))
    pat = re.sub(r"\\\[[^/]*?\\\]", "[^/]+", pat)
    return re.compile("^" + pat + "/?$")


def _url_regex_text(url):
    return re.sub(r"\$\{[^}]*\}", "X", url)


def load_config(root, config_path=None):
    """The project's `map` settings, from --config or <root>/.kit/config.json (`map` or `kit.map`): a list of
    generator commands, or {"generators": [...], "csrf": [regex], "auth": [regex], "areas": {...}}."""
    cfg = {}
    for p in ([config_path] if config_path else [os.path.join(root, ".kit", "config.json")]):
        try:
            with open(p, encoding="utf-8") as fh:
                cfg = json.load(fh)
        except (OSError, ValueError):
            cfg = {}
    m = cfg.get("map", (cfg.get("kit") or {}).get("map", {}))
    if isinstance(m, list):
        m = {"generators": m}
    gens = []
    for g in m.get("generators") or []:
        if isinstance(g, str):
            g = {"run": g}
        g.setdefault("name", re.sub(r"[^\w-]+", "-", g["run"]).strip("-")[:40])
        gens.append(g)
    m["generators"] = gens
    return m


def run_generators(root, out, gens, facts, areas_index):
    done = []
    os.makedirs(os.path.join(out, "gen"), exist_ok=True)
    for g in gens:
        t0 = time.time()
        try:
            r = subprocess.run(g["run"], shell=True, cwd=root, capture_output=True, text=True,
                               # signal: the reader's own exit decides; the timeout only stops a reader that hangs
                               timeout=int(g.get("timeout", 300)))
            rc, text = r.returncode, (r.stdout + ("\n" + r.stderr if r.stderr.strip() else ""))
        except (OSError, subprocess.SubprocessError) as e:
            rc, text = 127, str(e)
        rel = "gen/%s.txt" % g["name"]
        with open(os.path.join(out, rel), "w", encoding="utf-8") as fh:
            fh.write("$ %s\n(exit %d)\n%s" % (g["run"], rc, text))
        area = g.get("area")
        cmd = g["run"]
        pm = re.match(r"\s*(?:pnpm|npm|yarn|bun)\s+(?:-s\s+|--silent\s+)?(?:run\s+)?([\w:.-]+)", cmd)
        if pm:   # `pnpm carte` runs what package.json says: `tsx scripts/carte-du-jeu.mts`
            try:
                with open(os.path.join(root, "package.json"), encoding="utf-8") as fh:
                    cmd += " " + ((json.load(fh).get("scripts") or {}).get(pm.group(1)) or "")
            except (OSError, ValueError):
                pass
        files_run = [tok for tok in re.findall(r"[\w./-]+\.\w+", cmd) if tok in areas_index]
        if not area and files_run:
            area = areas_index[files_run[0]]
        done.append({"name": g["name"], "run": g["run"], "rc": rc, "out": rel, "area": area, "files": files_run,
                     "seconds": round(time.time() - t0, 1), "lines": text.count("\n")})
    return done


def fingerprint(facts):
    h = hashlib.sha1()
    for p in sorted(facts):
        h.update(("%s %s\n" % (p, facts[p]["sha"])).encode())
    return h.hexdigest()[:16]


def unconfirmed(added, days=CONFIRM_DAYS, today=None):
    """[(name, probe, confirmed or None)] for each probe never confirmed or confirmed more than `days` ago."""
    out = []
    for e in added.get("things", []) + added.get("links", []):
        c = e.get("check") if isinstance(e.get("check"), dict) else {}
        if c.get("probe"):
            age = _probe_age(c, today)
            if age is None or age > days:
                out.append((_entry_name(e), c["probe"], c.get("confirmed") or None))
    return out


def _confirm_days(root, config_path=None):
    try:
        return int(load_config(root, config_path).get("confirm_days") or CONFIRM_DAYS)
    except (TypeError, ValueError):
        return CONFIRM_DAYS


def build(root, out=None, config_path=None, run_gens=True, home_dir=None):
    t0 = time.time()
    root = os.path.abspath(root)
    out = os.path.abspath(out or os.path.join(root, ".board", "map"))
    out_rel = os.path.relpath(out, root).replace("\\", "/") if out.startswith(root + os.sep) else None
    cfg = load_config(root, config_path)
    files = list_files(root, out_rel)
    unread = list_unread(root, out_rel)
    facts = {}
    for name, reader in READERS.items():
        facts.update(reader(root, files))
    res = Resolver(root, files)
    areas = make_areas(files)
    for a, globs in (cfg.get("areas") or {}).items():   # a project may name an area by globs
        fs = [p for p in files if any(fnmatch.fnmatch(p, g) for g in globs)]
        if fs:
            for other in list(areas):
                areas[other] = [p for p in areas[other] if p not in fs]
                if not areas[other]:
                    del areas[other]
            areas[a] = fs
    areas_index = {p: a for a, fs in areas.items() for p in fs}
    features = make_features(files, areas_index)

    things, links, flags = [], [], []
    for lang, fs in sorted(unread.items(), key=lambda kv: -len(kv[1])):
        tops = {}
        for p in fs:
            tops[p.split("/")[0] if "/" in p else "(root)"] = tops.get(p.split("/")[0] if "/" in p else "(root)", 0) + 1
        flags.append({"kind": "unread", "thing": "lang:" + lang,
                      "text": "%d %s file(s) not read (no %s reader yet): %s" % (
                          len(fs), lang, lang, ", ".join("%s/ %d" % (t, n) for t, n in sorted(tops.items(), key=lambda kv: -kv[1])[:4]))})

    others = run_other_readers(root, out_rel, cfg, home_dir=home_dir)
    for name, r in others.items():
        things.extend(r["things"]); links.extend(r["links"]); flags.extend(r["flags"])

    def link(frm, to, kind, file, evidence, line=None):
        links.append({"from": frm, "to": to, "kind": kind,
                      "check": {"reader": "code", "file": file, "contains": evidence}, **({"line": line} if line else {})})

    # files, imports (through barrels), tables, schemas
    imported_by = {p: set() for p in files}
    imports_of = {p: set() for p in files}
    tables, schemas = {}, {}
    for p, f in facts.items():
        things.append({"id": "file:" + p, "kind": "file", "path": p, "lines": f["lines"], "area": areas_index[p],
                       "exports": f["exports"][:40], "doc": f["doc"], "test": _is_test(p)})
        for imp in f["imports"]:
            t = res.resolve(p, imp["from"], f["lang"])
            if not t or t == p:
                continue
            for real in _through_barrel(facts, res, t, imp["names"]) if f["lang"] == "ts" else [t]:
                if real != p and real not in imports_of[p]:
                    imports_of[p].add(real); imported_by[real].add(p)
                    link("file:" + p, "file:" + real, "imports", p, imp["from"], imp["line"])
        for tn, t in f["tables"].items():
            tables[tn] = dict(t, file=p)
            things.append({"id": "table:" + t["sql"], "kind": "table", "name": tn, "file": p, "columns": t["columns"]})
        for zn, z in f["zod"].items():
            schemas.setdefault(zn, []).append((p, z))
    for p, f in facts.items():
        if f["lines"] > BIG_FILE:
            flags.append({"kind": "big-file", "thing": "file:" + p,
                          "text": "%s is %d lines: too big to read whole (over %d)" % (p, f["lines"], BIG_FILE)})

    # tests of each file: a test that imports it, or names its stem
    tests_of = {p: set() for p in files}
    test_files = [p for p in files if _is_test(p)]
    for tp in test_files:
        for real in imports_of[tp]:
            tests_of[real].add(tp)
    stems = {}
    for p in files:
        if not _is_test(p):
            stems.setdefault(os.path.splitext(os.path.basename(p))[0].lower(), []).append(p)
    for tp in test_files:
        base = os.path.basename(tp).lower()
        stem = re.sub(r"^test_|(_test)?\.py$|\.(test|spec)\.[a-z]+$|\.[a-z]+$", "", base)
        for p in stems.get(stem, []):
            if tp not in tests_of[p]:
                tests_of[p].add(tp)
                ev = os.path.splitext(os.path.basename(p))[0]
                if ev in facts[tp].get("_stripped", _read(os.path.join(root, tp))):
                    link("file:" + tp, "file:" + p, "tests", tp, ev)
                else:   # matched by its name only: the check is that both files are still there
                    links.append({"from": "file:" + tp, "to": "file:" + p, "kind": "tests",
                                  "check": {"reader": "code", "file": tp, "exists": [tp, p]}})
    for p, ts in tests_of.items():
        for tp in ts:
            if p in imports_of[tp]:
                links.append({"from": "file:" + tp, "to": "file:" + p, "kind": "tests",
                              "check": {"reader": "code", "file": tp, "imports": p}})

    # routes and the joins
    routes = []
    for p, f in facts.items():
        for r in f["routes"]:
            routes.append(dict(r, file=p, id="route:%s %s" % (r["method"], r["path"])))
    crons = []
    vj = _read(os.path.join(root, "vercel.json"))
    if vj:
        try:
            crons = [c.get("path", "") for c in json.loads(vj).get("crons") or []]
        except ValueError:
            pass
    all_calls = []
    for p, f in facts.items():
        if next_route_path(p) is not None:
            continue
        for c in f["calls"]:
            all_calls.append(dict(c, file=p))
    csrf_re = re.compile("|".join(cfg.get("csrf") or [CSRF_RE]), re.I)
    auth_re = re.compile("|".join(cfg.get("auth") or [AUTH_RE]), re.I)
    mw = [p for p in files if re.match(r"^(src/)?(middleware|proxy)\.(ts|js)$", p)]
    mw_csrf = any(csrf_re.search(facts[p]["_stripped"]) for p in mw if "_stripped" in facts[p])
    joins = []
    for r in sorted(routes, key=lambda r: (r["path"], r["method"])):
        f = facts[r["file"]]
        rx = _route_regex(r["path"])
        callers = [c for c in all_calls if rx.match(_url_regex_text(c["url"]).rstrip("/") or "/")
                   and (c["method"] in (None, r["method"]) or (c["method"] is None and r["method"] == "GET"))]
        callers = [c for c in callers if c["method"] == r["method"] or (c["method"] is None)]
        ui_callers = [c for c in callers if not _is_test(c["file"])]
        test_callers = sorted({c["file"] for c in callers if _is_test(c["file"])} | tests_of[r["file"]])
        things.append({"id": r["id"], "kind": "route", "method": r["method"], "path": r["path"], "file": r["file"]})
        for c in ui_callers:
            link("file:" + c["file"], r["id"], "calls", c["file"], c.get("lit") or c["url"], c["line"])
        link(r["id"], "file:" + r["file"], "handled-by", r["file"],
             "function %s" % r["method"] if f["lang"] == "ts" else r.get("handler", r["path"]))
        # the schema the handler parses with: a local one, else one of that name in a file it imports
        schema, schema_file, schema_name = None, None, None
        span = f["funcs"].get(r["method"]) if f["lang"] == "ts" else None
        body_txt = f.get("_stripped", "")[span[0]:span[1]] if span else f.get("_stripped", "")
        parsed = [n for n in dict.fromkeys(f["parses"]) if re.search(r"\b%s\s*\.\s*(safe)?[pP]arse" % re.escape(n), body_txt)]
        found = []
        for n in parsed:
            if n in f["zod"]:
                found.append((f["zod"][n], r["file"], n)); continue
            for sp_, z in schemas.get(n, []):
                if sp_ in imports_of[r["file"]]:
                    found.append((z, sp_, n)); break
        if len(found) == 1:
            schema, schema_file, schema_name = found[0]
        elif found:   # tried one after another (a creation, else a vote): the route accepts any of them
            schema = {"fields": {}, "mode": "strict" if all(z.get("mode") == "strict" for z, _, _ in found) else
                      "passthrough" if any(z.get("mode") == "passthrough" for z, _, _ in found) else "strip"}
            for z, _, _ in found:
                for k, v in z.get("fields", {}).items():
                    schema["fields"].setdefault(k, v)
            schema_file, schema_name = found[0][1], "+".join(n for _, _, n in found)
        if schema:
            things.append({"id": "schema:%s#%s" % (schema_file, schema_name), "kind": "schema", "file": schema_file,
                           "fields": _schema_fields(schema)})
            link(r["id"], "schema:%s#%s" % (schema_file, schema_name), "validates", r["file"], schema_name.split("+")[0] + ".")
        # tables: those named in the handler file, then one step through what it imports
        touched = sorted(tn for tn in tables if re.search(r"\b%s\b" % re.escape(tn), body_txt))
        via = {}
        for dep in imports_of[r["file"]]:
            df = facts.get(dep, {})
            if dep in {t["file"] for t in tables.values()}:
                continue
            for tn in tables:
                if tn not in touched and re.search(r"\.(from|insert|update|delete|into)\s*\(\s*%s\b" % re.escape(tn), df.get("_stripped", "")):
                    via.setdefault(tn, dep)
        for tn in touched:
            link(r["id"], "table:" + tables[tn]["sql"], "touches", r["file"], tn)
        for tn, dep in via.items():
            link(r["id"], "table:" + tables[tn]["sql"], "touches", dep, tn)
        # what the UI sends against what the schema keeps
        sent, dropped = set(), []
        for c in ui_callers:
            if c["body"]:
                sent.update(c["body"])
                if schema and schema.get("fields"):
                    for k in c["body"]:
                        if k not in schema["fields"] and schema["mode"] != "passthrough":
                            dropped.append({"field": k, "file": c["file"], "line": c["line"], "where": "body"})
        if schema:
            for fld, sub in schema.get("fields", {}).items():
                if sub and sub.get("union"):
                    key, members = sub["union"]["key"], sub["union"]["members"]
                    caller_files = {c["file"] for c in ui_callers}
                    for cf in caller_files:
                        for o in facts[cf]["objects"]:
                            if o["key"] == key and o["value"] in members:
                                keep = members[o["value"]]["fields"]
                                sent.update("%s.%s" % (fld, k) for k in o["keys"])
                                for k in o["keys"]:
                                    if k not in keep and members[o["value"]].get("mode") != "passthrough":
                                        dropped.append({"field": "%s.%s" % (fld, k), "file": cf, "line": o["line"],
                                                        "where": '%s "%s"' % (key, o["value"])})
        if schema and schema.get("fields"):   # MAP1: each field the screen sends and the schema keeps is a pipe of its own
            sid = "schema:%s#%s" % (schema_file, schema_name)
            for c in ui_callers:
                for k in c["body"] or []:
                    if k in schema["fields"]:
                        links.append({"from": "file:" + c["file"], "to": sid, "kind": "sends", "field": k,
                                      "check": {"reader": "code", "file": c["file"], "contains": k}, "line": c["line"]})
                        links.append({"from": sid, "to": r["id"], "kind": "accepts", "field": k,
                                      "check": {"reader": "code", "file": schema_file, "contains": k + ":"}})
        for d in dropped:
            mode = schema.get("mode", "strip")
            flags.append({"kind": "dropped-field", "thing": r["id"],
                          "text": "%s %s: `%s` is sent (%s:%d, %s) but the schema %s %s it" % (
                              r["method"], r["path"], d["field"], d["file"], d["line"], d["where"], schema_name,
                              "refuses" if mode == "strict" else "silently drops"),
                          "check": {"reader": "code", "file": d["file"], "contains": d["field"].split(".")[-1]}})
        guards = {}
        if r["method"] in WRITE_METHODS and f["lang"] == "ts":
            guards = {"csrf": bool(csrf_re.search(body_txt)) or mw_csrf, "auth": bool(auth_re.search(body_txt))}
            if re.search(cfg.get("public") or PUBLIC_RE, r["path"], re.I):
                guards["auth"] = "public"
            missing = [g for g in ("csrf", "auth") if not guards[g]]
            if missing and not r["path"].startswith(("/api/cron", "/api/webhook")):
                flags.append({"kind": "no-" + "-".join(missing), "thing": r["id"],
                              "text": "%s %s writes with no %s check (%s)" % (
                                  r["method"], r["path"], " and no ".join(m.upper() if m == "csrf" else m for m in missing),
                                  r["file"])})
        elif r["method"] in WRITE_METHODS and "auth" in r:   # MAP5: a Python handler's branch
            guards = {"auth": bool(r["auth"])}
            if re.search(cfg.get("public") or PUBLIC_RE, r["path"], re.I):
                guards["auth"] = "public"
            if not guards["auth"]:
                flags.append({"kind": "no-auth", "thing": r["id"],
                              "text": "%s %s writes with no auth check before or in its branch (%s:%d)" % (
                                  r["method"], r["path"], r["file"], r.get("line") or 0)})
        if not ui_callers and r["path"] not in crons and ("auth" not in r or (
                r["method"] != "HEAD" and re.match(r"^/_?api/", r["path"]))):   # MAP5: a page or an asset is fetched by the browser
            flags.append({"kind": "uncalled", "thing": r["id"],
                          "text": "%s %s: nothing in the code calls it%s" % (r["method"], r["path"],
                                                                            " (only tests)" if test_callers else "")})
        joins.append({"route": r["id"], "method": r["method"], "path": r["path"], "handler": r["file"],
                      "callers": sorted({"%s:%d" % (c["file"], c["line"]) for c in ui_callers}),
                      "sent": sorted(sent), "accepts": _schema_fields(schema) if schema else None,
                      "schema": "%s#%s" % (schema_file, schema_name) if schema else None,
                      "tables": touched + ["%s (via %s)" % (tn, d) for tn, d in sorted(via.items())],
                      "tests": test_callers, "guards": guards, "dropped": dropped})

    # received, never read: a field a screen declares for what a GET returns, read nowhere on any screen
    ui_files = [p for p in files if _is_ui(p) and facts[p]["lang"] == "ts"]
    ui_text = {p: facts[p]["_stripped"] for p in ui_files}
    get_callers = {}
    for j in joins:
        if j["method"] == "GET":
            for c in j["callers"]:
                get_callers.setdefault(c.rsplit(":", 1)[0], []).append(j["route"])
    for cf, rids in get_callers.items():
        if cf not in ui_text:
            continue
        for tname, t in facts[cf]["types"].items():
            for fld in t["fields"]:
                if len(fld) < 4:
                    continue
                pat = re.compile(r"\b%s\b" % re.escape(fld))
                reads = 0
                for p, s in ui_text.items():
                    for m in pat.finditer(s):
                        if p == cf and t["span"][0] <= m.start() < t["span"][1]:
                            continue
                        reads += 1
                        break
                    if reads:
                        break
                if not reads:
                    flags.append({"kind": "never-read", "thing": "file:" + cf,
                                  "text": "`%s` (type %s, %s:%d) comes from %s but no screen reads it" % (
                                      fld, tname, cf, t["line"], ", ".join(x.split(":", 1)[1] for x in sorted(set(rids))[:2])),
                                  "check": {"reader": "code", "file": cf, "contains": fld}})

    gens = run_generators(root, out, cfg["generators"], facts, areas_index) if run_gens and cfg["generators"] else []
    for g in gens:
        things.append({"id": "generator:" + g["name"], "kind": "generator", "run": g["run"], "area": g["area"]})
        links.append({"from": "generator:" + g["name"], "to": "area:%s" % g["area"], "kind": "generates",
                      "check": {"run": g["run"]}})
        if g["rc"] != 0:
            flags.append({"kind": "generator-failed", "thing": "generator:" + g["name"],
                          "text": "`%s` exits %d: its output says the code and its generated part disagree" % (g["run"], g["rc"])})

    # one line per area: what it is for (the entry file's leading comment), size, entry points
    area_rows = []
    for a, fs in areas.items():
        code = [p for p in fs if not _is_test(p)]
        ext_in = {p: len([q for q in imported_by[p] if areas_index[q] != a]) for p in fs}
        entry = sorted(fs, key=lambda p: (-(os.path.basename(p).split(".")[0] in ("index", "__init__", "main")),
                                          -ext_in[p], -facts[p]["lines"]))
        doc = next((facts[p]["doc"] for p in entry if facts[p]["doc"] and not facts[p]["doc"].startswith("(not read")), "")
        entries = []
        for p in fs:
            for r in facts[p]["routes"]:
                entries.append("%s %s" % (r["method"], r["path"]))
            pg = next_page_path(p)
            if pg:
                entries.append(pg)
            if facts[p].get("main"):
                entries.append(p)
        tests = sorted({t for p in fs for t in tests_of[p] if areas_index[t] != a} | {p for p in fs if _is_test(p)})
        area_rows.append({"area": a, "files": len(fs), "code": len(code), "lines": sum(facts[p]["lines"] for p in fs),
                          "for": doc, "entries": entries, "tests": tests,
                          "card": "areas/%s.md" % _card_name(a)})
        things.append({"id": "area:" + a, "kind": "area", "files": fs, "for": doc})
    feature_rows = []
    for w, fs in features.items():
        feature_rows.append({"feature": w, "files": len(fs), "lines": sum(facts[p]["lines"] for p in fs),
                             "areas": sorted({areas_index[p] for p in fs}), "card": "areas/feature-%s.md" % _card_name(w)})
        things.append({"id": "feature:" + w, "kind": "feature", "files": fs})

    added = load_added(root)   # M3/M9: what parts added by hand, each with its check
    days = _confirm_days(root, config_path)
    existing_ids = {t.get("id") for t in things}
    for t in added["things"]:
        if t.get("id") not in existing_ids:
            things.append(dict(t, added=True))
            existing_ids.add(t.get("id"))
        if isinstance(t.get("check"), dict):
            links.append({"from": t.get("id"), "to": t.get("id"), "kind": "is-there", "check": t["check"], "added": True})
    for ln in added["links"]:
        links.append(dict(ln, added=True))
    for name, probe, when in unconfirmed(added, days):
        flags.append({"kind": "unconfirmed", "thing": name,
                      "text": "%s: %s; a browser part does: %s" % (name, "last confirmed %s, over %d days ago" % (when, days) if when
                                                                 else "never confirmed", probe)})
    commit = (_git(root, "rev-parse", "--short", "HEAD") or "").strip() or None
    dirty = bool((_git(root, "status", "--porcelain", "--untracked-files=no") or "").strip())
    data = {"version": 1, "root": root, "commit": commit, "dirty": dirty, "fingerprint": fingerprint(facts),
            "built_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "seconds": None,
            "files": {p: facts[p]["sha"] for p in sorted(facts)},
            "stat": {p: facts[p].get("stat") for p in sorted(facts)},
            "unread": {lang: sorted(fs) for lang, fs in unread.items()},
            "readers": {n: {"summary": r["summary"], "files": r["files"]} for n, r in others.items()},
            "areas": area_rows, "features": feature_rows, "joins": joins, "generators": gens,
            "things": things, "links": links, "flags": flags}
    os.makedirs(os.path.join(out, "areas"), exist_ok=True)
    for row in area_rows:
        _write(out, row["card"], area_card(row, areas[row["area"]], facts, imports_of, imported_by, tests_of,
                                           areas_index, joins, gens, flags))
    for row in feature_rows:
        _write(out, row["card"], area_card({"area": "feature " + row["feature"], "for": "", "entries": [],
                                            "tests": [], "lines": row["lines"]}, features[row["feature"]], facts,
                                           imports_of, imported_by, tests_of, areas_index, joins, gens, flags,
                                           feature=True))
    for n, r in others.items():
        _write(out, "areas/%s.md" % n, workflow_card(r) if n == "workflow" else reader_card(n, r))
    _write(out, "joins.md", joins_md(data))
    data["seconds"] = round(time.time() - t0, 2)
    ov = overview_md(data)
    _write(out, "overview.md", ov)
    data["overview_lines"] = ov.count("\n")
    _write(out, "map.json", json.dumps(data, indent=1, ensure_ascii=False, default=list) + "\n")
    return data, out

