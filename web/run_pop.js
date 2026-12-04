/* ◐ RUN-STATUS CARD — the header badge's hover, as cards (2026-10-02).
   The badge's hover used to be five lines of prose, about ninety words, and the
   eye had to read all of it to find the one fact that mattered. This paints the
   same facts as a small panel instead: a verdict strip, three stat tiles (data ·
   last run · warnings) and, when feeds are stranded, a card naming them as chips
   with the date they stopped at and one line on the fix.
   Hook-in over app.js: loadRunStatus() hands its computed facts over on a
   'run-status' event (and leaves them on #run-badge._run); nothing here re-reads
   run_status.json or re-derives staleness. This module owns the badge's hover,
   click (pins the card open) and keyboard (Esc closes), and strips the badge's
   data-tip so the generic text tooltip stays out of the way. The QA gate line
   reads qa_report.json's summary.gate — the publish gate itself — rather than the
   run log's wording. Remove the script tag and the css link to get the text
   tooltip back: app.js still writes it. */
(function () {
  'use strict';
  var badge = document.getElementById('run-badge');
  if (!badge) return;

  var pop = null, facts = badge._run || null, pinned = false, openT = 0, closeT = 0;
  var qa = null, qaKey = '';          // qa_report.json .summary, fetched when the card opens

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }
  var MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  var DOW = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  function fmtDay(iso) {              // '2026-10-01' -> 'Wed 1 Oct'
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || '');
    if (!m) return '—';
    var d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
    return DOW[d.getUTCDay()] + ' ' + d.getUTCDate() + ' ' + MON[d.getUTCMonth()];
  }
  function ago(iso) {
    var t = iso ? new Date(iso).getTime() : NaN;
    if (!isFinite(t)) return '';
    var m = Math.max(0, Math.round((Date.now() - t) / 60000));
    if (m < 60) return m + 'm ago';
    var h = Math.floor(m / 60);
    if (h < 24) return h + 'h ago';
    return Math.floor(h / 24) + 'd ago';
  }
  function sessions(n) { return n + ' session' + (n === 1 ? '' : 's'); }
  var ICON = { ok: '✓', warn: '◐', failed: '✕', running: '↻', skipped: '☾' };

  /* The fix as ONE short line. The long STALE_CAUSE prose stays on the tab
     banners, where there is room for it; here it is cut to the action. Keys
     mirror STALE_CAUSE (app.js); anything it knows that this map does not falls
     back to that prose with its trailing parenthetical dropped. */
  var GATEWAY = ['IB Gateway must be listening and logged in on 127.0.0.1:4001, then run ', './run_options.sh'];
  var SHORT_FIX = {
    'options.json': GATEWAY, 'oi.json': GATEWAY, 'options_picks.json': GATEWAY,
    'options_india.json': ['Refreshes with the 12:00 SGT India job off live TradingView chains', '']
  };
  function fixFor(behind) {
    for (var i = 0; i < behind.length; i++) {
      var f = behind[i][0] + '.json';
      if (SHORT_FIX[f]) return SHORT_FIX[f];
      if (typeof STALE_CAUSE !== 'undefined' && STALE_CAUSE[f]) {
        return [STALE_CAUSE[f].replace(/\s*\([^()]*\)\.?$/, '.'), ''];
      }
    }
    return null;
  }

  /* Warnings by SHAPE, named: the run logs one line per horizon spanning a
     price-store gap, so a dozen lines differ only in their dates. Say what kind
     dominates, not which dates. */
  var KINDS = [
    [/missing from the price store/i, 'price-store gaps'],
    [/QA gate RED/i, 'the QA gate'],
    [/Traceback|Error:/i, 'a Python error'],
    [/stale|behind/i, 'stale inputs']
  ];
  function warnKind(lines) {
    var best = null, counts = {};
    (lines || []).forEach(function (t) {
      t = String(t);
      var label = null;
      for (var i = 0; i < KINDS.length && !label; i++) if (KINDS[i][0].test(t)) label = KINDS[i][1];
      if (!label) label = t.replace(/^\s*WARN:\s*/i, '').split(/ — |: /)[0].slice(0, 48);
      counts[label] = (counts[label] || 0) + 1;
      if (!best || counts[label] > counts[best]) best = label;
    });
    return best ? 'mostly ' + best : '';
  }

  function loadQa() {
    var key = (facts && facts.finished) || '';
    if (qa && qaKey === key) return;
    qaKey = key;
    var dir = typeof DATA_DIR !== 'undefined' ? DATA_DIR : 'data/';
    fetch(dir + 'qa_report.json', { cache: 'no-store' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (j) { qa = (j && j.summary) || null; if (pop && !pop.hidden) paint(); })
      .catch(function () {});
  }
  function qaLine(f) {
    if (qa && qa.gate) {
      var g = qa.gate, red = +qa.red || 0, blk = g.blocking_red || [];
      if (g.verdict === 'PASS') return 'QA gate PASS' + (red ? ' · ' + red + ' red, all advisory' : ' · no reds');
      return 'QA gate ' + g.verdict + ' · publish blocked' + (blk.length ? ' (' + blk.join(', ') + ')' : '');
    }
    var logged = (f.warnLines || []).some(function (t) { return /QA gate RED/i.test(String(t)); });
    return logged ? 'QA gate RED in the run log' : '';
  }

  function tile(k, v, vCls, s1, s2) {
    var t = el('div', 'rp-tile');
    t.appendChild(el('div', 'rp-k', k));
    t.appendChild(el('div', 'rp-v' + (vCls ? ' ' + vCls : ''), v));
    if (s1) t.appendChild(el('div', 'rp-s', s1));
    if (s2) t.appendChild(el('div', 'rp-s', s2));
    return t;
  }

  function paint() {
    if (!pop) build();
    pop.textContent = '';
    if (!facts) { pop.appendChild(el('div', 'rp-msg', 'Checking the run record…')); place(); return; }
    if (facts.error) { pop.appendChild(el('div', 'rp-msg', facts.error)); place(); return; }
    var f = facts, behind = f.behind || [], n = behind.length;
    var closed = f.state === 'skipped' && f.tone === 'ok';
    var toneCls = f.state === 'running' ? 'running' : closed ? 'skipped' : f.tone;
    var head = f.state === 'running' ? 'Refresh in flight'
             : closed ? 'Market closed · nothing due'
             : f.failed ? 'Refresh failed'
             : f.gap ? 'Platform ' + sessions(f.gap) + ' behind'
             : n ? 'Platform current' : 'All current';

    var h = el('div', 'rp-head ' + toneCls);
    h.appendChild(el('span', 'rp-ic', ICON[toneCls] || '·'));
    h.appendChild(el('span', 'rp-title', head));
    if (n) h.appendChild(el('span', 'rp-pill', n + (f.nAll ? ' of ' + f.nAll : '') + ' feed' + (n > 1 || f.nAll ? 's' : '') + ' stranded'));
    pop.appendChild(h);

    var tiles = el('div', 'rp-tiles');
    tiles.appendChild(tile('Data through', fmtDay(f.latest), f.gap ? 'bad' : 'ok',
      f.gap ? 'US close ' + fmtDay(f.due) + ' not in yet' : 'at the US close due'));
    var runSub = (f.label || f.kind || 'run').replace(/\s*refresh$/i, '');
    if (f.kind === 'india' && !/india/i.test(runSub)) runSub = 'India ' + runSub;
    if (f.duration) runSub += ' · ' + f.duration + ' min';
    if (f.failed) runSub += ' · failed'; else if (f.state === 'running') runSub += ' · still running';
    tiles.appendChild(tile('Last run', ago(f.finished) || '—', f.failed ? 'bad' : f.state === 'running' ? 'run' : '', runSub));
    var nw = +f.warnings || 0;
    tiles.appendChild(tile('Warnings', nw ? String(nw) : 'none', nw ? 'warn' : 'ok', qaLine(f), nw ? warnKind(f.warnLines) : ''));
    pop.appendChild(tiles);

    if (n) {
      var groups = [], byDate = {};
      behind.forEach(function (b) {
        var d = String(b[1] || '').slice(0, 10);
        if (!byDate[d]) { byDate[d] = { d: d, n: b[2], names: [] }; groups.push(byDate[d]); }
        byDate[d].names.push(b[0]);
      });
      var sec = el('div', 'rp-sec');
      var sh = el('div', 'rp-sec-h');
      sh.appendChild(el('b', null, 'Stranded'));
      sh.appendChild(el('span', null, groups.length === 1
        ? 'at ' + fmtDay(groups[0].d) + ' · ' + sessions(groups[0].n) + ' behind'
        : groups.length + ' dates · deepest ' + sessions(behind[0][2]) + ' behind'));
      sec.appendChild(sh);
      groups.slice(0, 3).forEach(function (g) {
        var row = el('div', 'rp-group');
        if (groups.length > 1) row.appendChild(el('span', 'rp-date', fmtDay(g.d)));
        g.names.sort().forEach(function (k) {
          var c = el('span', 'rp-chip', k);
          c.title = k + '.json · as of ' + g.d + ' · ' + sessions(g.n) + ' behind';
          row.appendChild(c);
        });
        sec.appendChild(row);
      });
      if (groups.length > 3) sec.appendChild(el('div', 'rp-more', '+' + (groups.length - 3) + ' more dates'));
      var fix = fixFor(behind);
      if (fix) {
        var fl = el('div', 'rp-fix');
        fl.appendChild(el('span', 'rp-arrow', '→'));
        var body = el('span');
        body.appendChild(document.createTextNode(fix[0]));
        if (fix[1]) body.appendChild(el('code', null, fix[1]));
        fl.appendChild(body);
        sec.appendChild(fl);
      }
      pop.appendChild(sec);
    }
    place();
  }

  function build() {
    pop = el('div');
    pop.id = 'run-pop';
    pop.hidden = true;
    pop.setAttribute('role', 'dialog');
    pop.setAttribute('aria-label', 'Data freshness');
    pop.addEventListener('mouseenter', function () { clearTimeout(closeT); });
    pop.addEventListener('mouseleave', function () { if (!pinned) scheduleClose(); });
    document.body.appendChild(pop);
  }
  /* under the badge, right edges aligned (the badge sits at the right of the
     header), clamped to the viewport with the same 8px gutter the tooltips use */
  function place() {
    if (!pop || pop.hidden) return;
    var r = badge.getBoundingClientRect(), w = pop.offsetWidth, vw = window.innerWidth;
    var left = Math.max(8, Math.min(r.right - w, vw - w - 8));
    var top = r.bottom + 8;
    var room = window.innerHeight - top - 8;
    pop.style.maxHeight = room > 120 ? room + 'px' : '';
    pop.style.left = left + 'px';
    pop.style.top = top + 'px';
  }
  function open() {
    clearTimeout(closeT); clearTimeout(openT);
    if (!pop) build();
    pop.hidden = false;
    badge.setAttribute('aria-expanded', 'true');
    loadQa();
    paint();
  }
  function close() {
    clearTimeout(openT); clearTimeout(closeT);
    pinned = false;
    if (pop) pop.hidden = true;
    badge.setAttribute('aria-expanded', 'false');
    badge.classList.remove('rp-pinned');
  }
  function scheduleClose() {
    clearTimeout(closeT);
    closeT = setTimeout(function () { if (!pinned) close(); }, 260);
  }

  badge.setAttribute('aria-haspopup', 'dialog');
  badge.setAttribute('aria-expanded', 'false');
  badge.addEventListener('mouseenter', function () {
    clearTimeout(closeT);
    if (pop && !pop.hidden) return;
    openT = setTimeout(open, 120);
  });
  badge.addEventListener('mouseleave', function () { clearTimeout(openT); if (!pinned) scheduleClose(); });
  badge.addEventListener('click', function (e) {          // click pins it open; click again closes
    e.preventDefault();
    if (pinned) { close(); return; }
    pinned = true;
    badge.classList.add('rp-pinned');
    open();
  });
  badge.addEventListener('focus', open);
  badge.addEventListener('blur', function () { if (!pinned) scheduleClose(); });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && pop && !pop.hidden) close(); });
  document.addEventListener('click', function (e) {
    if (pop && !pop.hidden && !pop.contains(e.target) && !badge.contains(e.target)) close();
  });
  window.addEventListener('resize', place);
  window.addEventListener('scroll', function () {
    if (!pop || pop.hidden) return;
    if (badge.getBoundingClientRect().bottom < 0) close(); else place();
  }, true);

  function takeFacts(d) {
    facts = d || badge._run || null;
    delete badge.dataset.tip;                 // the generic tooltip must not fire too
    badge.removeAttribute('data-tip-pre');
    if (pop && !pop.hidden) { loadQa(); paint(); }
  }
  document.addEventListener('run-status', function (e) { takeFacts(e.detail); });
  if (facts) takeFacts(facts);
})();
