/* Macro face pages (2026-09-30; rebuilt from the 2026-09-25 insight layer).

   The four cross-asset Macro faces — 📊 Risk gauges, 💱 FX, 🛢 Commodities, ₿ Crypto —
   used to open on one long insight block (1,200-1,600 words) stacked above the board,
   which pushed the board two to four screens down. Each face is now a set of PAGES
   under the face row:

     Summary    the verdict, tiles, one chart, what to do, what the evidence says
     <board>    the face's own board / table (FX splits the currency board from the pairs)
     <stocks>   commodities and crypto: which stocks carry the move
     Evidence   the long reading: findings in full, tables, rules that found no edge, inputs

   Hash: #macro/<face>/<page>; the first page stays out of the hash. app.js owns the
   route (MACRO_PAGES, macroRoute, macroHash, state.macroPage); this file paints.

   Exposes:
     window.macroFaceTop(face, env, legacy)   → everything above the face's table
     window.macroBackdropHtml(curFace)        → the four-pill backdrop line, every Macro face
     window.macroInsightsHtml(face, env)      → compat for a cached app.js: the Summary cards
     window.macroInsightsFeed()               → the loaded feed
     window.MacroInsights = { kit, register } → web/macro_pages.js adds the face-specific pages

   House rules kept from the insight layer: nothing here measures anything, it paints
   web/data/macro_insights.json (contract: macro_insights/FEED_SCHEMA.md) and the face's
   own data file. Label pills are never green/red; signed VALUES keep the subtle pos/neg
   ink. A missing feed opens the face on its board; an exception anywhere hands the face
   back to the legacy top, so the boards paint exactly as before.
   esc/state/render/DATA_DIR/curMacroFace/syncViewHash are app.js globals resolved at
   call time. */
(function () {
  'use strict';
  const MI = { data: undefined, loading: null, open: new Set(), page: {}, bound: false, scrollTo: null };
  const FACES = ['gauges', 'fx', 'commodities', 'crypto'];
  const NAMES = { gauges: 'Risk', fx: 'Dollar', commodities: 'Oil/metals', crypto: 'Crypto' };

  /* [id, label, tip]. Ids must match MACRO_PAGES in app.js (the router validates against that list). */
  const T_SUM = 'The read in one screen: the verdict, where things stand, what to do and what the evidence says.';
  const T_EVD = 'Everything behind the summary: the full reading, each finding with its measured base rate, the tables, the rules that found no edge and the age of every input.';
  const PAGES = {
    gauges: [
      ['summary', 'Summary', T_SUM],
      ['board', 'Instruments', 'The instrument board: risk gauges, credit, treasury yields, futures and the per-country index blocks, with the swing-engine regime strip.'],
      ['evidence', 'Evidence', T_EVD],
    ],
    fx: [
      ['summary', 'Summary', T_SUM],
      ['board', 'Currency board', 'Every cross among 27 currencies on one grid. Read a row left to right: all green = that currency strengthened against the board.'],
      ['pairs', 'Pairs table', 'One row per pair, priced in USD, SGD or INR: momentum, ATR, carry, range position and trend.'],
      ['evidence', 'Evidence', T_EVD],
    ],
    commodities: [
      ['summary', 'Summary', T_SUM],
      ['board', 'Futures board', 'The eleven benchmark futures with their term structure: backwardation or contango, the spread and the roll.'],
      ['stocks', 'Stock exposure', 'Which stocks and baskets carry a measured commodity beta, and what this month’s commodity moves map to.'],
      ['evidence', 'Evidence', T_EVD],
    ],
    crypto: [
      ['summary', 'Summary', T_SUM],
      ['board', 'Coins', 'The top coins by market value, one row per coin, with the cap-weighted composite and breadth.'],
      ['stocks', 'Linked stocks', 'The stocks that move with bitcoin, ranked by beta, and the Monday weekend-gap monitor.'],
      ['evidence', 'Evidence', T_EVD],
    ],
  };
  const INSIGHT_PAGES = ['summary', 'stocks', 'evidence'];     // need the face's block in the feed
  const TABLE_PAGES = { gauges: ['board'], fx: ['pairs'], commodities: ['board'], crypto: ['board'] };   // the face's own table shows under these
  const HZ_PAGES = { fx: ['board'] };                          // the Δ-horizon row in the chrome applies to these
  const PAGE_FN = {};                                          // face → page → builder, filled by register()

  const E = s => (typeof esc === 'function' ? esc(s) : String(s).replace(/[&<>"']/g, c => (
    { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c])));
  const nil = v => v === null || v === undefined || (typeof v === 'number' && !isFinite(v));
  const n2 = (v, d) => Number(v).toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
  /* a value that rounds to zero at the printed precision carries no sign: "0.0%", never "−0.0%" */
  const sgn = (v, d) => { const z = Number(Math.abs(v).toFixed(d || 0)) === 0; return (z ? '' : v > 0 ? '+' : v < 0 ? '−' : '') + n2(Math.abs(v), d); };
  const ink = v => (nil(v) || v === 0 ? '' : v > 0 ? 'mi-pos' : 'mi-neg');
  const ord = p => { const n = Math.round(p); const t = n % 100; return n + ((t > 10 && t < 14) ? 'th' : ({ 1: 'st', 2: 'nd', 3: 'rd' }[n % 10] || 'th')); };
  const pct = (v, d) => (nil(v) ? '—' : sgn(v * 100, d === undefined ? 1 : d) + '%');          // a FRACTION → "+12.3%"
  const num = v => (nil(v) ? '—' : n2(v, Math.abs(v) >= 1000 ? 0 : Math.abs(v) >= 10 ? 1 : 2));   // a level, smart decimals
  const cap = s => (s ? s.charAt(0).toUpperCase() + s.slice(1) : s);
  const warn = (m, e) => { try { console.warn(m, e); } catch (x) { /* ignore */ } };

  function dataDir() { return (typeof DATA_DIR !== 'undefined') ? DATA_DIR : './data/'; }
  function curFace() {
    try { return typeof curMacroFace === 'function' ? curMacroFace() : null; } catch (e) { return null; }
  }
  function rerender() { if (typeof render === 'function') { try { render(); } catch (e) { warn('macro pages: render failed', e); } } }
  function load() {
    if (MI.data !== undefined || MI.loading) return;
    MI.loading = fetch(dataDir() + 'macro_insights.json', { cache: 'no-store' })
      .then(r => (r.ok ? r.json() : null)).catch(() => null)
      .then(d => {
        MI.data = (d && d.faces && typeof d.faces === 'object') ? d : null;
        if (curFace()) rerender();                 // also when the feed is absent: the face falls back to its board
      });
  }
  function feed() { if (MI.data === undefined) load(); return MI.data || null; }

  /* ---------------- which page ---------------- */
  function store() {
    try { if (typeof state !== 'undefined' && state) return state.macroPage || (state.macroPage = {}); } catch (e) { /* no app */ }
    return MI.page;
  }
  function pageOf(face) {
    const id = store()[face];
    return (PAGES[face] || []).some(p => p[0] === id) ? id : 'summary';
  }
  function goPage(face, id, openKey) {
    if (!PAGES[face] || !PAGES[face].some(p => p[0] === id)) return;
    store()[face] = id;
    if (openKey) { MI.open.delete('!' + openKey); MI.open.add(openKey); }
    MI.scrollTo = openKey || '#top';
    try { if (typeof syncViewHash === 'function') syncViewHash(); } catch (e) { /* file:// */ }
    rerender();
    afterPaint();
  }
  function afterPaint() {
    const want = MI.scrollTo; MI.scrollTo = null;
    if (!want) return;
    try {
      const pg = document.querySelector('#custom-top > .mi-page');
      if (!pg) return;
      if (want === '#top') { if (pg.getBoundingClientRect().top < 0) pg.scrollIntoView({ block: 'start' }); return; }
      const el = pg.querySelector('[data-mi-key="' + String(want).replace(/["\\]/g, '') + '"]');
      if (!el) return;
      if (el.tagName === 'DETAILS') el.open = true;
      el.scrollIntoView({ block: 'center' });
      el.classList.add('mi-flash');
      setTimeout(() => el.classList.remove('mi-flash'), 1600);
    } catch (e) { /* cosmetic */ }
  }

  /* ---------------- small text tools ---------------- */
  /* First clause of engine prose: up to the first "." or ";" that sits outside
     brackets and is followed by a space, at least `min` characters in. */
  function lead(s, min) {
    s = String(s || '').trim();
    let depth = 0;
    for (let i = 0; i < s.length; i++) {
      const c = s[i];
      if (c === '(') depth++;
      else if (c === ')') depth = Math.max(0, depth - 1);
      else if (depth === 0 && i >= (min || 40) && (c === '.' || c === ';') && /\s/.test(s[i + 1] || '')) {
        const next = s.slice(i + 1).trim()[0] || '';
        if (c === '.' && !/[A-Z0-9(₹$"'“]/.test(next)) continue;            // "e.g. x", "vs. y"
        return [s.slice(0, i + (c === '.' ? 1 : 0)).trim(), cap(s.slice(i + 1).trim())];
      }
    }
    return [s, ''];
  }
  /* long engine prose, folded: the first clause, with the rest one click away */
  function fold(text, key, min, moreLabel) {
    const s = String(text || '');
    const p = lead(s, min || 40);
    if (!p[1]) return E(s);
    const open = MI.open.has(key);
    return E(open ? s : p[0]) + ` <button type="button" class="mi-lnk" data-mi-toggle="${E(key)}">${open ? 'less' : E(moreLabel || 'more')}</button>`;
  }
  const stripEq = s => cap(String(s || '').replace(/^For your equities:\s*/i, '').trim());
  /* A recommendation is written "Do this: why." or "Topic: do this; why." — split it
     into a short topic tag, the action line and the detail. A feed that carries
     explicit `action` / `detail` / `topic` fields wins over this heuristic. */
  function splitRec(text) {
    const s = String(text || '').trim();
    const cut = (str, ch, maxAt) => {
      let depth = 0;
      for (let i = 0; i < str.length && i <= maxAt; i++) {
        const c = str[i];
        if (c === '(') depth++;
        else if (c === ')') depth = Math.max(0, depth - 1);
        else if (depth === 0 && c === ch && str[i + 1] === ' ') return i;
      }
      return -1;
    };
    let topic = '', rest = s, head, tail;
    const t = cut(s, ':', 22);
    if (t > 0) { topic = s.slice(0, t); rest = s.slice(t + 1).trim(); }
    const c = cut(rest, ':', 100);
    if (c > 0) { head = rest.slice(0, c); tail = rest.slice(c + 1).trim(); }
    else { const p = lead(rest, 25); head = p[0]; tail = p[1]; }
    return { topic, head: cap(head), tail: cap(tail) };
  }
  /* "VIX (S&P 500 30-day implied vol)" → name "VIX", def "S&P 500 30-day implied vol";
     "WTI 1M move (roll-free), pct of 5y" → name "WTI 1M move", basis "5y"; a trailing
     ", %" or ", pt" becomes the unit. */
  function chipName(label) {
    let s = String(label || ''), def = '', basis = '', unit = '';
    const a = s.indexOf('(');
    if (a >= 0) {
      let depth = 0, b = -1;
      for (let i = a; i < s.length; i++) {
        if (s[i] === '(') depth++;
        else if (s[i] === ')' && --depth === 0) { b = i; break; }
      }
      if (b > a) { def = s.slice(a + 1, b); s = (s.slice(0, a).trim() + s.slice(b + 1)).trim(); }
    }
    const m = /,\s*pct of (\d+y)$/i.exec(s);
    if (m) { basis = m[1]; s = s.slice(0, m.index); }
    const u = /,\s*(%|pt)$/.exec(s);
    if (u) { unit = u[1]; s = s.slice(0, u.index); }
    return { name: s.trim(), def, basis, unit };
  }
  const tbl = (b, id) => ((b && b.tables) || []).find(t => t && t.id === id && Array.isArray(t.rows) && t.rows.length) || null;

  /* ---------------- evidence formatting (unchanged from the 2026-09-25 layer) ---------------- */
  /* The unit an effect is stated in follows the evidence metric: mean_diff → % points
     of return, rate_diff / sign_odds → pp of odds, beta → a plain coefficient. Older
     crypto rows carry no metric; their target text says which it is. */
  function evKind(ev) {
    const m = ev.metric, t = String(ev.target || '');
    if (m === 'beta') return 'num';
    if (m === 'rate_diff' || m === 'sign_odds') return 'pp';
    if (m === 'mean_diff') return 'pct';
    if (/spearman|rank/i.test(t)) return 'num';
    if (/share|same sign|dip|>=/i.test(t)) return 'pp';
    return 'pct';
  }
  function evFmt(ev, v, signed) {
    if (nil(v)) return '—';
    const k = evKind(ev);
    if (k === 'num') return signed ? sgn(v, 2) : n2(v, 2);
    const x = v * 100;
    return (signed ? sgn(x, k === 'pp' ? 1 : 2) : n2(x, k === 'pp' ? 1 : 2)) + (k === 'pp' ? ' pp' : '%');
  }
  function evLevel(ev, v) {             // a rate or a return level, not a difference
    if (nil(v)) return '—';
    const k = evKind(ev);
    if (k === 'num') return n2(v, 2);
    return n2(v * 100, k === 'pp' ? 1 : 2) + '%';
  }
  /* pos/neg ink only where the sign is a gain or a loss (a return). A gap in ODDS is not:
     +8.8 pp more dips is not good news, so odds and coefficients print in plain ink. */
  const evInk = (ev, v) => (ev.label === 'NULL' ? 'muted' : evKind(ev) === 'pct' ? ink(v) : '');   // and a no-edge result gets no ink at all
  function halvesOk(ev) {
    const h = ev.split_half, d = ev.diff;
    if (!Array.isArray(h) || nil(h[0]) || nil(h[1]) || nil(d) || d === 0) return null;
    return Math.sign(h[0]) === Math.sign(d) && Math.sign(h[1]) === Math.sign(d);
  }
  const LABEL_CLS = { VALIDATED: 'mi-lab-val', PROVISIONAL: 'mi-lab-prov', DESCRIPTIVE: 'mi-lab-grey', NULL: 'mi-lab-null', FACT: 'mi-lab-fact' };
  const LABEL_WORD = { VALIDATED: 'Validated', PROVISIONAL: 'Provisional', DESCRIPTIVE: 'Descriptive', NULL: 'No edge', FACT: 'Fact' };
  const LABEL_TIP = {
    VALIDATED: 'VALIDATED: the 95% range excludes zero, both halves of history agree in sign, at least 20 separate windows and 10 episodes, and it survives the false-discovery check (q ≤ 0.10) across every macro test.',
    PROVISIONAL: 'PROVISIONAL: the 95% range excludes zero (or the 90% range does) but one of the other VALIDATED checks fails — read it as a tilt, not a rule.',
    DESCRIPTIVE: 'DESCRIPTIVE: context only — the range includes zero or there were too few cases to test.',
    NULL: 'NO EDGE (NULL): a test stated in advance that found no edge on our own history.',
    FACT: 'FACT: arithmetic (currency translation, hedge cost), not a statistical claim.',
  };
  function labPill(label) {
    const lab = String(label || 'DESCRIPTIVE');
    const base = lab.split(' ')[0];                          // table labels can read "VALIDATED (weight)"
    const word = LABEL_WORD[base] ? LABEL_WORD[base] + lab.slice(base.length) : lab;
    return `<span class="mi-lab ${LABEL_CLS[base] || 'mi-lab-grey'}" data-tip="${E(LABEL_TIP[base] || lab)}">${E(word)}</span>`;
  }
  /* The effect as a picture: the tick is zero, the band the 95% range, the dot the
     estimate. A band that crosses the tick is not separable from noise. */
  function effect(ev) {
    if (!ev || ev.label === 'FACT' || nil(ev.diff)) return '';
    const ci = Array.isArray(ev.ci) && !nil(ev.ci[0]) && !nil(ev.ci[1]) ? [Math.min(ev.ci[0], ev.ci[1]), Math.max(ev.ci[0], ev.ci[1])] : null;
    const m = Math.max(Math.abs(ev.diff), ci ? Math.abs(ci[0]) : 0, ci ? Math.abs(ci[1]) : 0) * 1.15 || 1;
    const x = v => Math.max(0, Math.min(100, 50 + (v / m) * 50));
    const clear = ci && (ci[0] > 0 || ci[1] < 0);
    const tip = `Difference vs ${!nil(ev.base_raw) && ev.base_raw !== ev.base ? 'a volatility-matched day' : 'an ordinary day'}: ${evFmt(ev, ev.diff, true)}`
      + (ci ? `; 95% range ${evFmt(ev, ci[0], true)} to ${evFmt(ev, ci[1], true)}` : '')
      + '. The tick is zero, the band is the 95% range, the dot is the estimate: a band that crosses the tick is not separable from noise.'
      + (evKind(ev) === 'pp' ? ' pp = percentage points of odds.' : '');
    return `<div class="mi-eff" data-tip="${E(tip)}"><span class="mi-eff-t"><i class="z"></i>`
      + (ci ? `<i class="ci" style="left:${x(ci[0]).toFixed(1)}%;width:${(x(ci[1]) - x(ci[0])).toFixed(1)}%"></i>` : '')
      + `<i class="pt${clear ? ' clear' : ''}" style="left:${x(ev.diff).toFixed(1)}%"></i></span>`
      + `<b class="${evInk(ev, ev.diff)}">${E(evFmt(ev, ev.diff, true))}</b></div>`;
  }
  function evMeta(ev) {
    if (!ev) return '';
    if (ev.label === 'FACT') return 'arithmetic';
    const bits = [];
    if (!nil(ev.n_eff)) bits.push(`<span data-tip="Separate, non-overlapping windows the rule could be judged on — the honest sample size.">${E(ev.n_eff)} windows</span>`);
    const h = halvesOk(ev);
    if (h !== null) bits.push(`<span data-tip="Whether the effect keeps its sign in the first and second half of the history.">halves ${h ? 'agree' : 'disagree'}</span>`);
    return bits.join(' · ');
  }
  function flatInputs(o, pre, out) {
    if (out.length > 40) return out;
    if (o && typeof o === 'object' && !Array.isArray(o)) {
      for (const [k, v] of Object.entries(o)) flatInputs(v, pre ? pre + '.' + k : k, out);
    } else out.push([pre, Array.isArray(o) ? o.join(', ') : o]);
    return out;
  }
  function evDrawer(id, ev) {
    if (!ev) return '<div class="mi-drawer muted">Evidence entry missing from the feed.</div>';
    const row = (k, v, tip) => (nil(v) || v === '' ? '' : `<dt${tip ? ` data-tip="${E(tip)}"` : ''}>${E(k)}</dt><dd>${v}</dd>`);
    const ci = Array.isArray(ev.ci) && !nil(ev.ci[0]) ? `${E(evFmt(ev, ev.ci[0], true))} to ${E(evFmt(ev, ev.ci[1], true))}` : '';
    const h = Array.isArray(ev.split_half) ? `${E(evFmt(ev, ev.split_half[0], true))} then ${E(evFmt(ev, ev.split_half[1], true))}` : '';
    let body = row('Rule', E(ev.rule || '')) + row('Target', E(ev.target || '')) +
      row('Horizon', nil(ev.horizon) ? '' : E(ev.horizon + ' sessions'));
    if (ev.label === 'FACT') {
      const ins = flatInputs(ev.inputs || {}, '', []).slice(0, 40)
        .map(([k, v]) => `${E(k)} ${E(nil(v) ? '—' : v)}`).join(' · ');
      body += row('Inputs', `<span class="mi-small">${ins}</span>`);
    } else {
      body += row('Cases', `n ${E(nil(ev.n) ? '—' : ev.n)} · n_eff ${E(nil(ev.n_eff) ? '—' : ev.n_eff)} · episodes ${E(nil(ev.n_episodes) ? '—' : ev.n_episodes)}`,
        'n = condition days with a complete forward window; n_eff = non-overlapping windows (the honest sample size); episodes = separate runs of the condition.') +
        row('Condition', E(evLevel(ev, ev.mean)), 'The average outcome on condition days (for a 0/1 event: how often it happened).') +
        row('Base', E(evLevel(ev, ev.base)) + (nil(ev.base_raw) || ev.base_raw === ev.base ? '' : ` <span class="muted">(all days ${E(evLevel(ev, ev.base_raw))})</span>`),
          'What an ordinary (or volatility-matched) day gave over the same window.') +
        row('Difference', `<b class="${evInk(ev, ev.diff)}">${E(evFmt(ev, ev.diff, true))}</b>`) +
        row('95% range', ci, 'Moving-block bootstrap range of the difference: if it spans zero, the edge is not separable from noise.') +
        row('Halves', h, 'The effect in the first and second half of the sample by date — a real effect keeps its sign in both.') +
        row('q (BH)', nil(ev.q_bh) ? '' : E(n2(ev.q_bh, 3)), 'Benjamini–Hochberg false-discovery q across every macro test on all four faces; ≤ 0.10 is required for VALIDATED.') +
        row('Material', ev.material === true ? 'yes' : ev.material === false ? 'no (under ¼ of the target’s own swing)' : '');
      if (Array.isArray(ev.reasons) && ev.reasons.length) body += row('Why not VALIDATED', E(ev.reasons.join('; ')));
    }
    body += row('Span', Array.isArray(ev.span) ? E(ev.span.join(' → ')) : '') +
      row('Method', `<span class="mi-small">${E(ev.method || '')}</span>`) +
      row('Measured', E(String(ev.measured_at || '').replace('T', ' ').replace('Z', ' UTC'))) +
      row('Evidence id', `<code>${E(id)}</code>`);
    return `<dl class="mi-drawer">${body}</dl>`;
  }

  /* ---------------- figures ---------------- */
  /* where a value sits in its own history: a 0–100 track, quartile ticks, one marker */
  function meter(pctl) {
    if (nil(pctl)) return '';
    const p = Math.max(0, Math.min(100, pctl));
    return `<span class="mi-meter${(p >= 90 || p <= 10) ? ' rare' : ''}"><i style="left:${p.toFixed(1)}%"></i></span>`;
  }
  /* signed bar on a centre-zero track; v and max in the same unit */
  function sbar(v, max, cls) {
    if (nil(v) || !max) return `<span class="mi-sbar ${cls || ''}"></span>`;
    const w = Math.min(50, Math.abs(v) / max * 50);
    return `<span class="mi-sbar ${cls || ''}"><i class="${v >= 0 ? 'p' : 'n'}" style="width:${w.toFixed(1)}%"></i></span>`;
  }
  /* positive bar from the left */
  function pbar(v, max, cls) {
    const w = (nil(v) || !max) ? 0 : Math.max(0, Math.min(100, v / max * 100));
    return `<span class="mi-pbar ${cls || ''}"><i style="width:${w.toFixed(1)}%"></i></span>`;
  }
  /* a line of daily closes; `ref` draws a dashed level (a trigger) across it */
  function spark(arr, o) {
    o = o || {};
    const a = (Array.isArray(arr) ? arr : []).filter(v => typeof v === 'number' && isFinite(v));
    if (a.length < 8) return '';
    let lo = Math.min.apply(null, a), hi = Math.max.apply(null, a);
    const ref = (typeof o.ref === 'number' && isFinite(o.ref)) ? o.ref : null;
    if (ref !== null) { lo = Math.min(lo, ref); hi = Math.max(hi, ref); }
    const pad = (hi - lo) * 0.1 || Math.abs(hi) * 0.01 || 1;
    lo -= pad; hi += pad;
    const W = 120, H = 30;
    const y = v => (H - ((v - lo) / (hi - lo)) * H).toFixed(1);
    const pts = a.map((v, i) => ((i / (a.length - 1)) * W).toFixed(1) + ',' + y(v)).join(' ');
    return `<svg class="mi-spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true">`
      + (ref !== null ? `<line class="ref" x1="0" x2="${W}" y1="${y(ref)}" y2="${y(ref)}"/>` : '')
      + `<polyline points="${pts}"/></svg>`;
  }

  /* ---------------- building blocks ---------------- */
  const PRIV = ' <span class="mi-priv" data-tip="From your own watchlists, picks or holdings — stripped from the public build.">your list</span>';
  const go = (label, page, openKey, cls) =>
    `<button type="button" class="${cls || 'mi-lnk'}" data-mi-go="${E(page)}"${openKey ? ` data-mi-open="${E(openKey)}"` : ''}>${E(label)}</button>`;
  /* k, v, s, meter, spark are HTML the caller has already escaped */
  function tile(t) {
    return `<div class="mi-tile${t.tone ? ' mi-t-' + t.tone : ''}${t.cls ? ' ' + t.cls : ''}"${t.tip ? ` data-tip="${E(t.tip)}"` : ''}>`
      + `<span class="k">${t.k || ''}</span><span class="v">${t.v || '—'}</span>`
      + (t.spark || '') + (t.meter || '') + (t.s ? `<span class="s">${t.s}</span>` : '') + `</div>`;
  }
  function card(title, body, o) {
    o = o || {};
    return `<section class="mi-c${o.cls ? ' ' + o.cls : ''}"${o.key ? ` data-mi-key="${E(o.key)}"` : ''}>`
      + `<header class="mi-c-h"><span class="mi-c-t"${o.tip ? ` data-tip="${E(o.tip)}"` : ''}>${E(title)}</span>`
      + (o.hint ? `<span class="mi-c-u">${o.hint}</span>` : '') + (o.more ? `<span class="mi-c-more">${o.more}</span>` : '') + `</header>`
      + `<div class="mi-c-b">${body}</div></section>`;
  }
  /* a fold for the long explanation; with a key it stays open across repaints (sorting the table repaints the top) */
  function how(html, label, key) {
    return html ? `<details class="mi-how"${key ? ` data-mi-key="${E(key)}"${MI.open.has(key) ? ' open' : ''}` : ''}><summary>${E(label || 'How to read this')}</summary><div class="mi-how-b">${html}</div></details>` : '';
  }
  /* a chip whose value is a fractional move ("3-month move", "1M change", "vs its 200-day
     average") prints as a signed %. Case-sensitive on purpose: MOVE the bond-vol index is a level. */
  const chipIsMove = c => /\b(move|change)\b|vs its/.test((c && c.label) || '');
  function chipVal(c) {
    const v = c.value;
    if (nil(v)) return '—';
    if (chipIsMove(c)) return sgn(v * 100, 1) + '%';
    return n2(v, Math.abs(v) >= 10 ? 1 : 2);
  }
  function chipTip(c) {
    const since = c.hist_from ? ' since ' + String(c.hist_from).slice(0, 4) : '';
    const rng = (!nil(c.lo1y) && !nil(c.hi1y)) ? ` · 1-year range ${chipVal(Object.assign({}, c, { value: c.lo1y }))} to ${chipVal(Object.assign({}, c, { value: c.hi1y }))}` : '';
    return `${c.label}: ${chipVal(c)}${nil(c.pctl) ? '' : ', higher than ' + n2(c.pctl, 0) + '% of its own history' + since}${rng}${c.as_of ? ' · as of ' + c.as_of : ''}`;
  }
  function chipBasis(c, nm) {
    if (nil(c.pctl)) return '';
    return ord(c.pctl) + ' pct' + (nm.basis ? ' of ' + nm.basis : c.hist_from ? ' since ' + String(c.hist_from).slice(0, 4) : '');
  }
  function chipTile(c, o) {
    o = o || {};
    const nm = chipName(c.label);
    const rare = !nil(c.pctl) && (c.pctl >= 90 || c.pctl <= 10);
    /* a bare ticker-like name keeps its short definition beside it: "OVX · oil implied vol" */
    const name = o.name || (nm.name.length <= 6 && nm.def && nm.def.length <= 28 ? nm.name + ' · ' + nm.def : nm.name);
    return tile({
      k: E(name), tone: rare ? 'warn' : '', tip: chipTip(c),
      v: `<span class="${chipIsMove(c) ? ink(c.value) : ''}">${E(chipVal(c))}</span>` + (nm.unit ? `<small>${nm.unit === '%' ? '%' : ' ' + E(nm.unit)}</small>` : ''),
      meter: meter(c.pctl), s: E(chipBasis(c, nm)),
    });
  }
  /* the same chips as dense rows: name · value · where it sits in its history */
  function levelsCard(title, chips, o) {
    o = o || {};
    const cs = (chips || []).filter(Boolean);
    if (!cs.length) return '';
    const rows = cs.map(c => {
      const nm = chipName(c.label);
      const name = o.name ? o.name(c, nm) : nm.name;
      return `<div class="mi-lv" data-tip="${E(chipTip(c))}"><span class="n">${name}</span>`
        + `<b class="${chipIsMove(c) ? ink(c.value) : ''}">${E(chipVal(c))}${nm.unit ? (nm.unit === '%' ? '%' : ' ' + E(nm.unit)) : ''}</b>`
        + meter(c.pctl) + `<span class="p">${nil(c.pctl) ? '' : E(ord(c.pctl))}</span></div>`;
    }).join('');
    return card(title, `<div class="mi-lvs">${rows}</div>`, Object.assign({ hint: 'marker = percentile of its own history' }, o));
  }

  function callHtml(face, b, d, o) {
    o = o || {};
    const v = b.verdict || {};
    const bd = ((d && d.backdrop) || []).find(x => x && x.face === face) || {};
    const line = bd.line || lead(v.text, 40)[0];
    const tone = v.tone === 'amber' ? 'warn' : v.label ? 'info' : 'mute';
    const lab = v.label
      ? `<span class="mi-call-lab" data-tip="The verdict word is shown only when at least one input it reads is VALIDATED on our own history.">${E(v.label)}</span>`
      : `<span class="mi-call-lab mi-call-state" data-tip="No verdict word: nothing this face reads is VALIDATED as a signal, so it states where things stand, not what to do.">State</span>`;
    return `<div class="mi-call mi-t-${tone}">${lab}<div class="mi-call-b">${E(line)}</div>${o.extra || ''}`
      + (o.compat ? '' : go('Full reading →', 'evidence', face + ':verdict')) + `</div>`;
  }
  function equityHtml(face, b) {
    const s = stripEq((b.verdict || {}).equity_line);
    if (!s) return '';
    const rest = lead(s, 40)[1];
    return `<div class="mi-eq"><span class="mi-k">For your equities</span><span class="mi-eq-t">`
      + fold(s, face + ':eq', 40, /^Worked example/i.test(rest) ? 'worked example' : 'more') + `</span></div>`;
  }
  function changedHtml(face, d) {
    const ch = (((d && d.changed) || {})[face] || []).filter(Boolean);
    if (!ch.length) return '';
    return `<div class="mi-changed"><span class="mi-k">Changed since last session</span>`
      + ch.map(c => `<span class="mi-chg">${E(String(c.what || '').replace(/^chip\s+/, ''))} <b>${E(nil(c.from) ? '—' : c.from)} → ${E(nil(c.to) ? '—' : c.to)}</b></span>`).join('') + `</div>`;
  }
  function freshBadge(b) {
    const fr = Array.isArray(b.freshness) ? b.freshness : [];
    if (!fr.length) return '';
    const bad = fr.filter(x => x && x.ok === false);
    const tip = bad.length
      ? 'Stale inputs — discount the readings that use them: ' + bad.map(x => `${x.input} as of ${x.as_of || '?'} (${nil(x.age) ? '?' : x.age}d old, allowed ${x.expected_lag})`).join('; ')
      : `All ${fr.length} inputs are inside their allowed lag. Per-input ages are on the Evidence page.`;
    return `<span class="mi-fresh${bad.length ? ' stale' : ''}" data-tip="${E(tip)}"><i></i>${bad.length ? `${bad.length} of ${fr.length} inputs stale` : `${fr.length} inputs current`}</span>`;
  }
  /* how much of what this face tested is proven: one stacked bar over the evidence labels */
  function labelMix(b) {
    const c = {};
    Object.keys(b.evidence || {}).forEach(k => { const l = ((b.evidence[k] || {}).label) || 'DESCRIPTIVE'; c[l] = (c[l] || 0) + 1; });
    const order = ['VALIDATED', 'PROVISIONAL', 'DESCRIPTIVE', 'NULL', 'FACT'].filter(k => c[k]);
    if (!order.length) return '';
    return `<span class="mi-mix" data-tip="${E('Every rule and fact behind this face, by label: ' + order.map(k => c[k] + ' ' + LABEL_WORD[k].toLowerCase()).join(', ') + '. Only VALIDATED ones may change an action.')}">`
      + order.map(k => `<i class="${LABEL_CLS[k]}" style="flex:${c[k]}"></i>`).join('') + `</span>`
      + `<span class="mi-mix-l">` + order.map(k => `<span><i class="${LABEL_CLS[k]}"></i>${c[k]} ${E(LABEL_WORD[k].toLowerCase())}</span>`).join('') + `</span>`;
  }

  /* ---------------- "Do next": ranked action cards ---------------- */
  function actionsCard(face, b, o) {
    o = o || {};
    const ev = b.evidence || {}, fBy = {};
    (b.findings || []).forEach(f => { if (f) fBy[f.id] = f; });
    const rs = (b.recs || []).filter(Boolean).slice().sort((a, c) => (a.rank || 0) - (c.rank || 0));
    if (!rs.length) return '';
    const items = rs.map((r, i) => {
      const sp = r.action ? { topic: r.topic || '', head: r.action, tail: r.detail || '' } : splitRec(r.text);
      const f = fBy[(r.finding_ids || [])[0]], e = f ? ev[f.evidence_id] : null;
      const key = face + ':r:' + (r.rank || i + 1);
      const ap = (Array.isArray(r.applies_to) ? r.applies_to : []).slice(0, 6).map(a => `<span class="mi-tagc">${E(a)}</span>`).join('');
      return `<li class="mi-act"><span class="mi-act-n">${E(r.rank || i + 1)}</span><div class="mi-act-b">`
        + (sp.topic ? `<span class="mi-act-topic">${E(sp.topic)}</span>` : '')
        + `<b class="mi-act-h">${E(sp.head)}</b>`
        + (sp.tail ? `<p class="mi-act-d">${fold(sp.tail, key, 25)}</p>` : '')
        + `<div class="mi-act-f">${e ? labPill(e.label) : ''}${ap}${r.private ? PRIV : ''}`
        + (f && !o.compat ? go('why →', 'evidence', face + ':f:' + f.id) : '') + `</div></div></li>`;
    }).join('');
    return card('Do next', `<ol class="mi-acts">${items}</ol>`, { hint: 'ranked', cls: 'mi-c-acts' });
  }

  /* ---------------- findings: compact cards (Summary) and in full (Evidence) ---------------- */
  function findingCard(face, f, ev, o) {
    const key = face + ':f:' + f.id, iKey = key + ':i';
    const impl = stripEq(f.implication);
    return `<article class="mi-f${f.live ? ' live' : ''}">`
      + `<header class="mi-f-h">`
      + (f.live ? `<span class="mi-live" data-tip="The condition holds today.">live</span>` : `<span class="mi-live off" data-tip="The condition does not hold today.">not live</span>`)
      + (ev ? labPill(ev.label) : '') + `</header>`
      + `<h4>${E(f.title)}</h4>`
      + (f.today ? `<p class="mi-f-today mi-clip2">${E(f.today)}</p>` : '')
      + effect(ev)
      + (impl ? `<p class="mi-f-impl">${fold(impl, iKey, 40)}</p>` : '')
      + `<footer class="mi-f-f"><span class="muted">${evMeta(ev)}</span>${(o && o.compat) ? '' : go('Details →', 'evidence', key)}</footer></article>`;
  }
  function findingsSection(face, b, o) {
    const ev = b.evidence || {};
    const fs = (b.findings || []).filter(Boolean).slice(0, 5);
    if (!fs.length) return '';
    return `<section class="mi-sec"><header class="mi-sec-h"><span class="mi-c-t">What the evidence says</span>`
      + `<span class="mi-c-u">${labelMix(b)}</span>`
      + ((o && o.compat) ? '' : `<span class="mi-c-more">${go('All evidence →', 'evidence')}</span>`) + `</header>`
      + `<div class="mi-fs">${fs.map(f => findingCard(face, f, ev[f.evidence_id], o)).join('')}</div></section>`;
  }
  function findingFull(face, f, ev) {
    const key = face + ':f:' + f.id;
    return `<details class="mi-acc" data-mi-key="${E(key)}"${MI.open.has(key) ? ' open' : ''}>`
      + `<summary><span class="mi-acc-t">${E(f.title)}</span>`
      + (f.live ? `<span class="mi-live">live</span>` : '') + (ev ? labPill(ev.label) : '')
      + (ev && !nil(ev.diff) && ev.label !== 'FACT' ? `<b class="mi-acc-v ${evInk(ev, ev.diff)}">${E(evFmt(ev, ev.diff, true))}</b>` : '') + `</summary>`
      + `<div class="mi-acc-b">`
      + (f.today ? `<p class="mi-f-today"><span class="mi-k">Today</span> ${E(f.today)}</p>` : '')
      + `<p>${E(f.plain || '')}</p>`
      + (f.implication ? `<p class="mi-impl">${E(f.implication)}</p>` : '')
      + effect(ev) + evDrawer(f.evidence_id, ev) + `</div></details>`;
  }

  /* ---------------- tables ---------------- */
  const NUMERIC = { int: 1, num1: 1, num2: 1, pct1: 1, pct2: 1, bp: 1 };
  function cellHtml(fmt, v) {
    if (nil(v) || v === '') return '<span class="muted">—</span>';
    switch (fmt) {
      case 'int': return E(Math.round(v).toLocaleString('en-US'));
      case 'num1': return typeof v === 'number' ? E(n2(v, 1)) : E(v);
      case 'num2': return typeof v === 'number' ? E(n2(v, 2)) : E(v);
      case 'pct1': case 'pct2':
        return typeof v === 'number' ? `<span class="${ink(v)}">${E(sgn(v * 100, fmt === 'pct1' ? 1 : 2))}%</span>` : E(v);
      case 'bp': return typeof v === 'number' ? `<span class="${ink(v)}">${E(sgn(v, 0))} bp</span>` : E(v);
      case 'bool': return v ? '<b class="mi-on">● on</b>' : '<span class="muted">·</span>';
      case 'date': return E(v);
      default: return /^(VALIDATED|PROVISIONAL|DESCRIPTIVE|NULL|FACT)\b/.test(String(v)) ? labPill(v) : E(v);
    }
  }
  function tickerCell(v) {
    return `<a class="mi-cv" data-mi-cv="${E(v)}" data-tip="Open ${E(v)} in Competitor Analysis">${E(v)}</a>`;
  }
  /* table body shared by the full (Evidence) and the slim (card) tables.
     o.cols = keys to keep, in order; o.limit = rows; o.bars = {key: 'signed' | 'pos'};
     o.plain = keys whose signed % is not a gain or a loss (an odds gap), printed without ink */
  function tableInner(t, o) {
    o = o || {};
    let cols = (t.columns || []).filter(c => c && c.key);
    if (o.cols) cols = o.cols.map(k => cols.find(c => c.key === k)).filter(Boolean);
    const all = Array.isArray(t.rows) ? t.rows : [];
    const rows = o.limit ? all.slice(0, o.limit) : all;
    if (!cols.length || !rows.length) return '';
    const bars = o.bars || {}, max = {};
    Object.keys(bars).forEach(k => { max[k] = Math.max.apply(null, all.map(r => (typeof r[k] === 'number' && isFinite(r[k]) ? Math.abs(r[k]) : 0))) || 1; });
    const head = cols.map(c => `<th class="${NUMERIC[c.fmt] && !bars[c.key] ? 'num' : ''}"${c.tip ? ` data-tip="${E(c.tip)}"` : ''}>${E(c.label)}</th>`).join('');
    const body = rows.map(r => {
      const tds = cols.map((c, i) => {
        let h = cellHtml(c.fmt, r[c.key]);
        if (c.key === 'ticker' && r[c.key]) h = tickerCell(r[c.key]);
        if (o.plain && o.plain.indexOf(c.key) >= 0 && typeof r[c.key] === 'number' && /^pct/.test(c.fmt || '')) h = E(sgn(r[c.key] * 100, c.fmt === 'pct1' ? 1 : 2)) + '%';
        if (bars[c.key] && typeof r[c.key] === 'number') {
          /* a 'pos' bar is a level (odds, a beta), so its value prints plain: no sign, no pos/neg ink */
          if (bars[c.key] === 'pos' && /^pct/.test(c.fmt || '')) h = E(n2(r[c.key] * 100, c.fmt === 'pct1' ? 1 : 2)) + '%';
          h = (bars[c.key] === 'signed' ? sbar(r[c.key], max[c.key]) : pbar(Math.abs(r[c.key]), max[c.key])) + `<span class="mi-barv">${h}</span>`;
        }
        if (i === 0 && r.private && !t.private) h += PRIV;          // a wholly private table says so once, in its head
        return `<td class="${bars[c.key] ? 'mi-barcell' : NUMERIC[c.fmt] ? 'num' : ''}">${h}</td>`;
      }).join('');
      return `<tr class="${(r.today === true || r.on === true) ? 'mi-hi' : ''}">${tds}</tr>`;
    }).join('');
    return `<div class="mi-tbl-wrap"><table class="mi-table${o.wide ? ' mi-table-w' : ''}"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`;
  }
  function tableHtml(face, t, openByDefault) {
    const inner = tableInner(t);
    if (!inner) return '';
    const key = face + ':t:' + t.id;
    const open = MI.open.has(key) ? true : MI.open.has('!' + key) ? false : openByDefault;
    return `<details class="mi-tbl" data-mi-key="${E(key)}"${open ? ' open' : ''}><summary>${E(t.title || t.id)}`
      + `<span class="muted"> · ${t.rows.length} row${t.rows.length === 1 ? '' : 's'}</span>` + (t.private ? PRIV : '')
      + `</summary>${inner}` + (t.note ? `<p class="mi-note">${E(t.note)}</p>` : '') + `</details>`;
  }
  function slimTable(title, t, o) {
    o = o || {};
    if (!t) return '';
    const inner = tableInner(t, Object.assign({ wide: true }, o));
    if (!inner) return '';
    const more = o.limit && t.rows.length > o.limit && o.morePage ? go(`All ${t.rows.length} →`, o.morePage) : (o.more || '');
    return card(title || t.title || t.id, inner + (o.note !== false && t.note ? how(E(t.note), 'Notes on this table', 'note:' + t.id) : ''),
      { hint: (o.hint || '') + (t.private ? PRIV : ''), more, cls: 'mi-c-flush' + (o.cls ? ' ' + o.cls : ''), tip: o.tip });
  }

  /* ---------------- generic pages (used when web/macro_pages.js has no builder, or it throws) ---------------- */
  function summaryGeneric(ctx, o) {
    const face = ctx.face, b = ctx.b, d = ctx.d;
    const tiles = (b.chips || []).filter(Boolean).slice(0, 8).map(c => chipTile(c)).join('');
    return callHtml(face, b, d, o) + equityHtml(face, b) + changedHtml(face, d)
      + (tiles ? `<div class="mi-tiles">${tiles}</div>` : '')
      + actionsCard(face, b, o) + findingsSection(face, b, o);
  }
  function stocksGeneric(ctx) {
    const b = ctx.b;
    const ts = (b.tables || []).filter(t => t && Array.isArray(t.rows) && t.rows.length);
    return ts.map(t => slimTable(t.title, t)).join('') || `<div class="mi-wait">No exposure tables in the feed for this face.</div>`;
  }
  /* a term's value: a count prints as a count, a non-integer under 1 is a fraction by the
     feed contract (0.0104 = +1.04%), anything else a level */
  function termVal(t) {
    const v = t.value;
    if (typeof v !== 'number') return v;
    if (Number.isInteger(v)) return String(v);
    return Math.abs(v) < 1 ? sgn(v * 100, 2) + '%' : n2(v, 1);
  }
  const termState = t => String(t.state || '').replace(/\b(VALIDATED|PROVISIONAL|DESCRIPTIVE|NULL|FACT)\b/g, '').replace(/^[\s·]+|[\s·]+$/g, '');
  function evidencePage(ctx) {
    const face = ctx.face, b = ctx.b, d = ctx.d || {}, ev = b.evidence || {}, v = b.verdict || {};
    const terms = (v.terms || []).filter(Boolean).map(t =>
      `<li><span class="n">${E(t.name)}</span><b>${E(termVal(t))}</b><span class="muted">${E(termState(t))}</span>${ev[t.id] ? labPill(ev[t.id].label) : ''}</li>`).join('');
    const reading = card('The full reading', `<p class="mi-read">${E(v.text || '')}</p>`
      + (v.equity_line ? `<p class="mi-read mi-impl">${E(v.equity_line)}</p>` : '')
      + (terms ? `<div class="mi-k mi-k-sp">What the verdict line reads</div><ul class="mi-terms">${terms}</ul>` : ''), { key: face + ':verdict' });
    const fs = (b.findings || []).filter(Boolean);
    const finds = fs.length ? card('Findings in full', fs.map(f => findingFull(face, f, ev[f.evidence_id])).join(''),
      { hint: labelMix(b), cls: 'mi-c-flush' }) : '';
    const tabs = (b.tables || []).map((t, i) => tableHtml(face, t, i === 0)).join('');
    const tables = tabs ? card('Tables', tabs, { hint: 'every column; the Summary shows the short form', cls: 'mi-c-flush' }) : '';
    const nullIds = (b.tested_null || []).filter(id => ev[id]);
    const nulls = nullIds.length ? card('Tested, no edge',
      `<ul class="mi-nulls">` + nullIds.map(id => `<li><span>${E(ev[id].rule || id)}</span>${effect(ev[id])}`
        + (nil(ev[id].q_bh) ? '' : `<span class="muted" data-tip="Benjamini–Hochberg false-discovery q; ≤ 0.10 would be needed for VALIDATED.">q ${E(n2(ev[id].q_bh, 2))}</span>`) + `</li>`).join('') + `</ul>`,
      { hint: `${nullIds.length} rule${nullIds.length === 1 ? '' : 's'} stated in advance that did not beat an ordinary day — do not act on them` }) : '';
    const unrep = Array.isArray(b.unreproduced) && b.unreproduced.length ? card('Claims retired',
      `<ul class="mi-nulls">` + b.unreproduced.filter(Boolean).map(u => `<li><span>${E(u.claim || '')}</span><span class="muted">${E(u.status || '')}</span></li>`).join('') + `</ul>`,
      { hint: 'older copy on this face that no script could reproduce' }) : '';
    const fr = Array.isArray(b.freshness) ? b.freshness : [];
    const inputs = fr.length ? card('Inputs', `<div class="mi-ins">` + fr.map(x =>
      `<span class="mi-in${x.ok === false ? ' stale' : ''}" data-tip="${E(x.input + ' · as of ' + (x.as_of || '?') + ' · age ' + (nil(x.age) ? '?' : x.age) + 'd (allowed ' + x.expected_lag + ')')}">${E(x.input)} <i>${E(nil(x.age) ? '?' : x.age)}d</i></span>`).join('') + `</div>`,
      { hint: freshBadge(b), tip: 'Age = business days since each input’s newest close (calendar days for 24/7 crypto series); an input older than its allowed lag is struck through and its readings should be discounted.' }) : '';
    const bt = d.basetable || {};
    const method = (d.sample_note || d.method_note) ? card('Method',
      (d.sample_note ? `<p class="mi-small">${E(d.sample_note)}</p>` : '') + (d.method_note ? `<p class="mi-small">${E(d.method_note)}</p>` : '')
      + `<p class="mi-small">Built ${E(String(b.built_at_utc || '').replace('T', ' ').replace('Z', ' UTC'))} from final sessions only`
      + (bt.n_tests_bh ? ` · ${E(bt.n_tests_bh)} tests share one false-discovery pass, measured ${E(String(bt.measured_at || '').slice(0, 10))}` : '') + `.</p>`) : '';
    /* findings beside the reading; the tables get the full width; the fine print last */
    return `<div class="mi-evg"><div class="mi-col">${finds}</div><div class="mi-col">${reading}</div></div>`
      + tables
      + `<div class="mi-evg"><div class="mi-col">${nulls}${unrep}</div><div class="mi-col">${inputs}${method}</div></div>`;
  }
  const GENERIC = { summary: summaryGeneric, evidence: evidencePage, stocks: stocksGeneric, board: ctx => ctx.legacy(), pairs: ctx => ctx.legacy() };

  /* ---------------- the page frame ---------------- */
  function tabCount(face, id, b, env) {
    try {
      if (id === 'evidence') return b ? Object.keys(b.evidence || {}).length || null : null;
      if (id === 'stocks') return b ? (b.tables || []).filter(t => t && /exposure|transmission/.test(t.id || '')).reduce((a, t) => a + ((t.rows || []).length), 0) || null : null;
      if (id === 'pairs') return (env && env.rows_per_view) || null;
      if (id === 'board' && face !== 'fx') return (env && Array.isArray(env.rows)) ? env.rows.length : null;
      if (id === 'board' && face === 'fx') return (env && env.n_currencies) || null;
    } catch (e) { /* no count */ }
    return null;
  }
  function tabsHtml(face, page, b, has, env) {
    const tabs = PAGES[face].filter(p => has || INSIGHT_PAGES.indexOf(p[0]) < 0).map(p => {
      const n = tabCount(face, p[0], b, env);
      return `<button type="button" role="tab" aria-selected="${p[0] === page}" class="mi-tab${p[0] === page ? ' on' : ''}" data-mi-go="${E(p[0])}" data-tip="${E(p[2])}">${E(p[1])}${nil(n) ? '' : `<b>${E(n)}</b>`}</button>`;
    }).join('');
    const right = has ? `<span class="mi-tabs-r">${freshBadge(b)}<span class="mi-asof" data-tip="${E('Insight feed built ' + String(b.built_at_utc || '').replace('T', ' ').replace('Z', ' UTC') + ' from final sessions only. Base rates are measured on our own TradingView history.')}">insights as of ${E(b.as_of || '?')}</span></span>` : '';
    return `<nav class="mi-tabs" role="tablist" aria-label="${E(NAMES[face] || face)} pages">${tabs}${right}</nav>`;
  }
  function paint(ctx) {
    const fn = (PAGE_FN[ctx.face] || {})[ctx.page];
    if (fn) {
      try { const h = fn(ctx); if (typeof h === 'string') return h; }
      catch (e) { warn('macro page ' + ctx.face + '/' + ctx.page + ' failed; the generic page is shown', e); }
    }
    return (GENERIC[ctx.page] || GENERIC.board)(ctx);
  }
  function macroFaceTop(face, env, legacy) {
    const old = () => { try { return typeof legacy === 'function' ? (legacy() || '') : ''; } catch (e) { return ''; } };
    try {
      if (!PAGES[face]) return old();
      const d = feed();
      const b = d && d.faces ? d.faces[face] : null;
      const has = !!(b && b.verdict);
      const want = pageOf(face);
      let page = want, note = '', body = null;
      if (INSIGHT_PAGES.indexOf(page) >= 0 && !has) {
        if (MI.data === undefined) body = `<div class="mi-wait">Loading the insight feed…</div>`;
        else {
          page = 'board';
          note = `<div class="mi-warn">The insight feed is not available, so this face opens on its board. The Summary returns with the next pipeline run.</div>`;
        }
      }
      if (body === null) body = paint({ face, page, env: env || {}, b, d, legacy: old });
      const table = (TABLE_PAGES[face] || []).indexOf(page) >= 0;
      const hz = (HZ_PAGES[face] || []).indexOf(page) >= 0;
      const status = has && b.status && b.status !== 'ok' && INSIGHT_PAGES.indexOf(page) >= 0
        ? `<div class="mi-warn">These insights are the last good build (status: ${E(b.status)}, as of ${E(b.as_of || '?')}) — the engine failed on the latest run.</div>` : '';
      return `<section class="mi-page mi-f-${E(face)} mi-p-${E(page)}" data-mi-face="${E(face)}" data-mi-page="${E(page)}" data-mi-want="${E(want)}" data-mi-table="${table ? 1 : 0}" data-mi-hz="${hz ? 1 : 0}">`
        + tabsHtml(face, page, b, has, env || {}) + note + status + `<div class="mi-body">${body}</div></section>`;
    } catch (e) {
      warn('macro face pages failed; legacy top shown', e);
      return old();
    }
  }
  /* compat: an app.js from before 2026-09-30 calls this and appends its own board top,
     so return the Summary cards only — no page bar, no links that need the router */
  function macroInsightsHtml(face) {
    try {
      const d = feed();
      if (!d || !PAGES[face]) return '';
      const b = d.faces[face];
      if (!b || !b.verdict) return '';
      return `<section class="mi-page mi-compat" data-mi-face="${E(face)}" data-mi-page="summary" data-mi-table="1" data-mi-hz="1"><div class="mi-body">${summaryGeneric({ face, b, d }, { compat: true })}</div></section>`;
    } catch (e) { return ''; }
  }

  /* ---------------- the backdrop: four pills on every Macro face ---------------- */
  function macroBackdropHtml(cur) {
    try {
      const d = feed();
      if (!d || !Array.isArray(d.backdrop) || !d.backdrop.length) return '';
      const items = d.backdrop.filter(x => x && FACES.indexOf(x.face) >= 0).map(x => {
        const name = x.name || NAMES[x.face] || x.face;
        const word = x.label || String(x.line || '').split(/[;(,]/)[0].trim();
        const stale = x.status && x.status !== 'ok';
        const tip = `${name}${x.label ? ' — ' + x.label : ''}: ${x.line || ''}${x.as_of ? ' (as of ' + x.as_of + ')' : ''}${stale ? ' · STALE: last good build' : ''}. Click to open the ${name} summary.`;
        return `<a class="mi-bd-item${x.face === cur ? ' cur' : ''}${x.tone === 'amber' ? ' amber' : ''}${stale ? ' stale' : ''}" href="${E(x.href || '#macro/' + x.face)}" data-tip="${E(tip)}"><span>${E(name)}</span><b>${E(word)}</b></a>`;
      }).join('');
      return items ? `<div class="mi-bd" role="navigation" aria-label="Macro backdrop"><span class="mi-bd-lab" data-tip="The cross-asset backdrop in four words, from the measured insight pages of the Risk gauges, FX, Commodities and Crypto faces.">Backdrop</span>${items}</div>` : '';
    } catch (e) { return ''; }
  }

  /* ---------------- events (delegated once) ---------------- */
  function bind() {
    if (MI.bound) return;
    MI.bound = true;
    document.addEventListener('click', e => {
      const t = e.target;
      if (!t || !t.closest) return;
      const pg = t.closest('.mi-page');
      const g = t.closest('[data-mi-go]');
      if (g && pg) {
        e.preventDefault();
        goPage(pg.dataset.miFace, g.dataset.miGo, g.dataset.miOpen || null);
        return;
      }
      const cv = t.closest('[data-mi-cv]');
      if (cv) {
        e.preventDefault();
        if (typeof cvGo === 'function') cvGo(cv.dataset.miCv);
        return;
      }
      const tg = t.closest('[data-mi-toggle]');
      if (tg && pg) {
        if (String(window.getSelection ? window.getSelection() : '').length) return;   // selecting text is not a click
        e.preventDefault();
        const k = tg.dataset.miToggle;
        if (MI.open.has(k)) MI.open.delete(k); else MI.open.add(k);
        rerender();
        return;
      }
      const sm = t.closest('.mi-page summary');
      if (sm) {
        const det = sm.parentElement;
        const key = det && det.dataset ? det.dataset.miKey : null;
        if (!key) return;
        const willOpen = !det.open;          // click fires before the native toggle
        MI.open.delete(key); MI.open.delete('!' + key);
        MI.open.add(willOpen ? key : '!' + key);
      }
    });
    /* A hash that only changes the PAGE (#macro/fx → #macro/fx/board) leaves app.js on the
       same tab, so it does not repaint; app.js has already routed by the time this runs. */
    window.addEventListener('hashchange', () => setTimeout(() => {
      try {
        const face = curFace();
        if (!face || !PAGES[face]) return;
        const el = document.querySelector('#custom-top > .mi-page');
        if (el && el.dataset.miWant !== pageOf(face)) rerender();
      } catch (e) { /* ignore */ }
    }, 0));
  }

  function register(face, page, fn) {
    if (!PAGES[face] || typeof fn !== 'function') return;
    (PAGE_FN[face] || (PAGE_FN[face] = {}))[page] = fn;
  }
  const kit = {
    E, nil, n2, sgn, ink, ord, pct, num, cap, lead, fold, stripEq, splitRec, chipName, tbl,
    labPill, effect, evMeta, evFmt, evLevel, meter, sbar, pbar, spark, tile, card, how, go, PRIV,
    chipVal, chipIsMove, chipTip, chipTile, levelsCard, callHtml, equityHtml, changedHtml,
    actionsCard, findingsSection, labelMix, cellHtml, tickerCell, tableInner, slimTable,
    isOpen: k => MI.open.has(k),
  };

  bind();
  window.macroFaceTop = macroFaceTop;
  window.macroInsightsHtml = macroInsightsHtml;
  window.macroBackdropHtml = macroBackdropHtml;
  window.macroInsightsFeed = () => MI.data;
  window.MacroInsights = { kit, register, pages: PAGES };
  /* boot prefetch — except under a #company= link (2026-10-27, load time): that page never reads this feed, and
     every reader (macroFaceTop / macroInsightsHtml / macroBackdropHtml) loads it on demand through feed() */
  if (!window.CV_BOOT) load();
})();
