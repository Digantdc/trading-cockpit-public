# Valuation models engagement — STATE (resume from here, never re-derive)
**v2 PIVOT 2026-09-02 17:40 IST — owner rejected v1 (fair values, consensus columns = useless). Build v2 per LENS_SPEC.md:
every model INVERTED Capital-style (implied vs delivered → hurdle), 8 lenses, no FV anywhere. Lanes: L2-P engine, L2-F face,
L2-V split re-run. v1 files stay until v2 verified on localhost.**
Started 2026-09-02. Owner asks: assess ALL company-valuation models (income / market / asset / specialised),
compare pros-cons, pick the best per company type, build them into the dashboard behind a model
DROPDOWN (Auto = best per business type; or force one model on every row), localhost first.

## Decisions (owner-facing, stated in VALUATION_MODELS_ASSESSMENT.md)
- New face **◇ Models** on the Companies tab (+ ▦ Metrics view of scanner tabs), NOT inside ◆ Capital.
  Capital stays the audited DCF/reverse-DCF engine; ◇ Models is the comparison surface.
- One engine `pipeline/engine_valuation_models.py` → `web/data/valuation_models.json` (contract below).
- Evidence tiers now come from the CHRONOLOGICAL SPLIT (see below), not the August full-sample study:
  heat/verdict only on `edge` tier; everything else renders plain. The August numbers survive as
  `evidence_aug` on every route and model in the JSON, for reference only.
- Deploy hold set (.deploy-hold). Cache-bust ?v= on app.js/styles.css when editing.

## Lanes
- [x] L2-P engine v2 — DONE 2026-09-02 18:11 IST (coverage per lens, rows with a hurdle, all/US: P 93.0/90.7 · B 84.5/88.5 · C 83.2/71.7 · G 71.1/56.8 · E 68.0/54.1 · D 59.4/42.8 · F 45.5/35.7 · K 32.2/30.2 %. 10,619 rows, 13.7 MB, 178s cold / 8s cached, `version:2`. Auto lens: P 2546 · C 2453 · E 1548 · K 1132 · B 888 · G 775 · D 695 · F 473 · none 109. vdict: Demanding 3067 · In line 3018 · Priced low 2722 · Turnaround bet 1000 · Below IC 331 · Peak earnings 303 · Trough 159 · Floor 19. Scanner column `dps_common_stock_prim_issue_fy_h` probed + accepted and added to the pull, so dps_g5 is a real DPS CAGR on 5,797 rows (510 fall back to EPS, `dps_g_basis`). Tiers read `split_results_v2.json` (75 tests) per lens x route. cons_up/agree/disp/n_models/score are gone; fv_/up_ survive only for each row's own 8 lens models.)
- [x] L2-F face v2 — DONE 18:22 IST (app.js?v=322 / styles.css?v=147; localhost only, .deploy-hold stands).
      v1 face DELETED wholesale (vmModels/vmPctileMap/vmInputFields/vmAgreeScale/vmSelBandCols, the Cons ↑ /
      Agree / N / Disp / Flags / Score / Fit columns and the 28-model select fill are gone, not commented out).
      Three bands now: `vmroute` Route (Route chip w/ route_why + primary-lens tier · Read chip on Capital's
      chip classes, tooltip = vdict_why · Mom) | `vmlens` Lens (dynamic gateLabel, stamped in rotModelCols
      because BOTH the label and the key it hangs off move with the dropdown) | `vmcross` Cross-lens (CAP yrs ·
      Growth share · Cycle pos · Peer prem · Floor %, deduped against the lens band so a forced C/K/P/E/F band
      never prints its own column twice). AUTO band is generic — Lens chip · Implied · Delivered · Hurdle ·
      H %ile · Context · FV · Upside — because every row runs a different lens; FORCING a lens swaps in that
      lens's own named columns. HEAT: only Hurdle and H %ile, only where lenses[].evidence[route]==='edge'
      (per-lens span in VM_HUR_SPAN, H %ile inverted so green=low=undemanding). Verified: JPM on forced C
      shades both cells (C has edge on bank+utility); PBF/MPC/DINO on energy shade neither.
      FV/Upside kept as grey CONTEXT at the end of the lens band, never shaded, never in the Read; the lens's
      own model is picked per row (D→ddm, B→ptbv when book_basis==='rote' else rim, C→pe_n7 or cca_ebitda_n5
      on cycle_basis, P→VM_MULT_MODEL[mult_name] with a fallback chain, E→epv, G→graham, K→eva, F→ncav).
      Dropdown = Auto + 8 lenses in 4 optgroups (Income D/E/G · Asset B/F · Market P/C · Specialised K), with
      the edge-route COUNT beside each; the unbuildable models moved to the Guide, read from the payload's own
      not_buildable[]. Leaderboard → Sector · # · Route · Cov · Med hurdle · Med CAP yrs · Med growth share ·
      Med cycle pos, and ONLY Med hurdle can shade (gated on the route's primary-lens tier — which currently
      means nothing shades, since C's two edges are on routes where C is the SECONDARY lens). Strip + Guide +
      ROT_MODEL_DESC rewritten for lenses; signalField now returns 'vm_vdict' on this face. ▦ Metrics
      ride-along unchanged (wlMetricValCols → rotModelCols) and verified for all 8 lenses.
      DEVIATIONS from LENS_SPEC, forced by the shipped payload: P's hurdle is mult_prem (the engine declares
      it), so Peer prem carries the heat and PEG hurdle is a plain second hurdle beside it; MVA/IC is not
      shipped so the K band shows a `State` chip (years/perpetual/turnaround/below IC) in its place; NCAV/sh
      and Net cash/sh are not shipped so the F band is Floor % · Below floor · FV (=NCAV/sh), with Upside
      dropped there because up_ncav is Floor % − 100.
- [x] L-P pipeline engine — **DONE 2026-09-02**. `pipeline/engine_valuation_models.py` -> `web/data/valuation_models.json` (11.8 MB, 10,619 rows, 20 markets, 199s cold / 9s cached). 19 models built, 8 declared not-buildable; 18 routes; 9,414 rows carry an auto model + score (2,860/3,481 US), 10,556 carry at least one fair value. Median 13 models a row. Wired into run_all.sh and run_close_refresh.sh after fetch_valuation.py. See L-P notes below.
- [x] L-F frontend face + dropdown (agent) — status: DONE 2026-09-02
- [x] L-D assessment doc VALUATION_MODELS_ASSESSMENT.md — DONE 2026-09-02 (valuation-models/)
- [x] L-V chronological split validation — DONE 2026-09-02 (see "Split validation" section below); main session then switched utility/staples/energy to their pre-registered PAIRS (engine PAIRS dict): script split_validate.py, results split_results.json + SPLIT_VALIDATION.md, then engine tiers read from the results file
- [x] L-F2 band headers + forced-model percentile + how-to-read strip — DONE 2026-09-02
      (Route | Auto read | Consensus·all models | Model·<name> via METRIC_GATE + a dynamic gateLabel in
      rotModelCols; `Model %ile` = within route×market percentile of `up_<id>` over all 10,619 payload rows,
      cached per model id, heated only where the forced model is on-route AND edge-tier; one-line reading
      strip above the table, survives the ▤ Leaderboard toggle. app.js?v=316 / styles.css?v=145.)
- [x] verify on http://localhost:8799 — DONE 2026-09-02 main session: face on, dropdown (29 options, 8 disabled) swaps the model band, leaderboard + table populated (PBF/MPC/DINO checked), zero console errors; engine sector rows now need n ≥ 5 (MIN_SECTOR_N)
- [x] memory note (valuation-models-engagement.md) + owner summary — DONE 2026-09-02

## JSON contract — web/data/valuation_models.json
{ as_of, n, markets:{mkey:n}, gate:"full-sample", 
  models:[{id,name,short,approach:"income|market|asset|special",family,needs:[fields],evidence:{sector,ic,t,q5q1,tier:"edge|weak|none"},
           applies:[route ids],buildable:true|false,why_not:str|null,columns:[field ids this model shows]}],
  routes:{route_id:{name,primary:[model ids],secondary:[model ids],reason}},
  rows:{SYMBOL:{route, route_why, auto_model, fv_<id>, up_<id> (% upside = fv/price-1), score (0-100 within route×market on auto model),
        cons_up (median upside over applicable models), n_models, agree (share of models with up>0), disp (IQR of upsides, pp),
        vdict:"cheap|fair|rich|no_edge|flag", flags:["below_ncav","below_net_cash","cyclical","high_growth","loss_making","payer"],
        raw inputs: tbvps,bvps,eps_ttm,eps_n7,dps,gp_ttm,ebitda_n5,cfo_ps,ncav_ps,ic_u,industry,peer_<mult> medians used}},
  sectors:[{market,sector,route,n,cov,med_cons_up,med_disp}] }
Model ids: dcf_fv, epv, ddm, rim, graham, pe_n7, cca_ebitda, cca_ebitda_n5, cca_sales, cca_gp, cca_pe, cca_pb, cca_cfo, cca_fcf, peg,
           ptbv, pnav, ncav, eva, (rdcf = reference to valuation.json implied_x/req_cagr/hurdle, not recomputed).
Not buildable (listed with why_not): precedent_tx, sotp, rnpv_real_options, vc_method, replacement_cost, p_affo, reserve_nav, relief_royalty.
Routes: bank, bdc, spac(exclude), insurer, assetmgr, lender, reit, developer, utility, staples, energy, health, biotech_loss, industrial,
        consdisc, comm, it, materials, cyclical(overlay), high_growth(overlay).


## L-P notes (pipeline engine, 2026-09-02)

**Run.** `python3 pipeline/engine_valuation_models.py` (`--refresh` forces the scanner,
`--markets US,India` for a fast loop). One POST per market, 20 markets, cached to
`data/valuation_models_raw.json`; the cache is reused for 12h **and** only while its
`as_of` still matches valuation.json's session — `close` comes out of that cache and every
upside is `fv/close - 1`, so an overnight cache would price yesterday against today.

**Scanner.** All 40 requested columns were accepted (`rejected_fields` is empty, and is
re-checked every cold run). `ppe_total_net_fq` is accepted but returns null everywhere, so
replacement-cost stays in the not-buildable list.

**Coverage (rows with a fair value, all / US):** cca_pb 95%/94% · cca_cfo 83%/78% ·
rim 84%/89% · cca_pe 79%/69% · graham 79%/69% · pe_n7 79%/64% · cca_sales 75%/66% ·
peg 75%/63% · cca_gp 74%/65% · cca_fcf 71%/69% · cca_ebitda_n5 68%/53% · cca_ebitda 68%/56% ·
epv 61%/48% · ddm 61%/44% · dcf_fv 54%/48% · eva 48%/43% · ncav 40%/27% · ptbv 11%/14% ·
pnav 0.6%. Verdicts: 4,773 fair · 3,346 no_edge · 1,050 rich · 995 cheap · 455 flag.

**Routes (n):** industrial 2147 · it 1590 · consdisc 1217 · materials 1055 · health 738 ·
staples 548 · bank 541 · comm 332 · biotech_loss 329 · assetmgr 323 · reit 315 ·
developer 308 · energy 303 · utility 274 · insurer 222 · lender 181 · spac 126 · bdc 70.

**Contract deltas the front end must know**
- `row.route_why` is the SHORT sentence; the full argument is `routes[r].reason`. Rows that
  deviate from their route (cyclical override) carry a different sentence.
- `rdcf` reference fields are `rdcf_x` (implied_x), `rdcf_cagr` (req_cagr), `rdcf_hurdle`,
  `rdcf_vdict` — prefixed so they cannot collide with the row's own `vdict`.
- `gp_ttm` and `ebitda_n5` are emitted in MILLIONS of the listing currency, `ic_u` in USD
  millions. `fv_*` and every per-share raw input are in the listing currency, minor units
  normalised (LSE pence -> pounds).
- `up_*` is clipped to [-95, +500] pp for storage. Medians are unaffected.
- Only positive `fv_ncav` / `up_ncav` are written, and never on a financial route.
- Rows also carry `market`; top level carries `unmapped_industries` and `rejected_fields`.
- **`cons_up` is not centred on zero.** Tape median -10.8pp, IQR (`disp`) median 60.2pp. The
  absolute models (DCF, EPV, DDM, RIM, EVA) are structurally conservative while the
  comparable-company models centre near zero by construction, so the mix sits below zero.
  Read `score` (a within-route x market percentile) for cross-section, `cons_up` for level.

**Six judgement calls, all deliberate**
1. **Peer pools are route x market, not sector x market** (ladder: route x market -> route
   worldwide -> sector x market -> sector). GICS Financials holds banks at a 12.3x median
   P/E, insurers at 11.8x and asset managers at 20.7x; one Financials median is a peer group
   for none of them, and separating them is the whole argument of §7.
2. **The EV-multiple mask is by ROUTE, not by GICS sector.** fetch_valuation masks
   {Financials, Real Estate}; that is right for a bank and wrong for a property DEVELOPER,
   whose route's only model IS EV/EBITDA. 316 rows differ, all developers. Both EV and
   EBITDA there come straight from the scanner, so nothing masked upstream is reached around.
3. **DDM needs a yield of at least 0.5%.** "Payers only" read literally made NVIDIA a payer
   on a 0.13% yield and capitalised it to $0.35 against a $217 price. The `payer` FLAG still
   fires on any yield.
4. **Graham's Y is floored at 4.4.** The 4.4/Y term exists to make the formula harsher when
   money costs more than in 1974; unfloored it licensed a 1.76x uplift in Japan and valued
   Toyota at 2.8x its price on the discount rate alone. Floored, it can only ever penalise.
5. **The cyclical override does not fire on high-growth rows.** `rev_vol_hi` is the top third
   by revenue-growth volatility and catches both steel mills and Shopify; normalising Shopify
   over five years prices it at 7% of its share price. The 907 rows with both flags keep the DCF.
6. **NCAV is masked on financial routes.** JPMorgan's current assets minus total liabilities
   prints -$858 a share, which is a fact about a balance-sheet taxonomy, not a business.

**BUG FOUND UPSTREAM — `dcf_*` are LOCAL-currency millions, not USD.**
`fetch_valuation.py:888` builds `dcf_rev/dcf_fcf/dcf_ebit/dcf_ebitda/dcf_ev` as
`raw_scanner_column / 1e6` and its comment calls the result "$m". Every scanner column
outside America arrives in the LISTING currency, so on 17 of 20 markets those five fields are
local-currency millions while `mcap_u` on the same row is real USD. Netting them directly
(`dcf_ev - mcap_u/1e6`) made Samsung Electronics' fair value 400x its share price. This
engine converts market cap INTO local millions instead; ◆ Capital itself is unaffected
(implied_x and the hurdle are ratios), but **any front-end panel that rebuilds `_fade_path`
in the browser from `dcf_*` plus `mcap_u` will hit the same trap** — the comment at line 888
should be corrected and the five fields renamed or converted.

**Industries.** Routed off TradingView's industry string first (universe.csv carries both the
TV taxonomy and GICS sub-industries on index names — both are mapped), then the GICS-11
sector. Seven strings inside Financials/Real Estate stay unmapped and fall through to their
sector: Chemicals: Specialty, Data Processing Services, Homebuilding, Information Technology
Services, Internet Software/Services, Miscellaneous Commercial Services, Packaged Software —
all of them sector_overrides.py cases (fintech filed under Financials, Zillow under Real
Estate). They are re-listed in the JSON's `unmapped_industries` on every run.

## L-F notes (frontend, 2026-09-02)
Shipped on localhost (deploy still held). `◇ Models` is the FOURTH face of Companies
(`rotation`) and of the scanner tabs' ▦ Metrics view. Precedence ◇ Models > ◆ Capital >
▦ Fundamentals, in both `TABS.rotation.get columns()` and `wlMetricView()`.

New ids: `#f-face-val` (button), `#f-valmodel` (model select, populated from `models[]`
at load, unbuildable ones `disabled` with `why_not` on hover). localStorage keys
`dash-rotmodels` (Companies face), `dash-wlval` (▦ Metrics face), `dash-valmodel`.

New app.js entry points: `loadValModels` / `mergeValModels` / `rotModelCols(modelId)` /
`vmSelBandCols` / `rotModelLeadHtml` / `vmGuideExtra` / `ROT_MODEL_DESC` /
`vmFillSelect` / `wlMetricValCols`. Every engine field is stamped onto the row under a
`vm_` prefix (plus `row.vm` = the raw object) so nothing can collide with ◆ Capital's
bare `vdict` / `roic` / `wacc`.

WHAT THE FRONTEND ASSUMES — change the engine and these follow:
- `routes[id].name` currently equals the id, so the face carries its own display labels
  (`VM_ROUTE_LABEL`). Ship a human `name` and it will be used instead.
- ROUTE-level `evidence.tier` drives ALL heat on the consensus columns; model-level
  `evidence.tier` drives heat on a forced model's Upside, and only on on-route rows.
  Nothing outside the `edge` tier is ever shaded.
- `agree` is auto-detected as a 0-1 fraction or a 0-100 percent (max over 400 rows).
- `models[].columns` is treated as the model's OWN fv_/up_ pair plus optional inputs;
  raw-input columns are `columns ∪ needs` intersected with the fields rows actually
  carry, capped at four. `req_cagr` / `hurdle` / `implied_x` alias to `rdcf_*`.
- Sector board reads `sectors[]` as a full-tape precompute — it is NOT re-cut to the
  active filter (unlike ◆ Capital's board), and the legend says so.

KNOWN GAPS: the 🌐 Countries board is not model-aware (still shows the perf/cap/fund
metric picker); `ctryGridNeeds()` has no `vm` branch. `vm_score` is dropped on scanner
tabs whose own column is also labelled "Score" — that is `wlMetricView`'s existing
duplicate-label rule, not a bug.

## Split validation — DONE 2026-09-02 (the gate that was pending)

**Status.** Run and wired. `pipeline/engine_valuation_models.py` reads
`valuation-models/split_results.json` via `load_split()`; every route's and model's `evidence` is
now the TEST half of the pre-registered split and the August numbers are kept as `evidence_aug`.
Top-level `gate` = "chronological split fy2021-24 (train fy2017-20); heat = test-half t>=2 + BH
q0.10", with a `gate_detail` block naming the results file. Delete the results file and the engine
falls back to the August behaviour automatically.

**Headline.** 62 pre-registered cells, 56 scored, 22,282 US company-years fy2017-2024, runtime 2 s.
**Only BANKS keep `edge`** — on the pair (P/TBV + 7y-normalised P/E, test IC 0.169, t 8.9, +8.4pp/yr,
BH pass), not on P/TBV alone (t 2.59 train -> 0.73 test). Insurers, utilities, staples and consumer
discretionary demote edge -> weak; **lenders and REITs demote edge -> none** (REIT residual income
reads IC 0.0001 in the test half). Energy, health and industrials fall weak -> none. On the face
that is 3,346 -> 7,030 `no_edge` rows of 10,619; `cheap` 995 -> 418, `rich` 1,050 -> 420, `fair`
4,773 -> 2,296, `flag` unchanged at 455.

**Consensus loses to the best single model 13 routes to 2**, and both wins are inside noise — the
`Cons ↑` column is a dispersion read-out, not the route's ranking signal.

**Three things flagged for a human, deliberately NOT acted on** (changing them after reading the
test half is the overfit the split exists to prevent): utilities' *secondary* (5y-normalised
EV/EBITDA, IC 0.326, t 9.17, +30.5pp — the strongest cell in the grid) beats its primary; banks'
*secondary* carries the pair; ◆ Capital's `Hurdle` is significantly NEGATIVE in industrials
(t -2.46) and `Exit ×` earns heat in IT alone (t 6.62, but only +1.8pp/yr). Also found: asset
managers' declared secondary `dcf_fv` is masked by `fetch_valuation` on Financials and renders on
3 of 323 rows — a dead second read.

**Not testable on this panel:** `ncav` (no current-assets or total-liabilities history in any feed),
so the biotech_loss below-net-cash flag is neither confirmed nor refuted; `bdc` and `developer` are
`untested` (route-years never reach the 25-name cell minimum often enough).

**Files.** `valuation-models/split_validate.py` (`--dry` prints the frozen grid, `--fresh` ignores
checkpoints) · `split_results.json` · `split_ckpt.json` · `split_validate.log` ·
`SPLIT_VALIDATION.md` (verdict, full 62-cell table, biases). Route B (the prospective test off
`valuation_history.parquet`) is unchanged and still reads out from ~2026-11-22.

## Next steps (owner decides; none started)
1. Owner review at localhost:8799 → "publish" releases .deploy-hold (bump ?v= already done by lanes: app.js v315 / styles v142).
2. ~~Chronological-split validation~~ — **DONE 2026-09-02**, see the Split validation section above (`SPLIT_VALIDATION.md`). Open decision: whether to promote utilities' secondary over its primary, and what the `weak`/`none` routes' copy should now say.
3. REIT route: add the regression-residual warranted-P/B variant (measured 0.190 vs formula 0.101, CAPITAL_IMPROVEMENTS_SPEC §2.2); today `rim` (single-stage formula) is the auto model.
4. Upstream: fetch_valuation.py dcf_* are LOCAL-currency millions outside the US while mcap_u is USD (comment says "$m") — engine works around it; a task chip was filed for the comment fix + consumer audit (Expectations panel rebuilds _fade_path in the browser).
5. 🌐 Countries board is not model-aware (ctryGridNeeds has no vm branch); vm_score is dropped on scanner tabs whose own column is labelled "Score".
6. Preferred-line / dual-class filters before trusting book-based tops (ZIONP, BBD/BBDO); Financials sector aggregate split by route is done in this engine's sectors[] (route-keyed) but ◆ Capital's own Financials row is unchanged.
- [x] L-F3 Mkt Cap + Wt % (capCols, frozen with the identity block like every other face) + Mom (Capital's mom_score cell) on ◇ Models — DONE 2026-09-02 17:20 IST by main session (app.js v317)
- [x] L2-V split v2 — DONE 2026-09-02 18:05 IST: 106 pre-registered lens cells, 75 scored — NO route's primary lens hurdle keeps edge on the test half (best insurer mult_prem t 3.33, fails BH); the only 2 edges are cross-lens norm_prem on bank (t 10.2) + utility (t 16.3), which are v1's pe_n7/n5 findings re-labelled; gvm is the only broadly consistent cross-lens read (Q5−Q1 positive in 14/14 routes, +10.4pp/yr, none significant) and growth_share is backwards in PM units (Q5−Q1 negative 14/14); see SPLIT_VALIDATION_V2.md + split_results_v2.json (lens_tier[route][lens])
- [x] L2-P2 main session 2026-09-02 18:40 IST: CYCLICAL_INDUSTRIES override (semis/memory/hardware/metals/commodity chem/oil&gas/shipping/autos/homebuilding/airlines/paper/machinery → Cycle lens beats the high-growth overlay) + on lens C the Peak earnings / Trough reads speak before Demanding / Priced low. MU/SNDK/NVDA now read Peak earnings (8.6× / 56× / 20.6× mid-cycle, +473%/+500%/+500% vs peers on mid-cycle earnings).

## Option lenses (Model Lab v2) — started 2026-09-02 19:05 IST (spec OPTION_LENS_SPEC.md)
- [ ] L3-P engine `pipeline/engine_option_lenses.py` → web/data/option_lenses.json (agent)
- [ ] L3-F Model Lab tab: one lens face + dropdown replacing the 5 faces (agent)
- [ ] L3-V validation on iv_history: HAR-RV forecast quality, vol hurdle vs raw VRP, AR(1) reversion, chronological split (agent)
- [x] L3-D OPTION_MODELS_ASSESSMENT.md — DONE 2026-09-02 19:15 IST
- [x] verify localhost:8799 Model Lab — DONE 2026-09-03 00:05 IST (main session: lens board + 4 bands + strip render, NVDA Vol cheap 30.7 vs 40.3, Term lens shrunk reversion −4.88vp, single fetch of option_lenses.json, no console errors on the final load; the one 404 in the cumulative log was the earlier stub probe)
- [x] L3-P engine option lenses — DONE 2026-09-02 21:26 IST: `pipeline/engine_option_lenses.py` → `web/data/option_lenses.json` (614 US names, 811 KB, 0.8s), wired after engine_option_models.py in run_options.sh. Coverage V 100%/614 · T 99.5%/611 · X 98.5%/605 · E 22.6%/139 · S 19.9%/122 · F 19.9%/122; auto lens V 514 / E 100; gate ok 23 / failed 103 / unknown 488 (spread only on 126 names). Reads: Fair 248, Vol cheap 215, Illiquid 103, Vol rich 41, Event rich 4, Event cheap 3. NEW: pooled HAR-RV (YZ 1/5/22 regressors, cc-21d target) OOS R² 0.608 vs naive RV20 0.505 on the held-out year; AR(1) IV reversion on 611 names. Heat follows option_lenses_validation.json test-half tiers → 5 cells (V VRP>8, V hurdle>8, V IV%ile≥90, T rev≥5, T reversion); the shipped IV%ile≤10 BUY cell is shown but NOT shaded (lane tier none).
- [x] L3-V option lenses validation — DONE 2026-09-02 21:30 IST: 297k symbol-days/614 names, 6 pre-registered cells x 3 halves; the HAR hurdle is a BETTER RANKER than the raw VRP (IC 0.126 t 9.5 vs 0.103 t 7.58, in both halves) but the two threshold cells are indistinguishable (+1.65 vs +1.50 test); AR(1) reversion is the cleanest relationship in the file (IC −0.44 vs the actual 21d IV change, t −12.3, negative on 99% of dates) though it over-promises size (MZ slope 0.69 → shrink the hurdle by ~31%); 4 of 6 cells keep edge on the test half (vrp>8, hurdle>8, IV%ile≥90, rev≥+5) and the two BUY cells FAIL on sign flip — including the house audit's starred IV%ile≤10 (+2.76 published, −0.21 on the train half); EWMA(0.94) beats HAR on RMSE (DM t 9.6 vs 2.4) so the spec's "fallback" is the better point forecast, HAR wins QLIKE + calibration; the binding caveat is regime, not n — March-2025 (−18.8 baseline) is the only vol shock in 24 months and it sits entirely in the TRAIN half, so every test-half tier means "holds in a year with no explosion"; see OPTION_LENSES_VALIDATION.md + option_lenses_validation.json (`tiers` map for the engine)
- note 2026-09-02 23:45 IST: first L3-F agent was cut by the session rate limit after writing the app.js lens module (olData/olCols… at ~2386-2900) and removing the old ml* builders; index.html still had the five f-ml-* buttons and no #f-ol-lens. A second agent was launched to finish the wiring (select, tab columns getter, loader, toolbar sync, handlers, strip, guide, stub removal). Engine: reversion_hurdle now shrunk by the measured MZ slope 0.69 (raw kept as reversion_hurdle_raw).
- [x] L3-F Model Lab lens face — DONE 2026-09-02 23:55 IST (finished by second agent after rate-limit cut): index.html five f-ml-* buttons → `<select id="f-ol-lens">` beside f-valmodel; app.js wiring was already complete (columns getter, loader, toolbar sync, change + lens-board handlers, strip, guide) and was verified rather than rewritten. TWO BUGS FOUND AND FIXED: (1) OL_LENS_DEF.V.imp named `iv_imp`, a key the payload does not ship — the Vol lens Implied column dashed on all 614 rows in both Auto and forced-V; renamed to `vol_impl` (the real key, IV30 or ex-earnings vol per vol_impl_basis). (2) the read strip and the ⓘ Guide both claimed heat was Vol-only / two cells, while olHurdleHeat shades any edge-tier lens — T rows demonstrably shade too; strip now says "(Vol sell cells, Term reversion)" and the Guide bullet is GENERATED from olData.heat_cells (5 cells across V and T) so it cannot drift again, and it names the IV%ile≤10 buy cell as evidence-but-not-shaded. Deleted web/data/option_lenses_stub.json and its now-phantom run_status.json dates entry (it would have counted toward the header's "N stale" badge). (3) loadOptionLenses had no in-flight guard, so the 847 KB payload was fetched 3x per visit to this tab (~1.7 MB wasted on the public deploy) — concurrent callers now share one promise, measured 3 fetches -> 1. app.js?v=335, styles.css?v=151. Verified on localhost:8799 at 1680x1000: 4 bands, Auto/V/T/S/X all swap columns and band label, NVDA "Vol cheap" 30.7 vs 40.3 = -9.58vp, T gives reversion -4.88vp H%ile 12, select hidden on every other tab, lens-board click toggles, zero console errors.
- [x] 2026-09-03 00:30 IST owner report 'NO DATA HERE' on Model Lab (F · Surface, S&P 500, ≥$10M/day → 'No rows match the current filters'): not reproducible on a fresh profile (499 rows). Root cause: per-tab column filters (state.colFilters[tab], persisted in dash-filters) set on the OLD Pricer face columns (am_prem_*/div_basis…) survive the rebuild and fail every row. Fix in applyFilters(): prune filter keys that no current column or row carries, persist via saveTabFilters() (app.js v336). Owner-side: a single Reset or reload also clears it.
- [x] 2026-09-03 00:45 IST ROOT CAUSE of 'NO DATA HERE': the Shortlist-only toggle (state.shortOnly, dash-shortonly) applied on EVERY tab while its button is hidden outside SHORT_TABS — Model Lab is not in SHORT_TABS, so a toggle switched on while marking names on Companies emptied the tab with nothing on screen explaining it. Fixed in applyFilters(): shortOn now requires SHORT_TABS.has(state.tab) (app.js v337). The dead-column-filter pruning (v336) stays as a second guard.
