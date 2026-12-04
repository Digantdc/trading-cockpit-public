/* ▣ TIP CARDS — every hover brief as a small card instead of a paragraph (2026-10-02).
   One file, all three sites: the Cockpit (web/), Bonds & Credit (/bonds/) and the Nation
   Tracker (/nation/) load byte-identical copies (tests/test_tip_cards.py guards that).
   The briefs were 300–700 characters of prose in one box, so the eye had to read all of
   it to find what the thing IS. This paints the same text as a card in the run-status
   card's language (run_pop.js): a title strip with a verdict pill, the one-line answer,
   the list of what it covers as chips, two or three short notes, and the click action on
   its own line. Number hovers become key/value rows; a run of short ones (1D · 5D · 1M)
   or a score pair (Mom 81 · Mom Sec 74) becomes stat tiles; signed figures carry the
   bull/bear colour.
   Nothing is rewritten at the source: the prose stays the single text that ⓘ Guide and
   the hover share, and anything the card leaves out is one key away — hold Shift while
   hovering for every sentence. One-line tips render as before.
   HOST (the script tag's data-host):
     (none)  the Cockpit — app.js owns #tipbox and writes the plain text on mouseover (a
             document listener); this listens on WINDOW, so it runs after that, swaps the
             text for the card and re-runs the same side-with-room placement. Long native
             title= hovers (the step buttons, the momentum chips) are adopted into data-tip
             first, so the grey OS bubble never shows them; short titles stay native.
     #tip    Bonds & Credit — its app.js adopts every title into #tip after a 90 ms delay;
             a MutationObserver re-paints #tip as a card when its text changes.
     own     the Nation Tracker — no tooltip of its own, so this module runs the box.
   data-briefs (Nation): selectors of IN-PAGE prose to fold — a section's verdict paragraph
   becomes a lead line + bullets + "N more"; a long note shows its first sentence + "more".
   Remove the script tag and the css link to get the old behaviour back. */
(function () {
  'use strict';
  var cache = new Map();
  var cur = null, full = false;
  var CFG = (document.currentScript && document.currentScript.dataset) || {};
  var HOST = CFG.host || '#tipbox';            // '#tipbox' (Cockpit) · '#tip' (Bonds) · 'own' (Nation)
  var CARD = 'tc-card';

  function esc(s) {
    return String(s).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
    });
  }
  function cap1(s) { return s ? s.replace(/^[a-z]/, function (c) { return c.toUpperCase(); }) : s; }   // letters only: never ⓘ → Ⓘ
  function words(s) { return s.split(/\s+/).filter(Boolean).length; }

  /* ---------- splitting that respects ( ) and [ ] ---------- */
  function splitTop(s, sep) {               // sep: a literal like ', ' or ' — ' or ' · '
    var out = [], depth = 0, start = 0;
    for (var i = 0; i < s.length; i++) {
      var c = s.charAt(i);
      if (c === '(' || c === '[') depth++;
      else if ((c === ')' || c === ']') && depth > 0) depth--;
      else if (depth === 0 && s.substr(i, sep.length) === sep) {
        out.push(s.slice(start, i)); start = i + sep.length; i += sep.length - 1;
      }
    }
    out.push(s.slice(start));
    return out.map(function (x) { return x.trim(); }).filter(Boolean);
  }
  var ABBR = /(?:^|\s)(?:vs|e\.g|i\.e|etc|approx|incl|cf|ca|no|inc|co|ltd|st|u\.s|mr|dr)\.$/i;
  function sentences(t) {
    var out = [], depth = 0, start = 0;
    for (var i = 0; i < t.length; i++) {
      var c = t.charAt(i);
      if (c === '(' || c === '[') depth++;
      else if ((c === ')' || c === ']') && depth > 0) depth--;
      else if (depth === 0 && (c === '.' || c === '!' || c === '?') && /\s/.test(t.charAt(i + 1) || '')) {
        var j = i + 1; while (j < t.length && /\s/.test(t.charAt(j))) j++;
        var nx = t.charAt(j);
        if (!nx) continue;
        if (/[a-z]/.test(nx)) continue;                       // "e.g. the …" — not a sentence end
        if (ABBR.test(t.slice(Math.max(0, start), i + 1))) continue;
        out.push(t.slice(start, i + 1).trim()); start = j; i = j - 1;
      }
    }
    if (start < t.length) out.push(t.slice(start).trim());
    return out.filter(Boolean);
  }
  function stripEnd(s) { return s.replace(/[.;:,]+$/, '').trim(); }
  function dropParens(s, keep) {           // drop parentheticals longer than `keep` chars
    return s.replace(/\s*\(([^()]*)\)/g, function (m, inner) { return inner.length > keep ? '' : m; })
            .replace(/\s{2,}/g, ' ').trim();
  }

  /* ---------- inline formatting ---------- */
  /* CAPS in the prose is the author's emphasis ("is there a BUSINESS under it"); in a
     card it reads as shouting. Emphasis words keep their letters and become bold small
     caps; acronyms (FCF, ROIC, GICS …) stay as they are. */
  var ACR = new Set(('ROIC WACC GICS LEAPS NCAV EBIT EBITDA CAPE FINRA NASDAQ NYSE MSCI SPDR REIT REITS ADRS ETFS ' +
    'IBKR SOFR KOSPI NIFTY TOPIX FTSE HKEX OECD NBER VWAP MACD PEAD XBRL FRED COMEX OPEC CBOE GARCH ARIMA ' +
    'LGBM SHAP CUSUM TTM NTM USD EUR GBP JPY CNY HKD SGD INR KRW TWD AUD CAD CHF SPY QQQ IWM VIX SPX NDX SOX ' +
    'HYG LQD FCF EPS DCF RSI ATR EMA SMA DMA IV RV VRP OI ATM OTM ITM PEG GDP CPI PMI ISM IPO ETF ADR SEC TV ' +
    'MFE MAE ROE ROA ROIC PE FX ESG AI ML OLS AUC PSI MRM QA CSV API SGX ASX TSX LSE AMEX OTC DAX CAC').split(' '));
  var EMW = new Set('ONE ALL THE AND NOT NO ITS OWN NEW ANY FOR OUT OFF NOW BUT TOO WHY HOW WAS ARE HAS ITS SAME ONLY'.split(' '));
  function isEmph(w) {
    var core = w.replace(/[’'\-]/g, '');
    if (/\d/.test(core) || core.length < 2) return false;
    if (ACR.has(core) || ACR.has(core.replace(/S$/, ''))) return false;
    return core.length >= 4 || EMW.has(core);
  }
  var NUM = /([+\-−]?[$€£¥₹]?\d[\d,]*(?:\.\d+)?(?:[%×x]|pp|bps|bp|[KMBT](?![a-z]))?)/;
  function fmt(s) {
    var h = esc(s);
    // signed figures carry the bull/bear colour; the sign must start the token
    h = h.replace(/(^|[\s(:\/])([+\-−][$€£¥₹]?\d[\d,]*(?:\.\d+)?(?:%|pp|bps|bp|x|×)?)(?=$|[\s),.;·])/g, function (m, pre, n) {
      return pre + '<b class="' + (n.charAt(0) === '+' ? 'tc-up' : 'tc-dn') + '">' + n + '</b>';
    });
    h = h.replace(/\b[A-Z][A-Z’'\-]*[A-Z](?:\s+[A-Z][A-Z’'\-]*[A-Z])*\b/g, function (run) {
      var ws = run.split(/\s+/);
      if (!ws.some(isEmph)) return run;
      return '<b class="tc-em">' + run + '</b>';
    });
    return h;
  }

  /* ---------- classification helpers ---------- */
  var ACTION = /^(?:click|double-click|shift-click|right-click|⌘-click|ctrl-click|hover|tap|press|drag|scroll)\b/i;
  var SAVED = /\b(?:choice|setting|pick)\b[^.]*\b(?:remembered|saved)\b/i;
  var GUIDE = /\s*…?\s*›\s*full detail in ⓘ Guide\s*$/;
  function chipClean(p) {
    var c = dropParens(p, 0).replace(/^(?:and|or)\s+/i, '').replace(/^(?:the|a|an|its|their)\s+/i, '');
    c = stripEnd(c);
    if (c.length > 44) {                     // keep the noun, drop the qualifier
      var m = /^(.{12,}?)\s+(?:crossing|against|with|from|on|for|that|which|where|—)\s/.exec(c);
      if (m) c = m[1];
    }
    if (c.length > 52) c = c.slice(0, 50).replace(/\s+\S*$/, '') + '…';
    return c;
  }
  /* a list of four or more short items is an inventory → chips */
  function enumParts(seg) {
    var parts = splitTop(stripEnd(seg), ', ');
    while (parts.length > 4 && words(parts[parts.length - 1]) > 12) parts.pop();
    if (parts.length < 3) return null;
    var last = parts[parts.length - 1];
    var m = /^(.*\S)\s+(?:and|or)\s+(\S.*)$/.exec(last);
    if (m && !/^(?:and|or)\s/i.test(last) && words(m[1]) >= 1 && words(m[2]) >= 1 && words(last) <= 9) {
      parts.splice(parts.length - 1, 1, m[1], m[2]);
    }
    if (parts.length < 4) return null;
    var w = parts.map(words).sort(function (a, b) { return a - b; });
    if (w[w.length >> 1] > 6 || w[w.length - 1] > (w[w.length >> 1] <= 4 ? 14 : 12)) return null;
    return parts.map(chipClean).filter(Boolean);
  }

  /* ---------- the parse ---------- */
  function headFrom(el) {
    if (!el) return null;
    var isBtn = el.matches && el.matches('button, .nav-item, .nav-dd-btn, .face-btn, [role="tab"], .qchip');
    if (!isBtn) return null;
    // the label only — not a count/ticker chip riding inside the button ("Competitor Analysis NVDA")
    var t = '';
    el.childNodes.forEach(function (n) {
      if (n.nodeType === 3) t += n.nodeValue;
      else if (n.nodeType === 1 && !n.hidden && !/chip|badge|count|pill/i.test(n.className || '')) t += n.textContent;
    });
    t = t.replace(/[▾▸▴▿]/g, '').replace(/\s+/g, ' ').trim();
    if (!t || t.length > 30) return null;
    var m = /^([^\w\s$(]{1,2})\s*(.+)$/.exec(t);
    return m ? { icon: m[1], title: m[2] } : { icon: '', title: t };
  }
  /* "FUNDAMENTALS" on the ▦ Fundamentals button → the button's own casing; any other
     ALL-CAPS title → sentence case with its acronyms kept ("PRE-OPEN GAPS" → "Pre-open gaps") */
  function niceTitle(t, el) {
    if (!t || /[a-z]/.test(t)) return t;
    var h = headFrom(el);
    if (h && h.title.toUpperCase().replace(/\W/g, '') === t.replace(/\W/g, '')) return h.title;
    var out = t.toLowerCase().replace(/[a-z0-9]+/g, function (w) {
      var W = w.toUpperCase();
      return ACR.has(W) || /\d/.test(w) ? W : w;
    });
    return cap1(out);
  }
  function iconOf(el) {
    var h = headFrom(el);
    return h ? h.icon : '';
  }

  /* a verdict in the title slot ("⚑ NO MEASURED EDGE — …" on the Moving Averages tab) is
     a pill, not a name: the name comes from the control's own label */
  function pillTone(t) {
    return /\b(?:no|not|never|untested|unvalidated|stale)\b/i.test(t) ? 'bad'
         : /\b(?:confirmed|validated|measured edge)\b/i.test(t) ? 'good'
         : /\b(?:candidate|provisional|context)\b/i.test(t) ? 'warn' : 'info';
  }
  // "Mom · leader in India — 81/100 against its whole market" → a score tile
  var SCORE = /^(.{1,24}?) · (.+?) — (\d+(?:\.\d+)?)\/(\d+)\b\s*(.*)$/;

  function parse(text, el) {
    var raw = String(text).replace(/\r/g, '').trim();
    var lines = raw.split(/\n/).map(function (l) { return l.replace(/\s+/g, ' ').trim(); }).filter(Boolean);
    var t = lines.join('\n');
    var card = { icon: iconOf(el), title: '', sub: '', lead: '', chips: [], notes: [], rows: [],
                 acts: [], saved: false, guide: false, dropped: 0, data: false, pill: null };
    if (GUIDE.test(t)) { card.guide = true; t = t.replace(GUIDE, '').replace(/\s*…\s*$/, ''); }
    var first = t.split('\n')[0], restLines = t.split('\n').slice(1);

    if (!SCORE.test(first)) {
      // TITLE — ALL-CAPS label before an em dash ("FUNDAMENTALS — …", "LEVELS (was Highs & Lows) — …")
      var m = /^([^\w\s$(]{1,2}\s+)?([A-Z0-9][A-Z0-9 &\/'’+×.\-]{1,38}?)(?:\s+\(([^)]{1,40})\))?\s+[—–]\s+(.+)$/.exec(first);
      if (m && /[A-Z]{3}/.test(m[2])) {
        card.title = (m[1] || '') + m[2].trim(); card.sub = (m[3] || '').replace(/[“”"]/g, ''); first = m[4];
      } else {
        // short label before " — " or ":" ("France — …", "Quality dip: …", "Health Care · Norway: …")
        m = /^([^.:—]{2,60}?)\s*(?:\s[—–]\s|:\s)(.+)$/.exec(first);
        if (m && words(m[1]) <= 6 && !/\d/.test(m[1].replace(/\b\d{2,3}\b/g, '')) && t.length > 70) {
          card.title = m[1].trim(); first = m[2];
        }
      }
    }
    t = [first].concat(restLines).join('\n');
    var gm = /^([^\w\s$(]{1,2})\s+(.+)$/.exec(card.title);   // "⚑ NEVER RE-TESTED" → icon + title
    if (gm) { card.icon = card.icon || gm[1]; card.title = gm[2]; }
    var own = headFrom(el);
    if (card.title && own && !/[a-z]/.test(card.title) &&
        own.title.toUpperCase().replace(/\W/g, '') !== card.title.replace(/\W/g, '') &&
        /\b(?:NO|NOT|NEVER|CONTEXT|CONFIRMED|VALIDATED|CANDIDATE|ONLY|MEASURED)\b/.test(card.title)) {
      card.pill = [niceTitle(card.title, null), pillTone(card.title)];
      card.title = own.title;
    }
    if (!card.title && own) card.title = own.title;
    card.title = niceTitle(card.title, el);
    card.body = t;

    // units: a score line stays whole; anything else splits into sentences
    var units = [];
    t.split('\n').forEach(function (l) {
      var sm = SCORE.exec(l);
      if (sm) units.push({ score: { k: sm[1], v: sm[3], of: sm[4], s: sm[2].replace(/ in /, ' · ') } });
      else sentences(l).forEach(function (x) { units.push({ s: x }); });
    });
    var isData = (t.match(/ · /g) || []).length >= 2;
    card.data = isData;

    var leadDone = false;
    units.forEach(function (u) {
      if (u.score) {
        var last = card.rows[card.rows.length - 1];
        if (last && last.scores) last.scores.push(u.score); else card.rows.push({ scores: [u.score] });
        leadDone = true;
        return;
      }
      var s = u.s;
      if (SAVED.test(s) && s.length < 80) { card.saved = true; return; }
      if (ACTION.test(s)) {
        splitTop(stripEnd(s), '; ').forEach(function (a) { card.acts.push(cap1(stripEnd(a))); });
        return;
      }
      // a sentence that carries " · " facts → rows
      if (/ · /.test(s)) {
        var lab = '', body = stripEnd(s);
        var lm = /^([^:]{2,60}):\s(.+)$/.exec(body);
        if (lm && !NUM.test(lm[1].replace(/\b\d{1,3}[DWMY]\b/g, ''))) { lab = lm[1]; body = lm[2]; }
        var facts = splitTop(body, ' · ');
        // leading facts with no figure in them are the name ("Nifty 50 index · India Index")
        var head = [];
        while (facts.length > 1 && !kv(facts[0]) && !card.rows.length && !lab) head.push(facts.shift());
        if (head.length && !card.title) card.title = head.join(' · ');
        else if (head.length) card.rows.push({ note: head.join(' · ') });
        card.rows.push({ group: lab, facts: facts });
        leadDone = true;
        return;
      }
      // the em-dash / colon segments: an inventory among them becomes chips
      var segs = [], rest = [];
      splitTop(s, ' — ').forEach(function (x) {
        var cm = splitTop(x, ': ');
        cm.forEach(function (y) { segs.push(y); });
      });
      if (!card.chips.length) {
        for (var i = 0; i < segs.length; i++) {
          var ch = enumParts(segs[i]);
          if (ch) { card.chips = ch; segs.splice(i, 1); break; }
        }
      }
      rest = segs.filter(function (x) { return stripEnd(x).length > 2; });
      if (!rest.length) return;
      var line = rest.join(' — ');
      if (!leadDone) {
        leadDone = true;
        var L = stripEnd(line);
        if (L.length > 70 && rest.length > 1 && stripEnd(rest[0]).length >= 20) {
          L = stripEnd(rest[0]); card.notes.push(rest.slice(1).join(' — '));
        }
        if (L.length > 110) {                // keep the lead to one breath
          var cut = splitTop(L, ', and ');
          if (cut.length < 2) cut = splitTop(L, '; ');
          if (cut.length < 2) cut = splitTop(L, ', ');
          if (cut.length > 1 && cut[0].length >= 24) { L = cut[0]; card.notes.push(cut.slice(1).join(', ')); }
        }
        L = dropParens(L, 28);
        var q = /^(?:is|are|does|do|can|will|should)\s/i.test(L);
        card.lead = cap1(L) + (q && !/\?\s*$/.test(L) ? '?' : '');   // a lead already ending in '?' kept a second one (2026-10-24)
        return;
      }
      card.notes.push(line);
    });
    card.notes = card.notes.map(function (n) { return cap1(dropParens(stripEnd(n), 30)); })
                           .filter(function (n) { return n.length > 2; });
    card.trimmed = 0;
    card.notesShort = card.notes.map(function (n) {
      if (n.length <= NOTE_MAX) return n;
      card.trimmed++;
      var cut = -1, re = /(?: — |; |, )/g, mm;
      while ((mm = re.exec(n)) && mm.index <= NOTE_MAX) if (mm.index >= 40) cut = mm.index;
      return (cut > 0 ? n.slice(0, cut) : n.slice(0, NOTE_MAX).replace(/\s+\S*$/, '')) + ' …';
    });
    return card;
  }

  // "last session +1.0%" → [key, value, tail]; "73% above the 50-day" → value first
  var VAL = '([≥≤<>]?[+\\-−]?[$€£¥₹]?\\d[\\d,]*(?:\\.\\d+)?(?:%|pp|bps|bp|x|×|[KMBT]\\b|d\\b)?|—|✓|✗)';
  var KV_TRAIL = new RegExp('^(.*?\\D)\\s' + VAL + '(\\s*\\([^)]*\\))?$');
  var KV_LEAD = new RegExp('^' + VAL + '\\s+(\\D.*)$');
  function kv(f) {
    var m = KV_TRAIL.exec(f);
    if (m && m[1].length <= 40) return { k: m[1], v: m[2], s: (m[3] || '').trim().replace(/^\(|\)$/g, '') };
    m = KV_LEAD.exec(f);
    if (m && m[2].length <= 48) return { k: m[2], v: m[1], s: '' };
    return null;
  }

  /* ---------- painting ---------- */
  var MAX_CHIPS = 10, MAX_NOTES = 3, NOTE_MAX = 130;
  function tone(v) { return /^\+/.test(v) ? ' tc-up' : /^[\-−]\d/.test(v) || /^[\-−][$€£¥₹]/.test(v) ? ' tc-dn' : ''; }
  function tiles(run, scale) {
    return '<div class="tc-tiles' + (scale ? ' tc-scale' : '') + '" style="grid-template-columns:repeat(' + run.length + ',1fr)">' +
      run.map(function (x) {
        return '<div class="tc-tile"><div class="tc-tk">' + esc(x.k) + '</div><div class="tc-tv' + tone(x.v) + '">' + esc(x.v) + '</div></div>';
      }).join('') + '</div>';
  }
  function paintRows(rows) {
    var h = '';
    rows.forEach(function (r) {
      if (r.note) { h += '<div class="tc-note">' + fmt(r.note) + '</div>'; return; }
      if (r.scores) {
        h += '<div class="tc-tiles tc-scores" style="grid-template-columns:repeat(' + r.scores.length + ',1fr)">' +
          r.scores.map(function (x) {
            return '<div class="tc-tile"><div class="tc-tk">' + esc(x.k) + '</div><div class="tc-tv">' + esc(x.v) +
              '<small>/' + esc(x.of) + '</small></div><div class="tc-ts">' + esc(x.s) + '</div></div>';
          }).join('') + '</div>';
        return;
      }
      var kvs = r.facts.map(kv);
      if (r.group) h += '<div class="tc-k">' + esc(r.group) + '</div>';
      // a run of three or more short figures (1D · 5D · 1M · YTD) → stat tiles; the rest → rows
      var short = function (x) { return x && x.k.length <= 11 && x.v.length <= 10 && !x.s; };
      var i = 0, rows = '';
      var flush = function () { if (rows) { h += '<div class="tc-kv">' + rows + '</div>'; rows = ''; } };
      while (i < kvs.length) {
        var j = i; while (j < kvs.length && short(kvs[j])) j++;
        if (j - i >= 3 || (j - i >= 2 && i === 0 && j === kvs.length)) {
          flush();
          var run = kvs.slice(i, j), per = run.length > 5 ? Math.ceil(run.length / Math.ceil(run.length / 5)) : run.length;
          for (var k = 0; k < run.length; k += per) h += tiles(run.slice(k, k + per));
          i = j; continue;
        }
        var x = kvs[i], f = r.facts[i];
        rows += !x ? '<div class="tc-row"><span class="tc-rk tc-wide">' + fmt(f) + '</span></div>'
          : '<div class="tc-row"><span class="tc-rk">' + esc(x.k) + (x.s ? ' <i>' + esc(x.s) + '</i>' : '') +
            '</span><span class="tc-rv' + tone(x.v) + '">' + esc(x.v) + '</span></div>';
        i++;
      }
      flush();
    });
    return h;
  }
  function paint(card, isFull) {
    var h = '';
    if (card.title) {
      h += '<div class="tc-head' + (card.data ? ' tc-head-data' : '') + '">' +
        (card.icon ? '<span class="tc-ic">' + esc(card.icon) + '</span>' : '') +
        '<span class="tc-title">' + fmt(card.title) + '</span>' +
        (card.sub ? '<span class="tc-sub">' + esc(card.sub) + '</span>' : '') +
        (card.pill ? '<span class="tc-pill tc-' + card.pill[1] + '">' + esc(card.pill[0]) + '</span>' : '') + '</div>';
    }
    var body = '';
    if (card.lead) body += '<div class="tc-lead">' + fmt(card.lead) + '</div>';
    if (card.rows.length) body += paintRows(card.rows);
    if (card.scale) body += tiles(card.scale.map(function (x) { return { k: x[0], v: x[1] }; }), true);
    if (card.steps) body += '<div class="tc-steps">' + card.steps.map(function (st, i) {
      return '<span class="tc-step"><b>' + (i + 1) + '</b>' + fmt(st) + '</span>';
    }).join('<span class="tc-then">→</span>') + '</div>';
    if (card.defs) body += '<div class="tc-defs">' + card.defs.map(function (d) {
      return '<div class="tc-dt">' + fmt(d[0]) + '</div><div class="tc-dd">' + fmt(d[1]) + '</div>';
    }).join('') + '</div>';
    if (card.table) body += '<div class="tc-k">' + esc(card.table[0]) + '</div><div class="tc-kv tc-table">' +
      card.table[1].map(function (r) {
        return '<div class="tc-row"><span class="tc-rk">' + fmt(r[0]) + '</span><span class="tc-rv">' + fmt(r[1]) + '</span></div>';
      }).join('') + '</div>';
    if (card.figs) body += '<div class="tc-kv tc-figs">' + card.figs.map(function (f) {
      return '<div class="tc-row"><span class="tc-rk">' + fmt(f[0]) + (f[2] ? '<small>' + fmt(f[2]) + '</small>' : '') +
        '</span><span class="tc-rv' + tone(f[1]) + '">' + esc(f[1]) + '</span></div>';
    }).join('') + '</div>';
    if (card.chips.length) {
      var shown = isFull ? card.chips : card.chips.slice(0, MAX_CHIPS);
      body += '<div class="tc-chips">' + shown.map(function (c) { return '<span class="tc-chip">' + fmt(c) + '</span>'; }).join('') +
        (card.chips.length > shown.length ? '<span class="tc-chip tc-chip-more">+' + (card.chips.length - shown.length) + '</span>' : '') + '</div>';
    }
    var notes = isFull ? card.notes : (card.notesShort || card.notes).slice(0, MAX_NOTES);
    var dropped = card.notes.length - notes.length + (card.trimmed || 0) +
                  (card.chips.length > MAX_CHIPS && !isFull ? 1 : 0) + (card.curated ? 1 : 0);
    if (notes.length) body += '<ul class="tc-notes">' + notes.map(function (n) { return '<li>' + fmt(n) + '</li>'; }).join('') + '</ul>';
    if (body) h += '<div class="tc-body">' + body + '</div>';
    var foot = '';
    card.acts.forEach(function (a) { foot += '<div class="tc-act"><span class="tc-arrow">→</span><span>' + fmt(a) + '</span></div>'; });
    var hints = [];
    if (card.hint) hints.push(card.hint);
    if (card.saved) hints.push('✓ your choice is remembered');
    if (card.guide) hints.push('ⓘ Guide has the full method');
    if (dropped > 0 && !isFull) hints.push('hold ⇧ Shift for the full text');
    if (hints.length) foot += '<div class="tc-hint">' + esc(cap1(hints.join(' · '))) + '</div>';
    if (foot) h += '<div class="tc-foot">' + foot + '</div>';
    return h;
  }

  /* ---------- hand-tuned cards for the briefs people hover most ----------
     The parse handles the long tail; the faces, step buttons, view toggles and the
     Bonds headline tiles get a card written by hand. Each carries `fp`, the opening of
     the prose it summarises, and matches on that alone: if a later edit rewrites the
     prose, the card stops matching and the parse takes over, so a hand card can go
     stale only by being skipped, never by contradicting its source. Shift still shows
     the full prose. */
  var AGAIN = 'Click again to go back to this tab’s own columns';
  var SAME = 'same columns as Markets, on every tab';
  var CARDS = [
    /* ---- Cockpit: nav, faces, toggles ---- */
    { fp: 'COMPETITOR ANALYSIS —', lead: 'One company against its competitors',
      chips: ['identity', 'returns', 'verdict vs peers', 'peer table on every Markets face', 'peer medians & its rank', 'bonds'],
      acts: ['Click any ticker or company name, on any table, to open it here', 'This button reopens the last one'] },
    { fp: 'MACRO — the whole backdrop', lead: 'The whole backdrop on one tab',
      defs: [['▦ Market × sector', 'one metric, every market × the 11 GICS sectors (opens here)'],
             ['🌐 Countries', 'one row per market: macro, performance, fundamentals, capital'],
             ['💱 FX', 'currency board and pairs table'],
             ['📊 Gauges', 'risk gauges, regime ratios, credit, rates, futures, commodities'],
             ['🏦 Bonds', 'each market’s corporate bonds: spreads, debt, rating gap, stress']] },
    { fp: 'LEVELS (was', sub: 'was Highs & Lows', pill: ['1 confirmed edge', 'good'],
      lead: 'Retests of prior 100d / 250d / all-time highs and lows',
      figs: [['All-time low, tested from above', '−11.3pp', 'CONFIRMED · use as an avoid / short filter'],
             ['Low, approached from below', '+6.2pp', 'candidate · null pre-2015, don’t size off it']],
      notes: ['The only scanner with a result that survived out-of-sample re-validation'] },
    { fp: 'PRE-OPEN GAPS — every name', title: 'Pre-open gaps', pill: ['candidate edge', 'warn'],
      lead: 'Every name that gapped from its prior close — read by the measurement, not the gap size',
      figs: [['Reversal: gap down 3–8%, above 200-DMA, 6M RS > 60', '+1.14pp', '10-day α vs SPY · 8,642 cases']],
      notes: ['Not validated: one grid search 2018–26, no holdout; out-of-sample re-test pending',
              'Gap-ups fade — the bigger the gap, the more'] },
    { fp: 'Step 5 — technical CONTEXT', pill: ['no measured edge', 'bad'],
      lead: 'Context for an entry — never the trigger',
      notes: ['Every signal behind these scanners was re-tested out of sample, 2000→2026 (edge-lab)'],
      acts: ['Decide on Levels, Gaps, Markets or Picks first — then use these to size and time it'] },
    { fp: 'TRACKED — everything being scored forward', pill: ['records', 'info'],
      lead: 'Everything scored forward — the lane about your names, not the universe',
      defs: [['Paper Trades', 'your simulated buys'],
             ['Model Picks', 'the cockpit’s own calls — M-011 stocks, M-005 options'],
             ['IBD', 'an outside newsletter’s published calls']],
      notes: ['One scorecard on all three (W1–W4, now, hit rate, alpha), so the hit rates compare directly'],
      acts: ['Star ☆ any symbol on any tab to put it on your watchlist'] },
    { fp: 'Show only the names you have marked', title: 'Shortlist',
      lead: 'Show only the names you marked with ＋',
      steps: ['Screen on ▦ Fundamentals', '＋ the few you like', 'Hit Shortlist', 'Switch to ▦ Performance'],
      notes: ['Works on every tab and face, and survives reloads',
              'A scratch pad — marking buys and tracks nothing (☆ does that)'],
      acts: ['✕ beside it clears the list'] },
    { fp: 'PERFORMANCE — what the stock', lead: 'What the stock has been doing',
      chips: ['returns, multi-timeframe', 'RS vs sector', 'RS vs market', 'momentum rank', 'acceleration',
              'distance from 50-day', 'distance from 52-week high', 'ATR%', 'dollar liquidity', 'days to earnings'],
      notes: ['Other scanners’ reads (MA, level, setup, climax, options) are under ▦ Scanners'],
      acts: [AGAIN], hint: SAME },
    { fp: 'FUNDAMENTALS — is there a BUSINESS', lead: 'Is there a BUSINESS under it?',
      chips: ['Read verdict', 'Q/V/G composites', 'forward & trailing P/E', 'FCF yield & conversion',
              'revenue growth & acceleration', 'EPS growth', 'gross margin', 'operating margin & Δ',
              'return on capital', 'last-quarter surprise'],
      notes: ['Shaded by within-sector percentile — green means attractive FOR ITS SECTOR'],
      acts: [AGAIN], hint: SAME },
    { fp: 'BONDS — what the CREDIT MARKET', lead: 'What the CREDIT MARKET says about the same company',
      chips: ['agency rating vs market-implied', 'notch gap (▼ market harsher)', 'spread over Treasuries', '~10-year spread',
              'bond price', 'yield-to-worst', 'debt outstanding', 'distressed face', 'last agency action', '90-day actions'],
      notes: ['Blank where the company has no priced bonds',
              'Markets tab only — the sector board becomes the credit read per sector'],
      acts: ['Click again to go back to the momentum columns'] },
    { fp: 'CAPITAL — what the price already', lead: 'What the price already assumes — and does the business earn its cost of capital?',
      chips: ['ROIC − WACC', 'exit multiple the price needs', 're-rating priced in', 'growth needed vs its record',
              'honesty flag', 'earnings quality', 'working capital', 'cost of debt'],
      notes: ['ROIC − WACC first: below zero, growth destroys value and no price fixes that',
              'Blank where free cash flow is not positive'],
      acts: [AGAIN], hint: SAME },
    { fp: 'VALUATION MODELS — every valuation', lead: 'Every valuation model side by side',
      table: ['Auto — the model with measured edge, by type', [['Banks', 'P/TBV + normalised P/E'], ['REITs', 'warranted book'],
                              ['Utilities & staples', 'yield-anchored'], ['Industrials', 'Capital DCF']]],
      notes: ['Or pick ONE model and force it on every row, to compare',
              'Heat only where the model has measured edge (t ≥ 2.2); grey = context only'] },
    { fp: 'SCANNERS — what the OTHER scanners', lead: 'What the OTHER scanners say about this name, in one row',
      chips: ['MA under test & distance', 'nearest 100d / 250d / all-time level', 'testing or running at it', 'today’s swing setup',
              'freshest volume climax', 'IV percentile', 'VRP', 'straddle edge', 'dealer gamma', 'open-interest tilt'],
      notes: ['Scanner and Tracked tabs only — Markets has no such face'],
      acts: [AGAIN] },
    { fp: 'ASSET FLOOR — every company', pill: ['research shortlist', 'warn'],
      lead: 'Every company priced at or below what its balance sheet says it owns',
      chips: ['net-nets', '< ⅔ tangible book, EY > 10%', '< ½ book, EY ≥ 20%'],
      notes: ['A per-market count board and the measured base rates beside them',
              'No heat, no fair value — nothing here has a measured out-of-sample edge'],
      acts: ['Click again to return to Performance'] },
    { fp: 'Which LENS speaks for each row', title: 'Lens', lead: 'Which LENS speaks for each row',
      defs: [['Auto', 'the lens that fits each business type — cycle lens on cyclicals, earnings-power on high growth'],
             ['Pick one', 'forces that lens on every row; rows it was never tested on stay unshaded']],
      notes: ['The eight models this data cannot build are listed in ⓘ Guide, with the feed each is missing'] },
    { fp: 'Switch this tab between TRACK', title: 'Track / Thesis',
      defs: [['Track', 'the live scorecard: entry, W1–W4, α vs SPY & sector, MFE/MAE, verdict'],
             ['Thesis', 'the frozen reasoning: setup, measured odds, RS, pullback, squeeze, stop, regime']],
      notes: ['Same rows either way', 'The thesis never updates and the tracking does — where they diverge is the record'],
      saved: true },
    { fp: 'Switch the Paper tab between BOOK', title: 'Book / Waiting',
      defs: [['Book', 'simulated longs you entered, scored forward'],
             ['Waiting', 'names you want lower, with a target and the gap to it']],
      notes: ['Waiting is never scored — limit orders, not positions'],
      saved: true },

    /* ---- Bonds & Credit: the headline tiles ---- */
    { fp: 'US Treasury 2-year yield —', title: 'US 2-year Treasury',
      lead: 'The market’s best guess at the average policy rate over the next 2 years',
      defs: [['2Y ↑', 'the market pushing rate cuts further out']],
      notes: ['Moves with rate-cut expectations more than with growth'],
      hint: 'every corporate yield on this dashboard sits on this curve' },
    { fp: 'US Treasury 10-year yield —', title: 'US 10-year Treasury',
      lead: 'The reference rate for long-term borrowing — and the discount rate behind most valuation',
      figs: [['A 10-year corporate bond, per +10 bp here', '≈ −1%', 'its price falls, whatever the company does']],
      acts: ['Bond prices falling? Check this first, before reading anything into credit'] },
    { fp: 'US Treasury 30-year yield —', title: 'US 30-year Treasury',
      lead: 'The long end — driven by term premium and fiscal supply, not policy',
      defs: [['30Y ↑ while 2Y ↓', 'a steepening curve: cuts now, inflation or heavy issuance later']] },
    { fp: 'The typical investment-grade bond', title: 'IG median g-spread',
      lead: 'What safe corporate credit pays over Treasuries — the price of IG credit risk',
      scale: [['Calm', '< 90 bp'], ['Ordinary', '120–150'], ['Repricing', '> 200 bp']],
      notes: ['Over 200 bp has preceded recessions more reliably than equities',
              'A median of single bonds — runs tighter than published index OAS'],
      hint: '1 bp = 0.01%' },
    { fp: 'The typical junk bond', title: 'HY median g-spread', pill: ['the fear gauge', 'info'],
      lead: 'What junk bonds pay over Treasuries — far more sensitive than IG',
      scale: [['Tight', '< 300 bp'], ['Normal', '< 450'], ['Wide', '< 700'], ['Stressed', '≥ 700']],
      defs: [['HY wider, IG holds', 'trouble confined to weak balance sheets'], ['Both wider', 'systemic']] },
    { fp: 'iShares iBoxx Investment Grade', title: 'LQD',
      lead: 'Live tape for investment-grade credit — ~2,700 bonds, ~8-year duration',
      notes: ['Real-time cross-check on the IG median, whose prints can be days stale',
              'Long duration: falls when yields rise even if credit is fine — read it against TLT'] },
    { fp: 'iShares iBoxx High Yield', title: 'HYG', pill: ['best free risk signal', 'info'],
      lead: 'Live junk-bond tape — ~1,200 bonds at ~3-year duration, so its moves are mostly credit',
      defs: [['HYG ↓, LQD & TLT hold', 'real credit stress — downgrades usually follow within weeks'],
             ['All three ↓', 'just a rate move']] },
    { fp: 'ICE BofA MOVE index', title: 'MOVE index',
      lead: 'The bond market’s VIX — how much rate movement Treasury options price for the next month',
      scale: [['Calm', '< 80'], ['Unsettled', '100–130'], ['Disorder', '> 150']],
      notes: ['Usually spikes BEFORE credit spreads widen'] },
    { fp: 'Issuer-level rating cuts', title: 'Downgrades, 30 days',
      lead: 'Issuer rating cuts by S&P, Moody’s or Fitch in the last 30 days',
      notes: ['More downgrades than upgrades is normal — agencies cut fast and raise slowly',
              'The signal is the RATIO turning sharply: a credit cycle rolling over'],
      acts: ['Click through to Ratings for the monthly bars and who moved'] },
    { fp: 'Issuer-level rating raises', title: 'Upgrades, 30 days',
      lead: 'Issuer rating raises in the last 30 days — rarer, so more informative',
      notes: ['A rising star (BB+ → BBB−) matters far more than an ordinary notch — index funds are forced to buy'] },
    { fp: 'Companies with at least one bond trading at 1,000 bp', title: 'Distressed issuers',
      lead: 'A bond ≥ 1,000 bp over Treasuries or yielding ≥ 10% — a real chance of not being paid back',
      defs: [['Count ↑, face flat', 'small caps in trouble'], ['Both ↑', 'reaching larger balance sheets']],
      hint: 'whatever the agency label says' },
    { fp: 'Every corporate issuer family on the FINRA', title: 'Universe',
      lead: 'Every corporate issuer family on the US tape, plus the cockpit’s European issuers',
      notes: ['A family = one company’s bonds and sub-issuers: JPMorgan’s 761 bonds across 3 entities are one row'] }
  ];
  function curatedFor(text, el) {
    var t = String(text).replace(/\s+/g, ' ').trim(), c = null;
    for (var i = 0; i < CARDS.length; i++) if (t.indexOf(CARDS[i].fp) === 0) { c = CARDS[i]; break; }
    if (!c) return null;
    var h = headFrom(el) || {};
    return { icon: h.icon || '', title: c.title || h.title || '', sub: c.sub || '', lead: c.lead || '', pill: c.pill || null,
             chips: c.chips || [], notes: c.notes || [], rows: [], acts: c.acts || [], saved: !!c.saved,
             guide: GUIDE.test(t), hint: c.hint || '', data: false, defs: c.defs, figs: c.figs, steps: c.steps,
             table: c.table, scale: c.scale, curated: true };
  }

  /* Shift's full view: every sentence, in order, nothing dropped */
  function paintFull(text, el) {
    var c = parse(text, el);
    return paint({ icon: c.icon, title: c.title, sub: c.sub, lead: '', chips: [], rows: [], acts: [],
                   saved: false, guide: c.guide, data: false, notes: sentences(c.body).map(cap1) }, true);
  }

  /* one line, no list, no figures to lay out → the plain tooltip as before */
  function isPlain(text) {
    var t = String(text);
    if (t.length <= 110 && !/ · .* · /.test(t)) return true;
    return false;
  }

  function render(text, el, isFull) {
    var key = (isFull ? 'F|' : 'C|') + (iconOf(el) || '') + '|' + ((headFrom(el) || {}).title || '') + '|' + text;
    var h = cache.get(key);
    if (h == null) {
      var cc = !isFull && curatedFor(text, el);
      h = cc ? paint(cc, false) : isFull ? paintFull(text, el) : paint(parse(text, el), false);
      if (cache.size > 800) cache.clear();
      cache.set(key, h);
    }
    return h;
  }

  /* the same placement as app.js: centred on the anchor, the side with more room,
     capped to that room, never off the top */
  function place(box, el) {
    var r = el.getBoundingClientRect();
    box.style.maxHeight = '';
    var x = r.left + r.width / 2 - box.offsetWidth / 2;
    x = Math.max(8, Math.min(x, window.innerWidth - box.offsetWidth - 8));
    var below = window.innerHeight - r.bottom - 16, above = r.top - 16;
    var useBelow = below >= box.offsetHeight || below >= above;
    var room = Math.max(120, useBelow ? below : above);
    if (box.offsetHeight > room) box.style.maxHeight = room + 'px';
    var y = useBelow ? r.bottom + 8 : Math.max(8, r.top - box.offsetHeight - 8);
    box.style.left = x + 'px';
    box.style.top = y + 'px';
  }

  /* ---------- the box ---------- */
  var ownBox = null, ownTimer = 0;
  function boxEl() {
    if (HOST === 'own') {
      if (!ownBox) {
        ownBox = document.createElement('div'); ownBox.id = 'tc-box'; ownBox.setAttribute('role', 'tooltip');
        ownBox.style.display = 'none'; document.body.appendChild(ownBox);
      }
      return ownBox;
    }
    return document.querySelector(HOST);
  }
  function wantsCard(text) { return !!text && !!text.trim() && !isPlain(text); }

  /* paint `box` for `el`; returns false when the tip is a one-liner (left as plain text) */
  function paintInto(box, el) {
    var text = el.dataset.tip;
    if (el.hasAttribute('data-tip-pre') || el.hasAttribute('data-tip-plain') || !wantsCard(text)) {
      if (box.classList.contains(CARD)) box.classList.remove(CARD, 'tc-full');
      return false;
    }
    painting = true;
    box.innerHTML = render(text, el, full);
    painting = false;
    box.classList.add(CARD);
    box.classList.toggle('tc-full', full);
    place(box, el);
    return true;
  }
  var painting = false;

  function show(el) {
    var box = boxEl();
    if (!box) return;
    if (HOST === 'own') { ownShow(box, el); return; }
    if (HOST === '#tip') { if (box.classList.contains('on')) paintInto(box, el); return; }
    if (box.style.display === 'none') return;
    var text = el.dataset.tip;
    if (!text || !text.trim()) { box.style.display = 'none'; return; }   // an empty tip drew an empty sliver
    paintInto(box, el);
  }

  /* Cockpit + Nation: a long native title= is adopted into data-tip BEFORE the host's own
     listener looks (capture phase), so the OS bubble never shows a paragraph. A short title
     stays native on the Cockpit (table headers, clipped names); Nation adopts all of them,
     as Bonds already does. */
  function adopt(e) {
    var el = e.target && e.target.closest ? e.target.closest('[title]') : null;
    if (!el || el.hasAttribute('data-tip') || el.tagName === 'OPTION' || el.closest('svg')) return;
    var t = el.getAttribute('title');
    if (!t || (HOST !== 'own' && !wantsCard(t))) return;
    el.dataset.tip = t;
    el.removeAttribute('title');
  }
  if (HOST !== '#tip') window.addEventListener('mouseover', adopt, true);

  /* Nation: the whole tooltip — show on hover/focus after a beat, hide on leave/scroll/click/Esc */
  function ownShow(box, el) {
    clearTimeout(ownTimer);
    ownTimer = setTimeout(function () {
      if (!el.isConnected) return;
      box.style.display = 'block';
      if (!paintInto(box, el)) { box.textContent = el.dataset.tip; place(box, el); }
    }, 70);
  }
  function ownHide() { clearTimeout(ownTimer); if (ownBox) ownBox.style.display = 'none'; cur = null; }

  window.addEventListener('mouseover', function (e) {
    var el = e.target && e.target.closest ? e.target.closest('[data-tip]') : null;
    if (HOST === 'own') {
      if (el === cur) return;
      if (!el) { ownHide(); return; }
    }
    cur = el;
    if (el) show(el);
  });
  if (HOST === 'own') {
    document.addEventListener('focusin', function (e) {
      var el = e.target && e.target.closest ? e.target.closest('[data-tip],[title]') : null;
      if (el && el.hasAttribute('title') && !el.hasAttribute('data-tip')) { el.dataset.tip = el.title; el.removeAttribute('title'); }
      if (el && el.dataset.tip) { cur = el; show(el); }
    });
    document.addEventListener('focusout', ownHide);
    document.addEventListener('mousedown', ownHide, true);
    window.addEventListener('scroll', ownHide, true);
    window.addEventListener('blur', ownHide);
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape') ownHide(); });
  }

  /* Bonds: its app.js writes #tip's text after a 90 ms delay — repaint whenever that text
     changes. #tip is created on the first hover, so watch <body> until it exists. */
  if (HOST === '#tip') {
    var watchTip = function (box) {
      new MutationObserver(function () {
        if (painting || !cur || box.querySelector('.tc-head, .tc-body')) return;
        if (cur.dataset.tip && box.textContent === cur.dataset.tip) paintInto(box, cur);
      }).observe(box, { childList: true, characterData: true });   // text only: our own class toggles must not re-fire this
    };
    var t0 = document.querySelector('#tip');
    if (t0) watchTip(t0);
    else new MutationObserver(function (ms, obs) {
      var b = document.querySelector('#tip');
      if (!b) return;
      obs.disconnect(); watchTip(b);
      if (cur && cur.dataset.tip && b.textContent === cur.dataset.tip) paintInto(b, cur);
    }).observe(document.body, { childList: true });
  }

  function onKey(e) {
    if (e.key !== 'Shift') return;
    var want = e.type === 'keydown';
    if (want === full) return;
    full = want;
    if (cur && document.contains(cur)) {
      var box = boxEl();
      if (box && (HOST === '#tip' ? box.classList.contains('on') : box.style.display !== 'none')) paintInto(box, cur);
    }
  }
  window.addEventListener('keydown', onKey);
  window.addEventListener('keyup', onKey);
  window.addEventListener('blur', function () { full = false; });

  /* ---------- in-page briefs (data-briefs) ----------
     A section's verdict paragraph (Nation: 370–1,360 characters; the Bonds home's headline) becomes its first sentence
     as the lead, the next two as bullets and the rest behind "N more"; a long note keeps its
     first sentence and folds the rest behind "more". The prose is the builder's own HTML
     (only <b> inside), split at sentence ends outside tags and brackets. */
  var BRIEFS = CFG.briefs || '';
  function htmlSentences(html) {
    var out = [], start = 0, inTag = false, depth = 0;
    for (var i = 0; i < html.length; i++) {
      var c = html.charAt(i);
      if (c === '<') { inTag = true; continue; }
      if (c === '>') { inTag = false; continue; }
      if (inTag) continue;
      if (c === '(' || c === '[') depth++;
      else if ((c === ')' || c === ']') && depth > 0) depth--;
      else if (depth === 0 && (c === '.' || c === '?' || c === '!')) {
        var j = i + 1;
        while (html.substr(j, 2) === '</') j = html.indexOf('>', j) + 1;   // ".</b> Next"
        if (!/\s/.test(html.charAt(j))) continue;
        var k = j; while (/\s/.test(html.charAt(k))) k++;
        var m = k; while (html.charAt(m) === '<') m = html.indexOf('>', m) + 1;
        var nx = html.charAt(m);
        if (!nx || /[a-z]/.test(nx)) continue;
        if (ABBR.test(html.slice(start, i + 1).replace(/<[^>]*>/g, ''))) continue;
        out.push(html.slice(start, j).trim()); start = k; i = k - 1;
      }
    }
    if (start < html.length) out.push(html.slice(start).trim());
    return out.filter(function (x) { return x.replace(/<[^>]*>/g, '').trim(); });
  }
  var VERDICT_SHOWN = 2, NOTE_MIN = 200, BULLET_MAX = 170;
  /* cut prose HTML at a clause break (", " "; " " — " ": ") between 40 and `max` visible
     characters, never inside a tag, a bracket or an open <b> → [head, tail], or null */
  function cutHTML(html, max) {
    if (html.replace(/<[^>]*>/g, '').length <= max) return null;
    var vis = 0, depth = 0, open = 0, best = -1;
    for (var i = 0; i < html.length; i++) {
      var c = html.charAt(i);
      if (c === '<') {
        var e = html.indexOf('>', i), tag = html.slice(i, e + 1);
        if (/^<\//.test(tag)) open = Math.max(0, open - 1); else if (!/\/>$|^<br/i.test(tag)) open++;
        i = e; continue;
      }
      if (c === '&') { var sc = html.indexOf(';', i); if (sc > i && sc - i < 9) i = sc; }
      vis++;
      if (c === '(' || c === '[') depth++;
      else if ((c === ')' || c === ']') && depth > 0) depth--;
      else if (!depth && !open && vis >= 40 && vis <= max &&
               (/^(?:, |; |: )/.test(html.substr(i, 2)) || html.substr(i, 3) === ' — ')) best = i;
      if (vis > max) break;
    }
    return best > 0 ? [html.slice(0, best), html.slice(best)] : null;
  }
  // the rest sits BEFORE the button, so opened text reads straight on; the button carries the "…"
  function foldable(head, tail) {
    return head + '<span class="tcb-rest" hidden>' + tail + '</span> ' +
      '<button type="button" class="tcb-tog" aria-expanded="false">more</button>';
  }
  function li(x) { var c = cutHTML(x, BULLET_MAX); return '<li>' + (c ? foldable(c[0], c[1]) : x) + '</li>'; }
  function foldVerdict(p) {
    var ss = htmlSentences(p.innerHTML);
    if (ss.length < 3) return;
    p.innerHTML = ss[0];
    p.classList.add('tcb-lead');
    var shown = ss.slice(1, 1 + VERDICT_SHOWN), more = ss.slice(1 + VERDICT_SHOWN);
    var ul = document.createElement('ul'); ul.className = 'tcb-pts';
    ul.innerHTML = shown.map(li).join('');
    p.after(ul);
    if (more.length) {
      var d = document.createElement('details'); d.className = 'tcb-more';
      d.innerHTML = '<summary>' + more.length + ' more</summary><ul class="tcb-pts">' +
        more.map(li).join('') + '</ul>';
      ul.after(d);
    }
  }
  function foldNote(n) {
    if (n.textContent.length < NOTE_MIN) return;
    if (n.querySelector('ul, ol, table, div, p, details, dl, pre, svg, canvas')) return;   // prose only: never split a block
    var ss = htmlSentences(n.innerHTML), c = cutHTML(ss[0], 200);
    if (c) n.innerHTML = foldable(c[0], c[1] + (ss.length > 1 ? ' ' + ss.slice(1).join(' ') : ''));
    else if (ss.length > 1) n.innerHTML = foldable(ss[0], ' ' + ss.slice(1).join(' '));
  }
  /* a <dl> of definitions → a grid of tiles: the term and a one-line gist; a tile opens in place
     (shared with guide_cards.js, which adds a filter box on the Cockpit's ⓘ Guide) */
  function gist(t) {
    var g = t.split(/ — | – |; |: |\. /)[0];
    if (g.length < 12) g = t.split(/; |\. /)[0];
    g = g.replace(/\s*\([^)]{25,}\)/g, '');
    if (g.length > 70) g = g.slice(0, 68).replace(/\s+\S*$/, '').replace(/[,;:(—–-]+$/, '') + ' …';
    return g.replace(/[.,;:]$/, '');
  }
  function txt(node) { return node ? node.textContent.replace(/\s+/g, ' ').trim() : ''; }
  function gridHTML(dl) {
    var tiles = [];
    dl.querySelectorAll(':scope > dt, :scope > div > dt').forEach(function (dt) {
      var dd = dt.nextElementSibling; if (!dd || dd.tagName !== 'DD') return;
      var more = dd.querySelector('details.tip-more'), restText = more ? txt(more).replace(/^more\s*/i, '') : '';
      var leadNode = dd.cloneNode(true); leadNode.querySelectorAll('details').forEach(function (d) { d.remove(); });
      var full = (txt(leadNode) + (restText ? ' ' + restText : '')).trim(), label = txt(dt);
      tiles.push('<details class="tcb-col" data-q="' + esc((label + ' ' + full).toLowerCase()) + '">' +
        '<summary><b>' + esc(label) + '</b><span class="tcb-gist">' + fmt(gist(full)) + '</span></summary>' +
        '<div class="tcb-full">' + sentences(full).map(function (x) { return '<p>' + fmt(x) + '</p>'; }).join('') + '</div></details>');
    });
    return '<div class="tcb-grid">' + tiles.join('') + '</div>';
  }
  function foldDl(dl) {
    if (!dl.querySelector('dt')) return;
    var w = document.createElement('div'); w.innerHTML = gridHTML(dl);
    dl.replaceWith(w.firstElementChild);
  }
  /* data-sections: inside each matching container, every <h4> and what follows it (to the next
     h3/h4) folds into one row — the heading and its first sentence as a gist; open for the rest */
  var SECTIONS = CFG.sections || '';
  function sectionize(box) {
    if (box.dataset.tcs) return;
    box.dataset.tcs = '1';
    [].slice.call(box.querySelectorAll(':scope > h4')).forEach(function (h) {
      var body = [], n = h.nextElementSibling;
      while (n && !/^H[1-4]$/.test(n.tagName)) { body.push(n); n = n.nextElementSibling; }
      if (!body.length) return;
      var firstP = body.filter(function (x) { return x.tagName === 'P'; })[0];
      var list = body.filter(function (x) { return /^(DL|UL|OL)$/.test(x.tagName); })[0];
      var g = firstP ? (sentences(txt(firstP))[0] || '')
            : list && list.tagName === 'DL' ? [].map.call(list.querySelectorAll('dt'), txt).join(' · ')
            : list ? txt(list.querySelector('li')) : '';
      if (g.length > 120) g = g.slice(0, 118).replace(/\s+\S*$/, '') + ' …';
      var d = document.createElement('details'); d.className = 'tcb-sub';
      d.innerHTML = '<summary><b>' + h.innerHTML + '</b>' + (g ? '<span class="tcb-sub-gist">' + fmt(g) + '</span>' : '') + '</summary>';
      var inner = document.createElement('div'); inner.className = 'tcb-sub-body';
      body.forEach(function (x) { inner.appendChild(x); });
      d.appendChild(inner);
      if (inner.querySelector('table, svg, canvas, img, figure')) d.open = true;   // a table is not prose: leave it showing
      h.replaceWith(d);
    });
  }
  function foldAll(root) {
    if (!root.querySelectorAll) return;
    if (SECTIONS) (root.matches && root.matches(SECTIONS) ? [root] : []).concat([].slice.call(root.querySelectorAll(SECTIONS))).forEach(sectionize);
    if (!BRIEFS) return;
    var list = (root.matches && root.matches(BRIEFS) ? [root] : []).concat([].slice.call(root.querySelectorAll(BRIEFS)));
    list.forEach(function (n) {
      if (n.dataset.tcb) return;
      n.dataset.tcb = '1';
      if (n.matches('.verdict > p, .verdict > h1')) foldVerdict(n); else if (n.tagName === 'DL') foldDl(n); else foldNote(n);
    });
  }
  if (BRIEFS || SECTIONS) {
    var go = function () {
      foldAll(document.body);
      new MutationObserver(function (ms) {
        ms.forEach(function (m) { m.addedNodes.forEach(function (x) { if (x.nodeType === 1) foldAll(x); }); });
      }).observe(document.body, { childList: true, subtree: true });
    };
    if (document.body) go(); else document.addEventListener('DOMContentLoaded', go);
  }
  document.addEventListener('click', function (e) {
    var b = e.target.closest && e.target.closest('.tcb-tog');
    if (!b) return;
    var rest = b.previousElementSibling, open = rest.hidden;
    rest.hidden = !open; b.textContent = open ? 'less' : 'more'; b.setAttribute('aria-expanded', String(open));
    b.classList.toggle('tcb-open', open);
  });

  // console + sweeps, and the shared prose helpers guide_cards.js folds the ⓘ Guide with
  window.TipCards = { parse: parse, render: render, isPlain: isPlain, curated: curatedFor, host: HOST,
                      fmt: fmt, sentences: sentences, htmlSentences: htmlSentences, cutHTML: cutHTML,
                      foldable: foldable, li: li, esc: esc, cap1: cap1, gridHTML: gridHTML };
})();
