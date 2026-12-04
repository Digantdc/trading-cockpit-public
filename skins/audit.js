/* In-page legibility audit for skins — load with a {"jsfile": "skins/audit.js"} step of skins/shots.py
   (or paste into the console), then `await __skinSweep(['#home', '#rotation'])`.

   For every element that carries text it measures the WCAG contrast of the text against the
   background actually painted behind it (alpha layers composited, gradient fills taken at their
   weakest stop), first on Classic and then on each skin, in light and in dark. An element counts
   as a regression only if it is under the floor AND more than 0.3 worse than the same element on
   Classic — so colours that were already weak on Classic are not blamed on a skin.            */
(function () {
  /* Chrome reports color-mix() results as `color(srgb r g b / a)` with 0..1 channels — read both forms */
  const parse = c => {
    if (!c) return null;
    let m = c.match(/rgba?\(([^)]+)\)/);
    if (m) { const p = m[1].split(/[ ,\/]+/).filter(Boolean).map(Number); return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 }; }
    m = c.match(/color\(srgb\s+([^)]+)\)/);
    if (m) { const p = m[1].split(/[ \/]+/).filter(Boolean).map(Number); return { r: p[0] * 255, g: p[1] * 255, b: p[2] * 255, a: p.length > 3 ? p[3] : 1 }; }
    return null;
  };
  const lin = u => { u /= 255; return u <= 0.04045 ? u / 12.92 : Math.pow((u + 0.055) / 1.055, 2.4); };
  const lum = c => 0.2126 * lin(c.r) + 0.7152 * lin(c.g) + 0.0722 * lin(c.b);
  const over = (top, bot) => ({ r: top.r * top.a + bot.r * (1 - top.a), g: top.g * top.a + bot.g * (1 - top.a), b: top.b * top.a + bot.b * (1 - top.a), a: 1 });
  const ratio = (a, b) => { const la = lum(a), lb = lum(b); return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05); };
  function bgsOf(el) {
    const stack = []; let n = el, grad = null;
    while (n && n.nodeType === 1) {
      const cs = getComputedStyle(n), bi = cs.backgroundImage;
      if (bi && bi.indexOf('gradient') >= 0 && !grad && n.tagName !== 'HTML' && cs.webkitBackgroundClip !== 'text') {
        const stops = (bi.match(/(?:rgba?|color)\([^)]+\)/g) || []).map(parse).filter(c => c && c.a > 0.5);
        if (stops.length) grad = { stops, depth: stack.length };
      }
      const c = parse(cs.backgroundColor);
      if (c && c.a > 0) { stack.push(c); if (c.a >= 0.999) break; }
      n = n.parentElement;
    }
    const base = parse(getComputedStyle(document.documentElement).backgroundColor) || { r: 255, g: 255, b: 255, a: 1 }; base.a = 1;
    if (grad) return grad.stops.map(g => { let out = { r: g.r, g: g.g, b: g.b, a: 1 }; const u = stack.slice(0, grad.depth); while (u.length) out = over(u.pop(), out); return out; });
    const s = stack.slice(); let out = (s.length && s[s.length - 1].a >= 0.999) ? s.pop() : base;
    while (s.length) out = over(s.pop(), out);
    return [out];
  }
  function collect() {
    const els = [], seen = new Set(), w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let t;
    while ((t = w.nextNode())) {
      if (!t.nodeValue.trim()) continue;
      const el = t.parentElement; if (!el || seen.has(el)) continue;
      if (el.closest('#skin-fx,script,style')) continue;
      const r = el.getBoundingClientRect(); if (r.width < 2 || r.height < 2) continue;
      const cs = getComputedStyle(el); if (cs.visibility === 'hidden' || cs.display === 'none' || +cs.opacity === 0) continue;
      seen.add(el); els.push(el); if (els.length > 9000) break;
    }
    return els;
  }
  const measure = els => els.map(el => {
    const cs = getComputedStyle(el); const fg = parse(cs.webkitTextFillColor) || parse(cs.color);
    if (!fg || fg.a === 0) return null;
    return Math.min.apply(null, bgsOf(el).map(bg => ratio(fg.a < 1 ? over(fg, bg) : fg, bg)));
  });
  const sig = el => {
    let s = el.tagName.toLowerCase(); if (el.id) s += '#' + el.id;
    if (el.className && typeof el.className === 'string') s += '.' + el.className.trim().split(/\s+/).slice(0, 3).join('.');
    const p = el.parentElement;
    if (p) { let ps = p.tagName.toLowerCase(); if (p.className && typeof p.className === 'string') ps += '.' + p.className.trim().split(/\s+/).slice(0, 2).join('.'); s = ps + ' > ' + s; }
    return s;
  };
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
  window.__skinAudit = async function (skins, floor) {
    floor = floor || 4.5; skins = skins || SKINS;
    const root = document.documentElement, keepSkin = root.getAttribute('data-skin'), keepTheme = root.getAttribute('data-theme');
    /* a computed colour read mid-transition is neither skin's colour — freeze transitions while measuring */
    const freeze = document.createElement('style');
    freeze.textContent = '*, *::before, *::after { transition: none !important; }';
    document.head.appendChild(freeze);
    const els = collect(), agg = {}; let worse = 0;
    const set = (id, th) => { if (id === 'classic') root.removeAttribute('data-skin'); else root.setAttribute('data-skin', id); root.setAttribute('data-theme', th); };
    for (const th of ['light', 'dark']) {
      set('classic', th); const base = measure(els);
      for (const id of skins) {
        set(id, th); const m = measure(els);
        m.forEach((v, i) => {
          if (v == null || base[i] == null || !(v < floor && v < base[i] - 0.3)) return;
          worse++; const k = sig(els[i]);
          const g = agg[k] || (agg[k] = { min: 99, classic: 0, n: 0, skins: new Set(), txt: els[i].textContent.trim().slice(0, 18) });
          g.n++; g.skins.add(id + '/' + th[0].toUpperCase()); if (v < g.min) { g.min = +v.toFixed(2); g.classic = +base[i].toFixed(2); }
        });
      }
    }
    if (keepSkin) root.setAttribute('data-skin', keepSkin); else root.removeAttribute('data-skin');
    if (keepTheme) root.setAttribute('data-theme', keepTheme); else root.removeAttribute('data-theme');
    freeze.remove();
    return { where: location.hash || location.pathname, elements: els.length, worse,
      issues: Object.entries(agg).sort((a, b) => a[1].min - b[1].min).slice(0, 12).map(([k, v]) => `${v.min} (classic ${v.classic}) x${v.n} ${k} "${v.txt}" [${[...v.skins].join(' ')}]`) };
  };
  window.__skinSweep = async function (hashes, wait) {
    const out = [];
    for (const h of hashes) { location.hash = h; await new Promise(r => setTimeout(r, wait || 2600)); out.push(await window.__skinAudit()); }
    return out;
  };
  return 'audit loaded';
})();
