/* Render + parity test for Macro ▸ 📅 Seasonality (web/seasonality_kit.js + web/seasonality.js).

   1. PARITY — the browser's numbers against the pipeline's reference (index.json `ref`, written by
      pipeline/seasonality_stats.py): raw monthly stats, month-minus-rest-of-year tests, H1−H2 and Nov–Apr−May–Oct,
      for every index over the reference window; and the daily-derived per-year series (turn of month, Santa,
      first five days, Monday, pre-holiday) recomputed in JS from the daily packs.
   2. RENDER — every page × a spread of toolbar states (window, currency, year filter, period, metric) in a bare
      VM, every chart spec drawn into a fake element; fails on a thrown page, a "failed to draw" fallback, or
      undefined / NaN / Infinity / [object Object] leaking into the HTML or the SVG.

     node tests/seasonality_render.test.js            # exit 0 = pass
     node tests/seasonality_render.test.js --dump DIR # also writes <page>.html for eyeballing */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..');
const WEB = path.join(ROOT, 'web');
const DATA = path.join(WEB, 'data', 'seasonality');
const dumpAt = process.argv.indexOf('--dump');
const DUMP = dumpAt > 0 ? process.argv[dumpAt + 1] : null;
const fails = [];
const check = (ok, msg) => { if (!ok) fails.push(msg); };
const BAD = /undefined|NaN|\[object Object\]|Infinity/;

if (!fs.existsSync(path.join(DATA, 'index.json'))) {
  console.log('SKIP: web/data/seasonality/index.json not built yet');
  process.exit(0);
}
const INDEX = JSON.parse(fs.readFileSync(path.join(DATA, 'index.json'), 'utf8'));
const packJson = id => JSON.parse(fs.readFileSync(path.join(DATA, 'd', id + '.json'), 'utf8'));

/* ---------- 1. parity ---------- */
const K = require(path.join(WEB, 'seasonality_kit.js'));
const close = (a, b, tol) => (a == null && b == null) || (Number.isFinite(a) && Number.isFinite(b) && Math.abs(a - b) <= tol);
let nPar = 0;
if (INDEX.ref && INDEX.ref.by) {
  const [y1, y2] = INDEX.ref.window;
  for (const ix of INDEX.indexes) {
    const R = INDEX.ref.by[ix.id];
    if (!R) continue;
    const ys = [];
    for (let y = Math.max(y1, ix.y0); y <= y2; y++) ys.push(y);
    const row = y => { const i = y - ix.y0; return i >= 0 && i < ix.m.length ? ix.m[i] : null; };
    const full = r => r && r.length === 12 && r.every(Number.isFinite);
    for (let k = 1; k <= 12; k++) {
      const raw = K.test(ys.map(y => { const r = row(y); return r && Number.isFinite(r[k - 1]) ? r[k - 1] : null; }));
      const ex = K.test(ys.map(y => { const r = row(y); return full(r) ? r[k - 1] - (r.reduce((s, v) => s + v, 0) - r[k - 1]) / 11 : null; }));
      const a = R.month && R.month[k - 1], b = R.mex && R.mex[k - 1];
      if (a) {
        nPar++;
        check(close(raw.mean, a[0], 0.006) && close(raw.median, a[1], 0.006) && close(raw.hit, a[2], 0.06) && raw.n === a[3] && close(raw.t, a[4], 0.01),
          `parity month ${ix.id} ${k}: js [${[raw.mean, raw.median, raw.hit, raw.n, raw.t].map(v => v == null ? v : +v.toFixed(3))}] py [${a}]`);
      }
      if (b) {
        nPar++;
        check(close(ex.mean, b[0], 0.006) && close(ex.median, b[1], 0.006) && close(ex.hit, b[2], 0.06) && ex.n === b[3] && close(ex.t, b[4], 0.01) && close(ex.p, b[5], 0.002),
          `parity mex ${ix.id} ${k}: js [${[ex.mean, ex.median, ex.hit, ex.n, ex.t, ex.p].map(v => v == null ? v : +v.toFixed(4))}] py [${b}]`);
      }
    }
    const comp = a => (a.every(Number.isFinite) ? (a.reduce((g, v) => g * (1 + v / 100), 1) - 1) * 100 : null);
    const hh = K.test(ys.map(y => { const r = row(y); return r ? (comp(r.slice(0, 6)) != null && comp(r.slice(6)) != null ? comp(r.slice(0, 6)) - comp(r.slice(6)) : null) : null; }));
    const sm = K.test(ys.map(y => { const r = row(y), p = row(y - 1); if (!r || !p) return null; const w = comp(p.slice(10, 12).concat(r.slice(0, 4))), s = comp(r.slice(4, 10)); return w != null && s != null ? w - s : null; }));
    for (const [nm, T, Rv] of [['h1h2', hh, R.h1h2], ['sim', sm, R.sim]]) {
      if (!Rv) continue;
      nPar++;
      check(close(T.mean, Rv[0], 0.02) && close(T.median, Rv[1], 0.02) && close(T.hit, Rv[2], 0.06) && T.n === Rv[3] && close(T.t, Rv[4], 0.02),
        `parity ${nm} ${ix.id}: js [${[T.mean, T.median, T.hit, T.n, T.t].map(v => v == null ? v : +v.toFixed(3))}] py [${Rv}]`);
    }
  }
}
/* daily-derived series: JS from the pack vs the pipeline's per-year arrays */
let nDaily = 0;
for (const id of ['spx', 'nifty', 'ni225'].filter(i => INDEX.indexes.some(x => x.id === i))) {
  const ix = INDEX.indexes.find(x => x.id === id);
  const dl = K.daily(K.decodePack(packJson(id)), false);
  for (const name of ['tom', 'santa', 'f5', 'f5r', 'mon', 'ph']) {
    const arr = ix[name] || [];
    let bad = 0, n = 0;
    arr.forEach((v, i) => {
      const y = ix.y0 + i, p = dl.per[y];
      if (!p || v == null) return;
      n++;
      const tol = name === 'santa' || name === 'f5' || name === 'f5r' ? 0.011 : 0.0011;
      if (!close(p[name], v, tol)) { bad++; if (bad <= 2) fails.push(`daily parity ${id}.${name} ${y}: js ${p[name]} py ${v}`); }
    });
    nDaily += n;
    check(n > 10, `daily parity ${id}.${name}: only ${n} comparable years`);
  }
  /* the pack decodes to the same month-end closes the monthly table was built from */
  const mEnd = new Map();
  const P = K.decodePack(packJson(id));
  for (let i = 0; i < P.n; i++) mEnd.set(P.Y[i] * 100 + P.M[i], P.c[i]);
  let mBad = 0;
  ix.m.forEach((r, i) => {
    const y = ix.y0 + i;
    r.forEach((v, k) => {
      if (v == null) return;
      const a = mEnd.get(y * 100 + k + 1), b = mEnd.get(k === 0 ? (y - 1) * 100 + 12 : y * 100 + k);
      if (a && b && !(ix.cur_partial_month && y === INDEX.cur_year && k + 1 === ix.cur_partial_month) && Math.abs((a / b - 1) * 100 - v) > 0.011) mBad++;
    });
  });
  check(mBad === 0, `pack vs monthly table ${id}: ${mBad} months disagree`);
}

/* ---------- 2. render ---------- */
function boot() {
  const warnings = [];
  const store = {};
  const ctx = {
    console: { warn: (...a) => warnings.push(a.map(String).join(' ')), log() {}, error: (...a) => warnings.push(a.map(String).join(' ')) },
    setTimeout: fn => fn(), clearTimeout() {},
    requestAnimationFrame: () => 0,
    fetch: url => {
      const m = /seasonality\/(.+)$/.exec(String(url));
      const f = m ? path.join(DATA, m[1]) : null;
      const ok = f && fs.existsSync(f);
      return Promise.resolve({ ok, json: () => Promise.resolve(ok ? JSON.parse(fs.readFileSync(f, 'utf8')) : null) });
    },
    document: { addEventListener() {}, querySelector: () => null, querySelectorAll: () => [], getElementById: () => null },
    localStorage: { getItem: k => store[k] || null, setItem: (k, v) => { store[k] = v; } },
    state: { macroPage: {} },
    render() {}, syncViewHash() {},
    DATA_DIR: './data/',
    curMacroFace: () => 'seasonality',
  };
  ctx.window = ctx;
  ctx.addEventListener = () => {};
  vm.createContext(ctx);
  vm.runInContext(fs.readFileSync(path.join(WEB, 'seasonality_kit.js'), 'utf8'), ctx, { filename: 'seasonality_kit.js' });
  vm.runInContext(fs.readFileSync(path.join(WEB, 'seasonality.js'), 'utf8'), ctx, { filename: 'seasonality.js' });
  return { ctx, warnings };
}
function fakeEl() {
  const stub = { setAttribute() {}, addEventListener() {}, style: {}, getBoundingClientRect: () => ({ left: 0, top: 0, width: 900, height: 300 }), offsetWidth: 150 };
  return { innerHTML: '', querySelector: () => stub, dataset: {} };
}
const text = html => html.replace(/<svg[\s\S]*?<\/svg>/g, ' ').replace(/<[^>]+>/g, ' ').replace(/&[a-z#0-9]+;/g, ' ').replace(/\s+/g, ' ').trim();

(async function main() {
  const { ctx, warnings } = boot();
  const F = ctx.SeasonalityFace;
  ctx.seasonTop();                          // kicks off the index fetch
  await new Promise(r => setImmediate(r));
  await new Promise(r => setImmediate(r));
  check(F.SE.data && F.SE.data.indexes.length > 10, 'index.json did not load into the face');
  /* preload the daily packs the pages ask for */
  for (const id of ['spx', 'nifty', 'ixic']) {
    if (!F.SE.byId[id]) continue;
    F.SE.packs[id] = ctx.SeasonKit.decodePack(packJson(id));
  }
  const states = [
    { ix: 'spx', win: '30Y', ccy: 'local', yf: 'all', period: 'months', metric: 'median' },
    { ix: 'nifty', win: '30Y', ccy: 'usd', yf: 'all', period: 'quarters', metric: 'excess' },
    { ix: 'spx', win: 'Full', ccy: 'local', yf: 'us_mid', period: 'halves', metric: 'hit' },
    { ix: 'ixic', win: '10Y', ccy: 'local', yf: 'jan_down', period: 'months', metric: 'vol' },
    { ix: 'nifty', win: '20Y', ccy: 'local', yf: 'in_elec', period: 'months', metric: 'worst' },
    { ix: 'spx', win: '30Y', ccy: 'usd', yf: 'prev_down', period: 'months', metric: 'best', cell: { ix: 'nifty', col: 'm10' } },
  ];
  let pages = 0, charts = 0;
  const timing = [];
  for (const st of states) {
    Object.assign(F.P, st);
    if (!st.cell) F.P.cell = null;
    for (const [pg] of F.PAGES) {
      ctx.state.macroPage.seasonality = pg;
      let html = '';
      const c0 = process.cpuUsage();   // CPU, not wall clock: a loaded machine must not fail the test
      try { html = ctx.seasonTop(); } catch (e) { fails.push(`${pg} ${JSON.stringify(st)} threw ${e && e.stack}`); continue; }
      const cu = process.cpuUsage(c0), ms = Math.round((cu.user + cu.system) / 1000);
      timing.push([ms, pg, st.ix + ' ' + st.win + ' ' + st.ccy + ' ' + st.yf]);
      check(ms < 1500, `${pg} ${JSON.stringify(st)}: slow paint ${ms} ms CPU`);
      pages++;
      check(!/failed to draw/.test(html), `${pg} ${JSON.stringify(st)}: page fell back (${(/failed to draw \(([^)]*)\)/.exec(html) || [])[1]})`);
      const t = text(html);
      const m = BAD.exec(t);
      check(!m, `${pg} ${JSON.stringify(st)}: "${m && m[0]}" in text near "${m ? t.slice(Math.max(0, m.index - 80), m.index + 40) : ''}"`);
      const tips = html.match(/data-tip="[^"]*"/g) || [];
      for (const tp of tips) if (BAD.test(tp)) { fails.push(`${pg} ${JSON.stringify(st)}: bad tip ${tp.slice(0, 160)}`); break; }
      for (const id of Object.keys(F.SE.specs)) {
        const s = F.SE.specs[id], el = fakeEl();
        try { F.draw[s.type](el, s, 900); charts++; } catch (e) { fails.push(`${pg} chart ${s.type} threw ${e && e.stack}`); continue; }
        const mm = /NaN|undefined|Infinity/.exec(el.innerHTML);
        check(!mm, `${pg} ${JSON.stringify(st)} chart ${s.type}: "${mm && mm[0]}" in svg near ${mm ? el.innerHTML.slice(Math.max(0, mm.index - 120), mm.index + 30) : ''}`);
      }
      if (DUMP && st === states[0]) { fs.mkdirSync(DUMP, { recursive: true }); fs.writeFileSync(path.join(DUMP, pg + '.html'), html); }
    }
  }
  const w = warnings.filter(x => /seasonality/.test(x));
  check(!w.length, 'warnings: ' + w.slice(0, 3).join(' | '));
  if (fails.length) {
    console.log(`FAIL ${fails.length}:`);
    for (const f of fails.slice(0, 40)) console.log(' - ' + f);
    process.exit(1);
  }
  timing.sort((x, y) => y[0] - x[0]);
  console.log('slowest paints (CPU): ' + timing.slice(0, 3).map(t => `${t[1]} ${t[2]} ${t[0]} ms`).join(' · '));
  console.log(`PASS — parity ${nPar} stat blocks + ${nDaily} daily year-values; rendered ${pages} pages, drew ${charts} charts`);
})();
