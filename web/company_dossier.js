/* company_dossier.js — Competitor Analysis ▸ 360° sub-tab and the All companies ▸ 360° coverage board (2026-11-30).
   The one-stop company file (DOSSIER_SPEC.md): 14 lenses in 5 groups — A How it makes money (L01 engine · L02 unit
   economics · L03 moat) · B Quality of the numbers (L04 growth quality · L05 cash) · C Obligations (L06 funding · L07
   commitments · L08 delivery) · D The market's bet (L09 priced in · L10 cases · L11 positioning) · E Risks, people,
   triggers (L12 risks · L13 people · L14 watch) — for every listing. Each lens draws its auto layer (data already on the
   platform) and, where research exists (360° lanes, the Case file, Earnings deep dive, Product Lab, Build-out, the
   compute / backlog / debt ledgers, guidance), its researched layer: pictures from the fields, every research sentence a
   tap away (one Text switch opens them all), sources folded per lens, the method in the ⓘ Guide drawer. Inverted
   framing: what the price needs, placed among reference paths or researched cases at end-2027 — no value for the stock.
   Data (pipeline/build_dossier.py; format state/LANE_dossier-pipeline.md):
     web/data/dossier/meta.json   lenses, archetypes, na_txt, notes, nb (bucket count), case_date — fetched once
     web/data/dossier/bNN.json    {co: {SYM: record}}, NN = hex2(fnv1a32(SYM) & (meta.nb − 1)) — nb is read, never assumed
     web/data/dossier/index.json  coverage matrix + research queue (~0.9 MB) — fetched only for the coverage board
   Hooks in company.js: CV_SECS 'dossier' (label 360°, after Overview) · pane #cv-dos · dosRender(S, peers) ·
   dosRedraw() when shown. Nothing is fetched until the 360° tab (or its board) shows. Pages: Summary · How it makes
   money · Quality · Obligations · The market's bet · Risks & triggers — kept in this browser (dos.pg.v1) and in the hash
   (&dpage=). Board: window.CV_BOARDS 'dossier' (360° coverage); its rows open that company on its 360° tab.
   No regex lookbehind anywhere (Safari before 16.4 cannot parse it). A research view, not personal advice. */
'use strict';

/* ═══════════════════ state and constants ═══════════════════ */
const DOS = { metaP: null, meta: undefined, bk: {}, bkP: {}, idxP: null, idx: undefined, S: null, pg: null, nextPg: null, tok: 0,
  lensTo: null, bootRead: false, ro: null, roW: 0, rzT: 0, brd: null, bel: null, bS: null, btok: 0, qT: 0, rows: null, rowsOf: null, rowsIx: false };
const DOS_PAGES = [['sum', 'Summary'], ['A', 'How it makes money'], ['B', 'Quality'], ['C', 'Obligations'], ['D', 'The market’s bet'], ['E', 'Risks & triggers']];
const DOS_GROUPS = [['A', 'How it makes money', ['L01', 'L02', 'L03']], ['B', 'Quality of the numbers', ['L04', 'L05']],
  ['C', 'Obligations', ['L06', 'L07', 'L08']], ['D', 'The market’s bet', ['L09', 'L10', 'L11']], ['E', 'Risks, people, triggers', ['L12', 'L13', 'L14']]];
const DOS_LIDS = ['L01', 'L02', 'L03', 'L04', 'L05', 'L06', 'L07', 'L08', 'L09', 'L10', 'L11', 'L12', 'L13', 'L14'];
const DOS_GLINE = {
  A: 'Who pays it, what one unit earns, and why rivals cannot simply take it.',
  B: 'Whether the growth is real and whether profit turns into cash after the real costs.',
  C: 'What it owes, what it has signed in both directions, and how the plan is funded and delivered.',
  D: 'What today’s price assumes, where that sits among the end-2027 cases, and who is already positioned.',
  E: 'What would break it and show first, how the people allocate capital, and the dated checks ahead.',
};
const DOS_LENS0 = {
  L01: ['Engine', 'Who pays it, for what, and how much repeats?'], L02: ['Unit economics', 'What does one unit earn, cost and pay back?'],
  L03: ['Moat', 'Why can’t rivals take this?'], L04: ['Growth quality', 'Is growth real, or carried by the balance sheet?'],
  L05: ['Cash', 'Does profit become cash, after the real costs?'], L06: ['Funding', 'Can it pay its debts and fund its plan?'],
  L07: ['Commitments', 'What has it promised and signed, and what has been promised to it?'], L08: ['Delivery', 'How does it get achieved, and how is it lost?'],
  L09: ['Priced in', 'What does today’s price assume?'], L10: ['Cases', 'Bear to bull at end-2027, and which one is priced in?'],
  L11: ['Positioning', 'Who is already in, and what is the market braced for?'], L12: ['Risks', 'What kills it, and what would show it first?'],
  L13: ['People', 'Do the people running it allocate capital well, and are they aligned?'], L14: ['Watch', 'What happens next, and which numbers change the view?'],
};
const DOS_SHORT = { L01: 'Engine', L02: 'Unit', L03: 'Moat', L04: 'Quality', L05: 'Cash', L06: 'Funding', L07: 'Commit', L08: 'Delivery', L09: 'Priced', L10: 'Cases', L11: 'Position', L12: 'Risks', L13: 'People', L14: 'Watch' };
const DOS_ST = { R: ['Researched', 'r'], r: ['Researched · stale', 'rs'], A: ['Auto', 'a'], P: ['Partial', 'p'], N: ['Missing', 'n'] };
const DOS_ST_ORD = { R: 5, r: 4, A: 3, P: 2, N: 1 };
const DOS_MOD = { lane: '360° research', case: 'Case file', labs: 'AI-lab economics', edd: 'Earnings deep dive', plab: 'Product Lab', build: 'Build-out', compute: 'AI compute ledger', backlog: 'Backlog ledger', debt: 'Debt ledger', guidance: 'Company guidance' };
const DOS_GAPT = { rec: 'Receivables', unb: 'Unbilled revenue', inv: 'Inventory', vfin: 'Customer financing', pay: 'Payables', cash: 'Cash vs profit', dref: 'Deferred revenue', gw: 'Goodwill', obs: 'Commitments', alw: 'Bad-debt reserve', mgn: 'Gross margin', capx: 'Capex funding' };
const DOS_GAPV = { real: ['Backed by cash', 'g'], watch: ['Watch', 'a'], stretched: ['Stretched', 'a'], artificial: ['Balance-sheet growth', 'r'] };
const DOS_TAGS = { R: 'reported', G: 'guided', E: 'our estimate (the arithmetic is in the note)', P: 'press report' };
const DOS_CAT = ['var(--accent)', 'var(--seg-val)', 'var(--seg-ret)', 'var(--seg-grw)', 'var(--seg-qua)', 'var(--seg-brd)', 'var(--seg-eco)', 'var(--seg-mkt)'];
const DOS_LS = 'dos.pg.v1', DOS_TXT_LS = 'dos.txt.v1', DOS_BRD_LS = 'dos.board.v1';
const DOS_BN = 50, DOS_QN = 15;
const DOS_MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
/* where each lens's detail lives — [data-cvsec, label, opt (only when that tab's button shows), Financials view, Peers face] */
const DOS_DEEP = {
  L01: [['product', 'Product'], ['financials', 'Financials']], L02: [['compute', 'AI compute', 'opt'], ['product', 'Product']],
  L03: [['peers', 'Peers'], ['product', 'Product ▸ Race']], L04: [['financials', 'Financials ▸ Quality tests', null, 'qual']],
  L05: [['financials', 'Financials ▸ Statements', null, 'stm']], L06: [['bonds', 'Financials ▸ Bonds & debt']],
  L07: [['backlog', 'Financials ▸ Backlog']], L08: [['product', 'Product ▸ Build-out']], L09: [['peers', 'Peers ▸ Capital', null, null, 'cap']],
  L10: [['product', 'Product ▸ Build-out'], ['earnings', 'Financials ▸ Earnings']], L11: [['moves', 'Moves']],
  L12: [['earnings', 'Financials ▸ Earnings']], L13: [['financials', 'Financials ▸ Statements', null, 'stm']], L14: [['financials', 'Financials ▸ Guidance', null, 'guide']],
};
const DOS_CASE_LENS = new Set(['L02', 'L04', 'L07', 'L08', 'L10', 'L12']);   // a company with a Case file: these go to its Case tab first

/* ═══════════════════ small helpers ═══════════════════ */
const dosFin = v => typeof v === 'number' && isFinite(v);
const dosArr = x => (Array.isArray(x) ? x : []);
const dosObj = x => (x && typeof x === 'object' && !Array.isArray(x) ? x : {});
const dosStr = x => (typeof x === 'string' ? x : '');
const dosX = s => (s == null ? '' : String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])));
const dosSym = s => (typeof dispSym === 'function' ? dosTry(() => dispSym(s), s) : s);
function dosTry(fn, dflt) { try { const v = fn(); return v === undefined ? dflt : v; } catch (e) { console.error('360° tab', e); return dflt; } }
function dosLsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
function dosLsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* storage blocked: lasts for this visit */ } }
const dosEl = id => (typeof document !== 'undefined' && document.getElementById ? document.getElementById(id) : null);
const dosUc1 = s => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
const dosClamp = (v, a, b) => Math.max(a, Math.min(b, v));
function dosSgn(v, d) { const a = Math.abs(v).toFixed(d); return (+a === 0 ? '' : v > 0 ? '+' : '−') + a; }
function dosPct(v, d = 0, signed = false) { return dosFin(v) ? (signed ? dosSgn(v, d) : (v < 0 ? '−' : '') + Math.abs(v).toFixed(d)) + '%' : '—'; }
function dosNum(v, d = 1, suf = '') { return dosFin(v) ? (v < 0 ? '−' : '') + Math.abs(v).toFixed(d) + suf : '—'; }
function dosXx(v, d = 1) { return dosFin(v) ? dosNum(v, d, '×') : '—'; }
function dosN(v) {                                   // a plain number with sensible decimals ("1.72", "13.4", "132", "14,280")
  if (!dosFin(v)) return '—';
  const a = Math.abs(v);
  let s = a >= 1e4 ? Math.round(a).toLocaleString('en-US') : a.toFixed(a >= 100 ? 0 : a >= 10 ? 1 : a >= 1 ? 2 : 3);
  if (a < 1e4 && s.indexOf('.') >= 0) s = s.replace(/0+$/, '').replace(/\.$/, '');
  return (v < 0 ? '−' : '') + s;
}
function dosUsd(v, signed) {                         // USD millions → $805M · $8.1B · $179B · $1.20T
  if (!dosFin(v)) return '—';
  const a = Math.abs(v), s = v < 0 ? '−' : signed && v > 0 ? '+' : '';
  const t = a >= 1e6 ? (a / 1e6).toFixed(a >= 1e7 ? 1 : 2) + 'T' : a >= 1e3 ? (a / 1e3).toFixed(a >= 1e5 ? 0 : 1) + 'B'
    : a >= 1 ? a.toFixed(a >= 100 ? 0 : 1) + 'M' : a > 0 ? (a * 1000).toFixed(0) + 'K' : '0';
  return s + '$' + t.replace(/\.0(?=[TBMK])/, '');
}
function dosVal(v, unit) {                           // a researched number in its own unit
  if (!dosFin(v)) return '—';
  const u = String(unit == null ? '' : unit).trim();
  if (/^(\$M|USD ?M|\$m|\$M ±|\$M ∓)$/.test(u)) return dosUsd(v) + (/[±∓]/.test(u) ? ' ' + u.slice(-1) : '');
  if (/^(\$B|\$bn|USD ?B|\$b)$/.test(u)) return dosUsd(v * 1000);
  if (/^(\$T|\$tn)$/.test(u)) return dosUsd(v * 1e6);
  if (/^(USD|\$)$/.test(u)) return Math.abs(v) >= 1e5 ? dosUsd(v / 1e6) : (v < 0 ? '−$' : '$') + dosN(Math.abs(v));
  if (u === 'EPS') return (v < 0 ? '−$' : '$') + Math.abs(v).toFixed(2);
  if (/^\$ per /.test(u)) return (v < 0 ? '−$' : '$') + dosN(Math.abs(v)) + ' ' + dosX(u.slice(2));
  if (u === '%') return dosN(v) + '%';
  if (u === '×' || u === 'x') return dosN(v) + '×';
  return dosN(v) + (u ? ' ' + dosX(u) : '');
}
function dosDate(s, short) {                         // '2027-03-04' → 4 Mar 2027 · '2027-03' → Mar 2027 · '2027-H1' → H1 2027
  if (dosFin(s)) return String(s);
  const t = String(s == null ? '' : s).trim();
  let m = /^(\d{4})-(\d{2})-(\d{2})/.exec(t);
  if (m) return `${+m[3]} ${DOS_MON[+m[2] - 1] || m[2]}${short ? '' : ' ' + m[1]}`;
  m = /^(\d{4})-(\d{2})$/.exec(t);
  if (m) return `${DOS_MON[+m[2] - 1] || m[2]} ${m[1]}`;
  m = /^(\d{4})-?(H[12]|Q[1-4])$/i.exec(t);
  if (m) return `${m[2].toUpperCase()} ${m[1]}`;
  return dosX(t);
}
function dosWhen(s) {                                // [UTC ms of the period's END (a deadline reads "by"), exact day?]
  if (dosFin(s) && s > 1900 && s < 2200) return [Date.UTC(s, 11, 31), false];
  const t = String(s == null ? '' : s).trim();
  let m = /^(\d{4})-(\d{2})-(\d{2})/.exec(t);
  if (m) return [Date.UTC(+m[1], +m[2] - 1, +m[3]), true];
  m = /^(\d{4})-(\d{2})$/.exec(t);
  if (m) return [Date.UTC(+m[1], +m[2], 0), false];
  m = /^(\d{4})-?H([12])$/i.exec(t);
  if (m) return [Date.UTC(+m[1], m[2] === '1' ? 6 : 12, 0), false];
  m = /^(\d{4})-?Q([1-4])$/i.exec(t);
  if (m) return [Date.UTC(+m[1], +m[2] * 3, 0), false];
  m = /^(\d{4})$/.exec(t);
  if (m) return [Date.UTC(+m[1], 12, 0), false];
  return [null, false];
}
function dosToday() { const d = new Date(); return Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()); }
function dosCount(s) {                               // "in 97 d" · "12 d ago" · "by ~4 mo"
  const [ms, exact] = dosWhen(s);
  if (ms === null) return '';
  const d = Math.round((ms - dosToday()) / 864e5);
  if (exact) return d === 0 ? 'today' : d > 0 ? `in ${d} d` : `${-d} d ago`;
  if (d < 0) return 'passed';
  const mo = Math.round(d / 30.44);
  return mo <= 0 ? 'this month' : `by ~${mo} mo`;
}
function dosWords(s, n) { const w = String(s == null ? '' : s).trim().split(/\s+/); return w.length > n ? w.slice(0, n).join(' ') + '…' : w.join(' '); }
function dosLabel(s, n) {                            // a short label: the clause before a colon / semicolon / dash / full stop, else the first n words
  const t = String(s == null ? '' : s).trim(), m = t.match(/^(.{6,56}?)(?::\s|;\s|\s—\s|\s–\s|\.\s)/);
  return m ? m[1] : dosWords(t, n || 7);
}
const DOS_NUM_RE = /(\$\d[\d,]*(?:\.\d+)?(?:\s?(?:[BMKT]\b|bn\b|tn\b|billion\b|million\b|trillion\b))?|[+−-]?\d[\d,]*(?:\.\d+)?(?:\s?%|×|\s?pp\b|\s?pts?\b|\s?bps?\b|\s?GW\b|\s?MW\b|\s?days\b))/g;
function dosRich(s) {                                // escaped text with amounts / % / × / points in bold (never years or dates)
  return dosX(s).replace(DOS_NUM_RE, (m, g, off, str) => (/[\w.$#&]/.test(str.charAt(off - 1)) ? m : `<b class="dos-n">${m}</b>`));
}
function dosHum(k) {                                 // a field name read aloud: 'net_cash_pro_forma' → 'Net cash pro forma'
  const MAP = { fcf: 'FCF', ocf: 'operating cash', rpo: 'RPO', ebitda: 'EBITDA', ebit: 'EBIT', sbc: 'stock comp', usd: 'USD', pct: '%', yrs: 'years', bb: 'buybacks',
    lt: 'long-term', st: 'short-term', ttm: 'TTM', mgmt: 'management', cpty: 'counterparty', obs: 'off-balance-sheet', ddtl: 'DDTL', id: 'id', q: 'quarter', qoq: 'q/q', rr: 'run-rate' };
  return dosUc1(String(k || '').split(/[_\s]+/).filter(Boolean).map(w => MAP[w.toLowerCase()] || w).join(' '));
}
const dosMetaG = () => DOS.meta || DOS.idx || {};
function dosLensMeta(lid) {
  const m = dosArr(dosMetaG().lenses).find(x => x && x.id === lid) || {};
  const f = DOS_LENS0[lid] || [lid, ''];
  return { id: lid, label: m.label || f[0], q: m.q || f[1], todo: dosArr(m.todo) };
}
const dosL = (R, lid) => dosObj(R && R.lenses && R.lenses[lid]);
const dosA = (R, lid) => dosObj(dosL(R, lid).auto);
const dosRs = (R, lid) => dosObj(dosL(R, lid).res);
const dosStOf = (R, lid) => { const s = dosL(R, lid).st; return DOS_ST[s] ? s : 'N'; };
function dosArch(R) { const a = dosObj(dosMetaG().archetypes); return dosObj(a[R && R.arch]); }
function dosBtnOn(sec) {                             // is that sub-tab's button showing for the open company (AI compute, Case, AI models)?
  if (typeof document === 'undefined' || !document.querySelector) return false;
  const b = document.querySelector(`.cv-subnav [data-cvsec="${sec}"]`);
  return !!(b && !b.hidden);
}

/* ═══════════════════ data ═══════════════════ */
const dosDir = () => (typeof DATA_DIR === 'string' ? DATA_DIR : 'data/') + 'dossier/';
function dosGet(p) { return fetch(dosDir() + p, { cache: 'no-store' }).then(r => (r && r.ok ? r.json() : null)).catch(() => null); }
function dosLoadMeta() {
  if (!DOS.metaP) DOS.metaP = dosGet('meta.json').then(d => { DOS.meta = d && typeof d === 'object' && !Array.isArray(d) ? d : null; return DOS.meta; });
  return DOS.metaP;
}
function dosFnv(s) {                                 // = fetch_financials.shard_of / build_dossier.bucket_of (FNV-1a over UTF-8)
  let h = 0x811c9dc5;
  for (const b of new TextEncoder().encode(String(s))) { h ^= b; h = Math.imul(h, 0x01000193) >>> 0; }
  return h;
}
function dosNb() { const n = (DOS.meta || DOS.idx || {}).nb; return dosFin(n) && n >= 1 && n <= 4096 && (n & (n - 1)) === 0 ? n : null; }
function dosBucket(sym, nb) { const n = nb || dosNb(); return n ? 'b' + (dosFnv(sym) & (n - 1)).toString(16).padStart(2, '0') : null; }
function dosRec(sym) { const b = dosBucket(sym), d = b ? DOS.bk[b] : null; return (d && d.co && d.co[sym]) || null; }
function dosLoadRec(sym) {
  return dosLoadMeta().then(() => {
    const b = dosBucket(sym);
    if (!b) return null;
    if (DOS.bk[b] !== undefined) return dosRec(sym);
    if (!DOS.bkP[b]) DOS.bkP[b] = dosGet(b + '.json').then(d => { DOS.bk[b] = d && d.co && typeof d.co === 'object' ? d : null; delete DOS.bkP[b]; return DOS.bk[b]; });
    return DOS.bkP[b].then(() => dosRec(sym));
  });
}
function dosLoadIdx() {
  if (!DOS.idxP) DOS.idxP = dosGet('index.json').then(d => { DOS.idx = d && d.co && typeof d.co === 'object' ? d : null; return DOS.idx; });
  return DOS.idxP;
}
function dosSrcList(R) { return dosArr(dosObj(R && R.research).sources); }
function dosSrcIds(x, out) {                         // every source id referenced under a research block
  out = out || new Set();
  if (Array.isArray(x)) { for (const v of x) dosSrcIds(v, out); return out; }
  if (!x || typeof x !== 'object') return out;
  for (const [k, v] of Object.entries(x)) {
    if ((k === 'src' || k === 'srcs' || /_src$/.test(k)) && (typeof v === 'string' || dosFin(v))) out.add(String(v));
    else if ((k === 'src' || k === 'srcs' || /_src$/.test(k)) && Array.isArray(v)) v.forEach(s => (typeof s === 'string' || dosFin(s)) && out.add(String(s)));
    else if (v && typeof v === 'object') dosSrcIds(v, out);
  }
  return out;
}
function dosSrcRef(R, src) {                         // superscript numbers into the record's source list
  const ids = Array.isArray(src) ? src : src == null ? [] : [src];
  const L = dosSrcList(R);
  const n = ids.map(id => { const i = L.findIndex(s => s && String(s.id) === String(id)); return i >= 0 ? [i + 1, L[i]] : null; }).filter(Boolean);
  return n.length ? n.map(([i, s]) => `<sup class="dos-sref" data-tip="${dosX([s.t || s.title, s.d || s.date].filter(Boolean).join(' · '))}">${i}</sup>`).join('') : '';
}
const dosSafeUrl = u => (/^https?:\/\//i.test(String(u || '')) ? String(u) : '');

/* ═══════════════════ the research text guarantee ═══════════════════
   Every research sentence must reach the page. The pictures use the fields they know; whatever text a lens's research
   carries that its picture did not print lands under "More from the research" (behind a tap), so a new field from a lane
   never disappears. Short codes (ids, tags, dates, enum words) are not research text. */
const DOS_NOTXT = new Set(['src', 'srcs', 'tag', 'b_tag', 'dir', 'kind', 'type', 'cpty_type', 'status', 'unit', 'ccy', 'sym', 'ticker', 'id', 'r', 'sev', 'backing',
  'recourse', 'case', 'grade', 'shares', 'stage', 'role', 'hi', 'test', 'read_lane', 'fcfm', 'src_kind', 'is', 'switch_cost', 'vs', 'k_id', 'place', 'needs_case', '_m', 'place_on', 'place_by']);
const DOS_DATE_RE = /^\d{4}(-\d{2}){0,2}$|^\d{4}-?(H[12]|Q[1-4])$|^\d{4}-\d{2}-\d{2}T/i;
function dosLeaves(x, out, key) {
  out = out || [];
  if (typeof x === 'string') {
    const t = x.trim();
    if (t.length >= 4 && !DOS_NOTXT.has(key) && !/_src$/.test(key || '') && !DOS_DATE_RE.test(t) && /[A-Za-z]{2}/.test(t)) out.push(t);
    return out;
  }
  if (Array.isArray(x)) { for (const v of x) dosLeaves(v, out, key); return out; }
  if (x && typeof x === 'object') for (const [k, v] of Object.entries(x)) if (!(DOS_NOTXT.has(k) && typeof v !== 'object')) dosLeaves(v, out, k);
  return out;
}
const dosUnesc = s => String(s).replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&amp;/g, '&');
const dosNorm = s => dosUnesc(String(s == null ? '' : s).replace(/<[^>]*>/g, ' ')).toLowerCase().replace(/[^a-z0-9]+/g, '');   // page HTML
const dosNormT = s => String(s == null ? '' : s).toLowerCase().replace(/[^a-z0-9]+/g, '');                                       // raw research text
function dosMissing(res, html) {
  const page = dosNorm(html), seen = new Set(), out = [];
  for (const t of dosLeaves(res)) {
    const n = dosNormT(t);
    if (!n || seen.has(n) || page.includes(n)) continue;
    seen.add(n); out.push(t);
  }
  return out;
}

/* ═══════════════════ picture kit (HTML; every colour a skin token) ═══════════════════ */
function dosChip(lab, tone, tip) { return `<span class="dos-chip${tone ? ' dos-c-' + tone : ''}"${tip ? ` data-tip="${dosX(tip)}"` : ''}>${lab}</span>`; }
function dosStChip(st, why) {
  const s = DOS_ST[st] ? st : 'N', d = DOS_ST[s];
  return `<span class="dos-st dos-st-${d[1]}"${why ? ` data-tip="${dosX(why)}"` : ''}>${d[0]}</span>`;
}
function dosTagC(tag) { const t = String(tag || '').toUpperCase(); return DOS_TAGS[t] ? `<span class="dos-tag dos-tag-${t.toLowerCase()}" data-tip="${dosX(DOS_TAGS[t])}">${t}</span>` : ''; }
const dosTapBtn = (inner, attrs) => `<button type="button" class="dos-th" data-dos-tap aria-expanded="false"${attrs || ''}>${inner}<i class="dos-chev" aria-hidden="true"></i></button>`;
const dosXp = html => (html ? `<div class="dos-x">${html}</div>` : '');
function dosTap(inner, body, cls, attrs) {           // a picture / label whose research text opens under it
  return body ? `<div class="dos-tap${cls ? ' ' + cls : ''}"${attrs || ''}>${dosTapBtn(inner)}${dosXp(body)}</div>`
    : `<div class="dos-tap dos-tap0${cls ? ' ' + cls : ''}"${attrs || ''}><div class="dos-th">${inner}</div></div>`;
}
const DOS_TXT_KEYS = { top10_pct: 'top 10 customers', top5_pct: 'top 5 customers', top1_pct: 'largest customer', pct: 'share' };
function dosAsText(v) {                               // a lane may write an object where a sentence is expected (MU's
  if (v == null || typeof v !== 'object') return v;   // concentration {top10_pct, period, note}) — read it out, never "[object Object]"
  if (Array.isArray(v)) return v.map(dosAsText).filter(x => x != null && x !== '').join('; ');
  const lead = Object.entries(v).filter(([k, x]) => x != null && typeof x !== 'object' && !/^(src|tag|_m|note|what|period)$/.test(k))
    .map(([k, x]) => `${DOS_TXT_KEYS[k] || k.replace(/_pct$/, '').replace(/_/g, ' ')} ${typeof x === 'number' && /pct$/.test(k) ? x + '%' : x}`).join(' · ');
  return [lead + (v.period ? ` (${v.period})` : ''), v.note || v.what || ''].filter(x => x && x.trim()).join(' — ');
}
function dosTxtItem(s, k, cls) {                     // one research sentence: its lead visible, the whole sentence on tap
  const t = String(dosAsText(s) == null ? '' : dosAsText(s)).trim();
  if (!t) return '';
  const lab = dosLabel(t, 7);
  const head = `${k ? `<span class="dos-xk">${dosX(k)}</span>` : ''}<span class="dos-tl">${dosRich(lab)}</span>`;
  return lab === t ? dosTap(head, '', 'dos-ti' + (cls ? ' ' + cls : '')) : dosTap(head, `<p>${dosRich(t)}</p>`, 'dos-ti' + (cls ? ' ' + cls : ''));
}
function dosArrow(v, txt) { return dosFin(v) ? `<span class="dos-ar ${v >= 0 ? 'dos-up' : 'dos-dn'}">${v >= 0 ? '▲' : '▼'} ${txt}</span>` : ''; }
function dosPStrip(p) {                              // a sector-percentile strip: the median tick (orange) and this company
  if (!dosFin(p)) return '';
  const x = dosClamp(p, 0, 100);
  return `<span class="dos-ps" data-tip="${dosX(`Percentile within its sector in its market (100 = most attractive): ${Math.round(x)}`)}"><i class="dos-ps-md"></i><b style="left:${x.toFixed(1)}%"></b></span><span class="dos-psl">P${Math.round(x)} vs sector</span>`;
}
function dosKpi(o) {                                 // {k text, v html, sub html, p percentile, tip text, tone, tag, src html, extra html}
  return `<div class="dos-kpi${o.tone ? ' dos-k-' + o.tone : ''}"${o.tip ? ` data-tip="${dosX(o.tip)}"` : ''}><span class="dos-kk">${dosX(o.k)}${o.tag ? dosTagC(o.tag) : ''}${o.src || ''}</span><b class="dos-kv">${o.v}</b>${o.sub ? `<span class="dos-ks">${o.sub}</span>` : ''}${dosPStrip(o.p)}${o.extra || ''}</div>`;
}
const dosKpis = tiles => (tiles.filter(Boolean).length ? `<div class="dos-kpis">${tiles.filter(Boolean).join('')}</div>` : '');
function dosMeter(v, max, ref, refLab, cls) {        // a 0..max meter, an orange reference tick (ref)
  if (!dosFin(v) || !dosFin(max) || max <= 0) return '';
  const x = dosClamp(v / max * 100, 0, 100);
  return `<span class="dos-me"><i class="${cls || 'dos-f-b'}" style="width:${x.toFixed(1)}%"></i>${dosFin(ref) ? `<em class="dos-ref" style="left:${dosClamp(ref / max * 100, 0, 100).toFixed(1)}%"${refLab ? ` data-tip="${dosX(refLab)}"` : ''}></em>` : ''}</span>`;
}
function dosBars(rows, o) {                          // labelled horizontal bars, numbers printed on them; o.ref = an orange reference
  o = o || {};
  const rr = rows.filter(r => r && dosFin(r.v));
  if (!rr.length) return '';
  const mx = dosFin(o.max) && o.max > 0 ? o.max : Math.max(1e-9, ...rr.map(r => Math.abs(r.v)), dosFin(o.ref) ? Math.abs(o.ref) : 0);
  return `<div class="dos-bars">${rr.map(r => {
    const w = dosClamp(Math.abs(r.v) / mx * 100, 0.6, 100);
    return `<div class="dos-br"${r.tip ? ` data-tip="${dosX(r.tip)}"` : ''}><span class="dos-bl">${r.lab}</span><span class="dos-bt"><i class="${r.cls || (r.v < 0 ? 'dos-f-r' : 'dos-f-b')}" style="width:${w.toFixed(1)}%"></i>${dosFin(o.ref) ? `<em class="dos-ref" style="left:${dosClamp(Math.abs(o.ref) / mx * 100, 0, 100).toFixed(1)}%"></em>` : ''}<b>${r.txt}</b></span></div>`;
  }).join('')}${o.refLab ? `<p class="dos-legend"><i class="dos-lg-ref"></i>${o.refLab}</p>` : ''}</div>`;
}
function dosDiv(rows, o) {                           // diverging bars around zero (falls left, rises right)
  o = o || {};
  const rr = rows.filter(r => r && dosFin(r.v));
  if (!rr.length) return '';
  const mx = Math.max(1e-9, ...rr.map(r => Math.abs(r.v)));
  return `<div class="dos-dv">${rr.map(r => {
    const w = dosClamp(Math.abs(r.v) / mx * 50, 0.6, 50);
    return `<div class="dos-dvr"${r.tip ? ` data-tip="${dosX(r.tip)}"` : ''}><span class="dos-bl">${r.lab}</span><span class="dos-dvt"><em class="dos-dv0"></em><i class="${r.cls || (r.v < 0 ? (o.inv ? 'dos-f-g' : 'dos-f-r') : (o.inv ? 'dos-f-r' : 'dos-f-g'))}" style="${r.v < 0 ? `right:50%` : `left:50%`};width:${w.toFixed(1)}%"></i><b class="${r.v < 0 ? 'l' : 'r'}">${r.txt}</b></span></div>`;
  }).join('')}</div>`;
}
/* a horizontal bridge (waterfall): start / step / total rows on one axis, values beside each bar */
function dosBridge(steps, fmt, o) {
  o = o || {};
  let lvl = 0;
  const segs = [];
  steps.filter(s => s && dosFin(s.v)).forEach((s, i) => {
    if (i === 0 || s.kind === 'start' || s.kind === 'total') { segs.push({ s, a: 0, b: s.v, tot: true }); lvl = s.v; }
    else { segs.push({ s, a: lvl, b: lvl + s.v, tot: false }); lvl += s.v; }
  });
  if (segs.length < 2) return '';
  if (o.endLab) segs.push({ s: { lab: o.endLab, v: lvl }, a: 0, b: lvl, tot: true });
  const lo = Math.min(0, ...segs.map(x => Math.min(x.a, x.b))), hi = Math.max(0, ...segs.map(x => Math.max(x.a, x.b)));
  const sp = (hi - lo) || 1, X = v => (v - lo) / sp * 100;
  return `<div class="dos-wf">${segs.map(x => {
    const a = Math.min(X(x.a), X(x.b)), w = Math.max(0.6, Math.abs(X(x.b) - X(x.a)));
    const cls = x.tot ? 'dos-f-b' : x.s.v < 0 ? 'dos-f-r' : 'dos-f-g';
    return `<div class="dos-wfr${x.tot ? ' dos-wft' : ''}"${x.s.tip ? ` data-tip="${dosX(x.s.tip)}"` : ''}><span class="dos-wfl">${x.tot ? '' : x.s.v < 0 ? '− ' : '+ '}${dosX(x.s.lab)}${x.s.tag ? dosTagC(x.s.tag) : ''}</span><span class="dos-wfb">${lo < 0 ? `<em class="dos-wf0" style="left:${X(0).toFixed(1)}%"></em>` : ''}<i class="${cls}" style="left:${a.toFixed(1)}%;width:${w.toFixed(1)}%"></i></span><b class="dos-wfv">${fmt(x.tot ? x.s.v : Math.abs(x.s.v))}</b></div>`;
  }).join('')}</div>`;
}
const DOS_SUBTOT = /cash flow|operating cash|\bocf\b|\bfcf\b|free cash|net income|net profit|net loss|gross (margin|profit)|ebitda|\bebit\b|operating (income|profit|loss)|op\. income|pre-?tax|contribution|left|remainder|what is left|total|after |result|margin$/i;
function dosStepsFrom(list, labKey) {                // research waterfalls / flows: the first row starts, sub-totals stand on zero
  const rows = dosArr(list).filter(x => x && dosFin(x.v));
  const costy = rows.length && rows.every(x => /cost|noncash|expense/i.test(String(x.kind || '')));
  const out = [];
  let lvl = 0;
  if (costy && /per \$1\b|per \$100\b/.test(String(rows[0].unit || ''))) {       // a cost breakdown per $1 of revenue: start from the dollar
    const one = /per \$100\b/.test(rows[0].unit) ? 100 : 1;
    out.push({ lab: 'Revenue', v: one, kind: 'start' }); lvl = one;
    rows.forEach(x => { out.push({ lab: x[labKey] || x.step || x.k || '', v: -Math.abs(x.v), kind: 'step', tip: x.kind === 'noncash' ? 'non-cash' : '' }); lvl -= Math.abs(x.v); });
    out.push({ lab: 'What is left', v: lvl, kind: 'total' });
    return out;
  }
  const mx = Math.max(1e-9, ...rows.map(x => Math.abs(x.v)));
  rows.forEach((x, i) => {
    const lab = String(x[labKey] || x.step || x.k || '');
    let kind = 'step';
    if (i === 0) kind = 'start';
    else if (x.kind === 'total' || x.kind === 'subtotal') kind = 'total';
    else if (Math.abs(x.v - lvl) <= mx * 0.03 && Math.sign(x.v) === Math.sign(lvl || x.v)) kind = 'total';
    else if (DOS_SUBTOT.test(lab) && !/^(less|minus|interest|tax|capex|capital)/i.test(lab)) kind = 'total';
    out.push({ lab, v: x.v, kind, tag: x.tag });
    lvl = kind === 'step' ? lvl + x.v : x.v;
  });
  return out;
}
function dosSpark(vals, w, h) {                      // a tiny trend line (no text inside: it scales with its box)
  const v = dosArr(vals).filter(dosFin);
  if (v.length < 2) return '';
  w = w || 64; h = h || 18;
  const lo = Math.min(...v), hi = Math.max(...v), sp = (hi - lo) || 1;
  const pts = v.map((x, i) => `${(i / (v.length - 1) * (w - 2) + 1).toFixed(1)},${(h - 2 - (x - lo) / sp * (h - 4)).toFixed(1)}`).join(' ');
  const up = v[v.length - 1] >= v[0];
  return `<svg class="dos-spk" viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" aria-hidden="true"><polyline class="${up ? 'dos-spk-up' : 'dos-spk-dn'}" points="${pts}"/></svg>`;
}
function dosDots(r, n) {                             // "#4 of 9": nine dots, the fourth lit
  if (!dosFin(r) || !dosFin(n) || n < 1 || n > 40) return '';
  let s = '';
  for (let i = 1; i <= n; i++) s += `<i class="${i === r ? 'on' : ''}"></i>`;
  return `<span class="dos-dots" data-tip="${dosX(`#${r} of ${n}`)}">${s}</span>`;
}
const dosPic = (title, body, cls) => (body ? `<div class="dos-pic${cls ? ' ' + cls : ''}">${title ? `<div class="dos-pt">${title}</div>` : ''}${body}</div>` : '');
const dosSub = (k, inner) => (inner ? `<div class="dos-sub"><span class="dos-slk">${dosX(k)}</span>${inner}</div>` : '');

/* ═══════════════════ the generic research renderer — any field a lane adds still draws ═══════════════════ */
const DOS_SKIP = new Set(['src', 'srcs', 'tag', 'b_tag', 'unit', 'ccy', 'period', 'as_of', 'read_lane', 'sym', 'ticker', 'id', '_m']);
const DOS_LABK = ['what', 'k', 'name', 'metric', 'risk', 'claim', 'step', 'flag', 'who', 'driver', 'product', 'item', 'title', 'counterparty', 'kind', 'd', 'date'];
const DOS_VALK = ['v', 'amount_usd', 'amount', 'value', 'pct', 'fcf_impact', 'share', 'rev', 'fcf', 'total'];
function dosGenVal(k, v, unit) {
  if (unit) return dosVal(v, unit);
  if (/(_pct|^pct|share|margin|growth|yield|cagr|^rate|_rate)$/i.test(k)) return dosPct(v, Math.abs(v) < 10 ? 1 : 0);
  if (/(usd|amount|cash|debt|total|rev|fcf|ocf|capex|ebitda|income|buyback|dividend|size|drawn|undrawn|net|lease|investments|book)/i.test(k)) return dosUsd(v);
  return dosN(v);
}
function dosGenRows(R, k, arr) {
  const rows = arr.filter(x => x && typeof x === 'object' && !Array.isArray(x));
  if (!rows.length) return '';
  const lk = o => DOS_LABK.find(x => typeof o[x] === 'string' && o[x].trim());
  const vk = o => DOS_VALK.find(x => dosFin(o[x]));
  const mx = Math.max(1e-9, ...rows.map(o => { const q = vk(o); return q ? Math.abs(o[q]) : 0; }));
  return dosPic(dosX(dosHum(k)), dosCapList(rows, o => {
    const l = lk(o), q = vk(o), lab = l ? o[l] : '', short = dosLabel(lab, 7), body = [];
    if (short !== lab) body.push(`<p>${dosRich(lab)}</p>`);
    for (const [kk, vv] of Object.entries(o)) {
      if (kk === l || kk === q || DOS_SKIP.has(kk) || vv === null || vv === undefined || vv === '') continue;
      if (typeof vv === 'string') body.push(`<p><span class="dos-xk">${dosX(dosHum(kk))}</span> ${DOS_DATE_RE.test(vv) ? dosDate(vv) : dosRich(vv)}</p>`);
      else if (dosFin(vv)) body.push(`<p><span class="dos-xk">${dosX(dosHum(kk))}</span> ${dosGenVal(kk, vv, o.unit)}</p>`);
      else if (typeof vv === 'boolean') body.push(`<p><span class="dos-xk">${dosX(dosHum(kk))}</span> ${vv ? 'yes' : 'no'}</p>`);
      else if (Array.isArray(vv) && vv.every(x => typeof x === 'string')) body.push(`<p><span class="dos-xk">${dosX(dosHum(kk))}</span> ${vv.map(dosRich).join(' · ')}</p>`);
      else if (Array.isArray(vv) && vv.every(dosFin)) body.push(`<p><span class="dos-xk">${dosX(dosHum(kk))}</span> ${vv.map(dosN).join(' · ')}</p>`);
      else if (typeof vv === 'object') body.push(dosGen(R, kk, vv, 2));
    }
    const bar = q ? `<span class="dos-gb"><i class="${o[q] < 0 ? 'dos-f-r' : 'dos-f-b'}" style="width:${dosClamp(Math.abs(o[q]) / mx * 100, 0.6, 100).toFixed(1)}%"></i></span><b class="dos-gv">${dosGenVal(q, o[q], o.unit)}</b>` : '';
    return dosTap(`<span class="dos-gl">${l === 'd' || l === 'date' ? dosDate(lab) : dosRich(short)}</span>${bar}${dosTagC(o.tag)}${dosSrcRef(R, o.src)}`, body.join(''), 'dos-grow');
  }), 'dos-gen');
}
function dosGenObj(R, k, o, depth) {
  const unit = o.unit, tiles = [], txts = [], subs = [];
  /* a column table ({cols:[…], series:[…], …}): one small bar row per series, the columns as its periods */
  if (Array.isArray(o.cols) && o.cols.length) {
    const series = Object.entries(o).filter(([kk, vv]) => kk !== 'cols' && Array.isArray(vv) && vv.length === o.cols.length && vv.some(dosFin));
    if (series.length) {
      return dosPic(dosX(dosHum(k)) + (unit ? ` <span class="muted">· ${dosX(unit)}</span>` : ''), `<div class="dos-scroll"><table class="dos-tbl"><thead><tr><th></th>${o.cols.map(c => `<th class="num">${dosX(c)}</th>`).join('')}</tr></thead><tbody>${series.map(([kk, vv]) => {
        const mx = Math.max(1e-9, ...vv.filter(dosFin).map(Math.abs));
        return `<tr><td class="dos-tk">${dosX(dosHum(kk))}${dosSpark(vv, 48, 14)}</td>${vv.map(x => `<td class="num${dosFin(x) && x < 0 ? ' dos-dn' : ''}"><span class="dos-cellbar" style="--w:${dosFin(x) ? (Math.abs(x) / mx * 100).toFixed(0) : 0}%"></span>${dosFin(x) ? dosN(x) : '—'}</td>`).join('')}</tr>`;
      }).join('')}</tbody></table></div>`, 'dos-gen');
    }
  }
  for (const [kk, vv] of Object.entries(o)) {
    if (DOS_SKIP.has(kk) || vv === null || vv === undefined || vv === '') continue;
    if (dosFin(vv)) tiles.push(dosKpi({ k: dosHum(kk), v: dosGenVal(kk, vv, unit) }));
    else if (typeof vv === 'boolean') tiles.push(dosKpi({ k: dosHum(kk), v: vv ? 'yes' : 'no' }));
    else if (typeof vv === 'string') txts.push(DOS_DATE_RE.test(vv) ? dosTap(`<span class="dos-xk">${dosX(dosHum(kk))}</span><span class="dos-tl">${dosDate(vv)}</span>`, '', 'dos-ti') : dosTxtItem(vv, dosHum(kk)));
    else if (depth < 3) subs.push(dosGen(R, kk, vv, depth + 1));
  }
  const head = `${dosX(dosHum(k))}${o.period ? ` <span class="muted">· ${dosX(o.period)}</span>` : ''}${dosTagC(o.tag)}${dosSrcRef(R, o.src)}`;
  return dosPic(head, dosKpis(tiles) + txts.join('') + subs.join(''), 'dos-gen');
}
function dosGen(R, k, v, depth) {
  depth = depth || 0;
  if (v === null || v === undefined || v === '') return '';
  if (typeof v === 'string') return DOS_DATE_RE.test(v) ? '' : dosTxtItem(v, dosHum(k));
  if (dosFin(v)) return dosKpis([dosKpi({ k: dosHum(k), v: dosGenVal(k, v) })]);
  if (typeof v === 'boolean') return dosKpis([dosKpi({ k: dosHum(k), v: v ? 'yes' : 'no' })]);
  if (Array.isArray(v)) {
    if (!v.length) return '';
    if (v.every(x => typeof x === 'string')) return dosPic(dosX(dosHum(k)), v.map(x => dosTxtItem(x)).join(''), 'dos-gen');
    if (v.every(dosFin)) return dosPic(dosX(dosHum(k)), `<span class="dos-gnums">${dosSpark(v)}${v.map(dosN).join(' · ')}</span>`, 'dos-gen');
    if (v.every(x => Array.isArray(x))) return dosPic(dosX(dosHum(k)), v.map(x => dosTap(x.map(y => (typeof y === 'string' ? dosRich(y) : dosFin(y) ? dosN(y) : '')).filter(Boolean).join(' · '), '', 'dos-ti')).join(''), 'dos-gen');
    return dosGenRows(R, k, v);
  }
  if (typeof v === 'object') return dosGenObj(R, k, v, depth);
  return '';
}
/* the fields a lens renderer consumed; the rest go to the generic renderer */
function dosTaker(res) {
  const used = new Set(['read_lane']);
  const t = k => { used.add(k); return res[k]; };
  t.rest = () => Object.keys(res).filter(k => !used.has(k));
  t.use = k => { used.add(k); };
  return t;
}

/* lists from several modules: the builder leads with the lane's curated items (each dict carries `_m`, its module);
   the lane / Case items show, at most `cap`, and the rest fold under "+ n more (Build-out, EDD, …)" — nothing is dropped */
const DOS_MODS = { lane: '360° research', case: 'Case file', labs: 'AI-lab economics', build: 'Build-out', edd: 'EDD', plab: 'Product Lab', guidance: 'Guidance', backlog: 'Backlog ledger', debt: 'Debt ledger', compute: 'AI compute' };
const dosModOf = x => String((x && typeof x === 'object' && !Array.isArray(x) && x._m) || '').split(':')[0];
const dosPrime = x => { const m = dosModOf(x); return !m || m === 'lane' || m === 'case'; };
function dosSplit(items, cap) {
  const it = dosArr(items).filter(x => x !== null && x !== undefined && x !== '');
  const c = cap || 6;
  let shown = it.filter(dosPrime).slice(0, c);
  if (!shown.length) shown = it.slice(0, c);
  const set = new Set(shown);
  return [shown, it.filter(x => !set.has(x))];
}
function dosMoreFold(folded, fn, wrap) {
  if (!folded.length) return '';
  const mods = [...new Set(folded.map(dosModOf).filter(Boolean))].map(m => DOS_MODS[m] || m);
  const inner = folded.map(fn).join('');
  return dosTap(`<span class="dos-morel">+ ${folded.length} more${mods.length ? ` <span class="muted">(${dosX(mods.join(', '))})</span>` : ''}</span>`, wrap ? `<div class="${wrap}">${inner}</div>` : inner, 'dos-morer');
}
function dosCapList(items, fn, cap, wrap) { const [a, b] = dosSplit(items, cap); return a.map(fn).join('') + dosMoreFold(b, fn, wrap); }

/* ═══════════════════ lens renderers — auto pictures first, then the researched layer ═══════════════════ */
function dosL01(R, L, t) {
  const a = dosObj(L.auto), h = [];
  const tc = dosObj(t('top_customer')), tcp = t('top_customer_pct'), tcv = dosFin(tc.pct) ? tc.pct : dosFin(tcp) ? tcp : null;
  const rc = t('recurring_pct');
  h.push(dosKpis([
    dosFin(a.rev) ? dosKpi({ k: 'Revenue', v: dosUsd(a.rev), sub: `${dosX(a.rev_per || R.per || '')} ${dosArrow(a.rev_g, dosPct(a.rev_g, 0, true) + ' a year')}`, tip: a.rev_g_basis ? `Growth basis: ${a.rev_g_basis}` : '' }) : '',
    dosFin(a.gm) ? dosKpi({ k: 'Gross margin', v: dosPct(a.gm, 1), p: a.gm_p, sub: a.gm_per ? `${a.gm_per}, company filing` : '' }) : '',
    dosFin(rc) ? dosKpi({ k: 'Recurring revenue', v: dosPct(rc, 0), extra: dosMeter(rc, 100, 50, 'half of revenue') + dosSrcRef(R, t('recurring_src')) }) : '',
    dosFin(tcv) ? dosKpi({ k: 'Top customer', v: dosPct(tcv, 0) + ' of revenue', sub: dosX(tc.name || '') + (tc.period ? ` · ${dosX(tc.period)}` : ''), extra: dosMeter(tcv, 100, 25, '25%: the concentration flag', tcv >= 25 ? 'dos-f-r' : 'dos-f-b') + dosSrcRef(R, tc.src || t('top_customer_src')) }) : '',
  ]));
  if (a.one) h.push(`<p class="dos-one">${dosX(a.one)}</p>`);
  const segs = dosArr(t('segments')).filter(s => s && (dosFin(s.rev) || dosFin(s.rev_pct)));
  if (segs.length) h.push(dosSegMix(R, segs, 'Revenue mix', t('seg_note')));
  const grp = dosArr(t('seg_groups')).filter(s => s && (dosFin(s.rev) || dosFin(s.rev_pct)));
  if (grp.length) h.push(dosSegMix(R, grp, 'Reporting groups'));
  const prod = dosArr(a.prod).filter(p => Array.isArray(p) && p[0]);
  const prodR = dosArr(t('products')).filter(p => Array.isArray(p) && p[0]);
  if (prodR.length) h.push(dosPic('What it sells', dosCapList(prodR, p => { const nm = String(p[0]), sh = dosLabel(nm.split(' (')[0], 6); return dosTap(`<span class="dos-gl">${dosX(sh)}</span>${p[1] ? dosChip(dosX(p[1]), /grow|new|ramp/i.test(p[1]) ? 'g' : 'n') : ''}${p[2] ? dosChip(dosX(p[2]), 'n') : ''}`, sh !== nm ? `<p>${dosRich(nm)}</p>` : '', 'dos-grow'); })));
  else if (prod.length) h.push(dosPic('What it sells', `<div class="dos-chips">${prod.map(p => `<span class="dos-chip${p[1] ? ' dos-c-core' : ''}">${dosX(p[0])}${p[1] ? ' <em>core</em>' : ''}</span>`).join('')}</div>`));
  const cust = dosArr(t('customers')).filter(c => c && c.name);
  if (cust.length) h.push(dosPic('Who pays', dosCapList(cust, c => dosTap(`<span class="dos-gl">${c.sym && dosInIdx(c.sym) ? `<a href="#" data-cvgo="${dosX(c.sym)}">${dosX(c.name)}</a>` : dosX(c.name)}</span>${dosFin(c.share) ? `<b class="dos-gv">${dosPct(c.share <= 1 ? c.share * 100 : c.share, 0)}</b>` : ''}`, c.what ? `<p>${dosRich(c.what)}</p>` : '', 'dos-grow'))));
  else if (dosArr(a.cust).length) h.push(dosPic('Who pays', `<div class="dos-chips">${dosArr(a.cust).map(c => `<span class="dos-chip">${dosX(c)}</span>`).join('')}</div>`));
  const up = dosArr(a.up), dn = dosArr(a.dn);
  if (up.length || dn.length) h.push(`<div class="dos-two">${dosPic('What lifts it', up.map(x => `<p class="dos-li dos-up">▲ ${dosX(x)}</p>`).join(''))}${dosPic('What weighs on it', dn.map(x => `<p class="dos-li dos-dn">▼ ${dosX(x)}</p>`).join(''))}</div>`);
  const bn = dosObj(t('bottleneck'));
  if (Object.keys(bn).length) {
    const chips = [bn.is ? dosChip(`bottleneck: ${dosX(bn.is)}`, bn.is === 'yes' ? 'g' : 'n') : '', bn.switch_cost ? dosChip(`switching cost: ${dosX(bn.switch_cost)}`, bn.switch_cost === 'high' ? 'g' : 'n') : '',
      typeof bn.sole_source === 'boolean' ? dosChip(bn.sole_source ? 'sole source' : 'not sole source', bn.sole_source ? 'g' : 'n') : ''].join('');
    h.push(dosPic('Its place in the chain', `<div class="dos-chips">${chips}</div>${bn.what ? dosTxtItem(bn.what) : ''}`));
  }
  const pos = t('position'), conc = t('concentration'), pricing = t('pricing');
  const notes = [pos ? dosTxtItem(pos, 'Position') : '', conc ? dosTxtItem(conc, 'Concentration') : '', pricing ? dosTxtItem(pricing, 'Pricing') : '',
    t('recurring_note') ? dosTxtItem(t('recurring_note'), 'Recurring') : '', t('top_customer_note') ? dosTxtItem(t('top_customer_note'), 'Customers') : ''].join('');
  if (notes) h.push(dosPic('', notes));
  const geo = dosArr(t('geo')).filter(g => g && dosFin(g.pct));
  if (geo.length) h.push(dosPic('Where it sells', dosBars(geo.map(g => ({ lab: dosX(g.region || ''), v: g.pct, txt: dosPct(g.pct, 0) })), { max: 100 })));
  const gw = t('geo_why'); if (gw && !geo.length) h.push(dosTxtItem(gw, 'Geography'));
  return h.join('');
}
function dosSegMix(R, segs, title, note) {
  const tot = segs.reduce((s, x) => s + (dosFin(x.rev) && x.rev > 0 ? x.rev : 0), 0);
  const rows = segs.map((s, i) => ({ s, pct: dosFin(s.rev_pct) ? s.rev_pct : tot > 0 && dosFin(s.rev) && s.rev > 0 ? s.rev / tot * 100 : null, c: DOS_CAT[i % DOS_CAT.length] }));
  const per = segs.map(s => s.period).find(Boolean);
  const bar = `<div class="dos-mix">${rows.filter(x => dosFin(x.pct) && x.pct > 0).map(x => `<i style="width:${dosClamp(x.pct, 0.5, 100).toFixed(1)}%;background:${x.c}" data-tip="${dosX(`${x.s.name}: ${dosPct(x.pct, 0)}`)}"></i>`).join('')}</div>`;
  const list = rows.map(x => {
    const s = x.s;
    const inner = `<span class="dos-sw" style="background:${x.c}"></span><span class="dos-gl">${dosX(s.name || '')}</span><b class="dos-gv">${dosPct(x.pct, 0)}</b>${dosFin(s.rev) ? `<span class="dos-ss">${dosVal(s.rev, s.unit || '$M')}</span>` : ''}${dosArrow(s.growth, dosPct(s.growth, 0, true))}${dosFin(s.margin) ? `<span class="dos-ss">margin ${dosPct(s.margin, 0)}</span>` : ''}${dosFin(s.op_income) ? `<span class="dos-ss">op. income ${dosVal(s.op_income, s.unit || '$M')}</span>` : ''}${dosTagC(s.tag)}${dosSrcRef(R, s.src)}`;
    return dosTap(inner, s.note ? `<p>${dosRich(s.note)}</p>` : '', 'dos-grow');
  }).join('');
  return dosPic(`${title}${per ? ` <span class="muted">· ${dosX(per)}</span>` : ''}`, bar + list + (note ? dosTxtItem(note, 'Note') : ''));
}
function dosInIdx(sym) {
  const ix = typeof cvIndex === 'function' ? dosTry(() => cvIndex(), null) : null;
  return !!(ix && sym && ix.has && ix.has(sym));
}
function dosSlotHit(slot, kpis) {                    // is an archetype KPI slot filled by a researched KPI?
  const tok = s => String(s || '').toLowerCase().replace(/[^a-z0-9$/ ]+/g, ' ').split(/\s+/).filter(w => w.length >= 3 && !/^(per|and|the|for|with|from|share|rate|total)$/.test(w));
  const st = tok(slot);
  return st.length > 0 && kpis.some(k => { const kt = tok(k && k.k); return st.filter(w => kt.includes(w)).length >= Math.min(2, st.length); });
}
function dosL02(R, L, t) {
  const a = dosObj(L.auto), h = [];
  h.push(dosKpis([
    dosFin(a.gm) ? dosKpi({ k: 'Gross margin', v: dosPct(a.gm, 1), p: a.gm_p, sub: a.gm_per ? `${a.gm_per}, company filing` : '' }) : '',
    dosFin(a.inc_m) ? dosKpi({ k: 'Incremental margin', v: dosPct(a.inc_m, 0), tip: `What each extra dollar of revenue added to operating profit over the last year${a.inc_basis ? ' (' + a.inc_basis + ')' : ''}` }) : '',
    dosFin(a.capex_int) ? dosKpi({ k: 'Capex intensity', v: dosPct(a.capex_int, 1) + ' of revenue', p: a.capex_int_p }) : '',
    dosFin(a.fcf_m) ? dosKpi({ k: 'FCF margin', v: dosPct(a.fcf_m, 1), p: a.fcf_m_p }) : '',
    dosFin(a.asset_turn) ? dosKpi({ k: 'Asset turn', v: dosXx(a.asset_turn, 2), p: a.asset_turn_p, tip: 'Revenue per dollar of assets' }) : '',
    dosFin(a.roe) ? dosKpi({ k: 'Return on equity', v: dosPct(a.roe, 1) }) : '',
  ]));
  if (dosFin(a.roic) || dosFin(a.wacc)) {
    const sp = dosFin(a.spread) ? a.spread : dosFin(a.roic) && dosFin(a.wacc) ? a.roic - a.wacc : null;
    h.push(dosPic(`Return on capital vs its cost${dosFin(sp) ? ` <span class="${sp >= 0 ? 'dos-up' : 'dos-dn'}">${dosNum(sp, 1, ' pp')}</span>` : ''}`,
      dosBars([{ lab: 'ROIC', v: a.roic, txt: dosPct(a.roic, 1), cls: dosFin(sp) && sp < 0 ? 'dos-f-r' : 'dos-f-g' }], { ref: a.wacc, refLab: `cost of capital (WACC) ${dosPct(a.wacc, 1)}`, max: Math.max(Math.abs(a.roic || 0), a.wacc || 0, 1) * 1.08 }) + dosPStrip(a.spread_p)));
  }
  const kp = dosArr(t('kpis')).filter(k => k && k.k);
  const kpTile = k => {
    const trend = dosArr(k.trend).filter(dosFin), tp = dosArr(k.trend_periods);
    const val = dosFin(k.v) ? dosVal(k.v, k.unit) : k.text ? dosX(dosLabel(k.text, 6)) : '—';
    const sub = [k.period ? dosX(k.period) : '', trend.length > 1 ? dosSpark(trend) : '', k.need ? dosChip('the price needs this', 'o') : ''].filter(Boolean).join(' ');
    const body = [k.text && (dosFin(k.v) || dosLabel(k.text, 6) !== k.text) ? `<p>${dosRich(k.text)}</p>` : '', k.note ? `<p>${dosRich(k.note)}</p>` : '',
      trend.length > 1 ? `<p class="dos-xk">${trend.map((v, i) => `${tp[i] ? dosX(tp[i]) + ' ' : ''}${dosVal(v, k.unit)}`).join(' → ')}</p>` : ''].join('');
    const tile = dosKpi({ k: k.k, v: val, sub, tag: k.tag, src: dosSrcRef(R, k.src) });
    return body ? `<div class="dos-tap dos-kt">${dosTapBtn(tile)}${dosXp(body)}</div>` : tile;
  };
  const [kpS, kpM] = dosSplit(kp);
  if (kp.length) h.push(dosPic(`Unit KPIs <span class="muted">· researched</span>`, `<div class="dos-kpis">${kpS.map(kpTile).join('')}</div>${dosMoreFold(kpM, kpTile, 'dos-kpis')}`));
  const wf = dosArr(t('waterfall')).filter(x => x && dosFin(x.v));
  if (wf.length >= 2) {
    const unit = wf[0].unit || '';
    h.push(dosPic(`One unit, price to profit${unit ? ` <span class="muted">· ${dosX(unit)}</span>` : ''}${t('waterfall_period') ? ` <span class="muted">· ${dosX(t('waterfall_period'))}</span>` : ''}`,
      dosBridge(dosStepsFrom(wf, 'step'), v => dosVal(v, /^\$ per /.test(unit) ? '$ per' + unit.slice(5) : unit)) + wf.filter(x => x.note).map(x => dosTxtItem(x.note, x.step || '')).join('')));
  }
  const wn = t('waterfall_note'); if (wn) h.push(dosTxtItem(wn, 'Unit math'));
  const pb = t('payback_yrs');
  if (dosFin(pb)) h.push(dosPic('Payback', dosBars([{ lab: 'years to earn back', v: pb, txt: dosNum(pb, 1, ' yrs'), cls: pb <= 5 ? 'dos-f-g' : 'dos-f-a' }], { max: Math.max(10, pb * 1.1), ref: 5, refLab: '5 years' })));
  const pn = t('payback_note'); if (pn) h.push(dosTxtItem(pn, 'Payback'));
  const cm = t('cloud_margin'), stance = t('stance');
  if (dosFin(cm) || stance) h.push(dosKpis([dosFin(cm) ? dosKpi({ k: 'Cloud operating margin', v: dosPct(cm, 0) }) : '', stance ? dosKpi({ k: 'Stance', v: dosX(stance) }) : '']));
  if (typeof cm === 'string' && cm) h.push(dosTxtItem(cm, 'Cloud margin'));
  const pr = t('pricing_note'); if (pr) h.push(dosTxtItem(pr, 'Pricing'));
  const lv = t('lab_verdict'); if (lv) h.push(dosTxtItem(lv, 'Lab economics'));
  const om = dosObj(t('op_margin'));
  if (Object.keys(om).length) h.push(dosKpis(Object.entries(om).filter(([, v]) => dosFin(v)).map(([k, v]) => dosKpi({ k: `Operating margin (${k === 'gaap' ? 'GAAP' : k === 'adj' ? 'adjusted' : k})`, v: dosPct(v, 0) }))));
  const plan = t('plan'); if (plan) h.push(dosPlanHtml(R, plan));
  /* the archetype's KPI slots: filled ✓ or not researched yet — so the reader sees which numbers matter here */
  const ar = dosArch(R), slots = dosArr(ar.kpis);
  if (slots.length) {
    const ai = R.arch === 'ai_lab' && dosBtnOn('ai') ? ' <a href="#" class="dos-deep" data-cvsec="ai">AI models tab →</a>' : '';
    h.push(`<div class="dos-slots"><span class="dos-slk">${dosX(ar.label || 'Archetype')} KPIs</span>${slots.map(s => (dosSlotHit(s, kp) ? `<span class="dos-slot dos-slot-on">✓ ${dosX(s)}</span>` : `<span class="dos-slot" data-tip="not researched yet">${dosX(s)}</span>`)).join('')}${ai}</div>`);
  }
  return h.join('');
}
function dosPlanHtml(R, p) {                         // a loss-maker's path to profit: status · burn · runway · plan · milestones · target
  const o = dosObj(p);
  const rows = [['status', 'Status'], ['burn', 'Burn'], ['runway', 'Runway'], ['plan', 'Plan'], ['target', 'Target']].filter(([k]) => o[k]).map(([k, lab]) => dosTxtItem(o[k], lab)).join('');
  const ms = dosArr(o.milestones).filter(x => typeof x === 'string');
  return dosPic(`Path to profit${dosSrcRef(R, o.src)}`, rows + (ms.length ? `<ol class="dos-ms">${ms.map(m => `<li>${dosTxtItem(m)}</li>`).join('')}</ol>` : ''));
}
function dosL03(R, L, t) {
  const a = dosObj(L.auto), h = [];
  const mo = dosObj(t('moat')), pm = dosObj(a.prof_moat);
  const grade = String(mo.grade || pm.w || '').toLowerCase();
  if (grade) {
    const lad = ['none', 'narrow', 'wide'].map(g => `<span class="dos-lad3${g === grade ? ' on' : ''}">${g}</span>`).join('');
    h.push(dosPic(`Moat <span class="muted">· ${mo.grade ? 'researched' : 'business profile'}</span>${dosSrcRef(R, mo.src)}`, `<div class="dos-ladrow">${lad}${dosFin(mo.score) ? `<span class="dos-ss">score ${dosN(mo.score)}/10</span>${dosMeter(mo.score, 10, 5, 'mid-scale')}` : ''}${dosFin(mo.durability_yrs) ? `<span class="dos-ss">holds ~${dosN(mo.durability_yrs)} yrs</span>` : ''}</div>${dosArr(pm.src).length ? `<div class="dos-chips">${dosArr(pm.src).map(s => dosChip(dosX(s), 'n')).join('')}</div>` : ''}`));
    const dims = dosObj(mo.dims);
    if (Object.keys(dims).length) h.push(dosPic('Moat by source <span class="muted">· 0–5</span>', dosBars(Object.entries(dims).filter(([, v]) => dosFin(v)).map(([k, v]) => ({ lab: dosX(({ ip: 'IP', process: 'Process know-how', scale_cost: 'Scale and cost', switching: 'Switching cost', ecosystem: 'Ecosystem', brand_reg: 'Brand and regulation' })[k] || dosHum(k)), v, txt: dosN(v), cls: v >= 4 ? 'dos-f-g' : v >= 3 ? 'dos-f-b' : 'dos-f-n' })), { max: 5 })));
    const ev = dosArr(mo.evidence).filter(x => typeof x === 'string');
    if (ev.length) h.push(dosSub('Evidence', dosCapList(ev, x => dosTxtItem(x, '', 'dos-good'))));
  }
  const rk = [];
  if (Array.isArray(a.gm_rank)) rk.push(`<div class="dos-rk"><span class="dos-bl">Gross margin</span>${dosDots(a.gm_rank[0], a.gm_rank[1])}<b>#${dosX(a.gm_rank[0])} of ${dosX(a.gm_rank[1])}</b></div>`);
  if (Array.isArray(a.roic_rank)) rk.push(`<div class="dos-rk"><span class="dos-bl">ROIC</span>${dosDots(a.roic_rank[0], a.roic_rank[1])}<b>#${dosX(a.roic_rank[0])} of ${dosX(a.roic_rank[1])}</b></div>`);
  if (rk.length) h.push(dosPic('Against its named rivals', rk.join('')));
  if (Array.isArray(a.gm_rng8) && dosFin(a.gm_rng8[0]) && dosFin(a.gm_rng8[1])) {
    const lo = Math.max(0, Math.min(a.gm_rng8[0], a.gm || a.gm_rng8[0]) - 5), hi = Math.max(a.gm_rng8[1], a.gm || 0) + 5, sp = (hi - lo) || 1, X = v => ((v - lo) / sp * 100).toFixed(1);
    h.push(dosPic(`Gross margin over 8 quarters <span class="muted">· price-power proxy${dosFin(a.gm_sd8) ? ` · ±${dosN(a.gm_sd8)} pp` : ''}</span>`, `<div class="dos-rng"><i style="left:${X(a.gm_rng8[0])}%;width:${(X(a.gm_rng8[1]) - X(a.gm_rng8[0])).toFixed(1)}%"></i>${dosFin(a.gm) ? `<b style="left:${X(a.gm)}%" data-tip="${dosX('now ' + dosPct(a.gm, 1))}"></b>` : ''}<span class="dos-rl" style="left:${X(a.gm_rng8[0])}%">${dosPct(a.gm_rng8[0], 1)}</span><span class="dos-rr" style="left:${X(a.gm_rng8[1])}%">${dosPct(a.gm_rng8[1], 1)}</span></div>`));
  }
  if (dosFin(a.rs_sec_3m) || dosFin(a.rs_3m) || dosFin(a.rs_6m)) h.push(dosPic('Relative strength', dosDiv([{ lab: 'vs sector, 3 months', v: a.rs_sec_3m, txt: dosNum(a.rs_sec_3m, 1, ' pp') }, { lab: '3 months', v: a.rs_3m, txt: dosNum(a.rs_3m, 1) }, { lab: '6 months', v: a.rs_6m, txt: dosNum(a.rs_6m, 1) }])));
  const riv = dosArr(a.riv);
  if (riv.length) h.push(dosPic('Named rivals', `<div class="dos-chips">${riv.map(s => (dosInIdx(s) ? `<a href="#" class="dos-chip dos-c-lnk" data-cvgo="${dosX(s)}">${dosX(dosSym(s))}</a>` : dosChip(dosX(dosSym(s)), 'n'))).join('')}</div>`));
  const share = dosArr(t('share')).filter(s => s && dosFin(s.pct));
  for (const s of share) {
    const rows = [{ lab: `<b>${dosX(R.name || R.sym || 'This company')}</b>`, v: s.pct, txt: dosPct(s.pct, 1), cls: 'dos-f-b' }].concat(dosArr(s.rivals).filter(r => r && dosFin(r.pct)).map(r => ({ lab: dosX(r.name || ''), v: r.pct, txt: dosPct(r.pct, 1), cls: 'dos-f-n' })));
    h.push(dosPic(`Share · ${dosX(dosLabel(s.product || '', 10))}${dosSrcRef(R, s.src)}`, dosBars(rows) + (s.product && dosLabel(s.product, 10) !== s.product ? dosTxtItem(s.product, 'Market') : '') + (s.note ? dosTxtItem(s.note, 'Note') : '')));
  }
  const th = dosArr(t('threats'));
  if (th.length) h.push(dosSub('Who is gaining', dosCapList(th, x => (typeof x === 'string' ? dosTxtItem(x, '', 'dos-bad') : x && typeof x === 'object' ? dosTap(`<span class="dos-gl">${dosX(x.who || x.name || dosLabel(x.evidence || '', 8))}</span>${dosSrcRef(R, x.src)}`, x.evidence ? `<p>${dosRich(x.evidence)}</p>` : '', 'dos-grow dos-bad') : ''))));
  const race = dosObj(t('race'));
  if (Object.keys(race).length) {
    const pl = dosArr(race.players).filter(p => p && p.name);
    h.push(dosPic(`The race${race.metric ? ` <span class="muted">· ${dosX(dosLabel(race.metric, 8))}</span>` : ''}`, (pl.length ? `<div class="dos-chips">${pl.map(p => `<span class="dos-chip${p.lead ? ' dos-c-g' : p.sym === R.sym ? ' dos-c-b' : ''}" data-tip="${dosX([p.stage, p.lead ? 'leads' : ''].filter(Boolean).join(' · '))}">${p.lead ? '★ ' : ''}${p.sym && dosInIdx(p.sym) && p.sym !== R.sym ? `<a href="#" data-cvgo="${dosX(p.sym)}">${dosX(p.name)}</a>` : dosX(p.name)}${p.stage ? ` <em>${dosX(p.stage)}</em>` : ''}</span>`).join('')}</div>` : '')
      + [race.arena ? dosTxtItem(race.arena, 'Arena') : '', race.metric && dosLabel(race.metric, 8) !== race.metric ? dosTxtItem(race.metric, 'Scored on') : '', race.verdict ? dosTxtItem(race.verdict, 'Verdict') : ''].join('')));
  }
  const pe = dosObj(t('peers'));
  if (dosArr(pe.rows).length) {
    h.push(dosPic(`Head to head${pe.vs ? ` · vs ${dosX(pe.vs)}` : ''}`, `<div class="dos-h2h">${dosArr(pe.rows).filter(r => r && r.k).map(r => {
      const av = dosFin(r.a) ? r.a : null, bv = dosFin(r.b) ? r.b : null, mx = Math.max(1e-9, Math.abs(av || 0), Math.abs(bv || 0));
      const f = v => (dosFin(v) ? dosVal(v, r.unit === '$bn' ? '$B' : r.unit) : '—');
      return `<div class="dos-h2r"><span class="dos-bl">${dosX(r.k)}</span><span class="dos-h2b"><i class="dos-f-b${r.hi === 'a' ? ' hi' : ''}" style="width:${dosFin(av) ? dosClamp(Math.abs(av) / mx * 100, 0.6, 100).toFixed(1) : 0}%"></i><b>${f(av)}</b></span><span class="dos-h2b"><i class="dos-f-n${r.hi === 'b' ? ' hi' : ''}" style="width:${dosFin(bv) ? dosClamp(Math.abs(bv) / mx * 100, 0.6, 100).toFixed(1) : 0}%"></i><b>${f(bv)}${r.b_tag ? dosTagC(r.b_tag) : ''}</b></span></div>`;
    }).join('')}</div>${pe.note ? dosTxtItem(pe.note, 'Note') : ''}`));
  }
  const pos = t('position'), gap = t('gap');
  if (pos || gap) h.push(dosPic('', (pos ? dosTxtItem(pos, 'Position') : '') + (gap ? dosTxtItem(gap, 'Gap to the leader') : '')));
  return h.join('');
}
function dosGapPairs(text) {                         // "Inventory days 52 vs 27; inventory +195% vs sales +57%" → before→after and growth pairs
  const out = [];
  for (const part of String(text || '').split(';')) {
    const p = part.trim();
    let m = /^(.*?)([+−-]?\d[\d,.]*)(%?)\s+vs\s+([a-z ]*?)\s*([+−-]?\d[\d,.]*)(%?)/i.exec(p);
    if (!m) continue;
    const num = s => parseFloat(String(s).replace(/,/g, '').replace('−', '-'));
    const a = num(m[2]), b = num(m[5]);
    if (!dosFin(a) || !dosFin(b)) continue;
    const lab = m[1].trim().replace(/\s*=$/, ''), other = m[4].trim();
    out.push(other ? { kind: 'growth', a: { lab: lab || 'it', v: a }, b: { lab: other, v: b }, pct: !!(m[3] || m[6]) } : { kind: 'then', lab, now: a, then: b, pct: !!(m[3] || m[6]) });
  }
  return out;
}
function dosL04(R, L, t) {
  const a = dosObj(L.auto), h = [];
  const tests = dosArr(a.tests).filter(x => Array.isArray(x) && x[0]);
  if (tests.length) {
    const v = DOS_GAPV[a.v] || null;
    h.push(dosPic(`The 12 balance-sheet tests${v ? ` ${dosChip(v[0], v[1])}` : ''} <span class="muted">· ${dosN(a.red || 0)} red · ${dosN(a.amber || 0)} amber of ${dosN(a.scored || 0)} scored${a.end ? ` · to ${dosDate(a.end)}` : ''}</span>`,
      `<div class="dos-tests">${tests.map(x => `<span class="dos-tc dos-tc-${['g', 'a', 'r'].includes(x[1]) ? x[1] : 'n'}" data-tip="${dosX(`${DOS_GAPT[x[0]] || x[0]}: ${({ g: 'pass', a: 'watch', r: 'red', n: 'not scored' })[x[1]] || x[1]}${x[2] ? ' — ' + x[2] : ''}`)}">${dosX(DOS_GAPT[x[0]] || x[0])}</span>`).join('')}</div>`));
    const flagged = tests.filter(x => x[1] === 'r' || x[1] === 'a');
    if (flagged.length) h.push(dosSub('Flagged', flagged.map(x => {
      const pairs = dosGapPairs(x[2]);
      const pic = pairs.map(p => (p.kind === 'then'
        ? dosBars([{ lab: 'before', v: p.then, txt: p.pct ? dosPct(p.then, 1) : dosN(p.then), cls: 'dos-f-n' }, { lab: 'now', v: p.now, txt: p.pct ? dosPct(p.now, 1) : dosN(p.now), cls: x[1] === 'r' ? 'dos-f-r' : 'dos-f-a' }])
        : dosDiv([{ lab: dosX(p.a.lab), v: p.a.v, txt: dosPct(p.a.v, 0, true), cls: x[1] === 'r' ? 'dos-f-r' : 'dos-f-a' }, { lab: dosX(p.b.lab), v: p.b.v, txt: dosPct(p.b.v, 0, true), cls: 'dos-f-n' }]))).join('');
      return dosTap(`<span class="dos-tc dos-tc-${x[1]}">${dosX(DOS_GAPT[x[0]] || x[0])}</span><span class="dos-gl">${dosX(dosLabel(x[2] || '', 8))}</span>`, pic + (x[2] ? `<p>${dosRich(x[2])}</p>` : ''), 'dos-grow');
    }).join('')));
  }
  h.push(dosKpis([
    dosFin(a.accruals) ? dosKpi({ k: 'Accruals', v: dosPct(a.accruals, 1) + ' of assets', p: a.accruals_p, tip: 'Profit not backed by cash, as a share of assets' }) : '',
    dosFin(a.dso) ? dosKpi({ k: 'Receivable days', v: dosN(a.dso) + ' d', p: a.dso_p }) : '',
    dosFin(a.dio) ? dosKpi({ k: 'Inventory days', v: dosN(a.dio) + ' d', p: a.dio_p }) : '',
    dosFin(a.gw_pct) ? dosKpi({ k: 'Goodwill', v: dosPct(a.gw_pct, 1) + ' of assets', p: a.gw_pct_p }) : '',
  ]));
  const notes = dosArr(t('notes')).filter(n => n && typeof n === 'object');
  if (notes.length) h.push(dosSub('What the filings say', dosCapList(notes, n => {
    const lab = DOS_GAPT[n.test] || dosHum(n.test || 'note');
    const tone = n.r === 'r' || n.sev >= 3 ? 'r' : n.r === 'a' || n.sev === 2 ? 'a' : 'n';
    const body = [n.cause ? `<p>${dosRich(n.cause)}</p>` : '', n.mgmt_says ? `<p><span class="dos-xk">Management says</span> ${dosRich(n.mgmt_says)}</p>` : '',
      n.fixable ? `<p><span class="dos-xk">Fixable?</span> ${dosRich(n.fixable)}</p>` : '', n.note ? `<p>${dosRich(n.note)}</p>` : ''].join('');
    return dosTap(`<span class="dos-tc dos-tc-${tone}">${dosX(lab)}</span><span class="dos-gl">${dosX(dosLabel(n.cause || n.note || '', 8))}</span>${dosFin(n.validity) ? `<span class="dos-ss">validity ${dosN(n.validity)}/3</span>` : ''}${dosSrcRef(R, n.src)}`, body, 'dos-grow');
  })));
  return h.join('');
}
function dosL05(R, L, t) {
  const a = dosObj(L.auto), h = [], wf = dosObj(a.wf);
  if (dosFin(wf.ni) && dosFin(wf.ocf)) {
    const st = [{ lab: 'Net income', v: wf.ni, kind: 'start' }];
    if (dosFin(wf.da)) st.push({ lab: 'Depreciation & amortisation', v: wf.da, kind: 'step' });
    if (dosFin(wf.wc)) st.push({ lab: 'Working capital and other', v: wf.wc, kind: 'step' });
    if (!dosFin(wf.da) && !dosFin(wf.wc) && dosFin(wf.nc)) st.push({ lab: 'Non-cash items and working capital', v: wf.nc, kind: 'step' });
    st.push({ lab: 'Operating cash', v: wf.ocf, kind: 'total' });
    if (dosFin(wf.capex)) st.push({ lab: 'Capex', v: wf.capex, kind: 'step' });
    if (dosFin(wf.fcf)) st.push({ lab: 'Free cash flow', v: wf.fcf, kind: 'total' });
    if (dosFin(wf.sbc)) st.push({ lab: 'Stock comp', v: wf.sbc, kind: 'step' });
    if (dosFin(wf.fcf_sbc)) st.push({ lab: 'FCF after stock comp', v: wf.fcf_sbc, kind: 'total' });
    h.push(dosPic(`Profit → cash <span class="muted">· ${dosX(a.per || R.per || '')}</span>`, dosBridge(st, dosUsd)));
  }
  h.push(dosKpis([
    dosFin(a.ocf_ebitda) ? dosKpi({ k: 'Operating cash ÷ EBITDA', v: dosXx(a.ocf_ebitda, 2), p: a.ocf_ebitda_p }) : '',
    dosFin(a.fcf_ni) ? dosKpi({ k: 'FCF ÷ net income', v: dosXx(a.fcf_ni, 2), tone: a.fcf_ni < 0.6 ? 'a' : '' }) : '',
    dosFin(a.sbc_rev) ? dosKpi({ k: 'Stock comp', v: dosPct(a.sbc_rev, 1) + ' of revenue', p: a.sbc_rev_p }) : '',
    dosFin(a.fcf_sbc_y) ? dosKpi({ k: 'FCF after stock comp, yield', v: dosPct(a.fcf_sbc_y, 1), p: a.fcf_sbc_y_p }) : '',
  ]));
  const cq = dosArr(a.capex_q).filter(dosFin);
  if (cq.length >= 2) {
    const mx = Math.max(1e-9, ...cq.map(Math.abs));
    h.push(dosPic(`Capex by quarter <span class="muted">· ${cq.length} quarters to ${dosX(a.capex_q_end || '')}</span>`, `<div class="dos-mw dos-cols"><div class="dos-mwp">${cq.map(v => `<div class="dos-mwc" style="--h:${dosClamp(Math.abs(v) / mx * 100, 2, 100).toFixed(0)}%"><b>${dosUsd(v)}</b><i></i></div>`).join('')}</div><div class="dos-mwx">${cq.map((v, i) => `<span>${i === cq.length - 1 ? 'latest' : `q−${cq.length - 1 - i}`}</span>`).join('')}</div></div>`));
  }
  const fl = dosArr(t('flow')).filter(x => x && dosFin(x.v));
  if (fl.length >= 2) h.push(dosPic(`Profit → cash <span class="muted">· researched${fl[0].unit ? ' · ' + dosX(fl[0].unit) : ''}</span>${dosSrcRef(R, fl[0].src)}`, dosBridge(dosStepsFrom(fl, 'step'), v => dosVal(v, fl[0].unit || '$M')) + fl.filter(x => x.note).map(x => dosTxtItem(x.note, x.step || '')).join('')));
  const cs = dosObj(t('capex_split'));
  if (dosFin(cs.maint) || dosFin(cs.growth)) {
    const tot = (cs.maint || 0) + (cs.growth || 0) || 1;
    h.push(dosPic(`Capex: keep vs grow <span class="muted">${cs.period ? '· ' + dosX(cs.period) : ''}</span>${dosTagC(cs.tag)}${dosSrcRef(R, cs.src)}`, `<div class="dos-mix"><i style="width:${((cs.maint || 0) / tot * 100).toFixed(1)}%;background:var(--seg-mkt)" data-tip="maintenance"></i><i style="width:${((cs.growth || 0) / tot * 100).toFixed(1)}%;background:var(--accent)" data-tip="growth"></i></div><p class="dos-legend"><i style="background:var(--seg-mkt)"></i>maintenance ${dosVal(cs.maint, cs.unit || '$M')} <i style="background:var(--accent)"></i>growth ${dosVal(cs.growth, cs.unit || '$M')}</p>${cs.note ? dosTxtItem(cs.note, 'How split') : ''}`));
  }
  const cap = dosArr(t('capitalised')).filter(x => x && typeof x === 'object');
  if (cap.length) h.push(dosSub('Capitalised costs', cap.map(x => dosTap(`<span class="dos-gl">${dosX(x.kind || x.what || 'item')}</span>${dosFin(x.amount) ? `<b class="dos-gv">${dosVal(x.amount, x.unit || '$M')}</b>` : ''}${dosSrcRef(R, x.src)}`, x.note ? `<p>${dosRich(x.note)}</p>` : '', 'dos-grow')).join('')));
  const oo = dosArr(t('oneoffs')).filter(x => x && typeof x === 'object');
  if (oo.length) h.push(dosSub('One-offs', oo.map(x => dosTap(`<span class="dos-gl">${dosX(dosLabel(x.what || x.kind || 'item', 8))}</span>${dosFin(x.amount) ? `<b class="dos-gv">${dosVal(x.amount, x.unit || '$M')}</b>` : ''}${x.period ? `<span class="dos-ss">${dosX(x.period)}</span>` : ''}${dosSrcRef(R, x.src)}`, [x.what && dosLabel(x.what, 8) !== x.what ? `<p>${dosRich(x.what)}</p>` : '', x.note ? `<p>${dosRich(x.note)}</p>` : ''].join(''), 'dos-grow')).join('')));
  return h.join('');
}
const DOS_RT = ['AAA', 'AA', 'A', 'BBB', 'BB', 'B', 'CCC', 'CC/C/D'];
function dosRtBand(r) {                              // 'BBB+' / 'Baa2' → its letter band index (0 = AAA)
  const s = String(r || '').trim();
  if (!s) return -1;
  const mo = { Aaa: 0, Aa: 1, A: 2, Baa: 3, Ba: 4, B: 5, Caa: 6, Ca: 7, C: 7 };
  let m = /^(Aaa|Aa|Baa|Ba|Caa|Ca|A|B|C)[1-3]?$/.exec(s);
  if (m) return mo[m[1]];
  m = /^(AAA|AA|A|BBB|BB|B|CCC|CC|C|D)[+-]?/.exec(s.toUpperCase());
  if (m) return Math.min(7, ['AAA', 'AA', 'A', 'BBB', 'BB', 'B', 'CCC'].indexOf(m[1]) >= 0 ? ['AAA', 'AA', 'A', 'BBB', 'BB', 'B', 'CCC'].indexOf(m[1]) : 7);
  return -1;
}
function dosL06(R, L, t) {
  const a = dosObj(L.auto), h = [], a5 = dosA(R, 'L05');
  h.push(dosKpis([
    dosFin(a.cash) ? dosKpi({ k: 'Cash', v: dosUsd(a.cash) }) : '',
    dosFin(a.debt) ? dosKpi({ k: 'Total debt', v: dosUsd(a.debt) }) : '',
    dosFin(a.nd) ? dosKpi({ k: a.nd < 0 ? 'Net cash' : 'Net debt', v: dosUsd(Math.abs(a.nd)), sub: dosFin(a.nd_ebitda) ? `${dosXx(a.nd_ebitda, 1)} EBITDA` : '', tone: dosFin(a.nd_ebitda) && a.nd_ebitda > 3 ? 'r' : '' }) : '',
    dosFin(a.int_cover) ? dosKpi({ k: 'Interest cover', v: dosXx(a.int_cover, 1), tip: a.int_basis ? 'Interest: ' + a.int_basis : '', tone: a.int_cover < 2 ? 'r' : '' }) : '',
    dosFin(a.debt_raised_pct) ? dosKpi({ k: 'New debt, last year', v: dosPct(a.debt_raised_pct, 1) + ' of revenue' }) : '',
  ]));
  const mat = dosArr(a.mat).filter(x => Array.isArray(x) && dosFin(x[1]));
  if (mat.length) {
    const fcf = dosFin(a5.fcf) ? a5.fcf : null;
    const refs = [];
    if (dosFin(a.cash) && a.cash > 0) refs.push({ v: a.cash, lab: `cash ${dosUsd(a.cash)}`, cls: 'dos-mwl' });
    if (dosFin(a.cash) && dosFin(fcf) && fcf > 0) refs.push({ v: a.cash + fcf, lab: `cash + a year of FCF ${dosUsd(a.cash + fcf)}`, cls: 'dos-mwl dos-mwl2' });
    const mx = Math.max(1e-9, ...mat.map(x => x[1]), ...refs.map(r => r.v)) * 1.08;
    h.push(dosPic(`Maturity wall vs cash <span class="muted">· ${dosX(a.mat_basis || '')}${dosFin(a.due24) ? ` · ${dosUsd(a.due24)} due in 24 months` : dosFin(a.due12) ? ` · ${dosUsd(a.due12)} due in 12 months` : ''}</span>`,
      `<div class="dos-mw"><div class="dos-mwp">${refs.map(r => `<em class="${r.cls}" style="bottom:${(r.v / mx * 100).toFixed(1)}%"><span>${r.lab}</span></em>`).join('')}${mat.map(x => `<div class="dos-mwc" style="--h:${dosClamp(x[1] / mx * 100, x[1] > 0 ? 1.5 : 0, 100).toFixed(1)}%"><b>${x[1] > 0 ? dosUsd(x[1]) : '—'}</b><i></i></div>`).join('')}</div><div class="dos-mwx">${mat.map(x => `<span>${dosX(x[0])}</span>`).join('')}</div></div>`));
  }
  const rt = dosObj(a.rating);
  if (Object.keys(rt).length) {
    const off = dosRtBand(rt.official || rt.snp || rt.fitch || rt.moodys), imp = dosRtBand(rt.implied);
    const last = dosObj(rt.last);
    h.push(dosPic(`Credit rating${dosFin(rt.n_bonds) ? ` <span class="muted">· ${dosN(rt.n_bonds)} bonds on file</span>` : ''}`,
      `<div class="dos-rt">${DOS_RT.map((b, i) => `<span class="dos-rtc${i === off ? ' on' : ''}${i === imp ? ' imp' : ''}${i === 3 ? ' ig' : ''}">${b}</span>`).join('')}</div><div class="dos-chips">${[['S&P', rt.snp], ['Moody’s', rt.moodys], ['Fitch', rt.fitch]].filter(x => x[1]).map(x => dosChip(`${x[0]} ${dosX(x[1])}`, 'b')).join('')}${rt.implied ? dosChip(`market-implied ${dosX(rt.implied)}${dosFin(rt.gap) && rt.gap ? ` (${rt.gap > 0 ? rt.gap + ' notch' + (rt.gap > 1 ? 'es' : '') + ' lower' : -rt.gap + ' higher'})` : ''}`, 'o') : ''}${last.dir ? dosChip(`${last.dir === 'up' ? '▲ upgraded' : '▼ cut'} ${dosX(last.from || '')} → ${dosX(last.to || '')}${last.date ? ' · ' + dosDate(last.date) : ''}`, last.dir === 'up' ? 'g' : 'r') : ''}</div><p class="dos-legend"><i class="dos-lg-on"></i>official rating <i class="dos-lg-imp"></i>bond market’s implied rating · the line after BBB is investment grade</p>`));
  }
  if (dosFin(a.runway_m) || dosFin(a.burn)) h.push(dosPic('Cash runway', dosBars([{ lab: 'months of cash at the current burn', v: a.runway_m, txt: dosNum(a.runway_m, 0, ' months'), cls: a.runway_m < 12 ? 'dos-f-r' : a.runway_m < 24 ? 'dos-f-a' : 'dos-f-g' }], { max: Math.max(36, (a.runway_m || 0) * 1.05), ref: 12, refLab: '12 months' }) + (dosFin(a.burn) ? `<p class="dos-legend">burn ${dosUsd(a.burn)} a year</p>` : '')));
  const pos = dosObj(t('position'));
  if (Object.keys(pos).length) h.push(dosGenObj(R, 'balance sheet (researched)', pos, 1));
  const ratings = dosObj(t('ratings'));
  if (ratings.text) h.push(dosTap(`<span class="dos-xk">Ratings</span><span class="dos-tl">${dosX(ratings.text)}</span>${ratings.as_of ? `<span class="dos-ss">${dosDate(ratings.as_of)}</span>` : ''}${dosSrcRef(R, ratings.src)}`, '', 'dos-ti'));
  const fac = dosArr(t('facilities')).filter(f => f && f.name);
  if (fac.length) {
    const mx = Math.max(1e-9, ...fac.map(f => Math.max(f.size || 0, f.drawn || 0)));
    h.push(dosPic(`Facilities <span class="muted">· drawn (solid) and undrawn (light)</span>`, dosCapList(fac, f => {
      const size = dosFin(f.size) ? f.size : dosFin(f.drawn) ? f.drawn : null, dr = dosFin(f.drawn) ? f.drawn : null;
      const und = dosFin(f.undrawn) ? f.undrawn : dosFin(size) && dosFin(dr) ? Math.max(0, size - dr) : null;
      const bar = `<span class="dos-fac"><i class="dos-f-b" style="width:${dosFin(dr) ? dosClamp(dr / mx * 100, 0, 100).toFixed(1) : 0}%"></i><i class="dos-fac-u" style="width:${dosFin(und) ? dosClamp(und / mx * 100, 0, 100).toFixed(1) : 0}%"></i></span>`;
      const body = [`<p>${dosRich(f.name)}</p>`, f.rate ? `<p><span class="dos-xk">Rate</span> ${dosRich(f.rate)}</p>` : '', f.maturity ? `<p><span class="dos-xk">Matures</span> ${dosDate(f.maturity)}</p>` : '',
        [f.type ? dosHum(f.type) : '', f.status, f.recourse, f.secured === true ? 'secured' : f.secured === false ? 'unsecured' : '', f.backing ? 'backed by ' + f.backing : '', f.ccy && f.ccy !== 'USD' ? f.ccy : ''].filter(Boolean).length ? `<p class="dos-xk">${dosX([f.type ? dosHum(f.type) : '', f.status, f.recourse, f.secured === true ? 'secured' : f.secured === false ? 'unsecured' : '', f.backing ? 'backed by ' + f.backing : '', f.ccy && f.ccy !== 'USD' ? f.ccy : ''].filter(Boolean).join(' · '))}</p>` : ''].join('');
      return dosTap(`<span class="dos-gl">${dosX(dosLabel(f.name, 7))}</span>${bar}<b class="dos-gv">${dosFin(dr) ? dosUsd(dr) : '—'}${dosFin(size) && size !== dr ? ` / ${dosUsd(size)}` : ''}</b>${f.maturity ? `<span class="dos-ss">${dosDate(f.maturity)}</span>` : ''}${dosSrcRef(R, f.src)}`, body, 'dos-grow');
    })));
  }
  const obs = dosArr(t('off_bs')).filter(x => x && typeof x === 'object');
  if (obs.length) h.push(dosPic('Off the balance sheet', dosCapList(obs, x => dosTap(`<span class="dos-gl">${dosX(dosHum(x.kind || 'item'))}</span>${dosFin(x.amount) ? `<b class="dos-gv">${dosVal(x.amount, x.unit || '$M')}</b>` : ''}${dosSrcRef(R, x.src)}`, x.note ? `<p>${dosRich(x.note)}</p>` : '', 'dos-grow'))));
  const cov = dosArr(t('covenants'));
  if (cov.length) h.push(dosSub('Covenants', dosCapList(cov, c => (typeof c === 'string' ? dosTxtItem(c) : c && typeof c === 'object' ? dosTxtItem(c.what || c.note || '', '', '') + dosSrcRef(R, c.src) : ''))));
  const claims = dosArr(t('claims')).filter(c => c && c.claim);
  if (claims.length) h.push(dosSub('Claims checked', dosCapList(claims, c => dosTap(`<span class="dos-gl">${dosX(dosLabel(c.claim, 10))}</span>`, `<p><span class="dos-xk">Claim</span> ${dosRich(c.claim)}</p>${c.finding ? `<p><span class="dos-xk">Finding</span> ${dosRich(c.finding)}</p>` : ''}`, 'dos-grow'))));
  const facts = dosObj(t('facts'));
  if (Object.keys(facts).length) h.push(dosGenObj(R, 'facts on file', facts, 1));
  const sm = t('summary'), ln = t('liquidity_note');
  if (sm || ln) h.push(dosPic('', (sm ? dosTxtItem(sm, 'Debt ledger') : '') + (ln ? dosTxtItem(ln, 'Liquidity') : '')));
  const open = dosArr(t('open')).filter(x => typeof x === 'string');
  if (open.length) h.push(dosSub('Open questions', dosCapList(open, x => dosTxtItem(x))));
  return h.join('');
}
function dosYear(s) { const m = /^(\d{4})/.exec(String(s == null ? '' : s)); return m ? +m[1] : null; }
const DOS_CMT_CLS = { cont: 'only if called, not added', opt: 'optional, not added', plan: 'planned, not added', part: 'part of another line, not added', fin: 'lenders’ promise, not added', old: 'older figure, not added' };
const dosIsPlan = x => x.kind === 'capex_plan' || x.kind === 'target';      // what it means to spend, not what it owes
function dosCmtTip(x) { return [x.note, x.src ? `Source: ${x.src}` : '', x.as_of ? `As of ${x.as_of}` : ''].filter(Boolean).join(' · '); }
function dosL07(R, L, t) {
  const a = dosObj(L.auto), h = [];
  const to = dosArr(a.to).filter(x => x && dosFin(x.amt)), by = dosArr(a.by).filter(x => x && dosFin(x.amt));
  const led = dosArr(t('ledger')).filter(x => x && typeof x === 'object');
  /* the header carries the newest date; a figure over a quarter's end older says its own */
  const newest = [...to, ...by].map(x => String(x.as_of || '')).sort().pop();
  const at = x => (newest && x.as_of && Date.parse(newest) - Date.parse(x.as_of) > 20 * 864e5 ? ` <span class="muted">· ${dosDate(String(x.as_of).slice(0, 7))}</span>` : '');
  const cls = x => at(x) + (DOS_CMT_CLS[x.cls] ? ` <span class="muted">· ${DOS_CMT_CLS[x.cls]}</span>` : '');
  /* a researched ledger knows more than the standard tags: never headline the smaller total above it */
  const fuller = led.some(x => /^lane|^case$/.test(String(x._m || '')) && !dosIsPlan(x) && dosFin(x.amount_usd));
  if (fuller && (dosFin(a.t_by) || dosFin(a.t_to))) h.push(`<p class="dos-legend">Filing tags alone show ${dosFin(a.t_by) ? `${dosUsd(a.t_by)} owed by it` : ''}${dosFin(a.t_by) && dosFin(a.t_to) ? ' and ' : ''}${dosFin(a.t_to) ? `${dosUsd(a.t_to)} owed to it` : ''}. The research below is fuller.</p>`);
  else if (dosFin(a.t_by) || dosFin(a.t_to)) h.push(dosKpis([
    dosFin(a.t_by) ? dosKpi({ k: 'It owes', v: dosUsd(a.t_by), sub: dosFin(a.by12) && a.by12 > 0 ? `${dosUsd(a.by12)} dated within 12 months` : '' }) : '',
    dosFin(a.t_to) ? dosKpi({ k: 'Owed to it', v: dosUsd(a.t_to), sub: dosFin(a.t_by) && a.t_by > 0 ? `${dosXx(a.t_to / a.t_by, 2)} of what it owes` : '' }) : '',
  ]));
  /* both directions: what is owed TO it (right, green) against what it owes (left, amber) */
  const rows = [];
  for (const x of to) {
    if (dosFin(x.n12_pct)) {
      rows.push({ lab: `${dosX(x.label || 'RPO')} · next 12 months${cls(x)}`, to: x.amt * x.n12_pct / 100, tip: dosCmtTip(x) });
      rows.push({ lab: `${dosX(x.label || 'RPO')} · later${cls(x)}`, to: x.amt * (100 - x.n12_pct) / 100, tip: dosCmtTip(x) });
    } else rows.push({ lab: dosX(x.label || dosHum(x.kind)) + cls(x), to: x.amt, tip: dosCmtTip(x) });
  }
  for (const x of by) rows.push({ lab: dosX(x.label || dosHum(x.kind)) + cls(x), by: x.amt, tip: dosCmtTip(x) });
  if (rows.length) h.push(dosPic(`Owed by it ↔ owed to it <span class="muted">· filings${newest ? ' · ' + dosDate(newest) : ''}</span>`, dosTwo(rows) + (to.some(x => dosFin(x.x_rev) && x.cls !== 'old') ? `<p class="dos-legend">RPO = ${dosXx(to.find(x => dosFin(x.x_rev)).x_rev, 2)} a year of revenue</p>` : '')));
  /* when it falls due: every firm amount the filings date (debt, leases, purchases against backlog, rent) */
  const wall = dosArr(a.wall).filter(x => Array.isArray(x) && (dosFin(x[1]) || dosFin(x[2])));
  if (wall.length >= 2) h.push(dosPic('When it falls due <span class="muted">· firm amounts, from the latest filings; the rest carries no date</span>', dosTwo(wall.map(x => ({ lab: dosX(x[0]), by: dosFin(x[1]) && x[1] > 0 ? x[1] : null, to: dosFin(x[2]) && x[2] > 0 ? x[2] : null })))));
  /* by year: the compute book (by), and ledger items with a start or end year */
  const cb = dosObj(t('compute_book'));
  const yr = {};
  const add = (y, k, v) => { if (!y || !dosFin(v)) return; yr[y] = yr[y] || { by: 0, to: 0, ex: 0 }; yr[y][k] += v; };
  if (dosArr(cb.years).length && dosArr(cb.total).length) cb.years.forEach((y, i) => { add(y, 'by', cb.total[i]); add(y, 'ex', dosArr(cb.exitable)[i]); });
  else for (const x of led) if (!dosIsPlan(x) && x.dir !== 'na' && dosFin(x.amount_usd)) add(dosYear(x.end) || dosYear(x.start), x.dir === 'to' ? 'to' : 'by', x.amount_usd);
  const ys = Object.keys(yr).map(Number).sort((p, q) => p - q);
  if (ys.length >= 2 || (ys.length && dosArr(cb.years).length)) {
    h.push(dosPic(`By year <span class="muted">· ${dosArr(cb.years).length ? 'the compute book: what it must pay each year, the part it can exit hatched' : 'signed amounts by start or end year'}</span>${dosSrcRef(R, cb.src)}`, dosTwo(ys.map(y => ({ lab: String(y), by: yr[y].by || null, to: yr[y].to || null, ex: yr[y].ex || null })))));
  }
  if (dosArr(cb.rows).length) h.push(dosSub('In the compute book', dosCapList(dosArr(cb.rows).filter(r => r && r.k), r => dosTap(`<span class="dos-gl">${dosX(dosLabel(r.k, 8))}</span>${dosSpark(r.v, 48, 14)}<b class="dos-gv">${dosUsd(dosArr(r.v).filter(dosFin).reduce((s, v) => s + v, 0))}</b>${r.exit ? dosChip('can exit', 'g') : ''}${dosTagC(r.tag)}`, [dosLabel(r.k, 8) !== r.k ? `<p>${dosRich(r.k)}</p>` : '', `<p class="dos-xk">${dosArr(cb.years).map((y, i) => `${y} ${dosUsd(dosArr(r.v)[i])}`).join(' · ')}</p>`, r.note ? `<p>${dosRich(r.note)}</p>` : ''].join(''), 'dos-grow')) + (cb.method ? dosTxtItem(cb.method, 'Method') : '')));
  const cm = dosObj(t('commit'));
  if (dosFin(cm.total)) {
    const bk = dosArr(cm.buckets).filter(b => b && dosFin(b.v));
    h.push(dosPic(`Commitments it has signed <span class="muted">· ${dosUsd(cm.total)}${dosFin(cm.terminable) ? ` · ${dosUsd(cm.terminable)} terminable` : ''}${dosFin(cm.next12) ? ` · ${dosUsd(cm.next12)} due in 12 months` : ''}</span>${dosSrcRef(R, cm.src)}`,
      `<div class="dos-mix">${bk.map((b, i) => `<i style="width:${dosClamp(b.v / cm.total * 100, 0.5, 100).toFixed(1)}%;background:${DOS_CAT[i % DOS_CAT.length]}" data-tip="${dosX(`${b.k}: ${dosUsd(b.v)}`)}"></i>`).join('')}</div>${bk.map((b, i) => dosTap(`<span class="dos-sw" style="background:${DOS_CAT[i % DOS_CAT.length]}"></span><span class="dos-gl">${dosX(b.k)}</span><b class="dos-gv">${dosUsd(b.v)}</b>${dosTagC(b.tag)}`, b.note ? `<p>${dosRich(b.note)}</p>` : '', 'dos-grow')).join('')}${dosArr(cm.unfixed).filter(dosFin).length === 2 ? `<p class="dos-legend">plus ${dosUsd(cm.unfixed[0])}–${dosUsd(cm.unfixed[1])} with no fixed dollar amount</p>` : ''}`));
  }
  if (led.length) {
    const amt = x => (dosFin(x.amount_usd) ? x.amount_usd : null);
    const mx = Math.max(1e-9, ...led.map(x => Math.abs(amt(x) || 0)));
    const one = x => {
      const v = amt(x), who = x.counterparty || x.what || dosHum(x.kind);
      const yrs = [x.start, x.end].filter(Boolean).map(s => dosDate(s)).join(' → ');
      const body = [who && dosLabel(who, 6) !== who ? `<p>${dosRich(who)}</p>` : '', x.what && x.counterparty ? `<p>${dosRich(x.what)}</p>` : '', x.note ? `<p>${dosRich(x.note)}</p>` : '', x.value ? `<p><span class="dos-xk">Value</span> ${dosRich(x.value)}</p>` : '',
        x.cpty_credit ? `<p><span class="dos-xk">Their credit</span> ${dosRich(x.cpty_credit)}</p>` : '', x.cancel ? `<p><span class="dos-xk">Exit</span> ${dosRich(x.cancel)}</p>` : '', x.delivered ? `<p><span class="dos-xk">Delivered</span> ${dosRich(String(x.delivered))}</p>` : '',
        dosFin(x.lo) && dosFin(x.hi) ? `<p><span class="dos-xk">Range</span> ${dosUsd(x.lo)}–${dosUsd(x.hi)}</p>` : '', dosFin(x.max_usd) ? `<p><span class="dos-xk">Up to</span> ${dosUsd(x.max_usd)}</p>` : '', x.status && x.status.length > 14 ? `<p><span class="dos-xk">Status</span> ${dosRich(x.status)}</p>` : ''].join('');
      return dosTap(`<span class="dos-gl">${x.ticker && dosInIdx(x.ticker) ? `<a href="#" data-cvgo="${dosX(x.ticker)}">${dosX(dosLabel(who, 6))}</a>` : dosX(dosLabel(who, 6))}</span><span class="dos-gb"><i class="${x.dir === 'to' ? 'dos-f-g' : 'dos-f-a'}" style="width:${dosFin(v) ? dosClamp(Math.abs(v) / mx * 100, 0.6, 100).toFixed(1) : 0}%"></i></span><b class="dos-gv">${dosFin(v) ? dosUsd(v) : '—'}</b>${yrs ? `<span class="dos-ss">${yrs}</span>` : ''}${x.status && x.status.length <= 14 ? dosChip(dosX(x.status), x.status === 'signed' ? 'g' : 'n') : ''}${dosTagC(x.tag)}${dosSrcRef(R, x.src)}`, body, 'dos-grow');
    };
    const lt = led.filter(x => x.dir === 'to' && !dosIsPlan(x)), lb = led.filter(x => x.dir === 'by' && !dosIsPlan(x));
    const lp = led.filter(dosIsPlan), ln = led.filter(x => x.dir !== 'to' && x.dir !== 'by' && !dosIsPlan(x));
    if (lt.length) h.push(dosSub(`Owed to it · ${lt.length}`, dosCapList(lt, one)));
    if (lb.length) h.push(dosSub(`Owed by it · ${lb.length}`, dosCapList(lb, one)));
    if (lp.length) h.push(dosSub(`Plans and targets, not owed yet · ${lp.length}`, dosCapList(lp, one)));
    if (ln.length) h.push(dosSub(`Deals named in its reports, direction not stated · ${ln.length}`, dosCapList(ln, one)));
    const tot = lt.reduce((s, x) => s + (amt(x) || 0), 0);
    if (lt.length >= 2 && tot > 0) {
      const byc = {};
      for (const x of lt) if (amt(x)) { const k = x.counterparty || x.what || 'other'; byc[k] = (byc[k] || 0) + amt(x); }
      const cs = Object.entries(byc).sort((p, q) => q[1] - p[1]).slice(0, 6);
      h.push(dosPic('Who owes it, share of the total', dosBars(cs.map(([k, v]) => ({ lab: dosX(dosLabel(k, 6)), v: v / tot * 100, txt: dosPct(v / tot * 100, 0), cls: v / tot >= 0.25 ? 'dos-f-r' : 'dos-f-b', tip: k })), { max: 100, ref: 25, refLab: '25%: the concentration flag' })));
    }
  }
  const tu = t('total_usd'), ms = t('measure'), ln = t('ledger_note');
  if (dosFin(tu) || ms || ln) h.push(dosPic('', (dosFin(tu) ? dosKpis([dosKpi({ k: 'Backlog ledger total', v: dosUsd(tu) })]) : '') + (ms ? dosTxtItem(ms, 'Measure') : '') + (ln ? dosTxtItem(ln, 'Ledger') : '')));
  for (const key of ['backlog', 'rpo']) {
    const bk = dosObj(t(key));
    if (!dosFin(bk.v)) continue;
    const tr = dosArr(bk.trend).filter(dosFin), tp = dosArr(bk.trend_periods);
    h.push(dosPic(`${dosX(bk.k || dosHum(key))} <span class="muted">${bk.period ? '· ' + dosX(bk.period) : ''}</span>${dosTagC(bk.tag)}${dosSrcRef(R, bk.src)}`,
      dosKpis([dosKpi({ k: bk.k || dosHum(key), v: dosVal(bk.v, bk.unit), sub: dosFin(bk.prior) ? `was ${dosVal(bk.prior, bk.unit)}` : tr.length > 1 ? dosSpark(tr) : '' }), dosFin(bk.within_12m) ? dosKpi({ k: 'Within 12 months', v: dosPct(bk.within_12m <= 1 ? bk.within_12m * 100 : bk.within_12m, 0) }) : ''])
      + (tr.length > 1 ? `<p class="dos-legend">${tr.map((v, i) => `${tp[i] ? dosX(tp[i]) + ' ' : ''}${dosVal(v, bk.unit)}`).join(' → ')}</p>` : '')
      + [bk.read ? dosTxtItem(bk.read, 'Read') : '', bk.concentration ? dosTxtItem(bk.concentration, 'Concentration') : '', bk.note ? dosTxtItem(bk.note, 'Note') : ''].join('')));
  }
  const ct = t('customers_text'); if (ct) h.push(dosTxtItem(ct, 'Customers'));
  const mm = dosArr(t('mismatch'));
  if (mm.length) h.push(dosSub('Funding mismatches', dosCapList(mm, x => (typeof x === 'string' ? dosTxtItem(x, '', 'dos-bad') : x ? dosTap(`<span class="dos-gl">${dosX(dosLabel(x.what || '', 7))}</span>${dosTagC(x.tag)}${dosSrcRef(R, x.src)}`, x.what && dosLabel(x.what, 7) !== x.what ? `<p>${dosRich(x.what)}</p>` : '', 'dos-grow dos-bad') : ''))));
  const ex = dosArr(t('exits')).filter(x => x && (x.k || x.what));
  if (ex.length) h.push(dosSub('Where it can walk away', dosRail(R, ex.map(x => ({ date: x.d || x.date, what: x.k || x.what, v: dosFin(x.v) ? dosVal(x.v, '$B') : '' })))));
  return h.join('');
}
function dosTwo(rows) {                              // two-sided bars: owed BY it to the left, owed TO it to the right
  const rr = rows.filter(r => dosFin(r.by) || dosFin(r.to));
  if (!rr.length) return '';
  const mx = Math.max(1e-9, ...rr.map(r => Math.max(Math.abs(r.by || 0), Math.abs(r.to || 0))));
  return `<div class="dos-two2"><div class="dos-t2h"><span>owed by it</span><span></span><span>owed to it</span></div>${rr.map(r => `<div class="dos-t2r"${r.tip ? ` data-tip="${dosX(r.tip)}"` : ''}><span class="dos-t2l">${dosFin(r.by) ? `<b>${dosUsd(r.by)}</b><i class="dos-f-a" style="--w:${dosClamp(Math.abs(r.by) / mx, 0, 1).toFixed(4)}">${dosFin(r.ex) && r.ex > 0 ? `<em class="dos-t2x" style="width:${dosClamp(r.ex / Math.abs(r.by) * 100, 0, 100).toFixed(1)}%" data-tip="${dosX(`can exit ${dosUsd(r.ex)}`)}"></em>` : ''}</i>` : ''}</span><span class="dos-t2k">${r.lab}</span><span class="dos-t2r2">${dosFin(r.to) ? `<i class="dos-f-g" style="--w:${dosClamp(Math.abs(r.to) / mx, 0, 1).toFixed(4)}"></i><b>${dosUsd(r.to)}</b>` : ''}</span></div>`).join('')}</div>`;
}
function dosRail(R, items, cap) {                    // a dated rail, nearest first, each with its countdown; the rest folded
  const [a, b] = dosSplit(dosArr(items).filter(x => x && (x.date || x.what)), cap || 6);
  if (!a.length) return '';
  const srt = list => list.map(x => ({ x, ms: dosWhen(x.date)[0] })).sort((p, q) => (p.ms === null ? 1 : q.ms === null ? -1 : p.ms - q.ms));
  const mods = [...new Set(b.map(dosModOf).filter(Boolean))].map(m => DOS_MODS[m] || m);
  return `<div class="dos-rail">${dosRailRows(R, srt(a))}</div>${b.length ? dosTap(`<span class="dos-morel">+ ${b.length} more${mods.length ? ` <span class="muted">(${dosX(mods.join(', '))})</span>` : ''}</span>`, `<div class="dos-rail">${dosRailRows(R, srt(b))}</div>`, 'dos-morer') : ''}`;
}
function dosRailRows(R, it) {
  const now = dosToday();
  return `${it.map(({ x, ms }) => {
    const past = ms !== null && ms < now;
    const st = x.status ? String(x.status).toLowerCase() : '';
    const ic = st === 'pass' || st === 'met' || st === 'done' ? '✓' : st === 'fail' || st === 'missed' ? '✗' : past ? '•' : '○';
    const tone = st === 'pass' || st === 'met' || st === 'done' ? 'g' : st === 'fail' || st === 'missed' ? 'r' : past && st === 'pending' ? 'a' : past ? 'n' : 'b';
    const body = [x.what && dosLabel(x.what, 8) !== x.what ? `<p>${dosRich(x.what)}</p>` : '', x.threshold ? `<p><span class="dos-xk">Threshold</span> ${dosRich(x.threshold)}</p>` : '', x.evidence ? `<p><span class="dos-xk">Evidence</span> ${dosRich(x.evidence)}</p>` : '',
      x.why ? `<p><span class="dos-xk">Why it matters</span> ${dosRich(x.why)}</p>` : '', x.note ? `<p>${dosRich(x.note)}</p>` : '', x.watch ? `<p><span class="dos-xk">Watch</span> ${dosRich(x.watch)}</p>` : ''].join('');
    return dosTap(`<span class="dos-rd">${x.date ? dosDate(x.date) : 'undated'}</span><span class="dos-ri dos-ri-${tone}">${ic}</span><span class="dos-gl">${dosX(dosLabel(x.what || '', 8))}</span>${x.v ? `<b class="dos-gv">${x.v}</b>` : ''}${x.threshold && x.threshold.length <= 26 ? dosChip(dosX(x.threshold), 'n') : ''}<span class="dos-rc">${dosCount(x.date)}</span>${dosSrcRef(R, x.src)}`, body, `dos-rr dos-rr-${tone}`);
  }).join('')}`;
}
const DOS_FUND_NOTE = {                             // why needing outside money can be normal for this business
  captive: 'Much of this debt funds its customers’ loans and leases, which repay it; those repayments are not counted as a source, so the amount to refinance is overstated.',
  floorplan: 'Most of this short-term debt is floor-plan credit on vehicles and stock, repaid as each one sells, so the amount to refinance is overstated.',
  power_utility: 'Regulated utilities raise new debt and equity every year to build what their rates later pay for: needing outside money is normal here; its cost is what to watch.',
  reit: 'Landlords pay out most of their cash and fund growth with new debt and equity: needing outside money is normal here; its cost is what to watch.',
};
function dosFundAns(f) {                             // the answer in words + its tone: funded · must refinance · short · range
  const k = f.kind || (dosFin(f.cover_x) ? (f.cover_x < 1 ? 'refi' : 'funded') : ''), least = f.mat_basis === 'floor' ? 'at least ' : '';
  if (k === 'short') return { t: `short ${least}${dosUsd(f.gap)} · ${dosUsd(Math.max((f.ops || 0) - f.src_total, 0))} of it before any debt falls due`, tone: f.note ? 'a' : 'r' };
  if (k === 'range') return { t: `${dosFin(f.cover_lo) ? dosXx(f.cover_lo, 2) : '?'} to ${dosFin(f.cover_hi) ? dosXx(f.cover_hi, 2) : 'fully'} covered, depending on when debt falls due`, tone: 'n' };
  if (k === 'refi') return { t: `plans funded · must refinance ${least}${dosUsd(f.gap)}`, tone: 'a' };
  if (k === 'funded') return { t: `${f.mat_basis === 'worst' ? '≥ ' : ''}${dosXx(f.cover_x, 2)} covered${f.mat_basis === 'worst' ? ' even if all debt fell due' : ''}`, tone: f.cover_x < 1.2 ? 'a' : 'g' };
  return { t: '', tone: 'n' };
}
function dosFundHtml(R) {                            // the 24-month funding test: sources against uses on one scale
  const f = dosObj(dosA(R, 'L08').fund);
  if (!dosFin(f.src_total) || !dosFin(f.use_total)) return '';
  const matLab = { worst: 'All borrowings, as if due (no maturity dates on file)', range: 'All borrowings, as if due (the worst case)',
    floor: 'Known to fall due (later dates not reported)' }[f.mat_basis] || 'Maturities ≤ 24 months';
  const S = [['Cash', f.cash, 'dos-fs1'], ['2 × operating cash', f.ocf2, 'dos-fs2'],
    [f.und_src === 'filing' ? 'Undrawn credit (per the filing)' : `Undrawn facilities${dosFin(f.n_fac) ? ` (${dosN(f.n_fac)})` : ''}`, f.undrawn, 'dos-fs3']];
  const U = [[`2 × capex (${f.capex_src || 'TTM'})`, f.capex2, 'dos-fu2'], ['2 × cash burn', f.burn2, 'dos-fu3'], [matLab, f.mat24, 'dos-fu1']];
  const mx = Math.max(1e-9, f.src_total, f.use_total);
  const seg = arr => arr.filter(x => dosFin(x[1]) && x[1] > 0).map(([lab, v, c]) => { const w = v / mx * 100; return `<i class="${c}" style="width:${w.toFixed(2)}%" data-tip="${dosX(`${lab}: ${dosUsd(v)}`)}">${w >= 14 ? `<em>${dosUsd(v)}</em>` : ''}</i>`; }).join('');
  const short = Math.max(f.use_total - f.src_total, 0), ans = dosFundAns(f);
  const gLab = f.kind === 'refi' ? 'to refinance' : f.kind === 'range' ? 'at most to refinance' : 'short';
  const gap = short > 0 ? `<i class="dos-fgap" style="width:${(short / mx * 100).toFixed(2)}%" data-tip="${dosX(`${gLab} ${dosUsd(short)}`)}">${short / mx >= 0.1 ? `<em>${gLab} ${dosUsd(short)}</em>` : ''}</i>` : '';
  const leg = arr => arr.filter(x => dosFin(x[1]) && x[1] > 0).map(([lab, v, c]) => `<span><i class="${c}"></i>${dosX(lab)} ${dosUsd(v)}</span>`).join('');
  const basis = dosA(R, 'L06').mat_basis;
  return dosPic(`The next 24 months: sources vs uses ${ans.t ? dosChip(ans.t, ans.tone) : ''}`,
    `<div class="dos-fund"><div class="dos-fr"><span class="dos-bl">Sources</span><span class="dos-ft">${seg(S)}${gap}</span><b>${dosUsd(f.src_total)}</b></div><div class="dos-fr"><span class="dos-bl">Uses</span><span class="dos-ft">${seg(U)}</span><b>${dosUsd(f.use_total)}</b></div></div><p class="dos-legend">${leg(S)}${leg(U)}</p>${basis ? `<p class="dos-legend">Debt dates: ${dosX(basis)}.</p>` : ''}${dosFin(f.po_untimed) && f.po_untimed > 0 ? `<p class="dos-legend">Purchase obligations not split by year: ${dosUsd(f.po_untimed)} — shown, not counted.</p>` : ''}${f.note && DOS_FUND_NOTE[f.note] ? dosTxtItem(DOS_FUND_NOTE[f.note], 'Read it with care') : ''}`);
}
function dosL08(R, L, t) {
  const h = [dosFundHtml(R)];
  const gates = dosArr(t('gates')).filter(g => g && (g.what || g.date));
  if (gates.length) h.push(dosPic(`Gates <span class="muted">· the dated tests of the plan</span>`, dosRail(R, gates)));
  const cr = dosObj(t('cred'));
  if (dosFin(cr.hit) && dosFin(cr.graded) && cr.graded > 0) h.push(dosPic(`Credibility <span class="muted">· ${dosX(cr.basis || 'past targets hit')}</span>`, dosBars([{ lab: `hit ${dosN(cr.hit)} of ${dosN(cr.graded)}`, v: cr.hit / cr.graded * 100, txt: dosPct(cr.hit / cr.graded * 100, 0), cls: cr.hit / cr.graded >= 0.75 ? 'dos-f-g' : cr.hit / cr.graded >= 0.5 ? 'dos-f-a' : 'dos-f-r' }], { max: 100 })));
  const up = dosArr(t('paths_up')).filter(p => p && p.what), dn = dosArr(t('paths_down')).filter(p => p && p.what);
  const path = (p, cls) => dosTap(`<span class="dos-gl">${dosX(dosLabel(p.what, 7))}</span>${p.metric ? `<span class="dos-ss">shows first: ${dosX(dosLabel(p.metric, 5))}</span>` : ''}`, [dosLabel(p.what, 7) !== p.what ? `<p>${dosRich(p.what)}</p>` : '', p.metric ? `<p><span class="dos-xk">The number that shows it first</span> ${dosRich(p.metric)}</p>` : '', p.watch ? `<p><span class="dos-xk">Watch</span> ${dosRich(p.watch)}</p>` : ''].join(''), 'dos-grow ' + cls);
  if (up.length || dn.length) h.push(`<div class="dos-two">${dosPic('How it gets achieved', dosCapList(up, p => path(p, 'dos-good')))}${dosPic('How it is lost', dosCapList(dn, p => path(p, 'dos-bad')))}</div>`);
  const fu = dosObj(t('funding'));
  if (dosArr(fu.items).length || dosArr(fu.need).length) {
    const items = dosArr(fu.items).filter(x => Array.isArray(x) && dosFin(x[1]));
    const need = dosArr(fu.need).filter(dosFin);
    const mx = Math.max(1e-9, ...items.map(x => Math.max(x[1], dosFin(x[2]) ? x[2] : 0)), ...need) * 1.05;
    h.push(dosPic(`Build-out funding: sources against the need${need.length ? ` <span class="muted">· need ${need.map(dosUsd).join('–')}</span>` : ''}`,
      `<div class="dos-bars">${items.map(x => `<div class="dos-br"><span class="dos-bl">${dosX(dosLabel(x[0], 6))}${dosTagC(x[3])}</span><span class="dos-bt"><i class="dos-f-b" style="width:${(x[1] / mx * 100).toFixed(1)}%"></i>${dosFin(x[2]) && x[2] > x[1] ? `<i class="dos-f-bl" style="left:${(x[1] / mx * 100).toFixed(1)}%;width:${((x[2] - x[1]) / mx * 100).toFixed(1)}%"></i>` : ''}${need.length ? `<em class="dos-ref" style="left:${(need[0] / mx * 100).toFixed(1)}%"></em>` : ''}<b>${dosUsd(x[1])}${dosFin(x[2]) && x[2] !== x[1] ? '–' + dosUsd(x[2]) : ''}</b></span></div>`).join('')}</div>${need.length ? `<p class="dos-legend"><i class="dos-lg-ref"></i>the need, ${need.map(dosUsd).join('–')}</p>` : ''}${items.filter(x => dosLabel(x[0], 6) !== x[0]).map(x => dosTxtItem(x[0])).join('')}${fu.note ? dosTxtItem(fu.note, 'Funding') : ''}`));
  }
  const fn = t('funding_note'); if (fn) h.push(dosTxtItem(fn, 'Funding'));
  const cp = dosArr(t('capex_plan')).filter(x => typeof x === 'string');
  if (cp.length) h.push(dosSub('Capex plan', cp.map(x => dosTxtItem(x)).join('')));
  const plan = t('plan'); if (plan) h.push(dosPlanHtml(R, plan));
  return h.join('');
}
function dosL09(R, L, t) {
  const a = dosObj(L.auto), h = [], a5 = dosA(R, 'L05');
  if (dosFin(a.req_cagr)) {
    const acc = dosFin(a.hurdle) && a.hurdle > 0;
    const read = a.vlabel ? a.vlabel : acc ? 'Must accelerate' : 'Accepts a slowdown';
    h.push(dosPic(`Needs vs did <span class="muted">· revenue growth a year</span> ${dosChip(dosX(read), acc || /demanding|terminal|burns|credit/i.test(read) ? 'a' : 'g', 'Capital’s read of what the price requires against what the company delivered')}${a.lowconf ? dosChip('low confidence', 'n') : ''}${a.thin ? dosChip('thin history', 'n') : ''}`, dosLadder(R)));
    if (a.sentence) h.push(`<p class="dos-one">${dosRich(a.sentence)}</p>`);
    const n = dosObj(a.need);
    h.push(dosKpis([
      dosFin(n.rev_2027) ? dosKpi({ k: 'Revenue the price needs, 2027', v: dosUsd(n.rev_2027), sub: dosFin(n.rev0) ? `from ${dosUsd(n.rev0)} today` : '' }) : '',
      dosFin(n.fcf_2027) ? dosKpi({ k: 'FCF the price needs, 2027', v: dosUsd(n.fcf_2027), sub: dosFin(n.fcf0) ? `from ${dosUsd(n.fcf0)} today` : '' }) : '',
      dosFin(a.implied_g) ? dosKpi({ k: 'Perp g (Capital)', v: dosPct(a.implied_g, 1), sub: a.g_unbounded ? 'unbounded' : 'growth forever with no growth phase' }) : '',
      dosFin(a.implied_x) ? dosKpi({ k: 'Exit multiple it implies', v: dosXx(a.implied_x, 1) + ' EBITDA', sub: dosFin(a.ev_ebitda) ? `today ${dosXx(a.ev_ebitda, 1)}` : '', p: a.implied_x_p }) : dosFin(a.ev_ebitda) ? dosKpi({ k: 'EV / EBITDA today', v: dosXx(a.ev_ebitda, 1) }) : '',
      dosFin(a.wacc) ? dosKpi({ k: 'Cost of capital', v: dosPct(a.wacc, 1) }) : '',
      dosFin(a.fdep) ? dosKpi({ k: 'Value from the years after 7', v: dosPct(a.fdep, 0), tip: 'How much of today’s price rests on cash after the seven modelled years' }) : '',
    ]));
  } else {
    const neg = /negative/i.test(L.why || L.auto_why || '') || (dosFin(a5.fcf) && a5.fcf < 0);
    h.push(dosPic('', `<div class="dos-chips">${dosChip(`No reverse DCF${neg && dosFin(a5.fcf) ? ` — FCF ${dosUsd(a5.fcf)} (${dosX(a5.per || R.per || 'TTM')})` : ''}`, 'n', L.why || L.auto_why || '')}</div>`));
    h.push(dosKpis([
      dosFin(a.ev_ebitda) ? dosKpi({ k: 'EV / EBITDA today', v: dosXx(a.ev_ebitda, 1) }) : '',
      dosFin(a.d3_rev) ? dosKpi({ k: 'Revenue growth, 3 fiscal years', v: dosPct(a.d3_rev, 0) + ' a year' }) : '',
      dosFin(a.ttm_g) ? dosKpi({ k: 'Revenue growth, last 12 months', v: dosPct(a.ttm_g, 0) }) : '',
      dosFin(a.wacc) ? dosKpi({ k: 'Cost of capital', v: dosPct(a.wacc, 1) }) : '',
    ]));
  }
  const note = t('note'); if (note) h.push(dosTxtItem(note, 'Why the base can mislead'));
  /* the Case file reads the price at its own horizon (2030): shown as a labelled note, never as the case date */
  const im = dosObj(t('implied')), rd = dosArr(t('reads')).filter(x => x && x.id), vd = t('verdict'), rule = t('rule');
  const px = t('price'), pd = t('price_date');
  if (Object.keys(im).length || rd.length || vd) {
    const yr = dosFin(im.year) ? im.year : 2030;
    h.push(`<div class="dos-hz"><span class="dos-hzk">Case file · ${dosX(yr)} horizon — a labelled note, not the end-2027 case date</span>${dosKpis([
      dosFin(im.fcf) ? dosKpi({ k: `FCF the price needs in ${yr}`, v: dosVal(im.fcf, '$B') }) : '',
      dosFin(im.rev) ? dosKpi({ k: `Revenue that implies in ${yr}`, v: dosVal(im.rev, '$B'), sub: dosFin(im.fcf_margin) ? `at a ${dosPct(im.fcf_margin * 100, 0)} FCF margin` : '' }) : '',
      dosFin(im.cagr) ? dosKpi({ k: 'Growth a year to get there', v: dosPct(im.cagr, 0) }) : '',
      dosFin(im.r) && dosFin(im.exit_mult) ? dosKpi({ k: 'Required return · exit multiple', v: `${dosPct(im.r * 100, 0)} · ${dosXx(im.exit_mult, 0)}` }) : '',
    ])}${rd.length ? `<div class="dos-chips">${rd.map(x => dosChip(`${dosX(dosUc1(x.id))}: ${dosX(x.read || '')}${dosFin(x.gap) ? ` (${dosPct(x.gap, 0, true)})` : ''}`, /^undemanding/i.test(x.read || '') ? 'g' : /^fair/i.test(x.read || '') ? 'b' : 'a', dosFin(x.fcf) ? `${yr} FCF in this scenario: ${dosVal(x.fcf, '$B')}` : '')).join('')}</div>` : ''}${vd ? dosTxtItem(vd, 'Case read') : ''}${rule ? dosTxtItem(rule, 'Rule') : ''}${dosFin(px) ? `<p class="dos-legend">at ${dosN(px)}${pd ? ' on ' + dosDate(pd) : ''}</p>` : ''}</div>`);
  }
  return h.join('');
}
function dosLadder(R) {                              // needs vs did on one growth axis, with the end-2027 case (or path) markers
  const a = dosA(R, 'L09');
  if (!dosFin(a.req_cagr)) return '';
  const p10 = dosObj(dosA(R, 'L10').paths), yrs = dosA(R, 'L10').yrs, need = dosObj(a.need), cs = dosObj(dosRs(R, 'L10').cases);
  const mk = [{ v: a.req_cagr, lab: 'Price needs', cls: 'need' }];
  if (dosFin(a.d3_rev)) mk.push({ v: a.d3_rev, lab: 'Did · 3y', cls: 'did' });
  if (dosFin(a.base) && (!dosFin(a.d3_rev) || Math.abs(a.base - a.d3_rev) > 0.05)) mk.push({ v: a.base, lab: `Did · ${dosX(a.hurdle_basis || 'base')}`, cls: 'did' });
  if (dosFin(dosObj(p10.street).g)) mk.push({ v: p10.street.g, lab: 'Street', cls: 'street' });
  let nc = 0;
  for (const [k, lab] of [['bear', 'Bear'], ['base', 'Base'], ['bull', 'Bull']]) {
    const c = dosObj(cs[k]);
    if (dosFin(c.rev_2027) && dosFin(need.rev0) && need.rev0 > 0 && dosFin(yrs) && yrs > 0.2) { mk.push({ v: (Math.pow(c.rev_2027 / need.rev0, 1 / yrs) - 1) * 100, lab, cls: 'case dos-lm-' + k, small: true }); nc++; }
  }
  if (!nc) {
    mk.push({ v: 0, lab: 'Flat', cls: 'case', small: true });
    if (dosFin(dosObj(p10.trend).g)) mk.push({ v: p10.trend.g, lab: 'Trend', cls: 'case', small: true });
  }
  const vs = mk.map(m => m.v);
  let lo = Math.min(0, ...vs), hi = Math.max(...vs, 1);
  lo = Math.max(lo, -60); hi = Math.min(hi, 150);
  const pad = (hi - lo) * 0.08 || 1; lo -= pad; hi += pad;
  const X = v => dosClamp((v - lo) / (hi - lo) * 100, 0, 100);
  const sorted = mk.map(m => Object.assign({}, m, { x: X(m.v) })).sort((p, q) => p.x - q.x);
  const last = [];
  for (const m of sorted) { let r = 0; while (r < 3 && last[r] !== undefined && m.x - last[r] < 15) r++; m.row = Math.min(r, 3); last[m.row] = m.x; }
  const ticks = [];
  const step = (hi - lo) > 80 ? 20 : (hi - lo) > 40 ? 10 : 5;
  for (let v = Math.ceil(lo / step) * step; v <= hi; v += step) ticks.push(v);
  return `<div class="dos-lad"><div class="dos-lad-ax">${lo < 0 && hi > 0 ? `<em class="dos-lad0" style="left:${X(0).toFixed(1)}%"></em>` : ''}${sorted.map(m => `<span class="dos-lm dos-lm-${m.cls.split(' ')[0]}${m.cls.indexOf(' ') > 0 ? ' ' + m.cls.split(' ').slice(1).join(' ') : ''}${m.small ? ' sm' : ''}${m.x < 12 ? ' el' : m.x > 88 ? ' er' : ''}" style="left:${m.x.toFixed(1)}%;--row:${m.row}"><i></i><b>${m.lab} ${dosPct(m.v, m.small ? 0 : 1)}</b></span>`).join('')}</div><div class="dos-lad-t">${ticks.map(v => `<span style="left:${X(v).toFixed(1)}%">${dosPct(v, 0)}</span>`).join('')}</div><p class="dos-legend"><i class="dos-lg-need"></i>what the price needs · <i class="dos-lg-did"></i>what it delivered · <i class="dos-lg-case"></i>${nc ? 'the researched end-2027 cases, as growth a year' : 'reference paths (not forecasts)'}</p></div>`;
}
function dosPlace(R) {                               // where the price's requirement sits among the end-2027 cases / paths
  const r = dosRs(R, 'L10'), a = dosA(R, 'L10');
  const cased = Object.keys(dosObj(r.cases)).length > 0;            // researched cases: only their own placement counts (else place_na says why)
  const p = String((cased ? r.place : r.place || a.place) || '').trim();
  if (!p) return null;
  const caseish = !!r.place;
  const nm = k => (/^(flat|trend|street)$/i.test(k) ? `the ${k.toLowerCase()} path` : `the ${k.toLowerCase()} case`);
  let m = /^(?:needs\s*)?(?:>|above)\s*(\w+)/i.exec(p);
  if (m) return { txt: `Price needs more than ${nm(m[1])} by end-2027`, tone: 'r', key: m[1].toLowerCase(), rel: 'above', caseish };
  m = /^(?:needs\s*)?(?:<|below)\s*(\w+)/i.exec(p);
  if (m) return { txt: `Price needs less than ${nm(m[1])} — it allows shrinkage`, tone: 'g', key: m[1].toLowerCase(), rel: 'below', caseish };
  m = /^(?:needs\s*)?≈\s*(\w+)/.exec(p);
  if (m) return { txt: `Price needs ≈ ${nm(m[1])}`, tone: 'b', key: m[1].toLowerCase(), rel: 'eq', caseish };
  m = /^(?:needs\s*)?between\s+(\w+)\s+and\s+(\w+)/i.exec(p);
  if (m) return { txt: `Price needs between ${nm(m[1])} and ${/^(flat|trend|street)$/i.test(m[2]) ? 'the ' + m[2].toLowerCase() + ' path' : 'the ' + m[2].toLowerCase() + ' case'}`, tone: 'b', key: (r.needs_case || a.needs_near || '').toLowerCase(), rel: 'between', caseish };
  return { txt: 'Price needs: ' + p, tone: 'n', key: '', caseish };
}
function dosPlaceMark(pl, k) {                     // the case / path card the price's requirement sits at (or beyond)
  if (!pl || pl.key !== k) return '';
  return pl.rel === 'eq' ? ' <em>≈ the price</em>' : pl.rel === 'above' ? ' <em>the price needs more</em>' : pl.rel === 'below' ? ' <em>the price needs less</em>' : '';
}
function dosFanModel(R) {
  const a9 = dosA(R, 'L09'), a10 = dosA(R, 'L10'), a1 = dosA(R, 'L01'), rs = dosRs(R, 'L10'), meta = dosMetaG();
  const end = dosWhen(meta.case_date || '2027-12-31')[0];
  const t0 = dosWhen(R && R.qe)[0] || dosWhen(meta.as_of)[0] || dosToday();
  const need = dosObj(a9.need), p = dosObj(a10.paths);
  const rev0 = dosFin(need.rev0) ? need.rev0 : dosFin(dosObj(p.flat).rev) ? p.flat.rev : a1.rev;
  if (!dosFin(rev0) || rev0 <= 0 || !end || end <= t0) return null;
  const hist = [{ t: t0, v: rev0 }];
  if (dosFin(a1.rev_g) && a1.rev_g > -95 && /yoy/i.test(a1.rev_g_basis || 'TTM YoY')) hist.unshift({ t: t0 - 365.25 * 864e5, v: rev0 / (1 + a1.rev_g / 100) });
  const cs = dosObj(rs.cases), CK = [['bear', 'Bear'], ['base', 'Base'], ['bull', 'Bull']];
  const nRev = CK.filter(([k]) => dosFin(dosObj(cs[k]).rev_2027)).length, nRR = CK.filter(([k]) => dosFin(dosObj(cs[k]).runrate_2027)).length;
  let kind = 'paths', ser = [];
  if (nRev >= 2 || nRR >= 2) {
    kind = nRev >= 2 ? 'cases' : 'runrate';
    const f = kind === 'cases' ? 'rev_2027' : 'runrate_2027';
    ser = CK.filter(([k]) => dosFin(dosObj(cs[k])[f])).map(([k, lab]) => ({ k, lab, v: cs[k][f], fcf: cs[k].fcf_2027 }));
  } else ser = [['flat', 'Flat'], ['trend', 'Trend'], ['street', 'Street']].filter(([k]) => dosFin(dosObj(p[k]).rev)).map(([k, lab]) => ({ k, lab, v: p[k].rev, fcf: p[k].fcf }));
  const n2 = dosObj(rs.need_2027);
  const nv = kind === 'runrate' ? null : dosFin(n2.rev_2027) ? n2.rev_2027 : dosFin(dosObj(a10.need).rev) ? a10.need.rev : dosFin(need.rev_2027) ? need.rev_2027 : null;
  return { t0, end, hist, ser, kind, need: nv };
}
function dosNice(lo, hi, n) {
  const span = (hi - lo) || 1, raw = span / (n || 4), mag = Math.pow(10, Math.floor(Math.log10(raw))), nm = raw / mag;
  const step = (nm <= 1 ? 1 : nm <= 2 ? 2 : nm <= 2.5 ? 2.5 : nm <= 5 ? 5 : 10) * mag, out = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-9; v += step) out.push(+v.toPrecision(12));
  return out;
}
/* the fan: history → three end-2027 points, the needed point in orange — drawn at the panel's real width */
function dosFanSvg(R, W) {
  const M = dosFanModel(R);
  if (!M || !M.ser.length) return '';
  W = Math.max(280, Math.round(W || 640));
  const sm = W < 520, H = sm ? 200 : 236, ml = sm ? 46 : 56, mr = sm ? 92 : 150, mt = 16, mb = 28;
  const tA = M.hist[0].t, tB = M.end, pw = W - ml - mr, ph = H - mt - mb;
  const vals = M.hist.map(q => q.v).concat(M.ser.map(s => s.v), dosFin(M.need) ? [M.need] : []).filter(dosFin);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  if (hi === lo) { hi = hi * 1.1 + 1; lo = lo * 0.9; }
  const pad = (hi - lo) * 0.1;
  lo = lo >= 0 ? Math.max(0, lo - pad) : lo - pad; hi += pad;
  const X = tt => ml + (tt - tA) / ((tB - tA) || 1) * pw, Y = v => mt + (1 - (v - lo) / ((hi - lo) || 1)) * ph, f1 = v => v.toFixed(1);
  const ticks = dosNice(lo, hi, 4).filter(v => v >= lo && v <= hi);
  let g = ticks.map(v => `<line class="dos-gr" x1="${ml}" x2="${ml + pw}" y1="${f1(Y(v))}" y2="${f1(Y(v))}"/><text class="dos-ax" x="${ml - 6}" y="${f1(Y(v) + 3)}" text-anchor="end">${dosUsd(v)}</text>`).join('');
  const y0 = new Date(tA).getUTCFullYear(), y1 = new Date(tB).getUTCFullYear();
  for (let y = y0 + 1; y <= y1; y++) { const tt = Date.UTC(y, 0, 1); if (tt > tA && tt < tB) g += `<line class="dos-gr" x1="${f1(X(tt))}" x2="${f1(X(tt))}" y1="${mt}" y2="${mt + ph}"/><text class="dos-ax" x="${f1(X(tt))}" y="${H - 8}" text-anchor="middle">${y}</text>`; }
  g += `<text class="dos-ax" x="${f1(X(tB))}" y="${H - 8}" text-anchor="end">end-${String(y1).slice(2)}</text>`;
  const x0 = X(M.t0), yv0 = Y(M.hist[M.hist.length - 1].v);
  g += `<line class="dos-now" x1="${f1(x0)}" x2="${f1(x0)}" y1="${mt}" y2="${mt + ph}"/><text class="dos-ax" x="${f1(x0 + 3)}" y="${mt + 9}">TTM</text>`;
  g += `<polyline class="dos-fl-hist" points="${M.hist.map(q => `${f1(X(q.t))},${f1(Y(q.v))}`).join(' ')}"/>`;
  const cls = s => (M.kind === 'paths' ? 'dos-fl-' + s.k : 'dos-fl-' + s.k);
  for (const s of M.ser) g += `<line class="${cls(s)}" x1="${f1(x0)}" y1="${f1(yv0)}" x2="${f1(X(tB))}" y2="${f1(Y(s.v))}"/><circle class="${cls(s)} dos-fp" cx="${f1(X(tB))}" cy="${f1(Y(s.v))}" r="3.5"/>`;
  const labs = M.ser.map(s => ({ y: Y(s.v), t: `${s.lab} ${dosUsd(s.v)}`, c: cls(s) })).sort((p, q) => p.y - q.y);
  for (let i = 1; i < labs.length; i++) if (labs[i].y - labs[i - 1].y < 13) labs[i].y = labs[i - 1].y + 13;
  g += labs.map(l => `<text class="dos-fe ${l.c}" x="${f1(X(tB) + 7)}" y="${f1(l.y + 3.5)}">${dosX(l.t)}</text>`).join('');
  if (dosFin(M.need)) {
    const yn = Y(M.need), clash = labs.some(l => Math.abs(l.y - yn) < 12);
    g += `<circle class="dos-fneed" cx="${f1(X(tB))}" cy="${f1(yn)}" r="5.5"/><text class="dos-fneedt" x="${f1(X(tB) - 9)}" y="${f1(yn + (clash ? -8 : 4))}" text-anchor="end">price needs ${dosUsd(M.need)}</text>`;
  }
  const what = M.kind === 'cases' ? 'researched end-2027 revenue cases' : M.kind === 'runrate' ? 'end-2027 exit run-rate cases' : 'end-2027 revenue reference paths (not forecasts)';
  return `<svg class="dos-svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${dosX(`Revenue: the last year, then ${what}`)}">${g}</svg>`;
}
function dosL10(R, L, t) {
  const a = dosObj(L.auto), h = [], rs = dosObj(L.res);
  const pl = dosPlace(R);
  const M = dosFanModel(R);
  t('place'); t('needs_case'); t('place_by');          // place_by is the researcher's setting: place_on says what was used
  const pon = t('place_on'), pna = t('place_na');
  const placed = pl ? dosChip(dosX(pl.txt), pl.tone) + (pon ? ` <span class="muted">placed on 2027 ${pon === 'fcf_2027' ? 'FCF' : pon === 'rev_2027' ? 'revenue' : dosX(dosHum(pon))}</span>` : '')
    : pna ? dosChip(`Not placed: ${dosX(pna)}`, 'n') : dosObj(rs.cases) && Object.keys(dosObj(rs.cases)).length ? dosChip('Not placed: no requirement to place', 'n') : '';
  const head = `${M && M.kind === 'paths' ? 'Reference paths to end-2027 <span class="muted">· not forecasts</span>' : M && M.kind === 'runrate' ? 'End-2027 cases <span class="muted">· exit run-rate</span>' : 'Bear → base → bull at end-2027'}${placed ? ' ' + placed : ''}`;
  if (M && M.ser.length) h.push(dosPic(head, `<div class="dos-fan" data-dos-fan="1"></div><p class="dos-legend">${M.kind === 'paths' ? '<i class="dos-lg-flat"></i>flat (TTM held) <i class="dos-lg-trend"></i>trend <i class="dos-lg-street"></i>Street (TradingView estimates)' : '<i class="dos-lg-bear"></i>bear <i class="dos-lg-base"></i>base <i class="dos-lg-bull"></i>bull'}${dosFin(M.need) ? ' <i class="dos-lg-need"></i>what the price needs' : ''}</p>`));
  else if (placed) h.push(`<div class="dos-chips">${placed}</div>`);
  const cs = dosObj(t('cases'));
  const CK = [['bear', 'Bear'], ['base', 'Base'], ['bull', 'Bull']].filter(([k]) => cs[k] && typeof cs[k] === 'object');
  if (CK.length) {
    const metric = t('case_metric');
    h.push(dosPic(`The cases${metric ? ` <span class="muted">· ${dosX(dosLabel(metric, 12))}</span>` : ''}`, `${metric && dosLabel(metric, 12) !== metric ? dosTxtItem(metric, 'Metric') : ''}<div class="dos-cases">${CK.map(([k, lab]) => {
      const c = cs[k], val = dosFin(c.rev_2027) ? dosUsd(c.rev_2027) : dosFin(c.runrate_2027) ? dosUsd(c.runrate_2027) : '—';
      const sub = [dosFin(c.fcf_2027) ? `FCF ${dosUsd(c.fcf_2027)}` : '', dosFin(c.ebit_margin_2027) ? `EBIT margin ${dosPct(c.ebit_margin_2027, 1)}` : '', dosFin(c.fcf_margin_2027) ? `FCF margin ${dosPct(c.fcf_margin_2027, 0)}` : '', dosFin(c.capex_2027) ? `capex ${dosUsd(c.capex_2027)}` : '', dosFin(c.compute_2027) ? `compute ${dosUsd(c.compute_2027)}` : ''].filter(Boolean).join(' · ');
      const dr = dosArr(c.drivers).filter(d => d && d.k);
      const mbt = dosArr(c.must_be_true).filter(x => typeof x === 'string');
      const body = [c.story ? `<p>${dosRich(c.story)}</p>` : '', mbt.length ? `<p class="dos-xk">What must be true</p><ul>${mbt.map(x => `<li>${dosRich(x)}</li>`).join('')}</ul>` : '', typeof c.must_be_true === 'string' ? `<p>${dosRich(c.must_be_true)}</p>` : '', c.note ? `<p>${dosRich(c.note)}</p>` : '', c.levers && typeof c.levers === 'object' ? dosGen(R, 'levers', c.levers, 2) : ''].join('');
      const card = `<span class="dos-ck">${lab}${dosPlaceMark(pl, k)}</span><b class="dos-cvv">${val}</b><span class="dos-cs">${sub}</span>${dr.length ? `<span class="dos-chips">${dr.map(d => dosChip(`${dosX(d.k)} ${dosVal(d.v, d.unit)}`, 'n')).join('')}</span>` : ''}${dosTagC(c.tag)}${dosSrcRef(R, c.src)}`;
      return `<div class="dos-tap dos-case dos-case-${k}">${dosTapBtn(card)}${dosXp(body)}</div>`;
    }).join('')}</div>${t('place_note') ? dosTxtItem(t('place_note'), 'Where the price sits') : ''}${t('case_note') ? dosTxtItem(t('case_note'), 'Method') : ''}${t('case_when') ? dosTxtItem(t('case_when'), 'Dated') : ''}`));
  } else {
    const p = dosObj(a.paths);
    const PK = [['flat', 'Flat', 'TTM held'], ['trend', 'Trend', p.trend ? `${dosPct(p.trend.g, 1)} a year (${dosX(p.trend.src || '')}${dosFin(p.trend.g_cagr) ? `; 3-year CAGR ${dosPct(p.trend.g_cagr, 0)}` : ''})` : ''], ['street', 'Street', p.street ? `TradingView ${p.street.src === 'fy1' ? 'next fiscal year' : 'next 12 months'} to ${dosX(p.street.end || '')}, ${dosPct(p.street.g, 0)} a year${p.street.fcfm === 'ttm' ? ' · FCF at the TTM margin' : ''}` : '']].filter(([k]) => p[k]);
    if (PK.length) h.push(dosPic(`End-2027 reference paths <span class="muted">· not forecasts${dosFin(a.yrs) ? ` · ${dosN(a.yrs)} years out` : ''}</span>`, `<div class="dos-cases">${PK.map(([k, lab, how]) => `<div class="dos-case dos-case-${k}"><div class="dos-th"><span class="dos-ck">${lab}${dosPlaceMark(pl, k)}</span><b class="dos-cvv">${dosUsd(p[k].rev)}</b><span class="dos-cs">revenue · FCF ${dosUsd(p[k].fcf)}</span><span class="dos-cs">${how}</span></div></div>`).join('')}</div>${dosFin(dosObj(a.need).rev) ? `<p class="dos-legend"><i class="dos-lg-need"></i>the price needs ${dosUsd(a.need.rev)} revenue (${dosUsd(a.need.fcf)} FCF) in 2027</p>` : ''}`));
  }
  const n2 = dosObj(t('need_2027'));
  if (dosFin(n2.rev_2027) || dosFin(n2.fcf_2027)) h.push(dosKpis([dosFin(n2.rev_2027) ? dosKpi({ k: 'Revenue the price needs, 2027', v: dosUsd(n2.rev_2027) }) : '', dosFin(n2.fcf_2027) ? dosKpi({ k: 'FCF the price needs, 2027', v: dosUsd(n2.fcf_2027) }) : '']) + (n2.basis ? dosTxtItem(n2.basis, 'How') : ''));
  const sw = dosArr(t('swing')).filter(s => s && s.driver && dosFin(s.fcf_impact));
  if (sw.length) {
    const ss = sw.slice().sort((p, q) => Math.abs(q.fcf_impact) - Math.abs(p.fcf_impact)), mx = Math.max(1e-9, ...ss.map(s => Math.abs(s.fcf_impact)));
    h.push(dosPic('What swings it <span class="muted">· FCF effect of each driver, either way</span>', `<div class="dos-tor">${ss.map(s => {
      const w = dosClamp(Math.abs(s.fcf_impact) / mx * 50, 0.6, 50).toFixed(1);
      return dosTap(`<span class="dos-bl">${dosX(dosLabel(s.driver, 7))}</span><span class="dos-tort"><i class="dos-f-r" style="right:50%;width:${w}%"></i><i class="dos-f-g" style="left:50%;width:${w}%"></i><em class="dos-dv0"></em></span><b class="dos-gv">±${dosUsd(Math.abs(s.fcf_impact))}</b>${dosTagC(s.tag)}`, [dosLabel(s.driver, 7) !== s.driver ? `<p>${dosRich(s.driver)}</p>` : '', s.delta ? `<p><span class="dos-xk">Change</span> ${dosRich(s.delta)}</p>` : '', s.note ? `<p><span class="dos-xk">Arithmetic</span> ${dosRich(s.note)}</p>` : ''].join(''), 'dos-grow');
    }).join('')}</div>`));
  }
  const must = dosArr(t('must')).filter(x => x && x.k), kill = dosArr(t('kill')).filter(x => x && x.k);
  if (must.length || kill.length) h.push(`<div class="dos-two">${dosPic('What must be true', dosCapList(must, x => dosTap(`<span class="dos-gl">${dosX(x.k)}</span>`, [x.v ? `<p>${dosRich(x.v)}</p>` : '', x.watch ? `<p><span class="dos-xk">Watch</span> ${dosRich(x.watch)}</p>` : ''].join(''), 'dos-grow dos-good')))}${dosPic('What breaks it', dosCapList(kill, x => dosTap(`<span class="dos-gl">${dosX(x.k)}</span>`, x.why ? `<p>${dosRich(x.why)}</p>` : '', 'dos-grow dos-bad')))}</div>`);
  const dn = dosObj(t('dated_note'));
  if (dosArr(dn.cases).length) {
    const rows = dosArr(dn.cases).filter(c => c && dosFin(c.v));
    h.push(`<div class="dos-hz"><span class="dos-hzk">Earnings deep dive · ${dosX(dn.horizon || 'its own horizon')} — a labelled note, not the end-2027 case date</span>${dosPic(dosX(dn.metric || ''), dosBars(rows.map(c => ({ lab: `${dosX(dosUc1(c.case || ''))}${dosFin(c.p) ? ` · ${dosPct(c.p * 100, 0)}` : ''}`, v: c.v, txt: dosVal(c.v, dn.unit), cls: /worst|bear/.test(c.case) ? 'dos-f-r' : /best|bull/.test(c.case) ? 'dos-f-g' : 'dos-f-b' })), { ref: dosObj(dn.now).v, refLab: dosObj(dn.now).label ? `now: ${dosX(dn.now.label)} ${dosVal(dn.now.v, dn.unit)}` : '' }))}</div>`);
  }
  void rs;
  return h.join('');
}
function dosL11(R, L, t) {
  const a = dosObj(L.auto), h = [];
  h.push(dosKpis([
    dosFin(a.si_pct) ? dosKpi({ k: 'Short interest', v: dosPct(a.si_pct, 1) + ' of float', sub: `${dosFin(a.si_dtc) ? dosNum(a.si_dtc, 1, ' days to cover') : ''}${a.si_date ? ' · ' + dosDate(a.si_date) : ''}`, extra: dosMeter(a.si_pct, 30, 10, '10% of float'), tone: a.si_pct >= 10 ? 'a' : '' }) : '',
    dosFin(a.iv30) ? dosKpi({ k: 'Implied vol (30 d)', v: dosPct(a.iv30, 0), sub: dosFin(a.rv20) ? `realised ${dosPct(a.rv20, 0)} · ratio ${dosXx(a.iv_rv, 2)}` : '', extra: dosFin(a.iv_rank) ? dosMeter(a.iv_rank, 100, 50, 'IV rank 50') : '' }) : '',
    dosFin(a.exp_move) ? dosKpi({ k: 'Expected move', v: '±' + dosPct(a.exp_move, 1), sub: 'priced by the options' }) : '',
    dosFin(a.earn_move) ? dosKpi({ k: 'Earnings move priced', v: '±' + dosPct(a.earn_move, 1), sub: a.earn_date ? dosDate(a.earn_date) : '' }) : '',
  ]));
  if (dosFin(a.rs_1m) || dosFin(a.rs_3m) || dosFin(a.rs_6m) || dosFin(a.r_3m)) h.push(dosPic('Momentum', dosDiv([{ lab: 'RS 1 month', v: a.rs_1m, txt: dosNum(a.rs_1m, 1) }, { lab: 'RS 3 months', v: a.rs_3m, txt: dosNum(a.rs_3m, 1) }, { lab: 'RS 6 months', v: a.rs_6m, txt: dosNum(a.rs_6m, 1) }, { lab: 'Return 3 months', v: a.r_3m, txt: dosPct(a.r_3m, 1, true) }])));
  if (dosFin(a.rng52w_pos)) h.push(dosPic(`52-week range <span class="muted">${dosFin(a.from_52w_high) ? `· ${dosPct(a.from_52w_high, 0, true)} from the high` : ''}</span>`, `<div class="dos-rng dos-rng52"><i style="left:0;width:100%"></i><b style="left:${dosClamp(a.rng52w_pos, 0, 100).toFixed(1)}%"></b><span class="dos-rl" style="left:0">low</span><span class="dos-rr" style="left:100%">high</span></div>`));
  const lk = a.lockup;
  if (lk) h.push(dosRail(R, [{ date: typeof lk === 'string' ? lk : dosObj(lk).date, what: 'IPO lock-up ends' }]));
  const notes = dosArr(t('notes'));
  if (notes.length) h.push(dosSub('Ownership and flows', dosCapList(notes, n => (typeof n === 'string' ? dosTxtItem(n) : n && typeof n === 'object' ? dosTap(`<span class="dos-gl">${dosRich(dosLabel(n.what || n.note || '', 7))}</span>${dosTagC(n.tag)}${dosSrcRef(R, n.src)}`, (n.what || n.note) && dosLabel(n.what || n.note, 7) !== (n.what || n.note) ? `<p>${dosRich(n.what || n.note)}</p>` : '', 'dos-grow') : ''))));
  return h.join('');
}
function dosL12(R, L, t) {
  const a = dosObj(L.auto), h = [];
  const fl = dosArr(a.flags).filter(f => f && f.t);
  if (fl.length) h.push(dosPic('Early warnings from the other lenses', `<div class="dos-chips">${fl.map(f => `<button type="button" class="dos-chip dos-c-r dos-flag" data-dos-lens="${dosX(f.lens || 'L12')}">${dosX(f.t)}${f.lens ? ` <em>${dosX(f.lens)}</em>` : ''}</button>`).join('')}</div>`));
  else h.push(`<p class="dos-legend">No automatic flag: no red balance-sheet test, maturities inside cash plus FCF, no customer above 25%, no fast dilution, no short runway, no rating cut and funding covered.</p>`);
  const [rk, rkMore] = dosSplit(dosArr(t('risks')).filter(r => r && r.risk));
  if (rk.length) {
    h.push(dosPic('Likelihood × severity <span class="muted">· tap a number for the risk</span>', dosRiskGrid(rk)));
    const row = (r, i) => {
      const lik = dosFin(r.likelihood) ? dosClamp(Math.round(r.likelihood), 1, 3) : null, sev = dosFin(r.severity) ? dosClamp(Math.round(r.severity), 1, 3) : null;
      const body = [dosLabel(r.risk, 7) !== r.risk ? `<p>${dosRich(r.risk)}</p>` : '', r.early_metric ? `<p><span class="dos-xk">Shows first</span> ${dosRich(r.early_metric)}</p>` : '', r.evidence ? `<p><span class="dos-xk">Evidence</span> ${dosRich(r.evidence)}</p>` : '',
        r.mitigant ? `<p><span class="dos-xk">Mitigant</span> ${dosRich(r.mitigant)}</p>` : '', r.note ? `<p>${dosRich(r.note)}</p>` : '', r.status && String(r.status).length > 12 ? `<p><span class="dos-xk">Status</span> ${dosRich(r.status)}</p>` : ''].join('');
      return dosTap(`<span class="dos-rn">${i + 1}</span><span class="dos-gl">${dosX(dosLabel(r.risk, 7))}</span>${r.kind ? dosChip(dosX(r.kind), 'n') : ''}${lik || sev ? dosChip(`${lik ? 'L' + lik : 'L?'} × ${sev ? 'S' + sev : 'S?'}`, (lik || 2) * (sev || 2) >= 6 ? 'r' : (lik || 2) * (sev || 2) >= 4 ? 'a' : 'n') : ''}${r.status && String(r.status).length <= 12 ? dosChip(dosX(r.status), /live|rising|worse/i.test(r.status) ? 'r' : 'n') : ''}${dosSrcRef(R, r.src)}`, body, 'dos-grow', ` data-n="${i + 1}"`);
    };
    h.push(dosSub('The risks', rk.map(row).join('') + dosMoreFold(rkMore, (r, j) => row(r, rk.length + j))));
  }
  return h.join('');
}
function dosRiskGrid(rk) {
  const cell = (l, s) => rk.map((r, i) => ({ r, n: i + 1 })).filter(x => (dosFin(x.r.likelihood) ? dosClamp(Math.round(x.r.likelihood), 1, 3) : null) === l && (dosFin(x.r.severity) ? dosClamp(Math.round(x.r.severity), 1, 3) : 2) === s);
  const bub = x => `<button type="button" class="dos-bub" data-dos-risk="${x.n}" data-tip="${dosX(x.r.risk)}">${x.n}</button>`;
  const rows = [3, 2, 1].map(l => `<div class="dos-rgl">${['', 'Low', 'Medium', 'High'][l]}</div>${[1, 2, 3].map(s => `<div class="dos-rgc dos-rgc-${l * s >= 6 ? 'h' : l * s >= 3 ? 'm' : 'l'}">${cell(l, s).map(bub).join('')}</div>`).join('')}`).join('');
  const un = [1, 2, 3].map(s => cell(null, s));
  const unr = un.some(x => x.length) ? `<div class="dos-rgl dos-rgu">not graded</div>${un.map(x => `<div class="dos-rgc dos-rgc-u">${x.map(bub).join('')}</div>`).join('')}` : '';
  return `<div class="dos-rg"><div class="dos-rgy">likelihood ↑</div>${rows}${unr}<div></div><div class="dos-rgx">low</div><div class="dos-rgx">medium</div><div class="dos-rgx">high</div><div></div><div class="dos-rgx dos-rgxl">severity →</div></div>`;
}
function dosL13(R, L, t) {
  const a = dosObj(L.auto), h = [];
  const al = dosObj(a.alloc3);
  if (dosFin(al.ocf3)) {
    const st = [{ lab: 'Operating cash, 3 years', v: al.ocf3, kind: 'start' }];
    if (dosFin(al.capex3)) st.push({ lab: 'Capex', v: al.capex3 });
    if (dosFin(al.div3)) st.push({ lab: 'Dividends', v: al.div3 });
    if (dosFin(al.bb_ttm)) st.push({ lab: 'Buybacks (last 12 months)', v: al.bb_ttm });
    if (dosFin(al.ddebt3)) st.push({ lab: al.ddebt3 >= 0 ? 'New borrowing' : 'Debt paid down', v: al.ddebt3 });
    h.push(dosPic(`Where the cash went <span class="muted">· 3 fiscal years to FY${dosX(al.fy || '')}; buybacks are the last 12 months</span>`, dosBridge(st, dosUsd, { endLab: 'What is left' })));
  }
  const ca = dosObj(t('capital_allocation'));
  if (dosFin(ca.ocf)) {
    const u = ca.unit || '$M', st = [{ lab: 'Operating cash', v: ca.ocf, kind: 'start' }];
    if (dosFin(ca.capex)) st.push({ lab: 'Capex', v: -Math.abs(ca.capex) });
    if (dosFin(ca.buybacks)) st.push({ lab: 'Buybacks', v: -Math.abs(ca.buybacks) });
    if (dosFin(ca.dividends)) st.push({ lab: 'Dividends', v: -Math.abs(ca.dividends) });
    if (dosFin(ca.ma)) st.push({ lab: 'Acquisitions', v: -Math.abs(ca.ma) });
    if (dosFin(ca.debt_change)) st.push({ lab: ca.debt_change >= 0 ? 'New borrowing' : 'Debt paid down', v: ca.debt_change });
    h.push(dosPic(`Where the cash went <span class="muted">· researched${ca.period ? ' · ' + dosX(ca.period) : ''}</span>${dosTagC(ca.tag)}${dosSrcRef(R, ca.src)}`, dosBridge(st, v => dosVal(v, u), { endLab: 'What is left' }) + (ca.note ? dosTxtItem(ca.note, 'Note') : '')));
  }
  const di = dosObj(t('dilution'));
  const ch = dosFin(di.change_pct) ? di.change_pct : a.sh_chg;
  if (dosFin(ch)) h.push(dosPic(`Share count <span class="muted">· ${dosFin(di.change_pct) ? 'diluted shares, a year' : `${dosN(a.sh_yrs || 3)} years`}</span>${dosTagC(di.tag)}${dosSrcRef(R, di.src)}`, dosDiv([{ lab: ch < 0 ? 'fewer shares (bought back)' : 'more shares (dilution)', v: ch, txt: dosPct(ch, 1, true) }], { inv: true }) + (dosFin(di.diluted_shares_now) ? `<p class="dos-legend">${dosN(di.diluted_shares_year_ago)}${di.unit ? ' ' + dosX(di.unit) : ''} → ${dosN(di.diluted_shares_now)}${di.unit ? ' ' + dosX(di.unit) : ''}</p>` : '') + (di.note ? dosTxtItem(di.note, 'How') : '')));
  h.push(dosKpis([
    dosFin(a.bb_vs_sbc) ? dosKpi({ k: 'Buybacks vs stock comp', v: dosXx(a.bb_vs_sbc, 1), tone: a.bb_vs_sbc < 1 ? 'a' : '' }) : '',
    dosFin(a.payout) ? dosKpi({ k: 'Dividend payout', v: dosPct(a.payout, 0) + ' of profit', sub: dosFin(a.div_cover) ? `covered ${dosXx(a.div_cover, 1)}` : '' }) : '',
    dosFin(a.div_yield) ? dosKpi({ k: 'Dividend yield', v: dosPct(a.div_yield, 2) }) : '',
    dosFin(a.roic_spread) ? dosKpi({ k: 'ROIC − cost of capital', v: dosNum(a.roic_spread, 1, ' pp'), tone: a.roic_spread < 0 ? 'r' : 'g' }) : '',
    dosFin(a.gw_pct) ? dosKpi({ k: 'Goodwill (M&A reliance)', v: dosPct(a.gw_pct, 1) + ' of assets' }) : '',
    dosFin(a.debt_raised_pct) ? dosKpi({ k: 'New debt, last year', v: dosPct(a.debt_raised_pct, 1) + ' of revenue' }) : '',
  ]));
  const mg = dosArr(t('mgmt')).filter(m => m && m.name);
  if (mg.length) {
    const yNow = new Date(dosToday()).getUTCFullYear();
    const mx = Math.max(1, ...mg.map(m => (dosFin(m.since) ? yNow - m.since : dosYear(m.since) ? yNow - dosYear(m.since) : 0)));
    h.push(dosPic('Who runs it <span class="muted">· years in the seat</span>', dosCapList(mg, m => {
      const s = dosFin(m.since) ? m.since : dosYear(m.since), yrs = s ? Math.max(0, yNow - s) : null;
      return `<div class="dos-br"><span class="dos-bl"><b>${dosX(m.name)}</b> <span class="muted">${dosX(m.role || '')}</span>${m.founder ? ' ' + dosChip('founder', 'b') : ''}</span><span class="dos-bt">${dosFin(yrs) ? `<i class="dos-f-b" style="width:${dosClamp(yrs / mx * 100, 2, 100).toFixed(1)}%"></i><b>${s ? 'since ' + s : ''}</b>` : ''}</span></div>`;
    })));
  }
  const cred = t('credibility'); if (cred) h.push(dosTxtItem(cred, 'Track record'));
  const cr = dosObj(t('cred'));
  if (dosFin(cr.hit) && dosFin(cr.graded) && cr.graded > 0) h.push(dosPic(`Guidance hit rate <span class="muted">· ${dosX(cr.basis || '')}</span>`, dosBars([{ lab: `hit ${dosN(cr.hit)} of ${dosN(cr.graded)}`, v: cr.hit / cr.graded * 100, txt: dosPct(cr.hit / cr.graded * 100, 0), cls: cr.hit / cr.graded >= 0.75 ? 'dos-f-g' : 'dos-f-a' }], { max: 100 })));
  const ins = dosObj(t('insider'));
  if (Object.keys(ins).length) h.push(dosPic(`Insiders${dosTagC(ins.tag)}${dosSrcRef(R, ins.src)}`, dosKpis([dosFin(ins.own_pct) ? dosKpi({ k: 'Own', v: dosPct(ins.own_pct, 1) }) : '', dosFin(ins.vote_pct) ? dosKpi({ k: 'Votes', v: dosPct(ins.vote_pct, 0) }) : '', dosFin(ins.net_12m) ? dosKpi({ k: 'Net bought, 12 months', v: dosUsd(ins.net_12m, true) }) : '']) + [typeof ins.net_12m === 'string' ? dosTxtItem(ins.net_12m, 'Net, 12 months') : '', ins.note ? dosTxtItem(ins.note, 'Note') : ''].join('')));
  const pay = dosArr(t('pay_tied_to'));
  if (pay.length) h.push(dosPic('Pay is tied to', `<div class="dos-chips">${pay.map(p => (typeof p === 'string' ? dosChip(dosX(p), 'b') : '')).join('')}</div>`));
  const pw = t('pay_tied_to_why'); if (pw) h.push(dosTxtItem(pw, 'Pay'));
  const fl = dosArr(t('flags'));
  if (fl.length) h.push(dosSub('Governance flags', dosCapList(fl, f => (typeof f === 'string' ? dosTap(dosChip(dosX(f), 'a'), '', 'dos-grow') : f && typeof f === 'object' ? dosTap(`${dosChip(dosX(f.flag || f.k || 'flag'), 'a')}${dosSrcRef(R, f.src)}`, f.note ? `<p>${dosRich(f.note)}</p>` : '', 'dos-grow') : ''))));
  const sh = dosArr(a.spread_hist);
  if (sh.length === 4 && dosFin(sh[1]) && dosFin(sh[3])) h.push(`<p class="dos-legend">ROIC − WACC ${dosNum(sh[1], 1, ' pp')} on ${dosDate(sh[0])} → ${dosNum(sh[3], 1, ' pp')} on ${dosDate(sh[2])}</p>`);
  return h.join('');
}
function dosL14(R, L, t) {
  const a = dosObj(L.auto), h = [], items = [];
  const nx = dosObj(a.next);
  if (nx.date) items.push({ date: nx.date, what: `Next results (${nx.conf === 'confirmed' ? 'confirmed' : 'projected'})` });
  for (const d of dosArr(a.dates)) if (Array.isArray(d) && d[0] && d[1] && !(nx.date && d[0] === nx.date)) items.push({ date: d[0], what: d[1] });
  if (a.lockup) items.push({ date: typeof a.lockup === 'string' ? a.lockup : dosObj(a.lockup).date, what: 'IPO lock-up ends' });
  for (const d of dosArr(t('dates'))) if (d && (d.what || d.date)) items.push(d);
  for (const g of dosArr(dosRs(R, 'L08').gates)) if (g && g.date && String(g.status || 'pending') === 'pending' && dosWhen(g.date)[0] !== null && dosWhen(g.date)[0] >= dosToday()) items.push({ date: g.date, what: g.what, threshold: g.threshold, src: g.src, _m: g._m });
  const seen = new Set(), uniq = items.filter(x => { const k = dosNorm(x.date) + '|' + dosNorm(x.what); if (seen.has(k)) return false; seen.add(k); return true; });
  if (uniq.length) h.push(dosPic(`Dated checks <span class="muted">· nearest first</span>${dosFin(a.due12) && a.due12 > 0 ? ' ' + dosChip(`${dosUsd(a.due12)} of debt due within 12 months`, 'a') : ''}`, dosRail(R, uniq)));
  const w = dosArr(t('watch')).filter(x => x && x.metric);
  const thCard = x => {
    const thr = x.threshold != null && x.threshold !== '' ? String(x.threshold) : dosFin(x.lo) ? dosVal(x.lo, x.unit) + (dosFin(x.hi) && x.hi !== x.lo ? '–' + dosVal(x.hi, x.unit) : '') : '';
    return `<div class="dos-tap dos-thc">${dosTapBtn(`<span class="dos-thm">${dosX(x.metric)}</span><b class="dos-tht">${dosX(thr)}</b><span class="dos-thx">${dosX(dosLabel(x.means || '', 7))}</span>${dosSrcRef(R, x.src)}`)}${dosXp(x.means ? `<p><span class="dos-xk">What it means</span> ${dosRich(x.means)}</p>` : '')}</div>`;
  };
  const [wS, wM] = dosSplit(w);
  if (w.length) h.push(dosPic('Numbers that change the view', `<div class="dos-thr">${wS.map(thCard).join('')}</div>${dosMoreFold(wM, thCard, 'dos-thr')}`));
  const gn = t('guide_note'); if (gn) h.push(dosTxtItem(gn, 'Guidance'));
  return h.join('');
}
const DOS_LENS_FN = { L01: dosL01, L02: dosL02, L03: dosL03, L04: dosL04, L05: dosL05, L06: dosL06, L07: dosL07, L08: dosL08, L09: dosL09, L10: dosL10, L11: dosL11, L12: dosL12, L13: dosL13, L14: dosL14 };

/* ═══════════════════ the lens card ═══════════════════ */
function dosDeepHtml(R, lid) {
  let list = (DOS_DEEP[lid] || []).filter(d => d[2] !== 'opt' || dosBtnOn(d[0]));
  if (DOS_CASE_LENS.has(lid) && dosBtnOn('case')) list = [['case', 'Case']].concat(list);
  if (!list.length) return '';
  return `<span class="dos-deeps"><span class="dos-dk">Deep dive</span>${list.slice(0, 2).map(([sec, lab, , fsub, face]) => `<a href="#" class="dos-deep" data-cvsec="${sec}"${fsub ? ` data-dos-fsub="${fsub}"` : ''}${face ? ` data-cvface-to="${face}"` : ''}>${dosX(lab)} →</a>`).join('')}</span>`;
}
function dosSrcChip(L) {
  if (!L.src) return dosChip('auto', 'n', 'Computed from data already on the platform');
  const mods = String(L.src).split('+').map(m => { const [k, v] = m.split(':'); return (DOS_MOD[k] || k) + (v ? ' ' + v : ''); });
  return dosChip(`${dosX(mods.join(' + '))}${L.as_of ? ' · ' + dosDate(L.as_of) : ''}`, 'b', 'Where the researched layer comes from');
}
const DOS_NA_LAB = { ocf_ebitda: 'Operating cash ÷ EBITDA', ex_div: 'Ex-dividend date', fin: 'Commitments', gm: 'Gross margin', fcf: 'Free cash flow', tests: 'Balance-sheet tests', sbc: 'Stock comp', si: 'Short interest', iv: 'Options IV', rating: 'Credit rating', mat: 'Maturity table', riv: 'Named rivals', int_cover: 'Interest cover', inc_m: 'Incremental margin' };
function dosNotesHtml(R, lid, L) {
  const items = [];
  if (L.auto_why) items.push(`<p><span class="dos-xk">Auto layer</span> ${dosX(L.auto_why)}</p>`);
  if (L.read_auto && L.read_auto !== L.read) items.push(`<p><span class="dos-xk">Auto read</span> ${dosX(L.read_auto)}</p>`);
  const nt = dosObj(dosMetaG().na_txt);
  for (const [f, code] of Object.entries(dosObj(L.na))) items.push(`<p><span class="dos-xk">Not available · ${dosX(DOS_NA_LAB[f] || dosHum(f))}</span> ${dosX(nt[code] || code)}</p>`);
  const notes = dosObj(dosMetaG().notes);
  for (const [k, v] of Object.entries(notes)) if (k.indexOf(lid + '.') === 0 && typeof v === 'string') items.push(`<p><span class="dos-xk">Method · ${dosX(k.slice(4))}</span> ${dosX(v)}</p>`);
  const ids = dosSrcIds(L.res);
  const S = dosSrcList(R), list = [];
  S.forEach((s, i) => { if (s && ids.has(String(s.id))) list.push([i + 1, s]); });
  const src = list.map(([n, s]) => { const u = dosSafeUrl(s.u || s.url), tt = s.t || s.title || u || ''; return `<li value="${n}">${u ? `<a href="${dosX(u)}" target="_blank" rel="noopener">${dosX(tt)}</a>` : dosX(tt)}${s.d || s.date ? ` <span class="muted">· ${dosDate(s.d || s.date)}</span>` : ''}${s.kind ? ` <span class="muted">· ${dosX(s.kind)}</span>` : ''}</li>`; }).join('');
  if (!items.length && !src) return '';
  return `<details class="cv-more dos-notes"><summary>${list.length ? `Notes &amp; sources (${list.length})` : `Notes (${items.length})`}</summary><div class="cv-more-b">${items.join('')}${src ? `<ol class="dos-srcs">${src}</ol>` : ''}</div></details>`;
}
function dosSlotsHtml(R, lid, L) {                   // research slots still open for this lens (L02 lists its archetype KPIs itself)
  if (L.st === 'R' || lid === 'L02') return '';
  const todo = dosLensMeta(lid).todo, ar = dosArch(R);
  /* the archetype says what matters here (DOSSIER_SPEC §3): commitments to look for (L07), the case drivers (L10) */
  const hint = lid === 'L07' && ar.look_for ? ['look for', String(ar.look_for).split(/,\s*/)] : lid === 'L10' && ar.drivers ? ['case drivers', String(ar.drivers).split(/;\s*/)] : null;
  const hh = hint && hint[1].filter(Boolean).length ? `<div class="dos-slots"><span class="dos-slk">${dosX(`${ar.label || 'This archetype'} · ${hint[0]}`)}</span>${hint[1].filter(Boolean).map(x => `<span class="dos-slot">${dosX(x)}</span>`).join('')}</div>` : '';
  if (!todo.length) return hh;
  return hh + dosTap(`<span class="dos-slk">${L.st === 'r' ? 'Research due again' : 'Not researched yet'}</span><span class="dos-ss">${todo.length} slot${todo.length === 1 ? '' : 's'}</span>`, `<div class="dos-slots">${todo.map(s => `<span class="dos-slot">${dosX(s)}</span>`).join('')}</div>`, 'dos-slotap');
}
function dosLensBody(R, lid) {
  const L = dosL(R, lid), res = dosObj(L.res), t = dosTaker(res);
  let body = '';
  try { body = DOS_LENS_FN[lid](R, L, t); } catch (e) { console.error('360° tab ' + lid, e); body = '<p class="cv-note">This lens could not be drawn.</p>'; }
  const rest = t.rest().filter(k => !DOS_SKIP.has(k) && res[k] !== null && res[k] !== undefined && res[k] !== '');
  if (rest.length) body += rest.map(k => dosTry(() => dosGen(R, k, res[k], 0), '')).join('');
  const miss = dosMissing(res, body);
  if (miss.length) body += dosSub('More from the research', miss.map(x => dosTxtItem(x)).join(''));
  return body;
}
function dosLensCard(R, lid) {
  const L = dosL(R, lid), lm = dosLensMeta(lid), st = DOS_ST[L.st] ? L.st : 'N';
  const why = L.why || (st === 'N' && !L.read ? 'no data in the 360° file for this lens' : '');
  return `<section class="cv-card dos-lens" id="dos-${lid}" data-lens="${lid}">
    <header class="dos-lh"><h4><span class="dos-lid">${lid}</span>${dosX(lm.label)}</h4>${dosStChip(st, why)}${dosSrcChip(L)}${dosDeepHtml(R, lid)}</header>
    <p class="dos-q">${dosX(lm.q)}</p>
    ${L.read ? `<p class="dos-read">${dosRich(L.read)}</p>` : ''}${why && st !== 'R' ? `<p class="dos-why">${st === 'N' ? 'Missing' : st === 'P' ? 'Partial' : 'Note'}: ${dosX(why)}</p>` : ''}
    ${dosLensBody(R, lid)}
    ${dosSlotsHtml(R, lid, L)}
    ${dosNotesHtml(R, lid, L)}
  </section>`;
}

/* ═══════════════════ Summary ═══════════════════ */
function dosMini(R, lid) {                           // the tile's small picture, from the auto fields
  const a = dosA(R, lid), rs = dosRs(R, lid);
  const bar = (v, mx, cls) => `<span class="dos-mb"><i class="${cls || 'dos-f-b'}" style="width:${dosClamp(Math.abs(v) / (mx || 1) * 100, 2, 100).toFixed(0)}%"></i></span>`;
  switch (lid) {
    case 'L01': return dosFin(a.rev) ? `<span class="dos-mv">${dosUsd(a.rev)}</span>${dosArrow(a.rev_g, dosPct(a.rev_g, 0, true))}${dosFin(a.gm) ? `<span class="dos-ml">GM ${dosPct(a.gm, 0)}</span>${bar(a.gm, 100)}` : ''}` : '';
    case 'L02': return dosFin(a.roic) && dosFin(a.wacc) ? `<span class="dos-ml">ROIC ${dosPct(a.roic, 0)}</span>${bar(a.roic, Math.max(a.roic, a.wacc, 1), a.roic >= a.wacc ? 'dos-f-g' : 'dos-f-r')}<span class="dos-ml">WACC ${dosPct(a.wacc, 0)}</span>${bar(a.wacc, Math.max(a.roic, a.wacc, 1), 'dos-f-n')}` : dosFin(a.gm) ? `<span class="dos-ml">GM ${dosPct(a.gm, 0)}</span>${bar(a.gm, 100)}` : dosArr(rs.kpis).length ? `<span class="dos-ml">${dosN(dosArr(rs.kpis).length)} KPIs</span>` : '';
    case 'L03': return Array.isArray(a.gm_rank) ? `${dosDots(a.gm_rank[0], a.gm_rank[1])}<span class="dos-ml">GM #${dosX(a.gm_rank[0])} of ${dosX(a.gm_rank[1])}</span>` : (dosObj(rs.moat).grade || dosObj(a.prof_moat).w) ? `<span class="dos-ml">${dosX(dosObj(rs.moat).grade || a.prof_moat.w)} moat</span>` : '';
    case 'L04': return dosArr(a.tests).length ? `<span class="dos-tests dos-tests-mini">${dosArr(a.tests).map(x => `<i class="dos-tc-${Array.isArray(x) && ['g', 'a', 'r'].includes(x[1]) ? x[1] : 'n'}"></i>`).join('')}</span>` : '';
    case 'L05': { const w = dosObj(a.wf), xs = [['NI', w.ni], ['OCF', w.ocf], ['FCF', w.fcf], ['−SBC', w.fcf_sbc]].filter(x => dosFin(x[1])); const mx = Math.max(1e-9, ...xs.map(x => Math.abs(x[1]))); return xs.length ? `<span class="dos-mcols">${xs.map(([k, v]) => `<span><i class="${v < 0 ? 'dos-f-r' : 'dos-f-b'}" style="height:${dosClamp(Math.abs(v) / mx * 100, 6, 100).toFixed(0)}%"></i><em>${k}</em></span>`).join('')}</span>` : ''; }
    case 'L06': { const due = dosFin(a.due24) ? a.due24 : a.due12, dl = dosFin(a.due24) ? 'due 24 m' : 'due 12 m'; return dosFin(due) && dosFin(a.cash) ? `<span class="dos-ml">${dl} ${dosUsd(due)}</span>${bar(due, Math.max(due, a.cash, 1), due > a.cash ? 'dos-f-r' : 'dos-f-a')}<span class="dos-ml">cash ${dosUsd(a.cash)}</span>${bar(a.cash, Math.max(due, a.cash, 1), 'dos-f-g')}` : dosFin(a.nd_ebitda) ? `<span class="dos-ml">net debt ${dosXx(a.nd_ebitda, 1)} EBITDA</span>` : ''; }
    case 'L07': { const firm = xs => dosArr(xs).reduce((s, x) => s + (x && dosFin(x.amt) && !x.cls ? x.amt : 0), 0), to = dosFin(a.t_to) ? a.t_to : firm(a.to), by = dosFin(a.t_by) ? a.t_by : firm(a.by); const mx = Math.max(to, by, 1e-9); return to || by ? `<span class="dos-m2"><span>${by ? `<i class="dos-f-a" style="width:${(by / mx * 100).toFixed(0)}%"></i>` : ''}</span><span>${to ? `<i class="dos-f-g" style="width:${(to / mx * 100).toFixed(0)}%"></i>` : ''}</span></span><span class="dos-ml">by ${dosUsd(by)} · to ${dosUsd(to)}</span>` : dosArr(rs.ledger).length ? `<span class="dos-ml">${dosN(dosArr(rs.ledger).length)} ledger items</span>` : ''; }
    case 'L08': { const f = dosObj(a.fund); if (f.kind === 'range' && dosFin(f.cover_lo)) return `<span class="dos-ml">${dosXx(f.cover_lo, 2)} to ${dosFin(f.cover_hi) ? dosXx(f.cover_hi, 2) : 'fully'} covered</span>`; return dosFin(f.cover_x) ? `${dosMeter(f.cover_x, 3, 1, '1× = sources cover uses', f.cover_x < 1 ? 'dos-f-r' : f.cover_x < 1.2 ? 'dos-f-a' : 'dos-f-g')}<span class="dos-ml">${dosXx(f.cover_x, 2)} covered</span>` : ''; }
    case 'L09': { if (!dosFin(a.req_cagr)) return ''; const did = dosFin(a.base) ? a.base : a.d3_rev; const lo = Math.min(0, a.req_cagr, did || 0), hi = Math.max(a.req_cagr, did || 0, 1), X = v => dosClamp((v - lo) / ((hi - lo) || 1) * 92 + 4, 0, 100).toFixed(0); return `<span class="dos-mlad"><i class="need" style="left:${X(a.req_cagr)}%"></i>${dosFin(did) ? `<i class="did" style="left:${X(did)}%"></i>` : ''}</span><span class="dos-ml">needs ${dosPct(a.req_cagr, 0)} · did ${dosPct(did, 0)}</span>`; }
    case 'L10': { const M = dosFanModel(R); if (!M || !M.ser.length) return ''; const vs = M.ser.map(s => s.v).concat(dosFin(M.need) ? [M.need] : []); const lo = Math.min(...vs), hi = Math.max(...vs), X = v => dosClamp((v - lo) / ((hi - lo) || 1) * 92 + 4, 0, 100).toFixed(0); return `<span class="dos-mlad">${M.ser.map(s => `<i class="p" style="left:${X(s.v)}%"></i>`).join('')}${dosFin(M.need) ? `<i class="need" style="left:${X(M.need)}%"></i>` : ''}</span><span class="dos-ml">${M.kind === 'paths' ? 'paths' : 'cases'} ${dosUsd(lo)}–${dosUsd(hi)}</span>`; }
    case 'L11': return dosFin(a.si_pct) ? `<span class="dos-ml">short ${dosPct(a.si_pct, 1)}</span>${dosMeter(a.si_pct, 30, 10, '10% of float', a.si_pct >= 10 ? 'dos-f-a' : 'dos-f-b')}${dosFin(a.iv_rv) ? `<span class="dos-ml">IV/RV ${dosXx(a.iv_rv, 2)}</span>` : ''}` : dosFin(a.rs_3m) ? `<span class="dos-ml">RS 3M ${dosNum(a.rs_3m, 1)}</span>` : '';
    case 'L12': { const n = dosArr(a.flags).length, nr = dosArr(rs.risks).length; return n || nr ? `<span class="dos-ml">${n ? `${dosN(n)} auto flag${n === 1 ? '' : 's'}` : 'no auto flag'}${nr ? ` · ${dosN(nr)} researched` : ''}</span>${n ? `<span class="dos-mflags">${'<i></i>'.repeat(Math.min(n, 8))}</span>` : ''}` : '<span class="dos-ml">no auto flag</span>'; }
    case 'L13': return dosFin(a.sh_chg) ? `<span class="dos-ml">shares ${dosPct(a.sh_chg, 0, true)} in ${dosN(a.sh_yrs || 3)} yrs</span>${bar(a.sh_chg, Math.max(Math.abs(a.sh_chg), 10), a.sh_chg <= 0 ? 'dos-f-g' : 'dos-f-r')}` : dosArr(rs.mgmt).length ? `<span class="dos-ml">${dosX(rs.mgmt[0].name || '')}</span>` : '';
    case 'L14': { const nx = dosObj(a.next); return nx.date ? `<span class="dos-mv">${dosDate(nx.date, true)}</span><span class="dos-ml">next print · ${dosCount(nx.date)}</span>` : ''; }
    default: return '';
  }
}
function dosVerdictParts(R) {                        // the builder's verdict line → chips, each opening its lens
  const parts = String((R && R.verdict) || '').split(' · ').map(s => s.trim()).filter(Boolean);
  return parts.map(p => {
    let lid = 'L09', tone = 'n';
    if (/^line .* since/i.test(p)) { lid = null; tone = 'a'; }
    else if (/next print/i.test(p)) { lid = 'L14'; tone = 'b'; }
    else if (/funded|funding gap|must refinance|^short\b/i.test(p)) { lid = 'L08'; const m = /([\d.]+)×/.exec(p); tone = /gap|^short/i.test(p) ? 'r' : /refinance/i.test(p) || (m && +m[1] < 1.2) ? 'a' : 'g'; }
    else if (/red tests?|backed by cash|stretched|balance-sheet growth|^watch/i.test(p)) { lid = 'L04'; tone = /backed by cash/i.test(p) ? 'g' : /balance-sheet growth/i.test(p) ? 'r' : 'a'; }
    else if (/bull|bear|base|\b2027\b|≈\s*(flat|trend|street)/i.test(p)) { lid = 'L10'; tone = />|above|more than/i.test(p) ? 'r' : /below|less/i.test(p) ? 'g' : 'b'; }
    else { lid = 'L09'; tone = /accepts a slowdown|priced low/i.test(p) ? 'g' : /accelerate|demanding|terminal|burns|credit|needs/i.test(p) ? 'a' : 'n'; }
    return { p, lid, tone };
  });
}
function dosCovHtml(R) {
  const st = String(R.status || '');
  const c = { R: 0, r: 0, A: 0, P: 0, N: 0 };
  const cells = DOS_LIDS.map((lid, i) => { const s = DOS_ST[st.charAt(i)] ? st.charAt(i) : 'N'; c[s]++; return `<button type="button" class="dos-cv dos-cv-${DOS_ST[s][1]}" data-dos-lens="${lid}" data-tip="${dosX(`${lid} ${dosLensMeta(lid).label}: ${DOS_ST[s][0]}`)}"><span>${lid.slice(1)}</span></button>`; }).join('');
  const filled = 14 - c.N, res = c.R + c.r;
  return `<div class="dos-cov"><div class="dos-covc" role="group" aria-label="Lens coverage">${cells}</div><p class="dos-covl"><b>${filled} of 14 lenses filled</b> · ${res} researched${c.r ? ` (${c.r} stale)` : ''} · ${c.A} auto · ${c.P} partial · ${c.N} missing</p></div>`;
}
function dosVerifyHtml(R) {                          // the owner's shared claims, checked against the filings
  const v = R.verify;
  const items = Array.isArray(v) ? v : dosArr(dosObj(v).items);
  const ck = dosObj(dosObj(v).checks);
  if (!items.length && !dosFin(ck.n)) return '';
  const tone = s => (/^(confirmed|verified)/i.test(s) ? 'g' : /^(corrected|close|superseded)/i.test(s) ? 'a' : /^(overstated|misread|wrong|not_in_filing)/i.test(s) ? 'r' : 'n');
  let h = '';
  if (items.length) h += dosCapList(items.filter(x => x && x.claim), x => dosTap(`${dosChip(dosX(x.verdict || 'unverified'), tone(x.verdict || ''))}<span class="dos-gl">${dosX(dosLabel(x.claim, 8))}</span>${dosSrcRef(R, x.src)}`, [dosLabel(x.claim, 8) !== x.claim ? `<p>${dosRich(x.claim)}</p>` : '', x.note ? `<p>${dosRich(x.note)}</p>` : ''].join(''), 'dos-grow'));
  if (dosFin(ck.n)) {
    const by = Object.entries(dosObj(ck.by)).filter(([, n]) => dosFin(n) && n > 0);
    h += `<div class="dos-mix">${by.map(([k, n]) => `<i class="dos-vf-${tone(k)}" style="width:${(n / ck.n * 100).toFixed(1)}%" data-tip="${dosX(`${dosHum(k)}: ${n}`)}"></i>`).join('')}</div><p class="dos-legend">${by.map(([k, n]) => `<span class="dos-vf dos-vf-${tone(k)}">${dosX(dosHum(k))} ${dosN(n)}</span>`).join(' ')} · ${dosN(ck.n)} claims${ck.as_of ? ' · ' + dosDate(ck.as_of) : ''}</p>`;
  }
  return `<section class="cv-card dos-verify"><h4>Claims checked <span class="muted">· against the filings</span></h4>${h}</section>`;
}
function dosSummaryHtml(S, R) {
  const vp = dosVerdictParts(R);
  const chips = vp.map(x => (x.lid ? `<button type="button" class="dos-vc dos-c-${x.tone}" data-dos-lens="${x.lid}">${dosRich(x.p)}</button>` : `<span class="dos-vc dos-c-${x.tone}">${dosRich(x.p)}</span>`)).join('');
  const due = R.due ? dosTap(dosChip('Research due', 'a'), dosArr(R.due_why).map(x => `<p>${dosX(x)}</p>`).join(''), 'dos-due') : '';
  const mods = Object.entries(dosObj(dosObj(R.research).modules)).map(([m, d]) => `${dosX(DOS_MOD[m] || (m.indexOf('lane:') === 0 ? '360° research ' + m.slice(5) : m))}${d ? ' · ' + dosDate(d) : ''}`);
  const tiles = DOS_GROUPS.map(([g, glab, lids]) => `<div class="dos-grp"><button type="button" class="dos-gh" data-dos-pg="${g}"><b>${g}</b> ${dosX(glab)} <span class="muted">→</span></button><div class="dos-tiles">${lids.map(lid => {
    const L = dosL(R, lid), lm = dosLensMeta(lid), st = DOS_ST[L.st] ? L.st : 'N';
    return `<button type="button" class="dos-tile dos-tile-${DOS_ST[st][1]}" data-dos-lens="${lid}" data-tip="${dosX(lm.q)}"><span class="dos-tn"><span class="dos-lid">${lid}</span>${dosX(lm.label)}${dosStChip(st, L.why)}</span><span class="dos-tq dos-xs">${dosX(lm.q)}</span><span class="dos-tm">${dosTry(() => dosMini(R, lid), '') || '<span class="dos-ml">—</span>'}</span><span class="dos-tr">${L.read ? dosRich(L.read) : dosX(L.why || 'no read yet')}</span></button>`;
  }).join('')}</div></div>`).join('');
  return `<section class="cv-card dos-sum">
    <div class="dos-verdict" role="list" aria-label="${dosX(R.verdict || '')}">${chips}${due}</div>
    ${dosCovHtml(R)}
    ${mods.length ? `<p class="dos-legend">Research on file: ${mods.join(' · ')}</p>` : ''}
    <div class="dos-grps">${tiles}</div>
  </section>${dosVerifyHtml(R)}`;
}

/* ═══════════════════ group pages, head, nav, guide ═══════════════════ */
function dosGroupHtml(S, R, g) {
  const G = DOS_GROUPS.find(x => x[0] === g);
  if (!G) return dosSummaryHtml(S, R);
  return `<div class="dos-gp"><p class="dos-gline"><b>${dosX(G[1])}</b> — ${dosX(DOS_GLINE[g] || '')}</p>${G[2].map(lid => dosLensCard(R, lid)).join('')}</div>`;
}
function dosHeadHtml(S, R) {
  const meta = dosMetaG(), ar = R ? dosArch(R) : {};
  const sub = R ? [`${dosX(ar.label || dosHum(R.arch || 'general'))} archetype`, R.per ? dosX(R.per) : '', meta.as_of ? `data to ${dosDate(meta.as_of)}` : '', R.rel ? `last report ${dosDate(R.rel)}` : ''].filter(Boolean).join(' · ') : '';
  const ln = R && Array.isArray(R.line) && R.line[0] ? `<p class="dos-line">${dosX(dosSym(S.symbol))} ${R.line[0] === 'gone' ? 'stopped trading' : dosX(R.line[0])}${R.line[1] ? ' on ' + dosDate(R.line[1]) : ''} — the file below is its last.</p>` : '';
  const via = R && R.via && typeof R.via === 'object' ? Object.entries(R.via).filter(([, s]) => s && s !== S.symbol) : [];
  const tw = R ? dosArr(R.twins).filter(s => s && s !== S.symbol) : [];
  return `<div class="dos-top"><h3>360° <span class="muted">— the whole company on one page: how it earns, the quality of its numbers, what it owes, what the price assumes, what to watch</span></h3>${sub ? `<span class="muted dos-asof" data-tip="${dosX(ar.drivers ? 'Drivers: ' + ar.drivers : '')}">${sub}</span>` : ''}</div>${ln}${via.length || tw.length ? `<p class="dos-legend">${via.length ? `Some facts read from another line of this company: ${[...new Set(via.map(([, s]) => s))].map(s => (dosInIdx(s) ? `<a href="#" data-cvgo="${dosX(s)}">${dosX(dosSym(s))}</a>` : dosX(s))).join(', ')}. ` : ''}${tw.length ? `Other lines: ${tw.map(s => (dosInIdx(s) ? `<a href="#" data-cvgo="${dosX(s)}">${dosX(dosSym(s))}</a>` : dosX(s))).join(', ')}.` : ''}</p>` : ''}`;
}
function dosTxt() { return dosLsGet(DOS_TXT_LS) === 'all' ? 'all' : 'pic'; }
function dosNavHtml(pg, R) {
  const m = dosTxt();
  const st = String(R.status || '');
  const dots = g => (DOS_GROUPS.find(x => x[0] === g) || ['', '', []])[2].map(lid => `<i class="dos-cv-${DOS_ST[st.charAt(DOS_LIDS.indexOf(lid))] ? DOS_ST[st.charAt(DOS_LIDS.indexOf(lid))][1] : 'n'}"></i>`).join('');
  return `<div class="dos-navrow"><div class="dos-pages" role="tablist" aria-label="360° pages">${DOS_PAGES.map(([id, lab]) => `<button type="button" role="tab" data-dos-pg="${id}" class="${id === pg ? 'on' : ''}" aria-selected="${id === pg}">${dosX(lab)}${id !== 'sum' ? `<span class="dos-pgd">${dots(id)}</span>` : ''}</button>`).join('')}</div><span class="dos-tools"><span class="dos-txt" role="group" aria-label="Research text on the page"><span class="dos-txl">Text</span>${[['pic', 'Off', 'Pictures and short labels; tap any item for its research text'], ['all', 'On', 'Every research sentence open under its picture']].map(([k, lab, tip]) => `<button type="button" data-dos-txt="${k}" class="${m === k ? 'on' : ''}" aria-pressed="${m === k}" data-tip="${dosX(tip)}">${lab}</button>`).join('')}</span><button type="button" class="dos-gbtn" data-dos-guide aria-expanded="false" aria-controls="dos-guide">ⓘ Guide</button></span></div>`;
}
function dosGuideHtml(R) {
  const meta = dosMetaG(), n = dosObj(meta.notes), sc = dosObj(meta.status_codes), ar = dosArch(R);
  const card = (k, html) => (html ? `<div class="dos-gc"><b>${dosX(k)}</b>${html}</div>` : '');
  return `<aside class="dos-guide" id="dos-guide" hidden>${[
    card('Statuses', `<p>${Object.keys(DOS_ST).map(s => `${dosStChip(s)} ${dosX(sc[s] || '')}`).join('<br>')}</p>`),
    card('The case date', '<p>One date for every company: the end of 2027. Company goals with other dates stay as dated gates; a module with its own horizon (the Case file’s 2030, the earnings deep dive’s next four quarters) shows as a labelled note.</p>'),
    card('Inverted framing', '<p>No value for the stock is printed. The reverse DCF solves the growth today’s price needs; that requirement is placed among the end-2027 reference paths or the researched cases ("the price needs ≈ the base case").</p>'),
    card('Reference paths', n['L10.paths'] ? `<p>${dosX(n['L10.paths'])}</p>` : ''),
    card('What the price needs', n['L09.need'] ? `<p>${dosX(n['L09.need'])}</p>` : ''),
    card('The 24-month funding test', n['L08.fund'] ? `<p>${dosX(n['L08.fund'])}</p>` : ''),
    card('Profit to cash', n['L05.wf'] ? `<p>${dosX(n['L05.wf'])}</p>` : ''),
    card('Capital allocation', n['L13.alloc3'] ? `<p>${dosX(n['L13.alloc3'])}</p>` : ''),
    card('Tags on researched numbers', `<p>${Object.entries(DOS_TAGS).map(([k, v]) => `${dosTagC(k)} ${dosX(v)}`).join('<br>')}</p>`),
    card('Money', n.money ? `<p>${dosX(n.money)}</p>` : ''),
    card(`This archetype: ${ar.label || 'general'}`, ar.label ? `<p>Unit KPIs: ${dosX(dosArr(ar.kpis).join(' · '))}</p><p>Case drivers: ${dosX(ar.drivers || '')}</p><p>Commitments to look for: ${dosX(ar.look_for || '')}</p>` : ''),
    card('Percentile strips', '<p>A strip under a number places the company within its sector in its own market: 100 = most attractive, the orange tick is the median.</p>'),
  ].join('')}</aside>`;
}
function dosNoRecHtml(S) {
  const ok = !!DOS.meta;
  return `<section class="cv-card dos-norec"><p class="cv-note">${ok ? `No 360° file for <b>${dosX(dosSym(S.symbol))}</b> yet — the nightly build covers every listing on the tape; this line is not in it.` : 'The 360° data could not be loaded. It is rebuilt every night after the close.'}</p>${ok ? '<p class="cv-note">The <a href="#" data-cvboard="dossier">360° coverage</a> board on All companies lists every company that has one.</p>' : ''}</section>`;
}

/* ═══════════════════ paint · render · redraw · events ═══════════════════ */
function dosVisible(box) {
  if (typeof CV === 'object' && CV && typeof CV.sec === 'string') return CV.sec === 'dossier';
  return !!(box && box.offsetParent !== null);
}
function dosHashPg() {                               // the page a pasted link (or the boot link) asks for: &dpage=<id>
  const rd = h => { const m = /[&?]dpage=([A-Za-z]+)/.exec(String(h || '')); return m && DOS_PAGES.some(p => p[0] === m[1]) ? m[1] : null; };
  let v = typeof location !== 'undefined' ? rd(location.hash) : null;
  if (!v && !DOS.bootRead && typeof window !== 'undefined') v = rd(window.CV_BOOT_HASH);
  DOS.bootRead = true;
  return v;
}
function dosSyncHash() {                             // keep &dpage= in this history entry while the 360° tab shows (company.js drops it on a tab switch)
  if (typeof history === 'undefined' || !history.replaceState || typeof location === 'undefined') return;
  if (typeof CV !== 'object' || !CV || CV.sec !== 'dossier' || !CV.open) return;
  const h = location.hash || '';
  if (!/^#company=/.test(h)) return;
  const base = h.replace(/&dpage=[A-Za-z]*/g, ''), want = DOS.pg && DOS.pg !== 'sum' ? base + '&dpage=' + DOS.pg : base;
  if (want !== h) { try { history.replaceState(history.state, '', want); } catch (e) { /* file:// */ } }
}
function dosDrawCharts() {                           // SVG at the panel's real pixel width
  const R = DOS.S ? dosRec(DOS.S.symbol) : null;
  if (!R || typeof document === 'undefined' || !document.querySelectorAll) return;
  document.querySelectorAll('#cv-dos-more [data-dos-fan]').forEach(el => {
    const w = el.clientWidth || (el.parentNode && el.parentNode.clientWidth) || 640;
    if (!w) return;
    if (el.dataset.w === String(w) && el.innerHTML) return;
    el.dataset.w = String(w);
    el.innerHTML = dosTry(() => dosFanSvg(R, w), '');
  });
}
function dosObserve(wrap) {
  if (DOS.ro || typeof ResizeObserver === 'undefined' || !wrap) return;
  DOS.ro = new ResizeObserver(es => {
    const w = es && es[0] && es[0].contentRect ? Math.round(es[0].contentRect.width) : 0;
    if (!w || w === DOS.roW) return;
    DOS.roW = w;
    clearTimeout(DOS.rzT); DOS.rzT = setTimeout(() => dosTry(dosDrawCharts), 90);
  });
  DOS.ro.observe(wrap);
}
function dosPaint() {
  const box = dosEl('cv-dos'), S = DOS.S;
  if (!box || !S) return;
  const R = dosRec(S.symbol);
  const pg = DOS_PAGES.some(p => p[0] === DOS.pg) ? DOS.pg : 'sum';
  DOS.pg = pg;
  box.innerHTML = dosHeadHtml(S, R) + (R ? dosNavHtml(pg, R) + dosGuideHtml(R) : '');
  const html = !R ? dosNoRecHtml(S) : dosTry(() => (pg === 'sum' ? dosSummaryHtml(S, R) : dosGroupHtml(S, R, pg)), '<section class="cv-card"><p class="cv-note">This page could not be drawn.</p></section>');
  let wrap = dosEl('cv-dos-more');
  if (wrap && box.nextElementSibling !== undefined && box.nextElementSibling !== wrap && wrap.remove) { wrap.remove(); wrap = null; }   // an old copy from a repaint of the page
  if (!wrap && typeof document !== 'undefined' && document.createElement && box.after) { wrap = document.createElement('div'); wrap.id = 'cv-dos-more'; box.after(wrap); }
  if (!wrap) return;
  wrap.innerHTML = html;
  if (wrap.classList) wrap.classList.toggle('dos-all', dosTxt() === 'all');
  box.dataset.dosSym = S.symbol;
  dosBind(box); dosBind(wrap);
  dosObserve(wrap);
  dosTry(dosDrawCharts);
  if (typeof requestAnimationFrame === 'function') requestAnimationFrame(() => dosTry(dosDrawCharts));
  if (DOS.lensTo) {
    const id = DOS.lensTo; DOS.lensTo = null;
    const card = dosEl('dos-' + id);
    if (card) { if (card.classList) { card.classList.add('dos-hl'); setTimeout(() => card.classList.remove('dos-hl'), 1600); } if (card.scrollIntoView) card.scrollIntoView({ block: 'start', behavior: 'smooth' }); }
  }
  dosSyncHash();
}
function dosRender(S, peers) {
  const box = dosEl('cv-dos');
  if (!box || !S) return;
  if (!DOS.S || DOS.S.symbol !== S.symbol) { DOS.pg = null; DOS.lensTo = null; }
  DOS.S = S;
  if (!dosVisible(box)) return;                    // nothing is fetched until the 360° tab shows (dosRedraw paints then)
  if (box.dataset.dosSym === S.symbol && dosEl('cv-dos-more')) { dosSyncHash(); return; }   // already painted for this company
  const hp = dosHashPg();
  if (hp) DOS.pg = hp;
  else if (!DOS.pg) DOS.pg = DOS.nextPg || dosLsGet(DOS_LS) || 'sum';
  DOS.nextPg = null;
  const tok = ++DOS.tok;
  if (!dosRec(S.symbol)) box.innerHTML = '<h3>360°</h3><div class="cv-skel">Loading the 360° view…</div>';
  /* painted after the call that asked (a microtask at least): the Case / AI models buttons are settled by then */
  dosLoadRec(S.symbol).then(() => { if (tok === DOS.tok && DOS.S === S) dosTry(dosPaint); })
    .catch(e => { console.error('360° tab', e); if (tok === DOS.tok) box.innerHTML = '<h3>360°</h3><p class="cv-note">The 360° data could not be loaded.</p>'; });
  void peers;
}
function dosRedraw() {
  const S = typeof CV === 'object' && CV ? CV.S : DOS.S, box = dosEl('cv-dos');   // no company resolved yet: cvSecEarly paints it once it is
  if (!S || !box || !dosVisible(box)) return;
  if (box.dataset.dosSym !== S.symbol || !dosEl('cv-dos-more')) { dosRender(S, null); return; }   // first showing of the tab for this company
  dosTry(dosDrawCharts);
  dosSyncHash();
}
function dosScrollTop() {
  const el = typeof CV === 'object' && CV ? CV.el : null, box = dosEl('cv-dos');
  if (!el || !box || !box.getBoundingClientRect) return;
  const bar = el.querySelector('.cv-top'), y = box.getBoundingClientRect().top - el.getBoundingClientRect().top + el.scrollTop - (bar ? bar.offsetHeight : 0) - 6;
  if (el.scrollTop > y) el.scrollTop = Math.max(0, y);
}
function dosGoPage(pg) {
  if (!DOS.S || !DOS_PAGES.some(p => p[0] === pg)) return;
  DOS.pg = pg; dosLsSet(DOS_LS, pg);
  dosTry(dosPaint);
  dosScrollTop();
}
function dosGoLens(lid) {
  const G = DOS_GROUPS.find(g => g[2].includes(lid));
  if (!G || !DOS.S) return;
  DOS.lensTo = lid;
  if (DOS.pg !== G[0]) { DOS.pg = G[0]; dosLsSet(DOS_LS, G[0]); }
  dosTry(dosPaint);
}
function dosTxtSet(mode) {
  dosLsSet(DOS_TXT_LS, mode);
  const wrap = dosEl('cv-dos-more');
  if (wrap && wrap.classList) wrap.classList.toggle('dos-all', mode === 'all');
  if (typeof document !== 'undefined' && document.querySelectorAll) document.querySelectorAll('[data-dos-txt]').forEach(b => { const on = b.dataset.dosTxt === mode; b.classList.toggle('on', on); b.setAttribute('aria-pressed', String(on)); });
}
function dosClick(e) {
  const t = e.target && e.target.closest ? e.target : null;
  if (!t) return;
  const fs = t.closest('[data-dos-fsub]');
  if (fs) {                                          // a Financials view: wished for now, opened once company.js has switched the tab
    const f = fs.dataset.dosFsub, sym = DOS.S && DOS.S.symbol;
    if (typeof FIN === 'object' && FIN) FIN.want = [f];
    setTimeout(() => { if (typeof FIN === 'object' && FIN && FIN.S && FIN.S.symbol === sym && typeof finGo === 'function') dosTry(() => finGo(f, true)); }, 0);
    return;                                          // the layer's [data-cvsec] handler switches the tab
  }
  if (t.closest('[data-cvsec], [data-cvgo], [data-cvboard], a[target="_blank"]')) return;
  const tp = t.closest('[data-dos-tap]');
  if (tp) { const c = tp.closest('.dos-tap'); if (!c) return; const open = c.classList.toggle('open'); tp.setAttribute('aria-expanded', String(open)); return; }
  const rk = t.closest('[data-dos-risk]');
  if (rk) {
    const sec = rk.closest('.dos-lens'), it = sec && sec.querySelector(`.dos-tap[data-n="${rk.dataset.dosRisk}"]`);
    if (it) { it.classList.add('open'); const b = it.querySelector('[data-dos-tap]'); if (b) b.setAttribute('aria-expanded', 'true'); if (it.scrollIntoView) it.scrollIntoView({ block: 'nearest' }); }
    return;
  }
  const ln = t.closest('[data-dos-lens]');
  if (ln) { e.preventDefault(); dosGoLens(ln.dataset.dosLens); return; }
  const pg = t.closest('[data-dos-pg]');
  if (pg) { e.preventDefault(); dosGoPage(pg.dataset.dosPg); return; }
  const tx = t.closest('[data-dos-txt]');
  if (tx) { dosTxtSet(tx.dataset.dosTxt === 'all' ? 'all' : 'pic'); return; }
  const gd = t.closest('[data-dos-guide]');
  if (gd) { const g = dosEl('dos-guide'); if (g) { g.hidden = !g.hidden; gd.setAttribute('aria-expanded', String(!g.hidden)); } }
}
function dosBind(root) {
  if (!root || !root.dataset || root.dataset.dosBound || !root.addEventListener) return;
  root.dataset.dosBound = '1';
  root.addEventListener('click', dosClick);
}
if (typeof window !== 'undefined' && window.addEventListener) window.addEventListener('resize', () => { if (DOS.S && !DOS.ro) { clearTimeout(DOS.rzT); DOS.rzT = setTimeout(() => dosTry(dosDrawCharts), 120); } });

/* ═══════════════════ the 360° coverage board on the All companies tab ═══════════════════
   company.js draws one chip line from window.CV_BOARDS and calls render(el, S) into an empty div when the board is first
   shown or the company changes (S = the open company, highlighted), redraw() each time it shows again. index.json is
   fetched only then. Every company × the 14 lenses as status-coloured cells, filters by market / archetype / status, a
   status filter per lens column (▾), and the ranked research-next queue. A row opens that company on its 360° tab. */
function dosBrd() {
  if (!DOS.brd) {
    let s = {};
    try { s = JSON.parse(dosLsGet(DOS_BRD_LS) || '{}') || {}; } catch (e) { s = {}; }
    DOS.brd = { mkt: typeof s.mkt === 'string' ? s.mkt : '*', arch: typeof s.arch === 'string' ? s.arch : '*', st: typeof s.st === 'string' ? s.st : '*',
      sort: typeof s.sort === 'string' ? s.sort : 'mcap', sd: s.sd === 1 ? 1 : -1, f: {}, q: '', n: DOS_BN, qn: DOS_QN, menu: null };
  }
  return DOS.brd;
}
function dosBrdSave() { const C = dosBrd(); dosLsSet(DOS_BRD_LS, JSON.stringify({ mkt: C.mkt, arch: C.arch, st: C.st, sort: C.sort, sd: C.sd })); }
function dosBoardRows() {
  const ix = typeof cvIndex === 'function' ? dosTry(() => cvIndex(), null) : null;
  if (DOS.rows && DOS.rowsOf === DOS.idx && (DOS.rowsIx || !ix)) return DOS.rows;
  const rows = [];
  for (const [sym, v] of Object.entries(dosObj(DOS.idx && DOS.idx.co))) {
    if (!Array.isArray(v)) continue;
    const m = ix && ix.get ? ix.get(sym) : null;
    rows.push({ sym, arch: typeof v[0] === 'string' ? v[0] : 'general', st: typeof v[1] === 'string' ? v[1] : '', nR: dosFin(v[2]) ? v[2] : 0, nA: dosFin(v[3]) ? v[3] : 0, nP: dosFin(v[4]) ? v[4] : 0, nN: dosFin(v[5]) ? v[5] : 0, due: !!v[6],
      name: (m && typeof m.name === 'string' && m.name) || '', mkt: (m && typeof m.region === 'string' && m.region) || '', mcap: m && dosFin(m.mcap) ? m.mcap : null });
  }
  DOS.rows = rows; DOS.rowsOf = DOS.idx; DOS.rowsIx = !!ix;
  return rows;
}
const DOS_BST = [['*', 'All'], ['res', 'Has research'], ['due', 'Research due'], ['gap', 'Has a missing lens'], ['full', 'No gaps']];
function dosBoardModel() {
  const C = dosBrd(), all = dosBoardRows(), q = C.q;
  let rows = all.filter(r => (C.mkt === '*' || r.mkt === C.mkt) && (C.arch === '*' || r.arch === C.arch)
    && (C.st === '*' || (C.st === 'res' ? r.nR > 0 : C.st === 'due' ? r.due : C.st === 'gap' ? r.nN > 0 : C.st === 'full' ? r.nN === 0 && r.nP === 0 : true))
    && (!q || r.sym.toLowerCase().indexOf(q) >= 0 || r.name.toLowerCase().indexOf(q) >= 0));
  for (const [lid, sts] of Object.entries(C.f)) {
    const i = DOS_LIDS.indexOf(lid);
    if (i < 0 || !Array.isArray(sts) || !sts.length) continue;
    const set = new Set(sts);
    rows = rows.filter(r => set.has(r.st.charAt(i) || 'N'));
  }
  const k = C.sort, sd = C.sd;
  const val = r => (k === 'mcap' ? r.mcap : k === 'sym' ? r.sym : k === 'mkt' ? r.mkt : k === 'arch' ? r.arch : k === 'nR' ? r.nR : k === 'nN' ? r.nN : k === 'nP' ? r.nP : k === 'due' ? (r.due ? 1 : 0)
    : DOS_LIDS.indexOf(k) >= 0 ? (DOS_ST_ORD[r.st.charAt(DOS_LIDS.indexOf(k))] || 0) : null);
  rows.sort((a, b) => {
    const x = val(a), y = val(b);
    if (x === y || (x == null && y == null)) return (b.mcap || 0) - (a.mcap || 0) || (a.sym < b.sym ? -1 : 1);
    if (x == null || x === '') return 1;
    if (y == null || y === '') return -1;
    return (typeof x === 'string' ? (x < y ? -1 : 1) : x - y) * sd;
  });
  return { rows, all };
}
function dosBoardCount() {
  const n = DOS.idx && DOS.idx.co ? Object.keys(DOS.idx.co).length : 0;
  return n ? (n >= 1000 ? (n / 1000).toFixed(1) + 'k' : String(n)) : '';
}
function dosBoardHtml(S) {
  const ix = DOS.idx;
  if (!ix) return '<section class="cv-card dos-brd"><p class="cv-note">The 360° coverage index could not be loaded. It is rebuilt every night after the close.</p></section>';
  return `<section class="cv-card dos-brd">${dosBoardCardHtml(S)}</section>${dosQueueHtml(S)}`;
}
function dosBoardCardHtml(S) {
  const ix = DOS.idx, C = dosBrd(), M = dosBoardModel(), rows = M.rows, all = M.all;
  const cov = dosObj(ix.coverage), n = all.length || 1;
  const mkts = [...new Set(all.map(r => r.mkt).filter(Boolean))].sort();
  const arch = dosObj(ix.archetypes || dosMetaG().archetypes);
  const archs = [...new Set(all.map(r => r.arch))].sort((a, b) => String(dosObj(arch[a]).label || a).localeCompare(String(dosObj(arch[b]).label || b)));
  const sym = S && S.symbol;
  const meIdx = sym ? rows.findIndex(r => r.sym === sym) : -1;
  const shown = rows.slice(0, Math.max(C.n, 0));
  const covStrip = `<div class="dos-bcov">${DOS_LIDS.map(lid => { const c = dosObj(cov[lid]); const tot = (c.R || 0) + (c.A || 0) + (c.P || 0) + (c.N || 0) || 1; return `<div class="dos-bcl" data-tip="${dosX(`${lid} ${dosLensMeta(lid).label}: ${dosN(c.R || 0)} researched${c.Rs ? ` (${dosN(c.Rs)} stale)` : ''} · ${dosN(c.A || 0)} auto · ${dosN(c.P || 0)} partial · ${dosN(c.N || 0)} missing`)}"><span class="dos-bclk">${lid.slice(1)}</span><span class="dos-bclb"><i class="dos-cv-r" style="height:${((c.R || 0) / tot * 100).toFixed(1)}%"></i><i class="dos-cv-a" style="height:${((c.A || 0) / tot * 100).toFixed(1)}%"></i><i class="dos-cv-p" style="height:${((c.P || 0) / tot * 100).toFixed(1)}%"></i><i class="dos-cv-n" style="height:${((c.N || 0) / tot * 100).toFixed(1)}%"></i></span><span class="dos-bclv">${dosPct(((c.R || 0) + (c.A || 0)) / tot * 100, 0)}</span></div>`; }).join('')}</div>`;
  const filt = `<div class="dos-bctl"><label>Market <select data-dos-b="mkt"><option value="*">All markets</option>${mkts.map(m => `<option value="${dosX(m)}"${C.mkt === m ? ' selected' : ''}>${dosX(m)}</option>`).join('')}</select></label><label>Archetype <select data-dos-b="arch"><option value="*">All archetypes</option>${archs.map(a => `<option value="${dosX(a)}"${C.arch === a ? ' selected' : ''}>${dosX(dosObj(arch[a]).label || a)}</option>`).join('')}</select></label><span class="dos-bst" role="group" aria-label="Status">${DOS_BST.map(([k, lab]) => `<button type="button" class="cv-chip cv-chip-sm${C.st === k ? ' on' : ''}" data-dos-b="st" data-v="${k}" aria-pressed="${C.st === k}">${lab}</button>`).join('')}</span><input type="search" class="dos-bq" data-dos-q placeholder="⌕ symbol or name" value="${dosX(C.q)}" aria-label="Find a company on the board"></div>`;
  const nf = Object.values(C.f).filter(x => Array.isArray(x) && x.length).length + (C.mkt !== '*') + (C.arch !== '*') + (C.st !== '*') + (C.q ? 1 : 0);
  const menu = C.menu && DOS_LIDS.indexOf(C.menu) >= 0 ? `<div class="dos-bmenu" role="group" aria-label="${dosX(`Filter ${C.menu}`)}"><b>${dosX(`${C.menu} ${dosLensMeta(C.menu).label}`)}</b>${Object.entries(DOS_ST).map(([s, d]) => `<button type="button" class="dos-st dos-st-${d[1]}${(C.f[C.menu] || []).includes(s) ? ' on' : ''}" data-dos-bf="${C.menu}" data-v="${s}" aria-pressed="${(C.f[C.menu] || []).includes(s)}">${d[0]}</button>`).join('')}<button type="button" class="cv-chip cv-chip-sm" data-dos-bs="${C.menu}" data-v="-1">Best first</button><button type="button" class="cv-chip cv-chip-sm" data-dos-bs="${C.menu}" data-v="1">Gaps first</button><button type="button" class="cv-chip cv-chip-sm" data-dos-bm="">Close</button></div>` : '';
  const th = (k, lab, tip, cls) => `<th class="${cls || ''}${C.sort === k ? ' on' : ''}"><button type="button" class="dos-bsb" data-dos-bs="${k}" data-tip="${dosX(tip || '')}">${lab}${C.sort === k ? (C.sd < 0 ? ' ▼' : ' ▲') : ''}</button></th>`;
  const head = `<tr>${th('sym', 'Company', 'Symbol and name', 'dos-bco')}${th('mkt', 'Market', 'Market')}${th('arch', 'Archetype', 'The archetype sets the unit KPIs, case drivers and commitments to look for')}${DOS_LIDS.map(lid => `<th class="dos-bl1${C.sort === lid ? ' on' : ''}${(C.f[lid] || []).length ? ' f' : ''}"><button type="button" class="dos-bsb" data-dos-bm="${lid}" data-tip="${dosX(`${lid} ${dosLensMeta(lid).label} — ${dosLensMeta(lid).q}`)}" aria-haspopup="true" aria-expanded="${C.menu === lid}">${lid.slice(1)}<small>${dosX(DOS_SHORT[lid])}</small>▾</button></th>`).join('')}${th('nR', 'R', 'Researched lenses')}${th('nP', 'P', 'Partial lenses')}${th('nN', 'N', 'Missing lenses')}${th('due', 'Due', 'Research older than the last report or 120 days')}</tr>`;
  const body = shown.map(r => `<tr data-dos-row="${dosX(r.sym)}"${r.sym === sym ? ' class="me"' : ''}><td class="dos-bco"><a href="#" data-cvgo="${dosX(r.sym)}">${dosX(dosSym(r.sym))}</a>${r.name ? `<span class="muted">${dosX(r.name)}</span>` : ''}</td><td class="dos-bmk">${dosX(r.mkt || '—')}</td><td class="dos-bar">${dosX(dosObj(arch[r.arch]).label || r.arch)}</td>${DOS_LIDS.map((lid, i) => { const s = DOS_ST[r.st.charAt(i)] ? r.st.charAt(i) : 'N'; return `<td class="dos-bc dos-cv-${DOS_ST[s][1]}" data-tip="${dosX(`${lid} ${DOS_SHORT[lid]}: ${DOS_ST[s][0]}`)}">${s === 'r' ? 'R' : s}</td>`; }).join('')}<td class="num">${dosN(r.nR)}</td><td class="num">${dosN(r.nP)}</td><td class="num">${dosN(r.nN)}</td><td>${r.due ? dosChip('due', 'a') : ''}</td></tr>`).join('');
  const more = rows.length > shown.length ? `<div class="dos-bmore">Showing ${dosN(shown.length)} of ${dosN(rows.length)} · <button type="button" class="cv-chip cv-chip-sm" data-dos-more="100">Show 100 more</button>${rows.length <= 2000 ? ` <button type="button" class="cv-chip cv-chip-sm" data-dos-more="all">all (${dosN(rows.length)})</button>` : ''}${meIdx >= shown.length ? ` <button type="button" class="cv-chip cv-chip-sm" data-dos-more="me" data-n="${meIdx + 1}">${dosX(dosSym(sym))} · #${dosN(meIdx + 1)} ↓</button>` : ''}</div>` : rows.length > DOS_BN ? `<div class="dos-bmore">Showing all ${dosN(rows.length)} · <button type="button" class="cv-chip cv-chip-sm" data-dos-more="top">top ${DOS_BN}</button></div>` : '';
  return `<div class="dos-bhead"><h3>360° coverage <span class="muted">— every company × the 14 lenses: researched · auto · partial · missing</span></h3><span class="muted">${dosN(all.length)} companies${ix.as_of ? ` · data to ${dosDate(ix.as_of)}` : ''}</span></div>
    <p class="dos-legend">Share of companies with each lens filled (researched or auto) — <span class="dos-lgk dos-cv-r">R</span> researched <span class="dos-lgk dos-cv-a">A</span> auto <span class="dos-lgk dos-cv-p">P</span> partial <span class="dos-lgk dos-cv-n">N</span> missing</p>
    ${covStrip}${filt}${menu}
    ${rows.length ? `<div class="dos-bscroll"><table class="dos-bt"><thead>${head}</thead><tbody>${body}</tbody></table></div>${more}` : `<p class="cv-note">No company passes these filters.${nf ? ' <button type="button" class="cv-chip cv-chip-sm" data-dos-unf="1">Clear filters</button>' : ''}</p>`}`;
}
function dosQueueHtml(S) {
  const ix = DOS.idx, C = dosBrd(), q = dosArr(ix && ix.queue).filter(x => Array.isArray(x) && x[0]);
  if (!q.length) return '';
  const rows = dosBoardRows(), by = new Map(rows.map(r => [r.sym, r]));
  const sym = S && S.symbol;
  return `<section class="cv-card dos-queue"><h3>Research next <span class="muted">— largest companies and watchlist names first; the bar is how many of the 14 lenses still lack research</span></h3><ol class="dos-ql">${q.slice(0, C.qn).map((x, i) => {
    const r = by.get(x[0]) || {}, miss = dosFin(x[1]) ? x[1] : null;
    return `<li data-dos-row="${dosX(x[0])}"${x[0] === sym ? ' class="me"' : ''}><span class="dos-rn">${i + 1}</span><a href="#" data-cvgo="${dosX(x[0])}">${dosX(dosSym(x[0]))}</a><span class="dos-qn muted">${dosX(r.name || '')}</span><span class="dos-gb"><i class="dos-f-a" style="width:${dosFin(miss) ? (miss / 14 * 100).toFixed(0) : 0}%"></i></span><span class="dos-ss">${dosFin(miss) ? `${dosN(miss)} to research` : ''}</span>${x[2] ? dosChip('due', 'a') : ''}</li>`;
  }).join('')}</ol>${q.length > C.qn ? `<p class="dos-bmore"><button type="button" class="cv-chip cv-chip-sm" data-dos-qmore="1">Show all ${dosN(q.length)}</button></p>` : ''}</section>`;
}
function dosBoardRender(el, S) {
  if (!el) return;
  const tok = ++DOS.btok, nS = S && S.symbol ? S : null;
  if (DOS.brd && (DOS.bS ? DOS.bS.symbol : null) !== (nS ? nS.symbol : null)) { DOS.brd.n = DOS_BN; DOS.brd.menu = null; }
  DOS.bS = nS;
  el.innerHTML = '<div id="cv-dos-board"></div>';
  const host = el.firstElementChild || null;
  DOS.bel = host;
  if (!host) return;
  dosBoardBind(host);
  if (DOS.idx !== undefined) { dosBoardPaint(); return; }
  host.innerHTML = '<div class="cv-skel">Loading the 360° coverage board…</div>';
  dosLoadIdx().then(() => { if (tok === DOS.btok && DOS.bel === host) dosBoardPaint(); });
}
function dosBoardPaint() {
  const host = DOS.bel;
  if (!host) return;
  host.innerHTML = dosTry(() => dosBoardHtml(DOS.bS), '<section class="cv-card"><p class="cv-note">The 360° coverage board could not be drawn.</p></section>');
  const n = dosBoardCount();
  if (n && typeof document !== 'undefined' && document.querySelectorAll) document.querySelectorAll('.cv-mkt-chips [data-cvboard="dossier"]').forEach(b => { if (!b.querySelector('.n')) b.insertAdjacentHTML('beforeend', `<span class="n">${n}</span>`); });
}
function dosBoardRedraw() { /* no measured charts on the board: the matrix and the bars are fluid */ }
function dosBrdRepaint(focusSel) {
  const host = DOS.bel, sec = host && host.querySelector ? host.querySelector('.dos-brd') : null;
  if (!sec) { dosTry(dosBoardPaint); return; }
  const sc = sec.querySelector('.dos-bscroll'), left = sc ? sc.scrollLeft : 0;
  sec.innerHTML = dosTry(() => dosBoardCardHtml(DOS.bS), '');
  const sc2 = sec.querySelector('.dos-bscroll'); if (sc2) sc2.scrollLeft = left;
  const f = focusSel && sec.querySelector(focusSel);
  if (f && f.focus) { f.focus({ preventScroll: true }); if (f.setSelectionRange && f.type === 'search') { const n = f.value.length; f.setSelectionRange(n, n); } }
}
function dosOpenOn360(sym, viaLayer) {               // a company on the board opens on ITS 360° tab, Summary first
  if (!sym) return;
  if (DOS.S && DOS.S.symbol === sym) DOS.pg = 'sum'; else DOS.nextPg = 'sum';
  if (typeof CV === 'object' && CV) CV.sec = 'dossier';     // read by cvGo's hash and the page it paints
  if (!viaLayer && typeof cvGo === 'function') cvGo(sym);
}
function dosBoardClick(e) {
  const t = e.target && e.target.closest ? e.target : null;
  if (!t) return;
  const go = t.closest('[data-cvgo]');
  if (go) { dosOpenOn360(go.dataset.cvgo, true); return; }   // the layer's own [data-cvgo] handler then opens it
  const C = dosBrd(), el = t.closest('[data-dos-b], [data-dos-bf], [data-dos-bs], [data-dos-bm], [data-dos-more], [data-dos-unf], [data-dos-qmore]');
  if (el) {
    const d = el.dataset;
    if (d.dosB === 'st' && el.tagName === 'BUTTON') { C.st = d.v || '*'; C.n = DOS_BN; dosBrdSave(); dosBrdRepaint(`[data-dos-b="st"][data-v="${C.st}"]`); return; }
    if (d.dosBf) { const s = new Set(C.f[d.dosBf] || []); if (s.has(d.v)) s.delete(d.v); else s.add(d.v); if (s.size) C.f[d.dosBf] = [...s]; else delete C.f[d.dosBf]; C.n = DOS_BN; dosBrdRepaint(`[data-dos-bf="${d.dosBf}"][data-v="${d.v}"]`); return; }
    if (d.dosBs) { if (d.v) { C.sort = d.dosBs; C.sd = +d.v < 0 ? -1 : 1; } else if (C.sort === d.dosBs) C.sd = -C.sd; else { C.sort = d.dosBs; C.sd = d.dosBs === 'sym' || d.dosBs === 'mkt' || d.dosBs === 'arch' ? 1 : -1; } dosBrdSave(); dosBrdRepaint(); return; }
    if (d.dosBm !== undefined) { C.menu = d.dosBm && C.menu !== d.dosBm ? d.dosBm : null; dosBrdRepaint(C.menu ? '.dos-bmenu button' : null); return; }
    if (d.dosMore) { C.n = d.dosMore === 'all' ? Infinity : d.dosMore === 'top' ? DOS_BN : d.dosMore === 'me' ? Math.ceil((+d.n || DOS_BN) / DOS_BN) * DOS_BN : C.n + 100; dosBrdRepaint(); if (d.dosMore === 'me') { const r = DOS.bel && DOS.bel.querySelector('tr.me'); if (r && r.scrollIntoView) r.scrollIntoView({ block: 'center' }); } return; }
    if (d.dosUnf) { C.f = {}; C.q = ''; C.mkt = '*'; C.arch = '*'; C.st = '*'; C.n = DOS_BN; dosBrdSave(); dosBrdRepaint(); return; }
    if (d.dosQmore) { C.qn = Infinity; dosTry(dosBoardPaint); return; }
    return;
  }
  const row = t.closest('[data-dos-row]');
  if (row && !t.closest('a, button, input, label, select')) dosOpenOn360(row.dataset.dosRow, false);
}
function dosBoardChange(e) {
  const t = e.target;
  if (!t || !t.dataset || !t.dataset.dosB) return;
  const C = dosBrd();
  if (t.dataset.dosB === 'mkt') C.mkt = t.value || '*';
  else if (t.dataset.dosB === 'arch') C.arch = t.value || '*';
  else return;
  C.n = DOS_BN; dosBrdSave(); dosBrdRepaint(`select[data-dos-b="${t.dataset.dosB}"]`);
}
function dosBoardInput(e) {
  const t = e.target;
  if (!t || !t.dataset || !('dosQ' in t.dataset)) return;
  const C = dosBrd();
  clearTimeout(DOS.qT);
  DOS.qT = setTimeout(() => { C.q = String(t.value || '').trim().toLowerCase(); C.n = DOS_BN; dosBrdRepaint('[data-dos-q]'); }, 180);
}
function dosBoardBind(root) {
  if (!root || !root.addEventListener || (root.dataset && root.dataset.dosBound)) return;
  if (root.dataset) root.dataset.dosBound = '1';
  root.addEventListener('click', dosBoardClick); root.addEventListener('change', dosBoardChange); root.addEventListener('input', dosBoardInput);
}
if (typeof window !== 'undefined') {
  window.CV_BOARDS = window.CV_BOARDS || [];
  if (!window.CV_BOARDS.some(b => b && b.id === 'dossier')) {
    window.CV_BOARDS.push({ id: 'dossier', label: '360° coverage', order: 80, count: dosBoardCount, render: dosBoardRender, redraw: dosBoardRedraw });
  }
}
