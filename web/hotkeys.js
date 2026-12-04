/* hotkeys.js — keyboard shortcuts (2026-10-12, assessment Wave G). Hook-in, zero app.js edits.
   /  focus the search box · ?  open the ⓘ Guide · [ and ]  previous / next tab · Esc  leave the search box.
   Ignored while typing in an input/select/textarea or while a tour is playing (tutor.js owns Space/k/←/→). */
(function () {
  if (window.__hotkeysInstalled) return;
  window.__hotkeysInstalled = true;
  var typingIn = function (el) {
    if (!el) return false;
    var t = (el.tagName || '').toLowerCase();
    return t === 'input' || t === 'select' || t === 'textarea' || el.isContentEditable;
  };
  var tabs = function () {
    return Array.prototype.filter.call(document.querySelectorAll('nav .nav-item[data-tab]'), function (b) {
      return b.offsetParent !== null;                       // visible entries only (dropdown members are skipped)
    });
  };
  var current = function (list) {
    var h = (location.hash || '').replace(/^#/, '').split(/[?\/]/)[0];
    var i = list.findIndex(function (b) { return b.dataset.tab === h; });
    if (i < 0) i = list.findIndex(function (b) { return /\bactive\b|\bis-active\b|\bhere\b/.test(b.className); });
    return i;
  };
  document.addEventListener('keydown', function (e) {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    if (document.querySelector('.tutor-player, .tutor-stage')) return;   // a tour owns the keyboard
    var search = document.getElementById('f-search');
    if (e.key === 'Escape') { if (typingIn(e.target) && e.target === search) { search.blur(); } return; }
    if (typingIn(e.target)) return;
    if (e.key === '/') { if (search) { e.preventDefault(); search.focus(); search.select(); } return; }
    if (e.key === '?') { var g = document.getElementById('f-guide'); if (g && g.offsetParent !== null) { e.preventDefault(); g.click(); } return; }
    if (e.key === '[' || e.key === ']') {
      var list = tabs(); if (!list.length) return;
      var i = current(list);
      var j = e.key === ']' ? (i + 1) % list.length : (i - 1 + list.length) % list.length;
      e.preventDefault(); list[j].click();
    }
  });
  var tip = function () {
    var s = document.getElementById('f-search');
    if (s && !/Shortcut/.test(s.title || '')) s.title = (s.title ? s.title + ' · ' : '') + 'Shortcut: press / to search, ? for the Guide, [ ] to change tab';
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', tip); else tip();
})();
