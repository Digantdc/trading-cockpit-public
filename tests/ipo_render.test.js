/* Render + behaviour test for the IPOs tab, v3 (web/ipo.js core + web/ipo_hist.js + web/ipo.css; IPO_JS / IPO_HIST_JS /
   IPO_CSS point the suite at another copy, e.g. a mutated one). No network, no DOM library.

   Loads the two scripts in a bare VM beside the REAL web/briefing.js and stubbed app.js globals (esc, TABS, state, render,
   switchTab, DATA_DIR, a recording document / window), with three feeds: the live calendar (tests/fixtures/ipo/ipo.sample.json),
   the five-year history (history.sample.json) and the aftermarket file (perf.sample.json — lane A's shipped shape: slim
   columns, 0/1 flags, ragged rows; regenerate with tests/fixtures/ipo/gen_perf_fixture.py <repo>). It asserts:

     install    all-or-nothing (no app globals, no #table-wrap, TABS.ipo taken); ipo_hist.js alone registers nothing; the
                only new global is window.__ipo; a second load is a no-op; loading / missing / malformed feed placeholders
     pages      Now · Pipeline · History · Performance: every section id; no undefined / NaN / null / [object Object] in text
                or tips; nothing escaped twice; at most two lines of filter chrome (line 2 only on History / Performance)
     redirects  #ipo/summary · live · all → Now, matrix · history → History, listed → Performance (last 12 months),
                preipo → Pipeline, guide → Now with the drawer open; v2 market names; foreign hashes ignored; links round-trip
     columns    ▾ menu: range by typing (Enter), a bad number, presets, pick-list values, pills that remove, Clear all, sort,
                Show all — the rows kept equal an independent oracle, and the address carries every filter and sort
     calendar   every matrix cell's count equals an oracle of the placement rule; a cell click lists exactly its deals; a row
                click opens that deal's card inline (and the address says so); a second click closes it
     drawer     ⓘ opens it scoped to the page, Escape closes it, the History / Performance sections come from ipo_hist.js
     fallback   without ipo_perf.json: window states "—", supply / path / tiles say "building", since-offer carries the
                not-split-checked asterisk; without the history too, History says "not built yet" and Now still paints
     global     market, scope and search narrow every page; History's metric switch and its cell → Performance links;
                Performance cohorts; implausible "approx" values at IPO are left out of every sum
     honesty    GMP always beside its source and time; no fair value / upside / target / rating / consensus anywhere
     escaping   a hostile string in every feed field never reaches the markup raw; a feed of nulls still paints
     css        tokens only (no hex / rgb / hsl / named colour, no opacity), every class ipo-, a phone block
     live       when web/data/ipo.json (+ history + perf) exist, every page paints from them without a leak

     node tests/ipo_render.test.js            # exit 0 = pass (well under a minute)
     IPO_NO_LIVE=1 node tests/ipo_render.test.js   # the fixtures alone */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..');
const W = f => path.join(ROOT, 'web', f);
const JS_PATH = process.env.IPO_JS || W('ipo.js');
const HJS_PATH = process.env.IPO_HIST_JS || W('ipo_hist.js');
const CSS_PATH = process.env.IPO_CSS || W('ipo.css');
const SRC = fs.readFileSync(JS_PATH, 'utf8'), HSRC = fs.readFileSync(HJS_PATH, 'utf8'), CSS = fs.readFileSync(CSS_PATH, 'utf8');
const BF = fs.readFileSync(W('briefing.js'), 'utf8');
const FIXD = path.join(ROOT, 'tests', 'fixtures', 'ipo');
const FIX = JSON.parse(fs.readFileSync(path.join(FIXD, 'ipo.sample.json'), 'utf8'));
const HFIX = JSON.parse(fs.readFileSync(path.join(FIXD, 'history.sample.json'), 'utf8'));
const PFIX = JSON.parse(fs.readFileSync(path.join(FIXD, 'perf.sample.json'), 'utf8'));
const NOW = '2026-10-13';
const clone = o => JSON.parse(JSON.stringify(o));
const t0 = Date.now();
const LIMIT_S = Number(process.env.IPO_TEST_TIMEOUT_S) > 0 ? Number(process.env.IPO_TEST_TIMEOUT_S) : 120;
setTimeout(() => { console.error(`FAIL — timed out after ${LIMIT_S} s (a render or fetch loop?)`); process.exit(1); }, LIMIT_S * 1000).unref();

const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const isNil = v => v === null || v === undefined || (typeof v === 'number' && !isFinite(v));
const fmtNum = (v, d = 2) => isNil(v) ? '—' : Number(v).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });

/* ─────────────────────────── the VM ─────────────────────────── */
function boot(opts) {
  opts = opts || {};
  const warnings = [], renders = [], fetched = [], pushed = [], opened = [];
  const mkEl = id => ({ id, scrollTop: 0, _l: {}, dataset: {}, classList: { add() {}, remove() {}, contains: () => false },
    addEventListener(t, f) { (this._l[t] = this._l[t] || []).push(f); }, removeEventListener(t, f) { this._l[t] = (this._l[t] || []).filter(x => x !== f); }, scrollIntoView() {} });
  const wrap = mkEl('table-wrap'), winL = {};
  const feedFor = url => /ipo_history\.json/.test(url) ? ['hist', opts.hist === undefined ? HFIX : opts.hist] : /ipo_perf\.json/.test(url) ? ['perf', opts.perf === undefined ? PFIX : opts.perf] : ['ipo', opts.feed === undefined ? FIX : opts.feed];
  const ctx = {
    console: { warn: (...a) => warnings.push(a.join(' ')), log() {}, error: (...a) => warnings.push(a.join(' ')) },
    setTimeout: fn => { fn(); return 0; }, clearTimeout() {},
    fetch: url => {
      url = String(url); fetched.push(url);
      const [k, d] = feedFor(url);
      if (opts.reject && opts.reject.includes(k)) return Promise.reject(new Error('offline'));
      const ok = d !== null && !(opts.missing && opts.missing.includes(k));
      return Promise.resolve({ ok, status: ok ? 200 : 404, json: () => (opts.badJson && opts.badJson.includes(k)) ? Promise.reject(new SyntaxError('Unexpected token')) : Promise.resolve(clone(d)) });
    },
    open: (u, t, f) => { opened.push([u, t, f]); return null; },
    document: { getElementById: id => id === 'table-wrap' ? (opts.noWrap ? null : wrap) : mkEl(id), querySelectorAll: () => [], addEventListener() {} },
    location: { hash: opts.hash || '' },
    history: { replaceState: (a, b, h) => { ctx.location.hash = h; }, pushState: (a, b, h) => { pushed.push(h); ctx.location.hash = h; } },
    performance: { getEntriesByType: () => [] }, URL,
    __G: { TABS: Object.assign({}, opts.tabs || { home: { home: true }, mrm: { virtual: true } }), state: { tab: 'home' } },
    render() {
      renders.push(ctx.__G.state.tab);
      if (renders.length > 2000) throw new Error('render loop');
      const t = ctx.__G.TABS[ctx.__G.state.tab];
      if (t && t.custom && t.build) ctx.__html = t.custom(t.build());
    },
    switchTab(t) { if (!ctx.__G.TABS[t]) return; ctx.__G.state.tab = t; ctx.location.hash = '#' + t; ctx.render(); },
    esc, isNil, fmtNum, fmtInt: v => isNil(v) ? '—' : Math.round(v).toLocaleString('en-US'), tipShort: s => String(s).split('. ')[0], heatStyle: () => '',
    tvUrl: s => 'https://www.tradingview.com/chart/?symbol=' + encodeURIComponent(s), dispSym: s => s,
    __ipo: { now: opts.now || NOW },
    IPO_BOOT_HASH: opts.bootHash || '',
  };
  ctx.window = ctx;
  ctx.addEventListener = (t, f) => { (winL[t] = winL[t] || []).push(f); };
  ctx.removeEventListener = (t, f) => { winL[t] = (winL[t] || []).filter(x => x !== f); };
  vm.createContext(ctx);
  if (!opts.noGlobals) vm.runInContext("const TABS = __G.TABS; const state = __G.state; const DATA_DIR = './data/';", ctx, { filename: 'app-globals.js' });
  vm.runInContext(BF, ctx, { filename: 'briefing.js' });
  const before = new Set(Object.keys(ctx));
  if (!opts.noCore) vm.runInContext(SRC, ctx, { filename: path.basename(JS_PATH) });
  if (!opts.noHistJs) vm.runInContext(HSRC, ctx, { filename: path.basename(HJS_PATH) });
  const added = Object.keys(ctx).filter(k => !before.has(k));
  const api = ctx.__ipo || {};
  const B = {
    ctx, warnings, renders, fetched, pushed, opened, wrap, winL, added, api, S: api.S, K: api.K, T: ctx.__G.TABS.ipo,
    get html() { return ctx.__html || ''; },
    paint() { ctx.render(); return ctx.__html || ''; },
    /* a click through the ONE delegated listener on an element carrying these data- attributes */
    click(dataset, o) {
      o = o || {};
      const el = { dataset: dataset || {}, tagName: o.tag || 'BUTTON', id: o.id || '', classList: { contains: () => false },
        closest(sel) { return sel === 'a' ? null : sel === '.ipo-cmenu' ? (o.inMenu ? el : null) : (o.miss ? null : el); } };
      let prevented = false;
      (wrap._l.click || []).forEach(f => f({ target: el, preventDefault() { prevented = true; } }));
      return prevented;
    },
    field(type, id, value, key) {
      const ev = { target: { id, value, tagName: 'INPUT', dataset: {}, closest: () => null }, key, preventDefault() {} };
      (wrap._l[type] || []).forEach(f => f(ev));
      return ev;
    },
    winKey(key) { const ev = { key, target: {}, preventDefault() {} }; (winL.keydown || []).forEach(f => f(ev)); },
    hashchange(newURL) { (winL.hashchange || []).forEach(f => f({ newURL })); },
  };
  return B;
}
const settle = async () => { for (let i = 0; i < 8; i++) await new Promise(r => setImmediate(r)); };
async function ready(opts) {
  const b = boot(opts);
  if (b.T) { b.ctx.switchTab('ipo'); await settle(); }
  return b;
}

/* ─────────────────────────── helpers ─────────────────────────── */
const fails = [];
let checks = 0;
const check = (ok, msg) => { checks++; if (!ok) fails.push(msg); };
const dec = s => s.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, '&');
const text = html => dec(html.replace(/<svg[\s\S]*?<\/svg>/g, ' ').replace(/<[^>]+>/g, ' ')).replace(/\s+/g, ' ');
const tips = html => { const out = []; const re = / data-tip="([^"]*)"/g; let m; while ((m = re.exec(html))) out.push(dec(m[1])); return out; };
function leaks(html, label) {
  const t = text(html) + ' ' + tips(html).join(' | ');
  for (const bad of ['undefined', 'NaN', '[object Object]', 'Infinity']) check(!t.includes(bad), `${label}: "${bad}" leaks into the page`);
  check(!/\bnull\b/.test(t), `${label}: "null" leaks into the page`);
  check(!/&amp;(amp|lt|gt|quot|#39);/.test(html), `${label}: something is escaped twice`);
}
/* the markup of one table block, by table id */
const tblock = (html, id) => { const i = html.indexOf(`id="ipo-tb-${id}"`); if (i < 0) return ''; const j = html.indexOf('id="ipo-tb-', i + 10); const k = html.indexOf('<section', i); return html.slice(i, Math.min(j < 0 ? html.length : j, k < 0 ? html.length : k)); };
const rowIds = (html, id) => { const b = tblock(html, id), out = []; const re = /<tr class="[^"]*" data-ipo-row="([^"]*)" data-ipo-t="([a-z]+)"/g; let m; while ((m = re.exec(b))) if (m[2] === id) out.push(dec(m[1])); return out; };
const tcount = (html, id) => { const m = new RegExp(`id="ipo-tb-${id}"><div class="ipo-tbar"><span class="ipo-tn"><b>([\\d,]+)</b>`).exec(html); return m ? Number(m[1].replace(/,/g, '')) : null; };
const setEq = (a, b) => a.length === b.length && [...a].sort().join('\n') === [...b].sort().join('\n');
const utc = s => { const m = /^(\d{4})-(\d\d)-(\d\d)/.exec(typeof s === 'string' ? s : ''); return m ? Date.UTC(+m[1], +m[2] - 1, +m[3]) : null; };
const D = 864e5;

/* the placement rule (brief §4.1), written out independently */
function oCol(r, now) {
  const t = utc(now), dow = new Date(t).getUTCDay(), mon = t - ((dow + 6) % 7) * D, sun = mon + 6 * D, nsun = mon + 13 * D, end = t + 30 * D, l7 = t - 7 * D;
  if (r.status === 'listed') { const x = utc(r.dates && r.dates.list); return x !== null && x <= t && x >= l7 ? 'l7' : null; }
  if (!['approved', 'open', 'closed', 'allotted'].includes(r.status)) return null;
  const active = r.status !== 'approved';
  if (r.date_precision === 'tbd') return active ? 'this' : null;
  const x = utc((r.next_event && r.next_event.date) || (r.dates && r.dates.list));
  if (x === null || x < mon) return active ? 'this' : null;
  if (x <= sun) return 'this';
  if (x <= nsun) return 'next';
  return x <= end ? 'later' : null;
}
/* institutional (brief §3; scope decision 2026-10-20: second listings in, direct listings out), written out independently;
   the aftermarket file's own flag wins where it has the row */
function oInst(r, perfIdx) {
  const p = perfIdx.get(r.id);
  if (p && (p.inst === 0 || p.inst === 1 || p.inst === true || p.inst === false)) return !!p.inst;
  if (r.is_spac || r.kind === 'spac' || r.kind === 'fpo' || r.kind === 'direct' || /\bFPO\b/i.test(String(r.name_en || r.name || ''))) return false;
  if (['sme', 'gem', 'konex'].includes(String(r.board || '').toLowerCase())) return false;
  if (typeof r.deal_size_usd === 'number' && r.deal_size_usd > 0) return r.deal_size_usd >= 25e6;
  if (typeof r.mcap_usd === 'number' && r.mcap_usd > 0) return r.mcap_usd >= 1e8;
  return true;
}
const normName = s => String(s || '').toLowerCase().replace(/\b(limited|ltd|inc|incorporated|corp|corporation|co|company|holdings?|group|plc|sa|ag|nv|llc|lp|bhd|tbk|kk)\b\.?/g, '').replace(/[^\p{L}\p{N}]+/gu, '');
/* Now's rows (coordinator 2026-10-20): the live feed + every history listing of the last 30 days it does not carry as listed,
   one row per listing (same id · market + ticker + day · market + day + name · a ticker-less row and a ticker row on the same
   market + day with the same non-round deal) */
function oNowRows(feedRows, H, now) {
  const ix = {}; H.cols.forEach((c, i) => { ix[c] = i; });
  const t = utc(now), live = feedRows.filter(r => r && typeof r === 'object');
  const has = (cc, k) => live.find(r => r.status === 'listed' && r.cc === cc && k(r));
  const extra = [];
  for (const a of H.rows) {
    const list = String(a[ix.list_date]).slice(0, 10), age = (t - utc(list)) / D;
    if (!(age >= 0 && age <= 30)) continue;
    const cc = a[ix.cc], id = a[ix.id], tk = a[ix.ticker], nm = a[ix.name_en] || a[ix.name];
    if (has(cc, r => r.id === id || ((r.dates && r.dates.list) === list && ((tk && String(r.ticker || '').toUpperCase() === String(tk).toUpperCase()) || normName(r.name_en || r.name) === normName(nm))))) continue;
    extra.push({ id, cc, ticker: tk, name: a[ix.name], name_en: a[ix.name_en], status: 'listed', dates: { list }, deal_size_usd: a[ix.deal_size_usd], board: a[ix.board], is_spac: a[ix.is_spac] === true, _h: 1 });
  }
  const out = [], seen = new Set();
  for (const r of live.concat(extra)) {
    const list = r.status === 'listed' ? (r.dates && r.dates.list) : '';
    const reg = ['id:' + r.id], look = ['id:' + r.id];
    if (r.ticker) { const k = 'tk:' + r.cc + String(r.ticker).toUpperCase() + (list || ''); reg.push(k); look.push(k); }
    if (list) {
      for (const n of [r.name_en, r.name]) if (normName(n).length >= 2) { const k = 'nm:' + r.cc + list + normName(n); reg.push(k); look.push(k); }
      if (typeof r.deal_size_usd === 'number' && r.deal_size_usd >= 1e6 && Math.round(r.deal_size_usd) % 100000 !== 0) {
        const d = r.cc + list + Math.round(r.deal_size_usd);
        if (r.ticker) { reg.push('ddt:' + d); look.push('ddq:' + d); } else { reg.push('ddq:' + d); look.push('ddt:' + d); }
      }
    }
    const dup = look.some(k => seen.has(k));
    reg.forEach(k => seen.add(k));
    if (!dup) out.push(r);
  }
  return out;
}
const perfIndex = P => { const m = new Map(); if (!P || !Array.isArray(P.cols)) return m; for (const a of P.rows) { const o = {}; P.cols.forEach((c, i) => { o[c] = a[i]; }); m.set(o.id, o); } return m; };

const SECTIONS = {
  now: ['ipo-verdict', 'ipo-win', 'ipo-calm', 'ipo-drill', 'ipo-debuts', 'ipo-supply'],
  pipeline: ['ipo-pverdict', 'ipo-pipe', 'ipo-pre', 'ipo-wd'],
  history: ['ipo-hverdict', 'ipo-hmy', 'ipo-hq', 'ipo-hsy', 'ipo-hval', 'ipo-hsize', 'ipo-hlg', 'ipo-hbk', 'ipo-hbas'],
  performance: ['ipo-cverdict', 'ipo-tiles', 'ipo-path', 'ipo-grow', 'ipo-co', 'ipo-short'],
};
const FORBID = /fair value|upside|price target|target price|\brating\b|\bconsensus\b|undervalued|overvalued/i;
const ALLOWED = /(never|no)( a)? fair value|no target|no rating|no consensus|ratings?, (no )?upside|no upside/gi;

async function main() {
  /* ─── install ─── */
  {
    const b = boot({ noGlobals: true });
    check(!b.T && b.warnings.some(w => /globals missing/.test(w)), 'install: no app globals → nothing installed, one warning');
    const c = boot({ tabs: { ipo: { custom: () => 'theirs' } } });
    check(c.ctx.__G.TABS.ipo.custom() === 'theirs' && c.warnings.some(w => /already defined/.test(w)), 'install: a taken TABS.ipo is left untouched');
    const d = boot({ noWrap: true });
    check(!d.T && d.warnings.some(w => /table-wrap missing/.test(w)), 'install: no #table-wrap → nothing installed');
    const e = boot({ noCore: true });
    check(!e.T && e.warnings.some(w => /ipo\.js is not installed/.test(w)), 'install: ipo_hist.js alone registers nothing and says why');
    const f = boot();
    check(f.T && f.T.virtual === true && typeof f.T.custom === 'function' && typeof f.T.build === 'function', 'install: TABS.ipo is a virtual custom tab');
    check(f.added.length === 1 && f.added[0] === '__ipo' || f.added.every(k => k === '__ipo'), 'install: the only new global is window.__ipo (' + f.added.join(',') + ')');
    check(typeof f.api.P.history === 'function' && typeof f.api.P.performance === 'function', 'install: ipo_hist.js registers History and Performance');
    const n0 = (f.wrap._l.click || []).length;
    vm.runInContext(SRC, f.ctx, { filename: 'again.js' });
    check((f.wrap._l.click || []).length === n0, 'install: a second load is a no-op');
    check(/Loading IPO monitor/.test(f.T.custom({ loading: true })), 'feed: loading placeholder');
    check(/IPO feed not built yet/.test(f.T.custom({ missing: true })), 'feed: missing placeholder');
    const g = await ready({ missing: ['ipo'] });
    check(/IPO feed not built yet/.test(g.html), 'feed: a 404 on ipo.json is the "not built yet" placeholder');
    const h = await ready({ badJson: ['ipo'] });
    check(/IPO feed not built yet/.test(h.html) && h.warnings.some(w => /feed unavailable/.test(w)), 'feed: a malformed ipo.json is a placeholder plus one warning');
    const i = await ready({ reject: ['hist', 'perf'] });
    check(i.html.includes('id="ipo-calm"') && !i.warnings.length, 'feed: optional files rejected → Now still paints, no warning');
  }

  /* ─── pages ─── */
  const b = await ready();
  const { S, K } = b;
  check(b.fetched.some(u => /ipo_history\.json/.test(u)) && b.fetched.some(u => /ipo_perf\.json/.test(u)), 'data: Now loads the history and the aftermarket file after the calendar');
  for (const pg of ['now', 'pipeline', 'history', 'performance']) {
    b.click({ ipoSet: 'p:' + pg });
    await settle();
    const html = b.paint();
    check(S.page === pg, `pages: p:${pg} opens it`);
    for (const id of SECTIONS[pg]) check(html.includes(`id="${id}"`), `pages: ${pg} has #${id}`);
    leaks(html, 'pages/' + pg);
    check((html.match(/class="ipo-ctl"/g) || []).length === 1, `chrome: ${pg} has exactly one global control line`);
    const l2 = (html.match(/class="ipo-l2"/g) || []).length;
    check(pg === 'history' || pg === 'performance' ? l2 === 1 : l2 === 0, `chrome: ${pg} has ${pg === 'history' || pg === 'performance' ? 'one' : 'no'} line 2`);
    check(!/data-ipo-set="(s|sec|sz|spac|sme):/.test(html), `chrome: ${pg} has no Status / Sector / Size / Show chip rows`);
    check((html.match(/class="ipo-page( active)?"/g) || []).length === 4, `chrome: ${pg} page bar has four pages`);
    const t2 = text(html).replace(ALLOWED, '');
    check(!FORBID.test(t2), `honesty: ${pg} prints no fair value / upside / target / rating / consensus (${(FORBID.exec(t2) || [''])[0]})`);
    check(b.ctx.location.hash === (pg === 'now' ? '#ipo' : '#ipo/' + pg), `hash: ${pg} → ${b.ctx.location.hash}`);
  }
  check(b.pushed.length >= 3, 'hash: a page change is a history entry');

  /* ─── redirects ─── */
  const REDIR = [['#ipo/summary', 'now', '#ipo'], ['#ipo/live', 'now', '#ipo'], ['#ipo/all', 'now', '#ipo'], ['#ipo/matrix', 'history', '#ipo/history'],
    ['#ipo/history', 'history', '#ipo/history'], ['#ipo/listed', 'performance', '#ipo/performance?co=l12m'], ['#ipo/preipo', 'pipeline', '#ipo/pipeline'],
    ['#ipo/guide', 'now', '#ipo'], ['#ipo?m=India&s=open', 'now', '#ipo?m=IN'], ['#ipo/history?y=2021&m=hk', 'history', '#ipo/history?m=HK'], ['#ipo/nonsense', 'now', '#ipo']];
  for (const [h, pg, want] of REDIR) {
    const r = await ready({ bootHash: h });
    check(r.S.page === pg && r.ctx.location.hash === want, `redirect: ${h} → ${pg} ${want} (got ${r.S.page} ${r.ctx.location.hash})`);
    if (h === '#ipo/guide') check(r.S.drawer === true && r.html.includes('id="ipo-drawer"'), 'redirect: #ipo/guide opens the drawer');
    if (h === '#ipo/listed') check(r.S.co === 'l12m' && /Last 12m/.test(r.html), 'redirect: #ipo/listed opens Performance on the last 12 months');
  }
  check(b.api.parseHash('#home') === null && b.api.parseHash('#ipofoo') === null, 'hash: foreign hashes are not ours');
  {
    const r = await ready();
    r.hashchange('http://x/#ipo/performance?m=US&co=2021&co.since=..-0.5&co.s=-raised');
    check(r.S.page === 'performance' && r.S.market === 'US' && r.S.co === '2021' && r.S.f.co.since.hi === -0.5 && r.S.sort.co.k === 'raised' && r.S.sort.co.dir === 'desc', 'hash: a hashchange applies page, market, cohort, filter and sort');
    r.paint();
    check(r.ctx.location.hash === '#ipo/performance?m=US&co=2021&co.since=..-0.5&co.s=-raised', 'hash: the link round-trips exactly (' + r.ctx.location.hash + ')');
    r.hashchange('http://x/#ipo/pipeline');
    check(r.S.page === 'pipeline' && r.S.market === 'ALL', 'hash: a link leaves out a key → that key is its default');
  }

  /* ─── Performance: column filters ─── */
  {
    const r = await ready({ bootHash: '#ipo/performance' });
    const J = r.K.hist(), base = J.rows.filter(j => j.inst);
    let html = r.paint();
    check(tcount(html, 'co') === base.length, `columns: the company matrix starts with every institutional IPO (${tcount(html, 'co')} vs ${base.length})`);
    check(rowIds(html, 'co').length === Math.min(100, base.length), 'columns: ≤ 100 rows drawn before "Show all"');
    r.click({ ipoMenu: 'since', ipoT: 'co' });
    html = r.html;
    check(r.S.menu && r.S.menu.k === 'since' && html.includes('id="ipo-cmenu"') && /data-col="since" data-t="co"/.test(html), 'columns: ▾ opens the menu for its column');
    check(/Sort ↑|↑ low → high/.test(html) && html.includes('data-ipo-mpick=') && html.includes('or type a range'), 'columns: the menu offers sort, tick-box ranges and a typed range');
    r.field('input', 'ipo-cm-hi', '-50');
    r.field('keydown', 'ipo-cm-hi', '-50', 'Enter');
    html = r.html;
    const o1 = base.filter(j => typeof j.since === 'number' && j.since <= -0.5);
    check(r.S.f.co.since && r.S.f.co.since.hi === -0.5 && r.S.menu === null, 'columns: typing −50 and Enter sets Since offer ≤ −50% and closes the menu');
    check(tcount(html, 'co') === o1.length, `columns: the rows kept equal the oracle (${tcount(html, 'co')} vs ${o1.length})`);
    check((html.match(/class="ipo-pill"/g) || []).length === 1 && text(tblock(html, 'co')).includes('Since offer: below −50%'), 'columns: the filter shows as one pill, named by its preset');
    check(/co\.since=\.\.-0\.5/.test(r.ctx.location.hash), 'columns: the filter is in the address');
    check(/ipo-thm on/.test(tblock(html, 'co')), 'columns: the ▾ of a filtered column is lit');
    check(text(html.slice(html.indexOf('ipo-cverdict'), html.indexOf('ipo-tiles'))).includes('Since offer: below −50%'), 'columns: the verdict names the filter in force');
    r.click({ ipoMenu: 'since', ipoT: 'co' });
    r.field('input', 'ipo-cm-hi', '-40');
    r.field('keydown', 'ipo-cm-hi', '-40', 'Enter');
    check(text(tblock(r.html, 'co')).includes('Since offer ≤ −40%'), 'columns: a range that is no preset reads as a range on its pill');
    r.click({ ipoMenu: 'since', ipoT: 'co' });
    r.field('input', 'ipo-cm-hi', '-50');
    r.field('keydown', 'ipo-cm-hi', '-50', 'Enter');
    // a bad number keeps the filter and says why
    r.click({ ipoMenu: 'raised', ipoT: 'co' });
    r.field('input', 'ipo-cm-lo', 'abc');
    r.field('keydown', 'ipo-cm-lo', 'abc', 'Enter');
    check(r.S.menu && /Type a number/.test(r.S.menu.err || '') && !r.S.f.co.raised, 'columns: an unreadable number is refused with a message');
    r.field('input', 'ipo-cm-lo', '1.5B');
    r.click({ ipoMact: 'apply', ipoT: 'co' }, { inMenu: true });
    check(r.S.f.co.raised && r.S.f.co.raised.lo === 1.5e9, 'columns: "1.5B" in a $ column reads as $1.5B');
    // tick-box ranges: every range from 0% up = day 1 at or above the offer
    r.click({ ipoMenu: 'd1', ipoT: 'co' });
    for (const k of ['0..0.1', '0.1..0.2', '0.2..0.5', '0.5..1', '1..2', '2..']) r.click({ ipoMpick: k, ipoT: 'co' }, { inMenu: true });
    html = r.html;
    check(r.S.f.co.d1 && r.S.f.co.d1.in && r.S.f.co.d1.in.length === 6 && text(html).includes('Day 1: 0% – +10%'), 'columns: ticked ranges make one filter, named on its pill');
    const o2 = base.filter(j => typeof j.since === 'number' && j.since <= -0.5 && typeof j.deal === 'number' && j.deal >= 1.5e9 && typeof j.d1 === 'number' && j.d1 >= 0);
    check(tcount(html, 'co') === o2.length, `columns: three filters compose (${tcount(html, 'co')} vs ${o2.length})`);
    // a pill removes its filter; Clear all removes the rest
    r.click({ ipoUnf: 'raised', ipoT: 'co' });
    check(!r.S.f.co.raised && r.S.f.co.since && r.S.f.co.d1, 'columns: a pill click removes only its filter');
    r.click({ ipoUnf: '*', ipoT: 'co' });
    html = r.html;
    check(!Object.keys(r.S.f.co).length && tcount(html, 'co') === base.length && !/co\.since=/.test(r.ctx.location.hash), 'columns: Clear all restores every row and the address');
    // pick-list
    r.click({ ipoMenu: 'sec', ipoT: 'co' });
    html = r.html;
    check(/data-ipo-mpick="Information Technology"/.test(html), 'columns: a text column offers its values');
    r.click({ ipoMpick: 'Information Technology', ipoT: 'co' }, { inMenu: true });
    r.click({ ipoMpick: 'Health Care', ipoT: 'co' }, { inMenu: true });
    check(r.S.menu && r.S.menu.k === 'sec', 'columns: the pick-list stays open while values are ticked');
    html = r.html;
    const o3 = base.filter(j => j.sec === 'Information Technology' || j.sec === 'Health Care');
    check(tcount(html, 'co') === o3.length && /co\.sec=%3DInformation%20Technology%7CHealth%20Care/.test(r.ctx.location.hash), `columns: two ticked values keep either (${tcount(html, 'co')} vs ${o3.length}) and travel in the address`);
    r.click({ ipoMpick: 'Health Care', ipoT: 'co' }, { inMenu: true });
    check(r.S.f.co.sec.in.length === 1, 'columns: a second tick removes the value');
    r.click({}, { miss: true });
    check(r.S.menu === null, 'columns: a click outside the menu closes it');
    // sort, show all
    r.click({ ipoSort: 'since', ipoT: 'co' });
    check(r.S.sort.co.k === 'since' && r.S.sort.co.dir === 'desc' && /co\.s=-since/.test(r.ctx.location.hash), 'columns: a header click sorts (numbers high first) and the address says so');
    r.click({ ipoSort: 'since', ipoT: 'co' });
    check(r.S.sort.co.dir === 'asc' && /co\.s=since/.test(r.ctx.location.hash), 'columns: a second click flips the sort');
    r.click({ ipoUnf: '*', ipoT: 'co' });
    r.click({ ipoAll: 'co' });
    html = r.html;
    check(rowIds(html, 'co').length === base.length, 'columns: Show all draws every row');
    // the Kind column (pick-list) and the 2nd listing badge
    r.click({ ipoUnf: '*', ipoT: 'co' });
    r.click({ ipoMenu: 'kind', ipoT: 'co' });
    check(/data-ipo-mpick="2nd listing"/.test(r.html), 'kind: the Kind column offers 2nd listing');
    r.click({ ipoMpick: '2nd listing', ipoT: 'co' }, { inMenu: true });
    const o4 = base.filter(j => j.kind === 'second_listing');
    check(o4.length > 0 && tcount(r.html, 'co') === o4.length, `kind: 2nd listings stay institutional and the pick-list keeps exactly them (${tcount(r.html, 'co')} vs ${o4.length})`);
    check(/class="ipo-kind ipo-kind-2"[^>]*data-tip="2nd listing — company already listed elsewhere; pricing anchors to that line"/.test(tblock(r.html, 'co')), 'kind: second listings carry the 2nd listing badge and its tip');
    check(!base.some(j => j.kind === 'direct' || j.kind === 'spac' || j.kind === 'fpo'), 'kind: direct listings, SPACs and FPOs are outside the institutional scope');
    r.click({ ipoUnf: '*', ipoT: 'co' });
    r.click({}, { miss: true });
    check(/>dilution</.test(r.html) && !/share count</.test(r.html) && /negative = new shares diluted each holder/.test(r.html), 'grow: the share-count leg reads "dilution" with its tip');
    r.click({ ipoAll: 'co' });
    // a row opens its detail strip
    const id0 = rowIds(r.html, 'co')[0];
    r.click({ ipoRow: id0, ipoT: 'co' });
    check(r.html.includes('class="ipo-strip1"'), 'columns: a row click opens its one-line detail strip');
    // an implausible approx value at IPO is left out
    const bad = J.rows.find(j => j.valSrc === 'rejected');
    check(!!bad && bad.valIpo === null && bad.valChg === null, 'values: an implausible approx value at IPO (fixture row 7) is rejected, Δ value with it');
    const sumIpo = J.rows.reduce((s, j) => s + (typeof j.valIpo === 'number' ? j.valIpo : 0), 0);
    check(sumIpo < 1e14, 'values: no sum carries the rejected value');
    // derived columns the file leaves out
    const withX = J.rows.filter(j => typeof j.x === 'number');
    check(withX.length > 50 && withX.every(j => Math.abs((1 + j.since) / (1 + j.b) - 1 - j.x) < 1e-9), 'values: vs index is derived from since and the index return when the file leaves it out');
    check(J.rows.some(j => j.inst === true) && J.rows.some(j => j.inst === false), 'values: inst read from 0/1 flags');
  }

  /* ─── Now: calendar matrix + drill + card ─── */
  {
    const r = await ready();
    const pidx = perfIndex(PFIX);
    const rows = oNowRows(FIX.rows, HFIX, NOW).filter(x => oInst(x, pidx));
    check(rows.some(x => x._h), 'now: the history adds listings the live feed does not carry (fixture: us:YNAR)');
    const cnt = {};
    for (const x of rows) { const c = oCol(x, NOW); if (!c) continue; const cc = x.cc; cnt[cc + '.' + c] = (cnt[cc + '.' + c] || 0) + 1; cnt['ALL.' + c] = (cnt['ALL.' + c] || 0) + 1; }
    let html = r.paint();
    const cells = {}; const re = /data-ipo-cell="([A-Z]+\.[a-z0-9]+)"[^>]*>(?:<span class="ipo-cc-1"><b>(\d+)<\/b>|<span class="muted">·)/g; let m;
    while ((m = re.exec(html))) cells[m[1]] = m[2] ? Number(m[2]) : 0;
    const keys = new Set(Object.keys(cnt).concat(Object.keys(cells).filter(k => cells[k])));
    let okAll = Object.keys(cells).length > 0;
    for (const k of keys) if ((cells[k] || 0) !== (cnt[k] || 0)) { okAll = false; fails.push(`calendar: cell ${k} shows ${cells[k] || 0}, the rule says ${cnt[k] || 0}`); }
    check(okAll, 'calendar: every matrix cell equals the placement oracle');
    const best = Object.keys(cnt).filter(k => !k.startsWith('ALL')).sort((a, b2) => cnt[b2] - cnt[a])[0];
    r.click({ ipoCell: best });
    html = r.html;
    const want = rows.filter(x => best === x.cc + '.' + oCol(x, NOW)).map(x => x.id);
    check(r.S.cal === best && setEq(rowIds(html, 'cal'), want), `calendar: a click on ${best} lists exactly its ${want.length} deals`);
    check(r.ctx.location.hash.includes('cal=' + best), 'calendar: the cell is in the address');
    r.click({ ipoRow: want[0], ipoT: 'cal' });
    html = r.html;
    check(html.includes(`id="ipo-card-${want[0]}"`) && html.includes('class="ipo-xrow"'), 'calendar: a row click opens that deal\'s card inline');
    check(r.ctx.location.hash.includes('d=' + encodeURIComponent(want[0])), 'calendar: the open card is in the address');
    check((html.match(/class="ipo-card /g) || []).length === 1, 'calendar: one card at a time');
    r.click({ ipoRow: want[0], ipoT: 'cal' });
    check(!r.html.includes('class="ipo-xrow"'), 'calendar: a second click closes it');
    // a deep link reproduces cell + card
    const d = await ready({ bootHash: '#ipo?cal=' + best + '&d=' + encodeURIComponent(want[0]) });
    check(d.html.includes(`id="ipo-card-${want[0]}"`) && d.S.cal === best, 'calendar: a deep link opens the cell and the card');
    // GMP honesty in the drill and the debuts
    for (const id of ['cal', 'deb']) {
      const blk = tblock(r.paint(), id), gm = blk.match(/<td class="num">[^]*?<\/td>/g) || [];
      const gmpCells = gm.filter(c => /ipo-dv"[^>]*>(▲|▼|·) [+−]?[\d.,]+%/.test(c) && /GMP/.test(c));
      check(gmpCells.every(c => /ipo-badge/.test(c)), `honesty: every GMP figure in ${id} carries its source and time`);
    }
    // recent debuts: the merged set, 20 rows until Show all; one row per listing
    {
      const want30 = rows.filter(x => x.status === 'listed' && (u => u !== null && (utc(NOW) - u) / D >= 0 && (utc(NOW) - u) / D <= 30)(utc(x.dates && x.dates.list))).map(x => x.id);
      const h0 = r.paint();
      check(tcount(h0, 'deb') === want30.length && rowIds(h0, 'deb').length === Math.min(20, want30.length), `debuts: the last 30 days of listings, history + live (${tcount(h0, 'deb')} vs ${want30.length}), ≤ 20 drawn`);
      check(rowIds(h0, 'deb').includes('us:YNAR'), 'debuts: a history-only listing is there (us:YNAR)');
      check(rowIds(h0, 'sup').length <= 20, 'now: the supply calendar draws ≤ 20 rows until Show all');
      const dupFeed = clone(FIX), orb = dupFeed.rows.find(x => x.id === 'in:ORIENTCAB');
      dupFeed.rows.push(Object.assign(clone(orb), { id: 'in:orient-cables-tracker', ticker: null, tv_symbol: null }));
      dupFeed.rows.push(Object.assign(clone(orb), { id: 'in:orient-cables-2', ticker: null, tv_symbol: null, name: 'ORIENT CABLES LTD.', name_en: null, deal_size_usd: orb.deal_size_usd + 7 }));
      const dd = await ready({ feed: dupFeed });
      const ids = rowIds(dd.paint(), 'deb');
      check(ids.filter(x => /orient/i.test(x)).length === 1 && ids.includes('in:ORIENTCAB'), 'debuts: the same listing from two sources shows once, the richer row kept (' + ids.filter(x => /orient/i.test(x)).join(',') + ')');
    }
    // market, scope, search
    r.click({ ipoSet: 'm:IN' });
    html = r.html;
    check(r.S.market === 'IN' && /m=IN/.test(r.ctx.location.hash), 'global: the market control sets the market and the address');
    const ids = rowIds(html, 'cal').concat(rowIds(html, 'deb'));
    check(ids.length > 0 && ids.every(x => /^in:/.test(x)), 'global: India only on Now');
    check(!/data-ipo-cell="US\./.test(html), 'global: the matrix keeps the selected market\'s row only');
    r.click({ ipoSet: 'm:IN;tog' });
    check(r.S.market === 'ALL', 'global: a second click on the active window tile clears the market');
    const instN = rowIds(r.paint(), 'deb').length;
    r.click({ ipoSet: 'sc:all' });
    const allN = rowIds(r.html, 'deb').length;
    check(r.S.scope === 'all' && allN >= instN && /sc=all/.test(r.ctx.location.hash), `global: All listings adds the listings Institutional sets aside (${instN} → ${allN})`);
    const stip = tips(r.html).find(x => /^Institutional leaves out/.test(x)) || '';
    check(/SPACs/.test(stip) && /SME \/ GEM \/ KONEX/.test(stip) && /FPOs/.test(stip) && /direct listings/.test(stip) && /under \$25M/.test(stip) && /second listings stay in/.test(stip) && /sets aside \d+ of \d+/.test(stip), 'global: the Institutional tip lists what it removes, with counts');
    r.click({ ipoSet: 'sc:inst' });
    r.field('input', 'ipo-q', 'hd fire');
    html = r.html;
    check(r.S.q === 'hd fire' && /q=hd%20fire/.test(r.ctx.location.hash), 'global: the search box is in the address');
    const qids = rowIds(html, 'cal').concat(rowIds(html, 'deb'));
    check(qids.every(x => x === 'in:HDFIRE'), 'global: the search narrows the tables (' + qids.join(',') + ')');
    r.field('keydown', 'ipo-q', '', 'Enter');
    check(r.S.q === '', 'global: an empty search clears it');
    // the drawer
    r.click({ ipoDrawer: 'open' });
    html = r.html;
    check(r.S.drawer && html.includes('id="ipo-drawer"') && /How to read · Now/.test(text(html)) && /Calendar/.test(text(html.slice(html.indexOf('ipo-drawer')))), 'drawer: ⓘ opens it, scoped to Now');
    check(html.includes('class="ipo-honest"'), 'drawer: prints the honesty line');
    r.field('keydown', 'ipo-anything', '', 'Escape');
    check(!r.S.drawer && !r.html.includes('id="ipo-drawer"'), 'drawer: Escape closes it');
    r.click({ ipoDrawer: 'open' });
    r.winKey('Escape');
    check(!r.S.drawer, 'drawer: Escape from outside the tab closes it too');
    r.click({ ipoSet: 'p:history' });
    await settle();
    r.click({ ipoDrawer: 'open' });
    check(/Market × Year/.test(text(r.html.slice(r.html.indexOf('ipo-drawer')))), 'drawer: History\'s section comes from ipo_hist.js');
    r.click({ ipoSet: 'fold:dr-gloss' });
    check(/Money left on the table/.test(text(r.html.slice(r.html.indexOf('ipo-drawer')))) && /Quiet period ends \(Nasdaq\)/.test(text(r.html)), 'drawer: the glossary unfolds (with the quiet-period wording)');
    check(!/25 days is a rule|25-day rule/i.test(text(r.html)), 'drawer: 25 days is never called a rule');
  }

  /* ─── Pipeline: six rows per market until Show all ─── */
  {
    const feed = clone(FIX);
    for (let i = 0; i < 9; i++) feed.rows.push({ id: 'us:FILE' + i, name: 'Filer ' + i, ticker: 'FIL' + i, market: 'United States', cc: 'US', board: 'main', status: 'filed', date_precision: 'tbd', dates: { filed: '2026-10-0' + (i + 1) }, deal_size_usd: 5e7 + i * 1e6, currency: 'USD' });
    const r = await ready({ feed, bootHash: '#ipo/pipeline' });
    const us = rowIds(r.paint(), 'pipe').filter(x => /^us:/.test(x));
    check(us.length === 6, `pipeline: a market group draws 6 rows until Show all (${us.length})`);
    r.click({ ipoAll: 'pipe' });
    const all = rowIds(r.html, 'pipe').filter(x => /^us:/.test(x));
    check(all.length > 6 && /Show fewer/.test(r.html), `pipeline: Show all opens every group (${all.length}) and offers Show fewer`);
  }

  /* ─── boundaries: the week edges of the calendar, the inclusive bounds of a range filter ─── */
  {
    const day = n => new Date(utc(NOW) + n * D).toISOString().slice(0, 10);       // NOW is a Tuesday: Mon = −1, Sun = +5, next Sun = +12
    const mk = (id, status, next, prec, list) => ({ id, name: id, ticker: id.split(':')[1], market: 'United States', cc: 'US', exchange: 'NASDAQ', board: 'main', sector: 'Financials',
      status, date_precision: prec || 'day', dates: { list: list || null }, next_event: next ? { what: 'list', date: next } : null, deal_size_usd: 1e8, currency: 'USD', is_spac: false });
    const rows = [mk('us:MONM1', 'approved', day(-2)), mk('us:MON', 'approved', day(-1)), mk('us:SUN', 'approved', day(5)), mk('us:NMON', 'approved', day(6)), mk('us:NSUN', 'approved', day(12)),
      mk('us:NSUN1', 'approved', day(13)), mk('us:D30', 'approved', day(30)), mk('us:D31', 'approved', day(31)), mk('us:OPEN', 'open', day(-4)), mk('us:TBDA', 'approved', null, 'tbd'),
      mk('us:TBDO', 'open', null, 'tbd'), mk('us:L0', 'listed', null, 'day', day(0)), mk('us:L7', 'listed', null, 'day', day(-7)), mk('us:L8', 'listed', null, 'day', day(-8))];
    const want = { 'us:MONM1': null, 'us:MON': 'this', 'us:SUN': 'this', 'us:NMON': 'next', 'us:NSUN': 'next', 'us:NSUN1': 'later', 'us:D30': 'later', 'us:D31': null, 'us:OPEN': 'this',
      'us:TBDA': null, 'us:TBDO': 'this', 'us:L0': 'l7', 'us:L7': 'l7', 'us:L8': null };
    for (const x of rows) check(oCol(x, NOW) === want[x.id], `boundary oracle: ${x.id} → ${want[x.id]}`);
    const feed = Object.assign(clone(FIX), { rows });
    const r = await ready({ feed, hist: null, perf: null });
    for (const c of ['l7', 'this', 'next', 'later']) {
      r.click({ ipoCell: 'US.' + c });
      const got = rowIds(r.html, 'cal'), exp = rows.filter(x => want[x.id] === c).map(x => x.id);
      check(setEq(got, exp), `boundary: US · ${c} lists ${exp.join(',')} (got ${got.join(',')})`);
    }
    const p = await ready({ bootHash: '#ipo/performance' });
    const J = p.K.hist(), top = J.rows.filter(j => j.inst && typeof j.deal === 'number').sort((a, b2) => b2.deal - a.deal)[0];
    p.click({ ipoMenu: 'raised', ipoT: 'co' });
    p.field('input', 'ipo-cm-lo', String(top.deal / 1e6));
    p.field('input', 'ipo-cm-hi', String(top.deal / 1e6));
    p.field('keydown', 'ipo-cm-hi', String(top.deal / 1e6), 'Enter');
    const same = J.rows.filter(j => j.inst && j.deal === top.deal).length;
    check(tcount(p.html, 'co') === same && same >= 1, `boundary: a range whose both ends equal a row's value keeps that row (${tcount(p.html, 'co')} vs ${same})`);
  }

  /* ─── History: metric switch, sums, links ─── */
  {
    const r = await ready({ bootHash: '#ipo/history' });
    const base = r.K.hist().rows.filter(j => j.inst);
    for (const k of ['usd', 'n', 'd1', 'above', 'vsidx', 'val', 'left']) {
      r.click({ ipoSet: 'hm:' + k });
      const html = r.html;
      check(r.S.hm === k && html.includes('id="ipo-mxy"') && (k === 'usd' || r.ctx.location.hash.includes('hm=' + k)), `history: metric ${k} draws Market × Year (and the address carries it)`);
      leaks(html, 'history/' + k);
    }
    r.click({ ipoSet: 'hm:n' });
    const html = r.html, mx = html.slice(html.indexOf('id="ipo-mxy"'), html.indexOf('</table>', html.indexOf('id="ipo-mxy"')));
    const allRow = mx.slice(mx.lastIndexOf('ipo-mx-all'));
    const cellsN = (allRow.match(/<b[^>]*>([\d,]+)<\/b>/g) || []).map(s => Number(s.replace(/<[^>]+>/g, '').replace(/,/g, '')));
    check(cellsN.length && cellsN[cellsN.length - 1] === base.length, `history: the All × Total cell counts every institutional IPO (${cellsN[cellsN.length - 1]} vs ${base.length})`);
    check(cellsN.slice(0, -1).reduce((s, v) => s + v, 0) === base.length, 'history: the years add up to the total');
    const link = /data-ipo-set="(p:performance;m:US;co:2021;fx:co)"/.exec(html);
    check(!!link, 'history: a Market × Year cell links to Performance for that market and year');
    r.click({ ipoSet: 'p:performance;m:US;co:2021;fx:co' });
    await settle();
    const ph = r.html;
    check(r.S.page === 'performance' && r.S.market === 'US' && r.S.co === '2021' && r.ctx.location.hash === '#ipo/performance?m=US&co=2021', 'history: the link opens Performance on US · 2021');
    const kept = r.K.hist().rows.filter(j => j.inst && j.cc === 'US' && j.y === 2021);
    check(tcount(ph, 'co') === kept.length, `performance: the cohort is the market × year × scope (${tcount(ph, 'co')} vs ${kept.length})`);
    check(/Class of 2021/.test(text(ph)), 'performance: the verdict names the class');
    r.click({ ipoSet: 'p:history' });
    await settle();
    r.click({ ipoSet: 'p:performance;m:ALL;co:2022;fx:co;f:co.sec==Health Care' });
    await settle();
    check(r.S.f.co.sec && r.S.f.co.sec.in[0] === 'Health Care' && r.S.co === '2022', 'history: a Sector × Year cell opens Performance with that sector filtered');
    check(rowIds(r.html, 'co').length > 0 && /Sector: Health Care/.test(text(r.html)), 'performance: the sector filter is a pill and in the verdict');
    r.click({ ipoSet: 'co:l12m' });
    check(r.S.co === 'l12m' && /co=l12m/.test(r.ctx.location.hash), 'performance: cohort chips set the cohort');
  }

  /* ─── without the aftermarket file (and without the history) ─── */
  {
    const r = await ready({ perf: null });
    let html = r.paint();
    check(/ipo-ws ipo-ws-na/.test(html) && !/ipo-ws-hot|ipo-ws-open|ipo-ws-sel|ipo-ws-shut/.test(html), 'fallback: no aftermarket file → window states read "—"');
    check(/aftermarket analytics are building/.test(text(html)), 'fallback: the supply calendar says the rule-based unlocks are building');
    check(/class="ipo-wn"[^>]*><b[^>]*>[\d.]+×/.test(html), 'fallback: the window numbers are read from the history meanwhile');
    leaks(html, 'fallback/now');
    r.click({ ipoSet: 'p:performance' });
    await settle();
    html = r.html;
    check(/building/.test(text(html.slice(html.indexOf('ipo-tiles'), html.indexOf('ipo-path')))), 'fallback: the vs-index and drawdown tiles say building');
    check(/id="ipo-path"[^]*aftermarket analytics are building/.test(html), 'fallback: the return path says building');
    check(/ipo-unck/.test(tblock(html, 'co')), 'fallback: since-offer figures carry the not-split-checked asterisk');
    leaks(html, 'fallback/performance');
    r.click({ ipoSet: 'p:history' });
    await settle();
    r.click({ ipoSet: 'hm:vsidx' });
    check(/aftermarket analytics are building/.test(text(r.html)), 'fallback: Median vs index on History says building');
    leaks(r.html, 'fallback/history');
    const n = await ready({ perf: null, hist: null });
    check(n.html.includes('id="ipo-calm"') && /ipo-ws-na/.test(n.html), 'fallback: no history either → Now still paints');
    n.click({ ipoSet: 'p:history' });
    await settle();
    check(/not built yet/.test(text(n.html)), 'fallback: History says the five-year history is not built yet');
  }

  /* ─── escaping + nulls ─── */
  {
    const evil = '<img src=x onerror=alert(1)>"\'&<script>';
    const feed = clone(FIX);
    for (const r of feed.rows) { r.name = evil; r.name_en = evil; r.ticker = evil; r.exchange = evil; r.industry = evil; r.status_native = evil; if (r.gmp) r.gmp.source = evil; }
    for (const c of feed.pre_ipo || []) c.company = evil;
    const hist = clone(HFIX), ix = hist.cols.indexOf('name');
    for (const a of hist.rows) a[ix] = evil;
    const r = await ready({ feed, hist });
    for (const pg of ['now', 'pipeline', 'history', 'performance']) {
      r.click({ ipoSet: 'p:' + pg });
      await settle();
      const html = r.paint();
      check(!html.includes('<img src=x') && !html.includes('<script>'), `escaping: ${pg} never prints a feed string raw`);
      check(!/data-tip="[^"]*<img/.test(html), `escaping: ${pg} tips are escaped`);
    }
    const nfeed = clone(FIX);
    nfeed.rows = nfeed.rows.map(r0 => { const o = {}; for (const k of Object.keys(r0)) o[k] = null; o.id = r0.id; return o; });
    nfeed.stats = null; nfeed.sources = null; nfeed.pre_ipo = null;
    const z = await ready({ feed: nfeed });
    for (const pg of ['now', 'pipeline']) { z.click({ ipoSet: 'p:' + pg }); const html = z.paint(); check(html.includes('ipo-tab') && !/could not be drawn/.test(html), `nulls: ${pg} paints a feed of nulls`); leaks(html, 'nulls/' + pg); }
  }

  /* ─── tick boxes on every column: exchanges and value ranges (2026-10-20) ─── */
  {
    const n0 = await ready({ bootHash: '#ipo' });
    n0.paint();
    n0.click({ ipoMenu: 'mkt', ipoT: 'cal' });
    let html = n0.html;
    check(/class="ipo-cm-g">Market</.test(html) && /class="ipo-cm-g">Exchange</.test(html), 'ticks: the Market menu lists markets, then exchanges');
    const menu = html.slice(html.indexOf('id="ipo-cmenu"'));
    const exOpts = [...menu.slice(menu.indexOf('>Exchange<')).matchAll(/data-ipo-mpick="([^"]+)"[^>]*>.*?<b>([\d,]+)<\/b>/g)].slice(0, 2).map(m => [m[1], Number(m[2].replace(/,/g, ''))]);
    for (const [x] of exOpts) n0.click({ ipoMpick: x, ipoT: 'cal' }, { inMenu: true });
    html = n0.html;
    const want = exOpts.reduce((a, x) => a + x[1], 0);
    check(exOpts.length === 2 && tcount(html, 'cal') === want, `ticks: two exchanges keep the rows on either (${tcount(html, 'cal')} vs ${want})`);
    check(/cal\.mkt=/.test(n0.ctx.location.hash), 'ticks: the exchange filter is in the address');
    const r = await ready({ bootHash: '#ipo/performance' });
    const J = r.K.hist(), base = J.rows.filter(j => j.inst);
    r.paint();
    r.click({ ipoMenu: 'raised', ipoT: 'co' });
    html = r.html;
    check(/data-ipo-mpick="100000000\.\.250000000"/.test(html), 'ticks: a $ column lists size ranges');
    for (const k of ['100000000..250000000', '1000000000..5000000000']) r.click({ ipoMpick: k, ipoT: 'co' }, { inMenu: true });
    html = r.html;
    const o2 = base.filter(j => typeof j.deal === 'number' && ((j.deal >= 1e8 && j.deal < 2.5e8) || (j.deal >= 1e9 && j.deal < 5e9)));
    check(tcount(html, 'co') === o2.length, `ticks: two size ranges keep the rows in either (${tcount(html, 'co')} vs ${o2.length})`);
    check(text(tblock(html, 'co')).includes('$100M – $250M'), 'ticks: the pill names the ranges');
  }

  /* ─── css ─── */
  {
    const body = CSS.replace(/\/\*[\s\S]*?\*\//g, '');
    check(!/#[0-9a-fA-F]{3,8}\b/.test(body), 'css: no hex colours');
    check(!/\b(rgba?|hsla?)\(/.test(body), 'css: no rgb() / hsl()');
    check(!/:\s*(white|black|red|green|blue|gray|grey|orange|yellow|purple)\b/i.test(body), 'css: no named colours');
    check(!/\bopacity\s*:/.test(body), 'css: nothing dimmed with opacity');
    const sels = body.replace(/\{[^{}]*\}/g, '{}').replace(/@media[^{]*\{/g, '').replace(/@keyframes[^{]*\{[^]*?\}\s*\}/g, '');
    const classes = (sels.match(/\.[a-zA-Z][\w-]*/g) || []).filter(c => !/^\.(bull|bear|muted|num|chip|bf-verdict|bf-vh|on|active|sel|open|pos|neg|total|done|next|ahead|tba|unk|sorted|ipo-[\w-]+)$/.test(c));
    check(!classes.length, 'css: every class is ipo- (or a state class on one) — ' + [...new Set(classes)].join(' '));
    check(/@media \(max-width: 600px\)/.test(body), 'css: a phone block');
  }

  /* ─── live data ─── */
  if (!process.env.IPO_NO_LIVE) {
    const read = f => { try { return JSON.parse(fs.readFileSync(W('data/' + f), 'utf8')); } catch (e) { return undefined; } };
    const feed = read('ipo.json'), hist = read('ipo_history.json'), perf = read('ipo_perf.json');
    if (feed && Array.isArray(feed.rows) && !/SAMPLE/i.test(feed.method || '')) {
      const r = await ready({ feed, hist: hist === undefined ? null : hist, perf: perf === undefined ? null : perf, now: String(feed.as_of || NOW).slice(0, 10) });
      for (const pg of ['now', 'pipeline', 'history', 'performance']) {
        r.click({ ipoSet: 'p:' + pg });
        await settle();
        const html = r.paint();
        check(!/could not be drawn/.test(html), `live: ${pg} paints`);
        leaks(html, 'live/' + pg);
      }
      check(!r.warnings.length, 'live: no warning (' + r.warnings.slice(0, 2).join(' | ') + ')');
    }
  }

  const s = ((Date.now() - t0) / 1000).toFixed(1);
  if (fails.length) {
    console.error(`ipo_render: FAIL — ${fails.length} of ${checks} checks failed (${s} s)`);
    for (const f of fails.slice(0, 60)) console.error('  ✗ ' + f);
    process.exit(1);
  }
  console.log(`ipo_render: PASS — ${checks} checks · ${path.basename(JS_PATH)} + ${path.basename(HJS_PATH)} + ${path.basename(CSS_PATH)} · ${s} s`);
}
main().catch(e => { console.error('ipo_render: CRASH — ' + (e && e.stack || e)); process.exit(1); });
