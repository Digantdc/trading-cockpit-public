/* Render suite for the AI compute live cards (web/compute_lab.js): "Build 1 GW yourself" + "Inside a gigawatt" (2026-11-27).

   Loads the module in a bare node VM (no DOM, no network) and renders the calculator, the capex waterfall, the 100% strip
   and every block's drill-down from:
     - COMPUTE_JSON (the python test builds one from the lane fixtures), else web/data/compute.json;
     - no components at all (old compute.json): the static base split, total $46B, no buttons;
     - a hostile copy (bad numbers, javascript: links, missing fields) that must not throw.
   Checks: every waterfall row prints "$X.XB · YY%"; capex %s add to 100; strip segments = blocks; buttons carry
   aria-expanded/aria-controls; drill-downs carry header, prices, players (data-cvgo only for in_universe), trend SVG;
   moving a price moves the part, the block, the build and the calculator (price, total and qty sliders); the
   electricity slider moves the power row; no undefined/NaN/Infinity/[object Object]; external links rel="noopener".

     node tests/compute_lab_render.test.js          # exit 0 = pass, prints "compute_lab_render: PASS" */
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const ROOT = path.resolve(__dirname, '..');
const SRC = fs.readFileSync(path.join(ROOT, 'web', 'compute_lab.js'), 'utf8');
const BAD = /undefined|NaN|\[object Object\]|Infinity/;
const VP = /^−?\$\d+(\.\d)?B · −?\d+(\.\d)?%$|^−?\$\d+M · −?\d+(\.\d)?%$/;
const fails = [];
const check = (ok, msg) => { if (!ok) fails.push(msg); };

function load() {
  const ctx = { console: { log() {}, warn() {}, error: (...a) => fails.push('console.error: ' + a.join(' ')) }, Math, JSON, Object, Array, String,
    Number, isFinite, RegExp, encodeURIComponent, document: { addEventListener() {} }, window: {} };
  vm.createContext(ctx);
  vm.runInContext(SRC + '\n;globalThis.__L = { LAB, labComps, labBuild, labVals, labBase, labState, labEcon, labElec, labOutHtml, labOut2Html, labDdHtml, labDdLive, labCalcHtml, labStripHtml, labPlayersHtml, labComp, labSliderById, labPx };', ctx, { filename: 'compute_lab.js' });
  return ctx.__L;
}
function use(L, D) { L.LAB.D = D; L.LAB.comps = null; L.LAB.px = {}; L.LAB.open = null; L.LAB.sort = { k: 'mcap', d: -1 }; }
function scan(html, label) {
  const m = html.search(BAD);
  check(m < 0, `${label}: bad token near "${html.slice(Math.max(0, m - 90), m + 30)}"`);
  check(!/href="javascript:/i.test(html), `${label}: javascript: link`);
  (html.match(/<a [^>]*target="_blank"[^>]*>/g) || []).forEach(a => check(/rel="noopener"/.test(a), `${label}: external link without rel=noopener`));
}
const vals = html => (html.match(/class="lab-v">([^<]*)</g) || []).map(x => x.replace(/^class="lab-v">|<$/g, ''));
const pctOf = v => +(v.split(' · ')[1] || '').replace('−', '-').replace('%', '');
function money(v) { const m = /^(−?)\$([\d.]+)([BM])/.exec(v.split(' · ')[0]); return m ? (m[1] ? -1 : 1) * +m[2] / (m[3] === 'M' ? 1000 : 1) : NaN; }

function suite(D, label) {
  const L = load();
  use(L, D);
  const comps = L.labComps(), B = L.labBuild();
  check(comps.length >= 11, `${label}: ${comps.length} capex blocks`);
  const top = L.labCalcHtml() + L.labOutHtml() + L.labOut2Html();
  scan(top, `${label} calculator`);
  const v = vals(L.labOutHtml());
  check(v.length >= 8 + comps.length + 1, `${label}: ${v.length} waterfall rows`);
  v.forEach(x => check(VP.test(x), `${label}: row value "${x}" is not "$X.XB · YY%"`));
  const capRows = v.slice(8, 8 + comps.length), capPct = capRows.reduce((a, x) => a + pctOf(x), 0);
  check(Math.abs(capPct - 100) < 1.5, `${label}: capex shares add to ${capPct}`);
  check(v[8 + comps.length] === `$${B.C.toFixed(1)}B · 100%`, `${label}: total row ${v[8 + comps.length]}`);
  check(v[0].endsWith('· 100%'), `${label}: lease revenue row is not 100%`);
  const strip = L.labStripHtml(B);
  check((strip.match(/class="lab-seg /g) || []).length === comps.length, `${label}: strip segments`);
  check(/Where each dollar of the build goes/.test(top), `${label}: strip caption`);
  const btns = top.match(/<button type="button" class="lab-r lab-rb[^>]*>/g) || [];
  btns.forEach(b => check(/aria-expanded="(true|false)"/.test(b) && /aria-controls="lab-dd"/.test(b), `${label}: block button without aria`));
  const live = comps.filter(c => !c.stub);
  check(btns.length >= live.length, `${label}: ${btns.length} block buttons for ${live.length} blocks`);
  check(/data-lab-reset/.test(top) && /Capex per GW/.test(top) && /data-lab="c"/.test(top) && /data-lab-cx=/.test(top), `${label}: Capex per GW is not a slider with presets + Reset`);
  check(/data-lab-px="elec_usd_mwh"/.test(top), `${label}: electricity slider missing`);
  return { L, comps, B, live };
}

/* 1 · the built compute.json (lane fixtures via COMPUTE_JSON, else the real file) */
const file = process.env.COMPUTE_JSON || path.join(ROOT, 'web', 'data', 'compute.json');
let D = null;
try { D = JSON.parse(fs.readFileSync(file, 'utf8')); } catch (e) { D = null; }
if (D && D.components && Object.keys(D.components).length) {
  const { L, comps, B, live } = suite(D, 'live');
  const R = L.labBuild(false, true), g = ((D.model || {}).capex || {}).GB300 || {}, mt = (+g.hw || 0) + (+g.shell || 0) + (+g.other || 0);
  check(Math.abs(R.C - D.components_meta.total_bn) < 0.01, `live: the lanes' blocks ${R.C} vs components_meta ${D.components_meta.total_bn}`);
  check(!mt || (Math.abs(B.C - mt) < 0.01 && Math.abs(B.hw - g.hw) < 0.01), `live: build ${B.C} (hardware ${B.hw}) is not the research model's ${mt} (${g.hw})`);
  live.forEach(c => {
    L.LAB.open = c.id;
    const h = L.labDdHtml(c.id);
    scan(h, `drill-down ${c.id}`);
    check(h.includes('data-lab-close') && h.includes('per GW') && h.includes('of the build'), `${c.id}: header`);
    const pr = (c.prices || []).filter(p => p.item && p.date && p.tag).length;
    if (pr) check((h.match(/<tr><td><span class="lab-it"/g) || []).length === pr, `${c.id}: ${pr} prices expected in the table`);
    const pl = c.players || [];
    if (pl.length) {
      check((h.match(/<tr><td class="lab-nm">/g) || []).length === pl.length, `${c.id}: player rows`);
      pl.forEach(p => check(h.includes(`data-cvgo="${p.sym}"`) === !!(p.in_universe && p.sym), `${c.id}: data-cvgo for ${p.sym} vs in_universe ${p.in_universe}`));
      ['name', 'sym', 'role', 'mcap', 'r_1m', 'r_3m', 'from_52w_high', 'fwd_pe'].forEach(k => {
        L.LAB.sort = { k, d: -1 }; const s = L.labPlayersHtml(c); scan(s, `${c.id} sort ${k}`);
        L.LAB.sort = { k, d: 1 }; scan(L.labPlayersHtml(c), `${c.id} sort ${k} asc`);
      });
      L.LAB.sort = { k: 'mcap', d: -1 };
    }
    if ((c.trends || []).length) check((h.match(/<svg class="lab-sp"/g) || []).length === c.trends.length, `${c.id}: trend sparkline`);
    if ((c.parts || []).length > 1) {
      const pv = vals(L.labDdLive(c.id));
      pv.forEach(x => check(VP.test(x), `${c.id}: part row "${x}"`));
      check(Math.abs(pv.slice(0, -1).reduce((a, x) => a + pctOf(x), 0) - 100) < 2, `${c.id}: part shares do not add to 100`);
    }
    if (c.id === 'gpu' && D.gpu_prices && (D.gpu_prices.rows || []).length) check(h.includes('Price per GPU'), 'gpu: gpu_prices table missing');
    (c.sliders || []).forEach(s => check(h.includes(`data-lab-px="${s.id}"`), `${c.id}: slider ${s.id} missing`));
  });

  /* sliders move the part, the block, the build and the calculator (the lane's own maths: labVals nob; the build adds the model base) */
  live.forEach(c => (c.sliders || []).forEach(s => {
    use(L, D);
    const b0 = L.labBuild(), e0 = L.labEcon(L.labState().s), v0 = L.labVals(c, false, true);
    L.LAB.px[s.id] = s.max;
    const b1 = L.labBuild(), e1 = L.labEcon(L.labState().s), v1 = L.labVals(c, false, true);
    if (s.mode === 'total') {
      check(Math.abs(v1.t - s.max * s.qty_per_gw / 1e9) < 0.01, `${c.id}/${s.id}: total slider sets the block`);
    } else if (s.mode === 'qty') {
      (s.scales || [s.part]).forEach(id => check(Math.abs(v1.P[id] - v0.P[id] * s.max / s.default) < 1e-6, `${c.id}/${s.id}: qty slider scales ${id}`));
    } else {
      const tot = (c.sliders || []).some(x => x.mode === 'total');
      const want = tot ? 0 : (s.max - s.default) * s.qty_per_gw / 1e9;
      if (!tot && v0.P[s.part] + want >= 0) check(Math.abs((v1.t - v0.t) - want) < 1e-6, `${c.id}/${s.id}: block moved ${v1.t - v0.t}, want ${want}`);
      if (tot) check(Math.abs(v1.t - v0.t) < 1e-6, `${c.id}/${s.id}: a cost inside a total-priced block must not move the block`);
    }
    check(Math.abs((b1.C - b0.C) - (v1.t - v0.t) * L.labBase()[c.kind === 'hw' ? 'hw' : 'inf']) < 1e-6, `${c.id}/${s.id}: build did not follow the block`);
    if (Math.abs(b1.C - b0.C) > 0.05) check(e1.own !== e0.own && e1.dep !== e0.dep || e1.bd !== e0.bd, `${c.id}/${s.id}: calculator did not follow`);
    scan(L.labOutHtml() + L.labOut2Html() + L.labDdHtml(c.id), `${c.id}/${s.id} moved`);
  }));

  /* electricity: the $/MWh slider drives the power row */
  use(L, D);
  const E = L.labElec();
  check(E.c && E.s.id === 'elec_usd_mwh', 'electricity block not read from compute.json');
  L.LAB.px[E.s.id] = 120;
  const st = L.labState();
  check(Math.abs(st.s.pw - 120 * E.s.qty_per_gw / 1e9) < 1e-9, 'electricity slider does not set the power cost');
  const out = L.labOutHtml();
  check(out.includes('data-lab-open="electricity"') && out.includes('Power ($120/MWh)'), 'power row is not the electricity button');
  L.LAB.open = 'electricity';
  const eh = L.labDdHtml('electricity');
  scan(eh, 'electricity drill-down');
  check(/a year/.test(eh) && /of lease revenue/.test(eh), 'electricity header');
}
else fails.push(`no components in ${file}: run python3 pipeline/build_compute_econ.py`);

/* 2 · an old compute.json with no components: the static base split */
{
  const { L, comps, B } = suite({ gpu_prices: (D || {}).gpu_prices }, 'fallback');
  check(comps.every(c => c.stub) && Math.abs(B.C - 46) < 1e-9, `fallback: total ${B.C}`);
  check(!/data-lab-open="(gpu|hbm|power)"/.test(L.labOutHtml()), 'fallback: stubs must not be buttons');
  check(L.labDdHtml('gpu') === '', 'fallback: a stub opened a drill-down');
  const e = L.labEcon(L.labState().s);
  check(Math.abs(e.pw - 70 * 1.25 * 8760 * 1000 / 1e9) < 1e-9, `fallback: power ${e.pw} is not $70 × 1.25 GW × 8,760 h`);
}

/* 3 · hostile data must not throw */
{
  const H = { components_meta: { order: ['gpu', 'x', 'hbm', 'electricity', 'evil'] }, components: {
    gpu: { id: 'gpu', label: 'GPU', capex: true, kind: 'hw', per_gw: { value_bn: 10, low_bn: 'x', high_bn: null },
      parts: [{ id: 'a', label: 'A', value_bn: 6 }, { id: 'b', label: 'B', value_bn: 'NaN' }],
      sliders: [{ id: 's1', part: 'a', mode: 'price', min: 1, max: 9, step: 1, default: 3, qty_per_gw: 1e9, unit: '$/x' }, { id: 's2', part: 'zz', mode: 'qty', min: 0, max: 2, default: 0 }],
      prices: [{ item: '<script>', value: 'v', date: '2026', tag: 'P', src: 'javascript:alert(1)' }, { item: 'no date' }, null],
      trends: [{ label: 't', points: [['2026', 'x'], ['2025', 1]] }, { label: 'ok', unit: '$/GB', points: [['2024', 0], ['2026', 5]] }],
      players: [{ name: 'Evil', sym: '"><img>', in_universe: true, live: { mcap_b: 'x', r_1m: null } }, { ticker: 'T' }, null], notes: [null, '<b>x</b>'] },
    hbm: { id: 'hbm', label: 'HBM', per_gw: { value_bn: 2 } },
    evil: { id: 'evil', capex: true, per_gw: { value_bn: 'abc' } },
    electricity: { id: 'electricity', capex: false, sliders: [{ id: 'e', min: 1, max: 2, default: 'x' }] } } };
  const L = load();
  use(L, H);
  let html = '';
  try {
    html = L.labCalcHtml() + L.labOutHtml() + L.labOut2Html();
    ['gpu', 'hbm', 'evil', 'electricity', 'nope'].forEach(id => { L.LAB.open = id; html += L.labDdHtml(id) + L.labDdLive(id); });
    L.LAB.px.s1 = 9; html += L.labOutHtml();
  } catch (e) { fails.push('hostile: threw ' + e.stack); }
  scan(html, 'hostile');
  check(!html.includes('<script>') && !html.includes('"><img>'), 'hostile: unescaped HTML');
  check(L.labComps().length === 2, `hostile: ${L.labComps().length} blocks (bad ones must drop)`);
}

if (fails.length) { console.log('compute_lab_render: FAIL\n  ' + fails.slice(0, 40).join('\n  ')); process.exit(1); }
console.log('compute_lab_render: PASS');
