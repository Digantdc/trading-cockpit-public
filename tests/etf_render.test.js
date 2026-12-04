/* Render + behaviour test for the ETFs tab (web/etf.js + web/etf.css; ETF_JS / ETF_CSS point the suite at another copy).
   No network, no DOM library. etf.js runs in a bare VM beside the REAL web/briefing.js and stubbed app.js globals (esc, TABS,
   state, render, switchTab, DATA_DIR, SHORTLIST + shortToggle / shortSave exactly as app.js has them, localStorage, a recording
   window). Two feeds: the edge fixtures (tests/fixtures/etf — 11 funds: a hostile name, an ETN, a 3× and a −3×, a fund too young
   for most windows, a missing shard, a data-check fund) and the REAL build (web/data/etf.json + etf/p/NN.json +
   etf/holders.json, when present; ETF_NO_LIVE=1 skips it). It asserts:

     install    all-or-nothing (no app globals, no #table-wrap, TABS.etf taken); the only new global is window.__etf; a second
                load is a no-op; loading / missing / malformed feed placeholders
     pages      Summary · Screener · Themes · Leveraged · Holders · Compare · Tracked · fund pages + the ⓘ drawer paint with no
                exception or warning and no undefined / NaN / null / [object Object] / Infinity, nothing escaped twice, no raw
                markup from a data string; at most two filter lines (line 2 only on the Screener)
     address    every page's hash round-trips: parse → want, a fresh boot from the link (ETF_BOOT_HASH), and hashchange
     screener   a tick-box filter, a typed range filter and a sort, each through the column menu — the rows kept equal an
                independent oracle over the raw file, in order; the address carries them; the pills remove them; CSV rows match
     lists      ✓ shortlist (app.js SHORTLIST) from a row click and back, "Compare selected"; Tracked add / remove
                ("etf-tracked" in localStorage) and its persistence
     funds      SPY, a 3× (TQQQ), a data-check fund (SMCX), the youngest fund with a profile, an ETN; Compare of three; Holders of
                NVDA (count = oracle over holders.json); a missing shard and a missing holders index each paint one line
     timing     Screener filter + sort + paint over every fund (scope All): median of 5 (target < 150 ms; printed)
     css        tokens only, no opacity, every class etf.js emits has a rule (hook classes excepted) and no rule names a class
                etf.js never emits; a phone block; ≤ 40 KB
     markets    (2026-11-06, tests/fixtures/etf_asia + the real web/data/etf/m files when present) chips lead line 1, US by
                default with no market file fetched; each market's file fetched once, its Main scope = the decision-6 oracle,
                its as_of, "Vs benchmark" + the benchmark / currency / US$ tips, every list page per market and under All
                (Market column after Name, tick + sort, address round trip); a fund link of an unloaded market, Tracked with
                the market's benchmark, Compare across markets (no benchmark line) and within one, cheaper twin inside its
                market, a cross-listing (badge, $/day Main, left out of totals), India without AUM, a listed market without a
                file, an unknown mk, and a public build that ships no market file (no chips, nothing requested)

     node tests/etf_render.test.js            # exit 0 = pass (well under a minute)
     ETF_NO_LIVE=1 node tests/etf_render.test.js   # the fixtures alone */
'use strict';
/* first-paint row count, read from etf.js so the test follows the UI */
const SHOW0 = Number((require('fs').readFileSync(require('path').join(__dirname, '..', 'web', 'etf.js'), 'utf8').match(/const SHOW0 = (\d+)/) || [0, 200])[1]);
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..');
const W = f => path.join(ROOT, 'web', f);
const JS_PATH = process.env.ETF_JS || W('etf.js');
const CSS_PATH = process.env.ETF_CSS || W('etf.css');
const SRC = fs.readFileSync(JS_PATH, 'utf8'), CSS = fs.readFileSync(CSS_PATH, 'utf8');
const BF = fs.readFileSync(W('briefing.js'), 'utf8');
const FIXD = path.join(ROOT, 'tests', 'fixtures', 'etf');
const FIXA = path.join(ROOT, 'tests', 'fixtures', 'etf_asia');
const FEEDS = {
  fix: { main: path.join(FIXD, 'etf.json'), pdir: path.join(FIXD, 'p'), holders: path.join(FIXD, 'holders.json'), mdir: path.join(FIXD, 'm') },
  /* the market fixture (2026-11-06): US + KR (shuffled columns, its own dicts) + HK (a cross-listing of QQQ) + IN (no AUM) +
     JP listed with no file */
  asia: { main: path.join(FIXA, 'etf.json'), pdir: path.join(FIXA, 'p'), holders: path.join(FIXA, 'holders.json'), mdir: path.join(FIXA, 'm') },
  live: { main: W('data/etf.json'), pdir: W('data/etf/p'), holders: W('data/etf/holders.json'), mdir: W('data/etf/m') },
};
const HAVE_LIVE = !process.env.ETF_NO_LIVE && fs.existsSync(FEEDS.live.main);
const PAINT_MS = Number(process.env.ETF_PAINT_MS) > 0 ? Number(process.env.ETF_PAINT_MS) : 150;
const t0 = Date.now();
const LIMIT_S = Number(process.env.ETF_TEST_TIMEOUT_S) > 0 ? Number(process.env.ETF_TEST_TIMEOUT_S) : 180;
setTimeout(() => { console.error(`FAIL — timed out after ${LIMIT_S} s (a render or fetch loop?)`); process.exit(1); }, LIMIT_S * 1000).unref();

const esc = s => String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const TXT = new Map();
const readTxt = f => { if (!TXT.has(f)) { let t = null; try { t = fs.readFileSync(f, 'utf8'); } catch (e) { t = null; } TXT.set(f, t); } return TXT.get(f); };
const readJson = f => { const t = readTxt(f); return t === null ? null : JSON.parse(t); };

/* every class any paint emitted (for the css coverage check) */
const EMIT = new Set();
const harvest = html => { const re = /class="([^"]*)"/g; let m; while ((m = re.exec(html))) for (const c of m[1].split(/\s+/)) if (c) EMIT.add(c); };

/* ─────────────────────────── the VM ─────────────────────────── */
function boot(opts) {
  opts = opts || {};
  const feed = FEEDS[opts.src || 'fix'];
  const warnings = [], renders = [], fetched = [], pushed = [], coCalls = [];
  const mkEl = id => ({ id, scrollTop: 0, _l: {}, dataset: {}, style: {},
    addEventListener(t, f) { (this._l[t] = this._l[t] || []).push(f); }, removeEventListener(t, f) { this._l[t] = (this._l[t] || []).filter(x => x !== f); } });
  const wrap = mkEl('table-wrap'), winL = {};
  const store = opts.store || new Map();
  const ctx = {
    console: { warn: (...a) => warnings.push(a.join(' ')), log() {}, error: (...a) => warnings.push(a.join(' ')) },
    setTimeout: fn => { fn(); return 0; }, clearTimeout() {},
    fetch: url => {
      url = String(url); fetched.push(url);
      let key = null, file = null, m;
      if ((m = /etf\/p\/(\d\d)\.json$/.exec(url))) { key = 'p' + m[1]; file = path.join(feed.pdir, m[1] + '.json'); }
      else if ((m = /etf\/m\/([A-Z]{2})\.json$/.exec(url))) { key = 'm' + m[1]; file = path.join(feed.mdir, m[1] + '.json'); }
      else if (/etf\/holders\.json$/.test(url)) { key = 'holders'; file = feed.holders; }
      else if (/\/etf\.json$/.test(url)) { key = 'main'; file = feed.main; }
      if (!key) return Promise.resolve({ ok: false, status: 404, json: () => Promise.reject(new Error('404')) });
      if (opts.reject && opts.reject.includes(key)) return Promise.reject(new Error('offline'));
      const t = opts.missing && opts.missing.includes(key) ? null : key === 'main' && opts.mainObj ? JSON.stringify(opts.mainObj) : readTxt(file);
      const ok = t !== null;
      return Promise.resolve({ ok, status: ok ? 200 : 404,
        json: () => (opts.badJson && opts.badJson.includes(key)) ? Promise.reject(new SyntaxError('Unexpected token < in JSON')) : Promise.resolve(JSON.parse(t)) });
    },
    document: { getElementById: id => id === 'table-wrap' ? (opts.noWrap ? null : wrap) : null, querySelectorAll: () => [], addEventListener() {}, activeElement: null },
    location: { hash: opts.hash || '' },
    history: { replaceState: (a, b, h) => { ctx.location.hash = h; }, pushState: (a, b, h) => { pushed.push(h); ctx.location.hash = h; } },
    performance: { getEntriesByType: () => [] }, URL, TextEncoder,
    localStorage: { getItem: k => (store.has(k) ? store.get(k) : null), setItem: (k, v) => { store.set(k, String(v)); }, removeItem: k => { store.delete(k); } },
    __G: { TABS: Object.assign({}, opts.tabs || { home: { home: true }, ipo: { virtual: true } }), state: { tab: 'home' } },
    render() {
      renders.push(ctx.__G.state.tab);
      if (renders.length > 5000) throw new Error('render loop');
      const t = ctx.__G.TABS[ctx.__G.state.tab];
      if (t && t.custom && t.build) { ctx.__html = t.custom(t.build()); harvest(ctx.__html); }
    },
    switchTab(t) { if (!ctx.__G.TABS[t]) return; ctx.__G.state.tab = t; ctx.location.hash = '#' + t; ctx.render(); },
    esc, tipShort: s => String(s).split('. ')[0],
    cvIndex: () => new Set(['NVDA', 'AAPL', 'MSFT', 'BRK-B', 'XOM']), cvGo: s => { coCalls.push(s); },
    ETF_BOOT_HASH: opts.bootHash || '',
  };
  if (opts.hashes) ctx.__DATA_HASHES = { files: opts.hashes };
  ctx.window = ctx;
  ctx.addEventListener = (t, f) => { (winL[t] = winL[t] || []).push(f); };
  ctx.removeEventListener = (t, f) => { winL[t] = (winL[t] || []).filter(x => x !== f); };
  vm.createContext(ctx);
  if (!opts.noGlobals) {
    vm.runInContext("const TABS = __G.TABS; const state = __G.state; const DATA_DIR = './data/'; const SHORT_KEY = 'sp500-shortlist';\n" +
      `let SHORTLIST = new Set(${JSON.stringify(opts.short || [])});\n` +
      'function shortSave() { try { localStorage.setItem(SHORT_KEY, JSON.stringify([...SHORTLIST])); } catch (e) { /* ignore */ } }\n' +
      'function shortToggle(sym) { if (SHORTLIST.has(sym)) SHORTLIST.delete(sym); else SHORTLIST.add(sym); shortSave(); return SHORTLIST.has(sym); }', ctx, { filename: 'app-globals.js' });
  }
  vm.runInContext(BF, ctx, { filename: 'briefing.js' });
  const before = new Set(Object.keys(ctx));
  vm.runInContext(SRC, ctx, { filename: path.basename(JS_PATH) });
  const added = Object.keys(ctx).filter(k => !before.has(k));
  const api = ctx.__etf || {};
  const B = {
    src: opts.src || 'fix', ctx, warnings, renders, fetched, pushed, coCalls, wrap, winL, added, api, S: api.S, store, T: ctx.__G.TABS.etf,
    get html() { return ctx.__html || ''; },
    paint() { ctx.render(); return ctx.__html || ''; },
    short() { return vm.runInContext('[...SHORTLIST]', ctx); },
    /* a click through the ONE delegated listener, on the element the markup carries (found by a substring of its tag) */
    press(needle, o) {
      o = o || {};
      const tg = findTag(o.html || B.html, needle);
      if (!tg) { check(false, `press: no element with ${needle} on the page`); return false; }
      const ds = datasetOf(tg.attrs);
      const inMenu = o.inMenu !== undefined ? o.inMenu : (ds.etfMact !== undefined || ds.etfMpick !== undefined || ds.etfMpre !== undefined);
      const el = { dataset: ds, tagName: tg.tag, type: tg.attrs.type || '', id: tg.attrs.id || '',
        closest(sel) { return sel === 'a' ? (tg.tag === 'A' ? el : null) : sel === '.etf-cmenu' ? (inMenu ? el : null) : el; } };
      let prevented = false;
      (wrap._l.click || []).forEach(f => f({ target: el, preventDefault() { prevented = true; } }));
      return prevented;
    },
    /* a click on empty page (closes a menu) */
    clickAway() { const el = { dataset: {}, tagName: 'DIV', closest: () => null }; (wrap._l.click || []).forEach(f => f({ target: el, preventDefault() {} })); },
    field(type, id, value, key) {
      const ev = { target: { id, value, tagName: 'INPUT', type: 'text', dataset: {}, closest: () => null }, key, preventDefault() {} };
      (wrap._l[type] || []).forEach(f => f(ev));
      return ev;
    },
    winKey(key) { const ev = { key, target: {}, preventDefault() {} }; (winL.keydown || []).forEach(f => f(ev)); },
    hashchange(h) { (winL.hashchange || []).forEach(f => f({ newURL: 'https://markets.example/' + h })); },
    rows(id) { const T = api.TOUT && api.TOUT[id]; return T ? T.rows.map(r => (r && r.$ ? r.$.s : r)) : null; },
  };
  return B;
}
const settle = async () => { for (let i = 0; i < 10; i++) await new Promise(r => setImmediate(r)); };
async function ready(opts) {
  const b = boot(opts);
  if (b.T && b.ctx.__G.state.tab !== 'etf') b.ctx.switchTab('etf');
  await settle();
  b.paint();
  await settle();
  b.paint();
  return b;
}
async function go(b, hash) { b.hashchange(hash); await settle(); b.paint(); await settle(); return b.paint(); }

/* ─────────────────────────── helpers ─────────────────────────── */
const fails = [];
let checks = 0;
const check = (ok, msg) => { checks++; if (!ok) fails.push(msg); return !!ok; };
const dec = s => s.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, '&');
const text = html => dec(html.replace(/<svg[\s\S]*?<\/svg>/g, ' ').replace(/<[^>]+>/g, ' ')).replace(/\s+/g, ' ');
const tips = html => { const out = []; const re = / data-tip="([^"]*)"/g; let m; while ((m = re.exec(html))) out.push(dec(m[1])); return out; };
const svgText = html => { const out = []; const re = /<(?:text|title)\b[^>]*>([^<]*)</g; let m; while ((m = re.exec(html))) out.push(dec(m[1])); return out.join(' | '); };
function leaks(html, label) {
  const t = text(html) + ' ' + tips(html).join(' | ') + ' ' + svgText(html);
  for (const bad of ['undefined', 'NaN', '[object Object]', 'Infinity']) check(!t.includes(bad), `${label}: "${bad}" leaks into the page`);
  check(!/\bnull\b/.test(t), `${label}: "null" leaks into the page`);
  check(!/&amp;(amp|lt|gt|quot|#39);/.test(html), `${label}: something is escaped twice`);
  check(!/<img\b|onerror=/i.test(html.replace(/&lt;img[^&]*&gt;/g, '')), `${label}: raw markup from a data string`);
  check(!/could not be drawn/.test(html), `${label}: a page or the tab failed to draw`);
}
function parseAttrs(s) { const out = {}; const re = /([a-zA-Z_:][-\w:.]*)(?:="([^"]*)")?/g; let m; while ((m = re.exec(s))) out[m[1]] = m[2] === undefined ? '' : dec(m[2]); return out; }
function findTag(html, needle) {
  const re = /<([a-zA-Z][a-zA-Z0-9]*)\b([^<>]*)>/g; let m;
  while ((m = re.exec(html))) if (m[0].includes(needle)) return { tag: m[1].toUpperCase(), attrs: parseAttrs(m[2]) };
  return null;
}
const datasetOf = attrs => { const d = {}; for (const [k, v] of Object.entries(attrs)) if (k.startsWith('data-')) d[k.slice(5).replace(/-([a-z])/g, (x, c) => c.toUpperCase())] = v; return d; };
const tblock = (html, id) => { const i = html.indexOf(`id="etf-tb-${id}"`); if (i < 0) return ''; const j = html.indexOf('id="etf-tb-', i + 10), k = html.indexOf('</section>', i); return html.slice(i, Math.min(j < 0 ? html.length : j, k < 0 ? html.length : k)); };
const rowIds = (html, id) => { const out = []; const re = /<tr class="[^"]*" data-etf-row="([^"]*)"/g; let m; const b = tblock(html, id); while ((m = re.exec(b))) out.push(dec(m[1])); return out; };
const tcount = (html, id) => { const m = /<span class="etf-tn"[^>]*><b>([\d,]+)<\/b>/.exec(tblock(html, id)); return m ? Number(m[1].replace(/,/g, '')) : null; };
const count = (html, needle) => html.split(needle).length - 1;
const median = a => { const v = a.slice().sort((x, y) => x - y); return v.length ? v[Math.floor(v.length / 2)] : null; };
const ms = fn => { const t = process.hrtime.bigint(); fn(); return Number(process.hrtime.bigint() - t) / 1e6; };
const fmtDY = s => { const m = /^(\d{4})-(\d\d)-(\d\d)/.exec(s); return m ? `${+m[3]} ${['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'][+m[2] - 1]} ${m[1]}` : ''; };
const PAGES = ['summary', 'screener', 'themes', 'leveraged', 'holders', 'compare', 'tracked'];
const LIST_PAGES = ['summary', 'screener', 'themes', 'leveraged', 'holders'];

/* the raw file read independently of etf.js: dict-decoded cells, first row per symbol */
function rawOf(J) {
  const ci = {}; J.cols.forEach((c, i) => { ci[c] = i; });
  const dict = J.dict || {};
  const V = (r, k) => { const i = ci[k]; if (i === undefined) return null; const v = r[i]; if (v === null || v === undefined) return null; if (dict[k] && typeof v === 'number') { const s = dict[k][v]; return s === undefined ? null : s; } return v; };
  const N = (r, k) => { const v = V(r, k); return typeof v === 'number' && isFinite(v) ? v : typeof v === 'string' && v.trim() !== '' && isFinite(+v) ? +v : null; };
  const T = (r, k) => { const v = V(r, k); return typeof v === 'string' ? v.trim() : typeof v === 'number' && isFinite(v) ? String(v) : ''; };
  const rows = [], seen = new Set();
  for (const r of J.rows) { const s = T(r, 's').toUpperCase(); if (!s || seen.has(s)) continue; seen.add(s); rows.push(r); }
  const sym = r => T(r, 's').toUpperCase();
  const grp = r => T(r, 'th') || T(r, 'seg') || T(r, 'ac');
  /* Main scope (decision 6): own AUM ≥ $100M; no AUM, or a cross-listing (xl), on ≥ $1M traded a day */
  const main = r => { const a = N(r, 'aum'), dv = N(r, 'dv30'), xl = T(r, 'xl'); return (!xl && a !== null) ? a >= 1e8 : dv !== null && dv >= 1e6; };
  return { ci, V, N, T, rows, sym, grp, main, by: new Map(rows.map(r => [sym(r), r])) };
}
const chromeLines = (html, pg, label) => {
  check(count(html, 'class="etf-ctl"') === (LIST_PAGES.includes(pg) ? 1 : 0), `${label}: filter line 1 on list pages only`);
  check(count(html, 'class="etf-l2"') === (pg === 'screener' ? 1 : 0), `${label}: filter line 2 on the Screener only`);
};
const HONEST = /fair value|price target|\bupside\b|consensus|analyst rating|\bbuy rating\b/i;

async function main() {
  /* ─── install: all or nothing ─── */
  {
    const a = boot({ noGlobals: true });
    check(!a.ctx.__etf && a.warnings.some(w => /app\.js globals missing/.test(w)), 'install: without app.js globals nothing is installed, and it says why');
    const b = boot({ noWrap: true });
    check(!b.T && !b.ctx.__etf, 'install: without #table-wrap nothing is installed');
    const taken = { virtual: true, mine: 1 };
    const c = boot({ tabs: { home: {}, etf: taken } });
    check(c.ctx.__G.TABS.etf === taken && !c.ctx.__etf, 'install: a TABS.etf already there is left untouched');
    const d = boot({});
    check(!!d.T && d.T.virtual === true && typeof d.T.custom === 'function' && typeof d.T.build === 'function', 'install: TABS.etf is a virtual custom tab');
    check(d.added.length === 1 && d.added[0] === '__etf', 'install: the only new global is window.__etf — ' + d.added.join(', '));
    check(['click', 'keydown', 'input'].every(t => (d.wrap._l[t] || []).length === 1) && (d.winL.hashchange || []).length === 1 && (d.winL.keydown || []).length === 1, 'install: one delegated listener each');
    vm.runInContext(SRC, d.ctx, { filename: 'etf.js#2' });
    check(d.ctx.__G.TABS.etf === d.T && (d.wrap._l.click || []).length === 1, 'install: a second load is a no-op');
  }

  /* ─── the feed: loading, missing, malformed ─── */
  {
    const a = boot({});
    a.ctx.switchTab('etf');
    check(/Loading ETFs/.test(a.html), 'feed: a loading placeholder first');
    await settle();
    check(/class="etf-tab etf-p-summary"/.test(a.html), 'feed: Summary paints once the file lands');
    const m = boot({ missing: ['main'] }); m.ctx.switchTab('etf'); await settle();
    check(/ETF data not built yet/.test(m.html) && /is missing/.test(m.html), 'feed: a missing etf.json paints one placeholder');
    const x = boot({ badJson: ['main'] }); x.ctx.switchTab('etf'); await settle();
    check(/is not readable/.test(x.html), 'feed: a malformed etf.json paints one placeholder');
    const y = boot({ mainObj: { cols: ['n'], rows: [[1]] } }); y.ctx.switchTab('etf'); await settle();
    check(/is not readable/.test(y.html) && /shape/.test(y.html), 'feed: a file without an "s" column paints one placeholder');
    const z = boot({ reject: ['main'] }); z.ctx.switchTab('etf'); await settle();
    check(/ETF data not built yet/.test(z.html), 'feed: an offline fetch paints one placeholder');
    /* a feed whose every value is null still paints every page */
    const J = readJson(FEEDS.fix.main);
    const nul = Object.assign({}, J, { rows: J.rows.map(r => r.map((v, i) => (J.cols[i] === 's' ? v : null))) });
    const n = await ready({ mainObj: nul });
    for (const pg of PAGES) { n.press(`data-etf-set="p:${pg}"`); await settle(); leaks(n.paint(), 'nulls/' + pg); }
    check(!n.warnings.length, 'nulls: no warning — ' + n.warnings.slice(0, 2).join(' | '));
  }

  /* ─── every page + the drawer, on the fixtures and on the real build ─── */
  const feeds = ['fix'].concat(HAVE_LIVE ? ['live'] : []);
  for (const src of feeds) {
    const b = await ready({ src });
    for (const pg of PAGES) {
      b.press(`data-etf-set="p:${pg}"`);
      await settle();
      const html = b.paint();
      const lab = `${src}/${pg}`;
      check(html.includes(`class="etf-tab etf-p-${pg}"`), `${lab}: the page paints`);
      check(html.includes(`class="etf-page active" role="tab" aria-selected="true" data-etf-set="p:${pg}"`), `${lab}: its page button is on`);
      leaks(html, lab);
      chromeLines(html, pg, lab);
      check(!HONEST.test(text(html)), `${lab}: no fair value / target / rating / consensus`);
    }
    /* the drawer: opens from ⓘ, a glossary of every column, Escape closes it */
    b.press('data-etf-set="p:summary"'); await settle();
    b.press('data-etf-drawer="open"');
    let html = b.paint();
    check(html.includes('class="etf-drawer"') && html.includes('ETFs in five minutes'), `${src}/drawer: ⓘ opens the guide`);
    check(count(html, '<dt>') >= 40, `${src}/drawer: the glossary lists every column (${count(html, '<dt>')})`);
    leaks(html, src + '/drawer');
    b.winKey('Escape');
    check(!b.paint().includes('class="etf-drawer"'), `${src}/drawer: Escape closes it`);
    const g = await ready({ src, bootHash: '#etf/guide' });
    check(g.html.includes('class="etf-drawer"') && g.S.page === 'summary', `${src}/drawer: #etf/guide opens Summary with the guide`);
    check(!b.warnings.length, `${src}: no warning while painting — ` + b.warnings.slice(0, 3).join(' | '));
  }

  /* ─── the address: every page round-trips ─── */
  {
    const src = HAVE_LIVE ? 'live' : 'fix';
    const b = await ready({ src });
    const steps = [
      ['summary', async () => { b.press('data-etf-set="ac:equity"'); b.press('data-etf-set="hm:r1y"'); check(/[?&]ac=equity/.test(b.ctx.location.hash) && /[?&]hm=r1y/.test(b.ctx.location.hash), 'address: Summary carries ac and hm'); }],
      ['screener', async () => { b.press('data-etf-set="cg:risk"'); b.press('data-etf-set="bs:p"'); b.press('data-etf-set="sc:all"'); }],
      ['themes', async () => { b.press('data-etf-set="ac:bonds"'); }],
      ['leveraged', async () => { b.press('data-etf-set="sc:all"'); }],
      ['holders', async () => { b.field('keydown', 'etf-hq', 'NVDA', 'Enter'); }],
      ['compare', async () => { await go(b, '#etf/compare?s=SPY,QQQ,TQQQ'); b.press('data-etf-set="cr:5y"'); }],
      ['tracked', async () => {}],
      ['fund', async () => { await go(b, '#etf/f/QQQ'); b.press('data-etf-set="cr:max"'); }],
    ];
    for (const [pg, act] of steps) {
      if (pg !== 'fund' && pg !== 'compare') { b.press(`data-etf-set="p:${pg}"`); await settle(); }
      await act(); await settle(); b.paint();
      const h = b.ctx.location.hash;
      check(b.S.page === pg, `address/${pg}: on the page (${b.S.page})`);
      check(b.api.wantHash() === h, `address/${pg}: the address is the view (${h} vs ${b.api.wantHash()})`);
      const p = b.api.parseHash(h);
      check(!!p && p.page === pg, `address/${pg}: ${h} parses back to the page`);
      const c = await ready({ src, bootHash: h });
      check(c.ctx.location.hash === h && c.api.wantHash() === h, `address/${pg}: a fresh boot from ${h} restores the view (${c.api.wantHash()})`);
      leaks(c.html, `address/${pg}`);
    }
    /* hashchange (back / forward, in-page links) moves the page */
    await go(b, '#etf/leveraged');
    check(b.S.page === 'leveraged', 'address: hashchange to #etf/leveraged');
    await go(b, '#etf/f/SPY');
    check(b.S.page === 'fund' && b.S.fund === 'SPY', 'address: hashchange to a fund page');
    await go(b, '#etf/f/' + encodeURIComponent('<b>'));
    check(b.S.page !== 'fund' || b.S.fund !== '<B>', 'address: a hostile fund link is refused');
    check(!b.warnings.length, 'address: no warning — ' + b.warnings.slice(0, 3).join(' | '));
  }

  /* ─── Screener: tick-box + typed range + sort through the column menu, against an oracle ─── */
  for (const src of feeds) {
    const J = readJson(FEEDS[src].main), R = rawOf(J);
    const b = await ready({ src, bootHash: '#etf/screener' });
    const main = R.rows.filter(R.main);
    check(b.rows('scr').length === main.length && tcount(b.html, 'scr') === main.length, `${src}/screener: Main scope keeps AUM ≥ $100M, or ≥ $1M a day without AUM (${b.rows('scr').length} vs ${main.length})`);
    /* the most common theme in view, ticked */
    const cnt = new Map();
    for (const r of main) cnt.set(R.grp(r) || '(no value)', (cnt.get(R.grp(r) || '(no value)') || 0) + 1);
    const G = [...cnt.entries()].sort((a, c) => c[1] - a[1])[0][0];
    b.press('data-etf-menu="grp" data-etf-t="scr"');
    check(b.html.includes('id="etf-cmenu"') && b.html.includes('data-col="grp"'), `${src}/screener: the column name opens its menu`);
    b.press(`data-etf-mpick="${esc(G)}" data-etf-t="scr"`);
    b.press('data-etf-mact="close"');
    check(!b.html.includes('id="etf-cmenu"'), `${src}/screener: ✕ closes the menu`);
    /* a typed range: 1Y ≥ +5% */
    b.press('data-etf-menu="r1y" data-etf-t="scr"');
    b.field('input', 'etf-cm-lo', '5');
    b.field('keydown', 'etf-cm-lo', '5', 'Enter');
    /* a sort: 3M high → low */
    b.press('data-etf-menu="r3m" data-etf-t="scr"');
    b.press('data-etf-mact="desc" data-etf-t="scr"');
    const html = b.paint();
    const pos = new Map(main.map((r, i) => [r, i]));
    const kept = main.filter(r => (R.grp(r) || '(no value)') === G && R.N(r, 'r1y') !== null && R.N(r, 'r1y') >= 0.05 - 1e-12);
    const oracle = kept.slice().sort((a, c) => {
      const va = R.N(a, 'r3m'), vc = R.N(c, 'r3m');
      if (va === null || vc === null) { if (va !== vc) return va === null ? 1 : -1; } else if (va !== vc) return vc - va;
      return ((R.N(c, 'aum') || 0) - (R.N(a, 'aum') || 0)) || (pos.get(a) - pos.get(c));
    }).map(R.sym);
    const got = b.rows('scr');
    check(got.length === oracle.length && got.every((s, i) => s === oracle[i]), `${src}/screener: tick + range + sort keep exactly the oracle's rows in its order (${got.length} vs ${oracle.length}; first ${got.slice(0, 3)} vs ${oracle.slice(0, 3)})`);
    check(tcount(html, 'scr') === oracle.length, `${src}/screener: the count says so`);
    check(JSON.stringify(rowIds(html, 'scr')) === JSON.stringify(oracle.slice(0, SHOW0)), `${src}/screener: the first ${SHOW0} rows on screen are the oracle's`);
    check(count(tblock(html, 'scr'), 'class="etf-pill"') === 2 && tblock(html, 'scr').includes('etf-pill etf-pill-x'), `${src}/screener: two pills and Clear all`);
    check(html.includes('class="num sorted" data-col="r3m" aria-sort="descending"'), `${src}/screener: the sorted header says so`);
    const h = b.ctx.location.hash;
    check(h.includes('scr.grp=%3D' + encodeURIComponent(G).replace(/%3A/gi, ':').replace(/%2C/gi, ',')) && /scr\.r1y=0\.05\.\.(&|$)/.test(h) && /scr\.s=-r3m(&|$)/.test(h), `${src}/screener: the address carries the filters and the sort (${h})`);
    /* the link reproduces the view */
    const c = await ready({ src, bootHash: h });
    check(JSON.stringify(c.rows('scr')) === JSON.stringify(got), `${src}/screener: the link reproduces exactly these rows`);
    /* another column group keeps the filters */
    b.press('data-etf-set="cg:cost"');
    check(JSON.stringify(b.rows('scr')) === JSON.stringify(got) && b.html.includes('data-col="er"'), `${src}/screener: switching to Cost keeps the filters`);
    /* CSV: every kept row, the columns on screen */
    const csv = b.api.csvOf('scr');
    check(csv.split('\r\n').filter(Boolean).length === got.length + 1 && /^Ticker,Name,Theme,AUM \(\$\),Expense \(%\)/.test(csv), `${src}/screener: CSV = header + every kept row`);
    /* a bad number keeps the menu open with a message; Escape closes it */
    b.press('data-etf-menu="aum" data-etf-t="scr"');
    b.field('input', 'etf-cm-lo', 'lots');
    b.field('keydown', 'etf-cm-lo', 'lots', 'Enter');
    check(b.html.includes('class="etf-cm-err"') && b.html.includes('id="etf-cmenu"'), `${src}/screener: an unreadable number says why and keeps the menu open`);
    b.winKey('Escape');
    check(!b.html.includes('id="etf-cmenu"'), `${src}/screener: Escape closes the menu`);
    /* a preset, then pills remove one filter at a time */
    b.press('data-etf-menu="aum" data-etf-t="scr"');
    b.press('data-etf-mpre="1" data-etf-t="scr"');
    check(b.rows('scr').every(s => R.N(R.by.get(s), 'aum') >= 1e9), `${src}/screener: the "≥ $1B" preset filters AUM`);
    b.press('data-etf-unf="aum" data-etf-t="scr"');
    b.press('data-etf-unf="r1y" data-etf-t="scr"');
    check(b.rows('scr').length === main.filter(r => (R.grp(r) || '(no value)') === G).length, `${src}/screener: a pill removes its filter`);
    b.press('data-etf-unf="grp" data-etf-t="scr"');
    check(b.rows('scr').length === main.length && !tblock(b.html, 'scr').includes('class="etf-pill"'), `${src}/screener: the last pill clears the table`);
    /* Show more / Show all */
    if (main.length > SHOW0) {
      b.press('data-etf-more="scr"');
      check(rowIds(b.html, 'scr').length === Math.min(2 * SHOW0, main.length), `${src}/screener: Show more adds ${SHOW0} rows`);
      b.press('data-etf-all="scr"');
      check(rowIds(b.html, 'scr').length === main.length, `${src}/screener: Show all paints every row`);
      b.press('data-etf-less="scr"');
    }
    /* the global switches narrow the pool */
    b.press('data-etf-set="ac:bonds"');
    const bonds = new Set(main.filter(r => R.T(r, 'ac') === 'Bonds').map(R.sym));
    check(b.rows('scr').length === bonds.size && b.rows('scr').every(s => bonds.has(s)), `${src}/screener: asset class Bonds keeps the bond funds (${b.rows('scr').length} vs ${bonds.size})`);
    b.press('data-etf-set="ac:all"');
    b.press('data-etf-set="lv:lev"');
    check(b.rows('scr').length > 0 && b.rows('scr').every(s => { const l = R.V(R.by.get(s), 'lev'); return l !== 1 && l !== null; }), `${src}/screener: Leveraged & inverse keeps only factor ≠ 1`);
    b.press('data-etf-set="lv:all"');
    /* search finds a fund by a holding in its top 10 */
    b.field('keydown', 'etf-q', 'nvda', 'Enter');
    await settle(); b.paint();
    const Hd = readJson(FEEDS[src].holders);
    const holdsN = new Set((Hd.h['NASDAQ:NVDA'] || []).map(e => String(e[0]).toUpperCase()));
    const hit = b.rows('scr').filter(s => holdsN.has(s) && !/nvda/i.test(R.T(R.by.get(s), 'n') + ' ' + s));
    check(hit.length > 0, `${src}/screener: "nvda" finds funds holding Nvidia whose name does not say so (${hit.length})`);
    check(!b.warnings.length, `${src}/screener: no warning — ` + b.warnings.slice(0, 3).join(' | '));
  }

  /* ─── ✓ shortlist (app.js SHORTLIST) and Tracked (localStorage "etf-tracked") ─── */
  for (const src of feeds) {
    const store = new Map();
    const b = await ready({ src, bootHash: '#etf/screener', store });
    b.press('data-etf-row="SPY"');
    check(b.short().includes('SPY') && b.html.includes('class="etf-mk" data-etf-row="SPY"'), `${src}/shortlist: a row click marks it ✓ in the shared SHORTLIST`);
    check(JSON.parse(store.get('sp500-shortlist') || '[]').includes('SPY'), `${src}/shortlist: saved through app.js shortSave`);
    check(b.html.includes('✓ Shortlist (1)'), `${src}/shortlist: the chip counts it`);
    b.press('data-etf-set="sl:tog"');
    check(JSON.stringify(b.rows('scr')) === '["SPY"]' && /[?&]sl=1/.test(b.ctx.location.hash), `${src}/shortlist: ✓ Shortlist shows only the marked funds`);
    b.press('data-etf-row="SPY"');
    check(!b.short().includes('SPY') && b.rows('scr').length === 0, `${src}/shortlist: a second click unmarks it`);
    b.press('data-etf-set="sl:tog"');
    b.press('data-etf-row="SPY"'); b.press('data-etf-row="QQQ"');
    b.press('data-etf-csel="short"');
    check(b.S.page === 'compare' && b.S.sel.join(',') === 'SPY,QQQ', `${src}/shortlist: Compare selected opens Compare with them (${b.S.sel})`);
    /* Tracked: add from the fund page, see it, keep it across a reload, remove it */
    await go(b, '#etf/f/SPY');
    b.press('data-etf-track="+SPY"');
    const L = JSON.parse(store.get('etf-tracked') || '[]');
    const e = L.find(x => x.s === 'SPY');
    check(!!e && e.d === readJson(FEEDS[src].main).as_of.slice(0, 10) && isFinite(e.px) && isFinite(e.spx), `${src}/tracked: + Track stores the data date and the prices (${JSON.stringify(e)})`);
    check(b.html.includes('● Tracked'), `${src}/tracked: the fund page says it is tracked`);
    b.press('data-etf-set="p:tracked"');
    let html = b.paint();
    check(JSON.stringify(rowIds(html, 'trk')) === '["SPY"]', `${src}/tracked: the Tracked page lists it`);
    leaks(html, src + '/tracked');
    const c = await ready({ src, bootHash: '#etf/tracked', store });
    check(JSON.stringify(rowIds(c.html, 'trk')) === '["SPY"]', `${src}/tracked: the list survives a reload`);
    b.press('data-etf-track="-SPY"');
    html = b.paint();
    check(JSON.parse(store.get('etf-tracked')).length === 0 && /Nothing tracked yet/.test(html), `${src}/tracked: ✕ removes it`);
    /* track the shortlist in one click */
    b.press('data-etf-track="*short"');
    check(JSON.parse(store.get('etf-tracked')).map(x => x.s).sort().join(',') === 'QQQ,SPY', `${src}/tracked: + Track ✓ shortlisted tracks them all`);
    check(!b.warnings.length, `${src}/lists: no warning — ` + b.warnings.slice(0, 3).join(' | '));
  }

  /* ─── Compare three, fund pages, Holders, missing files ─── */
  for (const src of feeds) {
    const J = readJson(FEEDS[src].main), R = rawOf(J);
    const b = await ready({ src });
    /* Compare */
    let html = await go(b, '#etf/compare?s=SPY,QQQ,TQQQ');
    check(count(html, 'class="etf-cmf ') === 3, `${src}/compare: three fund columns`);
    check(html.includes('class="etf-dt etf-ovl"') && html.includes('id="etf-cmps"') && html.includes('id="etf-cmpc"'), `${src}/compare: overlap, sectors and the chart`);
    check(count(html, 'class="etf-ln etf-s') === 3, `${src}/compare: three lines on the chart (${count(html, 'class="etf-ln etf-s')})`);
    check(/returned the most/.test(text(html)), `${src}/compare: the verdict ranks them`);
    leaks(html, src + '/compare');
    b.press('data-etf-csel="-TQQQ"');
    check(b.S.sel.join(',') === 'SPY,QQQ' && count(b.paint(), 'class="etf-cmf ') === 2, `${src}/compare: ✕ removes a fund`);
    b.field('keydown', 'etf-cq', 'tqqq agg', 'Enter');
    check(b.S.sel.join(',') === 'SPY,QQQ,TQQQ,AGG', `${src}/compare: typed tickers add funds (${b.S.sel})`);
    html = b.paint(); await settle(); html = b.paint();
    check(count(html, 'class="etf-ln etf-s') >= 3 && !/could not be drawn/.test(html), `${src}/compare: four funds paint`);
    /* fund pages */
    const pick = [['SPY', 'plain'], ['TQQQ', 'lev']];
    if (src === 'live') {
      pick.push(['SMCX', 'dq']);
      const young = R.rows.filter(r => typeof R.V(r, 'ln') === 'string').sort((a, c) => (R.V(c, 'ln') > R.V(a, 'ln') ? 1 : -1));
      const yf = young.find(r => { const p = readJson(path.join(FEEDS.live.pdir, String(R.N(r, 'pb')).padStart(2, '0') + '.json')); return p && p[R.sym(r)]; });
      if (yf) pick.push([R.sym(yf), 'young']);
      const etn = R.rows.filter(r => R.T(r, 'kind') === 'ETN').sort((a, c) => (R.V(a, 'lev') === 1 ? 0 : 1) - (R.V(c, 'lev') === 1 ? 0 : 1) || (R.N(c, 'aum') || 0) - (R.N(a, 'aum') || 0))[0];
      if (etn) pick.push([R.sym(etn), 'etn']);
    } else pick.push(['TINY', 'dq'], ['NEWF', 'young'], ['ETNX', 'etn'], ['MISS', 'missing']);
    for (const [s, kind] of pick) {
      html = await go(b, '#etf/f/' + s);
      const lab = `${src}/fund ${s} (${kind})`;
      check(b.S.page === 'fund' && html.includes(`<span class="etf-fsym">${esc(s)}</span>`), `${lab}: the fund page paints`);
      for (const id of ['etf-facts', 'etf-perf', 'etf-chart', 'etf-top', 'etf-expo', 'etf-flow', 'etf-risk']) check(html.includes(`id="${id}"`), `${lab}: section ${id}`);
      leaks(html, lab);
      if (kind === 'lev') check(html.includes('id="etf-levb"') && /what it really delivered/.test(html), `${lab}: the decay table`);
      if (kind === 'plain') check(html.includes('class="etf-dt etf-top"') && count(html, 'class="etf-ln etf-s0"') === 1, `${lab}: top 10 and the chart`);
      if (kind === 'dq') {
        check(html.includes('etf-b etf-b-dq') && html.includes('class="etf-dq"'), `${lab}: the data-check badge and line`);
        b.press('data-etf-set="fold:dq"');
        const dq = (readJson(path.join(FEEDS[src].pdir, String(R.N(R.by.get(s), 'pb')).padStart(2, '0') + '.json')) || {})[s];
        const d0 = dq && dq.dq && dq.dq[0] && dq.dq[0][0];
        check(!!d0 && text(b.paint()).includes(fmtDY(d0)), `${lab}: + data check lists the dates (${d0})`);
        b.press('data-etf-set="fold:dq"');
      }
      if (kind === 'young') check(tips(html).some(t => /too young — launched/.test(t)), `${lab}: blank windows say "too young"`);
      if (kind === 'etn') check(html.includes('etf-b etf-b-etn'), `${lab}: the ETN badge`);
      if (kind === 'missing') check(/profile \(with its history\) is not built yet/.test(text(html)) && /profile is not built yet/.test(text(html)), `${lab}: a missing shard paints one line per section`);
      if (src === 'fix' && s === 'ETNX') check(html.includes('Fake &amp; Co &lt;img src=x onerror=alert(1)&gt; &quot;q&quot;'), `${lab}: a hostile name is escaped once`);
    }
    /* Holders: NVDA */
    html = await go(b, '#etf/holders?s=NVDA');
    const Hd = readJson(FEEDS[src].holders);
    const mainS = new Set(R.rows.filter(R.main).map(R.sym));
    const keyN = Object.keys(Hd.h).filter(k => k.split(':').pop().toUpperCase() === 'NVDA').sort((a, c) => Hd.h[c].length - Hd.h[a].length)[0];
    const exp = new Set(Hd.h[keyN].map(e => String(e[0]).toUpperCase()).filter(s => mainS.has(s)));
    const got = b.rows('hld');
    check(!!got && got.length === exp.size && got.every(s => exp.has(s)), `${src}/holders: NVDA's holders in view = the oracle (${got && got.length} vs ${exp.size})`);
    check(html.includes('class="etf-hhead"') && html.includes('data-etf-co="NVDA"'), `${src}/holders: the stock head, with the Company view link`);
    const wN = new Map(Hd.h[keyN].map(e => [String(e[0]).toUpperCase(), e[1] > 1.0001 ? e[1] / 100 : e[1]]));
    const imp = s => wN.get(s) * (R.N(R.by.get(s), 'aum') || 0);
    check(got.length < 2 || imp(got[0]) >= imp(got[1]), `${src}/holders: sorted by implied $ held`);
    leaks(html, src + '/holders NVDA');
    b.press('data-etf-co="NVDA"');
    check(b.coCalls.join(',') === 'NVDA', `${src}/holders: the Company view opens (${b.coCalls})`);
    b.field('keydown', 'etf-hq', '', 'Enter');
    html = b.paint();
    check(html.includes('id="etf-tb-mh"') && b.rows('mh').length > 0, `${src}/holders: no stock → the most-held table`);
    check(!b.warnings.length, `${src}/funds: no warning — ` + b.warnings.slice(0, 3).join(' | '));
  }
  {
    const src = HAVE_LIVE ? 'live' : 'fix';
    const J = readJson(FEEDS[src].main), R = rawOf(J);
    const pbSpy = String(R.N(R.by.get('SPY'), 'pb')).padStart(2, '0');
    const a = await ready({ src, missing: ['p' + pbSpy], bootHash: '#etf/f/SPY' });
    check(/profile is not built yet/.test(text(a.html)) && !a.warnings.length, `${src}/missing shard: SPY's page paints one line per section`);
    leaks(a.html, src + '/missing shard');
    const h = await ready({ src, missing: ['holders'], bootHash: '#etf/holders?s=NVDA' });
    check(/holders\.json\) is not built yet/.test(text(h.html)) && !h.warnings.length, `${src}/missing holders: one line`);
    const hb = await ready({ src, missing: ['holders'], bootHash: '#etf/screener?q=nvda' });
    check(Array.isArray(hb.rows('scr')) && !hb.warnings.length, `${src}/missing holders: search still works`);
  }

  /* ─── drill-downs and the less-trodden paths ─── */
  for (const src of feeds) {
    const J = readJson(FEEDS[src].main), R = rawOf(J);
    const lab = src + '/paths';
    const b = await ready({ src });
    /* a heat-map cell opens the Screener on exactly that segment / theme's plain funds, sorted by its window */
    let html = b.paint();
    const hc = findTag(html, 'data-etf-go="h:0:r3m"');
    if (check(!!hc, `${lab}: the heat map has a first row`)) {
      const n0 = Number((/<th class="etf-hl"[^>]*><span class="etf-hlt">[^<]*<\/span> <small>([\d,]+)<\/small>/.exec(html) || [])[1].replace(/,/g, ''));
      b.press('data-etf-go="h:0:r3m"');
      const rows = b.rows('scr');
      check(b.S.page === 'screener' && rows.length === n0 && b.S.lv === 'plain', `${lab}: a heat cell opens its ${n0} plain funds in the Screener (${rows.length})`);
      const leaf = new Set(rows.map(s => R.T(R.by.get(s), 'ac') + '|' + R.T(R.by.get(s), 'seg') + '|' + R.T(R.by.get(s), 'th')));
      check(leaf.size === 1 && b.S.sort.scr && b.S.sort.scr.k === 'r3m', `${lab}: … all from one leaf, sorted by 3M`);
      b.press('data-etf-set="lv:all"');
    }
    /* a Themes row opens the Screener on that node's funds */
    b.press('data-etf-set="p:themes"');
    html = b.paint();
    const tr = /<tr class="etf-r-seg" data-etf-go="(n:\d+)" tabindex="0">([\s\S]*?)<\/tr>/.exec(html);
    if (check(!!tr, `${lab}: Themes lists segment rows`)) {
      const n = Number((/<td class="num[^"]*">(?:<i [^>]*><\/i>)?<span class="etf-v">([\d,]+)<\/span>/.exec(tr[2]) || [])[1].replace(/,/g, ''));
      b.press(`data-etf-go="${tr[1]}"`);
      check(b.S.page === 'screener' && b.rows('scr').length === n, `${lab}: a Themes row opens its ${n} funds (${b.rows('scr').length})`);
    }
    b.press('data-etf-unf="*" data-etf-t="scr"', { html: '<i data-etf-unf="*" data-etf-t="scr">' });
    /* "Contains" on a text column, and a typed date range on Launched */
    b.press('data-etf-set="cg:profile"');
    const main = R.rows.filter(R.main);
    const issN = new Map();
    for (const r of main) issN.set(R.T(r, 'iss'), (issN.get(R.T(r, 'iss')) || 0) + 1);
    const term = ([...issN.entries()].sort((a, c) => c[1] - a[1])[0][0].split(/\s+/)[0] || 'x').toLowerCase().slice(0, 6);
    b.press('data-etf-menu="iss" data-etf-t="scr"');
    b.field('input', 'etf-cm-find', term);
    b.field('keydown', 'etf-cm-find', term, 'Enter');
    const hasO = main.filter(r => R.T(r, 'iss').toLowerCase().includes(term)).map(R.sym);
    check(b.rows('scr').length === hasO.length && hasO.length > 0, `${lab}: Issuer contains "${term}" (${b.rows('scr').length} vs ${hasO.length})`);
    check(text(b.html).includes(`Issuer has “${term}”`), `${lab}: … and its pill says so`);
    b.press('data-etf-unf="iss" data-etf-t="scr"');
    b.press('data-etf-menu="ln" data-etf-t="scr"');
    b.field('input', 'etf-cm-lo', '2025');
    b.field('keydown', 'etf-cm-lo', '2025', 'Enter');
    const lnO = main.filter(r => { const v = R.V(r, 'ln'); return typeof v === 'string' && v.slice(0, 10) >= '2025-01-01'; }).map(R.sym);
    check(b.rows('scr').length === lnO.length && (lnO.length > 0 || src === 'fix'), `${lab}: Launched from 2025 (${b.rows('scr').length} vs ${lnO.length})`);
    b.press('data-etf-unf="ln" data-etf-t="scr"');
    /* a year tick on Launched (date bins): the busiest launch year in view */
    const yrN = new Map();
    for (const r of main) { const v = R.V(r, 'ln'); if (typeof v === 'string') yrN.set(v.slice(0, 4), (yrN.get(v.slice(0, 4)) || 0) + 1); }
    const [yr, yrC] = [...yrN.entries()].sort((a, c) => c[1] - a[1])[0];
    b.press('data-etf-menu="ln" data-etf-t="scr"');
    b.press(`data-etf-mpick="${yr}-01-01..${yr}-12-31" data-etf-t="scr"`);
    check(b.rows('scr').length === yrC, `${lab}: the ${yr} tick on Launched (${b.rows('scr').length} vs ${yrC})`);
    b.clickAway();
    check(!b.html.includes('id="etf-cmenu"'), `${lab}: a click elsewhere closes the menu`);
    b.press('data-etf-unf="ln" data-etf-t="scr"');
    /* New launches → "every launch in the Screener" (a relative-date link) */
    b.press('data-etf-set="p:summary"');
    const nl = /<a class="etf-olink" href="([^"]+)"/.exec(b.paint());
    if (check(!!nl, `${lab}: New launches links to the Screener`)) {
      await go(b, dec(nl[1]));
      const asOf = Date.parse(J.as_of.slice(0, 10) + 'T00:00:00Z'), cut = new Date(asOf - 90 * 864e5).toISOString().slice(0, 10);
      const o = R.rows.filter(r => { const v = R.V(r, 'ln'); return typeof v === 'string' && v.slice(0, 10) >= cut; }).length;
      check(b.S.page === 'screener' && b.rows('scr').length === o && b.S.sort.scr && b.S.sort.scr.k === 'ln', `${lab}: … the funds launched in the last 90 days, newest first (${b.rows('scr').length} vs ${o})`);
    }
    /* a link with unknown columns, sorts and values is read as far as it is valid */
    let h2 = await go(b, '#etf/screener?cg=bogus&ac=nope&scr.zz=1..2&scr.r1y=abc..&scr.s=-nope&scr.aum=..x');
    check(b.S.page === 'screener' && b.S.cg === 'perf' && b.S.ac === 'all' && Object.keys(b.S.f.scr || {}).length === 0 && !/could not be drawn/.test(h2), `${lab}: a garbled link falls back to defaults`);
    check(b.ctx.location.hash === '#etf/screener', `${lab}: … and the address drops what it could not read (${b.ctx.location.hash})`);
    leaks(h2, lab + ' garbled');
    /* a fund that is not in the file */
    h2 = await go(b, '#etf/f/ZZZZQ');
    check(/is not in the ETF file/.test(text(h2)) && /#etf\/screener\?sc=all&(amp;)?q=ZZZZQ"/.test(h2), `${lab}: an unknown fund says so and offers the Screener`);
    /* the fund page's Compare chip, then Open Compare */
    await go(b, '#etf/f/QQQ');
    b.press('data-etf-csel="+QQQ"');
    await go(b, '#etf/f/SPY');
    b.press('data-etf-csel="+SPY"');
    check(b.S.sel.join(',') === 'QQQ,SPY' && b.html.includes('href="#etf/compare?s=QQQ,SPY"'), `${lab}: ⇆ Compare adds funds and offers Open Compare (${b.S.sel})`);
    /* Compare without SPY draws SPY as the dashed orange reference */
    h2 = await go(b, '#etf/compare?s=QQQ,TQQQ');
    check(count(h2, 'class="etf-ln etf-ln-ref"') === 1 && h2.includes('etf-endl etf-endl-ref'), `${lab}: Compare without SPY draws SPY as the reference line`);
    leaks(h2, lab + ' compare ref');
    /* Holders: a name with several matches asks which one; a stock nobody holds says so */
    h2 = await go(b, '#etf/holders?s=micro');
    const Hd = readJson(FEEDS[src].holders), nm = Hd.names || {};
    const several = Object.keys(Hd.h).filter(k => String(nm[k] || '').toLowerCase().includes('micro')).length > 1;
    if (several) {
      check(h2.includes('class="etf-picks"') && /Which one\?/.test(text(h2)), `${lab}: "micro" asks which one`);
      const ch = /<button class="etf-chip" data-etf-set="(hs:[^"]+)"/.exec(h2);
      if (check(!!ch, `${lab}: … with a chip per stock`)) { b.press(`data-etf-set="${ch[1]}"`); check(b.html.includes('class="etf-hhead"'), `${lab}: a chip opens that stock`); }
    }
    h2 = await go(b, '#etf/holders?s=QQQQQZ');
    check(/No stock matching/.test(text(h2)), `${lab}: an unknown stock says so`);
    /* a most-held row opens that stock */
    h2 = await go(b, '#etf/holders');
    const mh = /<tr class="" data-etf-set="(hs:[^"]+)" tabindex="0">/.exec(h2);
    if (check(!!mh, `${lab}: the most-held rows open a stock`)) { b.press(`data-etf-set="${mh[1]}"`); check(b.S.page === 'holders' && b.html.includes('class="etf-hhead"'), `${lab}: … its holders`); }
    /* "+ How to read" folds open and shut */
    b.press('data-etf-set="p:summary"');
    b.press('data-etf-set="fold:etf-heat"');
    check(b.html.includes('class="etf-how"') && b.html.includes('aria-expanded="true"'), `${lab}: + How to read opens`);
    b.press('data-etf-set="fold:etf-heat"');
    check(!b.html.includes('class="etf-how"'), `${lab}: … and shuts`);
    /* Leveraged: grouped by the plain fund it multiplies */
    b.press('data-etf-set="p:leveraged"');
    h2 = b.paint();
    check(count(h2, '<tr class="etf-grp">') > 0 && b.rows('lev').length > 0 && b.rows('lev').every(s => R.V(R.by.get(s), 'lev') !== 1), `${lab}: Leveraged groups factor ≠ 1 funds`);
    /* CSV click without a browser download API does not throw */
    b.press('data-etf-set="p:screener"');
    b.press('data-etf-csv="scr"');
    /* a search that matches nothing */
    b.field('keydown', 'etf-q', 'qqqqzzzzxx', 'Enter');
    b.press('data-etf-set="p:summary"');
    check(/No fund passes the switches above/.test(text(b.paint())), `${lab}: an empty search paints one line`);
    b.field('keydown', 'etf-q', '', 'Enter');
    check(!b.warnings.length, `${lab}: no warning — ` + b.warnings.slice(0, 3).join(' | '));
  }
  /* Tracked: a fund gone from the file, and price-only "since added" before a fund's history is built */
  {
    const store = new Map([['etf-tracked', JSON.stringify([{ s: 'ZZZZQ', d: '2026-10-01', px: 10, spx: 500 }, { s: 'SQQQ', d: '2026-10-01', px: 20, spx: 600 }, { s: 'bad sym!' }])]]);
    const b = await ready({ src: 'fix', bootHash: '#etf/tracked', store });
    const html = b.paint();
    check(/ZZZZQ is no longer in the file/.test(text(html)) && html.includes('data-etf-track="-ZZZZQ"'), 'fix/tracked: a fund gone from the file is named with a ✕');
    check(JSON.stringify(rowIds(html, 'trk')) === '["SQQQ"]' && html.includes('class="etf-pxm"'), 'fix/tracked: no history yet → price-only, marked "price"');
    leaks(html, 'fix/tracked fallbacks');
    b.press('data-etf-track="-ZZZZQ"');
    check(JSON.parse(store.get('etf-tracked')).every(e => e.s !== 'ZZZZQ'), 'fix/tracked: ✕ forgets the gone fund');
  }

  /* ─── markets (2026-11-06): chips, on-demand files, the Market column, decision 6 / 8 / 12, every page per market ─── */
  const LIVE_MK = HAVE_LIVE && Array.isArray((readJson(FEEDS.live.main) || {}).markets) && fs.existsSync(FEEDS.live.mdir);
  for (const src of ['asia'].concat(LIVE_MK ? ['live'] : [])) {
    const lab = src + '/markets';
    const J = readJson(FEEDS[src].main), RU = rawOf(J);
    const MKS = J.markets.map(m => m.id);
    const raw = {};
    for (const m of J.markets) if (m.file && fs.existsSync(path.join(FEEDS[src].mdir, m.id + '.json'))) raw[m.id] = rawOf(readJson(path.join(FEEDS[src].mdir, m.id + '.json')));
    const built = Object.keys(raw);
    const mkFetches = b => b.fetched.filter(u => /etf\/m\/[A-Z]{2}\.json$/.test(u));
    const b = await ready({ src, bootHash: '#etf/screener' });
    let html = b.paint();
    /* the chips: every market + All, first on line 1, US on by default; no market file fetched for the US view */
    const ctl = (/<div class="etf-ctl">([\s\S]*?)<\/div>/.exec(html) || [])[1] || '';
    check(count(ctl, 'data-etf-set="mk:') === MKS.length + 1 && ctl.indexOf('data-etf-set="mk:') < ctl.indexOf('data-etf-set="ac:'), `${lab}: ${MKS.length} market chips + All lead line 1`);
    check(ctl.includes('class="etf-sg on" data-etf-set="mk:US" aria-pressed="true"') && b.S.mk === 'US', `${lab}: US is on by default`);
    check(mkFetches(b).length === 0, `${lab}: the US view fetches no market file (${mkFetches(b)})`);
    check(!html.includes('data-col="mk"'), `${lab}: no Market column for one market`);
    for (const id of built) {
      const R = raw[id], M = J.markets.find(m => m.id === id);
      b.press(`data-etf-set="mk:${id}"`); await settle(); html = b.paint();
      const l2 = `${lab}/${id}`;
      const main = R.rows.filter(R.main).map(R.sym);
      const got = b.rows('scr') || [];
      check(b.S.mk === id && new RegExp('[?&]mk=' + id.toLowerCase() + '(&|$)').test(b.ctx.location.hash), `${l2}: the chip sets mk (${b.ctx.location.hash})`);
      check(got.length === main.length && got.every(s => main.includes(s)), `${l2}: Main scope = the decision-6 oracle over ${M.file} (${got.length} vs ${main.length})`);
      check(got.every(s => b.api.keyMk(s) === id), `${l2}: every row is a ${id} fund`);
      check(mkFetches(b).filter(u => u.endsWith('/' + id + '.json')).length === 1, `${l2}: its file is fetched once`);
      const asOf = String(readJson(path.join(FEEDS[src].mdir, id + '.json')).as_of || '');
      check(html.includes(`data <b>${fmtDY(asOf)}</b>`), `${l2}: "data" shows the market's own as_of (${asOf})`);
      leaks(html, l2 + '/screener');
      /* labels (decision 12): Vs benchmark blocks, the benchmark named, currency and US$ in the tips */
      b.press('data-etf-set="cg:risk"'); html = b.paint();
      const bk = String(M.bench.s).replace(/\.[A-Z]{2}$/, '');
      check(html.includes('>Vs benchmark</th>') && !/Vs SPY/.test(html), `${l2}: the Risk block reads "Vs benchmark"`);
      check(tips(html).some(t => /^beta vs /.test(t) && t.includes(bk)), `${l2}: the Beta tip names ${bk}`);
      b.press('data-etf-set="cg:perf"'); html = b.paint();
      check(tips(html).some(t => /^Total return over 1Y/.test(t) && t.includes(M.cur)), `${l2}: return tips name ${M.cur}`);
      check(tips(html).some(t => /^assets under management/.test(t) && /in US\$ at the /.test(t)), `${l2}: the AUM tip says US$ at the as-of rate`);
      for (const pg of LIST_PAGES) {
        b.press(`data-etf-set="p:${pg}"`); await settle(); html = b.paint();
        check(html.includes(`class="etf-tab etf-p-${pg}"`) && !/could not be drawn/.test(html), `${l2}/${pg}: paints`);
        leaks(html, `${l2}/${pg}`);
        chromeLines(html, pg, `${l2}/${pg}`);
      }
      b.press('data-etf-set="p:screener"');
    }
    /* All: every built market, the Market column (sortable, tick boxes), a missing file named once */
    b.press('data-etf-set="mk:ALL"'); await settle(); html = b.paint();
    const allMain = RU.rows.filter(RU.main).map(RU.sym).concat(...built.map(id => raw[id].rows.filter(raw[id].main).map(raw[id].sym)));
    const gotA = b.rows('scr') || [];
    check(gotA.length === allMain.length, `${lab}/All: every market's Main funds (${gotA.length} vs ${allMain.length})`);
    check(html.includes('data-col="mk"') && html.indexOf('data-col="n"') < html.indexOf('data-col="mk"') && html.indexOf('data-col="mk"') < html.indexOf('data-col="grp"'), `${lab}/All: the Market column sits after Name, in the Fund block`);
    const missing = MKS.filter(id => id !== 'US' && !built.includes(id));
    if (missing.length) check(missing.every(id => text(html).includes(J.markets.find(m => m.id === id).name + "'s ETF file")) && /the other markets are shown/.test(text(html)), `${lab}/All: a market without a file is named (${missing})`);
    b.press('data-etf-menu="mk" data-etf-t="scr"');
    const k0 = built[0], short0 = J.markets.find(m => m.id === k0).short;
    b.press(`data-etf-mpick="${esc(short0)}" data-etf-t="scr"`);
    check((b.rows('scr') || []).length > 0 && b.rows('scr').every(s => b.api.keyMk(s) === k0), `${lab}/All: ticking ${short0} in the Market column keeps only its funds`);
    b.press('data-etf-unf="mk" data-etf-t="scr"');
    b.press('data-etf-menu="mk" data-etf-t="scr"'); b.press('data-etf-mact="asc" data-etf-t="scr"');
    const shorts = (b.rows('scr') || []).map(s => J.markets.find(m => m.id === b.api.keyMk(s)).short.toLowerCase());
    check(shorts.every((x, i) => i === 0 || shorts[i - 1] <= x), `${lab}/All: Market sorts A → Z`);
    check(/[?&]scr\.s=mk(&|$)/.test(b.ctx.location.hash) && /[?&]mk=all(&|$)/.test(b.ctx.location.hash), `${lab}/All: the address carries mk=all and the sort (${b.ctx.location.hash})`);
    const ba = await ready({ src, bootHash: b.ctx.location.hash });
    check(JSON.stringify(ba.rows('scr')) === JSON.stringify(b.rows('scr')) && ba.api.wantHash() === b.ctx.location.hash, `${lab}/All: a fresh boot from the link reproduces the rows`);
    for (const pg of LIST_PAGES) {
      b.press(`data-etf-set="p:${pg}"`); await settle(); html = b.paint();
      check(html.includes(`class="etf-tab etf-p-${pg}"`), `${lab}/All/${pg}: paints`);
      leaks(html, `${lab}/All/${pg}`);
    }
    check(!b.warnings.length, `${lab}: no warning — ` + b.warnings.slice(0, 3).join(' | '));
    /* a fund page of a market not loaded yet: the link alone loads its file */
    const fk = src === 'asia' ? '102110.KR' : raw.KR ? raw.KR.rows.filter(raw.KR.main).map(raw.KR.sym).find(s => s !== '069500.KR') : null;
    if (fk) {
      const f = await ready({ src, bootHash: '#etf/f/' + fk });
      html = f.paint();
      check(f.S.page === 'fund' && html.includes(`<span class="etf-fsym">${fk}</span>`), `${lab}/fund ${fk}: a fresh link loads Korea and paints the page`);
      for (const id of ['etf-facts', 'etf-perf', 'etf-chart', 'etf-top', 'etf-expo', 'etf-flow', 'etf-risk']) check(html.includes(`id="${id}"`), `${lab}/fund ${fk}: section ${id}`);
      check(/ KRW</.test(html) || / KRW /.test(text(html)), `${lab}/fund ${fk}: the price carries its currency`);
      check(text(html).includes('against KOSPI 200 (069500)') || tips(html).some(t => /KOSPI 200 \(069500\)/.test(t)), `${lab}/fund ${fk}: compared with KOSPI 200 (069500), not SPY`);
      check(!/>SPY <small>total/.test(html), `${lab}/fund ${fk}: no SPY column`);
      leaks(html, `${lab}/fund ${fk}`);
      /* Tracked: the benchmark is the market's, and the list reloads (loading Korea) */
      const store = new Map();
      const t = await ready({ src, bootHash: '#etf/f/' + fk, store });
      t.press(`data-etf-track="+${fk}"`);
      const e = JSON.parse(store.get('etf-tracked') || '[]').find(x => x.s === fk);
      check(!!e && e.b === '069500.KR' && e.d === readJson(path.join(FEEDS[src].mdir, 'KR.json')).as_of.slice(0, 10), `${lab}/tracked: + Track stores Korea's data date and benchmark (${JSON.stringify(e)})`);
      const t2 = await ready({ src, bootHash: '#etf/tracked', store });
      html = t2.paint();
      check(JSON.stringify(rowIds(html, 'trk')) === JSON.stringify([fk]) && html.includes('>vs benchmark<'), `${lab}/tracked: the Tracked page lists it after a reload`);
      leaks(html, `${lab}/tracked`);
    }
    /* Compare across markets: no single benchmark line, the currencies named; within one market: its benchmark */
    if (src === 'asia') {
      const c = await ready({ src, bootHash: '#etf/compare?s=SPY,069500.KR,2800.HK' });
      html = c.paint(); await settle(); html = c.paint();
      check(count(html, 'class="etf-cmf ') === 3 && count(html, 'class="etf-ln etf-ln-ref"') === 0, `${lab}/compare mixed: three funds, no benchmark line`);
      check(/each in its own trading currency \(USD, KRW, HKD\)/.test(text(html)), `${lab}/compare mixed: the currencies are named`);
      leaks(html, `${lab}/compare mixed`);
      const c2 = await ready({ src, bootHash: '#etf/compare?s=102110.KR,122630.KR' });
      html = c2.paint(); await settle(); html = c2.paint();
      check(count(html, 'class="etf-ln etf-ln-ref"') === 1 && /KOSPI 200 \(069500\)/.test(html), `${lab}/compare Korea: 069500 is the reference line`);
      c2.field('keydown', 'etf-cq', '069500 niftybees.in', 'Enter'); await settle(); html = c2.paint(); await settle(); html = c2.paint();
      check(c2.S.sel.join(',') === '102110.KR,122630.KR,069500.KR,NIFTYBEES.IN' && count(html, 'class="etf-cmf ') === 4, `${lab}/compare: a bare code finds its fund, a key of a market not loaded yet loads it (${c2.S.sel})`);
      /* decision 8: the cheaper twin stays in its market (VOO is cheaper on the same index, but American) */
      const k = await ready({ src, bootHash: '#etf/screener?mk=kr&cg=cost' });
      html = k.paint();
      const row360 = (/<tr class="[^"]*" data-etf-row="360750\.KR">([\s\S]*?)<\/tr>/.exec(html) || [])[1] || '';
      check(row360 && !row360.includes('VOO'), `${lab}/cheaper twin: 360750.KR is not twinned with VOO`);
      const row069 = (/<tr class="[^"]*" data-etf-row="069500\.KR">([\s\S]*?)<\/tr>/.exec(html) || [])[1] || '';
      check(row069.includes('102110'), `${lab}/cheaper twin: 069500.KR's cheaper twin is 102110.KR`);
      /* a cross-listing (decision 5/6): kept in its market on $/day, badged, its AUM never summed */
      const h = await ready({ src, bootHash: '#etf/screener?mk=hk' });
      html = h.paint();
      check(h.rows('scr').includes('3455.HK') && !h.rows('scr').includes('2802.HK'), `${lab}/HK: the QQQ cross-listing qualifies on $/day; a $30M fund is not rescued by $/day`);
      check(html.includes('class="etf-b etf-b-xl"') && tips(html).some(t => /^cross-listing of QQQ — AUM is the whole fund/.test(t)), `${lab}/HK: the cross-listing badge and tip`);
      h.press('data-etf-set="p:summary"'); html = h.paint();
      const tile = (/<div class="etf-tile" data-tip="([^"]*)"><i>Money in them<\/i><b>([^<]*)<\/b>/.exec(html) || []);
      check(tile[2] === '$20.0B' && /1 cross-listing/.test(dec(tile[1] || '')), `${lab}/HK: Money in them leaves the cross-listing out (${tile[2]})`);
      /* India: no AUM anywhere — Main on $/day, the tile says so instead of $0 */
      const i = await ready({ src, bootHash: '#etf?mk=in' });
      html = i.paint();
      check(/<i>Money in them<\/i><b>—<\/b><small>AUM not served<\/small>/.test(html), `${lab}/IN: AUM not served, never $0`);
      check(/TV returns/.test(html), `${lab}/IN: the TV-returns chip for a market without daily bars`);
      const i2 = await ready({ src, bootHash: '#etf/screener?mk=in' });
      check(JSON.stringify(i2.rows('scr').slice().sort()) === JSON.stringify(['GOLDBEES.IN', 'HDFCSENSEX.IN', 'NIFTYBEES.IN']), `${lab}/IN: Main scope on $/day (${i2.rows('scr')})`);
      /* Korea's trends come from its own file's summary until its daily bars exist */
      const kt = await ready({ src, bootHash: '#etf?mk=kr' });
      check(JSON.stringify(kt.rows('tnd')) === '["091160.KR","381170.KR"]', `${lab}/KR: Strongest trends from Korea's summary (${kt.rows('tnd')})`);
      /* Holders inside one market; Leveraged grouped under the plain Korean fund */
      const hk = await ready({ src, bootHash: '#etf/holders?s=NVDA&mk=kr' });
      check(JSON.stringify(hk.rows('hld')) === '["381170.KR"]', `${lab}/holders: Korea's NVDA holders (${hk.rows('hld')})`);
      const lv = await ready({ src, bootHash: '#etf/leveraged?mk=kr' });
      check(JSON.stringify(lv.rows('lev').slice().sort()) === '["114800.KR","122630.KR"]' && lv.paint().includes('href="#etf/f/069500.KR"'), `${lab}/leveraged: Korea's 2× and −1× under 069500`);
      /* a market listed without a file: one line, no crash; a garbled market falls back to the US */
      const jp = await ready({ src, bootHash: '#etf/screener?mk=jp' });
      check(/Japan's ETF file \(etf\/m\/JP\.json\) is not built yet/.test(text(jp.paint())) && !jp.warnings.length, `${lab}/JP: no file → one line`);
      const zz = await ready({ src, bootHash: '#etf/screener?mk=zz' });
      check(zz.S.mk === 'US' && zz.ctx.location.hash === '#etf/screener', `${lab}: an unknown market falls back to the US (${zz.ctx.location.hash})`);
      /* the public build ships no market file → no chips, and nothing is fetched that it does not list */
      const pub = await ready({ src, bootHash: '#etf/screener', hashes: { 'etf.json': 'h1', 'etf/holders.json': 'h2' } });
      check(!pub.paint().includes('data-etf-set="mk:'), `${lab}/public: no chips when no market file ships`);
      await go(pub, '#etf/f/102110.KR');
      check(mkFetches(pub).length === 0 && /Korea's ETF file is not built yet/.test(text(pub.html)), `${lab}/public: an unshipped market file is never requested (${mkFetches(pub)})`);
      check(![c, c2, k, h, i, i2, kt, hk, lv, jp, zz, pub].some(x => x.warnings.length), `${lab}: no warning on the market paths — ` + [c, c2, k, h, i, i2, kt, hk, lv, jp, zz, pub].map(x => x.warnings.join(' | ')).filter(Boolean).slice(0, 2).join(' || '));
    }
  }

  /* ─── timing: Screener filter + sort + paint over every fund ─── */
  {
    const src = HAVE_LIVE ? 'live' : 'fix';
    const b = await ready({ src, bootHash: '#etf/screener?sc=all' });
    const N = b.rows('scr').length;
    const tF = [], tS = [], tP = [];
    for (let i = 0; i < 6; i++) {
      b.press('data-etf-menu="r1y" data-etf-t="scr"');
      tF.push(ms(() => b.press('data-etf-mpre="0" data-etf-t="scr"')));          // filter (1Y up) + sort + paint
      b.press('data-etf-set="cg:risk"');
      b.press('data-etf-menu="vol1y" data-etf-t="scr"');
      tS.push(ms(() => b.press(`data-etf-mact="${i % 2 ? 'asc' : 'desc'}" data-etf-t="scr"`)));   // sort + paint
      b.press('data-etf-set="cg:perf"');
      tP.push(ms(() => b.press('data-etf-unf="r1y" data-etf-t="scr"')));         // unfilter + paint (all rows)
    }
    if (findTag(b.html, 'data-etf-all="scr"')) b.press('data-etf-all="scr"');
    const tAll = ms(() => b.paint());
    const mF = median(tF.slice(1)), mS = median(tS.slice(1)), mP = median(tP.slice(1));
    TIMING = `${src}: ${N} funds · filter+sort+paint ${mF.toFixed(1)} ms · sort+paint ${mS.toFixed(1)} ms · unfilter+paint ${mP.toFixed(1)} ms (medians of 5) · Show all (${N} rows of markup) ${tAll.toFixed(0)} ms`;
    if (src === 'live') check(N === readJson(FEEDS.live.main).rows.length, `timing: scope All is every fund (${N})`);
    check(Math.max(mF, mS, mP) < PAINT_MS, `timing: filter + sort + paint under ${PAINT_MS} ms — ${TIMING}`);
    /* every market at once (All): the same three steps over the merged store */
    if (src === 'live' && LIVE_MK) {
      const a = await ready({ src, bootHash: '#etf/screener?mk=all&sc=all' });
      const NA = a.rows('scr').length, aF = [], aS = [];
      for (let i = 0; i < 6; i++) {
        a.press('data-etf-menu="r1y" data-etf-t="scr"');
        aF.push(ms(() => a.press('data-etf-mpre="0" data-etf-t="scr"')));
        a.press('data-etf-menu="aum" data-etf-t="scr"');
        aS.push(ms(() => a.press(`data-etf-mact="${i % 2 ? 'asc' : 'desc'}" data-etf-t="scr"`)));
        a.press('data-etf-unf="r1y" data-etf-t="scr"');
      }
      const mA = Math.max(median(aF.slice(1)), median(aS.slice(1)));
      TIMING += ` · All markets: ${NA} funds · filter/sort+paint ≤ ${mA.toFixed(1)} ms`;
      check(mA < PAINT_MS, `timing: All markets filter + sort + paint under ${PAINT_MS} ms (${mA.toFixed(1)} ms over ${NA})`);
    }
  }

  /* ─── css ─── */
  {
    const body = CSS.replace(/\/\*[\s\S]*?\*\//g, '');
    check(CSS.length <= 40 * 1024, `css: ≤ 40 KB (${(CSS.length / 1024).toFixed(1)} KB)`);
    check(!/#[0-9a-fA-F]{3,8}\b/.test(body.replace(/#etf-[\w-]+/g, '')), 'css: no hex colours');
    check(!/\b(rgba?|hsla?)\(/.test(body), 'css: no rgb() / hsl()');
    check(!/:\s*(white|black|red|green|blue|gray|grey|orange|yellow|purple)\b/i.test(body), 'css: no named colours');
    check(!/\bopacity\s*:/.test(body), 'css: nothing dimmed with opacity');
    check(/@media \(max-width: 600px\)/.test(body), 'css: a phone block');
    const tdH = /\.etf-dt td \{([^}]*)\}/.exec(body);
    check(!!tdH && /height:\s*(\d+)px/.test(tdH[1]) && +/height:\s*(\d+)px/.exec(tdH[1])[1] <= 29, 'css: dense rows (≤ 30 px with the rule line)');
    check(/\.etf-dt thead th \{[^}]*position: sticky/.test(body) && /\.etf-dt \.etf-idc \{[^}]*position: sticky/.test(body), 'css: sticky header and sticky ticker column');
    check(/\.etf-ref \{[^}]*--etf-ref/.test(body) && /--etf-ref: var\(--cvc-orange/.test(body), 'css: reference lines are --cvc-orange');
    const sels = body.replace(/\{[^{}]*\}/g, '{}').replace(/@media[^{]*\{/g, '');
    const cssCls = new Set(sels.match(/\.[a-zA-Z][\w-]*/g) || []);
    const shared = /^\.(bull|bear|muted|num|bf-verdict|bf-vh|bf-vs|on|active|open|sorted|pos|neg)$/;
    const foreign = [...cssCls].filter(c => !/^\.etf-/.test(c) && !shared.test(c));
    check(!foreign.length, 'css: every class is etf- (or a shared / state class) — ' + foreign.join(' '));
    /* every class etf.js emitted has a rule (hook classes for tests and future skins excepted) */
    const HOOK = /^(etf-dt-[a-z]+|etf-p-[a-z]+|num|muted|bull|bear|placeholder|bf-verdict|bf-vh|bf-vs|bf-t-[a-z]+|on|active|open|sorted|pos|neg)$/;
    const bare = [...EMIT].filter(c => !HOOK.test(c) && !cssCls.has('.' + c));
    check(!bare.length, 'css: classes etf.js emits with no rule — ' + bare.join(' '));
    /* and no rule names a class etf.js never emits (a typo would style nothing) */
    const dyn = /^etf-(p[1-4]|n[1-4]|a[1-4]|st?[0-5]|tl[12])$/;
    const dead = [...cssCls].map(c => c.slice(1)).filter(c => /^etf-/.test(c) && !EMIT.has(c) && !dyn.test(c) && !new RegExp('[\\s"\'`]' + c.replace(/[-]/g, '\\-') + '[\\s"\'`$]').test(SRC));
    check(!dead.length, 'css: rules for classes etf.js never emits — ' + dead.join(' '));
  }

  const s = ((Date.now() - t0) / 1000).toFixed(1);
  if (TIMING) console.log('etf_render: timing — ' + TIMING);
  if (fails.length) {
    console.error(`etf_render: FAIL — ${fails.length} of ${checks} checks failed (${s} s)`);
    for (const f of fails.slice(0, 80)) console.error('  ✗ ' + f);
    process.exit(1);
  }
  console.log(`etf_render: PASS — ${checks} checks · ${feeds.concat(['asia']).join(' + ')} · ${path.basename(JS_PATH)} + ${path.basename(CSS_PATH)} · ${s} s`);
}
let TIMING = '';
main().catch(e => { console.error('etf_render: CRASH — ' + (e && e.stack || e)); process.exit(1); });
