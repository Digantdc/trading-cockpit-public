/* asset_floor.js — ▣ ASSET FLOOR, a face on Markets (the Companies tab), 2026-10-01 (lane AF).

   WHY. The deep-value study (deep-value-lab/docs/FINDINGS_2026-10-01.md) found that no model is
   justified — in the US 2010-2024 no "price below asset value" ratio ranks forward returns — but that
   one consolidated view is: names priced at or below asset value sit mostly outside the US, every input
   already exists, and the honest thing to print beside them is the measured base rate. This face is
   that view: the study's three tiers as one-click chips, a per-market count board, a one-line
   base-rate strip, and NO heat (nothing here carries a measured out-of-sample edge).

   DATA. Every value, tier, read, count and base rate comes from web/data/asset_floor.json, built once
   by pipeline/build_asset_floor.py. This file decodes, joins by symbol onto the Markets rows (af_*
   keys, so no Markets field is overwritten), filters and paints. It computes nothing.

   HOW IT HOOKS IN — no app.js edit. A classic script loaded after app.js that rebinds app.js globals by
   name (the company.js / mrm_hub.js idiom), so every call app.js makes by name reaches the wrapper:
     flatRows        joins the feed onto the rows, or starts the one fetch
     applyFilters    the face's chips narrow the rows after every toolbar filter
     renderChips     paints the chips into #qchips — the toolbar's chip slot, which app.js retired
     renderTable     a loading / not-built placeholder while the feed is missing
     renderControls  shows ▣ on Markets, lights it, and steps aside when another face is chosen
     pbKey           no momentum playbook strip over this face
     mrmSetRotFace   a Model Hub jump onto another face switches this one off (optional hook)
     renderGuide     the ⓘ Guide's footer prints this feed's method, not rotation.json's (optional hook)
   and redefines seven TABS.rotation members (columns, desc, guideExtra, signalField, signalLabel,
   customTop, defaultSort), each delegating to the original whenever the face is off. The install is
   all-or-nothing: a missing target stops it before anything is touched, and a failure part-way
   rolls every binding back, so Markets then works exactly as before.

   Rules kept: no fair value / upside / consensus anywhere; chips act on one click, no confirm; the
   toolbar's own controls stay the truth (the gate chip operates Avg $ value, it does not hide it). */
(function () {
  'use strict';
  if (window.__assetFloor) return;

  const FEED = 'asset_floor.json';
  const LS = { on: 'dash-rotfloor', tiers: 'dash-af-tiers', prof: 'dash-af-prof', nodil: 'dash-af-nodil', bsort: 'dash-af-bsort' };
  const FACE_IDS = ['f-face-perf', 'f-face-fund', 'f-face-bonds', 'f-face-cap', 'f-face-val', 'f-face-scan'];
  const OTHER_FACE_LS = ['dash-rotmodels', 'dash-rotval', 'dash-rotfund', 'dash-rotbonds'];
  /* tier, then earnings yield — ranked inside the Tier column's own sort value (tierRank) rather than as a
     second sort key, so the default view carries one sort arrow and not the dimmed secondary one */
  const AF_SORT = { key: 'af_tier', dir: 'desc' };
  const READ_CHIP = { floor: 'chip-blue', below_tbv: 'chip-blue', below_book: 'chip-grey', asset_rich: 'chip-grey' };
  const READ_RANK = { floor: 4, below_tbv: 3, below_book: 2, asset_rich: 1 };

  const lsGet = k => { try { return localStorage.getItem(k); } catch (e) { return null; } };
  const lsSet = (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* private mode: a convenience only */ } };
  const byId = id => document.getElementById(id);
  const fin = v => typeof v === 'number' && isFinite(v);

  function parseTiers(s) {
    if (s === null || s === undefined) return [3, 2, 1];          // first visit: all three tiers
    return String(s).split('').map(Number).filter(t => t === 1 || t === 2 || t === 3);
  }
  function parseSort(s) {
    try { const o = JSON.parse(s); if (o && typeof o.key === 'string') return { key: o.key, dir: o.dir === 'asc' ? 'asc' : 'desc' }; }
    catch (e) { /* default below */ }
    return { key: 'cands', dir: 'desc' };
  }

  const AF = {
    on: lsGet(LS.on) === '1',
    tiers: new Set(parseTiers(lsGet(LS.tiers))),
    prof: lsGet(LS.prof) === '1',
    nodil: lsGet(LS.nodil) === '1',
    bsort: parseSort(lsGet(LS.bsort)),
    data: undefined,          // undefined = never fetched, null = missing/invalid, object = loaded
    loading: null,
    stamp: 0,
    prevVal: null,            // the gate value the "include thin names" chip lifted, to put back
  };
  let O = {};                 // the original app.js functions, captured at install

  /* ─────────────────────────── 1. state ─────────────────────────── */
  function otherFaceOn() {
    return !!(state.rotModels || state.rotVal || state.rotFund || state.rotBonds);
  }
  function afActive() {
    return AF.on && state.tab === 'rotation' && !state.rotCountry && !otherFaceOn();
  }
  function setOn(on) {
    AF.on = !!on;
    lsSet(LS.on, AF.on ? '1' : '0');
  }
  function saveChips() {
    lsSet(LS.tiers, [3, 2, 1].filter(t => AF.tiers.has(t)).join(''));
    lsSet(LS.prof, AF.prof ? '1' : '0');
    lsSet(LS.nodil, AF.nodil ? '1' : '0');
  }

  /* ─────────────────────────── 2. data ─────────────────────────── */
  function decode(d) {
    if (!d || !Array.isArray(d.cols) || !Array.isArray(d.rows)) return null;
    const cols = d.cols, dicts = d.dicts || {}, n = cols.length;
    const bySym = new Map();
    for (const a of d.rows) {
      if (!Array.isArray(a)) continue;
      const o = {};
      for (let i = 0; i < n; i++) {
        let v = a[i];
        if (v !== null && v !== undefined && dicts[cols[i]]) v = dicts[cols[i]][v];
        o[cols[i]] = v === undefined ? null : v;
      }
      if (o.symbol) bySym.set(o.symbol, o);
    }
    d.bySym = bySym;
    d.tierMeta = {};
    for (const t of (d.tiers || [])) d.tierMeta[t.tier] = t;
    d.readMeta = {};
    for (const r of (d.reads || [])) d.readMeta[r.id] = r;
    delete d.rows;                                  // the decoded map is the only copy kept
    return d;
  }
  function load() {
    if (AF.data !== undefined) return Promise.resolve(AF.data);
    if (AF.loading) return AF.loading;
    /* ?mock=1 serves ./mock/, which has no asset floor feed: say "not built" rather than log a 404 */
    try { if (typeof MOCK !== 'undefined' && MOCK) { AF.data = null; return Promise.resolve(null); } } catch (e) { /* no MOCK global */ }
    AF.loading = fetch(DATA_DIR + FEED, { cache: 'no-store' })
      .then(res => { if (!res.ok) throw new Error('HTTP ' + res.status); return res.json(); })
      .then(d => { AF.data = decode(d); AF.stamp++; return AF.data; })
      .catch(err => { console.warn('[asset-floor] ' + FEED + ' unavailable:', err && err.message); AF.data = null; return null; })
      .then(v => { AF.loading = null; return v; });
    return AF.loading;
  }
  /* The join. Stamped per envelope, so it runs once per rotation.json load and once per feed load. */
  function merge(env) {
    if (!env || !Array.isArray(env.rows) || !AF.data || env._afStamp === AF.stamp) return;
    const m = AF.data.bySym;
    for (const r of env.rows) {
      const a = r && m.get(r.symbol);
      if (!r) continue;
      if (!a) {
        r.af_tier = null; r.af_read = null; r.af_pb = null; r.af_ptbv = null; r.af_floor = null; r.af_ey = null;
        r.af_shy = null; r.af_f = null; r.af_de = null; r.af_mom = null; r.af_size = null; r.af_mcap = null;
        r.af_ind = null; r.af_chk = null; r.af_fbook = null; r.af_mkt = null;
        continue;
      }
      r.af_tier = fin(a.tier) ? a.tier : 0;
      r.af_read = a.read || null;
      r.af_pb = a.pb; r.af_ptbv = a.ptbv; r.af_floor = a.floor_pct; r.af_ey = a.ey; r.af_shy = a.shy;
      r.af_f = a.f_score; r.af_de = a.de; r.af_mom = a.mom; r.af_size = a.size;
      r.af_mcap = fin(a.mcap) ? a.mcap * 1e6 : null;             // the wire carries USD millions
      r.af_ind = a.industry; r.af_chk = a.chk; r.af_fbook = a.fbook; r.af_mkt = a.market;
    }
    env._afStamp = AF.stamp;
  }

  /* ─────────────────────────── 3. filters ─────────────────────────── */
  function wantTierEtc(r) {
    if (AF.tiers.size && !AF.tiers.has(r.af_tier)) return false;
    if (AF.prof && !(r.af_ey > 0)) return false;
    if (AF.nodil && !(r.af_shy >= 0)) return false;
    return true;
  }
  function chipFilter(rows) {
    if (!AF.data || (!AF.tiers.size && !AF.prof && !AF.nodil)) return rows;
    return rows.filter(wantTierEtc);
  }
  function defaultGate() {
    try { return defaultFilters('rotation').val || 50e6; } catch (e) { return 50e6; }
  }

  /* ─────────────────────────── 4. columns ─────────────────────────── */
  const TIP = {
    read: 'Where the price sits against the balance sheet, checked in order and first match wins: FLOOR (net current assets or net cash per share cover the price, Floor % ≥ 100) · BELOW TANGIBLE BOOK (P/TBV < 1) · BELOW BOOK (P/B < 1 — the cushion is goodwill and intangibles) · ASSET-RICH (P/TBV 1–1.5) · blank = none of these, or no positive book. Descriptive, not a verdict: nothing on this face carries a measured out-of-sample edge, so nothing is coloured as good or bad.',
    tier: 'Which of the deep-value study’s three screens the name passes. 3 = net-net: Floor % ≥ 100 and a profit over the last year. 2 = price under two-thirds of tangible book and earnings yield over 10% (P/E under 10). 1 = price under half of book and earnings yield 20% or more (P/E 5 or less). A name takes the highest tier it meets; · = none. Sorting on this column ranks by tier and then by earnings yield within a tier. Hover a tier for what that screen did in the US.',
    pb: 'Price ÷ book value per share (fundamentals.json). Under 1 = the market values the company at less than the equity in its accounts. A negative book prints negative and never counts as below book.',
    ptbv: 'Price ÷ TANGIBLE book per share — book less goodwill and intangibles (valuation_models.json). The stricter asset test: intangibles rarely fetch anything in a sale.',
    floor: 'The larger of net current asset value per share (current assets less ALL liabilities) and net cash per share, as a % of the price (valuation_models.json). 100 or more = the liquid part of the balance sheet alone covers the price. Banks, insurers and other financial routes have no floor (no current/non-current split); SPACs and investment holding companies use book value — the trust or NAV — and carry a small "book" mark. Capped at 500. ⚠ = the floor is above book value: net current assets exceed the common shareholders’ equity, which happens when minority (non-controlling) interests are large — part of the floor then belongs to other shareholders — or when the inputs come from different statements. Check the filing before reading the floor.',
    ey: 'Earnings yield = 1 ÷ trailing P/E: one year of profit as a share of the price. 10% = P/E 10, 20% = P/E 5. Blank when the company lost money or has no P/E. A very high yield often means a one-off gain in the last twelve months.',
    shy: 'Shareholder yield = dividend yield + buyback yield (%, fundamentals.json). NEGATIVE = net new shares (dilution) outweigh the dividend. Buyback data is dense in the US and thin elsewhere, so outside the US this is mostly the dividend. A falling share count is the one measure the study found that ranks forward returns (t = 3.9).',
    f: 'The Cockpit’s 0–6 quality checklist (fundamentals.json): cash generative, returns positive, earnings cash-backed, margin expanding, debt falling, revenue accelerating. NOT the 9-point Piotroski score. Inside the cheap set the study found quality scores do not separate re-raters from value traps (AUC 0.49 — a coin flip is 0.5).',
    de: 'Total debt ÷ total equity — most recent quarter, or the last fiscal year where no quarterly balance sheet is filed. A cheap price over heavy debt is a different bet from a cheap price over net cash.',
    mom: 'Price change from 12 months ago to 1 month ago (%) — the standard momentum measure that skips the latest month: (1 + 1Y return) ÷ (1 + 1M return) − 1, from the Markets tape’s 252- and 21-session returns. Inside the cheap set the study found it does not separate re-raters from value traps (AUC 0.48).',
    size: 'Market-cap bucket in US dollars: <$50M · $50–300M · $300M–2B · $2–10B · >$10B. The deep-value excess the study measured was almost entirely a small-cap effect — read size before cheapness.',
    mcap: 'Market capitalisation in US dollars (fundamentals.json).',
  };
  const BAND_TIP = {
    afread: 'THE READ: which word fits the price against the balance sheet, and which of the study’s three tiers the name passes. Descriptive only — no tier or read has a measured edge.',
    afasset: 'WHAT THE ASSETS SAY: price against book, against tangible book, and against the liquid floor (net current assets or net cash).',
    afearn: 'WHAT THE BUSINESS RETURNS: one year of profit as a share of the price, and the cash handed back (or taken, if negative) through dividends, buybacks and issuance.',
    afcheck: 'THE CHECKS: the 0–6 quality checklist and the debt load — what most often separates a cheap business from a cheap trap, though neither ranked forward returns inside the cheap set.',
    aftape: 'WHAT THE TAPE SAYS: 12-1 momentum. Context, not a signal — it did not separate re-raters from traps.',
    afsize: 'HOW BIG: the size bucket and the dollar market cap. Size explained almost all of the deep-value excess in the US study.',
  };
  let _cols = null;
  function sizeLabel(v) {
    const b = AF.data && AF.data.size_buckets;
    return fin(v) && b && b[v] ? b[v] : '—';
  }
  function readCell(v, r) {
    if (!v) return '';
    const m = (AF.data && AF.data.readMeta[v]) || { label: v, words: '', rule: '' };
    const tip = `${m.label} (${m.rule}). ${m.words}`
      + ` P/B ${fin(r.af_pb) ? fmtNum(r.af_pb, 2) : '—'} · P/TBV ${fin(r.af_ptbv) ? fmtNum(r.af_ptbv, 2) : '—'}`
      + ` · Floor ${fin(r.af_floor) ? fmtNum(r.af_floor, 0) + '%' : '—'}`
      + (r.af_ind ? ` · ${r.af_ind}` : '') + (r.af_mkt ? ` · ${r.af_mkt}` : '') + '.';
    return `<span class="chip ${READ_CHIP[v] || 'chip-grey'}" data-tip="${esc(tip)}">${esc(m.label)}</span>`;
  }
  function tierCell(v) {
    if (v === null || v === undefined) return '—';
    if (!v) return '<span class="muted af-t0">·</span>';
    const t = (AF.data && AF.data.tierMeta[v]) || { label: 'Tier ' + v, short: '', rule: '', words: '', measured: '' };
    return `<b class="af-tier af-t${v}" data-tip="${esc(`${t.label} · ${t.short} — ${t.rule}. ${t.words} ${t.measured}`)}">${v}</b>`;
  }
  /* 3 > 2 > 1 > 0, and within a tier the higher earnings yield first; a name with no feed row sorts last */
  function tierRank(v, r) {
    if (!fin(v)) return null;
    const ey = r && fin(r.af_ey) ? Math.max(0, Math.min(999, r.af_ey * 100)) : -1;
    return v * 1000 + ey;
  }
  function floorCell(v, r) {
    if (!fin(v)) return '—';
    let s = v >= 500 ? '≥500%' : fmtNum(v, v >= 100 ? 0 : 1) + '%';
    if (r.af_fbook) s += '<sup class="muted af-mk" data-tip="Measured on book value — the trust of a SPAC or the NAV of an investment holding company — not on net current assets.">book</sup>';
    if (r.af_chk) s += ' <span class="af-warn" data-tip="Floor above book value: net current assets exceed the common shareholders’ equity. That happens when minority (non-controlling) interests are large — part of this floor then belongs to other shareholders — or when the two inputs come from different statements. Check the filing before reading the floor.">⚠</span>';
    return s;
  }
  const pct1 = v => fin(v) ? fmtNum(v, 1) + '%' : '—';
  const sgn1 = v => fin(v) ? (v > 0 ? '+' : '') + fmtNum(v, 1) + '%' : '—';
  const x2 = v => fin(v) ? fmtNum(v, 2) + '×' : '—';
  function cols() {
    if (_cols) return _cols;
    _cols = [
      ...identityCols(),
      /* Mkt Cap · Wt % · Wt % Sec — the Markets block itself (these ARE Markets rows), in
         place of the fundamentals.json 'Mkt cap' that printed a second, differently
         sourced cap under the same name (2026-10-22). */
      ...capCols(),
      C('af_read', 'Read', TIP.read, { gate: 'afread', gateLabel: 'Read', render: readCell,
        sortVal: v => (v ? READ_RANK[v] : null) }),
      C('af_tier', 'Tier', TIP.tier, { num: true, render: tierCell, sortVal: tierRank }),
      C('af_pb', 'P/B', TIP.pb, { gate: 'afasset', gateLabel: 'Assets', num: true, render: x2 }),
      C('af_ptbv', 'P/TBV', TIP.ptbv, { num: true, render: x2 }),
      C('af_floor', 'Floor %', TIP.floor, { num: true, render: floorCell }),
      C('af_ey', 'EY', TIP.ey, { gate: 'afearn', gateLabel: 'Earnings', num: true, render: v => (fin(v) ? fmtNum(v * 100, 1) + '%' : '—') }),
      C('af_shy', 'Sh. yield', TIP.shy, { num: true, render: sgn1 }),
      C('af_f', 'F', TIP.f, { gate: 'afcheck', gateLabel: 'Checks', num: true, hideNarrow: true, render: v => (fin(v) ? String(v) : '—') }),
      C('af_de', 'D/E', TIP.de, { num: true, hideNarrow: true, render: v => (fin(v) ? fmtNum(v, 2) : '—') }),
      C('af_mom', 'Mom 12-1', TIP.mom, { gate: 'aftape', gateLabel: 'Tape', num: true, render: sgn1 }),
      C('af_size', 'Size', TIP.size, { gate: 'afsize', gateLabel: 'Size', hideNarrow: true, render: sizeLabel,
        sortVal: v => (fin(v) ? v : null) }),
    ];
    return _cols;
  }

  /* ─────────────────────────── 5. the chips (toolbar, #qchips) ─────────────────────────── */
  function count(rows, f) { let n = 0; for (const r of rows) if (f(r)) n++; return n; }
  function chipsHtml(allRows, tabCfg) {
    if (AF.data === undefined) return '<span class="af-chips"><span class="af-lab">▣ Asset floor</span><span class="muted">loading…</span></span>';
    if (!AF.data) return '';
    const base = O.applyFilters(allRows, tabCfg);         // every toolbar filter, none of this face's chips
    const pass = r => (!AF.prof || r.af_ey > 0) && (!AF.nodil || r.af_shy >= 0);
    const cnt = { 3: 0, 2: 0, 1: 0 };
    for (const r of base) if (r.af_tier > 0 && pass(r)) cnt[r.af_tier]++;
    const meta = AF.data.tierMeta;
    const tierBtn = t => {
      const m = meta[t] || { label: 'Tier ' + t, short: '', rule: '', words: '', measured: '' };
      const on = AF.tiers.has(t);
      const tip = `${m.label} · ${m.short} — ${m.rule}. ${m.words} ${m.measured} `
        + `${cnt[t]} in the current view (the toolbar’s region, watchlist, search and $/day gate applied). `
        + `One click ${on ? 'hides' : 'shows'} this tier; the three add together, and with none on every name is listed.`;
      return `<button type="button" class="qchip af-chip${on ? ' active' : ''}${cnt[t] ? '' : ' empty'}" data-afchip="t${t}" aria-pressed="${on}" data-tip="${esc(tip)}">`
        + `${esc(m.label)}<span class="af-chip-sub"> · ${esc(m.short)}</span> <b>${fmtInt(cnt[t])}</b></button>`;
    };
    const tog = (k, label, on, tip) => `<button type="button" class="qchip af-chip${on ? ' active' : ''}" data-afchip="${k}" aria-pressed="${on}" data-tip="${esc(tip)}">${esc(label)}</button>`;
    let html = '<span class="af-chips" role="group" aria-label="Asset floor filters">'
      + '<span class="af-lab" data-tip="The ▣ Asset floor face’s own filters. They narrow the rows AFTER every toolbar filter and are remembered in this browser.">▣</span>'
      + tierBtn(3) + tierBtn(2) + tierBtn(1)
      + '<span class="af-sep" aria-hidden="true"></span>'
      + tog('prof', 'Profitable only', AF.prof, 'Only names with a positive trailing earnings yield — a profit over the last twelve months. Tier 3 already requires it; with no tier chip on, it narrows every name.')
      + tog('nodil', 'No dilution', AF.nodil, 'Only names whose shareholder yield is zero or positive: dividends and buybacks at least offset any new shares issued. Share-count discipline is the one measure the study found that ranks forward returns (a falling share count, t = 3.9). Outside the US buyback data is thin, so there this mostly tests the dividend.');
    if (!AF.tiers.size) html += '<span class="af-hint muted">no tier chip on — every name</span>';
    /* the toolbar's liquidity gate, operated rather than bypassed: most of these names trade thinly */
    const val = Number(state.filters.val) || 0;
    if (val > 0) {
      let noGate;
      const v0 = state.filters.val;
      state.filters.val = 0;
      try { noGate = O.applyFilters(allRows, tabCfg); } finally { state.filters.val = v0; }
      const nAll = count(noGate, wantTierEtc), nShown = count(base, wantTierEtc);
      const hidden = nAll - nShown;
      if (hidden > 0) {
        html += '<span class="af-sep" aria-hidden="true"></span>'
          + `<button type="button" class="qchip af-chip af-gate" data-afchip="gate" data-tip="${esc(
            `The toolbar’s ${fmtMoney(val)}/day liquidity gate hides ${fmtInt(hidden)} of the ${fmtInt(nAll)} names these chips select — deep-value names mostly trade thinly, and the study’s excess return vanished in the liquid set. One click sets Avg $ value to any; one more puts ${fmtMoney(val)}/day back.`)}">`
          + `Include thin names <b>+${fmtInt(hidden)}</b></button>`;
      }
    } else {
      const back = AF.prevVal || defaultGate();
      html += '<span class="af-sep" aria-hidden="true"></span>'
        + `<button type="button" class="qchip af-chip af-gate active" data-afchip="gate" aria-pressed="true" data-tip="${esc(
          `No liquidity gate: every name these chips select is listed, however thinly it trades. One click puts the ${fmtMoney(back)}/day gate back on the toolbar’s Avg $ value.`)}">Any $/day</button>`;
    }
    return html + '</span>';
  }
  function paintChips(allRows, tabCfg) {
    const el = byId('qchips');
    if (!el) return;
    try { el.innerHTML = chipsHtml(allRows, tabCfg); }
    catch (e) { console.warn('[asset-floor] chips', e); el.innerHTML = ''; }
  }
  function onChip(e) {
    const b = e.target && e.target.closest && e.target.closest('[data-afchip]');
    if (!b || !afActive()) return;
    const k = b.dataset.afchip;
    if (k === 't3' || k === 't2' || k === 't1') {
      const t = Number(k.slice(1));
      if (AF.tiers.has(t)) AF.tiers.delete(t); else AF.tiers.add(t);
    } else if (k === 'prof') AF.prof = !AF.prof;
    else if (k === 'nodil') AF.nodil = !AF.nodil;
    else if (k === 'gate') {
      const val = Number(state.filters.val) || 0;
      if (val > 0) { AF.prevVal = val; state.filters.val = 0; }
      else { state.filters.val = AF.prevVal || defaultGate(); AF.prevVal = null; }
      try { syncFilterInputs(); } catch (err) { /* the select repaints on the next render anyway */ }
    } else return;
    saveChips();
    render();
  }

  /* ─────────────────────────── 6. strip + board (#custom-top) ─────────────────────────── */
  function stripHtml() {
    const b = (AF.data && AF.data.baserates) || {};
    if (!b.strip) return '';
    return '<div class="af-strip" role="note">'
      + `<span class="af-strip-lab" data-tip="${esc((b.universe || '') + ' ' + (b.outside_us || ''))}">Base rates · US only</span>`
      + `<span class="af-strip-txt">${esc(b.strip)}</span>`
      + '<button type="button" class="af-strip-go" data-afguide="1" data-tip="Open the ⓘ Guide: the full base-rate table, the size trap, the investable-set numbers and what the study could not measure.">ⓘ full table</button>'
      + '</div>';
  }
  const BOARD_COLS = [
    ['region', 'Market', 'The market. Click a row to filter the table to it (the toolbar’s region picker moves with it); click it again for every market.'],
    ['names', 'Names', 'Companies in the feed for this market, cross-listing duplicates counted once. All sizes — the feed’s own floor is about $300M in most markets and $150M in Singapore.'],
    ['cands', 'Candidates', 'Names in any of the three tiers — the study’s candidate count.'],
    ['tier3', 'Tier 3', 'Net-nets: Floor % ≥ 100 and profitable.'],
    ['tier2', 'Tier 2', 'Under two-thirds of tangible book with an earnings yield over 10%.'],
    ['tier1', 'Tier 1', 'Under half of book with an earnings yield of 20% or more.'],
    ['pct_below_book', '% below book', 'Share of the market’s names priced under book (0 < P/B < 1), out of the names that report a P/B.'],
    ['pct_below_tbv', '% below tangible book', 'Share priced under tangible book (0 < P/TBV < 1), out of the names that report a P/TBV.'],
  ];
  function boardHtml() {
    const mk = (AF.data && Array.isArray(AF.data.markets)) ? AF.data.markets.slice() : [];
    if (!mk.length) return '';
    const s = AF.bsort;
    mk.sort((a, b) => {
      const av = a[s.key], bv = b[s.key];
      const an = av === null || av === undefined, bn = bv === null || bv === undefined;
      if (an && bn) return 0; if (an) return 1; if (bn) return -1;
      const c = (typeof av === 'number' && typeof bv === 'number') ? av - bv : String(av).localeCompare(String(bv));
      return (s.dir === 'asc' ? c : -c) || (b.names - a.names);
    });
    const cur = state.filters.sector || '';
    const arrow = k => (s.key === k ? (s.dir === 'asc' ? ' ▲' : ' ▼') : '');
    const head = '<tr>' + BOARD_COLS.map(([k, l, tip]) =>
      `<th data-afsort="${k}" class="rot-th${s.key === k ? ' active' : ''}" data-tip="${esc(tip + ' · click to sort')}">${esc(l)}${arrow(k)}</th>`).join('') + '</tr>';
    const cell = (k, v) => (k === 'region' ? `<td class="rot-sec">${esc(v)}</td>`
      : (k === 'pct_below_book' || k === 'pct_below_tbv') ? `<td class="num">${pct1(v)}</td>`
        : `<td class="num${(k.indexOf('tier') === 0 || k === 'cands') && !v ? ' muted' : ''}">${fin(v) ? fmtInt(v) : '—'}</td>`);
    const body = mk.map(m => {
      const on = cur && m.region === cur;
      return `<tr class="af-mrow${on ? ' af-on' : ''}" data-afmkt="${esc(m.region)}" aria-selected="${on ? 'true' : 'false'}" data-tip="${esc(on
        ? 'Showing ' + m.region + ' only — click again for every market'
        : 'Filter the table to ' + m.region)}">` + BOARD_COLS.map(([k]) => cell(k, m[k])).join('') + '</tr>';
    }).join('');
    const t = AF.data.totals || {};
    const tot = '<tr class="af-total rot-total">' + BOARD_COLS.map(([k]) => (k === 'region'
      ? `<td class="rot-sec"><b>All ${fmtInt(mk.length)} markets</b></td>` : cell(k, t[k]))).join('') + '</tr>';
    const legend = 'Every number on this board is counted over the WHOLE feed — every company in fundamentals.json, '
      + 'cross-listing duplicates once — before the toolbar’s liquidity gate, watchlist, search and the chips. That is '
      + 'deliberate: the board says where these names exist, the table below says which of them your filters leave. '
      + 'A tier needs a profit (earnings yield above zero), so a loss-maker priced under its net current assets is in the '
      + '% columns and the Floor read but never a candidate. The counts reproduce the study’s cross-section '
      + '(deep-value-lab/docs/XSEC_SHORTLIST_2026-09-30.md). % below book and % below tangible book are shares of the '
      + 'names that report the ratio, so markets with thin balance-sheet coverage are not flattered by missing values. '
      + 'Nothing here is shaded: no count on this board has a measured relationship with what happens next.';
    return '<div class="rot-board rot-country af-board"><div class="block-title">Asset floor by market — '
      + `<b>${fmtInt(t.cands || 0)} candidates</b> `
      + `<span class="muted">· ${fmtInt(t.names || 0)} names · as of ${esc(AF.data.as_of || '—')} · whole feed, before the toolbar filters · click a market to filter the table</span></div>`
      + `<div class="ctry-tablewrap af-scroll"><table class="rot-lead sec-main af-mkt"><thead>${head}</thead><tbody>${body}</tbody><tfoot>${tot}</tfoot></table></div>`
      + legendBlock('afloor', 'Counts over the whole feed, cross-listings once — not re-cut to the filters below', esc(legend))
      + '</div>';
  }
  function topHtml() {
    if (!AF.data) return '';
    try { return stripHtml() + (state.rotLeadHidden ? '' : boardHtml()); }
    catch (e) { console.warn('[asset-floor] board', e); return ''; }
  }
  function onTop(e) {
    if (!afActive() || !e.target || !e.target.closest) return;
    const g = e.target.closest('[data-afguide]');
    if (g) {
      state.guideOpen = true;
      render();
      const el = byId('metric-guide');
      if (el && el.scrollIntoView) el.scrollIntoView({ block: 'start', behavior: 'smooth' });
      return;
    }
    const th = e.target.closest('th[data-afsort]');
    if (th) {
      const k = th.dataset.afsort;
      AF.bsort = AF.bsort.key === k ? { key: k, dir: AF.bsort.dir === 'asc' ? 'desc' : 'asc' }
        : { key: k, dir: k === 'region' ? 'asc' : 'desc' };
      lsSet(LS.bsort, JSON.stringify(AF.bsort));
      render();
      return;
    }
    const tr = e.target.closest('tr[data-afmkt]');
    if (tr) {
      const reg = tr.dataset.afmkt;
      state.filters.sector = state.filters.sector === reg ? '' : reg;
      render();
    }
  }

  /* ─────────────────────────── 7. the ⓘ Guide ─────────────────────────── */
  const DESC = 'ASSET FLOOR — every company priced at or below what its balance sheet says it owns, in one place, with the base rates that say how names like these have actually done. Three tiers from the deep-value study, one click each: TIER 3 net-nets (net current assets or net cash cover the price, and the company made a profit), TIER 2 under two-thirds of tangible book with an earnings yield over 10%, TIER 1 under half of book with an earnings yield of 20% or more. The default view shows all three, ranked by tier and then by earnings yield; the board above counts them by market and filters the table on a click. '
    + 'NOTHING HERE IS SHADED, on purpose. In the US from 2010 to 2024 none of the classic cheapness ratios ranked forward returns, and baskets of names like these behaved like lottery tickets: roughly a quarter gained more than 50% in a year, a sixth to a quarter lost more than half, and the median landed near the market’s — with the excess that did appear explained by small size, not by cheapness. Most of today’s candidates sit outside the US, where nothing has been measured at all. Read this face as a research shortlist with honest base rates, never as a pick list. Source: deep-value-lab/docs/FINDINGS_2026-10-01.md.';
  function guideExtra() {
    const d = AF.data;
    const sec = [];
    sec.push({
      title: '▣ Asset floor — how to read this face',
      items: [
        ['A research shortlist, not a pick list', 'Every row here passed a balance-sheet screen and nothing else. The screens are a place to START reading filings — the study that produced them found no ranking power in any of them, so a higher tier is a stricter screen, not a better bet.'],
        ['Why there is no heat', 'Elsewhere on the Cockpit a coloured cell means a measured, out-of-sample relationship with what happened next. Nothing on this face has one: book/market, tangible book/market, NCAV/market cap and a composite of them all had rank correlations between −0.03 and +0.04 with the next year’s excess return, none significant. Colouring them would claim an edge that was looked for and not found.'],
        ['Where the names are', 'Most candidates are in Hong Kong, Korea and China, a few dozen in the US. The board counts them per market over the whole feed; the table shows the ones your toolbar filters leave.'],
        ['The liquidity gate', 'The toolbar’s Avg $ value gate (default $50M/day) applies here as everywhere, and it hides most of these names — they trade thinly. The "Include thin names" chip sets the gate to any in one click and one more click puts it back. That matters for the reading: restricted to names above $300M trading at least $1M a day, the study’s below-book baskets earned nothing over the market.'],
        ['What the two other chips do', 'PROFITABLE ONLY keeps names with a positive trailing earnings yield. NO DILUTION keeps names whose shareholder yield is zero or positive — the one family of measures the study found that does rank returns is share-count discipline (a falling share count t = 3.9, buyback yield t = 3.2). Outside the US buyback data is thin, so there it mostly tests the dividend.'],
        ['Source', 'deep-value-lab/docs/FINDINGS_2026-10-01.md (verdict, §5 results, §7 this segment) and docs/XSEC_SHORTLIST_2026-09-30.md (today’s cross-section). Built nightly by pipeline/build_asset_floor.py into web/data/asset_floor.json' + (d && d.as_of ? ` — this copy is as of ${d.as_of}` : '') + '.'],
      ],
    });
    if (d && Array.isArray(d.tiers) && d.tiers.length) {
      sec.push({
        title: 'The three tiers, in words',
        items: d.tiers.map(t => [`${t.label} · ${t.short} (${t.rule})`, `${t.words} ${t.measured}`])
          .concat([['Which tier wins', 'A name takes the highest tier it meets: a net-net that is also under half of book is Tier 3. Every tier needs a profit over the last twelve months, so a loss-maker priced under its net current assets reads "Floor" but is never a candidate.']]),
      });
    }
    if (d && Array.isArray(d.reads) && d.reads.length) {
      sec.push({
        title: 'The Read — four words, first match wins',
        items: d.reads.map(r => [`${r.label} (${r.rule})`, r.words])
          .concat([['Blank', 'None of the four: the price is at least 1.5× tangible book (or above book where tangible book is unknown), or the company has no positive book value.']]),
      });
    }
    const b = d && d.baserates;
    if (b && Array.isArray(b.rows)) {
      const p = v => (v > 0 ? '+' : '') + fmtNum(v, 1);
      sec.push({
        title: 'Base rates — what names like these did (US only, 12-month hold)',
        items: [['The strip, in full', b.strip], ['The panel', b.universe]]
          .concat(b.rows.map(r => [r.screen,
            `${fmtNum(r.names_month, r.names_month % 1 ? 1 : 0)} names a month, median market cap ${r.median_mcap}. `
            + `${r.gain50_pct}% gained more than 50% in a year, ${r.lose50_pct}% lost more than half; median return ${p(r.median_ret_pct)}%. `
            + (r.screen === 'Universe' ? 'The yardstick every other row is read against.'
              : `Mean excess over the cohort ${p(r.mean_excess_pp)} pp (yearly ${p(r.yearly_mean_pp)} ± ${fmtNum(r.yearly_se_pp, 1)}).`)]))
          .concat([
            ['The size trap', b.size_trap],
            ['In an investable set', b.investable],
            ['What does and does not rank', b.ranking],
            ['F-score and momentum inside the cheap set', b.traps],
            ['Survivorship', b.survivorship],
            ['Outside the US', b.outside_us],
          ].filter(x => x[1])),
      });
    }
    if (d) {
      sec.push({
        title: 'How this face is built',
        items: [
          ['Method', d.method || ''],
          ['Freshness', `Fundamentals and valuation feeds as of ${d.fund_as_of || d.as_of || '—'}; 12-1 momentum from the Markets tape as of ${d.mom_as_of || '—'}; built ${d.built_at || '—'}.`],
          ['Marks in the Floor % column', '"book" = measured on book value (a SPAC’s trust or a holding company’s NAV), not net current assets. ⚠ = the floor is above book value — large minority interests or mismatched statements; check the filing before reading the floor.'],
          ['What is not here', 'No fair value, no upside, no target and no consensus — by rule. The face shows what the price implies against the balance sheet and what the business delivers, and leaves the judgment to the reader.'],
        ],
      });
    }
    return sec;
  }

  /* ─────────────────────────── 8. install ─────────────────────────── */
  const TARGETS = ['flatRows', 'applyFilters', 'renderChips', 'renderTable', 'renderControls', 'pbKey'];
  const CALLED = ['render', 'identityCols', 'C', 'esc', 'fmtNum', 'fmtInt', 'fmtMoney', 'legendBlock', 'syncFilterInputs', 'defaultFilters'];
  function install() {
    const missing = TARGETS.concat(CALLED).filter(n => typeof window[n] !== 'function');
    try {
      if (typeof TABS !== 'object' || !TABS || !TABS.rotation) missing.push('TABS.rotation');
      if (typeof state !== 'object' || !state) missing.push('state');
      if (typeof DATA_DIR !== 'string') missing.push('DATA_DIR');
    } catch (e) { missing.push('app globals (' + e.message + ')'); }
    const group = byId('face-group'), anchor = byId('f-face-val'), chips = byId('qchips'), top = byId('custom-top');
    if (!group || !anchor || !chips || !top) missing.push('toolbar DOM');
    if (missing.length) { console.warn('[asset-floor] not installed: missing ' + missing.join(', ')); return false; }

    const T = TABS.rotation;
    const keys = ['columns', 'desc', 'guideExtra', 'signalField', 'signalLabel', 'customTop', 'defaultSort'];
    const saved = {};
    for (const k of keys) {
      const d = Object.getOwnPropertyDescriptor(T, k);
      if (d && d.configurable === false) { console.warn('[asset-floor] not installed: TABS.rotation.' + k + ' is not configurable'); return false; }
      saved[k] = d;                                 // undefined = the member did not exist (guideExtra may not)
    }
    const read = (k, self) => { const d = saved[k]; return !d ? undefined : d.get ? d.get.call(self) : d.value; };

    const bound = [];
    const wraps = {
      flatRows: o => function (tab, env) {
        const rows = o.apply(this, arguments);
        if (tab === 'rotation' && afActive()) {
          if (AF.data) merge(env);
          else if (AF.data === undefined) load().then(() => { if (afActive()) render(); });
        }
        return rows;
      },
      applyFilters: o => function (rows, tabCfg) {
        const out = o.apply(this, arguments);
        return (tabCfg === TABS.rotation && afActive()) ? chipFilter(out) : out;
      },
      renderChips: o => function (tabCfg, allRows) {
        const r = o.apply(this, arguments);
        if (tabCfg === TABS.rotation && afActive()) paintChips(allRows || [], tabCfg);
        return r;
      },
      renderTable: o => function (tabCfg) {
        if (tabCfg === TABS.rotation && afActive() && !AF.data) {
          const sl = byId('scan-line'), tw = byId('table-wrap');
          if (sl) sl.textContent = '';
          if (tw) tw.innerHTML = AF.data === null
            ? '<div class="placeholder"><b>Asset floor not built yet.</b><br><br>' + esc(DATA_DIR + FEED)
              + ' is missing or invalid. Run <b>pipeline/build_asset_floor.py</b> (or the nightly run) to generate it.</div>'
            : '<div class="placeholder">Loading asset floor…</div>';
          return undefined;
        }
        return o.apply(this, arguments);
      },
      renderControls: o => function () {
        /* another face chosen by any route (a face button, the country board's family control, a
           Model Hub jump) wins: the faces are one choice, and the newest choice is the one meant */
        if (AF.on && state.tab === 'rotation' && otherFaceOn()) setOn(false);
        const r = o.apply(this, arguments);
        syncButton();
        return r;
      },
      pbKey: o => function () { return afActive() ? 'rotation_floor' : o.apply(this, arguments); },
    };
    if (typeof window.mrmSetRotFace === 'function') {
      wraps.mrmSetRotFace = o => function () { setOn(false); return o.apply(this, arguments); };
    }
    if (typeof window.renderGuide === 'function') {
      /* the Guide's footer prints the tab file's method (rotation.json); on this face it is ours */
      wraps.renderGuide = o => function (tabCfg) {
        const r = o.apply(this, arguments);
        if (tabCfg === TABS.rotation && afActive() && AF.data && AF.data.method) {
          const m = document.querySelector('#metric-guide .method');
          if (m) m.textContent = AF.data.method;
        }
        return r;
      };
    }
    try {
      for (const [name, make] of Object.entries(wraps)) {
        const orig = window[name];
        const w = make(orig);
        w._af = true;
        window[name] = w;
        if (window[name] !== w) throw new Error(name + ' is not writable');
        bound.push([name, orig]);
        O[name] = orig;
      }
      const def = (k, desc) => Object.defineProperty(T, k, Object.assign({ configurable: true, enumerable: true }, desc));
      def('columns', { get() { return afActive() ? cols() : read('columns', this); } });
      def('desc', { get() { return afActive() ? DESC : read('desc', this); } });
      def('guideExtra', { get() { return afActive() ? guideExtra() : read('guideExtra', this); } });
      def('signalField', { get() { return afActive() ? 'af_read' : read('signalField', this); } });
      def('signalLabel', { get() { return afActive() ? 'All reads' : read('signalLabel', this); } });
      const origTop = read('customTop', T);
      def('customTop', { writable: true, value: function (env, filtered) {
        return afActive() ? topHtml() : (typeof origTop === 'function' ? origTop.apply(this, arguments) : '');
      } });
      let baseSort = read('defaultSort', T);
      def('defaultSort', { get() { return afActive() ? Object.assign({}, AF_SORT) : baseSort; }, set(v) { baseSort = v; } });
    } catch (e) {
      for (const [name, orig] of bound) { try { window[name] = orig; } catch (e2) { /* best effort */ } }
      for (const k of keys) {
        try { if (saved[k]) Object.defineProperty(T, k, saved[k]); else delete T[k]; } catch (e3) { /* best effort */ }
      }
      O = {};
      console.warn('[asset-floor] not installed: ' + e.message);
      return false;
    }

    /* band tags explain themselves on hover (renderTable reads GATE_TIP[col.gate]) */
    try { if (typeof GATE_TIP === 'object' && GATE_TIP) Object.assign(GATE_TIP, BAND_TIP); } catch (e) { /* tags fall back to their label */ }

    /* the face button, beside ◇ Valuation Models */
    const btn = document.createElement('button');
    btn.id = 'f-face-floor';
    btn.type = 'button';
    btn.className = 'hidden face-btn face-floor';
    btn.dataset.tip = 'ASSET FLOOR — every company priced at or below what its balance sheet says it owns: the deep-value study’s three tiers as one-click chips (net-nets; under ⅔ of tangible book with EY > 10%; under ½ of book with EY ≥ 20%), a per-market count board and the measured base rates beside them. No heat and no fair value: nothing here has a measured out-of-sample edge, so read it as a research shortlist. Click again to return to Performance.';
    btn.textContent = '▣ Asset floor';
    anchor.insertAdjacentElement('afterend', btn);
    btn.addEventListener('click', toggle);
    /* any other face button switches this one off first (capture: before app.js's own handler runs) */
    group.addEventListener('click', e => {
      const b = e.target && e.target.closest && e.target.closest('.face-btn');
      if (b && b !== btn && AF.on) setOn(false);
    }, true);
    chips.addEventListener('click', onChip);
    top.addEventListener('click', onTop);
    window.__assetFloor = { AF, active: afActive, version: 1 };
    return true;
  }
  function syncButton() {
    const b = byId('f-face-floor');
    if (!b) return;
    const show = state.tab === 'rotation' && !state.rotCountry;
    b.classList.toggle('hidden', !show);
    const on = afActive();
    b.classList.toggle('active-btn', on);
    b.setAttribute('aria-pressed', on ? 'true' : 'false');
    if (on) for (const id of FACE_IDS) { const x = byId(id); if (x) x.classList.remove('active-btn'); }
  }
  function toggle() {
    if (state.tab !== 'rotation' || state.rotCountry) return;
    if (afActive()) {
      setOn(false);
      state.sort.rotation = { key: '_ord', dir: 'asc' };     // back to Performance, as clicking any active face does
    } else {
      state.rotModels = false; state.rotVal = false; state.rotFund = false; state.rotBonds = false;
      for (const k of OTHER_FACE_LS) lsSet(k, '0');
      setOn(true);
      state.sort.rotation = Object.assign({}, AF_SORT);
      if (AF.data === undefined) load().then(() => { if (afActive()) render(); });
    }
    render();
  }

  if (install()) {
    if (afActive()) { load().then(() => { if (afActive()) render(); }); render(); }
    else syncButton();
  }
})();
