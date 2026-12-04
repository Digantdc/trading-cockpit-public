/* SKINS — the picker and the before-first-paint switch for skins.css (2026-09-30).

   A skin is a second axis beside light/dark: <html data-skin="…"> re-tints the app's colour
   tokens and dresses the chrome, while data-theme stays the polarity the Auto / Light / Dark
   button sets. Classic is the absence of the attribute. Nothing here reads or writes data.

   This file is loaded from <head> so the skin is on the root before the first paint. It hooks in
   from outside: no edit to app.js. After a switch it calls the app's own render() — the same
   call the theme button makes — so canvases repaint with the new palette.

   THE SWITCH. LIVE has been true since 2026-09-30, when the owner said "publish skins" after
   reviewing them on localhost. Setting it back to false is the rollback: the feature then exists
   only on localhost — on any other host this script returns before it touches the page, and
   skins.css matches nothing without data-skin on <html>. With LIVE false, `?skins=on` opts one
   browser in on the public host and `?skins=off` opts it back out.

   DAILY ROTATION (2026-10-02). A browser that has not pinned a skin wears a different one each
   day: ROTATION[days % n], the days counted at the visitor's local midnight, so one date gives
   the same skin to everyone and on all three sites. "Daily" is itself a choice in the picker;
   pinning a skin (or Classic) stops the rotation for that browser. DEFAULT is what a browser
   with no saved choice gets — 'daily' on the owner's ask; set it to 'classic' to make the
   rotation opt-in instead. No server, no job, no deploy is involved: the date decides. */
(function () {
  'use strict';
  var LIVE = true;
  var SKINS = /*@MANIFEST@*/[];
  var ROTATION = /*@ROTATION@*/[];
  var DEFAULT = 'daily';
  var KEY = 'dash-skin', MOTION_KEY = 'dash-skin-motion', OPT_KEY = 'dash-skins-preview';
  var root = document.documentElement;
  var me = document.currentScript;
  var cfg = (me && me.dataset) || {};
  var store = {
    get: function (k) { try { return localStorage.getItem(k); } catch (e) { return null; } },
    set: function (k, v) { try { localStorage.setItem(k, v); } catch (e) { /* private window */ } },
    del: function (k) { try { localStorage.removeItem(k); } catch (e) { /* private window */ } }
  };
  var qs;
  try { qs = new URLSearchParams(location.search); } catch (e) { qs = { get: function () { return null; } }; }
  if (qs.get('skins') === 'on') store.set(OPT_KEY, '1');
  if (qs.get('skins') === 'off') store.del(OPT_KEY);
  var host = location.hostname;
  var local = host === 'localhost' || host === '127.0.0.1' || host === '[::1]' || /\.localhost$/.test(host);
  if (!(LIVE || local || store.get(OPT_KEY) === '1')) return;

  var byId = {};
  SKINS.forEach(function (s) { byId[s.id] = s; });
  var known = function (id) { return !!id && (id === 'daily' || Object.prototype.hasOwnProperty.call(byId, id)); };
  /* the rotation: whole days since the epoch at the visitor's local midnight */
  function dayIndex() { var d = new Date(); return Math.floor(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) / 864e5); }
  function todays(offset) {
    var n = ROTATION.length;
    if (!n) return 'classic';
    var id = ROTATION[(((dayIndex() + (offset || 0)) % n) + n) % n];
    return known(id) ? id : 'classic';
  }
  function resolve(id) { return id === 'daily' ? todays(0) : id; }   // a choice -> the skin on the root
  function nameOf(id) { var s = byId[id]; return s ? s.name : id; }
  var reduce = window.matchMedia ? window.matchMedia('(prefers-reduced-motion: reduce)') : { matches: false };
  var darkMq = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : { matches: false };
  /* the Cockpit always writes data-theme; its sibling dashboards leave it off in Auto and let the
     OS decide, so "is it dark" has to ask both */
  function isDark() { var t = root.dataset.theme; return t ? t === 'dark' : darkMq.matches; }

  var current = store.get(KEY);              // the CHOICE: a skin id, 'classic', or 'daily'
  if (!known(current)) current = DEFAULT;
  var forced = qs.get('skin');                 // ?skin=matrix (or ?skin=daily) shows it for this visit without saving it
  if (known(forced)) current = forced;

  function paint(id) {                         // the only place the root attribute is written; takes a skin id, never 'daily'
    if (id && id !== 'classic') root.setAttribute('data-skin', id);
    else root.removeAttribute('data-skin');
  }

  /* ---- before first paint ---- */
  paint(resolve(current));
  /* LOADING (2026-10-04): the app's "Loading…" placeholder wears the skin's line and mark (skins.css) while this
     attribute is on; mount() clears it the moment the first render replaces the placeholder. CSS on what is
     already in the page — nothing is fetched, nothing waits, the page cannot load a millisecond slower. */
  if (resolve(current) !== 'classic') root.setAttribute('data-skin-loading', '');
  if (store.get(MOTION_KEY) === 'off') root.setAttribute('data-skin-motion', 'off');
  /* app.js sets data-theme at the END of its boot, so a dark-mode reader used to get a light flash
     while 1.5 MB of script parsed. Set the same value here first; app.js then sets it again. */
  if (cfg.modeKey && !root.dataset.theme) {
    var mode = store.get(cfg.modeKey) || 'auto';
    root.dataset.theme = mode === 'dark' || (mode === 'auto' && darkMq.matches) ? 'dark' : 'light';
  }

  /* ---- after the DOM is there: backdrop layer, button, picker ---- */
  var fx, btn, pop, previewT = 0, rain = null;

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  function redraw(id) {                        // what the theme button does after a switch
    if (typeof window.render === 'function') { try { window.render(); } catch (e) { /* never block a skin on a redraw */ } }
    /* anything else that paints with computed colours (a chart library, a map) can listen for this */
    try { window.dispatchEvent(new CustomEvent('dash-skin-change', { detail: { skin: id } })); } catch (e) { /* old browser */ }
  }

  function label() {
    if (!btn) return;
    var s = byId[resolve(current)] || byId.classic;
    var p = curProps();
    btn.setAttribute('data-tip', (p && p.tip ? p.tip + ' · ' : '') + TIP);
    if (current === 'daily') btn.textContent = '🗓 ' + (s.id === 'classic' ? 'Daily' : (s.short || s.name));   // short: the header never widens for a long name
    else btn.textContent = (current === 'classic' ? '🎨' : s.icon) + ' ' + (current === 'classic' ? 'Skin' : (s.short || s.name));
  }

  function marks() {
    if (!pop) return;
    Array.prototype.forEach.call(pop.querySelectorAll('.sk-card'), function (c) {
      var on = c.dataset.skinId === current;
      c.setAttribute('aria-pressed', on ? 'true' : 'false');
      var tag = c.querySelector('.sk-name em');
      if (tag) tag.textContent = on ? 'on' : '';
    });
    /* the Daily card previews today's skin and names tomorrow's */
    var today = todays(0);
    Array.prototype.forEach.call(pop.querySelectorAll('.sk-card[data-skin-id="daily"] .sk-tile'), function (t) { t.setAttribute('data-skin', today); });
    var dv = pop.querySelector('.sk-card[data-skin-id="daily"] .sk-vibe');
    if (dv) dv.textContent = 'A different skin every day · today ' + nameOf(today) + ', tomorrow ' + nameOf(todays(1));
    var mo = pop.querySelector('.sk-motion');
    if (mo) mo.checked = root.getAttribute('data-skin-motion') !== 'off';
  }

  function apply(id, save) {
    if (!known(id)) return;
    current = id;
    var skin = resolve(id);
    paint(skin);
    if (save) store.set(KEY, id);              // Classic is saved by name too: an absent key means DEFAULT
    props(skin); if (save) enter(skin);
    label(); marks(); rainSync(); redraw(skin);
  }

  /* ---- midnight: a tab left open on Daily changes with the date ---- */
  var midnightT = 0;
  function rollover() {
    if (current !== 'daily') return;
    var want = todays(0), on = root.getAttribute('data-skin') || 'classic';
    if (want !== on) { paint(want); props(want); enter(want); label(); marks(); rainSync(); redraw(want); }
  }
  function armMidnight() {
    clearTimeout(midnightT);
    var d = new Date(), next = new Date(d.getFullYear(), d.getMonth(), d.getDate() + 1, 0, 0, 2);
    midnightT = setTimeout(function () { rollover(); armMidnight(); }, Math.max(1000, next - d));
  }

  /* ---- PROPS (2026-10-02): characters, symbols and small interactions a skin places around the chrome.
     Declared per skin in build_skins.py (props=…) and carried in the manifest. Never under the data, never a pixel
     of layout: search placeholders, the favicon and tab title, a fixed overlay for the cast, one-shot entrance
     effects; the badges and the cursor are CSS (skins.css). The Motion switch and reduced motion hide the cast. ---- */
  var PH = 'data-sk-ph', TIP = 'Skins — change the look of the whole cockpit. Every skin has a light and a dark side, and the button beside this one still switches between them. Only the look changes: no number, column or row is touched.';
  var baseTitle = null, favLink = null, favOrig = null, cast = null, enterT = 0, phPending = false;
  function propsOf(id) { var s = byId[id]; return (s && id !== 'classic' && s.props) || null; }
  function curProps() { return propsOf(resolve(current)); }
  function emojiIcon(g) {
    return 'data:image/svg+xml,' + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64"><text x="32" y="52" font-size="54" text-anchor="middle">' + g + '</text></svg>');
  }
  function placeholders(p) {                   // the search box shows the skin's glyph and line before anything is typed
    Array.prototype.forEach.call(document.querySelectorAll('input[type="search"]'), function (i) {
      if (!i.hasAttribute(PH)) i.setAttribute(PH, i.placeholder || '');
      var want = p ? p.glyph + ' ' + (p.search || i.getAttribute(PH)) : i.getAttribute(PH);
      if (i.placeholder !== want) i.placeholder = want;
    });
  }
  function favicon(p) {
    if (!favLink) { favLink = document.querySelector('link[rel~="icon"]'); if (favLink) favOrig = favLink.getAttribute('href'); }
    if (p) {
      if (!favLink) { favLink = el('link'); favLink.rel = 'icon'; favLink.dataset.sk = '1'; document.head.appendChild(favLink); }
      favLink.setAttribute('href', emojiIcon(p.glyph));
    } else if (favLink) {
      if (favLink.dataset.sk) { favLink.remove(); favLink = null; } else favLink.setAttribute('href', favOrig);
    }
  }
  /* public search pages (/stock/…, /markets/…: the edge composer adds <meta name="app-route">) keep their own title,
     so Google shows it plain, not with the day's skin glyph (owner 2026-10-20); the glyph favicon still applies */
  var seoPage = !!document.querySelector('meta[name="app-route"]');
  function tabTitle(p) { if (seoPage) return; if (baseTitle == null) baseTitle = document.title; document.title = p ? p.glyph + ' ' + baseTitle : baseTitle; }
  function castBuild(p) {
    if (!cast) { cast = el('div'); cast.id = 'skin-cast'; cast.setAttribute('aria-hidden', 'true'); document.body.appendChild(cast); }
    cast.textContent = '';
    if (!p || !p.cast) return;
    p.cast.forEach(function (c) {
      for (var n = 0; n < (c.n || 1); n++) {
        var sp = el('span', 'sk-c sk-c-' + c.path + ' sk-c-' + (c.tint || 'silhouette'));
        var g = el('i', c.inner ? 'sk-i-' + c.inner : null, c.glyph);
        sp.appendChild(g);
        var dur = (c.dur || 30) * (0.8 + Math.random() * 0.5);
        sp.style.setProperty('--y', (c.low ? 44 + Math.round(Math.random() * 16) : 4 + Math.round(Math.random() * 44)) + 'px');
        sp.style.setProperty('--x', (4 + Math.round(Math.random() * 90)) + 'vw');
        sp.style.setProperty('--d', (-Math.random() * dur).toFixed(1) + 's');
        sp.style.setProperty('--dur', dur.toFixed(1) + 's');
        sp.style.setProperty('--size', (c.size || 16) + 'px');
        sp.style.setProperty('--len', (50 + Math.round(Math.random() * 110)) + 'px');
        cast.appendChild(sp);
      }
    });
  }
  function enter(skin) {                       // the one-shot entrance, on a pick (never on a hover preview or page load)
    if (!skin || skin === 'classic' || root.getAttribute('data-skin-motion') === 'off' || reduce.matches) return;
    clearTimeout(enterT);
    root.removeAttribute('data-skin-enter');
    void root.offsetWidth;                     // restart the animation when the same skin is picked again
    root.setAttribute('data-skin-enter', skin);
    enterT = setTimeout(function () { root.removeAttribute('data-skin-enter'); }, 1800);
  }
  function props(skin) {
    var p = propsOf(skin);
    placeholders(p); favicon(p); tabTitle(p); castBuild(p);
  }
  function loadingWatch() {                    // off the moment the app's first render replaces its placeholder
    var done = function () { root.removeAttribute('data-skin-loading'); };
    var ld = document.querySelector('#table-wrap > .placeholder, #main > .loading');
    if (!ld || !root.hasAttribute('data-skin-loading')) { done(); return; }
    var obs = new MutationObserver(function () { if (!ld.isConnected) { obs.disconnect(); done(); } });
    obs.observe(ld.parentElement, { childList: true });
    setTimeout(function () { obs.disconnect(); done(); }, 20000);   // never an endless loader
  }

  /* ---- Matrix rain: a few dozen glyphs a tick, on a canvas behind the chrome ---- */
  function rainWanted() {
    return root.getAttribute('data-skin') === 'matrix' && isDark() &&
      root.getAttribute('data-skin-motion') !== 'off' && !reduce.matches;
  }
  function rainSync() {
    if (!fx) return;
    if (rainWanted()) { if (!rain) rain = rainStart(); }
    else if (rain) { rain(); rain = null; }
  }
  function rainStart() {
    var cv = fx.querySelector('canvas'), ctx = cv.getContext('2d');
    var cell = 16, cols = 0, w = 0, h = 0, drops = [], last = [];
    var glyphs = 'アイウエオカキクケコサシスセソタチツテトナニヌネノハヒフヘホマミムメモヤユヨラリルレロワン0123456789$¥€£%+-=<>';
    var cs = getComputedStyle(root);           // the validated backdrop colours, straight from the palette
    var head = cs.getPropertyValue('--fx-1').trim() || 'rgba(180,255,200,.45)';
    var tail = cs.getPropertyValue('--fx-2').trim() || 'rgba(0,255,102,.3)';
    function size() {
      w = cv.width = window.innerWidth; h = cv.height = window.innerHeight;
      cols = Math.ceil(w / cell); drops = []; last = [];
      for (var i = 0; i < cols; i++) { drops.push(-Math.floor(Math.random() * 60)); last.push(''); }
      ctx.font = '14px ui-monospace, "SF Mono", Menlo, Consolas, monospace';
      ctx.textBaseline = 'top';
    }
    function tick() {
      if (document.hidden) return;
      ctx.globalCompositeOperation = 'destination-out';      // fade what is there, keep the canvas clear
      ctx.fillStyle = 'rgba(0,0,0,.09)';
      ctx.fillRect(0, 0, w, h);
      ctx.globalCompositeOperation = 'source-over';
      for (var i = 0; i < cols; i++) {
        var y = drops[i] * cell, x = i * cell;
        if (y > 0 && last[i]) {                               // the glyph just left behind turns green
          ctx.clearRect(x, y - cell, cell, cell);
          ctx.fillStyle = tail; ctx.fillText(last[i], x, y - cell);
        }
        if (y >= 0) {
          last[i] = glyphs.charAt(Math.floor(Math.random() * glyphs.length));
          ctx.fillStyle = head; ctx.fillText(last[i], x, y);
        }
        drops[i]++;
        if (y > h && Math.random() > 0.965) { drops[i] = -Math.floor(Math.random() * 30); last[i] = ''; }
      }
    }
    size();
    var timer = setInterval(tick, 80);
    window.addEventListener('resize', size);
    return function stop() {
      clearInterval(timer);
      window.removeEventListener('resize', size);
      ctx.clearRect(0, 0, w, h);
    };
  }

  /* ---- the picker ---- */
  function tile(id, theme) {
    var t = el('span', 'sk-tile');
    t.setAttribute('data-skin', id);
    t.setAttribute('data-theme', theme);
    t.appendChild(el('i', 'sk-t-nav'));
    var p = el('span', 'sk-t-panel');
    [['sk-t-tx', 'sk-t-up'], ['sk-t-mu', 'sk-t-dn'], ['sk-t-tx', 'sk-t-am']].forEach(function (pair) {
      var r = el('span', 'sk-t-row');
      r.appendChild(el('i', pair[0])); r.appendChild(el('i', pair[1]));
      p.appendChild(r);
    });
    t.appendChild(p);
    return t;
  }

  function buildPop() {
    pop = el('div');
    pop.id = 'skin-pop';
    pop.hidden = true;
    pop.setAttribute('role', 'dialog');
    pop.setAttribute('aria-label', 'Skins');
    var head = el('div', 'sk-head');
    head.appendChild(el('b', null, 'Skins'));
    head.appendChild(el('span', null, 'Each skin has a light and a dark side. The Auto / Light / Dark button still picks the side. Only the look changes, never a number. Daily wears a different skin each day; pick one to keep it.'));
    pop.appendChild(head);
    var grid = el('div', 'sk-grid');
    var cards = (ROTATION.length ? [{ id: 'daily', name: 'Daily', icon: '🗓', vibe: 'A different skin every day' }] : []).concat(SKINS);
    cards.forEach(function (s) {
      var c = el('button', 'sk-card');
      c.type = 'button';
      c.dataset.skinId = s.id;
      var shown = resolve(s.id);                             // the Daily card wears today's skin
      var pair = el('span', 'sk-pair');
      pair.appendChild(tile(shown, 'light')); pair.appendChild(tile(shown, 'dark'));
      c.appendChild(pair);
      var nm = el('span', 'sk-name', s.icon + ' ' + s.name + ' ');
      nm.appendChild(el('em'));
      c.appendChild(nm);
      c.appendChild(el('span', 'sk-vibe', s.vibe));
      c.addEventListener('click', function () { clearTimeout(previewT); apply(s.id, true); });
      c.addEventListener('pointerenter', function (e) {       // hover tries a skin on; a click keeps it
        if (e.pointerType && e.pointerType !== 'mouse') return;
        clearTimeout(previewT);
        previewT = setTimeout(function () { paint(resolve(s.id)); rainSync(); }, 110);
      });
      grid.appendChild(c);
    });
    grid.addEventListener('pointerleave', function () {
      clearTimeout(previewT);
      previewT = setTimeout(function () { paint(resolve(current)); rainSync(); }, 60);
    });
    pop.appendChild(grid);
    var foot = el('div', 'sk-foot');
    var lab = el('label');
    var mo = el('input', 'sk-motion');
    mo.type = 'checkbox';
    mo.addEventListener('change', function () {
      if (mo.checked) { root.removeAttribute('data-skin-motion'); store.del(MOTION_KEY); }
      else { root.setAttribute('data-skin-motion', 'off'); store.set(MOTION_KEY, 'off'); }
      rainSync();
    });
    lab.appendChild(mo); lab.appendChild(document.createTextNode('Motion'));
    foot.appendChild(lab);
    var rnd = el('button', null, '🎲 Surprise me');
    rnd.type = 'button';
    rnd.addEventListener('click', function () {
      var others = SKINS.filter(function (s) { return s.id !== current && s.id !== 'classic'; });
      apply(others[Math.floor(Math.random() * others.length)].id, true);
    });
    foot.appendChild(rnd);
    foot.appendChild(el('span', 'sk-note', 'Hover to try one on · click to keep it'));
    pop.appendChild(foot);
    document.body.appendChild(pop);
  }

  function place() {
    var r = btn.getBoundingClientRect(), w = pop.offsetWidth;
    var left = Math.max(8, Math.min(r.right - w, window.innerWidth - w - 8));
    pop.style.left = left + 'px';
    pop.style.top = Math.round(r.bottom + 6) + 'px';
  }
  function open() {
    if (!pop) buildPop();
    marks();
    pop.hidden = false;
    btn.setAttribute('aria-expanded', 'true');
    place();
  }
  function close() {
    if (!pop || pop.hidden) return;
    clearTimeout(previewT);
    paint(resolve(current)); rainSync();
    pop.hidden = true;
    btn.setAttribute('aria-expanded', 'false');
  }

  function mount() {
    var anchor = document.querySelector(cfg.anchor || '#theme-btn');
    if (!anchor || document.getElementById('skin-btn')) return;
    fx = el('div');
    fx.id = 'skin-fx';
    fx.setAttribute('aria-hidden', 'true');
    ['fx1', 'fx2', 'fx3', 'fx4'].forEach(function (c) {
      var i = el('i', c);
      if (c === 'fx2') i.appendChild(el('b'));
      fx.appendChild(i);
    });
    fx.appendChild(el('canvas'));
    document.body.insertBefore(fx, document.body.firstChild);

    btn = el('button');
    btn.id = 'skin-btn';
    btn.type = 'button';
    btn.setAttribute('aria-haspopup', 'dialog');
    btn.setAttribute('aria-expanded', 'false');
    anchor.insertAdjacentElement('afterend', btn);
    loadingWatch();
    props(resolve(current));
    label();
    /* the app re-renders its controls (and their placeholders) on every tab: re-apply once per frame at most */
    new MutationObserver(function () {
      if (phPending) return;
      phPending = true;
      requestAnimationFrame(function () { phPending = false; placeholders(curProps()); });
    }).observe(document.body, { childList: true, subtree: true });
    btn.addEventListener('click', function (e) {
      e.stopPropagation();
      if (pop && !pop.hidden) close(); else open();
    });
    document.addEventListener('click', function (e) {
      if (pop && !pop.hidden && !pop.contains(e.target) && e.target !== btn) close();
    });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && pop && !pop.hidden) { close(); btn.focus(); }
    });
    window.addEventListener('resize', function () { if (pop && !pop.hidden) place(); });
    /* light/dark is switched by the app, not by this file — follow it */
    new MutationObserver(rainSync).observe(root, { attributes: true, attributeFilter: ['data-theme'] });
    if (reduce.addEventListener) reduce.addEventListener('change', rainSync);
    if (darkMq.addEventListener) darkMq.addEventListener('change', rainSync);
    rainSync();
    /* Daily: re-check the date when the tab comes back and at the next local midnight */
    document.addEventListener('visibilitychange', function () { if (!document.hidden) rollover(); });
    window.addEventListener('focus', rollover);
    armMidnight();
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', mount);
  else mount();
})();
