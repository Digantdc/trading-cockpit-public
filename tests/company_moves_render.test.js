/* Render suite for Competitor Analysis ▸ Moves (web/company_moves.js).

   Loads the module in a bare node VM (no DOM, no network) and renders every page × every window for:
     - the real build in web/data/moves when it exists (MV_NO_LIVE=1 skips it; up to MV_SHARDS shards, default 6),
     - the UI lane's fixture in state/mv/fixtures/moves when it exists,
     - synthetic edge records built here (a full record, an all-null record, a record with only returns).
   Also draws the chart into a fake element at desktop and phone widths, and renders the Movers board across window ×
   direction × lead × every column sort × every column menu. Fails on a thrown page (console.error), a "could not be
   built" fallback, undefined / NaN / Infinity / [object Object] leaking into the HTML or SVG, or an external link
   without rel="noopener". Since 2026-11-28 the board is registered for the All companies tab (window.CV_BOARDS 'movers'):
   the contract, render(el, S) into a stub host with S highlighted, a saved 'board' page falling back to Summary, and a
   board row opening that company on its Moves tab are checked too. Same day ("shorten them"): the board's own chip line
   (Stocks · Industries · Market backdrop, default Stocks, remembered), 50 rows then "Show 100 · all (n) · top 50", the
   jump-to pills for the open company and its industry, the lists starting short for another company, and a column menu
   that opens and closes without rebuilding the rows.

     node tests/company_moves_render.test.js          # exit 0 = pass, prints "company_moves_render: PASS"            */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..');
const SRC = fs.readFileSync(path.join(ROOT, 'web', 'company_moves.js'), 'utf8');
const BAD = /undefined|NaN|\[object Object\]|Infinity/;
const fails = [];
const errors = [];
const check = (ok, msg) => { if (!ok) fails.push(msg); };

function makeCtx() {
  const els = {};
  const ctx = {
    console: { log: () => {}, warn: () => {}, error: (...a) => errors.push(a.map(x => (x && x.stack) || String(x)).join(' ')) },
    TextEncoder, Map, Set, Promise, JSON, Math, Date, Number, String, Array, Object, RegExp, isFinite, parseFloat, parseInt, setTimeout, clearTimeout,
    localStorage: { _m: {}, getItem(k) { return this._m[k] === undefined ? null : this._m[k]; }, setItem(k, v) { this._m[k] = String(v); } },
    requestAnimationFrame: () => 0,
    fetch: () => Promise.resolve({ ok: false, json: () => Promise.resolve(null) }),
    document: { getElementById: id => els[id] || null, querySelector: () => null, querySelectorAll: () => [], addEventListener: () => {}, createElement: () => ({}) },
    window: { addEventListener: () => {} },
  };
  ctx.globalThis = ctx;
  vm.createContext(ctx);
  vm.runInContext(SRC, ctx, { filename: 'company_moves.js' });
  ctx.__els = els;
  return ctx;
}
const run = (ctx, code) => vm.runInContext(code, ctx);

function loadDir(dir, maxShards) {
  if (!fs.existsSync(path.join(dir, 'index.json')) && !fs.existsSync(path.join(dir, 's'))) return null;
  const idx = fs.existsSync(path.join(dir, 'index.json')) ? JSON.parse(fs.readFileSync(path.join(dir, 'index.json'), 'utf8')) : null;   // a partial build may have shards only
  const sh = {};
  const sdir = path.join(dir, 's');
  const files = fs.existsSync(sdir) ? fs.readdirSync(sdir).filter(f => /^[0-9a-f]{2}\.json$/.test(f)).sort() : [];
  for (const f of files.slice(0, maxShards)) sh[f.slice(0, 2)] = JSON.parse(fs.readFileSync(path.join(sdir, f), 'utf8'));
  const co = {};
  const cdir = path.join(dir, 'co');
  if (fs.existsSync(cdir)) for (const f of fs.readdirSync(cdir).filter(x => x.endsWith('.json')).slice(0, 40)) co[f.slice(0, -5)] = JSON.parse(fs.readFileSync(path.join(cdir, f), 'utf8'));
  return { idx, sh, co };
}

function scanHtml(html, where) {
  if (typeof html !== 'string') { fails.push(`${where}: not a string`); return; }
  const m = BAD.exec(html);
  if (m) fails.push(`${where}: "${m[0]}" leaked — …${html.slice(Math.max(0, m.index - 90), m.index + 40).replace(/\s+/g, ' ')}…`);
  if (/could not be built/.test(html)) fails.push(`${where}: a page fell back to "could not be built"`);
  const blanks = html.match(/<a [^>]*target="_blank"[^>]*>/g) || [];
  for (const a of blanks) if (!/rel="noopener"/.test(a)) fails.push(`${where}: external link without rel="noopener": ${a.slice(0, 120)}`);
}

const PAGES = { sum: 'mvSummaryHtml', what: 'mvWhatHtml', story: 'mvStoryHtml', val: 'mvValHtml', odds: 'mvOddsHtml' };
let nPages = 0, nCharts = 0, nBoards = 0;

function renderSet(label, data, extraRecs) {
  const ctx = makeCtx();
  ctx.__data = data;
  run(ctx, `MV.idx = __data.idx; Object.assign(MV.sh, __data.sh); Object.assign(MV.co, __data.co);`);
  const recs = [];
  for (const nn of Object.keys(data.sh)) for (const [s, r] of Object.entries((data.sh[nn] && data.sh[nn].rows) || {})) recs.push([s, r]);
  for (const [s, r] of extraRecs || []) recs.push([s, r]);
  ctx.__recs = recs;
  const errs0 = errors.length;
  for (let i = 0; i < recs.length; i++) {
    const [s, r] = recs[i];
    ctx.__i = i;
    run(ctx, `__S = { symbol: __recs[__i][0], name: __recs[__i][1] && __recs[__i][1].name }; __R = __recs[__i][1]; __key = mvKeyFor(__S); __D = __key ? MV.co[__key] || null : null; MV.cur = { S: __S, key: __key, D: __D, R: __R };`);
    for (const w of ['1d', '1w', '1m', '3m']) {
      run(ctx, `MV.win = ${JSON.stringify(w)}; MV.pt = null;`);
      for (const [pg, fn] of Object.entries(PAGES)) {
        const html = run(ctx, `${fn}(__S, __D, __R)`);
        scanHtml(html, `${label} ${s} ${pg} ${w}`);
        nPages++;
      }
      // the chart, desktop + phone; then a selected point note
      for (const W of [900, 330]) {
        ctx.__els['mv-chart'] = { clientWidth: W, innerHTML: '' };
        run(ctx, 'mvDrawChart()');
        const svg = ctx.__els['mv-chart'].innerHTML;
        scanHtml(svg, `${label} ${s} chart ${w} @${W}`);
        nCharts++;
      }
      const day = r && Array.isArray(r.days) && r.days[0];
      if (day) scanHtml(run(ctx, `mvPtNote('d:' + ${JSON.stringify(day.d)})`), `${label} ${s} point note`);
    }
    scanHtml(run(ctx, 'mvHeadHtml(__S, __key) + mvPagesNav(__S, "sum", __D, __R) + mvNoDataHtml(__S)'), `${label} ${s} head/nav`);
  }
  // the Movers board: window × direction × lead, every column sort both ways, every column menu, filters
  if (data.idx && data.idx.board) {
    run(ctx, `__S = { symbol: (__recs[0] || ['NVDA'])[0] };`);
    const cols = run(ctx, 'MV_BCOLS.map(c => c.k)');
    for (const win of ['1w', '1m', '3m']) for (const dir of ['dn', 'up', 'both']) for (const lead of [null, 'own', 'mkt']) {
      run(ctx, `MV.brd = null; mvBrd(); MV.brd.win = '${win}'; MV.brd.dir = '${dir}'; ${lead ? `MV.brd.f.lead = ['${lead}'];` : ''}`);
      for (const v of ['stocks', 'inds', 'backdrop']) { run(ctx, `MV.bsub = '${v}';`); scanHtml(run(ctx, 'mvBoardHtml(__S)'), `${label} board ${v} ${win}/${dir}/${lead}`); nBoards++; }
    }
    for (const v of ['stocks', 'inds']) {             // "all (n)" on every market at once
      run(ctx, `MV.brd = null; mvBrd(); MV.brd.mkt = '*'; MV.brd.n = Infinity; MV.brd.gn = Infinity; MV.bsub = '${v}';`);
      scanHtml(run(ctx, 'mvBoardHtml(__S)'), `${label} board ${v} all markets, all rows`); nBoards++;
    }
    run(ctx, `MV.bsub = 'stocks';`);
    for (const k of cols) for (const sd of [1, -1]) {
      run(ctx, `MV.brd = null; mvBrd(); MV.brd.sort = '${k}'; MV.brd.sd = ${sd}; MV.brd.menu = '${k}';`);
      scanHtml(run(ctx, 'mvBoardCardHtml(__S)'), `${label} board sort ${k} ${sd}`); nBoards++;
    }
    run(ctx, `MV.brd = null; mvBrd(); MV.brd.res = true; MV.brd.q = 'zzzz-no-match'; MV.brd.f.mv = ['−30% or worse']; MV.brd.mkt = 'Nowhere';`);
    const empty = run(ctx, 'mvBoardCardHtml(__S)');
    scanHtml(empty, `${label} board empty`);
    check(/No company passes these filters/.test(empty), `${label}: an empty board should say so`);
    const n = run(ctx, 'mvBoardModel().rows.length'), si = (data.idx.board.cols || []).indexOf('sym');
    const want = (data.idx.board.rows || []).filter(r => Array.isArray(r) && r[si]).length;
    check(n === want, `${label}: board model rows ${n} != ${want}`);
    if (data.idx.backdrop) scanHtml(run(ctx, 'mvBackdropHtml(MV.idx.backdrop)'), `${label} backdrop`);
  }
  if (errors.length > errs0) fails.push(`${label}: ${errors.length - errs0} console.error call(s), first: ${errors[errs0].slice(0, 400)}`);
  return recs.length;
}

/* ---------- synthetic edge records ---------- */
const full = {
  sym: 'EDGE1', name: 'Edge One Inc.', mkt: 'United States', sec: 'Technology', ind: 'Widgets', ccy: 'USD', px: 12.34, d: '2026-11-18',
  ret: { '1d': -0.04, '1w': 0, '1m': -31.2, '3m': 44.4, '6m': null, '1y': 120, ytd: -5 },
  z: { '1d': 0, '1w': -0.2, '1m': -3.1, '3m': 2.2 }, pct: { '1w': 0, '1m': 99.6, '3m': null }, vol: { d: 3.1, ann: 49 },
  attr: { '1w': { tot: 0, mkt: 0, sec: 0, ind: 0, own: 0, bm: 'SPY', se: 'XLK', ie: null, bm_r: 0, se_r: 0, ie_r: null, beta_m: 1, beta_s: 1, beta_i: null, lead: null },
    '1m': { tot: -31.2, mkt: -4, sec: 2.5, ind: -10, own: -19.7, bm: 'S&P 500', se: 'Tech', ie: 'Widgets · US', bm_r: -5, se_r: -9, ie_r: -20, beta_m: 0.8, beta_s: 1.2, beta_i: 0.9, lead: 'mixed:own,ind' },
    '3m': { tot: 44.4, mkt: 1, sec: 1, ind: 1, own: 41.4, bm: 'S&P 500', se: 'Tech', ie: 'Widgets · US', bm_r: 1, se_r: 2, ie_r: 3, beta_m: 1, beta_s: 1, beta_i: 1, lead: 'own' } },
  peers: [['P1', 'Peer One', -3, -12, 5], ['P2', null, null, null, null], ['P3', 'Peer Three', 4, 9, -40]], peer_med: { '1w': 0.5, '1m': null, '3m': -17 }, rank: [1, 4],
  days: [{ d: '2026-11-10', r: -12.5, z: -4.1, ex: -11, rv: 4.2, gap: -6, earn: true }, { d: '2026-11-11', r: null, z: null, ex: null, rv: null, gap: null, earn: false }],
  chart: { dates: Array.from({ length: 70 }, (_, i) => `2026-08-${String(1 + (i % 28)).padStart(2, '0')}`), px: Array.from({ length: 70 }, (_, i) => (i === 33 ? null : 10 + Math.sin(i / 6))),
    mkt: Array.from({ length: 70 }, (_, i) => 10 + i / 100), sec: Array.from({ length: 70 }, () => null), ind: Array.from({ length: 70 }, (_, i) => 10 - i / 50), wk: { dates: [], px: [] } },
  val: { now: { pe: -5, fpe: 20, ps: 3, ev_s: 0, ev_ebitda: null, fcf_y: -1.2, req_g: 4 }, m1: { pe: 10, fpe: 0, ps: 4, ev_s: 2, ev_ebitda: 12, fcf_y: null, req_g: 9 },
    m3: {}, chg: { pe: null, fpe: null }, peer: { pe: 22 }, hist: { pe: { p: 101, lo: 5, med: 5, hi: 5 }, ev_s: { p: 12, lo: 1, med: 2, hi: 6 } }, basis: { fpe: 'point-in-time' } },
  pos: { si: 250, si_prev: 1, si_chg: 22, dtc: 0, rsi14: 71, vs50: -16, vs200: 30, dd52: -50, rng52: 0, iv: 80, iv_1m: 0, iv_rank: 100, skew: 1, pc: 2, beta: 2 },
  base: { label: 'US · 1M excess ≤−30% · earnings in window', n: 12, f1m: { med: 0, p25: null, p75: null, hit: 50 }, f3m: { med: null } },
  earn: { last: null, next: '2027-01-30', last_rx: null, in: { '1w': false, '1m': true, '3m': true } }, auto: 'Fell 31% in a month.', res: false,
};
const allNull = { sym: 'EDGE2', name: null, mkt: null, sec: null, ind: null, ccy: null, px: null, d: null, ret: null, z: null, pct: null, vol: null, attr: null, peers: null, peer_med: null, rank: null,
  days: null, chart: null, val: null, pos: null, base: null, earn: null, auto: null, res: false };
const onlyRet = { sym: 'EDGE3', ret: { '1d': 1, '1w': 2, '1m': 3, '3m': 4 } };
const edgeIdx = { as_of: '2026-11-18', n: 2, spy: { '1d': 0.1 },
  board: { cols: ['sym', 'name', 'mkt', 'ind', 'r1m', 'lead1m', 'stance'], rows: [['EDGE1', null, null, null, null, null, 'nonsense'], ['EDGE2', 'Two', 'Japan', 'X', 5, 'own', 'wait'], [null], 'bad'] },
  groups: [{ mkt: 'Japan', ind: 'X', n: 5, med1w: null, med1m: 2, med3m: null, best: [], worst: null }, null], cov: {}, due: ['EDGE3'], backdrop: { headline: 'h', themes: [{}], timeline: [{}], sub_sectors: [{}], debates: [{}], sources: [{ url: 'javascript:alert(1)' }] } };

/* a dossier with gaps, on the synthetic full record */
const dossier = { sym: 'EDGE1', name: 'Edge One', as_of: '2026-11-19', window: { label: '3M' }, direction: 'up', headline: 'h', summary: [],
  verdict: { reaction: 'underreaction', thesis: 'broken', stance: 'stretched', conviction: 'low', why: [], trigger: '', kill: 'k' },
  drivers: [{ id: 'd1', level: 'nope', share: 150, src: ['s9'] }, { id: 'd2', type: 'short_report', level: 'flows', share: null, impact: 'pos', new_info: false, durability: 'structural', date: '2026-10-01/2026-10-09', src: ['s1'] }],
  timeline: [{ d: '2026-08-05', event: 'e', kind: 'analyst', rx: null, src: [] }, { d: 'bad', kind: 'zzz' }], concerns: [{ validity: 'x', sev: 'q', by: '2027-Q1' }], bull: [{}], bear: [],
  fundamentals_vs_price: { price_chg: null, est_chg_pct: null, read: 'r' }, flows: { analyst_actions: [{ action: 'pt_cut' }, {}] }, readacross: [{ sym: 'P1' }], pm_questions: [{ q: 'q' }],
  catalysts: [{ d: '2027-H1' }], sources: [{ id: 's1', url: 'https://example.com/a', tier: 'tier2' }, { id: 's2', url: 'ftp://nope' }] };

let total = 0;
const edgeData = { idx: Object.assign({}, edgeIdx, { cov: { EDGE1: { stance: 'stretched' } } }), sh: {}, co: { EDGE1: dossier } };
total += renderSet('edge', edgeData, [['EDGE1', full], ['EDGE2', allNull], ['EDGE3', onlyRet]]);
total += renderSet('edge-noidx', { idx: null, sh: {}, co: {} }, [['EDGE1', full], ['EDGE2', allNull]]);

const fixture = loadDir(path.join(ROOT, 'state', 'mv', 'fixtures', 'moves'), 256);
if (fixture) total += renderSet('fixture', fixture);
else console.log('note: no fixture under state/mv/fixtures/moves');

const live = process.env.MV_NO_LIVE ? null : loadDir(path.join(ROOT, 'web', 'data', 'moves'), +(process.env.MV_SHARDS || 6));
if (live) total += renderSet('live', live);
else console.log('note: web/data/moves not built yet (or MV_NO_LIVE) — live data skipped');

/* 2026-11-28: the Movers board lives on the All companies tab (window.CV_BOARDS); the Moves chip line keeps this company's views */
{
  const stub = o => Object.assign({ innerHTML: '', dataset: {}, style: {}, offsetParent: {}, isConnected: true, addEventListener() {},
    querySelector() { return null; }, querySelectorAll() { return []; } }, o || {});
  const c0 = makeCtx();
  const host0 = stub();
  run(c0, "window.CV_BOARDS.find(b => b.id === 'movers')").render(stub({ firstElementChild: host0 }), { symbol: 'NVDA' });
  check(/Loading the movers board/.test(host0.innerHTML), 'before index.json lands the board should show a loading line');

  const c = makeCtx();
  c.document.createElement = () => stub();
  const B = run(c, "(window.CV_BOARDS || []).filter(b => b && b.id === 'movers')");
  check(B.length === 1, `Moves should register one 'movers' board, got ${B.length}`);
  const b = B[0] || {};
  check(b.label === 'Movers' && b.order === 30 && ['count', 'render', 'redraw'].every(k => typeof b[k] === 'function'), 'the movers board breaks the CV_BOARDS contract');
  check(!run(c, "MV_PAGES.some(p => p[0] === 'board')"), 'the Moves chip line still lists the Movers board');
  check(b.count() === '', 'no board count before index.json lands');
  // render(el, S): the board paints into its own host — its own chip line Stocks · Industries · Market backdrop (default
  // Stocks), 50 rows then "Show 100 · all (n)", S's row highlighted when on the page, a jump-to pill when not
  const cols = ['sym', 'name', 'mkt', 'sec', 'ind', 'mcap_usd', 'r1d', 'r1w', 'r1m', 'r3m', 'z1m', 'mkt1m', 'sec1m', 'ind1m', 'own1m', 'own1w', 'lead1m', 'fpe_chg', 'req_g_chg', 'dd52', 'res', 'stance'];
  const rows = Array.from({ length: 150 }, (_, i) => [`B${i}`, `Board ${i}`, 'US', 'Tech', 'Widgets', 1e9, 0, 1, -(i + 1), 2, -1, 0, 0, 0, -(i + 1), 0, 'own', 1, 1, -10, 0, null]);
  rows.push(['SOLO', 'Solo Inc', 'US', 'Tech', 'Lonely Things', 1e9, 0, 1, -0.5, 2, -1, 0, 0, 0, -0.5, 0, 'own', 1, 1, -10, 0, null]);   // an industry with no median
  // Widgets (median −5%) is the smallest of 30 US industries by size of move: 30th, past the first 25
  const groups = [{ mkt: 'US', ind: 'Widgets', sec: 'Tech', n: 150, med1w: 1, med1m: -5, med3m: 2, best: ['B0', -1], worst: ['B149', -150] }]
    .concat(Array.from({ length: 29 }, (_, i) => ({ mkt: 'US', ind: `G${i}`, sec: 'Tech', n: 5, med1w: 0, med1m: -(10 + i), med3m: 1, best: [], worst: null })));
  const backdrop = { headline: 'A quiet month', regime: 'mixed', summary: [], themes: [], timeline: [], sub_sectors: [], debates: [], sources: [] };
  c.__bidx = { as_of: '2026-11-25', board: { cols, rows }, cov: {}, groups, backdrop };
  run(c, 'MV.idx = __bidx; MV.bm = null; MV.brd = null; MV.bsub = null;');
  const rowsIn = h => (h.match(/data-mv-row="/g) || []).length;
  const ev = (ds, extra) => ({ target: { closest: sel => (sel.includes('[data-mv-bsub]') ? Object.assign({ dataset: ds, tagName: 'BUTTON' }, extra || {}) : null) }, currentTarget: { id: 'cv-mv-board' } });
  const click = ds => { c.__ev = ev(ds); run(c, 'mvClick(__ev);'); };
  for (const [sym, onPage] of [['B140', true], ['B3', false]]) {        // sorted by the size of the own move: B149 first, B140 10th, B3 147th, SOLO last
    const host = stub();
    b.render(stub({ firstElementChild: host }), { symbol: sym });
    const h = host.innerHTML;
    scanHtml(h, `movers board for ${sym}`);
    nBoards++;
    check(/<section class="cv-card mv-brd">/.test(h), `${sym}: the board did not paint into its host`);
    check(/role="tablist" aria-label="Movers views"/.test(h) && ['stocks', 'inds', 'backdrop'].every(v => h.includes(`data-mv-bsub="${v}"`)), `${sym}: the board's chip line should offer Stocks · Industries · Market backdrop`);
    check(/class="cv-chip cv-chip-sm on" aria-selected="true" data-mv-bsub="stocks"/.test(h), `${sym}: Stocks should be the default view`);
    check(!/mv-grp|mv-bd"/.test(h), `${sym}: the industries and the backdrop should not stack under the stocks`);
    check(rowsIn(h) === 50, `${sym}: Stocks should open on 50 rows, got ${rowsIn(h)}`);
    check(/data-mv-more="rows" data-n="100">Show 100</.test(h) && /data-mv-more="rows" data-n="all">all \(151\)</.test(h), `${sym}: "Show 100 · all (151)" missing under the list`);
    check(h.includes(`data-mv-row="${sym}" class="me"`) === onPage, `${sym}: highlighted row ${onPage ? 'missing' : 'unexpected'}`);
    check(/data-mv-me="147"/.test(h) === !onPage, `${sym}: the jump-to pill ${onPage ? 'should not show' : 'is missing'}`);
    check(run(c, 'MV.bel') === host, `${sym}: the board host is not remembered for repaints`);
    b.redraw();
    // its industry: highlighted under "Was it the whole group?" on the Industries view once the pill lists down to it
    click({ mvBsub: 'inds' });
    const g = host.innerHTML;
    scanHtml(g, `movers industries for ${sym}`);
    check(/<section class="cv-card mv-grp">/.test(g) && !/mv-brd/.test(g), `${sym}: the Industries chip should show the industries alone`);
    check(c.localStorage.getItem('mv.bsub.v1') === 'inds', `${sym}: the chosen view is not remembered in this browser`);
    check(/data-mv-gme="30"/.test(g) && !/<tr class="me">/.test(g), `${sym}: its industry (30th) should sit behind a jump-to pill`);
    check((g.match(/<tr class="/g) || []).length === 25 && /data-mv-more="groups" data-n="all">Show all \(30\)</.test(g), `${sym}: Industries should open on 25 rows with "Show all (30)"`);
    click({ mvGme: '30' });
    check(/<tr class="me">/.test(host.innerHTML) && !/data-mv-gme=/.test(host.innerHTML), `${sym}: its industry is not highlighted under "Was it the whole group?"`);
    click({ mvBsub: 'backdrop' });
    check(/<section class="cv-card mv-bd">/.test(host.innerHTML) && /A quiet month/.test(host.innerHTML), `${sym}: the Market backdrop chip should show the backdrop`);
    click({ mvBsub: 'stocks' });
  }
  check(b.count() === '151', `board count after load: "${b.count()}"`);
  {
    // "Show 100 · all (n) · top 50" and the jump-to pill, on B3 (147th)
    const host = stub();
    b.render(stub({ firstElementChild: host }), { symbol: 'B3' });
    click({ mvMore: 'rows', n: '100' });
    let h = host.innerHTML;
    check(rowsIn(h) === 100 && /data-n="all">Show all \(151\)</.test(h) && /data-n="50">top 50</.test(h), `"Show 100" should list 100 rows, then "Show all (151) · top 50"`);
    click({ mvMore: 'rows', n: 'all' });
    h = host.innerHTML;
    check(rowsIn(h) === 151 && /data-n="50">Show the top 50</.test(h) && !/data-n="all"/.test(h), '"all" should list every row and offer only "Show the top 50"');
    scanHtml(h, 'movers board, all rows');
    click({ mvMore: 'rows', n: '50' });
    check(rowsIn(host.innerHTML) === 50, '"top 50" should fold the list back to 50 rows');
    click({ mvMe: '147' });
    h = host.innerHTML;
    check(rowsIn(h) === 150 && h.includes('data-mv-row="B3" class="me"') && !/data-mv-me=/.test(h), 'the jump-to pill should list the board down to the open company (150 rows)');
    // the same company again (Back from a row) keeps the list; another company starts at 50 again
    b.render(stub({ firstElementChild: host }), { symbol: 'B3' });
    check(rowsIn(host.innerHTML) === 150, 'the same company should keep its longer list');
    b.render(stub({ firstElementChild: host }), { symbol: 'B140' });
    check(rowsIn(host.innerHTML) === 50, 'another company should start on 50 rows again');
    // a filter change starts the list at 50 again
    click({ mvMore: 'rows', n: 'all' });
    c.__ev = { target: { dataset: { mvB: 'res' }, checked: false } };
    run(c, 'mvChange(__ev);');
    check(rowsIn(host.innerHTML) === 50, 'a filter change should start the list at 50 rows again');
    // no company open: no highlight, no pill
    b.render(stub({ firstElementChild: host }), null);
    h = host.innerHTML;
    check(rowsIn(h) === 50 && !/class="me"/.test(h) && !/data-mv-me=/.test(h), 'with no company open the board shows 50 rows and highlights nothing');
    scanHtml(h, 'movers board, no company');
    click({ mvBsub: 'inds' });
    check(!/data-mv-gme=|<tr class="me">|mv-hint/.test(host.innerHTML.split('<thead>')[0] + (host.innerHTML.match(/<tr class="me">/) || [''])[0]), 'with no company open the industries highlight nothing');
    // an open company whose industry has under 5 liquid names: a one-line reason instead of a row
    b.render(stub({ firstElementChild: host }), { symbol: 'SOLO' });
    check(/class="mv-hint"[^>]*>SOLO: Lonely Things has under 5 liquid names/.test(host.innerHTML), 'an industry with no median should say why the open company has no row');
    click({ mvBsub: 'stocks' });
  }
  {
    // the view is remembered in this browser; one this build cannot fill (no backdrop) opens Stocks
    const c2 = makeCtx();
    c2.document.createElement = () => stub();
    c2.localStorage.setItem('mv.bsub.v1', 'inds');
    c2.__bidx = c.__bidx;
    run(c2, 'MV.idx = __bidx;');
    const h2 = stub();
    run(c2, "window.CV_BOARDS.find(b => b.id === 'movers')").render(stub({ firstElementChild: h2 }), { symbol: 'B3' });
    check(/<section class="cv-card mv-grp">/.test(h2.innerHTML) && /class="cv-chip cv-chip-sm on" aria-selected="true" data-mv-bsub="inds"/.test(h2.innerHTML), 'a remembered Industries view should open on Industries');
    const c3 = makeCtx();
    c3.localStorage.setItem('mv.bsub.v1', 'backdrop');
    c3.__bidx = Object.assign({}, c.__bidx, { backdrop: null });
    run(c3, 'MV.idx = __bidx;');
    const h3 = stub();
    run(c3, "window.CV_BOARDS.find(b => b.id === 'movers')").render(stub({ firstElementChild: h3 }), { symbol: 'B3' });
    check(/<section class="cv-card mv-brd">/.test(h3.innerHTML) && !/data-mv-bsub="backdrop"/.test(h3.innerHTML), 'a remembered backdrop view with no backdrop built should open Stocks and drop the chip');
    // a build with neither industries nor a backdrop draws no chip line at all
    const c4 = makeCtx();
    c4.__bidx = Object.assign({}, c.__bidx, { backdrop: null, groups: [] });
    run(c4, 'MV.idx = __bidx;');
    const h4 = stub();
    run(c4, "window.CV_BOARDS.find(b => b.id === 'movers')").render(stub({ firstElementChild: h4 }), { symbol: 'B3' });
    check(!/mv-bsub/.test(h4.innerHTML) && /mv-brd/.test(h4.innerHTML), 'with only Stocks to show the board draws no chip line');
  }
  {
    // a column menu opens and closes in place: the rows are not rebuilt (with "all" listed a rebuild is a second of layout)
    const c5 = makeCtx();
    c5.__bidx = c.__bidx;
    run(c5, 'MV.idx = __bidx;');
    let inserted = '', removed = 0, rebuilt = 0;
    const mk = (o) => Object.assign({ dataset: {}, classList: { toggle() {} }, setAttribute() {}, getBoundingClientRect: () => ({ left: 10, right: 300, top: 0, bottom: 20, width: 290 }) }, o || {});
    const th = mk({ dataset: { col: 'mkt' }, querySelector: () => mk() });
    const sec = mk({
      querySelector: sel => (sel === 'th[data-col]' || sel === 'th[data-col="mkt"]' ? th : sel === '#mv-cm' ? (inserted ? { remove() { removed++; inserted = ''; }, style: {} } : null) : null),
      querySelectorAll: sel => (sel === 'th[data-col]' ? [th] : []),
      insertAdjacentHTML: (pos, html) => { inserted = html; },
      replaceWith: () => { rebuilt++; },
    });
    const host = stub({ querySelector: sel => (sel === '.mv-brd' ? sec : null) });
    run(c5, 'MV.brd = null; mvBrd();');
    c5.__host = host;
    run(c5, "MV.bel = __host; MV.brd.n = Infinity; MV.brd.menu = 'mkt'; mvBrdMenuSwap();");
    check(/id="mv-cm"/.test(inserted) && rebuilt === 0, 'opening a column menu should insert the menu without rebuilding the card');
    run(c5, 'MV.brd.menu = null; mvBrdMenuSwap();');
    check(removed === 1 && rebuilt === 0, 'closing a column menu should remove it without rebuilding the card');
  }
  // a saved 'board' page (Movers before 11-28) opens the company's Summary; with no record the note links to the board
  const els = c.__els;
  const paint = () => { els['cv-mv'] = stub({ after(w) { els['cv-mv-more'] = w; } }); delete els['cv-mv-more']; run(c, 'mvPaint()'); };
  c.__R = full;
  run(c, "MV.S = { symbol: 'EDGE1' }; MV.pg = 'board'; MV.sh[mvShard('EDGE1')] = { rows: { EDGE1: __R } };");
  paint();
  const nav = els['cv-mv'].innerHTML, body = (els['cv-mv-more'] || {}).innerHTML || '';
  check(run(c, 'MV.pg') === 'sum', `a saved 'board' page should open Summary, got ${run(c, 'MV.pg')}`);
  check(!/data-mv-pg="board"/.test(nav) && !/>Movers</.test(nav), 'the Moves chip line still shows Movers');
  check(/data-mv-pg="sum" class="on"/.test(nav), 'Summary should be the open Moves page');
  check(body.length > 0 && !/mv-brd/.test(body), 'the Moves pane should paint the Summary, not the board');
  scanHtml(nav + body, 'EDGE1 summary after a saved board page');
  run(c, "MV.S = { symbol: 'NOREC' }; MV.pg = 'board';");
  paint();
  check(/data-cvboard="movers"/.test((els['cv-mv-more'] || {}).innerHTML || ''), 'the no-record note should link to the Movers board (data-cvboard)');
  check(run(c, 'MV.pg') === 'sum', 'no record + a saved board page → Summary');
  // a board row opens that company on ITS Moves tab, Summary first; a link leaves the opening to the layer's handler
  const went = [];
  c.CV = { sec: 'market' }; c.cvGo = s => went.push(s);
  run(c, "MV.S = { symbol: 'EDGE1' }; MV.pg = 'val'; MV.nextPg = null; mvOpenOnMoves('B7', false);");
  check(c.CV.sec === 'moves' && went.join() === 'B7' && run(c, 'MV.nextPg') === 'sum', 'a board row should open that company on its Moves tab (Summary)');
  c.CV.sec = 'market';
  run(c, "MV.nextPg = null; mvOpenOnMoves('EDGE1', true);");
  check(c.CV.sec === 'moves' && run(c, 'MV.pg') === 'sum' && went.length === 1, 'a link to the open company: Moves Summary, opened by the layer');
  // through mvClick on the board host, with the row already detached (a column menu closing repaints the card first)
  c.CV.sec = 'market';
  c.__ev = { target: { closest: sel => (sel === '[data-cvgo]' ? { dataset: { cvgo: 'B9' } } : null) }, currentTarget: { id: 'cv-mv-board' } };
  run(c, 'MV.nextPg = null; mvClick(__ev);');
  check(c.CV.sec === 'moves' && run(c, 'MV.nextPg') === 'sum' && went.length === 1, 'a company link on the board should open on Moves even when its row was detached');
}

/* the shard function must agree with pipeline/fetch_financials.shard_of (FNV-1a low byte) */
const ctx = makeCtx();
const fnv = s => { let h = 0x811c9dc5; for (const b of Buffer.from(s, 'utf8')) { h ^= b; h = Math.imul(h, 0x01000193) >>> 0; } return (h & 0xff).toString(16).padStart(2, '0'); };
for (const s of ['NVDA', 'LITE', '000660.KS', 'BRK.B', '2330.TW']) check(run(ctx, `mvShard(${JSON.stringify(s)})`) === fnv(s), `mvShard(${s}) disagrees with FNV-1a`);
check(run(ctx, `mvShard('NVDA')`) === 'd6', 'mvShard(NVDA) should be d6 (as fetch_financials.shard_of)');
/* lead parsing */
check(run(ctx, `mvLeadKey('mixed:own,mkt')`) === 'mixed', 'lead "mixed:own,mkt" → mixed');
check(run(ctx, `mvLeadKey(null, { mkt: -1, sec: 0, ind: 0, own: -9 })`) === 'own', 'lead computed from parts → own');
check(run(ctx, `mvPct(-0.04)`) === '0.0%', 'a rounded zero carries no sign');
check(run(ctx, `mvPct(-3.25)`) === '−3.3%' || run(ctx, `mvPct(-3.25)`) === '−3.2%', 'falls use the minus sign');

/* 2026-11-28 cards ("too text heavy — cards, without losing context"): the gist helpers, the Brief · Full switch, and — for
   EVERY researched dossier on disk — every piece of research text still on its pages (Summary + The story + Odds), whatever
   the cards fold. Compared letters-and-digits only, lower case: a card may drop the colon after its lead or capitalise the rest. */
check(JSON.stringify(run(ctx, `mvGist('Demand still looks intact: data-centre revenue rose 110% to $107.6B.')`)) === JSON.stringify(['Demand still looks intact', 'Data-centre revenue rose 110% to $107.6B.']), 'mvGist: the clause before a colon leads');
check(JSON.stringify(run(ctx, `mvGist('Mostly Nvidia. On our data the market explains about 13 of the 41 points.')`)) === JSON.stringify(['Mostly Nvidia.', 'On our data the market explains about 13 of the 41 points.']), 'mvGist: a short first sentence leads');
check(run(ctx, `mvGist('One sentence only, nothing to split here at all')[0]`) === '', 'mvGist: one sentence → no lead');
check(run(ctx, `mvRich('rose 110% to $107.6B; P/E 14.7x → 8.7x; the 10-Q in 2026')`) === 'rose <b class="mv-n">110%</b> to <b class="mv-n">$107.6B</b>; P/E <b class="mv-n">14.7x</b> → <b class="mv-n">8.7x</b>; the 10-Q in 2026', 'mvRich: amounts, % and × in bold — never years or form names');
check(run(ctx, `mvRich('<script>')`) === '&lt;script&gt;', 'mvRich escapes');
check(JSON.stringify(run(ctx, `mvSentences('The U.S. Treasury sold $1.5B. Super Micro Co. Shares fell 9%. No. 1 holder Vanguard added.')`)) === JSON.stringify(['The U.S. Treasury sold $1.5B.', 'Super Micro Co. Shares fell 9%.', 'No. 1 holder Vanguard added.']), 'mvSentences: "U.S.", "Co." and "No." do not end a sentence');
check(run(ctx, `mvRich('1-2% and 10-15%')`) === '1-2% and 10-15%', 'mvRich: no half-ranges in bold');
check(run(ctx, `mvTxt()`) === 'pic', 'Text defaults to Off (pictures, words on tap)');
run(ctx, `mvLsSet(MV_TXT_LS, 'all')`); check(run(ctx, `mvTxt()`) === 'all', 'Text ▸ On is remembered'); run(ctx, `mvLsSet(MV_TXT_LS, 'pic')`);
{
  const cdir = path.join(ROOT, 'web', 'data', 'moves', 'co');
  const files = process.env.MV_NO_LIVE === '1' || !fs.existsSync(cdir) ? [] : fs.readdirSync(cdir).filter(f => f.endsWith('.json'));
  const norm = s => String(s == null ? '' : s).replace(/<[^>]*>/g, ' ').replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '');
  const cx = makeCtx();
  let nChecked = 0, nFields = 0;
  for (const f of files) {
    const D = JSON.parse(fs.readFileSync(path.join(cdir, f), 'utf8'));
    const R = D && typeof D.q === 'object' && D.q ? D.q : null;
    if (!D || !R) continue;
    cx.__D = D; cx.__R = R;
    run(cx, `__S = { symbol: __D.sym || ${JSON.stringify(f.slice(0, -5))} }; MV.cur = { S: __S, key: __S.symbol, D: __D, R: __R }; MV.win = mvWinOf(__D);`);
    const page = norm(['mvSummaryHtml', 'mvStoryHtml', 'mvOddsHtml'].map(fn => run(cx, `${fn}(__S, __D, __R)`)).join(' '));
    const v = D.verdict || {}, fl = D.flows || {}, fvp = D.fundamentals_vs_price || {};
    const texts = [['headline', D.headline], ['reaction_why', v.reaction_why], ['trigger', v.trigger], ['kill', v.kill], ['fvp.read', fvp.read], ['fvp.est_chg', fvp.est_chg], ['flows.text', fl.text], ['flows.insider', fl.insider]];
    (v.why || []).forEach((x, i) => texts.push([`why[${i}]`, x]));
    (D.drivers || []).forEach((d, i) => { texts.push([`driver[${i}].title`, d.title], [`driver[${i}].detail`, d.detail]); });
    (D.concerns || []).forEach((c, i) => ['concern', 'detail', 'bull_view', 'evidence', 'watch'].forEach(k => texts.push([`concern[${i}].${k}`, c[k]])));
    (D.bull || []).concat(D.bear || []).forEach((b, i) => { texts.push([`bullbear[${i}].point`, b.point], [`bullbear[${i}].evidence`, b.evidence]); });
    (D.pm_questions || []).forEach((q, i) => { texts.push([`pm[${i}].q`, q.q], [`pm[${i}].a`, q.a]); });
    (D.catalysts || []).forEach((c, i) => { texts.push([`catalyst[${i}].event`, c.event], [`catalyst[${i}].why`, c.why]); });
    (D.timeline || []).forEach((t, i) => texts.push([`timeline[${i}]`, t.event]));
    (fl.analyst_actions || []).forEach((a, i) => texts.push([`analyst[${i}].note`, a.note]));
    for (const [k, t] of texts) {
      const n = norm(t);
      if (!n) continue;
      nFields++;
      if (!page.includes(n)) fails.push(`context lost: ${f.slice(0, -5)} ${k} is not on its pages — "${String(t).slice(0, 80)}…"`);
    }
    nChecked++;
  }
  {   // v2 (owner: "it just filled with text — use infographics, cards"): pictures first, every research text a tap away
    for (const f of files) {
      const D = JSON.parse(fs.readFileSync(path.join(cdir, f), 'utf8'));
      if (!D || !D.q) continue;
      cx.__D = D; cx.__R = D.q;
      const sm = run(cx, `mvSummaryHtml({ symbol: __D.sym || 'X' }, __D, __R)`), st = run(cx, `mvStoryHtml({ symbol: __D.sym || 'X' }, __D, __R)`);
      const nC = (D.concerns || []).filter(c => 'hml'.includes(c.sev || '#') && ['overblown', 'unproven', 'partly_valid', 'valid'].includes(c.validity)).length;
      if ((sm.match(/data-mv-wsel="/g) || []).length !== nC) fails.push(`${f}: the worries map should hold one bubble per placed concern (${nC})`);
      if ((sm.match(/class="mv-tap mv-czr /g) || []).length !== (D.drivers || []).length) fails.push(`${f}: one cause bar per driver`);
      if ((st.match(/class="mv-tap mv-ev[ "]/g) || []).length !== (D.timeline || []).length) fails.push(`${f}: one event row per timeline item`);
      if (/<div class="mv-x"><\/div>/.test(sm + st)) fails.push(`${f}: an empty text part`);
      if (!/class="mv-sc[ "]/.test(sm)) fails.push(`${f}: the call should be drawn as scales`);
      if (/class="mv-x"[^>]*>(?![\s\S]*?<\/div>)/.test(sm)) fails.push(`${f}: unclosed text part`);
    }
  }
  if (files.length) check(nChecked > 0, 'no researched dossier could be checked for lost context');
  else console.log('company_moves_render: no dossiers on disk — context check skipped');
  if (nChecked) console.log(`company_moves_render: context check — ${nChecked} dossiers, ${nFields} research texts, all on their pages`);
}

if (fails.length) {
  console.log(`company_moves_render: FAIL (${fails.length})`);
  for (const f of fails.slice(0, 40)) console.log(' - ' + f);
  process.exit(1);
}
console.log(`company_moves_render: PASS — ${total} records, ${nPages} pages, ${nCharts} charts, ${nBoards} board states`);
