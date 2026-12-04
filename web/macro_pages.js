/* Macro face pages — the face-specific builders (2026-09-30).

   web/macro_insights.js owns the frame (page bar, routing, evidence page, the shared
   kit); this file registers what each face's Summary / board / stocks page shows:

     📊 Risk gauges   six flag tiles with their trigger, dip-odds bars, gauge levels
     💱 FX            your pairs, the USD cushion, what currencies did to each market;
                      the currency board and the pairs table each get a page of their own
     🛢 Commodities   the month's moves, what they map to in stocks, the futures board
     ₿ Crypto         the stocks that move with bitcoin, the weekend-gap monitor, the coins

   Like the frame, it measures nothing: every number is read from the insight feed or
   from the face's own data file (env). A builder that throws falls back to the frame's
   generic page, and without this file the frame still paints generic pages.
   Loaded after macro_insights.js. fmtRate / fxBoardHtml / fxNumChipsHtml / state are
   app.js globals resolved at call time. */
(function () {
  'use strict';
  const M = window.MacroInsights;
  if (!M || !M.kit || typeof M.register !== 'function') return;
  const K = M.kit, E = K.E, nil = K.nil, reg = M.register;
  const fin = v => typeof v === 'number' && isFinite(v);
  /* the board feeds (fx / commodities / crypto / macro .json) carry PERCENT units: 2.4 = +2.4% */
  const P = (v, d) => (fin(v) ? K.sgn(v, d === undefined ? 1 : d) + '%' : '—');
  const secHead = (title, hint, more) => `<header class="mi-sec-h"><span class="mi-c-t">${E(title)}</span>`
    + (hint ? `<span class="mi-c-u">${hint}</span>` : '') + (more ? `<span class="mi-c-more">${more}</span>` : '') + `</header>`;
  const colTip = (t, key) => { const c = ((t && t.columns) || []).find(x => x && x.key === key); return (c && c.tip) || ''; };
  const th = (label, tip, cls) => `<th class="${cls || ''}"${tip ? ` data-tip="${E(tip)}"` : ''}>${E(label)}</th>`;
  const top = b => K.callHtml(b.face, b.b, b.d, b.o) + K.equityHtml(b.face, b.b) + K.changedHtml(b.face, b.d);

  /* ======================= 📊 RISK GAUGES ======================= */
  const FLAG_SYM = { trend: 'SPX', vix: 'VIX', move: 'MOVE', curve: 'VIX/VIX3M' };   // instrument-board rows that chart a flag
  function flagTile(r, env, near) {
    const s = String(r.flag || r.key || '');
    const i = s.indexOf(':');
    const name = i > 0 ? s.slice(0, i) : s;
    const par = /\(([^()]*)\)\s*$/.exec(String(r.distance || ''));
    const dist = par ? par[1] : String(r.distance || '');
    const rows = (env && Array.isArray(env.rows)) ? env.rows : [];
    const row = rows.find(x => x && x.tv === r.input && !x.stale)
      || rows.find(x => x && FLAG_SYM[r.key] && x.symbol === FLAG_SYM[r.key] && !x.stale);
    const tm = r.typical_moves;
    let prox = '';
    if (!nil(tm)) {
      const t = Math.min(2, Math.abs(tm));                   // the ends of the track are two typical months away
      prox = `<span class="mi-prox"><i class="m${r.on ? ' on' : ''}" style="left:${(r.on ? 50 + t * 25 : 50 - t * 25).toFixed(1)}%"></i></span>`;
    }
    return K.tile({
      cls: 'mi-flag', tone: r.on ? 'warn' : '',
      k: `<span class="mi-fdot${r.on ? ' on' : ''}"></span>${E(name)}`
        + (r.on ? `<span class="mi-tagc on">on</span>` : r.key === near ? `<span class="mi-tagc">nearest</span>` : ''),
      v: `${E(K.num(r.value))}<small> vs ${E(K.num(r.trigger))}</small>`,
      spark: row ? K.spark(row.spark, { ref: r.trigger }) : '',
      meter: prox, s: E(K.cap(dist)),
      tip: `${s}. ${r.distance || ''}.`
        + (nil(tm) ? '' : ` That is ${K.n2(tm, 2)}× a typical month’s move away from the trigger — the marker under the number: left of the tick = off, right = on, the ends are two typical months away.`)
        + (row ? ` The line is the last ${(row.spark || []).length} daily closes from the instrument board; the dashed level is the trigger.` : ''),
    });
  }
  function oddsCard(face, b) {
    const ev = b.evidence || {};
    const terms = ((b.verdict || {}).terms || []).filter(t => t && ev[t.id] && ev[t.id].metric === 'rate_diff' && !nil(ev[t.id].mean) && !nil(ev[t.id].base));
    if (!terms.length) return '';
    const axis = Math.max(0.1, Math.ceil(Math.max.apply(null, terms.map(t => Math.max(ev[t.id].mean, ev[t.id].base, ev[t.id].base_raw || 0))) * 10) / 10);
    const line = (lab, v, cls, tip) => (nil(v) ? '' : `<div class="mi-odds-r" data-tip="${E(tip)}"><span class="l">${E(lab)}</span>${K.pbar(v, axis, cls)}<b>${E(K.n2(v * 100, 1))}%</b></div>`);
    const blocks = terms.map(t => {
      const e = ev[t.id];
      return `<div class="mi-odds"><div class="mi-odds-h"><b>${E(t.name)}</b>${K.labPill(e.label)}</div>`
        + line('days like this', e.mean, 'a', 'How often the dip followed on days that met this rule.')
        + line('vol-matched day', e.base, 'b', 'How often it followed on a day whose past-month volatility sat in the same third of history — the fair comparison for a book sized by ATR (average true range, the typical daily move).')
        + (!nil(e.base_raw) && e.base_raw !== e.base ? line('all days', e.base_raw, 'c', 'How often it followed on any day.') : '')
        + K.effect(e) + `</div>`;
    }).join('');
    const m = /dip>=(\d+(?:\.\d+)?)% within (\d+) sessions/.exec(String(ev[terms[0].id].target || ''));
    return K.card('Dip odds after days like today', `<div class="mi-odds-g">${blocks}</div>`, {
      hint: m ? `how often a fall of ${E(m[1])}% or more followed within ${E(m[2])} sessions` : E(ev[terms[0].id].target || ''),
      more: K.go('By volatility →', 'evidence', face + ':t:vol_matrix'),
    });
  }
  reg('gauges', 'summary', ctx => {
    const face = ctx.face, b = ctx.b, d = ctx.d, v = b.verdict || {};
    const ladder = K.tbl(b, 'flag_ladder');
    const rows = ladder ? ladder.rows : [];
    const onN = nil(v.count) ? rows.filter(r => r.on).length : v.count;
    const dots = rows.length ? `<span class="mi-dots" data-tip="${E(onN + ' of ' + rows.length + ' risk flags are on. Three or more is the stressed bucket.')}">`
      + rows.map(r => `<i class="${r.on ? 'on' : ''}"></i>`).join('') + `<b>${E(onN)}/${rows.length}</b></span>` : '';
    const near = (v.nearest_trigger || {}).flag;
    const flags = rows.length ? `<section class="mi-sec">`
      + secHead('The six risk flags', 'now vs its trigger · dashed line = the trigger · marker = distance in typical months', K.go('Flag table →', 'evidence', face + ':t:flag_ladder'))
      + `<div class="mi-tiles mi-tiles-flags">${rows.map(r => flagTile(r, ctx.env, near)).join('')}</div></section>` : '';
    /* M-025 regime read (2026-10-19): context only, grey by rule (never green or red, never a flag). Hidden
       unless the score is 'ok'. Caption per the card's condition C1: target, the VIX-leg caveat, the range. */
    const rm = b.regime_model;
    const regimeTile = (rm && rm.status === 'ok' && !nil(rm.p_riskoff_21d)) ? `<section class="mi-sec">`
      + secHead('Regime model (M-025) — context, not a flag',
                'P(risk-off within 21 sessions) · risk-off = SPY −5 % or VIX above its yearly 80th percentile · the skill is mostly the VIX leg (it is not a crash forecast) · historical range ≈ 7–59 % · conditions no platform cell', '')
      + `<div class="mi-tiles mi-tiles-s"><div class="mi-tile" data-tip="${E(rm.target || '')}">`
      + `<b>${E(Math.round(rm.p_riskoff_21d * 100))}%</b> <span class="muted">vs base ${E(Math.round(rm.base_rate * 100))}% · ${E(rm.champion || '')} · HMM state ${E(rm.state_label || '—')} (descriptive) · as of ${E(rm.as_of || '')}</span>`
      + `</div></div></section>` : '';
    return top({ face, b, d, o: { extra: dots } }) + flags + regimeTile
      + `<div class="mi-grid2"><div class="mi-col">${oddsCard(face, b)}`
      + K.levelsCard('Gauge levels against their own history', b.chips, { name: (c, nm) => E(nm.name) })
      + `</div>${K.actionsCard(face, b)}</div>`
      + K.findingsSection(face, b);
  });

  /* ======================= 💱 FX ======================= */
  const rate = v => (typeof fmtRate === 'function' ? fmtRate(v) : K.n2(v, 4));
  function pairTile(env, pair) {
    const r = ((env && env.rows) || []).find(x => x && x.pair === pair);
    if (!r) return '';
    return K.tile({
      k: E(pair) + (r.trend ? `<span class="mi-tagc">${E(r.trend)}</span>` : ''),
      v: E(rate(r.last)), spark: K.spark(r.spark),
      s: `1M <span class="${K.ink(r.chg1m)}">${E(P(r.chg1m))}</span> · YTD <span class="${K.ink(r.ytd)}">${E(P(r.ytd))}</span>`,
      tip: `${pair}: ${r.quote} per 1 ${r.base}, as of ${r.last_date || '?'}. 1 day ${P(r.chg1d)}, 1 month ${P(r.chg1m)}, 3 months ${P(r.chg3m)}, year to date ${P(r.ytd)}; ${fin(r.rng52w) ? 'at ' + K.n2(r.rng52w, 0) + '% of its 52-week range; ' : ''}the line is the last ${(r.spark || []).length} daily closes. Up = the ${r.base} strengthened.`,
    });
  }
  function fxTiles(b, env) {
    const out = [pairTile(env, 'USD/SGD'), pairTile(env, 'USD/INR'), pairTile(env, 'SGD/INR')];
    const row = (t, id) => (t ? t.rows.find(r => r && r.id === id) : null);
    const cu = K.tbl(b, 'fx_cushion'), hc = K.tbl(b, 'fx_hedge_cost'), tr = K.tbl(b, 'fx_translation');
    const c1 = row(cu, 'fx_cushion_sgd'), c2 = row(cu, 'fx_cushion_inr');
    if (c1 && !nil(c1.fx_move)) out.push(K.tile({
      tone: 'info', k: `USD cushion vs S$` + K.labPill(c1.label),
      v: `<span class="${K.ink(c1.fx_move)}">${E(K.pct(c1.fx_move, 1))}</span>`,
      s: `the dollar in SPY’s worst months` + (c2 && !nil(c2.fx_move) ? ` · vs ₹ <span class="${K.ink(c2.fx_move)}">${E(K.pct(c2.fx_move, 1))}</span>` : ''),
      tip: `In SPY’s worst 10% of months (${c1.span || ''}) the US dollar’s median move against the S$ was ${K.pct(c1.fx_move, 2)} (it rose in ${c1.hit_range || '?'} of them), so a ${K.pct(c1.spy_month, 1)} month in US$ was about ${K.pct(c1.spy_home, 1)} in S$`
        + (nil(c1.ratio) ? '' : ` — ${K.n2(c1.ratio, 2)}× as deep`) + '. A same-window hedge fact, not a forecast.',
    }));
    const h1 = row(hc, 'sgd'), h2 = row(hc, 'inr');
    if (h1 && !nil(h1.carry)) out.push(K.tile({
      k: 'Hedging US$ back to S$', v: `<span class="${K.ink(h1.carry)}">${E(K.pct(h1.carry, 1))}</span><small> a year</small>`,
      s: (nil(h1.per_100k) ? '' : `${h1.per_100k < 0 ? 'costs' : 'earns'} S$${E(Math.abs(Math.round(h1.per_100k)).toLocaleString('en-US'))} per S$100k`)
        + (h2 && !nil(h2.carry) ? ` · to ₹ <span class="${K.ink(h2.carry)}">${E(K.pct(h2.carry, 1))}</span>` : ''),
      tip: `Hedge carry from 3-month government bill yields: US ${K.n2((h1.us3m || 0) * 100, 2)}% vs Singapore ${K.n2((h1.home3m || 0) * 100, 2)}%. Negative = hedging the dollars costs that much a year; bank forward spreads come on top. Arithmetic, not a forecast.`,
    }));
    const big = tr ? tr.rows.find(r => r && !nil(r.fxeff_ytd)) : null;        // rows arrive ranked by the size of the currency effect
    if (big) out.push(K.tile({
      k: `Largest currency effect · ${E(String(big.market || '').split(' · ')[0])}`,
      v: `<span class="${K.ink(big.fxeff_ytd)}">${E(K.pct(big.fxeff_ytd, 1))}</span><small> YTD</small>`,
      s: `local ${E(K.pct(big.loc_ytd, 1))} → ${E(K.pct(big.sgd_ytd, 1))} in S$` + (nil(big.be_ytd) ? '' : ` · needs ${E(K.pct(big.be_ytd, 1))} to be flat`),
      tip: `${big.market}: ${K.pct(big.loc_ytd, 1)} year to date in local currency is ${K.pct(big.sgd_ytd, 1)} for a S$ holder; the currency leg alone is ${K.pct(big.fxeff_ytd, 1)} (the two legs compound, they do not add). It needs ${K.pct(big.be_ytd, 1)} of local return this year just to be flat in S$. Arithmetic, not a forecast.`,
    }));
    /* the dollar index and the rarest move are in the call line and the currency rows below */
    return out.join('');
  }
  function translationCard(face, b) {
    const t = K.tbl(b, 'fx_translation');
    if (!t) return '';
    const rows = t.rows.filter(r => r && !nil(r.loc_ytd) && !nil(r.sgd_ytd));
    if (!rows.length) return '';
    const max = Math.max.apply(null, rows.map(r => Math.abs(r.fxeff_ytd || 0))) || 1;
    const cell = v => `<span class="${K.ink(v)}">${E(K.pct(v, 1))}</span>`;
    const body = rows.map(r => {
      const p = String(r.market || '').split(' · ');
      return `<tr><td><b>${E(p[0])}</b>${p[1] ? ` <span class="muted">${E(p[1])}</span>` : ''}</td>`
        + `<td class="num">${cell(r.loc_ytd)}</td><td class="num">${cell(r.sgd_ytd)}</td>`
        + `<td class="mi-barcell">${K.sbar(r.fxeff_ytd, max)}<span class="mi-barv">${cell(r.fxeff_ytd)}</span></td>`
        + `<td class="num">${E(K.pct(r.be_ytd, 1))}</td></tr>`;        // a hurdle, not a gain: plain ink
    }).join('');
    const head = th('Market', '') + th('Local YTD', colTip(t, 'loc_ytd') || 'Year-to-date return of the index in its own currency.', 'num')
      + th('In S$', colTip(t, 'sgd_ytd') || 'The same return for a holder who counts in Singapore dollars.', 'num')
      + th('Currency effect', colTip(t, 'fxeff_ytd') || 'What the currency leg alone added or took away for a S$ holder, year to date.')
      + th('To be flat in S$', colTip(t, 'be_ytd') || 'The local return the market needs this year for a S$ holder to break even.', 'num');
    return K.card('What currencies did to your markets', `<div class="mi-tbl-wrap"><table class="mi-table mi-table-w"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`, {
      hint: 'year to date, for a S$ holder · arithmetic, not a forecast', cls: 'mi-c-flush',
      more: K.go('1M · 3M · 12M and ₹ →', 'evidence', face + ':t:fx_translation'),
    });
  }
  const fxMoveName = (c, nm) => {
    const m = /^([A-Z]{3}) vs USD, 3-month move$/.exec(nm.name);
    if (m) return `<b>${E(m[1])}</b> <span class="muted">${E(nm.def)}</span>`;
    return E(nm.name.replace(/,\s*3-month move$/, ''));
  };
  reg('fx', 'summary', ctx => {
    const face = ctx.face, b = ctx.b, d = ctx.d;
    const tiles = fxTiles(b, ctx.env);
    return top({ face, b, d }) + (tiles ? `<div class="mi-tiles">${tiles}</div>` : '')
      + `<div class="mi-grid2">${translationCard(face, b)}${K.actionsCard(face, b)}</div>`
      + K.findingsSection(face, b)
      + K.levelsCard('Currencies: 3-month move against the US dollar', b.chips,
        { name: fxMoveName, hint: 'marker = percentile of its own 3-month moves · + = that currency strengthened', more: K.go('Currency board →', 'board') });
  });

  /* the board's own "vs board" column, as tiles. Mirrors fxBoardHtml in app.js: the
     HKD and DKK pegs and CNH (the offshore twin of CNY) stay out of every average. */
  function fxVsBoard(env, H) {
    const b = env && env.board;
    if (!b || !b.matrix || !Array.isArray(b.codes)) return [];
    const PEG = ['HKD', 'DKK', 'CNH'];
    return b.codes.map(base => {
      const ch = [];
      b.codes.forEach(q => {
        if (q === base || PEG.indexOf(q) >= 0) return;
        const cell = (b.matrix[base] || {})[q];
        if (!cell) return;
        const c = (cell.chg && typeof cell.chg === 'object') ? cell.chg[H] : cell.chg;
        if (fin(c)) ch.push(c);
      });
      return ch.length ? { code: base, avg: ch.reduce((a, c) => a + c, 0) / ch.length, up: ch.filter(c => c > 0).length, n: ch.length } : null;
    }).filter(Boolean);
  }
  reg('fx', 'board', ctx => {
    const env = ctx.env, bd = env.board;
    let tiles = '', H = '';
    if (bd && Array.isArray(bd.codes)) {
      const hs = bd.horizons || ['1D'];
      H = (typeof state !== 'undefined' && state && hs.indexOf(state.macroHorizon) >= 0) ? state.macroHorizon : hs[0];
      const st = fxVsBoard(env, H);
      if (st.length) {
        const by = st.slice().sort((a, c) => c.avg - a.avg);
        const one = (lab, x) => (x ? K.tile({
          k: E(lab), v: `${E(x.code)} <span class="${Math.abs(x.avg) < 0.005 ? '' : K.ink(x.avg)}">${E(Math.abs(x.avg) < 0.005 ? '0.0%' : P(x.avg))}</span>`,
          s: `stronger against ${E(x.up)} of ${E(x.n)}`,
          tip: `${x.code} moved ${P(x.avg, 2)} on average against the other ${x.n} currencies over ${H} (equal-weighted; the HKD and DKK pegs and CNH are left out) — stronger against ${x.up} of them. The same number as the “vs board” column at the far right of its row.`,
        }) : '');
        const pick = c => st.find(x => x.code === c);
        tiles = `<div class="mi-tiles mi-tiles-s">` + one(`Strongest vs board · ${H}`, by[0]) + one(`Weakest vs board · ${H}`, by[by.length - 1])
          + one(`Singapore dollar · ${H}`, pick('SGD')) + one(`Indian rupee · ${H}`, pick('INR')) + one(`US dollar · ${H}`, pick('USD')) + `</div>`;
      }
    }
    /* this page IS the board, so the toolbar's old hide-the-board switch does not apply here */
    let board = '';
    const had = (typeof state !== 'undefined' && state) ? state.fxBoardHidden : false;
    try {
      if (had) state.fxBoardHidden = false;
      board = typeof fxBoardHtml === 'function' ? fxBoardHtml(env) : ctx.legacy();
    } finally { if (had) state.fxBoardHidden = had; }
    return tiles
      + `<p class="mi-hint">Read a row left to right: each cell prices 1 unit of the row currency in the column currency, and green means the row currency strengthened over ${E(H || 'the window')}. The far-right column averages the row. Click a rate for its chart.</p>`
      + board;
  });
  reg('fx', 'pairs', ctx => {
    const env = ctx.env;
    const N = (typeof state !== 'undefined' && state && state.fxNum) || 'USD';
    const chips = typeof fxNumChipsHtml === 'function' ? fxNumChipsHtml(env) : ctx.legacy();
    return `<div class="mi-row">${chips}<p class="mi-hint">Every row is quoted ${E(N)}-first, so one rule reads the table: green = ${E(N)} strengthened, red = the other currency did. Only the USD view is tradeable at a broker.</p></div>`;
  });

  /* ======================= 🛢 COMMODITIES ======================= */
  /* one row per exposure: the driver's month, and what it implies vs what happened */
  function txCard(title, t, o) {
    o = o || {};
    const rows = (o.limit ? t.rows.slice(0, o.limit) : t.rows).filter(Boolean);
    if (!rows.length) return '';
    const max = Math.max.apply(null, t.rows.map(r => Math.max(Math.abs(r.implied || 0), Math.abs(r.actual || 0)))) || 1;
    const cell = v => `<b class="${K.ink(v)}">${E(K.pct(v, 1))}</b>`;
    const body = rows.map(r => {
      const tick = r.private === true && /^[A-Z0-9.]{1,8}$/.test(String(r.exposure || ''));
      return `<tr><td>${tick ? K.tickerCell(r.exposure) : `<b>${E(r.exposure || '')}</b>`}${r.private && !t.private ? K.PRIV : ''}`
        + `<span class="mi-sub">vs ${E(r.vs || 'its market')}${r.lists ? ' · ' + E(r.lists) : ''}</span></td>`
        + `<td>${E(r.driver || '')} <span class="${K.ink(r.driver_1m)}">${E(K.pct(r.driver_1m, 1))}</span>`
        + `<span class="mi-sub" data-tip="${E('Beta after the market: the stock’s same-week move per 1% in the commodity, once its own market is taken out. 95% range ' + (r.ci || '?') + '; first / second half of history ' + (r.halves || '?') + '.')}">β ${E(K.n2(r.beta, 2))} ${E(r.ci || '')}</span></td>`
        + `<td class="mi-barcell"><div class="mi-pair"><span class="l">implied</span>${K.sbar(r.implied, max, 'hol')}${cell(r.implied)}</div>`
        + `<div class="mi-pair"><span class="l">actual</span>${K.sbar(r.actual, max)}${cell(r.actual)}</div></td>`
        + `<td class="num"><span class="${K.ink(r.gap)}">${E(K.pct(r.gap, 1))}</span></td>`
        + `<td>${r.label ? K.labPill(r.label) : ''}</td></tr>`;
    }).join('');
    const head = th('Exposure', colTip(t, 'exposure')) + th('Driver · its month', colTip(t, 'driver_1m'))
      + th('Implied vs actual, after the market', 'Implied = the commodity’s month × the measured beta. Actual = what the stock did over the same month beyond its own market. Co-movement, not a forecast.')
      + th('Gap', colTip(t, 'gap') || 'Actual minus implied: the part of the month the commodity does not explain.', 'num') + th('Basis', colTip(t, 'label'));
    const more = o.limit && t.rows.length > o.limit ? K.go(`All ${t.rows.length} →`, 'stocks') : (o.more || '');
    return K.card(title, `<div class="mi-tbl-wrap"><table class="mi-table mi-table-w">`
      + `<thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>` + (o.note !== false && t.note ? K.how(E(t.note), 'Notes on this table', 'note:' + t.id) : ''),
      { hint: (o.hint || 'same-week co-movement, not a forecast') + (t.private ? K.PRIV : ''), more, cls: 'mi-c-flush' });
  }
  reg('commodities', 'summary', ctx => {
    const face = ctx.face, b = ctx.b, d = ctx.d;
    const chips = (b.chips || []).filter(Boolean);
    const tiles = chips.filter(K.chipIsMove).concat(chips.filter(c => !K.chipIsMove(c))).map(c => K.chipTile(c)).join('');
    const tx = K.tbl(b, 'cm_transmission'), own = K.tbl(b, 'cm_transmission_owner');
    const left = tx ? txCard('What this month’s moves map to', tx, { limit: 7, note: false, more: K.go(own ? `Your ${own.rows.length} names →` : 'Stock exposure →', 'stocks') }) : '';
    return top({ face, b, d }) + (tiles ? `<div class="mi-tiles">${tiles}</div>` : '')
      + `<div class="mi-grid2">${left}${K.actionsCard(face, b)}</div>`
      + K.findingsSection(face, b);
  });
  reg('commodities', 'stocks', ctx => {
    const b = ctx.b;
    const tx = K.tbl(b, 'cm_transmission'), own = K.tbl(b, 'cm_transmission_owner'), ovx = K.tbl(b, 'cm_ovx_dip_odds');
    const html = (own ? txCard(own.title || 'Your names with a material commodity beta', own, { hint: 'your watchlists and picks, screened for a stable commodity beta' }) : '')
      + (tx ? txCard(tx.title || 'Evidence baskets', tx, {}) : '')
      + (ovx ? K.slimTable(ovx.title, ovx, { bars: { odds_high: 'pos', odds_all: 'pos' }, plain: ['diff', 'vm_diff'], hint: 'dip odds, never a size multiplier' }) : '');
    return html || `<div class="mi-wait">No exposure tables in the feed for this face.</div>`;
  });
  reg('commodities', 'board', ctx => {
    const env = ctx.env, rows = Array.isArray(env.rows) ? env.rows : [];
    if (!rows.length) return ctx.legacy();
    const st = r => r.curve_state || (r.term && r.term.state) || null;
    const withCurve = rows.filter(st), back = withCurve.filter(r => st(r) === 'backwardation');
    const sp = rows.filter(r => r.term && fin(r.term.basis_pct));
    const tight = sp.length ? sp.reduce((a, c) => (c.term.basis_pct < a.term.basis_pct ? c : a)) : null;
    const loose = sp.length ? sp.reduce((a, c) => (c.term.basis_pct > a.term.basis_pct ? c : a)) : null;
    const legs = r => (((r.term || {}).front || {}).contract || '?') + ' → ' + (((r.term || {}).cmp || {}).contract || '?');
    const cc = (env.cross_check || []).filter(c => c && fin(c.divergence_pct));
    const worst = cc.length ? cc.reduce((a, c) => (Math.abs(c.divergence_pct) > Math.abs(a.divergence_pct) ? c : a)) : null;
    const spread = (lab, r, tip) => K.tile({
      k: E(lab), v: `<span>${E(P(r.term.basis_pct))}</span>`, s: `<b>${E(r.label || r.root || '')}</b> · ${E(legs(r))}`,
      tip: `${r.label}: the ${((r.term.cmp || {}).contract) || 'later'} contract settled ${K.n2(Math.abs(r.term.basis_pct), 1)}% ${r.term.basis_pct < 0 ? 'below' : 'above'} ${((r.term.front || {}).contract) || 'the front'}. ${tip} Spread = later contract ÷ front − 1, not annualised.`,
    });
    const tiles = [
      withCurve.length ? K.tile({
        k: 'Curves in backwardation', v: `${E(back.length)}<small> of ${E(withCurve.length)}</small>`, meter: K.pbar(back.length, withCurve.length),
        s: 'later contract cheaper than the front',
        tip: 'Backwardation = the later contract is cheaper than the front, usually a tight physical market: rolling a long position moves into a cheaper contract, so the roll pays. Contango is the reverse and the roll costs.',
      }) : '',
      tight && tight.term.basis_pct < 0 ? spread('Steepest backwardation', tight, 'Rolling a long position here moves into a cheaper contract, so the roll adds to return.') : '',
      loose && loose.term.basis_pct > 0 ? spread('Steepest contango', loose, 'Rolling a long position here moves into a dearer contract, so the roll subtracts from return.') : '',
      worst ? K.tile({
        tone: worst.within_gate === false ? 'warn' : '', k: 'Spot cross-check',
        v: `${E(K.n2(Math.abs(worst.divergence_pct), 2))}%`,
        s: `widest gap: <b>${E(worst.root || '')}</b> · ${worst.within_gate === true ? 'inside' : worst.within_gate === false ? 'OUTSIDE' : 'not tested against'} the ${E(K.n2(worst.gate_pct || 2, 0))}% gate`,
        tip: 'Gold, silver and WTI settles are compared with TradingView spot on the same session; a gap beyond the gate means the contract price on this board should not be trusted.' + (worst.note ? ' ' + worst.note : ''),
      }) : '',
      K.tile({ k: 'Settled session', v: E(env.session_date || env.as_of || '—'), s: 'closes of the most-traded contract, never a live print' }),
    ].join('');
    return `<div class="mi-tiles mi-tiles-s">${tiles}</div>` + K.how(ctx.legacy(), 'How to read this board', ctx.face + ':how');
  });

  /* ======================= ₿ CRYPTO ======================= */
  function weekendCard(face, b) {
    const w = b.weekend_gap;
    if (!w || typeof w !== 'object') return '';
    const armed = !!w.armed;
    const f = (b.findings || []).find(x => x && /wknd|weekend/i.test(x.id || ''));
    const trig = f ? /trigger is (\d+(?:\.\d+)?)%/.exec(String(f.today || '')) : null;      // the engine states its own trigger
    const share = (fin(w.armed_weekends_12m) && fin(w.weekends_12m) && w.weekends_12m > 0) ? w.armed_weekends_12m / w.weekends_12m : null;
    const outs = (Array.isArray(w.outcomes) ? w.outcomes : []).filter(x => x && x.ticker).map(x =>
      `<span class="mi-wk-o${armed ? (x.same_side ? ' ok' : ' no') : ''}" data-tip="${E(x.ticker + ' opened ' + K.pct(x.gap, 1) + ' on Monday ' + (w.monday || '') + (armed ? (x.same_side ? ', on bitcoin’s side.' : ', against bitcoin’s side.') : '. The monitor was not armed, so no call was made.'))}">`
      + `${K.tickerCell(x.ticker)} <b class="${K.ink(x.gap)}">${E(K.pct(x.gap, 1))}</b></span>`).join('');
    const names = (lab, a, tip) => (Array.isArray(a) && a.length ? `<div class="mi-wk-l" data-tip="${E(tip)}"><span class="mi-k">${E(lab)}</span>${a.map(x => `<span class="mi-tagc">${E(x)}</span>`).join('')}</div>` : '');
    const body = `<div class="mi-wk"><div class="mi-wk-top">`
      + `<span class="mi-wk-state${armed ? ' on' : ''}">${armed ? 'Armed' : 'Not armed'}</span>`
      + `<div class="mi-wk-mv"><span class="mi-k">Bitcoin, last weekend</span><b class="${K.ink(w.btc_move)}">${E(K.pct(w.btc_move, 1))}</b>`
      + (trig && fin(w.btc_move) ? K.pbar(Math.abs(w.btc_move) * 100, parseFloat(trig[1]), armed ? 'warn' : '') + `<span class="muted">trigger ${E(trig[1])}%</span>` : '')
      + `<span class="muted">${E((w.friday || '?') + ' → ' + (w.sunday || '?'))}</span></div>`
      + (share === null ? '' : `<div class="mi-wk-mv"><span class="mi-k">Armed in the last 12 months</span><b>${E(w.armed_weekends_12m)}<small> of ${E(w.weekends_12m)} weekends</small></b>${K.pbar(share, 1)}</div>`)
      + `</div>`
      + (outs ? `<div class="mi-wk-l"><span class="mi-k">Monday ${E(w.monday || '')} opens</span>${outs}</div>` : '')
      + names('Direction validated for', w.validated_sign, 'On an armed Monday these open on bitcoin’s side more often than chance (validated).')
      + names('Bigger gap validated for', w.validated_size, 'On an armed Monday these open with about twice their usual gap (validated).')
      + `</div>`;
    return K.card('Weekend gap monitor', body, {
      hint: 'checked before Monday’s US open', more: f ? K.go('The rule →', 'evidence', face + ':f:' + f.id) : '',
      tip: 'When bitcoin moves sharply between Friday’s and Sunday’s close, the crypto-linked stocks tend to open on its side on Monday with about twice the usual gap. The monitor arms when the weekend move passes the trigger.',
    });
  }
  function expCard(title, t, o) {
    o = o || {};
    const rows = (o.limit ? t.rows.slice(0, o.limit) : t.rows).filter(Boolean);
    if (!rows.length) return '';
    const max = Math.max.apply(null, t.rows.map(r => Math.abs(r.beta_btc || 0))) || 1;
    const body = rows.map((r, i) => `<tr><td class="num muted">${E(nil(r.rank) ? i + 1 : r.rank)}</td>`
      + `<td>${K.tickerCell(r.ticker)}${r.private && !t.private ? K.PRIV : ''} <span class="muted">${E(r.group || r.source || '')}</span></td>`
      + `<td class="mi-barcell">${K.pbar(Math.abs(r.beta_btc || 0), max)}<b class="mi-barv">${E(nil(r.beta_btc) ? '—' : K.n2(r.beta_btc, 2))}</b></td>`
      + `<td class="num"><span class="${K.ink(r.if_btc_m10)}">${E(K.pct(r.if_btc_m10, 1))}</span></td>`
      + `<td class="num"><span class="${K.ink(r.r21)}">${E(K.pct(r.r21, 1))}</span></td>`
      + `<td><span class="mi-tagc">${E(r.regime || '')}</span></td></tr>`).join('');
    const head = th('#', '', 'num') + th('Stock', colTip(t, 'ticker')) + th('Beta to bitcoin', colTip(t, 'beta_btc') || 'The stock’s weekly move per 1% weekly move in bitcoin.')
      + th('If BTC −10%', colTip(t, 'if_btc_m10') || 'Beta × −10%: illustrative, not a forecast.', 'num') + th('1M', colTip(t, 'r21'), 'num') + th('Led by', colTip(t, 'regime'));
    const more = o.limit && t.rows.length > o.limit ? K.go(`All ${t.rows.length} →`, 'stocks') : '';
    return K.card(title, `<div class="mi-tbl-wrap"><table class="mi-table mi-table-w"><thead><tr>${head}</tr></thead><tbody>${body}</tbody></table></div>`,
      { hint: (o.hint || 'weekly returns, 52 weeks') + (t.private ? K.PRIV : ''), more, cls: 'mi-c-flush' });
  }
  reg('crypto', 'summary', ctx => {
    const face = ctx.face, b = ctx.b, d = ctx.d;
    const tiles = (b.chips || []).filter(Boolean).map(c => K.chipTile(c)).join('');
    const ex = K.tbl(b, 'cr_exposure');
    const left = ex ? expCard('Stocks that move with bitcoin', ex, { limit: 8 }) : '';
    return top({ face, b, d }) + (tiles ? `<div class="mi-tiles">${tiles}</div>` : '')
      + `<div class="mi-grid2"><div class="mi-col">${left}${weekendCard(face, b)}</div>${K.actionsCard(face, b)}</div>`
      + K.findingsSection(face, b);
  });
  reg('crypto', 'stocks', ctx => {
    const face = ctx.face, b = ctx.b;
    const ex = K.tbl(b, 'cr_exposure'), own = K.tbl(b, 'cr_exposure_owner');
    const bars = { beta_btc: 'pos' };
    const html = (own ? K.slimTable(own.title, own, { bars, hint: 'your watchlists and picks, screened for a bitcoin link' }) : '')
      + (ex ? K.slimTable(ex.title, ex, { bars, hint: 'ranked by beta to bitcoin' }) : '')
      + weekendCard(face, b);
    return html || `<div class="mi-wait">No exposure tables in the feed for this face.</div>`;
  });
  reg('crypto', 'board', ctx => {
    const env = ctx.env, c = env.composite || {};
    if (!c.n) return ctx.legacy();
    const br = env.breadth || {}, dom = env.dominance || {};
    const lad = [['chg_1d', '1D'], ['chg_1w', '1W'], ['chg_1m', '1M'], ['chg_3m', '3M'], ['chg_ytd', 'YTD']].filter(x => fin(c[x[0]]))
      .map(x => `<span class="mi-lad"><i>${x[1]}</i><b class="${K.ink(c[x[0]])}">${E(P(c[x[0]]))}</b></span>`).join('');
    const tiles = [
      K.tile({
        cls: 'mi-tile-w', k: `Cap-weighted composite · ${E(c.n)} coins`, v: `$${E(K.n2((c.total_cap_usd || 0) / 1e12, 2))}T`,
        s: `<span class="mi-lads">${lad}</span>`,
        tip: 'One row per coin, weighted by market value (price × coins in circulation), so the composite is mostly bitcoin. Stablecoins, gold tokens and wrapped or staked copies are left out.',
      }),
      fin(env.btc_dominance_pct) ? K.tile({
        k: 'Bitcoin dominance', v: `${E(K.n2(env.btc_dominance_pct, 1))}%`, meter: K.pbar(env.btc_dominance_pct, 100),
        s: fin(dom.btc_d_chg_1m_pts) ? `<span class="${K.ink(dom.btc_d_chg_1m_pts)}">${E(K.sgn(dom.btc_d_chg_1m_pts, 2))} pt</span> in 1M` : '',
        tip: (env.btc_dominance_label || 'Bitcoin’s share of the value of the top coins') + '. Rising dominance in a falling market is risk leaving the speculative tail first.',
      }) : '',
      fin(br.median_chg_1w) ? K.tile({
        k: 'Median coin · 1W', v: `<span class="${K.ink(br.median_chg_1w)}">${E(P(br.median_chg_1w))}</span>`,
        s: fin(c.chg_1w) ? (br.median_chg_1w > c.chg_1w ? 'smaller coins led the composite' : 'bitcoin and the largest coins led') : '',
        tip: 'What the typical coin did over the week, next to the cap-weighted composite: a median above the composite means the smaller coins led.',
      }) : '',
      fin(br.up_pct_1w) ? K.tile({
        k: 'Coins up · 1W', v: `${E(K.n2(br.up_pct_1w, 1))}%`, meter: K.pbar(br.up_pct_1w, 100),
        s: fin(br.up_pct_1m) ? `over 1M: ${E(K.n2(br.up_pct_1m, 1))}%` : '', tip: 'Share of the composite’s coins that are up over the window.',
      }) : '',
      fin(br.beat_btc_pct_1m) ? K.tile({
        k: 'Beat bitcoin · 1M', v: `${E(K.n2(br.beat_btc_pct_1m, 1))}%`, meter: K.pbar(br.beat_btc_pct_1m, 100),
        s: 'share of coins ahead of bitcoin', tip: 'Share of the composite’s coins that beat bitcoin over the last month (bitcoin itself excluded).',
      }) : '',
    ].join('');
    const snap = String(env.fetched_at_utc || '').replace('T', ' ').replace('Z', ' UTC');
    return `<div class="mi-tiles mi-tiles-s">${tiles}</div>`
      + `<p class="mi-hint">A snapshot, not a close${snap ? `: taken ${E(snap)}` : ''} — this market never shuts.</p>`
      + K.how(ctx.legacy(), 'How this board is built', ctx.face + ':how');
  });
})();
