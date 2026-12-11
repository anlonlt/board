"""kitcore._map_sources (P5.1b): where a project lives beyond its repo, each place a `source` thing in the M9 inventory
with the route that reads it, its snapshot in .board/sources/<id>/ and every gap named.

Routes, in this order: (a) a connector this session has (the tools step 0 recorded with `kit.py probe --tools`);
(b) an export or CLI the project already uses (`gh`, `hf`); (c) a browser (Claude in Chrome, a found profile);
(d) the owner, in one question naming what to export or share. No script calls a connector: the AI fetches, by the
steps in `step0/sources.md`, and records what it got with `kit.py sources record`.
"""
import csv
import io
import json
import os
import re
import shutil
import zipfile
import zlib
from datetime import datetime, timezone

SOURCES_DIR = os.path.join(".board", "sources")
WHERE = "where.json"            # the owner's answers to "where does this project live?"
# (kind, label, url pattern (group 1 is the id), connector tool words, CLI, the export to ask for)
ROUTES = [
    ("gdoc", "Google Doc", r"docs\.google\.com/document/d/([\w-]{10,})", ["google_drive", "drive_fetch", "Google_Drive", "gdocs"], "", "Markdown or .docx"),
    ("gsheet", "Google Sheet", r"docs\.google\.com/spreadsheets/d/([\w-]{10,})", ["google_drive", "drive_fetch", "Google_Drive", "Google_Sheets"], "", ".xlsx or one .csv per sheet"),
    ("gslides", "Google Slides", r"docs\.google\.com/presentation/d/([\w-]{10,})", ["google_drive", "drive_fetch", "Google_Drive"], "", ".pptx or PDF"),
    ("gdrive", "Google Drive", r"drive\.google\.com/(?:drive/(?:u/\d+/)?folders/|file/d/|open\?id=)([\w-]{10,})", ["google_drive", "drive_fetch", "Google_Drive"], "", "the folder as .zip"),
    ("notion", "Notion page", r"notion\.(?:so|site)/(?:[^\s)\]\"'>]*?-)?([0-9a-f]{32})", ["notion"], "", "Markdown export"),
    ("claude-project", "Claude Project", r"claude\.ai/project/([\w-]{8,})", ["claude_ai_project"], "", "its instructions and files"),
    ("claude-artifact", "Claude artifact", r"claude\.ai/(?:code/)?artifact/([\w-]{8,})", ["Artifact", "ArtifactData"], "", "the page as HTML"),
    ("claude-chat", "Claude chat", r"claude\.ai/(?:chat|share)/([\w-]{8,})", [], "", "the chat as Markdown"),
    ("sharepoint", "Microsoft 365", r"([\w-]+\.sharepoint\.com/[^\s)\]\"'>]+)", ["sharepoint", "Microsoft_365", "read_resource"], "", "the file itself"),
    ("onedrive", "OneDrive", r"(onedrive\.live\.com/[^\s)\]\"'>]+|1drv\.ms/[^\s)\]\"'>]+)", ["onedrive", "Microsoft_365"], "", "the file itself"),
    ("outlook", "Outlook mail", r"outlook\.(?:office|office365|live)\.com/mail/([^\s)\]\"'>]+)", ["outlook"], "", "the thread as .eml"),
    ("gmail", "Gmail", r"mail\.google\.com/mail/[^\s)\]\"'>]*#[\w/]*?([0-9a-zA-Z]{12,})", ["Gmail", "gmail"], "", "the thread as .eml"),
    ("linear", "Linear issue", r"linear\.app/[^/\s]+/issue/([\w-]+)", ["linear"], "", "the issue as Markdown"),
    ("huggingface", "Hugging Face", r"huggingface\.co/((?:datasets/|spaces/)?[\w.-]+/[\w.-]+)", ["huggingface", "hf_"], "hf", "the files (`hf download`)"),
    ("github", "GitHub", r"github\.com/([\w.-]+/[\w.-]+?)(?:\.git)?(?=[/\s)\]\"'`>,.]|$)", ["github"], "gh", "a clone"),
]
PUBLIC = ("github", "huggingface")     # code and model hosts: a link there is often a reference, not the project's place
# route (b) with no CLI: the public HTTP API every session can call (a private repo fails there: recorded as its gap)
PUBLIC_API = {"huggingface": "the Hub's HTTP API (https://huggingface.co/api/<id>)",
              "github": "git over https (a clone of the public repository)"}
PARTIAL = {"claude-project": "a Claude Project is read only in part: from one chat the AI sees its instructions and the "
                             "files in that chat, never a list of all of them"}
BROWSER_TOOLS = ("claude-in-chrome", "Claude_Browser", "playwright", "browser_")
TEXT_EXT = (".md", ".txt", ".json", ".toml", ".yml", ".yaml", ".py", ".ts", ".js", ".html", ".rst", ".cfg", ".ini")
SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv", "dist", "build", ".kit", ".claude", ".agents"}
# measured: Harmonize's largest Markdown note is 190 KB; a text file over 1 MB is data, not where links are written
MAX_TEXT = 1 << 20


def _now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _slug(s):
    return re.sub(r"[^a-z0-9]+", "-", str(s or "").lower()).strip("-")[:48] or "source"


def routes(cfg=None):
    """The URL table: ROUTES, then the project's own rows (`kit.sources.routes`: [{kind, label, pattern, tools, cli,
    export}]): open-ended, never a fixed list."""
    out = list(ROUTES)
    for r in (((cfg or {}).get("kit") or {}).get("sources") or {}).get("routes") or []:
        if isinstance(r, dict) and r.get("kind") and r.get("pattern"):
            out.append((r["kind"], r.get("label") or r["kind"], r["pattern"], list(r.get("tools") or []), r.get("cli") or "",
                        r.get("export") or "the file itself"))
    return out


def _clean_url(u):
    return u.rstrip(".,;:`'\")]>")


def from_text(text, where, table):
    """[{kind, label, id, url, found_in}] of every link in `text` a route knows."""
    out = []
    for kind, label, pat, _t, _c, _e in table:
        for m in re.finditer(r"https?://(?:www\.)?" + pat, text, re.I):
            sid = m.group(1)
            if "<" in sid or sid.lower().startswith(("your", "user/", "owner/", "org/", "api/", "docs/", "settings/")):
                continue                                 # a template placeholder, not a place
            out.append({"kind": kind, "label": label, "id": sid.strip("/"), "url": _clean_url(m.group(0)), "found_in": where})
    return out


def find(root, things=None, cfg=None, where=None):
    """The project's sources (see find_all)."""
    return find_all(root, things, cfg, where)[0]


def find_all(root, things=None, cfg=None, where=None):
    """(sources, how many references were left out). Every source of the project: the links in its text files, its M9 things (git remotes, data sources) and the
    owner's answers (`.board/sources/where.json`: a URL or a local folder each). One row per (kind, id)."""
    root = os.path.abspath(root)
    table = routes(cfg)
    rows = []
    for dp, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not (os.path.relpath(os.path.join(dp, d), root).replace(os.sep, "/")
                                                                     .startswith(SOURCES_DIR.replace(os.sep, "/")))]
        for fn in files:
            if not fn.endswith(TEXT_EXT):
                continue
            p = os.path.join(dp, fn)
            try:
                if os.path.getsize(p) > MAX_TEXT:
                    continue
                with open(p, encoding="utf-8", errors="ignore") as fh:
                    txt = fh.read()
            except OSError:
                continue
            rows += from_text(txt, os.path.relpath(p, root).replace(os.sep, "/"), table)
    for t in things or ():
        url = (t.get("refs") or {}).get("url") or ""
        if t.get("kind") in ("git-remote", "external-datasource") and url:
            rows += from_text(url, "map: %s" % t["id"], table)
    answers = where if where is not None else _read_json(os.path.join(root, SOURCES_DIR, WHERE)).get("answers") or []
    for a in answers:
        a = str(a).strip()
        hit = from_text(a, "the owner's answer", table)
        if hit:
            rows += hit
        elif a and not re.match(r"https?://", a):
            p = os.path.expanduser(a) if os.path.isabs(os.path.expanduser(a)) else os.path.join(root, a)
            rows.append({"kind": "folder", "label": "A folder", "id": os.path.basename(p.rstrip("/")) or p, "url": p,
                         "found_in": "the owner's answer"})
        elif a:
            rows.append({"kind": "web", "label": "A web page", "id": a, "url": a, "found_in": "the owner's answer"})
    own = owners(things, answers)
    refs = [r for r in rows if r["kind"] in PUBLIC and _owner(r) not in own]
    rows = [r for r in rows if r not in refs]
    seen, out = {}, []
    for r in rows:
        key = (r["kind"], r["id"].lower())
        if key in seen:
            seen[key]["found_in"] = sorted(set(seen[key]["found_in"].split(", ") + [r["found_in"]]))[:4]
            seen[key]["found_in"] = ", ".join(seen[key]["found_in"])
            continue
        r = dict(r, sid=_slug("%s-%s" % (r["kind"], r["id"].split("/")[-1])))
        seen[key] = r
        out.append(r)
    return out, len({(r["kind"], r["id"].lower()) for r in refs})


def _owner(r):
    return r["id"].lower().replace("datasets/", "").replace("spaces/", "").split("/")[0]


def owners(things, answers=()):
    """Whose GitHub and Hugging Face places are the project's own: its git remotes', the data stores step 0 found
    (M9), and any the owner named. Everyone else's is a reference the project cites, not a place it lives."""
    out = set()
    for t in things or ():
        url = (t.get("refs") or {}).get("url") or ""
        rid = (t.get("refs") or {}).get("repo_id") or ""
        if t.get("kind") in ("git-remote", "external-datasource"):
            m = re.search(r"(?:github\.com|huggingface\.co)[/:](?:datasets/|spaces/)?([\w.-]+)/", url)
            if m:
                out.add(m.group(1).lower())
            if "/" in rid:
                out.add(rid.split("/")[0].lower())
    for a in answers or ():
        m = re.search(r"(?:github\.com|huggingface\.co)/(?:datasets/|spaces/)?([\w.-]+)", str(a))
        if m:
            out.add(m.group(1).lower())
    return out


def _read_json(p):
    try:
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def route(src, tools=(), clis=(), browsers=(), cfg=None):
    """How this source is read: {route: connector|cli|api|browser|folder|owner, via, ask}. (a) a connector this session
    has, (b) a CLI the project uses, or a public host's HTTP API, (c) a browser, (d) the owner, with the one question
    naming what to share."""
    row = next((r for r in routes(cfg) if r[0] == src["kind"]), None)
    words, cli, export = (row[3], row[4], row[5]) if row else ([], "", "the file itself")
    names = [str(t) for t in tools or ()]
    if src["kind"] == "folder":
        ok = os.path.isdir(src["url"])
        return {"route": "folder" if ok else "owner", "via": src["url"] if ok else "",
                "ask": "" if ok else "the folder %s is not on this computer: drop it into %s/%s/" % (src["url"], SOURCES_DIR, src["sid"])}
    for w in words:
        hit = next((n for n in names if w.lower() in n.lower()), None)
        if hit:
            return {"route": "connector", "via": hit, "ask": ""}
    if cli:
        hit = next((c for c in clis or () if c == cli or c.startswith(cli)), None)
        if hit:
            return {"route": "cli", "via": hit, "ask": ""}
    if src["kind"] in PUBLIC_API:
        return {"route": "api", "via": PUBLIC_API[src["kind"]], "ask": ""}
    b = next((n for n in names for w in BROWSER_TOOLS if w.lower() in n.lower()), None)
    if b or browsers:
        return {"route": "browser", "via": b or "browser profile: %s" % list(browsers)[0], "ask": ""}
    return {"route": "owner", "via": "",
            "ask": "%s %s: export %s into %s/%s/, or connect a %s connector to this session" % (
                src["label"], src["url"], export, SOURCES_DIR, src["sid"], src["label"])}


# ---------------------------------------------------------------- the snapshot and its readers
def read_xlsx(p):
    """Sheets, their headers and row counts, and the formulas that reach another file."""
    out = {"sheets": [], "external_refs": []}
    with zipfile.ZipFile(p) as z:
        names = z.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            x = z.read("xl/sharedStrings.xml").decode("utf-8", "ignore")
            shared = [re.sub(r"<[^>]+>", "", s) for s in re.findall(r"<si>(.*?)</si>", x, re.S)]
        wb = z.read("xl/workbook.xml").decode("utf-8", "ignore") if "xl/workbook.xml" in names else ""
        sheet_names = re.findall(r'<sheet[^>]*name="([^"]+)"', wb)
        files = sorted([n for n in names if re.match(r"xl/worksheets/sheet\d+\.xml$", n)],
                       key=lambda n: int(re.search(r"(\d+)", n.rsplit("/", 1)[1]).group(1)))
        for i, n in enumerate(files):
            x = z.read(n).decode("utf-8", "ignore")
            rows = re.findall(r"<row[^>]*>(.*?)</row>", x, re.S)
            head = []
            if rows:
                for c in re.findall(r"<c([^>]*)>(.*?)</c>", rows[0], re.S):
                    v = re.search(r"<v>(.*?)</v>", c[1], re.S) or re.search(r"<t[^>]*>(.*?)</t>", c[1], re.S)
                    v = v.group(1) if v else ""
                    head.append(shared[int(v)] if 't="s"' in c[0] and v.isdigit() and int(v) < len(shared) else v)
            ext = [f for f in re.findall(r"<f[^>]*>(.*?)</f>", x, re.S) if re.search(r"\[[^\]]+\]", f)]
            out["sheets"].append({"name": sheet_names[i] if i < len(sheet_names) else n, "header": head[:20], "rows": len(rows)})
            out["external_refs"] += ext[:5]
        out["external_refs"] += [n for n in names if n.startswith("xl/externalLinks/") and n.endswith(".xml")]
    return out


def read_pptx(p):
    """Each slide's text."""
    with zipfile.ZipFile(p) as z:
        files = sorted([n for n in z.namelist() if re.match(r"ppt/slides/slide\d+\.xml$", n)],
                       key=lambda n: int(re.search(r"(\d+)\.xml$", n).group(1)))
        return {"slides": [" ".join(re.findall(r"<a:t>(.*?)</a:t>", z.read(n).decode("utf-8", "ignore"), re.S))[:400]
                           for n in files]}


def read_pdf(p):
    """The text of a PDF's content streams (plain and Flate), stdlib only. A scan has none: said as a gap."""
    with open(p, "rb") as fh:
        raw = fh.read()
    chunks = []
    for m in re.finditer(rb"stream\r?\n(.*?)\r?\nendstream", raw, re.S):
        data = m.group(1)
        try:
            data = zlib.decompress(data)
        except zlib.error:
            pass
        for t in re.findall(rb"\((.*?)(?<!\\)\)\s*Tj|\[(.*?)\]\s*TJ", data, re.S):
            s = t[0] or b"".join(re.findall(rb"\((.*?)(?<!\\)\)", t[1], re.S))
            chunks.append(s.replace(rb"\(", b"(").replace(rb"\)", b")").decode("latin-1", "ignore"))
    text = re.sub(r"\s+", " ", " ".join(chunks)).strip()
    return {"pages": len(re.findall(rb"/Type\s*/Page[^s]", raw)), "text": text[:2000], "chars": len(text)}


def read_csv(p):
    with open(p, encoding="utf-8", errors="ignore", newline="") as fh:
        rows = list(csv.reader(fh))
    return {"header": rows[0][:20] if rows else [], "rows": max(0, len(rows) - 1)}


def read_file(p):
    """(what the reader found, '' ) or (None, why it could not be read)."""
    ext = os.path.splitext(p)[1].lower()
    try:
        if ext in (".xlsx", ".xlsm"):
            return read_xlsx(p), ""
        if ext == ".pptx":
            return read_pptx(p), ""
        if ext == ".pdf":
            r = read_pdf(p)
            return (r, "") if r["chars"] else (None, "no text layer (a scan, or an encoding this reader does not decode)")
        if ext == ".csv":
            return read_csv(p), ""
        if ext == ".docx":
            from kitcore import _map_readers
            return {"text": _map_readers.docx_text(p)[:2000]}, ""
        if ext in TEXT_EXT or ext in (".eml", ".csv", ".tsv"):
            with open(p, encoding="utf-8", errors="ignore") as fh:
                t = fh.read()
            return {"lines": t.count("\n") + 1, "head": t[:400]}, ""
    except (OSError, zipfile.BadZipFile, KeyError, ValueError) as e:
        return None, "the file is damaged or not what its name says: %s" % e
    return None, "no reader for %s files" % (ext or "extensionless")


def snapshot_dir(root, sid):
    return os.path.join(os.path.abspath(root), SOURCES_DIR, sid)


def record(root, src, route_name, version="", unread=(), files=()):
    """`kit.py sources record`: what the AI fetched lands in .board/sources/<sid>/ with its manifest: origin, version,
    when, by which route, and what could not be read and why."""
    d = snapshot_dir(root, src["sid"])
    os.makedirs(d, exist_ok=True)
    for f in files or ():
        shutil.copy2(f, os.path.join(d, os.path.basename(f)))
    man = {"origin": src["url"], "kind": src["kind"], "id": src["id"], "version": str(version or ""), "fetched_at": _now(),
           "route": route_name, "unread": [{"what": w, "why": y} for w, y in unread or ()]}
    if src["kind"] in PARTIAL and not any(PARTIAL[src["kind"]] == u["why"] for u in man["unread"]):
        man["unread"].append({"what": "the rest of the project", "why": PARTIAL[src["kind"]]})
    with open(os.path.join(d, "manifest.json"), "w", encoding="utf-8") as fh:
        json.dump(man, fh, indent=1, sort_keys=True)
    return man


def read_snapshot(root, sid):
    """The readers run on a snapshot: {manifest, files: {name: what}, unread: [{what, why}]} (manifest {} when none)."""
    d = snapshot_dir(root, sid)
    man = _read_json(os.path.join(d, "manifest.json"))
    out = {"manifest": man, "files": {}, "unread": list(man.get("unread") or [])}
    if not os.path.isdir(d):
        return out
    for dp, _dirs, fs in os.walk(d):
        for fn in sorted(fs):
            if fn == "manifest.json":
                continue
            p = os.path.join(dp, fn)
            got, why = read_file(p)
            rel = os.path.relpath(p, d).replace(os.sep, "/")
            if got is None:
                out["unread"].append({"what": rel, "why": why})
            else:
                out["files"][rel] = got
    return out


def survey(root, things=None, tools=(), clis=(), browsers=(), cfg=None, where=None):
    """Every source with its route, its snapshot read and its gaps: [{..., route, via, ask, snapshot, gaps: [why]}]."""
    return survey_rows(find(root, things, cfg, where), root, tools, clis, browsers, cfg)


def survey_rows(found, root, tools=(), clis=(), browsers=(), cfg=None):
    out = []
    for s in found:
        r = route(s, tools, clis, browsers, cfg)
        snap = read_snapshot(root, s["sid"]) if s["kind"] != "folder" else {"manifest": {}, "files": {}, "unread": []}
        if s["kind"] == "folder" and r["route"] == "folder":
            for dp, _dirs, fs in os.walk(s["url"]):
                for fn in sorted(fs)[:200]:
                    got, why = read_file(os.path.join(dp, fn))
                    rel = os.path.relpath(os.path.join(dp, fn), s["url"]).replace(os.sep, "/")
                    if got is None:
                        snap["unread"].append({"what": rel, "why": why})
                    else:
                        snap["files"][rel] = got
        gaps = ["%s: %s" % (u["what"], u["why"]) for u in snap["unread"]]
        if r["route"] == "owner":
            gaps.insert(0, "nothing here can read it: %s" % r["ask"])
        elif s["kind"] != "folder" and not snap["manifest"]:
            gaps.append("not fetched yet: read it by %s (%s), then `kit.py sources record %s`" % (r["route"], r["via"], s["sid"]))
        if s["kind"] in PARTIAL and not any(PARTIAL[s["kind"]] in g for g in gaps):
            gaps.append(PARTIAL[s["kind"]])
        out.append(dict(s, route=r["route"], via=r["via"], ask=r["ask"], snapshot=snap, gaps=gaps))
    return out


def as_things(rows):
    """The sources as M9 things (kind `source`), each with its origin link so the board points at the live file."""
    return [{"id": "source:%s" % r["sid"], "kind": "source", "name": "%s (%s)" % (r["label"], r["id"]),
             "refs": {"url": r["url"], "route": r["route"], "via": r["via"], "found_in": r["found_in"]},
             "gaps": r["gaps"], "check": {"exists": ["."]} if r["route"] != "owner" else {"probe": r["ask"]}} for r in rows]


def lines(rows, references=0):
    """workflow.md's `## Sources` section: one line a source, its route, and each gap said (never an empty section)."""
    tail = ["- %d links to other people's repositories and models are cited, not surveyed (name one in "
            "`.board/sources/where.json` if the project lives there)." % references] if references else []
    if not rows:
        return ["- No source outside the repo was found; tell step 0 where else the project lives "
                "(`.board/sources/where.json`, `{\"answers\": [\"<url or folder>\"]}`)."] + tail
    out = []
    for r in rows:
        out.append("- **%s** %s: read by %s%s%s" % (r["label"], r["url"], r["route"], " (%s)" % r["via"] if r["via"] else "",
                                                   "; gap: " + "; ".join(r["gaps"][:3]) if r["gaps"] else ""))
    return out + tail


def question_lines(rows):
    """The step 0 question's lines: the sources, and every gap named (the owner answers what to export or share)."""
    if not rows:
        return ["- **Where else does this project live?** Nothing outside the repo was found: name any document, "
                "sheet, drive folder, Notion page or Claude Project in your reply."]
    asks = [r["ask"] for r in rows if r["route"] == "owner"]
    other = sum(1 for r in rows if r["gaps"] and r["route"] != "owner")
    out = ["- **Sources outside the repo (%d):** %s" % (len(rows), ", ".join("%s (%s)" % (r["label"], r["route"]) for r in rows[:8])
                                                       + (" +%d more" % (len(rows) - 8) if len(rows) > 8 else ""))]
    for a in asks[:6]:
        out.append("  - needs you: %s" % a)
    if len(asks) > 6:
        out.append("  - needs you: %d more, each named in workflow.md's Sources" % (len(asks) - 6))
    if other:
        out.append("  - %d more to read by their route, or read only in part (gaps in workflow.md's Sources)" % other)
    return out


def tools_recorded(root):
    """The tools step 0 recorded for this session (`kit.py probe --tools`, P3.4e's record_tools); () when none."""
    from kitcore import common
    d = _read_json(os.path.join(common.run_dir(root), "probe.json"))
    return tuple((d.get("tools") or {}).get("names") or ())


def attach(root, ext, cfg=None, tools=None, where=None):
    """Step 0's sources on the M9 scan `ext`: ext["sources"] (each with route and gaps), ext["source_references"] (the
    links to other people's places left out) and one `source` thing each on ext["things"]. -> ext."""
    things = ext.get("things") or []
    clis = [t["id"].split(":", 1)[-1] for t in things if t.get("kind") in ("external-cli", "runner")]
    browsers = [t.get("name") or t["id"] for t in things if t.get("kind") == "browser-profile"]
    rows, refs = find_all(root, things, cfg, where)
    tools = tools_recorded(root) if tools is None else tools
    out = []
    for s in rows:
        out += survey_rows([s], root, tools, clis, browsers, cfg)
    ext["sources"], ext["source_references"] = out, refs
    ext["things"] = [t for t in things if t.get("kind") != "source"] + as_things(out)
    return ext
