/* ABSOLUTE readability audit — is every piece of text readable in every skin and mode?

   skins/audit.js answers a narrower question ("is a skin worse than Classic?"). This one measures
   against fixed floors, Classic included, so a colour that was always weak is reported too.

   Load with a {"jsfile": "skins/readability.js"} step of skins/shots.py, then
       await __readability()            // the view on screen, all 7 looks x light/dark
   For each element that carries text — HTML or SVG — it takes
     ink         the text colour (SVG: the fill), times its own alpha and every ancestor's opacity
     background  what is painted behind it: alpha layers composited up the tree, a gradient taken
                 at its weakest stop, and for SVG text the shape drawn under it (a heat cell, a bar)
   and the WCAG contrast between the two. Floors: 4.5 for body text, 3.0 for large text (24px, or
   18.7px bold). Two tiers are counted per look:
     sev   under 3.0 (large text: under 2.2) — hard to read
     aa    under the floor — below the accessibility standard
   Text that is only punctuation or symbols (·, ▾, —) is counted separately: it is not data.
   It also counts text cut off by an ellipsis, per look, so a wider typeface cannot hide data
   without it showing up here.

   Light/dark is switched the way the app does it (data-theme, then the app's own render(), since
   some cells carry colours computed for the theme they were drawn in); the skin is switched by
   attribute. Transitions are frozen while measuring.                                        */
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
  const SKINS = (window.__SKINS || skinsInPage());
  const parse = c => {
    if (!c || c === 'none' || c === 'transparent') return null;
    let m = c.match(/rgba?\(([^)]+)\)/);
    if (m) { const p = m[1].split(/[ ,\/]+/).filter(Boolean).map(Number); return { r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1 }; }
    m = c.match(/color\(srgb\s+([^)]+)\)/);
    if (m) { const p = m[1].split(/[ \/]+/).filter(Boolean).map(Number); return { r: p[0] * 255, g: p[1] * 255, b: p[2] * 255, a: p.length > 3 ? p[3] : 1 }; }
    return null;
  };
  const lin = u => { u /= 255; return u <= 0.04045 ? u / 12.92 : Math.pow((u + 0.055) / 1.055, 2.4); };
  const lum = c => 0.2126 * lin(c.r) + 0.7152 * lin(c.g) + 0.0722 * lin(c.b);
  const over = (top, bot, a) => { a = a == null ? top.a : a; return { r: top.r * a + bot.r * (1 - a), g: top.g * a + bot.g * (1 - a), b: top.b * a + bot.b * (1 - a), a: 1 }; };
  const ratio = (a, b) => { const la = lum(a), lb = lum(b); return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05); };
  const SVGNS = 'http://www.w3.org/2000/svg';
  const inSvg = el => el.namespaceURI === SVGNS;
  const sleep = ms => new Promise(r => setTimeout(r, ms));

  const sig = el => {
    const one = e => { let s = e.tagName.toLowerCase(); if (e.id && !/\d{3,}/.test(e.id)) s += '#' + e.id; const c = e.getAttribute('class'); if (c) s += '.' + c.trim().split(/\s+/).filter(x => !/^\d|active|hidden|sorted/.test(x)).slice(0, 3).join('.'); return s; };
    const p = el.parentElement, g = p && p.parentElement;
    return (g ? one(g).slice(0, 34) + ' > ' : '') + (p ? one(p).slice(0, 40) + ' > ' : '') + one(el).slice(0, 48);
  };

  /* elements, and everything about them that does not change with the skin */
  function collect(cap) {
    const items = [], seen = new Set(), w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT); let t;
    while ((t = w.nextNode())) {
      const txt = t.nodeValue.trim(); if (!txt) continue;
      const el = t.parentElement; if (!el || seen.has(el)) continue;
      if (el.closest('#skin-fx,#skin-cast,#skin-pop,script,style,noscript,title,desc,defs')) continue;
      if (el.closest('[disabled],[aria-disabled="true"],.dim-btn')) continue;      // an inactive control is dimmed on purpose and is not data
      const r = el.getBoundingClientRect(); if (r.width < 2 || r.height < 2) continue;
      const cs = getComputedStyle(el); if (cs.visibility === 'hidden' || cs.display === 'none') continue;
      let op = 1, hidden = false;
      for (let n = el; n && n.nodeType === 1 && n !== document.documentElement; n = n.parentElement) {
        const o = +getComputedStyle(n).opacity; if (o === 0) { hidden = true; break; } if (o < 1) op *= o;
      }
      if (hidden) continue;
      seen.add(el);
      const px = parseFloat(cs.fontSize) || 12, wt = parseInt(cs.fontWeight, 10) || 400;
      const it = { el, svg: inSvg(el), op, px, large: px >= 24 || (px >= 18.66 && wt >= 700), sym: !/[0-9A-Za-zÀ-￿]/.test(txt.replace(/[ -⯿·\uD800-\uDFFF️]/g, '')), num: /\d/.test(txt), txt: txt.slice(0, 22), under: null,
        clipEl: null };
      /* the box that would cut this text off: itself or a near ancestor that hides horizontal overflow on one line */
      for (let n = el, d = 0; n && d < 3 && !it.svg; n = n.parentElement, d++) {
        const c2 = d ? getComputedStyle(n) : cs;
        if ((c2.overflowX === 'hidden' || c2.overflowX === 'clip') && (c2.textOverflow === 'ellipsis' || c2.whiteSpace === 'nowrap') && c2.display !== 'inline') { it.clipEl = n; break; }
      }
      if (it.svg) it.under = shapeUnder(el, r);
      items.push(it); if (items.length >= cap) break;
    }
    return items;
  }
  const shapeCache = new WeakMap();
  function shapeUnder(el, r) {               // the filled shape an SVG label sits on, if any
    const svg = el.ownerSVGElement; if (!svg) return null;
    let shapes = shapeCache.get(svg);
    if (!shapes) {
      const all = svg.querySelectorAll('rect,path,circle,ellipse,polygon');
      shapes = all.length > 900 ? [] : Array.prototype.map.call(all, s => ({ s, r: s.getBoundingClientRect() })).filter(o => o.r.width >= 6 && o.r.height >= 6);
      shapeCache.set(svg, shapes);
    }
    const cx = r.left + r.width / 2, cy = r.top + r.height / 2; let hit = null;
    for (const o of shapes) {
      if (cx < o.r.left || cx > o.r.right || cy < o.r.top || cy > o.r.bottom) continue;
      if (!(o.s.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING)) continue;   // drawn after the label: on top of it, not under
      /* a bounding box is exact for an upright <rect> only; an area, a line or a donut slice has a
         box far larger than its ink, so ask the geometry whether the point is really inside the fill */
      if (!(o.s.tagName === 'rect' && !o.s.getAttribute('transform'))) {
        let inside = false;
        try { const m = o.s.getScreenCTM(); inside = !!m && typeof o.s.isPointInFill === 'function' && o.s.isPointInFill(new DOMPoint(cx, cy).matrixTransform(m.inverse())); } catch (e) { inside = false; }
        if (!inside) continue;
      }
      hit = o.s;
    }
    return hit;
  }

  function measure(items) {
    const ground = parse(getComputedStyle(document.documentElement).backgroundColor) || { r: 255, g: 255, b: 255, a: 1 }; ground.a = 1;
    const cache = new Map();
    const bgAt = node => {                   // candidate opaque backgrounds visible at this node
      if (!node || node.nodeType !== 1) return [ground];
      let got = cache.get(node); if (got) return got;
      const cs = getComputedStyle(node), c = parse(cs.backgroundColor), bi = cs.backgroundImage;
      const below = node === document.documentElement ? [ground] : bgAt(node.parentElement);
      let out = below;
      if (c && c.a > 0) out = c.a >= 0.999 ? [c] : below.map(b => over(c, b));
      /* a full-cover inset shadow is a wash laid over the background and under the text (thin-data cells,
         marked rows): composite it, or the text would be measured against a fill it is not sitting on */
      const bsh = cs.boxShadow;
      if (bsh && bsh.indexOf('inset') >= 0) {
        const m = bsh.match(/((?:rgba?|color)\([^)]+\))[^,]*?\b(\d{4,})px[^,]*inset|inset[^,]*?((?:rgba?|color)\([^)]+\))[^,]*?\b(\d{4,})px/);
        const wc = m && parse(m[1] || m[3]);
        if (wc && wc.a > 0) out = out.map(b => over(wc, b));
      }
      if (bi && bi.indexOf('gradient') >= 0 && node !== document.documentElement && cs.webkitBackgroundClip !== 'text') {
        const stops = (bi.match(/(?:rgba?|color)\([^)]+\)/g) || []).map(parse).filter(Boolean);
        if (stops.length) { const solid = stops.filter(s => s.a > 0.5); if (solid.length) out = [].concat.apply([], solid.map(s => out.map(b => over(s, b)))); }
      }
      cache.set(node, out); return out;
    };
    return items.map(it => {
      const cs = getComputedStyle(it.el);
      let fg = it.svg ? parse(cs.fill) : (parse(cs.webkitTextFillColor) || parse(cs.color));
      if (!fg || fg.a === 0) return null;
      let a = fg.a * it.op; if (it.svg) a *= (parseFloat(cs.fillOpacity) || 1);
      let bgs = bgAt(it.svg ? (it.el.ownerSVGElement || it.el) : it.el);
      if (it.under) {
        const us = getComputedStyle(it.under), uf = parse(us.fill);
        if (uf) { const ua = uf.a * (parseFloat(us.fillOpacity) || 1) * (parseFloat(us.opacity) || 1); if (ua > 0.02) bgs = bgs.map(b => over(uf, b, ua)); }
      }
      if (it.svg && /stroke/.test(cs.paintOrder || '') && parseFloat(cs.strokeWidth) >= 2) {   // a halo: the glyph sits on its own stroke
        const sc = parse(cs.stroke);
        if (sc) { const sa = sc.a * (parseFloat(cs.strokeOpacity) || 1) * it.op; if (sa > 0.02) bgs = bgs.map(b => over(sc, b, sa)); }
      }
      let worst = 99;
      for (const b of bgs) { const v = ratio(a < 0.999 ? over(fg, b, a) : fg, b); if (v < worst) worst = v; }
      return worst;
    });
  }
  const clipped = items => items.map(it => !!it.clipEl && it.clipEl.scrollWidth > it.clipEl.clientWidth + 1);

  window.__readability = async function (opts) {
    opts = opts || {};
    const root = document.documentElement, keepSkin = root.getAttribute('data-skin'), keepTheme = root.getAttribute('data-theme');
    const freeze = document.createElement('style'); freeze.textContent = '*, *::before, *::after { transition: none !important; }'; document.head.appendChild(freeze);
    const set = id => { if (id === 'classic') root.removeAttribute('data-skin'); else root.setAttribute('data-skin', id); };
    const out = { view: location.pathname.replace(/\/$/, '') + location.hash + (opts.tag ? ' [' + opts.tag + ']' : ''), looks: {}, groups: {} };
    for (const th of ['light', 'dark']) {
      set('classic'); root.setAttribute('data-theme', th);
      if (typeof window.render === 'function') { try { window.render(); } catch (e) { /* audit what is there */ } }
      try { window.dispatchEvent(new CustomEvent('dash-skin-change', { detail: { skin: 'classic' } })); } catch (e) { /* no listeners */ }
      await sleep(opts.settle || 500);
      const items = collect(opts.cap || 7000);
      out.elements = Math.max(out.elements || 0, items.length);
      let base = null, baseClip = null;
      for (const id of SKINS) {
        set(id);
        const m = measure(items), cl = clipped(items), look = id + '/' + th[0].toUpperCase();
        if (id === 'classic') { base = m; baseClip = cl; }
        const L = out.looks[look] = { sev: 0, aa: 0, symSev: 0, clip: 0, clipNew: 0 };
        m.forEach((v, i) => {
          const it = items[i];
          if (cl[i]) { L.clip++; if (!baseClip[i]) { L.clipNew++; const k = 'CLIP ' + sig(it.el); const g = out.groups[k] || (out.groups[k] = { n: 0, looks: {}, txt: it.txt, px: it.px }); g.n++; g.looks[look] = 0; } }
          if (v == null) return;
          const floor = it.large ? 3 : 4.5, hard = it.large ? 2.2 : 3;
          if (v >= floor) return;
          if (it.sym) { if (v < hard) L.symSev++; return; }
          if (v < hard) L.sev++; else L.aa++;
          const k = sig(it.el);
          const g = out.groups[k] || (out.groups[k] = { n: 0, looks: {}, txt: it.txt, px: Math.round(it.px * 10) / 10, num: it.num, svg: it.svg });
          g.n++; if (!(look in g.looks) || v < g.looks[look]) g.looks[look] = Math.round(v * 100) / 100;
        });
      }
    }
    set('classic');
    if (keepSkin) root.setAttribute('data-skin', keepSkin);
    if (keepTheme) root.setAttribute('data-theme', keepTheme); else root.removeAttribute('data-theme');
    if (typeof window.render === 'function') { try { window.render(); } catch (e) { /* leave as is */ } }
    freeze.remove();
    /* keep the report small: the worst groups first */
    const rows = Object.entries(out.groups).map(([k, g]) => { const vals = Object.values(g.looks); return [k, g, vals.length ? Math.min.apply(null, vals) : 9]; })
      .sort((a, b) => a[2] - b[2]).slice(0, opts.top || 40);
    out.groups = rows.map(([k, g]) => ({ sig: k, n: g.n, px: g.px, num: g.num ? 1 : 0, svg: g.svg ? 1 : 0, txt: g.txt, looks: g.looks }));
    return out;
  };
  return 'readability loaded';
})();
