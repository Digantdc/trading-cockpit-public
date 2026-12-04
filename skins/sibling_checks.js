/* In-page checks for the sibling skins (Bonds & Credit, Nation Tracker) — load with a {"jsfile": "skins/sibling_checks.js"}
   step of skins/shots.py, next to skins/audit.js. __twinCheck(): Auto (no data-theme) equals the explicit theme under the
   emulated OS scheme, per skin. __flatCheck(): every table / chart / map sits on an opaque surface in every skin x mode.
   __btnCheck(): skin button beside the theme button, header height. __layout(); __mark() then __markCheck() after a skin
   switch: were charts / maps redrawn, did a CSS-var chart path recolour in place. Read-only: it only toggles attributes. */
/* Sibling-skin checks, loaded with {"jsfile": ...} in skins/shots.py runs. */
(function () {
  /* every skin the page's skins.css defines, in generator order (classic first); window.__SKINS overrides */
  const skinsInPage = () => {
    const ids = [];
    for (const sh of document.styleSheets) {
      let rules; try { rules = sh.cssRules; } catch (e) { continue; }
      for (const r of rules) for (const m of (r.selectorText || '').matchAll(/\.sk-tile\[data-skin="([a-z0-9-]+)"\]/g)) if (!ids.includes(m[1])) ids.push(m[1]);
    }
    return ids;
  };
  const SKINS = (window.__SKINS || skinsInPage()).filter(id => id !== 'classic');
  const root = document.documentElement;
  const parse = c => { const m = c && c.match(/rgba?\(([^)]+)\)/); if (!m) return null; const p = m[1].split(/[ ,\/]+/).filter(Boolean).map(Number); return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 }; };
  const TOKENS = ['bg', 'panel', 'panel2', 'line', 'line2', 'text', 'muted', 'dim', 'accent', 'green', 'amber', 'red', 'blue',
    'violet', 'orange', 'deepred', 'cyan', 'hover', 'rowline', 'track', 'grid', 'zero', 'hl', 'tip-bg', 'shadow', 'mapbg',
    'border', 'accent-soft', 'ground', 'glass', 'on-accent', 'fx-1', 'fx-2', 'title-grad', 'skin-shadow', 'is-light', 'sans'];
  const snap = () => {
    const cs = getComputedStyle(root), o = {};
    TOKENS.forEach(t => o[t] = cs.getPropertyValue('--' + t).trim());
    o['@html-bgimg'] = cs.backgroundImage.slice(0, 80); o['@html-bgcol'] = cs.backgroundColor;
    const br = document.querySelector('.brand'); if (br) { const b = getComputedStyle(br); o['@brand'] = b.color + ' ' + b.backgroundColor + ' ' + b.webkitTextFillColor; }
    o['@after'] = getComputedStyle(document.body, '::after').content;
    const cv = document.querySelector('#skin-fx > canvas'); if (cv) o['@canvas'] = getComputedStyle(cv).display;
    return o;
  };
  /* Auto (no data-theme) under the emulated OS scheme must equal the explicit data-theme of that scheme */
  window.__twinCheck = function () {
    const keepS = root.getAttribute('data-skin'), keepT = root.getAttribute('data-theme');
    const os = matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light', bad = [];
    for (const id of SKINS) {
      root.setAttribute('data-skin', id);
      root.removeAttribute('data-theme'); const a = snap();
      root.setAttribute('data-theme', os); const b = snap();
      for (const k in a) if (a[k] !== b[k]) bad.push(`${id}/${k}: auto=${a[k]} explicit=${b[k]}`);
    }
    if (keepS) root.setAttribute('data-skin', keepS); else root.removeAttribute('data-skin');
    if (keepT) root.setAttribute('data-theme', keepT); else root.removeAttribute('data-theme');
    return { os, skins: SKINS.length, props: TOKENS.length + 5, mismatches: bad.length, first: bad.slice(0, 6) };
  };
  /* data surfaces flat and opaque: the first painted background under a table / chart / map is opaque */
  function firstBg(el) {
    for (let n = el; n && n.nodeType === 1; n = n.parentElement) {
      const c = parse(getComputedStyle(n).backgroundColor);
      if (c && c.a > 0) return { n, c };
    }
    return null;
  }
  window.__flatCheck = function () {
    const keepS = root.getAttribute('data-skin'), keepT = root.getAttribute('data-theme');
    const targets = [...document.querySelectorAll('table, svg.chart, #map, .chartbox, .rankbars')].filter(e => e.getBoundingClientRect().width > 2);
    const bad = new Set(); let n = 0;
    for (const th of ['light', 'dark']) for (const id of SKINS) {
      root.setAttribute('data-skin', id); root.setAttribute('data-theme', th);
      for (const e of targets) {
        n++;
        const f = firstBg(e);
        const tag = e.tagName.toLowerCase() + (e.className && typeof e.className === 'string' ? '.' + e.className.split(' ')[0] : '') + (e.id ? '#' + e.id : '');
        if (!f || f.c.a < 0.999 || /^(MAIN|BODY|HTML|HEADER|FOOTER)$/.test(f.n.tagName))
          bad.add(`${tag} on ${f ? f.n.tagName.toLowerCase() + '.' + (f.n.className || '') + ' a=' + f.c.a : 'nothing'} [${id}/${th}]`);
      }
    }
    if (keepS) root.setAttribute('data-skin', keepS); else root.removeAttribute('data-skin');
    if (keepT) root.setAttribute('data-theme', keepT); else root.removeAttribute('data-theme');
    return { where: location.hash, surfaces: targets.length, checks: n, translucent: bad.size, first: [...bad].slice(0, 5) };
  };
  const R = e => { if (!e) return null; const r = e.getBoundingClientRect(); return [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]; };
  window.__btnCheck = function () {
    const t = document.getElementById('themeBtn'), s = document.getElementById('skin-btn');
    const rt = R(t), rs = R(s);
    return { skin: root.getAttribute('data-skin') || 'classic', theme: rt, skinBtn: rs, sameRow: !!(rt && rs && Math.abs(rt[1] - rs[1]) < 3),
      gapPx: rt && rs ? rs[0] - (rt[0] + rt[2]) : null, header: R(document.querySelector('header')), hrow: R(document.querySelector('.hrow')),
      label: s && s.textContent, tip: s && (s.dataset.tip || '').slice(0, 30) };
  };
  window.__layout = function () {
    const th = [...document.querySelectorAll('thead th')].slice(0, 40).map(e => Math.round(e.getBoundingClientRect().width));
    return { skin: root.getAttribute('data-skin') || 'classic', header: R(document.querySelector('header')), card: R(document.querySelector('.card')),
      table: R(document.querySelector('table')), thSum: th.reduce((a, b) => a + b, 0), main: R(document.querySelector('main')),
      font: getComputedStyle(document.body).fontFamily.slice(0, 30) };
  };
  /* repaint: remember what is drawn now, then report after a skin switch */
  window.__mark = function () {
    const svg = document.querySelector('svg.chart'), cv = document.querySelector('#map canvas');
    const path = svg && [...svg.querySelectorAll('path, line, circle, rect')].find(p => (p.getAttribute('style') || '').includes('var(--'));
    window.__M = { svg, cv, path, stroke: path && getComputedStyle(path).stroke, fill: path && getComputedStyle(path).fill,
      mapbg: getComputedStyle(root).getPropertyValue('--mapbg').trim(), skin: root.getAttribute('data-skin') || 'classic' };
    return { svg: !!svg, canvas: !!cv, varPath: !!path, style: path && path.getAttribute('style'), stroke: window.__M.stroke, skin: window.__M.skin };
  };
  window.__markCheck = function () {
    const M = window.__M || {}, svg = document.querySelector('svg.chart'), cv = document.querySelector('#map canvas');
    return { from: M.skin, to: root.getAttribute('data-skin') || 'classic',
      svgRedrawn: M.svg ? !M.svg.isConnected && !!svg : null, mapReinit: M.cv ? !M.cv.isConnected && !!cv : null,
      samePathStillThere: M.path ? M.path.isConnected : null, strokeBefore: M.stroke, strokeAfter: M.path && M.path.isConnected ? getComputedStyle(M.path).stroke : null,
      mapbgNow: getComputedStyle(root).getPropertyValue('--mapbg').trim() };
  };
  return 'checks loaded';
})();
