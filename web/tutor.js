/* tutor.js — Cockpit Tutorials: a motion engine that plays story-format animated tours inside the
   dashboard (2026-10-09). Spec: tutorials/SPEC.md. Stories register themselves from the generated
   bundle tutor_stories.js (Tutor.register). Hook-in: ZERO app.js edits — it reads the app's globals
   by name at call time (state, TABS) when they exist and degrades to the hash when they do not.

   Entry points: the `▶ Tour` toolbar button (inserted after ⓘ Guide), a card at the top of the open
   ⓘ Guide, a first-visit toast, and `?tour=<id>` in the URL (`?tour=markets#rotation`).
   Export contract (MP4 pipeline, tutorials/render): `?tour=<id>&export=1` → Tutor.exportReady(),
   Tutor.exportInfo(), Tutor.exportSeek(t). Deterministic: every frame is a pure function of t. */
(function () {
  'use strict';
  if (window.Tutor) return;

  var STORIES = {}, ORDER = [];
  var SCENES = {}, PLAY_HOOKS = [], FRAME_HOOKS = [];   // scene types + hooks registered by tutor_chars.js
  var SEEN_KEY = 'tutor-seen', PREF_KEY = 'tutor-prefs', DISMISS_KEY = 'tutor-dismissed';
  var EXPORT = /[?&]export=1(&|$)/.test(location.search);
  var REDUCED = false;
  try { REDUCED = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches; } catch (e) { /* ignore */ }
  var P = null;                         // the active player
  var prefs = loadJSON(PREF_KEY, { voice: false, speed: 1, cc: true });
  if (prefs.sound == null) prefs.sound = true;   // narration + score on by default (owner, 2026-10-09)
  var CAST = null, CAST_P = null;       // web/data/tutor_cast.json (small)

  /* ------------------------------------------------------------------ utils */
  function $(id) { return document.getElementById(id); }
  function loadJSON(k, d) { try { var v = JSON.parse(localStorage.getItem(k) || 'null'); return v == null ? d : v; } catch (e) { return d; } }
  function saveJSON(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch (e) { /* private mode */ } }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function clamp(x, a, b) { return x < a ? a : x > b ? b : x; }
  function easeOut(p) { p = clamp(p, 0, 1); return 1 - Math.pow(1 - p, 3); }
  function easeInOut(p) { p = clamp(p, 0, 1); return p < .5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2; }
  function spring(p) { p = clamp(p, 0, 1); return 1 - Math.cos(p * Math.PI * 2.2) * Math.exp(-5.2 * p); }
  function words(s) { return String(s || '').trim() ? String(s).trim().split(/\s+/).length : 0; }
  function mmss(t) { t = Math.max(0, Math.round(t)); return Math.floor(t / 60) + ':' + ('0' + (t % 60)).slice(-2); }
  function hash01(i) { var x = Math.sin(i * 12.9898 + 78.233) * 43758.5453; return x - Math.floor(x); }
  function cssVar(name, fallback) { try { var v = getComputedStyle(document.documentElement).getPropertyValue(name).trim(); return v || fallback; } catch (e) { return fallback; } }
  function appState() { try { return (typeof state !== 'undefined' && state) ? state : null; } catch (e) { return null; } }
  function visible(el) { if (!el) return false; var r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden'; }
  function qs(sel) { try { return document.querySelector(sel); } catch (e) { return null; } }
  function pick(sel) {        // '#a' or ['#a', '#b'] → the first VISIBLE match (or the first match)
    var list = Array.isArray(sel) ? sel : [sel], first = null;
    for (var i = 0; i < list.length; i++) { var el = qs(list[i]); if (el && !first) first = el; if (el && visible(el)) return el; }
    return first;
  }
  function waitFor(sel, ms) {
    return new Promise(function (res) {
      var t0 = Date.now();
      (function poll() {
        var el = pick(sel);
        if (el && visible(el)) return res(el);
        if (Date.now() - t0 > (ms || 3000)) return res(el);
        setTimeout(poll, 90);
      })();
    });
  }
  function luminance(hex) {
    var m = /^#?([0-9a-f]{6})$/i.exec(String(hex).trim()); if (!m) return 0.1;
    var n = parseInt(m[1], 16), r = (n >> 16) / 255, g = ((n >> 8) & 255) / 255, b = (n & 255) / 255;
    return 0.2126 * r + 0.7152 * g + 0.0722 * b;
  }

  /* ------------------------------------------------------------------- data */
  function castLoad() {
    if (CAST) return Promise.resolve(CAST);
    if (CAST_P) return CAST_P;
    CAST_P = fetch('data/tutor_cast.json', { cache: 'no-store' }).then(function (r) { return r.ok ? r.json() : null; })
      .catch(function () { return null; }).then(function (j) { CAST = j || { rows: {} }; return CAST; });
    return CAST_P;
  }
  function liveRows() {
    var st = appState(); var env = st && st.data && st.data.rotation;
    return (env && env !== 'error' && Array.isArray(env.rows)) ? env.rows : null;
  }
  var liveIdx = null, liveIdxOf = null;
  function liveRow(sym) {
    var rows = liveRows(); if (!rows) return null;
    if (liveIdxOf !== rows) { liveIdx = new Map(); for (var i = 0; i < rows.length; i++) liveIdx.set(rows[i].symbol, rows[i]); liveIdxOf = rows; }
    return liveIdx.get(sym) || null;
  }
  function castRow(sym) { return (CAST && CAST.rows && CAST.rows[sym]) || null; }
  function rowAny(sym) { return liveRow(sym) || castRow(sym); }
  function fieldVal(sym, field) {
    var m = /^([fv])\.(.+)$/.exec(field);
    if (m) { var c = castRow(sym); var sub = c && c[m[1]]; return sub ? sub[m[2]] : null; }
    var l = liveRow(sym); if (l && l[field] !== undefined) return l[field];
    var cr = castRow(sym); return cr ? cr[field] : null;
  }
  var PCT_SIGNED = /^(r_|rs_|path_|ytd|from_52w|vs50d|accel|.*_g$|roic_spread|hurdle|debt_raised_pct|eps_surp)/;
  var PCT_PLAIN = /^(gross_margin|op_margin|fcf_margin|div_yield|fcf_yield|payout|roe|roa|roic|capex_int|equity_assets|goodwill_pct|float_pct|dso|dio|req_cagr)$/;
  var FRAC = /^(implied_g|coe|fdep)$/;
  var MULT = /^(fwd_pe|pe|ev_s|ebit_ev|de|nd_ebitda|implied_x|current_ratio|asset_turn|beta_1y|beta_3y|beta)$/;
  var INT = /^(f_score|g_score|n_analysts|mom_score|days_to_earnings)$/;
  var LOWER_BETTER = /^(fwd_pe|pe|ev_s|de|nd_ebitda|implied_x|beta_1y|beta|dso|dio|goodwill_pct|accruals)$/;
  var NEUTRAL = /^(mcap|avg_val20|close|from_52w_high|days_to_earnings|payout|implied_g|coe|fdep|float_pct|capex_int|equity_assets|n_analysts|mom_bucket|name|sector|region|symbol|beta_1y|beta)$/;
  function bare(field) { return String(field).replace(/^[fv]\./, ''); }
  function money(x) {
    var a = Math.abs(x), s = x < 0 ? '-' : '';
    if (a >= 1e12) return s + '$' + (a / 1e12).toFixed(2) + 'T';
    if (a >= 1e9) return s + '$' + (a / 1e9).toFixed(a >= 1e11 ? 0 : 1) + 'B';
    if (a >= 1e6) return s + '$' + (a / 1e6).toFixed(0) + 'M';
    return s + '$' + a.toFixed(0);
  }
  function fmtField(field, x, opt) {
    if (x == null || x === '' || (typeof x === 'number' && isNaN(x))) return '—';
    var f = bare(field), n = +x;
    if (f === 'mcap' || f === 'avg_val20') return money(n);
    if (f === 'close') return n.toFixed(2);
    if (FRAC.test(f)) return (n * 100).toFixed(1) + '%';
    if (MULT.test(f)) return n.toFixed(1) + '×';
    if (INT.test(f)) return String(Math.round(n));
    if (PCT_SIGNED.test(f)) return (n > 0 ? '+' : '') + n.toFixed(Math.abs(n) >= 100 ? 0 : 1) + '%';
    if (PCT_PLAIN.test(f)) return n.toFixed(1) + '%';
    if (typeof x === 'number') return n.toFixed(Math.abs(n) >= 100 ? 0 : 1);
    return String(x);
  }
  function dirClass(field, x) {
    var f = bare(field); if (x == null || !PCT_SIGNED.test(f)) return '';
    return +x > 0 ? 'up' : +x < 0 ? 'dn' : '';
  }
  function better(field, a, b) {       // 1 → a wins, -1 → b wins, 0 → no mark
    var f = bare(field); if (a == null || b == null || NEUTRAL.test(f)) return 0;
    if (+a === +b) return 0;
    var hi = +a > +b ? 1 : -1;
    return LOWER_BETTER.test(f) ? -hi : hi;
  }
  /* numbers animate: a formatted value at progress p (counts from 0 or from the right side) */
  function fmtAt(field, x, p) {
    if (x == null || typeof x !== 'number' || isNaN(x)) return fmtField(field, x);
    return fmtField(field, x * easeOut(p));
  }

  /* roles → symbols (first pick that exists in the data) */
  function resolveCast(story) {
    var out = {};
    Object.keys(story.cast || {}).forEach(function (role) {
      var c = story.cast[role], picks = c.pick || [], sym = null;
      for (var i = 0; i < picks.length; i++) { if (rowAny(picks[i])) { sym = picks[i]; break; } }
      if (!sym && c.fallback) sym = fallbackPick(c.fallback);
      if (!sym) sym = picks[0] || '?';
      var r = rowAny(sym) || {};
      out[role] = { sym: sym, label: c.label || r.name || sym, name: r.name || c.label || sym, emoji: c.emoji || '🏢', color: c.color || null, sector: r.sector, region: r.region };
    });
    return out;
  }
  function fallbackPick(fb) {
    var rows = liveRows() || Object.keys((CAST && CAST.rows) || {}).map(function (k) { return CAST.rows[k]; });
    var cand = rows.filter(function (r) { return (!fb.region || r.region === fb.region) && (!fb.sector || r.sector === fb.sector) && r.mcap; })
      .sort(function (a, b) { return (b.mcap || 0) - (a.mcap || 0); });
    var r = cand[(fb.rank || 1) - 1]; return r ? r.symbol : null;
  }
  /* placeholders: {A} {A.name} {A.sym} {A:r_1y} {A:f.gross_margin} {A>B:r_1y} {A<B:f.fwd_pe} {as_of} */
  var TPL = /\{([A-Z])(?:([<>])([A-Z]))?(?:\.(name|sym|label|sector|region)|:([a-zA-Z0-9_.]+))?\}/g;
  function tpl(s, cast) {
    if (s == null) return '';
    return String(s).replace(/\{as_of\}/g, (CAST && CAST.as_of) || '').replace(TPL, function (m, A, cmp, B, prop, field) {
      var a = cast[A]; if (!a) return m;
      if (cmp && B && field) {
        var b = cast[B]; if (!b) return m;
        var va = fieldVal(a.sym, field), vb = fieldVal(b.sym, field);
        if (va == null || vb == null) return '—';
        var aHigher = +va > +vb;
        return (cmp === '>' ? (aHigher ? a : b) : (aHigher ? b : a)).label;
      }
      if (prop) return prop === 'label' ? a.label : (a[prop] || a.label);
      if (field) return fmtField(field, fieldVal(a.sym, field));
      return a.label;
    });
  }
  /* caption → spans; numbers and quoted terms get a class for colour */
  function capHTML(text) {
    return String(text).split(/\s+/).filter(Boolean).map(function (w) {
      var cls = 'tw';
      if (/[\d]/.test(w) && /[%×$BMT\d]/.test(w)) cls += ' num';
      else if (/^[A-Z][A-Z]+/.test(w) && w.length > 2) cls += ' k';
      return '<span class="' + cls + '">' + esc(w) + '</span>';
    }).join('');
  }

  /* -------------------------------------------------------------- timeline */
  function typeOf(s) {
    if (s.end) return 'end'; if (s.try) return 'try'; if (s.quiz) return 'quiz';
    for (var k in SCENES) if (s[k] !== undefined) return k;
    if (s.versus) return 'versus';
    if (s.bars) return 'bars'; if (s.fact) return 'fact'; if (s.steps) return 'steps'; if (s.spot) return 'spot';
    if (s.route) return 'route'; if (s.title) return 'title'; return 'say';
  }
  function autoDur(s, type) {
    var n = s.voice ? words(s.voice) : (words(s.say) + words(s.title) + words(s.sub) + (s.fact ? words(s.fact.label) : 0));
    var d = n ? n / 2.85 + 1.25 : 3;
    if (type === 'spot') d += s.click ? 1.4 : 0.6;
    if (type === 'versus' || type === 'bars') d = Math.max(d, 6.5);
    if (type === 'fact') d = Math.max(d, 5);
    if (type === 'steps') d = Math.max(d, 7);
    if (type === 'title') d = Math.max(d, 3.6);
    if (type === 'route') d = 1.8;
    if (type === 'try') d = 6;
    if (type === 'quiz') d = 7;
    if (type === 'end') d = 12;
    if (SCENES[type]) d = Math.max(d, 6.5);
    return Math.round(clamp(d, 2.4, 13) * 10) / 10;
  }
  function compile(story, cues) {
    var steps = [], t = 0;
    (story.chapters || []).forEach(function (ch, ci) {
      (ch.steps || []).forEach(function (raw) {
        var s = Object.assign({}, raw); s.ci = ci; s.type = typeOf(s);
        s.gate = (s.type === 'try' || s.type === 'quiz') && !EXPORT;
        var cue = cues && cues.steps && cues.steps[steps.length];   // the narration track decides the pace
        var dur = cue && cue.dur != null ? +cue.dur : (s.dur != null ? +s.dur : autoDur(s, s.type));
        s.t0 = t; s.t1 = t + dur; t += dur; steps.push(s);
      });
    });
    return { steps: steps, total: t };
  }

  /* ------------------------------------------------------------------- DOM */
  function buildRoot() {
    var root = document.createElement('div');
    root.className = 'tutor'; root.id = 'tutor-root'; root.setAttribute('role', 'dialog'); root.setAttribute('aria-label', 'Tutorial');
    if (EXPORT) root.dataset.export = '1';
    root.innerHTML =
      '<canvas class="tutor-vibe"></canvas><div class="tutor-grain"></div>' +
      '<svg class="tutor-mask" aria-hidden="true"><path d=""></path></svg><div class="tutor-ring"></div><div class="tutor-cursor"></div>' +
      '<div class="tutor-vignette"></div><div class="tutor-stage"></div><div class="tutor-flash"></div><div class="tutor-wipe"></div>' +
      '<div class="tutor-chapcard"><div class="cc-num"></div><div class="cc-title"></div><div class="cc-bar"></div></div>' +
      '<div class="tutor-hud"><span class="hud-story"></span><span class="hud-sep">·</span><span class="hud-chap"></span></div><div class="tutor-prog"></div><div class="tutor-ret"><i></i><i></i><i></i><i></i></div>' +
      '<div class="tutor-callout"><div class="tc-av"></div><div class="tc-body"><div class="tc-kicker"></div><div class="tc-text"></div></div></div>' +
      '<div class="tutor-cap on"><div class="tc-av"></div><div class="tc-bubble"></div></div>' +
      '<div class="tutor-chap"></div>' +
      '<div class="tutor-bar">' +
        '<button class="tb-prev" title="Previous step (←)">‹</button>' +
        '<button class="tb-play" title="Play / pause (space)">❚❚</button>' +
        '<button class="tb-next" title="Next step (→)">›</button>' +
        '<span class="tb-time">0:00 / 0:00</span>' +
        '<input class="tb-seek" type="range" min="0" max="1000" value="0" aria-label="Seek">' +
        '<button class="tb-cc' + (prefs.cc ? ' on' : '') + '" title="Captions">CC</button>' +
        '<button class="tb-voice' + (prefs.sound ? ' on' : '') + '" title="Sound: narration and score">' + (prefs.sound ? '🔊' : '🔇') + '</button>' +
        '<button class="tb-speed" title="Speed">' + prefs.speed + '×</button>' +
        '<button class="tb-x" title="Close (Esc)">✕ Close</button>' +
      '</div><div class="tutor-sr" aria-live="polite"></div>';
    document.body.appendChild(root);
    return root;
  }
  function theme(root) {
    var bg = cssVar('--bg', '#0d1117'), dark = luminance(bg) < 0.45;
    root.style.setProperty('--tu-stage', dark ? 'color-mix(in srgb, ' + bg + ' 72%, #000 28%)' : 'color-mix(in srgb, ' + bg + ' 82%, ' + cssVar('--accent', '#2962ff') + ' 18%)');
    root.style.setProperty('--tu-ink', dark ? '#fff' : cssVar('--text', '#1f2933'));
    root.style.setProperty('--tu-ink2', dark ? 'rgba(255,255,255,.84)' : cssVar('--muted', '#6b7684'));
    P.dark = dark;
    P.cols = [cssVar('--accent', '#3b82f6'), cssVar('--bull', '#3fb950'), cssVar('--bear', '#f85149'), cssVar('--amber', '#d29922'), cssVar('--blue-chip', '#79b8ff'), cssVar('--accent', '#3b82f6')];
  }

  /* --------------------------------------------------------------- the vibe */
  var VIBES = {
    nebula: { speed: 0.22, blobs: 6, mirror: false, alpha: 0.55, dots: 70 },
    aurora: { speed: 0.16, blobs: 4, mirror: false, alpha: 0.5, dots: 40, band: true },
    synth: { speed: 0.3, blobs: 5, mirror: true, alpha: 0.6, dots: 90 },
    lava: { speed: 0.12, blobs: 7, mirror: false, alpha: 0.62, dots: 20 },
    matrix: { speed: 0.4, blobs: 3, mirror: true, alpha: 0.45, dots: 140 },
    calm: { speed: 0.08, blobs: 3, mirror: false, alpha: 0.35, dots: 0 }
  };
  function drawVibe(t, name) {
    var c = P.canvas, V = VIBES[name] || VIBES.nebula;
    var dpr = Math.min(window.devicePixelRatio || 1, 1.5), W = Math.round(window.innerWidth * 1.12), H = Math.round(window.innerHeight * 1.12);
    if (c.width !== Math.round(W * dpr) || c.height !== Math.round(H * dpr)) { c.width = Math.round(W * dpr); c.height = Math.round(H * dpr); }
    var ctx = c.getContext('2d'); ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.globalCompositeOperation = 'source-over';
    ctx.fillStyle = P.dark ? 'rgba(6,8,18,1)' : 'rgba(246,248,250,1)'; ctx.fillRect(0, 0, W, H);
    ctx.globalCompositeOperation = P.dark ? 'lighter' : 'multiply';
    var tt = REDUCED ? 3.3 : t, cols = P.cols, R = Math.min(W, H);
    for (var i = 0; i < V.blobs; i++) {
      var a = tt * V.speed * (0.35 + 0.11 * i) + i * 1.37;
      var x = W / 2 + Math.cos(a) * W * (0.22 + 0.07 * ((i * 7) % 3)), y = H / 2 + Math.sin(a * 1.31 + i) * H * (0.2 + 0.08 * ((i * 5) % 3));
      var r = R * (0.24 + 0.09 * Math.sin(tt * 0.6 + i * 2.1));
      var col = cols[i % cols.length];
      blob(ctx, x, y, r, col, V.alpha * (P.dark ? 1 : 0.95));
      if (V.mirror) { blob(ctx, W - x, y, r, col, V.alpha * 0.8); blob(ctx, x, H - y, r, col, V.alpha * 0.8); blob(ctx, W - x, H - y, r, col, V.alpha * 0.7); }
    }
    if (V.band) { ctx.globalAlpha = 0.35; for (var k = 0; k < 3; k++) { var g = ctx.createLinearGradient(0, 0, W, 0); g.addColorStop(0, 'transparent'); g.addColorStop(0.5, cols[(k + 1) % cols.length]); g.addColorStop(1, 'transparent'); ctx.fillStyle = g; var yy = H * (0.3 + 0.2 * k) + Math.sin(tt * 0.5 + k) * H * 0.08; ctx.fillRect(0, yy, W, H * 0.06); } ctx.globalAlpha = 1; }
    if (V.dots && !REDUCED) {
      ctx.globalCompositeOperation = 'source-over'; ctx.fillStyle = P.dark ? 'rgba(255,255,255,.55)' : 'rgba(30,40,60,.35)';
      for (var d = 0; d < V.dots; d++) {
        var px = (hash01(d) * W + tt * (14 + 40 * hash01(d + 99))) % W, py = (hash01(d + 7) * H + tt * (6 + 22 * hash01(d + 31))) % H;
        var rr = 0.8 + 1.8 * hash01(d + 3); ctx.beginPath(); ctx.arc(px, py, rr, 0, Math.PI * 2); ctx.fill();
      }
    }
  }
  function blob(ctx, x, y, r, col, alpha) {
    var g = ctx.createRadialGradient(x, y, 0, x, y, r);
    g.addColorStop(0, col); g.addColorStop(1, 'rgba(0,0,0,0)');
    ctx.globalAlpha = alpha; ctx.fillStyle = g; ctx.beginPath(); ctx.arc(x, y, r, 0, Math.PI * 2); ctx.fill(); ctx.globalAlpha = 1;
  }

  /* ------------------------------------------------------------- routing */
  function navTo(tab) {
    var btn = qs('.nav-item[data-tab="' + tab + '"]');
    if (btn) { btn.click(); return true; }
    try { if (typeof switchTab === 'function') { switchTab(tab); return true; } } catch (e) { /* ignore */ }
    location.hash = '#' + tab; return true;
  }
  var FACE_BTN = { perf: 'f-face-perf', fund: 'f-face-fund', bonds: 'f-face-bonds', cap: 'f-face-cap', val: 'f-face-val', scan: 'f-face-scan' };
  function go(where) {
    if (!where) return Promise.resolve();
    if (typeof where === 'string') {
      var h = tpl(where, P.cast);
      if (location.hash !== h) location.hash = h;
      return new Promise(function (r) { setTimeout(r, 350); });
    }
    if (where.hash) { var hh = tpl(where.hash, P.cast); if (location.hash !== hh) location.hash = hh; }
    if (where.tab) {
      var st = appState(), cur = st && st.tab;
      var alias = { countries: 'rotation', msectors: 'rotation' };
      if (!cur || (alias[where.tab] || where.tab) !== cur || where.tab === 'msectors' || where.tab === 'countries') navTo(where.tab);
    }
    var face = where.face && FACE_BTN[where.face];
    var p = face ? waitFor('#' + face, 2500).then(function (el) { if (el && !el.classList.contains('active-btn')) el.click(); }) : Promise.resolve();
    return p.then(function () { return new Promise(function (r) { setTimeout(r, 300); }); });
  }
  function currentTab() {
    var cv = qs('.cv-layer'); if (cv && visible(cv)) return 'company';
    var st = appState(); if (st && st.tab) { if (st.tab === 'rotation' && st.rotCountry) return 'macro'; return st.tab; }
    var h = location.hash.replace(/^#/, '').split(/[?&/]/)[0]; return h || 'home';
  }
  function currentFace() {
    var on = qs('.face-group .face-btn.active-btn'); if (!on) return null;
    for (var k in FACE_BTN) if (FACE_BTN[k] === on.id) return k; return null;
  }

  /* ---------------------------------------------------------------- player */
  function play(id, opts) {
    var story = STORIES[id]; if (!story) return false;
    opts = opts || {};
    if (P) stop(true);
    P = { story: story, id: id, t: 0, playing: false, idx: -1, raf: 0, last: 0, fired: {}, resolved: {}, gate: -1, startHash: location.hash, cast: {}, routed: null, speed: prefs.speed || 1, sfx: {}, cues: null, audio: null, music: null };
    P.root = buildRoot(); theme(P.root);
    P.canvas = P.root.querySelector('.tutor-vibe'); P.stage = P.root.querySelector('.tutor-stage'); P.cap = P.root.querySelector('.tutor-cap');
    P.callout = P.root.querySelector('.tutor-callout'); P.ring = P.root.querySelector('.tutor-ring'); P.cursor = P.root.querySelector('.tutor-cursor');
    P.maskPath = P.root.querySelector('.tutor-mask path'); P.bar = P.root.querySelector('.tutor-bar'); P.chap = P.root.querySelector('.tutor-chap'); P.sr = P.root.querySelector('.tutor-sr');
    P.capText = P.root.querySelector('.tc-bubble');
    P.root.dataset.mode = 'scene'; P.cap.classList.toggle('on', !!prefs.cc);
    wireControls();
    for (var hk = 0; hk < PLAY_HOOKS.length; hk++) { try { PLAY_HOOKS[hk](P); } catch (e) { /* a broken hook must not stop the story */ } }
    /* First paint is immediate: the timeline compiles with an empty cast (title cards carry no
       numbers), the clock starts, and the cast file + the route resolve underneath the first
       scene. When they land the current step is re-entered so placeholders fill in. */
    P.root.dataset.cine = story.cinematic === false ? '' : '1';
    P.flashEl = P.root.querySelector('.tutor-flash');
    P.talking = function () {
      var st = P.tl && P.tl.steps[P.idx]; if (!st) return false;
      var cue = P.cues && P.cues.steps && P.cues.steps[P.idx];
      if (cue && cue.voice) return (P.t - st.t0) < cue.len;
      return (P.t - st.t0) / Math.max(0.001, st.t1 - st.t0) < 0.6;
    };
    P.cast = resolveCast(story); P.tl = compile(story, null);
    P.root.querySelector('.tb-seek').max = String(Math.round(P.tl.total * 10));
    drawChapters();
    if (opts.t != null) P.t = clamp(+opts.t, 0, P.tl.total);
    renderAt(P.t);
    /* narration track: the recorded voice is the master clock when the story has one */
    var cuesP = Promise.resolve(null);
    if (story.audio && !EXPORT) {
      try { P.audio = new Audio('tutor_audio/' + story.audio + '.m4a'); P.audio.preload = 'auto'; P.audio.muted = !prefs.sound; } catch (e) { P.audio = null; }
      cuesP = fetch('tutor_audio/' + story.audio + '.json', { cache: 'no-store' }).then(function (r) { return r.ok ? r.json() : null; }).catch(function () { return null; })
        .then(function (c) { if (!P || P.story !== story || !c) return; P.cues = c; P.tl = compile(story, c); P.root.querySelector('.tb-seek').max = String(Math.round(P.tl.total * 10)); P.idx = -1; renderAt(P.t); });
    }
    var gesture = opts.gesture !== false;
    if (!EXPORT && opts.autoplay !== false) { if (gesture) setPlaying(true); else showStart(); }
    var routed = go(story.where);
    P.ready = Promise.all([castLoad().then(function () { if (!P || P.story !== story) return; P.cast = resolveCast(story); P.idx = -1; renderAt(P.t); }), cuesP, routed])
      .then(function () { if (!P || P.story !== story) return; P.idx = -1; renderAt(P.t); P.root.focus && P.root.focus(); });
    return true;
  }
  function showStart() {
    if (!P || P.root.querySelector('.tutor-start')) return;
    var d = document.createElement('div'); d.className = 'tutor-start';
    d.innerHTML = '<button type="button"><span class="ts-play">▶</span><span>Play with sound</span><small>' + esc(P.story.title) + ' · ' + mmss(P.tl.total) + '</small></button>';
    d.querySelector('button').onclick = function () { d.parentNode && d.parentNode.removeChild(d); setPlaying(true); };
    P.root.appendChild(d);
  }
  function stop(silent) {
    if (!P) return;
    setPlaying(false); speakStop(); musicStop();
    if (P.audio) { try { P.audio.pause(); P.audio.src = ''; } catch (e) { /* ignore */ } }
    if (P.root && P.root.parentNode) P.root.parentNode.removeChild(P.root);
    window.removeEventListener('keydown', onKey, true); window.removeEventListener('click', onTryClick, true); window.removeEventListener('resize', onResize);
    var was = P; P = null;
    if (!silent) markSeen(was.id, was.t / (was.tl ? was.tl.total : 1));
  }
  function setPlaying(on) {
    if (!P) return;
    P.playing = !!on; P.root.querySelector('.tb-play').textContent = on ? '❚❚' : '▶';
    if (on) {
      P.last = 0; cancelAnimationFrame(P.raf); P.raf = requestAnimationFrame(tick);
      if (P.audio) { try { P.audio.currentTime = P.t; P.audio.playbackRate = P.speed; P.audio.muted = !prefs.sound; var pr = P.audio.play(); if (pr && pr.catch) pr.catch(function () { if (P) { setPlaying(false); showStart(); } }); } catch (e) { /* ignore */ } }
      if (prefs.sound) musicStart();
    } else { cancelAnimationFrame(P.raf); speakStop(); if (P.audio) { try { P.audio.pause(); } catch (e) { /* ignore */ } } musicPause(); }
  }
  function tick(ts) {
    if (!P || !P.playing) return;
    if (P.last) {
      var dt = Math.min(0.1, (ts - P.last) / 1000) * P.speed;
      if (P.gate < 0) {
        if (P.audio && !P.audio.paused && !P.audio.ended && P.audio.readyState >= 2) P.t = Math.max(P.t, P.audio.currentTime);   // the recording is the clock
        else P.t += dt;
      }
    }
    P.last = ts;
    if (P.t >= P.tl.total) { P.t = P.tl.total - 0.001; renderAt(P.t); setPlaying(false); markSeen(P.id, 1); return; }
    renderAt(P.t);
    P.raf = requestAnimationFrame(tick);
  }
  function seek(t, keepPlaying) {
    if (!P || !P.tl) return;
    t = clamp(t, 0, P.tl.total - 0.001);
    Object.keys(P.fired).forEach(function (k) { if (P.tl.steps[k] && P.tl.steps[k].t0 >= t) delete P.fired[k]; });
    P.gate = -1; speakStop();
    P.t = t; if (P.audio) { try { P.audio.currentTime = t; } catch (e) { /* not loaded yet */ } }
    renderAt(t);
    if (keepPlaying === false) setPlaying(false);
  }
  function stepAt(t) { var s = P.tl.steps; for (var i = 0; i < s.length; i++) if (t < s[i].t1) return i; return s.length - 1; }

  function renderAt(t) {
    if (!P || !P.tl) return;
    var i = stepAt(t), s = P.tl.steps[i];
    if (i !== P.idx) { P.idx = i; enter(s, i); }
    var p = clamp((t - s.t0) / Math.max(0.001, s.t1 - s.t0), 0, 1);
    if (P.flashEl) P.flashEl.style.opacity = '0';
    update(s, i, p);
    cinematicChrome(s, i, t);
    for (var fh = 0; fh < FRAME_HOOKS.length; fh++) { try { FRAME_HOOKS[fh](s, p, t, P); } catch (e) { /* ignore */ } }
    var seekEl = P.root.querySelector('.tb-seek'); if (seekEl && document.activeElement !== seekEl) seekEl.value = String(Math.round(t * 10));
    P.root.querySelector('.tb-time').textContent = mmss(t) + ' / ' + mmss(P.tl.total);
    var pills = P.chap.querySelectorAll('.tch'); for (var k = 0; k < pills.length; k++) pills[k].classList.toggle('on', +pills[k].dataset.ci === s.ci);
    if (P.root.dataset.mode === 'scene') drawVibe(t, s.bg || P.story.vibe);
  }

  /* ---- enter: build the step's DOM once ---- */
  function enter(s, i) {
    var mode = s.type === 'spot' ? 'spot' : s.type === 'try' ? 'try' : s.type === 'route' ? 'route' : 'scene';
    P.root.dataset.mode = mode;
    P.cursor.style.opacity = '0'; P.target = null; P.stage.innerHTML = '';
    var say = tpl(s.say, P.cast);
    P.capText.innerHTML = capHTML(say); P.sr.textContent = say; P.cap.classList.toggle('empty', !say);
    if (say && prefs.sound && !P.audio && !EXPORT) speak(say);
    if (!EXPORT && prefs.sound) { var prev = P.tl.steps[i - 1]; if (!prev || prev.ci !== s.ci) musicChord(s.ci); if (s.type !== 'route' && s.type !== 'spot' && s.type !== 'try') sfx('whoosh'); }
    if (s.type === 'route') { P.routed = go(s.route); }
    if (s.type === 'spot' || s.type === 'try') {
      var sel = s.type === 'try' ? s.try.target : s.spot;
      P.callout.querySelector('.tc-kicker').textContent = s.kicker || (s.type === 'try' ? 'Your turn' : (P.story.chapters[s.ci] || {}).title || '');
      var tx = P.callout.querySelector('.tc-text');
      tx.innerHTML = esc(say || (s.type === 'try' ? tpl(s.try.say || '', P.cast) : ''));
      if (s.type === 'try') {
        tx.innerHTML += '<div class="tc-try"><span class="tc-do">👉 ' + esc(tpl(s.try.do, P.cast)) + '</span><button class="tc-skip" type="button">Skip</button></div>';
        P.callout.querySelector('.tc-skip').onclick = function () { resolveGate(i, false); };
        if (s.gate && !P.resolved[i]) { P.gate = i; window.addEventListener('click', onTryClick, true); }
      }
      P.target = null;
      waitFor(sel, 3500).then(function (el) {
        if (!P || P.idx !== i) return;
        P.target = el;
        if (el) { try { el.scrollIntoView({ block: 'center', inline: 'nearest', behavior: EXPORT || REDUCED ? 'instant' : 'smooth' }); } catch (e) { el.scrollIntoView(); } }
        positionSpot();
      });
    }
    if (mode === 'scene') buildScene(s, i);
  }
  function sceneCtx() {
    return { stage: P.stage, cast: P.cast, esc: esc, fmt: fmtField, fmtAt: fmtAt, better: better, tpl: function (x) { return tpl(x, P.cast); },
      val: function (role, field) { var r = P.cast[role]; return r ? fieldVal(r.sym, field) : null; },
      rows: function () { return liveRows() || Object.keys((CAST && CAST.rows) || {}).map(function (k) { return CAST.rows[k]; }); },
      dates: (CAST && CAST.spark_dates) || null,
      talking: function () { return P.talking ? P.talking() : true; },
      flash: function (v) { if (P.flashEl) P.flashEl.style.opacity = String(clamp(v, 0, 1)); if (v > 0.3 && !P.sfx[P.idx]) { P.sfx[P.idx] = true; sfx('impact'); } } };
  }
  /* ---- score + effects: a synth pad that changes chord per chapter, a whoosh on scene changes, an impact on reveals (Web Audio, no files) */
  var CHORDS = [[0, 7, 12, 19], [-2, 5, 12, 17], [-5, 2, 10, 14], [3, 10, 15, 22], [0, 7, 12, 19], [-4, 3, 12, 15]];
  function musicStart() {
    if (!P || P.music || !(window.AudioContext || window.webkitAudioContext)) return;
    try {
      var ac = new (window.AudioContext || window.webkitAudioContext)(), g = ac.createGain(), lp = ac.createBiquadFilter();
      g.gain.value = 0; g.connect(ac.destination); lp.type = 'lowpass'; lp.frequency.value = 480; lp.Q.value = 0.8; lp.connect(g);
      var oscs = [0, 1, 2, 3].map(function (i) { var o = ac.createOscillator(); o.type = i === 0 ? 'triangle' : 'sawtooth'; var og = ac.createGain(); og.gain.value = i === 0 ? 0.5 : 0.22; o.detune.value = (i - 1.5) * 7; o.connect(og); og.connect(lp); o.start(); return o; });
      var lfo = ac.createOscillator(), lg = ac.createGain(); lfo.frequency.value = 0.07; lg.gain.value = 240; lfo.connect(lg); lg.connect(lp.frequency); lfo.start();
      P.music = { ac: ac, g: g, lp: lp, oscs: oscs, lfo: lfo };
      musicChord((P.tl.steps[P.idx] || {}).ci || 0, true);
      g.gain.linearRampToValueAtTime(0.055, ac.currentTime + 1.2);
    } catch (e) { P.music = null; }
  }
  function musicChord(ci, now) {
    if (!P || !P.music) return; var m = P.music, ch = CHORDS[ci % CHORDS.length], base = 55;
    m.oscs.forEach(function (o, i) { var f = base * Math.pow(2, ch[i] / 12); if (now) o.frequency.value = f; else o.frequency.setTargetAtTime(f, m.ac.currentTime, 0.4); });
  }
  function musicPause() { if (P && P.music) { try { P.music.g.gain.setTargetAtTime(0, P.music.ac.currentTime, 0.15); } catch (e) { /* ignore */ } } }
  function musicStop() { if (!P || !P.music) return; var m = P.music; P.music = null; try { m.g.gain.setTargetAtTime(0, m.ac.currentTime, 0.1); setTimeout(function () { try { m.ac.close(); } catch (e) { /* ignore */ } }, 400); } catch (e) { /* ignore */ } }
  function sfx(kind) {
    if (!P || !P.music || !prefs.sound) return;
    try {
      var ac = P.music.ac, now = ac.currentTime;
      if (P.music.g.gain.value < 0.01) P.music.g.gain.setTargetAtTime(0.055, now, 0.2);
      if (kind === 'whoosh') {
        var n = ac.createBufferSource(), buf = ac.createBuffer(1, ac.sampleRate * 0.45, ac.sampleRate), d = buf.getChannelData(0);
        for (var i = 0; i < d.length; i++) d[i] = (Math.random() * 2 - 1) * Math.pow(1 - i / d.length, 1.5);
        n.buffer = buf; var bp = ac.createBiquadFilter(); bp.type = 'bandpass'; bp.Q.value = 1.2; bp.frequency.setValueAtTime(300, now); bp.frequency.exponentialRampToValueAtTime(3800, now + 0.3);
        var g = ac.createGain(); g.gain.setValueAtTime(0.0001, now); g.gain.exponentialRampToValueAtTime(0.18, now + 0.06); g.gain.exponentialRampToValueAtTime(0.0001, now + 0.42);
        n.connect(bp); bp.connect(g); g.connect(ac.destination); n.start(now); n.stop(now + 0.46);
      } else if (kind === 'impact') {
        var o = ac.createOscillator(), g2 = ac.createGain(); o.type = 'sine'; o.frequency.setValueAtTime(95, now); o.frequency.exponentialRampToValueAtTime(34, now + 0.35);
        g2.gain.setValueAtTime(0.0001, now); g2.gain.exponentialRampToValueAtTime(0.3, now + 0.015); g2.gain.exponentialRampToValueAtTime(0.0001, now + 0.4);
        o.connect(g2); g2.connect(ac.destination); o.start(now); o.stop(now + 0.42);
        var o3 = ac.createOscillator(), g3 = ac.createGain(); o3.type = 'triangle'; o3.frequency.value = 1320; g3.gain.setValueAtTime(0.0001, now); g3.gain.exponentialRampToValueAtTime(0.08, now + 0.01); g3.gain.exponentialRampToValueAtTime(0.0001, now + 0.18); o3.connect(g3); g3.connect(ac.destination); o3.start(now); o3.stop(now + 0.2);
      }
    } catch (e) { /* ignore */ }
  }
  function buildScene(s, i) {
    var c = P.cast, h = '';
    if (SCENES[s.type]) { P.stage.innerHTML = SCENES[s.type].build(s, sceneCtx()); return; }
    if (s.type === 'say' && SCENES.stage) { P.stage.innerHTML = SCENES.stage.build(s, sceneCtx()); return; }
    if (s.type === 'title') {
      h = '<div class="tu-title">' + (s.kicker ? '<span class="tu-kicker">' + esc(tpl(s.kicker, c)) + '</span><br>' : '') + '<h1>' + esc(tpl(s.title, c)) + '</h1>' + (s.sub ? '<div class="tu-sub">' + esc(tpl(s.sub, c)) + '</div>' : '') + '</div>';
    } else if (s.type === 'versus') {
      var roles = s.versus, fields = s.fields || [];
      h = '<div class="tu-versus">' + roleCard(roles[0], fields, 'L') + '<div class="tu-vs">VS</div>' + roleCard(roles[1], fields, 'R') + '</div>';
    } else if (s.type === 'bars') {
      var b = s.bars, rows = barRows(b);
      h = '<div class="tu-bars"><h3>' + esc(tpl(b.label || bare(b.field), c)) + '</h3>' + rows.map(function (r) {
        return '<div class="tu-brow' + (r.cast ? ' cast' : '') + (r.v < 0 ? ' neg' : '') + '" data-v="' + r.v + '" data-max="' + r.max + '"><span class="tu-bl">' + esc(r.label) + '</span><span class="tu-btrack"><span class="tu-bfill"></span></span><span class="tu-bv" data-field="' + esc(b.field) + '">' + fmtField(b.field, 0) + '</span></div>';
      }).join('') + '</div>';
    } else if (s.type === 'fact') {
      var f = s.fact, m = /\{([A-Z]):([a-zA-Z0-9_.]+)\}/.exec(f.big || '');
      var raw = m ? fieldVal(c[m[1]] ? c[m[1]].sym : '', m[2]) : null;
      h = '<div class="tu-fact"><div class="tu-big" data-field="' + (m ? esc(m[2]) : '') + '" data-v="' + (raw == null ? '' : raw) + '">' + (m ? fmtField(m[2], raw) : esc(tpl(f.big, c))) + '</div><div class="tu-flab">' + esc(tpl(f.label, c)) + '</div></div>';
    } else if (s.type === 'steps') {
      h = '<div class="tu-steps">' + s.steps.map(function (x, k) { return '<div class="tu-step"><span class="tu-n">' + (k + 1) + '</span><span>' + esc(tpl(x, c)) + '</span></div>'; }).join('') + '</div>';
    } else if (s.type === 'quiz') {
      var q = s.quiz, ans = tpl(q.answer, c);
      h = '<div class="tu-quiz"><h3>' + esc(tpl(q.q, c)) + '</h3><div class="tu-opts">' + q.options.map(function (o, k) {
        var txt = tpl(o, c); return '<button type="button" class="tu-opt" data-k="' + k + '" data-ok="' + (txt === ans || String(k) === String(q.answer) ? 1 : 0) + '">' + esc(txt) + '</button>';
      }).join('') + '</div><div class="tu-why" hidden>' + esc(tpl(q.why || '', c)) + '</div></div>';
    } else if (s.type === 'end') {
      var e = s.end || {}, nx = e.next && STORIES[e.next];
      h = '<div class="tu-end"><h2>' + esc(tpl(e.title || 'That’s the tour', c)) + '</h2><ul>' + (e.recap || []).map(function (x) { return '<li>' + esc(tpl(x, c)) + '</li>'; }).join('') + '</ul>' +
        '<div class="tu-acts">' + (nx ? '<button type="button" class="pri tu-next">▶ Next: ' + esc(nx.title) + '</button>' : '') +
        '<button type="button" class="tu-replay">↺ Replay</button><button type="button" class="tu-back">↩ Back to where you were</button><button type="button" class="tu-lib">☰ All tutorials</button></div></div>';
    }
    P.stage.innerHTML = h;
    if (s.type === 'quiz') {
      if (s.gate && !P.resolved[i]) P.gate = i;
      Array.prototype.forEach.call(P.stage.querySelectorAll('.tu-opt'), function (btn) {
        btn.onclick = function () {
          var ok = btn.dataset.ok === '1';
          btn.classList.add(ok ? 'right' : 'wrong');
          if (ok) { Array.prototype.forEach.call(P.stage.querySelectorAll('.tu-opt'), function (b) { b.disabled = true; if (b.dataset.ok === '1') b.classList.add('right'); }); P.stage.querySelector('.tu-why').hidden = false; resolveGate(i, true); }
        };
      });
    }
    if (s.type === 'end') {
      var nb = P.stage.querySelector('.tu-next'); if (nb) nb.onclick = function () { var id = s.end.next; markSeen(P.id, 1); stop(true); play(id); };
      P.stage.querySelector('.tu-replay').onclick = function () { seek(0); setPlaying(true); };
      P.stage.querySelector('.tu-back').onclick = function () { var hsh = P.startHash; markSeen(P.id, 1); stop(true); if (hsh && hsh !== location.hash) location.hash = hsh; };
      P.stage.querySelector('.tu-lib').onclick = function () { markSeen(P.id, 1); stop(true); openMenu(null); };
      markSeen(P.id, 1);
    }
  }
  function roleCard(role, fields, side) {
    var r = P.cast[role] || { label: role, sym: '', emoji: '🏢' };
    return '<div class="tu-card" data-side="' + side + '"><div class="tu-emoji">' + r.emoji + '</div><div class="tu-name">' + esc(r.label) + '</div><div class="tu-sym">' + esc(r.sym) + (r.sector ? ' · ' + esc(r.sector) : '') + '</div><div class="tu-rows">' +
      fields.map(function (f) {
        var v = fieldVal(r.sym, f);
        return '<div class="tu-row" data-field="' + esc(f) + '" data-v="' + (v == null ? '' : v) + '"><span class="tu-lab">' + esc(fieldLabel(f)) + '</span><span class="tu-val ' + dirClass(f, v) + '">' + fmtField(f, 0) + '</span></div>';
      }).join('') + '</div></div>';
  }
  var LABELS = { r_1w: '1 week', r_1m: '1 month', r_3m: '3 months', r_6m: '6 months', r_1y: '1 year', ytd: 'This year so far', mcap: 'Market value', from_52w_high: 'Below its 52-week high', mom_bucket: 'Momentum tier',
    'f.gross_margin': 'Gross margin', 'f.op_margin': 'Operating margin', 'f.fcf_margin': 'Free-cash-flow margin', 'f.rev_g': 'Revenue growth', 'f.eps_g': 'Profit-per-share growth', 'f.fwd_pe': 'Price / earnings ratio (forward)', 'f.pe': 'Price / earnings ratio', 'f.ev_s': 'EV / Sales',
    'f.de': 'Debt / Equity', 'f.nd_ebitda': 'Net debt / EBITDA', 'f.div_yield': 'Dividend yield', 'f.fcf_yield': 'Free-cash-flow yield', 'f.payout': 'Payout ratio', 'f.roe': 'Return on equity', 'f.f_score': 'Piotroski F-score', 'f.n_analysts': 'Analysts covering',
    'v.roic': 'Return on invested capital', 'v.roic_spread': 'ROIC minus cost of capital', 'v.implied_g': 'Growth the price implies', 'v.implied_x': 'Implied multiple', 'v.hurdle': 'Hurdle', 'v.fdep': 'Debt share of capital', 'v.debt_raised_pct': 'Debt raised (% of cap)', 'v.capex_int': 'Capex intensity', 'v.equity_assets': 'Equity / assets' };
  function fieldLabel(f) { return LABELS[f] || bare(f).replace(/_/g, ' '); }
  function barRows(b) {
    var out = [], c = P.cast;
    if (Array.isArray(b.of)) {
      b.of.forEach(function (role) { var r = c[role]; if (!r) return; var v = fieldVal(r.sym, b.field); if (v != null) out.push({ label: r.label, v: +v, cast: true }); });
    } else if (b.of && b.of.top) {
      var rows = liveRows() || Object.keys((CAST && CAST.rows) || {}).map(function (k) { return CAST.rows[k]; });
      var castSyms = {}; Object.keys(c).forEach(function (k) { castSyms[c[k].sym] = true; });
      rows.filter(function (r) { return (!b.of.region || r.region === b.of.region) && (!b.of.sector || r.sector === b.of.sector) && r[b.field] != null && (!b.of.minMcap || (r.mcap || 0) >= b.of.minMcap); })
        .sort(function (x, y) { return (y[b.field] || 0) - (x[b.field] || 0); }).slice(0, b.of.top)
        .forEach(function (r) { out.push({ label: r.name || r.symbol, v: +r[b.field], cast: !!castSyms[r.symbol] }); });
    }
    var max = out.reduce(function (m, r) { return Math.max(m, Math.abs(r.v)); }, 0) || 1;
    out.forEach(function (r) { r.max = max; });
    return out;
  }

  /* ---- update: everything that moves is a function of p ---- */
  function update(s, i, p) {
    // caption words (scene mode)
    if (P.root.dataset.mode === 'scene') {
      var ws = P.capText.children, n = ws.length, shown = p * n / 0.5;
      for (var k = 0; k < n; k++) { var q = clamp(shown - k, 0, 1); ws[k].style.opacity = q; ws[k].style.transform = 'translateY(' + ((1 - easeOut(q)) * 10) + 'px)'; }
    }
    var st = P.stage;
    if (SCENES[s.type]) { SCENES[s.type].update(s, sceneCtx(), p, P.t); }
    else if (s.type === 'say' && SCENES.stage) { SCENES.stage.update(s, sceneCtx(), p, P.t); }
    else if (s.type === 'title') {
      var h1 = st.querySelector('h1'), sub = st.querySelector('.tu-sub'), e1 = spring(Math.min(1, p / 0.45));
      if (h1) { h1.style.opacity = clamp(p / 0.2, 0, 1); h1.style.transform = 'translateY(' + ((1 - e1) * 30) + 'px) scale(' + (0.92 + 0.08 * e1) + ')'; }
      if (sub) { var e2 = easeOut(clamp((p - 0.25) / 0.4, 0, 1)); sub.style.opacity = e2; sub.style.transform = 'translateY(' + ((1 - e2) * 16) + 'px)'; }
    } else if (s.type === 'versus') {
      var cards = st.querySelectorAll('.tu-card'), vs = st.querySelector('.tu-vs');
      for (var c1 = 0; c1 < cards.length; c1++) { var e = easeOut(clamp((p - 0.05 * c1) / 0.3, 0, 1)); cards[c1].style.opacity = e; cards[c1].style.transform = 'translateX(' + ((1 - e) * (c1 ? 60 : -60)) + 'px)'; }
      if (vs) { var ev = spring(clamp((p - 0.2) / 0.35, 0, 1)); vs.style.opacity = clamp((p - 0.2) / 0.1, 0, 1); vs.style.transform = 'scale(' + (0.6 + 0.4 * ev) + ') rotate(' + ((1 - ev) * -12) + 'deg)'; }
      var rows = st.querySelectorAll('.tu-row');
      for (var r1 = 0; r1 < rows.length; r1++) {
        var row = rows[r1], f = row.dataset.field, v = row.dataset.v === '' ? null : +row.dataset.v;
        row.querySelector('.tu-val').textContent = fmtAt(f, v, clamp((p - 0.25) / 0.45, 0, 1));
      }
      if (p > 0.78) {
        (s.fields || []).forEach(function (f) {
          var a = fieldVal(P.cast[s.versus[0]].sym, f), b = fieldVal(P.cast[s.versus[1]].sym, f), w = better(f, a, b);
          var L = cards[0] && cards[0].querySelector('.tu-row[data-field="' + f + '"]'), R = cards[1] && cards[1].querySelector('.tu-row[data-field="' + f + '"]');
          if (L) { L.classList.toggle('win', w === 1); L.classList.toggle('lose', w === -1); }
          if (R) { R.classList.toggle('win', w === -1); R.classList.toggle('lose', w === 1); }
        });
      } else { for (var r2 = 0; r2 < rows.length; r2++) rows[r2].classList.remove('win', 'lose'); }
    } else if (s.type === 'bars') {
      var brows = st.querySelectorAll('.tu-brow');
      for (var b1 = 0; b1 < brows.length; b1++) {
        var br = brows[b1], bv = +br.dataset.v, bm = +br.dataset.max, pe = easeOut(clamp((p - 0.08 - b1 * 0.05) / 0.5, 0, 1));
        br.querySelector('.tu-bfill').style.transform = 'scaleX(' + (Math.abs(bv) / bm * pe).toFixed(4) + ')';
        br.querySelector('.tu-bv').textContent = fmtAt(br.querySelector('.tu-bv').dataset.field, bv, pe);
        br.style.opacity = clamp((p - b1 * 0.04) / 0.15, 0, 1);
      }
    } else if (s.type === 'fact') {
      var big = st.querySelector('.tu-big'), v2 = big.dataset.v === '' ? null : +big.dataset.v, e3 = spring(Math.min(1, p / 0.5));
      if (big.dataset.field && v2 != null) big.textContent = fmtAt(big.dataset.field, v2, clamp(p / 0.55, 0, 1));
      big.style.transform = 'scale(' + (0.7 + 0.3 * e3) + ')'; big.style.opacity = clamp(p / 0.15, 0, 1);
      var lab = st.querySelector('.tu-flab'); if (lab) { lab.style.opacity = clamp((p - 0.3) / 0.3, 0, 1); }
    } else if (s.type === 'steps') {
      var items = st.querySelectorAll('.tu-step'), nn = items.length;
      for (var s1 = 0; s1 < nn; s1++) { var q1 = easeOut(clamp((p - s1 * 0.12) / 0.25, 0, 1)); items[s1].style.opacity = q1; items[s1].style.transform = 'translateX(' + ((1 - q1) * 40) + 'px)'; items[s1].classList.toggle('done', p > (s1 + 1) / (nn + 0.6)); }
    } else if (s.type === 'spot' || s.type === 'try') {
      positionSpot();
      if (s.type === 'spot' && s.click && P.target) ghostClick(i, p);
    }
    if (s.type === 'try' && P.resolved[i] && !P.callout.querySelector('.tc-ok')) P.callout.querySelector('.tc-text').insertAdjacentHTML('beforeend', '<div class="tc-ok">✓ Nice.</div>');
  }
  function cinematicChrome(s, i, t) {
    var cc = P.root.querySelector('.tutor-chapcard'), wipe = P.root.querySelector('.tutor-wipe'), hud = P.root.querySelector('.tutor-hud'), prog = P.root.querySelector('.tutor-prog');
    if (prog) prog.style.transform = 'scaleX(' + (t / Math.max(0.001, P.tl.total)).toFixed(4) + ')';
    var ch = (P.story.chapters || [])[s.ci] || {}, first = i === 0 || P.tl.steps[i - 1].ci !== s.ci, tc = t - s.t0;
    if (hud) { var hs = hud.querySelector('.hud-story'), hc = hud.querySelector('.hud-chap'); if (hs) hs.textContent = P.story.short || P.story.title; if (hc) hc.textContent = (s.ci ? 'MOVE ' + s.ci + '/' + Math.max(1, (P.story.chapters || []).length - 2) + ' — ' : '') + (ch.title || '').replace(/^\d+\s*·\s*/, ''); }
    var cine = P.root.dataset.cine === '1' && P.root.dataset.mode === 'scene';
    if (cc) {
      var show = cine && first && s.ci > 0 && tc < 2.0, k = clamp(tc / 0.45, 0, 1), out = clamp((tc - 1.5) / 0.4, 0, 1);
      cc.style.display = show ? '' : 'none';
      if (show) { cc.querySelector('.cc-num').textContent = s.type === 'end' ? '' : ('0' + s.ci).slice(-2); cc.querySelector('.cc-title').textContent = (ch.title || '').replace(/^\d+\s*·\s*/, '');
        cc.style.opacity = String(1 - out); cc.style.transform = 'translateX(' + ((1 - easeOut(k)) * -40 + out * 30) + 'px)'; cc.querySelector('.cc-bar').style.transform = 'scaleX(' + easeOut(k) + ')'; }
    }
    if (wipe) { var wp = cine && first && tc < 0.6 ? tc / 0.6 : -1; wipe.style.display = wp >= 0 ? '' : 'none'; if (wp >= 0) wipe.style.transform = 'translateX(' + (-130 + 260 * easeInOut(wp)) + '%) skewX(-18deg)'; }
  }
  function positionSpot() {
    var el = P.target, vw = window.innerWidth, vh = window.innerHeight;
    if (!el) { P.maskPath.setAttribute('d', 'M0 0H' + vw + 'V' + vh + 'H0Z'); P.ring.style.display = 'none'; var rt = P.root.querySelector('.tutor-ret'); if (rt) rt.style.display = 'none'; placeCallout({ left: vw / 2 - 200, top: vh * 0.35, width: 400, height: 0, bottom: vh * 0.35 }, vw, vh); return; }
    var r = el.getBoundingClientRect(), pad = 8;
    var x = clamp(r.left - pad, 0, vw), y = clamp(r.top - pad, 0, vh), x2 = clamp(r.right + pad, 0, vw), y2 = clamp(r.bottom + pad, 0, vh), w = Math.max(0, x2 - x), h = Math.max(0, y2 - y), rr = 10;
    P.maskPath.setAttribute('d', 'M0 0H' + vw + 'V' + vh + 'H0Z M' + (x + rr) + ' ' + y + 'h' + (w - 2 * rr) + 'a' + rr + ' ' + rr + ' 0 0 1 ' + rr + ' ' + rr + 'v' + (h - 2 * rr) + 'a' + rr + ' ' + rr + ' 0 0 1 -' + rr + ' ' + rr + 'h-' + (w - 2 * rr) + 'a' + rr + ' ' + rr + ' 0 0 1 -' + rr + ' -' + rr + 'v-' + (h - 2 * rr) + 'a' + rr + ' ' + rr + ' 0 0 1 ' + rr + ' -' + rr + 'z');
    P.ring.style.display = ''; P.ring.style.left = x + 'px'; P.ring.style.top = y + 'px'; P.ring.style.width = w + 'px'; P.ring.style.height = h + 'px';
    var ret = P.root.querySelector('.tutor-ret'); if (ret) { var st0 = P.tl.steps[P.idx], tc = P.t - (st0 ? st0.t0 : 0), e = easeOut(clamp(tc / 0.5, 0, 1)); ret.style.display = ''; ret.style.left = (x - 10) + 'px'; ret.style.top = (y - 10) + 'px'; ret.style.width = (w + 20) + 'px'; ret.style.height = (h + 20) + 'px'; ret.style.transform = 'scale(' + (1 + (1 - e) * 0.6) + ') rotate(' + ((1 - e) * 45) + 'deg)'; ret.style.opacity = String(e); }
    placeCallout({ left: x, top: y, width: w, height: h, bottom: y2, right: x2 }, vw, vh);
  }
  function placeCallout(r, vw, vh) {
    var co = P.callout, cw = Math.min(460, vw - 24), ch = co.offsetHeight || 120, gap = 16;
    var below = r.bottom + gap + ch < vh - 70 || r.top - gap - ch < 10;
    var top = below ? r.bottom + gap : r.top - gap - ch;
    var cx = r.left + r.width / 2, left = clamp(cx - cw * 0.3, 12, vw - cw - 12);
    co.classList.toggle('above', !below);
    co.style.left = left + 'px'; co.style.top = clamp(top, 10, vh - ch - 70) + 'px'; co.style.width = cw + 'px';
    co.style.setProperty('--tu-arrow-x', clamp(cx - left - 7, 14, cw - 28) + 'px');
  }
  function ghostClick(i, p) {
    var r = P.target.getBoundingClientRect(), tx = r.left + r.width / 2, ty = r.top + r.height / 2;
    var from = P.cursorFrom || { x: window.innerWidth * 0.6, y: window.innerHeight * 0.75 };
    if (p < 0.12) { P.cursor.style.opacity = '0'; return; }
    var q = easeInOut(clamp((p - 0.12) / 0.4, 0, 1)), x = from.x + (tx - from.x) * q, y = from.y + (ty - from.y) * q;
    var press = p > 0.55 && p < 0.7 ? 0.7 : 1;
    P.cursor.style.opacity = p > 0.9 ? String(clamp((1 - p) / 0.1, 0, 1)) : '1';
    P.cursor.style.transform = 'translate(' + x + 'px,' + y + 'px) scale(' + press + ')';
    if (p >= 0.58 && !P.fired[i]) { P.fired[i] = true; P.cursorFrom = { x: tx, y: ty }; if (!P.target.classList.contains('active-btn')) { try { P.target.click(); } catch (e) { /* ignore */ } } }
  }
  function resolveGate(i, ok) {
    if (!P) return;
    P.resolved[i] = true;
    if (P.gate === i) P.gate = -1;
    window.removeEventListener('click', onTryClick, true);
    var s = P.tl.steps[i];
    if (s && s.type === 'try') { P.t = Math.max(P.t, s.t1 - 1.6); if (ok) P.callout.querySelector('.tc-text').insertAdjacentHTML('beforeend', '<div class="tc-ok">✓ Nice.</div>'); }
    if (s && s.type === 'quiz') P.t = Math.max(P.t, s.t1 - 4.5);
    if (!P.playing) setPlaying(true);
  }
  function onTryClick(e) {
    if (!P || P.gate < 0) return;
    var s = P.tl.steps[P.gate]; if (!s || s.type !== 'try') return;
    var sels = Array.isArray(s.try.target) ? s.try.target : [s.try.target];
    for (var k = 0; k < sels.length; k++) { try { if (e.target.closest && e.target.closest(sels[k])) { resolveGate(P.gate, true); return; } } catch (err) { /* bad selector */ } }
  }

  /* ---- controls ---- */
  function wireControls() {
    var r = P.root;
    r.querySelector('.tb-play').onclick = function () { if (P.t >= P.tl.total - 0.01) seek(0); setPlaying(!P.playing); };
    r.querySelector('.tb-prev').onclick = function () { var i = Math.max(0, P.idx - 1); seek(P.tl.steps[i].t0); };
    r.querySelector('.tb-next').onclick = function () { var i = Math.min(P.tl.steps.length - 1, P.idx + 1); seek(P.tl.steps[i].t0); };
    r.querySelector('.tb-x').onclick = function () { stop(); };
    r.querySelector('.tb-seek').oninput = function (e) { seek(+e.target.value / 10); };
    r.querySelector('.tb-cc').onclick = function (e) { prefs.cc = !prefs.cc; e.target.classList.toggle('on', prefs.cc); P.cap.classList.toggle('on', prefs.cc); saveJSON(PREF_KEY, prefs); };
    r.querySelector('.tb-voice').onclick = function (e) { prefs.sound = !prefs.sound; e.target.classList.toggle('on', prefs.sound); e.target.textContent = prefs.sound ? '🔊' : '🔇'; saveJSON(PREF_KEY, prefs); if (P.audio) P.audio.muted = !prefs.sound; if (prefs.sound) { if (P.playing) musicStart(); if (!P.audio) { var s = P.tl && P.tl.steps[P.idx]; if (s) speak(tpl(s.say, P.cast)); } } else { speakStop(); musicStop(); } };
    r.querySelector('.tb-speed').onclick = function (e) { var seq = [1, 1.25, 1.5, 0.75]; P.speed = seq[(seq.indexOf(P.speed) + 1) % seq.length]; prefs.speed = P.speed; e.target.textContent = P.speed + '×'; saveJSON(PREF_KEY, prefs); if (P.audio) P.audio.playbackRate = P.speed; };
    r.addEventListener('wheel', function (e) { if (P.root.dataset.mode === 'scene') e.preventDefault(); }, { passive: false });
    window.addEventListener('keydown', onKey, true);
    window.addEventListener('resize', onResize);
  }
  function onKey(e) {
    if (!P) return;
    var tag = (e.target && e.target.tagName) || '';
    if (/INPUT|TEXTAREA|SELECT/.test(tag) && e.key !== 'Escape') return;
    if (e.key === 'Escape') { e.preventDefault(); stop(); }
    else if (e.key === ' ' || e.key === 'k') { e.preventDefault(); P.root.querySelector('.tb-play').click(); }
    else if (e.key === 'ArrowRight') { e.preventDefault(); P.root.querySelector('.tb-next').click(); }
    else if (e.key === 'ArrowLeft') { e.preventDefault(); P.root.querySelector('.tb-prev').click(); }
  }
  function onResize() { if (P && P.target) positionSpot(); }
  function drawChapters() {
    P.chap.innerHTML = (P.story.chapters || []).map(function (ch, ci) { return '<button type="button" class="tch" data-ci="' + ci + '">' + esc(ch.title || ('Part ' + (ci + 1))) + '</button>'; }).join('') + '<span class="tch-title">' + esc(P.story.title) + '</span>';
    Array.prototype.forEach.call(P.chap.querySelectorAll('.tch'), function (b) {
      b.onclick = function () { var ci = +b.dataset.ci; for (var k = 0; k < P.tl.steps.length; k++) if (P.tl.steps[k].ci === ci) { seek(P.tl.steps[k].t0); if (!P.playing) setPlaying(true); break; } };
    });
  }

  /* ---- voice (browser speech; free, offline) ---- */
  var VOICE = null;
  function pickVoice() {
    if (VOICE || !window.speechSynthesis) return VOICE;
    var vs = speechSynthesis.getVoices() || [], prefer = ['Samantha', 'Karen', 'Daniel', 'Moira', 'Google US English', 'Microsoft Aria Online (Natural) - English (United States)', 'Alex'];
    for (var i = 0; i < prefer.length; i++) { var v = vs.filter(function (x) { return x.name === prefer[i]; })[0]; if (v) return (VOICE = v); }
    return (VOICE = vs.filter(function (x) { return /^en/.test(x.lang); })[0] || null);
  }
  function speak(text) {
    if (!window.speechSynthesis || !text) return;
    try { speechSynthesis.cancel(); var u = new SpeechSynthesisUtterance(text.replace(/[×]/g, ' times ').replace(/\s[—–]\s/g, ', ')); var v = pickVoice(); if (v) u.voice = v; u.rate = Math.min(1.3, 0.98 * (P ? P.speed : 1)); u.pitch = 1; speechSynthesis.speak(u); } catch (e) { /* ignore */ }
  }
  function speakStop() { try { if (window.speechSynthesis) speechSynthesis.cancel(); } catch (e) { /* ignore */ } }

  /* ---- seen / progress ---- */
  function seen() { return loadJSON(SEEN_KEY, {}); }
  function markSeen(id, frac) {
    var s = seen(), prev = s[id] || {}; var done = prev.done || frac >= 0.8;
    s[id] = { done: done, frac: Math.max(prev.frac || 0, +frac || 0), t: new Date().toISOString().slice(0, 10) }; saveJSON(SEEN_KEY, s);
  }

  /* ------------------------------------------------------- entry points */
  function storiesFor(tab, face) {
    return ORDER.map(function (id) { return STORIES[id]; }).filter(function (s) { var w = s.where || {}; return w.tab === tab || (tab === 'company' && s.group === 'company') || (tab === 'macro' && s.group === 'macro'); })
      .sort(function (a, b) { var af = (a.where || {}).face === face ? 0 : 1, bf = (b.where || {}).face === face ? 0 : 1; return (a.flagship ? -1 : 0) - (b.flagship ? -1 : 0) || af - bf; });
  }
  var MENU = null;
  function openMenu(anchor) {
    closeMenu();
    var tab = currentTab(), face = currentFace(), here = storiesFor(tab, face), sn = seen();
    var groups = { cockpit: 'Trading Cockpit', company: 'Company view', macro: 'Macro', bonds: 'Bonds & Credit', nation: 'Nation Tracker' };
    var html = '';
    function item(s) { return '<button type="button" data-id="' + esc(s.id) + '"><span>' + (sn[s.id] && sn[s.id].done ? '<span class="tm-ok">✓</span> ' : '▶ ') + esc(s.title) + '</span><span class="tm-min">' + (s.minutes || '~2') + ' min</span></button>'; }
    if (here.length) html += '<h5>This screen</h5>' + here.map(item).join('');
    var rest = ORDER.map(function (id) { return STORIES[id]; }).filter(function (s) { return here.indexOf(s) < 0; });
    if (rest.length) {
      html += '<h5>All tutorials</h5>';
      Object.keys(groups).forEach(function (g) { var gs = rest.filter(function (s) { return (s.group || 'cockpit') === g; }); if (gs.length) html += '<div class="tm-g"><h5>' + groups[g] + '</h5>' + gs.map(item).join('') + '</div>'; });
    }
    if (!html) html = '<div class="tm-empty">No tutorials yet.</div>';
    MENU = document.createElement('div'); MENU.className = 'tutor-menu'; MENU.innerHTML = html; document.body.appendChild(MENU);
    var r = anchor ? anchor.getBoundingClientRect() : { left: window.innerWidth / 2 - 160, bottom: 80, top: 60 };
    var w = MENU.offsetWidth; MENU.style.left = clamp(r.left, 8, window.innerWidth - w - 8) + 'px'; MENU.style.top = (r.bottom + 6) + 'px';
    Array.prototype.forEach.call(MENU.querySelectorAll('button[data-id]'), function (b) { b.onclick = function () { var id = b.dataset.id; closeMenu(); play(id); }; });
    setTimeout(function () { document.addEventListener('click', onDocClick, true); }, 0);
  }
  function onDocClick(e) { if (MENU && !MENU.contains(e.target) && e.target.id !== 'tutor-btn') closeMenu(); }
  function closeMenu() { if (MENU && MENU.parentNode) MENU.parentNode.removeChild(MENU); MENU = null; document.removeEventListener('click', onDocClick, true); }

  function installButton() {
    var guide = $('f-guide'); if (!guide || $('tutor-btn')) return;
    var b = document.createElement('button'); b.type = 'button'; b.id = 'tutor-btn'; b.textContent = '▶ Tour';
    b.setAttribute('data-tip', 'TOUR — a short animated story that explains this screen: what it measures, how to use it, how to read it. Captions always; 🔊 for a voice. Every number in the story is live.');
    b.onclick = function (e) {
      e.stopPropagation();
      var here = storiesFor(currentTab(), currentFace());
      if (here.length === 1 && ORDER.length === 1) play(here[0].id); else openMenu(b);
    };
    guide.insertAdjacentElement('afterend', b);
  }
  function installGuideCard() {
    var host = $('metric-guide'); if (!host) return;
    var mo = new MutationObserver(function () {
      if (host.style.display === 'none' || !host.firstElementChild || host.querySelector('.tutor-gc')) return;
      var here = storiesFor(currentTab(), currentFace()); if (!here.length) return;
      var s = here[0], card = document.createElement('div'); card.className = 'tutor-gc';
      card.innerHTML = '<button type="button">▶ Watch the tour · ' + (s.minutes || '~2') + ' min</button><span>' + esc(s.title) + (s.tagline ? ' — ' + esc(s.tagline) : '') + '</span>';
      card.querySelector('button').onclick = function () { play(s.id); };
      host.insertBefore(card, host.firstElementChild.nextSibling || null);
    });
    mo.observe(host, { childList: true, attributes: true, attributeFilter: ['style'] });
  }
  var TOAST = null, toastTimer = 0;
  function maybeToast() {
    if (EXPORT || P) return;
    var tab = currentTab(), here = storiesFor(tab, currentFace()); if (!here.length) return;
    var s = here[0], sn = seen(), dis = loadJSON(DISMISS_KEY, {});
    if ((sn[s.id] && sn[s.id].frac > 0) || dis.all || dis[s.id]) return;
    try { if (sessionStorage.getItem('tutor-toast:' + s.id)) return; sessionStorage.setItem('tutor-toast:' + s.id, '1'); } catch (e) { /* ignore */ }
    hideToast();
    TOAST = document.createElement('div'); TOAST.className = 'tutor-toast off';
    TOAST.innerHTML = '<span>New here? <b>▶ ' + (s.minutes || '~2') + '-min tour</b> of ' + esc((s.where && s.where.tab === 'rotation') ? 'Markets' : (s.short || s.title)) + '</span><button type="button" class="tt-play">Play</button><button type="button" class="tt-x" title="Don’t show again">✕</button>';
    TOAST.querySelector('.tt-play').onclick = function () { hideToast(); play(s.id); };
    TOAST.querySelector('.tt-x').onclick = function () { dis[s.id] = true; saveJSON(DISMISS_KEY, dis); hideToast(); };
    document.body.appendChild(TOAST); requestAnimationFrame(function () { TOAST && TOAST.classList.remove('off'); });
    toastTimer = setTimeout(hideToast, 14000);
  }
  function hideToast() { clearTimeout(toastTimer); if (TOAST) { var t = TOAST; TOAST = null; t.classList.add('off'); setTimeout(function () { t.parentNode && t.parentNode.removeChild(t); }, 400); } }
  function deepLink() {
    var m = /[?&]tour=([a-z0-9-]+)/.exec(location.search) || /[?&]tour=([a-z0-9-]+)/.exec(location.hash);
    return m ? m[1] : null;
  }
  var hashTimer = 0;
  function boot() {
    installButton(); installGuideCard();
    var dl = deepLink();
    if (dl) { setTimeout(function () { if (STORIES[dl]) play(dl, { autoplay: !EXPORT, gesture: false }); }, EXPORT ? 50 : 600); }
    else if (!EXPORT) setTimeout(maybeToast, 3200);
    window.addEventListener('hashchange', function () { clearTimeout(hashTimer); if (!EXPORT) hashTimer = setTimeout(maybeToast, 1400); });
    try { new MutationObserver(function () { if (P) theme(P.root); }).observe(document.documentElement, { attributes: true, attributeFilter: ['data-skin', 'data-theme'] }); } catch (e) { /* ignore */ }
  }

  /* ----------------------------------------------------------- export API */
  function exportReady() { if (!P) { var id = deepLink(); if (id) play(id, { autoplay: false }); } return P ? P.ready : Promise.reject(new Error('no story')); }
  function exportInfo() {
    if (!P || !P.tl) return null;
    var sig = JSON.stringify({ id: P.id, as_of: CAST && CAST.as_of, cast: Object.keys(P.cast).map(function (k) { return P.cast[k].sym; }), total: P.tl.total,
      steps: P.tl.steps.map(function (s) { return [s.type, s.t0, tpl(s.say || '', P.cast)]; }) });
    var hsh = 0; for (var c = 0; c < sig.length; c++) { hsh = (hsh * 31 + sig.charCodeAt(c)) | 0; }
    return { id: P.id, title: P.story.title, version: (hsh >>> 0).toString(16), data_as_of: (CAST && CAST.as_of) || null,
      duration: Math.round(P.tl.total * 100) / 100, fps_hint: 30, width: 1920, height: 1080,
      audio: P.story.audio ? 'tutor_audio/' + P.story.audio + '.m4a' : null,
      captions: P.tl.steps.filter(function (s) { return s.voice || s.say || (s.try && s.try.do); }).map(function (s) { return { t0: Math.round(s.t0 * 100) / 100, t1: Math.round(s.t1 * 100) / 100, text: tpl(s.voice || s.say || (s.try && s.try.do) || '', P.cast) }; }) };
  }
  function exportSeek(t) {
    if (!P || !P.tl) return Promise.reject(new Error('no story'));
    setPlaying(false); P.t = clamp(+t, 0, P.tl.total - 0.001);
    Object.keys(P.fired).forEach(function (k) { if (P.tl.steps[k].t0 >= P.t) delete P.fired[k]; });
    // fire every ghost click that lies before t so the page state matches (clicks are idempotent face/nav switches)
    var i = stepAt(P.t);
    for (var k = 0; k < i; k++) { var s = P.tl.steps[k]; if (s.type === 'spot' && s.click && !P.fired[k]) { var el = pick(s.spot); if (el && !el.classList.contains('active-btn')) { try { el.click(); } catch (e) { /* ignore */ } } P.fired[k] = true; } }
    renderAt(P.t);
    var waits = [P.routed || Promise.resolve()];
    var cur = P.tl.steps[i]; if (cur.type === 'spot' || cur.type === 'try') waits.push(waitFor(cur.type === 'try' ? cur.try.target : cur.spot, 2500));
    return Promise.all(waits).then(function () { renderAt(P.t); });
  }

  /* ----------------------------------------------------------------- API */
  window.Tutor = {
    register: function (story) { if (!story || !story.id) return; if (!STORIES[story.id]) ORDER.push(story.id); STORIES[story.id] = story; },
    list: function () { return ORDER.map(function (id) { var s = STORIES[id]; return { id: id, title: s.title, group: s.group, minutes: s.minutes, where: s.where }; }); },
    play: play, stop: function () { stop(); }, seek: seek, menu: openMenu, forTab: storiesFor,
    scene: function (name, def) { if (name && def && def.build && def.update) SCENES[name] = def; },
    onPlay: function (fn) { if (typeof fn === 'function') PLAY_HOOKS.push(fn); },
    onFrame: function (fn) { if (typeof fn === 'function') FRAME_HOOKS.push(fn); },
    exportReady: exportReady, exportInfo: exportInfo, exportSeek: exportSeek,
    _fmt: fmtField, _tpl: function (s) { return P ? tpl(s, P.cast) : s; },
    _audio: function () { var a = P && P.audio; return a ? { src: a.currentSrc.split('/').pop(), paused: a.paused, t: Math.round(a.currentTime * 10) / 10, muted: a.muted, ready: a.readyState, music: !!(P.music), sound: prefs.sound } : null; }
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot); else boot();
})();
