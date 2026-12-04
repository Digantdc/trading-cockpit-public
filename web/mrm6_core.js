/* mrm6_core.js — MODEL HUB v6, CORE (2026-09-30). The summary-first hub.

   WHY. v5 split the hub into segments but every page still read like a report: ten
   columns of sentences per row, a text-only entry page, a Policy wall. The owner could
   not see what to look at first, could not find the outputs he uses, and did not know
   how often each model runs. v6 answers with three rules:
     1. SUMMARY FIRST, DETAIL ON CLICK — slim tables and cards; the long text lives one
        click away (an entry's detail tabs are still drawn by app.js, unchanged).
     2. OUTPUTS AND CADENCE ARE FIRST-CLASS — an Outputs board, pinned output cards on
        Home, a cadence badge and an as-of on every row.
     3. SHAPES BEFORE SENTENCES — tiles, meters, bars, steppers and status chips carry
        what a paragraph used to.

   HOW. A layer OVER v5, again without editing app.js. v5 stays installed (its feed
   fixes and its summary loader are reused); this file rebinds the four routing globals
   and TABS.mrm.build / .custom once more, and draws every page from two small files:
     mrm_hub.json    governance numbers, one meaning per name (pipeline/build_mrm_hub.py)
     mrm_cards.json  one descriptive card per entry      (pipeline/build_mrm_cards.py)
   Nothing is derived here: a number on screen is a number from one of those files.
   If mrm_cards.json is missing the layer switches itself off and the v5 pages show.

   Load order: mrm6_pages.js and mrm6_model.js only DEFINE functions (h6*Html); this
   file loads last and installs. Names: h6* functions, H6 constants, MRM.h6 state.

   SCORECARD (2026-10-07): #mrm/scorecard[/table|/cards][/<filters>] — every model on one page,
   a comparison table grouped by class (the default) or cards, drawn by mrm6_pages.js from the
   `score` and `std` blocks the engine writes into each
   mrm_cards.json entry. On this machine only, ?h6cards=<file>.json reads another cards file
   from web/data (the UI fixture) — see h6CardsFile(); anywhere else the parameter is ignored. */
'use strict';

const H6 = {
  LS_PINS: 'dash-mrm-pins',
  /* pages that paint from the two small files alone — they never wait for the 2.8 MB feed */
  LIGHT: ['home', 'outputs', 'scorecard', 'models', 'tools', 'policy', 'decisions', 'compare'],
  /* cadence → [label, css slug]. The colours are a validated categorical set (fixed
     slot per cadence, never re-assigned by rank) and always ride beside the word. */
  FREQ: {
    intraday: ['Intraday', 'intraday'], daily: ['Daily', 'daily'], weekly: ['Weekly', 'weekly'],
    monthly: ['Monthly', 'monthly'], quarterly: ['Quarterly', 'quarterly'],
    'on-demand': ['On demand', 'ondemand'], 'n/a': ['Not scheduled', 'na'],
  },
  FREQ_ORDER: ['intraday', 'daily', 'weekly', 'monthly', 'quarterly', 'on-demand', 'n/a'],
  /* rating class → [css slug, tone, plain meaning]. The order is the trust ladder. */
  RATE: {
    'FIT': ['fit', 'good', 'Validated as fit for its stated use'],
    'LIMITED': ['limited', 'warn', 'Usable, with conditions or for a limited use'],
    'NOT VALIDATED': ['notvalidated', 'mute', 'No independent validation of the stated use yet'],
    'NOT RELIABLE': ['notreliable', 'bad', 'Validated and found not reliable — context only'],
    'NOT FIT': ['notfit', 'bad', 'Validated and found not fit for the stated use'],
  },
  RATE_ORDER: ['FIT', 'LIMITED', 'NOT VALIDATED', 'NOT RELIABLE', 'NOT FIT'],
  STAGE: {
    production: ['In production', 'good'], research: ['Research', 'info'],
    'context-only': ['Context only', 'mute'], retired: ['Retired', 'mute'], other: ['Other', 'mute'],
  },
  STAGE_ORDER: ['production', 'research', 'context-only', 'retired', 'other'],
  TONE: { red: 'bad', amber: 'warn', grey: 'mute', green: 'good' },
  MON: ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'],
  VISIBLE_ACTS: 5,
};

/* ═══════════════════════════════ 1. DATA ═══════════════════════════════ */

function h6Hub() { return typeof mrmhData === 'function' ? mrmhData() : null; }
function h6Cards() { return (MRM.h6 && MRM.h6.cards) || null; }
function h6Ready() {
  const c = h6Cards(), d = h6Hub();
  return !!(c && c.entries && d && d.entries);
}
/* one row per entry: c = the descriptive card, h = the governance facts. Cached on the
   identity of the two files, so a reload of either rebuilds it. */
function h6Rows() {
  const s = MRM.h6, c = h6Cards(), d = h6Hub();
  if (!c || !c.entries || !d || !d.entries) return [];
  if (s._rows && s._rowsC === c && s._rowsD === d) return s._rows;
  s._rows = Object.keys(c.entries).map(id => ({ id, c: c.entries[id] || {}, h: d.entries[id] || {} }));
  s._rowsC = c; s._rowsD = d;
  return s._rows;
}
function h6Row(id) { return h6Rows().find(r => r.id === id) || null; }
function h6IsTool(r) { return !!r && (r.h.cls || r.c.cls) === 'tool'; }
function h6Off(why) {
  const s = MRM.h6;
  if (s.off) return;
  s.off = true;
  console.warn('[mrm6] switched off — ' + why + '; the previous hub pages show');
  /* hand v5 a view it knows */
  if (MRM.view === 'outputs' || MRM.view === 'scorecard') { MRM.view = 'home'; if (MRM.hub) MRM.hub.seg = 'home'; }
  if (MRM.view === 'model' && MRM.sub === 'summary') MRM.sub = typeof MRM_DEFAULT_SUB !== 'undefined' ? MRM_DEFAULT_SUB : 'outputs';
}
/* DEV ONLY: on 127.0.0.1 / localhost, ?h6cards=<file>.json reads that cards file from web/data
   instead (the Scorecard fixture, state/fixtures/make_scorecard_fixture.py). A plain file name
   only; on any other host the parameter is ignored and the published file is read. */
function h6CardsFile() {
  try {
    const host = String(location.hostname || '');
    if (host !== '127.0.0.1' && host !== 'localhost') return 'mrm_cards.json';
    const v = new URLSearchParams(location.search || '').get('h6cards') || '';
    if (/^[A-Za-z0-9_][A-Za-z0-9_.-]*\.json$/.test(v) && v.indexOf('..') < 0) return v;
  } catch (e) { /* no URL API: the published file */ }
  return 'mrm_cards.json';
}
function h6Load() {
  const s = MRM.h6;
  if (s.loading) return s.loading;
  const file = h6CardsFile();
  if (file !== 'mrm_cards.json') console.info('[mrm6] dev preview: cards read from ' + file);
  s.loading = Promise.resolve().then(() => mrmFetch(file)).then(d => {
    if (d && typeof d === 'object' && d.schema === 1 && d.entries && typeof d.entries === 'object') s.cards = d;
    else h6Off(file + ' is missing or not schema 1');
  }, () => h6Off(file + ' failed to load')).then(() => {
    try { if (state.tab === 'mrm') render(); } catch (e) { console.warn('[mrm6] repaint after the cards failed', e); }
  });
  return s.loading;
}

/* PINS — the owner's own shortlist of entries ("Your outputs" on Home, first on the
   Outputs board). Until he stars or un-stars anything the builder's default stands. */
function h6Pins() {
  const s = MRM.h6;
  if (s.pins) return s.pins;
  let p = null;
  try { const raw = mrmPref(H6.LS_PINS, ''); if (raw) p = JSON.parse(raw); } catch (e) { p = null; }
  if (Array.isArray(p)) { s.pins = p.filter(x => typeof x === 'string'); return s.pins; }
  const c = h6Cards();
  if (!c) return [];                                   // not cached: the default arrives with the cards
  s.pins = (Array.isArray(c.pins_default) ? c.pins_default : []).filter(id => c.entries[id]);
  return s.pins;
}
function h6IsPinned(id) { return h6Pins().includes(id); }
function h6PinToggle(id) {
  const p = h6Pins().slice();
  const i = p.indexOf(id);
  if (i >= 0) p.splice(i, 1); else p.push(id);
  MRM.h6.pins = p;
  mrmPrefSet(H6.LS_PINS, JSON.stringify(p));
}

/* ═══════════════════════════════ 2. FORMAT ═══════════════════════════════ */

function h6Today() {
  if (typeof sgtDayStamp === 'function') { const t = sgtDayStamp(); if (t) return t; }
  const d = h6Hub();
  return (d && (d.run_date || d.as_of)) || '';
}
/* "2026-09-04" → "04 Sep"; the year shows when it is not this year (or when asked) */
function h6D(v, withYear) {
  const s = dayOf(v);
  if (!s) return isNil(v) || v === '' ? '—' : String(v);
  const m = Number(s.slice(5, 7));
  const yr = s.slice(0, 4);
  return `${s.slice(8, 10)} ${H6.MON[m - 1] || '?'}${(withYear || yr !== String(h6Today()).slice(0, 4)) ? ' ' + yr : ''}`;
}
function h6DayDiff(a, b) {
  const x = Date.parse(dayOf(a) + 'T00:00:00Z'), y = Date.parse(dayOf(b) + 'T00:00:00Z');
  return (isFinite(x) && isFinite(y)) ? Math.round((y - x) / 864e5) : null;
}
/* "in 66 d" / "today" / "14 d ago" for a date against today */
function h6Rel(v) {
  const n = h6DayDiff(h6Today(), v);
  if (n === null) return '';
  if (n === 0) return 'today';
  const a = Math.abs(n);
  const span = a >= 730 ? `${Math.round(a / 365)} y` : a >= 90 ? `${Math.round(a / 30.4)} mo` : `${a} d`;
  return n > 0 ? `in ${span}` : `${span} ago`;
}
function h6Signed(v, dp) {
  if (isNil(v) || !isFinite(v)) return '—';
  const d = isNil(dp) ? 1 : dp;
  const n = Number(Number(v).toFixed(d));         // round first: −0.04 at one decimal is 0.0, not "−0.0"
  return (n > 0 ? '+' : n < 0 ? '−' : '') + Math.abs(n).toFixed(d);
}
function h6Plural(n, one, many) { return `${fmtInt(n)} ${Number(n) === 1 ? one : (many || one + 's')}`; }
function h6Tone(sev) { return H6.TONE[String(sev || '').toLowerCase()] || ''; }
function h6TipAttr(tip, pre) { return tip ? ` data-tip="${esc(tip)}"${pre ? ' data-tip-pre' : ''}` : ''; }

/* ═══════════════════════════════ 3. SHARED MARKUP ═══════════════════════════════ */

/* a link that comes out of a data file is an in-page hash or it is nothing */
function h6Hash(h, fallback) {
  const s = String(isNil(h) ? '' : h);
  return /^#[\w=/&.%+~:-]*$/.test(s) ? s : (fallback === undefined ? '#mrm/home' : fallback);
}
function h6Href(id, sub) { return `#mrm/${encodeURIComponent(id)}${sub && sub !== 'summary' ? '/' + sub : ''}`; }
function h6IdHtml(id, cls) {
  const r = h6Row(id);
  const nm = r ? r.c.name : '';
  return `<a class="h6-id${cls ? ' ' + cls : ''}" href="${h6Href(id)}"${h6TipAttr(nm ? `${id} — ${nm}` : '')}>${esc(id)}</a>`;
}
/* ids inside a sentence become links; D-### opens the decision log. Escaped first. */
function h6IdsInText(text) {
  return esc(isNil(text) ? '' : text).replace(/\b([MTD]-\d{3})\b/g, (s, id) =>
    (id[0] === 'D' ? `<a class="h6-id h6-id-dec" href="#mrm/decisions">${id}</a>` : h6IdHtml(id)));
}
/* the same, for text that sits inside a link (links cannot nest) */
function h6IdsPlain(text) {
  return esc(isNil(text) ? '' : text).replace(/\b([MTD]-\d{3})\b/g, '<span class="h6-idp">$1</span>');
}
function h6PinBtn(id) {
  const on = h6IsPinned(id);
  return `<button type="button" class="h6-star${on ? ' on' : ''}" data-h6-pin="${esc(id)}" aria-pressed="${on}" ` +
    `title="${on ? 'Pinned — shows under Your outputs on Home. Click to unpin.' : 'Pin to Home (Your outputs)'}">${on ? '★' : '☆'}</button>`;
}
function h6FreqHtml(f, opt) {
  const k = String((f && f.scoring) || 'n/a').toLowerCase();
  const meta = H6.FREQ[k] || [(f && f.label) || k, 'na'];
  const tip = (opt && opt.tip === false) ? '' : [f && f.note, f && f.retrain ? `Retrain: ${f.retrain}` : '',
    f && f.data_refresh ? `Data refresh: ${f.data_refresh}` : ''].filter(Boolean).join('\n');
  return `<span class="h6-freq h6-f-${meta[1]}"${h6TipAttr(tip, true)}><i></i>${esc(meta[0])}</span>`;
}
function h6RateHtml(r, opt) {
  const rc = r.h.rc;
  const big = opt && opt.big ? ' h6-rate-lg' : '';
  if (!rc || rc === 'n/a') {
    return `<span class="h6-rate h6-rate-na${big}"${h6TipAttr(h6IsTool(r) ? 'A tool is reviewed for correctness, not validated for predictive use' : 'No rating recorded')}>${h6IsTool(r) ? 'reviewed' : 'no rating'}</span>`;
  }
  const meta = H6.RATE[rc] || ['na', 'mute', ''];
  const full = r.h.rating_full || (r.c.rating && r.c.rating.full) || '';
  return `<span class="h6-rate h6-rate-${meta[0]}${big}"${h6TipAttr([full, meta[2]].filter(Boolean).join('\n'), true)}>${esc(rc)}</span>`;
}
function h6RateTone(r) { const m = H6.RATE[r.h.rc]; return m ? m[1] : 'mute'; }
/* the date on a card is a VALIDATION date only when the review produced a rating of the
   stated use; a tool, or a model rated NOT VALIDATED, was "reviewed" on that date */
function h6LvWord(r) {
  const rc = r.h.rc;
  return (h6IsTool(r) || !rc || rc === 'n/a' || rc === 'NOT VALIDATED') ? 'reviewed' : 'validated';
}
function h6StageHtml(r) {
  const k = r.h.status_kind || r.c.stage || 'other';
  const meta = H6.STAGE[k] || H6.STAGE.other;
  const raw = r.c.status && String(r.c.status).toLowerCase() !== k ? r.c.status : '';
  return `<span class="h6-stage h6-t-${meta[1]}"${h6TipAttr(raw ? `Card status: ${raw}` : '')}>${esc(meta[0])}</span>`;
}
function h6TierHtml(t) {
  const n = Number(t);
  return isNil(t) || !Number.isInteger(n) ? '<span class="h6-dim">—</span>'
    : `<span class="mrm-tier mrm-tier-${n}" data-tip="Tier ${n} — set by materiality × complexity (see Policy)">T${n}</span>`;
}
function h6DotHtml(sev) {
  const t = h6Tone(sev);
  return t ? `<i class="h6-dot h6-t-${t}"></i>` : '';
}
/* a ticker chip: opens the company page; the pick's one-line reason rides on the hover */
function h6TkHtml(p) {
  const s = String((p && p.s) || '');
  if (!s) return '';
  return `<a class="h6-tk" href="#company=${encodeURIComponent(s)}"${h6TipAttr(p.why || '')}>${esc(typeof dispSym === 'function' ? dispSym(s) : s)}</a>`;
}
function h6PicksHtml(out, max) {
  const top = (out && Array.isArray(out.top)) ? out.top : [];
  if (!top.length) return '';
  const n = Math.min(max || 8, top.length);
  const rest = (Number(out.n) || top.length) - n;
  const chips = top.slice(0, n).map(h6TkHtml);
  /* "+N" travels with the last chip, so it never wraps onto a line of its own */
  const tail = rest > 0 ? `<span class="h6-picks-tail">${chips.pop() || ''}<span class="h6-picks-more">+${fmtInt(rest)}</span></span>` : '';
  return `<div class="h6-picks">${chips.join('')}${tail}</div>`;
}
/* dated outputs only: on time, or how many sessions late (weekdays, as the summary counts them) */
function h6FreshHtml(r) {
  const st = r.h.stale, fr = r.h.fresh;
  if (st && !isNil(st.behind)) {
    return `<span class="h6-fresh h6-t-warn"${h6TipAttr(`Last list ${st.as_of || '—'}; it scores ${st.freq || 'on a schedule'} and is ${st.behind} weekdays behind the feed (holidays not excluded).`)}>` +
      `<i class="h6-dot h6-t-warn"></i>${fmtInt(st.behind)} sessions late</span>`;
  }
  if (fr && fr.as_of) return `<span class="h6-fresh h6-t-good"><i class="h6-dot h6-t-good"></i>on time</span>`;
  return '';
}
/* forward record of a ranked list: mean excess vs SPY over the scored vintages */
function h6FwdHtml(f, opt) {
  if (!f || isNil(f.mean_excess)) return opt && opt.dash ? '<span class="h6-dim">—</span>' : '';
  const cls = f.mean_excess > 0 ? 'bull' : f.mean_excess < 0 ? 'bear' : '';
  return `<span class="h6-fwd"${h6TipAttr('Mean of (picks’ return − SPY’s return) over the vintages with at least 5 days of forward returns. An early read, not a validated performance figure.')}>` +
    `<b class="${cls}">${h6Signed(f.mean_excess)}%</b> vs SPY <span class="h6-dim">· ${fmtInt(f.beat)} of ${fmtInt(f.n)} beat</span></span>`;
}
function h6NeedsHtml(r) {
  const h = r.h;
  if (!h.needs_text) return '<span class="h6-dim">—</span>';
  const all = (Array.isArray(h.reasons) ? h.reasons : []).map(x => '• ' + x.text).join('\n');
  return `<span class="h6-needs"${h6TipAttr(all, true)}>${h6DotHtml(h.sev)}<span class="h6-needs-t">${esc(h.needs_text)}</span>` +
    (h.needs_more ? `<span class="h6-dim"> +${fmtInt(h.needs_more)}</span>` : '') + `</span>`;
}
/* where the entry's output shows on the dashboard */
function h6SurfaceHtml(r, verb) {
  const s = r.c.surface;
  if (!s || !s.label) return '<span class="h6-dim">—</span>';
  const go = h6Hash(s.href, '');
  return go ? `<a class="h6-surf" href="${esc(go)}">${verb ? esc(verb) + ' ' : ''}${esc(s.label)}</a>` : esc(s.label);
}
/* the tab name a surface link opens, for a button label */
function h6SurfaceTab(r) {
  const s = r.c.surface;
  const t = s && s.tab ? String(s.tab) : '';
  return t === 'Companies' ? 'Markets' : t;
}

/* a card: uppercase label, optional tone stripe, optional "Details →" link */
function h6Card(title, body, opt) {
  const o = opt || {};
  return `<section class="h6-card${o.tone ? ' h6-tone-' + o.tone : ''}${o.cls ? ' ' + o.cls : ''}">` +
    `<header class="h6-card-h"><span class="h6-card-t">${esc(title)}</span>` +
      (o.tip ? `<span class="info" data-tip="${esc(o.tip)}">ⓘ</span>` : '') +
      (o.badge || '') +
      (o.more ? `<a class="h6-card-more" href="${esc(o.more[0])}">${esc(o.more[1])} →</a>` : '') + `</header>` +
    `<div class="h6-card-b">${body}</div></section>`;
}
/* a stat tile: label · value · sub, with an optional tone and a small figure under it */
function h6Tile(k, v, s, opt) {
  const o = opt || {};
  const tag = o.href ? 'a' : 'div';
  return `<${tag} class="h6-tile${o.tone ? ' h6-tone-' + o.tone : ''}"${o.href ? ` href="${esc(o.href)}"` : ''}>` +
    `<span class="k">${esc(k)}${o.tip ? `<span class="info" data-tip="${esc(o.tip)}">ⓘ</span>` : ''}</span>` +
    `<span class="v">${v}</span>` +
    (s ? `<span class="s">${s}</span>` : '') + (o.fig || '') + `</${tag}>`;
}
/* a meter: one ratio against a limit; the track is a lighter step of the fill's own tone */
function h6Meter(frac, tone, marks) {
  const f = Math.max(0, Math.min(1, Number(frac) || 0));
  const mk = (Array.isArray(marks) ? marks : []).map(m =>
    `<u style="left:${(Math.max(0, Math.min(1, m[0])) * 100).toFixed(1)}%"${h6TipAttr(m[1] || '')}></u>`).join('');
  return `<span class="h6-meter h6-t-${tone || 'info'}"><i style="width:${(f * 100).toFixed(1)}%"></i>${mk}</span>`;
}
/* a horizontal stacked bar. segs: [{n, cls, label, href}] — widths are shares of `total`
   (pass the largest row total to make several bars comparable). A count is printed
   inside a segment only when the segment is wide enough to hold it. */
function h6Stack(segs, total, opt) {
  const tot = Number(total) || segs.reduce((a, s) => a + (Number(s.n) || 0), 0);
  if (!tot) return '<span class="h6-stack h6-stack-empty"></span>';
  const parts = segs.filter(s => Number(s.n) > 0).map(s => {
    const w = (Number(s.n) / tot) * 100;
    const tag = s.href ? 'a' : 'span';
    return `<${tag} class="h6-seg ${s.cls || ''}" style="width:${w.toFixed(2)}%"${s.href ? ` href="${esc(s.href)}"` : ''}` +
      `${h6TipAttr(`${s.label}: ${fmtInt(s.n)}`)}>${w >= (opt && opt.minLabel || 9) ? fmtInt(s.n) : ''}</${tag}>`;
  }).join('');
  return `<span class="h6-stack">${parts}</span>`;
}
/* a 72×18 trend line in the muted ink (a shape, not a colour) */
function h6Spark(vals) {
  const v = (Array.isArray(vals) ? vals : []).filter(x => typeof x === 'number' && isFinite(x));
  if (v.length < 2) return '';
  const W = 72, Hh = 18, P = 2;
  const lo = Math.min(...v), hi = Math.max(...v), span = hi - lo;
  const pts = v.map((y, i) => `${(P + (i * (W - 2 * P)) / (v.length - 1)).toFixed(1)},${(span ? P + (1 - (y - lo) / span) * (Hh - 2 * P) : Hh / 2).toFixed(1)}`).join(' ');
  return `<svg class="h6-spark" width="${W}" height="${Hh}" viewBox="0 0 ${W} ${Hh}" aria-hidden="true">` +
    `<polyline points="${pts}" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" stroke-linecap="round"/></svg>`;
}
/* the verdict call at the top of a page: one bold lead, one plain sentence, one way on */
function h6Call(tone, leadHtml, restHtml, goHtml) {
  const ic = tone === 'good' ? '✓' : tone === 'bad' ? '!' : tone === 'warn' ? '▲' : '●';
  return `<div class="h6-call h6-tone-${tone || 'info'}"><span class="h6-call-ic" aria-hidden="true">${ic}</span>` +
    `<div class="h6-call-b"><b>${leadHtml}</b>${restHtml ? ` <span class="h6-call-r">${restHtml}</span>` : ''}</div>` +
    (goHtml ? `<span class="h6-call-go">${goHtml}</span>` : '') + `</div>`;
}
function h6Sec(title, body, opt) {
  const o = opt || {};
  return `<div class="h6-sec${o.cls ? ' ' + o.cls : ''}"><div class="h6-sec-h"><span class="h6-sec-t">${esc(title)}</span>` +
    (isNil(o.n) ? '' : `<span class="h6-sec-n">${fmtInt(o.n)}</span>`) +
    (o.hint ? `<span class="h6-sec-hint">${o.hint}</span>` : '') +
    (o.right ? `<span class="h6-sec-r">${o.right}</span>` : '') + `</div>${body}</div>`;
}

/* ═══════════════════════════════ 4. TOP BAR ═══════════════════════════════ */

function h6ActivePill() {
  const v = MRM.view;
  if (v === 'model') { const r = h6Row(MRM.modelId); return r && h6IsTool(r) ? 'tools' : 'models'; }
  return v;
}
function h6TopHtml(env) {
  const d = h6Hub() || {}, c = d.counts || {};
  const act = h6ActivePill();
  const rows = h6Rows();
  const nOut = rows.filter(r => r.c.out).length;
  const pill = (key, label, n, tip, extra) =>
    `<a class="h6-pill${act === key ? ' on' : ''}" href="#mrm/${key}"${h6TipAttr(tip)}>${extra || ''}${esc(label)}` +
    (isNil(n) ? '' : `<b>${fmtInt(n)}</b>`) + `</a>`;
  const hd = h6Tone(d.home_dot);
  const cmpN = (MRM.compare || []).length;
  const e = env || {};
  return `<div class="h6-top">` +
    `<span class="h6-title">Model Hub</span>` +
    `<nav class="h6-nav">` +
      pill('home', 'Home', null, 'What to look at and what needs you', hd && hd !== 'mute' ? `<i class="h6-dot h6-t-${hd}"></i>` : '') +
      pill('outputs', 'Outputs', nOut, 'The latest list from every model, how often it runs and where it shows') +
      (typeof h6ScoreHtml === 'function' ? pill('scorecard', 'Scorecard', null, 'Every model on one page, side by side: its rating, its class’s own metrics and its live record — a table, or cards') : '') +
      pill('models', 'Models', c.models, 'Summary table of the models — click a row for everything about it') +
      pill('tools', 'Tools', c.tools, 'Summary table of the tools the models depend on') +
      pill('decisions', 'Decisions', c.decisions_open || null, 'Calls only you can make') +
      pill('compare', 'Compare', cmpN || null, 'Two to four entries side by side, one aspect per row') +
      pill('policy', 'Policy', null, 'The rules on one page: tiers, ratings, controls, triggers') +
    `</nav>` +
    `<span class="h6-find"><input id="h6-find" type="search" placeholder="Find a model or tool…" autocomplete="off" spellcheck="false" ` +
      `aria-label="Find a model or tool"><div class="h6-sug" id="h6-sug" hidden></div></span>` +
    `<span class="h6-asof scan-line">${freshHtml(e.as_of || d.as_of, e.as_of || d.as_of)}</span>` +
    `</div>`;
}

/* FINDER — type a few letters, land on the entry. Matches id, name, what it answers,
   method, output and where it shows. */
function h6FindMatches(q) {
  const t = String(q || '').trim().toLowerCase();
  if (!t) return [];
  const score = r => {
    const id = r.id.toLowerCase(), nm = String(r.c.name || '').toLowerCase();
    if (id === t || id.replace('-', '') === t) return 0;
    if (id.startsWith(t) || nm.startsWith(t)) return 1;
    if (nm.split(/[^a-z0-9]+/).some(w => w.startsWith(t))) return 2;
    if (nm.includes(t) || id.includes(t)) return 3;
    const hay = [r.c.problem, r.c.method_name, r.c.output, r.c.surface && r.c.surface.label, r.c.freq && r.c.freq.label,
      (r.c.used_for || []).join(' ')].filter(Boolean).join(' ').toLowerCase();
    return hay.includes(t) ? 4 : 9;
  };
  return h6Rows().map(r => [score(r), r]).filter(x => x[0] < 9).sort((a, b) => a[0] - b[0] || a[1].id.localeCompare(b[1].id))
    .slice(0, 8).map(x => x[1]);
}
function h6FindPaint(q) {
  const box = document.getElementById('h6-sug');
  if (!box) return;
  const ms = h6FindMatches(q);
  if (!String(q || '').trim()) { box.hidden = true; box.innerHTML = ''; return; }
  box.innerHTML = ms.length ? ms.map((r, i) =>
    `<a class="h6-sug-it${i === 0 ? ' on' : ''}" href="${h6Href(r.id)}"><b>${esc(r.id)}</b>` +
    `<span class="nm">${esc(r.c.name || '')}</span><span class="mk">${esc((r.c.freq && r.c.freq.label) || '')}</span></a>`).join('')
    : `<div class="h6-sug-empty">No model or tool matches.</div>`;
  box.hidden = false;
}
function h6FindKey(e) {
  const box = document.getElementById('h6-sug');
  if (!box) return;
  if (e.key === 'Escape') { e.target.value = ''; h6FindPaint(''); return; }
  const its = [...box.querySelectorAll('.h6-sug-it')];
  if (!its.length) return;
  let i = its.findIndex(x => x.classList.contains('on'));
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault();
    i = (i + (e.key === 'ArrowDown' ? 1 : its.length - 1)) % its.length;
    its.forEach((x, k) => x.classList.toggle('on', k === i));
  } else if (e.key === 'Enter') {
    e.preventDefault();
    const go = its[Math.max(0, i)].getAttribute('href');
    if (go) location.hash = go;
  }
}

/* ═══════════════════════════════ 5. ROUTING ═══════════════════════════════ */

function h6SubValid(s) { return s === 'summary' || (typeof mrmSubValid === 'function' && mrmSubValid(s)); }
/* v5 links carried a lens between the segment and the chip: #mrm/models/<lens>/<chip> */
function h6ChipFrom(b, c) {
  const lens = ['overview', 'validation', 'monitoring', 'governance', 'all'];
  const pick = [c, b].find(x => x && !lens.includes(x) && /^[a-z0-9][a-z0-9-]{0,31}$/.test(x));
  return pick || '';
}
function h6HashNow() {
  const v = MRM.view, s = MRM.h6;
  if (v === 'home') return '#mrm/home';
  if (v === 'outputs') return '#mrm/outputs';
  if (v === 'scorecard') return typeof h6ScHash === 'function' ? h6ScHash() : '#mrm/scorecard';
  if (v === 'models' || v === 'tools') { const ch = s.list[v].chip; return `#mrm/${v}${ch ? '/' + encodeURIComponent(ch) : ''}`; }
  if (v === 'model') return h6Href(MRM.modelId || '', MRM.sub);
  if (v === 'inventory') return '#mrm/' + (s.lastList || 'models');
  return '#mrm/' + v;
}
function h6SyncHash() {
  if (typeof state === 'undefined' || state.tab !== 'mrm' || MRM.h6.off) return;
  if (/^#company=/.test(location.hash)) return;
  const h = h6HashNow();
  if (h && location.hash !== h) { try { history.replaceState(null, '', h); } catch (e) { /* file:// */ } }
}

/* ═══════════════════════════════ 6. PAGE SHELL ═══════════════════════════════ */

/* mrm_hub.json and mrm_cards.json are built one after the other from the same feed. If one
   was rebuilt alone their fingerprints differ, and the page says so rather than mixing silently. */
function h6MixedHtml() {
  const a = (h6Cards() || {}).src || {}, b = (h6Hub() || {}).src || {};
  const differ = ['run_date', 'as_of', 'n'].some(k => !isNil(a[k]) && !isNil(b[k]) && String(a[k]) !== String(b[k]));
  return differ ? `<div class="h6-banner">The card file (run ${esc(a.run_date || '—')}, as of ${esc(a.as_of || '—')}) and the summary ` +
    `(run ${esc(b.run_date || '—')}, as of ${esc(b.as_of || '—')}) come from different engine runs — figures may disagree until the next run.</div>` : '';
}
/* the dev fixture says so on every page it paints */
function h6FixtureHtml() {
  const c = h6Cards();
  return c && c.fixture === true ? `<div class="h6-banner">Fixture data (${esc(h6CardsFile())}) — the Scorecard’s numbers are illustrative, ` +
    `not the model record. Local preview only.</div>` : '';
}
function h6FeedReady() { return !!(MRM.env && MRM.env !== 'error' && Array.isArray(MRM.env.models)); }
function h6LoadingHtml(what) { return `<div class="h6-wait">${esc(what || 'Loading…')}</div>`; }
function h6BodyHtml() {
  const v = MRM.view;
  if (v === 'home') return h6HomeHtml();
  if (v === 'outputs') return h6OutputsHtml();
  if (v === 'scorecard') return typeof h6ScoreHtml === 'function' ? h6ScoreHtml() : h6HomeHtml();
  if (v === 'models' || v === 'tools') return h6ListHtml(v);
  if (v === 'policy') return h6PolicyHtml();
  if (v === 'decisions') return h6DecisionsHtml();
  if (v === 'model') return h6ModelHtml(MRM.modelId);
  if (v === 'compare') return h6CompareHtml();
  return null;
}
/* A repaint replaces the whole page, and the app repaints on its own (the feed landing a
   moment after the first paint, a data refresh). What the reader was in the middle of —
   the box being typed in, the caret, the finder's text, the folds they opened — is
   noted before the repaint and put back after it, as long as it is the same page. */
function h6PageKey() { return MRM.view === 'model' ? `model|${MRM.modelId}|${MRM.sub}` : MRM.view; }
function h6Snap() {
  const a = document.activeElement;
  const typing = a && (a.id === 'h6-q' || a.id === 'h6-find' || a.id === 'h6-scq');
  const find = document.getElementById('h6-find');
  const w = document.getElementById('table-wrap');
  const fr = document.querySelector('#h6-scbody .h6-sct-w');           // the Scorecard matrix scrolls inside its own frame
  return { key: MRM.h6._pageKey, top: w ? w.scrollTop : 0, focus: typing ? a.id : '', a: typing ? a.selectionStart : null, b: typing ? a.selectionEnd : null,
    find: find ? find.value : '', open: [...document.querySelectorAll('#table-wrap details[data-h6-d][open]')].map(d => d.dataset.h6D),
    fx: fr ? fr.scrollLeft : 0, fy: fr ? fr.scrollTop : 0 };
}
function h6Restore(snap) {
  if (!snap) return;
  const w = document.getElementById('table-wrap');
  if (w && snap.top && Math.abs(w.scrollTop - snap.top) > 1) w.scrollTop = snap.top;
  const fr = document.querySelector('#h6-scbody .h6-sct-w');
  if (fr && (snap.fx || snap.fy)) {
    if (typeof h6ScFit === 'function') h6ScFit();
    fr.scrollLeft = snap.fx || 0; fr.scrollTop = snap.fy || 0;
  }
  for (const k of snap.open || []) {
    const d = document.querySelector(`#table-wrap details[data-h6-d="${CSS.escape(k)}"]`);
    if (d) d.open = true;
  }
  const find = document.getElementById('h6-find');
  if (find && snap.find) find.value = snap.find;
  const el = snap.focus ? document.getElementById(snap.focus) : null;
  if (el) {
    el.focus({ preventScroll: true });
    try { if (snap.a !== null) el.setSelectionRange(snap.a, snap.b); } catch (e) { /* type=search without a selection API */ }
    if (el.id === 'h6-find' && el.value) h6FindPaint(el.value);
  }
}
function h6AfterRender() {
  if (typeof state === 'undefined' || state.tab !== 'mrm') return;
  h6SyncHash();
  /* a new page starts at its top; a repaint of the same page keeps its place */
  const s = MRM.h6, key = h6PageKey();
  const snap = s._snap;
  s._snap = null;
  if (s._pageKey !== key || !snap) {            // no snapshot = the hub was not on screen: a fresh arrival
    s._pageKey = key;
    const w = document.getElementById('table-wrap');
    if (w) w.scrollTop = 0;
  } else {
    try { h6Restore(snap); } catch (e) { /* convenience only */ }
  }
  try { if (typeof sizeTable === 'function') sizeTable(); if (typeof mrmFreezeCols === 'function') mrmFreezeCols(); } catch (e) { /* layout only */ }
  if (MRM.view === 'scorecard' && typeof h6ScFit === 'function') { try { h6ScFit(); } catch (e) { /* layout only */ } }
  if (typeof h6ModelAfter === 'function') { try { h6ModelAfter(); } catch (e) { console.warn('[mrm6] after-render failed', e); } }
}

/* ═══════════════════════════════ 7. EVENTS ═══════════════════════════════ */

function h6PinSync(id) {
  const on = h6IsPinned(id);
  document.querySelectorAll(`#table-wrap [data-h6-pin="${CSS.escape(id)}"]`).forEach(b => {
    b.classList.toggle('on', on);
    b.textContent = on ? '★' : '☆';
    b.setAttribute('aria-pressed', String(on));
  });
  /* the places whose ORDER or CONTENT depends on the pins repaint in place */
  const pins = document.getElementById('h6-pins');
  if (pins && typeof h6HomePinsInner === 'function') pins.innerHTML = h6HomePinsInner();
  const grid = document.getElementById('h6-outbody');
  if (grid && typeof h6OutputsInner === 'function') grid.innerHTML = h6OutputsInner();
  const lb = document.getElementById('h6-listbody');
  if (lb && MRM.h6.list[MRM.view] && MRM.h6.list[MRM.view].chip === 'pins' && typeof h6ListInner === 'function') lb.innerHTML = h6ListInner(MRM.view);
  /* the Scorecard: its "Pinned" count, and its cards when that filter is on */
  if (document.getElementById('h6-scbody') && typeof h6ScRefresh === 'function') {
    if (((MRM.h6.sc || {}).f || {}).pins) h6ScRefresh(false);
    else { const ctl = document.getElementById('h6-scctl'); if (ctl && typeof h6ScCtlInner === 'function') ctl.innerHTML = h6ScCtlInner(); }
  }
}
function h6OnClick(e) {
  if (state.tab !== 'mrm' || MRM.h6.off) return;
  const t = e.target;
  if (!t || !t.closest) return;
  if (typeof h6ScOutside === 'function') h6ScOutside(t);        // a click outside the Scorecard's open "More" fold shuts it
  const s = MRM.h6;
  let el;
  if (t.closest('.info')) { if (t.closest('a')) e.preventDefault(); return; }       // an ⓘ is for reading
  if ((el = t.closest('[data-h6-pin]'))) { e.preventDefault(); h6PinToggle(el.dataset.h6Pin); h6PinSync(el.dataset.h6Pin); return; }
  /* the Scorecard's chips act on one click; its table headers sort */
  if ((el = t.closest('[data-h6-sc]'))) { e.preventDefault(); if (typeof h6ScToggle === 'function') h6ScToggle(el.dataset.h6Sc); return; }
  if ((el = t.closest('th[data-h6-scsort]'))) { if (typeof h6ScSort === 'function') h6ScSort(el.dataset.h6Scsort); return; }
  if ((el = t.closest('[data-h6-freq]'))) {
    e.preventDefault();
    const seg = el.dataset.h6Seg, k = el.dataset.h6Freq;
    const st = seg === 'outputs' ? s.out : s.list[seg];
    if (!st) return;
    st.freq = st.freq === k ? '' : k;
    if (seg === 'outputs') h6OutputsRefresh(); else h6ListRefresh(seg);
    return;
  }
  if ((el = t.closest('[data-h6-kind]'))) { e.preventDefault(); s.out.kind = el.dataset.h6Kind; h6OutputsRefresh(); return; }
  if ((el = t.closest('[data-h6-group]'))) { e.preventDefault(); const seg = el.dataset.h6Seg; s.list[seg].group = el.dataset.h6Group; s.list[seg].sort = null; h6ListRefresh(seg); return; }
  if ((el = t.closest('th[data-h6-sort]'))) {
    const seg = el.dataset.h6Seg, k = el.dataset.h6Sort, cur = s.list[seg].sort;
    s.list[seg].sort = !cur || cur.k !== k ? { k, dir: 1 } : cur.dir === 1 ? { k, dir: -1 } : null;
    h6ListRefresh(seg); return;
  }
  if ((el = t.closest('[data-h6-more]'))) {
    e.preventDefault();
    const box = el.closest('.h6-clamp, .h6-clampable');
    if (box) { const open = box.classList.toggle('h6-open'); el.textContent = open ? 'Show less' : (el.dataset.h6More || 'Show more'); }
    return;
  }
  if ((el = t.closest('[data-h6-acts]'))) { e.preventDefault(); s.actsAll = !s.actsAll; render(); return; }
  if ((el = t.closest('[data-h6-cmpclear]'))) { e.preventDefault(); MRM.compare = []; render(); return; }
  if ((el = t.closest('[data-h6-cmprm]'))) { e.preventDefault(); MRM.compare = MRM.compare.filter(x => x !== el.dataset.h6Cmprm); render(); return; }
  if ((el = t.closest('[data-h6-cmpdiff]'))) { e.preventDefault(); s.cmpDiff = el.dataset.h6Cmpdiff === '1'; render(); return; }
  if ((el = t.closest('[data-h6-dec]'))) { e.preventDefault(); if (typeof h6DecAct === 'function') h6DecAct(el); return; }   /* Approve / Reject / choose / Undo */
  if (t.closest('a, input, button, label, select, summary')) return;
  if ((el = t.closest('[data-h6-go]'))) { location.hash = el.dataset.h6Go; return; }
  if ((el = t.closest('[data-h6-row]'))) { location.hash = h6Href(el.dataset.h6Row); }
}
function h6OnChange(e) {
  if (state.tab !== 'mrm' || MRM.h6.off) return;
  const el = e.target;
  if (el && el.id === 'h6-cmp-add') {
    if (el.value && MRM.compare.length < 4 && !MRM.compare.includes(el.value)) MRM.compare.push(el.value);
    render();
    return;
  }
  if (el && el.matches && el.matches('input[data-h6-cmp]')) {
    const id = el.dataset.h6Cmp;
    if (el.checked) {
      if (MRM.compare.length >= 4) { el.checked = false; return; }     // four columns is the ceiling
      if (!MRM.compare.includes(id)) MRM.compare.push(id);
    } else {
      MRM.compare = MRM.compare.filter(x => x !== id);
    }
    const bar = document.getElementById('h6-cmpbar');
    if (bar && typeof h6CmpBarInner === 'function') { bar.innerHTML = h6CmpBarInner(); bar.hidden = !MRM.compare.length; }
    const pill = document.querySelector('#table-wrap .h6-pill[href="#mrm/compare"]');
    if (pill) {
      let b = pill.querySelector('b');
      if (MRM.compare.length) { if (!b) { b = document.createElement('b'); pill.appendChild(b); } b.textContent = String(MRM.compare.length); }
      else if (b) b.remove();
    }
  }
}
function h6OnInput(e) {
  if (state.tab !== 'mrm' || MRM.h6.off) return;
  const el = e.target;
  if (!el) return;
  if (el.id === 'h6-find') { h6FindPaint(el.value); return; }
  if (el.id === 'h6-scq') { if (typeof h6ScSearch === 'function') h6ScSearch(el.value); return; }
  if (el.dataset && el.dataset.h6DecNote && typeof h6DecState === 'function') { h6DecState().note[el.dataset.h6DecNote] = el.value; return; }
  if (el.id === 'h6-q') { const seg = el.dataset.h6Seg; if (MRM.h6.list[seg]) { MRM.h6.list[seg].q = el.value; h6ListRefresh(seg); } }
}

/* ═══════════════════════════════ 8. INSTALL ═══════════════════════════════ */

(function h6Install() {
  if (window.__mrmHub6) return;
  /* v6 stands on v5: without it (or without anything it calls) nothing is touched */
  const need = ['mrmParseHash', 'mrmApplyRoute', 'mrmHash', 'mrmGo', 'mrmFetch', 'mrmLoad', 'mrmModel', 'mrmSubBody',
    'mrmPref', 'mrmPrefSet', 'mrmhData', 'mrmhLoad', 'freshHtml', 'noteSession', 'chunkReset', 'render',
    'esc', 'isNil', 'fmtInt', 'dayOf',
    'h6HomeHtml', 'h6OutputsHtml', 'h6ListHtml', 'h6PolicyHtml', 'h6DecisionsHtml', 'h6CompareHtml', 'h6ModelHtml'];
  const missing = need.filter(n => typeof window[n] !== 'function');
  try {
    if (!window.__mrmHub) missing.push('the v5 hub');
    if (typeof TABS !== 'object' || !TABS.mrm || typeof TABS.mrm.build !== 'function' || typeof TABS.mrm.custom !== 'function') missing.push('TABS.mrm');
    if (typeof MRM !== 'object' || !MRM || !MRM.hub) missing.push('MRM.hub');
    if (typeof state !== 'object' || !state) missing.push('state');
  } catch (e) { missing.push('app constants (' + e.message + ')'); }
  if (missing.length) { console.warn('[mrm6] not installed: missing ' + missing.join(', ')); return; }

  const listState = () => ({ q: '', chip: '', freq: '', group: 'stage', sort: null });
  MRM.h6 = {
    cards: null, loading: null, off: false, pins: null,
    list: { models: listState(), tools: Object.assign(listState(), { group: 'none' }) },
    out: { kind: 'all', freq: '' },
    sc: { f: {}, q: '', sort: null, view: 'table', cols: 'compare', more: false },
    lastList: 'models', actsAll: false, prefetch: false, cmpDiff: false,
  };

  const wraps = {
    mrmParseHash: o => function (h) {
      if (MRM.h6.off) return o(h);
      const m = /^#mrm(?:\/([^/]*))?(?:\/([^/]*))?(?:\/([^/]*))?$/.exec(h || '');
      if (!m) return o(h);
      let a = '', b = '', c = '';
      try { a = decodeURIComponent(m[1] || ''); b = decodeURIComponent(m[2] || ''); c = decodeURIComponent(m[3] || ''); } catch (e) { /* bad escape */ }
      if (!a || a === 'home') return { view: 'home' };
      if (a === 'outputs') return { view: 'outputs' };
      if (a === 'scorecard') return { view: 'scorecard', chip: [b, c].filter(Boolean).join('+') };   // view, columns, filters
      if (a === 'models' || a === 'tools') return { view: a, chip: h6ChipFrom(b, c) };
      if (a === 'inventory') return { view: c === 'tool' ? 'tools' : 'models', chip: '' };
      if (a === 'compare' || a === 'policy' || a === 'decisions') return { view: a };
      return { view: 'model', modelId: a, sub: b ? (c ? `${b}/${c}` : b) : 'summary' };
    },
    mrmApplyRoute: o => function (r) {
      if (MRM.h6.off || !r) return o(r);
      const s = MRM.h6;
      MRM.view = r.view;
      MRM.hub.seg = (r.view === 'home' || r.view === 'models' || r.view === 'tools') ? r.view : null;
      if (r.view === 'models' || r.view === 'tools') { s.list[r.view].chip = r.chip || ''; s.lastList = r.view; }
      if (r.view === 'scorecard' && typeof h6ScRoute === 'function') h6ScRoute(r.chip || '');
      if (r.view === 'model') {
        MRM.modelId = r.modelId;
        MRM.sub = h6SubValid(r.sub) ? r.sub : 'summary';
        const row = h6Row(r.modelId);
        if (row) s.lastList = h6IsTool(row) ? 'tools' : 'models';
      }
    },
    mrmHash: o => function () { return MRM.h6.off ? o() : h6HashNow(); },
    mrmGo: o => function (view, modelId, sub) {
      if (MRM.h6.off) return o(view, modelId, sub);
      const v = view === 'inventory' ? (MRM.h6.lastList || 'models') : view;
      MRM.view = v;
      MRM.hub.seg = (v === 'home' || v === 'models' || v === 'tools') ? v : null;
      if (modelId) MRM.modelId = modelId;
      if (v === 'model') MRM.sub = sub ? (h6SubValid(sub) ? sub : 'summary') : (h6SubValid(MRM.sub) ? MRM.sub : 'summary');
      const h = h6HashNow();
      if (location.hash === h) render(); else location.hash = h;
    },
  };

  const oBuild = TABS.mrm.build, oCustom = TABS.mrm.custom;
  /* the feed is only needed by an entry's detail tabs and by Compare; every other page
     paints at once and the feed is fetched when the browser is idle, so a later click
     on a detail tab does not wait */
  const prefetch = () => {
    const s = MRM.h6;
    if (s.prefetch || MRM.env !== undefined) return;
    s.prefetch = true;
    const go = () => { if (MRM.env === undefined) mrmLoad(); };
    if (typeof requestIdleCallback === 'function') requestIdleCallback(go, { timeout: 4000 }); else setTimeout(go, 2000);
  };
  const build = function () {
    const s = MRM.h6;
    if (s.off) return oBuild.apply(this, arguments);
    mrmhLoad(); h6Load();
    const v = MRM.view;
    const light = H6.LIGHT.includes(v) || (v === 'model' && MRM.sub === 'summary');
    if (light && !h6FeedReady()) {
      const d = h6Hub();
      if (d && !MRM._noted) { MRM._noted = true; noteSession(d.as_of); }
      if (d) prefetch();
      return { rows: [], _mrm: 'h6', as_of: d ? d.as_of : undefined };
    }
    return oBuild.apply(this, arguments);
  };
  build._hub6 = true;
  const custom = function (env) {
    const s = MRM.h6;
    if (s.off) return oCustom.call(this, env);
    if (!h6Ready()) {
      /* the summary is missing on this deploy (v5 marks it absent): nothing to draw from */
      if (MRM.hub.absent) { h6Off('mrm_hub.json is missing'); return oCustom.call(this, env); }
      return `<div class="mrm h6">${h6LoadingHtml('Loading the Model Hub…')}</div>`;
    }
    try {
      chunkReset();
      if (MRM.view === 'inventory') MRM.view = s.lastList || 'models';
      if (MRM.view === 'model' && !h6Row(MRM.modelId)) MRM.view = s.lastList || 'models';   // unknown id
      const body = h6BodyHtml();
      if (body === null) return oCustom.call(this, env);
      try { s._snap = document.querySelector('#table-wrap .h6') ? h6Snap() : null; } catch (e) { s._snap = null; }
      setTimeout(h6AfterRender, 0);
      return `<div class="mrm h6">${h6TopHtml(env)}${h6MixedHtml()}${h6FixtureHtml()}${body}</div>`;
    } catch (e) {
      console.warn('[mrm6] page failed — showing the previous hub page', e);
      return oCustom.call(this, env);
    }
  };
  custom._hub6 = true;

  const orig = {};
  try {
    for (const n of Object.keys(wraps)) {
      orig[n] = window[n];
      const w = wraps[n](orig[n]);
      w._hub6 = true;
      window[n] = w;
      if (window[n] !== w) throw new Error(n + ' is not rebindable');
    }
    TABS.mrm.build = build;
    TABS.mrm.custom = custom;
  } catch (e) {
    for (const n of Object.keys(orig)) { try { window[n] = orig[n]; } catch (e2) { /* nothing more to do */ } }
    try { TABS.mrm.build = oBuild; TABS.mrm.custom = oCustom; } catch (e3) { /* ignore */ }
    console.warn('[mrm6] not installed: ' + e.message);
    return;
  }
  window.__mrmHub6 = true;
  /* the Scorecard matrix frame is fitted to the window (h6ScFit): refit after the app's own resize work */
  window.addEventListener('resize', () => {
    if (typeof state === 'undefined' || state.tab !== 'mrm' || MRM.h6.off || MRM.view !== 'scorecard' || typeof h6ScFit !== 'function') return;
    clearTimeout(MRM.h6._fitT);
    MRM.h6._fitT = setTimeout(() => { try { h6ScFit(); } catch (e) { /* layout only */ } }, 120);
  }, { passive: true });

  const wrap = document.getElementById('table-wrap');
  if (wrap) {
    wrap.addEventListener('click', h6OnClick);
    wrap.addEventListener('change', h6OnChange);
    wrap.addEventListener('input', h6OnInput);
    wrap.addEventListener('keydown', e => { if (e.target && e.target.id === 'h6-find' && state.tab === 'mrm') h6FindKey(e); });
    wrap.addEventListener('focusout', e => {
      if (!e.target || e.target.id !== 'h6-find') return;
      setTimeout(() => { const b = document.getElementById('h6-sug'); if (b && document.activeElement !== e.target) b.hidden = true; }, 180);
    });
    wrap.addEventListener('focusin', e => { if (e.target && e.target.id === 'h6-find' && e.target.value) h6FindPaint(e.target.value); });
    /* app.js repaints parts of a detail tab on its own (a sort, a filter) without a full
       render; the folds this layer adds are re-applied after it. h6ModelAfter is
       idempotent, so its own edits settle after one more pass. */
    if (typeof MutationObserver === 'function') {
      let pending = 0;                        // a timer, not a frame: a hidden tab paints no frames but still repaints its DOM
      new MutationObserver(() => {
        if (pending || state.tab !== 'mrm' || MRM.h6.off || MRM.view !== 'model' || MRM.sub === 'summary') return;
        pending = setTimeout(() => { pending = 0; try { if (typeof h6ModelAfter === 'function') h6ModelAfter(); } catch (e) { /* cosmetic */ } }, 30);
      }).observe(wrap, { childList: true, subtree: true });
    }
  }

  /* boot: app.js parsed the URL with its own parser and scrubbed it to "#mrm", and v5
     then re-read the stashed original with ITS grammar — read it once more with this one */
  try {
    const bootHash = window.MRM_BOOT_HASH || '';
    const r = bootHash ? mrmParseHash(bootHash) : null;
    if (r) mrmApplyRoute(r);
    else if (!['home', 'outputs', 'scorecard', 'models', 'tools', 'policy', 'decisions', 'compare', 'model'].includes(MRM.view)) { MRM.view = 'home'; MRM.hub.seg = 'home'; }
  } catch (e) { console.warn('[mrm6] boot route failed', e); }
  if (state.tab === 'mrm') {
    h6Load();
    try { render(); } catch (e) { console.warn('[mrm6] first render failed', e); }
  }
})();
