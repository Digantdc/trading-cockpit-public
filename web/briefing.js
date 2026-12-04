/* ============================================================================
   BRIEFING VIEW — the "what do I do with this tab" layer.

   The old Chart view was one generic scatter shared by all twelve scanner tabs:
   it asked you to pick two metrics before it said anything, it plotted the very
   columns the PLAYBOOK marks as having NO measured edge just as happily as the
   ones that do, and at 6,090 MA rows it drew a blob. This replaces it.

   Every tab gets two visuals, switched by the segmented control in the panel
   header:
     · BRIEFING — verdict headline, the shape of today's scan, and a ranked
       shortlist of setups you can actually act on. Default.
     · a second, tab-appropriate visual (heat matrix / board / distribution)
       that shows the same population a different way.

   Contract: window.BRIEFINGS[tab] = { views: [{id, label, tip, html(ctx)}] }
   where ctx = { env, rows, all, tabCfg, tab }.
     rows = post-filter rows (what the table would show)
     all  = pre-filter rows for the tab
   Renderers return an HTML string. They run at render time, so every helper
   defined in app.js (esc, fmtNum, tvUrl, …) is available.

   RANKING RULE, and it is not negotiable: shortlists rank on PLAYBOOK `use`
   columns only. Where this project's own backtests found no measured edge, the
   card says so instead of implying one. A pretty screen that launders a dead
   signal is worse than no screen.
   ========================================================================= */

/* ------------------------------- tone ---------------------------------- */

const BF_TONE = { bull: 'bull', bear: 'bear', warn: 'warn', info: 'info', flat: 'flat' };

/* map a number to a tone against a midpoint — the single most repeated
   decision in this file, so it lives in one place */
function bfTone(v, mid, invert) {
  if (isNil(v)) return 'flat';
  const d = v - mid;
  if (Math.abs(d) < 1e-9) return 'flat';
  const up = d > 0;
  return (invert ? !up : up) ? 'bull' : 'bear';
}

/* ---------------------------- primitives -------------------------------- */

function bfTip(t) { return t ? ` data-tip="${esc(t)}"` : ''; }

/* the dense one-line header, IBD-summary style: a handful of big numbers with
   muted connective tissue, never a row of four giant tiles that pushes the
   actual content below the fold */
function bfHead(parts) {
  return `<div class="bf-head">` + parts.filter(Boolean).map(p =>
    `<span class="bf-hpart"${bfTip(p.tip)}>` +
    `<b class="bf-hv ${p.tone || ''}">${p.value}</b> <span class="bf-hl">${esc(p.label)}</span>` +
    (p.sub ? `<span class="muted"> ${esc(p.sub)}</span>` : '') +
    `</span>`).join('<span class="bf-hsep"></span>') + `</div>`;
}

/* the verdict line — one sentence that states what this scan looks like today,
   with a tone stripe. This is the thing you read if you read nothing else. */
function bfVerdict(tone, headline, sub) {
  return `<div class="bf-verdict bf-t-${tone}">` +
    `<div class="bf-vh">${headline}</div>` +
    (sub ? `<div class="bf-vs">${sub}</div>` : '') + `</div>`;
}

function bfSection(title, sub, body) {
  return `<div class="bf-block"><div class="bf-bh">${title}` +
    (sub ? `<span class="muted"> — ${sub}</span>` : '') + `</div>${body}</div>`;
}

function bfEmpty(msg) { return `<div class="bf-empty">${esc(msg)}</div>`; }

/* the honesty footnote. Every shortlist carries one. */
function bfNote(txt) { return `<p class="bf-note">${txt}</p>`; }

/* ------------------------- setup cards (the payload) --------------------- */

/* One actionable idea. `metrics` is the evidence, `why` is the sentence that
   earns the card its place in the list. Whole card opens TradingView. */
function bfCard(c) {
  const metrics = (c.metrics || []).filter(m => m && !isNil(m.v)).map(m =>
    `<span class="bf-m"${bfTip(m.tip)}><i>${esc(m.k)}</i>` +
    `<b class="${m.tone || ''}">${m.v}</b></span>`).join('');
  return `<a class="bf-card bf-t-${c.tone || 'flat'}" href="${tvUrl(c.symbol)}" target="_blank" rel="noopener"` +
    bfTip(c.tip || `${c.symbol} — open in TradingView`) + `>` +
    `<div class="bf-crow">` +
      `<span class="bf-sym">${esc(dispSym(c.symbol))}</span>` +
      (c.badge ? `<span class="bf-badge bf-t-${c.badgeTone || 'flat'}">${esc(c.badge)}</span>` : '') +
      (c.rank ? `<span class="bf-rank">#${c.rank}</span>` : '') +
    `</div>` +
    `<div class="bf-name">${esc(c.name || '')}${c.sector ? ` <span class="muted">· ${esc(c.sector)}</span>` : ''}</div>` +
    (c.why ? `<div class="bf-why">${c.why}</div>` : '') +
    (metrics ? `<div class="bf-metrics">${metrics}</div>` : '') +
    `</a>`;
}

function bfCards(cards) {
  if (!cards.length) return bfEmpty('Nothing clears the bar with the current filters — widen them, or take the day off.');
  return `<div class="bf-cards">${cards.map(bfCard).join('')}</div>`;
}

/* --------------------------- heat matrix -------------------------------- */

/* rowKeys/colKeys are [key, label] pairs; cell(rk, ck) returns
   {v, txt, sub, tone, tip} or null for an empty cell. `span` scales the colour
   depth, matching heatStyle's contract elsewhere in the app. */
function bfMatrix(rowKeys, colKeys, cell, opts) {
  const o = opts || {};
  const head = colKeys.map(([, lab]) => `<th>${esc(lab)}</th>`).join('');
  const body = rowKeys.map(([rk, rlab]) => {
    const tds = colKeys.map(([ck]) => {
      const c = cell(rk, ck);
      if (!c) return `<td class="bf-mx-na"></td>`;
      const style = isNil(c.v) || !o.span ? '' : ` style="${heatStyle(c.v, o.mid || 0, o.span, 0.8)}"`;
      return `<td class="bf-mx-c ${c.tone || ''}"${style}${bfTip(c.tip)}>` +
        `<b>${c.txt}</b>${c.sub ? `<i>${c.sub}</i>` : ''}</td>`;
    }).join('');
    return `<tr><th class="bf-mx-r">${esc(rlab)}</th>${tds}</tr>`;
  }).join('');
  return `<div class="bf-mx-wrap"><table class="bf-mx">` +
    `<thead><tr><th class="bf-mx-corner">${esc(o.corner || '')}</th>${head}</tr></thead>` +
    `<tbody>${body}</tbody></table></div>`;
}

/* ------------------------- distribution strip ---------------------------- */

/* Where the mass of the scan sits. Bars are counts; the tone splits at `mid`
   so you can see at a glance whether the population leans your way. */
function bfHist(values, opts) {
  const o = opts || {};
  const vals = values.filter(v => typeof v === 'number' && isFinite(v));
  if (!vals.length) return bfEmpty('No numeric values to distribute.');
  const lo = isNil(o.lo) ? Math.min(...vals) : o.lo;
  const hi = isNil(o.hi) ? Math.max(...vals) : o.hi;
  const n = o.bins || 24;
  const w = (hi - lo) / n || 1;
  const bins = new Array(n).fill(0);
  for (const v of vals) bins[Math.max(0, Math.min(n - 1, Math.floor((v - lo) / w)))]++;
  const peak = Math.max(...bins);
  const fmt = o.fmt || (v => fmtNum(v, 1));
  const bars = bins.map((c, i) => {
    const c0 = lo + i * w, c1 = c0 + w;
    const tone = isNil(o.mid) ? 'info' : (c0 + c1) / 2 >= o.mid ? (o.invert ? 'bear' : 'bull') : (o.invert ? 'bull' : 'bear');
    return `<span class="bf-hb bf-t-${tone}" style="height:${Math.max(2, (c / peak) * 100)}%"` +
      bfTip(`${fmt(c0)} → ${fmt(c1)}: ${fmtInt(c)} of ${fmtInt(vals.length)}`) + `></span>`;
  }).join('');
  return `<div class="bf-hist"><div class="bf-hbars">${bars}</div>` +
    `<div class="bf-hax"><span>${fmt(lo)}</span>` +
    (isNil(o.mid) ? '' : `<span class="bf-hmid">${fmt(o.mid)}</span>`) +
    `<span>${fmt(hi)}</span></div></div>`;
}

/* ----------------------------- sparkline --------------------------------- */

function bfSpark(arr, opts) {
  const o = opts || {};
  const a = (arr || []).filter(v => typeof v === 'number' && isFinite(v));
  if (a.length < 2) return '';
  const lo = Math.min(...a), hi = Math.max(...a), rng = (hi - lo) || 1;
  const W = o.w || 76, H = o.h || 20;
  const pts = a.map((v, i) =>
    `${(i / (a.length - 1) * W).toFixed(1)},${(H - ((v - lo) / rng) * H).toFixed(1)}`).join(' ');
  const up = a[a.length - 1] >= a[0];
  const col = up ? 'var(--bull)' : 'var(--bear)';
  return `<svg class="bf-spark" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true">` +
    `<polyline points="${pts}" fill="none" stroke="${col}" stroke-width="1.4" ` +
    `stroke-linejoin="round" stroke-linecap="round"/></svg>`;
}

/* --------------------------- ranked bar list ----------------------------- */

/* A labelled horizontal bar list — counts by category, biggest first. Used
   where a matrix would be overkill and a histogram meaningless. */
function bfRankBars(items, opts) {
  const o = opts || {};
  if (!items.length) return bfEmpty('Nothing to rank.');
  const peak = Math.max(...items.map(i => Math.abs(i.v))) || 1;
  return `<div class="bf-rb">` + items.map(i =>
    `<div class="bf-rbr"${bfTip(i.tip)}>` +
      `<span class="bf-rbl">${esc(i.label)}</span>` +
      `<span class="bf-rbt"><span class="bf-rbf bf-t-${i.tone || 'info'}" ` +
        `style="width:${(Math.abs(i.v) / peak * 100).toFixed(1)}%"></span></span>` +
      `<span class="bf-rbv ${i.tone || ''}">${o.fmt ? o.fmt(i.v) : fmtInt(i.v)}</span>` +
      (i.sub ? `<span class="bf-rbs muted">${esc(i.sub)}</span>` : '') +
    `</div>`).join('') + `</div>`;
}

/* ------------------------------ utilities -------------------------------- */

/* count rows by a key, biggest first */
function bfCountBy(rows, key) {
  const m = new Map();
  for (const r of rows) {
    const v = typeof key === 'function' ? key(r) : r[key];
    if (isNil(v) || v === '') continue;
    m.set(v, (m.get(v) || 0) + 1);
  }
  return [...m.entries()].sort((a, b) => b[1] - a[1]);
}

/* mean of a numeric field, null when nothing qualifies */
function bfMean(rows, key) {
  const v = rows.map(r => (typeof key === 'function' ? key(r) : r[key]))
    .filter(x => typeof x === 'number' && isFinite(x));
  return v.length ? v.reduce((a, b) => a + b, 0) / v.length : null;
}

function bfMedian(rows, key) {
  const v = rows.map(r => (typeof key === 'function' ? key(r) : r[key]))
    .filter(x => typeof x === 'number' && isFinite(x)).sort((a, b) => a - b);
  if (!v.length) return null;
  const h = Math.floor(v.length / 2);
  return v.length % 2 ? v[h] : (v[h - 1] + v[h]) / 2;
}

/* rank rows by a scoring function, drop nulls, take the top n */
function bfTop(rows, score, n) {
  return rows.map(r => ({ r, s: score(r) }))
    .filter(x => typeof x.s === 'number' && isFinite(x.s))
    .sort((a, b) => b.s - a.s)
    .slice(0, n || 12)
    .map((x, i) => ({ ...x.r, _rank: i + 1, _score: x.s }));
}

/* liquidity is the one universal gate — a beautiful setup you cannot fill is
   not a setup. Rows already pass the tab's own $-volume filter, but shortlists
   push the bar higher because they are meant to be acted on. */
function bfLiquid(rows, minVal) {
  const m = minVal || 2e7;
  return rows.filter(r => isNil(r.avg_val20) || r.avg_val20 >= m);
}

/* dedupe to one row per symbol, keeping the best by `score` */
function bfBySymbol(rows, score) {
  const m = new Map();
  for (const r of rows) {
    const s = score(r);
    if (!isFinite(s)) continue;
    const cur = m.get(r.symbol);
    if (!cur || s > cur._s) m.set(r.symbol, { ...r, _s: s });
  }
  return [...m.values()];
}

/* earnings proximity — the most common reason to stand down on an otherwise
   clean technical setup, so it is surfaced on every card that has the field */
function bfEarn(r) {
  const d = r.days_to_earnings;
  if (isNil(d)) return null;
  if (d <= 3) return { k: 'Earnings', v: `${d}d`, tone: 'bear', tip: 'Reports within three sessions — technical setups are noise through the print.' };
  if (d <= 10) return { k: 'Earnings', v: `${d}d`, tone: 'warn', tip: 'Earnings inside two weeks; size for a gap.' };
  return { k: 'Earnings', v: `${d}d`, tip: 'Days until the next scheduled report.' };
}

window.BRIEFINGS = {};
