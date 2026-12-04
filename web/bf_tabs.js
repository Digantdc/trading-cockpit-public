/* ============================================================================
   BRIEFINGS for ma / highlow / swing — see briefing.js for the helper
   contract (bfHead, bfVerdict, bfSection, bfCards, bfMatrix, bfHist,
   bfRankBars, bfTop, bfLiquid, bfBySymbol, bfEarn, bfNote, bfTone, …) and
   app.js for esc/isNil/fmtNum/fmtInt/fmtPct/fmtSignedPct/tvUrl/heatStyle.

   Ranking rule: shortlists rank ONLY on each tab's PLAYBOOK "use" columns.
     ma      USE side, hold10, rvol      AVOID ema_cross / MA-stack alignment
     highlow USE approach, level_type, strength   AVOID near_ma
     swing   USE score, pullback_atr, bbw_pctile   AVOID rs_1m, rs_3m,
             trend_eff, vol_accum (score itself is an organizing heuristic,
             not a confirmed edge — every swing view says so)
   ========================================================================= */

(function () {
  'use strict';

  /* ------------------------------ local utils ----------------------------- */

  function sgn(v, d) {
    if (isNil(v)) return '—';
    const n = Number(v);
    return (n > 0 ? '+' : '') + fmtNum(n, isNil(d) ? 2 : d);
  }
  function pretty(v) { return isNil(v) ? '—' : String(v).replace(/_/g, ' '); }
  function titleCase(v) { return pretty(v).replace(/\b\w/g, c => c.toUpperCase()); }
  function ordinal(n) {
    if (isNil(n)) return '—';
    const r = Math.round(n), j = r % 10, k = r % 100;
    if (j === 1 && k !== 11) return r + 'st';
    if (j === 2 && k !== 12) return r + 'nd';
    if (j === 3 && k !== 13) return r + 'rd';
    return r + 'th';
  }
  function safeShare(n, d) { return d > 0 ? (n / d * 100) : null; }
  function asOfPart(env) { return { value: (env && env.as_of) || '—', label: 'data as of' }; }

  /* ============================================================================
     MA
     ========================================================================= */

  function maBrief(ctx) {
    const rows = ctx.rows || [];
    const env = ctx.env || {};
    const active = rows.filter(r => !isNil(r.side) && !isNil(r.hold10));
    const supportN = active.filter(r => r.side === 'support').length;
    const resistN = active.filter(r => r.side === 'resistance').length;
    const medHold = bfMedian(active, 'hold10');
    const medRvol = bfMedian(active, 'rvol');
    const supportShare = safeShare(supportN, active.length);

    const head = bfHead([
      { value: fmtInt(rows.length), label: 'MA × side rows in view', tip: 'Every symbol against EMA 8/21/50 and SMA 100/200 — five rows per name' },
      { value: fmtInt(active.length), label: 'live tests', tone: 'info', tip: 'Rows where the close is inside the ±1 ATR band right now and a test episode is active — Side and Hold 10d only populate here' },
      { value: isNil(supportShare) ? '—' : fmtPct(supportShare), label: 'support', tone: !isNil(supportShare) && supportShare >= 50 ? 'bull' : 'flat', sub: fmtInt(resistN) + ' resistance', tip: 'Support = price above the MA testing it as a floor; resistance = price below testing it as a ceiling' },
      { value: fmtPct(medHold), label: 'median hold10', tone: bfTone(medHold, 50), tip: "Median empirical-Bayes hold rate across live tests — each symbol's own record blended with the pool; the only per-symbol odds number on this tab" },
      { value: fmtNum(medRvol, 2), label: 'median RVOL', tip: 'Median relative volume on the test day across live tests — conviction behind today’s touch' },
      asOfPart(env),
    ]);

    let tone, headline, sub;
    if (!active.length) {
      tone = 'flat';
      headline = 'No live MA tests in the current view.';
      sub = 'Side and Hold 10d only populate while a test episode is active — widen the filters.';
    } else {
      const tilt = (supportShare || 0) - 50;
      if (Math.abs(tilt) < 8) {
        tone = 'flat';
        headline = `Even book today: ${fmtInt(supportN)} support tests vs ${fmtInt(resistN)} resistance, median hold ${fmtPct(medHold)}.`;
      } else if (tilt > 0) {
        tone = 'bull';
        headline = `Support-heavy tape: ${fmtPct(supportShare)} of ${fmtInt(active.length)} live tests are support — price sitting above the MA and testing it as a floor.`;
      } else {
        tone = 'bear';
        headline = `Resistance-heavy tape: ${fmtPct(100 - (supportShare || 0))} of ${fmtInt(active.length)} live tests are resistance — price sitting below the MA and testing it as a ceiling.`;
      }
      sub = 'Start with Side, then Hold 10d — the only per-symbol odds number. The 8×21 EMA cross and full MA-stack alignment carry no measured edge and are context only.';
    }
    const verdict = bfVerdict(tone, headline, sub);

    const scoreFn = r => {
      if (isNil(r.side) || isNil(r.hold10)) return NaN;
      const rv = typeof r.rvol === 'number' && isFinite(r.rvol) ? Math.min(Math.max(r.rvol - 1, 0), 2) : 0;
      const sideBonus = r.side === 'support' ? 2 : 0;
      return r.hold10 + rv * 3 + sideBonus;
    };
    const liquid = bfLiquid(active);
    const bySym = bfBySymbol(liquid, scoreFn);
    const top = bfTop(bySym, scoreFn, 10);

    const cards = top.map(r => {
      const badgeTone = r.up10 >= 53 ? 'bull' : r.up10 <= 47 ? 'bear' : 'flat';
      const why = `Testing the ${esc(r.ma_type)}${esc(String(r.ma))} from ${r.side === 'support' ? 'above' : 'below'} for the ${ordinal(r.testing_d)} session; this name has held it ${fmtPct(r.hold10)} of the time over ${fmtInt(r.tests_own)} prior tests` +
        (typeof r.rvol === 'number' ? ` at ${fmtNum(r.rvol, 2)}× average volume.` : '.');
      return {
        rank: r._rank, symbol: r.symbol, name: r.name, sector: r.sector, tone: badgeTone,
        badge: `${r.ma_type}${r.ma} ${esc(r.side)}`, badgeTone, why,
        metrics: [
          { k: 'Hold 10d', v: fmtPct(r.hold10), tone: bfTone(r.hold10, 50), tip: "Empirical-Bayes blended odds this level holds for 10 sessions — this name's own record blended with the pool" },
          { k: 'RVOL', v: fmtNum(r.rvol, 2), tip: 'Relative volume on the test day' },
          { k: 'Dist (ATR)', v: sgn(r.dist_atr, 2), tip: 'Distance of the close from the MA in ATRs; + = price above it' },
          { k: 'Tests', v: fmtInt(r.tests_own), tip: "This name's own historical sample for this MA × side" },
          bfEarn(r),
        ],
      };
    });

    const section = bfSection('Top Setups', `${cards.length} of ${active.length} live tests, $20M+/day liquidity, one per symbol`, bfCards(cards));
    const note = bfNote('Ranked on Hold 10d (each name’s empirical-Bayes blended odds the level holds 10 sessions) and RVOL on the test day, with a small preference for support tests — the columns this project’s own backtests support. The EMA 8/21 cross and full MA-stack alignment are descriptive only: over 10 years, bear crosses beat bull crosses on up-20d (55.5% vs 54.8%) and held only 42% of the time, and stack alignment ran slightly INVERSE.');

    return head + verdict + section + note;
  }

  function maMatrix(ctx) {
    const rows = ctx.rows || [];
    const keyOf = r => `${r.ma_type || 'SMA'}|${r.ma}`;
    const seen = new Map();
    for (const r of rows) {
      if (isNil(r.ma)) continue;
      const k = keyOf(r);
      if (!seen.has(k)) seen.set(k, { mt: r.ma_type || 'SMA', ma: r.ma });
    }
    const rowKeys = [...seen.entries()]
      .sort((a, b) => a[1].ma - b[1].ma)
      .map(([k, v]) => [k, `${v.mt} ${v.ma}`]);
    const colKeys = [['support', 'Support'], ['resistance', 'Resistance']];

    const cell = (rk, ck) => {
      const [mt, maStr] = rk.split('|');
      const matched = rows.filter(r => (r.ma_type || 'SMA') === mt && String(r.ma) === maStr && r.side === ck && !isNil(r.hold10));
      if (!matched.length) return null;
      const med = bfMedian(matched, 'hold10');
      return {
        v: med, txt: fmtInt(matched.length), sub: fmtPct(med), tone: bfTone(med, 50),
        tip: `${fmtInt(matched.length)} live tests on ${esc(mt)}${esc(maStr)} ${esc(ck)} · median Hold 10d ${fmtPct(med)}`,
      };
    };
    const matrix = bfMatrix(rowKeys, colKeys, cell, { mid: 50, span: 20, corner: 'MA \\ Side' });
    const matrixSection = bfSection('MA × Side heat map', 'count of live tests and median Hold 10d, per MA and side', matrix);

    const dist = rows.map(r => r.dist_atr).filter(v => typeof v === 'number' && isFinite(v));
    const hist = bfHist(dist, { mid: 0, lo: -6, hi: 6, bins: 24, fmt: v => sgn(v, 1) + ' atr' });
    const histSection = bfSection('Distance to level now', 'how many tests are live (near 0 ATR) vs sitting far from any MA', hist);

    return matrixSection + histSection;
  }

  window.BRIEFINGS = window.BRIEFINGS || {};
  window.BRIEFINGS.ma = {
    views: [
      { id: 'brief', label: 'Briefing', tip: 'Ranked support/resistance test shortlist, gated by measured Hold 10d odds', html: maBrief },
      { id: 'matrix', label: 'MA × Side', tip: 'Heat map of live tests by MA and side, plus how far the whole book sits from a test right now', html: maMatrix },
    ],
  };

  /* ============================================================================
     HIGHLOW
     ========================================================================= */

  function isHighLevel(lt) { return typeof lt === 'string' && lt.endsWith('high'); }
  function isTrueTest(r) {
    const ih = isHighLevel(r.level_type);
    return (ih && r.approach === 'below') || (!ih && r.approach === 'above');
  }
  function isTrueSupport(r) { return !isHighLevel(r.level_type) && r.approach === 'above'; }
  // the only two level buckets that came through edge-lab's frozen re-test (mirrors hlValidatedEdge)
  function isAvoid(r) { return r.level_type === 'ath_low' && r.approach === 'above'; }   // CONFIRMED −11.3pp
  function isSnapback(r) { return (r.level_type === '100d_low' || r.level_type === '250d_low') && r.approach === 'below'; }   // CANDIDATE +6.2pp
  function levelLabel(lt) {
    if (isNil(lt)) return 'level';
    if (lt.startsWith('ath')) return lt.endsWith('high') ? 'all-time high' : 'all-time low';
    const m = /^(\d+)d_(high|low)$/.exec(lt);
    return m ? `${m[1]}-day ${m[2]}` : pretty(lt);
  }

  function highlowBrief(ctx) {
    const rows = ctx.rows || [];
    const env = ctx.env || {};
    const trueN = rows.filter(isTrueTest).length;
    const momN = rows.length - trueN;
    const snapN = rows.filter(isSnapback).length;
    const avoidN = rows.filter(isAvoid).length;
    const medStrength = bfMedian(rows, 'strength');

    const head = bfHead([
      { value: fmtInt(rows.length), label: 'levels in view' },
      { value: fmtInt(trueN), label: 'true tests', tone: 'info', sub: fmtInt(momN) + ' momentum', tip: 'True test = approached from the near/expected side (a coin flip); momentum = approached from the far side, which breaks through ~84% of the time mechanically' },
      { value: fmtInt(snapN), label: 'snapback candidates', tone: 'warn', tip: 'A 100- or 250-day LOW approached from below — +6.2pp vs matched controls out of sample, but a CANDIDATE (null in the 2000-15 pre-sample): read it, do not size off it' },
      { value: fmtInt(avoidN), label: 'all-time-low avoids', tone: 'bear', tip: 'Sliding toward an ALL-TIME low from above — CONFIRMED −11.3pp out of sample, the one level result that survives multiple testing. A reason to stay out, never an entry; left out of Top Setups' },
      { value: fmtPct(medStrength), label: 'median Break 10d', tip: 'Median per-direction model probability the level breaks THROUGH within 10 sessions (bullish at a high, bearish at a low)' },
      asOfPart(env),
    ]);

    let tone, headline;
    if (!rows.length) {
      tone = 'flat'; headline = 'No level tests in the current view — widen the filters.';
    } else {
      const momShare = safeShare(momN, rows.length);
      const trueShare = safeShare(trueN, rows.length);
      if (momShare >= 60) {
        tone = 'warn';
        headline = `Momentum-heavy book: ${fmtPct(momShare)} of today's ${fmtInt(rows.length)} levels are approached from the far side — mechanical continuation, not a signal.`;
      } else if (trueShare >= 60) {
        tone = 'info';
        headline = `True-test-heavy book: ${fmtPct(trueShare)} of levels are approached from the expected side — closer to a coin flip than an edge, support tests included.`;
      } else {
        tone = 'flat';
        headline = `Mixed book: ${fmtInt(trueN)} true tests vs ${fmtInt(momN)} momentum approaches out of ${fmtInt(rows.length)} levels.`;
      }
    }
    const sub = `${fmtInt(snapN)} snapback candidate${snapN === 1 ? '' : 's'} (a 100/250-day low approached from below, +6.2pp, unconfirmed) and ${fmtInt(avoidN)} all-time-low avoid${avoidN === 1 ? '' : 's'} (−11.3pp, confirmed); everything else here is coin-flip or mechanical. Near-MA confluence is left out on purpose: it tested anti-predictive.`;
    const verdict = bfVerdict(tone, headline, sub);

    const scoreFn = r => {
      if (isNil(r.strength)) return NaN;
      if (isAvoid(r)) return NaN;   // confirmed avoid — never a setup
      const tier = isSnapback(r) ? 100 : isTrueTest(r) ? 50 : 0;
      return tier + r.strength * 0.4;
    };
    const liquid = bfLiquid(rows);
    const bySym = bfBySymbol(liquid, scoreFn);
    const top = bfTop(bySym, scoreFn, 10);

    const cards = top.map(r => {
      const lvl = levelLabel(r.level_type);
      let badge, badgeTone, why;
      if (isSnapback(r)) {
        badge = 'Snapback candidate'; badgeTone = 'warn';
        why = `Back up to the ${esc(lvl)} from below — the snapback bucket: +6.2pp vs matched controls over 10 sessions out of sample, but only a CANDIDATE (null in the 2000-15 pre-sample), so read it, do not size off it. Break model: ${fmtPct(r.strength)}.`;
      } else if (isTrueSupport(r)) {
        badge = 'Support test'; badgeTone = 'flat';
        why = `Approaching the ${esc(lvl)} from above — a true support test, which out of sample is close to a coin flip (${r.level_type === '100d_low' ? '+2.2pp' : '+0.9pp'}, fails the multiple-testing check). Break model: ${fmtPct(r.strength)} chance of breaking down within 10 sessions.`;
      } else if (isTrueTest(r)) {
        badge = 'Resistance test'; badgeTone = 'flat';
        why = `Testing the ${esc(lvl)} from below — a true test, statistically closer to a coin flip. Break model: ${fmtPct(r.strength)} chance of a breakout within 10 sessions.`;
      } else if (isHighLevel(r.level_type)) {
        badge = 'Momentum breakout'; badgeTone = 'bull';
        why = `Already through the ${esc(lvl)} and pressing on — a momentum approach, which breaks through ~84% of the time mechanically (this one models at ${fmtPct(r.strength)}).`;
      } else {
        badge = 'Momentum breakdown'; badgeTone = 'bear';
        why = `Already below the ${esc(lvl)} and sliding — a momentum approach to the downside, mechanical more than predictive (this one models at ${fmtPct(r.strength)}).`;
      }
      return {
        rank: r._rank, symbol: r.symbol, name: r.name, sector: r.sector, tone: badgeTone,
        badge, badgeTone, why,
        metrics: [
          { k: 'Approach', v: esc(pretty(r.approach)), tip: 'Side price came from: a high from below (or a low from above) is a true test — the far side is momentum' },
          { k: 'Break 10d', v: fmtPct(r.strength), tip: 'Per-direction model probability the level breaks through within 10 sessions' },
          { k: 'Kind', v: esc(pretty(r.retest_kind)), tip: 'test = first approach of this level; retest = price returning after a previous break' },
          { k: 'Dist (ATR)', v: sgn(r.dist_atr, 2), tip: 'Distance of the close from the level in ATRs; + = price above it' },
          bfEarn(r),
        ],
      };
    });

    const section = bfSection('Top Setups', `${cards.length} of ${liquid.length} liquid levels, one per symbol, snapback candidates first, all-time-low avoids left out`, bfCards(cards));
    const note = bfNote('Ranked on Approach (snapback candidate > true test > momentum) and the Break 10d model. Edge-lab\u2019s out-of-sample re-test left one confirmed result — an ALL-TIME low approached from above underperforms by 11.3pp, so those are left out as avoids — and one unconfirmed candidate, a 100/250-day low approached from below (+6.2pp); support tests at 100/250-day lows and true tests at highs are coin flips, and a momentum approach just breaks through mechanically ~84% of the time. Near-MA confluence is excluded from ranking: two-family stacked events went up10 49.1% vs 54.0% single-family and 53.1% baseline (z ≈ −5.9) — it flags congestion, not strength.');

    return head + verdict + section + note;
  }

  function highlowMatrix(ctx) {
    const rows = ctx.rows || [];
    const order = ['ath_high', '250d_high', '100d_high', '100d_low', '250d_low', 'ath_low'];
    const present = [...new Set(rows.map(r => r.level_type).filter(Boolean))];
    const colKeys = order.filter(lt => present.includes(lt)).concat(present.filter(lt => !order.includes(lt)))
      .map(lt => [lt, levelLabel(lt)]);
    const rowKeys = [['above', 'Above'], ['below', 'Below']];

    const cell = (rk, ck) => {
      const matched = rows.filter(r => r.approach === rk && r.level_type === ck && !isNil(r.up10));
      if (!matched.length) return null;
      const med = bfMedian(matched, 'up10');
      const ih = isHighLevel(ck);
      const trueTest = (ih && rk === 'below') || (!ih && rk === 'above');
      return {
        v: med, txt: fmtInt(matched.length), sub: trueTest ? 'test' : 'mom.', tone: bfTone(med, 55),
        tip: `${fmtInt(matched.length)} levels · median Up 10d ${fmtPct(med)} · ${trueTest ? 'true test (near side, coin flip)' : 'momentum (far side, ~84% mechanical break)'}`,
      };
    };
    const matrix = bfMatrix(rowKeys, colKeys, cell, { mid: 55, span: 8, corner: 'Approach \\ Level' });
    const matrixSection = bfSection('Approach × Level', 'the approach split is the dominant variable in this tab — count and median Up 10d per cell', matrix);

    const items = bfCountBy(rows, 'level_type').map(([k, c]) => ({
      label: levelLabel(k), v: c, tone: isHighLevel(k) ? 'bull' : 'bear',
      tip: `${fmtInt(c)} levels of this type in view`,
    }));
    const rankSection = bfSection('Level types in play', 'which prior extreme is being tested most right now', bfRankBars(items));

    return matrixSection + rankSection;
  }

  window.BRIEFINGS.highlow = {
    views: [
      { id: 'brief', label: 'Briefing', tip: 'Snapback-candidate-first shortlist, gated by the Break 10d model; all-time-low avoids left out', html: highlowBrief },
      { id: 'matrix', label: 'Approach × Level', tip: 'Approach is the dominant variable — see the split by level type', html: highlowMatrix },
    ],
  };

  /* ============================================================================
     SWING
     ========================================================================= */

  const SETUP_META = {
    breakout_ready: { label: 'Breakout Ready', tone: 'bull' },
    pullback_buy: { label: 'Pullback Buy', tone: 'bull' },
    coiled_base: { label: 'Coiled Base', tone: 'warn' },
    oversold_reversal: { label: 'Oversold Reversal', tone: 'warn' },
  };

  function swingBrief(ctx) {
    const rows = ctx.rows || [];
    const env = ctx.env || {};
    const named = rows.filter(r => r.setup && r.setup !== 'none');
    const medScore = bfMedian(rows, 'score');
    const medPullback = bfMedian(rows, 'pullback_atr');
    const coiled = rows.filter(r => typeof r.bbw_pctile === 'number' && r.bbw_pctile < 15).length;
    const breakoutN = rows.filter(r => r.setup === 'breakout_ready').length;
    const pullbackN = rows.filter(r => r.setup === 'pullback_buy').length;
    const coiledN = rows.filter(r => r.setup === 'coiled_base').length;
    const oversoldN = rows.filter(r => r.setup === 'oversold_reversal').length;

    const head = bfHead([
      { value: fmtInt(rows.length), label: 'names in view' },
      { value: fmtInt(named.length), label: 'named setups', tone: 'info', sub: isNil(safeShare(named.length, rows.length)) ? '' : fmtPct(safeShare(named.length, rows.length)) + ' of view', tip: 'Rows where a rule-based setup tag matched: breakout_ready, pullback_buy, coiled_base, oversold_reversal' },
      { value: fmtNum(medScore, 1), label: 'median score', tip: 'Median 0-100 Setup Score — this tab’s organizing heuristic, not a confirmed edge' },
      { value: fmtNum(medPullback, 2), label: 'median pullback (ATR)' },
      { value: fmtInt(coiled), label: 'coiled (BBW<15)', tone: 'warn', tip: 'Bollinger-band width in the bottom 15th percentile of the name’s own past year — tightly compressed, watching for expansion' },
      asOfPart(env),
    ]);

    const headline = `${fmtInt(named.length)} of ${fmtInt(rows.length)} names carry a named setup today — ${fmtInt(coiledN)} coiled, ${fmtInt(pullbackN)} pullback buys, ${fmtInt(breakoutN)} breakout-ready, ${fmtInt(oversoldN)} oversold reversals.`;
    const sub = `Median Setup Score ${fmtNum(medScore, 1)} — an organizing heuristic only; its decile spread did NOT hold out-of-sample in the 2026-07-18 re-validation, so read the shortlist below as names to eyeball, not a ranked edge.`;
    const verdict = bfVerdict('info', headline, sub);

    const scoreFn = r => (isNil(r.score) ? NaN : r.score);
    const liquid = bfLiquid(rows);
    const bySym = bfBySymbol(liquid, scoreFn);
    const top = bfTop(bySym, scoreFn, 10);

    const cards = top.map(r => {
      const meta = SETUP_META[r.setup] || { label: 'Score Shortlist', tone: 'flat' };
      let why;
      if (r.setup === 'breakout_ready') {
        why = `Pressing highs from a tight base — under 1 ATR below the 20-day high with BBW in the ${fmtNum(r.bbw_pctile, 0)}th percentile. Score ${fmtNum(r.score, 1)} — organizing heuristic, not a confirmed edge.`;
      } else if (r.setup === 'pullback_buy') {
        why = `Leader pulling back ${fmtNum(r.pullback_atr, 2)} ATR from highs on light selling. Score ${fmtNum(r.score, 1)} — organizing heuristic, not a backtested edge.`;
      } else if (r.setup === 'coiled_base') {
        why = `Flat and compressed — BBW sits in the ${fmtNum(r.bbw_pctile, 0)}th percentile of its own past year. Score ${fmtNum(r.score, 1)}; watch for the expansion, not a directional call.`;
      } else if (r.setup === 'oversold_reversal') {
        why = `Longer-term leader in a short-term washout. Score ${fmtNum(r.score, 1)} — a heuristic shortlist entry, not a measured edge.`;
      } else {
        why = `No named setup matched, but a ${fmtNum(r.pullback_atr, 2)}-ATR pullback and BBW in the ${fmtNum(r.bbw_pctile, 0)}th percentile put its Score at ${fmtNum(r.score, 1)} — today's organizing heuristic, not a backtested edge.`;
      }
      return {
        rank: r._rank, symbol: r.symbol, name: r.name, sector: r.sector, tone: meta.tone,
        badge: meta.label, badgeTone: meta.tone, why,
        metrics: [
          { k: 'Score', v: fmtNum(r.score, 1), tip: 'Organizing heuristic (50% vol-expansion + 30% pullback + 20% 6m RS) — not a confirmed edge' },
          { k: 'Pullback (ATR)', v: fmtNum(r.pullback_atr, 2), tip: 'Distance below the 20-day high in ATRs' },
          { k: 'BBW %ile', v: fmtNum(r.bbw_pctile, 0), tip: 'Bollinger-band width percentile vs its own past year — low = tightly coiled' },
          bfEarn(r),
        ],
      };
    });

    const section = bfSection('Top Setups', `${cards.length} of ${liquid.length} liquid names, ranked by Score`, bfCards(cards));
    const note = bfNote('Ranked by Setup Score (pullback depth + BBW compression + 6-month RS) — this tab’s organizing heuristic, NOT a measured edge: the 2026-07-18 edge-lab re-validation (chronological train/test) found the top-vs-bottom decile spread does not hold out-of-sample and sign-flips across eras. RS 1m/3m, Trend Efficiency and Volume Accumulation are shown for context only — all tested flat against forward 10-session returns. Treat this list as a shortlist to eyeball, not an edge.');

    return head + verdict + section + note;
  }

  function swingDist(ctx) {
    const rows = ctx.rows || [];
    const scores = rows.map(r => r.score).filter(v => typeof v === 'number' && isFinite(v));
    const hist = bfHist(scores, { mid: 70, bins: 24, fmt: v => fmtNum(v, 0) });
    const histSection = bfSection('Score distribution', 'organizing heuristic, not a backtested edge — marker at the ~80th-percentile shortlist cut', hist);

    const items = bfCountBy(rows, 'setup').map(([k, c]) => ({
      label: titleCase(k), v: c, tone: (SETUP_META[k] || { tone: 'flat' }).tone,
      tip: `${fmtInt(c)} names tagged ${esc(titleCase(k))}`,
    }));
    const rankSection = bfSection('Setup mix', 'rule-based tags, first match wins — counts, not an edge', bfRankBars(items));

    return histSection + rankSection;
  }

  window.BRIEFINGS.swing = {
    views: [
      { id: 'brief', label: 'Briefing', tip: 'Score-ranked shortlist — organizing heuristic, not a confirmed edge', html: swingBrief },
      { id: 'dist', label: 'Score & Setups', tip: 'Where the board sits on Score, and the rule-based setup mix', html: swingDist },
    ],
  };
})();
/* ============================================================================
   Briefing views for volume (Volume Climax), candles (Candlesticks) and
   chartpat (Chart Patterns). Built strictly on the bf* helpers from
   briefing.js and the esc/isNil/fmtNum/fmtInt/fmtPct/fmtSignedPct/tvUrl/
   heatStyle/sectorColor globals from app.js — nothing else is assumed global,
   so a few small private formatters/labels live here instead of relying on
   app.js internals (fmtSigned, prettyTag, CANDLE_LABELS, CHARTPAT_LABELS)
   that are not on the guaranteed-available list.
   ========================================================================= */

(function () {
  'use strict';

  window.BRIEFINGS = window.BRIEFINGS || {};

  /* ---------------------------- private helpers ---------------------------- */

  // signed numeric string, e.g. -1.51 -> "-1.51", 2 -> "+2.00" (NOT a percent)
  function bbSigned(v, d) {
    if (isNil(v)) return '—';
    return (v > 0 ? '+' : '') + fmtNum(v, d == null ? 2 : d);
  }

  // "near_ma" -> "Near ma"-ish -> we title-case every word
  function bbCap(s) {
    if (isNil(s) || s === '') return '—';
    return String(s).replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
  }

  const BB_CANDLE_LABELS = {
    hammer: 'Hammer', shooting_star: 'Shooting Star',
    bull_engulf: 'Bullish Engulfing', bear_engulf: 'Bearish Engulfing',
    morning_star: 'Morning Star', evening_star: 'Evening Star',
    piercing: 'Piercing Line', dark_cloud: 'Dark Cloud Cover',
    harami_bull: 'Bullish Harami', harami_bear: 'Bearish Harami',
    doji: 'Doji', three_white: 'Three White Soldiers', three_black: 'Three Black Crows',
  };
  const BB_CHARTPAT_LABELS = {
    bull_flag: 'Bull Flag', bear_flag: 'Bear Flag', pennant: 'Pennant',
    asc_triangle: 'Ascending Triangle', desc_triangle: 'Descending Triangle',
    sym_triangle: 'Symmetrical Triangle', cup_handle: 'Cup & Handle',
    double_bottom: 'Double Bottom', double_top: 'Double Top',
  };

  const VOL_MID = 53; // splits Korea (~47 region avg) from everywhere else (~55-61)

  /* ================================ VOLUME ================================ */

  window.BRIEFINGS.volume = {
    views: [
      {
        id: 'brief', label: 'Briefing',
        tip: 'A ranked shortlist of fresh, strong-closing climax bars in markets where climaxes actually resolve up — plus the honest region split.',
        html: ctx => {
          const { env, rows } = ctx;
          const totalN = rows.length;
          const regions = [...new Set(rows.map(r => r.region).filter(Boolean))];
          const korRows = rows.filter(r => r.region === 'Korea');
          const nonKor = rows.filter(r => r.region !== 'Korea');
          const korPct = totalN ? korRows.length / totalN * 100 : 0;
          const korUp = bfMean(korRows, 'pool_up20');
          const restUp = bfMean(nonKor, 'pool_up20');
          const accumN = rows.filter(r => r.bar_type === 'accum').length;
          const accumPct = totalN ? accumN / totalN * 100 : 0;
          const freshN = rows.filter(r => typeof r.days_ago === 'number' && r.days_ago <= 20).length;
          const hveN = rows.filter(r => r.tier === 'HVE').length;
          const avgUp = bfMean(rows, 'pool_up20');

          const head = bfHead([
            { value: esc(env.as_of || '—'), label: 'as of' },
            { value: fmtInt(totalN), label: 'climax bars on screen' },
            /* with one region on screen its NAME is the useful fact, not a count
               of "1"; and the Korea gauge is noise when Korea is not present */
            regions.length === 1
              ? { value: esc(regions[0]), label: 'market' }
              : { value: fmtInt(regions.length), label: 'regions', tip: 'Distinct markets represented in the current filter' },
            korRows.length
              ? { value: fmtPct(korPct), label: 'Korean', tone: 'bear', tip: 'Share of the current scan sitting in Korea — the one region where a climax has historically marked a top, not a launch' }
              : null,
            { value: fmtPct(accumPct), label: 'accumulation', tone: 'bull', tip: 'Up bars that closed in the top 40% of their range — buyers won the day' },
            { value: fmtInt(freshN), label: 'inside 20d', tip: 'Climax events that printed within the last 20 sessions' },
            { value: fmtInt(hveN), label: 'all-time-high vol', tip: 'HVE tier — the highest volume this name has ever printed' },
            { value: fmtPct(avgUp), label: 'avg Base Up20', tip: 'Mean measured 20-session up-rate across every row on screen, pooled by region first' },
          ]);

          const tone = korRows.length && korPct >= 35 ? 'warn' : bfTone(avgUp, VOL_MID);
          /* Korea only earns the headline when Korea is actually on screen. With
             the default S&P filter it never is, and leading with "0.0% of them
             Korean" spent the most valuable line on the page saying nothing. */
          const topRegion = bfCountBy(rows, 'region')[0];
          const headline = korRows.length
            ? `${fmtInt(totalN)} record-volume bars on screen, ${fmtPct(korPct)} of them Korean — the one region where a climax marks a top (avg Base Up20 ${fmtPct(korUp)}) rather than a launch (${fmtPct(restUp)} elsewhere on screen).`
            : `${fmtInt(totalN)} record-volume bars on screen` +
              (topRegion ? `, mostly ${esc(topRegion[0])}` : '') +
              ` — climaxes here have resolved higher 20 sessions later ${fmtPct(avgUp)} of the time.` +
              (freshN ? ` ${fmtInt(freshN)} printed inside the last 20 sessions.` : ' None are fresh — this is a stale population.');
          const verdict = bfVerdict(tone, headline,
            `${fmtInt(accumN)} of ${fmtInt(totalN)} closed as accumulation (strong up bars) — that subset, filtered by region strength, tier and recency, is the shortlist below.`
          );

          // ---- shortlist: fresh, strong-closing accumulation climaxes, ranked
          // by the region's own measured base rate. Korea is scored down hard
          // on purpose (net-bearish region), not filtered out — if the user's
          // own filters isolate Korea, it still shows, flagged.
          const scoreFn = r => {
            if (isNil(r.pool_up20)) return null;
            let s = r.pool_up20 * 2;
            s += r.tier === 'HVE' ? 8 : r.tier === 'HVY' ? 4 : 0;
            s += isNil(r.close_loc) ? 0 : r.close_loc * 18;
            s += Math.max(0, 1 - (r.days_ago || 0) / 60) * 16;
            if (r.region === 'Korea') s -= 30;
            return s;
          };
          const candidates = rows.filter(r => r.bar_type === 'accum');
          const pool = bfBySymbol(bfLiquid(candidates), scoreFn);
          const top = bfTop(pool, scoreFn, 10);

          const cards = top.map(r => {
            const topPct = isNil(r.close_loc) ? null : Math.round((1 - r.close_loc) * 100);
            const isKorea = r.region === 'Korea';
            const cardTone = isKorea ? 'bear' : bfTone(r.pool_up20, VOL_MID);
            /* "closed in the top 0% of its range" is technically what a close
               at the high computes to, and reads like a bug. Say it in words. */
            const closePhrase = topPct == null ? 'closed mid-range'
              : topPct <= 2 ? 'closed at the very high of its range'
              : topPct >= 98 ? 'closed at the very low of its range'
              : `closed in the top ${topPct}% of its range`;
            const why = `${esc(r.tier)} climax ${fmtInt(r.days_ago)}d ago, ${closePhrase}` +
              `, in ${esc(r.region)} where similar climaxes ` +
              `have resolved higher 20 sessions later ${fmtPct(r.pool_up20)} of the time (n=${fmtInt(r.pool_n)})` +
              (isKorea ? ' — Korea skews net bearish region-wide; this row is the exception, not the rule.' : '.');
            return {
              symbol: r.symbol, name: r.name, sector: r.sector,
              tone: cardTone, badge: r.region, badgeTone: cardTone,
              tip: isKorea ? `${r.symbol} — Korean climaxes resolve net bearish region-wide; open the chart before acting` : undefined,
              why,
              metrics: [
                { k: 'Base Up20', v: fmtPct(r.pool_up20), tone: bfTone(r.pool_up20, 50), tip: 'Measured share of similar past climaxes (same tier × bar-type × trend), pooled within this region first, that closed higher 20 sessions later' },
                { k: 'Tier', v: esc(r.tier), tip: 'HVQ = highest volume this quarter, HVY = this year, HVE = ever' },
                { k: 'Fresh', v: fmtInt(r.days_ago) + 'd', tip: 'Sessions since the climax bar printed' },
                { k: 'RVOL', v: fmtNum(r.rvol, 1) + 'x', tip: 'Volume on the event day vs its own 20-day average' },
                bfEarn(r),
              ],
            };
          });

          const body = bfSection('Fresh accumulation climaxes', 'ranked by region base rate × tier × recency × close strength — Korea de-ranked, not hidden', bfCards(cards));
          const note = bfNote('Ranked only on PLAYBOOK <code>use</code> columns — region, tier, bar_type — plus how fresh the climax is and how strong the close was. Near-MA confluence (<code>avoid</code>) plays no part: it measurably does not improve the base rate. Korea is scored down on purpose: region-wide, a Korean climax has resolved higher only ' +
            fmtPct(korUp == null ? 47.3 : korUp) + ' of the time historically, against the mid-50s to low-60s everywhere else — a different event, not a weaker version of the same one.');

          return head + verdict + body + note;
        },
      },
      {
        id: 'matrix', label: 'Region × Tier',
        tip: 'Where the base rate actually diverges by market, plus how stale the current population is.',
        html: ctx => {
          const { rows } = ctx;
          if (!rows.length) return bfEmpty('No climax bars match the current filters.');

          const regions = [...new Set(rows.map(r => r.region).filter(Boolean))];
          const regionOrder = regions
            .map(rg => [rg, bfMean(rows.filter(r => r.region === rg), 'pool_up20')])
            .sort((a, b) => (isNil(b[1]) ? -999 : b[1]) - (isNil(a[1]) ? -999 : a[1]))
            .map(x => x[0]);
          const tiers = ['HVQ', 'HVY', 'HVE'];

          const matrix = bfMatrix(
            regionOrder.map(rg => [rg, rg]),
            tiers.map(t => [t, t]),
            (rk, ck) => {
              const sub = rows.filter(r => r.region === rk && r.tier === ck);
              if (!sub.length) return null;
              const avg = bfMean(sub, 'pool_up20');
              return {
                v: avg, txt: fmtPct(avg), sub: `n=${fmtInt(sub.length)}`,
                tone: bfTone(avg, 50),
                tip: `${fmtInt(sub.length)} ${ck} climaxes in ${rk}: measured ${fmtPct(avg)} closed higher 20 sessions later (region-pooled base rate)`,
              };
            },
            { mid: 50, span: 8, corner: 'Region' }
          );

          const histVals = rows.map(r => r.days_ago).filter(v => typeof v === 'number' && isFinite(v));
          const hist = bfHist(histVals, { mid: 90, invert: true, bins: 24, fmt: v => fmtInt(v) + 'd' });

          return bfSection('Base Up20 by region × tier', 'each cell = the measured 20-session up-rate for that region/tier bucket, shaded around 50% — this is the Korea-vs-Taiwan divergence made visual', matrix) +
            bfSection('How stale is this population', 'sessions since the climax bar printed — green = inside ~3 months, red = older', hist);
        },
      },
    ],
  };

  /* =============================== CANDLES ================================ */

  window.BRIEFINGS.candles = {
    views: [
      {
        id: 'brief', label: 'Briefing',
        tip: 'What actually printed, sorted by participation inside a coherent context — a description of the tape, not a signal.',
        html: ctx => {
          const { env, rows } = ctx;
          const totalN = rows.length;
          const nEvents = env.n_events;
          const patterns = [...new Set(rows.map(r => r.pattern).filter(Boolean))];
          const avgRvol = bfMean(rows, 'rvol');
          const pullbackN = rows.filter(r => r.trend_ctx === 'pullback').length;
          const extendedN = rows.filter(r => r.trend_ctx === 'extended').length;
          const bullN = rows.filter(r => r.dir === 'bull').length;
          const bearN = rows.filter(r => r.dir === 'bear').length;
          const isCoherent = r => (r.dir === 'bull' && r.trend_ctx === 'pullback') || (r.dir === 'bear' && r.trend_ctx === 'extended');
          const coherentN = rows.filter(isCoherent).length;

          const head = bfHead([
            { value: esc(env.as_of || '—'), label: 'as of' },
            { value: fmtInt(totalN), label: 'fresh prints', tip: 'Candlestick patterns completed within the last few sessions' },
            { value: fmtInt(patterns.length), label: 'distinct patterns' },
            { value: fmtInt(bullN), label: 'bullish', tone: 'bull' },
            { value: fmtInt(bearN), label: 'bearish', tone: 'bear' },
            { value: fmtNum(avgRvol, 2) + 'x', label: 'avg RVOL' },
            { value: fmtInt(coherentN), label: 'in-context', tip: 'Bullish pattern after a pullback, or bearish pattern after an extension — the context each pattern’s own definition assumes' },
            { value: fmtInt(nEvents), label: 'events behind the odds', tip: 'Historical occurrences in the 2026-07-15 matched-control audit that produced every measured rate on this tab' },
          ]);

          const verdict = bfVerdict('info',
            `${fmtInt(totalN)} candlestick prints across ${fmtInt(patterns.length)} patterns today — the 2026-07-15 audit of ${fmtInt(nEvents)} historical events found not one of the 13 patterns beats a matched control, so this is a description of the tape, not a ranked signal.`,
            `${fmtInt(pullbackN)} printed after a pullback and ${fmtInt(extendedN)} after an extension — read Pattern + Trend ctx together before RVOL, never Edge10 or Up10 alone.`
          );

          const coherentRows = rows.filter(isCoherent);
          const candidates = coherentRows.length >= 8 ? coherentRows : rows;
          const pool = bfBySymbol(bfLiquid(candidates), r => r.rvol);
          const top = bfTop(pool, r => r.rvol, 10);

          const cards = top.map(r => {
            const label = BB_CANDLE_LABELS[r.pattern] || bbCap(r.pattern);
            const inCtx = isCoherent(r);
            const why = `${esc(label)} (${esc(r.dir)}) completed ${fmtInt(r.days_ago)}d ago at ${fmtNum(r.rvol, 2)}x average volume, ` +
              `in a ${esc(bbCap(r.trend_ctx)).toLowerCase()} context, ${esc(bbCap(r.side200)).toLowerCase()} the 200-SMA — ` +
              (inCtx ? 'the context this shape’s own definition assumes.' : 'outside the context its own definition assumes.');
            return {
              symbol: r.symbol, name: r.name, sector: r.sector,
              tone: r.dir === 'bull' ? 'bull' : r.dir === 'bear' ? 'bear' : 'flat',
              badge: label, badgeTone: r.dir === 'bull' ? 'bull' : r.dir === 'bear' ? 'bear' : 'flat',
              why,
              metrics: [
                { k: 'RVOL', v: fmtNum(r.rvol, 2) + 'x', tip: 'Volume on the pattern’s completion bar vs its own 20-day average — the participation behind the print' },
                { k: 'Trend ctx', v: esc(bbCap(r.trend_ctx)), tip: 'Prior 10-bar move in ATRs: pullback (≥2 ATR down), extended (≥2 ATR up), or flat' },
                { k: '200-SMA', v: esc(bbCap(r.side200)), tip: 'Which side of its 200-day SMA the stock printed the pattern on' },
                { k: 'Age', v: fmtInt(r.days_ago) + 'd', tip: 'Sessions since the pattern’s completion bar' },
                bfEarn(r),
              ],
            };
          });

          const body = bfSection('Notable prints', 'sorted by RVOL (participation) within a coherent trend context — what actually deserves a chart look', bfCards(cards));
          const note = bfNote('This is a shortlist of PRINTS, not a ranking of odds. The 2026-07-15 audit — full universe, ' + fmtInt(nEvents) + ' historical events, matched controls (same prior-move gate × trend context × 200-SMA side × regime × region) — found not one of the 13 candlestick patterns beats its control: edges span −1.9pp to +1.3pp, inside the noise band, and 0 of 15 tests survive Benjamini-Hochberg correction. Cards above are sorted ONLY by RVOL inside the context each pattern’s own definition assumes. Edge10, Up10 and Exp R (PLAYBOOK <code>avoid</code>) play no part in the ranking — read them as description, not odds.');

          return head + verdict + body + note;
        },
      },
      {
        id: 'matrix', label: 'Pattern × Context',
        tip: 'Where the prints cluster today — pure description, no odds attached.',
        html: ctx => {
          const { rows } = ctx;
          if (!rows.length) return bfEmpty('No candlestick prints match the current filters.');

          const patCounts = bfCountBy(rows, 'pattern');
          const patterns = patCounts.map(([p]) => p);
          const ctxs = ['pullback', 'flat', 'extended'];

          const matrix = bfMatrix(
            patterns.map(p => [p, BB_CANDLE_LABELS[p] || bbCap(p)]),
            ctxs.map(c => [c, bbCap(c)]),
            (rk, ck) => {
              const sub = rows.filter(r => r.pattern === rk && r.trend_ctx === ck);
              if (!sub.length) return null;
              return {
                v: sub.length, txt: fmtInt(sub.length), tone: 'flat',
                tip: `${fmtInt(sub.length)} ${BB_CANDLE_LABELS[rk] || bbCap(rk)} prints in a ${bbCap(ck)} context. Counts only — no pattern here beat a matched control.`,
              };
            },
            { corner: 'Pattern' }
          );

          const rankBars = bfRankBars(
            patCounts.map(([p, n]) => ({ label: BB_CANDLE_LABELS[p] || bbCap(p), v: n, tone: 'info', tip: `${fmtInt(n)} ${BB_CANDLE_LABELS[p] || bbCap(p)} prints on screen` })),
            { fmt: fmtInt }
          );

          return bfSection('Pattern × trend context', 'counts only — labelled description, not a ranking; no pattern here beats a matched control', matrix) +
            bfSection('Pattern frequency', 'how often each shape printed in the current scan', rankBars);
        },
      },
    ],
  };

  /* ============================== CHARTPAT ================================= */

  window.BRIEFINGS.chartpat = {
    views: [
      {
        id: 'brief', label: 'Briefing',
        tip: 'Trade geometry ranked by how close the decision is and how the structure prices the trade — direction is not implied.',
        html: ctx => {
          const { env, rows } = ctx;
          const totalN = rows.length;
          const formingN = rows.filter(r => r.status === 'forming').length;
          const breakoutN = rows.filter(r => r.status === 'breakout').length;
          const nearN = rows.filter(r => typeof r.dist_trigger_atr === 'number' && Math.abs(r.dist_trigger_atr) <= 0.5).length;
          const avgRR = bfMean(rows, 'rr');
          const patterns = [...new Set(rows.map(r => r.pattern).filter(Boolean))];

          const head = bfHead([
            { value: esc(env.as_of || '—'), label: 'as of' },
            { value: fmtInt(totalN), label: 'structures on screen' },
            { value: fmtInt(patterns.length), label: 'patterns' },
            { value: fmtInt(formingN), label: 'forming', tone: 'warn', tip: 'Geometry in place, trigger not yet crossed' },
            { value: fmtInt(breakoutN), label: 'breakout', tip: 'Trigger crossed within the last 5 sessions' },
            { value: fmtInt(nearN), label: 'within ±0.5 ATR of trigger', tone: 'info', tip: 'A decision is imminent on these names' },
            { value: fmtNum(avgRR, 2), label: 'avg R:R' },
          ]);

          const verdict = bfVerdict('info',
            `${fmtInt(totalN)} chart structures on screen, ${fmtInt(nearN)} of them within half an ATR of their trigger — the geometry is real, but the 2026-07-15 audit found none of the ${fmtInt(patterns.length)} patterns here beats a matched control on direction.`,
            `Use Status, Dist→Trig and R:R to plan the trade itself; take the directional call from other evidence.`
          );

          // ---- rank on geometry only: how near the decision is, and how the
          // structure prices the trade. Status is shown, not scored, since
          // both forming (level ahead) and fresh breakout (level just crossed)
          // are legitimately actionable.
          const scoreFn = r => {
            if (isNil(r.dist_trigger_atr) || isNil(r.rr)) return null;
            const proximity = Math.max(0, 6 - Math.min(6, Math.abs(r.dist_trigger_atr)));
            const rrScore = Math.min(r.rr, 5);
            return proximity * 5 + rrScore * 4;
          };
          const pool = bfBySymbol(bfLiquid(rows), scoreFn);
          const top = bfTop(pool, scoreFn, 10);

          const cards = top.map(r => {
            const label = BB_CHARTPAT_LABELS[r.pattern] || bbCap(r.pattern);
            const statusLabel = r.status === 'forming' ? 'Forming' : 'Breakout';
            const badgeTone = r.status === 'forming' ? 'warn' : (r.dir === 'bear' ? 'bear' : 'bull');
            const distTxt = bbSigned(r.dist_trigger_atr, 2);
            const why = `${esc(label)} (${esc(r.dir)}), ${statusLabel.toLowerCase()}, ${distTxt} ATR ${r.dist_trigger_atr >= 0 ? 'past' : 'from'} the trigger, R:R ${fmtNum(r.rr, 2)} — trigger ${fmtNum(r.trigger_price, 2)}, stop ${fmtNum(r.stop_price, 2)}, target ${fmtNum(r.target_mm, 2)}.`;
            return {
              symbol: r.symbol, name: r.name, sector: r.sector,
              tone: badgeTone, badge: `${label} · ${statusLabel}`, badgeTone,
              why,
              metrics: [
                { k: 'Trigger', v: fmtNum(r.trigger_price, 2), tip: 'Price that completes the pattern' },
                { k: 'Stop', v: fmtNum(r.stop_price, 2), tip: 'Invalidation level — a close beyond it kills the setup' },
                { k: 'Target', v: fmtNum(r.target_mm, 2), tip: 'Measured-move projection (pattern size added to the trigger)' },
                { k: 'R:R', v: fmtNum(r.rr, 2), tone: bfTone(r.rr, 2), tip: 'Reward ÷ risk implied by the structure’s own geometry' },
                { k: 'Dist→Trig', v: distTxt + ' ATR', tip: 'Distance from the trigger in ATR(14) units — near zero means a decision is imminent' },
                bfEarn(r),
              ],
            };
          });

          const body = bfSection('Trade geometry', 'ranked by proximity to the trigger and R:R — status and direction are context, not a forecast', bfCards(cards));
          const note = bfNote('Ranked only on PLAYBOOK <code>use</code> columns — status, dist_trigger_atr, R:R — the trade-management geometry that survives audit. Brk%, Tgt%, Up10 and Exp R (<code>avoid</code>) are deliberately left out of the ranking: the 2026-07-15 audit (181k instances, matched controls, date-clustered) found 0 of 9 patterns beat their control and 0 of 36 tests survive Benjamini-Hochberg correction — Brk% and Tgt% are pure geometry (a matched control with the same trigger/stop distances scores within ~1pp), not a forecast. Take the direction from other evidence; use these levels — trigger, stop, target, R:R — to size and manage whatever trade you decide to take.');

          return head + verdict + body + note;
        },
      },
      {
        id: 'dist', label: 'Trigger Distance',
        tip: 'How close each structure sits to its decision line, and where patterns cluster by status.',
        html: ctx => {
          const { rows } = ctx;
          if (!rows.length) return bfEmpty('No chart patterns match the current filters.');

          const dvals = rows.map(r => r.dist_trigger_atr).filter(v => typeof v === 'number' && isFinite(v));
          const hist = bfHist(dvals, { mid: 0, bins: 24, fmt: v => bbSigned(v, 1) });

          const patCounts = bfCountBy(rows, 'pattern');
          const patterns = patCounts.map(([p]) => p);
          const statuses = ['forming', 'breakout'];
          const matrix = bfMatrix(
            patterns.map(p => [p, BB_CHARTPAT_LABELS[p] || bbCap(p)]),
            statuses.map(s => [s, bbCap(s)]),
            (rk, ck) => {
              const sub = rows.filter(r => r.pattern === rk && r.status === ck);
              if (!sub.length) return null;
              const avgDist = bfMean(sub, 'dist_trigger_atr');
              return {
                v: sub.length, txt: fmtInt(sub.length), sub: `${bbSigned(avgDist, 1)} ATR`, tone: 'flat',
                tip: `${fmtInt(sub.length)} ${BB_CHARTPAT_LABELS[rk] || bbCap(rk)} in ${bbCap(ck)}; average ${bbSigned(avgDist, 1)} ATR from the trigger`,
              };
            },
            { corner: 'Pattern' }
          );

          return bfSection('Distance to trigger (ATR)', 'centred on 0 — the decision line; near zero on either side means a decision is imminent', hist) +
            bfSection('Pattern × status', 'counts, with the average distance to trigger for each bucket', matrix);
        },
      },
    ],
  };
})();
/* ============================================================================
   BRIEFING views for Options Scanner (options) and Open Interest (oi).

   options — PLAYBOOK use: straddle_edge, rv_pctile, days_to_earnings.
   RV percentile is the regime switch: >80 = defined-risk premium SELLING
   only; <30 with a near catalyst = the window for long premium. This tab is
   split into those two opposite pools on purpose — the user's default style
   is far-OTM long calls, and mixing "rich, sell-only" names with "cheap,
   buy-window" names into one list would launder the very regime split the
   playbook exists to enforce. Most rows (~3 in 4) have no live option chain
   (vendor coverage gap); those still carry the realized-vol block and are
   ranked on it, never dropped silently.

   Note on straddle_edge direction: per this tab's own column contract
   (emp_move ÷ exp_move), edge > 1 means the stock's real move has
   historically been BIGGER than what options priced in — i.e. options were
   CHEAP (long-premium territory); edge < 1 means options were RICH (sell
   territory). Sell candidates below are gated on RV %ile > 80 and/or
   straddle_edge < 1 accordingly.

   oi — PLAYBOOK use: book, oi_total, c_dist_pct. A positioning MAP, not a
   signal — no forward base rates attached. NEAR book (expiries <=90d) has
   real pin power; LONG book is sticky institutional OI that won't move
   price this week. Rows are exploded one-per-strike-rank; rank 1 within a
   (symbol, book) is the heaviest call AND heaviest put strike for that
   symbol/book, so it is the natural dedupe key for the "map" views.
   ========================================================================= */

(function () {

  /* ------------------------------ shared ---------------------------------- */

  function pctOf(n, d) { return d > 0 ? (n / d) * 100 : 0; }
  function sgn(v, d) { if (isNil(v)) return null; return (v > 0 ? '+' : '') + fmtNum(v, d == null ? 1 : d); }

  /* ============================================================================
     OPTIONS
     ========================================================================= */

  const RV_SELL = 80;
  const RV_BUY = 30;
  const CATALYST_DTE = 21;

  function hasChain(r) { return !isNil(r.straddle_edge); }

  function sellQualifies(r) {
    if (isNil(r.rv_pctile)) return false;
    return r.rv_pctile > RV_SELL || (hasChain(r) && r.straddle_edge < 1);
  }
  function sellScore(r) {
    // chain-covered names rank above RV-only names; within chain-covered,
    // richer (lower edge) first, RV %ile as tiebreak. RV-only names rank
    // among themselves by RV %ile, always below the chain-covered tier.
    if (hasChain(r)) return 1000 - r.straddle_edge * 80 + (r.rv_pctile || 0) / 1000;
    return (r.rv_pctile || 0) / 1e6;
  }
  function sellWhy(r) {
    if (hasChain(r)) {
      const rich = r.straddle_edge < 1;
      return `${rich ? 'Rich' : 'High-RV'} tape: straddle edge ${fmtNum(r.straddle_edge, 2)} ` +
        `(options have ${rich ? 'cost more than' : 'roughly tracked'} the stock's own ${fmtPct(r.emp_move)} empirical move) ` +
        `at the ${fmtNum(r.rv_pctile, 0)}th RV percentile — defined-risk selling only.`;
    }
    return `No live option chain for this name — RV20 alone sits at the ${fmtNum(r.rv_pctile, 0)}th percentile of its own ` +
      `trailing year (empirical move ${fmtPct(r.emp_move)}). There is no priced edge to measure here; treat this as a regime ` +
      `flag, not a fill you can check.`;
  }
  function sellCard(r, i) {
    const chain = hasChain(r);
    const metrics = [
      {
        k: 'RV %ile', v: fmtNum(r.rv_pctile, 0), tone: (!isNil(r.rv_pctile) && r.rv_pctile > RV_SELL) ? 'bear' : undefined,
        tip: 'RV percentile: where this name’s realized 20-day volatility ranks against its own trailing year, 0–100. Above 80 = already unusually vol-heavy.',
      },
      {
        k: 'Edge', v: chain ? fmtNum(r.straddle_edge, 2) : null, tone: (chain && r.straddle_edge < 1) ? 'bear' : undefined,
        tip: 'Straddle edge = the stock’s real historical move ÷ the option-implied move. Below 1 = options have cost more than the stock actually delivers (rich, seller-friendly); above 1 = cheap (buyer-friendly).',
      },
      {
        k: 'VRP', v: chain && !isNil(r.vrp) ? sgn(r.vrp, 1) + ' pts' : null,
        tip: 'Volatility risk premium: implied volatility minus realized volatility, in vol points. Positive = the option market is charging more than the stock has actually delivered.',
      },
      {
        k: 'Spread %', v: chain ? fmtPct(r.atm_spread_pct) : null,
        tip: 'At-the-money bid/ask spread as a % of the mid price — your round-trip execution cost.',
      },
    ];
    const earn = bfEarn(r);
    if (earn) metrics.push(earn);
    return {
      symbol: r.symbol, name: r.name, sector: r.sector, rank: i + 1,
      tone: 'bear',
      badge: chain ? (r.straddle_edge < 1 ? 'RICH · SELL' : 'HIGH RV · SELL') : 'RV ONLY · SELL',
      badgeTone: 'bear',
      why: sellWhy(r),
      metrics,
    };
  }

  function longQualifies(r) {
    return !isNil(r.rv_pctile) && r.rv_pctile < RV_BUY && !isNil(r.days_to_earnings) && r.days_to_earnings <= CATALYST_DTE;
  }
  function longScore(r) {
    return (RV_BUY - r.rv_pctile) * 2 - r.days_to_earnings;
  }
  function longCard(r, i) {
    const chain = hasChain(r);
    const why = `RV sits at just the ${fmtNum(r.rv_pctile, 0)}th percentile of its own year with earnings ${fmtInt(r.days_to_earnings)}d out ` +
      `— quiet, coiled vol running into a real catalyst` +
      (chain
        ? `, and the chain currently prices a straddle edge of ${fmtNum(r.straddle_edge, 2)} (${r.straddle_edge > 1 ? 'still on the cheap side' : 'already rich — check the fill before paying up'}).`
        : ` — no live chain to confirm pricing, so check the actual quote before you pay for premium.`);
    const metrics = [
      {
        k: 'RV %ile', v: fmtNum(r.rv_pctile, 0), tone: 'bull',
        tip: 'RV percentile: where this name’s realized 20-day volatility ranks against its own trailing year, 0–100. Below 30 = unusually calm right now.',
      },
      {
        k: 'Emp move', v: fmtPct(r.emp_move),
        tip: 'Median absolute move this stock actually made over a comparable horizon across the last 3 years — the empirical, not textbook, yardstick.',
      },
      {
        k: 'Edge', v: chain ? fmtNum(r.straddle_edge, 2) : null, tone: (chain && r.straddle_edge > 1) ? 'bull' : undefined,
        tip: 'Straddle edge = the stock’s real historical move ÷ the option-implied move. Above 1 = options have been cheap vs what the stock actually does.',
      },
      {
        k: 'IV30', v: chain ? fmtPct(r.iv30) : null,
        tip: 'At-the-money implied volatility, ~30-day expiry.',
      },
    ];
    const earn = bfEarn(r);
    if (earn) metrics.push(earn);
    return {
      symbol: r.symbol, name: r.name, sector: r.sector, rank: i + 1,
      tone: 'bull', badge: 'LONG PREMIUM', badgeTone: 'bull',
      why, metrics,
    };
  }

  function optionsBriefHtml(ctx) {
    const rows = ctx.rows, all = ctx.all, env = ctx.env;
    const withRv = rows.filter(r => !isNil(r.rv_pctile));
    const chainRows = rows.filter(hasChain);
    const medRv = bfMedian(rows, 'rv_pctile');

    const sellPool = bfBySymbol(bfLiquid(rows).filter(sellQualifies), sellScore);
    const longPool = bfBySymbol(bfLiquid(rows).filter(longQualifies), longScore);
    const sellTop = bfTop(sellPool, sellScore, 10).map(sellCard);
    const longTop = bfTop(longPool, longScore, 8).map(longCard);

    const sellShare = pctOf(sellPool.length, withRv.length);
    const longShare = pctOf(longPool.length, withRv.length);
    const noChainShare = pctOf(withRv.length - chainRows.length, withRv.length);

    const tone = sellPool.length > longPool.length * 1.5 ? 'bear'
      : longPool.length > sellPool.length ? 'bull' : 'warn';
    const headline = sellPool.length > longPool.length
      ? `${fmtInt(sellPool.length)} names sit in a SELL-premium regime vs ${fmtInt(longPool.length)} in a long-premium window — a tape that is hostile to buying far-OTM calls right now.`
      : `${fmtInt(longPool.length)} names sit in a long-premium window vs ${fmtInt(sellPool.length)} flagged sell-only — a rarer, more workable tape for buying premium.`;
    const sub = `Median RV percentile across ${fmtInt(withRv.length)} names in view is ${fmtNum(medRv, 0)}. ` +
      `${fmtInt(chainRows.length)} of them carry a live option chain; the rest are RV-only reads.`;

    return bfHead([
      { value: fmtInt(rows.length), label: 'names in view', sub: `of ${fmtInt(all.length)} total`, tip: 'Rows after your current filters.' },
      { value: fmtInt(chainRows.length), label: 'chain-covered', sub: `of ${fmtInt(withRv.length)}`, tip: 'Names with a live option chain today. The rest carry realized-volatility data only — the vendor feed does not cover the whole universe.' },
      { value: fmtNum(medRv, 0), label: 'median RV %ile', tip: 'RV percentile: where 20-day realized volatility sits vs its own trailing year, 0–100.' },
      { value: fmtPct(sellShare), label: 'in sell-only regime', tone: sellShare > 40 ? 'bear' : 'flat', tip: 'Share of the view with RV %ile above 80 and/or a straddle edge below 1 (options priced rich vs the realized move).' },
      { value: fmtPct(longShare), label: 'in long-premium window', tone: 'bull', tip: 'Share of the view with RV %ile below 30 and earnings inside 21 days — quiet vol running into a catalyst.' },
      { value: esc(env.as_of || '—'), label: 'data as of' },
    ]) +
      bfVerdict(tone, headline, sub) +
      bfSection('Premium SELLING candidates', 'defined-risk only — RV %ile > 80 and/or a rich straddle edge, richest-and-highest-RV first', bfCards(sellTop)) +
      bfSection('Long-premium windows', 'RV %ile < 30 with earnings inside 21 days — quietest tape closest to its catalyst first', bfCards(longTop)) +
      bfNote(`RV percentile is the regime switch this tab is built around: above 80, defined-risk sell premium only; below 30 with a catalyst is the window for buying it. ` +
        `A straddle edge above 1 means options have historically underpriced this name’s real moves — cheap, buyer-friendly; below 1 they have overpriced it — rich, seller-friendly. ` +
        `${fmtPct(noChainShare)} of the rows here carry no live chain (vendor coverage gap) — those are ranked on the RV block alone and marked “RV only,” never dropped silently.`);
  }

  function optionsRegimesHtml(ctx) {
    const rows = ctx.rows;
    const rv = rows.map(r => r.rv_pctile).filter(v => typeof v === 'number' && isFinite(v));
    const below = rv.filter(v => v < RV_BUY).length;
    const mid = rv.filter(v => v >= RV_BUY && v <= RV_SELL).length;
    const above = rv.filter(v => v > RV_SELL).length;

    const bands = [
      { label: 'Below 30 — long-premium window', v: below, tone: 'bull', tip: 'RV percentile below 30: realized vol is unusually calm vs its own history.' },
      { label: '30–80 — neutral', v: mid, tone: 'info', tip: 'Neither regime extreme — no strong edge either way on RV alone.' },
      { label: 'Above 80 — sell-only', v: above, tone: 'bear', tip: 'RV percentile above 80: realized vol is already stretched — defined-risk selling only.' },
    ];

    const STRAT_TONE = { sell_premium: 'bear', long_premium: 'bull', pre_earnings_iv: 'warn', avoid_illiquid: 'flat', neutral: 'info' };
    const STRAT_TIP = {
      avoid_illiquid: 'Total open interest under 5,000 contracts or an ATM spread over 12% of mid — too costly to trade regardless of the read.',
      pre_earnings_iv: 'Earnings in 5–21 days — the window IV typically ramps into the event.',
      sell_premium: 'Rich vs realized — elevated VRP and RV %ile, no earnings before the near expiry.',
      long_premium: 'Cheap vs history in an uptrend — low VRP, straddle edge above 1.05.',
      neutral: 'No rule matched.',
    };
    const stratItems = bfCountBy(rows, 'strategy').map(([tag, n]) => ({
      label: String(tag).replace(/_/g, ' '), v: n, tone: STRAT_TONE[tag] || 'info',
      tip: STRAT_TIP[tag] || 'Rule-based strategy tag.',
    }));

    return bfSection('RV percentile — where the tape sits', `${fmtInt(rv.length)} names — regime lines at 30 and 80`,
      bfHist(rv, { lo: 0, hi: 100, bins: 25, mid: RV_SELL, invert: true, fmt: v => fmtNum(v, 0) + '%' }) +
        bfRankBars(bands, { fmt: fmtInt })
    ) +
      bfSection('Strategy tags', 'rule-based read, checked in precedence order', bfRankBars(stratItems, { fmt: fmtInt })) +
      bfNote('RV percentile stands in for IV rank until enough IV history accrues — it is the honest, always-available version of the same regime read.');
  }

  window.BRIEFINGS.options = {
    views: [
      { id: 'brief', label: 'Briefing', tip: 'Ranked setups split into the two regimes RV percentile actually names — sell-only vs long-premium — with an honest flag on names missing a live chain.', html: optionsBriefHtml },
      { id: 'regimes', label: 'Regimes', tip: 'Where RV percentile sits across the current view, with the 30/80 regime lines marked, plus the strategy-tag breakdown.', html: optionsRegimesHtml },
    ],
  };

  /* ============================================================================
     OPEN INTEREST
     ========================================================================= */

  function nearOf(rows) { return rows.filter(r => r.book === 'near' && r.rank === 1); }
  function longOf(rows) { return rows.filter(r => r.book === 'long' && r.rank === 1); }
  function biasTone(b) { return b === 'call_heavy' ? 'bull' : b === 'put_heavy' ? 'bear' : 'flat'; }

  function wallScore(r) {
    const cd = isNil(r.c_dist_pct) ? 999 : Math.abs(r.c_dist_pct);
    return (r.oi_total || 0) / (1 + cd);
  }

  function oiWhy(r) {
    const parts = [];
    if (!isNil(r.max_pain)) {
      parts.push(`Spot sits ${isNil(r.mp_dist_pct) ? '—' : fmtSignedPct(r.mp_dist_pct)} from max pain at $${fmtNum(r.max_pain, 2)}` +
        `${r.max_pain_exp ? ` (exp ${esc(String(r.max_pain_exp))})` : ''}.`);
    }
    if (!isNil(r.c_strike)) parts.push(`Nearest call wall: $${fmtNum(r.c_strike, 2)}, ${fmtSignedPct(r.c_dist_pct)} away, ${fmtInt(r.c_oi)} contracts.`);
    if (!isNil(r.p_strike)) parts.push(`Nearest put wall: $${fmtNum(r.p_strike, 2)}, ${fmtSignedPct(r.p_dist_pct)} away, ${fmtInt(r.p_oi)} contracts.`);
    return parts.join(' ');
  }

  function oiCard(r, i) {
    const metrics = [
      {
        k: 'Max pain', v: isNil(r.max_pain) ? null : `$${fmtNum(r.max_pain, 2)} · ${fmtSignedPct(r.mp_dist_pct)}`,
        tip: 'Max pain: the strike where, at expiry, the largest dollar value of outstanding options would expire worthless — a common but not guaranteed pin point for price into that date.',
      },
      {
        k: 'Call wall', v: isNil(r.c_strike) ? null : `$${fmtNum(r.c_strike, 2)} · ${fmtSignedPct(r.c_dist_pct)}`, tone: 'bull',
        tip: 'Heaviest call strike by open interest in the near (≤90d) book — the concentration that can cap price like resistance into expiry. For a far-OTM call buyer this is the wall between you and your strike.',
      },
      {
        k: 'Put wall', v: isNil(r.p_strike) ? null : `$${fmtNum(r.p_strike, 2)} · ${fmtSignedPct(r.p_dist_pct)}`, tone: 'bear',
        tip: 'Heaviest put strike by open interest in the near book — can act like support into expiry.',
      },
      {
        k: 'OI total', v: isNil(r.oi_total) ? null : fmtInt(r.oi_total),
        tip: 'Total open interest across the whole chain, contracts.',
      },
      {
        k: 'P/C', v: isNil(r.pc_ratio) ? null : fmtNum(r.pc_ratio, 2),
        tip: 'Put/call open-interest ratio. Above 1 = more puts outstanding than calls.',
      },
    ];
    const earn = bfEarn(r);
    if (earn) metrics.push(earn);
    const bias = r.oi_bias || 'mixed';
    return {
      symbol: r.symbol, name: r.name, sector: r.sector, rank: i + 1,
      tone: biasTone(bias),
      badge: String(bias).replace(/_/g, '-').toUpperCase(),
      badgeTone: biasTone(bias),
      why: oiWhy(r), metrics,
    };
  }

  function oiBriefHtml(ctx) {
    const rows = ctx.rows, all = ctx.all, env = ctx.env;
    const near = nearOf(rows);
    const bySym = bfBySymbol(rows, r => -r.rank);

    const medOi = bfMedian(near.length ? near : bySym, 'oi_total');
    const callHeavy = bySym.filter(r => r.oi_bias === 'call_heavy').length;
    const putHeavy = bySym.filter(r => r.oi_bias === 'put_heavy').length;
    const tight = bySym.filter(r => !isNil(r.mp_dist_pct) && Math.abs(r.mp_dist_pct) <= 3).length;
    const tightShare = pctOf(tight, bySym.length);

    const pool = bfBySymbol(bfLiquid(near), wallScore);
    const top = bfTop(pool, wallScore, 12).map(oiCard);

    const headline = near.length
      ? `${fmtInt(tight)} of ${fmtInt(bySym.length)} names sit within 3% of max pain — ` +
        `${tightShare > 30 ? 'pin pressure is live across a good chunk of the board into the next expiry' : 'most names still have room before max pain becomes a factor'}.`
      : `No near-book rows in the current filter — switch the Book filter to Near to see which strikes actually have pin power.`;

    const totalSymbols = new Set(all.map(r => r.symbol)).size;

    return bfHead([
      { value: fmtInt(bySym.length), label: 'symbols mapped', sub: `of ${fmtInt(totalSymbols)} total`, tip: 'Unique symbols with an open-interest read after your filters.' },
      { value: fmtInt(near.length), label: 'near-book (≤90d)', tip: 'Book = near: expiries out to 90 days — the walls with real pin power.' },
      { value: isNil(medOi) ? '—' : fmtInt(medOi), label: 'median OI', tip: 'Median total open interest across mapped names, contracts.' },
      { value: fmtInt(callHeavy), label: 'call-heavy', tone: 'bull', tip: 'Put/call OI ratio below 0.7.' },
      { value: fmtInt(putHeavy), label: 'put-heavy', tone: 'bear', tip: 'Put/call OI ratio above 1.3.' },
      { value: esc(env.as_of || '—'), label: 'data as of' },
    ]) +
      bfVerdict('info', headline, 'This is a positioning map, not a signal — no forward base rate is attached to book, open interest, or distance to any strike.') +
      bfSection('Near-book pin map', 'ranked by open interest and how close the nearest call wall sits to spot', bfCards(top)) +
      bfNote('Open interest and max pain describe where dealers and other traders are positioned today — they carry no measured forward edge. ' +
        'The NEAR book (≤90 days) is the one with real pin power; LONG-dated OI (91–365 days) is sticky institutional positioning that will not move price this week. ' +
        'For a far-OTM call buyer, the call wall above spot is the level worth knowing before you pick a strike — not a reason to expect a bounce off it.');
  }

  function oiPinMapHtml(ctx) {
    const rows = ctx.rows;
    const bySym = bfBySymbol(rows, r => -r.rank);
    const mp = bySym.map(r => r.mp_dist_pct).filter(v => typeof v === 'number' && isFinite(v));
    const maxAbs = mp.length ? Math.max(...mp.map(Math.abs), 1) : 10;

    const near1 = nearOf(rows);
    const long1 = longOf(rows);
    const biasKeys = [['call_heavy', 'Call-heavy'], ['balanced', 'Balanced'], ['put_heavy', 'Put-heavy']];
    const bookKeys = [['near', 'Near (≤90d)'], ['long', 'Long (91–365d)']];
    const bookRowMap = { near: near1, long: long1 };

    const cell = (rk, ck) => {
      const sub = (bookRowMap[rk] || []).filter(r => r.oi_bias === ck);
      if (!sub.length) return null;
      const medPc = bfMedian(sub, 'pc_ratio');
      return {
        v: sub.length,
        txt: fmtInt(sub.length),
        sub: isNil(medPc) ? '' : `P/C ${fmtNum(medPc, 2)}`,
        tone: biasTone(ck),
        tip: `${fmtInt(sub.length)} names in the ${rk} book tagged ${ck.replace(/_/g, '-')}, median put/call OI ratio ${isNil(medPc) ? '—' : fmtNum(medPc, 2)}.`,
      };
    };

    return bfSection('Distance to max pain', 'centred on 0 — negative means spot sits below max pain',
      bfHist(mp, { lo: -maxAbs, hi: maxAbs, mid: 0, bins: 24, fmt: v => fmtSignedPct(v) })) +
      bfSection('Book × bias', 'count of names and median put/call OI ratio per cell', bfMatrix(bookKeys, biasKeys, cell, { corner: 'Book' })) +
      bfNote('Still a map, not a signal: near-zero distance to max pain means pin pressure is plausible into that expiry, nothing more — no measured base rate says price actually lands there. ' +
        'Bias is a symbol-level read (from the overall put/call OI ratio), so the near/long split here shows which book covers which names, not two different opinions on the same name.');
  }

  window.BRIEFINGS.oi = {
    views: [
      { id: 'brief', label: 'Briefing', tip: 'Where price is pinned per symbol — max pain plus the heaviest call and put walls nearby. A positioning map, not a signal.', html: oiBriefHtml },
      { id: 'pinmap', label: 'Pin Map', tip: 'Distance-to-max-pain distribution, centred on zero, plus a book × bias breakdown.', html: oiPinMapHtml },
    ],
  };

})();
/* ============================================================================
   BRIEFINGS — macro, fx.

   Both tabs are small (≈48 / ≈31 rows), carry a 60-point spark on every row,
   and — per the PLAYBOOK — carry NO measured forward edge: they are context
   boards, not setup screens. So every row is shown, grouped into a plain
   `.bf-board` table (label/pair, last, chg legs, sparkline, z90, and either
   52w-range or trend), plus a second view that reads the same population as
   a heat grid / distribution. No bfCard, no tvUrl — these instruments don't
   resolve cleanly there, and a shortlist would misrepresent a board that is
   meant to be read, not ranked.
   ========================================================================= */

(function () {

  /* ------------------------------ shared bits ---------------------------- */

  function groupRows(rows, keyFn) {
    const m = new Map();
    for (const r of rows) {
      const k = keyFn(r);
      if (!m.has(k)) m.set(k, []);
      m.get(k).push(r);
    }
    return m;
  }

  /* adaptive level formatter — one column has to show 0.89 (a ratio), 18.1
     (VIX), 3.785 (a yield) and 7531.5 (an index future) side by side */
  function lvl(v) {
    if (isNil(v)) return '—';
    const a = Math.abs(v);
    const d = a >= 1000 ? 0 : a >= 100 ? 1 : a >= 10 ? 2 : a >= 1 ? 3 : 4;
    return fmtNum(v, d);
  }

  /* FX rates specifically: mirrors the app's own fmtRate bracket so this
     board reads the same as every other rate on the page */
  function fxLevel(v) {
    if (isNil(v)) return '—';
    const a = Math.abs(v);
    const d = a >= 100 ? 2 : a >= 1 ? 4 : 5;
    return fmtNum(v, d);
  }

  /* z90 is a stretch gauge, not a directional call — tone it by how extended
     it is, not by which way it points */
  function zTone(z) {
    if (isNil(z)) return 'flat';
    const a = Math.abs(z);
    return a >= 2 ? 'warn' : a >= 1 ? 'info' : 'flat';
  }
  function zTxt(z) {
    return isNil(z) ? '—' : (z >= 0 ? '+' : '') + fmtNum(z, 2);
  }
  const Z_TIP = 'z90 = how many standard deviations the latest level sits from its own 90-day average — the stretch gauge. Beyond ±2 is a statistical extreme; it flags mean-reversion risk, it is not a trade signal by itself.';

  /* ================================ MACRO ================================ */

  const MACRO_PRIORITY = ['Futures', 'Volatility', 'Rates', 'Credit'];

  function macroClsOrder(rows) {
    const seen = [];
    for (const r of rows) if (!seen.includes(r.cls)) seen.push(r.cls);
    return [...MACRO_PRIORITY.filter(c => seen.includes(c)), ...seen.filter(c => !MACRO_PRIORITY.includes(c))];
  }

  function fmtChg(v, isPts) {
    if (isNil(v)) return '—';
    return isPts ? (v > 0 ? '+' : '') + fmtNum(v, 2) : fmtSignedPct(v);
  }

  function prettyRegime(label) {
    if (isNil(label) || label === '') return '—';
    return String(label).replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase());
  }
  function regimeTone(label) {
    const s = String(label || '').toLowerCase();
    if (/risk.?on|bull/.test(s)) return 'bull';
    if (/risk.?off|bear|stress|panic/.test(s)) return 'bear';
    return 'warn';
  }

  /* the one sentence: equities vs. vol over 5 sessions, with rates/credit as
     supporting context — computed from the actual rows, not hardcoded */
  function macroRead(rows, all, regime) {
    const pick = sym => rows.find(r => r.symbol === sym) || (all || []).find(r => r.symbol === sym);
    const eq = pick('ES') || pick('SPY');
    const vol = pick('VIX');
    const rate = pick('US10Y');
    const credit = pick('HYG/LQD');
    const eq5 = eq && !isNil(eq.chg5d) ? eq.chg5d : null;
    const vol5 = vol && !isNil(vol.chg5d) ? vol.chg5d : null;

    let tone = 'warn', tiltLabel = 'Mixed';
    if (eq5 != null && vol5 != null) {
      if (eq5 > 0 && vol5 < 0) { tone = 'bull'; tiltLabel = 'Risk-on'; }
      else if (eq5 < 0 && vol5 > 0) { tone = 'bear'; tiltLabel = 'Risk-off'; }
      else { tone = 'warn'; tiltLabel = 'Mixed'; }
    }

    const bits = [];
    if (eq && eq5 != null) bits.push(`${esc(eq.label)} ${eq5 >= 0 ? 'up' : 'down'} ${fmtNum(Math.abs(eq5), 1)}% over 5 sessions`);
    if (vol && vol5 != null) bits.push(`the VIX ${vol5 >= 0 ? 'up' : 'down'} ${fmtNum(Math.abs(vol5), 1)}%`);
    const headline = bits.length
      ? `${tiltLabel} tape: ${bits.join(', while ')}.`
      : `${tiltLabel} tape — the anchor instruments (ES, VIX) aren't in the current view.`;

    const subBits = [];
    if (rate && !isNil(rate.chg5d)) subBits.push(`10Y yield ${rate.chg5d >= 0 ? '+' : ''}${fmtNum(rate.chg5d, 2)}pt over 5d`);
    if (credit && !isNil(credit.z90)) subBits.push(`credit appetite (HYG/LQD) z90 ${(credit.z90 >= 0 ? '+' : '') + fmtNum(credit.z90, 2)}`);
    const sub = subBits.join(' — ');

    return { tone, tiltLabel, headline, sub };
  }

  function macroBoard(rows) {
    const order = macroClsOrder(rows);
    const byCls = groupRows(rows, r => r.cls);
    const head = `<tr><th>Instrument</th><th>Last</th><th>1D</th><th>5D</th><th>Chart</th><th>Z90</th><th>52w Rng</th></tr>`;
    const body = order.map(cls => {
      const rs = byCls.get(cls) || [];
      const isPts = cls === 'Rates';
      const grp = `<tr class="bf-grp"><td colspan="7">${esc(cls)} <span class="muted">· ${rs.length}</span></td></tr>`;
      const trs = rs.map(r => (
        `<tr>` +
        `<td>${esc(r.label)}</td>` +
        `<td>${lvl(r.last)}</td>` +
        `<td class="${bfTone(r.chg1d, 0)}">${fmtChg(r.chg1d, isPts)}</td>` +
        `<td class="${bfTone(r.chg5d, 0)}">${fmtChg(r.chg5d, isPts)}</td>` +
        `<td>${bfSpark(r.spark)}</td>` +
        `<td class="${zTone(r.z90)}"${bfTip(Z_TIP)}>${zTxt(r.z90)}</td>` +
        `<td>${isNil(r.rng52w) ? '—' : fmtPct(r.rng52w)}</td>` +
        `</tr>`
      )).join('');
      return grp + trs;
    }).join('');
    return `<div class="bf-mx-wrap"><table class="bf-board"><thead>${head}</thead><tbody>${body}</tbody></table></div>`;
  }

  function macroStretchedList(rows) {
    return rows.filter(r => !isNil(r.z90) && Math.abs(r.z90) >= 2)
      .sort((a, b) => Math.abs(b.z90) - Math.abs(a.z90))
      .map(r => ({
        label: r.label,
        v: r.z90,
        tone: r.z90 >= 0 ? 'warn' : 'info',
        sub: `${fmtSignedPct(r.chg5d)} 5d`,
        tip: `${r.label}: z90 ${zTxt(r.z90)} — ${Math.abs(r.z90).toFixed(1)} std. dev. from its 90-day mean. Beyond ±2 is stretched; mean-reversion risk rises from here, it is not a directional call.`,
      }));
  }

  function macroMatrix(rows) {
    const order = macroClsOrder(rows);
    const byCls = groupRows(rows, r => r.cls);
    /* Green means UP, not "good" — and for the vol complex those are opposites.
       A rising VIX printing green reads as risk-on at a glance, which is the
       exact misread this whole view exists to prevent, so the row says so. */
    const INVERTED = { Volatility: 'up = risk-OFF: a rising vol complex is fear, not strength' };
    const rowKeys = order.map(c => [c, INVERTED[c] ? c + ' ↓' : c]);
    const colKeys = [['chg1d', '1D'], ['chg5d', '5D'], ['chg1m', '1M'], ['chg3m', '3M'], ['ytd', 'YTD']];
    const cell = (rk, ck) => {
      const rs = byCls.get(rk) || [];
      const med = bfMedian(rs, ck);
      if (isNil(med)) return null;
      const isPts = rk === 'Rates';
      const txt = isPts ? (med >= 0 ? '+' : '') + fmtNum(med, 2) : fmtSignedPct(med);
      return {
        v: med, txt, tone: bfTone(med, 0),
        tip: `${rk}: median ${ck === 'ytd' ? 'YTD' : ck.replace('chg', '').toUpperCase()} change across ${rs.length} instrument${rs.length === 1 ? '' : 's'}${isPts ? ' (yield points, not %)' : ''}.` +
          (INVERTED[rk] ? ` — ${INVERTED[rk]}.` : ''),
      };
    };
    return bfMatrix(rowKeys, colKeys, cell, { mid: 0, span: 3, corner: 'Class' });
  }

  window.BRIEFINGS.macro = {
    views: [
      {
        id: 'brief',
        label: 'Briefing',
        tip: 'The whole macro board in one look: regime, tilt, every instrument grouped by asset class, and what is currently stretched.',
        html: ctx => {
          const rows = ctx.rows || [];
          if (!rows.length) return `<div class="bf-body">${bfEmpty('No rows match the current filters.')}</div>`;
          const regime = (ctx.env && ctx.env.regime) || {};
          const read = macroRead(rows, ctx.all, regime);
          const stretchCount = rows.filter(r => !isNil(r.z90) && Math.abs(r.z90) >= 2).length;

          const head = bfHead([
            { value: fmtInt(rows.length), label: 'instruments', tip: 'Futures, index ETFs/indexes, the vol complex, credit, US yields, commodities, BTC, four regime ratios, and USD/SGD-vs-Asia blocks (Korea, Taiwan, Japan, Hong Kong, India).' },
            { value: esc(prettyRegime(regime.label)), label: 'regime', tone: regimeTone(regime.label), tip: regime.note || 'Composite read across the vol term structure, credit appetite, semis leadership and 200-day trend.' },
            { value: fmtInt(stretchCount), label: 'stretched |z90| ≥ 2', tone: stretchCount > 0 ? 'warn' : 'flat', tip: Z_TIP },
            { value: esc(read.tiltLabel), label: 'tilt (5d: equities vs. vol)', tone: read.tone, tip: 'Direction of the S&P 500 futures/ETF vs. the VIX over the last 5 sessions — a quick risk-on/off read, not a scored signal.' },
          ]);

          const verdict = bfVerdict(read.tone, read.headline, read.sub);
          const boardSection = bfSection('The board', 'grouped by asset class, risk-moving classes first', macroBoard(rows));
          const stretched = macroStretchedList(rows);
          const stretchSection = bfSection(
            'Stretched — |z90| ≥ 2', 'sorted by distance from the 90-day mean',
            stretched.length ? bfRankBars(stretched, { fmt: v => (v >= 0 ? '+' : '') + fmtNum(v, 2) + 'σ' }) : bfEmpty('Nothing is beyond ±2 standard deviations right now.')
          );
          const note = bfNote('This is a context board, not a screen: none of these instruments carry a measured forward base rate in the PLAYBOOK. Read the tape — don’t rank it. The stretched list is the one actionable read here, and it flags mean-reversion risk, not a directional call.');

          return `<div class="bf-body">${head}${verdict}${boardSection}${stretchSection}${note}</div>`;
        },
      },
      {
        id: 'matrix',
        label: 'Class × horizon',
        tip: 'Median % change by asset class across five horizons — what has been moving, and for how long, at a glance.',
        html: ctx => {
          const rows = ctx.rows || [];
          if (!rows.length) return `<div class="bf-body">${bfEmpty('No rows match the current filters.')}</div>`;
          const section = bfSection('Median change by class', 'green = UP, not "good" — Rates cells are yield points, not %, and ↓ marks a class where up means risk-off', macroMatrix(rows));
          const note = bfNote('Medians, not means, so one outlier index or regime ratio cannot swing a whole class. Still context, not a ranked edge — nothing here has a measured forward base rate.');
          return `<div class="bf-body">${section}${note}</div>`;
        },
      },
    ],
  };

  /* ================================== FX ================================= */

  function fxBucket(r) {
    if (r.base === 'USD') return 'USD pairs';
    if (r.quote === 'SGD') return 'Crosses — vs SGD';
    if (r.quote === 'INR') return 'Crosses — vs INR';
    return 'Other crosses';
  }
  const FX_BUCKET_ORDER = ['USD pairs', 'Crosses — vs SGD', 'Crosses — vs INR', 'Other crosses'];

  const TREND_TIP = 'Trend = rate > SMA50 > SMA200 (up), rate < SMA50 < SMA200 (down), else flat/mixed. This describes the row’s own price path — for a USD-quoted pair, "up" means the dollar is buying more of the other leg (dollar strength), not that the move is favourable.';

  function fxRead(rows) {
    const usd = rows.filter(r => r.base === 'USD');
    const up = usd.filter(r => !isNil(r.chg1m) && r.chg1m > 0).length;
    const down = usd.filter(r => !isNil(r.chg1m) && r.chg1m < 0).length;
    const dollarDir = up > down ? 'broadly stronger' : down > up ? 'broadly weaker' : 'mixed, with no clear lean';
    const stretched = rows.filter(r => !isNil(r.z90) && Math.abs(r.z90) >= 2).sort((a, b) => Math.abs(b.z90) - Math.abs(a.z90));
    const top = stretched[0];
    const headline = `The dollar looks ${dollarDir} over the past month (${up} of ${usd.length} USD-quoted pairs higher, ${down} lower)` +
      (top
        ? `; ${esc(top.pair)} is the most extended cross at z90 ${zTxt(top.z90)} — beyond ±2 std. dev. from its 90-day mean, so a continuation from here is lower-probability than usual.`
        : `; no cross currently sits beyond the ±2 z90 stretch line.`);
    const sub = stretched.length
      ? `${stretched.length} of ${rows.length} crosses beyond ±2: ${stretched.slice(0, 6).map(r => esc(r.pair)).join(', ')}${stretched.length > 6 ? ', …' : ''}.`
      : 'No cross is stretched beyond ±2 standard deviations right now.';
    return { up, down, headline, sub, stretchCount: stretched.length };
  }

  function fxBoard(rows) {
    const byB = groupRows(rows, fxBucket);
    const order = FX_BUCKET_ORDER.filter(b => byB.has(b));
    const head = `<tr><th>Pair</th><th>Last</th><th>1D</th><th>5D</th><th>1M</th><th>Chart</th><th>Z90</th><th>Trend</th><th>52w Rng</th></tr>`;
    const body = order.map(b => {
      const rs = byB.get(b) || [];
      const grp = `<tr class="bf-grp"><td colspan="9">${esc(b)} <span class="muted">· ${rs.length}</span></td></tr>`;
      const trs = rs.map(r => {
        const trendTxt = r.trend === 'up' ? '▲ up' : r.trend === 'down' ? '▼ down' : '– flat';
        const trendTone = r.trend === 'up' ? 'bull' : r.trend === 'down' ? 'bear' : 'flat';
        return `<tr>` +
          `<td>${esc(r.pair)}</td>` +
          `<td>${fxLevel(r.last)}</td>` +
          `<td class="${bfTone(r.chg1d, 0)}">${fmtSignedPct(r.chg1d)}</td>` +
          `<td class="${bfTone(r.chg5d, 0)}">${fmtSignedPct(r.chg5d)}</td>` +
          `<td class="${bfTone(r.chg1m, 0)}">${fmtSignedPct(r.chg1m)}</td>` +
          `<td>${bfSpark(r.spark)}</td>` +
          `<td class="${zTone(r.z90)}"${bfTip(Z_TIP)}>${zTxt(r.z90)}</td>` +
          `<td class="${trendTone}"${bfTip(TREND_TIP)}>${trendTxt}</td>` +
          `<td>${isNil(r.rng52w) ? '—' : fmtPct(r.rng52w)}</td>` +
          `</tr>`;
      }).join('');
      return grp + trs;
    }).join('');
    return `<div class="bf-mx-wrap"><table class="bf-board"><thead>${head}</thead><tbody>${body}</tbody></table></div>`;
  }

  function fxStretchedList(rows) {
    return rows.filter(r => !isNil(r.z90) && Math.abs(r.z90) >= 2)
      .sort((a, b) => Math.abs(b.z90) - Math.abs(a.z90))
      .map(r => ({
        label: r.pair,
        v: r.z90,
        tone: r.z90 >= 0 ? 'warn' : 'info',
        sub: `${r.trend || 'flat'}, ${fmtSignedPct(r.chg1m)} 1m`,
        tip: `${r.pair}: z90 ${zTxt(r.z90)}, trend ${r.trend || 'flat'}. Beyond ±2 is the mean-reversion watchlist — it is not a trade signal by itself.`,
      }));
  }

  function stretchBucket(z) {
    if (isNil(z)) return null;
    if (z < -2) return 'lt-2';
    if (z < 0) return 'neg';
    if (z <= 2) return 'pos';
    return 'gt2';
  }

  function fxTrendStretchMatrix(rows) {
    const rowKeys = [['up', 'Up'], ['down', 'Down'], ['flat', 'Flat']];
    const colKeys = [['lt-2', '< −2'], ['neg', '−2…0'], ['pos', '0…2'], ['gt2', '> 2']];
    const cell = (rk, ck) => {
      const rs = rows.filter(r => (r.trend || 'flat') === rk && stretchBucket(r.z90) === ck);
      const n = rs.length;
      const chase = rk === 'up' && ck === 'gt2';
      const oversold = rk === 'down' && ck === 'lt-2';
      const names = rs.map(r => esc(r.pair)).join(', ');
      return {
        v: n, txt: fmtInt(n),
        sub: n ? rs.slice(0, 3).map(r => esc(r.pair)).join(', ') + (n > 3 ? '…' : '') : '',
        tone: n === 0 ? 'flat' : (chase || oversold) ? 'warn' : 'info',
        tip: (chase ? 'Trending up AND beyond +2 std. dev. — extended; chasing this cross has poor risk/reward from here. '
          : oversold ? 'Trending down AND beyond −2 std. dev. — extended to the downside; a bounce is statistically more likely than a fresh breakdown from here. '
            : '') + `${n} cross${n === 1 ? '' : 'es'}${names ? ': ' + names : ''}.`,
      };
    };
    return bfMatrix(rowKeys, colKeys, cell, { corner: 'Trend \\ Stretch' });
  }

  window.BRIEFINGS.fx = {
    views: [
      {
        id: 'brief',
        label: 'Briefing',
        tip: 'The whole FX board in one look: dollar tilt, every cross grouped USD-pairs / vs SGD / vs INR, and the mean-reversion watchlist.',
        html: ctx => {
          const rows = ctx.rows || [];
          if (!rows.length) return `<div class="bf-body">${bfEmpty('No rows match the current filters.')}</div>`;
          const read = fxRead(rows);

          const head = bfHead([
            { value: fmtInt(rows.length), label: 'crosses', tip: 'USD-quoted majors/Asia pairs, plus each currency vs SGD and vs INR.' },
            { value: `${read.up}↑ / ${read.down}↓`, label: 'USD vs peers, 1M', tone: 'info', tip: 'Count of USD-base pairs up vs. down over the last ~21 trading sessions. A rising USD/XXX means the dollar buys more of XXX — dollar strength, not inherently bullish or bearish for markets.' },
            { value: fmtInt(read.stretchCount), label: 'stretched |z90| ≥ 2', tone: read.stretchCount > 0 ? 'warn' : 'flat', tip: Z_TIP },
          ]);

          const verdict = bfVerdict('info', read.headline, read.sub);
          const boardSection = bfSection('The board', 'grouped USD-pairs, then vs SGD, then vs INR', fxBoard(rows));
          const stretched = fxStretchedList(rows);
          const stretchSection = bfSection(
            'Mean-reversion watchlist — |z90| ≥ 2', 'sorted by distance from the 90-day mean',
            stretched.length ? bfRankBars(stretched, { fmt: v => (v >= 0 ? '+' : '') + fmtNum(v, 2) + 'σ' }) : bfEmpty('No cross is beyond ±2 standard deviations right now.')
          );
          const note = bfNote('Context board, not a screen: no forward base rate is attached to FX moves in the PLAYBOOK. ±2 on z90 is the stretch line — beyond it a cross is statistically extended and mean-reversion risk rises, but that alone is not an entry signal.');

          return `<div class="bf-body">${head}${verdict}${boardSection}${stretchSection}${note}</div>`;
        },
      },
      {
        id: 'stretch',
        label: 'Stretch map',
        tip: 'Where the whole board sits on the z90 stretch gauge, and which crosses are both trending and extended — the "don’t chase" combination.',
        html: ctx => {
          const rows = ctx.rows || [];
          if (!rows.length) return `<div class="bf-body">${bfEmpty('No rows match the current filters.')}</div>`;
          const zs = rows.map(r => r.z90).filter(v => typeof v === 'number' && isFinite(v));
          const maxAbs = Math.max(2.5, ...zs.map(v => Math.abs(v)));
          const hist = bfHist(zs, { lo: -maxAbs, hi: maxAbs, mid: 0, bins: 20, fmt: v => (v >= 0 ? '+' : '') + fmtNum(v, 1) + 'σ' });
          const beyondPos = zs.filter(z => z > 2).length;
          const beyondNeg = zs.filter(z => z < -2).length;
          const histSection = bfSection(
            'Z90 distribution — the stretch gauge', 'distance of each cross from its own 90-day mean, in standard deviations',
            hist + bfNote(`±2 marks the stretch line: ${beyondPos} cross${beyondPos === 1 ? '' : 'es'} beyond +2σ, ${beyondNeg} beyond −2σ, out of ${zs.length} plotted.`)
          );
          const mxSection = bfSection(
            'Trend × stretch', 'top-right (up, beyond +2) is extended — chasing it is low odds; bottom-left (down, beyond −2) is oversold by the same measure',
            fxTrendStretchMatrix(rows)
          );
          return `<div class="bf-body">${histSection}${mxSection}</div>`;
        },
      },
    ],
  };


  /* ============================================================================
     OPTIONS STRATEGY BOARD

     The table is 10k rows deep and every row is a real multi-leg position. This
     view answers the only question that matters at that size: of everything
     priced today, which handful would I actually put on, and what exactly is
     the trade.

     RANKING RULE, per briefing.js: shortlists rank on measured columns only.
     Here that is EDGE (empirical minus model probability, drift-removed and
     vol-regime-normalised) with EV/Risk as the tiebreak — never the model
     probability on its own, which is the broker "win rate" and carries no edge
     by construction. Rows that fail the liquidity gate or have thin history are
     excluded outright rather than shown with a worse score: a structure you
     cannot exit is not a setup.
     ========================================================================= */

  /* WHAT EACH STRUCTURE IS, in the terms that decide whether to use it: the
     view it expresses, and what it costs you to hold. Written out because a
     name like "jade lizard" tells a reader nothing, and because the greek
     trade-off is the part people get wrong — every long-gamma structure pays
     theta, with no exceptions, by the Black-Scholes PDE. */
  const OS_EXPLAIN = {
    long_call:        ['Buy a call.', 'Pure upside with the loss capped at the premium. You pay theta every day and need the move to arrive before expiry — direction alone is not enough, it has to be fast enough.'],
    short_call:       ['Sell a call, uncovered.', 'You collect premium and are paid to wait, but the loss is UNBOUNDED above the strike. Only sensible against stock you own.'],
    long_put:         ['Buy a put.', 'Downside exposure or a hedge, loss capped at the premium. Gain caps at the strike (a share cannot go below zero).'],
    short_put:        ['Sell an out-of-the-money put.', 'Paid to wait; you are agreeing to buy the stock at the strike. Loss is large but bounded — it is the stock position you would have had anyway, entered lower.'],
    covered_call:     ['Own the shares, sell a call against them.', 'Turns some of the upside into income. Caps your gain at the strike; does nothing for the downside.'],
    protective_put:   ['Own the shares, buy a put.', 'Insurance. Keeps the upside and floors the loss at the strike, and the premium is what the floor costs.'],
    bull_call_spread: ['Buy a call, sell a higher one, same expiry.', 'Cheaper than the outright because the short leg funds it. Caps the gain, and the two legs cancel most of the vega — so it is a bet on DIRECTION, not on volatility.'],
    bear_call_spread: ['Sell a call, buy a higher one.', 'Credit taken in for the view that the stock stays below the short strike. Paid to wait, and the long leg turns the unbounded loss into a defined one.'],
    bear_put_spread:  ['Buy a put, sell a lower one.', 'Downside with the cost reduced and the gain capped. Near vega-neutral, so it expresses direction rather than a vol view.'],
    bull_put_spread:  ['Sell a put, buy a lower one.', 'Credit for the view that the stock holds above the short strike. Defined risk, paid to wait.'],
    long_straddle:    ['Buy the call AND the put at the same strike.', 'A bet on MOVEMENT, either direction. Long gamma and long vega, so it needs a bigger move than the options imply — and it bleeds theta hard while it waits.'],
    short_straddle:   ['Sell both the call and the put at the same strike.', 'You are paid to wait and want the stock pinned. Short gamma with unbounded loss: the highest-win-rate, worst-tail trade on this board.'],
    long_strangle:    ['Buy an out-of-the-money call and put.', 'Same movement bet as a straddle but cheaper, needing a larger move to pay. Long the tails — which is exactly where the lognormal model underprices reality.'],
    short_strangle:   ['Sell an out-of-the-money call and put.', 'Wider profit zone than a short straddle for less premium. Still short gamma, still unbounded.'],
    iron_condor:      ['Sell a put spread AND a call spread.', 'The defined-risk version of a short strangle: you keep the credit if the stock stays in the range, and the long wings cap the loss. Paid to wait, short vol.'],
    iron_butterfly:   ['Sell the straddle, buy wings either side.', 'More credit than a condor and a narrower profit zone — a tighter bet that the stock goes nowhere, with the loss capped.'],
    call_butterfly:   ['Buy one call, sell two at a higher strike, buy one higher still.', 'Cheap, defined-risk bet that the stock lands ON the middle strike. Small cost, small odds, large payoff if pinned.'],
    put_butterfly:    ['The same shape built from puts.', 'Bet on the stock finishing at the middle strike. Economically near-identical to the call version by put-call parity.'],
    jade_lizard:      ['Sell a put and a call spread.', 'Structured so the credit exceeds the call-spread width — no risk on the upside at all. The risk is downside, like a short put.'],
    calendar_call:    ['Sell a near call, buy the same strike further out.', 'Sells fast-decaying front premium against slow-decaying back premium. Paid to wait AND long vega, which is unusual — it wants the stock still now and moving later.'],
    synthetic_long:   ['Buy a call and sell a put at the same strike.', 'This IS the stock, by put-call parity: delta ~100 with gamma, theta and vega all ZERO. The honest answer to "give me only delta" — and the cost is that you own the full downside.'],
    synthetic_short:  ['Sell a call and buy a put at the same strike.', 'Short stock synthetically. No decay, no vol exposure, unbounded loss above.'],
    strip:            ['Buy one call and two puts at the same strike.', 'A straddle weighted to the downside — movement expected, more likely down.'],
    strap:            ['Buy two calls and one put at the same strike.', 'A straddle weighted to the upside — movement expected, more likely up.'],
  };

  /* Payoff diagram drawn from the ACTUAL legs, not a stock illustration. Same
     arithmetic the engine ranks on, so the picture cannot disagree with the
     numbers beside it. */
  function osPayoffSvg(r) {
    const legs = (r.legs || []).filter(l => l.right !== 'S' || true);
    if (!legs.length) return '';
    const S = r.close; if (!S) return '';
    const cost = legs.reduce((a, l) => a + l.qty * (l.price || 0), 0);
    const pay = x => legs.reduce((a, l) => {
      if (l.right === 'S') return a + l.qty * x;
      const iv = l.right === 'C' ? Math.max(0, x - l.strike) : Math.max(0, l.strike - x);
      return a + l.qty * iv;
    }, 0) - cost;

    const lo = S * 0.55, hi = S * 1.45, N = 160;
    const xs = [], ys = [];
    for (let i = 0; i < N; i++) { const x = lo + (hi - lo) * i / (N - 1); xs.push(x); ys.push(pay(x)); }
    const yMin = Math.min(...ys), yMax = Math.max(...ys);
    const pad = Math.max(1e-6, (yMax - yMin) * 0.12);
    const y0 = yMin - pad, y1 = yMax + pad;
    const W = 260, H = 84;
    const px = x => ((x - lo) / (hi - lo)) * W;
    const py = y => H - ((y - y0) / (y1 - y0)) * H;
    const line = xs.map((x, i) => `${px(x).toFixed(1)},${py(ys[i]).toFixed(1)}`).join(' ');
    const zeroY = py(0);
    // shade profit above the zero line so the shape reads at a glance
    const area = `M ${px(xs[0]).toFixed(1)},${zeroY.toFixed(1)} L ` +
      xs.map((x, i) => `${px(x).toFixed(1)},${py(Math.max(0, ys[i])).toFixed(1)}`).join(' L ') +
      ` L ${px(xs[xs.length - 1]).toFixed(1)},${zeroY.toFixed(1)} Z`;
    const beMarks = (r.breakevens || []).filter(b => b >= lo && b <= hi)
      .map(b => `<line x1="${px(b).toFixed(1)}" y1="0" x2="${px(b).toFixed(1)}" y2="${H}" stroke="var(--amber,#d29922)" stroke-width="1" stroke-dasharray="2 2" opacity=".8"/>`).join('');
    return `<svg class="os-payoff" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img"
        aria-label="payoff at expiry"
        data-tip="Profit and loss at expiry across spot, drawn from this position&#39;s own legs. Dashed = breakeven, solid vertical = spot today, horizontal = zero.">
      <path d="${area}" fill="var(--bull)" opacity=".16"/>
      <line x1="0" y1="${zeroY.toFixed(1)}" x2="${W}" y2="${zeroY.toFixed(1)}" stroke="var(--muted,#8b949e)" stroke-width="1" opacity=".55"/>
      ${beMarks}
      <line x1="${px(S).toFixed(1)}" y1="0" x2="${px(S).toFixed(1)}" y2="${H}" stroke="var(--fg,#c9d1d9)" stroke-width="1" opacity=".45"/>
      <polyline points="${line}" fill="none" stroke="var(--bull)" stroke-width="1.8" stroke-linejoin="round"/>
    </svg>`;
  }

  function osFmtLeg(l) {
    const sgn = l.qty > 0 ? '+' : '';
    if (l.right === 'S') return `${sgn}${l.qty} shares`;
    return `${sgn}${l.qty} ${l.right === 'C' ? 'call' : 'put'} ${fmtNum(l.strike, 0)}`;
  }

  function osCarry(r) {
    const paid = r.theta_sign === 'positive';
    return `${paid ? 'paid to wait' : 'paying theta'} · ${r.vega_sign === 'long_vol' ? 'long vol' : 'short vol'}`;
  }

  /* One setup, written out as a trade rather than a row of numbers. */
  function osSetupCard(r, i) {
    const cost = r.net_cost;
    const costTxt = r.credit
      ? `<b class="bull">receive ${fmtNum(Math.abs(cost), 0)}</b>`
      : `<b>pay ${fmtNum(cost, 0)}</b>`;
    const risk = r.loss_unbounded
      ? '<b class="bear">UNBOUNDED</b>'
      : `${fmtNum(Math.abs(r.max_loss), 0)}`;
    const gain = r.profit_unbounded ? 'uncapped' : fmtNum(r.max_profit, 0);
    const be = (r.breakevens || []).map(x => fmtNum(x, 1)).join(' / ') || '—';
    // escape each leg, THEN join with markup — esc() on the joined string turned
    // the separators into literal '&nbsp;' on the card.
    const legs = (r.legs || []).map(l => esc(osFmtLeg(l))).join(' <span class="muted">·</span> ');
    const flat = [r.delta_neutral ? 'Δ' : '', r.gamma_neutral ? 'Γ' : '',
                  r.theta_neutral ? 'Θ' : '', r.vega_neutral ? 'ν' : ''].join('');
    const ex = OS_EXPLAIN[r.structure] || [];
    return `
      <div class="bf-card">
        <div class="bf-card-h">
          <span class="bf-rank">${i + 1}</span>
          <a class="sym" href="${tvUrl(r.symbol)}" target="_blank" rel="noopener">${esc(dispSym(r.symbol))}</a>
          <span class="chip chip-bg">${esc(prettyTag(r.structure))}</span>
          <span class="chip ${r.direction === 'bullish' ? 'chip-green' : r.direction === 'bearish' ? 'chip-red' : 'chip-grey'}">${esc(r.direction || '')}</span>
          <span class="chip chip-dim" data-tip="Expiry of the shortest-dated leg — the date this position resolves on">${esc(r.expiry || (r.dte + 'd'))} · ${fmtInt(r.dte)}d</span>
        </div>
        <div class="bf-card-b">
          <div class="os-row">
            <div class="os-what">
              <b>${esc(ex[0] || prettyTag(r.structure))}</b>
              <span class="muted">${esc(ex[1] || '')}</span>
            </div>
            ${osPayoffSvg(r)}
          </div>
          <div class="bf-kv"><span>Trade</span><b>${legs}</b></div>
          <div class="bf-kv"><span>Entry</span>${costTxt} <span class="muted">per 1 lot, at mid</span></div>
          <div class="bf-kv"><span>Risk / reward</span>max loss ${risk} &nbsp;·&nbsp; max gain ${gain}</div>
          <div class="bf-kv"><span>Breakeven</span>${esc(be)}</div>
          <div class="bf-kv"><span>Edge</span><b>${fmtSigned(r.edge_pp, 1)}pp</b>
              <span class="muted">measured ${fmtPct(r.p_emp)} vs implied ${fmtPct(r.p_model)}</span>
              ${isNil(r.ev_on_risk) ? '' : ` &nbsp;·&nbsp; P&L/Risk <b>${fmtSigned(r.ev_on_risk, 3)}</b>`}</div>
          <div class="bf-kv"><span>Greeks</span>Δ ${fmtSigned(r.delta, 0)} &nbsp; Γ ${fmtSigned(r.gamma, 2)}
              &nbsp; Θ ${fmtSigned(r.theta, 1)} &nbsp; ν ${fmtSigned(r.vega, 1)}
              ${isNil(r.theta_on_risk) ? '' : `<span class="muted">&nbsp;(${fmtSigned(r.theta_on_risk, 2)}% of risk per day)</span>`}
              &nbsp;<span class="muted">${esc(osCarry(r))}</span>${flat ? ` &nbsp;<span class="chip chip-blue">flat in ${flat}</span>` : ''}</div>
          <div class="bf-kv"><span>Liquidity</span>${isNil(r.worst_spread_pct) ? 'no book' : 'widest leg spread ' + fmtPct(r.worst_spread_pct)}
              ${isNil(r.min_short_leg_oi) ? '' : ' &nbsp;·&nbsp; thinnest short leg OI ' + fmtInt(r.min_short_leg_oi)}
              &nbsp;·&nbsp; <span class="muted">${fmtInt(r.n_eff)} independent windows</span></div>
        </div>
      </div>`;
  }

  function osBrief(ctx) {
    const rows = ctx.rows || [];
    const env = ctx.env || {};
    if (!rows.length) return bfEmpty('No structures match the current filters.');

    /* Actionable = passed the liquidity gate, has enough independent history,
       positive edge, and positive expectancy. All four, or it is not a setup. */
    /* The engine already applied all four gates and capped each name to its own
       best two, so the briefing reads `top_pick` rather than re-deriving it —
       one definition of "actionable", in one place. */
    const act = rows.filter(r => r.top_pick);
    const byEdge = act.slice().sort((a, b) =>
      (b.edge_pp - a.edge_pp) || ((b.ev_on_risk || 0) - (a.ev_on_risk || 0)));

    /* One per symbol, so the shortlist is ten names rather than one name ten
       ways — the same rule Daily Picks uses and for the same reason. */
    const seen = new Set(); const short = [];
    for (const r of byEdge) {
      if (seen.has(r.symbol)) continue;      // one NAME per card, not one per structure
      seen.add(r.symbol); short.push(r);
      if (short.length >= 8) break;
    }

    /* Which way is the whole board leaning? A uniform lean is a property of the
       SURFACE, not a set of independent calls, and saying so is the point. */
    const longVol = act.filter(r => r.vega_sign === 'long_vol').length;
    const paid = act.filter(r => r.theta_sign === 'positive').length;
    const pctLongVol = act.length ? Math.round(100 * longVol / act.length) : 0;
    const demo = env.demo;

    const verdict = demo
      ? bfVerdict('warn', 'Demo board — not tradeable',
          'Priced off a MODELLED smile. Structure mechanics, greeks and the empirical ' +
          'distributions are real; Edge and EV are not. Read this as a worked example of ' +
          'the format, not as recommendations.')
      : (!act.length
          ? bfVerdict('flat', 'Nothing clears the bar today',
              'No structure passed the liquidity gate with enough independent history, ' +
              'positive edge AND positive expectancy. That is a normal outcome and a real answer.')
          : bfVerdict(pctLongVol >= 85 || pctLongVol <= 15 ? 'warn' : 'info',
              `${fmtInt(act.length)} setups clear the bar`,
              pctLongVol >= 85 || pctLongVol <= 15
                ? `${pctLongVol}% of them lean the SAME way on vol (${pctLongVol >= 85 ? 'long' : 'short'}). ` +
                  'A lean that uniform is a property of the whole surface rather than eight ' +
                  'independent calls — treat it as one position sized once, not eight.'
                : `${pctLongVol}% long vol, ${100 - pctLongVol}% short vol; ${fmtInt(paid)} are paid to wait.`));

    /* Stat strip. Deliberately NOT bfCards() — that helper builds clickable
       per-symbol setup cards and expects {symbol, why, metrics}; feeding it
       label/value tiles rendered four "undefined"s. */
    const stat = (label, value, sub, tone, tip) =>
      `<div class="os-stat${tone ? ' bf-t-' + tone : ''}"${tip ? ` data-tip="${esc(tip)}"` : ''}>` +
      `<i>${esc(label)}</i><b>${esc(String(value))}</b>` +
      (sub ? `<span class="muted">${esc(sub)}</span>` : '') + `</div>`;
    const shape = `<div class="os-stats">` +
      stat('Priced', fmtInt(rows.length), 'structures on the board') +
      stat('Tradeable', fmtInt(rows.filter(r => r.tradeable).length), 'passed the liquidity gate', '',
           'Leg OI >=250, short-leg OI >=1000, widest spread <=15% of mid. Applied before any edge number is computed.') +
      stat('Picks', fmtInt(act.length),
           `max ${fmtInt((ctx.env || {}).top_per_symbol || 2)} per name`,
           act.length ? 'bull' : 'flat',
           'Liquid + enough independent history + positive edge + positive EV. A name with no qualifying structure contributes none, which is a real answer.') +
      stat('Vol lean', pctLongVol + '% long', 'of the picks',
           (pctLongVol >= 85 || pctLongVol <= 15) ? 'warn' : '',
           'A near-unanimous lean means the board is reading the SURFACE, not the individual names.') +
      `</div>`;

    const list = short.length
      ? short.map(osSetupCard).join('')
      : bfEmpty('Nothing clears all four gates.');

    return `<div class="bf-body">
      ${verdict}
      ${shape}
      ${bfSection('Setups worth acting on',
        'One per name, ranked on Edge (measured minus implied, drift-removed and vol-regime-normalised) with EV/Risk as tiebreak. Every card is a complete order: legs, expiry date, entry price, breakeven and what the greeks cost you.',
        `<div class="bf-cardlist">${list}</div>`)}
      ${bfNote('Entry prices are bid/ask MID for one lot before commission, and a mid is not a fill — on a four-leg condor you will normally give up part of the spread on every leg. Max loss assumes the position is held to expiry. NOTHING ON THIS BOARD IS VALIDATED against forward P&L: no historical option chains existed before 2026-08-29, so the empirical side measures the UNDERLYING’s realised distribution, not the structure’s realised return. Read Edge as a screen, not as a base rate.')}
    </div>`;
  }

  window.BRIEFINGS = window.BRIEFINGS || {};
  window.BRIEFINGS.optstrat = {
    views: [
      { id: 'brief', label: 'Briefing',
        tip: 'The handful of structures worth putting on today, written out as complete trades',
        html: osBrief },
    ],
  };

})();