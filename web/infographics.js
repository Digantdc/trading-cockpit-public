/* ◧ INFOGRAPHICS — explanations drawn as small pictures instead of paragraphs (2026-11-20).
   Owner: "use Infographics where possible to explain anything on any tab". Resume file:
   state/INFOGRAPHICS_STATE.md · brief: state/briefs/infographics.md.

   Two halves:
   1. A KIT (window.IG) of hand-drawn HTML/SVG patterns, no libraries, every colour a skin
      token, so all 18 skins and both modes paint them with inks build_skins.py already checks:
        IG.flow(items)   worked-number / pipeline strip: boxes joined by − + = → (strings are operators)
        IG.meter(o)      range bar with labelled bands, a "you are here" dot and orange reference ticks
        IG.bars(rows)    labelled horizontal bars, numbers on the bars, optional orange reference line
        IG.howto(o)      annotated thumbnail: a small drawing with numbered pins + the matching notes
        IG.pair(a, b)    before → after (or this vs that) pair
        IG.fig(...)      the frame: a one-line plain-English caption over the picture
        IG.fold(...)     a "How to read" <details> whose open state survives repaints
   2. PASSES that hook the kit into a tab AFTER that tab renders (a MutationObserver, the
      guide_cards.js pattern), reading the numbers the page already shows. Zero edits to app.js
      or company.js. Each pass marks what it did with data-ig so it runs once per render.

   PUBLIC_ON gates the passes: false = only on a local dev host (127.0.0.1 / localhost) or with
   ?ig=1. Set true 2026-11-20 after the owner approved the pilot style. Remove the script tag and the css link to undo. */
(function () {
  'use strict';
  var PUBLIC_ON = true;                   // owner OK on the pilot style 2026-11-20: "Yes, roll it out"
  var H = location.hostname;
  var LOCAL = /^(127\.0\.0\.1|localhost|\[::1\])$/.test(H) || /\.(localhost|test)$/.test(H);
  var LIVE = PUBLIC_ON || LOCAL || /[?&]ig=1\b/.test(location.search);

  /* ───────────────────────────── helpers ───────────────────────────── */
  function esc(s) {
    return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c];
    });
  }
  function txt(el) { return el ? el.textContent.replace(/\s+/g, ' ').trim() : ''; }
  /* a number out of a printed figure: "−$29.1B" → -29.1, "+5.1pp" → 5.1, "25.8×" → 25.8 */
  function num(s) {
    if (s == null) return null;
    var m = String(s).replace(/[−–]/g, '-').replace(/,/g, '').match(/-?\d+(?:\.\d+)?/);
    return m ? parseFloat(m[0]) : null;
  }
  function clamp(x, a, b) { return Math.max(a, Math.min(b, x)); }
  function pct(v, min, max) { return max === min ? 50 : clamp((v - min) / (max - min) * 100, 0, 100); }
  function sg(v, d, unit) {
    if (v == null || !isFinite(v)) return '—';
    var s = Math.abs(v).toFixed(d == null ? 1 : d);
    return (v > 0 ? '+' : v < 0 ? '−' : '') + s + (unit || '');
  }
  function edge(x) { return x > 82 ? ' ig-edge-r' : x < 18 ? ' ig-edge-l' : ''; }   // labels near an end hang inward
  function tone(v) { return v > 0 ? 'pos' : v < 0 ? 'neg' : ''; }
  var OPS = { '-': '−', '−': '−', '+': '+', '=': '=', '>': '→', '→': '→', 'x': '×', '×': '×', '/': '÷', '÷': '÷' };

  /* ───────────────────────────── the kit ───────────────────────────── */
  /* a step box: {k: label, v: value (html ok), s: sub-line, tone: pos|neg|acc|ref|warn, cls, tip} */
  function step(it) {
    return '<span class="ig-st' + (it.tone ? ' ig-' + it.tone : '') + (it.cls ? ' ' + it.cls : '') + '"'
      + (it.tip ? ' data-tip="' + esc(it.tip) + '"' : '') + '>'
      + (it.k ? '<span class="ig-k">' + it.k + '</span>' : '')
      + '<span class="ig-v">' + (it.v == null ? '—' : it.v) + '</span>'
      + (it.s ? '<span class="ig-s">' + it.s + '</span>' : '') + '</span>';
  }
  /* items: step objects and operator strings; the box after "=" is the result (accent frame) */
  function flow(items, o) {
    o = o || {};
    var out = [], res = false;
    items.forEach(function (it) {
      if (typeof it === 'string') {
        var op = OPS[it] || it; res = op === '=';
        out.push('<span class="ig-op" aria-hidden="true">' + esc(op) + '</span>');
      } else {
        if (res && !it.cls) it = Object.assign({}, it, { cls: 'ig-res' });
        out.push(step(it)); res = false;
      }
    });
    return '<div class="ig-flow' + (o.cls ? ' ' + o.cls : '') + '"' + (o.label ? ' role="img" aria-label="' + esc(o.label) + '"' : '') + '>'
      + (o.lead ? '<span class="ig-lead">' + o.lead + '</span>' : '') + out.join('') + '</div>';
  }
  /* o: {min, max, value, vlab, bands:[{to, label, tone}], marks:[{v, label}], lo, hi, cap, flip}
     bands run from min upward; marks are orange reference ticks (median, gate); flip = draw high→low */
  function meter(o) {
    var min = o.min, max = o.max, P = function (v) { var p = pct(v, min, max); return o.flip ? 100 - p : p; };
    var bands = '', prev = min;
    (o.bands || []).forEach(function (b) {
      var a = P(prev), z = P(b.to), l = Math.min(a, z), w = Math.abs(z - a);
      bands += '<span class="ig-band' + (b.tone ? ' ig-' + b.tone : '') + '" style="left:' + l.toFixed(2) + '%;width:' + w.toFixed(2) + '%">'
        + (b.label ? '<em>' + b.label + '</em>' : '') + '</span>';
      prev = b.to;
    });
    var marks = (o.marks || []).map(function (m) {
      var x = P(m.v);
      return '<span class="ig-mark' + edge(x) + '" style="left:' + x.toFixed(2) + '%"><em>' + (m.label || '') + '</em></span>';
    }).join('');
    var dx = (o.value == null || !isFinite(o.value)) ? null : P(o.value);
    var dot = dx == null ? '' : '<span class="ig-dot' + edge(dx) + '" style="left:' + dx.toFixed(2) + '%"><em>' + (o.vlab || esc(o.value)) + '</em></span>';
    return '<div class="ig-meter' + (o.cls ? ' ' + o.cls : '') + '">'
      + (o.k ? '<span class="ig-mk">' + o.k + '</span>' : '')
      + '<span class="ig-track">' + bands + marks + dot + '</span>'
      + ((o.lo || o.hi) ? '<span class="ig-ends"><span>' + (o.lo || '') + '</span><span>' + (o.hi || '') + '</span></span>' : '')
      + '</div>';
  }
  /* rows: [{k, v (number), lab (printed), tone, tag}] · o: {max, ref:{v,label}, unit} */
  function bars(rows, o) {
    o = o || {};
    var max = o.max || Math.max.apply(null, rows.map(function (r) { return Math.abs(r.v || 0); }).concat([1e-9]));
    var ref = o.ref ? '<span class="ig-bref" style="left:' + pct(o.ref.v, 0, max).toFixed(2) + '%"><em>' + (o.ref.label || '') + '</em></span>' : '';
    return '<div class="ig-bars">' + rows.map(function (r) {
      var w = pct(Math.abs(r.v || 0), 0, max);
      return '<div class="ig-br"><span class="ig-bk">' + r.k + '</span><span class="ig-bt">'
        + '<i class="' + (r.tone ? 'ig-' + r.tone : '') + (r.dash ? ' ig-dash' : '') + '" style="width:' + w.toFixed(2) + '%"></i>'
        + '<b class="ig-bl' + (w > 78 ? ' ig-bl-in' : '') + '" style="' + (w > 78 ? 'right:' + (100 - w).toFixed(2) : 'left:' + w.toFixed(2)) + '%">'
        + (r.lab != null ? r.lab : esc(r.v)) + '</b>' + ref + '</span>'
        + (r.tag ? '<span class="ig-btag">' + r.tag + '</span>' : '') + '</div>';
    }).join('') + '</div>';
  }
  /* o: {thumb: html (position:relative box), pins:[{x, y}] in % of the thumb, notes:[html]} */
  function howto(o) {
    var pins = (o.pins || []).map(function (p, i) {
      return '<span class="ig-pin" style="left:' + p.x + '%;top:' + p.y + '%">' + (i + 1) + '</span>';
    }).join('');
    var notes = (o.notes || []).map(function (n, i) {
      return '<li><span class="ig-pin ig-pin-l">' + (i + 1) + '</span><span>' + n + '</span></li>';
    }).join('');
    return '<div class="ig-howto"><div class="ig-thumb">' + o.thumb + pins + '</div><ol class="ig-notes">' + notes + '</ol></div>';
  }
  /* a: {t: title, b: body html, tone} — the arrow says "becomes" unless o.vs */
  function pair(a, b, o) {
    o = o || {};
    function pane(x) {
      return '<div class="ig-pane' + (x.tone ? ' ig-' + x.tone : '') + '"><div class="ig-pt">' + x.t + '</div><div class="ig-pb">' + x.b + '</div></div>';
    }
    return '<div class="ig-pair">' + pane(a) + '<span class="ig-op ig-pair-op" aria-hidden="true">' + (o.vs ? 'vs' : '→') + '</span>' + pane(b) + '</div>';
  }
  function fig(cap, body, o) {
    o = o || {};
    return '<figure class="ig-fig' + (o.cls ? ' ' + o.cls : '') + '">'
      + (o.title ? '<div class="ig-title">' + o.title + '</div>' : '')
      + (cap ? '<figcaption class="ig-cap">' + cap + '</figcaption>' : '') + body + '</figure>';
  }
  function chip(t, tn) { return '<span class="ig-chip' + (tn ? ' ig-' + tn : '') + '">' + t + '</span>'; }
  var OPEN = new Set();
  function fold(label, inner, key, cls) {
    return '<details class="ig-fold' + (cls ? ' ' + cls : '') + '" data-ig-key="' + esc(key || label) + '"' + (OPEN.has(key || label) ? ' open' : '') + '>'
      + '<summary>' + label + '</summary><div class="ig-fold-b">' + inner + '</div></details>';
  }
  document.addEventListener('toggle', function (e) {
    var d = e.target;
    if (!d || !d.classList || !d.classList.contains('ig-fold')) return;
    var k = d.getAttribute('data-ig-key');
    if (d.open) OPEN.add(k); else OPEN.delete(k);
  }, true);
  /* keep every original word one click away: the prose a picture now carries moves behind "Full text" */
  function keepText(html, label) {
    return '<details class="ig-text"><summary>' + (label || 'Full text') + '</summary><div class="ig-text-b">' + html + '</div></details>';
  }

  /* ── promoted from ig_tabs.js 2026-11-21: diverging bars · interval strip · split bar · ★/⚠ panes ── */
  /* diverging bars around a zero line: rows [{k, v, lab, tone, s}] · o {max, axis:[left, right]} ·
     the number sits on the zero side, so it never runs off the end of a long bar */
  function dbars(rows, o) {
    o = o || {};
    var max = o.max || Math.max.apply(null, rows.map(function (r) { return Math.abs(r.v || 0); }).concat([1e-9]));
    return '<div class="ig-db">' + rows.map(function (r) {
      var w = Math.min(48, Math.abs(r.v || 0) / max * 48), neg = r.v < 0, t = r.tone || tone(r.v) || 'nil';
      return '<div class="ig-dbr"><span class="ig-dbk">' + r.k + '</span><span class="ig-dbt"><i class="ig-dbz"></i>'
        + '<i class="ig-dbb ig-' + t + '" style="' + (neg ? 'right' : 'left') + ':50%;width:' + w.toFixed(2) + '%"></i>'
        + '<b class="ig-dbl ' + (neg ? 'ig-dbl-n' : 'ig-dbl-p') + '">' + r.lab + '</b></span>'
        + (r.s ? '<span class="ig-dbs">' + r.s + '</span>' : '') + '</div>';
    }).join('') + (o.axis ? '<div class="ig-dbax"><span>' + o.axis[0] + '</span><span>' + o.axis[1] + '</span></div>' : '') + '</div>';
  }
  /* an estimate with its interval against a zero baseline: rows [{k, v, lo, hi, lab, tone, s}] · o {min, max, zero} */
  function ci(rows, o) {
    var P = function (v) { return pct(v, o.min, o.max); }, z = P(0);
    return '<div class="ig-ci">' + rows.map(function (r) {
      var t = r.tone || (r.lo > 0 ? 'pos' : r.hi < 0 ? 'neg' : 'nil');
      var w = r.lo != null ? '<i class="ig-ciw ig-' + t + '" style="left:' + P(r.lo).toFixed(2) + '%;width:' + (P(r.hi) - P(r.lo)).toFixed(2) + '%"></i>' : '';
      return '<div class="ig-cir"><span class="ig-cik">' + r.k + '</span><span class="ig-cit"><i class="ig-ciz" style="left:' + z.toFixed(2) + '%"></i>' + w
        + '<i class="ig-cid ig-' + t + '" style="left:' + P(r.v).toFixed(2) + '%"></i></span><b class="ig-civ">' + r.lab + '</b>'
        + (r.s ? '<span class="ig-cis">' + r.s + '</span>' : '') + '</div>';
    }).join('') + '<div class="ig-ciax"><span>' + sg(o.min, 0) + '</span><span class="ig-ciax0" style="left:' + z.toFixed(2) + '%">0 = ' + (o.zero || 'baseline') + '</span><span>' + sg(o.max, 0) + '</span></div></div>';
  }
  /* a 100% split bar per row: rows [{k, segs:[{w: share %, lab, tone: pos|neg|mid|acc|warn}], s, ref}] ·
     o {key:[{tone, label}]} · the first segment's label hugs the left end, the last one's the right end */
  function split(rows, o) {
    o = o || {};
    return '<div class="ig-sp">' + rows.map(function (r) {
      return '<div class="ig-spr' + (r.ref ? ' ig-spref' : '') + '"><span class="ig-spk">' + r.k + '</span><span class="ig-spt">'
        + r.segs.map(function (g) {
          return '<i class="ig-' + (g.tone || 'mid') + '" style="width:' + clamp(g.w || 0, 0, 100).toFixed(2) + '%">' + (g.lab ? '<b>' + g.lab + '</b>' : '') + '</i>';
        }).join('') + '</span><span class="ig-sps">' + (r.s || '') + '</span></div>';
    }).join('') + (o.key ? '<div class="ig-spkey">' + o.key.map(function (k) {
      return '<span class="ig-sw ig-' + k.tone + '"></span> ' + k.label;
    }).join(' ') + '</div>' : '') + '</div>';
  }
  /* ★ held up vs ⚠ tested, no edge — items [{k, v, s}] */
  function vlist(items) {
    return '<ul class="ig-vl">' + items.map(function (it) {
      return '<li><span class="ig-vk">' + it.k + '</span>' + (it.v ? ' <b class="ig-vv">' + it.v + '</b>' : '') + (it.s ? '<span class="ig-vs">' + it.s + '</span>' : '') + '</li>';
    }).join('') + '</ul>';
  }
  function vpair(held, none, o) {
    o = o || {};
    return pair({ t: o.ht || '★ Use these', b: vlist(held), tone: 'held' }, { t: o.nt || '⚠ Tested — no measured edge', b: vlist(none), tone: 'none' }, { vs: true });
  }

  var IG = window.IG = {
    esc: esc, num: num, sg: sg, flow: flow, meter: meter, bars: bars, howto: howto, pair: pair,
    fig: fig, chip: chip, fold: fold, keepText: keepText,
    dbars: dbars, ci: ci, split: split, vlist: vlist, vpair: vpair, live: LIVE, PUBLIC_ON: PUBLIC_ON, passes: [],
  };

  /* ───────────────────────────── passes ───────────────────────────── */
  /* pass(name, selector, fn): fn(el) runs once per freshly rendered el; return false to retry later */
  IG.pass = function (name, sel, fn) { IG.passes.push({ name: name, sel: sel, fn: fn }); schedule(); };
  var timer = 0, running = false;
  function run() {
    timer = 0; running = true;
    try {
      IG.passes.forEach(function (p) {
        var list = document.querySelectorAll(p.sel);
        for (var i = 0; i < list.length; i++) {
          var el = list[i];
          if (el.getAttribute('data-ig') === p.name) continue;
          try { if (p.fn(el) !== false) el.setAttribute('data-ig', p.name); }
          catch (e) { el.setAttribute('data-ig', p.name); console.error('infographics ' + p.name, e); }
        }
      });
    } finally { running = false; }
  }
  function schedule() { if (LIVE && !timer) timer = setTimeout(run, 140); }
  if (LIVE) {
    new MutationObserver(function () { if (!running) schedule(); })
      .observe(document.body, { childList: true, subtree: true });
    if (document.readyState !== 'loading') schedule(); else document.addEventListener('DOMContentLoaded', schedule);
  }

  /* ═══ PILOT 1 · Company ▸ Financials ▸ "How the steps are built" ═══
     The waterfall's own columns, written out as the sums they are: Revenue − cost of revenue =
     gross profit, and so on, in this company's money. Reported lines are solid; lines worked
     out as the gap between two reported ones are dashed. */
  function wfCols(wf) {
    return [].slice.call(wf.querySelectorAll(':scope > .col')).map(function (c) {
      var t = c.getAttribute('title') || '';
      var kind = c.classList.contains('tot') ? 'tot' : c.classList.contains('end') ? 'end' : c.classList.contains('out') ? 'out' : 'in';
      return {
        name: txt(c.querySelector('.n')), share: txt(c.querySelector('.v b')), amt: txt(c.querySelector('.v em')), kind: kind,
        gap: /\([^)]*\s[−-]\s[^)]*:/.test(t),          // "(revenue − gross profit: …)" = worked out, not reported
      };
    });
  }
  IG.pass('fin-steps', '.fin-wf-cap details.cv-more', function (d) {
    var cap = d.closest('.fin-wf-cap'), wf = cap && cap.previousElementSibling;
    if (!wf || !wf.classList.contains('fin-wf')) return false;
    var cols = wfCols(wf);
    if (cols.length < 3) return false;
    var lines = [], cur = null, anyGap = false;
    cols.forEach(function (c) {
      var box = { k: esc(c.name), v: esc(c.amt.replace(/^[−-]/, '')), s: esc(c.share.replace(/^[−-]/, '')) + ' of revenue' };
      if (c.kind === 'tot' || c.kind === 'end') {
        box.tone = c.kind === 'end' ? 'acc' : '';
        if (cur) { cur.push('=', box); lines.push(cur); }
        cur = [Object.assign({}, box, { cls: 'ig-carry' })];
      } else if (cur) {
        if (c.gap) { box.cls = 'ig-gap'; anyGap = true; }
        box.tone = c.kind === 'out' ? '' : 'pos';
        cur.push(c.kind === 'out' ? '−' : '+', box);
      }
    });
    if (!lines.length) return false;
    var memo = cap.querySelector('.fin-wf-memo'), side = '';
    if (memo) {
      var mt = txt(memo), eb = txt(memo.querySelector('b')), da = (mt.match(/\+\s*(\S+)\s+depreciation/) || [])[1];
      var oi = cols.filter(function (c) { return /operating income/i.test(c.name); })[0];
      if (eb && da && oi) {
        side = '<div class="ig-sub">For reference only, never a bar</div>' + flow([
          { k: 'Operating income', v: esc(oi.amt) }, '+', { k: 'Depreciation &amp; amortisation', v: esc(da) }, '=',
          { k: 'EBITDA', v: esc(eb), cls: 'ig-res ig-outline' },
        ]);
      }
    }
    var body = lines.map(function (l) { return flow(l); }).join('') + side
      + '<div class="ig-legend">' + chip('solid', '') + ' reported by the company'
      + (anyGap ? ' &nbsp; ' + chip('dashed', 'gapc') + ' worked out as the gap between two reported lines' : '') + '</div>';
    var b = d.querySelector(':scope > .cv-more-b') || d;
    var keep = [].slice.call(b.children);
    var orig = keep.map(function (p) { return p.outerHTML; }).join('');
    keep.forEach(function (p) { p.remove(); });
    b.insertAdjacentHTML('beforeend', fig('Each line is one sum, left to right, in this company’s own money. The bars above draw the same sums as a share of revenue.', body, { cls: 'ig-fin-steps' })
      + (orig ? '<p class="ig-why">EBITDA sits outside the chain because companies book depreciation in different places: inside cost of revenue for miners, cloud firms, utilities and railroads, inside running costs for others.</p>' + keepText(orig) : ''));
  });

  /* ═══ PILOT 1b · Company ▸ Financials ▸ "From revenue to cash" ▸ "How to read" ═══
     An annotated copy of three of the chart's own rows (Revenue, the EBITDA outline, a line
     with no history), then flow vs balance as a pair. */
  IG.pass('fin-read', '.fin-flow-note details.cv-more', function (d) {
    var sec = d.closest('.fin-flow');
    if (!sec) return false;
    var rows = [].slice.call(sec.querySelectorAll('.fin-flow-r'));
    if (!rows.length) return false;
    function row(re) { return rows.filter(function (r) { return re.test(txt(r.querySelector('.l'))); })[0]; }
    var rev = row(/^Revenue$/), memo = sec.querySelector('.fin-flow-r.memo'), nh = rows.filter(function (r) { return txt(r.querySelector('.c')) === '—'; })[0];
    var fcf = row(/^Free cash flow$/);
    var keys = [].slice.call(sec.querySelectorAll('.fin-flow-key span')).map(txt);
    var curL = (keys[0] || 'This period'), prevL = (keys[1] || 'year earlier').replace(/\s*\(shaded\)/, '');
    /* the row's own bar geometry, re-drawn small; pins sit at the END of the bar they explain */
    function geo(i) {
      var st = i.getAttribute('style') || '', l = num((st.match(/left:\s*([\d.]+)/) || [])[1]) || 0, w = num((st.match(/width:\s*([\d.]+)/) || [])[1]) || 0;
      return { l: l, w: w, st: st, cls: i.className };
    }
    function pin(n, x, cls) { return '<span class="ig-pin ' + (cls || '') + '"' + (x != null ? ' style="left:' + clamp(x, 2, 98).toFixed(1) + '%"' : '') + '>' + n + '</span>'; }
    function mini(r, lab, pins) {
      if (!r) return '';
      pins = pins || {};
      var is = [].slice.call(r.querySelectorAll('.t i')).map(geo);
      var solid = is.filter(function (g) { return !/\bgh\b/.test(g.cls); })[0], ghost = is.filter(function (g) { return /\bgh\b/.test(g.cls); })[0];
      var bars = is.map(function (g) { return '<i class="' + esc(g.cls) + '" style="' + esc(g.st) + '"></i>'; }).join('');
      if (pins.solid && solid) bars += pin(pins.solid, solid.l + solid.w, 'ig-pin-bar');
      if (pins.ghost && ghost) bars += pin(pins.ghost, ghost.l + ghost.w, 'ig-pin-gh');
      var n = r.querySelector('.n'), v = n ? txt(n.querySelector('b') || n) : '', c = txt(r.querySelector('.c'));
      return '<div class="ig-fr' + (r.classList.contains('memo') ? ' memo' : '') + '"><span class="ig-fl">' + esc(lab || txt(r.querySelector('.l'))) + '</span>'
        + '<span class="ig-ft">' + bars + '</span><span class="ig-fn">' + esc(v) + '</span>'
        + '<span class="ig-fc">' + (pins.chg ? pin(pins.chg, null, 'ig-pin-in') : '') + esc(c) + '</span></div>';
    }
    if (!rev) return false;
    var notes = [], k = 0, P = {};
    function add(key, html) { notes.push(html); P[key] = ++k; }
    add('solid', '<b>Solid bar</b> = ' + esc(curL) + '. Width is a share of this period’s revenue, so every row is on one scale.');
    if (rev.querySelector('.t i.gh')) add('ghost', '<b>Shaded bar</b> = ' + esc(prevL) + ', drawn on the <b>same</b> scale: a shorter shade means the line has grown.');
    add('chg', '<b>Right column</b> = change on ' + esc(prevL) + '. Green is the good direction for that line.');
    var memoPins = {};
    if (memo) { add('memo', '<b>Outline bar</b> = EBITDA, for reference only, never a step: companies book depreciation in different places.'); memoPins.solid = P.memo; }
    var nhPins = {};
    if (nh) { add('nh', '<b>“—”</b> = TradingView keeps no history for that line, so there is nothing to compare.'); nhPins.chg = P.nh; }
    var thumb = '<div class="ig-fthumb">' + mini(rev, null, { solid: P.solid, ghost: P.ghost, chg: P.chg }) + mini(memo, 'EBITDA', memoPins) + mini(nh, null, nhPins) + '</div>';
    var fv = fcf ? txt(fcf.querySelector('.n b') || fcf.querySelector('.n')) : '';
    var flowVsBal = pair(
      { t: 'Free cash flow' + (fv ? ' <b>' + esc(fv) + '</b>' : ''), b: '<span class="ig-tl"><i class="ig-span"></i></span><span class="ig-s">a <b>flow</b>: what the whole year produced</span>' },
      { t: 'Net cash', b: '<span class="ig-tl"><i class="ig-pt-end"></i></span><span class="ig-s">a <b>balance</b> on one day: cash minus debt at the period end</span>' },
      { vs: true });
    var b = d.querySelector(':scope > .cv-more-b') || d;
    var keep = [].slice.call(b.children);
    var orig = keep.map(function (p) { return p.outerHTML; }).join('');
    keep.forEach(function (p) { p.remove(); });
    b.insertAdjacentHTML('beforeend',
      fig('Three of the rows above, labelled.', howto({ thumb: thumb, notes: notes }), { cls: 'ig-fin-read' })
      + fig('Why free cash flow and net cash need not match', flowVsBal)
      + '<p class="ig-why">Buybacks come only as a 12-month total, so this view keeps them inside financing. The Trailing 12m view splits them out.</p>'
      + (orig ? keepText(orig) : ''));
  });

  /* ═══ PILOT 2 · Macro ▸ Market × sector grid ═══
     One real cell, read three ways (Value · vs World · Rank), and the shading scale with that
     cell on it. Numbers come from the grid's own cells; direction ("which side is better") is
     read off the grid's own green/red shading, so it works for every metric in the picker. */
  function cellInfo(td) {
    var tip = td.getAttribute('data-tip') || '';
    var m = tip.split(' · ');
    var vsw = tip.match(/vs world\s+([^·]+)/);
    var bg = td.style.background || td.style.backgroundColor || '';
    var rgba = bg.match(/rgba?\(([\d.]+),\s*([\d.]+),\s*([\d.]+)(?:,\s*([\d.]+))?/);
    var g = 0;
    if (rgba) { var a = rgba[4] == null ? 1 : +rgba[4]; g = (+rgba[2] > +rgba[1] ? 1 : -1) * a; }
    return {
      td: td, market: m[0] || '', sector: m[1] || '', v: num(txt(td)), vt: txt(td),
      w: vsw ? num(vsw[1]) : null, wt: vsw ? vsw[1].trim() : '', names: (tip.match(/·\s*([\d,]+)\s+names/) || [])[1] || '', green: g,
    };
  }
  IG.pass('macro-grid', '.ctry-viz-head', function (head) {
    var viz = head.closest('.ctry-viz'), tbl = viz && viz.querySelector('table.ctry-grid');
    if (!tbl) return false;
    var mode = head.querySelector('[data-cgridv].active');
    var trs = [].slice.call(tbl.tBodies[0] ? tbl.tBodies[0].rows : []);
    var cells = [];
    trs.forEach(function (tr, ri) {
      [].slice.call(tr.cells).forEach(function (td, ci) {
        if (td.getAttribute('data-tip') && / · /.test(td.getAttribute('data-tip')) && num(txt(td)) != null) {
          var c = cellInfo(td); c.ri = ri; c.ci = ci; cells.push(c);
        }
      });
    });
    if (cells.length < 6) return false;
    var sel = head.querySelector('select'), metric = sel ? txt(sel.options[sel.selectedIndex]) : 'this metric';
    var modeNow = mode ? txt(mode) : 'Value';
    /* direction: do greener cells hold lower or higher values? (sign of the value–green covariance) */
    var mv = cells.reduce(function (s, c) { return s + c.v; }, 0) / cells.length, cov = 0;
    cells.forEach(function (c) { cov += (c.v - mv) * c.green; });
    var lowBetter = cov < 0;
    var vals = cells.map(function (c) { return c.v; }).sort(function (a, b) { return a - b; });
    var q = function (p) { return vals[Math.min(vals.length - 1, Math.max(0, Math.round(p * (vals.length - 1))))]; };
    var lo = q(0.05), hi = q(0.95), mid = q(0.5);
    /* the example: in the first four markets, a well-populated cell (≥20 names, inside the 5–95% range)
       that sits furthest from its world figure — a typical cell with a clear story, never an outlier */
    var pool = cells.filter(function (c) { return c.ri < 4 && c.w != null && num(c.names) >= 20 && c.v >= lo && c.v <= hi; });
    if (!pool.length) pool = cells.filter(function (c) { return c.ri < 4 && c.w != null; });
    if (!pool.length) pool = cells;
    var ex = pool.reduce(function (b, c) { return (c.w != null && (!b || Math.abs(c.v - c.w) > Math.abs(b.v - b.w))) ? c : b; }, null) || cells[0];
    var col = cells.filter(function (c) { return c.ci === ex.ci; });
    var sorted = col.slice().sort(function (a, b) { return lowBetter ? a.v - b.v : b.v - a.v; });
    var rank = sorted.indexOf(ex) + 1;
    var unit = (ex.vt.match(/[×%x]|pp|bp/) || [''])[0];
    var dec = (String(ex.vt).split('.')[1] || '').replace(/\D.*/, '').length;
    var diff = ex.w != null ? ex.v - ex.w : null;
    var better = diff == null ? '' : ((lowBetter ? diff < 0 : diff > 0) ? 'pos' : 'neg');
    var exLab = esc(ex.market) + ' × ' + esc(ex.sector);
    var three = flow([
      { k: 'Value', v: esc(ex.vt), s: exLab + (ex.names ? ' · ' + esc(ex.names) + ' names' : ''), tone: 'acc' },
      '>',
      { k: 'vs World', v: '<span class="' + better + '">' + sg(diff, dec, unit) + '</span>', s: esc(ex.vt) + ' − world ' + esc(ex.wt) + ' (same industry, every market)' },
      '>',
      { k: 'Rank', v: '#' + rank + ' <small>of ' + col.length + '</small>', s: 'down the ' + esc(ex.sector) + ' column · #1 = ' + (lowBetter ? 'lowest' : 'highest') },
    ], { label: 'One cell read three ways' });
    var scale = meter({
      min: lo, max: hi, value: clamp(ex.v, lo, hi), vlab: esc(ex.vt) + ' ' + esc(ex.market),
      flip: !lowBetter,
      bands: [{ to: mid, tone: lowBetter ? 'pos' : 'neg', label: '' }, { to: hi, tone: lowBetter ? 'neg' : 'pos', label: '' }],
      marks: [{ v: mid, label: 'middle of this grid ' + mid.toFixed(dec) + unit }],
      lo: '◀ greener = better', hi: 'redder = worse ▶',
    });
    var notes = [
      '<b>One cell</b> = one industry inside one market, added up as if it were one company.',
      '<b>Shading</b> compares the cell with the middle of <b>this grid</b> only. The filters and cuts in the table below do not move it.',
      '<b>vs World</b> takes away the industry: the cell minus the same industry with every market pooled. What is left is the country effect.',
      '<b>Rank</b> runs down a column: the best market for that industry on ' + esc(metric) + '. “Best” follows the metric, so a cheap P/E ranks first.',
    ];
    var body = fig('One real cell, read the three ways the switches offer (you are on <b>' + esc(modeNow) + '</b>):', three)
      + fig('Where that cell sits on this grid’s shading', scale)
      + '<ul class="ig-plain">' + notes.map(function (n) { return '<li>' + n + '</li>'; }).join('') + '</ul>';
    var sig = [metric, modeNow, ex.market, ex.sector, ex.vt, rank, col.length].join('|');
    var host = head.parentElement.querySelector(':scope > .ig-fold.ig-macro');
    if (host && host.getAttribute('data-sig') === sig) return false;
    if (host) host.remove();
    head.insertAdjacentHTML('afterend', fold('◧ How to read this grid — ' + esc(metric), body, 'macro-grid', 'ig-macro'));
    var nf = head.nextElementSibling; if (nf) nf.setAttribute('data-sig', sig);
    return false;
  });

  /* ═══ PILOT 3 · Markets ▸ ⓘ Guide ═══
     How a row's momentum numbers are made, worked on the first name in the table: the return
     blend → percentile in its market (Mom Score, with the tier bands) and in its sector (Mom Sec);
     RS Sec and RS Mkt as two subtractions; Accel as one. */
  function marketsRow() {
    var tbl = [].slice.call(document.querySelectorAll('table.scanner')).filter(function (t) { return t.offsetParent && t.tHead && /Mom Score/.test(t.tHead.textContent); })[0];
    if (!tbl) return null;
    var hr = tbl.tHead.rows[tbl.tHead.rows.length - 1];
    var names = [].slice.call(hr.cells).map(function (c) { return txt(c).replace(/[ⓘ▾★]/g, '').trim(); });
    var tr = [].slice.call(tbl.tBodies[0].rows).filter(function (r) { return r.cells.length >= 20 && r.offsetParent; })[0];
    if (!tr) return null;
    function get(lab) {
      for (var i = 0; i < names.length; i++) {
        var nm = names[i];
        if (nm === lab || (nm.length > lab.length && nm.slice(-lab.length) === lab && /[a-z]/.test(nm.charAt(nm.length - lab.length - 1)))) {
          var td = tr.cells[i]; return td ? txt(td) : null;
        }
      }
      return null;
    }
    var o = {
      sym: get('Symbol'), name: get('Name'), sector: get('Sector'), m1: get('1M'), m3: get('3M'), m6: get('6M'),
      ms: get('Mom Score'), msec: get('Mom Sec'), rss: get('RS Sec'), rsm: get('RS Mkt'), acc: get('Accel'),
    };
    return (o.sym && o.ms) ? o : null;
  }
  IG.pass('guide-markets', '#metric-guide', function (g) {
    var t = g.querySelector(':scope > .block-title');
    if (!t || !/^markets\b/i.test(txt(t))) return false;           // other tabs: nothing (yet)
    if (g.querySelector(':scope > .ig-guide')) return false;
    var r = marketsRow(), ex = !r;
    if (ex) r = { sym: 'Example', sector: 'its sector', m1: '+6.0%', m3: '+18.0%', m6: '+24.0%', ms: '84', msec: '91', rss: '+3.5', rsm: '+4.8', acc: '+25' };
    var sym = esc((r.sym || '').replace(/^[☆★\s]+/, ''));
    var m1 = num(r.m1), m3 = num(r.m3), m6 = num(r.m6), ms = num(r.ms), msec = num(r.msec), rss = num(r.rss), rsm = num(r.rsm), acc = num(r.acc);
    var blend = (m1 != null && m3 != null && m6 != null) ? 0.3 * m1 + 0.4 * m3 + 0.3 * m6 : null;
    var s1 = flow([
      { k: '1M return', v: sg(m1, 1, '%'), s: '× 30%' }, '+', { k: '3M return', v: sg(m3, 1, '%'), s: '× 40%' }, '+',
      { k: '6M return', v: sg(m6, 1, '%'), s: '× 30%' }, '=', { k: 'Blend', v: sg(blend, 1, '%'), s: 'one number per name' },
    ]);
    var tiers = [{ to: 20, label: 'laggard', tone: 'neg' }, { to: 40, label: 'weak', tone: 'negl' }, { to: 60, label: 'neutral', tone: '' },
      { to: 80, label: 'strong', tone: 'posl' }, { to: 100, label: 'leader', tone: 'pos' }];
    var m = meter({ k: 'Mom Score <small>vs every name in its market</small>', min: 0, max: 100, value: ms, vlab: sym + ' ' + esc(r.ms), bands: tiers, lo: '0 weakest', hi: '100 strongest' })
      + (msec != null ? meter({ k: 'Mom Sec <small>vs its own sector only</small>', min: 0, max: 100, value: msec, vlab: sym + ' ' + esc(r.msec), bands: tiers.map(function (b) { return { to: b.to, tone: b.tone }; }), lo: '0', hi: '100' }) : '');
    var secMed = (m1 != null && rss != null) ? m1 - rss : null, mktMed = (m1 != null && rsm != null) ? m1 - rsm : null;
    var s3 = flow([{ k: 'Its 1M return', v: sg(m1, 1, '%') }, '−', { k: 'Sector median', v: sg(secMed, 1, '%') }, '=', { k: 'RS Sec', v: '<span class="' + tone(rss) + '">' + sg(rss, 1, 'pp') + '</span>', s: rss >= 0 ? 'leading its sector' : 'lagging its sector' }])
      + flow([{ k: 'Its 1M return', v: sg(m1, 1, '%') }, '−', { k: 'Market median', v: sg(mktMed, 1, '%') }, '=', { k: 'RS Mkt', v: '<span class="' + tone(rsm) + '">' + sg(rsm, 1, 'pp') + '</span>', s: rsm >= 0 ? 'beating its market' : 'trailing its market' }]);
    var s4 = flow([{ k: '2-week strength', v: '85th', s: 'percentile in its market' }, '−', { k: '1-month strength', v: '60th', s: 'percentile in its market' }, '=',
      { k: 'Accel', v: '+25', s: 'strength picking up now' }]) + (acc != null && !ex ? '<div class="ig-sub">' + sym + ' today: Accel <b class="' + tone(acc) + '">' + sg(acc, 0) + '</b>, ' + (acc >= 0 ? 'picking up' : 'cooling') + '. Accel describes; tested 2016–2026, it did not forecast the next 1–2 weeks.</div>' : '');
    var who = ex ? 'an example name' : '<b>' + sym + '</b>' + (r.sector ? ' (' + esc(r.sector) + ')' : '') + ', the first row of the table';
    var html = '<div class="ig-guide">' + fig('How a row’s momentum numbers are made, worked on ' + who + '.',
      '<div class="ig-steps">'
      + '<div class="ig-stp"><span class="ig-n">1</span>' + s1 + '</div>'
      + '<div class="ig-stp"><span class="ig-n">2</span><div class="ig-col">' + m + '<div class="ig-sub">Same blend, two yardsticks: high Mom Sec beside a middling Mom Score = a sector leader the market has not repriced yet.</div></div></div>'
      + '<div class="ig-stp"><span class="ig-n">3</span><div class="ig-col">' + s3 + '<div class="ig-sub">RS Mkt − RS Sec = how far the whole sector leads its market.</div></div></div>'
      + '<div class="ig-stp"><span class="ig-n">4</span><div class="ig-col">' + s4 + '</div></div>'
      + '</div>', { title: 'The momentum columns in one picture' }) + '</div>';
    var pb = g.querySelector(':scope > .guide-pb');
    (pb || t).insertAdjacentHTML('afterend', html);
    return false;                                                  // #metric-guide outlives renders: re-check every time
  });
})();
