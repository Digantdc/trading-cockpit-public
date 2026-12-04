/* company_ai.js — Competitor Analysis ▸ AI MODELS sub-tab + two All companies boards (2026-11-30, brief
   state/briefs/ai-models-tab.md; board contract state/briefs/cv-revamp.md).
   Owner: "understanding for the past, current and future token prices; how much prices are falling with new models; how
   much more compute you get in all plans — add this in the respective companies; OpenAI (private) for comparison".
   Data: web/data/labs.json, built nightly by pipeline/build_labs.py from the research export state/labs/labs.json (list
   prices, plans, Artificial Analysis capability rows, the outlook bands, lab economics; every figure tagged R reported ·
   P press · E our arithmetic) + live market caps from rotation.json. Fetched only when this tab or one of its boards shows.
   Hooks in company.js: CV_SECS ['ai','AI models'] · pane #cv-aim · aimRender(S) in cvSecEarly on every company open (it
   unhides the sub-tab button only for the labs' listed parents: ANT GOOGL GOOG META SPCX MSFT AMZN BABA 9988.HK 2513.HK
   0100.HK, and paints only when the tab shows) · aimRedraw() in cvShowPane. Hidden on the public site until AIM_LIVE flips
   to true; preview with #…&dev=1 (sticky for the visit) or localStorage cv.dev=1.
   The page: a verdict line + six tiles (flagship price now · vs the previous flagship · cheapest live model · frontier
   trend %/yr · capability per $ rank · best plan value), then one chip line (hash &apg=<id>, remembered per viewer):
     Prices — the "two curves" headline (each price-setter's best model, blended, step, vs the price of a FIXED capability,
       outlook.fixed_capability bands), this lab's step chart per tier (blended | input | output, cuts annotated),
       like-for-like now vs 1-3 years ago, the lineup matrix, dated price events;
     Plans — ladder (price vs the official usage multiple, linear-pricing line), API value per $1 of plan, more / less
       compute for the same price (dated), limits;
     Capability per $ — AA score vs blended price or cost per task (log), this lab accented, open weights hollow, the
       frontier line; the frontier vs open-weight gap;
     Lab economics — peer matrix (this lab first), every cell tagged R/P/E; usage share;
     Outlook — to 2030: this lab's tiers + the best-model and fixed-capability bands, spend per task, the decline studies,
       hardware roadmap claims, token demand; "what it means for this company" on tap.
   Pictures first: every sentence is kept but sits behind a tap (.aim-tap > .aim-x), or all at once with Text ▸ On.
   Boards (window.CV_BOARDS, never on a company tab): Token prices (order 80: the two curves, every lab's frontier
   history, decline by lab, every live model with a ▾ sort + filter menu on each column) · AI plans (order 85: every plan
   with price, multiple, API value, value per $; dated plan events). A row opens the lab's listed parent on this tab.
   No fair values, targets or upside: list prices, the labs' own statements and our tagged arithmetic only. */
'use strict';

const AIM_LIVE = true;   // 2026-11-30: verified by the main session (dev preview, 5 pages + 2 boards, console clean)
const AIM = {
  P: null, D: undefined, S: null, tok: 0, pg: null, metric: 'blend', capx: 'blend', txt: null, dev: false,
  mx: {}, mxc: {}, more: {}, open: new Set(), charts: {}, ns: 'p', cid: 0, brd: {}, boot: '', _qT: 0, _rz: 0,
};
const AIM_COVERED = ['ANT', 'GOOGL', 'GOOG', 'META', 'SPCX', 'MSFT', 'AMZN', 'BABA', '9988.HK', '2513.HK', '0100.HK'];   // = labs.json covered (tests guard it)
const AIM_LAB_OF = { ANT: 'anthropic', GOOGL: 'google', GOOG: 'google', META: 'meta', SPCX: 'spacexai', MSFT: 'openai', AMZN: 'anthropic',
  BABA: 'alibaba', '9988.HK': 'alibaba', '2513.HK': 'zhipu', '0100.HK': 'minimax' };
const AIM_PAGES = [['prices', 'Prices'], ['plans', 'Plans'], ['cap', 'Capability per $'], ['econ', 'Lab economics'], ['outlook', 'Outlook']];
const AIM_PG_IDS = AIM_PAGES.map(p => p[0]);
const AIM_TIERS = [['premium', 'Premium'], ['frontier', 'Frontier'], ['workhorse', 'Workhorse'], ['small', 'Small']];
const AIM_TIER_LAB = { premium: 'Premium', frontier: 'Frontier', workhorse: 'Workhorse', small: 'Small' };
const AIM_TIER_COL = { premium: 'var(--seg-brd)', frontier: 'var(--accent)', workhorse: 'var(--seg-ret)', small: 'var(--seg-qua)' };
const AIM_COL = { anthropic: 'var(--seg-qua)', openai: 'var(--seg-ret)', google: 'var(--seg-crv)', meta: 'var(--seg-val)', spacexai: 'var(--seg-rate)',
  deepseek: 'var(--seg-brd)', alibaba: 'var(--seg-eco)', moonshot: 'var(--seg-grw)', zhipu: 'var(--cvc-violet, #6d4fe0)', minimax: 'var(--seg-mkt)' };
const AIM_ORANGE = 'var(--cvc-orange, #d9701a)';   // reference lines (fixed capability, the cost frontier, linear pricing): a fixed hue in every skin
const AIM_PEERS = ['anthropic', 'openai', 'spacexai', 'google', 'meta', 'zhipu', 'minimax', 'deepseek', 'moonshot'];
const AIM_LAB_ORDER = AIM_PEERS.concat(['alibaba']);
const AIM_REF_LABS = ['anthropic', 'openai', 'google'];   // the price-setters on the two-curves chart
const AIM_ALIAS = { 'z.ai': 'zhipu', xai: 'spacexai', qwen: 'alibaba', kimi: 'moonshot' };
const AIM_TAGS = { R: 'Reported: the lab’s own price page, filing or statement', P: 'Press report, or a counterparty’s filing', E: 'Estimate: our arithmetic on published figures', G: 'Company guidance' };
const AIM_MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const AIM_LS = 'aim.mx.v1', AIM_LS_PG = 'aim.pg.v1', AIM_LS_TXT = 'aim.txt.v1';
const AIM_ROWS = 40;                                // a board matrix shows this many rows before "Show all"
const AIM_PRICE_BINS = [['under $0.10', 0, 0.1], ['$0.10–$0.99', 0.1, 1], ['$1–$9.99', 1, 10], ['$10 and up', 10, Infinity]];

/* ---------- helpers ---------- */
const aimX = s => (s == null ? '' : String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])));
const aimFin = v => typeof v === 'number' && isFinite(v);
const aimArr = x => (Array.isArray(x) ? x : []);
const aimObj = x => (x && typeof x === 'object' && !Array.isArray(x) ? x : {});
const aimSym = s => (typeof dispSym === 'function' ? dispSym(s) : s);
const aimF = v => (aimFin(v) ? v.toFixed(1) : '0');
function aimTry(fn, dflt) { try { const v = fn(); return v === undefined ? dflt : v; } catch (e) { console.error('AI models tab', e); return dflt; } }
function aimLsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
function aimLsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* storage blocked: lasts for this visit */ } }
function aimUsd(v) {                                 // $ per 1M tokens: $263 · $16.4 · $1.50 · $0.30 · $0.0006
  if (!aimFin(v)) return '—';
  const a = Math.abs(v);
  let s;
  if (a >= 100) s = a.toFixed(0);
  else if (a >= 10) s = String(Math.round(a * 10) / 10);
  else if (a >= 1) s = a.toFixed(2).replace(/\.00$/, '');
  else if (a >= 0.01) s = a.toFixed(3).replace(/(\.\d\d)0$/, '$1');
  else if (a >= 0.0001) s = String(Number(a.toPrecision(2)));
  else return a === 0 ? '$0' : '<$0.0001';
  return (v < 0 ? '−' : '') + '$' + s;
}
const aimInOut = (i, o) => `${aimUsd(i)} / ${aimUsd(o)}`;
const aimTask = v => (aimFin(v) ? `$${v < 10 ? v.toFixed(2) : v.toFixed(1)}` : '—');           // cost per task, $
function aimPct(v, d) {
  if (!aimFin(v)) return '—';
  const a = Math.abs(v).toFixed(d || 0);
  return (+a === 0 ? '' : v > 0 ? '+' : '−') + a + '%';
}
const aimPcCls = v => (!aimFin(v) ? '' : v < -0.5 ? 'cut' : v > 0.5 ? 'up' : 'eq');
const aimPill = (v, tip) => (aimFin(v) ? `<span class="aim-pc ${aimPcCls(v)}"${tip ? ` data-tip="${aimX(tip)}"` : ''}>${aimPct(v)}</span>` : '');
function aimTimes(v) {
  if (!aimFin(v)) return '—';
  return `${v >= 100 ? Math.round(v) : v >= 10 ? Math.round(v * 10) / 10 : Number(v.toFixed(2))}×`;
}
function aimB(v) {                                    // $ billions: $3.35T · $1,228B · $21.6B · $134M
  if (!aimFin(v)) return '—';
  const a = Math.abs(v);
  const s = a >= 1000 ? `$${(a / 1000).toFixed(2)}T` : a >= 100 ? `$${Math.round(a).toLocaleString('en-US')}B` : a >= 1 ? `$${a.toFixed(1)}B` : `$${Math.round(a * 1000)}M`;
  return (v < 0 ? '−' : '') + s;
}
const aimMo = v => (!aimFin(v) ? '—' : v === 0 ? 'Free' : `$${v % 1 ? v.toFixed(2) : v}/mo`);
const aimDol = v => (!aimFin(v) ? '—' : `$${v >= 100 ? Math.round(v).toLocaleString('en-US') : v % 1 ? v.toFixed(2) : v}`);
function aimCtx(k) { if (!aimFin(k) || k <= 0) return '—'; return k >= 1000 ? `${Number((k / 1000).toFixed(1))}M` : `${Math.round(k)}K`; }
function aimDate(s) {                                 // '2026-06-09' → 'Jun 2026' (plain text; escape where it lands)
  const m = /^(\d{4})-(\d{2})/.exec(String(s || ''));
  return m && +m[2] >= 1 && +m[2] <= 12 ? `${AIM_MON[+m[2] - 1]} ${m[1]}` : String(s || '');
}
function aimD2y(s) {                                  // = build_labs.d2y: a missing month is July, a missing day the 15th
  const m = /^(\d{4})(?:-(\d{1,2}))?(?:-(\d{1,2}))?/.exec(String(s || ''));
  if (!m) return null;
  const y = +m[1], mo = +(m[2] || 7), d = Math.min(+(m[3] || 15), 28);
  const day = Math.round((Date.UTC(y, mo - 1, d) - Date.UTC(y, 0, 1)) / 864e5);
  return y + day / 365.25;
}
function aimY2s(y) {                                  // fractional year → 'Jun 2026'
  if (!aimFin(y)) return '';
  const yr = Math.floor(y), mo = Math.min(11, Math.max(0, Math.floor((y - yr) * 12)));
  return `${AIM_MON[mo]} ${yr}`;
}
const aimNow = D => aimD2y(D && D.as_of) || 2026.9;
const aimShort = m => String(m == null ? '' : m).replace(/\s*\(([^)]{13,})\)/g, '').replace(/\s+/g, ' ').trim();   // long parentheticals off: "(preview …; GA …)"
const aimSafeUrl = u => (/^https?:\/\//i.test(String(u || '')) ? String(u) : '');
function aimTag(t) { return t && AIM_TAGS[t] ? `<span class="aim-tag" data-tip="${aimX(AIM_TAGS[t])}">${aimX(t)}</span>` : ''; }
function aimOneLine(text, cls) {                      // one line with an ellipsis: hover shows it all, a click (or Enter) opens it in place
  const t = String(text == null ? '' : text).trim();
  if (!t) return '';
  return `<p class="aim-1l${cls ? ' ' + cls : ''}"${t.length > 60 ? ` tabindex="0" data-tip="${aimX(t)}"` : ''}>${aimX(t)}</p>`;
}
/* a picture or label that opens its text in place (the text stays in the DOM: Text ▸ On opens every one) */
function aimTap(cls, label, body, attrs) {
  if (!body) return `<div class="aim-tap aim-nx${cls ? ' ' + cls : ''}"${attrs || ''}><div class="aim-th">${label}</div></div>`;
  return `<div class="aim-tap${cls ? ' ' + cls : ''}"${attrs || ''}><button type="button" class="aim-th" data-aim-tap aria-expanded="false">${label}<i class="aim-chev" aria-hidden="true"></i></button><div class="aim-x">${body}</div></div>`;
}
function aimFold(key, label, inner, cls) {            // a "+" fold whose open state survives repaints
  return `<details class="cv-more aim-fold${cls ? ' ' + cls : ''}" data-aim-fold="${aimX(key)}"${AIM.open.has(key) ? ' open' : ''}><summary>${label}</summary><div class="aim-fold-b">${inner}</div></details>`;
}
const aimHead = (title, sub, extra) => `<div class="aim-hd"><h4 class="aim-h4">${title}${sub ? ` <span class="muted">— ${sub}</span>` : ''}</h4>${extra || ''}</div>`;
const aimSec = (id, inner, cls) => `<section class="aim-sec${cls ? ' ' + cls : ''}" id="aim-s-${id}">${inner}</section>`;
const aimTwo = (a, b) => (a && b ? `<div class="aim-two">${a}${b}</div>` : a || b || '');
function aimTxtAll() {
  if (AIM.txt === null) AIM.txt = aimLsGet(AIM_LS_TXT) === 'all' ? 'all' : 'pic';
  return AIM.txt === 'all';
}
function aimTxtHtml() {
  const m = aimTxtAll() ? 'all' : 'pic';
  return `<span class="aim-txt" role="group" aria-label="Text on the page"><span class="aim-txl">Text</span>${[['pic', 'Off', 'Pictures and short labels; tap any item to read its text'], ['all', 'On', 'Every text open under its picture']]
    .map(([k, l, tip]) => `<button type="button" data-aim-txt="${k}" class="cv-chip cv-chip-sm${m === k ? ' on' : ''}" aria-pressed="${m === k}" data-tip="${tip}">${l}</button>`).join('')}</span>`;
}
function aimSeg(attr, val, opts, label) {             // a small segmented toggle (blended | input | output)
  return `<span class="aim-seg" role="group" aria-label="${aimX(label)}">${opts.map(([k, l]) => `<button type="button" data-${attr}="${k}" class="cv-chip cv-chip-sm${val === k ? ' on' : ''}" aria-pressed="${val === k}">${l}</button>`).join('')}</span>`;
}

/* ---------- data ---------- */
function aimLoad() {
  if (AIM.P) return AIM.P;
  const base = typeof DATA_DIR === 'string' ? DATA_DIR : 'data/';
  AIM.P = fetch(base + 'labs.json', { cache: 'no-store' }).then(r => (r.ok ? r.json() : null)).catch(() => null)
    .then(d => { AIM.D = d && typeof d === 'object' && Array.isArray(d.labs) && Array.isArray(d.models) ? d : null; return AIM.D; });
  return AIM.P;
}
const aimLabs = D => aimArr(D && D.labs);
const aimLab = (D, id) => aimLabs(D).find(l => l && l.id === id) || null;
function aimLabName(D, id) { const l = aimLab(D, id); return l ? String(l.name || id) : String(id || ''); }
function aimLabOf(D, sym) { const c = aimObj(D && D.covered); return c[sym] || (D ? null : AIM_LAB_OF[sym]) || null; }
function aimParent(D, lab) {                          // the ticker a row opens: the lab's own listing, else its covered parent (OpenAI → MSFT)
  const L = aimLab(D, lab), t = L && aimArr(L.tickers).find(s => AIM_COVERED.includes(s));
  if (t) return t;
  const c = Object.entries(aimObj(D && D.covered)).find(([, l]) => l === lab);
  return c ? c[0] : null;
}
const aimCol = id => AIM_COL[id] || 'var(--seg-mkt)';
function aimLabFromName(D, name) {                    // plan events and usage shares name labs in words ('SpaceXAI (xAI)', 'Z.ai')
  const n = String(name || '').toLowerCase();
  const hit = aimLabs(D).find(l => n.includes(String(l.id)) || n.startsWith(String(l.name || '').toLowerCase().split(/[ (]/)[0]));
  if (hit) return hit.id;
  const a = Object.keys(AIM_ALIAS).find(k => n.startsWith(k));
  return a ? AIM_ALIAS[a] : null;
}
function aimLabRank(id) { const i = AIM_LAB_ORDER.indexOf(id); return i < 0 ? 99 : i; }
const aimTierRank = t => { const i = AIM_TIERS.findIndex(x => x[0] === t); return i < 0 ? 9 : i; };

/* ---------- sources ---------- */
function aimKeys(lists) {                             // every src list under the given objects
  const out = [];
  const walk = o => {
    if (Array.isArray(o)) { o.forEach(walk); return; }
    if (!o || typeof o !== 'object') return;
    Object.entries(o).forEach(([k, v]) => { if (k === 'src' && Array.isArray(v)) v.forEach(x => { if (typeof x === 'string' && !out.includes(x)) out.push(x); }); else if (v && typeof v === 'object') walk(v); });
  };
  walk(lists);
  return out;
}
function aimSrcFold(D, key, keys, notes) {            // + Notes & sources (n): the notes first, then every cited source
  const S = aimObj(D && D.sources);
  const li = aimArr(keys).filter(k => S[k]).map(k => {
    const s = S[k], u = aimSafeUrl(s.u);
    return `<li>${u ? `<a href="${aimX(u)}" target="_blank" rel="noopener">${aimX(s.t || u)}</a>` : aimX(s.t || k)}${s.d ? ` <span class="muted">· ${aimX(s.d)}</span>` : ''}${s.v === false ? ' <span class="aim-lead" data-tip="Seen only in search results, not fetched: a lead, not a fact">lead</span>' : ''}</li>`;
  });
  const inner = (notes || '') + (li.length ? `<ol class="aim-src">${li.join('')}</ol>` : '');
  if (!inner) return '';
  return aimFold(key, `+ Notes &amp; sources${li.length ? ` (${li.length})` : ''}`, inner, 'aim-srcf');
}
const aimNotes = arr => { const a = aimArr(arr).filter(Boolean); return a.length ? `<ul class="aim-notes">${a.map(t => `<li>${aimX(t)}</li>`).join('')}</ul>` : ''; };

/* ---------- charts: hand-drawn SVG, every colour a skin token; drawn at a default width, re-drawn at the box's own width ---------- */
function aimNs(ns) { AIM.ns = ns; AIM.charts[ns] = {}; AIM.cid = 0; }
function aimChart(spec) {
  const ns = AIM.ns || 'p', id = `${ns}~${++AIM.cid}`;
  (AIM.charts[ns] = AIM.charts[ns] || {})[id] = spec;
  return `<div class="aim-chart" data-aim-chart="${aimX(id)}" style="height:${spec.h || 240}px">${aimTry(() => aimSvg(spec, 720), '')}</div>`;
}
const aimSpecOf = id => aimObj(AIM.charts[String(id).split('~')[0]])[id] || null;
function aimSvg(spec, W) {
  if (!spec) return '';
  return spec.kind === 'scatter' ? aimScatterSvg(spec, W) : spec.kind === 'ladder' ? aimLadderSvg(spec, W) : aimLineSvg(spec, W);
}
function aimDrawCharts(root) {
  if (!root || !root.querySelectorAll) return;
  root.querySelectorAll('[data-aim-chart]').forEach(el => {
    const spec = aimSpecOf(el.dataset.aimChart);
    const W = Math.floor(el.clientWidth || 0);
    if (!spec || W < 120 || +el.dataset.w === W) return;   // hidden (0 wide): drawn when shown
    el.innerHTML = aimTry(() => aimSvg(spec, W), '');
    el.dataset.w = String(W);
  });
}
function aimUsdAx(v) {                                // axis labels: $0.0001 … $1 · $10 · $100 · $1K
  if (v >= 1000) return `$${Number((v / 1000).toPrecision(2))}K`;
  return `$${Number(v.toPrecision(2))}`;
}
function aimLogRange(vals, floor) {
  const v = vals.filter(x => aimFin(x) && x > 0);
  if (!v.length) return null;
  let lo = Math.floor(Math.log10(Math.min(...v)) + 1e-9), hi = Math.ceil(Math.log10(Math.max(...v)) - 1e-9);
  if (aimFin(floor)) lo = Math.max(lo, Math.floor(Math.log10(floor)));
  if (hi <= lo) hi = lo + 1;
  return [lo, hi];
}
/* time series on a log price axis: step lines (a lab's price in force), bands (lo / hi / base paths), a "now" line */
function aimLineSvg(sp, W) {
  const H = sp.h || 240, mL = 46, mR = 10, mT = 14, mB = 20, pw = Math.max(60, W - mL - mR), ph = Math.max(60, H - mT - mB);
  const ys = [];
  aimArr(sp.lines).forEach(l => aimArr(l.pts).forEach(p => ys.push(p[1])));
  aimArr(sp.bands).forEach(b => ['lo', 'hi', 'base'].forEach(k => aimArr(b[k]).forEach(p => ys.push(p[1]))));
  const R = aimLogRange(ys, sp.ymin);
  if (!R) return '';
  const [lo, hi] = R, x0 = sp.x0, x1 = sp.x1 > sp.x0 ? sp.x1 : sp.x0 + 1;
  const X = x => mL + (Math.min(x1, Math.max(x0, x)) - x0) / (x1 - x0) * pw;
  const Y = v => mT + (hi - Math.log10(Math.min(Math.pow(10, hi), Math.max(v, Math.pow(10, lo))))) / (hi - lo) * ph;
  const ok = p => Array.isArray(p) && aimFin(p[0]) && aimFin(p[1]) && p[1] > 0;
  let g = '';
  const st = hi - lo > 6 ? 2 : 1;
  for (let e = lo; e <= hi; e += st) {
    const y = Y(Math.pow(10, e));
    g += `<line class="aim-g" x1="${mL}" x2="${aimF(mL + pw)}" y1="${aimF(y)}" y2="${aimF(y)}"/><text class="aim-ax" x="${mL - 5}" y="${aimF(y + 3.5)}" text-anchor="end">${aimX(aimUsdAx(Math.pow(10, e)))}</text>`;
  }
  const yrs = [];
  for (let y = Math.ceil(x0); y <= Math.floor(x1); y++) yrs.push(y);
  const every = pw / Math.max(1, yrs.length) < 38 ? 2 : 1;
  yrs.forEach((y, i) => {
    g += `<line class="aim-g v" x1="${aimF(X(y))}" x2="${aimF(X(y))}" y1="${mT}" y2="${aimF(mT + ph)}"/>`;
    if (y + 0.5 <= x1 && !(i % every)) g += `<text class="aim-ax" x="${aimF(X(y + 0.5))}" y="${H - 5}" text-anchor="middle">${every > 1 ? `’${String(y).slice(2)}` : y}</text>`;
  });
  if (aimFin(sp.now) && sp.now > x0 && sp.now < x1) {
    const x = X(sp.now);
    g += `<line class="aim-now" x1="${aimF(x)}" x2="${aimF(x)}" y1="${mT - 2}" y2="${aimF(mT + ph)}"/><text class="aim-ax aim-nowl" x="${aimF(x)}" y="${mT - 4}" text-anchor="middle">now</text>`;
  }
  aimArr(sp.bands).forEach(b => {
    const L = aimArr(b.lo).filter(ok), U = aimArr(b.hi).filter(ok), B = aimArr(b.base).filter(ok);
    if (L.length > 1 && U.length > 1) g += `<polygon class="aim-band" points="${L.map(p => `${aimF(X(p[0]))},${aimF(Y(p[1]))}`).join(' ')} ${U.slice().reverse().map(p => `${aimF(X(p[0]))},${aimF(Y(p[1]))}`).join(' ')}" style="fill:${b.color}"/>`;
    if (B.length > 1) g += `<path class="aim-bl${b.dash ? ' dash' : ''}" d="M${B.map(p => `${aimF(X(p[0]))} ${aimF(Y(p[1]))}`).join(' L')}" style="stroke:${b.color}"/>`;
    B.forEach(p => { if (p[2]) g += `<circle class="aim-hit" cx="${aimF(X(p[0]))}" cy="${aimF(Y(p[1]))}" r="7" data-tip="${aimX(p[2])}"/>`; });
  });
  const placed = [];                                 // annotation boxes already drawn [x, baseline, width]
  aimArr(sp.lines).slice().sort((a, b) => (a.focus ? 1 : 0) - (b.focus ? 1 : 0)).forEach(l => {
    const pts = aimArr(l.pts).filter(ok).slice().sort((a, b) => a[0] - b[0]);
    if (!pts.length) return;
    let d = `M${aimF(X(pts[0][0]))} ${aimF(Y(pts[0][1]))}`;
    for (let i = 1; i < pts.length; i++) d += l.step ? ` H${aimF(X(pts[i][0]))} V${aimF(Y(pts[i][1]))}` : ` L${aimF(X(pts[i][0]))} ${aimF(Y(pts[i][1]))}`;
    if (aimFin(l.end) && l.end > pts[pts.length - 1][0]) d += ` H${aimF(X(l.end))}`;
    g += `<path class="aim-ln${l.focus ? ' focus' : ''}${l.dash ? ' dash' : ''}" d="${d}" style="stroke:${l.color}"/>`;
    pts.forEach(p => {
      const cx = aimF(X(p[0])), cy = aimF(Y(p[1]));
      g += `<circle class="aim-dot" cx="${cx}" cy="${cy}" r="${l.focus ? 3 : 2.3}" style="fill:${l.color}"/>${p[2] ? `<circle class="aim-hit" cx="${cx}" cy="${cy}" r="7" data-tip="${aimX(p[2])}"/>` : ''}`;
    });
    aimArr(l.ann).forEach(a => {
      if (!ok(a)) return;
      const x = X(a[0]), right = x > mL + pw - 40, w = String(a[2]).length * 6 + 2;
      const xa = right ? x - 3 - w : x + 3;
      const y = [Y(a[1]) - 5, Y(a[1]) + 13].find(yy => yy > mT + 8 && yy < mT + ph && !placed.some(b => xa < b[0] + b[2] && xa + w > b[0] && yy - 10 < b[1] && yy > b[1] - 10));
      if (y === undefined) return;
      placed.push([xa, y, w]);
      g += `<text class="aim-ann" x="${aimF(right ? x - 3 : x + 3)}" y="${aimF(y)}" text-anchor="${right ? 'end' : 'start'}">${aimX(a[2])}</text>`;
    });
  });
  return `<svg class="aim-svg" viewBox="0 0 ${W} ${H}" width="100%" height="${H}" role="img" aria-label="${aimX(sp.aria || '')}">${g}</svg>`;
}
/* capability per $: score (y, linear) vs price (x, log); the frontier = the best score at or below each price */
function aimScatterSvg(sp, W) {
  const H = sp.h || 300, mL = 30, mR = 12, mT = 10, mB = 34, pw = Math.max(60, W - mL - mR), ph = Math.max(60, H - mT - mB);
  const pts = aimArr(sp.pts).filter(p => aimFin(p.x) && p.x > 0 && aimFin(p.y));
  const R = aimLogRange(pts.map(p => p.x));
  if (!R) return '';
  const [lo, hi] = R, ymax = Math.max(10, Math.ceil((Math.max(...pts.map(p => p.y)) + 4) / 10) * 10);
  const X = x => mL + (Math.log10(x) - lo) / (hi - lo) * pw, Y = y => mT + (1 - Math.max(0, y) / ymax) * ph;
  let g = '';
  for (let y = 0; y <= ymax; y += 10) g += `<line class="aim-g" x1="${mL}" x2="${aimF(mL + pw)}" y1="${aimF(Y(y))}" y2="${aimF(Y(y))}"/><text class="aim-ax" x="${mL - 5}" y="${aimF(Y(y) + 3.5)}" text-anchor="end">${y}</text>`;
  for (let e = lo; e <= hi; e++) g += `<line class="aim-g v" x1="${aimF(X(Math.pow(10, e)))}" x2="${aimF(X(Math.pow(10, e)))}" y1="${mT}" y2="${aimF(mT + ph)}"/><text class="aim-ax" x="${aimF(X(Math.pow(10, e)))}" y="${aimF(mT + ph + 13)}" text-anchor="middle">${aimX(aimUsdAx(Math.pow(10, e)))}</text>`;
  g += `<text class="aim-ax aim-axt" x="${aimF(mL + pw)}" y="${H - 3}" text-anchor="end">${aimX(sp.xlab || '')}</text>`;
  const fr = [];
  pts.slice().sort((a, b) => a.x - b.x || b.y - a.y).forEach(p => { if (!fr.length || p.y > fr[fr.length - 1].y) fr.push(p); });
  if (fr.length > 1) {
    let d = `M${aimF(X(fr[0].x))} ${aimF(Y(fr[0].y))}`;
    for (let i = 1; i < fr.length; i++) d += ` H${aimF(X(fr[i].x))} V${aimF(Y(fr[i].y))}`;
    g += `<path class="aim-front" d="${d}" style="stroke:${AIM_ORANGE}"/>`;
  }
  const order = pts.slice().sort((a, b) => (a.me ? 1 : 0) - (b.me ? 1 : 0));
  order.forEach(p => {
    const cx = aimF(X(p.x)), cy = aimF(Y(p.y)), r = p.me ? 5 : 3.6;
    g += p.open ? `<circle class="aim-sd open${p.me ? ' me' : ''}" cx="${cx}" cy="${cy}" r="${r}" style="stroke:${p.color}"/>` : `<circle class="aim-sd${p.me ? ' me' : ''}" cx="${cx}" cy="${cy}" r="${r}" style="fill:${p.color}"/>`;
    g += `<circle class="aim-hit" cx="${cx}" cy="${cy}" r="8" data-tip="${aimX(p.tip || '')}"/>`;
  });
  const labs = order.filter(p => p.me && p.label).sort((a, b) => Y(a.y) - Y(b.y));
  let lastY = -99;
  labs.forEach(p => {
    let y = Y(p.y) + 3.5;
    if (y - lastY < 11) y = lastY + 11;
    lastY = y;
    const x = X(p.x), left = x > mL + pw - 120;
    g += `<text class="aim-sl" x="${aimF(left ? x - 8 : x + 8)}" y="${aimF(y)}" text-anchor="${left ? 'end' : 'start'}">${aimX(p.label)}</text>`;
  });
  return `<svg class="aim-svg" viewBox="0 0 ${W} ${H}" width="100%" height="${H}" role="img" aria-label="${aimX(sp.aria || '')}">${g}</svg>`;
}
/* plan ladder: price a month (x, log) vs the official usage multiple (y, log); the dashed line = the same usage per $ */
function aimLadderSvg(sp, W) {
  const H = sp.h || 220, mL = 38, mR = 14, mT = 12, mB = 30, pw = Math.max(60, W - mL - mR), ph = Math.max(60, H - mT - mB);
  const pts = aimArr(sp.pts).filter(p => aimFin(p.x) && p.x > 0 && aimFin(p.y) && p.y > 0).sort((a, b) => a.x - b.x);
  const RX = aimLogRange(pts.map(p => p.x)), RY = aimLogRange(pts.map(p => p.y).concat(sp.ref ? pts.map(p => sp.ref.y * p.x / sp.ref.x) : []));
  if (!RX || !RY || pts.length < 2) return '';
  const X = x => mL + (Math.log10(x) - RX[0]) / (RX[1] - RX[0]) * pw, Y = y => mT + (RY[1] - Math.log10(y)) / (RY[1] - RY[0]) * ph;
  let g = '';
  for (let e = RY[0]; e <= RY[1]; e++) g += `<line class="aim-g" x1="${mL}" x2="${aimF(mL + pw)}" y1="${aimF(Y(Math.pow(10, e)))}" y2="${aimF(Y(Math.pow(10, e)))}"/><text class="aim-ax" x="${mL - 5}" y="${aimF(Y(Math.pow(10, e)) + 3.5)}" text-anchor="end">${Number(Math.pow(10, e).toPrecision(1))}×</text>`;
  for (let e = RX[0]; e <= RX[1]; e++) g += `<line class="aim-g v" x1="${aimF(X(Math.pow(10, e)))}" x2="${aimF(X(Math.pow(10, e)))}" y1="${mT}" y2="${aimF(mT + ph)}"/><text class="aim-ax" x="${aimF(X(Math.pow(10, e)))}" y="${aimF(mT + ph + 13)}" text-anchor="middle">${aimX(aimUsdAx(Math.pow(10, e)))}/mo</text>`;
  if (sp.ref) {
    const xa = Math.pow(10, RX[0]), xb = Math.pow(10, RX[1]), ya = sp.ref.y * xa / sp.ref.x, yb = sp.ref.y * xb / sp.ref.x;
    g += `<path class="aim-front" d="M${aimF(X(xa))} ${aimF(Y(Math.max(ya, Math.pow(10, RY[0]))))} L${aimF(X(xb))} ${aimF(Y(Math.min(yb, Math.pow(10, RY[1]))))}" style="stroke:${AIM_ORANGE}"/>`;
  }
  g += `<path class="aim-ln focus" d="M${pts.map(p => `${aimF(X(p.x))} ${aimF(Y(p.y))}`).join(' L')}" style="stroke:var(--accent)"/>`;
  const placed = [];
  pts.map(p => ({ p, cx: X(p.x), cy: Y(p.y) })).sort((a, b) => a.cy - b.cy).forEach(({ p, cx, cy }) => {
    g += `<circle class="aim-dot" cx="${aimF(cx)}" cy="${aimF(cy)}" r="4" style="fill:var(--accent)"/><circle class="aim-hit" cx="${aimF(cx)}" cy="${aimF(cy)}" r="9" data-tip="${aimX(p.tip || '')}"/>`;
    const w = String(p.label).length * 6.1 + 4, left = cx + 8 + w > mL + pw, xa = left ? cx - 8 - w : cx + 8;
    let ly = cy + 3.5;
    for (let k = 0; k < 4 && placed.some(b => xa < b[0] + b[2] && xa + w > b[0] && Math.abs(ly - b[1]) < 11); k++) ly += 11;
    placed.push([xa, ly, w]);
    g += `<text class="aim-sl" x="${aimF(left ? cx - 8 : cx + 8)}" y="${aimF(Math.min(mT + ph, ly))}" text-anchor="${left ? 'end' : 'start'}">${aimX(p.label)}</text>`;
  });
  return `<svg class="aim-svg" viewBox="0 0 ${W} ${H}" width="100%" height="${H}" role="img" aria-label="${aimX(sp.aria || '')}">${g}</svg>`;
}
const aimLegend = items => `<div class="aim-lgd">${items.filter(Boolean).map(it => `<span class="aim-lg${it.band ? ' band' : ''}${it.me ? ' me' : ''}"${it.tip ? ` data-tip="${aimX(it.tip)}"` : ''}><i style="${it.band ? `border-color:${it.color}` : `background:${it.color}`}"${it.dash ? ' class="dash"' : ''}></i>${aimX(it.label)}${it.v ? ` <b>${aimX(it.v)}</b>` : ''}</span>`).join('')}</div>`;
/* horizontal bars: rows [{label, sub, v, lo?, hi?, txt, cls, color, tip, me}] scaled to max (|v| or hi); diverging when any v < 0 */
function aimBars(rows, opt) {
  const o = opt || {}, R = aimArr(rows).filter(Boolean);
  if (!R.length) return '';
  const neg = R.some(r => aimFin(r.v) && r.v < 0);
  const cap = o.cap || Infinity;
  const mx = Math.max(1e-9, ...R.map(r => Math.min(cap, Math.abs(aimFin(r.hi) ? r.hi : aimFin(r.v) ? r.v : 0))));
  const lg = !!o.log, lmin = o.lmin || 1, lmax = Math.max(lmin * 10, ...R.map(r => (aimFin(r.hi) ? r.hi : aimFin(r.v) ? r.v : 0)));
  const pos = v => (lg ? Math.max(0, Math.min(100, Math.log10(Math.max(v, lmin) / lmin) / Math.log10(lmax / lmin) * 100)) : Math.min(100, Math.abs(Math.min(cap, Math.abs(v))) / mx * 100));
  return `<div class="aim-bars${neg ? ' div' : ''}${o.cls ? ' ' + o.cls : ''}">${R.map(r => {
    let bar = '';
    if (aimFin(r.lo) && aimFin(r.hi)) {
      const a = pos(r.lo), b = pos(r.hi);
      bar = `<i class="aim-bar rng" style="left:${a.toFixed(1)}%;width:${Math.max(1.5, b - a).toFixed(1)}%${r.color ? `;background:${r.color}` : ''}"></i>`;
    } else if (aimFin(r.v)) {
      const w = pos(r.v);
      bar = neg ? `<i class="aim-bar ${r.v < 0 ? 'l' : 'r'} ${r.cls || ''}" style="width:${(w / 2).toFixed(1)}%${r.color ? `;background:${r.color}` : ''}"></i>`
        : `<i class="aim-bar ${r.cls || ''}" style="width:${Math.max(1, w).toFixed(1)}%${r.color ? `;background:${r.color}` : ''}"></i>`;
    }
    const lab = `<span class="aim-bk"><b>${r.label}</b>${r.sub ? `<small>${r.sub}</small>` : ''}</span><span class="aim-bt">${bar}${neg ? '<i class="aim-b0"></i>' : ''}</span><span class="aim-bv">${r.txt || ''}</span>`;
    return r.x ? aimTap(`aim-br${r.me ? ' me' : ''}`, lab, r.x) : `<div class="aim-br aim-nx${r.me ? ' me' : ''}"${r.tip ? ` data-tip="${aimX(r.tip)}"` : ''}>${lab}</div>`;
  }).join('')}</div>`;
}

/* ---------- dense matrices with a ▾ menu on every column (sort + tick boxes; text columns: contains) ---------- */
function aimMxState(id) {
  if (!AIM.mx[id]) {
    let saved = {};
    try { saved = aimObj(JSON.parse(aimLsGet(AIM_LS) || '{}')[id]); } catch (e) { saved = {}; }
    AIM.mx[id] = { sort: saved.sort || null, sd: saved.sd === 1 ? 1 : -1, f: aimObj(saved.f), menu: null };
  }
  return AIM.mx[id];
}
function aimMxSave() {
  const out = {};
  Object.entries(AIM.mx).forEach(([id, C]) => { out[id] = { sort: C.sort, sd: C.sd, f: C.f }; });
  aimLsSet(AIM_LS, JSON.stringify(out));
}
function aimCellKey(c, r) {                           // the value a tick box filters on: the category, or the bin a number falls in
  const v = c.v(r);
  if (c.kind === 'num') {
    if (!aimFin(v)) return '—';
    const b = aimArr(c.bins).find(x => v >= x[1] && v < x[2]);
    return b ? b[0] : '—';
  }
  return v == null || v === '' ? '—' : String(v);
}
function aimMxPass(r, C, cols, skip) {
  return Object.entries(C.f).every(([k, f]) => {
    if (k === skip) return true;
    const c = cols.find(x => x.k === k);
    if (!c) return true;
    if (Array.isArray(f)) return !f.length || f.includes(aimCellKey(c, r));
    if (f && typeof f === 'object' && f.q) return String(c.v(r) == null ? '' : c.v(r)).toLowerCase().includes(String(f.q).toLowerCase());
    return true;
  });
}
function aimMxHtml(id, cfg) {
  AIM.mxc[id] = cfg;
  const C = aimMxState(id), cols = cfg.cols, rows = aimArr(cfg.rows);
  let shown = rows.filter(r => aimMxPass(r, C, cols, null));
  const sc = C.sort && cols.find(c => c.k === C.sort);
  if (sc) {
    const sv = sc.sortv || sc.v;
    shown = shown.slice().sort((a, b) => {
      const x = sv(a), y = sv(b);
      const nx = x == null || x === '' || x === '—', ny = y == null || y === '' || y === '—';
      if (nx && ny) return 0;
      if (nx) return 1;
      if (ny) return -1;
      return (typeof x === 'number' && typeof y === 'number' ? x - y : String(x).localeCompare(String(y))) * C.sd;
    });
  }
  const mx = {};
  cols.forEach(c => { if (c.bar) mx[c.k] = Math.max(1e-9, ...rows.map(r => { const v = c.v(r); return aimFin(v) ? Math.abs(v) : 0; })); });
  const act = Object.entries(C.f).filter(([k, f]) => cols.some(c => c.k === k) && (Array.isArray(f) ? f.length : f && f.q));
  const fname = (k, f) => { const c = cols.find(x => x.k === k); return `${c.lab}: ${Array.isArray(f) ? f.join(', ') : `“${f.q}”`}`; };
  const pills = act.map(([k, f]) => `<button type="button" class="aim-pill" data-aim-unf="${id}:${k}" data-tip="click to remove this filter">${aimX(fname(k, f))} <i>✕</i></button>`).join('');
  const unit = cfg.unit || 'rows';
  const bar = `<div class="aim-cbar"><span><b>${shown.length}</b>${shown.length < rows.length ? ` of ${rows.length}` : ''} ${aimX(unit)}</span>${pills}${act.length > 1 ? `<button type="button" class="aim-pill" data-aim-unf="${id}:*">✕ Clear all</button>` : ''}${sc ? `<button type="button" class="aim-pill" data-aim-unsort="${id}" data-tip="back to the default order">sorted by ${aimX(sc.lab)} <i>✕</i></button>` : ''}${act.length || sc ? '' : '<span class="aim-hint">▾ click any column name to sort or filter</span>'}</div>`;
  const th = cols.map(c => {
    const on = act.some(([k]) => k === c.k), so = C.sort === c.k;
    return `<th class="${c.cls || ''}${so ? ' on' : ''}"><button type="button" class="aim-thb${on ? ' f' : ''}" data-aim-cm="${id}:${c.k}" aria-haspopup="dialog" aria-expanded="${C.menu === c.k}" data-tip="${aimX(c.tip || c.lab)}">${aimX(c.lab)}${so ? `<i aria-hidden="true">${C.sd < 0 ? '▼' : '▲'}</i>` : ''}<span class="aim-dd" aria-hidden="true">▾</span></button></th>`;
  }).join('');
  const td = (c, r) => {
    const v = c.v(r), body = c.cell ? c.cell(r) : c.fmt ? (v == null || v === '' ? '—' : aimX(c.fmt(v))) : aimX(v == null || v === '' ? '—' : v);
    if (!c.bar || !aimFin(v)) return `<td class="${c.cls || ''}">${body}</td>`;
    return `<td class="aim-bc ${c.cls || ''}"><span class="aim-bv2">${body}</span><i class="aim-cb" style="width:${Math.min(100, Math.abs(v) / mx[c.k] * 100).toFixed(1)}%"></i></td>`;
  };
  const lim = cfg.limit && !AIM.more[id] ? cfg.limit : Infinity, vis = shown.slice(0, lim);
  const tr = r => {
    const go = cfg.go ? cfg.go(r) : null, me = cfg.me && r.lab === cfg.me;
    return `<tr class="${me ? 'me' : ''}${go ? ' go' : ''}"${go ? ` data-aim-go="${aimX(go)}"${cfg.pg ? ` data-aim-gopg="${cfg.pg}"` : ''} data-cvgo="${aimX(go)}"` : ''}>${cols.map(c => td(c, r)).join('')}</tr>`;
  };
  const more = shown.length > (cfg.limit || Infinity) ? `<button type="button" class="aim-more" data-aim-more="${id}">${AIM.more[id] ? 'Show fewer' : `Show all ${shown.length}`}</button>` : '';
  const mcol = C.menu && cols.find(c => c.k === C.menu);
  return `<section class="aim-sec aim-mxcard" id="aim-mx-${id}">${cfg.title ? aimHead(cfg.title, cfg.sub) : ''}${bar}
    <div class="aim-scroll"><table class="aim-mx"><thead><tr>${th}</tr></thead><tbody>${vis.length ? vis.map(tr).join('') : `<tr><td colspan="${cols.length}" class="aim-none">Nothing passes these filters — remove a pill above.</td></tr>`}</tbody></table></div>
    ${more}${mcol ? aimMenuHtml(id, mcol, C, cols, rows) : ''}</section>`;
}
function aimMenuHtml(id, c, C, cols, rows) {
  const so = C.sort === c.k, f = C.f[c.k];
  let sec = '';
  if (c.kind === 'text') {
    sec = `<div class="aim-cm-sec"><div class="aim-cm-lab">Contains</div><input type="search" class="aim-cm-find" data-aim-q="${id}:${c.k}" value="${aimX(f && f.q ? f.q : '')}" placeholder="type to filter" aria-label="Filter ${aimX(c.lab)}" autocomplete="off" spellcheck="false"></div>`;
  } else {
    const pool = rows.filter(r => aimMxPass(r, C, cols, c.k)), keys = new Map();
    if (c.kind === 'num') aimArr(c.bins).forEach(b => keys.set(b[0], 0));
    rows.forEach(r => { const k = aimCellKey(c, r); if (!keys.has(k)) keys.set(k, 0); });
    pool.forEach(r => { const k = aimCellKey(c, r); keys.set(k, (keys.get(k) || 0) + 1); });
    const sel = Array.isArray(f) ? f : [];
    const list = [...keys].filter(([k, n]) => n || sel.includes(k) || c.kind !== 'num' || rows.some(r => aimCellKey(c, r) === k));
    sec = `<div class="aim-cm-sec"><div class="aim-cm-lab">Show</div>${list.map(([k, n]) => `<label class="aim-cm-o${n ? '' : ' zero'}"><input type="checkbox" data-aim-tick="${id}:${c.k}" value="${aimX(k)}"${sel.includes(k) ? ' checked' : ''}><span>${aimX(k)}</span><i>${n}</i></label>`).join('')}</div>`;
  }
  return `<div class="aim-cm" id="aim-cm-${id}" role="dialog" aria-label="Sort and filter: ${aimX(c.lab)}"><div class="aim-cm-h"><b>${aimX(c.lab)}</b><button type="button" class="aim-cm-x" data-aim-cmx="${id}" aria-label="Close (Esc)">✕</button></div>
    ${c.tip ? `<div class="aim-cm-def">${aimX(c.tip)}</div>` : ''}<div class="aim-cm-row"><button type="button" class="cv-chip cv-chip-sm aim-chipb${so && C.sd > 0 ? ' on' : ''}" data-aim-sort="${id}:asc">↑ low → high</button><button type="button" class="cv-chip cv-chip-sm aim-chipb${so && C.sd < 0 ? ' on' : ''}" data-aim-sort="${id}:desc">↓ high → low</button></div>${sec}</div>`;
}
function aimMxRepaint(id, focusSel) {
  const el = typeof document !== 'undefined' ? document.getElementById('aim-mx-' + id) : null, cfg = AIM.mxc[id];
  if (!el || !cfg) return;
  const html = aimTry(() => aimMxHtml(id, cfg), '');
  if (!html) return;
  const sc0 = el.querySelector('.aim-scroll'), sl = sc0 ? sc0.scrollLeft : 0;
  el.outerHTML = html;
  const sc1 = document.querySelector(`#aim-mx-${id} .aim-scroll`);
  if (sc1 && sl) sc1.scrollLeft = sl;
  if (AIM.mx[id] && AIM.mx[id].menu) aimPlace(id);
  if (focusSel) { const f = document.querySelector(`#aim-mx-${id} ${focusSel}`); if (f && f.focus) f.focus({ preventScroll: true }); }
}
function aimPlace(id) {                               // the column menu hangs under its header, inside the card, never off-screen
  const card = document.getElementById('aim-mx-' + id), m = document.getElementById('aim-cm-' + id), C = AIM.mx[id];
  if (!card || !m || !C || !C.menu) return;
  const btn = card.querySelector(`[data-aim-cm="${id}:${C.menu}"]`);
  if (!btn) return;
  const cr = card.getBoundingClientRect(), br = btn.getBoundingClientRect(), w = m.offsetWidth || 260;
  m.style.top = `${Math.round(br.bottom - cr.top + 4)}px`;
  m.style.left = `${Math.round(Math.max(0, Math.min(br.left - cr.left, cr.width - w)))}px`;
}

/* ---------- column sets ---------- */
function aimLineupCols(D, board) {
  const ver = aimObj(D.capability).version || '';
  const cols = [];
  if (board) cols.push({ k: 'lab', lab: 'Lab', kind: 'cat', cls: 'n', v: r => aimLabName(D, r.lab), sortv: r => aimLabRank(r.lab), tip: 'The lab. A row opens its listed parent on the AI models tab',
    cell: r => `<i class="aim-sw" style="background:${aimCol(r.lab)}"></i><b>${aimX(aimLabName(D, r.lab))}</b>` });
  cols.push({ k: 'model', lab: 'Model', kind: 'text', cls: board ? 'm' : 'n m', v: r => r.model, tip: 'The model, as the lab names it (hover for the full name)',
    cell: r => `<span class="aim-mn" data-tip="${aimX(r.model)}">${aimX(aimShort(r.model))}</span>${r.open ? ' <span class="aim-ow" data-tip="Open weights: anyone can host it">open</span>' : ''}` });
  cols.push({ k: 'tier', lab: 'Tier', kind: 'cat', v: r => AIM_TIER_LAB[r.tier] || r.tier || '—', sortv: r => aimTierRank(r.tier), tip: 'Premium (pro / heavy / deep-think) · Frontier (the lab’s best regular model) · Workhorse · Small' });
  if (board) cols.push({ k: 'open', lab: 'Weights', kind: 'cat', v: r => (r.open ? 'open' : 'closed'), tip: 'Open weights can be hosted by anyone; closed models only by the lab and its cloud partners' });
  cols.push({ k: 'rel', lab: 'Released', kind: 'cat', v: r => String(r.released || '').slice(0, 4) || '—', sortv: r => r.released || '', cell: r => aimX(aimDate(r.released) || '—'), tip: 'Launch date (filter by year)' });
  cols.push({ k: 'in', lab: 'Input', kind: 'num', cls: 'num', v: r => r.in, fmt: aimUsd, bins: AIM_PRICE_BINS, tip: '$ per 1M input tokens, list price today' });
  cols.push({ k: 'out', lab: 'Output', kind: 'num', cls: 'num', v: r => r.out, fmt: aimUsd, bins: AIM_PRICE_BINS, tip: '$ per 1M output tokens, list price today' });
  cols.push({ k: 'blend', lab: 'Blended', kind: 'num', cls: 'num', bar: true, v: r => r.blend, fmt: aimUsd, bins: AIM_PRICE_BINS, tip: '(3 × input + output) ÷ 4, $ per 1M tokens: the Artificial Analysis convention' });
  cols.push({ k: 'cr', lab: 'Cached', kind: 'num', cls: 'num', v: r => r.cr, fmt: aimUsd, bins: AIM_PRICE_BINS, tip: '$ per 1M cached input tokens (a prompt-cache read)' });
  cols.push({ k: 'batch', lab: 'Batch', kind: 'cat', cls: 'num', v: r => (aimFin(r.batch) && r.batch < 1 ? `−${Math.round((1 - r.batch) * 100)}%` : '—'), tip: 'Discount for batch (asynchronous) jobs' });
  cols.push({ k: 'ctx', lab: 'Context', kind: 'num', cls: 'num', v: r => r.ctx_k, fmt: aimCtx, bins: [['under 200K', 0, 200], ['200K–999K', 200, 1000], ['1M and up', 1000, Infinity]], tip: 'Context window, tokens' });
  cols.push({ k: 'aa', lab: 'AA', kind: 'num', cls: 'num', v: r => r.aa, fmt: v => (aimFin(v) ? String(v) : '—'), bins: [['under 30', 0, 30], ['30–49', 30, 50], ['50 and up', 50, Infinity]],
    tip: `Artificial Analysis Intelligence Index ${ver}: the model’s best score at any effort setting` });
  cols.push({ k: 'prev', lab: 'vs prev', kind: 'num', cls: 'num', v: r => r.prev_pct, bins: [['cheaper', -Infinity, -0.5], ['same', -0.5, 0.5], ['dearer', 0.5, Infinity]],
    cell: r => (aimFin(r.prev_pct) ? aimPill(r.prev_pct, `vs ${aimShort(r.prev)} at launch prices (blended)`) : '—'), tip: 'Launch price vs the model it replaced in its tier, blended' });
  return cols;
}
function aimPlanRows(D) {                             // + _xper: usage multiple ÷ (price ÷ base plan price), the lab's own base
  const P = aimArr(D.plans);
  return P.map(p => {
    const base = P.find(q => q.lab === p.lab && q.plan === p.base_plan);
    const bu = base && aimFin(base.usd_mo) ? base.usd_mo : null;
    const xper = aimFin(p.mult) && aimFin(p.usd_mo) && p.usd_mo > 0 && bu ? p.mult / (p.usd_mo / bu) : null;
    return Object.assign({}, p, { _xper: aimFin(xper) ? Math.round(xper * 100) / 100 : null });
  });
}
function aimPlanCols(D, rows) {
  const vmax = Math.max(1, ...rows.map(r => (aimFin(r.value_hi) ? r.value_hi : 0)));
  return [
    { k: 'lab', lab: 'Lab', kind: 'cat', cls: 'n', v: r => aimLabName(D, r.lab), sortv: r => aimLabRank(r.lab), tip: 'The lab. A row opens its listed parent on the AI models tab ▸ Plans',
      cell: r => `<i class="aim-sw" style="background:${aimCol(r.lab)}"></i><b>${aimX(aimLabName(D, r.lab))}</b>` },
    { k: 'plan', lab: 'Plan', kind: 'text', cls: 'm', v: r => r.plan, cell: r => `<span class="aim-mn" data-tip="${aimX([r.plan, r.note].filter(Boolean).join(' — '))}">${aimX(r.plan)}</span>`, tip: 'The plan as the lab sells it (hover for its note)' },
    { k: 'usd', lab: '$/mo', kind: 'num', cls: 'num', bar: true, v: r => r.usd_mo, fmt: aimMo, bins: [['free', 0, 0.01], ['under $25', 0.01, 25], ['$25–$99', 25, 100], ['$100 and up', 100, Infinity]], tip: 'List price a month, billed monthly (USD)' },
    { k: 'ann', lab: 'Yearly', kind: 'num', cls: 'num', v: r => r.usd_mo_annual, fmt: aimMo, bins: [['free', 0, 0.01], ['under $25', 0.01, 25], ['$25 and up', 25, Infinity]], tip: 'A month’s price when billed yearly' },
    { k: 'mult', lab: 'Usage', kind: 'num', cls: 'num', v: r => r.mult, bins: [['1×', 0, 1.01], ['2–5×', 1.01, 5.01], ['over 5×', 5.01, Infinity]], tip: 'The lab’s own usage multiple vs its base plan (named beside it)',
      cell: r => (aimFin(r.mult) ? `${aimTimes(r.mult)} <span class="muted sm">${aimX(r.base_plan || '')}</span>` : '—') },
    { k: 'xper', lab: 'Usage per $', kind: 'num', cls: 'num', v: r => r._xper, fmt: aimTimes, bins: [['less per $', 0, 0.95], ['linear', 0.95, 1.05], ['more per $', 1.05, Infinity]],
      tip: 'Usage multiple ÷ (price ÷ base plan price), monthly prices: 1× = linear pricing; above 1× = more usage per dollar than the base plan' },
    { k: 'api', lab: 'API value', kind: 'num', cls: 'num', v: r => r.api_hi, bins: [['under $100', 0, 100], ['$100–$999', 100, 1000], ['$1,000 and up', 1000, Infinity]], tip: 'What the plan’s limits would cost at API list prices, a month (E: our arithmetic)',
      cell: r => (aimFin(r.api_hi) ? `${aimDol(r.api_lo)}${r.api_hi !== r.api_lo ? `–${aimDol(r.api_hi)}` : ''}` : '—') },
    { k: 'val', lab: 'Value per $1', kind: 'num', cls: 'num', v: r => r.value_hi, bins: [['under 1×', 0, 1], ['1–10×', 1, 10], ['over 10×', 10, Infinity]], tip: 'API value ÷ plan price (E): dollars of API tokens per $1 of plan',
      cell: r => aimRangeCell(r.value_lo, r.value_hi, vmax) },
    { k: 'st', lab: 'Status', kind: 'cat', v: r => (r.retired ? 'retired' : 'on sale'), cell: r => (r.retired ? `<span class="aim-ow" data-tip="${aimX(`Retired ${r.retired}`)}">retired</span>` : '<span class="muted sm">on sale</span>'), tip: 'On sale today, or retired (kept for its history)' },
    { k: 'models', lab: 'Models', kind: 'text', cls: 'w', v: r => aimArr(r.models).join(', '), cell: r => { const t = aimArr(r.models).join(', '); return t ? `<span class="aim-cell1" data-tip="${aimX(t)}">${aimX(t)}</span>` : '—'; }, tip: 'Models the plan includes' },
  ];
}
function aimRangeCell(lo, hi, mx) {                   // "10–22.6×" over an inline range bar
  if (!aimFin(hi)) return '—';
  const a = aimFin(lo) ? lo : hi, w = v => Math.min(100, v / mx * 100);
  return `<span class="aim-rc"><span>${a !== hi ? `${aimTimes(a).replace('×', '')}–` : ''}${aimTimes(hi)}</span><i class="aim-rcb"><i style="left:${w(a).toFixed(1)}%;width:${Math.max(2, w(hi) - w(a)).toFixed(1)}%"></i></i></span>`;
}

/* ---------- header: verdict line + six tiles ---------- */
function aimTile(k, v, s, x, cls, tip) {
  const label = `<span class="aim-tk">${k}</span><span class="aim-tv">${v}</span><span class="aim-ts"${tip ? ` data-tip="${aimX(tip)}"` : ''}>${s}</span>`;
  return aimTap('aim-tile' + (cls ? ' ' + cls : ''), label, x ? `<p>${x}</p>` : '');
}
function aimHeadHtml(D, lab, sym) {
  const L = aimLab(D, lab), K = aimObj(aimObj(D.kpis)[lab]), cap = aimObj(D.capability), ver = cap.version || '';
  const note = aimObj(D.cover_note)[sym];
  const top = `<div class="aim-top"><h3>AI models <span class="muted">— ${aimX(L.name)} · list prices ${aimX(D.as_of || '')}${ver ? ` · Artificial Analysis ${aimX(ver)}` : ''}</span></h3>${note ? `<span class="aim-cover" data-tip="${aimX(note)}">${aimX(note)}</span>` : ''}</div>`;
  const role = L.status === 'private' ? 'private lab' : L.status === 'segment' ? 'in-house lab' : 'listed lab';
  const v = aimObj(D.verdicts)[lab];
  const verdict = `<div class="aim-verdict"><span class="aim-role" data-tip="${aimX(L.note || '')}">${role}</span>${v ? aimOneLine(v, 'aim-vt') : `<p class="aim-vt muted">No verdict line in this build.</p>`}</div>`;
  const f = K.flag, fp = K.flag_prev, c = K.cheap, t = K.trend, cp = K.cap, ab = K.aa_best, pl = K.plan;
  const tiles = [
    f ? aimTile('Flagship now', aimInOut(f.in, f.out), `${aimX(aimShort(f.model))} · per 1M in / out`,
      `${aimX(f.model)} lists at ${aimUsd(f.in)} per 1M input tokens and ${aimUsd(f.out)} per 1M output tokens; blended (3 × input + output) ÷ 4 = ${aimUsd(f.blend)}, the Artificial Analysis convention. The lab’s top regular tier since ${aimX(aimDate(f.since))}${K.vs_y1 && aimFin(K.vs_y1.pct) ? `; ${aimPct(K.vs_y1.pct)} vs ${aimX(K.vs_y1.model)} a year ago` : ''}.`)
      : aimTile('Flagship now', '—', 'no frontier-tier price in this build'),
    fp && aimFin(fp.pct) ? aimTile('vs last flagship', aimPct(fp.pct, Math.abs(fp.pct) < 10 && fp.pct % 1 ? 1 : 0), `${aimX(aimShort(fp.model))} → ${aimX(aimShort(f.model))}`,
      `Blended ${aimUsd(fp.blend)} (${aimInOut(fp.in, fp.out)}) for ${aimX(fp.model)} from ${aimX(aimDate(fp.since))}, then ${aimUsd(f.blend)} for ${aimX(f.model)}. A new flagship is priced against the one it replaces, not against older tiers.`, aimPcCls(fp.pct))
      : aimTile('vs last flagship', '—', 'one flagship so far'),
    c ? aimTile('Cheapest model', aimInOut(c.in, c.out), `${aimX(aimShort(c.model))} · ${aimX((AIM_TIER_LAB[c.tier] || '').toLowerCase())}`,
      `The lowest blended list price (${aimUsd(c.blend)} per 1M tokens) among the lab’s ${K.n_live || 0} live models.`) : aimTile('Cheapest model', '—', 'no live list price'),
    t && aimFin(t.pct_per_year) ? aimTile('Frontier trend', `${aimPct(t.pct_per_year, Math.abs(t.pct_per_year) < 10 ? 1 : 0)}/yr`, `${t.n} prices · ${Math.floor(t.span[0])}–${Math.floor(t.span[1])}`,
      `The annual change of a log-linear fit through every list price the lab’s frontier tier has had (each new flagship and each cut), ${Math.floor(t.span[0])} to ${Math.floor(t.span[1])}. A fit needs at least 4 prices over 1.5 years. Negative = the tier gets cheaper.`, aimPcCls(t.pct_per_year))
      : aimTile('Frontier trend', '—', 'fewer than 4 prices over 1.5 years', '', '', 'A log-linear fit needs at least 4 list prices spread over 1.5 years'),
    cp ? aimTile('Capability per $', `#${cp.rank} <small>of ${cp.of}</small>`, `${aimX(aimShort(cp.model))} · ${Math.round(cp.ppd)} pts per $1`,
      `Artificial Analysis Intelligence Index ${aimX(ver)} points per $1 of AA’s cost to run its test tasks: ${aimX(cp.model)} scores ${cp.score} at ${aimTask(cp.cpt)} a task, the lab’s best ratio, ranked against every lab on the AA board.${ab ? ` Its top score: ${aimX(ab.model)} ${ab.score}${aimFin(ab.cpt) ? ` at ${aimTask(ab.cpt)} a task` : ''}.` : ''}`)
      : aimTile('Capability per $', '—', 'no AA cost per task'),
    pl ? aimTile('Best plan value', `up to ${aimTimes(pl.value_hi)}`, `${aimX(pl.plan)} · ${aimMo(pl.usd_mo)}`,
      `$1 of the ${aimX(pl.plan)} plan buys ${aimFin(pl.value_lo) && pl.value_lo !== pl.value_hi ? `${aimTimes(pl.value_lo)}–` : ''}${aimTimes(pl.value_hi)} its price in API tokens at list prices when used to its limits (E: the lab’s own limits × tokens per hour or prompt × list price; the assumptions are on Plans).`)
      : aimTile('Best plan value', '—', K.n_plans ? 'no API-equivalent value published' : 'no plans in this build'),
  ].join('');
  return top + verdict + `<div class="aim-kpis">${tiles}</div>`;
}
function aimNavHtml(pg) {
  return `<div class="aim-navl"><nav class="aim-nav" role="tablist" aria-label="AI models pages">${AIM_PAGES.map(([id, l]) => `<button type="button" role="tab" class="cv-chip aim-chip${id === pg ? ' on' : ''}" data-aim-pgb="${id}" aria-selected="${id === pg}">${l}</button>`).join('')}</nav>${aimTxtHtml()}</div>`;
}

/* ---------- Prices ---------- */
function aimRefLabs(D, focus) {                       // the two-curves chart: this lab + the price-setters
  const out = focus && aimArr(aimObj(aimObj(D.series)[focus]).frontier).length ? [focus] : [];
  AIM_REF_LABS.forEach(l => { if (!out.includes(l) && aimArr(aimObj(aimObj(D.series)[l]).frontier).length) out.push(l); });
  return out;
}
function aimBandOf(B, color, name, dash, now, years) {
  const lo = aimArr(B.lo), hi = aimArr(B.hi), base = aimArr(B.base);
  return { color, dash, lo: lo.map((v, i) => [now + i, v]), hi: hi.map((v, i) => [now + i, v]),
    base: base.map((v, i) => [now + i, v, `${name}, ${years[i] || ''} (E): base ${aimUsd(v)} · range ${aimUsd(Math.min(lo[i], hi[i]))}–${aimUsd(Math.max(lo[i], hi[i]))} per 1M tokens`]) };
}
function aimFlagLine(D, lab, focus, now, tier) {
  const pts = aimArr(aimObj(aimObj(D.series)[lab])[tier || 'frontier']);
  return { key: lab, color: lab === focus ? 'var(--accent)' : aimCol(lab), focus: lab === focus, step: true, end: now,
    pts: pts.map(p => [p[0], p[1], `${aimLabName(D, lab)} · ${aimShort(p[2])} · ${aimInOut(p[3], p[4])} per 1M (blended ${aimUsd(p[1])}) · from ${aimY2s(p[0])}`]) };
}
function aimTwoFacts(D, labs) {                       // the numbers under the headline, from the data
  const S = aimObj(D.series), O = aimObj(D.outlook), fc = aimObj(O.fixed_capability), fl = aimObj(O.frontier_list), pt = aimObj(O.per_task);
  const last = labs.map(l => { const a = aimArr(aimObj(S[l]).frontier); return a.length ? { lab: l, p: a[a.length - 1] } : null; }).filter(Boolean);
  const top = last.length ? Math.max(...last.map(x => x.p[1])) : null;
  const tops = last.filter(x => x.p[1] === top);
  const ago = labs.map(l => aimArr(D.vs_ago).find(v => v.lab === l && v.tier === 'frontier')).filter(v => v && v.y1);
  const agoTop = ago.length ? ago.reduce((a, b) => (b.y1.blend > a.y1.blend ? b : a)) : null;
  const fcb = aimArr(fc.base), flb = aimArr(fl.base), g = aimArr(pt.tokens_per_task_growth_x);
  const factor = fcb.length > 1 && fcb[1] > 0 ? fcb[0] / fcb[1] : null;
  const spend = flb.length && g.length ? flb.map((v, i) => (aimFin(g[i]) ? v * g[i] : null)) : [];
  const spendX = spend.length > 1 && aimFin(spend[spend.length - 1]) && spend[0] ? spend[spend.length - 1] / spend[0] : null;
  let lfl = null;                                     // like-for-like: the biggest cut a year apart in a lower tier
  aimArr(D.vs_ago).filter(v => labs.includes(v.lab) && v.tier !== 'frontier' && v.y1 && aimFin(v.y1.pct)).forEach(v => { if (!lfl || v.y1.pct < lfl.y1.pct) lfl = v; });
  return { top, tops, agoTop, factor, fcb, flb, g, spend, spendX, lfl, years: aimArr(O.years) };
}
function aimTwoHtml(D, focus, scope) {
  const now = aimNow(D), O = aimObj(D.outlook), years = aimArr(O.years);
  const labs = scope === 'board' ? aimRefLabs(D, focus && AIM_REF_LABS.includes(focus) ? null : focus) : aimRefLabs(D, focus);
  const F = aimTwoFacts(D, labs);
  const lines = labs.map(l => aimFlagLine(D, l, focus, now));
  const fl = aimObj(O.frontier_list), fc = aimObj(O.fixed_capability), bands = [];
  if (aimArr(fl.base).length) bands.push(aimBandOf(fl, 'var(--text)', 'Best model’s list price', true, now, years));
  if (aimArr(fc.base).length) bands.push(aimBandOf(fc, AIM_ORANGE, 'Price of today’s best capability', false, now, years));
  const x1 = now + Math.max(1, years.length - 1) + 0.15;
  const rose = F.agoTop && aimFin(F.top) ? F.top > F.agoTop.y1.blend : null;
  const cap = F.tops.length && aimFin(F.factor)
    ? `The best model’s list price ${rose === null ? 'held' : rose ? 'rose' : 'fell'} over the last year — ${F.tops.map(x => aimShort(x.p[2])).join(' and ')} at ${aimInOut(F.tops[0].p[3], F.tops[0].p[4])} — while the price of a fixed capability falls ~${Math.round(F.factor)}× a year (E).`
    : 'The best model’s list price per lab, and the price of a fixed capability.';
  const lastOf = a => (a.length ? a[a.length - 1] : null);
  const lg = aimLegend(lines.map(l => ({ color: l.color, label: aimLabName(D, l.key), v: aimUsd(lastOf(l.pts) ? lastOf(l.pts)[1] : null), me: l.focus, tip: 'Blended list price of the lab’s best regular model today' }))
    .concat([aimArr(fl.base).length ? { band: true, dash: true, color: 'var(--text)', label: `Best model, ${lastOf(years) || ''} (E)`, v: `${aimUsd(Math.min(lastOf(fl.lo), lastOf(fl.hi)))}–${aimUsd(Math.max(lastOf(fl.lo), lastOf(fl.hi)))}`, tip: fl.note || '' } : null,
      aimArr(fc.base).length ? { band: true, color: AIM_ORANGE, label: `Same capability, ${lastOf(years) || ''} (E)`, v: `${aimUsd(Math.min(lastOf(fc.lo), lastOf(fc.hi)))}–${aimUsd(Math.max(lastOf(fc.lo), lastOf(fc.hi)))}`, tip: fc.note || '' } : null]));
  const chart = aimChart({ h: 250, x0: 2023, x1, now, lines, bands, ymin: 1e-4, aria: 'Best model list price per lab against the price of a fixed capability, 2023 to 2030, log scale' });
  const figs = [];
  if (F.tops.length) figs.push(aimTap('aim-fig', `<span class="aim-fk">Best model now</span><span class="aim-fv">${aimUsd(F.top)}</span><span class="aim-fs">${aimX(F.tops.map(x => aimShort(x.p[2])).join(' · '))}</span>`,
    `<p>Blended list price, $ per 1M tokens: ${F.tops.map(x => `${aimX(x.p[2])} (${aimX(aimLabName(D, x.lab))}) at ${aimInOut(x.p[3], x.p[4])}`).join('; ')}.${F.agoTop ? ` A year ago the dearest flagship was ${aimX(F.agoTop.y1.model)} at ${aimUsd(F.agoTop.y1.blend)} blended.` : ''}</p>`));
  if (F.fcb.length > 1) figs.push(aimTap('aim-fig', `<span class="aim-fk">Same capability, ${aimX(F.years[1] || 'next year')}</span><span class="aim-fv">${aimUsd(F.fcb[1])}</span><span class="aim-fs">${aimPct((F.fcb[1] / F.fcb[0] - 1) * 100)} · E</span>`,
    `<p>${aimX(fc.note || '')} Range next year ${aimUsd(Math.min(aimArr(fc.lo)[1], aimArr(fc.hi)[1]))}–${aimUsd(Math.max(aimArr(fc.lo)[1], aimArr(fc.hi)[1]))}.</p>`));
  if (aimFin(F.spendX)) figs.push(aimTap('aim-fig', `<span class="aim-fk">Spend per task, ${aimX(lastOf(F.years) || '')}</span><span class="aim-fv">${aimTimes(F.spendX)}</span><span class="aim-fs">tokens per task ${aimTimes(lastOf(F.g))} · E</span>`,
    `<p>${aimX(aimObj(O.per_task).note || '')} At the best model’s base list path (${F.flb.map(aimUsd).join(' → ')}) and tokens per task growing ${F.g.map(aimTimes).join(' → ')}, spend per frontier task goes ${F.spend.map(v => aimUsd(v)).join(' → ')} per 1M-token-equivalent of 2026 work (E).</p>`));
  if (F.lfl) figs.push(aimTap('aim-fig', `<span class="aim-fk">Like-for-like</span><span class="aim-fv cut">${aimPct(F.lfl.y1.pct)}</span><span class="aim-fs">${aimX(aimShort(F.lfl.now.model))} vs ${aimX(aimShort(F.lfl.y1.model))}</span>`,
    `<p>Same tier a year apart (${aimX(aimLabName(D, F.lfl.lab))}, ${aimX((AIM_TIER_LAB[F.lfl.tier] || '').toLowerCase())}): ${aimX(F.lfl.y1.model)} at ${aimInOut(F.lfl.y1.in, F.lfl.y1.out)} then, ${aimX(F.lfl.now.model)} at ${aimInOut(F.lfl.now.in, F.lfl.now.out)} now. Older capability keeps getting cheaper even while the newest tier is priced up.</p>`));
  return aimSec('two', `${aimHead('Two curves', 'the best model’s list price vs the price of a fixed capability')}${aimOneLine(cap, 'aim-cap')}
    <div class="aim-twob"><div class="aim-twoc">${chart}${lg}</div><div class="aim-figs">${figs.join('')}</div></div>`, 'aim-two-s');
}
function aimStepsHtml(D, lab) {
  const m = AIM.metric || 'blend', S = aimObj(aimObj(D.series)[lab]), now = aimNow(D), idx = m === 'in' ? 3 : m === 'out' ? 4 : 1;
  const mname = m === 'in' ? 'input' : m === 'out' ? 'output' : 'blended';
  const lines = AIM_TIERS.filter(([t]) => aimArr(S[t]).length).map(([t, name]) => {
    const pts = aimArr(S[t]), ann = [];
    pts.forEach((p, i) => {
      if (!i) return;
      const a = pts[i - 1][idx], b = p[idx];
      if (aimFin(a) && aimFin(b) && a > 0 && Math.abs(b / a - 1) >= 0.25) ann.push([p[0], b, aimPct((b / a - 1) * 100)]);
    });
    return { key: t, color: AIM_TIER_COL[t], focus: t === 'frontier', step: true, end: now, ann: ann.slice(-6),
      pts: pts.map(p => [p[0], p[idx], `${name} · ${aimShort(p[2])} · ${aimInOut(p[3], p[4])} per 1M (blended ${aimUsd(p[1])}) · from ${aimY2s(p[0])}`]) };
  });
  if (!lines.length) return aimSec('steps', `${aimHead('Price per tier', 'no price history in this build')}`);
  const xs = lines.reduce((a, l) => a.concat(l.pts.map(p => p[0])), []);
  const x0 = Math.floor(Math.min(...xs)), x1 = now + 0.12;
  const lg = aimLegend(lines.map(l => { const p = l.pts[l.pts.length - 1]; return { color: l.color, label: AIM_TIER_LAB[l.key], v: aimUsd(p[1]), me: l.focus, tip: `Today’s ${mname} list price of the lab’s current ${AIM_TIER_LAB[l.key].toLowerCase()} model` }; }));
  const tog = aimSeg('aim-metric', m, [['blend', 'Blended'], ['in', 'Input'], ['out', 'Output']], 'Price shown');
  return aimSec('steps', `${aimHead(`${aimX(aimLabName(D, lab))} price per tier`, `${mname}, $ per 1M tokens, log scale · labels mark changes of 25% or more`, tog)}
    ${aimChart({ h: 230, x0, x1, now, lines, bands: [], aria: `${aimLabName(D, lab)} list price per tier over time` })}${lg}`);
}
function aimAgoHtml(D, lab) {
  const rows = aimArr(D.vs_ago).filter(v => v.lab === lab).sort((a, b) => aimTierRank(a.tier) - aimTierRank(b.tier));
  if (!rows.length) return '';
  const cell = (x, now) => {                          // then: its price and model, and a pill for now vs then (−90% = 90% cheaper now)
    if (!x) return '<td class="aim-none">—</td>';
    const chg = aimFin(x.pct) ? x.pct : aimFin(x.blend) && x.blend > 0 && now && aimFin(now.blend) ? (now.blend / x.blend - 1) * 100 : null;
    return `<td><b>${aimUsd(x.blend)}</b> ${aimPill(chg, 'Now vs then, blended')}<small class="aim-agom" data-tip="${aimX(`${x.model} · ${aimInOut(x.in, x.out)} per 1M`)}">${aimX(aimShort(x.model))}</small></td>`;
  };
  const tr = rows.map(v => `<tr><td class="n"><b>${aimX(AIM_TIER_LAB[v.tier] || v.tier)}</b></td><td><b>${aimUsd(v.now.blend)}</b><small class="aim-agom" data-tip="${aimX(`${v.now.model} · ${aimInOut(v.now.in, v.now.out)} per 1M`)}">${aimX(aimShort(v.now.model))}</small></td>${['y1', 'y2', 'y3'].map(k => cell(v[k], v.now)).join('')}</tr>`).join('');
  return aimSec('ago', `${aimHead('Like-for-like', 'the same tier now vs 1, 2 and 3 years ago, blended $ per 1M · the pill is now vs then')}
    <div class="aim-scroll"><table class="aim-tbl aim-ago"><thead><tr><th>Tier</th><th>Now</th><th>1 yr ago</th><th>2 yrs ago</th><th>3 yrs ago</th></tr></thead><tbody>${tr}</tbody></table></div>`);
}
function aimEvents(D, lab) {                          // each step of each tier: a new model (vs the price then) or a price change
  const S = aimObj(aimObj(D.series)[lab]), ev = [];
  AIM_TIERS.forEach(([t]) => {
    const pts = aimArr(S[t]);
    pts.forEach((p, i) => {
      if (!i) return;
      const q = pts[i - 1], pct = aimFin(q[1]) && q[1] > 0 && aimFin(p[1]) ? (p[1] / q[1] - 1) * 100 : null;
      ev.push({ x: p[0], tier: t, p, q, pct, kind: p[2] === q[2] ? (pct < 0 ? 'cut' : 'raise') : 'new' });
    });
  });
  return ev.sort((a, b) => b.x - a.x);
}
function aimEventHtml(D, e) {
  const g = e.kind === 'new' ? aimArr(D.gen_changes).find(x => x.tier === e.tier && x.to === e.p[2] && x.from === e.q[2]) : null;
  const what = e.kind === 'new' ? `<b>${aimX(aimShort(e.p[2]))}</b> <span class="muted">replaces ${aimX(aimShort(e.q[2]))}</span>`
    : `<b>${aimX(aimShort(e.p[2]))}</b> <span class="muted">${e.kind === 'cut' ? 'price cut' : 'price raised'}</span>`;
  const label = `<span class="aim-evd">${aimX(aimY2s(e.x))}</span><span class="aim-tier t-${e.tier}">${aimX(AIM_TIER_LAB[e.tier])}</span><span class="aim-evt">${what}</span>${aimPill(e.pct, 'Blended list price vs the one in force just before')}`;
  const body = `<p>Blended ${aimUsd(e.q[1])} → ${aimUsd(e.p[1])} per 1M tokens (${aimInOut(e.q[3], e.q[4])} → ${aimInOut(e.p[3], e.p[4])} input / output).${g && aimFin(g.pct_vs_launch) && Math.abs(g.pct_vs_launch - (e.pct || 0)) > 0.5 ? ` Against ${aimX(g.from)}’s launch price: ${aimPct(g.pct_vs_launch)}.` : ''}</p>`;
  return aimTap('aim-ev', label, body);
}
function aimEventsHtml(D, lab) {
  const ev = aimEvents(D, lab);
  if (!ev.length) return '';
  const head = ev.slice(0, 8).map(e => aimEventHtml(D, e)).join(''), rest = ev.slice(8);
  const n = { cut: ev.filter(e => aimFin(e.pct) && e.pct < -0.5).length, up: ev.filter(e => aimFin(e.pct) && e.pct > 0.5).length };
  return aimSec('events', `${aimHead('Price events', `every new model and price change, newest first · ${n.cut} cheaper · ${n.up} dearer`)}<div class="aim-rail">${head}</div>`
    + (rest.length ? aimFold('events-' + lab, `+ ${rest.length} earlier`, `<div class="aim-rail">${rest.map(e => aimEventHtml(D, e)).join('')}</div>`) : ''));
}
function aimLineupHtml(D, lab) {
  const rows = aimArr(D.lineup_now).filter(x => x.lab === lab).sort((a, b) => aimTierRank(a.tier) - aimTierRank(b.tier) || (b.blend || 0) - (a.blend || 0));
  if (!rows.length) return '';
  return aimMxHtml('co-lineup', { title: 'Lineup', sub: 'every live model, list prices today', cols: aimLineupCols(D, false), rows, unit: 'models' });
}
function aimPricesPage(D, lab) {
  const keys = aimKeys(aimArr(D.models).filter(m => m.lab === lab));
  return aimTwoHtml(D, lab, 'co') + aimTwo(aimStepsHtml(D, lab), aimAgoHtml(D, lab) + aimEventsHtml(D, lab)) + aimLineupHtml(D, lab)
    + aimSrcFold(D, 'src-prices-' + lab, keys, aimNotes([aimArr(D.gaps)[0], 'Blended = (3 × input + output) ÷ 4, USD per 1M tokens (Artificial Analysis convention). Tiers: premium = pro / heavy / deep-think variants; frontier = the lab’s best regular model; workhorse and small below it.',
      'Two curves: the bands are our arithmetic on published studies (tag E); see Outlook for the studies and the method.']));
}

/* ---------- Plans ---------- */
function aimEffect(e) {                               // the research lanes' free-text effect → more / less / new / same
  const s = String(e || '').toLowerCase();
  if (/^(more|restored)/.test(s)) return 'more';
  if (/^(less|price up)/.test(s)) return 'less';
  if (/^new/.test(s)) return 'new';
  return 'same';
}
const AIM_EFF = { more: ['▲', 'more compute for the price'], less: ['▼', 'less compute for the price'], new: ['●', 'new plan'], same: ['○', 'no change, mixed or unclear'] };
function aimLadderAbs(plans) {                        // usage multiples on ONE base: the lab's most-used base plan, one hop chained
  const withM = plans.filter(p => aimFin(p.mult) && p.base_plan);
  if (!withM.length) return { base: null, pts: [] };
  const cnt = {};
  withM.forEach(p => { cnt[p.base_plan] = (cnt[p.base_plan] || 0) + 1; });
  const base = Object.keys(cnt).sort((a, b) => cnt[b] - cnt[a])[0];
  const abs = p => {
    if (p.base_plan === base) return p.mult;
    const q = plans.find(x => x.plan === p.base_plan && x.base_plan === base && aimFin(x.mult));
    return q ? p.mult * q.mult : null;
  };
  return { base, pts: withM.map(p => ({ p, y: abs(p) })).filter(x => aimFin(x.y) && x.y > 0 && aimFin(x.p.usd_mo) && x.p.usd_mo > 0) };
}
const aimLive = p => !p.retired;
function aimLadderHtml(D, lab) {
  const plans = aimArr(D.plans).filter(p => p.lab === lab && aimLive(p)), A = aimLadderAbs(plans);
  if (A.pts.length < 2) return aimSec('ladder', `${aimHead('Plan ladder', 'price vs the lab’s own usage multiple')}<p class="aim-note">Fewer than two paid plans state a usage multiple on one base, so there is no ladder to draw.</p>`);
  const ref = A.pts.slice().sort((a, b) => a.p.usd_mo - b.p.usd_mo)[0];
  const pts = A.pts.map(x => ({ x: x.p.usd_mo, y: x.y, label: x.p.plan, tip: `${x.p.plan} · ${aimMo(x.p.usd_mo)} · ${aimTimes(x.y)} the usage of ${A.base}${x.p.base_plan !== A.base ? ` (${aimTimes(x.p.mult)} ${x.p.base_plan})` : ''}` }));
  const above = A.pts.filter(x => x !== ref && x.y > ref.y * x.p.usd_mo / ref.p.usd_mo * 1.05).length, below = A.pts.filter(x => x !== ref && x.y < ref.y * x.p.usd_mo / ref.p.usd_mo * 0.95).length;
  return aimSec('ladder', `${aimHead('Plan ladder', `price a month vs usage, both log · usage in multiples of ${aimX(A.base)}`)}
    ${aimChart({ kind: 'ladder', h: 230, pts, ref: { x: ref.p.usd_mo, y: ref.y }, aria: 'Plan price against the official usage multiple' })}
    ${aimLegend([{ color: 'var(--accent)', label: 'Plans' }, { band: true, dash: true, color: AIM_ORANGE, label: `Same usage per $ as ${ref.p.plan}`, tip: 'Above the line = more usage per dollar than the cheapest paid plan' }])}
    <p class="aim-note">${above} plan${above === 1 ? '' : 's'} above the line (more usage per $ than ${aimX(ref.p.plan)}), ${below} below. Free tiers are left off the log scale.</p>`);
}
function aimValueHtml(D, lab) {
  const rows = aimArr(D.plans).filter(p => p.lab === lab && aimLive(p) && aimFin(p.value_hi) && aimFin(p.usd_mo) && p.usd_mo > 0);
  if (!rows.length) return aimSec('value', `${aimHead('API value per $1 of plan', 'no API-equivalent value for this lab’s plans')}`);
  const bars = rows.sort((a, b) => b.value_hi - a.value_hi).map(p => ({
    label: aimX(p.plan), sub: aimX(aimMo(p.usd_mo)), lo: aimFin(p.value_lo) ? p.value_lo : p.value_hi, hi: p.value_hi,
    txt: `${aimFin(p.value_lo) && p.value_lo !== p.value_hi ? `${aimTimes(p.value_lo).replace('×', '')}–` : ''}${aimTimes(p.value_hi)}`,
    x: `<p>At API list prices the plan’s limits are worth ${aimDol(p.api_lo)}${p.api_hi !== p.api_lo ? `–${aimDol(p.api_hi)}` : ''} a month: ${aimFin(p.value_lo) && p.value_lo !== p.value_hi ? `${aimTimes(p.value_lo)}–` : ''}${aimTimes(p.value_hi)} its price (E).</p>${p.api_note ? `<p class="muted">How: ${aimX(p.api_note)}</p>` : ''}${p.note ? `<p class="muted">${aimX(p.note)}</p>` : ''}`,
  }));
  return aimSec('value', `${aimHead('API value per $1 of plan', 'API tokens at list price ÷ plan price, used to its limits (E) · tap a plan for the arithmetic')}${aimBars(bars, { cls: 'aim-vbars' })}`);
}
function aimPlanHist(D, lab) {
  const out = [];
  aimArr(D.plans).filter(p => p.lab === lab).forEach(p => aimArr(p.history).forEach(h => out.push({ date: h.date, plan: p.plan, change: h.change, eff: aimEffect(h.effect), effect: h.effect, tag: h.tag, src: h.src, lead: h.verified === false })));
  aimArr(D.plan_events).filter(e => aimLabFromName(D, e.lab) === lab).forEach(e => {
    if (!out.some(x => x.date === e.date && String(x.change).slice(0, 24) === String(e.what).slice(0, 24))) out.push({ date: e.date, plan: 'all plans', change: e.what, eff: aimEffect(e.effect), effect: e.effect, tag: e.tag, src: e.src });
  });
  return out.filter(x => x.date).sort((a, b) => String(b.date).localeCompare(String(a.date)));
}
function aimHistHtml(D, lab) {
  const H = aimPlanHist(D, lab);
  if (!H.length) return '';
  const ys = H.map(h => aimD2y(h.date)).filter(aimFin), y0 = Math.min(...ys), y1 = Math.max(...ys), span = Math.max(0.25, y1 - y0);
  const tl = `<div class="aim-tl" aria-hidden="true">${H.map(h => { const y = aimD2y(h.date); return aimFin(y) ? `<i class="aim-tlm ${h.eff}" style="left:${((y - y0) / span * 100).toFixed(1)}%" data-tip="${aimX(`${aimDate(h.date)} · ${h.plan}: ${h.change}`)}">${AIM_EFF[h.eff][0]}</i>` : ''; }).join('')}<span class="aim-tla">${aimX(aimDate(H[H.length - 1].date))}</span><span class="aim-tlb">${aimX(aimDate(H[0].date))}</span></div>`;
  const cnt = ['more', 'less', 'new', 'same'].map(k => [k, H.filter(h => h.eff === k).length]).filter(x => x[1]);
  const item = h => aimTap('aim-hi ' + h.eff, `<span class="aim-evd">${aimX(aimDate(h.date))}</span><span class="aim-eff ${h.eff}" data-tip="${aimX(AIM_EFF[h.eff][1])}">${AIM_EFF[h.eff][0]} ${aimX(h.eff)}</span><span class="aim-evt"><b>${aimX(h.plan)}</b> <span class="muted aim-1t">${aimX(h.change)}</span></span>`,
    `<p>${aimX(h.change)}</p><p class="muted">Effect: ${aimX(h.effect || '—')} ${aimTag(h.tag)}${h.lead ? ' · <span class="aim-lead">lead, not fetched</span>' : ''}</p>`);
  return aimSec('hist', `${aimHead('More or less compute for the price', `dated changes, newest first · ${cnt.map(([k, n]) => `${AIM_EFF[k][0]} ${n} ${k}`).join(' · ')}`)}${tl}<div class="aim-rail">${H.slice(0, 8).map(item).join('')}</div>`
    + (H.length > 8 ? aimFold('hist-' + lab, `+ ${H.length - 8} earlier`, `<div class="aim-rail">${H.slice(8).map(item).join('')}</div>`) : ''));
}
function aimLimitsHtml(D, lab) {
  const rows = [];
  aimArr(D.plans).filter(p => p.lab === lab).forEach(p => {
    const L = aimArr(p.limits);
    if (!L.length) rows.push({ p, l: null });
    L.forEach(l => rows.push({ p, l }));
  });
  if (!rows.length) return '';
  const lim = AIM.more.limits ? Infinity : 12;
  const tr = rows.slice(0, lim).map(({ p, l }, i) => {
    const first = i === 0 || rows[i - 1].p !== p;
    return `<tr class="${first ? 'first' : ''}"><td class="n">${first ? `<b>${aimX(p.plan)}</b> <span class="muted sm">${aimX(aimMo(p.usd_mo))}</span>` : ''}</td>${l
      ? `<td>${aimX(l.scope || '—')}</td><td>${aimX(l.window || '—')}</td><td class="w"><span class="aim-cell1" data-tip="${aimX(l.value || '')}">${aimX(l.value || '—')}</span> <span class="muted sm">${aimX(l.unit || '')}</span></td><td>${aimX(l.model || '—')}</td><td class="num">${aimX(l.as_of || '—')}</td><td>${aimTag(l.tag)}</td>`
      : '<td colspan="6" class="aim-none">no limit published</td>'}</tr>`;
  }).join('');
  const more = rows.length > 12 ? `<button type="button" class="aim-more" data-aim-more="limits">${AIM.more.limits ? 'Show fewer' : `Show all ${rows.length} rows`}</button>` : '';
  return aimSec('limits', `${aimHead('Limits', 'what each plan allows, as the lab states it')}<div class="aim-scroll"><table class="aim-tbl aim-lim"><thead><tr><th>Plan</th><th>Scope</th><th>Window</th><th>Limit</th><th>Model</th><th class="num">As of</th><th>Tag</th></tr></thead><tbody>${tr}</tbody></table></div>${more}`);
}
function aimAssumptions(D) {
  const A = aimObj(D.plan_assumptions), o = [];
  Object.entries(A).forEach(([k, v]) => {
    if (v && typeof v === 'object') o.push(`${k.replace(/^A_/, '').replace(/_/g, ' ')}: ${Object.entries(v).filter(([kk]) => kk !== 'note').map(([kk, vv]) => `${kk.replace(/_/g, ' ')} ${typeof vv === 'number' ? vv.toLocaleString('en-US') : vv}`).join(', ')}${v.note ? ` — ${v.note}` : ''}`);
    else o.push(`${k.replace(/_/g, ' ')}: ${v}`);
  });
  return o;
}
function aimPlansPage(D, lab) {
  const P = aimArr(D.plans).filter(p => p.lab === lab);
  if (!P.length) return '<p class="cv-note">No plans for this lab in the research file.</p>';
  const keys = aimKeys(P).concat(aimKeys(aimArr(D.plan_events).filter(e => aimLabFromName(D, e.lab) === lab)));
  return aimTwo(aimLadderHtml(D, lab), aimValueHtml(D, lab)) + aimHistHtml(D, lab) + aimLimitsHtml(D, lab)
    + aimSrcFold(D, 'src-plans-' + lab, keys, aimNotes([D.plan_method, aimArr(D.gaps)[2]].concat(aimAssumptions(D))));
}

/* ---------- Capability per $ ---------- */
function aimScatterHtml(D, lab, board) {
  const C = aimObj(D.capability), rows = aimArr(C.rows).filter(r => aimFin(r.score)), xk = AIM.capx === 'cpt' ? 'cpt' : 'blend';
  const pts = rows.map(r => ({ x: xk === 'cpt' ? r.cost_per_task : r.blend, y: r.score, open: !!r.open, me: !!lab && r.lab === lab,
    color: lab && r.lab === lab ? 'var(--accent)' : aimCol(r.lab), label: aimShort(r.model),
    tip: `${aimLabName(D, r.lab)} · ${r.model} · AA ${r.score} (${r.version || ''}) · blended ${aimUsd(r.blend)} per 1M · ${aimTask(r.cost_per_task)} a task${r.open ? ' · open weights' : ''}` }));
  const off = pts.filter(p => !(aimFin(p.x) && p.x > 0)).length;
  const tog = aimSeg('aim-capx', xk, [['blend', 'Blended price'], ['cpt', 'Cost per task']], 'Horizontal axis');
  const lgItems = [lab ? { color: 'var(--accent)', label: aimLabName(D, lab), me: true } : null]
    .concat(AIM_LAB_ORDER.filter(l => l !== lab && rows.some(r => r.lab === l)).map(l => ({ color: aimCol(l), label: aimLabName(D, l) })))
    .concat(rows.some(r => !AIM_LAB_ORDER.includes(r.lab)) ? [{ color: 'var(--seg-mkt)', label: 'others' }] : [])
    .concat([{ band: true, dash: true, color: AIM_ORANGE, label: 'frontier: best score at or below each price' }]);
  return aimSec('scatter', `${aimHead('Capability per $', `Artificial Analysis Intelligence Index ${aimX(C.version || '')} vs ${xk === 'cpt' ? 'AA’s cost to run its tasks' : 'blended list price'} (log) · hollow = open weights`, tog)}
    ${aimChart({ kind: 'scatter', h: 300, pts, xlab: xk === 'cpt' ? '$ per AA task (log)' : 'blended $ per 1M tokens (log)', xfmt: xk === 'cpt' ? 'task' : 'usd', aria: 'Capability score against price' })}
    ${aimLegend(lgItems)}${off ? `<p class="aim-note">${off} run${off === 1 ? '' : 's'} without a ${xk === 'cpt' ? 'cost per task' : 'list price'} left off.</p>` : ''}`);
}
function aimCapTableHtml(D, lab) {
  const rows = aimArr(aimObj(D.capability).rows).filter(r => r.lab === lab && aimFin(r.score)).sort((a, b) => b.score - a.score);
  if (!rows.length) return aimSec('captbl', `${aimHead('This lab on the AA board', 'no Artificial Analysis rows')}`);
  const mx = Math.max(...rows.map(r => r.score));
  const tr = rows.map(r => `<tr><td class="n"><span class="aim-mn" data-tip="${aimX([r.model, r.note].filter(Boolean).join(' — '))}">${aimX(aimShort(r.model))}</span>${r.open ? ' <span class="aim-ow">open</span>' : ''}</td>
    <td class="aim-bc num"><span class="aim-bv2"><b>${r.score}</b></span><i class="aim-cb" style="width:${(r.score / mx * 100).toFixed(1)}%"></i></td><td class="num">${aimTask(r.cost_per_task)}</td><td class="num">${aimUsd(r.blend)}</td>
    <td class="num">${aimFin(r.cost_per_task) && r.cost_per_task > 0 ? Math.round(r.score / r.cost_per_task) : '—'}</td><td>${aimX(r.version || '')}</td></tr>`).join('');
  return aimSec('captbl', `${aimHead(`${aimX(aimLabName(D, lab))} on the AA board`, 'every run, best first · points per $1 = score ÷ cost per task')}
    <div class="aim-scroll"><table class="aim-tbl"><thead><tr><th>Model (effort)</th><th class="num">Score</th><th class="num">$ per task</th><th class="num">Blended</th><th class="num">Pts per $1</th><th>Version</th></tr></thead><tbody>${tr}</tbody></table></div>`);
}
function aimGapHtml(D) {
  const G = aimArr(aimObj(D.capability).gap_series).filter(g => aimFin(g.gap));
  if (!G.length) return '';
  const bars = G.map((g, i) => ({
    label: aimX(aimDate(g.date)), sub: aimX(g.version || ''), v: g.gap, txt: `${g.gap} pts${aimFin(g.frontier) && aimFin(g.open) ? ` <span class="muted">${g.frontier} vs ${g.open}</span>` : ''}`,
    cls: i && G[i - 1].version !== g.version ? 'vchg' : '', x: `<p>${aimX(g.note || '')}</p>${i && G[i - 1].version !== g.version ? '<p class="muted">A different index version from the row above: not comparable.</p>' : ''}`,
  }));
  return aimSec('gap', `${aimHead('Frontier vs open weights', 'the best closed score minus the best open-weight score · versions differ, so read within a version')}${aimBars(bars, { cls: 'aim-gbars' })}`);
}
function aimCapPage(D, lab) {
  const C = aimObj(D.capability);
  return aimScatterHtml(D, lab, false) + aimTwo(aimCapTableHtml(D, lab), aimGapHtml(D))
    + aimSrcFold(D, 'src-cap', aimKeys(C.gap_series), aimNotes([C.note, aimArr(D.gaps)[1], 'Cost per task is what Artificial Analysis paid to run its test set at list prices, so it counts tokens used as well as the price per token.']));
}

/* ---------- Lab economics ---------- */
const AIM_FIN_COLS = [                               // the size, what it is valued at and the multiple first: no sideways scroll for the read
  ['run_rate', 'Run-rate', 'Annualised revenue run-rate, $B, and its date'],
  ['value', 'Value', 'Market cap (TradingView, live) for a listed lab, else the last private valuation; for a segment, its parent'],
  ['value_rr', 'Value ÷ run-rate', 'Value ÷ the run-rate (E): cash and debt are not netted'],
  ['share', 'API spend share', 'Share of enterprise LLM API spend (Menlo Ventures)'],
  ['growth', 'Growth', 'Revenue growth as reported'], ['margin', 'Margin', 'Gross or operating margin as reported'],
  ['q_rev', 'Last quarter', 'Revenue in the latest reported quarter or half, $B'], ['cash_flow', 'Cash flow', 'Operating cash flow, burn or capex'],
  ['cash', 'Cash', 'Cash and short-term investments, $B'], ['commit', 'Commitments', 'Compute and infrastructure commitments'],
  ['users', 'Users', 'Users or customers as reported'],
];
function aimFinCell(D, r, k) {
  const v = r[k];
  if (k === 'value_rr') return aimFin(r.value_rr) ? `<b>${aimTimes(r.value_rr)}</b> ${aimTag('E')}` : '—';
  if (k === 'value') {
    if (Array.isArray(r.value_b) && aimFin(r.value_b[0])) {
      const live = Array.isArray(v) && /live/i.test(String(v[0] || ''));
      return `<b>${aimB(r.value_b[0])}</b>${Array.isArray(v) && v[1] && !live ? ` <span class="muted sm">${aimX(v[1])}</span>` : live ? ' <span class="muted sm">live</span>' : ''} ${aimTag(r.value_b[1])}`;
    }
    const L = aimLab(D, r.lab), t = L && aimArr(L.tickers)[0], m = t && aimObj(D.mkt)[t];
    if (Array.isArray(v) && v[0]) return `<span class="aim-cell1" data-tip="${aimX(String(v[0]))}">${aimX(String(v[0]))}</span>${m ? ` <span class="muted sm" data-tip="${aimX(`${t} market cap, TradingView`)}">parent ${aimB(m.mcap_b)}</span>` : ''}`;
    return '—';
  }
  if (!Array.isArray(v) || v[0] == null || v[0] === '') return '—';
  if (aimFin(v[0])) {
    const tag = v.length > 2 ? v[2] : v[1];
    const unit = k === 'share' ? `${v[0]}%` : aimB(v[0]);
    return `<b>${unit}</b>${v.length > 2 && v[1] ? ` <span class="muted sm">${aimX(v[1])}</span>` : ''} ${aimTag(tag)}`;
  }
  return `<span class="aim-cell1" data-tip="${aimX(String(v[0]))}">${aimX(String(v[0]))}</span> ${aimTag(v[1])}`;
}
function aimEconMxHtml(D, lab, sym) {
  const order = [lab].concat(AIM_PEERS.filter(x => x !== lab));
  const rows = order.map(id => aimArr(aimObj(D.fin).rows).find(r => r.lab === id) || (id === lab ? { lab: id, _none: true } : null)).filter(Boolean);
  const th = `<th class="n">Lab</th>${AIM_FIN_COLS.map(([, l, tip]) => `<th data-tip="${aimX(tip)}">${aimX(l)}</th>`).join('')}`;
  const tr = rows.map(r => {
    const L = aimLab(D, r.lab) || { name: r.lab }, par = aimParent(D, r.lab), me = r.lab === lab;
    const sub = r.lab === 'openai' ? 'private — press and counterparties’ filings' : L.status === 'private' ? 'private' : L.status === 'segment' ? 'in-house' : 'listed';
    const name = par && !(sym && par === sym) && !me ? `<a class="aim-co" data-aim-go="${aimX(par)}" data-cvgo="${aimX(par)}" data-tip="${aimX(`Open ${aimSym(par)} on AI models`)}">${aimX(L.name)}</a>` : `<b>${aimX(L.name)}</b>`;
    const lc = `<td class="n"><i class="aim-sw" style="background:${aimCol(r.lab)}"></i>${name}<small class="aim-lsub" data-tip="${aimX(r.note || L.note || '')}">${aimX(sub)}</small></td>`;
    if (r._none) return `<tr class="me">${lc}<td colspan="${AIM_FIN_COLS.length}" class="aim-none">Not in the research file’s lab economics.</td></tr>`;
    return `<tr class="${me ? 'me' : ''}">${lc}${AIM_FIN_COLS.map(([k]) => `<td class="${k === 'value_rr' || k === 'share' ? 'num' : ''}">${aimFinCell(D, r, k)}</td>`).join('')}</tr>`;
  }).join('');
  return aimSec('econ', `${aimHead('Lab economics', 'this lab first · every cell tagged R reported · P press · E our arithmetic · hover a cell for its full text')}
    <div class="aim-scroll"><table class="aim-tbl aim-fin"><thead><tr>${th}</tr></thead><tbody>${tr}</tbody></table></div>
    <p class="aim-note">${D.mkt_as_of ? `Market caps from TradingView, ${aimX(D.mkt_as_of)}. ` : ''}Value = what the market or the last round paid, never an estimate of worth.</p>`);
}
function aimShareBar(D, u, me) {
  const sh = Object.entries(aimObj(u.shares)).filter(([, v]) => aimFin(v) && v > 0).sort((a, b) => b[1] - a[1]);
  const tot = sh.reduce((a, [, v]) => a + v, 0) || 1;
  const segs = sh.map(([k, v]) => {
    const id = aimLabFromName(D, k), w = v / Math.max(1, tot) * 100;
    return `<i class="aim-shs${id && id === me ? ' me' : ''}" style="width:${w.toFixed(1)}%;background:${id ? aimCol(id) : 'var(--seg-mkt)'}" data-tip="${aimX(`${k}: ${Math.round(v * 100)}%`)}">${w >= 9 ? `${aimX(k.length > 10 ? k.slice(0, 9) + '…' : k)} ${Math.round(v * 100)}%` : w >= 5 ? `${Math.round(v * 100)}%` : ''}</i>`;
  }).join('');
  return aimTap('aim-shr', `<span class="aim-shk"><b>${aimX(u.period)}</b><small>${aimX(u.source)}</small></span><span class="aim-sht">${segs}</span>`,
    `<p>${aimX(u.metric)}: ${sh.map(([k, v]) => `${aimX(k)} ${Math.round(v * 100)}%`).join(' · ')} ${aimTag(u.tag)}</p>${u.note ? `<p class="muted">${aimX(u.note)}</p>` : ''}`);
}
function aimShareHtml(D, lab) {
  const U = aimArr(aimObj(D.fin).usage_share);
  if (!U.length) return '';
  const main = U.filter(u => /spend share/i.test(u.metric || '') && u.source === 'Menlo'), rest = U.filter(u => !main.includes(u));
  return aimSec('share', `${aimHead('Usage share', 'enterprise LLM API spend by lab (Menlo Ventures) · tap a bar for the figures')}<div class="aim-shb">${main.map(u => aimShareBar(D, u, lab)).join('')}</div>`
    + (rest.length ? aimFold('share-rest', `+ ${rest.length} more usage reads (production usage, coding, OpenRouter)`, `<div class="aim-shb">${rest.map(u => aimShareBar(D, u, lab)).join('')}</div>`) : ''));
}
function aimTokStmtHtml(D) {
  const T = aimArr(aimObj(D.fin).token_statements);
  if (!T.length) return '';
  const tr = T.map(t => `<tr><td class="n"><b>${aimX(t.lab)}</b></td><td>${aimX(aimDate(t.date))}</td><td><span class="aim-cell1" data-tip="${aimX([t.metric, t.note].filter(Boolean).join(' — '))}">${aimX(t.metric)}</span></td><td class="num"><b>${aimFin(t.v) ? t.v.toLocaleString('en-US') : '—'}</b> <span class="muted sm">${aimX(t.unit || '')}</span></td><td>${aimTag(t.tag)}</td></tr>`).join('');
  return aimFold('tok-stmt', `+ Tokens the labs say they serve (${T.length})`, `<div class="aim-scroll"><table class="aim-tbl"><thead><tr><th>Lab</th><th>Date</th><th>Metric</th><th class="num">Value</th><th>Tag</th></tr></thead><tbody>${tr}</tbody></table></div>`);
}
function aimEconPage(D, lab, sym) {
  const F = aimObj(D.fin);
  return aimEconMxHtml(D, lab, sym) + aimShareHtml(D, lab) + aimTokStmtHtml(D)
    + aimSrcFold(D, 'src-econ', aimKeys([F.usage_share, F.token_statements]), aimNotes(aimArr(F.rows).map(r => `${aimLabName(D, r.lab)}: ${r.note || ''}`)));
}

/* ---------- Outlook ---------- */
function aimOutlookChartHtml(D, lab) {
  const now = aimNow(D), O = aimObj(D.outlook), years = aimArr(O.years), S = aimObj(aimObj(D.series)[lab]);
  const lines = AIM_TIERS.filter(([t]) => aimArr(S[t]).length).map(([t, name]) => ({ key: t, color: AIM_TIER_COL[t], focus: t === 'frontier', step: true, end: now,
    pts: aimArr(S[t]).map(p => [p[0], p[1], `${name} · ${aimShort(p[2])} · blended ${aimUsd(p[1])} · from ${aimY2s(p[0])}`]) }));
  const fl = aimObj(O.frontier_list), fc = aimObj(O.fixed_capability), bands = [];
  if (aimArr(fl.base).length) bands.push(aimBandOf(fl, 'var(--text)', 'Best model’s list price', true, now, years));
  if (aimArr(fc.base).length) bands.push(aimBandOf(fc, AIM_ORANGE, 'Price of today’s best capability', false, now, years));
  if (!lines.length && !bands.length) return '';
  const x1 = now + Math.max(1, years.length - 1) + 0.15;
  const lg = aimLegend(lines.map(l => ({ color: l.color, label: AIM_TIER_LAB[l.key], me: l.focus })).concat([
    bands.length ? { band: true, dash: true, color: 'var(--text)', label: 'Best model (industry), base −8%/yr, range −25% to +10%', tip: fl.note || '' } : null,
    bands.length > 1 ? { band: true, color: AIM_ORANGE, label: 'Today’s capability, 4.7× to 20.7× cheaper a year', tip: fc.note || '' } : null]));
  return aimSec('ochart', `${aimHead('Past → now → ' + aimX(years[years.length - 1] || '2030'), `${aimX(aimLabName(D, lab))} by tier so far; two industry paths to ${aimX(years[years.length - 1] || '2030')} (E) · blended $ per 1M, log`)}
    ${aimChart({ h: 250, x0: 2023, x1, now, lines, bands, ymin: 1e-4, aria: 'Price history per tier and the outlook bands' })}${lg}`);
}
function aimPerTaskHtml(D) {
  const O = aimObj(D.outlook), F = aimTwoFacts(D, AIM_REF_LABS), yrs = F.years;
  if (!F.spend.length || !F.g.length) return '';
  const rowT = F.g.map((g, i) => ({ label: aimX(yrs[i] || ''), v: g, txt: aimTimes(g) }));
  const rowS = F.spend.map((s, i) => ({ label: aimX(yrs[i] || ''), v: s, txt: aimUsd(s) }));
  return aimSec('pertask', `${aimHead('Spend per task', 'tokens per frontier task keep rising, so a task costs more even as tokens get cheaper (E)')}
    ${aimTwo(`<div><h5 class="aim-h5">Tokens per task, × 2026</h5>${aimBars(rowT)}</div>`, `<div><h5 class="aim-h5">Spend per task at the best model’s base price</h5>${aimBars(rowS)}</div>`)}
    ${aimTap('aim-why', '<span class="aim-wl">Why spend per task rises</span>', `<p>${aimX(aimObj(O.per_task).note || '')}</p>`)}`);
}
function aimStudiesHtml(D) {
  const S = aimArr(aimObj(D.outlook).studies);
  if (!S.length) return '';
  const bars = S.map(s => {
    const f = aimObj(s.factor_per_year), lo = aimFin(f.lo) ? f.lo : aimFin(f.mid) ? f.mid : null, hi = aimFin(f.hi) ? f.hi : aimFin(f.mid) ? f.mid : null;
    return { label: aimX(s.who), sub: aimX(aimDate(s.date)), lo, hi, txt: lo === null ? '—' : `${lo !== hi ? `${aimTimes(lo).replace('×', '')}–` : ''}${aimTimes(hi)}/yr`,
      x: `<p><b>Method:</b> ${aimX(s.method || '')}</p><p><b>Finding:</b> ${aimX(s.finding || '')}</p>${s.note ? `<p class="muted">${aimX(s.note)}</p>` : ''}` };
  });
  return aimSec('studies', `${aimHead('How fast a fixed capability gets cheaper', 'each study’s factor per year, log scale · tap for its method')}${aimBars(bars, { log: true, lmin: 1, cls: 'aim-lbars' })}`);
}
function aimHardwareHtml(D) {
  const Hw = aimArr(aimObj(D.outlook).hardware).slice().sort((a, b) => String(b.date || '').localeCompare(String(a.date || '')));
  if (!Hw.length) return '';
  const row = h => ({ label: `${aimX(h.vendor)}`, sub: `${aimX(h.from)} → ${aimX(h.to)}`, v: aimFin(h.factor) ? h.factor : null, txt: aimFin(h.factor) ? `${aimTimes(h.factor)} <span class="muted">${aimX(h.metric || '')}</span>` : '<span class="muted">no figure</span>',
    x: `<p>${aimX(h.claim || '')} (${aimX(aimDate(h.date))}) ${aimTag(h.tag)}</p>${h.note ? `<p class="muted">${aimX(h.note)}</p>` : ''}` });
  const head = Hw.slice(0, 8).map(row), rest = Hw.slice(8).map(row);
  return aimSec('hw', `${aimHead('Hardware roadmap claims', 'cost per token, tokens per watt and per GPU, as vendors state them (R for the vendor, not verified) · log scale')}${aimBars(head, { log: true, lmin: 1, cls: 'aim-lbars' })}`
    + (rest.length ? aimFold('hw-rest', `+ ${rest.length} earlier claims`, aimBars(rest, { log: true, lmin: 1, cls: 'aim-lbars' })) : ''));
}
function aimDemandHtml(D) {
  const Dm = aimArr(aimObj(D.outlook).demand), g = Dm.filter(d => /^Google monthly tokens/i.test(d.what || '') && aimFin(d.v)).sort((a, b) => String(a.date).localeCompare(String(b.date)));
  if (!Dm.length) return '';
  const bars = g.map(d => ({ label: aimX(aimDate(d.date)), v: d.v, txt: `${d.v.toLocaleString('en-US')}T`, tip: d.what }));
  const rest = Dm.filter(d => !g.includes(d));
  const lst = `<ul class="aim-notes">${rest.map(d => `<li><b>${aimX(aimDate(d.date))}</b> · ${aimX(d.what)}: <b>${aimFin(d.v) ? d.v.toLocaleString('en-US') : '—'}</b> ${aimX(d.unit || '')}</li>`).join('')}</ul>`;
  return aimSec('demand', `${aimHead('Token demand', g.length ? `Google’s monthly tokens processed, trillions, log scale: ${aimX(g[0].v.toLocaleString('en-US'))}T → ${aimX(g[g.length - 1].v.toLocaleString('en-US'))}T` : 'tokens served')}${bars.length ? aimBars(bars, { log: true, lmin: 1, cls: 'aim-lbars' }) : ''}`
    + (rest.length ? aimFold('demand-rest', `+ ${rest.length} more demand reads`, lst) : ''));
}
function aimMeans(D, lab) {                           // "what it means for this company": sentences computed from the file (E)
  const K = aimObj(aimObj(D.kpis)[lab]), name = aimLabName(D, lab), F = aimTwoFacts(D, AIM_REF_LABS), out = [];
  if (K.flag) out.push(`${name}’s flagship ${aimShort(K.flag.model)} lists at ${aimInOut(K.flag.in, K.flag.out)} per 1M tokens${K.trend ? `; its frontier tier has moved ${aimPct(K.trend.pct_per_year, 1)} a year over ${K.trend.n} prices since ${Math.floor(K.trend.span[0])}` : ''}.`);
  if (aimFin(F.factor) && F.fcb.length > 1) out.push(`A fixed capability gets ~${Math.round(F.factor)}× cheaper a year on the base path: what costs ${aimUsd(F.fcb[0])} per 1M tokens today costs ${aimUsd(F.fcb[1])} next year, so revenue per token holds only while ${name} sells the newest tier.`);
  const own = aimArr(D.vs_ago).filter(v => v.lab === lab && v.y1 && aimFin(v.y1.pct) && v.y1.pct < 0).sort((a, b) => a.y1.pct - b.y1.pct)[0];
  if (own) out.push(`Its own like-for-like prices fall: ${aimShort(own.now.model)} is ${aimPct(own.y1.pct)} vs ${aimShort(own.y1.model)} a year ago (${(AIM_TIER_LAB[own.tier] || '').toLowerCase()} tier).`);
  if (aimFin(F.spendX)) out.push(`Spend per frontier task rises ~${aimTimes(F.spendX)} by ${F.years[F.years.length - 1]} on the base path (tokens per task ${aimTimes(F.g[F.g.length - 1])}): more tokens per job, not cheaper jobs.`);
  const men = aimArr(aimObj(D.fin).usage_share).filter(u => u.source === 'Menlo' && /spend share/i.test(u.metric || '')).slice(-1)[0];
  const key = men && Object.keys(aimObj(men.shares)).find(k => aimLabFromName(D, k) === lab);
  if (key) out.push(`${name} had ${Math.round(men.shares[key] * 100)}% of enterprise LLM API spend in ${men.period} (Menlo Ventures).`);
  if (K.plan) out.push(`Its best plan returns up to ${aimTimes(K.plan.value_hi)} its price in API-equivalent tokens (E): heavy subscribers are served well below list price.`);
  return out;
}
function aimOutlookPage(D, lab) {
  const O = aimObj(D.outlook), means = aimMeans(D, lab);
  const mean = means.length ? aimSec('means', aimTap('aim-why aim-means', `<span class="aim-wl">What it means for ${aimX(aimLabName(D, lab))}</span><span class="muted"> — ${means.length} points, our reading (E)</span>`, `<ul class="aim-notes">${means.map(t => `<li>${aimX(t)}</li>`).join('')}</ul>`)) : '';
  return mean + aimOutlookChartHtml(D, lab) + aimPerTaskHtml(D) + aimTwo(aimStudiesHtml(D), aimDemandHtml(D)) + aimHardwareHtml(D)
    + aimSrcFold(D, 'src-outlook', aimKeys([O.studies, O.hardware, O.demand]), aimNotes([O.method, aimObj(O.fixed_capability).note, aimObj(O.frontier_list).note, aimObj(O.per_task).note]));
}

/* ---------- the company page ---------- */
function aimNoneHtml(D, sym) {
  const syms = AIM_COVERED.filter(s => s !== 'GOOG' && s !== '9988.HK');
  const links = syms.map(s => `<a class="aim-co" data-aim-go="${aimX(s)}" data-cvgo="${aimX(s)}" data-tip="Open ${aimX(aimSym(s))} on AI models">${aimX(aimSym(s))}</a>`).join(' ');
  return `<h3>AI models</h3><p class="cv-note aim-none">${sym ? `<b>${aimX(aimSym(sym))}</b> has no AI lab on this page. ` : ''}It covers the labs’ listed parents: <span class="aim-cos">${links}</span></p>`
    + '<p class="cv-note aim-none">Every live model and every plan, for all labs: <a href="#" data-cvboard="tokens">All companies ▸ Token prices →</a> · <a href="#" data-cvboard="aiplans">AI plans →</a></p>';
}
function aimHashPg() {                              // &apg=<page> in the hash now, else in the hash the page booted on
  let h = '';
  try { h = String((typeof location !== 'undefined' && location.hash) || ''); } catch (e) { h = ''; }
  const m = /[#&?]apg=([a-z]+)/.exec(h) || /[#&?]apg=([a-z]+)/.exec(AIM.boot || '');
  return m && AIM_PG_IDS.includes(m[1]) ? m[1] : null;
}
function aimPg() {
  if (!AIM.pg) { const h = aimHashPg(), s = aimLsGet(AIM_LS_PG); AIM.pg = h || (AIM_PG_IDS.includes(s) ? s : 'prices'); }
  return AIM_PG_IDS.includes(AIM.pg) ? AIM.pg : 'prices';
}
function aimPageHtml(sym, D) {
  if (!D) return '<h3>AI models</h3><p class="cv-note">The AI models data (labs.json) could not be loaded — try again in a moment.</p>';
  const lab = aimLabOf(D, sym);
  if (!lab || !aimLab(D, lab)) return aimNoneHtml(D, sym);
  const pg = aimPg();
  aimNs('p');
  const body = pg === 'plans' ? aimPlansPage(D, lab) : pg === 'cap' ? aimCapPage(D, lab) : pg === 'econ' ? aimEconPage(D, lab, sym) : pg === 'outlook' ? aimOutlookPage(D, lab) : aimPricesPage(D, lab);
  return `<div class="aim-body${aimTxtAll() ? ' aim-all' : ''}" data-aim-lab="${aimX(lab)}" data-aim-page="${pg}">${aimHeadHtml(D, lab, sym)}${aimNavHtml(pg)}<div class="aim-page" id="aim-page" role="tabpanel">${body}</div></div>`;
}

/* ---------- the two All companies boards ---------- */
function aimBoardTop(D, title, sub, me) {
  return `<div class="aim-btop">${aimHead(title, `${sub}${me ? ` · ${aimX(aimLabName(D, me))} highlighted` : ''}`)}${aimTxtHtml()}</div>`;
}
function aimFrontierAllHtml(D, me) {
  const now = aimNow(D), labs = AIM_LAB_ORDER.filter(l => aimArr(aimObj(aimObj(D.series)[l]).frontier).length);
  const lines = labs.map(l => aimFlagLine(D, l, me, now));
  const xs = lines.reduce((a, l) => a.concat(l.pts.map(p => p[0])), []);
  if (!xs.length) return '';
  const lg = aimLegend(lines.map(l => ({ l, p: l.pts[l.pts.length - 1] })).sort((a, b) => b.p[1] - a.p[1]).map(({ l, p }) => ({ color: l.color, label: aimLabName(D, l.key), v: aimUsd(p[1]), me: l.focus, tip: aimShort(p[2]) })));
  return aimSec('fall', `${aimHead('Frontier price, every lab', 'each lab’s best regular model, blended $ per 1M, log scale')}${aimChart({ h: 250, x0: Math.floor(Math.min(...xs)), x1: now + 0.12, now, lines, bands: [], aria: 'Frontier list price per lab over time' })}${lg}`);
}
function aimDeclineHtml(D, me) {
  const R = aimArr(D.decline).slice().sort((a, b) => a.pct_per_year - b.pct_per_year);
  if (!R.length) return '';
  const bars = R.map(d => ({ label: `${aimX(aimLabName(D, d.lab))}`, sub: aimX(AIM_TIER_LAB[d.tier] || d.tier), v: d.pct_per_year, txt: `${aimPct(d.pct_per_year, Math.abs(d.pct_per_year) < 10 ? 1 : 0)}/yr`, me: d.lab === me,
    cls: d.pct_per_year < 0 ? 'cut' : 'up', tip: `${d.n} list prices, ${aimY2s(d.span[0])} to ${aimY2s(d.span[1])}: annual change of a log-linear fit` }));
  return aimSec('decline', `${aimHead('Decline by lab', 'annual change of a log-linear fit per lab × tier (≥ 4 prices over ≥ 1.5 years) · bars capped at ±100%')}${aimBars(bars, { cap: 100, cls: 'aim-dbars' })}`);
}
function aimBoardTokensHtml(D, S) {
  const me = S ? aimLabOf(D, S.symbol) : null;
  const rows = aimArr(D.lineup_now).slice().sort((a, b) => aimLabRank(a.lab) - aimLabRank(b.lab) || aimTierRank(a.tier) - aimTierRank(b.tier) || (b.blend || 0) - (a.blend || 0));
  return aimBoardTop(D, 'Token prices', `every lab’s list prices, ${aimX(D.as_of || '')} · a row opens the lab’s listed parent on AI models`, me)
    + aimTwoHtml(D, me, 'board') + aimTwo(aimFrontierAllHtml(D, me), aimDeclineHtml(D, me))
    + aimMxHtml('b-lineup', { title: 'Every live model', sub: 'list prices today, $ per 1M tokens', cols: aimLineupCols(D, true), rows, unit: 'models', me, limit: AIM_ROWS, go: r => aimParent(D, r.lab), pg: 'prices' })
    + aimSrcFold(D, 'src-btok', aimKeys(aimArr(D.models).filter(m => rows.some(r => r.id === m.id))), aimNotes([aimArr(D.gaps)[0], 'Blended = (3 × input + output) ÷ 4, USD per 1M tokens. DeepSeek and Moonshot have no listed parent, so their rows open nothing.']));
}
function aimPlanEventsHtml(D, me) {
  const E = aimArr(D.plan_events).slice().sort((a, b) => String(b.date).localeCompare(String(a.date)));
  if (!E.length) return '';
  return aimSec('pev', `${aimHead('Plan events', 'more or less compute for the price, every lab, newest first')}<div class="aim-rail">${E.map(e => {
    const eff = aimEffect(e.effect), lab = aimLabFromName(D, e.lab);
    return aimTap('aim-hi ' + eff + (lab && lab === me ? ' me' : ''), `<span class="aim-evd">${aimX(aimDate(e.date))}</span><span class="aim-eff ${eff}" data-tip="${aimX(AIM_EFF[eff][1])}">${AIM_EFF[eff][0]} ${aimX(eff)}</span><span class="aim-evt"><i class="aim-sw" style="background:${aimCol(lab)}"></i><b>${aimX(e.lab)}</b> <span class="muted aim-1t">${aimX(e.what)}</span></span>`,
      `<p>${aimX(e.what)}</p><p class="muted">Effect: ${aimX(e.effect || '—')} ${aimTag(e.tag)}</p>`);
  }).join('')}</div>`);
}
function aimBoardPlansHtml(D, S) {
  const me = S ? aimLabOf(D, S.symbol) : null, rows = aimPlanRows(D).sort((a, b) => aimLabRank(a.lab) - aimLabRank(b.lab) || (a.usd_mo == null ? 1e9 : a.usd_mo) - (b.usd_mo == null ? 1e9 : b.usd_mo));
  return aimBoardTop(D, 'AI plans', 'every consumer and coding plan: price, the lab’s own usage multiple, API value and value per $1 · a row opens the lab on AI models ▸ Plans', me)
    + aimMxHtml('b-plans', { title: '', cols: aimPlanCols(D, rows), rows, unit: 'plans', me, limit: AIM_ROWS, go: r => aimParent(D, r.lab), pg: 'plans' })
    + aimPlanEventsHtml(D, me)
    + aimSrcFold(D, 'src-bplans', aimKeys([D.plans, D.plan_events]), aimNotes([D.plan_method, aimArr(D.gaps)[2]].concat(aimAssumptions(D))));
}
const AIM_BOARDS = [
  { id: 'tokens', label: 'Token prices', order: 80, html: aimBoardTokensHtml, count: D => String(aimArr(D.lineup_now).length) },
  { id: 'aiplans', label: 'AI plans', order: 85, html: aimBoardPlansHtml, count: D => String(aimArr(D.plans).length) },
];

/* ---------- paint, hooks ---------- */
function aimBootUrl() {                             // the URL the page was opened with: app.js rewrites the hash (#home) before this file runs
  try {
    const n = typeof performance !== 'undefined' && performance.getEntriesByType ? performance.getEntriesByType('navigation')[0] : null;
    return n && n.name ? String(n.name) : '';
  } catch (e) { return ''; }
}
function aimDev() {                                 // preview: &dev=1 once in this tab (kept for the tab's session: company.js drops it from the hash) or localStorage cv.dev=1
  if (AIM.dev) return true;
  try {
    if (/[#&?]dev=1\b/.test(String(location.href || '') + ' ' + AIM.boot)) { AIM.dev = true; try { sessionStorage.setItem('cv.dev', '1'); } catch (e) { /* blocked */ } }
    else if (localStorage.getItem('cv.dev') === '1' || (typeof sessionStorage !== 'undefined' && sessionStorage.getItem('cv.dev') === '1')) AIM.dev = true;
  } catch (e) { /* no location / storage */ }
  return AIM.dev;
}
const aimOn = () => AIM_LIVE || aimDev();
function aimVisible(box) {
  if (typeof CV === 'object' && CV && typeof CV.sec === 'string') return CV.sec === 'ai';
  return !!(box && box.offsetParent !== null);
}
function aimBtn(S) {                                  // the sub-tab button shows only for the labs' listed parents (and only when live or in preview)
  if (typeof document === 'undefined' || !document.querySelectorAll) return;
  const on = !!(S && aimOn() && AIM_COVERED.includes(S.symbol));
  document.querySelectorAll('.cv-subnav [data-cvsec="ai"]').forEach(b => { b.hidden = !on; b.classList.toggle('aim-on', on); });
}
function aimPaint() {
  const box = document.getElementById('cv-aim'), S = AIM.S;
  if (!box || !S) return;
  aimBind(box);
  if (box.dataset.aimSym !== S.symbol) Object.values(AIM.mx).forEach(C => { C.menu = null; });
  box.innerHTML = aimPageHtml(S.symbol, AIM.D);
  box.dataset.aimSym = S.symbol;
  box.dataset.aimPg = aimPg();
  aimDrawCharts(box);
  aimSyncHash();
}
function aimRender(S) {
  if (!S) return;
  AIM.S = S;
  aimDev();
  aimBtn(S);
  aimBoardsReg();
  const box = typeof document !== 'undefined' ? document.getElementById('cv-aim') : null;
  if (!box || !aimVisible(box)) return;              // nothing is fetched until the AI models tab shows (aimRedraw paints then)
  if (!aimOn()) {                                    // not live and not in preview: the hidden tab sends a stray link to Overview
    setTimeout(() => { if (typeof CV === 'object' && CV && CV.sec === 'ai' && typeof cvSetSec === 'function') cvSetSec('overview'); }, 0);
    return;
  }
  if (box.dataset.aimSym === S.symbol && box.dataset.aimPg === aimPg() && box.querySelector('.aim-body, .aim-none')) return;   // already painted
  if (AIM.D === null) AIM.P = null;                  // the last load failed: try again
  const tok = ++AIM.tok;
  if (AIM.D === undefined) box.innerHTML = '<h3>AI models</h3><div class="cv-skel">Loading the model economics…</div>';
  aimLoad().then(() => { if (tok !== AIM.tok) return; aimBtn(AIM.S); aimTry(aimPaint); aimBrdCounts(); });
}
function aimRedraw() {
  if (!AIM.S) return;
  const box = document.getElementById('cv-aim');
  if (!box || box.offsetParent === null) return;    // pane hidden: drawn when shown (cvShowPane calls this again)
  if (box.dataset.aimSym !== AIM.S.symbol || box.dataset.aimPg !== aimPg() || !box.querySelector('.aim-body, .aim-none')) { aimRender(AIM.S); return; }
  aimDrawCharts(box);
  Object.keys(AIM.mx).forEach(id => { if (AIM.mx[id].menu) aimPlace(id); });
}
function aimSyncHash() {                            // keep &apg=<page> in the hash while this tab shows (company.js drops unknown keys on its next sync; memory keeps the page)
  try {
    if (typeof location === 'undefined' || !/^#company=/.test(location.hash) || !(typeof CV === 'object' && CV && CV.sec === 'ai')) return;
    if (typeof document !== 'undefined' && !document.querySelector('#cv-aim .aim-body')) return;   // a company with no lab here: no page to keep
    const pg = aimPg(), h = location.hash.replace(/&apg=[a-z]+/, '') + (pg === 'prices' ? '' : '&apg=' + pg);
    if (h !== location.hash) history.replaceState(history.state, '', h);
  } catch (e) { /* file:// */ }
}
function aimSetPg(id) {
  if (!AIM_PG_IDS.includes(id)) return;
  AIM.pg = id;
  aimLsSet(AIM_LS_PG, id);
  const box = document.getElementById('cv-aim');
  if (!box) return;
  aimTry(aimPaint);
  const nav = box.querySelector('.aim-navl'), host = document.getElementById('company-view');
  if (nav && host && host.contains(nav)) {            // keep the chip line in view
    const top = host.querySelector('.cv-top'), y = nav.getBoundingClientRect().top - host.getBoundingClientRect().top + host.scrollTop - (top ? top.offsetHeight : 0) - 8;
    if (host.scrollTop > y) host.scrollTop = Math.max(0, y);
  }
  const b = box.querySelector(`[data-aim-pgb="${id}"]`);
  if (b && b.focus) b.focus({ preventScroll: true });
}
function aimSetTxt(mode) {
  AIM.txt = mode === 'all' ? 'all' : 'pic';
  aimLsSet(AIM_LS_TXT, AIM.txt);
  document.querySelectorAll('.aim-body, .aim-brd').forEach(el => el.classList.toggle('aim-all', AIM.txt === 'all'));
  document.querySelectorAll('[data-aim-txt]').forEach(b => { const on = b.dataset.aimTxt === AIM.txt; b.classList.toggle('on', on); b.setAttribute('aria-pressed', String(on)); });   // .cv-chip.on: the site's selected chip
}
function aimRepaintSec(id, html) {                    // one section in place (a toggle), its charts drawn at their width
  const el = document.getElementById('aim-s-' + id);
  if (!el || !html) return;
  el.outerHTML = html;
  aimDrawCharts(document.getElementById('aim-s-' + id));
}
function aimSecHtml(id, root) {                       // the builder for a toggled section, on the company page or a board
  const D = AIM.D, brd = root && root.dataset && root.dataset.aimBrd;
  if (!D) return '';
  const lab = brd ? (AIM.brd[brd] && AIM.brd[brd].S ? aimLabOf(D, AIM.brd[brd].S.symbol) : null) : AIM.S ? aimLabOf(D, AIM.S.symbol) : null;
  AIM.ns = brd ? 'b' + brd : 'p';
  if (id === 'steps') return lab ? aimStepsHtml(D, lab) : '';
  if (id === 'scatter') return aimScatterHtml(D, lab, !!brd);
  return '';
}
function aimOpen(sym, pg) {                           // a row or link: that company on the AI models tab (Overview when not covered)
  if (!sym || typeof CV !== 'object' || !CV || typeof cvGo !== 'function') return false;
  const sec = AIM_COVERED.includes(sym) ? 'ai' : 'overview';
  if (pg && AIM_PG_IDS.includes(pg)) { AIM.pg = pg; aimLsSet(AIM_LS_PG, pg); }
  if (CV.S && CV.S.symbol === sym && typeof cvSetSec === 'function') { cvSetSec(sec); return true; }
  CV.sec = sec;                                       // cvGo writes the new entry's hash from CV.sec
  cvGo(sym);
  return true;
}
function aimClick(e) {
  const t = e.target && e.target.closest ? e.target : null;
  if (!t) return;
  const root = e.currentTarget && e.currentTarget.querySelector ? e.currentTarget : null;
  const pb = t.closest('[data-aim-pgb]');
  if (pb) { e.preventDefault(); aimSetPg(pb.dataset.aimPgb); return; }
  const tx = t.closest('[data-aim-txt]');
  if (tx) { e.preventDefault(); aimSetTxt(tx.dataset.aimTxt); return; }
  const tap = t.closest('[data-aim-tap]');
  if (tap) { e.preventDefault(); const w = tap.closest('.aim-tap'); if (w) { const open = w.classList.toggle('open'); tap.setAttribute('aria-expanded', String(open)); } return; }
  const mt = t.closest('[data-aim-metric]');
  if (mt) { e.preventDefault(); AIM.metric = mt.dataset.aimMetric; aimRepaintSec('steps', aimTry(() => aimSecHtml('steps', root), '')); return; }
  const cx = t.closest('[data-aim-capx]');
  if (cx) { e.preventDefault(); AIM.capx = cx.dataset.aimCapx; aimRepaintSec('scatter', aimTry(() => aimSecHtml('scatter', root), '')); return; }
  const mo = t.closest('[data-aim-more]');
  if (mo) {
    e.preventDefault();
    const id = mo.dataset.aimMore;
    AIM.more[id] = !AIM.more[id];
    if (id === 'limits') { const D = AIM.D, lab = AIM.S && aimLabOf(D, AIM.S.symbol); if (D && lab) aimRepaintSec('limits', aimTry(() => aimLimitsHtml(D, lab), '')); }
    else aimMxRepaint(id, `[data-aim-more="${id}"]`);
    return;
  }
  const one = t.closest('.aim-1l');
  if (one && !t.closest('a, button, input, label, select')) { one.classList.toggle('open'); return; }
  const el = t.closest('[data-aim-cm], [data-aim-cmx], [data-aim-sort], [data-aim-unf], [data-aim-unsort]');
  if (el) {
    e.preventDefault();
    const d = el.dataset;
    if (d.aimCm) { const [id, k] = d.aimCm.split(':'), C = aimMxState(id); C.menu = C.menu === k ? null : k; aimMxRepaint(id, C.menu ? '.aim-cm-x' : `[data-aim-cm="${id}:${k}"]`); return; }
    if (d.aimCmx) { const id = d.aimCmx, C = aimMxState(id), k = C.menu; C.menu = null; aimMxRepaint(id, k ? `[data-aim-cm="${id}:${k}"]` : null); return; }
    if (d.aimSort) { const [id, dir] = d.aimSort.split(':'), C = aimMxState(id); C.sort = C.menu; C.sd = dir === 'asc' ? 1 : -1; aimMxSave(); aimMxRepaint(id, `[data-aim-sort="${id}:${dir}"]`); return; }
    if (d.aimUnsort) { const C = aimMxState(d.aimUnsort); C.sort = null; aimMxSave(); aimMxRepaint(d.aimUnsort); return; }
    if (d.aimUnf) { const [id, k] = d.aimUnf.split(':'), C = aimMxState(id); if (k === '*') C.f = {}; else delete C.f[k]; aimMxSave(); aimMxRepaint(id); }
    return;
  }
  const go = t.closest('[data-aim-go]');
  if (go && !t.closest('input, label, select')) {     // a row or a lab link: that company on AI models (the layer's own cvGo must not run too)
    if (aimOpen(go.dataset.aimGo, go.dataset.aimGopg)) { e.preventDefault(); e.stopPropagation(); }
  }
}
function aimChange(e) {
  const t = e.target;
  if (!t || !t.dataset || !t.dataset.aimTick) return;
  const [id, k] = t.dataset.aimTick.split(':'), C = aimMxState(id), s = new Set(Array.isArray(C.f[k]) ? C.f[k] : []);
  if (t.checked) s.add(t.value); else s.delete(t.value);
  if (s.size) C.f[k] = [...s]; else delete C.f[k];
  aimMxSave();
  aimMxRepaint(id, `[data-aim-tick="${id}:${k}"][value="${typeof CSS !== 'undefined' && CSS.escape ? CSS.escape(t.value) : t.value}"]`);
}
function aimInput(e) {
  const t = e.target;
  if (!t || !t.dataset || !t.dataset.aimQ) return;
  clearTimeout(AIM._qT);
  AIM._qT = setTimeout(() => {
    const [id, k] = t.dataset.aimQ.split(':'), C = aimMxState(id), q = t.value.trim();
    if (q) C.f[k] = { q }; else delete C.f[k];
    aimMxSave();
    aimMxRepaint(id, `[data-aim-q="${id}:${k}"]`);
    const f = document.querySelector(`#aim-mx-${id} [data-aim-q="${id}:${k}"]`);
    if (f && f.setSelectionRange) { const n = f.value.length; f.setSelectionRange(n, n); }
  }, 220);
}
function aimKeydown(e) {                              // Enter / Space opens a one-line text; ← → move along the page chips
  const t = e.target;
  if (!t || !t.classList) return;
  if ((e.key === 'Enter' || e.key === ' ') && t.classList.contains('aim-1l')) { e.preventDefault(); t.classList.toggle('open'); return; }
  if ((e.key === 'ArrowRight' || e.key === 'ArrowLeft') && t.dataset && t.dataset.aimPgb) {
    const i = AIM_PG_IDS.indexOf(t.dataset.aimPgb), n = AIM_PG_IDS[(i + (e.key === 'ArrowRight' ? 1 : AIM_PG_IDS.length - 1)) % AIM_PG_IDS.length];
    e.preventDefault();
    aimSetPg(n);
  }
}
function aimFoldToggle(e) {                           // remember which folds are open across repaints
  const d = e.target;
  if (!d || !d.dataset || !d.dataset.aimFold) return;
  if (d.open) AIM.open.add(d.dataset.aimFold); else AIM.open.delete(d.dataset.aimFold);
}
function aimBind(box) {
  if (!box || !box.addEventListener || (box.dataset && box.dataset.aimBound)) return;
  if (box.dataset) box.dataset.aimBound = '1';
  box.addEventListener('click', aimClick);
  box.addEventListener('change', aimChange);
  box.addEventListener('input', aimInput);
  box.addEventListener('keydown', aimKeydown);
  box.addEventListener('toggle', aimFoldToggle, true);
}
/* boards: company.js hands an empty div and the open company (or null), and calls redraw() each time the board shows */
function aimBoardPaint(id) {
  const B = AIM.brd[id], def = AIM_BOARDS.find(b => b.id === id);
  if (!B || !B.el || !def) return;
  const el = B.el, D = AIM.D;
  if (!D) { el.innerHTML = '<div class="cv-empty">The AI models data (labs.json) could not be loaded — open the board again to retry.</div>'; return; }
  aimNs('b' + id);
  el.innerHTML = `<div class="aim-brd${aimTxtAll() ? ' aim-all' : ''}" data-aim-brd="${id}">${def.html(D, B.S)}</div>`;
  if (el.dataset) el.dataset.aimBrd = id;
  aimDrawCharts(el);
  aimBrdCounts();
}
function aimBoardRender(id, el, S) {
  if (!el) return;
  const key = id + '|' + (S ? S.symbol : '');
  AIM.brd[id] = { el, S: S || null, key };
  aimBind(el);
  if (AIM.D) { aimTry(() => aimBoardPaint(id)); return; }
  if (AIM.D === null) AIM.P = null;                   // a failed load is retried on the next open
  el.innerHTML = '<div class="cv-skel">Loading the model prices…</div>';
  aimTry(() => aimLoad().then(() => { const B = AIM.brd[id]; if (B && B.el === el && B.key === key) aimTry(() => aimBoardPaint(id)); }));
}
function aimBoardRedraw(id) {
  const B = AIM.brd[id];
  if (!B || !B.el || B.el.isConnected === false) return;
  aimDrawCharts(B.el);
}
function aimBrdCounts() {                             // chip counts once the file is in (a chip never fetches it)
  const host = typeof CV === 'object' && CV ? CV.el : null;
  if (!host || !AIM.D || !host.querySelector) return;
  AIM_BOARDS.forEach(b => {
    const chip = host.querySelector(`.cv-mkt-chips [data-cvboard="${b.id}"]`), n = aimTry(() => b.count(AIM.D), '');
    if (!chip || !n) return;
    const sp = chip.querySelector('.n');
    if (sp) sp.textContent = n; else chip.insertAdjacentHTML('beforeend', `<span class="n">${aimX(n)}</span>`);
  });
}
function aimBoardsReg() {                             // All companies ▸ Token prices · AI plans (only when live or in preview)
  if (typeof window === 'undefined' || !aimOn()) return;
  window.CV_BOARDS = window.CV_BOARDS || [];
  AIM_BOARDS.forEach(b => {
    if (window.CV_BOARDS.some(x => x && x.id === b.id)) return;
    window.CV_BOARDS.push({ id: b.id, label: b.label, order: b.order, count: () => (AIM.D ? aimTry(() => b.count(AIM.D), '') : ''), render: (el, S) => aimBoardRender(b.id, el, S), redraw: () => aimBoardRedraw(b.id) });
  });
}
if (typeof document !== 'undefined' && document.addEventListener) {
  document.addEventListener('keydown', e => {         // Esc closes an open column menu before the company page's own Esc (Back)
    if (e.key !== 'Escape') return;
    const id = Object.keys(AIM.mx).find(k => AIM.mx[k].menu && document.getElementById('aim-cm-' + k));
    if (!id) return;
    e.stopPropagation(); e.preventDefault();
    const k = AIM.mx[id].menu; AIM.mx[id].menu = null; aimMxRepaint(id, `[data-aim-cm="${id}:${k}"]`);
  }, true);
  document.addEventListener('click', e => {           // the sub-tab button: company.js repaints shown panes in a frame callback, which a
    const t = e.target && e.target.closest ? e.target.closest('.cv-subnav [data-cvsec="ai"]') : null;   // background tab never runs;
    if (t) setTimeout(() => aimTry(aimRedraw), 0);    // this paints the tab either way (aimRedraw is a no-op once painted)
  });
  document.addEventListener('click', e => {           // a click outside the open menu closes it
    const tgt = e.target;
    Object.keys(AIM.mx).forEach(id => {
      const C = AIM.mx[id], m = document.getElementById('aim-cm-' + id);
      if (!C.menu || !m || m.contains(tgt) || (tgt && tgt.closest && tgt.closest(`[data-aim-cm^="${id}:"]`))) return;
      C.menu = null; aimMxRepaint(id);
    });
  }, true);
}
if (typeof window !== 'undefined' && window.addEventListener) {
  window.addEventListener('hashchange', () => {      // a pasted or edited link with another &apg= on the same page
    const h = aimHashPg();
    if (!h || h === AIM.pg || !/[#&?]apg=/.test(String(location.hash || ''))) return;
    AIM.pg = h;
    if (typeof CV === 'object' && CV && CV.sec === 'ai' && AIM.S) aimTry(aimPaint);
  });
  window.addEventListener('resize', () => {
    clearTimeout(AIM._rz);
    AIM._rz = setTimeout(() => { aimTry(aimRedraw); Object.keys(AIM.brd).forEach(id => aimTry(() => aimBoardRedraw(id))); }, 140);
  });
}
try { AIM.boot = aimBootUrl() || String((typeof location !== 'undefined' && location.hash) || ''); } catch (e) { AIM.boot = ''; }
aimDev();
aimBoardsReg();
