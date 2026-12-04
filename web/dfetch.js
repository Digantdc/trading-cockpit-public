/* dfetch.js — one download per data file per page session, content-addressed on the public site.
   v1 (2026-10-12, assessment Wave A): patches window.fetch for same-origin GET requests under data/…json (any
   ?v=). The first caller downloads; every caller, the first included, gets its OWN Response built from the
   cached text, so each still parses its own copy and may mutate it freely. Failures are never cached, so
   loadTab's {retry:true} path really refetches.
   v2 (2026-10-19, load-time work): the public build inlines window.__DATA_HASHES (pipeline/stamp_public.py →
   {files:{"home.json":"<md5-12>","fin/_index.json":…}}) and this rewrites each data request to
   data/<file>.json?h=<hash>, with the browser's normal HTTP cache allowed instead of the app's cache:'no-store'.
   The URL changes whenever the content does, so pipeline/public_assets/_headers marks /data/*.json immutable
   for a year: a refresh or a new tab re-reads every data file from the browser cache (0 bytes over the wire),
   and a new publish changes only the hashes inside index.html, which is always revalidated. A file the map
   does not know keeps v1 behaviour exactly (no-store passthrough + dedupe) — localhost ships no map, so it
   is unchanged. A hashed request that fails (an old tab's map after a new publish) falls back to the plain
   URL once, uncached. Hook-in: zero app.js edits.
   QA: window.dfetchStats() → {hits, misses, dupesAvoided, hashed, fallbacks, cached, mb, mapped}. */
(function () {
  if (window.__dfetchInstalled) return;
  window.__dfetchInstalled = true;
  var RE = /(^|\/)data\/[^?#]+\.json(\?[^#]*)?$/;
  /* v3 (2026-10-21): the run badge polls data/run_status*.json every minute (app.js loadRunStatus), but every
     poll was answered from this memo (and, on the public build, addressed by the hash inlined at page load),
     so an open tab kept showing the previous run. These files are never memoised; on the public build
     (hash map present) each request also carries ?t= so the edge cannot answer with a copy it cached before
     _headers marked them no-cache. stamp_public.py leaves them out of the hash map for the same reason. */
  var LIVE = /(^|\/)run_status[^\/?#]*\.json$/;
  var orig = window.fetch.bind(window);
  var cache = new Map();                 // key -> { p: Promise<rec>, pending, size }
  var stats = { hits: 0, misses: 0, dupesAvoided: 0, hashed: 0, fallbacks: 0 };
  var MAX_BYTES = 160 * 1048576;         // past this, the oldest entries go (LRU by insertion)
  var bytes = 0;
  function evict() {
    var it = cache.keys(), k;
    while (bytes > MAX_BYTES && !(k = it.next()).done) {
      var e = cache.get(k.value); cache.delete(k.value); bytes -= (e && e.size) || 0;
    }
  }
  function hashMap() {
    var m = window.__DATA_HASHES;
    return (m && typeof m === 'object' && m.files && typeof m.files === 'object') ? m.files : null;
  }
  /* What to do with a request: null = not ours. Otherwise {key, url, init, hashed, plainUrl, plainInit}:
     key is the dedupe key, url/init what is downloaded. A known file is addressed by its content hash and
     loses the caller's cache mode (the URL is the version, so the HTTP cache is safe to use); an unknown
     one keeps the caller's URL and init untouched. */
  function plan(input, init) {
    try {
      var u = typeof input === 'string' ? input : (input && input.url) || '';
      var a = new URL(u, location.href);
      if (a.origin !== location.origin) return null;
      if (!RE.test(a.pathname + a.search)) return null;
      var files = hashMap();
      var i = a.pathname.indexOf('/data/');
      var rel = i >= 0 ? a.pathname.slice(i + 6) : '';
      try { rel = decodeURIComponent(rel); } catch (e) { /* keep as is */ }
      var h = files && rel ? files[rel] : null;
      if (LIVE.test(a.pathname)) {
        var live = a.href;
        if (files) { var lu = new URL(a.pathname, location.href); lu.search = (a.search ? a.search + '&' : '?') + 't=' + Date.now(); live = lu.href; }
        return { live: true, url: live };
      }
      if (typeof h === 'string' && h) {
        var hashed = new URL(a.pathname, location.href);
        hashed.search = '?h=' + h;
        var init2 = {};
        if (init) for (var k in init) if (Object.prototype.hasOwnProperty.call(init, k) && k !== 'cache') init2[k] = init[k];
        return { key: hashed.href, url: hashed.href, init: init2, hashed: true, plainUrl: a.href, plainInit: init };
      }
      return { key: a.href, url: input, init: init, hashed: false };
    } catch (e) { return null; }
  }
  function download(url, init) {
    return orig(url, init).then(function (res) {
      var ctype = res.headers.get('content-type') || 'application/json';
      return res.text().then(function (text) {
        return { ok: res.ok, status: res.status, statusText: res.statusText, ctype: ctype, text: text, size: text.length };
      });
    });
  }
  function toResponse(rec) {
    return new Response(rec.text, { status: rec.status, statusText: rec.statusText,
                                    headers: { 'content-type': rec.ctype } });
  }
  window.fetch = function (input, init) {
    var method = ((init && init.method) || (input && input.method) || 'GET').toUpperCase();
    var pl = method === 'GET' ? plan(input, init) : null;
    if (!pl) return orig(input, init);
    if (pl.live) return orig(pl.url, init);                                  // live status file: no memo
    var entry = cache.get(pl.key);
    if (entry) { stats.hits++; if (entry.pending) stats.dupesAvoided++; return entry.p.then(toResponse); }
    stats.misses++;
    if (pl.hashed) stats.hashed++;
    var p = download(pl.url, pl.init).then(function (rec) {
      if (!rec.ok && pl.hashed) { stats.fallbacks++; return download(pl.plainUrl, pl.plainInit); }
      return rec;
    }).then(function (rec) {
      if (!rec.ok) { cache.delete(pl.key); rec.size = 0; return rec; }     // never cache a failure
      var e = cache.get(pl.key);
      if (e) { e.pending = false; e.size = rec.size; bytes += rec.size; evict(); }
      return rec;
    }).catch(function (err) { cache.delete(pl.key); throw err; });
    entry = { p: p, pending: true, size: 0 };
    cache.set(pl.key, entry);
    return p.then(toResponse);
  };
  window.dfetchStats = function () {
    var files = hashMap();
    return { hits: stats.hits, misses: stats.misses, dupesAvoided: stats.dupesAvoided, hashed: stats.hashed,
             fallbacks: stats.fallbacks, cached: cache.size, mb: +(bytes / 1048576).toFixed(1),
             mapped: files ? Object.keys(files).length : 0 };
  };
})();
