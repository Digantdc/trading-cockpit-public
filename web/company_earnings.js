/* company_earnings.js — Competitor Analysis ▸ EARNINGS sub-tab (2026-11-11, EARNINGS_DD_STATE.md).
   A forensic, source-backed read of each company's latest quarterly report: the verdict, the numbers against the
   company's OWN guidance (the Street surprise is TradingView's, shown small and second), what management stressed and
   what it played down, the promises ledger, contracts, who said what, the risks and best / base / worst cases.
   Data: web/data/edd/index.json (Season rows, upcoming reports, read-across, reactions for uncovered names) +
   web/data/edd/co/<SYM>.json (every researched quarter, newest first, each with a "tv" block of OUR numbers:
   TradingView statements, the reaction from the price history, the ◆ Capital quality columns, computed red flags).
   Built by pipeline/build_earnings_dd.py from the research lanes (state/briefs/edd-*.md).
   Hooks in company.js: CV_SECS 'earnings' · pane #cv-edd · eddRender(S, peers) · eddRedraw() when shown.
   Pages: Summary · Numbers · Growth quality · Management · Targets & contracts · Risks & scenarios · Gap board · Season
   (Growth quality + Gap board come from earnings_gaps.js via typeof-guarded hooks: egpOn · egpNav · egpPageHtml ·
   egpBoardHtml · egpRedraw; without that file the tab looks as before).
   2026-11-28 revamp: Earnings is no longer a tab of its own — it lives inside Financials, whose chip line company_fin.js
   owns. With company_fin.js loaded (eddUni) #cv-edd stays hidden and eddPaint paints the view finTab() names into
   #cv-edd-more: Quality tests (Growth quality + the forensic scorecard + quality ranks) · Quarter read (The quarter ·
   Numbers · Management · Targets & contracts · Risks & scenarios on its own small chip row, EDD.rpg) · the deep dive's
   guidance under Guidance. EDD.pg still names the page painted ('gaps' or the quarter-read page) for earnings_gaps.js and
   the infographics passes. Without company_fin.js the old tab returns. Season and the Gap board are no longer pages of the
   company tab: they register as boards of company.js's All companies tab (window.CV_BOARDS, see the boards block).
   No fair values, price targets or buy/sell language anywhere. */
'use strict';

const EDD = { idxP: null, idx: undefined, co: {}, pend: {}, S: null, pg: null, rpg: 'sum', tok: 0, sym: null, qi: 0, fin: {}, finP: {}, mf: { topic: null, signal: null }, sea: null, nextPg: null, flag: null };
const EDD_PAGES = [['sum', 'Summary'], ['num', 'Numbers'], ['gaps', 'Growth quality'], ['mgmt', 'Management'], ['tgt', 'Targets & contracts'], ['risk', 'Risks & scenarios'], ['gapb', 'Gap board'], ['season', 'Season']];
const eddPgOk = id => (id !== 'gaps' && id !== 'gapb') || (typeof egpOn === 'function' && !!eddTry(egpOn, false));   // Growth quality + Gap board live in earnings_gaps.js (gated there)
const EDD_LS = 'edd.pg.v1', EDD_SEA_LS = 'edd.season.v1';
const EDD_MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const EDD_GRADE = { strong: ['Strong quarter', 'chip-green'], solid: ['Solid quarter', 'chip-blue'], mixed: ['Mixed quarter', 'chip-amber'], weak: ['Weak quarter', 'chip-red'], poor: ['Poor quarter', 'chip-red'] };
const EDD_THESIS = { strengthened: ['Thesis strengthened', 'chip-green'], intact: ['Thesis intact', 'chip-blue'], weakened: ['Thesis weakened', 'chip-amber'], broken: ['Thesis broken', 'chip-red'] };
const EDD_TONE = { confident: 'chip-blue', upbeat: 'chip-blue', steady: 'chip-grey', cautious: 'chip-amber', defensive: 'chip-red' };
const EDD_SHIFT = { up: ['↑', 'warmer than last call'], same: ['→', 'about the same as last call'], down: ['↓', 'cooler than last call'] };
const EDD_FLAGS = [['non_gaap_gap', 'Non-GAAP gap', 'add-backs between GAAP and adjusted profit, and their trend'], ['one_offs', 'One-offs', '"one-time" items that keep coming back'],
  ['receivables', 'Receivables', 'receivable days, unbilled revenue and contract assets against revenue'], ['inventory', 'Inventory', 'inventory days against revenue, write-downs'],
  ['cash_vs_profit', 'Cash vs profit', 'operating / free cash flow against net income'], ['capex_funding', 'Capex funding', 'how the build is paid for: cash, debt, converts, share sales, leases'],
  ['dilution', 'Dilution', 'share count, stock pay, converts, warrants'], ['concentration', 'Concentration', 'how much revenue rests on the top customers'],
  ['kpi_changes', 'KPI changes', 'metrics added, dropped or redefined'], ['guidance_change', 'Guidance style', 'a change in how or what they guide'],
  ['filing_changes', 'Filing changes', 'new risk factors, legal, auditor, officers, related parties'], ['qa_evasion', 'Q&A evasion', 'the share of analyst questions not answered directly']];
const EDD_FR = { g: ['clean', 'g'], a: ['watch', 'a'], r: ['red flag', 'r'], n: ['not applicable', 'n'] };
const EDD_TELL = { dropped_metric: 'dropped metric', redefined_metric: 'redefined metric', non_gaap_gap: 'non-GAAP gap', recurring_one_off: 'recurring one-off', buried_footnote: 'buried in a footnote', evasive_answer: 'evasive answer', guidance_style: 'guidance style', concentration: 'concentration', working_capital: 'working capital', cash_vs_profit: 'cash vs profit', capex_funding: 'capex funding', dilution: 'dilution', related_party: 'related party', accounting_change: 'accounting change', risk_factor_change: 'risk-factor change', officer_change: 'officer change', timing: 'timing', other: 'other' };
const EDD_SEV = { h: ['high', 'chip-red'], m: ['medium', 'chip-amber'], l: ['low', 'chip-grey'] };
const EDD_TSTAT = { hit: ['hit', 'chip-green'], ahead: ['ahead', 'chip-green'], on_track: ['on track', 'chip-blue'], at_risk: ['at risk', 'chip-amber'], slipped: ['slipped', 'chip-red'], missed: ['missed', 'chip-red'], new: ['new', 'chip-grey'], dropped: ['dropped', 'chip-red'] };
const EDD_DIR = { raised: ['raised', 'chip-green'], held: ['held', 'chip-grey'], cut: ['cut', 'chip-red'], new: ['new', 'chip-blue'], withdrawn: ['withdrawn', 'chip-red'], narrowed: ['narrowed', 'chip-grey'], widened: ['widened', 'chip-amber'] };
const EDD_QUAL = { direct: ['direct', 'chip-green'], partial: ['partial', 'chip-amber'], deflected: ['deflected', 'chip-red'], refused: ['refused', 'chip-red'], deferred: ['deferred', 'chip-grey'] };
const EDD_CSTAT = { signed: 'chip-green', expanded: 'chip-green', renewed: 'chip-blue', announced: 'chip-blue', LOI: 'chip-amber', terminated: 'chip-red' };
const EDD_TOPIC = { demand: 'demand', supply: 'supply', pricing: 'pricing', margin: 'margin', guidance: 'guidance', capex: 'capex', competition: 'competition', customers: 'customers', contracts: 'contracts', financing: 'financing', roadmap: 'roadmap', risk: 'risk', capital_return: 'capital return', other: 'other' };
const EDD_PART = { prepared: 'prepared remarks', qa: 'Q&A', release: 'release', letter: 'letter', interview: 'interview' };
const EDD_GW = { strong: 4, solid: 3, mixed: 2, weak: 1, poor: 0 }, EDD_TW = { strengthened: 2, intact: 1, weakened: -1, broken: -2 };

/* ---------- helpers ---------- */
const eddX = s => (typeof esc === 'function' ? esc(s) : String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])));
const eddFin = v => typeof v === 'number' && isFinite(v);
const eddArr = x => (Array.isArray(x) ? x : []);
const eddObj = x => (x && typeof x === 'object' && !Array.isArray(x) ? x : {});
const eddSym = s => (typeof dispSym === 'function' ? dispSym(s) : s);
const eddDir = () => (typeof DATA_DIR === 'string' ? DATA_DIR : 'data/');
function eddTry(fn, dflt) { try { const v = fn(); return v === undefined ? dflt : v; } catch (e) { console.error('Earnings tab', e); return dflt; } }
function eddDate(s, short) {
  const m = /^(\d{4})-(\d\d)(?:-(\d\d))?/.exec(String(s || ''));
  if (!m) return s ? eddX(s) : '';
  if (!m[3]) return `${EDD_MON[+m[2] - 1]} ${m[1]}`;
  return short ? `${+m[3]} ${EDD_MON[+m[2] - 1]}` : `${+m[3]} ${EDD_MON[+m[2] - 1]} ${m[1]}`;
}
function eddWhen(w) {                              // "2027-Q1" → "Q1 2027", "2026-10" → "Oct 2026", "2026-11-05" → "5 Nov 2026"
  const s = String(w || '').trim(), m = /^(\d{4})-(H[12]|Q[1-4])$/.exec(s);
  if (m) return `${m[2]} ${m[1]}`;
  return /^\d{4}-\d\d/.test(s) ? eddDate(s) : eddX(s);
}
function eddWhenNum(w) {                           // as plabWhenNum: a decimal year for plotting
  const m = /^(\d{4})(?:-(H[12]|Q[1-4]|\d{2}))?(?:-(\d{2}))?$/.exec(String(w || '').trim());
  if (!m) return null;
  const y = +m[1], p = m[2];
  if (!p) return y + 0.5;
  if (p[0] === 'H') return y + (p === 'H1' ? 0.25 : 0.75);
  if (p[0] === 'Q') return y + (+p[1] - 0.5) / 4;
  return y + (+p - 1 + (m[3] ? (+m[3] - 0.5) / 31 : 0.5)) / 12;
}
const eddMinus = s => String(s).replace(/^-/, '−');
function eddPct(v, d = 1, signed = true) { return eddFin(v) ? (v > 0 && signed ? '+' : v < 0 ? '−' : '') + Math.abs(v).toFixed(d) + '%' : '—'; }
const eddUpDn = v => (eddFin(v) ? (v > 0 ? 'up' : v < 0 ? 'dn' : '') : '');
function eddVal(v, unit) {                         // a lane figure in its own unit: 13377 "$M" → $13.4B
  if (!eddFin(v)) return '—';
  const u = String(unit || '').trim(), a = Math.abs(v), s = v < 0 ? '−' : '';
  const f = (x, d) => x.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
  if (/^\$M$/i.test(u)) return a >= 1000 ? `${s}$${f(a / 1000, a >= 1e5 ? 0 : a >= 1e4 ? 1 : 2)}B` : `${s}$${f(a, a >= 100 ? 0 : 1)}M`;
  if (/^\$B$/i.test(u)) return `${s}$${f(a, a >= 100 ? 0 : a >= 10 ? 1 : 2)}B`;
  if (/^\$K$/i.test(u)) return `${s}$${f(a, 0)}K`;
  if (u === '$' || /^\$\s*\/\s*sh(are)?$/i.test(u)) return `${s}$${f(a, 2)}`;   // "$/share" (EPS bridges) reads as a dollar figure
  if (u === '%') return `${s}${f(a, 1)}%`;
  const d = a >= 1000 ? 0 : a >= 100 ? 0 : a >= 10 ? 1 : 2;
  return `${s}${f(a, d)}${u ? ' ' + eddX(u) : ''}`;
}
function eddMoney(v, ccy) {                        // a raw TradingView amount (units)
  if (!eddFin(v)) return '—';
  const sym = !ccy || ccy === 'USD' ? '$' : ccy === 'EUR' ? '€' : ccy === 'JPY' ? '¥' : ccy === 'GBP' ? '£' : ccy === 'TWD' ? 'NT$' : ccy === 'KRW' ? '₩' : ccy + ' ';
  const a = Math.abs(v), s = v < 0 ? '−' : '';
  if (a >= 1e12) return s + sym + (a / 1e12).toFixed(2) + 'T';
  if (a >= 1e9) return s + sym + (a / 1e9).toFixed(a >= 1e11 ? 0 : 1) + 'B';
  if (a >= 1e6) return s + sym + (a / 1e6).toFixed(a >= 1e8 ? 0 : 1) + 'M';
  return s + sym + Math.round(a).toLocaleString('en-US');
}
const eddChip = (lab, cls, tip) => `<span class="chip ${cls || 'chip-grey'}"${tip ? ` data-tip="${eddX(tip)}"` : ''}>${lab}</span>`;
function eddHost(u) { const m = /^https?:\/\/([^/]+)/.exec(String(u || '')); return m ? m[1].replace(/^www\./, '') : ''; }
function eddInIdx(sym) { const ix = typeof cvIndex === 'function' ? eddTry(() => cvIndex(), null) : null; return !!(ix && sym && ix.has(sym)); }
function eddShort(n) {
  let s = String(n || '').trim().replace(/\s+\(Class [A-Z]\)$/i, '').replace(/\s+Class\s+[A-Z]$/i, '').replace(/\s+Sponsored ADR.*$/i, '');
  for (let i = 0; i < 3; i++) s = s.replace(/,?\s+(Inc\.?|Incorporated|Corporation|Corp\.?|plc|Ltd\.?|Limited|N\.V\.|S\.A\.|AG|SE|Co\.?|Company|Holdings?)$/i, '');
  return s || String(n || '');
}
function eddCo(sym, name, cls) {                   // a company chip: opens that company when it is on the tape
  const nm = eddX(name || sym || '');
  if (sym && eddInIdx(sym)) return `<a data-cvgo="${eddX(sym)}" class="edd-co${cls ? ' ' + cls : ''}"><b>${eddX(eddSym(sym))}</b>${name ? ' ' + eddX(eddShort(name)) : ''}</a>`;
  if (sym) return `<span class="edd-co off" data-tip="${eddX(sym)} is not on the Cockpit"><b>${eddX(sym)}</b>${name ? ' ' + nm : ''}</span>`;
  return `<span class="edd-co off">${nm}</span>`;
}
function eddBar(v, max, cls) { const w = eddFin(v) && max > 0 ? Math.max(0, Math.min(100, v / max * 100)) : 0; return `<span class="edd-bar${cls ? ' ' + cls : ''}"><i style="width:${w.toFixed(0)}%"></i></span>`; }
function eddSrc(Q, id) {
  const ids = Array.isArray(id) ? id : [id];
  return ids.filter(eddFin).map(i => {
    const s = eddArr(Q && Q.sources).find(x => x.id === i);
    if (!s) return '';
    return `<a class="edd-src" href="#edd-s${i}" data-edd-src="${i}" data-tip="${eddX((s.t || '') + (s.d ? ' · ' + eddDate(s.d) : '') + (s.kind ? ' · ' + s.kind : '') + ' · ' + eddHost(s.u))}">${i}</a>`;
  }).join('');
}
function eddConf(c) {
  return c === 'h' ? eddChip('evidence: high', 'chip-green', 'release + call transcript + 10-Q read')
    : c === 'm' ? eddChip('evidence: medium', 'chip-amber', 'no transcript or no 10-Q read — see the caveats under Sources')
      : eddChip('evidence: thin', 'chip-grey', 'thin sourcing — read with care');
}
function eddSevChip(s, what) { const x = EDD_SEV[s] || EDD_SEV.l; return eddChip(x[0], x[1], (what || 'severity') + ': ' + x[0]); }
const eddTrend = t => (t === 'up' ? '<span class="edd-tr up" data-tip="rising since last quarter">▲</span>' : t === 'down' ? '<span class="edd-tr dn" data-tip="easing since last quarter">▼</span>' : '<span class="edd-tr" data-tip="about the same as last quarter">▶</span>');
function eddLsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
function eddLsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* storage blocked: lasts for this visit */ } }

/* ---------- visual first, words on tap (2026-11-28 (2); owner on the Moves cards: "it looks like nothing changed. It just
   filled with text. Use Infographics, Cards") ----------
   Every section answers its question with a picture drawn from the deep dive's structured fields (grades, counts, dates,
   severities, values) and short labels. Each research sentence sits in an .edd-x part under its item, opened by tapping
   the item (.edd-tap.open), or all at once with Text ▸ On (#cv-edd-more.edd-all, kept in this browser as edd.txt.v2); a
   label clamped to a few lines (.edd-cl, --cl) opens with it. Nothing is dropped from the page: the render suite checks
   every research text is on it. No regex lookbehind anywhere in this file: Safari before 16.4 cannot parse it, and one
   bad literal would stop the whole tab. */
const EDD_TXT_LS = 'edd.txt.v2';
function eddTxt() { return eddLsGet(EDD_TXT_LS) === 'all' ? 'all' : 'pic'; }
const EDD_NUM_RE = /((?:NT\$|HK\$|US\$|A\$|C\$|S\$|\$|€|£|¥|₩)\d[\d,]*(?:\.\d+)?(?:[–-]\d[\d,]*(?:\.\d+)?)?(?:\s?(?:[BMKT]\b|bn\b|tn\b|billion\b|million\b|trillion\b))?|[+−-]?\d[\d,]*(?:\.\d+)?(?:[–-]\d[\d,]*(?:\.\d+)?)?(?:\s?%|x\b|×|σ|\s?pts?\b|\s?points?\b|\s?days\b|\s?bps?\b|\s?(?:GW|MW|GWh|MWh|TWh)\b))/g;
function eddRich(s) {                              // escaped text, amounts / % / × / points / days / GW in bold (never years, dates or form names)
  return eddX(s).replace(EDD_NUM_RE, (m, g, off, str) => (/[\w.$]/.test(str.charAt(off - 1)) ? m : `<b class="edd-n">${m}</b>`));
}
const eddUc1 = s => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
const EDD_ABBR = /(?:^|\W)(?:[A-Z]|Inc|Corp|Co|Ltd|Jr|Sr|vs|No|St|Mr|Ms|Mrs|Dr|approx|est|incl|e\.g|i\.e)$/;   // "U.S." "Inc." "No." do not end a sentence
function eddEnds(t) {                              // where the sentences of t end: [index after the . ! ?, start of the next]
  const re = /[.!?]\s+(?=[A-Z0-9“"(])/g, out = [];
  let m, start = 0;
  while ((m = re.exec(t))) {
    if (EDD_ABBR.test(t.slice(start, m.index))) continue;
    out.push([m.index + 1, m.index + m[0].length]); start = m.index + m[0].length;
  }
  return out;
}
const eddParOk = t => (t.match(/\(/g) || []).length === (t.match(/\)/g) || []).length;   // never cut inside brackets
function eddGist(s) {                              // [lead, rest]: "Cash lagged: FCF fell to $554M" → the clause before the colon; else the first sentence or the clause before "; " when short
  s = String(s == null ? '' : s).trim();
  const c = s.indexOf(': ');
  if (c >= 8 && c <= 90 && s.length - c > 14 && eddParOk(s.slice(0, c))) return [s.slice(0, c), eddUc1(s.slice(c + 2))];
  const e = eddEnds(s).find(x => x[0] >= 11 && eddParOk(s.slice(0, x[0]))), k = s.indexOf('; ', 11);
  const cuts = [e && e[0] <= 121 && s.length - e[1] >= 20 ? e : null, k > 0 && k <= 121 && s.length - k - 2 >= 20 && eddParOk(s.slice(0, k)) ? [k, k + 2] : null].filter(Boolean).sort((a, b) => a[0] - b[0]);
  return cuts.length ? [s.slice(0, cuts[0][0]), eddUc1(s.slice(cuts[0][1]))] : ['', s];
}
function eddLab(s, n) {                           // [label, whole]: a short label (n words) and, when it had to be cut, the whole text for the tap part
  const t = String(s == null ? '' : s).trim(), w = t.split(/\s+/);
  return w.length > n + 2 ? [eddRich(w.slice(0, n).join(' ')) + '…', eddRich(t)] : [eddRich(t), ''];
}
const eddWords = (s, n) => { const w = String(s == null ? '' : s).split(/\s+/); return w.length > n ? w.slice(0, n).join(' ') + '…' : String(s == null ? '' : s); };
const eddCl = (html, n, cls) => (html ? `<span class="edd-cl${cls ? ' ' + cls : ''}" style="--cl:${n || 2}">${html}</span>` : '');   // a label clamped to n lines until its item opens
function eddTxtSwitch() {
  const m = eddTxt();
  return `<span class="edd-txt" role="group" aria-label="Research text on the page"><span class="edd-txl">Text</span>${[['pic', 'Off', 'Pictures and short labels; tap any item to read its research text'], ['all', 'On', 'Every research sentence open under its picture']].map(([k, lab, tip]) => `<button type="button" data-edd-txt="${k}" class="${m === k ? 'on' : ''}" aria-pressed="${m === k}" data-tip="${eddX(tip)}">${lab}</button>`).join('')}</span>`;
}
function eddTxtSet(mode) {
  eddLsSet(EDD_TXT_LS, mode);
  const wrap = eddMore();
  if (wrap && wrap.classList) wrap.classList.toggle('edd-all', mode === 'all');
  document.querySelectorAll('[data-edd-txt]').forEach(b => { const on = b.dataset.eddTxt === mode; b.classList.toggle('on', on); b.setAttribute('aria-pressed', String(on)); });
}
const eddTapBtn = (inner, attrs) => `<button type="button" class="edd-th" data-edd-tap aria-expanded="false"${attrs || ''}>${inner}<i class="edd-chev" aria-hidden="true"></i></button>`;   // the item's picture / label
const eddXp = html => (html ? `<div class="edd-x">${html}</div>` : '');                                      // its research text, under it
const eddTap = (cls, inner, text, attrs) => `<div class="edd-tap${cls ? ' ' + cls : ''}"${attrs || ''}>${eddTapBtn(inner)}${eddXp(text)}</div>`;
const eddPart = (lab, t, extra) => (t ? `<p>${lab ? `<span class="lab">${lab}</span>` : ''}${eddRich(t)}${extra || ''}</p>` : '');
const eddTone = cls => (/green/.test(cls) ? 'g' : /red/.test(cls) ? 'r' : /amber/.test(cls) ? 'a' : /blue/.test(cls) ? 'b' : 'n');
function eddScale(order, cur, toneOf) {            // a segmented scale with the call lit in its colour (.v names it for ig_company.js)
  return `<span class="edd-sc">${order.map(([k, lab]) => `<span class="${k === cur ? 'on v ' + toneOf(k) : ''}">${lab}</span>`).join('')}</span>`;
}
function eddStrip(o) {                             // a strip: bands (bd), ticks (tk), an earlier value (was) → this one (dot)
  const sp = (o.hi - o.lo) || 1, X = v => Math.max(0, Math.min(100, (v - o.lo) / sp * 100)).toFixed(1);
  return `<span class="edd-strip"${o.tip ? ` data-tip="${eddX(o.tip)}"` : ''}>${eddArr(o.bands).map(([a, b, c]) => `<i class="bd ${c}" style="left:${X(a)}%;width:${(X(b) - X(a)).toFixed(1)}%"></i>`).join('')}${eddArr(o.ticks).filter(eddFin).map(v => `<i class="tk" style="left:${X(v)}%"></i>`).join('')}${eddFin(o.was) && eddFin(o.v) ? `<i class="lnk ${o.dcls || ''}" style="left:${Math.min(+X(o.was), +X(o.v))}%;width:${Math.abs(X(o.v) - X(o.was)).toFixed(1)}%"></i><i class="was" style="left:${X(o.was)}%"></i>` : ''}${eddFin(o.v) ? `<b class="dot${o.dcls ? ' ' + o.dcls : ''}" style="left:${X(o.v)}%"></b>` : ''}</span>`;
}
function eddWin(w) {                               // a dated item as [first day, last day, kind] in UTC ms: a day, a month, a quarter, a half or a year
  const s = String(w == null ? '' : w).trim();
  let m = /^(\d{4})-(\d\d)-(\d\d)/.exec(s);
  if (m) { const d = Date.UTC(+m[1], +m[2] - 1, +m[3]); return [d, d, 'day']; }
  m = /^(\d{4})-(\d\d)$/.exec(s);
  if (m && +m[2] >= 1 && +m[2] <= 12) return [Date.UTC(+m[1], +m[2] - 1, 1), Date.UTC(+m[1], +m[2], 0), 'month'];
  m = /^(\d{4})-?(Q[1-4]|H[12])$/i.exec(s);
  if (m) { const p = m[2].toUpperCase(), n = p[0] === 'Q' ? 3 : 6, k = +p[1] - 1; return [Date.UTC(+m[1], k * n, 1), Date.UTC(+m[1], k * n + n, 0), p[0] === 'Q' ? 'quarter' : 'half']; }
  m = /^(\d{4})$/.exec(s);
  return m ? [Date.UTC(+m[1], 0, 1), Date.UTC(+m[1], 11, 31), 'year'] : null;
}
function eddDateBlock(w) {                         // a date as a calendar block: [big, small] ("Feb", "2027" · "Q1", "2027" · "5 Nov", "2026")
  const s = String(w == null ? '' : w).trim();
  let m = /^(\d{4})-(\d\d)-(\d\d)/.exec(s);
  if (m && EDD_MON[+m[2] - 1]) return [`${+m[3]} ${EDD_MON[+m[2] - 1]}`, m[1]];
  m = /^(\d{4})-(\d\d)$/.exec(s);
  if (m && EDD_MON[+m[2] - 1]) return [EDD_MON[+m[2] - 1], m[1]];
  m = /^(\d{4})-?(Q[1-4]|H[12])$/i.exec(s);
  if (m) return [m[2].toUpperCase(), m[1]];
  if (/^\d{4}$/.test(s)) return [s, 'year'];
  return [s ? eddX(s) : '—', ''];
}
function eddCountdown(w) {                         // how far off: today · tomorrow · in 12 days · in 3 months · this quarter · 2 months ago
  const win = eddWin(w);
  if (!win) return '';
  const now = new Date(), d0 = Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()), [a, b, kind] = win;
  if (d0 >= a && d0 <= b) return `<span class="edd-cd soon">${kind === 'day' ? 'today' : 'this ' + kind}</span>`;
  const days = Math.round((a > d0 ? a - d0 : d0 - b) / 864e5), mo = Math.max(1, Math.round(days / 30.44));
  const span = days < 45 ? `${days} day${days === 1 ? '' : 's'}` : `${mo} month${mo === 1 ? '' : 's'}`;
  if (a > d0) return days === 1 && kind === 'day' ? '<span class="edd-cd soon">tomorrow</span>' : `<span class="edd-cd${days <= 31 ? ' soon' : ''}">in ${span}</span>`;
  return `<span class="edd-cd past">${span} ago</span>`;
}
function eddMeter(v, lab, tip) {                   // low · medium · high as three cells, filled up to v, the word beside them
  const n = { l: 1, m: 2, h: 3 }[v];
  if (!n) return '';
  return `<span class="edd-m3 v${n}" data-tip="${eddX(tip)}"><span class="edd-m3l">${lab}</span><span class="tr">${[1, 2, 3].map(i => `<i class="${i <= n ? 'on' : ''}"></i>`).join('')}</span><em>${EDD_SEV[v][0]}</em></span>`;
}
function eddBal(parts, label) {                    // counts on one bar, each part's number on it: [[n, word, cls]]
  const ps = parts.filter(p => p[0] > 0);
  return ps.length ? `<span class="edd-bal" role="img" aria-label="${eddX(label + ': ' + ps.map(p => `${p[0]} ${p[1]}`).join(', '))}">${ps.map(([n, w, c]) => `<i class="s ${c}" style="flex:${n}" data-tip="${eddX(`${n} ${w}`)}"><em>${n} ${eddX(w)}</em></i>`).join('')}</span>` : '';
}

/* ---------- data ---------- */
function eddLoadIdx() {
  if (!EDD.idxP) {
    EDD.idxP = fetch(eddDir() + 'edd/index.json', { cache: 'no-store' })
      .then(r => (r.ok ? r.json() : null)).catch(() => null)
      .then(d => { EDD.idx = d && Array.isArray(d.season) ? d : null; return EDD.idx; });
  }
  return EDD.idxP;
}
function eddLoadCo(sym) {
  if (EDD.co[sym] !== undefined) return Promise.resolve(EDD.co[sym]);
  if (!EDD.pend[sym]) {
    EDD.pend[sym] = fetch(eddDir() + 'edd/co/' + encodeURIComponent(sym) + '.json', { cache: 'no-store' })
      .then(r => (r.ok ? r.json() : r.status === 404 ? null : Promise.reject(new Error('HTTP ' + r.status))))
      .then(d => { EDD.co[sym] = d && Array.isArray(d.quarters) && d.quarters.length ? d : null; delete EDD.pend[sym]; return EDD.co[sym]; },
        () => { EDD.co[sym] = null; (EDD.coFail = EDD.coFail || {})[sym] = 1; delete EDD.pend[sym]; return null; });   // a failed download: tried again on the next open
  }
  return EDD.pend[sym];
}
function eddShard(sym) {                           // = plabShard / fetch_financials.shard_of
  let h = 0x811c9dc5;
  for (const b of new TextEncoder().encode(String(sym))) { h ^= b; h = Math.imul(h, 0x01000193) >>> 0; }
  return (h & 0xff).toString(16).padStart(2, '0');
}
function eddLoadFin(sym) {
  if (EDD.fin[sym] !== undefined) return Promise.resolve(EDD.fin[sym]);
  if (!EDD.finP[sym]) {
    EDD.finP[sym] = fetch(eddDir() + 'fin/' + eddShard(sym) + '.json', { cache: 'no-store' })
      .then(r => (r.ok ? r.json() : {})).catch(() => ({}))
      .then(sh => { const rows = sh && sh.rows ? sh.rows : sh; EDD.fin[sym] = (rows && rows[sym]) || null; delete EDD.finP[sym]; return EDD.fin[sym]; });
  }
  return EDD.finP[sym];
}
const eddRow = s => (EDD.idx && eddArr(EDD.idx.season).find(r => r.s === s)) || null;
function eddKeyFor(S) {                            // the covered symbol for a subject: itself, else another line of it
  if (!S || !EDD.idx) return null;
  if (eddRow(S.symbol)) return S.symbol;
  const same = typeof cvSameCompany === 'function' ? eddTry(() => cvSameCompany(S), null) : null;
  let hit = null;
  if (same && same.forEach) same.forEach((kind, s) => { if (!hit && eddRow(s)) hit = s; });
  return hit;
}
const eddQ = () => { const P = EDD.sym && EDD.co[EDD.sym]; return P ? P.quarters[Math.min(EDD.qi, P.quarters.length - 1)] : null; };

/* ═══════════════════ shared blocks ═══════════════════ */
function eddPagesNav(S, pg, has) {
  const sym = eddSym(S.symbol), n = EDD.idx ? EDD.idx.n : 0, Q = has ? eddQ() : null;
  const lite = !has && !!eddFinBlock(EDD.fin[S.symbol]), st = has ? null : eddStatus(S);
  const cnt = {
    sum: '', num: Q ? String(eddArr(Q.headline).length || '') : '', mgmt: Q ? String(eddArr(Q.said).length || '') : '',
    tgt: Q ? String(eddArr(Q.targets).length + eddArr(Q.contracts).length || '') : '', risk: Q ? String(eddArr(Q.risks).length || '') : '', season: n ? String(n) : '',
  };
  const tip = {
    sum: `${sym}: the verdict, the headline numbers against its own guide, what was stressed and what was played down, red flags, top risks, the cases and the market's reaction`,
    num: 'Revenue and margins over 12 quarters (TradingView), segments, the company\'s own KPIs, guidance old → new, the GAAP → adjusted bridge, quality of earnings, backlog',
    mgmt: 'Who said what: verbatim quotes by speaker, where the airtime went, every analyst question and how well it was answered, words that appeared or vanished',
    tgt: 'The promises ledger (each target, when it was set, when it is due, where it stands), the milestone timeline and the contracts',
    risk: 'The risks by severity × probability, and the best / base / worst case in operating terms with the signals that would tell you which is unfolding',
    season: `Every covered company this season (${n}) in one matrix, the strongest quarters and the most worrying ones, read-across and reports coming up`,
  };
  if (typeof egpNav === 'function') eddTry(() => egpNav(S, cnt, tip));
  return `<div class="edd-navrow"><div class="cmp-seg blg-pages edd-pages" role="tablist" aria-label="Earnings pages">${EDD_PAGES.filter(p => eddPgOk(p[0])).map(([id, lab]) => {
    const off = !has && id !== 'season' && id !== 'sum' && id !== 'gaps' && id !== 'gapb' && !(id === 'num' && lite);
    const tp = off ? `${sym}: no researched deep dive (${st.k}). ${st.line}` : !has && id === 'num' ? 'TradingView only: the latest quarter against the Street, revenue and margins over 12 quarters, cash vs profit, dilution and quality ranks' : tip[id];
    return `<button type="button" role="tab" data-edd-pg="${id}" class="${id === pg ? 'on' : ''}${off ? ' off' : ''}" aria-selected="${id === pg}" data-tip="${eddX(tp)}"${off ? ' disabled' : ''}>${lab}${cnt[id] && !off ? `<span class="n">${cnt[id]}</span>` : ''}</button>`;
  }).join('')}</div>${has && pg !== 'season' && pg !== 'gaps' && pg !== 'gapb' ? eddTxtSwitch() : ''}</div>`;
}
function eddHeadHtml(S, key) {
  const d = EDD.idx, via = key && key !== S.symbol ? ` · researched under <a data-cvgo="${eddX(key)}">${eddX(eddSym(key))}</a>, another line of this company` : '';
  return `<div class="edd-top"><h3>Earnings <span class="muted">— the latest quarter read closely: what management stressed, played down, promised and risked</span></h3>
    <span class="muted edd-asof" data-tip="Deep dives are written from the release, the call transcript and the 10-Q; every claim carries a source chip. Numbers marked TradingView are ours and refresh nightly.">${d ? `${d.n} compan${d.n === 1 ? 'y' : 'ies'} covered · to ${eddDate(d.as_of)}` : ''}${via}</span></div>`;
}
function eddIntro(line, how) {                     // one line (all of it on hover), the rest folded (2026-11-28)
  return `<div class="edd-intro"><p data-tip="${eddX(String(line).replace(/<[^>]+>/g, ''))}">${line}</p>${how ? `<details class="cv-more edd-how"><summary>How to read</summary><ul>${how.map(h => `<li>${h}</li>`).join('')}</ul></details>` : ''}</div>`;
}
function eddCoHead(P, Q) {
  const q = eddObj(Q.q), lk = eddObj(Q.links), rx = eddObj(eddObj(Q.tv).rx);
  const links = [['release', 'release'], ['deck', 'deck'], ['transcript', 'transcript'], ['filing', '10-Q'], ['webcast', 'webcast'], ['ir', 'IR']]
    .filter(([k]) => lk[k]).map(([k, lab]) => `<a class="edd-lk" href="${eddX(lk[k])}" target="_blank" rel="noopener">${lab} ↗</a>`).join('');
  const ses = rx.session === 'after_close' ? 'after the close' : rx.session === 'before_open' ? 'before the open' : rx.session === 'during_market' ? 'during the session' : '';
  const qs = P.quarters.length > 1 ? `<div class="edd-qpick" role="group" aria-label="Quarter">${P.quarters.map((x, i) => `<button type="button" data-edd-q="${i}" class="${i === EDD.qi ? 'on' : ''}">${eddX(eddObj(x.q).label || eddObj(x.q).end)}</button>`).join('')}</div>` : '';
  return `<section class="cv-card edd-cohead"><div class="edd-ch1"><b class="edd-cn">${eddX(eddShort(P.name || P.s))}</b>
      <span class="edd-ql">${eddX(q.label || '')}</span><span class="muted">quarter to ${eddDate(q.end)}${q.fy_note ? ` · ${eddX(q.fy_note)}` : ''}</span>${qs}</div>
    <div class="edd-ch2"><span><span class="lab">Reported</span>${eddDate(q.report || rx.report)}${ses ? ` <span class="muted">${ses}</span>` : ''}</span>
      <span><span class="lab">Deep dive</span>${eddDate(Q.as_of)}</span>${eddConf(Q.conf)}${links ? `<span class="edd-lks">${links}</span>` : ''}</div></section>`;
}
function eddSourcesHtml(Q) {
  const ss = eddArr(Q.sources);
  if (!ss.length && !Q.notes) return '';
  return `<section class="cv-card edd-sources"><details id="edd-srcs"><summary>+ Sources (${ss.length})${Q.notes ? ' · caveats' : ''}</summary>
    ${Q.notes ? `<p class="cv-note">${eddX(Q.notes)}</p>` : ''}
    <ol>${ss.map(s => `<li id="edd-s${eddX(s.id)}" value="${eddX(s.id)}"><a href="${eddX(s.u || '#')}" target="_blank" rel="noopener">${eddX(s.t || s.u)}</a><span class="muted">${s.kind ? ' · ' + eddX(s.kind) : ''}${s.d ? ' · ' + eddDate(s.d) : ''} · ${eddX(eddHost(s.u))}</span></li>`).join('')}</ol>
    <p class="cv-note">Written by the Cockpit's research lanes from the company's release, call, filings and the sources above; checked for valuation and rating language. Figures marked TradingView come from our own data. Not investment advice.</p></details></section>`;
}
function eddOpenSrc(id) {
  const det = document.getElementById('edd-srcs'), li = document.getElementById('edd-s' + id);
  if (!det || !li) return;
  for (let p = det; p; p = p.parentElement ? p.parentElement.closest('details') : null) p.open = true;   // the list may sit inside the tab's folded footer
  li.scrollIntoView({ block: 'center', behavior: 'smooth' });
  li.classList.remove('edd-flash'); void li.offsetWidth; li.classList.add('edd-flash');
}

/* ═══════════════════ 1 · Summary ═══════════════════ */
function eddGuideTally(Q) {                       // the headline figures against the company's own guide: [the call, its chip colour, one line]
  const n = { beat: 0, inline: 0, miss: 0 };
  eddArr(Q.headline).forEach(h => { if (n[h.vs_guide] !== undefined) n[h.vs_guide]++; });
  const tot = n.beat + n.inline + n.miss;
  if (!tot) return ['no guide', 'chip-grey', 'no company range for these figures'];
  const v = [n.beat ? `${n.beat} beat` : '', n.inline ? `${n.inline} in line` : '', n.miss ? `${n.miss} missed` : ''].filter(Boolean).join(' · ');
  return [v, n.miss && !n.beat ? 'chip-red' : n.miss ? 'chip-amber' : n.beat ? 'chip-green' : 'chip-blue', `of the ${tot} figure${tot > 1 ? 's' : ''} it guided`];
}
/* the verdict as a picture (2026-11-28 (2)): the quarter, thesis and tone calls lit on their scales, the headline figures
   against the company's own guide as dots, the one-line read, the takeaways as numbered labels, what was stressed and
   avoided; every sentence a tap away. The call rows carry data-chip, .k and the lit .v for ig_company.js's thumbnail. */
const EDD_GR_ORD = [['poor', 'Poor'], ['weak', 'Weak'], ['mixed', 'Mixed'], ['solid', 'Solid'], ['strong', 'Strong']];
const EDD_TH_ORD = [['broken', 'Broken'], ['weakened', 'Weakened'], ['intact', 'Intact'], ['strengthened', 'Strengthened']];
const EDD_TN_ORD = [['defensive', 'Defensive'], ['cautious', 'Cautious'], ['steady', 'Steady'], ['confident', 'Confident'], ['upbeat', 'Upbeat']];
function eddVerdictHtml(Q) {
  const v = eddObj(Q.verdict), sh = EDD_SHIFT[v.tone_shift] || ['', ''], gt = eddGuideTally(Q);
  const gc = (EDD_GRADE[v.grade] || ['', 'chip-grey'])[1], tc = (EDD_THESIS[v.thesis] || ['', 'chip-grey'])[1], oc = EDD_TONE[v.tone] || 'chip-grey';
  const row = (k, pic, chip, txt, tip) => {
    const inner = `<span class="k">${k}</span>${pic}`, at = tip ? ` data-tip="${eddX(tip)}"` : '';
    return `<div class="edd-tap edd-crw" data-chip="${chip}">${txt ? eddTapBtn(inner, at) : `<div class="edd-th"${at}>${inner}</div>`}${eddXp(txt)}</div>`;
  };
  const guided = eddArr(Q.headline).filter(h => h.vs_guide === 'beat' || h.vs_guide === 'inline' || h.vs_guide === 'miss');
  const gpic = `<span class="edd-gd">${guided.map(h => `<i class="${h.vs_guide}" data-tip="${eddX(`${h.k}: ${h.vs_guide === 'inline' ? 'in line' : h.vs_guide === 'miss' ? 'missed' : 'beat'}${h.guide ? ' · guide ' + h.guide : ''}`)}"></i>`).join('')}<span class="v">${eddX(gt[0])}</span><span class="s">${eddX(gt[2])}</span></span>`;
  const take = eddArr(v.takeaways).map((x, i) => { const [ld, rest] = eddGist(x), short = ld && ld.split(/\s+/).length <= 11; return eddTap('edd-wy', `<span class="no">${i + 1}</span><span class="t">${short ? eddRich(ld) : eddLab(x, 9)[0]}</span>`, `<p>${eddRich(short ? rest : x)}</p>`); }).join('');
  const sa = (cls, k, t) => { if (!t) return ''; const [lb, all] = eddLab(t, 7); return `<div class="edd-tap edd-sa ${cls}">${eddTapBtn(`<span class="k">${k}</span><span class="t edd-1l">${lb}</span>`)}${eddXp(all ? `<p>${all}</p>` : '')}</div>`; };
  return `<section class="cv-card cv-verdict edd-verdict">
    <div class="edd-calls">
      ${row('Quarter', eddScale(EDD_GR_ORD, v.grade, k => eddTone((EDD_GRADE[k] || [])[1] || '')), gc, '', 'The quarter\'s quality overall, from the research: poor · weak · mixed · solid · strong')}
      ${row('Thesis', eddScale(EDD_TH_ORD, v.thesis, k => eddTone((EDD_THESIS[k] || [])[1] || '')), tc, eddPart('', v.thesis_why), 'Did the quarter strengthen, keep, weaken or break the reason to own the business? Tap for why')}
      ${row('Tone', eddScale(EDD_TN_ORD, v.tone, k => eddTone(EDD_TONE[k] || '')) + (sh[0] ? `<span class="edd-shf">${sh[0]} <span>${eddX(sh[1])}</span></span>` : ''), oc, eddPart('', v.tone_why), 'How management sounded on the call; the arrow compares it with the prior call. Tap for why')}
      ${row('Own guide', gpic, gt[1], '', 'Each dot is a headline figure against the range the company itself gave for this quarter: green beat · blue in line · red missed. The Street surprise is shown second, on the figures below')}
    </div>
    ${v.one ? `<div class="edd-tap edd-hl">${eddTapBtn(eddCl(eddRich(v.one), 2))}</div>` : ''}
    ${take ? `<div class="edd-sub">The takeaways <span class="muted">— tap one to read it</span></div><div class="edd-wys">${take}</div>` : ''}
    ${v.stressed || v.avoided ? `<div class="edd-sas">${sa('st', 'Stressed', v.stressed)}${sa('av', 'Avoided', v.avoided)}</div>` : ''}
  </section>`;
}
function eddTilesHtml(Q) {
  const tv = eddObj(Q.tv), fb = eddObj(tv.fin), est = eddObj(fb.est), hl = eddArr(tv.hl);
  let epsDone = false;
  // the Street revenue surprise is for TOTAL revenue only: the tile named plainly "Revenue" / "Net sales", else the
  // first GAAP revenue tile — never a segment line such as "AI Cloud revenue"
  const HL = eddArr(Q.headline);
  let revIdx = HL.findIndex(h => /^(total\s+|net\s+)?(revenues?|net sales|sales)$/i.test(String(h.k || '').trim()));
  if (revIdx < 0) revIdx = HL.findIndex(h => /revenue|net sales/i.test(h.k || '') && h.basis !== 'KPI');
  const tiles = HL.map((h, i) => {
    const m = hl.find(x => x.i === i);
    const vg = h.vs_guide && h.vs_guide !== 'none' ? `<span class="edd-vg ${h.vs_guide}" data-tip="${eddX('Against the company\'s own guide for this quarter' + (h.guide ? ': ' + h.guide : ''))}">${h.vs_guide === 'inline' ? 'in line' : h.vs_guide}${h.guide ? ` · guide ${eddX(h.guide)}` : ''}</span>` : `<span class="edd-vg none" data-tip="no company guide for this figure">no guide</span>`;
    let street = '';
    const isRev = i === revIdx, isEps = /\beps\b|earnings per share/i.test(h.k || '');
    if (isRev && eddFin(est.rev_surp) && h.basis !== 'KPI') street = est.rev_surp;
    if (isEps && !epsDone && eddFin(est.eps_surp)) { street = est.eps_surp; epsDone = true; }
    const st = street === '' ? '' : `<div class="edd-street" data-tip="TradingView's consensus surprise — shown second: the page judges the quarter against the company's own guide first">Street ${Math.abs(street) > 300 ? 'n/m' : eddPct(street)}</div>`;
    const tvm = m ? (m.ok ? `<span class="edd-tvok" data-tip="matches TradingView's reported figure for this quarter">✓ TV</span>` : `<span class="edd-tvno" data-tip="TradingView reports a different figure for this quarter (basis or restatement) — the company's figure is shown">TV ${m.k === 'eps' ? '$' + m.tv.toFixed(2) : eddVal(m.tv, h.unit)}</span>`) : '';
    const yq = [eddFin(h.yoy) ? `<span class="${eddUpDn(h.yoy)}">${eddPct(h.yoy)}</span> y/y` : '', eddFin(h.qoq) ? `<span class="${eddUpDn(h.qoq)}">${eddPct(h.qoq)}</span> q/q` : ''].filter(Boolean).join(' · ');
    return `<div class="cv-tile edd-tile"${h.note ? ` data-tip="${eddX(h.note)}"` : ''}><div class="k">${eddX(h.k)}<span class="edd-basis">${eddX(h.basis || '')}</span>${eddSrc(Q, h.src)}</div>
      <div class="v">${eddVal(h.v, h.unit)} ${tvm}</div><div class="s">${yq || '&nbsp;'}</div>${vg}${st}</div>`;
  }).join('');
  return tiles ? `<div class="cv-tiles edd-tiles">${tiles}</div>` : '';
}
function eddShownHtml(Q) {
  const hi = eddArr(Q.highlighted), dn = eddArr(Q.downplayed).slice().sort((a, b) => 'hml'.indexOf(a.sev) - 'hml'.indexOf(b.sev));
  if (!hi.length && !dn.length) return '';
  // a picture first (2026-11-28 (2)): shown against played down on one bar, the played-down items by severity and by how they
  // were hidden, then each item as a label with its evidence a tap away. ig_company.js reads each column's first <b>, the
  // played-down tell and its severity chip.
  const sv = s => (s === 'h' || s === 'm' || s === 'l' ? s : 'n'), src = x => (eddFin(x.src) || eddArr(x.src).length ? `<p>${eddSrc(Q, x.src)}</p>` : '');
  const L = hi.map(x => { const [lb, all] = eddLab(x.what, 9); return `<li class="edd-tap edd-sdr">${eddTapBtn(`<i class="edd-sd sh" aria-hidden="true"></i><b class="ld edd-cl" style="--cl:2">${lb}</b>`)}${eddXp((all ? `<p><b>${all}</b></p>` : '') + eddPart('', x.why) + src(x))}</li>`; }).join('');
  const R = dn.map(x => { const [lb, all] = eddLab(x.what, 9); return `<li class="edd-tap edd-sdr sev-${sv(x.sev)}">${eddTapBtn(`<i class="edd-sd ${sv(x.sev)}" aria-hidden="true"></i><b class="ld edd-cl" style="--cl:2">${lb}</b><span class="m"><span class="edd-tell">${eddX(EDD_TELL[x.tell] || x.tell || '')}</span>${eddSevChip(x.sev)}</span>`)}${eddXp((all ? `<p><b>${all}</b></p>` : '') + eddPart('Evidence', x.evidence) + src(x))}</li>`; }).join('');
  const n = { h: 0, m: 0, l: 0 }, tells = {};
  dn.forEach(x => { if (n[x.sev] !== undefined) n[x.sev]++; const k = EDD_TELL[x.tell] || x.tell; if (k) tells[k] = (tells[k] || 0) + 1; });
  const tl = Object.entries(tells).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([k, c]) => `<span class="edd-tell">${eddX(k)}${c > 1 ? ` <b>×${c}</b>` : ''}</span>`).join('');
  return `<section class="cv-card edd-shown"><div class="blg-head"><h3>Shown vs played down <span class="muted">— front and centre against buried, reframed, dropped or dodged · tap one</span></h3></div>
    ${eddBal([[hi.length, 'shown', 'sh'], [dn.length, 'played down', 'dn']], 'Shown against played down')}
    <div class="edd-sv"><div><h4>Shown <span class="muted">· ${hi.length}</span></h4><ul class="edd-sdl">${L || '<li class="muted">—</li>'}</ul></div>
      <div><div class="edd-dnh"><h4>Played down <span class="muted">· ${dn.length}</span></h4>${eddBal([[n.h, 'high', 'h'], [n.m, 'medium', 'm'], [n.l, 'low', 'l']], 'Played down by severity')}</div>
        ${tl ? `<div class="edd-tells"><span class="lab">How</span>${tl}</div>` : ''}<ul class="dn edd-sdl">${R || '<li class="muted">Nothing material found.</li>'}</ul></div></div></section>`;
}
function eddFlagMap(Q) {                           // id → {res: researched, comp: computed}
  const m = {};
  eddArr(Q.flags).forEach(f => { if (f && f.id) m[f.id] = Object.assign(m[f.id] || {}, { res: f }); });
  eddArr(eddObj(Q.tv).flags).forEach(f => { if (f && f.id) m[f.id] = Object.assign(m[f.id] || {}, { comp: f }); });
  return m;
}
function eddFlagsHtml(Q) {
  const m = eddFlagMap(Q), W = { r: 3, a: 2, g: 1, n: 0 };
  const cells = EDD_FLAGS.map(([id, lab, def]) => {
    const x = m[id] || {}, r = x.res && x.res.r, c = x.comp && x.comp.r;
    const tip = `${lab} — ${def}. ${x.res ? `Research: ${(EDD_FR[r] || ['—'])[0]}${x.res.note ? ' · ' + x.res.note : ''}.` : 'Not researched.'}${x.comp ? ` Computed from TradingView: ${(EDD_FR[c] || ['—'])[0]} · ${x.comp.note}.` : ''}`;
    const worst = (W[c] || 0) > (W[r] || 0) ? c : r;
    return `<button type="button" class="edd-fl${EDD.flag === id ? ' on' : ''}" data-edd-flag="${id}" data-tip="${eddX(tip)}" aria-label="${eddX(tip)}"><i class="d ${eddX(r || 'x')}"></i>${x.comp ? `<i class="d c ${eddX(c)}" title=""></i>` : ''}<span>${lab}</span><em class="${eddX(worst || '')}">${(EDD_FR[worst] || ['—'])[0]}</em></button>`;
  }).join('');
  const sel = EDD.flag && m[EDD.flag];
  const note = sel ? (() => {
    const f = EDD_FLAGS.find(x => x[0] === EDD.flag);
    return `<div class="edd-flnote"><b>${eddX(f ? f[1] : EDD.flag)}</b>${sel.res ? ` <span class="lab">research</span>${eddChip((EDD_FR[sel.res.r] || ['—'])[0], 'chip-grey')} ${eddX(sel.res.note || '')}${eddSrc(Q, sel.res.src)}` : ''}${sel.comp ? `<br><span class="lab">computed</span>${eddChip((EDD_FR[sel.comp.r] || ['—'])[0], 'chip-grey')} ${eddX(sel.comp.note || '')} <span class="muted">· TradingView</span>` : ''}</div>`;
  })() : '<div class="edd-flnote muted">Tap a test to read its evidence. A second, smaller dot is the same test computed from TradingView data.</div>';
  const n = { r: 0, a: 0, g: 0 };
  EDD_FLAGS.forEach(([id]) => { const x = m[id] || {}, r = x.res && x.res.r, c = x.comp && x.comp.r; const w = (W[c] || 0) > (W[r] || 0) ? c : r; if (n[w] !== undefined) n[w]++; });
  return `<section class="cv-card edd-flags"><div class="blg-head"><h3>Red-flag scorecard <span class="muted">— 12 forensic tests</span></h3><span class="edd-flsum"><span class="r">${n.r} red</span> · <span class="a">${n.a} watch</span> · <span class="g">${n.g} clean</span></span></div>
    <div class="edd-flgrid">${cells}</div>${note}</section>`;
}
const EDD_PSEV = [['h', 'High'], ['m', 'Medium'], ['l', 'Low']], EDD_PPROB = [['l', 'Low'], ['m', 'Medium'], ['h', 'High']];
function eddRiskMatrix(rs, live) {                 // the risks on a severity × probability grid, numbered as the list (live: a bubble opens its row)
  const cell = {}, W = { h: 3, m: 2, l: 1 };
  rs.forEach((r, i) => { const k = (r.sev || 'l') + (r.prob || 'l'); (cell[k] = cell[k] || []).push([i + 1, r]); });
  const dot = (n, r) => {
    const tip = eddX(`${n}. ${r.what || ''} · ${r.kind || ''} · trend ${r.trend || ''}`), ar = r.trend === 'up' ? '<i>▲</i>' : r.trend === 'down' ? '<i>▼</i>' : '';
    return live ? `<button type="button" class="edd-rdot" data-edd-rsel="${n}" data-tip="${tip}">${n}${ar}</button>` : `<span class="edd-rdot" data-tip="${tip}">${n}${ar}</span>`;
  };
  return `<div class="edd-rmx"><div class="ylab">severity</div><div class="grid">${EDD_PSEV.map(([s, sl]) => `<div class="rl">${sl}</div>${EDD_PPROB.map(([p]) => `<div class="c lv${W[s] * W[p]}">${eddArr(cell[s + p]).map(([n, r]) => dot(n, r)).join('')}</div>`).join('')}`).join('')}<div></div>${EDD_PPROB.map(([, pl]) => `<div class="cl">${pl}</div>`).join('')}</div><div class="xlab">probability</div></div>`;
}
function eddRiskRows(Q, rs) {                      // each risk as a label with its picture (number as on the matrix, kind, severity, probability, trend); evidence and mitigant on tap
  return `<div class="edd-rkl">${rs.map((r, i) => {
    const sv = r.sev === 'h' || r.sev === 'm' || r.sev === 'l' ? r.sev : 'n';
    const [lb, all] = eddLab(r.what, 9);
    return `<div class="edd-tap edd-rkr sev-${sv}" data-n="${i + 1}">${eddTapBtn(`<span class="edd-rno">${i + 1}</span><span class="t edd-cl" style="--cl:2">${lb}</span><span class="m">${r.kind ? `<span class="edd-kind">${eddX(r.kind)}</span>` : ''}${eddSevChip(r.sev, 'severity')}${eddMeter(r.prob, 'prob.', `How likely it is to play out: ${(EDD_SEV[r.prob] || ['—'])[0]}`)}${eddTrend(r.trend)}</span>`)}${eddXp((all ? `<p><b>${all}</b></p>` : '') + eddPart('Evidence', r.evidence) + eddPart('Mitigant', r.mitigant) + (eddFin(r.src) || eddArr(r.src).length ? `<p>${eddSrc(Q, r.src)}</p>` : ''))}</div>`;
  }).join('')}</div>`;
}
function eddRisksTopHtml(Q) {
  const all = eddArr(Q.risks), rs = all.slice(0, 3);
  if (!rs.length) return '';
  return `<section class="cv-card edd-rtop"><div class="blg-head"><h3>Top risks <span class="muted">— all on the grid, the top three below · tap one</span></h3><a href="#" data-edd-pg="risk" class="edd-more">all ${all.length} →</a></div>
    <div class="edd-rtg">${eddRiskMatrix(all, false)}${eddRiskRows(Q, rs)}</div></section>`;
}
function eddScenStripHtml(Q) {
  const sc = eddObj(Q.scenarios), cs = eddArr(sc.cases), now = eddObj(sc.now);
  if (!cs.length) return '';
  const vals = [now.v, ...cs.map(c => c.v)].filter(eddFin), mx = Math.max(...vals.map(Math.abs), 1);
  const row = (lab, v, cls, p, tip) => `<div class="edd-ss ${cls}"${tip ? ` data-tip="${eddX(tip)}"` : ''}><span class="k">${lab}</span><span class="b"><i style="width:${eddFin(v) ? Math.max(2, Math.abs(v) / mx * 100).toFixed(1) : 0}%"><em>${eddVal(v, sc.unit)}${eddFin(p) ? ` · ${Math.round(p * 100)}%` : ''}</em></i></span></div>`;
  const order = ['best', 'base', 'worst'];
  return `<section class="cv-card edd-sstrip"><div class="blg-head"><h3>Best · base · worst <span class="muted">— ${eddX(sc.metric || '')}${sc.horizon ? ', ' + eddX(sc.horizon) : ''}</span></h3><a href="#" data-edd-pg="risk" class="edd-more">the cases →</a></div>
    ${row(eddX(now.label || 'now'), now.v, 'now', null, `${now.label || 'Now'}: where it stands today, for comparison`)}
    ${order.map(k => cs.find(c => c.case === k)).filter(Boolean).map(c => row(c.case, c.v, c.case, c.p, (c.story || '') + (c.margin ? ' · margin: ' + c.margin : ''))).join('')}
    <p class="cv-note">Operating outcomes from the research, never stock prices; the percentage on each bar is the probability given to that case.</p></section>`;
}
function eddRxHtml(rx, compact) {
  rx = eddObj(rx);
  if (!eddFin(rx.d1)) return `<p class="cv-note">${rx.date ? 'The reaction day has no price bar on file yet.' : 'No reaction on file for this report.'}</p>`;
  const big = eddFin(rx.typ) && Math.abs(rx.d1) > rx.typ;
  const c = (lab, v, tip, extra) => `<span class="edd-rx${extra || ''}" data-tip="${eddX(tip)}"><span class="lab">${lab}</span><b class="${eddUpDn(v)}">${eddPct(v)}</b></span>`;
  const parts = [
    `<span class="edd-rx main" data-tip="${eddX(`Close before the report → close on the reaction day (${eddDate(rx.date)}). Typical = the median absolute day-1 move over the previous ${rx.typ_n || 0} reports.`)}"><span class="lab">Day 1</span><b class="${eddUpDn(rx.d1)}">${eddPct(rx.d1)}</b>${eddFin(rx.typ) ? `<span class="muted"> vs typical ±${rx.typ.toFixed(1)}%${rx.typ_n ? ` (${rx.typ_n})` : ''}</span>${big ? ' <span class="edd-big">bigger than usual</span>' : ''}` : ''}</span>`,
    c('Gap', rx.gap, 'Reaction-day open against the close before the report'),
    eddFin(rx.d5) ? c('5-day', rx.d5, 'Close before the report → close five sessions later (reaction day = day 1)') : `<span class="edd-rx" data-tip="fewer than five sessions since the report"><span class="lab">5-day</span><b class="muted">—</b></span>`,
    c('Since', rx.since, `Close before the report → latest close (${eddDate(rx.since_d)})`),
    eddFin(rx.vol_x) ? `<span class="edd-rx" data-tip="Reaction-day volume against the average of the 20 sessions before"><span class="lab">Volume</span><b>${rx.vol_x.toFixed(1)}×</b></span>` : '',
    eddFin(rx.spy) ? `<span class="edd-rx" data-tip="SPY the same day, for context"><span class="lab">SPY</span><b class="${eddUpDn(rx.spy)}">${eddPct(rx.spy)}</b></span>` : '',
  ];
  const now = eddFin(rx.since) ? rx.since : null, mx = Math.max(5, Math.abs(rx.d1), now != null ? Math.abs(now) : 0, eddFin(rx.typ) ? rx.typ * 1.5 : 0) * 1.1;
  const strip = compact ? '' : `<div class="edd-rxs"><span class="k">Day 1 → now</span>${eddStrip({ lo: -mx, hi: mx, bands: eddFin(rx.typ) ? [[-rx.typ, rx.typ, 'ty']] : [], ticks: [0], was: now != null ? rx.d1 : null, v: now != null ? now : rx.d1, dcls: eddUpDn(now != null ? now : rx.d1), tip: `○ day 1 ${eddPct(rx.d1)}${now != null ? ` → ● since the report ${eddPct(now)}` : ''}${eddFin(rx.typ) ? ` · shaded = its usual earnings move ±${rx.typ.toFixed(1)}%` : ''}` })}<span class="s">${eddFin(rx.typ) ? `shaded = its usual move ±${rx.typ.toFixed(1)}% · ` : ''}○ day 1 → ● since</span></div>`;   // 2026-11-28 (2)
  return `<div class="edd-rxrow${compact ? ' sm' : ''}">${parts.join('')}</div>${strip}${rx.basis && rx.basis !== 'ledger' ? `<p class="cv-note">Reaction day: ${eddX(rx.basis)}.</p>` : ''}`;
}
function eddWatchHtml(Q) {
  const w = eddArr(eddObj(Q.verdict).watch);
  if (!w.length) return '';
  return `<div class="edd-rail">${w.map(x => {      // dated checkpoints on a rail with a countdown (2026-11-28 (2)); why it matters on tap
    const [big, small] = eddDateBlock(x.when);
    const [lb, all] = eddLab(x.what, 8);
    return eddTap('edd-nxi', `<span class="dt"><b>${big}</b>${small ? `<span>${eddX(small)}</span>` : ''}</span>${eddCountdown(x.when)}<span class="e edd-cl" style="--cl:3">${lb}</span>`, (all ? `<p><b>${all}</b></p>` : '') + eddPart('', x.why));
  }).join('')}</div>`;
}
function eddSummaryHtml(S, P, Q) {
  const rx = eddObj(eddObj(Q.tv).rx);
  return [
    eddIntro('The quarter on one page: the verdict, the numbers against the company\'s own guide, what was shown and what was played down, the red flags, the top risks, the cases and how the stock reacted.',
      ['<b>Grade</b> — the quarter overall (strong · solid · mixed · weak · poor). <b>Thesis</b> — did the quarter strengthen, keep, weaken or break the reason to own the business. <b>Tone</b> — how management sounded, with the arrow against the prior call.',
        '<b>vs own guide</b> — beat / in line / miss against the range the company itself gave for this quarter. <b>Street</b> — TradingView\'s consensus surprise, shown small and second. <b>✓ TV</b> — the figure matches TradingView\'s reported number.',
        '<b>Played down</b> — what was buried in a footnote, redefined, dropped or dodged; the tag says how, the chip says how much it matters.',
        '<b>Red-flag scorecard</b> — 12 forensic tests (green clean · amber watch · red · grey not applicable); a small second dot is the same test computed from TradingView data.',
        '<b>Reaction</b> — day-1 move against the stock\'s typical earnings move (median of its previous reports), the gap at the open, the 5-day and since-report moves, volume against its 20-day average.']),
    eddVerdictHtml(Q), eddTilesHtml(Q), eddUni() ? eddFlagsLine(Q) : '', eddShownHtml(Q), eddUni() ? '' : eddFlagsHtml(Q),
    `<div class="edd-2col">${eddRisksTopHtml(Q)}${eddScenStripHtml(Q)}</div>`,
    `<div class="edd-2col"><section class="cv-card edd-rxcard"><div class="blg-head"><h3>Market reaction <span class="muted">— TradingView prices</span></h3></div>${eddRxHtml(rx)}</section>
      <section class="cv-card edd-watch"><div class="blg-head"><h3>Watch next <span class="muted">— tap one for why</span></h3></div>${eddWatchHtml(Q) || '<p class="cv-note">No dated checkpoints in the research.</p>'}</section></div>`,
  ].join('');
}

/* ═══════════════════ 2 · Numbers ═══════════════════ */
function eddFinSeries(fb, hiEnd) {                 // {ql, rev, gm, nm, yoy, cur, hi}
  if (!fb || !eddArr(fb.rev).length) return null;
  let hi = eddArr(fb.ql).length - 1;
  return { ql: eddArr(fb.ql), rev: eddArr(fb.rev), gm: eddArr(fb.gm), nm: eddArr(fb.nm), yoy: eddArr(fb.rev_yoy), cur: fb.cur, hi, end: hiEnd };
}
function eddFinFromShard(F) {                      // the same series straight from a fin shard row (light card)
  const q = F && F.q, ql = F && F.ql;
  if (!q || !Array.isArray(q.rev) || !Array.isArray(ql)) return null;
  const n = Math.min(12, q.rev.length, ql.length), rev = [], gm = [], nm = [], yoy = [], lab = [];
  for (let i = n - 1; i >= 0; i--) {
    const r = q.rev[i];
    lab.push(ql[i]); rev.push(eddFin(r) ? r : null);
    gm.push(eddFin(r) && r > 0 && eddFin(q.gp && q.gp[i]) ? q.gp[i] / r * 100 : null);
    nm.push(eddFin(r) && r > 0 && eddFin(q.ni && q.ni[i]) ? q.ni[i] / r * 100 : null);
    const p = q.rev[i + 4]; yoy.push(eddFin(r) && eddFin(p) && p > 0 ? (r / p - 1) * 100 : null);
  }
  return { ql: lab, rev, gm, nm, yoy, cur: F.cur, hi: lab.length - 1 };
}
function eddDrawRev(boxId, ser) {
  const box = document.getElementById(boxId);
  if (!box) return;
  if (!ser || ser.rev.filter(eddFin).length < 2) { box.innerHTML = '<p class="cv-note">No quarterly statement history on the Cockpit for this listing.</p>'; return; }
  const n = ser.rev.length, W = Math.max(280, box.clientWidth || 600), H = 220, ml = 46, mr = 40, mt = 24, mb = 24, f1 = v => v.toFixed(1);
  const rmax = Math.max(...ser.rev.filter(eddFin), 1);
  const mv = ser.gm.concat(ser.nm).filter(eddFin).map(v => Math.max(-100, Math.min(100, v)));
  let lo = Math.min(0, ...mv), hi = Math.max(10, ...mv);
  lo = Math.floor(lo / 10) * 10; hi = Math.ceil(hi / 10) * 10;
  const pw = (W - ml - mr) / n, bw = Math.min(46, pw * 0.64), xc = i => ml + pw * (i + 0.5);
  const yr = v => mt + (1 - v / rmax) * (H - mt - mb), ym = v => mt + (hi - Math.max(lo, Math.min(hi, v))) / (hi - lo) * (H - mt - mb);
  let g = '';
  for (const t of [0, 0.5, 1]) g += `<line x1="${ml}" x2="${W - mr}" y1="${f1(yr(rmax * t))}" y2="${f1(yr(rmax * t))}" class="grid"/><text x="${ml - 4}" y="${f1(yr(rmax * t) + 3)}" class="ax" text-anchor="end">${eddMoney(rmax * t, ser.cur)}</text>`;
  for (const v of [lo, (lo + hi) / 2, hi]) g += `<text x="${W - mr + 4}" y="${f1(ym(v) + 3)}" class="ax">${Math.round(v)}%</text>`;
  if (lo < 0) g += `<line x1="${ml}" x2="${W - mr}" y1="${f1(ym(0))}" y2="${f1(ym(0))}" class="zero"/>`;
  const every = pw < 30 ? 2 : 1;
  ser.rev.forEach((r, i) => {
    if (!eddFin(r) || r <= 0) return;
    const x = xc(i) - bw / 2, y = yr(r), cls = i === ser.hi ? 'bar hi' : 'bar';
    g += `<rect x="${f1(x)}" y="${f1(y)}" width="${f1(bw)}" height="${f1(H - mb - y)}" class="${cls}" data-tip="${eddX(`${ser.ql[i]} · revenue ${eddMoney(r, ser.cur)}${eddFin(ser.yoy[i]) ? ' · ' + eddPct(ser.yoy[i]) + ' y/y' : ''}${eddFin(ser.gm[i]) ? ' · gross margin ' + ser.gm[i].toFixed(1) + '%' : ''}${eddFin(ser.nm[i]) ? ' · net margin ' + ser.nm[i].toFixed(1) + '%' : ''}`)}"/>`;
    if (eddFin(ser.yoy[i]) && (i % every === (n - 1) % every)) g += `<text x="${f1(xc(i))}" y="${f1(y - 4)}" class="yoy ${eddUpDn(ser.yoy[i])}" text-anchor="middle">${eddMinus((ser.yoy[i] > 0 ? '+' : '') + Math.round(ser.yoy[i]) + '%')}</text>`;
    if (bw >= 34 && H - mb - y > 26) g += `<text x="${f1(xc(i))}" y="${f1(H - mb - 6)}" class="bv${i === ser.hi ? ' hi' : ''}" text-anchor="middle">${eddMoney(r, ser.cur).replace(/\.\d(?=[BMT])/, m => (r >= 1e10 ? '' : m))}</text>`;
  });
  const line = (k, cls) => { const pts = ser[k].map((v, i) => (eddFin(v) ? `${f1(xc(i))},${f1(ym(v))}` : null)).filter(Boolean); return pts.length > 1 ? `<polyline points="${pts.join(' ')}" class="${cls}"/>` : ''; };
  g += line('gm', 'ln gm') + line('nm', 'ln nm');
  const lastI = k => { for (let i = n - 1; i >= 0; i--) if (eddFin(ser[k][i])) return i; return -1; };
  const gi = lastI('gm'), ni = lastI('nm');
  if (gi >= 0) g += `<circle cx="${f1(xc(gi))}" cy="${f1(ym(ser.gm[gi]))}" r="3" class="dt gm"/>`;
  if (ni >= 0) g += `<circle cx="${f1(xc(ni))}" cy="${f1(ym(ser.nm[ni]))}" r="3" class="dt nm"/>`;
  ser.ql.forEach((l, i) => { if (i % every === (n - 1) % every) g += `<text x="${f1(xc(i))}" y="${H - 8}" class="ax" text-anchor="middle">${eddX(l)}</text>`; });
  box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="Revenue and margins by quarter">${g}</svg>
    <div class="edd-legend"><span><i class="sw bar"></i>revenue (y/y % above each bar)</span><span><i class="sw gm"></i>gross margin ${gi >= 0 ? eddPct(ser.gm[gi], 1, false) : ''}</span><span><i class="sw nm"></i>net margin ${ni >= 0 ? eddPct(ser.nm[ni], 1, false) : ''}</span><span class="muted">quarterly, TradingView${lo <= -100 || hi >= 100 ? ' · margins clipped at ±100%' : ''}</span></div>`;
}
const EDD_SEGC = ['var(--accent)', 'var(--cvc-orange, #d9701a)', 'var(--cvc-violet, #6d4fe0)', 'var(--cvc-dim, #8a94a1)', 'color-mix(in srgb, var(--accent) 45%, var(--panel))', 'color-mix(in srgb, var(--cvc-orange, #d9701a) 45%, var(--panel))', 'color-mix(in srgb, var(--cvc-violet, #6d4fe0) 45%, var(--panel))'];
function eddSegHtml(Q) {
  const sg = eddObj(Q.segments), rows = eddArr(sg.rows), per = eddArr(sg.periods);
  if (!rows.length || !per.length) return '';
  const tot = per.map((_, j) => rows.reduce((a, r) => a + (eddFin(eddArr(r.vals)[j]) ? r.vals[j] : 0), 0));
  const share = (r, j) => (tot[j] > 0 && eddFin(eddArr(r.vals)[j]) ? r.vals[j] / tot[j] * 100 : null);
  const last = per.length - 1;
  const mix = rows.map((r, i) => `<tr><td><i class="sw" style="background:${EDD_SEGC[i % EDD_SEGC.length]}"></i>${eddX(r.name)}</td>${per.map((_, j) => `<td class="num">${eddVal(eddArr(r.vals)[j], sg.unit)}</td>`).join('')}<td class="num">${eddFin(share(r, 0)) ? Math.round(share(r, 0)) + '%' : '—'} → <b>${eddFin(share(r, last)) ? Math.round(share(r, last)) + '%' : '—'}</b></td><td class="muted">${eddX(r.note || '')}${eddFin(r.op_margin) ? ` · op. margin ${r.op_margin}%` : ''}</td></tr>`).join('');
  return `<section class="cv-card edd-seg"><div class="blg-head"><h3>Segments <span class="muted">— ${eddX(sg.unit || '')} by period, as disclosed</span>${eddSrc(Q, sg.src)}</h3></div>
    <div class="edd-segchart" id="edd-segchart"></div>
    ${sg.note ? `<p class="edd-mix"><span class="lab">Mix shift</span>${eddX(sg.note)}</p>` : ''}
    <div class="blg-scroll"><table class="edd-tbl"><thead><tr><th>Segment</th>${per.map(p => `<th class="num">${eddX(p)}</th>`).join('')}<th class="num">Share</th><th></th></tr></thead><tbody>${mix}</tbody></table></div></section>`;
}
function eddDrawSeg() {
  const box = document.getElementById('edd-segchart'), Q = eddQ();
  if (!box || !Q) return;
  const sg = eddObj(Q.segments), rows = eddArr(sg.rows), per = eddArr(sg.periods);
  const W = Math.max(260, box.clientWidth || 500), H = 190, ml = 8, mr = 8, mt = 18, mb = 22, f1 = v => v.toFixed(1);
  const tot = per.map((_, j) => rows.reduce((a, r) => a + Math.max(0, eddFin(eddArr(r.vals)[j]) ? r.vals[j] : 0), 0));
  const mx = Math.max(...tot, 1), pw = (W - ml - mr) / per.length, bw = Math.min(90, pw * 0.6);
  let g = '';
  per.forEach((p, j) => {
    let y = H - mb;
    const x = ml + pw * (j + 0.5) - bw / 2;
    rows.forEach((r, i) => {
      const v = eddArr(r.vals)[j];
      if (!eddFin(v) || v <= 0) return;
      const h = v / mx * (H - mt - mb);
      y -= h;
      g += `<rect x="${f1(x)}" y="${f1(y)}" width="${f1(bw)}" height="${f1(h)}" style="fill:${EDD_SEGC[i % EDD_SEGC.length]}" class="seg" data-tip="${eddX(`${p} · ${r.name} ${eddVal(v, sg.unit)} (${Math.round(v / tot[j] * 100)}%)`)}"/>`;
      if (h >= 15 && bw >= 40) g += `<text x="${f1(x + bw / 2)}" y="${f1(y + h / 2 + 3.5)}" class="sv${i % EDD_SEGC.length >= 4 ? ' lt' : ''}" text-anchor="middle">${eddVal(v, sg.unit)}</text>`;
    });
    g += `<text x="${f1(x + bw / 2)}" y="${f1(y - 4)}" class="tot" text-anchor="middle">${eddVal(tot[j], sg.unit)}</text><text x="${f1(x + bw / 2)}" y="${H - 7}" class="ax" text-anchor="middle">${eddX(p)}</text>`;
  });
  box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="Revenue by segment">${g}</svg>`;
}
function eddSpark(vals, target) {
  const pts = vals.filter(p => eddFin(p.v));
  if (pts.length < 1) return '';
  const W = 132, H = 34, all = pts.map(p => p.v).concat(target && eddFin(target.v) ? [target.v] : []);
  let lo = Math.min(...all), hi = Math.max(...all); if (hi === lo) { hi += 1; lo -= 1; }
  const x = i => 4 + (pts.length === 1 ? (W - 8) / 2 : i / (pts.length - 1) * (W - 8)), y = v => 4 + (hi - v) / (hi - lo) * (H - 8);
  let g = '';
  if (target && eddFin(target.v)) g += `<line x1="2" x2="${W - 2}" y1="${y(target.v).toFixed(1)}" y2="${y(target.v).toFixed(1)}" class="tg"/>`;
  if (pts.length > 1) g += `<polyline points="${pts.map((p, i) => `${x(i).toFixed(1)},${y(p.v).toFixed(1)}`).join(' ')}" class="ln"/>`;
  g += `<circle cx="${x(pts.length - 1).toFixed(1)}" cy="${y(pts[pts.length - 1].v).toFixed(1)}" r="2.6" class="dt"/>`;
  return `<svg class="edd-spark" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" aria-hidden="true">${g}</svg>`;
}
function eddKpisHtml(Q) {
  const ks = eddArr(Q.kpis);
  if (!ks.length) return '';
  const badge = { new: ['new', 'chip-blue'], redefined: ['redefined', 'chip-amber'], dropped: ['dropped', 'chip-red'] };
  const cards = ks.map(k => {
    const vals = eddArr(k.vals), last = vals[vals.length - 1] || {}, prev = vals[vals.length - 2];
    const ch = eddFin(last.v) && prev && eddFin(prev.v) && prev.v !== 0 ? (last.v / prev.v - 1) * 100 : null;
    const b = badge[k.change];
    const t = eddObj(k.target);
    return `<article class="edd-kpi${k.change === 'dropped' ? ' dropped' : ''}"><header><b>${eddX(k.k)}</b>${b ? eddChip(b[0], b[1], k.change_note || '') : ''}${eddSrc(Q, k.src)}</header>
      <div class="edd-kv"><span class="v">${eddVal(last.v, k.unit)}</span><span class="muted">${eddX(last.p || '')}${eddFin(ch) ? ` · <span class="${eddUpDn(ch)}">${eddPct(ch)}</span> vs ${eddX(prev.p)}` : ''}</span>${eddSpark(vals, t)}</div>
      ${eddFin(t.v) ? `<div class="edd-kt"><span class="sw tg"></span>target ${eddVal(t.v, k.unit)}${t.by ? ' by ' + eddWhen(t.by) : ''}${t.label ? ` <span class="muted">· ${eddX(t.label)}</span>` : ''}</div>` : ''}
      ${k.change_note && k.change !== 'same' ? `<p class="edd-kn">${eddRich(k.change_note)}</p>` : ''}${k.def ? eddTap('edd-kdf', '<span class="t">How it is defined</span>', eddPart('', k.def)) : ''}</article>`;
  }).join('');
  return `<section class="cv-card edd-kpis"><div class="blg-head"><h3>The company's own KPIs <span class="muted">— as it defines them; dashed orange = its stated target</span></h3></div><div class="edd-kgrid">${cards}</div></section>`;
}
function eddRangeBar(it) {
  const pl = it.prior_lo, ph = it.prior_hi, nl = it.new_lo, nh = it.new_hi;
  const nums = [pl, ph, nl, nh].filter(eddFin);
  if (!eddFin(nl) && !eddFin(nh)) return '';
  const lo = Math.min(...nums), hi = Math.max(...nums), pad = (hi - lo) * 0.12 || Math.abs(hi) * 0.05 || 1, a = lo - pad, b = hi + pad;
  const W = 160, x = v => 4 + (v - a) / (b - a) * (W - 8), f1 = v => v.toFixed(1);
  const band = (l, h, cls) => (eddFin(l) || eddFin(h) ? `<rect x="${f1(x(eddFin(l) ? l : h))}" y="${cls === 'pr' ? 4 : 11}" width="${f1(Math.max(2.5, x(eddFin(h) ? h : l) - x(eddFin(l) ? l : h)))}" height="6" rx="2" class="${cls}"/>` : '');
  const mid = (l, h) => (eddFin(l) && eddFin(h) ? (l + h) / 2 : eddFin(l) ? l : h);
  const m0 = eddFin(pl) || eddFin(ph) ? mid(pl, ph) : null, m1 = mid(nl, nh);
  const mv = eddFin(m0) && eddFin(m1) && m0 !== 0 ? (m1 / m0 - 1) * 100 : null;
  return `<span class="edd-rb" data-tip="${eddX(`prior ${it.prior || '—'} → new ${it.new || '—'}${eddFin(mv) ? ' · midpoint ' + eddPct(mv) : ''}`)}"><svg viewBox="0 0 ${W} 22" width="${W}" height="22" aria-hidden="true">${band(pl, ph, 'pr')}${band(nl, nh, 'nw')}${eddFin(m0) && eddFin(m1) ? `<line x1="${f1(x(m0))}" x2="${f1(x(m1))}" y1="19.5" y2="19.5" class="mv"/><circle cx="${f1(x(m1))}" cy="19.5" r="2" class="mvd"/>` : ''}</svg>${eddFin(mv) ? `<em class="${eddUpDn(mv)}">${eddPct(mv)}</em>` : ''}</span>`;
}
function eddGuideHtml(Q) {
  const gd = eddObj(Q.guidance), items = eddArr(gd.items), rec = eddArr(gd.record);
  if (!items.length && !gd.gist && !rec.length) return '';
  const rows = items.map(it => { const d = EDD_DIR[it.dir] || [it.dir || '—', 'chip-grey']; return `<tr><td><b>${eddX(it.metric)}</b><div class="muted">${eddX(it.period || '')}</div></td><td class="muted">${eddX(it.prior || '—')}</td><td>${eddX(it.new || '—')}</td><td>${eddRangeBar(it)}</td><td>${eddChip(d[0], d[1])}</td><td class="muted">${eddX(it.note || '')}${eddSrc(Q, it.src)}</td></tr>`; }).join('');
  const dots = rec.map(r => `<span class="edd-gr ${eddX(r.res || '')}" data-tip="${eddX(`${r.p}: guide midpoint ${eddVal(r.guide_mid, r.unit)} → actual ${eddVal(r.actual, r.unit)} · ${r.res || ''}`)}"><i></i>${eddX(r.p || '')}<em>${eddFin(r.guide_mid) && eddFin(r.actual) && r.guide_mid ? eddPct((r.actual / r.guide_mid - 1) * 100) : ''}</em></span>`).join('');
  return `<section class="cv-card edd-guide"><div class="blg-head"><h3>Guidance <span class="muted">— prior → new, as the company gave it</span></h3></div>
    ${gd.gist ? `<p class="edd-gist">${eddRich(gd.gist)}</p>` : ''}
    ${rows ? `<div class="blg-scroll"><table class="edd-tbl edd-gt"><thead><tr><th>What</th><th>Prior</th><th>New</th><th>Range <span class="muted">grey prior · blue new · line = midpoint move</span></th><th>Move</th><th>Note</th></tr></thead><tbody>${rows}</tbody></table></div>` : ''}
    ${dots ? `<div class="edd-grec"><span class="lab">Revenue guide record</span>${dots}</div>` : ''}
    ${gd.style ? `<p class="cv-note"><span class="lab">How they guide</span>${eddX(gd.style)}</p>` : ''}
    ${gd.style_change ? `<p class="edd-tellline"><span class="lab">Change in how they guide</span>${eddRich(gd.style_change)}</p>` : ''}</section>`;
}
function eddBridgeHtml(Q) {
  const br = eddObj(Q.bridge);
  if (!eddFin(br.gaap) || !eddFin(br.adj)) return '';
  const items = eddArr(br.items).filter(i => eddFin(i.v));
  const sum = items.reduce((a, i) => a + i.v, 0), resid = br.adj - br.gaap - sum;
  const steps = items.slice();
  if (Math.abs(resid) > Math.max(0.5, Math.abs(br.adj - br.gaap) * 0.02)) steps.push({ k: 'Other items (not itemised)', v: resid, other: true });
  let run = br.gaap;
  const bars = [{ k: br.gaap_k || 'GAAP', a: 0, b: br.gaap, cls: 'end' }];
  steps.forEach(s => { bars.push({ k: s.k, a: run, b: run + s.v, cls: s.v >= 0 ? 'add' : 'sub', v: s.v, other: s.other }); run += s.v; });
  bars.push({ k: br.measure || 'Adjusted', a: 0, b: br.adj, cls: 'end adj' });
  const lo = Math.min(0, ...bars.flatMap(x => [x.a, x.b])), hi = Math.max(0, ...bars.flatMap(x => [x.a, x.b])), span = hi - lo || 1;
  const pc = v => ((v - lo) / span * 100).toFixed(2);
  const gapPct = br.gaap !== 0 ? Math.abs((br.adj - br.gaap) / br.gaap) * 100 : null;
  return `<section class="cv-card edd-bridge"><div class="blg-head"><h3>GAAP → ${eddX(br.measure || 'adjusted')} <span class="muted">— what the adjusted number adds back</span>${eddSrc(Q, br.src)}</h3></div>
    <div class="edd-wf">${bars.map(x => {
      const l = Math.min(x.a, x.b), r = Math.max(x.a, x.b);
      return `<div class="edd-wfr ${x.cls}${x.other ? ' oth' : ''}"><span class="k">${eddX(x.k)}</span><span class="t"><i class="z" style="left:${pc(0)}%"></i><i class="b" style="left:${pc(l)}%;width:${Math.max(0.6, (r - l) / span * 100).toFixed(2)}%"></i><em style="left:${pc(r)}%">${x.cls.startsWith('end') ? eddVal(x.b, br.unit) : (x.v >= 0 ? '+' : '') + eddVal(x.v, br.unit)}</em></span></div>`;
    }).join('')}</div>
    <p class="cv-note">${eddFin(gapPct) && br.gaap > 0 ? `Adjusted is ${gapPct.toFixed(0)}% ${br.adj > br.gaap ? 'above' : 'below'} GAAP. ` : br.gaap <= 0 && br.adj > 0 ? 'A GAAP loss becomes an adjusted profit. ' : ''}${eddRich(br.read || '')}</p></section>`;
}
function eddQualityHtml(Q) {
  const tv = eddObj(Q.tv), fb = eddObj(tv.fin), qv = eddObj(tv.q);
  const parts = [];
  if (eddFin(fb.ttm_fcf) && eddFin(fb.ttm_ni)) {
    const mx = Math.max(Math.abs(fb.ttm_fcf), Math.abs(fb.ttm_ni), 1);
    const row = (lab, v) => `<div class="edd-cb"><span class="k">${lab}</span><span class="t"><i class="z"></i><i class="b ${v < 0 ? 'neg' : ''}" style="${v < 0 ? `right:50%;width:${(Math.abs(v) / mx * 50).toFixed(1)}%` : `left:50%;width:${(v / mx * 50).toFixed(1)}%`}"></i><em class="${v < 0 ? 'l' : 'r'}">${eddMoney(v, fb.cur)}</em></span></div>`;
    parts.push(`<div class="edd-qp"><div class="lab">Cash vs profit · last 4 quarters</div>${row('Free cash flow', fb.ttm_fcf)}${row('Net income', fb.ttm_ni)}
      <p class="muted">${fb.ttm_ni > 0 ? `Free cash flow is ${fb.fcf_ni.toFixed(2)}× net income${fb.fcf_ni < 0.5 ? ' — profit the cash flow does not yet confirm' : ''}.` : 'Loss-making over the last four quarters; the ratio is not meaningful.'}</p></div>`);
  }
  const pr = (lab, v, p, unit, tip) => (eddFin(v) ? `<div class="edd-pr" data-tip="${eddX(tip)}"><span class="k">${lab}</span><b>${unit === 'd' ? Math.round(v) + ' days' : v.toFixed(1) + '%'}</b>${eddFin(p) ? `${eddBar(p, 100, p <= 10 ? 'bad' : p >= 70 ? 'good' : '')}<span class="muted">better than ${Math.round(p)}% of its sector</span>` : '<span class="muted">no sector rank</span>'}</div>` : '');
  const qrows = [pr('Accruals', qv.accruals, qv.accruals_p, '%', 'Net income minus operating cash flow, as % of total assets — positive means profit not yet backed by cash (Sloan). TradingView, ◆ Capital face.'),
    pr('Receivable days', qv.dso, qv.dso_p, 'd', 'Days of sales not yet collected (DSO). Rising faster than revenue can mean sales pulled forward.'),
    pr('Inventory days', qv.dio, qv.dio_p, 'd', 'Days of inventory on hand (DIO). A build-up ahead of demand is an early warning.'),
    pr('Capex / revenue', qv.capex_int, qv.capex_int_p, '%', 'Capital spending as a share of revenue (trailing).')].join('');
  const debt = eddFin(qv.debt_raised_pct) ? `<div class="edd-pr" data-tip="Debt now minus debt four quarters ago, as % of market cap"><span class="k">Net new debt</span><b>${eddPct(qv.debt_raised_pct)}</b><span class="muted">of market cap, last 4 quarters</span></div>` : '';
  if (qrows || debt) parts.push(`<div class="edd-qp"><div class="lab">Quality ranks · within its sector and market (100 = best)</div>${qrows}${debt}</div>`);
  const sh = eddArr(fb.sh).map((v, i) => ({ p: eddArr(fb.ql)[i], v })), shy = eddArr(fb.sh_yoy).filter(eddFin);
  if (sh.filter(x => eddFin(x.v)).length >= 3) {
    const last = shy[shy.length - 1];
    parts.push(`<div class="edd-qp"><div class="lab">Implied share count · net income ÷ EPS</div><div class="edd-kv">${eddSpark(sh, null)}<span>${eddFin(last) ? `<b class="${last > 5 ? 'dn' : ''}">${eddPct(last)}</b> year on year` : ''}</span></div><p class="muted">Rising count = dilution from stock pay, converts or share sales.</p></div>`);
  }
  if (!parts.length) return '';
  return `<section class="cv-card edd-quality"><div class="blg-head"><h3>Quality of earnings <span class="muted">— computed from TradingView, not from the research</span></h3></div><div class="edd-qgrid">${parts.join('')}</div></section>`;
}
function eddBacklogHtml(Q) {
  const b = eddObj(Q.backlog);
  if (!eddFin(b.v)) return '';
  const ch = eddFin(b.prior) && b.prior ? (b.v / b.prior - 1) * 100 : null;
  return `<section class="cv-card edd-backlog"><div class="blg-head"><h3>Backlog <span class="muted">— ${eddX(b.k || 'contracted, not yet recognised')}</span>${eddSrc(Q, b.src)}</h3></div>
    <div class="edd-blg"><div><div class="big">${eddVal(b.v, b.unit)}</div><div class="muted">${eddFin(b.prior) ? `from ${eddVal(b.prior, b.unit)} last quarter${eddFin(ch) ? ` · <span class="${eddUpDn(ch)}">${eddPct(ch)}</span>` : ''}` : ''}${eddFin(b.yoy) ? ` · ${eddPct(b.yoy)} y/y` : ''}</div></div>
    ${eddFin(b.within_12m) ? `<div class="edd-b12"><span class="lab">Within 12 months</span>${eddBar(b.within_12m, 1)}<b>${Math.round(b.within_12m * 100)}%</b></div>` : ''}</div>
    ${b.concentration ? `<p><span class="lab">Concentration</span>${eddRich(b.concentration)}</p>` : ''}${b.read ? `<p class="muted">${eddRich(b.read)}</p>` : ''}</section>`;
}
function eddNumbersHtml(S, P, Q) {
  if (eddUni()) {                                  // one tab: the 12-quarter chart is on the Summary, guidance on Guidance, quality on Quality tests, backlog on Targets
    return [
      eddIntro('What the company disclosed beyond the statements: its segments, the KPIs it chooses to report, and what its adjusted profit adds back.',
        ['<b>KPIs</b> are the company\'s own operating measures; a <b>new</b>, <b>redefined</b> or <b>dropped</b> badge marks a change from last quarter — a classic place to hide a weakening trend. The dashed orange line is its stated target.',
          '<b>GAAP → adjusted</b>: each step is an item added back; a gap that keeps widening, or "one-time" items that recur, flatter the adjusted number.']),
      eddSegHtml(Q), eddKpisHtml(Q), eddBridgeHtml(Q),
    ].join('');
  }
  return [
    eddIntro('The numbers behind the story: TradingView\'s revenue and margins over 12 quarters, then the company\'s own disclosures — segments, KPIs, guidance, the adjusted-profit bridge — and our quality-of-earnings checks.',
      ['Bars = quarterly revenue with the year-on-year change above each; orange = gross margin, violet = net margin (right axis). The highlighted bar is the quarter of this deep dive.',
        '<b>KPIs</b> are the company\'s own operating measures; a <b>new</b>, <b>redefined</b> or <b>dropped</b> badge marks a change from last quarter — a classic place to hide a weakening trend.',
        '<b>Guidance</b>: grey = the prior range, blue = the new one, the line under them = how far the midpoint moved. The guide record shows how the company did against its own revenue guide, quarter by quarter.',
        '<b>GAAP → adjusted</b>: each step is an item added back; a gap that keeps widening, or "one-time" items that recur, flatter the adjusted number.',
        '<b>Quality ranks</b> are within the company\'s sector and market, 100 = best (low accruals, low receivable and inventory days, low capex intensity).']),
    `<section class="cv-card edd-rev"><div class="blg-head"><h3>Revenue &amp; margins <span class="muted">— 12 quarters, TradingView</span></h3></div><div class="edd-revchart" id="edd-revchart"></div></section>`,
    eddSegHtml(Q), eddKpisHtml(Q), eddGuideHtml(Q), `<div class="edd-2col">${eddBridgeHtml(Q)}${eddBacklogHtml(Q)}</div>`, eddQualityHtml(Q),
  ].join('');
}

/* ═══════════════════ 3 · Management ═══════════════════ */
function eddSpk(Q) { const m = {}; eddArr(Q.speakers).forEach(s => { if (s && s.id) m[s.id] = s; }); return m; }
function eddQuotesHtml(Q) {
  const sp = eddSpk(Q), mf = EDD.mf;
  const qs = eddArr(Q.said).filter(q => (!mf.topic || q.topic === mf.topic) && (!mf.signal || q.signal === mf.signal));
  const cards = qs.map(q => {
    const s = sp[q.who] || { name: q.who };
    return `<blockquote class="edd-q edd-tap sig-${eddX(q.signal || 'neutral')}">${(([lb, all]) => eddTapBtn(`<span class="qt edd-cl" style="--cl:2">“${lb}”</span>`) + eddXp((all ? `<p>“${all}”</p>` : '') + eddPart('Why it matters', q.why)))(eddLab(q.q, 9))}
      <footer><b>${eddX(s.name || '')}</b>${s.role ? ` · ${eddX(s.role)}` : ''}${s.firm ? ` · ${eddX(s.firm)}` : ''} <span class="edd-part">${eddX(EDD_PART[q.part] || q.part || '')}</span> ${eddChip(eddX(EDD_TOPIC[q.topic] || q.topic || ''), 'chip-grey')}<span class="edd-sig ${eddX(q.signal || '')}">${eddX(q.signal || '')}</span>${eddSrc(Q, q.src)}</footer></blockquote>`;
  }).join('');
  return cards || '<p class="cv-note">No quote matches these filters — click a lit chip to clear it.</p>';
}
function eddMgmtHtml(S, P, Q) {
  const sp = eddArr(Q.speakers), said = eddArr(Q.said), mf = EDD.mf;
  const strip = ['mgmt', 'analyst'].map(side => sp.filter(s => s.side === side).map(s => `<span class="edd-spk ${side}"><b>${eddX(s.name)}</b> <span class="muted">${eddX(side === 'analyst' ? (s.firm || s.role || '') : (s.role || ''))}</span></span>`).join('')).filter(Boolean);
  const topics = [...new Set(said.map(q => q.topic).filter(Boolean))], sigs = ['bullish', 'neutral', 'cautious', 'bearish'].filter(s => said.some(q => q.signal === s));
  const fchips = `<div class="edd-fchips"><span class="lab">Topic</span>${topics.map(t => `<button type="button" class="edd-fc${mf.topic === t ? ' on' : ''}" data-edd-mf="topic" data-v="${eddX(t)}">${eddX(EDD_TOPIC[t] || t)} <i>${said.filter(q => q.topic === t).length}</i></button>`).join('')}
    <span class="lab">Signal</span>${sigs.map(t => `<button type="button" class="edd-fc sig-${t}${mf.signal === t ? ' on' : ''}" data-edd-mf="signal" data-v="${t}">${t} <i>${said.filter(q => q.signal === t).length}</i></button>`).join('')}</div>`;
  const tp = eddArr(Q.topics), tmx = Math.max(0.01, ...tp.flatMap(t => [t.prep, t.qa]).filter(eddFin));
  const air = tp.length ? `<section class="cv-card edd-air"><div class="blg-head"><h3>Where the airtime went <span class="muted">— what they talked about vs what analysts asked</span></h3><span class="edd-legend"><span><i class="sw prep"></i>prepared remarks</span><span><i class="sw qa"></i>analyst Q&amp;A</span></span></div>
    ${tp.map(t => `<div class="edd-air-r"><span class="k">${eddX(t.t)} <i class="edd-tone ${eddX(t.tone || '')}" data-tip="tone: ${eddX(t.tone === 'pos' ? 'positive' : t.tone === 'neg' ? 'negative' : 'mixed')}"></i></span><span class="bars"><span class="b prep"><i style="width:${eddFin(t.prep) ? (t.prep / tmx * 100).toFixed(1) : 0}%"></i><em>${eddFin(t.prep) ? Math.round(t.prep * 100) + '%' : '—'}</em></span><span class="b qa"><i style="width:${eddFin(t.qa) ? (t.qa / tmx * 100).toFixed(1) : 0}%"></i><em>${eddFin(t.qa) ? Math.round(t.qa * 100) + '%' : '—'}</em></span></span></div>`).join('')}
    <p class="cv-note">Shares of each part of the call (research estimates). A topic analysts pressed on far more than management raised it is worth reading in the Q&amp;A below.</p></section>` : '';
  const qs = eddObj(Q.qa_stats), parts = [['direct', 'direct'], ['partial', 'partial'], ['deflected', 'deflected'], ['refused', 'refused']].filter(([k]) => eddFin(qs[k]) && qs[k] > 0);
  const tot = parts.reduce((a, [k]) => a + qs[k], 0) || 1;
  const stat = parts.length ? `<div class="edd-qs">${parts.map(([k, lab]) => `<span class="${k}" style="flex:${qs[k]}" data-tip="${eddX(`${qs[k]} of ${eddFin(qs.asked) ? qs.asked : tot} questions answered ${lab}`)}">${lab} ${qs[k]}</span>`).join('')}</div>${qs.note ? `<p class="cv-note">${eddX(qs.note)}</p>` : ''}` : '';
  const spk = eddSpk(Q);
  // the analyst Q&A as rows (2026-11-28 (2)): who asked, the question, topic and answer quality; the answer and what went unanswered on tap
  const qrows = eddArr(Q.qa).map((x, i) => {
    const a = spk[x.by] || { name: x.by }, ql = EDD_QUAL[x.quality] || [x.quality || '—', 'chip-grey'], who = a.firm || a.role || '';
    return `<div class="edd-tap edd-qar ${eddTone(ql[1])}">${eddTapBtn(`<span class="edd-qn">Q${i + 1}</span><span class="who"><b>${eddX(a.name || '')}</b>${who ? `<span class="muted edd-1l">${eddX(who)}</span>` : ''}</span><span class="t edd-cl" style="--cl:2">${eddLab(x.ask, 10)[0]}</span><span class="m">${x.topic ? eddChip(eddX(EDD_TOPIC[x.topic] || x.topic), 'chip-grey') : ''}${eddChip(ql[0], ql[1], 'How well it was answered: direct · partial · deflected (a different question answered) · refused · deferred')}${x.dodged ? '<span class="edd-dodge">part unanswered</span>' : ''}</span>`)}${eddXp((eddLab(x.ask, 10)[1] ? `<p><b>${eddLab(x.ask, 10)[1]}</b></p>` : '') + eddPart('Answered', x.answer) + (x.dodged ? `<p class="dodge"><span class="lab">Not answered</span>${eddRich(x.dodged)}</p>` : '') + (eddFin(x.src) || eddArr(x.src).length ? `<p>${eddSrc(Q, x.src)}</p>` : ''))}</div>`;
  }).join('');
  const lg = eddObj(Q.language);
  const lang = (eddArr(lg.new).length || eddArr(lg.gone).length || lg.hedging) ? `<section class="cv-card edd-lang"><div class="blg-head"><h3>Language shift <span class="muted">— against the prior call</span></h3>${lg.hedging ? eddChip(`hedging ${eddX(lg.hedging)}`, lg.hedging === 'higher' ? 'chip-amber' : lg.hedging === 'lower' ? 'chip-blue' : 'chip-grey', 'how much the answers lean on maybe / approximately / subject to') : ''}</div>
    <div class="edd-lg">${eddArr(lg.new).map(p => `<span class="edd-ph new" data-tip="new this call">⊕ ${eddX(p)}</span>`).join('')}${eddArr(lg.gone).map(p => `<span class="edd-ph gone" data-tip="used last call, gone now">⊖ <s>${eddX(p)}</s></span>`).join('')}</div>${lg.note ? `<p class="cv-note">${eddX(lg.note)}</p>` : ''}</section>` : '';
  return [
    eddIntro('Who said what on the call: verbatim quotes tagged by topic and signal, where the airtime went, every analyst question that mattered and how well it was answered, and the words that appeared or vanished.',
      ['Quotes are verbatim (≤ 35 words) from the transcript, release or letter; the coloured edge is the signal — green bullish, grey neutral, amber cautious, red bearish. Click a chip to filter; click it again to clear.',
        '<b>Answer quality</b>: direct · partial · deflected (answered a different question) · refused · deferred (taken offline). About one question in nine draws a non-answer on a typical call; a much higher share is a tell.',
        '<b>Language shift</b>: ⊕ phrases new this call, ⊖ phrases from last call that vanished — a dropped phrase often marks a dropped promise.']),
    strip.length ? `<section class="cv-card edd-spks"><div class="lab">On the call</div><div class="edd-spkrow">${strip.join('<span class="edd-sep">·</span>')}</div></section>` : '',
    said.length ? `<section class="cv-card edd-said"><div class="blg-head"><h3>Who said what <span class="muted">— ${said.length} quotes · tap one for why it matters</span></h3></div>${eddBal([['bullish', 'g'], ['neutral', 'n'], ['cautious', 'a'], ['bearish', 'r']].map(([k, c]) => [said.filter(q => q.signal === k).length, k, c]), 'Quotes by signal')}${fchips}<div class="edd-qgrid" id="edd-quotes">${eddQuotesHtml(Q)}</div></section>` : '',
    air,
    qrows || stat ? `<section class="cv-card edd-qa"><div class="blg-head"><h3>Analyst Q&amp;A <span class="muted">— who asked what, and how well it was answered</span></h3>${eddFin(qs.asked) ? `<span class="muted">${qs.asked} questions</span>` : ''}</div>${stat}${qrows ? `<div class="edd-qal">${qrows}</div>` : ''}</section>` : '',
    lang,
  ].join('');
}

/* ═══════════════════ 4 · Targets & contracts ═══════════════════ */
function eddTargetsHtml(Q) {
  const ts = eddArr(Q.targets).slice().sort((a, b) => (eddWhenNum(a.by) || 9999) - (eddWhenNum(b.by) || 9999));
  if (!ts.length) return '';
  // a picture first (2026-11-28 (2)): the ledger by status on one bar, then each promise by due date — a calendar block, the status,
  // how far off — with where it stands on tap
  const n = {};
  ts.forEach(t => { n[t.status] = (n[t.status] || 0) + 1; });
  const ks = Object.keys(EDD_TSTAT).filter(k => n[k]), oth = ts.length - ks.reduce((a, k) => a + n[k], 0);
  const bar = eddBal(ks.map(k => [n[k], EDD_TSTAT[k][0], eddTone(EDD_TSTAT[k][1])]).concat(oth > 0 ? [[oth, 'other', 'n']] : []), 'Targets by status');
  const rows = ts.map(t => {
    const st = EDD_TSTAT[t.status] || [t.status || '—', 'chip-grey'], [big, small] = eddDateBlock(t.by);
    const [lb, all] = eddLab(t.what, 9);
    return `<div class="edd-tap edd-tgr ${eddTone(st[1])}">${eddTapBtn(`<span class="dt${eddWin(t.by) ? '' : ' txt'}"><b>${t.by ? big : '—'}</b><span>${t.by ? eddX(small) : 'no date'}</span></span><span class="t edd-cl" style="--cl:2">${lb}</span><span class="m">${eddChip(st[0], st[1], 'Where it stands against the date management itself gave: hit · ahead · on track · at risk · slipped · missed · new · dropped')}${eddCountdown(t.by)}</span>`)}${eddXp((all ? `<p><b>${all}</b></p>` : '') + eddPart('Where it stands', t.progress) + `<p class="muted">${t.set ? `set ${eddWhen(t.set)}` : ''}${t.by ? `${t.set ? ' · ' : ''}due ${eddWhen(t.by)}` : ''} ${eddSrc(Q, t.src)}</p>`)}</div>`;
  }).join('');
  return `<section class="cv-card edd-tgt"><div class="blg-head"><h3>Promises ledger <span class="muted">— management's stated goals by due date · tap one for where it stands</span></h3></div>${bar}<div class="edd-tgl">${rows}</div></section>`;
}
function eddMilesHtml(Q) {
  const ms = eddArr(Q.milestones);
  if (!ms.length) return '';
  return `<section class="cv-card edd-miles"><div class="blg-head"><h3>Milestones <span class="muted">— delivered and promised</span></h3><span class="edd-legend"><span><i class="dot done"></i>done</span><span><i class="dot next"></i>next</span><span><i class="dot slipped"></i>slipped</span></span></div>
    <div class="edd-tl" id="edd-tl"></div>
    <div class="blg-scroll"><table class="edd-tbl edd-mt"><tbody>${ms.map(m => `<tr class="st-${eddX(m.status || '')}"><td class="dt">${eddWhen(m.d)}</td><td><i class="dot ${eddX(m.status || 'next')}"></i>${eddX(m.what)}${eddSrc(Q, m.src)}</td><td class="muted">${eddX(m.kind || '')}</td><td class="muted">${eddX(m.status || '')}</td></tr>`).join('')}</tbody></table></div></section>`;
}
function eddDrawTl() {
  const box = document.getElementById('edd-tl'), Q = eddQ();
  if (!box || !Q) return;
  const items = eddArr(Q.milestones).map(m => ({ m, x: eddWhenNum(m.d) })).filter(o => o.x != null).sort((a, b) => a.x - b.x);
  if (items.length < 2) { box.innerHTML = ''; return; }
  const W = Math.max(300, box.clientWidth || 600), ml = 14, mr = 14, f1 = v => v.toFixed(1), LH = 15;
  const dt = new Date(), now = dt.getFullYear() + (dt.getMonth() + (dt.getDate() - 0.5) / 31) / 12;
  const x0 = Math.min(items[0].x, now) - 0.08, x1 = Math.max(items[items.length - 1].x, now) + 0.08;
  const xx = v => ml + (v - x0) / (x1 - x0) * (W - ml - mr);
  const canLay = typeof plabTlLayout === 'function' && typeof plabTlFit === 'function' && typeof plabTlMeasure === 'function';
  const meas = canLay ? plabTlMeasure(box) : (s => s.length * 5.6);
  const maxW = Math.round(Math.min(220, Math.max(110, (W - ml - mr) * 0.3)));
  const fit = (s, mw) => (canLay ? plabTlFit(s, mw, meas) : (meas(s) <= mw ? s : s.slice(0, Math.max(4, Math.floor(mw / 5.6) - 1)) + '…'));
  let px = -1e9;
  const pts = items.map(o => { const s = String(o.m.what || ''), x = Math.max(xx(o.x), px + 7); px = x; return { x, v: [maxW, Math.round(maxW * 0.62), 56].map(mw => { const t = fit(s, mw); return { t, w: Math.ceil(meas(t)) }; }) }; });
  const lay = canLay ? plabTlLayout(pts, W) : pts.map((p, i) => ({ i, side: i % 2, d: 1 + ((i >> 1) % 2), al: 'm', lv: 1, L: Math.max(2, Math.min(W - 2 - p.v[1].w, p.x - p.v[1].w / 2)), x: p.x }));
  const dOf = s => Math.max(0, ...lay.filter(q => !q.none && q.side === s).map(q => q.d)), nA = Math.max(1, dOf(0)), nB = dOf(1);
  const yl = 20 + nA * LH, yA = d => yl - 10 - (d - 1) * LH, yB = d => yl + 33 + (d - 1) * LH, H = nB ? yB(nB) + 6 : yl + 24;
  let g = `<line x1="${ml}" x2="${W - mr}" y1="${yl}" y2="${yl}" class="axis"/><line x1="${f1(xx(now))}" x2="${f1(xx(now))}" y1="15" y2="${yl + 7}" class="now"/>`;
  for (let y = Math.ceil(x0 * 4) / 4; y <= x1; y += 0.25) {
    const q = Math.round((y - Math.floor(y)) * 4);
    g += `<line x1="${f1(xx(y))}" x2="${f1(xx(y))}" y1="${yl - (q ? 3 : 5)}" y2="${yl + (q ? 3 : 5)}" class="tick"/>`;
    if (!q || W > 520) g += `<text x="${f1(xx(y))}" y="${yl + 17}" class="ax" text-anchor="middle">${q ? 'Q' + (q + 1) : Math.round(y)}</text>`;
  }
  let stems = '', dots = '', labs = '';
  items.forEach((o, i) => {
    const q = lay[i], x = f1(q.x), st = o.m.status || 'next', tip = `${eddWhen(o.m.d)} · ${o.m.what} · ${st}${o.m.kind ? ' · ' + o.m.kind : ''}`;
    dots += `<circle cx="${x}" cy="${yl}" r="5" class="st-${eddX(st)}" data-tip="${eddX(tip)}"/>`;
    if (q.none) return;
    const up = q.side === 0, ty = up ? yA(q.d) : yB(q.d), mid = q.al === 'm', y2 = up ? (mid ? ty + 4 : ty - 9) : (mid ? ty - 11 : ty + 2);
    stems += `<line x1="${x}" x2="${x}" y1="${yl}" y2="${f1(y2)}" class="stem"/>`;
    labs += `<text x="${f1(q.L)}" y="${f1(ty)}" class="lb" data-tip="${eddX(tip)}">${eddX(pts[i].v[q.lv].t)}</text>`;
  });
  labs += `<text x="${f1(Math.max(ml + 12, Math.min(W - mr - 12, xx(now))))}" y="11" class="ax now" text-anchor="middle">today</text>`;
  box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="Milestone timeline">${g}${stems}${dots}${labs}</svg>`;
}
function eddContractsHtml(Q) {
  const cs = eddArr(Q.contracts);
  if (!cs.length) return '';
  // ranked value bars (2026-11-28 (2)): counterparty, the value on a bar against the largest one, status; what, term and terms on tap
  const mx = Math.max(0, ...cs.map(c => c.usd_m).filter(eddFin));
  const rows = cs.slice().sort((a, b) => (eddFin(b.usd_m) ? b.usd_m : -1) - (eddFin(a.usd_m) ? a.usd_m : -1)).map(c => `<div class="edd-tap edd-cnr">${eddTapBtn(`<span class="cp">${c.sym ? `<b>${eddX(eddSym(c.sym))}</b> ` : ''}${eddX(c.cp || '')}</span><span class="edd-cnb">${eddFin(c.usd_m) && mx > 0 ? `<i style="width:${Math.max(2, c.usd_m / mx * 100).toFixed(1)}%"></i>` : ''}<em>${eddX(c.value || (eddFin(c.usd_m) ? eddVal(c.usd_m, '$M') : 'value not disclosed'))}</em></span><span class="m">${c.new ? '<span class="edd-new">new</span>' : ''}${eddChip(eddX(c.status || '—'), EDD_CSTAT[c.status] || 'chip-grey')}</span>`)}${eddXp(`<p>${eddCo(c.sym, c.cp)}</p>` + eddPart('What', c.what) + (c.term || c.start ? `<p>${c.term ? `<span class="lab">Term</span>${eddX(c.term)} ` : ''}${c.start ? `<span class="lab">Start</span>${eddWhen(c.start)}` : ''}</p>` : '') + eddPart('Terms', c.terms) + `<p>${eddSrc(Q, c.src)}</p>`)}</div>`).join('');
  return `<section class="cv-card edd-con"><div class="blg-head"><h3>Contracts <span class="muted">— new and amended since the prior report, largest first · tap one</span></h3></div><div class="edd-cnl">${rows}</div></section>`;
}
function eddTargetsPageHtml(S, P, Q) {
  return [
    eddIntro('What management has promised and what it has signed: the targets ledger by due date, a dated timeline of milestones delivered and next, the contracts and the backlog behind them.',
      ['<b>Status</b>: hit · ahead · on track · at risk · slipped · missed · new · dropped — set against the date management itself gave. A target that quietly disappears is marked <b>dropped</b>.',
        'On the timeline, ● is done, ○ is promised, a red ring has slipped; the dashed orange line is today.',
        'Contract values are as disclosed; the bar compares them with the largest one here. A counterparty in blue opens that company.']),
    eddTargetsHtml(Q), eddMilesHtml(Q), eddContractsHtml(Q), eddBacklogHtml(Q),
  ].join('') || '<p class="cv-note">No targets, milestones or contracts in this deep dive.</p>';
}

/* ═══════════════════ 5 · Risks & scenarios ═══════════════════ */
function eddRiskPageHtml(S, P, Q) {
  const rs = eddArr(Q.risks), cell = {};
  rs.forEach((r, i) => { const k = (r.sev || 'l') + (r.prob || 'l'); (cell[k] = cell[k] || []).push([i + 1, r]); });
  const SEVS = [['h', 'High'], ['m', 'Medium'], ['l', 'Low']], PROBS = [['l', 'Low'], ['m', 'Medium'], ['h', 'High']];
  const W = { h: 3, m: 2, l: 1 };
  const grid = rs.length ? eddRiskMatrix(rs, true) : '';
  const table = rs.length ? eddRiskRows(Q, rs) : '';   // rows (2026-11-28 (2)), numbered as on the matrix; a bubble opens its row
  const sc = eddObj(Q.scenarios), cs = eddArr(sc.cases), now = eddObj(sc.now);
  const mx = Math.max(1, ...[now.v, ...cs.map(c => c.v)].filter(eddFin).map(Math.abs));
  const cards = ['best', 'base', 'worst'].map(k => cs.find(c => c.case === k)).filter(Boolean).map(c => {
    const vs = eddFin(c.v) && eddFin(now.v) && now.v ? (c.v / now.v - 1) * 100 : null;
    const [ld, rest] = eddGist(c.story || ''), dr = eddArr(c.drivers);   // the story's lead as the label, the rest and the drivers on tap (2026-11-28 (2))
    return `<article class="edd-case ${c.case}"><header><b>${c.case === 'best' ? 'Best case' : c.case === 'base' ? 'Base case' : 'Worst case'}</b><span class="edd-pbar" data-tip="probability given to this case"><i style="width:${eddFin(c.p) ? Math.round(c.p * 100) : 0}%"></i><em>${eddFin(c.p) ? Math.round(c.p * 100) + '%' : '—'}</em></span></header>
      <div class="edd-cbars"><div class="r now"><span class="k">${eddX(now.label || 'now')}</span><span class="b"><i style="width:${eddFin(now.v) ? (Math.abs(now.v) / mx * 100).toFixed(1) : 0}%"></i><em>${eddVal(now.v, sc.unit)}</em></span></div>
        <div class="r"><span class="k">${eddX(sc.metric || 'this case')}</span><span class="b"><i style="width:${eddFin(c.v) ? (Math.abs(c.v) / mx * 100).toFixed(1) : 0}%"></i><em>${eddVal(c.v, sc.unit)}${eddFin(vs) ? ` · ${eddPct(vs, 0)}` : ''}</em></span></div></div>
      ${c.margin ? `<p class="edd-mg"><span class="lab">Margin</span>${eddRich(c.margin)}</p>` : ''}
      ${eddArr(c.signals).length ? `<div class="lab">Signals it is happening</div><ul class="sig">${eddArr(c.signals).map(d => `<li>${eddRich(d)}</li>`).join('')}</ul>` : ''}
      ${c.story || dr.length ? eddTap('edd-cst', `<span class="t">${ld && ld.split(/\s+/).length <= 12 ? eddRich(ld) : c.story ? eddLab(c.story, 10)[0] : 'The drivers'}</span>`, `${c.story ? `<p>${eddRich(ld && ld.split(/\s+/).length <= 12 ? rest : c.story)}</p>` : ''}${dr.length ? `<div class="lab">Drivers</div><ul>${dr.map(d => `<li>${eddRich(d)}</li>`).join('')}</ul>` : ''}`) : ''}</article>`;
  }).join('');
  const qv = eddObj(eddObj(Q.tv).q), base = cs.find(c => c.case === 'base');
  const bg = base && eddFin(base.v) && eddFin(now.v) && now.v > 0 ? (base.v / now.v - 1) * 100 : null;
  const implied = eddFin(qv.req_cagr) || eddFin(bg) ? `<p class="edd-impl">${eddFin(qv.req_cagr) ? `<span data-tip="◆ Capital face, Req g: the per-year growth the share price requires for seven years (reverse DCF; descriptive only — tested and not proven to predict returns)${eddFin(qv.req_g0) ? `. The schedule starts at ${qv.req_g0.toFixed(1)}% and fades to the long-run rate.` : '.'}">The price implies <b>${eddPct(qv.req_cagr, 1, false)} a year</b> for seven years (◆ Capital req. growth)</span>` : 'The price-implied growth is not available for this listing'}${eddFin(bg) ? `; the base case implies <b>${eddPct(bg, 0)}</b> ${eddX(sc.metric ? 'in ' + sc.metric.toLowerCase() : '')} over ${eddX(sc.horizon || 'the horizon')}` : ''}.${eddFin(qv.hurdle) ? ` <span class="muted">Required growth is ${Math.abs(qv.hurdle).toFixed(1)} points ${qv.hurdle >= 0 ? 'above' : 'below'} its own ${eddX(qv.hurdle_basis || '')} revenue record.</span>` : ''}</p>` : '';
  return [
    eddIntro('What could go wrong and how far it could go: the risks by severity and probability, and the best, base and worst case in operating terms — with the signals that would tell you which one is unfolding.',
      ['<b>Risk matrix</b>: rows = severity, columns = probability; each number is a risk in the table below, ▲ rising / ▼ easing since last quarter.',
        '<b>Cases</b> are operating outcomes (revenue, margin or a KPI over the next 4–6 quarters), never share prices. The orange bar is where it stands now; the percentage is the probability given to the case.',
        '<b>The price implies</b>: the ◆ Capital face solves for the growth the current price requires (a reverse DCF) — set it beside the base case to see how much is already expected. Descriptive only; not a forecast and not a value.']),
    rs.length ? `<section class="cv-card edd-risks"><div class="blg-head"><h3>Risks <span class="muted">— most serious first</span></h3></div><div class="edd-rgrid">${grid}${table}</div></section>` : '',
    cs.length ? `<section class="cv-card edd-cases"><div class="blg-head"><h3>Best · base · worst <span class="muted">— ${eddX(sc.metric || '')}${sc.horizon ? ', ' + eddX(sc.horizon) : ''}</span></h3></div>${sc.anchor ? `<p class="cv-note"><span class="lab">Base anchored to</span>${eddX(sc.anchor)}</p>` : ''}${implied}<div class="edd-cgrid">${cards}</div></section>` : '',
  ].join('');
}

/* ═══════════════════ 6 · Season (every covered company) ═══════════════════ */
const eddBin = (v, edges, labs) => { if (!eddFin(v)) return '—'; for (let i = 0; i < edges.length; i++) if (v < edges[i]) return labs[i]; return labs[labs.length - 1]; };
const EDD_YB = [[0, 10, 25, 50, 100], ['below 0%', '0–10%', '10–25%', '25–50%', '50–100%', '100%+']];
const EDD_D1B = [[-10, -5, 0, 5, 10], ['−10% or worse', '−10 to −5%', '−5 to 0%', '0 to +5%', '+5 to +10%', '+10% or more']];
const EDD_SB = [[-2, 2], ['missed by > 2%', 'within ±2%', 'beat by > 2%']];
const EDD_DFB = [[0.1, 0.25, 0.5], ['under 10%', '10–25%', '25–50%', '50%+']];
function eddDaysAgo(d) { const t = Date.parse(d); return isFinite(t) ? Math.floor((Date.now() - t) / 864e5) : null; }
function eddSeaModel() {
  const ix = EDD.idx;
  return eddArr(ix.season).map(r => {
    const gd = eddObj(r.gd), rx = eddObj(r.rx), fl = eddObj(r.fl), dn = eddObj(r.dn);
    return { r, s: r.s, raised: gd.raised || 0, cut: (gd.cut || 0) + (gd.withdrawn || 0), held: gd.held || 0, rx, fl, dn,
      hay: [r.s, r.name, r.one, r.grp, r.risk && r.risk.what].join(' ').toLowerCase() };
  });
}
function eddSeaFacets() {
  const gl = eddArr(EDD.idx.groups);
  return {
    grp: { lab: 'Group', v: m => [m.r.grp || '—'], ord: gl },
    co: { lab: 'Company', v: m => [m.s], name: k => `${eddSym(k)} ${eddShort((eddRow(k) || {}).name || k)}`, find: true },
    end: { lab: 'Quarter ended', v: m => [String(m.r.end || '').slice(0, 7) || '—'], name: k => eddDate(k) || '—', desc: true },
    rep: { lab: 'Reported', v: m => { const a = eddDaysAgo(m.r.rep); return [a == null ? '—' : a <= 7 ? 'last 7 days' : a <= 14 ? '8–14 days ago' : a <= 30 ? '15–30 days ago' : 'over 30 days ago']; }, ord: ['last 7 days', '8–14 days ago', '15–30 days ago', 'over 30 days ago', '—'] },
    grade: { lab: 'Grade', v: m => [m.r.grade || '—'], ord: Object.keys(EDD_GRADE).concat('—'), name: k => (EDD_GRADE[k] || [k])[0] },
    thesis: { lab: 'Thesis', v: m => [m.r.thesis || '—'], ord: Object.keys(EDD_THESIS).concat('—'), name: k => (EDD_THESIS[k] || [k])[0] },
    tone: { lab: 'Tone', v: m => [m.r.tone || '—'], ord: ['confident', 'upbeat', 'steady', 'cautious', 'defensive', '—'] },
    shift: { lab: 'Tone vs last call', v: m => [m.r.shift || '—'], ord: ['up', 'same', 'down', '—'], name: k => ({ up: '↑ warmer', same: '→ same', down: '↓ cooler' })[k] || k },
    gd: { lab: 'Guidance', v: m => { const o = []; if (m.raised) o.push('raised something'); if (m.cut) o.push('cut or withdrew something'); if (!m.raised && !m.cut) o.push(m.held ? 'held only' : 'no guide items'); return o; }, ord: ['raised something', 'cut or withdrew something', 'held only', 'no guide items'] },
    yoy: { lab: 'Revenue growth y/y', v: m => [eddBin(m.r.rev && m.r.rev.yoy, ...EDD_YB)], ord: EDD_YB[1].concat('—') },
    vs: { lab: 'Revenue vs own guide', v: m => [(m.r.rev && m.r.rev.vs) || '—'], ord: ['beat', 'inline', 'miss', 'none', '—'], name: k => ({ inline: 'in line', none: 'no guide' })[k] || k },
    srev: { lab: 'Street revenue surprise', v: m => [eddBin(eddObj(m.r.surp).rev, ...EDD_SB)], ord: EDD_SB[1].slice().reverse().concat('—') },
    d1: { lab: 'Day-1 move', v: m => [eddBin(m.rx.d1, ...EDD_D1B)], ord: EDD_D1B[1].concat('—') },
    vt: { lab: 'Against its typical move', v: m => [eddFin(m.rx.d1) && eddFin(m.rx.typ) ? (Math.abs(m.rx.d1) > m.rx.typ ? 'bigger than typical' : 'smaller than typical') : '—'], ord: ['bigger than typical', 'smaller than typical', '—'] },
    red: { lab: 'Red flags', v: m => [m.fl.r >= 3 ? '3 or more' : String(m.fl.r || 0)], ord: ['0', '1', '2', '3 or more'] },
    amb: { lab: 'Watch flags', v: m => [m.fl.a >= 6 ? '6 or more' : m.fl.a >= 3 ? '3–5' : '0–2'], ord: ['0–2', '3–5', '6 or more'] },
    defl: { lab: 'Questions deflected', v: m => [eddBin(m.r.defl, ...EDD_DFB)], ord: EDD_DFB[1].concat('—') },
    rsev: { lab: 'Top risk severity', v: m => [(m.r.risk && m.r.risk.sev) || '—'], ord: ['h', 'm', 'l', '—'], name: k => (EDD_SEV[k] || [k])[0] },
    rkind: { lab: 'Top risk kind', v: m => [(m.r.risk && m.r.risk.kind) || '—'] },
    dnh: { lab: 'Played down, high severity', v: m => [m.dn.h ? (m.dn.h >= 2 ? '2 or more' : '1') : 'none'], ord: ['none', '1', '2 or more'] },
    conf: { lab: 'Evidence', v: m => [m.r.conf || '—'], ord: ['h', 'm', 'l', '—'], name: k => ({ h: 'high', m: 'medium', l: 'thin' })[k] || k },
  };
}
const EDD_SEA_COLS = [
  { k: 'co', lab: 'Company', fx: ['grp', 'co'], key: m => m.s, tip: 'Group (research lane) or pick companies' },
  { k: 'q', lab: 'Quarter', fx: ['end', 'rep'], key: m => m.r.rep || '', tip: 'Quarter end and report date' },
  { k: 'grade', lab: 'Grade', fx: ['grade', 'thesis'], key: m => (EDD_GW[m.r.grade] ?? -1) * 10 + (EDD_TW[m.r.thesis] ?? -3), tip: 'The quarter\'s grade and the thesis call' },
  { k: 'tone', lab: 'Tone', fx: ['tone', 'shift'], key: m => ['defensive', 'cautious', 'steady', 'upbeat', 'confident'].indexOf(m.r.tone), tip: 'How management sounded, and the shift against the prior call' },
  { k: 'gd', lab: 'Guidance', fx: ['gd'], key: m => m.raised - m.cut * 2, tip: 'How many guided items were raised, held or cut' },
  { k: 'rev', lab: 'Revenue', fx: ['yoy', 'vs'], key: m => (m.r.rev && eddFin(m.r.rev.yoy) ? m.r.rev.yoy : -1e9), tip: 'Headline revenue growth year on year, and against the company\'s own guide' },
  { k: 'surp', lab: 'Street', fx: ['srev'], key: m => (eddFin(eddObj(m.r.surp).rev) ? m.r.surp.rev : -1e9), tip: 'TradingView consensus surprise — revenue / EPS (shown second to the company\'s own guide)' },
  { k: 'rx', lab: 'Day 1 vs typical', fx: ['d1', 'vt'], key: m => (eddFin(m.rx.d1) ? m.rx.d1 : -1e9), tip: 'Reaction-day move against the stock\'s typical earnings move' },
  { k: 'fl', lab: 'Flags', fx: ['red', 'amb'], key: m => m.fl.r * 10 + m.fl.a, tip: 'Red-flag scorecard: red · watch · clean' },
  { k: 'defl', lab: 'Deflected', fx: ['defl'], key: m => (eddFin(m.r.defl) ? m.r.defl : -1), tip: 'Share of analyst questions deflected or refused' },
  { k: 'dn', lab: 'Played down', fx: ['dnh'], key: m => m.dn.h * 100 + m.dn.m * 10 + m.dn.l, tip: 'Items played down, by severity (high / medium / low)' },
  { k: 'risk', lab: 'Top risk', fx: ['rsev', 'rkind', 'conf'], key: m => ({ h: 3, m: 2, l: 1 })[m.r.risk && m.r.risk.sev] || 0, tip: 'The most serious risk, its severity and kind; evidence behind the deep dive' },
];
const EDD_SEA_LIM = 30;                            // Season matrix rows shown before "Show all" (2026-11-28)
function eddSeaState() {
  if (EDD.sea) return EDD.sea;
  let s = null;
  try { s = JSON.parse(eddLsGet(EDD_SEA_LS) || 'null'); } catch (e) { s = null; }
  s = eddObj(s);
  const f = {};
  Object.entries(eddObj(s.f)).forEach(([k, v]) => { const a = eddArr(v).filter(x => typeof x === 'string'); if (a.length) f[k] = a; });
  EDD.sea = { f, menu: null, sort: EDD_SEA_COLS.some(c => c.k === s.sort) ? s.sort : 'grade', dir: s.dir === 1 ? 1 : -1 };
  return EDD.sea;
}
function eddSeaSave() { const C = EDD.sea; if (C) eddLsSet(EDD_SEA_LS, JSON.stringify({ f: C.f, sort: C.sort, dir: C.dir })); }
function eddSeaPass(m, C, FX, skip) {
  for (const id in C.f) {
    if (id === skip || !FX[id]) continue;
    const sel = C.f[id]; if (!sel.length) continue;
    if (!FX[id].v(m).some(v => sel.includes(v))) return false;
  }
  return true;
}
function eddScoreStrong(m) { const r = m.r; return (EDD_GW[r.grade] ?? 1) * 2 + (EDD_TW[r.thesis] ?? 0) + Math.min(2, m.raised) - m.cut * 1.5 + (r.shift === 'up' ? 0.5 : r.shift === 'down' ? -0.5 : 0) - m.fl.r * 0.25; }
function eddWorry(m) { const r = m.r; let s = m.fl.r * 2 + m.fl.a * 0.3 + m.dn.h * 1.5 + m.cut * 1.5 + (eddFin(r.defl) ? r.defl * 4 : 0); s += ({ weakened: 1.5, broken: 3 })[r.thesis] || 0; s += ({ weak: 1.5, poor: 3 })[r.grade] || 0; s += (r.risk && r.risk.sev === 'h' && r.risk.prob === 'h') ? 1 : 0; return s; }
function eddChipRow(s, r, extra) { const g = EDD_GRADE[r.grade] || ['', 'chip-grey']; return `<a data-cvgo="${eddX(s)}" class="edd-rc ${g[1]}" data-edd-go="${eddX(s)}" data-tip="${eddX(`${r.name}: ${r.one || ''}`)}"><b>${eddX(eddSym(s))}</b> ${eddX(eddShort(r.name))}${extra ? `<i>${extra}</i>` : ''}</a>`; }
function eddSeasonHtml() {
  const ix = EDD.idx;
  if (!ix || !eddArr(ix.season).length) return '<section class="cv-card"><p class="cv-note">No deep dives have been built yet.</p></section>';
  const all = eddSeaModel(), n = all.length;
  // verdict line
  const good = all.filter(m => m.r.grade === 'strong' || m.r.grade === 'solid').length, mixed = all.filter(m => m.r.grade === 'mixed').length, bad = all.filter(m => m.r.grade === 'weak' || m.r.grade === 'poor').length;
  const raised = all.filter(m => m.raised).length, cut = all.filter(m => m.cut).length;
  const withRx = all.filter(m => eddFin(m.rx.d1) && eddFin(m.rx.typ)), bigger = withRx.filter(m => Math.abs(m.rx.d1) > m.rx.typ).length;
  const down = withRx.filter(m => m.rx.d1 < 0).length;
  const reps = all.map(m => m.r.rep).filter(Boolean).sort();
  const verdict = `<section class="cv-card cv-verdict edd-sverdict"><p class="edd-one"><b>Season so far: ${n} compan${n === 1 ? 'y' : 'ies'} read${reps.length ? ` (reports ${eddDate(reps[0], true)} – ${eddDate(reps[reps.length - 1])})` : ''} — ${good} strong or solid, ${mixed} mixed, ${bad} weak or poor.</b></p>
    <p>Guidance was raised somewhere at <b>${raised}</b> and cut or withdrawn at <b>${cut}</b>. ${withRx.length ? `The stock fell on the day at <b>${down}</b> of ${withRx.length}, and moved more than its usual earnings move at <b>${bigger}</b>.` : ''}</p></section>`;
  const strong = all.slice().sort((a, b) => eddScoreStrong(b) - eddScoreStrong(a) || a.s.localeCompare(b.s)).slice(0, 5);
  const worry = all.slice().sort((a, b) => eddWorry(b) - eddWorry(a) || a.s.localeCompare(b.s)).filter(m => eddWorry(m) > 0).slice(0, 5);
  const why1 = m => [EDD_GRADE[m.r.grade] && EDD_GRADE[m.r.grade][0].toLowerCase(), m.r.thesis && 'thesis ' + m.r.thesis, m.raised ? `guide raised ×${m.raised}` : '', m.cut ? `cut ×${m.cut}` : ''].filter(Boolean).join(' · ');
  const why2 = m => [m.fl.r ? `${m.fl.r} red flag${m.fl.r > 1 ? 's' : ''}` : '', m.dn.h ? `${m.dn.h} high-severity item${m.dn.h > 1 ? 's' : ''} played down` : '', m.cut ? `guide cut ×${m.cut}` : '', eddFin(m.r.defl) && m.r.defl >= 0.2 ? `${Math.round(m.r.defl * 100)}% of questions deflected` : '', m.r.thesis === 'weakened' || m.r.thesis === 'broken' ? 'thesis ' + m.r.thesis : ''].filter(Boolean).join(' · ');
  const list = (arr, why) => `<ol class="edd-short">${arr.map(m => { const w = eddX(why(m)); return `<li data-edd-row="${eddX(m.s)}">${eddChipRow(m.s, m.r)}<span class="muted" data-tip="${w}">${w}</span></li>`; }).join('')}</ol>`;
  const shorts = `<div class="edd-2col"><section class="cv-card edd-sl"><div class="blg-head"><h3>Strongest quarters</h3><span class="muted edd-asof">grade + thesis + guidance raised</span></div>${list(strong, why1)}</section>
    <section class="cv-card edd-sl worry"><div class="blg-head"><h3>Most to worry about</h3><span class="muted edd-asof">red flags + high-severity played down + guide cut + deflected Q&amp;A</span></div>${worry.length ? list(worry, why2) : '<p class="cv-note">Nothing stands out.</p>'}</section></div>`;
  return [eddIntro(`Every company covered this earnings season on one page: the verdict, the strongest and the most worrying quarters, the full matrix (click a row to open that company's ${eddUni() ? 'Quarter read' : 'Earnings page'}), what reporters said about each other, and the reports coming up.`,
    ['<b>Strongest</b> ranks grade × 2 + thesis (strengthened +2 … broken −2) + guidance raised (up to 2) − cuts × 1.5 + tone shift ± 0.5. <b>Most to worry about</b> ranks red flags × 2 + watch flags × 0.3 + high-severity items played down × 1.5 + guidance cut × 1.5 + the deflected share of questions × 4 + a weakened or broken thesis. Ranking aids, not ratings.',
      'In the matrix every column name opens a menu: sort, and tick boxes to filter (numbers and dates in ranges). Ticks inside one menu are OR, across menus AND. Filters stay in this browser.',
      `The matrix lists the first ${EDD_SEA_LIM} companies in the chosen order — <b>Show all</b> lists every one — and pins the open company on top when it sits further down. Each row is one line: hover the company for its group, the quarter for its report date, the grade for its one-line read, the top risk for all of it.`,
      '<b>Flags</b> counts take the worse of the researched test and the same test computed from TradingView. <b>Street</b> is TradingView\'s consensus surprise, revenue / EPS.']),
  verdict, shorts, eddSeaMatrixHtml(all), eddBotHtml()].join('');
}
function eddSeaMatrixHtml(all) {
  const C = eddSeaState(), FX = eddSeaFacets(), NC = EDD_SEA_COLS.length;
  const col = EDD_SEA_COLS.find(c => c.k === C.sort) || EDD_SEA_COLS[2];
  const shown = all.filter(m => eddSeaPass(m, C, FX, null)).sort((a, b) => { const x = col.key(a), y = col.key(b); return (x > y ? 1 : x < y ? -1 : 0) * C.dir || a.s.localeCompare(b.s); });
  const act = Object.entries(C.f).filter(([id, v]) => FX[id] && v.length);
  const nm = (id, k) => String(FX[id].name ? FX[id].name(k) : k);
  const pills = act.map(([id, v]) => { const ns = v.map(k => nm(id, k)); return `<button type="button" class="edd-pill" data-edd-unf="${id}" data-tip="click to remove this filter">${eddX(FX[id].lab)}: ${eddX(ns.slice(0, 3).join(', ') + (ns.length > 3 ? ` +${ns.length - 3}` : ''))} <i>✕</i></button>`; }).join('');
  const bar = `<div class="edd-cbar"><span class="edd-cn"><b>${shown.length}</b>${shown.length < all.length ? ` of ${all.length}` : ''} companies</span>${pills}${act.length > 1 ? '<button type="button" class="edd-pill x" data-edd-unf="*">✕ Clear all</button>' : ''}${act.length ? '' : '<span class="edd-hint">▾ click any column name to sort or filter</span>'}</div>`;
  const th = EDD_SEA_COLS.map(c => { const on = c.fx.some(id => (C.f[id] || []).length), so = C.sort === c.k, open = C.menu === c.k; return `<th data-col="${c.k}" class="${so ? 'on' : ''}"><span class="edd-thw"><button type="button" class="edd-thb" data-edd-cmenu="${c.k}" aria-haspopup="dialog" aria-expanded="${open}" data-tip="${eddX(c.tip)}">${c.lab}${so ? `<i aria-hidden="true">${C.dir < 0 ? '▼' : '▲'}</i>` : ''}</button><button type="button" class="edd-thm${on ? ' on' : ''}${open ? ' open' : ''}" data-edd-cmenu="${c.k}" aria-label="Sort and filter: ${c.lab}">▾</button></span></th>`; }).join('');
  const mxY = Math.max(10, ...all.map(m => Math.abs((m.r.rev && m.r.rev.yoy) || 0)));
  const mxD = Math.max(5, ...all.flatMap(m => [Math.abs(m.rx.d1 || 0), m.rx.typ || 0]));
  /* one line per company (2026-11-28): the group, the report date, the thesis call and the whole top risk are on hover */
  const tr = (m, rank) => {
    const r = m.r, g = EDD_GRADE[r.grade] || ['—', 'chip-grey'], t = EDD_THESIS[r.thesis] || ['', 'chip-grey'], sh = EDD_SHIFT[r.shift] || ['', ''];
    const rev = eddObj(r.rev), sp = eddObj(r.surp), rx = m.rx;
    const yb = eddFin(rev.yoy) ? `<span class="edd-ib ${rev.yoy < 0 ? 'neg' : ''}"><i style="width:${Math.min(100, Math.abs(rev.yoy) / mxY * 100).toFixed(0)}%"></i></span>` : '';
    const d1 = eddFin(rx.d1) ? `<span class="edd-d1" data-tip="${eddX(`day 1 ${eddPct(rx.d1)} · typical ±${eddFin(rx.typ) ? rx.typ.toFixed(1) : '?'}% · gap ${eddPct(rx.gap)} · since ${eddPct(rx.since)}`)}"><span class="t"><i class="z"></i><i class="b ${rx.d1 < 0 ? 'neg' : ''}" style="${rx.d1 < 0 ? `right:50%;width:${(Math.min(50, Math.abs(rx.d1) / mxD * 50)).toFixed(1)}%` : `left:50%;width:${(Math.min(50, rx.d1 / mxD * 50)).toFixed(1)}%`}"></i>${eddFin(rx.typ) ? `<i class="ty" style="left:${(50 - Math.min(50, rx.typ / mxD * 50)).toFixed(1)}%;width:${(Math.min(100, rx.typ / mxD * 100)).toFixed(1)}%"></i>` : ''}</span><b class="${eddUpDn(rx.d1)}">${eddPct(rx.d1)}</b>${eddFin(rx.typ) ? `<em class="muted">±${rx.typ.toFixed(0)}</em>` : ''}</span>` : '<span class="muted">—</span>';
    const gd = [m.raised ? `<span class="up">▲${m.raised}</span>` : '', m.held ? `<span class="muted">●${m.held}</span>` : '', m.cut ? `<span class="dn">▼${m.cut}</span>` : ''].filter(Boolean).join(' ') || '<span class="muted">—</span>';
    const sv = v => (eddFin(v) ? (Math.abs(v) > 300 ? 'n/m' : eddPct(v, 1)) : '—');
    const cls = [m.s === EDD.sym ? 'me' : '', rank ? 'edd-pin' : ''].filter(Boolean).join(' ');
    return `<tr data-edd-row="${eddX(m.s)}" class="${cls}"><td class="n" data-tip="${eddX(`${r.name || m.s}${r.grp ? ` · ${r.grp}` : ''}`)}">${rank ? `<span class="edd-pinr" data-tip="${eddX(`#${rank} in this order — pinned on top while it sits past the first ${EDD_SEA_LIM}`)}">#${rank}</span>` : ''}${eddChipRow(m.s, r)}<span class="muted sm edd-grp">${eddX(r.grp || '')}</span></td>
      <td class="dt" data-tip="${eddX(`${r.ql || ''} · reported ${eddDate(r.rep) || '—'}`)}">${eddX(r.ql || '')} <span class="muted sm">${eddDate(r.rep, true)}</span></td>
      <td class="gr">${eddChip(g[0].replace(' quarter', ''), g[1], r.one || '')}${r.thesis ? ` <span class="edd-th ${eddX(r.thesis)}" data-tip="${eddX(t[0] || r.thesis)}">${eddX(r.thesis)}</span>` : ''}</td>
      <td class="sm">${eddX(r.tone || '—')} <b>${sh[0]}</b></td><td class="gd">${gd}</td>
      <td class="b"><span class="edd-num ${eddUpDn(rev.yoy)}">${eddPct(rev.yoy, 0)}</span>${yb}${rev.vs && rev.vs !== 'none' ? ` <span class="edd-vg ${eddX(rev.vs)}">${rev.vs === 'inline' ? 'in line' : eddX(rev.vs)}</span>` : ' <span class="muted sm">no guide</span>'}</td>
      <td class="sm sp">${sv(sp.rev)} <span class="muted">/</span> ${sv(sp.eps)}</td><td class="rx">${d1}</td>
      <td class="fl"><span class="edd-fc3"><i class="r">${m.fl.r}</i><i class="a">${m.fl.a}</i><i class="g">${m.fl.g}</i></span></td>
      <td class="b">${eddFin(r.defl) ? `${eddBar(r.defl, 1, r.defl >= 0.25 ? 'bad' : '')}<span class="edd-num">${Math.round(r.defl * 100)}%</span>` : '<span class="muted">—</span>'}</td>
      <td class="sm">${m.dn.h ? `<b class="dn">${m.dn.h}</b>` : '0'} / ${m.dn.m} / ${m.dn.l}</td>
      <td class="rk"${r.risk ? ` data-tip="${eddX(r.risk.what || '')}"` : ''}>${r.risk ? `${eddSevChip(r.risk.sev)} <span class="cl">${eddX(r.risk.what || '')}</span>` : '—'}</td></tr>`;
  };
  /* the first EDD_SEA_LIM rows in the chosen order + Show all; the open company pinned on top when it sits further down */
  const lim = C.all ? shown.length : Math.min(EDD_SEA_LIM, shown.length);
  const mi = EDD.seaMe ? shown.findIndex(m => m.s === EDD.seaMe) : -1, pin = mi >= lim ? shown[mi] : null;
  const body = shown.length ? (pin ? tr(pin, mi + 1) : '') + shown.slice(0, lim).map(m => tr(m)).join('') : `<tr><td colspan="${NC}" class="edd-none">No company passes these filters — remove a pill above.</td></tr>`;
  const more = shown.length > EDD_SEA_LIM ? `<div class="edd-smore">${C.all
    ? `<button type="button" class="edd-pill x" data-edd-all="0">Show the first ${EDD_SEA_LIM}</button><span class="muted">all ${shown.length} shown</span>`
    : `<button type="button" class="edd-pill" data-edd-all="1">Show all ${shown.length}</button><span class="muted">showing the first ${lim}${pin ? ` · ${eddX(eddSym(pin.s))} (#${mi + 1} in this order) pinned on top` : ''}</span>`}</div>` : '';
  const mcol = C.menu && EDD_SEA_COLS.find(c => c.k === C.menu);
  return `<section class="cv-card edd-sea"><div class="blg-head"><h3>All covered companies <span class="muted">— click a row to open its ${eddUni() ? 'Financials quarter read' : 'Earnings page'}</span></h3><span class="muted edd-asof">${all.length} companies · to ${eddDate(EDD.idx.as_of)}</span></div>
    ${bar}<div class="blg-scroll"><table class="edd-mx"><thead><tr>${th}</tr></thead><tbody>${body}</tbody></table></div>${more}${mcol ? eddSeaMenuHtml(mcol, C, FX, all) : ''}</section>`;
}
function eddSeaMenuHtml(c, C, FX, all) {
  const secs = c.fx.map(id => {
    const fx = FX[id], sel = C.f[id] || [], pool = all.filter(m => eddSeaPass(m, C, FX, id)), cnt = new Map(), keys = new Set(sel);
    for (const m of pool) for (const v of new Set(fx.v(m))) cnt.set(v, (cnt.get(v) || 0) + 1);
    for (const m of all) for (const v of fx.v(m)) keys.add(v);
    const ks = [...keys], nm = k => String(fx.name ? fx.name(k) : k);
    if (fx.ord) { const oi = k => { const i = fx.ord.indexOf(k); return i < 0 ? 999 : i; }; ks.sort((a, b) => oi(a) - oi(b) || a.localeCompare(b)); }
    else if (fx.desc) ks.sort((a, b) => b.localeCompare(a));
    else if (fx.find) ks.sort((a, b) => nm(a).localeCompare(nm(b)));
    else ks.sort((a, b) => (cnt.get(b) || 0) - (cnt.get(a) || 0) || a.localeCompare(b));
    const opts = ks.map(k => { const n = cnt.get(k) || 0; return `<label class="edd-cm-o${n ? '' : ' zero'}" data-find="${eddX(nm(k).toLowerCase())}"><input type="checkbox" data-edd-tick="${id}" value="${eddX(k)}"${sel.includes(k) ? ' checked' : ''}><span>${eddX(nm(k))}</span><i>${n}</i></label>`; }).join('');
    return `<div class="edd-cm-sec"><div class="lab">${eddX(fx.lab)}${sel.length ? ` <button type="button" class="edd-cm-clr" data-edd-unf="${id}">clear</button>` : ''}</div>${fx.find ? '<input type="search" class="edd-cm-find" data-edd-find placeholder="find a company" aria-label="Find a company" autocomplete="off" spellcheck="false">' : ''}<div class="edd-cm-opts${fx.find || ks.length > 12 ? ' long' : ''}">${opts}</div></div>`;
  }).join('');
  const so = C.sort === c.k;
  return `<div class="edd-cm" id="edd-cm" role="dialog" aria-label="Sort and filter: ${eddX(c.lab)}"><div class="edd-cm-h"><b>${eddX(c.lab)}</b><button type="button" class="edd-cm-x" data-edd-cm="close" aria-label="Close (Esc)">✕</button></div>
    ${c.tip ? `<div class="edd-cm-def">${eddX(c.tip)}</div>` : ''}<div class="edd-cm-row"><button type="button" class="edd-chipb${so && C.dir > 0 ? ' on' : ''}" data-edd-cm="asc">↑ low → high</button><button type="button" class="edd-chipb${so && C.dir < 0 ? ' on' : ''}" data-edd-cm="desc">↓ high → low</button></div>${secs}</div>`;
}
/* Read-across and Coming up side by side (2026-11-28 short boards) */
function eddBotHtml() {
  const rd = eddTry(eddReadsHtml, ''), up = eddTry(eddUpcomingHtml, '');
  return rd && up ? `<div class="edd-2col edd-bot">${rd}${up}</div>` : rd + up;
}
function eddReadsHtml() {
  const rd = eddArr(EDD.idx.reads).slice(0, 14);
  if (!rd.length) return '';
  const mx = Math.max(1, ...rd.map(r => r.pos + r.neg + r.mixed)), K = 6;      // one line a row: the first K reporters, the rest on hover
  const cut = s => { s = String(s || ''); return s.length > 90 ? s.slice(0, 89) + '…' : s; };
  return `<section class="cv-card edd-reads"><div class="blg-head"><h3>Read-across <span class="muted">— what reporters said about other companies</span></h3><span class="edd-legend"><span><i class="sw pos"></i>positive</span><span><i class="sw mixed"></i>mixed</span><span><i class="sw neg"></i>negative</span></span></div>
    <div class="blg-scroll"><table class="edd-tbl edd-rdt"><thead><tr><th>About</th><th>Reads</th><th>From (hover for what was said)</th></tr></thead><tbody>${rd.map(r => {
      const tot = r.pos + r.neg + r.mixed, by = eddArr(r.by), rest = by.slice(K);
      return `<tr><td class="n">${eddCo(r.sym, r.name)}</td><td class="b"><span class="edd-rs" style="width:${(tot / mx * 100).toFixed(0)}%">${['pos', 'mixed', 'neg'].filter(k => r[k]).map(k => `<i class="${k}" style="flex:${r[k]}">${r[k]}</i>`).join('')}</span></td>
        <td class="fr">${by.slice(0, K).map(b => `<span class="edd-from ${eddX(b.dir)}" data-tip="${eddX(`${b.from}: ${b.read || ''}`)}">${eddX(eddSym(b.from))}</span>`).join(' ')}${rest.length ? ` <span class="edd-fmore" data-tip="${eddX(rest.map(b => `${eddSym(b.from)} (${b.dir || '—'}): ${cut(b.read)}`).join(' · '))}">+${rest.length}</span>` : ''}</td></tr>`;
    }).join('')}</tbody></table></div></section>`;
}
function eddUpcomingHtml() {
  const up = eddArr(EDD.idx.upcoming).filter(u => u && !(eddDaysAgo(u.date) > 0));   // already reported (the index is older than today): not coming up
  if (!up.length) return '';
  const ses = s => (s === 'after_close' ? 'after close' : s === 'before_open' ? 'before open' : s === 'during_market' ? 'in session' : '');
  return `<section class="cv-card edd-up"><div class="blg-head"><h3>Coming up <span class="muted">— reports in the next 30 days</span></h3><span class="muted edd-asof">Product Lab names · covered names · the 50 largest US listings</span></div>
    <div class="blg-scroll"><table class="edd-tbl"><thead><tr><th>Date</th><th>Company</th><th>Quarter</th><th>Why listed</th></tr></thead><tbody>${up.map(u => `<tr><td class="dt"><b>${eddDate(u.date, true)}</b> <span class="muted">${ses(u.session)}</span>${u.est ? ' <span class="muted" data-tip="date estimated by the ledger, not yet confirmed">~</span>' : ''}</td><td class="n">${eddCo(u.s, u.name)}</td><td class="muted">${u.fp ? eddWhen(u.fp) : ''}${u.end ? ` · to ${eddDate(u.end)}` : ''}</td><td class="muted">${eddX(u.why || '')}</td></tr>`).join('')}</tbody></table></div></section>`;
}

/* ═══════════════════ light Numbers (no deep dive): TradingView only ═══════════════════ */
function eddFinBlock(F) {                          // = build_earnings_dd.fin_block for the shard's own latest quarter (OLDEST → NEWEST)
  const q = F && F.q, ql = F && F.ql;
  if (!q || !Array.isArray(q.rev) || !Array.isArray(ql)) return null;
  const n = Math.min(12, ql.length, q.rev.length);
  if (n < 1) return null;
  const ser = k => { const a = Array.isArray(q[k]) ? q[k] : [], o = []; for (let i = n - 1; i >= 0; i--) o.push(eddFin(a[i]) ? a[i] : null); return o; };
  const rev = ser('rev'), gp = ser('gp'), ni = ser('ni'), eps = ser('eps'), fcf = ser('fcf'), capex = ser('capex');
  const div = (a, b) => (eddFin(a) && eddFin(b) && b > 0 ? a / b * 100 : null);
  const pct = (a, b) => (eddFin(a) && eddFin(b) && b > 0 && a >= 0 ? (a / b - 1) * 100 : null);
  const ref = F.sh;
  const shOf = (x, e, r) => {                      // = implied_shares: ni ÷ eps only when both are sane
    if (!eddFin(x) || !eddFin(e) || Math.abs(e) < 0.02 || x === 0 || (x > 0) !== (e > 0)) return null;
    if (eddFin(r) && r > 0 && Math.abs(x) < 0.005 * r) return null;
    const v = x / e;
    return v <= 0 || (eddFin(ref) && ref > 0 && !(v >= ref / 3 && v <= ref * 3)) ? null : v;
  };
  const sh = ni.map((x, i) => shOf(x, eps[i], rev[i]));
  const l4 = a => (n >= 4 && a.slice(-4).every(eddFin) ? a.slice(-4).reduce((t, v) => t + v, 0) : null);
  const tf = l4(fcf), tn = l4(ni), est = eddObj(F.est);
  return {
    ql: ql.slice(0, n).reverse(), qf: Array.isArray(F.qf) ? F.qf.slice(0, n).reverse() : null, cur: F.cur, rev, gp, ni, eps, fcf, capex,
    gm: gp.map((g, i) => div(g, rev[i])), nm: ni.map((x, i) => div(x, rev[i])), fcfm: fcf.map((x, i) => div(x, rev[i])),
    rev_yoy: rev.map((r, i) => (i >= 4 ? pct(r, rev[i - 4]) : null)), sh, sh_yoy: sh.map((v, i) => (i >= 4 ? pct(v, sh[i - 4]) : null)),
    ttm_fcf: tf, ttm_ni: tn, fcf_ni: eddFin(tf) && eddFin(tn) && tn !== 0 ? tf / tn : null, rel: F.rel, qe: F.qe,
    est: { rev_surp: est.rev_surp, eps_surp: est.eps_surp },
  };
}
function eddStatus(S) {                            // why there is no researched deep dive, and what happens next
  const ix = EDD.idx || {}, s = S.symbol, sym = eddSym(s), uni = eddArr(ix.uni), due = ix.due && ix.due[s], nx = ix.next && ix.next[s];
  const u = eddUni();
  if (due) return { k: 'queued', cls: 'chip-amber', line: `${sym} reported ${due.fp ? eddWhen(due.fp) + ' ' : ''}on ${eddDate(due.report)} and its deep dive is queued — research runs in batches after each report. ${u ? 'The Quarter read appears when it lands; the statements, Street figures and reaction are TradingView\'s meanwhile.' : 'Management, Targets & contracts and Risks & scenarios fill in when it lands; Numbers already shows TradingView\'s figures.'}` };
  if (uni.includes(s)) return { k: 'after next report', cls: 'chip-blue', line: `${sym} is on the research list; its deep dive is written after its next report${nx ? ` (${eddDate(nx[0])})` : ''}. ${u ? 'The statements, Street figures and reaction are TradingView\'s meanwhile.' : 'Numbers shows TradingView\'s figures meanwhile.'}` };
  return { k: 'not on the research list', cls: 'chip-grey', line: `Deep dives cover the ${uni.length || ''} AI and tech companies on the research list; ${sym} is not one of them${u ? ', so there is no Quarter read. Its statements, Street figures and reaction come from TradingView.' : ', so Management, Targets and Risks stay empty. Numbers and the market reaction come from TradingView.'}` };
}
function eddNumLiteHtml(S) {
  const F = EDD.fin[S.symbol], fb = eddFinBlock(F), ix = EDD.idx || {}, rx = ix.rxl && ix.rxl[S.symbol], st = eddStatus(S);
  const strip = `<div class="edd-lstat">${eddChip(st.k, st.cls)}<span>${eddX(st.line)}</span></div>`;
  if (!fb) return strip + '<p class="cv-note">No quarterly statements on the Cockpit for this listing.</p>';
  const L = fb.rev.length - 1, lab = (fb.qf && fb.qf[L]) || fb.ql[L], cur = fb.cur, at = (a, i) => (i >= 0 && eddFin(a[i]) ? a[i] : null);
  const qoq = (a) => { const x = at(a, L), y = at(a, L - 1); return eddFin(x) && eddFin(y) && y > 0 ? (x / y - 1) * 100 : null; };
  const pp = (a) => { const x = at(a, L), y = at(a, L - 4); return eddFin(x) && eddFin(y) ? `<span class="${eddUpDn(x - y)}">${eddMinus((x - y > 0 ? '+' : '') + (x - y).toFixed(1))} pt</span> y/y` : ''; };
  const yq = (y, q) => [eddFin(y) ? `<span class="${eddUpDn(y)}">${eddPct(y)}</span> y/y` : '', eddFin(q) ? `<span class="${eddUpDn(q)}">${eddPct(q)}</span> q/q` : ''].filter(Boolean).join(' · ');
  const street = v => (eddFin(v) ? `<div class="edd-street" data-tip="TradingView's consensus surprise for this quarter">Street ${Math.abs(v) > 300 ? 'n/m' : eddPct(v)}</div>` : '');
  const tile = (k, v, sub, extra, tip) => (v === null ? '' : `<div class="cv-tile edd-tile"${tip ? ` data-tip="${eddX(tip)}"` : ''}><div class="k">${k}</div><div class="v">${v}</div><div class="s">${sub || '&nbsp;'}</div>${extra || ''}</div>`);
  const ccy = cur && cur !== 'USD' ? cur + ' ' : '$', money = v => (v < 0 ? '−' : '') + ccy + Math.abs(v).toFixed(2), eps = at(fb.eps, L), eps0 = at(fb.eps, L - 4), cx = at(fb.capex, L), r = at(fb.rev, L);
  const mg = (a) => (eddFin(at(a, L)) ? eddPct(at(a, L), 1, false) : null);
  const tiles = [
    tile('Revenue', eddFin(r) ? eddMoney(r, cur) : null, yq(at(fb.rev_yoy, L), qoq(fb.rev)), street(fb.est.rev_surp)),
    tile('EPS', eddFin(eps) ? money(eps) : null, eddFin(eps0) ? `year ago ${money(eps0)}` : '', street(fb.est.eps_surp), 'Reported (GAAP) earnings per share, TradingView'),
    tile('Gross margin', mg(fb.gm), pp(fb.gm)), tile('Net margin', mg(fb.nm), pp(fb.nm)),
    tile('FCF margin', mg(fb.fcfm), eddFin(at(fb.fcf, L)) ? `free cash flow ${eddMoney(at(fb.fcf, L), cur)}` : '', '', 'Operating cash flow minus capital spending, as % of revenue'),
    tile('Capex / revenue', eddFin(cx) && cx !== 0 && eddFin(r) && r > 0 ? eddPct(Math.abs(cx) / r * 100, 0, false) : null, eddFin(cx) ? `capex ${eddMoney(Math.abs(cx), cur)}` : '', '', 'Capital spending in the quarter as a share of revenue'),
  ].join('');
  return [strip,
    `<section class="cv-card edd-lnum"><div class="blg-head"><h3>${eddX(lab || '')} <span class="muted">— latest quarter${fb.rel ? `, reported ${eddDate(fb.rel)}` : ''} · TradingView figures</span></h3></div><div class="cv-tiles edd-tiles">${tiles}</div>
      <p class="muted edd-lnote">The researched parts — segments, the company's own KPIs, guidance old → new, the GAAP → adjusted bridge and backlog — arrive with the deep dive.</p></section>`,
    `<section class="cv-card edd-rev"><div class="blg-head"><h3>Revenue &amp; margins <span class="muted">— 12 quarters, TradingView</span></h3></div><div class="edd-revchart" id="edd-revchart"></div></section>`,
    eddTry(() => eddQualityHtml({ tv: { fin: fb, q: rx && rx.q } }), ''),
  ].join('');
}

/* ═══════════════════ light card (no deep dive) ═══════════════════ */
function eddLiteHtml(S) {
  const ix = EDD.idx, F = EDD.fin[S.symbol], rx = ix && ix.rxl && ix.rxl[S.symbol], nx = ix && ix.next && ix.next[S.symbol];
  const last = (rx && rx.report) || (F && F.rel), next = (nx && nx[0]) || (F && F.nxt);
  const cos = ix ? eddArr(ix.season).map(r => eddChipRow(r.s, r)).join('') : '', st = eddStatus(S);
  return `<section class="cv-card cv-verdict edd-lite"><div class="blg-pills edd-pills"><span class="lab">Deep dive</span>${eddChip(st.k, st.cls, st.line)}
      <span class="lab">Last report</span>${last ? `<b>${eddDate(last)}</b>${rx && rx.fp ? ` <span class="muted">${eddWhen(rx.fp)}</span>` : ''}` : '—'}<span class="lab">Next</span>${next ? `<b>${eddDate(next)}</b>` : '—'}</div>
    <p class="edd-lline">${eddX(st.line)}</p>
    ${rx ? `<div class="edd-litepart"><div class="lab">Market reaction to the last report</div>${eddRxHtml(rx, true)}</div>` : ''}
    <div class="edd-litepart"><div class="lab">Revenue &amp; margins · TradingView</div><div class="edd-revchart" id="edd-revchart"></div></div>
    ${cos ? `<div class="edd-litepart"><div class="lab">Deep dives so far</div><div class="edd-cos">${cos}</div><p class="cv-note">See them side by side on <a href="#" data-edd-pg="season">Season</a>.</p></div>` : ''}</section>`;
}

/* ═══════════════════ one tab (2026-11-28): the earnings views inside Financials ═══════════════════
   company_fin.js owns the chip line and asks for a view (finTab); this part paints it into #cv-edd-more. */
const eddUni = () => typeof finTab === 'function' && typeof FIN === 'object' && !!FIN;
const EDD_RPAGES = [['sum', 'The quarter'], ['num', 'Numbers'], ['mgmt', 'Management'], ['tgt', 'Targets & contracts'], ['risk', 'Risks & scenarios']];
const EDD_RTIP = {
  sum: 'The verdict, the headline numbers against the company’s own guide, what was stressed and what was played down, the top risks, the cases and the market’s reaction',
  num: 'Segments, the company’s own KPIs and the GAAP → adjusted bridge (revenue and margins over time are on the Summary charts, guidance on Guidance)',
  mgmt: 'Who said what: verbatim quotes by speaker, where the airtime went, every analyst question and how well it was answered, words that appeared or vanished',
  tgt: 'The promises ledger (each target, when it was set, when it is due, where it stands), the milestone timeline, the contracts and the backlog',
  risk: 'The risks by severity × probability, and the best / base / worst case in operating terms with the signals that would tell you which is unfolding',
};
function eddRpgHas(Q) {                            // which quarter-read pages have something to show
  const n = k => eddArr(Q[k]).length, br = eddObj(Q.bridge), lg = eddObj(Q.language);
  return {
    sum: true, num: n('segments') + n('kpis') > 0 || (eddFin(br.gaap) && eddFin(br.adj)),
    mgmt: n('said') + n('qa') + n('topics') + n('speakers') > 0 || eddArr(lg.new).length + eddArr(lg.gone).length > 0,
    tgt: n('targets') + n('milestones') + n('contracts') > 0 || eddFin(eddObj(Q.backlog).v), risk: n('risks') + eddArr(eddObj(Q.scenarios).cases).length > 0,
  };
}
function eddMore() {                               // the Financials pane's earnings box: the element right after #cv-edd
  const box = document.getElementById('cv-edd'), n = box && box.nextElementSibling;   // (the boards' wrappers share its id)
  return n && n.id === 'cv-edd-more' ? n : null;
}
function eddWrap(box) {                            // the earnings views' box, right after the (hidden) #cv-edd card
  let wrap = eddMore();
  if (!wrap) { wrap = document.createElement('div'); wrap.id = 'cv-edd-more'; box.after(wrap); }
  return wrap;
}
/* the quarter read's own chip row: its pages, the quarter picker, when it was reported, the evidence, the documents */
function eddReadNavHtml(P, Q, pg) {
  const h = eddRpgHas(Q), cnt = { num: eddArr(Q.kpis).length + eddArr(Q.segments).length, mgmt: eddArr(Q.said).length, tgt: eddArr(Q.targets).length + eddArr(Q.contracts).length, risk: eddArr(Q.risks).length };
  const tabs = EDD_RPAGES.filter(([id]) => h[id]).map(([id, lab]) => `<button type="button" role="tab" data-edd-pg="${id}" class="${id === pg ? 'on' : ''}" aria-selected="${id === pg}" data-tip="${eddX(EDD_RTIP[id])}">${lab}${cnt[id] ? `<span class="n">${cnt[id]}</span>` : ''}</button>`).join('');
  const q = eddObj(Q.q), lk = eddObj(Q.links), rx = eddObj(eddObj(Q.tv).rx), rep = q.report || rx.report;
  const ses = rx.session === 'after_close' ? 'after the close' : rx.session === 'before_open' ? 'before the open' : rx.session === 'during_market' ? 'during the session' : '';
  const links = [['release', 'release'], ['deck', 'deck'], ['transcript', 'transcript'], ['filing', '10-Q'], ['webcast', 'webcast'], ['ir', 'IR']]
    .filter(([k]) => lk[k]).map(([k, lab]) => `<a class="edd-lk" href="${eddX(lk[k])}" target="_blank" rel="noopener">${lab} ↗</a>`).join('');
  const qs = P.quarters.length > 1 ? `<span class="edd-qpick" role="group" aria-label="Quarter">${P.quarters.map((x, i) => `<button type="button" data-edd-q="${i}" class="${i === EDD.qi ? 'on' : ''}">${eddX(eddObj(x.q).label || eddObj(x.q).end)}</button>`).join('')}</span>` : `<b class="edd-ql">${eddX(q.label || '')}</b>`;
  return `<div class="edd-rnav"><div class="cmp-seg edd-rtabs" role="tablist" aria-label="Quarter read pages">${tabs}</div>
    <div class="edd-rmeta">${eddTxtSwitch()}${qs}<span class="muted" data-tip="${eddX(`Quarter to ${eddDate(q.end)}${q.fy_note ? ' (' + q.fy_note + ')' : ''}${rep ? `, reported ${eddDate(rep)}${ses ? ' ' + ses : ''}` : ''}; deep dive written ${eddDate(Q.as_of)} from the release, the call transcript and the filing`)}">to ${eddDate(q.end, true)}${rep ? ` · reported ${eddDate(rep, true)}` : ''}</span>${eddConf(Q.conf)}${links ? `<span class="edd-lks">${links}</span>` : ''}</div></div>`;
}
/* the forensic scorecard as one line on The quarter (the full grid sits on Quality tests) */
function eddFlagsLine(Q) {
  const m = eddFlagMap(Q), W = { r: 3, a: 2, g: 1, n: 0 }, n = { r: 0, a: 0, g: 0 };
  EDD_FLAGS.forEach(([id]) => { const x = m[id] || {}, r = x.res && x.res.r, c = x.comp && x.comp.r, w = (W[c] || 0) > (W[r] || 0) ? c : r; if (n[w] !== undefined) n[w]++; });
  if (!n.r && !n.a && !n.g) return '';
  return `<p class="edd-flline"><span class="lab">Red flags</span><b class="r">${n.r} red</b> · <b class="a">${n.a} watch</b> · <b class="g">${n.g} clean</b> <span class="muted">of 12 forensic tests</span> <a href="#" data-fintab="qual">the scorecard and the balance-sheet tests →</a></p>`;
}
/* the deep dive's numbered sources, for the tab's one footer (the ids stay: a source chip opens and scrolls to its line) */
function eddSourcesList(Q) {
  const ss = eddArr(Q && Q.sources);
  if (!ss.length && !(Q && Q.notes)) return '';
  return `<details id="edd-srcs" class="edd-sources edd-srcd"><summary>+ Deep-dive sources (${ss.length})${Q.notes ? ' · caveats' : ''}</summary>
    ${Q.notes ? `<p class="cv-note">${eddX(Q.notes)}</p>` : ''}
    <ol>${ss.map(s => `<li id="edd-s${eddX(s.id)}" value="${eddX(s.id)}"><a href="${eddX(s.u || '#')}" target="_blank" rel="noopener">${eddX(s.t || s.u)}</a><span class="muted">${s.kind ? ' · ' + eddX(s.kind) : ''}${s.d ? ' · ' + eddDate(s.d) : ''} · ${eddX(eddHost(s.u))}</span></li>`).join('')}</ol></details>`;
}
/* Quality tests: the growth-quality page, then the forensic scorecard and the quality-of-earnings ranks */
function eddQualParts(S, Q) {
  const out = [], on = typeof egpPageHtml === 'function' && typeof egpOn === 'function' && !!eddTry(egpOn, false);
  const tested = on && typeof EGP === 'object' && EGP && EGP.idx && typeof egpKeyFor === 'function' ? !!eddTry(() => egpKeyFor(S), null) : null;
  if (on && tested !== false) out.push(eddTry(() => egpPageHtml(S), ''));      // tested, or its index is still loading
  const rx = EDD.idx && EDD.idx.rxl ? EDD.idx.rxl[S.symbol] : null;
  const fl = Q ? eddTry(() => eddFlagsHtml(Q), '') : '', qy = eddTry(() => eddQualityHtml(Q || { tv: { fin: eddFinBlock(EDD.fin[S.symbol]), q: rx && rx.q } }), '');
  out.push(fl, qy);                                // the forensic scorecard, then the quality ranks (stacked: side by side the ranks grow taller)
  if (!out.some(Boolean) && on) out.push(eddTry(() => egpPageHtml(S), ''));   // nothing at all: the "not tested" card says why
  return out;
}
/* company_fin.js switched the view (or the company): paint the earnings part, or a skeleton while its data loads */
function eddShowTab() {
  const box = document.getElementById('cv-edd');
  if (!box) return;
  box.hidden = true;
  const S = EDD.S, ready = S && typeof FIN === 'object' && FIN && FIN.S && S.symbol === FIN.S.symbol && EDD.idx !== undefined;
  if (ready) { eddTry(eddPaint); return; }
  const wrap = eddWrap(box), t = finTab(), need = t === 'qual' || t === 'read';
  wrap.innerHTML = need ? '<div class="cv-skel">Loading the earnings data…</div>' : '';
  wrap.hidden = !need;
}
function eddPaintUni(box, S) {
  box.hidden = true;
  const wrap = eddWrap(box);
  const key = eddKeyFor(S), P = key ? EDD.co[key] : null, has = !!P, loading = !!key && EDD.co[key] === undefined;
  EDD.sym = has ? key : null;
  if (has && EDD.qi >= P.quarters.length) EDD.qi = 0;
  const tab = typeof FIN === 'object' && FIN && FIN.S && FIN.S.symbol === S.symbol ? finTab() : 'none';
  const Q = has ? eddQ() : null;
  let parts = [];
  if (tab === 'qual') { EDD.pg = 'gaps'; parts = eddQualParts(S, Q); }
  else if (tab === 'read') {
    if (has) {
      const pg = eddRpgHas(Q)[EDD.rpg] ? EDD.rpg : 'sum';
      const page = { sum: eddSummaryHtml, num: eddNumbersHtml, mgmt: eddMgmtHtml, tgt: eddTargetsPageHtml, risk: eddRiskPageHtml }[pg];
      EDD.pg = pg;
      parts = [eddTry(() => eddReadNavHtml(P, Q, pg), ''), eddTry(() => page(S, P, Q), '<p class="cv-note">This page could not be built.</p>')];
    } else if (loading) { EDD.pg = 'sum'; parts = ['<div class="cv-skel">Loading the deep dive…</div>']; }
  } else if (tab === 'guide') { EDD.pg = 'guide'; if (has) parts = [eddTry(() => eddGuideHtml(Q), '')]; }
  else EDD.pg = 'none';
  const html = parts.filter(Boolean).join('');
  wrap.innerHTML = html;
  wrap.hidden = !html;
  if (wrap.classList) wrap.classList.toggle('edd-all', eddTxt() === 'all');   // Text ▸ On opens every item's research text (2026-11-28)
  eddBind(wrap);
  if (html) requestAnimationFrame(() => eddRedraw());
  if (typeof finHeadRefresh === 'function') eddTry(finHeadRefresh);
}
function eddKeepInView() {                         // a page switch inside the quarter read keeps its chip row on screen
  const el = typeof CV === 'object' && CV ? CV.el : null, box = eddMore();
  if (!el || !box) return;
  const bar = el.querySelector('.cv-top'), y = box.getBoundingClientRect().top - el.getBoundingClientRect().top + el.scrollTop - (bar ? bar.offsetHeight : 0) - 6;
  if (el.scrollTop > y) el.scrollTop = Math.max(0, y);
}

/* ═══════════════════ All companies boards (2026-11-28 PM addendum) ═══════════════════
   The two cross-company pages leave the Financials tab for company.js's All companies tab (&sec=market): this module
   registers them in window.CV_BOARDS — Earnings season (order 10) and Gap board (20, earnings_gaps.js) — and company.js
   calls render(el, S) into an empty div when a board is first shown or the company changes, redraw() on show.
   The board sits in a wrapper that also carries id="cv-edd-more" (a second element with that id, by design): the
   #cv-edd-more-scoped rules in company_earnings.css / earnings_gaps.css and earnings_gaps.js's own repaint lookups
   ('#cv-edd-more .egp-brd') then work unchanged; this module finds its Financials box through #cv-edd (eddMore).
   S's row is highlighted by a small <style> scoped to the board, so it survives the boards' own repaints. A row or a
   company chip opens that company on its Financials — Season → the quarter read, Gap board → the quality tests.
   Short boards (2026-11-28, owner: "shorten them"): every row one line; Season shows its first EDD_SEA_LIM rows + Show all,
   the Gap board its first EGP_LIM + Show more; the open company's row is pinned on top when the order puts it further
   down (EDD.seaMe / egpSetMe, set here before painting). */
const EDD_BOARD = {};                              // id -> {el, S}: the element company.js gave render(), the company then open
function eddMeStyle(id, key) {
  if (!key) return '';
  const k = String(key).replace(/["\\]/g, '\\$&'), bg = 'background:color-mix(in srgb,var(--accent) 10%,transparent)';
  return id === 'season'
    ? `<style>[data-edd-board="season"] tr[data-edd-row="${k}"]>td,[data-edd-board="season"] li[data-edd-row="${k}"]{${bg}}</style>`
    : `<style>[data-edd-board="gapb"] tr[data-egp-row="${k}"]>td,[data-edd-board="gapb"] li[data-egp-row="${k}"]{${bg}}</style>`;
}
/* the inside of a board's wrapper (null = its data is still loading) */
function eddBoardHtml(id, S) {
  if (id === 'season') {
    if (EDD.idx === undefined) return null;
    const key = S ? eddTry(() => eddKeyFor(S), null) : null, sym = S && S.symbol ? S.symbol : null;
    if (EDD.sea && EDD.seaS !== sym) EDD.sea.all = false;     // another company: back to the first rows
    EDD.seaMe = key || null; EDD.seaS = sym;                  // its row is pinned on top when the order puts it further down
    return eddMeStyle('season', key) + eddTry(() => eddSeasonHtml(), '');
  }
  if (typeof egpBoardHtml !== 'function' || typeof EGP !== 'object' || !EGP) return '<section class="cv-card"><p class="cv-note">The gap board is not on this build.</p></section>';
  if (EGP.idx === undefined) return null;
  const key = S && EGP.idx && typeof egpKeyFor === 'function' ? eddTry(() => egpKeyFor(S), null) : null;
  if (typeof egpSetMe === 'function') eddTry(() => egpSetMe(S, key));   // its KPI card, and its row pinned on top
  return eddMeStyle('gapb', key) + eddTry(() => egpBoardHtml(), '');
}
function eddBoardRender(id, el, S) {
  if (!el) return;
  EDD_BOARD[id] = { el, S: S || null };
  let w = el.querySelector(':scope > .edd-board');
  if (!w) { el.innerHTML = `<div id="cv-edd-more" class="edd-board" data-edd-board="${id}"></div>`; w = el.firstElementChild; }
  const html = eddBoardHtml(id, S);
  if (html === null) {                             // load first, then paint (whichever company is open by then)
    w.innerHTML = `<div class="cv-skel">Loading the ${id === 'season' ? 'earnings season' : 'gap board'}…</div>`;
    const load = id === 'season' ? eddLoadIdx() : egpLoadIdx();
    load.then(() => { const b = EDD_BOARD[id]; if (b && b.el === el && el.isConnected) eddBoardRender(id, el, b.S); });
    return;
  }
  w.innerHTML = html;
  if (id === 'season') { eddBind(w); eddSeaPlace(w.querySelector('.edd-sea')); }
}
/* a market-wide board asked for from inside Financials (a link, an old page id): company.js handles data-cvboard */
function eddOpenBoard(id) {
  if (typeof cvOpenBoard === 'function') { cvOpenBoard(id); return; }
  try { localStorage.setItem('cv.board', id); } catch (e) { /* storage blocked */ }
  const host = typeof CV === 'object' && CV && CV.el ? CV.el : (typeof document !== 'undefined' ? document.body : null);
  if (!host) return;
  const a = document.createElement('a');
  a.dataset.cvboard = id; a.hidden = true; host.appendChild(a); a.click(); a.remove();
}
/* capture, registered before earnings_gaps.js's own handler: a company opened from a board lands on its Financials */
function eddBoardNav(e) {
  const t = e.target && e.target.closest ? e.target : null, board = t && t.closest('[data-edd-board]');
  if (!board || typeof CV !== 'object' || !CV) return;
  const go = t.closest('[data-cvgo]'), row = go ? null : t.closest('tr[data-egp-row], [data-edd-row]');
  if (!go && !(row && !row.classList.contains('off') && !t.closest('a, button, input, label, select'))) return;
  const sym = go ? go.dataset.cvgo : (row.dataset.egpRow || row.dataset.eddRow);
  if (!sym) return;
  const wish = board.dataset.eddBoard === 'gapb' ? 'qual' : 'read';
  if (CV.S && CV.S.symbol === sym) {               // the company already open: switch to its Financials view here
    e.preventDefault(); e.stopImmediatePropagation();
    if (wish === 'read') EDD.rpg = 'sum';
    if (typeof FIN === 'object' && FIN) { FIN.tab = wish; FIN.want = null; }
    if (typeof cvSetSec === 'function') cvSetSec('financials');
    if (typeof finGo === 'function') finGo(wish, true);
    return;
  }
  CV.sec = 'financials';                           // cvGo keeps the section: open the other company on Financials
  EDD.nextPg = wish === 'qual' ? 'gaps' : 'sum';
}
if (typeof window !== 'undefined') {
  window.CV_BOARDS = window.CV_BOARDS || [];
  if (!window.CV_BOARDS.some(b => b && b.id === 'season')) {
    window.CV_BOARDS.push({
      id: 'season', label: 'Earnings season', order: 10,
      count: () => (EDD.idx && eddFin(EDD.idx.n) ? String(EDD.idx.n) : ''),
      render(el, S) { eddBoardRender('season', el, S); },
      redraw() { const b = EDD_BOARD.season; if (b && b.el) eddSeaPlace(b.el.querySelector('.edd-sea')); },
    }, {
      id: 'gapb', label: 'Gap board', order: 20,
      count: () => (typeof EGP === 'object' && EGP && EGP.idx && eddFin(EGP.idx.n) ? EGP.idx.n.toLocaleString('en-US') : ''),
      render(el, S) { eddBoardRender('gapb', el, S); },
      redraw() { if (typeof egpRedraw === 'function') eddTry(() => egpRedraw()); },   // re-places the board's open column menu
    });
  }
}
if (typeof document !== 'undefined') document.addEventListener('click', eddBoardNav, true);

/* ═══════════════════ paint · render · redraw · bind ═══════════════════ */
function eddPaint() {
  const box = document.getElementById('cv-edd'), S = EDD.S;
  if (!box || !S) return;
  if (eddUni()) { eddPaintUni(box, S); return; }
  const key = eddKeyFor(S), P = key ? EDD.co[key] : null, has = !!P;
  EDD.sym = has ? key : null;
  if (has && EDD.qi >= P.quarters.length) EDD.qi = 0;
  const nchip = document.getElementById('cv-n-earnings');
  if (nchip) { const r = key && eddRow(key); nchip.textContent = r && r.grade ? r.grade : ''; }
  let pg = EDD_PAGES.some(p => p[0] === EDD.pg) && eddPgOk(EDD.pg) ? EDD.pg : 'sum';
  const lite = !has && !!eddFinBlock(EDD.fin[S.symbol]);
  if (!has && pg !== 'season' && pg !== 'gaps' && pg !== 'gapb' && !(pg === 'num' && lite)) pg = 'sum';
  EDD.pg = pg;
  box.innerHTML = eddHeadHtml(S, has ? key : null) + eddTry(() => eddPagesNav(S, pg, has), '');
  const Q = has ? eddQ() : null;
  let parts;
  if (pg === 'gaps') parts = [eddTry(() => egpPageHtml(S), '')];
  else if (pg === 'gapb') parts = [eddTry(() => egpBoardHtml(), '')];
  else if (pg === 'season') parts = [eddTry(() => eddSeasonHtml(), '')];
  else if (!has) parts = [eddTry(() => (pg === 'num' ? eddNumLiteHtml(S) : eddLiteHtml(S)), '')];
  else {
    const page = { sum: eddSummaryHtml, num: eddNumbersHtml, mgmt: eddMgmtHtml, tgt: eddTargetsPageHtml, risk: eddRiskPageHtml }[pg] || eddSummaryHtml;
    parts = [eddTry(() => eddCoHead(P, Q), ''), eddTry(() => page(S, P, Q), '<p class="cv-note">This page could not be built.</p>'), eddTry(() => eddSourcesHtml(Q), '')];
  }
  let wrap = document.getElementById('cv-edd-more');
  if (!wrap) { wrap = document.createElement('div'); wrap.id = 'cv-edd-more'; box.after(wrap); }
  wrap.innerHTML = parts.join('');
  if (wrap.classList) wrap.classList.toggle('edd-all', eddTxt() === 'all');
  eddBind(box); eddBind(wrap);
  if (pg === 'season') eddSeaPlace(wrap.querySelector('.edd-sea')); else if (EDD.sea) EDD.sea.menu = null;
  requestAnimationFrame(() => eddRedraw());
}
function eddRedraw() {
  const wrap = eddUni() ? eddMore() : document.getElementById('cv-edd-more');
  if (!EDD.S || !wrap) return;
  if (wrap.hidden || wrap.offsetParent === null) return;  // pane or view hidden: drawn when shown (cvShowPane calls this again)
  const Q = eddQ();
  if (document.getElementById('edd-revchart')) eddTry(() => eddDrawRev('edd-revchart', Q ? eddFinSeries(eddObj(Q.tv).fin, eddObj(Q.q).end) : eddFinFromShard(EDD.fin[EDD.S.symbol])));
  eddTry(eddDrawSeg); eddTry(eddDrawTl);
  if (typeof egpRedraw === 'function') eddTry(egpRedraw);
}
function eddGoPage(pg) {
  if (EDD.S && eddUni()) {                         // one tab: the old page ids map onto the Financials views
    if (pg === 'gapb' || pg === 'season') { eddOpenBoard(pg); return; }   // market-wide boards: the All companies tab
    if (pg === 'gaps') { if (typeof CV === 'object' && CV && CV.sec !== 'financials' && typeof cvSetSec === 'function') cvSetSec('financials'); finGo('qual'); return; }
    if (!EDD_RPAGES.some(p => p[0] === pg)) return;
    EDD.rpg = pg; eddLsSet(EDD_LS, pg);
    if (finTab() !== 'read') { finGo('read'); return; }
    eddTry(eddPaint);
    eddKeepInView();
    return;
  }
  if (!EDD.S || !EDD_PAGES.some(p => p[0] === pg) || !eddPgOk(pg)) return;
  EDD.pg = pg; eddLsSet(EDD_LS, pg);
  eddTry(eddPaint);
  const el = typeof CV === 'object' && CV ? CV.el : null, box = document.getElementById('cv-edd');
  if (el && box) {
    const bar = el.querySelector('.cv-top'), y = box.getBoundingClientRect().top - el.getBoundingClientRect().top + el.scrollTop - (bar ? bar.offsetHeight : 0) - 6;
    if (el.scrollTop > y) el.scrollTop = Math.max(0, y);
  }
}
/* the Season column menu hangs under its header cell, inside the card but outside the table's scroll box */
function eddSeaPlace(sec) {
  const C = EDD.sea, m = sec && sec.querySelector('#edd-cm');
  if (!m || !C || !C.menu) return;
  const th = sec.querySelector(`th[data-col="${C.menu}"]`); if (!th) return;
  const b = sec.getBoundingClientRect(), h = th.getBoundingClientRect();
  m.style.left = Math.max(0, Math.min(h.left - b.left, b.width - m.offsetWidth - 2)) + 'px';
  m.style.top = (h.bottom - b.top + 2) + 'px';
}
function eddSeaRepaint(focusSel) {
  const sec = document.querySelector('#cv-edd-more .edd-sea');
  if (!sec || !EDD.idx) { const b = EDD_BOARD.season; if (b && b.el) eddBoardRender('season', b.el, b.S); else eddTry(eddPaint); return; }
  const ol = sec.querySelector('.edd-cm-opts.long'), top = ol ? ol.scrollTop : 0, tw = sec.querySelector('.blg-scroll'), left = tw ? tw.scrollLeft : 0;
  const tmp = document.createElement('div');
  tmp.innerHTML = eddTry(() => eddSeaMatrixHtml(eddSeaModel()), '');
  const nu = tmp.firstElementChild; if (!nu) return;
  sec.replaceWith(nu);
  const tw2 = nu.querySelector('.blg-scroll'); if (tw2) tw2.scrollLeft = left;
  eddSeaPlace(nu);
  const ol2 = nu.querySelector('.edd-cm-opts.long'); if (ol2) ol2.scrollTop = top;
  const f = focusSel && nu.querySelector(focusSel);
  if (f) f.focus({ preventScroll: true });
}
function eddClick(e) {
  const t = e.target && e.target.closest ? e.target : null;
  if (!t) return;
  const ft = t.closest('[data-fintab]');
  if (ft && eddUni()) { e.preventDefault(); finGo(ft.dataset.fintab); return; }
  const tp = t.closest('[data-edd-tap]');
  if (tp) {                                          // an item's picture / label: open its research text in place
    const it = tp.closest('.edd-tap'); if (!it) return;
    tp.setAttribute('aria-expanded', String(it.classList.toggle('open')));
    return;
  }
  const rsel = t.closest('[data-edd-rsel]');
  if (rsel) {                                        // a bubble on the risk matrix opens its row
    const it = (rsel.closest('.cv-card') || document).querySelector(`.edd-rkr[data-n="${+rsel.dataset.eddRsel || 0}"]`);
    if (it) { it.classList.add('open'); const b = it.querySelector('[data-edd-tap]'); if (b) b.setAttribute('aria-expanded', 'true'); if (it.scrollIntoView) it.scrollIntoView({ block: 'nearest' }); }
    return;
  }
  const tx = t.closest('[data-edd-txt]');
  if (tx) { eddTxtSet(tx.dataset.eddTxt === 'all' ? 'all' : 'pic'); return; }
  const go = t.closest('[data-edd-go], [data-edd-row] [data-cvgo]'), row = t.closest('[data-edd-row]');
  if (go) { EDD.nextPg = 'sum'; return; }                // the layer's own [data-cvgo] handler opens the company (eddBoardNav set its tab)
  if (row && !t.closest('a, button, input, label')) {
    EDD.nextPg = 'sum';
    if (typeof cvGo === 'function') cvGo(row.dataset.eddRow);
    return;
  }
  const el = t.closest('[data-edd-pg], [data-edd-q], [data-edd-src], [data-edd-flag], [data-edd-mf], [data-edd-cmenu], [data-edd-cm], [data-edd-unf], [data-edd-all]');
  if (!el) return;
  const d = el.dataset;
  if (d.eddPg) { e.preventDefault(); if (!el.disabled) eddGoPage(d.eddPg); return; }
  if (d.eddQ) { EDD.qi = +d.eddQ || 0; EDD.flag = null; eddTry(eddPaint); return; }
  if (d.eddSrc) { e.preventDefault(); eddOpenSrc(d.eddSrc); return; }
  if (d.eddFlag) { EDD.flag = EDD.flag === d.eddFlag ? null : d.eddFlag; const sec = el.closest('.edd-flags'), Q = eddQ(); if (sec && Q) { const tmp = document.createElement('div'); tmp.innerHTML = eddFlagsHtml(Q); sec.replaceWith(tmp.firstElementChild); } return; }
  if (d.eddMf) { const k = d.eddMf; EDD.mf[k] = EDD.mf[k] === d.v ? null : d.v; const sec = el.closest('.edd-said'); if (sec) { sec.querySelectorAll('[data-edd-mf]').forEach(b => b.classList.toggle('on', EDD.mf[b.dataset.eddMf] === b.dataset.v)); const g = sec.querySelector('#edd-quotes'), Q = eddQ(); if (g && Q) g.innerHTML = eddQuotesHtml(Q); } return; }
  const C = eddSeaState();
  if (d.eddAll) {                                    // Season matrix: Show all / Show the first EDD_SEA_LIM
    C.all = d.eddAll === '1'; eddSeaRepaint('[data-edd-all]');
    const mb = !C.all && document.querySelector('#cv-edd-more .edd-sea .edd-smore');   // the list got shorter: keep its foot in view
    if (mb && mb.scrollIntoView) mb.scrollIntoView({ block: 'nearest' });
    return;
  }
  if (d.eddCmenu) { C.menu = C.menu === d.eddCmenu ? null : d.eddCmenu; eddSeaRepaint(C.menu ? '#edd-cm .edd-cm-x' : `th[data-col="${d.eddCmenu}"] .edd-thb`); return; }
  if (d.eddCm) {
    if (d.eddCm === 'close') { const k = C.menu; C.menu = null; eddSeaRepaint(k ? `th[data-col="${k}"] .edd-thb` : null); return; }
    C.sort = C.menu; C.dir = d.eddCm === 'asc' ? 1 : -1; eddSeaSave(); eddSeaRepaint(`[data-edd-cm="${d.eddCm}"]`); return;
  }
  if (d.eddUnf) { const id = d.eddUnf; if (id === '*') C.f = {}; else delete C.f[id]; eddSeaSave(); eddSeaRepaint(); }
}
function eddChange(e) {
  const t = e.target;
  if (!t || !t.dataset || !t.dataset.eddTick) return;
  const C = eddSeaState(), id = t.dataset.eddTick, s = new Set(C.f[id] || []);
  if (t.checked) s.add(t.value); else s.delete(t.value);
  if (s.size) C.f[id] = [...s]; else delete C.f[id];
  eddSeaSave();
  eddSeaRepaint(`[data-edd-tick="${id}"][value="${CSS.escape(t.value)}"]`);
}
function eddInput(e) {
  const t = e.target;
  if (!t || !t.dataset || !('eddFind' in t.dataset)) return;
  const q = t.value.trim().toLowerCase(), box = t.closest('.edd-cm-sec');
  if (box) box.querySelectorAll('.edd-cm-o').forEach(l => { l.hidden = !!q && !String(l.dataset.find || '').includes(q); });
}
function eddBind(root) {
  if (!root || root.dataset.eddBound) return;
  root.dataset.eddBound = '1';
  root.addEventListener('click', eddClick); root.addEventListener('change', eddChange); root.addEventListener('input', eddInput);
}
if (typeof document !== 'undefined') {
  document.addEventListener('keydown', e => {          // Esc closes an open Season menu before the company page's own Esc (Back)
    const C = EDD.sea;
    if (e.key !== 'Escape' || !C || !C.menu || !document.getElementById('edd-cm')) return;
    e.stopPropagation(); e.preventDefault();
    const k = C.menu; C.menu = null; eddSeaRepaint(`th[data-col="${k}"] .edd-thb`);
  }, true);
  document.addEventListener('click', e => {            // a click outside the open menu closes it
    const C = EDD.sea, m = document.getElementById('edd-cm');
    if (!C || !C.menu || !m || m.contains(e.target) || (e.target.closest && e.target.closest('[data-edd-cmenu]'))) return;
    C.menu = null; eddSeaRepaint();
  }, true);
}
function eddRender(S, peers) {
  const box = document.getElementById('cv-edd');
  if (!box || !S) return;
  const fresh = !EDD.S || EDD.S.symbol !== S.symbol;
  if (fresh && EDD.coFail) { for (const k in EDD.coFail) delete EDD.co[k]; EDD.coFail = null; }   // retry deep dives whose download failed
  if (fresh) {
    EDD.qi = 0; EDD.flag = null; EDD.mf = { topic: null, signal: null };
    EDD.pg = EDD.nextPg || EDD.pg || eddLsGet(EDD_LS) || 'sum';
    const ls = eddLsGet(EDD_LS);                   // the quarter read's page (one tab): a Season row opens The quarter
    EDD.rpg = EDD_RPAGES.some(p => p[0] === EDD.nextPg) ? EDD.nextPg : EDD_RPAGES.some(p => p[0] === ls) ? ls : 'sum';
    EDD.nextPg = null;
  }
  EDD.S = S;
  if (fresh && eddUni()) eddTry(eddShowTab);       // one tab: clear the last company's view (a skeleton while this one loads)
  const tok = ++EDD.tok;
  const paint = () => { if (tok === EDD.tok) eddTry(eddPaint); };
  if (EDD.idx === undefined) box.innerHTML = '<h3>Earnings</h3><div class="cv-skel">Loading the earnings deep dives…</div>';
  eddLoadIdx().then(() => {
    if (tok !== EDD.tok) return;
    const key = eddKeyFor(S);
    if (key) {
      if (EDD.co[key] !== undefined) { paint(); return; }
      box.innerHTML = '<h3>Earnings</h3><div class="cv-skel">Loading the deep dive…</div>';
      eddLoadCo(key).then(paint);
    } else {
      if (EDD.fin[S.symbol] !== undefined) { paint(); return; }
      eddLoadFin(S.symbol).then(paint);
    }
  });
}
if (typeof window !== 'undefined') window.addEventListener('resize', () => { if (EDD.S) eddTry(eddRedraw); });
