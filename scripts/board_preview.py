#!/usr/bin/env python3
"""The board page filled with the real board's posts and comments, read-only, as one file (to try visual changes).

The owner, 2026-12-12: "It should load the real board's content to properly simulate it".
python3 -I scripts/board_preview.py [--out FILE]   (default .kit/run/visual/index.html; the board must be up)
"""
import argparse
import json
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CLI = os.path.join(ROOT, ".kit", "board_cli.py")

# A read-only stand-in for the page's database: every collection answers from the snapshot; a write is kept in
# memory for the open page only (it reaches no board).
STUB = r"""(function () {
  var store = __DATA__;
  try { localStorage.removeItem('board-last-look'); } catch (e) {}
  var subs = [];
  function snap(c) { return { metadata: { fromCache: false }, docs: Object.keys(store[c] || {}).map(function (id) { return { id: id, data: function () { return store[c][id]; } }; }) }; }
  function fire() { subs.forEach(function (s) { s[1](snap(s[0])); }); }
  function q(c) { return { orderBy: function () { return q(c); }, where: function () { return q(c); }, limit: function () { return q(c); },
    get: function () { return Promise.resolve(snap(c)); },
    onSnapshot: function (f) { subs.push([c, f]); setTimeout(function () { f(snap(c)); }, 0); return function () {}; } }; }
  var n = 0;
  function write(p, o) { var a = p.split('/'), c = a[0], id = a[1]; store[c] = store[c] || {}; store[c][id] = Object.assign({}, store[c][id] || {}, o); fire(); }
  function getDoc(p) { var a = p.split('/'), d = store[a[0]] && store[a[0]][a[1]]; return Promise.resolve({ id: a[1], exists: !!d, data: function () { return d; } }); }
  function ref(p) { return { id: p.split('/').pop(), get: function () { return getDoc(p); }, update: function (o) { write(p, o); return Promise.resolve(); },
    set: function (o) { write(p, o); return Promise.resolve(); }, delete: function () { return Promise.resolve(); },
    onSnapshot: function (f) { var a = p.split('/'); setTimeout(function () { var d = store[a[0]] && store[a[0]][a[1]]; f({ exists: !!d, id: a[1], data: function () { return d; }, metadata: { fromCache: false } }); }, 0); return function () {}; } }; }
  function coll(c) { return Object.assign(q(c), { doc: function (id) { return ref(c + '/' + (id || 'new' + (++n))); },
    add: function (o) { var id = 'new' + (++n); write(c + '/' + id, o); return Promise.resolve({ id: id }); } }); }
  var db = { collection: coll, doc: ref };
  /* uploads, downloads and sending to Claude stay in the open page: the buttons show as on the real board */
  var assets = { upload: function (f) { var id = 'preview' + (++n); var r = new String(id); r.id = id; r.contentType = f && f.type; return Promise.resolve(r); } };
  var downloads = { save: function () { return Promise.resolve(); } };
  var comments = { canSendToClaude: function () { return Promise.resolve(true); }, sendToClaude: function () { return Promise.resolve(); }, anchorFor: function () { return null; } };
  var user = { isOwner: function () { return Promise.resolve(true); }, id: function () { return Promise.resolve('owner'); } };
  var caps = { db: db, user: user, assets: assets, downloads: downloads, comments: comments };
  var me = { use: function (k) { return Promise.resolve(caps[k] || null); } };
  window.__KIT_PREVIEW__ = me;   /* the artifact viewer keeps its own window.claude (no board database there) */
})();"""


def docs(collection):
    """Every document of a collection on the local board: {id: data}."""
    r = subprocess.run([sys.executable, "-I", CLI, "list", collection, "--all"], capture_output=True, text=True, cwd=ROOT)
    if r.returncode != 0:
        sys.exit("board_preview: list %s: %s" % (collection, (r.stderr or r.stdout).strip()[:300]))
    return {d["id"]: d.get("data") or {} for d in json.loads(r.stdout).get("docs") or []}


def limits_card():
    """The `_limits` card from this clone's account readings, as the board server builds it."""
    for p in (os.path.join(ROOT, "kit"), os.path.join(ROOT, "kit", "board")):
        if p not in sys.path:
            sys.path.insert(0, p)
    import kit_cards
    from kitcore import limits
    return kit_cards.limits_card(limits.readings(ROOT))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--out", default=os.path.join(ROOT, ".kit", "run", "visual", "index.html"))
    a = ap.parse_args()
    store = {"posts": docs("posts"), "comments": docs("comments"), "activity": {}, "typing": {}}
    try:
        store["activity"] = docs("activity")
    except SystemExit:
        pass
    if "_limits" not in store["posts"]:
        card = limits_card()
        if card["accounts"]:
            store["posts"]["_limits"] = dict(card, id="_limits")
    with open(os.path.join(ROOT, ".kit", "config.json"), encoding="utf-8") as fh:
        project = json.load(fh).get("project") or "board"
    with open(os.path.join(ROOT, "kit", "board", "board.template.html"), encoding="utf-8") as fh:
        page = fh.read().replace("{{PROJECT}}", project)
    sys.path.insert(0, os.path.join(ROOT, "kit", "claude"))
    import build_artifact_page                      # the real Artifact board's page: the UI layer and its adapter
    page = build_artifact_page.build(page, ROOT, "", project)
    data = json.dumps(store, ensure_ascii=False).replace("</", "<\\/")
    page = page.replace("<title>%s board</title>" % project,
                        '<title>Board preview</title>\n<meta name="claude:search" content="A read-only copy of the project board, '
                        'filled with its real posts and comments at the time it was built, to try visual changes. Taps and '
                        'answers stay in the open page and reach no one.">', 1)
    # the artifact viewer keeps its own window.claude (no board database there): every read goes to the snapshot
    page = page.replace("window.claude", "window.__KIT_PREVIEW__")
    page = page.replace("<script>", "<script>" + STUB.replace("__DATA__", data) + "</script><script>", 1)
    if not page.lstrip().lower().startswith("<!doctype"):
        page = '<!DOCTYPE html>\n<meta charset="utf-8">\n<meta name="viewport" content="width=device-width, initial-scale=1">\n' + page
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as fh:
        fh.write(page)
    print("%s: %d posts, %d comments, %d KB" % (a.out, len(store["posts"]), len(store["comments"]), len(page) // 1024))


if __name__ == "__main__":
    main()
