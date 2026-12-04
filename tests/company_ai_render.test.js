/* Render suite for Competitor Analysis ▸ AI models (web/company_ai.js, brief state/briefs/ai-models-tab.md).

   Loads the module in a bare node VM (no DOM, no network) and renders, from LABS_JSON (a file the python test builds with
   pipeline/build_labs.py) or else web/data/labs.json:
     - every page (Prices · Plans · Capability per $ · Lab economics · Outlook) for every covered symbol, the alias GOOG and
       the HK lines, an uncovered symbol (NVDA), a failed load (null) and a degraded file (empty blocks, no kpis);
     - both All companies boards (Token prices, AI plans) for no company, a covered one (its lab tinted) and an uncovered one,
       with every column of both matrices sorted both ways and filtered by its first tick box;
     - every chart spec at a phone width (343 px) and a desktop width (1180 px).
   Fails on a thrown render (console.error), undefined / NaN / Infinity / [object Object] in the HTML, an external link
   without rel="noopener", a javascript: URL, a missing section, a fair-value word, fewer than 30% of the words behind taps
   (median over the pages of ANT GOOGL META SPCX MSFT), the CV_BOARDS contract (registered only in preview while AIM_LIVE is
   false; render(el, S) paints into the div it is handed, after the file lands and after a failed load), and checks that
   AIM_COVERED / AIM_LAB_OF match labs.json covered and that the JS date maths matches the series the pipeline wrote.

     node tests/company_ai_render.test.js          # exit 0 = pass, prints "company_ai_render: PASS" */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..');
const SRC = fs.readFileSync(path.join(ROOT, 'web', 'company_ai.js'), 'utf8');
const CSS = fs.readFileSync(path.join(ROOT, 'web', 'company_ai.css'), 'utf8');
const BAD = /undefined|NaN|\[object Object\]|Infinity/;
const FAIR = /fair value|price target|upside|consensus/i;
const fails = [];
const errors = [];
const check = (ok, msg) => { if (!ok) fails.push(msg); };

function makeCtx(opt) {
  const o = opt || {};
  const store = () => ({ _m: {}, getItem(k) { return this._m[k] === undefined ? null : this._m[k]; }, setItem(k, v) { this._m[k] = String(v); }, removeItem(k) { delete this._m[k]; } });
  const ctx = {
    console: { log: () => {}, warn: () => {}, error: (...a) => errors.push(a.map(x => (x && x.stack) || String(x)).join(' ')) },
    Map, Set, Promise, JSON, Math, Date, Number, String, Array, Object, RegExp, isFinite, parseFloat, parseInt, encodeURIComponent,
    setTimeout: () => 0, clearTimeout: () => {},
    localStorage: store(), sessionStorage: store(),
    document: { addEventListener() {}, querySelectorAll: () => [], querySelector: () => null, getElementById: () => null, readyState: 'complete', body: {} },
    location: { hostname: 'localhost', hash: o.hash || '', href: 'http://localhost/' + (o.hash || '') },
    history: { state: null, replaceState() {} },
    fetch: o.fetch || (() => Promise.reject(new Error('no network in tests'))),
  };
  if (o.dev) ctx.localStorage.setItem('cv.dev', '1');
  ctx.window = ctx;
  vm.createContext(ctx);
  vm.runInContext((o.gated ? SRC.replace(/const AIM_LIVE = (true|false);/, 'const AIM_LIVE = false;') : SRC) + `
;globalThis.__aim = { aimPageHtml, aimBoardTokensHtml, aimBoardPlansHtml, aimBoardRender, aimBoardRedraw, aimRender, aimRedraw, aimSvg, aimMxHtml,
  aimLineupCols, aimPlanCols, aimPlanRows, aimLabOf, aimParent, aimEvents, aimMeans, aimTwoFacts, aimD2y, aimUsd, aimPct, aimMxState,
  AIM, AIM_COVERED, AIM_LAB_OF, AIM_PAGES, AIM_LIVE, AIM_BOARDS, AIM_COL, AIM_LAB_ORDER };`, ctx, { filename: 'company_ai.js' });
  return ctx;
}
function loadData() {
  const p = process.env.LABS_JSON || path.join(ROOT, 'web', 'data', 'labs.json');
  if (!fs.existsSync(p)) return null;
  return JSON.parse(fs.readFileSync(p, 'utf8'));
}
function degrade(D) {                                 // the research blocks missing: nothing may throw or print undefined
  const X = JSON.parse(JSON.stringify(D));
  X.series = {}; X.vs_ago = []; X.gen_changes = []; X.decline = []; X.kpis = {}; X.verdicts = {};
  X.capability = { rows: [], gap_series: [] }; X.outlook = {}; X.plans = []; X.plan_events = []; X.fin = { rows: [] }; X.mkt = {};
  X.lineup_now = X.lineup_now.slice(0, 3).map(r => Object.assign({}, r, { in: null, out: null, blend: null, ctx_k: null, aa: undefined }));
  X.sources = { 'L2a:1': { t: 'Bad link', u: 'javascript:alert(1)', d: '' } };
  X.models = X.models.slice(0, 2).map(m => Object.assign({}, m, { src: ['L2a:1'] }));
  return X;
}
const unesc = s => s.replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'");
function links(html, label) {
  const ext = html.match(/<a [^>]*href="https?:[^"]*"[^>]*>/g) || [];
  ext.forEach(a => check(/rel="noopener"/.test(a), `${label}: external link without rel=noopener: ${a.slice(0, 90)}`));
  check(!/href="javascript:/i.test(html), `${label}: javascript: URL leaked into a link`);
}
function scan(html, label) {
  const i = html.search(BAD);
  check(i < 0, `${label}: bad token ${(html.match(BAD) || [''])[0]} near "${html.slice(Math.max(0, i - 90), i + 40)}"`);
  const j = unesc(html.replace(/<[^>]*>/g, ' ')).search(FAIR);
  check(j < 0, `${label}: a fair-value word on the page ("${(unesc(html.replace(/<[^>]*>/g, ' ')).match(FAIR) || [''])[0]}")`);
  links(html, label);
}
function splitX(html) {                               // [words inside .aim-x parts (behind a tap), words outside them (the default view)]
  html = html.replace(/<details[\s\S]*?<\/details>/g, ' ').replace(/<svg[\s\S]*?<\/svg>/g, ' ');   // folds and pictures are not text on the default view
  let inside = '', outside = '', depth = 0, i = 0, m;
  const re = /<div class="aim-x">|<div\b|<\/div>/g;
  while ((m = re.exec(html))) {
    const seg = html.slice(i, m.index);
    if (depth) inside += seg; else outside += seg;
    if (m[0] === '<div class="aim-x">') depth = depth ? depth + 1 : 1; else if (m[0] === '</div>') { if (depth) depth--; } else if (depth) depth++;
    i = m.index + m[0].length;
  }
  outside += html.slice(i);
  const w = t => unesc(t.replace(/<[^>]*>/g, ' ')).split(/\s+/).filter(x => /[A-Za-z]/.test(x)).length;
  return [w(inside), w(outside)];
}
const aimEsc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
const median = a => { const s = a.slice().sort((x, y) => x - y), n = s.length; return n ? (n % 2 ? s[n >> 1] : (s[n / 2 - 1] + s[n / 2]) / 2) : 0; };

/* ---------- source rules ---------- */
check(/const AIM_LIVE = true;/.test(SRC), 'AIM_LIVE is on (launched 2026-11-30)');
check(!/\(\?<[=!]/.test(SRC), 'company_ai.js must not use regex lookbehind (older Safari cannot parse it)');
const hexJs = (SRC.match(/#[0-9a-fA-F]{6}\b|#[0-9a-fA-F]{3}\b/g) || []).filter(h => !SRC.includes(`, ${h})`));
check(!hexJs.length, `company_ai.js: hard-coded colours outside a var(--token, fallback): ${hexJs.join(' ')}`);
const hexCss = CSS.replace(/\/\*[\s\S]*?\*\//g, '').match(/#[0-9a-fA-F]{3,6}\b/g) || [];
check(!hexCss.length, `company_ai.css: hard-coded colours (use the site tokens): ${hexCss.join(' ')}`);
check(!/^(?!\s*(\/\*|\.aim-|#cv-aim|\.cv-subnav|@media|\}|$|\s)).+\{/m.test(CSS.replace(/\/\*[\s\S]*?\*\//g, '')), 'company_ai.css: every rule is scoped (aim-, #cv-aim or the sub-nav button)');

const D = loadData();
if (!D) {
  console.log('company_ai_render: SKIP (no labs.json; run pipeline/build_labs.py)');
  process.exit(0);
}

/* ---------- the covered map and helpers ---------- */
const cx = makeCtx({ dev: true });
const A = cx.__aim;
check(JSON.stringify(A.AIM_COVERED.slice().sort()) === JSON.stringify(Object.keys(D.covered).sort()), `AIM_COVERED (${A.AIM_COVERED}) must equal labs.json covered (${Object.keys(D.covered)})`);
check(JSON.stringify(Object.entries(A.AIM_LAB_OF).sort()) === JSON.stringify(Object.entries(D.covered).sort()), 'AIM_LAB_OF must equal labs.json covered');
D.labs.forEach(L => check(!!A.AIM_COL[L.id], `lab ${L.id} has no colour token`));
check(A.aimParent(D, 'openai') === 'MSFT', 'OpenAI rows open MSFT (its covered parent)');
check(A.aimParent(D, 'anthropic') === 'ANT', 'Anthropic rows open ANT');
check(A.aimParent(D, 'deepseek') === null, 'DeepSeek has no listed parent');
check(A.aimLabOf(D, 'GOOG') === 'google' && A.aimLabOf(D, '9988.HK') === 'alibaba' && A.aimLabOf(D, 'NVDA') === null, 'aliases map to their lab; NVDA has none');
/* the JS date maths = the pipeline's: every model change in a tier sits on the series at d2y(launch date) */
let nDate = 0;
D.gen_changes.forEach(g => {
  const pts = ((D.series[g.lab] || {})[g.tier] || []).filter(p => p[2] === g.to);
  const y = A.aimD2y(g.date);
  if (!pts.length || y === null) return;
  nDate++;
  check(pts.some(p => Math.abs(p[0] - y) < 0.002), `aimD2y(${g.date}) = ${y.toFixed(3)} is not on the ${g.lab}/${g.tier} series for ${g.to} (${pts.map(p => p[0]).join(', ')})`);
});
check(nDate >= 20, `the date check reached only ${nDate} model changes`);
check(A.aimUsd(8) === '$8' && A.aimUsd(0.3) === '$0.30' && A.aimUsd(16.435) === '$16.4' && A.aimUsd(0.0006) === '$0.0006' && A.aimUsd(262.5) === '$263', 'aimUsd formats');
check(A.aimPct(-90) === '−90%' && A.aimPct(60) === '+60%' && A.aimPct(0) === '0%', 'aimPct formats');

/* ---------- every page for every covered symbol ---------- */
const NEED = {
  prices: ['aim-s-two', 'aim-s-steps', 'aim-mx-co-lineup', 'aim-s-events'],
  plans: ['aim-s-ladder', 'aim-s-value', 'aim-s-limits'],
  cap: ['aim-s-scatter', 'aim-s-captbl', 'aim-s-gap'],
  econ: ['aim-s-econ', 'aim-s-share'],
  outlook: ['aim-s-ochart', 'aim-s-pertask', 'aim-s-studies', 'aim-s-hw', 'aim-s-demand'],
};
const SYMS = ['ANT', 'GOOGL', 'GOOG', 'META', 'SPCX', 'MSFT', 'AMZN', 'BABA', '9988.HK', '2513.HK', '0100.HK'];
const BRIEF = ['ANT', 'GOOGL', 'META', 'SPCX', 'MSFT'];
const shares = [], perPage = {};
let nPages = 0, nCharts = 0;
A.AIM.D = D;
for (const sym of SYMS) {
  for (const [pg] of A.AIM_PAGES) {
    A.AIM.pg = pg;
    const html = A.aimPageHtml(sym, D), label = `${sym} ${pg}`;
    nPages++;
    scan(html, label);
    check(/class="aim-body/.test(html), `${label}: no page body`);
    check((html.match(/class="aim-tap aim-tile|class="aim-tap aim-nx aim-tile/g) || []).length === 6, `${label}: the header needs six tiles`);
    check((html.match(/data-aim-pgb="/g) || []).length === 5, `${label}: the chip line needs five pages`);
    check(new RegExp(`data-aim-page="${pg}"`).test(html), `${label}: painted another page`);
    const lab = D.covered[sym];
    NEED[pg].forEach(id => {
      if (id === 'aim-s-steps' && !Object.keys(D.series[lab] || {}).length) return;
      if (id === 'aim-s-events' && !Object.values(D.series[lab] || {}).some(a => a.length > 1)) return;
      if (/aim-s-(ladder|value|limits)/.test(id) && !D.plans.some(p => p.lab === lab)) return;
      if (id === 'aim-s-limits' && !D.plans.some(p => p.lab === lab)) return;
      check(html.includes(`id="${id}"`), `${label}: missing section ${id}`);
    });
    if (sym === 'MSFT' || sym === 'AMZN') check(/class="aim-cover"/.test(html) && html.includes(sym === 'MSFT' ? 'OpenAI' : 'Anthropic'), `${label}: must say whose models these are`);
    if (pg === 'econ') check(html.includes('private — press and counterparties’ filings'), `${label}: the OpenAI row reads private — press and counterparties' filings`);
    if (pg === 'econ') { const nm = aimEsc((D.labs.find(l => l.id === lab) || {}).name || lab), first = (html.match(/<tbody><tr[^>]*>[\s\S]*?<\/tr>/) || [''])[0]; check(/^<tbody><tr class="me">/.test(first) && first.includes(nm), `${label}: this lab's row first and tinted`); }
    Object.values(A.AIM.charts).forEach(ns => Object.entries(ns).forEach(([id, sp]) => {
      [343, 1180].forEach(W => {
        const svg = A.aimSvg(sp, W);
        nCharts++;
        const i = svg.search(BAD);
        check(i < 0, `${label}: chart ${id} at ${W}px has ${(svg.match(BAD) || [''])[0]} near "${svg.slice(Math.max(0, i - 80), i + 30)}"`);
        check(!svg || /^<svg /.test(svg), `${label}: chart ${id} is not an svg`);
      });
    }));
    if (BRIEF.includes(sym)) {
      const [ins, out] = splitX(html);
      const sh = ins / Math.max(1, ins + out);
      shares.push(sh);
      (perPage[pg] = perPage[pg] || []).push(sh);
    }
  }
}
const med = median(shares);
check(med >= 0.3, `pictures first: the median share of words behind taps on the five brief companies' pages should be ≥ 30%, got ${Math.round(med * 100)}%`);

/* ---------- uncovered, failed load, degraded file ---------- */
const none = A.aimPageHtml('NVDA', D);
scan(none, 'NVDA');
check(/has no AI lab on this page/.test(none) && /data-cvboard="tokens"/.test(none) && /data-aim-go="ANT"/.test(none), 'NVDA: the not-covered note links the covered parents and the boards');
check(/could not be loaded/.test(A.aimPageHtml('ANT', null)), 'a failed load says so');
const X = degrade(D);
for (const [pg] of A.AIM_PAGES) { A.AIM.pg = pg; ['ANT', 'MSFT', '0100.HK'].forEach(s => scan(A.aimPageHtml(s, X), `degraded ${s} ${pg}`)); }
scan(A.aimBoardTokensHtml(X, null), 'degraded tokens board');
scan(A.aimBoardPlansHtml(X, { symbol: 'ANT' }), 'degraded plans board');

/* ---------- the boards ---------- */
for (const S of [null, { symbol: 'ANT' }, { symbol: 'NVDA' }, { symbol: 'MSFT' }]) {
  const lb = S ? S.symbol : 'none';
  const t = A.aimBoardTokensHtml(D, S), p = A.aimBoardPlansHtml(D, S);
  scan(t, `tokens board ${lb}`);
  scan(p, `plans board ${lb}`);
  ['aim-s-two', 'aim-s-fall', 'aim-s-decline', 'aim-mx-b-lineup'].forEach(id => check(t.includes(`id="${id}"`), `tokens board ${lb}: missing ${id}`));
  ['aim-mx-b-plans', 'aim-s-pev'].forEach(id => check(p.includes(`id="${id}"`), `plans board ${lb}: missing ${id}`));
  const tinted = /<tr class="me/.test(t);
  check(S && D.covered[S.symbol] ? tinted : !tinted, `tokens board ${lb}: ${S && D.covered[S.symbol] ? 'the open company’s lab is tinted' : 'nothing is tinted'}`);
  check(/data-aim-go="MSFT"[^>]*data-aim-gopg="prices"/.test(t), `tokens board ${lb}: an OpenAI row opens MSFT on AI models`);
  check(/data-aim-go="ANT"[^>]*data-aim-gopg="plans"/.test(p), `plans board ${lb}: an Anthropic row opens ANT on AI models ▸ Plans`);
}
check(/Show all \d+/.test(A.aimBoardTokensHtml(D, null)), 'the tokens board shows 40 rows, then "Show all"');
/* every column sorted both ways and filtered by its first tick box (or a text query), on both matrices */
const lineupRows = D.lineup_now, planRows = A.aimPlanRows(D);
for (const [id, cols, rows] of [['t-lineup', A.aimLineupCols(D, true), lineupRows], ['t-plans', A.aimPlanCols(D, planRows), planRows], ['t-co', A.aimLineupCols(D, false), lineupRows.filter(r => r.lab === 'anthropic')]]) {
  const C = A.aimMxState(id);
  for (const c of cols) {
    for (const sd of [1, -1]) {
      C.sort = c.k; C.sd = sd; C.f = {}; C.menu = c.k;
      const h = A.aimMxHtml(id, { cols, rows, unit: 'rows', limit: 40, go: r => A.aimParent(D, r.lab) });
      scan(h, `${id} sorted by ${c.k} ${sd}`);
      check(/class="aim-cm"/.test(h), `${id}: the ${c.k} menu did not open`);
      check(c.kind === 'text' ? /data-aim-q=/.test(h) : /data-aim-tick=/.test(h), `${id}: the ${c.k} menu has no ${c.kind === 'text' ? 'search box' : 'tick boxes'}`);
    }
    const tick = (A.aimMxHtml(id, { cols, rows, unit: 'rows' }).match(new RegExp(`data-aim-tick="${id}:${c.k}" value="([^"]*)"`)) || [])[1];
    C.sort = null; C.menu = null;
    C.f = c.kind === 'text' ? { [c.k]: { q: 'a' } } : tick !== undefined ? { [c.k]: [unesc(tick)] } : {};
    const h = A.aimMxHtml(id, { cols, rows, unit: 'rows' });
    scan(h, `${id} filtered on ${c.k}`);
    if (c.kind !== 'text' && tick !== undefined) check(/data-aim-unf=/.test(h), `${id}: the ${c.k} filter shows no pill`);
  }
  C.f = {}; C.sort = null; C.menu = null;
}

/* ---------- the CV_BOARDS contract ---------- */
const reg = cx.window.CV_BOARDS || [];
const bt = reg.find(b => b.id === 'tokens'), bp = reg.find(b => b.id === 'aiplans');
check(bt && bt.order === 80 && bt.label === 'Token prices' && typeof bt.render === 'function' && typeof bt.redraw === 'function', 'CV_BOARDS: Token prices (order 80, render + redraw)');
check(bp && bp.order === 85 && bp.label === 'AI plans' && typeof bp.render === 'function', 'CV_BOARDS: AI plans (order 85)');
const live = makeCtx({ dev: false, gated: true });
check(!(live.window.CV_BOARDS || []).some(b => b.id === 'tokens' || b.id === 'aiplans'), 'while AIM_LIVE is false and not in preview, no board is registered');
const viaHash = makeCtx({ dev: false, hash: '#company=ANT&sec=ai&dev=1', gated: true });
check((viaHash.window.CV_BOARDS || []).some(b => b.id === 'tokens'), '#…&dev=1 turns the preview on');
const fakeEl = () => ({ innerHTML: '', dataset: {}, isConnected: true, addEventListener() {}, querySelectorAll: () => [], querySelector: () => null });
async function contract() {
  const ok = makeCtx({ dev: true, fetch: () => Promise.resolve({ ok: true, json: () => Promise.resolve(JSON.parse(JSON.stringify(D))) }) });
  const b = ok.window.CV_BOARDS.find(x => x.id === 'tokens');
  check(b.count() === '', 'a board chip never fetches: no count before the file is in');
  const el = fakeEl();
  b.render(el, { symbol: 'ANT' });
  check(/cv-skel/.test(el.innerHTML), 'render(el, S): a skeleton while labs.json loads');
  await ok.__aim.AIM.P;
  await new Promise(r => setImmediate(r));
  check(/class="aim-brd/.test(el.innerHTML) && /id="aim-mx-b-lineup"/.test(el.innerHTML), 'render(el, S): the board lands in the div it was handed');
  check(b.count() === String(D.lineup_now.length), 'the Token prices chip counts the live models once the file is in');
  b.redraw();
  const p = ok.window.CV_BOARDS.find(x => x.id === 'aiplans'), el2 = fakeEl();
  p.render(el2, null);                                 // file already in: painted at once
  check(/id="aim-mx-b-plans"/.test(el2.innerHTML), 'render(el, null): AI plans paints at once when the file is in');
  const bad = makeCtx({ dev: true, fetch: () => Promise.resolve({ ok: false, json: () => Promise.resolve(null) }) });
  const el3 = fakeEl();
  bad.window.CV_BOARDS.find(x => x.id === 'tokens').render(el3, null);
  await bad.__aim.AIM.P;
  await new Promise(r => setImmediate(r));
  check(/could not be loaded/.test(el3.innerHTML), 'render(el, S) after a failed load says so');
  ok.__aim.aimRender({ symbol: 'ANT' });               // no DOM: must not throw
  ok.__aim.aimRedraw();
}

contract().then(() => {
  check(!errors.length, `console.error during renders: ${errors.slice(0, 3).join(' | ')}`);
  const pct = a => `${Math.round(median(a) * 100)}%`;
  console.log(`company_ai_render: ${nPages} pages, ${nCharts} chart draws; words behind taps — median ${Math.round(med * 100)}% (${Object.entries(perPage).map(([k, a]) => `${k} ${pct(a)}`).join(' · ')})`);
  if (fails.length) {
    console.log(`company_ai_render: FAIL (${fails.length})`);
    fails.slice(0, 40).forEach(f => console.log('  - ' + f));
    process.exit(1);
  }
  console.log('company_ai_render: PASS');
}).catch(e => { console.log('company_ai_render: FAIL (threw) ' + (e && e.stack)); process.exit(1); });
