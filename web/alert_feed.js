/* 🔔 ALERT FEED — the alerting engine's ledger, behind a bell in the header (lane F1, 2026-10-13).
   pipeline/alerts.py fires its crossing rules after every close run; until now the phone got a
   push and the site showed nothing. pipeline/export_alerts.py writes the last 30 days of what fired
   to data/alerts_feed.json (paper-book names already stripped there, before anything is published),
   and this module paints it: a 🔔 beside the run badge with an unread count, and a panel under it
   listing the alerts by session — severity dot, the name as a deep link (the board the alert came
   from, the company view, the macro board or Home), the rule, one line of evidence (click a row for
   all of it), rule chips with counts, and "Mark all read".
   Hook-in, zero app.js edits, in the style of run_pop.js and skins.js: the bell is inserted after
   #run-badge and wears the header's own tokens, so every skin and both themes carry it. The feed is
   fetched once per page (dfetch.js answers any repeat). "Read" is per browser: localStorage
   'dash-alerts-seen' holds the fired_at of the newest alert marked read; a first visit counts only
   the latest run as new rather than greeting a newcomer with the whole month. Esc or a click
   outside closes the panel; Esc hands focus back to the bell. Remove this script tag and the
   alert_feed.css link to take it out again.
   EARNINGS TAB (2026-10-16): the panel header is two tabs, Alerts (the default, unchanged, and
   the only thing the bell's count is about) and Earnings, which paints lane E2's
   data/earnings_calendar.json: the next 30 days of report dates for names on any watchlist,
   paper-only names already stripped by its builder. Fetched on the tab's first open, never
   before. Grouped by date (Today / Tomorrow / weekday), each row a #company link, the name,
   BMO / AMC / mid-day (the company's usual release time from its own SEC filing times), TV or
   est. (where the date came from) and ⚠ when TradingView's date sits more than 10 days off the
   company's usual timing. The tab picked stays picked for the rest of the page session.
   EXPECTED MOVE (2026-10-19): after the calendar, data/earnings_moves.json (lane E2b, model M-026,
   US names only, shadow-only) is fetched once; a row it covers (same symbol and report date, or
   the same symbol within 3 days) gets a grey chip "±q50 % (q25–q75)": the expected absolute move
   on the reaction day with its quartile band, never bull/bear coloured. A failed fetch just
   means no chips. The Alerts tab and the unread count never read it.
   MARKET FILTER (2026-10-19, owner): above the rule chips on the Alerts tab, one scrolling row of
   market chips: All markets, then every market in the feed by count (an alert with no market,
   QA and freshness, files under Platform). The market narrows first; the rule chips count and
   filter inside it, so the two compose. The pick lives in sessionStorage for this tab only.
   The bell's count and "Mark all read" stay global, as they were.
   The same row sits on the Earnings tab (2026-10-19), counting future calendar rows per market;
   the calendar carries no market, so it is read off the symbol's suffix exactly as alerts.py does
   (build_home.SUFFIX_MKT; no suffix = US). ONE pick serves both tabs: a market missing on the
   tab in view shows All there without forgetting the pick.
   SECTOR FILTER (2026-10-19, owner; Earnings tab only): a second row under the markets, All sectors
   then each GICS sector (calendar row `g`, from universe.csv; none = Other) among the picked
   market's rows by count. Market chips keep counting everything; sector chips count inside the
   market; a sector with no rows in a newly picked market drops back to All. The lead, the date
   groups and the M-026 line follow both. Pick kept in sessionStorage 'dash-earnings-sector'. */
(function () {
  'use strict';
  if (window.__alertFeedInstalled) return;
  window.__alertFeedInstalled = true;

  var SEEN_KEY = 'dash-alerts-seen';
  var FILE = 'alerts_feed.json';
  var PHONE = 560;                                  // at or under this width the panel spans the screen
  var SEV = { critical: 0, warning: 1, info: 2 };
  var SEV_WORD = ['Critical', 'Warning', 'Info'];

  var feed = null, failed = false, loading = null, filter = '', seenMem = null;
  var bell, countEl, pop, tipText = '';
  var CAL_FILE = 'earnings_calendar.json';
  var view = 'alerts', painted = '';                // the panel's tab: Alerts on every page load
  var cal = null, calFailed = false, calLoading = null;
  var MOVES_FILE = 'earnings_moves.json';
  var moves = null, movesLoading = null;            // M-026 expected moves: one try per page
  var MARKET_KEY = 'dash-alerts-market';            // sessionStorage: this tab's market pick
  var PLATFORM = '~platform';                       // the bucket for alerts that name no market
  var market = null;                                // read from sessionStorage at the first paint
  var SECTOR_KEY = 'dash-earnings-sector';          // sessionStorage: the Earnings tab's sector pick
  var OTHER = 'Other';                              // calendar rows with no sector
  var sector = null;                                // read from sessionStorage at the first Earnings paint
  /* a few feeds write a country code where the rest write its name (a QA check said "TW") */
  var MKT_ALIAS = { TW: 'Taiwan', JP: 'Japan', KR: 'Korea', HK: 'Hong Kong', IN: 'India', CN: 'China',
                    SG: 'Singapore', AU: 'Australia', CA: 'Canada', GB: 'UK', DE: 'Germany', FR: 'France',
                    CH: 'Switzerland', NL: 'Netherlands', IT: 'Italy', ES: 'Spain', SE: 'Sweden',
                    DK: 'Denmark', NO: 'Norway', PL: 'Poland', FI: 'Finland' };

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  var store = {
    get: function (k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
    set: function (k, v) { try { localStorage.setItem(k, v); } catch (e) { /* private window: memory only */ } }
  };
  function ms(iso) { var t = Date.parse(iso || ''); return isFinite(t) ? t : NaN; }
  function sevOf(it) { return SEV.hasOwnProperty(it && it.severity) ? SEV[it.severity] : 2; }
  var MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  var DOW = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  function fmtDay(iso) {                            // '2026-10-09' -> 'Thu 9 Oct'
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || '');
    if (!m) return '—';
    var d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
    return DOW[d.getUTCDay()] + ' ' + d.getUTCDate() + ' ' + MON[d.getUTCMonth()];
  }
  function ago(iso) {
    var t = ms(iso);
    if (!isFinite(t)) return '';
    var m = Math.max(0, Math.round((Date.now() - t) / 60000));
    if (m < 60) return m + 'm ago';
    var h = Math.floor(m / 60);
    return h < 24 ? h + 'h ago' : Math.floor(h / 24) + 'd ago';
  }
  function local(iso) {                             // the reader's own clock: 'Fri 10 Oct, 08:57'
    var t = ms(iso);
    if (!isFinite(t)) return '';
    var d = new Date(t);
    return DOW[d.getDay()] + ' ' + d.getDate() + ' ' + MON[d.getMonth()] + ', ' +
      ('0' + d.getHours()).slice(-2) + ':' + ('0' + d.getMinutes()).slice(-2);
  }
  /* only an in-page route may come out of the file: never a scheme, never another origin */
  function safeHref(h) { return typeof h === 'string' && /^#[\w\-.\/?=&%:+~]*$/.test(h) ? h : '#home'; }

  /* ---------- the feed ---------- */
  function normalise(j) {
    if (!j || !Array.isArray(j.items)) return null;
    var items = j.items.filter(function (it) { return it && typeof it.uid === 'string' && isFinite(ms(it.fired_at)); });
    items.sort(function (a, b) { return ms(b.fired_at) - ms(a.fired_at) || sevOf(a) - sevOf(b); });
    var short = {};
    (Array.isArray(j.rules) ? j.rules : []).forEach(function (r) { if (r && r.id) short[r.id] = r.short || r.label || r.id; });
    return { items: items, rules: Array.isArray(j.rules) ? j.rules : [], short: short, as_of: j.as_of || null,
             window_days: +j.window_days || 30, checked: j.engine_checked_at || null };
  }
  function sessionOf(it) { return it.session || it.as_of || String(it.fired_at || '').slice(0, 10); }
  function marketOf(it) {
    var m = it && typeof it.market === 'string' ? it.market.trim() : '';
    return m ? (MKT_ALIAS[m] || m) : PLATFORM;
  }
  function marketLabel(k) { return k === PLATFORM ? 'Platform' : k; }
  /* pipeline/build_home.py SUFFIX_MKT, mirrored: alerts.market_of() falls back to it when a symbol
     is not on the tape, and to 'US' when no suffix matches. Keep the two tables in step. */
  var SUFFIX_MKT = { NS: 'India', T: 'Japan', KS: 'Korea', HK: 'Hong Kong', TW: 'Taiwan', TO: 'Canada',
                     SI: 'Singapore', AX: 'Australia', SS: 'China', SZ: 'China', L: 'UK', DE: 'Germany',
                     PA: 'France', SW: 'Switzerland', AS: 'Netherlands', MI: 'Italy', MC: 'Spain',
                     ST: 'Sweden', CO: 'Denmark', OL: 'Norway', WA: 'Poland', HE: 'Finland' };
  function calMarket(r) {
    var own = r && typeof (r.market || r.m) === 'string' ? (r.market || r.m).trim() : '';
    if (own) return MKT_ALIAS[own] || own;           // a calendar that names the market wins
    var s = r && typeof r.s === 'string' ? r.s : '', i = s.lastIndexOf('.');
    return (i > 0 && SUFFIX_MKT[s.slice(i + 1)]) || 'US';
  }
  /* one chip row for either tab: All markets first, then the markets by count; `eff` is the market
     actually applied (the pick, or All when the pick has nothing here) */
  function paintMarketRow(markets, eff, total, keepRow, noun) {
    paintChipRow('market', markets, eff, total, keepRow, noun);
  }
  /* kind 'market' (.af-mchip, data-market) or 'sector' (.af-schip, data-sector); both rows scroll
     sideways the same way (.af-mchips) */
  function paintChipRow(kind, list, eff, total, keep, noun) {
    var sec = kind === 'sector', chipCls = sec ? 'af-schip' : 'af-mchip';
    var row = el('div', sec ? 'af-mchips af-schips' : 'af-mchips');
    row.setAttribute('role', 'group');
    row.setAttribute('aria-label', 'Filter ' + noun + 's by ' + kind);
    [{ key: '', label: sec ? 'All sectors' : 'All markets', n: total }].concat(list).forEach(function (m) {
      var c = button('af-chip ' + chipCls, m.label + ' ');
      c.appendChild(el('b', null, String(m.n)));
      c.setAttribute('data-' + kind, m.key);
      c.setAttribute('aria-pressed', eff === m.key ? 'true' : 'false');
      c.setAttribute('aria-label', m.label + ': ' + m.n + ' ' + noun + (m.n === 1 ? '' : 's'));
      if (m.key === PLATFORM) c.setAttribute('data-tip', 'Alerts about the platform itself (data freshness, QA checks) that name no market.');
      row.appendChild(c);
    });
    pop.appendChild(row);
    row.scrollLeft = keep || 0;
    revealChip(row, row.querySelector('.' + chipCls + '[aria-pressed="true"]'));   // e.g. Japan, picked on the other tab
  }
  /* scroll a chip row just enough to show chip `c` whole (the row is position:relative, so offsetLeft
     is measured from it); never scrolls the page */
  function revealChip(row, c) {
    if (!row || !c) return;
    if (c.offsetLeft < row.scrollLeft) row.scrollLeft = Math.max(0, c.offsetLeft - 12);
    else if (c.offsetLeft + c.offsetWidth > row.scrollLeft + row.clientWidth) {
      row.scrollLeft = c.offsetLeft + c.offsetWidth - row.clientWidth + 12;
    }
  }
  /* the Alerts tab's two filters, composed. The market narrows first and its chips count the whole
     feed; the rule chips count inside the picked market; a pick that matches nothing falls back to
     All. Pure: items + the two picks in, what to paint out. */
  function alertsView(items, mkt, rule) {
    var byM = {}, keys = [];
    items.forEach(function (it) {
      var k = marketOf(it);
      if (!byM[k]) { byM[k] = 0; keys.push(k); }
      byM[k]++;
    });
    var markets = keys.map(function (k) { return { key: k, label: marketLabel(k), n: byM[k] }; })
      .sort(function (a, b) { return b.n - a.n || (a.label < b.label ? -1 : a.label > b.label ? 1 : 0); });
    var sel = mkt && byM[mkt] ? mkt : '';
    var inM = sel ? items.filter(function (it) { return marketOf(it) === sel; }) : items.slice();
    var ruleCounts = {};
    inM.forEach(function (it) { ruleCounts[it.rule] = (ruleCounts[it.rule] || 0) + 1; });
    var r = rule && ruleCounts[rule] ? rule : '';
    return { markets: markets, market: sel, total: items.length, inMarket: inM, ruleCounts: ruleCounts, rule: r,
             visible: r ? inM.filter(function (it) { return it.rule === r; }) : inM };
  }
  function readMarket() {
    try { return sessionStorage.getItem(MARKET_KEY) || ''; } catch (e) { return ''; }
  }
  function saveMarket(k) {
    try { if (k) sessionStorage.setItem(MARKET_KEY, k); else sessionStorage.removeItem(MARKET_KEY); } catch (e) { /* blocked: memory only */ }
  }
  function sectorOf(r) {                            // the calendar's g; missing, blank or '—' = Other
    var g = r && typeof r.g === 'string' ? r.g.trim() : '';
    return g && g !== '—' ? g : OTHER;
  }
  function readSector() {
    try { return sessionStorage.getItem(SECTOR_KEY) || ''; } catch (e) { return ''; }
  }
  function saveSector(k) {
    try { if (k) sessionStorage.setItem(SECTOR_KEY, k); else sessionStorage.removeItem(SECTOR_KEY); } catch (e) { /* blocked: memory only */ }
  }
  function seenMs() {
    var v = store.get(SEEN_KEY);
    if (v == null) v = seenMem;
    var t = ms(v);
    return isFinite(t) ? t : -Infinity;
  }
  /* A first visit: everything before the latest run counts as read, so the count means "new in
     the latest run", not "everything this month". Saved, so later runs add up from here. */
  function seedSeen() {
    if (!feed || !feed.items.length || store.get(SEEN_KEY) != null || seenMem != null) return;
    var latest = sessionOf(feed.items[0]), mark = null;
    for (var i = 0; i < feed.items.length; i++) {
      if (sessionOf(feed.items[i]) < latest) { mark = feed.items[i].fired_at; break; }
    }
    if (!mark) mark = new Date(ms(feed.items[feed.items.length - 1].fired_at) - 1000).toISOString();
    seenMem = mark;
    store.set(SEEN_KEY, mark);
  }
  function unread() {
    if (!feed) return [];
    var s = seenMs();
    return feed.items.filter(function (it) { return ms(it.fired_at) > s; });
  }
  function markAllRead() {
    if (!feed || !feed.items.length) return;
    var top = feed.items[0].fired_at;                // newest fired_at, not the reader's clock
    seenMem = top;
    store.set(SEEN_KEY, top);
    refresh();
  }
  function load() {
    if (loading) return loading;
    var dir = typeof DATA_DIR !== 'undefined' ? DATA_DIR : 'data/';
    loading = fetch(dir + FILE, { cache: 'no-store' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) { feed = normalise(j); failed = !feed; seedSeen(); refresh(); })
      .catch(function () { failed = true; refresh(); });
    return loading;
  }

  /* ---------- the bell ---------- */
  function refresh() {
    var un = unread(), n = un.length;
    var worst = un.reduce(function (w, it) { return Math.min(w, sevOf(it)); }, 9);
    countEl.textContent = n > 99 ? '99+' : String(n);
    countEl.hidden = !n;
    bell.setAttribute('data-sev', n ? ['critical', 'warning', 'info'][worst] : '');
    var lab = feed ? (n ? n + ' new alert' + (n === 1 ? '' : 's') : 'No new alerts')
                   : (failed ? 'Alerts — no feed on this build yet' : 'Alerts');
    bell.setAttribute('aria-label', lab);
    tipText = lab + (feed ? ' · ' + feed.items.length + ' in the last ' + feed.window_days + ' days' : '') +
      '. Alerts fire once, when a condition first turns true. Click for the feed.';
    if (!pop || pop.hidden) bell.setAttribute('data-tip', tipText);
    if (pop && !pop.hidden) paint();
  }

  /* ---------- the panel ---------- */
  function button(cls, text, label) {
    var b = el('button', cls, text);
    b.type = 'button';
    if (label) b.setAttribute('aria-label', label);
    return b;
  }
  function dot(sev) {
    var d = el('span', 'af-dot');
    d.setAttribute('data-sev', sev);
    d.setAttribute('aria-hidden', 'true');
    return d;
  }
  /* the header: two tabs (Alerts carries the unread pill), "Mark all read" on Alerts only, ✕ */
  function paintHead(un) {
    var head = el('div', 'af-head');
    var tabs = el('div', 'af-tabs');
    tabs.setAttribute('role', 'tablist');
    tabs.setAttribute('aria-label', 'Alerts or earnings dates');
    [['alerts', 'Alerts'], ['earnings', 'Earnings']].forEach(function (t) {
      var on = view === t[0];
      var b = button('af-tab', t[1]);
      b.id = 'af-tab-' + t[0];
      b.setAttribute('role', 'tab');
      b.setAttribute('data-view', t[0]);
      b.setAttribute('aria-selected', on ? 'true' : 'false');
      b.tabIndex = on ? 0 : -1;                       // roving tabindex: ← → move between the two
      if (t[0] === 'alerts' && un.length) {
        var nw = el('span', 'af-new', un.length + ' new');
        nw.setAttribute('data-sev', ['critical', 'warning', 'info'][un.reduce(function (w, it) { return Math.min(w, sevOf(it)); }, 2)]);
        b.appendChild(nw);
        b.setAttribute('aria-label', 'Alerts, ' + un.length + ' new');
      }
      tabs.appendChild(b);
    });
    head.appendChild(tabs);
    if (view === 'alerts') {
      var mark = button('af-mark', 'Mark all read');
      mark.disabled = !un.length;
      head.appendChild(mark);
    }
    head.appendChild(button('af-x', '✕', 'Close alerts'));
    return head;
  }
  /* every repaint rebuilds the panel, so a focused control inside it is replaced: hand focus to the
     tab that had it (or the picked tab) so the keyboard never drops to <body> — the calendar's
     async arrival repaints under a focused Earnings tab (seen 2026-10-16) */
  function paint() {
    var ae = document.activeElement;
    var had = !!(ae && ae !== pop && pop.contains(ae));
    var tabFocus = had && ae.classList && ae.classList.contains('af-tab') ? ae.getAttribute('data-view') : null;
    paintBody();
    if (had && !pop.contains(document.activeElement)) {
      var t = pop.querySelector('#af-tab-' + (tabFocus || view)) || pop;
      try { t.focus({ preventScroll: true }); } catch (e) { t.focus(); }
    }
  }
  function paintBody() {
    var keepScroll = painted === view && pop.querySelector('.af-list') ? pop.querySelector('.af-list').scrollTop : 0;
    var mr = painted === view && pop.querySelector('.af-mchips:not(.af-schips)');
    var sr = painted === view && pop.querySelector('.af-schips');
    var keepRow = mr ? mr.scrollLeft : 0, keepSec = sr ? sr.scrollLeft : 0;
    painted = view;
    pop.textContent = '';
    var un = unread(), unSet = {};
    un.forEach(function (it) { unSet[it.uid] = 1; });
    pop.appendChild(paintHead(un));
    if (market === null) market = readMarket();      // the one market pick, shared by both tabs
    if (view === 'earnings') { paintEarnings(keepScroll, keepRow, keepSec); return; }

    if (!feed) {
      pop.appendChild(el('div', 'af-msg', failed
        ? 'No alert feed on this build yet — it is written by the close run (pipeline/export_alerts.py).'
        : 'Loading the alert feed…'));
      return;
    }
    var sub = 'Last ' + feed.window_days + ' days';
    if (feed.as_of) sub += ' · data through ' + fmtDay(feed.as_of);
    if (feed.checked) sub += ' · engine checked ' + ago(feed.checked);
    pop.appendChild(el('div', 'af-sub', sub));
    if (!feed.items.length) {
      pop.appendChild(el('div', 'af-msg', 'No alerts in the last ' + feed.window_days + ' days. ' +
        'The engine only fires on a crossing, so a quiet month is normal.'));
      return;
    }

    /* market chips (one scrolling row), then the rule chips counted inside the picked market */
    var v = alertsView(feed.items, market, filter);   // v.market: the pick, or All when it has nothing here
    filter = v.rule;
    paintMarketRow(v.markets, v.market, v.total, keepRow, 'alert');

    /* rule chips: counts from the market's items, in the file's rule order (most severe first) */
    var counts = v.ruleCounts, order = [], inM = v.inMarket;
    feed.rules.forEach(function (r) { if (r && r.id && order.indexOf(r.id) < 0) order.push(r.id); });
    inM.forEach(function (it) { if (order.indexOf(it.rule) < 0) order.push(it.rule); });
    var chips = el('div', 'af-chips');
    chips.setAttribute('role', 'group');
    chips.setAttribute('aria-label', 'Filter alerts by rule');
    var all = button('af-chip', 'All ');
    all.appendChild(el('b', null, String(inM.length)));
    all.setAttribute('data-rule', '');
    all.setAttribute('aria-label', 'All rules: ' + inM.length + ' alert' + (inM.length === 1 ? '' : 's'));
    all.setAttribute('aria-pressed', filter ? 'false' : 'true');
    chips.appendChild(all);
    order.forEach(function (id) {
      if (!counts[id]) return;
      var any = inM.filter(function (it) { return it.rule === id; })[0];
      var c = button('af-chip');
      c.appendChild(dot(any.severity || 'info'));
      c.appendChild(document.createTextNode(feed.short[id] || id));
      c.appendChild(el('b', null, String(counts[id])));
      c.setAttribute('data-rule', id);
      c.setAttribute('aria-pressed', filter === id ? 'true' : 'false');
      c.setAttribute('data-tip', any.label || id);
      c.setAttribute('aria-label', (feed.short[id] || id) + ': ' + counts[id] + ' alert' + (counts[id] === 1 ? '' : 's'));
      chips.appendChild(c);
    });
    pop.appendChild(chips);

    /* the list, by session, newest first */
    var list = el('div', 'af-list');
    list.setAttribute('role', 'tabpanel');
    list.setAttribute('aria-labelledby', 'af-tab-alerts');
    var groups = [], byDay = {};
    v.visible.forEach(function (it) {
      var d = sessionOf(it);
      if (!byDay[d]) { byDay[d] = { d: d, items: [] }; groups.push(byDay[d]); }
      byDay[d].items.push(it);
    });
    groups.sort(function (a, b) { return a.d < b.d ? 1 : a.d > b.d ? -1 : 0; });
    groups.forEach(function (g) {
      var h = el('div', 'af-day');
      h.appendChild(el('span', null, fmtDay(g.d) + ' session'));
      if (feed.as_of && g.d >= feed.as_of) h.appendChild(el('em', 'af-latest', 'latest'));
      h.appendChild(el('b', null, String(g.items.length)));
      list.appendChild(h);
      g.items.forEach(function (it) { list.appendChild(row(it, !!unSet[it.uid])); });
    });
    pop.appendChild(list);
    pop.appendChild(el('div', 'af-foot',
      'An alert fires once, when its condition first turns true, and stays quiet while it holds. Click a row for the full evidence.'));
    list.scrollTop = keepScroll;
  }
  function row(it, isNew) {
    var r = el('div', 'af-item' + (isNew ? ' af-unread' : ''));
    r.setAttribute('tabindex', '0');
    r.setAttribute('aria-expanded', 'false');
    r.appendChild(dot(it.severity || 'info'));
    var main = el('div', 'af-main');
    var l1 = el('div', 'af-l1');
    var a = el('a', 'af-sym', it.tag || it.symbol || it.market || '—');
    a.href = safeHref(it.href);
    l1.appendChild(a);
    var who = [];
    if (it.name && it.name !== it.tag) who.push(it.name);
    if (it.symbol && it.market && it.market !== 'US') who.push(it.market);
    if (who.length) l1.appendChild(el('span', 'af-name', who.join(' · ')));
    var rule = el('span', 'af-rule', (feed && feed.short[it.rule]) || it.rule);
    rule.setAttribute('data-tip', (SEV_WORD[sevOf(it)] || '') + ' · ' + (it.label || it.rule));
    l1.appendChild(rule);
    main.appendChild(l1);
    main.appendChild(el('div', 'af-ev', it.evidence || ''));
    var meta = 'Fired ' + local(it.fired_at) + (it.as_of ? ' · data as of ' + fmtDay(it.as_of) : '') +
      ' · ' + (SEV_WORD[sevOf(it)] || 'Info').toLowerCase();
    main.appendChild(el('div', 'af-meta', meta));
    r.appendChild(main);
    return r;
  }

  /* ---------- the Earnings tab ---------- */
  var DAY_RE = /^\d{4}-\d{2}-\d{2}$/;
  var SESS = {                                      // the company's usual release time (row.w)
    bmo: ['BMO', 'before the US open (its filings land before 09:30 ET)', 0],
    dmh: ['mid-day', 'during US market hours (09:30–16:00 ET)', 1],
    amc: ['AMC', 'after the US close (its filings land after 16:00 ET)', 2]
  };
  function isoAdd(iso, n) {
    var p = iso.split('-');
    return new Date(Date.UTC(+p[0], +p[1] - 1, +p[2] + n)).toISOString().slice(0, 10);
  }
  function isoDow(iso) { var p = iso.split('-'); return new Date(Date.UTC(+p[0], +p[1] - 1, +p[2])).getUTCDay(); }
  function todayLocal() {                           // the reader's own calendar day
    var d = new Date();
    return d.getFullYear() + '-' + ('0' + (d.getMonth() + 1)).slice(-2) + '-' + ('0' + d.getDate()).slice(-2);
  }
  /* "this week" runs from today to the Sunday that closes the current trading week; on a Saturday
     or Sunday that is the coming week, since the one just ended has nothing left to report */
  function weekEnd(today) { var w = isoDow(today); return isoAdd(today, w === 6 ? 8 : w === 0 ? 7 : 7 - w); }
  function earnItem(r, lists) {
    var s = SESS[r.w];
    var share = typeof r.ws === 'number' && isFinite(r.ws) ? Math.round(r.ws * 100) + '% of its last 8 releases' : '';
    var it = {
      sym: r.s, name: typeof r.n === 'string' && r.n !== r.s ? r.n : '',
      href: '#company=' + encodeURIComponent(r.s),
      sess: s ? { text: s[0], tip: 'Usually reports ' + s[1] + (share ? ' — ' + share : '') + ', from its own SEC filing times.' } : null,
      src: r.b === 'tv' ? { text: 'TV', tip: "Date from TradingView's earnings calendar." }
         : r.b === 'ledger' ? { text: 'est.', tip: "Estimated: the same quarter last year + 52 weeks, from the company's SEC 8-K history (item 2.02). TradingView has no confirmed date." }
         : r.b === 'tv_est' ? { text: 'est.', tip: "TradingView's own guess (its last report + 13 weeks), not a confirmed date." }
         : null,
      chk: null, tip: ''
    };
    var c = Number(r.chk);
    if (r.chk != null && isFinite(c) && c !== 0) {
      var n = Math.abs(Math.round(c));
      var why = "TradingView's date is " + n + ' day' + (n === 1 ? '' : 's') + (c < 0 ? ' earlier' : ' later') +
        " than this company's usual timing (the same quarter last year + 52 weeks, from its SEC filings). Check the date before relying on it.";
      it.chk = { text: '⚠ ' + (c < 0 ? '−' : '+') + n + 'd', tip: why, aria: 'Date check: ' + why, cls: 'af-warn', plain: true };
    }
    var on = (Array.isArray(r.l) ? r.l : []).map(function (i) { return lists[i]; })
      .filter(function (x) { return typeof x === 'string' && x; });
    var bits = [];
    if (on.length) bits.push('On ' + on.join(', '));
    if (DAY_RE.test(r.last || '')) bits.push('last reported ' + fmtDay(r.last));
    it.tip = bits.join(' · ');
    return it;
  }
  /* ---- M-026 expected move: join a calendar row to earnings_moves.json ---- */
  function fin(v) { return typeof v === 'number' && isFinite(v) ? v : null; }
  function dayGap(a, b) {                           // |a − b| in days, two ISO dates
    var p = a.split('-'), q = b.split('-');
    return Math.abs(Date.UTC(+p[0], +p[1] - 1, +p[2]) - Date.UTC(+q[0], +q[1] - 1, +q[2])) / 864e5;
  }
  function moveIndex(mj) {                          // symbol -> its rows
    var by = {};
    (mj && Array.isArray(mj.rows) ? mj.rows : []).forEach(function (r) {
      if (r && typeof r.symbol === 'string' && r.symbol && typeof r.report_date === 'string' && DAY_RE.test(r.report_date)) {
        (by[r.symbol] = by[r.symbol] || []).push(r);
      }
    });
    return by;
  }
  /* the same report date wins; else the same symbol within 3 days (TV and the model's own date
     source can disagree by a day or two); nearest first */
  function moveFor(by, sym, d) {
    var best = null, gap = 4;
    (by[sym] || []).forEach(function (r) {
      var g = dayGap(r.report_date, d);
      if (g < gap) { best = r; gap = g; }
    });
    return best;
  }
  /* "MAE 3.8% lower than k x IV30 move" in the headline: the out-of-sample margin over the
     IV30-implied move, quoted only while the model's own status says FORECAST */
  function moveBeat(mj) {
    var st = mj && mj.status && mj.status.move;
    var m = /MAE\s+(\d+(?:\.\d+)?)%\s+lower than k x IV30/.exec((mj && mj.headline) || '');
    return st === 'FORECAST' && m ? m[1] : null;
  }
  function moveChip(r, mj) {
    var q50 = fin(r.exp_move_model_pct), q25 = fin(r.band_q25), q75 = fin(r.band_q75);
    if (q50 == null || q25 == null || q75 == null) return null;
    var beat = moveBeat(mj), st = mj && mj.status || {};
    var tip = 'M-026 expected absolute move on the reaction day' +
      (DAY_RE.test(r.reaction_date || '') ? ' (' + fmtDay(r.reaction_date) + ')' : '') +
      ', q50 with the q25–q75 band — a SHADOW forecast (' +
      (beat ? 'beats the IV30-implied move by ' + beat + ' % out of sample; ' : '') + 'not a traded-straddle test).';
    var imp = fin(r.implied_move_pct), cr = fin(r.crush_ratio_expected);
    if (imp != null) tip += ' Implied (IV30): ' + imp.toFixed(1) + ' %.';
    if (cr != null) tip += ' Expected IV crush ×' + cr.toFixed(2) + ' (' + String(st.crush || 'descriptive').toLowerCase() + ').';
    return { text: '±' + q50.toFixed(1) + ' % (' + q25.toFixed(1) + '–' + q75.toFixed(1) + ')', tip: tip,
             cls: 'af-move', plain: true };
  }
  /* calendar json + the reader's day (+ the M-026 moves json) -> what the tab paints.
     Pure: no DOM, no clock. */
  function earnModel(j, today, mj, mkt, sec) {
    var lists = j && Array.isArray(j.lists) ? j.lists : [];
    var win = +(j && j.window_days) || 30;
    var future = (j && Array.isArray(j.rows) ? j.rows : []).filter(function (r) {
      return r && typeof r.s === 'string' && r.s && typeof r.d === 'string' && DAY_RE.test(r.d) && r.d >= today;
    });
    /* market chips: future rows per market; the pick applies when it has rows here, else All */
    var byM = {}, keys = [];
    future.forEach(function (r) {
      var k = calMarket(r);
      if (!byM[k]) { byM[k] = 0; keys.push(k); }
      byM[k]++;
    });
    var markets = keys.map(function (k) { return { key: k, label: marketLabel(k), n: byM[k] }; })
      .sort(function (a, b) { return b.n - a.n || (a.label < b.label ? -1 : a.label > b.label ? 1 : 0); });
    var eff = mkt && byM[mkt] ? mkt : '';
    var rows = eff ? future.filter(function (r) { return calMarket(r) === eff; }) : future.slice();
    /* sector chips: the market's rows per sector; a sector with nothing here applies as All */
    var byS = {}, skeys = [];
    rows.forEach(function (r) {
      var k = sectorOf(r);
      if (!byS[k]) { byS[k] = 0; skeys.push(k); }
      byS[k]++;
    });
    var sectors = skeys.map(function (k) { return { key: k, label: k, n: byS[k] }; })
      .sort(function (a, b) { return b.n - a.n || (a.label < b.label ? -1 : a.label > b.label ? 1 : 0); });
    var seff = sec && byS[sec] ? sec : '', inMarket = rows.length;
    if (seff) rows = rows.filter(function (r) { return sectorOf(r) === seff; });
    var ord = function (r) { return SESS[r.w] ? SESS[r.w][2] : 3; };
    rows.sort(function (a, b) {
      return a.d < b.d ? -1 : a.d > b.d ? 1 : ord(a) - ord(b) || (a.s < b.s ? -1 : a.s > b.s ? 1 : 0);
    });
    var end = weekEnd(today), tomorrow = isoAdd(today, 1);
    var all = {}, week = {}, groups = [], byDay = {};
    var mby = moveIndex(mj), nMoves = 0;
    rows.forEach(function (r) {
      all[r.s] = 1;
      if (r.d <= end) week[r.s] = 1;
      if (!byDay[r.d]) {
        byDay[r.d] = { d: r.d, items: [],
                       label: (r.d === today ? 'Today · ' : r.d === tomorrow ? 'Tomorrow · ' : '') + fmtDay(r.d) };
        groups.push(byDay[r.d]);
      }
      var it = earnItem(r, lists), mv = moveFor(mby, r.s, r.d);
      it.move = mv ? moveChip(mv, mj) : null;
      if (it.move) nMoves++;
      byDay[r.d].items.push(it);
    });
    var n = Object.keys(all).length, m = Object.keys(week).length;
    /* "34 India names on your lists report …" · "6 Information Technology names in India report …" */
    var noun = n === 1 ? ' name' : ' names', verb = n === 1 ? ' reports' : ' report';
    var head = seff && eff ? n + ' ' + seff + noun + ' in ' + inPlace(eff) + verb
                           : n + (seff ? ' ' + seff : eff ? ' ' + marketLabel(eff) : '') + noun + ' on your lists' + verb;
    return {
      n: n, week: m, weekEnd: end, windowDays: win, groups: groups, nMoves: nMoves,
      markets: markets, market: eff, total: future.length, sectors: sectors, sector: seff, inMarket: inMarket,
      moveLine: nMoves ? 'Expected moves: M-026 shadow forecast on ' + nMoves + ' of the ' + rows.length +
        ' rows · bands are q25–q75' : '',
      asOf: DAY_RE.test((j && j.as_of) || '') ? j.as_of : null,
      fetchedAt: (j && typeof j.fetched_at === 'string') ? j.fetched_at : null,
      lead: head + ' in the next ' + win + ' days · ' + (m ? m + ' this week' : 'none this week')
    };
  }
  function inPlace(k) {                             // "in the US", "in India"
    return /^(US|UK|Netherlands)$/.test(k) ? 'the ' + k : marketLabel(k);
  }
  function loadCal() {
    if (calLoading) return calLoading;
    var dir = typeof DATA_DIR !== 'undefined' ? DATA_DIR : 'data/';
    function done(j) {
      cal = j && Array.isArray(j.rows) ? j : null;
      calFailed = !cal;
      if (calFailed) calLoading = null;               // a later open of the tab tries again
      if (pop && !pop.hidden && view === 'earnings') paint();
      if (cal) loadMoves();                           // the expected moves come after the calendar
    }
    calLoading = fetch(dir + CAL_FILE, { cache: 'no-store' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(done, function () { done(null); });
    return calLoading;
  }
  /* once per page; any failure (missing, unreadable, wrong shape) is simply no chips */
  function loadMoves() {
    if (movesLoading) return movesLoading;
    var dir = typeof DATA_DIR !== 'undefined' ? DATA_DIR : 'data/';
    function done(j) {
      moves = j && Array.isArray(j.rows) ? j : null;
      if (moves && pop && !pop.hidden && view === 'earnings') paint();
    }
    movesLoading = fetch(dir + MOVES_FILE, { cache: 'no-store' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(done, function () { done(null); });
    return movesLoading;
  }
  function etag(c) {
    var s = el('span', 'af-etag' + (c.cls ? ' ' + c.cls : ''), c.text);
    if (c.tip) s.setAttribute('data-tip', c.tip);
    if (c.plain) s.setAttribute('data-tip-plain', '');   // tip_cards.js: show every word, no card
    if (c.aria) { s.setAttribute('role', 'img'); s.setAttribute('aria-label', c.aria); }
    return s;
  }
  function earnRow(it) {
    var r = el('div', 'af-erow');
    var a = el('a', 'af-sym', it.sym);
    a.href = safeHref(it.href);
    r.appendChild(a);
    var nm = el('span', 'af-name', it.name);
    if (it.tip) nm.setAttribute('data-tip', it.tip);
    r.appendChild(nm);
    var tags = el('span', 'af-etags');
    [it.sess, it.src, it.chk, it.move].forEach(function (c) { if (c) tags.appendChild(etag(c)); });
    r.appendChild(tags);
    return r;
  }
  function paintEarnings(keepScroll, keepRow, keepSec) {
    if (!cal) {
      if (!calFailed) loadCal();
      pop.appendChild(el('div', 'af-msg', calFailed
        ? 'No earnings calendar on this build yet (data/earnings_calendar.json).'
        : 'Loading the earnings calendar…'));
      return;
    }
    if (sector === null) sector = readSector();
    var m = earnModel(cal, todayLocal(), moves, market, sector);
    if (sector && m.sector !== sector) { sector = ''; saveSector(''); }   // nothing in this market: back to All
    pop.appendChild(el('div', 'af-lead', m.lead));
    if (m.moveLine) {                                 // the line may wrap, but never inside "bands are q25–q75"
      var ml = el('div', 'af-mline'), cut = m.moveLine.lastIndexOf(' · ');
      ml.appendChild(document.createTextNode(cut < 0 ? m.moveLine : m.moveLine.slice(0, cut + 3)));
      if (cut >= 0) ml.appendChild(el('span', 'af-nw', m.moveLine.slice(cut + 3)));
      pop.appendChild(ml);
    }
    var sub = [];
    if (m.asOf) sub.push('Dates as of ' + fmtDay(m.asOf));
    if (m.fetchedAt) sub.push('fetched ' + ago(m.fetchedAt));
    if (sub.length) pop.appendChild(el('div', 'af-sub', sub.join(' · ')));
    if (!m.groups.length) {
      pop.appendChild(el('div', 'af-msg', 'No name on your lists reports in the next ' + m.windowDays + ' days.'));
      return;
    }
    paintMarketRow(m.markets, m.market, m.total, keepRow || 0, 'report');
    paintChipRow('sector', m.sectors, m.sector, m.inMarket, keepSec || 0, 'report');
    var list = el('div', 'af-list af-elist');
    list.setAttribute('role', 'tabpanel');
    list.setAttribute('aria-labelledby', 'af-tab-earnings');
    m.groups.forEach(function (g) {
      var h = el('div', 'af-day');
      h.appendChild(el('span', null, g.label));
      h.appendChild(el('b', null, String(g.items.length)));
      list.appendChild(h);
      g.items.forEach(function (it) { list.appendChild(earnRow(it)); });
    });
    pop.appendChild(list);
    pop.appendChild(el('div', 'af-foot',
      'BMO before the US open · AMC after the close · mid-day in between: each company\'s usual timing, from its SEC filings. ' +
      'TV = TradingView\'s date, est. = estimated. ⚠ = TradingView\'s date is more than 10 days off the usual timing.'));
    list.scrollTop = keepScroll;
  }
  function setView(v) {
    if (v !== 'alerts' && v !== 'earnings') return;
    var retry = v === 'earnings' && calFailed;        // picking the tab again retries a failed fetch
    if (retry) calFailed = false;
    if (v !== view || retry) { view = v; paint(); }
    var b = pop && pop.querySelector('#af-tab-' + v);
    if (b) b.focus();
  }
  /* the one handle on window: lets tests/test_alert_feed_js.py run the pure model under node */
  window.__alertFeed = { earnModel: earnModel, weekEnd: weekEnd, alertsView: alertsView, marketOf: marketOf,
                         calMarket: calMarket, readMarket: readMarket, saveMarket: saveMarket,
                         MARKET_KEY: MARKET_KEY, PLATFORM: PLATFORM,
                         sectorOf: sectorOf, readSector: readSector, saveSector: saveSector, SECTOR_KEY: SECTOR_KEY };

  function build() {
    pop = el('div', 'af-pop');
    pop.id = 'alert-pop';
    pop.hidden = true;
    pop.setAttribute('role', 'dialog');
    pop.setAttribute('aria-label', 'Alerts');
    pop.setAttribute('tabindex', '-1');
    pop.addEventListener('click', onPopClick);
    pop.addEventListener('keydown', function (e) {
      var r = e.target;
      if ((e.key === 'Enter' || e.key === ' ') && r.classList && r.classList.contains('af-item')) {
        e.preventDefault();
        toggleRow(r);
      }
      if ((e.key === 'ArrowLeft' || e.key === 'ArrowRight') && r.classList && r.classList.contains('af-tab')) {
        e.preventDefault();
        setView(view === 'alerts' ? 'earnings' : 'alerts');
      }
    });
    pop.addEventListener('focusout', function (e) {
      var to = e.relatedTarget;
      if (to && !pop.contains(to) && to !== bell) close(false);
    });
    document.body.appendChild(pop);
  }
  function toggleRow(r) {
    var open = !r.classList.contains('af-open');
    r.classList.toggle('af-open', open);
    r.setAttribute('aria-expanded', open ? 'true' : 'false');
  }
  function onPopClick(e) {
    var t = e.target;
    if (!t || !t.closest) return;
    var a = t.closest('a.af-sym');
    if (a) {
      /* the same link twice fires no hashchange: re-announce it, as home.js does for its routes */
      var h = a.getAttribute('href');
      if (location.hash === h) {
        e.preventDefault();
        try { window.dispatchEvent(new HashChangeEvent('hashchange')); } catch (er) { /* very old browser */ }
      }
      close(false);
      return;
    }
    var tab = t.closest('.af-tab');
    if (tab) { setView(tab.getAttribute('data-view')); return; }
    var sc = t.closest('.af-schip');
    if (sc) { pickSector(sc.getAttribute('data-sector') || ''); return; }
    var mc = t.closest('.af-mchip');
    if (mc) { pickMarket(mc.getAttribute('data-market') || ''); return; }
    var chip = t.closest('.af-chip');
    if (chip) { filter = chip.getAttribute('data-rule') || ''; paint(); focusChip(); return; }
    if (t.closest('.af-mark')) { markAllRead(); var x = pop.querySelector('.af-x'); if (x) x.focus(); return; }
    if (t.closest('.af-x')) { close(true); return; }
    var r = t.closest('.af-item');
    if (r) toggleRow(r);
  }
  function focusChip() {
    var c = pop.querySelector('.af-chips .af-chip[aria-pressed="true"]');
    if (c) c.focus();
  }
  function pickMarket(k) {
    market = k && k === market ? '' : k;            // the picked chip again = All markets
    saveMarket(market);
    paint();
    var row = pop.querySelector('.af-mchips:not(.af-schips)'), c = row && row.querySelector('.af-mchip[aria-pressed="true"]');
    if (!c) return;
    c.focus({ preventScroll: true });
    revealChip(row, c);
  }
  function pickSector(k) {
    sector = k && k === sector ? '' : k;            // the picked chip again = All sectors
    saveSector(sector);
    paint();
    var row = pop.querySelector('.af-schips'), c = row && row.querySelector('.af-schip[aria-pressed="true"]');
    if (!c) return;
    c.focus({ preventScroll: true });
    revealChip(row, c);
  }

  /* absolute, in page coordinates: under the bell, right edges aligned, inside an 8px gutter;
     at phone width it spans the screen */
  function place() {
    if (!pop || pop.hidden) return;
    var de = document.documentElement, r = bell.getBoundingClientRect();
    var vw = de.clientWidth || window.innerWidth, vh = window.innerHeight;
    var sx = window.pageXOffset || 0, sy = window.pageYOffset || 0;
    var full = vw <= PHONE;
    pop.classList.toggle('af-full', full);
    var w = full ? vw : Math.min(460, vw - 16);
    var left = full ? 0 : Math.max(8, Math.min(r.right - w, vw - w - 8));
    pop.style.width = w + 'px';
    pop.style.left = Math.round(left + sx) + 'px';
    pop.style.top = Math.round(r.bottom + 6 + sy) + 'px';
    pop.style.maxHeight = Math.max(260, Math.round(vh - r.bottom - 14)) + 'px';
  }
  function open() {
    if (!pop) build();
    if (view === 'earnings' && calFailed) calFailed = false;   // reopening retries a failed calendar fetch
    pop.hidden = false;
    bell.setAttribute('aria-expanded', 'true');
    bell.removeAttribute('data-tip');               // the hover tip would sit on top of the panel
    var tip = document.getElementById('tipbox');
    if (tip) tip.style.display = 'none';
    paint();
    place();
    try { pop.focus({ preventScroll: true }); } catch (e) { pop.focus(); }
  }
  function close(refocus) {
    if (!pop || pop.hidden) return;
    var had = pop.contains(document.activeElement);
    pop.hidden = true;
    bell.setAttribute('aria-expanded', 'false');
    if (tipText) bell.setAttribute('data-tip', tipText);
    if (refocus || had) bell.focus();
  }

  function mount() {
    if (document.getElementById('alert-bell')) return;
    var anchor = document.getElementById('run-badge') || document.getElementById('theme-btn');
    var header = document.querySelector('.page-header');
    if (!anchor && !header) return;
    bell = button('af-bell', '🔔');
    bell.id = 'alert-bell';
    bell.setAttribute('aria-haspopup', 'dialog');
    bell.setAttribute('aria-expanded', 'false');
    bell.setAttribute('aria-controls', 'alert-pop');
    countEl = el('span', 'af-count');
    countEl.setAttribute('aria-hidden', 'true');
    countEl.hidden = true;
    bell.appendChild(countEl);
    if (anchor && anchor.id === 'run-badge') anchor.insertAdjacentElement('afterend', bell);
    else if (anchor) anchor.insertAdjacentElement('beforebegin', bell);
    else header.appendChild(bell);
    refresh();

    bell.addEventListener('click', function (e) {
      e.preventDefault();
      if (pop && !pop.hidden) close(false); else open();
    });
    /* outside click closes. The event's own path decides "inside", not pop.contains(target): a chip
       or "Mark all read" repaints the panel under the click, so by the time the click reaches
       document its target is detached and would read as outside (seen 2026-10-16: a chip click
       closed the panel). composedPath() is fixed when dispatch starts. */
    document.addEventListener('click', function (e) {
      if (!pop || pop.hidden) return;
      var path = typeof e.composedPath === 'function' ? e.composedPath() : [];
      if (path.indexOf(pop) >= 0 || path.indexOf(bell) >= 0) return;
      if (pop.contains(e.target) || bell.contains(e.target)) return;
      close(false);
    });
    /* capture on window: the panel is the top layer, so its Esc must not also close the company
       view or a picker underneath (company.js and skins.js listen on document) */
    window.addEventListener('keydown', function (e) {
      if (e.key !== 'Escape' || !pop || pop.hidden) return;
      e.preventDefault();
      e.stopPropagation();
      close(true);
    }, true);
    window.addEventListener('resize', place);
    window.addEventListener('storage', function (e) { if (e.key === SEEN_KEY) refresh(); });   // another tab marked them read
    load();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount);
  else mount();
})();
