/* home.js — the Home tab (rebuilt 2026-09-03).

   WHAT CHANGED. Home used to be nine equal cards fed by nine scanner envelopes
   (~59MB) and ranked on raw family stats — an inventory of scanners, not an
   answer. It is now painted from ONE pipeline-built file (web/data/home.json,
   ~90KB, pipeline/build_home.py) and reads top-down as a decision:

     guide     — FIRST since 2026-09-25 (owner): what the cockpit is, the funnel,
                 the routine; its Hide ✕ is remembered per browser
     hero      — the date, the regime, sixteen market gauges (2026-09-25; the six
                 count tiles are gone), what changed, how fresh every source is;
                 a country bar (Global | US India Taiwan HK Korea Japan
                 Singapore | More | ±, 2026-09-25) turns the strip into that
                 market's macro lens; ± edits which markets are buttons (2026-10-12)
     brief     — five widget cards (leaders, rotation, yields, stocks, options):
                 ranked rows with thin bars, painted from home.json fields; the
                 prose lines they replaced (2026-09-24) survive as hover tips
     world     — 20 market tiles: cap-weighted composite, returns, breadth,
                 sovereign 10Y and its month change, CPI. Click = focus the
                 shortlists on that market.
     rotation  — GICS sector × market heat matrix, cap-weighted, nine windows
                 1W…1Y (2026-09-24: moved to the TOP of the page, above the hero)
     shortlist — stocks and options, sectioned by EVIDENCE (measured → sleeve →
                 descriptive), every row carrying its family's own validated
                 stat; the why-line is the row's hover tip and a country chip
                 filter sits top right (2026-09-25); → opens the tab with the row
     track     — every forward scoreboard the platform keeps, honestly
     legacy    — the nine old cards behind a disclosure, lazy-loaded

   HOUSE RULES. No blended cross-family score (measured worse, 49.1 vs 54.0
   up10). Nothing here computes a new number: the file is a selection over the
   scanner envelopes and this file only paints it. Loaded BEFORE app.js (like
   briefing.js) so renderHome() can delegate here at first paint; every helper
   it calls (esc, fmt*, hcSymTd, switchTab, drawCellSparks, state, TABS…) is an
   app.js global resolved at call time. */

const HOME = { data: undefined, loading: null, hz: '1D', sort: 'm1', focus: null, bound: false, legacyOpen: false, lens: undefined, lensLoading: null, pins: null, lensEdit: false };

function homeLoad() {
  if (HOME.data !== undefined) return Promise.resolve(HOME.data);
  if (!HOME.loading) {
    HOME.loading = fetch(DATA_DIR + 'home.json', { cache: 'no-store' })
      .then(r => (r.ok ? r.json() : null)).catch(() => null)
      .then(d => { HOME.data = (d && d.markets) ? d : 'error'; if (d && d.as_of) noteSession(d.as_of); return HOME.data; });
  }
  return HOME.loading;
}

/* ---------- tiny formatters (app.js fmt* are used where they fit) ---------- */
const h2Pct = (v, d = 1) => isNil(v) ? '<span class="muted">—</span>'
  : `<b class="${v > 0 ? 'pos' : v < 0 ? 'neg' : ''}">${esc(fmtSignedPct(Number(v.toFixed(d))))}</b>`;
const h2Num = (v, d = 1, suf = '') => isNil(v) ? '—' : esc(fmtNum(v, d) + suf);
const h2Sgn = (v, d = 1, suf = '') => isNil(v) ? '—' : `<span class="${v > 0 ? 'pos' : v < 0 ? 'neg' : ''}">${esc(fmtSigned(v, d) + suf)}</span>`;
const h2Cap = v => isNil(v) ? '—' : v >= 1e12 ? `$${(v / 1e12).toFixed(1)}T` : `$${(v / 1e9).toFixed(0)}B`;
const h2Money = v => isNil(v) ? '—' : (v < 0 ? '−' : '') + '$' + Math.abs(Math.round(v)).toLocaleString();
const h2Weekday = d => { try { return new Date(d + 'T00:00:00Z').toLocaleDateString('en-GB', { weekday: 'long', timeZone: 'UTC' }); } catch (e) { return ''; } };
const h2Bar = (v, span, label, cls) => barCell(isNil(v) ? null : Math.min(100, 100 * Math.abs(v) / span), label, cls || '');
function h2Mk(id) {
  const m = HOME.mk && HOME.mk.get(id);
  return `<span class="h2-mk" title="${esc(m ? m.name : id)}">${esc(m ? m.code : id)}</span>`;
}
function h2GoBtn(tab, params, label) {
  return `<button type="button" class="h2-go" data-go="${esc(tab)}" data-params="${esc(JSON.stringify(params || {}))}" ` +
    `data-tip="Open ${esc(TABS[tab === 'countries' ? 'rotation' : tab] ? TABS[tab === 'countries' ? 'rotation' : tab].title : tab)} with this row applied">${label || '→'}</button>`;
}
/* jump into a tab with filters pre-applied. switchTab() swaps in
   state.tabFilters[tab] on a real switch, so seeding it first is the whole
   deep-link mechanism — no URL state needed inside the same page. */
function h2Go(tab, params) {
  const key = tab === 'countries' ? 'rotation' : tab;
  if (!TABS[key]) return;
  /* Markets carries a GICS-sector scope (filters.gics) that only the heat-map
     cells and the Rotating card set. Every other jump — a market tile, a symbol
     link, the Whole-market row — is a fresh intent, so it clears the scope
     rather than inheriting one band from an earlier click (2026-10-07). */
  const p = Object.assign({}, params || {});
  if (key === 'rotation' && !('gics' in p)) p.gics = '';
  const f = Object.assign(defaultFilters(key), state.tabFilters[key] || {}, p);
  state.tabFilters[key] = f;
  if (state.tab === key) { state.filters = f; state.tabFilters[key] = f; syncFilterInputs(); }
  switchTab(tab);
  if (state.tab === key && tab !== 'countries') render();
}
const H2_SYM = s => dispSym(s);

/* ---------- hero: the day, the regime, the gauges ----------
   REBUILT 2026-09-25 (owner: the six count tiles were "not that useful"). The
   counts (tests, picks, cells, candidates) were inventory — how many rows each
   family holds — and every one is repeated on its band below. What the top of
   the page owes a reader is the MARKET: the regime verdict and the instruments
   it is read from, each with a level, a day and a month, a 40-session spark and
   a 52-week range pin. The strip is home.json `gauges`, the same rows the
   Macro › Gauges face shows, so a click opens that face. Deltas on volatility,
   rates and commodities stay in plain ink: a higher VIX or 10-year is a fact,
   not a win. Freshness and the since-last-session chips stay — they are the
   operational reads no other block carries. */
const H2_NEUTRAL = new Set(['Volatility', 'Rates', 'Commodity']);
function h2Gauge(g) {
  const pts = g.unit === 'pts', neutral = H2_NEUTRAL.has(g.cls);
  const chg = v => isNil(v) ? '—' : pts ? fmtSigned(v, 2) : fmtSignedPct(v);
  const cls = v => neutral || isNil(v) || v === 0 ? '' : v > 0 ? 'pos' : 'neg';
  const last = isNil(g.last) ? '—' : Math.abs(g.last) >= 1000 ? fmtInt(Math.round(g.last)) : fmtNum(g.last, 2);
  // stale = newest close is behind the instrument's own exchange (a missed
  // fetch); its 1D is still that session's own move, never a two-day span
  const warn = g.stale ? `⚠ STALE: newest close is ${g.asof || '?'} — the latest session is missing. ` : '';
  const tip = warn + `${g.label} · ${g.cls} · last ${last}${g.asof ? ' (' + g.asof + ')' : ''} · 1D ${chg(g.chg1d)} · 5D ${chg(g.chg5d)} · 1M ${chg(g.chg1m)} · YTD ${chg(g.ytd)}${pts ? ' (points)' : ''}` +
    ` · 90-day z ${isNil(g.z90) ? '—' : fmtSigned(g.z90, 2)} · at ${isNil(g.rng52w) ? '—' : fmtInt(g.rng52w) + '%'} of its 52-week range · trend ${g.trend || '—'}. Click to open Macro › Gauges.`;
  const spark = Array.isArray(g.spark) && g.spark.length > 1
    ? `<canvas class="cellspark h2-g-spark" width="120" height="24" data-spark="${esc(JSON.stringify(g.spark))}"></canvas>` : '<span class="h2-g-spark"></span>';
  return `<button type="button" class="h2-gauge${g.stale ? ' h2-stale' : ''}" data-go="macro" data-params="{}" data-tip="${esc(tip)}">` +
    `<span class="h2-g-h"><b>${g.stale ? '⚠ ' : ''}${esc(g.symbol)}</b><small>${esc(g.stale ? 'as of ' + (g.asof || '?').slice(5) : g.label || '')}</small></span><span class="h2-g-v">${esc(last)}</span>${spark}` +
    `<span class="h2-g-d"><i class="${cls(g.chg1d)}">${esc(chg(g.chg1d))}</i><small>1D</small><i class="${cls(g.chg1m)}">${esc(chg(g.chg1m))}</i><small>1M</small></span>` +
    `<span class="h2-g-r"><i style="left:${Math.max(0, Math.min(100, g.rng52w || 0)).toFixed(0)}%"></i></span></button>`;
}
/* ---------- the strip in labelled trays (2026-10-05) ----------
   Owner: "these cards are great, but there is a lot of information together —
   possible to segment it?" The tiles are unchanged; they sit in trays named for
   what they measure, so the eye reads five to eight groups instead of 16-23
   loose tiles. Global: US stocks · Volatility · Rates & credit · Dollar,
   commodities & crypto · Asia stocks. A country: Stocks · Volatility · Currency
   · Rates, then Growth · Prices & policy · Labour & sentiment · External &
   fiscal. Trays come from fields the files already carry (gauges `cls`, lens
   `kind` and `band`) in source order; a class with no tray of its own lands in
   "Other" rather than vanishing. */
const H2_TRAY_GAUGE = { 'Index/ETF': 'US stocks', Volatility: 'Volatility', Rates: 'Rates & credit', Ratio: 'Rates & credit',
  Commodity: 'Dollar, commodities & crypto', FX: 'Dollar, commodities & crypto', Crypto: 'Dollar, commodities & crypto' };
const H2_TRAY_ASIA = new Set(['India Index', 'Japan', 'Korea', 'Hong Kong', 'Taiwan', 'China']);
const H2_TRAY_TIP = {
  'US stocks': 'The three US index ETFs: large caps, the Nasdaq 100 and small caps.',
  Volatility: 'Implied volatility — what options price for the coming month (20-day realised where no implied series exists). Deltas stay in plain ink: higher vol is a fact, not a win.',
  'Rates & credit': 'US 10-year and 2-year yields, and high-yield against investment-grade bond ETFs (duration-heavy: it moves with rates as much as with credit spreads).',
  'Dollar, commodities & crypto': 'The dollar index, gold, WTI crude and bitcoin — the cross-asset faces of the Macro tab.',
  'Asia stocks': 'The benchmark index of each large Asian market. Pick the country above for its full lens.',
  Stocks: 'The benchmark index, and breadth — the share of covered names above their 50- and 200-day averages.',
  Currency: 'The currency against the US dollar (the dollar index for the US). Deltas stay in plain ink.',
  Rates: 'Government 2-year and 10-year yields and the 10Y − 2Y slope, in basis points.',
  Growth: 'Output and spending — real GDP, industrial production and retail sales, year on year.',
  'Prices & policy': 'Inflation (headline and core CPI) and the central bank rate, before and after inflation.',
  'Labour & sentiment': 'Unemployment, and consumer and business confidence (z = distance from its own history in standard deviations).',
  'External & fiscal': 'Current account, trade balance and FX reserves; government debt and budget balance.'
};
/* rows grouped by key in order of first appearance */
function h2TrayGroup(rows, keyOf) {
  const by = new Map();
  for (const r of rows) { const k = keyOf(r); if (!by.has(k)) by.set(k, []); by.get(k).push(r); }
  return by;
}
function h2Tray(name, tiles, verdicts) {
  if (!tiles.length) return '';
  const tip = H2_TRAY_TIP[name];
  return `<div class="h2-seg" style="--n:${tiles.length}"><div class="h2-seg-h"><b${tip ? ` data-tip="${esc(tip)}"` : ''}>${esc(name)}</b>` +
    (verdicts ? `<span class="h2-seg-v">${verdicts}</span>` : '') + `</div><div class="h2-seg-t">${tiles.join('')}</div></div>`;
}
function h2GaugeTrays(gauges) {
  const by = h2TrayGroup(gauges, g => H2_TRAY_GAUGE[g.cls] || (H2_TRAY_ASIA.has(g.cls) ? 'Asia stocks' : 'Other'));
  return `<div class="h2-segs">${[...by].map(([name, rows]) => h2Tray(name, rows.map(h2Gauge), '')).join('')}</div>`;
}
function h2Hero(h) {
  const g = h.regime || {};
  const cls = { risk_on: 'chip-green', neutral: 'chip-amber', risk_off: 'chip-red' }[g.label] || 'chip-grey';
  const nMkt = (h.counts || {}).markets || h.markets.length;
  const gauges = (h.gauges || []).length ? h2GaugeTrays(h.gauges) : '';
  /* freshness: every source behind the newest session, in sessions */
  const behind = Object.entries(h.sources || {}).filter(([, d]) => d && d < h.as_of)
    .map(([k, d]) => ({ k, d, n: sessionsBehind(d) })).filter(x => x.n > 0).sort((a, b) => b.n - a.n);
  /* one session behind is the normal state of every US-close file during Asian
     hours (they refresh at 06:15 SGT), so it is a muted phrase, not an alarm;
     two or more is a real gap and gets a chip that names the file. */
  const late = behind.filter(x => x.n >= 2), one = behind.filter(x => x.n === 1);
  const fresh = `<div class="h2-fresh"><span>Built ${esc((h.built_at || '').replace('T', ' ').slice(0, 16))} UTC · newest session <b>${esc(h.as_of)}</b></span>` +
    late.map(x => `<span class="chip ${x.n >= 3 ? 'chip-red' : 'chip-amber'}" data-tip="${esc(x.k)} last produced ${x.d} — see the header badge for the cause">${esc(x.k)} ${x.n} sessions behind</span>`).join('') +
    (one.length ? `<span data-tip="${esc(one.map(x => x.k + ' ' + x.d).join(' · '))} — US-close files refresh at 06:15 SGT, one session behind Asia is expected until then">${one.length} US-close source${one.length > 1 ? 's' : ''} one session behind</span>` : '') +
    (!behind.length ? '<span class="chip chip-green">every source current</span>' : '') + `</div>`;
  /* diff chips */
  let diff = '';
  const D = h.diff;
  if (D) {
    const chips = [];
    if (D.regime && D.regime.changed) chips.push(`<span class="chip chip-amber">regime ${esc(prettyTag(D.regime.prev || '?'))} → ${esc(prettyTag(D.regime.now || '?'))}</span>`);
    const io = (lab, d, tab) => {
      if (!d || (!d.in.length && !d.out.length)) return;
      chips.push(`<span class="chip chip-blue" data-tip="${esc(lab)}: entered ${d.in.join(', ') || '—'} · left ${d.out.join(', ') || '—'}">${esc(lab)} ` +
        (d.in.length ? `<b class="pos">+${d.in.length}</b>` : '') + (d.out.length ? ` <b class="neg">−${d.out.length}</b>` : '') + `</span>`);
    };
    io('level tests', D.levels); io('sell-premium', D.sell_premium); io('long-premium', D.long_premium); io('value', D.value_global); io('gap reversals', D.gap_reversal); io('board edges', D.board);
    if (D.new_picks && D.new_picks.length) chips.push(`<span class="chip chip-green">new picks: ${esc(D.new_picks.map(H2_SYM).join(', '))}</span>`);
    diff = `<div class="h2-diff"><span class="muted">Since ${esc((D.prev_as_of || '?'))}:</span>${chips.length ? chips.join('') : '<span class="muted">no measured set changed</span>'}</div>`;
  }
  const fm = HOME.focus && HOME.mk.get(HOME.focus);
  const scope = fm ? `${esc(fm.name)} · ${fmtInt(fm.n)} names · ${h2Cap(fm.cap_usd)}` : `${fmtInt(h.counts.symbols)} names · ${nMkt} markets`;
  /* 2026-09-25 macro insights: this is the 2-input swing-engine regime, labelled as
     such and in grey (label chips are never green/red), so it cannot read as a
     contradiction of the Risk-gauges verdict on the Backdrop card below */
  const reg = fm ? h2LensHead(fm) :
    `<span class="muted reg-title" data-tip="The 2-input regime the swing engine uses (SPY vs its 200-day average + VIX tercile). It is not a full risk read: rates, credit spreads and breadth are not in it — the Risk verdict on the Backdrop card is.">Swing-engine regime</span>` +
    `<span class="chip chip-grey reg-chip">${esc(prettyTag(g.label || 'unknown').toUpperCase())}</span>` +
    `<span class="h2-regime-note" data-tip="SPY>200d ${g.spy_above200 ? '✓' : '✗'} · VIX ${fmtNum(g.vix, 1)} · VIX/VIX3M ${fmtNum(g.vix_3m_ratio, 2)} · HYG/LQD z ${fmtSigned(g.hyg_lqd_z90, 2)} · SOX/NDX 1m ${fmtSignedPct(g.sox_ndx_chg1m)}">${esc(g.note || '')}</span>`;
  const strip = fm ? h2LensStrip(fm) : (gauges ? `<div class="h2-strip">${gauges}</div>` : '');
  return `<header class="h2-hero" id="h2-today">` +
    `<div class="h2-hero-top"><h2>Today</h2><span class="h2-date">${esc(h2Weekday(h.as_of))} ${esc(h.as_of)} · ${scope}</span>${h2LensBar(h)}</div>` +
    `<div class="h2-hero-reg">${reg}</div>` + strip + fresh + diff + `</header>`;
}

/* ---------- macro Backdrop card (2026-09-25, macro insights) ----------
   home.json `backdrop` (build_home.macro_backdrop over web/data/macro_insights.json):
   one line per cross-asset Macro face — Risk, Dollar, Oil/metals, Crypto — each a
   link to that face. The Risk item carries the Risk-gauges verdict (flag count and
   nearest trigger) and greys out when that block is not a fresh build. Label words
   stay in plain ink; an amber edge marks a face whose tone is amber. */
function h2Backdrop(h) {
  const bd = h.backdrop;
  if (!bd || !Array.isArray(bd.items) || !bd.items.length) return '';
  const risk = bd.risk || {};
  const items = bd.items.map(x => {
    const stale = x.status && x.status !== 'ok';
    let sub = x.line || '';
    if (x.face === 'gauges' && risk && !isNil(risk.count)) {
      const nt = risk.nearest_trigger;
      sub = `${risk.count} of 6 US risk flags on${(risk.flags_on || []).length ? ' (' + risk.flags_on.join(', ') + ')' : ''}` +
        (nt && nt.distance ? `; nearest trigger ${String(nt.flag || '').toUpperCase()} ${nt.distance}` : '') + '.';
    }
    const tip = `${x.name}${x.label ? ' — ' + x.label : ''}: ${x.line || ''}${x.as_of ? ' (as of ' + x.as_of + ')' : ''}${stale ? ' · STALE: the last good build is shown' : ''}. Click to open the Macro › ${x.name} face.`;
    return `<a class="h2-bd-item${x.tone === 'amber' ? ' h2-bd-amber' : ''}${stale ? ' h2-bd-stale' : ''}" href="${esc(x.href || '#macro/' + x.face)}" data-tip="${esc(tip)}">` +
      `<span class="h2-bd-h"><b>${esc(x.name)}</b>${x.label ? `<small>${esc(x.label)}</small>` : ''}${stale ? '<small>stale</small>' : ''}</span>` +
      `<span class="h2-bd-l">${esc(sub)}</span></a>`;
  }).join('');
  return `<section class="h2-bd-wrap" id="h2-backdrop"><div class="h2-bd-title" data-tip="The macro backdrop in one line per face, from the measured insight blocks on the Macro tab. Each item opens its face, where the evidence behind it sits.">Macro backdrop</div><div class="h2-bd">${items}</div></section>`;
}

/* ---------- country lens on the Today strip (2026-09-25) ----------
   Owner: "choose a country and it will tell me all macros to understand that
   market" — US, India, Taiwan, HK, Korea, Japan as buttons, the rest in a
   dropdown. The bar does not add a second country state: it sets HOME.focus,
   the same state a world tile or the shortlist chips set, so ONE choice turns
   the whole page to that market (strip, readout, shortlists, world tile).
   Global = the cross-asset gauges and the US-led regime, unchanged.
   A country repaints the strip from web/data/country_lens.json
   (pipeline/build_country_lens.py, fetched on the first click, ~220KB):
     market  — benchmark index, implied vol (else 20d realised), currency vs
               USD, 2Y / 10Y / slope, breadth: daily, 1D + 1M, 52-week pin
     economy — latest prints, the Macro tab's own levels and changes (vs prior
               print, vs 12M), the last 24 prints as spark, pin = the print's
               place in its own 10-year range
   and seven templated readout chips replace the regime line. The chips are
   descriptive reads with their sentence as the tip — never summed into a
   score (house rule). Deltas colour by the series' good direction; vol,
   yields and FX stay in plain ink like the Global strip. */
/* The buttons are the owner's own list (2026-10-12: "+/- to add or remove
   countries that I want to track here"): ± turns the bar into an edit row —
   a market on the bar carries a −, every other covered market a + — one click
   each, kept per browser. Singapore joins the default list. An unpinned market
   is still one pick away under More. */
const H2_LENS_DEF = ['US', 'India', 'Taiwan', 'Hong Kong', 'Korea', 'Japan', 'Singapore'];
const H2_LENS_LAB = { 'Hong Kong': 'HK' };
const H2_LENS_KEY = 'h2-lens-pins';
function h2LensPins() {
  if (!HOME.pins) {
    let p = null;
    try { p = JSON.parse(localStorage.getItem(H2_LENS_KEY) || 'null'); } catch (x) { /* storage blocked */ }
    HOME.pins = Array.isArray(p) ? p.filter(x => typeof x === 'string') : H2_LENS_DEF.slice();
  }
  return HOME.pins.filter(id => HOME.mk.has(id));
}
function h2LensPin(id, on) {
  h2LensPins();
  HOME.pins = HOME.pins.filter(x => x !== id).concat(on ? [id] : []);
  try { localStorage.setItem(H2_LENS_KEY, JSON.stringify(HOME.pins)); } catch (x) { /* storage blocked */ }
}
function h2LensReset() {
  HOME.pins = H2_LENS_DEF.slice();
  try { localStorage.removeItem(H2_LENS_KEY); } catch (x) { /* storage blocked */ }
}
function lensLoad() {
  if (HOME.lens !== undefined) return Promise.resolve(HOME.lens);
  if (!HOME.lensLoading) {
    HOME.lensLoading = fetch(DATA_DIR + 'country_lens.json', { cache: 'no-store' })
      .then(r => (r.ok ? r.json() : null)).catch(() => null)
      .then(d => { HOME.lens = (d && d.markets) ? d : null; return HOME.lens; });
  }
  return HOME.lensLoading;
}
function h2LensBar(h) {
  const f = HOME.focus || '';
  const pins = h2LensPins(), mainIds = new Set(pins);
  const rest = h.markets.filter(m => !mainIds.has(m.id)).sort((a, b) => a.name.localeCompare(b.name));
  const lab = id => H2_LENS_LAB[id] || id;
  if (HOME.lensEdit) {
    const pin = (id, on) => `<button type="button" class="h2-fc h2-lens-pin${on ? ' add' : ' on'}" data-lens-pin="${esc(id)}" data-on="${on ? 1 : 0}" ` +
      `data-tip="${esc(on ? `Add ${HOME.mk.get(id).name} to the bar` : `Take ${HOME.mk.get(id).name} off the bar — it stays under More`)}"><i>${on ? '+' : '−'}</i>${esc(lab(id))}</button>`;
    return `<div class="h2-filter h2-lens-bar h2-lens-editing" role="group" aria-label="Choose the countries on the bar">` +
      `<span class="muted">On the bar</span>` + (pins.length ? pins.map(id => pin(id, false)).join('') : `<span class="muted">— none —</span>`) +
      (rest.length ? `<span class="muted h2-lens-sep">Add</span>` + rest.map(m => pin(m.id, true)).join('') : '') +
      `<button type="button" class="h2-fc h2-lens-reset" data-lens-reset data-tip="Back to the default list: ${esc(H2_LENS_DEF.map(lab).join(', '))}">Reset</button>` +
      `<button type="button" class="h2-fc h2-lens-done" data-lens-edit data-tip="Close the edit row — the list is remembered in this browser">Done</button></div>`;
  }
  const btn = (id, lab, tip) => `<button type="button" class="h2-fc${f === id ? ' on' : ''}" data-focus="${esc(id)}" data-tip="${esc(tip)}">${esc(lab)}</button>`;
  const inRest = f && !mainIds.has(f);
  return `<div class="h2-filter h2-lens-bar" role="group" aria-label="Country">` +
    btn('', 'Global', 'Cross-asset gauges and the US-led regime') +
    pins.map(id => btn(id, lab(id), `${HOME.mk.get(id).name}: index, vol, currency, curve and the latest economic prints — the shortlists below follow`)).join('') +
    (rest.length ? `<select class="h2-lens-more${inRest ? ' on' : ''}" aria-label="More markets" data-tip="Every other covered market">` +
      `<option value="">More</option>` +
      rest.map(m => `<option value="${esc(m.id)}"${f === m.id ? ' selected' : ''}>${esc(m.name)}</option>`).join('') + `</select>` : '') +
    `<button type="button" class="h2-fc h2-lens-edit" data-lens-edit aria-label="Add or remove countries on this bar" data-tip="Add or remove the countries on this bar">±</button></div>`;
}
function h2LensData(id) {
  if (HOME.lens === undefined) { lensLoad().then(() => { if (state.tab === 'home') render(); }); return undefined; }
  return (HOME.lens && HOME.lens.markets[id]) || null;
}
function h2LensHead(fm) {
  const L = h2LensData(fm.id);
  if (!L) return `<span class="muted">${L === undefined ? `Loading ${esc(fm.name)}…` : `No country lens for ${esc(fm.name)} — country_lens.json is missing (run pipeline/build_country_lens.py).`}</span>`;
  const tone = { pos: 'chip-green', neg: 'chip-red', neu: 'chip-amber' };
  const idx = (L.market || [])[0];
  const head = L.head ? `<span class="chip ${tone[L.head.tone] || 'chip-grey'} reg-chip" data-tip="${esc((idx ? idx.label : 'The index') + ' against its 50- and 200-day averages — a descriptive trend state, not the regime model')}">${esc(L.head.label.toUpperCase())}</span>` : '';
  const trays = h2RoTrays(L);
  const ro = (L.readout || []).filter(c => !trays.has(H2_RO_TRAY[c.key])).map(c => h2RoChip(c, false)).join('');
  return head + ro + `<span class="h2-ro-go">${h2GoBtn('countries', {}, 'Macro › Countries →')}</span>`;
}
/* each readout chip rides on the tray it describes (owner 2026-10-05): the
   verdict sits over its own evidence — 10Y over the curve, CPI and Policy over
   prices — instead of in a row of its own; a chip whose tray is absent stays on
   the line above the strip. The tray caption already names trend, vol and
   currency, so those chips drop their label ("calm · 15.3" under VOLATILITY). */
const H2_LENS_TRAY = { index: 'Stocks', vol: 'Volatility', fx: 'Currency', yield: 'Rates' };
const H2_RO_TRAY = { trend: 'index', vol: 'vol', fx: 'fx', fx_home: 'fx', rates: 'yield', growth: 'Growth', infl: 'Prices & policy', policy: 'Prices & policy' };
const H2_RO_BARE = new Set(['trend', 'vol', 'fx', 'fx_home']);
const h2RoChip = (c, bare) => `<span class="chip ${c.tone === 'pos' ? 'chip-green' : c.tone === 'neg' ? 'chip-red' : 'chip-grey'} h2-ro" data-tip="${esc(c.tip)}">` +
  `${bare ? '' : `<small>${esc(c.label)}</small> `}${esc(c.value)}</span>`;
const h2RoTrays = L => new Set([...(L.market || []).map(t => t.kind || 'other'), ...(L.economy || []).map(t => t.band || 'Other')]);
const H2_LENS_NEUTRAL = new Set(['vol', 'yield', 'fx']);
function h2LensDaily(t) {
  const slope = (t.tv || '').includes('−'), neutral = H2_LENS_NEUTRAL.has(t.kind);
  const chg = v => isNil(v) ? '—' : t.unit === 'bp' ? (v === 0 ? '0' : fmtSigned(v, 0)) + 'bp' : t.unit === 'pts' ? (v === 0 ? '0.00' : fmtSigned(v, 2))
    : v === 0 ? '0.0%' : fmtSignedPct(v);
  const cls = v => neutral || isNil(v) || v === 0 ? '' : v > 0 ? 'pos' : 'neg';
  const last = isNil(t.last) ? '—' : slope ? fmtSigned(t.last * 100, 0) + 'bp' : t.kind === 'yield' ? fmtNum(t.last, 2) + '%'
    : Math.abs(t.last) >= 1000 ? fmtInt(Math.round(t.last)) : fmtNum(t.last, t.kind === 'fx' && Math.abs(t.last) < 10 ? 4 : 2);
  const tip = `${t.label} · last ${last}${t.asof ? ' (' + t.asof + ')' : ''} · 1D ${chg(t.chg1d)} · 5D ${chg(t.chg5d)} · 1M ${chg(t.chg1m)} · 3M ${chg(t.chg3m)} · YTD ${chg(t.ytd)}` +
    ` · at ${isNil(t.rng52w) ? '—' : fmtInt(t.rng52w) + '%'} of its 52-week range` +
    (isNil(t.vs200) ? '' : ` · ${fmtSigned(t.vs200, 1)}% vs 200-day, ${fmtSigned(t.vs50, 1)}% vs 50-day`) +
    (isNil(t.pct1y) ? '' : ` · ${fmtInt(t.pct1y)}th percentile of its past year`) + (t.tip ? '. ' + t.tip : '') + '. Click to open Macro › Countries.';
  const warn = t.suspect ? `⚠ DATA: ${t.suspect}. ` : '';
  const spark = Array.isArray(t.spark) && t.spark.length > 1
    ? `<canvas class="cellspark h2-g-spark" width="120" height="24" data-spark="${esc(JSON.stringify(t.spark))}"></canvas>` : '<span class="h2-g-spark"></span>';
  return `<button type="button" class="h2-gauge${t.suspect ? ' h2-suspect' : ''}" data-go="countries" data-params="{}" data-tip="${esc(warn + tip)}">` +
    `<span class="h2-g-h"><b>${t.suspect ? '⚠ ' : ''}${esc(t.symbol)}</b><small>${esc(t.label || '')}</small></span><span class="h2-g-v">${esc(last)}</span>${spark}` +
    (t.suspect ? `<span class="h2-g-d"><small>vendor bad print — hover</small></span>`
      : `<span class="h2-g-d"><i class="${cls(t.chg1d)}">${esc(chg(t.chg1d))}</i><small>1D</small><i class="${cls(t.chg1m)}">${esc(chg(t.chg1m))}</i><small>1M</small></span>`) +
    `<span class="h2-g-r"><i style="left:${Math.max(0, Math.min(100, t.rng52w || 0)).toFixed(0)}%"></i></span></button>`;
}
/* breadth has no history file — it is the world board's own figure, drawn as a
   bar (share of names above the 50-day) rather than a spark */
function h2LensBreadth(fm) {
  if (isNil(fm.breadth50)) return '';
  const tip = `${fm.name}: ${fmtNum(fm.breadth50, 0)}% of covered names above their 50-day average, ${fmtNum(fm.breadth200, 0)}% above their 200-day; ` +
    `${fmtInt(fm.adv)} advancing / ${fmtInt(fm.dec)} declining on the day${fm.tag ? ' — ' + fm.tag : ''}. Same figures as the world board tile.`;
  const b = v => `<span class="h2-lens-bb"><i style="width:${Math.max(0, Math.min(100, v || 0)).toFixed(0)}%"></i></span>`;
  return `<button type="button" class="h2-gauge" data-go="countries" data-params="{}" data-tip="${esc(tip)}">` +
    `<span class="h2-g-h"><b>Breadth</b><small>% above avg</small></span><span class="h2-g-v">${esc(fmtNum(fm.breadth50, 0))}%<small class="muted"> &gt;50d</small></span>` +
    `${b(fm.breadth50)}${b(fm.breadth200)}` +
    `<span class="h2-g-d"><i>${esc(fmtNum(fm.breadth200, 0))}%</i><small>&gt;200d</small></span></button>`;
}
function h2PrintWhen(t) {
  if (!t.asof) return '';
  const d = new Date(t.asof + 'T00:00:00Z'), y = String(d.getUTCFullYear()).slice(2);
  if (t.cadence === 'annual') return String(d.getUTCFullYear());
  if (t.cadence === 'quarterly') return `Q${Math.floor(d.getUTCMonth() / 3) + 1} ’${y}`;
  return d.toLocaleDateString('en-GB', { month: 'short', timeZone: 'UTC' }) + ` ’${y}`;
}
function h2LensPrint(t) {
  const u = t.unit;
  const lv = v => isNil(v) ? '—' : u === '%' ? fmtNum(Math.abs(v) < 0.05 ? 0 : v, 1) + '%' : u === 'z' ? 'z ' + fmtSigned(v, 2)
    : u === '$bn' ? '$' + fmtInt(Math.round(v)) + 'bn' : u === 'USD bn' ? (v < 0 ? '−$' : '$') + fmtNum(Math.abs(v), 1) + 'bn' : fmtNum(v, 2);
  /* the tile carries the figure, the tip carries the unit (pp, $bn, z) — a
     120px tile cannot hold "+0.07pp prior +2.84pp 12M" */
  const dd = v => isNil(v) ? '—' : v === 0 ? '0.0' : fmtSigned(v, Math.abs(v) >= 10 ? 0 : Math.abs(v) < 0.1 ? 2 : 1);
  const du = v => isNil(v) ? '—' : u === '%' ? fmtSigned(v, 2) + 'pp' : u === 'USD bn' || u === '$bn' ? fmtSigned(v, 1) + 'bn' : fmtSigned(v, 2);
  const cls = v => isNil(v) || v === 0 || (t.good !== 'up' && t.good !== 'down') ? '' : (v > 0) === (t.good === 'up') ? 'pos' : 'neg';
  const when = h2PrintWhen(t);
  const tip = `${t.label} · ${t.band} · ${lv(t.last)} as of ${t.asof || '—'} (${t.cadence || '?'} print) · vs prior print ${du(t.chg_prior)}${isNil(t.chg_prior_pct) ? '' : ' (' + fmtSignedPct(t.chg_prior_pct) + ')'} · vs 12 months earlier ${du(t.chg12m)}${isNil(t.chg12m_pct) ? '' : ' (' + fmtSignedPct(t.chg12m_pct) + ')'}` +
    (isNil(t.rng) ? '' : ` · at ${fmtInt(t.rng)}% of its range since ${t.rng_from}`) +
    (isNil(t.med5y) ? '' : ` · 5-year median ${fmtNum(t.med5y, 1)}%`) +
    (t.verified ? '' : ' · vendor series not independently verified') + '. Same number as the Macro tab. Click to open Macro › Countries.';
  const spark = Array.isArray(t.spark) && t.spark.length > 1
    ? `<canvas class="cellspark h2-g-spark" width="120" height="24" data-spark="${esc(JSON.stringify(t.spark))}"></canvas>` : '<span class="h2-g-spark"></span>';
  return `<button type="button" class="h2-gauge h2-print" data-go="countries" data-params="{}" data-tip="${esc(tip)}">` +
    `<span class="h2-g-h"><b>${esc(t.symbol)}</b><small>${esc(when)}</small></span><span class="h2-g-v">${esc(lv(t.last))}</span>${spark}` +
    `<span class="h2-g-d"><i class="${cls(t.chg_prior)}">${esc(dd(t.chg_prior))}</i><small>prior</small><i class="${cls(t.chg12m)}">${esc(dd(t.chg12m))}</i><small>12M</small></span>` +
    `<span class="h2-g-r"${isNil(t.rng) ? ' style="visibility:hidden"' : ''}><i style="left:${Math.max(0, Math.min(100, t.rng || 0)).toFixed(0)}%"></i></span></button>`;
}
function h2LensStrip(fm) {
  const L = h2LensData(fm.id);
  if (!L) return '';
  const trays = h2RoTrays(L), ro = new Map();
  for (const c of L.readout || []) {
    const k = H2_RO_TRAY[c.key];
    if (trays.has(k)) ro.set(k, (ro.get(k) || '') + h2RoChip(c, H2_RO_BARE.has(c.key)));
  }
  const mkt = h2TrayGroup(L.market || [], t => t.kind || 'other');
  const breadth = h2LensBreadth(fm);
  if (breadth && !mkt.has('index')) mkt.set('index', []);
  const mk = [...mkt].map(([k, rows]) =>
    h2Tray(H2_LENS_TRAY[k] || 'Other', rows.map(h2LensDaily).concat(k === 'index' && breadth ? [breadth] : []), ro.get(k))).join('');
  const ec = [...h2TrayGroup(L.economy || [], t => t.band || 'Other')].map(([k, rows]) => h2Tray(k, rows.map(h2LensPrint), ro.get(k))).join('');
  return `<div class="h2-strip h2-lens">` +
    `<div class="h2-lens-band">Market<small>daily close · 1D and 1M change · pin = place in the 52-week range</small></div><div class="h2-segs">${mk}</div>` +
    (ec ? `<div class="h2-lens-band">Economy<small>latest print · change vs the prior print and vs 12 months earlier · pin = place in its own 10-year range</small></div><div class="h2-segs">${ec}</div>` : '') +
    `</div>`;
}

/* ---------- the brief: five widget cards, one reading each ----------
   REBUILT 2026-09-24 (owner: the five prose lines were "too text-y"). Every
   reading that was a sentence is now a card holding a ranked list: a thin bar
   per row, the figure in text ink, and the sentence it replaced kept as the
   hover tip — nothing the prose said is lost, it just stops being prose.
   Signed returns keep the house pos/neg ink; yield changes and modelled odds
   are magnitude bars in the accent, uncoloured, because "up" is not a verdict
   for them. Nothing here computes a new number (house rule): every figure is a
   field of home.json, ranked. Rows in the first three cards deep-link like the
   heat cells (data-go); the stock and option cards carry symbol links, so their
   jumps sit on explicit → buttons instead. */
const h2BCard = (label, sub, body, go) =>
  `<div class="h2-bc"><div class="h2-bc-h"><span>${esc(label)}</span>${sub ? `<small>${sub}</small>` : ''}${go || ''}</div>${body}</div>`;
/* one ranked row: lead | bar | figure. `mag` = single-hue magnitude bar in the
   accent (no sign colour); default = diverging bar from a centre zero line. */
function h2BRow(lead, v, span, txt, tip, go, mag) {
  const w = (100 * Math.min(1, Math.abs(v) / span)).toFixed(0);
  const bar = mag ? `<span class="h2-bm"><i style="width:${w}%"></i></span>` : hcDivBar(v, span);
  const cls = mag ? '' : v > 0 ? 'pos' : v < 0 ? 'neg' : '';
  return `<div class="h2-br"${tip ? ` data-tip="${esc(tip)}"` : ''}${go ? ` data-go="${esc(go.tab)}" data-params="${esc(JSON.stringify(go.params))}"` : ''}>` +
    `<span class="h2-br-l">${lead}</span>${bar}<b class="${cls}">${txt}</b></div>`;
}
const h2SymA = s => `<a class="sym" href="${tvUrl(s)}" target="_blank" rel="noopener">${esc(dispSym(s))}</a>`;
/* short sector names for the narrow card rows; the hover tip carries the full name */
const H2_SEC_SHORT = { 'Information Technology': 'Info Tech', 'Communication Services': 'Comm Services',
  'Consumer Discretionary': 'Cons Discretionary', 'Consumer Staples': 'Cons Staples' };
const h2Meter = pct => `<span class="h2-breadth"><i style="width:${Math.max(0, Math.min(100, pct || 0))}%"></i></span>`;

function h2Brief(h) {
  const M = h.markets.filter(m => !isNil(m.r.m1));
  const byM1 = [...M].sort((a, b) => b.r.m1 - a.r.m1);
  const broad = M.filter(m => !isNil(m.breadth50)).sort((a, b) => b.breadth50 - a.breadth50);
  const y = h.markets.filter(m => !isNil(m.y10_1m_bp));
  const yUp = y.filter(m => m.y10_1m_bp > 0).length;
  const yTop = [...y].sort((a, b) => b.y10_1m_bp - a.y10_1m_bp);
  const hz = h.heat.h[HOME.hz] ? HOME.hz : '1W', grid = h.heat.h[hz];
  const cells = [];
  h.heat.sectors.forEach((s, i) => h.heat.markets.forEach((m, j) => {
    const v = grid[i][j], n = h.heat.n[i][j];
    if (!isNil(v) && n >= 8) cells.push({ s, m, v, n });
  }));
  cells.sort((a, b) => b.v - a.v);
  const mkName = id => { const m = HOME.mk.get(id); return m ? m.name : id; };
  const mkGo = name => ({ tab: 'rotation', params: { sector: name, wl: '', search: '' } });

  /* 1 — leaders & laggards: the ranking no tile carries */
  const six = byM1.length > 6 ? byM1.slice(0, 3).concat(byM1.slice(-3)) : byM1;
  const span1 = Math.max(3, ...six.map(m => Math.abs(m.r.m1)));
  const mrow = m => h2BRow(`${h2Mk(m.id)} <b>${esc(m.name)}</b>`, m.r.m1, span1, esc(fmtSignedPct(m.r.m1)),
    `${m.name}: ${fmtSignedPct(m.r.m1)} over 1M, cap-weighted in local currency · rank ${m.rank_m1} of ${byM1.length} · ${isNil(m.breadth50) ? '—' : fmtInt(m.breadth50) + '%'} of names above the 50-day. Click to open Markets on this country.`,
    mkGo(m.name));
  const lead = h2BCard('Leaders & laggards', 'cap-weighted 1M · local currency',
    (byM1.length > 6
      ? `<div class="h2-bg">Leading</div>${byM1.slice(0, 3).map(mrow).join('')}<div class="h2-bg">Lagging</div>${byM1.slice(-3).reverse().map(mrow).join('')}`
      : byM1.map(mrow).join('')) +
    (broad.length > 1
      ? `<div class="h2-bf"><span>Breadth widest <b>${esc(broad[0].name)}</b> ${h2Meter(broad[0].breadth50)} ${fmtInt(broad[0].breadth50)}%</span>` +
        `<span>thinnest <b>${esc(broad[broad.length - 1].name)}</b> ${h2Meter(broad[broad.length - 1].breadth50)} ${fmtInt(broad[broad.length - 1].breadth50)}%</span></div>`
      : ''),
    `<button type="button" class="h2-go" data-jump="h2-world" data-tip="Jump to the world board — every market, with sparklines">all ${byM1.length} ↓</button>`);

  /* 2 — rotation: the extremes of the heat map above, on its window */
  const five = cells.slice(0, 3).concat(cells.slice(-2));
  const span2 = Math.max(3, ...five.map(c => Math.abs(c.v)));
  const crow = c => h2BRow(`<b>${esc(H2_SEC_SHORT[c.s] || c.s)}</b> ${h2Mk(c.m)}`, c.v, span2, esc(fmtSignedPct(c.v)),
    `${c.s} in ${mkName(c.m)}: ${fmtSignedPct(c.v)} over ${hz}, cap-weighted, ${fmtInt(c.n)} names. Click to open Markets on this sector in this country.`,
    { tab: 'rotation', params: { sector: mkName(c.m), gics: c.s, wl: '', search: '' } });
  const rot = h2BCard('Rotating', `${esc(hz)} · sector × market cells with ≥8 names`,
    cells.length >= 4
      ? `<div class="h2-bg">Into</div>${cells.slice(0, 3).map(crow).join('')}<div class="h2-bg">Out of</div>${cells.slice(-2).reverse().map(crow).join('')}`
      : '<div class="muted">Too few cells with ≥8 names.</div>',
    `<button type="button" class="h2-go" data-jump="h2-heat" data-tip="Jump to the heat map — its window chips drive this card">heat map ↑</button>`);

  /* 3 — sovereign 10-years: a count, a meter, the biggest movers. Uncoloured:
     a rising yield is neither good nor bad, so the bars are magnitude only. */
  const ymax = Math.max(10, ...y.map(m => Math.abs(m.y10_1m_bp)));
  const yrow = m => h2BRow(`${h2Mk(m.id)} <b>${esc(m.name)}</b> <span class="muted">${h2Num(m.y10, 2, '%')}</span>`, m.y10_1m_bp, ymax, esc(fmtSigned(m.y10_1m_bp, 0)) + 'bp',
    `${m.name} 10Y ${fmtNum(m.y10, 2)}%: ${fmtSigned(m.y10_1m_bp, 0)}bp over 1M, ${fmtSigned(m.y10_3m_bp, 0)}bp over 3M. Click to open Macro.`,
    { tab: 'countries', params: {} }, true);
  /* a 10Y the pipeline flagged as a vendor bad print (y10_suspect) is out of
     the count and the movers — named here, never silently dropped */
  const yOut = h.markets.filter(m => m.y10_suspect);
  const ySus = yOut.length ? `<div class="muted" data-tip="${esc(yOut.map(m => `${m.name}: ${m.y10_suspect}`).join(' · '))}">⚠ left out, vendor bad print: ${yOut.map(m => esc(m.name)).join(', ')}</div>` : '';
  const yl = yTop.slice(0, 2).concat(yTop.length > 2 && yTop[yTop.length - 1].y10_1m_bp < 0 ? [yTop[yTop.length - 1]] : []);
  const yields = h2BCard('Sovereign 10-year', '1-month change',
    y.length
      ? `<div class="h2-bhero"><b>${yUp}<small>/${y.length}</small></b><span>markets with the 10Y yield higher than a month ago</span></div>` +
        `<div class="h2-meter" data-tip="${yUp} of ${y.length} sovereign 10-year yields rose over the month"><i style="width:${(100 * yUp / y.length).toFixed(0)}%"></i></div>` +
        `<div class="h2-bg">Biggest moves</div>${yl.map(yrow).join('')}` + ySus
      : '<div class="muted">No sovereign yields loaded.</div>',
    h2GoBtn('countries', {}, 'Macro →'));

  /* 4 — stocks: the names behind the tiles */
  const L = h.stocks.levels[0], gp = h.stocks.gaps, mom = h.stocks.momentum.filter(r => r.is_new);
  const line = (label, body, go) => `<div class="h2-bl"><span>${esc(label)}</span><div class="h2-bsyms">${body}</div>${go || ''}</div>`;
  const syms = (rows, max, tip) => rows.slice(0, max).map(r => `<span data-tip="${esc(tip(r))}">${h2SymA(r.symbol)}</span>`).join('') +
    (rows.length > max ? `<span class="muted">+${rows.length - max} more</span>` : '');
  const stocks = h2BCard('Stocks', 'the names behind the tiles',
    line('Levels', L
      ? `${h2SymA(L.symbol)} ${h2Chip(L.dir === 'up' ? 'chip-green' : 'chip-red', `${L.dir === 'up' ? '▲' : '▼'} ${L.level_label}`)}` +
        `<span class="h2-bm inl" data-tip="${esc(L.why)}"><i style="width:${Math.max(0, Math.min(100, L.strength))}%"></i></span><b>${fmtPct(L.strength)}</b> <span class="muted">modelled break</span>${h2Earn(L)}`
      : '<span class="muted">no true level test today</span>',
      L ? h2GoBtn('highlow', { search: H2_SYM(L.symbol), wl: '', sector: '' }) : '') +
    line('Gap reversals', gp.rows.length
      ? syms(gp.rows, 10, r => r.why) + (gp.tradeable === false ? '<span class="muted">· session opened — history</span>' : '')
      : '<span class="muted">none in the reversal band</span>', h2GoBtn('gap', {})) +
    line('Picks called', mom.length
      ? syms(mom, 6, r => `${r.track_label} · ${r.why}`)
      : `<span class="muted">no new Daily Pick since ${esc(h.stocks.picks_latest || '—')}</span>`, h2GoBtn('picks', {})),
    `<button type="button" class="h2-go" data-jump="h2-stocks" data-tip="Jump to the stock shortlist">shortlist ↓</button>`);

  /* 5 — options: four stat tiles */
  const sp = h.options.sell_premium[0], lp = h.options.long_premium[0], bd = h.options.board[0];
  const ni = h.options.india.index.find(r => r.symbol === 'NIFTY');
  const tile = (label, who, val, sub, go, tip) =>
    `<div${tip ? ` data-tip="${esc(tip)}"` : ''}><span>${esc(label)}</span>` +
    (who || go ? `<div class="h2-bsyms">${who || ''}${go || ''}</div>` : '') + `<b class="v">${val}</b><small>${sub}</small></div>`;
  const ivmx = ni ? Math.max(ni.iv30 || 0, ni.rv20 || 0, 1) : 1;
  const opts = h2BCard('Options', 'measured on the name\'s own history vs what the price implies',
    `<div class="h2-bo">` +
    (sp ? tile('Sell premium', h2SymA(sp.symbol), `VRP ${esc(fmtSigned(sp.vrp, 1))}`, `IV30 ${fmtPct(sp.iv30)} vs realised ${fmtPct(sp.rv20)}`, h2GoBtn('options', { search: sp.symbol, wl: '', sector: '' }), sp.why)
        : tile('Sell premium', '', '—', 'no name in the cell')) +
    (lp ? tile('Long premium', h2SymA(lp.symbol), `edge ${fmtNum(lp.straddle_edge, 2)}`, `moved ${fmtPct(lp.emp_move)} vs ${fmtPct(lp.exp_move)} priced`, h2GoBtn('options', { search: lp.symbol, wl: '', sector: '' }), lp.why)
        : tile('Long premium', '', '—', 'no name in the cell')) +
    (bd ? tile('Best board edge', h2SymA(bd.symbol), `${esc(fmtSigned(bd.edge_pp, 1))}pp`, `${esc(prettyTag(bd.structure))} · ${fmtInt(bd.dte)}d · P ${fmtInt(bd.p_emp)}% vs ${fmtInt(bd.p_model)}%`, h2GoBtn('optstrat', { search: bd.symbol }), bd.why)
        : tile('Best board edge', '', '—', 'no board edge ≥1pp')) +
    (ni ? tile('NIFTY IV vs realised', '<b>NIFTY</b>', `${fmtPct(ni.iv30)} <span class="muted">vs</span> ${fmtPct(ni.rv20)}`,
        `<span class="h2-bm" title="implied"><i style="width:${(100 * ni.iv30 / ivmx).toFixed(0)}%"></i></span><span class="h2-bm g" title="realised"><i style="width:${(100 * ni.rv20 / ivmx).toFixed(0)}%"></i></span>`, '',
        `NIFTY: IV30 ${fmtPct(ni.iv30)} vs 20-day realised ${fmtPct(ni.rv20)} · VRP ${fmtSigned(ni.vrp, 1)} · straddle edge ${fmtNum(ni.straddle_edge, 2)} · blue bar = implied, grey = realised`)
        : tile('NIFTY IV vs realised', '', '—', 'no India index chain')) +
    `</div>`, h2GoBtn('options', {}, 'Options →'));

  return `<section class="h2-brief">${lead}${rot}${yields}${stocks}${opts}</section>`;
}

/* ---------- world board ---------- */
function h2World(h) {
  const key = HOME.sort;
  const ms = [...h.markets].sort((a, b) => {
    const av = key === 'cap' ? (a.cap_usd || 0) : key === 'breadth' ? (a.breadth50 || 0) : key === 'y10' ? (a.y10_1m_bp || 0) : (a.r[key] ?? -1e9);
    const bv = key === 'cap' ? (b.cap_usd || 0) : key === 'breadth' ? (b.breadth50 || 0) : key === 'y10' ? (b.y10_1m_bp || 0) : (b.r[key] ?? -1e9);
    return bv - av;
  });
  /* Chronological, shortest horizon first (1W, 1M, 3M, YTD), matching every
     other horizon row on the site. Order here is display only: the selected
     chip comes from HOME.sort, so 1M stays the default. */
  const sorts = [['w1', '1W'], ['m1', '1M'], ['m3', '3M'], ['ytd', 'YTD'], ['breadth', 'Breadth'], ['y10', '10Y Δ'], ['cap', 'Cap']];
  const bar = sorts.map(([k, l]) => `<button type="button" class="h2-hz${HOME.sort === k ? ' on' : ''}" data-sort="${k}">${l}</button>`).join('');
  const tagCls = t => /leader/.test(t || '') ? 'chip-green' : /laggard/.test(t || '') ? 'chip-red' : /broad/.test(t || '') ? 'chip-blue' : 'chip-amber';
  const tiles = ms.map(m => {
    const eqTip = `Equal-weight (the median name): 1W ${fmtSignedPct(m.eq.w1)} · 1M ${fmtSignedPct(m.eq.m1)} · 3M ${fmtSignedPct(m.eq.m3)}. Cap-weighted 6M ${fmtSignedPct(m.r.m6)} · 1Y ${fmtSignedPct(m.r.y1)}. ${fmtInt(m.adv)} advancing / ${fmtInt(m.dec)} declining today.`;
    /* CAP-weighted, which is what ② Markets and ① Macro mean by "Breadth 50d"
       on their default ⚖ setting. The headcount is the other honest answer and
       is often far away — Singapore reads 30% of names against 63% of value —
       so the tooltip carries the 200-day beside it and says which one this is,
       rather than leaving the reader to assume it is a count of companies. */
    const brTip = `${fmtInt(m.breadth50)}% of ${esc(m.name)}'s market VALUE is above its 50-day average (${fmtInt(m.breadth200)}% above the 200-day) — capitalisation-weighted, the same ⚖ basis the Markets and Macro tabs use, so a handful of megacaps holding up while the tail rolls over reads high here and would read low as a headcount.`;
    const macroTip = (m.y10_suspect ? `⚠ DATA: 10Y withheld — ${m.y10_suspect}. ` : '') + `10Y ${h2Num(m.y10, 2, '%')} (${fmtSigned(m.y10_1m_bp, 0)}bp over 1M, ${fmtSigned(m.y10_3m_bp, 0)}bp over 3M) · 10−2 slope ${h2Num(m.slope_10_2, 2)} · policy ${h2Num(m.policy, 2, '%')} · CPI ${h2Num(m.cpi, 1, '%')} · GDP ${h2Num(m.gdp_yy, 1, '%')} y/y · unemployment ${h2Num(m.unemp, 1, '%')}`;
    return `<div class="h2-tile${HOME.focus === m.id ? ' focus' : ''}" data-mkt="${esc(m.id)}" data-tip="Composite of the 40 largest names by free-float cap, rebased to 100 over 126 sessions (local currency). Click to focus the shortlists on ${esc(m.name)}; click again to clear.">` +
      `<div class="h2-tile-h"><b>${esc(m.name)}</b><span class="h2-code">${esc(m.code)}</span>` +
      (m.tag ? `<span class="chip h2-tag ${tagCls(m.tag)}">${esc(m.tag)}</span>` : '') +
      `<span class="h2-cap" data-tip="${esc(h2CapTip(m))}">${h2Cap(m.cap_usd)} · ${fmtInt(m.n)}</span></div>` +
      (m.spark ? `<canvas class="cellspark h2-spark" width="240" height="46" data-spark="${esc(JSON.stringify(m.spark))}"></canvas>` : '<div class="h2-spark muted">no series</div>') +
      `<div class="h2-ret" data-tip="${esc(eqTip)}"><span data-tip="${esc(m.sess && m.sess.partial
        ? `1D blank: ${m.name}'s ${m.sess.date} session was still trading when prices were fetched (volume ${fmtInt(m.sess.vol_pct)}% of a normal day). A part-day is not a day, so the figure appears once that session has closed.`
        : `1D is the whole market, cap-weighted, like the four beside it: its last complete session${m.sess ? ' (' + m.sess.date + ')' : ''}. The curve above is the 40 largest names by free float, so on a day the tail moves against the megacaps the curve's last step and this figure differ.`)}">1D ${h2Pct(m.r.d1)}</span><span>1W ${h2Pct(m.r.w1)}</span><span>1M ${h2Pct(m.r.m1)}</span><span>3M ${h2Pct(m.r.m3)}</span><span>YTD ${h2Pct(m.r.ytd)}</span></div>` +
      `<div class="h2-tile-f" data-tip="${esc(macroTip)}"><span class="h2-breadth" data-tip="${esc(brTip)}"><i style="width:${Math.max(0, Math.min(100, m.breadth50 || 0))}%"></i></span><span data-tip="${esc(brTip)}">${fmtInt(m.breadth50)}% &gt;50d</span>` +
      `<span>· 10Y ${m.y10_suspect ? '⚠' : `${h2Num(m.y10, 2, '%')} ${h2Sgn(m.y10_1m_bp, 0, 'bp')}`}</span><span>· CPI ${h2Num(m.cpi, 1, '%')}</span>` +
      `<span class="h2-tile-go">${h2GoBtn('countries', {}, 'Macro')}${h2GoBtn('rotation', { sector: m.name, wl: '', search: '' }, 'Markets')}</span></div></div>`;
  }).join('');
  return `<section class="h2-sec" id="h2-world"><div class="h2-sec-h"><h3>World board</h3><span class="h2-sub">${(h.counts || {}).markets || h.markets.length} markets, cap-weighted composites over 126 sessions · sort by</span>${bar}</div><div class="h2-tiles">${tiles}</div></section>`;
}

/* The one place Home states a market's SIZE, so both the world-board tile and
   the heat matrix header say it the same way.

   `cap_usd` is the COVERED tape — the companies this platform actually carries,
   with cross-listings and dual share classes dropped — which is the identical
   number ② Markets prints as Mkt Cap and ① Macro divides by GDP. Home used to
   headline `world_cap.by_exchange` instead: everything quoted on that exchange
   above $50M with no index or liquidity filter, which is 3,101 lines and $5.13T
   for India where the covered tape is 1,063 lines and $4.94T. Two definitions
   under one "$X T" label is the whole reason the tabs disagreed, so the wide
   figure now only ever appears here, as the denominator it actually is. */
function h2CapTip(m) {
  let s = m.name + ' — ' + h2Cap(m.cap_usd) + ' across ' + fmtInt(m.n)
    + ' companies, the tape this platform covers (cross-listings and dual share '
    + 'classes counted once). Same figure as the Markets and Macro tabs.';
  if (m.cov_pct != null && m.exch_cap_usd) {
    s += ' That is ' + fmtInt(m.cov_pct) + '% of the ' + h2Cap(m.exch_cap_usd)
      + ' quoted on its own exchanges above $50M (' + fmtInt(m.n_lines) + ' lines).';
  } else if (m.exch_cap_usd) {
    s += ' No coverage figure: its exchanges quote ' + h2Cap(m.exch_cap_usd)
      + ' of companies primary or domiciled there, and this row is larger than '
      + 'that because most of what trades on it is listed at home somewhere else.';
  }
  return s;
}

/* ---------- sector × market heat matrix ---------- */
function h2HeatColor(v, span) {
  if (isNil(v)) return '';
  const dark = document.documentElement.dataset.theme === 'dark';
  const a = Math.min(Math.abs(v) / span, 1) * (dark ? 0.55 : 0.42) + 0.06;
  const rgb = v >= 0 ? (dark ? '63,185,80' : '26,127,55') : (dark ? '248,81,73' : '198,40,40');
  return `background:rgba(${rgb},${a.toFixed(2)})`;
}
function h2Heat(h) {
  const H = h.heat, hz = H.h[HOME.hz] ? HOME.hz : '1W', grid = H.h[hz], g1 = H.h['1D'];
  /* 1D (2026-09-30) is ONE session per market, and markets do not share a
     calendar: every column names its own date; a market still trading when
     prices were fetched shows its previous complete session (engine_rotation
     falls back since 2026-10-01, `sess.live` names the day still trading) and
     is blank only when no complete bar exists (a part-day is not a day); a
     column whose session is older than most markets' (a holiday) is dimmed. */
  const d1 = hz === '1D', ssn = id => (HOME.mk.get(id) || {}).sess || null;
  const tally = {};
  H.markets.forEach(id => { const s = ssn(id); if (s && !s.partial) tally[s.date] = (tally[s.date] || 0) + 1; });
  const usual = Object.keys(tally).sort((a, b) => tally[b] - tally[a])[0];
  const dim = id => { const s = ssn(id); return d1 && s && !s.partial && usual && s.date < usual ? ';opacity:.45' : ''; };
  const sessTip = id => { const s = ssn(id); return !s ? '' : s.partial
    ? ` · its ${s.date} session was still trading when prices were fetched (volume ${fmtInt(s.vol_pct)}% of a normal day), so no 1D until it closes`
    : ` · last complete session ${s.date}` + (s.live ? ` (its ${s.live} session was still trading when prices were fetched)` : ''); };
  /* colour saturation span per window, roughly sqrt-of-time from the 1W/1M anchors */
  const span = { '1D': 2.2, '1W': 5, '2W': 7, '3W': 9, '1M': 10, '2M': 15, '3M': 20, '6M': 30, 'YTD': 40, '1Y': 50 }[hz] || 10;
  const bar = Object.keys(H.h).map(k => `<button type="button" class="h2-hz${k === hz ? ' on' : ''}" data-hz="${k}">${k}</button>`).join('');
  const head = `<tr><th class="h2-rh">Sector · cap-weighted ${esc(hz)}</th>` + H.markets.map(id => {
    const m = HOME.mk.get(id);
    return `<th data-tip="${esc((m ? h2CapTip(m) : id) + (d1 ? sessTip(id) : ''))}"${dim(id) ? ` style="${dim(id).slice(1)}"` : ''}>${esc(m ? m.code : id)}</th>`;
  }).join('') + '</tr>';
  const rows = H.sectors.map((s, i) => `<tr><td class="h2-rh">${esc(s)}</td>` + H.markets.map((id, j) => {
    const v = grid[i][j], b = H.breadth50[i][j], n = H.n[i][j], ld = H.leader[i][j];
    const m = HOME.mk.get(id), se = ssn(id);
    if (isNil(v)) return `<td class="h2-cell h2-na" data-tip="${esc(s)} · ${esc(m ? m.name : id)}: ${d1 && se && se.partial ? esc(sessTip(id).slice(3)) : 'fewer than 3 names'}">${d1 && se && se.partial ? '<span class="muted">open</span>' : '·'}</td>`;
    const when = d1 ? `on ${se ? se.date : 'its last session'}` : `over ${hz}`;
    const last = !d1 && g1 && !isNil(g1[i][j]) ? ` · last session ${fmtSignedPct(g1[i][j])}` : '';
    const tip = `${s} · ${m ? m.name : id}: ${fmtSignedPct(v)} ${when} (cap-weighted, ${fmtInt(n)} names)${last} · ${isNil(b) ? '—' : fmtInt(b) + '%'} above the 50-day` + (ld ? ` · 1M leader ${dispSym(ld[0])} ${fmtSignedPct(ld[1])}` : '') + '. Click to open Markets on this sector in this country.';
    return `<td class="h2-cell" style="${h2HeatColor(v, span)}${dim(id)}" data-tip="${esc(tip)}" data-go="rotation" data-params="${esc(JSON.stringify({ sector: m ? m.name : id, gics: s, wl: '', search: '' }))}">${esc(fmtSigned(v, 1))}</td>`;
  }).join('') + '</tr>').join('');
  const mkRow = `<tr class="h2-heat-mk"><td class="h2-rh">Whole market</td>` + H.markets.map(id => {
    const m = HOME.mk.get(id), v = m ? m.r[{ '1D': 'd1', '1W': 'w1', '2W': 'w2', '3W': 'w3', '1M': 'm1', '2M': 'm2', '3M': 'm3', '6M': 'm6', 'YTD': 'ytd', '1Y': 'y1' }[hz]] : null;
    const tip = d1 && m ? `${m.name}, whole market: ${isNil(v) ? 'no 1D' : fmtSignedPct(v)}${sessTip(id)}` : '';
    return `<td class="h2-cell" style="${h2HeatColor(v, span)}${dim(id)}"${tip ? ` data-tip="${esc(tip)}"` : ''} data-go="rotation" data-params="${esc(JSON.stringify({ sector: m ? m.name : id, wl: '', search: '' }))}">${isNil(v) ? (d1 && (ssn(id) || {}).partial ? '<span class="muted">open</span>' : '·') : esc(fmtSigned(v, 1))}</td>`;
  }).join('') + '</tr>';
  return `<section class="h2-sec" id="h2-heat"><div class="h2-sec-h"><h3>Where money is rotating</h3><span class="h2-sub">GICS sector × market · cap-weighted % · as of <b>${esc(h.as_of)}</b>${d1 ? ` · 1D = each market's own last complete session` : ''} · hover a cell for breadth and the leader · click a cell to open Markets on that sector in that country <span class="info" data-tip="Same basis as the Markets sector board: full market cap at the START of the window, cross-listings counted once, a cell needs ≥3 names. The window chips also drive the Rotating card below.">ⓘ</span></span>${bar}</div>` +
    `<div class="h2-scroll"><table class="h2-heat">${head}${rows}${mkRow}</table></div></section>`;
}

/* ---------- shortlists ----------
   REBUILT 2026-09-25 (owner: "too long, too text-heavy"). Three changes:
   1. A country filter sits at the top right of both shortlist sections — chips
      built from the markets that actually have a row today. It sets the same
      HOME.focus a click on a world tile sets, so the two mechanisms agree.
   2. The Gap reversals band is gone: Pre-open Gaps is its own tab, and the
      brief's Stocks card still names the reversal-band symbols.
   3. Rows are widgets, not sentences: market · symbol/name · setup chip · the
      family's own statistic as a bar · two or three key figures · →. The
      why-sentence every row carried is the row's hover tip now, and a band is
      capped with a "+N more →" into its tab. Bands keep their evidence tag; the
      caption that explained the gate is the band's tip, the count stays. */
const H2_EV = { m: '<span class="h2-ev m" data-tip="Measured: an out-of-sample base rate stands behind this family">measured</span>',
                p: '<span class="h2-ev m" data-tip="PROVISIONAL: audited over 134,604 symbol-days, full-coverage re-audit pending">provisional</span>',
                d: '<span class="h2-ev d" data-tip="Descriptive: ranked and useful for finding names, but no forward base rate is attached">descriptive</span>' };
const h2Band = (label, ev, tip, cls, short) =>
  `<tr class="h2-band ${cls || ''}"${tip ? ` data-tip="${esc(tip)}"` : ''}><td colspan="6">${esc(label)} ${ev || ''}${short ? `<small>${short}</small>` : ''}</td></tr>`;
const h2Empty = txt => `<tr><td colspan="6" class="h2-why">${esc(txt)}</td></tr>`;
const h2Chip = (cls, txt, tip) => `<span class="chip ${cls}"${tip ? ` data-tip="${esc(tip)}"` : ''}>${esc(txt)}</span>`;
const h2Fig = (label, val) => (val == null || val === '—' || val === '') ? '' : `<span><small>${esc(label)}</small>${val}</span>`;
const h2More = (n, tab, params) => n > 0
  ? `<tr><td colspan="6" class="h2-more">${h2GoBtn(tab, params || {}, `+${fmtInt(n)} more in ${TABS[tab] ? TABS[tab].title : tab} →`)}</td></tr>` : '';
/* one compact row; `tip` is the reasoning the row used to print */
function h2Row(mkt, sym, name, chip, stat, figs, go, tip) {
  return `<tr${tip ? ` data-tip="${esc(tip)}"` : ''}><td>${h2Mk(mkt)}</td>${hcSymTd(sym, name)}<td>${chip}</td><td class="h2-stat">${stat}</td><td class="h2-figs">${figs || ''}</td><td>${go}</td></tr>`;
}
const h2Focus = rows => HOME.focus ? rows.filter(r => r.market === HOME.focus) : rows;
const h2Earn = r => (!isNil(r.days_to_earnings) && r.days_to_earnings <= 10) ? ` <span class="warn" data-tip="Earnings within ${r.days_to_earnings} sessions">⚠${r.days_to_earnings}d</span>` : '';

/* the country filter: one chip per market with a shortlist row today */
function h2FilterBar(h) {
  const S = h.stocks, O = h.options, present = new Set();
  [S.levels, S.momentum, S.value_ready, S.value_global, S.crash_watch || []].forEach(rows => rows.forEach(r => present.add(r.market)));
  if (O.sell_premium.length || O.long_premium.length || O.board.length || (O.us_picks && O.us_picks.rows.length)) present.add('US');
  if (O.india && (O.india.long_premium.length || O.india.rich.length)) present.add('India');
  if (HOME.focus) present.add(HOME.focus);
  const chips = h.markets.filter(m => present.has(m.id)).map(m =>
    `<button type="button" class="h2-fc${HOME.focus === m.id ? ' on' : ''}" data-focus="${esc(m.id)}" data-tip="${esc(m.name)} only">${esc(m.code)}</button>`).join('');
  return `<div class="h2-filter"><span class="muted" data-tip="Show one market's rows only — the same focus a click on a world tile sets">country</span>` +
    `<button type="button" class="h2-fc${HOME.focus ? '' : ' on'}" data-focus="">All</button>${chips}</div>`;
}

function h2Stocks(h) {
  const S = h.stocks, out = [];
  /* ★ measured */
  const lvAll = h2Focus(S.levels), lv = lvAll.slice(0, 5);
  out.push(h2Band('★ Levels — true tests', H2_EV.m,
    'Tests approached the honest way — a high from below, a low from above — ranked by the modelled chance of a break within 10 sessions. At a LOW a high % is a breakdown warning. The only family that survived out-of-sample re-validation.',
    'gate-measured', `${fmtInt(h.counts.levels_true_tests)} live`));
  out.push(lv.length ? lv.map(r => h2Row(r.market, r.symbol, r.name,
    h2Chip(r.dir === 'up' ? 'chip-green' : 'chip-red', `${r.dir === 'up' ? '▲' : '▼'} ${r.level_label}`),
    h2Bar(r.strength, 100, fmtPct(r.strength), r.dir === 'down' ? 'hc-bear' : ''),
    h2Fig('up10', fmtPct(r.up10)) + h2Fig('away', isNil(r.dist_atr) ? null : `${fmtNum(r.dist_atr, 1)} ATR`) + h2Earn(r),
    h2GoBtn('highlow', { search: H2_SYM(r.symbol), wl: '', sector: '' }), r.why)).join('') + h2More(lvAll.length - lv.length, 'highlow')
    : h2Empty(HOME.focus ? 'No true test in this market today.' : 'No true test today.'));
  /* ◆ momentum sleeve */
  const mm = h2Focus(S.momentum);
  out.push(h2Band('◆ Daily Picks — momentum sleeve', H2_EV.m,
    '25% of capital · the latest two pick dates · a measured tail-frequency finder: take the whole list, hold 10 sessions, never cut winners early.',
    'gate-scan', `${fmtInt(mm.length)} · ${esc(S.picks_latest || '—')}`));
  out.push(mm.length ? mm.map(r => h2Row(r.market, r.symbol, r.name,
    h2Chip(r.track === 'momentum' ? 'chip-blue' : 'chip-amber', r.track_label || r.track) + (r.is_new ? ' ' + h2Chip('chip-green', 'new') : '') + (r.verdict === 'working' ? ' ' + h2Chip('chip-green', 'working') : ''),
    isNil(r.up10) ? '<span class="muted">—</span>' : h2Bar(r.up10, 100, fmtPct(r.up10)),
    h2Fig('stop', isNil(r.stop_pct) ? null : fmtPct(r.stop_pct)) + h2Fig('now', isNil(r.ret_now) ? null : h2Pct(r.ret_now)) + h2Fig('RS 3m', isNil(r.rs_3m) ? null : fmtInt(r.rs_3m)) + h2Earn(r),
    h2GoBtn('picks', { search: H2_SYM(r.symbol) }), `${r.track_label || ''}: ${r.why}`)).join('')
    : h2Empty('No pick in the latest two dates for this market.'));
  /* ◇ value sleeve */
  const vrAll = h2Focus(S.value_ready), vr = vrAll.slice(0, 5), seen = new Set(vr.map(r => r.symbol));
  const vgAll = h2Focus(S.value_global).filter(r => !seen.has(r.symbol)), vg = vgAll.slice(0, 5);
  const vrow = r => h2Row(r.market, r.symbol, r.name,
    h2Chip(r.vdict === 'priced_low' ? 'chip-green' : r.vdict === 'demanding' || r.vdict === 'terminal_bet' ? 'chip-red' : 'chip-amber', r.vdict_label,
      'Capital verdict: priced low = perpetuity growth at or below the market ceiling, cash-backed earnings, ROIC above WACC') + (r.lowconf ? ' ' + h2Chip('chip-grey', 'low conf') : ''),
    `${hcDivBar(isNil(r.hurdle) ? null : -r.hurdle, 40)}<b>${isNil(r.hurdle) ? '—' : esc(fmtSigned(r.hurdle, 0)) + 'pp'}</b> <span class="muted">hurdle</span>`,
    h2Fig('ROIC−WACC', isNil(r.roic_spread) ? null : h2Sgn(r.roic_spread, 0, 'pp')) + h2Fig('FCF', isNil(r.fcf_yield) ? null : fmtPct(r.fcf_yield)) + h2Fig('1M', isNil(r.r_1m) ? null : h2Pct(r.r_1m)),
    h2GoBtn('rotation', { search: H2_SYM(r.symbol), wl: '', sector: '' }), r.why);
  out.push(h2Band('◇ Value — buy-ready', H2_EV.d,
    '70% of capital · WL_15 names ranked by verdict then hurdle (required growth minus delivered; negative = the price already accepts a slowdown, green bar = undemanding). Valuation is unvalidated against forward returns.',
    'gate-rules', `${fmtInt(h.counts.value_ready)} names`));
  out.push(vr.length ? vr.map(vrow).join('') + h2More(vrAll.length - vr.length, 'rotation') : h2Empty('No buy-ready name in this market.'));
  out.push(h2Band('◇ Value candidates — all markets', H2_EV.d,
    'Priced-low verdict, ROIC−WACC ≥ +5pp, hurdle ≤ −5pp, ≥$50M/day, at most 3 per market.',
    'gate-rules', `${fmtInt(h.counts.value_candidates)} qualify`));
  out.push(vg.length ? vg.map(vrow).join('') + h2More(vgAll.length - vg.length, 'rotation') : h2Empty('No candidate in this market.'));
  const cwAll = (HOME.focus && HOME.focus !== 'US') ? [] : (S.crash_watch || []), cw = cwAll.slice(0, 4);
  if (cw.length) {
    out.push(h2Band('◇ Crash list — biggest one-month falls', H2_EV.d,
      'WL_16: names to buy lower, ranked by 1M return; the verdict and hurdle say whether the fall has made the price undemanding.',
      'gate-rules', `${fmtInt(cwAll.length)} names`));
    out.push(cw.map(r => h2Row('US', r.symbol, r.name, h2Chip(r.vdict === 'priced_low' ? 'chip-green' : 'chip-grey', r.vdict_label),
      h2Bar(r.r_1m, 30, fmtSignedPct(r.r_1m), 'hc-bear'),
      h2Fig('off high', isNil(r.from_52w_high) ? null : h2Pct(r.from_52w_high)) + h2Fig('hurdle', isNil(r.hurdle) ? null : esc(fmtSigned(r.hurdle, 0)) + 'pp') + h2Fig('200d', r.above200 ? 'above' : 'below'),
      h2GoBtn('rotation', { search: H2_SYM(r.symbol), wl: '', sector: '' }),
      `${r.above200 ? 'Still above' : 'Below'} the 200-DMA · hurdle ${fmtSigned(r.hurdle, 0)}pp · ROIC−WACC ${fmtSigned(r.roic_spread, 0)}pp`)).join('') + h2More(cwAll.length - cw.length, 'rotation'));
  }
  return `<section class="h2-sec" id="h2-stocks"><div class="h2-sec-h"><h3>Stocks — today's shortlist</h3><span class="h2-sub">by evidence, ranked within each family on its own statistic ` +
    `<span class="info" data-tip="Never blended: the platform measured a cross-family score and it did worse (49.1 vs 54.0 up10). ★ paper-trades a name · → opens its tab with the row applied · hover a row for the reasoning.">ⓘ</span></span>${h2FilterBar(h)}</div>` +
    `<div class="h2-scroll"><table class="h2-t">${out.join('')}</table></div></section>`;
}

function h2Options(h) {
  const O = h.options, out = [];
  const usOnly = HOME.focus && HOME.focus !== 'US' && HOME.focus !== 'India';
  const showUS = !HOME.focus || HOME.focus === 'US', showIN = !HOME.focus || HOME.focus === 'India';
  if (showUS) {
    const sp = O.sell_premium.slice(0, 5), lp = O.long_premium.slice(0, 4);
    out.push(h2Band('★ Vol-regime cells — US', H2_EV.p,
      `Sell premium = VRP>8 and realised in its top 40%; long premium = straddle edge>1.05 and VRP<2. Audited over ${fmtInt((O.audit || {}).n_symbol_days)} symbol-days — a starting point, not a trade.`,
      'gate-measured', `${fmtInt(h.counts.sell_premium)} sell · ${fmtInt(h.counts.long_premium)} long`));
    out.push(sp.map(r => h2Row('US', r.symbol, r.name, h2Chip('chip-red', 'sell premium', 'Rich vol: IV well above realised and realised in its upper range'),
      h2Bar(r.vrp, 40, 'VRP ' + fmtSigned(r.vrp, 1)),
      h2Fig('IV30', fmtPct(r.iv30)) + h2Fig('RV20', fmtPct(r.rv20)) + h2Fig('IV rank', isNil(r.iv_rank) ? null : fmtInt(r.iv_rank)) + h2Earn(r),
      h2GoBtn('options', { search: r.symbol, wl: '', sector: '' }), r.why)).join(''));
    out.push(lp.map(r => h2Row('US', r.symbol, r.name, h2Chip('chip-green', 'long premium', 'Cheap vol: the name has historically moved more than its options price in'),
      h2Bar(r.straddle_edge, 4, 'edge ' + fmtNum(r.straddle_edge, 2)),
      h2Fig('moved', fmtPct(r.emp_move)) + h2Fig('priced', fmtPct(r.exp_move)) + h2Fig('VRP', isNil(r.vrp) ? null : fmtSigned(r.vrp, 1)) + h2Earn(r),
      h2GoBtn('options', { search: r.symbol, wl: '', sector: '' }), r.why)).join('') +
      h2More((O.sell_premium.length - sp.length) + (O.long_premium.length - lp.length), 'options'));
    const up = O.us_picks;
    out.push(h2Band('◆ Options Picks — structures', H2_EV.m, 'One structure per name, priced off the live chain; the scoreboard grades every past structure at expiry.',
      'gate-scan', `${esc(up.as_of || '—')} · ${up.scoreboard ? `${fmtInt(up.scoreboard.n)} graded · ${fmtPct(up.scoreboard.hit_rate)} hit` : 'n=0'}`));
    out.push(up.rows.length ? up.rows.map(r => h2Row('US', r.symbol, r.name,
      h2Chip(r.direction === 'bull' ? 'chip-green' : r.direction === 'bear' ? 'chip-red' : 'chip-blue', prettyTag(r.strategy)) +
        (r.verdict && r.verdict !== 'too_early' ? ' ' + h2Chip(r.verdict === 'working' ? 'chip-green' : 'chip-red', r.verdict) : ''),
      `<b>${isNil(r.rr) ? '∞' : fmtNum(r.rr, 2)}</b> <span class="muted">R:R</span>`,
      h2Fig('legs', esc(r.legs || '')) + h2Fig('exp', isNil(r.days_to_exp) ? null : `${fmtInt(r.days_to_exp)}d`) + h2Fig(r.debit_credit || 'net', h2Money(Math.abs(r.net || 0) * 100)) +
        (r.n_caveats ? ` <span class="warn" data-tip="${esc((r.caveats || []).join(' · '))}">${r.n_caveats} caveat${r.n_caveats > 1 ? 's' : ''}</span>` : ''),
      h2GoBtn('opicks', { search: r.symbol }), r.why)).join('') : h2Empty('No structure from the latest run.'));
    const bd = O.board.slice(0, 5);
    out.push(h2Band('◆ Strategy Board — top measured edges', H2_EV.m,
      'P(emp) − P(model): how often the structure finished profitable on the name\'s own realised returns minus what its IV implies · best row per name · tradeable rows only.',
      'gate-scan', `${fmtInt(h.counts.board_edges)} edges ≥1pp`));
    out.push(bd.map(r => h2Row('US', r.symbol, r.name,
      h2Chip(r.direction === 'bullish' ? 'chip-green' : r.direction === 'bearish' ? 'chip-red' : 'chip-blue', prettyTag(r.structure)),
      h2Bar(r.edge_pp, 10, fmtSigned(r.edge_pp, 1) + 'pp'),
      h2Fig('P', `${fmtInt(r.p_emp)}% vs ${fmtInt(r.p_model)}%`) + h2Fig('exp', `${fmtInt(r.dte)}d · ${esc(r.theta_sign === 'positive' ? 'paid' : 'rent')}`) + h2Fig('EV/lot', isNil(r.ev_lot) ? null : h2Money(r.ev_lot)),
      h2GoBtn('optstrat', { search: r.symbol }), r.why)).join('') + h2More(O.board.length - bd.length, 'optstrat'));
  }
  if (showIN) {
    const I = O.india;
    const idx = I.index.map(r => `${r.symbol} IV30 ${fmtPct(r.iv30)} vs RV ${fmtPct(r.rv20)} · VRP ${fmtSigned(r.vrp, 1)} · edge ${fmtNum(r.straddle_edge, 2)}`).join(' · ');
    out.push(h2Band('◇ India — TradingView chains', H2_EV.d,
      `Long-premium names (straddle edge above 1: the name moves more than its options price in) and rich-vol names (IV far above realised). India has no audited premium-selling cell yet. Index: ${idx}.`,
      'gate-rules', `${esc(I.as_of || '')} · ${I.index.map(r => `${esc(r.symbol)} IV ${fmtPct(r.iv30)}`).join(' · ')}`));
    out.push(I.long_premium.slice(0, 4).map(r => h2Row('India', r.symbol, r.name, h2Chip('chip-green', 'long premium'),
      h2Bar(r.straddle_edge, 4, 'edge ' + fmtNum(r.straddle_edge, 2)),
      h2Fig('IV30', fmtPct(r.iv30)) + h2Fig('VRP', isNil(r.vrp) ? null : fmtSigned(r.vrp, 1)) + h2Earn(r),
      h2GoBtn('options', { search: H2_SYM(r.symbol), wl: '', sector: '' }), r.why)).join(''));
    out.push(I.rich.slice(0, 3).map(r => h2Row('India', r.symbol, r.name, h2Chip('chip-amber', 'rich vol'),
      h2Bar(r.vrp, 20, 'VRP ' + fmtSigned(r.vrp, 1)),
      h2Fig('IV30', fmtPct(r.iv30)) + h2Fig('RV20', fmtPct(r.rv20)) + h2Earn(r),
      h2GoBtn('options', { search: H2_SYM(r.symbol), wl: '', sector: '' }), r.why)).join(''));
  }
  if (usOnly) out.push(h2Empty(`No options data for ${HOME.mk.get(HOME.focus).name}: chains are held for the US (IBKR) and India (TradingView) only.`));
  return `<section class="h2-sec" id="h2-options"><div class="h2-sec-h"><h3>Options — today's shortlist</h3><span class="h2-sub">5% of capital · measured on the name's own history vs what the price implies ` +
    `<span class="info" data-tip="Every probability is a base rate on the name's own realised returns, set against what the option price implies. Hover a row for the reasoning.">ⓘ</span></span>${h2FilterBar(h)}</div>` +
    `<div class="h2-scroll"><table class="h2-t">${out.join('')}</table></div></section>`;
}

/* ---------- track record ---------- */
function h2Track(h) {
  const T = h.track || {};
  const hbar = (lab, sb, key) => {
    if (!sb || !sb.n) return `<div class="h2-bar"><span>${lab}</span><i></i><span class="muted">—</span></div>`;
    const v = sb[key];
    return `<div class="h2-bar" data-tip="${esc(lab)}: ${fmtInt(sb.n)} scored · hit ${fmtPct(sb.hit_rate)} · median ${fmtSignedPct(sb.median)} · median alpha vs SPY ${isNil(sb.median_alpha) ? '—' : fmtSigned(sb.median_alpha, 2) + 'pp'} · best ${fmtSignedPct(sb.best)} · worst ${fmtSignedPct(sb.worst)}"><span>${lab}</span><i><b style="width:${Math.max(0, Math.min(100, v || 0))}%"></b></i><span>${fmtPct(v)}</span></div>`;
  };
  const tile = (title, n, bars, verdict, go) => `<div class="h2-tk"><h4>${title} ${go}</h4><div class="h2-tk-n">${n}</div><div class="h2-bars">${bars}</div><div class="h2-verdict">${verdict}</div></div>`;
  const P = T.picks, OP = T.options_picks, PA = T.paper, IB = T.ibd;
  const out = [];
  if (P) out.push(tile('Daily Picks', `${fmtInt(P.n_picks)} picks · share up after N weeks (dashed line = coin flip)`,
    ['w1', 'w2', 'w3', 'w4'].map((k, i) => hbar(`W${i + 1}`, P[k], 'hit_rate')).join(''),
    `Median alpha vs SPY: W2 ${isNil((P.w2 || {}).median_alpha) ? '—' : fmtSigned(P.w2.median_alpha, 1) + 'pp'}, W3 ${isNil((P.w3 || {}).median_alpha) ? '—' : fmtSigned(P.w3.median_alpha, 1) + 'pp'} · ${fmtInt((P.verdicts || {}).working)} working / ${fmtInt((P.verdicts || {}).failed)} failed / ${fmtInt((P.verdicts || {}).too_early)} too early. A tail-frequency finder: the mean is positive, the median is not — take the whole list.`,
    h2GoBtn('picks', {}, 'open')));
  if (OP) out.push(tile('Options Picks', `${fmtInt(OP.n)} graded of ${fmtInt(OP.n_total)} structures`,
    hbar('hit', OP, 'hit_rate') + Object.entries(OP.by_strategy || {}).map(([k, v]) => `<div class="h2-bar"><span title="${esc(prettyTag(k))}">${esc(prettyTag(k).slice(0, 4))}</span><i><b style="width:${Math.max(0, Math.min(100, v.hit || 0))}%"></b></i><span>${fmtInt(v.n)} · ${fmtPct(v.hit)}</span></div>`).join(''),
    `Median P&amp;L ${h2Money(OP.median_pnl)} per structure (${fmtPct(OP.median_pct_of_risk)} of risk) · best ${h2Money(OP.best)} · worst ${h2Money(OP.worst)}. Too few graded to mean anything yet — the ledger only started filling on 2026-08-14.`,
    h2GoBtn('opicks', {}, 'open')));
  if (PA && PA.n_trades) out.push(tile('Paper book (yours)', `${fmtInt(PA.n_trades)} simulated entries`,
    hbar('W1', PA.w1, 'hit_rate') + hbar('W2', PA.w2, 'hit_rate') + hbar('now', PA.now, 'hit_rate'),
    `Now: median ${fmtSignedPct((PA.now || {}).median)}, median alpha ${isNil((PA.now || {}).median_alpha) ? '—' : fmtSigned(PA.now.median_alpha, 1) + 'pp'} · ${fmtInt((PA.verdicts || {}).working)} working / ${fmtInt((PA.verdicts || {}).failed)} failed. Local only — the public build ships this empty.`,
    h2GoBtn('paper', {}, 'open')));
  if (IB) out.push(tile('IBD calls (external)', `${fmtInt(IB.n_calls)} newsletter calls scored forward`,
    ['w1', 'w2', 'w3', 'w4'].map((k, i) => hbar(`W${i + 1}`, IB[k], 'hit_rate')).join(''),
    `Median alpha vs SPY at W4 ${isNil((IB.w4 || {}).median_alpha) ? '—' : fmtSigned(IB.w4.median_alpha, 1) + 'pp'} · someone else's published calls, scored from the first price a reader could act on.`,
    h2GoBtn('ibd_summary', {}, 'open')));
  return `<section class="h2-sec" id="h2-track"><div class="h2-sec-h"><h3>Track record — how much to trust the shortlist</h3><span class="h2-sub">every call the platform (or you) made, scored forward on the tape · no survivorship: superseded and failed calls stay in the count</span></div><div class="h2-track">${out.join('')}</div></section>`;
}

/* ---------- guide: what it is, how to navigate, what's new, a five-minute routine ----------
   REBUILT 2026-10-02 (owner: the panel was an old guide and too text-heavy). Cards and
   chips instead of paragraphs. The funnel follows the CURRENT nav (①–⑦ + ★, reordered
   2026-09-03), each step carrying its faces as one-click chips; "New since September"
   lists what shipped. When a feature lands, add ONE entry to H2_NEW (newest first):
     { d: 'YYYY-MM-DD', t: title, w: where it lives, s: one sentence, chips: [..],
       go: { tab, params } | hash: '#route' | cv: 'SYM[&sec=..]' | act: 'skins' }
   — the entry's "Open →" button follows that target. Counts are live from home.json. */
const H2_EVLAB = { m: 'measured', d: 'descriptive', c: 'context', u: 'candidate' };
const H2_FUNNEL = [
  /* Macro routes by hash: 'msectors' is a nav alias, not a TABS key, and #macro/<face>
     lands on the face's first page (the Summary) rather than wherever it was left. */
  { n: '①', to: { hash: '#macro' }, title: 'Macro', ev: 'c', count: h => `${h.counts.markets} markets`,
    q: 'Risk-on or off? Which market is strong or cheap, and what currencies, commodities and crypto mean for the equities you hold.',
    faces: [['▦ Market × sector', { hash: '#macro' }], ['🌐 Countries', { hash: '#macro/countries' }], ['🏦 Bonds', { hash: '#macro/bonds' }],
      ['📊 Risk gauges', { hash: '#macro/gauges' }], ['💱 FX', { hash: '#macro/fx' }], ['🛢 Commodities', { hash: '#macro/commodities' }], ['₿ Crypto', { hash: '#macro/crypto' }]] },
  { n: '②', tab: 'rotation', title: 'Markets', ev: 'd', count: h => `${fmtInt(h.counts.symbols)} names`,
    q: 'Where is money rotating, and does a business earn its cost of capital at this price? Click any ticker for its Competitor Analysis.',
    faces: [['Performance'], ['Fundamentals'], ['◆ Capital'], ['◇ Valuation Models']] },
  { n: '③', tab: 'highlow', title: 'Levels', ev: 'm', count: h => `${fmtInt(h.counts.levels_true_tests)} true tests`,
    q: 'Which prior highs and lows are being tested honestly? The one edge that survived the out-of-sample re-test.',
    faces: [['100d · 250d · all-time']] },
  { n: '④', tab: 'gap', title: 'Pre-open Gaps', ev: 'u', count: h => `${fmtInt(h.counts.gap_reversal)} reversals · ${fmtInt(h.counts.gap_all)} gaps`,
    q: 'Who gapped away from the prior close? A 3–8% gap down in an intact trend is the strongest unvalidated candidate (n=8,642).',
    faces: [['reversal band'], ['read before the open']] },
  { n: '⑤', tab: 'ma', title: 'Technicals', ev: 'd', count: h => `${fmtInt(h.counts.ma_tests)} MA tests · ${fmtInt(h.counts.swing)} setups`,
    q: 'Trend, swing score, candles, patterns, volume climax — all re-tested out of sample, none with a measured edge. Sizing and timing only.',
    faces: [['Moving Averages', { go: 'ma' }], ['Swing', { go: 'swing' }], ['Candles', { go: 'candles' }], ['Patterns', { go: 'chartpat' }], ['Volume Climax', { go: 'volume' }]] },
  { n: '⑥', tab: 'options', title: 'Options', ev: 'm', count: h => `${fmtInt(h.counts.chains)} US chains · ${fmtInt(h.counts.india_chains)} India`,
    q: 'Is vol cheap or rich against what the name actually delivers, and which structure has measured edge?',
    faces: [['Scanner', { go: 'options' }], ['Strategy Board', { go: 'optstrat' }], ['Open Interest', { go: 'oi' }]] },
  { n: '⑦', tab: 'mrm', title: 'Model Hub', ev: 'c', count: h => `${fmtInt(h.counts.models)} models`,
    q: 'Every model on the platform: how it was built, validated, how often it runs, and how its outputs did.',
    faces: [['Outputs', { hash: '#mrm/outputs' }], ['Models', { hash: '#mrm/models' }], ['Tools', { hash: '#mrm/tools' }], ['Compare', { hash: '#mrm/compare' }], ['Policy', { hash: '#mrm/policy' }]] },
  { n: '★', tab: 'paper', title: 'Tracked', ev: 'm', count: h => `${fmtInt(h.counts.picks_total)} picks scored`,
    q: 'Your paper book, the models’ picks and IBD’s calls on one scorecard, scored forward W1–W4 against SPY.',
    faces: [['Paper Trades', { go: 'paper' }], ['Model Picks', { go: 'picks' }], ['IBD Calls', { go: 'ibd_summary' }]] },
];
const H2_NEW = [
  { d: '2026-09-30', t: 'Model Hub v6', w: 'Model Hub',
    s: 'Summary first: an Outputs board with pins, run cadence and \u201cN new since the last list\u201d, slim Models and Tools tables, a one-page Policy.',
    chips: ['Outputs', 'pins ★', 'cadence'], hash: '#mrm/outputs' },
  { d: '2026-09-30', t: 'Macro insights', w: 'Macro faces',
    s: 'FX, Risk gauges, Commodities and Crypto open on a Summary — verdict, key findings, what it means for your equities — then board, stocks and Evidence pages.',
    chips: ['Summary → board → stocks → Evidence'], hash: '#macro/fx' },
  { d: '2026-09-26', t: 'Competitor Analysis', w: 'any ticker',
    s: 'One company against its 20 nearest peers: peer medians and its rank on every Markets face, linked small multiples, a head-to-head heat grid, 12 quarters of financials with guidance vs the Street, bonds and rating history.',
    chips: ['Overview', 'Financials', 'Charts', 'Peers', 'Bonds'], cv: 'NVDA' },
  { d: '2026-09-24', t: '22 markets', w: 'Macro · Markets',
    s: 'Australia and China A joined: 22 markets and 91.9% of world market cap on one surface, each with its own discount rate.',
    chips: ['Australia', 'China A'], go: { tab: 'countries', params: {} } },
  { d: '2026-09-03', t: 'Funnel reordered', w: 'nav bar',
    s: 'Levels promoted to ③ as the one confirmed edge, Pre-open Gaps given a step, the four no-edge scanners folded into ⑤ Technicals, Macro merged into one tab, Home rebuilt verdict-first.',
    chips: ['③ Levels', '④ Gaps', '⑤ Technicals'] },
];
const H2_ROUTINE = [
  ['Read the tape', '30 seconds: regime, gauges, world board, heat. Risk-off re-prices everything below it.'],
  ['Pick the sleeve', 'Value 70% · momentum swing 25% · options 5% — the shortlists above are already split that way.'],
  ['Open the row', '<span class="h2-key">→</span> opens the tab with the row applied; <span class="h2-key">ⓘ</span> explains every column; any ticker opens its Competitor Analysis.'],
  ['Act on paper first', '<span class="h2-key">★</span> enters a simulated long, <span class="h2-key">＋</span> shortlists across faces, <span class="h2-key">◷</span> parks a name at a lower price. Scored nightly.'],
  ['Weekly: check the record', 'The track-record tiles and the Model Hub Outputs board say whether the shortlist deserves your trust this month.'],
];
/* the attribute(s) that make a button follow one of the four target kinds above */
function h2Target(t) {
  if (!t) return '';
  if (t.go) return `data-go="${esc(t.go.tab || t.go)}" data-params="${esc(JSON.stringify((t.go && t.go.params) || {}))}"`;
  if (t.hash) return `data-h2hash="${esc(t.hash)}"`;
  if (t.cv) return `data-h2cv="${esc(t.cv)}"`;
  if (t.act) return `data-h2act="${esc(t.act)}"`;
  return '';
}
/* a route the page already resolves: #macro/<face>[/<page>], #mrm/<view>; the same hash re-fires */
function h2Route(hash) {
  if (location.hash === hash) { try { window.dispatchEvent(new HashChangeEvent('hashchange')); } catch (e) { location.hash = ''; location.hash = hash; } }
  else location.hash = hash;
}
/* Competitor Analysis for a symbol, optionally landing on a sub-tab ("AAPL&sec=financials") */
function h2OpenCompany(spec) {
  const m = /^([^&]+)(?:&sec=([a-z]+))?/.exec(String(spec || ''));
  if (!m) return;
  if (typeof cvGo === 'function' && typeof CV !== 'undefined') { CV.sec = m[2] || 'overview'; cvGo(m[1]); }
  else h2Go('rotation', { search: m[1] });
}
function h2Act(act) {
  if (act === 'skins') { const b = document.getElementById('skin-btn'); if (b) b.click(); else console.info('skins: the header button is not on this build'); }
}
function h2Guide(h) {
  if (state.guideHidden) {
    return `<div class="guide-panel collapsed"><button class="guide-toggle" data-guide="show">▸ What this cockpit is, how to navigate it, and what’s new</button></div>`;
  }
  const C = h.counts || {};
  const chip = (t, tip) => `<span${tip ? ` data-tip="${esc(tip)}"` : ''}>${t}</span>`;
  const pillar = (ico, title, line, proofs) => `<div class="h2-pillar"><div class="h2-pillar-h"><span class="h2-ico">${ico}</span>${title}</div><p>${line}</p><div class="h2-proof">${proofs.join('')}</div></div>`;
  const pillars = `<div class="h2-pillars">` +
    pillar('⚖', 'Measured, never textbook',
      'Every probability is a base rate measured on this tape. Families with no edge say so in the UI — no commercial terminal labels its own signals that way.',
      [chip('<b>0/36</b> chart patterns', 'edge-lab re-test 2000→2026: no chart pattern beat buy-and-hold'),
       chip('<b>0/15</b> candles', 'edge-lab re-test: no candlestick pattern carries a measured edge'),
       chip('DCF <b>0/624</b> cells', 'implied growth vs forward returns: not one market × sector cell was significant — the valuation columns are labelled descriptive'),
       chip('gap band <b>n=8,642</b>', 'gap down 3–8% in a name above its 200-DMA: +1.14pp of 10-session alpha, one grid search, no holdout yet'),
       chip('<b>134,604</b> vol symbol-days', 'the options cells: every probability is the name’s own realised history vs what the price implies')]) +
    pillar('🌐', `${esc(String(C.markets || 22))} markets, one surface, $0 marginal`,
      `${fmtInt(C.symbols)} names — stocks, options, valuation, bonds and macro — on subscriptions already held. Reproducing it commercially takes four logins and still lacks the valuation axis.`,
      [chip('TradingView + IBKR', 'the only market-data sources; nothing usage-billed'),
       chip('US · India · Japan · Korea · HK · Taiwan · China A'),
       chip('Singapore · Australia · Canada · 12 European'),
       chip('⇄ Cockpit · Bonds &amp; Credit · Nation Tracker', 'three dashboards, one site family — the ⇄ switcher is in the header')]) +
    pillar('🛠', 'You own the pipeline',
      'Nightly engines rebuild every file, every call is scored forward, every model has a card. Nothing is a black box, so the honest answer “no edge” is allowed to win.',
      [chip('nightly rebuild'), chip('scored forward W1–W4'), chip(`<b>${fmtInt(C.models)}</b> model cards`)]) +
    `</div>`;
  const face = ([lab, t]) => t ? `<button type="button" class="h2-face" ${h2Target(t)}>${lab}</button>` : `<span class="h2-face">${lab}</span>`;
  const steps = H2_FUNNEL.map(s => `<div class="h2-step"><button type="button" class="h2-step-main" ${h2Target(s.to || { go: s.tab })} data-tip="Open ${esc(s.title)}">` +
    `<span class="h2-step-h"><span class="h2-step-n">${s.n}</span>${esc(s.title)}<span class="h2-ev ${s.ev}">${H2_EVLAB[s.ev]}</span></span><span class="h2-step-q">${esc(s.q)}</span></button>` +
    `<div class="h2-step-f"><span class="h2-faces">${s.faces.map(face).join('')}</span><span class="muted h2-step-c">${esc(s.count(h))}</span></div></div>`).join('');
  const asOf = h.as_of || new Date().toISOString().slice(0, 10);
  const fresh = d => (Date.parse(asOf) - Date.parse(d)) / 864e5 <= 10;
  const nFresh = H2_NEW.filter(n => fresh(n.d)).length;
  const SHOW = 8;
  const list = HOME.newAll ? H2_NEW : H2_NEW.slice(0, SHOW);
  const cards = list.map(n => {
    const tgt = h2Target(n);
    return `<div class="h2-newc${fresh(n.d) ? ' fresh' : ''}"><div class="h2-newc-h">${fresh(n.d) ? '<i class="h2-dot" data-tip="shipped in the last ten sessions"></i>' : ''}${esc(n.t)}<span class="h2-date">${esc(n.d)}</span></div>` +
      `<p>${n.s}</p><div class="h2-newc-f"><span class="h2-where">${esc(n.w)}</span>${(n.chips || []).map(c => `<span class="h2-face">${esc(c)}</span>`).join('')}` +
      (tgt ? `<button type="button" class="h2-go" ${tgt} data-tip="Open ${esc(n.t)}">Open →</button>` : '') + `</div></div>`;
  }).join('');
  const more = H2_NEW.length > SHOW ? `<button type="button" class="h2-hz" data-h2new="${HOME.newAll ? '0' : '1'}">${HOME.newAll ? 'fewer' : `+${H2_NEW.length - SHOW} older`}</button>` : '';
  const routine = H2_ROUTINE.map(([t, s], i) => `<div class="h2-rt"><span class="h2-rt-n">${i + 1}</span><div><b>${t}</b><small>${s}</small></div></div>`).join('');
  return `<section class="h2-sec guide-panel" id="h2-guide"><div class="h2-sec-h"><h3>What this cockpit is</h3><span class="h2-sub">a top-down swing, value and options research platform — read the market, find where money is rotating, time the entry, then hold yourself to the score</span>` +
    `<button class="guide-toggle" data-guide="hide" title="Fold this away (remembered)">Hide ✕</button></div>${pillars}` +
    `<div class="h2-gsub"><h4>How to navigate</h4><span>the numbered tabs are a funnel, left to right · the tag says how much evidence stands behind each step · a chip opens that face</span></div><div class="h2-funnel">${steps}</div>` +
    `<div class="h2-gsub"><h4>New since September</h4><span>${nFresh ? `<b>${nFresh} new</b> in the last ten sessions · ` : ''}what shipped, newest first</span>${more}</div><div class="h2-new">${cards}</div>` +
    `<div class="h2-gsub"><h4>A five-minute routine</h4><span>the same five moves every session</span></div><div class="h2-routine">${routine}</div></section>`;
}

/* ---------- the previous Home's nine cards, lazy ---------- */
function h2Legacy() {
  const body = HOME.legacyOpen ? `<div class="h2-legacy-body">${homeSections()}</div>` : '';
  return `<details class="h2-legacy"${HOME.legacyOpen ? ' open' : ''}><summary class="h2-legacy-s">Scanner cards — the previous Home (nine per-family cards, ~59MB of envelopes; loads on open)</summary>${body}</details>`;
}

/* ---------- render + events ---------- */
function renderHome2() {
  $('controls').style.display = 'none';
  $('custom-top').innerHTML = '';
  $('qchips').innerHTML = '';
  $('playbook').style.display = 'none';
  $('metric-guide').style.display = 'none';
  $('chart-panel').style.display = 'none';
  $('table-wrap').style.display = '';
  homeBind();
  if (HOME.data === undefined) {
    homeLoad().then(() => { if (state.tab === 'home') render(); });
    $('table-wrap').innerHTML = `<div class="h2"><div class="h2-brief"><span class="muted">Loading today’s brief…</span></div></div>`;
    return;
  }
  if (HOME.data === 'error') return null;            // caller falls back to the legacy page
  const h = HOME.data;
  HOME.mk = new Map(h.markets.map(m => [m.id, m]));
  if (HOME.focus && !HOME.mk.has(HOME.focus)) HOME.focus = null;
  /* ORDER (owner, 2026-09-24/25): the guide first — what the cockpit is, for a
     first-time reader; its Hide ✕ is remembered, so a daily reader's page opens on
     the heat map, the read Home exists for. Then the hero (date, regime, gauges,
     freshness), the brief cards, the world board, the two shortlists, the record. */
  $('table-wrap').innerHTML = `<div class="h2">` + h2Guide(h) + h2Heat(h) + h2Hero(h) + h2Backdrop(h) + h2Brief(h) + h2World(h) +
    `<div class="h2-two">${h2Stocks(h)}${h2Options(h)}</div>` + h2Track(h) + h2Legacy() + `</div>`;
  drawCellSparks($('table-wrap'));
  sizeTable();
  return true;
}

function homeBind() {
  if (HOME.bound) return;
  HOME.bound = true;
  $('table-wrap').addEventListener('change', e => {
    if (state.tab !== 'home' || !e.target.classList.contains('h2-lens-more')) return;
    HOME.focus = e.target.value || null;
    render();
  });
  $('table-wrap').addEventListener('click', e => {
    if (state.tab !== 'home') return;
    /* guide (2026-10-02): routes, Competitor Analysis, header actions, the what's-new fold */
    const hh = e.target.closest('[data-h2hash]');
    if (hh) { e.preventDefault(); e.stopPropagation(); h2Route(hh.dataset.h2hash); return; }
    const cvb = e.target.closest('[data-h2cv]');
    if (cvb) { e.preventDefault(); e.stopPropagation(); h2OpenCompany(cvb.dataset.h2cv); return; }
    const ab = e.target.closest('[data-h2act]');
    if (ab) { e.preventDefault(); e.stopPropagation(); h2Act(ab.dataset.h2act); return; }
    const nb = e.target.closest('[data-h2new]');
    if (nb) { HOME.newAll = nb.dataset.h2new === '1'; render(); return; }
    const go = e.target.closest('[data-go]');
    if (go) {
      e.preventDefault(); e.stopPropagation();
      let p = {};
      try { p = JSON.parse(go.dataset.params || '{}'); } catch (x) { /* ignore */ }
      h2Go(go.dataset.go, p);
      return;
    }
    const jump = e.target.closest('[data-jump]');
    if (jump) { const el = document.getElementById(jump.dataset.jump); if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' }); return; }
    const le = e.target.closest('[data-lens-edit]');
    if (le) { HOME.lensEdit = !HOME.lensEdit; render(); return; }
    const lp = e.target.closest('[data-lens-pin]');
    if (lp) { h2LensPin(lp.dataset.lensPin, lp.dataset.on === '1'); render(); return; }
    if (e.target.closest('[data-lens-reset]')) { h2LensReset(); render(); return; }
    const fc = e.target.closest('[data-focus]');
    if (fc) { HOME.focus = fc.dataset.focus || null; render(); return; }
    const hz = e.target.closest('[data-hz]');
    if (hz) { HOME.hz = hz.dataset.hz; render(); return; }
    const so = e.target.closest('[data-sort]');
    if (so) { HOME.sort = so.dataset.sort; render(); return; }
    if (e.target.closest('.h2-clear')) { HOME.focus = null; render(); return; }
    const sum = e.target.closest('.h2-legacy-s');
    if (sum) { e.preventDefault(); HOME.legacyOpen = !HOME.legacyOpen; if (HOME.legacyOpen) ensureHomeData(); render(); return; }
    const tile = e.target.closest('.h2-tile');
    if (tile && !e.target.closest('a, button')) {
      HOME.focus = HOME.focus === tile.dataset.mkt ? null : tile.dataset.mkt;
      render();
      const el = document.getElementById('h2-stocks');
      if (HOME.focus && el) el.scrollIntoView({ behavior: 'smooth', block: 'start' });
    }
  });
}
