# ◇ Models v2 — "what the price implies" lenses (spec, 2026-09-02)

OWNER VERDICT on v1: fair values are useless (never flags a buy on the fastest growers; FV always far from price); Cons/Agree/N/Disp/Flags
carry nothing actionable. WANTED: Capital-style metrics — every model INVERTED into "what the price already assumes"
vs "what the business delivers", with a HURDLE (implied − delivered, POSITIVE = the price needs more than is being
delivered = Demanding; same sign convention as ◆ Capital's Hurdle). OWNER AMENDMENT: FV may stay as CONTEXT — one fair value + upside per lens (the lens's own model: D→ddm, B→rim (ptbv for banks), C→pe_n7 (cca_ebitda_n5 when on EBITDA), P→cca_<route multiple>, E→epv, G→graham, K→eva, F→ncav) shown at the END of the lens band, never heat-shaded, never a verdict. Cons/Agree/N/Disp/Flags columns are gone.

## Contract — web/data/valuation_models.json (v2, replaces v1 entirely)
{ as_of, n, version:2, gate, markets, lenses:[{id,name,short,question,cols:[field ids],evidence:{route→tier}}],
  routes:{id:{name,lens_primary,lens_secondary,why}}, rows:{SYM:{route,route_why,lens_auto,vdict,vdict_why,
  h_pct (hurdle percentile of the auto lens within route×market, 0-100, low = Priced low), <all lens fields below>,
  fv_<model>/up_<model> for the 8 lens models only (context),
  industry, flags:[...] (cyclical, high_growth, loss_making, payer — kept ONLY for tooltips/routing)}},
  sectors:[{market,sector,route,n,cov,med_hurdle,med_cap_years,med_growth_share,med_cycle_pos}] }
All money fields local currency per share; growth in % ; hurdles in pp; percentiles pooled within route×market
(≥8 names, else route global). Drop None keys. Keep engine runtime < 1 min cached.

## Lens fields (id → formula; inputs already on the tape unless marked PROBE)
D  Dividend (payers only, yield ≥ 0.5%): ddm_g_impl = (coe·P − D0)/(P + D0) [exact Gordon inversion, D0 = DPS ttm/fy];
   dps_g5 = 5y DPS CAGR (PROBE dps_common_stock_prim_issue_fy_h; fallback: eps 5y CAGR flagged `dps_g_basis`);
   g_sust = ROE×(1−payout); div_hurdle = ddm_g_impl − dps_g5; div_fund_gap = ddm_g_impl − g_sust; div_yield.
B  Book: g = min(gbar, 3%); roe_impl = g + P/B×(coe−g); roe_act = ROE; banks/insurers/lenders use P/TBV + ROTCE:
   rote_impl = g + P/TBV×(coe−g), rote_act; roe_hurdle = impl − act (pp); pb, ptbv shown.
C  Cycle: eps_n7 = median of ≤7 fiscal EPS (≥4 yrs); cycle_pos = EPS_ttm/eps_n7 (× ; >1.5 above mid-cycle, <0.7 trough);
   pe_norm = P/eps_n7; peer_pe = route×market median trailing P/E; norm_prem = pe_norm/peer_pe − 1 (%);
   EV twin: ebitda_n5, ev_ebitda_n5, n5_prem vs peer median of the same. Cycle on EBITDA where EPS ≤ 0.
P  Peers: route multiple RM (bank P/TBV, insurer P/CFO, assetmgr P/E, lender P/TBV, reit P/B, bdc P/NAV, utility EV/EBITDA,
   staples/health/industrial EV/GP, energy P/CFO, consdisc/comm/it EV/Sales & P/E, materials EV/EBITDA, developer EV/EBITDA);
   mult_prem = own/peer_median − 1 (%); mult_name; growth_pct (rev_g percentile), mult_pct; gvm = growth_pct − mult_pct
   (pts; positive = grows faster than its multiple rank); peg_g_impl = P/E ÷ peer PEG (%); eps_g_fwd = (pe/fwd_pe − 1)×100;
   peg_hurdle = peg_g_impl − eps_g_fwd.
E  Earnings power: epv_ev = (EBIT(1−tax)/wacc)/EV; growth_share = 1 − epv_ev (% of price paying for growth; clip 0-100).
G  Graham (EPS>0): Y = max(rf+1pp, 4.4%)×100; graham_g_impl = ((P·Y/(4.4·EPS)) − 8.5)/2 (%); eps_g5 = 5y EPS CAGR;
   graham_hurdle = impl − eps_g5.
K  CAP (market-implied competitive-advantage period): IC = invested capital; EVA = (roic − wacc)×IC; MVA = EV − IC;
   cap_years = MVA/EVA if EVA>0 and MVA>0 (cap at 60 → "perpetual"); cap_state = "perpetual|years|turnaround (EVA≤0,MVA>0)|
   below_ic (MVA<0)"; roic_spread shown. Financial routes: None.
F  Floor: floor_pct = max(NCAV/sh, net cash/sh)/P (%), below_floor flag when ≥ 100.

## Auto lens per route (primary, secondary)
bank B,C · insurer P,B · assetmgr P,E · lender G,B · reit B,D · bdc B,— · developer P,K · utility D,C · staples D,P · energy C,D
health P,E · industrial K,P · consdisc G,K · comm D,K · it K,E · materials C,K · biotech_loss F,— · spac F,—
Overlays: cyclical (rev_vol_hi) → C first unless high_growth; high_growth → E first (growth_share) with P second.

## Read (vdict) — descriptive like Capital's, ALWAYS computed; heat only where the split test passes
Primary lens hurdle H and its within-route percentile h_pct: Demanding if H>0 and h_pct≥70; Priced low if H<0 and h_pct≤30;
Peak earnings if lens C and cycle_pos≥1.5 and norm_prem>0; Trough if cycle_pos≤0.7 and norm_prem<0; Turnaround bet if
cap_state=turnaround; Below IC if below_ic; Floor if below_floor; else In line. vdict_why = one sentence with the numbers.

## Face columns (◇ Models v2) — Capital-like, ≤ 16 beyond identity
Identity(6, frozen) | Route · Read · Mom | LENS band (auto lens or forced lens; label "Lens · <name>"): Implied · Delivered ·
Hurdle (heat only if validated) · H %ile · 1-2 context cols · FV · Upside (context, grey) | CROSS-LENS band (always): CAP yrs · Growth share · Cycle pos ·
Peer prem (with multiple name) · Floor %. Dropdown = Auto + 8 lenses. Unbuildable models → Guide only.

## Validation v2 (pre-registered before running): per route, the primary lens hurdle (lower = better → orient), plus
gvm, cap_years (lower = better), growth_share (lower = better), cycle_pos (lower = better), norm_prem (lower = better)
where the panel can build them; same split (train fy2017-20 / test fy2021-24), same t≥2 + BH q0.10 rule; write
split_results_v2.json {results:[{route, lens, metric, ...same fields as v1}]}; engine loads v2 for lens tiers.
