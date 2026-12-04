/* china_access.js — "can I buy it from Singapore?" pill after every Shanghai / Shenzhen ticker (2026-10-28).

   WHAT. Each China A line on the site (Markets, Compare, company header, Home, every a.sym / .tk ticker) gets one
   small pill with the best route an individual outside mainland China has to that company:
     HK    the company also lists H shares in Hong Kong: any broker with Hong Kong stocks buys them
     SC    Stock Connect (northbound), main board: open to individuals (IBKR: China Connect permission)
     Inst  STAR Market / ChiNext line on Stock Connect: institutional professional investors only, no HK line
     No    not on Stock Connect and no Hong Kong line
   The hover says the rest (the HK code, the A line's own Connect status, and the date of HKEX's list).

   DATA. web/data/china_access.json, built each morning by pipeline/build_china_access.py from HKEX's eligible lists
   and the A+H pairs. This file computes nothing. If the file is missing, no pill is drawn (never a guessed "No").

   HOW IT HOOKS IN — zero app.js edits: one MutationObserver decorates ticker elements as the tables render. The
   label is CSS content (::after attr(data-l)), so copy-paste, CSV export, text sorting and crawlers never see it.
   Remove the script tag and the china_access.css link in index.html to take it out. */
(function () {
  'use strict';
  if (window.__chinaAccess) return;
  var CA = window.__chinaAccess = { version: 1 };

  var FILE = 'data/china_access.json';
  var RE = /^\s*(\d{6})\.(SS|SZ|BJ)\s*$/;
  var SEL = 'a.sym, .tk, .cv-tk, a[data-cvgo]';
  var SKIP = 'svg, select, option, #tip, .cxa';
  var LAB = { h: 'HK', c: 'SC', i: 'Inst', n: 'No' };
  var MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  var D = null;

  function niceDate(iso) {
    var m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || '');
    return m ? (+m[3]) + ' ' + MON[+m[2] - 1] + ' ' + m[1] : (iso || '');
  }

  function boardName(code, sfx) {
    if (sfx === 'BJ') return 'Beijing Stock Exchange';
    if (/^68[89]/.test(code)) return 'STAR Market';
    if (/^30[012]/.test(code)) return 'ChiNext';
    return (sfx === 'SS' ? 'Shanghai' : 'Shenzhen') + ' main board';
  }

  function connectOf(sym) {
    return D.c.has(sym) ? 'c' : D.i.has(sym) ? 'i' : 'n';
  }

  function tipFor(sym, code, sfx, r, k) {
    var b = boardName(code, sfx);
    var src = ' Source: HKEX Stock Connect list of ' + D.date + '.';
    if (r === 'h') {
      var a = k === 'c' ? 'The ' + sym + ' A shares are also open to individuals via Stock Connect.'
        : k === 'i' ? 'The ' + sym + ' A shares (' + b + ') are Stock Connect for institutions only.'
        : 'The ' + sym + ' A shares are not on Stock Connect.';
      return 'Buy in Hong Kong: ' + D.hk[sym] + ' (H shares). Same company, a separate share class, often priced '
        + 'below the A shares. ' + a + src;
    }
    if (r === 'c') {
      return 'Individuals can buy this via Stock Connect (northbound), through a broker with China Connect access '
        + '(IBKR included). ' + b + '; traded in CNY, lots of 100, no same-day selling.' + src;
    }
    if (r === 'i') {
      return 'Institutions only. On ' + (b === 'ChiNext' ? b : 'the ' + b) + ', Stock Connect lets only institutional professional investors buy '
        + 'it, and it has no Hong Kong line. An individual can only reach it through a fund.' + src;
    }
    return 'No route for an individual outside mainland China: not on Stock Connect and no Hong Kong line ('
      + b + ').' + src;
  }

  function decorate(el) {
    if (el.__cxa) return;
    var m = RE.exec(el.textContent || '');
    if (!m) return;
    el.__cxa = 1;
    if (el.closest(SKIP)) return;
    var nx = el.nextElementSibling;
    if (nx && nx.classList && nx.classList.contains('cxa')) return;
    var sym = m[1] + '.' + m[2];
    var k = connectOf(sym);
    var r = D.hk[sym] ? 'h' : k;
    var pill = document.createElement('i');
    pill.className = 'cxa cxa-' + r;
    pill.setAttribute('data-l', LAB[r]);
    pill.setAttribute('data-tip', tipFor(sym, m[1], m[2], r, k));
    pill.setAttribute('aria-label', tipFor(sym, m[1], m[2], r, k));
    el.insertAdjacentElement('afterend', pill);
  }

  function scan(root) {
    if (!root || root.nodeType !== 1) return;
    if (root.matches(SEL)) decorate(root);
    var list = root.querySelectorAll(SEL);
    for (var j = 0; j < list.length; j++) decorate(list[j]);
  }

  function start(doc) {
    if (!doc || !Array.isArray(doc.c) || !Array.isArray(doc.i) || !doc.hk) return;
    D = { c: new Set(doc.c), i: new Set(doc.i), hk: doc.hk, date: niceDate(doc.list_date) };
    CA.data = D;
    scan(document.body);
    new MutationObserver(function (ms) {
      for (var a = 0; a < ms.length; a++) {
        var added = ms[a].addedNodes;
        for (var b = 0; b < added.length; b++) {
          var n = added[b];
          if (n.nodeType === 1 && !(n.classList && n.classList.contains('cxa'))) scan(n);
        }
      }
    }).observe(document.body, { childList: true, subtree: true });
  }

  function load() {
    fetch(FILE).then(function (r) { return r.ok ? r.json() : null; }).then(start).catch(function () {});
  }
  if (document.body) load(); else document.addEventListener('DOMContentLoaded', load);
})();
