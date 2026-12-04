/* usage.js — site usage beacon (2026-10-21). Counts people, engaged minutes per tab and which tabs are used, with no
   personal data: a random browser id in localStorage, no cookie, no IP stored, no third party. Small batches go to
   POST /api/usage (Cloudflare Pages Function → D1 "cockpit-usage"); the read side is localhost:8799/usage
   (bin/cockpit usage). Skips localhost, bots and browsers sending the Global Privacy Control signal.
   Opt your own browser out once with ?nocount=1 (?nocount=0 undoes it). Delete the script tag in index.html to
   switch the beacon off. Loaded first among the deferred scripts so the entry URL and referrer are read before the
   app rewrites the address. */
(function () {
  'use strict';
  var host = location.hostname, search = location.search || '';
  var LS = null; try { LS = window.localStorage; } catch (e) {}
  if (!LS) return;
  var m = /[?&]nocount=([01])/.exec(search);
  if (m) { try { if (m[1] === '1') LS.setItem('cu_off', '1'); else LS.removeItem('cu_off'); } catch (e) {} }
  if (LS.getItem('cu_off') === '1') return;
  if (/^(localhost|127\.0\.0\.1|\[::1\])$/.test(host) && !/[?&]count=1/.test(search)) return;
  if (navigator.webdriver || navigator.globalPrivacyControl || !navigator.sendBeacon) return;
  if (/bot|crawl|spider|slurp|headless|lighthouse|preview|fetch|monitor|scan/i.test(navigator.userAgent)) return;

  // the URL this page load started on (an SEO page keeps its path here even after the app moves to /#route)
  var entry = '/';
  try {
    var nav = performance.getEntriesByType ? performance.getEntriesByType('navigation')[0] : null;
    entry = new URL((nav && nav.name) || document.URL).pathname.slice(0, 120) || '/';
  } catch (e) {}
  var ref = '';
  try { ref = document.referrer ? new URL(document.referrer).hostname.slice(0, 64) : ''; } catch (e) {}
  if (ref === host) ref = '';
  // no referrer but a campaign tag (ChatGPT, Perplexity and others append utm_source=<their host>): keep it as utm:<tag>
  // so AI-assistant clicks are not lost among direct visits (2026-12-04). The tag only, never the rest of the URL.
  if (!ref) {
    try {
      var utm = new URL((nav && nav.name) || document.URL).searchParams.get('utm_source') || '';
      utm = utm.toLowerCase().replace(/[^a-z0-9.-]/g, '').slice(0, 48);
      if (utm) ref = 'utm:' + utm;
    } catch (e) {}
  }

  function rid() {
    var a = new Uint8Array(8), s = '';
    window.crypto.getRandomValues(a);
    for (var i = 0; i < 8; i++) s += (a[i] >> 4).toString(16) + (a[i] & 15).toString(16);
    return s;
  }
  var uid = LS.getItem('cu_id'), newu = 0;
  if (!/^[0-9a-f]{16,32}$/.test(uid || '')) {
    uid = rid(); newu = 1;
    try { LS.setItem('cu_id', uid); } catch (e) { return; }
  }
  var sid = rid();

  // "#rotation?sector=…" → rotation · "#company=NVDA&face=fin" → company/fin · "#mrm/M-022/outputs" → mrm ·
  // "#macro/fx" → macro/fx · "" → home. Tickers, model ids and filters never leave the browser.
  function route() {
    var h = location.hash.replace(/^#\/?/, '');
    var q = h.indexOf('?'); if (q >= 0) h = h.slice(0, q);
    if (!h) return 'home';
    if (/^company=/.test(h)) {
      var f = /[&]face=([a-z][a-z_-]{0,23})/.exec(h);
      return 'company' + (f ? '/' + f[1] : '');
    }
    var seg = h.split('/');
    var r = seg[0].replace(/[=&].*$/, '').replace(/[^a-z0-9_-]/gi, '').toLowerCase().slice(0, 24) || 'home';
    if (seg[1] && /^[a-z][a-z_-]{0,23}$/.test(seg[1])) r += '/' + seg[1];
    return r;
  }

  var cur = { r: route(), s: 0, v: 1 }, queue = [], first = true;
  var lastInput = Date.now(), sentAt = Date.now();
  function touch() { lastInput = Date.now(); }
  ['pointerdown', 'keydown', 'wheel', 'touchstart', 'mousemove', 'scroll'].forEach(function (t) {
    addEventListener(t, touch, { passive: true, capture: true });
  });

  function flush() {
    if (cur.s > 0 || cur.v) { queue.push({ r: cur.r, s: cur.s, v: cur.v }); cur = { r: cur.r, s: 0, v: 0 }; }
    if (!queue.length) return;
    var body = { uid: uid, sid: sid, ev: queue.slice(0, 40) };
    if (first) { body.entry = entry; body.ref = ref; body.newu = newu; first = false; }
    queue = []; sentAt = Date.now();
    try { navigator.sendBeacon('/api/usage', new Blob([JSON.stringify(body)], { type: 'application/json' })); } catch (e) {}
  }

  // engaged time: 5-second ticks while the tab is visible and the person touched it within the last minute
  setInterval(function () {
    var now = Date.now();
    if (document.visibilityState === 'visible' && now - lastInput < 60000) cur.s += 5;
    if (now - sentAt > 120000 && (queue.length || cur.s >= 60)) flush();
  }, 5000);
  addEventListener('hashchange', function () {
    var r = route();
    if (r === cur.r) return;                       // only a filter changed — same tab, keep counting
    queue.push({ r: cur.r, s: cur.s, v: cur.v });
    cur = { r: r, s: 0, v: 1 };
    if (queue.length >= 10) flush();
  });
  addEventListener('visibilitychange', function () { if (document.visibilityState === 'hidden') flush(); });
  addEventListener('pagehide', flush);
})();
