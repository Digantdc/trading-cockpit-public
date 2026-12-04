/* Render suite for Competitor Analysis ▸ AI compute (web/company_compute.js).

   Loads the module in a bare node VM (no DOM, no network) and renders the page for every covered symbol, an alias
   (GOOG), an uncovered symbol and a failed load, from:
     - COMPUTE_JSON (a file the python test builds from the ledger + synthetic price rows), else web/data/compute.json,
     - a degraded copy (no live prices, no marks, empty lists) to prove nothing throws when the feeds are missing,
   once without and once with the shared infographics kit (web/infographics.js) loaded. Also renders both matrices
   under every column sort and every filter kind. Fails on a thrown render (console.error), undefined / NaN /
   Infinity / [object Object] in the HTML, an external link without rel="noopener", or a missing section.
   2026-11-28 revamp (brief state/briefs/cv-revamp.md): every covered view is a verdict card + KPI row, then this
   company only (price line, value chain, quarter, case, peers matrix, sources).
   2026-11-28 PM (addendum "one All companies tab", lane boards-compute): Unit economics · GPU prices · Who pays are the
   All companies board window.CV_BOARDS {id 'compute', label 'AI compute economics', order 60}. The company tab must
   carry none of them and no chip line, only data-cvboard="compute" links ("Build 1 GW yourself →" asks for Unit
   economics at the calculator). The board is rendered for no company, an uncovered one, every covered symbol and the
   alias, on every page, with web/compute_lab.js loaded (calculator host, GPU table, Who-pays table) and without it
   (those chips drop out): GPU prices ONE table with an inline range bar per GPU, Who pays ONE table, the open
   company's own ladder deals and capex row tinted, nothing tinted for an uncovered company. Then the contract itself:
   render(el, S) paints into the div it is handed (also after compute.json lands, and after a failed load), redraw()
   honours a pending "Build 1 GW yourself →", a chip repaints and is remembered.

     node tests/company_compute_render.test.js          # exit 0 = pass, prints "company_compute_render: PASS" */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..');
const SRC = fs.readFileSync(path.join(ROOT, 'web', 'company_compute.js'), 'utf8');
const IGSRC = fs.readFileSync(path.join(ROOT, 'web', 'infographics.js'), 'utf8');
const LABSRC = fs.readFileSync(path.join(ROOT, 'web', 'compute_lab.js'), 'utf8');
const BAD = /undefined|NaN|\[object Object\]|Infinity/;
const fails = [];
const errors = [];
const check = (ok, msg) => { if (!ok) fails.push(msg); };

function makeCtx(withIG, withLab) {
  const ctx = {
    console: { log: () => {}, warn: () => {}, error: (...a) => errors.push(a.map(x => (x && x.stack) || String(x)).join(' ')) },
    Map, Set, Promise, JSON, Math, Date, Number, String, Array, Object, RegExp, isFinite, parseFloat, parseInt, encodeURIComponent,
    setTimeout: () => 0, clearTimeout: () => {},
    localStorage: { _m: {}, getItem(k) { return this._m[k] === undefined ? null : this._m[k]; }, setItem(k, v) { this._m[k] = String(v); } },
    document: { addEventListener() {}, querySelectorAll: () => [], querySelector: () => null, getElementById: () => null, readyState: 'complete', body: {} },
    location: { hostname: 'localhost', search: '' },
    MutationObserver: class { observe() {} },
  };
  ctx.window = ctx;
  vm.createContext(ctx);
  if (withIG) vm.runInContext(IGSRC, ctx, { filename: 'infographics.js' });
  if (withLab) vm.runInContext(LABSRC, ctx, { filename: 'compute_lab.js' });
  vm.runInContext(SRC + '\n;globalThis.__aic = { aicPageHtml, aicBoardHtml, aicBoardSubs, aicBoardGo, aicClick, aicLadMe, aicChainSteps, aicKey, aicMxHtml, AIC, AIC_COVERED, AIC_BSUBS, AIC_NEO_COLS, AIC_HYP_COLS, aicRows, aicHypRows };', ctx, { filename: 'company_compute.js' });
  return ctx;
}

function loadData() {
  const p = process.env.COMPUTE_JSON || path.join(ROOT, 'web', 'data', 'compute.json');
  if (!fs.existsSync(p)) return null;
  return JSON.parse(fs.readFileSync(p, 'utf8'));
}

function degrade(D) {                              // the feeds missing: no prices, no reference marks, empty lists
  const X = JSON.parse(JSON.stringify(D));
  Object.values(X.companies || {}).forEach(c => { c.live = {}; c.calc = {}; c.chain_q = []; c.tiles = []; c.sources = [['bad link', 'javascript:alert(1)']]; });
  Object.values(X.hyper || {}).forEach(h => { h.live = {}; });
  X.nvda.live = {};
  X.marks = {};
  X.ladder = []; X.chain = []; X.unit = []; X.resale = []; X.musk = [];
  X.downloads = { page: 'javascript:alert(1)', items: [{ href: 'https://evil.example/x.pdf', label: 'Bad' }, { href: 'downloads/../secret', label: 'Bad2' }, null] };
  return X;
}

function links(html, label) {
  const ext = html.match(/<a [^>]*href="https?:[^"]*"[^>]*>/g) || [];
  ext.forEach(a => check(/rel="noopener"/.test(a), `${label}: external link without rel=noopener: ${a.slice(0, 90)}`));
  check(!/href="javascript:/i.test(html), `${label}: javascript: URL leaked into a link`);
}
function scan(html, label) {
  check(!BAD.test(html), `${label}: bad token ${(html.match(BAD) || [''])[0]} near "${html.slice(Math.max(0, html.search(BAD) - 80), html.search(BAD) + 40)}"`);
  links(html, label);
}

const count = (h, re) => (h.match(re) || []).length;
const fakeEl = () => ({ innerHTML: '', dataset: {}, isConnected: true, addEventListener() {}, querySelector: () => null, querySelectorAll: () => [] });
function fakeClick(ds) {                           // a click on an element carrying these data-* values (closest() finds only it)
  const a = { dataset: ds, closest: sel => (/data-cvboard/.test(sel) && ds.cvboard ? a : null) };
  return { target: a, preventDefault() {}, stopPropagation() {} };
}
const INDUSTRY = ['The price ladder', '1 MW for a year', 'What a GPU costs', 'Who pays for it', 'Renting from a neocloud', 'id="aic-lab"', 'SpaceX’s revenue arithmetic'];
const CAPEX_CO = { MSFT: 'Microsoft', AMZN: 'Amazon', GOOGL: 'Alphabet', ORCL: 'Oracle', META: 'Meta' };

function renderAll(D, label, withIG, withLab) {
  const ctx = makeCtx(withIG, withLab), A = ctx.__aic;
  A.AIC.D = D;
  const syms = A.AIC_COVERED.concat(['GOOG', 'AAPL']);
  const tag = `${label}${withIG ? '+ig' : ''}${withLab ? '+lab' : ''}`;
  const dli = ((D.downloads || {}).items || []).filter(x => x && /^downloads\/[\w.-]+$/.test(String(x.href || '')));

  /* ---- the AI compute tab: this company only ---- */
  for (const s of syms) {
    const before = errors.length, lab = `${tag} ${s}`;
    let html = '';
    try { html = A.aicPageHtml(s, D); } catch (e) { fails.push(`${lab}: threw ${e.stack}`); continue; }
    check(errors.length === before, `${lab}: console.error during render: ${errors.slice(before).join(' | ').slice(0, 300)}`);
    scan(html, lab);
    if (s === 'AAPL') {
      check(/not on the AI compute page/.test(html), `${lab}: uncovered note missing`);
      check(html.includes('data-cvboard="compute"'), `${lab}: no way to the AI compute economics board`);
      continue;
    }
    const key = s === 'GOOG' ? 'GOOGL' : s;
    check(html.includes(`data-aic-key="${key}"`), `${lab}: page key missing`);
    check(html.includes('data-aic-page="co"'), `${lab}: This company not drawn`);
    check(count(html, /class="aic-verdict"/g) === 1, `${lab}: verdict card count`);
    if (label === 'live') check(html.includes('aic-kpis'), `${lab}: KPI row missing`);
    // no chip line and none of the industry-wide pages: they are the 'compute' board on All companies
    check(!html.includes('aic-subnav') && !html.includes('data-aic-sub') && !html.includes('role="tablist"'), `${lab}: the company tab still draws a chip line`);
    INDUSTRY.forEach(t => check(!html.includes(t), `${lab}: industry page "${t}" is still on the company tab`));
    check(html.includes('data-cvboard="compute" data-tip=') && html.includes('AI compute economics →'), `${lab}: the board link is missing`);
    check(html.includes('data-cvboard="compute" data-aic-bsub="unit" data-aic-jump="lab"') === !!withLab, `${lab}: "Build 1 GW yourself →" ${withLab ? 'missing' : 'drawn without the calculator'}`);
    // downloads (2026-11-24): every covered view; only same-site downloads/<file> links and a /research/<slug>/ page
    if (dli.length) {
      check(html.includes('class="aic-dl"') && html.includes('Read the full analysis'), `${lab}: downloads row missing`);
      dli.forEach(x => check(html.includes(`href="${x.href}" download="`), `${lab}: download link ${x.href} missing`));
    }
    if (label === 'degraded') check(!html.includes(' download="') && !html.includes('Read the full analysis'), `${lab}: a hostile downloads block still drew a link`);
    if (['CRWV', 'NBIS', 'IREN', 'SPCX'].includes(key)) {
      ['What the price implies', 'The four neoclouds side by side', 'Sources'].forEach(t => check(html.includes(t), `${lab}: missing "${t}"`));
      const co = D.companies[key] || {};
      if ((co.bull || []).length) check(html.includes('The case') && count(html, /<li><span class="aic-1l/g) >= co.bull.length, `${lab}: the case is not one line per point`);
      if (label === 'live') {
        ['Where a quarter’s revenue goes', 'today’s capacity', 'with growth plan', 'aic-rank', 'Price asks vs fleet delivers', 'Where it sits in the value chain', 'aic-me'].forEach(t => check(html.includes(t), `${lab}: missing "${t}"`));
        check(/(Undemanding|Fair|Demanding)/.test(html), `${lab}: no Read chip`);
      }
      // 2026-11-30 the tenants (SpaceX): both dated fees with their filings, the exit windows, the read on every count
      const ten = html.includes('Who rents it, and when they can leave');
      check(ten === !!(co.contracts && (co.calc || {}).contracts), `${lab}: tenants section ${ten}`);
      if (label === 'live' && key === 'SPCX') {
        ['$1.25B', '20 May 2026', 'SpaceX S-1 ↗', '$2.37B', '$3.1B', '18 Nov 2026', 'Anthropic 424B4 ↗', 'locked in to Jan 2027', '1 Apr–1 May', 'locked in to Mar 2027', '30 May–29 Jun',
          'locked in to 31 Dec 2026', '31 Mar', '$12–22B', '$120.5B', '>37%<', '>69%<', 'Does the bigger contract change the read?', 'What a Fair read would need', 'Delivered, counted other ways', '$20.9–28.6M', '~$30M', '~$50M'].forEach(t => check(html.includes(t), `${lab}: missing "${t}"`));
        check(count(html, /<a href="https:\/\/www\.sec\.gov[^"]*" target="_blank" rel="noopener">[^<]*(S-1|424B4) ↗<\/a>/g) === 3, `${lab}: each fee step must link to its filing`);
        check(count(html, /class="aic-nlr aic-xr"/g) === 3, `${lab}: one row per lock-in`);
      }
    } else if (key === 'NVDA') {
      check(html.includes('The four listed neoclouds') && html.includes('Chip layer'), `${lab}: missing blocks`);
      if (label === 'live') check(html.includes('Where it sits in the value chain') && html.includes('Systems per GW') && html.includes('aic-me'), `${lab}: Nvidia's slice is not highlighted`);
    } else {
      check(html.includes('The hyperscalers') && html.includes('The four listed neoclouds'), `${lab}: missing hyperscaler blocks`);
      if (label === 'live') check(html.includes('Capex 2026'), `${lab}: the hyperscaler's key number is missing`);
    }
  }
  check(A.aicPageHtml('CRWV', null).includes('could not be loaded'), `${label}: failed-load message missing`);

  /* ---- the AI compute economics board: every page, for no company, an uncovered one and every covered one ---- */
  const subs = A.aicBoardSubs(D);
  const gpuRows = ((D.gpu_prices || {}).rows || []).filter(r => r && r.name && isFinite(+r.lo) && isFinite(+r.hi));
  const capex = (D.hyper_capex || {}).capex || [];
  const fill = (D.ladder || []).length || (D.unit || []).length || (D.musk || []).length || withLab;
  check(subs.includes('unit') === !!fill && (!subs.length || subs[0] === 'unit'), `${tag}: Unit economics is not the board's first page (${subs.join(',')})`);
  check(subs.includes('gpu') === !!(withLab && gpuRows.length), `${tag}: GPU prices page ${subs.includes('gpu')} with lab ${withLab} and ${gpuRows.length} rows`);
  if (withLab && capex.length) check(subs.includes('pay'), `${tag}: Who pays page missing`);
  check(A.aicBoardHtml(null, null, 'unit').includes('could not be loaded'), `${tag}: the board's failed-load message is missing`);
  for (const s of [null, 'AAPL'].concat(A.AIC_COVERED, ['GOOG'])) {
    const key = s ? A.aicKey(s) : null;
    for (const [sub] of A.AIC_BSUBS) {
      const before = errors.length, lab = `${tag} board ${s || '(no company)'} ${sub}`;
      let html = '';
      try { html = A.aicBoardHtml(s ? { symbol: s } : null, D, sub); } catch (e) { fails.push(`${lab}: threw ${e.stack}`); continue; }
      check(errors.length === before, `${lab}: console.error during render: ${errors.slice(before).join(' | ').slice(0, 300)}`);
      scan(html, lab);
      if (!subs.length) { check(html.includes('not in this build'), `${lab}: empty board note missing`); continue; }
      const shown = subs.includes(sub) ? sub : subs[0];
      check(html.includes(`data-aic-bpage="${shown}"`) && html.includes(`data-aic-bkey="${key || ''}"`), `${lab}: page ${shown} / key ${key} not drawn`);
      ['class="aic-verdict"', 'What the price implies', 'Where a quarter’s revenue goes', 'The four neoclouds side by side', 'The hyperscalers', 'data-cvboard='].forEach(t => check(!html.includes(t), `${lab}: company block "${t}" on the board`));
      if (subs.length > 1) {
        check(count(html, /data-aic-bsub="(unit|gpu|pay)" data-tip/g) === subs.length, `${lab}: ${count(html, /data-aic-bsub="(unit|gpu|pay)" data-tip/g)} chips for ${subs.length} pages`);
        check(new RegExp(`class="cv-chip cv-chip-sm on" aria-selected="true" aria-controls="aic-bpage" data-aic-bsub="${shown}"`).test(html), `${lab}: the ${shown} chip is not the one lit`);
      } else check(!html.includes('aic-subnav'), `${lab}: a one-chip line`);
      if (dli.length) dli.forEach(x => check(html.includes(`href="${x.href}" download="`), `${lab}: download link ${x.href} missing on the board line`));
      if (label === 'degraded') check(!html.includes(' download="'), `${lab}: a hostile downloads block still drew a link`);
      if (shown === 'unit') {
        if ((D.ladder || []).length) check(html.includes('The price ladder'), `${lab}: ladder missing`);
        if ((D.unit || []).length) check(html.includes('1 MW for a year') && html.includes('Rent per MW-yr'), `${lab}: 1 MW table missing`);
        check(html.includes('id="aic-lab"') === !!withLab, `${lab}: calculator host ${html.includes('id="aic-lab"')} with lab ${withLab}`);
        check(!html.includes('What a GPU costs') && !html.includes('Who pays for it'), `${lab}: another page leaked in`);
        const mine = key ? (D.ladder || []).filter(x => x && typeof x.lo === 'number' && isFinite(x.lo) && A.aicLadMe(key, String(x.label || ''))).length : 0;
        const tinted = count(html, /class="aic-nlr aic-nl-[a-z]+ aic-me"/g);
        check(tinted === mine, `${lab}: ${tinted} ladder rows tinted for ${mine} of its own deals`);
        if (label === 'live' && ['CRWV', 'NBIS', 'IREN', 'SPCX', 'MSFT'].includes(key)) check(mine > 0, `${lab}: its own deal is not on the ladder`);
      } else if (shown === 'gpu') {
        check(html.includes('What a GPU costs'), `${lab}: GPU heading missing`);
        check(count(html, /<table class="lab-tbl lab-gpt"/g) === 1 && !html.includes('lab-wf'), `${lab}: GPU prices must be ONE table and no separate bars`);
        check(count(html, /class="lab-gb /g) === gpuRows.length, `${lab}: ${count(html, /class="lab-gb /g)} range bars for ${gpuRows.length} GPUs`);
        check(count(html, /data-lab-gsort="/g) >= 5, `${lab}: GPU columns do not sort`);
      } else if (shown === 'pay') {
        if (withLab && capex.length) {
          check(html.includes('Who pays for it') && count(html, /<table class="lab-tbl lab-hc"/g) === 1 && !html.includes('lab-wf'), `${lab}: Who pays must be ONE table`);
          check(count(html, /<tr( class="lab-me")?><td class="lab-hn">/g) === capex.length, `${lab}: capex rows`);
          const me = CAPEX_CO[key], tinted = count(html, /<tr class="lab-me">/g);
          check(tinted === (me && capex.some(x => x.co === me) ? 1 : 0), `${lab}: ${tinted} capex rows tinted`);
        }
        if ((D.resale || []).length) check(html.includes('Renting from a neocloud'), `${lab}: resale missing`);
      }
    }
  }

  /* ---- the CV_BOARDS contract: one entry; render paints the div it is handed; redraw honours a pending request ---- */
  const B = (ctx.CV_BOARDS || []).filter(b => b && b.id === 'compute');
  check(B.length === 1, `${tag}: ${B.length} 'compute' boards registered`);
  const b = B[0] || {};
  check(b.label === 'AI compute economics' && b.order === 60 && typeof b.render === 'function' && typeof b.redraw === 'function',
    `${tag}: board entry ${JSON.stringify({ label: b.label, order: b.order, render: typeof b.render, redraw: typeof b.redraw })}`);
  if (typeof b.render === 'function' && subs.length) {
    const el = fakeEl();
    ctx.localStorage._m = {};
    A.AIC.bsub = null; A.AIC.bwant = null;
    b.render(el, { symbol: 'MSFT' });
    check(el.innerHTML.includes('class="aic-board"') && el.innerHTML.includes(`data-aic-bpage="${subs[0]}"`) && el.innerHTML.includes('data-aic-bkey="MSFT"'), `${tag}: render did not paint the first page for MSFT`);
    // "Build 1 GW yourself →" on the company tab sets AIC.bwant (the click goes on to company.js); the board opens on Unit economics
    A.AIC.bsub = subs[subs.length - 1];
    A.aicClick(fakeClick({ cvboard: 'compute', aicBsub: 'unit', aicJump: 'lab' }));
    check(A.AIC.bwant && A.AIC.bwant.sub === 'unit' && A.AIC.bwant.jump === 'lab', `${tag}: Build 1 GW yourself → did not ask for Unit economics`);
    b.redraw();
    check(subs.includes('unit') ? el.innerHTML.includes('data-aic-bpage="unit"') && !A.AIC.bwant : true, `${tag}: redraw did not honour the request`);
    A.aicClick(fakeClick({ cvboard: 'compute' }));
    check(A.AIC.bwant === null, `${tag}: the plain board link asked for a page`);
    if (subs.includes('pay')) {
      A.aicBoardGo('pay');
      check(el.innerHTML.includes('data-aic-bpage="pay"') && ctx.localStorage._m['aic.board.v1'] === 'pay', `${tag}: the Who pays chip did not repaint / was not remembered`);
      b.render(el, null);                          // another company opens: the board keeps its page, nothing tinted
      check(el.innerHTML.includes('data-aic-bpage="pay"') && el.innerHTML.includes('data-aic-bkey=""') && !el.innerHTML.includes('lab-me'), `${tag}: the page was not kept for the next company`);
    }
    A.AIC.bsub = null; A.AIC.bwant = null;
  }

  /* ---- every sort and every filter kind on both matrices ---- */
  [['neo', A.AIC_NEO_COLS, A.aicRows(D), 'CRWV'], ['hyp', A.AIC_HYP_COLS, A.aicHypRows(D), 'MSFT']].forEach(([id, cols, rows, me]) => {
    cols.forEach(c => {
      [1, -1].forEach(sd => {
        A.AIC.mx[id] = { sort: c.k, sd, f: {}, menu: c.k };
        const f = c.kind === 'cat' ? [String(c.v(rows[0] || {}) == null ? '—' : c.v(rows[0] || {}))] : c.kind === 'text' ? { q: 'a' } : (sd > 0 ? 'hi' : 'lo');
        A.AIC.mx[id].f[c.k] = f;
        let h = '';
        try { h = A.aicMxHtml(id, 't', 's', cols, rows, me); } catch (e) { fails.push(`${label} ${id} ${c.k}: matrix threw ${e.stack}`); return; }
        check(!BAD.test(h), `${label} ${id} sort/filter ${c.k}: bad token near "${h.slice(Math.max(0, h.search(BAD) - 60), h.search(BAD) + 30)}"`);
        check(h.includes(`id="aic-cm-${id}"`), `${label} ${id} ${c.k}: column menu not drawn`);
      });
    });
    A.AIC.mx[id] = { sort: null, sd: -1, f: {}, menu: null };
  });
}

/* the board before compute.json has landed: a loading state, then the board once the file is in; a failed load says so */
async function loadPaths(D) {
  const tick = () => new Promise(r => setImmediate(r));
  {
    const ctx = makeCtx(false, true), A = ctx.__aic;
    let calls = 0;
    ctx.fetch = () => { calls++; return Promise.resolve({ ok: true, json: () => Promise.resolve(D) }); };
    const b = ctx.CV_BOARDS.find(x => x.id === 'compute'), el = fakeEl();
    b.render(el, { symbol: 'CRWV' });
    check(/Loading the compute economics/.test(el.innerHTML), 'board: no loading state before compute.json lands');
    await A.AIC.P; await tick();
    check(el.innerHTML.includes('class="aic-board"') && el.innerHTML.includes('data-aic-bkey="CRWV"'), 'board: not painted once compute.json landed');
    b.render(el, { symbol: 'NBIS' });
    check(calls === 1 && el.innerHTML.includes('data-aic-bkey="NBIS"'), `board: ${calls} fetches, or the next company was not painted from the file in hand`);
  }
  {
    const before = errors.length;
    const ctx = makeCtx(false, true), A = ctx.__aic;
    let calls = 0;
    ctx.fetch = () => { calls++; return Promise.resolve({ ok: false }); };
    const b = ctx.CV_BOARDS.find(x => x.id === 'compute'), el = fakeEl();
    b.render(el, null);
    await A.AIC.P; await tick();
    check(el.innerHTML.includes('could not be loaded'), 'board: no message after a failed load');
    b.render(el, null);                            // the next show tries again
    await A.AIC.P; await tick();
    check(calls === 2, `board: ${calls} fetches; a failed load must be retried on the next render`);
    check(errors.length === before, `board load paths: console.error ${errors.slice(before).join(' | ').slice(0, 200)}`);
  }
}

(async () => {
  const D = loadData();
  if (!D) { console.log('company_compute_render: SKIP (no compute.json; run pipeline/build_compute_econ.py)'); process.exit(0); }
  renderAll(D, 'live', false, false);
  renderAll(D, 'live', true, true);
  renderAll(D, 'live', false, true);
  renderAll(degrade(D), 'degraded', false, false);
  renderAll(degrade(D), 'degraded', false, true);
  await loadPaths(D);

  // the tenants section: a hostile source is never linked, the gaps follow the implied price on screen, no price = no read line
  {
    const A = makeCtx(false, false).__aic, X = JSON.parse(JSON.stringify(D)), co = X.companies.SPCX;
    if (co && co.contracts) {
      co.contracts.rows[0].steps[0].url = 'javascript:alert(1)';
      let h = A.aicPageHtml('SPCX', X);
      scan(h, 'tenants, hostile source');
      check(h.includes('SpaceX S-1 ↗') && count(h, /rel="noopener">[^<]*(S-1|424B4) ↗<\/a>/g) === 2, 'tenants: a javascript: source must print without a link');
      co.calc.implied_fleet = 24; co.calc.gap = 24 / 25.5 - 1;   // ÷ 25.5 ≤ 0 · ÷ 20.89 = +15% · ÷ 28.64 ≤ 0: the counts disagree
      h = A.aicPageHtml('SPCX', X);
      check(h.includes('It depends on the count:') && /Undemanding/.test(h) && /Fair/.test(h), 'tenants: the answer did not follow the implied price');
      co.calc = { contracts: co.calc.contracts };
      h = A.aicPageHtml('SPCX', X);
      scan(h, 'tenants, no price');
      check(h.includes('Who rents it, and when they can leave') && !h.includes('Does the bigger contract change the read?'), 'tenants: with no price the contracts show and the read line does not');
    }
  }

  // the waterfall: subtotals keep their reported values, gaps between them become "Other items (net)"
  {
    const A = makeCtx(false).__aic;
    const st = A.aicChainSteps([['Revenue', 10], ['Costs', -4], ['EBITDA', 6], ['Dep', -2], ['EBIT', 3.5], ['Interest', -1], ['Pre-tax', 2.5]]);
    const kinds = st.map(s => s.kind).join(',');
    check(kinds === 'tot,neg,tot,neg,oth,tot,neg,end', `waterfall kinds ${kinds}`);
    const oth = st.find(s => s.kind === 'oth');
    check(oth && Math.abs(oth.v + 0.5) < 1e-9 && oth.a === 4 && oth.b === 3.5, `waterfall other-items step ${JSON.stringify(oth)}`);
  }

  if (fails.length) { console.log(`company_compute_render: FAIL (${fails.length})\n` + fails.slice(0, 40).join('\n')); process.exit(1); }
  console.log('company_compute_render: PASS');
})().catch(e => { console.log('company_compute_render: FAIL (threw)\n' + (e && e.stack)); process.exit(1); });
