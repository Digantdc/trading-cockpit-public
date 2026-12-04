/* Render suite for the sector landscapes (web/company_landscape.js), brief state/briefs/sector-landscape.md.

   Loads the module in a bare node VM (no browser, no network) with the BUILT files (LSC_INDEX / LSC_CORE / LSC_REPORT, else
   web/data/landscapes.json and web/data/landscape/<first sector>(.report).json) and checks:
     1. EVERY company: Overview card, Landscape tab in every map view, its private panel; EVERY board page with no company
        open and with each company open. Each page: no undefined / NaN / null / Infinity, tags balanced, no control inside
        another, every trigger has the block it opens, unique ids, safe links only, no valuation language, every company
        name a link. Text Off hides nothing from the page: every researched sentence is in the DOM somewhere.
     2. numbers: gaps, dollars and multiples print exactly as company_compute.js does (SpaceX +161%, never +162%); market
        values as on Markets; percentages from `cells` are already percent, `gap` is a fraction
     3. the money rules: links add up only for the same two companies and the same kind; unnamed parties never merge;
        guarantees and stakes never enter rent, lease or supply money; an undisclosed amount is never 0 (a thin dashed line,
        "n/d", no bar); a company's lines are scaled to its own biggest link; the headline share is recomputed here
     4. bars: no bar (never a zero-length one) when a value is unknown; the log scale is monotonic, equal multiples are
        equal lengths; words sort last both ways and carry no bar
     5. pictures: no two labels overlap on the risk map for every company at nine widths (the open one always labelled),
        nor on the price chart or the date rail
     6. hostile data (tags, quotes, javascript: links) stays inert; a made-up memory sector in other units draws every
        page; each block can be missing, all numbers can be missing; the report with and without its PDF
     7. the show / hide contract: hidden and fetching nothing unless LSC_LIVE or dev; the index alone for an uncovered
        company, which falls back to Overview; the core after first paint; the report only on the board; alias symbols;
        two sectors show chips; &lsid= / &lspg= open and follow a page, other boards' hashes are left alone.

     node tests/company_landscape_render.test.js          # exit 0 = pass, prints "company_landscape_render: PASS" */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..');
const read = p => fs.readFileSync(path.join(ROOT, p), 'utf8');
const SRC = process.env.LSC_SRC ? fs.readFileSync(process.env.LSC_SRC, 'utf8') : read('web/company_landscape.js');   // LSC_SRC: a changed copy, to prove these checks can fail
const IGSRC = read('web/infographics.js');
const CSS = read('web/company_landscape.css');
const BANNED = /fair value|price target|target price|\bupside\b|\bconsensus\b|intrinsic value|undervalued|overvalued/i;
const fails = [], errors = [];
const check = (ok, msg) => { if (!ok && fails.length < 80) fails.push(msg); };
const eq = (a, b, msg) => check(JSON.stringify(a) === JSON.stringify(b), `${msg}: got ${JSON.stringify(a)}, expected ${JSON.stringify(b)}`);
const clone = x => JSON.parse(JSON.stringify(x));
const count = (h, re) => (h.match(re) || []).length;
const EXPORTS = 'LSC, LSC_P, LSC_PAGES, LSC_KIND, lscX, lscB, lscCap, lscMn, lscTimes, lscPct, lscPctLive, lscGap, lscUnit, lscRange, lscDate, lscSpan, lscCount, lscDay, lscScale, lscGroup, lscPrep, lscCx, lscCell, '
  + 'lscFmt, lscSize, lscBig, lscOvHtml, lscTabHtml, lscBoardHtml, lscPages, lscPrivHtml, lscMatrix, lscSorted, lscMineIds, lscLayerIds, lscFlows, lscRibbons, lscPay, lscMapHtml, lscModes, lscRiskLayout, lscRiskSvg, '
  + 'lscStoryGeo, lscStorySvg, lscMoved, lscSpread, lscRailGeo, lscRailSvg, lscNeeds, lscReadChip, lscPlan, lscFiles, lscLatch, lscSyncHash, lscRender, lscRedraw, lscBoardRender, lscBoardRedraw, lscHits, lscSidOf, lscBars, lscNoteCols, lscTiles, lscWhy, lscClick, LSC_LIVE';

/* ---------- a browser-free context ---------- */
function el(id) {                                  // the few element behaviours the module uses
  return { id, dataset: {}, hidden: true, innerHTML: '', offsetParent: {}, isConnected: true, listeners: {},
    classList: { s: new Set(), toggle(c, on) { if (on) this.s.add(c); else this.s.delete(c); }, contains(c) { return this.s.has(c); } },
    addEventListener(t, f) { this.listeners[t] = f; },
    querySelectorAll: () => [],
    querySelector(sel) {
      const m = /^\.([\w-]+)$/.exec(sel);
      if (m) return this.innerHTML.includes(m[1]) ? {} : null;
      if (sel === '[data-lsc-root]' && this.innerHTML.includes('data-lsc-root=')) return { dataset: { lscRoot: (/data-lsc-root="(\w+)"/.exec(this.innerHTML) || [])[1], lscPg0: (/data-lsc-pg0="(\w+)"/.exec(this.innerHTML) || [])[1] }, querySelectorAll: () => [], querySelector: () => null };
      return null;
    } };
}
function makeCtx(opt) {
  const o = opt || {}, fetched = [], timers = [], raf = [], replaced = [];
  const ls = { _m: Object.assign({}, o.ls || {}), getItem(k) { return this._m[k] === undefined ? null : this._m[k]; }, setItem(k, v) { this._m[k] = String(v); } };
  const ctx = {
    console: { log() {}, warn() {}, error: (...a) => errors.push(a.map(x => (x && x.stack) || String(x)).join(' ').slice(0, 600)) },
    Map, Set, WeakMap, Promise, JSON, Math, Date, Number, String, Array, Object, RegExp, isFinite, parseFloat, parseInt, encodeURIComponent,
    setTimeout: fn => { timers.push(fn); return timers.length; }, clearTimeout() {},
    requestAnimationFrame: fn => { raf.push(fn); return raf.length; },
    localStorage: ls, MutationObserver: class { observe() {} },
    document: { addEventListener() {}, body: {}, readyState: 'complete', querySelector: () => null, getElementById: id => (o.els && o.els[id]) || null,
      querySelectorAll: sel => (/data-cvsec="landscape"/.test(sel) ? (o.btns || []) : []) },
    location: Object.assign({ hostname: '127.0.0.1', search: '', href: 'http://127.0.0.1:8799/', hash: '' }, o.location || {}),
    history: { state: null, replaceState(s, t, h) { replaced.push(h); ctx.location.hash = h; } },
    fetch: (u, x) => { fetched.push(String(u)); return o.fetch ? o.fetch(String(u), x) : Promise.resolve({ ok: false }); },
  };
  if (o.CV) { ctx.CV = o.CV; ctx.cvSetSec = id => { (o.secCalls || []).push(id); ctx.CV.sec = id; }; ctx.cvGo = s => (o.goCalls || []).push([s, ctx.CV.sec]); }
  if (o.boot) ctx.CV_BOOT_HASH = o.boot;
  if (o.boards) ctx.CV_BOARDS = o.boards;
  ctx.window = ctx;
  vm.createContext(ctx);
  if (o.ig) vm.runInContext(IGSRC, ctx, { filename: 'infographics.js' });
  const src = o.live ? SRC.replace(/const LSC_LIVE = (true|false);/, 'const LSC_LIVE = true;') : SRC.replace(/const LSC_LIVE = (true|false);/, 'const LSC_LIVE = false;');
  vm.runInContext(`${src}\n;globalThis.__lsc = { ${EXPORTS} };`, ctx, { filename: 'company_landscape.js' });
  const flush = async () => { for (let i = 0; i < 12; i++) { await new Promise(r => setImmediate(r)); while (raf.length) raf.shift()(); while (timers.length) timers.shift()(); } };
  return { ctx, X: ctx.__lsc, fetched, replaced, timers, raf, ls, flush };
}

/* ---------- html checks ---------- */
const VOID = new Set(['br', 'img', 'input', 'hr', 'meta', 'link', 'wbr']);
const ALLOWED_PLAIN = new Set(['lsc-root', 'lsc-tab', 'lsc-bd1', 'lsc-ov', 'lsc-pv', 'lsc-t0', 'lsc-t', 'lsc-ch', 'lsc-db', 'lsc-vs', 'lsc-vdb', 'lsc-focus', 'lsc-risk', 'lsc-rail', 'lsc-rks1', 'lsc-whole', 'lsc-sec-map', 'lsc-sec-risk', 'lsc-mf0', 'lsc-mf1', 'lsc-mf2', 'lsc-g', 'lsc-tag-r', 'lsc-tag-g', 'lsc-brx', 'lsc-mapf', 'lsc-mapc', 'lsc-vn', 'lsc-acc']);
const decode = s => s.replace(/&nbsp;/g, ' ').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, '&');
const textOf = h => decode(h.replace(/<[^>]*>/g, ' ')).replace(/\s+/g, ' ');
const STYLED = new Set((CSS.match(/\.lsc-[a-z0-9-]+/g) || []).map(s => s.slice(1)));
const usedClasses = new Set();
function scan(html, label) {
  check(typeof html === 'string' && html.length > 60, `${label}: nothing rendered`);
  if (typeof html !== 'string') return;
  const i = html.search(/undefined|NaN|\[object|Infinity/);
  check(i < 0, `${label}: bad token near "${html.slice(Math.max(0, i - 80), i + 40)}"`);
  const t = textOf(html), k = t.search(/\bnull\b/);
  check(k < 0, `${label}: "null" printed near "${t.slice(Math.max(0, k - 50), k + 20)}"`);
  check(!BANNED.test(t), `${label}: valuation language: ${(t.match(BANNED) || [''])[0]}`);
  check(!/="[^"]*"[^\s>\/]/.test(html.replace(/>[^<]*/g, '>')), `${label}: an attribute is glued to the next one: ${(html.replace(/>[^<]*/g, '>').match(/.{30}="[^"]*"[^\s>\/].{20}/) || [''])[0]}`);
  /* balanced tags, nothing clickable inside something clickable, typed buttons, labelled controls */
  const re = /<(\/?)([a-zA-Z][\w-]*)((?:[^>"']|"[^"]*"|'[^']*')*?)(\/?)>/g, st = [];
  let m;
  while ((m = re.exec(html))) {
    const tag = m[2].toLowerCase(), attrs = m[3];
    if (m[1]) { const top = st.pop(); check(top && top.tag === tag, `${label}: </${tag}> closes <${top && top.tag}> near "${html.slice(Math.max(0, m.index - 60), m.index + 12)}"`); continue; }
    const inter = tag === 'a' || tag === 'button' || /role="button"/.test(attrs);
    if (inter) { const p = st.find(x => x.inter); check(!p, `${label}: <${tag}> sits inside a clickable <${p && p.tag}>: ${html.slice(m.index, m.index + 110)}`); }
    if (tag === 'button') check(/type="button"/.test(attrs), `${label}: a button without type="button": ${attrs.slice(0, 80)}`);
    if (/role="button"/.test(attrs)) check(/tabindex="0"/.test(attrs) && /aria-label="[^"]+"/.test(attrs), `${label}: a role=button cannot be reached or has no name: ${attrs.slice(0, 80)}`);
    (attrs.match(/class="([^"]*)"/) || ['', ''])[1].split(/\s+/).filter(c => /^lsc-/.test(c)).forEach(c => usedClasses.add(c));
    if (!m[4] && !VOID.has(tag)) st.push({ tag, inter });
  }
  check(st.length === 0, `${label}: unclosed <${st.map(x => x.tag).join('>, <')}>`);
  /* links: a real source (new tab, noopener), an address inside the app, a same-site file or page */
  (html.match(/<a [^>]*>/g) || []).forEach(a => {
    const h = decode((/href="([^"]*)"/.exec(a) || ['', ''])[1]);
    if (/^https?:\/\//i.test(h)) check(/target="_blank"/.test(a) && /rel="noopener"/.test(a), `${label}: source link without target/rel: ${a.slice(0, 120)}`);
    else check(/^(#company=[^"<>\s]*|downloads\/[\w.-]+|\/research\/[\w-]+\/)$/.test(h), `${label}: an unsafe or odd link "${h.slice(0, 80)}"`);
  });
  check(!/javascript:/i.test(html.replace(/>[^<]*</g, '><').replace(/(data-tip|aria-label)="[^"]*"/g, '')), `${label}: a javascript: address is in an attribute`);
  /* every trigger has its block, every id is unique */
  const keys = new Set((html.match(/data-lk="([^"]*)"/g) || []).map(s => s.slice(9, -1)));
  (html.match(/data-lsc-for="([^"]*)"/g) || []).forEach(s => check(keys.has(s.slice(14, -1)), `${label}: ${s} opens nothing`));
  (html.match(/data-lsc-jump="([^"]*)"/g) || []).forEach(s => check(keys.has(s.slice(15, -1)), `${label}: ${s} jumps to nothing`));
  const ids = (html.match(/\sid="([^"]*)"/g) || []).map(s => s.slice(5, -1));
  check(new Set(ids).size === ids.length, `${label}: duplicate id ${ids.find((x, n) => ids.indexOf(x) !== n)}`);
  (html.match(/aria-controls="([^"]*)"/g) || []).forEach(s => check(ids.includes(s.slice(15, -1)), `${label}: ${s} points at no element`));
}
function namesAreLinks(html, D, label, meId) {      // each company named in a tile, matrix row, flow or bar is an <a data-cvgo> or an inline-panel button
  const heads = (html.match(/<span class="lsc-(?:fn|rvn|mxn)">.*?<\/span>/g) || []);
  heads.forEach(h => { if (/lsc-plain/.test(h) || /lsc-here/.test(h)) return; check(/data-cvgo="|data-lsc-priv="/.test(h), `${label}: a company name is not a link: ${textOf(h).slice(0, 50)}`); });
  D.companies.forEach(c => {
    if (c.id === meId) return;
    const re = c.sym ? `data-cvgo="${c.sym.replace(/[.]/g, '\\.')}"` : `data-lsc-priv="${c.id}"`;
    check(new RegExp(re).test(html), `${label}: ${c.name} is nowhere a link`);
  });
}

function load(env, dflt) { const p = process.env[env] || (dflt && path.join(ROOT, dflt)); return p && fs.existsSync(p) ? JSON.parse(fs.readFileSync(p, 'utf8')) : null; }
const IDX = load('LSC_INDEX', 'web/data/landscapes.json');
const SID = IDX && IDX.sectors && IDX.sectors[0] && IDX.sectors[0].id;
const CORE = load('LSC_CORE', SID && `web/data/landscape/${SID}.json`);
const REP = load('LSC_REPORT', SID && `web/data/landscape/${SID}.report.json`);
if (!CORE || !REP) { console.log('company_landscape_render: no built landscape files (run pipeline/build_landscape.py)'); process.exit(3); }

function put(X, sid, core, rep) { X.LSC.C[sid] = core; X.LSC.R[sid] = rep; X.LSC.idx = IDX; X.LSC.today = '2026-11-30'; }
const symOf = c => ({ symbol: c.sym });

/* ═══ 1. every company, every view, every page ═══ */
const { X } = makeCtx({ ig: true, boards: [{ id: 'compute', label: 'AI compute economics', render() {} }] });
put(X, SID, CORE, REP);
const PAGES = X.lscPages(X.lscCx(SID, null, 'bd')).map(p => p[0]);
eq(PAGES, X.LSC_PAGES.map(p => p[0]), 'every page of the real sector shows');
const everything = [];                             // all rendered text, for the "nothing is lost" check
PAGES.forEach(pg => { const h = X.lscBoardHtml(X.lscCx(SID, null, 'bd'), pg); scan(h, `board ${pg}`); everything.push(textOf(h)); check(!/lsc-here/.test(h.replace(/<p class="lsc-key.*?<\/p>/g, '')), `board ${pg}: "here" shows with no company open`); });
CORE.companies.forEach(c => {
  const cxo = X.lscCx(SID, c.id, 'ov'), cxt = X.lscCx(SID, c.id, 'tab'), cxb = X.lscCx(SID, c.id, 'bd');
  X.LSC.S = c.sym ? symOf(c) : null;
  const pv = X.lscPrivHtml(cxt, c.id);
  scan(pv, `${c.id} panel`);
  everything.push(textOf(pv));
  if (!c.sym) return;                              // a private company has no page of its own
  const ov = X.lscOvHtml(cxo);
  scan(ov, `${c.id} Overview`);
  check(count(ov, /class="lsc-mt[ "]/g) === CORE.companies.length, `${c.id} Overview: the map has ${count(ov, /class="lsc-mt[ "]/g)} of ${CORE.companies.length} companies`);
  check(count(ov, /class="lsc-mt me/g) === 1, `${c.id} Overview: exactly one tile is this company`);
  check(/lsc-mt me[^>]*>.*?<em class="lsc-here">here<\/em>/.test(ov), `${c.id} Overview: the open company says "here" in words`);
  const rv = c.rivals.filter(id => CORE.companies.some(x => x.id === id));
  eq(count(ov, /<li class="lsc-rv /g), Math.min(6, rv.length) + 1, `${c.id} Overview: this company plus at most six rivals`);
  eq(count(ov, /class="lsc-mt[^"]* rv[ "]/g), rv.length, `${c.id} Overview: each rival is outlined on the map`);
  const partners = new Set(CORE.links.filter(l => l.from === c.id || l.to === c.id).map(l => (l.from === c.id ? l.to : l.from)).filter(id => id && id !== c.id && CORE.companies.some(x => x.id === id)));
  eq(count(ov, /class="lsc-mt[^"]* ct[ "]/g), partners.size, `${c.id} Overview: each contract partner is dotted on the map`);
  eq(count(ov, /class="lsc-mr /g), CORE.layers.length, `${c.id} Overview: one row per layer`);
  namesAreLinks(ov, CORE, `${c.id} Overview`);
  X.lscModes(cxt).forEach(([mode]) => {
    X.LSC.mode = mode;
    const tab = X.lscTabHtml(cxt);
    scan(tab, `${c.id} tab (${mode})`);
    eq(count(tab, /<div class="lsc-tile[ "]/g) <= 8 && count(tab, /<div class="lsc-tile[ "]/g) >= 1, true, `${c.id} tab: 1 to 8 verdict tiles`);
    if (mode === 'all') { everything.push(textOf(tab)); namesAreLinks(tab, CORE, `${c.id} tab`, c.id); check(/class="lsc-t lsc-mxb me/.test(tab), `${c.id} tab: the matrix tints this company`); }
  });
  X.LSC.mode = 'all';
  const ids = X.lscMineIds(cxt), same = rv.filter(id => CORE.companies.find(x => x.id === id).layer === c.layer);
  eq(ids.slice(0, 1 + same.length), [c.id].concat(same), `${c.id}: the matrix order is this company, then its rivals`);
  eq(ids.length, CORE.companies.filter(x => x.layer === c.layer).length, `${c.id}: the matrix holds its whole layer`);
  PAGES.forEach(pg => scan(X.lscBoardHtml(cxb, pg), `board ${pg} with ${c.id} open`));
  CORE.layers.forEach(L => { X.LSC.lay[SID] = L.id; const h = X.lscBoardHtml(cxb, 'compare'); scan(h, `compare ${L.id} with ${c.id} open`); if (c.id === CORE.companies[0].id) everything.push(textOf(h)); });
  delete X.LSC.lay[SID];
});
X.LSC.S = null;
check(!errors.length, `errors were logged while rendering: ${errors[0]}`);

/* nothing researched is dropped: each sentence, note, basis and label is in the DOM of some page */
const norm = s => String(s).replace(/[,;:.\s†]+/g, ' ').replace(/\s+/g, ' ').trim().toLowerCase();
const hay = norm(everything.join(' \n '));
const want = [];
const add = (v, w) => { if (typeof v === 'string' && v.trim().length > 2) want.push([v, w]); };
add(CORE.title, 'title'); add(CORE.verdict.head, 'verdict'); add(CORE.verdict.text, 'verdict'); CORE.verdict.tiles.forEach(t => { add(t.l, 'verdict tile'); add(t.v, 'verdict tile'); });
CORE.layers.forEach(L => { add(L.label, 'layer'); add(L.role, 'layer role'); add(L.pay, 'layer pay'); add(L.risk, 'layer risk'); L.cols.forEach(c => add(c.lab, 'column')); });
CORE.companies.forEach(c => {
  add(c.name, 'name'); add(c.role, `${c.id} role`); add(c.note, `${c.id} note`); add(c.size.note, `${c.id} size note`); add(c.kill, `${c.id} kill`);
  c.risks.forEach(r => { add(r.t, `${c.id} risk`); add(r.num, `${c.id} risk number`); }); c.watch.forEach(w => add(w.t, `${c.id} date`));
  Object.entries(c.facts).forEach(([k, f]) => { add(f.note, `${c.id}.${k} note`); add(f.basis, `${c.id}.${k} basis`); add(f.period, `${c.id}.${k} period`); add(f.t, `${c.id}.${k}`); });
  if (c.read) add(c.read.basis, `${c.id} read basis`);
});
CORE.links.forEach(l => { add(l.label, 'link'); add(l.term, 'link term'); add(l.from_name, 'party'); add(l.to_name, 'party'); });
CORE.riskmap.pts.forEach(p => add(p.why, 'risk map')); CORE.riskmap.quads.forEach(q => add(q, 'quadrant')); add(CORE.riskmap.note, 'risk map'); add(CORE.riskmap.x, 'axis'); add(CORE.riskmap.y, 'axis');
CORE.conc.forEach(r => { add(r.basis, 'concentration'); add(r.note, 'concentration'); }); add(CORE.reads.title, 'reads'); add(CORE.reads.note, 'reads');
REP.chain.forEach(r => { add(r.k, 'chain'); add(r.note, 'chain'); }); REP.grids.forEach(g => { add(g.title, 'grid'); add(g.note, 'grid'); g.rows.concat(g.cols).forEach(x => add(x, 'grid')); });
const MK = REP.market;
MK.tiles.forEach(t => { add(t.v, 'market'); add(t.l, 'market'); }); MK.estimates.forEach(e => { add(e.firm, 'estimate'); add(e.scope, 'estimate'); }); add(MK.ref.lab, 'market'); add(MK.note, 'market');
add(MK.shares.title, 'shares'); MK.shares.rows.forEach(r => add(r.k, 'shares')); add(MK.capex.title, 'capex'); MK.capex.rows.forEach(r => { add(r.k, 'capex'); if (r.note) add(r.note, 'capex'); }); MK.gaps.forEach(g => { add(g.k, 'gap'); add(g.lo, 'gap'); add(g.hi, 'gap'); }); MK.segments.forEach(g => { add(g.k, 'segment'); add(g.t, 'segment'); });
add(REP.story.title, 'story'); REP.story.events.forEach(e => add(e.t, 'event')); REP.story.causes.forEach(c => { add(c.head, 'cause'); add(c.num, 'cause'); add(c.l, 'cause'); add(c.t, 'cause'); }); add(REP.story.held.head, 'held'); add(REP.story.held.t, 'held');
REP.debates.forEach(d => { add(d.k, 'debate'); add(d.bull, 'debate'); add(d.bear, 'debate'); add(d.read, 'debate'); }); REP.dates.forEach(d => { add(d.t, 'date'); add(d.why, 'date'); });
REP.kills.forEach(k => { add(k.t, 'kill'); add(k.num, 'kill'); }); REP.helps.forEach(k => add(k.t, 'help')); REP.deals.forEach(d => { add(d.t, 'deal'); add(d.v, 'deal'); add(d.unit, 'deal'); add(d.status, 'deal'); });
REP.method.forEach(m => add(m, 'method')); REP.sources.forEach(s => add(s.t, 'source'));
let lost = 0;
want.forEach(([v, w]) => { if (!hay.includes(norm(v))) { lost++; if (lost < 9) check(false, `lost from every page (${w}): "${v}"`); } });
check(want.length > 600, `the "nothing is lost" check looked at only ${want.length} texts`);
check(lost === 0, `${lost} of ${want.length} researched texts are on no page`);

/* every class the pages use has a rule (or is a bare hook) */
const noRule = [...usedClasses].filter(c => !STYLED.has(c) && !ALLOWED_PLAIN.has(c));
eq(noRule, [], 'classes with no rule in company_landscape.css');

/* ═══ 2. numbers print as they do elsewhere on the site ═══ */
const AIC = (() => {
  const ctx = { console, Map, Set, Promise, JSON, Math, Date, setTimeout() {}, clearTimeout() {}, isFinite, encodeURIComponent, localStorage: { getItem: () => null, setItem() {} },
    document: { addEventListener() {}, querySelectorAll: () => [], querySelector: () => null, getElementById: () => null, body: {} }, location: { hostname: 'localhost', search: '' } };
  ctx.window = ctx; vm.createContext(ctx);
  vm.runInContext(read('web/company_compute.js') + '\n;globalThis.__a = { aicPct, aicB, aicMw, aicTimes, aicRange };', ctx);
  return ctx.__a;
})();
const gaps = CORE.companies.filter(c => c.read && typeof c.read.gap === 'number').map(c => c.read.gap).concat([0.005, -0.004, 0, 1.6149, 1.6151, -0.03448, 2.5, 0.354999]);
gaps.forEach(g => eq(X.lscGap(g), AIC.aicPct(g * 100, 0), `gap ${g} prints as on the AI compute page`));
const sx = CORE.companies.find(c => c.read && Math.abs(c.read.gap - 1.61496) < 1e-6);
if (sx) { eq(X.lscGap(sx.read.gap), '+161%', 'the 161.496% gap'); check(/\+161%/.test(X.lscReadChip(sx.read)) && !/162/.test(X.lscReadChip(sx.read)), 'its chip says +161%'); }
[0.0004, 0.05, 0.704, 0.87, 0.9996, 1, 1.55, 7.06, 9.35, 10, 64.95, 85, 120.5, 334.067, 999, 1000, 1263.27, 3660, -7.5].forEach(v => { if (v >= 0.001 && v !== 0.9996) eq(X.lscB(v), AIC.aicB(v), `$${v}B prints as on the AI compute page`); });
eq(X.lscB(999.97), '$1T', 'a value that rounds to a trillion says so');
[0.77, 1.9, 4.7, 14.26, 40, 109.32, -1.4].forEach(v => eq(X.lscMn(v), AIC.aicMw(v), `$${v}M prints as on the AI compute page`));
[0.036, 0.999, 1, 2.04, 17.633].forEach(v => eq(X.lscTimes(v), AIC.aicTimes(v), `${v}x prints as on the AI compute page`));
[[20, 25], [9.7, 11.6], [24, 48.3], [0.77, 0.77]].forEach(([a, b]) => eq(X.lscRange(a, b, X.lscMn), AIC.aicRange(a, b, AIC.aicMw), `the range ${a}-${b}`));
eq([X.lscCap(3660), X.lscCap(334.067), X.lscCap(8.67), X.lscCap(0.856)], ['$3.66T', '$334.1B', '$8.7B', '$856.0M'], 'market values as on Markets');
eq([X.lscPctLive(-62.71), X.lscPctLive(27.63), X.lscPctLive(1087.82), X.lscPctLive(null)], ['−62.7%', '+27.6%', '>999%', '—'], 'live percentages as on Markets');
eq([X.lscFmt(92.5, { f: 'pct', from: 'fact' }), X.lscFmt(100, { f: 'pct', from: 'fact' }), X.lscFmt(0.28441, { f: 'pct', from: 'read' }), X.lscFmt(-62.71, { f: 'pct', from: 'live' }), X.lscFmt(1120, { f: 'mw', from: 'fact' }), X.lscFmt(37.99, { f: 'x', from: 'live' })],
  ['92.5%', '100%', '+28%', '−62.7%', '1,120', '38.0×'], 'cells: facts and live values are already percent, a gap is a fraction');
eq([X.lscUnit('$M per MW-year').f(14.4), X.lscUnit('$/GB').f(3.5), X.lscUnit('$ per wafer').f(12400), X.lscUnit('%').f(12.5), X.lscUnit('EB').f(35), X.lscUnit('$B').f(1.5)], ['$14.4M', '$3.50', '$12,400', '12.5%', '35', '$1.50B'.replace('1.50', '1.5')], 'any unit prints, not only dollars per megawatt');
eq(['92.5% of Q3 revenue', 'up to $118B', '30% + 24% of Q3', '26 Jan–4 Feb', '35 EB shipped', '57¢, January–September'].map(s => textOf(X.lscBig(s)).trim()), ['92.5% of Q3 revenue', 'up to $118B', '30% + 24% of Q3', '26 Jan–4 Feb', '35 EB shipped', '57¢ January–September'], 'risk numbers keep all their words');
check(/<b class="lsc-bn">26 Jan–4 Feb<\/b>/.test(X.lscBig('26 Jan–4 Feb')) && /<b class="lsc-bn">30% \+ 24% of Q3<\/b>/.test(X.lscBig('30% + 24% of Q3')), 'a date or a sum is never split into a big and a small part');
eq([X.lscSpan('2027-01-26', '2027-02-04'), X.lscSpan('2027-03-14', '2027-03-18'), X.lscSpan('2026-12-30', '2027-01-04'), X.lscDate('2027-01'), X.lscDate('2028')], ['26 Jan – 4 Feb 2027', '14–18 Mar 2027', '30 Dec 2026 – 4 Jan 2027', 'Jan 2027', '2028'], 'dates and spans');
eq([['2026-11-30'], ['2026-12-01'], ['2026-12-08'], ['2026-11-29'], ['2026-11-28', '2026-12-02'], ['2026-11'], ['2027-01'], ['2027'], ['2025'], ['2027-06-30'], ['2029-06-30'], ['']].map(a => X.lscCount(...a)),
  ['today', 'tomorrow', 'in 8 days', 'passed', 'now', 'this month', 'in about 46 days', 'sometime in 2027', 'passed', 'in about 7 months', 'in about 2.6 years', ''], 'countdowns');

/* ═══ 3. the money rules ═══ */
const toy = (links, companies) => ({ schema: 'landscape-v1', id: 'toy', label: 'Toy', title: 'Toy sector', as_of: '2026-11-30', prices_as_of: '2026-11-27', layers: [{ id: 'a', label: 'Layer A', role: 'r', pay: 'p', risk: 'k', cols: [] }],
  links, riskmap: null, conc: [], companies: (companies || ['x', 'y', 'z']).map(id => ({ id, sym: id.toUpperCase(), alias: [], name: `Co ${id}`, layer: 'a', role: 'role', facts: {}, rivals: [], risks: [], watch: [], live: {}, size: { v: 5, kind: 'ev' }, cells: {}, read: null })) });
{
  const D = toy([{ from: 'x', to: 'y', kind: 'rent', bn: 3, label: 'one', tag: 'R' }, { from: 'x', to: 'y', kind: 'rent', bn: 4.5, label: 'two', tag: 'E' }, { from: 'x', to: 'y', kind: 'lease', bn: 10, tag: 'R' }, { from: 'x', to: 'y', kind: 'backstop', bn: 99, tag: 'R' },
    { from: 'x', to: 'y', kind: 'investment', bn: 50, tag: 'R' }, { from: 'y', to: 'x', kind: 'rent', bn: 1, tag: 'R' }, { from: 'x', to: 'z', kind: 'rent', bn: null, tag: 'R' }, { from: 'x', to: 'z', kind: 'rent', bn: 2, tag: 'R' }, { from_name: 'Unnamed lab', to: 'y', kind: 'lease', bn: 7, tag: 'R' },
    { from_name: 'Unnamed lab', to: 'y', kind: 'lease', bn: 8, tag: 'R' }, { from: 'x', to: 'y', kind: 'gossip', bn: 1000, tag: 'R' }]);
  const G = X.lscPrep(D).G, find = (f, t, k) => G.filter(g => g.from === f && g.to === t && g.kind === k);
  eq(find('x', 'y', 'rent').map(g => [g.bn, g.items.length, g.tag]), [[7.5, 2, 'E']], 'same two companies and same kind add up (and take the softest tag)');
  eq(find('x', 'y', 'lease').map(g => g.bn), [10], 'a different kind is never added');
  eq(find('y', 'x', 'rent').map(g => g.bn), [1], 'the other direction is never added');
  eq(find('x', 'z', 'rent').map(g => [g.bn, g.part]), [[2, true]], 'a part-disclosed sum says so');
  eq(G.filter(g => g.fromName === 'Unnamed lab' && g.to === 'y').map(g => g.bn), [7, 8], 'two unnamed parties are never merged');
  check(!G.some(g => g.kind === 'gossip'), 'an unknown kind is ignored');
  X.LSC.C.toy = D; X.LSC.R.toy = {};
  const Y = X.lscPay(X.lscCx('toy', 'x', 'bd'));
  eq([Y.all, Y.P.find(p => p.id === 'x').sum], [7.5 + 10 + 1 + 2 + 15, 19.5], 'guarantees and stakes never enter the contract totals');
  const fl = X.lscFlows(X.lscCx('toy', 'y', 'tab'), 'y'), cut = fl.indexOf('>Guarantees and stakes<');   // no supply links here, so the heading does not say supply
  check(/>Rent and leases</.test(fl), 'the first heading names the kinds this sector has');
  check(cut > 0 && !/guarantee<\/i>|stake<\/i>/.test(fl.slice(0, cut)) && /guarantee<\/i>/.test(fl.slice(cut)) && /stake<\/i>/.test(fl.slice(cut)), 'guarantees and stakes sit in their own row of the flow picture');
  check(/Unnamed lab/.test(fl) && !/data-cvgo="[^"]*Unnamed/.test(fl) && /<span class="lsc-plain">Unnamed lab<\/span>/.test(fl), 'an unnamed party is a plain label, never a link');
  const z = X.lscFlows(X.lscCx('toy', 'z', 'tab'), 'z');
  check(/None disclosed/.test(z), 'an empty side says "None disclosed"');
  const xf = X.lscFlows(X.lscCx('toy', 'x', 'tab'), 'x');
  check(!/no contract, stake or guarantee/.test(xf) && count(xf, /class="lsc-rib[ 0]/g) === 6, `a company with links draws every one of them (${count(xf, /class="lsc-rib[ 0]/g)} of 6 bands)`);
}
{                                                  // ribbons: width = dollars on this company's own scale; undisclosed = a thin line
  const row = (bn, kind) => ({ bn, kind: kind || 'rent', from: '', to: 'x', i: 0 }), cx = X.lscCx('toy', 'x', 'tab');
  const h = X.lscRibbons(cx, [row(10), row(5), row(null), row(0.01)], 'in', 10), w = [...h.matchAll(/class="lsc-rib [^"]*" d="M0,([\d.]+)C.*?L.*?C.*? 0,([\d.]+)Z"/g)].map(m => +m[2] - +m[1]);
  eq(w.map(v => Math.round(v)), [60, 30, 5], 'ribbon width follows dollars, and the smallest still shows');
  eq(count(h, /class="lsc-rib0 /g), 1, 'an undisclosed amount is a thin line');
  check(/stroke-dasharray/.test((/\.lsc-rib0 \{[^}]*\}/.exec(CSS) || [''])[0]), 'and that line is dashed');
}
CORE.companies.filter(c => c.sym).forEach(c => {
  const cx = X.lscCx(SID, c.id, 'tab'), mine = CORE.links.filter(l => l.from === c.id || l.to === c.id), max = Math.max(0, ...X.lscPrep(CORE).G.filter(g => g.from === c.id || g.to === c.id).map(g => g.bn || 0)), h = X.lscFlows(cx, c.id);
  if (!mine.length) { check(/no contract, stake or guarantee/.test(h), `${c.id}: says no links are disclosed`); return; }
  if (max > 0) check(h.includes(X.lscX(`thickest band is ${X.lscB(max)}`)), `${c.id}: its lines are scaled to its own biggest link (${X.lscB(max)})`);
  const nul = mine.filter(l => l.bn == null).length;
  eq(count(h, /class="lsc-rib0 /g), nul, `${c.id}: each undisclosed amount is one thin line`);
  if (nul) check(/not disclosed/.test(textOf(h)) && /thin dashed line: amount not disclosed/.test(h), `${c.id}: and it says so`);
});
{                                                  // who signs most of it: recomputed from the links
  const money = CORE.links.filter(l => ['rent', 'lease', 'supply'].includes(l.kind) && typeof l.bn === 'number'), all = money.reduce((s, l) => s + l.bn, 0), by = {};
  money.forEach(l => { if (l.from && CORE.companies.some(c => c.id === l.from)) by[l.from] = (by[l.from] || 0) + l.bn; });
  const top = Object.entries(by).sort((a, b) => b[1] - a[1]);
  let n = 0, s = 0;
  while (n < 3 && s < all / 2) { s += top[n][1]; n++; }
  const nm = id => CORE.companies.find(c => c.id === id).name, t = textOf(X.lscBoardHtml(X.lscCx(SID, null, 'bd'), 'pays'));
  const names = top.slice(0, n).map(x => nm(x[0]));
  check(t.includes(`${names.length > 1 ? `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}` : names[0]} signed ${Math.round(s / all * 100)}% of the contract value named here`), `the headline share is ${names.join('+')} ${Math.round(s / all * 100)}%: "${(t.match(/Who signs the contracts.{0,90}/) || [''])[0]}"`);
  const Y = X.lscPay(X.lscCx(SID, null, 'bd'));
  check(Math.abs(Y.all - all) < 1e-6, 'the board adds up rent, lease and supply only');
  const pays = X.lscBoardHtml(X.lscCx(SID, null, 'bd'), 'pays'), tbl = pays.slice(pays.indexOf('<table class="lsc-pm"'), pays.indexOf('</table>'));
  eq(count(tbl, /class="lsc-ft lsc-pc/g), X.lscPrep(CORE).G.filter(g => X.LSC_KIND[g.kind].m).length, 'one cell entry per contract pair and kind');
  eq(count(tbl, /lsc-pc nd"/g), CORE.links.filter(l => l.bn == null && X.LSC_KIND[l.kind].m).length, 'each undisclosed contract reads n/d');
  eq(count(tbl, /lsc-pc nd"[^>]*>n\/d<i class="lsc-tag[^>]*>.<\/i><\/button>/g), count(tbl, /lsc-pc nd"/g), 'an n/d cell has no bar');
  CORE.conc.forEach(r => check(pays.includes(X.lscX(r.basis)), `concentration row ${r.id} shows its own basis`));
  // spending plans, market shares and the price chain each say how firm they are, and where the first two come from (2026-11-30)
  const mk = X.lscBoardHtml(X.lscCx(SID, null, 'bd'), 'market'), mny = X.lscBoardHtml(X.lscCx(SID, null, 'bd'), 'money');
  REP.market.capex.rows.forEach(r => {
    const amount = X.lscX(X.lscB(r.v)).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
    check(new RegExp(`${amount}<i class="lsc-tag lsc-tag-${r.tag.toLowerCase()}"`).test(mk), `spending plan ${r.k}: its tag ${r.tag} follows its amount`);
    check(mk.includes(`href="${X.lscX(r.src)}"`), `spending plan ${r.k}: its source is on the page`);
  });
  check(mk.includes(`href="${X.lscX(REP.market.shares.rows[0].src)}"`), 'the market shares say where they come from');
  const softest = ['E', 'P', 'G', 'R'].find(t => REP.market.shares.rows.some(r => r.tag === t));
  check(textOf(mk).includes({ E: 'Our estimate', P: 'Press', G: 'Company guidance', R: 'Reported' }[softest] + ' ·'), 'the market shares say how firm they are, by the weakest row');
  eq(count(mny, /class="lsc-cr lsc-u\d[^>]*>.*?<i class="lsc-tag lsc-tag-[rgpe]"/g), REP.chain.filter(r => r.tag).length, 'every step of the price chain shows its tag');
  check(/n\/d<\/b> amount not disclosed/.test(pays), 'n/d is explained');
  const lows = REP.chain.map(r => r.lo), rising = lows.every((v, i) => !i || v >= lows[i - 1]) && new Set(REP.chain.map(r => r.unit)).size === 1;
  eq(/each earns more than the one before/.test(X.lscBoardHtml(X.lscCx(SID, null, 'bd'), 'money')), rising, 'the Money page says each step earns more only when the data shows it');
}

/* ═══ 4. bars and words ═══ */
{
  const cx = X.lscCx(SID, null, 'ov'), sc = cx.sc, vals = [0.704, 1.55, 7.06, 64.95, 1263.27, 3660];
  check(sc.p(0.704) > 0 && sc.p(3660) <= 100, 'the smallest company still has a bar and the biggest fits');
  vals.slice(1).forEach((v, i) => check(sc.p(v) > sc.p(vals[i]), `the log scale rises at ${v}`));
  check(Math.abs((sc.p(70) - sc.p(7)) - (sc.p(700) - sc.p(70))) < 1e-9 && Math.abs(sc.p(70) - sc.p(7) - sc.ten) < 1e-9, 'equal multiples are equal lengths');
  ['ov', 'bd'].forEach(at => ['all', 'size'].forEach(mode => {
    const h = X.lscMapHtml(X.lscCx(SID, null, at), mode, at === 'bd'), tiles = h.match(/<(?:a|button)[^>]* class="lsc-mt.*?<span class="lsc-tr">.*?<\/span><\/(?:a|button)>/g) || h.match(/class="lsc-mt.*?<span class="lsc-tr">.*?<\/span>/g) || [];
    eq(tiles.length, CORE.companies.length, `${at} ${mode}: every company has a tile`);
    CORE.companies.forEach(c => {
      const tile = tiles.find(s => s.includes(`>${X.lscX(c.name)}<`)), bar = /class="lsc-bar/.test(tile || '');
      check(!!tile && bar === (c.size.v != null), `${at} ${mode}: ${c.id} ${c.size.v == null ? 'has no bar at all' : 'has a bar'}`);
      if (c.size.v == null) check(/size not known/.test(tile || ''), `${c.id}: says its size is not known`);
      if (c.size.v != null) check(new RegExp(`<small>${{ ev: 'EV', mcap: 'cap', value: 'round' }[c.size.kind]}</small>`).test(tile || ''), `${at}: ${c.id} says which measure its bar uses`);
    });
    const key = textOf(h.slice(0, 1) + X.lscBoardHtml(X.lscCx(SID, null, 'bd'), 'map'));
    check(/log scale/.test(key) && /enterprise value/.test(key) && /market value/.test(key) && /last closed private round/.test(key), 'the key says it is a log scale and names each measure');
  }));
  check(/\.lsc-tr:empty \{ background: none; \}/.test(CSS), 'an unknown value has no track either');
}
CORE.layers.forEach(L => {
  const cx = X.lscCx(SID, null, 'bd'), x = cx.lay.get(L.id), ids = x.cos.map(c => c.id);
  x.cols.forEach(col => {
    [1, -1].forEach(dir => {
      const kinds = X.lscSorted(ids, cx, col, dir).map(id => { const v = X.lscCell(cx.by.get(id), col); return v.n != null ? 0 : v.w ? 1 : 2; }), nums = X.lscSorted(ids, cx, col, dir).map(id => X.lscCell(cx.by.get(id), col).n).filter(v => v != null);
      if (col.f === 'txt' || col.f === 'date') eq(kinds.map(k => (k === 2 ? 1 : 0)).join(''), kinds.map(k => (k === 2 ? 1 : 0)).sort().join(''), `${L.id}.${col.k} ${dir}: blanks sort last`);
      else { eq(kinds.join(''), kinds.slice().sort().join(''), `${L.id}.${col.k} ${dir}: numbers, then words, then blanks`); eq(nums.every((v, i) => !i || (v - nums[i - 1]) * dir >= 0), true, `${L.id}.${col.k} ${dir}: sorted`); }
    });
  });
  const h = X.lscMatrix(cx, L.id, ids, {}), body = h.split('<tr class="lsc-mxr">').slice(1);
  body.forEach((r, i) => {
    const c = cx.by.get(ids[i]), tds = r.slice(0, r.indexOf('</tr>')).split(/<td /).slice(1);
    x.cols.forEach((col, j) => {
      const v = X.lscCell(c, col), bar = /class="lsc-bar"/.test(tds[j]);
      check(bar === (v.n != null && !!col.bar), `${L.id} ${c.id}.${col.k}: ${bar ? 'a bar it should not have' : 'a missing bar'}`);
      if (!v.t) check(textOf(tds[j].slice(tds[j].indexOf('>') + 1)).trim().startsWith(v.f ? 'not disclosed' : '—'), `${L.id} ${c.id}.${col.k}: unknown prints "${v.f ? 'not disclosed' : '—'}"`);
      if (v.f && v.t) check(new RegExp(`class="lsc-tag[^>]*>${v.f.tag}<`).test(tds[j]), `${L.id} ${c.id}.${col.k}: its tag ${v.f.tag} shows`);
      if (v.f && v.f.src) check(r.includes(X.lscX(v.f.src)), `${L.id} ${c.id}.${col.k}: its source is in the row's details`);
    });
  });
});
{                                                  // a wide spread of sizes uses a log bar and says so; a note goes by the figure it explains
  const neo = CORE.layers.find(L => L.cols.some(c => c.from === 'read'));
  if (neo) check(/<i class="lsc-log">log<\/i>/.test(X.lscMatrix(X.lscCx(SID, null, 'bd'), neo.id, X.lscLayerIds(X.lscCx(SID, null, 'bd'), neo.id), {})), 'the layer with a 100× spread marks its log-scale bars');
  CORE.companies.filter(c => c.note).forEach(c => { const cols = CORE.layers.find(L => L.id === c.layer).cols, k = X.lscNoteCols(c, cols); check(k.size > 0 && [...k].every(x => cols.some(y => y.k === x)), `${c.id}: its note sits by a figure`); if (/enterprise value/i.test(c.note)) check(k.has('ev') && cols.filter(y => y.calc && (y.calc.num === 'ev' || y.calc.den === 'ev')).every(y => k.has(y.k)), `${c.id}: its note about enterprise value marks every figure built on it`); });
}
{                                                  // the read: its word and gap, the plan beside it, the estimate mark, the carve-out
  CORE.companies.filter(c => c.read && c.read.word).forEach(c => {
    const t = X.lscTiles(X.lscCx(SID, c.id, 'tab')), plan = X.lscPlan(X.lscCx(SID, c.id, 'tab'), c);
    check(t.includes(c.read.word) && t.includes(X.lscGap(c.read.gap)), `${c.id}: the verdict shows its read and gap`);
    if (typeof c.read.plan === 'number') check(textOf(t).includes(`If its plan is built: ${plan.t}`), `${c.id}: what its price needs if its plan is built is beside the read`);
    if (c.read.est) check(/lsc-tag-e/.test(t), `${c.id}: an estimated read is tagged E`);
    if (c.carve && c.carve.v) { const w = X.lscWhy(X.lscCx(SID, c.id, 'tab'), c, { k: c.size.kind, from: 'live', f: 'usd_b', tip: '' }); check(w.includes(X.lscB(c.carve.v)) && w.includes(X.lscX(c.carve.note)), `${c.id}: its EV says what the map takes off`); check(/lsc-tag-e/.test((X.lscMapHtml(X.lscCx(SID, null, 'ov'), 'all', false).match(new RegExp(`>${X.lscX(c.name).replace(/[()]/g, '\\$&')}<.*?</span><span class="lsc-tr">`)) || [''])[0]), `${c.id}: a size after a carve-out is tagged E on the map`); }
  });
}

/* ═══ 5. pictures without overlaps ═══ */
const hit = (a, b) => a.x0 < b.x1 - 0.01 && b.x0 < a.x1 - 0.01 && a.y0 < b.y1 - 0.01 && b.y0 < a.y1 - 0.01;
[280, 320, 333, 375, 480, 620, 690, 870, 1390].forEach(w => [null].concat(CORE.companies.map(c => c.id)).forEach(id => {
  const g = X.lscRiskLayout(X.lscCx(SID, id, 'tab'), w), name = `risk map ${w}px, ${id || 'no company'}`;
  check(g.clean && g.pts.length === CORE.riskmap.pts.length && g.pts.every(p => p.put), `${name}: every point has a clear label`);
  g.pts.forEach((p, i) => {
    if (!p.put) return;
    const b = p.put.b;
    check(b.x0 >= g.L && b.x1 <= g.R && b.y0 >= g.T && b.y1 <= g.B, `${name}: "${p.lab}" leaves the plot`);
    g.pts.forEach((q, j) => {
      if (j > i && q.put) check(!hit(b, q.put.b), `${name}: "${p.lab}" overlaps "${q.lab}"`);
      if (j !== i) check(!hit(b, { x0: q.x - q.r, x1: q.x + q.r, y0: q.y - q.r, y1: q.y + q.r }), `${name}: "${p.lab}" covers the dot of "${q.lab}"`);
    });
  });
  const me = g.pts.find(p => p.me);
  if (id && CORE.riskmap.pts.some(p => p.id === id)) {
    check(me && me.lab === `${CORE.companies.find(c => c.id === id).name} · here` && me.put, `${name}: the open company keeps its full name, marked "here"`);
    const b = me && me.put && me.put.b, gap = b ? Math.hypot(Math.max(b.x0 - me.x, 0, me.x - b.x1), Math.max(b.y0 - me.y, 0, me.y - b.y1)) - me.r : 99;
    check(gap <= 40 && (gap <= 9.5) === !me.put.seg, `${name}: its label is ${gap.toFixed(0)}px from its dot${me && me.put && me.put.seg ? ', joined by a line' : ''}`);
  }
}));
[300, 333, 500, 700, 1000, 1390].forEach(w => [null, 'CRWV'].forEach(id => {
  const cx = X.lscCx(SID, id, 'bd'), g = X.lscStoryGeo(cx, w), svg = X.lscStorySvg(cx, w), ends = [...svg.matchAll(/<text class="lsc-pl1[^>]*y="([\d.]+)"/g)].map(m => +m[1]).sort((a, b) => a - b);
  eq(g.lines.length, REP.story.lines.length, `story ${w}: every line is drawn`);
  eq(g.ev.length, REP.story.events.length, `story ${w}: every event has a marker`);
  ends.slice(1).forEach((y, i) => check(y - ends[i] >= g.fs + 2, `story ${w}: end labels are ${(y - ends[i]).toFixed(1)}px apart`));
  g.ev.forEach(a => g.ev.forEach(b => { if (a.i < b.i && a.lane === b.lane) check(Math.abs(a.x - b.x) >= 20.9, `story ${w}: events ${a.i + 1} and ${b.i + 1} touch`); }));
  check(g.lines.every(l => l.pts.every(p => g.py(p[1]) >= g.T - 0.1 && g.py(p[1]) <= g.B + 0.1)), `story ${w}: every value fits the plot`);
  check(g.top <= 1.35 * Math.max(...g.lines.map(l => Math.max(...l.pts.map(p => p[1])))), `story ${w}: the axis leaves little empty room (${g.top})`);
  if (id) check(/ · here</.test(svg) && /class="lsc-ln [^"]* me"/.test(svg), `story ${w}: the open company's line says "here"`);
  const jumps = [count(svg, /data-lsc-jump=/g), count(X.lscRailSvg(cx, w), /data-lsc-jump=/g)];
  eq(jumps, w < 640 ? [0, 0] : [REP.story.events.length, REP.dates.length], `markers ${w}px: ${w < 640 ? 'labels only on a phone (the rows below are the buttons)' : 'each opens its row'}`);
  check(w >= 640 || !/class="lsc-hit"/.test(svg), `markers ${w}px: no small tap target is left on a phone`);
  const r = X.lscRailGeo(cx, w), rs = X.lscRailSvg(cx, w);
  eq([r.L.length, count(rs, /class="lsc-evm/g), count(rs, /class="lsc-evm est/g)], [REP.dates.length, REP.dates.length, REP.dates.filter(d => !d.ok).length], `rail ${w}: every date, projected ones marked`);
  r.L.forEach(a => r.L.forEach(b => { if (a.n < b.n && a.lane === b.lane) check(Math.abs(a.x - b.x) >= 22.9, `rail ${w}: ${a.n} and ${b.n} touch`); }));
  r.L.slice(1).forEach((x, i) => check(x.t >= r.L[i].t, `rail ${w}: in date order`));
}));
{
  const cx = X.lscCx(SID, null, 'bd');
  eq(X.lscMoved(cx), 'Why it fell', 'the page is named for what happened');
  const up = clone(REP), mix = clone(REP), bench = REP.story.lines.filter(s => !CORE.companies.some(c => c.sym === s));
  Object.values(up.story.paths).forEach(p => { p[p.length - 1][1] = 180; });
  X.LSC.R.up = up; X.LSC.C.up = CORE; X.LSC.R.mix = mix; X.LSC.C.mix = CORE;
  mix.story.paths[REP.story.lines.find(s => !bench.includes(s))].slice(-1)[0][1] = 150;
  eq([X.lscMoved(X.lscCx('up', null, 'bd')), X.lscMoved(X.lscCx('mix', null, 'bd'))], ['Why it rose', 'What moved it'], 'a sector that rose, or split, is named so');
  bench.forEach(s => check(/class="lsc-ln ref"/.test(X.lscStorySvg(cx, 900)), `${s} (not a company here) is the dashed reference line`));
  check([...X.lscRiskSvg(cx, 333).matchAll(/class="lsc-hit" [^>]*r="(\d+)"/g)].every(m => +m[1] * 2 >= 32), 'risk map: every point is at least 32px to tap');
  check(/\.lsc-root \{[^}]*--lsc-ref: var\(--cvc-orange/.test(CSS) && /\.lsc-ln\.ref \{[^}]*var\(--lsc-ref\)/.test(CSS) && /\.lsc-rf \{[^}]*var\(--lsc-ref\)/.test(CSS), 'reference lines are --cvc-orange');
}

/* ═══ 6. hostile, missing and different data ═══ */
const EVIL = '<img src=x onerror=alert(1)>"\'&`</script><b>', EVURL = 'javascript:alert(1)//';
function poison(v, k) {
  if (Array.isArray(v)) return v.map(x => poison(x, k));
  if (v && typeof v === 'object') { const o = {}; Object.keys(v).forEach(x => { o[x] = poison(v[x], x); }); return o; }
  if (k === 'src' || k === 'u' || k === 'page' || k === 'href') return k === 'src' ? EVURL : v === null ? v : EVURL;
  if (typeof v === 'string' && !['schema', 'id', 'sym', 'layer', 'kind', 'tag', 'f', 'from', 'to', 'k', 'dir', 'd', 'num', 'den', 'on', 'word', 'go', 'unit', 'as_of', 'prices_as_of', 'start', 'yr', 'date', 'peak_d', 'built', 'lines', 'skip', 'rivals', 'ids', 'alias', 'join'].includes(k)) return v + EVIL;
  return v;
}
function raw(html, label) {
  scan(html, label);
  check(!/<img|<script|<\/script|onerror=alert\(1\)>/i.test(html.replace(/&lt;/g, '')), `${label}: hostile text became a tag`);
  check(!/href="[^"]*javascript/i.test(html) && !/data="[^"]*javascript/i.test(html), `${label}: a javascript: address became a link`);
}
{
  const { X: Z } = makeCtx({ ig: true }), bad = poison(CORE), rep = poison(REP);
  bad.companies.forEach(c => { c.live = clone(CORE.companies.find(x => x.id === c.id).live); });
  rep.chain.forEach(r => { r.k += EVIL; }); rep.debates.forEach(r => { r.k += EVIL; });
  const { X: C2 } = { X: Z };
  put(C2, SID, bad, rep);
  C2.LSC.S = { symbol: 'X' + EVIL };
  CORE.companies.slice(0, 12).concat(CORE.companies.filter(c => !c.sym)).forEach(c => {
    raw(C2.lscPrivHtml(C2.lscCx(SID, c.id, 'tab'), c.id), `hostile ${c.id} panel`);
    if (c.sym) { raw(C2.lscOvHtml(C2.lscCx(SID, c.id, 'ov')), `hostile ${c.id} Overview`); raw(C2.lscTabHtml(C2.lscCx(SID, c.id, 'tab')), `hostile ${c.id} tab`); }
  });
  C2.lscPages(C2.lscCx(SID, 'CORZ', 'bd')).forEach(p => raw(C2.lscBoardHtml(C2.lscCx(SID, 'CORZ', 'bd'), p[0]), `hostile board ${p[0]}`));
  /* hostile ids, symbols, kinds and layer ids too */
  const W = toy([{ from: 'x' + EVIL, to: 'y', kind: 'rent', bn: 4, label: EVIL, tag: EVIL, src: EVURL }, { from_name: EVIL, to: 'y', kind: 'lease', bn: 4 }], ['x' + EVIL, 'y']);
  W.layers[0].id = 'a' + EVIL; W.layers[0].cols = [{ k: 'ev' + EVIL, lab: EVIL, f: 'usd_b', from: 'live', bar: true, tip: EVIL }]; W.companies.forEach(c => { c.layer = 'a' + EVIL; c.cells = { ['ev' + EVIL]: 4 }; c.read = { needs: 3, has: 2, gap: 0.5, word: EVIL }; c.size.note = EVIL; });
  W.riskmap = { x: EVIL, y: EVIL, quads: [EVIL, EVIL, EVIL, EVIL], pts: [{ id: 'y', x: 4, y: 4, why: EVIL }, { label: EVIL, x: 9, y: 1, why: EVIL }] };
  put(C2, 'toy', W, {});
  ['x' + EVIL, 'y'].forEach(id => { raw(C2.lscOvHtml(C2.lscCx('toy', id, 'ov')), 'hostile ids: Overview'); raw(C2.lscTabHtml(C2.lscCx('toy', id, 'tab')), 'hostile ids: tab'); });
  C2.lscPages(C2.lscCx('toy', 'y', 'bd')).forEach(p => raw(C2.lscBoardHtml(C2.lscCx('toy', 'y', 'bd'), p[0]), `hostile ids: board ${p[0]}`));
}
{                                                  // each block can be missing: its page goes, everything else still draws
  const gone = [['verdict', 'map', 1], ['links', 'pays', 0], ['riskmap', 'map', 1], ['conc', 'pays', 1], ['reads', 'value', 1], ['report', 'report', 1]];
  gone.forEach(([k, pg, stays]) => {
    const D = clone(CORE); delete D[k];
    const R = k === 'report' ? Object.assign(clone(REP), { method: undefined, sources: undefined }) : REP;
    put(X, 'm1', D, R);
    const pages = X.lscPages(X.lscCx('m1', 'CORZ', 'bd')).map(p => p[0]);
    if (k === 'report') check(!pages.includes('report'), 'no report block: no report page');
    else if (!stays) check(pages.includes('compare'), `no ${k}: the other pages stay`);
    pages.forEach(p => scan(X.lscBoardHtml(X.lscCx('m1', 'CORZ', 'bd'), p), `no ${k}: board ${p}`));
    ['CORZ', 'SPCX', 'NVDA'].filter(id => CORE.companies.some(c => c.id === id)).forEach(id => { X.LSC.S = { symbol: id }; scan(X.lscTabHtml(X.lscCx('m1', id, 'tab')), `no ${k}: ${id} tab`); scan(X.lscOvHtml(X.lscCx('m1', id, 'ov')), `no ${k}: ${id} Overview`); X.LSC.S = null; });
  });
  const pageOf = { chain: null, market: 'market', story: 'why', debates: 'debates' };
  Object.entries(pageOf).forEach(([k, pg]) => { const R = clone(REP); delete R[k]; put(X, 'm2', CORE, R); const pages = X.lscPages(X.lscCx('m2', null, 'bd')).map(p => p[0]); if (pg) check(!pages.includes(pg), `no ${k}: no ${pg} page`); pages.forEach(p => scan(X.lscBoardHtml(X.lscCx('m2', null, 'bd'), p), `no ${k}: board ${p}`)); });
  const R3 = clone(REP); ['chain', 'grids'].forEach(k => delete R3[k]); put(X, 'm3', CORE, R3); check(!X.lscPages(X.lscCx('m3', null, 'bd')).some(p => p[0] === 'money'), 'no chain and no grids: no Money page');
  const R4 = clone(REP); ['dates', 'kills', 'helps'].forEach(k => delete R4[k]); put(X, 'm4', CORE, R4); check(!X.lscPages(X.lscCx('m4', null, 'bd')).some(p => p[0] === 'dates'), 'no dates and no kill-switches: no Dates page');
  const D5 = clone(CORE); delete D5.conc; D5.links = []; put(X, 'm5', D5, REP); check(!X.lscPages(X.lscCx('m5', null, 'bd')).some(p => p[0] === 'pays'), 'no links and no concentration: no Who pays whom page');
  put(X, 'm6', CORE, null);                        // the report file failed to load: the core's own pages still show
  const p6 = X.lscPages(X.lscCx('m6', 'CORZ', 'bd')).map(p => p[0]);
  eq(p6.filter(p => ['map', 'pays', 'compare', 'value', 'report'].includes(p)), ['map', 'pays', 'compare', 'value', 'report'], 'no report file: the core pages remain');
  p6.forEach(p => scan(X.lscBoardHtml(X.lscCx('m6', 'CORZ', 'bd'), p), `no report file: board ${p}`));
  /* every number missing, then every list empty */
  const blank = (v, k) => (Array.isArray(v) ? v.map(x => blank(x)) : v && typeof v === 'object' ? Object.fromEntries(Object.entries(v).map(([a, b]) => [a, blank(b, a)])) : typeof v === 'number' ? null : v);
  const D7 = blank(clone(CORE)), R7 = blank(clone(REP));
  D7.companies.forEach(c => { c.size = { v: null, kind: null, note: '' }; });
  put(X, 'm7', D7, R7);
  ['CORZ', 'CRWV', 'NVDA'].filter(id => D7.companies.some(c => c.id === id)).forEach(id => { X.LSC.S = { symbol: id }; const t = X.lscTabHtml(X.lscCx('m7', id, 'tab')), ov = X.lscOvHtml(X.lscCx('m7', id, 'ov')); scan(t, `no numbers: ${id} tab`); scan(ov, `no numbers: ${id} Overview`); eq(count(ov, /class="lsc-bar/g), 0, `no numbers: ${id} draws no bar at all`); X.LSC.S = null; });
  X.lscPages(X.lscCx('m7', null, 'bd')).forEach(p => scan(X.lscBoardHtml(X.lscCx('m7', null, 'bd'), p[0]), `no numbers: board ${p[0]}`));
  ['CORZ', 'CRWV'].filter(id => D7.companies.some(c => c.id === id)).forEach(id => { X.LSC.mode = 'money'; const h = X.lscFlows(X.lscCx('m7', id, 'tab'), id) + X.lscTabHtml(X.lscCx('m7', id, 'tab')); X.LSC.mode = 'all'; check(!/\$0(?![.\d])/.test(textOf(h).replace(/\$0\.\d/g, '')), `no numbers: ${id} never prints an unknown amount as $0: ${(textOf(h).match(/.{30}\$0(?![.\d]).{10}/) || [''])[0]}`); });
  const bare = { schema: 'landscape-v1', id: 'bare', label: 'Bare', title: 'Bare sector', layers: [{ id: 'q', label: 'Only layer' }], companies: [{ id: 'one', sym: 'ONE', name: 'One Co', layer: 'q' }, { id: 'stray', sym: null, name: 'Stray', layer: 'missing-layer', rivals: ['one', 'ghost'], risks: null, facts: null, live: null }], links: [{ from: 'one', to: 'ghost', kind: 'rent', bn: 1 }, null, {}] };
  put(X, 'bare', bare, undefined);
  X.LSC.S = { symbol: 'ONE' };
  ['one', 'stray'].forEach(id => { scan(X.lscOvHtml(X.lscCx('bare', id, 'ov')), `bare sector: ${id} Overview`); scan(X.lscTabHtml(X.lscCx('bare', id, 'tab')), `bare sector: ${id} tab`); scan(X.lscPrivHtml(X.lscCx('bare', id, 'tab'), id), `bare sector: ${id} panel`); });
  check(/ghost/.test(X.lscFlows(X.lscCx('bare', 'one', 'tab'), 'one')) && !/data-cvgo="ghost"/.test(X.lscFlows(X.lscCx('bare', 'one', 'tab'), 'one')), 'a link to an unknown company is a plain label');
  X.LSC.S = null;
  X.lscPages(X.lscCx('bare', 'one', 'bd')).forEach(p => scan(X.lscBoardHtml(X.lscCx('bare', 'one', 'bd'), p[0]), `bare sector: board ${p[0]}`));
  check(!errors.length, `errors were logged on damaged data: ${errors[0]}`);
}
{                                                  // a different sector, in other units, with nine layers: no code change
  const layers = ['Wafer makers', 'DRAM makers', 'NAND makers', 'Equipment', 'Modules (assembly)', 'Controllers', 'Big buyers', 'Materials', 'Distributors'].map((label, i) => ({ id: `m${i}`, label, role: `Role of ${label}`, pay: `$${i + 1}.50 per GB`, risk: 'Prices swing', sort: { k: 'share', dir: 'desc' },
    cols: [{ k: 'mcap', lab: 'Mkt cap', f: 'usd_b', from: 'live', bar: true }, { k: 'share', lab: 'Bit share', f: 'pct', from: 'fact', bar: true }, { k: 'bits', lab: 'Bits, EB', f: 'int', from: 'fact' }, { k: 'fab', lab: 'New fab', f: 'date', from: 'fact' }, { k: 'sgn_ev', lab: 'Orders ÷ EV', f: 'x', from: 'calc', calc: { num: 'orders', den: 'ev' } }, { k: 'needs', lab: 'Price needs', f: 'usd_m', from: 'read' }, { k: 'gap', lab: 'Gap', f: 'pct', from: 'read' }] }));
  const companies = layers.reduce((s, L, i) => s.concat([0, 1].map(n => ({ id: `c${i}${n}`, sym: n || i % 3 ? `S${i}${n}.KS` : null, alias: [], name: `Maker ${i}-${n}`, layer: L.id, role: 'Makes chips', facts: { share: { v: 10 + i * 3, tag: 'R', unit: '%', src: 'https://example.com/a' }, bits: { v: n ? null : 35, t: n ? 'about 20' : undefined, tag: 'P', unit: 'EB' }, fab: { t: '2027-06', tag: 'G' }, orders: { v: 4, tag: 'R', unit: '$B' } },
    rivals: [`c${i}${1 - n}`, `c${(i + 1) % 9}0`], risks: [{ t: 'Prices fall', num: '−40%', tag: 'R' }], watch: [{ d: '2027', t: 'New fab' }], live: { mcap: 10 * (i + 1), ev: 8 * (i + 1), off_high: n ? 5 : -30 - i }, size: { v: 10 * (i + 1), kind: 'mcap', note: '' }, cells: { mcap: 10 * (i + 1), share: 10 + i * 3, bits: n ? 'about 20' : 35, fab: '2027-06', sgn_ev: 4 / (8 * (i + 1)), needs: 3.5, gap: -0.2 }, read: { needs: 3.5, has: 4.4, gap: -0.2, word: 'Undemanding', plan: null, basis: 'contract price', est: false, peak: 6 }, go: null, note: null, kill: '' }))), []);
  const core = { schema: 'landscape-v1', id: 'memory', label: 'Memory', title: 'Memory chips', as_of: '2026-11-30', prices_as_of: '2026-11-27', verdict: { head: 'Prices turned', text: 'Short.', tiles: [{ v: '+40%', l: 'contract price', tag: 'R' }] }, reads: { title: 'Price against cost', unit: '$ per GB', needs: 'Price needs', has: 'Earns', floor: { v: 3, lab: 'cash cost' } }, layers, companies,
    links: [{ from: 'c60', to: 'c10', kind: 'supply', bn: 12, label: 'Three-year supply', tag: 'R', src: 'https://example.com/b' }, { from: 'c60', to: 'c10', kind: 'backstop', bn: 3, label: 'Will buy what is left over', tag: 'R' }, { from: 'c60', to: 'c11', kind: 'investment', bn: null, label: 'Bought shares', tag: 'P' }], riskmap: { x: 'Price risk', y: 'Funding risk', quads: ['a', 'b', 'c', 'd'], pts: companies.slice(0, 12).map((c, i) => ({ id: c.id, x: i % 4 * 3, y: i * 0.8, why: 'why' })) }, conc: [{ id: 'c10', share: 40, basis: 'one buyer', tag: 'E' }], report: { title: 'Memory overview', items: [], page: '/research/memory/' } };
  const rep = { chain: [{ k: 'Cash cost', lo: 2, hi: 3, unit: '$ per GB', layer: 'm1', note: 'n' }, { k: 'Wafer', lo: 9000, hi: 12000, unit: '$ per wafer', layer: null }], grids: [{ id: 'g', title: 'Margin by price', rows: ['$3', '$5'], cols: ['2026', '2027'], cells: [[10, 20], [30, null]], f: 'pct' }], market: { tiles: [{ v: '$200B', l: 'sales', tag: 'R' }] },
    story: { title: 'Prices doubled', start: '2026-01-02', lines: ['S01.KS', 'SOX'], events: [{ d: '2026-03-02', t: 'Cut' }], paths: { 'S01.KS': [['2026-01-02', 100], ['2026-06-02', 260]], SOX: [['2026-01-02', 100], ['2026-06-02', 130]] } }, dates: [{ d: '2027-02', t: 'Results', why: 'w', ids: ['c10'], ok: false }], debates: [{ k: 'Is it a supercycle?', lean: 0.5, bull: 'b', bear: 'r', read: 'x' }], deals: [], method: ['m'], sources: [] };
  put(X, 'memory', core, rep);
  const pages = X.lscPages(X.lscCx('memory', 'c10', 'bd'));
  eq(pages.map(p => p[0]), PAGES, 'a memory sector gets every page');
  eq(pages.find(p => p[0] === 'why')[1], 'Why it rose', 'and its story page is named for a rise');
  X.LSC.S = { symbol: 'S10.KS' };
  let all = '';
  pages.forEach(p => { const h = X.lscBoardHtml(X.lscCx('memory', 'c10', 'bd'), p[0]); scan(h, `memory board ${p[0]}`); all += h; });
  companies.forEach(c => { const t = X.lscTabHtml(X.lscCx('memory', c.id, 'tab')), o = X.lscOvHtml(X.lscCx('memory', c.id, 'ov')); scan(t, `memory ${c.id} tab`); scan(o, `memory ${c.id} Overview`); all += t + o; });
  X.LSC.S = null;
  /* its only contracts are supply, so no word about rents, leases, halls or building may be printed, spoken or shown on hover */
  const AI = /\bMW\b|\bGPU|neocloud|landlord|hyperscal|\brents?\b|\bleases?\b|\btenants?\b|\bhalls?\b|\bbuildings?\b|\bcapacity\b|\bmegawatt/i, seen = textOf(all) + ' ' + (all.match(/(?:data-tip|aria-label)="[^"]*"/g) || []).join(' ');
  check(!AI.test(seen), `AI-compute words appear in the memory sector: ${(new RegExp(`.{0,30}(?:${AI.source}).{0,20}`, 'i').exec(seen) || [''])[0]}`);
  check(!/none disclosed, either way/.test(all) && /Supply only; tap an amount/.test(all) && />Supply, guarantees and stakes</.test(all), 'it is told about supply, guarantees and stakes, never about rents it does not have');
  check(!/earns more than the one before/.test(all), 'its two steps are in different units, so nothing is claimed about their order');
  check(/\$3\.50/.test(all) && /\$12,000|12,000/.test(all) && /class="lsc-mr lsc-u8/.test(all), 'its own units print, and the ninth layer is grey');
}
{                                                  // the report page: with and without the files, and only same-site ones
  const F = it => Object.assign(clone(CORE.report || {}), { items: it });
  const pdf = { kind: 'pdf', href: 'downloads/sector-overview-2026-11.pdf', label: 'Report', fmt: 'PDF', size: '1.7 MB', pages: 15 }, xl = { kind: 'xlsx', href: 'downloads/sector-overview-2026-11.xlsx', label: 'Workbook', fmt: 'Excel', size: '116 KB' };
  const draw = rep => { const D = Object.assign(clone(CORE), { report: rep }); put(X, 'rp', D, REP); return X.lscBoardHtml(X.lscCx('rp', null, 'bd'), 'report'); };
  const none = draw(F([])), both = draw(F([pdf, xl])), evil = draw(F([{ kind: 'pdf', href: 'https://evil.example/x.pdf', label: 'x' }, { kind: 'xlsx', href: 'downloads/../../secret', label: 'y' }, null]));
  [['none', none], ['both', both], ['evil', evil]].forEach(([n, h]) => scan(h, `report page (${n})`));
  check(!/data-lsc-pdf=/.test(none) && !/downloads\//.test(none) && /Read it as a web page/.test(none), 'no files: no embed, no file buttons, the web version still links');
  check(/data-lsc-pdf="downloads\/sector-overview-2026-11\.pdf"/.test(both) && /Open the PDF/.test(both) && /15 pages/.test(both) && /Workbook/.test(both) && !/Open the PDF[^<]*<small>PDF/.test(both), 'both files: the PDF opens, embeds and downloads, and the workbook downloads');
  check(!/<object|<iframe/.test(both), 'the PDF itself is mounted later, on wide screens only, so a phone never downloads it');
  check(!/evil\.example|secret/.test(evil), 'only same-site downloads are offered');
  const tabBoth = (() => { const D = Object.assign(clone(CORE), { report: F([pdf, xl]) }); put(X, 'rp', D, REP); X.LSC.S = { symbol: 'CORZ' }; const h = X.lscTabHtml(X.lscCx('rp', CORE.companies.find(c => c.sym).id, 'tab')); X.LSC.S = null; return h; })();
  check(/data-cvboard="sectors"/.test(tabBoth) && /downloads\/sector-overview-2026-11\.pdf/.test(tabBoth) && /downloads\/sector-overview-2026-11\.xlsx/.test(tabBoth), 'the tab links the board, the PDF and the workbook');
  check(/window\.innerWidth >= 900/.test(SRC), 'the embed needs a wide screen');
}
{                                                  // text off and on: the words stay in the page, every tap is labelled
  const h = X.lscBoardHtml(X.lscCx(SID, null, 'bd'), 'debates'), n = count(h, /<div class="lsc-tx">/g);
  check(n >= REP.debates.length && !/lsc-text-on/.test(h), 'debates: each one keeps both sides in the page, closed');
  X.LSC.txt = true;
  const on = X.lscBoardHtml(X.lscCx(SID, null, 'bd'), 'debates');
  X.LSC.txt = false;
  check(/class="lsc-root lsc-bd1 lsc-text-on"/.test(on) && !/aria-expanded="false"/.test(on) && /Text On/.test(on), 'Text On opens every tap and says so to screen readers');
  check(/\.lsc-tx \{ display: none; \}/.test(CSS) && /\.lsc-text-on \.lsc-t > \.lsc-tx/.test(CSS), 'the closed text is hidden with CSS only');
}

/* ═══ 7. show, hide, load ═══ */
(async () => {
  const json = d => Promise.resolve({ ok: true, json: () => Promise.resolve(clone(d)) });
  const serve = (over) => u => {
    if (over && over[u] !== undefined) return over[u] === null ? Promise.resolve({ ok: false }) : json(over[u]);
    if (/landscapes\.json$/.test(u)) return json(IDX);
    if (/\.report\.json$/.test(u)) return json(REP);
    if (/landscape\/[^/]+\.json$/.test(u)) return json(CORE);
    return Promise.resolve({ ok: false });
  };
  const btn = () => ({ hidden: true, classList: { s: new Set(), toggle(c, on) { if (on) this.s.add(c); else this.s.delete(c); } } });
  const scene = (o) => { const p = Object.assign({ els: { 'cv-lsc': el('cv-lsc'), 'cv-lscp': el('cv-lscp') }, btns: [btn()], CV: { sec: 'overview', S: null, board: '' }, secCalls: [], goCalls: [], fetch: serve() }, o); return Object.assign(makeCtx(p), { o: p }); };
  const covered = Object.keys(IDX.by).find(s => IDX.by[s].length === 1 && IDX.by[s][0][1] === s) || Object.keys(IDX.by)[0];
  const dev = { location: { href: 'http://127.0.0.1:8799/?dev=1' } };

  /* not live, not dev: nothing is fetched, shown or registered; a stray link falls back */
  let s = scene({ CV: { sec: 'landscape', S: null } });
  s.X.lscRender({ symbol: covered });
  await s.flush();
  eq(s.fetched, [], 'not live: no request at all');
  check(s.o.btns[0].hidden && s.o.els['cv-lsc'].hidden && !(s.ctx.CV_BOARDS || []).length, 'not live: no tab button, no card, no board');
  eq(s.o.secCalls, ['overview'], 'not live: &sec=landscape falls back to Overview');

  /* live (the flag flipped) behaves as dev does */
  s = scene({ live: true });
  s.X.lscRender({ symbol: covered });
  await s.flush();
  check(!s.o.btns[0].hidden && !s.o.els['cv-lsc'].hidden, 'live: the tab button and the card show');

  /* dev, covered, on Overview: index, then the core after the first paint; never the report */
  s = scene(dev);
  s.X.lscRender({ symbol: covered });
  await new Promise(r => setImmediate(r));
  eq(s.fetched.map(u => u.split('/').pop()), ['landscapes.json'], 'the index is read first');
  await new Promise(r => setImmediate(r)); await new Promise(r => setImmediate(r));
  eq(s.fetched.filter(u => /landscape\//.test(u)).length, 0, 'the core waits for the first paint');
  check(!s.o.els['cv-lsc'].hidden && /cv-skel/.test(s.o.els['cv-lsc'].innerHTML), 'meanwhile the card says it is loading');
  await s.flush();
  eq(s.fetched.map(u => u.replace(/^data\//, '')), ['landscapes.json', `landscape/${SID}.json`], 'then the core, and not the report');
  check(!s.o.btns[0].hidden && s.o.btns[0].classList.s.has('lsc-on'), 'the tab button shows');
  check(/data-lsc-root="ov"/.test(s.o.els['cv-lsc'].innerHTML) && s.o.els['cv-lscp'].innerHTML === '', 'the card is painted; the hidden tab is not');
  s.ctx.CV.sec = 'landscape';
  s.X.lscRedraw();
  check(/data-lsc-root="tab"/.test(s.o.els['cv-lscp'].innerHTML), 'the tab paints when it shows');
  s.o.els['cv-lsc'].innerHTML += '<!--kept-->'; s.X.lscRender({ symbol: covered }); await s.flush();
  check(/<!--kept-->/.test(s.o.els['cv-lsc'].innerHTML), 'a repeat call does not repaint');
  eq(s.fetched.length, 2, 'and nothing is fetched twice');

  /* a tab in the background draws no frames: the card still loads, and only once */
  s = scene(dev); s.ctx.requestAnimationFrame = () => 0;
  s.X.lscRender({ symbol: covered });
  await s.flush();
  check(/data-lsc-root="ov"/.test(s.o.els['cv-lsc'].innerHTML), 'with no frames drawn, the card still loads');
  eq(s.fetched.filter(u => /landscape\//.test(u)).length, 1, 'and the core is read once');

  /* dev, uncovered: only the index; the button and the card stay hidden; &sec=landscape falls back */
  s = scene(Object.assign({}, dev, { CV: { sec: 'landscape', S: null } }));
  s.X.lscRender({ symbol: 'ZZZZ-NOT-COVERED' });
  await s.flush();
  eq(s.fetched.map(u => u.split('/').pop()), ['landscapes.json'], 'uncovered: the index alone');
  check(s.o.btns[0].hidden && s.o.els['cv-lsc'].hidden, 'uncovered: nothing shows');
  eq(s.o.secCalls, ['overview'], 'uncovered: &sec=landscape falls back to Overview');
  ['constructor', '__proto__', 'toString', ''].forEach(sym => eq(s.X.lscHits(sym), [], `the symbol "${sym}" is not covered`));

  /* opened straight on the tab: the core is read at once and painted */
  s = scene(Object.assign({}, dev, { CV: { sec: 'landscape', S: null } }));
  s.X.lscRender({ symbol: covered });
  await s.flush();
  check(/data-lsc-root="tab"/.test(s.o.els['cv-lscp'].innerHTML) && /data-lsc-root="ov"/.test(s.o.els['cv-lsc'].innerHTML), 'a deep link to the tab paints both');
  eq(s.o.secCalls, [], 'and never falls back');

  /* an alias symbol opens the company it stands for */
  const alias = Object.keys(IDX.by).find(k => IDX.by[k][0][1] !== k);
  if (alias) {
    s = scene(dev); s.X.lscRender({ symbol: alias }); await s.flush();
    const nm = CORE.companies.find(c => c.id === IDX.by[alias][0][1]).name;
    check(new RegExp(`lsc-mt me[^>]*aria-label="${nm},`).test(s.o.els['cv-lsc'].innerHTML), `${alias} opens ${nm}`);
  }

  /* failures: the index is retried on the next open; a missing core hides the card and says so on the tab */
  let down = true;
  s = scene(Object.assign({}, dev, { fetch: u => (down && /landscapes\.json/.test(u) ? Promise.resolve({ ok: false }) : serve()(u)) }));
  s.X.lscRender({ symbol: covered }); await s.flush();
  check(s.o.btns[0].hidden && s.o.els['cv-lsc'].hidden, 'no index: nothing shows');
  down = false; s.X.lscRender({ symbol: covered }); await s.flush();
  check(!s.o.btns[0].hidden && /data-lsc-root="ov"/.test(s.o.els['cv-lsc'].innerHTML), 'the next open reads the index again');
  s = scene(Object.assign({}, dev, { CV: { sec: 'landscape', S: null }, fetch: serve({ [`data/landscape/${SID}.json`]: null }) }));
  s.X.lscRender({ symbol: covered }); await s.flush();
  check(s.o.els['cv-lsc'].hidden && /could not be loaded/.test(s.o.els['cv-lscp'].innerHTML), 'no core: the card hides and the tab says so');
  let coreDown = true;
  s = scene(Object.assign({}, dev, { CV: { sec: 'landscape', S: null }, fetch: u => (coreDown && u === `data/landscape/${SID}.json` ? Promise.resolve({ ok: false }) : serve()(u)) }));
  s.X.lscRender({ symbol: covered }); await s.flush();
  check(/could not be loaded/.test(s.o.els['cv-lscp'].innerHTML), 'a failed core says so');
  coreDown = false; s.X.lscRedraw(); await s.flush();
  check(/data-lsc-root="tab"/.test(s.o.els['cv-lscp'].innerHTML), 'showing the tab again tries again, as the message says');
  s = scene(Object.assign({}, dev, { fetch: serve({ [`data/landscape/${SID}.json`]: { schema: 'other', layers: [], companies: [] } }) }));
  s.X.lscRender({ symbol: covered }); await s.flush();
  check(s.o.els['cv-lsc'].hidden, 'a file with the wrong schema is refused');

  /* a company in two sectors picks one, on the card and on the tab */
  const two = clone(IDX); two.sectors.push({ id: 'second', label: 'Second sector', title: 'Second', n: 1, page: '' }); two.by[covered] = [[SID, IDX.by[covered][0][1]], ['second', IDX.by[covered][0][1]]];
  s = scene(Object.assign({}, dev, { fetch: serve({ 'data/landscapes.json': two }) }));
  s.X.lscRender({ symbol: covered }); await s.flush();
  eq(count(s.o.els['cv-lsc'].innerHTML, /data-lsc-pick="/g), 2, 'two sectors: the card shows both chips');
  s.X.LSC.pick[covered] = 'second'; s.X.lscRender({ symbol: covered }, true); await s.flush();
  check(s.fetched.some(u => /landscape\/second\.json/.test(u)), 'picking the other one reads its file');

  /* the board: registered once, reads the core and the report, marks the open company, remembers its page */
  s = scene(Object.assign({}, dev, { CV: { sec: 'market', board: 'sectors', S: null }, boot: '#company=CORZ&sec=market&board=sectors&lsid=' + SID + '&lspg=value', location: { href: 'http://127.0.0.1:8799/?dev=1', hash: '#company=CORZ&sec=market&board=sectors' } }));
  const reg = s.ctx.CV_BOARDS.filter(b => b.id === 'sectors');
  eq([reg.length, reg[0].label, reg[0].order], [1, 'Sector landscapes', 55], 'the board is registered once');
  const host = el('board');
  reg[0].render(host, null);
  await s.flush();
  eq(s.fetched.map(u => u.replace(/^data\//, '')).sort(), ['landscapes.json', `landscape/${SID}.json`, `landscape/${SID}.report.json`].sort(), 'the board reads the index, the core and the report');
  check(/data-lsc-pg0="value"/.test(host.innerHTML) && !/data-lsc-bsid=/.test(host.innerHTML), 'a deep link opens its page; one sector shows no sector chips');
  check(s.replaced.some(h => h === `#company=CORZ&sec=market&board=sectors&lsid=${SID}&lspg=value`), `the page stays in the address: ${s.replaced.slice(-1)[0]}`);
  eq(JSON.parse(s.ls._m['lsc.board.v1']), [SID, 'value'], 'the last page is remembered');
  const host2 = el('board2');
  s.X.LSC.bpg = ''; s.X.LSC.bsid = ''; s.ctx.location.hash = '#company=CORZ&sec=market&board=sectors';
  reg[0].render(host2, { symbol: covered }); await s.flush();
  check(/data-lsc-pg0="value"/.test(host2.innerHTML), 'a later visit opens the remembered page');
  const host3 = el('board3');
  s.X.LSC.bpg = 'map'; reg[0].render(host3, { symbol: covered }); await s.flush();
  eq(count(host3.innerHTML, /class="lsc-mt me/g), 1, 'the board marks the open company on its map, once');
  check(new RegExp(`class="lsc-mt me[^>]*data-cvgo="${covered.replace(/[.]/g, '\\.')}"`).test(host3.innerHTML), `and it is ${covered} that is marked`);
  reg[0].render(host3, null); await s.flush();
  eq(count(host3.innerHTML, /class="lsc-mt me/g), 0, 'with no company open, nothing is marked');
  s.X.LSC.bpg = 'value';
  /* another board's address, and a company page's, are left alone */
  s.ctx.CV.board = 'compute'; s.ctx.location.hash = '#company=CORZ&sec=market&board=compute'; const before = s.replaced.length; s.X.lscSyncHash();
  s.ctx.CV.board = 'sectors'; s.ctx.CV.sec = 'overview'; s.ctx.location.hash = '#company=CORZ'; s.X.lscSyncHash();
  eq(s.replaced.length, before, "other boards' and pages' addresses are never touched");
  /* a pasted link to another page is followed, our own address is not read back as a request */
  s.ctx.CV.sec = 'market'; s.ctx.location.hash = `#company=CORZ&sec=market&board=sectors&lsid=${SID}&lspg=dates`; s.X.lscBoardRedraw(); await s.flush();
  eq(s.X.LSC.bpg, 'dates', 'a pasted page link is followed');
  s.X.LSC.bpg = 'map'; s.X.lscLatch(); eq(s.X.LSC.want, null, 'the address this board wrote is not a request');
  s.ctx.location.hash = '#company=CORZ&sec=market&board=sectors&lsid=<x>&lspg=nonsense'; s.X.LSC.want = null; s.X.lscLatch(); reg[0].render(el('b3'), null); await s.flush();
  check(PAGES.includes(s.X.LSC.bpg) && s.X.LSC.bsid === SID, 'an unknown page or sector in the address is ignored');
  /* two sectors: sector chips */
  s = scene(Object.assign({}, dev, { CV: { sec: 'market', board: 'sectors', S: null }, fetch: serve({ 'data/landscapes.json': two }) }));
  const h4 = el('b4'); s.ctx.CV_BOARDS.find(b => b.id === 'sectors').render(h4, null); await s.flush();
  eq(count(h4.innerHTML, /data-lsc-bsid="/g), 2, 'two sectors show sector chips on the board');
  s = scene(Object.assign({}, dev, { CV: { sec: 'market', board: 'sectors', S: null }, fetch: () => Promise.resolve({ ok: false }) }));
  const h5 = el('b5'); s.ctx.CV_BOARDS.find(b => b.id === 'sectors').render(h5, null); await s.flush();
  check(/could not be loaded/.test(h5.innerHTML), 'a board with no data says so');
  /* the report file alone fails: the board says pages are missing, and showing it again brings them back */
  let repDown = true;
  s = scene(Object.assign({}, dev, { CV: { sec: 'market', board: 'sectors', S: null }, fetch: u => (repDown && /\.report\.json$/.test(u) ? Promise.resolve({ ok: false }) : serve()(u)) }));
  const h6 = el('b6'), bd6 = s.ctx.CV_BOARDS.find(b => b.id === 'sectors'); bd6.render(h6, null); await s.flush();
  check(/some pages are missing/.test(h6.innerHTML) && !/data-lsc-bpg="debates"/.test(h6.innerHTML) && /data-lsc-bpg="map"/.test(h6.innerHTML), 'without the report file, the board says some pages are missing');
  repDown = false; bd6.redraw(); await s.flush();
  check(!/some pages are missing/.test(h6.innerHTML) && /data-lsc-bpg="debates"/.test(h6.innerHTML), 'showing the board again brings them back');
  /* a company in another sector brings its own sector; one picked by hand stays while that company stays open */
  const other = clone(two), only = Object.keys(IDX.by).find(k => k !== covered); other.by[covered] = [[SID, IDX.by[covered][0][1]]]; other.by[only] = [['second', IDX.by[only][0][1]]];
  s = scene(Object.assign({}, dev, { CV: { sec: 'market', board: 'sectors', S: null }, fetch: serve({ 'data/landscapes.json': other }) }));
  const bd7 = s.ctx.CV_BOARDS.find(b => b.id === 'sectors'), at = [];
  bd7.render(el('b7'), { symbol: covered }); await s.flush(); at.push(s.X.LSC.bsid);
  bd7.render(el('b8'), { symbol: only }); await s.flush(); at.push(s.X.LSC.bsid);
  s.X.LSC.bsid = SID; bd7.render(el('b9'), { symbol: only }); await s.flush(); at.push(s.X.LSC.bsid);
  bd7.render(el('b10'), null); await s.flush(); at.push(s.X.LSC.bsid);
  eq(at, [SID, 'second', SID, SID], 'the board follows a newly opened company to its sector, keeps a hand-picked one, and stays put with no company');

  /* clicks: a company opens on its Landscape tab; a modified click is left to the browser; a source link is never hijacked */
  s = scene(Object.assign({}, dev, { CV: { sec: 'overview', S: { symbol: 'AAA' } } }));
  put(s.X, SID, CORE, REP);
  const click = (data, over) => { const r = { p: 0, s: 0 }, node = { dataset: data, tagName: 'A' }, root = { dataset: { lscRoot: 'ov' } };
    const t = { closest: q => (q === '[data-lsc-root]' ? root : q === 'a[href]' ? node : q === '[data-cvgo]' ? (data.cvgo ? node : null) : null) };
    s.X.lscClick(Object.assign({ target: t, preventDefault() { r.p++; }, stopPropagation() { r.s++; } }, over)); return r; };
  eq(click({ cvgo: 'RIOT' }), { p: 1, s: 1 }, 'a company click is handled here');
  eq(s.o.goCalls, [['RIOT', 'landscape']], 'and opens that company on its Landscape tab');
  eq(click({ cvgo: 'RIOT' }, { metaKey: true }), { p: 0, s: 1 }, 'a ⌘-click is left to the browser (a new tab)');
  eq([s.o.goCalls.length, click({}), s.o.goCalls.length], [1, { p: 0, s: 0 }, 1], 'a source link is left alone');
  s.ctx.CV.S = { symbol: 'RIOT' }; click({ cvgo: 'RIOT' });
  eq(s.o.secCalls.slice(-1), ['landscape'], 'the open company itself just switches to the tab');

  check(!errors.length, `errors were logged in the life-cycle checks: ${errors[0]}`);
  if (fails.length) { console.error(`company_landscape_render: FAIL (${fails.length})\n - ${fails.slice(0, 40).join('\n - ')}`); process.exit(1); }
  console.log(`company_landscape_render: PASS — ${CORE.companies.length} companies, ${PAGES.length} board pages, ${want.length} researched texts all on their pages`);
})().catch(e => { console.error('company_landscape_render: CRASH', e && e.stack); process.exit(1); });
