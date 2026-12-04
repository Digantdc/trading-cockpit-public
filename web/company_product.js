/* company_product.js — Competitor Analysis ▸ PRODUCT sub-tab (2026-10-27).
   What a company actually builds and how the technology works, how it is made, who supplies it and who buys it,
   whether it is the bottleneck of its chain, the moat, the next years' line-up, where it stands in the race against
   competitors, what management says, leadership + showcase links, and the plan to profitability for loss-makers.
   Data: web/data/plab/index.json (coverage rows, theme landscape, shortlist) + web/data/plab/co/<SYM>.json (one
   researched profile per company; pipeline/build_product_lab.py, research lanes in state/briefs/product-lab-*.md).
   Live numbers (R&D intensity, margins, growth, margin history) come from TradingView: the subject row (S) and the
   Financials shard (web/data/fin/<xx>.json) — never from the research text.
   Hooks in company.js: CV_SECS 'product' · pane #cv-plab · plabRender(S, peers) · plabRedraw() when shown.
   Pages (split by scope): <SYM> product · Landscape · Race · Coverage. Companies without a profile get a light card
   built from company_profiles.json. */
'use strict';

const PLAB = { idxP: null, idx: undefined, co: {}, pend: {}, S: null, peers: null, pg: 'co', tok: 0, sym: null, fin: {}, finP: {}, sort: 'score', dir: -1, theme: null };
/* 2026-11-28 owner: cross-company boards live only on All companies → Landscape, Coverage (and Buyers) are boards there
   (web/plab_boards.js, window.CV_BOARDS); the Product tab keeps this company only */
const PLAB_PAGES = [['co', 'product'], ['race', 'Race']];
const PLAB_STAGES = ['research', 'sampling', 'qualification', 'ramp', 'volume', 'mature', 'sunset'];
const PLAB_STAGE_LAB = { research: 'Research', sampling: 'Sampling', qualification: 'Qualifying', ramp: 'Ramping', volume: 'Volume', mature: 'Mature', sunset: 'Sunset' };
const PLAB_STANCE = { bottleneck_owner: ['Bottleneck owner', 'chip-green', 'controls a step the chain cannot get elsewhere'], enabler: ['Enabler', 'chip-blue', 'sells a necessary input with real alternatives'], beneficiary: ['Beneficiary', 'chip-grey', 'rides the demand without owning a choke point'], challenger: ['Challenger', 'chip-amber', 'attacking an incumbent; has to win share'], commodity: ['Commodity', 'chip-grey', 'competes on price'], optionality: ['Optionality', 'chip-amber', 'the product is not proven yet; the payoff is binary'] };
const PLAB_POS = { leader: 'Leader', co_leader: 'Co-leader', fast_follower: 'Fast follower', challenger: 'Challenger', niche: 'Niche', laggard: 'Laggard' };
const PLAB_ROLE = { owner: 'owner', enabler: 'enabler', beneficiary: 'beneficiary', challenger: 'challenger' };
const PLAB_DIMS = [['ip', 'IP & patents'], ['process', 'Process know-how'], ['scale_cost', 'Scale & cost'], ['switching', 'Switching costs'], ['ecosystem', 'Ecosystem & network'], ['brand_reg', 'Brand & regulation']];
const PLAB_TOPIC = { demand: 'demand', supply: 'supply', roadmap: 'roadmap', pricing: 'pricing', margin: 'margin', competition: 'competition', capex: 'capex', profitability: 'profitability' };
const PLAB_STATUS = { active: ['Active bottleneck', 'chip-red'], next: ['Next bottleneck', 'chip-amber'], breakthrough: ['Breakthrough', 'chip-green'], structural: ['Structural race', 'chip-grey'] };
const PLAB_MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/* ---------- helpers ---------- */
const plabX = s => (typeof esc === 'function' ? esc(s) : String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])));
const plabFin = v => typeof v === 'number' && isFinite(v);
const plabSym = s => (typeof dispSym === 'function' ? dispSym(s) : s);
const plabArr = x => (Array.isArray(x) ? x : []);
const plabObj = x => (x && typeof x === 'object' && !Array.isArray(x) ? x : {});
function plabTry(fn, dflt) { try { const v = fn(); return v === undefined ? dflt : v; } catch (e) { console.error('Product tab', e); return dflt; } }
function plabDate(s) {
  const m = /^(\d{4})-(\d\d)(?:-(\d\d))?/.exec(String(s || ''));
  if (!m) return s ? plabX(s) : '';
  return m[3] ? `${+m[3]} ${PLAB_MON[+m[2] - 1]} ${m[1]}` : `${PLAB_MON[+m[2] - 1]} ${m[1]}`;
}
function plabPct(v, d = 1) { return plabFin(v) ? (v < 0 ? '−' : '') + Math.abs(v).toFixed(d) + '%' : '—'; }
const plabPct01 = v => (plabFin(v) ? Math.round(v * 100) + '%' : '');
function plabHost(u) { const m = /^https?:\/\/([^/]+)/.exec(String(u || '')); return m ? m[1].replace(/^www\./, '') : ''; }
function plabA(u, label, cls) { return u ? `<a href="${plabX(u)}" target="_blank" rel="noopener"${cls ? ` class="${cls}"` : ''}>${label}</a>` : label; }
function plabShort(n) {
  let s = String(n || '').trim().replace(/\s+Class\s+[A-Z]$/i, '').replace(/\s+Sponsored ADR.*$/i, '');
  for (let i = 0; i < 3; i++) s = s.replace(/,?\s+(Inc\.?|Incorporated|Corporation|Corp\.?|plc|Ltd\.?|Limited|N\.V\.|S\.A\.|A\/S|AG|SE|Co\.?|Company)$/i, '');
  return s || String(n || '');
}
/* "2026-H2" → 2026.75 (mid of the half), "2026-Q4" → 2026.875, "2026-11" → 2026.9, "2026" → 2026.5 */
function plabWhenNum(w) {
  const rg = /^(\d{4})\s*[-–]\s*(\d{4})$/.exec(String(w || '').trim());   // "2027-2029": plot at the first year
  if (rg) return +rg[1] + 0.5;
  const m = /^(\d{4})(?:-(H[12]|Q[1-4]|\d{2}))?(?:-(\d{2}))?$/.exec(String(w || '').trim());
  if (!m) return null;
  const y = +m[1], p = m[2];
  if (!p) return y + 0.5;
  if (p[0] === 'H') return y + (p === 'H1' ? 0.25 : 0.75);
  if (p[0] === 'Q') return y + (+p[1] - 0.5) / 4;
  return y + (+p - 1 + (m[3] ? (+m[3] - 0.5) / 31 : 0.5)) / 12;
}
function plabWhenLab(w) {
  const m = /^(\d{4})(?:-(H[12]|Q[1-4]|\d{2}))?(?:-(\d{2}))?$/.exec(String(w || '').trim());
  if (!m) return plabX(w);
  if (!m[2]) return m[1];
  if (/^\d\d$/.test(m[2])) return `${m[3] ? +m[3] + ' ' : ''}${PLAB_MON[+m[2] - 1]} ${m[1]}`;
  return `${m[2]} ${m[1]}`;
}
function plabInIdx(sym) { const idx = typeof cvIndex === 'function' ? plabTry(() => cvIndex(), null) : null; return !!(idx && sym && idx.has(sym)); }
function plabCo(sym, name) {                      // a company chip: a Cockpit link when the symbol is on the tape
  const nm = plabX(name || sym);
  /* 2026-11-11: a line that stopped trading opens its successor (new code or buyer); with none it is muted */
  const lx = s => (typeof cvLs === 'function' ? plabTry(() => cvLs(s), null) : null);
  let x = sym ? lx(sym) : null, was = null;
  if (x && (x.st === 'moved' || x.st === 'merged') && x.to && plabInIdx(x.to)) { was = sym; sym = x.to; x = lx(sym); }
  if (sym && plabInIdx(sym) && x && typeof CV_LS_NT !== 'undefined' && CV_LS_NT.has(x.st)) {
    return `<a data-cvgo="${plabX(sym)}" class="plab-co dead" data-tip="${plabX(cvLsLine(sym, x))}"><b>${plabX(plabSym(sym))}</b> ${nm}</a>`;
  }
  if (sym && plabInIdx(sym) && was) {
    return `<a data-cvgo="${plabX(sym)}" class="plab-co" data-tip="${plabX(cvLsLine(was))}"><b>${plabX(plabSym(sym))}</b> ${nm}</a>`;
  }
  if (sym && plabInIdx(sym)) return `<a data-cvgo="${plabX(sym)}" class="plab-co"><b>${plabX(plabSym(sym))}</b> ${nm}</a>`;
  if (sym && sym !== name) return `<span class="plab-co off" data-tip="${plabX(sym)} is not on the Cockpit"><b>${plabX(sym)}</b> ${nm}</span>`;
  return `<span class="plab-co off" data-tip="private company or not on the Cockpit">${nm}</span>`;
}

/* ---------- data ---------- */
function plabLoadIdx() {
  if (!PLAB.idxP) {
    PLAB.idxP = fetch('data/plab/index.json', { cache: 'no-store' })
      .then(r => (r.ok ? r.json() : null)).catch(() => null)
      .then(d => { PLAB.idx = d && d.rows ? d : null; return PLAB.idx; });
  }
  return PLAB.idxP;
}
function plabLoadCo(sym) {
  if (PLAB.co[sym] !== undefined) return Promise.resolve(PLAB.co[sym]);
  if (!PLAB.pend[sym]) {
    PLAB.pend[sym] = fetch('data/plab/co/' + encodeURIComponent(sym) + '.json', { cache: 'no-store' })
      .then(r => (r.ok ? r.json() : null)).catch(() => null)
      .then(d => { PLAB.co[sym] = d || null; delete PLAB.pend[sym]; return PLAB.co[sym]; });
  }
  return PLAB.pend[sym];
}
/* the profiled symbol for a subject: itself, else one of its other lines / share classes (cvSameCompany) */
function plabKeyFor(S) {
  const rows = PLAB.idx && PLAB.idx.rows;
  if (!rows || !S) return null;
  if (rows[S.symbol]) return S.symbol;
  const tw = PLAB.idx.twins && PLAB.idx.twins[S.symbol];      // ADR ↔ home line the 2% market-cap match misses (state/plab/twins.json)
  if (tw && rows[tw]) return tw;
  const same = typeof cvSameCompany === 'function' ? plabTry(() => cvSameCompany(S), null) : null;
  if (same && same.forEach) { let hit = null; same.forEach((kind, s) => { if (!hit && rows[s]) hit = s; }); if (hit) return hit; }
  return null;
}
function plabShard(sym) {                         // = company_fin.js finShard / fetch_financials.shard_of
  let h = 0x811c9dc5;
  for (const b of new TextEncoder().encode(String(sym))) { h ^= b; h = Math.imul(h, 0x01000193) >>> 0; }
  return (h & 0xff).toString(16).padStart(2, '0');
}
function plabLoadFin(sym) {
  if (PLAB.fin[sym] !== undefined) return Promise.resolve(PLAB.fin[sym]);
  if (!PLAB.finP[sym]) {
    const dir = typeof DATA_DIR === 'string' ? DATA_DIR : 'data/';
    PLAB.finP[sym] = fetch(dir + 'fin/' + plabShard(sym) + '.json', { cache: 'no-store' })
      .then(r => (r.ok ? r.json() : {})).catch(() => ({}))
      .then(sh => { PLAB.fin[sym] = (sh && sh[sym]) || null; delete PLAB.finP[sym]; return PLAB.fin[sym]; });
  }
  return PLAB.finP[sym];
}
const plabTheme = id => (PLAB.idx && plabArr(PLAB.idx.themes).find(t => t.id === id)) || null;
const plabRow = s => (PLAB.idx && PLAB.idx.rows && PLAB.idx.rows[s]) || null;
function plabName(s, fallback) {
  const r = plabRow(s); if (r && r.name) return r.name;
  const idx = typeof cvIndex === 'function' ? plabTry(() => cvIndex(), null) : null;
  const ir = idx && idx.get(s); return (ir && ir.name) || fallback || s;
}

/* ---------- small renderers ---------- */
function plabTile(k, v, s, tip, cls) {
  return `<div class="cv-tile plab-tile${cls ? ' ' + cls : ''}"${tip ? ` data-tip="${plabX(tip)}"` : ''}><div class="k">${k}</div><div class="v">${v}</div>${s ? `<div class="s">${s}</div>` : ''}</div>`;
}
const plabChip = (lab, cls, tip) => `<span class="chip ${cls || 'chip-grey'}"${tip ? ` data-tip="${plabX(tip)}"` : ''}>${lab}</span>`;
function plabYpn(v) { return v === 'yes' ? ['Yes', 'chip-green'] : v === 'partial' ? ['Partial', 'chip-amber'] : ['No', 'chip-grey']; }
function plabMoatChip(w, score) {
  const cls = w === 'wide' ? 'chip-green' : w === 'narrow' ? 'chip-amber' : 'chip-grey';
  return plabChip(`${w === 'wide' ? 'Wide' : w === 'narrow' ? 'Narrow' : 'No'} moat${plabFin(score) ? ' · ' + score + '/10' : ''}`, cls, 'Moat width and 0–10 score from the research profile (six dimensions, see the Moat card)');
}
function plabBar(v, max, cls) { const w = plabFin(v) && max > 0 ? Math.max(0, Math.min(100, v / max * 100)) : 0; return `<span class="plab-bar${cls ? ' ' + cls : ''}"><i style="width:${w.toFixed(0)}%"></i></span>`; }
function plabStageTrack(stage, small) {
  const i = PLAB_STAGES.indexOf(stage);
  return `<span class="plab-track${small ? ' sm' : ''}" data-tip="${plabX('Stage: ' + (PLAB_STAGE_LAB[stage] || stage) + ' — research → sampling → qualification → ramp → volume → mature → sunset')}">${PLAB_STAGES.slice(0, 6).map((s, j) => `<i class="${j <= i ? 'on' : ''}${j === i ? ' cur' : ''}"></i>`).join('')}<em>${plabX(PLAB_STAGE_LAB[stage] || stage || '—')}</em></span>`;
}
function plabSrc(P, id) {
  if (!plabFin(id)) return '';
  const s = plabArr(P.sources).find(x => x.id === id);
  if (!s) return '';
  return `<a class="plab-src" href="${plabX(s.u || '#')}" target="_blank" rel="noopener" data-tip="${plabX((s.t || '') + (s.d ? ' · ' + plabDate(s.d) : '') + (s.kind ? ' · ' + s.kind : ''))}">${id}</a>`;
}
function plabConf(c) { return c === 'h' ? plabChip('confidence high', 'chip-green', 'key claims from filings and company materials') : c === 'm' ? plabChip('confidence medium', 'chip-amber', 'some claims rest on reputable press') : plabChip('confidence low', 'chip-grey', 'thin sourcing — read with care'); }

/* ---------- page nav ---------- */
function plabPagesNav(S, pg, has) {
  const sym = plabSym(S.symbol), idx = PLAB.idx, n = idx ? idx.n : 0;
  const th = has ? plabArr(PLAB.co[PLAB.sym].themes) : [];
  const tip = {
    co: has ? `${sym}: what it builds, how the technology works, the chain, the moat, the roadmap, the race, what management says` : `${sym} has no researched profile yet — a light card from the business profile`,
    land: `The landscape: today's bottlenecks and breakthroughs, the companies ranked under each, startups to watch, and the best-positioned shortlist across ${n} profiled companies`,
    race: has && th.length ? `${sym}'s arena${th.length > 1 ? 's' : ''} as one matrix — every profiled company in ${th.map(t => (plabTheme(t.id) || {}).name || t.id).join(' · ')}` : 'The race in this company\'s theme — needs a profile',
    all: `Every profiled company (${n}) with stance, position, moat, breakthrough and the composite score, sortable`,
    prod: `${sym}: output per quarter and year split by product (QoQ, YoY), revenue mix, capacity, the production timeline planned vs actual, technology transitions, and who gets the output`,
    buy: 'Who buys from whom: customers × researched suppliers, each cell the customer\'s share of that supplier\'s output',
  };
  const nn = { co: '', land: idx ? String(plabArr(idx.themes).filter(t => t.cos && t.cos.length).length) : '', race: has && th.length ? String(new Set(th.flatMap(t => plabArr((plabTheme(t.id) || {}).cos).map(c => c.s))).size) : '', all: n ? String(n) : '' };
  return `<div class="cmp-seg plab-pages" role="tablist" aria-label="Product pages">${PLAB_PAGES.map(([id, lab]) => `<button type="button" role="tab" data-plab-pg="${id}" class="${id === pg ? 'on' : ''}" aria-selected="${id === pg}" data-tip="${plabX(tip[id])}">${id === 'co' ? `${plabX(sym)} product` : lab}${nn[id] ? `<span class="n">${nn[id]}</span>` : ''}</button>`).join('')}</div>`;
}
function plabGoPage(pg) {
  if (!PLAB.S || !PLAB_PAGES.some(p => p[0] === pg)) return;
  PLAB.pg = pg;
  plabTry(plabPaint);
  const el = typeof CV === 'object' && CV ? CV.el : null, box = document.getElementById('cv-plab');
  if (el && box) {
    const bar = el.querySelector('.cv-top'), y = box.getBoundingClientRect().top - el.getBoundingClientRect().top + el.scrollTop - (bar ? bar.offsetHeight : 0) - 6;
    if (el.scrollTop > y) el.scrollTop = Math.max(0, y);
  }
}

/* ═══════════════════ company page blocks ═══════════════════ */
function plabHeadHtml(S, P, key) {
  const d = PLAB.idx;
  const via = key && key !== S.symbol ? ` · profiled under <a data-cvgo="${plabX(key)}">${plabX(plabSym(key))}</a>, the other line of this company` : '';
  const links = P ? [P.site ? plabA(P.site, 'company site ↗', 'plab-ext') : '', P.products_url ? plabA(P.products_url, 'products ↗', 'plab-ext') : '', P.ir ? plabA(P.ir, 'investor relations ↗', 'plab-ext') : ''].filter(Boolean).join(' · ') : '';
  return `<div class="plab-top"><h3>Product &amp; technology <span class="muted">— what it builds, how it works, who needs it, and where it stands in the race</span></h3>
    <span class="muted plab-asof" data-tip="Researched profiles are written from company materials (product pages, filings, earnings calls, keynotes) and re-checked after each earnings season; live numbers on this page are TradingView's and refresh nightly.">${P ? `profile ${plabDate(P.as_of)}` : d ? `${d.n} companies profiled` : ''}${via}</span></div>${links ? `<div class="plab-links">${links}</div>` : ''}`;
}

function plabVerdictHtml(S, P) {
  const v = plabObj(P.verdict), st = PLAB_STANCE[v.stance] || ['—', 'chip-grey', ''], bt = plabObj(v.breakthrough), bn = plabObj(plabObj(P.chain).bottleneck), m = plabObj(P.moat);
  const loss = plabObj(P.mgmt).plan_to_profit != null || (plabFin(S.op_margin) && S.op_margin < 0);
  const pills = [
    `<span class="lab">Stance</span>${plabChip(st[0], st[1], st[2])}`,
    `<span class="lab">Position</span>${plabChip(PLAB_POS[v.position] || v.position || '—', v.position === 'leader' || v.position === 'co_leader' ? 'chip-green' : v.position === 'fast_follower' ? 'chip-blue' : 'chip-grey', v.gap || '')}`,
    `<span class="lab">Bottleneck</span>${plabChip(plabYpn(bn.is)[0] + (bn.sole_source ? ' · sole source' : ''), plabYpn(bn.is)[1], bn.what || '')}`,
    `<span class="lab">Moat</span>${plabMoatChip(m.w, m.score)}`,
    `<span class="lab">Breakthrough</span>${plabChip(plabYpn(bt.is)[0], plabYpn(bt.is)[1], (bt.what || '') + (bt.metric ? ' · test: ' + bt.metric : ''))}`,
    `<span class="lab">Profit</span>${loss ? plabChip('loss-making', 'chip-red', 'operating loss — see the plan to profitability below') : plabChip('profitable', 'chip-green', 'operating profit (TradingView, trailing twelve months)')}`,
    `<span class="lab">Conviction</span>${plabChip(v.conviction === 'h' ? 'high' : v.conviction === 'm' ? 'medium' : 'low', v.conviction === 'h' ? 'chip-green' : v.conviction === 'm' ? 'chip-amber' : 'chip-grey', 'the analyst\'s own confidence in the call')}`,
    plabConf(P.conf),
  ];
  /* 2026-11-28 owner "text heavy": why folds behind a count, watch items are date chips (the reason is the tip) */
  const why = plabArr(v.why).map(w => `<li>${plabX(w)}</li>`).join('');
  const watch = plabArr(v.watch).map(w => `<span class="plab-wchip" data-tip="${plabX(w.why || '')}"><b>${plabWhenLab(w.when)}</b>${plabX(w.what)}</span>`).join('');
  return `<section class="cv-card cv-verdict plab-verdict">
    <p class="plab-call"><b>${plabX(v.one || '')}</b>${v.gap ? ` <span class="muted">${plabX(v.gap)}</span>` : ''}</p>
    <div class="blg-pills plab-pills">${pills.join('')}</div>
    ${watch ? `<div class="plab-watch"><span class="lab">What to watch next</span><div class="plab-wchips">${watch}</div></div>` : ''}
    ${why || bt.what ? `<details class="plab-more"><summary>Why${why ? ` (${plabArr(v.why).length} reasons)` : ''}${bt.what ? ' · breakthrough test' : ''}</summary>${why ? `<ul class="plab-why">${why}</ul>` : ''}
    ${bt.what ? `<p class="plab-bt"><span class="lab">Breakthrough?</span> ${plabX(bt.what)}${bt.metric ? ` <span class="muted">· the test: ${plabX(bt.metric)}</span>` : ''}</p>` : ''}</details>` : ''}
  </section>`;
}

function plabTilesHtml(S, P, F) {
  const t = [], m = plabObj(P.moat), v = plabObj(P.verdict), ch = plabObj(P.chain), bn = plabObj(ch.bottleneck);
  const tv = 'TradingView, live (fundamentals as of the last close)';
  if (plabFin(S.rnd)) t.push(plabTile('R&amp;D / revenue', plabPct(S.rnd), 'trailing 12 months', 'Research and development spend as a share of revenue — ' + tv));
  const ttm = F && F.s && F.s.ttm;
  if (ttm && plabFin(ttm.rd) && ttm.rd > 0) t.push(plabTile('R&amp;D spend', plabMoney(ttm.rd, F.cur), 'trailing 12 months', 'Research and development, as reported — TradingView statement history'));
  if (plabFin(S.gross_margin)) t.push(plabTile('Gross margin', plabPct(S.gross_margin), plabFin(S.gross_margin_p) ? 'pct ' + Math.round(S.gross_margin_p) + ' of market' : '', 'Pricing power shows up here first — ' + tv));
  if (plabFin(S.op_margin)) t.push(plabTile('Operating margin', `<span class="${S.op_margin < 0 ? 'neg' : ''}">${plabPct(S.op_margin)}</span>`, plabFin(S.opm_delta) ? `${S.opm_delta >= 0 ? '+' : '−'}${Math.abs(S.opm_delta).toFixed(1)} pt vs a year ago` : '', tv));
  if (plabFin(S.rev_g)) t.push(plabTile('Revenue growth', plabPct(S.rev_g), 'year on year', tv));
  if (plabFin(S.fcf_margin)) t.push(plabTile('FCF margin', plabPct(S.fcf_margin), 'trailing 12 months', 'Free cash flow / revenue — ' + tv));
  t.push(plabTile('Moat', `${plabFin(m.score) ? m.score + '<span class="muted">/10</span>' : '—'} ${plabBar(m.score, 10)}`, m.w ? `${m.w} · holds ~${plabFin(m.durability_yrs) ? m.durability_yrs + ' yrs' : '?'}` : '', 'Overall moat score from six dimensions (see the Moat card) and how many years it should hold'));
  t.push(plabTile('Position', PLAB_POS[v.position] || '—', v.gap || '', 'Where it stands against the best competitor in its arena'));
  t.push(plabTile('Bottleneck', plabYpn(bn.is)[0], bn.share || (bn.sole_source ? 'sole source' : '') || '', bn.why || bn.what || '', bn.is === 'yes' ? 'plab-ok' : ''));
  const cust = plabArr(ch.customers).filter(c => plabFin(c.share)).sort((a, b) => b.share - a.share)[0];
  if (cust) t.push(plabTile('Top customer', `${plabPct01(cust.share)}`, plabX(cust.name), ch.concentration || 'largest customer\'s share of revenue, from the filing'));
  const prods = plabArr(P.products);
  if (prods.length) t.push(plabTile('Products', String(prods.length), prods.filter(p => p.stage === 'ramp' || p.stage === 'sampling' || p.stage === 'qualification').length + ' ramping / sampling', 'Products and platforms profiled below, and how many are still ramping'));
  const rm = plabArr(P.roadmap);
  if (rm.length) { const nxt = rm.filter(r => r.status !== 'shipped')[0]; t.push(plabTile('Next on the roadmap', nxt ? plabWhenLab(nxt.when) : '—', nxt ? plabX(nxt.what) : '', nxt ? `${nxt.status}${nxt.kind ? ' · ' + nxt.kind : ''}` : '')); }
  return `<div class="cv-tiles plab-tiles">${t.join('')}</div>`;
}
function plabMoney(v, ccy) {
  if (!plabFin(v)) return '—';
  const sym = ccy === 'USD' || !ccy ? '$' : ccy === 'EUR' ? '€' : ccy === 'JPY' ? '¥' : ccy === 'GBP' ? '£' : ccy === 'KRW' ? '₩' : ccy === 'TWD' ? 'NT$' : ccy === 'HKD' ? 'HK$' : ccy === 'CNY' ? 'CN¥' : ccy === 'DKK' ? 'DKK ' : ccy === 'INR' ? '₹' : ccy + ' ';
  const a = Math.abs(v), s = v < 0 ? '−' : '';
  if (a >= 1e12) return s + sym + (a / 1e12).toFixed(2) + 'T';
  if (a >= 1e9) return s + sym + (a / 1e9).toFixed(a >= 1e11 ? 0 : 1) + 'B';
  if (a >= 1e6) return s + sym + (a / 1e6).toFixed(a >= 1e8 ? 0 : 1) + 'M';
  return s + sym + Math.round(a).toLocaleString('en-US');
}

function plabProductsHtml(P) {
  const prods = plabArr(P.products);
  if (!prods.length) return '';
  const roleCls = { core: 'chip-green', growing: 'chip-blue', new: 'chip-amber', legacy: 'chip-grey' };
  const cards = prods.map((p, i) => {
    const spec = plabArr(p.spec).filter(s => s && s.k).map(s => `<tr><td class="k">${plabX(s.k)}</td><td class="v">${plabX(s.v)}</td><td class="vs muted">${s.vs ? 'vs ' + plabX(s.vs) : ''}</td></tr>`).join('');
    return `<article class="plab-prod${p.role === 'core' ? ' core' : ''}">
      <header><div class="plab-pn"><b>${plabX(p.name)}</b>${p.cat ? `<span class="muted"> · ${plabX(p.cat)}</span>` : ''}</div>
        <div class="plab-pm">${plabChip(p.role || '', roleCls[p.role] || 'chip-grey', p.role === 'core' ? 'the main revenue line' : p.role === 'growing' ? 'growing fast, not yet the core' : p.role === 'new' ? 'new — early revenue or pre-revenue' : 'legacy, shrinking share')}${plabStageTrack(p.stage, true)}</div></header>
      ${plabFin(p.share) ? `<div class="plab-share" data-tip="${plabX(p.share_note || 'share of revenue')}">${plabBar(p.share, 1, 'acc')}<span>${plabPct01(p.share)} of revenue${p.share_note ? ` <em class="muted">· ${plabX(p.share_note)}</em>` : ''}</span></div>` : ''}
      <p class="plab-what">${plabX(p.what || '')}</p>
      ${p.how ? `<p class="plab-how"><span class="lab">How it works</span> ${plabX(p.how)}</p>` : ''}
      <details class="plab-more"><summary>How it is made${spec ? ' · key specs' : ''}${p.url ? ' · product page' : ''}</summary>
        ${p.made ? `<p><span class="lab">Made</span> ${plabX(p.made)}</p>` : ''}
        ${spec ? `<table class="plab-spec"><tbody>${spec}</tbody></table>` : ''}
        ${p.url ? `<p class="plab-purl">${plabA(p.url, plabX(plabHost(p.url)) + ' ↗', 'plab-ext')}</p>` : ''}
      </details>
    </article>`;
  }).join('');
  return `<section class="cv-card plab-products"><div class="blg-head"><h3>Products <span class="muted">— what each one is, how the technology works, where it is in its life</span></h3>
    <span class="plab-legend"><span><i class="plab-dot on"></i>stage reached</span><span><i class="plab-dot"></i>ahead</span></span></div>
    <div class="plab-pgrid">${cards}</div></section>`;
}

function plabChainHtml(S, P) {
  const ch = plabObj(P.chain), bn = plabObj(ch.bottleneck), sup = plabArr(ch.suppliers), cus = plabArr(ch.customers);
  if (!sup.length && !cus.length) return '';
  const node = (x, side) => {
    const badges = side === 'in' ? [x.sole ? plabChip('sole source', 'chip-red', 'the only qualified supplier of this input') : '', x.critical ? plabChip('critical', 'chip-amber', 'a critical input — no quick substitute') : ''] : [plabFin(x.share) ? plabChip(plabPct01(x.share) + ' of revenue', 'chip-blue', x.note || 'share of revenue, from the filing') : ''];
    return `<div class="plab-node ${side}"><div class="n">${plabCo(x.sym, x.name)}</div><div class="w muted">${plabX(x.what || '')}</div>${badges.filter(Boolean).length ? `<div class="b">${badges.filter(Boolean).join(' ')}</div>` : ''}${side === 'out' && plabFin(x.share) ? plabBar(x.share, 1, 'acc') : ''}</div>`;
  };
  const prods = plabArr(P.products).slice(0, 5).map(p => `<span class="chip ${p.role === 'core' ? 'chip-green' : 'chip-grey'}">${plabX(p.name)}</span>`).join(' ');
  const ypn = plabYpn(bn.is);
  return `<section class="cv-card plab-chain"><div class="blg-head"><h3>Value chain <span class="muted">— who it depends on, who depends on it</span></h3>
    <span class="muted plab-asof">${ch.position ? plabX(ch.position) : ''}</span></div>
    <div class="plab-flow" id="plab-flow">
      <svg class="plab-wires" aria-hidden="true"></svg>
      <div class="plab-col"><div class="plab-ch">Suppliers</div>${sup.map(x => node(x, 'in')).join('')}</div>
      <div class="plab-col mid"><div class="plab-ch">&nbsp;</div><div class="plab-node me" id="plab-me"><div class="n"><b>${plabX(plabShort(P.name || S.name || S.symbol))}</b></div><div class="p">${prods}</div>
        <div class="b">${plabChip('bottleneck: ' + ypn[0].toLowerCase(), ypn[1], bn.what || '')}${bn.switch_cost ? plabChip('switching ' + bn.switch_cost, bn.switch_cost === 'high' ? 'chip-green' : bn.switch_cost === 'medium' ? 'chip-amber' : 'chip-grey', 'how costly it is for a customer to switch away') : ''}</div></div></div>
      <div class="plab-col"><div class="plab-ch">Customers</div>${cus.map(x => node(x, 'out')).join('')}</div>
    </div>
    ${bn.what || bn.why ? `<p class="plab-bn"><span class="lab">${bn.is === 'yes' ? 'Why it is the bottleneck' : bn.is === 'partial' ? 'Where it is a bottleneck' : 'Why it is not a bottleneck'}</span> ${plabX(bn.what || '')}${bn.share ? ` <b>${plabX(bn.share)}</b>.` : ''} ${plabX(bn.why || '')}${bn.lead_time ? ` <span class="muted">Lead time: ${plabX(bn.lead_time)}.</span>` : ''}</p>` : ''}
    ${ch.concentration ? `<p class="cv-note"><span class="lab">Concentration</span> ${plabX(ch.concentration)}</p>` : ''}
  </section>`;
}
function plabDrawChain() {
  const flow = document.getElementById('plab-flow'), me = document.getElementById('plab-me');
  if (!flow || !me) return;
  const svg = flow.querySelector('svg.plab-wires');
  const fr = flow.getBoundingClientRect(), mr = me.getBoundingClientRect();
  const W = fr.width, H = fr.height;
  svg.setAttribute('viewBox', `0 0 ${W.toFixed(0)} ${H.toFixed(0)}`);
  svg.setAttribute('width', W.toFixed(0)); svg.setAttribute('height', H.toFixed(0));
  const mx1 = mr.left - fr.left, mx2 = mr.right - fr.left, my = mr.top - fr.top + mr.height / 2;
  let g = '';
  flow.querySelectorAll('.plab-node.in, .plab-node.out').forEach(n => {
    const r = n.getBoundingClientRect(), y = r.top - fr.top + r.height / 2, isIn = n.classList.contains('in');
    const x1 = isIn ? r.right - fr.left : mx2, x2 = isIn ? mx1 : r.left - fr.left, ya = isIn ? y : my, yb = isIn ? my : y;
    const cx = (x1 + x2) / 2, strong = n.querySelector('.chip-red, .chip-blue') ? ' strong' : '';
    g += `<path d="M${x1.toFixed(1)},${ya.toFixed(1)} C${cx.toFixed(1)},${ya.toFixed(1)} ${cx.toFixed(1)},${yb.toFixed(1)} ${x2.toFixed(1)},${yb.toFixed(1)}" class="wire${strong}"/>`;
  });
  svg.innerHTML = g;
}

function plabMoatHtml(P) {
  const m = plabObj(P.moat), dims = plabObj(m.dims);
  if (!m.w && !plabFin(m.score)) return '';
  const bars = PLAB_DIMS.map(([k, lab]) => `<div class="plab-dim"><span class="k">${lab}</span>${plabBar(dims[k], 5, 'acc')}<b>${plabFin(dims[k]) ? dims[k] : '—'}</b></div>`).join('');
  return `<section class="cv-card plab-moat"><div class="blg-head"><h3>Moat <span class="muted">— why customers cannot easily leave, and how that erodes</span></h3>${plabMoatChip(m.w, m.score)}</div>
    <div class="plab-mgrid">
      <div class="plab-mscore"><div class="big">${plabFin(m.score) ? m.score : '—'}<span class="muted">/10</span></div><div class="muted">${plabFin(m.durability_yrs) ? `should hold ~${m.durability_yrs} years` : ''}</div>${bars}</div>
      <div class="plab-mtext">${plabArr(m.evidence).length ? `<div class="lab">Evidence</div><ul>${plabArr(m.evidence).slice(0, 2).map(x => `<li>${plabX(x)}</li>`).join('')}</ul>` : ''}
        ${plabArr(m.evidence).length > 2 || plabArr(m.erosion).length ? `<details class="plab-more"><summary>${plabArr(m.evidence).length > 2 ? `${plabArr(m.evidence).length - 2} more evidence` : ''}${plabArr(m.evidence).length > 2 && plabArr(m.erosion).length ? ' · ' : ''}${plabArr(m.erosion).length ? `how it erodes (${plabArr(m.erosion).length})` : ''}</summary>
        ${plabArr(m.evidence).length > 2 ? `<ul>${plabArr(m.evidence).slice(2).map(x => `<li>${plabX(x)}</li>`).join('')}</ul>` : ''}
        ${plabArr(m.erosion).length ? `<div class="lab">How it erodes</div><ul class="ero">${plabArr(m.erosion).map(x => `<li>${plabX(x)}</li>`).join('')}</ul>` : ''}</details>` : ''}</div>
    </div></section>`;
}

function plabRoadmapHtml(P) {
  const rm = plabArr(P.roadmap).filter(r => r && r.what);
  if (!rm.length) return '';
  const stCls = { shipped: 'chip-green', announced: 'chip-blue', expected: 'chip-amber', rumoured: 'chip-grey', rumored: 'chip-grey' };
  const rows = rm.map(r => `<tr><td class="w">${plabWhenLab(r.when)}</td><td>${plabX(r.what)}${plabSrc(P, r.src)}</td><td>${plabChip(r.status || '', stCls[r.status] || 'chip-grey')}</td><td class="muted">${plabX(r.kind || '')}</td></tr>`).join('');
  const rd = plabObj(P.rd);
  const progs = plabArr(rd.programs).map(p => `<li><b>${plabX(p.name)}</b>${p.when ? ` <span class="muted">${plabWhenLab(p.when)}</span>` : ''} — ${plabX(p.goal || '')}</li>`).join('');
  return `<section class="cv-card plab-road"><div class="blg-head"><h3>Roadmap 2025 → 2029 <span class="muted">— what is coming, dated, and how sure it is</span></h3>
    <span class="plab-legend"><span><i class="plab-dot st-shipped"></i>shipped</span><span><i class="plab-dot st-announced"></i>announced</span><span><i class="plab-dot st-expected"></i>expected</span><span><i class="plab-dot st-rumoured"></i>rumoured</span></span></div>
    <div class="plab-tl" id="plab-tl"></div>
    <details class="plab-more"><summary>All ${rm.length} items as a list, with sources${progs || rd.engine || rd.capex ? ' · R&amp;D engine' : ''}</summary>
    <table class="plab-rt"><tbody>${rows}</tbody></table>
    ${progs || rd.engine || rd.capex ? `<div class="plab-rd"><div class="lab">R&amp;D engine</div>${plabArr(rd.focus).length ? `<p class="plab-focus">${plabArr(rd.focus).map(f => `<span class="chip chip-grey">${plabX(f)}</span>`).join(' ')}</p>` : ''}${progs ? `<ul>${progs}</ul>` : ''}${rd.engine ? `<p>${plabX(rd.engine)}</p>` : ''}${rd.capex ? `<p><span class="lab">Capacity</span> ${plabX(rd.capex)}</p>` : ''}${rd.patents ? `<p class="muted">${plabX(rd.patents)}</p>` : ''}</div>` : ''}</details>
  </section>`;
}
/* Roadmap timeline (layout v2, 2026-10-28). The axis runs 2025 → end of 2029, as the card title says; later items
   sit past a break at the right edge instead of stretching the axis. Labels never overlap each other and never
   cross another item's stem: each goes in a row above or below the axis, centred on its dot or flagged to one side
   of it. Several greedy passes are tried and the one needing the fewest rows wins; a label with no room left is
   shortened (the table under the chart, and the hover tip, carry every line in full). */
const PLAB_TL = { LH: 15, PAD: 10, MAXD: 5, END: 2030 };
function plabTlMeasure(box) {
  const c = PLAB.tlCtx || (PLAB.tlCtx = document.createElement('canvas').getContext('2d'));
  c.font = `10.5px ${getComputedStyle(box).fontFamily || 'sans-serif'}`;   // = .plab-tl .lb
  return s => c.measureText(s).width;
}
function plabTlFit(s, maxW, m) {                 // longest prefix (cut at a word when it can) + … that fits maxW
  if (m(s) <= maxW) return s;
  let lo = 1, hi = s.length;
  while (lo < hi) { const k = (lo + hi + 1) >> 1; if (m(s.slice(0, k).trimEnd() + '…') <= maxW) lo = k; else hi = k - 1; }
  let t = s.slice(0, lo); const sp = t.lastIndexOf(' ');
  if (sp > lo * 0.6) t = t.slice(0, sp);
  return t.replace(/[\s,;:·–—-]+$/, '') + '…';
}
// one greedy pass over the items in `order`. Each item scores every legal spot — row d on side 0 (above) or 1
// (below), alignment m (centred) / s (text right of the stem) / e (text left of it), text level lv (0 = full) —
// and takes the cheapest: rows near the axis, no new row, full text, and above all not covering the stems of
// items still to come (a label over a dot it does not own walls that dot out of every row beyond it).
function plabTlPass(pts, W, order, pref) {
  const { PAD, MAXD } = PLAB_TL, placed = [], out = [], cnt = [0, 0], rows = [0, 0], todo = new Set(order);
  let cost = 0;
  const fits = (side, d, L, R, x) => placed.every(q => q.side !== side
    || ((q.d !== d || R + PAD <= q.L || L >= q.R + PAD)       // no overlap within the row
      && (q.d >= d || x < q.L - 3 || x > q.R + 3)             // this stem clears labels nearer the axis
      && (q.d <= d || q.x < L - 3 || q.x > R + 3)));          // this label clears stems that reach further out
  for (const i of order) {
    const p = pts[i]; let hit = null;
    todo.delete(i);
    for (let lv = 0; lv < p.v.length; lv++) {
      const w = p.v[lv].w;
      for (let d = 1; d <= MAXD; d++) for (const side of [0, 1]) for (const al of ['m', 's', 'e']) {
        let L = al === 'm' ? p.x - w / 2 : al === 's' ? p.x + 3 : p.x - 3 - w;
        if (al === 'm') L = Math.max(2, Math.min(W - 2 - w, L)); else if (L < 2 || L + w > W - 2) continue;
        const R = L + w;
        if (!fits(side, d, L, R, p.x)) continue;
        let cov = 0; todo.forEach(j => { if (pts[j].x >= L - 3 && pts[j].x <= R + 3) cov++; });
        const c = d * 3 + Math.max(0, d - rows[side]) * 12 + lv * 45 + cov * 13 + (cnt[side] > cnt[1 - side] ? 1 : 0)   // cov 13: 0 dropped labels over all 97 profiles at 340/700/959px (9 dropped 3)
          + (al === pref ? 0 : 0.6) + (al === 'm' ? 0 : 0.3);
        if (!hit || c < hit.c) hit = { i, lv, side, d, al, L, R, x: p.x, c };
      }
    }
    if (!hit) { out[i] = { i, none: true, x: p.x }; cost += 1000; continue; }   // no room anywhere: the dot alone (tip + table)
    placed.push(hit); out[i] = hit; cnt[hit.side]++; rows[hit.side] = Math.max(rows[hit.side], hit.d); cost += hit.c;
  }
  return { placed: out, cost: cost + (rows[0] + rows[1]) * 10 + Math.abs(rows[0] - rows[1]) * 3 };
}
function plabTlLayout(pts, W) {
  const LR = pts.map((_, i) => i), RL = LR.slice().reverse(), tries = [];
  for (const order of [LR, RL]) for (const al of ['m', 's', 'e']) tries.push([order, al]);
  let a = 0x9e3779b9 ^ pts.length ^ Math.round(W);            // seeded shuffles: the same profile at the same width
  const rnd = () => {                                          // always lays out the same way (mulberry32)
    a = a + 0x6D2B79F5 | 0; let t = Math.imul(a ^ a >>> 15, 1 | a);
    t = t + Math.imul(t ^ t >>> 7, 61 | t) ^ t; return ((t ^ t >>> 14) >>> 0) / 4294967296;
  };
  for (let k = 0; k < 42; k++) {
    const o = LR.slice();
    for (let i = o.length - 1; i > 0; i--) { const j = Math.floor(rnd() * (i + 1)); [o[i], o[j]] = [o[j], o[i]]; }
    tries.push([o, 'mse'[k % 3]]);
  }
  let best = null;
  for (const [order, al] of tries) { const r = plabTlPass(pts, W, order, al); if (!best || r.cost < best.cost) best = r; }
  return best.placed;
}
function plabDrawRoadmap() {
  const box = document.getElementById('plab-tl'), P = PLAB.sym && PLAB.co[PLAB.sym];
  if (!box || !P) return;
  const items = plabArr(P.roadmap).map(r => ({ r, x: plabWhenNum(r.when) })).filter(o => o.x != null).sort((a, b) => a.x - b.x);
  if (!items.length) { box.innerHTML = ''; return; }
  const { LH, END } = PLAB_TL, W = Math.max(300, box.clientWidth || 600), ml = 14, mr = 14, f1 = v => v.toFixed(1);
  const lateYrs = [...new Set(items.filter(o => o.x >= END).map(o => Math.floor(o.x)))];
  const gw = lateYrs.length ? 22 + 40 * lateYrs.length : 0, xr = W - mr - gw;      // right gutter past the axis break
  const x0 = Math.min(2025, Math.floor(items[0].x));
  const slot = v => xr + 22 + 40 * lateYrs.indexOf(Math.floor(v));
  const xm = v => ml + (v - x0) / (END - x0) * (xr - ml), xx = v => v >= END ? slot(v) + 6 + (v - Math.floor(v)) * 28 : xm(v);
  const m = plabTlMeasure(box), maxW = Math.round(Math.min(230, Math.max(110, (W - ml - mr) * 0.3)));
  let px = -1e9;
  const pts = items.map(o => {
    const s = String(o.r.what || ''), x = Math.max(xx(o.x), Math.min(px + 7, o.x >= END ? W - mr : xr));   // same-month dots sit side by side
    px = x;
    return { x, v: [maxW, Math.round(maxW * 0.62), 56].map(mw => { const t = plabTlFit(s, mw, m); return { t, w: Math.ceil(m(t)) }; }) };
  });
  const lay = plabTlLayout(pts, W);
  const dOf = s => Math.max(0, ...lay.filter(q => !q.none && q.side === s).map(q => q.d)), nA = Math.max(1, dOf(0)), nB = dOf(1);
  const yl = 20 + nA * LH, yA = d => yl - 10 - (d - 1) * LH, yB = d => yl + 33 + (d - 1) * LH;
  const H = nB ? yB(nB) + 6 : yl + 24;
  const dt = new Date(), now = dt.getFullYear() + (dt.getMonth() + (dt.getDate() - 0.5) / 31) / 12;
  let g = '';
  if (now >= x0 && now < END) g += `<line x1="${f1(xx(now))}" x2="${f1(xx(now))}" y1="15" y2="${yl + 7}" class="now"/>`;
  g += gw ? `<line x1="${ml}" x2="${f1(xr + 4)}" y1="${yl}" y2="${yl}" class="axis"/><line x1="${f1(xr + 18)}" x2="${W - mr}" y1="${yl}" y2="${yl}" class="axis"/><path d="M${f1(xr + 6)},${yl + 5}l4,-10M${f1(xr + 12)},${yl + 5}l4,-10" class="brk"/>`
    : `<line x1="${ml}" x2="${W - mr}" y1="${yl}" y2="${yl}" class="axis"/>`;
  let ax = '';
  for (let y = x0; y <= END; y++) ax += `<line x1="${f1(xm(y))}" x2="${f1(xm(y))}" y1="${yl - 5}" y2="${yl + 5}" class="tick"/><text x="${f1(xm(y))}" y="${yl + 17}" class="ax" text-anchor="${y === END && !gw ? 'end' : y === x0 ? 'start' : 'middle'}">${y}</text>`;
  lateYrs.forEach(y => { ax += `<text x="${f1(slot(y) + 20)}" y="${yl + 17}" class="ax" text-anchor="middle">${y}</text>`; });
  let stems = '', dots = '', labs = '';
  items.forEach((o, i) => {
    const q = lay[i], x = f1(q.x), up = q.side === 0, ty = up ? yA(q.d) : yB(q.d), mid = q.al === 'm';
    const y2 = up ? (mid ? ty + 4 : ty - 9) : (mid ? ty - 11 : ty + 2);
    const lab = String(o.r.what || ''), tip = `${plabWhenLab(o.r.when)} · ${lab} · ${o.r.status || ''}${o.r.kind ? ' · ' + o.r.kind : ''}`;
    dots += `<circle cx="${x}" cy="${yl}" r="5" class="st-${o.r.status || 'expected'}" data-tip="${plabX(tip)}"/>`;
    if (q.none) return;
    stems += `<line x1="${x}" x2="${x}" y1="${yl}" y2="${f1(y2)}" class="stem"/>`;
    labs += `<text x="${f1(q.L)}" y="${f1(ty)}" class="lb" data-tip="${plabX(tip)}">${plabX(pts[i].v[q.lv].t)}</text>`;
  });
  if (now >= x0 && now < END) labs += `<text x="${f1(Math.max(ml + 12, Math.min(xr - 12, xx(now))))}" y="11" class="ax now" text-anchor="middle">today</text>`;
  box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="Roadmap timeline">${g}${stems}${dots}${ax}${labs}</svg>`;
}

function plabRaceHtml(S, P) {
  const rc = plabObj(P.race), pl = plabArr(rc.players);
  if (!pl.length) return '';
  const th = plabTheme(rc.theme);
  const rows = pl.map(p => `<tr class="${p.sym === S.symbol || p.sym === PLAB.sym ? 'me' : ''}"><td class="n">${plabCo(p.sym, p.name)}${p.lead ? '<span class="plab-lead" data-tip="ahead in this arena today">★</span>' : ''}</td><td class="t">${plabStageTrack(p.stage)}</td><td class="muted">${plabX(p.note || '')}</td></tr>`).join('');
  return `<section class="cv-card plab-race"><div class="blg-head"><h3>The race <span class="muted">— ${plabX(rc.arena || (th ? th.name : ''))}</span></h3>${rc.metric ? `<span class="muted plab-asof">decided by: <b>${plabX(rc.metric)}</b></span>` : ''}</div>
    <div class="blg-scroll"><table class="plab-rc"><thead><tr><th>Player</th><th>Stage (research → sampling → qualification → ramp → volume → mature)</th><th>Note</th></tr></thead><tbody>${rows}</tbody></table></div>
    ${rc.verdict ? `<p class="plab-rv"><span class="lab">Who is ahead</span> ${plabX(rc.verdict)}</p>` : ''}
    ${th ? `<p class="cv-note">The whole theme as a matrix is on the <a href="#" data-plab-pg="race">Race</a> page; the landscape across themes on <a href="#" data-cvboard="landscape">Landscape</a>.</p>` : ''}
  </section>`;
}

function plabMgmtHtml(P) {
  const mg = plabObj(P.mgmt), qs = plabArr(mg.quotes);
  if (!qs.length && !mg.guidance_gist && !mg.credibility) return '';
  const card = q => `<blockquote class="plab-q"><p>“${plabX(q.q)}”</p><footer><b>${plabX(q.who || '')}</b>${q.d ? ` · ${plabDate(q.d)}` : ''}${q.topic ? ` ${plabChip(PLAB_TOPIC[q.topic] || q.topic, 'chip-grey')}` : ''}${plabSrc(P, q.src)}</footer></blockquote>`;
  const qd = qs.slice().sort((a, b) => String(b.d || '').localeCompare(String(a.d || '')));
  return `<section class="cv-card plab-mgmt"><div class="blg-head"><h3>What management says <span class="muted">— verbatim from the calls, newest first</span></h3></div>
    <div class="plab-qgrid">${qd.slice(0, 2).map(card).join('')}</div>${qd.length > 2 ? `<details class="plab-more"><summary>${qd.length - 2} more quotes</summary><div class="plab-qgrid">${qd.slice(2).map(card).join('')}</div></details>` : ''}
    ${mg.guidance_gist ? `<p><span class="lab">Guided</span> ${plabX(mg.guidance_gist)}</p>` : ''}
    ${mg.credibility ? `<p><span class="lab">Track record</span> ${plabX(mg.credibility)}</p>` : ''}
  </section>`;
}

function plabProfitHtml(S, P, F) {
  const pp = plabObj(P.mgmt).plan_to_profit;
  const loss = plabFin(S.op_margin) && S.op_margin < 0;
  if (!pp && !loss) return '';
  const tiles = pp ? [pp.status ? plabTile('Status', plabX(pp.status), '', '') : '', pp.burn ? plabTile('Burn', plabX(pp.burn), '', 'cash burn, management\'s or the filing\'s figure') : '', pp.runway ? plabTile('Runway', plabX(pp.runway), '', '') : '', pp.target ? plabTile('Target', plabX(pp.target), '', 'management\'s own breakeven target') : ''].filter(Boolean).join('') : '';
  return `<section class="cv-card plab-profit"><div class="blg-head"><h3>Plan to profitability <span class="muted">— ${loss ? 'operating loss today' : 'management\'s plan'}; the margin history is TradingView\'s</span></h3>${pp && plabFin(pp.src) ? plabSrc(P, pp.src) : ''}</div>
    <div class="plab-pgrid2"><div>${tiles ? `<div class="cv-tiles plab-tiles sm">${tiles}</div>` : ''}
      ${pp && pp.plan ? `<p class="plab-plan">${plabX(pp.plan)}</p>` : loss ? '<p class="cv-note">The profile records no stated plan to profitability.</p>' : ''}
      ${pp && plabArr(pp.milestones).length ? `<ul class="plab-ms">${plabArr(pp.milestones).map(x => `<li>${plabX(x)}</li>`).join('')}</ul>` : ''}</div>
      <div class="plab-mchart" id="plab-mchart"></div></div>
  </section>`;
}
function plabDrawMargins() {
  const box = document.getElementById('plab-mchart'), F = PLAB.S && PLAB.fin[PLAB.S.symbol];
  if (!box) return;
  const q = F && F.q, ql = F && F.ql;
  if (!q || !Array.isArray(q.rev) || !Array.isArray(ql)) { box.innerHTML = '<p class="cv-note">No quarterly statement history on the Cockpit for this listing.</p>'; return; }
  const n = Math.min(q.rev.length, ql.length);
  const ser = [];
  for (let i = n - 1; i >= 0; i--) {
    const rev = q.rev[i]; if (!plabFin(rev) || rev <= 0) continue;
    ser.push({ l: ql[i], eb: plabFin(q.ebitda && q.ebitda[i]) ? q.ebitda[i] / rev * 100 : null, ni: plabFin(q.ni && q.ni[i]) ? q.ni[i] / rev * 100 : null, gp: plabFin(q.gp && q.gp[i]) ? q.gp[i] / rev * 100 : null });
  }
  if (ser.length < 3) { box.innerHTML = '<p class="cv-note">Fewer than three quarters of history.</p>'; return; }
  const W = Math.max(260, box.clientWidth || 360), H = 170, ml = 36, mr = 10, mt = 14, mb = 26;
  const vals = ser.flatMap(o => [o.eb, o.ni, o.gp]).filter(plabFin);
  let lo = Math.min(0, ...vals), hi = Math.max(0, ...vals); if (hi - lo < 10) hi = lo + 10;
  lo = Math.floor(lo / 10) * 10 - (lo < 0 ? 5 : 0); hi = Math.ceil(hi / 10) * 10;
  const yy = v => mt + (hi - v) / (hi - lo) * (H - mt - mb), xx = i => ml + i / (ser.length - 1) * (W - ml - mr);
  let g = `<line x1="${ml}" x2="${W - mr}" y1="${yy(0).toFixed(1)}" y2="${yy(0).toFixed(1)}" class="zero"/>`;
  for (const v of [lo, (lo + hi) / 2, hi]) g += `<text x="${ml - 4}" y="${(yy(v) + 3).toFixed(1)}" class="ax" text-anchor="end">${Math.round(v)}%</text>`;
  const line = (k, cls) => { const pts = ser.map((o, i) => (plabFin(o[k]) ? `${xx(i).toFixed(1)},${yy(Math.max(lo, Math.min(hi, o[k]))).toFixed(1)}` : null)).filter(Boolean); return pts.length > 1 ? `<polyline points="${pts.join(' ')}" class="${cls}"/>` : ''; };
  g += line('gp', 'ln gp') + line('eb', 'ln eb') + line('ni', 'ln ni');
  ser.forEach((o, i) => { if (i % Math.ceil(ser.length / 6) === 0 || i === ser.length - 1) g += `<text x="${xx(i).toFixed(1)}" y="${H - 8}" class="ax" text-anchor="middle">${plabX(o.l)}</text>`; });
  const last = ser[ser.length - 1];
  box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="Margin history">${g}</svg>
    <div class="plab-legend"><span><i class="plab-sw gp"></i>gross margin ${plabFin(last.gp) ? Math.round(last.gp) + '%' : ''}</span><span><i class="plab-sw eb"></i>EBITDA margin ${plabFin(last.eb) ? Math.round(last.eb) + '%' : ''}</span><span><i class="plab-sw ni"></i>net margin ${plabFin(last.ni) ? Math.round(last.ni) + '%' : ''}</span><span class="muted">quarterly, TradingView</span></div>`;
}

function plabLeadersHtml(P) {
  const ld = plabArr(P.leaders), lk = plabObj(P.links);
  const list = (arr, lab) => { const a = plabArr(arr).filter(x => x && x.u); return a.length ? `<div class="plab-ll"><div class="lab">${lab}</div><ul>${a.map(x => `<li>${plabA(x.u, plabX(x.t || x.u), 'plab-ext')}<span class="muted">${x.outlet ? ' · ' + plabX(x.outlet) : ''}${x.d ? ' · ' + plabDate(x.d) : ''}</span></li>`).join('')}</ul></div>` : ''; };
  const cards = ld.map(l => `<div class="plab-leader"${l.bg ? ` data-tip="${plabX(l.bg)}"` : ''}><b>${plabX(l.name)}</b> <span class="muted">${plabX(l.role || '')}${l.since ? ` since ${l.since}` : ''}</span>${l.founder ? ' ' + plabChip('founder', 'chip-blue', 'founder-led') : ''}</div>`).join('');
  const links = list(lk.interviews, 'Leadership interviews') + list(lk.showcase, 'Product showcases & keynotes') + list(lk.transcripts, 'Earnings calls') + list(lk.filings, 'Filings');
  const pv = plabArr(P.private_peers);
  if (!cards && !links && !pv.length) return '';
  return `<section class="cv-card plab-people"><div class="blg-head"><h3>Leadership, interviews &amp; showcases</h3></div>
    ${cards ? `<div class="plab-lgrid">${cards}</div>` : ''}${links ? `<details class="plab-more"><summary>${[['interviews', 'interviews'], ['showcase', 'showcases'], ['transcripts', 'earnings calls'], ['filings', 'filings']].map(([k, w]) => { const n = plabArr(lk[k]).filter(x => x && x.u).length; return n ? `${n} ${w}` : ''; }).filter(Boolean).join(' · ')}</summary><div class="plab-lk">${links}</div></details>` : ''}
    ${pv.length ? `<div class="plab-ll"><div class="lab">${pv.some(x => x.sym) ? 'Private and newly listed companies to watch' : 'Private companies to watch'}</div><ul>${pv.map(x => `<li>${x.sym ? plabCo(x.sym, x.name) : `<b>${plabX(x.name)}</b>`} — ${plabX(x.what || '')}${x.status ? ` <span class="muted">· ${plabX(x.status)}</span>` : ''}</li>`).join('')}</ul></div>` : ''}
  </section>`;
}
function plabRisksHtml(P) {
  const rs = plabArr(P.risks);
  if (!rs.length) return '';
  const sev = { h: ['high', 'chip-red'], m: ['medium', 'chip-amber'], l: ['low', 'chip-grey'] };
  return `<section class="cv-card plab-risks"><div class="blg-head"><h3>What breaks the thesis</h3></div><ul>${rs.map(r => `<li>${plabChip((sev[r.sev] || sev.l)[0], (sev[r.sev] || sev.l)[1])} ${plabX(r.what)}${r.kind ? ` <span class="muted">· ${plabX(r.kind)}</span>` : ''}</li>`).join('')}</ul></section>`;
}
function plabSourcesHtml(P) {
  const ss = plabArr(P.sources);
  if (!ss.length && !P.notes) return '';
  return `<section class="cv-card plab-sources"><details><summary>Sources (${ss.length})${P.notes ? ' · caveats' : ''}</summary>
    ${P.notes ? `<p class="cv-note">${plabX(P.notes)}</p>` : ''}
    <ol>${ss.map(s => `<li id="plab-s${s.id}"><a href="${plabX(s.u || '#')}" target="_blank" rel="noopener">${plabX(s.t || s.u)}</a><span class="muted">${s.kind ? ' · ' + plabX(s.kind) : ''}${s.d ? ' · ' + plabDate(s.d) : ''} · ${plabX(plabHost(s.u))}</span></li>`).join('')}</ol>
    <p class="cv-note">Written by the Cockpit's research lanes from the company's own materials and the sources above; checked for valuation language; no financial figures except disclosed mixes, shares and capacities. Not investment advice.</p></details></section>`;
}
function plabHowHtml() {
  const w = PLAB.idx && PLAB.idx.weights;
  return `<section class="cv-card plab-how"><details><summary>How to read this page</summary><ul>
    <li><b>Stance</b> — bottleneck owner: controls a step the chain cannot get elsewhere · enabler: a necessary input with real alternatives · beneficiary: rides the demand · challenger: must win share · commodity: competes on price · optionality: unproven product, binary payoff.</li>
    <li><b>Position</b> — against the best competitor in its arena, with the gap in quarters, generations or the deciding metric.</li>
    <li><b>Moat score</b> — six dimensions scored 0–5 (IP, process know-how, scale and cost, switching costs, ecosystem, brand and regulation), summarised 0–10 with the years it should hold.</li>
    <li><b>Breakthrough</b> — yes only when a product is ≥10× better on a metric that matters or enables something not possible before; partial when it is a step change inside an existing category.</li>
    <li><b>Composite score</b> (Landscape and Coverage) — best theme role (${w ? Object.entries(w.role).map(([k, v]) => `${k} ${v}`).join(', ') : 'owner 3 … challenger 1'}) + moat score ÷ 10 × 3 + position (${w ? Object.entries(w.position).map(([k, v]) => `${k.replace('_', ' ')} ${v}`).join(', ') : 'leader 2 … laggard 0'}) + breakthrough (yes 1, partial 0.5) + conviction (high 0.5, medium 0.25). Maximum 9.5. A ranking aid, not a rating.</li>
    <li><b>Live numbers</b> — R&amp;D intensity, margins, growth and the margin history are TradingView's and refresh nightly; the written profile is re-checked after each earnings season.</li></ul></details></section>`;
}

/* ═══════════════════ Landscape · Race · Coverage · light card ═══════════════════ */
function plabRowChip(s, r, withScore) {
  const st = PLAB_STANCE[r.stance] || ['', 'chip-grey', ''];
  return `<a data-cvgo="${plabX(s)}" class="plab-rc-chip ${st[1]}" data-tip="${plabX(`${r.name}: ${r.one || ''} · ${st[0]} · ${PLAB_POS[r.pos] || ''} · moat ${r.ms}/10`)}"><b>${plabX(plabSym(s))}</b> ${plabX(plabShort(r.name))}${withScore ? `<i>${r.score}</i>` : ''}</a>`;
}
function plabLandHtml(S) {
  const D = PLAB.idx;
  if (!D) return '<section class="cv-card"><p class="cv-note">The product index could not be loaded.</p></section>';
  const groups = plabArr(D.groups), themes = plabArr(D.themes);
  const top = plabArr(D.top).map(s => [s, D.rows[s]]).filter(x => x[1]);
  const short = top.slice(0, 10).map(([s, r], i) => `<tr class="${s === PLAB.sym ? 'me' : ''}"><td class="rk">${i + 1}</td><td class="n">${plabRowChip(s, r)}</td><td>${plabChip((PLAB_STANCE[r.stance] || ['—'])[0], (PLAB_STANCE[r.stance] || ['', 'chip-grey'])[1])}</td><td>${PLAB_POS[r.pos] || ''}</td><td class="b">${plabBar(r.ms, 10, 'acc')}<span>${r.ms}</span></td><td>${plabYpn(r.bt)[0]}</td><td class="muted">${plabArr(r.themes).map(t => (plabTheme(t.id) || { name: t.id }).name).join(' · ')}</td><td class="sc"><b>${r.score}</b></td></tr>`).join('');
  const sel = PLAB.theme;
  const cards = groups.map(([gid, glab]) => {
    const ts = themes.filter(t => t.group === gid);
    if (!ts.length) return '';
    return `<div class="plab-tgroup"><h4>${plabX(glab)}</h4><div class="plab-tgrid">${ts.map(t => {
      const st = PLAB_STATUS[t.status] || ['', 'chip-grey'];
      const cos = plabArr(t.cos);
      const mine = cos.some(c => c.s === PLAB.sym);
      return `<article class="plab-theme${mine ? ' me' : ''}${sel === t.id ? ' sel' : ''}" data-plab-theme="${plabX(t.id)}">
        <header><b>${plabX(t.name)}</b>${plabChip(st[0], st[1])}</header>
        <p class="why">${plabX(t.why || '')}</p>
        ${t.metric ? `<p class="muted"><span class="lab">Decided by</span> ${plabX(t.metric)}</p>` : ''}
        <div class="cos">${cos.length ? cos.map(c => plabRowChip(c.s, D.rows[c.s], true)).join('') : '<span class="muted">no profiled company yet</span>'}</div>
        <details><summary>what ends it · watch · startups</summary>
          ${t.ends ? `<p><span class="lab">Ends when</span> ${plabX(t.ends)}</p>` : ''}
          ${plabArr(t.watch).length ? `<p><span class="lab">Watch</span> ${plabArr(t.watch).map(plabX).join(' · ')}</p>` : ''}
          ${plabArr(t.private).filter(p => !p.sym).length ? `<p><span class="lab">Private</span> ${plabArr(t.private).filter(p => !p.sym).map(p => `<b>${plabX(p.name)}</b> (${plabX(p.what)})`).join(' · ')}</p>` : ''}
          ${plabArr(t.private).filter(p => p.sym).length ? `<p><span class="lab">Newly listed</span> ${plabArr(t.private).filter(p => p.sym).map(p => `${plabCo(p.sym, p.name)} (${plabX(p.what)}${p.status ? ' · ' + plabX(p.status) : ''})`).join(' · ')}</p>` : ''}
        </details></article>`;
    }).join('')}</div></div>`;
  }).join('');
  return `<section class="cv-card plab-land"><div class="blg-head"><h3>Best positioned today <span class="muted">— the composite across ${D.n} profiled companies (How to read explains the score)</span></h3><span class="muted plab-asof">themes as of ${plabDate(D.themes_as_of)} · profiles to ${plabDate(D.as_of)}</span></div>
    <div class="blg-scroll"><table class="plab-top"><thead><tr><th>#</th><th>Company</th><th>Stance</th><th>Position</th><th>Moat</th><th>Breakthrough</th><th>Themes</th><th>Score</th></tr></thead><tbody>${short}</tbody></table></div></section>
    <section class="cv-card plab-themes"><div class="blg-head"><h3>Bottlenecks &amp; breakthroughs <span class="muted">— what binds the industry now, what comes next, and who owns each step</span></h3>
      <span class="plab-legend">${Object.entries(PLAB_STATUS).map(([k, v]) => `<span>${plabChip(v[0], v[1])}</span>`).join('')}</span></div>${cards}</section>`;
}

function plabRaceMatrixHtml(S) {
  const D = PLAB.idx, P = PLAB.sym && PLAB.co[PLAB.sym];
  if (!D) return '<section class="cv-card"><p class="cv-note">The product index could not be loaded.</p></section>';
  const ids = P ? plabArr(P.themes).map(t => t.id) : [];
  if (!ids.length) return `<section class="cv-card"><p class="cv-note">${plabX(plabSym(S.symbol))} has no researched profile yet, so no arena is known. The Landscape page lists every theme.</p></section>`;
  const secs = ids.map(id => {
    const t = plabTheme(id); if (!t) return '';
    const cos = plabArr(t.cos);
    const rows = cos.map(c => {
      const r = D.rows[c.s]; if (!r) return '';
      const st = PLAB_STANCE[r.stance] || ['—', 'chip-grey'];
      const stg = (() => { const p = c.s === PLAB.sym && P ? P : null; if (p) { const me = plabArr(plabObj(p.race).players).find(x => x.sym === c.s); return me ? me.stage : null; } return null; })();
      return `<tr class="${c.s === PLAB.sym ? 'me' : ''}"><td class="n">${plabRowChip(c.s, r)}</td><td>${plabChip(PLAB_ROLE[c.role] || c.role, c.role === 'owner' ? 'chip-green' : c.role === 'enabler' ? 'chip-blue' : c.role === 'challenger' ? 'chip-amber' : 'chip-grey')}</td><td>${plabChip(st[0], st[1])}</td><td>${PLAB_POS[r.pos] || ''}<div class="muted sm">${plabX(r.gap || '')}</div></td><td class="b">${plabBar(r.ms, 10, 'acc')}<span>${r.ms}</span></td><td>${plabYpn(r.bt)[0]}</td><td>${plabYpn(r.bn)[0]}${r.sole ? ' · sole' : ''}</td><td>${r.loss ? plabChip('loss', 'chip-red') : plabChip('profit', 'chip-green')}</td><td class="sc"><b>${r.score}</b></td><td class="one muted">${plabX(r.one || '')}</td></tr>`;
    }).join('');
    const st = PLAB_STATUS[t.status] || ['', 'chip-grey'];
    const players = P && plabObj(P.race).theme === id ? plabArr(plabObj(P.race).players) : [];
    const ladder = players.length ? `<div class="plab-ladder"><div class="lab">Stage ladder — ${plabX(plabObj(P.race).arena || '')}</div><div class="blg-scroll"><table class="plab-rc sm"><tbody>${players.map(p => `<tr class="${p.sym === PLAB.sym ? 'me' : ''}"><td class="n">${plabCo(p.sym, p.name)}${p.lead ? '<span class="plab-lead">★</span>' : ''}</td><td class="t">${plabStageTrack(p.stage)}</td><td class="muted">${plabX(p.note || '')}</td></tr>`).join('')}</tbody></table></div></div>` : '';
    return `<section class="cv-card plab-rmx"><div class="blg-head"><h3>${plabX(t.name)} ${plabChip(st[0], st[1])}</h3><span class="muted plab-asof">${cos.length} profiled compan${cos.length === 1 ? 'y' : 'ies'} · decided by <b>${plabX(t.metric || '')}</b></span></div>
      <p class="cv-note">${plabX(t.why || '')}</p>
      <div class="blg-scroll"><table class="plab-mx"><thead><tr><th>Company</th><th>Role</th><th>Stance</th><th>Position</th><th>Moat</th><th>Breakthrough</th><th>Bottleneck</th><th>P&amp;L</th><th>Score</th><th>The call</th></tr></thead><tbody>${rows}</tbody></table></div>${ladder}</section>`;
  }).join('');
  return secs;
}

/* ── Coverage v2 (2026-10-28): rows grouped by SEGMENT, every column name opens sort + tick-box filters ──
   Why segment and not GICS sector: 68 of the 97 profiled companies are GICS "Information Technology", so a sector split
   is one 68-row block plus seven small ones. Segments come from each company's main theme (its race arena) and follow
   the chain — tools → chips → memory → networking → servers → power → nuclear → healthcare → frontier — 7–20 names each,
   all of whom compete for the same bottleneck. Group by Sector, Theme group or Main theme stays one click away.
   Filters: ticks ORed inside a list, ANDed across lists; counts are what each tick would show given the other filters.
   State (filters, grouping, folds, sort) lives in PLAB.cov and this browser's localStorage — the Product page itself
   is not in the URL. */
const PLAB_SEGS = [
  ['tools', 'Chipmaking tools & materials', ['wfe_litho', 'adv_packaging', 'materials']],
  ['chips', 'Chips & foundry', ['ai_compute', 'foundry']],
  ['memory', 'Memory & storage', ['hbm_memory']],
  ['network', 'Networking & optics', ['optics_interconnect']],
  ['servers', 'Servers & GPU clouds', ['neocloud']],
  ['software', 'AI models & software', ['software_ai']],
  ['ai_other', 'Other AI build-out', []],
  ['power', 'Power, grid & cooling', ['power_grid', 'cooling', 'power_semis']],
  ['nuclear', 'Nuclear & fuel', ['nuclear_fuel']],
  ['health', 'Healthcare', ['obesity_metabolic', 'gene_editing', 'surgical_robotics', 'ai_diagnostics', 'novel_mechanism']],
  ['frontier', 'Frontier tech', ['robotics_autonomy', 'space', 'quantum']],
];
const PLAB_SEG_FALL = { ai: 'ai_other', energy: 'power', health: 'health', frontier: 'frontier' };   // a new theme lands here until mapped
const PLAB_GB = [['seg', 'Segment'], ['gics', 'Sector'], ['grp', 'Theme group'], ['theme', 'Main theme'], ['none', 'None']];
const PLAB_GICS_SHORT = { 'Information Technology': 'Info tech', 'Communication Services': 'Comm services', 'Consumer Discretionary': 'Cons discretionary', 'Consumer Staples': 'Cons staples', 'Health Care': 'Health care', 'Real Estate': 'Real estate' };
const PLAB_COV_LS = 'plab.cov.v1';
const plabMainTh = r => r.race || (plabArr(r.themes)[0] || {}).id || '';
function plabSegOf(r) {
  const id = plabMainTh(r), s = PLAB_SEGS.find(x => x[2].includes(id));
  if (s) return s[0];
  const t = plabTheme(id);
  return PLAB_SEG_FALL[t && t.group] || 'ai_other';
}
const plabSizeBin = v => !plabFin(v) || v <= 0 ? '—' : v >= 2e11 ? 'Mega' : v >= 1e10 ? 'Large' : v >= 2e9 ? 'Mid' : 'Small';
const plabScoreBin = v => !plabFin(v) ? '—' : v >= 8 ? '8+' : v >= 7 ? '7–8' : v >= 6 ? '6–7' : v >= 5 ? '5–6' : v >= 4 ? '4–5' : 'under 4';
function plabFacets() {                           // id → {lab, v(row) → values, ord, name, tip, find, sub}
  const D = PLAB.idx, segLab = Object.fromEntries(PLAB_SEGS.map(x => [x[0], x[1]])), gl = Object.fromEntries(plabArr(D.groups));
  const thOrd = plabArr(D.groups).flatMap(([g]) => plabArr(D.themes).filter(t => t.group === g).map(t => t.id));
  const yp = { yes: 'Yes', partial: 'Partial', no: 'No' };
  return {
    mkt: { lab: 'Market', v: m => [m.mkt] },
    size: { lab: 'Size (market cap)', v: m => [plabSizeBin(m.mcap)], ord: ['Mega', 'Large', 'Mid', 'Small', '—'], tip: { Mega: '$200B and up', Large: '$10B – $200B', Mid: '$2B – $10B', Small: 'under $2B' } },
    co: { lab: 'Company', v: m => [m.s], name: k => `${plabSym(k)} ${plabShort((D.rows[k] || {}).name || k)}`, find: true },
    sec: { lab: 'GICS sector', v: m => [m.gics] },
    stance: { lab: 'Stance', v: m => [m.r.stance], ord: Object.keys(PLAB_STANCE), name: k => (PLAB_STANCE[k] || [k])[0], tip: k => (PLAB_STANCE[k] || [])[2] },
    pos: { lab: 'Position in its race', v: m => [m.r.pos], ord: Object.keys(PLAB_POS), name: k => PLAB_POS[k] || k },
    ms: { lab: 'Moat score (0–10)', v: m => [plabFin(m.r.ms) ? String(m.r.ms) : '—'], ord: ['10', '9', '8', '7', '6', '5', '4', '3', '2', '1', '0', '—'] },
    mw: { lab: 'Moat width', v: m => [m.r.mw || '—'], ord: ['wide', 'narrow', 'none'], name: k => ({ wide: 'Wide', narrow: 'Narrow', none: 'None' })[k] || k },
    bt: { lab: 'Breakthrough', v: m => [m.r.bt || 'no'], ord: ['yes', 'partial', 'no'], name: k => yp[k] || k },
    seg: { lab: 'Segment', v: m => [m.seg], ord: PLAB_SEGS.map(x => x[0]), name: k => segLab[k] || k },
    th: { lab: 'Theme (any of its themes)', v: m => plabArr(m.r.themes).map(t => t.id), ord: thOrd, name: k => (plabTheme(k) || { name: k }).name, sub: k => gl[(plabTheme(k) || {}).group] || '' },
    score: { lab: 'Score', v: m => [plabScoreBin(m.r.score)], ord: ['8+', '7–8', '6–7', '5–6', '4–5', 'under 4', '—'] },
    asof: { lab: 'Profile date', v: m => [m.r.as_of || '—'], name: k => plabDate(k) || '—', desc: true },
    conf: { lab: 'Evidence behind the profile', v: m => [m.r.conf || '—'], ord: ['h', 'm', 'l'], name: k => ({ h: 'High', m: 'Medium', l: 'Thin' })[k] || k },
    bn: { lab: 'Owns a bottleneck', v: m => [m.r.bn || 'no'], ord: ['yes', 'partial', 'no'], name: k => yp[k] || k },
    sole: { lab: 'Sole source', v: m => [m.r.sole ? 'yes' : 'no'], ord: ['yes', 'no'], name: k => k === 'yes' ? 'Sole source of its step' : 'Has rivals' },
    pl: { lab: 'P&L', v: m => [m.r.loss ? 'loss' : 'profit'], ord: ['profit', 'loss'], name: k => k === 'loss' ? 'Loss-making' : 'Profitable' },
    conv: { lab: 'Conviction of the call', v: m => [m.r.conv || '—'], ord: ['h', 'm', 'l'], name: k => ({ h: 'High', m: 'Medium', l: 'Low' })[k] || k },
  };
}
const PLAB_COV_COLS = [
  { k: 'name', lab: 'Company', fx: ['mkt', 'size', 'co'], st: ['A → Z', 'Z → A'], key: m => (m.r.name || m.s).toLowerCase(), tip: 'Market, size (market cap) or pick companies' },
  { k: 'sec', lab: 'Sector', fx: ['sec'], st: ['A → Z', 'Z → A'], key: m => m.gics, tip: 'GICS sector (TradingView)' },
  { k: 'stance', lab: 'Stance', fx: ['stance'], st: ['bottleneck owner first', 'optionality first'], key: m => Object.keys(PLAB_STANCE).indexOf(m.r.stance), tip: 'Where it sits in its supply chain' },
  { k: 'pos', lab: 'Position', fx: ['pos'], st: ['leader first', 'niche first'], key: m => Object.keys(PLAB_POS).indexOf(m.r.pos), tip: 'Place in its race' },
  { k: 'ms', lab: 'Moat', fx: ['ms', 'mw'], st: ['low → high', 'high → low'], key: m => m.r.ms, tip: 'Moat score 0–10 and width' },
  { k: 'bt', lab: 'Breakthrough', fx: ['bt'], st: ['no → yes', 'yes → no'], key: m => ['no', 'partial', 'yes'].indexOf(m.r.bt), tip: 'Has a product that changes what the chain can do' },
  { k: 'themes', lab: 'Themes', fx: ['seg', 'th'], st: ['chain order', 'reverse'], key: m => PLAB_SEGS.findIndex(x => x[0] === m.seg) * 100 + plabArr(PLAB.idx.themes).findIndex(t => t.id === plabMainTh(m.r)), tip: 'Segment or any theme' },
  { k: 'score', lab: 'Score', fx: ['score'], st: ['low → high', 'high → low'], key: m => m.r.score, tip: 'Composite ranking aid (How to read on the Landscape page)' },
  { k: 'as_of', lab: 'Profile', fx: ['asof', 'conf'], st: ['oldest first', 'newest first'], key: m => m.r.as_of || '', tip: 'Profile date and how much evidence is behind it' },
  { k: 'one', lab: 'The call', fx: ['q', 'bn', 'sole', 'pl', 'conv'], st: ['low conviction first', 'high conviction first'], key: m => ({ l: 0, m: 1, h: 2 })[m.r.conv] ?? -1, tip: 'Words in the call, bottleneck, sole source, P&L, conviction' },
];
function plabCovState() {
  if (PLAB.cov) return PLAB.cov;
  let s = null;
  try { s = JSON.parse(localStorage.getItem(PLAB_COV_LS) || 'null'); } catch (e) { s = null; }
  s = plabObj(s);
  const f = {};
  Object.entries(plabObj(s.f)).forEach(([k, v]) => { const a = plabArr(v).filter(x => typeof x === 'string'); if (a.length) f[k] = a; });
  PLAB.cov = { f, q: typeof s.q === 'string' ? s.q : '', grp: PLAB_GB.some(g => g[0] === s.grp) ? s.grp : 'seg', fold: plabArr(s.fold).filter(x => typeof x === 'string'), menu: null };
  if (PLAB_COV_COLS.some(c => c.k === s.sort)) { PLAB.sort = s.sort; PLAB.dir = s.dir === 1 ? 1 : -1; }
  return PLAB.cov;
}
function plabCovSave() {
  const C = PLAB.cov; if (!C) return;
  try { localStorage.setItem(PLAB_COV_LS, JSON.stringify({ f: C.f, q: C.q, grp: C.grp, fold: C.fold, sort: PLAB.sort, dir: PLAB.dir })); } catch (e) { /* storage blocked: state lasts for this visit */ }
}
function plabCovModel(D) {
  const ix = typeof cvIndex === 'function' ? plabTry(() => cvIndex(), null) : null;
  return Object.entries(D.rows).map(([s, r]) => {
    const e = (ix && ix.get(s)) || {};
    const hay = [s, r.name, r.one, r.gap, ...plabArr(r.themes).map(t => (plabTheme(t.id) || { name: t.id }).name)].join(' ').toLowerCase();
    return { s, r, seg: plabSegOf(r), gics: e.sector_raw || e.sector || '—', mkt: e.region || '—', mcap: e.mcap, hay };
  });
}
function plabCovPass(m, C, FX, skip) {
  for (const id in C.f) {
    if (id === skip || !FX[id]) continue;
    const sel = C.f[id]; if (!sel.length) continue;
    if (!FX[id].v(m).some(v => sel.includes(v))) return false;
  }
  if (skip !== 'q' && C.q) { const ws = C.q.toLowerCase().split(/\s+/).filter(Boolean); if (!ws.every(w => m.hay.includes(w))) return false; }
  return true;
}
function plabCovMenuHtml(c, C, FX, all) {
  const secs = c.fx.map(id => {
    if (id === 'q') return `<div class="plab-cm-sec"><div class="lab">Words in the call, name or themes${C.q ? ' <button type="button" class="plab-cm-clr" data-plab-unf="q">clear</button>' : ''}</div><input type="search" class="plab-cm-q" data-plab-q value="${plabX(C.q)}" placeholder="e.g. HBM, CoWoS, sole" aria-label="Words in the call" autocomplete="off" spellcheck="false" maxlength="60"></div>`;
    const fx = FX[id], sel = C.f[id] || [], pool = all.filter(m => plabCovPass(m, C, FX, id)), cnt = new Map(), keys = new Set(sel);
    for (const m of pool) for (const v of new Set(fx.v(m))) cnt.set(v, (cnt.get(v) || 0) + 1);
    for (const m of all) for (const v of fx.v(m)) keys.add(v);
    const ks = [...keys], nm = k => String(fx.name ? fx.name(k) : k);
    if (fx.ord) { const oi = k => { const i = fx.ord.indexOf(k); return i < 0 ? 999 : i; }; ks.sort((a, b) => oi(a) - oi(b) || a.localeCompare(b)); }
    else if (fx.desc) ks.sort((a, b) => b.localeCompare(a));
    else if (fx.find) ks.sort((a, b) => nm(a).localeCompare(nm(b)));
    else ks.sort((a, b) => (cnt.get(b) || 0) - (cnt.get(a) || 0) || a.localeCompare(b));
    let last = null;
    const opts = ks.map(k => {
      const n = cnt.get(k) || 0, tp = typeof fx.tip === 'function' ? fx.tip(k) : fx.tip ? fx.tip[k] : '', sub = fx.sub ? fx.sub(k) : null;
      const head = sub !== null && sub !== last ? `<div class="plab-cm-sub">${plabX(sub)}</div>` : '';
      last = sub;
      return `${head}<label class="plab-cm-o${n ? '' : ' zero'}"${tp ? ` data-tip="${plabX(tp)}"` : ''} data-find="${plabX(nm(k).toLowerCase())}"><input type="checkbox" data-plab-tick="${id}" value="${plabX(k)}"${sel.includes(k) ? ' checked' : ''}><span>${plabX(nm(k))}</span><i>${n}</i></label>`;
    }).join('');
    return `<div class="plab-cm-sec"><div class="lab">${plabX(fx.lab)}${sel.length ? ` <button type="button" class="plab-cm-clr" data-plab-unf="${id}">clear</button>` : ''}</div>${fx.find ? '<input type="search" class="plab-cm-find" data-plab-find placeholder="find a company" aria-label="Find a company" autocomplete="off" spellcheck="false">' : ''}<div class="plab-cm-opts${fx.find || ks.length > 12 ? ' long' : ''}">${opts}</div></div>`;
  }).join('');
  const so = PLAB.sort === c.k;
  return `<div class="plab-cm" id="plab-cm" role="dialog" aria-label="Sort and filter: ${plabX(c.lab)}"><div class="plab-cm-h"><b>${plabX(c.lab)}</b><button type="button" class="plab-cm-x" data-plab-cm="close" aria-label="Close (Esc)">✕</button></div>
    ${c.tip ? `<div class="plab-cm-def">${plabX(c.tip)}</div>` : ''}<div class="plab-cm-row"><button type="button" class="plab-chipb${so && PLAB.dir > 0 ? ' on' : ''}" data-plab-cm="asc">↑ ${plabX(c.st[0])}</button><button type="button" class="plab-chipb${so && PLAB.dir < 0 ? ' on' : ''}" data-plab-cm="desc">↓ ${plabX(c.st[1])}</button></div>${secs}</div>`;
}
function plabCoverageHtml() {
  const D = PLAB.idx;
  if (!D) return '<section class="cv-card"><p class="cv-note">The product index could not be loaded.</p></section>';
  const C = plabCovState(), FX = plabFacets(), all = plabCovModel(D), NC = PLAB_COV_COLS.length;
  const col = PLAB_COV_COLS.find(c => c.k === PLAB.sort) || PLAB_COV_COLS.find(c => c.k === 'score');
  const shown = all.filter(m => plabCovPass(m, C, FX, null)).sort((a, b) => {
    const x = col.key(a), y = col.key(b);
    return (x > y ? 1 : x < y ? -1 : 0) * PLAB.dir || (b.r.score || 0) - (a.r.score || 0) || a.s.localeCompare(b.s);
  });
  // one line of chrome: count · active filters as removable pills · group by
  const act = Object.entries(C.f).filter(([id, v]) => FX[id] && v.length);
  const nmOf = (id, k) => String(FX[id].name ? FX[id].name(k) : k);
  const pills = act.map(([id, v]) => { const ns = v.map(k => nmOf(id, k)); return `<button type="button" class="plab-pill" data-plab-unf="${id}" data-tip="click to remove this filter">${plabX(FX[id].lab.replace(/ \(.*\)$/, ''))}: ${plabX(ns.slice(0, 3).join(', ') + (ns.length > 3 ? ` +${ns.length - 3}` : ''))} <i>✕</i></button>`; }).join('')
    + (C.q ? `<button type="button" class="plab-pill" data-plab-unf="q" data-tip="click to remove this filter">words: “${plabX(C.q)}” <i>✕</i></button>` : '');
  const nAct = act.length + (C.q ? 1 : 0);
  const bar = `<div class="plab-cbar"><span class="plab-cn"><b>${shown.length}</b>${shown.length < all.length ? ` of ${all.length}` : ''} companies</span>${pills}`
    + (nAct > 1 ? '<button type="button" class="plab-pill x" data-plab-unf="*">✕ Clear all</button>' : '')
    + (nAct ? '' : '<span class="plab-hint">▾ click any column name to filter or sort</span>')
    + `<span class="plab-gb"><span class="lab">Group by</span>${PLAB_GB.map(([k, l]) => `<button type="button" class="plab-gbb${C.grp === k ? ' on' : ''}" data-plab-gb="${k}" aria-pressed="${C.grp === k}">${l}</button>`).join('')}</span></div>`;
  const th = PLAB_COV_COLS.map(c => {
    const on = c.fx.some(id => id === 'q' ? !!C.q : (C.f[id] || []).length), so = PLAB.sort === c.k, open = C.menu === c.k;
    return `<th data-col="${c.k}" class="${so ? 'on' : ''}"><span class="plab-thw"><button type="button" class="plab-thb" data-plab-cmenu="${c.k}" aria-haspopup="dialog" aria-expanded="${open}">${c.lab}${so ? `<i aria-hidden="true">${PLAB.dir < 0 ? '▼' : '▲'}</i>` : ''}</button><button type="button" class="plab-thm${on ? ' on' : ''}${open ? ' open' : ''}" data-plab-cmenu="${c.k}" aria-haspopup="dialog" aria-expanded="${open}" aria-label="Sort and filter: ${c.lab}">▾</button></span></th>`;
  }).join('');
  const tr = m => {
    const r = m.r, st = PLAB_STANCE[r.stance] || ['—', 'chip-grey'];
    return `<tr class="${m.s === PLAB.sym ? 'me' : ''}"><td class="n">${plabRowChip(m.s, r)}</td><td class="gics" data-tip="${plabX(m.gics)}">${plabX(PLAB_GICS_SHORT[m.gics] || m.gics)}</td><td>${plabChip(st[0], st[1], st[2])}</td><td>${PLAB_POS[r.pos] || ''}</td><td class="b">${plabBar(r.ms, 10, 'acc')}<span>${r.ms}</span></td><td>${plabYpn(r.bt)[0]}</td>${(() => { const ns = plabArr(r.themes).map(t => (plabTheme(t.id) || { name: t.id }).name); return `<td class="muted thm" data-tip="${plabX(ns.join(' · '))}">${plabX(ns.join(' · '))}</td>`; })()}<td class="sc"><b>${r.score}</b></td><td class="muted dt">${plabDate(r.as_of)}${r.conf === 'l' ? ' · thin' : ''}</td><td class="one muted" data-tip="${plabX(r.one || '')}"><span class="cl">${plabX(r.one || '')}</span></td></tr>`;
  };
  // the grouping: segment (default) · GICS sector · theme group · main theme · none
  const gl = Object.fromEntries(plabArr(D.groups)), segLab = Object.fromEntries(PLAB_SEGS.map(x => [x[0], x[1]]));
  const thOrd = plabArr(D.groups).flatMap(([g]) => plabArr(D.themes).filter(t => t.group === g).map(t => t.id));
  const gics = new Map(); all.forEach(m => gics.set(m.gics, (gics.get(m.gics) || 0) + 1));
  const G = {
    seg: { of: m => m.seg, name: g => segLab[g] || g, ord: PLAB_SEGS.map(x => x[0]) },
    gics: { of: m => m.gics, name: g => g, ord: [...gics.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(x => x[0]) },
    grp: { of: m => (plabTheme(plabMainTh(m.r)) || {}).group || '—', name: g => gl[g] || g, ord: plabArr(D.groups).map(x => x[0]) },
    theme: { of: m => plabMainTh(m.r), name: g => (plabTheme(g) || { name: g }).name, ord: thOrd },
  }[C.grp];
  let body;
  if (!shown.length) body = `<tr><td colspan="${NC}" class="plab-none">No company passes these filters — remove a pill above.</td></tr>`;
  else if (!G) body = shown.map(tr).join('');
  else {
    const by = new Map(), tot = new Map();
    shown.forEach(m => { const g = G.of(m); if (!by.has(g)) by.set(g, []); by.get(g).push(m); });
    all.forEach(m => { const g = G.of(m); tot.set(g, (tot.get(g) || 0) + 1); });
    const order = G.ord.filter(g => by.has(g)).concat([...by.keys()].filter(g => !G.ord.includes(g)));
    body = order.map(g => {
      const ms = by.get(g), key = C.grp + ':' + g, fold = C.fold.includes(key);
      const sc = ms.map(m => m.r.score).filter(plabFin).sort((a, b) => a - b), h = sc.length >> 1;
      const med = sc.length ? (sc.length % 2 ? sc[h] : (sc[h - 1] + sc[h]) / 2) : null;
      const own = ms.filter(m => m.r.stance === 'bottleneck_owner').length;
      const best = ms.slice().sort((a, b) => (b.r.score || 0) - (a.r.score || 0)).slice(0, 3).map(m => plabRowChip(m.s, m.r, true)).join('');
      const stats = `${ms.length}${ms.length < tot.get(g) ? ` of ${tot.get(g)}` : ''} compan${ms.length === 1 ? 'y' : 'ies'}${med != null ? ` · median score ${med.toFixed(1)}` : ''}${own ? ` · ${own} bottleneck owner${own === 1 ? '' : 's'}` : ''}`;
      return `<tr class="plab-grp${fold ? ' fold' : ''}"><th colspan="${NC}"><button type="button" class="plab-gt" data-plab-fold="${plabX(key)}" aria-expanded="${!fold}">${fold ? '▸' : '▾'} ${plabX(G.name(g))}</button><span class="muted">${stats}</span><span class="plab-gbest"><span class="lab">best</span>${best}</span></th></tr>` + (fold ? '' : ms.map(tr).join(''));
    }).join('');
  }
  const mcol = C.menu && PLAB_COV_COLS.find(c => c.k === C.menu);
  return `<section class="cv-card plab-cov"><div class="blg-head"><h3>Coverage <span class="muted">— every profiled company${G ? `, grouped by ${PLAB_GB.find(x => x[0] === C.grp)[1].toLowerCase()}` : ''}; click a column name to sort or filter</span></h3><span class="muted plab-asof">${D.n} companies · to ${plabDate(D.as_of)}</span></div>
    ${bar}<div class="blg-scroll"><table class="plab-mx plab-covt"><thead><tr>${th}</tr></thead><tbody>${body}</tbody></table></div>${mcol ? plabCovMenuHtml(mcol, C, FX, all) : ''}</section>`;
}
/* the column menu hangs under its header cell, inside the card but outside the table's scroll box (never clipped) */
function plabCovPlace(sec) {
  const C = PLAB.cov, m = sec && sec.querySelector('#plab-cm');
  if (!m || !C || !C.menu) return;
  const th = sec.querySelector(`th[data-col="${C.menu}"]`); if (!th) return;
  const b = sec.getBoundingClientRect(), h = th.getBoundingClientRect();
  m.style.left = Math.max(0, Math.min(h.left - b.left, b.width - m.offsetWidth - 2)) + 'px';
  m.style.top = (h.bottom - b.top + 2) + 'px';
}
function plabCovRepaint(focusSel) {                 // redraw the Coverage card only; keep scroll, the find text and focus
  const sec = document.querySelector('#cv-plab-more .plab-cov, .cv-mkt-body .plab-cov');   // Product tab or the All companies board
  if (!sec) { plabTry(plabPaint); return; }
  const ol = sec.querySelector('.plab-cm-opts.long'), top = ol ? ol.scrollTop : 0, fi = sec.querySelector('[data-plab-find]'), fv = fi ? fi.value : '';
  const tw = sec.querySelector('.blg-scroll'), left = tw ? tw.scrollLeft : 0;
  const tmp = document.createElement('div');
  tmp.innerHTML = plabTry(() => plabCoverageHtml(), '');
  const nu = tmp.firstElementChild; if (!nu) return;
  sec.replaceWith(nu);
  const tw2 = nu.querySelector('.blg-scroll'); if (tw2) tw2.scrollLeft = left;
  plabCovPlace(nu);
  const fi2 = nu.querySelector('[data-plab-find]'); if (fi2 && fv) { fi2.value = fv; plabCovFind(fi2); }
  const ol2 = nu.querySelector('.plab-cm-opts.long'); if (ol2) ol2.scrollTop = top;
  const f = focusSel && nu.querySelector(focusSel);
  if (f) { f.focus({ preventScroll: true }); if (f.type === 'search') { const n = f.value.length; try { f.setSelectionRange(n, n); } catch (e) { /* not a text box */ } } }
}
function plabCovFind(inp) {
  const q = inp.value.trim().toLowerCase(), box = inp.closest('.plab-cm-sec');
  if (box) box.querySelectorAll('.plab-cm-o').forEach(l => { l.hidden = !!q && !String(l.dataset.find || '').includes(q); });
}
function plabCovClick(e) {
  const t = e.target.closest ? e.target.closest('[data-plab-cmenu], [data-plab-cm], [data-plab-unf], [data-plab-gb], [data-plab-fold]') : null;
  if (!t || !t.closest('.plab-cov')) return;
  const C = plabCovState(), d = t.dataset;
  if (d.plabCmenu) { C.menu = C.menu === d.plabCmenu ? null : d.plabCmenu; plabCovRepaint(C.menu ? '#plab-cm .plab-cm-x' : null); return; }
  if (d.plabCm) {
    if (d.plabCm === 'close') { const k = C.menu; C.menu = null; plabCovRepaint(k ? `th[data-col="${k}"] .plab-thb` : null); return; }
    PLAB.sort = C.menu; PLAB.dir = d.plabCm === 'asc' ? 1 : -1; plabCovSave(); plabCovRepaint(`[data-plab-cm="${d.plabCm}"]`); return;
  }
  if (d.plabUnf) { const id = d.plabUnf; if (id === '*') { C.f = {}; C.q = ''; } else if (id === 'q') C.q = ''; else delete C.f[id]; plabCovSave(); plabCovRepaint(); return; }
  if (d.plabGb) { C.grp = d.plabGb; plabCovSave(); plabCovRepaint(); return; }
  if (d.plabFold) { const i = C.fold.indexOf(d.plabFold); if (i < 0) C.fold.push(d.plabFold); else C.fold.splice(i, 1); plabCovSave(); plabCovRepaint(`[data-plab-fold="${CSS.escape(d.plabFold)}"]`); }
}
function plabCovChange(e) {
  const t = e.target;
  if (!t || !t.dataset || !t.dataset.plabTick) return;
  const C = plabCovState(), id = t.dataset.plabTick, s = new Set(C.f[id] || []);
  if (t.checked) s.add(t.value); else s.delete(t.value);
  if (s.size) C.f[id] = [...s]; else delete C.f[id];
  plabCovSave();
  plabCovRepaint(`[data-plab-tick="${id}"][value="${CSS.escape(t.value)}"]`);
}
function plabCovInput(e) {
  const t = e.target;
  if (!t || !t.dataset) return;
  if ('plabFind' in t.dataset) { plabCovFind(t); return; }
  if ('plabQ' in t.dataset) {
    clearTimeout(PLAB.covQT);
    const v = t.value;
    PLAB.covQT = setTimeout(() => { const C = plabCovState(); C.q = v.trim(); plabCovSave(); plabCovRepaint('[data-plab-q]'); }, 250);
  }
}
if (typeof document !== 'undefined') {
  document.addEventListener('keydown', e => {      // Esc closes an open column menu before the company page's own Esc (Back)
    const C = PLAB.cov;
    if (e.key !== 'Escape' || !C || !C.menu || !document.getElementById('plab-cm')) return;
    e.stopPropagation(); e.preventDefault();
    const k = C.menu; C.menu = null; plabCovRepaint(`th[data-col="${k}"] .plab-thb`);
  }, true);
  document.addEventListener('click', e => {         // a click outside the open menu closes it
    const C = PLAB.cov, m = document.getElementById('plab-cm');
    if (!C || !C.menu || !m || m.contains(e.target) || (e.target.closest && e.target.closest('[data-plab-cmenu]'))) return;
    C.menu = null; plabCovRepaint();
  }, true);
}

/* a company without a researched profile: the business profile's chips + a pointer to the landscape */
function plabLiteHtml(S) {
  const p = typeof cmpProf === 'function' ? plabTry(() => cmpProf(S.symbol), null) : null, D = PLAB.idx;
  const chips = (arr, cls) => plabArr(arr).map(x => `<span class="chip ${cls}">${plabX(Array.isArray(x) ? x[0] : x)}</span>`).join(' ');
  const comp = p ? plabArr(p.comp).map(c => plabCo(c[1], c[0])).join(' ') : '';
  const site = p && plabArr(p.src)[0];
  const body = p ? `<p class="plab-call"><b>${plabX(p.one || '')}</b>${p.us ? ` <span class="muted">≈ ${plabX(p.us)}</span>` : ''}</p>${p.more ? `<p>${plabX(p.more)}</p>` : ''}
      <div class="plab-lite"><div><div class="lab">Products</div>${chips(p.prod, 'chip-blue') || '—'}</div><div><div class="lab">Customers</div>${chips(p.cust, 'chip-grey') || '—'}</div>
      <div><div class="lab">Moat</div>${p.moat ? plabMoatChip(p.moat.w) + ' ' + chips(p.moat.src, 'chip-grey') + (p.moat.why ? `<p class="muted">${plabX(p.moat.why)}</p>` : '') : '—'}</div>
      <div><div class="lab">Competitors</div>${comp || '—'}</div><div><div class="lab">Working on</div>${chips(p.rd, 'chip-amber') || '—'}</div>
      <div><div class="lab">Drivers · risks</div>${chips(p.up, 'chip-green')} ${chips(p.dn, 'chip-red')}</div></div>
      ${site ? `<p class="plab-links">${plabA(site, 'company site ↗', 'plab-ext')}</p>` : ''}` : '<p class="cv-note">No business profile for this listing either.</p>';
  return `<section class="cv-card cv-verdict plab-verdict lite"><div class="blg-pills plab-pills"><span class="lab">Profile</span>${plabChip('not yet researched', 'chip-grey', 'deep product profiles are written theme by theme; this company is not covered yet')}${D ? `<span class="muted">${D.n} companies have one — see <a href="#" data-cvboard="coverage">Coverage</a> and <a href="#" data-cvboard="landscape">Landscape</a></span>` : ''}</div>${body}</section>`;
}

/* ═══════════════════ paint · render · redraw · bind ═══════════════════ */
function plabPaint() {
  const box = document.getElementById('cv-plab'), S = PLAB.S;
  if (!box || !S) return;
  const key = plabKeyFor(S), P = key ? PLAB.co[key] : null, has = !!P;
  PLAB.sym = key;
  const nchip = document.getElementById('cv-n-product');
  if (nchip) { const r = key && plabRow(key); nchip.textContent = r && plabFin(r.ms) ? r.ms + '/10' : ''; }
  const pg = PLAB_PAGES.some(p => p[0] === PLAB.pg) ? PLAB.pg : 'co';
  PLAB.pg = pg;
  const F = PLAB.fin[S.symbol] || null;
  const parts = [plabHeadHtml(S, P, key), plabTry(() => plabPagesNav(S, pg, has), '')];
  const story = pg === 'co' && has && typeof plabsWant === 'function' && plabsWant(key);   // plab_story.js: picture-first view
  if (pg === 'co' && !story) parts.push(has ? plabTry(() => plabVerdictHtml(S, P), '') : plabTry(() => plabLiteHtml(S), ''));
  if (pg === 'co' && has && !story) parts.push(plabTry(() => plabTilesHtml(S, P, F), ''));
  box.innerHTML = parts.join('');
  let after;
  if (pg === 'land') after = [plabTry(() => plabLandHtml(S), '')];
  else if (pg === 'race') after = [plabTry(() => plabRaceMatrixHtml(S), '')];
  else if (pg === 'all') after = [plabTry(() => plabCoverageHtml(), '')];
  else if ((pg === 'prod' || pg === 'buy') && typeof plabpPageHtml === 'function') after = [plabTry(() => plabpPageHtml(S, P, pg), '')];
  else if (pg === 'build' && typeof plabbPageHtml === 'function') after = [plabTry(() => plabbPageHtml(S, P), '')];   // plab_build.js
  else if (story) after = [plabTry(() => plabsHtml(S, P), '')];
  else if (has) after = [
    plabTry(() => (typeof plabpCoHtml === 'function' ? plabpCoHtml(S, P) : plabProductsHtml(P)), ''), plabTry(() => plabChainHtml(S, P), ''), plabTry(() => plabMoatHtml(P), ''),
    plabTry(() => plabRoadmapHtml(P), ''), plabTry(() => plabRaceHtml(S, P), ''), plabTry(() => plabMgmtHtml(P), ''),
    plabTry(() => plabProfitHtml(S, P, F), ''), plabTry(() => plabLeadersHtml(P), ''), plabTry(() => plabRisksHtml(P), ''),
    plabTry(() => plabSourcesHtml(P), ''), plabHowHtml()];
  else after = [plabHowHtml()];
  let wrap = document.getElementById('cv-plab-more');
  if (!wrap) { wrap = document.createElement('div'); wrap.id = 'cv-plab-more'; box.after(wrap); }
  wrap.innerHTML = after.join('');
  plabBind(box); plabBind(wrap);
  if (pg === 'all') plabCovPlace(wrap.querySelector('.plab-cov')); else if (PLAB.cov) PLAB.cov.menu = null;
  if ((pg === 'co' && has) || pg === 'prod') requestAnimationFrame(() => plabRedraw());
}
function plabRedraw() {
  if (!PLAB.S || !document.getElementById('cv-plab-more')) return;
  plabTry(plabDrawChain); plabTry(plabDrawRoadmap); plabTry(plabDrawMargins);
  if (typeof plabpRedraw === 'function') plabTry(plabpRedraw);
}
function plabBind(root) {
  if (!root || root.dataset.plabBound) return;
  root.dataset.plabBound = '1';
  root.addEventListener('click', plabCovClick); root.addEventListener('change', plabCovChange); root.addEventListener('input', plabCovInput);
  root.addEventListener('click', e => {
    const t = e.target.closest ? e.target.closest('[data-plab-pg], [data-plab-sort], [data-plab-theme] header') : null;
    if (!t) return;
    if (t.dataset.plabPg) { e.preventDefault(); plabGoPage(t.dataset.plabPg); return; }
    if (t.dataset.plabSort) { const k = t.dataset.plabSort; if (PLAB.sort === k) PLAB.dir = -PLAB.dir; else { PLAB.sort = k; PLAB.dir = k === 'name' || k === 'pos' ? 1 : -1; } plabTry(plabPaint); return; }
    const th = t.closest('[data-plab-theme]'); if (th) { PLAB.theme = PLAB.theme === th.dataset.plabTheme ? null : th.dataset.plabTheme; th.classList.toggle('sel'); }
  });
}
function plabRender(S, peers) {
  const box = document.getElementById('cv-plab');
  if (!box || !S) return;
  if (!PLAB.S || PLAB.S.symbol !== S.symbol) { PLAB.pg = 'co'; PLAB.theme = null; }
  PLAB.S = S;
  if (peers) PLAB.peers = peers;
  const tok = ++PLAB.tok;
  const paint = () => { if (tok === PLAB.tok) plabTry(plabPaint); };
  if (PLAB.idx === undefined) box.innerHTML = '<h3>Product</h3><div class="cv-skel">Loading the product profiles…</div>';
  plabLoadIdx().then(() => {
    if (tok !== PLAB.tok) return;
    const key = plabKeyFor(S);
    const ps = [key ? plabLoadCo(key) : Promise.resolve(null), plabLoadFin(S.symbol), typeof plabpPrep === 'function' ? plabpPrep(key) : null];
    if (key && PLAB.co[key] !== undefined && PLAB.fin[S.symbol] !== undefined && (typeof plabpReady !== 'function' || plabpReady(key))) { paint(); return; }
    if (key && PLAB.co[key] === undefined) box.innerHTML = '<h3>Product</h3><div class="cv-skel">Loading the product profile…</div>';
    Promise.all(ps).then(paint);
  });
}
if (typeof window !== 'undefined') window.addEventListener('resize', () => { if (PLAB.S && (PLAB.pg === 'co' || PLAB.pg === 'prod')) plabTry(plabRedraw); });
