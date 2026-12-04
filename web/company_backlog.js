/* company_backlog.js — Competitor Analysis ▸ BACKLOG sub-tab (2026-10-19).
   What a company has signed but not yet delivered (remaining performance obligations, RPO), who it is signed
   with, and whether those customers also own or guarantee it — the owner's "neocloud backlog by counterparty"
   chart turned into a page that works for any company.
   Data: web/data/backlog.json (pipeline/build_backlog.py) = SEC XBRL frames for every US filer (RPO, revenue,
   customer prepayments) + a hand-curated counterparty ledger (filings and releases, every number sourced).
   Hooks in company.js: #cv-blg (in the Financials pane since 2026-11-28 PM — Backlog is a view of Financials, see
   "Backlog inside Financials") · blgRender(S, peers) · blgRedraw() when shown.
   Layout (owner rules): verdict first, then cards for the one company, then dense matrices for comparisons. */
'use strict';

const BLG = { p: null, d: undefined, S: null, peers: null, g: null, tok: 0, ro: null, br: 'q', pg: 'co', all: new Set() };
const BLG_TYPES = { bigtech: 'Big Tech', ailab: 'AI labs', nvidia: 'Nvidia', neocloud: 'Neoclouds', gov: 'Government', utility: 'Utilities', airline: 'Airlines', other: 'Other / undisclosed' };
const BLG_TYPE_ORDER = ['bigtech', 'ailab', 'nvidia', 'neocloud', 'gov', 'utility', 'airline', 'other'];
const BLG_CP_OF_SYM = { MSFT: 'Microsoft', META: 'Meta', AMZN: 'Amazon', GOOGL: 'Google', GOOG: 'Google', ORCL: 'Oracle',
  AAPL: 'Apple', NVDA: 'Nvidia', CRWV: 'CoreWeave', NBIS: 'Nebius', AMD: 'AMD', AVGO: 'Broadcom' };
const BLG_SETS = [['ai', 'AI infrastructure', ['gpu_cloud', 'campus_host']], ['hyp', 'Hyperscalers', ['hyperscaler']],
  ['sup', 'Chips & power for AI', ['chip_supplier', 'power_infra']], ['aero', 'Aerospace & defence', ['aero_defense']],
  ['grid', 'Grid & electrification', ['power_grid']], ['ind', 'Ships, rail & IT', ['ships_rail', 'it_software']], ['all', 'All', null]];
const BLG_MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];

/* ---------- helpers ---------- */
const blgX = s => (typeof esc === 'function' ? esc(s) : String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])));
const blgFin = v => typeof v === 'number' && isFinite(v);
const blgSym = s => (typeof dispSym === 'function' ? dispSym(s) : s);
function blgTry(fn, dflt) { try { const v = fn(); return v === undefined ? dflt : v; } catch (e) { console.error('Backlog tab', e); return dflt; } }

/* money in MILLIONS of the row's currency */
function blgM(m, ccy) {
  if (!blgFin(m)) return '—';
  if (m === 0) return '0';
  const s = ccy === 'EUR' ? '€' : (ccy && ccy !== 'USD' ? ccy + ' ' : '$');
  const a = Math.abs(m), sg = m < 0 ? '−' : '';
  if (a >= 1e6) return sg + s + (a / 1e6).toFixed(2) + 'T';
  if (a >= 1e5) return sg + s + Math.round(a / 1e3) + 'B';
  if (a >= 1e3) return sg + s + (a / 1e3).toFixed(1) + 'B';
  if (a >= 10) return sg + s + Math.round(a) + 'M';
  return sg + s + a.toFixed(1) + 'M';
}
const blgBn = (bn, ccy) => blgM(blgFin(bn) ? bn * 1000 : null, ccy);
const BLG_CSYM = { EUR: '€', GBP: '£', JPY: '¥', KRW: '₩', INR: '₹', CNY: 'CN¥', CHF: 'CHF ', SEK: 'SEK ', NOK: 'NOK ', DKK: 'DKK ', HKD: 'HK$', TWD: 'NT$', CAD: 'C$', AUD: 'A$', SGD: 'S$', PLN: 'PLN ' };
/* a curated amount in the company's own currency (what it reported), USD after it — USD only when it reported in USD */
function blgLoc(cur, bn) {
  if (!blgFin(bn)) return '—';
  if (!cur || !cur.ccy_local || !blgFin(cur.local_bn) || !blgFin(cur.total_bn) || cur.total_bn <= 0) return blgBn(bn);
  const v = bn * (cur.local_bn / cur.total_bn) * 1000, sym = BLG_CSYM[cur.ccy_local] || cur.ccy_local + ' ';
  const a = Math.abs(v);
  const t = a >= 1e6 ? (v / 1e6).toFixed(a >= 1e7 ? 0 : 1) + 'T' : a >= 1e5 ? Math.round(v / 1e3) + 'B' : a >= 1e3 ? (v / 1e3).toFixed(1) + 'B' : Math.round(v) + 'M';
  return sym + t;
}
const blgLocUsd = (cur, bn) => (cur && cur.ccy_local ? `${blgLoc(cur, bn)} <span class="muted">≈ ${blgBn(bn)}</span>` : blgBn(bn));
function blgPct(x, sign = true) {
  if (!blgFin(x)) return '—';
  const v = x * 100, a = Math.abs(v);
  const t = a >= 10 ? Math.round(a).toLocaleString('en-US') : a.toFixed(1);
  return (v > 0 && sign ? '+' : v < 0 ? '−' : '') + t + '%';
}
function blgYrs(c) {
  if (!blgFin(c)) return '—';
  if (c > 60) return 'n/m';
  if (c < 1 / 12) return '<1 mo';
  if (c < 1) return Math.round(c * 12) + ' mo';
  return c.toFixed(c >= 20 ? 0 : 1) + ' yrs';
}
function blgDate(s) {
  const m = /^(\d{4})-(\d\d)-(\d\d)/.exec(String(s || ''));
  if (!m) return s ? blgX(s) : '—';
  return `${+m[3]} ${BLG_MON[+m[2] - 1]} ${m[1]}`;
}
function blgShortDate(s) {
  const m = /^(\d{4})-(\d\d)/.exec(String(s || ''));
  return m ? `${BLG_MON[+m[2] - 1]} ${m[1].slice(2)}` : '';
}
const blgDays = (a, b) => (Date.parse(b) - Date.parse(a)) / 864e5;
const blgX2 = v => (blgFin(v) ? v.toFixed(v >= 10 ? 1 : 2) + '×' : '—');
/* "CoreWeave, Inc." → "CoreWeave", "Meta Platforms Inc Class A" → "Meta Platforms" — for sentences only */
function blgShort(n) {
  let s = String(n || '').trim().replace(/\s+\(?Class\s+[A-Z]\)?$/i, '').replace(/\s+\(The\)$/i, '');
  for (let i = 0; i < 3; i++) s = s.replace(/,?\s+(Inc\.?|Incorporated|Corporation|Corp\.?|plc|Ltd\.?|Limited|N\.V\.|S\.A\.|AG|SE|Co\.?|Company)$/i, '');
  return s || String(n || '');
}

/* ---------- compact building blocks (2026-11-28 Competitor Analysis revamp) ----------
   Owner brief (state/briefs/cv-revamp.md): one verdict line + KPI cards first; every prose list as an aligned compact table
   (one-line terms with an ellipsis — the full wording on hover, a click opens it in place); notes and long reads folded. */
const BLG_TYPE1 = { bigtech: 'Big Tech', ailab: 'AI lab', nvidia: 'Nvidia', neocloud: 'Neocloud', gov: 'Government', utility: 'Utility', airline: 'Airline', other: 'Other' };
const BLG_ROLE = { owner: ['owner', 'chip-blue'], stake: ['stake', 'chip-blue'], its: ['its stake', 'chip-amber'], backstop: ['backstop', 'chip-amber'],
  guarantee: ['guarantee', 'chip-amber'], prepay: ['prepaid', 'chip-green'], leaseback: ['leaseback', 'chip-amber'], financing: ['financing', 'chip-blue'], other: ['other', 'chip-grey'] };
const blgKindKey = k => { const t = String(k || ''); return /backstop/i.test(t) ? 'backstop' : /guarant/i.test(t) ? 'guarantee' : /prepa/i.test(t) ? 'prepay' : /leaseback/i.test(t) ? 'leaseback' : /financ|loan|lend/i.test(t) ? 'financing' : 'other'; };
const BLG_MORE = {};   // fold open-state by key, kept across repaints (the company_fin.js FIN_MORE pattern)
if (typeof document !== 'undefined') document.addEventListener('toggle', e => { const t = e.target; if (t && t.dataset && t.dataset.blgmore) BLG_MORE[t.dataset.blgmore] = t.open; }, true);
function blgMore(key, label, body, cls) {
  return `<details class="cv-more blg-more${cls ? ' ' + cls : ''}" data-blgmore="${blgX(key)}"${BLG_MORE[key] ? ' open' : ''}><summary>${label}</summary><div class="cv-more-b">${body}</div></details>`;
}
const blgPlain = h => String(h == null ? '' : h).replace(/<[^>]*>/g, '').replace(/&nbsp;/g, ' ').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, '&').replace(/\s+/g, ' ').trim();
/* "Jun 2026" — month and year, for one-line card subs */
function blgMY(s) { const m = /^(\d{4})-(\d\d)/.exec(String(s || '')); return m ? `${BLG_MON[+m[2] - 1]} ${m[1]}` : ''; }
/* a dollar amount written in a ledger sentence ("$2B Class A stock", "up to $2.1B"), in $B — never a funding round's size */
function blgAmtOf(text) {
  const t = String(text || ''), re = /(?:US)?\$\s?(\d[\d.,]*)\s?(B|bn|billion|M|mn|million)\b/gi;
  let m;
  while ((m = re.exec(t))) {
    const after = t.slice(m.index + m[0].length, m.index + m[0].length + 24), before = t.slice(Math.max(0, m.index - 16), m.index);
    if (/^\s*(Series|round|raise|funding|post-money|valuation)/i.test(after) || /(post-money|valuation( of)?)\s*$/i.test(before)) continue;
    const v = parseFloat(m[1].replace(/,/g, ''));
    if (blgFin(v)) return /^m/i.test(m[2]) ? v / 1000 : v;
  }
  return null;
}
const blgTypeChip = t => `<span class="blg-ty t-${blgX(t || 'other')}">${blgX(BLG_TYPE1[t] || 'Other')}</span>`;
function blgRoleChip(role, kind) {
  const r = BLG_ROLE[role] || BLG_ROLE.other;
  return `<span class="chip ${r[1]} blg-role"${kind ? ` data-tip="${blgX(kind)}"` : ''}>${r[0]}</span>`;
}
/* an amount with its inline bar — one scale per table */
function blgAmt(bn, max, type, lab) {
  if (!blgFin(bn) || bn <= 0) return lab ? `<span class="blg-amt"><span class="v">${lab}</span></span>` : '<span class="muted">—</span>';
  const w = max > 0 ? Math.max(2, Math.min(100, bn / max * 100)) : 0;
  return `<span class="blg-amt"><span class="v">${lab || blgBn(bn)}</span><span class="trk"><i class="t-${blgX(type || 'other')}" style="width:${w.toFixed(1)}%"></i></span></span>`;
}
/* a long wording: one line with an ellipsis, the full text on hover; a click (or Enter) opens the row in place */
function blgTrm(text, pre) {
  const t = String(text || '').trim();
  if (!t && !pre) return '<span class="muted">—</span>';
  return `<span class="blg-trm" tabindex="0" role="button" aria-expanded="false"${t ? ` data-tip="${blgX(t)}"` : ''}>${pre || ''}${blgX(t)}</span>`;
}
/* compact table: rows past `cap` fold behind a "+ n more" row (state per table, kept while the same company is open) */
function blgTable(key, cols, rows, cap, what, cls) {
  if (!rows.length) return '';
  const all = BLG.all.has(key), more = rows.length > cap + 1;
  const th = cols.map(c => { const i = c.indexOf(':'); return `<th class="${c.slice(0, i)}">${c.slice(i + 1)}</th>`; }).join('');
  const body = rows.map((r, i) => (more && i >= cap ? r.replace(/^<tr/, '<tr data-x="1"') : r)).join('')
    + (more ? `<tr class="blg-morer"><td colspan="${cols.length}"><button type="button" class="blg-link" data-blg-all="${blgX(key)}" data-n="${rows.length - cap}" data-what="${blgX(what || 'rows')}">${all ? '− show fewer' : `+ ${rows.length - cap} more ${blgX(what || 'rows')}`}</button></td></tr>` : '');
  return `<div class="blg-scroll"><table class="blg-tb${cls ? ' ' + cls : ''}${all ? ' all' : ''}" data-blg-tbl="${blgX(key)}"><thead><tr>${th}</tr></thead><tbody>${body}</tbody></table></div>`;
}
/* KPI cards: big number, one-line sub, an optional tier chip; past `cap` they fold behind "+ n more measures" */
function blgCard(o) {
  const tier = o.tier ? `<span class="chip ${o.tier[1]} blg-tier"${o.tier[2] ? ` data-tip="${blgX(o.tier[2])}"` : ''}>${o.tier[0]}</span>` : '';
  return `<div class="cv-tile blg-tile${o.cls ? ' ' + o.cls : ''}"${o.tip ? ` data-tip="${blgX(o.tip)}"` : ''}><div class="k">${o.k}</div><div class="v">${o.v}${o.spark || ''}${tier}</div>${o.s ? `<div class="s">${o.s}</div>` : ''}</div>`;
}
function blgCards(cards, cap, key, cls) {
  const list = cards.filter(Boolean).sort((a, b) => a.p - b.p);
  if (!list.length) return '';
  const vis = list.slice(0, cap), rest = list.slice(cap);
  const grid = cs => `<div class="cv-tiles blg-kpis${cls ? ' ' + cls : ''}">${cs.map(blgCard).join('')}</div>`;
  return grid(vis) + (rest.length ? blgMore(key, `${rest.length} more measure${rest.length === 1 ? '' : 's'}<span class="cv-more-s"> · ${blgX(rest.map(c => blgPlain(c.k)).join(' · '))}</span>`, grid(rest), 'blg-kmore') : '');
}
/* the one-line verdict row shared by every page: tone icon · headline (ellipsis, full text on hover) · chips · fold */
function blgVLine(tone, html, chips, more) {
  const ic = tone === 'good' ? '▲' : tone === 'bad' ? '▼' : tone === 'none' ? '◌' : '◆';
  return `<div class="blg-vl blg-vl-${tone}"><span class="ic">${ic}</span><span class="t" data-tip="${blgX(blgPlain(html))}">${html}</span>${chips || ''}${more || ''}</div>`;
}
function blgToggleTrm(tm) {
  const tr = tm && tm.closest('tr');
  if (!tr) return;
  const on = tr.classList.toggle('open');
  tr.querySelectorAll('.blg-trm').forEach(x => x.setAttribute('aria-expanded', on ? 'true' : 'false'));
}
function blgToggleAll(btn) {
  const key = btn.dataset.blgAll, tbl = btn.closest('table');
  if (!key || !tbl) return;
  const on = !BLG.all.has(key);
  if (on) BLG.all.add(key); else BLG.all.delete(key);
  tbl.classList.toggle('all', on);
  btn.textContent = on ? '− show fewer' : `+ ${btn.dataset.n} more ${btn.dataset.what}`;
}

/* ---------- data ---------- */
function blgLoad() {
  if (!BLG.p) {
    BLG.p = fetch('data/backlog.json', { cache: 'no-store' })
      .then(r => (r.ok ? r.json() : null)).catch(() => null)
      .then(d => { BLG.d = d; if (d) blgTry(blgBrdCounts); blgTry(blgFinSync); return d; });
  }
  return BLG.p;
}
function blgSec(sym) {
  const D = BLG.d;
  if (!D || !sym) return null;
  return D.rows[sym] || D.rows[(D.alias || {})[sym]] || null;
}
function blgCur(sym) {
  const D = BLG.d;
  if (!D || !sym || !D.cur) return null;
  if (D.cur[sym]) return D.cur[sym];
  const al = D.alias || {};
  if (al[sym] && D.cur[al[sym]]) return D.cur[al[sym]];
  for (const k in al) if (al[k] === sym && D.cur[k]) return D.cur[k];    // GOOG page, ledger filed under GOOGL
  return null;
}
function blgCpName(sym) {
  const D = BLG.d;
  if (D && D.cp) {
    const al = D.alias || {}, twins = new Set([sym, al[sym]]);
    for (const k in al) if (al[k] === sym) twins.add(k);
    for (const [name, e] of Object.entries(D.cp)) if (e.sym && twins.has(e.sym)) return name;
  }
  return BLG_CP_OF_SYM[sym] || null;
}
/* where a counterparty shows up: as a customer in other backlogs, and as an owner / guarantor */
function blgExposure(name) {
  const D = BLG.d;
  if (!D || !D.cur || !name) return null;
  const asCust = [], stakes = [], backs = [];
  for (const [id, r] of Object.entries(D.cur)) {
    for (const c of r.customers || []) if (c.name === name) asCust.push({ id, r, c });
    for (const e of r.equity || []) if (e.holder === name) stakes.push({ id, r, e });
    for (const s of r.support || []) if (s.party === name) backs.push({ id, r, s });
  }
  if (!asCust.length && !stakes.length && !backs.length) return null;
  asCust.sort((a, b) => b.c.bn - a.c.bn);
  const cp = (D.cp || {})[name] || {};
  return { name, asCust, stakes, backs, total: asCust.reduce((t, x) => t + x.c.bn, 0), rating: cp.rating, ig: cp.ig, type: cp.type };
}
function blgRowName(id, r) { return (r && r.name) || id; }
function blgLink(id, r, label) {
  const lab = blgX(label || blgRowName(id, r));
  return r && r.sym ? `<a data-cvgo="${blgX(r.sym)}" data-tip="${blgX('Open ' + blgRowName(id, r) + ' — Competitor Analysis, Financials ▸ Backlog')}">${lab}</a>` : lab;
}
function blgSrcLinks(r, ids) {
  if (!r || !ids || !ids.length) return '';
  const by = {};
  for (const s of r.sources || []) by[s.id] = s;
  return ids.map(i => {
    const s = by[i];
    if (!s) return '';
    const t = `${s.t || 'source'}${s.d ? ' · ' + s.d : ''}`;
    return s.u ? `<a class="blg-src" href="${blgX(s.u)}" target="_blank" rel="noopener" data-tip="${blgX(t)}">${blgX(i)}</a>` : `<span class="blg-src" data-tip="${blgX(t)}">${blgX(i)}</span>`;
  }).join('');
}
function blgMcapX(S, row) {
  const k = row && row.k;
  if (!k || k.stale || row.ccy !== 'USD' || !blgFin(S.mcap) || S.mcap <= 0 || !blgFin(k.rpo)) return null;
  return k.rpo * 1e6 / S.mcap;
}
function blgFilingUrl(row) {
  const k = row && row.k;
  if (!k || !k.acc || !row.cik) return null;
  return `https://www.sec.gov/Archives/edgar/data/${row.cik}/${String(k.acc).replace(/-/g, '')}/`;
}

/* ---------- tiers ---------- */
function blgTierVis(cov) {
  if (!blgFin(cov)) return null;
  if (cov >= 3) return ['Very high', 'chip-green', 'Signed work covers 3+ years of revenue'];
  if (cov >= 1.5) return ['High', 'chip-green', 'Signed work covers 1.5–3 years of revenue'];
  if (cov >= 0.5) return ['Moderate', 'chip-amber', 'Signed work covers 6–18 months of revenue'];
  return ['Low', 'chip-grey', 'Signed work covers under 6 months of revenue — mostly short-cycle sales'];
}
function blgTierGrow(y) {
  if (!blgFin(y)) return null;
  if (y >= 0.3) return ['Surging', 'chip-green'];
  if (y >= 0.05) return ['Growing', 'chip-green'];
  if (y > -0.05) return ['Flat', 'chip-grey'];
  return ['Shrinking', 'chip-red'];
}
function blgTierConc(t) {
  if (!blgFin(t)) return null;
  if (t >= 0.4) return ['High', 'chip-red'];
  if (t >= 0.2) return ['Medium', 'chip-amber'];
  return ['Low', 'chip-green'];
}
function blgTierCredit(s) {
  if (!blgFin(s)) return null;
  if (s >= 0.7) return ['Strong', 'chip-green'];
  if (s >= 0.4) return ['Mixed', 'chip-amber'];
  return ['Mostly unrated', 'chip-red'];
}

/* ---------- verdict: ONE line (2026-11-28) ----------
   The headline plus up to two short clauses; every sentence of the old verdict paragraph is kept, folded behind "Full read".
   The tier pills moved onto the KPI cards (Visibility → Coverage, Growth, Concentration → Top customer, Credit →
   Investment grade); circularity stays on this line as a chip. */
function blgVerdictHtml(S, row, cur, exp) {
  const nm = blgX(blgShort(S.name) || blgSym(S.symbol));
  const k = row && row.k, ccy = row ? row.ccy : 'USD';
  const lines = [], tail = [];
  let tone = 'warn', head = '';
  const short = k && blgFin(k.cov) && k.cov < 0.15;
  if (k && !k.stale && !short) {
    const g = blgFin(k.yoy) ? `, ${k.yoy >= 0 ? 'up' : 'down'} ${blgPct(Math.abs(k.yoy), false)} in a year` : '';
    head = `<b>${nm}</b> has <b>${blgM(k.rpo, ccy)}</b> of signed work not yet delivered — ${blgYrs(k.cov)} of revenue${g}`;
    let s = `${nm} has ${blgM(k.rpo, ccy)} of signed, not-yet-delivered work — ${blgYrs(k.cov)} of its trailing revenue${g}`;
    const mv = blgMcapX(S, row);
    if (mv !== null && mv >= 0.5) { s += `; it is <b>${mv.toFixed(1)}×</b> the company's market value`; tail.push(`<b>${mv.toFixed(1)}×</b> its market value`); }
    lines.push(s + '.');
    if (blgFin(k.b2b) && blgFin(k.add)) {
      lines.push(`Last quarter it ${k.add >= 0 ? 'added' : 'burned'} ${blgM(Math.abs(k.add), ccy)} net — new orders ran at <b>${blgX2(k.b2b)}</b> revenue${k.b2b >= 1 ? ', so the backlog is still filling faster than it is delivered' : ', so it is being delivered faster than it refills'}.`);
      tail.unshift(`orders ran <b>${blgX2(k.b2b)}</b> revenue last quarter`);
    }
    tone = (blgFin(k.yoy) && k.yoy < -0.05) ? 'bad' : (blgFin(k.cov) && k.cov >= 1) ? 'good' : 'warn';
  } else if (k && short) {
    const wk = Math.max(1, Math.round(k.cov * 52));
    head = `Backlog is not the lens for <b>${nm}</b>: ${blgM(k.rpo, ccy)} ≈ ${wk} week${wk === 1 ? '' : 's'} of revenue — it sells short-cycle orders`;
    lines.push(`${nm}'s reported backlog is ${blgM(k.rpo, ccy)} — about ${wk} week${wk === 1 ? '' : 's'} of revenue: most of its sales are short-cycle orders that never sit in a contract backlog.`);
  } else if (k && k.stale) {
    head = `<b>${nm}</b>'s last reported backlog is old: ${blgM(k.rpo, ccy)} at ${blgDate(k.end)}`;
    lines.push(`The latest figure in its SEC filings is ${blgM(k.rpo, ccy)} as of ${blgDate(k.end)}.`);
  }
  if (cur && cur.side === 'buyer' && blgFin(cur.total_bn)) {
    const v = (cur.customers || []).filter(c => c.type !== 'other' && c.bn > 0).sort((a, b) => b.bn - a.bn).slice(0, 3);
    lines.push(`On the other side of the trade, ${nm} has committed <b>${blgBn(cur.total_bn)}</b> to suppliers (${blgX(cur.measure || 'commitments')}, ${blgDate(cur.as_of)})${v.length ? ` — named: ${v.map(c => `${blgX(c.name)} ${blgBn(c.bn)}`).join(', ')}` : ''}.`);
    if (head) tail.unshift(`it has committed <b>${blgBn(cur.total_bn)}</b> to suppliers`);
    else head = `<b>${nm}</b> is a buyer: <b>${blgBn(cur.total_bn)}</b> committed to suppliers (${blgX(cur.measure || 'commitments')})`;
  } else if (cur && blgFin(cur.total_bn)) {
    const same = k && !k.stale && Math.abs(cur.total_bn * 1000 - k.rpo) < 0.03 * k.rpo;
    if (cur.flow && (!k || k.stale)) {
      head = `<b>${nm}</b> signed <b>${blgLocUsd(cur, cur.total_bn)}</b> of new business — ${blgX(cur.measure || 'deals won')}, to ${blgDate(cur.as_of)}`;
      lines.unshift(`${nm} signed ${blgLocUsd(cur, cur.total_bn)} of new business — ${blgX(cur.measure || 'deals won')}, to ${blgDate(cur.as_of)}. That is a flow of new contracts, not the stock of work still to deliver.`);
      tone = 'good';
    } else if (!k || k.stale) {
      head = `<b>${nm}</b> reports <b>${blgLocUsd(cur, cur.total_bn)}</b> of ${blgX(cur.measure || 'backlog')} (${blgDate(cur.as_of)})`;
      lines.unshift(`${nm} reports ${blgLocUsd(cur, cur.total_bn)} of ${blgX(cur.measure || 'backlog')} as of ${blgDate(cur.as_of)}.`);
      tone = 'good';
    } else if (!same) {
      lines.push(cur.conf === 'l'
        ? `An estimate of its ${blgX(cur.measure || 'backlog')} is ${blgBn(cur.total_bn)} (${blgDate(cur.as_of)}) — indicative only.`
        : `The company's own tally — ${blgX(cur.measure || 'backlog')} — is ${blgBn(cur.total_bn)} (${blgDate(cur.as_of)}); it counts contracts that the SEC figure ${cur.total_bn * 1000 > k.rpo ? 'does not yet include' : 'measures differently'}.`);
      tail.push(`${cur.conf === 'l' ? 'estimated' : 'company tally'} ${blgBn(cur.total_bn)}`);
    }
    const named = (cur.customers || []).filter(blgNamed).sort((a, b) => b.bn - a.bn);
    const segs = (cur.customers || []).filter(c => c.type !== 'other' && !blgNamed(c) && c.bn > 0).sort((a, b) => b.bn - a.bn);
    if (segs.length && cur.total_bn > 0) lines.push(`By segment: ${segs.slice(0, 4).map(c => `${blgX(c.name.replace(/\s*\(.*?\)\s*/g, ' ').replace(/\s*customers?\b/i, '').trim())} ${Math.round(c.bn / cur.total_bn * 100)}%`).join(' · ')}.`);
    if (named.length && blgFin(cur.top_share)) {
      const two = named.slice(0, 2), sh = two.reduce((t, c) => t + c.bn, 0) / cur.total_bn;
      lines.push(two.length > 1 ? `Two customers — ${blgX(two[0].name)} and ${blgX(two[1].name)} — hold <b>${blgPct(sh, false)}</b> of it.` : `${blgX(two[0].name)} alone holds <b>${blgPct(sh, false)}</b> of it.`);
      tail.push(two.length > 1 ? `${blgX(two[0].name)} and ${blgX(two[1].name)} hold <b>${blgPct(sh, false)}</b>` : `${blgX(two[0].name)} holds <b>${blgPct(sh, false)}</b>`);
    }
    const circ = blgCircular(cur);
    if (circ.length) lines.push(`<b>Circular:</b> ${circ.map(c => blgRoleText(c, nm)).join('; ')}.`);
    const circW = new Set(circ.map(c => c.who));
    const backers = blgRoles(cur).filter(p => !p.out && p.roles.has('backer') && !circW.has(p.who));
    if (backers.length) lines.push(`Backed by ${backers.map(p => `<b>${blgX(p.who)}</b> (${[...new Set(p.kinds)].join(' + ')})`).join(', ')}.`);
    if (blgFin(cur.ig_share)) lines.push(cur.ig_share > 0
      ? `${blgPct(cur.ig_share, false)} of the named part is owed by investment-grade buyers.`
      : `None of the named buyers carries an investment-grade rating.`);
  }
  const tc = cur && cur.top_customer_rev_pct;
  if (lines.length && tc && blgFin(tc.pct)) lines.push(`<b>${Math.round(tc.pct * 100)}%</b> of revenue came from ${/undisclosed|customer [a-z]\b/i.test(tc.name || '') || !tc.name ? 'its largest customer' : blgX(tc.name)}${tc.period ? ` (${blgX(tc.period)})` : ''}.`);
  if (exp && exp.asCust.length) {
    const n = exp.asCust.length, pl = n === 1 ? '' : 's';
    lines.push(`${nm} also shows up as a <b>customer</b> in ${n} other backlog${pl} on this page — ${blgBn(exp.total)} in all${exp.stakes.length ? `; separately it holds stakes in ${exp.stakes.length} compan${exp.stakes.length === 1 ? 'y' : 'ies'} in the ledger` : ''}.`);
    if (!head) { head = `<b>${nm}</b> has no backlog line of its own here — it is a customer in ${n} backlog${pl}, ${blgBn(exp.total)} in all`; tone = 'warn'; }
    else tail.push(`a customer in ${n} other backlog${pl} (${blgBn(exp.total)})`);
  }
  if (!lines.length) {
    const us = (S.region || 'United States') === 'United States';
    return blgVLine('none', `No reported backlog for <b>${nm}</b> — ${us
      ? 'its SEC filings carry no remaining-performance-obligation figure, normal for businesses that sell per order (retail, ads, commodities, banks) rather than under multi-year contracts'
      : 'backlog for non-US listings is not in a structured official feed; it appears here only where the counterparty ledger covers the company'}.`);
  }
  if (!head) head = lines[0];
  let chip = '';
  if (cur && cur.side !== 'buyer') {
    const c = blgCircular(cur);
    chip = `<span class="chip ${c.length ? 'chip-amber' : 'chip-green'} blg-vchip" data-tip="Circularity: a partner in two roles (customer and owner, or customer and guarantor), or the company owning part of its own customer">${c.length ? 'Circular · ' + blgX(c.map(x => x.who).join(', ')) : 'No circularity found'}</span>`;
  }
  return blgVLine(tone, [head].concat(tail.slice(0, 2)).join('; '), chip, blgMore('read', 'Full read', `<p>${lines.join(' ')}</p>`, 'blg-read'));
}
/* the partners around this backlog and their roles: customer / owner / backer (guarantee, backstop, prepay,
   leaseback). Circular = one party in two roles, or the company owning part of its own customer (seller rows). */
const BLG_GENERIC = /customers|segment|export|others?\b|undisclosed|governments?\b|airlines|utilities/i;
const blgNamed = c => c && c.type !== 'other' && !BLG_GENERIC.test(c.name || '');
const BLG_KIND = { 'capacity backstop': 'backstop', 'lease guarantee': 'guarantor', prepayment: 'prepaid', leaseback: 'leaseback', financing: 'lender' };
const BLG_OUT = /\b(of|in) its customer\b|investment in its customer|stake in its customer/i;
const blgReal = n => !!n && !/^other\b|undisclosed/i.test(n);
function blgRoles(cur) {
  const m = new Map(), get = n => { if (!m.has(n)) m.set(n, { who: n, roles: new Set(), out: false, kinds: [] }); return m.get(n); };
  for (const c of cur.customers || []) if (blgNamed(c)) get(c.name).roles.add('customer');
  for (const e of cur.equity || []) if (blgReal(e.holder)) get(e.holder).roles.add('owner');
  for (const s of cur.support || []) {
    if (!blgReal(s.party)) continue;
    const g = get(s.party);
    if (BLG_OUT.test(s.what || '')) { g.out = true; continue; }
    g.roles.add('backer');
    g.kinds.push(BLG_KIND[s.kind] || (s.kind || 'backer'));
  }
  return [...m.values()];
}
function blgCircular(cur) {
  return blgRoles(cur).filter(p => p.out || (p.roles.has('owner') && p.roles.size >= 2) || (p.roles.has('customer') && p.roles.has('backer')));
}
function blgRoleText(p, nmSelf) {
  if (p.out) return `${nmSelf} owns part of its customer <b>${blgX(p.who)}</b>`;
  const r = [];
  if (p.roles.has('customer')) r.push('customer');
  if (p.roles.has('owner')) r.push('owner');
  if (p.roles.has('backer')) r.push([...new Set(p.kinds)].join(' + ') || 'backer');
  return `<b>${blgX(p.who)}</b> (${r.join(' + ')})`;
}

/* ---------- KPI cards (2026-11-28: at most 8 in view by priority, the rest behind "+ n more measures") ---------- */
function blgTile(k, v, s, tip, cls) {
  return `<div class="cv-tile blg-tile${cls ? ' ' + cls : ''}"${tip ? ` data-tip="${blgX(tip)}"` : ''}><div class="k">${k}</div><div class="v">${v}</div>${s ? `<div class="s">${s}</div>` : ''}</div>`;
}
function blgTilesHtml(S, row, cur, exp) {
  const k = row && row.k, ccy = row ? row.ccy : 'USD', D = BLG.d, C = [];
  const add = (p, o) => { o.p = p; C.push(o); };
  const short = k && blgFin(k.cov) && k.cov < 0.15;
  if (k) {
    const fu = blgFilingUrl(row);
    add(10, { k: row.ifrs ? 'Backlog (IFRS 15)' : 'Backlog (RPO)', v: blgM(k.rpo, ccy), s: `${blgDate(k.end)}${fu ? ` · <a href="${blgX(fu)}" target="_blank" rel="noopener">filing ↗</a>` : ''}`,
      tip: 'Remaining performance obligations: revenue already signed under contract but not yet delivered, from the latest 10-Q / 10-K' + (k.stale ? ' — an old figure: the company has not reported it since' : ''), cls: k.stale ? 'blg-nm' : '' });
    const gt = !k.stale && !short ? blgTierGrow(k.yoy) : null;
    add(20, { k: 'Growth', v: `<span class="${blgFin(k.yoy) ? (k.yoy >= 0 ? 'pos' : 'neg') : ''}">${blgPct(k.yoy)}</span>`, s: blgFin(k.qoq) ? `${blgPct(k.qoq)} vs last quarter` : 'no quarter-ago figure',
      tip: 'Backlog now vs the same quarter-end a year earlier', tier: gt ? [gt[0], gt[1], 'Growth: backlog change over the last year'] : null });
    const vt = !k.stale ? blgTierVis(k.cov) : null;
    add(22, { k: 'Coverage', v: blgYrs(k.cov), s: `TTM revenue ${blgM(k.ttm, ccy)}`, tip: 'Backlog ÷ trailing-12-month revenue: how many years of current sales are already signed',
      cls: blgFin(k.cov) && (k.cov > 60 || k.cov < 0.08) ? 'blg-nm' : '', tier: vt ? [vt[0], vt[1], 'Visibility: ' + vt[2]] : null });
    if (blgFin(k.b2b)) add(24, { k: 'Book-to-bill', v: blgX2(k.b2b), s: `${k.add >= 0 ? '+' : ''}${blgM(k.add, ccy)} net last qtr`,
      tip: 'Implied orders ÷ revenue for the latest quarter, where implied orders = change in backlog + quarter revenue. Above 1× the backlog is growing.' });
    else if (blgFin(k.b2b_y)) add(24, { k: 'Book-to-bill (yr)', v: blgX2(k.b2b_y), s: `${k.add_y >= 0 ? '+' : ''}${blgM(k.add_y, ccy)} net in a year`,
      tip: 'This company reports backlog once a year: implied orders = change in backlog over the year + the year\'s revenue, ÷ revenue' });
    if (blgFin(k.cl)) add(42, { k: 'Prepaid', v: blgM(k.cl, ccy), s: blgFin(k.clp) ? `${blgPct(k.clp, false)} of backlog` : 'contract liabilities',
      tip: 'Contract liabilities: cash customers paid before delivery (deferred revenue). High prepayment = buyers committing real money up front.' });
    const mv = blgMcapX(S, row);
    if (mv !== null && mv >= 0.01) add(mv >= 0.5 ? 26 : 50, { k: 'vs market cap', v: `${mv >= 10 ? Math.round(mv) : mv.toFixed(2)}×`, s: `market cap ${blgM(S.mcap / 1e6, 'USD')}`,
      tip: 'Backlog ÷ market capitalisation (TradingView): dollars of signed work per dollar of equity value — the ratio social posts lead with' });
    if (blgFin(k.rank) && D) add(60, { k: 'Size rank', v: `#${k.rank}`, s: `of ${D.n_live} US filers`, tip: 'Rank by backlog size among US companies whose latest SEC figure is current' });
  }
  if (k && (blgFin(S.nd_ebitda) || blgFin(S.debt_g))) {
    const nd = blgFin(S.nd_ebitda) ? S.nd_ebitda : null, dg = blgFin(S.debt_g) ? S.debt_g / 100 : null;
    add(52, { k: 'Funding', v: nd !== null ? (nd < 0 ? 'net cash' : `${nd.toFixed(1)}×`) : '—',
      s: nd !== null && nd < 0 ? (dg !== null ? `debt ${blgPct(dg)} y/y` : 'more cash than debt') : `net debt ÷ EBITDA${dg !== null ? ` · debt ${blgPct(dg)}` : ''}`,
      tip: `Can it build what it signed? Net debt ÷ EBITDA${nd !== null && nd < 0 ? ' (negative: more cash than debt)' : ''} and debt growth over a year (TradingView fundamentals)`, cls: nd !== null && nd >= 4 ? 'blg-warn' : '' });
  }
  if (cur && cur.side === 'buyer') {
    add(14, { k: 'Committed to suppliers', v: blgBn(cur.total_bn), s: `${blgDate(cur.as_of)} · buyer side`, tip: (cur.measure_note || cur.measure || 'Purchase commitments') + ' — what this company has signed to BUY' });
  } else if (cur) {
    if (!k || Math.abs((cur.total_bn || 0) * 1000 - k.rpo) >= 0.03 * k.rpo) {
      const gap = k ? cur.total_bn * 1000 - k.rpo : null, kind = cur.flow ? 'a flow' : cur.conf === 'l' ? 'estimate' : 'company tally';
      const gapT = gap !== null ? `${gap >= 0 ? '+' : '−'}${blgM(Math.abs(gap), 'USD')} vs RPO` : '';
      const ms = String(cur.measure || 'backlog'), lab = k && /^backlog$/i.test(ms) ? 'Company backlog' : ms.charAt(0).toUpperCase() + ms.slice(1);
      add(k ? 12 : 10, { k: blgX(lab), v: blgLoc(cur, cur.total_bn),
        s: [cur.ccy_local ? '≈ ' + blgBn(cur.total_bn) : '', blgMY(cur.as_of), cur.ccy_local ? '' : (gapT || kind)].filter(Boolean).join(' · '),
        tip: `${cur.measure_note || 'The company\'s own reported contract value'} — company-defined; can include contracts not yet in GAAP RPO (not started, options, leases). ${kind.charAt(0).toUpperCase() + kind.slice(1)} as of ${blgPlain(blgDate(cur.as_of))}${cur.ccy_local ? ` (≈ ${blgBn(cur.total_bn)})` : ''}${gapT ? ` · ${gapT}` : ''}.` });
    }
    if (!k && !cur.flow && (cur.prior || []).length) {
      const pr = cur.prior.slice().sort((a, b) => Math.abs(blgDays(a.as_of, cur.as_of) - 365) - Math.abs(blgDays(b.as_of, cur.as_of) - 365))[0];
      const dd = pr && pr.as_of ? blgDays(pr.as_of, cur.as_of) : 0;
      if (pr && blgFin(pr.total_bn) && pr.total_bn > 0 && dd > 60) {
        const g = cur.total_bn / pr.total_bn - 1, gt = blgTierGrow(g * 365 / dd);
        add(20, { k: 'Growth', v: `<span class="${g >= 0 ? 'pos' : 'neg'}">${blgPct(g)}</span>`, s: `vs ${blgMY(pr.as_of)} (${Math.round(dd / 30)} mo)`,
          tip: `Change in the company-reported figure vs ${blgPlain(blgDate(pr.as_of))}, the earlier point in the ledger (in USD at TradingView closes, so currency moves are included)`, tier: gt && dd >= 270 ? [gt[0], gt[1], 'Growth: change over the period'] : null });
      }
    }
    const named = (cur.customers || []).filter(blgNamed).sort((a, b) => b.bn - a.bn);
    if (blgFin(cur.top_share)) {
      const ct = blgTierConc(cur.top_share);
      add(30, { k: 'Top customer', v: `${Math.round(cur.top_share * 100)}%`, s: `${named[0] ? blgX(named[0].name) : 'largest named'}${blgFin(cur.named_share) ? ` · ${Math.round(cur.named_share * 100)}% named` : ''}`,
        tip: `Largest named customer's share of the backlog${named[0] ? ` (${named[0].name})` : ''}${blgFin(cur.named_share) ? `; ${Math.round(cur.named_share * 100)}% of the backlog is with named customers` : ''}`, tier: ct ? [ct[0], ct[1], 'Concentration: largest named customer\'s share'] : null });
    }
    if (blgFin(cur.ig_share)) {
      const kt = blgTierCredit(cur.ig_share);
      add(32, { k: 'Investment grade', v: `${Math.round(cur.ig_share * 100)}%`, s: 'of the named backlog',
        tip: 'Share of the backlog owed by investment-grade counterparties (official ratings from the Bonds pack). AI labs are unrated.', tier: kt ? [kt[0], kt[1], 'Credit quality'] : null });
    }
    if (blgFin(cur.next12m_pct)) add(40, { k: 'Next 12 months', v: `${blgPct(cur.next12m_pct, false)}<span class="blg-ladder"><i style="width:${Math.round(cur.next12m_pct * 100)}%"></i></span>`, s: `≈ ${blgBn(cur.total_bn * cur.next12m_pct)} to revenue`, tip: 'Share of the backlog the company expects to recognise within a year (the rest lands later)' });
    if (blgFin(cur.debt_bn) && blgFin(cur.total_bn) && cur.total_bn > 0) add(54, { k: 'Debt vs backlog', v: `${Math.round(cur.debt_bn / cur.total_bn * 100)}%`, s: `debt ${blgBn(cur.debt_bn)}`, tip: (cur.debt_note || 'Total debt') + ' ÷ contracted backlog — how much of the signed work is funded with borrowed money' });
    if (blgFin(cur.duration_yrs)) add(56, { k: 'Contract life', v: `${cur.duration_yrs.toFixed(1)} yrs`, s: 'weighted average', tip: 'Average remaining life of the contracts in the backlog' });
  }
  if (cur && !blgFin(cur.top_share) && blgFin(cur.named_share) && cur.named_share > 0) add(58, { k: 'Named customers', v: `${Math.round(cur.named_share * 100)}%`, s: 'of the ledger total', tip: 'Share of the curated figure that sits with customers the company names' });
  const tc = cur && cur.top_customer_rev_pct;
  if (tc && blgFin(tc.pct)) add(blgFin(cur.top_share) ? 57 : 36, { k: 'Top customer, revenue', v: `${Math.round(tc.pct * 100)}%`, s: tc.period ? blgX(tc.period) : 'of revenue',
    tip: `${Math.round(tc.pct * 100)}% of revenue from ${tc.name || 'its largest customer'}${tc.period ? ` (${tc.period})` : ''}` });
  if (exp && exp.asCust.length) add(34, { k: 'As a customer', v: blgBn(exp.total), s: `owed to ${exp.asCust.length} supplier${exp.asCust.length === 1 ? '' : 's'}${exp.rating ? ' · ' + blgX(exp.rating) : ''}`,
    tip: `${exp.name} shows up as a customer in ${exp.asCust.length} other backlog${exp.asCust.length === 1 ? '' : 's'} on the ledger — what it has signed to pay those suppliers (the same capacity can appear twice: a campus lease and the compute contract on it)` });
  return blgCards(C, 8, 'kpi');
}

/* ---------- who the backlog is with ---------- */
function blgStackHtml(cur, scaleBn, focus, small) {
  const tot = cur.total_bn || 0;
  const parts = (cur.customers || []).filter(c => c.bn > 0).sort((a, b) => BLG_TYPE_ORDER.indexOf(a.type) - BLG_TYPE_ORDER.indexOf(b.type) || b.bn - a.bn);
  const w = scaleBn ? Math.max(2, tot / scaleBn * 100) : 100;
  const seg = parts.map(c => {
    const pct = tot ? c.bn / tot * 100 : 0;
    const dim = focus && c.name !== focus ? ' dim' : '';
    /* the big bar prints name, amount and share in every segment wide enough to hold them */
    const nm = blgX(c.name.replace('Other / undisclosed', 'other')), amt = blgLoc(cur, c.bn);
    const lab = small ? '' : pct >= 24 ? `<i><b>${nm}</b> ${amt} · ${Math.round(pct)}%</i>` : pct >= 13 ? `<i><b>${nm}</b> ${amt}</i>` : pct >= 6 ? `<i>${amt}</i>` : '';
    return `<span class="seg t-${c.type}${dim}" style="width:${pct.toFixed(2)}%" data-tip="${blgX(`${c.name}: ${blgBn(c.bn)} (${Math.round(pct)}%)${c.what ? ' — ' + c.what : ''}${c.up_to ? ' · up-to amount, firm part shown' : ''}`)}">${lab}</span>`;
  }).join('');
  return `<span class="blg-stack${small ? ' sm' : ''}" style="width:${w.toFixed(2)}%">${seg}</span>`;
}
function blgLegendHtml(types) {
  return `<div class="blg-legend">${BLG_TYPE_ORDER.filter(t => !types || types.has(t)).map(t => `<span><i class="sw t-${t}"></i>${BLG_TYPES[t]}</span>`).join('')}</div>`;
}
function blgRatingPill(name) {
  const cp = BLG.d && BLG.d.cp && BLG.d.cp[name];
  if (!cp) return '';
  if (cp.rating) return `<span class="chip ${cp.ig ? 'chip-blue' : 'chip-amber'} blg-rt" data-tip="${blgX(name + ' — official rating ' + cp.rating + (cp.ig ? ' (investment grade)' : ' (below investment grade)'))}">${blgX(cp.rating)}</span>`;
  if (cp.type === 'ailab' || cp.type === 'neocloud') return `<span class="chip chip-grey blg-rt" data-tip="${blgX(name + ' has no public credit rating')}">unrated</span>`;
  return '';
}
/* owners, backers and the stakes it holds in its own customers — one list with a role column (was three prose lists) */
function blgPartnersOf(cur) {
  const out = [];
  for (const e of cur.equity || []) out.push({ who: e.holder, type: e.type, role: 'owner', bn: blgFin(e.pct) ? null : blgAmtOf(e.what), lab: blgFin(e.pct) ? blgPct(e.pct, false) : null, what: e.what || (blgFin(e.pct) ? blgPct(e.pct, false) : 'a stake'), src: e.src });
  for (const s of cur.support || []) out.push({ who: s.party, type: s.type, role: BLG_OUT.test(s.what || '') ? 'its' : blgKindKey(s.kind), kind: s.kind, bn: blgFin(s.bn) ? s.bn : null, what: s.what || '', src: s.src });
  return out.sort((a, b) => (blgFin(b.bn) ? b.bn : -1) - (blgFin(a.bn) ? a.bn : -1));
}
function blgCustomersHtml(S, cur) {
  if (!cur || !(cur.customers || []).length) return '';
  const tot = cur.total_bn, buyer = cur.side === 'buyer';
  const parts = cur.customers.slice().sort((a, b) => (a.type === 'other') - (b.type === 'other') || b.bn - a.bn);
  const maxBn = Math.max(1e-9, ...parts.map(c => (c.bn > 0 ? c.bn : 0)));
  const rows = parts.map(c => {
    const s = BLG_CP_SYMS[c.name], pct = tot && c.bn > 0 ? c.bn / tot : null;
    const nm = s && s !== S.symbol ? `<a data-cvgo="${blgX(s)}" data-tip="${blgX('Open ' + c.name)}">${blgX(c.name)}</a>` : `<span data-tip="${blgX(c.name)}">${blgX(c.name)}</span>`;
    const badges = [c.up_to ? '<span class="chip chip-amber" data-tip="An “up to” deal: the firm part is counted, the option is in the note">up to</span>' : '',
      c.delivered === 'partly' ? '<span class="chip chip-grey" data-tip="Part of this contract is already being delivered">partly</span>' : ''].join('');
    const amt = c.bn > 0 ? blgAmt(c.bn, maxBn, c.type, blgLoc(cur, c.bn)) : '<span class="muted" data-tip="A framework or option with no firm amount in the backlog">framework</span>';
    return `<tr><td class="nm"><i class="sw t-${blgX(c.type)}"></i>${nm}${blgRatingPill(c.name)}</td><td class="ty">${blgTypeChip(c.type)}</td><td class="amt">${amt}</td>`
      + `<td class="num sh">${pct === null ? '' : Math.round(pct * 100) + '%'}</td><td class="trm">${blgTrm(c.what, badges)}</td><td class="src">${blgSrcLinks(cur, c.src)}</td></tr>`;
  });
  const left = blgTable('cust', [`nm:${buyer ? 'Supplier' : cur.flow ? 'Came from' : 'Customer'}`, 'ty:Type', 'amt:Amount', 'sh:Share', 'trm:Contract', 'src:Src'], rows, 8, buyer ? 'suppliers' : 'customers');
  const ps = blgPartnersOf(cur), pmax = Math.max(1e-9, ...ps.map(p => (blgFin(p.bn) ? p.bn : 0)));
  const prow = ps.map(p => {
    const sym = blgTry(() => blgCpSym(p.who), null);
    const nm = sym && sym !== S.symbol ? `<a data-cvgo="${blgX(sym)}" data-tip="${blgX('Open ' + p.who)}">${blgX(p.who)}</a>` : `<span data-tip="${blgX(p.who)}">${blgX(p.who)}</span>`;
    const amt = blgFin(p.bn) && p.bn > 0 ? blgAmt(p.bn, pmax, p.type) : p.lab ? `<span class="blg-amt"><span class="v">${blgX(p.lab)}</span></span>` : '<span class="muted">—</span>';
    return `<tr><td class="nm"><i class="sw t-${blgX(p.type || 'other')}"></i>${nm}</td><td class="ty">${blgRoleChip(p.role, p.kind)}</td><td class="amt">${amt}</td><td class="trm">${blgTrm(p.what)}</td><td class="src">${blgSrcLinks(cur, p.src)}</td></tr>`;
  });
  const right = blgTable('prt', [`nm:${buyer ? 'It backs or funds' : 'Owner or backer'}`, 'ty:Role', 'amt:Amount', 'trm:Terms', 'src:Src'], prow, 6, buyer ? 'commitments' : 'partners');
  const conf = { h: ['sourced', 'chip-green', 'Every number from a filing or company release'], m: ['partly press', 'chip-amber', 'Some numbers from reputable press reports'], l: ['estimate', 'chip-red', 'Includes estimates — treat as indicative'] }[cur.conf] || null;
  const segN = parts.filter(c => c.bn > 0).length;
  return `<section class="cv-card blg-cust">
    <div class="blg-head"><h3>${buyer ? 'Who it has committed to buy from' : cur.flow ? 'Who the new business came from' : 'Who the backlog is with'} <span class="muted">— ${blgX(cur.measure || 'backlog')} ${blgLocUsd(cur, tot)}, ${blgDate(cur.as_of)}</span></h3>
      <span class="blg-resd">${cur.researched ? `researched ${blgDate(cur.researched)} · ` : ''}refreshed after each report</span>${conf ? `<span class="chip ${conf[1]}" data-tip="${blgX(conf[2])}">${conf[0]}</span>` : ''}</div>
    ${segN >= 2 ? `<div class="blg-bigbar">${blgStackHtml(cur, 0, null, false)}</div>` : ''}
    <div class="blg-g2${right ? '' : ' one'}"><div class="blg-gc">${left}</div>${right ? `<div class="blg-gc">${right}</div>` : ''}</div>
    ${blgTry(() => blgMwMiniHtml(S, cur), '')}
    ${blgSrcDetails(cur)}
  </section>`;
}
const BLG_CP_SYMS = { Microsoft: 'MSFT', Meta: 'META', Amazon: 'AMZN', Google: 'GOOGL', Oracle: 'ORCL', Apple: 'AAPL',
  Nvidia: 'NVDA', CoreWeave: 'CRWV', Nebius: 'NBIS', IREN: 'IREN', AMD: 'AMD', Broadcom: 'AVGO' };

/* ---------- reverse view: this company inside other companies' backlogs ----------
   2026-11-28: two aligned tables side by side — where it is a customer, and its ties (stakes it holds + backstops it
   gives, one table with a type column; were two prose lists). */
function blgExposureHtml(S, exp) {
  if (!exp) return '';
  const max = Math.max(1e-9, ...exp.asCust.map(x => (x.c.bn > 0 ? x.c.bn : 0)));
  const cust = exp.asCust.map(x => `<tr><td class="nm">${blgLink(x.id, x.r)}</td><td class="ty">${BLG_GRP_LAB[x.r.group] ? `<span class="blg-ty t-acc">${blgX(BLG_GRP_LAB[x.r.group])}</span>` : ''}</td>`
    + `<td class="amt">${x.c.bn > 0 ? blgAmt(x.c.bn, max, x.c.type) : '<span class="muted" data-tip="A framework or option with no firm amount in the backlog">framework</span>'}</td>`
    + `<td class="trm">${blgTrm(x.c.what, x.c.up_to ? '<span class="chip chip-amber" data-tip="An “up to” deal: the firm part is counted">up to</span>' : '')}</td><td class="src">${blgSrcLinks(x.r, x.c.src)}</td></tr>`);
  const ties = exp.stakes.map(x => ({ id: x.id, r: x.r, role: 'stake', bn: blgFin(x.e.pct) ? null : blgAmtOf(x.e.what), lab: blgFin(x.e.pct) ? blgPct(x.e.pct, false) : null, what: x.e.what || 'stake', src: x.e.src, type: x.e.type }))
    .concat(exp.backs.map(x => ({ id: x.id, r: x.r, role: blgKindKey(x.s.kind), kind: x.s.kind, bn: blgFin(x.s.bn) ? x.s.bn : null, what: x.s.what || '', src: x.s.src, type: x.s.type })))
    .sort((a, b) => (blgFin(b.bn) ? b.bn : -1) - (blgFin(a.bn) ? a.bn : -1));
  const tmax = Math.max(1e-9, ...ties.map(t => (blgFin(t.bn) ? t.bn : 0)));
  const tie = ties.map(t => `<tr><td class="nm">${blgLink(t.id, t.r)}</td><td class="ty">${blgRoleChip(t.role, t.kind)}</td>`
    + `<td class="amt">${blgFin(t.bn) && t.bn > 0 ? blgAmt(t.bn, tmax, 'acc') : t.lab ? `<span class="blg-amt"><span class="v">${blgX(t.lab)}</span></span>` : '<span class="muted">—</span>'}</td>`
    + `<td class="trm">${blgTrm(t.what)}</td><td class="src">${blgSrcLinks(t.r, t.src)}</td></tr>`);
  const n = exp.asCust.length, nm = blgX(exp.name);
  const left = blgTable('exp', ['nm:Supplier', 'ty:Group', `amt:${nm} owes`, 'trm:Contract', 'src:Src'], cust, 6, 'suppliers');
  const right = blgTable('ties', [`nm:${nm} ties to`, 'ty:Tie', 'amt:Amount', 'trm:Terms', 'src:Src'], tie, 6, 'ties');
  const facts = [n ? `<b>${blgBn(exp.total)}</b> owed to ${n} supplier${n === 1 ? '' : 's'}` : '', exp.rating ? `rated <b>${blgX(exp.rating)}</b>` : '',
    exp.stakes.length ? `stakes in ${exp.stakes.length}` : '', exp.backs.length ? `${exp.backs.length} backstop${exp.backs.length === 1 ? '' : 's'} or guarantee${exp.backs.length === 1 ? '' : 's'} given` : ''].filter(Boolean).join(' · ');
  return `<section class="cv-card blg-exp">
    <div class="blg-head"><h3 data-tip="As a customer, an owner and a guarantor. The same capacity can appear twice: a campus lease and the compute contract running on it.">${nm} in other companies' backlogs <span class="muted">— ${facts}</span></h3></div>
    <div class="blg-g2${left && right ? '' : ' one'}">${left ? `<div class="blg-gc">${left}</div>` : ''}${right ? `<div class="blg-gc">${right}</div>` : ''}</div>
  </section>`;
}
const BLG_GRP_LAB = { gpu_cloud: 'GPU cloud', campus_host: 'AI campus host', hyperscaler: 'hyperscaler', chip_supplier: 'chips', power_infra: 'power' };

/* ---------- conversion & execution (v2, 2026-10-19) ----------
   How fast signed work becomes revenue and cash, and whether orders still outrun delivery. Per-quarter series are
   rebuilt here from the SEC history (same windows as the pipeline: quarter-ago 91±25 days, year-ago 365±45 days). */
const BLG_C = { END: 0, RPO: 1, TTM: 2, REVQ: 3, CL: 4, CA: 5, AR: 6, PCT: 7 };
function blgV2Series(row) {
  if (!row || !row.h || row.h.length < 2) return [];
  const H = row.h, out = [];
  const back = (i, days, tol) => {
    let best = null;
    for (let j = i - 1; j >= 0; j--) {
      const gap = Math.abs(blgDays(H[j][0], H[i][0]) - days);
      if (gap <= tol && (best === null || gap < best[0])) best = [gap, j];
      if (blgDays(H[j][0], H[i][0]) > days + tol) break;
    }
    return best ? best[1] : null;
  };
  for (let i = 0; i < H.length; i++) {
    const h = H[i], qi = back(i, 91, 25), yi = back(i, 365, 45), q = qi === null ? null : H[qi], y = yi === null ? null : H[yi];
    const o = { d: h[0], rpo: h[1], ttm: h[2], revq: h[3], pct: blgFin(h[7]) ? h[7] : null, qi };
    if (q && blgFin(h[3]) && blgFin(q[1]) && q[1] > 0) { o.conv_q = h[3] / q[1]; o.book_q = h[3] + h[1] - q[1]; o.open_q = q[1]; }
    if (y && blgFin(h[2]) && blgFin(y[1]) && y[1] > 0) { o.conv_yr = h[2] / y[1]; o.book_y = h[2] + h[1] - y[1]; o.b2b_y = h[2] > 0 ? o.book_y / h[2] : null; o.open_y = y[1]; }
    out.push(o);
  }
  // 12-month conversion = the last four quarterly rates summed (same rule as build_backlog.py conv12), so a fast-growing
  // backlog does not inflate it; year-ago ratio only when a quarter is missing
  out.forEach(o => {
    let s = 0, n = 0, c = o;
    while (c && n < 4 && blgFin(c.conv_q)) { s += c.conv_q; n++; c = c.qi === null ? null : out[c.qi]; }
    o.conv_y = n === 4 && s >= 0 && s <= 6 ? s : (blgFin(o.conv_yr) && o.conv_yr <= 6 ? o.conv_yr : null);
  });
  return out;
}
function blgSpark(vals, cls) {
  const v = vals.filter(blgFin);
  if (v.length < 3) return '';
  const W = 64, Hh = 18, lo = Math.min(...v), hi = Math.max(...v), span = hi - lo || 1;
  const pts = vals.map((x, i) => (blgFin(x) ? `${(i / (vals.length - 1) * W).toFixed(1)},${(Hh - 2 - (x - lo) / span * (Hh - 4)).toFixed(1)}` : null)).filter(Boolean);
  return `<svg class="blg-spark ${cls || ''}" viewBox="0 0 ${W} ${Hh}" width="${W}" height="${Hh}" aria-hidden="true"><polyline points="${pts.join(' ')}"/></svg>`;
}
const blgPctPlain = x => (blgFin(x) ? (Math.abs(x) >= 10 ? Math.round(x * 100) + '%' : (x * 100).toFixed(x * 100 >= 10 ? 0 : 1) + '%') : '—');
function blgConvVerdict(nm, k, cur) {
  const L = [];
  if (blgFin(k.conv_12) && k.conv_12 <= 1.2) {
    const rr = blgFin(k.revq) && k.revq > 0 ? k.rpo / (k.revq * 4) : null;
    let t = k.conv_basis === 'q'
      ? `Over the last 12 months ${nm} delivered revenue worth <b>${blgPctPlain(k.conv_12)}</b> of its backlog${blgFin(k.conv_q) ? ` (${blgPctPlain(k.conv_q)} last quarter)` : ''}`
      : `${nm}'s revenue over the last 12 months equals <b>${blgPctPlain(k.conv_12)}</b> of its backlog a year ago${blgFin(k.conv_q) ? ` (${blgPctPlain(k.conv_q)} last quarter)` : ''}`;
    if (rr !== null && rr <= 60) t += ` — at today's revenue run-rate the backlog lasts about <b>${blgYrs(rr)}</b>`;
    if (blgFin(k.conv_12_0) && Math.abs(k.conv_12 - k.conv_12_0) >= 0.02) t += k.conv_12 < k.conv_12_0 ? `. Conversion slowed from ${blgPctPlain(k.conv_12_0)} a year earlier: signed work is piling up faster than it is delivered` : `. Conversion sped up from ${blgPctPlain(k.conv_12_0)} a year earlier`;
    if (k.conv_basis === 'q' && blgFin(k.yoy) && k.yoy >= 0.5) t += `. The backlog is ${blgX2(1 + k.yoy)} what it was a year ago, so dividing a year's revenue by that old, smaller backlog${blgFin(k.conv_y) ? ` (${blgPctPlain(k.conv_y)})` : ''} would overstate the pace`;
    L.push(t + '.');
  } else if (blgFin(k.conv_12)) {
    L.push(`${nm}'s revenue is <b>${blgX2(k.conv_12)}</b> ${k.conv_basis === 'q' ? 'the backlog it started each quarter with, over the last 12 months' : 'its year-ago backlog'} — most sales never sit in the reported backlog, so read order momentum below rather than the burn rate.`);
  }
  if (blgFin(k.crpo) && blgFin(k.crpo_pct)) L.push(`<b>${blgPctPlain(k.crpo_pct)}</b> of the backlog (≈ ${blgM(k.crpo, 'USD').replace('$', '$')}) is scheduled to become revenue within 12 months${blgFin(k.crpo_cov) ? ` — ${blgX2(k.crpo_cov)} last year's revenue` : ''}${blgFin(k.realiz) ? `; a year ago the backlog promised a slice that revenue then ${k.realiz >= 1 ? 'covered' : 'fell short of'} (${blgX2(k.realiz)})` : ''}.`);
  else if (blgFin(k.band_m) && blgFin(k.band_p)) L.push(`${blgPctPlain(k.band_p)} of the backlog is due within ${k.band_m} months (the company's first time band).`);
  if (blgFin(k.b2b_ttm)) L.push(k.b2b_ttm < 0 ? 'Over 12 months the backlog fell by more than the revenue delivered — cancellations or contract rewrites.' : `New orders over 12 months ran at <b>${blgX2(k.b2b_ttm)}</b> revenue${blgFin(k.book_yoy) ? `, orders ${k.book_yoy >= 0 ? 'up' : 'down'} ${blgPct(Math.abs(k.book_yoy), false)} on the year before` : ''}.`);
  if (blgFin(k.gap) && blgFin(k.rev_yoy)) {
    const bg = k.gap + k.rev_yoy;
    L.push(Math.abs(k.gap) < 0.05 ? `Backlog (${blgPct(bg)}) and revenue (${blgPct(k.rev_yoy)}) are growing in step.`
      : k.gap > 0 ? `Backlog is growing ${blgPct(bg)} against revenue ${blgPct(k.rev_yoy)} — demand is outrunning delivery.`
      : `Revenue (${blgPct(k.rev_yoy)}) is growing faster than the backlog (${blgPct(bg)}) — delivery is catching up with signed work.`);
  }
  const cash = [];
  if (blgFin(k.pp_m)) cash.push(`customers have prepaid <b>${k.pp_m.toFixed(1)} months</b> of revenue`);
  if (blgFin(k.ub_days)) cash.push(`${Math.round(k.ub_days)} days of revenue are booked but not yet billed`);
  if (blgFin(k.ocf_rev)) cash.push(`operating cash flow is ${blgPctPlain(k.ocf_rev)} of revenue`);
  if (cash.length) L.push(cash.join('; ').replace(/^./, c => c.toUpperCase()) + '.');
  if (cur && cur.side !== 'buyer' && blgFin(cur.b2b_reported)) L.push(`Reported book-to-bill: <b>${blgX2(cur.b2b_reported)}</b>${cur.orders_as_of ? ` (${blgDate(cur.orders_as_of)})` : ''}.`);
  return L.join(' ');
}
/* the conversion read in one line (the full paragraph is folded behind "Full read") */
function blgConvHead(k, cur) {
  const bits = [];
  if (k) {
    if (blgFin(k.conv_12) && k.conv_12 <= 1.2) {
      bits.push(`<b>${blgPctPlain(k.conv_12)}</b> of the backlog delivered in 12 months`);
      const rr = blgFin(k.revq) && k.revq > 0 ? k.rpo / (k.revq * 4) : null;
      if (rr !== null && rr <= 60) bits.push(`lasts ~<b>${blgYrs(rr)}</b> at today's run-rate`);
    } else if (blgFin(k.conv_12)) bits.push(`revenue is <b>${blgX2(k.conv_12)}</b> the backlog — most sales never sit in it`);
    else if (blgFin(k.crpo_pct)) bits.push(`<b>${blgPctPlain(k.crpo_pct)}</b> of the backlog is due within 12 months`);
    if (blgFin(k.b2b_ttm)) bits.push(k.b2b_ttm < 0 ? 'net cancellations over 12 months' : `orders <b>${blgX2(k.b2b_ttm)}</b> revenue over 12 months`);
  }
  if (!bits.length && cur && cur.side !== 'buyer' && blgFin(cur.b2b_reported)) bits.push(`reported book-to-bill <b>${blgX2(cur.b2b_reported)}</b>`);
  return bits.slice(0, 3).join(' · ');
}
/* 2026-11-28: one row of small cards (sparklines inline, ≤ 8 in view, the rest folded), the read folded, and the charts —
   backlog over time beside the bridge, orders and conversion — in one 2–4 column grid (each chart only when it has data) */
function blgConvHtml(S, row, cur) {
  const k = row && !row.k.stale ? row.k : null;
  const hasCur = cur && cur.side !== 'buyer' && (blgFin(cur.b2b_reported) || blgFin(cur.orders_ttm_bn) || blgFin(cur.funded_pct) || blgFin(cur.mw_contracted) || blgFin(cur.eac_net_bn) || (cur.units && blgFin(cur.units.backlog) && blgFin(cur.units.delivered_q)));
  const ser = blgV2Series(k ? row : null);
  const sp = f => blgSpark(ser.slice(-12).map(f));
  const C = [], add = (p, o) => { o.p = p; C.push(o); };
  if (k) {
    const nmConv = blgFin(k.conv_12) && k.conv_12 > 1.2;
    if (blgFin(k.conv_12)) add(10, { k: '12-month conversion', v: nmConv ? blgX2(k.conv_12) : blgPctPlain(k.conv_12),
      s: blgFin(k.conv_12_0) ? `was ${nmConv || k.conv_12_0 > 1.2 ? blgX2(k.conv_12_0) : blgPctPlain(k.conv_12_0)} a year earlier` : (k.conv_basis !== 'q' ? 'revenue ÷ backlog a year ago' : blgFin(k.yoy) && k.yoy >= 0.5 ? `backlog ${blgX2(1 + k.yoy)} a year ago` : 'sum of the last 4 quarters'),
      tip: k.conv_basis === 'q' ? 'The last four quarters added up: each quarter\'s revenue ÷ the backlog it started that quarter with — the per-quarter rate over a year, so a backlog that grew fast does not flatter it. Above 100% = most revenue is not from the reported backlog.' : 'Last-12-month revenue ÷ backlog a year earlier (quarterly backlog history is incomplete). Above 100% = most revenue is not from the reported backlog.',
      spark: sp(o => o.conv_y), cls: nmConv ? 'blg-nm' : (blgFin(k.conv_12_0) && k.conv_12 < k.conv_12_0 - 0.02 ? 'blg-warn' : '') });
    if (blgFin(k.conv_q)) add(12, { k: 'Per quarter', v: blgPctPlain(k.conv_q), s: `≈ ${blgPctPlain(Math.min(1, 1 - Math.pow(1 - Math.min(k.conv_q, .99), 4)))} a year at this pace`, tip: 'Quarter revenue ÷ backlog at the start of the quarter — the burn rate' });
    if (blgFin(k.crpo)) add(14, { k: 'Due in 12 months', v: blgM(k.crpo, row.ccy), s: `${blgPctPlain(k.crpo_pct)} of backlog${blgFin(k.crpo_cov) ? ` · ${blgX2(k.crpo_cov)} rev.` : ''}`,
      tip: `Backlog the company expects to turn into revenue within a year — read from ${k.n12_src === 'filing' ? 'the time bands in its latest filing\'s XBRL' : 'its SEC tag'}${blgFin(k.crpo_cov) ? `; ${blgX2(k.crpo_cov)} trailing revenue` : ''}. Against trailing revenue it is the growth already locked in for the next 12 months.`, spark: sp(o => o.pct) });
    else if (blgFin(k.band_m) && blgFin(k.band_p)) add(14, { k: `Due in ${k.band_m} months`, v: blgPctPlain(k.band_p), s: `≈ ${blgM(k.rpo * k.band_p, row.ccy)} of backlog`, tip: `The company's first time band is ${k.band_m} months, not 12, so this is the share due within ${k.band_m} months (from its filing's XBRL)` });
    if (blgFin(k.b2b_ttm)) add(16, { k: 'Book-to-bill 12m', v: k.b2b_ttm < 0 ? 'net cancel' : blgX2(k.b2b_ttm), s: blgFin(k.book_y) ? `orders ${blgM(k.book_y, row.ccy)} vs ${blgM(k.ttm, row.ccy)}` : '',
      tip: `Implied orders over 12 months (revenue + backlog change) ÷ revenue. Above 1× the backlog is growing.${blgFin(k.book_y) ? ` Orders ${blgM(k.book_y, row.ccy)} against revenue ${blgM(k.ttm, row.ccy)}.` : ''}`, spark: sp(o => o.b2b_y), cls: k.b2b_ttm < 1 ? 'blg-warn' : '' });
    if (blgFin(k.book_yoy)) add(20, { k: 'Orders growth', v: `<span class="${k.book_yoy >= 0 ? 'pos' : 'neg'}">${blgPct(k.book_yoy)}</span>`, s: '12m orders vs the 12m before', tip: 'Change in 12-month implied orders — the demand signal behind the backlog' });
    if (blgFin(k.revq) && k.revq > 0 && k.rpo / (k.revq * 4) <= 60) add(24, { k: 'Run-rate years', v: blgYrs(k.rpo / (k.revq * 4)), s: 'backlog ÷ (last qtr rev × 4)', tip: 'How long today\'s backlog lasts at the current quarterly revenue run-rate (coverage uses trailing 12-month revenue, which lags a fast grower)' });
    if (blgFin(k.gap) && blgFin(k.rev_yoy)) add(26, { k: 'Backlog vs revenue', v: `${k.gap >= 0 ? '+' : '−'}${Math.round(Math.abs(k.gap) * 100)} pp`, s: `backlog ${blgPct(k.gap + k.rev_yoy)} · rev. ${blgPct(k.rev_yoy)}`,
      tip: `Backlog growth minus revenue growth over a year (backlog ${blgPct(k.gap + k.rev_yoy)}, revenue ${blgPct(k.rev_yoy)}). Positive = demand outrunning delivery (capacity-bound); negative = the backlog is being drawn down.`, cls: Math.abs(k.gap) > 1 ? 'blg-nm' : '' });
    if (blgFin(k.realiz)) add(28, { k: 'Delivered vs scheduled', v: blgX2(k.realiz), s: 'TTM rev ÷ 12m slice a year ago', tip: 'What the backlog said would land in 12 months a year ago, against the revenue actually booked since. Below 1× = slippage.', cls: k.realiz < 1 ? 'blg-warn' : '' });
    if (blgFin(k.ocf_rev)) add(30, { k: 'Cash from ops', v: blgPctPlain(k.ocf_rev), s: `of revenue, FY to ${blgShortDate(k.fy)}`, tip: 'Operating cash flow ÷ revenue for the latest fiscal year — how much delivered revenue becomes cash', cls: k.ocf_rev < 0 ? 'blg-warn' : '' });
    if (blgFin(k.capex_rev)) add(32, { k: 'Capex', v: blgPctPlain(k.capex_rev), s: `of revenue${blgFin(k.capex_bl) ? ` · ${blgPctPlain(k.capex_bl)} of backlog` : ''}`, tip: 'Capital spending ÷ revenue (latest fiscal year): the build-out it takes to deliver the backlog', cls: k.capex_rev > 0.5 ? 'blg-warn' : '' });
    if (blgFin(k.bill_yoy) && blgFin(k.cl) && k.clp >= 0.03) add(34, { k: 'Billings growth', v: `<span class="${k.bill_yoy >= 0 ? 'pos' : 'neg'}">${blgPct(k.bill_yoy)}</span>`, s: `vs revenue ${blgPct(k.rev_yoy)}`, tip: 'Calculated billings = revenue + change in contract liabilities (12 months). Billings ahead of revenue = prepayments building up — a subscription health signal.' });
    if (blgFin(k.clrr_r)) add(36, { k: 'Prepaid converted', v: blgPctPlain(k.clrr_r), s: `of opening prepaid, FY to ${blgShortDate(k.fy)}`, tip: 'Revenue recognised during the year out of the contract liabilities (prepayments) held at its start' });
    if (blgFin(k.ub_days)) add(38, { k: 'Unbilled days', v: `${Math.round(k.ub_days)} d`, s: 'contract assets ÷ qtr revenue', tip: 'Revenue recognised but not yet invoiced (contract assets). Rising unbilled days = work ahead of billing — watch for cost overruns or slow milestones.', cls: k.ub_days > 90 ? 'blg-warn' : '' });
  }
  if (hasCur) {
    if (blgFin(cur.funded_pct)) add(17, { k: 'Funded backlog', v: blgPctPlain(cur.funded_pct), s: 'appropriated by the customer', tip: 'Share of a defence backlog already funded by government appropriations' });
    if (blgFin(cur.eac_net_bn)) add(18, { k: 'Net EAC adjustments', v: `<span class="${cur.eac_net_bn >= 0 ? 'pos' : 'neg'}">${cur.eac_net_bn >= 0 ? '+' : '−'}${blgLoc(cur, Math.abs(cur.eac_net_bn))}</span>`, s: cur.eac_as_of ? blgDate(cur.eac_as_of) : 'latest period', tip: 'Net profit-booking-rate (estimate-at-completion) adjustments on long contracts: positive = programmes running better than costed, negative = overruns. The cleanest execution signal for contractors.', cls: cur.eac_net_bn < 0 ? 'blg-warn' : '' });
    if (blgFin(cur.b2b_reported)) add(19, { k: 'Reported book-to-bill', v: blgX2(cur.b2b_reported), s: cur.orders_as_of ? blgDate(cur.orders_as_of) : 'company-reported', tip: 'Orders ÷ revenue as the company reports it' });
    if (blgFin(cur.mw_contracted)) add(21, { k: 'Capacity contracted', v: `${Math.round(cur.mw_contracted)} MW`, s: blgFin(cur.mw_energised) ? `${Math.round(cur.mw_energised)} MW energised (${Math.round(cur.mw_energised / cur.mw_contracted * 100)}%)` : '', tip: 'Megawatts under contract vs megawatts already powered and delivering' });
    if (cur.units && blgFin(cur.units.backlog) && blgFin(cur.units.delivered_q) && cur.units.delivered_q > 0) add(22, { k: `${blgX(cur.units.label || 'Units')} backlog`, v: `${Math.round(cur.units.backlog).toLocaleString('en-US')}`, s: `${Math.round(cur.units.delivered_q)}/qtr · ${blgYrs(cur.units.backlog / (cur.units.delivered_q * 4))} at that rate`, tip: `Backlog in units against the latest quarterly delivery rate (${Math.round(cur.units.delivered_q)} delivered last quarter) — the production-rate view of conversion (aircraft, ships)` });
    if (blgFin(cur.orders_ttm_bn)) add(40, { k: 'Orders 12m', v: blgLoc(cur, cur.orders_ttm_bn), s: 'company-reported', tip: 'Order intake over the last four quarters as reported' });
  }
  /* charts, each only when it has something to draw */
  const charts = [];
  const hist = blgChartCardHtml(row, cur, !C.length);
  if (hist) charts.push(hist);
  if (k && ser.some(o => blgFin(o.open_q) || blgFin(o.open_y))) charts.push(`<div class="blg-cbox"><div class="blg-head"><h4 data-tip="Opening backlog + implied new orders − revenue delivered = closing backlog">Backlog bridge</h4><div class="cmp-seg" role="group" aria-label="Bridge period"><button type="button" data-blg-br="q" class="${BLG.br !== 'y' ? 'on' : ''}">Quarter</button><button type="button" data-blg-br="y" class="${BLG.br === 'y' ? 'on' : ''}">12 months</button></div></div><div id="blg-bridge" class="blg-chart blg-chart-sm"></div></div>`);
  if (k && ser.filter(o => blgFin(o.book_q) && blgFin(o.revq)).length >= 2) charts.push(`<div class="blg-cbox"><div class="blg-head"><h4 data-tip="Quarterly; implied orders = revenue + backlog change. The line is book-to-bill over 12 months (right-hand scale).">Orders vs revenue <span class="muted">— quarterly</span></h4></div><div id="blg-orders" class="blg-chart blg-chart-sm"></div></div>`);
  if (k && ser.filter(o => blgFin(o.conv_y) && o.conv_y <= 6).length >= 2) charts.push(`<div class="blg-cbox"><div class="blg-head"><h4 data-tip="Last four quarters added up: each quarter's revenue ÷ its opening backlog">Conversion over time <span class="muted">— 12 months</span></h4></div><div id="blg-convc" class="blg-chart blg-chart-sm"></div></div>`);
  if (!C.length && !charts.length) return '';
  const nm = blgX(blgShort(S.name) || blgSym(S.symbol));
  const full = k ? blgConvVerdict(nm, k, cur) : '';
  let head = blgConvHead(k, cur);
  if (!C.length && hist) { const hs = blgSeries(row, cur), sec = hs.some(p => p.src === 'sec'), co = hs.some(p => p.src === 'co'); head = `${sec ? `quarter-end RPO from SEC filings${co ? ' + company-reported points' : ''}` : `company-reported ${blgX((cur && cur.measure) || 'backlog')}`}, against trailing revenue`; }
  return `<section class="cv-card blg-conv"><div class="blg-head blg-vhead"><h3${head ? ` data-tip="${blgX(blgPlain(head))}"` : ''}>${C.length ? 'Conversion &amp; execution' : 'Backlog over time'}${head ? ` <span class="muted">— ${head}</span>` : ''}</h3>${full ? blgMore('conv', 'Full read', `<p>${full}</p>`, 'blg-read') : ''}</div>
    ${blgCards(C, 8, 'conv', 'blg-mini')}
    ${charts.length ? `<div class="blg-cgrid n${charts.length}">${charts.join('')}</div>` : ''}
  </section>`;
}
/* backlog bridge: opening + orders - revenue = closing (quarter or 12 months) */
function blgDrawBridge() {
  const box = document.getElementById('blg-bridge');
  if (!box || !BLG.S) return;
  const row = blgSec(BLG.S.symbol), ser = blgV2Series(row), ccy = row ? row.ccy : 'USD';
  const y = BLG.br === 'y';
  const last = [...ser].reverse().find(o => (y ? blgFin(o.open_y) : blgFin(o.open_q)));
  if (!last) { box.innerHTML = '<p class="cv-note">Not enough quarterly history for a bridge.</p>'; return; }
  const open = y ? last.open_y : last.open_q, rev = y ? last.ttm : last.revq, close = last.rpo, orders = close - open + rev;
  const W = Math.max(260, box.clientWidth || 360), H = 190, ml = 8, mr = 8, mt = 18, mb = 34;
  const steps = [['Opening', open, 'tot'], ['+ Orders', orders, orders >= 0 ? 'up' : 'down'], ['− Revenue', -rev, 'down'], ['Closing', close, 'tot']];
  const top = Math.max(open, open + Math.max(0, orders), close) * 1.1 || 1, bot = Math.min(0, open + Math.min(0, orders), open + orders - rev);
  const yy = v => mt + (top - v) / (top - bot) * (H - mt - mb);
  const bw = (W - ml - mr) / 4;
  let run = 0, g = '';
  steps.forEach(([lab, v, kind], i) => {
    let a, b;
    if (kind === 'tot') { a = 0; b = v; run = v; } else { a = run; b = run + v; run = b; }
    const x = ml + i * bw + bw * 0.18, w = bw * 0.64, y1 = yy(Math.max(a, b)), y2 = yy(Math.min(a, b));
    g += `<rect x="${x.toFixed(1)}" y="${y1.toFixed(1)}" width="${w.toFixed(1)}" height="${Math.max(1, y2 - y1).toFixed(1)}" class="wf ${kind}" rx="2"/>`;
    g += `<text x="${(x + w / 2).toFixed(1)}" y="${(y1 - 4).toFixed(1)}" class="ax vl" text-anchor="middle">${blgM(Math.abs(v), ccy)}</text>`;
    g += `<text x="${(x + w / 2).toFixed(1)}" y="${H - 18}" class="ax" text-anchor="middle">${lab}</text>`;
    if (i < 3) g += `<line x1="${(x + w).toFixed(1)}" x2="${(x + bw).toFixed(1)}" y1="${yy(run).toFixed(1)}" y2="${yy(run).toFixed(1)}" class="wfl"/>`;
  });
  g += `<text x="${W / 2}" y="${H - 3}" class="ax" text-anchor="middle">${y ? 'Last 12 months' : 'Quarter'} to ${blgDate(last.d)} · book-to-bill ${blgX2(rev > 0 ? orders / rev : null)}</text>`;
  box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="Backlog bridge">${g}</svg>`;
}
/* implied orders vs revenue per quarter, book-to-bill (12 months) as a line */
function blgDrawOrders() {
  const box = document.getElementById('blg-orders');
  if (!box || !BLG.S) return;
  const row = blgSec(BLG.S.symbol), ccy = row ? row.ccy : 'USD';
  const ser = blgV2Series(row).filter(o => blgFin(o.book_q) && blgFin(o.revq)).slice(-12);
  if (ser.length < 2) { box.innerHTML = '<p class="cv-note">Orders need consecutive quarterly backlog figures.</p>'; return; }
  const W = Math.max(260, box.clientWidth || 360), H = 190, ml = 46, mr = 30, mt = 10, mb = 26;
  const hi = Math.max(...ser.map(o => Math.max(o.book_q, o.revq))) * 1.1, lo = Math.min(0, ...ser.map(o => o.book_q)) * 1.1;
  const yv = v => mt + (hi - v) / (hi - lo || 1) * (H - mt - mb);
  const n = ser.length, bw = (W - ml - mr) / n;
  const b2b = ser.map(o => (blgFin(o.b2b_y) ? o.b2b_y : null)), bmax = Math.max(1.5, ...b2b.filter(blgFin)) * 1.1;
  const yb = v => mt + (bmax - v) / bmax * (H - mt - mb);
  let g = [0, hi / 2, hi].map(v => `<line x1="${ml}" x2="${W - mr}" y1="${yv(v).toFixed(1)}" y2="${yv(v).toFixed(1)}" class="gl"/><text x="${ml - 5}" y="${(yv(v) + 3.5).toFixed(1)}" class="ax" text-anchor="end">${blgM(v, ccy)}</text>`).join('');
  ser.forEach((o, i) => {
    const x = ml + i * bw, w = bw * 0.36;
    const ob = Math.min(yv(0), yv(o.book_q)), oh = Math.abs(yv(o.book_q) - yv(0));
    g += `<rect x="${(x + bw * 0.12).toFixed(1)}" y="${ob.toFixed(1)}" width="${w.toFixed(1)}" height="${Math.max(1, oh).toFixed(1)}" class="ord${o.book_q < 0 ? ' neg' : ''}" rx="1.5"><title>${blgDate(o.d)} · orders ${blgM(o.book_q, ccy)}</title></rect>`;
    g += `<rect x="${(x + bw * 0.5).toFixed(1)}" y="${yv(o.revq).toFixed(1)}" width="${w.toFixed(1)}" height="${Math.max(1, yv(0) - yv(o.revq)).toFixed(1)}" class="rvb" rx="1.5"><title>${blgDate(o.d)} · revenue ${blgM(o.revq, ccy)}</title></rect>`;
    const step = Math.max(1, Math.ceil(44 / bw));
    if ((n - 1 - i) % step === 0) g += `<text x="${(x + bw / 2).toFixed(1)}" y="${H - 8}" class="ax" text-anchor="middle">${blgShortDate(o.d)}</text>`;
  });
  const pts = b2b.map((v, i) => (blgFin(v) ? `${(ml + i * bw + bw / 2).toFixed(1)},${yb(v).toFixed(1)}` : null)).filter(Boolean);
  if (pts.length > 1) g += `<polyline points="${pts.join(' ')}" class="b2bl"/><line x1="${ml}" x2="${W - mr}" y1="${yb(1).toFixed(1)}" y2="${yb(1).toFixed(1)}" class="one"/><text x="${W - mr + 3}" y="${(yb(1) + 3.5).toFixed(1)}" class="ax">1×</text>`;
  box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="Orders vs revenue by quarter">${g}</svg>
    <div class="blg-legend"><span><i class="sw blg-sw-ord"></i>Orders (implied)</span><span><i class="sw blg-sw-rv"></i>Revenue</span><span data-tip="Book-to-bill over 12 months, right-hand scale"><i class="ln"></i>B2B 12m (right)</span></div>`;
}
/* 12-month conversion over time */
function blgDrawConv() {
  const box = document.getElementById('blg-convc');
  if (!box || !BLG.S) return;
  const row = blgSec(BLG.S.symbol);
  const ser = blgV2Series(row).filter(o => blgFin(o.conv_y) && o.conv_y <= 6);
  if (ser.length < 2) { box.innerHTML = '<p class="cv-note">Needs two years of backlog history.</p>'; return; }
  const W = Math.max(260, box.clientWidth || 360), H = 190, ml = 40, mr = 10, mt = 12, mb = 26;
  const hi = Math.max(...ser.map(o => o.conv_y)) * 1.15, n = ser.length;
  const xv = i => ml + (n === 1 ? 0 : i / (n - 1)) * (W - ml - mr), yv = v => mt + (hi - v) / hi * (H - mt - mb);
  let g = [0, hi / 2, hi].map(v => `<line x1="${ml}" x2="${W - mr}" y1="${yv(v).toFixed(1)}" y2="${yv(v).toFixed(1)}" class="gl"/><text x="${ml - 5}" y="${(yv(v) + 3.5).toFixed(1)}" class="ax" text-anchor="end">${Math.round(v * 100)}%</text>`).join('');
  g += `<polyline points="${ser.map((o, i) => `${xv(i).toFixed(1)},${yv(o.conv_y).toFixed(1)}`).join(' ')}" class="cvl"/>`;
  g += ser.map((o, i) => `<circle cx="${xv(i).toFixed(1)}" cy="${yv(o.conv_y).toFixed(1)}" r="2.4" class="cvd"><title>${blgDate(o.d)} · ${Math.round(o.conv_y * 100)}% 12-month conversion</title></circle>`).join('');
  const stepC = Math.max(1, Math.ceil(44 / ((W - ml - mr) / Math.max(1, n - 1))));
  ser.forEach((o, i) => { if ((n - 1 - i) % stepC === 0) g += `<text x="${xv(i).toFixed(1)}" y="${H - 8}" class="ax" text-anchor="${i === n - 1 ? 'end' : i === 0 ? 'start' : 'middle'}">${blgShortDate(o.d)}</text>`; });
  const lastC = ser[n - 1];
  g += `<text x="${xv(n - 1).toFixed(1)}" y="${(yv(lastC.conv_y) - 7).toFixed(1)}" class="ax vl" text-anchor="end">${Math.round(lastC.conv_y * 100)}%</text>`;
  box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="Backlog conversion over time">${g}</svg>`;
}

/* ---------- who it sells to: every company, from its Business profile (named customers, no amounts) ----------
   2026-11-28: one chip line under the KPI cards (was a card); the explanation sits on hover */
function blgSellsHtml(S, cur) {
  if (cur && (cur.customers || []).some(blgNamed)) return '';      // the ledger already names them
  return `<div class="blg-sells" id="blg-sells"><span class="lab">Sells to</span><span class="muted">reading the Business profile…</span></div>`;
}
function blgSellsFill(S) {
  const box = document.getElementById('blg-sells');
  if (!box || typeof cmpProfLoad !== 'function') { if (box) box.remove(); return; }
  cmpProfLoad().then(() => {
    if (!BLG.S || BLG.S.symbol !== S.symbol || !document.getElementById('blg-sells')) return;
    const pr = typeof cmpProf === 'function' ? cmpProf(S.symbol) : null;
    const cust = pr && Array.isArray(pr.cust) ? pr.cust.filter(Boolean) : [];
    if (!cust.length) { box.remove(); return; }
    const CAP = 10;
    const chips = cust.map((c, i) => {
      const sym = BLG_CP_SYMS[c] || ((BLG.d && BLG.d.cp && BLG.d.cp[c] && BLG.d.cp[c].sym) || null);
      const x = i >= CAP ? ' x' : '';
      return sym && sym !== S.symbol ? `<a class="blg-cchip${x}" data-cvgo="${blgX(sym)}" data-tip="${blgX('Open ' + c)}">${blgX(c)}</a>` : `<span class="blg-cchip${x}">${blgX(c)}</span>`;
    }).join('') + (cust.length > CAP ? `<button type="button" class="blg-link blg-sellsx" data-blg-sells="1">+${cust.length - CAP} more</button>` : '');
    const thin = pr.conf === 'l', sec = !!blgSec(S.symbol);
    const note = `Named customers and customer groups from the company profile${thin ? ' (a thin profile — verify)' : ''}. ${sec ? 'No dollar split: the company does not break its backlog down by customer.' : 'No backlog figure to split — these are the buyers the business depends on.'} Where a buyer's contracts are public, they appear in the counterparty ledger on Peer backlogs.`;
    box.innerHTML = `<span class="lab" data-tip="${blgX(note)}">Sells to</span>${chips}<span class="muted blg-sellsn" data-tip="${blgX(note)}">${thin ? 'thin profile · ' : ''}${sec ? 'no $ split' : 'no backlog to split'} · <button type="button" class="blg-link" data-blg-pg="peers">ledger on Peer backlogs</button></span>`;
  });
}
/* ---------- largest backlogs on the Cockpit (SEC + ledger, USD) ---------- */
function blgTopList() {
  const D = BLG.d;
  if (D._top) return D._top;
  const seen = new Set(), list = [];
  for (const [sym, r] of Object.entries(D.rows)) {
    if (r.ccy !== 'USD' || r.k.stale) continue;
    const cur = D.cur && D.cur[sym];
    list.push({ sym, v: r.k.rpo, k: r.k, cur, name: (cur && cur.name) || null });
    seen.add(sym);
  }
  for (const [id, c] of Object.entries(D.cur || {})) {
    if (seen.has(id) || c.side === 'buyer' || c.flow || !blgFin(c.total_bn) || c.conf === 'l') continue;
    if (c.sym && D.alias && D.alias[c.sym] && seen.has(D.alias[c.sym])) continue;
    list.push({ sym: c.sym || null, id, v: c.total_bn * 1000, k: null, cur: c, name: c.name });
  }
  list.sort((a, b) => b.v - a.v);
  return (D._top = list);
}
function blgTopRank(S) {
  if (!S) return null;
  const D = BLG.d, list = blgTopList(), al = D.alias || {};
  const i = list.findIndex(x => x.sym && (x.sym === S.symbol || al[S.symbol] === x.sym));
  return i < 0 ? null : { rank: i + 1, n: list.length, x: list[i] };
}
/* the board's verdict line + KPI cards (2026-11-28; the two-sentence lead it replaces is in "Full read").
   All companies board 'backlogs' since 2026-11-28 PM: S is the open company, or null */
function blgTopHeadHtml(S) {
  const D = BLG.d;
  if (!D) return '';
  const list = blgTopList(), rk = blgTopRank(S), nm = S ? blgX(blgShort(S.name) || blgSym(S.symbol)) : '', sym = S ? blgX(blgSym(S.symbol)) : '';
  const tot = list.reduce((t, x) => t + x.v, 0), t5 = list.slice(0, 5), t5v = t5.reduce((t, x) => t + x.v, 0), sh5 = tot > 0 ? Math.round(t5v / tot * 100) : 0;
  const lab = x => blgX(x.sym ? blgSym(x.sym) : (x.name || x.id));
  const lead = `${rk ? `${nm} ranks <b>#${rk.rank}</b> of the ${list.length} companies with a current US-dollar backlog (${blgM(rk.x.v, 'USD')}).` : S ? `${nm} has no current US-dollar backlog figure, so it is not ranked.` : `${list.length} companies carry a current US-dollar backlog.`} The five largest — ${t5.map(lab).join(', ')} — hold <b>${sh5}%</b> of the ${blgM(tot, 'USD')} on this list.`;
  const head = `${rk ? `<b>${nm}</b> ranks <b>#${rk.rank}</b> of ${list.length} (${blgM(rk.x.v, 'USD')})` : S ? `<b>${nm}</b> has no current US-dollar backlog, so it is not ranked` : `<b>${list.length}</b> companies ranked by US-dollar backlog`}; the five largest hold <b>${sh5}%</b> of the ${blgM(tot, 'USD')} on the list`;
  const C = [{ p: 1, k: 'Companies ranked', v: String(list.length), s: `of ${D.n} with a backlog figure`, tip: 'Current US-dollar backlogs: SEC filings plus company tallies (estimates, flows and buyer commitments left out)' },
    { p: 2, k: 'Total on the list', v: blgM(tot, 'USD'), s: 'not additive across chains', tip: 'Sum of every backlog on the list — the same capacity can sit in several (a host\'s lease, a GPU cloud\'s contract, a lab\'s deal)' },
    { p: 3, k: 'Top-5 share', v: `${sh5}%`, s: t5.map(lab).join(' · '), tip: `The five largest: ${blgPlain(t5.map(x => `${lab(x)} ${blgM(x.v, 'USD')}`).join(', '))}` },
    list[0] ? { p: 4, k: 'Largest', v: blgM(list[0].v, 'USD'), s: lab(list[0]), tip: blgPlain(`${lab(list[0])}: ${blgM(list[0].v, 'USD')}`) } : null,
    rk ? { p: 5, k: `${sym} rank`, v: `#${rk.rank}`, s: `${blgM(rk.x.v, 'USD')} · top ${Math.max(1, Math.round(rk.rank / list.length * 100))}%`, tip: `${blgPlain(nm)}'s place on the list by backlog size` } : null];
  return blgVLine(rk || !S ? 'info' : 'none', head, '', blgMore('topread', 'Full read', `<p>${lead}</p>`, 'blg-read')) + blgCards(C, 8, 'topk');
}
function blgTopHtml(S) {
  const D = BLG.d;
  if (!D) return '';
  const list = blgTopList();
  const top = list.slice(0, 25), vmax = top.length ? top[0].v : 1;
  const nameOf = x => x.name || (typeof cvIndex === 'function' ? blgTry(() => (cvIndex().get(x.sym) || {}).name, '') : '') || x.sym || x.id;
  const rowHtml = (x, i) => {
    const me = !!(S && x.sym && (x.sym === S.symbol || (D.alias || {})[S.symbol] === x.sym));
    /* a row opens that company's Financials ▸ Backlog view; the open company's own row too (data-cvsec — see blgBrdBind) */
    const nm = x.sym ? `<a ${me ? 'data-cvsec="backlog" data-blg-co="1"' : `data-cvgo="${blgX(x.sym)}"`} data-tip="${blgX(`Open ${blgSym(x.sym)} — Financials ▸ Backlog`)}"><b>${blgX(blgSym(x.sym))}</b></a>` : `<b>${blgX(x.cur && x.cur.listed === false ? 'Private' : x.id)}</b>`;
    const cov = x.k && blgFin(x.k.cov) && x.k.cov <= 60 ? x.k.cov : null;
    return `<tr class="${me ? 'self' : ''}"><td class="rk">${i + 1}</td><td class="nm">${nm} <span class="muted">${blgX(blgShort(nameOf(x)).slice(0, 30))}</span>${x.k ? '' : ` <span class="chip chip-grey" data-tip="${blgX((x.cur.measure || 'company tally') + ' — no SEC RPO')}">co.</span>`}</td>
      <td class="num">${blgM(x.v, 'USD')}</td><td class="bar"><span class="blg-hbar t-acc" style="width:${(x.v / vmax * 100).toFixed(1)}%"></span></td>
      <td class="num ${x.k && blgFin(x.k.yoy) ? (x.k.yoy >= 0 ? 'pos' : 'neg') : ''}">${x.k ? blgPct(x.k.yoy) : '—'}</td><td class="num">${cov !== null ? blgYrs(cov) : '—'}</td>
      <td class="num">${x.k && blgFin(x.k.conv_12) ? (x.k.conv_12 > 1.2 ? blgX2(x.k.conv_12) : blgPctPlain(x.k.conv_12)) : '—'}</td><td class="num ${x.k && blgFin(x.k.b2b_ttm) ? (x.k.b2b_ttm >= 1 ? 'pos' : 'neg') : ''}">${x.k ? blgX2(x.k.b2b_ttm) : '—'}</td>
      <td class="num muted">${blgShortDate(x.k ? x.k.end : x.cur.as_of)}</td></tr>`;
  };
  const rk = blgTopRank(S);
  const rows = top.map(rowHtml).join('') + (rk && rk.rank > 25 ? `<tr class="gap"><td colspan="9"></td></tr>${rowHtml(rk.x, rk.rank - 1)}` : '');
  return `<section class="cv-card blg-top25"><div class="blg-head blg-vhead"><h3>Largest backlogs on the Cockpit <span class="muted">— top 25 in US dollars, SEC filings to ${blgDate(D.latest_end)} plus company tallies; ${D.n} companies carry a backlog figure</span></h3>${blgMore('topnote', 'How to read', '<p>Mixed balance dates (fiscal quarters end May–September) and mixed definitions: GAAP RPO for SEC filers, the company\'s own order backlog or contract value where marked co. Conv. 12m = the last four quarters added up, each quarter\'s revenue ÷ the backlog it started with; B2B 12m = 12-month implied orders ÷ revenue.</p>', 'blg-read')}</div>
    <div class="blg-scroll"><table class="blg-mx blg-mx-c"><thead><tr><th></th><th>Company</th><th class="num">Backlog</th><th></th><th class="num">1-yr</th><th class="num">Coverage</th><th class="num" data-tip="Last four quarters added up: each quarter's revenue ÷ the backlog it started with">Conv. 12m</th><th class="num" data-tip="12-month implied orders ÷ revenue">B2B 12m</th><th class="num">As of</th></tr></thead><tbody>${rows}</tbody></table></div></section>`;
}

/* ---------- history chart ---------- */
function blgSeries(row, cur) {
  const pts = new Map();
  if (row) for (const h of row.h) pts.set(h[0], { d: h[0], rpo: h[1], ttm: h[2], pct: blgFin(h[7]) ? h[7] : null, src: 'sec' });
  if (cur && (!row || row.k.stale || (row.h.length < 3))) {
    const add = (d, bn, src) => {
      if (!d || !blgFin(bn)) return;
      const near = [...pts.keys()].find(x => Math.abs(blgDays(x, d)) < 20);
      if (!near) pts.set(d, { d, rpo: bn * 1000, ttm: null, src });
    };
    for (const p of cur.prior || []) add(p.as_of, p.total_bn, 'co');
    add(cur.as_of, cur.total_bn, 'co');
    // one series only when the two sources measure different things: deals won (a flow), another currency (SEC rows
    // are in the filer's currency, the ledger in USD), or a non-RPO measure whose level jumps >1.5x against the
    // nearest SEC point (Talen's contracted PPA value against its RPO)
    const secP = [...pts.values()].filter(p => p.src === 'sec'), coP = [...pts.values()].filter(p => p.src === 'co');
    if (secP.length && coP.length) {
      const nearSec = p => secP.reduce((b, q) => (Math.abs(blgDays(q.d, p.d)) < Math.abs(blgDays(b.d, p.d)) ? q : b));
      const same = row.ccy === 'USD' && !cur.flow && (/\bRPO\b|remaining performance/i.test(cur.measure || '')
        || coP.every(p => { const q = nearSec(p), r = p.rpo / q.rpo; return Math.abs(blgDays(q.d, p.d)) <= 400 && r >= 0.67 && r <= 1.5; }));
      if (!same) {
        const keepSec = secP.length >= 2 && (cur.flow || coP.length < 2 || secP[secP.length - 1].d > coP[coP.length - 1].d);
        for (const p of keepSec ? coP : secP) pts.delete(p.d);
      }
    }
    if (blgFin(cur.rev_ttm_bn) && cur.rev_ttm_as_of) {
      const n = [...pts.keys()].find(x => Math.abs(blgDays(x, cur.rev_ttm_as_of)) < 20);
      if (n && !blgFin(pts.get(n).ttm)) pts.get(n).ttm = cur.rev_ttm_bn * 1000;
    }
    // trailing revenue at the other company-reported dates: TradingView history from the pipeline (rev_hist)
    for (const p of pts.values()) {
      if (p.src !== 'co' || blgFin(p.ttm) || !cur.rev_hist) continue;
      let best = null;
      for (const [e, bn] of cur.rev_hist) { const gap = Math.abs(blgDays(e, p.d)); if (gap <= 46 && (!best || gap < best[0])) best = [gap, bn]; }
      if (best) p.ttm = best[1] * 1000;
    }
  }
  return [...pts.values()].sort((a, b) => (a.d < b.d ? -1 : 1));
}
/* 2026-11-28: a cell in the Conversion & execution chart grid (was its own full-width card) */
function blgChartCardHtml(row, cur, bare) {
  const ser = blgSeries(row, cur);
  if (ser.length < 2) return '';
  const co = ser.some(p => p.src === 'co'), sec = ser.some(p => p.src === 'sec'), meas = (cur && cur.measure) || 'backlog';
  const flow = co && !sec && cur && cur.flow;
  const desc = `${sec ? `Quarter-end RPO from SEC filings${co ? ' + company-reported points (lighter)' : ''}` : `Company-reported ${meas}`}, against trailing revenue — ${flow ? 'deals won are a flow, not a backlog: against revenue it reads as book-to-bill' : 'the gap between them = years of revenue already signed'}`;
  return `<div class="blg-cbox blg-histcard${bare ? ' bare' : ''}">${bare ? '' : `<div class="blg-head"><h4 data-tip="${blgX(desc)}">Backlog over time <span class="muted">— ${sec ? `SEC${co ? ' + company' : ''}` : blgX(meas)} vs revenue</span></h4></div>`}
    <div class="blg-chart blg-chart-sm" id="blg-chart"></div>
    <div class="blg-legend">${sec ? `<span><i class="sw blg-sw-rpo"></i>Backlog${co ? ' (SEC)' : ''}</span>` : ''}${co ? `<span><i class="sw blg-sw-co"></i>${sec ? 'Company-reported' : blgX(meas.charAt(0).toUpperCase() + meas.slice(1))}</span>` : ''}${ser.some(p => blgFin(p.pct)) ? '<span><i class="sw blg-sw-12"></i>due in 12m</span>' : ''}<span><i class="ln"></i>Revenue TTM</span></div></div>`;
}
function blgDrawChart() {
  const box = document.getElementById('blg-chart');
  if (!box || !BLG.S) return;
  const row = blgSec(BLG.S.symbol), cur = blgCur(BLG.S.symbol), ccy = row ? row.ccy : 'USD';
  const ser = blgSeries(row, cur);
  if (ser.length < 2) { box.innerHTML = ''; return; }
  const W = Math.max(280, box.clientWidth || 760), H = box.classList.contains('blg-chart-sm') ? 190 : 230, ml = 54, mr = 10, mt = 10, mb = 26;
  const iw = W - ml - mr, ih = H - mt - mb;
  const vmax = Math.max(...ser.map(p => Math.max(p.rpo || 0, p.ttm || 0))) * 1.08 || 1;
  const n = ser.length, y = v => mt + ih - (v / vmax) * ih;
  // x by date (company-reported points come at irregular dates), bars capped so a short series is not page-wide boxes
  const tms = ser.map(p => Date.parse(p.d)), span = (tms[n - 1] - tms[0]) || 1, pad = Math.min(iw / (2 * n), 48);
  const cx = tms.map(v => ml + pad + (v - tms[0]) / span * (iw - 2 * pad));
  const slot = Math.min(...cx.slice(1).map((v, i) => v - cx[i]));
  const bwd = Math.max(1.5, Math.min(slot * 0.72, 56));
  const edge = i => (i <= 0 ? ml : i >= n ? W - mr : (cx[i - 1] + cx[i]) / 2);
  const ticks = [];
  const step = (() => { const raw = vmax / 4, p = Math.pow(10, Math.floor(Math.log10(raw))); const m = raw / p; return (m <= 1 ? 1 : m <= 2 ? 2 : m <= 5 ? 5 : 10) * p; })();
  for (let v = 0; v <= vmax; v += step) ticks.push(v);
  const every = Math.max(1, Math.ceil(n / Math.max(4, Math.floor(iw / 62))));
  let g = ticks.map(v => `<line x1="${ml}" x2="${W - mr}" y1="${y(v).toFixed(1)}" y2="${y(v).toFixed(1)}" class="gl"/><text x="${ml - 6}" y="${(y(v) + 3.5).toFixed(1)}" class="ax" text-anchor="end">${blgM(v, ccy)}</text>`).join('');
  g += ser.map((p, i) => {
    const x = cx[i] - bwd / 2, w = bwd, h = blgFin(p.rpo) ? (p.rpo > 0 ? Math.max(2, ih - (y(p.rpo) - mt)) : 0) : 0;
    if (!blgFin(p.rpo)) return '';
    let r = `<rect x="${x.toFixed(1)}" y="${(mt + ih - h).toFixed(1)}" width="${w.toFixed(1)}" height="${h.toFixed(1)}" class="bar${p.src === 'co' ? ' co' : ''}" rx="1.5"/>`;
    if (blgFin(p.pct)) { const v = p.rpo * p.pct, hh = ih - (y(v) - mt); r += `<rect x="${x.toFixed(1)}" y="${y(v).toFixed(1)}" width="${w.toFixed(1)}" height="${Math.max(0, hh).toFixed(1)}" class="bar12" rx="1.5"/>`; }
    return r;
  }).join('');
  const li = ser.length - 1, lastP = ser[li];
  if (blgFin(lastP.rpo)) g += `<text x="${cx[li].toFixed(1)}" y="${(y(lastP.rpo) - 5).toFixed(1)}" class="ax vl" text-anchor="middle">${blgM(lastP.rpo, ccy)}</text>`;
  const lp = ser.map((p, i) => (blgFin(p.ttm) ? [cx[i], y(p.ttm)] : null));
  let path = '', on = false;
  lp.forEach(q => { if (!q) { on = false; return; } path += (on ? 'L' : 'M') + q[0].toFixed(1) + ' ' + q[1].toFixed(1); on = true; });
  if (path) g += `<path d="${path}" class="rev"/>` + lp.map(q => (q ? `<circle cx="${q[0].toFixed(1)}" cy="${q[1].toFixed(1)}" r="2.2" class="revd"/>` : '')).join('');
  const lab = new Set();
  for (let i = n - 1, last = Infinity; i >= 0; i--) if ((i % every === 0 || i === n - 1) && last - cx[i] >= 46) { lab.add(i); last = cx[i]; }
  g += ser.map((p, i) => (lab.has(i) ? `<text x="${cx[i].toFixed(1)}" y="${H - 8}" class="ax" text-anchor="middle">${blgShortDate(p.d)}</text>` : '')).join('');
  g += ser.map((p, i) => `<rect x="${edge(i).toFixed(1)}" y="${mt}" width="${(edge(i + 1) - edge(i)).toFixed(1)}" height="${ih}" class="hit" data-i="${i}"/>`).join('');
  box.innerHTML = `<svg viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" role="img" aria-label="Backlog and trailing revenue by quarter">${g}</svg><div class="blg-tt" hidden></div>`;
  const tt = box.querySelector('.blg-tt');
  box.querySelector('svg').addEventListener('mousemove', e => {
    const r = e.target.closest && e.target.closest('rect.hit');
    if (!r) { tt.hidden = true; return; }
    const i = +r.dataset.i, p = ser[i];
    const prevY = ser.slice(0, i).reverse().find(q => Math.abs(blgDays(q.d, p.d) - 365) <= 45);
    const cov = blgFin(p.rpo) && blgFin(p.ttm) && p.ttm > 0 ? p.rpo / p.ttm : null;
    tt.innerHTML = `<b>${blgDate(p.d)}</b>${p.src === 'co' ? ' <span class="muted">company-reported</span>' : ''}<br>Backlog <b>${blgM(p.rpo, ccy)}</b>`
      + (prevY && prevY.rpo ? ` <span class="${p.rpo >= prevY.rpo ? 'pos' : 'neg'}">${blgPct(p.rpo / prevY.rpo - 1)} y/y</span>` : '')
      + (blgFin(p.pct) ? `<br>Due in 12 months <b>${blgM(p.rpo * p.pct, ccy)}</b> (${Math.round(p.pct * 100)}%)` : '')
      + `<br>Revenue (TTM) ${blgM(p.ttm, ccy)}${cov !== null ? `<br>Coverage <b>${blgYrs(cov)}</b>` : ''}`;
    tt.hidden = false;
    const bx = box.getBoundingClientRect();
    let lx = e.clientX - bx.left + 12;
    if (lx + 190 > bx.width) lx = e.clientX - bx.left - 200;
    tt.style.left = Math.max(0, lx) + 'px';
    tt.style.top = Math.max(0, e.clientY - bx.top - 10) + 'px';
  });
  box.querySelector('svg').addEventListener('mouseleave', () => { tt.hidden = true; });
}

/* ---------- peer matrix (dense, inline bars) ---------- */
function blgPeerRows(S, peers) {
  const rows = [S, ...((peers && peers.rows) || [])];
  const seen = new Set(), have = [], none = [];
  for (const r of rows) {
    if (!r || seen.has(r.symbol)) continue;
    seen.add(r.symbol);
    const sec = blgSec(r.symbol), cur = blgCur(r.symbol);
    if (sec && !sec.k.stale) have.push({ r, sec, cur, v: sec.ccy === 'USD' ? sec.k.rpo : null, self: r === S });
    else if (cur && blgFin(cur.total_bn) && !cur.flow && cur.side !== 'buyer') have.push({ r, sec: null, cur, v: cur.total_bn * 1000, self: r === S });
    else none.push(r);
  }
  return { have, none };
}
function blgMed(arr) { const a = arr.filter(blgFin).sort((x, y) => x - y); if (!a.length) return null; const m = a.length >> 1; return a.length % 2 ? a[m] : (a[m - 1] + a[m]) / 2; }
function blgPeersHtml(S, peers) {
  if (!peers) return `<section class="cv-card"><h3>Backlog across the peer set</h3><div class="cv-skel">Waiting for the peer set…</div></section>`;
  const { have, none } = blgPeerRows(S, peers);
  if (have.length < 2) {
    return `<section class="cv-card blg-peers"><h3>Backlog across the peer set</h3><p class="cv-note">${have.length ? 'None of the' : 'Neither this company nor its'} ${peers.rows.length} peers report a backlog figure${have.length ? '' : ''} — typical of an industry that sells per order rather than under multi-year contracts.</p></section>`;
  }
  have.sort((a, b) => (b.v || 0) - (a.v || 0));
  const vmax = Math.max(...have.map(h => h.v || 0)) || 1;
  const cmax = Math.min(12, Math.max(...have.map(h => (h.sec && blgFin(h.sec.k.cov) && h.sec.k.cov <= 60 ? h.sec.k.cov : 0)))) || 1;
  const tr = have.map((h, i) => {
    const k = h.sec && h.sec.k, ccy = h.sec ? h.sec.ccy : 'USD';
    const v = k ? k.rpo : h.cur.total_bn * 1000;
    const cov = k && blgFin(k.cov) && k.cov <= 60 ? k.cov : null;
    const b2b = k ? (blgFin(k.b2b_ttm) ? k.b2b_ttm : blgFin(k.b2b_y) ? k.b2b_y : null) : null;
    const cv = k && blgFin(k.conv_12) ? k.conv_12 : null;
    const due = k && blgFin(k.crpo_pct) ? k.crpo_pct : null;
    const nm = h.self ? `<b>${blgX(blgSym(h.r.symbol))}</b>` : `<a data-cvgo="${blgX(h.r.symbol)}" data-tip="${blgX('Open ' + (h.r.name || h.r.symbol) + ' — Financials ▸ Backlog')}"><b>${blgX(blgSym(h.r.symbol))}</b></a>`;
    return `<tr class="${h.self ? 'self' : ''}"><td class="rk">${i + 1}</td>
      <td class="nm">${nm} <span class="muted">${blgX(blgShort(h.r.name || '').slice(0, 34))}</span>${!k ? ` <span class="chip chip-grey" data-tip="${blgX((h.cur.measure || 'Company-reported figure') + ' — no SEC RPO')}">co.</span>` : ''}</td>
      <td class="num">${blgM(v, ccy)}</td><td class="bar"><span class="blg-hbar t-acc" style="width:${(h.v ? h.v / vmax * 100 : 0).toFixed(1)}%"></span></td>
      <td class="num ${k && blgFin(k.yoy) ? (k.yoy >= 0 ? 'pos' : 'neg') : ''}">${k ? blgPct(k.yoy) : '—'}</td>
      <td class="num">${cov !== null ? blgYrs(cov) : '—'}</td><td class="bar sm"><span class="blg-hbar t-cov" style="width:${cov !== null ? Math.min(100, cov / cmax * 100).toFixed(1) : 0}%"></span></td>
      <td class="num${cv !== null && cv > 1.2 ? ' muted' : ''}">${cv === null ? '—' : cv > 1.2 ? blgX2(cv) : blgPctPlain(cv)}</td>
      <td class="num ${b2b !== null ? (b2b >= 1 ? 'pos' : 'neg') : ''}">${blgX2(b2b)}</td>
      <td class="num">${due !== null ? Math.round(due * 100) + '%' : (k && blgFin(k.band_m) ? `<span class="muted" data-tip="${blgX('First time band is ' + k.band_m + ' months: ' + Math.round(k.band_p * 100) + '%')}">${Math.round(k.band_p * 100)}%·${k.band_m}m</span>` : '—')}</td>
      <td class="num">${k && blgFin(k.clp) ? Math.round(k.clp * 100) + '%' : '—'}</td>
      <td class="num muted">${blgShortDate(k ? k.end : h.cur.as_of)}</td></tr>`;
  }).join('');
  const ks = have.filter(h => !h.self && h.sec).map(h => h.sec.k);
  const med = `<tr class="med"><td></td><td class="nm">Peer median <span class="muted">· ${ks.length} with SEC figures</span></td>
    <td class="num">${blgM(blgMed(ks.map(k => k.rpo)), 'USD')}</td><td></td><td class="num">${blgPct(blgMed(ks.map(k => k.yoy)))}</td>
    <td class="num">${blgYrs(blgMed(ks.map(k => (k.cov <= 60 ? k.cov : null))))}</td><td></td>
    <td class="num">${(() => { const m = blgMed(ks.map(k => (k.conv_12 <= 1.2 ? k.conv_12 : null))); return m === null ? '—' : blgPctPlain(m); })()}</td>
    <td class="num">${(() => { const m = blgMed(ks.map(k => (blgFin(k.b2b_ttm) ? k.b2b_ttm : k.b2b_y))); return m === null ? '—' : blgX2(m); })()}</td>
    <td class="num">${(() => { const m = blgMed(ks.map(k => k.crpo_pct)); return m === null ? '—' : Math.round(m * 100) + '%'; })()}</td>
    <td class="num">${(() => { const m = blgMed(ks.map(k => k.clp)); return m === null ? '—' : Math.round(m * 100) + '%'; })()}</td><td></td></tr>`;
  return `<section class="cv-card blg-peers"><h3>Backlog across the peer set <span class="muted">— ${have.length} of ${peers.rows.length + 1} report one; click a ticker to open its backlog</span></h3>
    <div class="blg-scroll"><table class="blg-mx"><thead><tr><th></th><th>Company</th><th class="num" data-tip="Remaining performance obligations at the latest quarter-end">Backlog</th><th></th>
      <th class="num" data-tip="Change vs a year earlier">1-yr</th><th class="num" data-tip="Backlog ÷ trailing-12-month revenue">Coverage</th><th></th>
      <th class="num" data-tip="Last four quarters added up: each quarter's revenue ÷ the backlog it started with (above 100% shown as ×: most revenue is not from the backlog)">Conv. 12m</th>
      <th class="num" data-tip="Implied orders ÷ revenue over 12 months (revenue + backlog change)">B2B 12m</th>
      <th class="num" data-tip="Share of the backlog the company expects to recognise within 12 months (its filing's time bands)">Due 12m</th>
      <th class="num" data-tip="Contract liabilities (customer prepayments) as a share of backlog">Prepaid</th><th class="num">As of</th></tr></thead>
      <tbody>${tr}${med}</tbody></table></div>
    ${none.length ? `<p class="cv-note">No backlog reported: ${none.slice(0, 18).map(r => `<a data-cvgo="${blgX(r.symbol)}">${blgX(blgSym(r.symbol))}</a>`).join(', ')}${none.length > 18 ? ` and ${none.length - 18} more` : ''}.</p>` : ''}
  </section>`;
}

/* Peer backlogs: one verdict line (the matrix below is the comparison, so no KPI cards repeat it) */
function blgPeersHeadHtml(S, peers) {
  if (!peers) return '';
  const { have } = blgPeerRows(S, peers);
  if (have.length < 2) return '';
  const sym = blgX(blgSym(S.symbol)), me = have.find(h => h.self), N = peers.rows.length + 1;
  const ks = have.filter(h => !h.self && h.sec).map(h => h.sec.k);
  const byV = have.filter(h => blgFin(h.v)).sort((a, b) => b.v - a.v), rank = me && blgFin(me.v) ? byV.indexOf(me) + 1 : 0;
  const mk = me && me.sec ? me.sec.k : null;
  const bits = [`<b>${have.length} of ${N}</b> in ${sym}'s peer set report a backlog`];
  if (rank) bits.push(`${sym} is <b>#${rank}</b> by size`);
  else if (!me) bits.push(`${sym} has none of its own`);
  const mc = blgMed(ks.map(k => (k.cov <= 60 ? k.cov : null)));
  if (mk && blgFin(mk.cov) && mk.cov <= 60 && mc !== null) bits.push(`coverage <b>${blgYrs(mk.cov)}</b> vs a median ${blgYrs(mc)}`);
  const my = blgMed(ks.map(k => k.yoy));
  if (mk && blgFin(mk.yoy) && my !== null) bits.push(`growth <b>${blgPct(mk.yoy)}</b> vs ${blgPct(my)}`);
  return blgVLine('info', bits.join(' · '));
}
/* ---------- the curated board (the chart the owner shared, as a dense matrix) ---------- */
function blgBoardSet(S, exp) {
  const D = BLG.d, cur = blgCur(S.symbol);
  if (BLG.g) return BLG.g;
  if (cur) { const s = BLG_SETS.find(x => x[2] && x[2].includes(cur.group)); if (s) return s[0]; }
  if (exp) {
    const gs = new Set(exp.asCust.map(x => x.r.group).concat(exp.stakes.map(x => x.r.group), exp.backs.map(x => x.r.group)));
    const s = BLG_SETS.filter(x => x[2] && x[2].some(g => gs.has(g)));
    if (s.length === 1) return s[0][0];
    if (s.length > 1) return 'all';
  }
  return D && D.groups && D.groups.gpu_cloud ? 'ai' : 'all';
}
function blgSetIds(S, exp) {
  const D = BLG.d;
  const set = blgBoardSet(S, exp);
  const def = BLG_SETS.find(x => x[0] === set) || BLG_SETS[BLG_SETS.length - 1];
  const groups = Object.keys(D.groups).filter(g => !def[2] || def[2].includes(g));
  return { set, def, groups, ids: groups.flatMap(g => D.groups[g].ids) };
}
function blgBoardHtml(S, exp) {
  const D = BLG.d;
  if (!D || !D.groups || !Object.keys(D.groups).length) return '';
  const { set, groups, ids } = blgSetIds(S, exp);
  if (!ids.length) return '';
  const scale = Math.max(...ids.map(i => D.cur[i].total_bn || 0)) || 1;
  const self = blgCur(S.symbol);
  /* counterparty mode (Microsoft's slice of every bar) only where the company has no row of its own in view */
  const focus = exp && !(self && ids.includes(self.id)) ? exp.name : null;
  const types = new Set();
  const body = groups.map(g => {
    const rows = D.groups[g].ids.map(id => {
      const r = D.cur[id];
      for (const c of r.customers || []) types.add(c.type);
      const brk = (r.customers || []).filter(c => c.bn > 0).sort((a, b) => (a.type === 'other') - (b.type === 'other') || b.bn - a.bn)
        .map(c => `<span class="${focus && c.name === focus ? 'hl' : ''}">${blgX(c.name.replace('Other / undisclosed', 'other'))} ${c.bn >= 100 ? Math.round(c.bn) : c.bn.toFixed(1)}${c.up_to ? '*' : ''}</span>`).join(' · ');
      const eq = (r.equity || []).map(e => `<span class="${focus && e.holder === focus ? 'hl' : ''}" data-tip="${blgX(e.holder + ': ' + (e.what || ''))}"><b class="tc t-${e.type}">${blgX(e.holder)}</b> ${blgX(blgEqLabel(e))}</span>`).join('<br>') || '<span class="muted">—</span>';
      const sp = (r.support || []).map(s => {
        const tip = blgX(s.party + ' — ' + (s.kind || '') + ': ' + (s.what || ''));
        if (BLG_OUT.test(s.what || '')) { const a = blgEqLabel({ what: s.what }); return `<span class="${focus && s.party === focus ? 'hl' : ''}" data-tip="${tip}">stake in <b class="tc t-${s.type}">${blgX(s.party)}</b>${a && a !== 'stake' ? ' ' + blgX(a) : ''}</span>`; }
        return `<span class="${focus && s.party === focus ? 'hl' : ''}" data-tip="${tip}"><b class="tc t-${s.type}">${blgX(s.party)}</b> ${blgX(blgSpLabel(s))}</span>`;
      }).join('<br>') || '<span class="muted">—</span>';
      const me = self && self === r;
      return `<tr class="${me ? 'self' : ''}${r.side === 'buyer' ? ' buyer' : ''}"><td class="nm">${blgLink(id, r, r.name)}<div class="sub">${r.listed === false ? 'Private' : blgX(r.sym ? blgSym(r.sym) : id)} · ${blgX(r.measure || 'backlog')}, ${blgShortDate(r.as_of)}${r.side === 'buyer' ? ' · <span class="chip chip-blue" data-tip="This row is what the company has committed to BUY — its suppliers, not its customers">buyer side</span>' : ''}${r.flow ? ' · <span class="chip chip-grey" data-tip="New contracts signed over the period — a flow, not the stock of work still to deliver">flow</span>' : ''}${r.conf === 'l' ? ' · <span class="chip chip-red">estimate</span>' : r.conf === 'm' ? ' · <span class="chip chip-amber" data-tip="Some figures from press reports">press</span>' : ''}</div></td>
        <td class="stk"><div class="blg-brow">${blgStackHtml(r, scale, focus, true)}<b class="tot">${blgBn(r.total_bn)}</b></div><div class="brk">${brk}</div></td>
        <td class="eq">${eq}</td><td class="sp">${sp}</td></tr>`;
    }).join('');
    return `<tr class="grp"><td colspan="4">${blgX(D.groups[g].label)}</td></tr>${rows}`;
  }).join('');
  const chains = ids.map(i => D.cur[i].chain).filter(Boolean);
  const chips = BLG_SETS.filter(x => !x[2] || x[2].some(g => D.groups[g])).map(x => `<button type="button" data-blg-g="${x[0]}" class="${x[0] === set ? 'on' : ''}">${x[1]}</button>`).join('');
  return `<section class="cv-card blg-board">
    <div class="blg-head"><h3>Contracted backlog by counterparty <span class="muted">— who owes whom, and who also owns or guarantees whom${focus ? ` · <b>${blgX(focus)}</b> highlighted` : ''}</span></h3>
      <div class="cmp-seg" role="group" aria-label="Board groups">${chips}</div></div>
    ${blgLegendHtml(types)}
    <div class="blg-scroll"><table class="blg-bd"><thead><tr><th>Company</th><th>Contracted backlog, $B</th><th>Equity stake held by a partner</th><th>Backstops, guarantees, prepays</th></tr></thead><tbody>${body}</tbody></table></div>
    ${chains.length ? `<p class="cv-note blg-golink">Several of these backlogs count the same data-centre megawatts — a host's lease, the GPU cloud's contract, the lab's compute deal: <button type="button" class="blg-link" data-cvboard="megawatts" data-tip="The Same megawatts board on the All companies tab">see Same megawatts →</button></p>` : ''}
    <p class="cv-note">Rows are not additive — the same capacity can sit in a host's lease, a neocloud's contract and a lab's compute deal. Base-term contract values; * marks “up to” deals (firm part shown). Hover a bar segment or a stake for the full wording and source.</p>
  </section>`;
}

/* ---------- who funds whom: partner × company matrix (equity, warrants, backstops, prepays) ---------- */
function blgFundsHtml(S, exp, sc, why) {
  const D = BLG.d;
  if (!D || !D.cur || !D.groups) return '';
  const scope = sc || blgSetIds(S, exp);   // sc: the counterparty panel's set (company_cmp_backlog.js bcScope)
  const cells = new Map(), partners = new Map(), cos = [];
  for (const id of scope.ids) {
    const r = D.cur[id];
    if (!r || r.side === 'buyer') continue;
    const links = [];
    const real = n => n && !/^other\b|undisclosed/i.test(n);
    for (const e of r.equity || []) if (real(e.holder)) links.push([e.holder, e.type, 'eq', e.what || (blgFin(e.pct) ? blgPct(e.pct, false) : 'stake'), null]);
    for (const s of r.support || []) if (real(s.party) && !BLG_OUT.test(s.what || '')) links.push([s.party, s.type, 'sp', `${s.kind || 'support'}: ${s.what || ''}`, s.bn]);
    if (!links.length) continue;
    cos.push([id, r]);
    for (const [who, type, kind, what, bn] of links) {
      const p = partners.get(who) || { type, n: 0, bn: 0 };
      p.n += 1; p.bn += blgFin(bn) ? bn : 0; partners.set(who, p);
      const key = who + '|' + id, c = cells.get(key) || { eq: [], sp: [], bn: 0 };
      c[kind].push(what); c.bn += blgFin(bn) ? bn : 0; cells.set(key, c);
    }
  }
  if (cos.length < 2 || partners.size < 1) return '';
  const order = { gpu_cloud: 0, campus_host: 1, hyperscaler: 2, chip_supplier: 3, power_infra: 4 };
  cos.sort((a, b) => (order[a[1].group] ?? 9) - (order[b[1].group] ?? 9) || (b[1].total_bn || 0) - (a[1].total_bn || 0));
  const ps = [...partners.entries()].sort((a, b) => b[1].n - a[1].n || b[1].bn - a[1].bn);
  const me = blgCpName(S.symbol), selfCur = blgCur(S.symbol);
  const head = cos.map(([id, r]) => `<th class="co${selfCur === r ? ' self' : ''}"><span>${blgLink(id, r, r.listed === false ? r.name : (r.sym ? blgSym(r.sym) : r.name))}</span></th>`).join('');
  const body = ps.map(([who, p]) => {
    const tds = cos.map(([id, r]) => {
      const c = cells.get(who + '|' + id);
      if (!c) return '<td class="x"></td>';
      const k = c.eq.length && c.sp.length ? 'both' : c.eq.length ? 'eq' : 'sp';
      const lab = c.sp.length && c.bn ? blgBn(c.bn).replace('.0B', 'B') : c.eq.length ? (c.eq.join(' ').match(/~?\d+(\.\d+)?%/) || ['●'])[0] : '●';
      const tip = `${who} → ${r.name}: ${[...c.eq.map(x => 'owns ' + x), ...c.sp].join(' · ')}`;
      return `<td class="x ${k}" data-tip="${blgX(tip)}">${blgX(lab)}</td>`;
    }).join('');
    return `<tr class="${me === who ? 'self' : ''}"><th class="pt"><i class="sw t-${p.type}"></i>${blgX(who)}</th>${tds}</tr>`;
  }).join('');
  return `<section class="cv-card blg-funds"><h3>Who funds whom <span class="muted">— ${blgX(scope.def[1])}: partners that own, backstop or prepay these companies${why ? ` · ${blgX(why)}` : ''}</span></h3>
    <div class="blg-scroll"><table class="blg-fx"><thead><tr><th></th>${head}</tr></thead><tbody>${body}</tbody></table></div>
    <div class="blg-legend"><span><i class="sw blg-sw-eq"></i>owns shares / warrants</span><span><i class="sw blg-sw-sp"></i>backstop, guarantee, prepay, leaseback</span><span><i class="sw blg-sw-both"></i>both</span><span class="muted">a partner that is also a customer is on both sides of the backlog</span></div></section>`;
}

/* "Who funds whom" follows the counterparty panel's set (2026-10-23: the panel replaced the board and its group chips).
   Peer set with under two funded companies → the company's own curated group (only if it has a ledger row or is a
   counterparty), said so in the heading. No panel
   loaded → the board's group (BLG.g), as before. */
function blgFundsFor(S, exp) {
  const sc = typeof bcScope === 'function' ? blgTry(() => bcScope(S), null) : null;
  if (!sc) return blgFundsHtml(S, exp);
  if (!sc.set) return '';
  const h = blgFundsHtml(S, exp, sc);
  if (h || sc.set !== 'peers' || !(blgCur(S.symbol) || exp)) return h;   // no ledger tie: no unrelated group
  const alt = blgSetIds(S, exp);
  return blgFundsHtml(S, exp, null, `under two companies in the peer set have a partner stake or backstop on the ledger, so this is the ${alt.def[1]} group`);
}
function blgFundsSync() {
  const wrap = document.getElementById('cv-blg-more'), S = BLG.S;
  if (!wrap || !S || BLG.pg !== 'peers') return;
  const t = document.createElement('div');
  t.innerHTML = blgTry(() => blgFundsFor(S, blgExposure(blgCpName(S.symbol))), '');
  const old = wrap.querySelector('.blg-funds'), nu = t.firstElementChild;
  if (old && nu) old.replaceWith(nu);
  else if (old) old.remove();
  else if (nu) { const a = wrap.querySelector('.bc-panel') || wrap.querySelector('.blg-peers'); if (a) a.after(nu); else wrap.append(nu); }
}

/* compact cell labels for the board (full wording in the hover tip) */
function blgMoney(t) { const m = /(?:US)?\$\s?\d[\d.,]*\s?(?:B|bn|billion|M|mn|million)\b/i.exec(t || ''); return m ? m[0].replace(/\s?(billion|bn)/i, 'B').replace(/\s?(million|mn)/i, 'M').replace('US$', '$').replace(/\s+/g, '') : ''; }
function blgEqLabel(e) {
  const t = e.what || '';
  const pct = blgFin(e.pct) ? `${(e.pct * 100).toFixed(e.pct < 0.1 ? 1 : 0)}%` : ((/~?\d+(\.\d+)?\s?%/.exec(t) || [''])[0].replace(/\s/g, ''));
  const kw = /warrant/i.test(t) ? 'warrants' : /convertible/i.test(t) ? 'convertible' : /right to buy|purchase right|option to buy/i.test(t) ? 'purchase right' : /talks|unconfirmed|reported/i.test(t) ? '(reported)' : '';
  const amt = pct || blgMoney(t);
  return [amt || (kw ? '' : 'stake'), kw].filter(Boolean).join(' ');
}
function blgSpLabel(s) {
  const k = BLG_KIND[s.kind] || (s.kind && s.kind !== 'other' ? s.kind : '');
  const amt = blgFin(s.bn) && s.bn > 0 ? blgBn(s.bn) : blgMoney(s.what);
  const own = BLG_OUT.test(s.what || '') ? 'owns part of its customer' : '';
  return [own || k || 'support', amt].filter(Boolean).join(' ');
}

/* ---------- who's on the hook (counterparty totals across the ledger) ---------- */
function blgHookHtml(S) {
  const D = BLG.d;
  if (!D || !D.cp) return '';
  const all = Object.entries(D.cp).map(([name, e]) => ({ name, ...e })).filter(e => e.total_bn > 0).sort((a, b) => b.total_bn - a.total_bn);
  if (all.length < 3) return '';
  const tot = all.reduce((t, e) => t + e.total_bn, 0), max = all[0].total_bn, me = S ? blgCpName(S.symbol) : null, sym = S ? S.symbol : null;
  const hk = (s, label) => `<a ${s === sym ? 'data-cvsec="backlog" data-blg-co="1"' : `data-cvgo="${blgX(s)}"`} data-tip="${blgX('Open ' + label + ' — Financials ▸ Backlog')}">${blgX(label)}</a>`;
  const sups = e => (e.in || []).filter(x => x[1] > 0).sort((a, b) => b[1] - a[1]);
  const unr = all.filter(e => !e.rating && (e.type === 'ailab' || e.type === 'neocloud')), unrBn = unr.reduce((t, e) => t + e.total_bn, 0);
  const t0 = all[0];
  const lead = `<b>${blgX(t0.name)}</b> owes the most: <b>${blgBn(t0.total_bn)}</b> to ${sups(t0).length} supplier${sups(t0).length === 1 ? '' : 's'}${t0.rating ? ` (rated ${blgX(t0.rating)})` : ', with no credit rating'}.`
    + (unr.length ? ` Buyers without a rating — ${unr.slice(0, 4).map(e => blgX(e.name)).join(', ')}${unr.length > 4 ? ' and others' : ''} — account for <b>${Math.round(unrBn / tot * 100)}%</b> of the ${blgBn(tot)} named on the ledger.` : '');
  const supName = id => blgShort(blgRowName(id, D.cur[id])).replace(/\s*\([^)]*\)/g, '');
  const rows = all.slice(0, 14).map(e => {
    const sp = sups(e), nm = e.sym ? hk(e.sym, e.name) : blgX(e.name);
    const chips = sp.slice(0, 5).map(([id, bn]) => {
      const r = D.cur[id], s = supName(id);
      return `<span class="blg-sc">${r && r.sym ? hk(r.sym, s) : blgX(s)} <b>${blgBn(bn)}</b></span>`;
    }).join('') + (sp.length > 5 ? `<span class="muted">+${sp.length - 5} more</span>` : '');
    return `<tr class="${me === e.name ? 'self' : ''}"><td class="nm"><i class="sw t-${e.type}"></i>${nm} ${blgRatingPill(e.name)}</td>
      <td class="num">${blgBn(e.total_bn)}</td><td class="bar"><span class="blg-hbar t-${e.type}" style="width:${(e.total_bn / max * 100).toFixed(1)}%"></span></td>
      <td class="num muted">${Math.round(e.total_bn / tot * 100)}%</td><td class="sup">${chips}</td></tr>`;
  }).join('');
  const brief = `<b>${blgX(t0.name)}</b> owes the most, <b>${blgBn(t0.total_bn)}</b>${unr.length ? `; unrated buyers hold <b>${Math.round(unrBn / tot * 100)}%</b> of the ${blgBn(tot)} named` : ''}`;
  return `<section class="cv-card blg-hook"><div class="blg-head blg-vhead"><h3 data-tip="${blgX(blgPlain(lead))}">Who is on the hook <span class="muted">— ${brief}</span></h3>${blgMore('hookread', 'Full read', `<p>${lead}</p><p>Each buyer's commitments summed across every backlog on the ledger. An exposure tally, not a sum of unique commitments: a campus lease and the compute contract running on the same megawatts both count. Unrated buyers carry the most risk per dollar.</p>`, 'blg-read')}</div>
    <div class="blg-scroll"><table class="blg-ct blg-ct-c"><thead><tr><th>Buyer</th><th class="num">Committed</th><th></th><th class="num" data-tip="Share of everything named on the ledger">Share</th><th>Owed to <span class="muted">— supplier and amount</span></th></tr></thead><tbody>${rows}</tbody></table></div></section>`;
}

/* ---------- same megawatts: one campus, counted in several backlogs (own page since 2026-10-19) ----------
   One row per named AI-campus lease in the ledger (host → tenant). A GPU-cloud tenant is followed to the buyers that pay
   it; AI labs and hyperscalers end the line (they pay from their own balance sheet). The free-text `chain` on ledger rows
   fills what the customer lists cannot show (Nvidia subleasing Beacon Point to Lambda, Fluidstack's anchor buyer, Crusoe's
   Abilene campus for Oracle). */
const BLG_LOOK = new Set(['gpu_cloud']);
const BLG_RESELL = new Set(['gpu_cloud', 'hyperscaler']);
const blgLo = s => String(s || '').toLowerCase().replace(/\s+/g, ' ').trim();
function blgRowOf(name) {
  const D = BLG.d;
  if (!D || !D.cur) return null;
  if (!D._rowOf) {
    const m = new Map(), add = (k, id) => { k = blgLo(k); if (k && !m.has(k)) m.set(k, id); };
    const sell = Object.entries(D.cur).filter(([, r]) => r.side !== 'buyer');
    for (const [id, r] of sell) { add(r.name, id); add(String(r.name || '').replace(/\s*\([^)]*\)/g, ''), id); }
    for (const [k, s] of Object.entries(BLG_CP_SYMS)) { const hit = sell.find(([, r]) => r.sym === s); if (hit) add(k, hit[0]); }
    for (const [id, r] of sell) { const w = String(r.name || '').split(/\s+/)[0]; if (w.length >= 4) add(w, id); }
    D._rowOf = m;
  }
  return D._rowOf.get(blgLo(name)) || null;
}
function blgCpSym(name) {
  const D = BLG.d, id = blgRowOf(name);
  return ((D.cp || {})[name] || {}).sym || BLG_CP_SYMS[name] || (id && D.cur[id].sym) || null;
}
function blgChainNode(s) {
  const D = BLG.d;
  if (!D._names) { blgRowOf(''); D._names = [...new Set([...D._rowOf.keys(), ...Object.keys(D.cp || {}).map(blgLo)])].sort((a, b) => b.length - a.length); }
  const q = ((/\(([^)]*)\)/.exec(s) || [])[1] || '').trim();
  const head = s.replace(/\s*\([^)]*\)/g, '').trim(), lo = head.toLowerCase();
  const hit = D._names.find(n => lo.startsWith(n) && (lo.length === n.length || /[\s'’,]/.test(lo[n.length]))) || '';
  const rest = head.slice(hit.length).trim();
  return { head, ent: hit ? head.slice(0, hit.length) : '', poss: /^['’]s\b/.test(rest), rest: rest.replace(/^['’]s\s*/, ''), q,
    press: /\bper\b|\bpress\b|reported|\bWSJ\b|\bFT\b|Reuters|\bDCD\b|Bloomberg/i.test(s), amt: blgMoney(q) };
}
function blgChainParse(t) {
  if (!t || !/-+>|→/.test(t)) return null;
  const segs = [];
  let dep = 0, buf = '';
  for (const ch of t) {
    if (ch === '(') dep++; else if (ch === ')') dep = Math.max(0, dep - 1);
    if (ch === ';' && !dep) { segs.push(buf); buf = ''; } else buf += ch;
  }
  segs.push(buf);
  let main = segs.shift().trim(), site = '';
  const ci = main.indexOf(':'), ai = main.search(/-+>|→/);
  if (ci > 0 && ci < ai && ci <= 40) { site = main.slice(0, ci).trim(); main = main.slice(ci + 1).trim(); }
  const nodes = main.split(/\s*(?:-+>|→)\s*/).map(x => x.trim()).filter(Boolean).map(blgChainNode);
  return nodes.length >= 2 ? { site, nodes, note: segs.map(x => x.trim()).filter(Boolean).join('; ') } : null;
}
/* campus name and size from a lease line: "Polaris Forge 1 ND: 400 MW in 3 ~15-yr leases …" */
function blgSite(what) {
  const t = String(what || '');
  let site = '';
  const m = /^([^:;(]{3,60}):/.exec(t);
  if (m) site = m[1].replace(/^~?[\d.,]+\+?\s?(MW|GW)(\s(IT|gross))?\s+at\s+/i, '').trim();
  else {
    const m2 = /^([A-Z][\w.'-]*(?:\s[A-Z0-9][\w.'-]*)*\s[A-Z]{2})\b/.exec(t), m3 = /\bat (\d+ sites)\b/.exec(t);
    if (m2) { site = m2[1]; const m4 = /\+\s*([A-Z][\w'-]*(?:\s[A-Z][\w'-]*)*\s[A-Z]{2})\b/.exec(t); if (m4) site += ' + ' + m4[1]; }
    else if (m3) site = m3[1];
  }
  const w = /(~?\d[\d,.]*\+?)\s?(MW|GW)\b(\s(?:IT|gross))?/.exec(t);
  return { site, mw: w ? `${w[1]} ${w[2]}${w[3] || ''}` : '' };
}
function blgMwRows() {
  const D = BLG.d;
  if (!D || !D.cur || !D.groups) return [];
  if (D._mw) return D._mw;
  const chains = [];
  for (const [id, r] of Object.entries(D.cur)) { const c = blgTry(() => blgChainParse(r.chain), null); if (c) chains.push(Object.assign(c, { id })); }
  /* the nodes that follow `name` in a ledger chain — the host's own chain first */
  const after = (name, hid) => {
    const k = blgLo(name);
    for (const c of chains.slice().sort((a, b) => (b.id === hid) - (a.id === hid))) {
      const i = c.nodes.findIndex(n => blgLo(n.ent) === k);
      if (i >= 0 && i < c.nodes.length - 1) return { c, nodes: c.nodes.slice(i + 1) };
    }
    return null;
  };
  const cpOf = name => (D.cp || {})[name] || {};
  const typeOf = (name, dflt) => cpOf(name).type || dflt || 'other';
  const named = r => (r.customers || []).filter(c => c.bn > 0 && !BLG_GENERIC.test(c.name)).sort((a, b) => b.bn - a.bn);
  const restBn = r => (r.customers || []).filter(c => c.bn > 0 && BLG_GENERIC.test(c.name)).reduce((t, c) => t + c.bn, 0);
  const lookAt = (row, name, rid) => {
    const xr = D.cur[rid];
    row.mode = 'look'; row.label = `${name}'s customers`; row.rest = restBn(xr);
    row.buyers = named(xr).map(c => ({ name: c.name, bn: c.bn, type: c.type, up_to: c.up_to, what: c.what, press: xr.conf === 'l' }));
  };
  const build = (hid, h, tenant, lease, site, mw, seed) => {
    const row = { hid, h, site, mw, lease, tenant, ops: [], buyers: [], mode: 'undisclosed', label: '', rest: 0, counted: [hid], press: h.conf === 'l', syms: new Set() };
    const tid = blgRowOf(tenant.name), tr = tid ? D.cur[tid] : null;
    if (tr && BLG_RESELL.has(tr.group)) row.counted.push(tid);
    const down = tenant.type === 'ailab' ? null : (seed || after(tenant.name, hid));
    if (tenant.type === 'ailab') row.mode = 'direct';
    else if (down) {
      const ns = down.nodes, last = ns[ns.length - 1];
      for (const n of ns.slice(0, -1)) {
        const oid = n.ent ? blgRowOf(n.ent) : null;
        row.ops.push({ name: n.ent || n.head, id: oid });
        if (oid && BLG_RESELL.has(D.cur[oid].group) && !row.counted.includes(oid)) row.counted.push(oid);
      }
      const pid = row.ops.length ? row.ops[row.ops.length - 1].id : tid, pr = pid ? D.cur[pid] : null;
      if (last.poss) {
        const xid = last.ent ? blgRowOf(last.ent) : null;
        if (xid && named(D.cur[xid]).length) lookAt(row, last.ent, xid);
        else row.label = `${last.ent || last.head}'s ${last.rest}`.replace(/\s+/g, ' ').trim();
      } else if (last.ent) {
        const c = pr ? (pr.customers || []).find(x => blgLo(x.name) === blgLo(last.ent)) : null;
        row.mode = 'named';
        row.buyers = [{ name: last.ent, bn: c && c.bn > 0 ? c.bn : null, type: typeOf(last.ent, c && c.type), up_to: c && c.up_to,
          what: c ? c.what : [last.rest, last.q].filter(Boolean).join(' — '), press: last.press || !!(pr && pr.conf === 'l'),
          note: c && c.bn > 0 ? '' : last.amt ? `${last.amt} reported` : 'value not public' }];
      }
      row.press = row.press || ns.some(n => n.press);
    } else if (tr && BLG_LOOK.has(tr.group) && named(tr).length) lookAt(row, tenant.name, tid);
    else if (tenant.type === 'bigtech' || tenant.type === 'nvidia') row.mode = 'own';
    [h.sym, blgCpSym(tenant.name), ...row.ops.map(o => o.id && D.cur[o.id].sym)].forEach(s => { if (s) row.syms.add(s); });
    return row;
  };
  const rows = [], hosts = (D.groups.campus_host || { ids: [] }).ids;
  for (const hid of hosts) {
    const h = D.cur[hid];
    for (const c of (h && h.customers) || []) {
      if (!(c.bn > 0) || BLG_GENERIC.test(c.name)) continue;
      const s = blgSite(c.what);
      rows.push(build(hid, h, { name: c.name, type: c.type, src: c.src, up_to: c.up_to, what: c.what }, c.bn, s.site, s.mw, null));
    }
  }
  /* campuses known only from a ledger chain whose developer is not an AI-campus host (Crusoe's Abilene campus for Oracle) */
  for (const c of chains) {
    const n0 = c.nodes[0], hid = n0.ent ? blgRowOf(n0.ent) : null, t = c.nodes[1];
    if (!hid || hosts.includes(hid) || c.nodes.length < 3 || !t.ent) continue;
    if (rows.some(r => r.hid === hid && blgLo(r.tenant.name) === blgLo(t.ent))) continue;
    const h = D.cur[hid], lc = (h.customers || []).find(x => blgLo(x.name) === blgLo(t.ent) && x.bn > 0);
    const w = /(~?\d[\d,.]*\+?)\s?(MW|GW)\b/.exec(`${t.q} ${c.site}`);
    rows.push(build(hid, h, { name: t.ent, type: typeOf(t.ent, 'bigtech'), src: lc ? lc.src : null, up_to: lc && lc.up_to,
      what: `${c.site ? c.site + ': ' : ''}${[n0.head, t.head, ...c.nodes.slice(2).map(n => n.head)].join(' → ')}${c.note ? '; ' + c.note : ''}` },
      lc ? lc.bn : null, c.site, w ? `${w[1]} ${w[2]}` : '', { c, nodes: c.nodes.slice(2) }));
  }
  return (D._mw = rows);
}
function blgMwMine(rows, S) {
  if (!S) return [];
  const al = BLG.d.alias || {}, me = new Set([S.symbol, al[S.symbol]].filter(Boolean));
  for (const k in al) if (al[k] === S.symbol) me.add(k);
  return rows.filter(r => [...r.syms].some(s => me.has(s)));
}
function blgMwStats(rows) {
  const D = BLG.d, n = rows.length, two = rows.filter(r => r.counted.length >= 2).length;
  const cnt = new Map();
  for (const r of rows) for (const nm of new Set(r.mode === 'direct' || r.mode === 'own' ? [r.tenant.name] : r.buyers.map(b => b.name))) cnt.set(nm, (cnt.get(nm) || 0) + 1);
  const top = [...cnt.entries()].sort((a, b) => b[1] - a[1]);
  const weak = rows.filter(r => { const cp = (D.cp || {})[r.tenant.name] || {}; return !cp.ig && ['neocloud', 'ailab'].includes(cp.type || r.tenant.type); }).length;
  const lease = rows.reduce((t, r) => t + (blgFin(r.lease) ? r.lease : 0), 0);
  return { n, two, top, weak, lease };
}
function blgMwLead(rows) {
  const { n, two, top, weak } = blgMwStats(rows);
  let t = `<b>${two} of ${n}</b> AI-campus leases on the ledger sit in two backlogs at once — the host's lease and the GPU cloud's or hyperscaler's own backlog — so adding those companies' backlogs counts the same megawatts twice.`;
  if (top.length && top[0][1] > 1) t += ` <b>${blgX(top[0][0])}</b> is at the far end of ${top[0][1]} of them${top[1] && top[1][1] > 1 ? `, ${blgX(top[1][0])} of ${top[1][1]}` : ''} (renting directly or buying from the GPU cloud that rents the site).`;
  if (weak) t += ` <b>${weak} of ${n}</b> are rented by GPU clouds or AI labs without an investment-grade rating.`;
  return t;
}
/* the board's verdict line + KPI cards (2026-11-28; the lead paragraph it replaces is in "Full read").
   All companies board 'megawatts' since 2026-11-28 PM: S is the open company, or null */
function blgMwHeadHtml(S) {
  const rows = blgMwRows();
  if (!rows.length) return '';
  const st = blgMwStats(rows), mine = blgMwMine(rows, S).length, sym = S ? blgX(blgSym(S.symbol)) : '';
  const head = `<b>${st.two} of ${st.n}</b> AI-campus leases sit in two backlogs at once — adding those backlogs counts the same megawatts twice${st.top.length && st.top[0][1] > 1 ? `; <b>${blgX(st.top[0][0])}</b> is at the far end of ${st.top[0][1]}` : ''}`;
  const C = [{ p: 1, k: 'Campus leases', v: String(st.n), s: `${blgBn(st.lease)} of leases`, tip: 'Named AI-campus leases on the ledger (host → tenant), base-term values' },
    { p: 2, k: 'In two backlogs', v: `${st.two} of ${st.n}`, s: `${st.n ? Math.round(st.two / st.n * 100) : 0}% counted twice`, tip: 'The host\'s lease and the GPU cloud\'s or hyperscaler\'s own backlog both carry the same capacity', cls: st.two ? 'blg-warn' : '' },
    st.top.length ? { p: 3, k: 'Top end user', v: blgX(st.top[0][0]), s: `at the far end of ${st.top[0][1]}`, tip: 'Renting directly or buying from the GPU cloud that rents the site' } : null,
    { p: 4, k: 'Unrated tenants', v: `${st.weak} of ${st.n}`, s: 'GPU clouds or AI labs', tip: 'Leases rented by GPU clouds or AI labs without an investment-grade rating', cls: st.weak ? 'blg-warn' : '' },
    S ? { p: 5, k: `${sym} is in`, v: String(mine), s: mine ? `campus lease${mine === 1 ? '' : 's'} (highlighted)` : 'none of them', tip: `Leases where ${blgPlain(sym)} is the host, the tenant or the GPU operator in between` } : null];
  return blgVLine('info', head, '', blgMore('mwread', 'Full read', `<p>${blgMwLead(rows)}</p>`, 'blg-read')) + blgCards(C, 8, 'mwk');
}
function blgMwTable(rows, S, mini, brd) {
  const D = BLG.d, mine = new Set(blgMwMine(rows, S));
  const al = D.alias || {}, me = new Set(S ? [S.symbol, al[S.symbol]].filter(Boolean) : []);
  /* another company's name opens its Financials ▸ Backlog view; on the All companies board (brd) the open company's own does too */
  const lk = (sym, label) => sym && !me.has(sym) ? `<a data-cvgo="${blgX(sym)}" data-tip="${blgX('Open ' + label + ' — Financials ▸ Backlog')}">${blgX(label)}</a>`
    : sym && brd ? `<a data-cvsec="backlog" data-blg-co="1" data-tip="${blgX('Open ' + label + ' — Financials ▸ Backlog')}">${blgX(label)}</a>` : blgX(label);
  const nShow = mini ? 3 : 4;
  const chip = b => {
    const amt = blgFin(b.bn) ? `<b>${blgBn(b.bn)}${b.up_to ? '*' : ''}</b>` : `<span class="muted">${blgX(b.note || 'value not public')}</span>`;
    const tip = `${b.name}${blgFin(b.bn) ? ': ' + blgBn(b.bn) + (b.up_to ? ' (an “up to” amount; firm part shown)' : '') : ''}${b.what ? ' — ' + b.what : ''}${b.press ? ' · from press reports or estimates' : ''}`;
    return `<span class="blg-pc t-${b.type || 'other'}" data-tip="${blgX(tip)}"><i class="sw"></i>${lk(blgCpSym(b.name), b.name)} ${amt}</span>`;
  };
  const groups = new Map();
  for (const r of rows) { const k = r.tenant.name; if (!groups.has(k)) groups.set(k, []); groups.get(k).push(r); }
  const sum = rs => rs.reduce((t, r) => t + (blgFin(r.lease) ? r.lease : 0), 0);
  const body = [...groups.entries()].sort((a, b) => sum(b[1]) - sum(a[1])).map(([tn, rs]) => {
    const t0 = rs[0].tenant, direct = rs.every(r => r.mode === 'direct');
    const head = `<tr class="grp"><td colspan="5"><i class="sw t-${blgX(t0.type || 'other')}"></i><b>${lk(blgCpSym(tn), tn)}</b> ${blgRatingPill(tn)} <span class="muted">rents ${rs.length === 1 ? 'one campus' : rs.length + ' campuses'}${direct ? ' directly' : ''}${sum(rs) > 0 ? ` · <b>${blgBn(sum(rs))}</b> of leases` : ''}</span></td></tr>`;
    return head + rs.slice().sort((a, b) => (b.lease || 0) - (a.lease || 0)).map(r => {
      const via = r.ops.length ? `<span class="blg-via">via ${r.ops.map(o => `<b>${lk(o.id && D.cur[o.id].sym, o.name)}</b>`).join(' → ')} →</span> ` : '';
      let use;
      if (r.mode === 'direct') use = `<span class="muted">${blgX(tn)} uses it directly</span>`;
      else if (r.mode === 'own') use = `<span class="muted">${blgX(tn)}'s own ${t0.type === 'nvidia' ? 'use' : 'cloud'}</span>`;
      else if (r.mode === 'look') use = `${via}<span class="blg-via">${blgX(r.label)}:</span> ${r.buyers.slice(0, nShow).map(chip).join('')}${r.buyers.length > nShow ? `<span class="muted">+${r.buyers.length - nShow}</span> ` : ''}${r.rest > 0 ? `<span class="muted" data-tip="Not itemised in the cloud's disclosures">+ ${blgBn(r.rest)} unnamed</span>` : ''}`;
      else if (r.mode === 'named') use = via + r.buyers.map(chip).join('');
      else use = `${via}<span class="muted">${blgX(r.label || 'not disclosed')}</span>`;
      const bl = r.counted.map(id => D.cur[id]).filter(Boolean);
      const cTip = bl.length > 1 ? `The same capacity sits in ${bl.length} backlogs on the ledger: ${bl.map(x => `${x.name} (${x.measure || 'backlog'} ${blgBn(x.total_bn)})`).join('; ')} — adding them counts it ${bl.length} times` : `Only ${bl[0] ? bl[0].name : 'the host'}'s backlog carries this lease on the ledger`;
      const hn = blgShort(r.h.name).replace(/\s*\([^)]*\)/g, '');
      return `<tr class="${mine.has(r) ? 'self' : ''}">
        <td class="site"><span class="sn" data-tip="${blgX(r.tenant.what || r.site)}">${blgX(r.site || '—')}</span>${r.press ? ' <span class="chip chip-amber" data-tip="Part of this line comes from press reports or estimates, not a filing">press</span>' : ''}${r.mw ? `<div class="sub">${blgX(r.mw)}</div>` : ''}</td>
        <td class="host">${lk(r.h.sym, hn)}<div class="sub">${blgX(r.h.measure || 'backlog')} ${blgBn(r.h.total_bn)}</div></td>
        <td class="num lease" data-tip="${blgX(r.tenant.what || '')}">${blgFin(r.lease) ? `${blgBn(r.lease)}${r.tenant.up_to ? '*' : ''}` : '<span class="muted">not split out</span>'}${blgSrcLinks(r.h, r.tenant.src)}</td>
        <td class="use">${use}</td>
        <td class="num cnt${bl.length > 1 ? ' x2' : ''}" data-tip="${blgX(cTip)}"><b>${bl.length}×</b><div class="sub">${bl.map(x => blgX(x.sym ? blgSym(x.sym) : x.name)).join(' · ')}</div></td></tr>`;
    }).join('');
  }).join('');
  return `<div class="blg-scroll"><table class="blg-ct blg-mw"><thead><tr><th>Campus</th><th>Host <span class="muted">— owns the site</span></th><th class="num" data-tip="Lease value in the host's backlog, base term (* = an “up to” deal, firm part shown)">Lease</th><th>Who ends up using the compute</th><th class="num" data-tip="How many backlogs on the ledger carry this same capacity">In backlogs</th></tr></thead><tbody>${body}</tbody></table></div>`;
}
function blgMwHtml(S) {
  const rows = blgMwRows();
  if (!rows.length) return `<section class="cv-card"><h3>Same megawatts</h3><p class="cv-note">No AI-campus leases on the ledger yet.</p></section>`;
  return `<section class="cv-card blg-mwcard"><div class="blg-head blg-vhead"><h3>Same megawatts, stacked <span class="muted">— every AI-campus lease on the ledger: who rents it, and who ends up using the compute</span></h3>${blgMore('mwhow', 'How to read', '<p>Grouped by the tenant that signed the lease. A GPU-cloud tenant is followed to the buyers that pay it — each buyer\'s whole contract with that cloud, across all its sites, not this campus alone; AI labs and hyperscalers end the line because they pay from their own balance sheet. * marks an “up to” amount (firm part shown). Hover a campus, an amount or a count for the contract wording.</p>', 'blg-read')}</div>
    ${blgMwTable(rows, S, false, true)}
  </section>`;
}
/* the company page shows only its own campus rows (as host, tenant or GPU operator) */
function blgMwMiniHtml(S, cur) {
  const all = blgMwRows(), rows = blgMwMine(all, S);
  if (!rows.length) {
    const t = cur && cur.chain;
    return t && !/-+>|→/.test(t) ? `<p class="cv-note blg-overlap"><b>Overlap:</b> ${blgX(t)}</p>` : '';
  }
  const nm = blgShort(S.name) || blgSym(S.symbol);
  return `<div class="blg-mwmini"><div class="blg-head"><h4>Same megawatts, stacked <span class="muted">— the campuses ${blgX(nm)} is part of, and who else counts them</span></h4><button type="button" class="blg-link" data-cvboard="megawatts" data-tip="The Same megawatts board on the All companies tab: every campus lease on the ledger">All ${all.length} campus leases →</button></div>${blgMwTable(rows, S, true)}</div>`;
}

/* ---------- notes and sources, folded ---------- */
function blgSrcDetails(cur) {
  const src = (cur && cur.sources) || [];
  if (!src.length && !(cur && cur.notes)) return '';
  const li = src.map(s => `<li><span class="sid">[${blgX(s.id)}]</span> ${s.u ? `<a href="${blgX(s.u)}" target="_blank" rel="noopener">${blgX(s.t || 'source')}</a>` : blgX(s.t || '')}${s.d ? ` <span class="muted">· ${blgX(s.d)}</span>` : ''}</li>`).join('');
  return `<details class="blg-srcd"><summary>${cur.notes ? 'Notes &amp; sources' : 'Sources'}${src.length ? `<span class="n">${src.length}</span>` : ''}</summary>${cur.notes ? `<p class="cv-note">${blgX(cur.notes)}</p>` : ''}${li ? `<ol>${li}</ol>` : ''}</details>`;
}

/* ---------- Backlog inside Financials (2026-11-28 PM, owner: "possible to merge Backlog in Financials too?") ----------
   Backlog is a view of the Financials tab, like the quarter read: company.js puts #cv-blg in that pane after the earnings
   box, and company_fin.js owns the chip line — it shows the Backlog chip (with the amount the old tab button carried,
   blgAmtText) only when blgHasData says the company has backlog data, puts blgKpi's card on its verdict row in place of
   Next report, and shows #cv-blg / #cv-blg-more on that view only (this file's chip line becomes the view's sub-row, no
   second card frame). A board row or an old #…&sec=backlog link lands there: CV.sec = 'financials', CV.fsub = 'backlog'.
   Until company.js has moved #cv-blg (blgInFin false) everything here behaves as the old Backlog tab. */
function blgInFin() {
  const b = typeof document === 'object' && document ? document.getElementById('cv-blg') : null;
  return !!(b && b.closest && b.closest('[data-cvpane="financials"]'));
}
/* a board row / link: open that company on Financials ▸ Backlog (on the Backlog tab before the move) */
function blgOpenSec() {
  if (typeof CV !== 'object' || !CV) return;
  if (blgInFin()) { CV.sec = 'financials'; CV.fsub = 'backlog'; } else CV.sec = 'backlog';
}
/* the amount the old Backlog tab button carried: the SEC figure, else the curated tally ('' when neither) */
function blgAmtText(sym) {
  if (!BLG.d || !sym) return '';
  const row = blgSec(sym), cur = blgCur(sym);
  let t = '';
  if (row && row.k && !row.k.stale) t = blgM(row.k.rpo, row.ccy);
  else if (cur && blgFin(cur.total_bn)) t = blgLoc(cur, cur.total_bn);
  return !t || t === '—' ? '' : t.replace(/(\d+(?:\.\d+)?)([BTM])$/, (m0, n, u) => (+n >= 10 ? Math.round(+n) : n) + u);
}
/* has the company backlog data? true · false · undefined while backlog.json loads (asking starts the load; when it lands
   blgFinSync redraws Financials' chips). Data = an SEC backlog line, a curated tally, or a place in other companies'
   backlogs (as a customer, owner or backer) — what the old tab showed beyond its "No reported backlog" line. */
function blgHasData(sym) {
  if (BLG.d === undefined) { blgLoad(); return undefined; }
  if (!BLG.d || !sym) return false;                        // the pack failed to load: blgRender retries on the next open
  const row = blgSec(sym), cur = blgCur(sym);
  if ((row && row.k) || (cur && blgFin(cur.total_bn))) return true;
  return !!blgExposure(blgCpName(sym));
}
/* the Backlog card for Financials' verdict row (in place of Next report): the amount plus one or two numbers this file
   already computes — coverage and book-to-bill for an SEC backlog (growth when no book-to-bill), the measure / date / top
   customer for a curated tally. Plain text: company_fin.js escapes every field. null = no card (no current backlog, or
   the pack is still loading) — that company keeps Next report. */
function blgKpi(sym) {
  if (!blgHasData(sym)) return null;
  const row = blgSec(sym), k = row && row.k, cur = blgCur(sym), ccy = row ? row.ccy : 'USD', amt = blgAmtText(sym);
  const when = s => blgPlain(blgDate(s)), pc = x => `${Math.round(x * 100)}%`;
  if (k && !k.stale && blgFin(k.rpo)) {
    const short = blgFin(k.cov) && k.cov < 0.15, wk = short ? Math.max(1, Math.round(k.cov * 52)) : 0;
    /* the sub fits a 1440-px card (~140 px of text): "covers 9.3 yrs · B2B 2.3×"; the tip has the full figures */
    const cov = short ? `covers ≈${wk} wk` : blgFin(k.cov) && k.cov <= 60 ? `covers ${blgYrs(k.cov)}` : '', x1 = v => `${v.toFixed(1)}×`;
    const b2b = blgFin(k.b2b) ? `B2B ${x1(k.b2b)}` : blgFin(k.b2b_y) ? `B2B ${x1(k.b2b_y)} yr` : '';
    const also = cur && cur.side === 'buyer' && blgFin(cur.total_bn) ? ` It has also committed ${blgBn(cur.total_bn)} to suppliers (${cur.measure || 'purchase commitments'}, ${when(cur.as_of)}).` : '';
    return { k: 'Backlog', v: amt || blgM(k.rpo, ccy),
      cls: short || !blgFin(k.yoy) ? '' : k.yoy >= 0.05 ? 'good' : k.yoy < -0.05 ? 'bad' : '',
      s: [cov, b2b || (blgFin(k.yoy) ? `${blgPct(k.yoy)} y/y` : '')].filter(Boolean).join(' · '),
      tip: `${row.ifrs ? 'Backlog under IFRS 15' : 'Backlog (remaining performance obligations)'}: ${blgM(k.rpo, ccy)} at ${when(k.end)} — revenue signed, not yet delivered`
        + (short ? `; about ${wk} week${wk === 1 ? '' : 's'} of revenue: most sales are short-cycle orders, so backlog is not the lens here`
          : blgFin(k.cov) && k.cov <= 60 ? `; ${blgYrs(k.cov)} of trailing revenue already signed (coverage)` : '')
        + (blgFin(k.yoy) ? `; ${k.yoy >= 0 ? 'up' : 'down'} ${blgPct(Math.abs(k.yoy), false)} in a year` : '')
        + (blgFin(k.b2b) ? `; book-to-bill ${blgX2(k.b2b)} last quarter (implied orders ÷ revenue: above 1× the backlog grows)`
          : blgFin(k.b2b_y) ? `; book-to-bill ${blgX2(k.b2b_y)} over the year` : '')
        + `.${also} Click for the Backlog view.` };
  }
  if (cur && blgFin(cur.total_bn)) {
    const ms = String(cur.measure || ''), loc = blgLoc(cur, cur.total_bn), usd = cur.ccy_local ? ` (≈ ${blgBn(cur.total_bn)})` : '';
    const nm = cur.name ? blgShort(cur.name) : blgSym(sym), mo = blgMY(cur.as_of);
    if (cur.side === 'buyer') {
      return { k: 'Supplier commitments', v: loc, cls: '', s: ['buyer side', mo].filter(Boolean).join(' · '),
        tip: `${nm} has committed ${loc}${usd} to suppliers (${ms || 'purchase commitments'}, ${when(cur.as_of)}) — what it has signed to buy, not a backlog of its own sales. Click for the Backlog view.` };
    }
    const top = blgFin(cur.top_share) ? `top customer ${pc(cur.top_share)}` : '';
    return { k: cur.flow ? 'New business' : 'Backlog', v: amt || loc, cls: '',
      s: ms && !/^backlog$/i.test(ms) ? [ms, mo].filter(Boolean).join(' · ') : (mo ? `as of ${mo}` : ''),
      tip: `${nm} ${cur.flow ? 'signed' : 'reports'} ${loc}${usd} of ${ms || 'backlog'} (${when(cur.as_of)})${cur.flow ? ' — a flow of new contracts, not the stock still to deliver' : ''}${cur.conf === 'l' ? ', an estimate' : ''}`
        + `${top ? `; the largest named customer holds ${pc(cur.top_share)}` : ''}${k && k.stale ? `; its last SEC figure, ${blgM(k.rpo, ccy)} at ${when(k.end)}, is old` : ''}. Click for the Backlog view.` };
  }
  const exp = blgExposure(blgCpName(sym)), n = exp ? exp.asCust.length : 0;
  if (n) {
    return { k: 'In others’ backlogs', v: blgBn(exp.total), cls: '', s: `owed to ${n} supplier${n === 1 ? '' : 's'}`,
      tip: `${exp.name} shows up as a customer in ${n} other backlog${n === 1 ? '' : 's'} on the ledger — ${blgBn(exp.total)} it has signed to pay those suppliers. Click for the Backlog view.` };
  }
  return null;
}
/* the pack landed (or failed): Financials' chip line and cards follow (company_fin.js finHeadRefresh) */
function blgFinSync() { if (typeof finHeadRefresh === 'function') finHeadRefresh(); }

/* ---------- pages: this company first, then its peer set ----------
   2026-11-28 PM (owner: cross-company boards on ONE tab): Largest backlogs and Same megawatts rank every company, so they
   left this chip line for Competitor Analysis ▸ All companies — boards 'backlogs' and 'megawatts' at the end of this file.
   A remembered page that is gone falls back to the company page (blgPaint). */
const BLG_PAGES = [['co', ''], ['peers', 'Peer backlogs']];
const BLG_BOARD_OF = { top: 'backlogs', mw: 'megawatts' };   // the old sub-page ids → their All companies board
function blgPagesNav(S, pg) {
  const ph = BLG.peers ? blgTry(() => blgPeerRows(S, BLG.peers).have.length, 0) : 0;
  const sym = blgSym(S.symbol);
  const n = { co: '', peers: ph >= 2 ? String(ph) : '' };
  const tip = {
    co: `${sym}: its backlog, who it is with, how fast it turns into revenue`,
    peers: `${ph >= 2 ? ph + ' companies in the peer set report a backlog. ' : ''}The peer set side by side, their contracted backlog by counterparty compared (or a curated group's), and who funds whom`,
  };
  return `<div class="cmp-seg blg-pages" role="tablist" aria-label="Backlog pages">${BLG_PAGES.map(([id, lab]) => `<button type="button" role="tab" data-blg-pg="${id}" class="${id === pg ? 'on' : ''}" aria-selected="${id === pg}" data-tip="${blgX(tip[id])}">${id === 'co' ? `${blgX(sym)} backlog` : lab}${n[id] ? `<span class="n">${n[id]}</span>` : ''}</button>`).join('')}</div>`;
}
function blgGoPage(pg) {
  /* a link that still names an old sub-page (a copy of a panel cached from before the move) opens its board */
  if (BLG_BOARD_OF[pg]) { if (typeof cvOpenBoard === 'function') blgTry(() => cvOpenBoard(BLG_BOARD_OF[pg])); return; }
  if (!BLG.S || !BLG_PAGES.some(p => p[0] === pg)) return;
  BLG.pg = pg;
  blgTry(blgPaint);
  /* keep the page tabs in view — the same rule company.js applies to its own tab bar */
  const el = typeof CV === 'object' && CV ? CV.el : null, box = document.getElementById('cv-blg');
  if (el && box) {
    const bar = el.querySelector('.cv-top'), y = box.getBoundingClientRect().top - el.getBoundingClientRect().top + el.scrollTop - (bar ? bar.offsetHeight : 0) - 6;
    if (el.scrollTop > y) el.scrollTop = Math.max(0, y);
  }
}
function blgBindNav(box) {
  if (!box || box.dataset.blgNav) return;
  box.dataset.blgNav = '1';
  box.addEventListener('click', e => {
    const sx = e.target.closest && e.target.closest('[data-blg-sells]');
    if (sx) {
      e.preventDefault();
      const s = sx.closest('.blg-sells');
      if (s) { const on = s.classList.toggle('all'); sx.textContent = on ? '− fewer' : `+${s.querySelectorAll('.blg-cchip.x').length} more`; }
      return;
    }
    const b = e.target.closest && e.target.closest('[data-blg-pg]');
    if (!b || !box.contains(b)) return;
    e.preventDefault();
    blgGoPage(b.dataset.blgPg);
  });
}

/* ---------- how to read ---------- */
function blgHowHtml() {
  const D = BLG.d;
  return `<details class="cv-card blg-how"><summary><h3>How to read the backlog</h3></summary>
    <dl>
      <dt>Backlog (RPO)</dt><dd>Remaining performance obligations: revenue a company has signed under contract and not yet delivered. US companies must disclose it under ASC 606; the figure here is the total from each 10-Q / 10-K via SEC XBRL. It leaves out work that can be cancelled without penalty and most short orders.</dd>
      <dt>Company tally (TCV, lease value)</dt><dd>Many AI-infrastructure firms announce “total contract value” of signed deals, which can include contracts that have not started, options and leases (leases are not RPO). Shown beside the SEC figure, never mixed into it.</dd>
      <dt>Coverage</dt><dd>Backlog ÷ revenue of the last 12 months = years of today's sales already signed. Boeing ≈ 7.6 years; a software company ≈ 1–2 years; a chip seller ≈ weeks.</dd>
      <dt>Book-to-bill</dt><dd>Implied orders ÷ revenue for the quarter, where implied orders = backlog change + the quarter's revenue. Above 1× the backlog grows. Only meaningful where most revenue runs through contracts.</dd>
      <dt>Conversion</dt><dd>Quarter revenue ÷ the backlog at the start of the quarter (the burn rate), and last-12-month revenue ÷ the backlog a year earlier. 15% a year means the backlog lasts about 6–7 years at that pace; a falling rate means signed work is piling up faster than it can be delivered. Above 100% most revenue never sat in the reported backlog (short orders, usage fees), so book-to-bill is the better read.</dd>
      <dt>Due in 12 months / delivered vs scheduled</dt><dd>The slice of the backlog the company expects to recognise within a year. US filers state it as time bands in their 10-Q/10-K XBRL (a start date, a length such as 12 months, a share or an amount); the page reads those bands from each filing and adds up consecutive bands until they cover a year (6 + 6 months, four quarters). Where a company's first band is longer (24 months), that band is shown instead. A year later, revenue actually booked ÷ that slice: below 1× = slippage.</dd>
      <dt>Backlog bridge</dt><dd>Opening backlog + new orders − revenue delivered = closing backlog, for the last quarter or 12 months. Orders are implied from the two backlog figures and revenue, so FX, acquisitions and cancellations land in them too.</dd>
      <dt>Backlog vs revenue growth</dt><dd>Backlog growth minus revenue growth over a year, in percentage points. Positive = demand outrunning delivery (capacity-bound); negative = the backlog is being drawn down.</dd>
      <dt>Billings</dt><dd>Revenue + the change in contract liabilities (prepayments): what customers were invoiced. Billings growing faster than revenue = prepayments building, a subscription health signal.</dd>
      <dt>Cash quality</dt><dd>Prepaid months = contract liabilities ÷ monthly revenue. Unbilled days = contract assets (revenue booked, not yet invoiced) ÷ quarter revenue × 91 — rising is a warning for milestone contracts. Days to collect = receivables ÷ revenue × 365. Cash from operations and capex are shares of revenue for the latest fiscal year; capex vs backlog shows the build-out it takes to deliver.</dd>
      <dt>Update schedule</dt><dd>SEC figures (backlog, revenue, prepayments, cash flow) and the 12-month share: every night — filings land in waves after each quarter, about 430 of these companies within one four-week window, so a weekly or monthly run would leave the tab weeks behind in exactly the weeks that matter. Counterparty ledger: research runs only when a company reports a new quarter, files a material-agreement 8-K (AI infrastructure), or — private companies — every 30 days; checked twice a week in reporting months and weekly in March, June, September and December. Foreign order books are converted at the TradingView rate on their balance date. Market value and funding ratios move with the daily Cockpit data.</dd>
      <dt>Prepaid</dt><dd>Contract liabilities — cash customers handed over before delivery. A large prepayment means buyers are committing real money, not just signatures.</dd>
      <dt>Circularity</dt><dd>When a customer or supplier also owns shares, holds warrants, backstops capacity or prepays the company, the backlog is partly financed by the counterparty itself — strong support, but one balance sheet on both sides.</dd>
      <dt>Credit quality</dt><dd>Share of the curated backlog owed by investment-grade buyers (official ratings from the Bonds pack). AI labs are unrated.</dd>
    </dl>
    <p class="cv-note"><b>Read conversion with care:</b> revenue that never sat in the backlog (short orders, usage fees) inflates it; companies may leave contracts under a year out of RPO (practical expedient); company "backlog" can include estimated master-service-agreement work (one engineering contractor counts about a third of its backlog that way); a single large award can lift a backlog for a year; implied orders absorb FX, acquisitions and cancellations. The 12-month share is shown where the company tags it or the ledger states it.</p>
    <p class="cv-note">Coverage: ${D ? `${D.n} companies carry an SEC backlog figure (${D.n_live} current US filers, foreign 20-F filers under IFRS 15, and their home listings), latest quarter-end ${blgDate(D.latest_end)}; ${Object.keys(D.cur || {}).length} order books and contract tallies are hand-curated` : ''}. Every company page shows its named customers from the Business profile; frames carry the total only, so the “next 12 months” split appears where the company or the ledger discloses it. The counterparty ledger is hand-built from filings and company releases (press only where no filing exists, marked); figures are base-term contract values. Not investment advice.</p>
  </details>`;
}

/* ---------- paint ---------- */
function blgPaint() {
  const box = document.getElementById('cv-blg'), S = BLG.S;
  if (!box || !S) return;
  const D = BLG.d;
  if (!D) { box.innerHTML = `${blgInFin() ? '' : '<h3>Backlog</h3>'}<p class="cv-note">The backlog pack (backlog.json) could not be loaded — open the company again to retry.</p>`; return; }
  const row = blgSec(S.symbol), cur = blgCur(S.symbol), exp = blgExposure(blgCpName(S.symbol));
  /* the old Backlog tab button's badge is gone (Backlog is a Financials view: company_fin.js puts the same amount, blgAmtText,
     on its Backlog chip) — written only where a page still has it */
  const nchip = document.getElementById('cv-n-backlog');
  if (nchip) nchip.textContent = blgAmtText(S.symbol);
  const pg = BLG_PAGES.some(p => p[0] === BLG.pg) ? BLG.pg : 'co';
  BLG.pg = pg;
  /* one line of chrome: the page chips and the as-of stamp (2026-11-28; the old title line sits in the stamp's tip) */
  const parts = [
    `<div class="blg-bar">${blgTry(() => blgPagesNav(S, pg), '')}<span class="muted blg-asof" data-tip="Backlog — signed work not yet delivered, who it is with, and how solid it is. SEC figures and the 12-month share are re-read every night (new 10-Q/10-K filings land within a day). The counterparty ledger is re-researched only when a company reports a new quarter, files a material-agreement 8-K, or — private companies — every 30 days; checked twice a week in reporting months, weekly otherwise.">SEC filings to ${blgDate(D.latest_end)} · checked nightly${D.cur && Object.keys(D.cur).length ? ' · ledger refreshed after each report' : ''}</span></div>`,
  ];
  /* every page opens with its verdict line (+ KPI cards where they add to the table below) */
  if (pg === 'co') parts.push(blgTry(() => blgVerdictHtml(S, row, cur, exp), ''), blgTry(() => blgTilesHtml(S, row, cur, exp), ''), blgTry(() => blgSellsHtml(S, cur), ''));
  else if (pg === 'peers') parts.push(blgTry(() => blgPeersHeadHtml(S, BLG.peers), ''));
  box.innerHTML = parts.join('');
  let after;
  /* Peer backlogs: peer matrix → counterparty panel (company_cmp_backlog.js, moved from Charts 2026-10-23; it replaced
     the older board, which stays as the fallback if that file did not load) → who funds whom, following the panel's set */
  const bc = pg === 'peers' && typeof bcShellHtml === 'function' && typeof bcMountIn === 'function';
  if (pg === 'peers') after = [blgTry(() => blgPeersHtml(S, BLG.peers), ''), bc ? blgTry(() => bcShellHtml(), '') : blgTry(() => blgBoardHtml(S, exp), ''), blgTry(() => (bc ? blgFundsFor(S, exp) : blgFundsHtml(S, exp)), '')];
  else {
    const cust = blgTry(() => blgCustomersHtml(S, cur), '');
    const alone = cust ? '' : blgTry(() => blgMwMiniHtml(S, null), '');
    after = [
      cust || (alone ? `<section class="cv-card blg-cust">${alone}</section>` : ''),
      blgTry(() => blgConvHtml(S, row, cur), ''),      // cards + the chart grid (backlog over time, bridge, orders, conversion)
      blgTry(() => blgExposureHtml(S, exp), ''),
      blgHowHtml(),
    ];
  }
  let wrap = document.getElementById('cv-blg-more');
  if (!wrap) { wrap = document.createElement('div'); wrap.id = 'cv-blg-more'; wrap.hidden = box.hidden; box.after(wrap); }   // in Financials: shown with its Backlog view
  wrap.innerHTML = after.join('');
  blgBind(wrap);
  blgBindNav(box);
  if (bc) blgTry(() => bcMountIn(document.getElementById('blg-bc')));
  if (pg === 'co') {
    blgTry(() => blgSellsFill(S));
    requestAnimationFrame(() => { blgTry(blgDrawChart); blgTry(blgDrawBridge); blgTry(blgDrawOrders); blgTry(blgDrawConv); });
  }
  blgWatch();
}
function blgBind(wrap) {
  if (wrap.dataset.blgBound) return;
  wrap.dataset.blgBound = '1';
  wrap.addEventListener('keydown', e => {
    if (e.key !== 'Enter' && e.key !== ' ') return;
    const tm = e.target.closest && e.target.closest('.blg-trm');
    if (tm) { e.preventDefault(); blgToggleTrm(tm); }
  });
  wrap.addEventListener('click', e => {
    const pgb = e.target.closest && e.target.closest('[data-blg-pg]');
    if (pgb) { e.preventDefault(); blgGoPage(pgb.dataset.blgPg); return; }
    const al = e.target.closest && e.target.closest('[data-blg-all]');
    if (al) { e.preventDefault(); blgToggleAll(al); return; }
    const tm = e.target.closest && e.target.closest('.blg-trm');
    if (tm && !e.target.closest('a')) { blgToggleTrm(tm); return; }
    const br = e.target.closest && e.target.closest('[data-blg-br]');
    if (br) {
      e.preventDefault();
      BLG.br = br.dataset.blgBr;
      wrap.querySelectorAll('[data-blg-br]').forEach(x => x.classList.toggle('on', x === br));
      blgTry(blgDrawBridge);
      return;
    }
    const b = e.target.closest && e.target.closest('[data-blg-g]');
    if (!b) return;
    e.preventDefault();
    BLG.g = b.dataset.blgG;
    if (!BLG.S) return;
    const ex = blgExposure(blgCpName(BLG.S.symbol));
    const swap = (sel, html) => {
      const old = wrap.querySelector(sel), t = document.createElement('div');
      t.innerHTML = html;
      if (old && t.firstElementChild) old.replaceWith(t.firstElementChild);
      else if (old && !t.firstElementChild) old.remove();
      else if (!old && t.firstElementChild) { const b = wrap.querySelector('.blg-board'); if (b) b.after(t.firstElementChild); }
    };
    swap('.blg-board', blgTry(() => blgBoardHtml(BLG.S, ex), ''));
    swap('.blg-funds', blgTry(() => blgFundsHtml(BLG.S, ex), ''));
  });
}
function blgWatch() {
  if (BLG.ro || typeof ResizeObserver !== 'function') return;
  let w = 0, raf = 0;
  BLG.ro = new ResizeObserver(ents => {
    const nw = Math.round(ents[0].contentRect.width);
    if (nw && Math.abs(nw - w) > 8) { w = nw; cancelAnimationFrame(raf); raf = requestAnimationFrame(() => { blgTry(blgDrawChart); blgTry(blgDrawBridge); blgTry(blgDrawOrders); blgTry(blgDrawConv); blgTry(blgDrawBc); }); }
  });
  const box = document.getElementById('cv-blg');
  if (box) BLG.ro.observe(box);
}

/* ---------- entry points (company.js) ---------- */
function blgRender(S, peers) {
  const box = document.getElementById('cv-blg');
  if (!box || !S) return;
  if (!BLG.S || BLG.S.symbol !== S.symbol) { BLG.peers = null; BLG.g = null; BLG.pg = 'co'; BLG.all = new Set(); }
  BLG.S = S;
  if (peers) BLG.peers = peers;
  if (BLG.ro) { BLG.ro.disconnect(); BLG.ro = null; }
  const tok = ++BLG.tok;
  if (!BLG.d) {
    if (BLG.d === null) BLG.p = null;     // a failed load (a local-server hiccup) is retried on the next open
    box.innerHTML = `${blgInFin() ? '' : '<h3>Backlog</h3>'}<div class="cv-skel">Loading the backlog pack…</div>`;   // in Financials: no second heading
    blgLoad().then(() => { if (tok === BLG.tok) blgTry(blgPaint); });
    return;
  }
  blgTry(blgPaint);
}
function blgRedraw() { if (BLG.S && document.getElementById('cv-blg-more')) { blgTry(blgDrawChart); blgTry(blgDrawBridge); blgTry(blgDrawOrders); blgTry(blgDrawConv); blgTry(blgDrawBc); } }
/* the counterparty panel on Peer backlogs (company_cmp_backlog.js): its scatter is drawn to the plot's width */
function blgDrawBc() { if (BLG.pg === 'peers' && typeof bcRedraw === 'function') bcRedraw(); }

/* ---------- All companies boards (2026-11-28 PM) ----------
   Owner: "instead of having thesis of all companies in all tabs, can it be shown on one separate tab only?" — every
   cross-company board lives on Competitor Analysis ▸ All companies (&sec=market), painted by company.js from
   window.CV_BOARDS (contract: state/briefs/cv-revamp.md). This module registers two: Largest backlogs and Same megawatts
   (with Who is on the hook). Each loads backlog.json itself, highlights the open company (S may be null) and sends a
   row to that company's Financials ▸ Backlog view, on its company page. No charts to re-measure (inline bars), so no redraw(). */
const BLG_BRD = {
  backlogs: S => blgTry(() => blgTopHeadHtml(S), '') + blgTry(() => blgTopHtml(S), ''),
  megawatts: S => blgTry(() => blgMwHeadHtml(S), '') + blgTry(() => blgMwHtml(S), '') + blgTry(() => blgHookHtml(S), ''),
};
function blgBrdPaint(id, el, S) {
  if (!BLG.d) { el.innerHTML = '<div class="cv-empty">The backlog pack (backlog.json) could not be loaded — open the board again to retry.</div>'; return; }
  el.innerHTML = `<div class="blg-brd blg-brd-${id}">${BLG_BRD[id](S)}</div>`;
}
function blgBrdRender(id, el, S) {
  if (!el || !BLG_BRD[id]) return;
  S = S || null;
  const key = id + '|' + (S ? S.symbol : '');
  el.dataset.blgBrd = key;                       // a late load paints only the board still asked for
  blgBrdBind(el);
  if (BLG.d) { blgBrdPaint(id, el, S); return; }
  if (BLG.d === null) BLG.p = null;              // a failed load (a local-server hiccup) is retried on the next open
  el.innerHTML = '<div class="cv-skel">Loading the backlog pack…</div>';
  blgLoad().then(() => { if (el.dataset.blgBrd === key) blgTry(() => blgBrdPaint(id, el, S)); });
}
function blgBrdBind(el) {
  if (el.dataset.blgBrdOn) return;
  el.dataset.blgBrdOn = '1';
  el.addEventListener('click', e => {
    const t = e.target;
    if (!t || !t.closest) return;
    /* another company's row: open it on Financials ▸ Backlog (blgOpenSec: CV.sec = 'financials', CV.fsub = 'backlog').
       This listener runs before company.js's own on the layer, which then calls cvGo — it pushes #company=SYM&sec=financials,
       so Back returns to this board */
    const go = t.closest('[data-cvgo]');
    if (go && el.contains(go)) { blgOpenSec(); BLG.pg = 'co'; return; }
    /* the open company's own row (data-cvsec="backlog": company.js's alias lands it on Financials ▸ Backlog): its company
       page, not the last page that view showed */
    if (t.closest('[data-blg-co]') && BLG.pg !== 'co') { BLG.pg = 'co'; if (BLG.S && document.getElementById('cv-blg')) blgTry(blgPaint); }
  });
}
/* chip counts: the open company's rank on Largest backlogs, the number of campus leases on Same megawatts. Read from the
   pack only once a board or the Backlog view has loaded it — a chip never fetches 400 KB */
function blgBrdCount(id) {
  if (!BLG.d) return '';
  if (id === 'megawatts') { const n = blgMwRows().length; return n ? String(n) : ''; }
  const rk = blgTopRank(typeof CV === 'object' && CV ? CV.S : null);
  return rk ? '#' + rk.rank : '';
}
function blgBrdCounts() {
  const host = typeof CV === 'object' && CV ? CV.el : null;
  if (!host || !BLG.d) return;
  for (const id of Object.keys(BLG_BRD)) {
    const chip = host.querySelector(`.cv-mkt-chips [data-cvboard="${id}"]`), n = blgTry(() => blgBrdCount(id), '');
    if (!chip || !n) continue;
    const sp = chip.querySelector('.n');
    if (sp) sp.textContent = n; else chip.insertAdjacentHTML('beforeend', `<span class="n">${blgX(n)}</span>`);
  }
}
if (typeof window !== 'undefined') {
  window.CV_BOARDS = window.CV_BOARDS || [];
  window.CV_BOARDS.push(
    { id: 'backlogs', label: 'Largest backlogs', order: 40, count: () => blgBrdCount('backlogs'), render: (el, S) => blgBrdRender('backlogs', el, S) },
    { id: 'megawatts', label: 'Same megawatts', order: 50, count: () => blgBrdCount('megawatts'), render: (el, S) => blgBrdRender('megawatts', el, S) });
}
