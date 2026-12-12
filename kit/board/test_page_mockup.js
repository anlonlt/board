// B2j: the board page frames its views as the V0.8 mock-up (docs/design/board-v0.8-mockup.html) draws them, within
// the owner's principles (docs/DESIGN-PRINCIPLES.md): on a computer a task opens as a window over the page it came from
// (P7: a window, never the whole page), Chat is the mock-up's small box, Board and Stream open on their posts (no
// "Where we are" wall above them) and the Stream is one narrow column; the project map is its floor plan; on a phone a task and Chat are full sheets (P7).
// Sizes are compared with the page's own window, never with fixed text.   node kit/board/test_page_mockup.js  (no browser: SKIP)
// KIT_PAGE=<html> runs it on another copy of the page (an installed .kit/board.html).
const { launch } = require('../claude/page_driver');
const fs = require('fs'), path = require('path');

const STUB = `(function () {
  const now = Date.now(), at = (m) => new Date(now - m * 60000).toISOString();
  const store = {
    posts: {
      "_orchestrator": { title: "Ask the orchestrator", column: "info", created_at: at(300), discussions: { "w1": "Welcome" } },
      "_trains": { column: "info", created_at: at(300), rows: [] },
      "_dashboard": { column: "info", created_at: at(300), rows: [{ key: "A", name: "A goal", train: "P-a", post: "t1", state: "running", at: 1, steps: ["One", "Two"] }] },
      "t1": { title: "A task being built", part: "T1", train: "a", column: "info", status: "in progress", view_state: "running", audit: { changes: ["kit/core/big.py:10"] }, created_at: at(60), body: "What it does.\\n\\n## Why\\n\\nBecause." },
      "t2": { title: "A question for him", part: "T2", train: "a", column: "question", created_at: at(30), body: "Which one?", options: ["Yes", "No"] },
      "_blueprint": { kind: "view_card", card: "blueprint", groups: {
        "kit/core": { lines: [{ id: "kit/core/big.py", title: "The big one", lines: 3000, churn: 9 }, { id: "kit/core/small.py", title: "A small one", lines: 400, churn: 0 }], more: 0, size: 3400, modules: 2, churn: 9, biggest: { id: "kit/core/big.py", lines: 3000 } },
        "kit/ui": { lines: [{ id: "kit/ui/page.py", title: "The page", lines: 300, churn: 1 }], more: 0, size: 300, modules: 1, churn: 1, biggest: { id: "kit/ui/page.py", lines: 300 } },
        "scripts": { lines: [{ id: "scripts/run.py", title: "Runs it", lines: 900, churn: 2 }], more: 0, size: 900, modules: 1, churn: 2, biggest: { id: "scripts/run.py", lines: 900 } } } },
      "t3": { title: "A finished task", part: "T3", train: "a", column: "done", status: "complete", created_at: at(200), done_at: at(190), body: "done" }
    },
    comments: { w1: { post_id: "_orchestrator", from: "orchestrator", text: "Hello.", created_at: at(120) } },
    typing: {} };
  const subs = [];
  function snap(coll) { return { metadata: { fromCache: false }, docs: Object.entries(store[coll] || {}).map(([id, d]) => ({ id, data: () => d })) }; }
  const q = (coll) => ({ orderBy: () => q(coll), where: () => q(coll), limit: () => q(coll),
    onSnapshot: (f) => { subs.push([coll, f]); setTimeout(() => f(snap(coll)), 0); return () => {}; } });
  let n = 0;
  const getDoc = async (p) => { const [c, id] = p.split("/"); const d = store[c] && store[c][id]; return { id, exists: !!d, data: () => d }; };
  const docRef = (p) => ({ id: p.split("/").pop(), get: () => getDoc(p), update: async () => {}, set: async () => {} });
  const coll = (c) => Object.assign(q(c), { doc: (id) => docRef(c + "/" + (id || "new" + (++n))), add: async () => ({ id: "new" + (++n) }) });
  const db = { collection: coll, doc: (p) => ({ get: () => getDoc(p), update: async () => {}, set: async () => {},
    onSnapshot: (f) => { setTimeout(() => f({ exists: false, metadata: { fromCache: false } }), 0); return () => {}; } }) };
  window.confirm = () => true;
  window.claude = { use: async (k) => k === "db" ? db : k === "user" ? { isOwner: async () => true, id: async () => "u1" } : null };
})();`;

// the box of the first shown element, with the window's size
const box = (sel) => { const e = document.querySelector(sel); if (!e || e.hidden) return null; const cs = getComputedStyle(e);
  if (cs.display === 'none' || cs.visibility === 'hidden') return null; const r = e.getBoundingClientRect();
  return { l: Math.round(r.left), t: Math.round(r.top), w: Math.round(r.width), h: Math.round(r.height), vw: innerWidth, vh: innerHeight }; };

(async () => {
  let html = fs.readFileSync(process.env.KIT_PAGE || path.join(__dirname, 'board.template.html'), 'utf8').replace(/\{\{[A-Z_]+\}\}/g, 'Test');
  html = html.replace('<script>', '<script>' + STUB + '</script><script>');
  const p = await launch();
  if (!p) { console.log('SKIP no Playwright and no Chrome/Edge/Brave/Chromium found (set KIT_BROWSER=<path>)'); process.exit(process.env.KIT_REQUIRE_BROWSER === '1' ? 1 : 0); }
  if (!p.viewport) { console.log('SKIP this page driver cannot set the window size'); await p.close(); process.exit(0); }
  let fails = 0; const check = (n, ok, more) => { console.log((ok ? 'ok   ' : 'FAIL ') + n + (ok ? '' : '  ' + JSON.stringify(more))); fails += !ok; };
  const ev = (fn, a) => p.evaluate(fn, a);
  const go = async (hash) => { await ev((h) => { location.hash = h; }, hash); await p.wait(500); };

  // a computer
  await p.viewport(1300, 900); await p.open(html); await p.wait(900);
  for (const v of ['lanes', 'feed']) {
    await go('#/' + v);
    const d = await ev(box, '#dash');
    check('computer, ' + v + ': it opens on its posts, no Where we are wall above them', d === null || d.h === 0, d);
  }
  await go('#/feed');
  const f = await ev(box, '#kit-open-feed');
  check('computer, Stream: one column, at most half the window wide (the mock-up: 640 of 1280)', !!f && f.w <= f.vw / 2, f);
  await go('#/trains');
  const home = await ev(box, '#kit-open-feed');
  check('computer, Home: the Stream column is not drawn there', home === null || home.h === 0, home);

  await go('#/post/t1');
  const w = await ev(box, '#sheet');
  check('computer, a task: a window over the page, at most half the window wide, with the page around it', !!w && w.w <= w.vw / 2 && w.l > 0 && w.t > 0, w);
  await ev(() => { const b = document.getElementById('back'); if (b) b.click(); }); await p.wait(400);
  await ev(() => { const a = document.getElementById('ask'); if (a) a.click(); }); await p.wait(600);
  const c = await ev(box, '#sheet');
  check('computer, Chat: the small box at the bottom right (at most a third of the window wide, under two thirds high)',
    !!c && c.w <= c.vw / 3 && c.h < c.vh * 2 / 3 && c.l + c.w > c.vw * 2 / 3 && c.t + c.h > c.vh / 2, c);
  await ev(() => { const b = document.getElementById('back'); if (b) b.click(); }); await p.wait(400);
  // opened again after Chat: a task is centred again, not where Chat sat
  await go('#/post/t2');
  const w2 = await ev(box, '#sheet');
  check('computer, a task after Chat: the window again, centred', !!w2 && Math.abs((w2.l + w2.w / 2) - w2.vw / 2) <= 2, w2);

  // a phone: a task and Chat are full sheets (P7)
  await p.viewport(390, 844); await p.open(html); await p.wait(900);
  await go('#/post/t1');
  const s = await ev(box, '#sheet');
  check('phone, a task: the full sheet, edge to edge from the top (P7)', !!s && s.l <= 0 && s.t <= 0 && s.w >= s.vw, s);
  await ev(() => { const b = document.getElementById('back'); if (b) b.click(); }); await p.wait(400);
  await ev(() => { const a = document.getElementById('ask'); if (a) a.click(); }); await p.wait(600);
  const sc = await ev(box, '#sheet');
  check('phone, Chat: the full sheet, edge to edge from the top (P7)', !!sc && sc.l <= 0 && sc.t <= 0 && sc.w >= sc.vw, sc);

  // the project map: the mock-up's floor plan, at a computer's and a phone's width
  for (const [label, w] of [['computer', 1300], ['phone', 390]]) {
    await p.viewport(w, 900); await p.open(html); await p.wait(900);
    const fp = await ev(() => {
      const v = window._kitLibraryView && window._kitLibraryView('map'); if (!v) return null;
      const box = document.createElement('div'); box.style.width = innerWidth + 'px'; document.body.appendChild(box); box.appendChild(v.node);
      const rooms = [...v.node.querySelectorAll('.fp-room')].map((r) => ({ dir: r.dataset.dir, w: r.getBoundingClientRect().width, job: r.classList.contains('has-job') }));
      const before = (v.node.querySelector('.fp-side h2') || {}).textContent || '';
      const ui = v.node.querySelector('.fp-room[data-dir="kit/ui"]'); if (ui) ui.click();
      const after = (v.node.querySelector('.fp-side h2') || {}).textContent || '';
      const slab = (v.node.querySelector('.fp-slab') || {}).textContent || '';
      const over = [...v.node.querySelectorAll('*')].filter((e) => e.getBoundingClientRect().right > innerWidth + 1).length;
      box.remove();
      return { rooms, before, after, slab, over };
    });
    check(label + ', map: one room per folder of the card', !!fp && fp.rooms.length === 3, fp && fp.rooms);
    const core = fp && fp.rooms.find((r) => r.dir === 'kit/core'), ui = fp && fp.rooms.find((r) => r.dir === 'kit/ui');
    check(label + ', map: a bigger room is never narrower than a smaller one of its layer', !!core && !!ui && core.w >= ui.w, fp && fp.rooms);
    check(label + ', map: the room a task is changing is marked, and opens first', !!core && core.job && fp.before === 'kit/core', fp);
    check(label + ', map: a tap on a room shows its modules', !!fp && fp.after === 'kit/ui', fp);
    check(label + ', map: the biggest file is named on top', !!fp && fp.slab.indexOf('kit/core/big.py') >= 0, fp && fp.slab);
    check(label + ', map: nothing runs off the screen', !!fp && fp.over === 0, fp && fp.over);
  }

  await p.close();
  console.log(fails ? fails + ' failed' : 'all passed');
  process.exit(fails ? 1 : 0);
})();
