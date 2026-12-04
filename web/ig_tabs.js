/* ◧ INFOGRAPHICS · tabs — app.js tabs' ⓘ Guides (Options lens, Option Pricer, Valuation Models, Levels, Technicals…), Asset floor, IPO, ETFs, Intraday, Options Desk, Model Hub (rollout lane, 2026-11-20).
   Passes for this area on top of the kit in web/infographics.js (window.IG: flow · meter · bars · howto · pair ·
   fig · fold · keepText · pass). Hook-in only: reads what the tab already rendered, never edits the tab's module.
   Resume: state/INFOGRAPHICS_STATE.md. Remove the script tag + css link in index.html to undo this file alone.

   What is here (lane report: state/LANE_ig-tabs.md):
   · ⓘ Guide pictures, one per app.js tab / Markets face — #metric-guide outlives renders, so every guide pass
     returns false and keys its own child (data-igt=<pass>); renderGuide() rewrites the host, the pass re-adds it.
     Numbers come from the first visible table row (read by th[data-key], never by header text) and from the
     Guide's own prose (regexes; a figure the prose no longer carries is simply left out of the picture).
   · IPO / ETF / Intraday / Options Desk "How to read" folds: a worked number or an annotated thumbnail at the
     top of the fold, the original words kept one click away behind "Full text".
   Patterns from the kit: IG.dbars (diverging bars around zero), IG.ci (estimate + interval vs a zero baseline),
   IG.split (behind stack: lost >50% | between | gained >50%), IG.vpair (★ held vs ⚠ no edge). */
(function () {
  'use strict';
  var IG = window.IG;
  if (!IG || !IG.pass) return;
  var esc = IG.esc, num = IG.num, sg = IG.sg, flow = IG.flow, meter = IG.meter, bars = IG.bars, fig = IG.fig, pair = IG.pair, howto = IG.howto, keepText = IG.keepText;

  /* ───────────────────────────── helpers ───────────────────────────── */
  function $(id) { return document.getElementById(id); }
  function txt(el) { return el ? el.textContent.replace(/\s+/g, ' ').trim() : ''; }
  function vis(el) { return !!(el && el.offsetParent); }
  function clamp(x, a, b) { return Math.max(a, Math.min(b, x)); }
  function f(s) { var v = parseFloat(String(s).replace(/[−–]/g, '-').replace(/,/g, '').replace(/^\+/, '')); return isFinite(v) ? v : null; }
  function fin(v) { return v != null && isFinite(v); }
  function nf(v, d) { return fin(v) ? Number(v).toLocaleString('en-US', { minimumFractionDigits: d || 0, maximumFractionDigits: d || 0 }) : '—'; }
  function dec(s) { var m = String(s).match(/\d\.(\d+)/); return m ? m[1].length : 0; }
  function tn(v) { return v > 0 ? 'pos' : v < 0 ? 'neg' : ''; }
  function ink(v, html) { return '<span class="' + tn(v) + '">' + html + '</span>'; }
  function sub(html) { return '<div class="ig-sub">' + html + '</div>'; }
  function cleanSym(s) { return String(s || '').replace(/^[☆★\s]+/, '').trim(); }
  function rx(s, re) { var m = String(s).match(re); return m || null; }

  /* the first visible row of the visible table.scanner that carries every key (th[data-key]) */
  function scan(keys, pick) {
    var tbls = document.querySelectorAll('table.scanner');
    for (var i = 0; i < tbls.length; i++) {
      var t = tbls[i];
      if (!vis(t) || !t.tHead || !t.tBodies[0]) continue;
      var hr = t.tHead.rows[t.tHead.rows.length - 1], idx = {};
      for (var c = 0; c < hr.cells.length; c++) { var k = hr.cells[c].getAttribute('data-key'); if (k) idx[k] = c; }
      if (!keys.every(function (k) { return k in idx; })) continue;
      var rows = t.tBodies[0].rows;
      for (var r = 0; r < rows.length && r < 400; r++) {
        var tr = rows[r];
        if (tr.cells.length < hr.cells.length - 1 || !vis(tr)) continue;     // band header rows span the table
        var R = rowObj(tr, idx);
        if (!pick || pick(R)) return R;
      }
    }
    return null;
  }
  function rowObj(tr, idx) {
    var R = {
      td: function (k) { return idx[k] != null ? tr.cells[idx[k]] : null; },
      t: function (k) { return txt(R.td(k)); },
      n: function (k) { return num(R.t(k)); },
    };
    R.sym = cleanSym(R.t('symbol'));
    return R;
  }
  /* a guide's ★ / ⚠ playbook labels (guide_cards.js chips once folded, the raw "a · b" span before) */
  function pbLabels(g) {
    var out = { use: [], avoid: [] };
    var rows = g.querySelectorAll(':scope > .guide-pb .guide-pb-row');
    [].forEach.call(rows, function (row) {
      var warn = !!row.querySelector('.pb-lab-warn');
      var chips = [].slice.call(row.querySelectorAll('.gc-chip')).map(txt);
      if (!chips.length) { var sp = row.querySelector(':scope > span'); chips = sp ? txt(sp).split(' · ') : []; }
      (warn ? out.avoid : out.use).push.apply(warn ? out.avoid : out.use, chips.filter(Boolean));
    });
    return out;
  }

  /* ───────────────────── patterns (dbars · ci · split · vpair promoted into the kit 2026-11-21) ───────────────────── */
  var dbars = IG.dbars, ci = IG.ci, vlist = IG.vlist, vpair = IG.vpair;
  /* lottery split: rows [{k, lost, gained, med, ref}] — what share lost more than half, what share gained more than half */
  function stack(rows) {
    return IG.split(rows.map(function (r) {
      return { k: r.k, ref: r.ref, s: r.med != null ? 'median ' + sg(r.med, 1, '%') : '',
        segs: [{ w: r.lost, lab: r.lost + '%', tone: 'neg' }, { w: Math.max(0, 100 - r.lost - r.gained), tone: 'mid' }, { w: r.gained, lab: r.gained + '%', tone: 'pos' }] };
    }), { key: [{ tone: 'neg', label: 'lost more than half in a year' }, { tone: 'pos', label: 'gained more than half' }] });
  }
  function steps(list) {
    return '<div class="ig-steps">' + list.filter(Boolean).map(function (s, i) {
      return '<div class="ig-stp"><span class="ig-n">' + (i + 1) + '</span><div class="ig-col">' + s + '</div></div>';
    }).join('') + '</div>';
  }
  function exTag(ex) { return ex ? ' <span class="ig-chip ig-t-ex">example numbers</span>' : ''; }
  var REF50 = '<span class="ig-t-key"><i class="ig-t-swo"></i> orange line = 50%, a coin flip</span>';

  /* ───────────────────────────── ⓘ Guide plumbing ───────────────────────────── */
  function face(id) { var b = $(id); return !!(b && b.classList.contains('active-btn') && !b.classList.contains('hidden')); }
  function descIs(g, re) { return re.test(txt(g.querySelector(':scope > .guide-desc'))); }
  function guide(name, test, build) {
    IG.pass(name, '#metric-guide', function (g) {
      if (g.style.display === 'none' || !g.firstElementChild) return false;
      var t = txt(g.querySelector(':scope > .block-title'));
      if (!t || !test(t, g)) return false;
      if (g.querySelector(':scope > [data-igt="' + name + '"]')) return false;
      var html = build(g, txt(g));
      if (!html) return false;
      var a = g.querySelector(':scope > .guide-pb') || g.querySelector(':scope > .block-title');
      a.insertAdjacentHTML('afterend', '<div class="ig-guide ig-t-guide' + (/^guide-(capital|valmodels|floor)$/.test(name) ? ' ig-t-face' : '') + '" data-igt="' + name + '">' + html + '</div>');
      return false;                                   // #metric-guide outlives renders: re-check every time
    });
  }

  /* ═══ Markets ▸ ◆ Capital ═══ ROIC − WACC first, then what growth the price needs against what was delivered */
  guide('guide-capital', function (t, g) { return /^markets\b/i.test(t) && (face('f-face-cap') || descIs(g, /^CAPITAL VIEW/)); }, function (g, P) {
    var r = scan(['req_cagr', 'hurdle', 'roic_spread', 'wacc'], function (R) { return R.sym && fin(R.n('req_cagr')) && fin(R.n('hurdle')) && fin(R.n('roic_spread')) && fin(R.n('wacc')); });
    var ex = !r;
    var v = ex ? { sym: 'Example', sp: 6.8, wacc: 12.9, req: 47.4, hur: 38.5, ix: 59.9, ev: 63.5, rr: -3.6, basis: '' }
      : { sym: r.sym, sp: r.n('roic_spread'), wacc: r.n('wacc'), req: r.n('req_cagr'), hur: r.n('hurdle'), ix: r.n('implied_x'), ev: r.n('ev_ebitda_now'), rr: r.n('x_vs_now'),
          basis: txt(r.td('hurdle') && r.td('hurdle').querySelector('.hbasis')).replace(/⚠/g, '').trim() };
    var sym = esc(v.sym), roic = v.sp + v.wacc, del = v.req - v.hur;
    var below = rx(P, /(\d+)% of covered US names sit below zero/);
    var s1 = flow([{ k: 'ROIC <small>what a dollar of capital earns</small>', v: nf(roic, 1) + '%', s: 'worked back: spread + WACC' }, '−',
      { k: 'WACC <small>what that dollar costs</small>', v: nf(v.wacc, 1) + '%' }, '=',
      { k: 'ROIC − WACC', v: ink(v.sp, sg(v.sp, 1, 'pp')), s: v.sp >= 0 ? 'reinvesting adds value' : 'every reinvested dollar makes the owner poorer' }])
      + sub('Read this first. Below zero, “the price demands little growth” is the market being right, not a bargain.' + (below ? ' ' + esc(below[1]) + '% of covered US names sit below zero.' : ''));
    var basis = v.basis ? 'trailing ' + esc(v.basis) + ' revenue growth' : 'trailing 5-year revenue growth (CAGR)';
    var s2 = flow([{ k: 'Req g <small>growth the price needs</small>', v: nf(v.req, 1) + '%', s: '7-year compound rate' }, '−',
      { k: 'Delivered', v: nf(del, 1) + '%', s: basis + ', worked back' }, '=',
      { k: 'Hurdle', v: ink(-v.hur, sg(v.hur, 1, 'pp')), s: v.hur > 0 ? 'the price needs it to grow faster than its own record' : 'the price already accepts a slowdown' }]);
    var tested = rx(P, /DESCRIPTIVE ONLY\s*—\s*TESTED (\d{4}-\d{2}-\d{2}) AND NOT PROVEN/);
    var m = meter({ k: 'Hurdle <small>where ' + sym + ' sits</small>', min: -25, max: 50, value: clamp(v.hur, -25, 50), vlab: sym + ' ' + sg(v.hur, 1, 'pp'),
      bands: [{ to: 0, label: 'accepts a slowdown', tone: 'posl' }, { to: 25, label: 'needs faster growth', tone: 'negl' }, { to: 50, label: 'needs much faster', tone: 'neg' }],
      marks: [{ v: 0, label: 'its own record' }], lo: '−25pp', hi: '+50pp' })
      + sub('Descriptive only' + (tested ? ': tested ' + esc(tested[1]) + ' and not proven' : '') + ' — read it as what the price asks for, never as a forecast of return.');
    var s4 = fin(v.ix) && fin(v.ev) && fin(v.rr) ? flow([{ k: 'Exit × <small>the price implies</small>', v: nf(v.ix, 1) + '×' }, '−', { k: 'EV/EBITDA today', v: nf(v.ev, 1) + '×' }, '=',
      { k: 'Re-rate', v: ink(v.rr, sg(v.rr, 1, '×')), s: v.rr < 0 ? 'the price already assumes the multiple shrinks' : 'the price needs the multiple to expand' }]) : '';
    return fig('◆ Capital asks one question backwards: what does today’s price already demand? Worked on ' + (ex ? 'example numbers' : '<b>' + sym + '</b>, the first row of the table') + '.' + exTag(ex),
      steps([s1, s2, m, s4]), { title: 'The capital columns in one picture' });
  });

  /* ═══ Markets ▸ ◇ Valuation Models ═══ route → lens → implied vs delivered = hurdle → its rank */
  guide('guide-valmodels', function (t, g) { return /^markets\b/i.test(t) && (face('f-face-val') || descIs(g, /^MODELS VIEW/)); }, function () {
    var r = scan(['vm_implied', 'vm_delivered', 'vm_hurdle'], function (R) { return R.sym && fin(R.n('vm_implied')) && fin(R.n('vm_delivered')) && fin(R.n('vm_hurdle')); });
    var ex = !r;
    var o = ex ? { sym: 'Example', route: 'Health care', lens: 'Peers', it: '50.5×', dt: '14.5×', ht: '+248.3%', hp: 98, read: 'Demanding' }
      : { sym: r.sym, route: r.t('vm_route_name'), lens: r.t('vm_lens_name'), it: r.t('vm_implied'), dt: r.t('vm_delivered'), ht: r.t('vm_hurdle'), hp: r.n('vm_h_pct'), read: r.t('vm_vdict') };
    var i = num(o.it), d = num(o.dt), h = num(o.ht), sym = esc(o.sym);
    var ratio = d ? (i / d - 1) * 100 : null, isRatio = fin(ratio) && Math.abs(ratio - h) <= Math.max(1, Math.abs(h) * 0.02) && !(Math.abs(i - d - h) < 0.15);
    var s1 = flow([{ k: 'Route', v: esc(o.route || '—'), s: 'the business type' }, '→', { k: 'Lens', v: esc(o.lens || '—'), s: 'the model that fits that type' }]);
    var s2 = isRatio
      ? flow([{ k: 'Implied', v: esc(o.it), s: 'what the price implies' }, '÷', { k: 'Delivered', v: esc(o.dt), s: 'what the business delivers' }, '=', { k: 'Ratio', v: nf(i / d, 2) + '×', cls: 'ig-carry' }, '−', { k: '', v: '1' }, '=',
        { k: 'Hurdle', v: ink(-h, esc(o.ht)), s: h > 0 ? 'needs more than delivered' : 'asks for less than delivered' }])
      : flow([{ k: 'Implied', v: esc(o.it), s: 'what the price implies' }, '−', { k: 'Delivered', v: esc(o.dt), s: 'what the business delivers' }, '=',
        { k: 'Hurdle', v: ink(-h, esc(o.ht)), s: h > 0 ? 'needs more than delivered' : 'asks for less than delivered' }]);
    var m = fin(o.hp) ? meter({ k: 'H %ile <small>this hurdle against every row on the same lens</small>', min: 0, max: 100, value: o.hp, vlab: sym + ' ' + nf(o.hp, 0),
      bands: [{ to: 20, label: 'priced low', tone: 'posl' }, { to: 80, label: '' }, { to: 100, label: 'demanding', tone: 'negl' }], lo: '0 asks least', hi: '100 asks most' }) : '';
    var rd = o.read ? sub('Read: <span class="ig-chip">' + esc(o.read) + '</span> · Hurdle &gt; 0 = Demanding, &lt; 0 = Priced low, on every lens. A shaded cell means that lens cleared the chronological split on that route; plain means look, do not lean.') : '';
    return fig('Every lens is one model run backwards: what the price implies, what the business delivers, the hurdle between them. Worked on ' + (ex ? 'example numbers' : '<b>' + sym + '</b>, the first row') + '.' + exTag(ex),
      steps([s1, s2, m + rd]), { title: 'The lens columns in one picture' });
  });

  /* ═══ Markets ▸ ▣ Asset floor ═══ three screens, the counts, and the lottery-ticket base rates */
  guide('guide-floor', function (t, g) { return /^markets\b/i.test(t) && (face('f-face-floor') || descIs(g, /^ASSET FLOOR/)); }, function (g, P) {
    var AF = window.__assetFloor && window.__assetFloor.AF, D = AF && AF.data;
    var mk = D && Array.isArray(D.markets) ? D.markets : [];
    var tot = mk.reduce(function (a, m) { ['names', 'cands', 'tier3', 'tier2', 'tier1'].forEach(function (k) { a[k] += +m[k] || 0; }); return a; }, { names: 0, cands: 0, tier3: 0, tier2: 0, tier1: 0 });
    var t3 = (rx(P, /TIER 3 ([^,]*?\([^)]*\))/) || [])[1] || 'net-nets', t2 = (rx(P, /TIER 2 ([^,]+?),/) || [])[1] || '', t1 = (rx(P, /TIER 1 ([^.]+?)\./) || [])[1] || '';
    var s1 = '';
    if (tot.names) {
      var sumOk = tot.tier3 + tot.tier2 + tot.tier1 === tot.cands;
      s1 = flow([{ k: 'Every company in the feed', v: nf(tot.names), s: mk.length + ' markets, cross-listings once' }, '→', { k: 'Pass a balance-sheet screen', v: nf(tot.cands), tone: 'acc' }])
        + flow([{ k: 'Tier 3', v: nf(tot.tier3), s: esc(t3) }, '+', { k: 'Tier 2', v: nf(tot.tier2), s: esc(t2) }, '+', { k: 'Tier 1', v: nf(tot.tier1), s: esc(t1) }]
          .concat(sumOk ? ['=', { k: 'Candidates', v: nf(tot.cands) }] : []));
    }
    var r = scan(['af_tier', 'af_floor', 'af_ey'], function (R) { return R.sym && fin(R.n('af_tier')); });
    if (r) s1 += sub('First row: <b>' + esc(r.sym) + '</b> — P/B ' + esc(r.t('af_pb')) + ' · Floor % ' + esc(r.t('af_floor')) + ' · EY ' + esc(r.t('af_ey')) + ' → Tier ' + esc(r.t('af_tier')) + ', Read <span class="ig-chip">' + esc(r.t('af_read')) + '</span>. A higher tier is a stricter screen, not a better bet.');
    var B = D && D.baserates && Array.isArray(D.baserates.rows) ? D.baserates.rows : [];
    var rows = B.filter(function (x) { return fin(x.gain50_pct) && fin(x.lose50_pct); }).map(function (x) {
      return { k: esc(x.screen), lost: +x.lose50_pct, gained: +x.gain50_pct, med: fin(x.median_ret_pct) ? +x.median_ret_pct : null, ref: /^universe$/i.test(x.screen) };
    });
    var s2 = rows.length ? stack(rows) + sub('US 2010–24, equal-weight baskets held 12 months. Cheap baskets swing both ways far more than the universe; the median lands near it, and what excess appeared came from small size, not cheapness. Nothing is measured outside the US.') : '';
    if (!s1 && !s2) return '';
    return fig('Nothing on this face is shaded: the three tiers are screens, and the base rates say names like these behaved like lottery tickets.', steps([s1, s2]), { title: 'The asset floor in one picture' });
  });

  /* ═══ Option Pricer (#models) ═══ the gate first, then implied − delivered = hurdle and its rank */
  guide('guide-pricer', function (t) { return /^option pricer\b/i.test(t); }, function (g, P) {
    var r = scan(['ol_implied', 'ol_delivered', 'ol_hurdle'], function (R) { return R.sym && fin(R.n('ol_implied')) && fin(R.n('ol_delivered')); });
    var ex = !r;
    var o = ex ? { sym: 'Example', lens: 'V · Vol', it: '32.0', dt: '24.5', ht: '+7.50 vp', hp: 84, sp: '3.1%', oi: '18,400', ov: '2,350', gate: 'Liquid' }
      : { sym: r.sym, lens: r.t('ol_lens_name'), it: r.t('ol_implied'), dt: r.t('ol_delivered'), ht: r.t('ol_hurdle'), hp: r.n('ol_h_pct'), sp: r.t('ol_spread_pct'), oi: r.t('ol_oi_total'), ov: r.t('ol_opt_vol'), gate: r.t('ol_gate') };
    var spCut = f((rx(P, /([\d.]+)%-wide market undoes/) || [])[1]) || 8, oiCut = f((rx(P, /second rung, at ([\d,]+)/) || [])[1]) || 2000, ovCut = f((rx(P, /third rung, at ([\d,]+)/) || [])[1]) || 200;
    function rung(k, t, ok, cut) {
      var v = num(t);
      return { k: k, v: fin(v) ? esc(t) : '—', s: fin(v) ? (ok(v) ? 'clears ' : 'fails ') + cut : 'not captured — gate reads ?', tone: fin(v) ? (ok(v) ? 'pos' : 'warn') : '', cls: fin(v) && !ok(v) ? 'ig-t-fail' : '' };
    }
    var gate = flow([rung('Spread %', o.sp, function (v) { return v <= spCut; }, '≤ ' + spCut + '%'), '→',
      rung('Open interest', o.oi, function (v) { return v >= oiCut; }, '≥ ' + nf(oiCut)), '→',
      rung('Contracts today', o.ov, function (v) { return v >= ovCut; }, '≥ ' + nf(ovCut)), '=',
      { k: 'Gate', v: esc(o.gate || '?'), s: 'Liquid = all three cleared' }])
      + sub('Spread first: an ' + spCut + '%-wide market undoes any edge the lens finds. A missing spread is “?”, not a failure — an off-session run captures no quotes.');
    var h = num(o.ht);
    var s2 = flow([{ k: 'Implied', v: esc(o.it), s: 'what the option charges' + (o.lens ? ' · ' + esc(o.lens) : '') }, '−', { k: 'Delivered', v: esc(o.dt), s: 'what the stock did, same unit' }, '=',
      { k: 'Hurdle', v: ink(-h, esc(o.ht)), s: h > 0 ? 'rich: the side a seller wants' : h < 0 ? 'cheap: the side a buyer wants' : 'price and record agree' }]);
    var m = fin(o.hp) ? meter({ k: 'H %ile <small>vs every name on the same lens</small>', min: 0, max: 100, value: o.hp, vlab: esc(o.sym) + ' ' + nf(o.hp, 0),
      bands: [{ to: 20, label: 'cheap', tone: 'posl' }, { to: 80, label: '' }, { to: 100, label: 'rich', tone: 'negl' }], lo: '0 charges least', hi: '100 charges most' }) : '';
    var cells = [];
    var sell = rx(P, /above \+8 the sell cell paid ([+−-]?[\d.]+) vol pts \[([\d.−-]+), ([\d.−-]+)\]/), buy = rx(P, /tested BUY cell \(([+−-]?[\d.]+) vol pts \[([\d.−-]+), ([\d.−-]+)\]\)/);
    if (buy) cells.push({ k: 'IV %ile ≤ 10 · buy', v: f(buy[1]), lo: f(buy[2]), hi: f(buy[3]), lab: sg(f(buy[1]), 2) });
    if (sell) cells.push({ k: 'Vol hurdle &gt; +8 · sell', v: f(sell[1]), lo: f(sell[2]), hi: f(sell[3]), lab: sg(f(sell[1]), 2) });
    var s3 = cells.length ? ci(cells, { min: -1, max: 5, zero: 'no edge' }) + sub('The measured cells, in vol points with their intervals: both clear zero. Every other hurdle on this face is context — read, do not lean.') : '';
    return fig('Read left to right as the decision is made: can it be traded, then what the option charges against what the stock delivered. Worked on ' + (ex ? 'example numbers (no row on screen yet)' : '<b>' + esc(o.sym) + '</b>, the first row') + '.' + exTag(ex),
      steps([gate, s2 + m, s3]), { title: 'The option-lens columns in one picture' });
  });

  /* ═══ Options Scanner ═══ the regime switch, the two worked columns, and what the audits measured */
  guide('guide-options', function (t) { return /^options scanner\b/i.test(t); }, function (g, P) {
    var hiCut = f((rx(P, /Above (\d+) = defined-risk/) || [])[1]) || 80, loCut = f((rx(P, /below (\d+) with a catalyst/) || [])[1]) || 10;
    var rp = scan(['iv_pctile'], function (R) { return R.sym && fin(R.n('iv_pctile')); });
    var m = meter({ k: 'IV %ile <small>share of the past year this name’s IV spent below today</small>', min: 0, max: 100, value: rp ? rp.n('iv_pctile') : null, vlab: rp ? esc(rp.sym) + ' ' + esc(rp.t('iv_pctile')) : '',
      bands: [{ to: loCut, label: 'buy window', tone: 'pos' }, { to: hiCut, label: '' }, { to: 100, label: 'sell, defined risk', tone: 'neg' }], lo: '0', hi: '100' })
      + sub('Below ' + loCut + ' with a catalyst is the window for long premium; above ' + hiCut + ', defined-risk selling only.' + (rp ? '' : ' No row on screen carries IV %ile yet.'));
    var r = scan(['straddle_edge', 'exp_move', 'iv30', 'rv20'], function (R) { return R.sym && fin(R.n('straddle_edge')) && fin(R.n('exp_move')); });
    var s2 = '';
    if (r) {
      var mean = fin(r.n('emp_move_mean')), empK = mean ? 'emp_move_mean' : 'emp_move', e = r.n('straddle_edge');
      s2 = flow([{ k: mean ? 'Emp Mean' : 'Emp Move', v: esc(r.t(empK)), s: 'how far ' + esc(r.sym) + ' has actually moved' }, '÷', { k: 'Exp Move', v: esc(r.t('exp_move')), s: 'what the straddle charges for' }, '=',
        { k: 'Edge', v: ink(e - 1, esc(r.t('straddle_edge'))), s: e > 1 ? 'options have underpriced its moves' : 'options have overpriced its moves' }]);
      if (fin(r.n('vrp'))) s2 += flow([{ k: 'IV30', v: esc(r.t('iv30')), s: 'what options charge' }, '−', { k: 'RV20', v: esc(r.t('rv20')), s: 'what the stock just delivered' }, '=',
        { k: 'VRP', v: ink(-r.n('vrp'), esc(r.t('vrp'))), s: r.n('vrp') > 0 ? 'options charge more than delivered' : 'options charge less than delivered' }]);
    }
    var cells = [], a;
    if ((a = rx(P, /IV %ile instead, which measures ([+−-][\d.]+) \[([+−-]?[\d.]+), ([+−-]?[\d.]+)\]/))) cells.push({ k: '★ IV %ile ≤ ' + loCut + ' · buy', v: f(a[1]), lo: f(a[2]), hi: f(a[3]), lab: sg(f(a[1]), 2) });
    if ((a = rx(P, /\(RV %ile ≥(\d+)\) it scores ([+−-][\d.]+) vol points \[([+−-]?[\d.]+), ([+−-]?[\d.]+)\]/))) cells.push({ k: '⚠ RV %ile ≥ ' + a[1] + ' · sell', v: f(a[2]), lo: f(a[3]), hi: f(a[4]), lab: sg(f(a[2]), 2) });
    if ((a = rx(P, /second leg of sell_premium it scores ([+−-][\d.]+) \[([+−-]?[\d.]+), ([+−-]?[\d.]+)\]/))) cells.push({ k: '⚠ RV %ile · 2nd leg', v: f(a[1]), lo: f(a[2]), hi: f(a[3]), lab: sg(f(a[1]), 2) });
    var s3 = cells.length ? ci(cells, { min: -2, max: 5, zero: 'always-sell baseline' }) + sub('Vol points against selling every day; the bar is the 95% interval. A bar that crosses zero = no measured edge. IV Rank is weaker still (an interval about six times wider); P/C and Skew were never measured as signals.') : '';
    return fig('IV %ile decides buy or sell; Edge and VRP size the gap; the audits say which columns earned a ★.', steps([m, s2, s3]), { title: 'The options columns in one picture' });
  });

  /* ═══ Strategy Board ═══ where the structure makes money at expiry, and why drift is taken out of P(emp) */
  guide('guide-optstrat', function (t) { return /^strategy board\b/i.test(t); }, function (g, P) {
    var r = scan(['breakevens', 'close', 'edge_pp', 'p_emp'], function (R) { return R.sym && (R.t('breakevens').match(/[\d.]+/g) || []).length && fin(R.n('close')) && fin(R.n('edge_pp')); });
    var s1 = '', s2 = '';
    if (r) {
      var be = (r.t('breakevens').match(/[\d.]+/g) || []).map(Number).sort(function (x, y) { return x - y; }), c = r.n('close'), credit = r.n('net_cost') < 0;
      var dir = r.t('direction'), lo = Math.min(be[0], c), hi = Math.max(be[be.length - 1], c), pad = Math.max((hi - lo) * 0.45, c * 0.04);
      var bands, keep = credit ? 'keeps the credit' : 'pays off', lose = 'loses';
      if (be.length >= 2) bands = [{ to: be[0], tone: credit ? 'negl' : 'posl', label: credit ? lose : keep }, { to: be[1], tone: credit ? 'posl' : 'negl', label: credit ? keep : lose }, { to: hi + pad, tone: credit ? 'negl' : 'posl', label: credit ? lose : keep }];
      else { var up = !/bear/i.test(dir); bands = [{ to: be[0], tone: up ? 'negl' : 'posl', label: up ? lose : keep }, { to: hi + pad, tone: up ? 'posl' : 'negl', label: up ? keep : lose }]; }
      s1 = meter({ k: esc(r.t('structure')) + ' on ' + esc(r.sym) + ' <small>at expiry · ' + esc(r.t('legs')) + '</small>', min: lo - pad, max: hi + pad, value: c, vlab: 'close ' + esc(r.t('close')),
        bands: bands, marks: be.map(function (b) { return { v: b, label: nf(b, dec(r.t('breakevens'))) }; }), lo: 'stock lower', hi: 'stock higher' })
        + sub('Orange ticks = breakevens, where the position crosses zero at expiry. ' + (credit ? 'Net $ ' + esc(r.t('net_cost')) + ' is a credit received' : 'Net $ ' + esc(r.t('net_cost')) + ' is the debit paid') + '; Max Loss ' + esc(r.t('max_loss')) + '.');
      var pe = r.n('p_emp'), ed = r.n('edge_pp'), pm = pe - ed;
      s2 = flow([{ k: 'P(emp)', v: esc(r.t('p_emp')), s: esc(r.sym) + '’s own history, drift removed' }, '−', { k: 'P(model)', v: nf(pm, 1) + '%', s: 'what the option price implies (worked back)' }, '=',
        { k: 'Edge', v: ink(ed, sg(ed, 1, 'pp')), s: 'the only column that can carry edge' }]) + sub('Read it with the number of independent windows behind it: a large edge on a dozen windows is noise.');
    }
    var b4 = rx(P, /scored ([\d.]+)% empirical against ([\d.]+)% model\s*—\s*an apparent \+([\d.]+)pp edge/), af = rx(P, /scores ([\d.]+)% vs ([\d.]+)%, i\.e\. NO edge/);
    var s3 = b4 && af ? pair({ t: 'Drift left in', b: flow([{ k: 'P(emp)', v: esc(b4[1]) + '%' }, '−', { k: 'P(model)', v: esc(b4[2]) + '%' }, '=', { k: 'Edge', v: '<span class="pos">+' + esc(b4[3]) + 'pp</span>' }]) + '<span class="ig-s">looks like an edge — it is the stock’s uptrend</span>' },
      { t: 'Drift removed', b: flow([{ k: 'P(emp)', v: esc(af[1]) + '%' }, '−', { k: 'P(model)', v: esc(af[2]) + '%' }, '=', { k: 'Edge', v: sg(f(af[1]) - f(af[2]), 1, 'pp') }]) + '<span class="ig-s">no edge — the right answer for a fairly priced option</span>' })
      + sub('A 13-day at-the-money long call on NVDA, measured 2026-08-29.') : '';
    if (!s1 && !s3) return '';
    return fig('Where the first structure on the board makes or loses money, how its Edge is built, and why the history is de-drifted first.', steps([s1, s2, s3]), { title: 'The strategy board in one picture' });
  });

  /* ═══ Open Interest ═══ read the gamma regime before the walls */
  function gamSvg(kind) {
    var path = kind === 'long' ? 'M2,30 C12,8 20,52 30,30 S44,14 52,30 S64,42 74,30 S86,22 94,30 S108,34 118,30 S136,28 158,30'
      : 'M2,52 C14,50 22,44 34,40 S56,36 64,30 S80,16 96,18 S120,10 130,8 S150,4 158,3';
    var lines = kind === 'long' ? '<line class="ig-t-gk" x1="0" x2="160" y1="30" y2="30"/>' : '<line class="ig-t-gk" x1="0" x2="160" y1="36" y2="36"/><line class="ig-t-gk" x1="0" x2="160" y1="16" y2="16"/>';
    return '<svg class="ig-t-gam" viewBox="0 0 160 60" preserveAspectRatio="none" aria-hidden="true">' + lines + '<path class="ig-t-gp" d="' + path + '"/></svg>';
  }
  guide('guide-oi', function (t) { return /^open interest\b/i.test(t); }, function (g) {
    var r = scan(['gex_regime'], function (R) { return R.sym && /gamma/i.test(R.t('gex_regime')); });
    var who = r ? r.t('gex_regime') : '';
    var lg = pair({ t: 'long_gamma' + (/long/i.test(who) ? ' · <b>' + esc(r.sym) + '</b>' : ''), b: gamSvg('long') + '<span class="ig-s">dealers <b>sell strength, buy weakness</b> — moves damp out and price pins near the big strike</span>' },
      { t: 'short_gamma' + (/short/i.test(who) ? ' · <b>' + esc(r.sym) + '</b>' : ''), b: gamSvg('short') + '<span class="ig-s">dealers <b>buy strength, sell weakness</b> — price can run straight through strikes that look like walls</span>' }, { vs: true })
      + sub('Orange dashes = the big open-interest strikes. A wall in a short-gamma name is not a wall. The sign is an assumption about who is long, and it inverts for covered-call ETFs.');
    var pb = pbLabels(g);
    var use = { 'Gamma': 'the regime: pin or run', 'OI $M': 'the book in money, comparable across share prices', 'C Dist': 'how far the biggest call strike caps a far call' };
    var bad = { 'Max Pain': 'folk metric: assumes every contract is held to expiry', 'MP Dist': 'never tested for convergence — no stored daily OI', 'OI Total': 'a stale contract count: a $5 stock’s wall looks 10× a $500 one’s' };
    var v = vpair((pb.use.length ? pb.use : Object.keys(use)).map(function (k) { return { k: esc(k), s: use[k] ? esc(use[k]) : '' }; }),
      (pb.avoid.length ? pb.avoid : Object.keys(bad)).map(function (k) { return { k: esc(k), s: bad[k] ? esc(bad[k]) : '' }; }), { ht: '★ Read in this order', nt: '⚠ Unvalidated — use γ Peak / OI $M instead' })
      + sub('A positioning map: nothing on this tab has been tested against forward returns.');
    return fig('What the open-interest book obliges dealers to do, drawn.', steps([lg, v]), { title: 'Open interest in one picture' });
  });

  /* ═══ Technicals ═══ */
  guide('guide-ma', function (t) { return /^moving averages\b/i.test(t); }, function (g, P) {
    var r = scan(['close', 'ma_price', 'dist_atr'], function (R) { return R.sym && fin(R.n('close')) && fin(R.n('ma_price')) && fin(R.n('dist_atr')) && R.n('dist_atr') !== 0; });
    var s1 = '';
    if (r) {
      var c = r.n('close'), m = r.n('ma_price'), d = r.n('dist_atr'), gap = c - m, dd = dec(r.t('close'));
      s1 = flow([{ k: 'Close', v: esc(r.t('close')), s: esc(r.sym) }, '−', { k: esc(r.t('ma')) + ' price', v: esc(r.t('ma_price')), s: 'the average under test' }, '=', { k: 'Gap', v: sg(gap, dd), cls: 'ig-carry' }, '÷',
        { k: 'ATR', v: '≈ ' + nf(Math.abs(gap / d), dd), s: 'one normal day, worked back' }, '=', { k: 'Dist (ATR)', v: esc(r.t('dist_atr')), s: d > 0 ? 'above the average' : 'below the average' }])
        + sub(esc(r.sym) + ' is ' + esc(r.t('pos')) + ' its ' + esc(r.t('ma')) + ', so the test reads as <b>' + esc(r.t('side')) + '</b> (support = price testing the average from above).');
    }
    var cr = rx(P, /bear crosses actually beat bull crosses on up-20d \(([\d.]+)% vs ([\d.]+)%\)/), held = rx(P, /held\W{0,6}only (\d+)%/), sym = rx(P, /\|edge\| ≤([\d.]+)pp with (\w+) of (\w+) flipping sign/);
    var s2 = cr ? bars([{ k: 'Bull cross (8 over 21)', v: f(cr[2]), lab: esc(cr[2]) + '%' }, { k: 'Bear cross (8 under 21)', v: f(cr[1]), lab: esc(cr[1]) + '%', tone: 'neg' }], { max: 100, ref: { v: 50, label: '' } })
      + sub('Up 20 days after an EMA 8/21 cross, 10 years of S&amp;P data: the bear cross did no worse than the bull cross' + (held ? ', and bear crosses “held” only ' + esc(held[1]) + '% of the time' : '') + '. ' + REF50) : '';
    var s2b = sym ? sub('MA stack: slightly inverse over ~1.2M symbol-days; edge-lab re-test |edge| ≤ ' + esc(sym[1]) + 'pp with ' + esc(sym[2]) + ' of ' + esc(sym[3]) + ' buckets flipping sign. Both are trend descriptions, not entries.') : '';
    var s3 = r && fin(r.n('hold10')) ? pair({ t: 'Hold 10d · ' + esc(r.sym) + ' <b>' + esc(r.t('hold10')) + '</b>', b: '<span class="ig-s">its own record (' + esc(r.t('tests_own')) + ' tests) blended with the pool — the one odds number that differs by name</span>' },
      { t: 'Up 10d <b>' + esc(r.t('up10')) + '</b>', b: '<span class="ig-s">pooled over ' + esc(r.t('n_tests')) + ' tests of ' + esc(r.t('ma')) + ' ' + esc(r.t('side')) + ' — the same for every name there, so it cannot rank names</span>' }, { vs: true }) : '';
    if (!s1 && !s2) return '';
    return fig('What the distance column measures, what the cross test found, and the one odds number that ranks names.', steps([s1, s2 + s2b, s3]), { title: 'Moving averages in one picture' });
  });

  guide('guide-highlow', function (t) { return /^levels\b/i.test(t); }, function (g, P) {
    var r = scan(['close', 'level_price', 'dist_atr'], function (R) { return R.sym && fin(R.n('close')) && fin(R.n('level_price')) && fin(R.n('dist_atr')) && R.n('dist_atr') !== 0; });
    var s1 = '';
    if (r) {
      var c = r.n('close'), lv = r.n('level_price'), d = r.n('dist_atr'), gap = c - lv, dd = dec(r.t('close'));
      s1 = flow([{ k: 'Close', v: esc(r.t('close')), s: esc(r.sym) }, '−', { k: 'Level', v: esc(r.t('level_price')), s: esc(r.t('level_type')) }, '=', { k: 'Gap', v: sg(gap, dd), cls: 'ig-carry' }, '÷',
        { k: 'ATR', v: '≈ ' + nf(Math.abs(gap / d), dd), s: 'worked back' }, '=', { k: 'Dist (ATR)', v: esc(r.t('dist_atr')), s: 'a test = within ±1 ATR' }])
        + (r.t('approach') ? sub('Approach: <b>' + esc(r.t('approach')) + '</b> — the dominant variable on this tab.') : '');
    }
    var mo = rx(P, /\(momentum\) breaks ~(\d+)% of the time/), br = [];
    if (mo) br.push({ k: 'From the far side (momentum)', v: f(mo[1]), lab: '~' + esc(mo[1]) + '%' });
    br.push({ k: 'A true test', v: 50, lab: '≈ coin flip', tone: 'neg' });
    if (r && fin(r.n('brk_model'))) br.push({ k: esc(r.sym) + ' · Break 10d', v: r.n('brk_model'), lab: esc(r.t('brk_model')) });
    var s2 = mo ? bars(br, { max: 100, ref: { v: 50, label: '' } }) + sub('How often price breaks THROUGH the level within 10 sessions. At a high a break is a breakout; at a low it is a breakdown — a high number on a low-test is a warning. ' + REF50) : '';
    var dz = [], a;
    if ((a = rx(P, /FROM BELOW snaps back \+([\d.]+)pp vs matched controls/))) dz.push({ k: '100d/250d low, approached from below', v: f(a[1]), lab: '+' + esc(a[1]) + 'pp', s: 'qualified candidate: null before 2016 — do not size off it' });
    if ((a = rx(P, /ALL-TIME low from above underperforms by −([\d.]+)pp/))) dz.push({ k: 'All-time low, approached from above', v: -f(a[1]), lab: '−' + esc(a[1]) + 'pp', s: 'confirmed (survives correction) — an avoid filter' });
    if ((a = rx(P, /stacked events went up10 ([\d.]+)% vs ([\d.]+)% for single-family/))) dz.push({ k: 'Near-MA confluence', v: f(a[1]) - f(a[2]), lab: sg(f(a[1]) - f(a[2]), 1, 'pp'), s: 'anti-predictive: confluence flags congestion' });
    var s3 = dz.length ? dbars(dz, { axis: ['worse than matched controls', 'better'] }) + sub('10-session return against matched controls, edge-lab re-validation 2000→2026. Every other bucket here is a descriptive pool rate.') : '';
    if (!s1 && !s2 && !s3) return '';
    return fig('How far price sits from the level, why the approach decides the break, and the two results that survived the re-test.', steps([s1, s2, s3]), { title: 'Levels in one picture' });
  });

  guide('guide-swing', function (t) { return /^swing scanner\b/i.test(t); }, function (g, P) {
    var dz = [], a;
    if ((a = rx(P, /−([\d.]+)pp train vs \+([\d.]+)pp test/))) { dz.push({ k: 'Score spread · 2016–22 (train)', v: -f(a[1]), lab: '−' + esc(a[1]) + 'pp' }); dz.push({ k: 'Score spread · 2023–26 (test)', v: f(a[2]), lab: '+' + esc(a[2]) + 'pp' }); }
    if ((a = rx(P, /\+([\d.]+)pp in the 2021-26 test window, p=([\d.]+)/))) dz.push({ k: 'Score spread · 2021–26 (test)', v: f(a[1]), lab: '+' + esc(a[1]) + 'pp', s: 'p = ' + esc(a[2]) + ': not significant', tone: 'nil' });
    var s1 = dz.length ? dbars(dz) + sub('Top-decile minus bottom-decile 10-session return. The sign flips between windows, so Score organises the board; it does not rank by expected return.') : '';
    var auc = rx(P, /test AUC ≈([\d.]+)/), pb = pbLabels(g);
    var v = vpair((pb.use.length ? pb.use : ['Score', 'Pullback', 'BBW %ile']).map(function (k) { return { k: esc(k), s: /score/i.test(k) ? 'organising heuristic, not an edge' : 'leans positive, not significant' }; }),
      (pb.avoid.length ? pb.avoid : ['RS 1m', 'RS 3m', 'Trend Eff', 'Vol Accum']).map(function (k) { return { k: esc(k), s: 'flat vs the next 10 sessions — weighted 0 in Score' }; }), { ht: '★ Organise with', nt: '⚠ Tested flat' })
      + (auc ? sub('An ML bake-off over every dashboard metric together found no tradeable structure either (test AUC ≈ ' + esc(auc[1]) + ').') : '');
    var r = scan(['score'], function (R) { return R.sym && fin(R.n('score')); });
    var s3 = r ? sub('First row: <b>' + esc(r.sym) + '</b> Score ' + esc(r.t('score')) + ' · Pullback ' + esc(r.t('pullback_atr')) + ' ATR · BBW %ile ' + esc(r.t('bbw_pctile')) + ' — read as where it sits on the board, not as odds.') : '';
    if (!s1) return '';
    return fig('What was tested on this tab and what held: the Score’s edge flips sign out of sample, and the classic momentum inputs are flat.', steps([s1, v + s3]), { title: 'The swing scanner in one picture' });
  });

  guide('guide-volume', function (t) { return /^volume climax\b/i.test(t); }, function (g, P) {
    var seg = rx(P, /\(full-history up-20d\):([^]*?)net bearish/);
    if (!seg) return '';
    var r = scan(['region', 'tier'], function (R) { return R.sym && R.t('region'); });
    var mine = r ? r.t('region').toLowerCase() : '';
    var rows = [], re = /(Taiwan|US|India|Japan|Hong Kong|KOREA|Korea)\s+([\d.]+)%/g, m;
    while ((m = re.exec(seg[1]))) {
      var nm = m[1] === 'KOREA' ? 'Korea' : m[1], val = f(m[2]), me = mine && (mine === nm.toLowerCase() || (nm === 'US' && /united states|^us$/.test(mine)));
      rows.push({ k: esc(nm) + (me ? ' · <b>' + esc(r.sym) + '</b>' : ''), v: val, lab: esc(m[2]) + '%', tone: val < 50 ? 'neg' : '' });
    }
    if (!rows.length) return '';
    var s1 = bars(rows, { max: 100, ref: { v: 50, label: '' } }) + sub('Up 20 days after a record-volume bar, by market. Korea resolves bearish — a Korean climax bar has marked a top, not a launch — so pooling markets averages two opposite signals. ' + REF50);
    var tiers = flow([{ k: 'HVQ', v: 'quarter', s: 'highest volume of the last quarter', tone: r && r.t('tier') === 'HVQ' ? 'acc' : '' }, '→', { k: 'HVY', v: 'year', s: 'highest of the year', tone: r && r.t('tier') === 'HVY' ? 'acc' : '' }, '→',
      { k: 'HVE', v: 'ever', s: 'highest ever', tone: r && r.t('tier') === 'HVE' ? 'acc' : '' }]) + (r ? sub('First row: <b>' + esc(r.sym) + '</b> · ' + esc(r.t('tier')) + ' · ' + esc(r.t('bar_type')) + ' (accumulation = up bar closing strong; distribution = down bar closing weak). Never re-tested out of sample: context, not a signal.') : '');
    return fig('Region first: the same record-volume bar means opposite things in different markets.', steps([s1, tiers]), { title: 'Volume climax in one picture' });
  });

  guide('guide-candles', function (t) { return /^candlesticks\b/i.test(t); }, function (g, P) {
    var r = scan(['up10', 'base_up10', 'edge10'], function (R) { return R.sym && fin(R.n('up10')) && fin(R.n('base_up10')) && fin(R.n('edge10')); });
    var s1 = r ? flow([{ k: 'Up 10d', v: esc(r.t('up10')), s: esc(r.t('pattern')) + ' · ' + esc(r.t('trend_ctx')) }, '−', { k: 'Base 10d', v: esc(r.t('base_up10')), s: 'any bar in the pool' }, '=',
      { k: 'Edge10', v: ink(r.n('edge10'), esc(r.t('edge10'))), s: 'pooled, so it repeats across names' }]) + sub('Worked on <b>' + esc(r.sym) + '</b>. A pooled rate against a base rate — not a matched control, and not a forecast for this name.') : '';
    var rng = rx(P, /Edges span −([\d.]+)pp to \+([\d.]+)pp and (\d+) of (\d+) tests survive/), ev = rx(P, /full universe, ([\d]+k) events: not one of the (\d+) patterns/);
    var s2 = rng ? meter({ k: 'Every pattern against its matched control' + (ev ? ' <small>' + esc(ev[2]) + ' patterns · ' + esc(ev[1]) + ' events</small>' : ''), min: -4, max: 4, value: null,
      bands: [{ to: -f(rng[1]), label: '' }, { to: f(rng[2]), label: 'all ' + (ev ? esc(ev[2]) : '') + ' land here', tone: 'negl' }, { to: 4, label: '' }],
      marks: [{ v: 0, label: 'no edge' }], lo: '−4pp', hi: '+4pp' }) + sub('Edges run from −' + esc(rng[1]) + 'pp to +' + esc(rng[2]) + 'pp, and <b>' + esc(rng[3]) + ' of ' + esc(rng[4]) + '</b> tests survive the multiple-testing check.') : '';
    var se = rx(P, /hammer’s ([\d,]+) events act like ~([\d,]+) independent ones/), inf = rx(P, /inflate the SEs ~([\d.]+)×/);
    var s3 = se ? pair({ t: 'Hammer events counted', b: '<span class="ig-t-big">' + esc(se[1]) + '</span><span class="ig-s">overlapping 10-day windows across names</span>' },
      { t: 'Act like', b: '<span class="ig-t-big">~' + esc(se[2]) + '</span><span class="ig-s">independent ones' + (inf ? ' — error bars ~' + esc(inf[1]) + '× wider' : '') + '; naive tests would have passed six patterns</span>' }) : '';
    if (!s1 && !s2) return '';
    return fig('Read this tab as a description of what printed: no pattern beat a matched control.', steps([s1, s2, s3]), { title: 'Candlesticks in one picture' });
  });

  guide('guide-chartpat', function (t) { return /^chart patterns\b/i.test(t); }, function (g, P) {
    var r = scan(['trigger_price', 'stop_price', 'target_mm', 'rr'], function (R) { return R.sym && fin(R.n('trigger_price')) && fin(R.n('stop_price')) && fin(R.n('target_mm')) && fin(R.n('rr')); });
    var s1 = '';
    if (r) {
      var tg = r.n('target_mm'), tr = r.n('trigger_price'), st = r.n('stop_price'), dd = dec(r.t('trigger_price')), bull = tg > tr;
      s1 = flow([{ k: 'Target MM', v: esc(r.t('target_mm')) }, '−', { k: 'Trigger', v: esc(r.t('trigger_price')) }, '=', { k: 'Reward', v: nf(Math.abs(tg - tr), dd), cls: 'ig-carry' }, '÷',
        { k: 'Risk', v: nf(Math.abs(tr - st), dd), s: 'trigger − stop ' + esc(r.t('stop_price')) }, '=', { k: 'R:R', v: esc(r.t('rr')), s: 'the trade the structure defines' }])
        + sub('Worked on <b>' + esc(r.sym) + '</b> · ' + esc(r.t('pattern')) + ' · ' + esc(r.t('status')) + (bull ? '' : ' (bearish: reward and risk flip sides)') + '. The geometry is real; take the direction from elsewhere.');
    }
    var tri = rx(P, /ascending triangle breaks out ([\d.]+)% vs a matched control’s ([\d.]+)%/), cnt = rx(P, /(\d+k) instances[^:]*:\s*not one of the (\d+) patterns/), bh = rx(P, /(\d+) of (\d+) tests survive/), pen = rx(P, /PENNANT breakouts are INVERTED, resolving ([\d.]+)pp WORSE/);
    var s2 = tri ? bars([{ k: 'Ascending triangle', v: f(tri[1]), lab: esc(tri[1]) + '%' }, { k: 'Matched control', v: f(tri[2]), lab: esc(tri[2]) + '%', tone: 'neg' }], { max: 100, ref: { v: 50, label: '' } })
      + sub('Brk% is pure geometry: the triangle breaks out as often as a control whose trigger sits as close as its stop. ' + REF50) : '';
    var s3 = (cnt || bh || pen) ? vpair([{ k: 'Status', s: 'is the level still ahead (forming) or crossed (breakout)?' }, { k: 'Dist→Trig', s: 'how near the decision is, in ATRs' }, { k: 'R:R', s: 'prices the trade the structure defines' }],
      [{ k: 'every pattern', v: bh ? esc(bh[1]) + ' of ' + esc(bh[2]) : '', s: 'tests survive' + (cnt ? ' · ' + esc(cnt[1]) + ' instances, ' + esc(cnt[2]) + ' patterns' : '') }].concat(pen ? [{ k: 'Pennant breakouts', v: '−' + esc(pen[1]) + 'pp', s: 'inverted vs matched controls — do not follow their direction' }] : []),
      { ht: '★ Use the geometry', nt: '⚠ The prediction failed' }) : '';
    if (!s1 && !s2) return '';
    return fig('What survives the audit is the geometry, not the prediction.', steps([s1, s2, s3]), { title: 'Chart patterns in one picture' });
  });

  /* ═══ Pre-open Gaps ═══ */
  guide('guide-gap', function (t) { return /^pre-open gaps\b/i.test(t); }, function (g, P) {
    var r = scan(['gap', 'gap_atr', 'atr_pct'], function (R) { return R.sym && fin(R.n('gap')) && fin(R.n('atr_pct')) && fin(R.n('gap_atr')); });
    var s1 = r ? flow([{ k: 'Gap %', v: esc(r.t('gap')), s: esc(r.sym) + ' vs its prior close' }, '÷', { k: 'ATR %', v: esc(r.t('atr_pct')), s: 'its normal day' }, '=',
      { k: 'Gap (ATR)', v: ink(r.n('gap_atr'), esc(r.t('gap_atr'))), s: 'normal days already moved before the bell' }]) + sub('Ranked in ATRs, not dollars: a one-ATR gap is a real dislocation in a quiet name and routine in a volatile one.') : '';
    var rows = [], re = /\+([\d]+(?:-[\d]+)?)% gap closed (-?[\d.]+)%|\+([\d]+-[\d]+)% closed (-?[\d.]+)%|above \+(\d+)% closed (-?[\d.]+)%/g, m;
    while ((m = re.exec(P))) {
      var lab = m[1] ? '+' + m[1] + '%' : m[3] ? '+' + m[3] + '%' : '&gt; +' + m[5] + '%', val = f(m[2] || m[4] || m[6]);
      rows.push({ k: 'Gap-up ' + esc(lab), v: val, lab: sg(val, 2, '%') });
    }
    var uni = rx(P, /against ([+−-]?[\d.]+)% for the universe/);
    if (uni) rows.push({ k: 'Every name, any day', v: f(uni[1]), lab: sg(f(uni[1]), 2, '%'), tone: 'nil' });
    var s2 = rows.length >= 2 ? dbars(rows) + sub('Same-day close after buying a gap-up at the open, 2.1M liquid US name-days 2018–2026: monotonically worse as the gap grows.') : '';
    var rev = rx(P, /gap DOWN of (\d+)-(\d+)% in a name still above its 200-DMA[^]*?earned \+([\d.]+)pp of 10-session alpha vs SPY \(n=([\d,]+), ±([\d.]+)\)/), deep = rx(P, /Past -(\d+)% that edge vanishes \(\+([\d.]+)% ±([\d.]+)\)/);
    var s3 = '';
    if (rev) {
      var a1 = f(rev[1]), a2 = f(rev[2]);
      s3 = meter({ k: 'Where a gap-down lands' + (r && r.n('gap') < 0 ? ' <small>' + esc(r.sym) + ' ' + esc(r.t('gap')) + '</small>' : ''), min: -14, max: 0, value: r && r.n('gap') < 0 ? clamp(r.n('gap'), -14, 0) : null, vlab: r ? esc(r.sym) + ' ' + esc(r.t('gap')) : '',
        bands: [{ to: -a2, label: 'too deep', tone: 'negl' }, { to: -a1, label: 'reversal band', tone: 'pos' }, { to: 0, label: 'shallow' }], marks: [], lo: '−14%', hi: '0%' })
        + sub('A gap DOWN of ' + a1 + '–' + a2 + '% in a name above its 200-DMA with 6-month RS over 60: <b>+' + esc(rev[3]) + 'pp</b> of 10-session alpha vs SPY (n ' + esc(rev[4]) + ', ±' + esc(rev[5]) + ') — the only setup here clearing two standard errors, and a candidate until re-tested.'
          + (deep ? ' Past −' + esc(deep[1]) + '% it vanishes (+' + esc(deep[2]) + '% ±' + esc(deep[3]) + '): those are breaks, not dips.' : ''));
    }
    var pa = rx(P, /percent ATR discriminates enormously \(under ([\d.]+)% → ([\d.]+)%, over ([\d.]+)% → ([\d.]+)%\)/), da = rx(P, /under \$(\d+) → ([\d.]+)% chance[^,]*, over \$(\d+) → ([\d.]+)%/);
    var s4 = pa && da ? bars([{ k: 'ATR under ' + esc(pa[1]) + '%', v: f(pa[2]), lab: esc(pa[2]) + '%' }, { k: 'ATR over ' + esc(pa[3]) + '%', v: f(pa[4]), lab: esc(pa[4]) + '%' },
      { k: 'ATR under $' + esc(da[1]), v: f(da[2]), lab: esc(da[2]) + '%', tone: 'neg' }, { k: 'ATR over $' + esc(da[3]), v: f(da[4]), lab: esc(da[4]) + '%', tone: 'neg' }], { max: 60 })
      + sub('Chance of a +10% move within ten sessions. Percent ATR separates outcomes; dollar ATR barely does, because it mostly measures share price.') : '';
    if (!s1 && !s2 && !s3) return '';
    return fig('Why the board leads with gap-downs: buying gap-ups loses, one gap-down band is the measured exception, and the gap is read in ATRs.', steps([s1, s2, s3, s4]), { title: 'Pre-open gaps in one picture' });
  });

  /* ═══ Daily Picks / Options Picks / Paper Trades ═══ scored forward: the scoreboards drawn, one row worked */
  function sbRows() {
    var t = document.querySelector('table.picks-sb-tbl');
    if (!vis(t) || !t.tBodies[0]) return [];
    return [].slice.call(t.tBodies[0].rows).map(function (tr) { return [].slice.call(tr.cells).map(txt); }).filter(function (c) { return c.length >= 3 && fin(num(c[2])); });
  }
  function alphaStrip(r, ret, alpha) {
    var rv = r.n(ret), av = r.n(alpha), spy = rv - av;
    return flow([{ k: 'To Date', v: ink(rv, esc(r.t(ret))), s: esc(r.sym) + ' since the call' }, '−', { k: 'SPY, same days', v: sg(spy, 1, '%'), s: 'worked back' }, '=', { k: 'α To Date', v: ink(av, esc(r.t(alpha))), s: 'the honest test: a rising tape lifts every long' }]);
  }
  guide('guide-picks', function (t) { return /^daily picks\b/i.test(t); }, function (g, P) {
    var sb = sbRows();
    var s1 = sb.length ? bars(sb.map(function (c) { var v = num(c[2]); return { k: esc(c[0]) + ' <small>n ' + esc(c[1]) + '</small>', v: v, lab: esc(c[2]), tone: v < 50 ? 'neg' : 'pos', tag: 'median α ' + esc(c[3] || '') }; }), { max: 100, ref: { v: 50, label: '' } })
      + sub('Share of calls that beat SPY at each horizon. ' + REF50) : '';
    var tail = rx(P, /(\d+)-(\d+)% of momentum-track names touch \+10% within ten sessions against (\d+)-(\d+)% for a random liquid name/);
    var s2 = tail ? bars([{ k: 'Momentum-track picks', v: (f(tail[1]) + f(tail[2])) / 2, lab: esc(tail[1]) + '–' + esc(tail[2]) + '%' }, { k: 'A random liquid name', v: (f(tail[3]) + f(tail[4])) / 2, lab: esc(tail[3]) + '–' + esc(tail[4]) + '%', tone: 'neg' }], { max: 100 })
      + sub('What held in every regime, 2022 included: how often a name touches +10% within ten sessions. Read the screen as a tail-frequency finder, not an alpha source.') : '';
    var r = scan(['ret_now', 'alpha_now'], function (R) { return R.sym && fin(R.n('ret_now')) && fin(R.n('alpha_now')) && R.n('ret_now') !== 0; });
    var s3 = r ? alphaStrip(r, 'ret_now', 'alpha_now') : '';
    if (!s1 && !s3) return '';
    return fig('My own screen, logged and scored forward: the scoreboard drawn, then one call’s α worked.', steps([s1, s2, s3]), { title: 'Daily picks in one picture' });
  });

  guide('guide-opicks', function (t) { return /^options picks\b/i.test(t); }, function (g) {
    var top = txt($('custom-top')), hit = [], re = /(bear call spread|bull put spread|bull call spread|bear put spread|iron condor|iron butterfly|long call|long put|long straddle|long strangle|short strangle|short straddle|covered call|cash-secured put|calendar)\s+([\d.]+)%/gi, m;
    while ((m = re.exec(top))) hit.push({ k: esc(m[1]), v: f(m[2]), lab: esc(m[2]) + '%', tone: f(m[2]) < 50 ? 'neg' : 'pos' });
    var s1 = hit.length ? bars(hit, { max: 100, ref: { v: 50, label: '' } }) + sub('Hit rate by structure, scored calls only. P&amp;L is intrinsic at today’s spot minus cost, not a mark-to-market. ' + REF50) : '';
    var r = scan(['net', 'legs', 'pnl_if_expiry_now', 'pnl_pct_of_risk'], function (R) { return R.sym && fin(R.n('pnl_if_expiry_now')) && fin(R.n('pnl_pct_of_risk')) && fin(R.n('net')); });
    var s2 = '';
    if (r) {
      var net = r.n('net'), cr = /cr/i.test(r.t('net')), legs = r.t('legs'), ks = (legs.match(/\d+(?:\.\d+)?(?=[CP])/g) || []).map(Number), pl = r.n('pnl_if_expiry_now');
      var types = legs.match(/[CP]\b/g) || [], risk = null, how = '';
      if (!cr) { risk = net * 100; how = 'debit ' + nf(net, 2) + ' × 100'; }
      else if (ks.length === 2 && types.length === 2 && types[0] === types[1]) { risk = (Math.abs(ks[1] - ks[0]) - net) * 100; how = '(width ' + nf(Math.abs(ks[1] - ks[0]), 2) + ' − credit ' + nf(net, 2) + ') × 100'; }
      if (fin(risk) && risk > 0) s2 = flow([{ k: 'P&amp;L now', v: ink(pl, esc(r.t('pnl_if_expiry_now'))), s: esc(r.sym) + ' · ' + esc(r.t('strategy')) }, '÷', { k: 'Max risk', v: nf(risk, 0), s: how }, '=',
        { k: '% of risk', v: ink(pl, esc(r.t('pnl_pct_of_risk'))) }]) + sub('Legs ' + esc(legs) + ' · ' + esc(r.t('net')) + ' · expires ' + esc(r.t('exp_date')) + '.');
    }
    if (!s1 && !s2) return '';
    return fig('One structure per name, scored forward: hit rates drawn, then one trade’s P&amp;L as a share of what it risks.', steps([s1, s2]), { title: 'Options picks in one picture' });
  });

  guide('guide-paper', function (t) { return /^paper trades\b/i.test(t); }, function () {
    var r = scan(['entry_close', 'close', 'ret_now', 'alpha_now'], function (R) { return R.sym && fin(R.n('entry_close')) && fin(R.n('close')) && fin(R.n('alpha_now')); });
    if (!r) return '';
    var s1 = flow([{ k: 'Entry Px', v: esc(r.t('entry_close')), s: esc(r.sym) + ' · ' + esc(r.t('entry_date')) }, '→', { k: 'Last Px', v: esc(r.t('close')) }, '=', { k: 'To Date', v: ink(r.n('ret_now'), esc(r.t('ret_now'))), s: 'last ÷ entry − 1' }]);
    var s2 = alphaStrip(r, 'ret_now', 'alpha_now') + sub('α Sec does the same against the name’s sector. MFE / MAE are the best and worst points since entry: ' + esc(r.t('mfe_pct')) + ' / ' + esc(r.t('mae_pct')) + '.');
    return fig('A simulated long, scored forward off real prices — the first row worked.', steps([s1, s2]), { title: 'Paper trades in one picture' });
  });

  /* ═══════════════════ IPO · ETF · Intraday · Options Desk folds ═══════════════════ */
  function colIdx(tbl) {
    var hr = tbl && tbl.tHead ? tbl.tHead.rows[tbl.tHead.rows.length - 1] : null, idx = {};
    if (hr) [].forEach.call(hr.cells, function (c, i) { var k = c.getAttribute('data-col'); if (k) idx[k] = i; });
    return idx;
  }
  function firstRow(sec, keys, pick) {
    var t = sec && sec.querySelector('table');
    if (!t || !t.tBodies[0]) return null;
    var idx = colIdx(t);
    if (!keys.every(function (k) { return k in idx; })) return null;
    var rows = t.tBodies[0].rows;
    for (var i = 0; i < rows.length && i < 200; i++) {
      var tr = rows[i];
      if (tr.cells.length < keys.length) continue;
      var R = rowObj(tr, idx);
      if (!pick || pick(R)) return R;
    }
    return null;
  }
  /* put a picture at the top of a module's "How to read" box, the original words behind "Full text" */
  function intoHow(box, html, keepOrig) {
    var orig = box.innerHTML;
    box.innerHTML = html + (keepOrig === false ? orig : keepText(orig));
  }
  function svgBox(svg) {
    var vb = (svg.getAttribute('viewBox') || '').split(/[\s,]+/).map(Number);
    return vb.length === 4 && vb[2] > 0 ? { w: vb[2], h: vb[3] } : null;
  }
  function pts(el) { return (el && el.getAttribute('points') || '').trim().split(/\s+/).map(function (p) { var a = p.split(','); return [+a[0], +a[1]]; }).filter(function (p) { return isFinite(p[0]) && isFinite(p[1]); }); }

  IG.pass('ipo-how', '.ipo-how', function (box) {
    var sec = box.closest('section.ipo-sec');
    if (!sec) return;
    var id = sec.id;
    if (id === 'ipo-co' || id === 'ipo-debuts') {
      var r = firstRow(sec, ['d1', 'since'], function (R) { return fin(R.n('d1')) && fin(R.n('since')); });
      if (!r) return;
      var d1 = r.n('d1') / 100, sn = r.n('since') / 100, dd = r.td('dd') ? r.n('dd') : null, name = esc(r.t(id === 'ipo-co' ? 'co' : 'deal').replace(/\s+[A-Z0-9.]+$/, '').slice(0, 40));
      var items = [{ k: 'Offer', v: '100', s: 'the IPO price, indexed' }, '→', { k: 'Day-1 close', v: nf(100 * (1 + d1), 1), s: esc(r.t('d1')) + ' = first close ÷ offer − 1' }];
      if (fin(dd) && dd < 0) items.push('→', { k: 'Peak close', v: nf(100 * (1 + sn) / (1 + dd / 100), 1), s: 'worked back from Peak → now ' + esc(r.t('dd')) });
      items.push('→', { k: 'Now', v: nf(100 * (1 + sn), 1), s: esc(r.t('since')) + ' since offer, split-corrected', tone: sn >= 0 ? 'pos' : '' });
      var val = r.td('vipo') && r.td('vnow') && r.t('vipo') && r.t('vnow') ? flow([{ k: 'Value at IPO', v: esc(r.t('vipo')), s: 'offer × today’s shares' }, '→', { k: 'Value now', v: esc(r.t('vnow')), s: 'TradingView market cap' }, '=', { k: 'Δ value', v: esc(r.t('dv')) }]) : '';
      intoHow(box, fig('One listing worked: <b>' + name + '</b>, the first row with prices. Per 100 of offer price:', flow(items) + val, { cls: 'ig-t-fig' }));
    } else if (id === 'ipo-calm') {
      var cell = [].slice.call(sec.querySelectorAll('td.ipo-cc')).filter(function (td) { return !td.classList.contains('ipo-cc0') && td.querySelector('.ipo-cc-1'); })[0];
      if (!cell) return;
      var tr = cell.parentElement, colI = [].indexOf.call(tr.cells, cell), th = sec.querySelector('thead tr') ? sec.querySelector('thead tr').cells[colI] : null;
      var where = esc(txt(tr.cells[0])) + ' × ' + esc(txt(th));
      var b = txt(cell.querySelector('.ipo-cc-1 b')), u = txt(cell.querySelector('.ipo-cc-u')), mix = txt(cell.querySelector('.ipo-cc-2')), hint = txt(cell.querySelector('.ipo-cc-3'));
      var pin = function (n) { return '<span class="ig-pin ig-pin-in">' + n + '</span>'; };
      var thumb = '<div class="ig-t-cell"><div class="ig-t-cellh">' + where + '</div><div><b class="ig-t-big">' + esc(b) + '</b>' + pin(1) + ' <span>' + esc(u) + '</span>' + pin(2) + '</div>'
        + '<div>' + esc(mix) + pin(3) + '</div>' + (hint ? '<div>' + esc(hint) + pin(4) + '</div>' : '') + '</div>';
      var notes = ['<b>Count</b> of deals whose <b>next</b> event (books open or close, allotment, pricing, listing) falls in this column.', '<b>Σ $</b> — the deal sizes added up; the cell’s wash deepens with it in square-root steps.',
        '<b>Stage mix</b> — how many open, price or list.'].concat(hint ? ['<b>Demand hint</b> in the market’s own word — India the grey-market premium, Hong Kong the over-subscription, the US priced above / within / below the range.'] : []);
      intoHow(box, fig('One real cell, labelled. Click a cell to list its deals underneath.', howto({ thumb: thumb, notes: notes }), { cls: 'ig-t-fig' }));
    } else if (id === 'ipo-path') {
      var svg = sec.querySelector('svg.ipo-pathc'), vb = svg && svgBox(svg);
      if (!vb) return;
      var med = pts(svg.querySelector('polyline.ipo-med')), band = pts(svg.querySelector('polygon.ipo-iqr')), zero = svg.querySelector('line.ipo-zero');
      if (med.length < 2) return;
      var X = function (p) { return clamp(p[0] / vb.w * 100, 2, 98).toFixed(1); }, Y = function (y) { return clamp(y / vb.h * 100, 3, 97).toFixed(1); };
      var mid = med[Math.floor(med.length / 2)], up = band.length ? band[Math.floor(band.length / 4)] : null, zy = zero ? +zero.getAttribute('y1') : null;
      var P = [{ x: X(med[0]), y: Y(med[0][1]) }];
      if (up) P.push({ x: X(up), y: Y(up[1]) });
      if (fin(zy)) P.push({ x: '6', y: Y(zy) });
      P.push({ x: X(med[med.length - 1]), y: Y(vb.h - 4) });
      var notes2 = ['<b>Median</b> return vs the offer at each horizon, starting at day 1; the number sits on the point.'].concat(up ? ['<b>Band</b> = the middle half of IPOs (25th to 75th percentile).'] : [])
        .concat(fin(zy) ? ['<b>0%</b> = back at the offer price.'] : []).concat(['<b>n</b> under each horizon falls to the right: only IPOs old enough count there.']);
      intoHow(box, fig('The chart above, labelled.', howto({ thumb: '<div class="ig-t-svgbox">' + svg.outerHTML + '</div>', pins: P, notes: notes2 }), { cls: 'ig-t-fig ig-t-wide' }));
    } else if (id === 'ipo-grow') {
      var rows = [].slice.call(sec.querySelectorAll('.ipo-gr')).map(function (el) { return { k: txt(el.querySelector('span')), v: txt(el.querySelector('b')) }; }).filter(function (x) { return x.k && fin(num(x.v)); });
      if (rows.length < 3) return;
      var items2 = [];
      rows.forEach(function (x, i) {
        var net = /price/.test(x.k), last = i === rows.length - 1;
        if (i) items2.push(net ? '=' : /dilution/.test(x.k) ? '÷' : '×');
        var mult = 1 + num(x.v) / 100;
        items2.push({ k: esc(x.k), v: net ? esc(x.v) : nf(mult, 2) + '×', s: net ? 'the median company’s price' : esc(x.v), tone: last ? 'acc' : '' });
      });
      intoHow(box, fig('The bars above as one sum: the price moves by revenue growth × the change in multiple, divided by any new shares.', flow(items2), { cls: 'ig-t-fig' }));
    }
  });

  IG.pass('etf-how', '.etf-how', function (box) {
    var sec = box.closest('section.etf-sec');
    if (!sec || sec.id !== 'etf-lev') return;
    var r = firstRow(sec, ['s', 'levf', 'r1y', 'fxu1y', 'dec1y'], function (R) { return fin(R.n('r1y')) && fin(R.n('fxu1y')) && fin(R.n('dec1y')); });
    var ex = pair({ t: 'Index <small>moves +10%, then −10%</small>', b: flow([{ k: 'start', v: '$100' }, '→', { k: 'day 1', v: '$110' }, '→', { k: 'day 2', v: '$99', tone: '' }]) + '<span class="ig-s">down <b>1%</b></span>' },
      { t: '3× fund <small>+30%, then −30%</small>', b: flow([{ k: 'start', v: '$100' }, '→', { k: 'day 1', v: '$130' }, '→', { k: 'day 2', v: '$91' }]) + '<span class="ig-s">down <b>9%</b>, not 3 × −1% = −3%: the missing 6 points are decay</span>' });
    var s2 = '';
    if (r) {
      var sym = esc(r.t('s').replace(/\d+(\.\d+)?×$/, '').replace(/new$/, ''));
      s2 = flow([{ k: sym + ' delivered, 1Y', v: ink(r.n('r1y'), esc(r.t('r1y'))), s: esc(r.t('levf')) + ' daily reset' }, '−', { k: 'Factor × underlying, 1Y', v: esc(r.t('fxu1y')), s: 'what ' + esc(r.t('levf')) + ' the plain fund made' }, '=',
        { k: 'Decay 1Y', v: ink(r.n('dec1y'), esc(r.t('dec1y'))), s: 'lost to the daily reset and fees' }]);
    }
    intoHow(box, fig('A daily-reset fund multiplies each DAY, not the year. The worked example, then the first fund in the table:', ex + s2, { cls: 'ig-t-fig' }));
  });

  IG.pass('ix-fold', 'details.ix-fold', function (d) {
    if (!/backtest/i.test(txt(d.querySelector('summary')))) return;
    var eq = d.parentElement && d.parentElement.querySelector('.ix-eq');
    var svg = eq && eq.querySelector('svg'), vb = svg && svgBox(svg);
    if (!vb) return;
    var champ = pts(svg.querySelector('polyline.ix-champ')), ref = svg.querySelector('line.ix-ref');
    if (champ.length < 2) return;
    var X = function (x) { return clamp(x / vb.w * 100, 3, 97).toFixed(1); }, Y = function (y) { return clamp(y / vb.h * 100, 4, 96).toFixed(1); };
    var end = champ[champ.length - 1], mid = champ[Math.floor(champ.length * 0.55)], zy = ref ? +ref.getAttribute('y1') : null;
    var P = [{ x: X(end[0]), y: Y(end[1]) }, { x: X(mid[0]), y: Y(mid[1]) }];
    if (fin(zy)) P.push({ x: X(vb.w * 0.2), y: Y(zy) });
    var title = txt(svg.querySelector('polyline.ix-champ title')) || 'the champion book';
    var notes = ['<b>Thick accent line</b> = ' + esc(title) + ': the running sum of its daily net returns, in %.', '<b>Slope</b> = return per day: −0.14 %/day is −14 bp a day, after costs.']
      .concat(fin(zy) ? ['<b>Dashed zero line</b>: a line ending below it lost money over the hold-out.'] : []);
    var b = d.querySelector('.ix-foldb') || d;
    if (b.querySelector('.ig-t-fig')) return;
    b.insertAdjacentHTML('afterbegin', fig('The hold-out chart, labelled.', howto({ thumb: '<div class="ig-t-svgbox">' + svg.outerHTML + '</div>', pins: P, notes: notes }), { cls: 'ig-t-fig ig-t-wide' }));
  });

  /* Options Desk ▸ strategy page ▸ "How to read this page": the page's own KPIs, labelled, and Edge worked.
     Reads only the strategy card (a candidate structure) — never the book (odesk/_local.json, book.json). */
  IG.pass('odesk-read', 'details.od-fold', function (d) {
    if (!/how to read this page/i.test(txt(d.querySelector('summary')))) return;
    var root = d.parentElement, kp = root && root.querySelectorAll('.od-kpis .od-kpi');
    if (!kp || !kp.length) return;
    var K = {};
    [].forEach.call(kp, function (k) { K[txt(k.querySelector('.l'))] = { v: txt(k.querySelector('.v')), s: txt(k.querySelector('.s')) }; });
    var pop = K['POP (history)'], edge = K['Edge'];
    var pin = function (n) { return '<span class="ig-pin ig-pin-in">' + n + '</span>'; };
    var cells = [], notes = [], n = 0;
    function add(lab, note) { var k = K[lab]; if (!k) return; n++; cells.push('<div class="ig-t-kpi"><span class="ig-t-kl">' + pin(n) + esc(lab) + '</span><b>' + esc(k.v) + '</b><small>' + esc(k.s) + '</small></div>'); notes.push(note); }
    add(K['Credit / lot'] ? 'Credit / lot' : 'Debit / lot', '<b>Credit / debit per lot</b> at the mid — what you receive or pay for one contract set (× 100 shares).');
    add('Max loss', '<b>Max loss</b> — the most it can lose; “uncapped” or “on ±30%” means the loss is unbounded beyond the chart.');
    add('POP (history)', '<b>POP (history)</b> — the share of past windows of the same length, moment-matched to today’s implied vol, in which this structure finished profitable. <b>model</b> under it is the lognormal at today’s vol.');
    add('Edge', '<b>Edge</b> = history − model, in percentage points: positive means the tape has been kinder to this structure than the option price assumes.');
    add('Breakeven', '<b>Breakeven</b> — where it crosses zero at expiry, read against the spot under it.');
    if (!cells.length) return;
    var s2 = '';
    var ph = pop && num(pop.v), pm = pop && num((pop.s.match(/model\s+([\d.]+)/) || [])[1]), ev = edge && num(edge.v);
    if (fin(ph) && fin(pm)) s2 = flow([{ k: 'POP (history)', v: esc(pop.v) }, '−', { k: 'POP (model)', v: nf(pm, 0) + '%' }, '=', { k: 'Edge', v: fin(ev) ? ink(ev, esc(edge.v)) : sg(ph - pm, 0, ' pp'), s: edge ? esc(edge.s) : '' }]);
    var host = document.createElement('div'), b = d;
    host.innerHTML = fig('This page’s own numbers, labelled.', howto({ thumb: '<div class="ig-t-kpis">' + cells.join('') + '</div>', notes: notes }) + s2, { cls: 'ig-t-fig' });
    var keep = [].slice.call(b.children).filter(function (c) { return c.tagName !== 'SUMMARY'; });
    var orig = keep.map(function (c) { return c.outerHTML; }).join('');
    keep.forEach(function (c) { c.remove(); });
    b.insertAdjacentHTML('beforeend', host.innerHTML + (orig ? keepText(orig) : ''));
  });
})();
