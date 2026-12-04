/* tutor_chars.js v4 — cinematic motion-graphics scenes for the Cockpit Tutorials (2026-10-09).
   Audience: adults who know markets. No cartoon faces: the narrator is SUNG JINWOO as the Shadow Monarch —
   a tall noir silhouette (long coat, glowing eyes, smoke aura, shadow soldiers behind him); each company is a
   glowing EMBLEM in its own colour; the data is the hero: a real six-month price-path race, donut gauges for
   margins, a ruled bar scale for P/E, a ranked sector board. Everything is inline SVG and a pure function of t.
   Loads after tutor.js, before tutor_stories.js; registers scene types with Tutor.scene. */
(function () {
  'use strict';
  var T = window.Tutor; if (!T || !T.scene) return;

  var TAU = Math.PI * 2, TB = 'transform-box:fill-box;';
  function clamp(x, a, b) { return x < a ? a : x > b ? b : x; }
  function easeOut(p) { p = clamp(p, 0, 1); return 1 - Math.pow(1 - p, 3); }
  function easeInOut(p) { p = clamp(p, 0, 1); return p < .5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2; }
  function spring(p) { p = clamp(p, 0, 1); return 1 - Math.cos(p * Math.PI * 2.2) * Math.exp(-5.2 * p); }
  function h01(i) { var x = Math.sin(i * 12.9898 + 78.233) * 43758.5453; return x - Math.floor(x); }
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]; }); }
  function tf(el, v) { if (el) el.style.transform = v; }
  function q(root, sel) { return root ? root.querySelector(sel) : null; }
  function qa(root, sel) { return root ? Array.prototype.slice.call(root.querySelectorAll(sel)) : []; }
  var VIOLET = '#a78bfa', TEAL = '#5eead4', INK = '#07070f';

  /* ------------------------------------------------------------------ the Monarch (300 × 760 silhouette rig) */
  function monarchSVG(id, o) {
    o = o || {}; var eye = o.eye || VIOLET, rim = o.rim || '#8b5cf6', ink = o.ink || INK;
    function rimL(d, w, op) { return '<path d="' + d + '" fill="none" stroke="' + rim + '" stroke-width="' + (w || 2) + '" opacity="' + (op || .6) + '" stroke-linecap="round"/>'; }
    return '<g class="ch monarch" data-ch="' + esc(id) + '" style="' + TB + 'transform-origin:50% 100%">' +
      '<defs><radialGradient id="ma-' + id + '" cx="50%" cy="60%" r="50%"><stop offset="0" stop-color="#6d28d9" stop-opacity=".5"/><stop offset=".55" stop-color="#3b0764" stop-opacity=".25"/><stop offset="1" stop-color="#000" stop-opacity="0"/></radialGradient>' +
      '<filter id="mg-' + id + '" x="-80%" y="-80%" width="260%" height="260%"><feGaussianBlur stdDeviation="5" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>' +
      '<ellipse class="shadow" cx="150" cy="748" rx="95" ry="12" fill="rgba(0,0,0,.55)"/>' +
      '<g class="aura"><ellipse cx="150" cy="430" rx="200" ry="340" fill="url(#ma-' + id + ')"/>' + [0, 1, 2, 3, 4, 5, 6, 7].map(function (k) { return '<ellipse class="wisp" cx="' + (60 + k * 26) + '" cy="700" rx="9" ry="22" fill="#5b21b6" opacity=".5"/>'; }).join('') + '</g>' +
      '<g class="body" style="' + TB + 'transform-origin:50% 100%">' +
        '<path d="M96 196 Q150 150 204 196 L216 430 L84 430 Z" fill="' + ink + '"/>' +
        '<g class="coat l" style="' + TB + 'transform-origin:100% 0%"><path d="M150 200 L80 236 L48 712 L150 732 Z" fill="' + ink + '"/>' + rimL('M80 236 L48 712', 1.5, .25) + '</g>' +
        '<g class="coat r" style="' + TB + 'transform-origin:0% 0%"><path d="M150 200 L220 236 L252 712 L150 732 Z" fill="' + ink + '"/>' + rimL('M220 236 L252 712', 3, .75) + '</g>' +
        '<path d="M106 706 h40 v48 h-48 z M156 706 h40 v48 h-48 z" fill="#020206"/>' +
        '<path class="collar" d="M116 186 L150 236 L184 186 L176 150 L150 170 L124 150 Z" fill="#0c0c18" stroke="' + rim + '" stroke-width="1.2" opacity=".95"/>' +
        '<g class="arm l" style="' + TB + 'transform-origin:50% 4%"><path d="M90 206 q-34 130 -20 262 h30 q4 -132 12 -262z" fill="' + ink + '"/>' + rimL('M68 300 q-6 80 2 160', 1.2, .2) + '</g>' +
        '<g class="arm r" style="' + TB + 'transform-origin:50% 4%"><path d="M210 206 q34 130 20 262 h-30 q-4 -132 -12 -262z" fill="' + ink + '"/>' + rimL('M232 300 q6 80 -2 160', 2.4, .7) + '<circle class="hand" cx="214" cy="470" r="12" fill="' + ink + '"/></g>' +
        '<g class="head" style="' + TB + 'transform-origin:50% 96%">' +
          '<path d="M106 92 q0 -60 44 -60 q44 0 44 60 q0 42 -14 66 q-12 22 -30 22 q-18 0 -30 -22 q-14 -24 -14 -66z" fill="' + ink + '"/>' +
          '<path d="M98 100 q-8 -76 52 -74 q60 2 54 70 l-14 -18 l-6 26 l-14 -32 l-10 26 l-16 -32 l-10 28 l-14 -24 q-6 12 -2 32z" fill="#0b0b16"/>' +
          rimL('M192 98 q8 42 -10 74', 2.6, .8) + rimL('M150 36 q24 2 36 22', 1.6, .5) +
          '<g class="eyes" filter="url(#mg-' + id + ')"><path d="M116 130 q15 -9 30 0 q-15 7 -30 0z" fill="' + eye + '"/><path d="M154 130 q15 -9 30 0 q-15 7 -30 0z" fill="' + eye + '"/></g>' +
        '</g>' +
      '</g></g>';
  }
  function poseM(el, t, o) {
    if (!el) return; o = o || {}; var seed = o.seed || 0;
    tf(el, (o.flip ? 'scaleX(-1) ' : '') + (o.scale ? 'scale(' + o.scale + ')' : ''));
    tf(q(el, '.body'), 'translateY(' + (Math.sin(t * 1.6 + seed) * 3) + 'px)');
    var wind = o.wind != null ? o.wind : 1;
    tf(q(el, '.coat.l'), 'rotate(' + (Math.sin(t * 1.3 + seed) * 2.2 * wind - 1.5 * wind) + 'deg)'); tf(q(el, '.coat.r'), 'rotate(' + (-Math.sin(t * 1.5 + seed + 1) * 2.6 * wind + 1.5 * wind) + 'deg)');
    var aR = o.point != null ? o.point : (o.raise ? -150 + Math.sin(t * 2) * 4 : Math.sin(t * 1.1 + seed) * 2.5), aL = -Math.sin(t * 1.1 + seed) * 2.5;
    tf(q(el, '.arm.r'), 'rotate(' + aR + 'deg)'); tf(q(el, '.arm.l'), 'rotate(' + aL + 'deg)');
    tf(q(el, '.head'), 'rotate(' + ((o.tiltHead || 0) + Math.sin(t * 0.9 + seed) * 1.2) + 'deg)');
    var talk = o.talk ? 0.35 + 0.65 * Math.abs(Math.sin(t * 9 + seed)) : 0;
    var ey = q(el, '.eyes'); if (ey) { ey.setAttribute('opacity', 0.75 + 0.25 * Math.sin(t * 2.3 + seed) + talk * 0.2); tf(ey, 'scaleY(' + (1 + talk * 0.25 + (o.intense ? 0.2 : 0)) + ')'); }
    var ai = o.aura != null ? o.aura : 0.7, au = q(el, '.aura'); if (au) { au.setAttribute('opacity', ai * (0.85 + 0.15 * Math.sin(t * 2.1 + seed))); qa(au, '.wisp').forEach(function (w, k) { var ph = (t * 0.32 + k * 0.13 + seed * 0.1) % 1; w.setAttribute('cy', 700 - ph * 520); w.setAttribute('cx', 60 + k * 26 + Math.sin(t * 1.6 + k) * 16); w.setAttribute('opacity', (1 - ph) * 0.55 * ai); w.setAttribute('ry', 22 - ph * 10); }); }
  }
  function soldiers(x, y, s, n) { var h = ''; for (var k = 0; k < (n || 3); k++) h += '<g class="who sh' + k + '" opacity="0.55" transform="translate(' + (x + k * 120) + ' ' + (y + (k % 2) * 16) + ') scale(' + s + ')">' + monarchSVG('sh' + k, { eye: '#60a5fa', rim: '#1d4ed8', ink: '#05050c' }) + '</g>'; return h; }
  function poseSoldiers(st, t, p) { [0, 1, 2].forEach(function (k) { var g = q(st, '.who.sh' + k); if (!g) return; g.setAttribute('opacity', 0.55 * (p == null ? 1 : clamp((p - 0.08 - k * 0.07) / 0.15, 0, 1))); poseM(q(g, '.ch'), t, { seed: 5 + k, aura: 0.35, wind: 0.6 }); }); }

  /* ------------------------------------------------------------------ company emblems (200 × 200) */
  function emblemSVG(id, sym, color, name) {
    var pts = [0, 1, 2, 3, 4, 5].map(function (i) { var a = -Math.PI / 2 + i * Math.PI / 3; return (100 + 70 * Math.cos(a)).toFixed(1) + ',' + (100 + 70 * Math.sin(a)).toFixed(1); }).join(' ');
    return '<g class="emb" data-emb="' + esc(id) + '" style="' + TB + 'transform-origin:50% 50%"><defs><radialGradient id="eg-' + id + '" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="' + color + '" stop-opacity=".55"/><stop offset=".6" stop-color="' + color + '" stop-opacity=".12"/><stop offset="1" stop-color="' + color + '" stop-opacity="0"/></radialGradient>' +
      '<filter id="ef-' + id + '" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="3" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter></defs>' +
      '<circle class="halo" cx="100" cy="100" r="98" fill="url(#eg-' + id + ')"/>' +
      '<circle class="ring" cx="100" cy="100" r="86" fill="none" stroke="' + color + '" stroke-width="1.5" stroke-dasharray="16 12" opacity=".75" style="' + TB + 'transform-origin:50% 50%"/>' +
      '<polygon points="' + pts + '" fill="rgba(6,6,18,.94)" stroke="' + color + '" stroke-width="3" filter="url(#ef-' + id + ')"/>' +
      '<text x="100" y="112" text-anchor="middle" font-size="36" font-weight="900" fill="#fff" style="font-family:inherit;letter-spacing:.06em">' + esc(sym) + '</text>' +
      (name ? '<text x="100" y="196" text-anchor="middle" font-size="15" font-weight="700" fill="' + color + '" style="font-family:inherit;letter-spacing:.22em;text-transform:uppercase">' + esc(name) + '</text>' : '') + '</g>';
  }
  function poseE(el, t, o) { if (!el) return; o = o || {}; tf(el, 'translateY(' + (Math.sin(t * 1.4 + (o.seed || 0)) * 6) + 'px) scale(' + (o.scale || 1) + ')'); tf(q(el, '.ring'), 'rotate(' + ((t * 18 + (o.seed || 0) * 40) % 360) + 'deg)'); var ha = q(el, '.halo'); if (ha) ha.setAttribute('opacity', 0.7 + 0.3 * Math.sin(t * 2 + (o.seed || 0))); }
  function castEmb(ctx, role, name) { var c = ctx.cast[role] || {}; return emblemSVG('e' + role, c.sym || role, c.color || VIOLET, name ? c.label : ''); }
  function colorOf(ctx, role) { var c = ctx.cast[role] || {}; return c.color || VIOLET; }

  /* ------------------------------------------------------------------ backdrop (restrained, cinematic) */
  var DEFS = '<defs><linearGradient id="tu-sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#03030a"/><stop offset=".6" stop-color="#0b0820"/><stop offset="1" stop-color="#100a2c"/></linearGradient>' +
    '<radialGradient id="tu-glow" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#7c3aed" stop-opacity=".28"/><stop offset="1" stop-color="#000" stop-opacity="0"/></radialGradient>' +
    '<radialGradient id="tu-portal" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="#c4b5fd" stop-opacity=".7"/><stop offset=".4" stop-color="#6d28d9" stop-opacity=".4"/><stop offset=".75" stop-color="#1e1b4b" stop-opacity=".2"/><stop offset="1" stop-color="#000" stop-opacity="0"/></radialGradient>' +
    '<linearGradient id="tu-ray" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity=".07"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>' +
    '<linearGradient id="tu-line" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="' + VIOLET + '" stop-opacity=".8"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>' +
    '<filter id="tu-glowf" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="4" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>' +
    '<filter id="tu-soft" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="18"/></filter></defs>';
  function backdrop(kind) {
    var h = '<g class="bd" data-kind="' + kind + '"><rect x="-200" y="-100" width="1600" height="900" fill="url(#tu-sky)"/><ellipse cx="600" cy="330" rx="620" ry="330" fill="url(#tu-glow)"/>';
    for (var b = 0; b < 10; b++) h += '<circle class="bokeh" r="' + (30 + h01(b) * 70) + '" fill="' + (b % 2 ? VIOLET : TEAL) + '" opacity=".05" filter="url(#tu-soft)"/>';
    for (var r = 0; r < 5; r++) h += '<polygon class="ray" points="' + (420 + r * 90) + ',-80 ' + (450 + r * 90) + ',-80 ' + (720 + r * 60) + ',560 ' + (600 + r * 60) + ',560" fill="url(#tu-ray)" style="' + TB + 'transform-origin:50% 0%"/>';
    if (kind === 'gate') h += '<g class="portal" style="' + TB + 'transform-origin:50% 50%"><ellipse cx="930" cy="310" rx="200" ry="240" fill="url(#tu-portal)"/><ellipse cx="930" cy="310" rx="150" ry="190" fill="none" stroke="#c4b5fd" stroke-width="2" opacity=".6"/><ellipse cx="930" cy="310" rx="118" ry="150" fill="none" stroke="#7c3aed" stroke-width="5" opacity=".45" stroke-dasharray="46 30"/></g>';
    for (var i = 0; i < 40; i++) { var w = 22 + h01(i) * 34, hh = 40 + h01(i + 40) * 170, x = i * 32 - 20; h += '<rect x="' + x + '" y="' + (476 - hh) + '" width="' + w + '" height="' + (hh + 30) + '" fill="#06061a" opacity=".85"/>'; for (var k = 0; k < 4; k++) if (h01(i * 7 + k) > 0.5) h += '<rect x="' + (x + 5 + k * 7) + '" y="' + (486 - hh + h01(i + k) * (hh - 24)) + '" width="3" height="5" fill="#94a3b8" opacity=".22"/>'; }
    h += '<rect x="-200" y="476" width="1600" height="400" fill="#04040f"/>';
    h += '<g class="grid">'; for (var g = -8; g <= 8; g++) h += '<line x1="600" y1="476" x2="' + (600 + g * 170) + '" y2="720" stroke="#8b5cf6" stroke-width="1" opacity=".12"/>';
    for (var l = 0; l < 7; l++) h += '<line class="gl" x1="-200" y1="486" x2="1400" y2="486" stroke="#8b5cf6" stroke-width="1" opacity=".1"/>'; h += '</g>';
    h += '<rect x="-200" y="474" width="1600" height="3" fill="url(#tu-line)"/>';
    if (kind === 'arena') h += '<polygon class="cone" points="40,-40 170,-40 520,476 180,476" fill="url(#tu-ray)"/><polygon class="cone" points="1030,-40 1160,-40 1020,476 680,476" fill="url(#tu-ray)"/>';
    h += '<g class="motes">'; for (var p = 0; p < 22; p++) h += '<circle r="' + (1.2 + h01(p) * 2) + '" fill="' + (p % 3 ? '#c4b5fd' : TEAL) + '"/>'; h += '</g></g>';
    return h;
  }
  function animateBackdrop(st, t) {
    var bd = q(st, '.bd'); if (!bd) return;
    qa(bd, '.gl').forEach(function (ln, i) { var ph = ((t * 0.08 + i / 7) % 1), y = 476 + Math.pow(ph, 1.8) * 250; ln.setAttribute('y1', y); ln.setAttribute('y2', y); ln.setAttribute('opacity', 0.02 + ph * 0.14); });
    qa(bd, '.motes circle').forEach(function (c, i) { var ph = (t * (0.03 + 0.04 * h01(i + 9)) + h01(i)) % 1; c.setAttribute('cx', 40 + h01(i + 3) * 1120 + Math.sin(t * 0.6 + i) * 14); c.setAttribute('cy', 560 - ph * 600); c.setAttribute('opacity', Math.sin(ph * Math.PI) * 0.7); });
    qa(bd, '.bokeh').forEach(function (c, i) { c.setAttribute('cx', 100 + h01(i + 21) * 1000 + Math.sin(t * 0.15 + i) * 40); c.setAttribute('cy', 80 + h01(i + 33) * 420 + Math.cos(t * 0.12 + i * 1.7) * 30); });
    qa(bd, '.ray').forEach(function (r, i) { tf(r, 'rotate(' + (Math.sin(t * 0.2 + i) * 3) + 'deg)'); r.setAttribute('opacity', 0.5 + 0.5 * Math.sin(t * 0.5 + i * 1.3)); });
    var po = q(bd, '.portal'); if (po) tf(po, 'rotate(' + (t * 10 % 360) + 'deg) scale(' + (1 + Math.sin(t * 1.4) * 0.025) + ')');
  }

  /* ------------------------------------------------------------------ scene helpers */
  function cam(st, p, from, to) { var g = q(st, '.cam'); if (!g) return; var e = easeInOut(p), s = from.s + (to.s - from.s) * e, fx = from.x + (to.x - from.x) * e, fy = from.y + (to.y - from.y) * e; g.setAttribute('transform', 'translate(' + (600 - fx * s) + ' ' + (330 - fy * s) + ') scale(' + s.toFixed(4) + ')'); var bd = q(st, '.bd'); if (bd) bd.setAttribute('transform', 'translate(' + ((600 - fx) * 0.25) + ' ' + ((330 - fy) * 0.25) + ') scale(' + (1 + (s - 1) * 0.35).toFixed(4) + ')'); }
  function speedLines(n) { var h = '<g class="speed" opacity="0">'; for (var i = 0; i < n; i++) { var a = i / n * TAU, r0 = 200 + ((i * 37) % 90), x = 600 + Math.cos(a) * r0, y = 330 + Math.sin(a) * r0, x2 = 600 + Math.cos(a) * 1200, y2 = 330 + Math.sin(a) * 1200; h += '<line x1="' + x + '" y1="' + y + '" x2="' + x2 + '" y2="' + y2 + '" stroke="#fff" stroke-width="' + (1 + (i % 2)) + '" stroke-linecap="round"/>'; } return h + '</g>'; }
  function whip(st, p) { var sp = q(st, '.speed'); if (sp) sp.setAttribute('opacity', clamp(1 - p / 0.08, 0, 1) * 0.5); }
  function sceneOpen(kind) { return '<svg class="tu-scene" viewBox="0 0 1200 660" preserveAspectRatio="xMidYMid slice">' + DEFS + backdrop(kind || 'stage') + '<g class="cam">'; }
  function sceneClose(extra) { return '</g>' + (extra || '') + speedLines(36) + '</svg>'; }
  function panel(x, y, w, h) { return '<rect x="' + x + '" y="' + y + '" width="' + w + '" height="' + h + '" rx="14" fill="rgba(5,5,16,.62)" stroke="rgba(167,139,250,.35)" stroke-width="1.2"/><rect x="' + x + '" y="' + y + '" width="' + w + '" height="2" fill="url(#tu-line)"/>'; }
  function title(x, y, text, size) { return '<text x="' + x + '" y="' + y + '" text-anchor="middle" font-size="' + (size || 24) + '" font-weight="800" fill="#f5f3ff" style="font-family:inherit;letter-spacing:.22em;text-transform:uppercase">' + esc(text) + '</text><rect x="' + (x - 110) + '" y="' + (y + 12) + '" width="220" height="2" fill="url(#tu-line)"/>'; }
  function small(x, y, text, color, anchor, size) { return '<text x="' + x + '" y="' + y + '" text-anchor="' + (anchor || 'middle') + '" font-size="' + (size || 14) + '" font-weight="700" fill="' + (color || '#a5b4fc') + '" style="font-family:inherit;letter-spacing:.18em;text-transform:uppercase">' + esc(text) + '</text>'; }
  function big(x, y, cls, color, size, anchor) { return '<text class="' + cls + '" x="' + x + '" y="' + y + '" text-anchor="' + (anchor || 'middle') + '" font-size="' + (size || 54) + '" font-weight="900" fill="' + (color || '#fff') + '" style="font-family:inherit;font-variant-numeric:tabular-nums;letter-spacing:-.02em" filter="url(#tu-glowf)"></text>'; }
  function roles2(s, key) { var r = (s[key] && (s[key].roles || s[key].of)) || ['A', 'B']; return r.slice(0, 2); }
  function talking(ctx, p) { return ctx.talking ? ctx.talking() : p < 0.6; }
  function num(ctx, role, field) { var v = ctx.val(role, field); return (v == null || isNaN(+v)) ? null : +v; }
  function flash(ctx, v) { ctx.flash(v); }
  function monarchAt(x, y, s, extra) { return '<g class="who hero" transform="translate(' + x + ' ' + y + ') scale(' + s + ')">' + monarchSVG('jin' + (extra || ''), {}) + '</g>'; }

  /* ------------------------------------------------------------------ stage */
  T.scene('stage', {
    build: function (s, ctx) {
      var w = (s.stage && s.stage.with) || [], h = sceneOpen('stage') + soldiers(-40, 200, 0.5) + monarchAt(70, 150, 0.62);
      w.forEach(function (r, i) { h += '<g class="who e' + r + '" transform="translate(' + (640 + i * 260) + ' 180)">' + castEmb(ctx, r, true) + '</g>'; });
      return h + sceneClose();
    },
    update: function (s, ctx, p, t) {
      var st = ctx.stage, w = (s.stage && s.stage.with) || [];
      cam(st, p, { s: 1, x: 600, y: 330 }, { s: 1.05, x: 560, y: 340 }); whip(st, p); animateBackdrop(st, t); poseSoldiers(st, t);
      poseM(q(st, '.who.hero .ch'), t, { talk: talking(ctx, p), point: w.length ? -60 : null, aura: 0.8 });
      w.forEach(function (r, i) { poseE(q(st, '.who.e' + r + ' .emb'), t, { seed: i + 1 }); });
    }
  });

  /* ------------------------------------------------------------------ system window */
  T.scene('system', {
    build: function (s, ctx) {
      var o = s.system, lines = (o.lines || []).map(function (l) { return ctx.tpl(l); });
      var h = sceneOpen('gate') + soldiers(-60, 210, 0.48) + '<g class="sys" style="' + TB + 'transform-origin:50% 50%">' +
        '<rect x="300" y="130" width="660" height="' + (140 + lines.length * 46) + '" rx="8" fill="rgba(4,8,24,.86)" stroke="' + TEAL + '" stroke-width="1.5"/>' +
        '<rect x="300" y="130" width="660" height="50" rx="8" fill="rgba(94,234,212,.1)"/><rect x="300" y="172" width="660" height="1.5" fill="' + TEAL + '" opacity=".8"/>' +
        '<rect x="312" y="140" width="6" height="30" fill="' + TEAL + '"/>' +
        '<text x="630" y="163" text-anchor="middle" font-size="22" font-weight="900" fill="#a5f3fc" style="font-family:inherit;letter-spacing:.34em">' + esc(o.title || '[ SYSTEM ]') + '</text>' +
        lines.map(function (l, i) { return '<text class="ln" x="336" y="' + (224 + i * 46) + '" font-size="23" font-weight="600" fill="#e0f2fe" style="font-family:inherit;letter-spacing:.02em"></text>'; }).join('') +
        '<text class="cursor" x="336" y="' + (224 + lines.length * 46) + '" font-size="23" fill="' + TEAL + '" style="font-family:inherit">▮</text></g>';
      h += monarchAt(20, 150, 0.64);
      ctx.stage.dataset.lines = JSON.stringify(lines);
      return h + sceneClose();
    },
    update: function (s, ctx, p, t) {
      var st = ctx.stage, lines = JSON.parse(st.dataset.lines || '[]'), total = lines.reduce(function (n, l) { return n + l.length; }, 0) || 1;
      cam(st, p, { s: 1.02, x: 600, y: 330 }, { s: 1.06, x: 620, y: 300 }); whip(st, p); animateBackdrop(st, t); poseSoldiers(st, t, p);
      var e = spring(clamp(p / 0.18, 0, 1)), sys = q(st, '.sys'); tf(sys, 'scale(' + (0.7 + 0.3 * e).toFixed(3) + ')'); if (sys) sys.setAttribute('opacity', clamp(p / 0.08, 0, 1));
      var shown = Math.floor(total * clamp((p - 0.15) / 0.6, 0, 1)), acc = 0;
      qa(st, '.ln').forEach(function (el, i) { var l = lines[i] || '', k = clamp(shown - acc, 0, l.length); el.textContent = l.slice(0, k); acc += l.length; });
      var cur = q(st, '.cursor'); if (cur) cur.setAttribute('opacity', Math.sin(t * 8) > 0 ? 1 : 0);
      if (p > 0.05 && p < 0.1) flash(ctx, (0.1 - p) / 0.05 * 0.35);
      poseM(q(st, '.who.hero .ch'), t, { talk: talking(ctx, p), aura: 0.9, intense: true });
    }
  });

  /* ------------------------------------------------------------------ intro: the Monarch before the gate; the emblems materialise */
  T.scene('intro', {
    build: function (s, ctx) {
      var rs = (s.intro && s.intro.think) || ['A', 'B'], h = sceneOpen('gate');
      h += '<g class="who e' + rs[0] + '" transform="translate(660 160)" opacity="0">' + castEmb(ctx, rs[0], true) + '</g><g class="who e' + rs[1] + '" transform="translate(960 160)" opacity="0">' + castEmb(ctx, rs[1], true) + '</g>';
      h += '<text class="vs" x="910" y="430" text-anchor="middle" font-size="64" font-weight="900" fill="#f5f3ff" opacity="0" style="font-family:inherit;letter-spacing:.3em" filter="url(#tu-glowf)">VS</text><rect class="vsl" x="760" y="446" width="300" height="2" fill="url(#tu-line)" opacity="0"/>';
      h += monarchAt(-400, 150, 0.64);
      return h + sceneClose();
    },
    update: function (s, ctx, p, t) {
      var st = ctx.stage, rs = (s.intro && s.intro.think) || ['A', 'B'];
      cam(st, p, { s: 1.06, x: 640, y: 340 }, { s: 1, x: 600, y: 330 }); whip(st, p); animateBackdrop(st, t);
      var hx = -400 + 500 * easeOut(clamp(p / 0.3, 0, 1)); q(st, '.who.hero').setAttribute('transform', 'translate(' + hx + ' 150) scale(0.64)');
      poseM(q(st, '.who.hero .ch'), t, { talk: p >= 0.3 && talking(ctx, p), point: p > 0.45 ? -62 : null, aura: p < 0.3 ? 1 : 0.7, wind: p < 0.3 ? 2.2 : 1, intense: p < 0.3 });
      rs.forEach(function (r, i) { var g = q(st, '.who.e' + r), e = spring(clamp((p - 0.34 - i * 0.12) / 0.3, 0, 1)); if (g) g.setAttribute('opacity', clamp((p - 0.34 - i * 0.12) / 0.1, 0, 1)); poseE(q(g, '.emb'), t, { seed: i + 2, scale: 0.6 + 0.4 * e }); });
      var vs = q(st, '.vs'), vl = q(st, '.vsl'); if (vs) { var ev = clamp((p - 0.64) / 0.12, 0, 1); vs.setAttribute('opacity', ev); vs.style.transformBox = 'fill-box'; vs.style.transformOrigin = '50% 50%'; vs.style.transform = 'scale(' + (0.7 + 0.3 * easeOut(ev)) + ')'; if (vl) { vl.setAttribute('opacity', ev); tf(vl, 'scaleX(' + easeOut(ev) + ')'); vl.style.transformBox = 'fill-box'; vl.style.transformOrigin = '50% 50%'; } }
      if (p > 0.64 && p < 0.7) flash(ctx, (0.7 - p) / 0.06 * 0.35);
    }
  });

  /* ------------------------------------------------------------------ race: real price paths, indexed to 100 */
  function pathOf(closes) { var out = []; for (var i = 0; i < closes.length; i++) if (closes[i] != null && !isNaN(+closes[i])) out.push(+closes[i]); return out; }
  T.scene('race', {
    build: function (s, ctx) {
      var rs = roles2(s, 'race'), h = sceneOpen('arena') + title(600, 52, ctx.tpl(s.race.label || 'Price path'), 22) + panel(150, 90, 900, 470);
      for (var g = 0; g < 5; g++) h += '<line x1="190" y1="' + (130 + g * 100) + '" x2="1010" y2="' + (130 + g * 100) + '" stroke="rgba(255,255,255,.07)" stroke-width="1"/>';
      h += '<line class="base" x1="190" y1="330" x2="1010" y2="330" stroke="rgba(255,255,255,.22)" stroke-width="1" stroke-dasharray="4 6"/>' + small(186, 322, '100', '#94a3b8', 'end', 12);
      rs.forEach(function (r, i) { var col = colorOf(ctx, r); h += '<path class="pl p' + r + '" d="" fill="none" stroke="' + col + '" stroke-width="3.5" stroke-linecap="round" stroke-linejoin="round" filter="url(#tu-glowf)"/><path class="pa p' + r + '" d="" fill="' + col + '" opacity=".12"/><circle class="hd h' + r + '" r="7" fill="#fff" stroke="' + col + '" stroke-width="3" filter="url(#tu-glowf)"/>' +
        '<g class="lb l' + r + '" opacity="0">' + big(0, 0, 'v' + r, col, 34, 'start') + '<text class="nm" x="0" y="22" font-size="13" font-weight="700" fill="#cbd5e1" style="font-family:inherit;letter-spacing:.18em;text-transform:uppercase">' + esc(ctx.cast[r] ? ctx.cast[r].label : r) + '</text></g>'; });
      h += '<g class="legend">' + rs.map(function (r, i) { return '<rect x="' + (190 + i * 190) + '" y="104" width="14" height="4" fill="' + colorOf(ctx, r) + '"/><text x="' + (212 + i * 190) + '" y="110" font-size="13" font-weight="700" fill="#e2e8f0" style="font-family:inherit;letter-spacing:.14em;text-transform:uppercase">' + esc(ctx.cast[r] ? ctx.cast[r].label : r) + '</text>'; }).join('') + '</g>';
      h += '<text class="dt" x="190" y="556" font-size="12" fill="#94a3b8" style="font-family:inherit;letter-spacing:.12em"></text><text class="dt2" x="1010" y="556" text-anchor="end" font-size="12" fill="#94a3b8" style="font-family:inherit;letter-spacing:.12em"></text>';
      h += monarchAt(1040, 250, 0.42);
      return h + sceneClose();
    },
    update: function (s, ctx, p, t) {
      var rs = roles2(s, 'race'), f = s.race.field || 'r_6m', st = ctx.stage;
      cam(st, p, { s: 1.03, x: 600, y: 340 }, { s: 1, x: 600, y: 330 }); whip(st, p); animateBackdrop(st, t);
      var series = rs.map(function (r) { var c = ctx.val(r, 'closes'); var cl = Array.isArray(c) ? pathOf(c) : []; return cl.length > 5 ? cl.map(function (v) { return v / cl[0] * 100; }) : null; });
      var lo = 90, hi = 110; series.forEach(function (sr) { if (sr) sr.forEach(function (v) { if (v < lo) lo = v; if (v > hi) hi = v; }); }); var pad = (hi - lo) * 0.12; lo -= pad; hi += pad;
      var X0 = 190, X1 = 1010, Y0 = 130, Y1 = 530, e = easeInOut(clamp((p - 0.08) / 0.6, 0, 1));
      function yOf(v) { return Y1 - (v - lo) / (hi - lo) * (Y1 - Y0); }
      var base = q(st, '.base'); if (base) { base.setAttribute('y1', yOf(100)); base.setAttribute('y2', yOf(100)); }
      var dates = (ctx.cast.__dates) || null;
      rs.forEach(function (r, i) {
        var sr = series[i], n = sr ? sr.length : 0, k = Math.max(2, Math.round(n * e)), d = '', da = '';
        if (sr) { for (var j = 0; j < k; j++) { var x = X0 + (X1 - X0) * j / (n - 1), y = yOf(sr[j]); d += (j ? 'L' : 'M') + x.toFixed(1) + ' ' + y.toFixed(1); } da = d + 'L' + (X0 + (X1 - X0) * (k - 1) / (n - 1)).toFixed(1) + ' ' + Y1 + 'L' + X0 + ' ' + Y1 + 'Z'; }
        var pl = q(st, '.pl.p' + r), pa = q(st, '.pa.p' + r), hd = q(st, '.hd.h' + r); if (pl) pl.setAttribute('d', d); if (pa) pa.setAttribute('d', da);
        if (hd && sr) { var hx = X0 + (X1 - X0) * (k - 1) / (n - 1), hy = yOf(sr[k - 1]); hd.setAttribute('cx', hx); hd.setAttribute('cy', hy); hd.setAttribute('r', 6 + Math.sin(t * 8) * 1.5); var lb = q(st, '.lb.l' + r); if (lb) { lb.setAttribute('transform', 'translate(' + (hx + 14) + ' ' + (hy + 10 + (i ? 26 : -22)) + ')'); lb.setAttribute('opacity', clamp((p - 0.2) / 0.1, 0, 1)); var vt = q(lb, '.v' + r); if (vt) vt.textContent = ctx.fmtAt('r_6m', sr[k - 1] - 100, 1); } }
      });
      var dt = q(st, '.dt'), dt2 = q(st, '.dt2'); if (dt && ctx.dates) { dt.textContent = ctx.dates[0]; dt2.textContent = ctx.dates[1]; }
      if (p > 0.68 && p < 0.74) flash(ctx, (0.74 - p) / 0.06 * 0.3);
      poseM(q(st, '.who.hero .ch'), t, { talk: talking(ctx, p), point: p < 0.7 ? -95 : -60, aura: 0.6, seed: 2 });
    }
  });

  /* ------------------------------------------------------------------ slice → donut gauges with a laser cut */
  T.scene('slice', {
    build: function (s, ctx) {
      var rs = roles2(s, 'slice'), h = sceneOpen('stage') + title(600, 52, ctx.tpl(s.slice.label || ''), 22) + panel(150, 90, 900, 470);
      rs.forEach(function (r, i) { var cx = 400 + i * 400, col = colorOf(ctx, r);
        h += '<circle cx="' + cx + '" cy="300" r="122" fill="none" stroke="rgba(255,255,255,.07)" stroke-width="26"/><circle class="arc a' + r + '" cx="' + cx + '" cy="300" r="122" fill="none" stroke="' + col + '" stroke-width="26" stroke-linecap="round" stroke-dasharray="767 767" stroke-dashoffset="767" transform="rotate(-90 ' + cx + ' 300)" filter="url(#tu-glowf)"/>' +
          '<line class="laser z' + r + '" x1="' + cx + '" y1="300" x2="' + cx + '" y2="160" stroke="#fff" stroke-width="2" opacity="0" filter="url(#tu-glowf)"/>' +
          big(cx, 318, 'v' + r, '#fff', 56) + small(cx, 352, 'of every $1', '#94a3b8', 'middle', 12) +
          '<g transform="translate(' + (cx - 40) + ' 420) scale(.4)">' + castEmb(ctx, r, false) + '</g>' + small(cx, 520, ctx.cast[r] ? ctx.cast[r].label : r, col, 'middle', 14); });
      h += monarchAt(1040, 250, 0.42);
      return h + sceneClose();
    },
    update: function (s, ctx, p, t) {
      var rs = roles2(s, 'slice'), f = s.slice.field, st = ctx.stage, vals = rs.map(function (r) { return num(ctx, r, f); });
      cam(st, p, { s: 1, x: 600, y: 330 }, { s: 1.05, x: 600, y: 310 }); whip(st, p); animateBackdrop(st, t);
      rs.forEach(function (r, i) {
        var cx = 400 + i * 400, v = clamp((vals[i] || 0) / 100, 0, 0.999), e = easeOut(clamp((p - 0.12) / 0.5, 0, 1)), arc = q(st, '.arc.a' + r);
        if (arc) arc.setAttribute('stroke-dashoffset', String(767 - 767 * v * e));
        var la = q(st, '.laser.z' + r); if (la) { var ang = -90 + 360 * v * e; la.setAttribute('transform', 'rotate(' + (ang + 90) + ' ' + cx + ' 300)'); la.setAttribute('opacity', e > 0 && e < 1 ? 0.9 : 0); }
        var vt = q(st, '.v' + r); if (vt) vt.textContent = ctx.fmtAt(f, vals[i], clamp((p - 0.12) / 0.5, 0, 1));
        qa(st, '.emb').forEach(function (em, k) { poseE(em, t, { seed: k, scale: 1 }); });
      });
      if (p > 0.62 && p < 0.68) flash(ctx, (0.68 - p) / 0.06 * 0.3);
      poseM(q(st, '.who.hero .ch'), t, { talk: talking(ctx, p), point: -80, aura: 0.6, seed: 3 });
    }
  });

  /* ------------------------------------------------------------------ tags → ruled bar scale (years of profit) */
  T.scene('tags', {
    build: function (s, ctx) {
      var rs = roles2(s, 'tags'), h = sceneOpen('stage') + title(600, 52, ctx.tpl(s.tags.label || ''), 22) + panel(150, 90, 900, 470);
      for (var g = 0; g <= 4; g++) { var y = 520 - g * 95; h += '<line x1="220" y1="' + y + '" x2="1000" y2="' + y + '" stroke="rgba(255,255,255,' + (g ? '.07' : '.25') + ')" stroke-width="1"/>' + small(206, y + 4, String(g * 10), '#94a3b8', 'end', 12); }
      h += small(228, 118, s.tags.unit || 'years of profit', '#a5b4fc', 'start', 12);
      rs.forEach(function (r, i) { var cx = 440 + i * 320, col = colorOf(ctx, r);
        h += '<rect class="bar b' + r + '" x="' + (cx - 60) + '" y="520" width="120" height="0" rx="6" fill="' + col + '" opacity=".9" filter="url(#tu-glowf)"/><rect class="barhi b' + r + '" x="' + (cx - 60) + '" y="520" width="16" height="0" fill="#fff" opacity=".25"/>' +
          big(cx, 0, 'v' + r, '#fff', 40) + '<g transform="translate(' + (cx - 30) + ' 536) scale(.3)">' + castEmb(ctx, r, false) + '</g>' + small(cx + 70, 572, ctx.cast[r] ? ctx.cast[r].label : r, col, 'middle', 13); });
      h += monarchAt(1040, 250, 0.42);
      return h + sceneClose();
    },
    update: function (s, ctx, p, t) {
      var rs = roles2(s, 'tags'), f = s.tags.field, st = ctx.stage, vals = rs.map(function (r) { return num(ctx, r, f); });
      cam(st, p, { s: 1.04, x: 600, y: 360 }, { s: 1, x: 600, y: 330 }); whip(st, p); animateBackdrop(st, t);
      rs.forEach(function (r, i) {
        var v = vals[i] == null ? 0 : Math.min(40, Math.max(0, vals[i])), e = easeOut(clamp((p - 0.12 - i * 0.08) / 0.5, 0, 1)), hgt = v / 40 * 380 * e, cx = 440 + i * 320;
        var b = q(st, '.bar.b' + r), bh = q(st, '.barhi.b' + r); if (b) { b.setAttribute('y', 520 - hgt); b.setAttribute('height', hgt); } if (bh) { bh.setAttribute('y', 520 - hgt); bh.setAttribute('height', hgt); }
        var vt = q(st, '.v' + r); if (vt) { vt.setAttribute('y', 520 - hgt - 16); vt.textContent = ctx.fmtAt(f, vals[i], e); }
        qa(st, '.emb').forEach(function (em, k) { poseE(em, t, { seed: k }); });
      });
      if (p > 0.62 && p < 0.68) flash(ctx, (0.68 - p) / 0.06 * 0.3);
      poseM(q(st, '.who.hero .ch'), t, { talk: talking(ctx, p), point: -75, aura: 0.6, seed: 4 });
    }
  });

  /* ------------------------------------------------------------------ podium → ranked sector board */
  function sectorBoard(ctx, o) {
    var rows = ctx.rows() || [], agg = {};
    rows.forEach(function (r) { if (o.region && r.region !== o.region) return; var v = r[o.field], m = r.mcap; if (v == null || !m || !r.sector) return; var a = agg[r.sector] || (agg[r.sector] = { w: 0, s: 0, n: 0 }); a.w += m; a.s += m * v; a.n++; });
    return Object.keys(agg).filter(function (k) { return agg[k].n >= 3; }).map(function (k) { return { sector: k, v: agg[k].s / agg[k].w }; }).sort(function (a, b) { return b.v - a.v; });
  }
  T.scene('podium', {
    build: function (s, ctx) {
      var o = s.podium, board = sectorBoard(ctx, o).slice(0, 11), h = sceneOpen('arena') + title(600, 52, ctx.tpl(o.label || ''), 22) + panel(150, 90, 900, 480);
      var mx = board.reduce(function (m, b) { return Math.max(m, Math.abs(b.v)); }, 0) || 1, zero = 640, SC = 300 / mx;
      h += '<line x1="' + zero + '" y1="112" x2="' + zero + '" y2="556" stroke="rgba(255,255,255,.25)" stroke-width="1"/>';
      board.forEach(function (b, i) { var y = 126 + i * 39, len = Math.min(Math.abs(b.v) * SC, b.v >= 0 ? 380 : 165), top = i < 3, col = top ? (i === 0 ? TEAL : VIOLET) : 'rgba(148,163,184,.55)';
        h += '<g class="row r' + i + '" opacity="0"><text x="400" y="' + (y + 16) + '" text-anchor="end" font-size="14" font-weight="' + (top ? 800 : 600) + '" fill="' + (top ? '#f5f3ff' : '#94a3b8') + '" style="font-family:inherit;letter-spacing:.06em">' + esc(b.sector) + '</text>' +
          (top ? '<rect x="170" y="' + (y + 2) + '" width="22" height="22" rx="5" fill="' + col + '" opacity=".9"/><text x="181" y="' + (y + 18) + '" text-anchor="middle" font-size="13" font-weight="900" fill="#0b0b16" style="font-family:inherit">' + (i + 1) + '</text>' : '') +
          '<rect class="bar" x="' + (b.v >= 0 ? zero : zero - len) + '" y="' + (y + 4) + '" width="' + len + '" height="18" rx="4" fill="' + col + '" style="' + TB + 'transform-origin:' + (b.v >= 0 ? '0% 50%' : '100% 50%') + '"' + (top ? ' filter="url(#tu-glowf)"' : '') + '/>' +
          '<text class="val" x="' + (b.v >= 0 ? zero + len + 10 : zero - len - 10) + '" y="' + (y + 18) + '" text-anchor="' + (b.v >= 0 ? 'start' : 'end') + '" font-size="15" font-weight="800" fill="' + (top ? '#fff' : '#cbd5e1') + '" style="font-family:inherit;font-variant-numeric:tabular-nums"></text></g>'; });
      ctx.stage.dataset.board = JSON.stringify(board.map(function (b) { return b.v; }));
      h += monarchAt(1040, 250, 0.42);
      return h + sceneClose();
    },
    update: function (s, ctx, p, t) {
      var o = s.podium, st = ctx.stage, vals = JSON.parse(st.dataset.board || '[]');
      cam(st, p, { s: 1, x: 600, y: 330 }, { s: 1.04, x: 600, y: 320 }); whip(st, p); animateBackdrop(st, t);
      vals.forEach(function (v, i) { var g = q(st, '.row.r' + i); if (!g) return; var e = easeOut(clamp((p - 0.06 - i * 0.045) / 0.3, 0, 1)); g.setAttribute('opacity', clamp((p - 0.06 - i * 0.045) / 0.08, 0, 1)); tf(q(g, '.bar'), 'scaleX(' + e.toFixed(3) + ')'); var vt = q(g, '.val'); if (vt) vt.textContent = ctx.fmtAt(o.field, v, e); });
      if (p > 0.6 && p < 0.66) flash(ctx, (0.66 - p) / 0.06 * 0.3);
      poseM(q(st, '.who.hero .ch'), t, { talk: talking(ctx, p), point: -95, aura: 0.6, seed: 6 });
    }
  });

  /* ------------------------------------------------------------ narrator presence in the bubbles (silhouette bust) */
  var AV = '<svg viewBox="40 20 220 300" class="tu-av" aria-hidden="true">' + monarchSVG('av', {}) + '</svg>';
  T.onPlay(function (P) { var co = P.root.querySelector('.tutor-callout .tc-av'); if (co) co.innerHTML = AV; var cap = P.root.querySelector('.tutor-cap .tc-av'); if (cap) cap.innerHTML = ''; });
  T.onFrame(function (s, p, t, P) {
    var a2 = P.root.querySelector('.tutor-callout .tc-av .ch'), mode = P.root.dataset.mode;
    if (a2 && (mode === 'spot' || mode === 'try')) poseM(a2, t, { talk: (P.talking ? P.talking() : p < 0.6) && !!(s.say || s.voice), point: -60, aura: 0.5, wind: 0.5 });
  });
})();
