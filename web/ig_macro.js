/* ◧ INFOGRAPHICS · macro — Macro faces, macro charts, Seasonality, curve views, and Home (rollout lane, 2026-11-20).
   Passes for this area on top of the kit in web/infographics.js (window.IG: flow · meter · bars · howto · pair ·
   fig · fold · keepText · pass). Hook-in only: reads what the tab already rendered, never edits the tab's module.
   Resume: state/INFOGRAPHICS_STATE.md. Remove the script tag + css link in index.html to undo this file alone.

   Passes (each reads numbers the page already shows; nothing is fetched):
     macro-board-how   Commodities / Crypto board ▸ "How to read this board" / "How this board is built"
     macro-fx-board    FX ▸ Currency board ▸ new fold "How to read the currency board" (one row as dots)
     macro-fx-money    FX ▸ Summary ▸ "What currencies did to your markets" ▸ fold "How “In S$” is worked out"
     macro-flags       Risk gauges ▸ Summary ▸ the six risk-flag tiles ▸ fold "How to read the risk flags"
     macro-charts-how  Macro ▸ Charts ▸ "How to read" (strip + scatter thumbnails from the drawn SVG)
     season-how        Seasonality ▸ every "How to read" fold: the label rule + this page's counts per label
     curve-pair        Risk gauges ▸ Instruments ▸ US Treasury curve ▸ fold "Steeper or flatter, drawn"
     guide-macro       ⓘ Guide pictures for the FX, Risk gauges (Macro Dashboard), Commodities and Crypto faces
     home-routine      Home ▸ guide ▸ "A five-minute routine" as a flow strip + the sleeve split bar
     home-world        Home ▸ World board ▸ fold "How to read a market tile" (+ breadth meters)
     home-heat         Home ▸ Where money is rotating ▸ fold "How to read the heat map"
     home-edge         Home ▸ Options ▸ Strategy Board band ▸ fold "P(emp) − P(model) in one row"
     home-track        Home ▸ Track record ▸ fold "Against a coin flip"
   Local patterns (candidates for promotion into the kit): dots() several numbered dots on one track,
   lineSvg() a small line chart for curves, stack() a split bar, tileThumb() a cloned real tile with pins. */
(function () {
  'use strict';
  var IG = window.IG;
  if (!IG || !IG.pass) return;
  var esc = IG.esc, num = IG.num, sg = IG.sg;

  /* ───────────────────────────── helpers ───────────────────────────── */
  function txt(el) { return el ? el.textContent.replace(/\s+/g, ' ').trim() : ''; }
  function clamp(x, a, b) { return Math.max(a, Math.min(b, x)); }
  function pct(v, min, max) { return max === min ? 50 : clamp((v - min) / (max - min) * 100, 0, 100); }
  function edge(x) { return x > 82 ? ' ig-edge-r' : x < 18 ? ' ig-edge-l' : ''; }
  function ink(v) { return v > 0 ? 'ig-mac-pos' : v < 0 ? 'ig-mac-neg' : ''; }
  function fin(v) { return v != null && isFinite(v); }
  function tileBy(root, re) {
    return [].slice.call(root.querySelectorAll('.mi-tile')).filter(function (t) { return !t.closest('.ig-fig') && re.test(txt(t.querySelector(':scope > .k'))); })[0] || null;
  }
  /* the prose a picture now carries moves behind "Full text"; every original word stays one click away */
  function moveBehind(box, html, label) {
    var kids = [].slice.call(box.childNodes);
    var orig = kids.map(function (n) { return n.nodeType === 1 ? n.outerHTML : esc(n.textContent); }).join('').trim();
    kids.forEach(function (n) { n.remove(); });
    box.insertAdjacentHTML('beforeend', html + (orig ? IG.keepText(orig, label) : ''));
  }
  /* insert-or-refresh a fold next to an element that OUTLIVES renders: rebuilt only when its signature changes */
  function upsert(anchor, html, sig, cls) {
    var host = anchor.parentElement && anchor.parentElement.querySelector(':scope > .' + cls);
    if (host && host.getAttribute('data-sig') === sig) return;
    if (host) host.remove();
    anchor.insertAdjacentHTML('afterend', html);
    var nf = anchor.nextElementSibling;
    if (nf) nf.setAttribute('data-sig', sig);
  }
  function plain(items) { return '<ul class="ig-plain">' + items.map(function (n) { return '<li>' + n + '</li>'; }).join('') + '</ul>'; }

  /* ───────────────────────────── local patterns ───────────────────────────── */
  /* several dots on one track. o: {min, max, items:[{v, n, lab, dn, on}], ref:{v,label}, bands:[{to,tone}], lo, hi, k}
     n = a number drawn in the dot (matched by a legend); lab = a label above (or below with dn) */
  function dots(o) {
    var P = function (v) { return pct(clamp(v, o.min, o.max), o.min, o.max); };
    var bands = '', prev = o.min;
    (o.bands || []).forEach(function (b) {
      var a = P(prev), z = P(b.to);
      bands += '<span class="ig-band' + (b.tone ? ' ig-' + b.tone : '') + '" style="left:' + a.toFixed(2) + '%;width:' + (z - a).toFixed(2) + '%"></span>';
      prev = b.to;
    });
    var ref = o.ref ? '<span class="ig-mark' + edge(P(o.ref.v)) + '" style="left:' + P(o.ref.v).toFixed(2) + '%"><em>' + (o.ref.label || '') + '</em></span>' : '';
    var up = false;
    var ds = (o.items || []).filter(function (it) { return fin(it.v); }).map(function (it) {
      var x = P(it.v), out = it.v > o.max ? ' ▸' : it.v < o.min ? '◂ ' : '';
      if (it.lab && !it.dn) up = true;
      return '<span class="ig-mac-d' + (it.on ? ' ig-mac-on' : '') + (it.n != null ? ' ig-mac-dn' : '') + edge(x) + '" style="left:' + x.toFixed(2) + '%">'
        + (it.n != null ? '<b>' + it.n + '</b>' : '')
        + (it.lab ? '<em class="' + (it.dn ? 'ig-mac-below' : 'ig-mac-above') + '">' + (out && it.v < o.min ? out : '') + it.lab + (out && it.v > o.max ? out : '') + '</em>' : '') + '</span>';
    }).join('');
    return '<div class="ig-mac-dots' + (up ? ' ig-mac-hasup' : '') + '">' + (o.k ? '<span class="ig-mk">' + o.k + '</span>' : '')
      + '<span class="ig-track ig-mac-dtrack">' + bands + ref + ds + '</span>'
      + ((o.lo || o.hi) ? '<span class="ig-ends"><span>' + (o.lo || '') + '</span><span>' + (o.hi || '') + '</span></span>' : '') + '</div>';
  }
  /* a split bar: parts [{v, lab, tone}] → widths by share, labels in a legend underneath */
  function stack(parts, o) {
    o = o || {};
    var tot = parts.reduce(function (s, p) { return s + (p.v || 0); }, 0) || 1;
    var seg = parts.map(function (p, i) {
      return '<i class="ig-mac-s' + (p.tone ? ' ig-mac-s-' + p.tone : ' ig-mac-s' + i) + '" style="width:' + (p.v / tot * 100).toFixed(2) + '%"></i>';
    }).join('');
    var leg = parts.map(function (p, i) {
      return '<span><i class="ig-mac-sw' + (p.tone ? ' ig-mac-s-' + p.tone : ' ig-mac-s' + i) + '"></i>' + p.lab + '</span>';
    }).join('');
    return '<div class="ig-mac-stack">' + (o.k ? '<span class="ig-mk ig-mac-sk">' + o.k + '</span>' : '') + '<span class="ig-mac-sbar">' + seg + '</span><span class="ig-mac-sleg">' + leg + '</span></div>';
  }
  /* horizontal bars, number at the bar's end on a panel chip, one orange reference line labelled once.
     rows: [{k, v, lab, tone, tag}] · o: {max, ref:{v, label}} */
  function hbars(rows, o) {
    o = o || {};
    var max = o.max || Math.max.apply(null, rows.map(function (r) { return Math.abs(r.v || 0); }).concat([o.ref ? o.ref.v : 0, 1e-9])) * 1.12;
    var W = function (v) { return pct(Math.abs(v || 0), 0, max); };
    var ref = function (lab) { return o.ref ? '<span class="ig-mac-hbref" style="left:' + W(o.ref.v).toFixed(2) + '%">' + (lab ? '<em>' + o.ref.label + '</em>' : '') + '</span>' : ''; };
    return '<div class="ig-mac-hb' + (o.ref ? ' ig-mac-hbhasref' : '') + '">' + rows.map(function (r, i) {
      var w = W(r.v);
      return '<div class="ig-mac-hbr"><span class="ig-mac-hbk">' + r.k + '</span><span class="ig-mac-hbt"><i class="' + (r.tone ? 'ig-mac-s-' + r.tone : 'ig-mac-s0') + '" style="width:' + w.toFixed(2) + '%"></i>'
        + ref(i === 0) + '<b class="' + (w > 82 ? 'ig-mac-in' : '') + '" style="left:' + w.toFixed(2) + '%">' + (r.lab != null ? r.lab : esc(r.v)) + '</b></span>'
        + (r.tag ? '<span class="ig-mac-hbtag">' + r.tag + '</span>' : '<span></span>') + '</div>';
    }).join('') + '</div>';
  }
  /* a small line chart. o: {labels:[x labels], series:[{vals, cls, pts, vlabs}], min, max, aria} */
  function lineSvg(o) {
    var W = 220, H = 96, L = 28, R = 192, T = 18, B = 70;
    var n = o.labels.length;
    var xs = o.labels.map(function (_, i) { return n === 1 ? (L + R) / 2 : L + (R - L) * i / (n - 1); });
    var Y = function (v) { return B - (B - T) * pct(v, o.min, o.max) / 100; };
    var g = '<line class="ig-mac-ax" x1="' + (L - 12) + '" x2="' + (R + 12) + '" y1="' + (B + 6) + '" y2="' + (B + 6) + '"/>';
    o.series.forEach(function (s) {
      var pts = [];
      s.vals.forEach(function (v, i) { if (fin(v)) pts.push(xs[i].toFixed(1) + ',' + Y(v).toFixed(1)); });
      g += '<polyline class="' + s.cls + '" points="' + pts.join(' ') + '"/>';
      if (s.pts) s.vals.forEach(function (v, i) { if (fin(v)) g += '<circle class="' + s.cls + '-p" cx="' + xs[i].toFixed(1) + '" cy="' + Y(v).toFixed(1) + '" r="3"/>'; });
      if (s.vlabs) s.vals.forEach(function (v, i) {
        if (!fin(v) || !s.vlabs[i]) return;
        var y = Y(v) - 7, a = i === 0 && n > 2 ? 'start' : i === n - 1 && n > 2 ? 'end' : 'middle';
        if (s.below) y = Y(v) + 14;
        if (y < 9) y = Y(v) + 14;
        g += '<text class="ig-mac-vt" x="' + (xs[i] + (a === 'start' ? -4 : a === 'end' ? 4 : 0)).toFixed(1) + '" y="' + y.toFixed(1) + '" text-anchor="' + a + '">' + s.vlabs[i] + '</text>';
      });
    });
    o.labels.forEach(function (l, i) { g += '<text class="ig-mac-xt" x="' + xs[i].toFixed(1) + '" y="' + (H - 4) + '" text-anchor="middle">' + esc(l) + '</text>'; });
    return '<svg class="ig-mac-svg" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="' + esc(o.aria || '') + '">' + g + '</svg>';
  }
  /* a real tile from the board, cloned, with numbered pins on its parts. notes: {k, v, spark, meter, s} */
  function tileThumb(tile, notes) {
    var c = tile.cloneNode(true), list = [], n = 0;
    c.removeAttribute('data-tip');
    [].slice.call(c.querySelectorAll('[data-tip],[data-mi-go]')).forEach(function (e) { e.removeAttribute('data-tip'); e.removeAttribute('data-mi-go'); });
    c.classList.add('ig-mac-tile');
    function pin(cls, style) {
      var s = document.createElement('span');
      s.className = 'ig-pin ' + cls;
      if (style) s.setAttribute('style', style);
      s.textContent = String(++n);
      return s;
    }
    function wrap(el) { var w = document.createElement('span'); w.className = 'ig-mac-wrap'; el.parentNode.insertBefore(w, el); w.appendChild(el); return w; }
    [].slice.call(c.children).forEach(function (el) {
      var cl = el.classList;
      if (cl.contains('k') && notes.k) { el.insertBefore(pin('ig-pin-in'), el.firstChild); list.push(notes.k); }
      else if (cl.contains('v') && notes.v) { el.appendChild(pin('ig-pin-in ig-mac-pin-after')); list.push(notes.v); }
      else if (el.tagName.toLowerCase() === 'svg' && notes.spark) { wrap(el).appendChild(pin('ig-pin-in')); list.push(notes.spark); }
      else if ((cl.contains('mi-prox') || cl.contains('mi-pbar') || cl.contains('mi-meter')) && notes.meter) { wrap(el).appendChild(pin('ig-pin-in')); list.push(notes.meter); } else if (cl.contains('s') && notes.s) { el.insertBefore(pin('ig-pin-in'), el.firstChild); list.push(notes.s); }
    });
    return IG.howto({ thumb: '<div class="ig-mac-tthumb">' + c.outerHTML + '</div>', notes: list });
  }

  /* ═══ 1 · Macro face boards ▸ "How to read this board" / "How this board is built" ═══
     details.mi-how is K.how() in macro_insights.js; the board pages put the legacy explanation strip in it.
     Commodities: one real tile labelled + backwardation vs contango drawn with the board's steepest two.
     Crypto: one real tile labelled + breadth as bars against "half the coins" + composite vs median coin. */
  function spreadOf(t) {
    if (!t) return null;
    var vt = txt(t.querySelector('.v')), s = t.querySelector('.s');
    var legs = (txt(s).split('·')[1] || '').trim().split(/\s*→\s*/);
    var v = num(vt);
    return fin(v) ? { v: v, vt: vt, name: txt(s && s.querySelector('b')), front: legs[0] || 'front', later: legs[1] || 'next' } : null;
  }
  function curvePair(a, c) {
    if (!a && !c) return '';
    var span = Math.max(a ? Math.abs(a.v) : 0, c ? Math.abs(c.v) : 0, 4) * 1.15;
    function pane(x, back) {
      var svg = lineSvg({ labels: [x.front, x.later], min: 100 - span, max: 100 + span, aria: (back ? 'Backwardation' : 'Contango') + ' curve',
        series: [{ vals: [100, 100 * (1 + x.v / 100)], cls: back ? 'ig-mac-lb' : 'ig-mac-lc', pts: true, vlabs: ['front = 100', esc(x.vt)] }] });
      var word = back ? 'cheaper' : 'dearer';
      return {
        t: (back ? 'Backwardation' : 'Contango') + ' · <b>' + esc(x.name) + '</b>',
        b: svg + '<span class="ig-s">' + esc(x.later) + ' ÷ ' + esc(x.front) + ' − 1 = <b>' + esc(x.vt) + '</b>: the later contract is ' + Math.abs(x.v).toFixed(1) + '% ' + word
          + '. A long position rolls into it, so the roll <b class="' + (back ? 'ig-mac-pos' : 'ig-mac-neg') + '">' + (back ? 'pays' : 'costs') + '</b>.</span>',
      };
    }
    if (a && c) return IG.pair(pane(a, true), pane(c, false), { vs: true });
    return '<div class="ig-mac-one">' + IG.pair(pane(a || c, !!a), { t: 'Rolling', b: '<span class="ig-s">sell the expiring contract, buy the next one</span>' }, { vs: true }) + '</div>';
  }
  function commBoard(page) {
    var tb = tileBy(page, /^Curves in backwardation/i);
    var a = spreadOf(tileBy(page, /^Steepest backwardation/i)), c = spreadOf(tileBy(page, /^Steepest contango/i));
    if (!tb && !a && !c) return '';
    var out = '';
    if (tb) {
      var m = txt(tb.querySelector('.v')).match(/(\d+)\s*of\s*(\d+)/);
      out += IG.fig('One tile from this board, labelled.', tileThumb(tb, {
        k: '<b>Name</b>: what the tile counts.',
        v: '<b>Number</b>: ' + (m ? '<b>' + m[1] + '</b> of the ' + m[2] + ' futures with a readable curve' : 'the futures') + ' have the later contract cheaper than the front.',
        meter: '<b>Bar</b>: the same share, drawn' + (m ? ' (' + m[1] + ' ÷ ' + m[2] + ' = ' + Math.round(m[1] / m[2] * 100) + '% filled)' : '') + '.',
        s: '<b>Sub-line</b>: the rule in words.',
      }), { cls: 'ig-mac' });
    }
    var cp = curvePair(a, c);
    if (cp) out += IG.fig('Why the curve’s shape matters: a long position must <b>roll</b>, selling the expiring contract and buying the next. The board’s steepest two, on one scale:', cp, { cls: 'ig-mac' });
    return out;
  }
  function cryptoBoard(page) {
    var up = tileBy(page, /^Coins up/i), beat = tileBy(page, /^Beat bitcoin/i), comp = tileBy(page, /composite/i), med = tileBy(page, /^Median coin/i), dom = tileBy(page, /dominance/i);
    var out = '';
    var th = up || beat;
    if (th) {
      out += IG.fig('One tile from this board, labelled.', tileThumb(th, {
        k: '<b>Name</b>: what is counted, and over which window.',
        v: '<b>Number</b>: the share of the composite’s coins that ' + (th === up ? 'rose' : 'beat bitcoin') + ' over that window.',
        meter: '<b>Bar</b>: the same share, drawn out of 100%.',
        s: '<b>Sub-line</b>: ' + (th === up ? 'the same count over a longer window.' : 'what the share means.'),
      }), { cls: 'ig-mac' });
    }
    var rows = [];
    if (up) {
      var u1 = num(txt(up.querySelector('.v'))), u1m = num((txt(up.querySelector('.s')).match(/1M:\s*([\d.]+)/) || [])[1]);
      if (fin(u1)) rows.push({ k: 'Coins up · 1W', v: u1, lab: u1.toFixed(1) + '%' });
      if (fin(u1m)) rows.push({ k: 'Coins up · 1M', v: u1m, lab: u1m.toFixed(1) + '%' });
    }
    if (beat) { var b1 = num(txt(beat.querySelector('.v'))); if (fin(b1)) rows.push({ k: 'Beat bitcoin · 1M', v: b1, lab: b1.toFixed(1) + '%' }); }
    if (rows.length) out += IG.fig('Breadth: how many coins took part. Below the orange line, fewer than half did.', hbars(rows, { max: 100, ref: { v: 50, label: 'half the coins' } }), { cls: 'ig-mac' });
    var c1 = null;
    if (comp) [].slice.call(comp.querySelectorAll('.mi-lad')).forEach(function (l) { if (txt(l.querySelector('i')) === '1W') c1 = txt(l.querySelector('b')); });
    var m1 = med ? txt(med.querySelector('.v')) : '';
    if (c1 && m1) {
      var cv = num(c1), mv = num(m1), dv = dom ? txt(dom.querySelector('.v')) : '';
      out += IG.fig('Two ways to say what “the market” did this week', IG.pair(
        { t: 'Composite · 1W <b class="' + ink(cv) + '">' + esc(c1) + '</b>', b: '<span class="ig-s">every coin weighted by its market value (price × coins in circulation), so it is mostly bitcoin' + (dv ? ' (bitcoin is <b>' + esc(dv) + '</b> of the value)' : '') + '</span>' },
        { t: 'Median coin · 1W <b class="' + ink(mv) + '">' + esc(m1) + '</b>', b: '<span class="ig-s">the typical coin: every coin counts once</span>' },
        { vs: true }) + '<div class="ig-sub">' + (mv > cv ? 'Median above the composite: the <b>smaller coins</b> led.' : mv < cv ? 'Median below the composite: <b>bitcoin and the largest coins</b> led.' : 'The two agree.') + '</div>', { cls: 'ig-mac' });
    }
    return out;
  }
  IG.pass('macro-board-how', '.mi-page details.mi-how', function (d) {
    var s = d.querySelector(':scope > summary');
    if (!s || !/how (to read|this board)/i.test(txt(s))) return;           // "Notes on this table" stays as it is
    var page = d.closest('.mi-page'), face = page && page.getAttribute('data-mi-face');
    var b = d.querySelector(':scope > .mi-how-b');
    if (!b || !page) return;
    var html = face === 'commodities' ? commBoard(page) : face === 'crypto' ? cryptoBoard(page) : '';
    if (!html) return;
    var why = '';
    var it = b.querySelector('i');
    var yr = it ? (txt(it).match(/[^.]*a year apart[^.]*\./) || [])[0] : '';
    if (yr) why = '<p class="ig-why">' + esc(yr.trim()) + '</p>';
    moveBehind(b, html + why);
  });

  /* ═══ 2 · FX ▸ Currency board ▸ "How to read the currency board" ═══
     One real tile (the S$ row) labelled, then that row of the board drawn as dots: each dot is the row
     currency's move against one other currency; their average is the "vs board" column. */
  var PEGS = { HKD: 1, DKK: 1, CNH: 1 };
  IG.pass('macro-fx-board', '.mi-page[data-mi-face="fx"] p.mi-hint', function (p) {
    if (!/row left to right/i.test(txt(p))) return;
    var page = p.closest('.mi-page'), tbl = page.querySelector('table.fxb');
    if (!tbl) return false;
    var tile = tileBy(page, /^Singapore dollar/i) || tileBy(page, /^US dollar/i) || page.querySelector('.mi-tile');
    if (!tile) return;
    var code = (txt(tile.querySelector('.v')).match(/^[A-Z]{3}/) || [])[0];
    var hdr = [].slice.call(tbl.querySelectorAll('tr')).filter(function (r) { return r.querySelector('th.fxb-ccy') && !r.querySelector('th.fxb-rowh'); })[0];
    var row = [].slice.call(tbl.querySelectorAll('tr')).filter(function (r) { var h = r.querySelector('th.fxb-rowh'); return h && h.firstChild && String(h.firstChild.textContent).trim() === code; })[0];
    if (!hdr || !row || !code) return;
    var codes = [].slice.call(hdr.cells).map(function (c) { return txt(c); });
    var items = [];
    [].slice.call(row.cells).forEach(function (td, j) {
      var cc = codes[j], ch = td.querySelector('.fxb-chg');
      if (!cc || cc === code || PEGS[cc] || !ch) return;
      var v = num(txt(ch));
      if (fin(v)) items.push({ c: cc, v: v });
    });
    if (items.length < 5) return;
    var mean = items.reduce(function (s, x) { return s + x.v; }, 0) / items.length;
    var ups = items.filter(function (x) { return x.v > 0; }).length;
    var avgCell = row.cells[row.cells.length - 1], avgT = (txt(avgCell).match(/^[+−-]?[\d.]+%/) || [''])[0];
    var lo = items.reduce(function (a, x) { return x.v < a.v ? x : a; }), hi = items.reduce(function (a, x) { return x.v > a.v ? x : a; });
    var pad = Math.max(hi.v - lo.v, 1) * 0.06, dmin = Math.min(lo.v, 0) - pad, dmax = Math.max(hi.v, 0) + pad;
    var strip = dots({
      min: dmin, max: dmax,
      bands: [{ to: 0, tone: 'negl' }, { to: dmax, tone: 'posl' }],
      items: items.map(function (x) { return { v: x.v, lab: x === lo || x === hi ? esc(x.c) + ' ' + sg(x.v, 1, '%') : '' }; }),
      ref: { v: mean, label: 'average = vs board ' + esc(avgT || sg(mean, 1, '%')) },
      lo: '◀ ' + esc(code) + ' fell against it', hi: esc(code) + ' rose against it ▶',
    });
    var body = IG.fig('One tile from this page, labelled.', tileThumb(tile, {
      k: '<b>Name</b>: the currency and the window.',
      v: '<b>Number</b>: its average move against the other ' + items.length + ' currencies — the far-right “vs board” column of its row.',
      s: '<b>Sub-line</b>: how many of those it rose against — the green cells in its row.',
    }), { cls: 'ig-mac' })
      + IG.fig('The <b>' + esc(code) + '</b> row of the board as dots: each dot is ' + esc(code) + '’s move against one currency. '
        + '<b>' + ups + '</b> of ' + items.length + ' sit right of zero (green cells); the orange line is their plain average.', strip, { cls: 'ig-mac' })
      + plain([
        '<b>One cell</b> prices 1 unit of the row currency in the column currency, so reading a row asks: did this currency gain against each of the others?',
        '<b>vs board</b> is equal-weighted, not trade-weighted like the dollar index. The HKD and DKK pegs and CNH are left out.',
      ]);
    p.insertAdjacentHTML('afterend', IG.fold('◧ How to read the currency board', body, 'mac-fxb', 'ig-mac-fx'));
  });

  /* ═══ 3 · FX ▸ Summary ▸ "What currencies did to your markets" ═══
     The first row worked as the sum it is: the two legs compound, and "to be flat" undoes the currency leg. */
  IG.pass('macro-fx-money', '.mi-page[data-mi-face="fx"] section.mi-c', function (sec) {
    if (!/what currencies did/i.test(txt(sec.querySelector('.mi-c-t')))) return;
    var t = sec.querySelector('table');
    if (!t || !t.tHead || !t.tBodies[0] || !t.tBodies[0].rows.length) return;
    var hs = [].slice.call(t.tHead.rows[t.tHead.rows.length - 1].cells).map(txt);
    function col(re) { for (var i = 0; i < hs.length; i++) if (re.test(hs[i])) return i; return -1; }
    var iL = col(/^Local/i), iS = col(/^In /i), iC = col(/currency effect/i), iF = col(/flat/i);
    var r = t.tBodies[0].rows[0];
    if (iL < 0 || iS < 0 || iC < 0) return;
    var cell = function (i) { return i >= 0 && r.cells[i] ? txt(r.cells[i]) : ''; };
    var mk = txt(r.cells[0]), L = cell(iL), S = cell(iS), C = cell(iC), F = cell(iF);
    var home = (hs[iS].match(/^In\s+(.+)$/i) || [])[1] || 'S$';
    var win = (hs[iL].match(/^Local\s+(.+)$/i) || [])[1] || '';
    var body = IG.fig('<b>' + esc(mk) + '</b>, the first row, worked out. The two legs <b>compound</b>; they do not add.',
      IG.flow([
        { k: 'Local return' + (win ? ' · ' + esc(win) : ''), v: '<span class="' + ink(num(L)) + '">' + esc(L) + '</span>', s: 'in its own currency' },
        '×', { k: 'Currency effect', v: '<span class="' + ink(num(C)) + '">' + esc(C) + '</span>', s: 'its currency against the ' + esc(home) },
        '=', { k: 'In ' + esc(home), v: '<span class="' + ink(num(S)) + '">' + esc(S) + '</span>', s: '(1 + local) × (1 + currency) − 1' },
      ], { label: 'Local return times currency effect equals the return in your money' })
      + (F ? IG.flow([
        { k: 'Currency effect', v: '<span class="' + ink(num(C)) + '">' + esc(C) + '</span>' }, '→',
        { k: 'To be flat in ' + esc(home), v: '<span class="' + ink(num(F)) + '">' + esc(F) + '</span>', s: '1 ÷ (1 + currency) − 1: the local return that cancels the currency leg' },
      ]) : '') + '<div class="ig-sub">Figures are rounded to 0.1%, so the last digit can differ. Arithmetic, not a forecast.</div>', { cls: 'ig-mac' });
    var b = sec.querySelector('.mi-c-b') || sec;
    b.insertAdjacentHTML('beforeend', IG.fold('◧ How “In ' + esc(home) + '” is worked out', body, 'mac-fxmoney', 'ig-mac-fx'));
  });

  /* ═══ 4 · Risk gauges ▸ Summary ▸ the risk-flag tiles ═══
     One real flag tile labelled, then every flag's marker on one shared track: left of the trigger = off. */
  IG.pass('macro-flags', '.mi-page[data-mi-face="gauges"] .mi-tiles', function (box) {
    var flags = [].slice.call(box.querySelectorAll(':scope > .mi-flag'));
    if (flags.length < 2) return;
    var info = flags.map(function (t, i) {
      var m = t.querySelector('.mi-prox .m'), x = m ? num(((m.getAttribute('style') || '').match(/left:\s*([\d.]+)/) || [])[1]) : null;
      var k = t.querySelector(':scope > .k'), name = k ? txt(k).replace(/\s*(on|nearest)\s*$/i, '') : '';
      return { t: t, n: i + 1, name: name, on: !!(m && m.classList.contains('on')), x: x, v: txt(t.querySelector('.v')) };
    });
    var ex = info.filter(function (f) { return f.on && f.t.querySelector('svg.mi-spark'); })[0] || info.filter(function (f) { return f.t.querySelector('svg.mi-spark'); })[0] || info[0];
    var nOn = info.filter(function (f) { return f.on; }).length;
    var body = IG.fig('One flag tile, labelled: <b>' + esc(ex.name) + '</b>.', tileThumb(ex.t, {
      k: '<b>Dot and tag</b>: the flag’s state today. A filled dot and “on” = the rule has tripped.',
      v: '<b>Value vs trigger</b>: today’s reading against the level that trips the flag.',
      spark: '<b>Line</b>: the last 90 daily closes. <b>Dashed</b>: the trigger level.',
      meter: '<b>Marker</b>: distance to the trigger, in typical monthly moves. Left of the centre tick = off, right = on; each end is two typical months away.',
      s: '<b>Sub-line</b>: the same distance in plain units.',
    }), { cls: 'ig-mac' })
      + IG.fig('All ' + info.length + ' flags on one track: <b>' + nOn + ' of ' + info.length + '</b> are on. A dot near the tick can flip on an ordinary month.',
        dots({
          min: 0, max: 100, bands: [{ to: 50, tone: '' }, { to: 100, tone: 'amb' }],
          ref: { v: 50, label: 'trigger' },
          items: info.map(function (f) { return { v: f.x, n: f.n, on: f.on }; }),
          lo: '◀ off · two typical months away', hi: 'on · two typical months past ▶',
        })
        + '<ol class="ig-mac-leg">' + info.map(function (f) {
          return '<li><span class="ig-mac-d ig-mac-dn ig-mac-static' + (f.on ? ' ig-mac-on' : '') + '"><b>' + f.n + '</b></span>' + esc(f.name) + ' <span class="ig-mac-mut">' + esc(f.v) + '</span></li>';
        }).join('') + '</ol>', { cls: 'ig-mac' });
    box.insertAdjacentHTML('afterend', IG.fold('◧ How to read the risk flags', body, 'mac-flags', 'ig-mac-flags'));
  });

  /* ═══ 5 · Macro ▸ Charts ▸ "How to read" ═══
     Built from the chart's own drawn SVG: one strip row (Market × sector) and one scatter panel, re-drawn
     small with numbered pins on a real dot, the reference lines and the two coloured corners. */
  function attrN(e, a) { return num(e.getAttribute(a)); }
  function stripThumb(svg) {
    var rows = [].slice.call(svg.querySelectorAll('line.mch-row')).filter(function (l) { return !/\ball\b/.test(l.getAttribute('class') || ''); });
    var dotsAll = [].slice.call(svg.querySelectorAll('circle.cmp-dot'));
    var best = null;
    rows.forEach(function (l) {
      var y = attrN(l, 'y1');
      var ds = dotsAll.filter(function (c) { return Math.abs(attrN(c, 'cy') - y) < 0.6; });
      if (ds.length < 3) return;
      var xs = ds.map(function (c) { return attrN(c, 'cx'); });
      var spread = Math.max.apply(null, xs) - Math.min.apply(null, xs);
      if (!best || spread > best.spread) best = { l: l, y: y, ds: ds, spread: spread };
    });
    if (!best) return null;
    var W = attrN(svg, 'width') || 900, x1 = attrN(best.l, 'x1'), x2 = attrN(best.l, 'x2');
    var lab = [].slice.call(svg.querySelectorAll('text.mch-rowlab')).filter(function (t) { return Math.abs(attrN(t, 'y') - 3.5 - best.y) < 2.5; })[0];
    var tick = [].slice.call(svg.querySelectorAll('line.mch-wtick')).filter(function (t) { return Math.abs((attrN(t, 'y1') + attrN(t, 'y2')) / 2 - best.y) < 1.5; })[0];
    var ds = best.ds.map(function (c) { return { x: attrN(c, 'cx'), mk: c.getAttribute('data-mk') || '' }; }).sort(function (a, b) { return a.x - b.x; });
    var lo = ds[0], hi = ds[ds.length - 1], tx = tick ? attrN(tick, 'x1') : null;
    var X0 = Math.max(0, Math.min(x1, lo.x) - 24), X1 = Math.min(W, Math.max(x2, hi.x) + 24), VW = 320, H = 58, Y = 28;
    var X = function (x) { return ((x - X0) / (X1 - X0) * VW).toFixed(1); };
    var g = '<line class="ig-mac-row" x1="' + X(x1) + '" x2="' + X(x2) + '" y1="' + Y + '" y2="' + Y + '"/>';
    if (fin(tx)) g += '<line class="ig-mac-wt" x1="' + X(tx) + '" x2="' + X(tx) + '" y1="' + (Y - 10) + '" y2="' + (Y + 10) + '"/>';
    ds.forEach(function (d) { g += '<circle class="ig-mac-dot" cx="' + X(d.x) + '" cy="' + Y + '" r="4.5"/>'; });
    g += '<text class="ig-mac-svgt" x="' + X(lo.x) + '" y="' + (H - 4) + '" text-anchor="start">' + esc(lo.mk) + '</text>';
    g += '<text class="ig-mac-svgt" x="' + X(hi.x) + '" y="' + (H - 4) + '" text-anchor="end">' + esc(hi.mk) + '</text>';
    if (lab) g += '<text class="ig-mac-svgt ig-mac-svgk" x="' + X(x1) + '" y="11" text-anchor="start">' + esc(txt(lab)) + '</text>';
    var P = function (x) { return (+X(x) / VW * 100).toFixed(1); }, PY = function (y) { return (y / H * 100).toFixed(1); };
    var pins = [
      { x: P(x1), y: PY(11), cls: 'ig-mac-pin-w', html: '<b>One row = one sector</b>' + (lab ? ' — here <b>' + esc(txt(lab)) + '</b>, the row that spreads widest on this metric' : '') + '.' },
      { x: P(hi.x), y: PY(Y), cls: 'ig-mac-pin-ne', html: '<b>Each dot = one market</b>: that sector’s figure in that country (<b>' + esc(hi.mk) + '</b> at the right end, <b>' + esc(lo.mk) + '</b> at the left).' },
    ];
    if (fin(tx)) pins.push({ x: P(tx), y: PY(Y - 10), cls: 'ig-mac-pin-n', html: '<b>Tick</b> = the world figure for the same sector, every market pooled.' });
    pins.push({ x: ((+P(lo.x) + +P(hi.x)) / 2).toFixed(1), y: PY(Y + 12), html: '<b>Spread</b>: a wide row is an industry where the country matters; a tight row is one priced the same everywhere.' });
    return { html: '<div class="ig-mac-plot ig-mac-st"><svg class="ig-mac-csvg" viewBox="0 0 ' + VW + ' ' + H + '" aria-hidden="true">' + g + '</svg>'
      + pins.map(function (p, i) { return '<span class="ig-pin' + (p.cls ? ' ' + p.cls : '') + '" style="left:' + p.x + '%;top:' + p.y + '%">' + (i + 1) + '</span>'; }).join('') + '</div>', notes: pins.map(function (p) { return p.html; }) };
  }
  function scatterThumb(fig, worldRef) {
    var svg = fig.querySelector('svg.cmp-svg'), fr = svg && svg.querySelector('rect.cmp-frame');
    if (!fr) return null;
    var W = attrN(svg, 'width'), H = attrN(svg, 'height');
    var fx = attrN(fr, 'x'), fy = attrN(fr, 'y'), fw = attrN(fr, 'width'), fh = attrN(fr, 'height');
    var qg = svg.querySelector('rect.cmp-qg'), qb = svg.querySelector('rect.cmp-qb');
    var meds = [].slice.call(svg.querySelectorAll('line.cmp-med'));
    var cs = [].slice.call(svg.querySelectorAll('circle.cmp-dot')).map(function (c) { return { x: attrN(c, 'cx'), y: attrN(c, 'cy'), mk: c.getAttribute('data-mk') || '' }; });
    if (cs.length < 3) return null;
    function inR(r, c) { return r && c.x >= attrN(r, 'x') && c.x <= attrN(r, 'x') + attrN(r, 'width') && c.y >= attrN(r, 'y') && c.y <= attrN(r, 'y') + attrN(r, 'height'); }
    var ex = cs.filter(function (c) { return inR(qg, c); })[0] || cs[0];
    var rect = function (r, cls) { return r ? '<rect class="' + cls + '" x="' + attrN(r, 'x') + '" y="' + attrN(r, 'y') + '" width="' + attrN(r, 'width') + '" height="' + attrN(r, 'height') + '"/>' : ''; };
    var g = rect(qg, 'ig-mac-qg') + rect(qb, 'ig-mac-qb')
      + meds.map(function (l) { return '<line class="ig-mac-med" x1="' + attrN(l, 'x1') + '" x2="' + attrN(l, 'x2') + '" y1="' + attrN(l, 'y1') + '" y2="' + attrN(l, 'y2') + '"/>'; }).join('')
      + '<rect class="ig-mac-frame" x="' + fx + '" y="' + fy + '" width="' + fw + '" height="' + fh + '"/>'
      + cs.map(function (c) { return '<circle class="ig-mac-dot' + (c === ex ? ' ig-mac-ex' : '') + '" cx="' + c.x + '" cy="' + c.y + '" r="' + (c === ex ? 6 : 4.5) + '"/>'; }).join('')
      + '<text class="ig-mac-svgt" x="' + (ex.x + 9) + '" y="' + (ex.y + 4) + '" text-anchor="' + (ex.x > fx + fw * 0.7 ? 'end' : 'start') + '"' + (ex.x > fx + fw * 0.7 ? ' dx="-18"' : '') + '>' + esc(ex.mk) + '</text>';
    var P = function (v, m) { return (v / m * 100).toFixed(1); };
    var axs = [].slice.call(fig.querySelectorAll('select[data-mch-ax]')).reduce(function (a, s) { a[s.getAttribute('data-mch-ax')] = txt(s.options[s.selectedIndex]); return a; }, {});
    var pins = [{ x: P(ex.x, W), y: P(ex.y, H), cls: 'ig-mac-pin-ne', html: '<b>Each dot = one market</b>' + (ex.mk ? ' — this one is <b>' + esc(ex.mk) + '</b>' : '') + ', placed by its two figures' + (axs.x && axs.y ? ': ' + esc(axs.x) + ' across, ' + esc(axs.y) + ' up' : '') + '.' }];
    var vmed = meds.filter(function (l) { return attrN(l, 'x1') === attrN(l, 'x2'); })[0];
    if (vmed) pins.push({ x: P(attrN(vmed, 'x1'), W), y: P(fy + 6, H), html: '<b>Dashed lines</b> = ' + (worldRef ? 'the world figure for the same sector' : 'the median market') + ', one per axis. They cut the chart into four corners.' });
    if (qg) pins.push({ x: P(attrN(qg, 'x') + attrN(qg, 'width') * 0.5, W), y: P(attrN(qg, 'y') + attrN(qg, 'height') * 0.55, H), html: '<b>Green corner</b> = better than that reference on <b>both</b> axes (each axis in its own direction: lower is better for P/E, debt, yields, spreads).' });
    if (qb) pins.push({ x: P(attrN(qb, 'x') + attrN(qb, 'width') * 0.5, W), y: P(attrN(qb, 'y') + attrN(qb, 'height') * 0.45, H), html: '<b>Red corner</b> = worse on both. The two plain corners are mixed.' });
    return {
      html: '<div class="ig-mac-plot ig-mac-sc"><svg class="ig-mac-csvg" viewBox="0 0 ' + W + ' ' + H + '" aria-hidden="true">' + g + '</svg>'
        + pins.map(function (p, i) { return '<span class="ig-pin' + (p.cls ? ' ' + p.cls : '') + '" style="left:' + p.x + '%;top:' + p.y + '%">' + (i + 1) + '</span>'; }).join('') + '</div>',
      notes: pins.map(function (p) { return p.html; }),
      title: txt(fig.querySelector('figcaption b')),
    };
  }
  IG.pass('macro-charts-how', '.mch-foot > details', function (d) {
    var root = d.closest('.mch');
    if (!root) return;
    var stripFig = root.querySelector('[data-mch-p="strip"] svg');
    var scat = [].slice.call(root.querySelectorAll('figure[data-mch-p]')).filter(function (f) { return f.querySelector('svg rect.cmp-frame'); })[0];
    if (!scat && !stripFig) return false;                                      // panels draw after the shell lands
    var worldRef = /world figure/i.test(txt(root.querySelector('.mch-foot')));
    var out = '';
    var st = stripFig ? stripThumb(stripFig) : null;
    if (st) out += IG.fig('The strip at the top, one row of it drawn large.', IG.howto({ thumb: st.html, notes: st.notes })
      + '<div class="ig-sub">The <b>Metric</b> picker above the grid (and its vs World switch) changes what every row shows.</div>', { cls: 'ig-mac' });
    var sc = scat ? scatterThumb(scat, worldRef) : null;
    if (sc) out += IG.fig('A scatter panel' + (sc.title ? ' — <b>' + esc(sc.title) + '</b>' : '') + ' — drawn small.', IG.howto({ thumb: sc.html, notes: sc.notes })
      + '<div class="ig-sub"><b>▲ and ▶ menus</b> on each chart swap its axes; <b>↺ default</b> puts them back. Hover a market to find it in every chart; click to pick it.</div>', { cls: 'ig-mac' });
    if (!out) return false;
    var b = d.querySelector(':scope > div') || d;
    moveBehind(b, out);
  });

  /* ═══ 6 · Seasonality ▸ "How to read" ═══
     The one rule behind every label, as a ladder of checks, then the labels on THIS page counted. */
  var BH = 'Benjamini–Hochberg: a correction so that testing many patterns at once does not manufacture “winners”.';
  IG.pass('season-how', 'details.se-how', function (d) {
    var b = d.querySelector(':scope > .se-how-b');
    if (!b) return;
    var root = d.closest('#custom-top') || document.body;
    var t = txt(b), tests = num((t.match(/runs\s+([\d,]+)\s+tests/) || [])[1]), luck = num((t.match(/about\s+([\d,]+)\s+would/) || [])[1]);
    function count(sel) { return [].slice.call(root.querySelectorAll(sel)).filter(function (e) { return !e.closest('.se-how') && !e.closest('.ig-fig'); }).length; }
    var hold = count('.se-g-hold') + count('.se-pill.se-hold'), lean = count('.se-g-lean') + count('.se-pill.se-lean'), opp = count('.se-pill.se-opp');
    var noise = fin(tests) ? Math.max(0, tests - hold - lean) : count('.se-pill.se-noise');
    if (!(hold + lean + noise + opp) && !/label|●|◐/.test(t)) return;           // a fold about lines or tables, not labels
    var ladder = IG.flow([
      { k: '1 · Bigger than chance?', v: 't-test', s: 'on the yearly figures: p ≤ 0.10' }, '→',
      { k: '2 · Still, after many tests?', v: 'Benjamini–Hochberg', s: 'q ≤ 0.10 across the screen' }, '→',
      { k: '3 · Stable?', v: 'halves agree', s: 'early years and late years point the same way' }, '→',
      { k: '4 · Not one outlier?', v: 'median agrees', s: 'same sign as the average' }, '=',
      { k: 'All four pass', v: '● Holds up' },
    ], { label: 'The label rule as four checks' });
    var rows = [
      { k: '● Holds up', v: hold, lab: String(hold), tone: 'pos', tag: 'all four checks' },
      { k: '◐ Leans', v: lean, lab: String(lean), tag: 'checks 1 and 3, not 2' },
      { k: 'Noise', v: noise, lab: String(noise), tag: 'everything else' },
    ];
    if (opp) rows.splice(2, 0, { k: 'Opposite of the folklore', v: opp, lab: String(opp), tag: 'holds up, the other way' });
    var any = hold + lean + noise + opp > 0;
    var cnt = any ? IG.fig('The labels on this page, counted' + (fin(tests) ? ' (' + tests + ' tests)' : '') + (fin(luck) ? '. Orange line: about ' + luck + ' would “pass” a plain 5% test by luck alone, which is why ● needs the correction.' : '.'),
      hbars(rows, fin(luck) ? { ref: { v: luck, label: '≈ ' + luck + ' by luck at 5%' } } : {}), { cls: 'ig-mac' }) : '';
    moveBehind(b, IG.fig('One rule labels every pattern on this face. ' + BH, ladder
      + '<div class="ig-sub"><b>◐ Leans</b> = checks 1 and 3 pass but not the correction: worth watching, not worth betting on alone. Under 8 years of history = too few to test.</div>', { cls: 'ig-mac' }) + cnt);
  });

  /* ═══ 7 · Risk gauges ▸ Instruments ▸ US Treasury yield curve ═══
     The read line's "steeper / flatter" as two curves on one scale: 3 months ago and today. */
  var YC = [['US13W', '3M'], ['US02Y', '2Y'], ['US05Y', '5Y'], ['US10Y', '10Y'], ['US30Y', '30Y']];
  IG.pass('curve-pair', '.cvwm-sec > p.cvwm-note', function (p) {
    var sec = p.closest('.cvwm-sec');
    if (!sec || !/treasury yield curve/i.test(sec.getAttribute('aria-label') || '')) return;
    var S = (typeof state !== 'undefined') ? state : null;                       // app.js global the face already loaded
    var rows = (S && S.data && S.data.macro && S.data.macro.rows) || [];
    var got = YC.map(function (y) {
      var r = rows.filter(function (x) { return x && x.symbol === y[0]; })[0];
      return r && Array.isArray(r.spark) && r.spark.filter(fin).length > 10 ? { lab: y[1], sp: r.spark } : null;
    }).filter(Boolean);
    if (got.length < 3) return;
    var n = Math.min.apply(null, got.map(function (g) { return g.sp.length; }));
    var back = Math.min(63, n - 1), when = back >= 63 ? '3 months ago' : back + ' sessions ago';
    var at = function (g, k) { var v = g.sp[g.sp.length - 1 - k]; return fin(v) ? v : null; };
    var now = got.map(function (g) { return at(g, 0); }), then = got.map(function (g) { return at(g, back); });
    var all = now.concat(then).filter(fin);
    if (all.length < 4) return;
    var lo = Math.min.apply(null, all) - 0.12, hi = Math.max.apply(null, all) + 0.12;
    var labs = got.map(function (g) { return g.lab; });
    var ix = function (l) { return labs.indexOf(l); }, i10 = ix('10Y'), i2 = ix('2Y');
    var slope = function (a) { return i10 >= 0 && i2 >= 0 && fin(a[i10]) && fin(a[i2]) ? a[i10] - a[i2] : null; };
    var s0 = slope(now), s1 = slope(then);
    var f = function (v) { return fin(v) ? v.toFixed(2) + '%' : ''; };
    var ends = function (a) { return a.map(function (v, i) { return i === i2 || i === i10 ? f(v) : ''; }); };
    var paneT = lineSvg({ labels: labs, min: lo, max: hi, aria: 'Yield curve ' + when, series: [{ vals: then, cls: 'ig-mac-l1', pts: true, vlabs: ends(then) }] });
    var paneN = lineSvg({ labels: labs, min: lo, max: hi, aria: 'Yield curve today', series: [{ vals: then, cls: 'ig-mac-l0' }, { vals: now, cls: 'ig-mac-l1', pts: true, vlabs: ends(now) }] });
    var word = (fin(s0) && fin(s1)) ? (Math.abs(s0 - s1) < 0.05 ? 'about as steep' : s0 > s1 ? 'steeper' : 'flatter') : '';
    var sl = function (s) { return fin(s) ? '10Y − 2Y = <b>' + sg(s, 2) + '</b> points' + (s < 0 ? ' (inverted)' : '') : ''; };
    var body = IG.fig('Same scale, two dates. <b>Steeper</b> = the gap between long and short yields widened; <b>flatter</b> = it narrowed; <b>inverted</b> = the 2-year pays more than the 10-year.',
      IG.pair({ t: when.charAt(0).toUpperCase() + when.slice(1), b: paneT + '<span class="ig-s">' + sl(s1) + '</span>' },
        { t: 'Today', b: paneN + '<span class="ig-s">' + sl(s0) + '; dashed = ' + esc(when) + '</span>' })
      + (word && fin(s0) && fin(s1) ? IG.flow([{ k: 'Slope ' + esc(when), v: sg(s1, 2) }, '→', { k: 'Slope today', v: sg(s0, 2) }, '=',
        { k: 'Change', v: '<span>' + sg(s0 - s1, 2) + '</span>', s: 'points: ' + word }]) : ''), { cls: 'ig-mac' });
    p.insertAdjacentHTML('afterend', IG.fold('◧ Steeper or flatter, drawn', body, 'mac-curve', 'ig-mac-curve'));
  });

  /* ═══ 8 · ⓘ Guide pictures for the cross-asset faces ═══
     #metric-guide outlives renders, so this pass returns false and keys on a child marker. */
  function scannerRows(want) {
    var t = [].slice.call(document.querySelectorAll('table.scanner')).filter(function (x) { return x.getClientRects().length && x.tHead && x.tBodies[0] && want.test(x.tHead.textContent); })[0];
    if (!t) return null;
    var hr = t.tHead.rows[t.tHead.rows.length - 1];
    var names = [].slice.call(hr.cells).map(function (c) { return txt(c).replace(/[ⓘ▾★]/g, '').trim(); });
    var rows = [].slice.call(t.tBodies[0].rows).filter(function (r) { return r.cells.length >= names.length - 1; });
    function idx(lab) {
      for (var i = 0; i < names.length; i++) {
        var nm = names[i];
        if (nm === lab || (nm.length > lab.length && nm.slice(-lab.length) === lab && /[A-Za-z]/.test(nm.charAt(nm.length - lab.length - 1)))) return i;
      }
      return -1;
    }
    return { rows: rows, get: function (r, lab) { var i = idx(lab); return i >= 0 && r.cells[i] ? txt(r.cells[i]) : ''; }, idx: idx };
  }
  function exTag() { return ' <span class="ig-chip">example numbers</span>'; }
  function guideFx() {
    var T = scannerRows(/Carry 20d/), r = null, ex = false, d = {};
    if (T) r = T.rows.filter(function (x) { return fin(num(T.get(x, 'Δ1M'))) && fin(num(T.get(x, 'ATR %'))); })[0];
    if (r) d = { pair: T.get(r, 'Pair'), m1: T.get(r, 'Δ1M'), atr: T.get(r, 'ATR %'), ma: T.get(r, 'Δ1M / ATR'), c: T.get(r, 'Carry'), c20: T.get(r, 'Carry 20d'), z: T.get(r, 'Z 90d') };
    else { ex = true; d = { pair: 'USD/CAD', m1: '+2.1%', atr: '0.47', ma: '+4.5', c: '+1.5%', c20: '+0.1%', z: '+1.99' }; }
    var m1 = num(d.m1), c20 = num(d.c20), z = num(d.z);
    var c20w = fin(num(d.c)) ? sg(num(d.c) / 252 * 20, 2, '%') : d.c20;
    var dom = fin(m1) && fin(c20) ? (Math.abs(c20) < Math.abs(m1) / 4 ? 'The price move dwarfs the carry here: direction is the trade.' : 'Carry is a real part of the return here, not a rounding error.') : '';
    return IG.fig('One row of the pairs table, read as a swing trade: <b>' + esc(d.pair) + '</b>' + (ex ? exTag() : ', the first row on screen') + '.',
      IG.flow([{ k: 'Δ1M', v: '<span class="' + ink(m1) + '">' + esc(d.m1) + '</span>', s: 'the month’s move' }, '÷', { k: 'ATR %', v: esc(d.atr) + (/%/.test(d.atr) ? '' : '%'), s: 'one ordinary day’s range' }, '=',
        { k: 'Δ1M / ATR', v: esc(d.ma), s: 'ordinary days travelled in a month' }])
      + IG.flow([{ k: 'Carry', v: esc(d.c), s: 'a year: base 2Y yield − quote 2Y yield' }, '×', { k: '20 ÷ 252', v: '0.079', s: 'a 20-session hold, as a share of the year' }, '=',
        { k: 'Carry 20d', v: esc(c20w), s: 'against Δ1M ' + esc(d.m1) }])
      + (dom ? '<div class="ig-sub">' + dom + ' Realised carry is smaller: a broker takes a spread on the swap.</div>' : '')
      + (fin(z) ? dots({ k: 'Z 90d <small>distance from the 90-day mean, in standard deviations</small>', min: -3, max: 3,
        bands: [{ to: -2, tone: 'negl' }, { to: 2, tone: '' }, { to: 3, tone: 'negl' }], items: [{ v: z, lab: esc(d.pair) + ' ' + esc(d.z) }],
        lo: '−3 · stretched below', hi: 'stretched above · +3' }) + '<div class="ig-sub">Beyond ±2 (shaded) the cross is extended. A description, not a forecast: no forward edge for it has been reproduced here.</div>' : ''), { title: 'A pairs-table row in one picture', cls: 'ig-mac' });
  }
  function guideGauges() {
    var T = scannerRows(/Z 90d/), items = [], vv = null, ex = false;
    if (T) {
      var bySym = function (s) { return T.rows.filter(function (r) { return T.get(r, 'Symbol') === s; })[0]; };
      var hl = bySym('HYG/LQD'), vx = bySym('VIX/VIX3M');
      if (hl) items.push({ v: num(T.get(hl, 'Z 90d')), lab: 'HYG/LQD ' + esc(T.get(hl, 'Z 90d')), dn: true });
      if (vx) { items.push({ v: num(T.get(vx, 'Z 90d')), lab: 'VIX/VIX3M ' + esc(T.get(vx, 'Z 90d')) }); vv = num(T.get(vx, 'Last')); }
      var far = T.rows.reduce(function (a, r) { var z = num(T.get(r, 'Z 90d')); return fin(z) && (!a || Math.abs(z) > Math.abs(a.z)) ? { r: r, z: z } : a; }, null);
      if (far && items.every(function (i) { return Math.abs(i.v - far.z) > 0.3; })) items.push({ v: far.z, lab: esc(T.get(far.r, 'Symbol')) + ' ' + esc(T.get(far.r, 'Z 90d')) + ' · most stretched', dn: items.length % 2 === 0 });
    }
    if (!items.length) { ex = true; items = [{ v: -1.24, lab: 'HYG/LQD −1.24', dn: true }, { v: 2.68, lab: 'VIX/VIX3M +2.68' }]; vv = 1.05; }
    var zl = dots({ k: 'Z 90d <small>(today − 90-day average) ÷ 90-day standard deviation</small>', min: -3, max: 3, bands: [{ to: -2, tone: 'negl' }, { to: 2, tone: '' }, { to: 3, tone: 'negl' }],
      items: items, lo: '−3', hi: '+3' });
    var vm = fin(vv) ? IG.meter({ k: 'VIX/VIX3M <small>front-month fear over 3-month fear</small>', min: 0.8, max: 1.2, value: clamp(vv, 0.8, 1.2), vlab: 'today ' + vv.toFixed(2),
      bands: [{ to: 0.95, tone: 'posl', label: 'calm' }, { to: 1.0, tone: '', label: '' }, { to: 1.2, tone: 'negl', label: 'stress' }], marks: [{ v: 1, label: '1.00' }], lo: '0.80', hi: '1.20' }) : '';
    return IG.fig('The stretch gauge and the two rows that whispered before past drawdowns' + (ex ? exTag() : ', with today’s readings') + '.',
      zl + '<div class="ig-sub">Beyond ±2 (shaded) an instrument is stretched. A context board: no forward base rate is attached to these rows.</div>' + vm
      + '<div class="ig-sub">Above 1 the near month is more feared than the next three: front-loaded fear. Below about 0.95 = calm.</div>', { title: 'The board’s two key reads in one picture', cls: 'ig-mac' });
  }
  function guideComm() {
    var T = scannerRows(/Roll \/ yr/), ex = false, a = null, c = null;
    if (T) T.rows.forEach(function (r) {
      var ry = num(T.get(r, 'Roll / yr'));
      if (!fin(ry)) return;
      var o = { name: T.get(r, 'Commodity'), ry: ry, rt: T.get(r, 'Roll / yr'), sp: T.get(r, 'Spread') };
      if (!a || ry > a.ry) a = o;
      if (!c || ry < c.ry) c = o;
    });
    if (!a || !c || a === c) { ex = true; a = { name: 'Crude Oil WTI', ry: 14.2, rt: '+14.2%', sp: '-1.2%' }; c = { name: 'Natural Gas', ry: -17.1, rt: '-17.1%', sp: '+20.6%' }; }
    function line(o) {
      return IG.flow([{ k: 'Price', v: '0%', s: 'flat for a year' }, '+', { k: 'Roll / yr', v: '<span class="' + ink(o.ry) + '">' + esc(o.rt) + '</span>', s: 'spread ' + esc(o.sp) + ', annualised' }, '=',
        { k: 'What a long position earns', v: '<span class="' + ink(o.ry) + '">≈ ' + esc(o.rt) + '</span>', s: esc(o.name.replace(/\s+(NYMEX|COMEX|CBOT|ICEUS|ICE|CME)$/, '')) }]);
    }
    return IG.fig('Why a commodity chart can go sideways for a year while a fund tracking it loses money' + (ex ? exTag() : '') + ':',
      line(a) + line(c) + '<div class="ig-sub">If price and curve stay where they are. <b>Backwardation</b> (later contract cheaper) makes the roll pay; <b>contango</b> (later contract dearer) makes it bleed.</div>', { title: 'Term structure in one picture', cls: 'ig-mac' });
  }
  function guideCrypto(g) {
    var gt = txt(g.querySelector('.guide-desc'));
    var rowsN = (gt.match(/serves\s+([\d,]+)\s+rows/) || [])[1];
    var comp = tileBy(document, /composite/i), coins = comp ? (txt(comp.querySelector('.k')).match(/([\d,]+)\s+coins/) || [])[1] : '';
    var cap = comp ? txt(comp.querySelector('.v')) : '';
    var dom = tileBy(document, /dominance/i), dv = dom ? txt(dom.querySelector('.v')) : '';
    return IG.fig('From the scanner’s rows to the composite on the board.',
      IG.flow([{ k: 'Scanner rows', v: rowsN ? esc(rowsN) : 'every pair', s: 'each one an exchange PAIR, so a coin appears dozens of times' }, '→',
        { k: 'One row per coin', v: 'deduplicated', s: 'one reference exchange each; market value = price × supply' }, '→',
        { k: 'Composite', v: coins ? esc(coins) + ' coins' : 'top coins', s: 'stablecoins, gold tokens, wrapped / staked copies left out' + (cap ? ' · ' + esc(cap) : '') }])
      + '<div class="ig-sub">Weighted by market value, so the composite is mostly bitcoin' + (dv ? ' (dominance <b>' + esc(dv) + '</b>)' : '') + '. Rising dominance in a falling market = risk leaving the speculative tail first.</div>', { title: 'The coin board in one picture', cls: 'ig-mac' });
  }
  IG.pass('guide-macro', '#metric-guide', function (g) {
    var t = g.querySelector(':scope > .block-title');
    if (!t) return false;
    var title = txt(t);
    var fn = /^FX\b/i.test(title) ? guideFx : /^Macro Dashboard\b/i.test(title) ? guideGauges : /^Commodities\b/i.test(title) ? guideComm : /^Crypto\b/i.test(title) ? guideCrypto : null;
    if (!fn) return false;
    var mine = g.querySelector(':scope > .ig-mac-g');
    if (mine && mine.getAttribute('data-sig') === title) return false;
    if (mine) mine.remove();
    if (g.querySelector(':scope > .ig-guide')) return false;                     // another pass already drew this guide
    var html = fn(g);
    if (!html) return false;
    var pb = g.querySelector(':scope > .guide-pb');
    (pb || t).insertAdjacentHTML('afterend', '<div class="ig-guide ig-mac-g">' + html + '</div>');
    var el = g.querySelector(':scope > .ig-mac-g');
    if (el) el.setAttribute('data-sig', title);
    return false;
  });

  /* ═══ 9 · Home ▸ guide ▸ "A five-minute routine" ═══ the five steps as one strip + the sleeve split */
  var RT_SUB = { 'Read the tape': 'regime · gauges · world board · heat', 'Pick the sleeve': 'value · swing · options', 'Open the row': '→ opens · ⓘ explains',
    'Act on paper first': '★ ＋ ◷ · scored nightly', 'Weekly: check the record': 'track record · Model Hub' };
  IG.pass('home-routine', '#h2-guide .h2-routine', function (box) {
    if (box.closest('.ig-text')) return;                                          // the original, kept behind "Full text"
    var steps = [].slice.call(box.querySelectorAll('.h2-rt'));
    if (steps.length < 3) return;
    var items = [];
    steps.forEach(function (s, i) {
      var t = txt(s.querySelector('b'));
      if (i) items.push('→');
      items.push({ k: 'Step ' + (i + 1), v: esc(t), s: RT_SUB[t] ? esc(RT_SUB[t]) : '' });
    });
    var sleeve = '';
    var st = txt(box).match(/Value\s+(\d+)%\s*·\s*momentum swing\s+(\d+)%\s*·\s*options\s+(\d+)%/i);
    if (st) sleeve = stack([{ v: +st[1], lab: 'Value <b>' + st[1] + '%</b>' }, { v: +st[2], lab: 'Momentum swing <b>' + st[2] + '%</b>' }, { v: +st[3], lab: 'Options <b>' + st[3] + '%</b>' }],
      { k: 'Step 2’s split of capital — the shortlists above follow it' });
    var html = IG.fig('Left to right, every session; each step narrows what the next one looks at.', IG.flow(items, { cls: 'ig-mac-rt', label: 'The five-minute routine' }) + sleeve, { cls: 'ig-mac' });
    var orig = box.outerHTML;
    box.insertAdjacentHTML('beforebegin', html + IG.keepText(orig, 'The five steps in full'));
    box.remove();
  });

  /* ═══ 10 · Home ▸ World board ▸ "How to read a market tile" ═══
     A small copy of the first tile with pins, then its breadth as two meters (value above the 50 / 200-day). */
  function sparkSvg(vals) {
    var v = (vals || []).filter(fin);
    if (v.length < 3) return '';
    var lo = Math.min.apply(null, v), hi = Math.max.apply(null, v), W = 120, H = 30;
    var pts = v.map(function (x, i) { return (i / (v.length - 1) * W).toFixed(1) + ',' + (H - 2 - (H - 4) * pct(x, lo, hi) / 100).toFixed(1); }).join(' ');
    return '<svg class="ig-mac-spark" viewBox="0 0 ' + W + ' ' + H + '" preserveAspectRatio="none" aria-hidden="true"><polyline points="' + pts + '"/></svg>';
  }
  IG.pass('home-world', '#h2-world', function (sec) {
    var head = sec.querySelector(':scope > .h2-sec-h'), tile = sec.querySelector('.h2-tile');
    if (!head || !tile) return false;
    var br = tile.querySelector('.h2-breadth'), tip = br ? br.getAttribute('data-tip') || '' : '';
    var m = tip.match(/(\d+)% of (.+?)'s market VALUE is above its 50-day average \((\d+)% above the 200-day\)/);
    var name = txt(tile.querySelector('.h2-tile-h b')), code = txt(tile.querySelector('.h2-code')), tag = txt(tile.querySelector('.h2-tag')), cap = txt(tile.querySelector('.h2-cap'));
    var cv = tile.querySelector('canvas[data-spark]'), sp = [];
    try { sp = cv ? JSON.parse(cv.getAttribute('data-spark')) : []; } catch (e) { sp = []; }
    var rets = [].slice.call(tile.querySelectorAll('.h2-ret > span')).map(function (s) { var t = txt(s), v = num(t.replace(/^\S+\s/, '')); return '<span class="' + ink(v) + '">' + esc(t) + '</span>'; }).join(' ');
    var fspans = [].slice.call(tile.querySelectorAll('.h2-tile-f > span')).filter(function (s) { return !s.classList.contains('h2-breadth') && !s.classList.contains('h2-tile-go'); }).map(txt);
    var pin = function (n) { return '<span class="ig-pin ig-pin-in">' + n + '</span>'; };
    var thumb = '<div class="ig-mac-wt">'
      + '<div class="ig-mac-wt-h">' + pin(1) + '<b>' + esc(name) + '</b> <span class="ig-mac-mut">' + esc(code) + '</span>' + (tag ? ' <span class="ig-chip">' + esc(tag) + '</span>' : '') + '<span class="ig-mac-wt-c">' + pin(2) + esc(cap) + '</span></div>'
      + '<div class="ig-mac-wrap">' + sparkSvg(sp) + '<span class="ig-pin ig-mac-pin-abs" style="left:97%;top:30%">3</span></div>'
      + '<div class="ig-mac-wt-r">' + pin(4) + rets + '</div>'
      + '<div class="ig-mac-wt-f">' + pin(5) + '<span class="ig-mac-bb"><i style="width:' + (m ? clamp(+m[1], 0, 100) : 0) + '%"></i></span>' + esc(fspans.join(' ')) + '</div></div>';
    var notes = [
      '<b>Name, code and tag</b>: leader / laggard / broad says how the market sits against the others.',
      '<b>Size</b>: market value of the companies this platform covers, and how many.',
      '<b>Curve</b>: the 40 largest names by free float, rebased to 100 over 126 sessions, in local currency.',
      '<b>Returns</b>: the whole market, cap-weighted, from the last complete session (1D) to year to date.',
      '<b>Bar</b>: breadth — the share of the market’s <b>value</b> above its 50-day average — then the 10-year yield and inflation.',
    ];
    var meters = m ? dots({ min: 0, max: 100, bands: [{ to: 50, tone: 'negl' }, { to: 100, tone: 'posl' }], ref: { v: 50, label: '' },
      items: [{ v: +m[1], lab: 'above its 50-day: <b>' + esc(m[1]) + '%</b> of value' }, { v: +m[3], lab: 'above its 200-day: <b>' + esc(m[3]) + '%</b>', dn: true }],
      lo: '0%', hi: '100%' }) : '';
    var body = IG.fig('The first tile, <b>' + esc(name) + '</b>, labelled.', IG.howto({ thumb: thumb, notes: notes }), { cls: 'ig-mac' })
      + (meters ? IG.fig('Its breadth, both ways; the orange tick is half. Weighted by value, so a few megacaps holding up read high here even while most names roll over.', meters, { cls: 'ig-mac' }) : '');
    upsert(head, IG.fold('◧ How to read a market tile', body, 'mac-hworld', 'ig-mac-hw'), [name, m ? m[1] + '/' + m[3] : '', rets.length].join('|'), 'ig-mac-hw');
    return false;
  });

  /* ═══ 11 · Home ▸ "Where money is rotating" ═══ a 3 × 3 corner of the real heat map with pins */
  IG.pass('home-heat', '#h2-heat', function (sec) {
    var head = sec.querySelector(':scope > .h2-sec-h'), tbl = sec.querySelector('table.h2-heat');
    if (!head || !tbl) return false;
    var trs = [].slice.call(tbl.rows);
    if (trs.length < 4) return false;
    var hz = txt(sec.querySelector('.h2-hz.on')) || '';
    var hdr = trs[0], body = trs.slice(1).filter(function (r) { return !r.classList.contains('h2-heat-mk'); }).slice(0, 3), mk = tbl.querySelector('tr.h2-heat-mk');
    var cols = [1, 2, 3].filter(function (j) { return hdr.cells[j]; });
    var pin = function (n) { return '<span class="ig-pin ig-pin-in">' + n + '</span>'; };
    var cell = function (td, p) {
      var st = (td.getAttribute('style') || '').match(/background:[^;]+/);
      return '<td class="ig-mac-hc"' + (st ? ' style="' + esc(st[0]) + '"' : '') + '>' + (p || '') + esc(txt(td)) + '</td>';
    };
    var ex = body[0] && body[0].cells[1];
    var t = '<table class="ig-mac-heat"><tr><th></th>' + cols.map(function (j, i) { return '<th>' + (i === 0 ? pin(2) : '') + esc(txt(hdr.cells[j])) + '</th>'; }).join('') + '</tr>'
      + body.map(function (r, ri) { return '<tr><th>' + (ri === 0 ? pin(1) : '') + esc(txt(r.cells[0])) + '</th>' + cols.map(function (j, ci) { return r.cells[j] ? cell(r.cells[j], ri === 0 && ci === 0 ? pin(3) : '') : '<td></td>'; }).join('') + '</tr>'; }).join('')
      + (mk ? '<tr class="ig-mac-hmk"><th>' + pin(4) + 'Whole market</th>' + cols.map(function (j) { return mk.cells[j] ? cell(mk.cells[j]) : '<td></td>'; }).join('') + '</tr>' : '') + '</table>';
    var tip = ex ? ex.getAttribute('data-tip') || '' : '';
    var tm = tip.match(/^(.+?) · (.+?): (\S+) (on [^(]+|over [^(]+)\(cap-weighted, ([\d,]+) names\)(?:.*?)· (\S+) above the 50-day(?: · 1M leader (\S+) (\S+))?/);
    var notes = [
      '<b>Row</b> = one GICS sector.',
      '<b>Column</b> = one market.',
      tm ? '<b>' + esc(tm[3]) + '</b> = ' + esc(tm[1]) + ' in ' + esc(tm[2]) + ', ' + esc(tm[4].trim()) + ', cap-weighted across ' + esc(tm[5]) + ' names. Green = up, red = down, deeper = bigger.'
        : '<b>Cell</b> = that sector in that market, cap-weighted %. Green = up, red = down, deeper = bigger.',
      '<b>Whole market</b> = every sector of that market together, for comparison.',
    ];
    var hover = tm ? '<div class="ig-sub">Hover a cell for more: here <b>' + esc(tm[6]) + '</b> above the 50-day' + (tm[7] ? ', 1M leader <b>' + esc(tm[7]) + ' ' + esc(tm[8].replace(/\.$/, '')) + '</b>' : '') + '. Click a cell to open Markets on that sector in that country. The window chips' + (hz ? ' (now <b>' + esc(hz) + '</b>)' : '') + ' change every cell.</div>' : '';
    var html = IG.fig('The top-left corner of the map, labelled.', IG.howto({ thumb: t, notes: notes }) + hover, { cls: 'ig-mac' });
    upsert(head, IG.fold('◧ How to read the heat map', html, 'mac-hheat', 'ig-mac-hh'), [hz, ex ? txt(ex) : '', tip.length].join('|'), 'ig-mac-hh');
    return false;
  });

  /* ═══ 12 · Home ▸ Options ▸ Strategy Board ▸ "P(emp) − P(model)" ═══ the first row's two probabilities as a pair */
  IG.pass('home-edge', '#h2-options tr.h2-band', function (band) {
    if (!/Strategy Board/i.test(txt(band))) return;
    var r = band.nextElementSibling;
    if (!r || r.classList.contains('h2-band')) return;
    var tip = r.getAttribute('data-tip') || '';
    var m = tip.match(/profitable\s+([\d.]+)%[^]*?vs\s+([\d.]+)%\s+implied[^]*?([+−-][\d.]+)pp edge over\s+(\d+)\s+days/);
    if (!m) return;
    var sym = txt(r.querySelector('a.sym')), what = txt(r.querySelector('.chip'));
    var cols = (band.cells[0] && band.cells[0].getAttribute('colspan')) || '6';
    var pe = +m[1], pm = +m[2];
    var body = IG.fig('<b>' + esc(sym) + '</b> ' + esc(what) + ', the top row: the same structure, two probabilities of finishing profitable.',
      IG.pair(
        { t: 'P(emp) <b>' + esc(m[1]) + '%</b>', b: IG.meter({ min: 0, max: 100, value: pe, vlab: esc(m[1]) + '%', lo: '0%', hi: '100%' }) + '<span class="ig-s">how often it <b>did</b> finish profitable on the name’s own realised moves</span>' },
        { t: 'P(model) <b>' + esc(m[2]) + '%</b>', b: IG.meter({ min: 0, max: 100, value: pm, vlab: esc(m[2]) + '%', lo: '0%', hi: '100%' }) + '<span class="ig-s">what the option price (its implied volatility) says the odds are</span>' },
        { vs: true })
      + IG.flow([{ k: 'P(emp)', v: esc(m[1]) + '%' }, '−', { k: 'P(model)', v: esc(m[2]) + '%' }, '=', { k: 'Edge', v: '<span class="' + ink(num(m[3])) + '">' + esc(m[3]) + 'pp</span>', s: 'over ' + esc(m[4]) + ' days, from unrounded figures' }])
      + '<div class="ig-sub">Positive = on this name’s own history the structure finished profitable more often than its option price implied. A base rate, not a guarantee.</div>', { cls: 'ig-mac' });
    band.insertAdjacentHTML('afterend', '<tr class="ig-mac-tr"><td colspan="' + esc(cols) + '">' + IG.fold('◧ P(emp) − P(model) in one row', body, 'mac-hedge', 'ig-mac-he') + '</td></tr>');
  });

  /* ═══ 13 · Home ▸ Track record ▸ "Against a coin flip" ═══ hit rates on a meter with the 50% coin flip marked */
  IG.pass('home-track', '#h2-track', function (sec) {
    var head = sec.querySelector(':scope > .h2-sec-h');
    if (!head) return false;
    var tiles = [].slice.call(sec.querySelectorAll('.h2-tk'));
    var pick = function (re) { return tiles.filter(function (t) { return re.test(txt(t.querySelector('h4'))); })[0]; };
    var dp = pick(/^Daily Picks/i), op = pick(/^Options Picks/i);
    if (!dp && !op) return false;
    var bands = [{ to: 50, tone: 'negl', label: 'worse than a coin flip' }, { to: 100, tone: 'posl', label: 'better' }];
    var out = '', sig = [];
    if (dp) {
      var bs = [].slice.call(dp.querySelectorAll('.h2-bar')).map(function (b) { var s = b.querySelectorAll('span'); return { k: txt(s[0]), v: num(txt(s[s.length - 1])) }; }).filter(function (x) { return fin(x.v); });
      var w2 = bs.filter(function (x) { return x.k === 'W2'; })[0] || bs[0];
      if (w2) {
        out += IG.meter({ k: 'Daily Picks <small>share up after ' + (w2.k === 'W2' ? 'two weeks, the 10-session hold' : esc(w2.k)) + ' · W1–W4: ' + bs.map(function (x) { return esc(x.k) + ' ' + x.v.toFixed(1) + '%'; }).join(' · ') + '</small>',
          min: 0, max: 100, value: w2.v, vlab: esc(w2.k) + ' ' + w2.v.toFixed(1) + '%', bands: bands, marks: [{ v: 50, label: 'coin flip' }], lo: '0%', hi: '100%' });
        sig.push(w2.v);
      }
      var vt = txt(dp.querySelector('.h2-verdict')).match(/(\d+) working \/ (\d+) failed \/ (\d+) too early/);
      if (vt) out += stack([{ v: +vt[1], lab: 'working <b>' + vt[1] + '</b>', tone: 'pos' }, { v: +vt[2], lab: 'failed <b>' + vt[2] + '</b>', tone: 'neg' }, { v: +vt[3], lab: 'too early <b>' + vt[3] + '</b>', tone: 'mut' }], { k: 'Daily Picks verdicts' });
    }
    if (op) {
      var hb = [].slice.call(op.querySelectorAll('.h2-bar')).filter(function (b) { return txt(b.querySelector('span')) === 'hit'; })[0];
      var hv = hb ? num(txt(hb.querySelectorAll('span')[1])) : null;
      if (fin(hv)) { out += IG.meter({ k: 'Options Picks <small>share of graded structures that finished profitable</small>', min: 0, max: 100, value: hv, vlab: hv.toFixed(1) + '%', bands: bands, marks: [{ v: 50, label: 'coin flip' }], lo: '0%', hi: '100%' }); sig.push(hv); }
    }
    if (!out) return false;
    var html = IG.fig('How often the calls finished up, against a coin flip. The median and the mean can disagree: Daily Picks is a tail-frequency finder, so take the whole list.', out, { cls: 'ig-mac' });
    upsert(head, IG.fold('◧ Against a coin flip', html, 'mac-htrack', 'ig-mac-ht'), sig.join('|'), 'ig-mac-ht');
    return false;
  });
})();
