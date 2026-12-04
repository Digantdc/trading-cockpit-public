/* company_compute.js — Competitor Analysis ▸ AI COMPUTE sub-tab (2026-11-24, brief state/briefs/compute-econ.md).
   Neocloud economics: what today's share price asks each MW of critical IT to earn, set beside what the fleet delivers,
   for the four listed neoclouds (CoreWeave, Nebius, IREN, SpaceX/xAI compute), with the hyperscaler and Nvidia views.
   Data: web/data/compute.json, built by pipeline/build_compute_econ.py from the curated ledger state/compute/ledger.json
   (company filings first, every figure tagged R reported · G guided · P press · E estimate) + today's TradingView rows.
   Hooks in company.js: CV_SECS 'compute' · pane #cv-aic · aicRender(S) in cvSecEarly (every company open: it hides the
   sub-tab button for companies the page does not cover, and paints only when the tab is showing) · aicRedraw() in
   cvShowPane. Nothing is fetched until the AI compute tab is showing. No fair values, targets or upside: the implied
   price is a reverse read (what the price needs), never a valuation.
   Downloads row (2026-11-24, brief state/briefs/compute-downloads-seo.md): every covered view carries the report PDF, the
   Excel model and a link to the crawlable write-up, from compute.json's `downloads` block (a missing file has no entry).
   Revamp (2026-11-28, brief state/briefs/cv-revamp.md, lane compute): verdict first, less reading, less scrolling.
     · header line: "AI compute", the as-of dates and the downloads as small buttons;
     · a verdict card: the company's role in the chain + its one key number (neocloud: implied ÷ delivered − 1;
       hyperscaler: 2026 capex and backlog cover; Nvidia: systems per GW) and the headline as one line;
     · a row of ≤ 8 KPI cards (the ledger tiles, the hyperscaler's own cloud numbers, Nvidia's price + the old bullets);
     · then this company only: its position highlighted on the price line and the value chain, the quarter, the case,
       the compute peer matrix, sources.
   Long text is one line with an ellipsis (hover shows it, a click or Enter opens it in place); method and notes are
   folded.
   2026-11-28 PM (addendum "one All companies tab", lane boards-compute): the three industry-wide sub-pages, the same
   for every company, left this tab for ONE board on All companies — window.CV_BOARDS {id 'compute', label 'AI compute
   economics', order 60}: its own small chip line Unit economics (price ladder beside 1 MW at four prices, then the
   Build 1 GW calculator from compute_lab.js) · GPU prices (one table with inline range bars) · Who pays (hyperscaler
   capex + backlog in one table, renting vs reselling). The open company's own deals (ladder) and capex row (Who pays)
   stay tinted there. This tab lost its chip line; "Build 1 GW yourself →" and "AI compute economics →" are
   data-cvboard="compute" links (company.js opens the board; AIC.bwant asks it for Unit economics + the calculator).
   The board's page is remembered (memory + localStorage aic.board.v1); a company link on the board opens that company
   on its AI compute tab when covered, else on Overview. */
'use strict';

/* 2026-11-30 tenant contracts (a company with a ledger `contracts` block: SpaceX): signed rent at each contract's latest
   dated fee against the AI run-rate behind the delivered figure (first filings above, today below), the fee's dated and
   linked steps, each lock-in's first possible exit, the part of the contract that is locked in, and the read re-run on
   every way to count delivered (build_compute_econ contracts_calc). The gaps use the implied price on screen, so they
   follow the assumption chips. */
/* 2026-11-29 (owner: "toggle to change GPU depreciation from 6 to lesser year" + "check which other metrics need toggle
   option"): an assumptions strip — GPU life 1–6 yrs · return wanted 8/10/12% · build cost per MW (the calculator's presets) —
   on Unit economics (with the cost floor drawn as a bar of its five parts) and on each neocloud's page. aicDx re-runs the
   pipeline's maths in the browser; the base case is compute.json untouched. The floor row's hover on the ladder and the
   price line is its build-up (power + operations + GPU wear + building wear + return). */
const AIC = { P: null, D: undefined, S: null, tok: 0, mx: {}, mxB: {}, open: new Set(), bel: null, bS: null, bsub: null, bwant: null, btok: 0, as: null, dx: null, _labT: 0 };
const AIC_COVERED = ['CRWV', 'NBIS', 'IREN', 'SPCX', 'MSFT', 'AMZN', 'GOOGL', 'ORCL', 'META', 'NVDA'];   // = ledger.covered (tests guard it)
const AIC_ALIAS = { GOOG: 'GOOGL' };
const AIC_NEOS = ['CRWV', 'NBIS', 'IREN', 'SPCX'];
const AIC_HYPERS = ['MSFT', 'AMZN', 'GOOGL', 'ORCL', 'META'];
const AIC_FAIR_HI = 0.35;                         // = build_compute_econ.FAIR_HI
const AIC_READ = {
  Undemanding: ['chip-green', 'The price asks for no more revenue per MW than the fleet already delivers: implied on today’s capacity ÷ delivered − 1 is at or below 0'],
  Fair: ['chip-grey', 'The price asks for up to 35% more revenue per MW than the fleet delivers today'],
  Demanding: ['chip-red', 'The price asks for more than 35% above the revenue per MW the fleet delivers today'],
};
const AIC_TAGS = [['R', 'reported in a filing or on the call'], ['G', 'company guidance'], ['P', 'press report'], ['E', 'estimate from the research model']];
const AIC_MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const AIC_LS = 'aic.mx.v1';
const AIC_LS_B = 'aic.board.v1';                   // the AI compute economics board's open page (a per-viewer convenience)
const AIC_BSUBS = [['unit', 'Unit economics'], ['gpu', 'GPU prices'], ['pay', 'Who pays']];   // the board's chip line
const AIC_BOARD_TIP = 'Unit economics, GPU prices and who pays: the same for every company, on All companies ▸ AI compute economics';
const AIC_BSUB_TIP = {
  unit: 'What 1 MW rents for, what a new build earns at those prices, and the Build 1 GW calculator',
  gpu: 'What each GPU costs to buy and to rent, in one table',
  pay: 'Hyperscaler capex and backlog, and what renting from a neocloud leaves them',
};
const AIC_SHORT = { CRWV: 'CoreWeave', NBIS: 'Nebius', IREN: 'IREN', SPCX: 'SpaceX', MSFT: 'Microsoft', AMZN: 'Amazon', GOOGL: 'Google', ORCL: 'Oracle', META: 'Meta', NVDA: 'Nvidia' };
const AIC_CAPEX_CO = { MSFT: 'Microsoft', AMZN: 'Amazon', GOOGL: 'Alphabet', ORCL: 'Oracle', META: 'Meta' };   // company names in compute.json hyper_capex

/* ---------- helpers ---------- */
const aicX = s => (s == null ? '' : String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])));
const aicFin = v => typeof v === 'number' && isFinite(v);
const aicArr = x => (Array.isArray(x) ? x : []);
const aicObj = x => (x && typeof x === 'object' && !Array.isArray(x) ? x : {});
const aicSym = s => (typeof dispSym === 'function' ? dispSym(s) : s);
function aicTry(fn, dflt) { try { const v = fn(); return v === undefined ? dflt : v; } catch (e) { console.error('AI compute tab', e); return dflt; } }
function aicLsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
function aicLsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* storage blocked: lasts for this visit */ } }
function aicSgn(v, d) { const a = Math.abs(v).toFixed(d); return (+a === 0 ? '' : v > 0 ? '+' : '−') + a; }
function aicPct(v, d = 1, signed = true) { return aicFin(v) ? (signed ? aicSgn(v, d) : (v < 0 ? '−' : '') + Math.abs(v).toFixed(d)) + '%' : '—'; }
function aicB(v, signed) {                         // $ billions in, printed $T / $B / $M
  if (!aicFin(v)) return '—';
  const s = v < 0 ? '−' : signed && v > 0 ? '+' : '', a = Math.abs(v);
  if (a === 0) return '$0';
  if (a >= 1000) return `${s}$${(a / 1000).toFixed(2).replace(/\.?0+$/, '')}T`;
  if (Number.isInteger(a)) return `${s}$${a}B`;
  if (a >= 10) return `${s}$${a.toFixed(1)}B`;
  if (a >= 1) return `${s}$${a.toFixed(2).replace(/0$/, '')}B`;
  return `${s}$${Math.round(a * 1000)}M`;
}
const aicMw = (v, d = 1) => (aicFin(v) ? `${v < 0 ? '−' : ''}$${Number.isInteger(v) ? Math.abs(v) : Math.abs(v).toFixed(d)}M` : '—');   // whole numbers print bare: $40M
const aicTimes = v => (aicFin(v) ? `${v < 1 ? v.toFixed(2) : v.toFixed(1)}×` : '—');
const aicPx = v => (aicFin(v) ? `$${v.toFixed(2)}` : '—');
const aicNum = (v, d = 1) => (aicFin(v) ? (v < 0 ? '−' : '') + Math.abs(v).toFixed(d) : '—');
function aicRange(lo, hi, f) {                    // "$20–25M": one currency sign, one unit
  if (!(aicFin(hi) && aicFin(lo) && Math.abs(hi - lo) > 1e-9)) return f(lo);
  let a = f(lo);
  const b = f(hi).replace(/^\$/, ''), u = /[A-Za-z%×]+$/.exec(a);
  if (u && b.endsWith(u[0])) a = a.slice(0, -u[0].length);
  return `${a}–${b}`;
}
function aicDate(s) {
  const m = /^(\d{4})-(\d\d)-(\d\d)/.exec(String(s || ''));
  return m ? `${+m[3]} ${AIC_MON[+m[2] - 1]} ${m[1]}` : aicX(s || '');
}
const aicSafeUrl = u => (/^https?:\/\//i.test(String(u || '')) ? String(u) : '');
function aicKey(sym) {                             // the page this symbol opens: itself, its alias, or null (not covered)
  const D = AIC.D, cov = D && aicArr(D.covered).length ? D.covered : AIC_COVERED;
  const al = Object.assign({}, AIC_ALIAS, aicObj(D && D.alias)), s = String(sym || '');
  if (cov.includes(s)) return s;
  return al[s] && cov.includes(al[s]) ? al[s] : null;
}
function aicChip(read, extra) {
  const r = AIC_READ[read];
  if (!r) return '<span class="chip chip-grey aic-read">No read</span>';
  return `<span class="chip ${r[0]} aic-read" data-tip="${aicX(r[1])}">${aicX(read)}${extra ? ` <span class="aic-gap">${extra}</span>` : ''}</span>`;
}
function aicTag(t) {
  const d = AIC_TAGS.find(x => x[0] === t);
  return t ? `<span class="aic-tag" data-tip="${aicX(d ? d[1] : 'tag')}">${aicX(t)}</span>` : '';
}
function aicFold(key, label, inner, cls) {         // a "+" fold whose open state survives repaints
  return `<details class="cv-more aic-fold${cls ? ' ' + cls : ''}" data-aic-fold="${aicX(key)}"${AIC.open.has(key) ? ' open' : ''}><summary>${label}</summary><div class="aic-fold-b">${inner}</div></details>`;
}
const aicHead = (title, sub) => `<h4 class="aic-h4">${title}${sub ? ` <span class="muted">— ${sub}</span>` : ''}</h4>`;
const aicCoLink = (sym, inner) => `<a class="aic-co" data-cvgo="${aicX(sym)}" data-tip="Open ${aicX(aicSym(sym))} on AI compute">${inner}</a>`;
function aicFlow(items, label) {                   // the shared kit's worked-number strip; plain text when the kit is absent
  if (typeof IG === 'object' && IG && typeof IG.flow === 'function') return IG.flow(items, { label });
  return `<p class="aic-sum">${items.map(it => (typeof it === 'string' ? ` ${aicX(it)} ` : `${it.k ? it.k + ' ' : ''}<b>${it.v}</b>`)).join('')}</p>`;
}
function aicOneLine(text, cls, tag) {             // one line with an ellipsis: hover shows it all, a click (or Enter) opens it in place
  const t = String(text == null ? '' : text).trim(), el = tag || 'p';
  if (!t) return '';
  const long = t.length > 60 ? ` tabindex="0" data-tip="${aicX(t)}"` : '';
  return `<${el} class="aic-1l${cls ? ' ' + cls : ''}"${long}>${aicX(t)}</${el}>`;
}
const aicTwo = (a, b) => (a && b ? `<div class="aic-two">${a}${b}</div>` : a || b || '');   // side by side when both exist

/* ---------- data ---------- */
function aicLoad() {
  if (AIC.P) return AIC.P;
  const base = typeof DATA_DIR === 'string' ? DATA_DIR : 'data/';
  AIC.P = fetch(base + 'compute.json', { cache: 'no-store' }).then(r => (r.ok ? r.json() : null)).catch(() => null)
    .then(d => { AIC.D = d && typeof d === 'object' && d.companies ? d : null; return AIC.D; });
  return AIC.P;
}
function aicRows(D) {                              // neocloud rows in the research ledger's order
  const C = aicObj(D && D.companies), order = aicArr(D && D.rank).length ? D.rank : AIC_NEOS;
  return order.filter(s => C[s]).map((s, i) => ({ s, rank: i + 1, co: C[s], c: aicObj(C[s].calc), L: aicObj(C[s].live) }));
}
function aicHypRows(D) {
  const H = aicObj(D && D.hyper);
  return AIC_HYPERS.filter(s => H[s]).map(s => ({ s, h: H[s], L: aicObj(H[s].live) }));
}
/* this company's own rows on the price ladder (its deals and prices, by name) and in the value chain (where it earns,
   or for a tenant what it pays) */
function aicLadMe(key, label) {
  const n = AIC_SHORT[key];
  if (!n || key === 'NVDA') return false;
  const re = new RegExp('\\b' + n + '\\b', n === n.toUpperCase() ? '' : 'i');
  return re.test(label) || (AIC_HYPERS.includes(key) && key !== 'META' && /^Hyperscaler/i.test(label));
}
function aicChainMe(key, label) {
  if (key === 'NVDA') return /Nvidia/i.test(label);
  if (key === 'SPCX') return /SpaceX/i.test(label);
  if (AIC_NEOS.includes(key) || key === 'META') return /^Neocloud/i.test(label);
  if (AIC_HYPERS.includes(key)) return /^Hyperscaler/i.test(label);
  return false;
}

/* ---------- assumptions: GPU life · return wanted · build cost per MW (2026-11-29) ---------- */
/* The research model's three swing inputs as one-click chips. AIC.as null = the base case: compute.json as built.
   Otherwise aicDx re-runs in the browser the maths the pipeline ran: the cost floor (model.py floor_price), every
   implied price and read (build_compute_econ.implied_price, read_of), the 1 MW table (model.py unit_pl), the value
   chain's Nvidia slice (systems ÷ GPU life) and the SpaceX floor row. Kept for the visit only, so every visit opens on
   the base case. GPU life and build cost also move the Build 1 GW calculator (and it moves them back); electricity stays
   the calculator's own: power is about 5% of the floor, and the calculator prices it from its own blocks.
   Not toggled, on purpose: tax (statutory 21%), debt share and loan rate (they move the 1 MW table's interest line
   only, and the calculator already has both), electricity (above). */
const AIC_PUE = 1.25, AIC_MWH = 70;                 // = model.py PUE and the $70/MWh in its opex note (power sits inside opex)
const AIC_AS_LIFE = [1, 2, 3, 4, 5, 6];             // = the calculator's GPU life choices
const AIC_AS_WACC = [[8, 'Cheaper money: roughly what a hyperscaler-backed borrower could raise capital at'],
  [10, 'The research model’s base case'], [12, 'Dearer money: a young, heavily indebted neocloud']];
function aicAsBase(D) {                             // the research base case, from compute.json's model block
  const m = aicObj(D && D.model), A = aicObj(m.A), g = aicObj(aicObj(m.capex).GB300);
  return { life: aicFin(A.life_hw) ? A.life_hw : 6, wacc: aicFin(A.wacc) ? Math.round(A.wacc * 1000) / 10 : 10,
    cx: [g.hw, g.shell, g.other].every(aicFin) ? g.hw + g.shell + g.other : 46 };
}
const aicAsPct = w => String(Math.round(w * 10) / 10);
const aicAsMw = v => `$${Math.round(v * 10) / 10}M`;
const aicAsYr = n => `${n} yr${n === 1 ? '' : 's'}`;
const aicAsKey = () => (AIC.as ? `${AIC.as.life}|${AIC.as.wacc}|${AIC.as.cx}` : 'base');   // stamped on each paint: a view painted at other assumptions repaints
function aicAsDesc(s) { return `GPU life ${aicAsYr(s.life)} · ${aicAsPct(s.wacc)}% return · ${aicAsMw(s.cx)} per MW to build`; }
function aicEcon(D, s) {                            // the cost floor and its parts at assumptions s, $M per MW of critical IT a year
  const m = aicObj(D && D.model), A = aicObj(m.A), g = aicObj(aicObj(m.capex).GB300), b = aicAsBase(D);
  s = s || AIC.as || b;
  const C = s.cx, hw = (aicFin(g.hw) ? g.hw : 32) * (b.cx ? C / b.cx : 1), sh = C - hw;    // one factor on every part: the mix stays
  const lifeSh = aicFin(A.life_shell) ? A.life_shell : 20, tax = aicFin(A.tax) ? A.tax : 0.21, w = s.wacc / 100;
  const opex = aicFin(A.opex) ? A.opex : 2.5, pw = AIC_PUE * 8760 * AIC_MWH / 1e6, ops = opex - pw;
  const dHw = hw / s.life, dSh = sh / lifeSh, retAt = w * C, ret = retAt / (1 - tax);
  return { life: s.life, wacc: s.wacc, w, tax, lifeSh, C, hw, sh, opex, pw, ops, dHw, dSh, dep: dHw + dSh, retAt, ret, floor: opex + dHw + dSh + ret };
}
function aicAsParts(E) {                            // [class, name, $M, how]: the floor's five parts
  const p = aicAsPct(E.wacc);
  return [['pw', 'Power', E.pw, `${AIC_PUE} MW from the grid × 8,760 h × $${AIC_MWH}/MWh`],
    ['ops', 'Operations', E.ops, 'network, staff, overhead'],
    ['gpu', 'GPU wear', E.dHw, `${aicAsMw(E.hw)} of systems ÷ ${aicAsYr(E.life)}`],
    ['bld', 'Building wear', E.dSh, `${aicAsMw(E.sh)} of shell and other ÷ ${aicAsYr(E.lifeSh)}`],
    ['ret', `${p}% return`, E.ret, `${p}% × ${aicAsMw(E.C)} = $${E.retAt.toFixed(2)}M after tax, ÷ (1 − ${Math.round(E.tax * 100)}% tax)`]];
}
function aicFloorTip(E) {                           // the floor row's hover: one part a line (data-tip-pre keeps the lines)
  return [`Cost floor: what a new GB300 build needs per MW of critical IT a year to earn ${aicAsPct(E.wacc)}% after tax (our model)`]
    .concat(aicAsParts(E).map(([, k, v, t]) => `${k} $${v.toFixed(2)}M — ${t}`), [`= $${E.floor.toFixed(2)}M a year`]).join('\n');
}
function aicImplied(ev, inp, A, dep, fleet) {       // $M per MW-yr today's price needs (build_compute_econ.implied_price, ported exactly)
  if (!aicFin(ev) || !inp || !aicFin(inp.mw_now)) return null;
  const tax = A.tax, w = A.wacc, a = (1 - tax) / w, b = (1 - tax) * (A.opex + dep) / w;
  const evm = (ev + (inp.ev_add_leases || 0) - (inp.subtract || 0)) * 1000, now = inp.mw_now, pipe = fleet ? 0 : (inp.mw_pipe || 0), k = inp.k || 0;
  const den = a * (now + pipe / (1 + w));
  if (!den) return null;
  const p = (evm + now * b + pipe * (b + k) / (1 + w)) / den;
  return isFinite(p) ? p : null;
}
const aicReadOf = g => (!aicFin(g) ? null : g <= 0 ? 'Undemanding' : g <= AIC_FAIR_HI ? 'Fair' : 'Demanding');   // = build_compute_econ.read_of
function aicUnitRow(u, E, ltv, rate) {              // one rent's P&L per MW at assumptions E (model.py unit_pl): the rent and $/GPU-hour stay
  const p = u.price, ebitda = p - E.opex, ebit = ebitda - E.dep, interest = ltv * E.C * rate, pretax = ebit - interest;
  return Object.assign({}, u, { capex: E.C, opex: E.opex, ebitda, dep: E.dep, ebit, interest, pretax,
    payback: ebitda > 0 ? E.C / ebitda : null, cover5: 5 * ebitda / E.C, margin: Math.round(pretax / p * 100) });
}
function aicDx(D) {                                 // compute.json at the chosen assumptions (cached per choice); the base case is D itself
  if (!D || !AIC.as) return D;
  if (AIC.dx && AIC.dx.src === D && AIC.dx.as === AIC.as) return AIC.dx.D;
  const m = aicObj(D.model), A0 = aicObj(m.A), g = aicObj(aicObj(m.capex).GB300), E = aicEcon(D, AIC.as);
  const f = aicFin(g.hw) && g.hw ? E.hw / g.hw : 1, A = Object.assign({}, A0, { life_hw: E.life, wacc: E.w });
  const model = Object.assign({}, m, { A, floor: E.floor, dep: E.dep, a: (1 - E.tax) / E.w, b: (1 - E.tax) * (E.opex + E.dep) / E.w,
    capex: Object.assign({}, aicObj(m.capex), { GB300: { hw: E.hw, shell: (g.shell || 0) * f, other: (g.other || 0) * f } }) });
  const companies = {};
  Object.entries(aicObj(D.companies)).forEach(([s, co]) => {
    const c = aicObj(co && co.calc), inp = aicObj(m.implied_inputs)[s];
    if (!inp || !aicFin(c.ev)) { companies[s] = co; return; }
    const fl = aicImplied(c.ev, inp, A, E.dep, true), pl = aicImplied(c.ev, inp, A, E.dep, false), dl = co.delivered_per_mw;
    const gap = aicFin(fl) && aicFin(dl) && dl > 0 ? fl / dl - 1 : null;
    companies[s] = Object.assign({}, co, { calc: Object.assign({}, c, { implied_fleet: fl, implied_plan: pl, gap, read: aicReadOf(gap) }) });
  });
  const isF = x => !!x && /^Cost floor/i.test(String(x.label || ''));
  const u0 = aicArr(D.unit).find(u => u && aicFin(u.interest) && aicFin(u.capex) && u.capex > 0);
  const ltv = aicFin(A0.ltv) ? A0.ltv : 0.7, rate = u0 && ltv ? u0.interest / (ltv * u0.capex) : 0.079;   // the table's own loan rate (7.9%)
  const lifeRe = /spread over (\d+(?:\.\d+)?) yrs?/i, wRe = /\(\$\d+(?:\.\d+)?\/W\)/;
  const out = Object.assign({}, D, { model, companies,
    ladder: aicArr(D.ladder).map(x => (isF(x) ? Object.assign({}, x, { lo: E.floor, hi: E.floor }) : x)),
    unit: aicArr(D.unit).map(u => (u && aicFin(u.price) ? aicUnitRow(u, E, ltv, rate) : u)),
    chain: aicArr(D.chain).map(x => {               // Nvidia's slice = its systems ÷ GPU life
      const r = x && lifeRe.exec(String(x.label || ''));
      if (!r || !aicFin(x.lo) || !(+r[1] > 0)) return x;
      const k = +r[1] / E.life;
      return Object.assign({}, x, { label: x.label.replace(lifeRe, `spread over ${aicAsYr(E.life)}`), lo: x.lo * k, hi: aicFin(x.hi) ? x.hi * k : x.hi,
        note: typeof x.note === 'string' ? x.note.replace(/\/\s*\d+(?:\.\d+)?\s*$/, `/ ${E.life}`) : x.note });
    }),
    musk: aicArr(D.musk).map(x => (isF(x) && aicFin(x.arr) && aicFin(m.floor) && m.floor > 0 && wRe.test(x.label)
      ? Object.assign({}, x, { label: x.label.replace(wRe, `($${Math.round(E.floor)}/W)`), arr: x.arr / m.floor * E.floor }) : x)) });
  AIC.dx = { src: D, as: AIC.as, D: out };
  return out;
}
function aicAsCx(D) {                               // build-cost presets per MW of IT = the calculator's Capex per GW presets ($B per GW = $M per MW)
  const m = aicObj(D && D.model), g = aicObj(aicObj(m.capex).GB300), vr = aicObj(aicObj(m.capex).VR);
  const v = [vr.hw, vr.shell, vr.other].every(aicFin) ? vr.hw + vr.shell + vr.other : 50;
  return [[38, 'xAI Colossus 2: a modelled $37.8M per MW of IT, a mix of Hopper, GB200 and GB300 (2026)'],
    [aicAsBase(D).cx, `Our GB300 build, the base case: ${aicAsMw(g.hw || 32)} of systems + ${aicAsMw(g.shell || 12)} of building + ${aicAsMw(g.other || 2)} other`],
    [v, 'Our Vera Rubin build per MW of IT: systems plus building, power and land'],
    [60, 'Nvidia top end: the top of its own “$50–60B per gigawatt” all-in figure (2025), the model’s high case']];
}
function aicAsmHtml(D, bar) {                       // the strip of chips (bar: the floor's build-up under it, on Unit economics)
  const D0 = AIC.D || D, b = aicAsBase(D0), s = AIC.as || b, on = !!AIC.as;
  const chip = (k, v, lab, tip, cur) => {
    const sel = Math.abs(cur - v) < 0.05;
    return `<button type="button" class="cv-chip cv-chip-sm aic-asc${sel ? ' on' : ''}" aria-pressed="${sel}" aria-label="${aicX(k === 'life' ? `GPU life ${aicAsYr(v)}` : k === 'wacc' ? `Return wanted ${v}%` : `Build cost ${aicAsMw(v)} per MW`)}" data-aic-as="${k}:${v}" data-tip="${aicX(tip)}">${lab}</button>`;
  };
  const grp = (lab, tip, inner) => `<span class="aic-asg"><span class="aic-ask" data-tip="${aicX(tip)}">${lab}</span>${inner}</span>`;
  const lifeOf = v => (typeof LAB_LIFE === 'object' && LAB_LIFE && LAB_LIFE[v]) || '';
  const lifeTip = typeof LAB_LIFE_TIP === 'string' ? LAB_LIFE_TIP : 'How many years the GPUs earn before they are bought again; GPU depreciation = hardware ÷ years.';
  const cxs = aicAsCx(D0), off = !cxs.some(([v]) => Math.abs(v - s.cx) < 0.05);
  return `<div class="aic-asm${on ? ' chg' : ''}" role="group" aria-label="Model assumptions"><span class="aic-asl">Assumptions</span>`
    + grp('GPU life, yrs', lifeTip, AIC_AS_LIFE.map(v => chip('life', v, String(v), `${aicAsYr(v)}${v === b.life ? ' (base case)' : ''}${lifeOf(v) ? ': ' + lifeOf(v) : ''}`, s.life)).join(''))
    + grp('Return wanted', 'The yearly after-tax return a new build has to earn (the model’s cost of capital): it sets the cost floor and every implied price',
      AIC_AS_WACC.map(([v, t]) => chip('wacc', v, `${v}%`, t, s.wacc)).join(''))
    + grp('Build cost per MW', 'What a new GB300 build costs per MW of critical IT: it moves the cost floor, the 1 MW table and the depreciation inside every implied price (each company’s own pipeline cost stays as the research has it)',
      cxs.map(([v, t]) => chip('cx', v, aicAsMw(v), t, s.cx)).join('') + (off ? `<span class="aic-asv" data-tip="Set in the Build 1 GW calculator">${aicAsMw(s.cx)}</span>` : ''))
    + (on ? `<button type="button" class="aic-asx" data-aic-as="reset" data-tip="${aicX('Back to the research base case: ' + aicAsDesc(b))}">↺ Base case</button>`
      : '<span class="aic-asb muted">base case</span>')
    + '</div>' + (bar ? aicFloorBarHtml(D0, b) : '');
}
function aicFloorBarHtml(D0, b) {                   // the cost floor as one bar of its five parts; a dashed tick at the base case once changed
  const E = aicEcon(D0), E0 = aicEcon(D0, b), top = Math.max(E.floor, E0.floor) || 1, P = v => (Math.max(0, v) / top * 100).toFixed(2);
  const parts = aicAsParts(E), chg = !!AIC.as;
  return `<div class="aic-fb"><div class="aic-fbh"><b>Cost floor ${aicMw(E.floor)}</b> <span class="muted">a year per MW: what a new GB300 build needs to earn ${aicAsPct(E.wacc)}% after tax${chg ? ` · base case ${aicMw(E0.floor)}` : ''}</span></div>`
    + `<div class="aic-fbr" role="img" aria-label="${aicX(`Cost floor ${aicMw(E.floor)}: ` + parts.map(([, k, v]) => `${k} ${aicMw(v)}`).join(', '))}"><div class="aic-fbx">`
    + parts.map(([c, k, v, t]) => `<i class="aic-fbs aic-fb-${c}" style="width:${P(v)}%" data-tip="${aicX(`${k} $${v.toFixed(2)}M — ${t}`)}"></i>`).join('') + '</div>'
    + (chg ? `<i class="aic-fbb" style="left:${P(E0.floor)}%" data-tip="${aicX(`Base case ${aicMw(E0.floor)}: ${aicAsDesc(b)}`)}"></i>` : '') + '</div>'
    + `<div class="aic-fbl">${parts.map(([c, k, v, t]) => `<span data-tip="${aicX(t)}"><i class="aic-fb-${c}"></i>${k} <b>${aicMw(v)}</b></span>`).join('')}</div></div>`;
}
function aicAsNoteHtml() {                          // on a company page: the reads below are not the research base case
  if (!AIC.as || !AIC.D) return '';
  return `<p class="aic-asm-note" role="status">Reads, implied prices and the cost floor on this page use your assumptions: <b>${aicX(aicAsDesc(AIC.as))}</b>. The written research uses the base case (${aicX(aicAsDesc(aicAsBase(AIC.D)))}). <button type="button" class="aic-asx" data-aic-as="reset">↺ Base case</button></p>`;
}
function aicUnitNote(U, lf) {                       // the 1 MW table's takeaway, re-worded at changed assumptions
  const at = p => U.find(u => Math.abs(u.price - p) < 0.051), lo = at(9.7), hi = at(22);
  const a = lo && aicFin(lo.pretax) ? `At the 2025 lease price (~$9.7M) a new build ${lo.pretax < 0 ? 'loses' : 'makes'} ${aicMw(Math.abs(lo.pretax))} a year before tax` : '';
  const b = hi && aicFin(hi.payback) ? `at today’s 4–5 yr price (~$22M) it pays back in ${aicNum(hi.payback, 1)} years${hi.payback > lf ? `, longer than the ${lf}-yr GPU life` : ''}` : '';
  return a && b ? `${a}; ${b}.` : a || b ? `${a || b}.` : '';
}
function aicAsSet(s, push) {                        // the base case (or null) clears AIC.as; push: carry it into the Build 1 GW calculator
  const b = AIC.D ? aicAsBase(AIC.D) : null;
  const base = !s || !b || (s.life === b.life && Math.abs(s.wacc - b.wacc) < 1e-9 && Math.abs(s.cx - b.cx) < 0.05);
  AIC.as = base ? null : { life: s.life, wacc: s.wacc, cx: s.cx };
  AIC.dx = null;
  if (push) aicAsToLab();
}
function aicAsToLab() {                             // GPU life and build cost into the calculator (compute_lab.js state LAB)
  if (typeof LAB !== 'object' || !LAB || !LAB.st || !AIC.D) return;
  const b = aicAsBase(AIC.D), s = AIC.as || b;
  LAB.st.life = s.life;
  if (Math.abs(s.cx - b.cx) < 0.05) LAB.cx = 1;                                            // the calculator's own GB300 build
  else if (typeof labBuild === 'function') LAB.cx = s.cx / (labBuild(true).C || 1);         // its Capex per GW at the chosen total, the mix kept
}
function aicAsFromLab() {                           // the calculator moved GPU life or Capex per GW: the strip, ladder and 1 MW table follow
  AIC._labT = 0;
  if (typeof LAB !== 'object' || !LAB || !LAB.st || !AIC.D) return;
  const b = aicAsBase(AIC.D), cur = AIC.as || b, life = +LAB.st.life;
  const cx = Math.abs((+LAB.cx || 1) - 1) < 5e-4 || typeof labBuild !== 'function' ? b.cx : Math.round(labBuild().C * 10) / 10;
  const nx = { life: AIC_AS_LIFE.includes(life) ? life : cur.life, wacc: cur.wacc, cx };
  if (nx.life === cur.life && Math.abs(nx.cx - cur.cx) < 0.05) return;
  aicAsSet(nx, false);
  aicAsmRefresh();
}
function aicAsLabSoon() { if (!AIC._labT) AIC._labT = setTimeout(aicAsFromLab, 0); }      // after the calculator's own handler has run
function aicAsLabEv(e) { const t = e.target; if (t && t.closest && t.closest('#aic-lab')) aicAsLabSoon(); }
function aicAsmRefresh() {                          // repaint the strip, floor bar, ladder | 1 MW and the SpaceX fold, never the calculator (a drag goes on)
  const el = AIC.bel, D0 = AIC.D;
  if (!el || !el.querySelector || !D0) return;
  const key = AIC.bS && AIC.bS.symbol ? aicKey(AIC.bS.symbol) : null, D = aicDx(D0);
  const top = el.querySelector('#aic-asm-top'), mk = el.querySelector('#aic-asm-musk');
  if (top) top.innerHTML = aicUnitTop(key, D);
  if (mk) mk.innerHTML = aicMuskFoldHtml(D);
  if (el.dataset) el.dataset.aicStamp = aicAsKey();
}
function aicAsClick(t, repaint, root) {             // a chip on the strip (or ↺ Base case): set it, repaint, keep the focus on it
  const c = t.closest('button[data-aic-as]');
  if (!c || !AIC.D) return false;
  const [k, v] = String(c.dataset.aicAs).split(':'), cur = Object.assign({}, AIC.as || aicAsBase(AIC.D));
  if (k === 'reset') aicAsSet(null, true);
  else if (k in cur && aicFin(+v)) { cur[k] = +v; aicAsSet(cur, true); }
  else return true;
  repaint();
  const f = root && root.querySelector ? root.querySelector(k === 'reset' ? '[data-aic-as^="life:"].on' : `[data-aic-as="${k}:${v}"]`) : null;
  if (f && f.focus) f.focus({ preventScroll: true });
  return true;
}

/* ---------- the number line: $ per MW of critical IT per year ---------- */
/* rows [{k, s, lo, hi?, cls, lab?, me?}] on one axis 0..max; a dashed guide at `guide`; numbers sit beside each mark;
   k and s arrive HTML-escaped and print on one line each (the whole label on hover; `compact` keeps s for the hover
   only, for the market reference charts); a row with `me` (its tooltip) is this company's own position: tinted, with
   the ticker beside its number; `tip` (HTML-escaped) replaces the label's hover and `pre` keeps its line breaks */
function aicLineRows(rows, opt) {
  const o = opt || {}, f = o.fmt || aicMw;
  const top = Math.max(o.min || 0, ...rows.map(r => (aicFin(r.hi) ? r.hi : r.lo)));
  const step = o.step || (top > 400 ? 100 : top > 100 ? 50 : 10);
  const max = Math.ceil(top / step) * step || step, P = v => Math.max(0, Math.min(100, v / max * 100));
  const grid = [];
  for (let t = 0; t <= max + 1e-9; t += step) grid.push(t);
  const gl = grid.map(t => `<i class="aic-grid" style="left:${P(t).toFixed(2)}%"></i>`).join('');
  const guide = aicFin(o.guide) ? `<i class="aic-guide" style="left:${P(o.guide).toFixed(2)}%"></i>` : '';
  const body = rows.map(r => {
    const band = aicFin(r.hi) && r.hi - r.lo > 1e-9, a = P(r.lo), b = band ? P(r.hi) : a;
    const mark = band ? `<i class="aic-bd" style="left:${a.toFixed(2)}%;width:${Math.max(0.8, b - a).toFixed(2)}%"></i>`
      : `<i class="aic-pt" style="left:${a.toFixed(2)}%"></i>`;
    const lab = r.lab || (band ? aicRange(r.lo, r.hi, f) : f(r.lo));
    const pos = b < 70 ? `left:${b.toFixed(2)}%` : `right:${(100 - a).toFixed(2)}%`;
    const here = r.me ? ` <span class="aic-here" data-tip="${aicX(r.me)}">${aicX(o.meLab || 'here')}</span>` : '';   // the ticker rides on its own number
    return `<div class="aic-nlr aic-nl-${r.cls || 'pt'}${r.me ? ' aic-me' : ''}"><span class="aic-nlk" data-tip="${r.tip || `${r.k}${r.s ? ` — ${r.s}` : ''}`}"${r.pre ? ' data-tip-pre' : ''}><b>${r.k}</b>${r.s && !o.compact ? `<small>${r.s}</small>` : ''}</span>`
      + `<span class="aic-nlt">${gl}${guide}${mark}<b class="aic-nlv ${b < 70 ? 'r' : 'l'}" style="${pos}">${lab}${here}</b></span>${r.tag ? aicTag(r.tag) : '<span class="aic-tagx"></span>'}</div>`;
  }).join('');
  const ax = grid.map(t => `<span style="left:${P(t).toFixed(2)}%">${o.axis ? o.axis(t) : t}</span>`).join('');
  return `<div class="aic-nl">${body}<div class="aic-nlr aic-nlax"><span class="aic-nlk"><small>${o.unit || '$M per MW-yr'}</small></span><span class="aic-nlt aic-axis">${ax}</span><span class="aic-tagx"></span></div></div>`;
}
function aicLineHtml(sym, co, D) {
  const c = aicObj(co.calc), M = aicObj(D.marks), mdl = aicObj(D.model), dl = co.delivered_per_mw;
  const inp = aicObj(aicObj(mdl.implied_inputs)[sym]), k = inp.k;
  const alt = aicArr(aicObj(c.contracts).bases).map(b => b && b.per_mw).filter(aicFin);      // SpaceX: see aicTenantsHtml
  const rows = [
    { k: 'Cost floor', s: `a new GB300 build earns ${aicAsPct(aicEcon(AIC.D || D).wacc)}%`, lo: mdl.floor, cls: 'floor', tag: 'E', tip: aicX(aicFloorTip(aicEcon(AIC.D || D))), pre: true },
    { k: 'Delivered', s: 'run-rate ÷ MW running now', lo: dl, cls: 'dlv' },
    alt.length > 1 && Math.max(...alt) - Math.min(...alt) > 0.05 && { k: 'Delivered, counted other ways', s: 'signed rent only, up to the latest step on top', lo: Math.min(...alt), hi: Math.max(...alt), cls: 'band', tag: 'E' },
    { k: 'Implied: today’s capacity', s: 'what today’s price needs on the MW running now', lo: c.implied_fleet, cls: 'imp' },
    { k: 'Implied: with growth plan', s: `adds the MW pipeline${aicFin(k) ? `, built at ~$${k}M per MW` : ''}`, lo: c.implied_plan, cls: 'plan' },
    M.new && { k: 'New 4–5 yr contracts', s: 'take-or-pay, signed Q3-2026', lo: M.new.lo, hi: M.new.hi, cls: 'band', tag: M.new.tag },
    M.short && { k: 'Short-term contracts', s: 'Q3-2026', lo: M.short.lo, hi: M.short.hi, cls: 'band', tag: M.short.tag },
    M.spot && { k: 'SpaceX spot rentals', s: 'Google and newer, 90-day exit', lo: M.spot.lo, hi: M.spot.hi, cls: 'band', tag: M.spot.tag },
  ].filter(r => r && aicFin(r.lo));
  if (!aicFin(c.implied_fleet) && !aicFin(dl)) return '';
  const cap = aicFin(c.implied_fleet)
    ? `Today’s price needs ${aicMw(c.implied_fleet)} per MW a year on today’s capacity (${aicMw(c.implied_plan)} with the growth plan); the fleet delivers ${aicMw(dl)}${M.new ? `, and new 4–5 yr contracts sign at ${aicRange(M.new.lo, M.new.hi, aicMw)}` : ''}.`
    : 'The price feed for this company is missing today, so the implied price is not drawn.';
  return `<section class="aic-sec aic-line">${aicHead('What the price implies', 'revenue per MW of critical IT per year, $M')}
    ${aicOneLine(cap, 'aic-cap')}${aicLineRows(rows, { min: 60, guide: c.implied_fleet })}
    ${aicFold('how-' + sym, 'How to read', aicHowHtml(sym, co, D))}</section>`;
}
function aicHowHtml(sym, co, D) {
  const c = aicObj(co.calc), mdl = aicObj(D.model), A = aicObj(mdl.A), inp = aicObj(aicObj(mdl.implied_inputs)[sym]);
  const gpus = aicObj(mdl.gpus_per_mw).GB300, wacc = aicFin(A.wacc) ? Math.round(A.wacc * 100) : 10;
  const evParts = [{ k: 'Market cap', v: aicB(c.mcap) }, '+', { k: 'Debt', v: aicB(co.debt) }, '−', { k: 'Cash', v: aicB(co.cash) }, '=', { k: 'EV', v: aicB(c.ev) }];
  const adj = [aicFin(inp.ev_add_leases) && inp.ev_add_leases > 0 ? `adds ${aicB(inp.ev_add_leases)} of operating leases (rent it has signed for its data-centre shells)` : '',
    aicFin(inp.subtract) && inp.subtract > 0 ? `takes out ${aicB(inp.subtract)} for the businesses that are not AI compute` : ''].filter(Boolean);
  const gapItems = [{ k: 'Implied, today’s capacity', v: aicMw(c.implied_fleet) }, '÷', { k: 'Delivered', v: aicMw(co.delivered_per_mw) }, '−', { k: '', v: '1' }, '=',
    { k: 'Gap', v: aicPct(aicFin(c.gap) ? c.gap * 100 : null, 0) }, '→', { k: 'Read', v: aicX(c.read || '—') }];
  return `<ul class="aic-defs">
      <li><b>MW of critical IT</b> — the power the chips and servers themselves draw, not cooling or the building. 1 MW holds about ${aicFin(gpus) ? gpus : 476} Nvidia GB300 GPUs.</li>
      <li><b>Take-or-pay</b> — the customer pays for the capacity for the whole term whether it uses it or not, so a signed contract is close to guaranteed revenue.</li>
      <li><b>Implied</b> — the long-run revenue per MW each year that today’s share price needs if the fleet earns a ${wacc}% return after tax, running costs and depreciation. <i>Today’s capacity</i> counts only the MW running now; <i>with growth plan</i> adds the stated pipeline at its build cost.</li>
      <li><b>Delivered</b> — run-rate revenue ÷ MW running now (${aicX(co.delivered_basis || '')}).</li>
      <li><b>Read</b> — implied on today’s capacity ÷ delivered − 1. At or below 0 = <b>Undemanding</b> (the price asks for no more than is delivered); 0 to +${Math.round(AIC_FAIR_HI * 100)}% = <b>Fair</b>; above +${Math.round(AIC_FAIR_HI * 100)}% = <b>Demanding</b>. A reverse read of the price, not a value for the shares.</li>
    </ul>
    <div class="aic-worked"><div class="aic-wk">Enterprise value used</div>${aicFlow(evParts, 'Market cap plus debt minus cash equals enterprise value')}
    ${adj.length ? `<p class="aic-note">For the implied price the model also ${adj.join(' and ')}.</p>` : ''}
    <div class="aic-wk">This company’s read</div>${aicFlow(gapItems, 'Implied divided by delivered minus one gives the gap and the read')}</div>`;
}

/* ---------- the tenants: signed rent vs the AI run-rate · the fee's dated steps · when each can leave ---------- */
const AIC_COUNT = {                                // the ways to count delivered (build_compute_econ contracts_calc `bases`)
  target: ['The company target', 'the read above: the December target less the other businesses, over today’s MW. Rent signed before the target was set is already inside it, so it is not added on top'],
  signed: ['Signed rent + its own products', 'only the named contracts plus Cursor, Grok and ads at their latest pace: nothing from tenants nobody has named'],
  extra: ['The target + the latest step', 'only if the last step up, signed after the target was set, comes on top of it'],
};
const aicDay = s => { const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(s || '')); return m ? Date.UTC(+m[1], +m[2] - 1, +m[3]) : NaN; };
const aicDM = s => { const t = new Date(aicDay(s)); return isFinite(t) ? `${t.getUTCDate()} ${AIC_MON[t.getUTCMonth()]}` : ''; };
const aicMonthOf = s => { const m = /^(\d{4})-(\d{2})/.exec(String(s || '')); return m ? `${AIC_MON[+m[2] - 1]} ${m[1]}` : ''; };
const aicSrcA = (x, label) => (aicSafeUrl(x.url) ? `<a href="${aicX(aicSafeUrl(x.url))}" target="_blank" rel="noopener">${label}</a>` : label);
const aicFee = v => `$${(+v).toFixed(2).replace(/0$/, '')}B`;                                   // 1.25 → $1.25B · 3.1 → $3.1B
function aicTermEnd(T) {                           // "2029" when every named term ends in one year, else ''
  const y = [...new Set(aicArr(T.exits).map(e => (/\d{4}/.exec(String((e && e.to) || '')) || [''])[0]))];
  return y.length === 1 ? y[0] : '';
}
function aicRentBars(T, C) {                       // two 100% bars: the first filings, then the latest
  const R = aicArr(T.rows), tot = T.run_rate, D0 = aicArr(C.rows).map(r => aicArr(r && r.steps).map(x => String(x.d || '')).sort()[0]).filter(Boolean).sort();
  const bar = (lab, sub, rows, open, share) => {
    const segs = rows.map((x, i) => [i ? 'b' : 'a', x.v, x.n]).concat([['o', T.own, 'Its own AI products'], ['x', open, 'Not signed or not named yet']]).filter(x => aicFin(x[1]) && x[1] > 0);
    return `<div class="aic-rbr"><span class="aic-nlk"><b>${lab}</b><small>${sub}</small></span><span class="aic-rbt">${segs.map(([c, v, n]) =>
      `<i class="aic-rb-${c}" style="width:${Math.max(0, Math.min(100, v / tot * 100)).toFixed(2)}%" data-tip="${aicX(`${n}: ${aicB(v)} a year`)}"><b>${aicB(v).replace('B', '')}</b></i>`).join('')}</span><b class="aic-rbs" data-tip="Named tenants’ share of the ${aicX(aicB(tot))} a year">${aicPct(share * 100, 0, false)}</b></div>`;
  };
  const key = R.map((x, i) => [i ? 'b' : 'a', aicX(x.cust)]).concat([['o', 'Its own AI products'], ['x', 'Not signed or not named yet']]);
  return `<div class="aic-rb">${bar('First filings', D0.length ? `${aicDM(D0[0])}${D0.length > 1 ? `–${aicDM(D0[D0.length - 1])}` : ''} ${D0[0].slice(0, 4)}` : '', R.map(x => ({ n: x.cust, v: x.first_annual })), T.first_open, T.first_share)}
    ${bar('Latest filings', 'up to ' + aicDate(R.map(x => String(x.as_of || '')).sort().pop()), R.map(x => ({ n: x.cust, v: x.annual })), T.open, T.now_share)}</div>
    <div class="aic-wfkey">${key.map(([c, t]) => `<span><i class="aic-sw aic-rb-${c}"></i>${t}</span>`).join('')}</div>`;
}
function aicExitsHtml(T, notice) {                 // one row per lock-in: locked in · notice can run · first possible exit · the rest of the term
  const X = aicArr(T.exits).filter(e => e && isFinite(aicDay(e.lock_from)) && isFinite(aicDay(e.exit_from)) && isFinite(aicDay(e.exit_to)));
  if (!X.length) return '';
  const ym = (t, add) => { const d = new Date(t); return Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + add, 1); };
  const from = aicDay(aicObj(T.locked).from), a = ym(Math.min(...X.map(e => aicDay(e.lock_from)), isFinite(from) ? from : Infinity), 0), z = ym(Math.max(...X.map(e => aicDay(e.exit_to))), 2);
  const P = t => Math.max(0, Math.min(100, (t - a) / (z - a) * 100)), bar = (cls, p, q) => (q > p ? `<i class="${cls}" style="left:${p.toFixed(2)}%;width:${(q - p).toFixed(2)}%"></i>` : '');
  const ticks = [];
  for (let t = a; t <= z; t = ym(t, 1)) ticks.push(t);
  const now = Date.now(), today = now > a && now < z ? `<i class="aic-guide" style="left:${P(now).toFixed(2)}%" data-tip="Today"></i>` : '';
  const grid = ticks.map(t => `<i class="aic-grid" style="left:${P(t).toFixed(2)}%"></i>`).join('');
  const rows = X.map(e => {
    const one = e.exit_from === e.exit_to, l = P(aicDay(e.lock_from)), x0 = P(aicDay(e.exit_from)), x1 = P(aicDay(e.exit_to));
    const lock = one ? `${aicDM(e.lock_to)} ${String(e.lock_to).slice(0, 4)}` : aicMonthOf(e.lock), win = one ? aicDM(e.exit_from) : `${aicDM(e.exit_from)}–${aicDM(e.exit_to)}`;
    const tip = `${e.cust}: locked in until ${lock}, then either side can cancel on ${notice} days’ notice. First possible exit ${win} ${String(e.exit_to).slice(0, 4)}${one ? '' : ' (the filing gives the month, not the day)'}. Otherwise it runs to ${e.to || 'the end of its term'}.`;
    return `<div class="aic-nlr aic-xr"><span class="aic-nlk" data-tip="${aicX(tip)}"><b>${aicX(e.cust)}</b><small>locked in to ${lock}</small></span><span class="aic-nlt" data-tip="${aicX(tip)}">${grid}${bar('aic-xt', x1, 100)}${bar('aic-xl', 0, l)}${bar('aic-xn', l, x0)}`
      + `${one ? `<i class="aic-xw one" style="left:${x0.toFixed(2)}%"></i>` : bar('aic-xw', x0, x1)}${today}<b class="aic-nlv" style="left:${Math.max(18, Math.min(82, (x0 + x1) / 2)).toFixed(2)}%">${win}</b></span><span class="aic-tagx"></span></div>`;   // the date sits under its bar, so it never covers one
  }).join('');
  const ax = ticks.map((t, i) => (i % 2 ? '' : `<span style="left:${P(t).toFixed(2)}%">${AIC_MON[new Date(t).getUTCMonth()]}${!i || i === ticks.length - 1 ? ` ${String(new Date(t).getUTCFullYear()).slice(2)}` : ''}</span>`)).join('');
  return `<div class="aic-nl">${rows}<div class="aic-nlr aic-nlax"><span class="aic-nlk"><small>first possible exit</small></span><span class="aic-nlt aic-axis">${ax}</span><span class="aic-tagx"></span></div></div>
    <div class="aic-wfkey"><span><i class="aic-sw aic-xl"></i>locked in</span><span><i class="aic-sw aic-xn"></i>${notice} days’ notice can run</span><span><i class="aic-sw aic-xw"></i>first possible exit</span><span><i class="aic-sw aic-xt"></i>${aicTermEnd(T) ? `runs to ${aicTermEnd(T)} if nobody cancels` : 'runs on if nobody cancels'}</span></div>`;
}
function aicTenantsHtml(sym, co) {
  const C = aicObj(co.contracts), c = aicObj(co.calc), T = aicObj(c.contracts), top = aicArr(T.rows).slice().sort((a, b) => b.annual - a.annual)[0];   // the biggest tenant
  if (!top || !aicFin(T.run_rate) || !aicFin(T.now_share)) return '';
  const notice = aicFin(C.notice_days) ? C.notice_days : 90, fleet = c.implied_fleet, L = aicObj(T.locked);
  const cnt = aicArr(T.bases).filter(b => b && aicFin(b.per_mw) && AIC_COUNT[b.k]).map(b => { const gap = b.k === 'target' && aicFin(c.gap) ? c.gap : aicFin(fleet) && b.per_mw > 0 ? fleet / b.per_mw - 1 : null; return Object.assign({}, b, { gap, read: aicReadOf(gap) }); });
  const gaps = cnt.map(b => b.gap).filter(aicFin), reads = [...new Set(cnt.map(b => b.read).filter(Boolean))];
  const ans = !gaps.length ? '' : `<p class="aic-ans"><b>Does the bigger contract change the read?</b> ${reads.length === 1
    ? `<b>No.</b> ${aicChip(reads[0], '')} on all ${cnt.length} ways to count it, ${aicPct(Math.min(...gaps) * 100, 0)} to ${aicPct(Math.max(...gaps) * 100, 0)}.`
    : `<b>It depends on the count:</b> ${cnt.filter(b => b.read).map(b => `${aicX(AIC_COUNT[b.k][0])} ${aicChip(b.read, aicPct(b.gap * 100, 0))}`).join(' · ')}`}</p>`;
  const row = aicArr(C.rows).find(r => r && r.cust === top.cust) || {}, steps = aicArr(row.steps).filter(x => x && aicFin(x.fee)).slice().sort((a, b) => (a.d < b.d ? -1 : 1));
  /* a staircase: one bar per filing, its date and link underneath. Drawn here, not with IG.flow: on a direct link the kit
     loads after the first paint, and the plain-text fallback would drop the dates */
  const top0 = Math.max(...steps.map(x => x.fee), 1e-9);
  const stairs = steps.length < 2 ? '' : `<div class="aic-wk">${aicX(top.cust)}’s fee per month, filing by filing</div><div class="aic-stairs">${steps.map((x, i) =>
    `<div class="aic-stc${i === steps.length - 1 ? ' on' : ''}" data-tip="${aicX(`Signed ${x.signed}: ${x.note}.${aicFin(x.ceiling) ? ` Up to $${x.ceiling}B over the whole term.` : ''}`)}"><span><b>${aicFee(x.fee)}</b><i style="height:${(x.fee / top0 * 46).toFixed(1)}px"></i></span><small>${aicSrcA(x, `${aicX(x.src)} ↗`)}<br>${aicX(aicDate(x.d))}</small></div>`).join('')}</div>`;
  const lockRows = aicFin(L.lo) && aicFin(L.hi) && aicFin(L.ceiling) ? `<div class="aic-wk">How much of ${aicX(L.cust)}’s contract is locked in</div>${aicLineRows([
    { k: 'Locked in', s: `from ${aicMonthOf(L.from)} to the first exits`, lo: L.lo, hi: L.hi, cls: 'band', tag: 'E', tip: aicX(`The full fee from ${aicMonthOf(L.from)} until the first possible exits. The filing does not say how the fee splits between the lock-ins: all on the first one gives ${aicB(L.lo)}, all on the last one ${aicB(L.hi)}.`) },
    { k: 'Most it can be', s: aicTermEnd(T) ? `if nobody cancels before ${aicTermEnd(T)}` : 'if nobody cancels', lo: L.ceiling, cls: 'pt', tag: 'R' }], { min: L.ceiling, step: 50, fmt: v => (v < 100 ? `$${Math.round(v)}B` : `$${v}B`), axis: t => `$${t}B`, unit: 'whole contract' })}` : '';
  const per = aicArr(C.rows).map(r => aicArr(r && r.steps).filter(x => x && aicFin(x.mw) && x.mw > 0).map(x => ({ r, x }))).reduce((a, b) => a.concat(b), []);
  const table = cnt.length ? `<div class="aic-scroll"><table class="aic-tbl"><thead><tr><th>How delivered is counted</th><th class="num">AI revenue a year</th><th class="num">$M per MW</th><th>Read</th></tr></thead><tbody>${cnt.map(b =>
    `<tr><td data-tip="${aicX(AIC_COUNT[b.k][1])}">${aicX(AIC_COUNT[b.k][0])}</td><td class="num">${aicB(b.run_rate)}</td><td class="num">${aicMw(b.per_mw)}</td><td>${aicChip(b.read, aicFin(b.gap) ? aicPct(b.gap * 100, 0) : '')}</td></tr>`).join('')}${aicFin(fleet) && aicFin(T.mw)
    ? `<tr><td data-tip="Today’s implied price ÷ 1.35, on today’s MW">What a Fair read would need</td><td class="num">${aicB(fleet / (1 + AIC_FAIR_HI) * T.mw / 1000)}</td><td class="num">${aicMw(fleet / (1 + AIC_FAIR_HI))}</td><td></td></tr>` : ''}</tbody></table></div>` : '';
  const priced = per.length ? `<div class="aic-wk">What each deal pays per MW (E)</div>${per.map(({ r, x }) => aicFlow([{ k: `${aicX(r.cust)}, ${aicX(x.signed)}`, v: `${aicB(x.fee * 12)} a year` }, '÷', { k: 'MW rented', v: `~${x.mw}` }, '=', { k: 'per MW-yr', v: `~${aicMw(Math.round(x.fee * 12000 / x.mw))}` }], `${r.cust}: yearly rent divided by the MW rented`)).join('')}
    <p class="aic-note">MW from GPU counts at SpaceX’s own power per GPU (S-1/A: 1.30 kW per H100, 1.91 per GB200, 2.00 per GB300). The filings and calls checked give no MW for ${aicX(top.cust)}’s later steps.</p>` : '';
  const checks = aicArr(C.checks).filter(Boolean).map(x => `<li>${aicX(x)}</li>`).join('');
  const own = aicArr(C.own).filter(x => x && aicFin(x.v)).map(x => `${aicX(x.k)} ${aicB(x.v)} (${aicX(x.note)})`).join(' · ');
  const fold = aicFold('ten-' + sym, 'The read counted three ways, and the checks', `${table}${priced}${checks ? `<div class="aic-wk">Checks</div><ul class="aic-defs">${checks}</ul>` : ''}
    <p class="aic-note">${aicB(T.run_rate)} = ${aicX(C.ai_run_rate_note || 'the AI run-rate behind the delivered figure')}.${own ? ` Its own AI products: ${own}.` : ''}</p>`);
  return `<section class="aic-sec aic-ten">${aicHead('Who rents it, and when they can leave', `contracts checked in the filings${C.checked ? ` ${aicDate(C.checked)}` : ''}`)}${ans}
    ${aicTwo(`<div class="aic-tc"><div class="aic-wk">Named tenants’ rent in the ${aicB(T.run_rate)} a year AI run-rate ($B, and % of it)</div>${aicRentBars(T, C)}${stairs}</div>`, `<div class="aic-tc"><div class="aic-wk">When each tenant can leave</div>${aicExitsHtml(T, notice)}${lockRows}</div>`)}${fold}</section>`;
}

/* ---------- the money chain: one quarter, revenue down to the bottom line ---------- */
function aicChainSteps(q) {                        // even rows are reported subtotals, odd rows the costs between them
  const rev = Math.abs(q[0][1]) || 1, st = [];
  let run = 0;
  q.forEach(([lab, v], i) => {
    if (i === 0) { st.push({ lab, v, a: 0, b: v, kind: 'tot' }); run = v; return; }
    if (i % 2 === 1) { st.push({ lab, v, a: run, b: run + v, kind: v < 0 ? 'neg' : 'pos' }); run += v; return; }
    const diff = v - run;
    if (Math.abs(diff) > 0.005 * rev) st.push({ lab: 'Other items (net)', v: diff, a: run, b: v, kind: 'oth' });
    st.push({ lab, v, a: 0, b: v, kind: i === q.length - 1 ? 'end' : 'tot' });
    run = v;
  });
  return st;
}
function aicChainHtml(co) {
  const q = aicArr(co.chain_q).filter(x => Array.isArray(x) && aicFin(x[1]));
  if (q.length < 2) return '';
  const st = aicChainSteps(q);
  const lo = Math.min(0, ...st.map(s => Math.min(s.a, s.b))), hi = Math.max(0, ...st.map(s => Math.max(s.a, s.b)));
  const span = hi - lo || 1, P = v => (v - lo) / span * 100, z = P(0);
  const rows = st.map(s => {
    const a = P(Math.min(s.a, s.b)), b = P(Math.max(s.a, s.b)), w = Math.max(0.6, b - a);
    const lab = s.kind === 'neg' || s.kind === 'pos' || s.kind === 'oth' ? aicB(s.v, true) : aicB(s.v);
    const side = b < 72 ? 'r' : a > 28 ? 'l' : 'i';          // after the bar, before it, or on it (a panel chip)
    const pos = side === 'r' ? `left:${b.toFixed(2)}%` : side === 'l' ? `right:${(100 - a).toFixed(2)}%` : `left:${(a + 1).toFixed(2)}%`;
    return `<div class="aic-wfr aic-wf-${s.kind}"><span class="aic-wfk">${aicX(s.lab)}</span><span class="aic-wft"><i class="aic-wfz" style="left:${z.toFixed(2)}%"></i>`
      + `<i class="aic-wfb" style="left:${a.toFixed(2)}%;width:${w.toFixed(2)}%"></i><b class="aic-wfv ${side}" style="${pos}">${lab}</b></span></div>`;
  }).join('');
  return `<section class="aic-sec aic-chain">${aicHead('Where a quarter’s revenue goes', 'reported, $')}
    <div class="aic-wf">${rows}</div><div class="aic-wfkey"><span><i class="aic-sw tot"></i>reported line</span><span><i class="aic-sw neg"></i>cost</span><span><i class="aic-sw oth"></i>other items, worked out as the gap</span></div>
    ${aicOneLine(co.chain_note, 'aic-note')}</section>`;
}

/* ---------- bull / bear · watch · what would break it: one line each, a click opens the full sentence ---------- */
function aicCaseHtml(co) {
  const li = a => aicArr(a).filter(x => x != null && x !== '').map(x => `<li>${aicOneLine(x, '', 'span')}</li>`).join('');
  const watch = aicArr(co.watch).filter(Array.isArray), bull = li(co.bull), bear = li(co.bear);
  if (!bull && !bear && !watch.length && !co.kill) return '';
  return `<section class="aic-sec aic-case">${aicHead('The case', 'both sides, and what settles it · click a line for all of it')}
    ${bull ? `<div class="aic-bull"><h5><span aria-hidden="true">▲</span> Bull case</h5><ul>${bull}</ul></div>` : ''}
    ${bear ? `<div class="aic-bear"><h5><span aria-hidden="true">▼</span> Bear case</h5><ul>${bear}</ul></div>` : ''}
    ${watch.length ? `<div class="aic-watch"><h5>Watch</h5>${watch.map(w => `<div class="aic-wr"><b class="aic-wd">${aicX(w[0])}</b>${aicOneLine(w[1], '', 'span')}</div>`).join('')}</div>` : ''}
    ${co.kill ? `<div class="aic-kill"><b>What would break it</b>${aicOneLine(co.kill, '', 'span')}</div>` : ''}</section>`;
}

/* ---------- dense matrices with ▾ column menus ---------- */
function aicMxState(id) {
  if (!AIC.mx[id]) {
    let saved = {};
    try { saved = JSON.parse(aicLsGet(AIC_LS) || '{}')[id] || {}; } catch (e) { saved = {}; }
    AIC.mx[id] = { sort: saved.sort || null, sd: saved.sd === 1 ? 1 : -1, f: aicObj(saved.f), menu: null };
  }
  return AIC.mx[id];
}
function aicMxSave() {
  const out = {};
  Object.entries(AIC.mx).forEach(([id, C]) => { out[id] = { sort: C.sort, sd: C.sd, f: C.f }; });
  aicLsSet(AIC_LS, JSON.stringify(out));
}
function aicMed(vals) { const v = vals.filter(aicFin).sort((a, b) => a - b); if (!v.length) return null; const m = v.length >> 1; return v.length % 2 ? v[m] : (v[m - 1] + v[m]) / 2; }
function aicMxPass(r, C, cols, rows, skip) {
  return Object.entries(C.f).every(([k, f]) => {
    if (k === skip) return true;
    const col = cols.find(c => c.k === k);
    if (!col) return true;
    const v = col.v(r);
    if (Array.isArray(f)) return !f.length || f.includes(String(v == null ? '—' : v));
    if (f === 'hi' || f === 'lo') { const m = aicMed(rows.map(col.v)); return aicFin(v) && aicFin(m) && (f === 'hi' ? v >= m : v < m); }
    if (f && typeof f === 'object' && f.q) return String(v == null ? '' : v).toLowerCase().includes(String(f.q).toLowerCase());
    return true;
  });
}
function aicMxHtml(id, title, sub, cols, rows, me) {
  const C = aicMxState(id);
  let shown = rows.filter(r => aicMxPass(r, C, cols, rows, null));
  const sc = C.sort && cols.find(c => c.k === C.sort);
  if (sc) {
    shown = shown.slice().sort((a, b) => {
      const x = sc.v(a), y = sc.v(b);
      if (x == null && y == null) return 0;
      if (x == null) return 1;
      if (y == null) return -1;
      return (typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y))) * C.sd;
    });
  }
  const mx = {};
  cols.forEach(c => { if (c.bar) mx[c.k] = Math.max(1e-9, ...rows.map(r => { const v = c.v(r); return aicFin(v) ? Math.abs(v) : 0; })); });
  const act = Object.entries(C.f).filter(([k, f]) => cols.some(c => c.k === k) && (Array.isArray(f) ? f.length : f));
  const fname = (k, f) => { const c = cols.find(x => x.k === k); return `${c.lab}: ${Array.isArray(f) ? f.join(', ') : f === 'hi' ? 'above the median' : f === 'lo' ? 'below the median' : `“${f.q}”`}`; };
  const pills = act.map(([k, f]) => `<button type="button" class="aic-pill" data-aic-unf="${id}:${k}" data-tip="click to remove this filter">${aicX(fname(k, f))} <i>✕</i></button>`).join('');
  const bar = `<div class="aic-cbar"><span><b>${shown.length}</b>${shown.length < rows.length ? ` of ${rows.length}` : ''} companies</span>${pills}${act.length > 1 ? `<button type="button" class="aic-pill" data-aic-unf="${id}:*">✕ Clear all</button>` : ''}${act.length || sc ? '' : '<span class="aic-hint">▾ any column name sorts or filters</span>'}${sc ? `<button type="button" class="aic-pill" data-aic-unsort="${id}" data-tip="back to the default order">sorted by ${aicX(sc.lab)} <i>✕</i></button>` : ''}</div>`;
  const th = cols.map(c => {
    const on = act.some(([k]) => k === c.k), so = C.sort === c.k;
    return `<th data-col="${c.k}" class="${c.cls || ''}${so ? ' on' : ''}"><button type="button" class="aic-thb${on ? ' f' : ''}" data-aic-cm="${id}:${c.k}" aria-haspopup="dialog" aria-expanded="${C.menu === c.k}" data-tip="${aicX(c.tip || c.lab)}">${aicX(c.lab)}${so ? `<i aria-hidden="true">${C.sd < 0 ? '▼' : '▲'}</i>` : ''}<span class="aic-dd" aria-hidden="true">▾</span></button></th>`;
  }).join('');
  const td = (c, r) => {
    const v = c.v(r), body = c.cell ? c.cell(r) : c.fmt ? c.fmt(v) : aicX(v == null ? '—' : v);
    if (!c.bar || !aicFin(v)) return `<td class="${c.cls || ''}">${body}</td>`;
    const w = Math.min(100, Math.abs(v) / mx[c.k] * 100), tone = c.kind === 'ret' ? (v < 0 ? 'neg' : 'pos') : 'acc';
    return `<td class="aic-bc ${c.cls || ''}"><span class="aic-bv">${body}</span><i class="aic-cb ${tone}" style="width:${w.toFixed(1)}%"></i></td>`;
  };
  const tr = r => `<tr${r.s === me ? ' class="me"' : ` class="go" data-aic-row="${aicX(r.s)}"`}>${cols.map(c => td(c, r)).join('')}</tr>`;
  const mcol = C.menu && cols.find(c => c.k === C.menu);
  return `<section class="aic-sec aic-mxcard" id="aic-mx-${id}">${aicHead(title, sub)}${bar}
    <div class="aic-scroll"><table class="aic-mx"><thead><tr>${th}</tr></thead><tbody>${shown.length ? shown.map(tr).join('') : `<tr><td colspan="${cols.length}" class="aic-none">No company passes these filters — remove a pill above.</td></tr>`}</tbody></table></div>
    ${mcol ? aicMenuHtml(id, mcol, C, cols, rows) : ''}</section>`;
}
function aicMenuHtml(id, c, C, cols, rows) {
  const so = C.sort === c.k, f = C.f[c.k];
  let sec = '';
  if (c.kind === 'cat') {
    const pool = rows.filter(r => aicMxPass(r, C, cols, rows, c.k)), keys = new Map();
    rows.forEach(r => { const v = String(c.v(r) == null ? '—' : c.v(r)); if (!keys.has(v)) keys.set(v, 0); });
    pool.forEach(r => { const v = String(c.v(r) == null ? '—' : c.v(r)); keys.set(v, (keys.get(v) || 0) + 1); });
    const sel = Array.isArray(f) ? f : [];
    sec = `<div class="aic-cm-sec"><div class="aic-cm-lab">Show</div>${[...keys].map(([k, n]) => `<label class="aic-cm-o${n ? '' : ' zero'}"><input type="checkbox" data-aic-tick="${id}:${c.k}" value="${aicX(k)}"${sel.includes(k) ? ' checked' : ''}><span>${aicX(k)}</span><i>${n}</i></label>`).join('')}</div>`;
  } else if (c.kind === 'text') {
    sec = `<div class="aic-cm-sec"><div class="aic-cm-lab">Contains</div><input type="search" class="aic-cm-find" data-aic-q="${id}:${c.k}" value="${aicX(f && f.q ? f.q : '')}" placeholder="type to filter" aria-label="Filter ${aicX(c.lab)}" autocomplete="off" spellcheck="false"></div>`;
  } else {
    const m = aicMed(rows.map(c.v)), fm = c.fmt || (v => aicNum(v, 2));
    sec = `<div class="aic-cm-sec"><div class="aic-cm-lab">Show${aicFin(m) ? ` <span class="muted">(median ${aicX(fm(m))})</span>` : ''}</div><div class="aic-cm-row">${[['all', 'All'], ['hi', 'Above median'], ['lo', 'Below median']].map(([v, lab]) => `<button type="button" class="aic-chipb${(f || 'all') === v ? ' on' : ''}" data-aic-num="${id}:${c.k}:${v}">${lab}</button>`).join('')}</div></div>`;
  }
  return `<div class="aic-cm" id="aic-cm-${id}" role="dialog" aria-label="Sort and filter: ${aicX(c.lab)}"><div class="aic-cm-h"><b>${aicX(c.lab)}</b><button type="button" class="aic-cm-x" data-aic-cmx="${id}" aria-label="Close (Esc)">✕</button></div>
    ${c.tip ? `<div class="aic-cm-def">${aicX(c.tip)}</div>` : ''}<div class="aic-cm-row"><button type="button" class="aic-chipb${so && C.sd > 0 ? ' on' : ''}" data-aic-sort="${id}:asc">↑ low → high</button><button type="button" class="aic-chipb${so && C.sd < 0 ? ' on' : ''}" data-aic-sort="${id}:desc">↓ high → low</button></div>${sec}</div>`;
}
const AIC_NEO_COLS = [                              // 2026-11-28: the read and its two inputs first, so the verdict needs no sideways scroll
  { k: 'co', lab: 'Company', kind: 'cat', cls: 'n', tip: 'The four listed neoclouds, in the research ledger’s order (best set-up first). Click a row to open that company here', v: r => aicSym(r.s),
    cell: r => `<span class="aic-rk">${r.rank}</span><b>${aicX(aicSym(r.s))}</b> <span class="muted sm">${aicX(r.co.name || '')}</span>` },
  { k: 'read', lab: 'Read', kind: 'cat', tip: 'Implied (today’s capacity) ÷ delivered − 1: at or below 0 Undemanding · 0 to +35% Fair · above +35% Demanding', v: r => r.c.read || null,
    cell: r => aicChip(r.c.read, aicFin(r.c.gap) ? aicPct(r.c.gap * 100, 0) : '') },
  { k: 'dlv', lab: 'Delivered $/MW', kind: 'num', cls: 'num', bar: true, tip: 'Run-rate revenue ÷ MW of critical IT running, $M per MW-yr', v: r => r.co.delivered_per_mw, fmt: v => aicMw(v) },
  { k: 'imp', lab: 'Implied $/MW', kind: 'num', cls: 'num', bar: true, tip: 'What today’s price needs per MW a year on today’s capacity if the fleet earns the return wanted (10% in the base case; small print: with the growth plan)', v: r => r.c.implied_fleet,
    cell: r => `${aicMw(r.c.implied_fleet)} <span class="muted sm">plan ${aicMw(r.c.implied_plan)}</span>` },
  { k: 'px', lab: 'Price', kind: 'num', cls: 'num', tip: 'Last close, TradingView', v: r => r.L.close, fmt: aicPx },
  { k: 'r1m', lab: '1M %', kind: 'ret', cls: 'num', bar: true, tip: 'Price change over one month', v: r => r.L.r_1m, fmt: v => aicPct(v) },
  { k: 'r3m', lab: '3M %', kind: 'ret', cls: 'num', bar: true, tip: 'Price change over three months', v: r => r.L.r_3m, fmt: v => aicPct(v) },
  { k: 'hi52', lab: 'From 52w high', kind: 'ret', cls: 'num', bar: true, tip: 'How far the price sits below its 52-week high', v: r => r.L.from_52w_high, fmt: v => aicPct(v, 0) },
  { k: 'mcap', lab: 'Mkt cap', kind: 'num', cls: 'num', bar: true, tip: 'Market capitalisation, TradingView', v: r => r.c.mcap, fmt: v => aicB(v) },
  { k: 'ev', lab: 'EV', kind: 'num', cls: 'num', bar: true, tip: 'Enterprise value = market cap + debt − cash (operating leases left out)', v: r => r.c.ev, fmt: v => aicB(v) },
  { k: 'rr', lab: 'Run-rate', kind: 'num', cls: 'num', bar: true, tip: 'Annualised revenue the company has guided to (see the KPI cards for its exact wording)', v: r => r.co.runrate, fmt: v => aicB(v) },
  { k: 'evrr', lab: 'EV / run-rate rev', kind: 'num', cls: 'num', bar: true, tip: 'EV ÷ run-rate revenue', v: r => r.c.ev_rr_rev, fmt: aicTimes },
  { k: 'eveb', lab: 'EV / run-rate EBITDA', kind: 'num', cls: 'num', bar: true, tip: 'EV ÷ (run-rate revenue × the run-rate EBITDA margin in the ledger)', v: r => r.c.ev_rr_ebitda, fmt: aicTimes },
  { k: 'blg', lab: 'Backlog', kind: 'num', cls: 'num', bar: true, tip: 'Signed revenue not yet earned (RPO or revenue backlog, as each company reports it)', v: r => r.co.backlog, fmt: v => aicB(v) },
  { k: 'blgev', lab: 'Backlog / EV', kind: 'num', cls: 'num', bar: true, tip: 'Backlog ÷ EV: how many times over the signed book covers what the market pays for the whole company', v: r => r.c.backlog_ev, fmt: aicTimes },
  { k: 'cod', lab: 'Cost of debt', kind: 'num', cls: 'num', bar: true, tip: 'Weighted interest rate on its borrowings', v: r => r.co.cost_debt, fmt: v => aicPct(v, 1, false) },
];
const AIC_HYP_COLS = [
  { k: 'co', lab: 'Company', kind: 'cat', cls: 'n', tip: 'The five hyperscalers. Click a row to open that company here', v: r => aicSym(r.s),
    cell: r => `<b>${aicX(aicSym(r.s))}</b> <span class="muted sm">${aicX(r.h.name || '')}</span>` },
  { k: 'px', lab: 'Price', kind: 'num', cls: 'num', tip: 'Last close, TradingView', v: r => r.L.close, fmt: aicPx },
  { k: 'r3m', lab: '3M %', kind: 'ret', cls: 'num', bar: true, tip: 'Price change over three months', v: r => r.L.r_3m, fmt: v => aicPct(v) },
  { k: 'mcap', lab: 'Mkt cap', kind: 'num', cls: 'num', bar: true, tip: 'Market capitalisation, TradingView', v: r => r.L.mcap_b, fmt: v => aicB(v) },
  { k: 'fpe', lab: 'Fwd P/E', kind: 'num', cls: 'num', bar: true, tip: 'Price ÷ next-year earnings per share, TradingView', v: r => r.L.fwd_pe, fmt: v => aicNum(v, 1) },
  { k: 'peg', lab: 'PEG', kind: 'num', cls: 'num', bar: true, tip: 'P/E ÷ earnings growth, TradingView', v: r => r.L.peg, fmt: v => aicNum(v, 2) },
  { k: 'crev', lab: 'Cloud revenue, Q', kind: 'num', cls: 'num', bar: true, tip: 'Cloud segment revenue in the latest quarter, $B', v: r => r.h.cloud_rev_q, fmt: v => aicB(v) },
  { k: 'gr', lab: 'Growth', kind: 'num', cls: 'num', bar: true, tip: 'Cloud revenue growth, year on year', v: r => r.h.growth, fmt: v => aicPct(v, 0) },
  { k: 'mg', lab: 'Margin', kind: 'text', tip: 'Cloud margin, as each company reports it', v: r => r.h.op_margin || null },
  { k: 'blg', lab: 'Backlog', kind: 'num', cls: 'num', bar: true, tip: 'Commercial backlog (RPO), $B', v: r => r.h.backlog, fmt: v => aicB(v) },
  { k: 'cq', lab: 'Capex, Q', kind: 'num', cls: 'num', bar: true, tip: 'Capital spending in the latest quarter, $B', v: r => r.h.capex_q, fmt: v => aicB(v) },
  { k: 'c26', lab: 'Capex 2026', kind: 'num', cls: 'num', bar: true, tip: 'Capital spending for 2026 (guided or run-rate), $B', v: r => r.h.capex_26, fmt: v => aicB(v) },
  { k: 'rpc', lab: 'Revenue per $ capex', kind: 'num', cls: 'num', bar: true, tip: 'Added yearly cloud revenue per dollar of capital spent', v: r => r.h.inc_rev_per_capex, fmt: v => (aicFin(v) ? `$${v.toFixed(2)}` : '—') },
  { k: 'st', lab: 'Stance', kind: 'text', cls: 'w', tip: 'What the company said about owning versus renting capacity (click a cell for all of it)', v: r => r.h.stance || null,
    cell: r => aicOneLine(r.h.stance, 'aic-cell1', 'span') || '—' },
];
function aicNeoMxHtml(D, me) {
  const p = D.prices_as_of ? `prices ${aicDate(D.prices_as_of)}` : '';
  return aicMxHtml('neo', 'The four neoclouds side by side', `money in $; per-MW figures in $M per MW of critical IT per year${p ? ' · ' + p : ''}`, AIC_NEO_COLS, aicRows(D), me);
}
function aicHypMxHtml(D, me) {
  return aicMxHtml('hyp', 'The hyperscalers', 'cloud figures from each company’s latest quarter, $B', AIC_HYP_COLS, aicHypRows(D), me);
}

/* ---------- market pictures: ladder, value chain, 1 MW at four prices, resale, SpaceX arithmetic ---------- */
function aicLadderHtml(D, key) {
  const L = aicArr(D.ladder).filter(x => x && aicFin(x.lo));
  if (!L.length) return '';
  const floor = aicObj(D.model).floor, tip = key ? `${AIC_SHORT[key] || aicSym(key)}’s own deal or price` : '';
  const E = aicEcon(AIC.D || D), pct = aicAsPct(E.wacc), isF = x => /^Cost floor/i.test(String(x.label || ''));   // the floor row: label follows the return wanted, hover = its build-up
  const rows = L.map(x => ({ k: aicX(isF(x) && AIC.as ? `Cost floor: new GB300 build earns ${pct}%` : x.label), s: aicX(x.note || ''), lo: x.lo, hi: x.hi, cls: aicFin(x.hi) && x.hi - x.lo > 1e-9 ? 'band' : 'pt', tag: x.tag,
    tip: isF(x) ? aicX(aicFloorTip(E)) : '', pre: isF(x),
    me: key && aicLadMe(key, String(x.label || '')) ? tip : '' }));
  return `<section class="aic-sec aic-ladder">${aicHead('The price ladder', 'what 1 MW of critical IT rents for a year, by who pays')}${aicLineRows(rows, { min: 60, guide: floor, meLab: key ? aicSym(key) : '', compact: true })}
    <p class="aic-note">The dashed line is the cost floor: the price at which a new GB300 build earns ${pct}%. Hover a row for its source; the floor’s row shows how it adds up.</p></section>`;
}
function aicValueChainHtml(D, key) {
  const C = aicArr(D.chain).filter(x => x && aicFin(x.lo));
  if (!C.length) return '';
  const nm = AIC_SHORT[key] || aicSym(key || ''), tip = key === 'META' ? `${nm} pays this as a tenant` : `where ${nm} earns`;
  const rows = C.map(x => ({ k: aicX(x.label), s: aicX(x.note || ''), lo: x.lo, hi: x.hi, cls: aicFin(x.hi) && x.hi - x.lo > 1e-9 ? 'band' : 'pt',
    me: key && aicChainMe(key, String(x.label || '')) ? tip : '' }));
  const mine = rows.some(r => r.me);
  return `<section class="aic-sec aic-vc">${aicHead(mine ? 'Where it sits in the value chain' : 'The value chain', 'who earns what on 1 GW of critical IT a year, $B · hover a row for the maths')}${aicLineRows(rows, { min: 10, step: 10, fmt: v => aicB(v), unit: '$B per GW-yr', meLab: key ? aicSym(key) : '', compact: true })}</section>`;
}
function aicUnitHtml(D) {                          // a P&L per MW at four rents: line items down, rents across
  const U = aicArr(D.unit).filter(x => x && aicFin(x.price));
  if (!U.length) return '';
  const A = aicObj(aicObj(D.model).A), lf = aicFin(A.life_hw) ? A.life_hw : 6, ls = aicFin(A.life_shell) ? A.life_shell : 20;   // the strip moves GPU life
  const m = v => `<td class="num${aicFin(v) && v < 0 ? ' dn' : ''}">${aicNum(v, 1)}</td>`;
  const mx = Math.max(1, ...U.map(u => (aicFin(u.margin) ? Math.abs(u.margin) : 0)));
  const mg = u => {
    if (!aicFin(u.margin)) return '<td class="num">—</td>';
    const w = Math.min(50, Math.abs(u.margin) / mx * 50);
    return `<td class="num aic-mgc${u.margin < 0 ? ' dn' : ''}"><span class="aic-dv aic-dvs"><i class="aic-dvz"></i><i class="aic-dvb ${u.margin < 0 ? 'neg' : 'pos'}" style="${u.margin < 0 ? 'right' : 'left'}:50%;width:${w.toFixed(1)}%"></i></span><b>${aicPct(u.margin, 0, false)}</b></td>`;
  };
  const same = k => U.every(u => aicFin(u[k]) && u[k] === U[0][k]);        // a line that is the same at every rent moves into the heading
  const fixed = [same('capex') ? `capex ${aicMw(U[0].capex)}` : '', same('opex') ? `opex ${aicMw(U[0].opex)} a year` : ''].filter(Boolean);
  const L = [
    ['$ per GPU-hour', 'The same rent per GPU-hour', u => `<td class="num">${aicFin(u.gpu_hr) ? '$' + u.gpu_hr.toFixed(2) : '—'}</td>`],
    !same('capex') && ['Capex', 'Build cost per MW', u => m(u.capex)],
    !same('opex') && ['Opex', 'Running costs per MW a year', u => m(u.opex)],
    ['EBITDA', 'Rent − running costs', u => m(u.ebitda)],
    ['Depreciation', `Hardware over ${aicAsYr(lf)}, shell over ${ls}`, u => m(u.dep)],
    ['EBIT', 'EBITDA − depreciation', u => m(u.ebit)],
    ['Interest', 'At 70% loan-to-value', u => m(u.interest)],
    ['Pre-tax', 'EBIT − interest', u => m(u.pretax), 1],
    ['Pre-tax margin', 'Pre-tax ÷ rent', mg, 1],
    ['Payback, yrs', `Years of EBITDA to repay the build; red = longer than the ${lf}-yr GPU life, so the GPUs are bought again first`, u => (aicFin(u.payback) && u.payback > lf
      ? `<td class="num dn" data-tip="Longer than the ${lf}-yr GPU life: the GPUs need buying again before the build has paid back">${aicNum(u.payback, 1)}</td>` : `<td class="num">${aicNum(u.payback, 1)}</td>`)],
    ['5-yr cover', 'Five years of EBITDA ÷ build cost', u => `<td class="num">${aicTimes(u.cover5)}</td>`],
  ].filter(Boolean);
  return `<section class="aic-sec aic-unit-s">${aicHead('1 MW for a year', `a new GB300 build${fixed.length ? ` (${fixed.join(', ')})` : ''} at four rents, $M per MW-yr`)}
    <div class="aic-scroll"><table class="aic-tbl aic-unit"><thead><tr><th data-tip="Rent per MW of critical IT a year">Rent per MW-yr →</th>${U.map(u => `<th class="num">${aicMw(u.price)}</th>`).join('')}</tr></thead>
    <tbody>${L.map(([lab, tip, f, b]) => `<tr${b ? ' class="aic-kr"' : ''}><td data-tip="${aicX(tip)}">${lab}</td>${U.map(f).join('')}</tr>`).join('')}</tbody></table></div>
    ${aicOneLine(AIC.as ? aicUnitNote(U, lf) : 'At the 2025 lease price (~$9.7M) a new build loses money before tax; at today’s 4–5 yr price (~$22M) it pays back in under 2½ years.', 'aic-note')}</section>`;
}
function aicResaleHtml(D) {
  const R = aicArr(D.resale).filter(x => x && aicFin(x.margin));
  if (!R.length) return '';
  const H = aicObj(D.hyper_text), pts = aicArr(H.points).filter(Boolean);
  const mx = Math.max(1, ...R.map(r => Math.abs(r.margin)));
  const dv = v => { const w = Math.min(50, Math.abs(v) / mx * 50); return `<span class="aic-dv"><i class="aic-dvz"></i><i class="aic-dvb ${v < 0 ? 'neg' : 'pos'}" style="${v < 0 ? 'right' : 'left'}:50%;width:${w.toFixed(1)}%"></i></span>`; };
  return `<section class="aic-sec aic-resale-s">${aicHead('Renting from a neocloud, reselling the hours', 'the hyperscaler’s gross margin, $M per MW-yr')}
    ${aicOneLine(H.headline, 'aic-cap')}
    <div class="aic-scroll"><table class="aic-tbl aic-resale"><thead><tr><th>The hyperscaler pays</th><th>It resells at</th><th class="num">Gross margin</th><th class="aic-dvh"></th></tr></thead>
    <tbody>${R.map(r => `<tr><td>${aicX(r.lease_label)} <b>${aicMw(r.lease)}</b></td><td>${aicX(r.resale_label)} <b>${aicMw(r.resale)}</b></td><td class="num ${r.margin < 0 ? 'dn' : 'up'}"><b>${aicPct(r.margin, 0)}</b></td><td>${dv(r.margin)}</td></tr>`).join('')}</tbody></table></div>
    ${pts.length ? aicFold('rs-how', 'How to read', `<ul class="aic-defs">${pts.map(p => `<li>${aicX(p)}</li>`).join('')}</ul>`) : ''}</section>`;
}
function aicMuskHtml(D) {
  const M = aicArr(D.musk).filter(x => x && aicFin(x.arr));
  if (!M.length) return '';
  const rows = M.map(x => ({ k: aicX(x.label), lo: x.arr, cls: 'pt', lab: aicB(x.arr) }));
  return aicLineRows(rows, { min: 100, step: 200, fmt: v => aicB(v), axis: t => aicB(t), unit: '$B a year' });
}
function aicSourcesHtml(key, src) {
  const S = aicArr(src).filter(x => Array.isArray(x) && aicSafeUrl(x[1]));
  const items = S.map(x => `<li><a href="${aicX(aicSafeUrl(x[1]))}" target="_blank" rel="noopener">${aicX(x[0])} ↗</a></li>`).join('');
  const key2 = AIC_TAGS.map(([t, d]) => `${aicTag(t)} ${aicX(d)}`).join(' · ');
  return aicFold('src-' + key, `Sources${S.length ? ` (${S.length})` : ''} <span class="aic-srcl">— company filings first; figures tagged R/G/P/E in the ledger</span>`,
    `${items ? `<ul class="aic-src">${items}</ul>` : ''}<p class="aic-note aic-key">${key2}</p>`, 'aic-srcf');
}

/* ---------- header line, verdict card, KPI cards, chip line ---------- */
function aicDlHtml(D, board) {                     // ⬇ Report · ⬇ Model (format, pages, size on hover) · Read the full analysis → [· the board links]
  const dl = aicObj(D && D.downloads);
  const items = aicArr(dl.items).filter(x => x && /^downloads\/[\w.-]+$/.test(String(x.href || '')));   // same-site files only
  const page = /^\/research\/[\w-]+\/$/.test(String(dl.page || '')) ? dl.page : '';
  const a = items.map(x => {
    const bits = [x.fmt, aicFin(x.pages) ? `${x.pages} pages` : '', x.note, x.size].filter(Boolean).map(String).join(', ');
    const name = String(x.href).slice(10);
    return `<a class="aic-dl-a" href="${aicX(x.href)}" download="${aicX(name)}"${bits ? ` data-tip="${aicX(bits)}"` : ''}>⬇ ${aicX(x.label || 'File')}${bits ? ` <span class="muted">${aicX(x.fmt || '')}</span>` : ''}</a>`;
  }).join('');
  /* on the company tab: the way to the industry-wide pages, the All companies board 'compute' (company.js opens it on a
     data-cvboard click); "Build 1 GW yourself →" also asks it for Unit economics at the calculator (aicClick: AIC.bwant) */
  const go = board ? '' : (typeof labPaint === 'function' ? '<a class="aic-dl-a aic-dl-page" href="#" data-cvboard="compute" data-aic-bsub="unit" data-aic-jump="lab" data-tip="The calculator, on All companies ▸ AI compute economics ▸ Unit economics">Build 1 GW yourself →</a>' : '')
    + `<a class="aic-dl-a aic-dl-page" href="#" data-cvboard="compute" data-tip="${aicX(AIC_BOARD_TIP)}">AI compute economics →</a>`;
  const more = (page ? `<a class="aic-dl-a aic-dl-page" href="${aicX(page)}">Read the full analysis →</a>` : '') + go;
  if (!a && !more) return '';
  return `<div class="aic-dl" role="group" aria-label="${board ? 'Report and model downloads' : 'Report and model downloads, and the AI compute economics board'}">${a}${more}</div>`;
}
function aicAsOfHtml(D) {
  const asof = [D.as_of ? `research ${aicDate(D.as_of)}` : '', D.prices_as_of ? `prices ${aicDate(D.prices_as_of)}` : ''].filter(Boolean).join(' · ');
  return asof ? `<span class="aic-asof">${asof}</span>` : '';
}
function aicTopHtml(D) {
  return `<div class="aic-top"><h3>AI compute</h3>${aicAsOfHtml(D)}${aicDlHtml(D)}</div>`;
}
/* o: {rank:{n, of}, role, chip, name, sub, line, kk, kv, ks, tone} — role in the chain on the left, its one number on the right */
function aicVerdictHtml(o) {
  const rank = o.rank ? `<span class="aic-rank" data-tip="Where the research ledger puts it among the ${o.rank.of} listed neoclouds, best set-up first. A research order, not advice"><b>${o.rank.n}</b><small>of ${o.rank.of}</small></span>` : '';
  const key = o.kv ? `<div class="aic-vkey"><span class="aic-vk">${aicX(o.kk)}</span><b class="aic-vv${o.tone ? ' ' + o.tone : ''}">${aicX(o.kv)}</b>${o.ks ? `<span class="aic-vs">${aicX(o.ks)}</span>` : ''}</div>` : '';
  return `<div class="aic-verdict">${rank}<div class="aic-vtxt"><div class="aic-vline"><span class="aic-role">${aicX(o.role)}</span>${o.chip || ''}<b>${aicX(o.name)}</b>${o.sub ? `<span class="muted">· ${aicX(o.sub)}</span>` : ''}</div>${aicOneLine(o.line, 'aic-hl')}</div>${key}</div>`;
}
function aicKpisHtml(cards) {                      // ≤ 8 cards: label, big number, one-line sub (the whole sub on hover);
  const C = aicArr(cards).filter(c => c && (c.txt ? String(c.txt).trim() : c.v != null && String(c.v) !== '' && String(c.v) !== '—')).slice(0, 8);   // a {k, txt} card carries a sentence with no number
  if (!C.length) return '';
  return `<div class="aic-tiles aic-kpis">${C.map(c => (c.txt
    ? `<div class="aic-tile aic-tile-t"><span class="aic-tk">${aicX(c.k)}</span><span class="aic-tt" data-tip="${aicX(c.txt)}">${aicX(c.txt)}</span></div>`
    : `<div class="aic-tile"${c.tip ? ` data-tip="${aicX(c.tip)}"` : ''}><span class="aic-tk">${aicX(c.k)}</span><b class="aic-tv${String(c.v).length > 11 ? ' aic-tv-s' : ''}">${aicX(c.v)}</b>${c.s ? `<span class="aic-ts" data-tip="${aicX(c.s)}">${aicX(c.s)}</span>` : ''}</div>`)).join('')}</div>`;
}
function aicNeoHead(key, D) {
  const co = aicObj(aicObj(D.companies)[key]), c = aicObj(co.calc), R = aicRows(D), me = R.find(r => r.s === key);
  const gap = aicFin(c.gap) ? c.gap : null;
  const cards = aicArr(co.tiles).filter(t => Array.isArray(t) && t.length >= 2).map(t => ({ k: t[0], v: t[1], s: t[2] }));
  if (aicFin(c.ev)) cards.push({ k: 'Enterprise value', v: aicB(c.ev), s: aicFin(c.ev_rr_rev) ? `${aicTimes(c.ev_rr_rev)} run-rate revenue` : 'market cap + debt − cash' });
  return aicVerdictHtml({
    rank: me ? { n: me.rank, of: R.length } : null, role: 'Neocloud', chip: aicChip(c.read, ''), name: co.name || key, sub: 'rents out GPU capacity by the MW', line: co.headline,
    kk: 'Price asks vs fleet delivers', kv: gap == null ? '—' : aicPct(gap * 100, 0), tone: c.read === 'Undemanding' ? 'good' : c.read === 'Demanding' ? 'bad' : '',
    ks: aicFin(c.implied_fleet) ? `implied ${aicMw(c.implied_fleet)} vs delivered ${aicMw(co.delivered_per_mw)} per MW-yr` : 'price feed missing today',
  }) + aicKpisHtml(cards);
}
function aicHypHead(key, D) {
  const h = aicObj(aicObj(D.hyper)[key]), L = aicObj(h.live), tenant = !aicFin(h.cloud_rev_q);
  const cover = aicFin(h.backlog) && aicFin(h.capex_26) && h.capex_26 > 0 ? h.backlog / h.capex_26 : null;
  const mg = String(h.op_margin || '').trim(), mm = /-?\d+(?:\.\d+)?%/.exec(mg);
  const cards = [
    aicFin(h.cloud_rev_q) && { k: 'Cloud revenue, Q', v: aicB(h.cloud_rev_q), s: aicFin(h.growth) ? `${aicPct(h.growth, 0)} year on year` : 'latest quarter' },
    mg && mg !== 'n/a' && { k: 'Cloud margin', v: mm ? mm[0] : mg, s: mm && mg !== mm[0] ? mg : 'as reported' },
    aicFin(h.backlog) && { k: 'Backlog', v: aicB(h.backlog), s: 'commercial backlog (RPO)' },
    aicFin(h.capex_q) && { k: 'Capex, Q', v: aicB(h.capex_q), s: 'latest quarter' },
    aicFin(h.inc_rev_per_capex) && { k: 'Revenue per $ capex', v: `$${h.inc_rev_per_capex.toFixed(2)}`, s: 'added yearly cloud revenue' },
    aicFin(L.fwd_pe) && { k: 'Fwd P/E', v: aicNum(L.fwd_pe, 1), s: aicFin(L.peg) ? `PEG ${aicNum(L.peg, 2)}` : 'TradingView' },
    aicFin(L.close) && { k: 'Price', v: aicPx(L.close), s: [aicFin(L.r_3m) ? `3M ${aicPct(L.r_3m)}` : '', aicFin(L.mcap_b) ? `mkt cap ${aicB(L.mcap_b)}` : ''].filter(Boolean).join(' · ') || 'last close' },
  ];
  return aicVerdictHtml({
    role: tenant ? 'Tenant' : 'Hyperscaler', name: h.name || key, line: h.stance,
    sub: tenant ? 'rents neocloud capacity for its own models; no cloud to resell' : 'builds its own capacity, rents more, resells GPU hours',
    kk: 'Capex 2026', kv: aicFin(h.capex_26) ? aicB(h.capex_26) : '',
    ks: cover ? `backlog ${aicB(h.backlog)} = ${cover.toFixed(1)}× it` : aicFin(h.capex_q) ? `${aicB(h.capex_q)} in the latest quarter` : '',
  }) + aicKpisHtml(cards);
}
function aicChipHead(key, D) {
  const n = aicObj(D.nvda), L = aicObj(n.live), mdl = aicObj(D.model), A = aicObj(mdl.A), g = aicObj(mdl.gpus_per_mw), cx = aicObj(aicObj(mdl.capex).GB300);
  const nv = aicArr(D.chain).find(x => x && /Nvidia/i.test(String(x.label || '')) && aicFin(x.lo));
  const life = aicFin(A.life_hw) && A.life_hw > 0 ? A.life_hw : 6;
  const per = nv ? nv.lo * life : cx.hw;
  const tot = ['hw', 'shell', 'other'].reduce((a, k) => a + (aicFin(cx[k]) ? cx[k] : 0), 0);
  const pts = aicArr(n.points).map(p => String(p || ''));
  const rest = pts.slice(2).filter(Boolean);                                     // the bullets with no number of their own
  const ls = aicArr(D.chain).find(x => x && /2026/.test(String(x.label || '')) && /lease/i.test(String(x.label || '')) && aicFin(x.lo));
  const cards = [
    aicFin(L.close) && { k: 'Price', v: aicPx(L.close), s: [aicFin(L.r_1m) ? `1M ${aicPct(L.r_1m)}` : '', aicFin(L.r_3m) ? `3M ${aicPct(L.r_3m)}` : ''].filter(Boolean).join(' · ') || 'last close' },
    aicFin(L.from_52w_high) && { k: 'From 52w high', v: aicPct(L.from_52w_high, 0), s: aicFin(L.mcap_b) ? `mkt cap ${aicB(L.mcap_b)}` : '' },
    aicFin(L.fwd_pe) && { k: 'Fwd P/E', v: aicNum(L.fwd_pe, 1), s: aicFin(L.peg) ? `PEG ${aicNum(L.peg, 2)}` : '' },
    aicFin(g.GB300) && { k: 'GPUs per MW', v: `~${g.GB300}`, s: `GB300, 2.1 kW each all-in${aicFin(g.VR) ? ` · ~${g.VR} Vera Rubin` : ''}`, tip: pts[0] },
    aicFin(cx.hw) && tot > 0 && { k: 'Hardware share', v: `~${Math.round(cx.hw / tot * 100)}%`, s: `of the ~${aicMw(tot)} it costs to bring 1 MW online`, tip: pts[1] },
    nv && { k: 'Its slice per GW-yr', v: aicB(nv.lo), s: `systems over ${life} yrs${ls ? `; a 2026 lease earns ${aicRange(ls.lo, ls.hi, v => aicB(v))}` : ''}`, tip: nv.note ? String(nv.note) : '' },
    ...rest.map(p => ({ k: /neocloud/i.test(p) ? 'Neoclouds' : 'Also', txt: p })),
  ];
  return aicVerdictHtml({
    role: 'Chip layer', name: 'Nvidia', sub: 'paid first, whoever rents the capacity', line: n.headline,
    kk: 'Systems per GW of critical IT', kv: aicFin(per) ? `~$${Math.round(per)}B` : '',
    ks: nv ? `paid up front · ${aicB(nv.lo)} a year over ${life} yrs` : 'paid up front',
  }) + aicKpisHtml(cards);
}
function aicBoardSubs(D) {                          // the AI compute economics board's pages this build can fill, in chip order
  const out = [];
  if (aicArr(D.ladder).length || aicArr(D.unit).length || aicArr(D.musk).length || typeof labPaint === 'function') out.push('unit');
  if (aicArr(aicObj(D.gpu_prices).rows).length && typeof labGpuHtml === 'function') out.push('gpu');
  if ((aicArr(aicObj(D.hyper_capex).capex).length && typeof labHyperHtml === 'function') || aicArr(D.resale).length) out.push('pay');
  return out;
}
function aicBoardNavHtml(D, subs, sub) {            // the board's own small chip line (company.js draws the board chips above it)
  const n = { gpu: aicArr(aicObj(D.gpu_prices).rows).length, pay: aicArr(aicObj(D.hyper_capex).capex).length };
  return `<div class="aic-subnav" role="tablist" aria-label="AI compute economics pages">${AIC_BSUBS.filter(s => subs.includes(s[0])).map(([id, lab]) =>
    `<button type="button" role="tab" class="cv-chip cv-chip-sm${id === sub ? ' on' : ''}" aria-selected="${id === sub}" aria-controls="aic-bpage" data-aic-bsub="${id}" data-tip="${aicX(AIC_BSUB_TIP[id])}">${aicX(lab)}${n[id] ? `<span class="n">${aicX(n[id])}</span>` : ''}</button>`).join('')}</div>`;
}

/* ---------- sub-pages ---------- */
function aicNeoCo(key, D) {                        // This company, a neocloud: price line | value chain · tenants (SpaceX) · quarter | case · peers · sources
  const co = aicObj(aicObj(D.companies)[key]);
  return aicAsmHtml(D, false) + aicTwo(aicLineHtml(key, co, D), aicValueChainHtml(D, key)) + aicTry(() => aicTenantsHtml(key, co), '') + aicTwo(aicChainHtml(co), aicCaseHtml(co)) + aicNeoMxHtml(D, key) + aicSourcesHtml(key, co.sources);
}
function aicHypCo(key, D) {                        // This company, a hyperscaler: value chain | the neoclouds it can rent · peers · sources
  return aicTwo(aicValueChainHtml(D, key), aicNeoLinksHtml(D, null, 'the capacity a hyperscaler can rent; open one for its page')) + aicHypMxHtml(D, key) + aicSourcesHtml(key, D.hyper_sources);
}
function aicChipCo(key, D) {                       // This company, Nvidia: value chain | its closest customers · sources
  return aicTwo(aicValueChainHtml(D, key), aicNeoLinksHtml(D, null, 'its closest customers; open one for its page')) + aicSourcesHtml(key, D.hyper_sources);
}
function aicUnitTop(key, D) {                       // the strip, the floor's build-up, then ladder | 1 MW at four rents (repainted alone when the calculator moves)
  const two = aicTwo(aicLadderHtml(D, key), aicUnitHtml(D));
  return two ? aicAsmHtml(D, true) + two : '';
}
function aicMuskFoldHtml(D) {
  const musk = aicMuskHtml(D);
  return musk ? aicFold('musk', 'SpaceX’s revenue arithmetic <span class="cv-more-s">— yearly revenue from 13 GW at different rental prices, $B</span>', musk, 'aic-maths') : '';
}
function aicUnitPage(key, D) {                     // ladder | 1 MW at four rents, then the calculator (compute_lab.js paints #aic-lab)
  const lab = typeof labPaint === 'function' ? '<section class="aic-sec aic-lab" id="aic-lab"></section>' : '';
  const top = aicUnitTop(key, D), musk = aicMuskFoldHtml(D);
  const out = (top ? `<div id="aic-asm-top">${top}</div>` : '') + lab + (musk ? `<div id="aic-asm-musk">${musk}</div>` : '');
  return out || '<p class="cv-note">The unit economics are not in this build.</p>';
}
function aicGpuPage(key, D) {
  const per = aicObj(aicObj(D.model).gpus_per_mw).GB300;
  const g = typeof labGpuHtml === 'function' ? aicTry(() => labGpuHtml(D.gpu_prices, { perMw: aicFin(per) ? per : 476 }), '') : '';
  return g ? `<section class="aic-sec aic-gpu">${g}</section>` : '<p class="cv-note">GPU prices are not in this build.</p>';
}
function aicPayPage(key, D) {
  const hc = typeof labHyperHtml === 'function' ? aicTry(() => labHyperHtml(D.hyper_capex, { me: AIC_CAPEX_CO[key] || '' }), '') : '';
  const out = (hc ? `<section class="aic-sec aic-pay">${hc}</section>` : '') + aicResaleHtml(D);
  return out || '<p class="cv-note">The hyperscaler capex and backlog are not in this build.</p>';
}
function aicNeoLinksHtml(D, me, sub) {
  const R = aicRows(D);
  if (!R.length) return '';
  return `<section class="aic-sec aic-nlinks">${aicHead('The four listed neoclouds', sub || 'open one for its page')}<div class="aic-links">${R.map(r => {
    const inner = `<span class="aic-rk">${r.rank}</span><b>${aicX(aicSym(r.s))}</b><span class="aic-lk-n">${aicX(r.co.name || '')}</span>${aicChip(r.c.read, aicFin(r.c.gap) ? aicPct(r.c.gap * 100, 0) : '')}<span class="aic-lk-s">implied ${aicMw(r.c.implied_fleet)} vs delivered ${aicMw(r.co.delivered_per_mw)} per MW-yr</span>`;
    return r.s === me ? `<span class="aic-lk me">${inner}</span>` : `<a class="aic-lk" data-cvgo="${aicX(r.s)}">${inner}</a>`;
  }).join('')}</div></section>`;
}
function aicNoneHtml(sym) {
  const links = AIC_COVERED.map(s => aicCoLink(s, `<b>${aicX(aicSym(s))}</b>`)).join(' ');
  return `<h3>AI compute</h3><p class="cv-note aic-none">${sym ? `<b>${aicX(aicSym(sym))}</b> is not on the AI compute page. ` : ''}It covers the four listed neoclouds, the five hyperscalers and Nvidia: <span class="aic-cos">${links}</span></p>`
    + '<p class="cv-note aic-none">What 1 MW rents for, GPU prices and who pays are the same for every company: <a href="#" data-cvboard="compute">All companies ▸ AI compute economics →</a></p>';
}
function aicPageHtml(sym, D) {
  if (!D) return '<h3>AI compute</h3><p class="cv-note">The AI compute data (compute.json) could not be loaded — try again in a moment.</p>';
  const key = aicKey(sym);
  if (!key) return aicNoneHtml(sym);
  const kind = AIC_NEOS.includes(key) && aicObj(D.companies)[key] ? 'neo' : AIC_HYPERS.includes(key) && aicObj(D.hyper)[key] ? 'hyp' : key === 'NVDA' && D.nvda ? 'chip' : '';
  if (!kind) return aicNoneHtml(sym);
  const head = kind === 'neo' ? aicNeoHead(key, D) : kind === 'hyp' ? aicHypHead(key, D) : aicChipHead(key, D);
  const page = kind === 'neo' ? aicNeoCo(key, D) : kind === 'hyp' ? aicHypCo(key, D) : aicChipCo(key, D);   // this company only: the industry pages are the 'compute' board
  return `<div class="aic-body" data-aic-key="${aicX(key)}" data-aic-page="co">${aicTopHtml(D)}${aicAsNoteHtml()}${head}<div class="aic-page" id="aic-page">${page}</div></div>`;
}
/* the AI compute economics board (All companies): its own small chip line with the as-of dates and downloads on the same
   line, then the page. S = the open company's row or null; a covered company keeps its own deals tinted on the price
   ladder and its capex row on Who pays, as the sub-pages did on its AI compute tab */
function aicBoardSub(D, want) {
  const subs = aicBoardSubs(D);
  return { subs, sub: subs.includes(want) ? want : subs[0] || '' };
}
function aicBoardHtml(S, D, want) {
  if (!D) return '<p class="cv-note">The AI compute data (compute.json) could not be loaded — try again in a moment.</p>';
  const { subs, sub } = aicBoardSub(D, want);
  if (!sub) return '<p class="cv-note">The AI compute economics are not in this build.</p>';
  const key = S && S.symbol ? aicKey(S.symbol) : null;
  const page = sub === 'gpu' ? aicGpuPage(key, D) : sub === 'pay' ? aicPayPage(key, D) : aicUnitPage(key, D);
  const nav = subs.length > 1 ? aicBoardNavHtml(D, subs, sub) : '';
  return `<div class="aic-board" data-aic-bkey="${aicX(key || '')}" data-aic-bpage="${sub}"><div class="aic-btop">${nav}${aicAsOfHtml(D)}${aicDlHtml(D, true)}</div>`
    + `<div class="aic-page aic-bpage" id="aic-bpage"${nav ? ' role="tabpanel"' : ''}>${page}</div></div>`;
}

/* ---------- paint, hooks, events ---------- */
function aicVisible(box) {
  if (typeof CV === 'object' && CV && typeof CV.sec === 'string') return CV.sec === 'compute';
  return !!(box && box.offsetParent !== null);
}
function aicBtn(S) {                               // the sub-tab button shows only for the companies the page covers
  if (typeof document === 'undefined' || !document.querySelectorAll) return;
  const on = !!(S && aicKey(S.symbol));
  document.querySelectorAll('.cv-subnav [data-cvsec="compute"]').forEach(b => { b.hidden = !on; b.classList.toggle('aic-on', on); });
}
function aicPaint() {
  const box = document.getElementById('cv-aic'), S = AIC.S;
  if (!box || !S) return;
  aicBind(box);
  if (box.dataset.aicSym !== S.symbol) Object.values(AIC.mx).forEach(C => { C.menu = null; });   // a new company: no column menu left open
  box.innerHTML = aicPageHtml(S.symbol, aicDx(AIC.D));
  box.dataset.aicSym = S.symbol;
  box.dataset.aicStamp = aicAsKey();
}
function aicRender(S) {
  if (!S) return;
  AIC.S = S;
  aicBtn(S);
  const box = typeof document !== 'undefined' ? document.getElementById('cv-aic') : null;
  if (!box || !aicVisible(box)) return;           // nothing is fetched until the AI compute tab shows (aicRedraw paints then)
  if (box.dataset.aicSym === S.symbol && box.dataset.aicStamp === aicAsKey() && box.querySelector('.aic-body, .aic-none')) return;   // already painted for this company
  if (AIC.D === null) AIC.P = null;                // the last load failed: try again
  const tok = ++AIC.tok;
  if (AIC.D === undefined) box.innerHTML = '<h3>AI compute</h3><div class="cv-skel">Loading the compute economics…</div>';
  aicLoad().then(() => { if (tok !== AIC.tok) return; aicBtn(AIC.S); aicTry(aicPaint); });
}
function aicRedraw() {
  if (!AIC.S) return;
  const box = document.getElementById('cv-aic');
  if (!box || box.offsetParent === null) return;  // pane hidden: drawn when shown (cvShowPane calls this again)
  if (box.dataset.aicSym !== AIC.S.symbol || box.dataset.aicStamp !== aicAsKey() || !box.querySelector('.aic-body, .aic-none')) { aicRender(AIC.S); return; }
  Object.keys(AIC.mx).forEach(id => { if (AIC.mx[id].menu) aicPlace(id); });
}
function aicMxBuild(id) {
  const D = aicDx(AIC.D), key = AIC.S && aicKey(AIC.S.symbol);
  if (!D || !key) return '';
  return id === 'neo' ? aicNeoMxHtml(D, key) : aicHypMxHtml(D, key);
}
function aicMxRepaint(id, focusSel) {
  const el = document.getElementById('aic-mx-' + id);
  if (!el) return;
  const html = aicTry(() => aicMxBuild(id), '');
  if (!html) return;
  const sc0 = el.querySelector('.aic-scroll'), sl = sc0 ? sc0.scrollLeft : 0;   // keep the table's sideways scroll
  el.outerHTML = html;
  const sc1 = document.querySelector(`#aic-mx-${id} .aic-scroll`);
  if (sc1 && sl) sc1.scrollLeft = sl;
  if (AIC.mx[id] && AIC.mx[id].menu) aicPlace(id);
  if (focusSel) { const f = document.querySelector(`#aic-mx-${id} ${focusSel}`); if (f && f.focus) f.focus({ preventScroll: true }); }
}
function aicPlace(id) {                            // the column menu hangs under its header, inside the card, never off-screen
  const card = document.getElementById('aic-mx-' + id), m = document.getElementById('aic-cm-' + id), C = AIC.mx[id];
  if (!card || !m || !C || !C.menu) return;
  const btn = card.querySelector(`[data-aic-cm="${id}:${C.menu}"]`);
  if (!btn) return;
  const cr = card.getBoundingClientRect(), br = btn.getBoundingClientRect(), w = m.offsetWidth || 260;
  m.style.top = `${Math.round(br.bottom - cr.top + 4)}px`;
  m.style.left = `${Math.round(Math.max(0, Math.min(br.left - cr.left, cr.width - w)))}px`;
}
function aicClick(e) {
  const t = e.target && e.target.closest ? e.target : null;
  if (!t) return;
  if (aicAsClick(t, () => aicTry(aicPaint), document.getElementById('cv-aic'))) return;   // an assumptions chip
  const bd = t.closest('[data-cvboard]');          // a link to the AI compute economics board: company.js opens it (the click goes on up);
  if (bd) { AIC.bwant = bd.dataset.aicBsub ? { sub: bd.dataset.aicBsub, jump: bd.dataset.aicJump || '' } : null; return; }   // Build 1 GW → Unit economics, at the calculator
  const one = t.closest('.aic-1l');
  if (one && !t.closest('a, button, input, label, select')) { one.classList.toggle('open'); return; }   // a one-line text opens in place
  const row = t.closest('[data-aic-row]');
  if (row && !t.closest('a, button, input, label, select')) { if (typeof cvGo === 'function') cvGo(row.dataset.aicRow); return; }
  const el = t.closest('[data-aic-cm], [data-aic-cmx], [data-aic-sort], [data-aic-num], [data-aic-unf], [data-aic-unsort]');
  if (!el) return;
  const d = el.dataset;
  if (d.aicCm) { const [id, k] = d.aicCm.split(':'), C = aicMxState(id); C.menu = C.menu === k ? null : k; aicMxRepaint(id, C.menu ? '.aic-cm-x' : `[data-aic-cm="${id}:${k}"]`); return; }
  if (d.aicCmx) { const id = d.aicCmx, C = aicMxState(id), k = C.menu; C.menu = null; aicMxRepaint(id, k ? `[data-aic-cm="${id}:${k}"]` : null); return; }
  if (d.aicSort) { const [id, dir] = d.aicSort.split(':'), C = aicMxState(id); C.sort = C.menu; C.sd = dir === 'asc' ? 1 : -1; aicMxSave(); aicMxRepaint(id, `[data-aic-sort="${id}:${dir}"]`); return; }
  if (d.aicNum) { const [id, k, v] = d.aicNum.split(':'), C = aicMxState(id); if (v === 'all') delete C.f[k]; else C.f[k] = v; aicMxSave(); aicMxRepaint(id, `[data-aic-num="${id}:${k}:${v}"]`); return; }
  if (d.aicUnsort) { const C = aicMxState(d.aicUnsort); C.sort = null; aicMxSave(); aicMxRepaint(d.aicUnsort); return; }
  if (d.aicUnf) { const [id, k] = d.aicUnf.split(':'), C = aicMxState(id); if (k === '*') C.f = {}; else delete C.f[k]; aicMxSave(); aicMxRepaint(id); }
}
function aicChange(e) {
  const t = e.target;
  if (!t || !t.dataset || !t.dataset.aicTick) return;
  const [id, k] = t.dataset.aicTick.split(':'), C = aicMxState(id), s = new Set(Array.isArray(C.f[k]) ? C.f[k] : []);
  if (t.checked) s.add(t.value); else s.delete(t.value);
  if (s.size) C.f[k] = [...s]; else delete C.f[k];
  aicMxSave();
  aicMxRepaint(id, `[data-aic-tick="${id}:${k}"][value="${typeof CSS !== 'undefined' && CSS.escape ? CSS.escape(t.value) : t.value}"]`);
}
function aicInput(e) {
  const t = e.target;
  if (!t || !t.dataset || !t.dataset.aicQ) return;
  clearTimeout(AIC._qT);
  AIC._qT = setTimeout(() => {
    const [id, k] = t.dataset.aicQ.split(':'), C = aicMxState(id), q = t.value.trim();
    if (q) C.f[k] = { q }; else delete C.f[k];
    aicMxSave();
    aicMxRepaint(id, `[data-aic-q="${id}:${k}"]`);
    const f = document.querySelector(`#aic-mx-${id} [data-aic-q="${id}:${k}"]`);
    if (f && f.setSelectionRange) { const n = f.value.length; f.setSelectionRange(n, n); }
  }, 220);
}
function aicKeydown(e) {                              // Enter / Space opens a one-line text; ← → move along the board's chip line
  const t = e.target;
  if (!t || !t.classList) return;
  if ((e.key === 'Enter' || e.key === ' ') && t.classList.contains('aic-1l')) { e.preventDefault(); t.classList.toggle('open'); return; }
  if ((e.key === 'ArrowRight' || e.key === 'ArrowLeft') && t.dataset && t.dataset.aicBsub && t.parentElement) {
    const bs = [...t.parentElement.querySelectorAll('[data-aic-bsub]')], i = bs.indexOf(t), n = bs[(i + (e.key === 'ArrowRight' ? 1 : bs.length - 1)) % bs.length];
    if (n && n !== t) { e.preventDefault(); aicBoardGo(n.dataset.aicBsub); }
  }
}
function aicFoldToggle(e) {                           // remember which folds are open across repaints
  const d = e.target;
  if (!d || !d.dataset || !d.dataset.aicFold) return;
  if (d.open) AIC.open.add(d.dataset.aicFold); else AIC.open.delete(d.dataset.aicFold);
}
function aicBind(box) {
  if (!box || box.dataset.aicBound) return;
  box.dataset.aicBound = '1';
  box.addEventListener('click', aicClick);
  box.addEventListener('change', aicChange);
  box.addEventListener('input', aicInput);
  box.addEventListener('keydown', aicKeydown);
  box.addEventListener('toggle', aicFoldToggle, true);
}

/* ---------- the AI compute economics board: paint, events, the CV_BOARDS entry ---------- */
function aicJump(t) {                                 // bring a block to the top of the company page, under its sticky header
  if (!t || typeof document === 'undefined') return;  // (getBoundingClientRect lays the new page out first: no frame to wait for)
  const host = document.getElementById('company-view');
  if (!host || !host.contains(t)) { if (t.scrollIntoView) t.scrollIntoView({ behavior: 'smooth', block: 'start' }); return; }
  const top = host.querySelector('.cv-top'), y = t.getBoundingClientRect().top - host.getBoundingClientRect().top + host.scrollTop - (top ? top.offsetHeight : 0) - 8;
  if (host.scrollTo) host.scrollTo({ top: Math.max(0, y), behavior: 'smooth' }); else host.scrollTop = Math.max(0, y);
}
function aicBoardPaint() {                            // the page asked for (AIC.bwant), else the last one, else the first
  const el = AIC.bel, D = AIC.D;
  if (!el) return;
  const want = AIC.bwant;
  AIC.bwant = null;
  const sub = D ? aicBoardSub(D, (want && want.sub) || AIC.bsub || aicLsGet(AIC_LS_B) || '').sub : '';
  if (sub) { AIC.bsub = sub; if (want && want.sub === sub) aicLsSet(AIC_LS_B, sub); }
  el.innerHTML = aicBoardHtml(AIC.bS, aicDx(D), sub);   // the calculator below keeps compute.json as built
  if (el.dataset) el.dataset.aicStamp = aicAsKey();
  const lab = el.querySelector ? el.querySelector('#aic-lab') : null;
  if (lab && typeof labPaint === 'function') aicTry(() => labPaint(lab, D));   // Unit economics: the Build 1 GW calculator (compute_lab.js)
  if (lab && want && want.jump === 'lab') aicTry(() => aicJump(lab));
}
function aicBoardGo(id, jump) {                       // a board chip: repaint on that page, keep the chip line in view
  if (!AIC_BSUBS.some(s => s[0] === id) || !AIC.bel) return;
  AIC.bwant = { sub: id, jump: jump || '' };
  aicTry(aicBoardPaint);
  const el = AIC.bel, nav = el.querySelector ? el.querySelector('.aic-subnav') : null;
  const host = typeof document !== 'undefined' ? document.getElementById('company-view') : null;
  if (host && nav && host.contains(nav)) {
    const top = host.querySelector('.cv-top'), y = nav.getBoundingClientRect().top - host.getBoundingClientRect().top + host.scrollTop - (top ? top.offsetHeight : 0) - 8;
    if (host.scrollTop > y) host.scrollTop = Math.max(0, y);
  }
  const b = nav && nav.querySelector(`[data-aic-bsub="${id}"]`);
  if (b && b.focus && jump !== 'lab') b.focus({ preventScroll: true });
}
function aicBoardClick(e) {
  const t = e.target && e.target.closest ? e.target : null;
  if (!t) return;
  if (aicAsClick(t, () => aicTry(aicBoardPaint), AIC.bel)) { e.preventDefault(); return; }   // an assumptions chip
  if (t.closest('#aic-lab [data-lab-cx], #aic-lab [data-lab-reset]')) aicAsLabSoon();     // a calculator preset: the strip follows
  const b = t.closest('[data-aic-bsub]');
  if (b) { e.preventDefault(); aicBoardGo(b.dataset.aicBsub, b.dataset.aicJump); return; }
  const one = t.closest('.aic-1l');
  if (one && !t.closest('a, button, input, label, select')) { one.classList.toggle('open'); return; }   // a one-line text opens in place
  const go = t.closest('[data-cvgo]');
  if (go && typeof cvGo === 'function' && typeof CV === 'object' && CV) {    // a company on the board: its AI compute page when covered (as on
    e.preventDefault(); e.stopPropagation();                                 // the old sub-pages), else its Overview
    const sym = go.dataset.cvgo, sec = aicKey(sym) ? 'compute' : 'overview';
    if (CV.S && CV.S.symbol === sym && typeof cvSetSec === 'function') { cvSetSec(sec); return; }
    CV.sec = sec;                                                            // cvGo writes the new entry's hash from CV.sec
    cvGo(sym);
  }
}
function aicBoardBind(el) {
  if (!el || !el.addEventListener || (el.dataset && el.dataset.aicBound)) return;
  if (el.dataset) el.dataset.aicBound = '1';
  el.addEventListener('click', aicBoardClick);
  el.addEventListener('change', aicAsLabEv);          // the calculator's GPU life and Capex per GW: the strip follows
  el.addEventListener('input', aicAsLabEv);
  el.addEventListener('keydown', aicKeydown);
  el.addEventListener('toggle', aicFoldToggle, true);
}
function aicBoardRender(el, S) {                      // CV_BOARDS render: company.js hands an empty div and the open company (or null)
  if (!el) return;
  AIC.bel = el;
  AIC.bS = S || null;
  aicBoardBind(el);
  if (AIC.D) { aicTry(aicBoardPaint); return; }
  if (AIC.D === null) AIC.P = null;                   // the last load failed: try again
  const tok = ++AIC.btok;
  el.innerHTML = '<div class="cv-skel">Loading the compute economics…</div>';
  aicTry(() => aicLoad().then(() => { if (tok === AIC.btok && AIC.bel === el) aicTry(aicBoardPaint); }));
}
function aicBoardRedraw() {                           // CV_BOARDS redraw, each time the board shows: nothing to re-measure (the
  const el = AIC.bel;                                 // bars are % widths), but a board already painted still honours a
  if (!el || el.isConnected === false) return;        // "Build 1 GW yourself →" click: Unit economics, at the calculator
  if (AIC.D && (AIC.bwant || (el.dataset && el.dataset.aicStamp !== aicAsKey()))) aicTry(aicBoardPaint);   // or it was painted at other assumptions
}
if (typeof document !== 'undefined' && document.addEventListener) {
  document.addEventListener('keydown', e => {      // Esc closes an open column menu before the company page's own Esc (Back)
    if (e.key !== 'Escape') return;
    const id = Object.keys(AIC.mx).find(k => AIC.mx[k].menu && document.getElementById('aic-cm-' + k));
    if (!id) return;
    e.stopPropagation(); e.preventDefault();
    const k = AIC.mx[id].menu; AIC.mx[id].menu = null; aicMxRepaint(id, `[data-aic-cm="${id}:${k}"]`);
  }, true);
  document.addEventListener('click', e => {        // a click outside the open menu closes it
    const tgt = e.target;
    Object.keys(AIC.mx).forEach(id => {
      const C = AIC.mx[id], m = document.getElementById('aic-cm-' + id);
      if (!C.menu || !m || m.contains(tgt) || (tgt && tgt.closest && tgt.closest(`[data-aic-cm^="${id}:"]`))) return;
      C.menu = null; aicMxRepaint(id);
    });
  }, true);
}
if (typeof window !== 'undefined' && window.addEventListener) window.addEventListener('resize', () => { clearTimeout(AIC._rz); AIC._rz = setTimeout(() => aicTry(aicRedraw), 140); });
if (typeof window !== 'undefined') {                 // All companies ▸ AI compute economics (company.js draws the board chips, calls render / redraw)
  window.CV_BOARDS = window.CV_BOARDS || [];
  if (!window.CV_BOARDS.some(b => b && b.id === 'compute')) {
    window.CV_BOARDS.push({ id: 'compute', label: 'AI compute economics', order: 60, render: aicBoardRender, redraw: aicBoardRedraw });
  }
}
