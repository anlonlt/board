"""kitcore.sources (P5.1b): where a project lives, how each place is read, and what could not be read.

Step 0 already finds the M9 things (remotes, services, data sources) and reads files in the repo (the M4 readers). This
module turns the places the project LIVES into `source` things of that same inventory: its git remotes, the stores it
owns (a Hugging Face repo named for it or written to by its code), the documents its files link to (Docs, Sheets,
Slides, Drive, Notion, a Claude Project, SharePoint), and every place the owner names (`kit.py carte add` entries of
kind `source`, the answer to "where does this project live?"). Each source gets a route, in this order:
  (a) a connector this session has (the AI lists its own tools: step 0's `--connectors`);
  (b) an export or API the project already uses (`git`, `gh`, the Hugging Face API, a CLI on the runner list);
  (c) a browser (Playwright on web, Claude in Chrome on the owner's machine, Antigravity's Chrome on agy);
  (d) the owner, in one question naming what to export or share.
No script calls a connector: the AI fetches by `step0/sources.md` and records the copy with `record_snapshot`, which
writes `.board/sources/<slug>/manifest.json` (origin, version, when, route, and what could not be read and why). The M4
readers run on that copy unchanged; this module adds three (spreadsheets, PDF text, slides). A source nothing could
read is a gap, named in workflow.md and in step 0's question, never an empty section.
"""
import datetime
import json
import os
import re
import shutil
import subprocess
import zipfile
from xml.etree import ElementTree

SNAP_DIR = os.path.join(".board", "sources")
MANIFEST = "manifest.json"
ROUTE_ORDER = ("connector", "export", "browser", "owner")

# kind -> (label, url regex whose group 1 is the id, connector name hints (open-ended: any tool whose name holds one),
#          export routes [(cli or "", how)], what a reader can never see there)
ROUTES = (
    ("github", "GitHub repository", r"github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+?)(?:\.git)?(?=[/#?\s)\]>\"']|$)",
     ("github",), (("git", "git clone/fetch of {url} (the repo's own remote)"), ("gh", "gh repo view {id}; gh api repos/{id}")), ""),
    ("huggingface", "Hugging Face repo",
     r"huggingface\.co/(?:api/)?((?:datasets|spaces)/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+|(?!datasets/|spaces/|api/)[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)",
     ("huggingface", "hf_"), (("python3", "the Hub API: https://huggingface.co/api/{api}/{repo} (HF_TOKEN for a private one)"),
                              ("hf", "hf download {repo}"), ("huggingface-cli", "huggingface-cli download {repo}")), ""),
    ("gdoc", "Google Doc", r"docs\.google\.com/document/d/([A-Za-z0-9_-]{10,})", ("google_drive", "gdrive", "google_docs", "drive"),
     (("gcloud", "the Drive API export to .docx or Markdown"),), ""),
    ("gsheet", "Google Sheet", r"docs\.google\.com/spreadsheets/d/([A-Za-z0-9_-]{10,})", ("google_drive", "gdrive", "google_sheets", "drive"),
     (("gcloud", "the Drive API export to .xlsx or .csv"),), ""),
    ("gslides", "Google Slides", r"docs\.google\.com/presentation/d/([A-Za-z0-9_-]{10,})", ("google_drive", "gdrive", "google_slides", "drive"),
     (("gcloud", "the Drive API export to .pptx"),), ""),
    ("gdrive", "Google Drive file or folder", r"drive\.google\.com/(?:drive/(?:u/\d+/)?folders|file/d)/([A-Za-z0-9_-]{10,})",
     ("google_drive", "gdrive", "drive"), (("gcloud", "the Drive API: list the folder, export each file"),), ""),
    ("notion", "Notion page", r"notion\.(?:so|site)/(?:[^/\s]+/)?([^\s)\]>\"']*?[0-9a-f]{32})", ("notion",), (), ""),
    ("claude-project", "Claude Project", r"claude\.ai/project/([0-9a-f-]{20,})", ("claude_project", "claude-project"), (),
     "read in part only: from one chat the AI sees its instructions and the files in that chat, never a list of all of them"),
    ("sharepoint", "SharePoint / OneDrive file", r"((?:[\w-]+\.)?sharepoint\.com/[^\s)\]>\"']+|onedrive\.live\.com/[^\s)\]>\"']+)",
     ("sharepoint", "microsoft", "onedrive", "m365"), (), ""),
    ("linear", "Linear issue", r"linear\.app/([^/\s]+/issue/[A-Z0-9-]+)", ("linear",), (), ""),
)
REPO_KINDS = ("github", "huggingface")   # a link to one of these is a source only when it is the project's own account's
BROWSER_TOOLS = ("claude-in-chrome", "claude_in_chrome", "chrome", "playwright", "browser")
SCAN_EXT = (".md", ".txt", ".json", ".yml", ".yaml", ".toml", ".py", ".ts", ".js", ".tex", ".csv", ".html")
SKIP = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".kit", ".claude", ".agents", "sources"}
_WRITE_HINT = re.compile(r"upload|push_to_hub|create_repo|commit|HfApi\(\)|hf_hub_upload|save_to_disk", re.I)


def _slug(s):
    return re.sub(r"[^A-Za-z0-9._-]+", "-", str(s)).strip("-")[:80] or "source"


def _route_row(kind):
    return next((r for r in ROUTES if r[0] == kind), None)


def classify(url):
    """(kind, id) for a URL a route knows, else (None, None)."""
    for kind, _l, pat, *_ in ROUTES:
        m = re.search(pat, str(url or ""))
        if m:
            return kind, m.group(1).rstrip(".")
    return None, None


def connectors_from(arg=None):
    """The connectors this session has, as the AI listed them (step 0's `--connectors a,b`): names only."""
    raw = arg or ""
    if isinstance(raw, (list, tuple)):
        raw = ",".join(raw)
    return [x.strip().lower() for x in str(raw).split(",") if x.strip()]


def _on_path(cli):
    return bool(shutil.which(cli))


def pick_route(kind, connectors=(), clis=None, url="", ident=""):
    """{via, how, tool} in the plan's order: a connector the session has, an export the project already uses, a browser,
    then the owner. `clis`: the command names on this machine (default: PATH)."""
    row = _route_row(kind)
    have = connectors_from(list(connectors))
    if row:
        _k, label, _p, hints, exports, _part = row
        tool = next((c for c in have if any(h in c for h in hints)), None)
        if tool:
            return {"via": "connector", "tool": tool, "how": "the %s connector reads it (%s)" % (tool, label)}
        for cli, how in exports:
            if (clis is not None and cli in clis) or (clis is None and _on_path(cli)):
                api = "datasets" if ident.startswith("datasets/") else "spaces" if ident.startswith("spaces/") else "models"
                repo = ident.split("/", 1)[1] if ident.startswith(("datasets/", "spaces/")) else ident
                return {"via": "export", "tool": cli, "how": how.format(url=url, id=ident, api=api, repo=repo)}
    browser = next((c for c in have if any(b in c for b in BROWSER_TOOLS)), None)
    if browser:
        return {"via": "browser", "tool": browser, "how": "open %s in %s and save what it shows (step0/sources.md)" % (url, browser)}
    label = row[1] if row else "this place"
    return {"via": "owner", "tool": "", "how": "the owner exports or shares %s (%s) into %s/<name>/" % (label, url, SNAP_DIR)}


def _repo_files(root, limit=400):
    out = []
    for d, dirs, names in os.walk(root):
        dirs[:] = [x for x in dirs if x not in SKIP and not (x.startswith(".") and x not in (".github", ".story", ".board"))]
        for n in names:
            if n.endswith(SCAN_EXT):
                out.append(os.path.join(d, n))
                if len(out) >= limit:
                    return out
    return out


def linked_sources(root):
    """{(kind, id): {url, files}} for every link to a place a route knows, in the project's own text files."""
    found = {}
    url_re = re.compile(r"https?://[^\s)\]>\"'`]+")
    for fp in _repo_files(root):
        try:
            if os.path.getsize(fp) > 400000:
                continue
            with open(fp, encoding="utf-8", errors="ignore") as fh:
                txt = fh.read()
        except OSError:
            continue
        for u in url_re.findall(txt):
            kind, ident = classify(u)
            if kind:
                e = found.setdefault((kind, ident), {"url": u.rstrip(".,;"), "files": []})
                rel = os.path.relpath(fp, root)
                if rel not in e["files"] and len(e["files"]) < 5:
                    e["files"].append(rel)
    return found


def _owned_hf(root, repo_id, proj):
    """A Hugging Face repo is the project's own store when its name holds the project's name or its code writes to it;
    one it only downloads (a model, a public dataset) is a dependency, already an M9 data source."""
    name = repo_id.split("/")[-1].lower()
    if proj and proj.lower() in name:
        return True
    for fp in _repo_files(root):
        if not fp.endswith(".py"):
            continue
        try:
            with open(fp, encoding="utf-8", errors="ignore") as fh:
                txt = fh.read()
        except OSError:
            continue
        for m in re.finditer(re.escape(repo_id), txt):
            if _WRITE_HINT.search(txt[max(0, m.start() - 300): m.end() + 300]):
                return True
    return False


def manifest_of(root, slug):
    p = os.path.join(root, SNAP_DIR, slug, MANIFEST)
    try:
        with open(p, encoding="utf-8") as fh:
            m = json.load(fh)
        return m if isinstance(m, dict) else None
    except (OSError, ValueError):
        return None


def _source(root, kind, ident, url, owner, connectors, clis, why, declared=None):
    row = _route_row(kind)
    slug = _slug("%s-%s" % (kind, ident))
    route = pick_route(kind, connectors, clis, url, ident) if not (declared or {}).get("route") else declared["route"]
    man = manifest_of(root, slug)
    gaps = []
    if row and row[5]:
        gaps.append(row[5])
    if man:
        for u in man.get("unreadable") or []:
            gaps.append("%s: %s" % (u.get("what"), u.get("why")) if isinstance(u, dict) else str(u))
    elif route["via"] == "owner":
        gaps.append("nothing here can read it: %s" % route["how"])
    else:
        gaps.append("not read yet: %s, then `step0_scan.py --record-source %s` (step0/sources.md)" % (route["how"], slug))
    t = {
        "id": "source:%s/%s" % (kind, ident), "kind": "source", "source_kind": kind,
        "name": "%s (%s)" % (row[1] if row else kind, ident), "owner": owner, "why": why,
        "refs": {"url": url, "origin_id": ident, "snapshot": "%s/%s" % (SNAP_DIR.replace(os.sep, "/"), slug)},
        "route": route, "gaps": gaps,
    }
    if man:
        t["snapshot"] = {k: man.get(k) for k in ("version", "fetched_at", "route", "files")}
        t["check"] = changed_check(kind, ident, url, man.get("version"))
    else:
        t["check"] = {"probe": "Open %s and confirm it is still where this project lives" % url, "confirmed": None}
    return t


def find_sources(root, ext=None, connectors=(), clis=None, declared=None):
    """The project's sources as M9 `source` things. `ext`: scan_external's result (its remotes and data sources);
    `declared`: the owner's, from `kit.py carte add` (kind `source`, refs.url)."""
    root = os.path.abspath(root)
    things = (ext or {}).get("things") or []
    proj = project_name(root, things)
    out, seen = [], set()

    def put(kind, ident, url, owner, why, decl=None):
        if kind and (kind, ident) not in seen:
            seen.add((kind, ident))
            out.append(_source(root, kind, ident, url, owner, connectors, clis, why, decl))
        return out[-1] if out and out[-1]["id"] == "source:%s/%s" % (kind, ident) else None

    for t in things:
        refs = t.get("refs") or {}
        url = refs.get("url") or refs.get("remote_url") or ""
        if t.get("kind") == "git-remote":
            kind, ident = classify(url)
            if kind:
                s = put(kind, ident, url, "project", "its git remote %s" % t["id"].split(":", 1)[-1])
                if s and not s.get("snapshot"):            # this clone IS its copy: read, at its HEAD
                    head = _head(root)
                    s["snapshot"] = {"version": head, "fetched_at": "this clone", "route": "export", "files": None}
                    s["gaps"] = [g for g in s["gaps"] if not g.startswith("not read yet")]
                    s["check"] = changed_check(kind, ident, url, head)
        elif t.get("service") == "huggingface" and refs.get("repo_id"):
            rid = refs["repo_id"]
            if _owned_hf(root, rid, proj):
                ident = ("datasets/" if refs.get("repo_type") == "dataset" else "spaces/" if refs.get("repo_type") == "space" else "") + rid
                put("huggingface", ident, url, "project", "its own %s store" % (refs.get("repo_type") or "model"))
    for d in declared or []:
        url = (d.get("refs") or {}).get("url") or d.get("url") or ""
        kind, ident = classify(url)
        put(kind or "other", ident or _slug(url or d.get("id")), url, "declared", "named by the owner", d)
    own = {_account(k, i) for (k, i) in seen if k in REPO_KINDS}   # the accounts its remotes and stores belong to
    for (kind, ident), e in sorted(linked_sources(root).items()):
        if kind in REPO_KINDS and _account(kind, ident) not in own and not (
                kind == "huggingface" and _owned_hf(root, ident.split("/", 1)[1] if ident.startswith(("datasets/", "spaces/")) else ident, proj)):
            continue       # someone else's repo or model: a dependency (an M9 data source), not where this project lives
        put(kind, ident, e["url"], "link", "linked from %s" % ", ".join(e["files"]))
    return out


def project_name(root, things=()):
    """The project's name: .kit/config.json's `project`, else its git remote's repo name, else the folder's."""
    try:
        with open(os.path.join(root, ".kit", "config.json"), encoding="utf-8") as fh:
            n = json.load(fh).get("project")
        if n:
            return str(n)
    except (OSError, ValueError, AttributeError):
        pass
    for t in things:
        rid = (t.get("refs") or {}).get("repo_id")
        if t.get("kind") == "git-remote" and rid:
            return rid.split("/")[-1]
    return os.path.basename(root.rstrip(os.sep))


def _head(root):
    try:
        from kitcore import common
        r = common.git("rev-parse", "HEAD", cwd=root, timeout=10)
        return r.stdout.strip() if r.returncode == 0 else None
    except Exception:       # noqa: BLE001  no git here: no version, the check says so
        return None


def _account(kind, ident):
    parts = str(ident).split("/")
    return (kind, (parts[1] if parts[0] in ("datasets", "spaces") and len(parts) > 2 else parts[0]).lower())


def declared_sources(root):
    """The owner's answers to "where does this project live?": `kit.py carte add` entries of kind `source`."""
    try:
        from kitcore import carte_entries
        return [t for t in (carte_entries.load(root).get("things") or []) if t.get("kind") == "source"]
    except Exception:
        return []


def changed_check(kind, ident, url, version):
    """`--check-external`: "changed since the snapshot?" A run check that fails when the live version differs."""
    if not version:
        return {"probe": "Open %s: changed since the snapshot? (no version recorded)" % url, "confirmed": None}
    v = str(version).replace("'", "")
    if kind == "github":
        return {"run": "test \"$(GIT_TERMINAL_PROMPT=0 git ls-remote %s HEAD 2>/dev/null | cut -f1)\" = '%s'" % (
            "https://github.com/%s" % ident, v)}
    if kind == "huggingface":
        api = "datasets" if ident.startswith("datasets/") else "spaces" if ident.startswith("spaces/") else "models"
        repo = ident.split("/", 1)[1] if api != "models" else ident
        return {"run": "python3 -I -c \"import json,os,sys,urllib.request as u;r=u.Request('https://huggingface.co/api/%s/%s');"
                       "t=os.environ.get('HF_TOKEN');t and r.add_header('Authorization','Bearer '+t);"
                       "sys.exit(0 if json.load(u.urlopen(r,timeout=10)).get('sha')=='%s' else 1)\"" % (api, repo, v)}
    return {"probe": "Open %s: is it still version %s (the snapshot's)?" % (url, v), "confirmed": None}


def record_snapshot(root, slug, origin, route, version=None, unreadable=(), when=None):
    """Write `.board/sources/<slug>/manifest.json` for a copy the AI fetched into that folder: origin URL or id, version
    or modified time, when, by which route, the files there, and what could not be read and why."""
    d = os.path.join(os.path.abspath(root), SNAP_DIR, _slug(slug))
    if not os.path.isdir(d):
        raise ValueError("%s: no snapshot folder; fetch the source into it first (step0/sources.md)" % d)
    if route not in ROUTE_ORDER:
        raise ValueError("route must be one of %s" % ", ".join(ROUTE_ORDER))
    files = sorted(os.path.relpath(os.path.join(a, n), d) for a, _s, ns in os.walk(d) for n in ns if n != MANIFEST)
    gaps = [u if isinstance(u, dict) else {"what": str(u).split(":", 1)[0], "why": str(u).split(":", 1)[-1].strip()}
            for u in unreadable or ()]
    man = {"origin": origin, "version": version, "fetched_at": when or datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
           "route": route, "files": files, "unreadable": gaps}
    with open(os.path.join(d, MANIFEST), "w", encoding="utf-8") as fh:
        json.dump(man, fh, indent=1, ensure_ascii=False)
        fh.write("\n")
    return man


# ── the three readers added to M4: spreadsheets, PDF text, slides (no dependency: zip XML and pdftotext) ─────────
_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
       "a": "http://schemas.openxmlformats.org/drawingml/2006/main"}


def _xml(z, name):
    try:
        return ElementTree.fromstring(z.read(name))
    except (KeyError, ElementTree.ParseError):
        return None


def read_xlsx(path):
    """{sheets: [{name, headers, rows}], external: [files its formulas point to]} or {error}."""
    try:
        z = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as e:
        return {"error": "not a readable .xlsx (%s)" % e}
    with z:
        shared = []
        sst = _xml(z, "xl/sharedStrings.xml")
        if sst is not None:
            shared = ["".join(x.text or "" for x in si.iter("{%s}t" % _NS["m"])) for si in sst.findall("m:si", _NS)]
        wb = _xml(z, "xl/workbook.xml")
        names = [s.get("name") for s in wb.findall("m:sheets/m:sheet", _NS)] if wb is not None else []
        sheets, external = [], set()
        for i, name in enumerate(names, 1):
            ws = _xml(z, "xl/worksheets/sheet%d.xml" % i)
            if ws is None:
                continue
            rows = ws.findall("m:sheetData/m:row", _NS)
            headers = []
            if rows:
                for c in rows[0].findall("m:c", _NS):
                    v = c.find("m:v", _NS)
                    is_ = c.find("m:is/m:t", _NS)
                    val = (is_.text if is_ is not None else v.text if v is not None else "") or ""
                    if c.get("t") == "s" and val.isdigit() and int(val) < len(shared):
                        val = shared[int(val)]
                    headers.append(val)
            for f in ws.iter("{%s}f" % _NS["m"]):
                for m in re.finditer(r"\[([^\]]+\.(?:xlsx?|csv))\]|'([^']+\.xlsx?)'!", f.text or ""):
                    external.add(m.group(1) or m.group(2))
            sheets.append({"name": name, "headers": headers, "rows": max(0, len(rows) - 1)})
        for n in z.namelist():
            if n.startswith("xl/externalLinks/_rels/"):
                rel = _xml(z, n)
                for r in (rel if rel is not None else []):
                    if r.get("Target"):
                        external.add(r.get("Target"))
    return {"sheets": sheets, "external": sorted(external)}


def read_csv_head(path):
    try:
        with open(path, encoding="utf-8", errors="ignore") as fh:
            lines = fh.read().splitlines()
    except OSError as e:
        return {"error": str(e)}
    return {"sheets": [{"name": os.path.basename(path), "headers": (lines[0].split(",") if lines else []),
                        "rows": max(0, len(lines) - 1)}], "external": []}


def read_pdf(path):
    """{text, pages} through pdftotext, or {error} naming why (no pdftotext here, a scan with no text layer)."""
    if not _on_path("pdftotext"):
        return {"error": "no pdftotext on this machine (poppler-utils): the PDF is listed, its text not read"}
    try:
        r = subprocess.run(["pdftotext", "-layout", path, "-"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError) as e:
        return {"error": "pdftotext failed: %s" % e}
    if r.returncode != 0:
        return {"error": "pdftotext failed: %s" % (r.stderr.strip()[:200] or r.returncode)}
    text = r.stdout
    if not text.strip():
        return {"error": "no text layer (a scan): only OCR would read it"}
    return {"text": text, "pages": text.count("\f") + (0 if text.endswith("\f") else 1)}


def read_pptx(path):
    """{slides: [{n, title, text}]} from the slide XML, or {error}."""
    try:
        z = zipfile.ZipFile(path)
    except (OSError, zipfile.BadZipFile) as e:
        return {"error": "not a readable .pptx (%s)" % e}
    with z:
        names = sorted((n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)),
                       key=lambda n: int(re.search(r"(\d+)", n).group(1)))
        slides = []
        for n in names:
            x = _xml(z, n)
            if x is None:
                continue
            paras = ["".join(t.text or "" for t in p.iter("{%s}t" % _NS["a"])) for p in x.iter("{%s}p" % _NS["a"])]
            paras = [p for p in paras if p.strip()]
            slides.append({"n": len(slides) + 1, "title": paras[0] if paras else "", "text": "\n".join(paras)})
    return {"slides": slides}


READERS = {".xlsx": read_xlsx, ".xlsm": read_xlsx, ".csv": read_csv_head, ".pdf": read_pdf, ".pptx": read_pptx}


def read_snapshot(root, slug):
    """What the added readers get from one snapshot: {files: {rel: result}, unreadable: [{what, why}]}. Markdown, Word,
    LaTeX, Power BI and folders are the M4 readers' (they run on the same folder unchanged)."""
    d = os.path.join(os.path.abspath(root), SNAP_DIR, slug)
    res, bad = {}, []
    for a, _s, ns in os.walk(d):
        for n in sorted(ns):
            ext = os.path.splitext(n)[1].lower()
            if ext in READERS:
                rel = os.path.relpath(os.path.join(a, n), d)
                r = READERS[ext](os.path.join(a, n))
                res[rel] = r
                if r.get("error"):
                    bad.append({"what": rel, "why": r["error"]})
    return {"files": res, "unreadable": bad}


def read_all(root):
    """{slug: {files, unreadable, manifest}} for every snapshot in `.board/sources/` ({} when there is none)."""
    base = os.path.join(os.path.abspath(root), SNAP_DIR)
    out = {}
    if os.path.isdir(base):
        for slug in sorted(os.listdir(base)):
            if os.path.isdir(os.path.join(base, slug)):
                r = read_snapshot(root, slug)
                man = manifest_of(root, slug) or {}
                r["unreadable"] = (man.get("unreadable") or []) + r["unreadable"]
                r["manifest"] = bool(man)
                out[slug] = r
    return out


def sources_reader(root, cfg=None):
    """The map's reader over `.board/sources/` (same shape as the M4 readers): a thing per file the added readers read
    (sheets, PDF, slides), each linked to its snapshot with a check, and a `gap` flag per thing that could not be read."""
    snaps = read_all(root)
    if not snaps:
        return None
    things, links, flags = [], [], []
    rel0 = SNAP_DIR.replace(os.sep, "/")
    for slug, r in snaps.items():
        sid = "snapshot:%s" % slug
        things.append({"id": sid, "kind": "snapshot", "name": slug, "path": "%s/%s" % (rel0, slug), "manifest": r["manifest"]})
        if not r["manifest"]:
            flags.append({"kind": "gap", "thing": sid, "text": "%s has no manifest.json: record it (`step0_scan.py --record-source %s`)" % (slug, slug)})
        for rel, res in sorted(r["files"].items()):
            if res.get("error"):
                continue
            path = "%s/%s/%s" % (rel0, slug, rel)
            if "sheets" in res:
                t = {"id": "sheet:" + path, "kind": "spreadsheet", "path": path,
                     "sheets": [{"name": x["name"], "headers": x["headers"][:20], "rows": x["rows"]} for x in res["sheets"]],
                     "external": res.get("external") or []}
            elif "slides" in res:
                t = {"id": "slides:" + path, "kind": "slides", "path": path, "titles": [x["title"] for x in res["slides"]][:40]}
            else:
                t = {"id": "pdf:" + path, "kind": "pdf", "path": path, "pages": res.get("pages"),
                     "head": " ".join((res.get("text") or "").split())[:200]}
            things.append(t)
            links.append({"from": sid, "to": t["id"], "kind": "holds", "check": {"exists": [path]}})
        for u in r["unreadable"]:
            flags.append({"kind": "gap", "thing": sid, "text": "%s: %s: %s" % (slug, u.get("what"), u.get("why"))})
    n = sum(1 for t in things if t["kind"] != "snapshot")
    return {"summary": "sources: %d snapshot(s), %d file(s) read, %d gap(s)" % (len(snaps), n, len(flags)),
            "things": things, "links": links, "flags": flags}


def attach(root, ext, connectors=(), clis=None):
    """Add the sources to scan_external's result in place (things, a link each to the project, the summary); returns
    the sources. Errors never break step 0: a failure is one flag."""
    try:
        srcs = find_sources(root, ext, connectors=connectors, clis=clis, declared=declared_sources(root))
    except Exception as e:      # noqa: BLE001  step 0 goes on; the flag names it
        ext.setdefault("flags", []).append("sources: %s" % e)
        return []
    have = {t.get("id") for t in ext.get("things") or []}
    for s in srcs:
        if s["id"] not in have:
            ext.setdefault("things", []).append(s)
    read = read_all(root)
    for s in srcs:
        slug = s["refs"]["snapshot"].rsplit("/", 1)[-1]
        for u in (read.get(slug) or {}).get("unreadable") or []:
            g = "%s: %s" % (u.get("what"), u.get("why"))
            if g not in s["gaps"]:
                s["gaps"].append(g)
    if srcs:
        ext["summary"] = "%s; %d source(s), %d gap(s)" % (ext.get("summary") or "workflow", len(srcs), sum(len(s["gaps"]) for s in srcs))
    return srcs


def workflow_lines(things):
    """The `## Sources` section of workflow.md: each place, its route, its snapshot; then every gap."""
    srcs = [t for t in things or [] if t.get("kind") == "source"]
    if not srcs:
        return ["- (none found: answer step 0's question \"where does this project live?\"; `kit.py carte add` a source)"]
    L = []
    for s in srcs:
        snap = s.get("snapshot") or {}
        state = ("snapshot %s, %s" % (snap.get("fetched_at") or "?", snap.get("version") or "no version")) if snap else "no snapshot yet"
        L.append("- **%s** (%s): %s; route: %s (%s); %s" % (s["name"], s["owner"], s["refs"].get("url") or "?",
                                                            s["route"]["via"], s["route"]["how"], state))
    gaps = [(s["name"], g) for s in srcs for g in s.get("gaps") or []]
    if gaps:
        L += ["", "### What could not be read (gaps)"] + ["- %s: %s" % (n, g) for n, g in gaps]
    return L


def question_lines(things):
    """Step 0's confirmation question: where the project lives, and every gap by name."""
    srcs = [t for t in things or [] if t.get("kind") == "source"]
    q = ["Where does this project live? Name every place outside this repo (Docs, Sheets, Drive, Notion, a Claude Project, "
         "a data store): each becomes a source (`kit.py carte add`)."]
    gaps = [(s["name"], g) for s in srcs for g in s.get("gaps") or []]
    if gaps:
        q.append("These could not be read, name what to export or share: " + "; ".join("%s: %s" % x for x in gaps))
    return q
