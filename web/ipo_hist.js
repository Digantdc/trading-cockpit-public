/* ipo_hist.js — the IPOs tab's History and Performance pages (v3, 2026-10-20, lane ipo-v3-ui).
   Spec: state/briefs/ipo-v3-revamp.md §4.3, §4.4, §5. Loaded after ipo.js; draws with the kit ipo.js exposes on
   window.__ipo.K and registers __ipo.P.history / P.performance (the page), __ipo.L2.* (the page's one line of
   controls) and __ipo.DR.* (its drawer section), then asks the tab to repaint.

   HISTORY (#ipo/history) — the IPO market since 2021: a verdict for the selected market and scope, Market × Year
   under ONE metric switch, quarterly issuance with values on the bars, Sector × Year, P/S at IPO by sector, the
   size mix, the largest deals per year, the bookrunner league table (folded) and the IPO basket against the index.
   PERFORMANCE (#ipo/performance) — what IPOs did afterwards for a cohort (market × year × scope, narrowed by any
   column filter): verdict, six tiles, the return path with its inter-quartile band, grow-into-it, the company
   matrix (one row per IPO) and four shortlists. Every number is a median with its n, from joined rows in fractions;
   figures that need web/data/ipo_perf.json say "building" until it lands, and since-offer figures read from the
   history carry an asterisk (not split-checked). */
(function () {
  'use strict';
  const API = (typeof window.__ipo === 'object' && window.__ipo) ? window.__ipo : null;
  if (!API || !API.K) { console.warn('ipo_hist.js: ipo.js is not installed — History and Performance not registered'); return; }
  if (API.histInstalled) return;
  const K = API.K, S = K.S;
  const { E, tip, na, fin, str, num, sp, pc, mult, usd, plural, ink, median, quant, sum, fmtD, fmtDY, parseD, today, curYear, DAY, MON,
    CCS, MNAME, MSHORT, IDX, GICS, KIND, Y0, flag, tvHref, tvA, sect, ul, dl, building, dtable, gfilter, retCell, moneyCell, secChip, encF } = K;

  /* short sector labels for the widest table; filters and links keep the full GICS name */
  const SEC_S = { 'Communication Services': 'Comm. Svcs', 'Consumer Discretionary': 'Cons. Disc.', 'Consumer Staples': 'Cons. Staples', 'Information Technology': 'Info. Tech.',
    'Health Care': 'Health Care', 'Real Estate': 'Real Estate', Financials: 'Financials', Industrials: 'Industrials', Materials: 'Materials', Energy: 'Energy', Utilities: 'Utilities', Other: 'Other' };
  const d2 = s => { const t = parseD(s); if (t === null) return '—'; const d = new Date(t); return d.getUTCDate() + ' ' + MON[d.getUTCMonth()] + ' ' + String(d.getUTCFullYear()).slice(2); };
  const YEARS = () => { const out = []; for (let y = Y0; y <= Math.max(Y0, curYear()); y++) out.push(y); return out; };
  const yLab = y => y === curYear() ? y + ' YTD' : String(y);
  const mktTxt = () => S.market === 'ALL' ? 'all markets' : MNAME[S.market];
  const scopeTxt = () => S.scope === 'inst' ? 'institutional' : 'all listings';
  const loading = what => `<div class="bf-empty">${E(what)}</div>`;
  function missing() {
    const H = K.FEEDS.hist;
    return `<div class="bf-empty"><b>The five-year history is not built yet.</b> ${E('data/' + H.file)} ${H.bad ? 'loaded but is ' + E(H.bad) : 'is not there yet — pipeline/ipo_hist_fetch.py, then pipeline/build_ipo_history.py'}. Now and Pipeline still work from the live calendar.</div>`;
  }
  /* the history page's base population: the global line (market, scope, search) — o.noMarket keeps every market */
  const base = o => gfilter(K.hist().rows, 'j', o);
  const nameCell = j => `<span class="ipo-flag">${flag(j.cc)}</span><span class="ipo-nmw"${tip(j.nm.length > 28 || j.nat ? j.nm + (j.nat ? ' · ' + j.nat : '') : '')}><b class="ipo-nm">${E(j.nm)}</b>${j.tk ? ` <span class="ipo-tk">${E(j.tk)}</span>` : ''}` +
    (j.kind !== 'ipo' ? ` <span class="ipo-kind${j.kind === 'second_listing' ? ' ipo-kind-2' : ''}"${tip((KIND[j.kind] || j.kind) + ' — ' + (K.KIND_TIP[j.kind] || ''))}>${E(KIND[j.kind] || j.kind)}</span>` : '') + (!j.trading ? ` <span class="ipo-kind"${tip('TradingView no longer resolves this symbol — delisted, merged or renamed')}>delisted</span>` : '') +
    (j.nat ? `<span class="ipo-nat">${E(j.nat)}</span>` : '') + `</span>`;
  const sinceCell = j => retCell(j.since, (j.sinceOk ? 'last close ÷ (offer × split factor) − 1 — split-checked' : 'TradingView last vs offer from the history — not split-checked yet') + (fin(j.split) && j.split !== 1 ? ' · split factor ' + num(j.split, 3) : ''),
    { bar: true, unchecked: !j.sinceOk, why: !j.tv ? 'no TradingView symbol for this listing' : !j.trading ? 'no longer trading on TradingView' : 'no price or no offer price to measure from' });
  const valCell = (v, j, which) => which === 'ipo' && !fin(v) && j.valSrc === 'rejected' ? na('the approximate value at IPO fails a sanity check (over $3T or 400× the deal — a reverse split after heavy dilution) and is left out of every sum') : fin(v) ? `<span${tip(which === 'ipo' ? (j.valSrc === 'exact' ? 'offer × shares outstanding after the offer (exact)' + (j.valNote === 'shares_up' ? ' — but today\'s share count is over 1.5× that: later dilution, or a second share class Nasdaq did not count' : '') : j.valSrc === 'approx' ? (j.valNote === 'multiclass' ? 'offer × today\'s shares (approx.) — Nasdaq\'s count covers one share class only' : j.valNote === 'second_listing' ? 'offer × today\'s shares (approx.) — already listed elsewhere, so Nasdaq\'s count is in that line\'s units' : 'offer × today\'s shares × split factor (approx.)') : 'estimated: today\'s market cap ÷ (1 + since offer) — not split-checked') : 'TradingView market cap')}>${which === 'ipo' && j.valSrc !== 'exact' ? '≈' : ''}${E(usd(v))}</span>` : na(which === 'ipo' ? 'no share count or price to value it' : 'no TradingView market cap (delisted or not covered)');

  /* ─────────────────────────── metrics (History's one switch) ─────────────────────────── */
  const HMS = [
    ['usd', '$ raised', 'Σ deal size in USD at the listing month\'s FX'],
    ['n', 'Deals', 'number of IPOs'],
    ['d1', 'Median day 1', 'median first close ÷ offer − 1'],
    ['above', '% above offer', 'share trading above the offer now (split-corrected once the aftermarket file lands)'],
    ['vsidx', 'Median vs index', 'median (1 + since offer) ÷ (1 + local index over the same dates) − 1'],
    ['val', 'Median value at IPO', 'median offer × shares outstanding after the offer, USD'],
    ['left', 'Money left on the table', 'Σ deal size × day-1 return — what issuers did not capture'],
  ];
  function metric(rs, k) {
    if (k === 'usd') { const s = rs.filter(j => fin(j.deal)); return { v: s.length ? sum(s.map(j => j.deal)) : null, n: rs.length, nv: s.length }; }
    if (k === 'n') return { v: rs.length, n: rs.length, nv: rs.length };
    if (k === 'd1') { const v = rs.map(j => j.d1).filter(fin); return { v: median(v), n: rs.length, nv: v.length }; }
    if (k === 'above') { const v = rs.map(j => j.since).filter(fin); return { v: v.length ? v.filter(x => x > 0).length / v.length : null, n: rs.length, nv: v.length }; }
    if (k === 'vsidx') { const v = rs.map(j => j.x).filter(fin); return { v: median(v), n: rs.length, nv: v.length }; }
    if (k === 'val') { const v = rs.map(j => j.valIpo).filter(fin); return { v: median(v), n: rs.length, nv: v.length }; }
    const v = rs.map(j => j.left).filter(fin);
    return { v: v.length ? sum(v) : null, n: rs.length, nv: v.length };
  }
  const fmtM = (k, v) => !fin(v) ? '—' : k === 'n' ? num(v, 0) : k === 'd1' || k === 'vsidx' ? sp(v) : k === 'above' ? pc(v) : usd(v);
  const SIGNED = { d1: 0, vsidx: 0, above: 0.5, left: 0 };
  const colKind = { k: 'kind', lab: 'Kind', t: 'text', get: j => KIND[j.kind] || j.kind, html: j => `<span class="ipo-kindc"${tip(K.KIND_TIP[j.kind] || '')}>${E(KIND[j.kind] || j.kind)}</span>`,
    tip: 'IPO · 2nd listing (already listed elsewhere; pricing anchors to that line) · SPAC · FPO · REIT/InvIT · Direct' };
  /* the wash: magnitude metrics deepen an accent wash (square-root steps); signed metrics wash bull / bear around their centre */
  function washer(k, vals) {
    const v = vals.filter(fin);
    if (k in SIGNED) {
      const c = SIGNED[k], mx = Math.max(...v.map(x => Math.abs(x - c)), 1e-9);
      return x => !fin(x) || Math.abs(x - c) < mx * 0.04 ? '' : (x > c ? 'ipo-p' : 'ipo-n') + Math.max(1, Math.min(4, Math.ceil(Math.abs(x - c) / mx * 4)));
    }
    const mx = Math.max(...v, 0);
    return x => fin(x) && x > 0 && mx > 0 ? 'ipo-w' + Math.max(1, Math.min(5, Math.ceil(Math.sqrt(x / mx) * 5))) : '';
  }
  const subOfM = (k, m) => k === 'usd' ? plural(m.n, 'IPO') + (m.nv < m.n ? ' · ' + m.nv + ' sized' : '') : k === 'n' ? '' : k === 'left' ? 'n ' + num(m.nv, 0) : 'n ' + num(m.nv, 0);
  const needsPerf = k => k === 'vsidx' || (k === 'val' && !K.J.perfRows);

  /* ─────────────────────────── HISTORY ─────────────────────────── */
  function histVerdict(R) {
    const ys = YEARS(), cy = curYear(), by = new Map(ys.map(y => [y, []]));
    for (const j of R) if (by.has(j.y)) by.get(j.y).push(j);
    const st = ys.map(y => { const rs = by.get(y); return { y, n: rs.length, usd: sum(rs.map(j => j.deal)), rs }; });
    if (!R.length) return `<div class="ipo-verdict">${typeof bfVerdict === 'function' ? bfVerdict('flat', 'No IPO since ' + Y0 + ' under the market, scope and search in force.', '') : ''}</div>`;
    const full = st.filter(s => s.y < cy && s.n);
    const peak = st.slice().sort((a, b) => b.usd - a.usd || b.n - a.n)[0];
    const trough = full.slice().sort((a, b) => a.usd - b.usd || a.n - b.n)[0];
    const cur = st.find(s => s.y === cy);
    const big = cur && cur.rs.filter(j => fin(j.deal)).sort((a, b) => b.deal - a.deal);
    let conc = '';
    if (big && big.length && cur.usd > 0) {
      const share = big[0].deal / cur.usd, top5 = sum(big.slice(0, 5).map(j => j.deal)) / cur.usd;
      conc = share >= 0.2 ? `; <b>${E(big[0].nm)}</b> alone is ${E(pc(share))} of ${cy}'s dollars` : big.length >= 5 ? `; the five largest deals are ${E(pc(top5))} of ${cy}'s dollars` : '';
    }
    const head = `<b>${E(S.market === 'ALL' ? 'All markets' : MNAME[S.market])} · ${E(scopeTxt())}</b>: peak <b>${peak.y}</b> — ${E(usd(peak.usd))} in ${plural(peak.n, 'IPO')}` +
      (trough && trough.y !== peak.y ? `; trough <b>${trough.y}</b> — ${E(usd(trough.usd))} in ${num(trough.n, 0)}` : '') +
      (cur && cur.y !== peak.y ? `; <b>${cy} YTD</b> ${E(usd(cur.usd))} in ${num(cur.n, 0)} = ${E(pc(peak.usd ? cur.usd / peak.usd : null))} of the peak's dollars, ${E(pc(peak.n ? cur.n / peak.n : null))} of its count` : '') + conc + '.';
    const tone = cur && peak.usd ? (cur.usd / peak.usd >= 0.6 ? 'bull' : cur.usd / peak.usd < 0.3 ? 'bear' : 'warn') : 'info';
    return `<div class="ipo-verdict" id="ipo-hverdict">${typeof bfVerdict === 'function' ? bfVerdict(tone, head, '') : `<div class="bf-verdict"><div class="bf-vh">${head}</div></div>`}</div>`;
  }
  function mxTable(id, rowKeys, cols, getRows, k, o) {
    const cells = [];
    for (const [rk] of rowKeys) for (const c of cols) cells.push(metric(getRows(rk, c), k).v);
    const wash = washer(k, cells.filter((v, i) => (rowKeys[Math.floor(i / cols.length)][0] !== 'ALL') && cols[i % cols.length] !== 'T'));
    const head = `<tr><th class="ipo-mx-c">${E(o.corner)}</th>` + cols.map(c => `<th>${c === 'T' ? 'Total' : E(yLab(c))}</th>`).join('') + `</tr>`;
    const body = rowKeys.map(([rk, rl]) => `<tr class="${o.sel && o.sel(rk) ? 'ipo-mx-on' : ''}${rk === 'ALL' ? ' ipo-mx-all' : ''}"><th class="ipo-mx-r">${rl}</th>` + cols.map(c => {
      const rs = getRows(rk, c), m = metric(rs, k), tot = c === 'T' || rk === 'ALL';
      const t = (o.rowName(rk) + ' · ' + (c === 'T' ? 'every year' : yLab(c))) + ': ' + (fin(m.v) ? fmtM(k, m.v) : 'no figure') + (k !== 'n' ? ' (n ' + num(m.nv, 0) + ' of ' + num(m.n, 0) + ')' : '') + (o.click ? ' — click for these IPOs on Performance' : '');
      if (!rs.length) return `<td class="ipo-mc ipo-mc0"${tip(o.rowName(rk) + ' · ' + (c === 'T' ? 'every year' : yLab(c)) + ': no IPO')}><span class="muted">·</span></td>`;
      const act = o.click ? ` data-ipo-set="${E(o.click(rk, c))}" tabindex="0"` : '';
      return `<td class="ipo-mc ${tot ? 'ipo-mc-tot' : wash(m.v)}"${act}${tip(t)}><b class="${k in SIGNED && fin(m.v) ? ink(k === 'above' ? m.v - 0.5 : m.v) : ''}">${E(fmtM(k, m.v))}</b>${subOfM(k, m) ? `<small>${E(subOfM(k, m))}</small>` : ''}</td>`;
    }).join('') + `</tr>`).join('');
    return `<div class="ipo-twrap ipo-mxw"><table class="ipo-mx" id="${id}"><thead>${head}</thead><tbody>${body}</tbody></table></div>`;
  }
  const coLink = (cc, y, extra) => 'p:performance;m:' + (cc || 'ALL') + ';co:' + (y === 'T' ? 'all' : y) + ';fx:co' + (extra ? ';' + extra : '');
  function marketYear(Rall) {
    const k = S.hm, ys = YEARS(), cols = ys.concat(['T']);
    const ccs = CCS.filter(cc => Rall.some(j => j.cc === cc));
    const idx = new Map();
    for (const j of Rall) { for (const a of [j.cc, 'ALL']) for (const b of [j.y, 'T']) { const key = a + '|' + b; if (!idx.has(key)) idx.set(key, []); idx.get(key).push(j); } }
    const rowKeys = ccs.map(cc => [cc, `<span class="ipo-flag">${flag(cc)}</span>${E(MSHORT[cc])}`]).concat([['ALL', 'All']]);
    const t = mxTable('ipo-mxy', rowKeys, cols, (rk, c) => idx.get(rk + '|' + c) || [], k, { corner: 'Market ╲ Year', rowName: rk => rk === 'ALL' ? 'All markets' : MNAME[rk], sel: rk => rk === S.market, click: (rk, c) => coLink(rk, c) });
    const lab = HMS.find(h => h[0] === k);
    return sect('ipo-hmy', 'Market × Year', `${E(lab[1])} · ${E(lab[2])} · click a cell for those IPOs on Performance`, (needsPerf(k) ? building(lab[1]) : '') + t,
      ul(['Rows are markets (every market, whatever the market control says — it highlights the selected one), columns the listing year; Total is the row or column as a whole.',
        'The wash deepens with the value inside this metric only: an accent wash for sizes and counts, green / red around the centre for returns (0) and % above offer (50%).',
        'Medians, never means; n under each median is the number of IPOs with the figure. ' + (S.scope === 'inst' ? 'Institutional scope: SPACs, SME / GEM / KONEX boards, FPOs, second listings and sub-$25M deals are left out.' : 'All listings: SPACs, SME boards and micro deals are in.')]));
  }
  const SEGC = { US: 'var(--seg-crv)', IN: 'var(--seg-qua)', HK: 'var(--seg-rate)', JP: 'var(--seg-val)', TW: 'var(--seg-ret)', KR: 'var(--seg-brd)', CN: 'var(--seg-eco)' };
  function quarterly(R) {
    const cy = curYear(), cq = Math.floor(new Date(today()).getUTCMonth() / 3), qs = [];
    for (let y = Y0; y <= cy; y++) for (let q = 0; q < 4; q++) { if (y === cy && q > cq) break; qs.push([y, q]); }
    const agg = new Map(qs.map(([y, q]) => [y * 4 + q, { n: 0, usd: 0, by: {} }]));
    for (const j of R) { const m = +j.list.slice(5, 7) - 1, c = agg.get(j.y * 4 + Math.floor(m / 3)); if (!c) continue; c.n++; if (fin(j.deal)) { c.usd += j.deal; c.by[j.cc] = (c.by[j.cc] || 0) + j.deal; } }
    const vals = qs.map(([y, q]) => agg.get(y * 4 + q)), mx = Math.max(...vals.map(c => c.usd), 1), mn = Math.max(...vals.map(c => c.n), 1);
    if (!R.length) return sect('ipo-hq', 'Quarterly issuance', '$ raised per quarter, deal count as the line', `<div class="bf-empty">No IPO to chart.</div>`);
    const stack = S.market === 'ALL';
    const bars = qs.map(([y, q], i) => {
      const c = vals[i], h = c.usd / mx * 100, part = y === cy && q === cq;
      const segs = stack ? CCS.filter(cc => c.by[cc]).map(cc => `<i style="height:${(c.by[cc] / mx * 84).toFixed(2)}%;background:${SEGC[cc]}"></i>`).join('') : `<i style="height:${(h * 0.84).toFixed(2)}%"></i>`;
      return `<div class="ipo-qb"${tip('Q' + (q + 1) + ' ' + y + (part ? ' to date' : '') + ': ' + usd(c.usd) + ' raised in ' + plural(c.n, 'IPO') + (stack ? ' · ' + CCS.filter(cc => c.by[cc]).map(cc => MSHORT[cc] + ' ' + usd(c.by[cc])).join(', ') : ''))}>` +
        `<span class="ipo-qs">${segs}<span class="ipo-qv">${c.usd ? E(usd(c.usd)) : ''}</span></span><span class="ipo-qx">${q === 0 ? '<b>' + y + '</b>' : 'Q' + (q + 1)}</span><span class="ipo-qn">${num(c.n, 0)}</span></div>`;
    }).join('');
    const pts = vals.map((c, i) => ((i + 0.5) / vals.length * 100).toFixed(2) + ',' + (100 - c.n / mn * 80).toFixed(2)).join(' ');
    const line = `<svg class="ipo-qline" viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true"><polyline points="${pts}" fill="none" vector-effect="non-scaling-stroke"/></svg>`;
    const key = stack ? `<span class="ipo-qkey">${CCS.map(cc => `<span><i style="background:${SEGC[cc]}"></i>${E(MSHORT[cc])}</span>`).join('')}<span><i class="ipo-qkl"></i>deal count</span></span>` : `<span class="ipo-qkey"><span><i class="ipo-qkl"></i>deal count (the number under each quarter)</span></span>`;
    return sect('ipo-hq', 'Quarterly issuance', `$ raised per quarter${stack ? ', stacked by market' : ''} · values on the bars · the line and the row under the axis are deal counts ${key}`,
      `<div class="ipo-qc" role="img" aria-label="${E('money raised per quarter since ' + Y0 + '; busiest quarter ' + usd(mx))}" style="grid-template-columns:repeat(${qs.length},minmax(0,1fr))">${bars}${line}</div>`);
  }
  function sectorYear(R) {
    const k = S.hm, ys = YEARS(), cols = ys.concat(['T']), skey = j => j.kind === 'spac' ? 'SPAC' : j.sec;
    const idx = new Map();
    for (const j of R) for (const a of [skey(j), 'ALL']) for (const b of [j.y, 'T']) { const key = a + '|' + b; if (!idx.has(key)) idx.set(key, []); idx.get(key).push(j); }
    const secs = GICS.filter(s => idx.has(s + '|T')).concat(idx.has('SPAC|T') ? ['SPAC'] : []);
    if (!secs.length) return sect('ipo-hsy', 'Sector × Year', mktTxt(), `<div class="bf-empty">No IPO to tabulate.</div>`);
    const rowKeys = secs.map(s => [s, E(s)]).concat([['ALL', 'All sectors']]);
    const t = mxTable('ipo-mxs', rowKeys, cols, (rk, c) => idx.get(rk + '|' + c) || [], k, { corner: 'Sector ╲ Year', rowName: rk => rk === 'ALL' ? 'All sectors' : rk,
      click: (rk, c) => rk === 'SPAC' ? coLink(S.market, c, 'sc:all;f:co.kind==SPAC') : rk === 'ALL' ? coLink(S.market, c) : coLink(S.market, c, 'f:co.sec==' + rk) });
    const lab = HMS.find(h => h[0] === k);
    return sect('ipo-hsy', 'Sector × Year', `${E(mktTxt())} · ${E(lab[1])} · click a cell for that sector and year on Performance`, (needsPerf(k) ? building(lab[1]) : '') + t);
  }
  function valuation(R) {
    const rs = R.filter(j => fin(j.psIpo) && j.psIpo > 0);
    if (!K.J.perfRows || !rs.length) return sect('ipo-hval', 'Valuation at IPO', 'median P/S at IPO by sector and year', building('P/S at IPO (value at IPO ÷ the last fiscal year\'s revenue)'));
    const ys = YEARS(), cols = ys.concat(['T']), idx = new Map();
    for (const j of rs) for (const a of [j.sec, 'ALL']) for (const b of [j.y, 'T']) { const key = a + '|' + b; if (!idx.has(key)) idx.set(key, []); idx.get(key).push(j); }
    const secs = GICS.filter(s => idx.has(s + '|T'));
    const all = []; for (const s of secs) for (const c of ys) { const g = idx.get(s + '|' + c); if (g) all.push(median(g.map(j => j.psIpo))); }
    const mx = Math.max(...all.filter(fin), 1);
    const head = `<tr><th class="ipo-mx-c">Sector ╲ Year</th>` + cols.map(c => `<th>${c === 'T' ? 'Total' : E(yLab(c))}</th>`).join('') + `</tr>`;
    const body = secs.concat(['ALL']).map(s => `<tr class="${s === 'ALL' ? 'ipo-mx-all' : ''}"><th class="ipo-mx-r">${E(s === 'ALL' ? 'All sectors' : s)}</th>` + cols.map(c => {
      const g = idx.get(s + '|' + c) || [];
      if (!g.length) return `<td class="ipo-mc ipo-mc0"><span class="muted">·</span></td>`;
      const v = median(g.map(j => j.psIpo)), w = c === 'T' || s === 'ALL' ? 'ipo-mc-tot' : 'ipo-w' + Math.max(1, Math.min(5, Math.ceil(Math.sqrt(v / mx) * 5)));
      return `<td class="ipo-mc ${w}"${tip((s === 'ALL' ? 'All sectors' : s) + ' · ' + (c === 'T' ? 'every year' : yLab(c)) + ': median P/S at IPO ' + mult(v) + ' over ' + plural(g.length, 'IPO') + ' with revenue')}><b>${E(mult(v))}</b><small>n ${num(g.length, 0)}</small></td>`;
    }).join('') + `</tr>`).join('');
    return sect('ipo-hval', 'Valuation at IPO', `${E(mktTxt())} · median P/S at IPO (value at IPO ÷ the last fiscal year's revenue) · only IPOs with revenue · n in each cell`,
      `<div class="ipo-twrap ipo-mxw"><table class="ipo-mx" id="ipo-mxv"><thead>${head}</thead><tbody>${body}</tbody></table></div>`);
  }
  const BANDS = [['<300M', 'under $300M', 0, 3e8], ['300M-2B', '$300M–2B', 3e8, 2e9], ['2-10B', '$2–10B', 2e9, 1e10], ['>10B', 'over $10B', 1e10, Infinity]];
  function sizeMix(R) {
    const ys = YEARS(), cols = ys.concat(['T']);
    const band = j => fin(j.valIpo) ? BANDS.find(b => j.valIpo >= b[2] && j.valIpo < b[3]) : null;
    const idx = new Map();
    for (const j of R) { const b = band(j); if (!b) continue; for (const yy of [j.y, 'T']) { const key = b[0] + '|' + yy; if (!idx.has(key)) idx.set(key, []); idx.get(key).push(j); } }
    let mx = 1;
    for (const b of BANDS) for (const y of ys) mx = Math.max(mx, (idx.get(b[0] + '|' + y) || []).length);
    const head = `<tr><th class="ipo-mx-c">Value at IPO ╲ Year</th>` + cols.map(c => `<th>${c === 'T' ? 'Total' : E(yLab(c))}</th>`).join('') + `</tr>`;
    const body = BANDS.map(b => `<tr><th class="ipo-mx-r">${E(b[1])}</th>` + cols.map(c => {
      const g = idx.get(b[0] + '|' + c) || [];
      if (!g.length) return `<td class="ipo-mc ipo-mc0"><span class="muted">·</span></td>`;
      const ms = median(g.map(j => j.since)), w = c === 'T' ? 'ipo-mc-tot' : 'ipo-w' + Math.max(1, Math.min(5, Math.ceil(Math.sqrt(g.length / mx) * 5)));
      const lo = b[2], hi = b[3] === Infinity ? '' : b[3];
      return `<td class="ipo-mc ${w}" data-ipo-set="${E(coLink(S.market, c, 'f:co.vipo=' + lo + '..' + hi))}" tabindex="0"${tip(b[1] + ' · ' + (c === 'T' ? 'every year' : yLab(c)) + ': ' + plural(g.length, 'IPO') + ', median since offer ' + sp(ms) + ' — click for them on Performance')}><b>${num(g.length, 0)}</b><small class="${ink(ms)}">${E(sp(ms))}</small></td>`;
    }).join('') + `</tr>`).join('');
    const est = R.some(j => j.valSrc === 'est');
    return sect('ipo-hsize', 'Size mix', `${E(mktTxt())} · value-at-IPO bands × year · count, and the median since-offer return under it${est ? ' · ≈ values estimated until the aftermarket file lands' : ''}`,
      `<div class="ipo-twrap ipo-mxw"><table class="ipo-mx" id="ipo-mxz"><thead>${head}</thead><tbody>${body}</tbody></table></div>`);
  }
  function largest(R) {
    const ys = YEARS(), rows = [];
    for (const y of ys) rows.push(...R.filter(j => j.y === y && fin(j.deal)).sort((a, b) => b.deal - a.deal).slice(0, 5));
    const cols = [
      { k: 'co', lab: 'Company', t: 'text', id: true, d0: 'asc', get: j => j.nm, html: nameCell },
      colKind,
      { k: 'mkt', lab: 'Market', t: 'text', get: j => MSHORT[j.cc] || 'Other', fv: j => K.mktFv(j.cc, j.ex, j.board), fg: K.MKT_FG, html: j => E(MSHORT[j.cc] || 'Other') + (j.ex ? ` <span class="muted">${E(j.ex)}</span>` : '') },
      { k: 'list', lab: 'Listed', t: 'date', get: j => j.list, html: j => E(fmtDY(j.list)) },
      { k: 'raised', lab: 'Raised', t: 'num', u: 'usd', cls: 'num', pre: K.PRE_USD, get: j => j.deal, html: j => moneyCell(j.deal) },
      { k: 'vipo', lab: 'Value at IPO', t: 'num', u: 'usd', cls: 'num', pre: K.PRE_VAL, get: j => j.valIpo, html: j => valCell(j.valIpo, j, 'ipo') },
      { k: 'd1', lab: 'Day 1', t: 'num', u: 'pct', cls: 'num', pre: K.PRE_RET, get: j => j.d1, html: j => retCell(j.d1, 'first close ÷ offer − 1', { why: 'no day-1 close from the source or TradingView' }) },
      { k: 'since', lab: 'Since offer', t: 'num', u: 'pct', cls: 'num', pre: K.PRE_RET, get: j => j.since, html: sinceCell },
      { k: 'x', lab: 'vs index', t: 'num', u: 'pct', cls: 'num', get: j => j.x, html: j => retCell(j.x, 'wealth relative vs ' + K.idxLabel(j.cc, j.board) + ' over the same dates', { why: K.J.perfRows ? 'no index comparison for this listing' : 'aftermarket analytics are building' }) },
      { k: 'tv', lab: 'TV', t: 'text', nof: true, get: j => j.tv, html: j => tvA(j.tv) },
    ];
    const t = dtable({ id: 'lg', cols, rows, key: j => j.id, unit: 'deals', sort: { k: 'raised', dir: 'desc' }, group: j => j.y, groupOrder: ys.slice().reverse(),
      groupHead: (y, rs) => `<b>${E(yLab(y))}</b> <span class="muted">· top ${rs.length} by $ raised</span>`, tvRow: j => j.tv || null, empty: 'No sized deal to rank.' });
    return sect('ipo-hlg', 'Largest deals per year', `${E(mktTxt())} · the five biggest each year with what they did since`, t);
  }
  function league(R) {
    const open = !!S.fold.bk, m = new Map();
    for (const j of R) for (const b of j.lead) { const c = m.get(b) || { b, n: 0, usd: 0, d1: [], mk: new Set() }; c.n++; if (fin(j.deal)) c.usd += j.deal; if (fin(j.d1)) c.d1.push(j.d1); c.mk.add(MSHORT[j.cc] || 'Other'); m.set(b, c); }
    const rows = [...m.values()].sort((a, b) => b.usd - a.usd || b.n - a.n).slice(0, 60);
    const body = open ? dtable({ id: 'bk', rows, key: c => c.b, unit: 'banks', sort: { k: 'usd', dir: 'desc' }, limit: 20, empty: 'No lead-manager data for this market (the US history carries almost none).', cols: [
      { k: 'b', lab: 'Bookrunner', t: 'text', id: true, d0: 'asc', get: c => c.b, html: c => `<b>${E(c.b)}</b>` },
      { k: 'n', lab: 'Deals', t: 'num', u: 'int', cls: 'num', get: c => c.n, html: c => E(num(c.n, 0)) },
      { k: 'usd', lab: '$ raised (full credit)', t: 'num', u: 'usd', cls: 'num', get: c => c.usd || null, html: c => moneyCell(c.usd || null), tip: 'each lead manager is credited with the whole deal' },
      { k: 'd1', lab: 'Median day 1', t: 'num', u: 'pct', cls: 'num', get: c => median(c.d1), html: c => retCell(median(c.d1), 'median day 1 of ' + plural(c.d1.length, 'deal') + ' with a first close') },
      { k: 'mk', lab: 'Markets', t: 'text', get: c => [...c.mk], html: c => E([...c.mk].join(', ')) }] }) : '';
    return `<section class="ipo-sec" id="ipo-hbk"><div class="ipo-sh"><button class="ipo-foldb" id="ipo-hb-bk" data-ipo-set="fold:bk" aria-expanded="${open}">${open ? '▾' : '▸'} Bookrunner league table <b>${num(m.size, 0)}</b></button><span class="ipo-leg">${E(mktTxt())} · lead managers by $ raised, full credit · markets that publish managers</span></div>${body}</section>`;
  }
  function basketSvg(b, lab, W, H, small) {
    const n = b.dates.length, ip = b.ipo.map(v => fin(v) ? v : null), ix = Array.isArray(b.index) ? b.index.map(v => fin(v) ? v : null) : [];
    const all = ip.concat(ix).filter(fin), lo = Math.min(...all, 100), hi = Math.max(...all, 100), P = small ? 3 : 6;
    const X = i => (P + i / Math.max(1, n - 1) * (W - 2 * P)).toFixed(1), Y = v => (H - P - (v - lo) / ((hi - lo) || 1) * (H - 2 * P)).toFixed(1);
    const path = a => a.map((v, i) => fin(v) ? X(i) + ',' + Y(v) : null).filter(Boolean).join(' ');
    const last = a => { for (let i = a.length - 1; i >= 0; i--) if (fin(a[i])) return a[i]; return null; };
    const yt = small ? '' : [lo, 100, hi].map(v => `<text x="${W - 2}" y="${Y(v)}" class="ipo-ax" text-anchor="end">${num(v, 0)}</text>`).join('');
    const xt = small ? '' : [0, Math.floor((n - 1) / 2), n - 1].map(i => `<text x="${X(i)}" y="${H + 12}" class="ipo-ax" text-anchor="${i === 0 ? 'start' : i === n - 1 ? 'end' : 'middle'}">${E(fmtDY(str(b.dates[i])))}</text>`).join('');
    return { lp: last(ip), li: last(ix), svg: `<svg class="ipo-bas${small ? ' ipo-bas-s' : ''}" viewBox="0 0 ${W} ${H + (small ? 0 : 16)}" role="img" aria-label="${E('IPO basket ' + num(last(ip), 0) + ' vs ' + lab + ' ' + num(last(ix), 0) + ', rebased to 100')}">` +
      `<line x1="${P}" x2="${W - P}" y1="${Y(100)}" y2="${Y(100)}" class="ipo-zero"/>${yt}${xt}` + (ix.length ? `<polyline points="${path(ix)}" class="ipo-bas-i"/>` : '') + `<polyline points="${path(ip)}" class="ipo-bas-p"/></svg>` };
  }
  function basket() {
    const B = K.perfPart('basket'), bench = K.perfPart('bench') || {};
    const ok = b => b && Array.isArray(b.dates) && Array.isArray(b.ipo) && b.dates.length >= 2;
    const lab = cc => (bench[cc] && bench[cc].label) || IDX[cc] || 'the local index';
    const legend0 = 'weekly equal-weight basket of the trailing 24 months\' institutional IPOs (entered at the first close) against the local index, both rebased to 100';
    if (!B) return sect('ipo-hbas', 'IPO basket vs index', legend0, building('The IPO basket'));
    if (S.market !== 'ALL') {
      const b = B[S.market] || B[MNAME[S.market]];
      if (!ok(b)) return sect('ipo-hbas', 'IPO basket vs index', legend0, building('The IPO basket for ' + MNAME[S.market]));
      const g = basketSvg(b, lab(S.market), 640, 180, false);
      return sect('ipo-hbas', 'IPO basket vs index', `${E(MNAME[S.market])} · ${E(legend0)} · <b>IPOs ${E(num(g.lp, 0))}</b> vs <b class="ipo-cvo">${E(lab(S.market))} ${E(num(g.li, 0))}</b>`, `<div class="ipo-basw">${g.svg}</div>`);
    }
    const cells = CCS.filter(cc => ok(B[cc])).map(cc => {
      const g = basketSvg(B[cc], lab(cc), 240, 70, true), rel = fin(g.lp) && fin(g.li) ? g.lp / g.li - 1 : null;
      return `<button class="ipo-basc" data-ipo-set="m:${cc}"${tip(MNAME[cc] + ': IPO basket ' + num(g.lp, 0) + ' vs ' + lab(cc) + ' ' + num(g.li, 0) + ' (rebased to 100 in ' + str(B[cc].dates[0]).slice(0, 4) + ') — click for ' + MNAME[cc])}>` +
        `<span class="ipo-basc-h"><span class="ipo-flag">${flag(cc)}</span>${E(MSHORT[cc])} <b>${E(num(g.lp, 0))}</b> <span class="muted">vs</span> <b class="ipo-cvo">${E(num(g.li, 0))}</b> <span class="${ink(rel)}">${E(sp(rel))}</span></span>${g.svg}</button>`;
    }).join('');
    return sect('ipo-hbas', 'IPO basket vs index', `every market · ${E(legend0)} · <b>accent</b> = IPOs, <span class="ipo-cvo">dashed</span> = the index · click a market for its chart`,
      cells ? `<div class="ipo-basg">${cells}</div>` : building('The IPO basket'));
  }
  function pageHistory() {
    const H = K.FEEDS.hist;
    if (H.data === undefined || H.loading) return loading('Loading the five-year history…');
    if (H.data === null) return missing();
    const Rall = base({ noMarket: true }), R = base();
    return histVerdict(R) + marketYear(Rall) + quarterly(R) + sectorYear(R) + valuation(R) + sizeMix(R) + largest(R) + league(R) + basket();
  }

  /* ─────────────────────────── PERFORMANCE ─────────────────────────── */
  const inCo = (j, co, t) => co === 'all' ? true : co === 'l12m' ? (t - parseD(j.list)) / DAY < 365 && (t - parseD(j.list)) >= 0 : j.y === +co;
  const coLab = co => co === 'all' ? 'IPOs since ' + Y0 : co === 'l12m' ? 'The last 12 months\' IPOs' : 'Class of ' + co + (+co === curYear() ? ' (to date)' : '');
  const HZ = [['d1', 'Day 1'], ['1w', '1W'], ['1m', '1M'], ['3m', '3M'], ['6m', '6M'], ['1y', '1Y'], ['18m', '18M'], ['2y', '2Y'], ['3y', '3Y']];
  function cohortKey(co) { return (S.market === 'ALL' ? 'ALL' : S.market) + '|' + (co === 'all' ? 'ALL' : co === 'l12m' ? 'L12M' : co) + '|' + S.scope; }
  /* multiples over 1,000× are tiny-revenue artefacts (2.77M× on one STAR name): print them capped */
  const multC = x => fin(x) && x >= 1000 ? '>1,000×' : mult(x);
  /* survivorship: rows with no price at all (delisted, not on TradingView, recycled ticker) are not in any return */
  const gone = rs => rs.filter(j => j.px === 'delisted' || j.px === 'no_tv' || j.px === 'reused').length;
  function cohort(co) {
    const C = K.perfPart('cohorts');
    if (!C) return null;
    const k = cohortKey(co);
    return C[k] || C[k.toUpperCase()] || C[k.replace('|inst', '|INST').replace('|all', '|ALL')] || null;
  }
  function perfVerdict(rs, co, filt) {
    const both = rs.filter(j => fin(j.valIpo) && fin(j.valNow)), vi = sum(both.map(j => j.valIpo)), vn = sum(both.map(j => j.valNow));
    const sn = rs.map(j => j.since).filter(fin), ms = median(sn), raised = sum(rs.map(j => j.deal));
    const bs = rs.map(j => j.b).filter(fin), mb = median(bs);
    const below = sn.length ? sn.filter(v => v < 0).length / sn.length : null, dbl = sn.length ? sn.filter(v => v >= 1).length / sn.length : null;
    const unck = rs.some(j => fin(j.since) && !j.sinceOk);
    const ctx = [mktTxt(), scopeTxt()].concat(filt).join(', ');
    if (!rs.length) return `<div class="ipo-verdict">${typeof bfVerdict === 'function' ? bfVerdict('flat', E(coLab(co)) + ' (' + E(ctx) + '): no IPO passes the filters.', '') : ''}</div>`;
    const head = `<b>${E(coLab(co))}</b> <span class="muted">(${E(ctx)})</span>: ${plural(rs.length, 'IPO')} raised <b>${E(usd(raised))}</b>` +
      (both.length ? ` at a combined <b>${E(usd(vi))}</b> value; worth <b>${E(usd(vn))}</b> today (<span class="${ink(vn - vi)}">${E(sp(vi ? vn / vi - 1 : null))}, ${E(usd(vn - vi))}</span>)` + (both.length < rs.length ? ` <span class="muted">over the ${num(both.length, 0)} valued both ways</span>` : '') : '') +
      `. Median since offer <b class="${ink(ms)}">${E(sp(ms))}</b>${unck ? '<sup>*</sup>' : ''}` + (fin(mb) ? ` vs ${E(S.market === 'ALL' ? 'the local indices' : IDX[S.market])} <b class="${ink(mb)}">${E(sp(mb))}</b> over the same windows` : '') +
      (fin(below) ? `; ${E(pc(below))} below offer; ${E(pc(dbl))} doubled` : '') + '.' +
      (gone(rs) ? ` <span class="muted"${tip('survivorship: a delisted IPO was acquired (often at a premium) or failed (often near zero); without a last price it is in no return, so the medians describe the survivors')}>Returns cover the ${num(sn.length, 0)} of ${num(rs.length, 0)} with a price — ${num(gone(rs), 0)} delisted or not on TradingView are left out.</span>` : '');
    const tone = !fin(ms) ? 'flat' : ms > 0.05 ? 'bull' : ms < -0.05 ? 'bear' : 'warn';
    return `<div class="ipo-verdict" id="ipo-cverdict">${typeof bfVerdict === 'function' ? bfVerdict(tone, head, unck ? '* includes since-offer returns read from the history that are not split-checked yet' : '') : ''}</div>`;
  }
  function tiles(rs) {
    const both = rs.filter(j => fin(j.valIpo) && fin(j.valNow)), vi = sum(both.map(j => j.valIpo)), vn = sum(both.map(j => j.valNow)), mxv = Math.max(vi, vn, 1);
    const sn = rs.map(j => j.since).filter(fin), xs = rs.map(j => j.x).filter(fin), dd = rs.map(j => j.dd).filter(fin), sized = rs.filter(j => fin(j.deal));
    const t = (lab, val, sub, tp, cls) => `<div class="ipo-tile"${tip(tp)}><i>${E(lab)}</i><b class="${cls || ''}">${val}</b><small>${sub}</small></div>`;
    const bars = `<span class="ipo-vbar"><span><i style="width:${(vi / mxv * 100).toFixed(1)}%"></i><em>at IPO ${E(usd(vi))}</em></span><span><i class="${vn >= vi ? 'pos' : 'neg'}" style="width:${(vn / mxv * 100).toFixed(1)}%"></i><em>now ${E(usd(vn))}</em></span></span>`;
    return `<div class="ipo-tiles" id="ipo-tiles">` +
      t('Raised', E(usd(sum(sized.map(j => j.deal)))), 'n ' + num(sized.length, 0) + ' of ' + num(rs.length, 0), 'Σ deal size in USD') +
      `<div class="ipo-tile ipo-tile-w"${tip('Σ value at IPO → Σ value now, over the ' + both.length + ' IPOs valued both ways')}><i>Value at IPO → now</i><b class="${ink(vn - vi)}">${E(sp(vi ? vn / vi - 1 : null))}</b>${bars}</div>` +
      t('Median since offer', E(sp(median(sn))), 'n ' + num(sn.length, 0) + ' of ' + num(rs.length, 0), 'last close ÷ (offer × split factor) − 1, the median; IPOs without a price (' + gone(rs) + ' delisted or not on TradingView) are left out', ink(median(sn))) +
      (xs.length ? t('Median vs index', E(sp(median(xs))), 'n ' + num(xs.length, 0), 'wealth relative vs the local index over the same dates, the median', ink(median(xs))) : t('Median vs index', '—', 'building', 'needs the aftermarket file (index series)')) +
      t('% above offer', E(pc(sn.length ? sn.filter(v => v > 0).length / sn.length : null)), 'n ' + num(sn.length, 0) + ' of ' + num(rs.length, 0), 'share trading above the offer now, of the IPOs that still have a price') +
      (dd.length ? t('Median peak → now', E(sp(median(dd))), 'n ' + num(dd.length, 0), 'last ÷ highest close since listing − 1, the median', 'bear') : t('Median peak → now', '—', 'building', 'needs the aftermarket file (daily bars)')) + `</div>`;
  }
  function pathChart(rs, co, filtered) {
    const pts = HZ.map(([k, lab]) => {
      const v = rs.map(j => k === 'd1' ? j.d1 : (j.r ? j.r[k] : null)).filter(fin);
      return { k, lab, n: v.length, p25: quant(v, 0.25), p50: quant(v, 0.5), p75: quant(v, 0.75) };
    });
    if (!K.J.perfRows || pts.slice(1).every(p => !p.n)) return sect('ipo-path', 'Return path', 'median and inter-quartile band of the return vs offer after listing', building('The return path (1W … 3Y, split-corrected)'));
    const C = filtered ? null : cohort(co), bench = HZ.map(([k]) => { const p = C && C.path ? (C.path[k === 'd1' ? '0' : k] || C.path[k]) : null; return Array.isArray(p) && fin(p[3]) ? p[3] : null; });
    const shown = pts.map((p, i) => [p, i]).filter(([p]) => p.n >= 3);
    const vals = shown.flatMap(([p, i]) => [p.p25, p.p75, bench[i]]).filter(fin).concat([0]);
    const lo = Math.min(...vals), hi = Math.max(...vals), W = 640, H = 190, P = 18;
    const X = i => (P + i / (HZ.length - 1) * (W - 2 * P)).toFixed(1), Y = v => (P + (hi - v) / ((hi - lo) || 1) * (H - 2 * P)).toFixed(1);
    const band = shown.map(([p, i]) => X(i) + ',' + Y(p.p75)).concat(shown.slice().reverse().map(([p, i]) => X(i) + ',' + Y(p.p25))).join(' ');
    const med = shown.map(([p, i]) => X(i) + ',' + Y(p.p50)).join(' ');
    const bl = bench.map((v, i) => fin(v) ? X(i) + ',' + Y(v) : null).filter(Boolean).join(' ');
    const labels = shown.map(([p, i]) => `<circle cx="${X(i)}" cy="${Y(p.p50)}" r="3" class="ipo-pt"/><text x="${X(i)}" y="${(+Y(p.p50) - 7).toFixed(1)}" class="ipo-pl" text-anchor="middle">${E(sp(p.p50))}</text>`).join('');
    const xs = HZ.map(([, lab], i) => `<text x="${X(i)}" y="${H + 4}" class="ipo-ax" text-anchor="middle">${E(lab)}</text><text x="${X(i)}" y="${H + 16}" class="ipo-ax ipo-axn" text-anchor="middle">n ${num(pts[i].n, 0)}</text>`).join('');
    const svg = `<svg class="ipo-pathc" viewBox="0 0 ${W} ${H + 20}" role="img" aria-label="${E('median return vs offer after listing: ' + shown.map(([p]) => p.lab + ' ' + sp(p.p50)).join(', '))}">` +
      `<line x1="${P}" x2="${W - P}" y1="${Y(0)}" y2="${Y(0)}" class="ipo-zero"/><text x="2" y="${Y(0)}" class="ipo-ax">0%</text>` +
      (band ? `<polygon points="${band}" class="ipo-iqr"/>` : '') + (bl ? `<polyline points="${bl}" class="ipo-bench"/>` : '') + `<polyline points="${med}" class="ipo-med"/>${labels}${xs}</svg>`;
    const ix = S.market === 'ALL' ? 'the local indices' : IDX[S.market];
    return sect('ipo-path', 'Return path', `median return vs offer at each horizon, the band is the middle half (p25–p75), n under each${bl ? ` · <span class="ipo-cvo">dashed: ${E(ix)}'s median over the same windows</span>` : ''}`,
      `<div class="ipo-pathw">${svg}</div>`, ul(['Horizons are trading days after listing: 1W 5, 1M 21, 3M 63, 6M 126, 1Y 252, 18M 378, 2Y 504, 3Y 756 — split- and bonus-corrected, against the offer.',
        'Only IPOs old enough for a horizon count at it, so n falls to the right. The index line comes from the precomputed cohort and shows only when no column filter narrows the cohort.']));
  }
  function grow(rs) {
    const g = rs.filter(j => fin(j.revX) && j.revX > 0 && fin(j.psIpo) && j.psIpo > 0 && fin(j.psNow) && j.psNow > 0);
    if (!K.J.perfRows || !g.length) return sect('ipo-grow', 'Grow into it?', 'did revenue grow into the price, or did the multiple collapse', building('Revenue × and P/S at IPO → now'));
    const lnR = median(g.map(j => Math.log(j.revX))), lnM = median(g.map(j => Math.log(j.psNow / j.psIpo)));
    const ex = g.filter(j => j.valSrc === 'exact' && j.valNote !== 'shares_up' && fin(j.valIpo) && fin(j.valNow) && fin(j.since) && j.since > -1);
    const lnS = ex.length >= 5 ? median(ex.map(j => Math.log((j.valNow / j.valIpo) / (1 + j.since)))) : null;
    const parts = [['revenue', Math.exp(lnR) - 1], ['multiple', Math.exp(lnM) - 1]].concat(fin(lnS) ? [['dilution', Math.exp(-lnS) - 1]] : []);
    const net = Math.exp(lnR + lnM - (fin(lnS) ? lnS : 0)) - 1, mx = Math.max(...parts.map(p => Math.abs(p[1])), 1e-9);
    const rowsH = parts.map(([lab, v]) => `<div class="ipo-gr"${tip(lab === 'dilution' ? 'change in shares outstanding since the IPO; negative = new shares diluted each holder. Exact only for US deals with Nasdaq share counts; other markets assume no change (' + ex.length + ' IPOs here)' : lab === 'revenue' ? 'median revenue × since IPO (TTM now ÷ the last fiscal year before listing)' : 'median P/S now ÷ P/S at IPO')}><span>${E(lab)}</span><span class="ipo-grb"><i class="${v >= 0 ? 'pos' : 'neg'}" style="width:${(Math.abs(v) / mx * 50).toFixed(1)}%"></i></span><b class="${ink(v)}">${E(sp(v))}</b></div>`).join('');
    const legend = `${plural(g.length, 'IPO')} with revenue · median revenue <b>${E(mult(Math.exp(lnR)))}</b> since IPO · median P/S <b>${E(mult(median(g.map(j => j.psIpo))))}</b> at IPO → <b>${E(mult(median(g.map(j => j.psNow))))}</b> now`;
    return sect('ipo-grow', 'Grow into it?', legend, `<div class="ipo-grw">${rowsH}<div class="ipo-gr ipo-gr-net"${tip('revenue × multiple ÷ share count, each the median of its log — the median company\'s price path explained')}><span>≈ price</span><span class="ipo-grb"></span><b class="${ink(net)}">${E(sp(net))}</b></div></div>`,
      ul(['Value now ÷ value at IPO = revenue × × (P/S now ÷ P/S at IPO). The price return also divides by the change in shares outstanding — dilution: negative = new shares diluted each holder; exact only for US deals with Nasdaq share counts, other markets assume no change.',
        'Each bar is the median of its own log, so the parts multiply to the bottom line for a typical company; they need not equal the median since-offer return exactly.']));
  }
  function shortlists(rs) {
    const vc = rs.filter(j => fin(j.valChg)), sn = rs.filter(j => fin(j.since));
    const lists = [['Value created', '$', vc.filter(j => j.valChg > 0).sort((a, b) => b.valChg - a.valChg)], ['Value destroyed', '$', vc.filter(j => j.valChg < 0).sort((a, b) => a.valChg - b.valChg)],
      ['Best since offer', '%', sn.slice().sort((a, b) => b.since - a.since)], ['Worst since offer', '%', sn.slice().sort((a, b) => a.since - b.since)]];
    const col = ([title, u, xs]) => {
      const top = xs.slice(0, 8), pk = Math.max(...top.map(j => Math.abs(u === '$' ? j.valChg : j.since)), 1e-9);
      return `<div class="ipo-sl-col"><div class="ipo-sl-h"><b>${E(title)}</b> <span class="muted">${u === '$' ? 'value now − value at IPO' : 'since offer'}</span></div>` + (top.length ? top.map((j, i) => {
        const v = u === '$' ? j.valChg : j.since, txt = u === '$' ? usd(v) : sp(v);
        const inner = `<span class="ipo-rk-i">${i + 1}</span><span class="ipo-rk-nm"><span class="ipo-flag">${flag(j.cc)}</span> <b>${E(j.nm)}</b> <small class="muted">${E([j.tk, String(j.y)].filter(Boolean).join(' · '))}</small></span>` +
          `<span class="ipo-rk-v"><span class="ipo-rk-bar"><i class="${v >= 0 ? 'pos' : 'neg'}" style="width:${Math.max(3, Math.abs(v) / pk * 100).toFixed(1)}%"></i></span><b class="${ink(v)}">${E(txt)}</b></span>`;
        return j.tv ? `<a class="ipo-rk" href="${E(tvHref(j.tv))}" target="_blank" rel="noopener noreferrer"${tip(j.nm + ' — ' + txt + ' · open ' + j.tv + ' on TradingView')}>${inner}</a>` : `<div class="ipo-rk"${tip(j.nm + ' — no TradingView symbol')}>${inner}</div>`;
      }).join('') : `<div class="bf-empty">Nothing to rank.</div>`) + `</div>`;
    };
    return sect('ipo-short', 'Shortlists', 'biggest value created and destroyed in $, best and worst since offer · a line opens TradingView', `<div class="ipo-sl">${lists.map(col).join('')}</div>`);
  }
  const PRE_DCH = [['value created', { lo: 0 }], ['value destroyed', { hi: 0 }], ['−$1B or worse', { hi: -1e9 }]];
  function detail(j) {
    const bits = [['Listed', fmtDY(j.list) + (j.ex ? ' · ' + j.ex + (j.board && j.board !== 'main' ? ' ' + j.board : '') : '')], ['Offer', K.price(j.offer, j.ccy)], ['Kind', KIND[j.kind] || j.kind],
      ['Split factor', fin(j.split) ? num(j.split, 3) : '—'], ['Peak', fin(j.peak) ? sp(j.peak) + (j.peakAt ? ' on ' + fmtDY(j.peakAt) : '') : '—'],
      ['Days above offer', fin(j.above) ? pc(j.above) : '—'], ['Lock-up', j.lockup ? fmtDY(j.lockup) + ' (' + (j.lockSrc === 'exact' ? 'exact' : 'rule est.' + (j.lockConf ? ', ' + j.lockConf + ' confidence' : '')) + ')' + (j.lockEv ? ' · ' + j.lockEv : '') : '—'], [K.QUIET_LAB, j.quiet ? fmtDY(j.quiet) : '—'],
      ['Secondary', fin(j.secPct) ? pc(j.secPct) + ' of the deal' : '—'], ['Revenue FY', j.revFy || '—'], ['Value at IPO', j.valSrc ? (j.valSrc === 'est' ? 'estimated (no aftermarket row yet)' : j.valSrc === 'rejected' ? 'left out — fails the sanity check' : j.valSrc) : '—'],
      ['Prices', j.px || (j.sinceOk ? 'ok' : 'history only — not split-checked')], ['Day 1 source', j.d1src || '—'], ['Managers', j.lead.length ? j.lead.slice(0, 4).join(', ') + (j.lead.length > 4 ? ' +' + (j.lead.length - 4) : '') : '—']];
    const btip = k => k === K.QUIET_LAB ? K.QUIET_TIP : k === 'Lock-up' && j.lockup && j.lockSrc !== 'exact' ? (j.lockEv ? j.lockEv + ' — ' : '') + K.ruleTip(j.lockSrc, j.lockConf) : '';
    return `<div class="ipo-strip1">${bits.map(([k, v]) => `<span${tip(btip(k))}><i>${E(k)}</i> ${E(v)}</span>`).join('')}${j.tv ? `<a href="${E(tvHref(j.tv))}" target="_blank" rel="noopener noreferrer">TradingView ↗</a>` : ''}</div>`;
  }
  function companies(rs) {
    const cols = [
      { k: 'co', lab: 'Company', t: 'text', id: true, d0: 'asc', get: j => j.nm, html: nameCell, tip: 'the company — English name first; a tag marks a SPAC, FPO, second or direct listing, or a delisted name' },
      { k: 'sec', lab: 'Sector', t: 'text', get: j => j.sec, html: j => `<span class="ipo-sect"${tip(j.sec)}>${E(SEC_S[j.sec] || j.sec)}</span>`, tip: 'GICS sector' },
      { k: 'list', lab: 'Listed', t: 'date', get: j => j.list, html: j => `<span class="ipo-nw">${E(d2(j.list))}</span>`, tip: 'the listing day' },
      { k: 'raised', lab: 'Raised', t: 'num', u: 'usd', cls: 'num', pre: K.PRE_USD, get: j => j.deal, html: j => fin(j.deal) ? E(usd(j.deal)) : na('no deal size from the source'), tip: 'deal size in USD at the listing month\'s FX' },
      { k: 'vipo', lab: 'Value at IPO', t: 'num', u: 'usd', cls: 'num', pre: K.PRE_VAL, get: j => j.valIpo, html: j => valCell(j.valIpo, j, 'ipo'), tip: 'offer × shares outstanding after the offer (US exact; elsewhere approx.; ≈ = estimated)' },
      { k: 'vnow', lab: 'Value now', t: 'num', u: 'usd', cls: 'num', pre: K.PRE_VAL, get: j => j.valNow, html: j => valCell(j.valNow, j, 'now'), tip: 'TradingView market cap' },
      { k: 'dv', lab: 'Δ value', t: 'num', u: 'usd', cls: 'num', pre: PRE_DCH, get: j => j.valChg, html: j => fin(j.valChg) ? `<span class="${ink(j.valChg)}">${E(usd(j.valChg))}</span>` : na('needs both values'), tip: 'value now − value at IPO, USD' },
      { k: 'd1', lab: 'Day 1', t: 'num', u: 'pct', cls: 'num', pre: K.PRE_RET, get: j => j.d1, html: j => retCell(j.d1, 'first close ÷ offer − 1' + (j.d1src === 'exchange' ? ' — the exchange\'s own record' : ''), { why: 'no day-1 close from the source or TradingView' }), tip: 'first close ÷ offer − 1' },
      { k: 'r6m', lab: '6M', t: 'num', u: 'pct', cls: 'num', pre: K.PRE_RET, get: j => j.r ? j.r['6m'] : null, html: j => retCell(j.r ? j.r['6m'] : null, '126 trading days after listing, vs offer, split-corrected', { why: j.r ? 'not 6 months old, or no bars' : 'aftermarket analytics are building' }), tip: '126 trading days after listing vs the offer, split-corrected' },
      { k: 'r1y', lab: '1Y', t: 'num', u: 'pct', cls: 'num', pre: K.PRE_RET, get: j => j.r ? j.r['1y'] : null, html: j => retCell(j.r ? j.r['1y'] : null, '252 trading days after listing, vs offer, split-corrected', { why: j.r ? 'not a year old, or no bars' : 'aftermarket analytics are building' }), tip: '252 trading days after listing vs the offer, split-corrected' },
      { k: 'since', lab: 'Since offer', t: 'num', u: 'pct', cls: 'num', pre: K.PRE_RET, get: j => j.since, html: sinceCell, tip: 'last close ÷ (offer × split factor) − 1; * = from the history, not split-checked' },
      { k: 'x', lab: 'vs index', t: 'num', u: 'pct', cls: 'num', pre: [['beat the index', { lo: 0 }], ['lagged it', { hi: 0 }]], get: j => j.x, html: j => retCell(j.x, 'wealth relative vs ' + K.idxLabel(j.cc, j.board) + ' over the same dates', { why: K.J.perfRows ? 'no index comparison for this listing' : 'aftermarket analytics are building' }), tip: '(1 + since offer) ÷ (1 + the local index over the same dates) − 1' },
      { k: 'dd', lab: 'Peak → now', t: 'num', u: 'pct', cls: 'num', pre: [['within 20% of the peak', { lo: -0.2 }], ['down 80%+ from it', { hi: -0.8 }]], get: j => j.dd, html: j => retCell(j.dd, 'last ÷ highest close since listing − 1' + (j.peakAt ? ' (peak ' + fmtDY(j.peakAt) + ')' : ''), { why: K.J.perfRows ? 'no daily bars' : 'aftermarket analytics are building' }), tip: 'last ÷ the highest close since listing − 1' },
      { k: 'ps', lab: 'P/S IPO → now', t: 'num', u: 'x', cls: 'num', get: j => j.psIpo, html: j => fin(j.psIpo) || fin(j.psNow) ? `<span class="ipo-nw"${tip('value at IPO ÷ the last fiscal year\'s revenue → market cap ÷ TTM revenue')}>${E(multC(j.psIpo))} → ${E(multC(j.psNow))}</span>` : na(K.J.perfRows ? 'no revenue on file' : 'aftermarket analytics are building'), tip: 'P/S at IPO → P/S now (sorts and filters on P/S at IPO)' },
      { k: 'rx', lab: 'Revenue ×', t: 'num', u: 'x', cls: 'num', get: j => j.revX, html: j => fin(j.revX) ? E(multC(j.revX)) : na(K.J.perfRows ? 'no revenue on file' : 'aftermarket analytics are building'), tip: 'TTM revenue now ÷ the last fiscal year before listing' },
      { k: 'lock', lab: 'Lock-up', t: 'date', cls: 'ipo-c-lock', get: j => j.lockup, html: j => j.lockup ? `<span class="ipo-nw"${tip((j.lockEv ? j.lockEv + ' — ' : '') + (j.lockSrc === 'exact' ? 'exact (Nasdaq / prospectus)' : K.ruleTip(j.lockSrc, j.lockConf)))}>${E(d2(j.lockup))}${j.lockSrc === 'exact' ? '' : '<sup class="ipo-est">est</sup>'}</span>` : na(K.J.perfRows ? 'no lock-up on file' : 'aftermarket analytics are building'), tip: 'lock-up end — exact (US, Nasdaq) or a rule estimate with the rule\'s confidence in its tip' },
      { k: 'tv', lab: 'TV', t: 'text', nof: true, get: j => j.tv, html: j => tvA(j.tv) },
    ];
    cols.splice(1, 0, colKind);
    const out = {};
    const t = dtable({ id: 'co', cols, rows: rs, key: j => j.id, after: detail, unit: 'IPOs', sort: { k: 'vipo', dir: 'desc' }, limit: 100, out,
      tie: (a, b) => (b.deal || 0) - (a.deal || 0) || a.nm.localeCompare(b.nm), empty: 'No IPO in this cohort under the market, scope and search in force.' });
    return { kept: out.rows || rs, html: sect('ipo-co', 'Every IPO in the cohort', 'one row per IPO · sorted by value at IPO so the biggest names lead · ▾ on any header to sort and filter · a row opens its detail strip', t,
      ul(['Returns are against the offer, split- and bonus-corrected (an asterisk marks a figure from the history that is not split-checked yet). vs index is the wealth relative against the local index over the same dates.',
        'Value at IPO is exact for the US (Nasdaq share count after the offer), approx. elsewhere (today\'s shares × split factor), and ≈ estimated until the aftermarket file lands.',
        'The column filters also narrow the verdict, the tiles, the return path, grow-into-it and the shortlists above and below.'])) };
  }
  function pagePerf() {
    const H = K.FEEDS.hist;
    if (H.data === undefined || H.loading) return loading('Loading the five-year history…');
    if (H.data === null) return missing();
    const co = S.co, t = today();
    const B = base().filter(j => inCo(j, co, t));
    /* the company matrix's column filters narrow everything on the page: draw the table first, then describe what it kept */
    const T = companies(B), kept = T.kept;
    const C = K.TCOL.co, filt = Object.entries(S.f.co || {}).map(([k, f]) => C && C.get(k) ? K.fText(C.get(k), f) : k);
    return perfVerdict(kept, co, filt) + tiles(kept) + pathChart(kept, co, filt.length > 0) + grow(kept) + T.html + shortlists(kept);
  }

  /* ─────────────────────────── line 2 + drawer ─────────────────────────── */
  API.L2.history = () => `<span class="ipo-l2-lab">Metric</span><span class="ipo-seg ipo-hm" role="group" aria-label="History metric">` +
    HMS.map(([k, lab, t]) => `<button class="ipo-sg${S.hm === k ? ' on' : ''}" data-ipo-set="hm:${k}" aria-pressed="${S.hm === k}"${tip(lab + ' — ' + t)}>${E(lab)}</button>`).join('') + `</span>`;
  API.L2.performance = () => {
    const H = K.FEEDS.hist.data ? base() : [], t = today(), cnt = c => H.filter(j => inCo(j, c, t)).length;
    const cos = ['all'].concat(YEARS().map(String), ['l12m']);
    return `<span class="ipo-l2-lab">Cohort</span><span class="ipo-seg ipo-coh" role="group" aria-label="Cohort">` + cos.map(c => `<button class="ipo-sg${S.co === c ? ' on' : ''}" data-ipo-set="co:${c}" aria-pressed="${S.co === c}"${tip(c === 'all' ? 'every IPO since ' + Y0 : c === 'l12m' ? 'listed in the last 365 days' : 'listed in ' + c + (+c === curYear() ? ' to date' : ''))}>${E(c === 'all' ? 'All' : c === 'l12m' ? 'Last 12m' : yLab(+c))}${H.length ? ` <b>${num(cnt(c), 0)}</b>` : ''}</button>`).join('') + `</span>`;
  };
  API.DR.history = () => dl([
    ['Verdict', 'peak and trough years by $ raised, this year against the peak, and how concentrated this year\'s dollars are.'],
    ['Market × Year', 'one cell per market and year under the metric switch — $ raised · Deals · Median day 1 · % above offer now · Median vs index · Median value at IPO · Money left on the table. Click a cell for those IPOs on Performance.'],
    ['Quarterly issuance', '$ raised per quarter, stacked by market when All is selected, values printed on the bars; the line and the numbers under the axis are deal counts.'],
    ['Sector × Year', 'the same metric by GICS sector for the selected market; SPACs are their own row under All listings.'],
    ['Valuation at IPO', 'the median P/S at IPO (value at IPO ÷ the last fiscal year\'s revenue) by sector and year, only IPOs with revenue, n in each cell.'],
    ['Size mix', 'value-at-IPO bands × year: the count, and the median since-offer return under it.'],
    ['Largest deals · league table', 'the five biggest deals each year with what they did since; lead managers by $ raised (full credit), folded.'],
    ['IPO basket vs index', 'a weekly equal-weight basket of the trailing 24 months\' institutional IPOs, entered at the first close, against the local index — both rebased to 100.'],
  ].map(([k, v]) => [k, E(v)]));
  API.DR.performance = () => dl([
    ['Cohort', 'the market × year × scope chosen with the market control, the scope toggle and the cohort chips — narrowed further by any column filter on the company matrix.'],
    ['Verdict and tiles', 'what the cohort raised, its combined value at IPO against today, the median since offer against the local index over the same windows, % below offer, % doubled, and the median drawdown from the post-IPO peak.'],
    ['Return path', 'the median and the middle half (p25–p75) of the return vs offer at day 1, 1W, 1M, 3M, 6M, 1Y, 18M, 2Y and 3Y, with the index\'s median path over the same windows.'],
    ['Grow into it?', 'whether revenue grew into the price or the multiple collapsed: median revenue ×, median P/S at IPO → now, and the median company\'s price split into revenue, multiple and dilution (US share counts exact; other markets assume no change).'],
    ['Company matrix', 'one row per IPO, sorted by value at IPO; ▾ on any header sorts and filters; a row opens its detail strip (dates, offer, split factor, sources).'],
    ['Shortlists', 'the biggest value created and destroyed in dollars, and the best and worst since offer.'],
  ].map(([k, v]) => [k, E(v)]));

  API.P.history = pageHistory;
  API.P.performance = pagePerf;
  API.histInstalled = true;
  try { if (typeof API.ready === 'function') API.ready(); } catch (e) { console.warn('ipo_hist.js: repaint failed — ' + (e && e.message)); }
})();
