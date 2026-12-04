/* company_moves.js — Competitor Analysis ▸ MOVES sub-tab: "why did it move?" (2026-11-19, MOVES_STATE.md).
   For every company: how big the move is for THIS stock (σ, own percentile), how much of it was the market, the sector,
   the sub-industry and the company itself (a 3-stage beta attribution), the big days, the peers, the valuation then vs
   now, the base rates after similar moves and the positioning. For researched names (the big movers) a sourced dossier
   adds the verdict (over-reaction / fair / under-reaction · thesis · stance), the drivers, the timeline, the investor
   concerns judged for validity, bull vs bear, fundamentals vs price, flows and the catalysts ahead.
   Data (built by pipeline/build_moves.py, contract state/briefs/mv-data.md + mv-schema.md):
     web/data/moves/s/<nn>.json   {as_of, rows: {SYM: rec}} — the quant record, 256 shards (shard_of = fetch_financials)
     web/data/moves/index.json    {as_of, n, spy, board (columnar), groups, cov, backdrop} — fetched once
     web/data/moves/co/<SYM>.json the research dossier + "q" (its quant rec) — fetched only when index.cov lists it
   Hooks in company.js: CV_SECS 'moves' · pane #cv-mv · mvRender(S, peers) · mvRedraw() when shown. Nothing is fetched
   until the Moves tab is showing. Pages: Summary · What moved it · The story · Valuation · Odds & positioning — this
   company only. 2026-11-28 (cv-revamp addendum): the market-wide Movers board left this chip line for the All companies
   tab — registered in window.CV_BOARDS as 'movers' (render(el, S) · redraw()); its rows open that company here. Same day
   ("shorten them"): the board is three views on its own small chip line — Stocks (50 rows, then "Show 100 · all (n)"),
   Industries ("Was it the whole group?") and Market backdrop — default Stocks, kept in this browser (mv.bsub.v1).
   A research view, not personal advice: no price targets, no fair values. */
'use strict';

const MV = { idxP: null, idx: undefined, sh: {}, shP: {}, co: {}, coP: {}, S: null, pg: null, win: null, tok: 0, nextPg: null, brd: null, bm: null, pt: null, cur: null, bel: null, bS: null, btok: 0, bsub: null };
const MV_PAGES = [['sum', 'Summary'], ['what', 'What moved it'], ['story', 'The story'], ['val', 'Valuation'], ['odds', 'Odds & positioning']];   // a saved 'board' (Movers, now on All companies) opens Summary
const MV_LS = 'mv.pg.v1', MV_BRD_LS = 'mv.board.v1', MV_BSUB_LS = 'mv.bsub.v1';
const MV_MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const MV_WINS = [['1d', '1D'], ['1w', '1W'], ['1m', '1M'], ['3m', '3M']];
const MV_WN = { '1d': 1, '1w': 5, '1m': 21, '3m': 63 };
const MV_WLONG = { '1d': 'day', '1w': 'week', '1m': 'month', '3m': '3 months' };
const MV_WADJ = { '1d': '1-day', '1w': '1-week', '1m': '1-month', '3m': '3-month' };
const MV_COMP = [['mkt', 'Market', 'the market as a whole — the stock\'s market beta × its market benchmark'],
  ['sec', 'Sector', 'its sector beyond the market — sector beta × (sector − market)'],
  ['ind', 'Sub-industry', 'its own industry beyond the sector — industry beta × (same-industry peers − sector), the stock itself left out'],
  ['own', 'Own', 'company-specific: what is left once market, sector and sub-industry are taken out']];
const MV_REACT = { overreaction: 'Over-reaction', fair: 'Fair', underreaction: 'Under-reaction', unclear: 'Unclear' };
const MV_THESIS = { improved: ['Thesis improved', 'chip-green'], intact: ['Thesis intact', 'chip-blue'], dented: ['Thesis dented', 'chip-amber'], broken: ['Thesis broken', 'chip-red'] };
const MV_STANCE = { attractive: ['Attractive', 'chip-green'], wait: ['Wait for trigger', 'chip-amber'], avoid: ['Avoid for now', 'chip-red'], stretched: ['Ahead of itself', 'chip-amber'] };
const MV_VALID = { valid: ['valid', 'chip-red'], partly_valid: ['partly valid', 'chip-amber'], overblown: ['overblown', 'chip-green'], unproven: ['unproven', 'chip-grey'] };
const MV_PRICED = { fully: 'fully', partly: 'partly', not: 'not yet' };
const MV_SEV = { h: ['high', 'chip-red'], m: ['medium', 'chip-amber'], l: ['low', 'chip-grey'] };
const MV_LEVEL = { macro: ['Market', 'mkt'], sector: ['Sector', 'sec'], sub_sector: ['Sub-industry', 'ind'], company: ['Company', 'own'], flows: ['Flows', 'flw'] };
const MV_DUR = { one_off: 'one-off', cyclical: 'cyclical', structural: 'structural' };
const MV_KIND = { company: ['company', 'own'], peer: ['peer', 'ind'], macro: ['macro', 'mkt'], sector: ['sector', 'sec'], analyst: ['analyst', 'anl'], flows: ['flows', 'flw'] };
const MV_ACT = { upgrade: ['upgrade', 'chip-green'], downgrade: ['downgrade', 'chip-red'], init: ['initiation', 'chip-blue'], reiterate: ['reiterated', 'chip-grey'], pt_cut: ['target cut', 'chip-amber'], pt_raise: ['target raised', 'chip-green'] };
const MV_PMQ = ['Is the move about this company or its group?', 'Was the information genuinely new, or narrative and rotation?', 'Did estimates move as much as the price?',
  'Is the long-term thesis broken, or only the timing?', 'Who was selling (or buying), and is that done?', 'What does the price now imply for growth, against what the company delivers?',
  'What is the next dated event that settles the debate?', 'What would prove the view wrong?'];

/* ---------- helpers ---------- */
const mvX = s => (s == null ? '' : typeof esc === 'function' ? esc(String(s)) : String(s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])));
const mvFin = v => typeof v === 'number' && isFinite(v);
const mvArr = x => (Array.isArray(x) ? x : []);
const mvObj = x => (x && typeof x === 'object' && !Array.isArray(x) ? x : {});
const mvSym = s => (typeof dispSym === 'function' ? dispSym(s) : s);
const mvDirData = () => (typeof DATA_DIR === 'string' ? DATA_DIR : 'data/');
const mvBase = () => mvDirData() + 'moves/';
function mvTry(fn, dflt) { try { const v = fn(); return v === undefined ? dflt : v; } catch (e) { console.error('Moves tab', e); return dflt; } }
function mvDate(s, short) {
  const m = /^(\d{4})-(\d\d)(?:-(\d\d))?/.exec(String(s || ''));
  if (!m) return s ? mvX(s) : '';
  if (!m[3]) return `${MV_MON[+m[2] - 1]} ${m[1]}`;
  return short ? `${+m[3]} ${MV_MON[+m[2] - 1]}` : `${+m[3]} ${MV_MON[+m[2] - 1]} ${m[1]}`;
}
function mvWhen(w) {                               // "2027-Q1" → "Q1 2027", "2026-11-05" → "5 Nov 2026", "a/b" → range
  const s = String(w || '').trim();
  if (s.includes('/')) { const [a, b] = s.split('/'); return `${mvDate(a, true)} – ${mvDate(b, true)}`; }
  const m = /^(\d{4})-(H[12]|Q[1-4])$/.exec(s);
  if (m) return `${m[2]} ${m[1]}`;
  return /^\d{4}-\d\d/.test(s) ? mvDate(s) : mvX(s);
}
function mvSgn(v, d) { const a = Math.abs(v).toFixed(d); return (+a === 0 ? '' : v > 0 ? '+' : '−') + a; }
function mvPct(v, d = 1, signed = true) { return mvFin(v) ? (signed ? mvSgn(v, d) : (v < 0 ? '−' : '') + Math.abs(v).toFixed(d)) + '%' : '—'; }
function mvPts(v, d = 1) { return mvFin(v) ? mvSgn(v, d) + ' pts' : '—'; }
function mvNum(v, d = 1, suf = '') { return mvFin(v) ? (v < 0 ? '−' : '') + Math.abs(v).toFixed(d) + suf : '—'; }
function mvOrd(n) { const v = n % 100; return n + (v >= 11 && v <= 13 ? 'th' : ['th', 'st', 'nd', 'rd'][n % 10] || 'th'); }
function mvSig(z) { return mvFin(z) ? mvSgn(z, 1) + 'σ' : '—'; }
const mvUpDn = v => (mvFin(v) ? (v > 0 ? 'up' : v < 0 ? 'dn' : '') : '');
const mvChip = (lab, cls, tip) => `<span class="chip ${cls || 'chip-grey'}"${tip ? ` data-tip="${mvX(tip)}"` : ''}>${lab}</span>`;
function mvLsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
function mvLsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* storage blocked: lasts for this visit */ } }
function mvInIdx(sym) { const ix = typeof cvIndex === 'function' ? mvTry(() => cvIndex(), null) : null; return !!(ix && sym && ix.has && ix.has(sym)); }
function mvShort(n) {
  let s = String(n || '').trim().replace(/\s+\(Class [A-Z]\)$/i, '').replace(/\s+Class\s+[A-Z]$/i, '').replace(/\s+Sponsored ADR.*$/i, '');
  for (let i = 0; i < 3; i++) s = s.replace(/,?\s+(Inc\.?|Incorporated|Corporation|Corp\.?|plc|Ltd\.?|Limited|N\.V\.|S\.A\.|AG|SE|Co\.?|Company|Holdings?)$/i, '');
  return s || String(n || '');
}
function mvCo(sym, name, cls) {                    // a company chip: opens that company (on this tab) when it is on the tape
  const nm = name ? ' ' + mvX(mvShort(name)) : '';
  if (sym && mvInIdx(sym)) return `<a data-cvgo="${mvX(sym)}" class="mv-co${cls ? ' ' + cls : ''}" data-tip="Open ${mvX(mvSym(sym))} on Moves"><b>${mvX(mvSym(sym))}</b>${nm}</a>`;
  if (sym) return `<span class="mv-co off${cls ? ' ' + cls : ''}"><b>${mvX(mvSym(sym))}</b>${nm}</span>`;
  return `<span class="mv-co off">${mvX(name || '')}</span>`;
}
function mvDv(v, mx) {                             // a small diverging bar: zero in the middle, falls left, rises right
  if (!mvFin(v) || !(mx > 0)) return '<span class="mv-dv"><i class="z"></i></span>';
  const w = Math.min(50, Math.abs(v) / mx * 50).toFixed(1);
  return `<span class="mv-dv"><i class="z"></i><i class="b ${v < 0 ? 'dn' : 'up'}" style="${v < 0 ? 'right' : 'left'}:50%;width:${w}%"></i></span>`;
}
function mvBin(v, edges, labs) { if (!mvFin(v)) return '—'; for (let i = 0; i < edges.length; i++) if (v < edges[i]) return labs[i]; return labs[labs.length - 1]; }
function mvIntro(line, how) {                      // a closed fold: the page explains itself only when asked
  return `<div class="mv-intro"><details class="mv-how"><summary>How to read this page</summary>${line ? `<p class="mv-il">${line}</p>` : ''}${how && how.length ? `<ul>${how.map(h => `<li>${h}</li>`).join('')}</ul>` : ''}</details></div>`;
}
const mvHead = (title, sub, right) => `<div class="blg-head"><h3>${title}${sub ? ` <span class="muted">— ${sub}</span>` : ''}</h3>${right || ''}</div>`;

/* ── 2026-11-28 (2) owner: "it looks like nothing changed. It just filled with text. Use Infographics, Cards" ──
   Visual first, words on tap: every panel answers its question with a picture drawn from the research's structured
   fields (the calls, shares, dates, counts) and short labels. Each research sentence sits in a .mv-x part under its
   item, opened by tapping the item (.mv-tap.open), or all at once with Text ▸ On (#cv-mv-more.mv-all, kept in this
   browser as mv.txt.v2). Nothing is dropped from the page: the render suite checks every research text is on it.
   No regex lookbehind anywhere in this file: Safari before 16.4 cannot parse it, and one bad literal stops the tab. */
const MV_TXT_LS = 'mv.txt.v2';
function mvTxt() { return mvLsGet(MV_TXT_LS) === 'all' ? 'all' : 'pic'; }
const MV_NUM_RE = /(\$\d[\d,]*(?:\.\d+)?(?:\s?(?:[BMKT]\b|bn\b|tn\b|billion\b|million\b|trillion\b))?|[+−-]?\d[\d,]*(?:\.\d+)?(?:\s?%|x\b|×|σ|\s?pts?\b|\s?points?\b|\s?days\b|\s?bp\b))/g;
function mvRich(s) {                                // escaped text, amounts / % / × / σ / points / days in bold (never years, dates or form names)
  return mvX(s).replace(MV_NUM_RE, (m, g, off, str) => (/[\w.$]/.test(str.charAt(off - 1)) ? m : `<b class="mv-n">${m}</b>`));
}
const mvUc1 = s => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
const MV_ABBR = /(?:^|\W)(?:[A-Z]|Inc|Corp|Co|Ltd|Jr|Sr|vs|No|St|Mr|Ms|Mrs|Dr|approx|e\.g|i\.e)$/;   // "U.S." "Inc." "No." do not end a sentence
function mvEnds(t, from) {                          // where the sentences of t end (index after the . ! ?), from `from` on
  const re = /[.!?]\s+(?=[A-Z0-9“"(])/g, out = [];
  re.lastIndex = from || 0;
  let m, start = from || 0;
  while ((m = re.exec(t))) {
    if (MV_ABBR.test(t.slice(start, m.index))) continue;
    out.push([m.index + 1, m.index + m[0].length]); start = m.index + m[0].length;
  }
  return out;
}
function mvGist(s) {                                // [lead, rest] — "Demand still looks intact: revenue rose …" → the clause before the colon; else a short first sentence
  s = String(s == null ? '' : s).trim();
  const c = s.indexOf(': ');
  if (c >= 8 && c <= 90 && s.length - c > 14) return [s.slice(0, c), mvUc1(s.slice(c + 2))];
  const e = mvEnds(s).find(x => x[0] >= 11);
  if (e && e[0] <= 121 && s.length - e[1] >= 20) return [s.slice(0, e[0]), s.slice(e[1])];
  return ['', s];
}
function mvSentences(s) {
  const t = String(s == null ? '' : s).trim(), out = [];
  let from = 0;
  for (const [end, next] of mvEnds(t)) { out.push(t.slice(from, end).trim()); from = next; }
  if (from < t.length) out.push(t.slice(from).trim());
  return out.filter(Boolean);
}
const mvCl = (html, n, cls) => (html ? `<div class="mv-cl${cls ? ' ' + cls : ''}" style="--cl:${n || 3}">${html}</div>` : '');   // clamped to n lines under Brief
function mvTxtSwitch() {
  const m = mvTxt();
  return `<span class="mv-txt" role="group" aria-label="Research text on the page"><span class="mv-txl">Text</span>${[['pic', 'Off', 'Pictures and short labels; tap any item to read its research text'], ['all', 'On', 'Every research sentence open under its picture']].map(([k, lab, tip]) => `<button type="button" data-mv-txt="${k}" class="${m === k ? 'on' : ''}" aria-pressed="${m === k}" data-tip="${mvX(tip)}">${lab}</button>`).join('')}</span>`;
}
function mvTxtSet(mode) {
  mvLsSet(MV_TXT_LS, mode);
  const wrap = document.getElementById('cv-mv-more');
  if (wrap && wrap.classList) wrap.classList.toggle('mv-all', mode === 'all');
  document.querySelectorAll('[data-mv-txt]').forEach(b => { const on = b.dataset.mvTxt === mode; b.classList.toggle('on', on); b.setAttribute('aria-pressed', String(on)); });
}
const mvTapBtn = (inner, attrs) => `<button type="button" class="mv-th" data-mv-tap aria-expanded="false"${attrs || ''}>${inner}<i class="mv-chev" aria-hidden="true"></i></button>`;   // the item's picture / label
const mvXp = html => (html ? `<div class="mv-x">${html}</div>` : '');                                   // its research text, under it
const mvWords = (s, n) => { const w = String(s == null ? '' : s).split(/\s+/); return w.length > n ? w.slice(0, n).join(' ') + '…' : String(s == null ? '' : s); };
function mvStrip(o) {                               // a strip: zone bands (bd), ticks (tk), the median (md, orange), 3M ago (was w3) → a month ago (was) → this stock (dot)
  const sp = (o.hi - o.lo) || 1, X = v => Math.max(0, Math.min(100, (v - o.lo) / sp * 100)).toFixed(1);
  const seg = (a, b, c) => `<i class="lnk${c ? ' ' + c : ''}" style="left:${Math.min(+X(a), +X(b))}%;width:${Math.abs(X(b) - X(a)).toFixed(1)}%"></i>`;
  return `<span class="mv-strip"${o.tip ? ` data-tip="${mvX(o.tip)}"` : ''}>${mvArr(o.bands).map(([a, b, c]) => `<i class="bd ${c}" style="left:${X(a)}%;width:${(X(b) - X(a)).toFixed(1)}%"></i>`).join('')}${mvArr(o.ticks).filter(mvFin).map(v => `<i class="tk" style="left:${X(v)}%"></i>`).join('')}${mvFin(o.med) ? `<i class="md" style="left:${X(o.med)}%"></i>` : ''}${mvFin(o.was2) && mvFin(o.was) ? seg(o.was2, o.was, 'w3') : ''}${mvFin(o.was) && mvFin(o.v) ? seg(o.was, o.v, o.dcls) : ''}${mvFin(o.was2) ? `<i class="was w3" style="left:${X(o.was2)}%"></i>` : ''}${mvFin(o.was) ? `<i class="was" style="left:${X(o.was)}%"></i>` : ''}${mvFin(o.v) ? `<b class="dot${o.dcls ? ' ' + o.dcls : ''}" style="left:${X(o.v)}%"></b>` : ''}</span>`;
}
function mvTl(D) {                                  // the research timeline, oldest first, numbered 1…n — the chart's pins carry the same numbers
  return mvArr(D && D.timeline).slice().sort((a, b) => String(a.d).localeCompare(String(b.d))).map((t, i) => Object.assign({}, t, { n: i + 1 }));
}
function mvLabel(s, n) {                            // a short label: the clause before a colon / semicolon / dash, else the first n words
  const t = String(s == null ? '' : s).trim(), m = t.match(/^(.{6,72}?)(?::\s|;\s|\s—\s|\s–\s)/);
  return m ? m[1] : mvWords(t, n || 9);
}
function mvDateBlock(s) {                           // a catalyst date as a calendar block: [big, small, UTC ms when it is a day]
  const t = String(s == null ? '' : s).trim();
  let m = t.match(/^(\d{4})-(\d{2})-(\d{2})/);
  if (m && MV_MON[+m[2] - 1]) return [`${+m[3]} ${MV_MON[+m[2] - 1]}`, m[1], Date.UTC(+m[1], +m[2] - 1, +m[3])];
  m = t.match(/^(\d{4})-(\d{2})$/);
  if (m && MV_MON[+m[2] - 1]) return [MV_MON[+m[2] - 1], m[1], null];
  m = t.match(/^(\d{4})[-\s]?([QH][1-4])$/i) || t.match(/^([QH][1-4])[-\s]?(\d{4})$/i);
  if (m) return /^\d/.test(m[1]) ? [m[2].toUpperCase(), m[1], null] : [m[1].toUpperCase(), m[2], null];
  return [t ? mvWhen(t) : '—', '', null];
}
function mvCountdown(ms) {
  if (!mvFin(ms)) return '';
  const now = new Date(), d0 = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()), n = Math.round((ms - d0) / 864e5);
  return n === 0 ? '<span class="mv-cd soon">today</span>' : n === 1 ? '<span class="mv-cd soon">tomorrow</span>' : n > 1 ? `<span class="mv-cd${n <= 14 ? ' soon' : ''}">in ${n} days</span>` : `<span class="mv-cd past">${-n} day${n === -1 ? '' : 's'} ago</span>`;
}
function mvCompName(k, short) { const c = MV_COMP.find(x => x[0] === k); return c ? (short && k === 'ind' ? 'Sub-ind.' : c[1]) : k === 'mixed' ? 'Mixed' : '—'; }
function mvLead(a) {                               // the component with ≥ 50% of Σ|parts|, else "mixed" with the top two
  a = mvObj(a);
  const parts = MV_COMP.map(([k]) => [k, mvFin(a[k]) ? a[k] : 0]);
  const tot = parts.reduce((s, p) => s + Math.abs(p[1]), 0);
  if (!(tot > 0)) return null;
  parts.sort((x, y) => Math.abs(y[1]) - Math.abs(x[1]));
  const share = Math.abs(parts[0][1]) / tot;
  return { k: share >= 0.5 ? parts[0][0] : 'mixed', top: [parts[0][0], parts[1][0]], share };
}
function mvLeadKey(raw, a) {                       // the data lane's lead ("own", "mixed:own,mkt", …) or computed from the parts
  const s = String(raw || '').toLowerCase();
  if (/^(mkt|sec|ind|own)$/.test(s)) return s;
  if (s.startsWith('mixed')) return 'mixed';
  const L = a ? mvLead(a) : null;
  return L ? L.k : null;
}
function mvLeadLine(L) {
  if (!L) return '';
  if (L.k !== 'mixed') return `<b>${L.k === 'own' ? 'Own (company-specific)' : mvCompName(L.k)}</b> led — ${Math.round(L.share * 100)}% of the gross move`;
  return `<b>Mixed</b> — ${mvCompName(L.top[0]).toLowerCase()} and ${mvCompName(L.top[1]).toLowerCase()} together, neither half of it`;
}
function mvWinOf(D) { const l = String(mvObj(D && D.window).label || '').toLowerCase(); return MV_WN[l] ? l : '1m'; }
const mvAW = w => (w === '1d' ? '1w' : w);       // attribution starts at one week
function mvRx(v) { return mvFin(v) ? `<b class="mv-rx ${mvUpDn(v)}">${mvPct(v)}</b>` : ''; }
function mvMoney(v, ccy) {
  if (!mvFin(v)) return '—';
  const sym = !ccy || ccy === 'USD' ? '$' : ccy === 'EUR' ? '€' : ccy === 'JPY' ? '¥' : ccy === 'GBP' ? '£' : ccy === 'KRW' ? '₩' : ccy === 'TWD' ? 'NT$' : ccy === 'INR' ? '₹' : ccy + ' ';
  const a = Math.abs(v);
  return (v < 0 ? '−' : '') + sym + (a >= 1e4 ? Math.round(a).toLocaleString('en-US') : a.toFixed(a >= 100 ? 1 : 2));
}
function mvCap(v) { if (!mvFin(v) || v <= 0) return '—'; return v >= 1e12 ? '$' + (v / 1e12).toFixed(2) + 'T' : v >= 1e9 ? '$' + (v / 1e9).toFixed(v >= 1e11 ? 0 : 1) + 'B' : '$' + (v / 1e6).toFixed(0) + 'M'; }
const mvSafeUrl = u => (/^https?:\/\//i.test(String(u || '')) ? String(u) : '');
function mvSrc(D, ids) {                           // sources as small superscript links
  return mvArr(ids).map(id => {
    const s = mvArr(D && D.sources).find(x => x && x.id === id);
    if (!s) return '';
    const n = mvX(String(id).replace(/^s/, '')), u = mvSafeUrl(s.url);
    const tip = [s.pub, s.date ? mvDate(s.date) : '', s.title, s.tier === 'tier2' ? 'tier-2 source' : ''].filter(Boolean).join(' · ');
    return u ? `<sup class="mv-src"><a href="${mvX(u)}" target="_blank" rel="noopener" data-tip="${mvX(tip)}">${n}</a></sup>` : `<sup class="mv-src" data-tip="${mvX(tip)}">${n}</sup>`;
  }).join('');
}

/* ---------- data ---------- */
function mvGet(path) { return fetch(mvBase() + path, { cache: 'no-store' }).then(r => (r.ok ? r.json() : null)).catch(() => null); }
function mvLoadIdx() {
  if (!MV.idxP) MV.idxP = mvGet('index.json').then(d => { MV.idx = d && typeof d === 'object' && !Array.isArray(d) ? d : null; return MV.idx; });
  return MV.idxP;
}
function mvShard(sym) {                            // = eddShard / fetch_financials.shard_of (FNV-1a, low byte)
  let h = 0x811c9dc5;
  for (const b of new TextEncoder().encode(String(sym))) { h ^= b; h = Math.imul(h, 0x01000193) >>> 0; }
  return (h & 0xff).toString(16).padStart(2, '0');
}
const mvRec = sym => { const sh = MV.sh[mvShard(sym)]; return (sh && sh.rows && sh.rows[sym]) || null; };
function mvLoadRec(sym) {
  const nn = mvShard(sym);
  if (MV.sh[nn] !== undefined) return Promise.resolve(mvRec(sym));
  if (!MV.shP[nn]) MV.shP[nn] = mvGet('s/' + nn + '.json').then(d => { MV.sh[nn] = d && d.rows ? d : null; delete MV.shP[nn]; return MV.sh[nn]; });
  return MV.shP[nn].then(() => mvRec(sym));
}
function mvLoadCo(sym) {
  if (MV.co[sym] !== undefined) return Promise.resolve(MV.co[sym]);
  if (!MV.coP[sym]) {
    MV.coP[sym] = mvGet('co/' + encodeURIComponent(sym) + '.json')
      .then(d => { MV.co[sym] = d && typeof d === 'object' && d.verdict ? d : null; delete MV.coP[sym]; return MV.co[sym]; });
  }
  return MV.coP[sym];
}
const mvCov = s => { const c = MV.idx && MV.idx.cov; return (c && s && c[s]) || null; };
function mvKeyFor(S) {                             // the researched symbol for a subject: itself, else another line of it
  if (!S || !MV.idx) return null;
  if (mvCov(S.symbol)) return S.symbol;
  const same = typeof cvSameCompany === 'function' ? mvTry(() => cvSameCompany(S), null) : null;
  let hit = null;
  if (same && same.forEach) same.forEach((kind, s) => { if (!hit && mvCov(s)) hit = s; });
  return hit;
}
function mvStatus(S) {                             // why there is no dossier, and whether one is coming
  const ix = MV.idx || {}, s = S.symbol, sym = mvSym(s), due = ix.due;
  const q = Array.isArray(due) ? due.includes(s) : !!(due && typeof due === 'object' && due[s]);
  if (q) return { k: 'queued', cls: 'chip-amber', line: `${sym}'s move is big enough to be queued for a researched read; the verdict, the drivers, the concerns and the catalysts land with it. Until then every number here is computed from prices.` };
  return { k: 'not queued', cls: 'chip-grey', line: `Researched reads cover the biggest own-moves among the AI and tech names on the research list; ${sym} has none. The split, size, valuation and odds here are computed from prices for every company.` };
}

/* ═══════════════════ shared blocks ═══════════════════ */
function mvHeadHtml(S, key) {
  const ix = MV.idx, nCov = ix && ix.cov ? Object.keys(ix.cov).length : 0;
  const via = key && key !== S.symbol ? ` · researched under <a data-cvgo="${mvX(key)}">${mvX(mvSym(key))}</a>, another line of this company` : '';
  return `<div class="mv-top"><h3>Moves <span class="muted">— why it moved: the market, its sector, its sub-industry or the company itself</span></h3>
    <span class="muted mv-asof" data-tip="The split, size, peers, valuation and odds are computed from our own price history for every company each night. Researched reads (sourced, dated) cover the biggest own-moves.">${ix ? `every company · to ${mvDate(ix.as_of)}${nCov ? ` · ${nCov} researched` : ''}` : ''}${via}</span></div>`;
}
function mvPagesNav(S, pg, D, R) {
  const sym = mvSym(S.symbol);
  const cnt = { story: D ? String(mvArr(D.timeline).length || '') : '' };
  const tip = {
    sum: `${sym} as a dashboard: the call, the move, what moved it, the causes ranked, the worries map, bull vs bear, price vs the numbers, what comes next`,
    what: 'The waterfall from the market to the company, the price against its market, sector and industry with the big days marked, who moved with it',
    story: D ? 'Day by day: the price chart with each event marked, what happened and the move that day, the analysts, the flows' : 'What the research would add, and the big-move days from the price history',
    val: 'Market cap, P/E, forward P/E, P/S, EV/S, EV/EBITDA, FCF yield and the growth the price implies — 3 months ago, 1 month ago and now, against peers and its own 3-year range',
    odds: 'What happened next after moves like this (base rates from our own history), short interest, momentum, options and the questions a PM asks',
  };
  return `<div class="mv-navrow"><div class="cmp-seg blg-pages mv-pages" role="tablist" aria-label="Moves pages">${MV_PAGES.map(([id, lab]) => {
    const off = !R;
    return `<button type="button" role="tab" data-mv-pg="${id}" class="${id === pg ? 'on' : ''}${off ? ' off' : ''}" aria-selected="${id === pg}" data-tip="${mvX(off ? `${sym}: no Moves data yet` : tip[id])}"${off ? ' disabled' : ''}>${lab}${cnt[id] && !off ? `<span class="n">${cnt[id]}</span>` : ''}</button>`;
  }).join('')}</div>${D && R ? mvTxtSwitch() : ''}</div>`;
}
function mvWinChips(R, allowDay) {
  return `<span class="mv-wins" role="group" aria-label="Window">${MV_WINS.map(([w, lab]) => {
    const off = !allowDay && w === '1d', v = R && R.ret ? R.ret[w] : null;
    return `<button type="button" data-mv-win="${w}" class="${MV.win === w || (!allowDay && MV.win === '1d' && w === '1w') ? 'on' : ''}"${off ? ' disabled data-tip="The split starts at one week"' : ` data-tip="${mvX(`last ${MV_WLONG[w]}: ${mvPct(v)}`)}"`}>${lab}</button>`;
  }).join('')}</span>`;
}
function mvNoDataHtml(S) {
  const ok = !!MV.idx;
  return `<section class="cv-card mv-nodata"><p class="cv-note">${ok ? `No Moves record for <b>${mvX(mvSym(S.symbol))}</b> yet — the nightly build covers every company on the tape with enough price history (about a year).` : 'The Moves data could not be loaded. It is rebuilt every night after the close.'}</p>${ok ? '<p class="cv-note">The <a href="#" data-cvboard="movers">Movers</a> board on All companies shows every company that has one.</p>' : ''}</section>`;
}

/* ── the split bar: falls stack left of zero, rises right, numbers on the bars, the total marked ── */
function mvSplitBar(a, opt) {
  a = mvObj(a); opt = opt || {};
  const parts = MV_COMP.map(([k]) => ({ k, v: mvFin(a[k]) ? a[k] : 0 }));
  const neg = parts.filter(p => p.v < 0), pos = parts.filter(p => p.v > 0);
  const L = neg.reduce((s, p) => s - p.v, 0), Rt = pos.reduce((s, p) => s + p.v, 0), span = L + Rt;
  if (!(span > 0)) return `<span class="mv-sb${opt.mini ? ' mini' : ''}"><span class="tr"></span></span>`;
  const z = L / span * 100, minLab = opt.mini ? 26 : 9, nm = MV_COMP.reduce((o, c) => { o[c[0]] = c[1]; return o; }, {});
  const names = { mkt: a.bm, sec: a.se, ind: a.ie };
  const seg = (p, left, w) => `<i class="s ${p.k}" style="left:${left.toFixed(2)}%;width:${w.toFixed(2)}%" data-tip="${mvX(`${nm[p.k]}${names[p.k] ? ' (' + names[p.k] + ')' : ''}: ${mvPct(p.v)} of the move`)}">${w >= minLab ? `<em>${mvNum(p.v, opt.mini ? 0 : 1)}</em>` : ''}</i>`;
  let x = z, segs = '';
  for (const p of neg) { const w = -p.v / span * 100; x -= w; segs += seg(p, x, w); }
  x = z;
  for (const p of pos) { const w = p.v / span * 100; segs += seg(p, x, w); x += w; }
  const tot = mvFin(a.tot) ? a.tot : parts.reduce((s, p) => s + p.v, 0), tx = Math.max(0, Math.min(100, (L + tot) / span * 100));
  return `<span class="mv-sb${opt.mini ? ' mini' : ''}"><span class="tr">${segs}<i class="z" style="left:${z.toFixed(2)}%"></i>${opt.mini ? '' : `<b class="t" style="left:${tx.toFixed(2)}%" data-tip="${mvX('total ' + mvPct(tot))}"></b>`}</span></span>`;
}
function mvSplitLegend(a) {
  a = mvObj(a);
  const ser = { mkt: [a.bm, a.bm_r, a.beta_m], sec: [a.se, a.se_r, a.beta_s], ind: [a.ie, a.ie_r, a.beta_i] };
  return `<div class="mv-sl">${MV_COMP.map(([k, lab, def]) => {
    const s = ser[k], v = a[k];
    const sub = k === 'own' ? 'company-specific' : k === 'ind' && !a.ie ? 'no industry series — folded into sector' : s && s[0] ? `${mvX(s[0])} ${mvPct(s[1])}${mvFin(s[2]) ? ` · β ${s[2].toFixed(2)}` : ''}` : '';
    return `<span class="it" data-tip="${mvX(def)}"><i class="sw ${k}"></i><span class="k">${lab}</span><b class="${mvUpDn(v)}">${mvPct(v)}</b>${sub ? `<span class="muted">${sub}</span>` : ''}</span>`;
  }).join('')}</div>`;
}

/* ═══════════════════ 1 · Summary — the verdict as a dashboard ═══════════════════ */
function mvReactCls(v, dir) {
  const down = dir !== 'up';
  return v === 'overreaction' ? (down ? 'chip-green' : 'chip-amber') : v === 'underreaction' ? (down ? 'chip-red' : 'chip-green') : v === 'fair' ? 'chip-blue' : 'chip-grey';
}
const mvTone = cls => (/green/.test(cls) ? 'g' : /red/.test(cls) ? 'r' : /amber/.test(cls) ? 'a' : /blue/.test(cls) ? 'b' : 'n');
const MV_CONV = { high: 3, medium: 2, low: 1 };
const MV_RX_ORD = [['underreaction', 'Under'], ['fair', 'Fair'], ['overreaction', 'Over']];
const MV_TH_ORD = [['improved', 'Improved'], ['intact', 'Intact'], ['dented', 'Dented'], ['broken', 'Broken']];
const MV_ST_ORD = [['attractive', 'Attractive'], ['wait', 'Wait'], ['avoid', 'Avoid'], ['stretched', 'Ahead of itself']];
function mvScale(order, cur, toneOf, unk) {         // a segmented scale with the call lit in its colour
  return `<span class="mv-sc${unk ? ' unk' : ''}">${order.map(([k, lab]) => `<span class="${k === cur ? 'on ' + toneOf(k) : ''}">${lab}</span>`).join('')}${unk ? '<em>unclear — the evidence is mixed</em>' : ''}</span>`;
}
function mvHeadlineHtml(D) {
  return D && D.headline ? `<div class="mv-tap mv-hl">${mvTapBtn(`<span class="mv-cl" style="--cl:2">${mvRich(D.headline)}</span>`)}</div>` : '';
}
function mvCallHtml(D) {
  const v = mvObj(D.verdict), w = mvObj(D.window), dir = D.direction, conf = v.stance === 'attractive' || v.stance === 'stretched';
  const rx = MV_RX_ORD.some(o => o[0] === v.reaction) ? v.reaction : null, cv = MV_CONV[String(v.conviction || '').toLowerCase()] || 0;
  const stO = MV_ST_ORD.filter(o => o[0] !== 'stretched' || dir === 'up' || v.stance === 'stretched');
  const row = (k, pic, txt, tip) => `<div class="mv-tap mv-crw">${txt ? mvTapBtn(`<span class="k">${k}</span>${pic}`, tip ? ` data-tip="${mvX(tip)}"` : '') : `<div class="mv-th"${tip ? ` data-tip="${mvX(tip)}"` : ''}><span class="k">${k}</span>${pic}</div>`}${mvXp(txt)}</div>`;
  const why = mvArr(v.why).map((x, i) => {
    const [ld, rest] = mvGist(x);
    return `<div class="mv-tap mv-wy">${mvTapBtn(`<span class="no">${i + 1}</span><span class="t">${mvRich(ld || mvWords(x, 8))}</span>`)}${mvXp(`<p>${mvRich(ld ? rest : x)}</p>`)}</div>`;
  }).join('');
  const tk = (cls, ic, lab, txt) => (txt ? `<div class="mv-tap mv-tkr ${cls}">${mvTapBtn(`<span class="mv-tki" aria-hidden="true">${ic}</span><span class="t">${lab}</span>`)}${mvXp(`<p>${mvRich(txt)}</p>`)}</div>` : '');
  return `<section class="cv-card mv-pn mv-call">${mvHead('The call', `researched ${mvDate(D.as_of)} · ${mvX(String(w.label || '').toUpperCase())} ${mvPct(w.move_pct)}`)}
    ${row('Reaction', mvScale(MV_RX_ORD, rx, k => mvTone(mvReactCls(k, dir)), !rx), v.reaction_why ? `<p>${mvRich(v.reaction_why)}</p>` : '', 'The price change set against the change in the business: under-reaction · fair · over-reaction')}
    ${row('Thesis', mvScale(MV_TH_ORD, v.thesis, k => mvTone((MV_THESIS[k] || [])[1] || '')), '', 'Does the move break the long-term story (demand, moat, unit economics, balance sheet) or only the timing?')}
    ${row('Stance', mvScale(stO, v.stance, k => mvTone((MV_STANCE[k] || [])[1] || '')), '', 'A research view after the move — not personal advice, no price targets')}
    ${row('Conviction', `<span class="mv-dots" aria-label="${mvX(v.conviction || 'no')} conviction">${[1, 2, 3].map(i => `<i class="${i <= cv ? 'on' : ''}"></i>`).join('')}</span><span class="mv-cvl">${mvX(v.conviction || '—')}${v.horizon ? ` · ${mvX(v.horizon)}` : ''}</span>`, '', 'How sure the research is, and over what horizon')}
    ${why ? `<div class="mv-sub">Why</div><div class="mv-wys">${why}</div>` : ''}
    ${v.trigger || v.kill ? `<div class="mv-tks">${tk('tg', '✓', conf ? 'What would confirm the view' : 'What would make it attractive', v.trigger)}${tk('kl', '✕', 'What would prove it wrong', v.kill)}</div>` : ''}
  </section>`;
}
function mvSpark(R, w) {                            // the price over the chart's sessions, the window shaded, big days dotted
  const ch = mvObj(R.chart), px = mvArr(ch.px), n = px.length, ok = px.filter(mvFin);
  if (n < 2 || ok.length < 2) return '';
  const W = 320, H = 64, lo = Math.min(...ok), hi = Math.max(...ok), sp = hi - lo || 1, f = v => v.toFixed(1);
  const x = i => i / (n - 1) * W, y = v => H - 5 - (v - lo) / sp * (H - 10);
  let d = '', pen = false;
  px.forEach((v, i) => { if (mvFin(v)) { d += `${pen ? 'L' : 'M'}${f(x(i))},${f(y(v))}`; pen = true; } else pen = false; });
  const x0 = x(n - 1 - Math.min(n - 1, MV_WN[w] || 21)), at = new Map(mvArr(ch.dates).map((dt, i) => [dt, i])), li = n - 1 - px.slice().reverse().findIndex(mvFin);
  const dots = mvArr(R.days).map(dd => { const i = at.get(dd.d); return i === undefined || !mvFin(px[i]) ? '' : `<circle cx="${f(x(i))}" cy="${f(y(px[i]))}" r="3" class="${dd.r < 0 ? 'dn' : 'up'}"><title>${mvX(`${mvDate(dd.d)} ${mvPct(dd.r)}`)}</title></circle>`; }).join('');
  return `<svg class="mv-spark" viewBox="0 0 ${W} ${H}" role="img" aria-label="${mvX(`price over the last ${n} sessions, the window shaded, big days dotted`)}"><rect x="${f(x0)}" y="0" width="${f(W - x0)}" height="${H}" class="win"/><path d="${d}" class="ln"/>${dots}<circle cx="${f(x(li))}" cy="${f(y(px[li]))}" r="3.4" class="end"/></svg>`;
}
const MV_ZB2 = [[0, 1, 'z0'], [1, 2, 'z1'], [2, 3, 'z2'], [3, 99, 'z3']];
const mvZWord = a => (a < 1 ? 'normal' : a < 2 ? 'notable' : a < 3 ? 'unusual' : 'extreme');
function mvMoveHtml(R) {
  const w = MV.win, ret = mvObj(R.ret), z = mvObj(R.z)[w], p = mvObj(R.pct)[w], v = ret[w];
  const ww = w === '1d' ? '1w' : w, wl = MV_WINS.find(x => x[0] === ww)[1], j = { '1w': 2, '1m': 3, '3m': 4 }[ww], me = ret[ww];
  const pv = mvArr(R.peers).map(x => (Array.isArray(x) ? x[j] : null)).filter(mvFin), med = mvObj(R.peer_med)[ww];
  const rk = ww === '1m' && mvArr(R.rank).length === 2 && mvFin(R.rank[0]) ? R.rank : pv.length && mvFin(me) ? [pv.filter(x => x > me).length + 1, pv.length + 1] : null;
  const all = pv.concat(mvFin(me) ? [me] : []), az = mvFin(z) ? Math.abs(z) : null, zmax = Math.max(4, az ? Math.ceil(az) : 0);
  const a = mvObj(mvObj(R.attr)[mvAW(w)]), ctx = [a.bm && mvFin(a.bm_r) ? `${mvX(a.bm)} ${mvPct(a.bm_r)}` : '', mvFin(a.se_r) ? `sector ${mvPct(a.se_r)}` : ''].filter(Boolean).join(' · ');
  return `<section class="cv-card mv-pn mv-mv">${mvHead('The move', '', mvWinChips(R, true))}
    <div class="mv-bigr"><b class="mv-big ${mvUpDn(v)}">${mvPct(v)}</b><span class="muted">last ${MV_WLONG[w]} · to ${mvDate(R.d)}${ctx ? `<br>${ctx}` : ''}</span></div>
    ${mvSpark(R, w)}
    ${mvFin(z) ? `<div class="mv-row"><span class="k">Size for it</span><b class="v">${mvSig(z)}</b>${mvStrip({ lo: 0, hi: zmax, bands: MV_ZB2.map(([x0, x1, c]) => [x0, Math.min(x1, zmax), c]), v: az, dcls: mvUpDn(z), tip: 'The move ÷ this stock\'s own volatility over the year before: under 1σ normal, 1–2σ notable, 2–3σ unusual, 3σ+ extreme' })}<span class="s">${mvZWord(az)} for this stock${mvFin(p) ? ` · bigger than ${Math.round(p)}% of its ${MV_WADJ[w]} moves` : ''}</span></div>` : ''}
    ${rk && all.length > 1 ? `<div class="mv-row"><span class="k">Rank in industry</span><b class="v">${rk[0]}<small>/${rk[1]}</small></b>${mvStrip({ lo: Math.min(...all), hi: Math.max(...all), ticks: pv, med, v: me, dcls: mvUpDn(me), tip: `${wl} moves of same-industry peers in its market: tick = a peer, orange bar = the peer median, dot = this stock` })}<span class="s">${wl} · 1 = strongest · peer median ${mvPct(med)}</span></div>` : ''}
  </section>`;
}
function mvSplitPanelHtml(R) {
  const w = MV.win, aw = mvAW(w), a = mvObj(mvObj(R.attr)[aw]);
  if (!mvFin(a.tot)) return `<section class="cv-card mv-pn mv-split">${mvHead('What moved it')}<p class="cv-note">No split for this window — too little price history before it.</p></section>`;
  const L = mvLead(a);
  const big = !L ? '' : L.k !== 'mixed' ? `<div class="mv-bigr"><b class="mv-big"><i class="sw ${L.k}"></i>${Math.round(L.share * 100)}%</b><span class="muted">of the gross move was<br><b>${L.k === 'own' ? 'the company itself' : mvCompName(L.k).toLowerCase()}</b></span></div>`
    : `<div class="mv-bigr"><b class="mv-big">Mixed</b><span class="muted">${mvCompName(L.top[0]).toLowerCase()} and ${mvCompName(L.top[1]).toLowerCase()},<br>neither half of it</span></div>`;
  return `<section class="cv-card mv-pn mv-split">${mvHead('What moved it', `${MV_WINS.find(x => x[0] === aw)[1]} ${mvPct(a.tot)}${w === '1d' ? ' · from one week' : ''}`, '<a href="#" data-mv-pg="what" class="mv-more">waterfall →</a>')}${big}${mvSplitBar(a)}${mvSplitLegend(a)}</section>`;
}
function mvTy(d, lv) { const t = String(d.type || '').replace(/_/g, ' '); return t && t.toLowerCase() !== String(lv[0]).toLowerCase() && t !== String(d.level || '').replace(/_/g, ' ') ? `<span class="mv-ty">${mvX(t)}</span>` : ''; }
function mvShare(v, impact) {
  if (!mvFin(v)) return '';
  const w = Math.max(0, Math.min(100, v));
  return `<span class="mv-sh ${impact === 'pos' ? 'up' : 'dn'}" data-tip="${mvX(`explains roughly ${Math.round(w)}% of the move · ${impact === 'pos' ? 'pushed it up' : 'pushed it down'}`)}"><i style="width:${w.toFixed(0)}%"></i><em>${Math.round(w)}%</em></span>`;
}
function mvTags(d) {
  const t = [];
  if (d.new_info === true) t.push('<span class="mv-tag new" data-tip="genuinely new information">new info</span>');
  if (d.new_info === false) t.push('<span class="mv-tag" data-tip="narrative, rotation or positioning — no new facts">narrative</span>');
  if (MV_DUR[d.durability]) t.push(`<span class="mv-tag ${d.durability === 'structural' ? 'str' : ''}" data-tip="how long the effect should last">${MV_DUR[d.durability]}</span>`);
  return t.join('');
}
function mvCausesHtml(D) {                          // the drivers as ranked bars, coloured by level; the research text a tap away
  const ds = mvArr(D.drivers).slice().sort((x, y) => (y.share || 0) - (x.share || 0));
  if (!ds.length) return '';
  const mx = Math.max(1, ...ds.map(d => (mvFin(d.share) ? d.share : 0))) * 1.12, lv = d => MV_LEVEL[d.level] || [d.level || '—', 'flw'], tot = {};
  ds.forEach(d => { const k = lv(d)[1]; tot[k] = (tot[k] || 0) + (mvFin(d.share) && d.share > 0 ? d.share : 0); });
  return `<section class="cv-card mv-cz">${mvHead('Why it moved', 'the causes, ranked by how much of the move each explains — tap one to read it')}
    <div class="mv-czl">${ds.map((d, i) => { const L = lv(d), sh = mvFin(d.share) ? Math.max(0, Math.min(100, d.share)) : null;
      return `<div class="mv-tap mv-czr ${L[1]}">${mvTapBtn(`<span class="no">${i + 1}</span><span class="t">${mvX(d.title || '')}</span><span class="mv-czb ${d.impact === 'pos' ? 'up' : 'dn'}">${sh != null ? `<i style="width:${(sh / mx * 100).toFixed(1)}%"></i><em>${Math.round(sh)}%</em>` : ''}</span><span class="tg"><span class="mv-lv ${L[1]}">${mvX(L[0])}</span>${mvTags(d)}</span>`)}${mvXp(`<p>${d.date ? `<b>${mvWhen(d.date)}</b> · ` : ''}${mvRich(d.detail || '')}${mvSrc(D, d.src)}</p>${mvTy(d, L) ? `<p>${mvTy(d, L)}</p>` : ''}`)}</div>`; }).join('')}</div>
    <div class="mv-legend">${Object.keys(tot).map(k => `<span><i class="sw ${k}"></i>${mvX((Object.values(MV_LEVEL).find(x => x[1] === k) || [k])[0])} ${Math.round(tot[k])}%</span>`).join('')}<span class="muted">bar = share of the move · new info = genuinely new facts · narrative = rotation or positioning</span></div></section>`;
}
function mvPricedMeter(p) {                       // how much of a worry the price already reflects, as a small filled bar
  const w = { not: 8, partly: 50, fully: 100 }[p];
  if (w == null) return '';
  return `<span class="mv-pm" data-tip="${mvX(`How much of this worry the price already reflects: ${MV_PRICED[p]}`)}"><span class="mv-pml">priced in</span><span class="tr"><i style="width:${w}%"></i></span><em>${mvX(MV_PRICED[p])}</em></span>`;
}
const MV_VAL_ORD = [['overblown', 'Overblown'], ['unproven', 'Unproven'], ['partly_valid', 'Partly valid'], ['valid', 'Valid']];
const MV_SEV_ORD = [['h', 'High'], ['m', 'Medium'], ['l', 'Low']];
function mvWorriesHtml(D) {                         // the concerns on a validity × severity grid; fill = how much the price holds
  const cs = mvArr(D.concerns).map(c => ({ c })).sort((a, b) => 'hml'.indexOf(a.c.sev) - 'hml'.indexOf(b.c.sev));
  if (!cs.length) return '';
  cs.forEach((o, i) => { o.n = i + 1; });
  const pi = c => ({ fully: 'pf', partly: 'pp', not: 'pn' }[c.priced_in] || 'px');
  let grid = '';
  MV_SEV_ORD.forEach(([sk, sl], si) => {
    grid += `<span class="yl">${sl}</span>`;
    MV_VAL_ORD.forEach(([vk], vi) => { grid += `<div class="c rk${2 - si + vi}">${cs.filter(o => o.c.sev === sk && o.c.validity === vk).map(o => `<button type="button" class="mv-bub ${pi(o.c)}" data-mv-wsel="${o.n}" data-tip="${mvX(`${o.n}. ${o.c.concern || ''}`)}">${o.n}</button>`).join('')}</div>`; });
  });
  grid += `<span class="yl"></span>${MV_VAL_ORD.map(([, l]) => `<span class="xl">${l}</span>`).join('')}`;
  const part = (lab, t) => (t ? `<p><span class="lab">${lab}</span>${mvRich(t)}</p>` : '');
  const list = cs.map(o => { const c = o.c, va = MV_VALID[c.validity] || ['—', 'chip-grey'], sv = MV_SEV[c.sev] || ['—', 'chip-grey'];
    return `<div class="mv-tap mv-wli" data-n="${o.n}">${mvTapBtn(`<span class="mv-bub sm ${pi(c)}">${o.n}</span><span class="t">${mvX(c.concern || '')}</span><span class="m">${mvChip(va[0], va[1])}${mvChip(sv[0], sv[1])}${mvPricedMeter(c.priced_in)}${c.by ? `<span class="mv-by">by ${mvWhen(c.by)}</span>` : ''}</span>`)}${mvXp(part('Why it worries', c.detail) + part('Bull view', c.bull_view) + part('Evidence', c.evidence) + part('Watch', c.watch) + (mvArr(c.src).length ? `<p>${mvSrc(D, c.src)}</p>` : ''))}</div>`; }).join('');
  return `<section class="cv-card mv-worry">${mvHead('Worries map', 'how valid each worry is, how much it would hurt, how much the price already holds — tap one')}
    <div class="mv-wm" role="img" aria-label="Investor worries by validity and severity">${grid}</div>
    <div class="mv-wmk"><span>severity ↑ · validity →</span><span><span class="mv-bub sm pf"></span>fully priced in</span><span><span class="mv-bub sm pp"></span>partly</span><span><span class="mv-bub sm pn"></span>not yet</span><span class="muted">top right = the real risks</span></div>
    <div class="mv-wlist">${list}</div></section>`;
}
function mvCaseHtml(D) {
  const L = mvArr(D.bull), Rr = mvArr(D.bear);
  if (!L.length && !Rr.length) return '';
  const it = (x, k) => `<div class="mv-tap mv-bp ${k}">${mvTapBtn(`<span class="mv-bbi ${k}" aria-hidden="true">${k === 'bull' ? '+' : '−'}</span><span class="t">${mvRich(x.point || '')}</span>`)}${mvXp(`<p>${mvRich(x.evidence || '')}${mvSrc(D, x.src)}</p>`)}</div>`;
  return `<section class="cv-card mv-case">${mvHead('Bull vs bear', 'the strongest points on each side — tap one for its evidence')}
    <div class="mv-bal" role="img" aria-label="${L.length} bull points, ${Rr.length} bear points">${L.length ? `<span class="b" style="flex:${L.length}">${L.length} bull</span>` : ''}${Rr.length ? `<span class="r" style="flex:${Rr.length}">${Rr.length} bear</span>` : ''}</div>
    <div class="mv-cols"><div>${L.map(x => it(x, 'bull')).join('')}</div><div>${Rr.map(x => it(x, 'bear')).join('')}</div></div></section>`;
}
function mvGapHtml(D) {                             // price against estimates as two bars, and what the gap says
  const f = mvObj(D && D.fundamentals_vs_price), p = f.price_chg, e = f.est_chg_pct, g = String(f.guide_chg || '').trim();
  if (!f.read && !f.est_chg && !mvFin(p)) return '';
  const mx = Math.max(5, Math.abs(mvFin(p) ? p : 0), Math.abs(mvFin(e) ? e : 0));
  const row = (lab, v) => `<div class="mv-fr"><span class="k">${lab}</span><span class="b">${mvDv(v, mx)}</span><b class="${mvUpDn(v)}">${mvPct(v)}</b></div>`;
  let call = '', tone = 'n';
  if (mvFin(p) && mvFin(e)) {
    const same = e !== 0 && Math.sign(p) === Math.sign(e);
    if (same && Math.abs(e) >= Math.abs(p) * 0.6) { call = 'The numbers moved too — fundamentals'; tone = 'b'; }
    else if (!same || Math.abs(e) < Math.abs(p) / 4) { call = `Multiple ${p < 0 ? 'compression' : 'expansion'} — sentiment, not the numbers`; tone = 'a'; }
    else { call = 'Partly the numbers, mostly sentiment'; tone = 'a'; }
  } else if (mvFin(p)) call = 'Estimates not quantified — see the read';
  const gk = (g.match(/^(raised|held|cut|none)/i) || [])[1], gl = gk ? gk.toLowerCase() : '';
  return `<section class="cv-card mv-gap">${mvHead('Price vs the numbers', 'did estimates move as much as the stock?')}
    ${mvFin(p) ? row('Price', p) : ''}${mvFin(e) ? row('Estimates', e) : ''}
    <div class="mv-gapc">${call ? `<b class="${tone}">${call}</b>` : ''}${gl ? mvChip('guidance ' + gl, { raised: 'chip-green', held: 'chip-blue', cut: 'chip-red', none: 'chip-grey' }[gl]) : ''}</div>
    ${f.read || f.est_chg || g ? `<div class="mv-tap mv-gapt">${mvTapBtn('<span class="t">The read</span>')}${mvXp(`${f.read ? `<p><b>${mvRich(f.read)}</b></p>` : ''}${f.est_chg ? `<p><span class="lab">Estimates</span>${mvRich(f.est_chg)}</p>` : ''}${g ? `<p><span class="lab">Guidance</span>${mvRich(g)}</p>` : ''}`)}</div>` : ''}</section>`;
}
function mvValMiniHtml(R) {                          // a month ago (○) → now (●) on its 3-year range
  const V = mvObj(R.val), now = mvObj(V.now), m1 = mvObj(V.m1), H = mvObj(V.hist), chg = mvObj(V.chg);
  const rows = [['fpe', 'Fwd P/E'], ['pe', 'P/E'], ['ev_s', 'EV/S'], ['req_g', 'Implied growth']].filter(([k]) => mvFin(now[k]) && mvFin(m1[k]) && (mvIsPct(k) || (now[k] > 0 && m1[k] > 0)));
  if (!rows.length) return '';
  return `<section class="cv-card mv-pn mv-vm">${mvHead('Valuation reset', 'a month ago → now', '<a href="#" data-mv-pg="val" class="mv-more">valuation →</a>')}
    ${rows.map(([k, lab]) => { const h = mvObj(H[k]), vs = [now[k], m1[k], h.lo, h.hi].filter(mvFin), lo = Math.min(...vs), hi = Math.max(...vs), pad = (hi - lo || Math.abs(hi) || 1) * 0.1, c = mvVchg(k, now[k], m1[k], chg[k]);
      return `<div class="mv-row"><span class="k">${lab}</span><b class="v">${mvVf(k, now[k])}</b>${mvStrip({ lo: lo - pad, hi: hi + pad, bands: mvFin(h.lo) && mvFin(h.hi) ? [[h.lo, h.hi, 'rg']] : [], was: m1[k], v: now[k], dcls: mvUpDn(now[k] - m1[k]), tip: `a month ago ${mvVf(k, m1[k])} → now ${mvVf(k, now[k])}${mvFin(h.lo) ? ` · 3-year range ${mvVf(k, h.lo)} – ${mvVf(k, h.hi)}` : ''}` })}<span class="s">was ${mvVf(k, m1[k])} · ${mvIsPct(k) ? mvPts(c) : mvPct(c, 0)}</span></div>`; }).join('')}
    <div class="mv-legend"><span><i class="mv-rk was"></i>a month ago</span><span><i class="mv-rk now"></i>now</span><span><i class="mv-rk band"></i>3-year range</span></div></section>`;
}
function mvNextHtml(D, R) {                         // the dated catalysts on a rail, nearest first
  const cs = mvArr(D && D.catalysts).slice().sort((a, b) => String(a.d || '').localeCompare(String(b.d || ''))), e = mvObj(R && R.earn);
  const items = cs.map(c => [c.d, mvX(c.event || ''), mvRich(c.why || '')]);
  if (!items.length && e.next) items.push([e.next, 'Next earnings report', `the next hard numbers${e.last ? ` (last: ${mvDate(e.last)}${mvFin(e.last_rx) ? `, ${mvPct(e.last_rx)} on the day` : ''})` : ''}`]);
  if (!items.length) return '';
  return `<section class="cv-card mv-nx">${mvHead('What\'s next', 'the dated events that settle the debate — tap one for what it resolves')}
    <div class="mv-rail">${items.map(([d, ev, why]) => { const [big, small, ms] = mvDateBlock(d);
      return `<div class="mv-tap mv-nxi">${mvTapBtn(`<span class="dt"><b>${big}</b>${small ? `<span>${mvX(small)}</span>` : ''}</span><span class="e">${ev}</span>${mvCountdown(ms)}`)}${mvXp(why ? `<p>${why}</p>` : '')}</div>`; }).join('')}</div></section>`;
}
function mvDaysMiniHtml(R) {
  const days = mvArr(R.days).slice(0, 6);
  if (!days.length) return '';
  const mx = Math.max(2, ...days.map(d => (mvFin(d.r) ? Math.abs(d.r) : 0)));
  return `<section class="cv-card mv-pn mv-dmini">${mvHead('Biggest days', 'last 3 months, by size for this stock', `<a href="#" data-mv-pg="what" class="mv-more">all ${mvArr(R.days).length} →</a>`)}
    ${days.map(d => `<div class="mv-row"><span class="k">${mvDate(d.d, true)}${d.earn ? ' · report' : ''}</span><b class="v ${mvUpDn(d.r)}">${mvPct(d.r)}</b><span class="bx">${mvDv(d.r, mx)}</span><span class="s">${mvSig(d.z)} · ${mvPct(d.ex)} vs market${mvFin(d.rv) ? ` · volume ${d.rv.toFixed(1)}×` : ''}</span></div>`).join('')}</section>`;
}
function mvAutoHtml(S, R) {
  const st = mvStatus(S);
  return `<section class="cv-card cv-verdict mv-verdict mv-auto">
    <div class="blg-pills mv-pills">${mvChip('Not researched yet', 'chip-grey mv-muted', st.line)}<span class="lab">Research</span>${mvChip(st.k, st.cls, st.line)}</div>
    <p class="mv-one"><b>${mvX(R.auto || '')}</b></p>
    <p class="mv-wl muted">${mvX(st.line)}</p></section>`;
}
function mvSummaryHtml(S, D, R) {
  const intro = mvIntro(D ? 'The research verdict drawn as a dashboard: the call, the move, what moved it, the causes ranked, the worries, bull against bear, price against the numbers, and what comes next.'
    : 'Not researched yet: the move, what moved it and the valuation reset are computed from prices for every company.',
  ['<b>Tap</b> any item — a cause, a worry, a point, a date — to read its research text; <b>Text ▸ On</b> (top right) opens them all.',
    '<b>Reaction</b> compares the price change with the change in fundamentals: an <i>over-reaction</i> needs evidence the business changed far less than the price. <b>Stance</b> is a research view, not personal advice; there are no price targets.',
    '<b>Size</b> is the move in units of this stock\'s own volatility (σ) over the year before; the percentile ranks it against every same-length move since about 2021.',
    '<b>What moved it</b> splits the move: market (beta × the market), sector beyond the market, sub-industry beyond the sector, and the rest — the company itself. The parts add up to the move exactly.']);
  if (D) return [intro, mvHeadlineHtml(D), `<div class="mv-p3">${mvCallHtml(D)}${mvMoveHtml(R)}${mvSplitPanelHtml(R)}</div>`, mvCausesHtml(D),
    `<div class="mv-2col">${mvWorriesHtml(D)}${mvCaseHtml(D)}</div>`, `<div class="mv-2col">${mvGapHtml(D)}${mvValMiniHtml(R)}</div>`, mvNextHtml(D, R)].join('');
  const vm = mvValMiniHtml(R);
  return [intro, mvAutoHtml(S, R), `<div class="mv-p3">${mvMoveHtml(R)}${mvSplitPanelHtml(R)}${vm || mvDaysMiniHtml(R)}</div>`, vm ? mvDaysMiniHtml(R) : '', mvNextHtml(null, R)].join('');
}

/* ═══════════════════ 2 · What moved it ═══════════════════ */
function mvWaterfallHtml(R) {
  const aw = mvAW(MV.win), a = mvObj(mvObj(R.attr)[aw]);
  if (!mvFin(a.tot)) return `<section class="cv-card mv-wf">${mvHead('Market → company waterfall')}<p class="cv-note">No split for this window — too little price history before it.</p></section>`;
  const st = [['mkt', a.bm, a.bm_r, a.beta_m, null], ['sec', a.se, a.se_r, a.beta_s, a.bm_r], ['ind', a.ie, a.ie_r, a.beta_i, a.se_r], ['own', null, null, null, null]];
  let c = 0;
  const rows = st.map(([k, nm, r, b, base]) => { const v = mvFin(a[k]) ? a[k] : 0, o = { k, nm, r, b, base, s: c, e: c + v, v }; c += v; return o; });
  const tot = a.tot, vals = [0, tot, ...rows.flatMap(r => [r.s, r.e])];
  let lo = Math.min(...vals), hi = Math.max(...vals);
  const pad = (hi - lo || 1) * 0.04; lo -= pad; hi += pad;
  const X = v => (v - lo) / (hi - lo) * 100, z = X(0);
  const sub = r => {
    if (r.k === 'own') return 'what is left: the company itself';
    if (r.k === 'ind' && !r.nm) return 'no industry series (fewer than 5 same-industry names) — folded into sector';
    const ex = mvFin(r.r) && mvFin(r.base) ? ` (${mvPct(r.r - r.base)} vs ${r.k === 'sec' ? 'market' : 'sector'})` : '';
    return `${mvX(r.nm || '')} ${mvPct(r.r)}${ex}${mvFin(r.b) ? ` × β ${r.b.toFixed(2)}` : ''}`;
  };
  const bar = (k, s, e, v, cls) => {
    const l = X(Math.min(s, e)), w = Math.max(0.6, Math.abs(X(e) - X(s))), inside = w >= 13;
    const lab = `<em class="${inside ? 'in' : ''}" style="${inside ? `left:${(l + w / 2).toFixed(2)}%;transform:translateX(-50%)` : l + w > 78 ? `right:${(100 - l + 1).toFixed(2)}%` : `left:${(l + w + 1).toFixed(2)}%`}">${mvNum(v, 1)}</em>`;
    return `<span class="t"><i class="z" style="left:${z.toFixed(2)}%"></i><i class="b ${k}${cls ? ' ' + cls : ''}" style="left:${l.toFixed(2)}%;width:${w.toFixed(2)}%"></i>${lab}</span>`;
  };
  const html = rows.map(r => `<div class="mv-wfr ${r.k}" data-tip="${mvX((MV_COMP.find(x => x[0] === r.k) || [])[2] || '')}"><div class="l"><b>${mvCompName(r.k)}</b><span class="muted">${sub(r)}</span></div>${bar(r.k, r.s, r.e, r.v)}</div>`).join('')
    + `<div class="mv-wfr tot"><div class="l"><b>Total</b><span class="muted">${MV_WINS.find(x => x[0] === aw)[1]} move, to ${mvDate(R.d)}</span></div>${bar('tot', 0, tot, tot, tot < 0 ? 'dn' : 'up')}</div>`;
  return `<section class="cv-card mv-wf">${mvHead('Market → company waterfall', 'each step adds its share of the move')}${html}<p class="mv-lead">${mvLeadLine(mvLead(a))}</p></section>`;
}
function mvChartCardHtml(R, D) {
  const A = mvObj(R.attr), a = mvObj(A['1m'] || A['1w'] || A['3m']), ch = mvObj(R.chart), n = mvArr(ch.dates).length, story = MV.pg === 'story';
  const k70 = arr => { const v = mvArr(arr).filter(mvFin); return v.length > 1 ? (v[v.length - 1] / v[0] - 1) * 100 : null; };
  const lg = [['stock', `${mvX(mvSym(R.sym))}`, k70(ch.px)], ['mkt', mvX(a.bm || 'market'), k70(ch.mkt)], ['sec', mvX(a.se || 'sector'), k70(ch.sec)], ['ind', mvX(a.ie || 'industry'), k70(ch.ind)]]
    .filter(([k]) => k === 'stock' ? mvArr(ch.px).some(mvFin) : mvArr(ch[k]).some(mvFin));
  return `<section class="cv-card mv-chcard">${mvHead(story ? 'The move, day by day' : 'Price against its market, sector and industry', `last ${n || 70} sessions in % from the first day · bars = each day's move${D ? ' · numbered pins = research events' : ''}`)}
    <div class="mv-chart" id="mv-chart"></div>
    <div class="mv-legend">${lg.map(([k, nm, v]) => `<span><i class="sw ln ${k}"></i>${nm} <b class="${mvUpDn(v)}">${mvPct(v)}</b></span>`).join('')}<span class="muted"><i class="mv-mk dn"></i> big-move day${D ? ' · <span class="mv-pin sm">1</span> research event' : ''} · shaded: the ${MV_WINS.find(w => w[0] === mvAW(MV.win))[1]} window</span></div>
    <p class="mv-chnote" id="mv-chnote">${MV.pt ? mvPtNote(MV.pt) : 'Tap or hover a pin, a dot or a bar for that day: the move, its size, volume and what happened.'}</p></section>`;
}
function mvPtNote(key) {                           // "d:2026-11-05" (a big day) or "e:2026-11-05" (a research event)
  const C = MV.cur, R = C && C.R, D = C && C.D, d = String(key || '').slice(2);
  if (!R || !d) return '';
  const day = mvArr(R.days).find(x => x.d === d), evs = mvArr(D && D.timeline).filter(t => t.d === d);
  const parts = [`<b>${mvDate(d)}</b>`];
  if (day) parts.push(`${mvRx(day.r)} on the day (${mvSig(day.z)}, ${mvPct(day.ex)} vs market${mvFin(day.rv) ? `, volume ${day.rv.toFixed(1)}×` : ''}${mvFin(day.gap) && Math.abs(day.gap) >= 0.5 ? `, gap ${mvPct(day.gap)}` : ''}${day.earn ? ', earnings' : ''})`);
  else if (evs.length && mvFin(evs[0].rx)) parts.push(`${mvRx(evs[0].rx)} on the day`);
  evs.forEach(t => parts.push(`${mvX(t.event || '')}${mvSrc(D, t.src)}`));
  return parts.join(' · ');
}
function mvTicks(lo, hi, n) {
  if (!(hi - lo > 0) || !(n > 0)) return [lo];
  const span = hi - lo, raw = span / n, mag = Math.pow(10, Math.floor(Math.log10(raw))), st = [1, 2, 2.5, 5, 10].map(m => m * mag).find(s => s >= raw) || raw;
  const out = []; for (let v = Math.ceil(lo / st) * st; v <= hi + 1e-9; v += st) out.push(+v.toFixed(10));
  return out;
}
function mvDrawChart() {
  const box = document.getElementById('mv-chart'), C = MV.cur;
  if (!box || !C || !C.R) return;
  const R = C.R, D = C.D, ch = mvObj(R.chart), dates = mvArr(ch.dates), n = dates.length;
  const ser = [['px', 'stock'], ['mkt', 'mkt'], ['sec', 'sec'], ['ind', 'ind']].map(([k, c]) => ({ k, c, v: mvArr(ch[k]).slice(0, n) })).filter(s => s.v.filter(mvFin).length > 1);
  const px = ser.length && ser[0].k === 'px' ? ser[0].v : [], base = px.find(v => mvFin(v) && v > 0);
  if (n < 2 || !base) { box.innerHTML = '<p class="cv-note">No price history on file for the chart.</p>'; return; }
  const W = Math.max(280, box.clientWidth || 600), sm = W < 520, H1 = sm ? 160 : 200, LH = sm ? 52 : 64, GP = 16, ml = 44, mr = sm ? 10 : 100, mt = 14, mb = 20, H = mt + H1 + GP + LH + mb, f1 = v => v.toFixed(1);
  const all = ser.flatMap(s => s.v.filter(mvFin));
  let lo = Math.min(...all), hi = Math.max(...all);
  const pad = (hi - lo || hi || 1) * 0.07; lo -= pad; hi += pad;
  const x = i => ml + i / (n - 1) * (W - ml - mr), y = v => mt + (hi - v) / (hi - lo) * H1, P = v => (v / base - 1) * 100;
  const ly0 = mt + H1 + GP, lmid = ly0 + LH / 2;
  const rets = px.map((v, i) => (i && mvFin(v) && mvFin(px[i - 1]) && px[i - 1] > 0 ? (v / px[i - 1] - 1) * 100 : null));
  const absr = rets.filter(mvFin).map(Math.abs).sort((p, q) => p - q), p90 = absr.length ? absr[Math.floor(absr.length * 0.9)] : 2;
  const rmx = Math.max(2, Math.min(absr.length ? absr[absr.length - 1] : 2, p90 * 2.5)), ly = r => lmid - Math.max(-rmx, Math.min(rmx, r)) / rmx * (LH / 2 - 1);   // typical days set the scale; an outlier is clipped at the edge
  const at = new Map(dates.map((d, i) => [d, i])), evAt = new Map(), big = new Map();
  mvTl(D).forEach(t => { const i = at.get(t.d); if (i === undefined) return; if (!evAt.has(i)) evAt.set(i, []); evAt.get(i).push(t); });
  mvArr(R.days).forEach(d => { const i = at.get(d.d); if (i !== undefined) big.set(i, d); });
  const kc = t => (MV_KIND[t.kind] || ['', 'own'])[1];
  let g = '';
  const wn = Math.min(n - 1, MV_WN[mvAW(MV.win)] || 21), x0 = x(n - 1 - wn);
  g += `<rect x="${f1(x0)}" y="${mt}" width="${f1(x(n - 1) - x0)}" height="${f1(ly0 + LH - mt)}" class="win"/><text x="${f1(x0 + 4)}" y="${mt + 10}" class="wl">${MV_WINS.find(w => w[0] === mvAW(MV.win))[1]}</text>`;
  for (const p of mvTicks(P(lo), P(hi), sm ? 3 : 4)) {
    const yy = y(base * (1 + p / 100)), z = Math.abs(p) < 1e-9;
    g += `<line x1="${ml}" x2="${W - mr}" y1="${f1(yy)}" y2="${f1(yy)}" class="grid${z ? ' z' : ''}"/><text x="${ml - 5}" y="${f1(yy + 3)}" class="ax" text-anchor="end">${z ? '0%' : (p > 0 ? '+' : '−') + (+Math.abs(p).toFixed(1)) + '%'}</text>`;
  }
  const nt = sm ? 3 : 5;
  for (let j = 0; j < nt; j++) { const i = Math.round(j * (n - 1) / (nt - 1)); g += `<text x="${f1(x(i))}" y="${H - 5}" class="ax" text-anchor="${j === 0 ? 'start' : j === nt - 1 ? 'end' : 'middle'}">${mvDate(dates[i], true)}</text>`; }
  let ap = '', sp = '', pen = false, first = null, last = null;
  px.forEach((v, i) => { if (!mvFin(v)) { pen = false; return; } const q = `${f1(x(i))},${f1(y(v))}`; sp += `${pen ? 'L' : 'M'}${q}`; ap += `${first === null ? 'M' : 'L'}${q}`; if (first === null) first = i; last = i; pen = true; });
  g += `<path d="${ap}L${f1(x(last))},${f1(mt + H1)}L${f1(x(first))},${f1(mt + H1)}Z" class="ar"/>`;
  for (const s of ser.slice(1)) { let d = '', pn = false; s.v.forEach((v, i) => { if (mvFin(v)) { d += `${pn ? 'L' : 'M'}${f1(x(i))},${f1(y(v))}`; pn = true; } else pn = false; }); g += `<path d="${d}" class="ln ${s.c}"/>`; }
  g += `<path d="${sp}" class="ln stock"/>`;
  if (!sm) {                                         // each line named at its end with its % since the first day, pushed apart so labels never overlap
    const nm = { px: mvSym(R.sym), mkt: 'market', sec: 'sector', ind: 'sub-ind.' };
    const labs = ser.map(s => { const li = s.v.length - 1 - s.v.slice().reverse().findIndex(mvFin); return { c: s.c, y: y(s.v[li]), t: `${nm[s.k]} ${mvPct(P(s.v[li]), 0)}` }; }).sort((a, b) => a.y - b.y);
    for (let i = 1; i < labs.length; i++) if (labs[i].y - labs[i - 1].y < 12) labs[i].y = labs[i - 1].y + 12;
    labs.forEach(l => { g += `<text x="${W - mr + 6}" y="${f1(l.y + 3)}" class="el ${l.c}">${mvX(l.t)}</text>`; });
  }
  g += `<line x1="${ml}" x2="${W - mr}" y1="${f1(lmid)}" y2="${f1(lmid)}" class="grid z"/><text x="${ml - 5}" y="${f1(ly0 + 8)}" class="ax" text-anchor="end">+${rmx.toFixed(0)}%</text><text x="${ml - 5}" y="${f1(ly0 + LH)}" class="ax" text-anchor="end">−${rmx.toFixed(0)}%</text>`;
  if (!sm) g += `<text x="${W - mr + 6}" y="${f1(lmid + 3)}" class="el">each day</text>`;
  const bw = Math.max(1.5, (W - ml - mr) / n * 0.62);
  rets.forEach((r, i) => {
    if (!mvFin(r)) return;
    const es = evAt.get(i), bd = big.get(i), y1 = ly(Math.max(r, 0)), h = Math.max(1, ly(Math.min(r, 0)) - y1), key = es ? 'e:' + dates[i] : bd ? 'd:' + dates[i] : '';
    const cls = es ? 'bar ev ' + kc(es[0]) : bd ? 'bar big ' + (r < 0 ? 'dn' : 'up') : 'bar ' + (r < 0 ? 'dn' : 'up');
    g += `<rect x="${f1(x(i) - bw / 2)}" y="${f1(y1)}" width="${f1(bw)}" height="${f1(h)}" class="${cls}${key && MV.pt === key ? ' on' : ''}"${key ? ` data-mv-pt="${key}"` : ''} data-tip="${mvX(`${mvDate(dates[i])} · ${mvPct(r)}${es ? ' · ' + es.map(t => t.n + '. ' + mvLabel(t.event)).join(' · ') : ''}`)}"/>`;
  });
  big.forEach((dd, i) => {
    if (evAt.has(i) || !mvFin(px[i])) return;
    const cx = f1(x(i)), cy = f1(y(px[i]));
    g += `<g class="pt day ${dd.r < 0 ? 'dn' : 'up'}${MV.pt === 'd:' + dd.d ? ' on' : ''}" data-mv-pt="d:${mvX(dd.d)}" data-tip="${mvX(`${mvDate(dd.d)} · ${mvPct(dd.r)} (${mvSig(dd.z)}) · ${mvPct(dd.ex)} vs market`)}"><circle cx="${cx}" cy="${cy}" r="9" class="hit"/><circle cx="${cx}" cy="${cy}" r="3.6" class="dot"/></g>`;
  });
  let lastX = -99, lvl = 0;
  [...evAt.keys()].sort((a, b) => a - b).forEach(i => {
    if (!mvFin(px[i])) return;
    const es = evAt.get(i), t = es[0], cxn = x(i);
    lvl = cxn - lastX < 19 ? (lvl + 1) % 3 : 0; lastX = cxn;
    const py = y(px[i]), cy = Math.max(mt + 8, py - 14 - lvl * 17), cx = f1(cxn);
    g += `<g class="pt pin ${kc(t)}${MV.pt === 'e:' + t.d ? ' on' : ''}" data-mv-pt="e:${mvX(t.d)}" data-tip="${mvX(es.map(e => `${e.n}. ${mvLabel(e.event)}`).join(' · ') + (mvFin(t.rx) ? ' · ' + mvPct(t.rx) + ' that day' : ''))}"><line x1="${cx}" x2="${cx}" y1="${f1(cy + 8)}" y2="${f1(py)}" class="stem"/><circle cx="${cx}" cy="${f1(cy)}" r="8" class="pc"/><text x="${cx}" y="${f1(cy + 3.4)}" text-anchor="middle" class="pn">${t.n}</text></g>`;
  });
  box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="${mvX(`${mvSym(R.sym)} since ${mvDate(dates[0])} in % from that day, each day's move below`)}">${g}</svg>`;
}
function mvPeersHtml(R) {
  const P = mvArr(R.peers).filter(p => Array.isArray(p) && p[0]), ret = mvObj(R.ret), pm = mvObj(R.peer_med);
  const down = !(mvFin(ret['1m']) && ret['1m'] > 0);
  if (!P.length) return `<section class="cv-card mv-peers">${mvHead(down ? 'Who fell with it' : 'Who rose with it')}<p class="cv-note">No same-industry peers in this market on file.</p></section>`;
  const rows = P.map(p => ({ s: p[0], n: p[1], r: [p[2], p[3], p[4]] })).concat([{ s: R.sym, n: R.name, r: [ret['1w'], ret['1m'], ret['3m']], me: true }]);
  rows.sort((a, b) => ((mvFin(a.r[1]) ? a.r[1] : 1e9 * (down ? 1 : -1)) - (mvFin(b.r[1]) ? b.r[1] : 1e9 * (down ? 1 : -1))) * (down ? 1 : -1));
  const mx = [0, 1, 2].map(i => Math.max(1, ...rows.map(r => (mvFin(r.r[i]) ? Math.abs(r.r[i]) : 0))));
  const cell = (v, i) => `<td class="b"><span class="mv-num ${mvUpDn(v)}">${mvPct(v)}</span>${mvDv(v, mx[i])}</td>`;
  return `<section class="cv-card mv-peers">${mvHead(down ? 'Who fell with it' : 'Who rose with it', `same industry, same market, by size · ${mvX(R.ind || '')}`)}
    <div class="blg-scroll"><table class="mv-tbl mv-peert"><thead><tr><th>Company</th><th>1W</th><th>1M</th><th>3M</th></tr></thead><tbody>
    ${rows.map(r => `<tr class="${r.me ? 'me' : ''}"><td class="n">${r.me ? `<span class="mv-co me"><b>${mvX(mvSym(r.s))}</b> ${mvX(mvShort(r.n))}</span>` : mvCo(r.s, r.n)}</td>${r.r.map(cell).join('')}</tr>`).join('')}
    <tr class="med"><td class="n"><b>Peer median</b>${mvArr(R.rank).length === 2 && mvFin(R.rank[0]) ? ` <span class="muted">· ${mvX(mvSym(R.sym))} ranks ${R.rank[0]} of ${R.rank[1]} over 1M (1 = strongest)</span>` : ''}</td>${['1w', '1m', '3m'].map((k, i) => cell(pm[k], i)).join('')}</tr>
    </tbody></table></div></section>`;
}
function mvDaysTable(R, D, list) {                  // the big days as bars: day move, size, vs market, volume, gap, report; the research event a tap away
  const days = list || mvArr(R.days);
  if (!days.length) return '<p class="cv-note">No big-move days on file.</p>';
  const mx = Math.max(2, ...days.map(d => (mvFin(d.r) ? Math.abs(d.r) : 0))), ev = d => mvTl(D).filter(t => t.d === d);
  return `<div class="mv-dys">${days.map(d => {
    const es = ev(d.d), row = `<span class="d">${mvDate(d.d, true)}</span><b class="v ${mvUpDn(d.r)}">${mvPct(d.r)}</b><span class="bx">${mvDv(d.r, mx)}</span><span class="z">${mvSig(d.z)}</span><span class="s">${mvPct(d.ex)} vs market${mvFin(d.rv) ? ` · volume ${d.rv.toFixed(1)}×` : ''}${mvFin(d.gap) && Math.abs(d.gap) >= 0.5 ? ` · gap ${mvPct(d.gap)}` : ''}${d.earn ? ' · <span class="mv-tag">report</span>' : ''}${es.length ? ` · <span class="lbl">${es[0].n}. ${mvX(mvLabel(es[0].event))}</span>` : ''}</span>`;
    return es.length ? `<div class="mv-tap mv-dy">${mvTapBtn(row)}${mvXp(es.map(t => `<p>${mvX(t.event || '')}${mvSrc(D, t.src)}</p>`).join(''))}</div>` : `<div class="mv-dy"><div class="mv-th">${row}<i></i></div></div>`;
  }).join('')}</div>`;
}
function mvWhatHtml(S, D, R) {
  return [
    mvIntro('Where the move came from: the market first, then the sector beyond the market, the sub-industry beyond the sector, and what is left — the company itself.',
      ['Betas are measured on the year <i>before</i> the window, so the window cannot flatter its own split. The sub-industry series is an equal-weight average of same-market, same-industry names with the stock left out (5+ names, else folded into the sector).',
        'On the chart every line starts at the stock\'s own price 70 sessions ago, so a gap between the stock and a line is the out- or under-performance. Big-move days are the stock\'s largest days for its own volatility.',
        '<b>Size</b> in the days table is the day\'s move ÷ the stock\'s daily volatility; <b>Volume</b> is that day against the 50-day average.']),
    `<div class="mv-wbar"><span class="lab">Window</span>${mvWinChips(R, false)}</div>`,
    mvWaterfallHtml(R), mvChartCardHtml(R, D), mvPeersHtml(R),
    `<section class="cv-card mv-dayscard">${mvHead('Big-move days', 'the largest days of the last 3 months for this stock')}${mvDaysTable(R, D)}</section>`,
  ].join('');
}

/* ═══════════════════ 3 · The story — day by day ═══════════════════ */
function mvEventsHtml(D) {                          // numbered event cards matching the chart's pins: date, the day's move, a short label; the full text on tap
  const tl = mvTl(D);
  if (!tl.length) return '';
  return `<section class="cv-card mv-evs">${mvHead('What happened', 'each number matches its pin on the chart — tap one to read it')}
    <div class="mv-evg">${tl.map(t => { const k = MV_KIND[t.kind] || [t.kind || '', 'own'];
      return `<div class="mv-tap mv-ev ${k[1]}">${mvTapBtn(`<span class="mv-pin ${k[1]}">${t.n}</span><span class="d">${mvDate(t.d, true)}</span><b class="rx ${mvUpDn(t.rx)}">${mvFin(t.rx) ? mvPct(t.rx) : '—'}</b><span class="t">${mvX(mvLabel(t.event))}</span>`, ` data-mv-evd="${mvX(t.d)}"`)}${mvXp(`<p>${mvX(t.event || '')}${mvSrc(D, t.src)}</p><p class="muted">${mvX(k[0])} · ${mvDate(t.d)}</p>`)}</div>`; }).join('')}</div>
    <div class="mv-legend">${[['own', 'company'], ['ind', 'peer'], ['sec', 'sector'], ['mkt', 'macro'], ['anl', 'analyst'], ['flw', 'flows']].map(([c, l]) => `<span><span class="mv-pin sm ${c}"></span>${l}</span>`).join('')}</div></section>`;
}
const MV_ACTP = { upgrade: 'upgrades', downgrade: 'downgrades', init: 'initiations', reiterate: 'reiterated', pt_cut: 'target cuts', pt_raise: 'targets raised' };
function mvStreetHtml(D) {                         // the analyst actions: positive / neutral / negative as one bar, then each action
  const aa = mvArr(mvObj(D.flows).analyst_actions).slice().sort((a, b) => String(a.d || '').localeCompare(String(b.d || '')));
  if (!aa.length) return '';
  const up = aa.filter(x => x.action === 'upgrade' || x.action === 'pt_raise').length, dn = aa.filter(x => x.action === 'downgrade' || x.action === 'pt_cut').length, nu = aa.length - up - dn, cnt = {};
  aa.forEach(x => { cnt[x.action] = (cnt[x.action] || 0) + 1; });
  return `<section class="cv-card mv-st">${mvHead('The Street', 'analyst actions in the window — tap one for the note')}
    <div class="mv-bal" role="img" aria-label="${up} positive, ${nu} neutral, ${dn} negative analyst actions">${up ? `<span class="b" style="flex:${up}">${up} positive</span>` : ''}${nu ? `<span class="o" style="flex:${nu}">${nu} neutral</span>` : ''}${dn ? `<span class="r" style="flex:${dn}">${dn} negative</span>` : ''}</div>
    <div class="mv-aat">${Object.keys(MV_ACT).filter(k => cnt[k]).map(k => mvChip(`${cnt[k]} ${cnt[k] === 1 ? MV_ACT[k][0] : MV_ACTP[k]}`, MV_ACT[k][1])).join('')}</div>
    ${aa.map(x => { const c = MV_ACT[x.action] || [x.action || '—', 'chip-grey']; return `<div class="mv-tap mv-aai">${mvTapBtn(`<span class="d">${mvDate(x.d, true)}</span><span class="t">${mvX(x.firm || '')}</span>${mvChip(mvX(c[0]), c[1])}`)}${mvXp(x.note ? `<p>${mvX(x.note)}${mvSrc(D, x.src)}</p>` : mvSrc(D, x.src))}</div>`; }).join('')}</section>`;
}
function mvFlowsHtml(D) {                           // flows and positioning, one line per fact until tapped
  const f = mvObj(D.flows), ss = mvSentences(f.text);
  if (!ss.length && !f.insider) return '';
  return `<section class="cv-card mv-flows">${mvHead('Flows and positioning', 'who was selling or buying — tap a line to read it whole')}
    ${ss.map(x => `<div class="mv-tap mv-fli">${mvTapBtn(`<span class="mv-cl" style="--cl:1">${mvRich(x)}</span>`)}</div>`).join('')}
    ${f.insider ? `<div class="mv-tap mv-fli ins">${mvTapBtn(`<span class="lab">Insiders</span><span class="mv-cl" style="--cl:1">${mvRich(f.insider)}</span>`)}</div>` : ''}</section>`;
}
function mvReadAcrossHtml(D) {
  const ra = mvArr(D.readacross);
  if (!ra.length) return '';
  return `<section class="cv-card mv-ra">${mvHead('Read-across', 'who else it touches')}<div class="mv-rag">${ra.map(r => `<div class="mv-rai">${mvCo(r.sym, r.name)}<span class="mv-tag">${mvX(r.link || '')}</span><span class="muted">${mvX(r.effect || '')}</span></div>`).join('')}</div></section>`;
}
function mvSourcesHtml(D) {
  const ss = mvArr(D.sources);
  if (!ss.length) return '';
  return `<section class="cv-card mv-sources"><details><summary>+ Sources (${ss.length})</summary><ol>${ss.map(s => { const u = mvSafeUrl(s.url); return `<li value="${mvX(String(s.id || '').replace(/^s/, ''))}">${u ? `<a href="${mvX(u)}" target="_blank" rel="noopener">${mvX(s.title || u)}</a>` : mvX(s.title || '')}<span class="muted"> · ${mvX(s.pub || '')}${s.date ? ' · ' + mvDate(s.date) : ''}${s.tier ? ' · ' + mvX(s.tier) : ''}</span></li>`; }).join('')}</ol>
    <p class="cv-note">Written by the Cockpit's research lanes from filings, company releases and tier-1 press; social media is never cited as fact. A research view, not personal advice — no price targets or fair values.</p></details></section>`;
}
function mvStoryHtml(S, D, R) {
  if (!D) {
    const st = mvStatus(S);
    return [mvIntro('The story behind the move — drivers, timeline, concerns, bull vs bear — comes from a researched read. This company does not have one yet.'),
      `<section class="cv-card mv-nores"><div class="blg-pills mv-pills">${mvChip('Not researched yet', 'chip-grey mv-muted')}<span class="lab">Research</span>${mvChip(st.k, st.cls)}</div>
        <p>${mvX(st.line)}</p><p class="muted">A researched read adds: the drivers ranked by how much of the move each explains (new information or narrative, one-off or structural), a dated timeline, the investor concerns judged for validity and how much is priced in, bull vs bear, how estimates moved against the price, flows and analyst actions, read-across, and a verdict with a trigger and a kill line.</p></section>`,
      `<section class="cv-card mv-dayscard">${mvHead('Big-move days', 'from the price history')}${mvDaysTable(R, null)}</section>`].join('');
  }
  return [mvIntro('The move day by day: the price against its market with each researched event marked, what happened on each date with the stock\'s move that day, what the analysts did, and the flows.',
    ['<b>Tap</b> an event to read it whole and light its ◆ marker on the chart; tap a marker for that day\'s numbers.',
      'Superscript numbers are sources; they open the source. Tier-2 sources are marked in their tooltip.']),
  mvChartCardHtml(R, D), mvEventsHtml(D), `<div class="mv-2col">${mvStreetHtml(D)}${mvFlowsHtml(D)}</div>`, mvReadAcrossHtml(D), mvSourcesHtml(D)].join('');
}

/* ═══════════════════ 4 · Valuation ═══════════════════ */
const MV_VROWS = [['mc', 'Market cap', 'Share price at that date × today\'s share count, in US dollars (non-US lines at today\'s FX rate)'],
  ['pe', 'P/E', 'Price ÷ trailing 12-month EPS at that date (point in time); blank when EPS ≤ 0'],
  ['fpe', 'Fwd P/E', 'Price ÷ forward EPS'], ['ps', 'P/S', 'Market value ÷ trailing 12-month revenue'], ['ev_s', 'EV/S', 'Enterprise value ÷ trailing 12-month revenue'],
  ['ev_ebitda', 'EV/EBITDA', 'Enterprise value ÷ trailing 12-month EBITDA'], ['fcf_y', 'FCF yield', 'Trailing free cash flow ÷ market value'],
  ['req_g', 'Implied growth', 'The yearly growth the share price implies (reverse DCF)']];
const mvIsPct = k => k === 'fcf_y' || k === 'req_g';
function mvCapF(v) { const a = Math.abs(v); return a >= 1e12 ? '$' + (a / 1e12).toFixed(2) + 'T' : a >= 1e9 ? '$' + (a / 1e9).toFixed(1) + 'B' : '$' + (a / 1e6).toFixed(0) + 'M'; }
function mvCapD(v) { return mvFin(v) ? (v < 0 ? '−' : '+') + mvCapF(v) : ''; }
function mvVf(k, v) { if (!mvFin(v)) return '—'; if (k === 'mc') return v > 0 ? mvCapF(v) : '—'; if (mvIsPct(k)) return mvNum(v, 1, '%'); if (v <= 0) return 'n/m'; return (v >= 100 ? v.toFixed(0) : v.toFixed(1)) + '×'; }
function mvVchg(k, now, m1, chg) {                  // multiples: % change; yields and growth: points
  if (mvIsPct(k)) return mvFin(now) && mvFin(m1) ? now - m1 : null;
  if (mvFin(now) && mvFin(m1) && now > 0 && m1 > 0) return (now / m1 - 1) * 100;
  return mvFin(chg) ? chg : null;
}
function mvHistPos(now, h, short) {                // where today sits in its 3-year range of month-end values
  h = mvObj(h);
  if (mvFin(now) && mvFin(h.lo) && now < h.lo) return short ? 'below range' : 'below its 3-year range';
  if (mvFin(now) && mvFin(h.hi) && now > h.hi) return short ? 'above range' : 'above its 3-year range';
  return mvFin(h.p) ? `${mvOrd(Math.max(1, Math.round(h.p)))}${short ? '' : ' percentile'}` : '';
}
function mvValTilesHtml(R) {                        // the reset in four numbers: multiples over the month, vs peers, vs its own 3 years, the growth the price implies
  const V = mvObj(R.val), now = mvObj(V.now), m1 = mvObj(V.m1), peer = mvObj(V.peer), H = mvObj(V.hist), t = [];
  const mult = ['pe', 'fpe', 'ps', 'ev_s', 'ev_ebitda'].filter(k => mvFin(now[k]) && mvFin(m1[k]) && now[k] > 0 && m1[k] > 0).map(k => (now[k] / m1[k] - 1) * 100);
  if (mult.length) { const a = Math.min(...mult), b = Math.max(...mult); t.push(['Multiples, last month', mult.length === 1 || Math.round(a) === Math.round(b) ? mvPct(a, 0) : `${mvPct(a, 0)} … ${mvPct(b, 0)}`, `${mult.length} measures · ${b < 0 ? 'all cheaper' : a > 0 ? 'all dearer' : 'mixed'}`, b < 0 ? 'dn' : a > 0 ? 'up' : '']); }
  const pk = [['pe', 'P/E'], ['fpe', 'fwd P/E'], ['ev_s', 'EV/S']].filter(([k]) => mvFin(now[k]) && mvFin(peer[k]) && now[k] > 0 && peer[k] > 0).map(([k, l]) => [l, (now[k] / peer[k] - 1) * 100]);
  if (pk.length) t.push(['Against its peers', `${pk.filter(x => x[1] < 0).length} of ${pk.length} cheaper`, pk.map(([l, v]) => `${l} ${Math.abs(Math.round(v))}% ${v < 0 ? 'below' : 'above'}`).join(' · '), '']);
  const hk = [['pe', 'P/E'], ['ev_s', 'EV/S']].filter(([k]) => mvHistPos(now[k], H[k], true));
  if (hk.length) t.push(['Against its own 3 years', hk.map(([k, l]) => `${l} ${mvHistPos(now[k], H[k], true)}`).join(' · '), 'month-end values · 1st percentile = the cheapest', '']);
  if (mvFin(now.req_g)) t.push(['Growth the price implies', mvNum(now.req_g, 1, '%'), mvFin(m1.req_g) ? `${mvPts(now.req_g - m1.req_g)} in a month · lower = the market expects less` : 'from the reverse DCF', '']);
  return t.length ? `<div class="cv-tiles mv-vtl">${t.map(([k, v, sub, c]) => `<div class="cv-tile mv-tile"><div class="k">${k}</div><div class="v${c ? ' ' + c : ''}">${v}</div><div class="s">${sub}</div></div>`).join('')}</div>` : '';
}
function mvValCardsHtml(R) {
  const V = mvObj(R.val), now = mvObj(V.now), m1 = mvObj(V.m1), m3 = mvObj(V.m3), chg = mvObj(V.chg), peer = mvObj(V.peer), H = mvObj(V.hist), pit = mvObj(V.basis).fpe === 'point-in-time';
  const cards = MV_VROWS.map(([k, lab, def]) => {
    const ok = v => mvFin(v) && (mvIsPct(k) || v > 0), h = mvObj(H[k]), pr = peer[k];
    if (![now[k], m1[k], m3[k]].some(ok)) return '';
    const vs = [now[k], m1[k], m3[k], pr, h.lo, h.hi].filter(ok), lo = Math.min(...vs), hi = Math.max(...vs), pad = (hi - lo || Math.abs(hi) || 1) * 0.12, c = mvVchg(k, now[k], m1[k], chg[k]);
    const sub = [`3M ${mvVf(k, m3[k])} · 1M ${mvVf(k, m1[k])}${k === 'mc' && mvFin(now.mc) && mvFin(m1.mc) ? ` · <span class="${mvUpDn(now.mc - m1.mc)}">${mvCapD(now.mc - m1.mc)}</span>` : ''}`];
    if (ok(pr) && ok(now[k])) sub.push(`peers ${mvVf(k, pr)} · ${Math.abs(Math.round((now[k] / pr - 1) * 100))}% ${now[k] < pr ? 'below' : 'above'}`);
    if (mvFin(h.lo) && mvFin(h.hi)) sub.push(`3 years ${mvVf(k, h.lo)} – ${mvVf(k, h.hi)}${mvHistPos(now[k], h) ? ` · ${mvHistPos(now[k], h)}` : ''}`);
    return `<div class="mv-vc" data-tip="${mvX(def)}"><div class="h"><span class="k">${lab}${k === 'fpe' && !pit ? '<sup class="mv-fn">*</sup>' : ''}</span>${mvFin(c) ? `<span class="mv-vcc">${mvIsPct(k) ? mvPts(c) : mvPct(c, 0)}</span>` : ''}</div>
      <b class="mv-vcv">${mvVf(k, now[k])}</b>${mvStrip({ lo: lo - pad, hi: hi + pad, bands: mvFin(h.lo) && mvFin(h.hi) ? [[h.lo, h.hi, 'rg']] : [], ticks: mvFin(h.med) ? [h.med] : [], med: ok(pr) ? pr : null, was2: ok(m3[k]) ? m3[k] : null, was: ok(m1[k]) ? m1[k] : null, v: ok(now[k]) ? now[k] : null, dcls: 'ac' })}
      <div class="s">${sub.join('<br>')}</div></div>`;
  }).join('');
  if (!cards) return `<section class="cv-card mv-vcs">${mvHead('Then vs now')}<p class="cv-note">No valuation on file for this listing.</p></section>`;
  return `<section class="cv-card mv-vcs">${mvHead('Then vs now', 'each measure: 3 months ago → a month ago → now, against its peers and its own 3 years')}<div class="mv-vcg">${cards}</div>
    <div class="mv-legend"><span><i class="mv-rk w3"></i>3 months ago</span><span><i class="mv-rk was"></i>a month ago</span><span><i class="mv-rk now"></i>now</span><span><i class="mv-rk med"></i>peer median</span><span><i class="mv-rk band"></i>3-year range · tick = its median</span>${pit ? '' : '<span class="muted">* fwd P/E at today\'s forward EPS until point-in-time estimates build up</span>'}</div></section>`;
}
function mvValHtml(S, D, R) {
  const pit = mvObj(mvObj(R.val).basis).fpe === 'point-in-time';
  return [mvIntro('What the market pays now against 3 months and a month ago, against its peers and its own three-year range — and the growth today\'s price implies.',
    [pit ? '<b>Fwd P/E</b> uses the forward EPS on file at each date (point in time).' : '<b>Fwd P/E</b>* is computed at <i>today\'s</i> forward EPS at every date until point-in-time estimate history builds up (it started 2026-11-19), so its change equals the price change.',
      '<b>Implied growth</b> is the yearly growth the share price implies in the Cockpit\'s reverse DCF; a drop means the market now asks for less. Changes are % for multiples and market cap, points for yields and growth; <b>market cap</b> holds today\'s share count.',
      'On each card the track runs from the lowest to the highest value shown: the shaded band is the 3-year range of month-end values (tick = its median), the orange bar the peer median.',
      'A falling multiple with steady estimates is sentiment; a falling multiple because estimates rose is the business catching up.']),
  mvValTilesHtml(R), mvValCardsHtml(R), D ? mvGapHtml(D) : ''].join('');
}

/* ═══════════════════ 5 · Odds & positioning ═══════════════════ */
function mvBaseHtml(R) {
  const B = mvObj(R.base), f1 = mvObj(B.f1m), f3 = mvObj(B.f3m);
  if (!mvFin(B.n) || B.n < 1 || (!mvFin(f1.med) && !mvFin(f3.med))) return `<section class="cv-card mv-base">${mvHead('After moves like this')}<p class="cv-note">Not enough history for a base rate for this stock's bucket.</p></section>`;
  const vals = [f1.p25, f1.p75, f3.p25, f3.p75, f1.med, f3.med].filter(mvFin), m = Math.max(5, ...vals.map(Math.abs)) * 1.08, X = v => ((v + m) / (2 * m) * 100).toFixed(1);
  const row = (lab, f) => (mvFin(f.med) ? `<div class="mv-br"><span class="k">${lab}</span><span class="t"><i class="z" style="left:50%"></i>${mvFin(f.p25) && mvFin(f.p75) ? `<i class="band" style="left:${X(f.p25)}%;width:${(X(f.p75) - X(f.p25)).toFixed(1)}%"></i>` : ''}<i class="med ${mvUpDn(f.med)}" style="left:${X(f.med)}%"></i></span>
    <span class="v"><b class="${mvUpDn(f.med)}">${mvPct(f.med)}</b><span class="muted">${mvFin(f.p25) ? ` ${mvPct(f.p25, 0)} … ${mvPct(f.p75, 0)}` : ''}${mvFin(f.hit) ? ` · up in ${Math.round(f.hit)}%` : ''}</span></span></div>` : '');
  return `<section class="cv-card mv-base">${mvHead('After moves like this', 'what happened next, from our own price history')}
    <p class="mv-one-l">After moves like this — <b>${mvX(B.label || '')}</b>, ${Number(B.n).toLocaleString('en-US')} cases in our price history:</p>
    <div class="cv-tiles mv-btiles">
      <div class="cv-tile mv-tile" data-tip="Median return over the next month, in excess of the stock's market"><div class="k">Next month · median vs market</div><div class="v ${mvUpDn(f1.med)}">${mvPct(f1.med)}</div><div class="s">${mvFin(f1.p25) ? `middle half ${mvPct(f1.p25, 0)} … ${mvPct(f1.p75, 0)}` : '&nbsp;'}</div></div>
      <div class="cv-tile mv-tile" data-tip="Median return over the next 3 months, in excess of the stock's market"><div class="k">Next 3 months · median vs market</div><div class="v ${mvUpDn(f3.med)}">${mvPct(f3.med)}</div><div class="s">${mvFin(f3.p25) ? `middle half ${mvPct(f3.p25, 0)} … ${mvPct(f3.p75, 0)}` : '&nbsp;'}</div></div>
      ${mvFin(f1.hit) ? `<div class="cv-tile mv-tile" data-tip="Share of cases that beat their market over the next month"><div class="k">Beat the market next month</div><div class="v">${Math.round(f1.hit)}%<span class="muted"> of cases</span></div><div class="s"><span class="mv-hit"><i style="width:${Math.max(0, Math.min(100, f1.hit)).toFixed(0)}%"></i></span></div></div>` : ''}
    </div>
    ${row('Next 1M', f1)}${row('Next 3M', f3)}<p class="cv-note">Bar: the middle half of outcomes (25th–75th percentile); tick: the median; returns are in excess of the stock's market. Base rates describe the past, not this stock's future.</p></section>`;
}
function mvPosTiles(R) {
  const p = mvObj(R.pos), t = [];
  const add = (k, v, sub, read, cls, tip) => t.push({ k, v, sub, read, cls, tip });
  const r = (v, cuts, words) => { for (let i = 0; i < cuts.length; i++) if (v < cuts[i]) return words[i]; return words[words.length - 1]; };
  if (mvFin(p.si) && p.si <= 100) add('Short interest', mvNum(p.si, 1, '%'), mvFin(p.si_chg) ? `${mvPct(p.si_chg, 0)} vs last report` : mvFin(p.si_prev) ? `was ${mvNum(p.si_prev, 1, '%')}` : '', mvFin(p.si_chg) && p.si_chg >= 20 ? 'shorts adding' : mvFin(p.si_chg) && p.si_chg <= -20 ? 'shorts covering' : r(p.si, [2, 5, 10], ['light', 'moderate', 'elevated', 'crowded short']), p.si >= 10 ? 'warn' : '', 'Shares sold short as % of shares, latest exchange report');
  if (mvFin(p.dtc)) add('Days to cover', mvNum(p.dtc, 1), 'short interest ÷ average daily volume', r(p.dtc, [2, 5], ['easy', 'moderate', 'hard to cover']), p.dtc >= 5 ? 'warn' : '', 'How many days of normal volume it would take shorts to buy back');
  if (mvFin(p.rsi14)) add('RSI 14', mvNum(p.rsi14, 0), '14-day momentum, 0–100', r(p.rsi14, [30, 45, 55, 70], ['washed out', 'weak', 'neutral', 'firm', 'stretched']), p.rsi14 < 30 || p.rsi14 > 70 ? 'warn' : '', 'Under 30 = heavily sold; over 70 = heavily bought');
  if (mvFin(p.vs50)) add('vs 50-day average', mvPct(p.vs50), '', r(p.vs50, [-15, -5, 5, 15], ['deeply below', 'below', 'near', 'above', 'extended']), Math.abs(p.vs50) >= 15 ? 'warn' : '', 'Price against its 50-day moving average');
  if (mvFin(p.vs200)) add('vs 200-day average', mvPct(p.vs200), '', r(p.vs200, [-25, -10, 10, 25], ['deeply below', 'below', 'near', 'above', 'extended']), Math.abs(p.vs200) >= 25 ? 'warn' : '', 'Price against its 200-day moving average — the long trend');
  if (mvFin(p.dd52)) add('From 52-week high', mvPct(p.dd52), mvFin(p.rng52) ? `${Math.round(p.rng52 * 100)}% of the way up its 52-week range` : '', r(p.dd52, [-35, -20, -5], ['deep drawdown', 'correction', 'pullback', 'near the high']), p.dd52 <= -35 ? 'warn' : '', 'Distance below the highest close of the last year');
  if (mvFin(p.iv)) { const d = mvFin(p.iv_1m) && p.iv_1m > 0 ? (p.iv / p.iv_1m - 1) * 100 : null; add('Implied vol (30d)', mvNum(p.iv, 0, '%'), mvFin(p.iv_1m) ? `was ${mvNum(p.iv_1m, 0, '%')} a month ago` : '', mvFin(d) ? (d >= 15 ? 'fear rising' : d <= -15 ? 'calming' : 'steady') : '', mvFin(d) && d >= 15 ? 'warn' : '', 'The options market\'s expected yearly move'); }
  if (mvFin(p.iv_rank)) add('IV rank', mvNum(p.iv_rank, 0), 'where IV sits in its 1-year range, 0–100', r(p.iv_rank, [20, 80], ['low', 'middle', 'high']), p.iv_rank >= 80 ? 'warn' : '', '0 = the lowest IV of the year, 100 = the highest');
  if (mvFin(p.skew)) add('Put skew (25Δ)', mvNum(p.skew, 1), 'put IV minus call IV, vol points', r(p.skew, [2, 8], ['calls bid', 'normal', 'puts bid']), p.skew >= 8 ? 'warn' : '', 'How much more traders pay for downside protection than for upside');
  if (mvFin(p.pc)) add('Put / call', mvNum(p.pc, 2), 'option volume or open interest', r(p.pc, [0.7, 1.2], ['call-heavy', 'balanced', 'hedged']), p.pc >= 1.2 ? 'warn' : '', 'Puts traded per call');
  if (mvFin(p.beta)) add('Beta', mvNum(p.beta, 2), 'to its market, prior year', r(p.beta, [0.8, 1.5], ['defensive', 'market-like', 'high beta']), '', 'How much it tends to move for each 1% the market moves');
  return t;
}
const MV_GAUGE = {                                  // tile → [pos field, lo, hi, cuts, zones]: the zones match the one-word reads
  'Short interest': ['si', 0, 20, [2, 5, 10], ['g0', 'g1', 'g2', 'g3']], 'Days to cover': ['dtc', 0, 10, [2, 5], ['g0', 'g1', 'g3']],
  'RSI 14': ['rsi14', 0, 100, [30, 45, 55, 70], ['g3', 'g1', 'g0', 'g1', 'g3']], 'vs 50-day average': ['vs50', -30, 30, [-15, -5, 5, 15], ['g3', 'g1', 'g0', 'g1', 'g3']],
  'vs 200-day average': ['vs200', -50, 50, [-25, -10, 10, 25], ['g3', 'g1', 'g0', 'g1', 'g3']], 'From 52-week high': ['dd52', -70, 0, [-35, -20, -5], ['g3', 'g2', 'g1', 'g0']],
  'IV rank': ['iv_rank', 0, 100, [20, 80], ['g0', 'g1', 'g2']], 'Put skew (25Δ)': ['skew', -5, 15, [2, 8], ['g1', 'g0', 'g2']],
  'Put / call': ['pc', 0, 2, [0.7, 1.2], ['g1', 'g0', 'g2']], 'Beta': ['beta', 0, 3, [0.8, 1.5], ['g0', 'g1', 'g2']],
};
function mvGauge(R, k) {
  const g = MV_GAUGE[k], v = g ? mvObj(R.pos)[g[0]] : null;
  if (!g || !mvFin(v)) return '';
  const lo = Math.min(g[1], v), hi = Math.max(g[2], v), e = [lo, ...g[3], hi];
  return mvStrip({ lo, hi, bands: g[4].map((c, i) => [e[i], e[i + 1], c]), v });
}
function mvPosHtml(R) {
  const t = mvPosTiles(R);
  if (!t.length) return `<section class="cv-card mv-pos">${mvHead('Positioning')}<p class="cv-note">No positioning data on file for this listing.</p></section>`;
  return `<section class="cv-card mv-pos">${mvHead('Positioning', 'who is crowded, who is washed out')}<div class="cv-tiles mv-ptiles">${t.map(x => `<div class="cv-tile mv-tile"${x.tip ? ` data-tip="${mvX(x.tip)}"` : ''}><div class="k">${x.k}</div><div class="v">${x.v}${x.read ? ` <span class="mv-read1 ${x.cls}">${mvX(x.read)}</span>` : ''}</div>${mvGauge(R, x.k)}<div class="s">${x.sub || '&nbsp;'}</div></div>`).join('')}</div></section>`;
}
function mvPmqHtml(D) {
  const qs = mvArr(D && D.pm_questions);
  if (qs.length) return `<section class="cv-card mv-pmq">${mvHead('The questions a PM asks', 'the short answer first — tap a question for the reasoning')}<div class="mv-qa">${qs.map((q, i) => {
    const [ld, rest] = mvGist(q.a);
    return `<div class="mv-tap mv-q">${mvTapBtn(`<span class="mv-qn">Q${i + 1}</span><span class="qq">${mvX(q.q || '')}</span>${ld ? `<span class="mv-ans">${mvRich(ld)}</span>` : ''}`)}${mvXp(`<p>${mvRich(ld ? rest : q.a || '')}${mvSrc(D, q.src)}</p>`)}</div>`;
  }).join('')}</div></section>`;
  return `<section class="cv-card mv-pmq off">${mvHead('The questions a PM asks', 'a researched read answers these')}<div class="mv-qa">${MV_PMQ.map((q, i) => `<div class="mv-q"><span class="mv-qn">Q${i + 1}</span><b class="qq">${mvX(q)}</b><p>Answered when the research lands.</p></div>`).join('')}</div></section>`;
}
function mvOddsHtml(S, D, R) {
  return [mvIntro('The odds after moves like this one, from our own history, then the positioning: how crowded the stock is, how stretched, and what options traders are paying for.',
    ['<b>Base rates</b>: every stock-month in our price history (non-overlapping 21-session steps) is bucketed by its trailing 1-month return in excess of its market, whether an earnings report fell in the window, and its region; the forward 1- and 3-month excess returns are then summarised. Delisted names are only partly in the history, so the rates lean optimistic (survivorship).',
      '<b>Reads</b> (washed out, crowded short, stretched …) are fixed thresholds, a quick label — not signals.']),
  mvBaseHtml(R), mvPosHtml(R), mvPmqHtml(D)].join('');
}

/* ═══════════════════ the Movers board (All companies tab — registered at the end of this file) ═══════════════════ */
const MV_MVB = [[-30, -20, -10, 0, 10, 20, 30], ['−30% or worse', '−30 to −20%', '−20 to −10%', '−10 to 0%', '0 to +10%', '+10 to +20%', '+20 to +30%', '+30% or more']];
const MV_ZB = [[-3, -2, -1, 1, 2, 3], ['−3σ or more', '−3 to −2σ', '−2 to −1σ', 'within ±1σ', '+1 to +2σ', '+2 to +3σ', '+3σ or more']];
const MV_FPB = [[-30, -15, -5, 5], ['−30% or more', '−30 to −15%', '−15 to −5%', 'within ±5%', '+5% or more']];
const MV_RGB = [[-10, -5, -2, 2], ['−10 pts or more', '−10 to −5 pts', '−5 to −2 pts', 'within ±2 pts', '+2 pts or more']];
const MV_DDB = [[-40, -25, -10], ['−40% or more', '−40 to −25%', '−25 to −10%', 'within 10%']];
/* 2026-11-28 "shorten them": three views on the board's own chip line, each under ~2 screens — Stocks (the ranked companies,
   MV_BN rows then "Show 100 · all (n)"), Industries (MV_GN, then 50 · all) and Market backdrop; default Stocks */
const MV_BSUBS = [['stocks', 'Stocks'], ['inds', 'Industries'], ['backdrop', 'Market backdrop']];
const MV_BN = 50, MV_GN = 25;
const MV_BSUB_TIP = { stocks: 'Every company ranked by its move: filters, sorting and a menu on every column', inds: 'Was it the whole group? Industry medians, with the best and worst name in each',
  backdrop: 'What moved the market as a whole: the regime, the themes, the timeline and the open debates' };
function mvBoardModel() {
  if (MV.bm && MV.bm.src === MV.idx) return MV.bm;
  const B = mvObj(MV.idx && MV.idx.board), cols = mvArr(B.cols), ix = {}, cov = mvObj(MV.idx && MV.idx.cov);
  cols.forEach((c, i) => { ix[c] = i; });
  const g = (r, c) => (ix[c] === undefined ? null : r[ix[c]]);
  const has = { '1m': true, '1w': ix.mkt1w !== undefined && ix.z1w !== undefined, '3m': ix.mkt3m !== undefined && ix.z3m !== undefined };
  const rows = mvArr(B.rows).filter(Array.isArray).map(r => {
    const s = String(g(r, 'sym') || ''), cv = cov[s], name = g(r, 'name') || s, aw = {}, zw = {}, lw = {};
    for (const w of ['1w', '1m', '3m']) {
      aw[w] = { mkt: g(r, 'mkt' + w), sec: g(r, 'sec' + w), ind: g(r, 'ind' + w), own: g(r, 'own' + w), tot: g(r, 'r' + w) };
      zw[w] = g(r, 'z' + w);
      lw[w] = mvLeadKey(g(r, 'lead' + w), aw[w]);
    }
    return { s, name, mkt: g(r, 'mkt') || '—', sec: g(r, 'sec') || '', ind: g(r, 'ind') || '—', mcap: g(r, 'mcap_usd'), r: { '1d': g(r, 'r1d'), '1w': g(r, 'r1w'), '1m': g(r, 'r1m'), '3m': g(r, 'r3m') },
      aw, zw, lw, own1w: g(r, 'own1w'), fpe: g(r, 'fpe_chg'), rg: g(r, 'req_g_chg'), dd: g(r, 'dd52'),
      res: !!g(r, 'res') || !!cv, st: g(r, 'stance') || (cv && cv.stance) || null, hay: (s + ' ' + name).toLowerCase() };
  }).filter(m => m.s);
  const mc = new Map(); rows.forEach(m => mc.set(m.mkt, (mc.get(m.mkt) || 0) + 1));
  MV.bm = { src: MV.idx, rows, has, by: new Map(rows.map(m => [m.s, m])), mkts: [...mc.entries()].sort((a, b) => b[1] - a[1]).map(x => x[0]) };
  return MV.bm;
}
const mvBW = C => (MV.bm && MV.bm.has[C.win] ? C.win : '1m');          // the window the Size / Split columns show
const mvBWL = C => (MV_WINS.find(w => w[0] === mvBW(C)) || ['', '1M'])[1];
const mvOwnW = (m, w) => (m.aw[w] && mvFin(m.aw[w].own) ? m.aw[w].own : w === '1w' && mvFin(m.own1w) ? m.own1w : null);
const mvAbsKey = (m, w) => { const o = mvOwnW(m, w), v = mvFin(o) ? o : m.r[w]; return mvFin(v) ? Math.abs(v) : -1; };
const MV_BCOLS = [
  { k: 'co', lab: 'Company', fx: ['q'], key: m => m.s, tip: 'Find a company; click one to open it on Moves' },
  { k: 'mkt', lab: 'Market', fx: ['mkt'], key: m => m.mkt, tip: 'Listing market' },
  { k: 'ind', lab: 'Industry', fx: ['ind'], key: m => m.ind, tip: 'Industry (TradingView classification)' },
  { k: 'mv', lab: 'Move', fx: ['mv'], key: (m, C) => (mvFin(m.r[C.win]) ? m.r[C.win] : null), tip: 'The move over the chosen window' },
  { k: 'z', lab: 'Size', fx: ['z'], key: (m, C) => (mvFin(m.zw[mvBW(C)]) ? m.zw[mvBW(C)] : null), tip: 'The move in units of the stock\'s own volatility (σ)' },
  { k: 'split', lab: 'Split', fx: ['lead'], key: (m, C) => mvAbsKey(m, C.win), tip: 'Market · sector · sub-industry · own (numbers on the bar). Sorting ranks by the size of the OWN move for the window.' },
  { k: 'fpe', lab: 'Fwd P/E Δ', fx: ['fpe'], key: m => (mvFin(m.fpe) ? m.fpe : null), tip: 'Change in forward P/E over 1 month' },
  { k: 'rg', lab: 'Impl. growth Δ', fx: ['rg'], key: m => (mvFin(m.rg) ? m.rg : null), tip: 'Change in the growth the price implies over 1 month, in points' },
  { k: 'dd', lab: 'From 52w high', fx: ['dd'], key: m => (mvFin(m.dd) ? m.dd : null), tip: 'Distance below the 52-week high' },
  { k: 'st', lab: 'Stance', fx: ['st'], key: m => ({ attractive: 4, wait: 3, stretched: 2, avoid: 1 })[m.st] || 0, tip: 'The research stance, where researched' },
];
function mvBrd() {
  if (MV.brd) return MV.brd;
  let s = null;
  try { s = JSON.parse(mvLsGet(MV_BRD_LS) || 'null'); } catch (e) { s = null; }
  s = mvObj(s);
  const f = {};
  Object.entries(mvObj(s.f)).forEach(([k, v]) => { const a = mvArr(v).filter(x => typeof x === 'string'); if (a.length) f[k] = a; });
  MV.brd = { mkt: typeof s.mkt === 'string' ? s.mkt : 'US', win: ['1w', '1m', '3m'].includes(s.win) ? s.win : '1m', dir: ['dn', 'up', 'both'].includes(s.dir) ? s.dir : 'both', res: !!s.res, f, q: '',
    sort: MV_BCOLS.some(c => c.k === s.sort) ? s.sort : 'split', sd: s.sd === 1 ? 1 : -1, n: MV_BN, gn: MV_GN, menu: null };
  return MV.brd;
}
function mvBrdSave() { const C = MV.brd; if (C) mvLsSet(MV_BRD_LS, JSON.stringify({ mkt: C.mkt, win: C.win, dir: C.dir, res: C.res, f: C.f, sort: C.sort, sd: C.sd })); }
function mvBrdFacets(C) {
  const wl = (MV_WINS.find(w => w[0] === C.win) || ['', '1M'])[1];
  return {
    mkt: { lab: 'Market', v: m => m.mkt },
    ind: { lab: 'Industry', v: m => m.ind, find: true },
    mv: { lab: `Move (${wl})`, v: m => mvBin(m.r[C.win], ...MV_MVB), ord: MV_MVB[1].concat('—') },
    z: { lab: `Size (σ, ${mvBWL(C)})`, v: m => mvBin(m.zw[mvBW(C)], ...MV_ZB), ord: MV_ZB[1].concat('—') },
    lead: { lab: `Lead driver (${mvBWL(C)})`, v: m => m.lw[mvBW(C)] || '—', ord: ['mkt', 'sec', 'ind', 'own', 'mixed', '—'], name: k => (k === '—' ? 'not available' : mvCompName(k)) },
    fpe: { lab: 'Fwd P/E change (1M)', v: m => mvBin(m.fpe, ...MV_FPB), ord: MV_FPB[1].concat('—') },
    rg: { lab: 'Implied growth change (1M)', v: m => mvBin(m.rg, ...MV_RGB), ord: MV_RGB[1].concat('—') },
    dd: { lab: 'From 52-week high', v: m => mvBin(m.dd, ...MV_DDB), ord: MV_DDB[1].concat('—') },
    st: { lab: 'Stance', v: m => m.st || 'none', ord: ['attractive', 'wait', 'avoid', 'stretched', 'none'], name: k => (MV_STANCE[k] || ['not researched'])[0] },
  };
}
function mvBrdPass(m, C, FX, skip) {
  if (C.mkt !== '*' && m.mkt !== C.mkt) return false;
  if (C.res && !m.res) return false;
  const r = m.r[C.win];
  if (C.dir === 'dn' && !(mvFin(r) && r < 0)) return false;
  if (C.dir === 'up' && !(mvFin(r) && r > 0)) return false;
  if (C.q && skip !== 'q' && !m.hay.includes(C.q)) return false;
  for (const id in C.f) {
    if (id === skip || !FX[id]) continue;
    const sel = C.f[id]; if (sel.length && !sel.includes(FX[id].v(m))) return false;
  }
  return true;
}
/* the board's own small chip line (company.js draws the board chips above it): the views this build can fill */
function mvBsubs() {
  const ix = MV.idx || {};
  return MV_BSUBS.filter(([id]) => id === 'stocks' || (id === 'inds' ? mvArr(ix.groups).some(g => g && typeof g === 'object') : !!(ix.backdrop && typeof ix.backdrop === 'object')));
}
function mvBsub() {                                  // the open view: this visit's, else this browser's, else Stocks; one this build cannot fill → Stocks
  if (MV.bsub == null) MV.bsub = mvLsGet(MV_BSUB_LS) || 'stocks';
  return mvBsubs().some(s => s[0] === MV.bsub) ? MV.bsub : 'stocks';
}
function mvBrdGroups(C) {                            // the industries in the chosen market, ordered by the direction over the window
  const k = 'med' + C.win;
  return mvArr(MV.idx && MV.idx.groups).filter(g => g && typeof g === 'object' && (C.mkt === '*' || g.mkt === C.mkt) && mvFin(g[k]))
    .sort((a, b) => (C.dir === 'up' ? b[k] - a[k] : C.dir === 'dn' ? a[k] - b[k] : Math.abs(b[k]) - Math.abs(a[k])));
}
function mvBsubCounts(C) {                           // the counts on the chips follow the filters
  const bm = mvBoardModel(), FX = mvBrdFacets(C);
  let n = 0;
  for (const m of bm.rows) if (mvBrdPass(m, C, FX, null)) n++;
  return { stocks: n.toLocaleString('en-US'), inds: mvBrdGroups(C).length.toLocaleString('en-US'), backdrop: '' };
}
function mvBsubNavHtml(C, v) {
  const subs = mvBsubs();
  if (subs.length < 2) return '';
  const n = mvBsubCounts(C);
  return `<div class="mv-bsub" role="tablist" aria-label="Movers views">${subs.map(([id, lab]) => `<button type="button" role="tab" class="cv-chip cv-chip-sm${id === v ? ' on' : ''}" aria-selected="${id === v}" data-mv-bsub="${id}" data-tip="${mvX(MV_BSUB_TIP[id])}">${lab}<span class="n">${n[id] || ''}</span></button>`).join('')}</div>`;
}
function mvBrdChrome(C, bm, v, extra) {              // the filter line: market, window and direction serve both lists; lead and researched only Stocks
  const lead = (C.f.lead && C.f.lead.length === 1) ? C.f.lead[0] : (C.f.lead && C.f.lead.length ? 'multi' : '*');
  const seg = (attr, opts) => opts.map(([x, lab]) => `<button type="button" data-mv-b="${attr}" data-v="${x}" class="${C[attr] === x ? 'on' : ''}">${lab}</button>`).join('');
  const st = v !== 'inds';
  return `<div class="mv-bc"><select data-mv-b="mkt" aria-label="Market"><option value="*"${C.mkt === '*' ? ' selected' : ''}>All markets</option>${bm.mkts.map(m => `<option value="${mvX(m)}"${C.mkt === m ? ' selected' : ''}>${mvX(m)}</option>`).join('')}</select>
    <span class="mv-seg" role="group" aria-label="Window">${seg('win', [['1w', '1W'], ['1m', '1M'], ['3m', '3M']])}</span>
    <span class="mv-seg" role="group" aria-label="${st ? 'Direction' : 'Order'}"${st ? '' : ' data-tip="Falls: the biggest falls first · Rises: the biggest rises first · Both: the biggest either way"'}>${seg('dir', [['dn', 'Falls'], ['up', 'Rises'], ['both', 'Both']])}</span>${st ? `
    <span class="mv-seg" role="group" aria-label="Lead driver"><span class="lab" data-tip="${mvX(`what led the ${mvBWL(C)} move`)}">Lead</span>${[['*', 'All'], ['mkt', 'Market'], ['sec', 'Sector'], ['ind', 'Sub-ind.'], ['own', 'Own']].map(([x, lab]) => `<button type="button" data-mv-b="lead" data-v="${x}" class="${lead === x ? 'on' : ''}">${lab}</button>`).join('')}</span>
    <label class="mv-tg"><input type="checkbox" data-mv-b="res"${C.res ? ' checked' : ''}> Researched only</label>` : ''}${extra || ''}</div>`;
}
function mvShowBar(kind, n, total, base) {           // under a list cut at `base`: "Show 100 · all (1,492)" (each step doubles), "top 50" once longer
  const f = x => x.toLocaleString('en-US'), nx = Math.max(base, n) * 2, b = [];
  if (n < total) {
    if (nx < total) b.push(`<button type="button" class="mv-morebtn" data-mv-more="${kind}" data-n="${nx}">Show ${f(nx)}</button>`);
    b.push(`<button type="button" class="mv-morebtn" data-mv-more="${kind}" data-n="all">${nx < total ? 'all' : 'Show all'} (${f(total)})</button>`);
  }
  if (n > base) b.push(`<button type="button" class="mv-morebtn x" data-mv-more="${kind}" data-n="${base}">${b.length ? 'top' : 'Show the top'} ${base}</button>`);
  return b.length ? `<div class="mv-showbar">${b.join('<span class="sep" aria-hidden="true">·</span>')}</div>` : '';
}
function mvBoardHtml(S) {
  const ix = MV.idx;
  if (!ix || !ix.board) return '<section class="cv-card"><p class="cv-note">The movers board has not been built yet.</p></section>';
  const bm = mvBoardModel(), C = mvBrd(), v = mvBsub(), nav = mvBsubNavHtml(C, v);
  if (v === 'backdrop') return nav + mvBackdropHtml(ix.backdrop);
  if (v === 'inds') {
    return nav + mvIntro('Whether whole industries moved together: each industry\'s median move, with its best and worst name.',
      ['Each row is one industry in one market with at least 5 names trading over $2M a day: the median move of those names over 1W, 1M and 3M, and the best and worst of them over 1M.',
        'A stock that moved with its industry\'s median moved with its group; one far from it has its own story. The open company\'s industry is highlighted.',
        'Falls puts the biggest falls first, Rises the biggest rises, Both the biggest either way. The market and window are shared with Stocks and stay in this browser.']) + mvGroupsHtml(S);
  }
  return nav + mvIntro('Every company\'s move on one board, the biggest company-specific moves first.',
    ['Each row splits the move into market, sector, sub-industry and own (numbers on the bar) for the chosen window. The default order is the size of the <b>own</b> move — the stock-specific stories. Click a company to open it on Moves.',
      'Every column name opens a menu: sort, and tick boxes to filter (numbers in ranges). Ticks inside one menu are OR, across menus AND. The board and its filters stay in this browser.',
      `Names pass the platform's liquidity gate. ${bm.rows.length.toLocaleString('en-US')} companies to ${mvDate(ix.as_of)}. The list opens on the top ${MV_BN}; “Show 100” and “all” under it list more.`]) + mvBoardCardHtml(S);
}
function mvBoardCardHtml(S) {
  const C = mvBrd(), bm = mvBoardModel(), FX = mvBrdFacets(C), all = bm.rows;
  const col = MV_BCOLS.find(c => c.k === C.sort) || MV_BCOLS[5];
  const shown = all.filter(m => mvBrdPass(m, C, FX, null));
  const kv = m => { const v = col.key(m, C); return v === null || v === undefined ? null : v; };
  shown.sort((a, b) => { const x = kv(a), y = kv(b); if (x === null && y === null) return a.s.localeCompare(b.s); if (x === null) return 1; if (y === null) return -1; return (x > y ? 1 : x < y ? -1 : 0) * C.sd || a.s.localeCompare(b.s); });
  const page = shown.slice(0, C.n), me = S && S.symbol, mi = me ? shown.findIndex(m => m.s === me) : -1;
  const meTag = mi >= page.length ? `<button type="button" class="mv-pill x" data-mv-me="${mi + 1}" data-tip="${mvX(`${mvSym(me)} is ${mvOrd(mi + 1)} in this order — show the board down to it`)}">${mvX(mvSym(me))} · ${mvOrd(mi + 1)} ↓</button>` : '';
  const chrome = mvBrdChrome(C, bm, 'stocks');
  const act = Object.entries(C.f).filter(([id, v]) => FX[id] && v.length && id !== 'lead');
  if (C.q) act.unshift(['q', [C.q]]);
  const nm = (id, k) => (id === 'q' ? `"${k}"` : String(FX[id].name ? FX[id].name(k) : k));
  const pills = act.map(([id, v]) => { const ns = v.map(k => nm(id, k)); return `<button type="button" class="mv-pill" data-mv-unf="${id}" data-tip="click to remove this filter">${mvX(id === 'q' ? 'Company' : FX[id].lab)}: ${mvX(ns.slice(0, 3).join(', ') + (ns.length > 3 ? ` +${ns.length - 3}` : ''))} <i>✕</i></button>`; }).join('');
  const bar = `<div class="mv-cbar"><span class="mv-cn"><b>${shown.length.toLocaleString('en-US')}</b>${shown.length < all.length ? ` of ${all.length.toLocaleString('en-US')}` : ''} companies</span>${meTag}${pills}${act.length > 1 ? '<button type="button" class="mv-pill x" data-mv-unf="*">✕ Clear all</button>' : ''}${act.length ? '' : '<span class="mv-hint">▾ any column name sorts or filters</span>'}</div>`;
  const th = MV_BCOLS.map(c => { const on = c.fx.some(id => (id === 'q' ? !!C.q : (C.f[id] || []).length)), so = C.sort === c.k, open = C.menu === c.k; return `<th data-col="${c.k}" class="${so ? 'on' : ''}"><span class="mv-thw"><button type="button" class="mv-thb" data-mv-cmenu="${c.k}" aria-haspopup="dialog" aria-expanded="${open}" data-tip="${mvX(c.tip)}">${c.k === 'mv' ? `Move ${(MV_WINS.find(w => w[0] === C.win) || ['', ''])[1]}` : c.k === 'z' || c.k === 'split' ? `${c.lab} ${mvBWL(C)}` : c.lab}${so ? `<i aria-hidden="true">${C.sd < 0 ? '▼' : '▲'}</i>` : ''}</button><button type="button" class="mv-thm${on ? ' on' : ''}${open ? ' open' : ''}" data-mv-cmenu="${c.k}" aria-label="Sort and filter: ${c.lab}">▾</button></span></th>`; }).join('');
  const mx = Math.max(5, ...page.map(m => (mvFin(m.r[C.win]) ? Math.abs(m.r[C.win]) : 0))), bw = mvBW(C);
  const tr = m => {
    const r = m.r[C.win], st = MV_STANCE[m.st];
    return `<tr data-mv-row="${mvX(m.s)}" class="${m.s === me ? 'me' : ''}"><td class="n">${mvCo(m.s, null)}${m.res ? '<i class="mv-resdot" data-tip="researched"></i>' : ''}<div class="muted sm" data-tip="${mvX(m.name)}">${mvX(mvShort(m.name))}</div></td>
      <td class="sm">${mvX(m.mkt)}</td><td class="sm ind">${mvX(m.ind)}</td><td class="b"><span class="mv-num ${mvUpDn(r)}">${mvPct(r)}</span>${mvDv(r, mx)}</td><td class="num">${mvSig(m.zw[bw])}</td>
      <td class="sp">${mvSplitBar(m.aw[bw], { mini: true })}</td><td class="num">${mvPct(m.fpe, 0)}</td><td class="num">${mvPts(m.rg)}</td><td class="num">${mvPct(m.dd, 0)}</td><td>${st ? mvChip(st[0], st[1]) : '<span class="muted">—</span>'}</td></tr>`;
  };
  const mcol = C.menu && MV_BCOLS.find(c => c.k === C.menu);
  return `<section class="cv-card mv-brd">${mvHead('Movers', `every company, biggest own-moves first${MV.idx && MV.idx.as_of ? ' · to ' + mvDate(MV.idx.as_of) : ''}`)}${chrome}${bar}
    <div class="blg-scroll"><table class="mv-mx"><thead><tr>${th}</tr></thead><tbody>${page.length ? page.map(tr).join('') : `<tr><td colspan="${MV_BCOLS.length}" class="mv-none">No company passes these filters — remove a pill above.</td></tr>`}</tbody></table></div>
    ${mvShowBar('rows', page.length, shown.length, MV_BN)}
    <div class="mv-legend"><span><i class="sw mkt"></i>market</span><span><i class="sw sec"></i>sector</span><span><i class="sw ind"></i>sub-industry</span><span><i class="sw own"></i>own</span><span><i class="mv-resdot"></i>researched</span></div>
    ${mcol ? mvBrdMenuHtml(mcol, C, FX, all) : ''}</section>`;
}
function mvBrdMenuHtml(c, C, FX, all) {
  const secs = c.fx.map(id => {
    if (id === 'q') return `<div class="mv-cm-sec"><div class="lab">Find a company</div><input type="search" class="mv-cm-find" data-mv-q value="${mvX(C.q)}" placeholder="symbol or name" aria-label="Find a company" autocomplete="off" spellcheck="false"></div>`;
    const fx = FX[id], sel = C.f[id] || [], pool = all.filter(m => mvBrdPass(m, C, FX, id)), cnt = new Map(), keys = new Set(sel);
    for (const m of pool) { const v = fx.v(m); cnt.set(v, (cnt.get(v) || 0) + 1); }
    for (const m of all) keys.add(fx.v(m));
    const ks = [...keys], nm = k => String(fx.name ? fx.name(k) : k);
    if (fx.ord) { const oi = k => { const i = fx.ord.indexOf(k); return i < 0 ? 999 : i; }; ks.sort((a, b) => oi(a) - oi(b) || a.localeCompare(b)); }
    else ks.sort((a, b) => (cnt.get(b) || 0) - (cnt.get(a) || 0) || a.localeCompare(b));
    const opts = ks.map(k => { const n = cnt.get(k) || 0; return `<label class="mv-cm-o${n ? '' : ' zero'}" data-find="${mvX(nm(k).toLowerCase())}"><input type="checkbox" data-mv-tick="${id}" value="${mvX(k)}"${sel.includes(k) ? ' checked' : ''}><span>${mvX(nm(k))}</span><i>${n}</i></label>`; }).join('');
    return `<div class="mv-cm-sec"><div class="lab">${mvX(fx.lab)}${sel.length ? ` <button type="button" class="mv-cm-clr" data-mv-unf="${id}">clear</button>` : ''}</div>${fx.find ? '<input type="search" class="mv-cm-find" data-mv-find placeholder="find" aria-label="Find" autocomplete="off" spellcheck="false">' : ''}<div class="mv-cm-opts${fx.find || ks.length > 12 ? ' long' : ''}">${opts}</div></div>`;
  }).join('');
  const so = C.sort === c.k;
  return `<div class="mv-cm" id="mv-cm" role="dialog" aria-label="Sort and filter: ${mvX(c.lab)}"><div class="mv-cm-h"><b>${mvX(c.lab)}</b><button type="button" class="mv-cm-x" data-mv-cm="close" aria-label="Close (Esc)">✕</button></div>
    ${c.tip ? `<div class="mv-cm-def">${mvX(c.tip)}</div>` : ''}<div class="mv-cm-row"><button type="button" class="mv-chipb${so && C.sd > 0 ? ' on' : ''}" data-mv-cm="asc">↑ low → high</button><button type="button" class="mv-chipb${so && C.sd < 0 ? ' on' : ''}" data-mv-cm="desc">↓ high → low</button></div>${secs}</div>`;
}
function mvGroupsHtml(S) {
  const C = mvBrd(), ix = MV.idx;
  if (!ix || !mvArr(ix.groups).length) return '';
  const w = C.win, wl = (MV_WINS.find(x => x[0] === w) || ['', ''])[1], G = mvBrdGroups(C), n = G.length, page = G.slice(0, C.gn);
  const bm = ix.board ? mvBoardModel() : null, mine = S && bm ? bm.by.get(S.symbol) || null : null;   // the open company's industry
  const isMe = g => !!(mine && g.ind === mine.ind && g.mkt === mine.mkt), gi = mine ? G.findIndex(isMe) : -1;
  const meTag = gi >= page.length ? `<button type="button" class="mv-pill x" data-mv-gme="${gi + 1}" data-tip="${mvX(`${mvSym(S.symbol)}'s industry is ${mvOrd(gi + 1)} of ${n} in this order — show the list down to it`)}">${mvX(mine.ind)} · ${mvOrd(gi + 1)} ↓</button>`
    : gi < 0 && mine && mine.ind && mine.ind !== '—' && (C.mkt === '*' || C.mkt === mine.mkt) && !mvArr(ix.groups).some(g => g && g.ind === mine.ind && g.mkt === mine.mkt)   // why the open company has no row here
      ? `<span class="mv-hint" data-tip="An industry gets a median once 5 of its names trade over $2M a day">${mvX(mvSym(S.symbol))}: ${mvX(mine.ind)} has under 5 liquid names, so no median</span>` : '';
  const mx = ['med1w', 'med1m', 'med3m'].map(c => Math.max(3, ...page.map(g => (mvFin(g[c]) ? Math.abs(g[c]) : 0))));
  const cell = (v, i) => `<td class="b"><span class="mv-num ${mvUpDn(v)}">${mvPct(v)}</span>${mvDv(v, mx[i])}</td>`;
  const nm = x => { const a = mvArr(x); return a[0] ? `${mvCo(a[0], null)} <span class="${mvUpDn(a[1])} mv-num">${mvPct(a[1], 0)}</span>` : '—'; };
  return `<section class="cv-card mv-grp">${mvHead('Was it the whole group?', `industry medians${ix.as_of ? ' to ' + mvDate(ix.as_of) : ''}, ${wl} order${C.mkt !== '*' ? ' · ' + mvX(C.mkt) : ''}`)}${bm ? mvBrdChrome(C, bm, 'inds', meTag) : ''}
    <div class="blg-scroll"><table class="mv-tbl mv-gt"><thead><tr><th>Industry</th><th class="num">Names</th><th>1W</th><th>1M</th><th>3M</th><th>Best 1M</th><th>Worst 1M</th></tr></thead><tbody>
    ${page.length ? page.map(g => `<tr class="${isMe(g) ? 'me' : ''}"><td class="n"><b>${mvX(g.ind || '')}</b><div class="muted sm" data-tip="${mvX([g.mkt, g.sec].filter(Boolean).join(' · '))}">${mvX(g.mkt || '')}${g.sec ? ' · ' + mvX(g.sec) : ''}</div></td><td class="num">${mvFin(g.n) ? g.n : '—'}</td>${['med1w', 'med1m', 'med3m'].map((c, i) => cell(g[c], i)).join('')}<td class="sm">${nm(g.best)}</td><td class="sm">${nm(g.worst)}</td></tr>`).join('')
      : `<tr><td colspan="7" class="mv-none">No industry medians for ${C.mkt === '*' ? 'any market' : mvX(C.mkt)} over ${wl} — pick another market or window.</td></tr>`}
    </tbody></table></div>${mvShowBar('groups', page.length, n, MV_GN)}</section>`;
}
function mvBackdropHtml(B) {
  const rg = { risk_off: ['risk-off', 'chip-red'], rotation: ['rotation', 'chip-amber'], risk_on: ['risk-on', 'chip-green'], mixed: ['mixed', 'chip-grey'] }[B.regime] || null;
  const th = mvArr(B.themes), tl = mvArr(B.timeline), ss = mvArr(B.sub_sectors), db = mvArr(B.debates);
  return `<section class="cv-card mv-bd">${mvHead('The market backdrop', B.window && B.window.from ? `${mvDate(B.window.from, true)} – ${mvDate(B.window.to)}` : '', rg ? mvChip(rg[0], rg[1], 'The market regime over the window') : '')}
    <p class="mv-one"><b>${mvX(B.headline || '')}</b></p>${mvArr(B.summary).length ? `<ul class="mv-why">${mvArr(B.summary).map(x => `<li>${mvX(x)}</li>`).join('')}</ul>` : ''}
    ${th.length ? `<div class="mv-bthg">${th.map(t => `<div class="mv-bth ${t.dir === 'pos' ? 'up' : 'dn'}"><b>${mvX(t.title || '')}</b>${mvSrc(B, t.src)}<p>${mvX(t.detail || '')}</p>${mvArr(t.affects).length ? `<div class="muted sm">${mvX(mvArr(t.affects).join(' · '))}</div>` : ''}</div>`).join('')}</div>` : ''}
    <details class="mv-how mv-bdmore"><summary>Timeline, hardest-hit groups and the open debates</summary>
    ${tl.length ? `<div class="blg-scroll"><table class="mv-tbl"><thead><tr><th>Date</th><th>Event</th><th>Kind</th><th class="num">S&amp;P 500</th></tr></thead><tbody>${tl.map(t => `<tr><td class="dt">${mvDate(t.d)}</td><td class="w">${mvX(t.event || '')}${mvSrc(B, t.src)}</td><td class="sm">${mvX(t.kind || '')}</td><td class="num">${mvFin(t.mkt_rx) ? `<span class="${mvUpDn(t.mkt_rx)}">${mvPct(t.mkt_rx)}</span>` : '—'}</td></tr>`).join('')}</tbody></table></div>` : ''}
    ${ss.length ? `<div class="blg-scroll"><table class="mv-tbl"><thead><tr><th>Group</th><th>Why</th><th>Names</th></tr></thead><tbody>${ss.map(s => `<tr><td class="n"><b class="${s.dir === 'pos' ? 'up' : 'dn'}">${mvX(s.name || '')}</b></td><td class="w">${mvX(s.why || '')}${mvSrc(B, s.src)}</td><td>${mvArr(s.names).map(x => mvCo(x, null)).join(' ')}</td></tr>`).join('')}</tbody></table></div>` : ''}
    ${db.length ? `<div class="blg-scroll"><table class="mv-tbl"><thead><tr><th>Open question</th><th>Bull</th><th>Bear</th><th>Watch</th></tr></thead><tbody>${db.map(d => `<tr><td class="w"><b>${mvX(d.q || '')}</b></td><td class="w">${mvX(d.bull || '')}</td><td class="w">${mvX(d.bear || '')}</td><td class="w sm">${mvX(d.watch || '')}</td></tr>`).join('')}</tbody></table></div>` : ''}
    ${mvArr(B.sources).length ? `<p class="cv-note">Sources: ${mvArr(B.sources).map(s => { const u = mvSafeUrl(s.url); return u ? `<a href="${mvX(u)}" target="_blank" rel="noopener">${mvX(s.pub || s.title || u)}</a>` : mvX(s.pub || s.title || ''); }).join(' · ')}</p>` : ''}</details></section>`;
}

/* ═══════════════════ paint · render · redraw · bind ═══════════════════ */
function mvVisible(box) {
  if (typeof CV === 'object' && CV && typeof CV.sec === 'string') return CV.sec === 'moves';
  return !!(box && box.offsetParent !== null);
}
function mvPaint() {
  const box = document.getElementById('cv-mv'), S = MV.S;
  if (!box || !S) return;
  const key = mvKeyFor(S), D = key ? MV.co[key] || null : null, R = mvRec(S.symbol) || (D && D.q && typeof D.q === 'object' ? D.q : null);
  MV.cur = { S, key, D, R };
  if (!MV.win) MV.win = mvWinOf(D);
  const pg = MV_PAGES.some(p => p[0] === MV.pg) ? MV.pg : 'sum';     // a page no longer listed (a saved 'board') → Summary
  MV.pg = pg;
  const nchip = document.getElementById('cv-n-moves');
  if (nchip) nchip.textContent = R && R.ret && mvFin(R.ret['1m']) ? mvPct(R.ret['1m'], 0) : '';
  box.innerHTML = mvHeadHtml(S, D ? key : null) + mvTry(() => mvPagesNav(S, pg, D, R), '');
  let html;
  if (!R) html = mvNoDataHtml(S);
  else {
    const page = { sum: mvSummaryHtml, what: mvWhatHtml, story: mvStoryHtml, val: mvValHtml, odds: mvOddsHtml }[pg] || mvSummaryHtml;
    html = mvTry(() => page(S, D, R), '<section class="cv-card"><p class="cv-note">This page could not be built.</p></section>');
  }
  let wrap = document.getElementById('cv-mv-more');
  if (!wrap) { wrap = document.createElement('div'); wrap.id = 'cv-mv-more'; box.after(wrap); }
  wrap.innerHTML = html;
  if (wrap.classList) wrap.classList.toggle('mv-all', mvTxt() === 'all');
  box.dataset.mvSym = S.symbol;
  mvBind(box); mvBind(wrap);
  if (document.getElementById('mv-chart') && box.offsetParent !== null) mvTry(mvDrawChart);   // now (a background tab pauses rAF) …
  requestAnimationFrame(() => mvTry(mvRedraw));                                                 // … and again once layout settles
}
function mvRedraw() {
  if (!MV.S) return;
  const box = document.getElementById('cv-mv');
  if (!box || box.offsetParent === null) return;          // pane hidden: drawn when shown (cvShowPane calls this again)
  if (box.dataset.mvSym !== MV.S.symbol) { mvRender(MV.S, null); return; }   // first showing of the tab for this company
  if (document.getElementById('mv-chart')) mvTry(mvDrawChart);
}
function mvGoPage(pg) {
  if (!MV.S || !MV_PAGES.some(p => p[0] === pg)) return;
  MV.pg = pg; mvLsSet(MV_LS, pg);
  mvTry(mvPaint);
  const el = typeof CV === 'object' && CV ? CV.el : null, box = document.getElementById('cv-mv');
  if (el && box) {
    const bar = el.querySelector('.cv-top'), y = box.getBoundingClientRect().top - el.getBoundingClientRect().top + el.scrollTop - (bar ? bar.offsetHeight : 0) - 6;
    if (el.scrollTop > y) el.scrollTop = Math.max(0, y);
  }
}
/* the board's column menu hangs under its header cell, inside the card but outside the table's scroll box */
function mvBrdPlace(sec) {
  const C = MV.brd, m = sec && sec.querySelector('#mv-cm');
  if (!m || !C || !C.menu) return;
  const th = sec.querySelector(`th[data-col="${C.menu}"]`); if (!th) return;
  const b = sec.getBoundingClientRect(), h = th.getBoundingClientRect();
  m.style.left = Math.max(0, Math.min(h.left - b.left, b.width - m.offsetWidth - 2)) + 'px';
  m.style.top = (h.bottom - b.top + 2) + 'px';
}
function mvBrdRepaint(focusSel) {
  const host = MV.bel, v = mvBsub(), sel = v === 'inds' ? '.mv-grp' : v === 'backdrop' ? '.mv-bd' : '.mv-brd';
  const sec = host && host.isConnected ? host.querySelector(sel) : null;
  if (!sec || !MV.idx) { if (host && host.isConnected) mvTry(mvBoardPaint); return; }
  if (v === 'backdrop') return;                      // nothing on it follows the filters
  const ol = sec.querySelector('.mv-cm-opts.long'), top = ol ? ol.scrollTop : 0, tw = sec.querySelector('.blg-scroll'), left = tw ? tw.scrollLeft : 0;
  const tmp = document.createElement('div');
  tmp.innerHTML = mvTry(() => (v === 'inds' ? mvGroupsHtml(MV.bS) : mvBoardCardHtml(MV.bS)), '');
  const nu = tmp.firstElementChild; if (!nu) return;
  sec.replaceWith(nu);
  const tw2 = nu.querySelector('.blg-scroll'); if (tw2) tw2.scrollLeft = left;
  mvBrdPlace(nu);
  const ol2 = nu.querySelector('.mv-cm-opts.long'); if (ol2) ol2.scrollTop = top;
  const f = focusSel && nu.querySelector(focusSel);
  if (f) { f.focus({ preventScroll: true }); if (f.setSelectionRange && f.type === 'search') { const n = f.value.length; f.setSelectionRange(n, n); } }
  mvBsubSync(host);
}
/* a column menu opens / closes in place: the rows are not rebuilt and the geometry is read before anything changes, so a long
   list ("all (3,312)") pays one layout per open or close instead of a rebuild and three */
function mvBrdMenuSwap(focusSel) {
  const host = MV.bel, C = MV.brd, sec = host && host.isConnected && C && MV.idx && mvBsub() === 'stocks' ? host.querySelector('.mv-brd') : null;
  if (!sec || !sec.querySelector('th[data-col]')) { mvBrdRepaint(focusSel); return; }
  const mcol = C.menu && MV_BCOLS.find(c => c.k === C.menu), th = mcol ? sec.querySelector(`th[data-col="${C.menu}"]`) : null;
  const b = th ? sec.getBoundingClientRect() : null, h = th ? th.getBoundingClientRect() : null;
  const old = sec.querySelector('#mv-cm'); if (old) old.remove();
  sec.querySelectorAll('th[data-col]').forEach(x => {
    const open = x.dataset.col === C.menu, tb = x.querySelector('.mv-thb'), tm = x.querySelector('.mv-thm');
    if (tb) tb.setAttribute('aria-expanded', String(open));
    if (tm) tm.classList.toggle('open', open);
  });
  if (mcol) {
    sec.insertAdjacentHTML('beforeend', mvTry(() => mvBrdMenuHtml(mcol, C, mvBrdFacets(C), mvBoardModel().rows), ''));
    const m = sec.querySelector('#mv-cm');
    if (m && b && h) {                               // = mvBrdPlace, with div.mv-cm's CSS width (280px, at most 100vw − 40px) instead of a measurement
      const mw = Math.min(280, Math.max(0, (typeof window !== 'undefined' && window.innerWidth ? window.innerWidth : 1440) - 40));
      m.style.left = Math.max(0, Math.min(h.left - b.left, b.width - mw - 2)) + 'px';
      m.style.top = (h.bottom - b.top + 2) + 'px';
    }
  }
  const f = focusSel && sec.querySelector(focusSel);
  if (f) { f.focus({ preventScroll: true }); if (f.setSelectionRange && f.type === 'search') { const n = f.value.length; f.setSelectionRange(n, n); } }
}
function mvBsubSync(host) {                          // after a filter change: the counts on the board's own chips, in place
  const nav = host && host.querySelector ? host.querySelector('.mv-bsub') : null;
  if (!nav) return;
  const n = mvBsubCounts(mvBrd());
  nav.querySelectorAll('[data-mv-bsub]').forEach(b => { const s = b.querySelector('.n'); if (s) s.textContent = n[b.dataset.mvBsub] || ''; });
}
function mvBsubGo(v) {                               // a chip on the board's own line: that view, remembered in this browser
  if (!mvBsubs().some(s => s[0] === v)) return;
  if (MV.brd) MV.brd.menu = null;
  MV.bsub = v; mvLsSet(MV_BSUB_LS, v);
  mvTry(mvBoardPaint);
  const b = MV.bel && MV.bel.querySelector ? MV.bel.querySelector(`[data-mv-bsub="${v}"]`) : null;
  if (b && b.focus) b.focus({ preventScroll: true });
}
function mvPtSet(key) {                             // light a chart point (null clears it) and show its note
  MV.pt = key || null;
  const note = document.getElementById('mv-chnote');
  if (note) note.innerHTML = MV.pt ? mvPtNote(MV.pt) : 'Tap or hover a marker for the day: the move, its size, volume and what happened.';
  document.querySelectorAll('#mv-chart [data-mv-pt]').forEach(g => g.classList.toggle('on', g.dataset.mvPt === MV.pt));
}
function mvSelPt(key) { mvPtSet(MV.pt === key ? null : key); }
/* a company on the Movers board (All companies tab) opens on ITS Moves tab, Summary first */
function mvOpenOnMoves(sym, viaLayer) {
  if (!sym) return;
  if (MV.S && MV.S.symbol === sym) MV.pg = 'sum'; else MV.nextPg = 'sum';
  if (typeof CV === 'object' && CV) CV.sec = 'moves';          // read by cvGo's hash and the page it paints
  if (!viaLayer && typeof cvGo === 'function') cvGo(sym);
}
function mvClick(e) {
  const t = e.target && e.target.closest ? e.target : null;
  if (!t) return;
  const onBoard = !!(e.currentTarget && e.currentTarget.id === 'cv-mv-board') || !!t.closest('#cv-mv-board');   // currentTarget: a menu closing first may detach the row
  const go = onBoard && t.closest('[data-cvgo]');
  if (go) { mvOpenOnMoves(go.dataset.cvgo, true); return; }   // the layer's own [data-cvgo] handler then opens it
  const row = onBoard && t.closest('[data-mv-row]');
  if (row && !t.closest('a, button, input, label, select')) { mvOpenOnMoves(row.dataset.mvRow, false); return; }
  const tp = t.closest('[data-mv-tap]');
  if (tp) {                                          // a picture's research text: open / close it in place
    const c = tp.closest('.mv-tap'); if (!c) return;
    const open = c.classList.toggle('open'); tp.setAttribute('aria-expanded', String(open));
    if (tp.dataset.mvEvd) mvPtSet(open ? 'e:' + tp.dataset.mvEvd : null);   // an event lights its marker on the chart
    return;
  }
  const ws = t.closest('[data-mv-wsel]');
  if (ws) {                                          // a bubble on the worries map opens that worry under the map
    const sec = ws.closest('.mv-worry'), it = sec && sec.querySelector(`.mv-wli[data-n="${ws.dataset.mvWsel}"]`);
    if (it) { it.classList.add('open'); const b = it.querySelector('[data-mv-tap]'); if (b) b.setAttribute('aria-expanded', 'true'); if (it.scrollIntoView) it.scrollIntoView({ block: 'nearest' }); }
    return;
  }
  const tx = t.closest('[data-mv-txt]');
  if (tx) { mvTxtSet(tx.dataset.mvTxt === 'all' ? 'all' : 'pic'); return; }
  const el = t.closest('[data-mv-pg], [data-mv-win], [data-mv-pt], [data-mv-bsub], [data-mv-b], [data-mv-cmenu], [data-mv-cm], [data-mv-unf], [data-mv-more], [data-mv-me], [data-mv-gme]');
  if (!el) return;
  const d = el.dataset;
  if (d.mvPg) { e.preventDefault(); if (!el.disabled) mvGoPage(d.mvPg); return; }
  if (d.mvWin) { if (!el.disabled) { MV.win = d.mvWin; mvTry(mvPaint); } return; }
  if (d.mvPt) { mvSelPt(d.mvPt); return; }
  if (d.mvBsub) { mvBsubGo(d.mvBsub); return; }
  const C = mvBrd();
  if (d.mvMe || d.mvGme) {                           // "TSLA · 783rd ↓" / "Motor Vehicles · 31st ↓": the list down to the open company / its industry
    const g = !!d.mvGme, k = g ? 'gn' : 'n', step = g ? MV_GN : MV_BN;
    C[k] = Math.max(C[k], Math.ceil(+(g ? d.mvGme : d.mvMe) / step) * step); mvBrdRepaint();
    const r = MV.bel && MV.bel.querySelector(g ? '.mv-grp tr.me' : '.mv-brd tr.me'); if (r && r.scrollIntoView) r.scrollIntoView({ block: 'center' });
    return;
  }
  if (d.mvB && el.tagName === 'BUTTON') {
    const v = d.v;
    if (d.mvB === 'lead') { if (v === '*') delete C.f.lead; else C.f.lead = [v]; }
    else C[d.mvB] = v;
    C.n = MV_BN; mvBrdSave(); mvBrdRepaint(`[data-mv-b="${d.mvB}"][data-v="${v}"]`); return;
  }
  if (d.mvMore) {                                    // "Show 100 · all (n)" / "top 50": that many rows (industries)
    const k = d.mvMore === 'groups' ? 'gn' : 'n', want = d.n === 'all' ? Infinity : +d.n;
    C[k] = want > 0 ? want : C[k] * 2; mvBrdRepaint('.mv-showbar .mv-morebtn'); return;
  }
  if (d.mvCmenu) { C.menu = C.menu === d.mvCmenu ? null : d.mvCmenu; mvBrdMenuSwap(C.menu ? (C.menu === 'co' ? '#mv-cm .mv-cm-find' : '#mv-cm .mv-cm-x') : `th[data-col="${d.mvCmenu}"] .mv-thb`); return; }
  if (d.mvCm) {
    if (d.mvCm === 'close') { const k = C.menu; C.menu = null; mvBrdMenuSwap(k ? `th[data-col="${k}"] .mv-thb` : null); return; }
    C.sort = C.menu; C.sd = d.mvCm === 'asc' ? 1 : -1; mvBrdSave(); mvBrdRepaint(`[data-mv-cm="${d.mvCm}"]`); return;
  }
  if (d.mvUnf) { const id = d.mvUnf; if (id === '*') { C.f = {}; C.q = ''; } else if (id === 'q') C.q = ''; else delete C.f[id]; C.n = MV_BN; mvBrdSave(); mvBrdRepaint(); }
}
function mvChange(e) {
  const t = e.target;
  if (!t || !t.dataset) return;
  const C = mvBrd();
  if (t.dataset.mvB === 'mkt') { C.mkt = t.value || '*'; C.n = MV_BN; C.gn = MV_GN; mvBrdSave(); mvBrdRepaint('select[data-mv-b="mkt"]'); return; }
  if (t.dataset.mvB === 'res') { C.res = !!t.checked; C.n = MV_BN; mvBrdSave(); mvBrdRepaint('input[data-mv-b="res"]'); return; }
  if (!t.dataset.mvTick) return;
  const id = t.dataset.mvTick, s = new Set(C.f[id] || []);
  if (t.checked) s.add(t.value); else s.delete(t.value);
  if (s.size) C.f[id] = [...s]; else delete C.f[id];
  C.n = MV_BN; mvBrdSave();
  mvBrdRepaint(`[data-mv-tick="${id}"][value="${typeof CSS !== 'undefined' && CSS.escape ? CSS.escape(t.value) : t.value}"]`);
}
function mvInput(e) {
  const t = e.target;
  if (!t || !t.dataset) return;
  if ('mvQ' in t.dataset) {                         // company search: filter as you type (debounced)
    const C = mvBrd(); clearTimeout(MV._qT);
    MV._qT = setTimeout(() => { C.q = t.value.trim().toLowerCase(); C.n = MV_BN; mvBrdRepaint('#mv-cm .mv-cm-find'); }, 180);
    return;
  }
  if (!('mvFind' in t.dataset)) return;
  const q = t.value.trim().toLowerCase(), box = t.closest('.mv-cm-sec');
  if (box) box.querySelectorAll('.mv-cm-o').forEach(l => { l.hidden = !!q && !String(l.dataset.find || '').includes(q); });
}
function mvBind(root) {
  if (!root || root.dataset.mvBound) return;
  root.dataset.mvBound = '1';
  root.addEventListener('click', mvClick); root.addEventListener('change', mvChange); root.addEventListener('input', mvInput);
}
if (typeof document !== 'undefined' && document.addEventListener) {
  document.addEventListener('keydown', e => {          // Esc closes an open board menu before the company page's own Esc (Back)
    const C = MV.brd;
    if (e.key !== 'Escape' || !C || !C.menu || !document.getElementById('mv-cm')) return;
    e.stopPropagation(); e.preventDefault();
    const k = C.menu; C.menu = null; mvBrdMenuSwap(`th[data-col="${k}"] .mv-thb`);
  }, true);
  document.addEventListener('click', e => {            // a click outside the open menu closes it
    const C = MV.brd, m = document.getElementById('mv-cm');
    if (!C || !C.menu || !m || m.contains(e.target) || (e.target.closest && e.target.closest('[data-mv-cmenu]'))) return;
    C.menu = null; mvBrdMenuSwap();
  }, true);
}
function mvRender(S, peers) {
  const box = document.getElementById('cv-mv');
  if (!box || !S) return;
  if (!MV.S || MV.S.symbol !== S.symbol) {
    MV.pg = MV.nextPg || MV.pg || mvLsGet(MV_LS) || 'sum';
    MV.nextPg = null; MV.win = null; MV.pt = null;
  }
  MV.S = S;
  if (!mvVisible(box)) return;                     // nothing is fetched until the Moves tab shows (mvRedraw paints then)
  if (box.dataset.mvSym === S.symbol && document.getElementById('cv-mv-more')) return;   // already painted for this company
  const tok = ++MV.tok;
  const paint = () => { if (tok === MV.tok) mvTry(mvPaint); };
  if (MV.idx === undefined || MV.sh[mvShard(S.symbol)] === undefined) box.innerHTML = '<h3>Moves</h3><div class="cv-skel">Loading why it moved…</div>';
  Promise.all([mvLoadIdx(), mvLoadRec(S.symbol)]).then(() => {
    if (tok !== MV.tok) return;
    const key = mvKeyFor(S);
    if (key && MV.co[key] === undefined) { box.innerHTML = '<h3>Moves</h3><div class="cv-skel">Loading the researched read…</div>'; mvLoadCo(key).then(paint); }
    else paint();
  }).catch(e => { console.error('Moves tab', e); if (tok === MV.tok) box.innerHTML = '<h3>Moves</h3><p class="cv-note">The Moves data could not be loaded.</p>'; });
}
if (typeof window !== 'undefined' && window.addEventListener) window.addEventListener('resize', () => { if (MV.S || MV.bel) { clearTimeout(MV._rz); MV._rz = setTimeout(() => { if (MV.S) mvTry(mvRedraw); if (MV.bel) mvTry(mvBoardRedraw); }, 120); } });

/* ═══════════════════ the Movers board on the All companies tab (2026-11-28) ═══════════════════
   company.js draws one chip line from window.CV_BOARDS and calls render(el, S) into an empty div when the board is first
   shown or the company changes (S = the open company, its row highlighted), redraw() each time it shows again. index.json
   is fetched only then. The board paints into its own #cv-mv-board (listeners and CSS scope live there). */
function mvBoardCount() {
  const n = MV.idx && MV.idx.board ? mvArr(MV.idx.board.rows).length : 0;
  return n ? (n >= 1000 ? (n / 1000).toFixed(1) + 'k' : String(n)) : '';
}
function mvBoardRender(el, S) {
  if (!el) return;
  const tok = ++MV.btok, nS = S && S.symbol ? S : null;
  if (MV.brd) {                                     // another company: the lists start short again; the same one (Back from a row) keeps them
    MV.brd.menu = null;
    if ((MV.bS ? MV.bS.symbol : null) !== (nS ? nS.symbol : null)) { MV.brd.n = MV_BN; MV.brd.gn = MV_GN; }
  }
  MV.bS = nS;
  el.innerHTML = '<div id="cv-mv-board"></div>';
  const host = el.firstElementChild || null;
  MV.bel = host;
  if (!host) return;
  mvBind(host);
  if (MV.idx !== undefined) { mvBoardPaint(); return; }
  host.innerHTML = '<div class="cv-skel">Loading the movers board…</div>';
  mvLoadIdx().then(() => { if (tok === MV.btok && MV.bel === host) mvBoardPaint(); });
}
function mvBoardPaint() {
  const host = MV.bel;
  if (!host) return;
  host.innerHTML = mvTry(() => mvBoardHtml(MV.bS), '<section class="cv-card"><p class="cv-note">The movers board could not be built.</p></section>');
  if (host.querySelector) mvBrdPlace(host.querySelector('.mv-brd'));
  const n = mvBoardCount();                         // the chip line was drawn before index.json landed: its count, in place
  if (n && typeof document !== 'undefined' && document.querySelectorAll) {
    document.querySelectorAll('.cv-mkt-chips [data-cvboard="movers"]').forEach(b => { if (!b.querySelector('.n')) b.insertAdjacentHTML('beforeend', `<span class="n">${n}</span>`); });
  }
}
function mvBoardRedraw() {
  const host = MV.bel;
  if (!host || !host.isConnected || host.offsetParent === null) return;
  if (MV.brd && MV.brd.menu) mvBrdPlace(host.querySelector('.mv-brd'));
}
if (typeof window !== 'undefined') {
  window.CV_BOARDS = window.CV_BOARDS || [];
  if (!window.CV_BOARDS.some(b => b && b.id === 'movers')) {
    window.CV_BOARDS.push({ id: 'movers', label: 'Movers', order: 30, count: mvBoardCount, render: mvBoardRender, redraw: mvBoardRedraw });
  }
}
