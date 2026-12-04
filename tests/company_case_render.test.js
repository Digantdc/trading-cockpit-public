/* Render suite for Competitor Analysis ▸ Case (web/company_case.js), brief state/briefs/case-tab.md.

   Loads the module in a bare node VM (no DOM, no network) with the BUILT case file — CASE_JSON (the python test builds
   one in a temp dir), else web/data/case/ANT.json — and checks:
     1. the browser math equals pipeline/build_case.py --grid on every assumption choice (return × exit multiple ×
        FCF margin × shares × year = 192 for ANT): EV, free cash, revenue, years, fully diluted count, growth, the three
        reads and the verdict sentence, character for character (CASE_GRID = a grid file, else python3 is run here);
     2. every page renders from the built file without throwing, at the defaults and at every single chip choice, with
        no undefined / NaN / Infinity / [object Object], external links rel="noopener", no valuation language, and the
        blocks each page promises (Bear → Bull leads the columns with the end-2027 case date, then the horizon);
     3. >= 30% of the tab's words sit behind taps (.case-tx bodies and folds), counted once for the header and notes;
     4. a degraded file (no peers, no optional blocks) drops those pages and still renders; a failed load says so;
     5. the show/hide contract: hidden unless CASE_LIVE or dev mode; index.json alone on a company open; the case file
        only when the tab shows; an uncovered company on &sec=case falls back to Overview; a deep link with &cpg= opens
        that page; the page and assumption chips repaint and are remembered for the visit.

     node tests/company_case_render.test.js          # exit 0 = pass, prints "company_case_render: PASS" */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const cp = require('child_process');

const ROOT = path.resolve(__dirname, '..');
const SRC = fs.readFileSync(path.join(ROOT, 'web', 'company_case.js'), 'utf8');
const BAD = /undefined|NaN|\[object Object\]|Infinity/;
const BANNED = /fair value|price target|target price|\bupside\b|consensus|intrinsic value/i;
const fails = [];
const errors = [];
const check = (ok, msg) => { if (!ok) fails.push(msg); };
const close = (a, b, rel) => (a == null && b == null) || (typeof a === 'number' && typeof b === 'number' && Math.abs(a - b) <= rel * Math.max(1, Math.abs(a), Math.abs(b)));

function makeCtx(opt) {
  const o = opt || {};
  const timers = [], fetched = [], replaced = [];
  const ss = { _m: {}, getItem(k) { return this._m[k] === undefined ? null : this._m[k]; }, setItem(k, v) { this._m[k] = String(v); } };
  const ls = { _m: Object.assign({}, o.ls || {}), getItem(k) { return this._m[k] === undefined ? null : this._m[k]; }, setItem(k, v) { this._m[k] = String(v); } };
  const box = o.box || null, btns = o.btns || [];
  const ctx = {
    console: { log: () => {}, warn: () => {}, error: (...a) => errors.push(a.map(x => (x && x.stack) || String(x)).join(' ')) },
    Map, Set, Promise, JSON, Math, Date, Number, String, Array, Object, RegExp, isFinite, parseFloat, parseInt, encodeURIComponent,
    setTimeout: fn => { timers.push(fn); return timers.length; }, clearTimeout: () => {},
    localStorage: ls, sessionStorage: ss,
    document: { addEventListener() {}, querySelectorAll: sel => (/data-cvsec="case"/.test(sel) ? btns : []), querySelector: () => null, getElementById: id => (id === 'cv-case' ? box : null) },
    location: Object.assign({ hostname: '127.0.0.1', search: '', href: 'http://127.0.0.1:8799/', hash: '' }, o.location || {}),
    history: { state: null, replaceState(s, t, h) { replaced.push(h); ctx.location.hash = h; } },
    fetch: o.fetch ? (u, x) => { fetched.push(u); return o.fetch(u, x); } : undefined,
  };
  if (o.CV) { ctx.CV = o.CV; ctx.cvSetSec = id => { (o.secCalls || []).push(id); ctx.CV.sec = id; }; }
  if (o.boot) ctx.CV_BOOT_HASH = o.boot;            // index.html's inline boot script: the hash before company.js rewrites it
  ctx.window = ctx;
  vm.createContext(ctx);
  vm.runInContext((o.gated ? SRC.replace(/const CASE_LIVE = (true|false);/, 'const CASE_LIVE = false;') : SRC) + `\n;globalThis.__case = { CASE, casePageHtml, casePages, caseImplied, caseReads, caseVerdict, caseCalc, caseCross, caseMiLabel,
    caseRender, caseRedraw, caseClick, caseMoney0, casePct0, caseRnd, caseFd, CASE_YEAR, CASE_LIVE };`, ctx, { filename: 'company_case.js' });
  return { ctx, C: ctx.__case, timers, fetched, replaced, ss, ls };
}

function loadJson(env, dflt) {
  const p = process.env[env] || dflt;
  return p && fs.existsSync(p) ? JSON.parse(fs.readFileSync(p, 'utf8')) : null;
}
function gridFor(file) {
  if (process.env.CASE_GRID && fs.existsSync(process.env.CASE_GRID)) return JSON.parse(fs.readFileSync(process.env.CASE_GRID, 'utf8'));
  const r = cp.spawnSync('python3', [path.join(ROOT, 'pipeline', 'build_case.py'), '--grid', file], { encoding: 'utf8', timeout: 60000 });
  if (r.status !== 0) { fails.push(`--grid failed: ${r.stderr}`); return []; }
  return JSON.parse(r.stdout);
}

function links(html, label) {
  const ext = html.match(/<a [^>]*href="https?:[^"]*"[^>]*>/g) || [];
  ext.forEach(a => check(/rel="noopener"/.test(a) && /target="_blank"/.test(a), `${label}: external link without target/rel: ${a.slice(0, 90)}`));
  check(!/href="(?:javascript|http):/i.test(html), `${label}: an unsafe link leaked into the page`);
}
function scan(html, label) {
  const i = html.search(BAD);
  check(i < 0, `${label}: bad token near "${html.slice(Math.max(0, i - 90), i + 40)}"`);
  const j = html.search(/=""[^\s>\/]|="[^"]*"[^\s>\/]/);                 // an attribute glued to the next one (x=""1.2" …)
  check(j < 0, `${label}: malformed attribute near "${html.slice(Math.max(0, j - 60), j + 40)}"`);
  const t = html.replace(/<[^>]+>/g, ' ');
  check(!BANNED.test(t.replace(/sit at fair value|at fair value|fair value markups|Fair-value/gi, '')), `${label}: valuation language: ${(t.match(BANNED) || [''])[0]}`);
  links(html, label);
}
const count = (h, re) => (h.match(re) || []).length;

/* words in .case-tx bodies and inside <details> (not its summary) vs everything else */
function words(html) {
  const re = /<(\/?)([a-zA-Z][\w-]*)((?:[^>"']|"[^"]*"|'[^']*')*?)(\/?)>|([^<]+)/g;
  const VOID = new Set(['br', 'img', 'input', 'hr', 'meta', 'link', 'wbr', 'line', 'circle', 'rect', 'polyline', 'polygon', 'path']);
  const st = [];
  let vis = 0, hid = 0, m;
  while ((m = re.exec(html))) {
    if (m[5] != null) {
      const n = (m[5].replace(/&[a-z#0-9]+;/gi, ' ').match(/[A-Za-z0-9$%−+~≈]\S*/g) || []).length;
      if (st.some(e => e.h)) hid += n; else vis += n;
      continue;
    }
    const tag = m[2].toLowerCase();
    if (m[1] === '/') { for (let i = st.length - 1; i >= 0; i--) if (st[i].t === tag) { st.length = i; break; } continue; }
    if (m[4] === '/' || VOID.has(tag)) continue;
    const cls = (/class="([^"]*)"/.exec(m[3] || '') || [])[1] || '', par = st[st.length - 1];
    st.push({ t: tag, h: /(^|\s)case-tx(\s|$)/.test(cls) || !!(par && par.t === 'details' && tag !== 'summary') });
  }
  return { vis, hid };
}
function pieces(html) {                            // header (once) · the page body · the notes (once)
  const a = html.indexOf('<div class="case-page"'), b = html.indexOf('<details class="cv-more case-fold case-notes"');
  return { head: html.slice(0, a), page: html.slice(a, b), notes: html.slice(b) };
}

/* ---- 1. the browser math against python on the whole grid ---- */
function mathGrid(D, file) {
  const { C } = makeCtx();
  const G = gridFor(file), L = D.live;
  check(G.length === 192, `grid has ${G.length} entries, want 192 (3 returns × 4 multiples × 4 margins × 2 share counts × 2 years)`);
  let n = 0;
  for (const g of G) {
    const imp = C.caseImplied(D, L.price, L.date, g.r, g.exit_mult, g.fcf_margin, g.shares, g.year), rd = C.caseReads(D, imp);
    const tag = `grid r=${g.r} m=${g.exit_mult} f=${g.fcf_margin} sh=${g.shares} y=${g.year}`;
    ['ev', 'fcf', 'rev', 't', 'fd_shares', 'cagr'].forEach(k => check(close(imp[k], g[k], 1e-9), `${tag}: ${k} js ${imp[k]} vs py ${g[k]}`));
    check(imp.year === g.year, `${tag}: year ${imp.year}`);
    check(JSON.stringify(rd.map(x => [x.id, x.gap, x.read])) === JSON.stringify(g.reads.map(x => [x[0], x[1] == null ? null : +x[1], x[2]])), `${tag}: reads js ${JSON.stringify(rd)} vs py ${JSON.stringify(g.reads)}`);
    const v = C.caseVerdict(D, L.price, imp, rd);
    check(v === g.verdict, `${tag}: verdict\n  js ${v}\n  py ${g.verdict}`);
    n++;
  }
  check(n > 0, 'no grid entries compared');
  // the defaults reproduce the built live block, and end-2027 reproduces live.case_date
  const dfl = D.implied.defaults, d0 = C.caseCalc(D, { r: dfl.r, m: dfl.exit_mult, f: dfl.fcf_margin, sh: dfl.shares, y: dfl.year });
  check(d0.verdict === L.verdict, `default verdict js "${d0.verdict}" vs live "${L.verdict}"`);
  if (L.case_date) {
    const d7 = C.caseCalc(D, { r: dfl.r, m: dfl.exit_mult, f: dfl.fcf_margin, sh: dfl.shares, y: L.case_date.year });
    check(d7.verdict === L.case_date.verdict, `end-${L.case_date.year} verdict js "${d7.verdict}" vs live "${L.case_date.verdict}"`);
    check(d7.rd.every(x => x.read === 'Demanding') && /Every case reads Demanding at end-2027: the price is a bet on 2028-30, when the compute book is filled\.$/.test(d7.verdict), 'end-2027: every case must read Demanding, said plainly');
  }
  check(C.caseMoney0(1434.4) === '$1.4T' && C.caseMoney0(-163.8) === '−$164B' && C.casePct0(-34, true) === '−34%' && C.caseRnd(2.5) === 3 && C.caseRnd(-34.5) === -34, 'number formats differ from build_case');
}

/* ---- 2 + 3. every page, every chip ---- */
const PAGE_BLOCKS = {
  bull: ['free cash the price needs', 'Revenue paths', 'data-case-chart="rev"', 'Case date: end-2027', 'Horizon (compute book runs to 2030+)', 'Levers pulled', 'What must be true', 'How it is lost', 'Dates to watch', 'class="case-nlm"'],
  unit: ['Gross margin', '85.5%', 'Where each $1 of revenue goes', 'data-case-chart="qtr"', 'Operating numbers', 'Consumption vs subscriptions', 'Customers paying $100k+', 'Quarter by quarter'],
  commit: ['committed', 'Who it is signed with', 'data-cvgo="MSFT"', 'The compute book, by year', 'data-case-chart="book"', 'Exit windows', 'Revenue the book needs', 'data-case-rn="cash:200"', 'payment table'],
  gaps: ['gaps in the statements and balance sheet', 'Validity →', 'Severity ↑', 'By category'],
  claims: ["Checked against the final prospectus; the write-up's Valuation section was paywalled and not read.", 'class="case-sbar"', 'data-case-cf=""'],
  peers: ['data-case-chart="race"', 'data-case-chart="menlo"', 'data-case-chart="pval"', 'Run-rate race', 'Enterprise API share'],
};
function renderAll(D, label) {
  const { C } = makeCtx();
  C.CASE.D[D.s] = D;
  C.CASE.today = '2026-11-30';
  const pages = C.casePages(D).map(p => p[0]);
  if (label === 'live') check(pages.join(',') === 'bull,unit,commit,gaps,claims,peers', `${label}: pages ${pages.join(',')}`);
  let head = null, notes = null, vis = 0, hid = 0;
  const per = [];
  for (const pg of pages) {
    C.CASE.pg = pg;
    const before = errors.length, lab = `${label} ${pg}`;
    let html = '';
    try { html = C.casePageHtml(D.s, D); } catch (e) { fails.push(`${lab}: threw ${e.stack}`); continue; }
    check(errors.length === before, `${lab}: console.error during render: ${errors.slice(before).join(' | ').slice(0, 300)}`);
    scan(html, lab);
    check(html.includes(`data-case-page="${pg}"`), `${lab}: the page asked for is not the one drawn`);
    check(count(html, /class="case-tile case-tile-/g) === (label === 'live' ? 6 : count(html, /class="case-tile case-tile-/g)) && html.includes('class="case-verdict"'), `${lab}: verdict + six tiles`);
    check(count(html, /class="case-asg"/g) >= 5 && html.includes('data-case-as="y:2027"') === !!(D.implied.choices.year || []).includes(2027), `${lab}: the Assumptions strip (with the Year chip)`);
    check(count(html, /data-case-pg="/g) === pages.length, `${lab}: ${count(html, /data-case-pg="/g)} page chips for ${pages.length} pages`);
    check(html.includes('Notes &amp; sources'), `${lab}: Notes & sources fold missing`);
    if (label === 'live') {
      (PAGE_BLOCKS[pg] || []).forEach(t => check(html.includes(t), `${lab}: missing "${t}"`));
      check(html.includes(`<p class="case-verdict">${D.live.verdict.replace(/&/g, '&amp;')}</p>`), `${lab}: the verdict is not the built sentence`);
    }
    if (pg === 'gaps') check(count(html, /data-case-gap="/g) === (D.gaps || []).length, `${lab}: ${count(html, /data-case-gap="/g)} grid dots for ${(D.gaps || []).length} gaps`);
    if (pg === 'claims') check(count(html, /<div class="case-clr"><span class="case-clt">/g) === D.claims.claims.length, `${lab}: claim rows`);
    if (pg === 'peers') {
      check(count(html, /<div class="case-pr"><div class="case-pk">/g) === D.peers.rows.length, `${lab}: peer rows`);
      check(html.includes(D.peers.note.replace(/&/g, '&amp;').replace(/'/g, '&#39;')), `${lab}: the header line is not peers.note`);
      check(count(html, /class="case-psb"/g) >= 6, `${lab}: too few pair bars`);
      check(/passes ~[A-Z][a-z]{2} 20\d\d/.test(html), `${lab}: the run-rate crossover is not labelled`);
    }
    const P = pieces(html);
    if (head === null) { head = words(P.head); notes = words(P.notes); }
    const w = words(P.page);
    vis += w.vis; hid += w.hid;
    per.push(`${pg} ${Math.round(w.hid / ((w.vis + w.hid) || 1) * 100)}%`);
  }
  if (head) {
    const V = vis + head.vis + notes.vis, H = hid + head.hid + notes.hid, share = H / ((V + H) || 1);
    check(share >= 0.30, `${label}: only ${Math.round(share * 100)}% of words behind taps (${per.join(', ')})`);
    if (label === 'live') console.log(`  words behind taps: ${Math.round(share * 100)}% of ${V + H} (${per.join(', ')}; header ${head.hid}/${head.vis + head.hid}, notes ${notes.hid}/${notes.vis + notes.hid})`);
  }
  // every single chip choice renders (and the end-2027 Year chip shows the plain Demanding sentence)
  const ch = D.implied.choices, dfl = D.implied.defaults;
  const base = { r: dfl.r, m: dfl.exit_mult, f: dfl.fcf_margin, sh: dfl.shares, y: dfl.year };
  const picks = [].concat(ch.r.map(v => ({ r: v })), ch.exit_mult.map(v => ({ m: v })), ch.fcf_margin.map(v => ({ f: v })), ch.shares.map(v => ({ sh: v })), (ch.year || []).map(v => ({ y: v })));
  C.CASE.pg = 'bull';
  for (const p of picks) {
    const a = Object.assign({}, base, p), lab = `${label} pick ${JSON.stringify(p)}`;
    C.CASE.as[D.s] = a;
    let html = '';
    try { html = C.casePageHtml(D.s, D); } catch (e) { fails.push(`${lab}: threw ${e.stack}`); continue; }
    scan(html, lab);
    const k = Object.keys(p)[0];
    check(html.includes(`data-case-as="${k}:${p[k]}" data-tip`) && new RegExp(`case-asc on" aria-pressed="true" data-case-as="${k}:${String(p[k]).replace('.', '\\.')}"`).test(html), `${lab}: the chip is not lit`);
    if (p.y === 2027 && label === 'live') {
      check(html.includes('Every case reads Demanding at end-2027: the price is a bet on 2028-30, when the compute book is filled.'), `${lab}: the plain end-2027 sentence is missing`);
      check(html.includes('class="case-cd on"'), `${lab}: the case-date block is not the one lit`);
    }
  }
  delete C.CASE.as[D.s];
  // a claims filter and the revenue-needed chips repaint with the right rows
  if (D.claims) {
    C.CASE.pg = 'claims';
    C.CASE.cf = 'misread';
    const hc = C.casePageHtml(D.s, D);
    check(count(hc, /<div class="case-clr"><span class="case-clt">/g) === D.claims.claims.filter(c => c.status === 'misread').length, `${label}: the misread filter shows the wrong rows`);
    C.CASE.cf = '';
  }
  if (D.commitments) {
    C.CASE.pg = 'commit';
    C.CASE.rn = { cash: 0, cost: 0.25 };
    const book = D.commitments.annual.total.reduce((s, v) => s + v, 0), hn = C.casePageHtml(D.s, D);
    check(hn.includes(`<b>$${(book / 0.75).toFixed(1)}B</b>`), `${label}: revenue needed at $0 cash / 25% is not ${(book / 0.75).toFixed(1)}`);
    C.CASE.rn = { cash: 200, cost: 0.30 };
  }
  check(C.casePageHtml(D.s, null).includes('could not be loaded'), `${label}: failed-load message missing`);
}

function degrade(D) {
  const X = JSON.parse(JSON.stringify(D));
  delete X.peers; delete X.unit_econ; delete X.gaps; delete X.claims; delete X.capacity_implied; delete X.must; delete X.kill; delete X.watch;
  delete X.commitments; delete X.sources; delete X.basis;
  X.scenarios.cases.forEach(c => { delete c.story; delete c.levers; delete c.cash_end_2030; delete c.rr_dec30; });
  X.live = Object.assign({}, X.live, { src: 'ref' });
  delete X.live.mcap_tv;
  return X;
}

/* ---- 5. show / hide, fetch on show, fallback, deep link, chips ---- */
async function contract(D, IDX) {
  const tick = () => new Promise(r => setImmediate(r));
  const resp = u => Promise.resolve({ ok: true, json: () => Promise.resolve(/index\.json$/.test(u) ? IDX : D) });
  const mkBox = () => {
    const b = { innerHTML: '', dataset: {}, offsetParent: {}, addEventListener() {}, querySelectorAll: () => [] };
    b.querySelector = sel => (sel === '.case-root' && b.innerHTML.includes('class="case-root') ? {} : sel === '.cv-skel' && b.innerHTML.includes('cv-skel') ? {} : null);
    return b;
  };
  const mkBtn = () => ({ hidden: true, classList: { s: new Set(), toggle(c, on) { if (on) this.s.add(c); else this.s.delete(c); }, contains(c) { return this.s.has(c); } } });
  { // not live, no dev flag: hidden, nothing fetched, &sec=case falls back to Overview
    const btn = mkBtn(), secCalls = [], CV = { sec: 'case' };
    const T = makeCtx({ box: mkBox(), btns: [btn], fetch: resp, CV, secCalls, gated: true });   // the not-live contract, on a gated copy
    T.C.caseRender({ symbol: 'ANT' });
    await tick();
    check(/const CASE_LIVE = true;/.test(SRC), 'CASE_LIVE is on (launched 2026-11-30)');
    check(btn.hidden === true && T.fetched.length === 0, `not live: button ${btn.hidden ? 'hidden' : 'shown'}, ${T.fetched.length} fetches`);
    T.timers.splice(0).forEach(f => f());
    check(secCalls.join() === 'overview', `not live: &sec=case did not fall back to Overview (${secCalls.join()})`);
  }
  { // dev mode on Overview: index.json only; the button shows for ANT, hides for an uncovered company
    const btn = mkBtn(), CV = { sec: 'overview' }, box = mkBox();
    const T = makeCtx({ box, btns: [btn], fetch: resp, CV, location: { href: 'http://127.0.0.1:8799/#company=ANT&dev=1', hash: '#company=ANT&dev=1' } });
    T.C.caseRender({ symbol: 'ANT' });
    await tick(); await tick();
    check(btn.hidden === false && btn.classList.contains('case-on'), 'dev: the Case button is not shown for a covered company');
    check(T.fetched.length === 1 && /case\/index\.json$/.test(T.fetched[0]), `dev on Overview: fetched ${JSON.stringify(T.fetched)} (want index.json only)`);
    check(!box.innerHTML.includes('case-root'), 'dev on Overview: painted before the tab showed');
    T.C.caseRender({ symbol: 'MSFT' });
    await tick();
    check(btn.hidden === true, 'dev: the Case button shows for an uncovered company');
    // the tab shows (cvShowPane → caseRedraw): the case file is fetched once and painted
    T.C.caseRender({ symbol: 'ANT' });
    CV.sec = 'case';
    T.C.caseRedraw();
    check(box.innerHTML.includes('Loading the case file'), 'dev: no loading state while the case file is on its way');
    await tick(); await tick(); await tick();
    check(T.fetched.filter(u => /case\/ANT\.json$/.test(u)).length === 1, `dev: case file fetched ${T.fetched.filter(u => /ANT\.json$/.test(u)).length} times`);
    check(box.innerHTML.includes('class="case-root') && box.innerHTML.includes('data-case-page="bull"'), 'dev: the tab did not paint on Bear → Bull');
    T.C.caseRedraw();
    await tick();
    check(T.fetched.length === 2, `dev: a redraw fetched again (${T.fetched.length})`);
    // chips: a page chip and an assumption chip repaint and are remembered for the visit
    const click = ds => { const el = { dataset: ds, closest: sel => (sel.split(',').some(s => { const m = /^\[data-([a-z-]+)(?:\^?="[^"]*")?\]$/.exec(s.trim()); if (!m) return false; const k = m[1].replace(/-([a-z])/g, (x, c) => c.toUpperCase()); return k in ds; }) ? el : null) }; return { target: el }; };
    T.C.caseClick(click({ casePg: 'commit' }));
    check(box.innerHTML.includes('data-case-page="commit"') && T.ss.getItem('case.pg.v1') === 'commit', 'a page chip did not repaint / was not remembered');
    T.C.caseClick(click({ caseAs: 'y:2027' }));
    check(box.innerHTML.includes('free cash in 2027') && /"y":2027/.test(T.ss.getItem('case.as.v1') || ''), 'the Year chip did not re-run the verdict / was not remembered');
    T.C.caseClick(click({ caseAs: 'reset' }));
    check(box.innerHTML.includes('free cash in 2030') && !/ANT/.test(T.ss.getItem('case.as.v1') || ''), '↺ Default did not reset');
  }
  { // a deep link #company=ANT&sec=case&cpg=commit opens that page directly; the hash keeps &cpg after the paint
    const CV = { sec: 'case' }, box = mkBox();
    const T = makeCtx({ box, btns: [mkBtn()], fetch: resp, CV, ls: { 'cv.dev': '1' }, location: { href: 'http://127.0.0.1:8799/#company=ANT&sec=case&cpg=commit', hash: '#company=ANT&sec=case&cpg=commit' } });
    T.ctx.location.hash = '#company=ANT&sec=case';                 // company.js rewrote the hash before the paint
    T.C.caseRender({ symbol: 'ANT' });
    for (let i = 0; i < 5; i++) await tick();
    check(box.innerHTML.includes('data-case-page="commit"'), 'deep link: &cpg=commit did not open Commitments');
    check(T.replaced.some(h => h === '#company=ANT&sec=case&cpg=commit'), `deep link: the hash was not given back its &cpg (${T.replaced.join(' | ')})`);
    check(T.timers.length === 0, 'deep link: a covered company must not fall back to Overview');
  }
  { // the real boot: company.js has already rewritten the hash (no dev, no cpg); index.html saved it in CV_BOOT_HASH
    const CV = { sec: 'case' }, box = mkBox();
    const T = makeCtx({ box, btns: [mkBtn()], fetch: resp, CV, boot: '#company=ANT&sec=case&cpg=gaps&dev=1', location: { href: 'http://127.0.0.1:8799/#company=ANT&sec=case', hash: '#company=ANT&sec=case' } });
    T.C.caseRender({ symbol: 'ANT' });
    for (let i = 0; i < 5; i++) await tick();
    check(T.C.CASE.dev === true && box.innerHTML.includes('data-case-page="gaps"'), 'boot hash: dev=1 / &cpg=gaps from CV_BOOT_HASH were not honoured');
  }
  { // the case file fails: a message, and the next show tries again
    let n = 0;
    const CV = { sec: 'case' }, box = mkBox();
    const T = makeCtx({ box, btns: [mkBtn()], CV, ls: { 'cv.dev': '1' }, fetch: u => { if (/ANT\.json$/.test(u)) { n++; return Promise.resolve({ ok: false }); } return resp(u); } });
    T.C.caseRender({ symbol: 'ANT' });
    for (let i = 0; i < 5; i++) await tick();
    check(box.innerHTML.includes('could not be loaded'), 'failed load: no message');
    T.C.caseRender({ symbol: 'ANT' });
    for (let i = 0; i < 5; i++) await tick();
    check(n === 2, `failed load: ${n} tries; the next show must try again`);
  }
}

(async () => {
  const file = process.env.CASE_JSON || path.join(ROOT, 'web', 'data', 'case', 'ANT.json');
  const D = loadJson('CASE_JSON', file);
  const IDX = loadJson('CASE_INDEX', path.join(ROOT, 'web', 'data', 'case', 'index.json')) || { covered: [D && D.s] };
  if (!D) { console.log('company_case_render: SKIP (no built case file; run pipeline/build_case.py)'); process.exit(0); }
  mathGrid(D, file);
  renderAll(D, 'live');
  renderAll(degrade(D), 'degraded');
  {
    const { C } = makeCtx(), X = degrade(D);
    const pg = C.casePages(X).map(p => p[0]).join(',');
    check(pg === 'bull', `degraded: pages ${pg} (want only Bear → Bull)`);
    const S = D.peers && D.peers.series && D.peers.series.run_rate;
    if (S) { const x = C.caseCross(S.a, S.b); check(x && C.caseMiLabel(x.m) === 'Apr 2026' && Math.round(x.v) === 27, `crossover ${x && C.caseMiLabel(x.m)} ${x && x.v}`); }
  }
  await contract(D, IDX);
  if (fails.length) { console.log(`company_case_render: FAIL (${fails.length})\n` + fails.slice(0, 40).join('\n')); process.exit(1); }
  console.log('company_case_render: PASS');
})().catch(e => { console.log('company_case_render: FAIL (threw)\n' + (e && e.stack)); process.exit(1); });
