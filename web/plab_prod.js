/* ▤ PRODUCT LAB ▸ PRODUCTION + visual product page (2026-11-28).
   Owner: "Product page is text heavy — change it to good UI, charts or interactive … understand companies' QoQ and YoY
   production capabilities, how much it's ramping up, how it's split across products, the road map (planned timeline vs
   any delay, e.g. 800G → 1.6T, NPO / CPO) … separately how production is split across customers."
   Hook-in for company_product.js (every call there is guarded with typeof, so the tab works without this file).
   Data: web/data/plab/prod/<SYM>.json + index.json from pipeline/build_plab_prod.py; lanes write state/plab/prod/P<nn>.json
   to state/briefs/plab-production-schema.md. Resume: state/PLAB_PRODUCTION_STATE.md.
   Adds to the Product tab:
     company page — Products as a lifecycle board (click a row for how it works), Anatomy (block diagram of the flagship
                    next to its predecessor), Generation leap (spec matrix with inline bars and ×), a Production strip
     Production   — output per quarter / year split by product (QoQ, YoY; estimates hatched, forward faded), revenue mix,
                    capacity, production timeline (plan vs actual, slip in months), technology transitions, customers
     Buyers       — who buys from whom: customers × covered suppliers, share of each supplier's output */

const PLABP = { idxP: null, idx: undefined, co: {}, pend: {}, per: null, mix: 'abs', ronly: false, draw: {}, hz: 0 };
if (typeof PLAB_PAGES !== 'undefined' && !PLAB_PAGES.some(p => p[0] === 'prod')) PLAB_PAGES.splice(1, 0, ['prod', 'Production']);   // Buyers moved to All companies (plab_boards.js)

const PLABP_PAL = ['var(--accent)', 'var(--cvc-orange,#d9701a)', 'var(--bull)', 'var(--amber)', 'color-mix(in srgb, var(--accent) 42%, var(--bg))',
  'var(--bear)', 'color-mix(in srgb, var(--cvc-orange,#d9701a) 45%, var(--bg))', 'color-mix(in srgb, var(--bull) 45%, var(--bg))', 'color-mix(in srgb, var(--text) 55%, var(--bg))'];
const PLABP_GRP = /other|unnamed|undisclosed|\bgroup\b|hyperscal|\bCSPs?\b|^(top|five|four|three|two|\d)\b|customers?\s*[A-Z0-9]?$/i;   // not one company
const PLABP_OTHER = 'color-mix(in srgb, var(--muted) 38%, var(--bg))';
const PLABP_B = { r: ['reported', 'chip-green', 'reported by the company (filing, release, call or deck)'], g: ['guided', 'chip-blue', 'company guidance or plan'], d: ['derived', 'chip-grey', 'worked out from reported figures'], e: ['estimate', 'chip-amber', 'a named third party\'s estimate (see the source)'] };
const PLABP_ST = { on_time: ['on time', 'chip-green'], early: ['early', 'chip-green'], slipped: ['slipped', 'chip-amber'], pending: ['not yet', 'chip-blue'], cancelled: ['cancelled', 'chip-grey'] };

/* ---------- data ---------- */
function plabpLoadIdx() {
  if (!PLABP.idxP) PLABP.idxP = fetch('data/plab/prod/index.json', { cache: 'no-store' }).then(r => (r.ok ? r.json() : null)).catch(() => null)
    .then(d => { PLABP.idx = d && d.rows ? d : null; return PLABP.idx; });
  return PLABP.idxP;
}
function plabpLoad(sym) {
  if (!sym) return Promise.resolve(null);
  if (PLABP.co[sym] !== undefined) return Promise.resolve(PLABP.co[sym]);
  if (!PLABP.pend[sym]) PLABP.pend[sym] = fetch('data/plab/prod/' + encodeURIComponent(sym) + '.json', { cache: 'no-store' })
    .then(r => (r.ok ? r.json() : null)).catch(() => null).then(d => { PLABP.co[sym] = d || null; delete PLABP.pend[sym]; return PLABP.co[sym]; });
  return PLABP.pend[sym];
}
const plabpHas = sym => !!(sym && PLABP.idx && PLABP.idx.rows && PLABP.idx.rows[sym]);
function plabpPrep(key) { return plabpLoadIdx().then(() => (plabpHas(key) ? plabpLoad(key) : null)); }
function plabpReady(key) { return PLABP.idx !== undefined && (!plabpHas(key) || PLABP.co[key] !== undefined); }
const plabpX = () => (PLAB.sym && PLABP.co[PLAB.sym]) || null;

/* ---------- formatting ---------- */
function plabpFmt(v, unit) {
  if (!plabFin(v)) return '—';
  const u = String(unit || ''), a = Math.abs(v);
  if (/^share$|^0.?1$/i.test(u)) return Math.round(v * 100) + '%';
  if (/USD\s*m/i.test(u)) return plabMoney(v * 1e6, 'USD');
  if (/USD\s*(bn|b)\b/i.test(u)) return plabMoney(v * 1e9, 'USD');
  if (a >= 1e6) return (v / 1e6).toFixed(a >= 1e7 ? 0 : 1) + 'M';
  if (a >= 1e4) return (v / 1e3).toFixed(a >= 1e5 ? 0 : 1) + 'k';
  if (a >= 100) return Math.round(v).toLocaleString('en-US');
  return String(+v.toFixed(a >= 10 ? 1 : 2));
}
const plabpUnit = u => (/USD\s*(m|bn|b)\b/i.test(String(u || '')) ? '' : String(u || ''));
function plabpGr(a, b) { return plabFin(a) && plabFin(b) && b > 0 ? (a / b - 1) * 100 : null; }
function plabpGrTxt(g) { return plabFin(g) ? `${g >= 0 ? '+' : '−'}${Math.abs(g) >= 100 ? Math.round(Math.abs(g)) : Math.abs(g).toFixed(Math.abs(g) >= 10 ? 0 : 1)}%` : '—'; }
function plabpT(p) {
  const s = String(p || ''); let m = /^(\d{4})Q([1-4])$/.exec(s);
  if (m) return +m[1] + (m[2] - 1) / 4 + 0.125;
  m = /^(\d{4})$/.exec(s); if (m) return +m[1] + 0.5;
  return plabWhenNum(s);
}
function plabpQLab(p) { const m = /^(\d{4})Q([1-4])$/.exec(String(p || '')); return m ? `Q${m[2]} ’${m[1].slice(2)}` : plabX(p); }
function plabpSrcs(X, ids) {
  const arr = Array.isArray(ids) ? ids : plabFin(ids) ? [ids] : [];
  return arr.map(id => { const s = plabArr(X.sources).find(x => x.id === id); return s ? `<a class="plab-src" href="${plabX(s.u || '#')}" target="_blank" rel="noopener" data-tip="${plabX((s.t || '') + (s.d ? ' · ' + plabDate(s.d) : '') + (s.kind ? ' · ' + s.kind : ''))}">${id}</a>` : ''; }).join('');
}
const plabpBChip = b => (PLABP_B[b] ? plabChip(PLABP_B[b][0], PLABP_B[b][1], PLABP_B[b][2]) : '');
function plabpKeys(rows) {                         // stable key order: first appearance; "Other…" last
  const ks = [];
  rows.forEach(r => Object.keys(plabObj(r.v)).forEach(k => { if (!ks.includes(k)) ks.push(k); }));
  return ks.filter(k => !/^other|other$|\/other/i.test(k)).concat(ks.filter(k => /^other|other$|\/other/i.test(k)));
}
function plabpCols(keys) { const m = {}; let i = 0; keys.forEach(k => { m[k] = /^other|other$|\/other/i.test(k) ? PLABP_OTHER : /^total$/i.test(k) ? 'color-mix(in srgb, var(--accent) 35%, var(--bg))' : PLABP_PAL[i++ % PLABP_PAL.length]; }); return m; }
function plabpLeg(keys, col, extra) {
  return `<div class="pp-leg">${keys.map(k => `<span><i style="background:${col[k]}"></i>${plabX(k)}</span>`).join('')}${extra || ''}</div>`;
}
const PLABP_LEG_B = '<span class="muted"><i class="pp-hz"></i>estimate</span><span class="muted"><i class="pp-fw"></i>forward</span>';
function plabpNice(v) { if (!(v > 0)) return 1; const e = Math.pow(10, Math.floor(Math.log10(v))), f = v / e; return (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * e; }

/* ---------- measured charts: registered at paint, drawn at the container's width ---------- */
function plabpSlot(id, fn, h) { PLABP.draw[id] = fn; return `<div class="pp-chart" id="${id}" style="min-height:${h || 180}px"></div>`; }
function plabpRedraw() {
  Object.keys(PLABP.draw).forEach(id => {
    const el = document.getElementById(id);
    if (!el) { delete PLABP.draw[id]; return; }
    el.innerHTML = plabTry(() => PLABP.draw[id](Math.max(260, el.clientWidth || 600)), '');
  });
}

/* stacked bars: rows [{p, lab, sub, v{}, b, f, n, t}], keys, col → svg. o: {unit, pct, gr:'QoQ'|'YoY', H} */
function plabpStack(W, rows, keys, col, o) {
  const H = o.H || 210, ml = 42, mr = 6, mt = 30, mb = o.sub ? 32 : 22, f1 = v => v.toFixed(1), pid = 'pph' + (++PLABP.hz);
  const tot = r => { const s = keys.reduce((a, k) => a + (plabFin(plabObj(r.v)[k]) ? r.v[k] : 0), 0); return s || (plabFin(r.t) ? r.t : 0); };
  const tots = rows.map(tot), mx = o.pct ? 1 : plabpNice(Math.max(...tots) * 1.04);
  const n = rows.length, sw = (W - ml - mr) / n, bw = Math.min(48, Math.max(8, sw * 0.62));
  const y = v => mt + (1 - v / mx) * (H - mt - mb);
  let g = `<defs><pattern id="${pid}" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><rect width="1.4" height="5" class="hz"/></pattern></defs>`;
  [0, 0.5, 1].forEach(fr => { const v = mx * fr, yy = f1(y(v)); g += `<line x1="${ml}" x2="${W - mr}" y1="${yy}" y2="${yy}" class="${fr ? 'grid' : 'base'}"/><text x="${ml - 5}" y="${f1(y(v) + 3)}" class="ax" text-anchor="end">${o.pct ? Math.round(v * 100) + '%' : plabpFmt(v, o.unit)}</text>`; });
  const every = sw < 30 ? Math.ceil(30 / sw) : 1;
  rows.forEach((r, i) => {
    const cx = ml + sw * (i + 0.5), x = cx - bw / 2, T = tots[i];
    let acc = 0, segs = '';
    const tip = [`${r.lab}${r.fp ? ' (' + r.fp + ')' : ''}${r.f ? ' · forward' : ''} · ${PLABP_B[r.b] ? PLABP_B[r.b][0] : ''}`]
      .concat(keys.filter(k => plabFin(plabObj(r.v)[k])).map(k => `${k}: ${plabpFmt(r.v[k], o.unit)}${o.pct ? '' : ' ' + plabpUnit(o.unit)}${!o.pct && T ? ' (' + Math.round(r.v[k] / T * 100) + '%)' : ''}`));
    if (plabFin(r.yoy)) tip.push(`YoY ${plabpGrTxt(r.yoy)}`);
    if (r.n) tip.push(r.n);
    keys.forEach(k => {
      let v = plabObj(r.v)[k]; if (!plabFin(v) || v <= 0) return;
      if (o.pct) v = T ? v / T : 0;
      const y1 = y(acc + v), h = Math.max(0.5, y(acc) - y1);
      segs += `<rect x="${f1(x)}" y="${f1(y1)}" width="${f1(bw)}" height="${f1(h)}" style="fill:${col[k]}"/>`;
      if (r.b === 'e') segs += `<rect x="${f1(x)}" y="${f1(y1)}" width="${f1(bw)}" height="${f1(h)}" fill="url(#${pid})"/>`;
      acc += v;
    });
    if (!segs && plabFin(r.t)) { const y1 = y(o.pct ? 1 : r.t); segs = `<rect x="${f1(x)}" y="${f1(y1)}" width="${f1(bw)}" height="${f1(y(0) - y1)}" style="fill:${PLABP_PAL[0]}"/>`; }
    const top = y(o.pct ? 1 : T);
    g += `<g class="col${r.f ? ' fw' : ''}" data-tip="${plabX(tip.join(' · '))}"><rect x="${f1(cx - sw / 2)}" y="${mt - 26}" width="${f1(sw)}" height="${H - mt - mb + 26}" class="hit"/>${segs}${r.f ? `<rect x="${f1(x)}" y="${f1(top)}" width="${f1(bw)}" height="${f1(y(0) - top)}" class="fwo"/>` : ''}`;
    if (!o.pct && T) g += `<text x="${f1(cx)}" y="${f1(top - (o.gr ? 14 : 4))}" class="tv" text-anchor="middle">${plabpFmt(T, o.unit)}</text>`;
    if (!o.pct && o.gr && plabFin(r.gr)) g += `<text x="${f1(cx)}" y="${f1(top - 3)}" class="gr ${r.gr >= 0 ? 'up' : 'dn'}" text-anchor="middle">${plabpGrTxt(r.gr)}</text>`;
    if (i % every === 0 || i === n - 1) g += `<text x="${f1(cx)}" y="${H - mb + 13}" class="ax" text-anchor="middle">${plabX(r.lab)}</text>${o.sub && r.sub ? `<text x="${f1(cx)}" y="${H - mb + 25}" class="ax sub" text-anchor="middle">${plabX(r.sub)}</text>` : ''}`;
    g += '</g>';
  });
  return `<svg class="pp-svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${plabX(o.aria || 'stacked bars')}">${g}</svg>`;
}

/* lines over time: series [{name, col, pts[{p, v|sh, b}]}] → svg. o: {pct, unit, H} */
function plabpLines(W, series, o) {
  const H = o.H || 160, ml = 42, mr = 54, mt = 12, mb = 22, f1 = v => v.toFixed(1);
  const all = series.flatMap(s => s.pts.map(p => ({ t: plabpT(p.p), v: o.pct ? p.sh : p.v }))).filter(q => q.t != null && plabFin(q.v));
  if (!all.length) return '';
  let t0 = Math.min(...all.map(q => q.t)), t1 = Math.max(...all.map(q => q.t)); if (t1 - t0 < 1) { t0 -= 0.25; t1 += 0.25; }
  const mx = o.pct ? 1 : plabpNice(Math.max(...all.map(q => q.v)) * 1.05);
  const x = t => ml + (t - t0) / (t1 - t0) * (W - ml - mr), y = v => mt + (1 - v / mx) * (H - mt - mb);
  let g = '';
  [0, 0.5, 1].forEach(fr => { const v = mx * fr; g += `<line x1="${ml}" x2="${W - mr}" y1="${f1(y(v))}" y2="${f1(y(v))}" class="${fr ? 'grid' : 'base'}"/><text x="${ml - 5}" y="${f1(y(v) + 3)}" class="ax" text-anchor="end">${o.pct ? Math.round(v * 100) + '%' : plabpFmt(v, o.unit)}</text>`; });
  for (let yr = Math.ceil(t0); yr <= Math.floor(t1); yr++) g += `<line x1="${f1(x(yr))}" x2="${f1(x(yr))}" y1="${mt}" y2="${H - mb}" class="yr"/><text x="${f1(x(yr))}" y="${H - 6}" class="ax" text-anchor="middle">${yr}</text>`;
  const dt = new Date(), now = dt.getFullYear() + (dt.getMonth() + 0.5) / 12;
  if (now > t0 && now < t1) g += `<line x1="${f1(x(now))}" x2="${f1(x(now))}" y1="${mt}" y2="${H - mb}" class="now"/>`;
  series.forEach(s => {
    const pts = s.pts.map(p => ({ t: plabpT(p.p), v: o.pct ? p.sh : p.v, b: p.b, p: p.p })).filter(q => q.t != null && plabFin(q.v)).sort((a, b) => a.t - b.t);
    for (let i = 1; i < pts.length; i++) {
      const a = pts[i - 1], b = pts[i], est = b.b === 'e' || b.b === 'g' || b.t > now;
      g += `<line x1="${f1(x(a.t))}" y1="${f1(y(a.v))}" x2="${f1(x(b.t))}" y2="${f1(y(b.v))}" class="ln${est ? ' est' : ''}" style="stroke:${s.col}"/>`;
    }
    pts.forEach(q => { g += `<circle cx="${f1(x(q.t))}" cy="${f1(y(q.v))}" r="3.2" class="${q.b === 'e' || q.b === 'g' ? 'hol' : ''}" style="stroke:${s.col};fill:${q.b === 'e' || q.b === 'g' ? 'var(--bg)' : s.col}" data-tip="${plabX(`${s.name} · ${plabpQLab(q.p)} · ${o.pct ? Math.round(q.v * 100) + '%' : plabpFmt(q.v, o.unit) + ' ' + plabpUnit(o.unit)} · ${PLABP_B[q.b] ? PLABP_B[q.b][0] : ''}`)}"/>`; });
    const l = pts[pts.length - 1];
    if (l) g += `<text x="${f1(x(l.t) + 6)}" y="${f1(y(l.v) + 3)}" class="tv" style="fill:${s.col}">${o.pct ? Math.round(l.v * 100) + '%' : plabpFmt(l.v, o.unit)}</text>`;
  });
  return `<svg class="pp-svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${plabX(o.aria || 'lines')}">${g}</svg>`;
}

/* production timeline: planned window (outline) vs what happened (filled), slip arrow in months */
function plabpGantt(W, rows) {
  const nar = W < 560, lw = nar ? 0 : Math.min(190, W * 0.26), rw = 96, rh = nar ? 44 : 30, mt = 20, f1 = v => v.toFixed(1);
  const dt = new Date(), now = dt.getFullYear() + (dt.getMonth() + (dt.getDate() - 0.5) / 31) / 12;
  const R = rows.map(r => {
    const pl = plabObj(r.plan), ac = plabObj(r.act);
    return { r, ps: plabWhenNum(pl.s), pv: plabWhenNum(pl.v), as: plabWhenNum(ac.s), av: plabWhenNum(ac.v) };
  });
  const ts = R.flatMap(q => [q.ps, q.pv, q.as, q.av]).filter(v => v != null).concat([now]);
  const t0 = Math.floor(Math.min(...ts) * 2) / 2 - 0.1, t1 = Math.ceil(Math.max(...ts) * 2) / 2 + 0.1;
  const x0 = lw + 6, x1 = W - rw - 4, x = t => x0 + (t - t0) / (t1 - t0) * (x1 - x0), H = mt + R.length * rh + 6;
  let g = '';
  for (let yr = Math.ceil(t0); yr <= t1; yr++) g += `<line x1="${f1(x(yr))}" x2="${f1(x(yr))}" y1="${mt - 4}" y2="${H - 4}" class="yr"/><text x="${f1(x(yr) + 3)}" y="${mt - 8}" class="ax">${yr}</text>`;
  g += `<line x1="${f1(x(now))}" x2="${f1(x(now))}" y1="${mt - 4}" y2="${H - 4}" class="now"/><text x="${f1(x(now))}" y="10" class="ax now" text-anchor="middle">today</text>`;
  R.forEach((q, i) => {
    const r = q.r, y0 = mt + i * rh + (nar ? 14 : 0), st = PLABP_ST[r.st] || ['', 'chip-grey'], lab = plabX(r.prod || '');
    const slip = plabFin(r.slip) ? r.slip : null, bad = r.st === 'slipped';
    const tip = plabX(`${r.prod}: planned ${plabObj(r.plan).s ? plabWhenLab(r.plan.s) : 'not dated'}${plabObj(r.plan).v ? ' → volume ' + plabWhenLab(r.plan.v) : ''}${plabObj(r.plan).d ? ' (said ' + plabDate(r.plan.d) + ')' : ''} · actual ${plabObj(r.act).s ? plabWhenLab(r.act.s) : 'not yet'}${plabObj(r.act).v ? ' → volume ' + plabWhenLab(r.act.v) : ''}${slip ? ' · slip ' + slip + ' mo' : ''}${r.why ? ' · ' + r.why : ''}`);
    g += `<g data-tip="${tip}"><rect x="0" y="${f1(y0 - (nar ? 14 : 2))}" width="${W}" height="${rh}" class="hit"/>`;
    g += nar ? `<text x="0" y="${f1(y0 - 3)}" class="gl">${lab}${r.kind && r.kind !== 'product' ? ` <tspan class="ax">· ${plabX(r.kind)}</tspan>` : ''}</text>` : `<text x="0" y="${f1(y0 + 15)}" class="gl">${lab}</text>`;
    if (q.ps != null && q.pv != null) g += `<rect x="${f1(x(q.ps))}" y="${f1(y0 + 3)}" width="${f1(Math.max(4, x(q.pv) - x(q.ps)))}" height="8" rx="2" class="plan"/>`;
    if (q.ps != null) g += `<path d="M${f1(x(q.ps))},${f1(y0 + 1)}l5,6l-5,6l-5,-6z" class="dmp"/>`;
    if (q.as != null) {
      const a = x(q.as), live = q.av == null && r.st !== 'cancelled', b = q.av != null ? x(q.av) : live ? x(Math.max(now, q.as + 0.04)) : a + 4;
      g += `<rect x="${f1(a)}" y="${f1(y0 + 14)}" width="${f1(Math.max(4, b - a))}" height="9" rx="2" class="act${bad ? ' bad' : ''}${live ? ' live' : ''}"/>`;
      if (q.av != null) g += `<path d="M${f1(x(q.av))},${f1(y0 + 12)}l4,6.5l-4,6.5l-4,-6.5z" class="dm${bad ? ' bad' : ''}"/>`;
    }
    if (q.pv != null) g += `<path d="M${f1(x(q.pv))},${f1(y0 + 1)}l5,6l-5,6l-5,-6z" class="dmp v"/>`;
    if (q.as != null) g += `<circle cx="${f1(x(q.as))}" cy="${f1(y0 + 18.5)}" r="3.5" class="as${bad ? ' bad' : ''}"/>`;
    const pe = q.pv != null ? q.pv : q.ps, ae = q.av != null ? q.av : q.as;
    if (bad && pe != null && ae != null && ae > pe) g += `<line x1="${f1(x(pe))}" x2="${f1(x(ae) - 5)}" y1="${f1(y0 + 7)}" y2="${f1(y0 + 7)}" class="slip" marker-end="url(#ppa)"/>`;
    g += `<text x="${W - rw + 2}" y="${f1(y0 + 16)}" class="st ${r.st || ''}">${plabX(st[0])}${slip ? ` +${slip} mo` : ''}</text></g>`;
  });
  return `<svg class="pp-svg pp-gantt" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="Production timeline, planned vs actual"><defs><marker id="ppa" viewBox="0 0 6 6" refX="5" refY="3" markerWidth="5" markerHeight="5" orient="auto"><path d="M0,0L6,3L0,6z" class="slipm"/></marker></defs>${g}</svg>`;
}

/* ---------- derived numbers (the builder adds gr / yoy / f; recomputed here when missing) ---------- */
function plabpSeries(X, per) {
  const out = plabObj(X.out), src = per === 'y' ? plabArr(out.y) : plabArr(out.q);
  const rows = src.filter(r => r && r.p).slice().sort((a, b) => plabpT(a.p) - plabpT(b.p)).map(r => Object.assign({ lab: per === 'y' ? String(r.p) : plabpQLab(r.p), sub: r.fp || '' }, r));
  const T = r => { const s = Object.values(plabObj(r.v)).reduce((a, v) => a + (plabFin(v) ? v : 0), 0); return s || (plabFin(r.t) ? r.t : null); };
  rows.forEach((r, i) => {
    r.t = T(r);
    if (!plabFin(r.gr) && i) r.gr = plabpGr(r.t, rows[i - 1].t);
    if (per !== 'y' && !plabFin(r.yoy)) { const ly = rows.find(o => o.p === String(+String(r.p).slice(0, 4) - 1) + String(r.p).slice(4)); if (ly) r.yoy = plabpGr(r.t, ly.t); }
  });
  return rows;
}
function plabpKpis(X) {
  const k = plabObj(X.k), out = plabObj(X.out), u = out.unit || '', t = [];
  const unitLab = plabpUnit(u) ? ` <span class="muted">${plabX(plabpUnit(u))}</span>` : '';
  if (k.last) t.push(plabTile(plabX(out.metric || 'Output') + ' · ' + plabpQLab(k.last.p), plabpFmt(k.last.t, u) + unitLab, (k.last.fp ? plabX(k.last.fp) + ' · ' : '') + (PLABP_B[k.last.b] || [''])[0], plabX(out.unit_note || '')));
  if (plabFin(k.qoq)) t.push(plabTile(k.per === 'y' ? 'Year on year' : 'Quarter on quarter', `<span class="${k.qoq < 0 ? 'neg' : 'pos'}">${plabpGrTxt(k.qoq)}</span>`, k.prev ? 'vs ' + plabpQLab(k.prev.p) : '', 'growth of the latest period against the one before'));
  if (plabFin(k.yoy)) t.push(plabTile('Year on year', `<span class="${k.yoy < 0 ? 'neg' : 'pos'}">${plabpGrTxt(k.yoy)}</span>`, k.ly ? 'vs ' + plabpQLab(k.ly.p) : '', 'growth against the same quarter a year earlier'));
  if (k.next) t.push(plabTile('Next · ' + plabpQLab(k.next.p), plabpFmt(k.next.t, u) + unitLab, `${(PLABP_B[k.next.b] || [''])[0]}${plabFin(k.next.gr) ? ' · ' + plabpGrTxt(k.next.gr) + ' vs latest' : ''}`, 'the next period: company guidance when given, else a named estimate'));
  if (k.lead) t.push(plabTile('Mix leader', `${Math.round(k.lead.sh * 100)}%`, plabX(k.lead.key), 'largest product in the latest period\'s output'));
  if (k.cust) t.push(plabTile('Top customer', `${Math.round(k.cust.sh * 100)}%`, plabX(k.cust.name) + ' · ' + (PLABP_B[k.cust.b] || [''])[0], plabX(plabObj(X.cust).metric || 'share')));
  if (k.ramps) t.push(plabTile('Delivery record', `${k.ramps.on}<span class="muted">/${k.ramps.n}</span>`, `on time${plabFin(k.ramps.avg) && k.ramps.avg > 0 ? ' · avg slip ' + k.ramps.avg.toFixed(1) + ' mo' : ''}`, 'ramps that hit the first dated plan, out of those with an outcome'));
  return t.length ? `<div class="cv-tiles plab-tiles pp-kpi">${t.join('')}</div>` : '';
}
function plabpDerive(X) {
  if (!X || X._d) return X;
  X._d = 1;
  const k = X.k = plabObj(X.k), q = plabpSeries(X, 'q'), y = plabpSeries(X, 'y');
  const base = q.length ? q : y; k.per = q.length ? 'q' : 'y';
  const act = base.filter(r => !r.f && r.b !== 'g'), last = act[act.length - 1], prev = act[act.length - 2];
  if (last && !k.last) { k.last = last; k.prev = prev; k.qoq = prev ? plabpGr(last.t, prev.t) : null; if (k.per === 'q') { k.ly = act.find(o => o.p === String(+String(last.p).slice(0, 4) - 1) + String(last.p).slice(4)); k.yoy = k.ly ? plabpGr(last.t, k.ly.t) : null; } }
  if (last && !k.next) { const nx = base.find(r => plabpT(r.p) > plabpT(last.p)); if (nx) k.next = Object.assign({ gr: plabpGr(nx.t, last.t) }, nx); }
  if (last && !k.lead) { const v = plabObj(last.v), ks = Object.keys(v).filter(x => plabFin(v[x])); if (ks.length > 1 && last.t) { const top = ks.sort((a, b) => v[b] - v[a])[0]; k.lead = { key: top, sh: v[top] / last.t }; } }
  if (!k.cust) { const c = plabArr(plabObj(X.cust).rows).filter(r => plabFin(r.sh) && !PLABP_GRP.test(r.name)).sort((a, b) => b.sh - a.sh)[0]; if (c) k.cust = c; }
  if (!k.ramps) { const rr = plabArr(X.ramp).filter(r => r.st === 'on_time' || r.st === 'early' || r.st === 'slipped'); if (rr.length) { const sl = rr.filter(r => plabFin(r.slip)); k.ramps = { n: rr.length, on: rr.filter(r => r.st !== 'slipped').length, avg: sl.length ? sl.reduce((a, r) => a + Math.max(0, r.slip), 0) / sl.length : null }; } }
  return X;
}

/* ═════════════ company product page: portfolio board · anatomy · generation leap · production strip ═════════════ */
function plabpCoHtml(S, P) {
  const X = plabpDerive(plabpX());
  return [plabTry(() => plabpPortfolioHtml(P), ''), X ? plabTry(() => plabpArchHtml(X), '') : '', X ? plabTry(() => plabpGensHtml(X), '') : '', X ? plabTry(() => plabpStripHtml(S, X), '') : ''].join('');
}
function plabpPortfolioHtml(P) {
  const prods = plabArr(P.products);
  if (!prods.length) return '';
  const roleCls = { core: 'chip-green', growing: 'chip-blue', new: 'chip-amber', legacy: 'chip-grey' };
  const stg = PLAB_STAGES.slice(0, 6), mxs = Math.max(0.01, ...prods.map(p => (plabFin(p.share) ? p.share : 0)));
  const head = `<div class="pp-prow pp-phead"><span>Product</span>${stg.map(s => `<span class="sg">${PLAB_STAGE_LAB[s]}</span>`).join('')}<span class="sh">Revenue</span></div>`;
  const rows = prods.map(p => {
    const i = PLAB_STAGES.indexOf(p.stage), cells = stg.map((s, j) => `<span class="sc${j < i ? ' on' : ''}${j === i ? ' cur' : ''}"><i></i></span>`).join('');
    const spec = plabArr(p.spec).filter(s => s && s.k);
    const specT = spec.length ? `<table class="plab-spec"><tbody>${spec.map(s => `<tr><td class="k">${plabX(s.k)}</td><td class="v">${plabX(s.v)}</td><td class="vs muted">${s.vs ? 'vs ' + plabX(s.vs) : ''}</td></tr>`).join('')}</tbody></table>` : '';
    return `<details class="pp-pd"><summary class="pp-prow"><span class="pn"><b>${plabX(p.name)}</b><em>${plabX(p.cat || '')}</em>${plabChip(p.role || '', roleCls[p.role] || 'chip-grey', p.role === 'core' ? 'the main revenue line' : p.role === 'growing' ? 'growing fast, not yet the core' : p.role === 'new' ? 'new — early revenue or pre-revenue' : 'legacy, shrinking share')}</span>${cells}
      <span class="sh" data-tip="${plabX(p.share_note || (plabFin(p.share) ? 'share of revenue' : 'share not disclosed'))}">${plabFin(p.share) ? `${plabBar(p.share, mxs, 'acc')}<b>${plabPct01(p.share)}</b>` : `<span class="muted">${plabX(String(p.share_note || 'n/d').split(/[;,.]/)[0].slice(0, 28))}</span>`}</span></summary>
      <div class="pp-pdet"><p class="plab-what">${plabX(p.what || '')}</p>
        <div class="pp-pdg">${p.how ? `<div><div class="lab">How it works</div><p>${plabX(p.how)}</p></div>` : ''}${p.made ? `<div><div class="lab">How it is made</div><p>${plabX(p.made)}</p></div>` : ''}</div>
        ${specT}${p.url ? `<p class="plab-purl">${plabA(p.url, plabX(plabHost(p.url)) + ' ↗', 'plab-ext')}</p>` : ''}</div></details>`;
  }).join('');
  const ramping = prods.filter(p => p.stage === 'ramp' || p.stage === 'sampling' || p.stage === 'qualification').length;
  return `<section class="cv-card pp-port"><div class="blg-head"><h3>Products <span class="muted">— ${prods.length} lines, ${ramping} ramping or sampling; click a row for how it works and how it is made</span></h3>
    <span class="plab-legend"><span><i class="plab-dot on"></i>stage reached</span><span><i class="pp-cur"></i>now</span></span></div>
    <div class="pp-board">${head}${rows}</div></section>`;
}
/* anatomy: block diagrams; the later entry's changed lines are highlighted, with × where both sides carry a number */
function plabpArchHtml(X) {
  const A = plabArr(X.arch).filter(a => a && a.name && plabArr(a.groups).length).slice(0, 2);
  if (!A.length) return '';
  if (A.length === 2) { const y0 = plabpArchYear(A[0], X), y1 = plabpArchYear(A[1], X); if (y0 != null && y1 != null && y0 > y1) A.reverse(); }
  const lines = a => { const L = []; plabArr(a.groups).forEach((g, gi) => { const t = plabObj(g.top); plabArr(t.d).forEach((d, di) => L.push(['t', gi, di, d])); plabArr(g.parts).forEach((p, pi) => plabArr(p.d).forEach((d, di) => L.push(['p' + pi, gi, di, d]))); }); return L; };
  const ref = A.length === 2 ? lines(A[0]) : [];
  const numU = s => { const m = /([\d.,]+)\s*(TB\/s|GB\/s|Tbps|Gbps|TB|GB|PB|cores|threads|kW|MW|GW|W|PFLOPS|TFLOPS|PF|nm|layers|Hi|high)(?![a-z])/i.exec(String(s)); return m ? { v: parseFloat(m[1].replace(/,/g, '')), u: m[2].toLowerCase() } : null; };
  const toG = o => (o && o.u === 'tb' ? { v: o.v * 1024, u: 'gb' } : o);
  const mark = (a, ai, slot, gi, di, d) => {
    if (ai !== 1 || !ref.length) return plabX(d);
    const r = ref.find(o => o[0] === slot && o[1] === gi && o[2] === di);
    if (!r || r[3] === d) return plabX(d);
    const p = toG(numU(d)), q = toG(numU(r[3]));
    const x = p && q && q.v > 0 && p.u === q.u ? p.v / q.v : null;   // same unit only (GB vs TB normalised)
    return `<span class="chg" data-tip="${plabX('was: ' + r[3])}">${plabX(d)}${x && Math.abs(x - 1) >= 0.05 ? `<em>×${x >= 10 ? Math.round(x) : x.toFixed(1)}</em>` : ''}</span>`;
  };
  const card = (a, ai) => `<div class="pp-ac${ai === 1 ? ' new' : ''}"><div class="pp-at">${plabX(a.name)}</div>${a.sub ? `<div class="pp-as">${plabX(a.sub)}</div>` : ''}
    <div class="pp-ag">${plabArr(a.groups).slice(0, 4).map((g, gi) => { const t = plabObj(g.top); return `<div class="pp-grp">${g.label ? `<div class="gl">${plabX(g.label)}</div>` : ''}
      ${t.n ? `<div class="pp-top"><b>${plabX(t.n)}</b>${plabArr(t.d).slice(0, 3).map((d, di) => `<span>${mark(a, ai, 't', gi, di, d)}</span>`).join('')}</div>${g.link ? `<div class="pp-link"><span>${plabX(g.link)}</span></div>` : '<div class="pp-link"></div>'}` : ''}
      <div class="pp-parts">${plabArr(g.parts).slice(0, 4).map((p, pi) => `<div class="pp-part"><b>${plabX(p.n || '')}</b>${plabArr(p.d).slice(0, 3).map((d, di) => `<span>${mark(a, ai, 'p' + pi, gi, di, d)}</span>`).join('')}</div>`).join('')}</div></div>`; }).join('')}</div>
    ${a.bus ? `<div class="pp-bus">${plabX(a.bus)}</div>` : ''}${plabpSrcs(X, a.src)}</div>`;
  return `<section class="cv-card pp-arch"><div class="blg-head"><h3>Anatomy <span class="muted">— how ${A.length === 2 ? 'the new flagship is built, next to the one it replaces' : 'the flagship is built'}</span></h3>${A.length === 2 ? '<span class="plab-legend"><span><i class="pp-chg"></i>changed vs the left one</span></span>' : ''}</div>
    <div class="pp-arow">${A.map(card).join(A.length === 2 ? '<div class="pp-arr" aria-hidden="true">→</div>' : '')}</div></section>`;
}
function plabpArchYear(a, X) {                     // when the product in a diagram first shipped / is planned
  if (plabFin(a.y)) return a.y;
  const nm = String(a.name || '').toLowerCase();
  let best = null;
  const hit = (w, t) => { if (w && w.length > 2 && nm.includes(w) && t != null && (best == null || t < best)) best = t; };
  plabArr(X.ramp).forEach(r => hit(String(r.prod || '').toLowerCase().split(/[\s(,]/)[0], plabWhenNum(plabObj(r.plan).s || plabObj(r.act).s)));
  plabArr(X.gens).forEach(f => plabArr(f.items).forEach(it => hit(String(it.name || '').toLowerCase().split(/[\s(,]/)[0], plabFin(it.y) ? it.y + 0.5 : null)));
  return best;
}
/* generation leap: one row per spec, one column per generation, inline bars scaled per row, × vs the previous one */
function plabpGensHtml(X) {
  const fams = plabArr(X.gens).filter(f => f && plabArr(f.items).length >= 2 && plabArr(f.m).length);
  if (!fams.length) return '';
  const tbl = f => {
    const it = plabArr(f.items), mm = plabArr(f.m).filter(m => plabArr(m.v).some(plabFin));
    const head = `<tr><th>Spec</th>${it.map(o => `<th>${plabX(o.name)}${o.y ? `<span>${plabX(o.y)}</span>` : ''}</th>`).join('')}<th class="tx" data-tip="first → last generation with a value">leap</th></tr>`;
    const body = mm.map(m => {
      const v = plabArr(m.v), mx = Math.max(...v.filter(plabFin)), down = m.hi === 'down';
      let prev = null, first = null, last = null;
      const cells = it.map((o, i) => {
        const x = v[i];
        if (!plabFin(x)) return '<td class="na">—</td>';
        const mul = prev != null && prev > 0 && x > 0 ? (down ? prev / x : x / prev) : null;
        prev = x; if (first == null) first = x; last = x;
        return `<td><div class="pp-gc"><b>${plabpFmt(x)}</b>${mul && Math.abs(mul - 1) >= 0.05 ? `<em class="${mul >= 1 ? 'up' : 'dn'}">×${mul >= 10 ? Math.round(mul) : mul.toFixed(1)}</em>` : ''}</div><span class="pp-gb"><i style="width:${mx > 0 ? Math.max(3, x / mx * 100).toFixed(0) : 0}%"></i></span></td>`;
      }).join('');
      const lp = first > 0 && last > 0 ? (down ? first / last : last / first) : null;
      return `<tr><td class="k">${plabX(m.k)}${m.u ? ` <span class="muted">${plabX(m.u)}</span>` : ''}${down ? ' <span class="muted" data-tip="lower is better">↓</span>' : ''}</td>${cells}<td class="tx">${lp && lp !== 1 ? `<b class="${lp >= 1 ? 'up' : 'dn'}">×${lp >= 10 ? Math.round(lp) : lp.toFixed(1)}</b>` : ''}</td></tr>`;
    }).join('');
    return `<div class="pp-gfam"><div class="lab">${plabX(f.family || '')}${plabpSrcs(X, f.src)}</div><div class="blg-scroll"><table class="pp-gt"><thead>${head}</thead><tbody>${body}</tbody></table></div></div>`;
  };
  return `<section class="cv-card pp-gens"><div class="blg-head"><h3>Generation leap <span class="muted">— each generation against the one before (×), bars scaled within a row</span></h3></div>${fams.map(tbl).join('')}</section>`;
}
function plabpStripHtml(S, X) {
  const per = plabObj(X.k).per || 'q', rows = plabpSeries(X, per);
  if (!rows.length) return '';
  const keys = plabpKeys(rows), col = plabpCols(keys), u = plabObj(X.out).unit;
  const id = 'pp-strip-' + (++PLABP.hz);
  const ch = plabpSlot(id, W => plabpStack(W, rows, keys, col, { unit: u, gr: per === 'q' ? 'QoQ' : 'YoY', H: 150, aria: 'output' }), 150);
  return `<section class="cv-card pp-strip"><div class="blg-head"><h3>Production <span class="muted">— ${plabX(plabObj(X.out).metric || 'output')}${plabpUnit(u) ? ' (' + plabX(plabpUnit(u)) + ')' : ''}</span></h3><a href="#" class="pp-go" data-plab-pg="prod">Production page: capacity, ramps, transitions, customers →</a></div>
    ${X.headline ? `<p class="pp-hl">${plabX(X.headline)}</p>` : ''}${plabpKpis(X)}${ch}${plabpLeg(keys, col, PLABP_LEG_B)}</section>`;
}

/* ═════════════ Production page ═════════════ */
function plabpPageHtml(S, P, pg) {
  if (pg === 'buy') return plabpBuyersHtml(S);
  const key = PLAB.sym, X = plabpDerive(plabpX());
  if (!X) {
    const rows = PLABP.idx ? Object.keys(PLABP.idx.rows) : [];
    return `<section class="cv-card"><h3>Production <span class="muted">— not researched yet for ${plabX(plabSym(S.symbol))}</span></h3>
      <p class="cv-note">Production, capacity, ramps and customer splits are researched company by company, US AI hardware first${rows.length ? ` — ${rows.length} so far` : ''}.</p>
      ${rows.length ? `<p class="pp-cov">${rows.sort().map(s => plabCo(s, (PLABP.idx.rows[s] || {}).name || s)).join(' ')}</p>` : ''}</section>`;
  }
  const out = plabObj(X.out), u = out.unit || '', parts = [];
  const hasQ = plabArr(out.q).length, hasY = plabArr(out.y).length;
  const per = PLABP.per === 'y' && hasY ? 'y' : PLABP.per === 'q' && hasQ ? 'q' : hasQ ? 'q' : 'y';
  parts.push(`<section class="cv-card cv-verdict pp-head"><div class="blg-head"><h3>${plabX(plabSym(key))} production <span class="muted">— how much it ships, how fast that grows, what it is made of, who gets it</span></h3>
    <span class="muted plab-asof">researched ${plabDate(X.as_of)} · ${plabConf(X.conf)}</span></div>${X.headline ? `<p class="plab-call"><b>${plabX(X.headline)}</b></p>` : ''}${plabpKpis(X)}</section>`);
  /* output */
  const rows = plabpSeries(X, per), keys = plabpKeys(rows), col = plabpCols(keys), yu = per === 'y' && out.y_unit ? out.y_unit : u;
  if (rows.length) {
    const seg = hasQ && hasY ? `<div class="cmp-seg pp-seg"><button type="button" data-pp-per="q" class="${per === 'q' ? 'on' : ''}">Quarterly</button><button type="button" data-pp-per="y" class="${per === 'y' ? 'on' : ''}">Annual</button></div>` : '';
    const srcs = [...new Set(rows.flatMap(r => plabArr(r.src)))];
    parts.push(`<section class="cv-card pp-out"><div class="blg-head"><h3>Output <span class="muted">— ${plabX(out.metric || '')}${plabpUnit(yu) ? ', ' + plabX(plabpUnit(yu)) : ''} · ${per === 'q' ? 'quarter on quarter growth on top' : 'year on year growth on top'}</span></h3>${seg}</div>
      ${plabpSlot('pp-out-c', W => plabpStack(W, rows, keys, col, { unit: yu, gr: 1, sub: per === 'q', H: 240, aria: 'output by product' }), 240)}
      ${plabpLeg(keys, col, PLABP_LEG_B)}${out.unit_note ? `<p class="cv-note">${plabX(out.unit_note)} ${plabpSrcs(X, srcs)}</p>` : ''}</section>`);
  }
  /* revenue mix */
  const rv = plabObj(X.rev), rr = plabArr(rv.q).filter(r => r && r.p).slice().sort((a, b) => plabpT(a.p) - plabpT(b.p)).map((r, i, a) => Object.assign({ lab: plabpQLab(r.p), sub: r.fp || '' }, r));
  if (rr.length) {
    rr.forEach((r, i) => { const t = Object.values(plabObj(r.v)).reduce((s, v) => s + (plabFin(v) ? v : 0), 0); r.t = t; r.f = r.b === 'g'; r.gr = i ? plabpGr(t, rr[i - 1].t) : null; });
    const rk = plabpKeys(rr), rc = plabpCols(rk), pct = PLABP.mix === 'pct';
    parts.push(`<section class="cv-card pp-rev"><div class="blg-head"><h3>Revenue mix <span class="muted">— reported segments${pct ? ', each quarter as 100%' : ', QoQ growth on top'}</span></h3>
      <div class="cmp-seg pp-seg"><button type="button" data-pp-mix="abs" class="${pct ? '' : 'on'}">${plabX(rv.unit === 'USD m' || !rv.unit ? '$' : rv.unit)}</button><button type="button" data-pp-mix="pct" class="${pct ? 'on' : ''}">Mix %</button></div></div>
      ${plabpSlot('pp-rev-c', W => plabpStack(W, rr, rk, rc, { unit: rv.unit || 'USD m', pct, gr: !pct, sub: true, H: 220, aria: 'revenue by segment' }), 220)}
      ${plabpLeg(rk, rc, rr.some(r => r.f) ? '<span class="muted"><i class="pp-fw"></i>guided</span>' : '')}${rv.n ? `<p class="cv-note">${plabX(rv.n)} ${plabpSrcs(X, [...new Set(rr.flatMap(r => plabArr(r.src)))])}</p>` : ''}</section>`);
  }
  /* production timeline + transitions */
  const ramp = plabArr(X.ramp).filter(r => r && r.prod && (plabObj(r.plan).s || plabObj(r.act).s));
  const tr = plabArr(X.trans).filter(t => t && plabArr(t.pts).length);
  if (ramp.length) {
    const why = ramp.filter(r => r.why).map(r => `<tr><td class="w">${plabX(r.prod)}</td><td>${plabChip((PLABP_ST[r.st] || [r.st || ''])[0] + (plabFin(r.slip) && r.slip ? ` +${r.slip} mo` : ''), (PLABP_ST[r.st] || ['', 'chip-grey'])[1])}</td><td class="muted">${plabX(r.why)} ${plabpSrcs(X, [plabObj(r.plan).src, plabObj(r.act).src].concat(plabArr(r.src)).filter(plabFin))}</td></tr>`).join('');
    parts.push(`<section class="cv-card pp-ramp"><div class="blg-head"><h3>Production timeline <span class="muted">— ◇ planned start / volume (dashed window) vs ● actual start → ◆ volume reached (filled)</span></h3>
      <span class="plab-legend"><span><i class="pp-lp"></i>plan</span><span><i class="pp-la"></i>actual</span><span><i class="pp-lb"></i>late</span></span></div>
      ${plabpSlot('pp-ramp-c', W => plabpGantt(W, ramp), 40 + ramp.length * 30)}
      ${why ? `<details class="plab-more"><summary>Why each one moved (${ramp.filter(r => r.why).length})</summary><table class="plab-wt pp-why"><tbody>${why}</tbody></table></details>` : ''}</section>`);
  }
  if (tr.length) {
    const cells = tr.map((t, i) => `<div class="pp-tr"><div class="lab">${plabX(t.name)}${t.of ? ` <span class="muted">· share of ${plabX(t.of)}</span>` : ''} ${plabpSrcs(X, t.src)}</div>
      ${plabArr(t.pts).length === 1 ? plabpOne(t.pts[0], true) : plabpSlot('pp-tr-' + i, W => plabpLines(W, [{ name: t.to || t.name, col: PLABP_PAL[i % 3 === 0 ? 0 : i % 3 === 1 ? 1 : 2], pts: plabArr(t.pts) }], { pct: 1, H: 140, aria: t.name }), 140)}${t.n ? `<p class="cv-note">${plabX(t.n)}</p>` : ''}</div>`).join('');
    parts.push(`<section class="cv-card pp-trans"><div class="blg-head"><h3>Technology transitions <span class="muted">— the new technology's share of what ships; hollow dots and dashed lines are estimates or plans</span></h3></div><div class="pp-trg">${cells}</div></section>`);
  }
  /* capacity */
  const cap = plabArr(X.cap).filter(c => c && plabArr(c.pts).length);
  if (cap.length) {
    const cells = cap.map((c, i) => `<div class="pp-tr"><div class="lab">${plabX(c.what)}${c.unit ? ` <span class="muted">· ${plabX(c.unit)}</span>` : ''} ${plabpSrcs(X, c.src)}</div>
      ${plabArr(c.pts).length === 1 ? plabpOne(c.pts[0], false, c.unit) : plabpSlot('pp-cap-' + i, W => plabpLines(W, [{ name: c.what, col: PLABP_PAL[(i + 2) % PLABP_PAL.length], pts: plabArr(c.pts) }], { unit: c.unit, H: 140, aria: c.what }), 140)}${c.n ? `<p class="cv-note">${plabX(c.n)}</p>` : ''}</div>`).join('');
    parts.push(`<section class="cv-card pp-cap"><div class="blg-head"><h3>Capacity <span class="muted">— the inputs that cap output, and how fast they grow</span></h3></div><div class="pp-trg">${cells}</div></section>`);
  }
  /* customers */
  const cu = plabpCustHtml(X);
  if (cu) parts.push(cu);
  /* sources */
  const ss = plabArr(X.sources);
  parts.push(`<section class="cv-card plab-sources"><details><summary>Sources (${ss.length})${X.notes ? ' · caveats' : ''}</summary>${X.notes ? `<p class="cv-note">${plabX(X.notes)}</p>` : ''}
    <ol>${ss.map(s => `<li><a href="${plabX(s.u || '#')}" target="_blank" rel="noopener">${plabX(s.t || s.u)}</a><span class="muted">${s.kind ? ' · ' + plabX(s.kind) : ''}${s.d ? ' · ' + plabDate(s.d) : ''}${s.u ? ' · ' + plabX(plabHost(s.u)) : ''}</span></li>`).join('')}</ol>
    <p class="cv-note">Every number carries a basis: reported (company), guided (company plan), derived (worked from reported figures) or estimate (a named third party). Unit shipments are rarely reported, so estimates are hatched in the charts. Not investment advice.</p></details></section>`);
  return parts.join('');
}
function plabpOne(p, pct, unit) {                 // one data point: a big number beats an empty chart
  return `<div class="pp-one"><b>${pct ? Math.round(p.sh * 100) + '%' : plabpFmt(p.v, unit) + (plabpUnit(unit) ? ` <small>${plabX(plabpUnit(unit))}</small>` : '')}</b><span>${plabpQLab(p.p)} · ${(PLABP_B[p.b] || ['—'])[0]}</span></div>`;
}
function plabpCustHtml(X) {
  const c = plabObj(X.cust), rows = plabArr(c.rows).filter(r => r && r.name && plabFin(r.sh)).sort((a, b) => (/other/i.test(a.name) ? 1 : 0) - (/other/i.test(b.name) ? 1 : 0) || b.sh - a.sh);
  const by = plabArr(c.by).filter(r => r && r.p).slice().sort((a, b) => plabpT(a.p) - plabpT(b.p)).map(r => Object.assign({ lab: plabpQLab(r.p) }, r));
  if (!rows.length && !by.length) return '';
  const mx = Math.max(0.01, ...rows.map(r => r.sh));
  const bars = rows.length ? `<div class="pp-cbars"><div class="lab">${plabX(c.metric || 'share')}${c.period ? ` · ${plabX(c.period)}` : ''}</div>${rows.map(r => `<div class="pp-cb"><span class="n">${r.sym ? plabCo(r.sym, r.name) : `<span class="plab-co off">${plabX(r.name)}</span>`}</span>
    <span class="b"><i style="width:${(r.sh / mx * 100).toFixed(0)}%" class="${r.b === 'e' ? 'e' : ''}"></i></span><b>${Math.round(r.sh * 100)}%</b><span class="bb">${plabpBChip(r.b)}${plabpSrcs(X, r.src)}</span>${r.n ? `<span class="muted nn">${plabX(r.n)}</span>` : ''}</div>`).join('')}</div>` : '';
  let stack = '';
  if (by.length) {
    by.forEach((r, i) => { r.t = Object.values(plabObj(r.v)).reduce((s, v) => s + (plabFin(v) ? v : 0), 0); r.gr = i ? plabpGr(r.t, by[i - 1].t) : null; });
    const ks = plabpKeys(by), cc = plabpCols(ks), share = /share/i.test(c.by_unit || '');
    stack = `<div class="pp-cstack"><div class="lab">Over time${c.by_unit ? ` · ${plabX(c.by_unit)}` : ''}</div>${plabpSlot('pp-cust-c', W => plabpStack(W, by, ks, cc, { unit: share ? 'share' : c.by_unit, pct: share, gr: !share, H: 230, aria: 'output by customer' }), 230)}${plabpLeg(ks, cc, by.some(r => r.b === 'e') ? '<span class="muted"><i class="pp-hz"></i>estimate</span>' : '')}</div>`;
  }
  return `<section class="cv-card pp-cust"><div class="blg-head"><h3>Who gets the output <span class="muted">— customers' share${c.basis_note ? ' · ' + plabX(c.basis_note) : ''}</span></h3><a href="#" class="pp-go" data-cvboard="buyers">Buyers: who buys from whom →</a></div>
    <div class="pp-cgrid${bars && stack ? '' : ' one'}">${bars}${stack}</div>${c.n ? `<p class="cv-note">${plabX(c.n)}</p>` : ''}</section>`;
}

/* ═════════════ Buyers: customers × covered suppliers ═════════════ */
function plabpBuyersHtml(S) {
  const B = PLABP.idx && PLABP.idx.buyers;
  if (!B || !plabArr(B.rows).length) return `<section class="cv-card"><h3>Buyers</h3><p class="cv-note">No customer splits researched yet.</p></section>`;
  const cols = plabArr(B.cols), ro = PLABP.ronly;
  const rows = plabArr(B.rows).map(r => ({ r, cells: Object.fromEntries(Object.entries(plabObj(r.c)).filter(([, v]) => !ro || v.b === 'r')) })).filter(o => Object.keys(o.cells).length);
  const used = cols.filter(cs => rows.some(o => o.cells[cs.s]));
  const me = PLAB.sym;
  const head = `<tr><th class="cn">Customer <span class="muted">(${rows.length})</span></th>${used.map(cs => `<th class="${cs.s === me ? 'me' : ''}" data-tip="${plabX((cs.name || cs.s) + ' · ' + (cs.metric || '') + (cs.period ? ' · ' + cs.period : ''))}"><a data-cvgo="${plabX(cs.s)}">${plabX(plabSym(cs.s))}</a></th>`).join('')}<th>Suppliers</th></tr>`;
  const body = rows.map(({ r, cells }) => `<tr><td class="cn">${r.sym ? plabCo(r.sym, r.name) : `<span class="plab-co off">${plabX(r.name)}</span>`}</td>${used.map(cs => {
    const v = cells[cs.s]; if (!v) return `<td class="${cs.s === me ? 'me' : ''}"></td>`;
    return `<td class="${cs.s === me ? 'me' : ''}" data-tip="${plabX(`${r.name} → ${cs.s}: ${Math.round(v.sh * 100)}% of ${cs.metric || 'output'}${v.p ? ' · ' + v.p : ''} · ${(PLABP_B[v.b] || [''])[0]}${v.as ? ' as ' + v.as : ''}`)}"><div class="pp-mc"><span class="pp-mb"><i class="${v.b === 'e' ? 'e' : ''}" style="width:${Math.max(4, Math.min(100, v.sh * 100 / 0.5)).toFixed(0)}%"></i></span><b>${Math.round(v.sh * 100)}%</b>${v.b === 'e' ? '<sup>e</sup>' : ''}</div></td>`;
  }).join('')}<td class="nsup">${Object.keys(cells).length}</td></tr>`).join('');
  return `<section class="cv-card pp-buy"><div class="blg-head"><h3>Buyers <span class="muted">— who buys from whom: each cell is that customer's share of the supplier's output or revenue (column = supplier)</span></h3>
    <div class="cmp-seg pp-seg"><button type="button" data-pp-ronly="0" class="${ro ? '' : 'on'}">All</button><button type="button" data-pp-ronly="1" class="${ro ? 'on' : ''}" data-tip="only shares the suppliers disclose (10-K / 10-Q customer concentration)">Reported only</button></div></div>
    <div class="blg-scroll"><table class="pp-mx"><thead>${head}</thead><tbody>${body}</tbody></table></div>
    <details class="plab-more"><summary>How to read</summary><p class="cv-note">Rows are end customers, columns the suppliers we have researched (US AI hardware first). A cell is the customer's share of that supplier's output (units or revenue — the column's tip names the metric and period). <sup>e</sup> = a named third party's estimate; plain = the supplier's filing. Bars are scaled to 50% = full. Hyperscalers buying through ODMs (Foxconn, Quanta, Wistron) appear under the end customer only where the source says so. ${plabX(B.n || '')}</p></details></section>`;
}

/* ---------- events (bound once on the Product container) ---------- */
document.addEventListener('click', e => {
  const t = e.target.closest ? e.target.closest('[data-pp-per], [data-pp-mix], [data-pp-ronly]') : null;
  if (!t || !document.getElementById('cv-plab-more') || !document.getElementById('cv-plab-more').contains(t)) return;
  e.preventDefault();
  if (t.dataset.ppPer) PLABP.per = t.dataset.ppPer;
  if (t.dataset.ppMix) PLABP.mix = t.dataset.ppMix;
  if (t.dataset.ppRonly) PLABP.ronly = t.dataset.ppRonly === '1';
  const el = typeof CV === 'object' && CV ? CV.el : null, st = el ? el.scrollTop : 0;
  plabTry(plabPaint);
  if (el) el.scrollTop = st;
});

