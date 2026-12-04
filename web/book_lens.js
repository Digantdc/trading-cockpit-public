/* ★ BOOK — the live IBKR book read against every board, behind a header button (lane F2, 2026-10-19). PRIVATE.

   WHAT. pipeline/fetch_book.py reads the IBKR positions read-only (positions + account summary + IBKR's own marks,
   no market data) and pipeline/build_book_lens.py joins them to Markets, Capital, Options, Bonds and the earnings
   model, writing web/data/book.json. This module paints that file verdict-first: the one computed sentence, the
   ranked risk list (biggest first — a row click opens #company=SYM), stat tiles, exposure bars by market / sector /
   currency (CSS bars, tokens only), then a slim positions table (symbol, side, weight, 1M, Own 1M, hurdle, SI decile,
   earnings in). It computes nothing; every number and every sentence comes from the file.

   WHERE. A header button beside the 🔔 alert bell, not a face on the Markets toolbar: the book is one portfolio read
   across every board (not a column set over the 16k Markets rows, which is what the faces are), the face row is
   already full at 800 px (nine controls) and wraps on a phone, and a header button reaches it from every tab
   including the company view. Under 820 px the button is the star alone; at phone width the panel spans the screen.

   PRIVACY. The lens exists only on this Mac: off localhost (127.0.0.1 / localhost / ::1) this script returns before
   doing anything — no button and not even a request for the file — and the public build strips web/data/book.json
   (build_public.sh + stage_public_data.sh HELD_DATA, the paper.json contract). With no book.json the button never
   appears. Amounts (net liq, quantities) are hidden until "Show amounts" is clicked — a per-browser choice kept in
   localStorage 'dash-book-amounts' — so a screen share or a recorded tour shows weights, not money.

   Hook-in, zero app.js edits, in the style of alert_feed.js / run_pop.js: inserted after #alert-bell (or #run-badge),
   tokens only so both themes and every skin carry it; Esc or a click outside closes the panel. Remove the script tag
   and the book_lens.css link to take it out again. */
(function () {
  'use strict';
  if (window.__bookLens) return;
  var LOCAL = /^(localhost|127\.0\.0\.1|\[::1\]|::1)$/.test(location.hostname);
  if (!LOCAL) return;                                    // the public site: nothing at all
  window.__bookLens = { version: 1 };

  var FILE = 'book.json';
  var LS_AMT = 'dash-book-amounts';
  var PHONE = 560;
  var REFRESH_MS = 5 * 60 * 1000;
  var KIND = { earnings: 'Earnings', si10: 'SI 10', capital: 'Capital', concentration: 'Concentration',
               leverage: 'Leverage', expiry: 'Expiry', credit: 'Credit' };
  var VDICT = { demanding: 'Demanding', terminal_bet: 'Terminal', priced_low: 'Priced low',
                burns_capital: 'Burns capital', credit_warn: 'Credit' };
  var MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  var DOW = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];

  var doc = null, btn = null, pop = null, lastFetch = 0, loading = null, tipText = '';
  var showAmt = lsGet(LS_AMT) === '1';

  function lsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* private mode: a convenience only */ } }
  function fin(v) { return typeof v === 'number' && isFinite(v); }
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  function sg(v, k) {                                     // signed, true minus: −3.4 / +1.2
    if (!fin(v)) return '—';
    var s = Math.abs(v).toFixed(k == null ? 1 : k);
    return (v > 0 ? '+' : v < 0 ? '−' : '') + s;
  }
  function pct(v, k) { return fin(v) ? (v < 0 ? '−' : '') + Math.abs(v).toFixed(k == null ? 1 : k) + '%' : '—'; }
  function spct(v, k) { return fin(v) ? sg(v, k) + '%' : '—'; }
  function day(iso) {
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || '');
    if (!m) return '—';
    var d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
    return DOW[d.getUTCDay()] + ' ' + d.getUTCDate() + ' ' + MON[d.getUTCMonth()];
  }
  function stamp(iso) {                                   // '2026-10-19T02:59:00Z' -> 'Mon 19 Oct 10:59' (local clock)
    var t = iso ? new Date(iso) : null;
    if (!t || !isFinite(t.getTime())) return '—';
    var hh = String(t.getHours()).padStart(2, '0'), mm = String(t.getMinutes()).padStart(2, '0');
    return DOW[t.getDay()] + ' ' + t.getDate() + ' ' + MON[t.getMonth()] + ' ' + hh + ':' + mm;
  }
  function money(v, ccy) {
    if (!fin(v)) return '—';
    if (!showAmt) return (ccy ? ccy + ' ' : '') + '•••';
    var a = Math.abs(v), s = a >= 1e6 ? (a / 1e6).toFixed(2) + 'm' : a >= 1e3 ? (a / 1e3).toFixed(1) + 'k' : a.toFixed(0);
    return (ccy ? ccy + ' ' : '') + (v < 0 ? '−' : '') + s;
  }
  function tone(v, lo, hi) { return !fin(v) ? '' : v >= (hi || 0.05) ? 'bk-up' : v <= -(lo || 0.05) ? 'bk-dn' : ''; }
  function dataDir() { return (typeof DATA_DIR === 'string' && DATA_DIR) ? DATA_DIR : 'data/'; }

  function load() {
    if (loading) return loading;
    loading = fetch(dataDir() + FILE, { cache: 'no-store' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) { return (j && j.private === true && Array.isArray(j.rows)) ? j : null; })
      .catch(function () { return null; })
      .then(function (j) { loading = null; lastFetch = Date.now(); return j; });
    return loading;
  }

  function go(sym) {
    if (!sym) return;
    close(false);
    location.hash = '#company=' + encodeURIComponent(sym);
  }
  function activate(node, sym) {
    node.tabIndex = 0;
    node.setAttribute('role', 'link');
    node.dataset.sym = sym;
    node.addEventListener('click', function () { go(sym); });
    node.addEventListener('keydown', function (e) {
      if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); go(sym); }
    });
  }

  /* ───────────── painting ───────────── */
  function head(d) {
    var h = el('div', 'bk-head');
    var t = el('div', 'bk-title');
    t.appendChild(el('span', 'bk-tstar', '★'));
    t.appendChild(el('span', null, 'Book'));
    h.appendChild(t);
    var src = d.source === 'paper_standin'
      ? el('span', 'bk-src bk-standin', 'STAND-IN · paper book')
      : el('span', 'bk-src', 'IBKR · ' + stamp(d.positions_as_of));
    src.dataset.tip = d.source === 'paper_standin'
      ? 'No live positions file yet — this is the paper book’s symbols at equal weight, so the read is a stand-in, not the IBKR book.'
      : 'Positions read from IB Gateway (read-only: positions, account summary and IBKR’s own marks — no market-data request). Boards as of ' + day(d.as_of) + '.';
    h.appendChild(src);
    var amt = el('button', 'bk-amt', showAmt ? 'Hide amounts' : 'Show amounts');
    amt.type = 'button';
    amt.setAttribute('aria-pressed', showAmt ? 'true' : 'false');
    amt.dataset.tip = 'Net liquidation and quantities stay masked until you show them — weights are always visible. Remembered in this browser.';
    amt.addEventListener('click', function () { showAmt = !showAmt; lsSet(LS_AMT, showAmt ? '1' : '0'); paint(); });
    h.appendChild(amt);
    var x = el('button', 'bk-x', '✕');
    x.type = 'button';
    x.setAttribute('aria-label', 'Close');
    x.addEventListener('click', function () { close(true); });
    h.appendChild(x);
    return h;
  }

  function verdictBox(d) {
    var v = el('div', 'bk-verdict bk-t-' + (d.tone || 'amber'));
    v.appendChild(el('span', 'bk-vdot'));
    v.appendChild(el('span', 'bk-vtext', d.verdict || ''));
    return v;
  }

  function riskList(d) {
    var wrap = el('section', 'bk-sec');
    var risks = d.risks || [];
    var hh = el('div', 'bk-h', 'Risks, biggest first');
    if (d.n_risks > risks.length) hh.appendChild(el('span', 'bk-hn', ' · top ' + risks.length + ' of ' + d.n_risks));
    wrap.appendChild(hh);
    if (!risks.length) { wrap.appendChild(el('div', 'bk-msg', 'Nothing flagged: no report inside 10 days, no SI decile 10, no Capital read against a name, no concentration or leverage trigger.')); return wrap; }
    var ol = el('ol', 'bk-risks');
    risks.forEach(function (r) {
      var li = el('li', 'bk-risk bk-' + (r.sev || 'amber'));
      li.appendChild(el('span', 'bk-rank', String(r.rank)));
      li.appendChild(el('span', 'bk-kind', KIND[r.kind] || r.kind));
      var body = el('span', 'bk-rt');
      body.appendChild(el('b', null, r.title || ''));
      if (r.detail) body.appendChild(el('span', 'bk-rd', r.detail));
      li.appendChild(body);
      if (r.sym) { activate(li, r.sym); li.dataset.tip = 'Open ' + r.sym + ' in the company view'; }
      ol.appendChild(li);
    });
    wrap.appendChild(ol);
    return wrap;
  }

  function tiles(d) {
    var s = d.stats || {}, ccy = s.base_ccy || '';
    var of = s.weight_basis === 'net_liq' ? ' of net liq' : ' of book';
    var box = el('div', 'bk-tiles');
    function tile(k, v, sub, cls, tip) {
      var t = el('div', 'bk-tile');
      t.appendChild(el('div', 'bk-tk', k));
      t.appendChild(el('div', 'bk-tv' + (cls ? ' ' + cls : ''), v));
      if (sub) t.appendChild(el('div', 'bk-ts', sub));
      if (tip) t.dataset.tip = tip;
      box.appendChild(t);
    }
    if (fin(s.net_liq)) tile('Net liq', money(s.net_liq, ccy), 'base currency', '', 'Net liquidation value from the IBKR account summary.');
    if (fin(s.invested_pct)) tile('Invested', pct(s.invested_pct, 0), fin(s.cash_pct) ? 'cash ' + spct(s.cash_pct, 0) : '',
      s.invested_pct > 110 ? 'bk-warn' : '', 'Position value as % of net liquidation (above 100% = on margin).');
    if (fin(s.excess_liq_pct)) tile('Cushion', pct(s.excess_liq_pct, 0), fin(s.margin_pct) ? 'maint. margin ' + pct(s.margin_pct, 0) : 'excess liquidity',
      s.excess_liq_pct < 10 ? 'bk-bad' : s.excess_liq_pct < 25 ? 'bk-warn' : '', 'Excess liquidity as % of net liq — IBKR starts liquidating at zero.');
    if (s.top1_sym) tile('Largest', pct(s.top1_w, 0), s.top1_sym, s.top1_w >= 20 ? 'bk-warn' : '', 'The biggest single name, stock and options on it together.');
    if (fin(s.eff_n)) tile('Eff. names', s.eff_n.toFixed(1), 'of ' + s.n_names, s.eff_n < 5 ? 'bk-warn' : '', 'Effective number of names, 1/Σw² over position weights: 5 equal names = 5.0; one dominant name pulls it toward 1.');
    if (fin(s.w_hurdle)) tile('Hurdle', sg(s.w_hurdle, 1) + ' pp', fin(s.hurdle_cov_pct) ? s.hurdle_cov_pct + '% covered' : 'weighted',
      s.w_hurdle >= 10 ? 'bk-warn' : '', 'Req g minus the growth each name has actually delivered, weighted by position. Positive = the prices need growth to accelerate; negative = they already accept a slowdown. DESCRIPTIVE ONLY (Capital columns tested 2026-09-04, not proven).');
    if (fin(s.w_r_1m)) tile('1M', spct(s.w_r_1m, 1), fin(s.w_own_1m) ? 'own ' + spct(s.w_own_1m, 1) : '', tone(s.w_r_1m), 'Book-weighted 1-month return; "own" = the part the market and sector do not explain (Own 1M).');
    if (fin(s.w_r_3m)) tile('3M', spct(s.w_r_3m, 1), fin(s.w_own_3m) ? 'own ' + spct(s.w_own_3m, 1) : '', tone(s.w_r_3m), 'Book-weighted 3-month return and its own (residual) part.');
    tile('SI dec 9–10', String(s.n_si_9_10 || 0), fin(s.w_si_9_10) && s.n_si_9_10 ? pct(s.w_si_9_10, 0) + of : 'names',
      s.n_si_9_10 ? 'bk-warn' : '', 'Names in the two most days-to-cover deciles (US). Decile 10 is a measured laggard — a sizing flag.');
    tile('Earn ≤10d', String(s.n_earn_10d || 0), s.n_earn_10d ? pct(s.w_earn_10d, 0) + of : 'names', s.n_earn_10d ? 'bk-warn' : '',
      'Names that report inside 10 days (M-026 model date, else the earnings calendar, else the tape).');
    return box;
  }

  function bars(title, list, note) {
    var g = el('div', 'bk-eg');
    g.appendChild(el('div', 'bk-eh', title));
    var max = 0;
    (list || []).forEach(function (e) { if (fin(e.w)) max = Math.max(max, Math.abs(e.w)); });
    (list || []).slice(0, 8).forEach(function (e) {
      var row = el('div', 'bk-br');
      row.appendChild(el('span', 'bk-bl', e.k));
      var track = el('span', 'bk-bt');
      var fill = el('i', fin(e.w) && e.w < 0 ? 'bk-neg' : '');
      fill.style.width = (max > 0 && fin(e.w) ? Math.max(2, Math.abs(e.w) / max * 100) : 0).toFixed(1) + '%';
      track.appendChild(fill);
      row.appendChild(track);
      row.appendChild(el('span', 'bk-bv', pct(e.w, 0)));
      var tip = e.k + ': ' + pct(e.w, 1) + ' of net liq · ' + e.n + ' name' + (e.n === 1 ? '' : 's');
      if (fin(e.cash)) tip += ' · includes cash ' + spct(e.cash, 1);
      row.dataset.tip = tip;
      g.appendChild(row);
    });
    if ((list || []).length > 8) g.appendChild(el('div', 'bk-more', '+' + (list.length - 8) + ' more'));
    if (note) g.appendChild(el('div', 'bk-more', note));
    return g;
  }
  function exposure(d) {
    var ex = d.exposure || {};
    var sec = el('section', 'bk-sec');
    sec.appendChild(el('div', 'bk-h', 'Exposure'));
    var grid = el('div', 'bk-exp');
    grid.appendChild(bars('Market', ex.market));
    grid.appendChild(bars('Sector', ex.sector));
    var hasCash = (ex.currency || []).some(function (e) { return fin(e.cash); });
    grid.appendChild(bars('Currency', ex.currency, hasCash ? 'positions + cash (hover for the split)' : ''));
    sec.appendChild(grid);
    return sec;
  }

  function positions(d) {
    var sec = el('section', 'bk-sec');
    sec.appendChild(el('div', 'bk-h', 'Positions'));
    var wrap = el('div', 'bk-twrap');
    var t = el('table', 'bk-tbl');
    var hr = el('tr');
    [['Symbol', ''], ['Side', 'bk-c-side'], ['Wt', 'n'], ['1M', 'n'], ['Own 1M', 'n'], ['Hurdle', 'n'], ['SI', 'n'], ['Earn', 'n']].forEach(function (c) {
      hr.appendChild(el('th', c[1], c[0]));
    });
    var th = el('thead'); th.appendChild(hr); t.appendChild(th);
    var tb = el('tbody');
    (d.rows || []).forEach(function (r) {
      var tr = el('tr');
      var sym = el('td', 'bk-sym');
      sym.appendChild(el('b', null, r.label || r.sym));
      if (r.bond && r.bond.rating) {
        var bc = el('span', 'bk-bond' + ((r.bond.junk_dist != null && r.bond.junk_dist <= 1) || (r.bond.down_90 || 0) > 0 ? ' bk-bwarn' : ''), r.bond.rating);
        sym.appendChild(bc);
      }
      if (!r.matched) sym.appendChild(el('span', 'bk-off', 'not on a board'));
      tr.appendChild(sym);
      var side = r.side === 'S' ? 'Short' : r.side === 'L' ? 'Long' : '—';
      tr.appendChild(el('td', 'bk-side bk-c-side' + (r.side === 'S' ? ' bk-dn' : ''), showAmt && fin(r.qty) ? (r.side || '') + ' ' + r.qty.toLocaleString() : side));
      tr.appendChild(el('td', 'n', pct(r.w, 1) + (r.mv_est ? '~' : '')));
      tr.appendChild(el('td', 'n ' + tone(r.r_1m), spct(r.r_1m, 1)));
      tr.appendChild(el('td', 'n ' + tone(r.own_1m), spct(r.own_1m, 1)));
      tr.appendChild(el('td', 'n' + (fin(r.hurdle) && r.hurdle >= 10 ? ' bk-warn' : ''), fin(r.hurdle) ? sg(r.hurdle, 1) : '—'));
      tr.appendChild(el('td', 'n' + (r.si_dec === 10 ? ' bk-bad' : r.si_dec === 9 ? ' bk-warn' : ''), r.si_dec != null ? String(r.si_dec) : '—'));
      var e = el('td', 'n' + (r.earn_in != null && r.earn_in <= 10 ? (r.earn_in <= 3 ? ' bk-bad' : ' bk-warn') : ''),
        r.earn_in != null ? r.earn_in + 'd' : '—');
      if (r.earn_date) e.dataset.tip = day(r.earn_date) + ' · ' + (r.earn_basis || '');
      tr.appendChild(e);
      var tip = [r.name || r.sym];
      if (r.region || r.sector) tip.push([r.region, r.sector].filter(Boolean).join(' · '));
      if (fin(r.upnl_pct)) tip.push('P&L ' + spct(r.upnl_pct, 1) + ' on cost');
      if (fin(r.mom)) tip.push('Mom ' + r.mom.toFixed(0) + (r.mom_bucket ? ' (' + r.mom_bucket + ')' : ''));
      if (r.vdict) tip.push('Capital read: ' + (VDICT[r.vdict] || r.vdict));
      if (fin(r.req_cagr)) tip.push('Req g ' + r.req_cagr.toFixed(1) + '%' + (r.hurdle_basis ? ' vs ' + r.hurdle_basis + ' record' : ''));
      if (fin(r.iv30)) tip.push('IV30 ' + r.iv30.toFixed(0) + '%' + (fin(r.iv_rank) ? ' (rank ' + r.iv_rank.toFixed(0) + ')' : ''));
      if (r.bond) tip.push('Bonds: ' + (r.bond.rating || '—') + ' (market-implied ' + (r.bond.implied || '—') + ')' + (fin(r.bond.gs_w) ? ', spread ' + r.bond.gs_w + ' bp' : ''));
      if (r.opt) tip.push('Option: ' + (r.opt.expiry || '') + (fin(r.opt.dte) ? ' (' + r.opt.dte + ' d)' : '') + (fin(r.opt.delta) ? ' · Δ ' + r.opt.delta.toFixed(2) : ' · Δ not on disk'));
      if (showAmt && fin(r.mv)) tip.push('Value ' + money(r.mv, (d.stats || {}).base_ccy || ''));
      sym.dataset.tip = tip.join(' · ');
      activate(tr, r.sym);
      tb.appendChild(tr);
    });
    t.appendChild(tb);
    wrap.appendChild(t);
    sec.appendChild(wrap);
    return sec;
  }

  function optionsBlock(d) {
    var o = d.options;
    if (!o) return null;
    var sec = el('section', 'bk-sec');
    sec.appendChild(el('div', 'bk-h', 'Options'));
    var p = el('div', 'bk-opt');
    p.appendChild(el('div', null, o.n + ' contract line' + (o.n === 1 ? '' : 's') + ' · delta on ' + o.delta_cov +
      (o.chain_date ? ' from the ' + day(o.chain_date) + ' banked chain' : '') + ' · gamma and vega not on disk'));
    (o.underlyings || []).forEach(function (u) {
      var line = el('div', 'bk-optl');
      line.appendChild(el('b', null, u.sym));
      line.appendChild(el('span', null, ' ' + u.contracts + ' line' + (u.contracts === 1 ? '' : 's') +
        (fin(u.delta_shares) ? ' · Δ ' + sg(u.delta_shares, 0) + ' sh' + (u.with_delta < u.contracts ? ' (partial)' : '') : ' · Δ —')));
      activate(line, u.sym);
      p.appendChild(line);
    });
    sec.appendChild(p);
    return sec;
  }

  function footer(d) {
    var f = el('div', 'bk-foot');
    (d.notes || []).forEach(function (n) { f.appendChild(el('div', 'bk-note', n)); });
    f.appendChild(el('div', null, 'Positions ' + stamp(d.positions_as_of) + ' · boards ' + day(d.as_of) +
      ' · private: this Mac only, never in the public build'));
    if (d.method) {
      var det = el('details', 'bk-method');
      det.appendChild(el('summary', null, 'How this is built'));
      det.appendChild(el('div', null, d.method));
      f.appendChild(det);
    }
    return f;
  }

  function paint() {
    if (!pop || !doc) return;
    var keep = pop.scrollTop;
    pop.textContent = '';
    pop.appendChild(head(doc));
    var body = el('div', 'bk-body');
    body.appendChild(verdictBox(doc));
    body.appendChild(riskList(doc));
    body.appendChild(tiles(doc));
    body.appendChild(exposure(doc));
    body.appendChild(positions(doc));
    var ob = optionsBlock(doc);
    if (ob) body.appendChild(ob);
    body.appendChild(footer(doc));
    pop.appendChild(body);
    pop.scrollTop = keep;
    place();
  }

  /* ───────────── button + panel ───────────── */
  function syncButton() {
    if (!btn || !doc) return;
    btn.dataset.tone = doc.tone || 'amber';
    tipText = doc.verdict || '';
    if (!pop || pop.hidden) btn.dataset.tip = tipText;
  }
  function build() {
    pop = el('div', 'bk-pop');
    pop.id = 'book-pop';
    pop.hidden = true;
    pop.tabIndex = -1;
    pop.setAttribute('role', 'dialog');
    pop.setAttribute('aria-label', 'Book — live positions against every board');
    document.body.appendChild(pop);
  }
  function place() {
    if (!pop || pop.hidden || !btn) return;
    var de = document.documentElement, r = btn.getBoundingClientRect();
    /* the VISIBLE height: on a phone a page that overflows sideways inflates innerHeight (seen at 375 px:
       innerHeight 1272 against a visual viewport of 812), which would push the panel's foot off-screen */
    var vv = window.visualViewport && window.visualViewport.height;
    var vw = de.clientWidth || window.innerWidth;
    var vh = Math.min(window.innerHeight || Infinity, vv || Infinity, de.clientHeight || Infinity);
    var sx = window.pageXOffset || 0, sy = window.pageYOffset || 0;
    var full = vw <= PHONE;
    pop.classList.toggle('bk-full', full);
    var w = full ? vw : Math.min(780, vw - 16);
    var left = full ? 0 : Math.max(8, Math.min(r.right - w, vw - w - 8));
    pop.style.width = w + 'px';
    pop.style.left = Math.round(left + sx) + 'px';
    pop.style.top = Math.round(r.bottom + 6 + sy) + 'px';
    pop.style.maxHeight = Math.max(300, Math.round(vh - r.bottom - 14)) + 'px';
  }
  function open() {
    if (!pop) build();
    pop.hidden = false;
    btn.setAttribute('aria-expanded', 'true');
    btn.removeAttribute('data-tip');
    var tip = document.getElementById('tipbox');
    if (tip) tip.style.display = 'none';
    paint();
    try { pop.focus({ preventScroll: true }); } catch (e) { pop.focus(); }
    if (Date.now() - lastFetch > REFRESH_MS) {
      load().then(function (j) {
        if (!j) return;
        var changed = !doc || j.built_at !== doc.built_at;
        doc = j;
        syncButton();
        if (changed && pop && !pop.hidden) paint();
      });
    }
  }
  function close(refocus) {
    if (!pop || pop.hidden) return;
    var had = pop.contains(document.activeElement);
    pop.hidden = true;
    btn.setAttribute('aria-expanded', 'false');
    if (tipText) btn.dataset.tip = tipText;
    if (refocus || had) btn.focus();
  }

  function mount() {
    if (document.getElementById('book-btn')) return;
    var header = document.querySelector('.page-header');
    if (!header) return;
    load().then(function (j) {
      if (!j || document.getElementById('book-btn')) return;   // no book.json: nothing appears
      doc = j;
      btn = el('button', 'bk-btn');
      btn.id = 'book-btn';
      btn.type = 'button';
      btn.setAttribute('aria-haspopup', 'dialog');
      btn.setAttribute('aria-expanded', 'false');
      btn.setAttribute('aria-controls', 'book-pop');
      btn.setAttribute('aria-label', 'Book — your live positions against every board');
      btn.appendChild(el('span', 'bk-bstar', '★'));
      btn.appendChild(el('span', 'bk-bword', 'Book'));
      btn.appendChild(el('span', 'bk-bdot'));
      var after = document.getElementById('alert-bell') || document.getElementById('run-badge');
      if (after && after.parentNode === header) after.insertAdjacentElement('afterend', btn);
      else header.appendChild(btn);
      syncButton();
      btn.addEventListener('click', function (e) {
        e.preventDefault();
        if (pop && !pop.hidden) close(false); else open();
      });
      document.addEventListener('click', function (e) {
        if (!pop || pop.hidden) return;
        var path = typeof e.composedPath === 'function' ? e.composedPath() : [];
        if (path.indexOf(pop) >= 0 || path.indexOf(btn) >= 0) return;
        if (pop.contains(e.target) || btn.contains(e.target)) return;
        close(false);
      });
      window.addEventListener('keydown', function (e) {
        if (e.key !== 'Escape' || !pop || pop.hidden) return;
        e.preventDefault();
        e.stopPropagation();
        close(true);
      }, true);
      window.addEventListener('resize', place);
    });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount);
  else mount();
})();
