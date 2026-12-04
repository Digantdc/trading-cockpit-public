/* company_cmp_backlog.js — "Contracted backlog by counterparty — compared" panel (2026-10-19; moved 2026-10-23).
   Lives on Competitor Analysis ▸ Financials ▸ Backlog ▸ Peer backlogs (Backlog became a Financials view 2026-11-28 PM),
   right after the peer matrix (it was a chart group on
   the Charts tab until 2026-10-23 — owner: "backlog belongs in its own section"). Two charts in one panel:
   (1) every company's backlog split by customer — on one $ scale or as a mix — with any counterparty
       highlightable across all bars (it then ranks the companies by what they are owed by it);
   (2) counterparty risk as a scatter: largest customer's share against the investment-grade share by default,
       editable axes (size, 1-year growth, years of revenue, debt ÷ backlog, named share); bubble = backlog.
   Sets: the Backlog tab's peer set (BLG.peers, + Charts pins when the Charts tab has loaded this company), or one of
   the curated ledger groups. Peers without a customer split still show their SEC backlog as a hatched bar, so size
   is comparable. A company with no ledger row of its own (a customer such as Nvidia) gets its slice lit up in
   everyone's bars automatically (the old board's "counterparty mode").
   Called by company_backlog.js (loaded first; it owns BLG, the page and the funds matrix):
   bcPrep(S) · bcScope(S) → the set for "Who funds whom" · bcShellHtml() · bcMountIn(el) · bcRedraw().
   Global names: BC (state), bc* functions, BC_* constants. */
'use strict';

const BC = { sym: null, set: null, setUser: false, hl: null, hlAuto: true, mode: 'usd', ax: null, more: false };
const BC_LS = 'company-cmp-bc';
/* scatter metrics: dir +1 = higher is better, −1 = lower is better, 0 = neither (no corner verdict) */
const BC_MET = {
  top: { lab: 'Largest customer, % of backlog', sh: 'Top customer', dir: -1, pct: true },
  ig: { lab: 'Investment-grade, % of backlog', sh: 'Investment grade', dir: 1, pct: true },
  named: { lab: 'Named customers, % of backlog', sh: 'Named', dir: 0, pct: true },
  size: { lab: 'Backlog, $B', sh: 'Backlog', dir: 0, log: true },
  grow: { lab: 'Backlog growth, ~1 year', sh: '1-yr growth', dir: 1, pct: true, signed: true },
  cover: { lab: 'Backlog ÷ revenue, years', sh: 'Years of revenue', dir: 1 },
  debt: { lab: 'Debt ÷ backlog', sh: 'Debt ÷ backlog', dir: -1 },
};
const BC_AUTO = [['top', 'ig'], ['size', 'grow'], ['size', 'cover'], ['size', 'named']];
const BC_Q = {
  'top|ig': { tl: ['Spread out, strong credit', 'good'], br: ['Concentrated, weaker credit', 'bad'], tr: ['Concentrated, strong credit'], bl: ['Spread out, weaker credit'] },
  'size|grow': { tr: ['Big and growing'], br: ['Big, shrinking'], tl: ['Small, growing fast'], bl: ['Small, shrinking'] },
  'size|cover': { tr: ['Big, years of work'], br: ['Big, short cycle'], tl: ['Small, long contracts'], bl: ['Small, short cycle'] },
};

const bcX = s => blgX(s);
const bcPct = v => (blgFin(v) ? Math.round(v * 100) + '%' : '—');
function bcFmt(k, v) {
  if (!blgFin(v)) return '—';
  const m = BC_MET[k];
  if (k === 'size') return blgBn(v);
  if (m.pct) return (m.signed && v > 0 ? '+' : '') + Math.round(v * 100) + '%';
  return v >= 10 ? Math.round(v) + (k === 'cover' ? ' yrs' : '×') : v.toFixed(k === 'cover' ? 1 : 2) + (k === 'cover' ? ' yrs' : '×');
}
function bcLsGet() { try { return typeof cvLsGet === 'function' ? cvLsGet(BC_LS) : localStorage.getItem(BC_LS); } catch (e) { return null; } }
function bcLs() { try { return JSON.parse(bcLsGet() || '{}') || {}; } catch (e) { return {}; } }
function bcLsSave() {
  const v = JSON.stringify({ mode: BC.mode, ax: BC.ax });
  try { if (typeof cvLsSet === 'function') cvLsSet(BC_LS, v); else localStorage.setItem(BC_LS, v); } catch (e) { /* private window: not remembered */ }
}
function bcMed(a) { return blgMed(a); }
const bcS = () => BLG.S;   // the Backlog tab's company
const bcCmpOn = () => typeof CMP === 'object' && CMP && CMP.S && bcS() && CMP.S.symbol === bcS().symbol;

/* ---------- the comparison set ---------- */
function bcSecItem(row) {
  const sec = blgSec(row.symbol), k = sec && sec.k;
  if (!k || k.stale || sec.ccy !== 'USD' || !blgFin(k.rpo) || k.rpo <= 0) return null;
  const bn = k.rpo / 1000;
  return { id: row.symbol, sym: row.symbol, nosplit: true, sec,
    r: { id: row.symbol, name: row.name || row.symbol, listed: true, total_bn: bn, measure: 'RPO (SEC)', as_of: k.end, conf: 'h',
      customers: [{ name: 'No customer split disclosed', type: 'other', bn }] } };
}
function bcItem(id, r) {
  const sym = r.sym || (r.listed === false ? null : id);
  return { id, sym, r, nosplit: false, sec: sym ? blgSec(sym) : null };
}
/* the company, its peer set and — when the Charts tab has this company loaded — the companies pinned there */
function bcPeerRows() {
  const S = bcS();
  if (!S) return [];
  if (bcCmpOn() && Array.isArray(CMP.rows) && CMP.rows.length) return CMP.rows;
  return [S, ...((BLG.peers && BLG.peers.rows) || [])];
}
function bcPeerItems() {
  const out = [], seen = new Set();
  for (const row of bcPeerRows()) {
    if (!row || !row.symbol) continue;
    const cur = blgCur(row.symbol);
    const it = cur && cur.side !== 'buyer' && blgFin(cur.total_bn) ? bcItem(cur.id, cur) : bcSecItem(row);
    if (!it || seen.has(it.id)) continue;
    seen.add(it.id);
    if (!it.nosplit) it.sym = row.symbol;
    out.push(it);
  }
  return out;
}
function bcSetItems(set) {
  const D = BLG.d;
  if (!D) return [];
  if (set === 'peers') return bcPeerItems();
  const def = BLG_SETS.find(x => x[0] === set);
  if (!def || !def[2]) return [];
  return def[2].filter(g => D.groups[g]).flatMap(g => D.groups[g].ids)
    .map(id => D.cur[id]).filter(r => r && r.side !== 'buyer' && blgFin(r.total_bn)).map(r => bcItem(r.id, r));
}
function bcDefaultSet(S) {
  const cur = blgCur(S.symbol);
  const peers = bcPeerItems();
  if (peers.filter(i => !i.nosplit).length >= 3) return 'peers';
  if (cur && cur.side !== 'buyer') { const s = BLG_SETS.find(x => x[2] && x[2].includes(cur.group)); if (s) return s[0]; }
  const exp = blgExposure(blgCpName(S.symbol));
  if (exp && exp.asCust.length) {
    const top = exp.asCust.slice().sort((a, b) => b.c.bn - a.c.bn)[0];
    const s = BLG_SETS.find(x => x[2] && x[2].includes(top.r.group)); if (s) return s[0];
  }
  if (cur) { const s = BLG_SETS.find(x => x[2] && x[2].includes(cur.group)); if (s) return s[0]; }
  return peers.length >= 2 ? 'peers' : null;
}
function bcSelf(it) {
  const S = bcS();
  if (!S) return false;
  if (it.nosplit) return it.sym === S.symbol;
  const cur = blgCur(S.symbol);
  return (cur && cur === it.r) || it.sym === S.symbol;
}
function bcPinIdx(it) { return it.sym && bcCmpOn() && Array.isArray(CMP.pins) ? CMP.pins.indexOf(it.sym) : -1; }
const bcPinCol = i => (typeof CMP_PIN !== 'undefined' && CMP_PIN[i]) || 'var(--accent)';

/* ---------- metrics per company ---------- */
function bcGrow(it) {
  const r = it.r;
  if (!it.nosplit && Array.isArray(r.prior) && r.prior.length && r.as_of) {
    const t0 = Date.parse(r.as_of);
    let best = null, bd = 1e9;
    for (const p of r.prior) {
      const d = (t0 - Date.parse(p.as_of)) / 864e5;
      if (d >= 270 && d <= 460 && blgFin(p.total_bn) && p.total_bn > 0 && Math.abs(d - 365) < bd) { best = p; bd = Math.abs(d - 365); }
    }
    if (best) return r.total_bn / best.total_bn - 1;
  }
  const k = it.sec && it.sec.k;
  return k && !k.stale && blgFin(k.yoy) ? k.yoy : null;
}
function bcVal(it, key) {
  const r = it.r, k = it.sec && it.sec.k;
  switch (key) {
    case 'top': return it.nosplit ? null : r.top_share;
    case 'ig': return it.nosplit ? null : r.ig_share;
    case 'named': return it.nosplit ? null : r.named_share;
    case 'size': return r.total_bn > 0 ? r.total_bn : null;
    case 'grow': return bcGrow(it);
    case 'cover':
      if (blgFin(r.rev_ttm_bn) && r.rev_ttm_bn > 0) return r.total_bn / r.rev_ttm_bn;
      if (k && it.sec.ccy === 'USD' && blgFin(k.ttm) && k.ttm > 0) return r.total_bn * 1000 / k.ttm;
      return null;
    case 'debt': return blgFin(r.debt_bn) && r.total_bn > 0 ? r.debt_bn / r.total_bn : null;
  }
  return null;
}
const bcVal0 = (it, key) => { const v = bcVal(it, key); return blgFin(v) ? v : null; };
function bcPairN(items, x, y) { return items.filter(i => bcVal0(i, x) !== null && bcVal0(i, y) !== null).length; }
function bcAxes(items) {
  const u = BC.ax;
  if (u && BC_MET[u.x] && BC_MET[u.y] && u.x !== u.y && bcPairN(items, u.x, u.y) >= 3) return { x: u.x, y: u.y, user: true };
  const ns = BC_AUTO.map(([x, y]) => bcPairN(items, x, y)), best = Math.max(...ns);   // the first pair that covers at least half as many as the best one
  for (let i = 0; i < BC_AUTO.length; i++) if (ns[i] >= 3 && ns[i] >= best / 2) return { x: BC_AUTO[i][0], y: BC_AUTO[i][1], fell: !!u };
  return { x: 'size', y: 'grow', fell: !!u };
}

/* the scatter needs three companies sharing a plottable pair; below that its column is dropped rather than drawn as an
   empty 300 px box, and the bars take the full width (owner 2026-10-20: "a lot of space is wasted") */
function bcCanScatter(items) {
  const ks = Object.keys(BC_MET);
  for (const x of ks) for (const y of ks) if (x !== y && bcPairN(items, x, y) >= 3) return true;
  return false;
}

/* named counterparties across the set (what the highlight chips offer) */
function bcCounterparties(items) {
  const m = new Map();
  for (const it of items) {
    if (it.nosplit) continue;
    for (const c of it.r.customers || []) {
      if (!(c.bn > 0) || bcGen(c.name)) continue;
      const e = m.get(c.name) || { name: c.name, type: c.type, bn: 0, n: 0 };
      e.bn += c.bn; e.n++;
      m.set(c.name, e);
    }
  }
  return [...m.values()].sort((a, b) => b.bn - a.bn);
}
/* a region or client class is not a counterparty you can highlight across companies (on top of the Backlog tab's own list) */
const BC_GEN2 = /\bmarkets?\b|private clients/i;
const bcGen = n => BLG_GENERIC.test(n) || BC_GEN2.test(n);
const bcCirc = r => (Array.isArray(r.circular) ? r.circular.filter(n => !bcGen(n)) : []);
const bcCpBn = (it, name) => { if (it.nosplit) return 0; let t = 0; for (const c of it.r.customers || []) if (c.name === name && c.bn > 0) t += c.bn; return t; };

/* ---------- entry points for company_backlog.js (Backlog ▸ Peer backlogs) ---------- */
/* per-company state, the remembered bar scale and axes, and the set: chosen by the reader, else the default for this
   company — re-derived on every paint until the reader picks one, so a peer set that arrives late still counts */
function bcPrep(S) {
  if (!S || !BLG.d) return;
  if (BC.sym !== S.symbol) { BC.sym = S.symbol; BC.set = null; BC.setUser = false; BC.hl = null; BC.hlAuto = true; }
  const ls = bcLs();
  BC.mode = ls.mode === 'pct' ? 'pct' : 'usd';
  BC.ax = ls.ax && ls.ax.x && ls.ax.y ? ls.ax : null;
  if (!BC.setUser || BC.set === null) BC.set = bcDefaultSet(S) || '';
}
/* the companies "Who funds whom" should cover: the panel's set ({ set: '' } = no set, nothing to fund) */
function bcScope(S) {
  bcPrep(S);
  const D = BLG.d;
  if (!D || !BC.set) return { set: '', ids: [], def: ['', ''] };
  if (BC.set === 'peers') return { set: 'peers', ids: bcPeerItems().filter(i => !i.nosplit).map(i => i.id), def: ['peers', 'Peer set'] };
  const def = BLG_SETS.find(x => x[0] === BC.set);
  if (!def || !def[2]) return null;
  const groups = def[2].filter(g => D.groups[g]);
  return { set: BC.set, def, groups, ids: groups.flatMap(g => D.groups[g].ids) };
}
function bcShellHtml() { return '<section class="cv-card bc-panel" id="blg-bc"><div class="cv-skel">Drawing the counterparty comparison…</div></section>'; }
function bcPanel() { return document.getElementById('blg-bc'); }
function bcMountIn(el) {
  if (!el || el.dataset.bcWired) return;
  el.dataset.bcWired = '1';
  bcWire(el);
  bcDraw();
}
function bcDraw() {
  const fig = bcPanel(), S = bcS();
  if (!fig || !S) return;
  if (!BLG.d) { fig.innerHTML = '<p class="cv-note">The backlog file did not load.</p>'; return; }
  bcPrep(S);
  blgTry(() => bcPaint(fig));
}
/* resize and re-show: the bars are percentages, but the scatter is drawn to the plot's width */
function bcRedraw() {
  const fig = bcPanel();
  if (!fig || !fig.clientWidth || !bcS()) return;
  bcDraw();
}
function bcSetChips(cur, nPeers) {
  const D = BLG.d;
  const sets = [['peers', `Peer set${nPeers ? ` · ${nPeers}` : ''}`]].concat(BLG_SETS.filter(x => x[2] && x[2].some(g => D.groups[g])).map(x => [x[0], x[1]]));
  return `<div class="cmp-seg bc-sets" role="group" aria-label="Companies compared">${sets.map(([k, lab]) =>
    `<button type="button" data-bc-set="${k}" class="${k === cur ? 'on' : ''}"${k === 'peers' && !nPeers ? ' disabled data-tip="No company in this peer set reports a backlog"' : ''}>${bcX(lab)}</button>`).join('')}</div>`;
}
function bcPaint(fig) {
  const S = bcS(), D = BLG.d;
  const nPeers = bcPeerItems().length;
  const head = `<h3>Contracted backlog by counterparty <span class="muted">— who each company's backlog is with, compared · curated from filings and releases, as of ${bcX(blgDate(D.as_of))}</span></h3>`;
  if (!BC.set) {
    fig.innerHTML = `${head}<div class="bc-top">${bcSetChips('', nPeers)}</div>
      <p class="cv-note bc-none">Neither ${bcX(blgSym(S.symbol))} nor its peers report a contracted backlog (typical of businesses that sell per order). Pick a curated group above to compare the companies that do.</p>`;
    return;
  }
  const items = bcSetItems(BC.set);
  const cps = bcCounterparties(items);
  const myCp = blgCpName(S.symbol);
  if (BC.hlAuto) BC.hl = myCp && !items.some(bcSelf) && cps.some(c => c.name === myCp) ? myCp : null;   // the customer's own page: light up what it owes
  if (BC.hl && !cps.some(c => c.name === BC.hl)) BC.hl = null;
  const ax = bcAxes(items), canSc = bcCanScatter(items);
  const hlChips = cps.length ? `<div class="bc-hls"><span class="lab">Highlight</span>${cps.slice(0, 9).map(c =>
    `<button type="button" class="bc-hl t-${bcX(c.type)}${BC.hl === c.name ? ' on' : ''}" data-bc-hl="${bcX(c.name)}" data-tip="${bcX(`${c.name}: ${blgBn(c.bn)} across ${c.n} compan${c.n === 1 ? 'y' : 'ies'} here — ranks the bars by what each is owed by ${c.name}`)}"><i class="sw"></i>${bcX(c.name)} <b>${blgBn(c.bn)}</b>${c.n > 1 ? `<small>×${c.n}</small>` : ''}</button>`).join('')}${BC.hl ? '<button type="button" class="bc-hl bc-clr" data-bc-hl="">✕ clear</button>' : ''}</div>` : '';
  const types = new Set(items.flatMap(i => (i.r.customers || []).map(c => c.type)));
  const opt = cur => Object.entries(BC_MET).map(([k, m]) => `<option value="${k}"${k === cur ? ' selected' : ''}>${bcX(m.lab)}</option>`).join('');
  const mw = items.some(i => !i.nosplit && i.r.chain) ? ' (<button type="button" class="blg-link" data-cvboard="megawatts" data-tip="The Same megawatts board on the All companies tab">see Same megawatts →</button>)' : '';
  /* 2026-11-28: the verdict is one line — the full sentence on hover, a click opens it in place */
  const vh = bcVerdictHtml(S, items, cps, ax), vt = typeof blgPlain === 'function' ? blgPlain(vh) : vh.replace(/<[^>]*>/g, '');
  fig.innerHTML = `${head}
    <div class="bc-top">${bcSetChips(BC.set, nPeers)}
      <div class="cmp-seg bc-mode" role="group" aria-label="Bar scale"><button type="button" data-bc-mode="usd" class="${BC.mode === 'usd' ? 'on' : ''}" data-tip="Bars on one dollar scale: compare sizes">$B</button><button type="button" data-bc-mode="pct" class="${BC.mode === 'pct' ? 'on' : ''}" data-tip="Every bar 100%: compare the customer mix">Mix %</button></div></div>
    <p class="bc-verdict" tabindex="0" data-tip="${bcX(vt)}">${vh}</p>
    ${hlChips}
    <div class="bc-body${canSc ? '' : ' one'}">
      <div class="bc-col"><div class="bc-h">Who the backlog is with <span class="muted">— ${BC.hl ? `ranked by what ${bcX(BC.hl)} owes each` : BC.mode === 'usd' ? 'largest first, one $ scale' : 'customer mix, largest backlog first'}</span></div>
        ${blgLegendHtml(types)}<div class="bc-bars">${bcBarsHtml(items)}</div>${canSc ? '' : `<p class="bc-noplot">No counterparty-risk chart: it needs at least 3 companies with comparable figures, and this set has ${items.length < 3 ? `only ${items.length}` : 'too few with a customer split'}. Pick a curated group above for one.</p>`}</div>
      ${canSc ? `<div class="bc-col"><div class="bc-h">Counterparty risk <span class="muted">— bubble = backlog size${ax.fell ? ' · your axes have under 3 companies here, so the default pair is shown' : ''}</span></div>
        <div class="cmp-ax cmp-ay"><span class="a">▲</span><select data-bc-ax="y" aria-label="Y axis">${opt(ax.y)}</select></div>
        <div class="cmp-plot bc-plot"></div>
        <div class="cmp-ax cmp-axx"><select data-bc-ax="x" aria-label="X axis">${opt(ax.x)}</select><span class="a">▶</span></div>
        <div class="cmp-note bc-note"></div></div>` : ''}
    </div>
    <details class="cv-more bc-more"${BC.more ? ' open' : ''}><summary>How to read · sources</summary><div class="cv-more-b">Base-term contract values; * = “up to” deals (firm part shown); hatched = SEC backlog with no customer split. Rows are not additive — the same capacity can sit in a host's lease, a neocloud's contract and a lab's compute deal${mw}. Foreign rows are in US dollars, so growth includes currency moves. Click a customer chip or a bar segment to light that counterparty up in every bar; hover any bar or bubble for the detail. Each company's ledger row, with its filings and releases, is on its own Backlog page (click a ticker); stakes, warrants and backstops are in <b>Who funds whom</b> below.</div></details>`;
  const dm = fig.querySelector('.bc-more');
  if (dm) dm.addEventListener('toggle', () => { BC.more = dm.open; });   // keep it open across repaints (pins, resize)
  blgTry(() => bcScatter(fig.querySelector('.bc-plot'), fig.querySelector('.bc-note'), items, ax));
}

/* ---------- verdict: one line, the subject against the set ---------- */
function bcVerdictHtml(S, items, cps, ax) {
  const me = items.find(bcSelf), nm = bcX(blgSym(S.symbol));
  const split = items.filter(i => !i.nosplit && (i.r.named_share || 0) > 0);
  const setLab = BC.set === 'peers' ? 'its peer set' : bcX((BLG_SETS.find(x => x[0] === BC.set) || [, ''])[1]);
  const byBn = items.slice().sort((a, b) => b.r.total_bn - a.r.total_bn);
  const top = cps[0] ? ` Largest named counterparty here: <b>${bcX(cps[0].name)}</b>, ${blgBn(cps[0].bn)} across ${cps[0].n} compan${cps[0].n === 1 ? 'y' : 'ies'}.` : '';
  if (me && !me.nosplit) {
    const r = me.r, bits = [`<b>${nm}</b>: ${blgBn(r.total_bn)} backlog, #${byBn.indexOf(me) + 1} of ${items.length} in ${setLab}`];
    const big = (r.customers || []).filter(c => c.bn > 0 && !bcGen(c.name)).sort((a, b) => b.bn - a.bn)[0];
    if (blgFin(r.top_share) && big) bits.push(`largest customer ${bcX(big.name)} = ${bcPct(r.top_share)} (set median ${bcPct(bcMed(items.map(i => bcVal0(i, 'top'))))})`);
    else if (!(r.named_share > 0)) {
      const by = {};
      for (const c of r.customers || []) if (c.bn > 0 && c.type !== 'other') by[c.type] = (by[c.type] || 0) + c.bn;
      const mix = Object.entries(by).sort((a, b) => b[1] - a[1]).map(([t, v]) => `${BLG_TYPES[t] || t} ${Math.round(v / r.total_bn * 100)}%`);
      bits.push(mix.length ? `no customer named; by type ${mix.join(', ')}` : 'no customer split disclosed');
    }
    if (blgFin(r.ig_share)) bits.push(`${bcPct(r.ig_share)} investment-grade (median ${bcPct(bcMed(items.map(i => bcVal0(i, 'ig'))))})`);
    const ci = bcCirc(r);
    if (ci.length) bits.push(`<span class="neg">circular: ${bcX(ci.join(', '))} ${ci.length > 1 ? 'are' : 'is'} also tied to it by equity or a guarantee</span>`);
    return bits.join(' · ') + '.' + (big && big.name === (cps[0] || {}).name ? '' : top);
  }
  if (me) return `<b>${nm}</b> reports ${blgBn(me.r.total_bn)} of backlog (SEC) but names no customers; ${split.length} of ${items.length} companies in ${setLab} disclose a split.${top}`;
  const cp = blgCpName(S.symbol), owe = cp ? items.filter(i => bcCpBn(i, cp) > 0) : [];
  if (owe.length) return `<b>${nm}</b> has no backlog line here — it is the <b>customer</b>: ${bcX(cp)} owes ${blgBn(owe.reduce((t, i) => t + bcCpBn(i, cp), 0))} across ${owe.length} of these backlogs (highlighted).`;
  return `<b>${nm}</b> has no backlog line here — showing ${setLab}.${top}`;
}

/* ---------- chart 1: stacked bars ---------- */
// compact in-bar amount: $35B · $9.4B · $850M
const bcBnSeg = bn => (bn >= 10 ? '$' + Math.round(bn) + 'B' : bn >= 1 ? '$' + bn.toFixed(1).replace(/\.0$/, '') + 'B' : '$' + Math.round(bn * 1000) + 'M');
function bcBarsHtml(items) {
  const hl = BC.hl, pct = BC.mode === 'pct';
  const rows = items.slice();
  if (hl) rows.sort((a, b) => {
    const va = pct ? bcCpBn(a, hl) / a.r.total_bn : bcCpBn(a, hl), vb = pct ? bcCpBn(b, hl) / b.r.total_bn : bcCpBn(b, hl);
    return vb - va || b.r.total_bn - a.r.total_bn;
  });
  else rows.sort((a, b) => b.r.total_bn - a.r.total_bn);
  const mx = Math.max(...rows.map(i => i.r.total_bn)) || 1;
  return rows.map(it => {
    const r = it.r, tot = r.total_bn, self = bcSelf(it), pi = bcPinIdx(it);
    const parts = (r.customers || []).filter(c => c.bn > 0).sort((a, b) => (a.type === 'other') - (b.type === 'other') || BLG_TYPE_ORDER.indexOf(a.type) - BLG_TYPE_ORDER.indexOf(b.type) || b.bn - a.bn);
    const segs = parts.map(c => {
      const p = tot ? c.bn / tot * 100 : 0;
      const dim = hl && c.name !== hl ? ' dim' : '';
      // name + amount in every split segment; CSS container queries drop the name, then the amount, as the segment narrows
      const lab = it.nosplit ? '' : `<i><em>${bcX(c.name.replace('Other / undisclosed', 'other'))}</em><b>${bcX(bcBnSeg(c.bn))}</b></i>`;
      return `<span class="seg t-${bcX(c.type)}${dim}${it.nosplit ? ' bc-ns' : ''}" data-cp="${bcX(c.name)}" style="width:${p.toFixed(2)}%" data-tip="${bcX(`${blgSym(it.sym || it.id)} ← ${c.name}: ${blgBn(c.bn)} (${Math.round(p)}% of its backlog)${c.what ? ' — ' + c.what : ''}${c.up_to ? ' · up-to amount, firm part shown' : ''}`)}">${lab}</span>`;
    }).join('');
    const w = pct ? 100 : Math.max(1.2, tot / mx * 100);
    const hv = hl ? bcCpBn(it, hl) : 0;
    const val = hl ? (hv > 0 ? `<b>${blgBn(hv)}</b> <span class="muted">${Math.round(hv / tot * 100)}%</span>` : '<span class="muted">—</span>')
      : pct ? (it.nosplit ? '<span class="muted">no split</span>' : `${bcPct(r.named_share)} <span class="muted">named</span>`) : `<b>${blgBn(tot)}</b>`;
    const tick = it.sym ? blgSym(it.sym) : (r.name || it.id);
    const lnk = it.sym && !self ? `<a data-cvgo="${bcX(it.sym)}" data-tip="${bcX(`Open ${r.name || it.sym} — its Financials ▸ Backlog view`)}">${bcX(tick)}</a>` : it.sym ? `<span>${bcX(tick)}</span>` : `<span data-tip="Private company">${bcX(tick)}</span>`;
    const flags = (r.flow ? ' <span class="chip chip-grey" data-tip="New contracts signed over the period — a flow, not the stock of work still to deliver">flow</span>' : '')
      + (r.conf === 'l' ? ' <span class="chip chip-red" data-tip="Estimate">est.</span>' : r.conf === 'm' ? ' <span class="chip chip-amber" data-tip="Some figures from press reports">press</span>' : '')
      + ((r.customers || []).some(c => c.up_to) ? '<span class="bc-star" data-tip="Includes “up to” deals — firm part shown">*</span>' : '');
    return `<div class="bc-row${self ? ' self' : ''}${pi >= 0 ? ' pin' : ''}${hl && !hv ? ' faded' : ''}" data-bc-sym="${bcX(it.id)}"${pi >= 0 ? ` style="--pc:${bcPinCol(pi)}"` : ''}>
      <span class="bc-nm">${lnk}${flags}<small>${bcX(it.sym ? blgShort(r.name || '').slice(0, 24) : 'Private')} · ${bcX(r.measure || 'backlog')}, ${bcX(blgShortDate(r.as_of))}</small></span>
      <span class="bc-trk"><span class="blg-stack sm" style="width:${w.toFixed(2)}%">${segs}</span></span>
      <span class="bc-val">${val}</span></div>`;
  }).join('') || '<p class="cv-note">No company in this set reports a backlog.</p>';
}

/* ---------- chart 2: counterparty-risk scatter (SVG) ---------- */
function bcScale(vals, m) {
  const a = vals.filter(blgFin);
  if (m.pct && !m.signed) return { lo: 0, hi: 1, log: false, ticks: [0, .25, .5, .75, 1] };
  const pos = a.every(v => v > 0);
  const lo0 = Math.min(...a), hi0 = Math.max(...a);
  if (pos && (m.log || hi0 / lo0 >= 15)) {
    const L = Math.log10(lo0 * 0.8), H = Math.log10(hi0 * 1.25), t = [];
    for (let e = Math.floor(L); e <= Math.ceil(H); e++) for (const k of [1, 3]) { const v = k * 10 ** e; if (Math.log10(v) >= L && Math.log10(v) <= H) t.push(v); }
    return { lo: L, hi: H, log: true, ticks: t };
  }
  /* linear: fence one outlier at the edge rather than squash the rest */
  const s = a.slice().sort((x, y) => x - y), q = p => s[Math.min(s.length - 1, Math.max(0, Math.round(p * (s.length - 1))))];
  let lo = lo0, hi = hi0;
  if (s.length >= 5) { const iqr = q(0.75) - q(0.25); hi = Math.min(hi0, q(0.75) + 3 * iqr); lo = Math.max(lo0, q(0.25) - 3 * iqr); }
  if (m.signed) { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
  if (hi <= lo) { hi = lo + 1; }
  const pad = (hi - lo) * 0.08; lo -= pad; hi += pad;
  if (!m.signed && lo < 0 && lo0 >= 0) lo = 0;
  const step = (() => { const raw = (hi - lo) / 4, p = 10 ** Math.floor(Math.log10(raw)), f = raw / p; return (f < 1.5 ? 1 : f < 3.5 ? 2 : f < 7.5 ? 5 : 10) * p; })();
  const t = []; for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) t.push(+v.toFixed(10));
  return { lo, hi, log: false, ticks: t };
}
function bcScatter(plot, note, items, ax) {
  if (!plot) return;
  const W = Math.max(280, plot.clientWidth || 420), H = 300, ml = 44, mr = 14, mt = 12, mb = 26;
  const mx = BC_MET[ax.x], my = BC_MET[ax.y];
  const pts = items.map(it => ({ it, x: bcVal0(it, ax.x), y: bcVal0(it, ax.y) })).filter(p => p.x !== null && p.y !== null);
  if (pts.length < 2) { plot.innerHTML = `<p class="cv-note bc-empty">Under two companies here have both ${bcX(mx.sh.toLowerCase())} and ${bcX(my.sh.toLowerCase())} — pick other axes.</p>`; if (note) note.textContent = ''; return; }
  const sx = bcScale(pts.map(p => p.x), mx), sy = bcScale(pts.map(p => p.y), my);
  const tx = v => { const u = sx.log ? Math.log10(v) : v; return ml + (Math.min(sx.hi, Math.max(sx.lo, u)) - sx.lo) / (sx.hi - sx.lo) * (W - ml - mr); };
  const ty = v => { const u = sy.log ? Math.log10(v) : v; return mt + (1 - (Math.min(sy.hi, Math.max(sy.lo, u)) - sy.lo) / (sy.hi - sy.lo)) * (H - mt - mb); };
  const out = (s, v) => { const u = s.log ? Math.log10(v) : v; return u > s.hi || u < s.lo; };
  const bmax = Math.max(...pts.map(p => p.it.r.total_bn)) || 1;
  const g = [];
  for (const t of sx.ticks) g.push(`<line class="cmp-grid v" x1="${tx(t)}" x2="${tx(t)}" y1="${mt}" y2="${H - mb}"/><text class="bc-tk" x="${tx(t)}" y="${H - mb + 13}" text-anchor="middle">${bcX(bcFmt(ax.x, t))}</text>`);
  for (const t of sy.ticks) g.push(`<line class="cmp-grid" x1="${ml}" x2="${W - mr}" y1="${ty(t)}" y2="${ty(t)}"/><text class="bc-tk" x="${ml - 5}" y="${ty(t) + 3}" text-anchor="end">${bcX(bcFmt(ax.y, t))}</text>`);
  const medx = bcMed(pts.map(p => p.x)), medy = bcMed(pts.map(p => p.y));
  if (medx !== null) g.push(`<line class="bc-med" x1="${tx(medx)}" x2="${tx(medx)}" y1="${mt}" y2="${H - mb}"/>`);
  if (medy !== null) g.push(`<line class="bc-med" x1="${ml}" x2="${W - mr}" y1="${ty(medy)}" y2="${ty(medy)}"/>`);
  const q = BC_Q[ax.x + '|' + ax.y];
  if (q) {
    /* a phone-width plot keeps the diagonal pair of corner labels only, so they never collide */
    const pos = { tl: [ml + 6, mt + 12, 'start'], tr: [W - mr - 6, mt + 12, 'end'], bl: [ml + 6, H - mb - 6, 'start'], br: [W - mr - 6, H - mb - 6, 'end'] };
    for (const [k, [lab, tone]] of Object.entries(q)) if (W >= 460 || k === 'tl' || k === 'br') g.push(`<text class="bc-q${tone ? ' ' + tone : ''}" x="${pos[k][0]}" y="${pos[k][1]}" text-anchor="${pos[k][2]}">${bcX(lab)}</text>`);
  }
  const order = pts.slice().sort((a, b) => b.it.r.total_bn - a.it.r.total_bn);   // big bubbles first, small ones on top
  const labelled = new Set(order.filter(p => bcSelf(p.it) || bcPinIdx(p.it) >= 0).concat(order.slice(0, pts.length <= 12 ? 12 : 7)).map(p => p.it.id));
  const dots = order.map(p => {
    const it = p.it, self = bcSelf(it), pi = bcPinIdx(it), cx = tx(p.x), cy = ty(p.y);
    const rad = 4 + 13 * Math.sqrt(it.r.total_bn / bmax);
    const ox = out(sx, p.x) || out(sy, p.y);
    const col = self ? 'var(--accent)' : pi >= 0 ? bcPinCol(pi) : null;
    const circ = !it.nosplit && bcCirc(it.r).length;
    const tick = it.sym ? blgSym(it.sym) : (it.r.name || it.id);
    const tip = `${tick} · ${it.r.name || ''} — backlog ${blgBn(it.r.total_bn)} · ${mx.sh} ${bcFmt(ax.x, p.x)} · ${my.sh} ${bcFmt(ax.y, p.y)}${circ ? ` · circular: ${bcCirc(it.r).join(', ')} also tied by equity or a guarantee` : ''}${ox ? ' · beyond the axis, drawn at the edge' : ''}`;
    return `<g class="bc-dot${self ? ' self' : ''}${pi >= 0 ? ' pin' : ''}${it.nosplit ? ' ns' : ''}${ox ? ' out' : ''}" data-bc-sym="${bcX(it.id)}" data-tip="${bcX(tip)}"${col ? ` style="--dc:${col}"` : ''}>
      ${circ ? `<circle class="ring" cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${(rad + 3.5).toFixed(1)}"/>` : ''}<circle cx="${cx.toFixed(1)}" cy="${cy.toFixed(1)}" r="${rad.toFixed(1)}"/>
      ${labelled.has(it.id) ? `<text x="${(cx + rad + 3).toFixed(1)}" y="${(cy + 3.5).toFixed(1)}">${bcX(tick)}</text>` : ''}</g>`;
  }).join('');
  plot.innerHTML = `<svg class="cmp-svg bc-svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="${bcX(`${my.lab} against ${mx.lab}`)}">${g.join('')}${dots}</svg>`;
  if (note) {
    const miss = items.length - pts.length;
    note.innerHTML = `${pts.length} of ${items.length} companies plotted${miss ? ` (${miss} lack ${bcX(mx.sh.toLowerCase())} or ${bcX(my.sh.toLowerCase())})` : ''} · dashed lines = medians${items.some(i => !i.nosplit && bcCirc(i.r).length) ? ' · ringed = circular: a customer is also tied to it by equity or a guarantee' : ''}`;
  }
}

/* ---------- events: one delegated listener per panel ---------- */
function bcWire(fig) {
  fig.addEventListener('click', e => {
    const t = e.target;
    const vv = t.closest('.bc-verdict');
    if (vv) { vv.classList.toggle('open'); return; }
    const s = t.closest('[data-bc-set]');
    if (s && !s.disabled) {
      BC.set = s.dataset.bcSet; BC.setUser = true; BC.hlAuto = true; bcDraw();
      if (typeof blgFundsSync === 'function') blgTry(blgFundsSync);   // "Who funds whom" follows the set
      return;
    }
    const m = t.closest('[data-bc-mode]');
    if (m) { BC.mode = m.dataset.bcMode; bcLsSave(); bcDraw(); return; }
    const h = t.closest('[data-bc-hl]');
    if (h) { const v = h.dataset.bcHl; BC.hl = v && v !== BC.hl ? v : null; BC.hlAuto = false; bcDraw(); return; }
    const seg = t.closest('.bc-bars .seg[data-cp]');
    if (seg && !seg.classList.contains('bc-ns') && !bcGen(seg.dataset.cp)) { BC.hl = seg.dataset.cp === BC.hl ? null : seg.dataset.cp; BC.hlAuto = false; bcDraw(); }
  });
  fig.addEventListener('change', e => {
    const sel = e.target.closest('[data-bc-ax]');
    if (!sel) return;
    const cur = bcAxes(bcSetItems(BC.set));
    const a = { x: cur.x, y: cur.y };
    a[sel.dataset.bcAx] = sel.value;
    if (a.x === a.y) a[sel.dataset.bcAx === 'x' ? 'y' : 'x'] = sel.dataset.bcAx === 'x' ? cur.x : cur.y;
    BC.ax = a; bcLsSave(); bcDraw();
  });
  const hov = sym => fig.querySelectorAll('[data-bc-sym]').forEach(n => n.classList.toggle('bc-hov', !!sym && n.dataset.bcSym === sym));
  fig.addEventListener('mouseover', e => {
    const n = e.target.closest('[data-bc-sym]');
    hov(n ? n.dataset.bcSym : null);
    const seg = e.target.closest('.bc-bars .seg[data-cp]');
    fig.querySelectorAll('.bc-bars .seg.cp-on').forEach(x => x.classList.remove('cp-on'));
    if (seg && !seg.classList.contains('bc-ns')) fig.querySelectorAll('.bc-bars .seg[data-cp]').forEach(x => { if (x.dataset.cp === seg.dataset.cp) x.classList.add('cp-on'); });
    fig.classList.toggle('bc-cphov', !!seg && !seg.classList.contains('bc-ns'));
  });
  fig.addEventListener('mouseleave', () => { hov(null); fig.classList.remove('bc-cphov'); fig.querySelectorAll('.bc-bars .seg.cp-on').forEach(x => x.classList.remove('cp-on')); });
}
