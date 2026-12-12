// V2 (B2j): Home as the owner locked it at V0.8 (docs/design/board-v0.8-mockup.html), in a real browser on a stub board:
// the opening line, the waiting cards, the goal blocks and Up next, the phone's two rows of chrome. Cases I6-I9, I13 of
// post b2j-board-v2-page. TAP output (`ok N - name`), read by `kit.py done`. node kit/board/test_page_home.js
// No browser: SKIP (never a pass), unless KIT_REQUIRE_BROWSER=1.
const { launch } = require('../claude/page_driver');
const fs = require('fs'), path = require('path');

function stub(opts) {
  return `(function () {
  const O = ${JSON.stringify(opts || {})};
  const now = Date.now(), at = (m) => new Date(now - m * 60000).toISOString(), inn = (m) => new Date(now + m * 60000).toISOString();
  try { localStorage.clear(); sessionStorage.clear(); if (O.lastLook) localStorage.setItem('board-last-look', at(O.lastLook)); } catch (e) {}
  const P = {
    q1: { title: "Should AI helpers check every affected file?", column: "question", view_state: "default", options: ["Wait", "Guidance only"], default_option: "Wait", due: inn(90), created_at: at(120), body: "Before editing, wait for the search?" },
    q2: { title: "New learned rule: fetch full history", column: "question", view_state: "default", options: ["Keep it", "Undo it"], default_option: "Keep it", due: inn(300), created_at: at(60), body: "Checked automatically." },
    q3: { title: "Where should the tests run?", column: "question", view_state: "you", options: ["My computer", "Try 2 of each first"], created_at: at(30), body: "The cloud blocked nested sessions.", _repo: "other" },
    a1: { title: "Keep each AI helper on its own board", train: "safe", part: "A1", status: "in progress", column: "info", view_state: "running", stage: "build", items: { done: 3, total: 5 }, runner: "claude-web", created_at: at(40), review: "continue",
      lead: "Locks every AI helper to its own folder.", subtasks: [{ n: 1, title: "Limit it", status: "done" }, { n: 2, title: "Block outside writes", status: "done" }, { n: 3, title: "Fix the reader", status: "done" }, { n: 4, title: "Verify cloud writes", status: "doing" }, { n: 5, title: "Pass the tests", status: "open" }] },
    s1: { title: "A step in Explore", train: "reality", part: "B3", status: "in progress", column: "info", view_state: "running", stage: "survey", created_at: at(45),
      body: ["Lead.", "## intent", "The cases.", "## audit", "The hits."].join(String.fromCharCode(10, 10)) },
    a2: { title: "Pass the safety tests", train: "safe", part: "A2", status: "planned", column: "info", view_state: "later", waits_on: [{ kind: "step", ref: "A1", text: "Keep each AI helper" }], created_at: at(30) },
    a3: { title: "Done earlier", train: "safe", part: "A0", status: "complete", column: "done", view_state: "done", done_at: at(60), created_at: at(400), review: "continue", subtasks: [{ n: 1, title: "All of it", status: "done" }] },
    b1: { title: "One source for task status", train: "reality", part: "B1", status: "in progress", column: "info", view_state: "running", stage: "check", items: { done: 3, total: 4 }, runner: "cli", created_at: at(50) },
    o1: { title: "Other board's running step", train: "other-goal", part: "O1", status: "in progress", column: "info", view_state: "running", stage: "survey", created_at: at(20), _repo: "other" },
    c1: { title: "Idle one", train: "quiet", part: "C1", status: "planned", column: "info", view_state: "later", created_at: at(30) },
    c2: { title: "Idle two", train: "quiet", part: "C2", status: "planned", column: "info", view_state: "later", created_at: at(30) },
    d1: { title: "Another idle", train: "calm", part: "D1", status: "planned", column: "info", view_state: "later", created_at: at(30) },
    v1: { title: "Status says running, the store says later", train: "calm", part: "D2", status: "in progress", column: "info", view_state: "later", created_at: at(30) }
  };
  if (!O.noCards) {
    const cap = (a) => ({ lines: a.slice(0, 7), more: Math.max(0, a.length - 7) });
    P._playbook = { kind: "view_card", card: "playbook", updated_at: at(5), groups: { rule: cap([{ id: "R1", title: "Always push" }, { id: "R2", title: "Never guess" }]) },
      stages: { failures: cap([{ id: "R1", n: 12 }]), groups: cap([{ theme: "always push", n: 1, fill: 1, state: "enforced", ids: ["R1"] }, { theme: "measure", n: 3, fill: 3, state: "fix open", ids: ["R2"] }]),
        rules: cap([{ id: "R1", kind: "rule", title: "Always push", theme: "always push", quote: "push it", source: "chat" }, { id: "R2", kind: "rule", title: "Never guess", theme: "measure", quote: "", source: "" }]),
        checks: cap([{ id: "R1", check: "test:tests/test_push.py" }, { id: "R2", check: "" }]), unchecked: 1, total: 2 } };
    if (O.proposed) P._playbook.stages.proposed = [{ id: "P9", title: "Always fetch full git history first", theme: "git copies" }];
    P._blueprint = { kind: "view_card", card: "blueprint", groups: { "kit/board": cap([{ id: "kit/board/board_server.py", title: "The board server" }]) } };
    P.a1 = Object.assign({}, P.a1, { audit: { changes: ["kit/board/board_server.py:12"] } });
  }
  if (O.limits) P._limits = { kind: "view_card", card: "limits", more: 0, accounts: [
    { key: "claude-claude-main", platform: "claude", account: "claude-main", available: true, seen_at: at(5), source: "rate_limit_event",
      top: { name: "seven_day", label: "Weekly", used: 0.21, pct: 21, resets_at: inn(600) },
      windows: [{ name: "five_hour", label: "5-hour", used: 0.06, pct: 6, resets_at: inn(100) }, { name: "seven_day", label: "Weekly", used: 0.21, pct: 21, resets_at: inn(600) }] },
    { key: "agy-agy", platform: "agy", account: "agy", available: true, seen_at: at(300), source: "agy usage",
      top: { name: "Gemini weekly", label: "Gemini weekly", used: 0.1, pct: 10, resets_at: at(60) },
      windows: [{ name: "Gemini weekly", label: "Gemini weekly", used: 0.1, pct: 10, resets_at: at(60) }] }] };
  if (O.waiting) P._waiting = { items: [{ key: "phone:1", text: "Call the bank about the card", kind: "phone" }], updated_at: at(3) };
  (O.drop || []).forEach((k) => delete P[k]);
  for (let i = 0; i < (O.many || 0); i++) P["m" + i] = { title: "Many " + i, train: "many", part: "M" + i, status: "in progress", column: "info", view_state: "running", stage: "build", created_at: at(i) };
  const store = { posts: P, activity: { a1: { at: at(1), actions: 30, what: "Run tests", state: "working", loop: 5 } }, comments: {}, typing: {} };
  window.__writes = []; const subs = [];
  function snap(c) { return { metadata: { fromCache: false }, docs: Object.entries(store[c] || {}).map(([id, d]) => ({ id, data: () => d })) }; }
  function fire() { subs.forEach(([c, f]) => f(snap(c))); }
  const q = (c) => ({ orderBy: () => q(c), where: () => q(c), limit: () => q(c), onSnapshot: (f) => { subs.push([c, f]); setTimeout(() => f(snap(c)), 0); return () => {}; } });
  let n = 0; const write = (p, o) => { window.__writes.push([p, o]); const [c, id] = p.split('/'); if (store[c] && store[c][id]) { store[c][id] = Object.assign({}, store[c][id], o); fire(); } };
  const getDoc = async (p) => { const [c, id] = p.split('/'); const d = store[c] && store[c][id]; return { id, exists: !!d, data: () => d }; };
  const docRef = (p) => ({ id: p.split('/').pop(), get: () => getDoc(p), update: async (o) => write(p, o), set: async (o) => write(p, o) });
  const coll = (c) => Object.assign(q(c), { doc: (id) => docRef(c + '/' + (id || 'new' + (++n))), add: async (o) => { window.__writes.push([c + '/new' + (++n), o]); return { id: 'new' + n }; } });
  const db = { collection: coll, doc: (p) => ({ get: () => getDoc(p), update: async (o) => write(p, o), set: async (o) => write(p, o), onSnapshot: (f) => { setTimeout(() => f({ exists: false, metadata: { fromCache: false } }), 0); return () => {}; } }) };
  window.confirm = () => true;
  window.claude = { use: async (n) => n === 'db' ? db : n === 'user' ? { isOwner: async () => true, id: async () => 'u1' } : null };
})();`;
}

// V6: the owner-fields contract's page half; tests/test_owner_fields.py holds the same list (a field dropped from either fails)
const OWNER_FIELDS = ['view_state', 'stage', 'items', 'waits_on', 'title', 'lead', 'train', 'default_option', 'due', 'options', 'review', 'subtasks', 'runner'];

(async () => {
  const page = fs.readFileSync(process.env.KIT_PAGE || path.join(__dirname, 'board.template.html'), 'utf8').replace(/\{\{[A-Z_]+\}\}/g, 'Test');
  const html = (o) => page.replace('<script>', '<script>' + stub(o) + '</script><script>');
  const p = await launch();
  if (!p || !p.viewport) { console.log('SKIP no Playwright and no Chrome/Edge/Brave/Chromium found'); process.exit(process.env.KIT_REQUIRE_BROWSER === '1' ? 1 : 0); }
  let n = 0, fails = 0;
  const t = (name, ok, more) => { n++; console.log((ok ? 'ok ' : 'not ok ') + n + ' - ' + name + (ok || !more ? '' : '\n# ' + JSON.stringify(more))); fails += !ok; };
  const ev = (fn, a) => p.evaluate(fn, a);
  const open = async (w, h, o) => { await p.viewport(w, h); await p.open(html(o)); await p.wait(700); };
  const line = () => ev(() => { const e = document.querySelector('#kit-home .hm-open'); return e ? e.textContent.replace(/\s+/g, ' ').trim() : ''; });
  const header = () => ev(() => {
    const W = document.documentElement.clientWidth, hs = [...document.querySelectorAll('header.top h1, header.top > button, header.top .tools > *, header.top #kit-search-wrap')]
      .filter((e) => e.offsetParent && getComputedStyle(e).visibility !== 'hidden');
    const rows = []; hs.forEach((e) => { const r = e.getBoundingClientRect(); if (r.width < 1) return; const c = (r.top + r.bottom) / 2; if (!rows.some((x) => Math.abs(x - c) < 14)) rows.push(c); });
    const off = hs.filter((e) => { const r = e.getBoundingClientRect(); return r.left < -1 || r.right > W + 1; }).map((e) => e.id || e.tagName);
    return { rows: rows.length, off };
  });

  // I6, I13: the opening line counts what runs and what waits, on every board shown (q3 and o1 are the other board's)
  await open(390, 844, {});
  let l = await line();
  t('test_I6_opening_line_counts_running_and_waiting', l === 'Your AI is working on 4 things. 3 need your answer.', l);
  t('test_I13_all_boards_posts_counted_on_home', /working on 4 things/.test(l) && await ev(() => !!document.querySelector('.hm-card[data-id="q3"]') && !!document.querySelector('.hm-job[data-id="o1"]')), l);
  await open(390, 844, { drop: ['q1', 'q2', 'q3'], lastLook: 120 });
  l = await line();
  const fin = await ev(() => { const b = document.querySelector('#kit-home .hm-link'); if (!b) return null; const f = document.querySelector('#kit-home .hm-fin'); const before = f.hidden; b.click(); return { before, after: f.hidden, ids: [...f.querySelectorAll('.hm-job')].map((x) => x.dataset.id) }; });
  t('test_stress_I6_empty_state_line_and_finished_unfold', l === 'Nothing needs you right now · 4 being worked on · 1 finished since you last looked' && fin && fin.before && !fin.after && fin.ids.join() === 'a3', { l, fin });
  t('test_stress_I13_other_board_waiting_card_answers_its_own_post', await (async () => { await open(390, 844, {}); return ev(async () => {
    const c = document.querySelector('.hm-card[data-id="q3"]'); c.querySelector('.hm-card-h').click(); const o = [...c.querySelectorAll('.hm-opt')].find((x) => /Try 2/.test(x.textContent)); o.click();
    await new Promise((r) => setTimeout(r, 200)); return window.__writes.some(([p, d]) => /^comments\//.test(p) && d.post_id === 'q3' && d.answer === 'Try 2 of each first'); }); })());

  // I7: the waiting cards, first open on a phone, the rest one line; Later and the answer both write
  await open(390, 844, {});
  const cards = await ev(() => [...document.querySelectorAll('#kit-home .hm-card')].map((c) => ({ id: c.dataset.id, open: c.classList.contains('open'), later: !!(c.querySelector('.hm-later') || {}).offsetParent, h: Math.round(c.getBoundingClientRect().height) })));
  t('test_I7_first_waiting_card_open_rest_folded_on_phone', cards.length === 3 && cards[0].open && cards[0].later && cards.slice(1).every((c) => !c.open && c.h < 64), cards);
  const tag = await ev(() => (document.querySelector('.hm-card.open .hm-tag') || {}).textContent || '');
  t('test_I7_due_card_says_it_picks_itself_and_is_changeable', /^Picks itself at .+ · changeable$/.test(tag.trim()), tag);
  const w = await ev(async () => {
    const c = document.querySelector('.hm-card.open'), id = c.dataset.id; c.querySelector('.hm-later').click();
    await new Promise((r) => setTimeout(r, 150));
    return { id, snoozed: window.__writes.some(([p, d]) => p === 'posts/' + id && d.snoozed_until && Date.parse(d.snoozed_until) > Date.now()), gone: !document.querySelector('.hm-card[data-id="' + id + '"]') };
  });
  t('test_stress_I7_later_snoozes_the_card_until_tomorrow', w.snoozed && w.gone, w);
  await open(1280, 900, {});
  const desk = await ev(() => [...document.querySelectorAll('#kit-home .hm-card')].map((c) => c.classList.contains('open')));
  t('test_stress_I7_on_a_computer_every_waiting_card_is_open', desk.length === 3 && desk.every(Boolean), desk);

  await open(390, 844, { waiting: true });
  const wcard = await ev(async () => {
    const one = () => { const w = document.getElementById('waiting'); return w && !!w.closest('#kit-home') && !w.hidden && /Call the bank/.test(w.textContent); };
    const first = one(); if (typeof window._kitRenderHome === 'function') window._kitRenderHome(); await new Promise((r) => setTimeout(r, 100));
    return { first, again: one() };
  });
  const errs = await ev(() => 0) === 0 ? (p.errors || []) : [];
  t('test_stress_I7_his_waiting_card_items_stay_on_home_through_a_redraw', wcard.first && wcard.again && !errs.length, { wcard, errs });

  // I8: goal blocks, two-line rows from the store's fields, Up next, the page's height on a phone
  await open(390, 844, {});
  const g = await ev(() => ({
    goals: [...document.querySelectorAll('#kit-home .hm-goal .hm-goal-t')].map((x) => x.textContent),
    a1: (() => { const r = document.querySelector('.hm-job[data-id="a1"]'); return r ? r.textContent.replace(/\s+/g, ' ') : ''; })(),
    up: (document.querySelector('#kit-home .hm-fold.upnext .hm-fold-t') || {}).textContent || '',
    H: document.getElementById('kit-home').getBoundingClientRect().height
  }));
  t('test_I8_goal_blocks_two_line_rows_and_up_next', g.goals.length === 3 && /Now: Build/.test(g.a1) && /Steps: 3 of 5/.test(g.a1) && /Stuck: it tried the same thing 5 times/.test(g.a1)
    && g.up.replace(/\s+/g, ' ').trim() === 'Up next (2 goals · 4 tasks)' && g.H < 1450, g);
  await open(390, 844, { many: 10 });
  const m = await ev(() => { const b = [...document.querySelectorAll('#kit-home .hm-goal')].find((x) => /Many/i.test(x.textContent)); return b ? { rows: b.querySelectorAll(':scope > .hm-job').length, more: (b.querySelector('.hm-fold-t') || {}).textContent } : null; });
  const vf = await ev(() => { const r = document.querySelector('.hm-job[data-id="v1"]'); return r ? r.className : 'not drawn'; });
  t('test_stress_I8_at_most_7_jobs_and_the_store_state_wins', m && m.rows === 7 && /^3 more/.test(m.more) && !/running/.test(vf), { m, vf });

  // I10: the task card's first layer (V3)
  const openTask = async (id) => { await ev((i) => { if (typeof window._kitOpenPost === 'function') window._kitOpenPost(i); else location.hash = '#/post/' + encodeURIComponent(i); }, id); await p.wait(500); };
  await open(390, 844, {});
  await openTask('a1');
  const job = await ev(() => { const b = document.getElementById('p-job'); if (!b || b.hidden) return null; return {
    head: (b.querySelector('.job-stage-h') || {}).textContent || '', labs: [...b.querySelectorAll('.job-seg .lab')].map((x) => x.textContent),
    now: (b.querySelector('.job-seg.now .lab') || {}).textContent, inputs: b.querySelectorAll('input').length, steps: b.querySelectorAll('.job-steps li').length,
    by: /updated by the AI helper/.test(b.textContent), verdict: !!b.querySelector('.job-verdict') }; });
  t('test_I10_task_sheet_labels_now_and_steps_apart_read_only', job && /^Now: Build/.test(job.head) && /3 of 5$/.test(job.head) && job.labs.join() === 'Plan,Explore,Build,Test,Deliver'
    && job.now === 'Build' && job.inputs === 0 && job.steps === 5 && job.by, job);
  t('test_I10_no_verdict_on_a_running_task', job && !job.verdict, job);
  const nudge = await ev(async () => { const b = document.querySelector('#p-job .job-nudge'); if (!b) return null; const r = b.getBoundingClientRect();
    const one = r.height < 40 && b.scrollWidth <= b.clientWidth + 1 && r.right <= innerWidth; b.click(); await new Promise((x) => setTimeout(x, 200));
    return { one, sent: window.__writes.some(([p, d]) => /^comments\//.test(p) && d.post_id === 'a1' && /^Try another way/.test(d.text)) }; });
  t('test_stress_I10_try_another_way_one_line_at_390_and_sent_to_the_helper', nudge && nudge.one && nudge.sent, nudge);
  const meta = await ev(async () => { const d = document.querySelector('#p-meta .kit-ago'); if (!d) return null; const before = d.textContent, title = d.title; d.click(); await new Promise((r) => setTimeout(r, 50));
    const W = document.documentElement.clientWidth;
    const more = document.getElementById('kit-bar-more'); let menuSeen = true;
    if (more && more.offsetParent) { more.click(); const m = document.getElementById('kit-bar-menu'), r = m.getBoundingClientRect();
      menuSeen = !m.hidden && r.height > 0 && m.contains(document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2)); more.click(); }
    return { before, title, after: d.textContent, session: /session/.test(document.getElementById('p-meta').textContent), menuSeen,
      off: [...document.querySelectorAll('#sheet .bar button')].filter((b) => b.offsetParent && b.getBoundingClientRect().right > W + 1).map((b) => b.id) }; });
  t('test_stress_I10_post_date_says_how_long_ago', meta && /^\d+ min ago$/.test(meta.before) && meta.title && meta.after === meta.title && !meta.session, meta);
  t('test_stress_I10_post_toolbar_never_leaves_the_screen_at_390', meta && !meta.off.length && meta.menuSeen, meta);
  await openTask('a3');
  const verd = await ev(() => { const v = document.querySelector('#p-job .job-verdict'); return v ? v.textContent : ''; });
  t('test_stress_I10_verdict_shows_once_the_task_is_finished', verd === 'Passed', verd);
  await openTask('s1');
  const secs = await ev(() => [...document.querySelectorAll('#p-body details.md-sec')].map((d) => d.getAttribute('data-sec') + ':' + d.open));
  t('test_stress_I10_only_the_current_stage_section_opens_by_itself', secs.some((x) => /audit:true/.test(x)) && secs.some((x) => /intent:false/.test(x)), secs);
  await ev(() => { const b = document.getElementById('back'); if (b) b.click(); }); await p.wait(300);

  // I11: Memory in the Library (V5): the four stages, 4 columns on a computer, stacked on a phone, a solid tick only where a check enforces the rule
  const mem = (w) => ev((w) => { const v = window._kitLibraryView('memory'); const box = document.createElement('div'); box.id = 'lib-test'; box.style.width = w + 'px'; document.body.appendChild(box); box.appendChild(v.node);
    const g = box.querySelector('.lib-stages'); const r = { cols: g ? getComputedStyle(g).gridTemplateColumns.split(' ').length : 0, heads: [...box.querySelectorAll('.lib-col-h span:first-child')].map((x) => x.textContent),
      solid: box.querySelectorAll('.lib-tick.on').length, hollow: box.querySelectorAll('.lib-tick:not(.on)').length, side: box.scrollWidth > box.clientWidth + 1, title: v.title };
    const it = box.querySelector('.lib-it.fail'); if (it) it.click(); const tr = box.querySelector('.lib-trail'); r.trail = tr && !tr.hidden ? tr.textContent : '';
    box.remove(); return r; }, w);
  await open(1280, 900, {});
  const m1 = await mem(980);
  t('test_I11_memory_four_stages_four_columns_and_honest_ticks', m1.cols === 4 && m1.heads.join() === '1. Failures,2. Groups,3. Rules,4. Checks' && m1.solid === 1 && m1.hollow === 1 && /12 failures/.test(m1.trail) && /test_push/.test(m1.trail), m1);
  await open(390, 844, {});
  const dot = await ev(() => !!document.querySelector('#kit-bottom [data-go="memory"] .newdot'));
  const m2 = await mem(366);
  await p.wait(100);
  const mp = await ev(() => { const v = window._kitLibraryView('map'); return { title: v.title, jobs: [...v.node.querySelectorAll('.lib-job')].map((x) => x.textContent) }; });
  const dot2 = await ev(() => !!document.querySelector('#kit-bottom [data-go="memory"] .newdot'));
  t('test_stress_I11_stacked_on_a_phone_new_dot_and_map_job_chips', m2.cols === 1 && !m2.side && dot && !dot2 && mp.title === 'Project map' && mp.jobs.some((x) => /Keep each AI helper/.test(x)), { m2, dot, dot2, mp });
  await open(390, 844, { noCards: true });
  const m3 = await ev(() => { const v = window._kitLibraryView('memory'); return { rows: v.node.querySelectorAll('.lib-it').length, note: v.node.textContent }; });
  t('test_stress_I11_no_card_no_placeholder_rows', m3.rows === 0 && /Nothing learned yet/.test(m3.note), m3);

  await open(390, 844, { proposed: true });
  const pr = await ev(async () => {
    const c = document.querySelector('.hm-card[data-id="_rule-P9"]'); if (!c) return null;
    const tag = c.querySelector('.hm-tag').textContent.trim(); c.querySelector('.hm-card-h').click();
    const undo = [...c.querySelectorAll('.hm-opt')].find((x) => /Undo it/.test(x.textContent)); undo.click(); await new Promise((r) => setTimeout(r, 200));
    const sent = window.__writes.filter(([p, d]) => /^comments\//.test(p) && d.post_id === '_orchestrator').map(([p, d]) => d.text);
    const lib = window._kitLibraryView('memory').node.querySelector('.lib-prop');
    return { tag, sent, inLib: !!lib };
  });
  t('test_stress_I11_a_proposed_rule_waits_for_you_and_undo_goes_to_the_main_ai', pr && /learned a new rule/.test(pr.tag) && pr.sent.some((x) => /ledger veto P9/.test(x)), pr);

  // I12: each owner field drawn on the page (V6), from a post that carries it
  await open(390, 844, {});
  const home = await ev(() => {
    const q = (s) => document.querySelector(s), tx = (s) => ((q(s) || {}).textContent || '').replace(/\s+/g, ' ');
    return { view_state: !!q('.hm-card[data-id="q1"].default'), title: /Should AI helpers check every affected file/.test(tx('.hm-card[data-id="q1"]')),
      default_option: /Wait \(recommended\)/.test(tx('.hm-card[data-id="q1"]')), due: /Picks itself at/.test(tx('.hm-card[data-id="q1"] .hm-tag')),
      options: document.querySelectorAll('.hm-card[data-id="q1"] .hm-opt').length === 2, stage: /Now: Build/.test(tx('.hm-job[data-id="a1"]')),
      items: /Steps: 3 of 5/.test(tx('.hm-job[data-id="a1"]')), waits_on: /waits on Keep each AI helper/.test(tx('.hm-job[data-id="a2"]')),
      runner: ((q('.hm-job[data-id="a1"] .hm-where') || {}).title || '') === 'Runs in the cloud' };
  });
  await openTask('a1');
  const sheet = await ev(() => ({ lead: /Locks every AI helper to its own folder/.test(document.getElementById('p-job').textContent), train: /safe/i.test((document.querySelector('#p-job .job-goal') || {}).textContent || ''),
    subtasks: document.querySelectorAll('#p-job .job-steps li').length === 5 }));
  await openTask('a3');
  const review = await ev(() => ((document.querySelector('#p-job .job-verdict') || {}).textContent || '') === 'Passed');
  const drawn = Object.assign({}, home, sheet, { review });
  t('test_I12_each_owner_field_drawn', OWNER_FIELDS.every((f) => drawn[f] === true), OWNER_FIELDS.filter((f) => drawn[f] !== true));
  await open(390, 844, {});
  const two = await ev(() => ({ later2: [...document.querySelectorAll('.hm-job.later')].filter((r) => r.querySelector('.hm-l2')).length,
    run2: [...document.querySelectorAll('.hm-goal > .hm-job.running')].every((r) => !!r.querySelector('.hm-l2')),
    anims: [...new Set(document.getAnimations().map((a) => a.animationName || 'transition'))] }));
  t('test_stress_I12_line_two_only_on_working_tasks_and_only_section_12_motion', two.later2 === 0 && two.run2 && two.anims.every((n) => ['kit-blink', 'kit-fade', 'kit-live-pulse', 'blink'].indexOf(n) >= 0), two);
  const tap = await ev(async () => { const c = document.querySelector('.hm-card.open'); const o = [...c.querySelectorAll('.hm-opt')].find((x) => !x.classList.contains('on')); const want = o.textContent.replace(' (recommended)', '');
    o.click(); await new Promise((r) => setTimeout(r, 50)); const now = document.querySelector('.hm-card[data-id="' + c.dataset.id + '"] .hm-opt.on'); return { want, on: now ? now.textContent : '' }; });
  t('test_stress_I12_own_tap_shows_at_once', tap.on.indexOf(tap.want) === 0, tap);

  // I9: the phone's chrome, two rows: one header row and the bottom bar; every button still reachable
  await open(390, 844, {});
  const ph = await header();
  const bar = await ev(() => { const b = document.getElementById('kit-bottom'); return b && getComputedStyle(b).display !== 'none' && b.getBoundingClientRect().bottom <= innerHeight + 1 ? [...b.children].map((x) => x.textContent.trim()) : null; });
  const why = await ev(() => { const b = document.getElementById('kit-bottom'); return { disp: b && getComputedStyle(b).display, bot: b && b.getBoundingClientRect().bottom, ih: innerHeight, sheet: !document.getElementById('sheet').hidden, hash: location.hash }; });
  t('test_I9_phone_header_one_row_and_bottom_bar', ph.rows === 1 && !ph.off.length && bar && bar.join() === 'Home,Memory,Chat', { ph, bar, why });
  const legend = await ev(() => { document.getElementById('kit-help-btn').click(); const l = document.getElementById('kit-legend'); return l.hidden ? '' : l.textContent; });
  t('test_I9_legend_names_the_five_states_in_words', ['Needs you', 'Working', 'Picks itself', 'Done', 'Waiting'].every((x) => legend.indexOf(x) >= 0), legend);
  const ids = ['kit-views', 'sel-toggle', 'imp-btn', 'kit-sort-btn'];
  const inMenu = await ev((ids) => ids.map((i) => { const x = document.getElementById(i); return x ? !!x.closest('#kit-menu') : 'missing'; }), ids);
  await p.viewport(1280, 900); await p.wait(300);
  const back = await ev((ids) => ids.map((i) => { const x = document.getElementById(i); return x ? !x.closest('#kit-menu') && !!x.closest('header.top .tools') && !!x.offsetParent : 'missing'; }), ids);
  const dk = await header();
  const barDesk = await ev(() => { const b = document.getElementById('kit-bottom'); return b ? getComputedStyle(b).display : 'none'; });
  t('test_stress_I9_every_header_button_reachable_on_phone_and_back_on_a_computer', inMenu.every((x) => x === true) && back.every((x) => x === true) && dk.rows === 1 && barDesk === 'none', { inMenu, back, dk, barDesk });

  // D31 (the owner, 2026-12-12): the phone's bottom bar stays whatever is open; Chat has no Close there, Home leaves it
  await open(390, 844, {});
  const barState = () => ev(() => { const n = document.getElementById('kit-bottom'), r = n.getBoundingClientRect(), hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
    const bk = document.getElementById('back'); return { bar: getComputedStyle(n).display !== 'none' && n.contains(hit), on: [...n.children].filter((x) => x.classList.contains('on')).map((x) => x.dataset.go).join(),
      sheet: !document.getElementById('sheet').hidden, close: !!(bk && bk.offsetParent) }; });
  await ev(() => document.querySelector('#kit-bottom [data-go="chat"]').click()); await p.wait(600);
  const inChat = await barState();
  await ev(() => document.querySelector('#kit-bottom [data-go="home"]').click()); await p.wait(400);
  const backHome = await barState();
  t('test_I9_bottom_bar_stays', inChat.bar && inChat.sheet && !inChat.close && inChat.on === 'chat' && backHome.bar && !backHome.sheet && backHome.on === 'home', { inChat, backHome });

  // one size for every top-row button (the owner, 2026-12-12): Home's header and the chat sheet's bar alike
  await open(390, 844, {});
  const sizes = async (sel) => ev((sel) => [...document.querySelectorAll(sel)].filter((e) => e.offsetParent).map((e) => Math.round(e.getBoundingClientRect().height)), sel);
  const hdrH = await sizes('header.top button');
  await ev(() => document.querySelector('#kit-bottom [data-go="chat"]').click()); await p.wait(600);
  const barH = await sizes('#sheet .bar button');
  t('test_stress_I9_every_top_row_button_one_height', hdrH.length > 2 && barH.length > 2 && new Set(hdrH.concat(barH)).size === 1, { hdrH, barH });

  // I7-I10 (V7c): one chip per account in the header, its mark and fill; a stale reading greyed with its age; a phone folds them into one
  await open(1280, 900, { limits: true });
  const lim = await ev(() => { const box = document.getElementById('kit-limits'); if (!box) return null;
    const chips = [...box.querySelectorAll('.kit-lim-chip')].filter((c) => c.offsetParent).map((c) => ({ key: c.dataset.key, text: c.textContent.trim(), stale: c.classList.contains('stale'),
      mark: !!c.querySelector('.kit-lim-mark svg'), on: c.querySelectorAll('.kit-lim-segs .seg.on').length, inHeader: !!c.closest('header.top') }));
    chips.length && box.querySelector('.kit-lim-chip').click(); const pop = document.getElementById('kit-lim-pop');
    return { chips, pop: pop && !pop.hidden ? pop.textContent.replace(/\s+/g, ' ') : '' }; });
  t('test_I7_one_chip_per_account_with_its_mark_fill_and_percentage', lim && lim.chips.length === 2 && lim.chips.every((c) => c.mark && c.inHeader)
    && lim.chips[0].text === '21%' && lim.chips[0].on === 1 && !lim.chips[0].stale, lim);
  t('test_stress_I7_a_tap_lists_every_window_with_its_reset_time', lim && /5-hour 6% · resets \S+ \d\d:\d\d/.test(lim.pop) && /Weekly 21% · resets/.test(lim.pop) && /Gemini weekly 10% · reset /.test(lim.pop), lim && lim.pop);
  t('test_I8_a_reading_past_its_reset_is_greyed_with_its_age', lim && lim.chips[1].stale && /h ago$/.test(lim.chips[1].text), lim);
  await open(390, 844, { limits: true });
  const phl = await header();
  const fold = await ev(() => { const box = document.getElementById('kit-limits'); return box ? { shown: [...box.querySelectorAll('.kit-lim-chip')].filter((c) => c.offsetParent).length,
    more: (box.querySelector('.kit-lim-more') || {}).offsetParent ? box.querySelector('.kit-lim-more').textContent : '' } : null; });
  t('test_I9_phone_folds_the_chips_into_one_and_keeps_one_header_row', phl.rows === 1 && !phl.off.length && fold && fold.shown === 1 && fold.more === '+1', { phl, fold });
  await open(390, 844, {});
  t('test_I10_no_reading_no_chip', await ev(() => !document.getElementById('kit-limits')));

  console.log('1..' + n);
  await p.close();
  process.exit(fails ? 1 : 0);
})();
