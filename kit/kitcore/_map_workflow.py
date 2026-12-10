"""kitcore._map_workflow: M9 external workflow scanner (runners, CLIs, browsers, remotes, services) (P3.3)."""
import glob
import json
import os
import re
import shutil

from kitcore._map_code import CODE_EXT, _file_sha, _git, _is_test, _read, _sanitize_url, list_all

# signal: done's check 6 refuses a step that touched an added entry's anchors without confirming or updating it
# (carte_entries.sources_in_diff, P3.3c); CONFIRM_DAYS 14 only adds a note for a browser probe nobody confirmed in
# two weeks of steps, the owner's cadence for a look at a service no script can reach
CONFIRM_DAYS = 14
CHECK_KINDS = ("contains", "exists", "run", "probe")
EXTERNAL_KINDS = ("runner", "external-cli", "browser-profile", "git-remote", "external-service", "external-datasource",
                  "secret-store")
AGENT_CLIS = ("agy", "claude")
BASE_CLIS = ("git", "gh", "tailscale")
PROJECT_CLIS = (
    ("node", ("package.json",)),
    ("pnpm", ("pnpm-lock.yaml", "package.json")),
    ("npm", ("package.json",)),
    ("python3", ("pyproject.toml", "requirements.txt", ".py")),
    ("uv", ("pyproject.toml", "uv.lock")),
    ("sqlite3", (".kit/config.json",)),
    ("vercel", ("vercel.json",)),
    ("modal", ("modal.App",)),
    ("docker", ("Dockerfile", "docker-compose.yml", "docker-compose.yaml")),
    ("psql", ("drizzle.config.ts", "drizzle.config.js", "prisma/schema.prisma")),
    ("gradle", ("settings.gradle.kts", "settings.gradle", "build.gradle.kts")),
    ("adb", ("settings.gradle.kts", "app/build.gradle.kts")),
)
_SECRET_FIELD_NAMES = {"secret", "token", "password", "passwd", "api_key", "apikey", "access_token",
                       "refresh_token", "private_key", "client_secret", "auth_secret", "database_url"}
_SECRET_VAL_PATTERNS = (
    re.compile(r"\b(?:sk|pk)_(?:live|test)_[A-Za-z0-9]{12,}\b"),
    re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b"),
    re.compile(r"\bhf_[A-Za-z0-9]{16,}\b"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bsk-ant-[A-Za-z0-9_-]{16,}\b"),
    re.compile(r"\bsk-[A-Za-z0-9]{24,}\b"),
    re.compile(r"[a-z][a-z0-9+.-]*://[^/\s:@]+:[^/\s@]+@"),   # credentialed URI user:pass@host
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
)
_ENV_KEY_RE = re.compile(r"^\s*(?:export\s+)?([A-Z][A-Z0-9_]{2,})\s*=")
_SECRET_KEY_HINT = re.compile(
    r"(?:SECRET|TOKEN|KEY|PASSWORD|PASSWD|DSN|CREDENTIAL|AUTH|DATABASE_URL|DB_URL|API_URL|COMPARAISONS_URL|"
    r"HF_|MODAL_|VERCEL_|NEON_|STRIPE_|OPENAI_|ANTHROPIC_|SPOTIFY_|GITHUB_|SENTRY_|SUPABASE_|AWS_|POSTGRES_)",
    re.I,
)
_IGNORE_ENV_KEYS = {"NODE_ENV", "CI", "PORT", "HOST", "HOME", "PATH", "PWD", "TERM", "TZ", "DEBUG", "LANG",
                    "APLOMB_E2E", "NEXT_PUBLIC_APP_URL", "PYTHONUNBUFFERED"}


def _contains_secret_value(obj, path=""):
    """Return a reason string if `obj` holds a forbidden literal secret field or secret-shaped token, else None."""
    if isinstance(obj, dict):
        for k, v in obj.items():
            kl = str(k).lower()
            sub = ("%s.%s" % (path, k)) if path else str(k)
            if kl in _SECRET_FIELD_NAMES and isinstance(v, str) and v.strip():
                return "forbidden secret field `%s` (store only where the secret is kept, never its value)" % sub
            err = _contains_secret_value(v, sub)
            if err:
                return err
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            err = _contains_secret_value(v, "%s[%d]" % (path, i))
            if err:
                return err
    elif isinstance(obj, str):
        for pat in _SECRET_VAL_PATTERNS:
            if pat.search(obj):
                return "secret-shaped value detected at `%s` (never store secrets on the map)" % (path or "value")
    return None


def _expand_home(path, home_dir=None):
    if path.startswith("~/") or path == "~":
        base = os.path.abspath(home_dir or os.path.expanduser("~"))
        return base if path == "~" else os.path.join(base, path[2:])
    return path


def _resolve_git_config(root):
    """Path to this repo's git config file (handles both normal .git dir and git worktree .git file)."""
    dotgit = os.path.join(root, ".git")
    if os.path.isdir(dotgit):
        cfg = os.path.join(dotgit, "config")
        return cfg if os.path.isfile(cfg) else None
    if os.path.isfile(dotgit):
        txt = _read(dotgit).strip()
        m = re.match(r"gitdir:\s*(.+)", txt)
        if m:
            gdir = m.group(1).strip()
            if not os.path.isabs(gdir):
                gdir = os.path.normpath(os.path.join(root, gdir))
            cdir = os.path.join(gdir, "commondir")
            if os.path.isfile(cdir):
                rel = _read(cdir).strip()
                base = rel if os.path.isabs(rel) else os.path.normpath(os.path.join(gdir, rel))
                cfg = os.path.join(base, "config")
                if os.path.isfile(cfg):
                    return cfg
            cfg = os.path.join(gdir, "config")
            return cfg if os.path.isfile(cfg) else None
    return None


def _parse_git_remotes(root, home_dir=None):
    """(remotes: [{name, url, host, repo}], user_account: str|None) read directly from git config."""
    remotes, user_name, user_email = [], None, None
    cfg_path = _resolve_git_config(root)
    if cfg_path:
        sec, cur = None, None
        for raw in _read(cfg_path).splitlines():
            ln = raw.strip()
            if not ln or ln.startswith(("#", ";")):
                continue
            m = re.match(r'^\[(\w+)(?:\s+"([^"]+)")?\]$', ln)
            if m:
                sec, cur = m.group(1).lower(), m.group(2)
                continue
            if "=" in ln:
                k, v = [x.strip() for x in ln.split("=", 1)]
                kl = k.lower()
                if sec == "remote" and cur and kl == "url":
                    remotes.append({"name": cur, "url": v})
                elif sec == "user" and kl == "name":
                    user_name = v
                elif sec == "user" and kl == "email":
                    user_email = v
    if not user_email:
        gcfg = os.path.join(os.path.abspath(home_dir or os.path.expanduser("~")), ".gitconfig")
        if os.path.isfile(gcfg):
            sec = None
            for raw in _read(gcfg).splitlines():
                ln = raw.strip()
                m = re.match(r'^\[(\w+)', ln)
                if m:
                    sec = m.group(1).lower(); continue
                if sec == "user" and "=" in ln:
                    k, v = [x.strip() for x in ln.split("=", 1)]
                    if k.lower() == "email":
                        user_email = v
                    elif k.lower() == "name" and not user_name:
                        user_name = v
    account = user_email or user_name or None
    out = []
    for r in remotes:
        u = r["url"]
        host, repo, web_url = None, None, None
        # Strip embedded userinfo if any so credentials never leak into the map
        u_clean = re.sub(r"^([a-z][a-z0-9+.-]*://)[^/\s@]+@", r"\1", u)
        m_https = re.match(r"^https?://([^/]+)/(.+?)(?:\.git)?/?$", u_clean)
        m_ssh = re.match(r"^(?:ssh://)?(?:[^@]+@)?([^:/]+)[:/](.+?)(?:\.git)?/?$", u_clean)
        if m_https:
            host, repo = m_https.group(1), m_https.group(2)
            web_url = "https://%s/%s" % (host, repo)
        elif m_ssh and not u_clean.startswith(("/", ".", "file:")):
            host, repo = m_ssh.group(1), m_ssh.group(2)
            web_url = "https://%s/%s" % (host, repo)
        out.append({"name": r["name"], "url": u_clean, "host": host, "repo": repo, "web_url": web_url, "account": account})
    return out, account


def _discover_browser_profiles(home_dir=None):
    """Discover real browser profiles (metadata only; never reads cookies, logins, or passwords)."""
    home = os.path.abspath(home_dir or os.path.expanduser("~"))
    found = []
    chromium_roots = [
        ("Chrome", ".config/google-chrome"),
        ("Chromium", ".config/chromium"),
        ("Brave", ".config/BraveSoftware/Brave-Browser"),
        ("Edge", ".config/microsoft-edge"),
        ("Chrome", "Library/Application Support/Google/Chrome"),
        ("Brave", "Library/Application Support/BraveSoftware/Brave-Browser"),
    ]
    for bname, rel in chromium_roots:
        base = os.path.join(home, rel)
        if not os.path.isdir(base):
            continue
        ls_path = os.path.join(base, "Local State")
        profs = {}
        if os.path.isfile(ls_path):
            try:
                ic = (json.loads(_read(ls_path)).get("profile") or {}).get("info_cache") or {}
                for pdir, meta in sorted(ic.items()):
                    if isinstance(meta, dict) and os.path.isdir(os.path.join(base, pdir)):
                        profs[pdir] = {"display": meta.get("name") or pdir, "account": meta.get("user_name") or None}
            except (ValueError, AttributeError):
                pass
        if not profs:
            try:
                for ent in sorted(os.listdir(base)):
                    if (ent == "Default" or ent.startswith("Profile ")) and os.path.isfile(os.path.join(base, ent, "Preferences")):
                        profs[ent] = {"display": ent, "account": None}
            except OSError:
                pass
        for pdir, meta in profs.items():
            slug = re.sub(r"[^\w.-]+", "-", ("%s/%s" % (bname.lower(), pdir)).lower()).strip("-")
            found.append({
                "id": "browser:" + slug,
                "kind": "browser-profile",
                "name": "%s (%s)" % (bname, meta["display"]),
                "browser": bname,
                "profile": pdir,
                "profile_name": meta["display"],
                "account": meta["account"],
                "refs": {"profile": "%s / %s" % (bname, meta["display"]), "path": "~/%s/%s" % (rel, pdir),
                         **({"account": meta["account"]} if meta["account"] else {})},
                "check": {"probe": "Open %s (%s) and verify signed-in sessions for project services" % (bname, meta["display"]),
                          "confirmed": None},
            })
    ff_ini = os.path.join(home, ".mozilla", "firefox", "profiles.ini")
    if os.path.isfile(ff_ini):
        cur = {}
        for raw in _read(ff_ini).splitlines() + ["[EOF]"]:
            ln = raw.strip()
            if ln.startswith("["):
                if cur.get("Name") and cur.get("Path"):
                    pdir = cur["Path"]
                    slug = re.sub(r"[^\w.-]+", "-", ("firefox/" + cur["Name"]).lower()).strip("-")
                    found.append({
                        "id": "browser:" + slug,
                        "kind": "browser-profile",
                        "name": "Firefox (%s)" % cur["Name"],
                        "browser": "Firefox",
                        "profile": cur["Name"],
                        "profile_name": cur["Name"],
                        "account": None,
                        "refs": {"profile": "Firefox / %s" % cur["Name"], "path": "~/.mozilla/firefox/%s" % pdir},
                        "check": {"probe": "Open Firefox (%s) and verify signed-in sessions for project services" % cur["Name"],
                                  "confirmed": None},
                    })
                cur = {}
            elif "=" in ln:
                k, v = ln.split("=", 1)
                cur[k.strip()] = v.strip()
    return found


def _read_env_keys_only(path):
    """Parse ONLY variable names from an env file (never reads or retains values after `=`)."""
    keys = []
    if not os.path.isfile(path):
        return keys
    for line in _read(path).splitlines():
        m = _ENV_KEY_RE.match(line)
        if m:
            k = m.group(1)
            if k not in keys:
                keys.append(k)
    return keys


def _hf_check_cmd(repo_id, repo_type="dataset"):
    """Self-contained stdlib check for Hugging Face dataset/model reachability + auth (never prints the token)."""
    safe_id = re.sub(r"[^A-Za-z0-9._/-]", "", repo_id)
    ep = "datasets" if repo_type == "dataset" else "models"
    code = (
        "import os,sys,urllib.request;"
        "p=os.path.join(os.environ.get('HF_HOME') or os.path.expanduser('~/.cache/huggingface'),'token');"
        "t=(os.environ.get('HF_TOKEN') or (open(p).read().strip() if os.path.isfile(p) else ''));"
        "req=urllib.request.Request('https://huggingface.co/api/%s/%s',"
        "headers=({'Authorization':'Bearer '+t} if t else {}));"
        "\ntry:\n urllib.request.urlopen(req,timeout=6).read(1)\n"
        "except Exception as e:\n sys.stderr.write(str(e)+'\\n'); sys.exit(1)"
    ) % (ep, safe_id)
    return 'python3 -I -c "%s"' % code


def _http_check_cmd(url):
    safe_url = url.replace('"', "").replace("'", "")
    return (
        'python3 -I -c "import sys,urllib.request\n'
        'try:\n urllib.request.urlopen(\'%s\',timeout=2).read(1)\n'
        'except Exception as e:\n sys.stderr.write(str(e)+\'\\n\'); sys.exit(1)"'
    ) % safe_url


def scan_external(root, all_files=None, cfg=None, home_dir=None):
    """Discover everything outside the repo that belongs to this project's workflow (M9).

    Returns {"things": [...], "links": [...], "flags": [...], "files": {rel: sha}, "summary": str}.
    Every external thing carries direct references (URLs, project/repo/app ids, accounts/profiles, where secrets live —
    never the secret) and a check (reachable, logged in, still exists, or a browser probe with its last confirmed date).
    """
    root = os.path.abspath(root)
    home = os.path.abspath(home_dir or os.path.expanduser("~"))
    cfg = cfg or {}
    if all_files is None:
        all_files = list_all(root)
    all_set = set(all_files)
    proj_name = os.path.basename(root.rstrip(os.sep)) or "project"
    things, links, flags, seen = [], [], [], {}
    thing_ids = set()

    def add_thing(t):
        if t["id"] not in thing_ids:
            thing_ids.add(t["id"])
            things.append(t)

    def add_link(frm, to, kind, file=None, evidence=None, check_obj=None):
        c = check_obj
        if c is None and file and evidence:
            c = {"reader": "workflow", "file": file, "contains": evidence}
        elif c is None and file:
            c = {"exists": [file]}
        key = (frm, to, kind)
        if not any((l["from"], l["to"], l["kind"]) == key for l in links):
            links.append({"from": frm, "to": to, "kind": kind, "check": c or {"exists": ["."]}})

    def track(rel):
        fp = os.path.join(root, rel)
        if os.path.isfile(fp) and rel not in seen:
            seen[rel] = _file_sha(root, rel)

    # 1. Read key manifests and dotfiles (explicitly including dot-dirs skipped by list_all)
    pkg = {}
    pkg_deps = set()
    if "package.json" in all_set:
        track("package.json")
        try:
            pkg = json.loads(_read(os.path.join(root, "package.json")))
            pkg_deps = set((pkg.get("dependencies") or {}).keys()) | set((pkg.get("devDependencies") or {}).keys())
        except (ValueError, AttributeError):
            pkg = {}

    kit_cfg = {}
    kit_cfg_rel = ".kit/config.json"
    if os.path.isfile(os.path.join(root, kit_cfg_rel)):
        track(kit_cfg_rel)
        try:
            kit_cfg = json.loads(_read(os.path.join(root, kit_cfg_rel)))
        except ValueError:
            kit_cfg = {}

    # 2. Git remotes
    remotes, git_account = _parse_git_remotes(root, home_dir=home)
    github_repo = None
    for r in remotes:
        rid = "remote:" + r["name"]
        if r["host"] == "github.com" and r["repo"] and not github_repo:
            github_repo = r["repo"]
        refs = {"url": r["web_url"] or r["url"], "remote_url": r["url"]}
        if r["repo"]:
            refs["repo_id"] = r["repo"]
        if r["account"]:
            refs["account"] = r["account"]
        # Check: git ls-remote verifies remote exists, is reachable, and credentials work
        add_thing({
            "id": rid,
            "kind": "git-remote",
            "name": "Git remote %s (%s)" % (r["name"], r["repo"] or r["url"]),
            "host": r["host"],
            "refs": refs,
            "check": {"run": "GIT_TERMINAL_PROMPT=0 git -c core.askPass=true ls-remote --exit-code %s HEAD >/dev/null 2>&1" % r["name"]},
        })
        add_link("repo:" + proj_name, rid, "pushes-to",
                 check_obj={"run": "git remote get-url %s >/dev/null 2>&1" % r["name"]})

    # 3. CLIs and runners on this computer
    installed_agents = [c for c in AGENT_CLIS if shutil.which(c)]
    for c in installed_agents:
        add_thing({
            "id": "cli:" + c,
            "kind": "external-cli",
            "name": "%s CLI" % c,
            "refs": {"path": shutil.which(c)},
            "check": {"run": "command -v %s >/dev/null 2>&1" % c},
        })
    if installed_agents:
        add_thing({
            "id": "runner:computer",
            "kind": "runner",
            "name": "Computer runner (%s)" % ", ".join(installed_agents),
            "clis": installed_agents,
            "refs": {"clis": installed_agents},
            "check": {"run": " || ".join("command -v %s >/dev/null 2>&1" % c for c in installed_agents)},
        })
        for c in installed_agents:
            add_link("runner:computer", "cli:" + c, "uses-cli", check_obj={"run": "command -v %s >/dev/null 2>&1" % c})

    # Base CLIs (git if git repo, gh if github remote or installed, tailscale if installed)
    if remotes or os.path.exists(os.path.join(root, ".git")):
        if shutil.which("git"):
            add_thing({
                "id": "cli:git",
                "kind": "external-cli",
                "name": "git CLI",
                "refs": {"path": shutil.which("git"), **({"account": git_account} if git_account else {})},
                "check": {"run": "command -v git >/dev/null 2>&1"},
            })
    if shutil.which("gh"):
        add_thing({
            "id": "cli:gh",
            "kind": "external-cli",
            "name": "GitHub CLI (gh)",
            "refs": {"path": shutil.which("gh"), "url": "https://github.com"},
            "check": {"run": "gh auth status >/dev/null 2>&1"},
        })
    if shutil.which("tailscale") and (kit_cfg or os.path.isfile(os.path.join(root, ".kit", "config.json"))):
        add_thing({
            "id": "cli:tailscale",
            "kind": "external-cli",
            "name": "Tailscale",
            "refs": {"path": shutil.which("tailscale")},
            "check": {"run": "tailscale status >/dev/null 2>&1"},
        })

    # Project-relevant CLIs (only when the project actually uses that ecosystem)
    has_py = any(f.endswith(".py") for f in all_files)
    for cli_name, triggers in PROJECT_CLIS:
        if not shutil.which(cli_name):
            continue
        relevant = any((t == ".py" and has_py) or t in all_set or os.path.isfile(os.path.join(root, t)) for t in triggers)
        if not relevant:
            continue
        chk = {"run": "command -v %s >/dev/null 2>&1" % cli_name}
        if cli_name == "vercel":
            chk = {"run": "vercel whoami >/dev/null 2>&1"}
        add_thing({
            "id": "cli:" + cli_name,
            "kind": "external-cli",
            "name": "%s CLI" % cli_name,
            "refs": {"path": shutil.which(cli_name)},
            "check": chk,
        })

    # 4. Browser profiles on this computer (metadata only; browser probes)
    for bp in _discover_browser_profiles(home_dir=home):
        add_thing(bp)

    # 5. Deploy configs
    if "vercel.json" in all_set:
        track("vercel.json")
        vtxt = _read(os.path.join(root, "vercel.json"))
        try:
            vj = json.loads(vtxt)
        except ValueError:
            vj = {}
        vp = {}
        vp_rel = ".vercel/project.json"
        if os.path.isfile(os.path.join(root, vp_rel)):
            try:
                vp = json.loads(_read(os.path.join(root, vp_rel)))
            except ValueError:
                vp = {}
        refs = {"url": "https://vercel.com", "secret_locations": ["Vercel project environment variables"]}
        if vp.get("projectId"):
            refs["project_id"] = vp["projectId"]
        if vp.get("orgId"):
            refs["org_id"] = vp["orgId"]
        if vj.get("framework"):
            refs["framework"] = vj["framework"]
        crons = [c.get("path") for c in (vj.get("crons") or []) if isinstance(c, dict) and c.get("path")]
        if crons:
            refs["crons"] = crons
        v_check = ({"run": "vercel whoami >/dev/null 2>&1"} if shutil.which("vercel") else
                   {"probe": "Open Vercel dashboard and confirm deployment & environment variables are active", "confirmed": None})
        add_thing({"id": "service:vercel", "kind": "external-service", "name": "Vercel (%s)" % proj_name,
                   "service": "vercel", "refs": refs, "check": v_check})
        ev = "framework" if "framework" in vtxt else "{"
        add_link("file:vercel.json", "service:vercel", "deploys-to", file="vercel.json", evidence=ev)
        if crons:
            add_thing({
                "id": "runner:scheduled",
                "kind": "runner",
                "name": "Scheduled runner (Vercel crons: %s)" % ", ".join(crons[:3]),
                "refs": {"crons": crons, "service": "service:vercel"},
                "check": {"reader": "workflow", "file": "vercel.json", "contains": crons[0]},
            })
            add_link("runner:scheduled", "service:vercel", "runs-on", file="vercel.json", evidence=crons[0])
            for cpath in crons:
                cfile = "app" + cpath + "/route.ts"
                for cand in (cfile, "src/" + cfile, "app" + cpath + "/route.js"):
                    if cand in all_set:
                        add_link("file:" + cand, "service:vercel", "scheduled-by", file="vercel.json", evidence=cpath)

    for dep_file, svc_id, svc_name, svc_url, id_re in (
        ("netlify.toml", "service:netlify", "Netlify", "https://app.netlify.com", None),
        ("fly.toml", "service:fly", "Fly.io", "https://fly.io/dashboard", r'^\s*app\s*=\s*["\']([^"\']+)["\']'),
        ("wrangler.toml", "service:cloudflare", "Cloudflare Workers", "https://dash.cloudflare.com", r'^\s*(?:name|account_id)\s*=\s*["\']([^"\']+)["\']'),
        ("render.yaml", "service:render", "Render", "https://dashboard.render.com", None),
        ("railway.json", "service:railway", "Railway", "https://railway.app/dashboard", None),
        ("railway.toml", "service:railway", "Railway", "https://railway.app/dashboard", None),
        (".firebaserc", "service:firebase", "Firebase", "https://console.firebase.google.com", r'"default"\s*:\s*"([^"]+)"'),
        ("firebase.json", "service:firebase", "Firebase", "https://console.firebase.google.com", None),
    ):
        if dep_file in all_set or os.path.isfile(os.path.join(root, dep_file)):
            track(dep_file)
            txt = _read(os.path.join(root, dep_file))
            refs = {"url": svc_url}
            if id_re:
                m = re.search(id_re, txt, re.M)
                if m:
                    refs["project_id"] = m.group(1)
            add_thing({"id": svc_id, "kind": "external-service", "name": svc_name, "service": svc_id.split(":", 1)[1],
                       "refs": refs, "check": {"probe": "Open %s and confirm project deployment is live" % svc_url, "confirmed": None}})
            add_link("file:" + dep_file, svc_id, "deploys-to", file=dep_file, evidence=txt.splitlines()[0].strip()[:40] if txt.strip() else None)

    # 6. GitHub Actions workflows
    gh_wf_dir = os.path.join(root, ".github", "workflows")
    if os.path.isdir(gh_wf_dir):
        wfs = sorted(f for f in os.listdir(gh_wf_dir) if f.endswith((".yml", ".yaml")))
        if wfs:
            gh_secrets, wf_rels = [], []
            for wf in wfs:
                rel = ".github/workflows/" + wf
                track(rel)
                wf_rels.append(rel)
                wtxt = _read(os.path.join(root, rel))
                for sm in re.findall(r"\$\{\{\s*secrets\.([A-Z0-9_]+)\s*\}\}", wtxt):
                    if sm not in gh_secrets:
                        gh_secrets.append(sm)
            gh_url = ("https://github.com/%s/actions" % github_repo) if github_repo else "https://github.com"
            refs = {"url": gh_url, "workflows": wf_rels}
            if github_repo:
                refs["repo_id"] = github_repo
            if gh_secrets:
                refs["secret_locations"] = [{"name": s, "where": "GitHub Actions repository secrets"} for s in gh_secrets]
            if shutil.which("gh"):
                gh_chk = {"run": "gh auth status >/dev/null 2>&1"}
            elif remotes:
                gh_chk = {"run": "GIT_TERMINAL_PROMPT=0 git -c core.askPass=true ls-remote --exit-code %s HEAD >/dev/null 2>&1" % remotes[0]["name"]}
            else:
                gh_chk = {"probe": "Open %s and confirm CI workflows run cleanly" % gh_url, "confirmed": None}
            add_thing({"id": "service:github-actions", "kind": "external-service", "name": "GitHub Actions",
                       "service": "github-actions", "refs": refs, "check": gh_chk})
            for rel in wf_rels:
                add_link("file:" + rel, "service:github-actions", "runs-on", file=rel, evidence="jobs:")

    # 7. Kit / Board / Artifact / MCP configs
    if kit_cfg:
        b_url = kit_cfg.get("board_url")
        if isinstance(b_url, str) and b_url.startswith(("http://", "https://")):
            b_clean = _sanitize_url(b_url)
            add_thing({
                "id": "service:board-server",
                "kind": "external-service",
                "name": "Local Board Server (%s)" % b_clean,
                "service": "board-server",
                "refs": {"url": b_clean},
                "check": {"run": _http_check_cmd(b_clean)},
            })
            add_link("file:" + kit_cfg_rel, "service:board-server", "connects-to", file=kit_cfg_rel, evidence=b_clean)
        kit_sub = kit_cfg.get("kit") or {}
        art = kit_sub.get("artifact") or {}
        aurl = (art.get("url") if isinstance(art, dict) else None) or kit_sub.get("artifact_url") or kit_cfg.get("artifact_url")
        if isinstance(aurl, str) and aurl.startswith(("http://", "https://")):
            a_clean = _sanitize_url(aurl)
            aid = a_clean.rstrip("/").split("/")[-1]
            refs = {"url": a_clean, "artifact_id": aid}
            if isinstance(art, dict) and art.get("prefix"):
                refs["prefix"] = art["prefix"]
            add_thing({
                "id": "service:claude-artifact",
                "kind": "external-service",
                "name": "Claude Artifact board (%s)" % aid,
                "service": "claude-artifact",
                "refs": refs,
                "check": {"probe": "Open %s in browser and confirm board artifact loads" % a_clean, "confirmed": None},
            })
            add_link("file:" + kit_cfg_rel, "service:claude-artifact", "connects-to", file=kit_cfg_rel, evidence=aid)
            add_thing({
                "id": "runner:cloud",
                "kind": "runner",
                "name": "Cloud runner (Claude Artifact / web)",
                "refs": {"url": a_clean, "artifact_id": aid},
                "check": {"probe": "Open Claude web / Artifact (%s) and verify cloud session access" % a_clean, "confirmed": None},
            })
            add_link("runner:cloud", "service:claude-artifact", "uses-service", file=kit_cfg_rel, evidence=aid)
        for mr in ((kit_cfg.get("kit") or {}).get("mcp_readers") or []):
            if isinstance(mr, str) and mr:
                add_thing({
                    "id": "service:mcp-reader/" + mr,
                    "kind": "external-service",
                    "name": "MCP Link Reader (%s)" % mr,
                    "service": mr,
                    "refs": {"connector": mr},
                    "check": {"probe": "Confirm %s MCP connector is signed in and can read links" % mr, "confirmed": None},
                })
                add_link("file:" + kit_cfg_rel, "service:mcp-reader/" + mr, "uses-service", file=kit_cfg_rel, evidence=mr)

    for mcp_rel in (".agents/mcp_config.json", ".mcp.json"):
        mcp_fp = os.path.join(root, mcp_rel)
        if os.path.isfile(mcp_fp):
            track(mcp_rel)
            try:
                ms = (json.loads(_read(mcp_fp)).get("mcpServers") or {})
            except (ValueError, AttributeError):
                ms = {}
            for sname, scfg in sorted(ms.items()):
                if not isinstance(scfg, dict):
                    continue
                sid = "service:mcp/" + re.sub(r"[^\w.-]+", "-", sname.lower()).strip("-")
                refs = {"server": sname}
                cmd = scfg.get("command")
                surl = _sanitize_url(scfg.get("url")) if isinstance(scfg.get("url"), str) else None
                if cmd:
                    refs["command"] = cmd
                if surl:
                    refs["url"] = surl
                env_keys = sorted((scfg.get("env") or {}).keys()) if isinstance(scfg.get("env"), dict) else []
                if env_keys:
                    refs["secret_locations"] = [{"name": k, "where": "%s env config" % mcp_rel} for k in env_keys]
                chk = ({"run": "command -v %s >/dev/null 2>&1" % cmd} if cmd else
                       {"probe": "Confirm MCP server %s (%s) is reachable" % (sname, surl or "configured"), "confirmed": None})
                add_thing({"id": sid, "kind": "external-service", "name": "MCP server (%s)" % sname,
                           "service": "mcp", "refs": refs, "check": chk})
                add_link("file:" + mcp_rel, sid, "configures", file=mcp_rel, evidence=sname)

    # 8. Databases, cloud services, and data sources referenced in code & config
    # Collect code/script/config files to scan (skip tests, fixtures, patches, big files)
    scan_files = [
        f for f in all_files
        if not _is_test(f)
        and "/fixtures/" not in ("/" + f)
        and not f.endswith((".patch", ".lock", ".min.js", ".svg", ".png", ".jpg"))
        and (f.endswith(CODE_EXT + (".mts", ".mjs", ".cts", ".cjs", ".toml", ".yaml", ".yml", ".kts", ".gradle", ".prisma"))
             or f in ("docs/DATA.md", "DATA.md", "CLAUDE.md"))
        and os.path.getsize(os.path.join(root, f)) < 150_000
    ]

    # Env secret names (KEYS ONLY — never values!)
    env_example_keys = _read_env_keys_only(os.path.join(root, ".env.example"))
    if env_example_keys:
        track(".env.example")
    env_local_keys = _read_env_keys_only(os.path.join(root, ".env.local"))
    env_dot_keys = _read_env_keys_only(os.path.join(root, ".env"))
    code_env_refs = {}   # var_name -> [files]

    drizzle_cfg = next((f for f in ("drizzle.config.ts", "drizzle.config.js", "drizzle.config.mjs") if f in all_set), None)
    prisma_cfg = "prisma/schema.prisma" if "prisma/schema.prisma" in all_set else None
    neon_files, pg_files, hf_repos, modal_apps, spotify_files = [], [], {}, {}, []
    sdk_hits = {}   # svc_id -> [(file, evidence)]

    SDK_PATTERNS = (
        ("service:supabase", "Supabase", "https://supabase.com/dashboard", "@supabase/supabase-js", r"@supabase/supabase-js|SUPABASE_URL"),
        ("service:stripe", "Stripe", "https://dashboard.stripe.com", "stripe", r"from\s+['\"]stripe['\"]|STRIPE_SECRET_KEY"),
        ("service:openai", "OpenAI API", "https://platform.openai.com", "openai", r"OPENAI_API_KEY|from\s+['\"]openai['\"]"),
        ("service:anthropic", "Anthropic API", "https://console.anthropic.com", "@anthropic-ai/sdk", r"ANTHROPIC_API_KEY|@anthropic-ai/sdk"),
        ("service:sentry", "Sentry", "https://sentry.io", "@sentry/", r"SENTRY_DSN|@sentry/"),
        ("service:upstash", "Upstash Redis", "https://console.upstash.com", "@upstash/redis", r"UPSTASH_REDIS|@upstash/redis"),
        ("service:resend", "Resend Email", "https://resend.com", "resend", r"RESEND_API_KEY|from\s+['\"]resend['\"]"),
    )

    for f in scan_files:
        txt = _read(os.path.join(root, f))
        # Env vars referenced in code
        for m in re.finditer(r"(?:process\.env\.|os\.environ\.get\(\s*['\"]|os\.environ\[\s*['\"])([A-Z][A-Z0-9_]{2,})", txt):
            vn = m.group(1)
            if vn not in _IGNORE_ENV_KEYS and _SECRET_KEY_HINT.search(vn):
                code_env_refs.setdefault(vn, [])
                if f not in code_env_refs[vn]:
                    code_env_refs[vn].append(f)
        # Neon / Postgres
        if "@neondatabase/serverless" in txt or "drizzle-orm/neon" in txt:
            neon_files.append((f, "@neondatabase/serverless" if "@neondatabase/serverless" in txt else "drizzle-orm/neon"))
        if ("drizzle-orm/node-postgres" in txt or "pgTable(" in txt or "DATABASE_URL" in txt) and not f.endswith(".md"):
            pg_files.append((f, "DATABASE_URL" if "DATABASE_URL" in txt else "pgTable" if "pgTable(" in txt else "drizzle-orm"))
        # Hugging Face dataset/model repos: hf_repos[repo_id] = {"type": "dataset"|"model", "refs": [(file, ev)]}
        if "huggingface" in txt.lower() or "hfdata" in f.lower():
            _NON_HF_EXT = (".py", ".sh", ".md", ".json", ".jsonl", ".tsv", ".csv", ".txt", ".kt", ".kts", ".ts", ".js",
                           ".wav", ".mp3", ".flac", ".pt", ".onnx", ".zip", ".tar", ".gz", ".png", ".svg", ".toml", ".yml", ".yaml")
            for m in re.finditer(r'(?:REPO|STORE)\s*=\s*["\']([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)["\']', txt):
                cand = m.group(1)
                if not cand.lower().endswith(_NON_HF_EXT):
                    entry = hf_repos.setdefault(cand, {"type": "dataset", "refs": []})
                    entry["refs"].append((f, cand))
            for m in re.finditer(r'huggingface\.co/(datasets/)?([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)', txt):
                rtype = "dataset" if m.group(1) else "model"
                cand = m.group(2).rstrip(".,;:")
                if not cand.lower().endswith(_NON_HF_EXT) and not cand.startswith(("api/", "docs/", "spaces/")):
                    entry = hf_repos.setdefault(cand, {"type": rtype, "refs": []})
                    entry["refs"].append((f, cand))
            if f in ("docs/DATA.md", "DATA.md"):
                for ln in txt.splitlines():
                    low_ln = ln.lower()
                    if "hugging face" not in low_ln and "huggingface" not in low_ln:
                        continue
                    for m in re.finditer(r'`([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)`', ln):
                        cand = m.group(1)
                        if cand.lower().endswith(_NON_HF_EXT) or cand.startswith(("data-cache/", "datasets/", "stems/", "features/", "checkpoints/", "models/", "scripts/", "docs/", "pipeline/", "core/", "app/")):
                            continue
                        rtype = "dataset" if "dataset" in low_ln else "model"
                        entry = hf_repos.setdefault(cand, {"type": rtype, "refs": []})
                        entry["refs"].append((f, cand))
        # Modal cloud apps
        if "import modal" in txt or "modal.App(" in txt:
            for m in re.finditer(r'modal\.App\(\s*["\']([^"\']+)["\']', txt):
                modal_apps.setdefault(m.group(1), []).append((f, m.group(1)))
        # Spotify API
        if "api.spotify.com" in txt or "spotify.json" in txt:
            ev = "api.spotify.com" if "api.spotify.com" in txt else "spotify.json"
            spotify_files.append((f, ev))
        # General SDK services
        if not f.endswith(".md"):
            for sid, _sn, _su, _dep, pat in SDK_PATTERNS:
                m = re.search(pat, txt)
                if m:
                    sdk_hits.setdefault(sid, []).append((f, m.group(0)))

    # Database / Neon datasource
    uses_neon = "@neondatabase/serverless" in pkg_deps or bool(neon_files)
    uses_pg = uses_neon or bool(drizzle_cfg) or bool(prisma_cfg) or ("pg" in pkg_deps)
    if uses_pg:
        db_id = "datasource:neon-postgres" if uses_neon else "datasource:postgres"
        db_name = "Neon Postgres" if uses_neon else "Postgres database"
        where_db = []
        if "vercel.json" in all_set:
            where_db.append("Vercel env")
        if "DATABASE_URL" in env_local_keys:
            where_db.append(".env.local (gitignored)")
        elif "DATABASE_URL" in env_dot_keys:
            where_db.append(".env (gitignored)")
        elif "DATABASE_URL" in env_example_keys:
            where_db.append(".env.local (gitignored; template .env.example)")
        db_refs = {
            "url": "https://console.neon.tech" if uses_neon else "postgresql://(configured via DATABASE_URL)",
            "dialect": "postgresql",
            "secret_locations": [{"name": "DATABASE_URL", "where": " / ".join(where_db) or "environment variable DATABASE_URL"}],
        }
        if drizzle_cfg:
            track(drizzle_cfg)
            db_refs["config"] = drizzle_cfg
        if "DATABASE_URL" in env_local_keys or "DATABASE_URL" in env_dot_keys or os.environ.get("DATABASE_URL"):
            db_chk = {"run": 'python3 -I -c "import os,re; '
                             'ok=bool(os.environ.get(\'DATABASE_URL\')) or any('
                             're.search(r\'^DATABASE_URL=.+\', open(f).read(), re.M) '
                             'for f in (\'.env.local\',\'.env\') if os.path.isfile(f)); '
                             'raise SystemExit(0 if ok else 1)"'}
        elif uses_neon and shutil.which("neonctl"):
            db_chk = {"run": "neonctl me >/dev/null 2>&1"}
        else:
            db_chk = {"probe": "Open %s and confirm DATABASE_URL database is reachable" % (
                "Neon console / Vercel env" if uses_neon else "database provider dashboard"), "confirmed": None}
        add_thing({"id": db_id, "kind": "external-datasource", "name": db_name,
                   "service": "neon" if uses_neon else "postgres", "refs": db_refs, "check": db_chk})
        if drizzle_cfg:
            add_link("file:" + drizzle_cfg, db_id, "configures", file=drizzle_cfg, evidence="DATABASE_URL")
        if prisma_cfg:
            track(prisma_cfg)
            add_link("file:" + prisma_cfg, db_id, "configures", file=prisma_cfg, evidence="datasource")
        if uses_neon and "package.json" in all_set and "@neondatabase/serverless" in pkg_deps:
            add_link("file:package.json", db_id, "depends-on", file="package.json", evidence="@neondatabase/serverless")
        for f, ev in neon_files[:6]:
            add_link("file:" + f, db_id, "uses-datasource", file=f, evidence=ev)
        for f, ev in pg_files[:6]:
            if f != drizzle_cfg:
                add_link("file:" + f, db_id, "uses-datasource", file=f, evidence=ev)

    # Hugging Face datasets and models
    hf_token_file = os.path.join(home, ".cache", "huggingface", "token")
    for repo_id, meta in sorted(hf_repos.items()):
        rtype = meta["type"]
        refs_list = meta["refs"]
        ds_id = "datasource:huggingface/" + repo_id
        owner_acct = repo_id.split("/", 1)[0]
        ds_refs = {
            "url": ("https://huggingface.co/datasets/" if rtype == "dataset" else "https://huggingface.co/") + repo_id,
            "repo_id": repo_id,
            "repo_type": rtype,
            "account": owner_acct,
            "secret_locations": [{"name": "HF_TOKEN", "where": "HF_TOKEN env or ~/.cache/huggingface/token (cloud proxy injects in cloud)"}],
        }
        has_hf_auth = bool(os.environ.get("HF_TOKEN")) or os.path.isfile(hf_token_file)
        ds_chk = ({"run": _hf_check_cmd(repo_id, repo_type=rtype)} if (has_hf_auth or rtype == "model") else
                  {"probe": "Log in to Hugging Face (HF_TOKEN or ~/.cache/huggingface/token) and verify %s %s" % (rtype, repo_id), "confirmed": None})
        add_thing({"id": ds_id, "kind": "external-datasource", "name": "Hugging Face %s (%s)" % (rtype, repo_id),
                   "service": "huggingface", "refs": ds_refs, "check": ds_chk})
        for f, ev in refs_list[:8]:
            track(f)
            add_link("file:" + f, ds_id, "uses-datasource", file=f, evidence=ev)

    # Modal cloud apps
    modal_cfg = os.path.join(home, ".modal.toml")
    for app_name, refs_list in sorted(modal_apps.items()):
        mid = "service:modal/" + app_name
        m_refs = {
            "url": "https://modal.com/apps",
            "app_id": app_name,
            "secret_locations": [{"name": "Modal token", "where": "~/.modal.toml or MODAL_TOKEN_ID / MODAL_TOKEN_SECRET"}],
        }
        if shutil.which("modal"):
            m_chk = {"run": "modal profile current >/dev/null 2>&1"}
        elif os.path.isfile(modal_cfg):
            m_chk = {"exists": ["~/.modal.toml"]}
        else:
            m_chk = {"probe": "Open https://modal.com/apps and confirm app %s is deployed" % app_name, "confirmed": None}
        add_thing({"id": mid, "kind": "external-service", "name": "Modal cloud app (%s)" % app_name,
                   "service": "modal", "refs": m_refs, "check": m_chk})
        for f, ev in refs_list[:6]:
            track(f)
            add_link("file:" + f, mid, "deploys-to", file=f, evidence=ev)

    # Spotify API
    if spotify_files:
        sp_tok_rel = None
        for f, _ in spotify_files:
            m = re.search(r"(~/\.config/[^\s\"')]+spotify[^\s\"')]*\.json)", _read(os.path.join(root, f)))
            if m:
                sp_tok_rel = m.group(1); break
        sp_tok_rel = sp_tok_rel or "~/.config/harmonize/spotify.json"
        sp_refs = {
            "url": "https://developer.spotify.com/dashboard",
            "secret_locations": [{"name": "Spotify OAuth token", "where": sp_tok_rel}],
        }
        sp_chk = ({"exists": [sp_tok_rel]} if os.path.isfile(_expand_home(sp_tok_rel, home)) else
                  {"probe": "Log in to Spotify developer app and verify token at %s" % sp_tok_rel, "confirmed": None})
        add_thing({"id": "service:spotify", "kind": "external-service", "name": "Spotify Web API",
                   "service": "spotify", "refs": sp_refs, "check": sp_chk})
        for f, ev in spotify_files[:6]:
            track(f)
            add_link("file:" + f, "service:spotify", "uses-service", file=f, evidence=ev)

    # General SDK services
    for sid, sname, surl, dep, _pat in SDK_PATTERNS:
        hits = sdk_hits.get(sid) or []
        if not hits and dep not in pkg_deps:
            continue
        add_thing({
            "id": sid,
            "kind": "external-service",
            "name": sname,
            "service": sid.split(":", 1)[1],
            "refs": {"url": surl},
            "check": {"probe": "Open %s and confirm %s credentials and project are active" % (surl, sname), "confirmed": None},
        })
        if dep in pkg_deps and "package.json" in all_set:
            add_link("file:package.json", sid, "depends-on", file="package.json", evidence=dep)
        for f, ev in hits[:6]:
            add_link("file:" + f, sid, "uses-service", file=f, evidence=ev)

    # Secret store summary (ONLY names and locations, NEVER values!)
    all_secret_names = sorted(set(env_example_keys) | set(env_local_keys) | set(env_dot_keys) | set(code_env_refs.keys()))
    if all_secret_names:
        locs = []
        for k in all_secret_names:
            places = []
            if k in env_local_keys:
                places.append(".env.local (gitignored)")
            if k in env_dot_keys:
                places.append(".env (gitignored)")
            if "vercel.json" in all_set:
                places.append("Vercel env")
            if k in env_example_keys and not places:
                places.append("env (template: .env.example)")
            if not places:
                places.append("environment variable")
            locs.append({"name": k, "where": " / ".join(places)})
        chk_sec = ({"exists": [".env.example"]} if ".env.example" in all_set else
                   {"exists": [".env.local"]} if env_local_keys else
                   {"exists": [".env"]} if env_dot_keys else
                   {"probe": "Confirm required environment secrets (%s) are set in deploy environment" % ", ".join(all_secret_names[:4]), "confirmed": None})
        add_thing({
            "id": "secrets:env",
            "kind": "secret-store",
            "name": "Environment secrets (%d keys, locations only)" % len(all_secret_names),
            "refs": {"secret_locations": locs},
            "check": chk_sec,
        })
        if ".env.example" in all_set and env_example_keys:
            add_link("file:.env.example", "secrets:env", "declares-secrets", file=".env.example", evidence=env_example_keys[0])
        for k, fs in sorted(code_env_refs.items()):
            for f in fs[:2]:
                add_link("file:" + f, "secrets:env", "reads-secret", file=f, evidence=k)

    # Apply the confirmed probe dates parts recorded (kit.py carte confirm, in workflow.md's added sources: P3.3c)
    from kitcore import carte_entries
    added = carte_entries.load(root)
    added_by_id = {t["id"]: t for t in added.get("things", []) if t.get("id")}
    for t in things:
        ov = added_by_id.get(t["id"])
        if ov and isinstance(ov.get("check"), dict) and ov["check"].get("confirmed"):
            if isinstance(t.get("check"), dict) and t["check"].get("probe"):
                t["check"]["confirmed"] = ov["check"]["confirmed"]

    counts = {k: sum(1 for t in things if t["kind"] == k) for k in EXTERNAL_KINDS}
    parts = [("%d %s" % (v, k.replace("external-", ""))) for k, v in counts.items() if v]
    summary = "workflow: %d external things (%s), %d links" % (len(things), ", ".join(parts) or "none", len(links))
    res = {"things": things, "links": links, "flags": flags, "files": seen, "summary": summary}
    if cfg.get("sources", True):   # P5.1b: where the project lives, each with its route and its gaps (kitcore/sources.py)
        from kitcore import sources as _sources
        _sources.attach(root, res, connectors=_sources.connectors_from(cfg.get("connectors")), clis=cfg.get("clis"))
    return res

