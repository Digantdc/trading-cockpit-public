/* ⓘ GUIDE CARDS — the per-tab ⓘ Guide panel as cards instead of a wall of prose (2026-10-02).
   The Guide ran 4,300–19,000 characters per tab (Markets 6,300 at 1,600 px; Options 19,000
   with an 11,500-character method paragraph): a playbook paragraph, the tab description, a
   definition list of every column and a method essay, all at the same weight. This keeps
   every word and changes what is in the open:
     · Playbook — "★ Filter by" as chips; the reasoning as its first sentence, two bullets and
       "N more"; the "⚠ No measured edge" line the same way.
     · Columns (and any extra definition sections) — a grid of small tiles, the name and a
       one-line gist, with a filter box; a tile opens in place to the full definition.
     · Method — its first sentence, the rest as bullets behind "Full method".
   Hook-in over app.js: renderGuide() rewrites #metric-guide's innerHTML on every render;
   a MutationObserver re-folds it each time (zero app.js edits). Needs tip_cards.js first
   (shared prose helpers). Remove the script tag and css link to get the old Guide back. */
(function () {
  'use strict';
  var T = window.TipCards;
  var host = document.getElementById('metric-guide');
  if (!T || !T.gridHTML || !host) return;
  var esc = T.esc, fmt = T.fmt, cap1 = T.cap1;

  var SHOWN = 2;
  function bullets(list) { return list.map(function (x) { return T.li(x); }).join(''); }
  /* a prose paragraph → lead + two bullets + "N more" (all of it still there) */
  function foldProse(html, cls) {
    var ss = T.htmlSentences(html);
    if (ss.length < 2) return '<p class="gc-lead ' + (cls || '') + '">' + html + '</p>';
    var lead = ss[0], c = T.cutHTML(lead, 200);
    var out = '<p class="gc-lead ' + (cls || '') + '">' + (c ? T.foldable(c[0], c[1]) : lead) + '</p>';
    var shown = ss.slice(1, 1 + SHOWN), more = ss.slice(1 + SHOWN);
    if (shown.length) out += '<ul class="tcb-pts gc-pts">' + bullets(shown) + '</ul>';
    if (more.length) out += '<details class="tcb-more"><summary>' + more.length + ' more</summary>' +
      '<ul class="tcb-pts gc-pts">' + bullets(more) + '</ul></details>';
    return out;
  }
  function textOf(node) { return node ? node.textContent.replace(/\s+/g, ' ').trim() : ''; }
  function fold() {
    if (host.querySelector(':scope > .gc-done') || !host.firstElementChild) return;
    busy = true;
    try {
      // 1. playbook
      var pb = host.querySelector(':scope > .guide-pb');
      if (pb) {
        pb.querySelectorAll('.guide-pb-row').forEach(function (row) {
          var span = row.querySelector(':scope > span'); if (!span) return;
          var items = span.textContent.split(' · ').map(function (x) { return x.trim(); }).filter(Boolean);
          var warn = !!row.querySelector('.pb-lab-warn');
          span.outerHTML = '<span class="gc-chips">' + items.map(function (x) {
            return '<span class="gc-chip' + (warn ? ' gc-chip-warn' : '') + '">' + esc(x) + '</span>';
          }).join('') + '</span>';
        });
        pb.querySelectorAll(':scope > p').forEach(function (p) {
          var d = document.createElement('div'); d.className = 'gc-prose';
          d.innerHTML = foldProse(fmt(textOf(p)));
          p.replaceWith(d);
        });
      }
      // 2. the description keeps its lead + "more"; it just reads as the lead
      var desc = host.querySelector(':scope > .guide-desc');
      if (desc) desc.classList.add('gc-desc');
      // 3. definition lists → tile grids, one filter box for all of them
      var dls = [].slice.call(host.querySelectorAll(':scope > dl'));
      var n = 0;
      dls.forEach(function (dl) {
        var wrap = document.createElement('div'); wrap.innerHTML = T.gridHTML(dl);
        n += dl.querySelectorAll(':scope > dt').length;
        dl.replaceWith(wrap.firstElementChild);
      });
      if (dls.length) {
        var firstSec = host.querySelector(':scope > .guide-sec');
        var bar = document.createElement('div'); bar.className = 'gc-bar';
        bar.innerHTML = '<input type="search" class="gc-find" placeholder="Find a column or term…" aria-label="Filter the definitions">' +
          '<span class="gc-count">' + n + ' definitions · click one to open it</span>';
        (firstSec || host.querySelector('.tcb-grid')).before(bar);
      }
      // 4. method → first sentence + the rest behind "Full method"
      var m = host.querySelector(':scope > .method');
      if (m) {
        var ss = T.sentences(textOf(m));
        var html = '<div class="guide-sec gc-sec-h">Method</div>' +
          '<p class="gc-lead">' + fmt(ss[0] || '') + '</p>';
        if (ss.length > 1) html += '<details class="tcb-more gc-method-more"><summary>Full method · ' + (ss.length - 1) +
          ' more</summary><ul class="tcb-pts gc-pts">' + ss.slice(1).map(function (x) { return '<li>' + fmt(x) + '</li>'; }).join('') + '</ul></details>';
        m.innerHTML = html;
        m.classList.add('gc-method');
      }
      var mark = document.createElement('i'); mark.className = 'gc-done'; mark.hidden = true; host.appendChild(mark);
    } finally { busy = false; }
  }

  var busy = false;
  new MutationObserver(function () { if (!busy) fold(); }).observe(host, { childList: true });
  fold();

  host.addEventListener('input', function (e) {
    if (!e.target.classList.contains('gc-find')) return;
    var q = e.target.value.trim().toLowerCase(), shown = 0, all = host.querySelectorAll('.tcb-col');
    all.forEach(function (c) {
      var hit = !q || c.dataset.q.indexOf(q) >= 0;
      c.hidden = !hit; if (hit) shown++;
    });
    var cnt = host.querySelector('.gc-count');
    if (cnt) cnt.textContent = q ? shown + ' of ' + all.length + ' match' : all.length + ' definitions · click one to open it';
  });
})();
