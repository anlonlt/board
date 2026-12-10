#!/usr/bin/env python3
"""Pull requests on GitHub without `gh`: open, edit, find, show, merge (N5: work done by hand again is a script).

On 2026-12-09 one session built a PR's JSON and sent it with curl by hand seven times, for want of `gh` on the
computer. This is that, once:

    python3 -I scripts/gh_pr.py open  --head BRANCH [--base main] --title T (--body TEXT | --body-file F)
    python3 -I scripts/gh_pr.py edit  N [--title T] [--body TEXT | --body-file F] [--base B]
    python3 -I scripts/gh_pr.py find  --head BRANCH [--state open|closed|all]
    python3 -I scripts/gh_pr.py list  [--state open|closed|all]               # the cleanup's open PRs (H1)
    python3 -I scripts/gh_pr.py show  N
    python3 -I scripts/gh_pr.py merge N [--method merge|squash|rebase] [--sha HEAD_SHA] [--title T]
    python3 -I scripts/gh_pr.py comment N (--body TEXT | --body-file F)      # e.g. a verifier's verdict (rule 6)

The repository is origin's (`git remote get-url origin`, a github.com URL), or `--repo owner/name`. The token is
`$GITHUB_TOKEN` / `$GH_TOKEN`, else git's own credential helper (`git credential fill` for github.com), the one `git
push` uses; it is sent in a header and never printed. A merge is pinned to the PR's head as read just before (or
`--sha`): a commit pushed in between is never merged unseen. Each command prints one JSON line: number, url, state,
title, head, base, mergeable state; a refusal is said with GitHub's message, exit 1.
"""
import argparse
import json
import os
import re
import subprocess  # noqa: F401  (common.git raises its errors)
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "kit"))
from kitcore import common  # noqa: E402  B1: every git call goes through common.git

API = "https://api.github.com"


def repo_of(remote_url):
    """owner/name from a github.com remote URL (https or ssh), else ''."""
    m = re.search(r"github\.com[:/]([^/\s]+)/([^/\s]+?)(?:\.git)?/?$", str(remote_url or "").strip())
    return "%s/%s" % (m.group(1), m.group(2)) if m else ""


def origin_repo(cwd=None):
    r = common.git("remote", "get-url", "origin", cwd=cwd or os.getcwd(), timeout=20)
    return repo_of(r.stdout) if r.returncode == 0 else ""


def token():
    """$GITHUB_TOKEN, $GH_TOKEN, else git's credential helper for github.com ('' when none)."""
    t = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if t:
        return t
    try:
        r = common.git("credential", "fill", cwd=os.getcwd(), timeout=20, input="protocol=https\nhost=github.com\n\n",
                       env=dict(os.environ, GIT_TERMINAL_PROMPT="0"))
    except (OSError, subprocess.SubprocessError):
        return ""
    return next((ln.split("=", 1)[1] for ln in r.stdout.splitlines() if ln.startswith("password=")), "")


def call(method, path, body=None, tok=None):
    """(status, json) of one API call; an HTTP error returns its status and GitHub's JSON."""
    req = urllib.request.Request(API + path, method=method,
                                 data=json.dumps(body).encode() if body is not None else None)
    req.add_header("Accept", "application/vnd.github+json")
    if body is not None:
        req.add_header("Content-Type", "application/json")
    if tok:
        req.add_header("Authorization", "Bearer " + tok)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {"message": str(e)}


def brief(pr):
    return {"number": pr.get("number"), "url": pr.get("html_url"), "state": pr.get("state"), "merged": pr.get("merged"),
            "title": pr.get("title"), "head": (pr.get("head") or {}).get("ref"),
            "head_sha": (pr.get("head") or {}).get("sha"), "base": (pr.get("base") or {}).get("ref"),
            "mergeable_state": pr.get("mergeable_state")}


def _body(a):
    if getattr(a, "body_file", None):
        with open(a.body_file, encoding="utf-8") as fh:
            return fh.read()
    return getattr(a, "body", None)


def run(a, tok, repo):
    base = "/repos/%s/pulls" % repo
    if a.cmd == "open":
        st, d = call("POST", base, {"title": a.title, "head": a.head, "base": a.base, "body": _body(a) or ""}, tok)
        return (0, brief(d)) if st == 201 else (1, d)
    if a.cmd == "edit":
        patch = {k: v for k, v in (("title", a.title), ("body", _body(a)), ("base", a.base)) if v is not None}
        if not patch:
            return 1, {"message": "edit: nothing to change (--title, --body/--body-file or --base)"}
        st, d = call("PATCH", "%s/%d" % (base, a.number), patch, tok)
        return (0, brief(d)) if st == 200 else (1, d)
    if a.cmd == "find":
        owner = repo.split("/")[0]
        st, d = call("GET", "%s?state=%s&head=%s:%s" % (base, a.state, owner, a.head), None, tok)
        return (0, [brief(p) for p in d]) if st == 200 else (1, d)
    if a.cmd == "list":
        st, d = call("GET", "%s?state=%s&per_page=100" % (base, a.state), None, tok)
        return (0, [brief(p) for p in d]) if st == 200 else (1, d)
    if a.cmd == "show":
        st, d = call("GET", "%s/%d" % (base, a.number), None, tok)
        return (0, brief(d)) if st == 200 else (1, d)
    if a.cmd == "comment":
        text = _body(a)
        if not text:
            return 1, {"message": "comment: --body or --body-file"}
        st, d = call("POST", "/repos/%s/issues/%d/comments" % (repo, a.number), {"body": text}, tok)
        return (0, {"number": a.number, "comment": d.get("html_url")}) if st == 201 else (1, d)
    if a.cmd == "merge":
        sha = a.sha
        if sha and not re.fullmatch(r"[0-9a-f]{40}", sha):      # GitHub wants all 40 characters: resolve a short one here
            r = common.git("rev-parse", "--verify", "-q", sha + "^{commit}", cwd=os.getcwd(), timeout=20)
            if r.returncode != 0 or not re.fullmatch(r"[0-9a-f]{40}", r.stdout.strip()):
                return 1, {"message": "merge: %s is not a commit here (fetch first, or give all 40 characters)" % sha}
            sha = r.stdout.strip()
        if not sha:
            st, d = call("GET", "%s/%d" % (base, a.number), None, tok)
            if st != 200:
                return 1, d
            sha = (d.get("head") or {}).get("sha")
        body = {"merge_method": a.method, "sha": sha}
        if a.title:
            body["commit_title"] = a.title
        st, d = call("PUT", "%s/%d/merge" % (base, a.number), body, tok)
        return (0, {"number": a.number, "merged": d.get("merged"), "sha": d.get("sha"), "pinned_head": sha,
                    "message": d.get("message")}) if st == 200 else (1, d)
    return 1, {"message": "unknown command"}


def parser():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    ap.add_argument("--repo", help="owner/name (default: origin's)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    o = sub.add_parser("open")
    o.add_argument("--head", required=True)
    o.add_argument("--base", default="main")
    o.add_argument("--title", required=True)
    o.add_argument("--body")
    o.add_argument("--body-file")
    e = sub.add_parser("edit")
    e.add_argument("number", type=int)
    e.add_argument("--title")
    e.add_argument("--body")
    e.add_argument("--body-file")
    e.add_argument("--base")
    f = sub.add_parser("find")
    f.add_argument("--head", required=True)
    f.add_argument("--state", default="all", choices=("open", "closed", "all"))
    li = sub.add_parser("list")
    li.add_argument("--state", default="open", choices=("open", "closed", "all"))
    s = sub.add_parser("show")
    s.add_argument("number", type=int)
    c = sub.add_parser("comment")
    c.add_argument("number", type=int)
    c.add_argument("--body")
    c.add_argument("--body-file")
    m = sub.add_parser("merge")
    m.add_argument("number", type=int)
    m.add_argument("--method", default="merge", choices=("merge", "squash", "rebase"))
    m.add_argument("--sha")
    m.add_argument("--title")
    return ap


def main(argv=None):
    a = parser().parse_args(argv)
    repo = a.repo or origin_repo()
    if not repo:
        print(json.dumps({"message": "no github.com origin here: pass --repo owner/name"}))
        return 1
    tok = token()
    if not tok and a.cmd in ("open", "edit", "merge", "comment"):
        print(json.dumps({"message": "no token: set GITHUB_TOKEN, or let git's credential helper hold one for github.com"}))
        return 1
    rc, out = run(a, tok, repo)
    print(json.dumps(out, ensure_ascii=False))
    return rc


if __name__ == "__main__":
    sys.exit(main())
