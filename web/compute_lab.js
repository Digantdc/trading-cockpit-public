/* compute_lab.js — Competitor Analysis ▸ AI compute: live cards under every covered company (2026-11-26, owner:
   "push the cards with slider and the GPU prices on markets.digantdc.com").
     1. Build 1 GW yourself: lease price, prepayment, debt, interest rate (presets), GPU life, electricity $/MWh → yearly
        money chain, capex build-up, a 100% "where each dollar goes" strip, five-year cash curve. Same maths as the
        PDF/Excel model (state/compute/ledger.json "model").
     2. Inside a gigawatt (2026-11-27, brief state/briefs/compute-components.md): every capex block is a button that opens
        ONE drill-down under the capex chart — $/GW, % of the build, research range, sub-waterfall of parts ($ and %),
        unit-price sliders (part moves by (price − default) × qty_per_gw / 1e9; "total" sliders set the block and their
        part is the residual; "qty" sliders scale parts), dated + tagged prices with sources, a trend sparkline, and the
        listed key players (TradingView market cap, 1M, 3M, from 52-week high, fwd P/E; click opens the company).
        Moving any price re-runs the whole calculator. Data: compute.json components (pipeline/compute_components.py);
        without it the static base split below is used.
     3. What a GPU costs: per-GPU purchase ranges (rack price ÷ GPUs), rent per hour, power, memory; sourced, dated.
     4. Hyperscaler capex per year and backlog vs 2026 capex.
   Painted by company_compute.js (labPaint) into #aic-lab. No chart library: HTML bars + inline SVG, colours from the
   site's CSS tokens so every skin reads. No fair values or targets.
   2026-11-28 revamp (brief state/briefs/cv-revamp.md, lane compute): the AI compute tab is split into sub-pages.
   labPaint now paints only the calculator (Unit economics): tiles, then the yearly money chain | the capex build-up |
   the cumulative cash curve side by side, the 100% strip, the method folded. GPU prices (labGpuHtml) is ONE table with
   an inline range bar per GPU (it replaces the range bars + the second table); Who pays (labHyperHtml) is ONE table of
   capex per year + backlog + backlog cover with inline bars (it replaces the two bar charts); company_compute.js puts
   each on its own page.
   2026-11-28 PM (lane boards-compute): those three pages are now the All companies board "AI compute economics"
   (company_compute.js aicBoardRender, window.CV_BOARDS 'compute'), no longer AI compute sub-pages; nothing here changed
   but this note — a data-cvgo company link on the board opens it on its AI compute tab when covered, else Overview.
   2026-11-29 (owner: "GPU life of 1, 2 and 3 years as well" + "toggle to adjust Capex per GW"): GPU useful life is 1–6 yrs
   with who books each life under the select (LAB_LIFE); the cash curve and payback buy the GPUs again at the end of each
   life (a life under 6 yrs shows drops), the yearly P&L keeps hardware ÷ life. Capex per GW is a slider: one factor on
   every block (LAB.cx; the mix stays, block prices still move the sum), presets xAI Colossus 2 · our GB300 build (reset)
   · Vera Rubin · Nvidia top end.
   2026-11-29 PM (owner: "use the model's $46M" as the one base the calculator and the research model share): labBase
   scales the blocks, at their default prices, per kind onto compute.json model.capex.GB300 (hardware | shell + other),
   so Our GB300 build = the model's $46B per GW and GPU depreciation = the model's hardware ÷ life. The lanes' bottom-up
   parts stay as researched (labVals nob / labBuild nob); the capex note, each block's drill-down and each slider's worked
   number show the factor. */
const LAB = { st: { p: 22, c: 46, pre: 0, debt: 70, r: 7.9, life: 6 }, D: null, px: {}, cx: 1, open: null, comps: null, sort: { k: 'mcap', d: -1 }, gsort: null, G: null };
const labX = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const labB = (v, d = 1) => (v < 0 ? '−' : '') + '$' + Math.abs(v).toFixed(d) + 'B';
const labF = v => typeof v === 'number' && isFinite(v);
const labM = v => (!labF(v) ? '—' : Math.abs(v) >= 0.095 || v === 0 ? labB(v, 1) : (v < 0 ? '−' : '') + '$' + Math.round(Math.abs(v) * 1000) + 'M');
const labPct = p => (!labF(p) ? '—' : (p < 0 ? '−' : '') + (Math.abs(p) >= 10 ? Math.abs(p).toFixed(0) : Math.abs(p).toFixed(1)) + '%');
const labVP = (v, p) => `${labM(v)} · ${labPct(p)}`;
const LAB_CAPEX = [['GPU silicon', 15, 'hw'], ['HBM memory', 2.5, 'hw'], ['Grace CPUs', 1.5, 'hw'], ['NVLink switches', 2, 'hw'],
  ['Servers, boards, OEM', 5, 'hw'], ['Networking', 4.5, 'hw'], ['Storage, software', 1.5, 'hw'],
  ['Power gear', 7, 'inf'], ['Cooling', 2, 'inf'], ['Building', 3, 'inf'], ['Land, grid, other', 2, 'inf']];
const LAB_IDS = ['gpu', 'hbm', 'cpu', 'nvlink', 'servers', 'network', 'storage', 'power', 'cooling', 'building', 'land_grid'];
const LAB_SHORT = { gpu: 'GPU', hbm: 'HBM', cpu: 'CPU', nvlink: 'NVLink', servers: 'Servers', network: 'Network', storage: 'Storage',
  power: 'Power', cooling: 'Cooling', building: 'Building', land_grid: 'Land' };
const LAB_ROW = { gpu: 'GPU silicon', hbm: 'HBM memory', cpu: 'CPUs, memory', nvlink: 'NVLink switches', servers: 'Servers, OEM',
  network: 'Networking, optics', storage: 'Storage', power: 'Power gear', cooling: 'Cooling', building: 'Building', land_grid: 'Land, grid' };
const LAB_OPS = 1.73;                                 // operations $B per GW-year (ledger opex 2.5 − power 0.77)
const LAB_ELEC = { id: 'elec_usd_mwh', label: 'Electricity price', unit: '$/MWh', min: 30, max: 150, step: 1, default: 70,
  qty_per_gw: 1.25 * 8760 * 1000, qty_unit: 'MWh per GW-year (1.25 GW grid × 8,760 h)', mode: 'price' };
const LAB_TAGS = { R: 'reported', G: 'guided', P: 'press', A: 'analyst estimate', E: 'our estimate' };
const LAB_LIFE = {                                    // GPU useful life → who books it (company filings and calls, 2025–26); 1–2 = stress tests
  1: 'Extreme stress test: the GPUs bought again every year', 2: 'Stress test: a new Nvidia generation every year',
  3: 'Amazon, Microsoft and Alphabet’s books until 2020–21', 4: 'Nebius’s books until 2025',
  5: 'Amazon (cut from 6 in 2025) · Nebius from 2026', 6: 'Microsoft · Alphabet · CoreWeave (Meta books 5.5)' };
const LAB_LIFE_TIP = 'How many years the GPUs earn before they are bought again; GPU depreciation = hardware ÷ years. Booked today: Microsoft, Alphabet, CoreWeave 6 · Meta 5.5 · Amazon 5 · Nebius 5 (4 until 2025). 1–3 years test what happens if each yearly Nvidia generation makes the last one uneconomic.';
const LAB_CX_TIP = 'What 1 GW of IT costs to build. Moving it scales every block below by the same factor, so the mix stays; a price moved inside a block changes the sum. "Our GB300 build" puts both back: the research model’s build, the one behind the price ladder’s cost floor.';

/* ---------- the build: components → part values → total ---------- */
function labComps() {                                 // capex blocks in build order: compute.json components, else the base split
  if (LAB.comps) return LAB.comps;
  const D = LAB.D || {}, C = D.components && typeof D.components === 'object' && !Array.isArray(D.components) ? D.components : null;
  const M = D.components_meta || {}, order = C ? (Array.isArray(M.order) && M.order.length ? M.order : Object.keys(C)) : [];
  let out = C ? order.map(id => C[id]).filter(c => c && c.capex !== false && c.per_gw && labF(+c.per_gw.value_bn)) : [];
  out = out.map(c => Object.assign({ parts: [], sliders: [], prices: [], trends: [], players: [], notes: [] }, c,
    { kind: c.kind || (LAB_IDS.indexOf(c.id) >= 7 ? 'inf' : 'hw'), short: c.short || LAB_SHORT[c.id] || String(c.label || c.id).split(' ')[0] }));
  if (!out.length) out = LAB_CAPEX.map(([label, v, kind], i) => ({ id: LAB_IDS[i], label, kind, short: LAB_SHORT[LAB_IDS[i]], stub: true,
    per_gw: { value_bn: v, low_bn: v, high_bn: v }, parts: [], sliders: [], prices: [], trends: [], players: [], notes: [] }));
  LAB.comps = out;
  return out;
}
const labPx = s => (LAB.px[s.id] == null ? +s.default : LAB.px[s.id]);
function labVals(c, raw, nob) {                       // {P: part id → $B, t: block total} at the current slider prices × the Capex per GW factor (raw: without it)
  const P = {}, parts = c.parts || [], sl = c.sliders || [], f = (raw ? 1 : LAB.cx) * (nob ? 1 : labKf(c.kind));   // × the model base (nob: the lane's own numbers)
  if (!parts.length) return { P, t: (+((c.per_gw || {}).value_bn) || 0) * f };
  parts.forEach(p => { P[p.id] = +p.value_bn || 0; });
  sl.forEach(s => { if ((s.mode || 'price') === 'price' && P[s.part] != null && s.qty_per_gw) P[s.part] += (labPx(s) - s.default) * s.qty_per_gw / 1e9; });
  sl.forEach(s => {
    if (s.mode !== 'qty' || !s.default) return;
    const k = labPx(s) / s.default;
    (s.scales && s.scales.length ? s.scales : [s.part]).forEach(id => { if (P[id] != null) P[id] *= k; });
  });
  const tot = sl.find(s => s.mode === 'total' && P[s.part] != null && s.qty_per_gw);
  if (tot) P[tot.part] = labPx(tot) * tot.qty_per_gw / 1e9 - parts.reduce((a, p) => a + (p.id === tot.part ? 0 : P[p.id]), 0);
  Object.keys(P).forEach(k => { P[k] = Math.max(0, P[k]) * f; });
  return { P, t: parts.reduce((a, p) => a + P[p.id], 0) };
}
function labBuild(raw, nob) {                         // raw: before the Capex per GW factor; nob: also before the model base (the lanes' own blocks)
  const v = {};
  let C = 0, hw = 0;
  labComps().forEach(c => { const x = labVals(c, raw, nob); v[c.id] = x; C += x.t; if (c.kind === 'hw') hw += x.t; });
  return { C, hw, inf: C - hw, v };
}
function labBase() {                                  // per-kind factors that put the blocks, at their default prices, on the research model's
  const comps = labComps();                           // GB300 split (compute.json model.capex.GB300: hardware | shell + other); 1 without it
  if (LAB.base && LAB.base.comps === comps) return LAB.base;
  const g = (((LAB.D || {}).model || {}).capex || {}).GB300 || {}, px = LAB.px;
  LAB.px = {};
  let hw0 = 0, inf0 = 0;
  comps.forEach(c => { const t = labVals(c, true, true).t; if (c.kind === 'hw') hw0 += t; else inf0 += t; });
  LAB.px = px;
  const mh = +g.hw, mi = (+g.shell || 0) + (+g.other || 0), ok = labF(mh) && mh > 0 && mi > 0;
  LAB.base = { comps, hw0, inf0, mh: ok ? mh : hw0, mi: ok ? mi : inf0, hw: ok && hw0 > 0 ? mh / hw0 : 1, inf: ok && inf0 > 0 ? mi / inf0 : 1 };
  return LAB.base;
}
const labKf = kind => { const B = labBase(); return kind === 'hw' ? B.hw : B.inf; };
function labBaseNote() {                              // what the model base does to the blocks ('' when they already add up to it)
  const B = labBase(), bits = [];
  if (Math.abs(B.hw - 1) > 5e-4) bits.push(`hardware × ${B.hw.toFixed(3)} (${labB(B.hw0, 2)} → ${labB(B.mh, 2)})`);
  if (Math.abs(B.inf - 1) > 5e-4) bits.push(`building, power, land × ${B.inf.toFixed(3)} (${labB(B.inf0, 2)} → ${labB(B.mi, 2)})`);
  return bits.length ? `the research model’s build: ${bits.join(' · ')}` : '';
}
const labCxOn = () => Math.abs(LAB.cx - 1) > 5e-4;
const labCxNote = () => (labCxOn() ? `every block × ${LAB.cx.toFixed(2)} · the blocks alone: ${labB(labBuild(true).C)}`
  : labBaseNote() ? `${labBaseNote()} · slide to scale them all` : 'the sum of the blocks below · slide to scale them all');
function labCxChips() {                               // Capex presets per GW of IT (the neocloud model's range); our GB300 build = reset
  const vr = (((LAB.D || {}).model || {}).capex || {}).VR, v = vr && labF(+vr.hw) ? +vr.hw + (+vr.shell || 0) + (+vr.other || 0) : 50;
  const px = LAB.px; LAB.px = {}; const c0 = labBuild(true).C; LAB.px = px;           // the blocks at their default prices
  const b = (x, t, tip) => `<button type="button" class="lab-btn" data-lab-cx="${x}" data-tip="${labX(tip)}">${labX(t)}</button>`;
  return b(38, 'xAI Colossus 2 ~$38B', 'Modelled build cost of xAI’s Colossus 2: $37.8M per MW of IT, a mix of Hopper, GB200 and GB300 (2026)')
    + `<button type="button" class="lab-btn" data-lab-reset="all" data-tip="The blocks at their default prices: resets this scale and every block price">Our GB300 build ${labB(c0, 0)}</button>`
    + b(v, `Vera Rubin ${labB(v, 0)}`, 'Our Vera Rubin build per GW of IT: hardware plus building, power and land')
    + b(60, 'Nvidia top end $60B', 'The top of Nvidia’s own “$50–60B per gigawatt” all-in figure (2025); the model’s high case');
}
function labElec() {                                  // the electricity slider (compute.json components.electricity, else $70 × 1.25 GW × 8,760 h)
  const D = LAB.D || {}, e = D.components && D.components.electricity;
  const s = (e && (e.sliders || []).find(x => x.mode !== 'qty' && labF(+x.qty_per_gw) && labF(+x.default))) || LAB_ELEC;
  return { c: e && typeof e === 'object' ? e : null, s, v: labPx(s) * s.qty_per_gw / 1e9 };
}

function labEcon(s) {
  const C = s.c, hw = labF(s.hw) ? s.hw : C * 32 / 46, inf = C - hw, pre = Math.min(100, s.pre) / 100, pw = labF(s.pw) ? s.pw : 0.77;
  const debt = Math.max(0, Math.min(s.debt / 100, 1 - pre)), eq = Math.max(0, 1 - pre - debt);
  const dep = hw / s.life, bd = inf / 20, eb = s.p - pw - LAB_OPS, it = debt * C * s.r / 100;
  const pt = eb - dep - bd - it, tx = Math.max(0, pt * 0.21), net = pt - tx;
  const cfU = eb - Math.max(0, (eb - dep - bd) * 0.21);                 // after tax, before financing
  return { C, hw, life: s.life > 0 ? s.life : 6, pw, pre, debt, eq, dep, bd, eb, it, tx, net, cfU, own: eq * C, cash: s.p - pre * C / 5, capped: s.debt / 100 > 1 - pre + 1e-9 };
}
function labCash(e, T) {                              // cumulative after-tax cash before financing, [year, $B] to year T: the build at 0, after-tax
  const L = e.life, P = [[0, -e.C]], ts = [];          // cash each year, the GPUs bought again at the end of each life (two points: a drop)
  for (let y = 1; y <= T; y++) ts.push(y);
  for (let k = 1; k * L < T - 1e-9; k++) if (ts.indexOf(k * L) < 0) ts.push(k * L);
  let v = -e.C, t = 0;
  ts.sort((a, b) => a - b).forEach(x => {
    v += (x - t) * e.cfU; t = x; P.push([x, v]);
    if (x < T - 1e-9 && Math.abs(x / L - Math.round(x / L)) < 1e-9) { v -= e.hw; P.push([x, v]); }
  });
  return P;
}
function labPayback(e, T = 20) {                      // years until the cumulative cash, GPU re-buys counted, is back to $0; null = not within T
  if (!(e.cfU > 0)) return null;                      // (T = the 20-year building life)
  let v = -e.C, t = 0;
  for (let k = 1; t < T - 1e-9; k++) {
    const end = Math.min(k * e.life, T);
    if (v + (end - t) * e.cfU >= 0) return t - v / e.cfU;
    v += (end - t) * e.cfU - (end < T - 1e-9 ? e.hw : 0); t = end;
  }
  return null;
}
function labState() {                                 // the calculator's inputs with the build and power from the blocks
  const B = labBuild(), E = labElec();
  LAB.st.c = B.C;
  return { B, E, s: Object.assign({}, LAB.st, { c: B.C, hw: B.hw, pw: E.v }) };
}

/* ---------- drawing kit ---------- */
function labWf(rows, lo, hi, aria) {                // horizontal waterfall / range rows on one shared scale; rows with btn are buttons
  const span = (hi - lo) || 1, pos = v => (v - lo) / span * 100, act = rows.some(r => r.btn);
  return `<div class="lab-wf" role="${act ? 'group' : 'img'}" aria-label="${labX(aria)}">${rows.map(r => {
    const a = Math.min(r.a, r.b), b = Math.max(r.a, r.b);
    const inner = `<span class="lab-l">${labX(r.l)}</span><span class="lab-t"><i class="lab-bar ${r.k || ''}" style="left:${pos(a).toFixed(2)}%;width:${Math.max(0.8, pos(b) - pos(a)).toFixed(2)}%"></i></span><b class="lab-v">${labX(r.v)}</b>`;
    return r.btn ? `<button type="button" class="lab-r lab-rb${r.on ? ' on' : ''}" data-lab-open="${labX(r.btn)}" aria-expanded="${r.on ? 'true' : 'false'}" aria-controls="lab-dd" title="${labX(r.tip || 'Open the prices and players')}">${inner}</button>`
      : `<div class="lab-r">${inner}</div>`;
  }).join('')}</div>`;
}
function labU(v, unit) {                              // a slider value with its unit: $19/GB · $900 each · 3 per GPU
  const n = !labF(v) ? '—' : Math.abs(v) >= 1000 ? Math.round(v).toLocaleString('en-US') : String(+v.toFixed(2)), u = String(unit || '').trim();
  if (/^\$\s*\//.test(u)) return '$' + n + u.replace(/^\$\s*/, '');
  if (/^\$\s+/.test(u)) return '$' + n + ' ' + u.replace(/^\$\s*/, '');
  if (u === '$') return '$' + n;
  return n + (u ? ' ' + u : '');
}
const labQ = q => (q >= 1e9 ? (q / 1e9).toFixed(1) + 'B' : q >= 1e6 ? (q / 1e6).toFixed(q >= 1e8 ? 0 : 1) + 'M' : q >= 1e3 ? Math.round(q / 1e3) + 'k' : String(Math.round(q)));
const labUrl = u => (/^https?:\/\/[^\s"'<>]+$/i.test(String(u || '')) ? String(u) : '');
const labHost = u => { const m = /^https?:\/\/(?:www\.)?([^/?#]+)/i.exec(u || ''); return m ? m[1] : 'source'; };
const labTag = t => (t ? `<span class="lab-tag" title="${labX(LAB_TAGS[t] || 'tag')}">${labX(t)}</span>` : '');
const labSrc = u => (labUrl(u) ? `<a class="lab-src" href="${labX(labUrl(u))}" target="_blank" rel="noopener">${labX(labHost(u))} ↗</a>` : '');

function labStripHtml(B) {                            // one 100% bar: where each dollar of the build goes
  const C = B.C || 1;
  return `<div class="lab-strip" role="group" aria-label="Where each dollar of the build goes">${labComps().map(c => {
    const x = B.v[c.id].t, p = x / C * 100, tip = `${c.label}: ${labM(x)} · ${labPct(p)} of the build`;
    const inner = p >= 3.5 ? `<b>${labX(c.short)}</b><span>${labPct(p)}</span>` : '';
    const st = `flex-grow:${Math.max(0.01, p).toFixed(3)}`;
    const k = `${c.kind}${p < 9 ? ' sm' : ''}`;                // sm: label hidden on a phone
    return c.stub ? `<i class="lab-seg ${k}" style="${st}" title="${labX(tip)}">${inner}</i>`
      : `<button type="button" class="lab-seg ${k}${LAB.open === c.id ? ' on' : ''}" style="${st}" data-lab-open="${labX(c.id)}" aria-expanded="${LAB.open === c.id ? 'true' : 'false'}" aria-controls="lab-dd" title="${labX(tip)}" aria-label="${labX(tip)}">${inner}</button>`;
  }).join('')}</div>`;
}

function labCurve(e, base) {                         // cumulative after-tax cash, years 0–6: yours vs the 2025 lease price; a drop = GPUs bought again
  const a = labCash(e, 6), b = labCash(base, 6), end = P => P[P.length - 1][1], n = a.filter((p, i) => i && p[0] === a[i - 1][0]).length;
  const all = a.concat(b).map(p => p[1]).concat([0]), lo = Math.min(...all), hi = Math.max(...all), W = 560, H = 150, L = 46, R = 92, T = 8, B = 22;
  const x = i => L + i * (W - L - R) / 6, y = v => T + (hi - v) / ((hi - lo) || 1) * (H - T - B);
  const pts = arr => arr.map(([i, v]) => `${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(' ');
  return `<svg class="lab-svg" viewBox="0 0 ${W} ${H}" role="img" aria-label="Cumulative cash per GW over six years${n ? `, the GPUs bought again every ${e.life} year${e.life > 1 ? 's' : ''}` : ''}: your inputs end at ${labB(end(a))}, the 2025 lease price ends at ${labB(end(b))}.">
    <line x1="${L}" x2="${W - R}" y1="${y(0)}" y2="${y(0)}" class="lab-zero"/>
    <text x="${L - 6}" y="${y(0) + 4}" class="lab-ax" text-anchor="end">$0</text>
    <text x="${L - 6}" y="${y(lo) + 4}" class="lab-ax" text-anchor="end">${labB(lo, 0)}</text>
    ${[0, 1, 2, 3, 4, 5, 6].map(i => `<text x="${x(i)}" y="${H - 6}" class="lab-ax" text-anchor="middle">Yr ${i}</text>`).join('')}
    <polyline points="${pts(b)}" class="lab-ln2"/><polyline points="${pts(a)}" class="lab-ln"/>
    ${a.map(([i, v]) => `<circle cx="${x(i).toFixed(1)}" cy="${y(v).toFixed(1)}" r="3" class="lab-dot"/>`).join('')}
    <text x="${x(6) + 6}" y="${y(end(a)) + 4}" class="lab-lbl">${labB(end(a), 0)}</text>
    <text x="${x(6) + 6}" y="${y(end(b)) + 4}" class="lab-lbl2">${labB(end(b), 0)} (2025)</text></svg>`;
}

/* ---------- the calculator ---------- */
function labCalcHtml() {
  const s = LAB.st, E = labElec(), sl = (k, lab, min, max, step, fmt) => `<label class="lab-sl"><span>${lab}</span><input type="range" data-lab="${k}" min="${min}" max="${max}" step="${step}" value="${s[k]}"><b data-lab-o="${k}">${fmt(s[k])}</b></label>`;
  s.c = labBuild().C;
  return `<h4 class="aic-h4">Build 1 GW yourself <span class="muted">— move the sliders; same maths as the PDF and the Excel model</span></h4>
  <div class="lab-ctl">
    ${sl('p', 'Lease price per GW-year', 8, 50, 1, v => '$' + v + 'B')}
    <label class="lab-sl"><span data-tip="${labX(LAB_CX_TIP)}">Capex per GW</span><input type="range" data-lab="c" min="20" max="80" step="0.5" value="${s.c}" aria-label="Capex per GW"><b data-lab-o="c">${labB(s.c)}</b><small class="lab-q" data-lab-cq>${labX(labCxNote())}</small></label>
    ${sl('pre', 'Prepaid by customers, % capex', 0, 100, 5, v => v + '%')}
    ${sl('debt', 'Debt, % of capex', 0, 100, 5, v => v + '%')}
    ${sl('r', 'Interest rate', 3, 12, 0.1, v => (+v).toFixed(1) + '%')}
    <label class="lab-sl"><span data-tip="${labX(LAB_LIFE_TIP)}">GPU useful life</span><select data-lab="life">${[1, 2, 3, 4, 5, 6].map(v => `<option${v === s.life ? ' selected' : ''}>${v}</option>`).join('')}</select><b>years</b><small class="lab-q" data-lab-lq>${labX(LAB_LIFE[s.life] || '')}</small></label>
    ${labPxSl(E.s, 'Electricity, $ per MWh', true)}
  </div>
  <div class="lab-pre"><span class="muted">Rate:</span>${[[4, 'Nebius ~4%'], [6, 'IG loan 6%'], [7.9, 'CoreWeave 7.9%'], [9, 'non-IG 9%']].map(([v, t]) => `<button type="button" class="lab-btn" data-lab-rate="${v}">${t}</button>`).join('')}
    <span class="muted">Funding:</span>${[[0, 70, 'Borrow-heavy (CoreWeave-style)'], [60, 30, 'IREN new deal (90% of GPU cost prepaid)'], [100, 0, 'Fully prepaid (Nebius Q3 wins)']].map(([pr, d, t]) => `<button type="button" class="lab-btn" data-lab-fund="${pr},${d}">${t}</button>`).join('')}</div>
  <div class="lab-pre"><span class="muted">Capex per GW:</span>${labCxChips()}</div>
  <div id="lab-out"></div><section id="lab-dd" class="lab-dd" aria-label="Block details" hidden></section><div id="lab-out2"></div>`;
}
function labPxSl(s, label, plain) {                   // one unit-price slider (data-lab-px); plain = no "→ part" line
  const v = labPx(s), q = !plain && s.qty_per_gw ? `<small class="lab-q" data-lab-pxq="${labX(s.id)}">${labX(labPxQ(s))}</small>` : '';
  return `<label class="lab-sl lab-px"><span>${labX(label || s.label)}</span><input type="range" data-lab-px="${labX(s.id)}" min="${+s.min}" max="${+s.max}" step="${+s.step || 1}" value="${v}" aria-label="${labX(label || s.label)}"><b data-lab-pxo="${labX(s.id)}">${labX(labU(v, s.unit))}</b>${q}</label>`;
}
function labPxQ(s) {                                  // the slider's worked number, e.g. "× 476k NICs per GW → $0.86B" (then × the Capex per GW factor)
  const c = labComps().find(x => (x.sliders || []).indexOf(s) >= 0);
  if (!c) return '';
  const V = labVals(c, true, true), part = (c.parts || []).find(p => p.id === s.part), k = LAB.cx * labKf(c.kind);   // the lane's own maths, then × the build factors
  const sc = v => (Math.abs(k - 1) > 5e-4 ? ` · × ${k.toFixed(2)} build → ${labM(v * k)}` : '');
  if (s.mode === 'qty') return `scales ${(s.scales || [s.part]).length} part${(s.scales || [s.part]).length > 1 ? 's' : ''} → block ${labM(V.t)}${sc(V.t)}`;
  if (s.mode === 'total') return `× ${labQ(s.qty_per_gw)} ${s.qty_unit || 'per GW'} = block ${labM(V.t)}${sc(V.t)}`;
  const inside = (c.sliders || []).some(x => x.mode === 'total') ? ', inside the block price' : '';
  return `× ${labQ(s.qty_per_gw)} ${s.qty_unit || 'per GW'} → ${part ? labM(V.P[part.id]) : ''}${inside}${part ? sc(V.P[part.id]) : ''}`;
}

function labOutHtml() {
  const { B, E, s } = labState(), e = labEcon(s), t = (k, v, sub) => `<div class="aic-tile"><span class="aic-tk">${k}</span><b class="aic-tv">${v}</b>${sub ? `<span class="aic-ts">${sub}</span>` : ''}</div>`;
  const P = s.p || 1, eId = E.c ? 'electricity' : null, yl = `${e.life} yr${e.life > 1 ? 's' : ''}`, pb = labPayback(e);
  const st = [['Lease revenue', s.p], [`Power (${labU(labPx(E.s), E.s.unit)})`, -e.pw, eId], ['Operations', -LAB_OPS], [`GPU depreciation, ${yl}`, -e.dep], ['Building depreciation', -e.bd], ['Interest', -e.it], ['Tax (21%)', -e.tx]];
  let run = 0;
  const rows = st.map(([l, v, btn], i) => { const a = i ? run : 0, b = i ? run + v : v; run = b; return { l, a, b, v: labVP(v, v / P * 100), k: i ? 'neg' : 'pos', btn, on: btn && LAB.open === btn, tip: 'Electricity prices and sources' }; });
  rows.push({ l: 'Net profit', a: 0, b: e.net, v: labVP(e.net, e.net / P * 100), k: e.net >= 0 ? 'net' : 'neg' });
  let c = 0;
  const cap = labComps().map(x => { const w = B.v[x.id].t, r = { l: LAB_ROW[x.id] || x.label, a: c, b: c + w, v: labVP(w, w / (B.C || 1) * 100), k: x.kind, btn: x.stub ? null : x.id, on: LAB.open === x.id }; c += w; return r; });
  cap.push({ l: 'Total per GW', a: 0, b: e.C, v: labVP(e.C, 100), k: 'tot' });
  const roe = e.own > 0.05 ? Math.round(e.net / e.own * 100) + '%' : 'no own money in';
  const hwp = B.C ? Math.round(B.hw / B.C * 100) : 70;
  return `<div class="aic-tiles">
      ${t('EBITDA / yr', labB(e.eb), 'lease − power − operations')}
      ${t('Interest / yr', labB(e.it), `${Math.round(e.debt * 100)}% debt × ${s.r.toFixed(1)}%${e.capped ? ' (capped by prepayment)' : ''}`)}
      ${t('Net profit / yr', labB(e.net), 'after depreciation and 21% tax')}
      ${t('Your own money', labB(e.own), `${Math.round(e.pre * 100)}% prepaid · ${Math.round(e.debt * 100)}% debt`)}
      ${t('Return on it', roe, 'net profit ÷ own money')}
      ${t('Cash collected / yr', labB(e.cash), e.pre ? 'prepaid rent drawn down over 5 yrs' : 'full lease, nothing prepaid')}
      ${t('Payback', pb != null ? pb.toFixed(1) + ' yrs' : 'never', pb == null ? (e.cfU > 0 ? `GPUs bought again every ${yl} eat the cash` : 'after-tax cash is negative') : pb > e.life ? `GPUs bought again every ${yl} on the way` : 'capex ÷ after-tax cash a year')}</div>
    <div class="lab-three">
      <div><p class="aic-cap"><b>Each lease year, per GW</b> <span class="muted">· % of lease revenue</span></p>${labWf(rows, Math.min(0, e.net), Math.max(s.p, 1), 'Yearly money chain per GW from lease revenue to net profit')}</div>
      <div><p class="aic-cap"><b>What it costs to build 1 GW</b> <span class="muted">· % of the build · tap a block</span></p>${labWf(cap, 0, e.C, `Capex build-up per GW: IT hardware ${hwp} percent, infrastructure ${100 - hwp} percent`)}</div>
      <div><p class="aic-cap"><b>Cumulative cash, after tax</b> <span class="muted">· solid = yours · dashed = 2025 price${e.life < 6 ? ` · drops = GPUs bought again every ${yl}` : ''}</span></p>${labCurve(e, labEcon(Object.assign({}, s, { p: 9.7 })))}</div>
    </div>
    <p class="aic-cap lab-sc"><b>Where each dollar of the build goes</b> <span class="muted">· ${labB(B.C)} per GW of IT</span></p>${labStripHtml(B)}`;
}
function labOut2Html() {                              // static: painted once, so the fold keeps its open state while sliders move
  return `<details class="cv-more lab-how"><summary>How the calculator works</summary><div class="cv-more-b">
    <p>Interest is charged on the full loan every year (real loans pay down, so this is conservative). Prepayment is rent paid early: it replaces borrowing, but the cash you collect each year falls by the same amount. Customers who prepay usually push the price down.</p>
    <p>Cumulative cash is after tax and before financing: minus the build at year 0, plus each year's after-tax cash. The dashed line runs the same build at the 2025 lease price ($9.7B per GW-year).</p>
    <p>GPU useful life is how many years the GPUs earn before they are bought again; GPU depreciation is the hardware cost ÷ those years. Companies book 5–6 years today (Microsoft, Alphabet and CoreWeave 6, Meta 5.5, Amazon 5); 1–3 years tests what happens if each yearly Nvidia generation makes the last one uneconomic. With a life under six years the cash curve buys the GPUs again at the end of each life, and payback counts those purchases (looking up to the building's 20 years).</p>
    <p>Capex per GW scales every block by the same factor, so the mix stays the same. A price moved inside a block changes the sum on top of that; "Our GB300 build" puts both back.</p></div></details>`;
}

/* ---------- drill-down: one block ---------- */
function labComp(id) {
  if (id === 'electricity') { const E = labElec(); return E.c ? Object.assign({ parts: [], prices: [], trends: [], players: [], notes: [] }, E.c, { id, sliders: [E.s], opex: true }) : null; }
  return labComps().find(c => c.id === id && !c.stub) || null;
}
function labDdLive(id) {                              // the numbers that move with the sliders: header + sub-waterfall
  const c = labComp(id);
  if (!c) return '';
  if (c.opex) {
    const E = labElec(), P = LAB.st.p || 1;
    return `<p class="lab-dd-n"><b>${labM(E.v)} a year</b> · ${labPct(E.v / P * 100)} of lease revenue · ${labX(labU(labPx(E.s), E.s.unit))} × ${labQ(E.s.qty_per_gw)} ${labX(E.s.qty_unit || 'MWh per GW-year')}</p>`;
  }
  const B = labBuild(), V = B.v[c.id], pg = c.per_gw || {};
  const rng = labF(pg.low_bn) && labF(pg.high_bn) && pg.high_bn > pg.low_bn ? ` · research range ${labM(pg.low_bn)}–${labM(pg.high_bn)}` : '';
  let run = 0;
  const rows = (c.parts || []).map(p => { const v = V.P[p.id] || 0, r = { l: p.label, a: run, b: run + v, v: labVP(v, v / (V.t || 1) * 100), k: c.kind }; run += v; return r; });
  if (rows.length) rows.push({ l: `${c.short} total`, a: 0, b: V.t, v: labVP(V.t, 100), k: 'tot' });
  const kb = labKf(c.kind), sc = (labCxOn() ? ` · every block × ${LAB.cx.toFixed(2)} (Capex per GW)` : '')
    + (Math.abs(kb - 1) > 5e-4 ? ` · × ${kb.toFixed(3)} to the research model’s build` : '');
  return `<p class="lab-dd-n"><b>${labM(V.t)} per GW</b> · ${labPct(V.t / (B.C || 1) * 100)} of the build${sc}${rng} ${labTag(pg.tag)}</p>
    ${rows.length > 2 ? `<p class="aic-cap"><b>Parts</b> <span class="muted">· $ per GW · % of this block</span></p>${labWf(rows, 0, V.t || 1, `${c.label}: parts per GW`)}` : ''}`;
}
function labYr(d) {                                   // "2026", "2026-04", "2026-Q2", "2026-04-01" → fractional year
  const m = /((?:19|20)\d\d)(?:-(?:(\d\d)|Q([1-4])|H([12])))?/.exec(String(d || ''));
  if (!m) return null;
  return +m[1] + (m[2] ? (+m[2] - 0.5) / 12 : m[3] ? (+m[3] * 3 - 1.5) / 12 : m[4] ? (+m[4] * 6 - 3) / 12 : 0.5);
}
function labSpark(t) {                                // trend sparkline: first → last, % change
  const P = (t.points || []).filter(p => Array.isArray(p) && labF(+p[1])).map(p => [String(p[0]), +p[1], labYr(p[0])]);
  if (P.length < 2) return '';
  const W = 260, H = 64, L = 8, R = 8, T = 16, Bm = 14, xs = P.map((p, i) => (p[2] == null ? i : p[2]));
  const x0 = Math.min(...xs), x1 = Math.max(...xs), v = P.map(p => p[1]), lo = Math.min(...v), hi = Math.max(...v);
  const x = i => L + (xs[i] - x0) / ((x1 - x0) || 1) * (W - L - R), y = val => T + (hi - val) / ((hi - lo) || 1) * (H - T - Bm);
  const f = P[0], l = P[P.length - 1], ch = f[1] ? (l[1] / f[1] - 1) * 100 : null, u = t.unit || '';
  const fv = val => labX(labU(val, /\$/.test(u) ? u : ''));
  return `<figure class="lab-tr"><figcaption><b>${labX(t.label)}</b> <span class="muted">${labX(u)}</span>${ch == null ? '' : ` <b class="lab-ch">${ch >= 0 ? '▲' : '▼'} ${labPct(ch)}</b>`} <span class="muted">${labX(f[0])} → ${labX(l[0])}</span> ${labTag(t.tag)} ${labSrc(t.src)}</figcaption>
    <svg class="lab-sp" viewBox="0 0 ${W} ${H}" role="img" aria-label="${labX(`${t.label}: ${f[1]} in ${f[0]} to ${l[1]} in ${l[0]}`)}">
      <polyline points="${P.map((p, i) => `${x(i).toFixed(1)},${y(p[1]).toFixed(1)}`).join(' ')}" class="lab-ln"/>
      ${P.map((p, i) => `<circle cx="${x(i).toFixed(1)}" cy="${y(p[1]).toFixed(1)}" r="2.6" class="lab-dot"><title>${labX(`${p[0]}: ${p[1]}`)}</title></circle>`).join('')}
      <text x="${x(0).toFixed(1)}" y="${(y(f[1]) - 5).toFixed(1)}" class="lab-lbl2" text-anchor="start">${fv(f[1])}</text>
      <text x="${x(P.length - 1).toFixed(1)}" y="${(y(l[1]) - 5).toFixed(1)}" class="lab-lbl" text-anchor="end">${fv(l[1])}</text>
      <text x="${L}" y="${H - 2}" class="lab-ax" text-anchor="start">${labX(f[0])}</text><text x="${W - R}" y="${H - 2}" class="lab-ax" text-anchor="end">${labX(l[0])}</text></svg>
    ${t.note ? `<p class="lab-tn" title="${labX(t.note)}">${labX(t.note)}</p>` : ''}</figure>`;
}
function labPricesHtml(c) {
  const R = (c.prices || []).filter(p => p && p.item && p.date && p.tag);
  if (!R.length) return '';
  return `<p class="aic-cap"><b>Prices</b> <span class="muted">· dated and sourced · R reported · G guided · P press · A analyst · E estimate</span></p>
    <div class="lab-scroll"><table class="lab-tbl lab-pt"><thead><tr><th>Item</th><th>Value</th><th>Date</th><th>Tag</th><th>Source</th></tr></thead><tbody>
    ${R.map(p => `<tr><td><span class="lab-it" data-tip="${labX(p.note ? `${p.item} — ${p.note}` : p.item)}">${labX(p.item)}${p.note ? ` <small class="lab-nt">${labX(p.note)}</small>` : ''}</span></td><td><b>${labX(p.value)}</b></td><td class="lab-nw">${labX(p.date)}</td><td>${labTag(p.tag)}</td><td>${labSrc(p.src) || '<span class="muted">—</span>'}</td></tr>`).join('')}
    </tbody></table></div>`;
}
const LAB_PCOLS = [['name', 'Company'], ['sym', 'Ticker'], ['role', 'Role / share'], ['mcap', 'Market cap'], ['r_1m', '1M'], ['r_3m', '3M'], ['from_52w_high', 'From 52w high'], ['fwd_pe', 'Fwd P/E']];
function labPlayersHtml(c) {
  const R = (c.players || []).filter(p => p && (p.name || p.sym));
  if (!R.length) return '';
  const lv = (p, k) => { const L = p.live || {}; return k === 'mcap' ? L.mcap_b : L[k]; };
  const k = LAB.sort.k, d = LAB.sort.d;
  const rows = R.slice().sort((a, b) => {
    if (k === 'name' || k === 'sym' || k === 'role') return String(a[k] || '').localeCompare(String(b[k] || '')) * d;
    const x = lv(a, k), y = lv(b, k);
    return (labF(x) ? 0 : 1) - (labF(y) ? 0 : 1) || (labF(x) && labF(y) ? (x - y) * d : 0);
  });
  const mx = Math.max(1, ...R.map(p => lv(p, 'mcap')).filter(labF));
  const ax = key => Math.max(10, ...R.map(p => Math.abs(lv(p, key))).filter(labF));
  const A = { r_1m: ax('r_1m'), r_3m: ax('r_3m'), from_52w_high: ax('from_52w_high') };
  const cap = v => (!labF(v) ? '—' : v >= 1000 ? '$' + (v / 1000).toFixed(2) + 'T' : v >= 10 ? '$' + v.toFixed(0) + 'B' : '$' + v.toFixed(1) + 'B');
  const div = (v, key) => {
    if (!labF(v)) return '<span class="muted">—</span>';
    const w = Math.min(50, Math.abs(v) / A[key] * 50);
    return `<span class="lab-db"><i class="${v < 0 ? 'neg' : 'pos'}" style="${v < 0 ? `right:50%` : `left:50%`};width:${w.toFixed(1)}%"></i></span><b class="lab-nv">${(v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v).toFixed(0)}%</b>`;
  };
  const head = LAB_PCOLS.map(([key, t]) => `<th><button type="button" class="lab-sort${k === key ? ' on' : ''}" data-lab-sort="${key}" aria-label="Sort by ${labX(t)}">${labX(t)}${k === key ? (d < 0 ? ' ▾' : ' ▴') : ''}</button></th>`).join('');
  const body = rows.map(p => {
    const sym = p.sym || p.ticker || '', name = labX(p.name || sym);
    const nm = p.in_universe && sym ? `<a class="lab-co" href="#company=${encodeURIComponent(sym)}" data-cvgo="${labX(sym)}" title="${labX('Open ' + (p.name || sym))}">${name}</a>` : `<span title="Not in the cockpit's universe">${name}</span>`;
    const m = lv(p, 'mcap'), pe = lv(p, 'fwd_pe');
    return `<tr><td class="lab-nm">${nm}</td><td class="lab-nw">${labX(sym)}</td><td class="lab-rl"><span title="${labX(p.role || '')}">${labX(p.role || '')}</span>${p.share ? ` <b class="lab-sh">${labX(p.share)}</b>` : ''}</td>
      <td class="lab-cell">${labF(m) ? `<span class="lab-cb"><i style="width:${Math.max(2, m / mx * 100).toFixed(1)}%"></i></span>` : ''}<b class="lab-nv">${cap(m)}</b></td>
      <td class="lab-cell">${div(lv(p, 'r_1m'), 'r_1m')}</td><td class="lab-cell">${div(lv(p, 'r_3m'), 'r_3m')}</td><td class="lab-cell">${div(lv(p, 'from_52w_high'), 'from_52w_high')}</td>
      <td class="lab-nw">${labF(pe) && pe > 0 ? pe.toFixed(1) : '<span class="muted">—</span>'}</td></tr>`;
  }).join('');
  return `<p class="aic-cap"><b>Key listed players</b> <span class="muted">· TradingView market data${(LAB.D && LAB.D.prices_as_of) ? ', ' + labX(LAB.D.prices_as_of) : ''} · click a name to open it</span></p>
    <div class="lab-scroll"><table class="lab-tbl lab-pl"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`;
}
function labGpuMini(G) {                              // the GPU block also lists per-GPU prices (compute.json gpu_prices): compact and folded,
  const t = labGpuTable((G && G.rows) || [], true);    // since the GPU prices sub-page carries the full table
  return t ? `<details class="cv-more lab-how"><summary>Price per GPU <span class="cv-more-s">— ${labGpuOk(G.rows).length} GPUs, system price ÷ GPUs, 2026 · ${labX((G && G.as_of) || '')} · the full table is on GPU prices</span></summary>${t}</details>` : '';
}
function labDdHtml(id) {
  const c = labComp(id);
  if (!c) return '';
  const sl = (c.sliders || []).filter(s => s && labF(+s.min) && labF(+s.max) && labF(+s.default));
  const how = [];
  if (c.per_gw && c.per_gw.math) how.push(`<li>${labX(c.per_gw.math)}</li>`);
  if (c.per_year && c.per_year.math) how.push(`<li>${labX(c.per_year.math)}</li>`);
  (c.parts || []).forEach(p => { if (p.math) how.push(`<li><b>${labX(p.label)}</b>: ${labX(p.math)} ${labTag(p.tag)}</li>`); });
  Object.keys(c.extra || {}).forEach(k => { const x = c.extra[k] || {}; const t = [x.math, x.note].filter(Boolean).join(' '); if (t) how.push(`<li><b>${labX(String(x.title || k).replace(/^./, m => m.toUpperCase()))}</b>: ${labX(t)} ${labTag(x.tag)}</li>`); });
  const notes = (c.notes || []).filter(Boolean);
  const trends = (c.trends || (c.trend ? [c.trend] : [])).map(labSpark).filter(Boolean);
  return `<div class="lab-dd-h"><h5 class="lab-dd-t">${labX(c.label)}</h5><button type="button" class="lab-x" data-lab-close aria-label="Close ${labX(c.label)} details">×</button></div>
    <div id="lab-dd-live">${labDdLive(id)}</div>
    ${sl.length ? `<p class="aic-cap"><b>Move a price</b> <span class="muted">· the block, the build and the whole calculator follow</span> <button type="button" class="lab-btn" data-lab-reset>Reset prices</button></p><div class="lab-ctl lab-dd-sl">${sl.map(s => labPxSl(s, '', !!c.opex)).join('')}</div>` : ''}
    ${trends.length ? `<div class="lab-trs">${trends.join('')}</div>` : ''}
    ${id === 'gpu' ? labGpuMini((LAB.D || {}).gpu_prices) : ''}
    ${labPricesHtml(c)}
    <div id="lab-dd-pl">${labPlayersHtml(c)}</div>
    ${notes.length ? `<ul class="lab-notes">${notes.map(n => `<li>${labX(n)}</li>`).join('')}</ul>` : ''}
    ${how.length ? `<details class="lab-fold"><summary>How it adds up</summary><ul class="lab-notes">${how.join('')}</ul></details>` : ''}`;
}

/* ---------- GPU prices and hyperscaler cards: one table each, numbers on inline bars ---------- */
const LAB_GCOLS = [['name', 'GPU'], ['maker', 'Maker'], ['year', 'Year'], ['tdp', 'Power'], ['mem', 'Memory'], ['lo', 'Price per GPU'], ['rent', 'Rent / hr'], ['tag', 'Tag'], ['basis', 'How it is measured']];
const LAB_GTIP = { tdp: 'Board power per GPU, watts', lo: 'Purchase price per GPU, 2026: system price ÷ GPUs. The bar runs from $0 to the dearest GPU in the table',
  rent: 'On-demand rent per GPU-hour, Nov-2026 quotes', tag: 'P press · A analyst · E estimate', basis: 'How the per-GPU price was worked out (hover a cell for all of it)' };
function labGpuOk(R) { return (R || []).filter(r => r && r.name && labF(+r.lo) && labF(+r.hi)); }
function labGpuTable(R0, compact) {                  // compact: the drill-down's short version, no sorting
  const R = labGpuOk(R0);
  if (!R.length) return '';
  const s = compact ? null : LAB.gsort;
  const rentN = r => { const m = /\d+(?:\.\d+)?/.exec(String(r.rent || '')); return m ? +m[0] : null; };
  const val = (r, k) => (k === 'lo' ? +r.lo : k === 'year' ? +r.year : k === 'tdp' ? (labF(+r.tdp) && +r.tdp > 0 ? +r.tdp : null) : k === 'rent' ? rentN(r) : String(r[k] || ''));
  const rows = s ? R.slice().sort((a, b) => {
    const x = val(a, s.k), y = val(b, s.k), nx = x == null || x === '' || (typeof x === 'number' && !labF(x)), ny = y == null || y === '' || (typeof y === 'number' && !labF(y));
    if (nx || ny) return nx === ny ? 0 : nx ? 1 : -1;
    return (typeof x === 'number' ? x - y : String(x).localeCompare(String(y))) * s.d;
  }) : R;
  const max = Math.max(20, Math.ceil(Math.max(...R.map(r => +r.hi)) / 20) * 20), P = v => Math.max(0, Math.min(100, v / max * 100));
  const cols = compact ? LAB_GCOLS.filter(c => ['name', 'maker', 'lo', 'mem', 'rent', 'tag'].indexOf(c[0]) >= 0) : LAB_GCOLS;
  const th = cols.map(([k, t]) => {
    const tip = LAB_GTIP[k] ? ` data-tip="${labX(LAB_GTIP[k])}"` : '';
    if (compact || k === 'basis') return `<th${tip}>${labX(t)}</th>`;
    const on = s && s.k === k;
    return `<th${tip}><button type="button" class="lab-sort${on ? ' on' : ''}" data-lab-gsort="${k}" aria-label="Sort by ${labX(t)}">${labX(t)}${on ? (s.d < 0 ? ' ▾' : ' ▴') : ''}</button></th>`;
  }).join('');
  const cell = (r, k) => {
    if (k === 'lo') {
      const a = P(+r.lo), w = Math.max(1.5, P(+r.hi) - a), kind = r.maker === 'AMD' ? 'amd' : r.tag === 'E' ? 'est' : 'hw';
      return `<td class="lab-gr"><span class="lab-gt"><i class="lab-gb ${kind}" style="left:${a.toFixed(1)}%;width:${w.toFixed(1)}%"></i></span><b class="lab-nv">$${labX(r.lo)}–${labX(r.hi)}k</b></td>`;
    }
    if (k === 'name') return `<td class="lab-gn"${/GB300/.test(r.name) ? ' data-tip="The GPU behind the per-GW figures"' : ''}>${labX(r.name)}</td>`;
    if (k === 'tdp') return `<td class="lab-nw">${labF(+r.tdp) && +r.tdp > 0 ? labX(r.tdp) + ' W' : '—'}</td>`;
    if (k === 'tag') return `<td>${labTag(r.tag) || '—'}</td>`;
    if (k === 'basis') return `<td class="lab-gbas"><span class="lab-1l"${r.basis ? ` data-tip="${labX(r.basis)}"` : ''}>${labX(r.basis || '—')}</span></td>`;
    return `<td class="lab-nw">${labX(r[k] == null || r[k] === '' ? '—' : r[k])}</td>`;
  };
  return `<div class="lab-scroll"><table class="lab-tbl lab-gpt${compact ? ' lab-gc' : ''}"><thead><tr>${th}</tr></thead><tbody>${rows.map(r => `<tr${/GB300/.test(r.name) ? ' class="lab-gkey"' : ''}>${cols.map(c => cell(r, c[0])).join('')}</tr>`).join('')}</tbody></table></div>`;
}
function labGpuHtml(G, o) {                           // GPU prices sub-page: three tiles, ONE table with inline range bars, the method folded
  const R = labGpuOk(G && G.rows);
  if (!R.length) return '';
  LAB.G = G;
  const per = o && labF(+o.perMw) && +o.perMw > 0 ? Math.round(+o.perMw) : 476;
  const g = R.find(r => /GB300/.test(r.name)), gw = g ? `$${(g.lo * per / 1000).toFixed(0)}–${(g.hi * per / 1000).toFixed(0)}B` : '—';
  const t = (k, v, sub) => `<div class="aic-tile"><span class="aic-tk">${k}</span><b class="aic-tv">${v}</b><span class="aic-ts">${sub}</span></div>`;
  return `<h4 class="aic-h4">What a GPU costs <span class="muted">— purchase price per GPU, 2026 · ${labX(G.as_of || '')} · click a column to sort</span></h4>
    <div class="aic-tiles aic-kpis">${t('GB300s per GW of IT', `~${per}k`, '2.1 kW each, all-in')}${t('GPU systems per GW', gw, `${per}k × the GB300 price range`)}${t('SpaceX S-1 ratio', '110k = 220 MW', '≈ 2 kW per GPU')}</div>
    <div id="lab-gpu-t">${labGpuTable(R, false)}</div>
    <details class="cv-more lab-how"><summary>How the prices are measured</summary><div class="cv-more-b"><p>${labX(G.note || '')}</p><p>Tags: P press, A analyst, E estimate. Rent = Nov-2026 on-demand quotes. The GB300 row (bold) is the GPU behind the per-GW figures.</p></div></details>`;
}

const LAB_HSYM = { Amazon: 'AMZN', Alphabet: 'GOOGL', Microsoft: 'MSFT', Meta: 'META', Oracle: 'ORCL' };
function labHyperHtml(H, o) {                         // Who pays sub-page: four tiles, ONE table (capex per year · backlog · cover), notes folded
  const C = ((H && H.capex) || []).filter(x => x && x.co && Array.isArray(x.v) && x.v.length && x.v.every(v => v != null && labF(+v)));
  if (!C.length) return '';
  const K = ((H && H.backlog) || []).filter(x => x && x.co && labF(+x.v));
  const me = (o && o.me) || '', nY = Math.max(...C.map(x => x.v.length));
  const yrs = (Array.isArray(H.years) && H.years.length >= nY ? H.years : ['2024', '2025', '2026']).slice(-nY);
  const last = x => +x.v[x.v.length - 1];
  const tot = C.reduce((a, x) => a + last(x), 0), bl = K.reduce((a, x) => a + +x.v, 0);
  const byCo = { Microsoft: 'Microsoft', Oracle: 'Oracle', AWS: 'Amazon', 'Google Cloud': 'Alphabet' };
  const cmax = Math.max(1, ...C.map(x => Math.max(...x.v.map(Number)))), bmax = Math.max(1, ...K.map(x => +x.v));
  const bar = (v, mx, k) => `<span class="lab-cb${k ? ' ' + k : ''}"><i style="width:${Math.max(2, v / mx * 100).toFixed(1)}%"></i></span>`;
  const t = (k, v, sub) => `<div class="aic-tile"><span class="aic-tk">${k}</span><b class="aic-tv">${v}</b><span class="aic-ts">${sub}</span></div>`;
  const head = `<tr><th>Company</th>${yrs.map(y => `<th data-tip="Capital spending, ${labX(y)} (tag: R reported · G guided · E estimate)">Capex ${labX(y)}</th>`).join('')}<th data-tip="Contracted revenue not yet booked, latest report">Backlog</th><th data-tip="Latest backlog ÷ ${labX(yrs[yrs.length - 1])} capex">Backlog ÷ capex</th><th>How it is measured</th></tr>`;
  const rows = C.map(x => {
    const k = K.find(b => (byCo[b.co] || b.co) === x.co), tags = String(x.tag || '').split(',').map(z => z.trim()), sym = LAB_HSYM[x.co];
    const name = sym ? `<a class="lab-co" href="#company=${encodeURIComponent(sym)}" data-cvgo="${labX(sym)}" title="${labX('Open ' + x.co + ' on AI compute')}">${labX(x.co)}</a>` : labX(x.co);
    const caps = x.v.map((v, i) => `<td class="lab-cell">${bar(+v, cmax)}<b class="lab-nv">${labB(+v, 0)}</b> ${labTag(tags[i])}</td>`).join('') + '<td></td>'.repeat(nY - x.v.length);
    const blc = k ? `<td class="lab-cell" data-tip="${labX(`${k.co} ${k.what || 'backlog'}, ${k.asof || ''}${k.prev ? `; was ${k.prev}` : ''}`)}">${bar(+k.v, bmax, 'bl')}<b class="lab-nv">${labB(+k.v, 0)}</b> <small class="muted">${labX(k.co !== x.co ? k.co + ' · ' : '')}${labX(k.asof || '')}</small></td>` : '<td class="muted">—</td>';
    const cov = k && last(x) > 0 ? `<b class="lab-nv">${(+k.v / last(x)).toFixed(1)}×</b>` : '<span class="muted">—</span>';
    return `<tr${me && x.co === me ? ' class="lab-me"' : ''}><td class="lab-hn">${name}</td>${caps}${blc}<td class="lab-nw">${cov}</td><td class="lab-gbas"><span class="lab-1l"${x.note ? ` data-tip="${labX(x.note)}"` : ''}>${labX(x.note || '—')}</span></td></tr>`;
  }).join('');
  return `<h4 class="aic-h4">Who pays for it: hyperscaler capex and backlog <span class="muted">— company filings and calls${H.as_of ? ' · ' + labX(H.as_of) : ''} · click a company to open it</span></h4>
    <div class="aic-tiles aic-kpis">
      ${t('Backlog, 4 clouds', labB(bl / 1000, 2).replace('B', 'T'), 'contracted, not yet booked')}
      ${t(`${labX(yrs[yrs.length - 1])} capex, ${C.length} companies`, `~${labB(tot, 0)}`, 'guides + Amazon estimate')}
      ${t('AI capacity it buys', `~${Math.round(tot * 0.85 / 46)} GW`, '85% AI × $46B per GW')}
      ${t('Neocloud backlog', labB(+H.neocloud_backlog || 0, 0), 'CoreWeave, Nebius, IREN, SpaceX')}</div>
    <div class="lab-scroll"><table class="lab-tbl lab-hc"><thead>${head}</thead><tbody>${rows}</tbody></table></div>
    ${H.note ? `<details class="cv-more lab-how"><summary>Notes &amp; sources</summary><div class="cv-more-b"><p>${labX(H.note)}</p><p>${C.map(x => `${labX(x.co)}: ${labX(x.note || '')}`).join(' · ')}</p></div></details>` : ''}`;
}

/* ---------- paint + events ---------- */
function labPaint(el, D) {
  if (!el) return;
  if (D && D !== LAB.D) LAB.comps = null;
  LAB.D = D || LAB.D;
  if (LAB.open && !labComp(LAB.open)) LAB.open = null;
  el.innerHTML = labCalcHtml();                       // 2026-11-28: the calculator only; GPU prices and Who pays are sub-pages of their own
  const out = el.querySelector('#lab-out'), out2 = el.querySelector('#lab-out2'), dd = el.querySelector('#lab-dd');
  out2.innerHTML = labOut2Html();
  const paint = fromCx => {
    const f = document.activeElement, fo = f && f.dataset && f.dataset.labOpen;     // keep focus on a block button across repaints
    out.innerHTML = labOutHtml();
    const c = el.querySelector('[data-lab-o="c"]'); if (c) c.textContent = labB(LAB.st.c);
    const ci = el.querySelector('input[data-lab="c"]'); if (ci && !fromCx) ci.value = LAB.st.c;   // Capex per GW follows block prices and presets
    const cq = el.querySelector('[data-lab-cq]'); if (cq) cq.textContent = labCxNote();
    const lq = el.querySelector('[data-lab-lq]'); if (lq) lq.textContent = LAB_LIFE[LAB.st.life] || '';
    if (fo && el.contains(f) === false) { const b = out.querySelector(`[data-lab-open="${fo}"]`); if (b) b.focus(); }
  };
  const live = () => {
    const L = dd.querySelector('#lab-dd-live'); if (L) L.innerHTML = labDdLive(LAB.open);
    dd.querySelectorAll('[data-lab-pxq]').forEach(q => { const c = labComp(LAB.open), s = c && (c.sliders || []).find(x => x.id === q.dataset.labPxq); if (s) q.textContent = labPxQ(s); });
  };
  const openDd = (id, scroll) => {
    LAB.open = id && labComp(id) ? id : null;
    dd.innerHTML = LAB.open ? labDdHtml(LAB.open) : '';
    dd.hidden = !LAB.open;
    if (LAB.open) dd.setAttribute('aria-label', `${labComp(LAB.open).label}: prices, parts and players`);
    paint();
    if (LAB.open && scroll && dd.getBoundingClientRect && dd.scrollIntoView) {
      const r = dd.getBoundingClientRect();
      if (r.top > (window.innerHeight || 800) - 80 || r.top < 0) dd.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  };
  const sync = () => el.querySelectorAll('[data-lab]').forEach(i => {
    i.value = LAB.st[i.dataset.lab];
    const o = el.querySelector(`[data-lab-o="${i.dataset.lab}"]`), F = { p: v => '$' + v + 'B', pre: v => v + '%', debt: v => v + '%', r: v => (+v).toFixed(1) + '%' }[i.dataset.lab];
    if (o && F) o.textContent = F(LAB.st[i.dataset.lab]);
  });
  const pxSync = () => el.querySelectorAll('[data-lab-px]').forEach(i => {
    const id = i.dataset.labPx, s = labSliderById(id);
    if (!s) return;
    if (+i.value !== labPx(s)) i.value = labPx(s);
    el.querySelectorAll(`[data-lab-pxo="${id}"]`).forEach(o => { o.textContent = labU(labPx(s), s.unit); });
  });
  el.addEventListener('input', ev => {
    const t = ev.target, ds = t && t.dataset;
    if (!ds) return;
    if (ds.labPx) { LAB.px[ds.labPx] = +t.value; pxSync(); paint(); live(); return; }
    const k = ds.lab; if (!k || k === 'life') return;
    if (k === 'c') { LAB.cx = +t.value / (labBuild(true).C || 1); paint(true); live(); return; }   // one factor on every block
    LAB.st[k] = +t.value; sync(); paint(); live();
  });
  el.addEventListener('change', ev => { const k = ev.target.dataset && ev.target.dataset.lab; if (k === 'life') { LAB.st.life = +ev.target.value; paint(); } });
  el.addEventListener('keydown', ev => { if (ev.key === 'Escape' && LAB.open && dd.contains(ev.target)) { const id = LAB.open; openDd(null); const b = out.querySelector(`[data-lab-open="${id}"]`); if (b) b.focus(); } });
  el.addEventListener('click', ev => {
    const b = ev.target.closest('button'); if (!b || !el.contains(b)) return;
    if (b.dataset.labRate) LAB.st.r = +b.dataset.labRate;
    else if (b.dataset.labFund) { const [pr, d] = b.dataset.labFund.split(',').map(Number); LAB.st.pre = pr; LAB.st.debt = d; }
    else if (b.dataset.labCx) LAB.cx = +b.dataset.labCx / (labBuild(true).C || 1);   // Capex preset: scale the blocks to it
    else if (b.dataset.labOpen) { const id = b.dataset.labOpen; b.focus(); openDd(LAB.open === id ? null : id, true); return; }
    else if (b.hasAttribute('data-lab-close')) { const id = LAB.open; openDd(null); const r = out.querySelector(`[data-lab-open="${id}"]`); if (r) r.focus(); return; }
    else if (b.hasAttribute('data-lab-reset')) { LAB.px = {}; if (b.dataset.labReset === 'all') LAB.cx = 1; pxSync(); paint(); live(); return; }
    else if (b.dataset.labSort) {
      const k = b.dataset.labSort; LAB.sort = { k, d: LAB.sort.k === k ? -LAB.sort.d : (k === 'name' || k === 'sym' || k === 'role' ? 1 : -1) };
      const P = dd.querySelector('#lab-dd-pl'), c = labComp(LAB.open); if (P && c) P.innerHTML = labPlayersHtml(c);
      const nb = dd.querySelector(`[data-lab-sort="${k}"]`); if (nb) nb.focus(); return;
    } else return;
    sync(); paint(); live();
  });
  openDd(LAB.open);
}
function labSliderById(id) {
  const E = labElec();
  if (E.s.id === id) return E.s;
  for (const c of labComps()) { const s = (c.sliders || []).find(x => x.id === id); if (s) return s; }
  return null;
}
document.addEventListener('click', ev => {                // GPU prices: a column header sorts the one table in place (a third click = the list's own order)
  const b = ev.target && ev.target.closest ? ev.target.closest('[data-lab-gsort]') : null;
  if (!b) return;
  const k = b.dataset.labGsort, s = LAB.gsort;
  LAB.gsort = s && s.k === k ? (s.d === (k === 'name' || k === 'maker' ? 1 : -1) ? { k, d: -s.d } : null) : { k, d: k === 'name' || k === 'maker' ? 1 : -1 };
  const w = document.getElementById('lab-gpu-t');
  if (!w || !LAB.G) return;
  w.innerHTML = labGpuTable(LAB.G.rows || [], false);
  const nb = w.querySelector(`[data-lab-gsort="${k}"]`); if (nb && nb.focus) nb.focus({ preventScroll: true });
});
