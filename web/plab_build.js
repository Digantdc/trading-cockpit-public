/* plab_build.js — Product tab ▸ "Build-out" page: a company's AI data-centre build-out as pictures (2026-11-29).
   First company: SpaceX (owner: "current capacity, planned, future … path to 13 GW … bear to bull … capex … spot rental
   prices … how much scale is needed"). Data: web/data/plab/build/index.json ← pipeline/build_plab_build.py ← state/plab/build/<SYM>.json.
   Hook-in: one guarded line in company_product.js plabPaint (pg 'build' → plabbPageHtml); this file adds the page to
   PLAB_PAGES, hides its chip for companies without data (wraps plabPagesNav) and falls back to the product page when a
   company without data is opened on it (wraps plabPaint). Charts are HTML/CSS so labels stay readable at 375 px. */
const PLBO = { idx: null, p: null };
function plbLoad() {
  if (!PLBO.p) PLBO.p = fetch('data/plab/build/index.json', { cache: 'no-store' }).then(r => (r.ok ? r.json() : null)).catch(() => null)
    .then(d => { PLBO.idx = d && d.rows ? d : { rows: {} }; if (typeof PLAB !== 'undefined' && PLAB.S && PLAB.pg === 'build') plabTry(plabPaint); return PLBO.idx; });
  return PLBO.p;
}
const plbKey = S => (S ? ((typeof plabKeyFor === 'function' && plabTry(() => plabKeyFor(S), null)) || S.symbol) : null);
const plbRow = S => { const k = plbKey(S); return (PLBO.idx && k && (PLBO.idx.rows[k] || (S && PLBO.idx.rows[S.symbol]))) || null; };
const plbE = s => (typeof plabX === 'function' ? plabX(s) : String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])));
const PLB_B = { r: 'reported by the company', g: 'guided / stated by management', d: 'derived from reported or guided numbers', e: 'named estimate (Nomura or our model)' };
const plbB = b => (b ? `<sup class="pbo-b b-${plbE(b)}" data-tip="${plbE(PLB_B[b] || '')}">${plbE(b)}</sup>` : '');
const plbPct = (v, max) => Math.max(0, Math.min(100, (v / max) * 100)).toFixed(2) + '%';
const plbUsd = (lo, hi) => (lo === hi ? `$${lo}B` : `$${lo}–${hi}B`);
const PLB_ST = { operational: ['Operational', 4], partial: ['Partly live', 3], construction: ['Under construction', 2], permit: ['Permit pending', 1], proposed: ['Proposed', 0] };
const PLB_STEPS = ['Announced', 'Permit', 'Building', 'Partly live', 'Full'];
const PLB_PWR = { grid: 'Grid', megapack: 'Megapacks', turbine: 'Gas turbines', substation: 'Substation', gasplant: 'Gas plant' };
const plbDate = w => { const m = /^(\d{4})-(\d{2})(?:-(\d{2}))?$/.exec(w || ''); if (!m) return w || ''; const mo = 'Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec'.split(' ')[+m[2] - 1]; return m[3] ? `${+m[3]} ${mo} ${m[1].slice(2)}` : `${mo} ${m[1].slice(2)}`; };

/* ---------- sections ---------- */
function plbHead(D) {
  const tiles = (D.tiles || []).map(t => `<div class="pbo-tile"><span class="k">${plbE(t.k)}</span><b>${plbE(t.v)}${plbB(t.b)}</b><small>${plbE(t.sub)}</small></div>`).join('');
  return `<section class="cv-card pbo-head"><h3>${plbE(D.title)}</h3><p class="pbo-verdict">${plbE(D.verdict)}</p><div class="pbo-tiles">${tiles}</div></section>`;
}
function plbCap(D) {
  const yrs = D.years || [], sites = D.sites || [], gap = D.gap;
  const tot = yrs.map((y, i) => sites.reduce((a, s) => a + ((s.online || [])[i] || 0), 0));
  const top = Math.max(1, ...tot, (tot[tot.length - 1] || 0) + (gap ? gap.gw : 0), ...(D.targets || []).map(t => t.hi), ...(D.scenarios || []).map(c => c.gw));
  const step = top > 24 ? 5 : top > 9 ? 2 : top > 4 ? 1 : 0.5, MAX = D.cap_max || Math.ceil((top * 1.08) / step) * step;
  const ticks = []; for (let g = 0; g <= MAX + 1e-9; g += step) ticks.push(+g.toFixed(2));
  const grid = ticks.map(g => `<i class="pbo-gl" style="bottom:${plbPct(g, MAX)}"><b>${g}</b></i>`).join('');
  const tg = (D.targets || []).map(t => (t.lo === t.hi
    ? `<i class="pbo-tg" style="bottom:${plbPct(t.lo, MAX)}"><span>${plbE(t.label)}</span></i>`
    : `<i class="pbo-tb" style="bottom:${plbPct(t.lo, MAX)};height:${plbPct(t.hi - t.lo, MAX)}"><span>${plbE(t.label)}</span></i>`)).join('');
  const scY = D.scenario_col || (String(D.scenario_when || '').match(/20\d\d/) || [])[0];   // cases sit on their own year's column (owner 2026-11-29: one end-2027 horizon on every page)
  let scI = scY ? yrs.findIndex(y => String(y) === scY || String(y).includes(scY)) : -1;
  if (scI < 0) scI = yrs.length - 1;
  const lift = {}; let pv = -1;   // labels at least ~16px apart; the tick stays at the true value
  (D.scenarios || []).slice().sort((a, b) => a.gw - b.gw).forEach(c => { const p = c.gw / MAX, q = Math.max(p, pv + 0.056); lift[c.k] = q - p; pv = q; });
  const cols = yrs.map((y, i) => {
    let sum = 0;
    const segs = sites.map(s => { const v = (s.online || [])[i] || 0; sum += v; return v ? `<div class="pbo-seg s-${plbE(s.status)}" style="height:${plbPct(v, MAX)}" data-tip="${plbE(`${s.name} · ${v} GW · ${(PLB_ST[s.status] || [s.status])[0]}`)}"><em>${v >= 0.8 ? `<span class="nm">${plbE(s.name)} </span>` : ''}${v}</em></div>` : ''; }).join('');
    const last = i === yrs.length - 1;
    const g = last && gap ? `<div class="pbo-seg s-gap" style="height:${plbPct(gap.gw, MAX)}" data-tip="${plbE(gap.note)}"><em>${plbE(gap.label)} ${gap.gw}</em></div>` : '';
    const sc = i === scI ? (D.scenarios || []).map(c => `<i class="pbo-sc sc-${plbE(c.k)}" style="bottom:${plbPct(c.gw, MAX)}"><span${lift[c.k] > 0.001 ? ` style="top:calc(-8px - var(--pbo-ph, 280px) * ${lift[c.k].toFixed(3)})"` : ''}><em class="sl">${plbE(c.label)} </em>${c.gw}</span></i>`).join('') : '';
    return `<div class="pbo-col"><div class="pbo-stack">${segs}${g}</div>${sc}<b class="pbo-tot">${sum ? +sum.toFixed(2) : ''}</b></div>`;
  }).join('');
  const lg = sites.map(s => `<span class="pbo-lg"><i class="s-${plbE(s.status)}"></i>${plbE(s.name)} <small>${plbE((PLB_ST[s.status] || [s.status])[0])}</small></span>`).join('') + (gap ? `<span class="pbo-lg"><i class="s-gap"></i>${plbE(gap.label)}</span>` : '');
  return `<section class="cv-card"><h3>Compute online by site vs the targets <span class="muted">— GW of IT load at year-end${plbB('e')}</span></h3>
    <div class="pbo-cap"><div class="pbo-plot">${grid}${tg}<div class="pbo-cols" style="grid-template-columns:repeat(${yrs.length},1fr)">${cols}</div></div><div class="pbo-x" style="grid-template-columns:repeat(${yrs.length},1fr)">${yrs.map(y => `<span>${plbE(y)}</span>`).join('')}</div></div>
    <div class="pbo-lgs">${lg}</div></section>`;
}
function plbSites(D) {
  const cards = (D.sites || []).map(s => {
    const st = PLB_ST[s.status] || [s.status, 0];
    const steps = PLB_STEPS.map((l, i) => `<i class="${i <= st[1] ? 'on' : ''}" title="${plbE(l)}"></i>`).join('');
    const pw = (s.power || []).map(p => `<span>${plbE(PLB_PWR[p] || p)}</span>`).join('');
    const nx = s.next ? `<div class="pbo-next"><time>${plbE(plbDate(s.next.when))}</time>${plbE(s.next.what)}</div>` : '';
    const dl = [['GPUs', s.gpus], ['Investment', s.invest], ['Site', s.area]].filter(x => x[1]).map(x => `<dt>${x[0]}</dt><dd>${plbE(x[1])}</dd>`).join('');
    return `<div class="pbo-site s-${plbE(s.status)}"><div class="pbo-site-h"><b>${plbE(s.name)}</b><span class="pbo-pill">${plbE(st[0])}</span></div>
      <div class="pbo-loc">${plbE(s.loc)} · announced ${plbE(s.ann)}</div>
      <div class="pbo-gw"><strong>${s.gw}</strong> GW compute${plbB(s.b)}${s.gw_power ? `<small> · ${s.gw_power} GW ${plbE(s.gw_power_lab || 'power')}</small>` : ''}</div>
      <div class="pbo-steps">${steps}</div><div class="pbo-steps-l">${PLB_STEPS.map(l => `<span>${l}</span>`).join('')}</div>
      <div class="pbo-pw">${pw}</div><dl>${dl}</dl>${nx}<details><summary>Detail</summary><p>${plbE(s.detail)}</p></details></div>`;
  }).join('');
  return `<section class="cv-card"><h3>${plbE(D.sites_h || `The ${(D.sites || []).length} sites`)} <span class="muted">— where the gigawatts come from, and what each still has to clear</span></h3><div class="pbo-sites">${cards}</div></section>`;
}
function plbScale(D) {
  const rows = (D.scale || []).map(x => {
    if (x.u === 'year') {
      const a0 = (x.axis || [2026, 2029])[0], a1 = (x.axis || [2026, 2029])[1], pos = y => plbPct(y - a0, a1 - a0), yy = [];
      for (let y = a0; y <= a1; y++) yy.push(y);
      return `<div class="pbo-g"><div class="pbo-g-h"><b>${plbE(x.k)}</b>${plbB(x.b)}</div><div class="pbo-tl"><i class="ax"></i>${yy.map(y => `<em style="left:${pos(y)}">${y}</em>`).join('')}<i class="mk goal" style="left:${pos(x.goal || x.need)}"><span>${plbE(x.goal_lab || 'goal')}</span></i><i class="mk fab" style="left:${pos(x.have)}"><span>${plbE(x.have_lab || 'ready')}</span></i></div><p>${plbE(x.lab)}</p></div>`;
    }
    const sh = x.share || x.u === 'VR200 NVL72 racks', max = sh ? x.have : x.need, fill = sh ? x.need : x.have;
    const band = x.band ? `<i class="band" style="left:${(x.band[0] * 100).toFixed(1)}%;width:${((x.band[1] - x.band[0]) * 100).toFixed(1)}%" data-tip="${plbE(x.band_lab)}"></i>` : '';
    const mult = sh ? `${Math.round((x.need / x.have) * 100)}%` : x.need > x.have ? `×${(x.need / x.have).toFixed(1)} to go` : 'covered';
    return `<div class="pbo-g"><div class="pbo-g-h"><b>${plbE(x.k)}</b>${plbB(x.b)}<span>${plbE(mult)}</span></div><div class="pbo-g-bar"><i class="fill" style="width:${plbPct(fill, max)}"></i>${band}</div><p>${plbE(x.lab)}${x.band_lab ? ` · ${plbE(x.band_lab)}` : ''}</p></div>`;
  }).join('');
  return `<section class="cv-card"><h3>${plbE(D.scale_h || 'What the plan takes')} <span class="muted">— chips, racks and power it still has to secure</span></h3><div class="pbo-gs">${rows}</div><p class="pbo-note">${plbE(D.supply_note)}</p></section>`;
}
function plbRange(k, lo, hi, max, b, note, cls) {
  return `<div class="pbo-rb ${cls || ''}" data-tip="${plbE(note || '')}"><span class="k">${plbE(k)}${plbB(b)}</span><div class="bar"><i class="solid" style="width:${plbPct(lo, max)}"></i><i class="rng" style="left:${plbPct(lo, max)};width:${plbPct(hi - lo, max)}"></i></div><span class="v">${plbUsd(lo, hi)}</span></div>`;
}
function plbCapex(D) {
  const C = D.capex || {}; if (!C.bars) return '';
  const mx = (a, f) => Math.max(1, ...a.map(f)), bmax = mx(C.bars, x => x.hi) * 1.04, gmax = mx(C.per_gw || [{ hi: 1 }], x => x.hi) * 1.15;
  const bars = C.bars.map(x => plbRange(x.k, x.lo, x.hi, bmax, x.b, x.note)).join('');
  const pg = (C.per_gw || []).map(x => plbRange(x.k, x.lo, x.hi, gmax, x.b, x.note, 'sm')).join('');
  const F = C.funding || [], need = C.need || null, tot = Math.max(F.reduce((a, f) => a + f.hi, 0), need ? need[1] : 0, 1) * 1.04;
  const stack = F.map((f, i) => `<i class="f${i}" style="width:${plbPct(f.lo, tot)}" data-tip="${plbE(`${f.k}: ${plbUsd(f.lo, f.hi)}`)}"></i>${f.hi > f.lo ? `<i class="f${i} rng" style="width:${plbPct(f.hi - f.lo, tot)}"></i>` : ''}`).join('');
  const fl = F.map((f, i) => `<span class="pbo-lg"><i class="f${i}"></i>${plbE(f.k)} <b>${plbUsd(f.lo, f.hi)}</b>${plbB(f.b)}</span>`).join('');
  return `<section class="cv-card"><h3>What it costs <span class="muted">— capex per year, per gigawatt, and how the 2027 bill gets paid</span></h3>
    <div class="pbo-cx"><div><h4>Capex, $B</h4>${bars}</div><div><h4>Build cost per GW, $B</h4>${pg}</div></div>
    ${F.length ? `<h4>${plbE(C.funding_label || 'Funding the build')}</h4><div class="pbo-fund"><div class="bar">${stack}${need ? `<i class="need" style="left:${plbPct(need[0], tot)};width:${plbPct(need[1] - need[0], tot)}" data-tip="${plbE('need ' + plbUsd(need[0], need[1]))}"></i>` : ''}</div>` : '<div>'}<div class="pbo-lgs">${fl}</div></div>
    <p class="pbo-note">${plbE(C.funding_note)}</p></section>`;
}
function plbPrice(D) {
  const P = D.pricing || {}; if (!P.ladder) return '';
  const lmax = Math.max(1, ...P.ladder.map(x => x.w)) * 1.04, mk = P.arr_marks || [], amax = Math.max(1, ...(P.arr || []).map(x => x.v), ...mk) * 1.05;
  const lad = P.ladder.map(x => `<div class="pbo-pl ${x.need || /Needed/.test(x.k) ? 'need' : x.me || /SpaceX/.test(x.k) ? 'me' : ''}"><span class="k">${plbE(x.k)}${plbB(x.b)}</span><div class="bar"><i style="width:${plbPct(x.w, lmax)}"></i></div><span class="v">$${x.w}M<small>/MW-yr${x.gh != null ? ` · $${(+x.gh).toFixed(1)}/GPU-hr` : ''}</small></span></div>`).join('');
  const arr = (P.arr || []).map(x => `<div class="pbo-ar ${mk[1] && x.v >= mk[1] ? 'top' : mk[0] && x.v >= mk[0] ? 'mid' : ''}"><span class="k">${plbE(x.k)}</span><div class="bar"><i style="width:${plbPct(x.v, amax)}"></i>${mk.map(m => `<b style="left:${plbPct(m, amax)}"></b>`).join('')}</div><span class="v">$${x.v}B</span></div>`).join('');
  const rent = (P.gpu_rent || []).map(x => `<span><b>${plbE(x.k)}</b> ${plbE(x.v)}</span>`).join('');
  const cu = (P.customers || []).map(x => `<span class="pbo-cu"><b>${plbE(x.k)}</b> ${x.v ? `~$${x.v}B a year` : ''} <small>${plbE(x.note)}</small></span>`).join('');
  return `<section class="cv-card"><h3>What it earns <span class="muted">— ${plbE(P.h || 'what each rental price means for revenue')}</span></h3>
    <div class="pbo-cx"><div><h4>Price per MW of compute, $M a year</h4>${lad}</div>${(P.arr || []).length ? `<div><h4>${plbE(P.arr_label || 'Run-rate, $B')}${mk.length ? ` <span class="muted">(markers: ${mk.map(m => (m >= 1000 ? '$' + m / 1000 + 'T' : '$' + m + 'B')).join(' · ')})</span>` : ''}</h4>${arr}</div>` : ''}</div>
    <h4>Street GPU rent, $ per GPU-hour</h4><div class="pbo-rent">${rent}</div><h4>Who rents it today</h4><div class="pbo-cus">${cu}</div><p class="pbo-note">${plbE(P.note)}</p></section>`;
}
function plbScen(D) {
  const yr = (String(D.scenario_when || '').match(/20\d\d/) || [])[0], capL = D.capex_lab || (yr ? `capex in ${yr}` : 'capex');
  const cs = (D.scenarios || []).map(c => `<div class="pbo-scn sc-${plbE(c.k)}"><h4>${plbE(c.label)}</h4><div class="pbo-scn-n"><span><b>${c.gw}</b> GW</span><span><b>$${c.runrate}B</b> ${plbE(D.runrate_lab || 'run-rate')}</span><span><b>$${c.price}M</b> /MW-yr</span><span><b>~$${c.capex}B</b> ${plbE(capL)}</span></div><ul>${(c.what || []).map(w => `<li>${plbE(w)}</li>`).join('')}</ul></div>`).join('');
  return `<section class="cv-card"><h3>Bear · Base · Bull${D.scenario_when ? ' at ' + plbE(D.scenario_when) : ''}${plbB('e')}</h3><div class="pbo-scns">${cs}</div><p class="pbo-note">${plbE(D.scenario_note)} Breaks the bull case: ${plbE(D.kill)}</p></section>`;
}
/* Gates are a permanent record (owner 2026-11-29): a passed gate stays, with its result (res/tag/on from the research file)
   and the stock move (px from the pipeline: close before the date → close the session after; "since" uses the latest close). */
const PLB_TAG = { met: '✓ Met', missed: '✗ Missed', slipped: '↻ Slipped', mixed: '◐ Mixed' };
const plbEnd = w => {   // the last day a gate can fall on: YYYY-MM-DD | YYYY-MM | YYYY-Qn | YYYY-H1/H2 | YYYY
  const m = /^(\d{4})(?:-(\d{2})(?:-(\d{2}))?|-Q([1-4])|-H([12]))?$/.exec(w || ''); if (!m) return null; if (m[3]) return w;
  const mo = m[2] ? +m[2] : m[4] ? m[4] * 3 : m[5] ? m[5] * 6 : 12, p = n => String(n).padStart(2, '0');
  return `${m[1]}-${p(mo)}-${p(new Date(Date.UTC(+m[1], mo, 0)).getUTCDate())}`;
};
const plbToday = () => { if (window.PLB_TODAY) return window.PLB_TODAY; const t = new Date(), p = n => String(n).padStart(2, '0'); return `${t.getFullYear()}-${p(t.getMonth() + 1)}-${p(t.getDate())}`; };
const plbPx = v => (v >= 1000 ? Math.round(v).toLocaleString('en-US') : (+v).toFixed(2));
const plbChg = r => `<em class="${r >= 0 ? 'up' : 'dn'}">${r >= 0 ? '+' : '−'}${Math.abs(r).toFixed(1)}%</em>`;
function plbLast(D) {   // latest close: the page's sparkline file when it is already loaded, else the build's copy
  let sd = null; try { sd = sparkData; } catch (e) { sd = null; }
  const s = sd && sd.series && sd.series[D.s];
  const off = s ? sd.dates.length - s.length : 0;   // a short series is a recent listing, right-aligned to the dates
  if (s && off >= 0) for (let i = s.length - 1; i >= 0; i--) if (s[i] != null) return { d: sd.dates[i + off], c: s[i] };
  return D.last || null;
}
function plbGates(D) {
  const today = plbToday(), last = plbLast(D), gs = D.gates || [], n = { met: 0, missed: 0, slipped: 0, mixed: 0, due: 0 };
  let past = 0, nextSet = false;
  const li = gs.map(x => {
    const day = x.on || x.when, exact = /^\d{4}-\d{2}-\d{2}$/.test(day || '');
    if ((plbEnd(day) || '9999-12-31') >= today) {   // still ahead, or today
      const dd = exact ? Math.round((Date.parse(day) - Date.parse(today)) / 864e5) : null;
      const cd = dd == null ? '' : dd === 0 ? 'today' : dd === 1 ? 'tomorrow' : `in ${dd} d`;
      const h = `<li class="sev-${plbE(x.sev)}${nextSet ? '' : ' next'}"><time>${plbE(plbDate(x.when))}${cd ? ` <small>${cd}</small>` : ''}</time><span>${plbE(x.what)}</span></li>`;
      nextSet = true; return h;
    }
    past++; const tag = PLB_TAG[x.tag] ? x.tag : 'due'; n[tag]++;
    const p = x.px, since = p && last && last.d > p.d1 ? (last.c / p.c0 - 1) * 100 : null;
    const tip = p ? `${D.s}: close ${plbDate(p.d0)} → close ${plbDate(p.d1)}${since != null ? ` · since = latest close (${plbDate(last.d)}) vs ${plbDate(p.d0)}` : ''}` : '';
    const px = p ? `<span class="pbo-px" data-tip="${plbE(tip)}">${plbE(D.s)} $${plbPx(p.c0)} → $${plbPx(p.c1)} ${plbChg(p.r)}${since != null ? ` · since ${plbChg(since)}` : ''}</span>`
      : `<span class="pbo-px">Stock move: ${exact ? (Date.parse(today) - Date.parse(day) < 6 * 864e5 ? 'after the next close' : 'n/a') : 'n/a (no exact date)'}</span>`;
    return `<li class="sev-${plbE(x.sev)} done t-${tag}"><time>${plbE(plbDate(day))} <b class="pbo-tag">${PLB_TAG[tag] || 'Result due'}</b></time><span class="what">${plbE(x.what)}</span>${x.res ? `<span class="pbo-res">${plbE(x.res)}</span>` : ''}${px}</li>`;
  }).join('');
  const tally = ['met', 'missed', 'slipped', 'mixed', 'due'].filter(k => n[k]).map(k => `${n[k]} ${k === 'due' ? 'awaiting result' : k}`).join(', ');
  return `<section class="cv-card"><h3>Gates to watch <span class="muted">— dated, in order${past ? ` · ${past} passed (${tally})` : ''} · ${gs.length - past} ahead</span></h3><ol class="pbo-gates">${li}</ol></section>`;
}
function plbSources(D) {
  const s = (D.sources || []).map(x => `<li><b>${x.id}</b> ${x.u ? `<a href="${plbE(x.u)}"${/^https?:/.test(x.u) ? ' target="_blank" rel="noopener"' : ''}>${plbE(x.t)}</a>` : plbE(x.t)} <span class="muted">${plbE(x.d)} · ${plbE(x.kind)}</span></li>`).join('');
  return `<section class="cv-card"><details><summary><b>Sources &amp; basis</b> <span class="muted">— ${(D.sources || []).length} sources · profile ${plbE(D.as_of)}</span></summary><p class="pbo-note">${plbE(D.basis_note)}</p><ol class="pbo-src">${s}</ol></details></section>`;
}
function plabbPageHtml(S) {
  if (!PLBO.idx) { plbLoad(); return '<section class="cv-card"><p class="cv-note">Loading the build-out…</p></section>'; }
  const D = plbRow(S);
  if (!D) return `<section class="cv-card"><p class="cv-note">No build-out research for ${plbE(S && S.symbol)} yet.</p></section>`;
  return [plbHead, plbCap, plbSites, plbScale, plbCapex, plbPrice, plbScen, plbGates, plbSources].map(f => plabTry(() => f(D), '')).join('');
}

/* ---------- hooks ---------- */
if (typeof PLAB_PAGES !== 'undefined' && !PLAB_PAGES.some(p => p[0] === 'build')) PLAB_PAGES.splice(1, 0, ['build', 'Build-out']);
if (typeof plabPagesNav === 'function') {
  const plbNav0 = plabPagesNav;
  plabPagesNav = function (S, pg, has) {
    const html = plbNav0(S, pg, has);
    if (!plbRow(S)) return html.replace(/<button[^>]*data-plab-pg="build"[^>]*>[\s\S]*?<\/button>/, '');
    return html.replace(/(data-plab-pg="build"[^>]*data-tip=")[^"]*"/, (m, a) => `${a}${plbE((S.symbol || '') + ': the AI data-centre build-out — sites, GW online vs targets, chips and power to secure, capex, rental prices, bear to bull')}"`);
  };
}
if (typeof plabPaint === 'function') {
  const plbPaint0 = plabPaint;
  plabPaint = function () { if (typeof PLAB !== 'undefined' && PLAB.pg === 'build' && PLBO.idx && !plbRow(PLAB.S)) PLAB.pg = 'co'; return plbPaint0(); };
}
plbLoad();
