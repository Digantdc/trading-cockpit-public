/* intraday.js — the Intraday Ranker page (#intraday) for M-030 Intraday Trade Ranker (2026-11-03, lane S).
   Contract: intraday-trade-ranker/docs/PAGE_CONTRACT.md · data: web/data/intraday_model.json (written by the model repo:
   intraday-trade-ranker/code/site/page_json.py publish). Styles: web/intraday.css.

   WHAT. Three pages, split by scope. Summary (#intraday): the verdict strip (status chip, one-line verdict, as-of, the
   decision clock in ET and SGT, next update), the evidence in four aligned rows (entry timing open / 09:35 / 10:00 / 10:30,
   cost sensitivity 1× / 1.5× / 2×, the published 5-min breakout check, the remaining-range model), the "Do these inputs
   help?" matrix (the owner's six first) and the last session's Long and Short lists with their outcomes and the running
   shadow ledger. When the status is not FIT the list is titled "Shadow list — research record, not a trade signal" and
   sits below the matrix; a FIT model's list comes first. Backtest (#intraday/backtest): hold-out equity curve net of
   costs (SVG, hover readout), the books table, by-year / by-regime strip. Method (#intraday/method): pre-registered gates
   S1–S6 + V1, model families compared, the range model, then How to read and Research sources folded.

   CHROME. One line: page bar + as-of + Model Hub link; a "Sample data" ribbon above it whenever the file says mock.
   Tables sort on a header click (in memory). Symbols open the Company view (mrmOpenCompany / cvGo). No fair value, no
   target, no consensus (owner rule). Units: *_bp basis points, *_pct percent numbers, IC as a correlation.

   HOOK. Zero app.js edits: a classic script after app.js that registers TABS.intraday as a virtual custom tab (the
   TABS.etf / TABS.ipo idiom) and adds ONE nav entry, "Intraday Ranker", to the ★ Tracked menu after Model Picks (built
   here, so index.html carries only this script tag and the stylesheet link). Delegated click / mousemove listeners on
   #table-wrap; window hashchange carries links and back / forward. window.__intraday is the only global. */
(function () {
  'use strict';
  const PRE = (typeof window.__intraday === 'object' && window.__intraday) ? window.__intraday : null;
  if (PRE && PRE.installed) return;
  let have = false;
  try { have = typeof TABS === 'object' && TABS !== null && typeof state === 'object' && state !== null && typeof render === 'function' && typeof switchTab === 'function' && typeof esc === 'function' && typeof DATA_DIR === 'string'; } catch (e) { have = false; }
  if (!have) { console.warn('intraday.js: app.js globals missing — Intraday page not installed'); return; }
  const TAB = 'intraday';
  const FILE = 'intraday_model.json';
  const wrap = document.getElementById('table-wrap');
  if (!wrap) { console.warn('intraday.js: #table-wrap missing — Intraday page not installed'); return; }
  if (TABS[TAB]) { console.warn('intraday.js: TABS.intraday is already defined — left untouched'); return; }
  const API = PRE || {};

  const PAGES = [['summary', 'Summary', 'verdict, the four checks, do the inputs help, the shadow list'],
    ['backtest', 'Backtest', 'hold-out equity net of costs, books, by year and regime'],
    ['method', 'Method', 'pre-registered gates, models compared, range model, sources']];
  const PAGE_IDS = PAGES.map(p => p[0]);
  const DESC = 'INTRADAY RANKER (M-030) — a model that ranks liquid US stocks at 10:30 ET for same-day long and short trades, ' +
    'scored forward as a shadow list. The page leads with its verdict, then answers whether OHLC shape, ATR%, LoD%, chart and ' +
    'candlestick patterns and the pre-market gap help, with the hold-out backtest, costs and method behind it.';

  /* ─────────── state ─────────── */
  const S = { page: 'summary', sort: { long: { k: 'rank', dir: 'asc' }, short: { k: 'rank', dir: 'asc' } } };
  const D = { st: undefined, bad: '', d: null };
  let LOADING = null;

  /* ─────────── primitives ─────────── */
  const MINUS = '−';
  const fin = v => typeof v === 'number' && isFinite(v);
  const arr = a => Array.isArray(a) ? a : [];
  const obj = o => (o && typeof o === 'object' && !Array.isArray(o)) ? o : {};
  const str = v => (v === null || v === undefined || typeof v === 'object') ? '' : String(v);
  const E = s => esc(str(s));
  const tipA = t => t ? ` data-tip="${E(t)}"` : '';
  const na = t => `<span class="ix-na"${tipA(t || 'not measured yet')}>—</span>`;
  function fx(v, d) { if (!fin(v)) return '—'; const s = Math.abs(v).toFixed(d); return (v < 0 && Number(s) !== 0 ? MINUS : '') + s; }
  function sg(v, d) { if (!fin(v)) return '—'; const s = Math.abs(v).toFixed(d); return (Number(s) === 0 ? '' : v < 0 ? MINUS : '+') + s; }
  const tone = v => !fin(v) ? '' : v > 0 ? 'ix-up' : v < 0 ? 'ix-dn' : '';
  const maxAbs = (vals, floor) => vals.reduce((m, v) => fin(v) ? Math.max(m, Math.abs(v)) : m, floor);
  const one = (html, cls) => `<div class="ix-one${cls ? ' ' + cls : ''}">${html}</div>`;
  /* a diverging bar: zero in the middle, the number on the bar */
  function dbar(v, max, txt, tip) {
    if (!fin(v)) return na(tip);
    const w = Math.min(50, Math.abs(v) / (max || 1) * 50).toFixed(1);
    const pos = v >= 0 ? `left:50%;width:${w}%` : `right:50%;width:${w}%`;
    return `<span class="ix-db"${tipA(tip)}><i class="ix-db-z"></i><i class="ix-db-b ${v >= 0 ? 'ix-pos' : 'ix-neg'}" style="${pos}"></i><b class="ix-db-t ${tone(v)}">${txt}</b></span>`;
  }
  /* a bar from the left edge, for a row of values on one scale */
  function hbar(v, max, txt, tip) {
    if (!fin(v)) return na(tip);
    const w = Math.min(100, Math.abs(v) / (max || 1) * 100).toFixed(1);
    return `<span class="ix-hb"${tipA(tip)}><i class="${v >= 0 ? 'ix-pos' : 'ix-neg'}" style="width:${w}%"></i><b class="${tone(v)}">${txt}</b></span>`;
  }
  const CHIP = { 'FIT': 'ok', 'FIT WITH CONDITIONS': 'amb', 'Helps': 'ok', 'Weak': 'amb', 'No edge': 'bad', 'NOT FIT': 'bad', 'PASS': 'ok', 'FAIL': 'bad' };
  function chipCls(word) {
    const w = str(word).trim();
    if (CHIP[w]) return CHIP[w];
    if (/^NOT FIT/i.test(w)) return 'bad';
    if (/^FIT/i.test(w)) return w.indexOf('COND') >= 0 ? 'amb' : 'ok';
    return 'grey';
  }
  const chip = (word, tip) => `<span class="ix-chip ix-chip-${chipCls(word)}"${tipA(tip)}>${E(word)}</span>`;
  const pending = tip => `<span class="ix-chip ix-chip-pend"${tipA(tip || 'not measured yet')}>pending</span>`;
  const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  const WD = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  function dlab(iso, withYear) {
    const m = /^(\d{4})-(\d\d)-(\d\d)/.exec(str(iso));
    if (!m) return E(iso) || '—';
    const d = new Date(Date.UTC(+m[1], +m[2] - 1, +m[3]));
    return `${WD[d.getUTCDay()]} ${+m[3]} ${MON[+m[2] - 1]}${withYear ? ' ' + m[1] : ''}`;
  }
  /* an ISO date-time read on the New York and Singapore clocks */
  function clocks(iso) {
    const t = Date.parse(str(iso));
    if (!isFinite(t)) return '';
    const f = tz => { try { return new Intl.DateTimeFormat('en-GB', { timeZone: tz, weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false }).format(new Date(t)); } catch (e) { return ''; } };
    const hm = tz => { try { return new Intl.DateTimeFormat('en-GB', { timeZone: tz, hour: '2-digit', minute: '2-digit', hour12: false }).format(new Date(t)); } catch (e) { return ''; } };
    const et = f('America/New_York');
    return et ? `${E(et)} ET · ${E(hm('Asia/Singapore'))} SGT` : '';
  }

  /* ─────────── data ─────────── */
  function unpublished(file) {
    try { const m = window.__DATA_HASHES; return !!(m && m.files && typeof m.files === 'object' && !Object.prototype.hasOwnProperty.call(m.files, file)); } catch (e) { return false; }
  }
  const okFeed = d => !!d && typeof d === 'object' && typeof d.status === 'string' && typeof d.verdict === 'string' && !!d.shortlist && typeof d.shortlist === 'object';
  function load(force) {
    if (force) { D.st = undefined; D.d = null; }
    if (D.st !== undefined) return Promise.resolve(D.st);
    if (LOADING) return LOADING;
    if (unpublished(FILE)) { D.st = 'missing'; D.bad = 'not in this build'; return Promise.resolve(D.st); }
    LOADING = fetch(DATA_DIR + FILE, { cache: 'no-store' })
      .then(res => { if (!res.ok) throw new Error('HTTP ' + res.status); return res.json(); })
      .then(d => {
        if (!okFeed(d)) { D.bad = 'not in the contract shape (status / verdict / shortlist)'; D.st = 'bad'; return D.st; }
        D.d = d; D.st = 'ok'; return D.st;
      })
      .catch(err => { D.bad = (err && err.message) || 'unreadable'; D.st = /^HTTP/.test(D.bad) ? 'missing' : 'bad'; return D.st; })
      .then(st => { LOADING = null; if (state.tab === TAB) rerender(); return st; });
    return LOADING;
  }

  /* ─────────── Summary: verdict strip ─────────── */
  function verdictHtml(d) {
    const dec = obj(d.decision), pts = arr(d.verdict_points).slice(0, 5);
    const nu = clocks(d.next_update);
    const live = obj(d.shortlist).kind === 'live' && d.status === 'FIT';
    return `<section class="ix-verdict ix-v-${chipCls(d.status)}">` +
      `<div class="ix-v1">${chip(d.status, 'FIT · FIT WITH CONDITIONS · NOT FIT · SHADOW — the pre-registered gates decide it (Method page)')}` +
      `<b class="ix-vtext">${E(d.verdict)}</b></div>` +
      (pts.length ? `<ul class="ix-vpts">${pts.map(p => `<li>${E(p)}</li>`).join('')}</ul>` : '') +
      `<div class="ix-vmeta"><span>As of <b>${dlab(d.as_of, true)}</b></span>` +
      `<span${tipA('When the model scores the list. ' + str(dec.bars))}>Decision <b>${E(dec.et || '—')} ET</b> · ${E(dec.sgt || '—')} SGT</span>` +
      (nu ? `<span>Next update <b>${nu}</b></span>` : '') +
      `<span>${live ? 'Live list' : 'Shadow list — no orders'}</span></div></section>`;
  }

  /* ─────────── Summary: the four checks ─────────── */
  function evTiming(t) {
    const rows = arr(t.rows);
    if (!rows.length) return '';
    const mx = maxAbs(rows.map(r => r.ic), 0.005);
    const cells = rows.map(r => `<div class="ix-cell"><span class="ix-cl">${E(r.label || r.at)}</span>` +
      hbar(r.ic, mx, 'IC ' + sg(r.ic, 3), 'Rank IC of the signal entered at this time; t ' + fx(r.ic_t, 1)) +
      `<span class="ix-cs">t ${fx(r.ic_t, 1)} · <em class="${tone(r.net_bp)}">${sg(r.net_bp, 1)} bp/day</em></span></div>`).join('');
    return evRow('Entry timing', str(t.model), cells, str(t.note));
  }
  function evCosts(c) {
    const rows = arr(c.rows);
    if (!rows.length) return '';
    const all = [c.gross_bp].concat(rows.map(r => r.net_bp)), mx = maxAbs(all, 1);
    let cells = fin(c.gross_bp) ? `<div class="ix-cell"><span class="ix-cl">Before costs</span>${hbar(c.gross_bp, mx, sg(c.gross_bp, 1) + ' bp', 'Mean daily return before any cost')}<span class="ix-cs">gross</span></div>` : '';
    cells += rows.map(r => `<div class="ix-cell"><span class="ix-cl">${E(fx(r.mult, r.mult % 1 ? 1 : 0))}× costs</span>` +
      hbar(r.net_bp, mx, sg(r.net_bp, 1) + ' bp', 'Mean daily return net of ' + fx(r.mult, 1) + '× the cost model') +
      `<span class="ix-cs">t ${fx(r.t, 1)}</span></div>`).join('');
    return evRow('Cost sensitivity', str(c.book), cells, str(c.basis));
  }
  function evBreakout(b) {
    if (!b || !Object.keys(b).length) return '';
    const vs = arr(b.variants), mx = maxAbs(vs.map(v => v.net_bp).concat([b.net_bp_lo, b.net_bp_hi]), 1);
    let cells = vs.map(v => `<div class="ix-cell"><span class="ix-cl">${E(v.label)}</span>${hbar(v.net_bp, mx, sg(v.net_bp, 1) + ' bp', 'Mean daily return net of costs')}<span class="ix-cs">t ${fx(v.t, 1)}</span></div>`).join('');
    if (!cells) cells = `<div class="ix-cell"><span class="ix-cl">Range</span><span class="ix-cs">${sg(b.net_bp_lo, 0)} to ${sg(b.net_bp_hi, 0)} bp/day</span></div>`;
    const src = b.source ? `<details class="ix-src"><summary${tipA('Source')}>+</summary>${E(b.source)}${b.url ? ` · <a href="${E(b.url)}" target="_blank" rel="noopener">open ↗</a>` : ''}</details>` : '';
    const sub = `${str(b.rule)}${fin(b.sessions) ? ' · ' + b.sessions + ' sessions' : ''}`;
    return evRow('Published 5-min breakout', sub, cells, `${chip(b.verdict || '—')} ${E(b.note)}${src}`, true);
  }
  function evRange(r) {
    if (!r || !Object.keys(r).length) return '';
    const v = str(r.verdict) || 'PENDING', isP = /^PEND/i.test(v);
    const cells = `<div class="ix-cell"><span class="ix-cl">Model R²</span>${fin(r.r2) ? `<span class="ix-cs"><b>${fx(r.r2, 3)}</b></span>` : `<span class="ix-cs">${pending('hold-out R² of the remaining-day log range')}</span>`}</div>` +
      `<div class="ix-cell"><span class="ix-cl">Naive baseline R²</span><span class="ix-cs"><b>${fx(r.base_r2, 3)}</b></span></div>` +
      (fin(r.months_beat) ? `<div class="ix-cell"><span class="ix-cl">Months beaten</span><span class="ix-cs"><b>${fx(r.months_beat, 0)}%</b></span></div>` : '');
    return evRow('Remaining-range model', 'for stops and position size, not direction', cells, `${isP ? pending('V1 gate not read yet') : chip(v)} ${E(r.note)}`, true);
  }
  function evRow(label, sub, cells, read, readHtml) {
    return `<div class="ix-evrow"><div class="ix-evlab"><b>${E(label)}</b>${sub ? `<small>${E(sub)}</small>` : ''}</div>` +
      `<div class="ix-evcells">${cells}</div><div class="ix-evread">${readHtml ? read : E(read)}</div></div>`;
  }
  function evidenceHtml(d) {
    const rows = evTiming(obj(d.timing)) + evCosts(obj(d.costs)) + evBreakout(obj(d.breakout_check)) + evRange(obj(d.range_model));
    if (!rows) return '';
    return `<section class="ix-sec"><h3 class="ix-h">The four checks<span class="ix-sub">LS-10 = long the top 10, short the bottom 10; bp/day net of costs unless marked</span></h3><div class="ix-ev">${rows}</div></section>`;
  }

  /* ─────────── Summary: do these inputs help? ─────────── */
  function inputsHtml(d) {
    const fv = arr(d.feature_verdicts);
    if (!fv.length) return `<section class="ix-sec ix-inputs"><h3 class="ix-h">Do these inputs help?</h3>${one('The input tests have not been written to the file yet.')}</section>`;
    const mi = maxAbs(fv.map(r => r.ic), 0.01), mk = maxAbs(fv.map(r => r.ko_dic), 0.002);
    const anyRange = fv.some(r => 'range_verdict' in obj(r));
    const row = r => `<tr><th scope="row" class="ix-fam">${E(r.family)}</th><td class="ix-lit">${E(r.lit)}</td>` +
      `<td class="ix-bc">${dbar(r.ic, mi, sg(r.ic, 3), 'Rank IC of this input alone with the rest-of-day return (hold-out); t ' + fx(r.ic_t, 1))}</td>` +
      `<td class="num">${fx(r.ic_t, 1)}</td>` +
      `<td class="ix-bc">${dbar(r.ko_dic, mk, sg(r.ko_dic, 3), 'IC the champion loses when this input is removed — positive = it helps')}</td>` +
      `<td>${r.verdict ? chip(r.verdict) : na()}</td>` +
      (anyRange ? `<td>${r.range_verdict ? chip(r.range_verdict) : pending('the remaining-range model has not been read yet')}</td>` : '') +
      `<td class="ix-note">${E(r.note)}</td></tr>`;
    const mine = fv.filter(r => r.owner_asked === true), plat = fv.filter(r => r.owner_asked !== true);
    const cols = anyRange ? 8 : 7;
    const grp = (t, n) => `<tr class="ix-grp"><td colspan="${cols}">${E(t)} <span class="ix-grp-n">${n}</span></td></tr>`;
    return `<section class="ix-sec ix-inputs"><h3 class="ix-h">Do these inputs help?<span class="ix-sub">your six first, then platform metrics · IC = rank correlation with the rest-of-day return on the hold-out</span></h3>` +
      `<div class="ix-twrap"><table class="ix-t ix-fm"><thead><tr><th>Input</th><th>Literature says</th>` +
      `<th${tipA('Rank IC of the input alone (hold-out); bars share one scale')}>Our data · IC</th><th class="num">t</th>` +
      `<th${tipA('Knock-out: IC the champion loses without this input (positive = it helps)')}>Knock-out ΔIC</th>` +
      `<th${tipA('Helps · Weak · No edge · Not measurable — for picking direction')}>Direction</th>` +
      (anyRange ? `<th${tipA('The same words for the remaining-range model (stops and size)')}>Range</th>` : '') +
      `<th>Note</th></tr></thead><tbody>` +
      (mine.length ? grp('You asked', mine.length) + mine.map(row).join('') : '') +
      (plat.length ? grp('Platform metrics', plat.length) + plat.map(row).join('') : '') +
      `</tbody></table></div></section>`;
  }

  /* ─────────── Summary: the list ─────────── */
  function cols(side) {
    const c = [
      ['rank', '#', 'Rank on this side: 1 = the strongest model score', 'num'],
      ['sym', 'Symbol', 'Click a symbol to open its company view', ''],
      ['score', 'Score', side === 'long' ? 'Model score at the decision (higher = stronger long)' : 'Model score at the decision (lower = stronger short)', 'num'],
      ['px', 'Price', 'Price at the decision, USD', 'num'],
      ['stop', side === 'long' ? 'Stop (LoD)' : 'Stop (HoD)', side === 'long' ? 'Low of day at the decision — the long stop' : 'High of day at the decision — the short stop', 'num'],
      ['stop_atr', 'Stop dist.', 'Distance from the price to the stop, in daily ATRs', 'num'],
      ['exp_range_pct', 'Exp. range', 'Expected remaining high–low range to the close, % of price (the range model once V1 passes, else the naive baseline)', 'num'],
      ['or_rvol', 'OR RVOL', 'Opening-range volume ÷ its 20-session mean', 'num'],
      ['gap_pct', 'Gap', 'Open vs the prior close', 'num'],
      ['earn', 'Earn.', 'Reaction = earnings reaction day today · Tonight = reports after today\'s close', ''],
    ];
    if (side === 'short') c.push(['ssr', 'SSR', 'Short-sale restriction (SEC Rule 201) in force: a short fills only on an uptick', '']);
    c.push(['sector', 'Sector', 'GICS sector', ''], ['out_bp', 'Outcome', 'Decision → exit (the 15:55 ET close or the stop), bp after costs; + = the shadow trade made money', 'num']);
    return c;
  }
  function sortRows(rows, so) {
    const k = so.k, dir = so.dir === 'desc' ? -1 : 1;
    const blank = v => v === null || v === undefined || v === '' || v === false;
    return rows.slice().sort((a, b) => {
      const x = a[k], y = b[k], xb = blank(x), yb = blank(y);
      if (xb && yb) return (a.rank || 0) - (b.rank || 0);
      if (xb) return 1;
      if (yb) return -1;
      const c = (typeof x === 'number' && typeof y === 'number') ? x - y : String(x).localeCompare(String(y));
      return c * dir || (a.rank || 0) - (b.rank || 0);
    });
  }
  function cell(r, k, mo) {
    const v = r[k];
    switch (k) {
      case 'rank': return `<td class="num ix-rk">${fin(v) ? v : '—'}</td>`;
      case 'sym': return `<td class="ix-symc"><a class="ix-sym" href="#company=${encodeURIComponent(str(v))}" data-ix-co="${E(v)}"${tipA((r.name ? r.name + ' — ' : '') + 'open the company view')}>${E(v)}</a></td>`;
      case 'score': return `<td class="num">${sg(v, 3)}</td>`;
      case 'px': case 'stop': return `<td class="num">${fin(v) ? fx(v, 2) : na()}</td>`;
      case 'stop_atr': return `<td class="num">${fin(v) ? fx(v, 2) : na()}</td>`;
      case 'exp_range_pct': return `<td class="num">${fin(v) ? fx(v, 1) + '%' : na()}</td>`;
      case 'or_rvol': return `<td class="num">${fin(v) ? fx(v, 1) + '×' : na()}</td>`;
      case 'gap_pct': return `<td class="num ${tone(v)}">${fin(v) ? sg(v, 1) + '%' : na()}</td>`;
      case 'earn': return `<td>${v === 'reaction' ? '<span class="ix-tag ix-tag-amb" data-tip="Earnings reaction day: the first session that can react to the report">Reaction</span>' : v === 'tonight' ? '<span class="ix-tag" data-tip="Reports after today\'s close">Tonight</span>' : ''}</td>`;
      case 'ssr': return `<td>${v === true ? '<span class="ix-tag ix-tag-bad" data-tip="Rule 201 in force: down ≥ 10% vs the prior close; a short fills only on an uptick">SSR</span>' : ''}</td>`;
      case 'sector': return `<td class="ix-sector">${E(v)}</td>`;
      case 'out_bp': return `<td class="ix-bc">${fin(v) ? `<span class="ix-oc">${r.exit === 'stop' ? '<span class="ix-stop" data-tip="Stopped out at the LoD / HoD">stop</span>' : ''}${dbar(v, mo, sg(v, 0) + ' bp', r.exit === 'stop' ? 'Stopped out at the stop' : 'Held to the 15:55 ET close')}</span>` : na('not settled yet')}</td>`;
      default: return `<td>${E(v)}</td>`;
    }
  }
  function sideTable(side, rows) {
    if (!rows.length) return one(`No ${side} names on this list.`);
    const so = S.sort[side], cs = cols(side), mo = maxAbs(rows.map(r => r.out_bp), 50);
    const th = cs.map(([k, lab, tip, cls]) => {
      const on = so.k === k, ar = on ? (so.dir === 'desc' ? ' ▾' : ' ▴') : '';
      return `<th class="${cls}${on ? ' ix-son' : ''}" aria-sort="${on ? (so.dir === 'desc' ? 'descending' : 'ascending') : 'none'}"><button type="button" class="ix-sb" data-ix-sort="${side}:${k}"${tipA(tip)}>${E(lab)}${ar}</button></th>`;
    }).join('');
    const body = sortRows(rows, so).map(r => `<tr>${cs.map(c => cell(r, c[0], mo)).join('')}</tr>`).join('');
    return `<div class="ix-twrap"><table class="ix-t ix-list ix-${side}"><thead><tr>${th}</tr></thead><tbody>${body}</tbody></table></div>`;
  }
  function ledgerHtml(l) {
    if (!l || !Object.keys(l).length) return '';
    const books = arr(l.books).map(b => `<span class="ix-lb"><b>${E(b.id)}</b> <em class="${tone(b.mean_bp)}">${sg(b.mean_bp, 1)} bp/day</em> <span class="ix-dim">t ${fx(b.t, 1)} · hit ${fx(b.hit, 0)}%</span></span>`).join('');
    const rec = arr(l.recent).slice(0, 10).map(r => `<span class="ix-lr"${tipA(`Long ${sg(r.long_bp, 1)} · Short ${sg(r.short_bp, 1)} bp`)}>${dlab(r.session)} <em class="${tone(r.ls_bp)}">${sg(r.ls_bp, 1)}</em></span>`).join('');
    return `<div class="ix-ledger"><span class="ix-ll">Shadow ledger</span><span class="ix-dim">since ${dlab(l.since)} · ${fin(l.sessions) ? l.sessions : '—'} sessions</span>${books}` +
      (rec ? `<span class="ix-lrs"><span class="ix-dim">LS-10 by session:</span>${rec}</span>` : '') + `</div>`;
  }
  function listHtml(d) {
    const sl = obj(d.shortlist), live = sl.kind === 'live' && d.status === 'FIT';
    const L = arr(sl.long), Sh = arr(sl.short);
    const title = live ? 'Today\'s list' : 'Shadow list — research record, not a trade signal';
    const when = `${dlab(sl.session, false)} · scored ${E(obj(d.decision).et || '10:30')} ET${sl.settled ? ' · outcomes settled' : ' · outcomes land after the close'}`;
    const body = (!L.length && !Sh.length) ? one('No list yet — the first shadow session lands at the next update.')
      : `<div class="ix-sides"><div class="ix-side"><h4 class="ix-h4 ix-h4-l">Long <span class="ix-dim">${L.length}</span></h4>${sideTable('long', L)}</div>` +
        `<div class="ix-side"><h4 class="ix-h4 ix-h4-s">Short <span class="ix-dim">${Sh.length}</span></h4>${sideTable('short', Sh)}</div></div>`;
    return `<section class="ix-sec ix-listsec${live ? '' : ' ix-shadow'}"><h3 class="ix-h">${E(title)}<span class="ix-sub">${when}</span></h3>${ledgerHtml(obj(d.ledger))}${body}</section>`;
  }
  const howSummary = () => fold('How to read this page', `<ul class="ix-howl">
    <li><b>Verdict first.</b> The chip is the pre-registered outcome: FIT needs every gate on the Method page; NOT FIT means the list is only a research record.</li>
    <li><b>The four checks.</b> Entry timing re-enters the same signal later in the morning; cost sensitivity multiplies the cost model; the 5-min breakout is the published rule re-run on our bars; the range model predicts how far a stock still moves.</li>
    <li><b>Do these inputs help?</b> IC is the rank correlation of one input with the rest-of-day return (0.02 is small but real at this horizon, if t ≥ 2). Knock-out ΔIC is what the model loses without it. Bars share a scale in each column; numbers sit on the bars.</li>
    <li><b>Shadow list.</b> Stop = low of day for longs, high of day for shorts; Stop dist. in daily ATRs; Outcome is decision → exit in bp after costs, signed so + means the trade worked. SSR marks shorts under the uptick rule.</li></ul>`);
  function fold(title, html, open) { return `<details class="ix-fold"${open ? ' open' : ''}><summary>${E(title)}</summary><div class="ix-foldb">${html}</div></details>`; }
  function pageSummary(d) {
    const fitFirst = /^FIT/i.test(str(d.status)) && !/^NOT/i.test(str(d.status));
    return verdictHtml(d) + evidenceHtml(d) + (fitFirst ? listHtml(d) + inputsHtml(d) : inputsHtml(d) + listHtml(d)) + howSummary();
  }

  /* ─────────── Backtest ─────────── */
  const SLOT = ['ix-c1', 'ix-c2', 'ix-c3', 'ix-c4', 'ix-c5', 'ix-c6'];
  let EQ = null;   // the drawn chart, for the hover readout
  function niceStep(span) {
    const raw = span / 5, p = Math.pow(10, Math.floor(Math.log10(raw || 1)));
    for (const m of [1, 2, 2.5, 5, 10]) if (raw <= m * p) return m * p;
    return 10 * p;
  }
  function equityHtml(eq) {
    const dates = arr(eq.dates), ser = obj(eq.series), names = Object.keys(ser).filter(n => arr(ser[n]).length === dates.length);
    if (dates.length < 2 || !names.length) { EQ = null; return one('No equity series in the file yet.'); }
    const champ = names.includes(eq.champion) ? eq.champion : names[0];
    const order = [champ].concat(names.filter(n => n !== champ));
    let lo = 0, hi = 0;
    for (const n of order) for (const v of ser[n]) if (fin(v)) { if (v < lo) lo = v; if (v > hi) hi = v; }
    const pad = (hi - lo) * 0.06 || 1; lo -= pad; hi += pad;
    /* drawn at the box's own pixel width, so axis text is never stretched (re-drawn on a resize) */
    const W = Math.round(Math.max(300, Math.min(1600, (wrap.clientWidth || 990) - 34))), H = W < 560 ? 230 : 300;
    const L = 48, R = 14, T = 12, B = 24, n = dates.length;
    const x = i => L + i * (W - L - R) / (n - 1), y = v => T + (hi - v) * (H - T - B) / (hi - lo);
    const st = niceStep(hi - lo);
    let grid = '';
    for (let g = Math.ceil(lo / st) * st; g <= hi + 1e-9; g += st) {
      const gy = y(g).toFixed(1), lab = (Math.abs(g) < 1e-9 ? '0' : sg(g, st < 1 ? 1 : 0)) + '%';
      grid += Math.abs(g) < 1e-9 ? '' : `<line class="ix-grid" x1="${L}" x2="${W - R}" y1="${gy}" y2="${gy}"/>`;
      grid += `<text class="ix-ax" x="${L - 6}" y="${(+gy + 3.5).toFixed(1)}" text-anchor="end">${lab}</text>`;
    }
    let lastM = '';
    dates.forEach((dd, i) => {
      const m = dd.slice(0, 7);
      if (m !== lastM) { lastM = m; grid += `<line class="ix-tick" x1="${x(i).toFixed(1)}" x2="${x(i).toFixed(1)}" y1="${H - B}" y2="${H - B + 4}"/><text class="ix-ax" x="${(x(i) + 2).toFixed(1)}" y="${H - 6}">${MON[+dd.slice(5, 7) - 1]}</text>`; }
    });
    const zero = `<line class="ix-ref" x1="${L}" x2="${W - R}" y1="${y(0).toFixed(1)}" y2="${y(0).toFixed(1)}"/>`;
    const lines = order.slice().reverse().map(nm => {
      const k = order.indexOf(nm), pts = [];
      ser[nm].forEach((v, i) => { if (fin(v)) pts.push(x(i).toFixed(1) + ',' + y(v).toFixed(1)); });
      const dash = /before costs|gross/i.test(nm) ? ' ix-dash' : '';
      return `<polyline class="ix-ln ${k === 0 ? 'ix-champ' : SLOT[k % SLOT.length]}${dash}" points="${pts.join(' ')}"><title>${E(nm)}</title></polyline>`;
    }).join('');
    EQ = { dates, ser, order, L, R, W, n };
    const leg = order.map((nm, k) => {
      const v = ser[nm][n - 1], dash = /before costs|gross/i.test(nm) ? ' ix-dash' : '';
      return `<span class="ix-lg"><i class="ix-sw ${k === 0 ? 'ix-champ' : SLOT[k % SLOT.length]}${dash}"></i>${E(nm)} <b class="${tone(v)}">${sg(v, 1)}%</b></span>`;
    }).join('');
    return `<div class="ix-eq"><svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Cumulative net return of each book over the hold-out">${grid}${zero}${lines}` +
      `<line class="ix-cross" id="ix-cross" x1="0" x2="0" y1="${T}" y2="${H - B}" visibility="hidden"/></svg></div>` +
      `<div class="ix-eqleg">${leg}</div><div class="ix-eqread" id="ix-eqread">Hover the chart for each book's cumulative return on a date.</div>`;
  }
  function onMove(e) {
    if (state.tab !== TAB || S.page !== 'backtest' || !EQ) return;
    const svg = e.target && e.target.closest ? e.target.closest('.ix-eq svg') : null;
    if (!svg) return;
    const rc = svg.getBoundingClientRect();
    if (!rc.width) return;
    const vx = (e.clientX - rc.left) / rc.width * EQ.W;
    const i = Math.max(0, Math.min(EQ.n - 1, Math.round((vx - EQ.L) / (EQ.W - EQ.L - EQ.R) * (EQ.n - 1))));
    const cx = (EQ.L + i * (EQ.W - EQ.L - EQ.R) / (EQ.n - 1)).toFixed(1);
    const cr = document.getElementById('ix-cross'), rd = document.getElementById('ix-eqread');
    if (cr) { cr.setAttribute('x1', cx); cr.setAttribute('x2', cx); cr.setAttribute('visibility', 'visible'); }
    if (rd) rd.innerHTML = `<b>${dlab(EQ.dates[i], true)}</b> · ` + EQ.order.map(nm => { const v = EQ.ser[nm][i]; return `${E(nm)} <b class="${tone(v)}">${sg(v, 1)}%</b>`; }).join(' · ');
  }
  function booksHtml(books) {
    if (!books.length) return one('No books in the file yet.');
    const mx = maxAbs(books.map(b => b.mean_bp), 5);
    const KIND = { champion: 'Champion', variant: 'Variants', baseline: 'Rule baselines' };
    let html = '', last = null;
    for (const b of books) {
      const k = KIND[b.kind] ? b.kind : 'variant';
      if (k !== last) { last = k; html += `<tr class="ix-grp"><td colspan="8">${KIND[k]}</td></tr>`; }
      html += `<tr${k === 'champion' ? ' class="ix-champrow"' : ''}><th scope="row" class="ix-fam">${E(b.id)}</th><td class="ix-lit">${E(b.label)}</td>` +
        `<td class="ix-bc">${dbar(b.mean_bp, mx, sg(b.mean_bp, 1), 'Mean daily return net of costs, bp')}</td><td class="num">${fx(b.t, 1)}</td>` +
        `<td class="num">${fx(b.sharpe, 2)}</td><td class="num">${fin(b.hit) ? fx(b.hit, 0) + '%' : '—'}</td><td class="num">${fin(b.months_pos) ? fx(b.months_pos, 0) + '%' : '—'}</td><td class="num">${fin(b.n_days) ? b.n_days : '—'}</td></tr>`;
    }
    return `<div class="ix-twrap"><table class="ix-t ix-books"><thead><tr><th>Book</th><th>What it is</th><th${tipA('Mean daily return after costs, bp')}>Mean bp/day</th><th class="num">t</th><th class="num"${tipA('Annualised, net of costs')}>Sharpe</th><th class="num"${tipA('Share of days with a positive net return')}>Hit</th><th class="num"${tipA('Share of calendar months net-positive')}>Months +</th><th class="num">Days</th></tr></thead><tbody>${html}</tbody></table></div>`;
  }
  function byYearHtml(by) {
    if (!by.length) return '';
    const mx = maxAbs(by.map(r => r.mean_bp), 5);
    const grp = kind => by.filter(r => r.kind === kind).map(r => `<div class="ix-cell${r.scope === 'holdout' ? ' ix-ho' : ''}"><span class="ix-cl">${E(r.label)} <span class="ix-scope">${r.scope === 'holdout' ? 'hold-out' : 'dev'}</span></span>` +
      hbar(r.mean_bp, mx, sg(r.mean_bp, 1) + ' bp', 'Champion LS-10, mean daily return net of costs') + `<span class="ix-cs">t ${fx(r.t, 1)} · ${fin(r.n_days) ? r.n_days : '—'} days</span></div>`).join('');
    const ys = grp('year'), rs = grp('regime');
    return `<section class="ix-sec"><h3 class="ix-h">By year and regime<span class="ix-sub">champion LS-10 · dev years are walk-forward test folds; the hold-out was read once</span></h3><div class="ix-ev">` +
      (ys ? evRow('By year', '', ys, '') : '') + (rs ? evRow('By regime', 'hold-out', rs, '') : '') + `</div></section>`;
  }
  function pageBacktest(d) {
    const bt = obj(d.backtest);
    return `<section class="ix-sec"><h3 class="ix-h">Hold-out equity, net of costs<span class="ix-sub">${E(bt.period)}</span></h3>${equityHtml(obj(bt.equity))}</section>` +
      `<section class="ix-sec"><h3 class="ix-h">Books<span class="ix-sub">equal weight per day; costs per SPEC §5 (spread by $ADV + commission, both legs)</span></h3>${booksHtml(arr(bt.books))}</section>` +
      byYearHtml(arr(bt.by_year)) +
      fold('How to read the backtest', `<ul class="ix-howl"><li>Each line is the running sum of daily net returns in %, so a slope of −0.14 %/day is −14 bp/day. The orange line is zero.</li><li>t is a Newey-West t-statistic (5 lags); |t| ≥ 2 is the bar the gates use. Sharpe is annualised.</li><li>Rule baselines are simple published or obvious rules, built first and never tuned; the champion has to beat the best of them (gate S5).</li></ul>`);
  }

  /* ─────────── Method ─────────── */
  function gatesHtml(gs) {
    if (!gs.length) return one('No gates in the file yet.');
    const word = p => p === true ? chip('PASS') : p === false ? chip('FAIL') : pending('not read yet');
    return `<div class="ix-twrap"><table class="ix-t ix-gates"><thead><tr><th>Gate</th><th>What it asks</th><th>Result</th><th>Bar</th><th></th></tr></thead><tbody>` +
      gs.map(g => `<tr><th scope="row" class="ix-fam">${E(g.id)}</th><td>${E(g.label)}</td><td class="ix-gv">${E(g.value)}</td><td class="ix-dim">${E(g.threshold)}</td><td>${word(g.pass)}</td></tr>`).join('') +
      `</tbody></table></div>`;
  }
  function methodsHtml(ms) {
    if (!ms.length) return one('No method comparison in the file yet.');
    const mi = maxAbs(ms.map(m => m.ic), 0.01), anyNet = ms.some(m => fin(m.net_bp)), anyTr = ms.some(m => fin(m.trials));
    return `<div class="ix-twrap"><table class="ix-t ix-methods"><thead><tr><th>Model family</th><th${tipA('Mean daily rank IC across the dev walk-forward test folds')}>Dev IC</th><th class="num">t</th>` +
      (anyNet ? `<th class="num"${tipA('LS-10 net bp/day on the dev folds')}>Net bp/day</th>` : '') + (anyTr ? `<th class="num"${tipA('Configurations tried (logged)')}>Trials</th>` : '') + `<th>Chosen</th></tr></thead><tbody>` +
      ms.map(m => `<tr${m.chosen ? ' class="ix-champrow"' : ''}><th scope="row" class="ix-fam">${E(m.name)}</th><td class="ix-bc">${dbar(m.ic, mi, sg(m.ic, 3))}</td><td class="num">${fx(m.t, 1)}</td>` +
        (anyNet ? `<td class="num ${tone(m.net_bp)}">${sg(m.net_bp, 1)}</td>` : '') + (anyTr ? `<td class="num">${fin(m.trials) ? m.trials : '—'}</td>` : '') +
        `<td>${m.chosen ? '<span class="ix-tag ix-tag-acc" data-tip="Highest mean dev IC by the pre-registered rule">✓ champion</span>' : ''}</td></tr>`).join('') + `</tbody></table></div>`;
  }
  function researchHtml(rs) {
    if (!rs.length) return one('No sources listed.');
    return `<div class="ix-twrap"><table class="ix-t ix-research"><thead><tr><th>Claim</th><th>Source</th></tr></thead><tbody>` +
      rs.map(r => `<tr><td>${E(r.claim)}</td><td>${r.url ? `<a href="${E(r.url)}" target="_blank" rel="noopener">${E(r.source)} ↗</a>` : E(r.source)}</td></tr>`).join('') + `</tbody></table></div>`;
  }
  function pageMethod(d) {
    const rm = obj(d.range_model), lk = obj(d.links), rs = arr(d.research);
    return `<section class="ix-sec"><h3 class="ix-h">Pre-registered gates<span class="ix-sub">fixed before the hold-out was read; any S-gate fail = NOT FIT · V1 decides the range model alone</span></h3>${gatesHtml(arr(d.gates))}</section>` +
      `<section class="ix-sec"><h3 class="ix-h">Methods compared<span class="ix-sub">dev walk-forward; the pre-registered rule picks the highest mean IC (ties → the simpler model)</span></h3>${methodsHtml(arr(d.methods))}</section>` +
      `<section class="ix-sec"><h3 class="ix-h">Remaining-range model (V1)<span class="ix-sub">how far a stock still moves today — for stops and size, never direction</span></h3><div class="ix-ev">${evRange(rm)}</div></section>` +
      fold('How to read the method', `<ul class="ix-howl"><li>S1–S6 are judged on the champion LS-10 book over the one-time hold-out: net return and its t, IC, share of positive months, liquid names only, beating the best rule baseline, and a leakage placebo.</li><li>All six pass → FIT WITH CONDITIONS (60 shadow sessions before any capital). Any fail → NOT FIT, shadow only.</li><li>V1 is separate: the range model is FIT for stop and size guidance if it beats the naive baseline by ≥ 0.02 R² in ≥ 75% of months.</li></ul>` +
        `<p class="ix-dim">${lk.model_hub ? `Model card: <a href="${E(lk.model_hub)}">Model Hub ${E(d.model_id || 'M-030')} →</a>` : ''}${lk.github ? ` · <a href="${E(lk.github)}" target="_blank" rel="noopener">GitHub ↗</a>` : ''}</p>`) +
      fold(`+ Research sources (${rs.length})`, researchHtml(rs));
  }

  /* ─────────── chrome + paint ─────────── */
  function chrome(d) {
    const pages = PAGES.map(([id, lab, tip]) => `<button type="button" class="ix-page${S.page === id ? ' active' : ''}" data-ix-page="${id}"${tipA(tip)} aria-pressed="${S.page === id}">${E(lab)}</button>`).join('');
    const hub = obj(d.links).model_hub;
    return `<div class="ix-chrome">` +
      (d.mock === true ? `<div class="ix-mock" role="note"><b>Sample data</b> — the page layout filled with invented numbers; the model's real results replace it.</div>` : '') +
      `<div class="ix-pbar"><span class="ix-title">Intraday Ranker <small>${E(d.model_id || 'M-030')}</small></span><span class="ix-pages">${pages}</span>` +
      `<span class="ix-fresh">as of <b>${dlab(d.as_of, false)}</b>${hub ? ` · <a href="${E(hub)}"${tipA('The model card on the Model Hub')}>Model Hub →</a>` : ''}</span></div></div>`;
  }
  function paint() {
    const d = D.d;
    if (!PAGE_IDS.includes(S.page)) S.page = 'summary';
    let body;
    try { body = S.page === 'backtest' ? pageBacktest(d) : S.page === 'method' ? pageMethod(d) : pageSummary(d); }
    catch (err) { console.warn('intraday.js: ' + S.page + ' page failed — ' + (err && err.stack || err)); body = one(`<b>This page could not be drawn.</b> ${E(err && err.message)}`); }
    return `<div class="ix-tab ix-p-${S.page}" id="ix-tab">${chrome(d)}<div class="ix-body">${body}</div></div>`;
  }
  function build() {
    if (D.st === undefined) { load(); return { rows: [], loading: true }; }
    return { rows: [], st: D.st };
  }
  /* custom() never throws into app.js's render() */
  function custom(env) {
    if (!env || env.loading || D.st === undefined) return `<div class="placeholder">Loading the Intraday Ranker…</div>`;
    if (D.st !== 'ok') return `<div class="placeholder"><b>Intraday Ranker data not built yet.</b><br><br>${E(DATA_DIR + FILE)} is ${D.st === 'missing' ? 'missing' : 'not readable'} (${E(D.bad)}). Publish it from the model repo: <b>python3 code/site/page_json.py publish results/site/intraday_model.json</b>.</div>`;
    let html;
    try { html = paint(); }
    catch (err) { console.warn('intraday.js: paint failed — ' + (err && err.stack || err)); return `<div class="placeholder"><b>The Intraday page could not be drawn.</b><br><br>${E(err && err.message)}</div>`; }
    syncHash();
    return html;
  }

  /* ─────────── the address: #intraday, #intraday/backtest, #intraday/method ─────────── */
  const hashOf = pg => '#intraday' + (pg && pg !== 'summary' ? '/' + pg : '');
  function parseHash(h) {
    const m = /^#intraday(?:\/([a-z]*))?(?:[?&].*)?$/.exec(typeof h === 'string' ? h : '');
    if (!m) return null;
    return { page: PAGE_IDS.includes(m[1]) ? m[1] : 'summary' };
  }
  function syncHash() {
    if (state.tab !== TAB) return;
    const h = hashOf(S.page);
    if (location.hash === h) return;
    try { history.replaceState(null, '', h); } catch (e) { /* file:// */ }
  }
  function repaint() {
    const st = wrap.scrollTop;
    render();
    wrap.scrollTop = st;
  }
  function rerender() { if (state.tab === TAB) repaint(); }
  function setPage(pg) {
    if (!PAGE_IDS.includes(pg)) return;
    S.page = pg;
    try { const h = hashOf(pg); if (location.hash !== h) history.pushState(null, '', h); } catch (e) { /* file:// */ }
    render();
    wrap.scrollTop = 0;
  }
  function openCo(sym) {
    try {
      if (typeof mrmOpenCompany === 'function') { mrmOpenCompany(sym); return; }
      if (typeof cvGo === 'function') cvGo(sym);
    } catch (e) { console.warn('intraday.js: the Company view did not open — ' + (e && e.message)); }
  }
  function onClick(e) {
    if (state.tab !== TAB) return;
    const el = e.target && e.target.closest ? e.target : null;
    if (!el) return;
    const t = el.closest('[data-ix-page],[data-ix-sort],[data-ix-co]');
    if (!t) return;
    const dd = t.dataset;
    if (dd.ixCo !== undefined) {
      if (e.metaKey || e.ctrlKey || e.shiftKey || e.button === 1) return;   // a new tab keeps the link
      e.preventDefault(); openCo(dd.ixCo); return;
    }
    e.preventDefault();
    if (dd.ixPage !== undefined) { setPage(dd.ixPage); return; }
    if (dd.ixSort !== undefined) {
      const [side, k] = dd.ixSort.split(':');
      if (!S.sort[side]) return;
      const so = S.sort[side];
      if (so.k === k) so.dir = so.dir === 'asc' ? 'desc' : 'asc';
      else { so.k = k; so.dir = (k === 'rank' || k === 'sym' || k === 'sector') ? 'asc' : 'desc'; }
      repaint();
    }
  }
  function onHash(e) {
    let h = location.hash;
    try { if (e && e.newURL) h = new URL(e.newURL).hash; } catch (err) { /* keep location.hash */ }
    const p = parseHash(h);
    if (!p) return;
    const changed = p.page !== S.page;
    S.page = p.page;
    if (state.tab !== TAB) switchTab(TAB);
    else if (changed) { render(); wrap.scrollTop = 0; }
  }
  /* the equity chart is drawn at the box's pixel width: re-draw it once a resize settles */
  let rzT = null;
  function onResize() {
    if (state.tab !== TAB || S.page !== 'backtest' || D.st !== 'ok') return;
    if (rzT) clearTimeout(rzT);
    rzT = setTimeout(() => { rzT = null; rerender(); }, 200);
  }
  /* the nav entry: ★ Tracked, after Model Picks (forward-scored records live there) */
  function navInstall() {
    if (document.querySelector('.nav-item[data-tab="' + TAB + '"]')) return;
    const picks = document.querySelector('.nav-dd-menu .nav-item[data-tab="picks"]');
    const menu = picks ? picks.parentNode : document.querySelector('.nav-dd-end .nav-dd-menu');
    if (!menu) return;
    const b = document.createElement('button');
    b.className = 'nav-item'; b.type = 'button'; b.setAttribute('role', 'menuitem'); b.dataset.tab = TAB;
    b.textContent = 'Intraday Ranker';
    b.dataset.tip = typeof tipShort === 'function' ? tipShort(DESC) : DESC;
    b.addEventListener('click', () => { S.page = 'summary'; switchTab(TAB); });
    if (picks && picks.nextSibling) menu.insertBefore(b, picks.nextSibling); else menu.appendChild(b);
  }

  /* ─────────── install: all of it, or none of it ─────────── */
  try {
    TABS[TAB] = { virtual: true, sources: [], build, custom, file: FILE, title: 'Intraday Ranker', desc: DESC,
      group: false, hasRvol: false, hasVal: false, hasWatchlist: false, noSector: true };
    wrap.addEventListener('click', onClick);
    wrap.addEventListener('mousemove', onMove);
    window.addEventListener('hashchange', onHash);
    window.addEventListener('resize', onResize);
    Object.assign(API, { installed: true, S, D, parseHash, hashOf, reload: () => load(true), ready: () => rerender() });
    window.__intraday = API;
  } catch (err) {
    try { delete TABS[TAB]; } catch (e) { /* frozen registry */ }
    try { wrap.removeEventListener('click', onClick); wrap.removeEventListener('mousemove', onMove); window.removeEventListener('hashchange', onHash); window.removeEventListener('resize', onResize); } catch (e) { /* nothing bound */ }
    API.installed = false;
    console.warn('intraday.js: install failed, nothing registered — ' + (err && err.message));
    return;
  }
  try { navInstall(); } catch (e) { console.warn('intraday.js: nav entry not added — ' + (e && e.message)); }

  /* deep link at boot: bootRoute() ran before this file and sent #intraday to Home — read the navigation entry */
  try {
    let h = typeof window.INTRADAY_BOOT_HASH === 'string' ? window.INTRADAY_BOOT_HASH : '';
    if (!h) { try { const nav = performance.getEntriesByType && performance.getEntriesByType('navigation')[0]; if (nav && nav.name) h = new URL(nav.name).hash; } catch (e) { /* no entry */ } }
    if (!/^#intraday([\/?]|$)/.test(h)) h = location.hash;
    const p = parseHash(h);
    if (p) { S.page = p.page; if (state.tab !== TAB) switchTab(TAB); }
  } catch (err) { console.warn('intraday.js: deep link ignored — ' + (err && err.message)); }
})();
