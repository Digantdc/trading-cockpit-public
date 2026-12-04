/* company_case.js — Competitor Analysis ▸ CASE sub-tab (2026-11-30, brief state/briefs/case-tab.md).
   One place per company for: what the business earns per $1, what it has committed to, what today's price assumes, how
   the case is won or lost, and where the statements and balance sheet leave gaps. GENERIC: any symbol listed in
   web/data/case/index.json `covered` (built by pipeline/build_case.py from state/case/<SYM>.json, schema case-v1) gets the
   tab; every other company hides the button, and a link that lands on &sec=case for one falls back to Overview.
   Hooks in company.js (not edited here): CV_SECS 'case' · pane #cv-case · caseRender(S) in cvSecEarly on every company
   open (shows or hides the button; paints only when the tab is showing) · caseRedraw() in cvShowPane (paints on first
   show, re-measures the charts). index.json (66 bytes) is read once on the first company open to decide the button; the
   case file itself is fetched only when the Case tab shows.
   Layout: header line (title, close, Text Off/On) · the verdict sentence · six tiles · the Assumptions strip (required
   return · exit multiple · FCF margin · shares · Year 2027|2030) · one chip line of pages (hash &cpg=<id>, default bull):
     bull   Bear → Bull      the number line of free cash, revenue paths + the compute-book band, the three scenario
                             columns (end-2027 case date first, then the horizon), what must be true / how it is lost /
                             dates to watch
     unit   Unit economics   per-$1 waterfall, quarterly revenue vs compute with revenue per $1 of compute, KPI tiles,
                             consumption vs subscription, the $100k-customer ladder
     commit Commitments      the buckets bar, the counterparty ledger, the annual minimum compute book, exit windows,
                             a revenue-needed recompute
     gaps   Gaps             validity x severity grid + the list by category
     claims Claims check     status bar, filter chips, the claims matrix
     peers  vs <peer>        aligned two-column matrix, run-rate race, enterprise API share (only when the file has peers)
   then "+ Notes & sources (n)". Every number carries its tag (R reported, E estimate, P press); all text stays in the DOM:
   long text sits behind a tap (.case-t → .case-tx), Text On opens it all. No fair values, targets or upside anywhere:
   the implied figures are a reverse read (what the price needs), never a valuation.
   The math (caseFd · caseImplied · caseReads · caseVerdict) is build_case.py's, ported line for line; the render test
   compares both on every assumption choice. Choices last for the visit (sessionStorage); Text On/Off is remembered. */
'use strict';

const CASE_LIVE = true;   // 2026-11-30: verified by the main session (dev preview, 6 pages, console clean)                          // the main session flips this after verifying; until then &dev=1 or localStorage cv.dev=1
const CASE = {
  S: null, idx: undefined, idxP: null, itok: 0, D: {}, P: {}, tok: 0,
  pg: null, hpg: null, as: {}, open: new Set(), folds: new Set(), txt: false, dev: false,
  rn: { cash: 200, cost: 0.30 }, cf: '', w: {}, today: null, _rz: 0,
};
const CASE_FAIR_HI = 35;                          // = build_case.FAIR_HI
const CASE_STALL = 1.25;                          // = build_case.STALL
const CASE_YEAR = 2027;                           // = build_case.CASE_YEAR (house rule: company-page cases share one date, end-2027)
const CASE_LS_TXT = 'case.txt.v1';                // Text On/Off (a per-viewer convenience)
const CASE_SS_AS = 'case.as.v1';                  // assumption choices, per visit
const CASE_SS_PG = 'case.pg.v1';                  // the open page, per visit
const CASE_PAGES = [['bull', 'Bear → Bull'], ['unit', 'Unit economics'], ['commit', 'Commitments'], ['gaps', 'Gaps'], ['claims', 'Claims check'], ['peers', 'vs peer']];
const CASE_PG_TIP = {
  bull: 'What the price needs against the bear, base and bull cases; what must be true, how it is lost, dates to watch',
  unit: 'What each $1 of revenue costs, quarter by quarter, and the operating numbers',
  commit: 'What the company has signed for, with whom, when it falls due and where it can get out',
  gaps: 'Where the statements and balance sheet leave gaps, by how valid and how severe',
  claims: 'Claims about the company checked against the final filing',
  peers: 'Side by side with its closest rival, figure by figure, with the date and source of each',
};
const CASE_READ = {
  Undemanding: ['chip-green', 'The case earns at least the free cash the price needs that year (gap at or below 0)'],
  Fair: ['chip-grey', 'The price needs up to 35% more free cash than the case earns that year'],
  Demanding: ['chip-red', 'The price needs more than 35% above the case’s free cash that year, or the case earns none'],
};
const CASE_TAGS = {
  R: ['R', 'Reported: from the filing (or the company’s own statement)'],
  E: ['est.', 'Estimate: our arithmetic or the research model, not a reported figure'],
  P: ['P', 'Press report: not from a filing'],
};
const CASE_ST = {                                 // claims status → [label, pill class]
  verified: ['Verified', 'ok'], close: ['Close', 'cl'], superseded: ['Superseded', 'su'], overstated: ['Overstated', 'ov'],
  misread: ['Misread', 'mr'], not_in_filing: ['Not in filing', 'nf'], lane: ['Checked by a lane', 'ln'],
};
const CASE_MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const CASE_RN_CASH = [0, 200];                    // revenue-needed recompute: cash used ($B) · non-compute cash cost share
const CASE_RN_COST = [0.25, 0.30];

/* ---------- helpers ---------- */
const caseX = s => (s == null ? '' : String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])));
const caseFin = v => typeof v === 'number' && isFinite(v);
const caseArr = x => (Array.isArray(x) ? x : []);
const caseObj = x => (x && typeof x === 'object' && !Array.isArray(x) ? x : {});
const caseSum = a => a.reduce((s, v) => s + (caseFin(v) ? v : 0), 0);
function caseTry(fn, dflt) { try { const v = fn(); return v === undefined ? dflt : v; } catch (e) { console.error('Case tab', e); return dflt; } }
function caseLsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
function caseLsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* storage blocked: lasts for this visit */ } }
function caseSsGet(k) { try { return sessionStorage.getItem(k); } catch (e) { return null; } }
function caseSsSet(k, v) { try { sessionStorage.setItem(k, v); } catch (e) { /* storage blocked: lasts while the page is open */ } }
const caseSafeUrl = u => (/^https:\/\//i.test(String(u || '')) ? String(u) : '');
function caseHost(u) { const m = /^https:\/\/(?:www\.)?([^/]+)/i.exec(String(u || '')); return m ? m[1] : 'source'; }

/* numbers: $ billions in, printed $T / $B / $M; a true minus sign */
function caseB(v, signed) {
  if (!caseFin(v)) return '—';
  const s = v < 0 ? '−' : signed && v > 0 ? '+' : '', a = Math.abs(v);
  if (a === 0) return '$0';
  if (a >= 1000) return `${s}$${(a / 1000).toFixed(2).replace(/\.?0+$/, '')}T`;
  if (Number.isInteger(a)) return `${s}$${a}B`;
  if (a >= 100) return `${s}$${a.toFixed(1).replace(/\.0$/, '')}B`;
  if (a >= 10) return `${s}$${a.toFixed(1)}B`;
  if (a >= 1) return `${s}$${a.toFixed(2).replace(/0$/, '')}B`;
  return `${s}$${Math.round(a * 1000)}M`;
}
function caseBp(v) {                              // "$81" + "B": the value big, the unit small
  const t = caseB(v), m = /^(.*?)([TBM])$/.exec(t);
  return m ? [m[1], m[2]] : [t, ''];
}
function caseRange(lo, hi) {                      // "$47.2–49.2B": one currency sign, one unit
  if (!(caseFin(lo) && caseFin(hi)) || Math.abs(hi - lo) < 1e-9) return caseB(caseFin(lo) ? lo : hi);
  const a = caseB(lo), b = caseB(hi), ua = a.slice(-1), ub = b.slice(-1);
  return ua === ub ? `${a.slice(0, -1)}–${b.replace(/^[−+]?\$/, '')}` : `${a}–${b.replace(/^[−+]?\$/, '')}`;
}
function caseNum(v, d = 0) {
  if (!caseFin(v)) return '—';
  const s = v < 0 ? '−' : '', p = Math.abs(v).toFixed(d).split('.');
  return s + p[0].replace(/\B(?=(\d{3})+(?!\d))/g, ',') + (p[1] ? '.' + p[1] : '');
}
function casePct(v, d = 0, signed) {
  if (!caseFin(v)) return '—';
  const a = Math.abs(v).toFixed(d), z = +a === 0;
  return (z ? '' : v < 0 ? '−' : signed ? '+' : '') + a + '%';
}
const caseTimes = v => (!caseFin(v) ? '—' : Number.isInteger(v) ? `${v}×` : v >= 10 ? `${v.toFixed(1)}×` : `${v.toFixed(2)}×`);
const caseCents = v => (caseFin(v) ? `${v < 0 ? '−' : ''}${Math.round(Math.abs(v) * 100)}¢` : '—');
function caseDate(s) {
  const t = String(s == null ? '' : s);
  let m = /^(\d{4})-(\d\d)-(\d\d)$/.exec(t);
  if (m) return `${+m[3]} ${CASE_MON[+m[2] - 1]} ${m[1]}`;
  m = /^(\d{4})-(\d\d)$/.exec(t);
  if (m) return `${CASE_MON[+m[2] - 1]} ${m[1]}`;
  return t;
}
function caseYm(s) {                              // "2027-03" → 2027.17 (the start of that month); "2028" → 2028
  const m = /^(\d{4})(?:-(\d\d))?(?:-(\d\d))?$/.exec(String(s || ''));
  if (!m) return null;
  return +m[1] + (m[2] ? (+m[2] - 1) / 12 : 0) + (m[3] ? (+m[3] - 1) / 365 : 0);
}
function caseToday() {
  if (CASE.today) return CASE.today;
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}
function caseDays(d) {                            // whole days from today to a date (a month-only date counts from its 15th)
  const m = /^(\d{4})-(\d\d)(?:-(\d\d))?$/.exec(String(d || '')), t = /^(\d{4})-(\d\d)-(\d\d)$/.exec(caseToday());
  if (!m || !t) return null;
  const a = Date.UTC(+m[1], +m[2] - 1, m[3] ? +m[3] : 15), b = Date.UTC(+t[1], +t[2] - 1, +t[3]);
  return Math.round((a - b) / 86400000);
}
function caseCountdown(d) {
  if (!/^\d{4}-\d\d/.test(String(d || ''))) return /quarter/i.test(String(d)) ? 'every quarter' : String(d || '');
  const n = caseDays(d), approx = /^\d{4}-\d\d$/.test(String(d)) ? '~' : '';
  if (n == null) return '';
  if (n < 0) return n > -45 ? 'just passed' : 'passed';
  if (n === 0) return 'today';
  if (n < 60) return `in ${approx}${n} d`;
  if (n < 730) return `in ${approx || '~'}${Math.round(n / 30.44)} mo`;
  return `in ~${(n / 365.25).toFixed(1)} yrs`;
}

/* tags, read pills, taps, folds, sources */
function caseTag(t) {
  const d = CASE_TAGS[t];
  return d ? `<span class="case-tag case-tag-${t.toLowerCase()}" data-tip="${caseX(d[1])}">${d[0]}</span>` : '';
}
function caseRead(read, gap) {
  const r = CASE_READ[read] || ['chip-grey', 'No read'];
  return `<span class="chip ${r[0]} case-read" data-tip="${caseX(r[1])}">${caseX(read || 'No read')}${caseFin(gap) ? ` <span class="case-gap">${casePct0(gap, true)}</span>` : ''}</span>`;
}
function caseTap(key, label, body, cls) {         // a visible label; the body opens on a tap (Text On opens every one); inline
  if (!body) return label || '';
  const o = CASE.open.has(key);
  return `<span class="case-t${cls ? ' ' + cls : ''}${o ? ' open' : ''}" data-ck="${caseX(key)}"><span class="case-tl" role="button" tabindex="0" aria-expanded="${o}">${label}</span><span class="case-tx">${body}</span></span>`;
}
function caseTapB(key, label, body, cls) {        // the block version (lists, tables, paragraphs)
  if (!body) return label ? `<div class="case-t0">${label}</div>` : '';
  const o = CASE.open.has(key);
  return `<div class="case-t case-tb${cls ? ' ' + cls : ''}${o ? ' open' : ''}" data-ck="${caseX(key)}"><div class="case-tl" role="button" tabindex="0" aria-expanded="${o}">${label}</div><div class="case-tx">${body}</div></div>`;
}
function caseFold(key, label, inner, cls) {       // a "+" fold whose open state survives repaints
  return `<details class="cv-more case-fold${cls ? ' ' + cls : ''}" data-case-fold="${caseX(key)}"${CASE.folds.has(key) ? ' open' : ''}><summary>${label}</summary><div class="case-fold-b">${inner}</div></details>`;
}
function caseSrc(D, ids) {                        // source chips: [1] → the filing (sources[].u)
  const S = caseArr(D && D.sources);
  return caseArr(ids).map(i => {
    const s = S.find(x => x && x.id === i), u = s && caseSafeUrl(s.u);
    return u ? `<a class="case-src" href="${caseX(u)}" target="_blank" rel="noopener" data-tip="${caseX(`${s.t}${s.d ? ' · ' + caseDate(s.d) : ''}`)}">${caseX(i)}</a>` : '';
  }).join('');
}
function caseSrcUrls(urls) {                      // a peer row's press links (https only)
  return caseArr(urls).map(u => (caseSafeUrl(u) ? `<a class="case-src" href="${caseX(u)}" target="_blank" rel="noopener" data-tip="${caseX(caseHost(u))}">↗</a>` : '')).join('');
}
const caseH4 = (t, sub) => `<h4 class="case-h4">${t}${sub ? ` <span class="muted">— ${sub}</span>` : ''}</h4>`;
const caseCo = (sym, inner) => `<a class="case-co" data-cvgo="${caseX(sym)}" data-tip="Open ${caseX(sym)} in Competitor Analysis">${inner}</a>`;
function caseClip(t, n) {                         // the first n characters at a word boundary, for a tap's visible label
  const s = String(t || '').trim();
  if (s.length <= n) return s;
  const c = s.slice(0, n), i = c.lastIndexOf(' ');
  return (i > n * 0.6 ? c.slice(0, i) : c).replace(/[,;:.\s]+$/, '') + '…';
}

/* ---------- the math: build_case.py ported line for line (rnd · money0 · pct0 · fd_shares · years_to · implied · reads · verdict) ---------- */
function caseRnd(x, n = 0) { const f = Math.pow(10, n); return Math.floor(x * f + 0.5) / f; }   // half-up, = build_case.rnd
function caseMoney0(v) {                          // = build_case.money0: $85B · $1.4T · −$164B
  const s = v < 0 ? '−' : '', a = Math.abs(v);
  if (a >= 1000) return `${s}$${caseRnd(a / 1000, 1).toFixed(1)}T`;
  return `${s}$${caseRnd(a)}B`;
}
function casePct0(v, signed) {                    // = build_case.pct0
  const k = caseRnd(v);
  if (signed) return (k > 0 ? '+' : k < 0 ? '−' : '') + `${Math.abs(k)}%`;
  return (k < 0 ? '−' : '') + `${Math.abs(k)}%`;
}
function caseFd(P, p) {                           // = build_case.fd_shares: options by the treasury method at price p
  let s = 0;
  for (const x of P.fd_parts) {
    const v = +x.v;
    if (x.tsm) s += v * Math.max(0, 1 - (+x.strike || 0) / p);
    else s += v;
  }
  return s;
}
function caseYearsTo(date, year) {                // = build_case.years_to: the price date to the end of `year`
  const [y, m, d] = String(date).split('-').map(Number);
  return (year + 1) - (y + (m - 1) / 12) - d / 365;
}
const caseReadOf = g => (g == null || g > CASE_FAIR_HI ? 'Demanding' : g > 0 ? 'Fair' : 'Undemanding');   // = build_case.read_of
function caseImplied(D, price, date, r, m, f, sh, year) {   // = build_case.implied
  const P = D.price, SC = D.scenarios;
  const yr = Math.trunc(year == null ? D.implied.defaults.year : year);
  const fd = caseFd(P, price);
  const used = sh === 'fd' ? fd : +P.shares_legal;
  const ev = used * price - +P.net_cash;
  const t = caseYearsTo(date, yr);
  const fcf = ev * Math.pow(1 + r, t) / m;
  const rev = fcf / f;
  const rr0 = +SC.rr0, n = yr - parseInt(String(SC.rr0_date).slice(0, 4), 10);
  const cagr = rev > 0 && n > 0 ? (Math.pow(rev / rr0, 1 / n) - 1) * 100 : null;
  return { r, exit_mult: m, fcf_margin: f, shares: sh, year: yr, fd_shares: fd, shares_used: used, ev, t, fcf, rev, cagr };
}
function caseScenRow(c, year) { const rows = caseArr(c.years).filter(r => r && r.y === year); return rows.length ? rows[0] : c.years[c.years.length - 1]; }
function caseReads(D, imp) {                      // = build_case.reads
  return D.scenarios.cases.map(c => {
    const f = caseScenRow(c, imp.year).fcf, gap = f <= 0 ? null : caseRnd((imp.fcf / f - 1) * 100);
    return { id: c.id, fcf: f, gap, read: caseReadOf(gap) };
  });
}
function caseStallWord(D, c) {                    // = build_case.stall_word
  const rr0 = D.scenarios.rr0, end = c.rr_dec30;
  return caseFin(end) && end < CASE_STALL * rr0 ? 'a stall' : 'the ' + String(c.label || c.id).toLowerCase() + ' case';
}
function caseBurned(c, year) {                    // = build_case.burned_by
  const rows = caseArr(c.years), cum = c.cum_fcf_27_30;
  if (year === 2030 && caseFin(cum) && rows.length && rows[0].y === 2027) return +cum;
  let s = 0;
  for (const r of rows) if (r.y <= year) s += +r.fcf;
  return s;
}
function caseVerdict(D, price, imp, rd) {         // = build_case.verdict: one computed sentence (two when every case reads Demanding early)
  const SC = D.scenarios, year = imp.year, cases = {}, by = {};
  SC.cases.forEach(c => { cases[c.id] = c; });
  rd.forEach(x => { by[x.id] = x; });
  const lead = `At $${caseRnd(price, 2).toFixed(2)} the price needs ~${caseMoney0(imp.fcf)} of free cash in ${year} `
    + `(≈${caseMoney0(imp.rev)} revenue at a ${casePct0(imp.fcf_margin * 100)} margin`
    + (imp.cagr != null ? `, ~${casePct0(imp.cagr)} a year from the ${caseMoney0(SC.rr0)} run-rate` : '') + ').';
  const bits = [];
  const b = by.base;
  if (b) {
    const lab = cases.base.label || 'Base';
    bits.push(b.gap != null ? `${lab} delivers ${caseMoney0(b.fcf)} → ${b.read} (${casePct0(b.gap, true)})` : `${lab} earns no free cash in ${year} → ${b.read}`);
  }
  const w = by.bear;
  if (w) {
    const c = cases.bear, cum = caseBurned(c, year);
    if (w.gap != null) bits.push(`${c.label || 'Bear'} delivers ${caseMoney0(w.fcf)} → ${w.read} (${casePct0(w.gap, true)})`);
    else if (cum < 0) bits.push(`${caseStallWord(D, c)} burns ${caseMoney0(-cum)} by ${year} → ${w.read}`);
    else bits.push(`${caseStallWord(D, c)} earns no free cash in ${year} → ${w.read}`);
  }
  let out = lead + (bits.length ? ' ' + bits.join('; ') + '.' : '');
  const later = SC.years.filter(y => y > year);
  if (rd.length && later.length && rd.every(x => x.read === 'Demanding')) {
    const span = later.length > 1 ? `${later[0]}-${String(later[later.length - 1] % 100).padStart(2, '0')}` : `${later[0]}`;
    out += ` Every case reads Demanding at end-${year}: the price is a bet on ${span}`
      + (D.commitments && typeof D.commitments === 'object' && !Array.isArray(D.commitments) ? ', when the compute book is filled' : '') + '.';
  }
  return out;
}

/* ---------- assumptions: choices, defaults, this visit's picks ---------- */
function caseChoices(D) {
  const ch = D.implied.choices, df = D.implied.defaults;
  return { r: ch.r, m: ch.exit_mult, f: ch.fcf_margin, sh: ch.shares, y: Array.isArray(ch.year) && ch.year.length ? ch.year : [df.year] };
}
function caseDefaults(D) { const df = D.implied.defaults; return { r: df.r, m: df.exit_mult, f: df.fcf_margin, sh: df.shares, y: df.year }; }
function caseSsAs() { try { return caseObj(JSON.parse(caseSsGet(CASE_SS_AS) || '{}')); } catch (e) { return {}; } }
function caseAs(D, sym) {                          // the picks for this company, each one of the file's choices (else its default)
  const d = caseDefaults(D), c = caseChoices(D), s = caseObj(CASE.as[sym] || caseSsAs()[sym]);
  const pick = k => (c[k].some(v => v === s[k]) ? s[k] : d[k]);
  return { r: pick('r'), m: pick('m'), f: pick('f'), sh: pick('sh'), y: pick('y') };
}
function caseAsSet(D, sym, a) {
  const d = caseDefaults(D), same = Object.keys(d).every(k => a[k] === d[k]);
  if (same) delete CASE.as[sym]; else CASE.as[sym] = Object.assign({}, a);
  const all = caseSsAs();
  if (same) delete all[sym]; else all[sym] = CASE.as[sym];
  caseSsSet(CASE_SS_AS, JSON.stringify(all));
}
function caseCalc(D, a, year) {                    // implied + reads + verdict at picks a (year overrides a.y)
  const L = D.live, imp = caseImplied(D, L.price, L.date, a.r, a.m, a.f, a.sh, year == null ? a.y : year), rd = caseReads(D, imp), by = {};
  rd.forEach(x => { by[x.id] = x; });
  return { imp, rd, by, verdict: caseVerdict(D, L.price, imp, rd) };
}
const caseCases = D => { const o = {}; caseArr(D.scenarios.cases).forEach(c => { o[c.id] = c; }); return o; };
const caseYearsOf = D => caseArr(D.scenarios.years);

/* ---------- header: title + close + Text switch · the verdict · six tiles ---------- */
function caseHeadHtml(D) {
  const L = D.live, B = caseObj(D.basis), tip = [B.filing, B.period && `Period: ${B.period}`, D.units && `Units: ${D.units}`].filter(Boolean).join(' · ');
  return `<div class="case-top"><h3>Case <span class="muted">${caseX(D.name || D.s)}</span></h3>`
    + `<span class="case-asof" data-tip="${caseX(tip)}">Close <b>$${caseX(L.price.toFixed(2))}</b> ${caseX(caseDate(L.date))}${L.src === 'ref' ? ' (reference price)' : ''}`
    + `${B.next_report ? ` · next report ${caseX(caseDate(B.next_report))}` : ''}</span>`
    + `<button type="button" class="case-txt${CASE.txt ? ' on' : ''}" data-case-txt="1" aria-pressed="${CASE.txt}" data-tip="Open every tap-text on this page at once (or close them all)">Text ${CASE.txt ? 'On' : 'Off'}</button></div>`;
}
function caseTile(key, k, v, sub, body, extra) {
  return `<div class="case-tile case-tile-${key}"><span class="case-tk">${k}</span><span class="case-tv">${v}</span>${extra || ''}`
    + `<span class="case-ts">${sub}</span>${body ? caseTap('tile:' + key, 'how', body, 'case-how') : ''}</div>`;
}
function caseTilesHtml(D, a, C) {
  const L = D.live, P = D.price, SC = D.scenarios, imp = C.imp, cs = caseCases(D), out = [];
  const grown = imp.ev * Math.pow(1 + imp.r, imp.t);
  out.push(caseTile('need', `Price needs ${caseTag('E')}`, `~${caseMoney0(imp.fcf)}`,
    `free cash in ${imp.year} · ≈${caseMoney0(imp.rev)} revenue at ${casePct0(imp.fcf_margin * 100)}`,
    `EV ${caseB(imp.ev)} = ${caseNum(imp.shares_used, 2)}B ${imp.shares === 'fd' ? 'fully diluted' : 'legal'} shares × $${L.price.toFixed(2)} − ${caseB(P.net_cash)} net cash. `
    + `Grown at ${casePct(imp.r * 100)} a year for ${imp.t.toFixed(2)} years to the end of ${imp.year}: ${caseB(grown)}; ÷ ${caseTimes(imp.exit_mult)} = ${caseB(imp.fcf)} of free cash that year. `
    + `At a ${casePct0(imp.fcf_margin * 100)} margin that is ${caseB(imp.rev)} of revenue${imp.cagr != null ? `, ~${casePct0(imp.cagr)} a year from the ${caseB(SC.rr0)} run-rate` : ''}. `
    + caseX(D.implied.method || '')));
  const b = C.by.base, bc = cs.base;
  if (b && bc) out.push(caseTile('base', `${caseX(bc.label || 'Base')} delivers ${caseTag('E')}`, `${caseMoney0(b.fcf)} ${caseRead(b.read, b.gap)}`,
    `free cash in ${imp.year}, the ${caseX(String(bc.label || 'base').toLowerCase())} case`,
    `${caseX(bc.story || '')} <span class="case-w">${caseX(D.implied.rule || '')}</span>`));
  const w = cs.bear;
  if (w) {
    const cum = caseFin(w.cum_fcf_27_30) ? w.cum_fcf_27_30 : caseBurned(w, 2030), left = w.cash_end_2030, nc = P.net_cash;
    const pct = caseFin(left) && nc > 0 ? Math.max(0, Math.min(100, left / nc * 100)) : null, stall = caseStallWord(D, w);
    out.push(caseTile('stall', `${caseX(stall.charAt(0).toUpperCase() + stall.slice(1))} ${cum < 0 ? 'burns' : 'earns'} ${caseTag('E')}`, caseMoney0(cum),
      `free cash 2027–30${caseFin(left) ? ` · cash left in 2030: ${caseB(left)} of ${caseB(nc)}` : ''}`,
      `${caseX(w.story || '')} Free cash by year: ${caseArr(w.years).map(r => `${r.y} ${caseB(r.fcf)}`).join(' · ')}.`,
      pct == null ? '' : `<span class="case-meter" role="img" aria-label="${caseX(`Cash left in 2030 ${caseB(left)} of today's ${caseB(nc)}`)}" data-tip="${caseX(`Cash left at the end of 2030 in this case: ${caseB(left)}, against ${caseB(nc)} of net cash today`)}"><i style="width:${pct.toFixed(1)}%"></i></span>`));
  }
  const CM = caseObj(D.commitments);
  if (caseFin(CM.total)) {
    const U = caseObj(CM.unfixed);
    out.push(caseTile('commit', `Commitments ${caseTag('R')}`, `${caseB(CM.total)} <span class="case-x">${(CM.total / P.net_cash).toFixed(1)}× cash</span>`,
      `${caseFin(U.lo) ? `+${caseRange(U.lo, U.hi)} with no fixed amount · ` : ''}${caseFin(CM.next12) ? `${caseB(CM.next12)} due in 12 months` : ''}`,
      caseArr(CM.buckets).map(x => `${caseX(x.k)} <b>${caseB(x.v)}</b>`).join(' · ') + (U.note ? `. ${caseX(U.note)}` : '')));
  }
  const kr = caseArr(caseObj(D.unit_econ).kpis).find(k => /run-rate/i.test(String(k && k.k)));
  const first = kr && kr.note ? String(kr.note).split(/\.\s/)[0].replace(/\.$/, '') : '';
  out.push(caseTile('rr', `Run-rate ${caseTag('R')}`, caseB(SC.rr0), `${caseX(caseDate(SC.rr0_date))}${first ? ' · ' + caseX(first) : ''}`, kr && kr.note ? caseX(kr.note) : ''));
  const mx = Math.max(L.mcap_fd || 0, L.mcap_legal || 0) || 1, useFd = a.sh === 'fd';
  const bar = (lab, v, tag, on, sh) => `<span class="case-mc${on ? ' on' : ''}"><span class="case-mck">${lab}</span><b>${caseB(v)}</b>${caseTag(tag)}<small>${caseNum(sh, 2)}B sh</small><span class="case-mcb"><i style="width:${(v / mx * 100).toFixed(1)}%"></i></span></span>`;
  out.push(caseTile('mcap', 'Market cap', `<span class="case-mcs">${bar('Legal', L.mcap_legal, 'R', !useFd, L.legal_shares)}${bar('Fully diluted', L.mcap_fd, 'E', useFd, L.fd_shares)}</span>`,
    `at $${L.price.toFixed(2)} · the Shares chip picks which one the price math uses`,
    caseFdHtml(D) + (P.note ? `<span class="case-w">${caseX(P.note)}</span>` : '')
    + (caseFin(L.mcap_tv) ? ` <span class="case-w">TradingView shows ${caseB(L.mcap_tv)} (${caseNum(L.shares_tv, 3)}B shares${caseFin(P.shares_legal_shoe) && Math.abs(L.shares_tv - P.shares_legal_shoe) < 0.01 ? ', the legal count with the greenshoe' : ''}).</span>` : '')));
  return `<div class="case-tiles">${out.join('')}</div>`;
}
function caseFdHtml(D) {                           // the fully diluted count, part by part, at the close (treasury method for options)
  const P = D.price, p = D.live.price, parts = caseArr(P.fd_parts);
  const rows = parts.map(x => {
    const n = x.tsm ? x.v * Math.max(0, 1 - (+x.strike || 0) / p) : x.v;
    return `<span class="case-fdr"><span>${caseX(x.k)}${x.tsm ? ` <small>(${caseNum(x.v, 2)}B × (1 − $${(+x.strike).toFixed(2)} ÷ $${p.toFixed(2)}))</small>` : ''}</span><b>${caseNum(n, 3)}B</b></span>`;
  }).join('');
  return `<span class="case-fd">${rows}<span class="case-fdr case-fdt"><span>Fully diluted at the close</span><b>${caseNum(caseFd(P, p), 3)}B</b></span></span>`;
}

/* ---------- the Assumptions strip ---------- */
function caseAsmHtml(D, a) {
  const c = caseChoices(D), d = caseDefaults(D), chg = Object.keys(d).some(k => a[k] !== d[k]), last = caseYearsOf(D).slice(-1)[0];
  const chip = (k, v, lab, tip) => {
    const on = a[k] === v;
    return `<button type="button" class="cv-chip cv-chip-sm case-asc${on ? ' on' : ''}" aria-pressed="${on}" data-case-as="${k}:${caseX(v)}" data-tip="${caseX(tip + (v === d[k] ? ' (the research default)' : ''))}">${lab}</button>`;
  };
  const grp = (lab, tip, inner) => `<span class="case-asg"><span class="case-ask" data-tip="${caseX(tip)}">${lab}</span>${inner}</span>`;
  const pc = v => `${caseRnd(v * 100, 1)}%`;
  return `<div class="case-asm${chg ? ' chg' : ''}" role="group" aria-label="Assumptions"><span class="case-asl">Assumptions</span>`
    + grp('Return', 'The yearly return wanted from owning the shares: today’s value grows at this rate to the end of the year chosen', c.r.map(v => chip('r', v, pc(v), `A ${pc(v)} return a year`)).join(''))
    + grp('Exit multiple', 'Value ÷ free cash at the end of the year chosen: what the market pays then for each $1 of free cash', c.m.map(v => chip('m', v, `${v}×`, `${v}× free cash at the end of the year chosen`)).join(''))
    + grp('FCF margin', 'Free cash as a share of revenue: turns the free cash the price needs into the revenue it needs', c.f.map(v => chip('f', v, pc(v), `${pc(v)} of revenue left as free cash`)).join(''))
    + grp('Shares', 'Fully diluted adds options (treasury method), unvested RSUs, unconverted note shares and other obligations to the legal count', c.sh.map(v => chip('sh', v, v === 'fd' ? 'Fully diluted' : 'Legal', v === 'fd' ? 'Every share that can exist: legal shares plus options, RSUs, note shares and obligations' : 'Shares legally outstanding today')).join(''))
    + grp('Year', `The year whose free cash the price must earn. End-${CASE_YEAR} is the case date every company page shares; ${last} is when the compute book is filled`, c.y.map(v => chip('y', v, String(v), v === CASE_YEAR ? `End-${v}: the case date shared by every company page` : `End-${v}`)).join(''))
    + (chg ? '<button type="button" class="case-asx" data-case-as="reset" data-tip="Back to the research defaults">↺ Default</button>' : '<span class="case-asb muted">research default</span>')
    + '</div>';
}

/* ---------- pages ---------- */
function casePages(D) {
  const has = { bull: !!(D.scenarios && caseArr(D.scenarios.cases).length), unit: !!D.unit_econ, commit: !!(D.commitments && caseFin(D.commitments.total)),
    gaps: caseArr(D.gaps).length > 0, claims: !!(D.claims && caseArr(D.claims.claims).length), peers: !!(D.peers && caseArr(D.peers.rows).length) };
  return CASE_PAGES.filter(([id]) => has[id]).map(([id, lab]) => [id, id === 'peers' ? `vs ${D.peers.vs || 'peer'}` : lab]);
}
function casePgFor(D) {                            // the hash's page (once), else this visit's, else Bear → Bull; never one the file cannot fill
  const ids = casePages(D).map(x => x[0]);
  let want = CASE.hpg || CASE.pg || caseSsGet(CASE_SS_PG) || 'bull';
  CASE.hpg = null;
  if (!ids.includes(want)) want = ids.includes('bull') ? 'bull' : ids[0];
  CASE.pg = want;
  return want;
}
function caseNavHtml(D, pg) {
  return `<div class="case-nav" role="tablist" aria-label="Case pages">${casePages(D).map(([id, lab]) => `<button type="button" role="tab" class="cv-chip cv-chip-sm case-pgc${id === pg ? ' on' : ''}" aria-selected="${id === pg}" data-case-pg="${id}" data-tip="${caseX(CASE_PG_TIP[id])}">${caseX(lab)}</button>`).join('')}</div>`;
}

/* ---- page 1 · Bear → Bull ---- */
function caseNumLineHtml(D, C) {                   // free cash in the year chosen: the price's need against each case
  const imp = C.imp, rd = C.rd, cs = caseCases(D);
  const vals = rd.map(x => x.fcf).concat([imp.fcf, 0]).filter(caseFin);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  const pad = (hi - lo) * 0.05 || 1;
  lo -= pad; hi += pad;
  const X = v => (v - lo) / (hi - lo) * 100;
  const rows = rd.map(r => {
    const c = cs[r.id] || {}, x = X(r.fcf), left = x > 58;
    return `<div class="case-nlr case-c-${caseX(r.id)}"><span class="case-nlk">${caseX(c.label || r.id)}</span><div class="case-nlt">`
      + `<i class="case-nld" style="left:${x.toFixed(2)}%" data-tip="${caseX(`${c.label || r.id}: ${caseB(r.fcf)} of free cash in ${imp.year}`)}"></i>`
      + `<span class="case-nlv${left ? ' l' : ''}" style="${left ? `right:${(100 - x).toFixed(2)}%` : `left:${x.toFixed(2)}%`}"><b>${caseMoney0(r.fcf)}</b> ${caseRead(r.read, r.gap)}</span></div></div>`;
  }).join('');
  const xm = X(imp.fcf), x0 = X(0);
  return `<section class="case-sec">${caseH4(`What ${imp.year} free cash the price needs`, 'against what each case earns that year')}`
    + `<div class="case-nl"><div class="case-nlo"><i class="case-nl0" style="left:${x0.toFixed(2)}%"><b>0</b></i>`
    + `<i class="case-nlm" style="left:${xm.toFixed(2)}%" data-tip="${caseX(`Today's price needs ${caseB(imp.fcf)} of free cash in ${imp.year} at your assumptions`)}"><b class="${xm > 70 ? 'l' : ''}">Price needs ~${caseMoney0(imp.fcf)} ${caseTag('E')}</b></i></div>${rows}</div>`
    + `<p class="case-cap">${caseTap('nl:how', 'How to read it', caseX(D.implied.rule || '') + ' ' + caseX(D.implied.method || ''))}</p></section>`;
}
function caseRevHtml(D) {
  const CI = caseArr(D.capacity_implied);
  return `<section class="case-sec">${caseH4(`Revenue paths ${caseTag('E')}`, `three cases to ${caseYearsOf(D).slice(-1)[0]}${CI.length ? ', and the revenue the compute book implies' : ''}`)}`
    + `<div class="case-chart" data-case-chart="rev">${caseChartSvg('rev', D)}</div>`
    + `<div class="case-lg">${caseArr(D.scenarios.cases).map(c => `<span><i class="case-sw case-c-${caseX(c.id)}"></i>${caseX(c.label || c.id)}</span>`).join('')}`
    + (CI.length ? '<span><i class="case-sw case-sw-band"></i>Compute book = 45–55% of revenue</span>' : '') + '</div>'
    + (CI.length ? `<p class="case-cap">${caseTap('rev:band', 'What the band is', `The minimum compute the company has signed for each year (${CI.map(r => `${r.y} ${caseB(r.oblig)}`).join(' · ')}) is 45–55% of revenue only between these lines: below the band the compute book eats more than half of revenue. ${caseX(caseObj(D.commitments).annual ? D.commitments.annual.method || '' : '')}`)}</p>` : '')
    + '</section>';
}
function caseLeversHtml(c) {                       // the bear case's levers, in words
  const L = caseObj(c.levers), out = [];
  if (c.cut_spacex) out.push(`Exits SpaceXAI from ${caseX(caseDate(c.cut_spacex))}`);
  if (Array.isArray(L.lambda_cut) && L.lambda_cut.length) {
    const v = L.lambda_cut.filter(caseFin), same = v.every(x => Math.abs(x - v[0]) < 1e-9);
    out.push(`Ends the terminable Lambda deal: ${same ? `−${caseB(v[0])} a year` : v.map(x => `−${caseB(x)}`).join(' · ')}`);
  }
  if (caseFin(L.unfixed_share)) out.push(`Defers ${casePct0(L.unfixed_share * 100)} of the capacity with no fixed dollar amount`);
  Object.keys(L).filter(k => !['lambda_cut', 'unfixed_share'].includes(k)).forEach(k => out.push(`${caseX(k.replace(/_/g, ' '))}: ${caseX(Array.isArray(L[k]) ? L[k].join(' · ') : L[k])}`));
  return out.length ? `<div class="case-lev"><span class="case-cdl">Levers pulled</span><ul>${out.map(t => `<li>${t}</li>`).join('')}</ul></div>` : '';
}
function caseScenColsHtml(D, a, C) {
  const SC = D.scenarios, cases = caseArr(SC.cases), years = caseYearsOf(D), last = years[years.length - 1];
  const cy = years.includes(CASE_YEAR) && CASE_YEAR !== last ? CASE_YEAR : null, hz = years.filter(y => y !== cy);
  const C27 = cy == null ? null : (a.y === cy ? C : caseCalc(D, a, cy)), CL = a.y === last ? C : caseCalc(D, a, last);
  const fv = [];
  cases.forEach(c => caseArr(c.years).forEach(r => { if (hz.includes(r.y) && caseFin(r.fcf)) fv.push(r.fcf); }));
  const top = Math.max(0, ...fv), bot = Math.min(0, ...fv), span = (top - bot) || 1, z = top / span * 100;
  const nc = D.price.net_cash, cashMax = Math.max(nc, ...cases.map(c => (caseFin(c.cash_end_2030) ? c.cash_end_2030 : 0))) || 1;
  const cols = cases.map((c, i) => {
    const row = y => caseArr(c.years).find(r => r.y === y) || {};
    const r27 = cy == null ? null : row(cy), rd27 = C27 ? C27.by[c.id] : null, rdL = CL.by[c.id];
    const bars = hz.map(y => {
      const f = row(y).fcf, h = caseFin(f) ? Math.abs(f) / span * 100 : 0;
      return `<div class="case-fbc"><span class="case-fbv${f < 0 ? ' neg' : ''}">${caseB(f)}</span><div class="case-fbw"><i class="case-fb0" style="top:${z.toFixed(1)}%"></i>`
        + `<i class="case-fbi ${f < 0 ? 'neg' : 'pos'}" style="${f < 0 ? `top:${z.toFixed(1)}%` : `bottom:${(100 - z).toFixed(1)}%`};height:${h.toFixed(1)}%" data-tip="${caseX(`${c.label || c.id} ${y}: free cash ${caseB(f)} on ${caseB(row(y).rev)} of revenue`)}"></i></div>`
        + `<span class="case-fby">${y}</span></div>`;
    }).join('');
    const cps = hz.map(y => { const p = row(y).compute_pct; return `<span class="case-cp${p >= 100 ? ' bad' : p >= 60 ? ' warn' : ''}" data-tip="${caseX(`${y}: compute ${caseB(row(y).compute)} = ${casePct(p)} of revenue`)}">${casePct(p)}</span>`; }).join('');
    const cash = c.cash_end_2030;
    const yby = `<div class="case-scroll"><table class="case-tbl"><thead><tr><th></th>${years.map(y => `<th>${y}</th>`).join('')}</tr></thead><tbody>`
      + [['Revenue', 'rev', caseB], ['Compute', 'compute', caseB], ['Min. compute book', 'oblig_min', caseB], ['Cash opex', 'opex', caseB], ['Free cash', 'fcf', caseB], ['FCF margin', 'fcf_margin', v => casePct(v)]]
        .map(([k, f, fmt]) => `<tr><th>${k}</th>${years.map(y => `<td>${fmt(row(y)[f])}</td>`).join('')}</tr>`).join('') + '</tbody></table></div>';
    const grow = [caseFin(c.g0) ? `monthly run-rate growth starts at ${casePct(c.g0 * 100, 1)} in Nov 2026 and fades ${casePct(c.fade * 100, 0)} a month` : '',
      caseFin(c.rev2026) ? `2026 revenue ${caseB(c.rev2026)}` : '', caseFin(c.rr_dec30) ? `run-rate ${caseB(c.rr_dec30)} by Dec 2030` : ''].filter(Boolean).join('; ');
    return `<div class="case-sc case-e case-c-${caseX(c.id)}"><div class="case-sch"><b>${caseX(c.label || c.id)}</b>${caseTag('E')}${caseFin(c.rr_dec30) ? `<span class="muted">run-rate ${caseB(c.rr_dec30)} in Dec 2030</span>` : ''}</div>`
      + `<div class="case-story">${caseTap(`sc:${c.id}:story`, caseX(caseClip(c.story, 58)), caseX(c.story || ''))}</div>`
      + (r27 ? `<div class="case-cd${a.y === cy ? ' on' : ''}"><div class="case-cdl">Case date: end-${cy} ${rd27 ? caseRead(rd27.read, rd27.gap) : ''}</div>`
        + `<div class="case-cdg"><span><small>Revenue</small><b>${caseB(r27.rev)}</b></span><span><small>Compute</small><b class="${r27.compute_pct >= 100 ? 'bad' : r27.compute_pct >= 60 ? 'warn' : ''}">${casePct(r27.compute_pct)}</b></span><span><small>FCF</small><b class="${r27.fcf < 0 ? 'neg' : ''}">${caseB(r27.fcf)}</b></span></div></div>` : '')
      + `<div class="case-hz${a.y === last ? ' on' : ''}"><div class="case-cdl">Horizon (compute book runs to ${last}+) ${rdL ? caseRead(rdL.read, rdL.gap) : ''}</div>`
      + `<div class="case-fb" role="img" aria-label="${caseX(`${c.label || c.id} free cash ${hz.map(y => `${y} ${caseB(row(y).fcf)}`).join(', ')}`)}">${bars}</div>`
      + `<div class="case-cps"><small>Compute % of revenue</small><span class="case-cpr">${cps}</span></div>`
      + (caseFin(cash) ? `<div class="case-cash"><span>Cash end-${last} <b>${caseB(cash)}</b></span><span class="case-meter"><i style="width:${(Math.max(0, cash) / cashMax * 100).toFixed(1)}%"></i><b class="case-mt" style="left:${(nc / cashMax * 100).toFixed(1)}%" data-tip="${caseX(`Today's net cash: ${caseB(nc)}`)}"></b></span></div>` : '')
      + '</div>'
      + caseLeversHtml(c)
      + caseTapB(`sc:${c.id}:yby`, 'Year by year', `${yby}${grow ? `<p class="case-note">${caseX(grow.charAt(0).toUpperCase() + grow.slice(1))}.</p>` : ''}`)
      + '</div>';
  }).join('');
  return `<section class="case-sec">${caseH4('Three cases', `the end-${cy || last} read first, then the horizon; reads at your assumptions`)}`
    + `<div class="case-scs">${cols}</div><p class="case-cap">${caseTap('sc:method', 'How the cases are built', caseX(SC.method || ''))}</p></section>`;
}
function caseMkwHtml(D) {
  const must = caseArr(D.must), kill = caseArr(D.kill), watch = caseArr(D.watch);
  const mh = must.length ? `<div class="case-pan"><h4 class="case-h4">What must be true <span class="muted">(${must.length})</span></h4><ol class="case-li">`
    + must.map((x, i) => `<li>${caseTap(`must:${i}`, `<b>${caseX(x.k)}</b>`, `${caseX(x.v || '')}${x.watch ? ` <span class="case-w">Watch: ${caseX(x.watch)}</span>` : ''}`)}</li>`).join('') + '</ol></div>' : '';
  const kh = kill.length ? `<div class="case-pan"><h4 class="case-h4">How it is lost <span class="muted">(${kill.length})</span></h4><ul class="case-li case-kill">`
    + kill.map((x, i) => `<li>${caseTap(`kill:${i}`, `<b>${caseX(x.k)}</b>`, caseX(x.why || ''))}</li>`).join('') + '</ul></div>' : '';
  const ws = watch.slice().sort((p, q) => (/^\d/.test(p.d) ? caseYm(p.d) : 9999) - (/^\d/.test(q.d) ? caseYm(q.d) : 9999));
  const wh = ws.length ? `<div class="case-pan"><h4 class="case-h4">Dates to watch</h4><ol class="case-rail">`
    + ws.map((x, i) => `<li><span class="case-rd">${/^\d/.test(x.d) ? `<b>${caseX(caseDate(x.d))}</b><span class="case-cdn">${caseX(caseCountdown(x.d))}</span>` : `<b>${caseX(String(x.d).charAt(0).toUpperCase() + String(x.d).slice(1))}</b>`}</span>${caseTap(`watch:${i}`, caseX(x.k), caseX(x.what || ''))}</li>`).join('') + '</ol></div>' : '';
  return mh || kh || wh ? `<section class="case-sec"><div class="case-three">${mh}${kh}${wh}</div></section>` : '';
}
function caseBullPage(D, a, C) {
  return caseNumLineHtml(D, C) + caseRevHtml(D) + caseScenColsHtml(D, a, C) + caseMkwHtml(D);
}

/* ---- page 2 · Unit economics ---- */
function caseWfHtml(D) {                           // what each $1 of revenue paid for: costs, the adjusted margin, non-cash items, GAAP
  const P = caseObj(caseObj(D.unit_econ).per_dollar), rows = caseArr(P.rows);
  if (!rows.length) return '';
  const st = [{ k: 'Revenue', a: 0, b: 1, kind: 'tot', v: 1 }];
  let cur = 1;
  rows.filter(r => r.kind === 'cost').forEach(r => { st.push({ k: r.k, a: cur - r.v, b: cur, kind: 'neg', v: -r.v }); cur -= r.v; });
  const adj = caseFin(P.adj_op_margin) ? P.adj_op_margin : cur;
  st.push({ k: 'Adjusted operating margin', a: Math.min(0, adj), b: Math.max(0, adj), kind: 'sub', v: adj });
  cur = adj;
  rows.filter(r => r.kind === 'noncash').forEach(r => { st.push({ k: r.k, a: cur - r.v, b: cur, kind: 'nc', v: -r.v }); cur -= r.v; });
  const gp = caseFin(P.gaap_op_margin) ? P.gaap_op_margin : cur;
  st.push({ k: 'GAAP operating margin', a: Math.min(0, gp), b: Math.max(0, gp), kind: 'end', v: gp });
  const lo = Math.min(0, ...st.map(s => s.a)) - 0.03, hi = 1.0, X = v => (v - lo) / (hi - lo) * 100;
  const body = st.map(s => {
    const l = X(Math.min(s.a, s.b)), w = Math.max(0.6, X(Math.max(s.a, s.b)) - l), pos = l + w < 82 ? 'r' : l > 18 ? 'l' : 'in';
    const lab = s.kind === 'tot' ? '$1.00' : caseCents(s.v);
    const at = pos === 'r' ? `left:calc(${(l + w).toFixed(2)}% + 4px)` : pos === 'l' ? `right:calc(${(100 - l).toFixed(2)}% + 4px)` : `right:calc(${(100 - l - w).toFixed(2)}% + 5px)`;
    return `<div class="case-wfr case-wf-${s.kind}"><span class="case-wfk" data-tip="${caseX(s.k)}">${caseX(s.k)}</span><div class="case-wft">`
      + `<i class="case-wfb" style="left:${l.toFixed(2)}%;width:${w.toFixed(2)}%"></i>`
      + `<span class="case-wfv case-wfv-${pos}" style="${at}">${lab}</span></div></div>`;
  }).join('');
  return `<section class="case-sec">${caseH4(`Where each $1 of revenue goes ${caseTag('R')}`, `${caseX(P.period || '')}, in cents`)}<div class="case-wf"><i class="case-wf0" style="--x:${X(0).toFixed(2)}"></i>${body}</div>`
    + (P.note ? `<p class="case-cap">${caseTap('wf:note', 'Why compute is one line', caseX(P.note))}</p>` : '') + '</section>';
}
function caseKpiSeries(D, k) {                     // a sparkline for the KPIs that have a history in the file
  const U = caseObj(D.unit_econ), Q = caseObj(U.quarters), A = caseObj(U.annual), name = String(k.k || '');
  if (/run-rate/i.test(name)) { const s = caseArr(caseObj(caseObj(D.peers).series).run_rate && D.peers.series.run_rate.a); if (s.length) return { v: s.map(p => p[1]), p: s.map(p => caseDate(p[0])) }; }
  if (/per \$1 of compute/i.test(name) && caseArr(Q.rev_per_compute).length) return { v: Q.rev_per_compute, p: caseArr(Q.cols) };
  const F = caseObj(U.functional), fc = caseArr(F.cols);          // costs by function: matched before the revenue rule ("… share of revenue" is not revenue)
  if (/^gross margin/i.test(name)) return caseArr(F.gross_margin_pct).length ? { v: F.gross_margin_pct, p: fc } : null;
  if (/^R&D as a share/i.test(name)) return caseArr(F.rnd_share_pct).length ? { v: F.rnd_share_pct, p: fc } : null;
  if (/revenue$/i.test(name) && !/per|run-rate|share/i.test(name) && caseArr(Q.revenue).length) return { v: Q.revenue, p: caseArr(Q.cols).map(c => `${c} quarter`) };
  if (/operating cash flow/i.test(name) && caseArr(A.ocf).length) { const ix = caseArr(A.cols).map((c, i) => [c, i]).filter(([c]) => !/^9M25$/.test(c)); return { v: ix.map(([, i]) => A.ocf[i]), p: ix.map(([c]) => c) }; }
  if (/\$100k/i.test(name) && caseArr(U.ladder).length) return { v: U.ladder.map(x => x.k100), p: U.ladder.map(x => caseDate(x.d)) };
  return null;
}
function caseSpark(s) {
  const v = caseArr(s && s.v).map(Number).filter(caseFin);
  if (v.length < 2) return '';
  const W = 84, H = 22, lo = Math.min(0, ...v), hi = Math.max(...v), sp = (hi - lo) || 1;
  const pts = v.map((x, i) => [i / (v.length - 1) * (W - 4) + 2, H - 2 - (x - lo) / sp * (H - 4)]);
  const z = H - 2 - (0 - lo) / sp * (H - 4);
  return `<svg class="case-spark" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${caseX(s.p.map((p, i) => `${p} ${v[i]}`).join(', '))}">`
    + (lo < 0 ? `<line class="case-sz" x1="0" x2="${W}" y1="${z.toFixed(1)}" y2="${z.toFixed(1)}"/>` : '')
    + `<polyline class="case-spl" points="${pts.map(p => `${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(' ')}"/><circle class="case-spd" cx="${pts[pts.length - 1][0].toFixed(1)}" cy="${pts[pts.length - 1][1].toFixed(1)}" r="2.2"/></svg>`;
}
function caseKpiVal(k) {
  const u = String(k.unit || ''), v = k.v;
  if (u === '$bn') return caseB(v);
  if (u === '$m') return `$${caseNum(v, Number.isInteger(v) ? 0 : 1)}M`;
  if (u === '%') return casePct(v, Number.isInteger(v) ? 0 : 1);
  if (u === 'x') return caseTimes(v);
  return caseNum(v) + (u ? ` ${caseX(u)}` : '');
}
function caseKpisHtml(D) {
  const K = caseArr(caseObj(D.unit_econ).kpis);
  if (!K.length) return '';
  return `<section class="case-sec">${caseH4('Operating numbers', 'the latest figure, with its history where the filing gives one')}<div class="case-kpis">`
    + K.map((k, i) => { const s = caseKpiSeries(D, k); return `<div class="case-kpi${k.tag === 'E' ? ' case-e' : ''}"><span class="case-tk">${caseX(k.k)}</span><span class="case-kv">${caseKpiVal(k)} ${caseTag(k.tag)}</span>`
      + `<span class="case-ks">${caseX(/^\d{4}-\d\d-\d\d$/.test(k.d) ? caseDate(k.d) : k.d || '')}${caseSrc(D, k.src)}</span>${s ? `<span class="case-sp" data-tip="${caseX(s.p.join(' · '))}">${caseSpark(s)}</span>` : ''}`
      + `${k.note ? caseTap(`kpi:${i}`, 'note', caseX(k.note), 'case-how') : ''}</div>`; }).join('') + '</div></section>';
}
function caseMixHtml(D) {
  const M = caseObj(caseObj(D.unit_econ).mix), cols = caseArr(M.cols);
  if (!cols.length) return '';
  const rows = cols.map((c, i) => {
    const a = +M.consumption[i] || 0, b = +M.subscription[i] || 0, t = a + b || 1;
    return `<div class="case-mxr"><span class="case-mxk">${caseX(c)}</span><span class="case-mxb"><i class="case-mx-a" style="width:${(a / t * 100).toFixed(1)}%" data-tip="${caseX(`Consumption ${caseB(a)}`)}">${casePct(a / t * 100)}</i><i class="case-mx-b" style="width:${(b / t * 100).toFixed(1)}%" data-tip="${caseX(`Subscriptions ${caseB(b)}`)}">${b / t >= 0.12 ? casePct(b / t * 100) : ''}</i></span><span class="case-mxv">${caseB(t)}</span></div>`;
  }).join('');
  return `<div class="case-pan">${caseH4('Consumption vs subscriptions', `share of revenue ${caseTag(M.tag)}${caseSrc(D, M.src)}`)}<div class="case-mx">${rows}</div>`
    + `<div class="case-lg"><span><i class="case-sw case-mx-a"></i>Consumption (API, clouds)</span><span><i class="case-sw case-mx-b"></i>Subscriptions</span></div></div>`;
}
function caseLadderHtml(D) {
  const L = caseArr(caseObj(D.unit_econ).ladder);
  if (!L.length) return '';
  const mx = Math.max(...L.map(x => x.k100 || 0)) || 1, last = L[L.length - 1];
  const bar = (lab, v, cls) => `<div class="case-ldr"><span class="case-ldk">${lab}</span><span class="case-ldb"><i class="${cls || ''}" style="width:${Math.max(0.8, v / mx * 82).toFixed(1)}%"></i><b>${caseNum(v)}</b></span></div>`;
  return `<div class="case-pan">${caseH4('Customers paying $100k+ a year', `${caseTag('R')}`)}<div class="case-ld">`
    + L.map(x => bar(caseX(caseDate(x.d)), x.k100)).join('')
    + (caseFin(last.k1m) ? bar('↳ paying $1M+', last.k1m, 'case-ld2') : '')
    + (caseFin(last.k10m) ? bar('↳ paying $10M+', last.k10m, 'case-ld3') : '') + '</div></div>';
}
function caseQtrTable(D) {
  const U = caseObj(D.unit_econ), Q = caseObj(U.quarters), A = caseObj(U.annual), cols = caseArr(Q.cols);
  const QR = [['revenue', 'Revenue', caseB], ['compute_infra', 'Compute and infrastructure', caseB], ['personnel', 'Personnel', caseB], ['sales_mkt_partners', 'Sales, marketing and partners', caseB],
    ['other_opadmin', 'Other operating and admin', caseB], ['op_income', 'Operating income', caseB], ['sbc', 'Stock comp', caseB], ['fv_change_notes', 'Note revaluations', caseB],
    ['other_income', 'Other income', caseB], ['net_income', 'Net income', caseB], ['rev_per_compute', 'Revenue per $1 of compute', caseTimes], ['compute_pct', 'Compute % of revenue', v => casePct(v)],
    ['smp_pct', 'Sales and partners % of revenue', v => casePct(v)], ['op_margin_pct', 'Operating margin', v => casePct(v)], ['qoq_pct', 'Revenue q/q', v => casePct(v, 0, true)]];
  const q = cols.length ? `<div class="case-scroll"><table class="case-tbl"><thead><tr><th></th>${cols.map(c => `<th>${caseX(c)}</th>`).join('')}</tr></thead><tbody>`
    + QR.filter(([k]) => Array.isArray(Q[k])).map(([k, lab, f]) => `<tr><th>${lab}</th>${cols.map((c, i) => `<td>${f(Q[k][i])}</td>`).join('')}</tr>`).join('') + '</tbody></table></div>' : '';
  const AR = [['revenue', 'Revenue'], ['compute', 'Compute'], ['op_income', 'Operating income'], ['adj_op_income', 'Adjusted operating income'], ['net_income', 'Net income'], ['ocf', 'Operating cash flow']];
  const ac = caseArr(A.cols);
  const an = ac.length ? `<div class="case-scroll"><table class="case-tbl"><thead><tr><th></th>${ac.map(c => `<th>${caseX(c)}</th>`).join('')}</tr></thead><tbody>`
    + AR.filter(([k]) => Array.isArray(A[k])).map(([k, lab]) => `<tr><th>${lab}</th>${ac.map((c, i) => `<td>${caseB(A[k][i])}</td>`).join('')}</tr>`).join('') + '</tbody></table></div>' : '';
  return q || an ? caseFold('unit:tables', `Quarter by quarter and by year <span class="cv-more-s">(the filing’s numbers, $bn)</span>`, q + an) : '';
}
function caseFnHtml(D) {                           // costs by function (the filing's Note 8): gross margin by period, and what each $1 of revenue paid for
  const F = caseObj(caseObj(D.unit_econ).functional), g = caseArr(F.gross_margin_pct), pd = caseArr(F.per_dollar_9m26);
  if (!g.length || !pd.length) return '';
  const tot = pd.reduce((a, x) => a + x.v, 0) || 1;
  const facts = caseArr(F.cols).map((c, i) => ({ p: c, v: g[i] })).concat(caseArr(F.gm_recent)).filter(x => caseFin(x.v))
    .map(x => `<span class="case-fact"><small>${caseX(x.p)}</small><span><b>${casePct(x.v, 1)}</b></span></span>`).join('');
  const segs = pd.map((x, i) => `<i class="case-bk case-k${i % 7}" style="width:${(x.v / tot * 100).toFixed(2)}%" data-tip="${caseX(`${x.k}: $${x.v.toFixed(2)} of each $1 of revenue`)}">${x.v / tot >= 0.1 ? `$${x.v.toFixed(2)}` : ''}</i>`).join('');
  const lg = pd.map((x, i) => `<span class="case-bkli"><i class="case-sw case-k${i % 7}"></i>${caseX(x.k)} <b>$${x.v.toFixed(2)}</b></span>`).join('');
  return `<section class="case-sec">${caseH4(`Gross margin ${caseTag('E')}`, 'revenue less cost of revenue, from the filing’s split by function')}<div class="case-facts">${facts}</div>`
    + `<div class="case-bkt" role="img" aria-label="${caseX(pd.map(x => `${x.k} $${x.v.toFixed(2)}`).join(', '))}"><div class="case-bkb">${segs}</div></div>`
    + `<div class="case-bkl">${lg}</div><p class="case-cap">${caseTap('fn:note', `Each $1 of 9M-2026 revenue cost $${tot.toFixed(2)}`, caseX(F.note || ''))}${caseSrc(D, F.src)}</p></section>`;
}
function caseUnitPage(D) {
  const Q = caseObj(caseObj(D.unit_econ).quarters);
  const qtr = caseArr(Q.cols).length ? `<section class="case-sec">${caseH4(`Revenue against compute, by quarter ${caseTag('R')}`, 'with revenue per $1 of compute')}<div class="case-chart" data-case-chart="qtr">${caseChartSvg('qtr', D)}</div>`
    + '<div class="case-lg"><span><i class="case-sw case-q-rev"></i>Revenue</span><span><i class="case-sw case-q-cmp"></i>Compute and infrastructure</span><span><i class="case-sw case-q-oth"></i>Other costs</span><span><i class="case-sw case-sw-ln"></i>Revenue per $1 of compute</span></div></section>' : '';
  const two = [caseMixHtml(D), caseLadderHtml(D)].filter(Boolean).join('');
  return caseFnHtml(D) + caseWfHtml(D) + qtr + caseKpisHtml(D) + (two ? `<section class="case-sec"><div class="case-two">${two}</div></section>` : '') + caseQtrTable(D);
}

/* ---- page 3 · Commitments ---- */
function caseBucketsHtml(D) {
  const CM = D.commitments, B = caseArr(CM.buckets), U = caseObj(CM.unfixed), hi = caseFin(U.hi) ? U.hi : 0, lo = caseFin(U.lo) ? U.lo : hi;
  const all = CM.total + hi || 1, W = v => (v / all * 100).toFixed(2);
  const segs = B.map((b, i) => `<i class="case-bk case-k${i % 7}${b.tag === 'E' ? ' case-hatch' : ''}" style="width:${W(b.v)}%" data-tip="${caseX(`${b.k}: ${caseB(b.v)}${b.note ? ' — ' + b.note : ''}`)}">${b.v / all >= 0.1 ? caseB(b.v) : ''}</i>`).join('')
    + (lo > 0 ? `<i class="case-bk case-bk-u case-hatch" style="width:${W(lo)}%" data-tip="${caseX(`No fixed dollar amount: ${caseRange(U.lo, U.hi)}${U.note ? ' — ' + U.note : ''}`)}">${lo / all >= 0.1 ? `+${caseRange(U.lo, U.hi)}` : ''}</i>` : '')
    + (hi > lo ? `<i class="case-bk case-bk-u2 case-hatch" style="width:${W(hi - lo)}%"></i>` : '');
  const facts = [
    caseFin(CM.terminable) ? `<span class="case-fact"><small>Terminable or contingent</small><span><b>${caseB(CM.terminable)}</b>${caseTag('R')}</span><span>${casePct(CM.terminable / CM.total * 100)} of the total</span></span>` : '',
    caseFin(CM.before_2031) ? `<span class="case-fact"><small>Due before 2031</small><span><b>${caseB(CM.before_2031)}</b>${caseTag('R')}</span><span>${casePct(CM.before_2031 / CM.total * 100)} of the total</span></span>` : '',
    caseFin(CM.next12) ? `<span class="case-fact"><small>Due in the next 12 months</small><span><b>${caseB(CM.next12)}</b>${caseTag('R')}</span><span>${casePct(CM.next12 / D.scenarios.rr0 * 100)} of the run-rate${caseFin(CM.next12_contingent) ? ` · ${caseB(CM.next12_contingent)} of it conditional` : ''}</span></span>` : '',
    caseFin(CM.total_first_amend) ? `<span class="case-fact"><small>First amendment said</small><span><b>${caseB(CM.total_first_amend)}</b>${caseTag('R')}</span><span>final filing ${caseB(CM.total)}</span></span>` : '',
  ].join('');
  return `<section class="case-sec">${caseH4(`${caseB(CM.total)} committed`, `${(CM.total / D.price.net_cash).toFixed(1)}× today’s ${caseB(D.price.net_cash)} of net cash${lo > 0 ? `, plus ${caseRange(U.lo, U.hi)} with no fixed amount` : ''}`)}`
    + `<div class="case-bkt" role="img" aria-label="${caseX(B.map(b => `${b.k} ${caseB(b.v)}`).join(', '))}"><div class="case-bkb">${segs}</div>`
    + `<div class="case-bks"><span style="width:${W(CM.total)}%">${caseB(CM.total)} with a dollar amount</span>${lo > 0 ? `<span class="case-bks-u" style="width:${W(hi)}%">no fixed amount</span>` : ''}</div></div>`
    + `<div class="case-bkl">${B.map((b, i) => `<span class="case-bkli">${caseTap(`bk:${i}`, `<i class="case-sw case-k${i % 7}"></i>${caseX(b.k)} <b>${caseB(b.v)}</b> ${caseTag(b.tag)}`, caseX(b.note || ''))}</span>`).join('')}`
    + (lo > 0 ? `<span class="case-bkli">${caseTap('bk:u', `<i class="case-sw case-bk-u case-hatch"></i>No fixed dollar amount <b>${caseRange(U.lo, U.hi)}</b> ${caseTag(U.tag)}`, caseX(U.note || ''))}</span>` : '') + '</div>'
    + (facts ? `<div class="case-facts">${facts}</div>` : '') + '</section>';
}
function caseLedAmt(x) {                           // [text, tag] from the ledger's $M fields
  const b = v => (caseFin(v) ? v / 1000 : null);
  if (caseFin(x.min_usd_m) && caseFin(x.max_usd_m)) return [caseRange(b(x.min_usd_m), b(x.max_usd_m)), 'R'];
  if (caseFin(x.min_usd_m)) return [`≥ ${caseB(b(x.min_usd_m))}`, 'R'];
  if (caseFin(x.usd_m)) return [caseB(b(x.usd_m)), 'R'];
  if (caseFin(x.max_usd_m)) return [`≤ ${caseB(b(x.max_usd_m))}`, 'R'];
  if (Array.isArray(x.est_usd_m) && x.est_usd_m.length === 2) return [`~${caseRange(b(x.est_usd_m[0]), b(x.est_usd_m[1]))}`, 'E'];
  if (caseFin(x.est_usd_m)) return [`~${caseB(b(x.est_usd_m))}`, 'E'];
  return ['—', ''];
}
function caseLedTerm(x) {                          // [start, end, start known, end known] in fractional years
  const yrOnly = s => /^\d{4}$/.test(String(s || ''));
  let s = caseYm(x.start || x.full_delivery), e = caseYm(x.end);
  if (e != null) e += yrOnly(x.end) ? 1 : 1 / 12;   // "2029" ends at the end of 2029; "2033-06" at the end of June
  const m = /(\d+)-year/.exec(String(x.term || ''));
  if (e == null && s != null && m) e = s + +m[1];
  return [s, e, s != null, e != null];
}
function caseCancel(t) {
  const s = String(t || '').toLowerCase();
  if (/terminable|cancell?able|notice/.test(s) && !/^no[\s;(]/.test(s)) return ['exit', 'Exit-able'];
  if (/^limited/.test(s)) return ['ltd', 'Limited'];
  if (/^no[\s;(]|^no$|^committed/.test(s)) return ['lock', 'Locked'];
  return ['oth', 'See terms'];
}
function caseLedgerHtml(D) {
  const L = caseArr(D.commitments.ledger);
  if (!L.length) return '';
  const T = L.map(caseLedTerm), y0 = Math.min(2026, ...T.map(t => t[0]).filter(caseFin)), y1 = Math.max(2036, ...T.map(t => t[1]).filter(caseFin));
  const X = v => ((v - y0) / (y1 - y0) * 100).toFixed(2);
  const ticks = [];
  for (let y = Math.ceil(y0); y <= y1; y += 2) ticks.push(y);
  const rows = L.map((x, i) => {
    const [amt, tag] = caseLedAmt(x), [s, e, sk, ek] = T[i], cn = caseCancel(x.cancel);
    const a = sk ? s : y0, b = ek ? e : Math.min(y1, (sk ? s : y0) + 1.5);
    const when = `${sk ? caseDate(x.start || x.full_delivery) : 'start not stated'} → ${x.end ? caseDate(x.end) : x.term || 'no end stated'}`;
    const terms = [x.cancel && `Exit: ${x.cancel}`, x.term && `Term: ${x.term}`, caseFin(x.monthly_full_usd_m) && `${caseB(x.monthly_full_usd_m / 1000)} a month once fully delivered${x.full_delivery ? ` (${caseDate(x.full_delivery)})` : ''}`,
      `Runs ${when}`].filter(Boolean).map(caseX).join('. ');
    return `<div class="case-lgr"><span class="case-lgn">${x.ticker ? caseCo(x.ticker, `<b>${caseX(x.ticker)}</b>`) + ' ' : ''}${caseX(x.n)}</span>`
      + `<span class="case-lga${tag === 'E' ? ' case-e' : ''}">${amt} ${caseTag(tag)}</span>`
      + `<span class="case-lgt" data-tip="${caseX(when)}"><i class="case-lgs${sk ? '' : ' nos'}${ek ? '' : ' noe'}" style="left:${X(a)}%;width:${Math.max(1.2, X(b) - X(a)).toFixed(2)}%"></i></span>`
      + `<span class="case-lgc">${caseTap(`led:${i}`, `<span class="case-cn case-cn-${cn[0]}">${cn[1]}</span>`, terms)}</span></div>`;
  }).join('');
  return `<section class="case-sec">${caseH4('Who it is signed with', 'minimum and maximum dollars, the term, and the way out')}<div class="case-led">`
    + `<div class="case-lgr case-lgh"><span>Counterparty</span><span>$</span><span class="case-lgt case-lgax">${ticks.map(y => `<b style="left:${X(y)}%">’${String(y).slice(2)}</b>`).join('')}</span><span>Exit</span></div>${rows}</div></section>`;
}
function caseBookHtml(D) {
  const A = caseObj(D.commitments.annual);
  if (!caseArr(A.years).length) return '';
  const rows = caseArr(A.rows);
  const lg = rows.map((r, i) => `<span class="case-bkli">${caseTap(`book:${i}`, `<i class="case-sw case-k${i % 7}${r.tag === 'E' ? ' case-hatch' : ''}${r.exit ? ' case-sw-exit' : ''}"></i>${caseX(r.k)} ${caseTag(r.tag)}${r.exit ? ' <span class="case-cn case-cn-exit">exit-able</span>' : ''}`, caseX([r.note, `${A.years.map((y, j) => `${y} ${caseB(r.v[j])}`).join(' · ')}`].filter(Boolean).join('. ')))}</span>`).join('');
  return `<section class="case-sec">${caseH4('The compute book, by year', `signed deals tied to the filing’s totals, plus the outlined SpaceXAI option and capacity with no fixed price; filing rows solid, our split hatched`)}`
    + `<div class="case-chart" data-case-chart="book">${caseChartSvg('book', D)}</div><div class="case-bkl">${lg}</div>`
    + `<p class="case-cap">${caseTap('book:method', 'How the years are spread', caseX(A.method || '') + (D.commitments.compute_2026_note ? ` 2026 estimate: ${caseX(D.commitments.compute_2026_note)}.` : ''))}</p></section>`;
}
function caseExitsHtml(D) {
  const E = caseArr(D.commitments.exits).slice().sort((p, q) => (caseYm(p.d) || 0) - (caseYm(q.d) || 0));
  if (!E.length) return '';
  return `<div class="case-pan">${caseH4('Exit windows', 'where the book can shrink')}<ol class="case-rail">`
    + E.map(x => `<li><span class="case-rd"><b>${caseX(caseDate(x.d))}</b><span class="case-cdn">${caseX(caseCountdown(x.d))}</span></span><span>${caseX(x.k)}${caseFin(x.v) ? ` <b>${caseB(x.v)}</b>` : ''}</span></li>`).join('') + '</ol></div>';
}
function caseRnHtml(D) {                           // revenue needed: (book − cash used) ÷ (1 − non-compute cash cost share), against each case
  const A = caseObj(D.commitments.annual), ys = caseArr(A.years), tot = caseArr(A.total);
  if (!ys.length || tot.length !== ys.length) return '';
  const book = caseSum(tot), cash = CASE.rn.cash, cost = CASE.rn.cost, need = (book - cash) / (1 - cost), per = need / ys.length;
  const cs = caseArr(D.scenarios.cases).map(c => ({ c, v: caseSum(ys.map(y => (caseArr(c.years).find(r => r.y === y) || {}).rev)) }));
  const mx = Math.max(need, ...cs.map(x => x.v)) || 1;
  const chip = (k, v, lab) => { const on = CASE.rn[k] === v; return `<button type="button" class="cv-chip cv-chip-sm${on ? ' on' : ''}" aria-pressed="${on}" data-case-rn="${k}:${v}">${lab}</button>`; };
  const span = `${ys[0]}–${String(ys[ys.length - 1]).slice(2)}`;
  return `<div class="case-pan">${caseH4('Revenue the book needs', `${span}, if nothing else is paid`)}`
    + `<div class="case-rnc"><span class="case-asg"><span class="case-ask">Cash used</span>${CASE_RN_CASH.map(v => chip('cash', v, v ? caseB(v) : '$0')).join('')}</span>`
    + `<span class="case-asg"><span class="case-ask" data-tip="Cash costs other than compute (people, sales and partners, other) as a share of revenue: they ran 28–31% in 2026">Other cash costs</span>${CASE_RN_COST.map(v => chip('cost', v, casePct(v * 100))).join('')}</span></div>`
    + `<p class="case-flow"><span>(${caseB(book)} book</span><span class="op">−</span><span>${caseB(cash)} cash)</span><span class="op">÷</span><span>(1 − ${casePct(cost * 100)})</span><span class="op">=</span><b>${caseB(need)}</b><span class="muted">≈ ${caseB(per)} a year ${caseTag('E')}</span></p>`
    + `<div class="case-rnb"><div class="case-ldr"><span class="case-ldk">Needed</span><span class="case-ldb"><i class="case-rn-need" style="width:${(need / mx * 82).toFixed(1)}%"></i><b>${caseB(need)}</b></span></div>`
    + cs.map(x => `<div class="case-ldr"><span class="case-ldk">${caseX(x.c.label || x.c.id)}</span><span class="case-ldb"><i class="case-c-${caseX(x.c.id)} case-rn-c" style="width:${(x.v / mx * 82).toFixed(1)}%"></i><b>${caseB(x.v)}</b></span></div>`).join('') + '</div>'
    + `<p class="case-cap">${caseTap('rn:how', 'What this leaves out', `The book is a floor: it is the minimum compute signed for (${ys.map((y, i) => `${y} ${caseB(tot[i])}`).join(' · ')}), not the whole compute bill, and it leaves out capacity with no fixed dollar amount after the spread shown. Each case's bar is its revenue over the same years.`)}</p></div>`;
}
function caseCommitTable(D) {
  const T = caseObj(D.commitments.table), cols = caseArr(T.cols);
  if (!cols.length) return '';
  return caseFold('commit:table', `The filing’s payment table <span class="cv-more-s">(fixed schedule, $bn ${caseTag(T.tag)})</span>`,
    `<div class="case-scroll"><table class="case-tbl"><thead><tr><th></th>${cols.map(c => `<th>${caseX(c)}</th>`).join('')}</tr></thead><tbody>`
    + caseArr(T.rows).map(r => `<tr><th>${caseX(r.k)}</th>${cols.map((c, i) => `<td>${caseB(r.v[i])}</td>`).join('')}</tr>`).join('')
    + (caseArr(T.total).length ? `<tr class="case-tt"><th>Total</th>${cols.map((c, i) => `<td>${caseB(T.total[i])}</td>`).join('')}</tr>` : '') + '</tbody></table></div>');
}
function caseCommitPage(D) {
  const two = [caseExitsHtml(D), caseRnHtml(D)].filter(Boolean).join('');
  return caseBucketsHtml(D) + caseLedgerHtml(D) + caseBookHtml(D) + (two ? `<section class="case-sec"><div class="case-two">${two}</div></section>` : '') + caseCommitTable(D);
}

/* ---- page 4 · Gaps ---- */
function caseGapsPage(D) {
  const G = caseArr(D.gaps);
  const cell = (s, v) => G.map((g, i) => [g, i]).filter(([g]) => g.sev === s && g.val === v)
    .map(([g, i]) => `<button type="button" class="case-gp case-sev${g.sev}" data-case-gap="${i}" data-tip="${caseX(`${i + 1}. ${g.t}`)}" aria-label="${caseX(`Gap ${i + 1}: ${g.t}`)}">${i + 1}</button>`).join('');
  let grid = '';
  for (const s of [3, 2, 1]) {
    grid += `<span class="case-gyl">${['', 'Low', 'Mid', 'High'][s]}</span>`;
    for (const v of [1, 2, 3]) grid += `<span class="case-gc case-gc-s${s}v${v}">${cell(s, v)}</span>`;
  }
  grid += '<span></span>' + ['Low', 'Mid', 'High'].map(t => `<span class="case-gxl">${t}</span>`).join('');
  const cats = [];
  G.forEach((g, i) => { let c = cats.find(x => x.k === g.cat); if (!c) cats.push(c = { k: g.cat, l: [] }); c.l.push([g, i]); });
  const list = cats.map(c => `<div class="case-gcat"><h5 class="case-h5">${caseX(c.k || 'Other')} <span class="muted">(${c.l.length})</span></h5><ol class="case-gl">`
    + c.l.map(([g, i]) => `<li id="case-gap-${i}"><span class="case-gp case-sev${g.sev}" aria-hidden="true">${i + 1}</span>`
      + caseTap(`gap:${i}`, `<b>${caseX(g.t)}</b>${g.v ? ` <span class="case-gv">${caseX(g.v)}</span>` : ''}`, `${caseX(g.body || '')} <span class="case-w">Severity ${g.sev} of 3 · validity ${g.val} of 3</span> ${caseSrc(D, g.src)}`)
      + '</li>').join('') + '</ol></div>').join('');
  return `<section class="case-sec">${caseH4(`${G.length} gaps in the statements and balance sheet`, 'how valid against how severe; tap a number for the gap')}`
    + `<div class="case-gw"><span class="case-gya">Severity ↑</span><div class="case-gg">${grid}</div><span class="case-gxa">Validity →</span></div></section>`
    + `<section class="case-sec">${caseH4('By category', 'the finding first; the detail on a tap')}<div class="case-gls">${list}</div></section>`;
}

/* ---- page 5 · Claims check ---- */
function caseClaimsPage(D) {
  const CL = D.claims, leg = caseObj(CL.status_legend), all = caseArr(CL.claims), f = CASE.cf && leg[CASE.cf] ? CASE.cf : '';
  const keys = Object.keys(leg), n = k => all.filter(c => c.status === k).length;
  const bar = keys.filter(k => n(k)).map(k => `<i class="case-sb case-st-${(CASE_ST[k] || ['', 'ln'])[1]}" style="width:${(n(k) / (all.length || 1) * 100).toFixed(2)}%" data-tip="${caseX(`${(CASE_ST[k] || [k])[0]}: ${n(k)} — ${leg[k]}`)}">${n(k)}</i>`).join('');
  const chips = `<button type="button" class="cv-chip cv-chip-sm${f ? '' : ' on'}" aria-pressed="${!f}" data-case-cf="">All <span class="n">${all.length}</span></button>`
    + keys.filter(k => n(k)).map(k => `<button type="button" class="cv-chip cv-chip-sm case-cfc${f === k ? ' on' : ''}" aria-pressed="${f === k}" data-case-cf="${caseX(k)}" data-tip="${caseX(leg[k])}"><i class="case-sw case-st-${(CASE_ST[k] || ['', 'ln'])[1]}"></i>${caseX((CASE_ST[k] || [k])[0])} <span class="n">${n(k)}</span></button>`).join('');
  const rows = all.map((c, i) => [c, i]).filter(([c]) => !f || c.status === f).map(([c, i]) => {
    const st = CASE_ST[c.status] || [c.status, 'ln'];
    const note = [c.note, c.masked ? 'Figures masked: broker or third-party estimates are not shown on the site' : ''].filter(Boolean).map(caseX).join(' · ');
    return `<div class="case-clr"><span class="case-clt">${caseX(c.topic || '')}</span>`
      + `<span class="case-clc">${caseTap(`cl:${c.id != null ? c.id : i}`, caseX(c.claim), note ? `${note} ${caseSrc(D, c.src)}` : caseSrc(D, c.src))}</span>`
      + `<span class="case-clf">${caseX(c.filing || '—')}</span><span class="case-cls"><span class="case-pill case-st-${st[1]}" data-tip="${caseX(leg[c.status] || '')}">${caseX(st[0])}</span></span></div>`;
  }).join('');
  return `<section class="case-sec"><p class="case-plain">Checked against the final prospectus; the write-up's Valuation section was paywalled and not read.</p>`
    + `${caseH4(`${all.length} claims checked`, `${n('verified')} verified · ${n('close')} close${CL.as_of ? ` · as of ${caseX(caseDate(CL.as_of))}` : ''}`)}`
    + `<div class="case-sbar" role="img" aria-label="${caseX(keys.filter(k => n(k)).map(k => `${(CASE_ST[k] || [k])[0]} ${n(k)}`).join(', '))}">${bar}</div>`
    + `<div class="case-cfs" role="group" aria-label="Filter by status">${chips}</div>`
    + `<div class="case-cl"><div class="case-clr case-clh"><span>Topic</span><span>Claim</span><span>In the filing</span><span>Status</span></div>${rows || '<p class="case-note">No claim has this status.</p>'}</div></section>`;
}

/* ---- page 6 · vs the closest rival ---- */
function casePeerUnit(u) { const s = String(u || '').trim(); return s === '$bn' || s === 'USD bn' ? '$bn' : s; }
function casePeerVal(v, u) {                       // [big, small]
  const un = casePeerUnit(u);
  if (un === '$bn') return caseBp(v);
  if (un === '%') return [`${v < 0 ? '−' : ''}${caseNum(Math.abs(v), Number.isInteger(v) ? 0 : 1)}`, '%'];
  if (un === 'x') return [`${caseNum(v, Number.isInteger(v) ? 0 : 1)}`, '×'];
  return [caseNum(v, Number.isInteger(v) ? 0 : 1), caseX(un)];
}
function casePeerCell(c, rowUnit, hi, key) {
  if (!c) return '<div class="case-pc case-pc-na">—</div>';
  const u = c.unit || rowUnit, num = caseFin(c.v), est = c.tag === 'E' || c.tag === 'P';
  const val = num ? casePeerVal(c.v, u) : null;
  return `<div class="case-pc${hi ? ' case-pc-hi' : ''}${est ? ' case-e' : ''}">`
    + (val ? `<span class="case-pv">${val[0]}<small>${val[1]}</small></span>` : `<span class="case-pn">${caseX(c.note || 'not disclosed')}</span>`)
    + `<span class="case-pd">${c.d ? caseX(caseDate(c.d)) : ''} ${caseTag(c.tag)}${caseSrcUrls(c.src)}</span>`
    + (val && c.note ? caseTap(key, 'note', caseX(c.note), 'case-how') : '') + '</div>';
}
function casePeersPage(D) {
  const P = D.peers, rows = caseArr(P.rows), A = P.a || D.name, B = P.vs || 'peer';
  const body = rows.map((r, i) => {
    const a = r.a || {}, b = r.b || {}, ua = casePeerUnit(a.unit || r.unit), ub = casePeerUnit(b.unit || r.unit);
    const bar = caseFin(a.v) && caseFin(b.v) && ua === ub && (a.v > 0) === (b.v > 0) && a.v !== 0 && b.v !== 0;
    const sa = bar ? Math.abs(a.v) / (Math.abs(a.v) + Math.abs(b.v)) * 100 : 0;
    return `<div class="case-pr"><div class="case-pk">${caseX(r.k)}${r.unit ? ` <small>${caseX(r.unit)}</small>` : ''}</div>${casePeerCell(r.a, r.unit, r.hi === 'a', `pr:${i}:a`)}${casePeerCell(r.b, r.unit, r.hi === 'b', `pr:${i}:b`)}`
      + (bar ? `<div class="case-psb" role="img" aria-label="${caseX(`${A} ${Math.round(sa)}% of the pair, ${B} ${Math.round(100 - sa)}%`)}"><i class="case-psa" style="width:${sa.toFixed(1)}%"></i><i class="case-psv" style="width:${(100 - sa).toFixed(1)}%"></i></div>` : '') + '</div>';
  }).join('');
  const S = caseObj(P.series), rr = caseObj(S.run_rate);
  const race = caseArr(rr.a).length && caseArr(rr.b).length ? `<div class="case-pan">${caseH4('Run-rate race', `${caseX(A)} vs ${caseX(B)}, $bn`)}<div class="case-chart" data-case-chart="race">${caseChartSvg('race', D)}</div>`
    + `<div class="case-lg"><span><i class="case-sw case-pa"></i>${caseX(A)} ${caseTag('R')}</span><span><i class="case-sw case-pb"></i>${caseX(B)} ${caseTag('P')}</span></div>`
    + (rr.a_note ? `<p class="case-cap">${caseTap('race:note', 'How the line is drawn', `${caseX(A)}: ${caseX(rr.a_note)}. ${caseX(B)}: its own or press-reported run-rates.`)}</p>` : '') + '</div>' : '';
  const menlo = caseArr(S.menlo).length ? `<div class="case-pan">${caseH4(`Enterprise API share ${caseTag('P')}`, 'Menlo survey')}<div class="case-chart" data-case-chart="menlo">${caseChartSvg('menlo', D)}</div>`
    + `<div class="case-lg"><span><i class="case-sw case-pa"></i>${caseX(A)}</span><span><i class="case-sw case-pb"></i>${caseX(B)}</span><span><i class="case-sw case-pg"></i>Google</span></div></div>` : '';
  const val = caseArr(S.openai_valuation).length ? `<section class="case-sec">${caseH4(`${caseX(B)}’s private rounds ${caseTag('P')}`, `against ${caseX(A)}’s value at the close (legal and fully diluted)`)}<div class="case-chart" data-case-chart="pval">${caseChartSvg('pval', D)}</div></section>` : '';
  return `<section class="case-sec"><p class="case-plain">${caseX(P.note || '')}</p><div class="case-pm"><div class="case-pr case-ph"><div></div><div>${caseX(A)}</div><div>${caseX(B)}</div></div>${body}</div></section>`
    + (race || menlo ? `<section class="case-sec"><div class="case-two">${race}${menlo}</div></section>` : '') + val;
}

/* ---------- charts: SVG drawn at the host's measured width (caseRedraw re-measures) ---------- */
const CASE_CH_W = { rev: 640, qtr: 640, book: 640, race: 420, menlo: 420, pval: 640 };
const caseF1 = v => (Math.round(v * 10) / 10).toString();
function caseNice(v) {
  if (!(v > 0)) return 1;
  const p = Math.pow(10, Math.floor(Math.log10(v))), n = v / p;
  return (n <= 1 ? 1 : n <= 2 ? 2 : n <= 2.5 ? 2.5 : n <= 5 ? 5 : 10) * p;
}
function caseTicks(top, n) { const st = caseNice(top / n), out = []; for (let v = 0; v <= top + 1e-9; v += st) out.push(+v.toFixed(6)); return out; }
function caseSpread(items, gap, lo, hi) {          // end labels: keep at least `gap` px apart, inside [lo, hi]
  items.sort((p, q) => p.y - q.y);
  for (let i = 1; i < items.length; i++) if (items[i].y - items[i - 1].y < gap) items[i].y = items[i - 1].y + gap;
  const over = items.length ? items[items.length - 1].y - hi : 0;
  if (over > 0) items.forEach(it => { it.y -= over; });
  for (let i = items.length - 2; i >= 0; i--) if (items[i + 1].y - items[i].y < gap) items[i].y = items[i + 1].y - gap;
  if (items.length && items[0].y < lo) { const d = lo - items[0].y; items.forEach(it => { it.y += d; }); }
  return items;
}
const caseSvgOpen = (w, h, label, cls) => `<svg class="case-svg${cls ? ' ' + cls : ''}" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" preserveAspectRatio="xMinYMin meet" role="img" aria-label="${caseX(label)}">`;
const caseHatchDefs = id => `<defs><pattern id="${id}" patternUnits="userSpaceOnUse" width="6" height="6" patternTransform="rotate(45)"><line class="case-htl" x1="0" y1="0" x2="0" y2="6"/></pattern></defs>`;
function caseYAxis(top, L, R, w, Y, fmt) {
  return caseTicks(top, 4).map(v => `<line class="case-gl0" x1="${L}" x2="${w - R}" y1="${caseF1(Y(v))}" y2="${caseF1(Y(v))}"/><text class="case-ax" x="${L - 4}" y="${caseF1(Y(v) + 3.5)}" text-anchor="end">${fmt(v)}</text>`).join('');
}
function caseRevSvg(D, w) {
  const SC = D.scenarios, cases = caseArr(SC.cases), years = caseYearsOf(D), first = years[0], last = years[years.length - 1];
  const xs = (cases.some(c => caseFin(c.rev2026)) ? [first - 1] : []).concat(years);
  const ser = cases.map(c => xs.map(y => [y, y === first - 1 ? c.rev2026 : (caseArr(c.years).find(r => r.y === y) || {}).rev]).filter(p => caseFin(p[1])));
  const band = caseArr(D.capacity_implied).filter(r => r && xs.includes(r.y) && caseFin(r.rev_at_45pct) && caseFin(r.rev_at_55pct));
  const vmax = Math.max(1, ...ser.flat().map(p => p[1]), ...band.map(r => Math.max(r.rev_at_45pct, r.rev_at_55pct)));
  const top = caseNice(vmax * 1.04), H = 230, L = 44, R = w < 480 ? 66 : 92, T = 16, B = 22, pw = w - L - R, ph = H - T - B;
  const X = y => L + (xs.length > 1 ? (y - xs[0]) / (xs[xs.length - 1] - xs[0]) : 0.5) * pw, Y = v => T + ph - v / top * ph;
  let s = caseSvgOpen(w, H, `Revenue paths ${xs[0]}–${last}: ` + cases.map((c, i) => `${c.label || c.id} ${caseB((ser[i].slice(-1)[0] || [0, null])[1])} in ${last}`).join(', '));
  s += caseYAxis(top, L, R, w, Y, v => (v ? caseB(v) : '0'));
  s += xs.map(y => `<text class="case-ax" x="${caseF1(X(y))}" y="${H - 6}" text-anchor="middle">${y}</text>`).join('');
  if (band.length > 1) {
    const up = band.map(r => `${caseF1(X(r.y))},${caseF1(Y(r.rev_at_45pct))}`), dn = band.slice().reverse().map(r => `${caseF1(X(r.y))},${caseF1(Y(r.rev_at_55pct))}`);
    s += `<polygon class="case-band" points="${up.concat(dn).join(' ')}"><title>Compute book = 45–55% of revenue</title></polygon>`;
    s += `<polyline class="case-bandl" points="${up.join(' ')}"/><polyline class="case-bandl" points="${band.map(r => `${caseF1(X(r.y))},${caseF1(Y(r.rev_at_55pct))}`).join(' ')}"/>`;
  }
  if (xs.includes(CASE_YEAR) && CASE_YEAR !== last) s += `<line class="case-cdline" x1="${caseF1(X(CASE_YEAR))}" x2="${caseF1(X(CASE_YEAR))}" y1="${T - 6}" y2="${T + ph}"/><text class="case-ax case-cdt" x="${caseF1(X(CASE_YEAR) + 4)}" y="${T + 2}">case date</text>`;
  const ends = [];
  ser.forEach((p, i) => {
    const id = caseX(cases[i].id);
    s += `<polyline class="case-ln case-c-${id}" points="${p.map(q => `${caseF1(X(q[0]))},${caseF1(Y(q[1]))}`).join(' ')}"/>`;
    s += p.map(q => `<circle class="case-dot case-c-${id}" cx="${caseF1(X(q[0]))}" cy="${caseF1(Y(q[1]))}" r="2.6" data-tip="${caseX(`${cases[i].label || cases[i].id} ${q[0]}: revenue ${caseB(q[1])}`)}"/>`).join('');
    const e = p[p.length - 1];
    if (e) ends.push({ y: Y(e[1]), t: `${cases[i].label || cases[i].id} ${caseMoney0(e[1])}`, id });
  });
  if (band.length) { const e = band[band.length - 1]; ends.push({ y: Y((e.rev_at_45pct + e.rev_at_55pct) / 2), t: `band ${caseMoney0(e.rev_at_55pct)}–${caseMoney0(e.rev_at_45pct).slice(1)}`, id: 'band' }); }
  caseSpread(ends, 12, T, T + ph).forEach(e => { s += `<text class="case-el case-c-${e.id}" x="${caseF1(L + pw + 5)}" y="${caseF1(e.y + 3.5)}">${caseX(w < 480 ? e.t.replace(/^\S+ /, '') : e.t)}</text>`; });
  return s + '</svg>';
}
function caseQtrSvg(D, w) {
  const Q = D.unit_econ.quarters, cols = caseArr(Q.cols), n = cols.length;
  const rev = cols.map((c, i) => +Q.revenue[i] || 0), cmp = cols.map((c, i) => +(Q.compute_infra || [])[i] || 0);
  const oth = cols.map((c, i) => ['personnel', 'sales_mkt_partners', 'other_opadmin'].reduce((s, k) => s + (+(Q[k] || [])[i] || 0), 0));
  const rpc = caseArr(Q.rev_per_compute);
  /* two strips on one x axis: revenue per $1 of compute on top (its own scale), the bars below — no label sits on another */
  const LS = 58, top = caseNice(Math.max(1, ...rev, ...cmp, ...oth) * 1.1), H = 270, L = 40, R = 8, T = 12 + LS, B = 20, pw = w - L - R, ph = H - T - B;
  const gw = pw / Math.max(1, n), bw = Math.max(3, Math.min(16, gw * 0.24)), Y = v => T + ph - v / top * ph;
  const rmax = Math.max(0.1, ...rpc.filter(caseFin)), RY = v => 22 + (1 - v / rmax) * (LS - 26);
  let s = caseSvgOpen(w, H, `Quarterly revenue, compute and other costs, ${cols[0]}–${cols[n - 1]}; revenue per $1 of compute ${rpc.filter(caseFin).map(v => caseTimes(v)).join(', ')}`);
  s += caseYAxis(top, L, R, w, Y, v => (v ? caseB(v) : '0'));
  cols.forEach((c, i) => {
    const cx = L + gw * (i + 0.5);
    [[rev[i], 'case-q-rev', 'Revenue', -1], [cmp[i], 'case-q-cmp', 'Compute and infrastructure', 0], [oth[i], 'case-q-oth', 'Other costs', 1]].forEach(([v, cls, k, o]) => {
      const x = cx + o * (bw + 1) - bw / 2;
      s += `<rect class="${cls}" x="${caseF1(x)}" y="${caseF1(Y(v))}" width="${caseF1(bw)}" height="${caseF1(Math.max(0.5, T + ph - Y(v)))}" data-tip="${caseX(`${c}: ${k} ${caseB(v)}`)}"/>`;
    });
    if (gw >= 30) s += `<text class="case-bv" x="${caseF1(cx - bw - 1)}" y="${caseF1(Y(rev[i]) - 3)}" text-anchor="middle">${rev[i] >= 10 ? rev[i].toFixed(0) : rev[i].toFixed(1)}</text>`;
    s += `<text class="case-ax" x="${caseF1(cx)}" y="${H - 5}" text-anchor="middle">${caseX(gw < 40 ? c.replace(/^Q(\d)'(\d\d)$/, 'Q$1') : c)}</text>`;
  });
  const pts = rpc.map((v, i) => (caseFin(v) ? [L + gw * (i + 0.5), RY(v), v] : null)).filter(Boolean);
  if (pts.length > 1) {
    s += `<text class="case-ax" x="${L}" y="10">Revenue per $1 of compute</text><line class="case-gl0" x1="${L}" x2="${w - R}" y1="${T - 8}" y2="${T - 8}"/>`;
    s += `<polyline class="case-rpl" points="${pts.map(p => `${caseF1(p[0])},${caseF1(p[1])}`).join(' ')}"/>`;
    const mi = pts.reduce((b, p, i) => (p[2] > pts[b][2] ? i : b), 0);
    s += pts.map((p, i) => `<circle class="case-rpd" cx="${caseF1(p[0])}" cy="${caseF1(p[1])}" r="2.8" data-tip="${caseX(`${cols[rpc.indexOf(p[2])] || ''} revenue per $1 of compute ${caseTimes(p[2])}`)}"/>`
      + (gw >= 34 || i === 0 || i === mi || i === pts.length - 1 ? `<text class="case-rpv" x="${caseF1(p[0])}" y="${caseF1(p[1] - 6)}" text-anchor="middle">${caseTimes(p[2])}</text>` : '')).join('');
  }
  return s + '</svg>';
}
function caseBookSvg(D, w) {
  const CM = D.commitments, A = CM.annual, ys = caseArr(A.years), rows = caseArr(A.rows), tot = caseArr(A.total), ex = caseArr(A.exitable);
  const est = caseFin(CM.compute_2026_est) ? CM.compute_2026_est : null;
  const cats = (est != null ? [{ y: '2026', t: est, est: true }] : []).concat(ys.map((y, j) => ({ y: String(y), j, t: caseFin(tot[j]) ? tot[j] : caseSum(rows.map(r => r.v[j])) })));
  const top = caseNice(Math.max(1, ...cats.map(c => c.t)) * 1.1), H = 230, L = 44, R = 8, T = 16, B = 20, pw = w - L - R, ph = H - T - B;
  const gw = pw / cats.length, bw = Math.min(64, gw * 0.56), Y = v => T + ph - v / top * ph;
  let s = caseSvgOpen(w, H, `Minimum compute book by year: ${cats.map(c => `${c.y} ${caseB(c.t)}`).join(', ')}`) + caseHatchDefs('case-ht-book');
  s += caseYAxis(top, L, R, w, Y, v => (v ? caseB(v) : '0'));
  cats.forEach((c, k) => {
    const x = L + gw * (k + 0.5) - bw / 2;
    if (c.est) {
      s += `<rect class="case-b26" x="${caseF1(x)}" y="${caseF1(Y(c.t))}" width="${caseF1(bw)}" height="${caseF1(T + ph - Y(c.t))}" data-tip="${caseX(`2026 compute, estimated: ${caseB(c.t)}${CM.compute_2026_note ? ' — ' + CM.compute_2026_note : ''}`)}"/>`
        + `<rect x="${caseF1(x)}" y="${caseF1(Y(c.t))}" width="${caseF1(bw)}" height="${caseF1(T + ph - Y(c.t))}" fill="url(#case-ht-book)"/>`;
    } else {
      let acc = 0;
      rows.forEach((r, i) => {
        const v = +r.v[c.j] || 0;
        if (v <= 0) return;
        const y1 = Y(acc + v), hh = Y(acc) - y1;
        s += `<rect class="case-k${i % 7}" x="${caseF1(x)}" y="${caseF1(y1)}" width="${caseF1(bw)}" height="${caseF1(hh)}" data-tip="${caseX(`${c.y} · ${r.k}: ${caseB(v)}${r.tag === 'E' ? ' (our spread)' : ''}`)}"/>`;
        if (r.tag === 'E') s += `<rect x="${caseF1(x)}" y="${caseF1(y1)}" width="${caseF1(bw)}" height="${caseF1(hh)}" fill="url(#case-ht-book)" pointer-events="none"/>`;
        if (r.exit) s += `<rect class="case-exb" fill="none" x="${caseF1(x + 1)}" y="${caseF1(y1 + 1)}" width="${caseF1(bw - 2)}" height="${caseF1(Math.max(0, hh - 2))}" pointer-events="none"/>`
          + (hh > 13 && bw > 36 ? `<text class="case-ext" x="${caseF1(x + bw / 2)}" y="${caseF1(y1 + hh / 2 + 3.5)}" text-anchor="middle">${bw > 60 ? `exit-able ${caseMoney0(v)}` : 'exit-able'}</text>` : '');
        acc += v;
      });
    }
    s += `<text class="case-bv" x="${caseF1(x + bw / 2)}" y="${caseF1(Y(c.t) - 4)}" text-anchor="middle">${caseB(c.t)}</text>`;
    s += `<text class="case-ax" x="${caseF1(x + bw / 2)}" y="${H - 5}" text-anchor="middle">${c.y}${c.est ? ' est.' : ''}</text>`;
  });
  return s + '</svg>';
}
function caseMi(ym) { const m = /^(\d{4})-(\d\d)/.exec(String(ym || '')); return m ? +m[1] * 12 + (+m[2] - 1) : null; }
function caseMonthly(pts) {                        // [[ym, v]] → value at a month index (straight lines between points), null outside
  const p = caseArr(pts).map(x => [caseMi(x[0]), +x[1]]).filter(x => x[0] != null && caseFin(x[1])).sort((a, b) => a[0] - b[0]);
  return m => {
    if (!p.length || m < p[0][0] || m > p[p.length - 1][0]) return null;
    for (let i = 1; i < p.length; i++) if (m <= p[i][0]) { const [m0, v0] = p[i - 1], [m1, v1] = p[i]; return m1 === m0 ? v1 : v0 + (v1 - v0) * (m - m0) / (m1 - m0); }
    return p[0][1];
  };
}
function caseCross(a, b) {                         // where line a passes line b (month index with a fraction, and the value there)
  const fa = caseMonthly(a), fb = caseMonthly(b), ia = caseArr(a).map(x => caseMi(x[0])).filter(x => x != null), ib = caseArr(b).map(x => caseMi(x[0])).filter(x => x != null);
  if (!ia.length || !ib.length) return null;
  const lo = Math.max(Math.min(...ia), Math.min(...ib)), hi = Math.min(Math.max(...ia), Math.max(...ib));
  for (let m = lo; m < hi; m++) {
    const d0 = fa(m) - fb(m), d1 = fa(m + 1) - fb(m + 1);
    if (d0 < 0 && d1 >= 0) { const t = d0 / (d0 - d1); return { m: m + t, v: fa(m) + (fa(m + 1) - fa(m)) * t }; }
  }
  return null;
}
const caseMiLabel = m => { const r = Math.round(m); return `${CASE_MON[((r % 12) + 12) % 12]} ${Math.floor(r / 12)}`; };
function caseRaceSvg(D, w) {
  const P = D.peers, rr = P.series.run_rate, a = caseArr(rr.a), b = caseArr(rr.b), A = P.a || D.name, B = P.vs || 'peer';
  const all = a.concat(b), ms = all.map(x => caseMi(x[0])).filter(x => x != null), m0 = Math.min(...ms), m1 = Math.max(...ms);
  const top = caseNice(Math.max(1, ...all.map(x => +x[1] || 0)) * 1.08), H = 220, L = 40, R = w < 380 ? 60 : 104, T = 14, Bm = 20, pw = w - L - R, ph = H - T - Bm;
  const X = m => L + (m1 > m0 ? (m - m0) / (m1 - m0) : 0.5) * pw, Y = v => T + ph - v / top * ph;
  const cr = caseCross(a, b);
  let s = caseSvgOpen(w, H, `Run-rate: ${A} ${caseB(+a[a.length - 1][1])}, ${B} ${caseB(+b[b.length - 1][1])}${cr ? `; ${A} passed ${B} around ${caseMiLabel(cr.m)}` : ''}`);
  s += caseYAxis(top, L, R, w, Y, v => (v ? caseB(v) : '0'));
  for (let y = Math.ceil(m0 / 12); y * 12 <= m1; y++) s += `<text class="case-ax" x="${caseF1(X(y * 12))}" y="${H - 5}" text-anchor="middle">${y}</text>`;
  const line = (pts, cls, name) => `<polyline class="case-ln ${cls}" points="${pts.map(x => `${caseF1(X(caseMi(x[0])))},${caseF1(Y(+x[1]))}`).join(' ')}"/>`
    + pts.map(x => `<circle class="case-dot ${cls}" cx="${caseF1(X(caseMi(x[0])))}" cy="${caseF1(Y(+x[1]))}" r="2.4" data-tip="${caseX(`${name} ${caseDate(x[0])}: ${caseB(+x[1])}`)}"/>`).join('');
  s += line(b, 'case-pb', B) + line(a, 'case-pa', A);
  if (cr) {
    const cx = X(cr.m), cy = Y(cr.v), lbl = `${A} passes ~${caseMiLabel(cr.m)} (~${caseB(Math.round(cr.v))})`;
    s += `<circle class="case-xo" cx="${caseF1(cx)}" cy="${caseF1(cy)}" r="5"/><text class="case-xt" x="${caseF1(Math.max(L + 2, Math.min(cx - 8, L + pw - 4)))}" y="${caseF1(cy - 10)}" text-anchor="end">${caseX(w < 380 ? `passes ~${caseMiLabel(cr.m)}` : lbl)}</text>`;
  }
  const ends = [{ y: Y(+a[a.length - 1][1]), t: `${A} ${caseB(+a[a.length - 1][1])}`, c: 'case-pa' }, { y: Y(+b[b.length - 1][1]), t: `${B} ${caseB(+b[b.length - 1][1])}`, c: 'case-pb' }];
  caseSpread(ends, 12, T, T + ph).forEach(e => { s += `<text class="case-el ${e.c}" x="${caseF1(L + pw + 5)}" y="${caseF1(e.y + 3.5)}">${caseX(w < 380 ? e.t.replace(/^.* (\S+)$/, '$1') : e.t)}</text>`; });
  return s + '</svg>';
}
function caseMenloSvg(D, w) {
  const M = caseArr(D.peers.series.menlo), n = M.length, H = 200, L = 30, R = 6, T = 14, B = 30, pw = w - L - R, ph = H - T - B;
  const top = Math.min(1, caseNice(Math.max(0.1, ...M.flatMap(m => [m.a, m.b, m.g].filter(caseFin))) * 1.12)), Y = v => T + ph - v / top * ph;
  const gw = pw / Math.max(1, n), bw = Math.max(3, Math.min(14, gw * 0.26));
  let s = caseSvgOpen(w, H, `Enterprise API share by period: ${M.map(m => `${m.p} ${Math.round(m.a * 100)}% vs ${Math.round(m.b * 100)}%`).join('; ')}`);
  s += caseYAxis(top, L, R, w, Y, v => `${Math.round(v * 100)}%`);
  M.forEach((m, i) => {
    const cx = L + gw * (i + 0.5);
    [['a', 'case-pa', -1], ['b', 'case-pb', 0], ['g', 'case-pg', 1]].forEach(([k, cls, o]) => {
      const v = m[k];
      if (!caseFin(v)) return;
      const x = cx + o * (bw + 1) - bw / 2;
      s += `<rect class="${cls}" x="${caseF1(x)}" y="${caseF1(Y(v))}" width="${caseF1(bw)}" height="${caseF1(Math.max(0.5, T + ph - Y(v)))}" data-tip="${caseX(`${m.p}: ${Math.round(v * 100)}%`)}"/>`;
      if (gw >= 54 || k === 'a') s += `<text class="case-bv" x="${caseF1(x + bw / 2)}" y="${caseF1(Y(v) - 3)}" text-anchor="middle">${Math.round(v * 100)}</text>`;
    });
    const lab = String(m.p).replace(/ \(to (\w+)\)/, '·$1');
    s += `<text class="case-ax" x="${caseF1(cx)}" y="${H - 16}" text-anchor="middle">${caseX(lab.length > 8 && gw < 64 ? lab.slice(0, 7) : lab)}</text>`;
  });
  return s + '</svg>';
}
function casePvalSvg(D, w) {
  const V = caseArr(D.peers.series.openai_valuation).map(x => [caseYm(x[0]), +x[1], x[0]]).filter(x => x[0] != null && caseFin(x[1])), L0 = D.live;
  const refs = [[L0.mcap_legal, 'legal'], [L0.mcap_fd, 'fully diluted']].filter(x => caseFin(x[0]));
  const x0 = Math.min(...V.map(v => v[0])), x1 = Math.max(...V.map(v => v[0]), caseYm(L0.date) || 0);
  const top = caseNice(Math.max(1, ...V.map(v => v[1]), ...refs.map(r => r[0])) * 1.08), H = 190, L = 44, R = w < 480 ? 92 : 156, T = 12, B = 20, pw = w - L - R, ph = H - T - B;
  const X = v => L + (x1 > x0 ? (v - x0) / (x1 - x0) : 0.5) * pw, Y = v => T + ph - v / top * ph;
  const A = D.peers.a || D.name, B2 = D.peers.vs || 'peer';
  let s = caseSvgOpen(w, H, `${B2} private rounds: ${V.map(v => `${caseDate(v[2])} ${caseB(v[1])}`).join(', ')}; ${A} at the close ${refs.map(r => `${caseB(r[0])} ${r[1]}`).join(', ')}`);
  s += caseYAxis(top, L, R, w, Y, v => (v ? caseB(v) : '0'));
  for (let y = Math.ceil(x0); y <= x1; y++) s += `<text class="case-ax" x="${caseF1(X(y))}" y="${H - 5}" text-anchor="middle">${y}</text>`;
  refs.forEach(r => { s += `<line class="case-ref" x1="${L}" x2="${caseF1(L + pw)}" y1="${caseF1(Y(r[0]))}" y2="${caseF1(Y(r[0]))}"/>`; });
  const ends = refs.map(r => ({ y: Y(r[0]), t: `${A} ${caseB(r[0])} ${r[1]}` }));
  caseSpread(ends, 12, T, T + ph).forEach(e => { s += `<text class="case-el case-reft" x="${caseF1(L + pw + 5)}" y="${caseF1(e.y + 3.5)}">${caseX(w < 480 ? e.t.replace(/^\S+ /, '') : e.t)}</text>`; });
  s += `<polyline class="case-ln case-pb" points="${V.map(v => `${caseF1(X(v[0]))},${caseF1(Y(v[1]))}`).join(' ')}"/>`;
  s += V.map(v => `<circle class="case-dot case-pb" cx="${caseF1(X(v[0]))}" cy="${caseF1(Y(v[1]))}" r="2.8" data-tip="${caseX(`${B2} ${caseDate(v[2])}: ${caseB(v[1])}`)}"/><text class="case-bv" x="${caseF1(X(v[0]))}" y="${caseF1(Y(v[1]) - 6)}" text-anchor="middle">${caseB(v[1])}</text>`).join('');
  return s + '</svg>';
}
const CASE_CHARTS = { rev: caseRevSvg, qtr: caseQtrSvg, book: caseBookSvg, race: caseRaceSvg, menlo: caseMenloSvg, pval: casePvalSvg };
function caseChartSvg(id, D, w) { return caseTry(() => CASE_CHARTS[id](D, Math.max(260, w || CASE.w[id] || CASE_CH_W[id] || 600)), ''); }

/* ---------- notes & sources ---------- */
function caseNotesHtml(D) {
  const S = caseArr(D.sources), B = caseObj(D.basis), P = D.price, IM = D.implied, ref = caseObj(IM.ref), L = D.live;
  const src = S.map(x => `<li>${caseSafeUrl(x.u) ? `<a href="${caseX(x.u)}" target="_blank" rel="noopener">${caseX(x.t)}</a>` : caseX(x.t)}${x.d ? ` <span class="muted">${caseX(caseDate(x.d))}</span>` : ''}${x.kind ? ` <span class="case-kind">${caseX(x.kind)}</span>` : ''}</li>`).join('');
  const basis = [B.filing && `Filing: ${caseX(B.filing)}`, B.period && `Period: ${caseX(B.period)}`, B.next_report && `Next report: ${caseX(caseDate(B.next_report))}`, D.units && `Units: ${caseX(D.units)}${D.cur ? ` (${caseX(D.cur)})` : ''}`, D.as_of && `Case file as of ${caseX(caseDate(D.as_of))}`].filter(Boolean).join(' · ');
  const px = [`IPO price $${caseFin(P.ipo_price) ? P.ipo_price.toFixed(2) : '—'}; close $${L.price.toFixed(2)} (${caseX(caseDate(L.date))}, ${L.src === 'tv' ? 'TradingView' : 'reference price'})`,
    `Net cash ${caseB(P.net_cash)}: ${caseX(P.net_cash_note || '')}`,
    caseFin(P.shoe_shares) ? `Greenshoe: ${caseNum(P.shoe_shares, 3)}B shares for ${caseB(P.shoe_cash)} (legal count ${caseNum(P.shares_legal_shoe, 3)}B if exercised)` : '',
    P.note ? caseX(P.note) : ''].filter(Boolean).map(t => `<li>${t}</li>`).join('');
  const meth = [IM.method && `<li><b>What the price needs:</b> ${caseX(IM.method)}</li>`, IM.rule && `<li><b>Reads:</b> ${caseX(IM.rule)}</li>`,
    D.scenarios.method && `<li><b>Cases:</b> ${caseX(D.scenarios.method)}</li>`,
    caseFin(ref.ev) ? `<li><b>Research reference</b> at $${P.ref_price.toFixed(2)} (${caseX(caseDate(P.ref_date))}): EV ${caseB(ref.ev)}, fully diluted ${caseNum(ref.fd_shares, 3)}B, needs ${caseB(ref.fcf2030)} of free cash / ${caseB(ref.rev2030)} of revenue in 2030 over ${caseNum(ref.t, 2)} years; reads ${caseArr(IM.reads).map(r => `${caseX(r.id)} ${caseX(r.read)}${caseFin(r.gap_pct) ? ' ' + casePct(r.gap_pct, 0, true) : ''}`).join(' · ')}.</li>` : ''].filter(Boolean).join('');
  const tags = Object.keys(CASE_TAGS).map(t => `<span>${caseTag(t)} ${caseX(CASE_TAGS[t][1])}</span>`).join('');
  return caseFold('notes', `Notes &amp; sources <span class="cv-more-s">(${S.length})</span>`,
    `<p class="case-note">${basis}</p><div class="case-tags">${tags}</div>`
    + `<h5 class="case-h5">Sources</h5><ol class="case-srcs">${src}</ol>`
    + `<h5 class="case-h5">Price and share count</h5><ul class="case-nl2">${px}</ul><div class="case-fdw">${caseFdHtml(D)}</div>`
    + `<h5 class="case-h5">Method</h5><ul class="case-nl2">${meth}</ul>`, 'case-notes');
}

/* ---------- the page ---------- */
function casePageHtml(sym, D) {
  if (D === null) return `<h3>Case</h3><p class="case-fail">The case file for ${caseX(sym)} could not be loaded. It will be tried again the next time this tab opens.</p>`;
  if (!D) return '<h3>Case</h3><div class="cv-skel">Loading the case file…</div>';
  const a = caseAs(D, sym), C = caseCalc(D, a), pg = casePgFor(D);
  const page = pg === 'unit' ? caseUnitPage(D) : pg === 'commit' ? caseCommitPage(D) : pg === 'gaps' ? caseGapsPage(D)
    : pg === 'claims' ? caseClaimsPage(D) : pg === 'peers' ? casePeersPage(D) : caseBullPage(D, a, C);
  return `<div class="case-root${CASE.txt ? ' case-text-on' : ''}" data-case-key="${caseX(sym)}" data-case-page="${caseX(pg)}">`
    + caseHeadHtml(D)
    + `<p class="case-verdict">${caseX(C.verdict)}</p>`
    + caseTilesHtml(D, a, C)
    + caseAsmHtml(D, a)
    + caseNavHtml(D, pg)
    + `<div class="case-page" id="case-page" role="tabpanel" data-case-pgid="${caseX(pg)}">${page}</div>`
    + caseNotesHtml(D)
    + '</div>';
}

/* ---------- show / hide, load, paint ---------- */
function caseLatch(boot) {                         // &dev=1 and &cpg=<page> survive company.js rewriting the hash: at load they are
  try {                                            // read from window.CV_BOOT_HASH too (index.html saves the hash before any rewrite)
    const h = String(location.href || ''), hs = String(location.hash || ''), bh = boot && typeof window !== 'undefined' ? String(window.CV_BOOT_HASH || '') : '';
    if (/[#&?]dev=1\b/.test(h) || /[#&?]dev=1\b/.test(bh) || caseLsGet('cv.dev') === '1') CASE.dev = true;
    const m = /[#&]cpg=([a-z]+)/.exec(hs) || /[#&]cpg=([a-z]+)/.exec(bh);
    if (m) CASE.hpg = m[1];
  } catch (e) { /* no location (tests) */ }
}
function caseBox() { return typeof document !== 'undefined' && document.getElementById ? document.getElementById('cv-case') : null; }
function caseVisible(box) {
  if (typeof CV === 'object' && CV && typeof CV.sec === 'string') return CV.sec === 'case';
  return !!(box && box.offsetParent !== null);
}
function caseCovered(sym) { return !!(CASE.idx && caseArr(CASE.idx.covered).includes(String(sym || ''))); }
function caseBtn(on) {                             // the sub-tab button shows only for covered companies (and, until CASE_LIVE, in dev mode)
  if (typeof document === 'undefined' || !document.querySelectorAll) return;
  document.querySelectorAll('.cv-subnav [data-cvsec="case"]').forEach(b => { b.hidden = !on; if (b.classList) b.classList.toggle('case-on', on); });
}
function caseFallback() {                          // landed on &sec=case for a company without a case file: Overview, never a blank tab
  if (typeof CV !== 'object' || !CV || CV.sec !== 'case' || typeof cvSetSec !== 'function') return;
  setTimeout(() => { if (CV.sec === 'case' && !(CASE.S && (CASE_LIVE || CASE.dev) && caseCovered(CASE.S.symbol))) caseTry(() => cvSetSec('overview')); }, 0);
}
function caseDataDir() { return typeof DATA_DIR === 'string' ? DATA_DIR : 'data/'; }
function caseLoadIndex() {
  if (CASE.idxP) return CASE.idxP;
  CASE.idxP = fetch(caseDataDir() + 'case/index.json', { cache: 'no-store' }).then(r => (r.ok ? r.json() : null)).catch(() => null)
    .then(d => { CASE.idx = d && typeof d === 'object' && Array.isArray(d.covered) ? d : null; if (!CASE.idx) CASE.idxP = null; return CASE.idx; });
  return CASE.idxP;
}
function caseLoad(sym) {
  if (CASE.P[sym]) return CASE.P[sym];
  CASE.P[sym] = fetch(caseDataDir() + 'case/' + encodeURIComponent(sym) + '.json', { cache: 'no-store' }).then(r => (r.ok ? r.json() : null)).catch(() => null)
    .then(d => {
      const ok = !!(d && typeof d === 'object' && d.schema === 'case-v1' && d.live && d.price && d.scenarios && d.implied);
      CASE.D[sym] = ok ? d : null;
      if (!ok) delete CASE.P[sym];
      return CASE.D[sym];
    });
  return CASE.P[sym];
}
function caseStamp(sym) {                          // what the painted page shows: a differing stamp repaints
  const D = CASE.D[sym];
  if (!D) return `${sym}|${D === null ? 'fail' : 'wait'}`;
  const a = caseAs(D, sym);
  return [sym, CASE.pg || '', a.r, a.m, a.f, a.sh, a.y, CASE.rn.cash, CASE.rn.cost, CASE.cf].join('|');
}
function caseSyncHash() {                          // &cpg=<page> on the Case tab's own hash (Bear → Bull is the default and stays off it)
  try {
    if (typeof location === 'undefined' || typeof history === 'undefined' || !history.replaceState) return;
    const h = String(location.hash || '');
    if (!/^#company=/.test(h) || !/&sec=case(?:&|$)/.test(h)) return;
    const base = h.replace(/&cpg=[^&]*/g, ''), nh = CASE.pg && CASE.pg !== 'bull' ? `${base}&cpg=${CASE.pg}` : base;
    if (nh !== h) history.replaceState(history.state, '', nh);
  } catch (e) { /* file:// */ }
}
function caseMeasure(root) {                       // charts drawn at the width they actually have (a hidden pane measured zero)
  const el = root || caseBox(), D = CASE.S && CASE.D[CASE.S.symbol];
  if (!el || !el.querySelectorAll || !D) return;
  el.querySelectorAll('[data-case-chart]').forEach(h => {
    const id = h.dataset.caseChart, w = Math.round(h.clientWidth || 0);
    if (!CASE_CHARTS[id] || w < 200 || Math.abs(w - (+h.dataset.caseW || 0)) <= 4) return;
    CASE.w[id] = w;
    h.innerHTML = caseChartSvg(id, D, w);
    h.dataset.caseW = String(w);
  });
}
function casePaint(focusSel) {
  const box = caseBox(), S = CASE.S;
  if (!box || !S) return;
  const D = CASE.D[S.symbol];
  caseBind(box);
  box.innerHTML = casePageHtml(S.symbol, D);
  box.dataset.caseSym = S.symbol;
  box.dataset.caseStamp = caseStamp(S.symbol);
  caseMeasure(box);
  if (D) { caseSsSet(CASE_SS_PG, CASE.pg || 'bull'); caseSyncHash(); }
  if (focusSel && box.querySelector) { const f = box.querySelector(focusSel); if (f && f.focus) f.focus({ preventScroll: true }); }
}
function caseRender(S, again) {
  if (!S) return;
  CASE.S = S;
  caseLatch();
  if (!(CASE_LIVE || CASE.dev)) { caseBtn(false); caseFallback(); return; }
  if (CASE.idx === undefined || (CASE.idx === null && !again)) {          // the covered list first (a failed load is retried on the next open)
    const tok = ++CASE.itok;
    caseLoadIndex().then(() => { if (tok === CASE.itok && CASE.S) caseRender(CASE.S, true); });
    return;
  }
  const sym = String(S.symbol || ''), on = caseCovered(sym);
  caseBtn(on);
  if (!on) { caseFallback(); return; }
  const box = caseBox();
  if (!box || !caseVisible(box)) return;           // the case file is fetched only when the Case tab shows (caseRedraw paints then)
  if (box.dataset.caseSym === sym && box.dataset.caseStamp === caseStamp(sym) && box.querySelector('.case-root')) return;
  if (!CASE.D[sym]) {
    if (CASE.D[sym] === null) delete CASE.D[sym];  // the last load failed: try again
    const tok = ++CASE.tok;
    if (box.dataset.caseSym !== sym || !box.querySelector('.cv-skel')) { box.innerHTML = '<h3>Case</h3><div class="cv-skel">Loading the case file…</div>'; box.dataset.caseSym = sym; box.dataset.caseStamp = ''; }
    caseLoad(sym).then(() => { if (tok === CASE.tok && CASE.S && String(CASE.S.symbol) === sym) caseTry(() => casePaint()); });
    return;
  }
  caseTry(() => casePaint());
}
function caseRedraw() {
  if (!CASE.S) return;
  const box = caseBox();
  if (!box || box.offsetParent === null) return;  // pane hidden: drawn when shown (cvShowPane calls this again)
  if (box.dataset.caseSym !== String(CASE.S.symbol) || box.dataset.caseStamp !== caseStamp(String(CASE.S.symbol)) || !box.querySelector('.case-root')) { caseRender(CASE.S); return; }
  caseMeasure(box);
  caseSyncHash();                                  // company.js may have rewritten the hash since the paint (boot, tab switch)
}

/* ---------- events ---------- */
function caseTapToggle(t) {
  const el = t.closest('.case-t');
  if (!el) return false;
  const k = el.dataset.ck, on = !el.classList.contains('open');
  el.classList.toggle('open', on);
  const l = el.querySelector('.case-tl');
  if (l) l.setAttribute('aria-expanded', String(on));
  if (k) { if (on) CASE.open.add(k); else CASE.open.delete(k); }
  return true;
}
function caseClick(e) {
  const t = e.target && e.target.closest ? e.target : null, S = CASE.S;
  if (!t || !S) return;
  const D = CASE.D[S.symbol];
  if (!D) return;
  const as = t.closest('[data-case-as]');
  if (as) {
    const v = as.dataset.caseAs, cur = caseAs(D, S.symbol);
    if (v === 'reset') caseAsSet(D, S.symbol, caseDefaults(D));
    else { const i = v.indexOf(':'), k = v.slice(0, i), raw = v.slice(i + 1); cur[k] = k === 'sh' ? raw : +raw; caseAsSet(D, S.symbol, cur); }
    caseTry(() => casePaint(v === 'reset' ? '[data-case-as^="r:"].on' : `[data-case-as="${v}"]`));
    return;
  }
  const pg = t.closest('[data-case-pg]');
  if (pg) { CASE.pg = pg.dataset.casePg; CASE.hpg = null; caseTry(() => casePaint(`[data-case-pg="${CASE.pg}"]`)); return; }
  if (t.closest('[data-case-txt]')) {
    CASE.txt = !CASE.txt;
    caseLsSet(CASE_LS_TXT, CASE.txt ? '1' : '0');
    const root = caseBox() && caseBox().querySelector('.case-root'), b = t.closest('[data-case-txt]');
    if (root) root.classList.toggle('case-text-on', CASE.txt);
    if (b) { b.classList.toggle('on', CASE.txt); b.setAttribute('aria-pressed', String(CASE.txt)); b.textContent = `Text ${CASE.txt ? 'On' : 'Off'}`; }
    return;
  }
  const cf = t.closest('[data-case-cf]');
  if (cf) { const k = cf.dataset.caseCf; CASE.cf = CASE.cf === k ? '' : k; caseTry(() => casePaint(`[data-case-cf="${CASE.cf}"]`)); return; }
  const rn = t.closest('[data-case-rn]');
  if (rn) { const [k, v] = rn.dataset.caseRn.split(':'); if (k in CASE.rn && caseFin(+v)) CASE.rn[k] = +v; caseTry(() => casePaint(`[data-case-rn="${k}:${v}"]`)); return; }
  const gp = t.closest('[data-case-gap]');
  if (gp) {
    const i = gp.dataset.caseGap, li = caseBox() && caseBox().querySelector(`#case-gap-${i}`);
    if (li) {
      const tt = li.querySelector('.case-t');
      if (tt && !tt.classList.contains('open')) caseTapToggle(tt);
      li.classList.add('case-flash');
      setTimeout(() => li.classList.remove('case-flash'), 1600);
      if (li.scrollIntoView) li.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
    return;
  }
  if (t.closest('a, button, input, select, label')) return;       // links (data-cvgo → company.js) and other controls go on
  if (t.closest('.case-tl')) caseTapToggle(t);
}
function caseKeydown(e) {
  const t = e.target;
  if (!t || !t.classList) return;
  if ((e.key === 'Enter' || e.key === ' ') && t.classList.contains('case-tl')) { e.preventDefault(); caseTapToggle(t); return; }
  if ((e.key === 'ArrowRight' || e.key === 'ArrowLeft') && t.dataset && t.dataset.casePg && t.parentElement) {
    const bs = [...t.parentElement.querySelectorAll('[data-case-pg]')], i = bs.indexOf(t), n = bs[(i + (e.key === 'ArrowRight' ? 1 : bs.length - 1)) % bs.length];
    if (n && n !== t) { e.preventDefault(); CASE.pg = n.dataset.casePg; caseTry(() => casePaint(`[data-case-pg="${CASE.pg}"]`)); }
  }
}
function caseFoldToggle(e) {
  const d = e.target;
  if (!d || !d.dataset || !d.dataset.caseFold) return;
  if (d.open) CASE.folds.add(d.dataset.caseFold); else CASE.folds.delete(d.dataset.caseFold);
}
function caseBind(box) {
  if (!box || !box.addEventListener || box.dataset.caseBound) return;
  box.dataset.caseBound = '1';
  box.addEventListener('click', caseClick);
  box.addEventListener('keydown', caseKeydown);
  box.addEventListener('toggle', caseFoldToggle, true);
}

/* boot: the URL's dev flag and page, the remembered Text switch, charts re-measured on a resize */
caseLatch(true);
CASE.txt = caseLsGet(CASE_LS_TXT) === '1';
if (typeof window !== 'undefined' && window.addEventListener) {
  window.addEventListener('resize', () => { clearTimeout(CASE._rz); CASE._rz = setTimeout(() => caseTry(() => { const b = caseBox(); if (b && b.offsetParent !== null) caseMeasure(b); }), 150); });
  window.addEventListener('hashchange', caseLatch);
}
