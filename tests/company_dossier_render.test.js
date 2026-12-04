/* Render suite for Competitor Analysis ▸ 360° (web/company_dossier.js) and the All companies ▸ 360° coverage board.

   Loads the module in a bare node VM (no DOM, no network) and renders the Summary and the five group pages for:
     - the real build in web/data/dossier when it exists (DOS_NO_LIVE=1 skips it): every record with a researched layer
       plus every 25th auto-only record (DOS_BUCKETS=n limits the buckets read),
     - the lane-shaped fixture in state/dossier/fixtures (a full record: every lens researched, spec §1 fields, verify,
       sources, nb = 64 in its meta),
     - synthetic edge records built here: all-null, auto-only (the fixture with its research stripped), junk shapes.
   Fails on a thrown page (console.error), a "could not be drawn" fallback, undefined / NaN / Infinity / [object Object]
   in the HTML or SVG (unless the record's own text says it), an external link without rel="noopener", a script URL
   turned into a link, or a valuation phrase the record itself does not contain. Proves every research text is on the
   lens's page and that research prose sits behind taps (median share of words in .dos-x parts on researched lens
   cards ≥ 30%), draws the fan at desktop and phone widths, checks the bucket rule against FNV-1a for nb = 256 and 64,
   the hash page (&dpage=), the remembered page, nothing fetched until the tab shows, the Case / AI models deep links,
   and the CV_BOARDS contract: the 360° coverage board renders, filters, sorts, empties, and a row opens that company
   on its 360° tab.

     node tests/company_dossier_render.test.js        # exit 0 = pass, prints "company_dossier_render: PASS"          */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..');
const SRC = fs.readFileSync(path.join(ROOT, 'web', 'company_dossier.js'), 'utf8');
const LIVE = path.join(ROOT, 'web', 'data', 'dossier');
const FIX = path.join(ROOT, 'state', 'dossier', 'fixtures');
const BADG = /undefined|NaN|\[object Object\]|Infinity/g;
const VALUATION = /fair[ -]value|price[ -]target|target[ -]price|undervalued|overvalued|%\s*upside|upside to\b|\bPT\s/gi;
const fails = [];
const errors = [];
const check = (ok, msg) => { if (!ok) fails.push(msg); };

function makeCtx(opt) {
  opt = opt || {};
  const els = {};
  const fetched = [];
  const ctx = {
    console: { log: () => {}, warn: () => {}, error: (...a) => errors.push(a.map(x => (x && x.stack) || String(x)).join(' ')) },
    TextEncoder, Map, Set, Promise, JSON, Math, Date, Number, String, Array, Object, RegExp, isFinite, parseFloat, parseInt, setTimeout, clearTimeout,
    localStorage: { _m: Object.assign({}, opt.ls || {}), getItem(k) { return this._m[k] === undefined ? null : this._m[k]; }, setItem(k, v) { this._m[k] = String(v); } },
    requestAnimationFrame: () => 0,
    fetch: u => { fetched.push(String(u)); const d = opt.files && opt.files[String(u).replace(/^.*dossier\//, '')]; return Promise.resolve(d ? { ok: true, json: () => Promise.resolve(JSON.parse(JSON.stringify(d))) } : { ok: false, json: () => Promise.resolve(null) }); },
    document: {
      getElementById: id => els[id] || null,
      querySelector: sel => (opt.buttons && /data-cvsec="(\w+)"/.test(sel) ? opt.buttons[/data-cvsec="(\w+)"/.exec(sel)[1]] || null : null),
      querySelectorAll: () => [], addEventListener: () => {}, createElement: () => mkEl(),
    },
    window: { addEventListener: () => {}, CV_BOOT_HASH: opt.bootHash },
  };
  if (opt.location) ctx.location = opt.location;
  ctx.globalThis = ctx;
  vm.createContext(ctx);
  vm.runInContext(SRC, ctx, { filename: 'company_dossier.js' });
  ctx.__els = els; ctx.__fetched = fetched;
  return ctx;
}
function mkEl(o) {
  const cls = new Set();
  const el = Object.assign({ innerHTML: '', dataset: {}, hidden: false, clientWidth: 900, offsetParent: {}, isConnected: true,
    classList: { add: c => cls.add(c), remove: c => cls.delete(c), toggle: (c, on) => { const v = on === undefined ? !cls.has(c) : !!on; if (v) cls.add(c); else cls.delete(c); return v; }, contains: c => cls.has(c) },
    addEventListener() {}, setAttribute() {}, querySelector: () => null, querySelectorAll: () => [], after(x) { this.__after = x; }, remove() {} }, o || {});
  return el;
}
const run = (ctx, code) => vm.runInContext(code, ctx);
const fnv = s => { let h = 0x811c9dc5; for (const b of Buffer.from(String(s), 'utf8')) { h ^= b; h = Math.imul(h, 0x01000193) >>> 0; } return h; };
const unesc = s => String(s).replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&');
const normH = s => unesc(String(s == null ? '' : s).replace(/<[^>]*>/g, ' ')).toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '');
const normT = s => String(s == null ? '' : s).toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '');

/* every string a record carries (its own text: a valuation word or "undefined" inside it is the source's, not ours) */
function allStrings(x, out) {
  out = out || [];
  if (typeof x === 'string') out.push(x);
  else if (Array.isArray(x)) x.forEach(v => allStrings(v, out));
  else if (x && typeof x === 'object') Object.values(x).forEach(v => allStrings(v, out));
  return out;
}
/* the research text a lens carries — codes (ids, tags, enum words, dates) are not text (DOSSIER_SPEC §4 field names) */
const NOTXT = new Set(['src', 'srcs', 'tag', 'b_tag', 'dir', 'kind', 'type', 'cpty_type', 'status', 'unit', 'ccy', 'sym', 'ticker', 'id', 'r', 'sev', 'backing',
  'recourse', 'case', 'grade', 'shares', 'stage', 'role', 'hi', 'test', 'read_lane', 'fcfm', 'src_kind', 'is', 'switch_cost', 'vs', 'k_id', 'place', 'needs_case', '_m', 'place_on']);
const DATE = /^\d{4}(-\d{2}){0,2}$|^\d{4}-?(H[12]|Q[1-4])$|^\d{4}-\d{2}-\d{2}T/i;
function researchTexts(x, key, out) {
  out = out || [];
  if (typeof x === 'string') { const t = x.trim(); if (t.length >= 4 && !NOTXT.has(key) && !/_src$/.test(key || '') && !DATE.test(t) && /[A-Za-z]{2}/.test(t)) out.push(t); }
  else if (Array.isArray(x)) x.forEach(v => researchTexts(v, key, out));
  else if (x && typeof x === 'object') for (const [k, v] of Object.entries(x)) { if (!(NOTXT.has(k) && typeof v !== 'object')) researchTexts(v, k, out); }
  return out;
}
function scan(html, where, own) {
  if (typeof html !== 'string') { fails.push(`${where}: not a string`); return; }
  const ok = new Set(), ownTxt = own || '';
  for (const m of ownTxt.matchAll(BADG)) ok.add(m[0]);
  for (const m of html.matchAll(BADG)) if (!ok.has(m[0])) { fails.push(`${where}: "${m[0]}" leaked — …${html.slice(Math.max(0, m.index - 100), m.index + 40).replace(/\s+/g, ' ')}…`); break; }
  if (/could not be (drawn|built)/.test(html)) fails.push(`${where}: a page fell back to "could not be drawn"`);
  for (const a of html.match(/<a [^>]*target="_blank"[^>]*>/g) || []) if (!/rel="noopener"/.test(a)) fails.push(`${where}: external link without rel="noopener": ${a.slice(0, 120)}`);
  if (/href="\s*javascript:/i.test(html)) fails.push(`${where}: a script URL became a link`);
  const ownV = new Set([...ownTxt.matchAll(VALUATION)].map(m => m[0].toLowerCase()));
  for (const m of html.matchAll(VALUATION)) if (!ownV.has(m[0].toLowerCase())) { fails.push(`${where}: valuation phrase "${m[0]}" printed — …${html.slice(Math.max(0, m.index - 80), m.index + 30).replace(/\s+/g, ' ')}…`); break; }
}
/* [words inside .dos-x parts and Text-On spans, words outside them] — folded <details> and the guide drawer are on neither */
function splitX(html) {
  html = html.replace(/<details[\s\S]*?<\/details>/g, ' ').replace(/<aside[\s\S]*?<\/aside>/g, ' ').replace(/ (data-tip|aria-label)="[^"]*"/g, '').replace(/<span class="dos-tq dos-xs">[^<]*<\/span>/g, m => m.replace('<span class="dos-tq dos-xs">', '<div class="dos-x">').replace('</span>', '</div>'));
  let inside = '', outside = '', depth = 0, i = 0;
  const re = /<div class="dos-x">|<div\b[^>]*>|<\/div>/g;
  let m;
  while ((m = re.exec(html))) {
    const seg = html.slice(i, m.index);
    if (depth) inside += seg; else outside += seg;
    if (m[0] === '<div class="dos-x">') depth = depth ? depth + 1 : 1; else if (m[0] === '</div>') { if (depth) depth--; } else if (depth) depth++;
    i = m.index + m[0].length;
  }
  outside += html.slice(i);
  const w = t => unesc(t.replace(/<[^>]*>/g, ' ')).split(/\s+/).filter(x => /[A-Za-z0-9]/.test(x)).length;
  return [w(inside), w(outside)];
}

const PAGES = ['sum', 'A', 'B', 'C', 'D', 'E'];
const GROUP = { L01: 'A', L02: 'A', L03: 'A', L04: 'B', L05: 'B', L06: 'C', L07: 'C', L08: 'C', L09: 'D', L10: 'D', L11: 'D', L12: 'E', L13: 'E', L14: 'E' };
let nRec = 0, nPages = 0, nTexts = 0, nFans = 0;
const shares = [], whole = [];
function renderRecord(ctx, label, sym, R) {
  ctx.__S = { symbol: sym, name: R && R.name }; ctx.__R = R;
  const own = allStrings(R).join(' \n ');
  const e0 = errors.length;
  const html = {};
  for (const pg of PAGES) {
    html[pg] = run(ctx, pg === 'sum' ? 'dosSummaryHtml(__S, __R)' : `dosGroupHtml(__S, __R, ${JSON.stringify(pg)})`);
    scan(html[pg], `${label} ${sym} ${pg}`, own);
    nPages++;
  }
  scan(run(ctx, 'dosHeadHtml(__S, __R) + dosNavHtml("sum", __R) + dosGuideHtml(__R) + dosNoRecHtml(__S)'), `${label} ${sym} head/nav/guide`, own);
  for (const W of [900, 330]) { const svg = run(ctx, `dosFanSvg(__R, ${W})`); scan(svg, `${label} ${sym} fan @${W}`, own); if (svg) nFans++; }
  if (errors.length > e0) fails.push(`${label} ${sym}: ${errors.length - e0} console.error call(s), first: ${errors[e0].slice(0, 400)}`);
  /* the context check: every research text of a lens is on that lens's page */
  for (const [lid, L] of Object.entries((R && R.lenses) || {})) {
    if (!L || !L.res) continue;
    const page = normH(html[GROUP[lid]]);
    for (const t of researchTexts(L.res)) {
      const n = normT(t);
      if (!n) continue;
      nTexts++;
      if (!page.includes(n)) { fails.push(`context lost: ${label} ${sym} ${lid} — "${t.slice(0, 90)}" is not on its page`); break; }
    }
  }
  const vf = R && R.verify;
  const items = Array.isArray(vf) ? vf : (vf && Array.isArray(vf.items) ? vf.items : []);
  for (const v of items) if (v && v.claim && !normH(html.sum).includes(normT(v.claim))) fails.push(`${label} ${sym}: claim "${String(v.claim).slice(0, 60)}" is not on the Summary`);
  /* pictures first: research prose behind taps on the researched lens cards */
  let wi = 0, wo = 0, any = false;
  for (const [lid, L] of Object.entries((R && R.lenses) || {})) {
    if (!L || (L.st !== 'R' && L.st !== 'r') || !L.res) continue;
    const [a, b] = splitX(run(ctx, `dosLensCard(__R, ${JSON.stringify(lid)})`)); wi += a; wo += b; any = true;
  }
  if (any) shares.push(wi / Math.max(1, wi + wo));
  if (any) { const [a, b] = splitX(PAGES.slice(1).map(p => html[p]).join('')); whole.push(a / Math.max(1, a + b)); }
  nRec++;
  return html;
}

/* ═══ 1. the source itself ═══ */
const code = SRC.replace(/\/\*[\s\S]*?\*\//g, '');
check(!/\(\?<[=!]/.test(SRC), 'company_dossier.js must not use regex lookbehind (older Safari cannot parse it)');
check(!VALUATION.test(code), 'company_dossier.js prints a valuation phrase'); VALUATION.lastIndex = 0;
check(/const DOS_PAGES = \[\['sum', 'Summary'\], \['A', 'How it makes money'\], \['B', 'Quality'\], \['C', 'Obligations'\], \['D', 'The market’s bet'\], \['E', 'Risks & triggers'\]\];/.test(SRC), 'the page chips must be Summary · How it makes money · Quality · Obligations · The market’s bet · Risks & triggers');

/* ═══ 2. the bucket rule: fnv1a32(SYM) & (meta.nb − 1), nb read from meta ═══ */
{
  const c = makeCtx();
  for (const s of ['DELL', 'NVDA', '2330.TW', '000660.KS', 'BRK.B', 'ANT', 'Ü-TEST']) {
    for (const nb of [256, 64]) check(run(c, `dosBucket(${JSON.stringify(s)}, ${nb})`) === 'b' + (fnv(s) & (nb - 1)).toString(16).padStart(2, '0'), `dosBucket(${s}, ${nb}) disagrees with FNV-1a`);
  }
  run(c, 'DOS.meta = { nb: 64 };');
  check(run(c, 'dosBucket("DELL")') === 'b' + (fnv('DELL') & 63).toString(16).padStart(2, '0'), 'dosBucket must read meta.nb (64)');
  run(c, 'DOS.meta = {};');
  check(run(c, 'dosBucket("DELL")') === null, 'no nb in meta: no bucket (never an assumed 256)');
  check(!/& ?0xff\b|& ?255\b/.test(code.split('function dosBucket')[1].split('\n')[0]), 'dosBucket must not hard-code 256 buckets');
}

/* ═══ 3. the fixture (a full lane-shaped record, nb = 64) and synthetic edge records ═══ */
const fxMeta = fs.existsSync(path.join(FIX, 'meta.json')) ? JSON.parse(fs.readFileSync(path.join(FIX, 'meta.json'), 'utf8')) : null;
const fxBk = fs.existsSync(path.join(FIX, 'bucket_full.json')) ? JSON.parse(fs.readFileSync(path.join(FIX, 'bucket_full.json'), 'utf8')) : null;
check(!!(fxMeta && fxBk && fxBk.co && fxBk.co.FXFULL), 'the fixture (state/dossier/fixtures/meta.json + bucket_full.json) is missing');
if (fxMeta && fxBk && fxBk.co && fxBk.co.FXFULL) {
  const c = makeCtx();
  c.__meta = fxMeta; run(c, 'DOS.meta = __meta;');
  const full = fxBk.co.FXFULL;
  const html = renderRecord(c, 'fixture', 'FXFULL', full);
  const all = PAGES.map(p => html[p]).join(' ');
  check(/data-dos-txt="pic"/.test(html.A) === false && /class="dos-tap/.test(html.A), 'group pages carry tap items');
  check(/<a href="https:\/\/www\.sec\.gov[^"]*" target="_blank" rel="noopener">/.test(all), 'sources fold: an SEC link with rel="noopener"');
  check(!/href="javascript/i.test(all) && /Fixture Co earnings call/.test(all), 'a javascript: source shows as text, never as a link');
  check(/Price needs between the bear case and the base case|Price needs between the bear case and base|Price needs between/.test(html.D), 'L10: the price is placed among the researched cases');
  check(/class="dos-tap dos-case dos-case-bear"/.test(html.D) && /class="dos-tap dos-case dos-case-bull"/.test(html.D), 'L10: bear / base / bull case cards');
  check(/class="dos-tor"/.test(html.D), 'L10: the swing tornado');
  check(/class="dos-lad"/.test(html.D) && /dos-lm-need/.test(html.D), 'L09: the needs-vs-did ladder with the needed mark');
  check(/class="dos-fund"/.test(html.C) && /class="dos-rail"/.test(html.C), 'L08: sources vs uses + the gate rail');
  check(/class="dos-two2"/.test(html.C), 'L07: the two-sided bars');
  check(/class="dos-mw"/.test(html.C), 'L06: the maturity wall');
  check(/class="dos-tests"/.test(html.B) && /class="dos-wf"/.test(html.B), 'L04 test strip + L05 profit → cash bridge');
  check(/class="dos-rg"/.test(html.E) && /data-dos-risk="1"/.test(html.E), 'L12: the likelihood × severity grid with bubbles');
  check(/Where the cash went/.test(html.E), 'L13: the capital-allocation bridge');
  check(/class="dos-rail"/.test(html.E) && /class="dos-thr"/.test(html.E), 'L14: the dated rail + threshold cards');
  check(/class="dos-kpis"/.test(html.A) && /class="dos-ps"/.test(html.A) && /class="dos-wf"/.test(html.A), 'L02: KPI tiles with peer ticks + the unit waterfall');
  check(/dos-slot dos-slot-on/.test(html.A) && /class="dos-slot" data-tip="not researched yet"/.test(html.A), 'L02: archetype KPI slots, filled ✓ and not researched yet');
  check(/Notes &amp; sources \(\d+\)/.test(html.A), '+ Notes & sources (n) fold on a researched lens');
  check(/data-dos-lens="L01"/.test(html.sum) && (html.sum.match(/class="dos-tile /g) || []).length === 14, 'Summary: 14 tiles, each opening its lens');
  check(/14 of 14 lenses filled/.test(html.sum) && /14 researched \(1 stale\)/.test(html.sum), `Summary coverage meter: "${(/<p class="dos-covl">([\s\S]*?)<\/p>/.exec(html.sum) || [])[1]}"`);
  check(/Research due/.test(html.sum) && /Claims checked/.test(html.sum), 'Summary: research-due chip + claims checked');
  check(/class="dos-vc dos-c-g" data-dos-lens="L09"/.test(html.sum) && /data-dos-lens="L10"/.test(html.sum) && /data-dos-lens="L14"/.test(html.sum), 'Summary verdict chips open their lenses');
  /* deep links: plain → the existing tabs; with the Case button showing → Case first on L02 L04 L07 L08 L10 L12; ai_lab → AI models */
  for (const lid of ['L04', 'L06', 'L07', 'L09', 'L12', 'L14']) check(new RegExp(`id="dos-${lid}"[\\s\\S]*?class="dos-deep" data-cvsec="`).test(all), `${lid}: a deep-dive link`);
  check(/data-cvsec="financials" data-dos-fsub="qual"/.test(html.B), 'L04 deep dive: Financials ▸ Quality tests (FIN.want)');
  check(/data-cvsec="peers" data-cvface-to="cap"/.test(html.D), 'L09 deep dive: Peers ▸ Capital');
  const c2 = makeCtx({ buttons: { case: { hidden: false }, ai: { hidden: false }, compute: { hidden: true } } });
  c2.__meta = fxMeta; run(c2, 'DOS.meta = __meta;');
  c2.__R = JSON.parse(JSON.stringify(full)); c2.__S = { symbol: 'FXFULL' };
  const withCase = PAGES.slice(1).map(p => run(c2, `dosGroupHtml(__S, __R, '${p}')`)).join('');
  for (const lid of ['L02', 'L04', 'L07', 'L08', 'L10', 'L12']) check(new RegExp(`id="dos-${lid}"[\\s\\S]*?<span class="dos-deeps"><span class="dos-dk">Deep dive</span><a href="#" class="dos-deep" data-cvsec="case"`).test(withCase), `${lid}: the Case tab first when its button shows`);
  check(!/id="dos-L01"[\s\S]*?data-cvsec="case"[\s\S]*?id="dos-L02"/.test(withCase), 'L01 does not link to Case');
  c2.__R.arch = 'ai_lab';
  check(/data-cvsec="ai">AI models tab →/.test(run(c2, 'dosGroupHtml(__S, __R, "A")')), 'ai_lab: L02 archetype KPIs link to the AI models tab');
  check(!/data-cvsec="compute"/.test(run(c2, 'dosGroupHtml(__S, __R, "A")')), 'AI compute link only when its button shows');

  /* synthetic edge records */
  const nul = { sym: 'FXNULL', name: null, mkt: null, arch: null, status: null, verdict: null, lenses: null, research: null, verify: null, line: null, via: null, twins: null };
  renderRecord(c, 'synthetic', 'FXNULL', nul);
  const allNullLens = { sym: 'FXNULL2', status: 'NNNNNNNNNNNNNN', verdict: '', lenses: {}, research: { sources: null } };
  for (const lid of Object.keys(GROUP)) allNullLens.lenses[lid] = { st: 'N', read: null, auto: null, why: null, na: null, res: null };
  renderRecord(c, 'synthetic', 'FXNULL2', allNullLens);
  const autoOnly = JSON.parse(JSON.stringify(full));
  for (const L of Object.values(autoOnly.lenses)) { delete L.res; delete L.src; L.st = 'A'; }
  autoOnly.status = 'AAAAAAAAAAAAAA'; autoOnly.verify = null; autoOnly.research = null;
  const ah = renderRecord(c, 'synthetic', 'FXAUTO', autoOnly);
  check(/reference paths/i.test(ah.D) && /not forecasts/.test(ah.D), 'auto-only L10: reference paths labelled "not forecasts"');
  const junk = JSON.parse(JSON.stringify(full));
  junk.lenses.L07.res.ledger.push(null, 'x', { dir: 'to' }); junk.lenses.L10.res.cases.bear = 'oops'; junk.lenses.L12.res.risks.push({ risk: 'Odd one', likelihood: 'high', severity: 9 });
  junk.lenses.L02.res.kpis.push({ k: 'No value' }); junk.lenses.L06.auto.mat = [['2027', null], 'bad']; junk.lenses.L14.auto.next = { date: 'soon' };
  junk.lenses.L01.res.brand_new_field = { value_usd: 12, note: 'A field no renderer knows yet, from a future lane.', rows: [{ what: 'Its first row', v: 3 }] };
  const jh = renderRecord(c, 'synthetic', 'FXJUNK', junk);
  check(/A field no renderer knows yet, from a future lane/.test(jh.A), 'an unknown research field still reaches the page (generic renderer)');
}

/* ═══ 4. the real build ═══ */
let liveIdx = null;
if (!process.env.DOS_NO_LIVE && fs.existsSync(path.join(LIVE, 'meta.json'))) {
  const meta = JSON.parse(fs.readFileSync(path.join(LIVE, 'meta.json'), 'utf8'));
  check(meta.nb >= 1 && (meta.nb & (meta.nb - 1)) === 0, `meta.nb must be a power of two, got ${meta.nb}`);
  const c = makeCtx();
  c.__meta = meta; run(c, 'DOS.meta = __meta;');
  const files = fs.readdirSync(LIVE).filter(f => /^b[0-9a-f]{2}\.json$/.test(f)).sort();
  check(files.length === meta.nb, `bucket files (${files.length}) != meta.nb (${meta.nb})`);
  const limit = +process.env.DOS_BUCKETS || files.length;
  const spot = {};
  let k = 0;
  for (const f of files.slice(0, limit)) {
    const bk = JSON.parse(fs.readFileSync(path.join(LIVE, f), 'utf8'));
    c.__bk = bk; run(c, `DOS.bk[${JSON.stringify(f.slice(0, -5))}] = __bk;`);
    for (const [sym, R] of Object.entries(bk.co || {})) {
      check(run(c, `dosBucket(${JSON.stringify(sym)})`) === f.slice(0, -5), `${sym} sits in ${f} but dosBucket says ${run(c, `dosBucket(${JSON.stringify(sym)})`)}`);
      const res = Object.values(R.lenses || {}).some(L => L && L.res);
      if (!res && (k++ % 25)) continue;
      const h = renderRecord(c, 'live', sym, R);
      if (['DELL', 'CRWV', 'ORCL', 'ANT'].includes(sym)) spot[sym] = { R, h };
    }
  }
  /* spot reads (structural, so a nightly data change does not break them) */
  const L = (x, lid) => ((x.R.lenses || {})[lid] || {});
  if (spot.DELL && (L(spot.DELL, 'L09').auto || {}).req_cagr !== undefined) check(/class="dos-lad"/.test(spot.DELL.h.D) && /Price needs \d/.test(spot.DELL.h.D), 'DELL: the ladder shows what the price needs');
  if (spot.CRWV) { const f = ((L(spot.CRWV, 'L08').auto || {}).fund) || {}; if (f.kind === 'short') check(/short (at least )?\$[\d.]+[BM] · \$[\d.]+[BM] of it before any debt falls due/.test(spot.CRWV.h.C), 'CRWV: short in total, with the part before any debt'); if (f.kind === 'refi') check(/must refinance (at least )?\$/.test(spot.CRWV.h.C), 'CRWV: what it must refinance shows'); }
  if (spot.ORCL) { const a = L(spot.ORCL, 'L09').auto || {}, f5 = (L(spot.ORCL, 'L05').auto || {}).fcf; if (a.req_cagr === undefined && f5 < 0) check(/No reverse DCF — FCF −\$/.test(spot.ORCL.h.D), 'ORCL: no reverse DCF, with the negative FCF'); }
  if (spot.ANT) { const p = (L(spot.ANT, 'L10').res || {}).place || ''; if (/>\s*bull|above bull/.test(p)) check(/Price needs more than the bull case by end-2027/.test(spot.ANT.h.D), 'ANT: "the price needs more than the bull case by end-2027" plainly'); if ((L(spot.ANT, 'L09').res || {}).implied) check(/Case file · 2030 horizon — a labelled note/.test(spot.ANT.h.D), 'ANT: the Case file’s 2030 horizon only as a labelled note'); }
  if (fs.existsSync(path.join(LIVE, 'index.json'))) liveIdx = JSON.parse(fs.readFileSync(path.join(LIVE, 'index.json'), 'utf8'));
} else console.log('company_dossier_render: no live build (or DOS_NO_LIVE) — fixture and synthetic records only');

/* ═══ 5. tab hooks: nothing fetched until it shows; the hash page; the remembered page; a lens jump ═══ */
{
  const meta = fxMeta || { nb: 64, lenses: [] };
  const R = fxBk ? fxBk.co.FXFULL : { lenses: {} };
  const b = 'b' + (fnv('FXFULL') & (meta.nb - 1)).toString(16).padStart(2, '0');
  const files = { 'meta.json': meta }; files[b + '.json'] = { co: { FXFULL: R } };
  const c = makeCtx({ files, location: { hash: '#company=FXFULL&sec=dossier&dpage=C' } });
  const box = mkEl({ id: 'cv-dos' });
  c.__els['cv-dos'] = box;
  c.CV = { sec: 'overview', open: true, S: null };
  run(c, 'dosRender({ symbol: "FXFULL", name: "Fixture Full Inc." }, null)');
  check(c.__fetched.length === 0, `the 360° tab fetched ${c.__fetched.length} file(s) while another tab showed`);
  c.CV.sec = 'dossier';
  run(c, 'dosRedraw()');                              // the tab shows before the next company resolved: no stale paint of the last one
  check(c.__fetched.length === 0 && !box.dataset.dosSym, 'a redraw with no resolved company must paint nothing');
  c.CV.S = { symbol: 'FXFULL', name: 'Fixture Full Inc.' };     // company.js has resolved the row by the time the tab shows
  box.after = function (x) { c.__els['cv-dos-more'] = x; };
  c.document.createElement = () => mkEl({ id: 'cv-dos-more' });
  run(c, 'dosRedraw()');
  setTimeout(() => {
    check(c.__fetched.some(u => /dossier\/meta\.json$/.test(u)) && c.__fetched.some(u => new RegExp(`dossier/${b}\\.json$`).test(u)), `the tab should fetch meta.json then ${b}.json, fetched: ${c.__fetched.join(', ')}`);
    const more = c.__els['cv-dos-more'] || { innerHTML: '' };
    check(!!more && /id="dos-L06"/.test(more.innerHTML) && run(c, 'DOS.pg') === 'C', 'a pasted #…&dpage=C link opens Obligations');
    check(box.dataset.dosSym === 'FXFULL' && /data-dos-pg="C" class="on"/.test(box.innerHTML), 'the page chips mark the open page');
    check(/data-dos-txt="pic" class="on"/.test(box.innerHTML), 'Text defaults to Off (pictures, words on tap)');
    run(c, 'dosGoLens("L13")');
    check(run(c, 'DOS.pg') === 'E' && /id="dos-L13"/.test(more.innerHTML) && c.localStorage._m['dos.pg.v1'] === 'E', 'a tile / chip for L13 opens Risks & triggers and is remembered');
    run(c, 'dosGoPage("sum")');
    check(/class="cv-card dos-sum"/.test(more.innerHTML), 'Summary repaints');
    /* the remembered page on another company, and a board row asking for Summary */
    const c3 = makeCtx({ files, ls: { 'dos.pg.v1': 'B' } });
    const box3 = mkEl(); c3.__els['cv-dos'] = box3; c3.CV = { sec: 'dossier', open: true };
    box3.after = function (x) { c3.__els['cv-dos-more'] = x; }; c3.document.createElement = () => mkEl();
    run(c3, 'dosRender({ symbol: "FXFULL" }, null)');
    setTimeout(() => {
      check(run(c3, 'DOS.pg') === 'B' && /id="dos-L04"/.test((c3.__els['cv-dos-more'] || {}).innerHTML || ''), 'the remembered page (dos.pg.v1) opens');
      boardSuite();
    }, 20);
  }, 20);
}

/* ═══ 6. the 360° coverage board on All companies (window.CV_BOARDS) ═══ */
function boardSuite() {
  const c = makeCtx();
  const B = run(c, "(window.CV_BOARDS || []).filter(b => b && b.id === 'dossier')");
  check(B.length === 1, `one 'dossier' board, got ${B.length}`);
  const b = B[0] || {};
  check(b.label === '360° coverage' && typeof b.order === 'number' && ['count', 'render', 'redraw'].every(k => typeof b[k] === 'function'), 'the 360° coverage board breaks the CV_BOARDS contract');
  check(b.count() === '', 'no board count before index.json lands');
  const host0 = mkEl(); const el0 = mkEl({ get firstElementChild() { return host0; } });
  b.render(el0, { symbol: 'DELL' });
  check(/Loading the 360° coverage board/.test(host0.innerHTML), 'before index.json lands the board shows a loading line');
  /* a synthetic index, plus the live one when present */
  const lids = Object.keys(GROUP);
  const syn = { as_of: '2026-11-27', coverage: {}, co: {}, queue: [['B3', 8, 1], ['B1', 2, 0], ['NOPE', null, 0]], archetypes: { general: { label: 'General' }, bank: { label: 'Bank' } } };
  for (const l of lids) syn.coverage[l] = { R: 2, A: 50, P: 30, N: 18, Rs: 1 };
  for (let i = 0; i < 130; i++) syn.co['B' + i] = [i % 3 ? 'general' : 'bank', lids.map((_, j) => 'RrAPN'[(i + j) % 5]).join(''), 2, 4, 4, 4, i % 7 === 0 ? 1 : 0];
  syn.co.BAD = ['general', null, null, 'x', null, null, null]; syn.co.BAD2 = 'junk';
  for (const [lab, idx] of [['synthetic', syn], ['live', liveIdx]]) {
    if (!idx) continue;
    const cx = makeCtx();
    cx.cvIndex = () => new Map([['B3', { symbol: 'B3', name: 'Bee Three', region: 'Japan', mcap: 5e9 }], ['DELL', { symbol: 'DELL', name: 'Dell', region: 'United States', mcap: 2e11 }]]);
    cx.__idx = idx; run(cx, 'DOS.idx = __idx; DOS.brd = null;');
    const bb = run(cx, "window.CV_BOARDS.find(b => b.id === 'dossier')");
    const host = mkEl(); const el = mkEl({ get firstElementChild() { return host; } });
    bb.render(el, { symbol: lab === 'live' ? 'DELL' : 'B3' });
    const h = host.innerHTML;
    scan(h, `${lab} board`);
    check(/<section class="cv-card dos-brd">/.test(h) && /class="dos-bt"/.test(h), `${lab} board: the matrix did not paint`);
    check((h.match(/<tr data-dos-row="/g) || []).length === Math.min(50, Object.values(idx.co).filter(Array.isArray).length), `${lab} board: 50 rows to start`);
    check(/class="cv-card dos-queue"/.test(h) && /Research next/.test(h), `${lab} board: the research-next queue`);
    check(lids.every(l => h.includes(`data-dos-bm="${l}"`)), `${lab} board: a ▾ filter on every lens column`);
    check(/data-dos-b="mkt"/.test(h) && /data-dos-b="arch"/.test(h) && /data-dos-b="st"/.test(h), `${lab} board: market / archetype / status filters`);
    check(bb.count() !== '', `${lab} board: a count once the index is in`);
    /* every sort both ways, every lens menu, every status filter, the empty state */
    for (const k of ['sym', 'mkt', 'arch', 'mcap', 'nR', 'nP', 'nN', 'due'].concat(lids)) for (const sd of [1, -1]) {
      run(cx, `DOS.brd.sort = ${JSON.stringify(k)}; DOS.brd.sd = ${sd}; DOS.brd.menu = ${JSON.stringify(lids.includes(k) ? k : null)};`);
      scan(run(cx, 'dosBoardCardHtml(DOS.bS)'), `${lab} board sort ${k} ${sd}`);
    }
    for (const st of ['res', 'due', 'gap', 'full', '*']) { run(cx, `DOS.brd.st = '${st}';`); scan(run(cx, 'dosBoardCardHtml(DOS.bS)'), `${lab} board status ${st}`); }
    run(cx, `DOS.brd.f = { L04: ['R'] }; DOS.brd.n = Infinity;`);
    const f4 = run(cx, 'dosBoardModel().rows');
    check(f4.every(r => r.st.charAt(3) === 'R'), `${lab} board: the L04 column filter keeps only researched L04`);
    run(cx, `DOS.brd.f = {}; DOS.brd.q = 'zzzz-no-match'; DOS.brd.n = 50;`);
    const empty = run(cx, 'dosBoardCardHtml(DOS.bS)');
    check(/No company passes these filters/.test(empty) && /data-dos-unf="1"/.test(empty), `${lab} board: an empty board says so and offers Clear filters`);
    run(cx, `DOS.brd.q = ''; DOS.brd.mkt = '*'; DOS.brd.st = '*';`);
    /* a row opens that company on its 360° tab; a link leaves the opening to the layer */
    const went = [];
    cx.CV = { sec: 'market' }; cx.cvGo = s => went.push(s);
    run(cx, `dosBoardClick({ target: { closest: sel => (sel === '[data-cvgo]' ? null : sel.indexOf('[data-dos-row]') >= 0 ? { dataset: { dosRow: 'B7' } } : null) } })`);
    check(cx.CV.sec === 'dossier' && went.join() === 'B7' && run(cx, 'DOS.nextPg') === 'sum', `${lab} board: a row should open that company on its 360° tab (Summary)`);
    cx.CV.sec = 'market';
    run(cx, `dosBoardClick({ target: { closest: sel => (sel === '[data-cvgo]' ? { dataset: { cvgo: 'B9' } } : null) } })`);
    check(cx.CV.sec === 'dossier' && went.length === 1, `${lab} board: a symbol link sets the 360° tab and lets the layer open it`);
    /* filters through the handlers */
    const ev = (ds, tag) => ({ target: { closest: sel => (sel.indexOf('[data-dos-b]') >= 0 && ds ? Object.assign({ dataset: ds, tagName: tag || 'BUTTON' }) : null) } });
    run(cx, 'DOS.bel = null;');
    cx.__ev = ev({ dosB: 'st', v: 'due' }); run(cx, 'dosBoardClick(__ev)');
    check(run(cx, 'DOS.brd.st') === 'due' && /"st":"due"/.test(cx.localStorage._m['dos.board.v1'] || ''), `${lab} board: the status chip filters and is remembered`);
  }
  finish();
}

function finish() {
  if (shares.length) {
    const med = shares.slice().sort((a, b) => a - b)[Math.floor(shares.length / 2)];
    const wm = whole.slice().sort((a, b) => a - b)[Math.floor(whole.length / 2)];
    check(med >= 0.3, `pictures first: the median share of words behind taps on researched lens cards should be ≥ 30%, got ${Math.round(med * 100)}%`);
    console.log(`company_dossier_render: words behind taps — researched lens cards median ${Math.round(med * 100)}% (${shares.length} records); whole group pages median ${Math.round(wm * 100)}%`);
  } else fails.push('no researched record was rendered (fixture missing?)');
  for (const e of errors.slice(0, 5)) fails.push('console.error: ' + e.slice(0, 300));
  if (fails.length) {
    console.log(`company_dossier_render: FAIL (${fails.length})`);
    for (const x of fails.slice(0, 50)) console.log(' - ' + x);
    process.exit(1);
  }
  console.log(`company_dossier_render: PASS — ${nRec} records, ${nPages} pages, ${nFans} fans, ${nTexts} research texts all on their pages`);
}
