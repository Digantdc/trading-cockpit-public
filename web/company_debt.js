/* company_debt.js — Company view ▸ BONDS ▸ "Debt & loans" card (2026-11-12).
   What the company owes beyond its traded bonds: delayed-draw term loans (DDTLs), term loans, revolvers, vendor and
   project financing, securitisations, off-balance-sheet JV debt — with size, drawn amount, rate, maturity, who
   borrows it (the parent or a special-purpose subsidiary), whether the parent is on the hook (recourse), what
   secures it and which customer contract repays it. The owner's CoreWeave DDTL question turned into a card that
   works for every SEC filer.
   Data: web/data/debt/index.json + debt/b<k>.json (pipeline/build_debt.py) = SEC XBRL facts from the latest
   10-Q/10-K (one row per instrument, recourse status, rates, capacity), XBRL frames (maturity ladder, leases,
   revolver, interest), 8-K Item 1.01/2.03 financing filings, and a hand-curated ledger (data/debt_ledger/,
   filings + company releases, every row sourced, confidence chip per row).
   Hooks in company.js: section #cv-debt inside #cv-bnd on the Financials pane (Financials ▸ Bonds & debt ▸ Debt & loans
   since 2026-11-28 night; company_fin.js shows it) · dbtRender(S) after the peers land and in cvSecEarly.
   Layout (owner rules): verdict first, numbers on bars, dense table, sources and "How to read" folded. */
'use strict';

const DBT = { idxP: null, idx: undefined, bP: {}, S: null, rec: undefined, all: false, tok: 0, wired: false };
const DBT_TYPE = {
  ddtl: ['Delayed-draw term loan', 'loan'], term_loan: ['Term loan', 'loan'], bridge_loan: ['Bridge loan', 'loan'],
  private_credit: ['Private credit loan', 'loan'], government_loan: ['Government loan', 'loan'], margin_loan: ['Margin loan', 'loan'],
  revolver: ['Revolver', 'rev'], commercial_paper: ['Commercial paper', 'rev'],
  senior_notes: ['Bonds', 'bond'], secured_notes: ['Secured bonds', 'bond'], convertible: ['Convertible notes', 'conv'],
  vendor_financing: ['Vendor financing', 'vend'], equipment_financing: ['Equipment financing', 'vend'], lease_financing: ['Lease financing', 'vend'],
  abs: ['Securitisation', 'struct'], project_finance: ['Project finance', 'struct'], jv_financing: ['JV financing', 'struct'],
  preferred: ['Preferred', 'other'], other: ['Other debt', 'other'],
};
const DBT_GROUP = [['bond', 'Bonds'], ['conv', 'Convertibles'], ['loan', 'Term loans & DDTLs'], ['rev', 'Revolver & CP'],
  ['vend', 'Vendor & equipment'], ['struct', 'Securitised & project'], ['other', 'Other']];
const DBT_CONF = {
  filed: ['filing', 'chip-green', 'From an SEC filing or a regulator / government publication'],
  company: ['company', 'chip-blue', 'From the company’s own press release or investor-relations page'],
  reported: ['reported', 'chip-amber', 'From a rating agency, arranger, law firm or press report — not confirmed by the company'],
  xbrl: ['10-Q/10-K', 'chip-grey', 'Read automatically from the XBRL tags of the latest quarterly / annual filing'],
};
const DBT_VERDICT = { true: ['confirmed', 'chip-green'], partly: ['partly true', 'chip-amber'], false: ['contradicted', 'chip-red'], unverified: ['unverified', 'chip-grey'] };
const DBT_ITEM = { '1.01': 'agreement signed', '1.02': 'agreement ended', '2.03': 'new debt', '2.04': 'debt accelerated' };
const DBT_SYM_OF = { meta: 'META', microsoft: 'MSFT', openai: null, google: 'GOOGL', alphabet: 'GOOGL', amazon: 'AMZN', oracle: 'ORCL',
  nvidia: 'NVDA', coreweave: 'CRWV', nebius: 'NBIS', apple: 'AAPL', anthropic: null, ibm: 'IBM' };
const DBT_MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const DBT_CSYM = { USD: '$', EUR: '€', GBP: '£', JPY: '¥', CAD: 'C$', AUD: 'A$', CHF: 'CHF ', HKD: 'HK$', TWD: 'NT$', KRW: '₩', INR: '₹', CNY: 'CN¥', SGD: 'S$' };

/* ---------- helpers ---------- */
const dbtX = s => (typeof esc === 'function' ? esc(s) : String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])));
const dbtFin = v => typeof v === 'number' && isFinite(v);
const dbtSym = s => (typeof dispSym === 'function' ? dispSym(s) : s);
function dbtTry(fn, dflt) { try { const v = fn(); return v === undefined ? dflt : v; } catch (e) { console.error('Debt card', e); return dflt; } }
function dbtEl() { return typeof cvQ === 'function' ? cvQ('cv-debt') : document.getElementById('cv-debt'); }

/* money in MILLIONS of ccy */
function dbtM(m, ccy) {
  if (!dbtFin(m)) return '—';
  const s = DBT_CSYM[ccy || 'USD'] || (ccy + ' ');
  const a = Math.abs(m), sg = m < 0 ? '−' : '';
  if (a >= 1e6) return sg + s + (a / 1e6).toFixed(2) + 'T';
  if (a >= 1e5) return sg + s + Math.round(a / 1e3) + 'B';
  if (a >= 1e3) return sg + s + (a / 1e3).toFixed(a >= 1e4 ? 1 : 2) + 'B';
  if (a >= 10) return sg + s + Math.round(a) + 'M';
  return sg + s + (a ? a.toFixed(1) : '0') + 'M';
}
function dbtPct(v) { return dbtFin(v) ? String(+v.toFixed(3)) + '%' : '—'; }
function dbtDate(s) {
  if (!s) return '—';
  const m = String(s).match(/^(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?/);
  if (!m) return dbtX(s);
  return m[2] ? `${DBT_MON[+m[2] - 1]} ${m[1]}` : m[1];
}
function dbtLongDate(s) {
  const m = String(s || '').match(/^(\d{4})-(\d{2})-(\d{2})/);
  return m ? `${+m[3]} ${DBT_MON[+m[2] - 1]} ${m[1]}` : dbtDate(s);
}
function dbtYrsLeft(s) {
  const m = String(s || '').match(/^(\d{4})(?:-(\d{2}))?(?:-(\d{2}))?/);
  if (!m) return null;
  const t = Date.UTC(+m[1], m[2] ? +m[2] - 1 : 6, m[3] ? +m[3] : 15);
  return (t - Date.now()) / (365.25 * 864e5);
}
const dbtNorm = s => String(s || '').toLowerCase().replace(/member$/, '').replace(/facility|loan|the|notes?|senior|[^a-z0-9.]/g, '');

/* ---------- data ---------- */
function dbtLoadIdx() {
  if (DBT.idxP) return DBT.idxP;
  DBT.idxP = fetch('data/debt/index.json', { cache: 'no-store' })
    .then(r => (r.ok ? r.json() : null)).catch(() => null)
    /* a development fixture (meta.fixture) only ever shows on localhost */
    .then(j => { DBT.idx = j && j.b && !(j.meta && j.meta.fixture && !/^(127\.0\.0\.1|localhost)$/.test(location.hostname)) ? j : null; return DBT.idx; });
  return DBT.idxP;
}
function dbtLoadRec(sym) {
  return dbtLoadIdx().then(idx => {
    if (!idx || !(sym in idx.b)) return null;
    const k = idx.b[sym];
    if (!DBT.bP[k]) {
      DBT.bP[k] = fetch(`data/debt/b${k}.json`, { cache: 'no-store' })
        .then(r => (r.ok ? r.json() : null)).catch(() => null)
        .then(j => { if (!j) delete DBT.bP[k]; return j; });
    }
    return DBT.bP[k].then(b => (b && b[sym]) || null);
  });
}

/* one display row per facility: the curated ledger first (structure, backing, sources), then every XBRL
   instrument the ledger does not already show. XBRL wins for the drawn amount when it is the newer figure. */
function dbtRows(rec) {
  const inst = (rec.inst || []).filter(i => !i.agg);
  const led = (rec.led && rec.led.facilities) || [];
  const used = new Set();
  /* build_debt.py links each XBRL row it merged into a ledger facility with fid = the facility id; rows it could
     not link are matched here on name, else on type + recourse + a shared distinctive word (OEM, Magnetar, 2031…) */
  const byFid = new Map();
  inst.forEach((x, j) => { if (x.fid) { if (!byFid.has(x.fid)) byFid.set(x.fid, []); byFid.get(x.fid).push(j); } });
  const grp = t => (DBT_TYPE[t] || DBT_TYPE.other)[1];
  const toks = s => new Set(String(s || '').replace(/Member$/, '').replace(/([A-Z]+)([A-Z][a-z])/g, '$1 $2').replace(/([a-z0-9])([A-Z])/g, '$1 $2').toLowerCase().replace(/\bnon[- ]+(?=[a-z])/g, 'non').split(/[^a-z0-9.]+/)
    .filter(w => w.length >= 3 && !/^(facility|facilities|financing|arrangements?|notes?|senior|loans?|term|and|the|credit|agreement|license|software|recourse|nonrecourse|non)$/.test(w)));
  const fallback = f => {
    const n = dbtNorm(f.name);
    let j = n ? inst.findIndex((x, k) => !used.has(k) && !x.fid && dbtNorm(x.name) === n) : -1;
    if (j >= 0) return j;
    /* only a UNIQUE candidate, and never one far bigger than the facility itself (Vistra's $5.5B revolver must not
       take the $19.2B "Vistra Operations debt" subtotal) — the same rule as build_debt.merge_ledger */
    const ft = toks(f.name + ' ' + (f.id || ''));
    const capFor = x => {
      const same = f.drawn_asof && x.period && String(f.drawn_asof).slice(0, 10) >= String(x.period).slice(0, 10);
      const size = Math.max(dbtFin(f.commit_m) ? f.commit_m : 0, same && dbtFin(f.drawn_m) ? f.drawn_m : 0);
      return size > 0 ? size * 1.5 : Infinity;
    };
    const ref = dbtFin(f.drawn_m) && f.drawn_m > 0 ? f.drawn_m : (dbtFin(f.commit_m) ? f.commit_m : null);
    const sc = [];
    inst.forEach((x, k) => {
      if (used.has(k) || x.fid || grp(x.type) !== grp(f.type) || (f.recourse && x.recourse && f.recourse !== x.recourse)) return;
      if (dbtFin(x.carry_m) && x.carry_m > capFor(x)) return;
      const n = [...toks(x.name)].filter(w => ft.has(w)).reduce((a, w) => a + (/^\d/.test(w) ? 3 : 1), 0);
      if (!n) return;
      const amt = dbtFin(x.carry_m) ? x.carry_m : (dbtFin(x.face_m) ? x.face_m : null);
      sc.push([n, ref && amt !== null ? Math.abs(amt - ref) / ref : null, k]);
    });
    if (!sc.length) return -1;
    const top = Math.max(...sc.map(x => x[0])), tied = sc.filter(x => x[0] === top);
    if (tied.length === 1) return tied[0][2];
    const known = tied.filter(x => x[1] !== null).sort((a, b) => a[1] - b[1]);
    return known.length && (known.length === 1 || known[0][1] < known[1][1] - 0.05) && known[0][1] <= 0.25 ? known[0][2] : -1;
  };
  const rows = led.map(f => {
    let js = byFid.get(f.id) || [];
    if (!js.length && !f.member) { const j = fallback(f); if (j >= 0) js = [j]; }
    js.forEach(j => used.add(j));
    const xs = js.map(j => inst[j]);
    const x = xs[0] || null;
    const xCarry = xs.length && xs.every(y => dbtFin(y.carry_m)) ? xs.reduce((a, y) => a + y.carry_m, 0) : null;
    let drawn = f.drawn_m, asof = f.drawn_asof, dccy = f.ccy || rec.ccy;
    const carry = dbtFin(f.carry_m) ? f.carry_m : xCarry, cper = f.period || (x && x.period);
    const sameDay = asof && cper && String(asof).slice(0, 10) === String(cper).slice(0, 10);
    const clash = sameDay && dbtFin(drawn) && drawn > 0 && dbtFin(carry) && (carry > drawn * 1.5 || carry < drawn / 1.5) && dccy === rec.ccy;
    if (dbtFin(carry) && cper && (!asof || cper >= asof) && !clash) { drawn = carry; asof = cper; dccy = rec.ccy; }
    return {
      name: f.name, type: f.type, status: f.status, bk: f.borrower_kind, borrower: f.borrower, rec: f.recourse || (x && x.recourse) || null,
      guarantor: f.guarantor, secured: f.secured, collateral: f.collateral, backing: f.backing, backingKind: f.backing_kind,
      ccy: f.ccy || rec.ccy, dccy, commit: dbtFin(f.commit_m) ? f.commit_m : x && (dbtFin(x.cap_m) ? x.cap_m : x.face_m),
      drawn, asof, rateKind: f.rate_kind, base: f.base || (x && x.base), spread: dbtFin(f.spread_bp) ? f.spread_bp : x && x.spread_bp,
      fixed: dbtFin(f.fixed_pct) ? f.fixed_pct : (x && dbtFin(x.stated_pct) && !(x.base) ? x.stated_pct : null),
      eff: dbtFin(f.eff_rate_pct) ? f.eff_rate_pct : x && x.eff_pct, rateText: f.rate_text, fee: f.undrawn_fee_bp,
      signed: f.signed, until: f.draw_until, mat: f.maturity || (x && x.maturity), rating: f.rating, lenders: f.lenders,
      purpose: f.purpose, notes: f.notes, src: f.src || [], conf: f.conf || 'reported', member: f.member || (x && x.member),
      inFiling: xs.length > 0 || !!f.member,
      amt: dccy === (rec.ccy || 'USD') ? drawn : (dbtFin(f.drawn_rec_m) ? f.drawn_rec_m : null),
    };
  });
  inst.forEach((x, j) => {
    if (used.has(j)) return;
    if (!dbtFin(x.carry_m) && !dbtFin(x.face_m) && !dbtFin(x.cap_m)) return;
    rows.push({
      name: x.name, type: x.type || 'other', status: dbtFin(x.carry_m) && x.carry_m === 0 && dbtFin(x.cap_m) && x.cap_m > 0 ? 'undrawn' : 'active',
      bk: null, rec: x.recourse || null, ccy: rec.ccy, dccy: rec.ccy, commit: dbtFin(x.cap_m) ? x.cap_m : x.face_m, drawn: x.carry_m, asof: x.period,
      base: x.base, spread: x.spread_bp, fixed: !x.base ? x.stated_pct : null, eff: x.eff_pct, mat: x.maturity,
      src: rec.src && rec.src.url ? [{ kind: rec.src.form, date: rec.src.filed, url: rec.src.url, what: 'XBRL debt table' }] : [], conf: 'xbrl', member: x.member,
      inFiling: true, amt: x.carry_m,
    });
  });
  /* keep the totals honest: a filing's subtotal rows (Oracle's one "senior notes and other borrowings" line, a
     split by fixed / variable rate) would count debt twice next to the researched breakdown — they stay in the
     table, greyed, but out of the sums. Preferred stock and customer prepayments are not borrowings. */
  /* not borrowings: preferred stock, prepayments, letters of credit (contingent); leases have their own line under
     the bar and are not in balance-sheet debt (Microsoft's $71B of finance leases doubled its total) */
  for (const r of rows) {
    if (r.type === 'preferred' || /prepay|customer deposit|deferred revenue|supply[- ]chain financ|supplier financ|reverse factoring/i.test(r.name || '')
      || (/letters? of credit/i.test(r.name || '') && r.type !== 'abs')) r.notDebt = true;
    else if (r.type === 'lease_financing') r.lease = true;
  }
  const ledGroup = {};
  let ledTot = 0;
  for (const r of rows) if (r.conf !== 'xbrl' && dbtOnBook(r) && !r.notDebt && !r.lease) { const k = grp(r.type); ledGroup[k] = (ledGroup[k] || 0) + r.amt; ledTot += r.amt; }
  for (const r of rows) {
    if (r.notDebt || r.lease || r.conf !== 'xbrl' || !dbtFin(r.amt) || r.amt <= 0) continue;
    const g = ledGroup[grp(r.type)] || 0;
    /* an unlinked filing row as big as most of the researched total is that total (Vistra's $19.2B "Vistra
       Operations debt" next to the notes and loans it sums) */
    if (/^(variable|fixed|floating)[ -]?rates?\b|\btotal\b|and other (long-term )?(debt|borrowings)|^(long-term|short-term) (debt|borrowings)$|\bdebt$/i.test(r.name || '')
      || (g > 0 && r.amt >= 0.6 * g) || (ledTot > 0 && r.amt >= 0.6 * ledTot)) r.sub = true;
  }
  /* the mirror case: the filing itemises what the research holds as ONE row (Microsoft: 13 "Issuance of long-term
     debt" rows adding to exactly the $41.3B notes-programme row) — leftover filing rows that add up to a researched
     row, or to the whole researched total, within 12% are that same debt */
  /* a filing more than ~a quarter older than the research (Nebius: only a Dec-2025 annual report in XBRL, the
     researched stack runs to Aug 2026): its unlinked lines are history the research supersedes — listed, not added */
  const ledNew = rows.filter(r => r.conf !== 'xbrl' && r.asof).map(r => String(r.asof)).sort().pop();
  const filePer = rec.src && rec.src.period;
  if (ledNew && filePer && (Date.parse(ledNew) - Date.parse(filePer)) / 864e5 > 100) {
    for (const r of rows) if (r.conf === 'xbrl' && !r.sub && dbtOnBook(r)) r.stale = true;
  }
  /* a filing row that is one PART of a researched aggregate (Meta: "August 2024 Notes" inside the researched
     "Aug 2022, May 2023 and Aug 2024 senior notes ($29B)"): same type, every year/coupon of its name inside that
     row's name, and the parts never add up to more than the whole */
  const numToks = n => [...toks(n)].filter(w => /^\d/.test(w));
  const room = new Map();
  for (const r of rows) {
    if (r.conf !== 'xbrl' || r.sub || r.stale || r.notDebt || r.lease || !dbtOnBook(r)) continue;
    const nt = numToks(r.name);
    if (!nt.length) continue;
    const host = rows.find(L => L.conf !== 'xbrl' && dbtOnBook(L) && !L.notDebt && !L.lease && grp(L.type) === grp(r.type)
      && nt.every(w => toks(L.name).has(w)) && (room.has(L) ? room.get(L) : L.amt * 1.05) >= r.amt);
    if (host) { room.set(host, (room.has(host) ? room.get(host) : host.amt * 1.05) - r.amt); r.sub = true; host.inFiling = true; }
  }
  const left = rows.filter(r => r.conf === 'xbrl' && !r.sub && !r.stale && !r.notDebt && !r.lease && dbtOnBook(r));
  const lsum = left.reduce((a, r) => a + r.amt, 0);
  if (lsum > 0 && ledTot > 0) {
    const near = v => v > 0 && Math.abs(v - lsum) <= 0.12 * v;
    const twin = rows.filter(r => r.conf !== 'xbrl' && !r.inFiling && dbtOnBook(r) && !r.notDebt && !r.lease && near(r.amt));
    if (near(ledTot) || twin.length) {
      for (const r of left) r.sub = true;
      /* the researched twin IS in the filing (Wolfspeed's PIK notes = the filed "New 2L Non-Convertible Notes") */
      for (const r of (near(ledTot) ? rows.filter(x => x.conf !== 'xbrl') : twin.slice(0, 1))) r.inFiling = true;
    }
  }
  /* when the filing's own lines add up to its debt total, the card's total IS the filing's: a researched line the
     filing's debt table does not carry (CoreWeave's 14-year data-centre financing obligation) is listed, not added */
  const T = rec.tot && dbtFin(rec.tot.debt_m) && rec.tot.debt_m > 0 ? rec.tot.debt_m : null;
  const fileSum = rows.filter(r => r.inFiling && dbtOnBook(r) && !r.sub && !r.notDebt && !r.lease).reduce((a, r) => a + r.amt, 0);
  if (fileSum > 0 && (!T || Math.abs(fileSum - T) / T <= 0.1)) {
    for (const r of rows) if (!r.inFiling && dbtOnBook(r) && !r.sub && !r.notDebt && !r.lease) r.outside = true;
  }
  /* lines adding to over 1.3× the balance sheet: a filing row equal to a researched row is that same debt whenever the
     sum lands closer to the balance sheet without it (TeraWulf's $3.2B notes also sit under a "Term Loans" tag, so the
     card said $8.9B for $5.2B) */
  const counted = () => rows.filter(dbtCounts).reduce((a, r) => a + r.amt, 0);
  if (T && counted() > 1.3 * T) {
    for (const r of rows.filter(x => x.conf === 'xbrl' && dbtCounts(x)).sort((a, b) => b.amt - a.amt)) {
      const sum = counted();
      if (Math.abs(sum - r.amt - T) < Math.abs(sum - T)
        && rows.some(L => L.conf !== 'xbrl' && dbtCounts(L) && Math.abs(L.amt - r.amt) <= 0.01 * r.amt)) r.sub = true;
    }
  }
  const rank = r => (r.sub || r.stale ? 2.5 : r.status === 'active' ? 0 : r.status === 'undrawn' || r.status === 'announced' ? 1 : r.status === 'off_balance' ? 2 : 3);
  const sz = r => (dbtFin(r.amt) ? r.amt : dbtFin(r.drawn) ? r.drawn : -1);
  rows.sort((a, b) => rank(a) - rank(b) || sz(b) - sz(a)
    || (dbtFin(b.commit) ? b.commit : 0) - (dbtFin(a.commit) ? a.commit : 0));
  return rows;
}
const dbtOnBook = r => (r.status === 'active' || !r.status) && dbtFin(r.amt) && r.amt > 0;
const dbtCounts = r => dbtOnBook(r) && !r.sub && !r.notDebt && !r.outside && !r.lease && !r.stale;

/* ---------- cells ---------- */
function dbtRate(r) {
  const parts = [];
  if (r.base && dbtFin(r.spread)) parts.push(`${dbtX(r.base)} + ${dbtPct(r.spread / 100)}`);
  if (dbtFin(r.fixed)) parts.push(`${dbtPct(r.fixed)}${r.rateKind === 'mixed' || parts.length ? ' fixed' : ''}`);
  let main = parts.join(' · ');
  if (!main && r.rateText) main = dbtX(r.rateText.length > 34 ? r.rateText.slice(0, 32) + '…' : r.rateText);
  if (!main && r.rateKind === 'zero') main = '0%';
  const eff = dbtFin(r.eff) ? `<div class="sub" data-tip="Effective rate the company reports (coupon plus fees and discount, spread over the life)">eff. ${dbtPct(r.eff)}</div>` : '';
  const tip = r.rateText ? ` data-tip="${dbtX(r.rateText)}${dbtFin(r.fee) ? ` · undrawn fee ${dbtPct(r.fee / 100)}` : ''}"` : (dbtFin(r.fee) ? ` data-tip="undrawn fee ${dbtPct(r.fee / 100)}"` : '');
  return main || eff ? `<span${tip}>${main || '<span class="muted">—</span>'}</span>${eff}` : '<span class="muted">—</span>';
}
function dbtWho(r) {
  const bk = { parent: 'Parent', subsidiary: 'Subsidiary', spv: 'SPV', jv: 'Joint venture', partner: 'Partner' }[r.bk] || '';
  const rc = r.rec === 'non_recourse' ? '<span class="chip chip-blue" data-tip="Lenders are repaid from the assets and contract inside the borrower only — the parent does not guarantee it">non-recourse</span>'
    : r.rec === 'limited' ? '<span class="chip chip-amber" data-tip="The parent backs part of it (a limited guarantee or completion support)">limited</span>'
      : r.rec === 'recourse' ? '<span class="chip chip-grey" data-tip="The parent company is on the hook (it borrows directly or guarantees)">recourse</span>' : '';
  const tip = [r.borrower, r.guarantor ? 'guarantor: ' + r.guarantor : '', r.secured === true ? 'secured' : r.secured === false ? 'unsecured' : '', r.collateral ? 'collateral: ' + r.collateral : ''].filter(Boolean).join(' · ');
  const off = r.status === 'off_balance' ? ' <span class="chip chip-amber" data-tip="Borrowed by a partner or joint venture; the company leases, guarantees or backs it — not in its reported debt">off balance sheet</span>' : '';
  return `<span${tip ? ` data-tip="${dbtX(tip)}"` : ''}>${bk || '<span class="muted">—</span>'}</span>${rc ? ' ' + rc : ''}${off}`;
}
function dbtBacking(r) {
  if (!r.backing) return r.backingKind === 'corporate' ? '<span class="muted">company credit</span>' : '<span class="muted">—</span>';
  const key = String(r.backing).toLowerCase().split(/[\s,(/]/)[0];
  const sym = DBT_SYM_OF[key];
  const b = String(r.backing), short = b.length > 34 ? b.slice(0, 32).replace(/[\s,;(]+\S*$/, '') + '…' : b;
  const nm = sym ? `<a data-cvgo="${dbtX(sym)}" data-tip="Open ${dbtX(b)} in Competitor Analysis">${dbtX(short)}</a>`
    : `<span${short !== b ? ` data-tip="${dbtX(b)}"` : ''}>${dbtX(short)}</span>`;
  const k = { contract: 'contract', assets: 'assets', government: 'government', corporate: 'company' }[r.backingKind];
  return nm + (k ? ` <span class="muted">${k}</span>` : '');
}
function dbtSrcCell(r) {
  const c = DBT_CONF[r.conf] || DBT_CONF.reported;
  const s = r.src || [];
  const first = s.find(x => x && x.url);
  const chip = `<span class="chip ${c[1]}" data-tip="${dbtX(c[2])}">${c[0]}</span>`;
  const links = s.filter(x => x && x.url).map((x, i) => `<a href="${dbtX(x.url)}" target="_blank" rel="noopener" data-tip="${dbtX([x.kind, x.date, x.what].filter(Boolean).join(' · '))}">${i + 1}</a>`).join('');
  return first ? `${chip}<span class="dbt-srcs">${links}</span>` : chip;
}

/* ---------- blocks ---------- */
/* ONE reconciliation feeds the bar AND the verdict line, so the card can never show two totals (2026-11-13: the
   builder's verdict said $47.5B while the bar said $46.5B for CoreWeave). total = the lines counted, or the
   balance-sheet total when the filing breaks out only part of it (gap), or that total alone when lines overlap. */
function dbtRecon(rec, rows) {
  const g = {};
  let sum = 0, nr = 0, rc = 0, n = 0;
  for (const r of rows) {
    if (!dbtCounts(r)) continue;
    const k = (DBT_TYPE[r.type] || DBT_TYPE.other)[1];
    g[k] = (g[k] || 0) + r.amt; sum += r.amt; n++;
    if (r.rec === 'non_recourse') nr += r.amt; else if (r.rec === 'recourse' || r.rec === 'limited') rc += r.amt;
  }
  const tot = rec.tot || {};
  const T = dbtFin(tot.debt_m) && tot.debt_m > 0 ? tot.debt_m : null;
  const hasLed = rows.some(r => r.conf !== 'xbrl');
  /* lines well above the filing's own total overlap (subtotals, shared tags): at 1.1–1.3× TradingView backs the total on
     52 of 58 cards and the sum alone on 4 (2026-11-30; the cut was 1.3×) */
  const overlap = !!(T && sum > 1.15 * T && !hasLed);
  const gap = !overlap && T && sum < 0.85 * T ? T - sum : 0;
  const total = overlap ? T : sum + gap;
  return { g, sum, nr, rc, n, T, gap, overlap, total, asof: tot.asof };
}
const DBT_VLAB = { bond: 'bonds', conv: 'converts', loan: 'term loans/DDTLs', rev: 'revolver/CP', vend: 'vendor & equipment financing', struct: 'securitised/project debt' };
function dbtVerdict(rec, rows) {
  const R = dbtRecon(rec, rows), ccy = rec.ccy || 'USD', t = rec.tot || {};
  if (!(R.total > 0)) return null;
  let head = `Owes ${dbtM(R.total, ccy)}`;
  if (R.gap > 0 && R.sum > 0) head += `; the filing breaks out ${dbtM(R.sum, ccy)} by line`;
  else if (!R.overlap && R.n >= 2) head += ` across ${R.n} lines`;
  if (!R.overlap) {
    const mix = DBT_GROUP.filter(([k]) => k !== 'other' && R.g[k] >= 0.05 * R.total).sort((a, b) => R.g[b[0]] - R.g[a[0]]).slice(0, 3)
      .map(([k]) => `${dbtM(R.g[k], ccy)} ${DBT_VLAB[k]}`);
    if (mix.length && !R.gap) head += ': ' + mix.join(', ');
  }
  const parts = [];
  if (R.nr > 0) parts.push(`${Math.round(100 * R.nr / R.total)}% non-recourse`);
  const cur = [t.cur_m, rec.ladder && rec.ladder.due12, t.cur_tv_m].find(dbtFin);   // a 10-Q's first row is a part-year, not 12 months
  if (cur) parts.push(`${dbtM(cur, ccy)} due within 12 months`);
  let rate = dbtFin(t.wavg_pct) ? t.wavg_pct : null, approx = false;
  if (rate === null) {
    const w = rows.filter(r => dbtCounts(r) && dbtFin(r.eff));
    const cw = w.reduce((a, r) => a + r.amt, 0);
    if (cw >= 0.5 * R.total) { rate = w.reduce((a, r) => a + r.amt * r.eff, 0) / cw; approx = true; }
  }
  if (rate !== null) parts.push(`${approx ? '~' : ''}${(Math.round(rate * 10) / 10)}% average rate`);
  if (dbtFin(t.cash_m)) parts.push(`${dbtM(t.cash_m, ccy)} cash`);
  let out = head + (parts.length ? '; ' + parts.join('; ') : '') + '.';
  while (out.length > 240 && parts.length) { parts.pop(); out = head + (parts.length ? '; ' + parts.join('; ') : '') + '.'; }
  return out;
}
/* where the total comes from: SEC debt tags, unless the filing tags no full total. Until 2026-11-30 Ford's $162B read
   "No borrowings tagged" and T-Mobile's $86B read $6.3B (build_debt.py totals_from) */
const dbtTvSrc = t => !!(t && t.debt_src === 'TradingView');
function dbtSrcHtml(rec) {
  const t = rec.tot || {}, ccy = rec.ccy || 'USD';
  if (dbtTvSrc(t)) return `<p class="cv-note dbt-tvnote" data-tip="The filing names its debt with its own tags, so the standard tags make no full total. TradingView reads the balance sheet itself${t.lease_in ? '; the filing tags no leases either, so any lease liabilities are still included' : '; lease liabilities are taken out'}.">Total from TradingView’s balance sheet, ${t.lease_in ? 'any leases included' : 'leases out'}: the filing’s standard debt tags do not cover all of it.</p>`;
  if (dbtFin(t.tv_m) && dbtFin(t.debt_m)) return `<p class="cv-note dbt-tvnote" data-tip="Leases are taken out of TradingView’s figure. It can also count sale-and-leaseback financing, asset-backed lines or preferred stock as debt.">TradingView’s balance sheet shows ${dbtM(t.tv_m, ccy)}; the filing’s debt tags add up to ${dbtM(t.debt_m, ccy)}.</p>`;
  return '';
}
/* the balance-sheet comparison, with what was raised after that date (Cipher: $5.67B at 30 Sep + $850M of converts
   on 16 Oct) — so a gap the dates explain reads as explained, not as a second, conflicting total */
function dbtVsBs(rec, rows, R, ccy) {
  const t = rec.tot || {}, d = t.asof ? String(t.asof) : null;
  const since = d ? rows.filter(r => dbtCounts(r) && r.asof && String(r.asof) > d).reduce((a, r) => a + r.amt, 0) : 0;
  const conv = dbtFin(t.conv_m) && t.conv_m > 0 ? t.conv_m : 0;
  const near = v => Math.abs(v - R.total) <= 0.1 * R.total;
  /* add only the parts that make it reconcile: converts tagged on their own line (Super Micro, WhiteFiber), then
     debt raised or drawn after the balance-sheet date (Cipher's October converts) */
  /* pick the explanation that fits best (within 10%), fewest parts first: Nebius and Cipher are explained by debt
     raised after the balance-sheet date, Super Micro by converts kept outside its debt line, WhiteFiber by both */
  const opts = [[R.T, []]];
  if (conv) opts.push([R.T + conv, [`${dbtM(conv, ccy)} converts tagged separately`]]);
  if (since) opts.push([R.T + since, [`${dbtM(since, ccy)} raised or drawn since`]]);
  if (conv && since) opts.push([R.T + conv + since, [`${dbtM(conv, ccy)} converts tagged separately`, `${dbtM(since, ccy)} raised or drawn since`]]);
  const err = v => Math.abs(v - R.total) / R.total;
  const fit = opts.filter(o => err(o[0]) <= 0.1).sort((a, b) => (err(a[0]) - err(b[0]) > 0.02 ? 1 : err(b[0]) - err(a[0]) > 0.02 ? -1 : a[1].length - b[1].length))[0];
  const parts = fit ? fit[1] : [];
  const when = d ? ' at ' + dbtLongDate(d) : '';
  return ` · balance-sheet debt ${dbtM(R.T, ccy)}${dbtTvSrc(t) ? ' (TradingView)' : ''}${when}${parts.length ? ' + ' + parts.join(' + ') : ''}`;
}
function dbtMixHtml(rec, rows) {
  const ccy = rec.ccy || 'USD';
  const R = dbtRecon(rec, rows);
  const { g, sum, nr, rc, T, gap } = R;
  if (sum <= 0) return '';
  const asof = R.asof ? ' at ' + dbtDate(R.asof) : '';
  if (R.overlap) {
    return `<div class="cv-chart dbt-mix"><h3 class="cv-h3">What it owes <span class="muted">— ${dbtM(T, ccy)} ${dbtTvSrc(rec.tot) ? 'on its balance sheet (TradingView)' : 'reported'}${asof}</span></h3>
      <p class="cv-note">The filing’s debt lines overlap (some are subtotals of others), so no split is drawn — the table lists each line as filed.</p>${dbtLiqHtml(rec)}</div>`;
  }
  const base = R.total;
  const segs = DBT_GROUP.filter(([k]) => g[k] > 0).map(([k, lab]) => {
    const p = g[k] / base * 100;
    return `<div class="dbt-seg dbt-c-${k}" style="width:${p.toFixed(2)}%" data-tip="${dbtX(lab)}: ${dbtM(g[k], ccy)} (${Math.round(p)}%)">${p >= 9 ? `<span>${dbtM(g[k], ccy)}</span>` : ''}</div>`;
  }).join('') + (gap > 0 ? `<div class="dbt-seg dbt-c-gap" style="width:${(gap / base * 100).toFixed(2)}%" data-tip="Debt in the balance-sheet total that the filing does not break out by instrument: ${dbtM(gap, ccy)}">${gap / base >= 0.12 ? `<span>${dbtM(gap, ccy)} not broken out</span>` : ''}</div>` : '');
  const legend = DBT_GROUP.filter(([k]) => g[k] > 0).map(([k, lab]) => `<span><i class="dbt-c-${k}"></i>${dbtX(lab)} <b>${dbtM(g[k], ccy)}</b></span>`).join('')
    + (gap > 0 ? `<span><i class="dbt-c-gap"></i>Not broken out <b>${dbtM(gap, ccy)}</b></span>` : '');
  const recBar = nr > 0 ? `<div class="dbt-sub">Who is on the hook <span class="muted">— of the lines that say</span></div>
    <div class="dbt-bar thin"><div class="dbt-seg dbt-c-rc" style="width:${(rc / (rc + nr) * 100).toFixed(2)}%" data-tip="Recourse to the parent: ${dbtM(rc, ccy)}"><span>parent ${Math.round(rc / (rc + nr) * 100)}%</span></div><div class="dbt-seg dbt-c-nr" style="width:${(nr / (rc + nr) * 100).toFixed(2)}%" data-tip="Non-recourse (repaid from the assets and contract inside an SPV): ${dbtM(nr, ccy)}"><span>non-recourse ${Math.round(nr / (rc + nr) * 100)}%</span></div></div>` : '';
  const n = R.n, outN = rows.filter(r => r.outside).length;
  const head = (gap > 0 ? `${dbtM(R.total, ccy)} reported${asof}; ${dbtM(sum, ccy)} broken out across ${n} line${n === 1 ? '' : 's'}`
    : `${dbtM(R.total, ccy)} across ${n} line${n === 1 ? '' : 's'}${T && Math.abs(sum - T) / T > 0.08 ? dbtVsBs(rec, rows, R, ccy) : ''}`)
    + (outN ? ` · ${outN} listed line${outN === 1 ? '' : 's'} outside the debt table` : '');
  return `<div class="cv-chart dbt-mix"><h3 class="cv-h3">What it owes <span class="muted">— ${head}</span></h3>
    <div class="dbt-bar">${segs}</div><div class="dbt-legend">${legend}</div>${recBar}${dbtLiqHtml(rec)}</div>`;
}
function dbtLiqHtml(rec) {
  const ccy = rec.ccy || 'USD', l = rec.liq || {}, t = rec.tot || {}, ls = rec.lease || {}, c = rec.cmt || {};
  const bits = [];
  if (dbtFin(l.rev_cap_m) || dbtFin(l.rev_avail_m)) bits.push(`Revolver ${dbtFin(l.rev_cap_m) ? dbtM(l.rev_cap_m, ccy) : ''}${dbtFin(l.rev_avail_m) ? ` · <b>${dbtM(l.rev_avail_m, ccy)}</b> undrawn` : ''}${dbtFin(l.commit_fee_bp) ? ` <span class="muted">(fee ${dbtPct(l.commit_fee_bp / 100)})</span>` : ''}`);
  if (dbtFin(l.lc_m) && l.lc_m > 0) bits.push(`letters of credit ${dbtM(l.lc_m, ccy)}`);
  if (dbtFin(t.cash_m)) bits.push(`cash ${dbtM(t.cash_m, ccy)}`);
  if (dbtFin(t.int_exp_ttm_m)) bits.push(`interest expense ${dbtM(t.int_exp_ttm_m, ccy)} <span class="muted">last 12m</span>`);
  if (dbtFin(t.wavg_pct)) bits.push(`average rate ${dbtPct(t.wavg_pct)}`);
  const more = [];
  if (dbtFin(ls.op_m) || dbtFin(ls.fin_m)) more.push(`Leases: ${[dbtFin(ls.op_m) ? 'operating ' + dbtM(ls.op_m, ccy) : '', dbtFin(ls.fin_m) ? 'finance ' + dbtM(ls.fin_m, ccy) : ''].filter(Boolean).join(', ')}`);
  if (dbtFin(ls.not_commenced_m) && ls.not_commenced_m > 0) more.push(`<span data-tip="Leases signed but not yet started — not on the balance sheet yet">leases not yet started <b>${dbtM(ls.not_commenced_m, ccy)}</b></span>`);
  if (dbtFin(c.purchase_m) && c.purchase_m > 0) more.push(`<span data-tip="Unconditional purchase obligations disclosed in the notes (equipment, capacity, power)">purchase commitments <b>${dbtM(c.purchase_m, ccy)}</b></span>`);
  return (bits.length ? `<p class="dbt-liq">${bits.join(' · ')}</p>` : '') + (more.length ? `<p class="dbt-liq">${more.join(' · ')}</p>` : '');
}
function dbtLadderHtml(rec) {
  const L = rec.ladder;
  const ccy = rec.ccy || 'USD';
  const y = (L && Array.isArray(L.y) ? L.y : []).filter(p => dbtFin(p[1]));
  if (!y.length || !y.some(p => p[1] > 0)) return '';
  const max = Math.max(...y.map(p => p[1]));
  const bars = y.map((p, i) => {
    const h = max > 0 ? Math.max(2, p[1] / max * 100) : 0;
    return `<div class="dbt-col${i === 0 ? ' first' : ''}" data-tip="${dbtX(p[0] === 'later' ? 'After that' : p[0])}: ${dbtM(p[1], ccy)}"><span class="v">${p[1] > 0 ? dbtM(p[1], ccy) : '0'}</span><div class="b" style="height:${h.toFixed(1)}%"></div><span class="k">${dbtX(p[0] === 'later' ? 'later' : p[0])}</span></div>`;
  }).join('');
  return `<div class="cv-chart dbt-wall"><h3 class="cv-h3">When it is due <span class="muted">— scheduled principal by year, per the ${dbtX(L.form || 'filing')}${L.asof ? ' for ' + dbtDate(L.asof) : ''}</span></h3><div class="dbt-cols">${bars}</div></div>`;
}
function dbtTableHtml(rec, rows) {
  const ccy0 = rec.ccy || 'USD';
  const cap = 10, show = DBT.all ? rows : rows.slice(0, cap);
  const body = show.map(r => {
    const t = (DBT_TYPE[r.type] || DBT_TYPE.other)[0];
    const yl = dbtYrsLeft(r.mat);
    const st = r.status && r.status !== 'active' && r.status !== 'off_balance' ? ` <span class="chip chip-grey">${dbtX(r.status)}</span>` : '';
    const ov = r.sub ? ' <span class="chip chip-grey" data-tip="A subtotal in the filing’s tags that overlaps the lines above — left out of the totals">subtotal</span>'
      : r.notDebt ? ' <span class="chip chip-grey" data-tip="Listed for completeness; not a borrowing, so left out of what it owes">not debt</span>'
      : r.stale ? ' <span class="chip chip-grey" data-tip="From an older filing than the research above — kept for reference, not added">older filing</span>'
      : r.lease ? ' <span class="chip chip-grey" data-tip="A lease obligation — counted with leases under the bar, not in debt totals">lease</span>'
      : r.outside ? ' <span class="chip chip-grey" data-tip="In the company’s filings but not in its debt table (a financing obligation, lease or similar) — listed, not added to the total">outside debt table</span>' : '';
    const sub = [r.purpose, r.collateral && !r.purpose ? 'secured by ' + r.collateral : '', r.lenders ? 'lenders: ' + r.lenders : ''].filter(Boolean).join(' · ');
    const notes = r.notes ? ` data-tip="${dbtX(r.notes)}"` : '';
    const drawnTip = r.asof ? ` data-tip="Outstanding at ${dbtX(dbtLongDate(r.asof))}"` : '';
    return `<tr class="${r.status === 'repaid' || r.status === 'refinanced' || r.sub ? 'muted' : ''}">
      <td class="nm"><span${notes}>${dbtX(r.name || '—')}</span>${st}${ov}${sub ? `<div class="sub"${sub.length > 90 ? ` data-tip="${dbtX(sub)}"` : ''}>${dbtX(sub.length > 90 ? sub.slice(0, 88) + '…' : sub)}</div>` : ''}</td>
      <td>${dbtX(t)}</td><td>${dbtWho(r)}</td><td>${dbtBacking(r)}</td>
      <td class="num">${dbtFin(r.commit) ? dbtM(r.commit, r.ccy || ccy0) : '<span class="muted">—</span>'}</td>
      <td class="num"${drawnTip}>${dbtFin(r.drawn) ? dbtM(r.drawn, r.dccy || r.ccy || ccy0) : '<span class="muted">—</span>'}${dbtFin(r.amt) && (r.dccy || ccy0) !== ccy0 ? `<div class="sub" data-tip="Converted at the TradingView FX close on that date">≈ ${dbtM(r.amt, ccy0)}</div>` : ''}</td>
      <td>${dbtRate(r)}</td>
      <td class="num">${r.mat ? `${dbtDate(r.mat)}${yl !== null && yl > 0 ? `<div class="sub">${yl.toFixed(1)}y</div>` : ''}` : '<span class="muted">—</span>'}</td>
      <td>${r.rating ? `<span class="dbt-rt" data-tip="${dbtX(r.rating)}">${dbtX(r.rating.length > 22 ? r.rating.slice(0, 20) + '…' : r.rating)}</span>` : '<span class="muted">—</span>'}</td>
      <td class="dbt-src">${dbtSrcCell(r)}</td></tr>`;
  }).join('');
  const more = rows.length > cap ? `<button class="dbt-more" data-dbt="all">${DBT.all ? 'Show the largest ' + cap : `Show all ${rows.length} lines`}</button>` : '';
  const nLed = rows.filter(r => r.conf !== 'xbrl').length;
  return `<h3 class="cv-h3 dbt-th">Loans &amp; facilities <span class="muted">— ${rows.length} line${rows.length === 1 ? '' : 's'}, live first, largest drawn first${nLed ? ` · ${nLed} researched from filings and releases` : ''}${rows.length - nLed ? ` · ${rows.length - nLed} read from the ${dbtX((rec.src && rec.src.form) || 'filing')}` : ''}</span></h3>
    <div class="cv-tablewrap"><table class="scanner dbt-tbl"><thead><tr>
      <th>Facility</th><th>Type</th><th data-tip="Who borrows it, and whether the parent company is on the hook (recourse)">Borrower</th>
      <th data-tip="The customer contract or assets whose cash repays it">Backed by</th>
      <th class="num" data-tip="Committed or issued amount">Size</th><th class="num" data-tip="Outstanding at the latest filing">Drawn</th>
      <th data-tip="Coupon or floating spread; eff. = the effective rate the company reports">Rate</th><th class="num">Matures</th><th>Rating</th>
      <th data-tip="Where each row comes from: filing (SEC / regulator), company (its release), reported (agency, arranger or press), 10-Q/10-K (automatic XBRL read). Numbers link to the sources.">Source</th>
    </tr></thead><tbody>${body}</tbody></table></div>${more}`;
}
function dbtClaimsHtml(led) {
  const c = (led && led.claims) || [];
  if (!c.length) return '';
  const rows = c.map(x => {
    const v = DBT_VERDICT[x.verdict] || DBT_VERDICT.unverified;
    const links = (x.src || []).filter(s => s && s.url).map((s, i) => `<a href="${dbtX(s.url)}" target="_blank" rel="noopener" data-tip="${dbtX([s.kind, s.date].filter(Boolean).join(' · '))}">${i + 1}</a>`).join('');
    return `<tr><td>${dbtX(x.claim)}</td><td><span class="chip ${v[1]}">${v[0]}</span></td><td>${dbtX(x.finding)}${links ? ` <span class="dbt-srcs">${links}</span>` : ''}</td></tr>`;
  }).join('');
  return `<h3 class="cv-h3 dbt-th">Claims checked against the filings</h3><div class="cv-tablewrap"><table class="scanner dbt-claims"><thead><tr><th>What is often said</th><th>Verdict</th><th>What the filings say</th></tr></thead><tbody>${rows}</tbody></table></div>`;
}
function dbtEventsHtml(rec) {
  const ev = rec.ev || [];
  if (!ev.length) return '';
  const li = ev.map(e => {
    const its = String(e.items || '').split(',').map(s => s.trim()).filter(s => DBT_ITEM[s]);
    const chips = its.map(s => `<span class="chip ${s === '2.04' ? 'chip-red' : 'chip-grey'}" data-tip="8-K Item ${s}">${DBT_ITEM[s]}</span>`).join(' ');
    return `<li><a href="${dbtX(e.url)}" target="_blank" rel="noopener">${dbtX(dbtLongDate(e.d))} · ${dbtX(e.form || '8-K')}</a> ${chips}${e.x ? `<div class="sub">${dbtX(e.x)}</div>` : ''}</li>`;
  }).join('');
  return `<details class="blg-srcd dbt-ev"><summary>Financing filings, last 24 months<span class="n">${ev.length}</span></summary><ol>${li}</ol></details>`;
}
function dbtHowHtml() {
  return `<details class="blg-srcd dbt-how"><summary>How to read this card</summary>
    <p class="cv-note">Debt the company owes besides its traded bonds, one row per loan or note, from its own filings.</p>
    <ul class="cv-note">
      <li><b>Drawn</b> is what is outstanding at the latest 10-Q / 10-K; <b>Size</b> is the commitment (a delayed-draw term loan is drawn in chunks as equipment is bought).</li>
      <li><b>Borrower</b>: SPV = a special-purpose subsidiary set up for one financing. <b>Non-recourse</b> means lenders can only take what is inside it (the equipment and the customer contract) — the parent is not on the hook. <b>Recourse</b> means it is. Non-recourse debt still sits in the consolidated balance sheet and its cash goes to those lenders first.</li>
      <li><b>Backed by</b>: the customer contract whose payments repay the loan. A strong customer is why such a loan can be rated far above the company itself.</li>
      <li><b>Rate</b>: SOFR + x% is floating (SOFR is the US overnight lending benchmark); eff. is the all-in rate the company reports, fees and discount included.</li>
      <li><b>Source</b> chips: filing = SEC or regulator; company = its release; reported = a rating agency, arranger or press; 10-Q/10-K = read automatically from the filing’s XBRL tags. The numbered links open each source.</li>
    </ul></details>`;
}

/* ---------- render ---------- */
function dbtHtml(S, rec) {
  const led = rec.led || null;
  const rows = dbtRows(rec);
  const src = rec.src || {};
  const asOf = src.period ? `from the ${dbtX(src.form || 'filing')} for ${dbtLongDate(src.period)}${src.filed ? ` (filed ${dbtLongDate(src.filed)})` : ''}` : 'from SEC filings';
  const vtext = dbtTry(() => dbtVerdict(rec, rows), null) || rec.verdict;
  const verdict = vtext ? `<p class="dbt-verdict">${dbtX(vtext)}</p>` : '';
  const summ = led && led.summary ? `<p class="dbt-summ">${dbtX(led.summary)}${led.as_of ? ` <span class="muted">· researched ${dbtLongDate(led.as_of)}</span>` : ''}</p>` : '';
  const mix = dbtMixHtml(rec, rows), wall = dbtLadderHtml(rec);
  const charts = mix || wall ? `<div class="cv-charts dbt-charts">${mix || ''}${wall || ''}</div>` : dbtLiqHtml(rec);
  const gaps = led && Array.isArray(led.gaps) && led.gaps.length ? `<p class="cv-note dbt-gaps">Not in official sources yet: ${led.gaps.map(dbtX).join(' · ')}</p>` : '';
  return `<h3>Debt &amp; loans <span class="muted">— ${dbtX(rec.name || dbtSym(S.symbol))}, ${asOf}</span></h3>
    ${verdict}${dbtTry(() => dbtSrcHtml(rec), '')}${summ}${charts}
    ${rows.length ? dbtTableHtml(rec, rows) : ''}
    ${dbtClaimsHtml(led)}${gaps}
    <div class="dbt-folds">${dbtEventsHtml(rec)}${dbtHowHtml()}</div>`;
}
function dbtNoneHtml(S) {
  const us = !/\.[A-Z]{1,3}$/.test(S.symbol || '');
  return `<h3>Debt &amp; loans</h3><p class="cv-note">${us
    ? `No loan or facility detail for ${dbtX(dbtSym(S.symbol))} in its SEC filings — little or no debt, or none tagged by instrument. The bonds below are what we have.`
    : `Loan and facility detail comes from SEC filings, so it covers US-listed companies and foreign companies that file with the SEC. Nothing for ${dbtX(dbtSym(S.symbol))} yet; the bonds below are what we have.`}</p>`;
}
function dbtPaint() {
  const el = dbtEl();
  if (!el || !DBT.S) return;
  if (DBT.rec === undefined) { el.innerHTML = '<h3>Debt &amp; loans</h3><div class="cv-skel">Loading the debt pack…</div>'; return; }
  el.classList.toggle('dbt-empty', !DBT.rec);
  el.innerHTML = DBT.rec ? dbtTry(() => dbtHtml(DBT.S, DBT.rec), dbtNoneHtml(DBT.S)) : dbtNoneHtml(DBT.S);
}
function dbtWire() {
  if (DBT.wired) return;
  DBT.wired = true;
  document.addEventListener('click', e => {
    const b = e.target.closest && e.target.closest('#cv-debt [data-dbt="all"]');
    if (!b) return;
    e.preventDefault();
    DBT.all = !DBT.all;
    dbtPaint();
  });
}
/* entry point from company.js (any time the company changes or the Bonds tab is shown) */
function dbtRender(S) {
  if (!S || !S.symbol) return;
  dbtWire();
  if (DBT.S && DBT.S.symbol === S.symbol && DBT.rec !== undefined) { DBT.S = S; dbtPaint(); return; }
  DBT.S = S; DBT.rec = undefined; DBT.all = false;
  const tok = ++DBT.tok;
  dbtPaint();
  dbtLoadRec(S.symbol).then(rec => {
    if (tok !== DBT.tok) return;
    DBT.rec = rec || null;
    dbtPaint();
    if (typeof finHeadRefresh === 'function') dbtTry(() => finHeadRefresh(), null);   // Financials ▸ Bonds & debt: its chip and card
  });
}
