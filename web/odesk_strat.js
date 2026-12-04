/* odesk_strat.js — Options Desk, STRATEGY page + pricing (2026-10-23). Loaded before odesk.js; registers everything on
   window.ODESK_S (the only global). Black-Scholes per leg (iv in vol points, r in percent, theta per calendar day, vega per
   vol point), a position valuer over price × days with an IV shift, the payoff lines (today / halfway / expiry), the P&L
   grid for CVW (heat map, 3D), a model probability of profit, the ENTRY CARD (legs with bid/ask/mid from the banked chain,
   start / worst limit, buying power, max loss/gain, breakevens, greeks of the position), IBKR steps, management rules and
   the plain-English dictionary of structures. Numbers from the nightly engine (p_emp, edge_pp, ev_on_risk, max_loss…) are
   shown as the engine wrote them; the what-if sliders only move the lines drawn here. Nothing here is a fair value. */
(function () {
  'use strict';
  if (window.ODESK_S) return;
  const fin = v => typeof v === 'number' && isFinite(v);
  const num = v => (v === null || v === undefined || v === '' ? null : (isFinite(+v) ? +v : null));   // +null is 0: never read a missing field as zero
  const X = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const MULT = 100;
  const $$ = (v, dp) => (!fin(v) ? '—' : (v < 0 ? '−' : '') + '$' + Math.abs(v).toLocaleString('en-US', { minimumFractionDigits: dp === undefined ? 2 : dp, maximumFractionDigits: dp === undefined ? 2 : dp }));
  const n1 = v => (fin(v) ? (Math.abs(v) >= 100 ? v.toFixed(0) : v.toFixed(1)) : '—');
  const pct = (v, dp) => (fin(v) ? v.toFixed(dp === undefined ? 1 : dp) + '%' : '—');
  const sgn = (v, dp) => (!fin(v) ? '—' : (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v).toFixed(dp === undefined ? 1 : dp));

  /* ═══ Black-Scholes ═══ */
  function ncdf(x) { const t = 1 / (1 + 0.2316419 * Math.abs(x)); const d = 0.3989423 * Math.exp(-x * x / 2); let p = d * t * (0.3193815 + t * (-0.3565638 + t * (1.781478 + t * (-1.821256 + t * 1.330274)))); return x > 0 ? 1 - p : p; }
  const npdf = x => Math.exp(-x * x / 2) / 2.5066282746;
  /* right 'C'|'P', S spot, K strike, iv vol points (33.6), T years, r percent → {price, delta, gamma, theta(/day), vega(/pt)} */
  function bs(right, S, K, iv, T, r) {
    if (!fin(S) || !fin(K) || S <= 0 || K <= 0) return null;
    if (fin(iv) && iv > 0 && iv < 3) iv *= 100;   // a banked fraction (0.49) → vol points (49)
    const rr = (fin(r) ? r : 4) / 100, v = Math.max((fin(iv) ? iv : 30) / 100, 0.0001);
    if (!fin(T) || T <= 0) { const intr = right === 'C' ? Math.max(S - K, 0) : Math.max(K - S, 0); return { price: intr, delta: right === 'C' ? (S > K ? 1 : 0) : (S < K ? -1 : 0), gamma: 0, theta: 0, vega: 0 }; }
    const sq = Math.sqrt(T), d1 = (Math.log(S / K) + (rr + v * v / 2) * T) / (v * sq), d2 = d1 - v * sq, df = Math.exp(-rr * T);
    const pd = npdf(d1), gamma = pd / (S * v * sq), vega = S * pd * sq / 100;
    if (right === 'C') { const price = S * ncdf(d1) - K * df * ncdf(d2); return { price, delta: ncdf(d1), gamma, theta: (-(S * pd * v) / (2 * sq) - rr * K * df * ncdf(d2)) / 365, vega }; }
    const price = K * df * ncdf(-d2) - S * ncdf(-d1);
    return { price, delta: ncdf(d1) - 1, gamma, theta: (-(S * pd * v) / (2 * sq) + rr * K * df * ncdf(-d2)) / 365, vega };
  }

  /* ═══ legs ═══  normalised: {right 'C'|'P'|'S', strike, dte, expiry, qty (signed: + long / − short), price, iv} */
  function legsOf(row) {
    let L = row && row.legs;
    if (typeof L === 'string') { try { L = JSON.parse(L.replace(/'/g, '"').replace(/\bNone\b/g, 'null').replace(/\bTrue\b/g, 'true').replace(/\bFalse\b/g, 'false')); } catch (e) { L = null; } }
    if (!Array.isArray(L)) return [];
    return L.map(l => {
      const side = String(l.side || '').toUpperCase();
      const q = fin(num(l.qty)) ? num(l.qty) : 1;
      const sign = side ? (side === 'SELL' || side === 'S' || side === 'SHORT' ? -1 : 1) : (q < 0 ? -1 : 1);
      return { right: String(l.right || l.type || 'C').toUpperCase().charAt(0), strike: fin(num(l.strike)) ? num(l.strike) : null,
        dte: fin(num(l.dte)) ? num(l.dte) : (fin(num(row.dte)) ? num(row.dte) : null), expiry: l.expiry || row.expiry || null,
        qty: sign * Math.abs(q), price: fin(num(l.price)) ? num(l.price) : (fin(num(l.px)) ? num(l.px) : null), iv: fin(num(l.iv)) ? num(l.iv) : null };
    }).filter(l => l.right === 'S' || fin(l.strike));
  }
  /* value of one lot at spot S after t days, iv shifted by dv vol points (stock legs = 100 shares) */
  function value(legs, S, t, r, dv, ivRef) {
    let v = 0;
    for (const l of legs) {
      if (l.right === 'S') { v += l.qty * S * MULT; continue; }
      const left = Math.max((fin(l.dte) ? l.dte : 0) - t, 0);
      const iv = (fin(l.iv) ? l.iv : (fin(ivRef) ? ivRef : 30)) + (dv || 0);
      const g = bs(l.right, S, l.strike, Math.max(iv, 1), left / 365, r);
      if (g) v += l.qty * g.price * MULT;
    }
    return v;
  }
  function entryCost(legs, S) {   // $ paid (+) or received (−) per lot at the banked prices
    let c = 0;
    for (const l of legs) c += l.qty * (l.right === 'S' ? S : (fin(l.price) ? l.price : 0)) * MULT;
    return c;
  }
  function posGreeks(legs, S, r, dv, ivRef) {
    const g = { delta: 0, gamma: 0, theta: 0, vega: 0 };
    for (const l of legs) {
      if (l.right === 'S') { g.delta += l.qty * MULT; continue; }
      const iv = (fin(l.iv) ? l.iv : (fin(ivRef) ? ivRef : 30)) + (dv || 0);
      const b = bs(l.right, S, l.strike, Math.max(iv, 1), Math.max(l.dte || 0, 0) / 365, r);
      if (!b) continue;
      g.delta += l.qty * b.delta * MULT; g.gamma += l.qty * b.gamma * MULT; g.theta += l.qty * b.theta * MULT; g.vega += l.qty * b.vega * MULT;
    }
    return g;
  }
  /* implied vol from a leg's entry mid (bisection, vol points); null when the price is outside the no-arbitrage band */
  function impliedVol(right, S, K, price, T, r) {
    if (!fin(price) || price <= 0 || !fin(T) || T <= 0) return null;
    let lo = 3, hi = 400, plo = bs(right, S, K, lo, T, r), phi = bs(right, S, K, hi, T, r);   // lo = 3 vol points: below 3, bs() reads a fraction
    if (!plo || !phi || price < plo.price || price > phi.price) return null;
    for (let i = 0; i < 40; i++) { const mid = (lo + hi) / 2, pm = bs(right, S, K, mid, T, r); if (!pm) return null; if (pm.price > price) hi = mid; else lo = mid; }
    return +((lo + hi) / 2).toFixed(2);
  }
  /* the board's stored leg IV differs from the vol implied by its own mid by a median 7% (lane w1-options): price every
     leg at the vol that reprices its entry mid, so the "today" line passes through zero at spot by construction */
  function calibrate(legs, S, r) {
    for (const l of legs) { if (l.right === 'S' || !fin(l.price) || !fin(l.strike)) continue; const iv = impliedVol(l.right, S, l.strike, l.price, Math.max(l.dte || 0, 0) / 365, r); if (fin(iv)) { l.iv_banked = l.iv; l.iv = iv; } }
    return legs;
  }
  function horizon(legs, row) { let d = 0; for (const l of legs) if (fin(l.dte)) d = Math.max(d, l.dte); return d || (fin(num(row.dte)) ? num(row.dte) : 30); }
  function priceGrid(S, n, range) { const out = []; for (let i = 0; i < n; i++) out.push(+(S * (1 - range + 2 * range * i / (n - 1))).toFixed(2)); return out; }
  /* P&L grid for CVW: x = price, y = days elapsed, z = P&L per lot */
  function pnlGrid(legs, S, r, o) {
    o = o || {};
    const H = horizon(legs, o.row || {}), ent = entryCost(legs, S), xs = priceGrid(S, o.nPrice || 41, o.range || 0.3);
    const nd = Math.min(H, o.nDays || 16), ys = []; for (let i = 0; i <= nd; i++) ys.push(Math.round(H * i / nd));
    const z = ys.map(t => xs.map(p => +(value(legs, p, t, r, o.dv, o.ivRef) - ent).toFixed(0)));
    return { x: xs, y: ys, z, xLabel: 'Price at the time', yLabel: 'Days elapsed', zLabel: 'P&L / lot $', diverging: true, zCenter: 0,
      xFmt: v => '$' + (v >= 100 ? v.toFixed(0) : v.toFixed(1)), yFmt: v => v + 'd', zFmt: v => (v < 0 ? '−' : '') + '$' + Math.abs(v).toFixed(0) };
  }
  function payoffLines(legs, S, r, o) {
    o = o || {};
    const H = horizon(legs, o.row || {}), ent = entryCost(legs, S), xs = priceGrid(S, o.nPrice || 81, o.range || 0.3);
    const t0 = Math.min(o.day || 0, H), th = Math.round((t0 + H) / 2);
    const line = (t, name) => ({ name, t, pts: xs.map(p => [p, value(legs, p, t, r, o.dv, o.ivRef) - ent]) });
    return { H, ent, xs, lines: [line(t0, t0 ? 'day ' + t0 : 'today'), line(th, 'halfway (day ' + th + ')'), line(H, 'expiry (day ' + H + ')')] };
  }
  /* model probability that P&L at expiry > 0, lognormal at ivRef (+dv) over the horizon; also the expected move band */
  function popModel(legs, S, r, ivRef, dv, row) {
    const H = horizon(legs, row || {}), T = H / 365, v = Math.max(((fin(ivRef) ? ivRef : 30) + (dv || 0)) / 100, 0.0001);
    const ent = entryCost(legs, S), n = 241, lo = Math.log(S) - 4 * v * Math.sqrt(T), hi = Math.log(S) + 4 * v * Math.sqrt(T);
    const mu = Math.log(S) + ((fin(r) ? r : 4) / 100 - v * v / 2) * T, sd = v * Math.sqrt(T);
    let p = 0, ev = 0, wsum = 0;
    for (let i = 0; i < n; i++) {
      const x = lo + (hi - lo) * i / (n - 1), w = npdf((x - mu) / sd) / sd * (hi - lo) / (n - 1), P = Math.exp(x);
      const pl = value(legs, P, H, r, dv, ivRef) - ent;
      wsum += w; ev += w * pl; if (pl > 0) p += w;
    }
    return { pop: wsum ? 100 * p / wsum : null, ev: wsum ? ev / wsum : null, sd1: S * (Math.exp(sd) - 1), H };
  }

  /* ═══ dictionary ═══ */
  const DICT = {
    long_call: ['Buy a call', 'You pay a premium for the right to buy the stock at the strike. Wins on a fast rise; loses the premium if the stock drifts, falls, or implied vol drops.', 'debit', 'bullish, long vol, time works against you'],
    short_call: ['Sell a call (naked)', 'You collect a premium and owe the stock above the strike. Wins if the stock stays below the strike; losses are unlimited on a rally.', 'credit', 'bearish-to-flat, short vol, time works for you'],
    long_put: ['Buy a put', 'You pay a premium for the right to sell at the strike. Wins on a fast fall; loses the premium if the stock holds or vol drops.', 'debit', 'bearish, long vol, time works against you'],
    short_put: ['Sell a put (cash-secured)', 'You collect a premium and agree to buy the stock at the strike if it falls there. Wins if the stock stays above the strike; the loss grows below it down to zero.', 'credit', 'bullish-to-flat, short vol, time works for you'],
    covered_call: ['Covered call', 'Own 100 shares and sell a call against them: income now, upside capped at the strike.', 'stock', 'flat-to-mildly bullish, short vol'],
    protective_put: ['Protective put', 'Own 100 shares and buy a put: a floor under the position for a premium.', 'stock', 'bullish with insurance, long vol'],
    bull_call_spread: ['Bull call spread', 'Buy a call, sell a higher call: a cheaper bet on a rise with capped profit and capped loss.', 'debit', 'bullish, little vol exposure'],
    bear_call_spread: ['Bear call spread', 'Sell a call, buy a higher call: collect a credit betting the stock stays below the short strike; loss capped at the width.', 'credit', 'bearish-to-flat, short vol'],
    bear_put_spread: ['Bear put spread', 'Buy a put, sell a lower put: a cheaper bet on a fall with capped profit and loss.', 'debit', 'bearish, little vol exposure'],
    bull_put_spread: ['Bull put spread', 'Sell a put, buy a lower put: collect a credit betting the stock stays above the short strike; loss capped at the width.', 'credit', 'bullish-to-flat, short vol'],
    long_straddle: ['Long straddle', 'Buy the at-the-money call and put: wins on a big move either way, loses to time and a vol drop.', 'debit', 'neutral, long vol, long gamma'],
    short_straddle: ['Short straddle', 'Sell the at-the-money call and put: collect the most premium, win if the stock pins; losses unlimited on a big move.', 'credit', 'neutral, short vol, short gamma'],
    long_strangle: ['Long strangle', 'Buy an out-of-the-money call and put: a cheaper straddle that needs an even bigger move.', 'debit', 'neutral, long vol'],
    short_strangle: ['Short strangle', 'Sell an out-of-the-money call and put: premium for a range bet; losses unlimited outside it.', 'credit', 'neutral, short vol'],
    iron_condor: ['Iron condor', 'A short strangle with bought wings: a range bet with capped loss on both sides.', 'credit', 'neutral, short vol, defined risk'],
    iron_butterfly: ['Iron butterfly', 'A short straddle with bought wings: maximum credit at one strike, capped loss.', 'credit', 'neutral (pin), short vol, defined risk'],
    call_butterfly: ['Call butterfly', 'Buy one call, sell two higher, buy one higher still: a cheap bet that the stock lands near the middle strike.', 'debit', 'pin bet, defined risk'],
    put_butterfly: ['Put butterfly', 'The put version of the butterfly: a cheap bet on the stock landing near the middle strike.', 'debit', 'pin bet, defined risk'],
    jade_lizard: ['Jade lizard', 'Sell a put and a call spread so the credit exceeds the call-spread width: no risk on the upside, put risk below.', 'credit', 'bullish-to-flat, short vol'],
    calendar_call: ['Call calendar', 'Sell a near call, buy the same strike further out: profits from the near option decaying faster while the stock sits near the strike.', 'debit', 'neutral, long far vol'],
    synthetic_long: ['Synthetic long stock', 'Buy a call and sell a put at the same strike: behaves like 100 shares for little outlay.', 'debit', 'bullish, like stock'],
    synthetic_short: ['Synthetic short stock', 'Sell a call and buy a put at the same strike: behaves like short 100 shares.', 'credit', 'bearish, like short stock'],
    strip: ['Strip', 'One call and two puts at the money: a straddle that leans bearish.', 'debit', 'bearish lean, long vol'],
    strap: ['Strap', 'Two calls and one put at the money: a straddle that leans bullish.', 'debit', 'bullish lean, long vol'],
  };
  const pretty = k => (DICT[k] ? DICT[k][0] : String(k || '').replace(/_/g, ' '));
  const RULES = {
    credit: ['Take profit at 50% of the credit received (the second half pays worst per day of risk).', 'Close or roll at 21 days to expiry — gamma risk rises fastest from here.', 'Stop if the loss reaches 2× the credit (the position is then worth 3× what you sold it for).', 'Do not hold through earnings unless the trade is the event: implied vol usually falls after the print.'],
    debit: ['Take profit at +100% of the debit, or when the move you bought has happened.', 'Stop at −50% of the debit; give up when a third of the time has passed with no move.', 'Prefer 45+ days to expiry so time decay is slow while you wait.', 'A vol drop (after earnings, after a sell-off calms) hurts even if the direction was right.'],
    stock: ['Manage with the shares: the option is the overlay, the stock is the risk.', 'Covered call: roll up and out if the stock runs through the strike and you want to keep it.', 'Protective put: treat the premium as insurance cost; renew it only while the risk you fear is live.'],
  };
  const fam = k => (DICT[k] ? DICT[k][2] : 'debit');

  /* ═══ entry card ═══ */
  function chainRow(d, leg) {   // the banked chain row for a leg → {bid, ask, mid, iv, oi, delta} or null
    if (!d || !Array.isArray(d.chain) || leg.right === 'S') return null;
    const ex = d.chain.find(e => e.expiry === leg.expiry) || d.chain.find(e => fin(e.dte) && Math.abs(e.dte - leg.dte) <= 1);
    if (!ex || !Array.isArray(ex.rows)) return null;
    const r = ex.rows.find(q => q[1] === leg.right && Math.abs(q[0] - leg.strike) < 1e-6);
    return r ? { bid: r[2], ask: r[3], mid: r[4], last: r[5], iv: r[6], oi: r[7], vol: r[8], delta: r[9] } : null;
  }
  function tick(p) { return p >= 3 ? 0.05 : 0.01; }
  function entry(d, row, S, r) {
    const legs = legsOf(row), rows = [], out = { legs: rows, natural: 0, mid: 0, known: true, worstSpread: 0, minOI: Infinity };
    for (const l of legs) {
      const q = chainRow(d, l);
      const mid = q && fin(q.mid) ? q.mid : (fin(l.price) ? l.price : null);
      const bid = q && fin(q.bid) ? q.bid : null, ask = q && fin(q.ask) ? q.ask : null;
      const nat = l.right === 'S' ? S : (l.qty > 0 ? ask : bid);
      if (l.right !== 'S') { if (!fin(mid)) out.known = false; if (fin(bid) && fin(ask) && mid > 0) out.worstSpread = Math.max(out.worstSpread, 100 * (ask - bid) / mid); if (q && fin(q.oi) && l.qty < 0) out.minOI = Math.min(out.minOI, q.oi); }
      const px = l.right === 'S' ? S : mid;
      out.mid += l.qty * (fin(px) ? px : 0);
      out.natural += l.qty * (fin(nat) ? nat : (fin(px) ? px : 0));
      rows.push({ leg: l, q, mid, bid, ask, iv: q && fin(q.iv) ? q.iv : l.iv, delta: q && fin(q.delta) ? q.delta : null, oi: q ? q.oi : null });
    }
    if (!isFinite(out.minOI)) out.minOI = null;
    const credit = out.mid < 0;                     // negative cost = credit received
    const midAbs = Math.abs(out.mid), natAbs = Math.abs(out.natural);
    const t = tick(midAbs);
    out.credit = credit;
    out.start = +midAbs.toFixed(2);
    out.worst = +((midAbs + natAbs) / 2).toFixed(2);  // halfway from mid to the natural price: never pay the full spread
    out.worst = credit ? Math.max(out.worst, Math.floor((natAbs) / t) * t) : Math.min(out.worst, Math.ceil(natAbs / t) * t);
    out.natAbs = +natAbs.toFixed(2);
    out.tick = t;
    out.noBook = legs.every(l => l.right === 'S' || !rows.find(e => e.leg === l && fin(e.bid) && fin(e.ask)));
    if (out.noBook) out.worst = +(credit ? midAbs - t : midAbs + t).toFixed(2);
    /* buying power: defined risk = max loss; naked short options ≈ Reg-T initial margin; stock = its cost */
    const hasStock = legs.some(l => l.right === 'S'), shorts = legs.filter(l => l.qty < 0 && l.right !== 'S'), longs = legs.filter(l => l.qty > 0 && l.right !== 'S');
    let bp = null, bpNote = '';
    const maxLoss = fin(num(row.max_loss)) ? Math.abs(num(row.max_loss)) : null;
    if (hasStock) { bp = legs.filter(l => l.right === 'S').reduce((a, l) => a + Math.abs(l.qty) * S * MULT, 0); bpNote = 'the shares (plus the option premium if bought)'; }
    else if (row.loss_unbounded === true || row.loss_unbounded === 'True' || (shorts.length && !longs.length)) {
      let m = 0;
      for (const s of shorts) { const otm = s.right === 'P' ? Math.max(S - s.strike, 0) : Math.max(s.strike - S, 0); const prem = fin(s.price) ? s.price : 0; m = Math.max(m, Math.abs(s.qty) * MULT * Math.max(0.2 * S - otm + prem, 0.1 * (s.right === 'P' ? s.strike : S) + prem)); }
      bp = m; bpNote = 'Reg-T estimate for the naked side (20% of spot less the out-of-the-money amount, plus premium); IBKR’s order preview shows the exact figure';
    } else if (fin(maxLoss)) { bp = maxLoss; bpNote = 'defined risk: the most you can lose is the margin'; }
    out.bp = bp; out.bpNote = bpNote;
    return out;
  }

  /* ═══ page ═══ */
  function kpi(l, v, s, cls) { return `<div class="od-kpi ${cls || ''}"><div class="l">${X(l)}</div><div class="v">${v}</div><div class="s">${s || ''}</div></div>`; }
  function page(d, row, S, r, st) {
    const spot = fin(num(d.spot)) ? num(d.spot) : S;
    const legs = calibrate(legsOf(row), spot, r), H = horizon(legs, row), name = pretty(row.structure), D = DICT[row.structure] || [name, '', 'debit', ''];
    const ivRef = fin(num(row.iv_ref)) ? num(row.iv_ref) : (d.head && fin(num(d.head.iv30)) ? num(d.head.iv30) : 30);
    const en = entry(d, row, spot, r);
    const credit = en.credit, pm = popModel(legs, spot, r, ivRef, 0, row);
    const pe = fin(num(row.p_emp)) ? num(row.p_emp) : null, pmod = fin(num(row.p_model)) ? num(row.p_model) : pm.pop;
    const edge = fin(num(row.edge_pp)) ? num(row.edge_pp) : null, evr = fin(num(row.ev_on_risk)) ? num(row.ev_on_risk) : null;
    const g = posGreeks(legs, spot, r, 0, ivRef);
    const earn = d.earnings || {}, dte = fin(num(row.dte)) ? num(row.dte) : H;
    const earnInside = fin(num(earn.days_to)) && +earn.days_to >= 0 && +earn.days_to <= dte;
    const gex = d.gamma || {};
    const verdict = [];
    verdict.push(`<b>${X(name)}</b> on ${X(d.sym)} at spot ${$$(spot)}: ${X(D[1])}`);
    verdict.push(credit ? `You receive about <b>${$$(en.start * MULT, 0)}</b> per lot (${$$(en.start)} × 100), the most you can make; ` : `It costs about <b>${$$(en.start * MULT, 0)}</b> per lot (${$$(en.start)} × 100); `);
    verdict.push(fin(num(row.max_loss)) ? `the most you can lose is <b>${$$(Math.abs(num(row.max_loss)), 0)}</b>${row.loss_unbounded === true || row.loss_unbounded === 'True' ? ' on the chart’s ±30% range — the loss is UNBOUNDED beyond it' : ''}. ` : (row.loss_unbounded === true || row.loss_unbounded === 'True' ? 'the loss is <b>UNBOUNDED</b> — a defined-risk variant (wings bought) caps it. ' : 'the loss is not capped. '));
    if (fin(pe)) verdict.push(`History says it finishes profitable <b>${pct(pe, 0)}</b> of the time (the model says ${pct(pmod, 0)}${fin(edge) ? `, so the tape has been ${edge >= 0 ? 'kinder' : 'harsher'} than the model by ${sgn(edge)} points` : ''}). `);
    if (fin(evr)) verdict.push(`Expected value per $ risked: <b>${sgn(evr * 100, 1)}¢</b>. `);
    const risks = [];
    if (earnInside) risks.push([credit ? 'bad' : '', `Earnings in ${earn.days_to} days land INSIDE this expiry${fin(num(earn.implied_event_move_pct)) ? ` — options price a ${pct(+earn.implied_event_move_pct)} move for the print` : ''}${fin(num(earn.exp_move_q50)) ? `; this name’s own history says ${pct(+earn.exp_move_q50)} (q25–q75 ${pct(+earn.band_q25)}–${pct(+earn.band_q75)})` : ''}${fin(num(earn.crush_ratio_expected)) ? `; implied vol has typically fallen to ${(+earn.crush_ratio_expected).toFixed(2)}× after the print` : ''}.`]);
    if (gex.gex_regime === 'short_gamma' && credit) risks.push(['', 'Dealers are SHORT gamma here: their hedging amplifies moves, which is hostile to short premium — size down or widen the strikes.']);
    if (gex.gex_regime === 'long_gamma' && !credit) risks.push(['', 'Dealers are LONG gamma here: their hedging damps moves, which starves a long-premium trade.']);
    if (en.worstSpread > 8) risks.push(['bad', `Wide market: the worst leg’s bid-ask is ${pct(en.worstSpread, 0)} of mid — work the order, never hit the natural price.`]);
    if (fin(en.minOI) && en.minOI < 500) risks.push(['', `Thin open interest on a short leg (${en.minOI} contracts): getting out may cost more than getting in.`]);
    if (row.thin_history === true || row.thin_history === 'True') risks.push(['', 'Thin history: fewer than 40 independent windows back the empirical odds — read them as a hint, not a measure.']);
    if (row.tradeable === false || row.tradeable === 'False') risks.push(['bad', `The engine marks this NOT tradeable${row.gate ? ' (' + X(String(row.gate)) + ')' : ''}.`]);
    const fm = fam(row.structure), rules = RULES[fm] || RULES.debit;
    const legsHtml = en.legs.map(e => { const l = e.leg, buy = l.qty > 0; return `<tr><td class="${buy ? 'buy' : 'sell'}">${buy ? 'BUY' : 'SELL'} ${Math.abs(l.qty)}</td><td>${l.right === 'S' ? '100 shares' : X(d.sym) + ' ' + X(l.expiry || '') + ' ' + n2(l.strike) + (l.right === 'C' ? ' call' : ' put')}</td><td class="od-num">${l.right === 'S' ? $$(spot) : fin(e.bid) ? $$(e.bid) : '—'}</td><td class="od-num">${l.right === 'S' ? '' : fin(e.ask) ? $$(e.ask) : '—'}</td><td class="od-num"><b>${l.right === 'S' ? $$(spot) : fin(e.mid) ? $$(e.mid) : '—'}</b></td><td class="od-num">${l.right === 'S' ? '' : fin(e.iv) ? n1(e.iv) : '—'}</td><td class="od-num">${l.right === 'S' ? '' : fin(e.delta) ? (e.delta).toFixed(2) : '—'}</td><td class="od-num">${l.right === 'S' ? '' : fin(e.oi) ? Math.round(e.oi).toLocaleString('en-US') : '—'}</td></tr>`; }).join('');
    const be = Array.isArray(row.breakevens) ? row.breakevens : (typeof row.breakevens === 'string' ? (row.breakevens.match(/[\d.]+/g) || []).map(Number) : []);
    const html = `
<div class="od-crumb"><a class="od-link" data-od-go="#odesk">Desk</a> › <a class="od-link" data-od-go="#odesk/${encodeURIComponent(d.sym)}">${X(d.sym)}</a> › <b>${X(name)}</b> <span class="muted">· ${X(row.expiry || '')} (${dte}d) · ${X(String(row.direction || ''))} · ${X(D[3])}</span></div>
<p class="od-verdict">${verdict.join('')}</p>
<div class="od-kpis">
  ${kpi(credit ? 'Credit / lot' : 'Debit / lot', $$(en.start * MULT, 0), 'at the mid', credit ? 'rich' : '')}
  ${kpi('Max loss', fin(num(row.max_loss)) ? $$(Math.abs(num(row.max_loss)), 0) : 'uncapped', row.loss_unbounded === true || row.loss_unbounded === 'True' ? 'on ±30%; unbounded beyond' : 'defined', 'cheap')}
  ${kpi('Max profit', row.profit_unbounded === true || row.profit_unbounded === 'True' ? 'uncapped' : fin(num(row.max_profit)) ? $$(num(row.max_profit), 0) : '—', '')}
  ${kpi('POP (history)', fin(pe) ? pct(pe, 0) : '—', `model ${pct(pmod, 0)}`)}
  ${kpi('Edge', fin(edge) ? sgn(edge, 1) + ' pp' : '—', row.evidenced === true || row.evidenced === 'True' ? 'evidenced' : 'not evidenced', fin(edge) ? (edge >= 2 ? 'rich' : edge <= -2 ? 'cheap' : '') : '')}
  ${kpi('Breakeven', be.length ? be.map(v => $$(v)).join(' / ') : '—', `spot ${$$(spot)}`)}
  ${kpi('Buying power', fin(en.bp) ? '≈ ' + $$(en.bp, 0) : '—', 'approx.', '')}
</div>
<div class="od-card"><h3>P&amp;L over price and time <span class="od-sub">one lot · ${X(d.sym)} · what-if sliders move the lines (the engine’s numbers above do not change)</span></h3>
  <div class="od-sliders"><label>IV shift <input type="range" min="-20" max="20" step="1" value="${st.dv || 0}" data-od-iv> <b>${sgn(st.dv || 0, 0)} pts</b></label><label>Days passed <input type="range" min="0" max="${H}" step="1" value="${st.day || 0}" data-od-day> <b>${st.day || 0} / ${H}</b></label><span class="muted">expected move to expiry ≈ ±${$$(pm.sd1, 0)} (1σ at ${n1(ivRef)} vol)</span></div>
  <div id="od-pnl" class="od-chart"></div>
  <p class="od-note">Lines: today, halfway, expiry — the P&amp;L if the stock were at that price on that day, each leg priced at the vol implied by its own entry mid (plus your shift), so today’s line passes through zero at spot. The heat map and the 3D surface show every day in between; the lab measured that the 3D view hides part of the loss side at its default angle, so the lines are the primary view.</p>
</div>
<div class="od-entry">
  <div class="od-card"><h3>Entry card <span class="od-sub">prices from the banked chain (${X(d.chain_date || d.as_of || '')}); re-check live before sending</span></h3>
    <div class="od-twrap"><table class="od-t od-legs"><thead><tr><th>Side</th><th>Contract</th><th class="od-num">Bid</th><th class="od-num">Ask</th><th class="od-num">Mid</th><th class="od-num">IV</th><th class="od-num">Δ</th><th class="od-num">OI</th></tr></thead><tbody>${legsHtml}</tbody></table></div>
    <dl class="od-kv">
      <dt>Net at mid</dt><dd><b>${$$(en.start)}</b> ${credit ? 'credit' : 'debit'} per share (${$$(en.start * MULT, 0)} per lot)</dd>
      <dt>Start the order at</dt><dd><b>${$$(en.start)}</b> ${credit ? 'credit' : 'debit'}, limit, day order — then improve by ${$$(en.tick)} every minute or two if not filled</dd>
      <dt>Worst price you accept</dt><dd><b>${$$(en.worst)}</b> ${en.noBook ? '(no bid/ask banked for these legs — one tick inside the mid; check the live spread first)' : `(halfway to the natural ${$$(en.natAbs)})`}; past that, the edge is gone — skip the trade</dd>
      <dt>Buying power</dt><dd>${fin(en.bp) ? '≈ ' + $$(en.bp, 0) : '—'} <span class="muted">— ${X(en.bpNote)}</span></dd>
      <dt>Size</dt><dd>lots = (risk budget for this trade) ÷ ${fin(num(row.max_loss)) ? $$(Math.abs(num(row.max_loss)), 0) + ' max loss' : 'the loss you are willing to take at the stop'}; the book rule is 5% of capital for the options sleeve in total</dd>
      <dt>Position greeks</dt><dd>Δ ${sgn(g.delta, 0)} <span class="muted">(shares-equivalent)</span> · Γ ${sgn(g.gamma, 2)}/$ · Θ ${sgn(g.theta, 0)} $/day · V ${sgn(g.vega, 0)} $/vol pt</dd>
    </dl>
  </div>
  <div class="od-card"><h3>How to enter in IBKR</h3>
    <ol class="od-steps">
      <li>TWS: <b>Trade ▸ Strategy Builder</b> (IBKR Desktop: Options ▸ Strategy Builder; mobile: Options chain ▸ Strategy Builder). Type ${X(d.sym)}, pick expiry <b>${X(row.expiry || '')}</b>.</li>
      <li>Add each leg from the table with the same side, strike and quantity; the builder shows one <b>combo</b> order with the net ${credit ? 'credit' : 'debit'}.</li>
      <li>Order type <b>LMT</b>, price <b>${$$(en.start)}</b> ${credit ? 'credit' : 'debit'}, time in force DAY. Check the preview: margin impact (should be ≈ ${fin(en.bp) ? $$(en.bp, 0) : 'the max loss'}) and commissions.</li>
      <li>Transmit. Not filled in a few minutes? Improve by ${$$(en.tick)}; stop at ${$$(en.worst)}.</li>
      <li>Filled: set a GTC closing order at the profit target below, and a calendar note for the time stop.</li>
    </ol>
    <h3 style="margin-top:8px">Manage it <span class="od-sub">${fm === 'credit' ? 'short-premium rules' : fm === 'debit' ? 'long-premium rules' : 'stock-overlay rules'}</span></h3>
    <ol class="od-steps">${rules.map(s => '<li>' + X(s) + '</li>').join('')}</ol>
    ${risks.length ? '<h3 style="margin-top:8px">Risks on this one</h3>' + risks.map(r => `<div class="od-risk ${r[0]}">${r[1]}</div>`).join('') : '<div class="od-ok">No event, dealer-gamma or liquidity warning on this structure.</div>'}
  </div>
</div>
<details class="od-fold"><summary>How to read this page</summary>
<p><b>POP (history)</b> is the share of past windows of the same length, moment-matched to today’s implied vol, in which this structure finished profitable; <b>model</b> is the lognormal with today’s implied vol. <b>Edge</b> = history − model, in percentage points: positive means the tape has been kinder to this structure than the option price assumes. <b>EV per $ risked</b> is the average P&amp;L divided by the max loss. <b>Buying power</b> is the cash or margin IBKR holds against the position. Greeks are for one lot: Δ in share-equivalents, Θ dollars per calendar day, V dollars per vol point.</p>
</details>`;
    return html;
  }
  const n2 = v => (fin(v) ? (Math.round(v * 100) / 100).toLocaleString('en-US', { maximumFractionDigits: 2 }) : '—');

  function draw(el, d, row, S, r, st, lineChart) {
    const box = el.querySelector('#od-pnl'); if (!box) return;
    const spot = fin(num(d.spot)) ? num(d.spot) : S, legs = calibrate(legsOf(row), spot, r), ivRef = fin(num(row.iv_ref)) ? num(row.iv_ref) : (d.head && fin(num(d.head.iv30)) ? num(d.head.iv30) : 30);
    const o = { row, dv: st.dv || 0, ivRef, day: st.day || 0 };
    const pl = payoffLines(legs, spot, r, o), grid = pnlGrid(legs, spot, r, o);
    const on = window.__odesk && typeof window.__odesk.cvwOn === 'function' ? window.__odesk.cvwOn() : !!window.CVW;
    if (!on) { lineChart(box, linesSpec(pl, spot, d)); return; }
    const M = window.CVW.mount(box, { id: 'odesk-pnl', primary: 'lines', views: [
      { key: 'lines', label: 'Payoff lines', draw: b => lineChart(b, linesSpec(pl, spot, d)) },
      { key: 'heat', label: 'Heat map', draw: b => window.CVW.heat(b, grid, { numbers: false, flipY: true }) },
      { key: '3d', label: '3D', draw: (b, ctx) => window.CVW.surface(b, grid, { height: 300, camera: ctx && ctx.camera, mesh: false }) },
    ] });
    return M;
  }
  function linesSpec(pl, spot, d) {
    const T = window.CVW ? window.CVW.tokens(document.documentElement) : null;
    const cols = [T ? T.accent : '#2962ff', T ? T.ref : '#e08a2e', T ? T.text : '#222'];
    const earn = d.earnings || {};
    return { height: 260, xLabel: 'Price at the time', yLabel: 'P&L / lot $', xFmt: v => '$' + (v >= 100 ? v.toFixed(0) : v.toFixed(1)), yFmt: v => (v < 0 ? '−' : '') + '$' + Math.abs(v).toFixed(0),
      series: pl.lines.map((l, i) => ({ name: l.name, pts: l.pts, color: cols[i], width: i === 2 ? 2.2 : 1.4, dash: i === 1 ? '5 4' : '' })),
      refs: [{ axis: 'y', v: 0 }, { axis: 'x', v: spot, label: 'spot' }], zero: true,
      sub: fin(num(earn.days_to)) && +earn.days_to <= pl.H ? `earnings in ${earn.days_to}d (inside)` : '' };
  }

  window.ODESK_S = { bs, impliedVol, calibrate, legsOf, value, entryCost, posGreeks, pnlGrid, payoffLines, popModel, entry, page, draw, DICT, pretty, fam, RULES, horizon };
})();
