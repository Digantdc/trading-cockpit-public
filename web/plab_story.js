/* ◈ PRODUCT LAB ▸ VISUAL STORY (2026-11-28). Owner: "the product images and UI look basic and don't help visualise anything
   … single page has a lot of text … explain the products, production capabilities, innovation each generation in a story
   way" + "keep the current page, but also have other images (with a toggle option to view)".
   The company Product page gets a VIEW toggle: Visual story (default when a company has scenes) · Classic (the page as it
   was). The story is six chapters — What it makes · How it works · Every generation · How much it makes · Who buys it ·
   Where it stands — each a headline sentence, one big picture and ≤ 2 lines. Pictures are drawn here as isometric SVG
   from parameter "scenes" (web/data/plab/prod/<SYM>.json → vis, written to state/briefs/plab-visual-schema.md); every
   colour is a skin token so all skins and both modes paint them. In Classic, the Anatomy card gets Picture · Blocks.
   Loads after plab_prod.js; overrides nothing in company_product.js (one guarded hook there: plabsWant / plabsHtml). */

const PLABS = { view: (() => { try { return localStorage.getItem('plab.view.v1') || 'story'; } catch (e) { return 'story'; } })(), n: 0 };
Object.assign(PLABS, { idxP: null, idx: undefined, co: {}, pend: {} });
function plabsLoadIdx() {
  if (!PLABS.idxP) PLABS.idxP = fetch('data/plab/vis/index.json', { cache: 'no-store' }).then(r => (r.ok ? r.json() : null)).catch(() => null).then(d => { PLABS.idx = d && Array.isArray(d.syms) ? new Set(d.syms) : null; return PLABS.idx; });
  return PLABS.idxP;
}
function plabsLoad(sym) {
  if (PLABS.co[sym] !== undefined) return Promise.resolve(PLABS.co[sym]);
  if (!PLABS.pend[sym]) PLABS.pend[sym] = fetch('data/plab/vis/' + encodeURIComponent(sym) + '.json', { cache: 'no-store' }).then(r => (r.ok ? r.json() : null)).catch(() => null).then(d => { PLABS.co[sym] = d || null; delete PLABS.pend[sym]; return PLABS.co[sym]; });
  return PLABS.pend[sym];
}
const plabsVis = key => {                                  // scenes: their own file (every scened company), else inside the production file
  const v = key ? PLABS.co[key] : null; if (v && (v.hero || v.how)) return v;
  const X = key && typeof PLABP !== 'undefined' ? PLABP.co[key] : null; return X && X.vis && (X.vis.hero || X.vis.how) ? X.vis : null;
};
if (typeof plabpPrep === 'function') {
  const _prep = plabpPrep, _ready = plabpReady;
  window.plabpPrep = plabpPrep = key => Promise.all([_prep(key), plabsLoadIdx().then(ix => (ix && ix.has(key) ? plabsLoad(key) : null))]);
  window.plabpReady = plabpReady = key => _ready(key) && PLABS.idx !== undefined && (!(PLABS.idx && PLABS.idx.has(key)) || PLABS.co[key] !== undefined);
}
function plabsWant(key) { return PLABS.view !== 'classic' && !!plabsVis(key); }

/* ───────────── isometric kit ───────────── */
const PS_C = 0.866, PS_S = 0.5, PS_K = 20;
const PS_MAT = {
  si: 'color-mix(in srgb, var(--text) 30%, var(--bg))', dark: 'color-mix(in srgb, var(--text) 80%, var(--bg))',
  gold: 'color-mix(in srgb, var(--amber) 88%, var(--bg))', sub: 'color-mix(in srgb, var(--muted) 50%, var(--bg))',
  ip: 'color-mix(in srgb, var(--muted) 24%, var(--bg))', pcb: 'color-mix(in srgb, var(--bull) 55%, var(--bg))',
  acc: 'var(--accent)', opt: 'color-mix(in srgb, var(--accent) 62%, var(--bg))', metal: 'color-mix(in srgb, var(--text) 58%, var(--bg))',
  grey: 'color-mix(in srgb, var(--muted) 62%, var(--bg))', org: 'var(--cvc-orange,#d9701a)', red: 'var(--bear)', grn: 'var(--bull)',
  cool: 'color-mix(in srgb, var(--accent) 60%, var(--bull))', disc: 'color-mix(in srgb, var(--text) 18%, var(--bg))',
};
const psM = m => PS_MAT[m] || m;
function psScene() {
  const S = { g: [], pts: [], pins: [] };
  S.P = (x, y, z) => { const p = [(x - y) * PS_C * PS_K, (x + y) * PS_S * PS_K - z * PS_K]; S.pts.push(p); return p; };
  S.poly = (ps, fill, cls) => { S.g.push(`<polygon points="${ps.map(p => p[0].toFixed(1) + ',' + p[1].toFixed(1)).join(' ')}" style="fill:${fill}" class="${cls || 'f'}"/>`); };
  S.box = (x, y, z, w, d, h, mat, o) => {
    const b = psM(mat), P = S.P, t = z + h;
    S.poly([P(x, y + d, z), P(x + w, y + d, z), P(x + w, y + d, t), P(x, y + d, t)], b, 'f l');
    S.poly([P(x + w, y, z), P(x + w, y + d, z), P(x + w, y + d, t), P(x + w, y, t)], `color-mix(in srgb, ${b} 72%, black)`, 'f r');
    S.poly([P(x, y, t), P(x + w, y, t), P(x + w, y + d, t), P(x, y + d, t)], `color-mix(in srgb, ${b} 74%, white)`, 'f t' + (o && o.glow ? ' glow' : ''));
    if (o && o.lab) S.text(x + w / 2, y + d / 2, t, o.lab, o.lc || 'il');
  };
  S.text = (x, y, z, s, cls, dx, dy) => { const p = S.P(x, y, z); S.g.push(`<text x="${(p[0] + (dx || 0)).toFixed(1)}" y="${(p[1] + (dy || 4)).toFixed(1)}" class="${cls || 'il'}" text-anchor="middle">${plabX(s)}</text>`); };
  S.line = (a, b, cls, st) => { const p = S.P(...a), q = S.P(...b); S.g.push(`<line x1="${p[0].toFixed(1)}" y1="${p[1].toFixed(1)}" x2="${q[0].toFixed(1)}" y2="${q[1].toFixed(1)}" class="${cls || 'ln'}"${st ? ` style="${st}"` : ''}/>`); };
  S.pin = (x, y, z) => { const p = S.P(x, y, z), n = S.pins.length + 1; S.pins.push(n); S.g.push(`<g class="pin"><line x1="${p[0].toFixed(1)}" y1="${p[1].toFixed(1)}" x2="${(p[0] + 12).toFixed(1)}" y2="${(p[1] - 16).toFixed(1)}"/><circle cx="${(p[0] + 14).toFixed(1)}" cy="${(p[1] - 19).toFixed(1)}" r="8"/><text x="${(p[0] + 14).toFixed(1)}" y="${(p[1] - 15.5).toFixed(1)}" text-anchor="middle">${n}</text></g>`); S.pts.push([p[0] + 24, p[1] - 29]); };
  S.ell = (cx, cy, z, r, fill, cls) => { const ps = []; for (let i = 0; i < 36; i++) { const a = i / 36 * Math.PI * 2; ps.push(S.P(cx + r * Math.cos(a), cy + r * Math.sin(a), z)); } S.poly(ps, fill, cls); };
  S.svg = (cls, maxH) => {
    const xs = S.pts.map(p => p[0]), ys = S.pts.map(p => p[1]), pad = 14;
    const x0 = Math.min(...xs) - pad, y0 = Math.min(...ys) - pad, w = Math.max(...xs) - x0 + pad, h = Math.max(...ys) - y0 + pad;
    return `<svg class="ps-svg ${cls || ''}" viewBox="${x0.toFixed(0)} ${y0.toFixed(0)} ${w.toFixed(0)} ${h.toFixed(0)}" style="max-height:${maxH || 360}px" role="img">${S.g.join('')}</svg>`;
  };
  return S;
}
/* painter's order: items sorted back → front by their footprint centre */
function psDraw(S, items) { items.sort((a, b) => (a[0] + a[3] / 2 + a[1] + a[4] / 2) - (b[0] + b[3] / 2 + b[1] + b[4] / 2) || a[2] - b[2]).forEach(it => S.box(...it)); }

/* chip package: substrate → interposer → compute dies + HBM stacks (+ co-packaged optical engines) */
function psPkg(p) {
  const S = psScene(), dies = plabArr(p.dies).slice(0, 4), mem = plabObj(p.mem), opt = plabObj(p.opt), hasO = plabFin(opt.n) && opt.n > 0;
  const W0 = hasO ? 13.5 : 11, D0 = hasO ? 11 : 9, off = hasO ? 1.9 : 0.8, ipH = p.ip ? 0.32 : 0, zt = 0.55 + ipH;
  S.box(0, 0, 0, W0, D0, 0.55, 'sub');
  if (p.ip) S.box(off, off, 0.55, W0 - 2 * off, D0 - 2 * off, ipH, 'ip');
  const items = [], ix0 = off + 0.55, TW = W0 - 2 * off - 1.1, cy = D0 / 2;
  const ws = dies.length ? dies.map(d => (plabFin(d.w) ? Math.max(0.5, Math.min(2, d.w)) : 1)) : [1];
  const tot = ws.reduce((a, b) => a + b, 0), gap = 0.2, unit = (TW - gap * (ws.length - 1)) / tot;
  let x = ix0;
  ws.forEach((w, i) => { const dw = w * unit; items.push([x, cy - 1.55, zt, dw, 3.1, 0.8, 'dark', { lab: dies[i] ? String(dies[i].n || '').slice(0, 16) : 'die', lc: 'il on' }]); x += dw + gap; });
  const n = plabFin(mem.n) ? Math.max(0, Math.min(12, Math.round(mem.n))) : 0, L = plabFin(mem.hi) ? Math.min(8, Math.max(2, Math.round(mem.hi / 2))) : 6;
  if (n) {
    const nb = Math.ceil(n / 2), nf = n - nb;
    const row = (k, y) => { const sw = Math.min(1.7, (TW - 0.25 * (k - 1)) / k); for (let i = 0; i < k; i++) { const sx = ix0 + (TW - (k * sw + (k - 1) * 0.25)) / 2 + i * (sw + 0.25); for (let j = 0; j < L; j++) items.push([sx, y, zt + j * 0.16, sw, 1.2, 0.13, j % 2 ? 'gold' : 'color-mix(in srgb, var(--amber) 70%, var(--bg))']); } };
    row(nb, cy + 1.85); if (nf) row(nf, cy - 3.05);
  }
  if (hasO) {
    const m = Math.min(16, Math.round(opt.n)), per = Math.ceil(m / 4), e = 0.85;
    for (let s = 0; s < 4; s++) for (let i = 0; i < per && s * per + i < m; i++) {
      const t = (i + 0.5) / per;
      const pos = s === 0 ? [off + t * (W0 - 2 * off) - e / 2, 0.45] : s === 1 ? [0.45, off + t * (D0 - 2 * off) - e / 2] : s === 2 ? [off + t * (W0 - 2 * off) - e / 2, D0 - 0.45 - e] : [W0 - 0.45 - e, off + t * (D0 - 2 * off) - e / 2];
      items.push([pos[0], pos[1], 0.55, e, e, 0.38, 'opt']);
    }
  }
  psDraw(S, items);
  if (hasO) for (let i = 0; i < 4; i++) { const t = (i + 0.5) / 4; S.line([W0, off + t * (D0 - 2 * off), 0.75], [W0 + 1.6, off + t * (D0 - 2 * off) + 0.4, 0.75], 'fib'); S.line([off + t * (W0 - 2 * off), D0, 0.75], [off + t * (W0 - 2 * off) - 0.4, D0 + 1.6, 0.75], 'fib'); }
  const pins = [];
  S.pin(ix0 + 0.35, cy + 1.2, zt + 0.8); pins.push(dies.length > 1 ? `${dies.length} dies: ${dies.map(d => d.n).join(' + ')}` : `${(dies[0] || {}).n || 'Compute die'}`);
  if (n) { S.pin(ix0 + TW - 0.6, cy - 2.45, zt + L * 0.16); pins.push(`${n} memory stacks${mem.hi ? `, ${mem.hi}-high` : ''}${mem.lab ? ' · ' + mem.lab : mem.t ? ' · ' + mem.t : ''}`); }
  if (p.ip) { S.pin(off + 0.4, D0 - off - 0.3, 0.55 + ipH); pins.push(`${p.ip} — wires dies and memory side by side`); }
  if (hasO) { S.pin(W0 - 0.9, D0 / 2, 0.93); pins.push(`${opt.n} ${opt.lab || 'optical engines'} — light leaves the package directly`); }
  else { S.pin(W0 - 0.5, D0 - 0.5, 0.55); pins.push(p.sub || 'Package substrate'); }
  return { svg: S.svg('pkg', 330), pins };
}
/* exploded die stack (HBM / NAND) beside its host, or beside the previous generation */
function psStack(p) {
  const S = psScene(), n = plabFin(p.n) ? Math.round(p.n) : 8, cap = 12, dn = Math.min(cap, n), vs = plabObj(p.vs), pins = [];
  const host = p.host, X0 = host || plabFin(vs.n) ? 5.4 : 0.6;
  S.box(0, 0, 0, X0 + 4.2, 4.6, 0.32, 'ip');
  if (host) { S.box(0.6, 0.7, 0.32, 3.6, 3.2, 1.0, 'dark', { lab: String(host).slice(0, 10), lc: 'il on' }); }
  const draw = (x0, k, kAll, base) => {
    S.box(x0, 0.8, 0.32, 3.4, 3.0, 0.42, 'si', { lab: base ? 'base die' : '', lc: 'il' });
    let z = 0.32 + 0.42 + 0.2;
    for (let j = 0; j < k; j++) { S.box(x0, 0.8, z, 3.4, 3.0, 0.16, j % 2 ? 'gold' : 'color-mix(in srgb, var(--amber) 72%, var(--bg))'); z += 0.34; }
    if (p.tsv !== false) [0.7, 1.7, 2.7].forEach(dx => S.line([x0 + dx, 3.8, 0.74], [x0 + dx, 3.8, z - 0.18], 'tsv'));
    if (kAll > k) S.text(x0 + 1.7, 2.3, z + 0.1, `×${kAll} layers`, 'il big');
    return z;
  };
  if (!host && plabFin(vs.n)) { const zv = draw(0.6, Math.min(cap, vs.n), vs.n, false); S.text(2.3, 2.3, zv + 0.9, String(vs.lab || 'previous').slice(0, 26), 'il mute'); }
  const zt = draw(X0, dn, n, true);
  S.text(X0 + 1.7, 2.3, zt + 0.9, String(p.lab || '').slice(0, 28), 'il big');
  if (host) { S.line([X0 - 0.15, 2.3, 0.4], [4.35, 2.3, 0.4], 'flow'); S.line([4.35, 2.3, 0.4], [4.75, 2.05, 0.4], 'flow'); S.line([4.35, 2.3, 0.4], [4.75, 2.55, 0.4], 'flow'); }
  S.pin(X0 + 3.4, 3.8, 0.55); pins.push(`${p.base || 'Base (logic) die'} — talks to the ${host || 'host'}`);
  S.pin(X0 + 3.4, 3.8, 0.94 + dn * 0.17); pins.push(`${n} × ${p.die || 'memory die'} stacked${n > cap ? ` (${cap} drawn)` : ''}`);
  if (p.tsv !== false) { S.pin(X0 + 0.7, 3.8, 0.94 + dn * 0.1); pins.push('Through-silicon vias: vertical wires through every die'); }
  if (p.bw) pins.push(`Bandwidth ${p.bw}${host ? ' into the ' + host : ''}`);
  if (!host && vs.lab) pins.push(`Left: ${vs.lab}`);
  return { svg: S.svg('stack', 360), pins };
}
/* mini scene for an evolution step: where the optics sit relative to the switch ASIC (d 3 → 0), or a generic icon */
function psEvoStep(st, mode) {
  const S = psScene();
  if (mode !== 'optics') { psIconInto(S, psIconKind(st.t, st.icon)); return S.svg('evo', 120); }
  const d = plabFin(st.d) ? st.d : 3;
  S.box(0, 0, 0, 8, 6, 0.3, 'pcb');
  const items = [];
  if (d === 0) { items.push([1.6, 1.3, 0.3, 3.6, 3.4, 0.25, 'sub']); [[1.75, 1.45], [4.4, 1.45], [1.75, 3.9], [4.4, 3.9], [3.07, 1.45], [3.07, 3.9]].forEach(q => items.push([q[0], q[1], 0.55, 0.65, 0.65, 0.35, 'opt'])); items.push([2.7, 2.3, 0.55, 1.4, 1.4, 0.45, 'dark']); }
  else {
    items.push([2.0, 1.9, 0.3, 2.4, 2.4, 0.22, 'sub'], [2.5, 2.4, 0.52, 1.4, 1.4, 0.42, 'dark']);
    if (d === 1) [[1.0, 1.1], [4.75, 1.1], [1.0, 4.3], [4.75, 4.3], [2.9, 0.8], [2.9, 4.65]].forEach(q => items.push([q[0], q[1], 0.3, 0.75, 0.75, 0.45, 'opt']));
    if (d === 2) [1.0, 2.5, 4.0].forEach(y => items.push([5.7, y, 0.3, 0.9, 1.0, 0.5, 'opt']));
    if (d >= 3) [0.8, 2.5, 4.2].forEach(y => items.push([7.0, y, 0.3, 1.25, 1.0, 0.7, 'opt']));
  }
  psDraw(S, items);
  if (d >= 3) S.line([4.4, 3.1, 0.31], [7.0, 3.0, 0.31], 'etr');
  if (d === 2) { S.line([4.4, 3.1, 0.31], [5.7, 3.0, 0.31], 'etr'); [1.5, 3.0, 4.5].forEach(y => S.line([6.6, y, 0.6], [8.6, y + 0.3, 0.6], 'fib')); }
  if (d <= 1) [1.4, 3.1, 4.8].forEach(y => S.line([d === 0 ? 5.2 : 5.5, y, 0.7], [8.6, y + 0.4, 0.7], 'fib'));
  return S.svg('evo', 130);
}
/* small iso glyphs for generic steps and chain nodes */
const PS_ICONS = 'chip wafer litho etch depo probe test package substrate laser fiber switch rack hall drive power turbine fuel grid transformer switchgear ups busway cdu mine conversion centrifuge fuelrod reactor rocket satellite dish phone car robot qubit fridge code cloud model dna cell pill syringe receptor organ scan arm'.split(' ');
function psIconKind(name, icon) {
  if (icon && PS_ICONS.includes(icon)) return icon;
  const s = String(name || '').toLowerCase();
  const R = [[/turbine|gas plant|generat/, 'turbine'], [/fuel cell|energy server|bloom/, 'fuel'], [/fuel rod|assembl|fabricat.*fuel|haleu fuel/, 'fuelrod'], [/centrifug|enrich/, 'centrifuge'],
    [/conver/, 'conversion'], [/mine|mining|ore|uranium/, 'mine'], [/reactor|smr|plant.*nuclear|nuclear/, 'reactor'], [/grid|utility|transmission/, 'grid'], [/transform|sst/, 'transformer'],
    [/switchgear|breaker/, 'switchgear'], [/\bups\b|batter/, 'ups'], [/busway|pdu|power shelf|800 ?v/, 'busway'], [/cdu|chill|cool|liquid/, 'cdu'], [/hall|data cent|campus/, 'hall'],
    [/rack|server|nvl/, 'rack'], [/fib|cable/, 'fiber'], [/switch|router/, 'switch'], [/laser|eml/, 'laser'], [/drive|hdd|disk/, 'drive'], [/litho|euv|scanner/, 'litho'],
    [/etch/, 'etch'], [/deposit|cvd|ald|pvd/, 'depo'], [/probe/, 'probe'], [/test|inspect|metrolog/, 'test'], [/wafer|foundry/, 'wafer'], [/substrate|abf|glass core/, 'substrate'],
    [/packag|cowos|bond/, 'package'], [/rocket|launch/, 'rocket'], [/satell|spacecraft/, 'satellite'], [/dish|ground station|antenna/, 'dish'], [/phone|handset|device/, 'phone'],
    [/vehicle|\bcar\b|robotaxi|\bev\b/, 'car'], [/robot|optimus|humanoid/, 'robot'], [/qubit|quantum chip|ion trap/, 'qubit'], [/fridge|cryo|dilution/, 'fridge'], [/code|software|eda/, 'code'],
    [/cloud|api/, 'cloud'], [/model|\bai\b|neural|llm/, 'model'], [/dna|gene|crispr|genom/, 'dna'], [/cell|tissue/, 'cell'], [/pill|oral|tablet/, 'pill'], [/inject|syringe|pen/, 'syringe'],
    [/receptor|target|enzyme|protein/, 'receptor'], [/organ|liver|heart|kidney|brain|lung|body|patient/, 'organ'], [/scan|imag|diagnos|test result/, 'scan'], [/arm|surgical|instrument/, 'arm'],
    [/power|chip|semi|gan|sic/, 'power']];
  for (const [rx, k] of R) if (rx.test(s)) return k;
  return 'chip';
}
function psIconInto(S, k) {
  const B = (...a) => S.box(...a), L = (a, b, c) => S.line(a, b, c || 'ln');
  const cyl = (x, y, z, r, h, mat, n) => { for (let i = 0; i < (n || 4); i++) S.ell(x, y, z + i * h / (n || 4), r, psM(mat), 'f disc'); };
  switch (k) {
    case 'turbine': B(0, 0, 0, 5, 2.2, 1.6, 'metal'); B(5, 0.2, 0.1, 0.6, 1.8, 1.4, 'acc'); B(1, 0.4, 1.6, 1.2, 1.4, 0.8, 'grey'); break;
    case 'fuel': for (let i = 0; i < 4; i++) B(0, 0, i * 0.55, 2.6, 2.6, 0.45, i % 2 ? 'acc' : 'opt'); break;
    case 'grid': L([1, 1, 0], [1, 1, 4], 'ln thick'); L([0, 1, 3.2], [2, 1, 3.2], 'ln thick'); L([0, 1, 2.4], [2, 1, 2.4], 'ln thick'); L([2, 1, 3.2], [4, 3, 2.6]); L([0, 1, 3.2], [-1.5, -0.5, 2.6]); break;
    case 'transformer': B(0, 0, 0, 2.6, 2, 2, 'grey'); for (let i = 0; i < 4; i++) B(2.6, 0.2 + i * 0.45, 0.2, 0.25, 0.25, 1.6, 'metal'); B(0.6, 0.5, 2, 0.4, 0.4, 0.6, 'org'); B(1.6, 0.5, 2, 0.4, 0.4, 0.6, 'org'); break;
    case 'switchgear': for (let i = 0; i < 3; i++) B(i * 1.1, 0, 0, 1.0, 1.6, 3, 'grey'); break;
    case 'ups': B(0, 0, 0, 1.6, 1.6, 3, 'metal'); B(1.7, 0, 0, 1.6, 1.6, 3, 'grn'); break;
    case 'busway': B(0, 0, 1.5, 6, 0.6, 0.6, 'acc'); B(0.5, 0, 0, 0.4, 0.4, 1.5, 'grey'); B(5.1, 0, 0, 0.4, 0.4, 1.5, 'grey'); break;
    case 'cdu': B(0, 0, 0, 2.2, 1.8, 2.6, 'grey'); L([2.2, 0.5, 2.2], [4, 0.5, 2.2], 'pipe c'); L([2.2, 1.2, 1.4], [4, 1.2, 1.4], 'pipe h'); break;
    case 'rack': B(0, 0, 0, 1.6, 1.4, 4, 'metal'); for (let i = 0; i < 6; i++) S.poly([S.P(0.15, 1.4, 0.4 + i * 0.58), S.P(1.45, 1.4, 0.4 + i * 0.58), S.P(1.45, 1.4, 0.8 + i * 0.58), S.P(0.15, 1.4, 0.8 + i * 0.58)], i === 2 ? psM('opt') : psM('gold'), 'f'); break;
    case 'hall': { const it = []; for (let r = 0; r < 3; r++) for (let i = 0; i < 4; i++) it.push([i * 1.0, r * 1.8, 0, 0.7, 0.9, 1.5, r % 2 ? 'metal' : 'dark']); psDraw(S, it); break; }
    case 'fiber': for (let i = 0; i < 5; i++) L([0, i * 0.4, 0.5 + (i % 2) * 0.3], [5, i * 0.4 + 0.6, 0.5 + (i % 2) * 0.3], 'fib thick'); break;
    case 'switch': B(0, 0, 0, 4, 2.6, 0.6, 'metal'); for (let i = 0; i < 8; i++) S.poly([S.P(0.3 + i * 0.45, 2.6, 0.15), S.P(0.6 + i * 0.45, 2.6, 0.15), S.P(0.6 + i * 0.45, 2.6, 0.45), S.P(0.3 + i * 0.45, 2.6, 0.45)], psM('opt'), 'f'); break;
    case 'laser': B(0, 0, 0, 2, 2, 1, 'dark'); L([2, 1, 0.5], [4.5, 1, 0.5], 'beam'); break;
    case 'drive': B(0, 0, 0, 3.2, 2.4, 0.3, 'metal'); for (let i = 0; i < 4; i++) S.ell(1.4, 1.2, 0.4 + i * 0.22, 1.0, psM('disc'), 'f disc'); break;
    case 'wafer': S.ell(2, 2, 0, 2, psM('disc'), 'f disc'); for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) B(0.9 + i * 0.8, 0.9 + j * 0.8, 0.02, 0.6, 0.6, 0.06, 'gold'); break;
    case 'litho': S.ell(2, 2, 0, 1.6, psM('disc'), 'f disc'); B(0.6, 0.6, 2.4, 2.8, 2.8, 2.2, 'grey'); L([2, 2, 2.4], [2, 2, 0.05], 'beam'); break;
    case 'etch': B(0, 0, 0, 3, 3, 2.4, 'metal'); B(0.6, 0.6, 2.4, 1.8, 1.8, 0.3, 'opt', { glow: true }); break;
    case 'depo': B(0, 0, 0, 3, 3, 0.3, 'si'); B(0, 0, 0.3, 3, 3, 0.18, 'acc'); B(0, 0, 0.48, 3, 3, 0.18, 'gold'); B(0, 0, 0.66, 3, 3, 0.18, 'opt'); break;
    case 'probe': S.ell(2, 2, 0, 1.8, psM('disc'), 'f disc'); for (let i = 0; i < 5; i++) L([1 + i * 0.5, 2, 1.6], [1 + i * 0.5, 2, 0.05], 'tsv'); B(0.6, 1.4, 1.6, 2.8, 1.2, 0.25, 'pcb'); break;
    case 'test': B(0, 0, 0, 2.6, 2.2, 2.2, 'metal'); L([2.6, 1.1, 1.2], [4.2, 1.1, 0.3], 'ln thick'); B(4.0, 0.6, 0, 1, 1, 0.3, 'dark'); break;
    case 'package': B(0, 0, 0, 3, 3, 0.3, 'sub'); B(0.7, 0.7, 0.3, 1.6, 1.6, 0.45, 'dark'); break;
    case 'substrate': B(0, 0, 0, 3.4, 3.4, 0.25, 'pcb'); B(0, 0, 0.25, 3.4, 3.4, 0.2, 'sub'); B(0, 0, 0.45, 3.4, 3.4, 0.15, 'org'); break;
    case 'power': B(0, 0, 0, 2.6, 2.6, 0.3, 'sub'); B(0.6, 0.6, 0.3, 1.4, 1.4, 0.5, 'grn'); S.text(1.3, 1.3, 0.85, '⚡', 'il big'); break;
    case 'mine': B(0, 0, 0, 5, 4, 0.3, 'grey'); B(1, 1, 0.05, 2, 1.6, 0.26, 'dark'); B(3.4, 2.4, 0.3, 1, 1, 0.8, 'org'); break;
    case 'conversion': B(0, 0, 0, 3, 2.4, 1.6, 'grey'); B(2.2, 0.4, 1.6, 0.5, 0.5, 2, 'metal'); break;
    case 'centrifuge': for (let i = 0; i < 5; i++) cyl(0.6 + i * 1.0, 1, 0, 0.35, 3, 'metal', 6); break;
    case 'fuelrod': { const it = []; for (let i = 0; i < 3; i++) for (let j = 0; j < 3; j++) it.push([i * 0.5, j * 0.5, 0, 0.32, 0.32, 3.4, 'org']); psDraw(S, it); break; }
    case 'reactor': B(0, 0, 0, 3, 3, 2.4, 'grey'); cyl(1.5, 1.5, 2.4, 1.3, 0.6, 'disc', 3); B(3.4, 1, 0, 1, 1, 3.6, 'metal'); break;
    case 'rocket': B(0.5, 0.5, 0, 1, 1, 4.5, 'metal'); B(0.65, 0.65, 4.5, 0.7, 0.7, 0.8, 'acc'); B(0, 0.9, 0, 0.5, 0.2, 1, 'dark'); B(1.5, 0.9, 0, 0.5, 0.2, 1, 'dark'); break;
    case 'satellite': B(1.6, 1.6, 0.6, 1, 1, 1, 'gold'); B(-1.4, 1.8, 0.95, 2.9, 0.6, 0.1, 'opt'); B(2.7, 1.8, 0.95, 2.9, 0.6, 0.1, 'opt'); break;
    case 'dish': B(1.2, 1.2, 0, 0.6, 0.6, 1.6, 'metal'); S.ell(1.5, 1.5, 1.7, 1.4, psM('disc'), 'f disc'); break;
    case 'phone': B(0, 0, 0, 1.8, 0.3, 3.2, 'dark'); S.poly([S.P(0.15, 0.3, 0.3), S.P(1.65, 0.3, 0.3), S.P(1.65, 0.3, 2.9), S.P(0.15, 0.3, 2.9)], psM('opt'), 'f'); break;
    case 'car': B(0, 0, 0.3, 4.6, 2, 0.9, 'acc'); B(1.2, 0.2, 1.2, 2.2, 1.6, 0.7, 'opt'); [[0.6, 0], [3.4, 0], [0.6, 1.8], [3.4, 1.8]].forEach(q => B(q[0], q[1], 0, 0.7, 0.3, 0.6, 'dark')); break;
    case 'robot': B(0, 0, 0, 1.6, 1.6, 0.5, 'metal'); B(0.5, 0.5, 0.5, 0.6, 0.6, 2.2, 'grey'); L([0.8, 0.8, 2.7], [3, 0.8, 3.4], 'arm'); L([3, 0.8, 3.4], [3.6, 0.8, 2.2], 'arm'); B(3.4, 0.6, 1.8, 0.5, 0.5, 0.4, 'acc'); break;
    case 'qubit': B(0, 0, 0, 3, 3, 0.3, 'sub'); for (let i = 0; i < 4; i++) S.ell(0.8 + (i % 2) * 1.4, 0.8 + Math.floor(i / 2) * 1.4, 0.32, 0.45, psM('acc'), 'f'); break;
    case 'fridge': for (let i = 0; i < 4; i++) { const r = 1.6 - i * 0.3; S.ell(2, 2, 3.6 - i * 1.0, r, psM(i % 2 ? 'gold' : 'org'), 'f disc'); } L([2, 2, 3.6], [2, 2, 0.4], 'ln thick'); break;
    case 'code': B(0, 0, 0, 3.6, 0.3, 2.6, 'dark'); for (let i = 0; i < 4; i++) L([0.4, 0.3, 2.2 - i * 0.45], [0.4 + 1 + (i % 3) * 0.6, 0.3, 2.2 - i * 0.45], 'fib'); break;
    case 'cloud': S.ell(1.5, 1.5, 1.6, 1.1, psM('si'), 'f disc'); S.ell(2.8, 1.5, 1.8, 1.3, psM('si'), 'f disc'); S.ell(2.2, 2.6, 2.1, 1.0, psM('si'), 'f disc'); B(1.6, 1.6, 0, 0.8, 0.8, 1.2, 'metal'); break;
    case 'model': { const cols = [[0.5, 3], [2, 4], [3.5, 2]]; cols.forEach(([x, n], ci) => { for (let i = 0; i < n; i++) { B(x, 0.5 + i * 0.9, 0, 0.4, 0.4, 0.4, ci === 1 ? 'acc' : 'opt'); if (ci < 2) for (let j = 0; j < cols[ci + 1][1]; j++) L([x + 0.4, 0.7 + i * 0.9, 0.2], [cols[ci + 1][0], 0.7 + j * 0.9, 0.2], 'fib'); } }); break; }
    case 'dna': for (let t = 0; t < 12; t++) { const a = t * 0.6, z = t * 0.32; L([1 + Math.cos(a), 1 + Math.sin(a), z], [1 + Math.cos(a + 0.6), 1 + Math.sin(a + 0.6), z + 0.32], 'flow'); L([1 - Math.cos(a), 1 - Math.sin(a), z], [1 - Math.cos(a + 0.6), 1 - Math.sin(a + 0.6), z + 0.32], 'etr'); if (t % 2 === 0) L([1 + Math.cos(a), 1 + Math.sin(a), z], [1 - Math.cos(a), 1 - Math.sin(a), z], 'ln'); } break;
    case 'cell': S.ell(2, 2, 0, 2, psM('grn'), 'f disc'); S.ell(2.3, 1.8, 0.05, 0.8, psM('acc'), 'f'); break;
    case 'pill': B(0, 0, 0, 1.6, 1, 0.9, 'acc'); B(1.6, 0, 0, 1.6, 1, 0.9, 'disc'); break;
    case 'syringe': B(0, 0, 0.5, 4, 0.7, 0.7, 'disc'); B(-1, 0.15, 0.65, 1, 0.4, 0.4, 'metal'); L([4, 0.35, 0.85], [5.4, 0.35, 0.85], 'ln thick'); B(1, 0.05, 0.55, 2, 0.6, 0.6, 'opt'); break;
    case 'receptor': B(0, 0, 0, 5, 3, 0.4, 'org'); L([2.5, 1.5, 0.4], [2.5, 1.5, 1.6], 'ln thick'); L([2.5, 1.5, 1.6], [2.0, 1.5, 2.3], 'ln thick'); L([2.5, 1.5, 1.6], [3.0, 1.5, 2.3], 'ln thick'); S.ell(2.5, 1.5, 2.6, 0.35, psM('acc'), 'f'); break;
    case 'organ': S.ell(2, 2, 0, 2.1, psM('red'), 'f disc'); S.ell(3.3, 2.6, 0.1, 1.2, `color-mix(in srgb, var(--bear) 70%, var(--bg))`, 'f disc'); break;
    case 'scan': B(0, 0, 0, 3.6, 0.3, 2.6, 'dark'); [[0.3, 1.2], [1, 1.2], [1.3, 2.1], [1.6, 0.6], [1.9, 1.2], [3.3, 1.2]].reduce((a, b) => { L([a[0], 0.31, a[1]], [b[0], 0.31, b[1]], 'flow'); return b; }); break;
    case 'arm': B(0, 0, 0, 2, 2, 0.6, 'metal'); B(0.7, 0.7, 0.6, 0.6, 0.6, 2.4, 'grey'); [[3.2, 0.2], [3.4, 1.0], [3.2, 1.8]].forEach(q => L([1, 1, 3], [q[0], q[1], 1.4], 'arm')); break;
    default: B(0, 0, 0, 3, 3, 0.3, 'sub'); B(0.7, 0.7, 0.3, 1.6, 1.6, 0.45, 'dark');
  }
}
function psRack(p) {
  const S = psScene(), pins = [], trays = plabFin(p.trays) ? p.trays : 18, sw = plabFin(p.sw) ? p.sw : 0, pw = plabFin(p.pwr) ? p.pwr : 4;
  const w = 2.6, d = 2.2, h = 9, slots = trays + sw + pw, sh = (h - 0.5) / Math.max(1, slots);
  S.box(0, 0, 0, w, d, h, 'metal');
  const order = [].concat(Array(Math.ceil(pw / 2)).fill('p'), Array(Math.ceil(trays / 2)).fill('c'), Array(sw).fill('s'), Array(Math.floor(trays / 2)).fill('c'), Array(Math.floor(pw / 2)).fill('p'));
  let z = h - 0.25;
  order.forEach(k => { const z1 = z - sh + 0.04; S.poly([S.P(0.15, d, z1), S.P(w - 0.15, d, z1), S.P(w - 0.15, d, z - 0.04), S.P(0.15, d, z - 0.04)], k === 'c' ? psM('gold') : k === 's' ? psM('opt') : psM('grey'), 'f slot'); z -= sh; });
  if (p.cool === 'liquid') { S.line([w, 0.5, 0.3], [w, 0.5, h - 0.3], 'pipe c'); S.line([w, 1.0, 0.3], [w, 1.0, h - 0.3], 'pipe h'); S.line([w, 0.5, 0.3], [w + 1.4, 0.5, 0.3], 'pipe c'); S.line([w, 1.0, 0.3], [w + 1.4, 1.0, 0.3], 'pipe h'); }
  S.pin(w - 0.2, d, h * 0.7); pins.push(`${plabFin(p.trays) ? p.trays + ' ' : ''}${p.tray_lab || 'compute trays'}`);
  if (sw) { S.pin(w - 0.2, d, h * 0.5); pins.push(`${sw} ${p.sw_lab || 'switch trays'} — tie every chip into one machine`); }
  if (plabFin(p.pwr) || p.kw) { S.pin(w - 0.2, d, h - 0.4); pins.push(`${plabFin(p.pwr) ? p.pwr + ' power shelves' : 'Power shelves'}${p.kw ? ' · ' + p.kw + ' per rack' : ''}`); }   // counts only when the data has them
  if (p.cool) { S.pin(w, 0.75, h * 0.25); pins.push(p.cool === 'liquid' ? 'Liquid cooling: cold in, hot out through every tray' : 'Air cooled'); }
  return { svg: S.svg('rack', 380), pins };
}
function psHall(p) {
  const S = psScene(), rows = Math.min(6, plabFin(p.rows) ? p.rows : 4), per = Math.min(12, plabFin(p.per) ? p.per : 10), items = [];
  S.box(-0.5, -0.5, -0.2, per * 1.0 + 1, rows * 3.0 + 0.6, 0.2, 'ip');
  for (let r = 0; r < rows; r++) for (let i = 0; i < per; i++) items.push([i * 1.0, r * 3.0, 0, 0.8, 1.3, 2.1, r % 2 ? 'metal' : 'dark']);
  psDraw(S, items);
  for (let r = 0; r < rows; r++) S.line([0, r * 3.0 + 1.3, 2.15], [per * 1.0 - 0.2, r * 3.0 + 1.3, 2.15], 'pipe c');
  S.pin(per - 0.5, rows * 3.0 - 1.6, 2.1);
  return { svg: S.svg('hall', 320), pins: [`${p.lab || 'AI data hall'}${p.mw ? ' · ' + p.mw : ''}${p.gpu ? ' · ' + p.gpu : ''}`] };
}
function psDrive(p) {
  const S = psScene(), n = Math.min(10, plabFin(p.platters) ? p.platters : 9), hamr = /hamr/i.test(p.tech || ''), pins = [];
  S.box(0, 0, 0, 8.5, 6.4, 0.6, 'metal');
  let z = 0.7;
  for (let i = 0; i < n; i++) { S.ell(3.4, 3.2, z, 2.75, psM('disc'), 'f disc'); z += 0.26; }
  S.ell(3.4, 3.2, z - 0.25, 0.45, psM('metal'), 'f');
  S.line([7.4, 5.4, z - 0.2], [4.4, 1.3, z - 0.2], 'arm');
  S.box(4.1, 1.0, z - 0.3, 0.5, 0.5, 0.25, hamr ? 'org' : 'dark', { glow: hamr });
  if (hamr) S.g.push((() => { const q = S.P(4.35, 1.25, z - 0.3); return `<circle cx="${q[0].toFixed(1)}" cy="${q[1].toFixed(1)}" r="9" class="halo"/>`; })());
  S.text(3.4, 3.2, z + 0.5, String(p.lab || '').slice(0, 28), 'il big');
  S.pin(6.1, 3.2, 0.7 + n * 0.13); pins.push(`${plabFin(p.platters) ? p.platters + ' platters' : 'Platters'}${p.per ? ' · ' + p.per : ''}`);
  S.pin(4.35, 1.25, z - 0.1); pins.push(hamr ? 'HAMR head: a tiny laser heats each bit spot so grains can be smaller' : 'Read/write head on the actuator arm');
  if (plabObj(p.vs).lab) pins.push(`Before: ${p.vs.lab}`);
  return { svg: S.svg('drive', 320), pins };
}
function psScenePic(sc) {
  const p = plabObj(sc && sc.p), k = sc && sc.kind;
  return k === 'pkg' ? psPkg(p) : k === 'stack' ? psStack(p) : k === 'rack' ? psRack(p) : k === 'hall' ? psHall(p) : k === 'drive' ? psDrive(p) : null;
}

/* ───────────── blocks: scene card, evolution, chain, roadmap grid, leap ───────────── */
function psEvoHtml(sc) {
  const p = plabObj(sc.p), st = plabArr(p.steps).slice(0, 5), vmax = Math.max(1e-9, ...st.map(s => (plabFin(s.v) ? s.v : 0)));
  return `<div class="ps-evo" style="--n:${st.length}">${st.map((s, i) => `<div class="ps-step${i === st.length - 1 ? ' last' : ''}">
      <div class="ps-sp">${plabTry(() => psEvoStep(s, p.mode), '')}</div><b>${plabX(s.t || '')}</b><span class="y">${plabX(s.y || '')}</span>
      ${plabFin(s.v) ? `<div class="ps-mbar"><i style="width:${Math.max(6, s.v / vmax * 100).toFixed(0)}%"></i></div><span class="v">${plabpFmt(s.v)} ${plabX(p.u || '')}</span>` : ''}
      ${s.note ? `<span class="nt">${plabX(s.note)}</span>` : ''}</div>`).join('')}</div>${p.metric ? `<div class="ps-evom">${plabX(p.metric)}${p.u ? ' (' + plabX(p.u) + ')' : ''} — ${p.better === 'higher' ? 'longer' : 'shorter'} bar = better</div>` : ''}`;
}
function psChainHtml(sc) {
  const p = plabObj(sc.p), nodes = plabArr(p.nodes).slice(0, 8);
  return `<div class="ps-chain">${nodes.map(nd => { const S = psScene(); psIconInto(S, psIconKind(nd.n, nd.icon)); return `<div class="ps-node${nd.me ? ' me' : ''}"><div class="ic">${S.svg('ico', 70)}</div><b>${plabX(nd.n || '')}</b>${nd.d ? `<span>${plabX(nd.d)}</span>` : ''}</div>`; }).join('<i class="ps-arw" aria-hidden="true"></i>')}</div>`;
}
function psSceneHtml(sc, spec) {
  if (!sc || !sc.kind) return '';
  let pic = '', pins = [];
  if (sc.kind === 'evo') pic = psEvoHtml(sc);
  else if (sc.kind === 'chain') pic = psChainHtml(sc);
  else { const r = plabTry(() => psScenePic(sc), null); if (r) { pic = `<div class="ps-stage">${r.svg}</div>`; pins = r.pins; } }
  if (!pic) return '';
  const notes = pins.map((t, i) => [i + 1, t]).concat(plabArr(sc.pins).map(x => ['•', x.t || x]));   // bullets = notes with no marker
  const sp = plabArr(spec).slice(0, 4);
  const side = (sp.length ? `<div class="ps-spec">${sp.map(s => `<div class="ps-sv"><b>${plabX(s.v || '')}</b><span>${plabX(s.k || '')}</span>${s.x ? `<em>${plabX(s.x)}</em>` : ''}</div>`).join('')}</div>` : '')
    + (notes.length ? `<ol class="ps-pins">${notes.map(([n, t]) => `<li class="${n === '•' ? 'x' : ''}"><i>${n}</i>${plabX(t)}</li>`).join('')}</ol>` : '');
  const wide = sc.kind === 'evo' || sc.kind === 'chain';
  return `<div class="ps-scene${wide ? ' wide' : ''}"><div class="ps-pic">${sc.t ? `<div class="ps-st">${plabX(sc.t)}</div>` : ''}${pic}${sc.cap ? `<p class="ps-cap">${plabX(sc.cap)}</p>` : ''}</div>${side ? `<div class="ps-side">${side}</div>` : ''}</div>`;
}
function psGridHtml(g) {
  const lanes = plabArr(g.lanes).slice(0, 6), cols = plabArr(g.cols).slice(0, 5), cells = plabArr(g.cells);
  if (!lanes.length || !cols.length || !cells.length) return '';
  let h = `<div class="ps-grid" style="grid-template-columns:minmax(78px,.7fr) repeat(${cols.length},minmax(124px,1fr))">`;
  cols.forEach((c, i) => { h += `<div class="ps-yr" style="grid-row:1;grid-column:${i + 2}">${plabX(c)}</div>`; });
  plabArr(g.fam).forEach(f => { if (plabFin(f.c0)) h += `<div class="ps-fam" style="grid-row:2;grid-column:${f.c0 + 2}/${(plabFin(f.c1) ? f.c1 : f.c0) + 3}">${plabX(f.n || '')}</div>`; });
  lanes.forEach((ln, li) => {
    h += `<div class="ps-lane" style="grid-row:${li + 3};grid-column:1">${plabX(ln)}</div>`;
    cols.forEach((c, ci) => {
      const cs = cells.filter(x => x.l === li && x.c === ci);
      h += `<div class="ps-cell" style="grid-row:${li + 3};grid-column:${ci + 2}">${cs.map(x => `<div class="ps-tile st-${plabX(x.st || 'planned')}" data-tip="${plabX(`${x.n} · ${x.s || ''} · ${x.st || ''}`)}"><i></i><b>${plabX(x.n || '')}</b>${x.s ? `<span>${plabX(x.s)}</span>` : ''}</div>`).join('')}</div>`;
    });
  });
  return `<div class="blg-scroll">${h}</div></div><div class="ps-gleg"><span><i class="st-shipped"></i>shipped</span><span><i class="st-ramp"></i>ramping</span><span><i class="st-announced"></i>announced</span><span><i class="st-planned"></i>planned</span></div>`;
}
function psLeapHtml(lp) {
  const it = plabArr(lp.items).filter(x => plabFin(x.a) && plabFin(x.b) && x.a > 0).slice(0, 5), sc = plabObj(lp.scale);
  if (!it.length && !(plabFin(sc.a) && plabFin(sc.b))) return '';
  const rows = it.map(x => { const m = Math.max(x.a, x.b), mul = x.b / x.a; return `<div class="ps-lr"><span class="k">${plabX(x.k)}</span>
    <div class="bars"><div class="a"><i style="width:${(x.a / m * 100).toFixed(0)}%"></i><em>${plabpFmt(x.a)} ${plabX(x.u || '')}</em></div><div class="b"><i style="width:${(x.b / m * 100).toFixed(0)}%"></i><em>${plabpFmt(x.b)} ${plabX(x.u || '')}</em></div></div>
    <b class="${mul >= 1 ? 'up' : 'dn'}">×${mul >= 10 ? Math.round(mul) : mul.toFixed(1)}</b></div>`; }).join('');
  let sq = '';
  if (plabFin(sc.a) && plabFin(sc.b) && sc.a > 0 && sc.b > 0) {
    const big = Math.max(sc.a, sc.b), side = v => Math.max(14, Math.sqrt(v / big) * 132);
    sq = `<div class="ps-sq"><div class="lab">${plabX(sc.k || '')} — drawn to scale</div><div class="row"><div><i style="width:${side(sc.a).toFixed(0)}px;height:${side(sc.a).toFixed(0)}px" class="a"></i><b>${plabpFmt(sc.a)} ${plabX(sc.u || '')}</b><span>${plabX(lp.a || '')}</span></div>
      <div><i style="width:${side(sc.b).toFixed(0)}px;height:${side(sc.b).toFixed(0)}px" class="b"></i><b>${plabpFmt(sc.b)} ${plabX(sc.u || '')}</b><span>${plabX(lp.b || '')}</span></div></div></div>`;
  }
  return `<div class="ps-leap"><div class="ps-lh"><span class="a">${plabX(lp.a || 'before')}</span><i>→</i><span class="b">${plabX(lp.b || 'next')}</span></div>${rows}${sq}</div>`;
}

/* ───────────── the story page ───────────── */
function plabsBar(on) {
  return `<div class="cmp-seg ps-view" role="tablist" aria-label="Page view"><button type="button" data-ps-view="story" class="${on === 'story' ? 'on' : ''}" data-tip="Pictures first: what it makes, how it works, every generation, output, buyers, position">◈ Visual story</button><button type="button" data-ps-view="classic" class="${on === 'classic' ? 'on' : ''}" data-tip="The full written profile: products, chain, moat, roadmap, race, management">☰ Classic</button></div>`;
}
const psCh = (n, k, h, body, cls) => `<section class="cv-card ps-ch${cls ? ' ' + cls : ''}"><div class="ps-kick"><i>${n}</i>${k}</div>${h ? `<h2 class="ps-h">${plabX(h)}</h2>` : ''}${body}</section>`;
function plabsHtml(S, P) {
  const key = PLAB.sym, X = PLABP.co[key] ? plabpDerive(PLABP.co[key]) : null, V = plabsVis(key), st = plabArr(V.story), v = plabObj(P.verdict), out = [];
  let chn = 0; const ch = (k, h, body, cls) => psCh(++chn, k, h, body, cls);   // numbers run on when a chapter has nothing to show
  out.push(`<div class="ps-top">${plabsBar('story')}<span class="muted">${plabX(plabSym(key))} in six pictures · numbers carry their source in Classic and Production</span></div>`);
  /* 1 what it makes */
  const prods = plabArr(P.products);
  const lineup = prods.length ? `<div class="ps-line">${prods.map(p => `<span class="ps-pc st-${PLAB_STAGES.indexOf(p.stage) >= 4 ? 'shipped' : PLAB_STAGES.indexOf(p.stage) >= 3 ? 'ramp' : 'planned'}" data-tip="${plabX((p.cat ? p.cat + ' · ' : '') + (PLAB_STAGE_LAB[p.stage] || p.stage || '') + (plabFin(p.share) ? ' · ' + plabPct01(p.share) + ' of revenue' : '') + ' — ' + (p.what || ''))}">${plabX(p.name)}</span>`).join('')}</div>` : '';
  const alt = X && plabArr(X.arch).length ? `<details class="plab-more"><summary>Block diagram (flagship vs predecessor)</summary>${plabTry(() => plabpArchHtml(X), '')}</details>` : '';
  out.push(ch('What it makes', st[0] || v.one, `${plabTry(() => psSceneHtml(V.hero, V.hero && V.hero.spec), '')}${lineup}${alt}${prods.length ? `<details class="plab-more"><summary>Every product: stage, revenue share, how it works</summary>${plabTry(() => plabpPortfolioHtml(P), '')}</details>` : ''}`, 'hero'));
  /* 2 how it works */
  if (V.how) out.push(ch('How it works', st[1] || '', plabTry(() => psSceneHtml(V.how, null), '')));
  /* 3 every generation */
  const grid = V.grid ? plabTry(() => psGridHtml(V.grid), '') : '', leap = V.leap ? plabTry(() => psLeapHtml(V.leap), '') : '';
  const gens = X ? plabArr(X.gens) : [];
  if (grid || leap || gens.length) out.push(ch('Every generation', st[2] || '', `${grid}${leap ? `<div class="ps-leapw">${leap}</div>` : ''}${gens.length ? `<details class="plab-more"><summary>Full spec table, generation by generation</summary>${plabTry(() => plabpGensHtml(X), '')}</details>` : ''}`));
  /* 4 how much it makes */
  const ramp = X ? plabArr(X.ramp).filter(r => r && r.prod && (plabObj(r.plan).s || plabObj(r.act).s || plabObj(r.plan).v)) : [];
  if (!X) out.push(ch('How it is doing', '', `<p class="ps-cap">Live numbers from TradingView (refreshed nightly). Production, capacity and customer splits are researched for US AI hardware first.</p>${plabTry(() => plabTilesHtml(S, P, PLAB.fin[S.symbol]), '')}`));
  else out.push(ch('How much it makes', X.headline || '', `${plabTry(() => plabpStripHtml(S, X).replace(/^<section class="cv-card pp-strip">/, '<div class="pp-strip ps-in">').replace(/<\/section>$/, '</div>'), '')}
    ${ramp.length ? `<div class="ps-sub">Production timeline — plan vs what happened</div>${plabpSlot('ps-ramp-' + (++PLABS.n), W => plabpGantt(W, ramp), 40 + ramp.length * 30)}` : ''}`));
  /* 5 who buys it */
  const cu = X ? plabTry(() => plabpCustHtml(X), '') : psProfileCust(P);
  if (cu) out.push(ch('Who buys it', '', cu.replace(/^<section class="cv-card pp-cust">/, '<div class="pp-cust ps-in">').replace(/<\/section>$/, '</div>')));
  /* 6 where it stands */
  const stc = PLAB_STANCE[v.stance] || ['—', 'chip-grey', ''], m = plabObj(P.moat), bn = plabObj(plabObj(P.chain).bottleneck);
  const pills = `<div class="ps-pills"><div><span>Role</span><b>${plabX(stc[0])}</b></div><div><span>Position</span><b>${plabX(PLAB_POS[v.position] || '—')}</b></div><div><span>Moat</span><b>${plabFin(m.score) ? m.score + '/10' : '—'}</b>${plabBar(m.score, 10, 'acc')}</div><div><span>Bottleneck</span><b>${plabYpn(bn.is)[0]}</b></div></div>`;
  out.push(ch('Where it stands', v.gap || '', `${pills}${plabTry(() => plabChainHtml(S, P).replace(/^<section class="cv-card plab-chain">/, '<div class="plab-chain ps-in">').replace(/<\/section>$/, '</div>'), '')}
    <details class="plab-more"><summary>Moat · race · management · leaders · risks · sources</summary>${[() => plabMoatHtml(P), () => plabRaceHtml(S, P), () => plabMgmtHtml(P), () => plabLeadersHtml(P), () => plabRisksHtml(P), () => plabSourcesHtml(P)].map(f => plabTry(f, '')).join('')}</details>`));
  return out.join('');
}

function psProfileCust(P) {                        // no production research: the profile's disclosed customer shares
  const c = plabArr(plabObj(P.chain).customers).filter(r => r && r.name && plabFin(r.share)).sort((a, b) => b.share - a.share);
  if (!c.length) return '';
  const mx = Math.max(...c.map(r => r.share));
  return `<div class="pp-cust ps-in"><div class="pp-cbars"><div class="lab">Share of revenue, from the filing</div>${c.map(r => `<div class="pp-cb"><span class="n">${plabCo(r.sym, r.name)}</span><span class="b"><i style="width:${(r.share / mx * 100).toFixed(0)}%"></i></span><b>${Math.round(r.share * 100)}%</b><span class="bb"></span>${r.note ? `<span class="muted nn">${plabX(r.note)}</span>` : ''}</div>`).join('')}</div></div>`;
}
/* Classic view: the toggle on top + Anatomy gets Picture · Blocks when a scene exists */
if (typeof plabpCoHtml === 'function') {
  const _co = plabpCoHtml;
  window.plabpCoHtml = plabpCoHtml = function (S, P) { const html = _co(S, P); return plabsVis(PLAB.sym) ? `<div class="ps-top">${plabsBar('classic')}</div>` + html : html; };
}
if (typeof plabpArchHtml === 'function') {
  const _arch = plabpArchHtml;
  window.plabpArchHtml = plabpArchHtml = function (X) {
    const blocks = _arch(X), V = plabsVis(PLAB.sym), sc = V && [V.hero, V.how].find(s => s && /pkg|stack|rack|drive|hall/.test(s.kind));
    if (!sc || PLABS.view !== 'classic' || !blocks) return blocks;
    const pic = plabTry(() => psSceneHtml(sc, sc.spec), '');
    return blocks.replace('<div class="blg-head">', `<div class="blg-head"><div class="cmp-seg ps-alt"><button type="button" data-ps-alt="pic" class="on">Picture</button><button type="button" data-ps-alt="blk">Blocks</button></div>`)
      .replace('<div class="pp-arow">', `<div class="ps-altpic">${pic}</div><div class="pp-arow ps-altblk">`).replace('<section class="cv-card pp-arch">', '<section class="cv-card pp-arch ps-showpic">');
  };
}
document.addEventListener('click', e => {
  const t = e.target.closest ? e.target.closest('[data-ps-view], [data-ps-alt]') : null;
  if (!t) return;
  e.preventDefault();
  if (t.dataset.psAlt) { const sec = t.closest('section'); if (sec) { sec.classList.toggle('ps-showpic', t.dataset.psAlt === 'pic'); sec.querySelectorAll('[data-ps-alt]').forEach(b => b.classList.toggle('on', b === t)); } return; }
  PLABS.view = t.dataset.psView === 'classic' ? 'classic' : 'story';
  try { localStorage.setItem('plab.view.v1', PLABS.view); } catch (x) { /* private mode */ }
  plabTry(plabPaint);
});
