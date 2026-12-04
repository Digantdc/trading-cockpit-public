/* ◧ INFOGRAPHICS · company — Company view sub-tabs (Backlog, Moves, Earnings, Debt, Product, Compare-Backlog, Peers/Bonds notes) (rollout lane, 2026-11-20).
   Passes for this area on top of the kit in web/infographics.js (window.IG: flow · meter · bars · howto · pair ·
   fig · fold · keepText · pass). Hook-in only: reads what the tab already rendered (DOM text, bar geometry) or the
   globals the tab already loaded (BLG, MV, EDD, PLAB, CV); never edits the tab's module, never fetches.
   Every pass is wrapped by IG.pass (one run per freshly rendered element; errors are caught there).
   Resume: state/INFOGRAPHICS_STATE.md · lane report state/LANE_ig-company.md.
   Remove the script tag + css link in index.html to undo this file alone.

   Passes (selector → picture):
     co-blg-how     details.blg-how            coverage strip + years bars · book-to-bill strip + meter · burn rate · RPO vs tally pair
     co-mv-how      .mv-intro details.mv-how   Summary: parts-of-the-move strip, size strip + percentile, reaction meter ·
                                               What moved it: each part worked out (β × return) · Odds: base-rate strip
     co-mv-auto     section.mv-auto            computed-vs-researched pair + research status strip
     co-mv-nores    section.mv-nores           the same, on The story page
     co-edd-how     .edd-intro details.edd-how Summary: annotated quarter-read thumbnail · Management: answer-quality bars +
                                               non-answer meter · Targets: status tally
     co-edd-lite    section.edd-lite           research status strip (no deep dive yet)
     co-dbt-how     details.dbt-how            drawn-vs-size bars (real rows) · recourse vs non-recourse pair
     co-plab-how    section.plab-how > details composite score worked out + weights as bars · stance scale
     co-bc-more     details.bc-more            annotated copy of the panel's own bars · why rows are not additive
     co-peers-note  #cv-tw                     annotated thumbnail of the first rows (shading, ● best, median, Rank)
     co-cav         #cv-cav details.cv-more    how the peer set is picked, as a strip (live counts)
     co-bond-curve  #cv-curve                  annotated thumbnail of the issuer curve itself (dots, curve, spread line) */
(function () {
  'use strict';
  var IG = window.IG;
  if (!IG || !IG.pass) return;
  var esc = IG.esc, num = IG.num, sg = IG.sg, flow = IG.flow, meter = IG.meter, howto = IG.howto,
    pair = IG.pair, fig = IG.fig, chip = IG.chip, keepText = IG.keepText, fold = IG.fold;

  /* ───────────────────────────── helpers ───────────────────────────── */
  function txt(el) { return el ? el.textContent.replace(/\s+/g, ' ').trim() : ''; }
  function fin(v) { return typeof v === 'number' && isFinite(v); }
  function clamp(x, a, b) { return Math.max(a, Math.min(b, x)); }
  function safe(fn, d) { try { var v = fn(); return v === undefined || v === null ? d : v; } catch (e) { return d; } }
  function vt(html, v) { return '<span class="' + (v > 0 ? 'pos' : v < 0 ? 'neg' : '') + '">' + html + '</span>'; }
  function pc(v, d) { return sg(v, d == null ? 1 : d, '%'); }
  function trim(s, n) { s = String(s || ''); return s.length > n ? s.slice(0, n - 1).replace(/\s+\S*$/, '') + '…' : s; }
  function pts(x) { return fin(x) ? String(+x.toFixed(2)) : '—'; }
  function ord(n) { var v = n % 100; return n + (v >= 11 && v <= 13 ? 'th' : ['th', 'st', 'nd', 'rd'][n % 10] || 'th'); }
  function dsym(s) { return safe(function () { return dispSym(s); }, s) || s || ''; }
  /* money printed by the page ("$8.50B", "−$29.1B", "€1.2T") → millions */
  function money(s) {
    var m = String(s || '').replace(/,/g, '').match(/([−-])?\s*[^\d\s−-]*\s*(\d+(?:\.\d+)?)\s*([KMBT])?/i);
    if (!m) return null;
    var u = { K: 1e-3, M: 1, B: 1e3, T: 1e6 }[(m[3] || 'M').toUpperCase()];
    return (m[1] ? -1 : 1) * parseFloat(m[2]) * u;
  }
  /* move some children of a box behind "Full text"; returns their html */
  function take(nodes) {
    var h = nodes.map(function (n) { return n.outerHTML; }).join('');
    nodes.forEach(function (n) { n.remove(); });
    return h;
  }
  function pin(n) { return '<span class="ig-pin ig-pin-in">' + n + '</span>'; }
  function lis(ul) { return ul ? [].slice.call(ul.querySelectorAll(':scope > li')) : []; }
  /* the parts-of-a-whole bar: dashed outline = the whole (size, maximum), solid = the part (drawn, earned) */
  function partBars(rows, max) {
    max = max || Math.max.apply(null, rows.map(function (r) { return r.whole || 0; }).concat([1e-9]));
    return '<div class="igc-pb">' + rows.map(function (r) {
      var W = clamp((r.whole || 0) / max * 100, 0, 100), P = clamp((r.part || 0) / max * 100, 0, 100);
      return '<div class="igc-pbr"><span class="igc-pbk">' + r.k + '</span><span class="igc-pbt">'
        + '<i class="igc-pbw" style="width:' + W.toFixed(2) + '%"></i><i class="igc-pbp" style="width:' + P.toFixed(2) + '%"></i></span>'
        + '<span class="igc-pbv">' + r.lab + '</span></div>';
    }).join('') + '</div>';
  }
  /* plain bars with the number in its own column (never printed over a coloured bar): {k, v, lab, tone, dash} */
  function cbars(rows, max) {
    max = max || Math.max.apply(null, rows.map(function (r) { return Math.abs(r.v || 0); }).concat([1e-9]));
    return '<div class="igc-pb">' + rows.map(function (r) {
      var w = clamp(Math.abs(r.v || 0) / max * 100, 0, 100);
      return '<div class="igc-pbr"><span class="igc-pbk">' + r.k + '</span><span class="igc-pbt"><i class="' + (r.dash ? 'igc-pbw' : 'igc-pbp' + (r.tone ? ' igc-t-' + r.tone : ''))
        + '" style="width:' + Math.max(w, r.dash ? 0 : 0.6).toFixed(2) + '%"></i></span><span class="igc-pbv">' + r.lab + '</span></div>';
    }).join('') + '</div>';
  }
  /* a chip from the page, re-drawn with its own colour class (chip-green …) and escaped text */
  function chipOf(el) {
    if (!el) return '';
    var c = (el.className.match(/\bchip-(green|amber|red|blue|grey)\b/) || [])[0] || 'chip-grey';
    return '<span class="chip ' + c + '">' + esc(txt(el)) + '</span>';
  }
  /* a research-status strip: stages left to right, the one this company is at framed and labelled */
  function stages(list, at, who) {
    return flow(list.map(function (s, i) {
      return i === at ? Object.assign({}, s, { tone: 'acc', cls: 'igc-here', s: (s.s ? s.s + ' · ' : '') + '<b>' + who + ' is here</b>' }) : s;
    }).reduce(function (a, s, i) { if (i) a.push('→'); a.push(s); return a; }, []));
  }

  /* ═══ 1 · Backlog ▸ "How to read this tab" ═══
     Coverage, book-to-bill and the burn rate as the sums they are, in this company's own figures (the SEC
     backlog row, else the hand-curated order book), the tab's own reference points as bars, and the SEC
     backlog against the company's own tally as a pair. Definitions the pictures carry move behind "Full text". */
  function ddFor(dl, re) {
    var dts = dl.querySelectorAll(':scope > dt');
    for (var i = 0; i < dts.length; i++) if (re.test(txt(dts[i]))) return dts[i];
    return null;
  }
  /* "Boeing ≈ 7.6 years; a software company ≈ 1–2 years; a chip seller ≈ weeks." → bars */
  function blgRefs(dd) {
    var out = [];
    txt(dd).split(/;\s*|\.(?:\s+|$)/).forEach(function (seg) {
      var m = seg.match(/^(?:an? )?(.{2,40}?)\s*≈\s*(.+)$/i);
      if (!m) return;
      var who = m[1].trim(), what = m[2].trim(), ns = what.match(/\d+(?:\.\d+)?/g), v = null;
      if (ns) v = ns.map(parseFloat).reduce(function (a, b) { return a + b; }, 0) / ns.length;
      else if (/week/i.test(what)) v = 3 / 52;
      else if (/month/i.test(what)) v = 0.5;
      if (v != null) out.push({ who: who.charAt(0).toUpperCase() + who.slice(1), v: v, lab: '≈ ' + what.replace(/\byears?\b/, 'yrs') });
    });
    return out;
  }
  function covSub(c) {
    if (!fin(c)) return '';
    if (c < 1 / 12) return '≈ ' + Math.max(1, Math.round(c * 365)) + ' days of sales already signed';
    if (c < 1) return '≈ ' + Math.round(c * 12) + ' months of sales already signed';
    return 'years of today’s sales already signed';
  }
  IG.pass('co-blg-how', 'details.blg-how', function (d) {
    var dl = d.querySelector(':scope > dl'), sum = d.querySelector(':scope > summary');
    if (!dl || !sum) return;
    var B = typeof BLG !== 'undefined' ? BLG : null, S = B && B.S, sym = S ? S.symbol : '';
    var row = sym ? safe(function () { return blgSec(sym); }, null) : null;
    var k = row && row.k && !row.k.stale ? row.k : null, ccy = (row && row.ccy) || 'USD';
    var cur = sym ? safe(function () { return blgCur(sym); }, null) : null;
    var sel = cur && cur.side !== 'buyer' ? cur : null;
    var nm = esc(dsym(sym) || 'this company');
    var M = function (m) { return esc(safe(function () { return blgM(m, ccy); }, '$' + (m / 1e3).toFixed(1) + 'B')); };
    var L = function (bn) { return esc(safe(function () { return blgLoc(sel, bn); }, '$' + bn.toFixed(1) + 'B')); };
    var X2 = function (v) { return esc(safe(function () { return blgX2(v); }, v.toFixed(2) + '×')); };
    var YR = function (c) { return esc(safe(function () { return blgYrs(c); }, c.toFixed(1) + ' yrs')); };
    var SM = function (m) { return m >= 0 ? '+' + M(m) : M(m); };
    var drawn = {}, figs = [];

    /* coverage */
    var cov = null, covF = '', ex = false;
    if (k && fin(k.rpo) && fin(k.ttm) && k.ttm > 0) {
      cov = k.rpo / k.ttm;
      covF = flow([{ k: 'Backlog (SEC)', v: M(k.rpo), s: 'signed, not yet delivered' }, '÷', { k: 'Revenue, last 12 months', v: M(k.ttm) }, '=',
        { k: 'Coverage', v: YR(cov), s: covSub(cov) }]);
    } else if (sel && fin(sel.total_bn) && fin(sel.rev_ttm_bn) && sel.rev_ttm_bn > 0) {
      cov = sel.total_bn / sel.rev_ttm_bn;
      var ms = String(sel.measure || 'Order book');
      covF = flow([{ k: esc(ms.charAt(0).toUpperCase() + ms.slice(1)), v: L(sel.total_bn), s: 'company-reported' }, '÷', { k: 'Revenue, last 12 months', v: L(sel.rev_ttm_bn) }, '=',
        { k: 'Coverage', v: YR(cov), s: covSub(cov) }]);
    } else {
      ex = true;
      covF = flow([{ k: 'Backlog', v: '$76B', s: 'example' }, '÷', { k: 'Revenue, last 12 months', v: '$10B', s: 'example' }, '=', { k: 'Coverage', v: '7.6 yrs', s: covSub(7.6) }]);
    }
    var cdt = ddFor(dl, /^Coverage$/), refs = cdt ? blgRefs(cdt.nextElementSibling) : [];
    var br = [];
    if (cov != null && cov <= 60) br.push({ k: '<b>' + nm + '</b>', v: cov, lab: '<b>' + YR(cov) + '</b>' });
    refs.forEach(function (r) { if (!(sym === 'BA' && /^boeing$/i.test(r.who))) br.push({ k: esc(r.who), v: r.v, lab: esc(r.lab), dash: true }); });
    br.sort(function (a, b) { return b.v - a.v; });
    figs.push(fig(ex ? 'Coverage, with example numbers: ' + nm + ' has no backlog figure on file.' : 'Coverage: how many years of today’s sales ' + nm + ' has already signed.',
      covF + (br.length > 1 ? '<div class="ig-sub">Against the tab’s own reference points (dashed):</div>' + cbars(br) : ''), { cls: 'igc-blg-cov' }));
    drawn.cov = 1;

    /* book-to-bill */
    var b2b = null, bbF = '', per = 'quarter';
    var bbSub = function (v) { return v >= 1 ? 'above 1×: the backlog grows' : 'below 1×: the backlog shrinks'; };
    if (k && fin(k.b2b) && fin(k.add) && fin(k.revq) && k.revq > 0) {
      b2b = k.b2b;
      var o = k.add + k.revq;
      bbF = flow([{ k: 'Backlog change', v: vt(SM(k.add), k.add), s: 'closing ' + M(k.rpo) + ' − opening ' + M(k.rpo - k.add) }, '+', { k: 'Quarter revenue', v: M(k.revq), s: 'delivered in the quarter' }, '=', { k: 'Implied orders', v: M(o), s: 'new work signed' }])
        + flow([{ k: 'Implied orders', v: M(o) }, '÷', { k: 'Quarter revenue', v: M(k.revq) }, '=', { k: 'Book-to-bill', v: X2(b2b), s: bbSub(b2b) }]);
    } else if (k && fin(k.b2b_y) && fin(k.add_y) && fin(k.ttm) && k.ttm > 0) {
      b2b = k.b2b_y; per = 'year';
      var oy = k.add_y + k.ttm;
      bbF = flow([{ k: 'Backlog change, a year', v: vt(SM(k.add_y), k.add_y) }, '+', { k: 'Revenue, last 12 months', v: M(k.ttm) }, '=', { k: 'Implied orders', v: M(oy) }])
        + flow([{ k: 'Implied orders', v: M(oy) }, '÷', { k: 'Revenue, last 12 months', v: M(k.ttm) }, '=', { k: 'Book-to-bill', v: X2(b2b), s: bbSub(b2b) }]);
    } else if (sel && fin(sel.b2b_reported)) {
      b2b = sel.b2b_reported;
      bbF = fin(sel.orders_q_bn) && fin(sel.rev_q_bn)
        ? flow([{ k: 'Orders, quarter', v: L(sel.orders_q_bn), s: 'company-reported' }, '÷', { k: 'Revenue, quarter', v: L(sel.rev_q_bn) }, '=', { k: 'Book-to-bill', v: X2(b2b), s: bbSub(b2b) }])
        : flow([{ k: 'Book-to-bill', v: X2(b2b), s: 'as the company reports it' }]);
    }
    var bx = b2b == null;
    if (bx) {
      bbF = flow([{ k: 'Backlog change', v: '+$1.0B', s: 'example' }, '+', { k: 'Quarter revenue', v: '$5.0B', s: 'example' }, '=', { k: 'Implied orders', v: '$6.0B' }])
        + flow([{ k: 'Implied orders', v: '$6.0B' }, '÷', { k: 'Quarter revenue', v: '$5.0B' }, '=', { k: 'Book-to-bill', v: '1.20×', s: bbSub(1.2) }]);
    }
    var bv = bx ? 1.2 : b2b, hi = clamp(Math.ceil(Math.max(bv, 1) * 1.15 * 2) / 2, 2, 3);
    var bbM = meter({ min: 0, max: hi, value: clamp(bv, 0, hi), vlab: (bx ? 'example' : nm) + ' ' + (bx ? '1.20×' : X2(bv)),
      bands: [{ to: 1, tone: 'negl', label: 'backlog shrinks' }, { to: hi, tone: 'posl', label: 'backlog grows' }],
      marks: [{ v: 1, label: '1×' }], lo: '0×', hi: hi + '×' + (bv > hi ? '+' : '') });
    figs.push(fig((bx ? 'Book-to-bill, with example numbers: ' + nm + ' reports no orders figure.' : 'Book-to-bill for the latest ' + per + ': are new orders outrunning delivery?')
      + ' Orders are implied from the two backlog figures and revenue, so currency moves, acquisitions and cancellations land in them too.', bbF + bbM, { cls: 'igc-blg-b2b' }));
    drawn.b2b = 1; drawn.bridge = !bx && per === 'quarter';

    /* burn rate (only where the page itself shows it) */
    if (k && fin(k.conv_q) && fin(k.revq) && fin(k.add) && k.rpo - k.add > 0) {
      var cq = k.conv_q, cpt = cq * 100 >= 10 ? Math.round(cq * 100).toLocaleString('en-US') + '%' : (cq * 100).toFixed(1) + '%';
      figs.push(fig('Conversion: how fast the backlog turns into revenue.', flow([{ k: 'Quarter revenue', v: M(k.revq) }, '÷', { k: 'Backlog at the start of the quarter', v: M(k.rpo - k.add) }, '=',
        { k: 'Burn rate', v: cpt + ' <small>a quarter</small>', s: cq < 1 ? '≈ ' + YR(1 / (cq * 4)) + ' to deliver it all at this pace' : 'above 100%: most revenue never sat in the backlog' }]), { cls: 'igc-blg-conv' }));
      drawn.conv = 1;
    }

    /* SEC backlog vs the company's own tally */
    var gap = k && sel && fin(sel.total_bn) ? sel.total_bn * 1000 - k.rpo : null;
    figs.push(fig('Two different measures, shown side by side, never added together.', pair(
      { t: 'SEC backlog (RPO)' + (k ? ' <b>' + M(k.rpo) + '</b>' : ''), b: '<span class="ig-s">from each 10-Q / 10-K (SEC XBRL, the ASC 606 rule): contracts signed and not yet delivered. Work that can be cancelled without penalty and most short orders are left out.</span>' + (k ? '' : '<span class="ig-s">none on file for ' + nm + '</span>') },
      { t: 'Company tally (TCV, lease value)' + (sel && fin(sel.total_bn) ? ' <b>' + L(sel.total_bn) + '</b>' : ''), b: '<span class="ig-s">the company’s own “total contract value”: can include contracts not started yet, options and leases (leases are not RPO).</span>'
        + (gap != null && Math.abs(gap) >= 0.03 * k.rpo ? '<span class="ig-s"><b>' + (gap >= 0 ? '+' : '−') + M(Math.abs(gap)) + '</b> against the SEC figure</span>' : sel ? '' : '<span class="ig-s">none on file for ' + nm + '</span>') },
      { vs: true }), { cls: 'igc-blg-pair' }));
    drawn.rpo = drawn.tcv = 1;

    /* the definitions the pictures carry move behind "Full text"; the rest of the list stays open */
    var map = [[/^Backlog \(RPO\)/, 'rpo'], [/^Company tally/, 'tcv'], [/^Coverage$/, 'cov'], [/^Book-to-bill/, 'b2b'], [/^Conversion$/, 'conv'], [/^Backlog bridge$/, 'bridge']];
    var moved = [];
    [].slice.call(dl.querySelectorAll(':scope > dt')).forEach(function (dt) {
      var t = txt(dt), hit = map.filter(function (m) { return m[0].test(t) && drawn[m[1]]; })[0];
      if (hit && dt.nextElementSibling && dt.nextElementSibling.tagName === 'DD') moved.push(dt, dt.nextElementSibling);
    });
    var orig = take(moved);
    sum.insertAdjacentHTML('afterend', '<div class="igc-blg">' + figs.join('')
      + (orig ? keepText('<dl>' + orig + '</dl>', 'Full text of the definitions drawn above') : '') + '</div>');
  });

  /* ═══ 2 · Moves ═══ */
  var WLAB = { '1d': '1D', '1w': '1W', '1m': '1M', '3m': '3M' }, WLONG = { '1d': 'day', '1w': 'week', '1m': 'month', '3m': '3 months' };
  function mvCtx() {
    var V = typeof MV !== 'undefined' ? MV : null;
    if (!V || !V.cur || !V.cur.R) return null;
    var w = V.win || '1m', aw = typeof mvAW === 'function' ? mvAW(w) : (w === '1d' ? '1w' : w);
    return { R: V.cur.R, D: V.cur.D, S: V.cur.S || V.S, w: w, aw: aw, pg: V.pg, sym: esc(dsym((V.cur.S || V.S || {}).symbol)) };
  }
  function mvAttr(c) { var a = c.R.attr && c.R.attr[c.aw]; return a && fin(a.tot) ? a : null; }
  function mvSumStrip(a, aw) {
    return flow([
      { k: 'Market', v: vt(pc(a.mkt), a.mkt), s: esc(a.bm || 'its market') },
      '+', { k: 'Sector', v: vt(pc(a.sec), a.sec), s: esc(a.se || 'its sector') + ', beyond the market' },
      '+', { k: 'Sub-industry', v: vt(pc(a.ind), a.ind), s: a.ie ? esc(a.ie) + ', beyond the sector' : 'no industry series: folded into the sector' },
      '+', { k: 'Own', v: vt(pc(a.own), a.own), s: 'the company itself', tone: 'acc' },
      '=', { k: (WLAB[aw] || '') + ' move', v: vt(pc(a.tot), a.tot) }], { label: 'The move split into its four parts' });
  }
  function bet(b) { return fin(b) ? (b < 0 ? '−' : '') + Math.abs(b).toFixed(2) : '—'; }
  IG.pass('co-mv-how', '.mv-intro details.mv-how', function (d) {
    var c = mvCtx(), ul = d.querySelector(':scope > ul'), sum = d.querySelector(':scope > summary');
    if (!c || !ul || !sum || d.classList.contains('mv-bdmore')) return;
    var R = c.R, a = mvAttr(c), out = '', keep = [], why = '';
    var items = lis(ul);
    if (c.pg === 'sum') {
      if (a) {
        out += fig('What moved it: the four parts add up to the move exactly.', mvSumStrip(a, c.aw)
          + (fin(a.beta_m) && fin(a.bm_r) ? '<div class="ig-sub">Each part is a beta times a return, for example the market part:</div>'
            + flow([{ k: 'β to ' + esc(a.bm || 'its market'), v: bet(a.beta_m), s: 'measured on the year before the window' }, '×', { k: esc(a.bm || 'Market') + ' ' + esc(WLAB[c.aw] || ''), v: vt(pc(a.bm_r), a.bm_r) }, '=', { k: 'Market part', v: vt(pc(a.mkt), a.mkt) }]) : ''),
          { cls: 'igc-mv-attr' });
      }
      var z = R.z && R.z[c.w], ret = R.ret && R.ret[c.w], p = R.pct && R.pct[c.w];
      if (fin(z) && fin(ret) && z !== 0) {
        var s1 = Math.abs(ret / z);
        out += fig('Size: the move in units of this stock’s own typical move (σ, “sigma”).', flow([
          { k: (WLAB[c.w] || '') + ' move', v: vt(pc(ret), ret) }, '÷', { k: 'A typical ' + (WLONG[c.w] || '') + ' for ' + c.sym, v: s1.toFixed(1) + '%', s: '1σ: its own volatility over the year before' }, '=',
          { k: 'Size', v: sg(z, 1, 'σ'), s: Math.abs(z) >= 2 ? '2σ or more: unusual for this stock' : 'inside its normal range' }])
          + (fin(p) ? meter({ k: 'Larger than ' + Math.round(p) + '% of its same-length moves <small>since about 2021</small>', min: 0, max: 100, value: p, vlab: c.sym + ' ' + ord(Math.round(p)),
            bands: [{ to: 90 }, { to: 100, tone: 'c-amb' }], marks: [{ v: 90, label: 'top 10%' }], lo: '0 · smallest', hi: 'largest · 100' }) : ''), { cls: 'igc-mv-size' });
      }
      var v = c.D && c.D.verdict, rx = v && v.reaction, at = { underreaction: 0.5, fair: 1.5, overreaction: 2.5 }[rx];
      var B = R.base || {}, f1 = B.f1m || {};
      var base = fin(B.n) && fin(f1.med) ? '<div class="ig-sub">For scale, from the Odds page: after ' + Number(B.n).toLocaleString('en-US') + ' moves like this, the median next month against the market was <b class="' + (f1.med > 0 ? 'pos' : f1.med < 0 ? 'neg' : '') + '">' + pc(f1.med) + '</b>' + (fin(f1.hit) ? ', and the stock beat its market in ' + Math.round(f1.hit) + '% of cases' : '') + '.</div>' : '';
      out += fig('Reaction: the price change set against the change in the business.', meter({ min: 0, max: 3, value: at, vlab: at != null ? 'research: ' + esc(({ underreaction: 'Under-reaction', fair: 'Fair', overreaction: 'Over-reaction' })[rx]) : '',
        bands: [{ to: 1, label: 'Under-reaction' }, { to: 2, label: 'Fair' }, { to: 3, label: 'Over-reaction' }], lo: '◀ price moved less than the business', hi: 'price moved more ▶' })
        + (at == null ? '<div class="ig-sub">' + (c.D ? 'The research calls this one unclear.' : 'The reaction needs a researched read; ' + c.sym + ' has none yet, so there is no dot.') + '</div>' : '')
        + base, { cls: 'igc-mv-rx' });
      keep = items;
      why = 'An over-reaction needs evidence the business changed far less than the price. Stance is a research view, not personal advice; there are no price targets.';
    } else if (c.pg === 'what' && a) {
      var lines = [flow([{ k: 'β to the market', v: bet(a.beta_m) }, '×', { k: esc(a.bm || 'Market'), v: vt(pc(a.bm_r), a.bm_r) }, '=', { k: 'Market', v: vt(pc(a.mkt), a.mkt) }])];
      if (fin(a.se_r) && fin(a.bm_r)) lines.push(flow([{ k: 'β to the sector', v: bet(a.beta_s) }, '×', { k: esc(a.se || 'Sector') + ' ' + pc(a.se_r) + ' − market ' + pc(a.bm_r), v: vt(pc(a.se_r - a.bm_r), a.se_r - a.bm_r) }, '=', { k: 'Sector', v: vt(pc(a.sec), a.sec) }]));
      if (a.ie && fin(a.ie_r) && fin(a.se_r)) lines.push(flow([{ k: 'β to the sub-industry', v: bet(a.beta_i) }, '×', { k: esc(a.ie) + ' ' + pc(a.ie_r) + ' − sector ' + pc(a.se_r), v: vt(pc(a.ie_r - a.se_r), a.ie_r - a.se_r) }, '=', { k: 'Sub-industry', v: vt(pc(a.ind), a.ind) }]));
      lines.push(flow([{ k: 'The ' + (WLAB[c.aw] || '') + ' move', v: vt(pc(a.tot), a.tot) }, '−', { k: 'market + sector + sub-industry', v: vt(pc(a.mkt + a.sec + a.ind), a.mkt + a.sec + a.ind) }, '=', { k: 'Own', v: vt(pc(a.own), a.own), s: 'the company itself', tone: 'acc' }]));
      out += fig('Each step of the waterfall worked out. Betas come from the year <b>before</b> the window, so the window cannot flatter its own split; the sub-industry is an equal-weight average of same-market peers with the stock left out.', lines.join(''), { cls: 'igc-mv-what' });
      keep = items.slice(0, 1);
    } else if (c.pg === 'odds') {
      var Bo = R.base || {}, g1 = Bo.f1m || {}, g3 = Bo.f3m || {};
      if (fin(Bo.n) && (fin(g1.med) || fin(g3.med))) {
        var box = function (lab, f) { return fin(f.med) ? { k: lab, v: vt(pc(f.med), f.med), s: 'median against its market' + (fin(f.hit) ? ' · beat it in ' + Math.round(f.hit) + '%' : '') } : null; };
        var st = [{ k: 'Moves like this one', v: Number(Bo.n).toLocaleString('en-US') + ' <small>cases</small>', s: esc(trim(Bo.label || '', 90)) }, '→', box('Next month', g1), box('Next 3 months', g3)].filter(Boolean);
        out += fig('Base rates: every stock-month in our history, bucketed like this move (size against its market, earnings in the window or not, region), then what came next.', flow(st)
          + '<div class="igc-chips">' + chip('survivor-biased: delisted names are only partly in the history, so the rates lean optimistic', 'c-warn') + '</div>', { cls: 'igc-mv-odds' });
        keep = items.slice(0, 1);
      }
    }
    if (!out) return;
    var orig = take(keep);
    sum.insertAdjacentHTML('afterend', '<div class="igc-mv">' + out + (why ? '<p class="ig-why">' + why + '</p>' : '') + (orig ? keepText('<ul>' + orig + '</ul>') : '') + '</div>');
  });
  /* "Not researched yet": what every company gets from prices against what a researched read adds, and where this one is */
  function mvPairHtml() {
    var a = ['what moved it (market · sector · sub-industry · own)', 'size for this stock', 'rank among its peers', 'the valuation reset', 'odds after moves like this'];
    var b = ['the verdict: reaction · thesis · stance', 'drivers ranked by share of the move', 'investor concerns judged for validity', 'timeline and catalysts', 'a trigger and a kill line'];
    var li = function (x) { return '<li>' + x + '</li>'; };
    return pair({ t: 'Computed from prices · every company, nightly', b: '<ul class="igc-ul">' + a.map(li).join('') + '</ul>' },
      { t: 'Added by a researched read · sourced and dated', b: '<ul class="igc-ul">' + b.map(li).join('') + '</ul>', tone: 'c-res' }, { vs: true });
  }
  function mvStages(stat, who) {
    var at = /^queued/i.test(stat) ? 1 : 0;
    return stages([{ k: 'Every company', v: 'Computed', s: 'from prices, each night' }, { k: 'A big own-move', v: 'Queued', s: 'the biggest own-moves on the research list' },
      { k: 'Research lands', v: 'Researched', s: 'verdict, drivers, concerns, catalysts' }], at, who);
  }
  function mvNoRes(sec, extraKeep) {
    var c = mvCtx(), pills = sec.querySelector('.mv-pills');
    if (!pills) return;
    var chips = pills.querySelectorAll('.chip'), stat = txt(chips[chips.length - 1]);
    var who = c ? c.sym : 'This company';
    var keep = [].slice.call(sec.querySelectorAll(':scope > p.mv-wl')).concat(extraKeep || []);
    var orig = take(keep);
    var html = '<div class="igc-mvres">' + fig('Where ' + who + ' stands (research status: <b>' + esc(stat) + '</b>), and what a researched read would add to what is computed here.',
      mvStages(stat, who) + mvPairHtml(), { cls: 'igc-mv-res' }) + (orig ? keepText(orig) : '') + '</div>';
    var one = sec.querySelector(':scope > p.mv-one');                // the computed headline stays first
    (one || pills).insertAdjacentHTML('afterend', html);
  }
  IG.pass('co-mv-auto', 'section.mv-auto', function (sec) { mvNoRes(sec); });
  IG.pass('co-mv-nores', 'section.mv-nores', function (sec) {
    mvNoRes(sec, [].slice.call(sec.querySelectorAll(':scope > p')));
  });

  /* ═══ 3 · Earnings ═══ */
  function eddCtx() {
    var E = typeof EDD !== 'undefined' ? EDD : null;
    if (!E) return null;
    return { E: E, pg: E.pg, has: !!E.sym, Q: E.sym ? safe(function () { return eddQ(); }, null) : null, sym: esc(dsym(E.sym || (E.S && E.S.symbol))) };
  }
  /* Summary: one quarter-read, drawn small from the page's own cards, every part numbered */
  function eddThumb(root) {
    var rows = [], notes = [], n = 0;
    function add(html, note) { n++; rows.push('<div class="igc-er">' + pin(n) + '<div class="igc-erb">' + html + '</div></div>'); notes.push(note); }
    var vp = root.querySelector('.edd-verdict .edd-pills'), vts = [].slice.call(root.querySelectorAll('.edd-verdict [data-chip]'));
    if (vp || vts.length) {
      var parts = [], lab = '';
      if (vts.length) vts.slice(0, 3).forEach(function (t) {     // 2026-11-28: the verdict as call rows (.k label, .v the lit call, data-chip its colour)
        var c = (t.getAttribute('data-chip') || '').match(/^chip-(green|amber|red|blue|grey)$/) ? t.getAttribute('data-chip') : 'chip-grey';
        parts.push('<span class="igc-lab">' + esc(txt(t.querySelector('.k'))) + '</span><span class="chip ' + c + '">' + esc(txt(t.querySelector('.v'))) + '</span>');
      });
      else [].slice.call(vp.children).forEach(function (el) {
        if (el.classList.contains('lab')) lab = txt(el);
        else if (el.classList.contains('chip') && parts.length < 3) parts.push('<span class="igc-lab">' + esc(lab) + '</span>' + chipOf(el));
      });
      if (parts.length) add(parts.join(' '), '<b>Grade</b> is the quarter overall (strong · solid · mixed · weak · poor); <b>Thesis</b> says whether it strengthened, kept, weakened or broke the reason to own the business; <b>Tone</b> is how management sounded, the arrow against the prior call.');
    }
    var tiles = [].slice.call(root.querySelectorAll('.edd-tile'));
    var t = tiles.filter(function (x) { return x.querySelector('.edd-vg:not(.none)') && x.querySelector('.edd-street'); })[0]
      || tiles.filter(function (x) { return x.querySelector('.edd-vg:not(.none)'); })[0];
    if (t) {
      var kEl = t.querySelector('.k'), kk = kEl && kEl.firstChild && kEl.firstChild.nodeType === 3 ? kEl.firstChild.textContent.trim() : txt(kEl);
      var vEl = t.querySelector('.v'), vv = vEl ? txt(vEl).replace(/✓\s*TV/, '').trim() : '';
      var vg = t.querySelector('.edd-vg'), vcls = (vg.className.match(/\b(beat|miss|inline)\b/) || ['', ''])[1];
      var st = t.querySelector('.edd-street'), ok = !!t.querySelector('.edd-tvok');
      add('<span class="igc-tk">' + esc(kk) + '</span> <b class="igc-tv">' + esc(vv) + '</b>'
        + ' <span class="igc-vg igc-vg-' + (vcls || 'x') + '">' + esc(txt(vg)) + '</span>',
        '<b>vs own guide</b>: beat, in line or miss against the range the company itself gave for this quarter.');
      if (st || ok) add((st ? '<span class="igc-street">' + esc(txt(st)) + '</span>' : '') + (ok ? ' <span class="igc-ok">✓ TV</span>' : ''),
        '<b>Street</b> is TradingView’s consensus surprise, shown small and second. <b>✓ TV</b>: the figure matches TradingView’s reported number.');
    }
    var down = root.querySelector('.edd-shown ul.dn > li'), shown = root.querySelector('.edd-shown .edd-sv > div:first-child li b');
    if (down) {
      var tell = down.querySelector('.edd-tell'), sev = down.querySelector('.chip');
      add((shown ? '<div class="igc-sd"><span class="igc-lab">Shown</span> ' + esc(trim(txt(shown), 70)) + '</div>' : '')
        + '<div class="igc-sd igc-dn"><span class="igc-lab">Played down</span> ' + esc(trim(txt(down.querySelector('b')), 70)) + (tell ? ' <span class="igc-tell">' + esc(txt(tell)) + '</span>' : '') + (sev ? ' ' + chipOf(sev) : '') + '</div>',
        '<b>Played down</b>: what was buried in a footnote, redefined, dropped or dodged. The tag says how; the chip says how much it matters.');
    }
    var fl = [].slice.call(root.querySelectorAll('.edd-flgrid .edd-fl'));
    if (fl.length) {
      var dots = fl.map(function (b) {
        var ds = b.querySelectorAll('i.d'), cl = function (i) { return ((i && i.className.match(/\b([gar])\b/)) || ['', 'n'])[1]; };
        return '<span class="igc-fd" title="' + esc(txt(b.querySelector('span'))) + '"><i class="igc-d igc-d-' + cl(ds[0]) + '"></i>' + (ds[1] ? '<i class="igc-d igc-d2 igc-d-' + cl(ds[1]) + '"></i>' : '') + '</span>';
      }).join('');
      var fs = root.querySelector('.edd-flsum');
      add('<span class="igc-lab">Red flags</span><span class="igc-fds">' + dots + '</span>' + (fs ? ' <span class="igc-fsum">' + esc(txt(fs)) + '</span>' : ''),
        '<b>Red-flag scorecard</b>: 12 forensic tests. Green clean · amber watch · red · grey not applicable; a small second dot is the same test computed from TradingView data.');
    }
    var rx = root.querySelector('.edd-rxcard .edd-rx.main');
    if (rx) {
      var d1 = rx.querySelector('b'), ty = rx.querySelector('.muted');
      add('<span class="igc-lab">Day 1</span> <b class="' + (d1 && /\bup\b/.test(d1.className) ? 'pos' : d1 && /\bdn\b/.test(d1.className) ? 'neg' : '') + '">' + esc(txt(d1)) + '</b>' + (ty ? ' <span class="igc-ty">' + esc(txt(ty)) + '</span>' : ''),
        '<b>Reaction</b>: the day-1 move against this stock’s typical earnings move (the median of its previous reports), then the gap at the open, the 5-day and since-report moves, volume against its 20-day average.');
    }
    return rows.length ? howto({ thumb: '<div class="igc-eth">' + rows.join('') + '</div>', notes: notes }) : '';
  }
  var QUAL = [['direct', 'Direct', 'pos'], ['partial', 'Partial', 'amb'], ['deflected', 'Deflected', 'neg'], ['refused', 'Refused', 'neg'], ['deferred', 'Deferred', 'grey']];
  var TGT = [['hit', 'Hit', 'pos'], ['ahead', 'Ahead', 'pos'], ['on_track', 'On track', 'pos'], ['new', 'New', 'grey'], ['at_risk', 'At risk', 'amb'], ['slipped', 'Slipped', 'neg'], ['missed', 'Missed', 'neg'], ['dropped', 'Dropped', 'neg']];
  IG.pass('co-edd-how', '.edd-intro details.edd-how', function (d) {
    var c = eddCtx(), ul = d.querySelector(':scope > ul'), sum = d.querySelector(':scope > summary');
    if (!c || !c.has || !ul || !sum) return;
    if (d.closest('[data-edd-board]')) return;   // 2026-11-28: the Earnings season board (All companies tab) is not a quarter read
    var items = lis(ul), out = '', keep = [];
    var root = d.closest('#cv-edd-more') || document;
    if (c.pg === 'sum') {
      var th = eddThumb(root);
      if (th) { out = fig('One quarter-read, drawn small from the cards below, every part numbered.', th, { cls: 'igc-edd-sum' }); keep = items; }
    } else if (c.pg === 'mgmt' && c.Q) {
      var qs = c.Q.qa_stats || {}, asked = fin(qs.asked) ? qs.asked : QUAL.reduce(function (s, q) { return s + (fin(qs[q[0]]) ? qs[q[0]] : 0); }, 0);
      var rows = QUAL.filter(function (q) { return fin(qs[q[0]]); }).map(function (q) { return { k: q[1], v: qs[q[0]], lab: String(qs[q[0]]), tone: q[2] }; });
      if (asked > 0 && rows.length) {
        var non = ['deflected', 'refused', 'deferred'].reduce(function (s, k2) { return s + (fin(qs[k2]) ? qs[k2] : 0); }, 0), sh = non / asked * 100;
        var mx = Math.max(40, Math.ceil(sh * 1.25 / 10) * 10);
        out = fig('Answer quality on this call: ' + asked + ' analyst questions. Deflected = answered a different question; deferred = taken offline.', cbars(rows)
          + meter({ k: 'Non-answers <small>deflected + refused + deferred</small>', min: 0, max: mx, value: clamp(sh, 0, mx), vlab: c.sym + ' ' + Math.round(sh) + '%',
            bands: [{ to: 100 / 9 }, { to: mx, tone: 'c-amb' }], marks: [{ v: 100 / 9, label: 'typical call ≈ 1 in 9' }], lo: '0%', hi: mx + '%' })
          + '<div class="ig-sub">A share well above the orange mark is a tell.</div>', { cls: 'igc-edd-qa' });
        keep = items.filter(function (li) { return /Answer quality/.test(txt(li)); });
      }
    } else if (c.pg === 'tgt' && c.Q) {
      var tg = (c.Q.targets || []), cnt = {};
      tg.forEach(function (x) { var s = String(x.status || '').toLowerCase().replace(/[\s-]+/g, '_'); cnt[s] = (cnt[s] || 0) + 1; });
      var trs = TGT.filter(function (s) { return cnt[s[0]]; }).map(function (s) { return { k: s[1], v: cnt[s[0]], lab: String(cnt[s[0]]), tone: s[2] }; });
      if (trs.length) {
        out = fig('The targets ledger by status: ' + tg.length + ' targets, each set against the date management itself gave. A target that quietly disappears is marked dropped.', cbars(trs), { cls: 'igc-edd-tgt' });
        keep = items.filter(function (li) { return /^Status/.test(txt(li)); });
      }
    }
    if (!out) return;
    var orig = take(keep);
    sum.insertAdjacentHTML('afterend', '<div class="igc-edd">' + out + (orig ? keepText('<ul>' + orig + '</ul>') : '') + '</div>');
  });
  IG.pass('co-edd-lite', 'section.edd-lite', function (sec) {
    var c = eddCtx(), pills = sec.querySelector('.edd-pills');
    if (!pills) return;
    var st = txt(pills.querySelector('.chip')), who = c ? c.sym : 'This company';
    var labs = [].slice.call(pills.querySelectorAll('.lab')), nextEl = labs.filter(function (l) { return /^Next/.test(txt(l)); })[0];
    var nx = nextEl && nextEl.nextElementSibling && nextEl.nextElementSibling.tagName === 'B' ? txt(nextEl.nextElementSibling) : '';
    var at = /queued/i.test(st) ? 2 : /after next/i.test(st) ? 1 : -1;
    var strip = stages([{ k: 'Research list', v: 'On it', s: 'the AI and tech companies covered' }, { k: 'The company reports', v: 'Report', s: nx ? 'next: ' + esc(nx) : 'each quarter' },
      { k: 'Research runs in batches', v: 'Queued', s: 'after each report' }, { k: 'Deep dive written', v: 'Researched', s: 'Management, Targets and Risks fill in' }], at, who);
    var cap = at < 0 ? who + ' is <b>not on the research list</b>, so it never enters this flow: Numbers and the market reaction come from TradingView.' : 'How a deep dive gets written, and where ' + who + ' is now.';
    var line = sec.querySelector(':scope > p.edd-lline'), orig = line ? take([line]) : '';
    pills.insertAdjacentHTML('afterend', '<div class="igc-eddlite">' + fig(cap, strip, { cls: at < 0 ? 'igc-off' : '' }) + (orig ? keepText(orig) : '') + '</div>');
  });

  /* ═══ 4 · Bonds ▸ Debt & loans ▸ "How to read this card" ═══ */
  function dbtRows(card) {
    var t = card && card.querySelector('table');
    if (!t || !t.tHead || !t.tBodies[0]) return [];
    var hs = [].slice.call(t.tHead.rows[t.tHead.rows.length - 1].cells).map(txt);
    var ix = function (re) { for (var i = 0; i < hs.length; i++) if (re.test(hs[i])) return i; return -1; };
    var iF = ix(/^Facility/), iB = ix(/^Borrower/), iK = ix(/^Backed/), iS = ix(/^Size/), iD = ix(/^Drawn/);
    return [].slice.call(t.tBodies[0].rows).map(function (r) {
      var cell = function (i) { return i >= 0 ? r.cells[i] : null; };
      var nmEl = cell(iF) && (cell(iF).querySelector('span') || cell(iF));
      var bor = txt(cell(iB)), size = money(txt(cell(iS))), drawn = money(txt(cell(iD)));
      return { name: txt(nmEl), bor: bor, back: txt(cell(iK)), size: /\d/.test(txt(cell(iS))) ? size : null, drawn: /\d/.test(txt(cell(iD))) ? drawn : null,
        sizeT: txt(cell(iS)), drawnT: txt(cell(iD)), non: /non-recourse/i.test(bor), rec: /\brecourse\b/i.test(bor) && !/non-recourse/i.test(bor) };
    }).filter(function (r) { return r.name; });
  }
  function bn(m) { return fin(m) ? (Math.abs(m) >= 1e3 ? '$' + (m / 1e3).toFixed(m >= 1e5 ? 0 : m >= 1e4 ? 1 : 2) + 'B' : '$' + Math.round(m) + 'M') : '—'; }
  IG.pass('co-dbt-how', 'details.dbt-how', function (d) {
    var sum = d.querySelector(':scope > summary'), ul = d.querySelector(':scope > ul');
    if (!sum || !ul) return;
    var rows = dbtRows(d.closest('#cv-debt') || d.parentElement && d.parentElement.parentElement), out = '';
    var sized = rows.filter(function (r) { return fin(r.size) && r.size > 0 && fin(r.drawn); }).sort(function (a, b) { return b.size - a.size; }).slice(0, 4);
    if (sized.length) {
      out += fig('Drawn against size, from the table’s own rows: the dashed outline is the commitment, the solid bar what is outstanding. A delayed-draw term loan fills up in chunks as equipment is bought.',
        partBars(sized.map(function (r) {
          return { k: esc(trim(r.name, 34)), whole: r.size, part: Math.min(r.drawn, r.size), lab: '<b>' + esc(r.drawnT) + '</b> of ' + esc(r.sizeT) + ' · ' + Math.round(r.drawn / r.size * 100) + '% drawn' };
        })), { cls: 'igc-dbt-dd' });
    }
    var sumOf = function (f) { var x = rows.filter(f); return { n: x.length, m: x.reduce(function (s, r) { return s + (fin(r.drawn) ? r.drawn : 0); }, 0), first: x[0] }; };
    var R = sumOf(function (r) { return r.rec; }), N = sumOf(function (r) { return r.non; });
    var here = function (o) { return o.n ? '<span class="ig-s"><b>' + bn(o.m) + '</b> drawn across ' + o.n + ' loan' + (o.n === 1 ? '' : 's') + ' in this table</span>' : '<span class="ig-s">none in this table</span>'; };
    var exN = N.first ? '<span class="ig-s">e.g. ' + esc(trim(N.first.name, 40)) + (N.first.back && N.first.back !== '—' ? ', repaid from the ' + esc(trim(N.first.back, 40)) : '') + '</span>' : '';
    out += fig('Recourse or not: who lenders can take from if the loan goes bad. An SPV is a special-purpose subsidiary set up for one financing.', pair(
      { t: 'Recourse', b: '<div class="igc-rc" aria-hidden="true"><span class="igc-lend">Lenders</span><span class="igc-arw">→</span><span class="igc-co igc-hit">Parent company <span class="igc-spv">SPV</span></span></div>'
        + '<span class="ig-s">the parent borrows or guarantees: lenders can claim from the whole company</span>' + here(R) },
      { t: 'Non-recourse', b: '<div class="igc-rc" aria-hidden="true"><span class="igc-lend">Lenders</span><span class="igc-arw">→</span><span class="igc-co igc-dim">Parent <span class="igc-spv igc-hit">SPV: equipment + customer contract</span></span></div>'
        + '<span class="ig-s">lenders can take only what is inside the SPV; the parent is not on the hook. The debt still sits in the consolidated balance sheet, and the SPV’s cash goes to these lenders first.</span>' + here(N) + exN, tone: 'c-res' },
      { vs: true }), { cls: 'igc-dbt-rec' });
    var keep = lis(ul).filter(function (li) { return /^(Drawn|Borrower)/.test(txt(li)); });
    var orig = take(keep);
    sum.insertAdjacentHTML('afterend', '<div class="igc-dbt">' + out + (orig ? keepText('<ul class="cv-note">' + orig + '</ul>') : '') + '</div>');
  });

  /* ═══ 5 · Product ▸ "How to read this page" ═══ */
  IG.pass('co-plab-how', 'section.plab-how > details', function (d) {
    var P = typeof PLAB !== 'undefined' ? PLAB : null, D = P && P.idx, W = D && D.weights;
    var sum = d.querySelector(':scope > summary'), ul = d.querySelector(':scope > ul');
    if (!W || !D.rows || !sum || !ul) return;
    var sym = P.sym || (P.S && P.S.symbol), r = D.rows[sym], ex = false;
    if (!r) { sym = (D.top || [])[0]; r = sym && D.rows[sym]; ex = true; }
    if (!r) return;
    var nm = esc(dsym(sym)), POS = typeof PLAB_POS !== 'undefined' ? PLAB_POS : {}, ST = typeof PLAB_STANCE !== 'undefined' ? PLAB_STANCE : {};
    var role = 0, roleK = '';
    (r.themes || []).forEach(function (t) { var w = (W.role || {})[t.role]; if (fin(w) && w > role) { role = w; roleK = t.role; } });
    var moat = fin(r.ms) ? r.ms / 10 * 3 : 0, pos = (W.position || {})[r.pos] || 0, bt = (W.breakthrough || {})[r.bt] || 0, cv = (W.conviction || {})[r.conv] || 0;
    var mxRole = Math.max.apply(null, Object.values(W.role || { a: 3 })), mxPos = Math.max.apply(null, Object.values(W.position || { a: 2 }));
    var mxBt = Math.max.apply(null, Object.values(W.breakthrough || { a: 1 })), mxCv = Math.max.apply(null, Object.values(W.conviction || { a: 0.5 }));
    var max = mxRole + 3 + mxPos + mxBt + mxCv, score = fin(r.score) ? r.score : role + moat + pos + bt + cv;
    var CONV = { h: 'high', m: 'medium', l: 'low' };
    var strip = flow([
      { k: 'Best theme role', v: pts(role), s: esc(roleK || 'none') }, '+', { k: 'Moat', v: pts(moat), s: (fin(r.ms) ? r.ms : '—') + '/10 × 3' }, '+',
      { k: 'Position', v: pts(pos), s: esc(POS[r.pos] || r.pos || '—') }, '+', { k: 'Breakthrough', v: pts(bt), s: esc(r.bt || 'no') }, '+',
      { k: 'Conviction', v: pts(cv), s: esc(CONV[r.conv] || r.conv || '—') }, '=', { k: 'Composite score', v: pts(score) + ' <small>of ' + pts(max) + '</small>' }], { label: 'Composite score worked out' });
    var wb = partBars([
      { k: 'Theme role', whole: mxRole, part: role, lab: '<b>' + pts(role) + '</b> of ' + pts(mxRole) },
      { k: 'Moat', whole: 3, part: moat, lab: '<b>' + pts(moat) + '</b> of 3' },
      { k: 'Position', whole: mxPos, part: pos, lab: '<b>' + pts(pos) + '</b> of ' + pts(mxPos) },
      { k: 'Breakthrough', whole: mxBt, part: bt, lab: '<b>' + pts(bt) + '</b> of ' + pts(mxBt) },
      { k: 'Conviction', whole: mxCv, part: cv, lab: '<b>' + pts(cv) + '</b> of ' + pts(mxCv) }], mxRole);
    var wts = '<div class="ig-sub">Weights: role ' + Object.keys(W.role || {}).map(function (k2) { return esc(k2) + ' ' + W.role[k2]; }).join(' · ')
      + '; position ' + Object.keys(W.position || {}).map(function (k2) { return esc(k2.replace('_', ' ')) + ' ' + W.position[k2]; }).join(' · ') + '.</div>';
    var out = fig((ex ? 'Composite score worked out on <b>' + nm + '</b>, the #1 on the Landscape (this company has no researched profile yet).' : 'Composite score worked out for <b>' + nm + '</b>: five parts added up.')
      + ' A ranking aid, not a rating.', strip + '<div class="ig-sub">Each part against its most (dashed outline = the most a part can add):</div>' + wb + wts, { cls: 'igc-plab-score' });
    var order = Object.keys(ST);
    if (order.length && ST[r.stance]) {
      out += fig('Stance: from owning a choke point to an unproven bet. ' + nm + ' is <b>' + esc(ST[r.stance][0]) + '</b>: ' + esc(ST[r.stance][2] || '') + '.',
        '<div class="igc-stance">' + order.map(function (k2) { return '<span class="igc-stc' + (k2 === r.stance ? ' on' : '') + '" title="' + esc(ST[k2][2] || '') + '">' + esc(ST[k2][0]) + '</span>'; }).join('<span class="igc-sep" aria-hidden="true">·</span>') + '</div>', { cls: 'igc-plab-stance' });
    }
    var keep = lis(ul).filter(function (li) { return /^(Composite score|Stance)/.test(txt(li)); });
    var orig = take(keep);
    sum.insertAdjacentHTML('afterend', '<div class="igc-plab">' + out + (orig ? keepText('<ul>' + orig + '</ul>') : '') + '</div>');
  });

  /* ═══ 6 · Backlog ▸ Peer backlogs ▸ counterparty panel ▸ "How to read · sources" ═══ */
  function stackOf(row) {
    var st = row && row.querySelector('.bc-trk .blg-stack');
    if (!st) return null;
    var W = num(((st.getAttribute('style') || '').match(/width:\s*([\d.]+)/) || [])[1]) || 100, at = 0;
    var segs = [].slice.call(st.querySelectorAll(':scope > .seg')).map(function (s) {
      var w = num(((s.getAttribute('style') || '').match(/width:\s*([\d.]+)/) || [])[1]) || 0;
      var cls = s.className.split(/\s+/).filter(function (c) { return /^(seg|t-[a-z_]+|bc-ns)$/.test(c); }).join(' ');
      var o = { cls: cls, w: w, mid: (at + w / 2) * W / 100, cp: s.getAttribute('data-cp') || '', ns: /\bbc-ns\b/.test(s.className) };
      at += w; return o;
    });
    return { W: W, segs: segs, sym: txt(row.querySelector('.bc-nm a')) || row.getAttribute('data-bc-sym') || '', val: txt(row.querySelector('.bc-val')), star: !!row.querySelector('.bc-star') };
  }
  IG.pass('co-bc-more', 'details.bc-more', function (d) {
    var b = d.querySelector(':scope > .cv-more-b');
    if (!b) return;
    var box = d.parentElement, rows = box ? [].slice.call(box.querySelectorAll('.bc-row')) : [];
    var st = rows.map(stackOf).filter(Boolean);
    if (!st.length) return false;                                  // the bars paint just after the fold: try again
    var named = st.filter(function (s) { return s.segs.some(function (g) { return g.cp && !/^Other/i.test(g.cp) && !g.ns; }); })[0] || st[0];
    var hatch = st.filter(function (s) { return s !== named && s.segs.some(function (g) { return g.ns; }); })[0];
    var star = st.filter(function (s) { return s !== named && s !== hatch && s.star; })[0];
    var pick = [named, hatch || star || st.filter(function (s) { return s !== named; })[0]].filter(Boolean);
    var notes = [], k = 0;
    var line = function (s) {
      var pins = '';
      var g1 = s.segs.filter(function (g) { return g.cp && !/^Other/i.test(g.cp) && !g.ns; })[0], g2 = s.segs.filter(function (g) { return /^Other/i.test(g.cp); })[0], g3 = s.segs.filter(function (g) { return g.ns; })[0];
      if (g1 && s === named) { notes.push('<b>Coloured segment</b> = one customer’s base-term contract value, coloured by customer type (here ' + esc(g1.cp) + ').'); pins += '<span class="ig-pin" style="left:' + clamp(g1.mid, 3, 97).toFixed(1) + '%;top:50%">' + (++k) + '</span>'; }
      if (g2 && s === named) { notes.push('<b>Other / undisclosed</b> = the rest of the backlog, with no named customer.'); pins += '<span class="ig-pin" style="left:' + clamp(g2.mid, 3, 97).toFixed(1) + '%;top:50%">' + (++k) + '</span>'; }
      if (g3) { notes.push('<b>Hatched</b> = SEC backlog with no customer split.'); pins += '<span class="ig-pin" style="left:' + clamp(g3.mid, 3, 97).toFixed(1) + '%;top:50%">' + (++k) + '</span>'; }
      var segs = s.segs.map(function (g) { return '<span class="' + esc(g.cls) + '" style="width:' + g.w.toFixed(2) + '%"></span>'; }).join('');
      var starH = s.star ? ' <span class="igc-star">*' + pin(++k) + '</span>' : '';
      if (s.star) notes.push('<b>*</b> = includes “up to” deals; only the firm part is drawn.');
      return '<div class="igc-bcr"><span class="igc-bcn">' + esc(s.sym) + '</span><span class="igc-bct bc-trk"><span class="blg-stack sm" style="width:' + s.W.toFixed(2) + '%">' + segs + '</span>' + pins + '</span><span class="igc-bcv">' + esc(s.val) + starH + '</span></div>';
    };
    var thumb = '<div class="igc-bcth">' + pick.map(line).join('') + '</div>';
    var inner = b.innerHTML;
    b.innerHTML = fig('Two of the panel’s own bars, labelled.', howto({ thumb: thumb, notes: notes }), { cls: 'igc-bc-read' })
      + fig('Why the rows are not additive: one building can sit in three backlogs at once.', flow([
        { k: 'Data-centre host', v: 'Lease', s: 'to the neocloud' }, '→', { k: 'Neocloud', v: 'Contract', s: 'to sell that capacity to the lab' }, '→', { k: 'AI lab', v: 'Compute deal', s: 'for the same capacity' }])
        + '<div class="ig-sub">Adding the three rows would count the same megawatts three times. Foreign rows are in US dollars, so their growth includes currency moves.</div>', { cls: 'igc-bc-add' })
      + keepText(inner);
  });

  /* ═══ 7 · Peers ▸ the note under the peer table, and Overview ▸ "Sources, dates & how peers are picked" ═══ */
  var peerNote = '';
  function cellBg(td) { var m = (td.getAttribute('style') || '').match(/background(?:-color)?:\s*(rgba?\([^)]*\))/); return m ? m[1] : ''; }
  IG.pass('co-peers-note', '#cv-tw', function (tw) {
    var t = tw.querySelector('table');
    var p = tw.nextElementSibling && tw.nextElementSibling.matches('p.cv-note') ? tw.nextElementSibling : null;
    if (p) { peerNote = p.outerHTML; }
    if (!t || !t.tHead || !t.tBodies[0]) return false;
    var hr = t.tHead.rows[t.tHead.rows.length - 1], heads = [].slice.call(hr.cells).map(function (c) { return txt(c).replace(/[ⓘ▾▼▲★]/g, '').trim(); });
    var body = [].slice.call(t.tBodies[0].rows);
    var self = body.filter(function (r) { return r.classList.contains('cv-self'); })[0], peer = body.filter(function (r) { return !/cv-self|cv-foot/.test(r.className) && r.cells.length > 4; })[0];
    var med = body.filter(function (r) { return r.classList.contains('cv-med'); })[0], rank = body.filter(function (r) { return r.classList.contains('cv-rank'); })[0];
    if (!self || !peer) return false;
    var iSym = heads.indexOf('Symbol'); if (iSym < 0) iSym = 1;
    /* columns: one with shading, one where a ● best sits in these two rows, both with a Rank */
    var cand = heads.map(function (h, i) { return i; }).filter(function (i) { return i > iSym + 1 && rank && rank.cells[i] && /\d+\/\d+/.test(txt(rank.cells[i])); });
    var shade = cand.filter(function (i) { return cellBg(self.cells[i]) && cellBg(peer.cells[i]); })[0];
    var best = cand.filter(function (i) { return i !== shade && (self.cells[i].classList.contains('cv-win') || peer.cells[i].classList.contains('cv-win')); })[0];
    var cols = [shade, best].filter(function (i) { return i != null; });
    if (!cols.length) cols = cand.slice(0, 2);
    if (!cols.length) return false;
    var sig = [heads.length, txt(self.cells[iSym]), txt(peer.cells[iSym])].concat(cols.map(function (i) { return heads[i] + txt(self.cells[i]) + txt(peer.cells[i]); })).join('|');
    var host = tw.nextElementSibling && tw.nextElementSibling.classList.contains('igc-peers') ? tw.nextElementSibling : null;
    if (host && host.getAttribute('data-sig') === sig && !p) return false;
    var symOf = function (r) { return txt(r.cells[iSym]).replace(/^[☆★\s]+/, '').replace(/this company$/i, '').trim(); };
    var P = { shade: 0, best: 0, med: 0, rank: 0 }, n = 0;
    var cell = function (r, i, isHead) {
      var bg = cellBg(r.cells[i]), win = r.cells[i].classList.contains('cv-win');
      var pinH = '';
      if (i === shade && !P.shade && bg) { P.shade = ++n; pinH = pin(P.shade); }
      if (win && !P.best) { P.best = ++n; pinH += pin(P.best); }
      return '<td class="igc-pc' + (win ? ' igc-win' : '') + '"' + (bg ? ' style="background:' + esc(bg) + '"' : '') + '>' + pinH + esc(txt(r.cells[i])) + (win ? ' <b class="igc-dotb">●</b>' : '') + '</td>';
    };
    var tr = function (r, lab, cls) { return '<tr class="' + (cls || '') + '"><th>' + lab + '</th>' + cols.map(function (i) { return cell(r, i); }).join('') + '</tr>'; };
    var rowsH = tr(self, '<b>' + esc(symOf(self)) + '</b>', 'igc-self') + tr(peer, esc(symOf(peer)));
    if (med) { P.med = ++n; rowsH += '<tr class="igc-foot"><th>' + pin(P.med) + 'Peer median</th>' + cols.map(function (i) { return '<td class="igc-pc">' + esc(txt(med.cells[i])) + '</td>'; }).join('') + '</tr>'; }
    if (rank) { P.rank = ++n; rowsH += '<tr class="igc-foot"><th>' + pin(P.rank) + 'Rank</th>' + cols.map(function (i) { return '<td class="igc-pc"><b>' + esc(txt(rank.cells[i])) + '</b></td>'; }).join('') + '</tr>'; }
    var thumb = '<table class="igc-pt"><thead><tr><th></th>' + cols.map(function (i) { return '<th>' + esc(heads[i]) + '</th>'; }).join('') + '</tr></thead><tbody>' + rowsH + '</tbody></table>';
    var notes = [];
    if (P.shade) notes.push('<b>Shading</b> is the Markets face’s own: green the better side, red the worse; columns and order are the same as on Markets.');
    if (P.best) notes.push('<b>●</b> marks the best value in a column among this company and its peers.');
    if (P.med) notes.push('<b>Peer median</b> leaves this company out.');
    if (P.rank) notes.push('<b>Rank</b> puts this company among itself and its peers: 1 = best, in each column’s own direction (lower is better for multiples, spreads, hurdles and ATR).');
    notes.push('Consensus and fair-value context columns appear as Markets shows them but are never summarised or ranked. Click a peer to open it; ✕ drops it from this set.');
    var html = '<div class="igc-peers" data-sig="' + esc(sig) + '">' + fold('◧ How to read this table — shading, ● best, median, Rank',
      fig('The first two rows of the table above (two of its columns), labelled.', howto({ thumb: thumb, notes: notes }), { cls: 'igc-peers-read' }) + (peerNote ? keepText(peerNote) : ''), 'co-peers-note') + '</div>';
    if (host) host.remove();
    if (p) p.remove();
    tw.insertAdjacentHTML('afterend', html);
    return false;                                                  // #cv-tw outlives face changes: re-check on every render
  });
  IG.pass('co-cav', '#cv-cav details.cv-more', function (d) {
    var b = d.querySelector(':scope > .cv-more-b');
    if (!b) return;
    var chips = [].slice.call(document.querySelectorAll('.cv-ctlrow .cv-chip[data-cvcut]'));
    var on = chips.filter(function (c) { return c.classList.contains('on'); })[0];
    var sizeChip = document.querySelector('.cv-ctlrow .cv-chip[data-cvsize]'), sizeOn = sizeChip && sizeChip.classList.contains('on');
    var uni = chips.map(function (c) { return num(((c.getAttribute('data-tip') || '').match(/([\d,]+)\s+at any size/) || [])[1]); }).filter(fin).sort(function (a, b2) { return b2 - a; })[0];
    var n = document.querySelectorAll('#cv-tw tbody tr:not(.cv-self):not(.cv-foot)').length;
    var cutName = on ? txt(on).replace(/\d+$/, '').trim() : 'Competitors or Industry', cutN = on ? txt(on.querySelector('.n')) : '';
    var direct = on && /^(riv|co)$/.test(on.getAttribute('data-cvcut') || '');
    var anySize = /of any size/i.test(txt(document.querySelector('.cv-peerline')));
    var strip = flow([
      { k: 'Markets universe', v: uni ? uni.toLocaleString('en-US') + ' <small>names</small>' : 'every row', s: 'the liquid names the Cockpit tracks' }, '−',
      { k: 'This company', v: 'Out', s: 'and its other share classes, listings and duplicate lines' }, '→',
      { k: 'Peer set', v: esc(cutName) + (cutN ? ' <small>' + esc(cutN) + '</small>' : ''), s: on ? 'the cut chosen on Peers' : 'the cut that leads', tone: 'acc' }, '→',
      { k: 'Similar size', v: anySize ? 'Any size' : sizeOn ? 'On' : 'Off', s: anySize ? 'this set keeps every size' : direct ? '1/10×–10× its market cap for direct rivals' : '¼×–4× its US-dollar market cap' }, '→',
      { k: 'The table', v: n ? n + ' <small>peers</small>' : 'up to 20', s: 'at most 20; medians leave this company out' }], { label: 'How the peer set is picked' });
    var orig = b.innerHTML;
    b.innerHTML = fig('How the peer set is picked, left to right, with this page’s own counts.', strip
      + '<div class="ig-sub">Under 5 peers the size filter is dropped, then the next cut is used. Your ✕ removals and + additions are kept per company in this browser.</div>', { cls: 'igc-cav' })
      + keepText(orig, 'Full text: sources, dates and the peer rules');
  });

  /* ═══ 8 · Bonds ▸ issuer curve ═══
     A small copy of the curve itself with numbered pins on a real dot, the orange government curve and the dashed
     median-spread line; the notes follow the mode the chart is in (yields · our estimates · coupons). */
  function svgPt(svg, x, y) {
    var vb = (svg.getAttribute('viewBox') || '').split(/\s+/).map(parseFloat);
    if (vb.length < 4 || !vb[2] || !vb[3]) return null;
    return { x: clamp((x - vb[0]) / vb[2] * 100, 2, 98), y: clamp((y - vb[1]) / vb[3] * 100, 3, 97) };
  }
  function pathMid(p) {
    var nums = (p.getAttribute('d') || '').match(/-?\d+(?:\.\d+)?/g);
    if (!nums || nums.length < 4) return null;
    var pts2 = []; for (var i = 0; i + 1 < nums.length; i += 2) pts2.push([+nums[i], +nums[i + 1]]);
    return pts2[Math.floor(pts2.length * 0.6)] || pts2[0];
  }
  IG.pass('co-bond-curve', '#cv-curve', function (box) {
    var svg = box.querySelector('svg');
    if (!svg) return false;
    var head = box.previousElementSibling && box.previousElementSibling.previousElementSibling;
    var mode = head && /estimated yield/.test(txt(head)) ? 'est' : head && /coupon at issue/.test(txt(head)) ? 'coupon' : 'ytw';
    var dots = [].slice.call(svg.querySelectorAll('circle')).filter(function (c) { return c.getAttribute('r') && !/cvc-ring/.test(c.getAttribute('class') || '') && c.style.display !== 'none'; });
    if (!dots.length) return false;
    var paths = [].slice.call(svg.querySelectorAll('path'));
    var gov = paths.filter(function (p) { return /cvc-orange/.test(p.getAttribute('style') || ''); })[0];
    var dash = paths.filter(function (p) { return /dasharray/.test(p.getAttribute('style') || ''); })[0];
    var sig = [mode, dots.length, !!gov, !!dash, svg.getAttribute('viewBox')].join('|');
    var host = box.nextElementSibling && box.nextElementSibling.classList.contains('igc-curve') ? box.nextElementSibling : null;
    if (host && host.getAttribute('data-sig') === sig) return false;
    var hollow = dots.filter(function (c) { return /fill:\s*none|fill:\s*transparent/.test(c.getAttribute('style') || '') || c.getAttribute('fill') === 'none'; })[0];
    var red = dots.filter(function (c) { return /--bear/.test(c.getAttribute('style') || ''); })[0];
    var plain = dots.filter(function (c) { return c !== hollow && c !== red; })[0] || dots[0];
    var pins = [], notes = [];
    function add(pt, note) { if (!pt) return; pins.push('<span class="ig-pin igc-pin-off" style="left:' + pt.x.toFixed(1) + '%;top:' + pt.y.toFixed(1) + '%">' + (pins.length + 1) + '</span>'); notes.push(note); }
    var at = function (c) { return svgPt(svg, +c.getAttribute('cx'), +c.getAttribute('cy')); };
    if (mode === 'ytw') add(at(plain), '<b>One dot = one bond</b>: its yield-to-worst (the lowest yield it can pay, calls included) against the years left until it matures.');
    else if (mode === 'est') add(at(plain), '<b>Hollow dot</b> = our estimated yield from the bond’s price and coupon. TradingView gives none for these bonds, and the estimate ignores calls.');
    else add(at(plain), '<b>One dot = one bond</b>: the coupon fixed when it was sold, which is what the company pays to borrow; violet = a convertible.');
    if (hollow && mode === 'ytw') add(at(hollow), '<b>Hollow</b> = a secured bond, backed by specific assets.');
    if (red) add(at(red), '<b>Red</b> = distressed: priced for a real chance of not being paid in full.');
    if (gov) { var gm = pathMid(gov); add(gm && svgPt(svg, gm[0], gm[1]), '<b>Orange line</b> = the government curve in the bond’s currency' + (mode === 'coupon' ? ', today, for scale' : '') + '. The gap from a dot down to it is the extra yield (spread) lenders ask of this company.'); }
    if (dash) { var dm = pathMid(dash); add(dm && svgPt(svg, dm[0], dm[1]), '<b>Dashed line</b> = the median spread of bonds rated like this one, over that curve: dots above it pay more than their rating peers.'); }
    var clone = svg.cloneNode(true);
    clone.removeAttribute('id'); clone.setAttribute('aria-hidden', 'true'); clone.setAttribute('class', (clone.getAttribute('class') || '') + ' igc-csvg');
    [].slice.call(clone.querySelectorAll('[id]')).forEach(function (e) { e.removeAttribute('id'); });
    var thumb = '<div class="igc-cw">' + clone.outerHTML + pins.join('') + '</div>';
    var cap = { ytw: 'The chart above, labelled. Further right = matures later; higher = the company pays more to borrow.', est: 'The chart above, labelled: TradingView has no yields for these bonds, so the dots are our estimates.', coupon: 'The chart above, labelled: no yields to plot, so the dots show coupons, what the company pays to borrow.' }[mode];
    var html = '<div class="igc-curve" data-sig="' + esc(sig) + '">' + fold('◧ How to read this chart', fig(cap, howto({ thumb: thumb, notes: notes }), { cls: 'igc-curve-read' }), 'co-bond-curve') + '</div>';
    if (host) host.remove();
    box.insertAdjacentHTML('afterend', html);
    return false;                                                  // the chart box outlives redraws: re-check each time
  });
})();
