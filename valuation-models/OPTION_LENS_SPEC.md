# Model Lab v2 — option lenses ("what the option price implies vs what the underlying delivers"), spec 2026-09-02

OWNER: the five Model Lab faces (Pricer/Smile/Event/Density/Edge) are scattered and not actionable. Rebuild as ONE
Capital-style face on the Model Lab tab: lens dropdown (Auto + 6), bands Gate | Read | Lens · <name> | Cross-lens, every
lens = Implied · Delivered · Hurdle (implied − delivered, POSITIVE = the option price charges more than the underlying
has delivered = "rich") · H %ile · context. Reads use one vocabulary. Heat only where measured. Localhost only (.deploy-hold).

## Contract — web/data/option_lenses.json (NEW file; models.json stays untouched until the face switches)
{ as_of, n, version:1, gate, lenses:[{id,name,short,question,cols,evidence:{cell→{edge_vol_pts,ci95,tier,source}}}],
  rows:{SYM:{name,sector,close,avg_val20, gate:{spread_pct,oi_total,opt_vol,ok:bool,why}, lens_auto, lens_why, vdict, vdict_why,
        h_pct, <lens fields>, iv_src, days_to_earnings, book_ok}},
  coverage:{lens→% rows with hurdle}, universe_note }
Sources (all on disk): web/data/models.json (Pricer/Smile/Event/Density/Edge fields), web/data/options.json (iv30, iv_pctile,
iv_rank, rv20, rv60, vrp, term_slope, skew, skew_25d, call_wing, straddle_edge, exp_move, emp_move_mean, atm_spread_pct,
oi_total, opt_vol, near_dte, far_dte, days_to_earnings, iv30_hist), web/data/options_wings.json (wing_edge, shape_*, vol_factor),
data/iv_history.parquet (symbol,date,iv,hv — 24.5 months daily), data/ohlcv.parquet (10y daily OHLCV), web/data/options_audit.json
(measured cells). Universe = rows of models.json ∪ options.json with iv30 (~600 US names). No new data sources, no billed calls.

## Lenses
V  Vol (the validated one): implied = iv30 (iv_exearn when the Event decomposition exists, else iv30); delivered = rv_fcst =
   HAR-RV forecast of the next 21 sessions' realised vol from ohlcv (daily/weekly/monthly RV components, Yang-Zhang if cheap,
   else close-to-close; fit pooled cross-section by OLS on the last 3y, chronological), fallback EWMA(λ=0.94); also show rv20;
   vol_hurdle = implied − rv_fcst (vol pts); own-history percentile iv_pctile (from iv30_hist / iv_history); cross-section
   h_pct of vol_hurdle. Cells with measured evidence (options_audit.json): VRP>8 sell EDGE +1.27 [0.54,2.07]; IV%ile≤10 buy
   EDGE +2.76 [1.57,4.53]; RV%ile>60 alone nothing. Read: Vol rich (sell premium) if vol_hurdle ≥ 8 or iv_pctile ≥ 90 with
   hurdle > 0; Vol cheap (buy premium) if iv_pctile ≤ 10 or vol_hurdle ≤ −4; Fair otherwise.
E  Event: implied = earn_iv (implied one-day earnings move %); delivered = emp_earn (mean |actual| earnings-day move, past
   quarters); event_hurdle = earn_iv − emp_earn (move pts); event_edge ratio; iv_exearn and vrp_exearn as context; null →
   "no event inside the window" (not a zero). Read: Event rich (≥ +2 pts and ratio ≥ 1.25) / Event cheap (≤ −2 pts) / Fair.
S  Skew & tails: implied = p_dn10 (RN prob of −10% by near expiry, Breeden-Litzenberger) and skew_25d; delivered = emp_dn10
   (empirical frequency at the same horizon); tail_dn_hurdle = p_dn10 − emp_dn10 (prob pts); same for the up side
   (p_up10 − emp_up10 → tail_up_hurdle); call_wing; wing_edge (from wings.json, SHAPE×VOL, measured support). Read: Puts rich
   (dn hurdle ≥ +5 pts) / Calls cheap (up hurdle ≤ −5) / Calls rich / Puts cheap / Fair; null when no density (book absent).
T  Term & reversion: implied = iv30 now vs iv_mean_1y; AR(1) on the name's own iv_history → phi, half_life_td, iv_exp_21d =
   mean + (iv − mean)·phi^21; reversion_hurdle = iv30 − iv_exp_21d (vol pts the market is expected to give back/gain);
   term_slope (far − near) and near/far IV as context; Read: Vol elevated (hurdle ≥ +5) / Vol depressed (≤ −5) / Anchored.
F  Surface (per-contract vs own smile): smile_atm, smile_skew, smile_curv, smile_rmse, rich_vp @ rich_k, cheap_vp @ cheap_k;
   surface_hurdle = rich_vp (vol pts the richest contract sits above the name's own curve). Read: Contract rich / Contract
   cheap / Curve clean; null when no smile (book absent — say so).
X  Exercise & carry (the ruler): am_prem_c/p (% American premium over BS at the ATM ±5% strikes), exdiv_risk, atm greeks,
   theta_vega (carry per unit vol); no hurdle — context-only lens, Read = "Ruler" (never a verdict). Keep because it exists.
Cross-lens band (every row): IV30 · IV %ile · VRP · Event edge · Skew 25Δ · Wing edge · Θ/Vega · Spread %.

## Gate (first band): liquid if atm_spread_pct ≤ 8 and oi_total ≥ 2,000 and opt_vol ≥ 200 (playbook order: spread first);
   "Illiquid" chip overrides every Read (Read = Illiquid, why = which gate failed). Missing spread (no in-session run) → gate
   unknown, shown as "?" not as failed.
## Auto lens: E if earnings decomposition exists and days_to_earnings ≤ far_dte; else V. (S/T/F/X by dropdown.)
## Evidence tiers: from options_audit.json (existing measured cells) + option_lenses_validation.json (L3-V lane, same
   date-clustered bootstrap, chronological split); tier edge = CI excludes 0 on the TEST half; weak = full-sample only; none.
## Face layout (Model Lab tab): Identity (Symbol Name Sector Close Avg $ Val, frozen) | Gate | Read · IV30 · Mom (if on row)
   | Lens · <name>: Implied · Delivered · Hurdle · H %ile · 2-3 context | Cross-lens. Dropdown #f-ol-lens: Auto + V E S T F X.
   Five old face buttons removed (their columns live inside the lenses). Guide + how-to strip rewritten. Heat: Hurdle/H %ile
   only on cells with tier edge (Vol lens sell/buy cells); everything else plain. FV-style "theoretical price vs market" never
   shown as a verdict.
