/* company_landscape.js — sector landscapes on Competitor Analysis (2026-11-30, brief state/briefs/sector-landscape.md).
   A landscape is one sector drawn whole: its layers (who does what, how each is paid, its key risk), every company in
   them, who competes with whom, who pays whom, and the sector report behind it. The sector is DATA, never code: nothing
   here knows a company, a layer or a unit, so a second sector needs no change.
   Three places, one visual code ("here" pill = the open company · numbered badge = its rivals, closest first · $ badge
   and dotted edge = it has a contract, stake or guarantee with them · colour = the layer, never the only cue):
     Overview card  #cv-lsc   "Where it fits": layer and role, its rivals as tiles, then the whole landscape, compact
     Landscape tab  #cv-lscp  verdict tiles · its competitors (one matrix) · who pays it / who it pays · key risks,
                              dates and the risk map · the whole landscape, full size, with one-click views
     Board          All companies ▸ Sector landscapes (window.CV_BOARDS id 'sectors'): Map · Money · Who pays whom ·
                              Market · Compare · Valuation · Why it fell · Debates · Dates & risks · Full report.
                              A page shows only when its block is in the file. Hash &lsid=<sector>&lspg=<page>.
   Data (pipeline/build_landscape.py): data/landscapes.json (the index, read once a visit), data/landscape/<id>.json
   (the core, after first paint, for a covered company or the board) and data/landscape/<id>.report.json (board only).
   A company no landscape covers costs the index alone, and &sec=landscape falls back to Overview.
   Hooks in company.js (not edited here): CV_SECS 'landscape' (button hidden until covered), lscRender(S) on every
   company open, lscRedraw() when a pane shows.
   Every company name is a real link: one on the site opens on its Landscape tab, a private one opens an inline panel.
   Every figure prints its tag (R reported · G guided · P press · E estimate) and a tap shows its basis and source. Long
   text sits behind a tap (.lsc-t > .lsc-tl + .lsc-tx) and stays in the DOM; Text On opens it all. The read is a
   reverse read (what the price needs beside what is delivered), never a valuation. */
'use strict';

const LSC_LIVE = true;                             // live since 2026-11-30; set false to show it only with &dev=1 or localStorage cv.dev=1
const LSC = {
  S: null, idx: undefined, idxP: null, itok: 0, C: {}, CP: {}, R: {}, RP: {}, tok: 0, otok: 0,
  pick: {}, mode: 'all', sort: {}, lay: {}, open: new Set(), txt: false, dev: false,
  bel: null, bS: null, btok: 0, bsid: '', bpg: '', want: null, w: {}, font: '', cv2d: null, today: null, _rz: 0,
};
const LSC_HUES = 8;                                // layer hues (.lsc-u0 … .lsc-u7, an order checked for colour-blind readers); a ninth layer is grey
const LSC_LS_TXT = 'lsc.txt.v1';                   // Text On/Off (a per-viewer convenience)
const LSC_LS_BD = 'lsc.board.v1';                  // the board's last sector and page
const LSC_MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const LSC_TAGS = {
  R: 'Reported by the company, a filing or the firm that measured it',
  G: 'Company guidance',
  P: 'Press or another secondary source',
  E: 'Our estimate',
};
const LSC_TAGW = { R: 'Reported', G: 'Company guidance', P: 'Press', E: 'Our estimate' };
const LSC_READ = {                                 // the builder gives each read its word (its FAIR_HI is 0.35); these explain it
  Undemanding: ['chip-green', 'The price needs no more than is delivered: needs ÷ delivers − 1 is at or below 0'],
  Fair: ['chip-grey', 'The price needs up to 35% more than is delivered'],
  Demanding: ['chip-red', 'The price needs more than 35% above what is delivered'],
};
const LSC_SIZE = { ev: ['EV', 'enterprise value'], mcap: ['cap', 'market value'], value: ['round', 'last closed private round'] };
/* w: the kind beside a figure; n: in a heading. m: contract money (rent, lease, supply); the rest only moves if something goes wrong, or is a stake: never added to it */
const LSC_KIND = {
  rent: { w: 'rent', n: 'rent', m: 1, tip: 'Pays to use capacity or a service' },
  lease: { w: 'lease', n: 'leases', m: 1, tip: 'Leases a site or equipment for years' },
  supply: { w: 'supply', n: 'supply', m: 1, tip: 'Buys equipment, parts or services' },
  backstop: { w: 'guarantee', n: 'guarantees', m: 0, tip: 'A guarantee or promise to buy what others do not: money moves only if it is called on' },
  investment: { w: 'stake', n: 'stakes', m: 0, tip: 'Shares, notes, warrants or other money put in' },
};
const LSC_MODES = [
  ['all', 'Everything', 'Every company, with this company, its rivals and its contracts marked'],
  ['rivals', 'Competitors', 'Its rivals, numbered closest first; the rest fade'],
  ['money', 'Money links', 'Who it has a contract, stake or guarantee with, and how much; the rest fade'],
  ['size', 'Size', 'Each layer from its biggest company to its smallest'],
  ['high', 'Off high', 'How far each share price is below its highest of the past 52 weeks, biggest fall first'],
];
const LSC_PAGES = [
  ['map', 'Map', 'The verdict, every layer and company, and the risk map'],
  ['money', 'Money', 'What each step of the chain earns, and how the profit changes'],
  ['pays', 'Who pays whom', 'Every named contract by payer and receiver, then guarantees, stakes and each company’s biggest buyer'],
  ['market', 'Market', 'How big it is, how big it could get, who sells and who spends'],
  ['compare', 'Compare', 'One layer at a time, every company on the same columns'],
  ['value', 'Valuation', 'What each price needs against what is delivered; signed revenue, falls and deals'],
  ['why', 'What moved it', 'Indexed share prices with numbered events, the causes, and what held up'],
  ['debates', 'Debates', 'Where the evidence leans on each open question'],
  ['dates', 'Dates & risks', 'What is due and when, and what would change the picture'],
  ['report', 'Full report', 'The whole report to read or download, how it was worked out, and its sources'],
];
const LSC_PIDS = new Set(LSC_PAGES.map(p => p[0]));
const LSC_TIP_CO = 'Opens its Landscape tab';
const LSC_TIP_PV = 'Private company: opens its value, contracts and risks here';

/* ═══════════════ helpers ═══════════════ */
const lscX = s => (s == null ? '' : String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])));
const lscFin = v => typeof v === 'number' && isFinite(v);
const lscArr = x => (Array.isArray(x) ? x.filter(v => v != null) : []);
const lscObj = x => (x && typeof x === 'object' && !Array.isArray(x) ? x : {});
const lscStr = x => (typeof x === 'string' ? x.trim() : lscFin(x) ? String(x) : '');
function lscTry(fn, dflt) { try { const v = fn(); return v === undefined ? dflt : v; } catch (e) { console.error('Landscape', e); return dflt; } }
function lscLsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
function lscLsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* storage blocked: lasts for this visit */ } }
const lscSafeUrl = u => (/^https?:\/\/[^\s<>"']+$/i.test(String(u || '')) ? String(u) : '');
function lscHost(u) { const m = /^https?:\/\/(?:www\.)?([^/?#:]+)/i.exec(String(u || '')); return m ? m[1] : 'source'; }
const lscSym = s => (typeof dispSym === 'function' ? dispSym(s) : String(s == null ? '' : s));
const lscEsc = s => (typeof CSS !== 'undefined' && CSS.escape ? CSS.escape(s) : String(s).replace(/["\\\]]/g, '\\$&'));
const lscOrd = n => { const t = n % 100, u = n % 10; return n + (t > 10 && t < 14 ? 'th' : u === 1 ? 'st' : u === 2 ? 'nd' : u === 3 ? 'rd' : 'th'); };
const lscAnd = a => (a.length < 2 ? a.join('') : `${a.slice(0, -1).join(', ')} and ${a[a.length - 1]}`);
const lscLabel = s => String(s == null ? '' : s).replace(/\s*\([^)]*\)\s*$/, '');   // "Big clouds (buyers and rivals)" → "Big clouds", where room is short
const lscClamp = (v, a, b) => Math.max(a, Math.min(b, v));

/* numbers: a true minus sign; $ billions print as on the AI compute page ($64.9B · $7.06B · $856M), market values as on
   Markets ($3.66T · $8.7B), so the same figure reads the same everywhere */
function lscB(v, signed) {
  if (!lscFin(v)) return '—';
  const s = v < 0 ? '−' : signed && v > 0 ? '+' : '', a = Math.abs(v);
  if (a === 0) return '$0';
  if (a >= 999.95) return `${s}$${(a / 1000).toFixed(2).replace(/\.?0+$/, '')}T`;
  if (Number.isInteger(a)) return `${s}$${a}B`;
  if (a >= 10) return `${s}$${a.toFixed(1)}B`;
  if (a >= 0.9995) return `${s}$${a.toFixed(2).replace(/0$/, '')}B`;
  return a >= 0.001 ? `${s}$${Math.round(a * 1000)}M` : `${s}$${+(a * 1000).toFixed(2)}M`;
}
function lscCap(v) {
  if (!lscFin(v)) return '—';
  const s = v < 0 ? '−' : '', a = Math.abs(v);
  return a >= 1000 ? `${s}$${(a / 1000).toFixed(2)}T` : a >= 1 ? `${s}$${a.toFixed(1)}B` : `${s}$${(a * 1000).toFixed(1)}M`;
}
const lscMn = (v, d = 1) => (lscFin(v) ? `${v < 0 ? '−' : ''}$${Number.isInteger(v) ? Math.abs(v) : Math.abs(v).toFixed(d)}M` : '—');   // $ millions, = company_compute.js aicMw
const lscTimes = v => (lscFin(v) ? `${v < 0 ? '−' : ''}${Math.abs(v) < 1 ? Math.abs(v).toFixed(2) : Math.abs(v).toFixed(1)}×` : '—');
function lscNum(v, d) {
  if (!lscFin(v)) return '—';
  const p = (d == null ? String(+Math.abs(v).toFixed(2)) : Math.abs(v).toFixed(d)).split('.');
  return (v < 0 ? '−' : '') + p[0].replace(/\B(?=(\d{3})+(?!\d))/g, ',') + (p[1] ? '.' + p[1] : '');
}
function lscPct(v, d, signed) {                    // percent in; d null: as many decimals as it has, up to one
  if (!lscFin(v)) return '—';
  const a = d == null ? String(+Math.abs(v).toFixed(1)) : Math.abs(v).toFixed(d);
  return (+a === 0 ? '' : v < 0 ? '−' : signed ? '+' : '') + a + '%';
}
const lscPctLive = v => (!lscFin(v) ? '—' : Math.abs(v) >= 1000 ? `${v > 0 ? '>' : '<−'}999%` : lscPct(v, 1, true));   // as on Markets: one decimal, off-scale growth capped
const lscGap = g => lscPct(lscFin(g) ? g * 100 : null, 0, true);                  // a fraction in: 0.2844 → +28%, as on the AI compute page
function lscUnit(u) {                              // "$M per MW-year" → how a number in that unit prints, and the words after it
  const s = lscStr(u), m = /^\$(?:([TBMK])(?![A-Za-z]))?\s*(.*)$/.exec(s);
  if (m) {
    const f = { T: v => lscB(v * 1000), B: v => lscB(v), M: v => lscMn(v), K: v => `$${lscNum(v)}K` }[m[1]] || (v => `${v < 0 ? '−' : ''}$${lscNum(Math.abs(v), Math.abs(v) < 10 && v % 1 ? 2 : Math.abs(v) < 100 && v % 1 ? 1 : 0)}`);
    return { f, tail: m[2], all: s };
  }
  if (/^%/.test(s)) return { f: v => lscPct(v), tail: s.replace(/^%\s*/, ''), all: s };
  return { f: v => lscNum(v) + (s === 'x' || s === '×' ? '×' : ''), tail: s === 'x' || s === '×' ? '' : s, all: s };
}
function lscRange(lo, hi, f) {                     // "$20–25M": one currency sign, one unit
  if (!(lscFin(lo) && lscFin(hi)) || Math.abs(hi - lo) < 1e-9) return f(lscFin(lo) ? lo : hi);
  let a = f(lo);
  const b = f(hi).replace(/^\$/, ''), u = /[A-Za-z%×]+$/.exec(a);
  if (u && b.endsWith(u[0])) a = a.slice(0, -u[0].length);
  return `${a}–${b}`;
}

/* dates: full days, months ("2027-01") and bare years ("2028") */
function lscDate(s, short) {
  const t = lscStr(s);
  let m = /^(\d{4})-(\d\d)-(\d\d)$/.exec(t);
  if (m) return `${+m[3]} ${LSC_MON[+m[2] - 1] || ''}${short ? '' : ' ' + m[1]}`;
  m = /^(\d{4})-(\d\d)$/.exec(t);
  return m ? `${LSC_MON[+m[2] - 1] || ''} ${m[1]}` : t;
}
function lscSpan(d, to, short) {                   // "26 Jan – 4 Feb 2027" · "14–18 Mar 2027"
  const a = /^(\d{4})-(\d\d)-(\d\d)$/.exec(lscStr(d)), b = /^(\d{4})-(\d\d)-(\d\d)$/.exec(lscStr(to));
  if (!a || !b || a[0] === b[0]) return lscDate(d, short);
  if (a[1] === b[1] && a[2] === b[2]) return `${+a[3]}–${lscDate(to, short)}`;
  return `${lscDate(d, a[1] === b[1] || short)} – ${lscDate(to, short)}`;
}
const lscDay = s => { const m = /^(\d{4})(?:-(\d\d)(?:-(\d\d))?)?$/.exec(lscStr(s)); return m ? Date.UTC(+m[1], m[2] ? +m[2] - 1 : 6, m[3] ? +m[3] : m[2] ? 15 : 1) / 86400000 : NaN; };   // a month sits on its 15th, a year on 1 July
function lscToday() {
  if (LSC.today) return LSC.today;
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}
function lscCount(d, to) {                         // a countdown in plain words; a bare year has no day to count to
  const s = lscStr(d), n = lscDay(s) - lscDay(lscToday()), z = to ? lscDay(to) - lscDay(lscToday()) : n;
  if (!isFinite(n)) return '';
  if (/^\d{4}$/.test(s)) return +s < +lscToday().slice(0, 4) ? 'passed' : `sometime in ${s}`;
  const month = /^\d{4}-\d\d$/.test(s);
  if (month && s === lscToday().slice(0, 7)) return 'this month';
  if (n <= 0 && z > 0) return 'now';
  if (z < 0) return 'passed';
  if (n === 0) return 'today';
  if (n === 1) return 'tomorrow';
  if (n < 60) return `in ${month ? 'about ' : ''}${n} days`;
  return n < 730 ? `in about ${Math.round(n / 30.44)} months` : `in about ${(n / 365.25).toFixed(1)} years`;
}

/* tags, sources, taps, folds */
function lscTag(t) { return LSC_TAGS[t] ? `<i class="lsc-tag lsc-tag-${t.toLowerCase()}" data-tip="${lscX(LSC_TAGS[t])}">${t}</i>` : ''; }
const lscWeak = tags => ['E', 'P', 'G', 'R'].find(t => tags.includes(t)) || '';       // a sum is only as firm as its softest part
function lscSrc(u, label) {
  const s = lscSafeUrl(u);
  return s ? `<a class="lsc-src" href="${lscX(s)}" target="_blank" rel="noopener">${lscX(label || lscHost(s))}&nbsp;↗</a>` : '';
}
/* a visible label; the body opens on a tap (Text On opens every one). o: {cls, block, tip} */
function lscTap(cx, key, label, body, o) {
  const p = o || {}, el = p.block ? 'div' : 'span', c = p.cls ? ' ' + p.cls : '';
  if (!body) return label ? `<${el} class="lsc-t0${c}">${label}</${el}>` : '';
  const k = `${cx.at}:${key}`, on = LSC.open.has(k);
  return `<${el} class="lsc-t${c}${on ? ' open' : ''}" data-lk="${lscX(k)}"><button type="button" class="lsc-tl" aria-expanded="${on || LSC.txt}"${p.tip ? ` data-tip="${lscX(p.tip)}"` : ''}>${label}</button><${el} class="lsc-tx">${body}</${el}></${el}>`;
}
/* one line with an ellipsis: a tap wraps it in place (Text On wraps them all) */
function lscLine(cx, key, text, cls) {
  const t = lscStr(text), k = `${cx.at}:${key}`, on = LSC.open.has(k);
  return t ? `<button type="button" class="lsc-1l${cls ? ' ' + cls : ''}${on ? ' open' : ''}" data-lk="${lscX(k)}" aria-expanded="${on || LSC.txt}">${lscX(t)}</button>` : '';
}
/* a number (or a matrix cell) that opens the block holding its basis and source: lscDet in a list, lscBody at the foot of a tile or row */
const lscDomId = k => `lsc-${String(k).replace(/[^A-Za-z0-9]+/g, '-')}`;
function lscFor(cx, key, label, o) {
  const p = o || {}, k = `${cx.at}:${key}`;
  return `<button type="button" class="lsc-ft${p.cls ? ' ' + p.cls : ''}${LSC.open.has(k) ? ' on' : ''}" data-lsc-for="${lscX(k)}" aria-controls="${lscDomId(k)}" aria-expanded="${LSC.open.has(k) || LSC.txt}"${p.aria ? ` aria-label="${lscX(p.aria)}"` : ''}${p.style ? ` style="${p.style}"` : ''}${p.tip ? ` data-tip="${lscX(p.tip)}"` : ''}>${label}</button>`;
}
function lscDet(cx, key, body) { const k = `${cx.at}:${key}`; return `<li class="lsc-t lsc-det${LSC.open.has(k) ? ' open' : ''}" data-lk="${lscX(k)}" id="${lscDomId(k)}"><div class="lsc-tx">${body}</div></li>`; }
function lscBody(cx, key, body, cls) { const k = `${cx.at}:${key}`; return body ? `<div class="lsc-t lsc-bdy${cls ? ' ' + cls : ''}${LSC.open.has(k) ? ' open' : ''}" data-lk="${lscX(k)}" id="${lscDomId(k)}"><div class="lsc-tx">${body}</div></div>` : ''; }
const lscDets = (items, one) => (items.length ? `<ul class="lsc-dets"${one ? ' data-lsc-one' : ''}>${items.join('')}</ul>` : '');   // one: opening a line closes the others
const lscDag = t => (t ? `<i class="lsc-dg" data-tip="${lscX(t)}">†</i>` : '');       // a note goes by the figure it explains
/* a section: its heading, its picture, and the slot where a private company's panel opens */
function lscSec(title, sub, body, cls) {
  if (!body) return '';
  return `<section class="lsc-sec${cls ? ' ' + cls : ''}" data-lsc-host>${title ? `<h4 class="lsc-h4">${title}${sub ? ` <span class="muted">— ${sub}</span>` : ''}</h4>` : ''}${body}<div class="lsc-slot"></div></section>`;
}
function lscSteps(items, label) {                  // the shared kit's worked-number strip; plain text when the kit is absent
  if (typeof IG === 'object' && IG && typeof IG.flow === 'function') return IG.flow(items, { label });
  return `<span class="lsc-sum">${items.map(it => (typeof it === 'string' ? ` ${lscX(it)} ` : `${it.k ? it.k + ' ' : ''}<b>${it.v}</b>`)).join('')}</span>`;
}

/* ═══════════════ the sector, indexed once per file ═══════════════ */
const LSC_P = new WeakMap();
function lscNice(v, up) {                          // the nearest 1, 2 or 5 × a power of ten, at or past v
  const e = Math.pow(10, Math.floor(Math.log10(v) + 1e-12)), m = v / e;
  return (up ? [1, 2, 5, 10].find(x => x >= m - 1e-9) : [5, 2, 1].find(x => x <= m + 1e-9) || 1) * e;
}
function lscScale(vals) {                          // a log axis that starts below the smallest value, so the shortest bar still shows
  const v = vals.filter(x => lscFin(x) && x > 0);
  if (!v.length) return null;
  const lo = lscNice(Math.min(...v) / 1.25, false), hi = lscNice(Math.max(...v), true), k = Math.log(hi / lo);
  return { lo, hi, ten: 100 * Math.LN10 / k, p: x => lscClamp(Math.log(x / lo) / k * 100, 0, 100) };
}
/* links between the same two companies add up only when they are the same kind. A party named in words is never merged:
   two "unnamed" buyers may be two different companies. */
function lscGroup(D, by) {
  const out = [], seen = new Map();
  lscArr(D.links).forEach((l, i) => {
    if (!LSC_KIND[l.kind]) return;
    const f = l.from != null ? String(l.from) : '', t = l.to != null ? String(l.to) : '';
    const g0 = { i, kind: l.kind, from: by.has(f) ? f : '', to: by.has(t) ? t : '', fromName: lscStr(l.from_name) || f, toName: lscStr(l.to_name) || t, items: [l] };
    const key = g0.from && g0.to ? `${f}\u0001${t}\u0001${l.kind}` : `#${i}`, g = seen.get(key);
    if (g) g.items.push(l); else { seen.set(key, g0); out.push(g0); }
  });
  out.forEach(g => {
    const n = g.items.map(l => l.bn).filter(lscFin);
    g.bn = n.length ? n.reduce((s, v) => s + v, 0) : null;                            // null: the amount is undisclosed, never 0
    g.part = n.length > 0 && n.length < g.items.length;
    g.tag = lscWeak(g.items.map(l => l.tag));
  });
  return out;
}
function lscPrep(D) {
  let P = LSC_P.get(D);
  if (P) return P;
  const by = new Map(), lay = new Map();
  lscArr(D.layers).forEach(L => { if (L.id != null && !lay.has(L.id)) lay.set(L.id, { L, i: Math.min(lay.size, LSC_HUES), cos: [], cols: lscArr(L.cols).filter(c => c.k != null) }); });
  lscArr(D.companies).forEach(c => { if (c.id == null || by.has(c.id)) return; by.set(c.id, c); if (lay.has(c.layer)) lay.get(c.layer).cos.push(c); });
  P = { by, lay, sc: lscScale([...by.values()].map(c => lscObj(c.size).v)), G: lscGroup(D, by) };
  LSC_P.set(D, P);
  return P;
}
/* everything a view needs: the sector, its indexes, the open company (me) and how the others relate to it */
function lscCx(sid, me, at) {
  const D = LSC.C[sid];
  if (!D) return null;
  const P = lscPrep(D), cx = { sid, D, R: lscObj(LSC.R[sid]), at, by: P.by, lay: P.lay, sc: P.sc, G: P.G, me: me != null && P.by.has(me) ? me : null, meC: null, rv: new Map(), ct: new Map() };
  if (cx.me == null) return cx;
  cx.meC = P.by.get(cx.me);
  lscArr(cx.meC.rivals).forEach(id => { if (P.by.has(id) && id !== cx.me && !cx.rv.has(id)) cx.rv.set(id, cx.rv.size + 1); });
  P.G.forEach(g => { const o = g.from === cx.me ? g.to : g.to === cx.me ? g.from : ''; if (o && o !== cx.me) cx.ct.set(o, (cx.ct.get(o) || []).concat(g)); });
  return cx;
}
const lscHue = (cx, id) => { const c = cx.by.get(id), x = c && cx.lay.get(c.layer); return `lsc-u${x ? x.i : LSC_HUES}`; };
const lscLayOf = (cx, c) => cx.lay.get(c && c.layer) || { L: { id: '', label: '' }, i: LSC_HUES, cos: [], cols: [] };
const lscHref = sym => `#company=${encodeURIComponent(sym)}&sec=landscape`;
/* a company's name as a real link: on the site → its Landscape tab; private → its panel, inline */
function lscCo(cx, id, label, cls) {
  const c = cx.by.get(id), lab = label == null ? lscX(c ? c.name : id) : label, k = cls ? ' ' + cls : '';
  if (!c) return `<span class="lsc-plain${k}">${lab}</span>`;
  if (c.sym) return `<a class="lsc-co${k}" href="${lscX(lscHref(c.sym))}" data-cvgo="${lscX(c.sym)}" data-tip="${LSC_TIP_CO}">${lab}</a>`;
  return `<button type="button" class="lsc-co lsc-pv${k}" data-lsc-priv="${lscX(id)}" aria-expanded="false" data-tip="${LSC_TIP_PV}">${lab}</button>`;
}
const lscParty = (cx, g, end) => (g[end] ? lscCo(cx, g[end]) : `<span class="lsc-plain">${lscX(g[end + 'Name'] || 'Not named')}</span>`);
const lscPartyName = (cx, g, end) => (g[end] ? cx.by.get(g[end]).name : g[end + 'Name'] || 'Not named');
const lscHere = '<em class="lsc-here">here</em>';
const lscRank = n => `<em class="lsc-rk">${n}</em>`;
const lscDollar = '<em class="lsc-ctb">$</em>';
function lscBadge(cx, id) {                        // the same three marks everywhere: here · rival n · contract
  if (id === cx.me) return lscHere;
  return (cx.rv.has(id) ? lscRank(cx.rv.get(id)) : '') + (cx.ct.has(id) ? lscDollar : '');
}
/* the kinds of link this sector has, in words: "Rent and leases", "Supply, guarantees and stakes" */
function lscKindWords(cx, kinds) { const t = lscAnd(kinds.filter(k => cx.G.some(g => g.kind === k)).map(k => LSC_KIND[k].n)); return t.charAt(0).toUpperCase() + t.slice(1); }
const lscAmt = g => (g.bn == null ? 'not disclosed' : lscB(g.bn) + (g.part ? '+' : ''));
function lscRelWords(cx, id) {                     // how a company relates to the open one, in words (hover text and screen readers)
  const out = [], n = cx.rv.get(id);
  if (id === cx.me) return 'This company';
  if (n) out.push(`Rival ${n} of ${cx.rv.size}, closest first`);
  (cx.ct.get(id) || []).forEach(g => out.push(`${lscPartyName(cx, g, 'from')} → ${lscPartyName(cx, g, 'to')}: ${LSC_KIND[g.kind].w}, ${g.bn == null ? 'amount not disclosed' : lscAmt(g)}`));
  return out.join('. ');
}
function lscSize(cx, c) {                          // the map's bar: which measure, how long, how it prints; null = no bar
  const z = lscObj(c && c.size), K = LSC_SIZE[z.kind] || ['', 'size'];
  if (!lscFin(z.v) || !(z.v > 0)) return null;
  const tag = z.kind === 'value' ? lscObj(c.value).tag : lscFin(lscObj(c.carve).v) ? lscObj(c.carve).tag : '';
  return { v: z.v, p: cx.sc ? cx.sc.p(z.v) : 0, t: z.kind === 'mcap' ? lscCap(z.v) : lscB(z.v), k: K[0], long: K[1], tag, note: lscStr(z.note) };
}
const lscOff = c => { const v = lscObj(c && c.live).off_high; return lscFin(v) ? v : null; };

/* ═══════════════ one cell: a number, words or nothing ═══════════════ */
function lscFmt(v, col) {
  const live = col.from === 'live';
  if (!lscFin(v)) return lscStr(v);
  switch (col.f) {
    case 'usd_b': return live && col.k === 'mcap' ? lscCap(v) : lscB(v);
    case 'usd_m': return lscMn(v);
    case 'x': return live ? `${v < 0 ? '−' : ''}${Math.abs(v).toFixed(1)}×` : lscTimes(v);
    case 'pct': return col.from === 'read' ? lscGap(v) : live ? lscPctLive(v) : lscPct(v);
    case 'int': return lscNum(v, 0);
    default: return lscNum(v);
  }
}
/* {n: number|null, w: words, t: printed, f: the fact behind it} */
function lscCell(c, col) {
  const raw = lscObj(c.cells)[col.k], f = col.from === 'fact' && lscObj(c.facts)[col.k] ? c.facts[col.k] : null;
  if (lscFin(raw)) return { n: raw, w: '', t: (f && lscStr(f.t)) || lscFmt(raw, col), f };   // a number with its own words ("~1,000") sorts as the number and prints the words
  const w = lscStr(raw);
  if (w) return { n: null, w, t: col.f === 'date' ? lscDate(w) : w, f };
  return { n: null, w: '', t: '', f };
}
const lscIsText = col => col.f === 'txt' || col.f === 'date';
function lscFactWords(f) {                         // basis · period · note, then how firm it is and where it comes from
  const F = lscObj(f), bits = [F.basis, F.period, F.note].map(lscStr).filter(Boolean).map(lscX);
  if (LSC_TAGW[F.tag]) bits.push(LSC_TAGW[F.tag]);
  return bits.join(' · ') + (lscSafeUrl(F.src) ? ` · ${lscSrc(F.src)}` : '');
}
const lscPretty = k => { const s = String(k).replace(/_/g, ' '); return s.charAt(0).toUpperCase() + s.slice(1); };
function lscPart(cx, c, key) {                     // one side of a ratio: its label and number, from today's prices or the research
  const cols = lscLayOf(cx, c).cols, col = cols.find(x => x.k === key), live = lscObj(c.live)[key], fact = lscObj(lscObj(c.facts)[key]).v;
  const v = lscFin(live) ? live : lscFin(fact) ? fact : null;
  const as = col || { k: key, from: lscFin(live) ? 'live' : 'fact', f: /^\$B$/.test(lscStr(lscObj(lscObj(c.facts)[key]).unit)) || key === 'ev' || key === 'mcap' ? 'usd_b' : 'num' };
  return { lab: col ? col.lab : lscPretty(key), v, t: v == null ? 'not disclosed' : lscFmt(v, as) };
}
/* what is behind a number: the fact's basis and source, the day of the price, the sum, or the read's own words */
function lscWhy(cx, c, col) {
  const cell = lscCell(c, col), tip = lscStr(col.tip);
  if (col.from === 'fact') return cell.f ? lscFactWords(cell.f) : 'Not collected for this company';
  if (col.from === 'live') {
    const cut = lscObj(c.carve), off = col.k === lscObj(c.size).kind && lscFin(cut.v) ? `. The map takes off ${lscX(lscB(cut.v))}${lscTag(cut.tag)}: ${lscFactWords(Object.assign({}, cut, { tag: '' }))}` : '';
    return `${tip ? lscX(tip) + '. ' : ''}${cell.n == null ? 'No figure in today’s TradingView data' : `TradingView prices, ${lscX(lscDate(cx.D.prices_as_of))}`}${off}`;
  }
  if (col.from === 'calc') {
    const k = lscObj(col.calc), a = lscPart(cx, c, k.num), b = lscPart(cx, c, k.den);
    if (cell.n == null) return `${lscX(a.lab)} ÷ ${lscX(b.lab)}: one of them is not disclosed as a number`;
    return lscSteps([{ k: lscX(a.lab), v: lscX(a.t) }, '÷', { k: lscX(b.lab), v: lscX(b.t) }].concat(lscFin(k.mul) && k.mul !== 1 ? ['×', { k: 'unit change', v: lscX(lscNum(k.mul)) }] : [], ['=', { k: lscX(col.lab), v: lscX(cell.t) }]), `${col.lab}: ${a.lab} ${a.t} divided by ${b.lab} ${b.t} is ${cell.t}`);
  }
  return lscReadWords(cx, c) || (tip ? lscX(tip) : '');
}
function lscReadWords(cx, c) {                     // needs ÷ delivers − 1 = the gap, worked with this company's own numbers
  const r = lscObj(c.read), W = lscObj(cx.D.reads), f = lscUnit(W.unit).f;
  if (!lscFin(r.needs) && !lscFin(r.has)) return '';
  const strip = lscFin(r.needs) && lscFin(r.has) && lscFin(r.gap)
    ? lscSteps([{ k: lscX(W.needs || 'Price needs'), v: lscX(f(r.needs)) }, '÷', { k: lscX(W.has || 'Delivers'), v: lscX(f(r.has)) }, '− 1 =', { k: 'Gap', v: lscX(lscGap(r.gap)) }], 'How the gap is worked out') : '';
  const bits = [lscStr(r.basis) && `${lscX(W.has || 'Delivers')}: ${lscX(r.basis)}`, r.est ? 'An estimate (E)' : '', lscStr(W.unit) && lscX(W.unit)].filter(Boolean);
  return strip + (bits.length ? `<span class="lsc-w">${bits.join(' · ')}</span>` : '');
}
function lscReadChip(r) {
  const R = LSC_READ[lscObj(r).word];
  return R ? `<span class="chip ${R[0]} lsc-read" data-tip="${lscX(R[1])}">${lscX(r.word)}${lscFin(r.gap) ? ` <span class="lsc-gap">${lscGap(r.gap)}</span>` : ''}</span>` : '';
}
function lscPlan(cx, c) {                          // what the price needs if its planned capacity is built, next to the main read
  const r = lscObj(c && c.read);
  if (!lscFin(r.plan)) return '';
  const g = lscFin(r.has) && r.has > 0 ? r.plan / r.has - 1 : null;
  return { t: lscUnit(lscObj(cx.D.reads).unit).f(r.plan), g: lscFin(g) ? (Math.abs(g) < 0.005 ? 'level with what it delivers' : `${lscPct(Math.abs(g) * 100, 0)} ${g > 0 ? 'above' : 'below'} what it delivers`) : '' };
}
/* which of a layer's columns a company's note explains: those built on a measure the note names, else its size figure */
function lscNoteCols(c, cols) {
  const t = lscStr(c.note), out = new Set();
  if (!t) return out;
  const named = [['ev', /enterprise value|\bEV\b/i], ['mcap', /market (?:value|cap)/i], ['off_high', /52-week high/i]].filter(x => x[1].test(t)).map(x => x[0]);
  cols.forEach(col => { const k = lscObj(col.calc); if (named.includes(col.k) || (col.from === 'calc' && (named.includes(k.num) || named.includes(k.den)))) out.add(col.k); });
  if (out.size) return out;
  const z = lscObj(c.size).v, hit = cols.find(col => lscFin(z) && lscObj(c.cells)[col.k] === z) || cols.find(col => !lscIsText(col));
  if (hit) out.add(hit.k);
  return out;
}

/* ═══════════════ the landscape map ═══════════════ */
function lscRelShort(cx, id) {                     // Money links: the biggest link with the open company, from the other one's side
  const gs = (cx.ct.get(id) || []).slice().sort((a, b) => (LSC_KIND[b.kind].m - LSC_KIND[a.kind].m) || ((b.bn || 0) - (a.bn || 0)));
  if (!gs.length) return null;
  const g = gs[0], into = g.to === cx.me, w = LSC_KIND[g.kind].m ? (into ? 'pays it' : 'is paid') : g.kind === 'backstop' ? (into ? 'backs it' : 'is backed') : into ? 'funds it' : 'is funded';
  return { g, t: g.bn == null ? `${w}, not disclosed` : `${w} ${lscAmt(g)}`, more: gs.length - 1 };
}
function lscMapTile(cx, c, mode, full, top) {
  const me = c.id === cx.me, rv = cx.rv.get(c.id) || 0, ct = cx.ct.has(c.id), z = lscSize(cx, c), off = lscOff(c);
  const marks = mode === 'all', dim = cx.me != null && !me && ((mode === 'rivals' && !rv) || (mode === 'money' && !ct));
  let bar = '', val = '', say = '';
  if (mode === 'high') {
    val = off == null ? (c.sym ? 'no price history' : 'private') : lscPctLive(off);
    if (off != null) bar = `<i class="lsc-bar lsc-dn" style="width:${lscClamp(-off, 0, 100).toFixed(1)}%"></i>`;
    say = off == null ? val : `${val} from its 52-week high`;
  } else {
    const rel = mode === 'money' && !me ? lscRelShort(cx, c.id) : null;
    say = z ? `${z.long} ${z.t}` : 'size not known';
    if (rel) {
      val = `${lscX(rel.t)}${lscTag(rel.g.tag)}${rel.more ? ` <small>+${rel.more}</small>` : ''}`;
      if (rel.g.bn != null && top > 0) bar = `<i class="lsc-bar lsc-mo" style="width:${lscClamp(rel.g.bn / top * 100, 1.5, 100).toFixed(1)}%"></i>`;
    } else {
      val = z ? `<small>${z.k}</small> ${lscX(z.t)}${lscTag(z.tag)}` : 'size not known';
      if (z && mode !== 'money') bar = `<i class="lsc-bar" style="width:${z.p.toFixed(1)}%"></i>`;
    }
    val += lscDag([z && z.note, lscStr(c.note)].filter(Boolean).join('. '));
  }
  const rel = lscRelWords(cx, c.id), badge = me ? lscHere : marks ? lscBadge(cx, c.id) : mode === 'rivals' && rv ? lscRank(rv) : mode === 'money' && ct ? lscDollar : '';
  const cls = `lsc-mt${me ? ' me' : ''}${!me && rv && (marks || mode === 'rivals') ? ' rv' : ''}${!me && ct && (marks || mode === 'money') ? ' ct' : ''}${dim ? ' dim' : ''}${c.sym ? '' : ' lsc-pv'}`;
  const tip = [`${c.name}: ${lscStr(c.role)}`, z ? `${z.long.charAt(0).toUpperCase() + z.long.slice(1)} ${z.t}` : 'Size not known', off != null ? `${lscPctLive(off)} from its 52-week high` : '', rel].filter(Boolean).join('. ');
  const attr = `class="${cls}" aria-label="${lscX(`${c.name}, ${say}${rel ? '. ' + rel : ''}${c.sym ? '' : '. Private company: opens its panel'}`)}" data-tip="${lscX(tip)}"`;
  const inner = `<span class="lsc-mn">${lscX(c.name)}</span><span class="lsc-mv"><span>${val}</span>${badge ? `<span class="lsc-mb">${badge}</span>` : ''}</span><span class="lsc-tr">${bar}</span>`;
  return c.sym ? `<a ${attr} href="${lscX(lscHref(c.sym))}" data-cvgo="${lscX(c.sym)}">${inner}</a>`
    : `<button type="button" ${attr} data-lsc-priv="${lscX(c.id)}" aria-expanded="false">${inner}</button>`;
}
function lscModes(cx) {                            // the views this map can show: the open company's own two need rivals and links
  return LSC_MODES.filter(m => (m[0] !== 'rivals' || cx.rv.size) && (m[0] !== 'money' || cx.ct.size) && (m[0] !== 'high' || [...cx.by.values()].some(c => lscOff(c) != null)));
}
const lscMode = cx => (lscModes(cx).some(m => m[0] === LSC.mode) ? LSC.mode : 'all');
function lscMoneyTop(cx) { const a = [...cx.ct.keys()].map(id => lscRelShort(cx, id)).map(r => r && r.g.bn).filter(lscFin); return a.length ? Math.max(...a) : 0; }
function lscMapKey(cx, mode, full) {
  const out = [], s = cx.sc, kinds = Object.keys(LSC_SIZE).filter(k => [...cx.by.values()].some(c => lscObj(c.size).kind === k && lscSize(cx, c)));
  if (cx.me != null) {
    out.push(`<span>${lscHere} ${full ? lscX(cx.meC.name) : 'this company'}</span>`);
    if (cx.rv.size && (mode === 'all' || mode === 'rivals')) out.push(`<span>${lscRank(1)} rival, closest first</span>`);
    if (cx.ct.size && (mode === 'all' || mode === 'money')) out.push(`<span>${lscDollar} contract, stake or guarantee with it</span>`);
  }
  if (mode === 'high') out.push('<span><i class="lsc-ksw lsc-dn"></i> fall from the 52-week high; a full bar is −100%</span>');
  else if (mode === 'money') { const t = lscMoneyTop(cx); out.push(`<span>${t > 0 ? `<i class="lsc-ksw lsc-mo"></i> biggest link with it; a full bar is ${lscX(lscB(t))}, and ` : ''}no bar means the amount is not disclosed</span>`); }
  else if (s) {
    out.push(`<span><i class="lsc-ksw"></i> size, on a log scale from ${lscX(lscB(s.lo))} to ${lscX(lscB(s.hi))}; each tick is 10×</span>`);
    out.push(`<span>${kinds.map(k => `<b>${LSC_SIZE[k][0]}</b> ${LSC_SIZE[k][1]}`).join(' · ')}</span>`);
  }
  return `<p class="lsc-key">${out.join('')}</p>`;
}
function lscMapHtml(cx, mode, full) {
  const top = mode === 'money' ? lscMoneyTop(cx) : 0, num = v => (v == null ? Infinity : v);
  const rows = [...cx.lay.values()].map(x => {
    const L = x.L, cos = x.cos.slice(), mine = cx.meC && cx.meC.layer === L.id;
    if (mode === 'size') cos.sort((a, b) => ((lscSize(cx, b) || { v: 0 }).v) - ((lscSize(cx, a) || { v: 0 }).v));
    if (mode === 'high') cos.sort((a, b) => (num(lscOff(a)) - num(lscOff(b))) || 0);
    const tiles = cos.map(c => lscMapTile(cx, c, mode, full, top)).join('');
    const lab = `<span class="lsc-ml"><b>${lscX(full ? L.label : lscLabel(L.label))}</b>${full ? ` <small>${cos.length}</small>` : ''}</span>`;
    const say = [['Earns by', L.role], ['Paid', L.pay], ['Risk', L.risk]].map(([k, v], i) => `<span class="lsc-mf lsc-mf${i}"><i>${k}</i> ${lscX(lscStr(v) || 'not stated')}</span>`).join('');
    return `<div class="lsc-mr lsc-u${x.i}${mine ? ' mine' : ''}" data-lsc-host role="group" aria-label="${lscX(L.label)}">`
      + (full ? `<div class="lsc-mrh">${lab}${say}</div>` : lab)
      + `<div class="lsc-mts">${tiles}</div><div class="lsc-slot"></div></div>`;
  }).join('');
  const heads = full ? '<div class="lsc-mhd" aria-hidden="true"><span>Layer</span><span>How it makes money</span><span>What it is paid</span><span>Key risk</span></div>' : '';
  return `<div class="lsc-map ${full ? 'lsc-mapf' : 'lsc-mapc'}" style="--ten:${cx.sc ? cx.sc.ten.toFixed(2) : 100}%" data-lsc-mode="${mode}">${heads}${rows}</div>`;
}
/* the full map with its one-click views, its key and its notes */
function lscWhole(cx) {
  const mode = lscMode(cx), modes = lscModes(cx);
  const chips = `<div class="lsc-chips" role="group" aria-label="What the map shows">${modes.map(([id, lab, tip]) => `<button type="button" class="cv-chip lsc-chip${id === mode ? ' on' : ''}" data-lsc-mode-go="${id}" aria-pressed="${id === mode}" data-tip="${lscX(cx.me == null && id === 'all' ? 'Every layer and company, in the research order' : tip)}">${lab}</button>`).join('')}</div>`;
  const notes = [...cx.by.values()].map(c => { const t = [lscObj(c.size).note, c.note].map(lscStr).filter(Boolean).join('. '); return t ? `<li><b>${lscX(c.name)}</b> ${lscX(t)}</li>` : ''; }).filter(Boolean);
  return `<div class="lsc-whole" data-lsc-whole>${chips}${lscMapHtml(cx, mode, true)}${lscMapKey(cx, mode, true)}`
    + `${notes.length ? lscTap(cx, 'map-notes', `† Notes on the figures (${notes.length})`, `<ul class="lsc-ul">${notes.join('')}</ul>`, { block: 1, cls: 'lsc-tb' }) : ''}</div>`;
}

/* ═══════════════ rival tiles ═══════════════ */
function lscRvTile(cx, id) {
  const c = cx.by.get(id), me = id === cx.me, z = lscSize(cx, c), off = lscOff(c), x = lscLayOf(cx, c), far = cx.at !== 'ov' && cx.meC && !me && c.layer !== cx.meC.layer;   // Overview: the map just below shows each rival's layer
  const row = (k, p, v, cls) => `<span class="lsc-rb1"><i>${k}</i><span class="lsc-tr">${p == null ? '' : `<i class="lsc-bar${cls}" style="width:${p.toFixed(1)}%"></i>`}</span><b>${v}</b></span>`;
  const name = me ? `<b class="lsc-nm">${lscX(c.name)}</b>` : lscCo(cx, id, null, 'lsc-nm');
  return `<li class="lsc-rv ${lscHue(cx, id)}${me ? ' me' : ''}"><span class="lsc-rvn">${me ? '' : lscRank(cx.rv.get(id) || '')}${name}${me ? lscHere : cx.ct.has(id) ? lscDollar : ''}</span>`
    + `${far ? `<small class="lsc-rvl">${lscX(lscLabel(x.L.label))}</small>` : ''}`
    + row(z ? z.k : 'Size', z ? z.p : null, z ? lscX(z.t) + lscTag(z.tag) : 'not known', '')
    + row('Off high', off == null ? null : lscClamp(-off, 0, 100), off == null ? (c.sym ? 'no history' : 'private') : lscPctLive(off), ' lsc-dn') + '</li>';
}

/* ═══════════════ the Overview card ═══════════════ */
function lscSectorChips(cx) {                      // a company in two sectors picks one
  const hits = LSC.S ? lscHits(LSC.S.symbol) : [];
  if (hits.length < 2) return '';
  const name = sid => { const s = lscArr(lscObj(LSC.idx).sectors).find(x => x.id === sid); return s ? s.label : sid; };
  return `<span class="lsc-chips lsc-sch" role="group" aria-label="Sector">${hits.map(([sid]) => `<button type="button" class="cv-chip cv-chip-sm lsc-chip${sid === cx.sid ? ' on' : ''}" data-lsc-pick="${lscX(sid)}" aria-pressed="${sid === cx.sid}">${lscX(name(sid))}</button>`).join('')}</span>`;
}
const lscLayChip = (cx, c) => { const x = lscLayOf(cx, c); return `<span class="lsc-lc lsc-u${x.i}">${lscX(x.L.label)}</span>`; };
function lscOvHtml(cx) {
  const c = cx.meC, rivals = [...cx.rv.keys()].slice(0, 6);
  return `<div class="lsc-root lsc-ov${LSC.txt ? ' lsc-text-on' : ''}" data-lsc-root="ov">`
    + `<div class="lsc-oh"><h3>Where it fits</h3>${lscSectorChips(cx)}${lscLayChip(cx, c)}<span class="lsc-role">${lscX(c.role)}</span>`
    + `<a class="lsc-go" href="${lscX(lscHref(LSC.S ? LSC.S.symbol : c.sym))}" data-cvsec="landscape">How money moves, risks and dates →</a></div>`
    + (rivals.length ? `<div class="lsc-cmp" data-lsc-host><span class="lsc-ml"><b>Competes with</b></span><ul class="lsc-rvs">${lscRvTile(cx, cx.me)}${rivals.map(id => lscRvTile(cx, id)).join('')}</ul><div class="lsc-slot"></div></div>` : '')
    + lscMapHtml(cx, 'all', false) + lscMapKey(cx, 'all', false) + '</div>';
}

/* ═══════════════ the aligned matrix: one layer, every company on the same columns ═══════════════ */
const lscMxKey = (cx, lid) => `${cx.at}|${cx.sid}|${lid}`;
function lscSorted(ids, cx, col, dir) {            // numbers first (by value), then words, then blanks; text columns A to Z
  const v = id => lscCell(cx.by.get(id), col), rank = x => (lscIsText(col) ? (x.w || x.n != null ? 0 : 2) : x.n != null ? 0 : x.w ? 1 : 2);
  return ids.map((id, i) => [id, i, v(id)]).sort((a, b) => {
    const ra = rank(a[2]), rb = rank(b[2]);
    if (ra !== rb) return ra - rb;
    const d = a[2].n != null && b[2].n != null ? a[2].n - b[2].n : ra === 2 ? 0 : String(a[2].t).localeCompare(String(b[2].t));
    return d ? d * dir : a[1] - b[1];
  }).map(x => x[0]);
}
function lscBars(cx, ids, col) {                   // an inline bar's scale: from 0, or a log axis when the biggest is over 50 times the smallest
  if (!col.bar || lscIsText(col)) return null;
  const v = ids.map(id => lscCell(cx.by.get(id), col).n).filter(x => lscFin(x) && x > 0);
  if (!v.length) return null;
  const hi = Math.max(...v);
  if (v.length > 1 && hi / Math.min(...v) > 50) { const s = lscScale(v); return { log: true, p: s.p, lo: s.lo, hi: s.hi }; }
  return { log: false, p: x => lscClamp(x / hi * 100, 0, 100) };
}
function lscFactCards(cx, c, cols, skip) {         // a company's detail row: every figure with its basis, sum and source (skip: keys shown elsewhere)
  const card = (k, v, tag, why) => `<div class="lsc-fc"><span class="lsc-fck">${lscX(k)}</span><b class="lsc-fcv">${v}${lscTag(tag)}</b><span class="lsc-fcw">${why}</span></div>`;
  const out = [], rd = lscObj(c.read), seen = new Set(skip || []);
  let readDone = false;
  cols.forEach(col => {
    if (seen.has(col.k)) return;
    seen.add(col.k);
    const x = lscCell(c, col);
    if (col.from === 'read') {
      if (readDone || !LSC_READ[rd.word]) return;
      readDone = true;
      out.push(`<div class="lsc-fc lsc-fcr"><span class="lsc-fck">The read</span>${lscReadChip(rd)}<span class="lsc-fcw">${lscReadWords(cx, c)}</span></div>`);
      return;
    }
    out.push(card(col.lab, lscX(x.t || (x.f ? 'not disclosed' : '—')), x.f && x.t ? x.f.tag : '', lscWhy(cx, c, col)));
  });
  Object.keys(lscObj(c.facts)).filter(k => !seen.has(k)).forEach(k => {
    const f = lscObj(c.facts[k]), t = lscStr(f.t) || !lscFin(f.v) ? lscStr(f.t) : lscFin(f.v) ? lscUnit(f.unit === '%' ? '%' : f.unit).f(f.v) + (/^[$%]/.test(lscStr(f.unit)) ? '' : ` ${lscStr(f.unit)}`.trimEnd()) : lscStr(f.t);
    if (t || f.note) out.push(card(lscPretty(k), lscX(t || 'not disclosed'), t ? f.tag : '', lscFactWords(f)));
  });
  return `<div class="lsc-fcs">${out.join('')}</div>${lscStr(c.note) ? `<p class="lsc-note">† ${lscX(c.note)}</p>` : ''}${lscStr(lscObj(c.size).note) ? `<p class="lsc-note">† ${lscX(c.size.note)}</p>` : ''}`;
}
/* o: {pin: an id kept on top} — the open company is tinted and marked "here", never only coloured */
function lscMatrix(cx, lid, ids, o) {
  const x = cx.lay.get(lid), p = o || {};
  if (!x || !x.cols.length || !ids.length) return '';
  const cols = x.cols, key = lscMxKey(cx, lid), st = LSC.sort[key], sc = st && cols.find(c => c.k === st.k);
  let order = ids;
  if (sc) order = lscSorted(ids, cx, sc, st.d);
  if (p.pin != null && order.includes(p.pin)) order = [p.pin].concat(order.filter(id => id !== p.pin));
  const bars = {};
  cols.forEach(col => { bars[col.k] = lscBars(cx, ids, col); });
  const head = cols.map(col => {
    const on = sc && sc.k === col.k, b = bars[col.k], kind = col.from === 'live' ? 'today’s price' : col.from === 'calc' ? 'worked out' : '';
    const tip = [lscStr(col.tip), b && b.log ? `Bars use a log scale, ${lscFmt(b.lo, col)} to ${lscFmt(b.hi, col)}` : '', kind ? `Figures: ${kind}` : '', 'Click to sort'].filter(Boolean).join('. ');
    return `<th scope="col"${lscIsText(col) ? '' : ' class="num"'} aria-sort="${on ? (st.d < 0 ? 'descending' : 'ascending') : 'none'}"><button type="button" class="lsc-thb" data-lsc-sort="${lscX(key)}|${lscX(col.k)}" data-tip="${lscX(tip)}">${lscX(col.lab)}${b && b.log ? ' <i class="lsc-log">log</i>' : ''}<i class="lsc-ar" aria-hidden="true">${on ? (st.d < 0 ? '▼' : '▲') : '↕'}</i></button></th>`;
  }).join('');
  const body = order.map(id => {
    const c = cx.by.get(id), me = id === cx.me, k = `${cx.at}:mx:${cx.sid}:${id}`, open = LSC.open.has(k), nc = lscNoteCols(c, cols), rd = lscObj(c.read);
    const tds = cols.map(col => {
      const v = lscCell(c, col), dag = nc.has(col.k) ? lscDag(c.note) : '';
      if (col.from === 'read' && col.k === 'gap' && LSC_READ[rd.word]) {
        const pl = lscPlan(cx, c), far = pl && lscFin(rd.needs) && rd.needs > 0 && Math.abs(rd.plan / rd.needs - 1) > 0.25;
        return `<td class="num">${lscReadChip(rd)}${rd.est ? lscTag('E') : ''}${dag}${far ? `<small class="lsc-pl">${lscX(pl.t)} if its plan is built</small>` : ''}</td>`;
      }
      if (!v.t) return `<td class="${lscIsText(col) ? '' : 'num '}lsc-nil">${v.f ? 'not disclosed' : '—'}${dag}</td>`;
      const b = v.n != null ? bars[col.k] : null, tag = v.f ? v.f.tag : col.from === 'read' && rd.est && col.k === 'has' ? 'E' : '';
      return `<td class="${lscIsText(col) ? 'txt' : v.n == null ? 'num lsc-wd' : 'num'}"><span class="lsc-cv">${lscX(v.t)}${lscTag(tag)}${dag}</span>${b ? `<span class="lsc-tr"><i class="lsc-bar" style="width:${b.p(v.n).toFixed(1)}%"></i></span>` : ''}</td>`;
    }).join('');
    return `<tbody class="lsc-t lsc-mxb${me ? ' me' : ''}${open ? ' open' : ''}" data-lk="${lscX(k)}"><tr class="lsc-mxr"><th scope="row"><span class="lsc-mxn">${me ? '' : cx.rv.has(id) ? lscRank(cx.rv.get(id)) : ''}${me && cx.at === 'tab' ? `<b>${lscX(c.name)}</b>` : lscCo(cx, id)}${me ? lscHere : cx.ct.has(id) ? lscDollar : ''}</span>`
      + `<button type="button" class="lsc-tl lsc-mxt" aria-expanded="${open || LSC.txt}" aria-label="${lscX(`Figures, sources and key risks: ${c.name}`)}" data-tip="Every figure with its basis and source, and the key risks"></button></th>${tds}</tr>`
      + `<tr class="lsc-tx"><td colspan="${cols.length + 1}"><div class="lsc-mxd">${lscFactCards(cx, c, cols)}${lscRisks(c) ? `<h5 class="lsc-h5">Key risks</h5>${lscRisks(c)}` : ''}${lscStr(c.kill) ? `<p class="lsc-note">What would break it: ${lscX(c.kill)}</p>` : ''}</div></td></tr></tbody>`;
  }).join('');
  return `<div class="lsc-mx lsc-u${x.i}" data-lsc-mx="${lscX(key)}"><div class="lsc-scroll" tabindex="0" role="region" aria-label="${lscX(x.L.label)}: comparison table"><table class="lsc-tbl"><thead><tr><th scope="col">Company</th>${head}</tr></thead>${body}</table></div>`
    + `<p class="lsc-hint"><span class="lsc-swipe">Swipe the table sideways. </span>Tap a number for its basis, source and key risks. Words sort last and have no bar.${st ? ` <button type="button" class="lsc-lnk" data-lsc-sort="${lscX(key)}|">Back to the first order</button>` : ''}</p></div>`;
}
/* the tab's matrix: this company, then its rivals in this layer (closest first), then the rest of the layer */
function lscMineIds(cx) {
  const x = lscLayOf(cx, cx.meC), here = new Set(x.cos.map(c => c.id)), near = [...cx.rv.keys()].filter(id => here.has(id));
  return [cx.me].concat(near, x.cos.map(c => c.id).filter(id => id !== cx.me && !cx.rv.has(id)));
}

/* ═══════════════ the verdict tiles of one company ═══════════════ */
function lscVTile(cx, key, k, v, sub, why, o) {
  const p = o || {}, big = lscStr(String(v).replace(/<[^>]+>/g, '')).length;
  return `<div class="lsc-tile${p.cls ? ' ' + p.cls : ''}"><span class="lsc-tk">${lscX(k)}</span><span class="lsc-tv${big > 16 ? ' sm' : big > 10 ? ' md' : ''}">${why ? lscFor(cx, `tile:${key}`, v + lscTag(p.tag) + (p.dag || ''), { tip: 'Tap for the basis and source' }) : v + lscTag(p.tag) + (p.dag || '')}</span>${p.pic || ''}${sub ? `<span class="lsc-ts">${sub}</span>` : ''}${lscBody(cx, `tile:${key}`, why)}</div>`;
}
const lscConc = (cx, id) => lscArr(cx.D.conc).find(x => x.id === id && lscFin(x.share)) || null;
function lscTiles(cx) {
  const c = cx.meC, x = lscLayOf(cx, c), conc = lscConc(cx, c.id), rd = lscObj(c.read), nc = lscNoteCols(c, x.cols), out = [];
  const hasRead = !!LSC_READ[rd.word] && lscFin(rd.needs) && lscFin(rd.has), W = lscObj(cx.D.reads), f = lscUnit(W.unit).f;
  /* the read is one tile, and the biggest buyer's share is one: its column would repeat the same figure */
  const same = col => conc && col.from === 'fact' && col.f === 'pct' && lscObj(lscObj(c.facts)[col.k]).v === conc.share;
  let cols = x.cols.filter(col => col.from !== 'read' && !same(col) && lscCell(c, col).t);
  const room = 8 - (hasRead ? 1 : 0) - (conc ? 1 : 0), hi = cols.find(col => col.from === 'live' && col.k === 'off_high');
  if (cols.length > room) cols = hi ? cols.filter(col => col !== hi).slice(0, room - 1).concat(hi) : cols.slice(0, room);
  if (hasRead) {
    const pl = lscPlan(cx, c);
    out.push(lscVTile(cx, 'read', `${W.needs || 'Price needs'} vs ${String(W.has || 'delivers').toLowerCase()}`, `${lscX(f(rd.needs))} <small>vs ${lscX(f(rd.has))}</small>`,
      `${lscReadChip(rd)}${pl ? ` <span class="lsc-nb">If its plan is built: ${lscX(pl.t)}${pl.g ? `, ${lscX(pl.g)}` : ''}</span>` : ''}`, lscReadWords(cx, c), { tag: rd.est ? 'E' : '', cls: 'lsc-wide' }));
  }
  cols.forEach(col => {
    const v = lscCell(c, col), nums = x.cos.map(o => lscCell(o, col).n).filter(lscFin);
    const at = 1 + nums.filter(n => n > v.n).length, low = nums.filter(n => n < v.n).length === 0;
    const place = col.bar && v.n != null && nums.length > 2 ? (at === 1 ? `largest of ${nums.length}` : low ? `smallest of ${nums.length}` : `${lscOrd(at)} largest of ${nums.length}`) : '';
    const off = col === hi && v.n != null ? `<span class="lsc-tr"><i class="lsc-bar lsc-dn" style="width:${lscClamp(-v.n, 0, 100).toFixed(1)}%"></i></span>` : '';
    out.push(lscVTile(cx, col.k, col.lab, lscX(v.t) + (col.f === 'mw' && v.n != null && !/\bMW\b/i.test(col.lab) ? ' <small>MW</small>' : ''), place, lscWhy(cx, c, col), { tag: v.f ? v.f.tag : '', dag: nc.has(col.k) ? lscDag(c.note) : '', pic: off }));
  });
  if (conc) out.splice(hasRead ? 1 : 0, 0, lscVTile(cx, 'conc', 'Biggest buyer', lscX(lscPct(conc.share)), lscX(conc.basis), lscFactWords({ tag: conc.tag, src: conc.src, note: conc.note }),
    { tag: conc.tag, pic: `<span class="lsc-tr"><i class="lsc-bar lsc-mo" style="width:${lscClamp(conc.share, 0, 100).toFixed(1)}%"></i></span>` }));
  return out.length ? `<div class="lsc-tiles">${out.join('')}</div>` : '';
}

/* ═══════════════ who pays it · who it pays ═══════════════ */
function lscLinkWords(cx, g) {                     // a link's full line: who, what kind, how much, how long, what it covers, the source
  return g.items.map(l => {
    const bits = [l.term, lscFin(l.mw) ? `${lscNum(l.mw)} MW` : '', l.date ? lscDate(l.date) : '', l.label].map(lscStr).filter(Boolean).map(lscX);
    return `<span class="lsc-lw">${lscParty(cx, g, 'from')} → ${lscParty(cx, g, 'to')}: ${LSC_KIND[g.kind].w}, ${lscFin(l.bn) ? lscX(lscB(l.bn)) : 'amount not disclosed'}${lscTag(l.tag)}${bits.length ? ' · ' + bits.join(' · ') : ''}${LSC_TAGW[l.tag] ? ` · ${LSC_TAGW[l.tag]}` : ''}${lscSafeUrl(l.src) ? ` · ${lscSrc(l.src)}` : ''}</span>`;
  }).join('');
}
const lscByAmt = (a, b) => ((b.bn == null ? -1 : b.bn) - (a.bn == null ? -1 : a.bn)) || a.i - b.i;
function lscRibbons(cx, rows, side, max) {         // equal-height rows on one edge, stacked together on the company's edge; width = dollars
  const n = rows.length, H = n * 100, gap = 5, th = g => (g.bn != null && max > 0 ? Math.max(5, g.bn / max * 60) : 0), slot = g => Math.max(th(g), 5);
  let y = (H - rows.reduce((s, g) => s + slot(g), 0) - gap * (n - 1)) / 2;
  const d = rows.map((g, i) => {
    const t = th(g), s = slot(g), far = i * 100 + 50, near = y + s / 2, o = side === 'in' ? g.from : g.to;
    y += s + gap;
    const [a, b] = side === 'in' ? [far, near] : [near, far], F = v => v.toFixed(1);
    if (!t) return `<path class="lsc-rib0 ${o ? lscHue(cx, o) : `lsc-u${LSC_HUES}`}" d="M0,${F(a)}C50,${F(a)} 50,${F(b)} 100,${F(b)}"/>`;
    return `<path class="lsc-rib${LSC_KIND[g.kind].m ? '' : ' alt'} ${o ? lscHue(cx, o) : `lsc-u${LSC_HUES}`}" d="M0,${F(a - t / 2)}C50,${F(a - t / 2)} 50,${F(b - t / 2)} 100,${F(b - t / 2)}L100,${F(b + t / 2)}C50,${F(b + t / 2)} 50,${F(a + t / 2)} 0,${F(a + t / 2)}Z"/>`;
  }).join('');
  return `<span class="lsc-rw" aria-hidden="true"><svg class="lsc-ribs" viewBox="0 0 100 ${H}" preserveAspectRatio="none" focusable="false">${d}</svg></span>`;
}
function lscFlowPanel(cx, id, title, list, max, words) {
  if (!list.length) return '';
  const c = cx.by.get(id), side = s => {
    const rows = list.filter(g => g[s === 'in' ? 'to' : 'from'] === id).sort(lscByAmt), far = s === 'in' ? 'from' : 'to';
    const li = rows.map(g => {
      const one = g.items.length === 1 ? g.items[0] : null, meta = one ? [one.term, lscFin(one.mw) ? `${lscNum(one.mw)} MW` : ''].map(lscStr).filter(Boolean).join(' · ') : `${g.items.length} contracts`;
      return `<li class="lsc-fr"><span class="lsc-fn">${lscParty(cx, g, far)}</span><span class="lsc-fa">${lscFor(cx, `fl:${id}:${g.i}`, lscX(lscAmt(g)), { cls: g.bn == null ? 'nd' : '', aria: `${lscPartyName(cx, g, 'from')} to ${lscPartyName(cx, g, 'to')}: ${LSC_KIND[g.kind].w}, ${g.bn == null ? 'amount not disclosed' : lscAmt(g)}. Show the source` })}${lscTag(g.tag)}<i class="lsc-kd" data-tip="${lscX(LSC_KIND[g.kind].tip)}">${LSC_KIND[g.kind].w}</i>${meta ? `<small>${lscX(meta)}</small>` : ''}</span><span class="lsc-flb">${lscX(one ? one.label : '')}</span></li>`;
    }).join('');
    const body = rows.length ? `<ul class="lsc-frs">${li}</ul>` : '<p class="lsc-none">None disclosed</p>', rib = rows.length ? lscRibbons(cx, rows, s, max) : '';
    return `<div class="lsc-fs ${s}${rows.length ? '' : ' nil'}"><span class="lsc-fh">${words[s === 'in' ? 0 : 1]}</span>${s === 'in' ? body + rib : rib + body}</div>`;
  };
  const nil = s => !list.some(g => g[s] === id);
  return `<div class="lsc-fw${nil('from') ? ' onein' : nil('to') ? ' oneout' : ''}" role="group" aria-label="${lscX(`${title}: ${c.name}`)}"><h5 class="lsc-h5">${title}</h5>${side('in')}<div class="lsc-fmid"><b>${lscX(c.name)}</b></div>${side('out')}</div>`;
}
/* rent and leases flow through the company; supply, guarantees and stakes are kept in their own row and never added to them.
   One scale: this company's biggest link, so its small contracts still show */
function lscFlows(cx, id) {
  const mine = cx.G.filter(g => g.from === id || g.to === id), rent = mine.filter(g => g.kind === 'rent' || g.kind === 'lease'), rest = mine.filter(g => g.kind !== 'rent' && g.kind !== 'lease');
  const name = lscX(cx.by.get(id).name);
  if (!mine.length) return `<p class="lsc-none">${name}: no contract, stake or guarantee with the companies here is disclosed.</p>`;
  const max = Math.max(0, ...mine.map(g => g.bn || 0)), both = mine.some(g => g.bn == null);
  const rl = lscKindWords(cx, ['rent', 'lease']), a = lscFlowPanel(cx, id, rl, rent, max, [`Who pays ${name}`, `Who ${name} pays`]), b = lscFlowPanel(cx, id, lscKindWords(cx, ['supply', 'backstop', 'investment']), rest, max, [`Buys from, backs or funds ${name}`, `${name} buys from, backs or funds`]);
  return (a || (rl ? `<p class="lsc-none">${rl}: none disclosed, either way.</p>` : '')) + b
    + `<p class="lsc-key"><span>${max > 0 ? `<i class="lsc-ksw lsc-rsw"></i> money flows left to right; the thickest band is ${lscX(lscB(max))}` : 'money flows left to right'}</span>${both ? '<span><i class="lsc-ksw lsc-r0"></i> thin dashed line: amount not disclosed</span>' : ''}${rest.some(g => !LSC_KIND[g.kind].m) ? '<span><i class="lsc-ksw lsc-ra"></i> outlined: a guarantee or stake, not contract money</span>' : ''}<span>Contracts often overlap, so they are not a total</span></p>`
    + lscDets(mine.slice().sort(lscByAmt).map(g => lscDet(cx, `fl:${id}:${g.i}`, lscLinkWords(cx, g))), true);
}

/* ═══════════════ risks and dates ═══════════════ */
function lscBig(num) {                             // "up to $118B" → small words, a big number, small words; words alone stay whole
  const s = lscStr(num), m = /^((?:up to|about|over|under|more than|at least)\s+)?([~<>≈]?\s?[−-]?\$?\d[\d.,]*(?:[–-]\$?\d[\d.,]*)?(?:[%×¢TBMK]|\s?[kKMGTPE](?:Wh|W|B|b))?\+?)(?=$|[\s,;:(])\s*(.*)$/i.exec(s);
  if (!m || /^[+→–−]/.test(m[3]) || LSC_MON.includes(m[3].slice(0, 3))) return `<b class="lsc-bn${s.length > 22 || !/\d/.test(s) ? ' sm' : ''}">${lscX(s)}</b>`;
  return `${m[1] ? `<small>${lscX(m[1].trim())}</small> ` : ''}<b class="lsc-bn">${lscX(m[2].replace(/[,;]$/, ''))}</b>${m[3] ? ` <small>${lscX(m[3].replace(/^[,;:]\s*/, ''))}</small>` : ''}`;
}
function lscRisks(c) {
  const L = lscArr(c.risks).filter(r => lscStr(r.t) || lscStr(r.num));
  return L.length ? `<ol class="lsc-rks">${L.map(r => `<li class="lsc-rkc"><span class="lsc-rkn">${lscBig(r.num)}${lscTag(r.tag)}</span><span class="lsc-rkt">${lscX(r.t)}</span>${lscSafeUrl(r.src) ? `<span class="lsc-rks1">${lscSrc(r.src)}</span>` : ''}</li>`).join('')}</ol>` : '';
}
function lscWatch(c) {
  const L = lscArr(c.watch).filter(w => lscStr(w.t)).sort((a, b) => (lscDay(a.d) || 0) - (lscDay(b.d) || 0));
  return L.length ? `<ol class="lsc-wl">${L.map(w => `<li><span class="lsc-wd1">${lscX(lscSpan(w.d, w.to))}</span><span class="lsc-cd">${lscX(lscCount(w.d, w.to))}</span><span class="lsc-wt">${lscX(w.t)} ${lscSrc(w.src)}</span></li>`).join('')}</ol>` : '';
}
/* text widths come from the page's own font (each skin has its own); tests and a blocked canvas use an estimate */
function lscTextW(s, px, bold) {
  const t = String(s), est = t.length * px * (t === t.toUpperCase() ? 0.72 : 0.6);
  try {
    if (!LSC.cv2d && typeof document !== 'undefined' && document.createElement) { const c = document.createElement('canvas'); LSC.cv2d = c && c.getContext ? c.getContext('2d') : null; }
    if (!LSC.cv2d || !LSC.font) return est;
    LSC.cv2d.font = `${bold ? 700 : 500} ${px}px ${LSC.font}`;
    const w = LSC.cv2d.measureText(t).width;
    return w > 0 ? w * 1.03 : est;
  } catch (e) { return est; }
}
function lscWrap(text, px, max) {                  // words into lines no wider than max
  const out = [];
  lscStr(text).split(/\s+/).forEach(w => { const t = out.length ? `${out[out.length - 1]} ${w}` : w; if (out.length && lscTextW(t, px) <= max) out[out.length - 1] = t; else out.push(w); });
  return out.filter(Boolean);
}
const lscHit = (a, b) => a.x0 < b.x1 && b.x0 < a.x1 && a.y0 < b.y1 && b.y0 < a.y1;
function lscSegHit(s, b) {                         // does the line s cross the box b?
  let t0 = 0, t1 = 1;
  const dx = s.x1 - s.x0, dy = s.y1 - s.y0;
  for (const [p, q] of [[-dx, s.x0 - b.x0], [dx, b.x1 - s.x0], [-dy, s.y0 - b.y0], [dy, b.y1 - s.y0]]) {
    if (p === 0) { if (q < 0) return false; continue; }
    const r = q / p;
    if (p < 0) { if (r > t1) return false; if (r > t0) t0 = r; } else { if (r < t0) return false; if (r < t1) t1 = r; }
  }
  return true;
}
/* the risk map's geometry: every dot, and a label for each that touches no other label, dot or line. The open company is
   placed first, then its rivals, then the most crowded; several orders are tried and the tidiest one is drawn */
function lscRiskLayout(cx, width) {
  const M = lscObj(cx.D.riskmap), w = Math.max(280, Math.round(width || 620)), small = w < 600, fs = small ? 10.5 : 11.5, lh = fs + 3, half = w / 2 - 10;
  const qs = lscArr(M.quads).slice(0, 4).map(q => lscWrap(q, 11, half)), qh = (a, b) => Math.max((qs[a] || []).length, (qs[b] || []).length) * 13 + 6;
  const L = 1, R = w - 1, T = qh(0, 1) + 2, H = Math.round(lscClamp(w * 0.5, small ? 340 : 310, 400)), B = T + H;
  const px = v => L + 12 + lscClamp(v, 0, 10) / 10 * (R - L - 24), py = v => B - 12 - lscClamp(v, 0, 10) / 10 * (H - 24);
  const pts = lscArr(M.pts).filter(p => lscFin(p.x) && lscFin(p.y)).map((p, i) => {
    const c = p.id != null ? cx.by.get(p.id) : null, me = !!c && c.id === cx.me, r = me ? 7 : 5;
    const name = c ? (small && c.sym && !me ? lscSym(c.sym) : c.name) : lscStr(p.label) || lscStr(p.id), lab = me ? `${name} · here` : name;
    return { i, p, c, me, r, x: px(p.x), y: py(p.y), lab, lw: lscTextW(lab, fs, me) + 4, rv: c ? cx.rv.get(c.id) || 0 : 0 };
  });
  const dots = pts.map(q => ({ x0: q.x - q.r - 1.5, x1: q.x + q.r + 1.5, y0: q.y - q.r - 1.5, y1: q.y + q.r + 1.5 }));
  const near = q => pts.reduce((s, o) => s + (o === q ? 0 : 1 / (1 + Math.hypot(o.x - q.x, o.y - q.y) / 40)), 0);
  const rank = q => (q.me ? 0 : q.rv ? 1 : 2);
  const orders = [(a, b) => near(b) - near(a), (a, b) => a.y - b.y, (a, b) => b.y - a.y, (a, b) => a.x - b.x, (a, b) => b.x - a.x, (a, b) => b.lw - a.lw, (a, b) => near(a) - near(b)];
  const DIST = [3, 6, 10, 15, 21, 28, 36, 45, 55, 67, 81, 97, 115], SLIDE = [0.5, 0.1, 0.9, 0.3, 0.7];
  const spots = (q, d) => {                        // where a label may start (its left and top edge), nearest first
    const g = q.r + d, k = g * 0.72, w2 = q.lw, out = [[q.x + g, q.y - lh / 2], [q.x - g - w2, q.y - lh / 2]];
    SLIDE.forEach(f => out.push([q.x - w2 * f, q.y - g - lh], [q.x - w2 * f, q.y + g]));
    out.push([q.x + k, q.y - k - lh], [q.x + k, q.y + k], [q.x - k - w2, q.y - k - lh], [q.x - k - w2, q.y + k]);
    [0.55, -0.55].forEach(f => out.push([q.x + g, q.y - lh / 2 + lh * f], [q.x - g - w2, q.y - lh / 2 + lh * f]));
    return out;
  };
  let best = null;
  for (const ord of orders) {
    const seq = pts.slice().sort((a, b) => rank(a) - rank(b) || ord(a, b) || a.i - b.i), boxes = [], segs = [], at = new Map();
    let cost = 0;
    for (const q of seq) {
      let got = null, worst = null;
      for (const d of DIST) {
        for (const [x0, y0] of spots(q, d)) {
          const b = { x0, y0, x1: x0 + q.lw, y1: y0 + lh };
          if (b.x0 < L + 2 || b.x1 > R - 2 || b.y0 < T + 2 || b.y1 > B - 2) continue;
          const tx = lscClamp(q.x, b.x0, b.x1), ty = lscClamp(q.y, b.y0, b.y1), seg = Math.hypot(tx - q.x, ty - q.y) > q.r + 9 ? { x0: q.x, y0: q.y, x1: tx, y1: ty } : null;   // too far to read without a line
          const me = pts.indexOf(q), bad = boxes.filter(o => lscHit(o, b)).length + dots.filter((o, j) => j !== me && lscHit(o, b)).length + segs.filter(v => lscSegHit(v, b)).length
            + (seg ? boxes.filter(o => lscSegHit(seg, o)).length + dots.filter((o, j) => j !== me && lscSegHit(seg, o)).length : 0);
          if (!bad) { got = { b, seg, d }; break; }
          if (!worst || bad < worst.bad) worst = { b, seg, d, bad };
        }
        if (got) break;
      }
      const use = got || worst;
      if (!use) { cost += 5000; continue; }
      cost += use.d + (use.bad || 0) * 1000;
      boxes.push(use.b);
      if (use.seg) segs.push(use.seg);
      at.set(q.i, use);
    }
    if (!best || cost < best.cost) best = { cost, at };
    if (best.cost < pts.length * 6) break;
  }
  return { w, h: B + qh(2, 3) + 20, L, R, T, B, fs, lh, qs, small, pts: pts.map(q => Object.assign(q, { put: best ? best.at.get(q.i) || null : null })), clean: !best || best.cost < 1000 };
}
function lscRiskSvg(cx, width) {
  const g = lscRiskLayout(cx, width), M = lscObj(cx.D.riskmap), mx = (g.L + g.R) / 2, my = (g.T + g.B) / 2, F = v => v.toFixed(1);
  const q = (i, x, a, y0) => lscArr(g.qs[i]).map((t, n) => `<text class="lsc-qt" x="${F(x)}" y="${F(y0 + n * 13)}" text-anchor="${a}">${lscX(t)}</text>`).join('');
  const top = i => g.T - 5 - (g.qs[i] ? g.qs[i].length - 1 : 0) * 13;
  const dots = g.pts.slice().sort((a, b) => (a.me ? 1 : 0) - (b.me ? 1 : 0)).map(p => {
    const u = p.put, why = `${p.c ? p.c.name : p.lab}: ${lscStr(p.p.why)}`, hue = p.c ? lscHue(cx, p.c.id) : `lsc-u${LSC_HUES}`;
    const body = `${u && u.seg ? `<line class="lsc-ld" x1="${F(u.seg.x0)}" y1="${F(u.seg.y0)}" x2="${F(u.seg.x1)}" y2="${F(u.seg.y1)}"/>` : ''}<circle class="lsc-hit" cx="${F(p.x)}" cy="${F(p.y)}" r="16"/>${p.rv || p.me ? `<circle class="lsc-ring" cx="${F(p.x)}" cy="${F(p.y)}" r="${p.r + 3}"/>` : ''}<circle class="lsc-dot" cx="${F(p.x)}" cy="${F(p.y)}" r="${p.r}"/>`
      + (u ? `<text class="lsc-pl1" x="${F(u.b.x0 + 2)}" y="${F(u.b.y1 - 3.5)}" style="font-size:${g.fs}px">${lscX(p.lab)}</text>` : '');
    const cls = `lsc-pt ${hue}${p.me ? ' me' : p.rv ? ' rv' : ''}`, tip = `data-tip="${lscX(why)}" aria-label="${lscX(why + (p.me ? ' This company.' : p.rv ? ' A rival.' : ''))}"`;
    if (p.c && p.c.sym) return `<a class="${cls}" href="${lscX(lscHref(p.c.sym))}" data-cvgo="${lscX(p.c.sym)}" ${tip}>${body}</a>`;
    if (p.c) return `<g class="${cls}" role="button" tabindex="0" data-lsc-priv="${lscX(p.c.id)}" aria-expanded="false" ${tip}>${body}</g>`;
    return `<g class="${cls}" role="img" ${tip}>${body}</g>`;
  }).join('');
  return `<svg class="lsc-svg lsc-risk" viewBox="0 0 ${g.w} ${g.h}" width="${g.w}" height="${g.h}" role="group" aria-label="${lscX(`Risk map. Across: ${lscStr(M.x)}. Up: ${lscStr(M.y)}. A judgement, not a measurement`)}">`
    + `<rect class="lsc-qa" x="${g.L}" y="${g.T}" width="${F(g.R - g.L)}" height="${g.B - g.T}"/><rect class="lsc-qb" x="${F(mx)}" y="${g.T}" width="${F(g.R - mx)}" height="${F(my - g.T)}"/><rect class="lsc-qb" x="${g.L}" y="${F(my)}" width="${F(mx - g.L)}" height="${F(g.B - my)}"/>`
    + q(0, g.L + 1, 'start', top(0)) + q(1, g.R - 1, 'end', top(1)) + q(2, g.L + 1, 'start', g.B + 13) + q(3, g.R - 1, 'end', g.B + 13) + dots
    + `<text class="lsc-axt" x="${F(g.w / 2)}" y="${g.h - 4}" text-anchor="middle">${lscX(lscStr(M.x))} →</text></svg>`;
}
function lscLayerKey(cx, ids) {                    // which colour is which layer, for pictures without layer rows
  const on = new Set(ids.map(id => (cx.by.get(id) || {}).layer));
  const L = [...cx.lay.values()].filter(x => on.has(x.L.id));
  return L.length > 1 ? `<p class="lsc-key">${L.map(x => `<span><i class="lsc-ksw lsc-u${x.i}"></i> ${lscX(lscLabel(x.L.label))}</span>`).join('')}</p>` : '';
}
function lscRiskBlock(cx, wide) {
  const M = lscObj(cx.D.riskmap), pts = lscArr(M.pts).filter(p => lscFin(p.x) && lscFin(p.y));
  if (!pts.length) return '';
  const mine = cx.me != null && pts.find(p => p.id === cx.me), nm = p => (p.id != null && cx.by.has(p.id) ? cx.by.get(p.id).name : lscStr(p.label) || lscStr(p.id));
  const list = `<ul class="lsc-ul lsc-whys">${pts.map(p => `<li class="${p === mine ? 'me' : ''}">${p.id != null && cx.by.has(p.id) ? lscCo(cx, p.id) : `<b>${lscX(nm(p))}</b>`} ${p === mine ? lscHere + ' ' : ''}${lscX(p.why)}</li>`).join('')}</ul>`, note = lscStr(M.note) ? `<p class="lsc-note">${lscX(M.note)}</p>` : '';
  const pic = `<p class="lsc-axt2">↑ ${lscX(M.y)}</p><div class="lsc-chart" data-lsc-chart="risk">${lscRiskSvg(cx, LSC.w.risk)}</div>`, key = lscLayerKey(cx, pts.map(p => p.id));
  if (wide) return `<div class="lsc-rk2"><div>${pic}${key}</div><div><h5 class="lsc-h5">Why each sits there</h5>${list}</div></div>${note ? lscTap(cx, 'risk-why', 'Our judgement, not a measurement: how to read it', note, { block: 1, cls: 'lsc-tb' }) : ''}`;
  return pic + (cx.me != null ? `<p class="lsc-mine">${mine ? `${lscHere} <b>${lscX(cx.meC.name)}</b>: ${lscX(mine.why)}` : `${lscX(cx.meC.name)} is not placed on this map.`}</p>` : '')
    + key + lscTap(cx, 'risk-why', 'Our judgement, not a measurement: why each sits there', list + note, { block: 1, cls: 'lsc-tb' });
}

/* ═══════════════ a private company's panel (inline, never a modal) ═══════════════ */
function lscPrivHtml(cx, id) {
  const c = cx.by.get(id);
  if (!c) return '';
  const x = lscLayOf(cx, c), mine = cx.G.filter(g => g.from === id || g.to === id).sort(lscByAmt);
  const link = g => { const into = g.to === id; return `<li><span class="lsc-kd">${LSC_KIND[g.kind].w}</span> <b>${lscX(lscAmt(g))}</b>${lscTag(g.tag)} ${into ? 'from' : 'to'} ${lscParty(cx, g, into ? 'from' : 'to')}<span class="lsc-w">${g.items.map(l => [l.label, l.term].map(lscStr).filter(Boolean).map(lscX).join(' · ') + (lscSafeUrl(l.src) ? ` · ${lscSrc(l.src)}` : '')).join('<br>')}</span></li>`; };
  const v = lscObj(c.value), hasV = lscFin(v.v), w = lscWatch(c), srcs = new Map(), seen = {};
  Object.values(lscObj(c.facts)).concat(lscArr(c.risks), lscArr(c.watch), [v], ...mine.map(g => g.items)).forEach(f => {
    const u = lscSafeUrl(lscObj(f).src), h = lscHost(u);
    if (u && !srcs.has(u)) { seen[h] = (seen[h] || 0) + 1; srcs.set(u, seen[h] > 1 ? `${h} (${seen[h]})` : h); }
  });
  return `<div class="lsc-pn lsc-u${x.i}" data-lsc-pn="${lscX(id)}" role="region" aria-label="${lscX(`${c.name}, private company`)}" tabindex="-1">`
    + `<div class="lsc-pnh"><b>${lscX(c.name)}</b>${lscLayChip(cx, c)}<span class="lsc-role">${lscX(c.role)}</span><button type="button" class="lsc-x" data-lsc-close aria-label="${lscX(`Close ${c.name}`)}">Close ✕</button></div>`
    + `<div class="lsc-pnv"><span class="lsc-tk">Last closed round</span><b class="lsc-pnb">${hasV ? lscX(lscB(v.v)) : 'not disclosed'}</b>${hasV ? lscTag(v.tag) : ''}<span class="lsc-w">${hasV ? lscFactWords(v) : ''}</span></div>`
    + lscFactCards(cx, c, x.cols.filter(col => col.from === 'fact' && lscObj(c.facts)[col.k]), Object.keys(lscObj(c.facts)).filter(k => hasV && lscObj(c.facts[k]).v === v.v && c.facts[k].src === v.src))
    + `<div class="lsc-pn2"><div><h5 class="lsc-h5">Contracts, stakes and guarantees</h5>${mine.length ? `<ul class="lsc-pnl">${mine.map(link).join('')}</ul>` : '<p class="lsc-none">None disclosed</p>'}</div>`
    + `<div><h5 class="lsc-h5">Key risks</h5>${lscRisks(c) || '<p class="lsc-none">None listed</p>'}${w ? `<h5 class="lsc-h5">Dates</h5>${w}` : ''}${lscStr(c.kill) ? `<p class="lsc-note">What would break it: ${lscX(c.kill)}</p>` : ''}</div></div>`
    + `${srcs.size ? `<p class="lsc-srcs">Sources: ${[...srcs].map(([u, h]) => lscSrc(u, h)).join(' ')}</p>` : ''}</div>`;
}

/* ═══════════════ the Landscape tab ═══════════════ */
const lscAsOf = D => [D.as_of ? `research ${lscDate(D.as_of)}` : '', D.prices_as_of ? `prices ${lscDate(D.prices_as_of)}` : ''].filter(Boolean).join(' · ');
const lscTxtBtn = () => `<button type="button" class="lsc-txt${LSC.txt ? ' on' : ''}" data-lsc-txt aria-pressed="${LSC.txt}" data-tip="Open every tap-text here at once, or close them all">Text ${LSC.txt ? 'On' : 'Off'}</button>`;
function lscFiles(D) {                             // same-site downloads only; a missing file has no entry, so no button
  const rep = lscObj(D.report), items = lscArr(rep.items).filter(x => /^downloads\/[\w.-]+$/.test(String(x.href || '')));
  return { rep, pdf: items.find(x => x.kind === 'pdf') || null, rest: items.filter(x => x.kind !== 'pdf'), page: /^\/research\/[\w-]+\/$/.test(String(rep.page || '')) ? rep.page : '' };
}
function lscFileBtn(x, open) {
  const bits = [open ? '' : x.fmt, lscFin(x.pages) ? `${x.pages} pages` : '', x.size].map(lscStr).filter(Boolean).join(', ');
  return open ? `<a class="lsc-btn lsc-btn1" href="${lscX(x.href)}" target="_blank" rel="noopener">Open the ${lscX(x.fmt || 'file')}${bits ? ` <small>${lscX(bits)}</small>` : ''}</a>`
    : `<a class="lsc-btn" href="${lscX(x.href)}" download="${lscX(String(x.href).slice(10))}">⬇ ${lscX(x.label || 'File')}${bits ? ` <small>${lscX(bits)}</small>` : ''}</a>`;
}
const lscOpenSym = cx => (cx.at === 'bd' && LSC.bS ? LSC.bS.symbol : LSC.S ? LSC.S.symbol : cx.meC && cx.meC.sym ? cx.meC.sym : '');
function lscBoardLink(cx, pg, label, cls) {
  const sym = lscOpenSym(cx);
  return `<a class="${cls || 'lsc-btn'}" href="${lscX(`#company=${encodeURIComponent(sym)}&sec=market&board=sectors&lsid=${encodeURIComponent(cx.sid)}&lspg=${pg}`)}" data-cvboard="sectors" data-lsc-sid="${lscX(cx.sid)}" data-lsc-pg="${pg}">${label}</a>`;
}
function lscGoLink(c) {                            // a company with its own deep tab (go): a link to it, named as the tab is
  const id = lscStr(c && c.go), tabs = typeof CV_SECS !== 'undefined' && Array.isArray(CV_SECS) ? CV_SECS : [], hit = tabs.find(t => t[0] === id);
  return hit ? `<a class="lsc-btn" href="${lscX(`#company=${encodeURIComponent(c.sym)}&sec=${id}`)}" data-cvsec="${lscX(id)}">${lscX(hit[1])} tab →</a>` : '';
}
function lscDocs(cx) {
  const F = lscFiles(cx.D);
  return `<div class="lsc-btns" role="group" aria-label="The sector board and the report">${lscBoardLink(cx, 'map', 'The whole sector on one board →', 'lsc-btn lsc-btn1')}${lscGoLink(cx.meC)}`
    + `${F.pdf ? lscFileBtn(F.pdf) : ''}${F.rest.map(x => lscFileBtn(x)).join('')}${F.page ? `<a class="lsc-btn" href="${lscX(F.page)}">Read the full report →</a>` : ''}</div>`;
}
function lscTabHtml(cx) {
  const c = cx.meC, x = lscLayOf(cx, c), n = x.cos.length, nm = lscX(c.name);
  const others = [...cx.rv.keys()].filter(id => cx.by.get(id).layer !== c.layer), near = cx.rv.size - others.length;
  const mx = lscMatrix(cx, c.layer, lscMineIds(cx), { pin: cx.me });
  const far = others.length ? `<h5 class="lsc-h5">Rivals in other layers</h5><ul class="lsc-rvs">${others.map(id => lscRvTile(cx, id)).join('')}</ul>` : '';
  const risks = lscRisks(c), watch = lscWatch(c), kill = lscStr(c.kill), rm = lscRiskBlock(cx);
  const left = (risks || '<p class="lsc-none">No risks listed for this company.</p>') + (kill ? lscTap(cx, 'kill', 'What would break it', `<span class="lsc-kill">${lscX(kill)}</span>`, { block: 1, cls: 'lsc-tb' }) : '');
  return `<div class="lsc-root lsc-tab${LSC.txt ? ' lsc-text-on' : ''}" data-lsc-root="tab" data-lsc-sid0="${lscX(cx.sid)}">`
    + `<div class="lsc-top"><h3>Landscape <span class="muted">${lscX(cx.D.title || cx.D.label)}</span></h3>${lscSectorChips(cx)}<span class="lsc-asof">${lscX(lscAsOf(cx.D))}</span>${lscTxtBtn()}</div>`
    + `<div class="lsc-vd ${lscHue(cx, c.id)}"><div class="lsc-vl"><b class="lsc-vn">${nm}</b>${lscLayChip(cx, c)}<span class="lsc-role">${lscX(c.role)}</span></div>${lscTiles(cx)}</div>`
    + lscSec('Its competitors', [`${nm} first`, near ? 'then its rivals, closest first' : '', n > 1 + near ? 'then the rest of its layer' : ''].filter(Boolean).join(', '), mx + far)
    + (() => {
      const flow = lscSec('Who pays it · who it pays', 'line width is dollars', lscFlows(cx, c.id)), risk = lscSec('Key risks', '', left);
      const right = lscSec('Where it sits on the risk map', 'our judgement', rm) + lscSec('Dates to watch', '', watch);
      return `<div class="lsc-two lsc-two-l"><div>${flow}${risk}</div>${right ? `<div>${right}</div>` : ''}</div>`;
    })()
    + lscSec('The whole landscape', `${cx.by.size} companies in ${cx.lay.size} layers`, lscWhole(cx) + lscDocs(cx), 'lsc-sec-map') + '</div>';
}

/* ═══════════════ the board: shared pictures ═══════════════ */
const LSC_BW = 76;                                 // the longest bar stops here (%), so every number fits past its bar's end
/* labelled bars, the number past the end: rows [{k, sub, v, t, hue, me, tag, why, key}] · o {max, ref: {v, lab}, cls, two:
   two columns, filled downwards; a grid, because a label inside CSS columns can jump across the break} */
function lscBarRows(cx, rows, o) {
  const p = o || {}, top = p.max || Math.max(1e-9, ...rows.map(r => Math.abs(r.v || 0)), p.ref && lscFin(p.ref.v) ? p.ref.v : 0), P = v => lscClamp(Math.abs(v) / top * LSC_BW, 0, LSC_BW);
  const ref = p.ref && lscFin(p.ref.v) ? P(p.ref.v) : null, line = ref == null ? '' : `<i class="lsc-rf" style="left:${ref.toFixed(2)}%"></i>`;
  return `<div class="lsc-brs${p.cls ? ' ' + p.cls : ''}${p.two ? ' lsc-cols' : ''}"${p.two ? ` style="--n:${Math.ceil(rows.length / 2)}"` : ''}>${ref == null || !p.ref.lab ? '' : `<div class="lsc-br lsc-brx"><span></span><span class="lsc-bt"><em class="lsc-rfl${ref > LSC_BW / 2 ? ' l' : ''}" style="${ref > LSC_BW / 2 ? `right:${(100 - ref).toFixed(2)}%` : `left:${ref.toFixed(2)}%`}">${lscX(p.ref.lab)}</em></span></div>`}`
    + rows.map(r => `<div class="lsc-br ${r.hue || ''}${r.me ? ' me' : ''}"><span class="lsc-bk">${r.k}${r.me ? lscHere : ''}${r.sub ? `<small>${r.sub}</small>` : ''}</span><span class="lsc-bt">${line}${r.v == null ? '' : `<i class="lsc-bf" style="width:${Math.max(0.4, P(r.v)).toFixed(2)}%"></i>`}`
      + `<b class="lsc-bl" style="left:${r.v == null ? 0 : P(r.v).toFixed(2)}%">${r.why ? lscFor(cx, r.key, r.t + lscTag(r.tag), { tip: 'Tap for the basis and source' }) : r.t + lscTag(r.tag)}</b></span>${r.why ? lscBody(cx, r.key, r.why, 'lsc-bw') : ''}</div>`).join('') + '</div>';
}
/* one bar split into parts; a part too narrow for its label names itself in the key only */
function lscSplit(parts, label) {
  const tot = parts.reduce((s, x) => s + (x.v || 0), 0);
  if (!(tot > 0)) return '';
  return `<div class="lsc-sp" role="img" aria-label="${lscX(`${label}: ${parts.map(x => `${x.n} ${x.t}`).join(', ')}`)}">${parts.map(x => {
    const w = x.v / tot * 100;
    return `<span class="lsc-sg ${x.hue}" style="width:${w.toFixed(2)}%" data-tip="${lscX(`${x.n}: ${x.t}`)}">${w >= 5 ? `<b data-lsc-fit="${lscX(`${x.n} ${x.p || x.t}`)}" data-lsc-fit2="${lscX(x.p || x.t)}">${lscX(w >= 15 ? `${x.n} ${x.p || x.t}` : w >= 9 ? x.p || x.t : '')}</b>` : ''}</span>`;
  }).join('')}</div><p class="lsc-key">${parts.map(x => `<span><i class="lsc-ksw ${x.hue}"></i> ${x.html || lscX(x.n)} <b>${lscX(x.t)}</b></span>`).join('')}</p>`;
}
const lscTileRow = (cx, list, pre) => (list.length ? `<div class="lsc-tiles">${list.map((t, i) => `<div class="lsc-tile"><span class="lsc-tv${lscStr(t.v).length > 11 ? ' md' : ''}">${t.src || LSC_TAGW[t.tag] ? lscFor(cx, `${pre}:${i}`, lscX(t.v) + lscTag(t.tag), { tip: 'Tap for where it comes from' }) : lscX(t.v)}</span><span class="lsc-ts">${lscX(t.l)}</span>${lscBody(cx, `${pre}:${i}`, [LSC_TAGS[t.tag] ? lscX(LSC_TAGS[t.tag]) : '', lscSrc(t.src)].filter(Boolean).join(' · '))}</div>`).join('')}</div>` : '');
const lscNoteTap = (cx, key, label, text) => (lscStr(text) ? lscTap(cx, key, label, `<p class="lsc-note">${lscX(text)}</p>`, { block: 1, cls: 'lsc-tb' }) : '');
function lscLadderAxis(lo, hi, n) {                // round ticks for a linear axis
  const raw = (hi - lo) / n, e = Math.pow(10, Math.floor(Math.log10(raw || 1))), m = raw / e, st = (m <= 1 ? 1 : m <= 2 ? 2 : m <= 5 ? 5 : 10) * e, out = [];
  for (let v = Math.ceil(lo / st) * st; v <= hi + st * 1e-6; v += st) out.push(+v.toFixed(8));
  return out;
}

/* ═══════════════ board pages ═══════════════ */
function lscPgMap(cx) {
  const V = lscObj(cx.D.verdict), rk = lscRiskBlock(cx, true), M = lscObj(cx.D.riskmap);
  const vd = lscStr(V.head) ? `<div class="lsc-vd lsc-vdb"><div class="lsc-vl"><b class="lsc-vhead">${lscX(V.head)}</b>${lscStr(V.text) ? lscTap(cx, 'vd', 'Why, in two sentences', lscX(V.text), { cls: 'lsc-vw' }) : ''}</div>${lscTileRow(cx, lscArr(V.tiles).slice(0, 6), 'vt')}</div>` : '';
  return vd + lscSec('The whole landscape', `${cx.by.size} companies in ${cx.lay.size} layers; click a name to open it`, lscWhole(cx), 'lsc-sec-map')
    + (rk ? lscSec('Risk map', lscX(`${lscStr(M.x)} against ${lscStr(M.y).toLowerCase()}`), rk, 'lsc-sec-risk') : '');
}
function lscChain(cx) {                            // each step of the chain on one axis, coloured by the layer that earns it
  const C = lscArr(cx.R.chain).filter(r => lscFin(r.lo) || lscFin(r.hi)), units = [...new Set(C.map(r => lscStr(r.unit)))], W = lscObj(cx.D.reads), fl = lscObj(W.floor);
  return units.map(u => {
    const U = lscUnit(u), rows = C.filter(r => lscStr(r.unit) === u).map(r => ({ r, lo: lscFin(r.lo) ? r.lo : r.hi, hi: lscFin(r.hi) ? r.hi : r.lo }));
    const ref = lscFin(fl.v) && lscStr(W.unit) === u ? fl.v : null, top = Math.max(...rows.map(x => x.hi), ref || 0), ticks = lscLadderAxis(0, top, 4), P = v => lscClamp(v / top * 77, 0, 77);
    const grid = ticks.map(t => `<i class="lsc-gl" style="left:${P(t).toFixed(2)}%"></i>`).join(''), line = ref == null ? '' : `<i class="lsc-rf" style="left:${P(ref).toFixed(2)}%"></i>`;
    return `<div class="lsc-ch">${ref == null ? '' : `<div class="lsc-cr lsc-brx"><span></span><span class="lsc-bt"><em class="lsc-rfl" style="left:${P(ref).toFixed(2)}%">${lscX(`${lscStr(fl.lab) || 'reference'} ${U.f(ref)}`)}</em></span></div>`}`
      + rows.map((x, i) => {
        const L = x.r.layer != null ? cx.lay.get(x.r.layer) : null, mine = L && cx.meC && cx.meC.layer === L.L.id, w = Math.max(0.9, P(x.hi) - P(x.lo));
        return `<div class="lsc-cr lsc-u${L ? L.i : LSC_HUES}${mine ? ' me' : ''}"><span class="lsc-bk">${lscTap(cx, `ch:${units.indexOf(u)}:${i}`, lscX(x.r.k), lscX(x.r.note))}${mine ? '<em class="lsc-here">its layer</em>' : ''}</span>`
          + `<span class="lsc-bt">${grid}${line}<i class="lsc-bf lsc-rg" style="left:${P(x.lo).toFixed(2)}%;width:${w.toFixed(2)}%"></i><b class="lsc-bl" style="left:${(P(x.lo) + w).toFixed(2)}%">${lscX(lscRange(x.lo, x.hi, U.f))}${lscTag(x.r.tag)}</b></span></div>`;
      }).join('')
      + `<div class="lsc-cr lsc-axr"><span class="lsc-bk">${lscX(U.all)}</span><span class="lsc-bt">${ticks.map(t => `<span style="left:${P(t).toFixed(2)}%">${lscX(U.f(t))}</span>`).join('')}</span></div></div>`;
  }).join('');
}
function lscGrid(cx, g, n) {                       // a heat table: below zero and above zero take different tints, and each number keeps its sign
  const rows = lscArr(g.rows), cols = lscArr(g.cols), cells = Array.isArray(g.cells) ? g.cells : [], all = cells.reduce((s, r) => s.concat(Array.isArray(r) ? r : []), []).filter(lscFin);
  if (!rows.length || !cols.length || !all.length) return '';
  const top = Math.max(...all.map(Math.abs)) || 1, neg = all.some(v => v < 0);
  return `<div class="lsc-scroll" tabindex="0" role="region" aria-label="${lscX(g.title)}"><table class="lsc-ht"><thead><tr><th scope="col"></th>${cols.map(c => `<th scope="col">${lscX(c)}</th>`).join('')}</tr></thead><tbody>${rows.map((r, i) => `<tr><th scope="row">${lscX(r)}</th>${cols.map((c, j) => {
    const v = Array.isArray(cells[i]) ? cells[i][j] : null;
    if (!lscFin(v)) return `<td class="lsc-nil">${lscX(lscStr(v) || '—')}</td>`;
    return `<td class="${neg ? (v < 0 ? 'neg' : 'pos') : 'acc'}" style="--k:${(6 + 26 * Math.abs(v) / top).toFixed(0)}%">${lscX(lscFmt(v, { f: g.f, from: 'fact' }))}</td>`;
  }).join('')}</tr>`).join('')}</tbody></table></div>${neg ? '<p class="lsc-key"><span><i class="lsc-ksw lsc-kneg"></i> below zero (−)</span><span><i class="lsc-ksw lsc-kpos"></i> above zero</span><span>deeper tint, bigger number</span></p>' : ''}${lscNoteTap(cx, `grid:${n}`, 'How to read it', g.note)}`;
}
function lscRising(cx) {                           // said only when the data shows it: every step starts at or above the one before, in one unit
  const C = lscArr(cx.R.chain).filter(r => lscFin(r.lo) || lscFin(r.hi)), at = r => (lscFin(r.lo) ? r.lo : r.hi);
  return C.length > 1 && C.every((r, i) => !i || (lscStr(r.unit) === lscStr(C[0].unit) && at(r) >= at(C[i - 1])));
}
function lscPgMoney(cx) {
  const chain = lscChain(cx), grids = lscArr(cx.R.grids).map((g, i) => { const t = lscGrid(cx, g, i); return t ? lscSec(lscX(g.title), '', t) : ''; }).join('');
  const deep = lscArr(cx.R.chain).some(r => lscStr(r.join)) || [...cx.by.values()].some(c => c.go === 'compute');
  const bd = deep && typeof window !== 'undefined' ? lscArr(window.CV_BOARDS).find(b => b.id === 'compute') : null;
  const go = bd ? `<div class="lsc-btns"><a class="lsc-btn lsc-btn1" href="${lscX(`#company=${encodeURIComponent(lscOpenSym(cx))}&sec=market&board=compute`)}" data-cvboard="compute">${lscX(bd.label || 'compute')} →</a><span class="lsc-w">the same steps, with the working behind them</span></div>` : '';
  return `<div class="lsc-two lsc-two-w">${chain ? lscSec('What each step earns', `${lscRising(cx) ? 'each earns more than the one before; ' : ''}tap a step for what it covers`, chain) : ''}${grids ? `<div>${grids}</div>` : ''}</div>${go}`;
}
/* contract money only (rent, lease, supply): payers across, biggest first; receivers down, in layer order */
function lscPay(cx) {
  const G = cx.G.filter(g => LSC_KIND[g.kind].m), payers = new Map(), recv = new Map(), cell = new Map(), out = '\u0001';
  let all = 0;
  G.forEach(g => {
    const f = g.from || out, t = g.to || out, k = `${f}\u0002${t}`, v = g.bn || 0;
    all += v;
    const p = payers.get(f) || { id: f, sum: 0, n: 0, nd: 0 }, r = recv.get(t) || { id: t, sum: 0 };
    p.sum += v; p.n += 1; if (g.bn == null) p.nd += 1; r.sum += v;
    payers.set(f, p); recv.set(t, r);
    cell.set(k, (cell.get(k) || []).concat(g));
  });
  const P = [...payers.values()].sort((a, b) => (a.id === out) - (b.id === out) || b.sum - a.sum);
  const order = id => (id === out ? 99 : lscLayOf(cx, cx.by.get(id)).i);
  return { G, all, out, P, rows: [...recv.values()].sort((a, b) => order(a.id) - order(b.id) || b.sum - a.sum), cell };
}
function lscPayHead(cx, Y) {                       // who signs most of it, as one line and one bar
  const named = Y.P.filter(p => p.id !== Y.out && p.sum > 0), name = id => cx.by.get(id).name;
  if (!(Y.all > 0) || !named.length) return '';
  let n = 0, s = 0;
  while (n < Math.min(3, named.length) && s < Y.all / 2) { s += named[n].sum; n += 1; }
  const top = named.slice(0, n).map(p => name(p.id)), big = named.filter(p => p.sum / Y.all >= 0.03).slice(0, 6), rest = Y.P.filter(p => !big.includes(p) && p.sum > 0), rs = rest.reduce((t, p) => t + p.sum, 0);
  const pc = v => lscPct(v / Y.all * 100, 0);
  const parts = big.map(p => ({ n: name(p.id), v: p.sum, p: pc(p.sum), t: `${lscB(p.sum)} (${pc(p.sum)})`, hue: lscHue(cx, p.id), html: lscCo(cx, p.id) }));
  if (rs > 0) parts.push({ n: 'Everyone else', v: rs, p: pc(rs), t: `${lscB(rs)} (${pc(rs)})`, hue: `lsc-u${LSC_HUES}` });
  return `<p class="lsc-say"><b>${lscX(lscAnd(top))}</b> signed <b>${pc(s)}</b> of the contract value named here.</p>${lscSplit(parts, 'Contract value named here, by who signed it')}`;
}
function lscPayTable(cx, Y) {
  const vals = Y.G.map(g => g.bn).filter(v => lscFin(v) && v > 0), S = lscScale(vals), topSum = Math.max(1e-9, ...Y.P.map(p => p.sum));
  const nm = (id, short) => (id === Y.out ? 'Not named, or outside this map' : short && cx.by.get(id).sym ? lscSym(cx.by.get(id).sym) : cx.by.get(id).name);
  const entry = (g, f) => {                        // a tint its text stays readable on in every skin, and a bar for the size (in pixels: columns differ in width)
    const at = g.bn != null && S ? S.p(g.bn) : 0, w = g.bn != null ? (5 + at * 0.28).toFixed(0) : 0, who = f === Y.out ? `<small>${lscX(g.fromName || 'Not named')}</small>` : '';
    return lscFor(cx, `pm:${g.i}`, `${g.bn == null ? 'n/d' : lscX(lscAmt(g))}${lscTag(g.tag)}${who}${g.bn == null ? '' : `<i class="lsc-pb" style="width:${Math.max(2, at * 0.56).toFixed(1)}px"></i>`}`, { cls: `lsc-pc${g.bn == null ? ' nd' : ''}`, style: `--k:${w}%`, aria: `${lscPartyName(cx, g, 'from')} to ${lscPartyName(cx, g, 'to')}: ${LSC_KIND[g.kind].w}, ${g.bn == null ? 'amount not disclosed' : lscAmt(g)}. Show the source`, tip: `${lscPartyName(cx, g, 'from')} → ${lscPartyName(cx, g, 'to')}: ${LSC_KIND[g.kind].w}, ${g.bn == null ? 'amount not disclosed' : lscAmt(g)}` });
  };
  const head = Y.P.map(p => `<th scope="col" class="${p.id === cx.me ? 'me' : ''}${p.id === Y.out ? ' out' : ''}">${p.id === Y.out ? lscX(nm(p.id)) : lscCo(cx, p.id)}${p.id === cx.me ? lscHere : ''}<span class="lsc-pt1">${p.sum > 0 ? lscX(lscB(p.sum)) : 'n/d'}</span><span class="lsc-tr ${p.id === Y.out ? `lsc-u${LSC_HUES}` : lscHue(cx, p.id)}">${p.sum > 0 ? `<i class="lsc-bar" style="width:${(p.sum / topSum * 100).toFixed(1)}%"></i>` : ''}</span></th>`).join('');
  let last = null;
  const body = Y.rows.map(r => {
    const x = r.id === Y.out ? null : lscLayOf(cx, cx.by.get(r.id)), lid = x ? x.L.id : Y.out, hd = lid !== last ? `<tr class="lsc-pg lsc-u${x ? x.i : LSC_HUES}"><th scope="rowgroup" colspan="${Y.P.length + 1}"><span>${lscX(x ? lscLabel(x.L.label) : 'Outside this map')}</span></th></tr>` : '';
    last = lid;
    return `${hd}<tr class="${r.id === cx.me ? 'me' : ''}"><th scope="row">${r.id === Y.out ? 'Other' : lscCo(cx, r.id)}${r.id === cx.me ? lscHere : ''}</th>${Y.P.map(p => { const gs = (Y.cell.get(`${p.id}\u0002${r.id}`) || []).slice().sort(lscByAmt); return `<td${p.id === Y.out ? ' class="out"' : ''}>${gs.map(g => entry(g, p.id)).join('')}</td>`; }).join('')}</tr>`;
  }).join('');
  return `<div class="lsc-scroll" tabindex="0" role="region" aria-label="Who pays whom: payers across, receivers down"><table class="lsc-pm"><thead><tr><th scope="col" class="lsc-pcor"><span>Paid by →</span><span>Paid to ↓</span></th>${head}</tr></thead><tbody>${body}</tbody></table></div>`
    + `<p class="lsc-key"><span class="lsc-swipe">Swipe the table sideways.</span>${S ? `<span><i class="lsc-ksw lsc-kacc"></i> darker, with a longer bar, is more money: a log scale from ${lscX(lscB(S.lo))} to ${lscX(lscB(S.hi))}</span>` : ''}${Y.G.some(g => g.bn == null) ? '<span><b>n/d</b> amount not disclosed</span>' : ''}<span>${lscKindWords(cx, ['rent', 'lease', 'supply'])} only; tap an amount for its source</span><span>Some projects appear at two layers, so this is not a market total</span></p>`
    + lscDets(Y.G.slice().sort(lscByAmt).map(g => lscDet(cx, `pm:${g.i}`, lscLinkWords(cx, g))), true);
}
function lscSupport(cx, kind, title) {             // guarantees and stakes, each on its own scale, never beside the rent
  const L = cx.G.filter(g => g.kind === kind).sort(lscByAmt);
  if (!L.length) return '';
  return `<h5 class="lsc-h5">${title}</h5>${lscBarRows(cx, L.map(g => ({ k: `${lscParty(cx, g, 'from')} → ${lscParty(cx, g, 'to')}`, v: g.bn, t: g.bn == null ? 'not disclosed' : lscX(lscAmt(g)), tag: g.tag, hue: g.from ? lscHue(cx, g.from) : `lsc-u${LSC_HUES}`, me: cx.me != null && (g.from === cx.me || g.to === cx.me), why: lscLinkWords(cx, g), key: `sp:${g.i}` })), { cls: `lsc-alt` })}`;
}
function lscPgPays(cx) {
  const Y = lscPay(cx), sup = lscSupport(cx, 'backstop', 'Guarantees and promises to buy') + lscSupport(cx, 'investment', 'Stakes and other money put in');
  const conc = lscArr(cx.D.conc).filter(r => lscFin(r.share)).sort((a, b) => b.share - a.share);
  const bars = conc.length ? lscBarRows(cx, conc.map((r, i) => ({ k: lscCo(cx, r.id), sub: lscX(r.basis), v: r.share, t: lscX(lscPct(r.share)), tag: r.tag, hue: lscHue(cx, r.id), me: r.id === cx.me, why: lscFactWords({ note: r.note, tag: r.tag, src: r.src }), key: `cc:${i}` })), { max: 100, cls: 'lsc-conc' }) : '';
  return (Y.G.length ? lscSec('Who signs the contracts', '', lscPayHead(cx, Y) + lscPayTable(cx, Y)) : '')
    + `<div class="lsc-two">${sup ? lscSec('Guarantees and stakes', 'kept apart from contract money: a guarantee costs nothing unless called on', sup) : ''}${bars ? lscSec('How much rests on the biggest buyer', 'each company measures it differently, so read the line under its name', bars) : ''}</div>`;
}
function lscPgMarket(cx) {
  const M = lscObj(cx.R.market), est = lscArr(M.estimates).filter(e => lscFin(e.v)), ref = lscObj(M.ref), cap = lscObj(M.capex), sh = lscObj(M.shares), gaps = lscArr(M.gaps), seg = lscArr(M.segments);
  const e = est.length ? lscSec('How big it could get', 'each forecast counts something different', lscBarRows(cx, est.map((r, i) => ({ k: `<b>${lscX(r.firm)}</b>`, sub: lscX([r.yr, r.scope].map(lscStr).filter(Boolean).join(' · ')), v: r.v, t: lscX(lscB(r.v)), tag: r.tag, why: `${LSC_TAGW[r.tag] || ''} ${lscSrc(r.src)}`, key: `es:${i}` })), { ref: lscFin(ref.v) ? ref : null, cls: 'lsc-acc' })) : '';
  const capR = lscArr(cap.rows).filter(r => lscFin(r.v)).sort((a, b) => b.v - a.v);
  const c = capR.length ? lscSec(lscX(cap.title || 'Spending plans'), '', lscBarRows(cx, capR.map(r => ({ k: r.id != null && cx.by.has(r.id) ? lscCo(cx, r.id, lscX(r.k)) : lscX(r.k), v: r.v, t: lscX(lscB(r.v)), tag: r.tag, why: lscFactWords({ note: r.note, tag: r.tag, src: r.src }), key: `cx:${r.k}`, hue: r.id != null ? lscHue(cx, r.id) : `lsc-u${LSC_HUES}`, me: r.id != null && r.id === cx.me })), { cls: 'lsc-tight', max: capR[0].v * 1.2 }) + lscLayerKey(cx, capR.map(r => r.id))) : '';
  const shR = lscArr(sh.rows).filter(r => lscFin(r.v) && r.v > 0), last = shR.length - 1;
  const shSrc = [...new Set(shR.map(r => lscStr(r.src)))], shWhy = shR.length ? lscFactWords({ tag: lscWeak(shR.map(r => r.tag)), src: shSrc.length === 1 ? shSrc[0] : '' }) : '';
  const s = shR.length ? lscSec(lscX(sh.title || 'Who sells it'), '', lscSplit(shR.map((r, i) => ({ n: r.k, v: r.v, t: lscPct(r.v), hue: i === last && last > 0 ? `lsc-u${LSC_HUES}` : `lsc-s${Math.min(i, 3)}` })), sh.title || 'Shares') + (shWhy ? `<p class="lsc-hint">${shWhy}</p>` : '')) : '';
  const g = gaps.length ? lscSec('Where the forecasts disagree', '', gaps.map(r => `<div class="lsc-gp"><b>${lscX(r.k)}</b><span class="lsc-gpe">${lscX(r.lo)}</span><i class="lsc-gpl" aria-hidden="true"></i><span class="lsc-gpe hi">${lscX(r.hi)}</span></div>`).join('')) : '';
  const q = seg.length ? lscSec('Who uses it', '', `<dl class="lsc-dl">${seg.map(r => `<div><dt>${lscX(r.k)}</dt><dd>${lscX(r.t)}</dd></div>`).join('')}</dl>`) : '';
  return lscTileRow(cx, lscArr(M.tiles), 'mk') + `<div class="lsc-two">${[e + s + g + q, c].filter(Boolean).map(h => `<div>${h}</div>`).join('')}</div>` + lscNoteTap(cx, 'mk-note', 'How to read these numbers', M.note);
}
function lscLayerIds(cx, lid) {                    // a layer in its own order: the sort its file asks for, else the research order
  const x = cx.lay.get(lid);
  if (!x) return [];
  const ids = x.cos.map(c => c.id), s = lscObj(x.L.sort), col = x.cols.find(c => c.k === s.k);
  return col ? lscSorted(ids, cx, col, s.dir === 'asc' ? 1 : -1) : ids;
}
const lscCmpLays = cx => [...cx.lay.values()].filter(x => x.cols.length && x.cos.length);
function lscCmpLay(cx) {
  const L = lscCmpLays(cx), want = LSC.lay[cx.sid];
  return (L.find(x => x.L.id === want) || L.find(x => cx.meC && x.L.id === cx.meC.layer) || L[0] || { L: { id: null } }).L.id;
}
function lscPgCompare(cx) {
  const lid = lscCmpLay(cx), x = cx.lay.get(lid);
  if (!x) return '';
  const chips = `<div class="lsc-chips" role="group" aria-label="Layer">${lscCmpLays(cx).map(y => `<button type="button" class="cv-chip lsc-chip lsc-chl lsc-u${y.i}${y.L.id === lid ? ' on' : ''}" data-lsc-lay="${lscX(y.L.id)}" aria-pressed="${y.L.id === lid}">${lscX(lscLabel(y.L.label))}<span class="n">${y.cos.length}</span></button>`).join('')}</div>`;
  const say = [['How it makes money', x.L.role], ['What it is paid', x.L.pay], ['Key risk', x.L.risk]].filter(v => lscStr(v[1])).map(([k, v]) => `<div class="lsc-fact3"><span>${k}</span><b>${lscX(v)}</b></div>`).join('');
  return chips + lscSec(lscX(x.L.label), '', `<div class="lsc-facts3 lsc-u${x.i}">${say}</div>${lscMatrix(cx, lid, lscLayerIds(cx, lid), {})}`);
}
/* needs now, needs at the peak and delivers on one log axis, so the same gap in percent is the same length anywhere */
function lscNeeds(cx) {
  const W = lscObj(cx.D.reads), U = lscUnit(W.unit), L = [...cx.by.values()].filter(c => LSC_READ[lscObj(c.read).word] && lscFin(c.read.needs) && lscFin(c.read.has)).sort((a, b) => (a.read.gap || 0) - (b.read.gap || 0));
  if (!L.length) return '';
  const fl = lscObj(W.floor), vals = L.reduce((s, c) => s.concat(['needs', 'has', 'peak', 'plan'].map(k => c.read[k])), []).concat(lscFin(fl.v) ? [fl.v] : []).filter(v => lscFin(v) && v > 0), S = lscScale(vals), anyPeak = L.some(c => lscFin(c.read.peak)), anyPlan = L.some(c => lscFin(c.read.plan));
  const ticks = [1, 2, 5].reduce((s, m) => s.concat([0.01, 0.1, 1, 10, 100, 1000, 10000].map(e => m * e)), []).filter(v => v >= S.lo - 1e-9 && v <= S.hi + 1e-9).sort((a, b) => a - b);
  const grid = ticks.map(t => `<i class="lsc-gl" style="left:${S.p(t).toFixed(2)}%"></i>`).join('') + (lscFin(fl.v) ? `<i class="lsc-rf" style="left:${S.p(fl.v).toFixed(2)}%"></i>` : '');
  const dot = (v, cls, lab) => (lscFin(v) && v > 0 ? `<i class="lsc-mk ${cls}" style="left:${S.p(v).toFixed(2)}%" data-tip="${lscX(`${lab}: ${U.f(v)}`)}"></i>` : '');
  const has = lscStr(W.has) || 'Delivers', needs = lscStr(W.needs) || 'Needs now';
  const cellN = (lab, v, tag, key) => `<span class="lsc-vn1"><span class="lsc-vnk">${lab}</span><b>${!lscFin(v) ? '—' : key ? lscFor(cx, key, lscX(U.f(v)), { tip: 'Tap for how it is worked out' }) : lscX(U.f(v))}</b>${lscFin(v) ? lscTag(tag) : ''}</span>`;
  const row = c => {
    const r = c.read, a = Math.min(S.p(r.needs), S.p(r.has)), z = Math.max(S.p(r.needs), S.p(r.has)), me = c.id === cx.me;
    return `<div class="lsc-vr${me ? ' me' : ''}"><span class="lsc-vrk">${lscCo(cx, c.id)}${me ? lscHere : ''}${lscReadChip(r)}</span>`
      + `<span class="lsc-vrt" role="img" aria-label="${lscX(`${c.name}: ${has} ${U.f(r.has)}, ${needs} ${U.f(r.needs)}${lscFin(r.peak) ? `, at the peak ${U.f(r.peak)}` : ''}`)}">${grid}<i class="lsc-dbb ${r.word === 'Demanding' ? 'bear' : r.word === 'Undemanding' ? 'bull' : 'mid'}" style="left:${a.toFixed(2)}%;width:${Math.max(0.3, z - a).toFixed(2)}%"></i>${dot(r.peak, 'pk', 'Needed at the peak')}${dot(r.plan, 'pn', 'Needed if its plan is built')}${dot(r.has, 'hs', has)}${dot(r.needs, 'nd', needs)}</span>`
      + `<span class="lsc-vrn">${cellN(lscX(has), r.has, r.est ? 'E' : '', `nd:${c.id}`)}${cellN(lscX(needs), r.needs, '', `nd:${c.id}`)}${anyPeak ? cellN('At the peak', r.peak, 'E') : ''}${anyPlan ? cellN('If its plan is built', r.plan, '') : ''}</span>`
      + `${lscBody(cx, `nd:${c.id}`, `${lscReadWords(cx, c)}${lscFin(r.peak_close) ? `<span class="lsc-w">The peak: a close of ${lscX(lscNum(r.peak_close, 2))}${r.peak_d ? ` on ${lscX(lscDate(r.peak_d))}` : ''}</span>` : ''}`, 'lsc-bw')}</div>`;
  };
  return `<div class="lsc-vs">${lscFin(fl.v) ? `<div class="lsc-vr lsc-vrx"><span></span><span class="lsc-vrt"><em class="lsc-rfl" style="left:${S.p(fl.v).toFixed(2)}%">${lscX(`${lscStr(fl.lab) || 'reference'} ${U.f(fl.v)}`)}</em></span></div>` : ''}${L.map(row).join('')}`
    + `<div class="lsc-vr lsc-vrx lsc-vax"><span class="lsc-vrk">${lscX(U.all)}</span><span class="lsc-vrt">${ticks.map(t => `<span class="${S.p(t) > 96 ? 'e' : S.p(t) < 4 ? 's' : ''}" style="left:${S.p(t).toFixed(2)}%">${lscX(U.f(t))}</span>`).join('')}</span></div></div>`
    + `<p class="lsc-key"><span><i class="lsc-mk hs k"></i> ${lscX(has.toLowerCase())}</span><span><i class="lsc-mk nd k"></i> ${lscX(needs.toLowerCase())}</span>${anyPeak ? '<span><i class="lsc-mk pk k"></i> needed at the past year’s highest close</span>' : ''}${anyPlan ? '<span><i class="lsc-mk pn k"></i> needed if its plan is built</span>' : ''}<span>Log scale: the same gap in percent is the same length anywhere</span><span>${Object.keys(LSC_READ).map(k => `<b>${k}</b> ${{ Undemanding: 'at or below 0', Fair: 'to +35%', Demanding: 'above' }[k]}`).join(' · ')}</span></p>${lscNoteTap(cx, 'nd-note', 'What to know before comparing them', W.note)}`;
}
function lscPerEv(cx) {                            // signed revenue for each $1 of enterprise value, where a layer has that column
  const G = [...cx.lay.values()].map(x => ({ x, col: x.cols.find(c => c.from === 'calc' && c.f === 'x' && lscObj(c.calc).den === 'ev') })).filter(g => g.col);
  const rows = G.map(g => ({ g, list: g.x.cos.map(c => ({ c, v: lscCell(c, g.col).n })).filter(r => lscFin(r.v)).sort((a, b) => b.v - a.v) })).filter(r => r.list.length), top = Math.max(1, ...rows.map(r => r.list[0].v));
  return rows.map(({ g, list }, i) => `<h5 class="lsc-h5">${lscX(lscLabel(g.x.L.label))} <span class="muted">${lscX(g.col.lab)}</span></h5>${lscBarRows(cx, list.map(r => ({ k: lscCo(cx, r.c.id), v: r.v, t: lscX(lscFmt(r.v, g.col)), hue: lscHue(cx, r.c.id), me: r.c.id === cx.me })), { max: top, ref: { v: 1, lab: i ? '' : '1× = its whole enterprise value' }, cls: 'lsc-tight' })}${lscStr(g.col.tip) ? `<p class="lsc-w">${lscX(g.col.tip)}</p>` : ''}`).join('');
}
function lscOffBars(cx) {
  const L = [...cx.by.values()].filter(c => lscOff(c) != null).sort((a, b) => lscOff(a) - lscOff(b));
  return L.length ? lscBarRows(cx, L.map(c => ({ k: lscCo(cx, c.id), v: -Math.min(0, lscOff(c)), t: lscX(lscPctLive(lscOff(c))), hue: lscHue(cx, c.id), me: c.id === cx.me })), { max: 100, cls: 'lsc-tight', two: true }) + lscLayerKey(cx, L.map(c => c.id)) : '';
}
function lscDeals(cx) {
  const L = lscArr(cx.R.deals).slice().sort((a, b) => lscDay(b.d) - lscDay(a.d));
  return L.length ? `<ol class="lsc-dls">${L.map((r, i) => `<li><span class="lsc-wd1">${lscX(lscDate(r.d))}</span><span class="lsc-dlv"><b>${lscX(r.v)}</b>${lscTag(r.tag)}${lscStr(r.unit) ? `<small>${lscX(r.unit)}</small>` : ''}</span><span class="lsc-dlt">${lscX(r.t)}</span><span class="lsc-dls1">${lscX(r.status)} ${lscSrc(r.src)}</span></li>`).join('')}</ol>` : '';
}
function lscPgValue(cx) {
  const W = lscObj(cx.D.reads), n = lscNeeds(cx), p = lscPerEv(cx), o = lscOffBars(cx), d = lscDeals(cx);
  return (n ? lscSec(lscX(W.title || 'What each price needs'), lscX(W.unit), n) : '')
    + `<div class="lsc-two">${[p && lscSec('Signed revenue for each $1 of enterprise value', 'signed, not yet earned', p), o && lscSec('Below the 52-week high', 'biggest fall first', o)].filter(Boolean).join('')}</div>`
    + (d ? lscSec('Deals and private rounds', 'newest first', d) : '');
}

/* ═══════════════ why it moved: indexed lines with numbered events ═══════════════ */
function lscStoryData(cx) {
  const S = lscObj(cx.R.story), paths = lscObj(S.paths), bySym = new Map([...cx.by.values()].filter(c => c.sym).map(c => [c.sym, c]));
  const lines = lscArr(S.lines).map(s => ({ s: String(s), pts: lscArr(paths[s]).filter(p => Array.isArray(p) && isFinite(lscDay(p[0])) && lscFin(p[1])).map(p => [lscDay(p[0]), p[1], p[0]]) })).filter(l => l.pts.length > 1);
  let k = 0;
  lines.forEach(l => { l.c = bySym.get(l.s) || null; l.ref = !l.c; l.me = !!l.c && l.c.id === cx.me; l.k = l.ref ? -1 : k++; l.end = l.pts[l.pts.length - 1]; });
  return { S, lines, days: [...new Set(lines.reduce((s, l) => s.concat(l.pts.map(p => p[0])), []))].sort((a, b) => a - b) };
}
function lscMoved(cx) {                            // the page is named for what happened, so the next sector's story needs no edit
  const L = lscStoryData(cx).lines.filter(l => l.c), dn = L.filter(l => l.end[1] < 100).length;
  return !L.length ? 'What moved it' : dn === L.length ? 'Why it fell' : dn === 0 ? 'Why it rose' : 'What moved it';
}
function lscSpread(items, gap, lo, hi) {           // keep end labels at least `gap` apart, inside lo..hi
  const a = items.slice().sort((p, q) => p.y - q.y);
  a.forEach((p, i) => { p.ly = i ? Math.max(p.y, a[i - 1].ly + gap) : Math.max(p.y, lo); });
  for (let i = a.length - 1, cap = hi; i >= 0; i--) { a[i].ly = Math.min(a[i].ly, cap); cap = a[i].ly - gap; }
  return items;
}
function lscStoryGeo(cx, width) {
  const X = lscStoryData(cx), w = Math.max(280, Math.round(width || 900)), small = w < 640, fs = small ? 10.5 : 11.5;
  if (!X.lines.length) return null;
  const t0 = X.days[0], t1 = X.days[X.days.length - 1];
  X.lines.forEach(l => { l.lab = `${l.c && !small ? l.c.name : lscSym(l.s)} ${lscNum(l.end[1], 0)}${l.me ? ' · here' : ''}`; });
  const R = Math.ceil(Math.max(...X.lines.map(l => lscTextW(l.lab, fs, true)))) + 22, L = 34, span = Math.max(1, t1 - t0), px = t => L + (t - t0) / span * (w - L - R);
  const ev = lscArr(X.S.events).map((e, i) => ({ e, i, t: lscDay(e.d) })).filter(v => isFinite(v.t) && v.t >= t0 - 3 && v.t <= t1 + 3);
  const lanes = [];                                // event markers closer than a marker's width drop to the next lane
  ev.forEach(v => { v.x = px(lscClamp(v.t, t0, t1)); let n = lanes.findIndex(x => v.x - x >= 21); if (n < 0) { n = lanes.length; lanes.push(0); } lanes[n] = v.x; v.lane = n; });
  const T = 10 + Math.max(1, lanes.length) * 21, H = small ? 230 : 270, B = T + H, hi = Math.max(...X.lines.map(l => Math.max(...l.pts.map(p => p[1])))), top = (() => { const t = lscLadderAxis(0, hi * 1.02, 8), st = t[1] - t[0] || 50; return Math.ceil(hi * 1.02 / st) * st; })();
  return Object.assign(X, { w, h: B + 22, L, R, T, B, t0, t1, top, px, py: v => B - v / top * (B - T), ev, small, fs, ticks: lscLadderAxis(0, top, 8) });
}
/* a numbered marker on a chart. Wide screens: a button that opens its row in the list below. Phones: a label only,
   because markers this close together cannot be 32px targets; the same numbered row below is */
const lscMarker = (small, cls, key, say, body) => `<g class="lsc-evm${cls}" ${small ? 'role="img"' : `role="button" tabindex="0" data-lsc-jump="${lscX(key)}"`} data-tip="${lscX(say[0])}" aria-label="${lscX(say[1])}">${body}</g>`;
function lscStorySvg(cx, width) {
  const g = lscStoryGeo(cx, width), F = v => v.toFixed(1);
  if (!g) return '';
  const months = [], d0 = new Date(g.t0 * 86400000), y0 = d0.getUTCFullYear();
  for (let m = d0.getUTCMonth() + 1; ; m++) { const t = Date.UTC(y0, m, 1) / 86400000; if (t > g.t1) break; months.push([t, LSC_MON[m % 12]]); }
  const each = Math.max(1, Math.ceil(34 / ((g.w - g.L - g.R) / Math.max(1, months.length)))), ends = lscSpread(g.lines.map(l => ({ l, y: g.py(l.end[1]) })), g.fs + 3, g.T + 6, g.B - 4), xe = g.w - g.R;
  const grid = g.ticks.map(t => `<line class="lsc-g${t === 100 ? ' base' : ''}" x1="${g.L}" x2="${xe}" y1="${F(g.py(t))}" y2="${F(g.py(t))}"/><text class="lsc-ax" x="${g.L - 5}" y="${F(g.py(t) + 3.5)}" text-anchor="end">${t}</text>`).join('')
    + months.filter((m, i) => i % each === 0).map(m => `<text class="lsc-ax" x="${F(g.px(m[0]))}" y="${g.B + 15}" text-anchor="middle">${m[1]}</text>`).join('');
  const ev = g.ev.map(v => `<line class="lsc-evl" x1="${F(v.x)}" x2="${F(v.x)}" y1="${8 + v.lane * 21 + 10}" y2="${g.B}"/>`).join('');
  const mk = g.ev.map(v => lscMarker(g.small, '', `${cx.at}:ev:${v.i}`, [`${lscDate(v.e.d)}: ${lscStr(v.e.t)}`, `Event ${v.i + 1}, ${lscDate(v.e.d)}: ${lscStr(v.e.t)}`],
    `${g.small ? '' : `<circle class="lsc-hit" cx="${F(v.x)}" cy="${8 + v.lane * 21}" r="13"/>`}<circle class="lsc-evc" cx="${F(v.x)}" cy="${8 + v.lane * 21}" r="8"/><text class="lsc-evn" x="${F(v.x)}" y="${8 + v.lane * 21 + 3.6}" text-anchor="middle">${v.i + 1}</text>`)).join('');
  const lines = g.lines.slice().sort((a, b) => a.me - b.me).map(l => `<polyline class="lsc-ln ${l.ref ? 'ref' : `lsc-u${l.k % LSC_HUES}`}${l.me ? ' me' : ''}" points="${l.pts.map(p => `${F(g.px(p[0]))},${F(g.py(p[1]))}`).join(' ')}"/>`).join('');
  const labs = ends.map(p => `<line class="lsc-ld" x1="${F(xe + 2)}" y1="${F(p.y)}" x2="${F(xe + 12)}" y2="${F(p.ly)}"/><circle class="lsc-dot ${p.l.ref ? 'ref' : `lsc-u${p.l.k % LSC_HUES}`}" cx="${F(xe)}" cy="${F(p.y)}" r="4"/><text class="lsc-pl1${p.l.me ? ' b' : ''}" x="${F(xe + 15)}" y="${F(p.ly + 3.8)}" style="font-size:${g.fs}px">${lscX(p.l.lab)}</text>`).join('');
  return `<svg class="lsc-svg lsc-story" viewBox="0 0 ${g.w} ${g.h}" width="${g.w}" height="${g.h}" role="group" aria-label="${lscX(`Share prices indexed to 100 on ${lscDate(g.S.start)}. Latest: ${g.lines.map(l => l.lab).join(', ')}`)}">${grid}${ev}${lines}<line class="lsc-xh" x1="0" x2="0" y1="${g.T}" y2="${g.B}" visibility="hidden"/>${labs}${mk}</svg>`;
}
function lscReadout(cx, day) {                     // every line's value on one day (its last close on or before it)
  const X = lscStoryData(cx), d = day == null ? X.days[X.days.length - 1] : day;
  const vals = X.lines.map(l => { let v = null; for (const p of l.pts) { if (p[0] > d) break; v = p; } return v ? `<span><i class="lsc-ksw ${l.ref ? 'lsc-kref' : `lsc-u${l.k % LSC_HUES}`}"></i> ${lscX(l.c ? l.c.name : lscSym(l.s))} <b>${lscNum(v[1], 1)}</b></span>` : ''; }).join('');
  return `<span class="lsc-rod">${lscX(lscDate(new Date(d * 86400000).toISOString().slice(0, 10)))}</span>${vals}`;
}
function lscPgWhy(cx) {
  const X = lscStoryData(cx), S = X.S, ev = lscArr(S.events), causes = lscArr(S.causes), held = lscObj(S.held);
  const chart = X.lines.length ? `<p class="lsc-key lsc-ro" aria-live="polite" data-lsc-ro>${lscReadout(cx, null)}</p><div class="lsc-chart lsc-focus" data-lsc-chart="story" tabindex="0" role="group" aria-label="Price chart. Left and right arrow keys read it one day at a time">${lscStorySvg(cx, LSC.w.story)}</div>` : '';
  const list = ev.length ? `<ol class="lsc-evs">${ev.map((e, i) => `<li><span class="lsc-evb" aria-hidden="true">${i + 1}</span><span class="lsc-wd1">${lscX(lscDate(e.d, true))}</span>${lscLine(cx, `ev:${i}`, e.t)}${lscSrc(e.src)}</li>`).join('')}</ol>` : '';
  const card = (c, i, cls, tag) => `<li class="lsc-cs${cls}"><span class="lsc-csh">${cls ? '✓' : i + 1} ${lscX(c.head)}</span>${lscStr(c.num) ? `<b class="lsc-csn">${lscX(c.num)}</b>` : ''}${lscStr(c.l) ? `<span class="lsc-csl">${lscX(c.l)}</span>` : ''}${lscTap(cx, tag, cls ? 'The evidence' : 'What happened', `${lscX(c.t)} ${lscSrc(c.src)}`, { block: 1, cls: 'lsc-tb' })}</li>`;
  return lscSec(lscX(S.title || 'What moved the shares'), S.start ? `share prices, ${lscX(lscDate(S.start))} = 100` : '', chart + list)
    + (causes.length || lscStr(held.head) ? lscSec('The causes, and what held up', '', `<ol class="lsc-css">${causes.map((c, i) => card(c, i, '', `cs:${i}`)).join('')}${lscStr(held.head) ? card(held, 0, ' held', 'held') : ''}</ol>`) : '');
}
function lscPgDebates(cx) {                        // one picture of every lean; a tap opens that debate's two sides
  const L = lscArr(cx.R.debates).filter(d => lscStr(d.k)).map((d, i) => ({ d, i, v: lscFin(d.lean) ? lscClamp(d.lean, 0, 1) : null })).sort((a, b) => (a.v == null ? 2 : a.v) - (b.v == null ? 2 : b.v) || a.i - b.i);
  if (!L.length) return '';
  const word = v => (v == null ? 'no lean given' : v < 0.5 ? 'leans bull' : v > 0.5 ? 'leans bear' : 'balanced');
  const rows = L.map(({ d, i, v }) => {
    const k = `${cx.at}:db:${i}`, on = LSC.open.has(k), a = v == null ? 50 : Math.min(50, v * 100), z = v == null ? 50 : Math.max(50, v * 100);
    const pane = (h, t, c) => (lscStr(t) ? `<div class="lsc-dbp ${c}"><b>${h}</b> ${lscX(t)}</div>` : '');
    return `<li class="lsc-t lsc-dbr${on ? ' open' : ''}" data-lk="${lscX(k)}"><button type="button" class="lsc-tl lsc-dbh" aria-expanded="${on || LSC.txt}"><span class="lsc-dbk">${lscX(d.k)}</span><span class="lsc-dbt"><i class="lsc-rf" style="left:50%"></i>${v == null ? '' : `<i class="lsc-dbl ${v > 0.5 ? 'bear' : 'bull'}" style="left:${a.toFixed(1)}%;width:${Math.max(0.5, z - a).toFixed(1)}%"></i><i class="lsc-dbm ${v > 0.5 ? 'bear' : v < 0.5 ? 'bull' : ''}" style="left:${(v * 100).toFixed(1)}%"></i>`}</span><span class="lsc-dbw">${word(v)}</span></button>`
      + `<div class="lsc-tx"><div class="lsc-dbs">${pane('Bull', d.bull, 'bull')}${pane('Bear', d.bear, 'bear')}</div>${lscStr(d.read) ? `<p class="lsc-dbread"><b>Our read</b> ${lscX(d.read)}</p>` : ''}${lscArr(d.src).some(lscSafeUrl) ? `<p class="lsc-srcs">Sources: ${lscArr(d.src).map(u => lscSrc(u)).join(' ')}</p>` : ''}</div></li>`;
  }).join('');
  return lscSec('Where the evidence leans', 'our judgement; tap a question for both sides and our read',
    `<div class="lsc-dbx" aria-hidden="true"><span></span><span class="lsc-dbax"><b>◀ Bull</b><b>Bear ▶</b></span><span></span></div><ol class="lsc-db">${rows}</ol><p class="lsc-key"><span><i class="lsc-ksw lsc-kref"></i> evenly balanced</span></p>`);
}
/* the date rail: one dot per date on a time axis (numbered as in the list below), stacked when they would touch */
function lscRailGeo(cx, width) {
  const w = Math.max(280, Math.round(width || 900)), L = lscArr(cx.R.dates).map((r, i) => ({ r, i, t: lscDay(r.d) })).filter(x => isFinite(x.t)).sort((a, b) => a.t - b.t || a.i - b.i);
  if (!L.length) return null;
  const now = lscDay(lscToday()), t0 = Math.min(now, L[0].t), t1 = Math.max(L[L.length - 1].t, t0 + 30), pad = 16, px = t => pad + (t - t0) / (t1 - t0) * (w - pad * 2), lanes = [];
  L.forEach((x, n) => { x.n = n + 1; x.x = px(x.t); let k = lanes.findIndex(v => x.x - v >= 23); if (k < 0) { k = lanes.length; lanes.push(0); } lanes[k] = x.x; x.lane = k; });
  const base = 12 + lanes.length * 23;
  return { w, h: base + 22, base, L, px, t0, t1, now, y: x => base - 14 - x.lane * 23 };
}
function lscRailSvg(cx, width) {
  const g = lscRailGeo(cx, width), F = v => v.toFixed(1);
  if (!g) return '';
  const d0 = new Date(g.t0 * 86400000), months = [];
  for (let m = d0.getUTCMonth() + 1; ; m++) { const t = Date.UTC(d0.getUTCFullYear(), m, 1) / 86400000; if (t > g.t1) break; months.push([t, LSC_MON[m % 12], m]); }
  const each = Math.max(1, Math.ceil(44 * months.length / g.w)), show = months.filter((m, i) => i % each === 0);
  return `<svg class="lsc-svg lsc-rail" viewBox="0 0 ${g.w} ${g.h}" width="${g.w}" height="${g.h}" role="group" aria-label="${lscX(`${g.L.length} dates, ${lscDate(g.L[0].r.d)} to ${lscDate(g.L[g.L.length - 1].r.d)}`)}"><line class="lsc-g base" x1="4" x2="${g.w - 4}" y1="${g.base}" y2="${g.base}"/>`
    + show.map(m => `<line class="lsc-g" x1="${F(g.px(m[0]))}" x2="${F(g.px(m[0]))}" y1="${g.base - 4}" y2="${g.base + 4}"/><text class="lsc-ax" x="${F(lscClamp(g.px(m[0]), 14, g.w - 14))}" y="${g.base + 17}" text-anchor="middle">${m[1]}</text>`).join('')
    + `<line class="lsc-now" x1="${F(g.px(g.now))}" x2="${F(g.px(g.now))}" y1="2" y2="${g.base + 4}"/>`
    + g.L.map(x => lscMarker(g.w < 640, x.r.ok ? '' : ' est', `${cx.at}:dt:${x.i}`, [`${lscSpan(x.r.d, x.r.to)}: ${lscStr(x.r.t)}`, `${x.n}. ${lscSpan(x.r.d, x.r.to)}: ${lscStr(x.r.t)}. ${x.r.ok ? 'Confirmed' : 'Projected'}`],
      `${g.w < 640 ? '' : `<circle class="lsc-hit" cx="${F(x.x)}" cy="${g.y(x)}" r="14"/>`}<circle class="lsc-evc" cx="${F(x.x)}" cy="${g.y(x)}" r="9.5"/><text class="lsc-evn" x="${F(x.x)}" y="${g.y(x) + 3.7}" text-anchor="middle">${x.n}</text>`)).join('') + '</svg>';
}
function lscPgDates(cx) {
  const g = lscRailGeo(cx, LSC.w.rail), kills = lscArr(cx.R.kills).filter(k => lscStr(k.t)), helps = lscArr(cx.R.helps).filter(k => lscStr(k.t));
  const list = g ? `<div class="lsc-chart" data-lsc-chart="rail">${lscRailSvg(cx, LSC.w.rail)}</div><p class="lsc-key"><span><i class="lsc-evb k">1</i> confirmed</span><span><i class="lsc-evb k est">2</i> projected or expected</span><span><i class="lsc-ksw lsc-know"></i> today</span></p><ol class="lsc-dts">${g.L.map(x => {
    const r = x.r, ids = lscArr(r.ids).filter(id => cx.by.has(id)), me = cx.me != null && ids.includes(cx.me);
    return `<li class="${me ? 'me' : ''}"><span class="lsc-evb${r.ok ? '' : ' est'}">${x.n}</span><span class="lsc-dtd"><b>${lscX(lscSpan(r.d, r.to))}</b><span class="lsc-cd">${lscX(lscCount(r.d, r.to))}</span></span><span class="lsc-dtt">${lscTap(cx, `dt:${x.i}`, lscX(r.t), `${lscX(r.why)} ${r.ok ? 'Confirmed.' : 'Not confirmed.'} ${lscSrc(r.src)}`)}${me ? lscHere : ''}${ids.length ? `<span class="lsc-dti">${ids.map(id => lscCo(cx, id, lscX(cx.by.get(id).sym ? lscSym(cx.by.get(id).sym) : cx.by.get(id).name))).join(' ')}</span>` : ''}</span></li>`;
  }).join('')}</ol>` : '';
  const k = kills.length ? `<ul class="lsc-kls">${kills.map(r => `<li><span class="lsc-rkn">${lscBig(r.num || '!')}</span><span>${lscX(r.t)}</span></li>`).join('')}</ul>` : '';
  const h = helps.length ? `<ul class="lsc-kls up">${helps.map(r => `<li><b class="lsc-bn" aria-hidden="true">✓</b><span>${lscX(r.t)}</span></li>`).join('')}</ul>` : '';
  return (list ? lscSec('What is due, and when', 'tap a date for why it matters', list) : '') + `<div class="lsc-two">${k ? lscSec('What would change the picture for the worse', '', k) : ''}${h ? lscSec('And for the better', '', h) : ''}</div>`;
}
function lscPgReport(cx) {
  const F = lscFiles(cx.D), M = lscArr(cx.R.method).map(lscStr).filter(Boolean), S = lscArr(cx.R.sources).filter(s => lscSafeUrl(s.u)), rep = F.rep;
  const btns = `${F.pdf ? lscFileBtn(F.pdf, true) + lscFileBtn(F.pdf) : ''}${F.rest.map(x => lscFileBtn(x)).join('')}${F.page ? `<a class="lsc-btn${F.pdf ? '' : ' lsc-btn1'}" href="${lscX(F.page)}">Read it as a web page →</a>` : ''}`;
  const sub = [lscDate(rep.date), F.pdf && lscFin(F.pdf.pages) ? `${F.pdf.pages} pages` : ''].filter(Boolean).join(' · ');
  return (btns ? lscSec(lscX(rep.title || cx.D.title || 'The report'), lscX(sub), `<div class="lsc-btns">${btns}</div>${F.pdf ? `<div class="lsc-pdfh" data-lsc-pdf="${lscX(F.pdf.href)}" data-lsc-pdft="${lscX(rep.title || 'Report')}"></div>` : '<p class="lsc-none">The PDF and workbook are added when they are published.</p>'}`) : '')
    + `<div class="lsc-two">${M.length ? lscSec('How it is worked out', `${M.length} rules`, `<ol class="lsc-mth">${M.map((t, i) => `<li>${lscLine(cx, `mt:${i}`, t)}</li>`).join('')}</ol>`) : ''}${S.length ? lscSec('Sources', String(S.length), lscTap(cx, 'src-all', `All ${S.length} sources`, `<ul class="lsc-ul lsc-srl">${S.map(s => `<li>${lscSrc(s.u, s.t || lscHost(s.u))}</li>`).join('')}</ul>`, { block: 1, cls: 'lsc-tb' })) : ''}</div>`;
}
const LSC_PG = { map: lscPgMap, money: lscPgMoney, pays: lscPgPays, market: lscPgMarket, compare: lscPgCompare, value: lscPgValue, why: lscPgWhy, debates: lscPgDebates, dates: lscPgDates, report: lscPgReport };
function lscHasPg(cx, id) {                        // a page shows only when its block is in the file
  const R = cx.R, D = cx.D, n = k => lscArr(R[k]).length > 0, F = lscFiles(D);
  switch (id) {
    case 'map': return cx.by.size > 0;
    case 'money': return lscArr(R.chain).some(r => lscFin(r.lo) || lscFin(r.hi)) || n('grids');
    case 'pays': return cx.G.length > 0 || lscArr(D.conc).length > 0;
    case 'market': return Object.keys(lscObj(R.market)).length > 0;
    case 'compare': return lscCmpLays(cx).length > 0;
    case 'value': return !!(lscNeeds(cx) || lscPerEv(cx) || lscOffBars(cx) || n('deals'));
    case 'why': return lscStoryData(cx).lines.length > 0 || lscArr(lscObj(R.story).causes).length > 0 || lscArr(lscObj(R.story).events).length > 0;
    case 'debates': return n('debates');
    case 'dates': return n('dates') || n('kills') || n('helps');
    case 'report': return F.pdf != null || F.rest.length > 0 || !!F.page || n('method') || n('sources');
    default: return false;
  }
}
const lscPages = cx => LSC_PAGES.filter(p => lscTry(() => lscHasPg(cx, p[0]), false)).map(p => (p[0] === 'why' ? [p[0], lscMoved(cx), p[2]] : p));
function lscBoardHtml(cx, pg) {
  const pages = lscPages(cx), id = pages.some(p => p[0] === pg) ? pg : (pages[0] || [''])[0], secs = lscArr(lscObj(LSC.idx).sectors);
  const sc = secs.length > 1 ? `<div class="lsc-chips lsc-sch" role="group" aria-label="Sector">${secs.map(s => `<button type="button" class="cv-chip lsc-chip${s.id === cx.sid ? ' on' : ''}" data-lsc-bsid="${lscX(s.id)}" aria-pressed="${s.id === cx.sid}">${lscX(s.label || s.id)}</button>`).join('')}</div>` : '';
  const nav = `<nav class="lsc-chips lsc-nav" role="tablist" aria-label="Pages">${pages.map(p => `<button type="button" role="tab" class="cv-chip lsc-chip${p[0] === id ? ' on' : ''}" data-lsc-bpg="${p[0]}" aria-selected="${p[0] === id}" tabindex="${p[0] === id ? 0 : -1}" data-tip="${lscX(p[2])}">${lscX(p[1])}</button>`).join('')}</nav>`;
  const body = id ? lscTry(() => LSC_PG[id](cx), '') : '';
  return `<div class="lsc-root lsc-bd1${LSC.txt ? ' lsc-text-on' : ''}" data-lsc-root="bd" data-lsc-pg0="${lscX(id)}">`
    + `${sc}<div class="lsc-top"><h3>${lscX(cx.D.title || cx.D.label)}</h3><span class="lsc-asof">${lscX(lscAsOf(cx.D))}</span>${lscTxtBtn()}</div>${nav}${LSC.R[cx.sid] === null ? '<p class="lsc-note">Part of the report could not be loaded, so some pages are missing. Open another board and come back to try again.</p>' : ''}<div class="lsc-page" role="tabpanel" aria-label="${lscX((pages.find(p => p[0] === id) || ['', ''])[1])}">${body || '<p class="lsc-none">This page could not be drawn.</p>'}</div></div>`;
}

/* ═══════════════ charts at the width they have, the embedded PDF ═══════════════ */
const LSC_CHARTS = { risk: lscRiskSvg, story: lscStorySvg, rail: lscRailSvg };
function lscMeasure(root, force) {
  if (!root || !root.querySelectorAll) return;
  const at = (root.dataset && root.dataset.lscRoot) || (root.querySelector('[data-lsc-root]') ? root.querySelector('[data-lsc-root]').dataset.lscRoot : ''), cx = at ? lscTry(() => lscCxAt(at), null) : null;
  if (!cx) return;
  lscTry(() => { if (typeof getComputedStyle === 'function') LSC.font = getComputedStyle(root).fontFamily || LSC.font; });
  root.querySelectorAll('[data-lsc-chart]').forEach(h => {
    const id = h.dataset.lscChart, w = Math.floor(h.clientWidth || 0), tag = `${w}|${LSC.font}`;
    if (!LSC_CHARTS[id] || w < 200 || (!force && h.dataset.lscW === tag)) return;
    LSC.w[id] = w;
    const svg = lscTry(() => LSC_CHARTS[id](cx, w), '');
    if (svg) h.innerHTML = svg;
    if (id === 'story') LSC.xi = null;
    h.dataset.lscW = tag;
  });
  root.querySelectorAll('[data-lsc-fit]').forEach(b => {
    const room = (b.parentElement ? b.parentElement.clientWidth : 0) - 10;
    if (room <= 0) return;
    b.textContent = [b.dataset.lscFit, b.dataset.lscFit2].find(t => lscTextW(t, 11.5, true) <= room) || '';
  });
  root.querySelectorAll('.lsc-scroll').forEach(s => { const p = s.parentElement; if (p) p.classList.toggle('lsc-over', s.scrollWidth > s.clientWidth + 2); });
  root.querySelectorAll('[data-lsc-pdf]').forEach(h => {                             // desktop only: a phone never downloads it, it gets the buttons
    const wide = typeof window !== 'undefined' && window.innerWidth >= 900 && !(typeof navigator !== 'undefined' && navigator.pdfViewerEnabled === false), href = h.dataset.lscPdf;
    if (!wide || h.firstElementChild || !/^downloads\/[\w.-]+$/.test(href)) return;
    h.innerHTML = `<object class="lsc-pdf" data="${lscX(href)}#view=FitH" type="application/pdf" aria-label="${lscX(h.dataset.lscPdft)}, as a PDF"><p class="lsc-none">This browser cannot show the PDF here. Use the buttons above.</p></object>`;
  });
}

/* ═══════════════ show or hide, load, paint ═══════════════ */
function lscLatch(boot) {                          // &dev=1, &lsid= and &lspg= survive company.js rewriting the hash: at load they
  try {                                            // are read from window.CV_BOOT_HASH too (index.html saves the hash first)
    const h = String(location.href || ''), hs = String(location.hash || ''), bh = boot && typeof window !== 'undefined' ? String(window.CV_BOOT_HASH || '') : '';
    if (/[#&?]dev=1\b/.test(h) || /[#&?]dev=1\b/.test(bh) || lscLsGet('cv.dev') === '1') LSC.dev = true;
    const src = /[#&](?:lspg|lsid)=/.test(bh) ? bh : hs, pg = /[#&]lspg=([a-z]+)/.exec(src), sid = /[#&]lsid=([A-Za-z0-9._-]+)/.exec(src);
    if ((pg || sid) && src !== LSC.mine) LSC.want = { sid: sid ? sid[1] : '', pg: pg && LSC_PIDS.has(pg[1]) ? pg[1] : '' };
  } catch (e) { /* no location (tests) */ }
}
const lscLive = () => LSC_LIVE || LSC.dev;
const lscEl = id => (typeof document !== 'undefined' && document.getElementById ? document.getElementById(id) : null);
const lscVisible = () => (typeof CV === 'object' && CV && typeof CV.sec === 'string' ? CV.sec === 'landscape' : false);
const lscSectors = () => lscArr(lscObj(LSC.idx).sectors).map(s => s.id);
function lscHits(sym) {                            // [[sector, company id], …] for a symbol, known sectors only
  const by = lscObj(lscObj(LSC.idx).by), s = String(sym || ''), known = lscSectors();
  return Object.prototype.hasOwnProperty.call(by, s) ? lscArr(by[s]).filter(h => Array.isArray(h) && h.length > 1 && known.includes(h[0])) : [];
}
function lscSidOf(sym) { const h = lscHits(sym), p = LSC.pick[sym]; return h.length ? (h.find(x => x[0] === p) || h[0])[0] : ''; }
const lscIdIn = (sym, sid) => { const h = lscHits(sym).find(x => x[0] === sid); return h ? h[1] : null; };
function lscCxAt(at) {
  if (at === 'bd') return LSC.bsid ? lscCx(LSC.bsid, LSC.bS ? lscIdIn(LSC.bS.symbol, LSC.bsid) : null, 'bd') : null;
  const sym = LSC.S ? String(LSC.S.symbol || '') : '', sid = sym ? lscSidOf(sym) : '', cx = sid ? lscCx(sid, lscIdIn(sym, sid), at) : null;
  return cx && cx.meC ? cx : null;
}
function lscBtn(on) {                              // the sub-tab button shows only for covered companies
  if (typeof document === 'undefined' || !document.querySelectorAll) return;
  document.querySelectorAll('.cv-subnav [data-cvsec="landscape"]').forEach(b => { b.hidden = !on; if (b.classList) b.classList.toggle('lsc-on', on); });
}
function lscHideCard() { const b = lscEl('cv-lsc'); if (b) { b.hidden = true; b.innerHTML = ''; b.dataset.lscStamp = ''; } }
function lscFallback() {                           // landed on &sec=landscape for a company no landscape covers: Overview, never a blank tab
  if (!lscVisible() || typeof cvSetSec !== 'function') return;
  setTimeout(() => { if (lscVisible() && !(LSC.S && lscLive() && lscHits(LSC.S.symbol).length)) lscTry(() => cvSetSec('overview')); }, 0);
}
function lscFetch(path, ok) {
  const base = typeof DATA_DIR === 'string' ? DATA_DIR : 'data/';
  return fetch(base + path, { cache: 'no-store' }).then(r => (r.ok ? r.json() : null)).catch(() => null).then(d => (d && typeof d === 'object' && d.schema === 'landscape-v1' && ok(d) ? d : null));
}
function lscLoadIndex() {
  if (!LSC.idxP) LSC.idxP = lscFetch('landscapes.json', d => Array.isArray(d.sectors)).then(d => { LSC.idx = d; if (!d) LSC.idxP = null; return d; });
  return LSC.idxP;
}
function lscLoadCore(sid) {
  if (!LSC.CP[sid]) LSC.CP[sid] = lscFetch(`landscape/${encodeURIComponent(sid)}.json`, d => Array.isArray(d.layers) && Array.isArray(d.companies)).then(d => { LSC.C[sid] = d; if (!d) delete LSC.CP[sid]; return d; });
  return LSC.CP[sid];
}
function lscLoadReport(sid) {                      // read by the board only
  if (!LSC.RP[sid]) LSC.RP[sid] = lscFetch(`landscape/${encodeURIComponent(sid)}.report.json`, () => true).then(d => { LSC.R[sid] = d; if (!d) delete LSC.RP[sid]; return d; });
  return LSC.RP[sid];
}
function lscAfterPaint(fn) {                       // the page paints first; the core file is read after it. A tab in the background may
  let done = false;                                // draw no frames at all, so after 0.8 s it is read anyway and is ready when the tab is opened
  const go = () => { if (!done) { done = true; fn(); } };
  if (typeof requestAnimationFrame === 'function') requestAnimationFrame(() => setTimeout(go, 0));
  setTimeout(go, 800);
}
function lscPaintOv() {
  const box = lscEl('cv-lsc'), cx = lscTry(() => lscCxAt('ov'), null);
  if (!box) return;
  if (!cx) { lscHideCard(); return; }
  const stamp = `${LSC.S.symbol}|${cx.sid}`;
  if (box.dataset.lscStamp === stamp && box.querySelector('.lsc-ov')) { box.hidden = false; return; }
  lscBind(box);
  const html = lscTry(() => lscOvHtml(cx), '');
  if (!html) { lscHideCard(); return; }
  box.innerHTML = html;
  box.hidden = false;
  box.dataset.lscStamp = stamp;
}
function lscPaintTab(focus) {
  const box = lscEl('cv-lscp');
  if (!box || !LSC.S || !lscVisible()) return;
  const cx = lscTry(() => lscCxAt('tab'), null), sym = String(LSC.S.symbol || ''), sid = lscSidOf(sym);
  lscBind(box);
  if (!cx) { box.innerHTML = `<h3>Landscape</h3>${LSC.C[sid] === null ? '<p class="cv-note">The landscape data could not be loaded. Try again in a moment.</p>' : '<div class="cv-skel">Loading the landscape…</div>'}`; box.dataset.lscStamp = ''; return; }
  const html = lscTry(() => lscTabHtml(cx), '');
  box.innerHTML = html || '<h3>Landscape</h3><p class="cv-note">This page could not be drawn. The console has the error.</p>';
  box.dataset.lscStamp = `${sym}|${cx.sid}`;
  lscMeasure(box);
  if (focus) { const f = box.querySelector(focus); if (f && f.focus) f.focus({ preventScroll: true }); }
}
function lscRender(S, again) {                     // company.js calls this on every company open
  if (!S) return;
  LSC.S = S;
  lscLatch();
  if (!lscLive()) { lscBtn(false); lscHideCard(); lscFallback(); return; }
  lscBoardReg();
  if (LSC.idx === undefined || (LSC.idx === null && !again)) {                        // the index first (a failed read is tried again on the next open)
    const tok = ++LSC.itok;
    lscLoadIndex().then(() => { if (tok === LSC.itok && LSC.S) lscRender(LSC.S, true); });
    return;
  }
  const sym = String(S.symbol || ''), sid = lscSidOf(sym);
  lscBtn(!!sid);
  if (!sid) { lscHideCard(); lscFallback(); return; }
  if (LSC.C[sid]) { lscPaintOv(); if (!lscTabDone()) lscPaintTab(); return; }
  if (LSC.C[sid] === null && again) { lscHideCard(); lscPaintTab(); return; }
  delete LSC.C[sid];
  const box = lscEl('cv-lsc'), tok = ++LSC.tok;
  if (box && !box.querySelector('.lsc-ov')) { box.hidden = false; box.innerHTML = '<h3>Where it fits</h3><div class="cv-skel">Loading the landscape…</div>'; }
  lscPaintTab();
  const go = () => { if (tok === LSC.tok) lscLoadCore(sid).then(() => { if (tok === LSC.tok && LSC.S && String(LSC.S.symbol) === sym) lscRender(LSC.S, true); }); };
  if (lscVisible()) go(); else lscAfterPaint(go);
}
function lscTabDone() { const b = lscEl('cv-lscp'); return !!(b && LSC.S && b.dataset.lscStamp === `${LSC.S.symbol}|${lscSidOf(LSC.S.symbol)}` && b.querySelector('.lsc-tab')); }
function lscRedraw() {                             // company.js calls this each time a pane shows
  if (!LSC.S || !lscVisible()) return;
  const box = lscEl('cv-lscp');
  if (!box || box.offsetParent === null) return;
  if (lscTabDone()) lscMeasure(box); else lscRender(LSC.S);                           // a load that failed is tried again
}

/* ═══════════════ the board ═══════════════ */
function lscBoardReg() {
  if (typeof window === 'undefined' || !lscLive()) return;
  window.CV_BOARDS = window.CV_BOARDS || [];
  if (!window.CV_BOARDS.some(b => b && b.id === 'sectors')) window.CV_BOARDS.push({ id: 'sectors', label: 'Sector landscapes', order: 55, render: lscBoardRender, redraw: lscBoardRedraw });
}
function lscSaved() { try { const a = JSON.parse(lscLsGet(LSC_LS_BD) || '[]'); return Array.isArray(a) ? a.map(String) : []; } catch (e) { return []; } }
function lscPickBoard() {                          // what to show: the link's sector and page; else this visit's (a newly opened company
                                                   // in another sector brings its own); else the open company's, the last one, the first
  const S = lscSectors(), W = lscObj(LSC.want), sv = lscSaved(), mine = LSC.bS ? lscHits(LSC.bS.symbol).map(h => h[0]) : [];
  const sym = LSC.bS ? String(LSC.bS.symbol) : '', moved = sym !== LSC.bsym && mine.length > 0 && !mine.includes(LSC.bsid);
  LSC.bsym = sym;
  LSC.bsid = [W.sid, moved ? '' : LSC.bsid, mine[0], sv[0], S[0]].find(s => s && S.includes(s)) || '';
  LSC.bpg = [W.pg, LSC.bpg, sv[1], 'map'].find(p => p && LSC_PIDS.has(p)) || 'map';
  LSC.want = null;
}
function lscBoardPaint(focus) {
  const el = LSC.bel, cx = lscTry(() => lscCxAt('bd'), null);
  if (!el) return;
  LSC.bfail = !cx || LSC.R[LSC.bsid] === null;      // showing the board again tries again
  LSC.xi = null;
  if (!cx) { el.innerHTML = '<p class="cv-note">The sector landscapes could not be loaded. Open another board and come back to try again.</p>'; return; }
  el.innerHTML = lscTry(() => lscBoardHtml(cx, LSC.bpg), '') || '<p class="cv-note">This board could not be drawn. The console has the error.</p>';
  const r = el.querySelector ? el.querySelector('[data-lsc-root]') : null;
  if (r && r.dataset.lscPg0) LSC.bpg = r.dataset.lscPg0;
  lscLsSet(LSC_LS_BD, JSON.stringify([LSC.bsid, LSC.bpg]));
  lscMeasure(r);
  lscSyncHash();
  if (typeof CV === 'object' && CV && CV.bootMarkets) lscSyncBoot(0);
  if (focus && r) { const f = r.querySelector(focus); if (f && f.focus) f.focus({ preventScroll: true }); }
}
function lscBoardLoad() {                          // index → core and report together → paint
  const el = LSC.bel, tok = ++LSC.btok;
  if (!el) return;
  lscLoadIndex().then(() => {
    if (tok !== LSC.btok || LSC.bel !== el) return null;
    lscPickBoard();
    if (!LSC.bsid) { lscBoardPaint(); return null; }
    const sid = LSC.bsid;
    if (LSC.C[sid] === null) delete LSC.C[sid];
    return Promise.all([LSC.C[sid] || lscLoadCore(sid), LSC.R[sid] || lscLoadReport(sid)]).then(() => { if (tok === LSC.btok && LSC.bel === el) lscTry(() => lscBoardPaint()); });
  });
}
function lscBoardRender(el, S) {                   // company.js hands an empty div and the open company (or null)
  if (!el) return;
  LSC.bel = el;
  LSC.bS = S || null;
  lscLatch();
  lscBind(el);
  el.innerHTML = '<div class="cv-skel">Loading the sector landscapes…</div>';
  lscTry(() => lscBoardLoad());
}
function lscBoardRedraw() {                        // each time the board shows: a link may have asked for another page
  const el = LSC.bel;
  if (!el || el.isConnected === false) return;
  lscLatch();
  if (LSC.want || LSC.bfail) { LSC.bfail = false; lscBoardLoad(); return; }
  const r = el.querySelector ? el.querySelector('[data-lsc-root]') : null;
  if (r) { lscMeasure(r); lscSyncHash(); }
}
function lscSyncHash() {                           // &lsid=<sector>&lspg=<page> on the board's own hash (company.js writes the rest)
  try {
    if (typeof location === 'undefined' || typeof history === 'undefined' || !history.replaceState || !LSC.bsid) return;
    if (typeof CV === 'object' && CV && (CV.sec !== 'market' || CV.board !== 'sectors')) return;
    const h = String(location.hash || '');
    if (!/^#company=/.test(h) || !/&board=sectors(?:&|$)/.test(h)) return;
    const nh = `${h.replace(/&(?:lsid|lspg)=[^&]*/g, '')}&lsid=${encodeURIComponent(LSC.bsid)}&lspg=${LSC.bpg}`;
    LSC.mine = nh;
    if (nh !== h) history.replaceState(history.state, '', nh);
  } catch (e) { /* file:// */ }
}
function lscSyncBoot(n) {                          // on a cold start company.js rewrites the address once more, when Markets has loaded
  if (n < 45 && typeof CV === 'object' && CV && CV.bootMarkets) { setTimeout(() => lscSyncBoot(n + 1), 400); return; }   // underneath: wait for that,
  lscSyncHash();                                   // then put the sector and page back, so the address can be copied
}
function lscBoardGo(pg, sid) {                     // a page or sector chip: repaint there, keep the chips in view
  if (sid && sid !== LSC.bsid) { LSC.want = { sid, pg: '' }; lscBoardLoad(); return; }
  if (!LSC_PIDS.has(pg)) return;
  LSC.bpg = pg;
  lscBoardPaint(`[data-lsc-bpg="${pg}"]`);
  const host = lscEl('company-view'), nav = LSC.bel && LSC.bel.querySelector ? LSC.bel.querySelector('.lsc-nav') : null;
  if (host && nav && host.contains(nav)) {
    const top = host.querySelector('.cv-top'), y = nav.getBoundingClientRect().top - host.getBoundingClientRect().top + host.scrollTop - (top ? top.offsetHeight : 0) - 8;
    if (host.scrollTop > y) host.scrollTop = Math.max(0, y);
  }
}

/* ═══════════════ events (one set per container) ═══════════════ */
function lscGo(sym, e) {                           // a company opens on its Landscape tab (company.js keeps the current tab, so it is set first)
  if (typeof cvGo !== 'function' || typeof CV !== 'object' || !CV) return;            // no app: the link's own address is followed
  e.preventDefault();
  e.stopPropagation();
  if (CV.S && CV.S.symbol === sym) { if (typeof cvSetSec === 'function') cvSetSec('landscape'); return; }
  CV.sec = 'landscape';
  cvGo(sym);
}
function lscSetOpen(root, el, on) {                // el: a .lsc-t or .lsc-1l; every trigger for it follows
  const k = el.dataset.lk, say = String(on || LSC.txt);
  el.classList.toggle('open', on);
  if (k) { if (on) LSC.open.add(k); else LSC.open.delete(k); }
  if (el.classList.contains('lsc-1l')) el.setAttribute('aria-expanded', say);
  el.querySelectorAll('.lsc-tl').forEach(b => { if (b.closest('.lsc-t') === el) b.setAttribute('aria-expanded', say); });
  if (k) root.querySelectorAll(`[data-lsc-for="${lscEsc(k)}"]`).forEach(b => { b.classList.toggle('on', on); b.setAttribute('aria-expanded', say); });
}
function lscOpenFor(root, trig) {                  // a trigger away from its line: open that line, close its neighbours
  const el = root.querySelector(`[data-lk="${lscEsc(trig.dataset.lscFor)}"]`);
  if (!el) return;
  const on = !el.classList.contains('open'), box = el.closest('[data-lsc-one]');
  if (on && box) box.querySelectorAll('.lsc-t.open').forEach(o => { if (o !== el) lscSetOpen(root, o, false); });
  lscSetOpen(root, el, on);
  if (on && el.scrollIntoView) el.scrollIntoView({ block: 'nearest' });
}
function lscJump(root, k) {                        // an event or date marker: open its line in the list below, and show it
  const el = root.querySelector(`[data-lk="${lscEsc(k)}"]`);
  if (!el) return;
  lscSetOpen(root, el, true);
  const row = el.closest('li') || el, f = el.classList.contains('lsc-1l') ? el : el.querySelector('.lsc-tl');
  row.classList.add('lsc-flash');
  setTimeout(() => row.classList.remove('lsc-flash'), 1600);
  if (row.scrollIntoView) row.scrollIntoView({ block: 'nearest' });
  if (f && f.focus) f.focus({ preventScroll: true });
}
const lscSlotOf = t => { const h = t.closest('[data-lsc-host]'); return h ? [...h.children].find(n => n.classList && n.classList.contains('lsc-slot')) || null : null; };
function lscPrivMark(slot, id) { const h = slot && slot.parentElement; if (h) h.querySelectorAll('[data-lsc-priv]').forEach(b => b.setAttribute('aria-expanded', String(b.dataset.lscPriv === id))); }
function lscPriv(cx, trig) {                       // a private company: its panel opens inside the same section, a second tap closes it
  const id = trig.dataset.lscPriv, slot = lscSlotOf(trig);
  if (!slot) return;
  const open = slot.querySelector('[data-lsc-pn]'), same = open && open.dataset.lscPn === id;
  slot.innerHTML = same ? '' : lscTry(() => lscPrivHtml(cx, id), '');
  lscPrivMark(slot, same ? '' : id);
  LSC.trig = same ? null : trig;
  const pn = slot.querySelector('[data-lsc-pn]');
  if (pn) { if (pn.focus) pn.focus({ preventScroll: true }); if (pn.scrollIntoView) pn.scrollIntoView({ block: 'nearest' }); }
}
function lscPrivClose(pn) {
  const slot = pn.closest('.lsc-slot'), id = pn.dataset.lscPn, back = LSC.trig && LSC.trig.isConnected ? LSC.trig : slot && slot.parentElement ? slot.parentElement.querySelector(`[data-lsc-priv="${lscEsc(id)}"]`) : null;
  if (slot) { slot.innerHTML = ''; lscPrivMark(slot, ''); }
  LSC.trig = null;
  if (back && back.focus) back.focus({ preventScroll: true });
}
function lscSwap(root, sel, html, focus) {         // repaint one block and keep the focus and the table's sideways scroll
  const el = root.querySelector(sel);
  if (!el || !html) return;
  const s0 = el.querySelector('.lsc-scroll'), x = s0 ? s0.scrollLeft : 0;
  el.outerHTML = html;
  const n = root.querySelector(sel), s1 = n && n.querySelector('.lsc-scroll');
  if (s1 && x) s1.scrollLeft = x;
  lscMeasure(root);
  if (focus && n) { const f = n.querySelector(focus); if (f && f.focus) f.focus({ preventScroll: true }); }
}
function lscSortBy(cx, root, v) {                  // first way → other way → back to the first order
  const i = v.lastIndexOf('|'), key = v.slice(0, i), k = v.slice(i + 1), lid = key.split('|').slice(2).join('|'), x = cx.lay.get(lid), col = x && x.cols.find(c => c.k === k), st = LSC.sort[key];
  if (!x) return;
  if (!col) delete LSC.sort[key];
  else {
    const first = lscObj(x.L.sort).k === k ? (x.L.sort.dir === 'asc' ? 1 : -1) : lscIsText(col) || (col.from === 'live' && col.k === 'off_high') ? 1 : -1;
    if (!st || st.k !== k) LSC.sort[key] = { k, d: first }; else if (st.d === first) st.d = -first; else delete LSC.sort[key];
  }
  const html = cx.at === 'tab' ? lscMatrix(cx, lid, lscMineIds(cx), { pin: cx.me }) : lscMatrix(cx, lid, lscLayerIds(cx, lid), {});
  lscSwap(root, `[data-lsc-mx="${lscEsc(key)}"]`, html, col ? `[data-lsc-sort="${lscEsc(v)}"]` : '.lsc-thb');
}
function lscTextAll() {
  LSC.txt = !LSC.txt;
  lscLsSet(LSC_LS_TXT, LSC.txt ? '1' : '0');
  if (typeof document === 'undefined' || !document.querySelectorAll) return;
  document.querySelectorAll('.lsc-root').forEach(r => {
    r.classList.toggle('lsc-text-on', LSC.txt);
    r.querySelectorAll('[data-lsc-txt]').forEach(b => { b.classList.toggle('on', LSC.txt); b.setAttribute('aria-pressed', String(LSC.txt)); b.textContent = `Text ${LSC.txt ? 'On' : 'Off'}`; });
    r.querySelectorAll('.lsc-tl, .lsc-1l, [data-lsc-for]').forEach(b => {
      const k = b.dataset.lscFor || (b.classList.contains('lsc-1l') ? b.dataset.lk : (b.closest('.lsc-t') || { dataset: {} }).dataset.lk);
      b.setAttribute('aria-expanded', String(LSC.txt || LSC.open.has(k)));
    });
  });
}
function lscClick(e) {
  const t = e.target && e.target.closest ? e.target : null, root = t && t.closest('[data-lsc-root]');
  if (!root) return;
  const a = t.closest('a[href]');
  if (a && (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey)) { e.stopPropagation(); return; }      // a new tab or window: the browser follows the real link
  const go = t.closest('[data-cvgo]');
  if (go) { lscGo(go.dataset.cvgo, e); return; }
  const bd = t.closest('[data-cvboard]');
  if (bd) { if (bd.dataset.lscPg) LSC.want = { sid: bd.dataset.lscSid || '', pg: bd.dataset.lscPg }; return; }   // company.js opens the board
  if (a || t.closest('[data-cvsec]')) return;                                                        // sources, downloads, other tabs: not ours
  const cx = lscTry(() => lscCxAt(root.dataset.lscRoot), null), hit = s => t.closest(s);
  let b;
  if ((b = hit('[data-lsc-close]'))) { const pn = b.closest('[data-lsc-pn]'); if (pn) lscPrivClose(pn); return; }
  if (hit('[data-lsc-txt]')) { lscTextAll(); return; }
  if (!cx) return;
  if ((b = hit('[data-lsc-priv]'))) { lscPriv(cx, b); return; }
  if ((b = hit('[data-lsc-mode-go]'))) { LSC.mode = b.dataset.lscModeGo; lscSwap(root, '[data-lsc-whole]', lscTry(() => lscWhole(cx), ''), `[data-lsc-mode-go="${LSC.mode}"]`); return; }
  if ((b = hit('[data-lsc-sort]'))) { lscTry(() => lscSortBy(cx, root, b.dataset.lscSort)); return; }
  if ((b = hit('[data-lsc-bpg]'))) { lscTry(() => lscBoardGo(b.dataset.lscBpg)); return; }
  if ((b = hit('[data-lsc-bsid]'))) { lscTry(() => lscBoardGo('', b.dataset.lscBsid)); return; }
  if ((b = hit('[data-lsc-lay]'))) { LSC.lay[cx.sid] = b.dataset.lscLay; lscTry(() => lscBoardPaint(`[data-lsc-lay="${lscEsc(b.dataset.lscLay)}"]`)); return; }
  if ((b = hit('[data-lsc-pick]'))) { LSC.pick[String(LSC.S && LSC.S.symbol)] = b.dataset.lscPick; lscTry(() => lscRender(LSC.S, true)); return; }
  if ((b = hit('[data-lsc-jump]'))) { lscJump(root, b.dataset.lscJump); return; }
  if ((b = hit('[data-lsc-for]'))) { lscOpenFor(root, b); return; }
  if ((b = hit('.lsc-1l'))) { lscSetOpen(root, b, !b.classList.contains('open')); return; }
  if ((b = hit('.lsc-tl'))) { const el = b.closest('.lsc-t'); if (el) lscSetOpen(root, el, !el.classList.contains('open')); return; }
  if ((b = hit('.lsc-mxr td'))) { const el = b.closest('.lsc-t'); if (el) lscSetOpen(root, el, !el.classList.contains('open')); }   // a number in the matrix: its company's figures
}
function lscKeydown(e) {
  const t = e.target;
  if (!t || !t.closest) return;
  const root = t.closest('[data-lsc-root]'), d = t.dataset || {};
  if (!root) return;
  if (e.key === 'Escape') { const pn = t.closest('[data-lsc-pn]'); if (pn) { e.preventDefault(); e.stopPropagation(); lscPrivClose(pn); } return; }   // closes the panel, not the company page
  if ((e.key === 'Enter' || e.key === ' ') && t.tagName !== 'BUTTON' && t.tagName !== 'A' && t.tagName !== 'a' && (d.lscPriv || d.lscJump)) { e.preventDefault(); lscClick(e); return; }
  if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
  const step = e.key === 'ArrowRight' ? 1 : -1;
  if (d.lscBpg && t.parentElement) {
    const bs = [...t.parentElement.querySelectorAll('[data-lsc-bpg]')], n = bs[(bs.indexOf(t) + step + bs.length) % bs.length];
    if (n && n !== t) { e.preventDefault(); lscTry(() => lscBoardGo(n.dataset.lscBpg)); }
  } else if (d.lscChart === 'story') { e.preventDefault(); lscTry(() => lscCross(root, t, step)); }
}
function lscCross(root, host, step, clientX) {     // the price chart's reading line: follow the pointer, or step a day with the arrow keys
  const cx = lscCxAt('bd'), svg = host.querySelector('svg'), out = root.querySelector('[data-lsc-ro]');
  if (!cx || !svg || !out) return;
  const g = lscStoryGeo(cx, LSC.w.story);
  if (!g) return;
  let i;
  if (clientX != null) {
    const r = svg.getBoundingClientRect(), t = g.t0 + ((clientX - r.left) * (g.w / (r.width || g.w)) - g.L) / (g.w - g.L - g.R) * (g.t1 - g.t0);
    i = g.days.reduce((b, d, n) => (Math.abs(d - t) < Math.abs(g.days[b] - t) ? n : b), 0);
  } else i = lscClamp((LSC.xi == null ? g.days.length - 1 : LSC.xi) + step, 0, g.days.length - 1);
  if (i === LSC.xi && clientX != null) return;
  LSC.xi = i;
  const x = g.px(g.days[i]).toFixed(1), l = svg.querySelector('.lsc-xh');
  if (l) { l.setAttribute('x1', x); l.setAttribute('x2', x); l.setAttribute('visibility', 'visible'); }
  out.innerHTML = lscReadout(cx, g.days[i]);
}
function lscMove(e) {
  const h = e.target && e.target.closest ? e.target.closest('[data-lsc-chart="story"]') : null, root = h && h.closest('[data-lsc-root]');
  if (root) lscTry(() => lscCross(root, h, 0, e.clientX));
}
function lscBind(el) {
  if (!el || !el.addEventListener || (el.dataset && el.dataset.lscBound)) return;
  if (el.dataset) el.dataset.lscBound = '1';
  el.addEventListener('click', lscClick);
  el.addEventListener('keydown', lscKeydown);
  el.addEventListener('pointermove', lscMove);
  el.addEventListener('pointerdown', lscMove);     // a tap reads the price chart too
}
function lscRemeasure(force) { ['cv-lscp'].map(lscEl).concat(LSC.bel || []).forEach(b => { if (b && b.offsetParent !== null) lscTry(() => lscMeasure(b.querySelector('[data-lsc-root]'), force)); }); }

/* boot: the URL's dev flag, sector and page; the remembered Text switch; charts re-drawn on a resize or a new skin's font */
lscLatch(true);
LSC.txt = lscLsGet(LSC_LS_TXT) === '1';
lscBoardReg();
if (typeof window !== 'undefined' && window.addEventListener) {
  window.addEventListener('resize', () => { clearTimeout(LSC._rz); LSC._rz = setTimeout(() => lscRemeasure(), 150); });
  window.addEventListener('dash-skin-change', () => { clearTimeout(LSC._rz); LSC._rz = setTimeout(() => lscRemeasure(true), 60); });
  window.addEventListener('hashchange', () => lscLatch());
}
