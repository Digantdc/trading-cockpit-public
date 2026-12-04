# Chronological-split validation — ◇ Models **v2 lenses** (2026-09-02)

Grid frozen in `split_validate_v2.py` and written to `split_results_v2.json` **before** a single IC
was computed. 106 cells · 75 scored · 22,282 US company-years, fy2017-2024, 3,183 symbols, 18 routes
· runtime 1.5 s. Train fy2017-20 / test fy2021-24; heat = test-half t ≥ 2 **and** Benjamini-Hochberg
q = 0.10 across the whole grid. Every metric is scored as `metric × orient`, so a positive IC always
means "the lens ranks the way LENS_SPEC claims"; a significantly negative t is an `investigate`,
never a sign flip.

---

## Verdict

**1. No route's primary lens hurdle keeps edge on the test half. Not one of the twenty.**
Sixteen primaries scored (four routes never reach 25 names a year — see *Untested*), and the tier
counts are **0 edge · 5 weak · 11 none · 0 investigate**. The best primary is the insurer P/CFO
premium (`mult_prem`, test IC 0.226, t 3.33, +24.6 pp/yr) — a real number that still fails BH at
q0.10 against a 75-test grid. The other four `weak` primaries are asset managers' P/E premium
(t 1.78), consumer discretionary's Graham hurdle (t 1.37), health's EV/GP premium (t 1.33) and
lenders' Graham hurdle (t 1.33).

**The hurdles that looked best in the train half are exactly the ones that died.** Communications'
dividend hurdle went t 5.85 → **0.28**; banks' ROTE hurdle t 3.82 → **0.59**; utilities' dividend
hurdle 1.86 → 0.84; energy's normalised P/E premium 1.39 → 0.42. Only consumer discretionary's
Graham hurdle survives the crossing roughly intact (1.95 → 1.37). This is the whole reason the split
exists: on the full sample four of those five would have been shipped as evidence.

**2. The only two `edge` cells in the grid are cross-lens `norm_prem` — and they are v1's finding
wearing a new label.** Banks (test IC 0.228, t 10.23, +17.3 pp/yr) and utilities (IC 0.235, t 16.27,
+19.2 pp/yr) both clear t ≥ 2 and BH. `norm_prem` inside a route-year is a strictly monotone
transform of `P / median-7y-EPS` (verified: rank ρ = 1.000), so the bank cell is numerically v1's
`pe_n7` cell (v1: IC 0.229, t 7.87, +16.2 pp) and the utility cell is the EPS cousin of v1's
`cca_ebitda_n5` (v1: IC 0.326, t 9.17, +30.5 pp). **The v2 face inherits exactly two pieces of
evidence from the panel, and they are the same two normalised-multiple facts v1 found.** Nothing
about inverting a model into a hurdle created new predictive content.

**3. Is any cross-lens metric a broad ranking signal across routes? One is — `gvm` — but in
consistency, not in significance.**

| cross-lens metric | routes scored | test IC > 0 | Q5−Q1 > 0 | mean test IC | mean Q5−Q1 | edge / weak / none |
|---|---|---|---|---|---|---|
| **gvm** (growth %ile − multiple %ile, higher better) | 14 | **13 / 14** | **14 / 14** | +0.078 | **+10.4 pp/yr** | 0 / 7 / 7 |
| **norm_prem** (lower better) | 12 | 10 / 12 | 9 / 12 | +0.087 | +6.4 pp/yr | **2** / 5 / 5 |
| **cycle_pos** (lower better) | 14 | 9 / 14 | 11 / 14 | +0.023 | +5.1 pp/yr | 0 / 2 / 12 |
| **growth_share** (lower better) | 15 | 10 / 15 | **0 / 14** | +0.009 | **−10.7 pp/yr** | 0 / 2 / 12 |
| **cap_years** (lower better) | 5 | 3 / 5 | 3 / 5 | +0.020 | −0.7 pp/yr | 0 / 1 / 4 |

*`gvm` is the broad one.* Its Q5−Q1 is positive in **every single scored route** (14/14, mean
+10.4 pp/yr) and its test IC is positive in 13 of 14, yet **no route clears the pre-registered bar**
(best: insurers t 6.90, banks 2.72, utilities 2.61, staples 2.52, consumer discretionary 2.16 — all
fail BH). Read it honestly: the routes are not independent draws (same four years, same market
factor), so the across-route sign count is descriptive, not a test. What can be said is that "grows
faster than its multiple rank" is the only v2 field that never points the wrong way, and that a
pooled cross-route version of it is the obvious next pre-registration — one that this run is not
entitled to score, because pooling was not in the frozen grid.

*`growth_share` is the only field that is actively backwards in PM units.* Its rank IC is ~0
(mean +0.009), but the Q5−Q1 is **negative in 14 of 14 routes** (mean −10.7 pp/yr): buying the names
where little of the price is paying for growth loses about 10 pp a year to the names where most of
it is. Lens E should ship as a descriptor of what the price is made of, never as an attractiveness
ranking, and the `Growth share` column must not be heat-shaded low-is-good.

*`cap_years` is the weakest of the five and barely testable.* Coverage is 0.22 of company-years
(0.28 outside financials) because `cap_years` only exists where EVA > 0 **and** MVA > 0; LENS_SPEC
rules lens K out on the seven financial routes; and where it is its route's primary it fails
(industrials t −1.44, IT +0.52). No route earns even `weak` on it as a primary.

*`cycle_pos` ranks nothing.* Two `weak` cells (utilities 4.33, staples 1.97) against twelve `none`.
It is a state descriptor — "peak / mid / trough" — and the split says it should stay one.

**4. Nothing is an `investigate`.** No cell reaches t ≤ −2 on the test half, so no lens is
significantly backwards as a rank (the `growth_share` tail behaviour above is a spread fact, not a
significant IC).

### What this means for the face
* Heat `Hurdle` on **no route** — no primary hurdle earned it.
* Heat lens **C on banks and utilities only** (`norm_prem`), which is where v1 already put the heat.
* Show `CAP yrs`, `Growth share`, `Cycle pos`, `Peer prem` and `gvm` as **descriptive columns**, un-shaded.
* Lens **F is untestable on this panel** (no NCAV / net-cash history in any feed) — Guide only, exactly as v1 concluded for `ncav`.

---

## Engine hand-off

`split_results_v2.json` carries, besides `results[]` (one record per cell with `route`, `lens`,
`metric`, `orient`, `orient_txt`, `candidate`, `cov`, `ic_*`, `t_*`, `q5q1_test`, `p_test`,
`bh_pass`, `tier`, `ics_by_year`, `cells_by_year`, `thin`), a ready-made lookup:

```
lens_tier[route][lens] = {metric, orient, tier, t_test, ic_test, q5q1_test, candidate}
```

The route's own **primary** hurdle decides its primary lens; every other lens is decided by its
cross-lens candidate (P → `gvm`, K → `cap_years`, E → `growth_share`, C → `norm_prem`). A missing
`(route, lens)` was never registered in the grid — show the lens, never heat it. `results[]` records
carry `lens_tier_cell: true` on exactly the 82 cells that feed that map.

---

## Untested (31 cells)

* **Whole routes** — `bdc`, `spac`, `biotech_loss`, `developer`: route-years almost never reach the
  25-name cell minimum, so every cell on them is `untested` (same outcome as v1 for `bdc` and
  `developer`).
* **Lens F everywhere** (`floor_pct`): NCAV needs current assets and total liabilities per fiscal
  year and net cash needs a cash history; TradingView serves no history array for any of the three
  and the SEC frames were pulled for equity / goodwill / intangibles only. Unchanged from v1's
  `ncav` verdict — the biotech below-net-cash flag is neither confirmed nor refuted.
* **Lens K on the seven financial routes**: not built, by spec — invested capital = debt + equity is
  not a capital base when debt is the raw material.
* **`cap_years` on utilities (cov 0.12) and communications (0.21)**: too few company-years with both
  EVA > 0 and MVA > 0 to reach six scored years.

## Biases and caveats

1. **Peer-relative metrics are monotone transforms of the raw multiple inside the scoring cell.**
   `norm_prem`, `n5_prem` and `mult_prem` divide by a route-year median that is a *constant* within
   the cell, so their Spearman IC is identical to the raw multiple's. The premium framing is a
   presentation choice; it adds no information over "cheap vs its peers this year", and the run does
   not claim otherwise.
2. **`gvm` and `mult_pct` are built from within-cell percentile ranks**, i.e. they are legitimately
   two-dimensional (growth rank minus multiple rank) — this is the one cross-lens field that is not
   a re-skin of a single multiple.
3. **`growth_share` is clipped 0-100 as LENS_SPEC specifies, and 29.4% of company-years sit exactly
   at 100** — 99.9% of them loss-makers, whose EPV is negative. Those names are one giant tie, which
   both flattens the IC and stuffs the "expensive" tail with every loss-maker. The negative Q5−Q1 is
   therefore partly a loss-maker-vs-profitable effect, not a pure growth-share effect.
4. **`cycle_pos` goes negative in a loss year** (6.8% of the company-years where it is defined) and,
   oriented lower-is-better, those names sort to the top as "deepest trough". That is the spec's
   definition, kept deliberately, but it means the metric's attractive tail is partly a
   negative-earnings tail.
5. **Stated proxies** (all in the JSON's `proxies` block): COE = 10Y UST at the 30-June scoring date
   + 5% × beta with **beta held constant** per name (TradingView serves one beta, not a history), so
   COE moves across years only through the risk-free; **WACC ≈ COE** — no cost-of-debt history
   exists on this panel, so levered names' WACC is overstated and their `cap_years` understated;
   **EBIT ≈ net income grossed up at 21%**, which makes NOPAT collapse back to net income exactly
   (no interest add-back), understating levered ROIC and therefore EVA; **g = 3% flat**; **EV = mcap
   + total debt** (no cash netted, because no cash history is served) — so EV is overstated on
   cash-rich names, which pushes their `growth_share` up and their `cap_years` up.
6. **`eps_n7` and `ebitda_n5` are medians here** (LENS_SPEC's wording) where v1's panel columns
   `ep_n7` / `ebitda_ev_n5` were **means**. That is the only methodological difference between the
   bank cell here (t 10.23) and v1's `pe_n7` cell (t 7.87).
7. **Four yearly ICs give the test-half t three degrees of freedom.** BH at q0.10 over 75 tests is
   punishing there — `bh_pass_normal` (the same p under a normal reference) is reported per record as
   a sensitivity. Exactly five cells pass under it and not under the gate — insurers' `mult_prem`
   (t 3.33), insurers' `gvm` (6.90), utilities' `cycle_pos` (4.33), banks' `gvm` (2.72) and
   utilities' `gvm` (2.61) — and all five stay `weak`. That sensitivity is **not** the gate; it is reported so the
   distance between "no evidence" and "no power" stays visible.
8. **Survivorship**: the panel is today's listed US universe with history attached, so delisted
   names are absent. It biases every cell in the same direction and does not favour one lens.
9. **`div_hurdle` covers 41% of company-years** by construction (payers with ≥ 0.5% yield and a
   five-year DPS history). On utilities coverage is 0.83, on staples 0.54, on communications 0.43 —
   the communications D-lens cell is thin in names as well as dead in the test half.
10. **Financial routes keep an EV-based `growth_share`** (LENS_SPEC assigns lens E to asset
    managers), where EV = mcap + debt makes debt look like capital. Those cells are reported but
    should never be headlined.

---

## Full grid (106 cells, sorted route → candidate → metric)

`or` = orientation (−1 = lower is better, +1 = higher is better). `cov` = share of the route's
company-years where the metric is buildable. `min n` = smallest scored year-cell in the test half.

| route | lens | candidate | metric | or | cov | ic train | t train | ic test | t test | Q5−Q1 test | min n | BH | tier |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|:--:|---|
| assetmgr | K | cross★ | `cap_years` | -1 | 0.0 | — | — | — | — | — | — |  | **untested** |
| assetmgr | C | cross | `cycle_pos` | -1 | 0.848 | -0.0947 | -0.78 | -0.0154 | -0.16 | +3.9 | 76 |  | **none** |
| assetmgr | E | cross★ | `growth_share` | -1 | 1.0 | 0.1199 | 0.86 | -0.0775 | -0.72 | -19.5 | 93 |  | **none** |
| assetmgr | P | cross | `gvm` | +1 | 0.844 | -0.0444 | -0.33 | 0.14 | 1.48 | +13.2 | 72 |  | **weak** |
| assetmgr | C | cross★ | `norm_prem` | -1 | 0.848 | 0.0654 | 0.45 | 0.1433 | 1.07 | +2.3 | 76 |  | **none** |
| assetmgr | P | primary★ | `mult_prem` | -1 | 0.869 | 0.0603 | 0.33 | 0.1872 | 1.78 | +14.1 | 75 |  | **weak** |
| bank | K | cross★ | `cap_years` | -1 | 0.0 | — | — | — | — | — | — |  | **untested** |
| bank | C | cross | `cycle_pos` | -1 | 0.975 | -0.0065 | -0.07 | 0.047 | 0.52 | +5.8 | 245 |  | **none** |
| bank | E | cross★ | `growth_share` | -1 | 1.0 | 0.1599 | 2.67 | -0.076 | -1.62 | -8.1 | 251 |  | **none** |
| bank | P | cross★ | `gvm` | +1 | 0.81 | 0.0865 | 0.55 | 0.1683 | 2.72 | +4.3 | 203 | ~ | **weak** |
| bank | C | cross★ | `norm_prem` | -1 | 0.975 | 0.1271 | 1.44 | 0.2279 | 10.23 | +17.3 | 245 | ✓ | **edge** |
| bank | B | primary★ | `rote_hurdle` | -1 | 0.811 | 0.1591 | 3.82 | 0.0403 | 0.59 | -0.2 | 204 |  | **none** |
| bdc | K | cross★ | `cap_years` | -1 | 0.0 | — | — | — | — | — | — |  | **untested** |
| bdc | C | cross | `cycle_pos` | -1 | 0.68 | — | — | — | — | — | — |  | **untested** |
| bdc | E | cross★ | `growth_share` | -1 | 1.0 | — | — | — | — | — | — |  | **untested** |
| bdc | P | cross★ | `gvm` | +1 | 0.649 | — | — | — | — | — | — |  | **untested** |
| bdc | C | cross★ | `norm_prem` | -1 | 0.68 | — | — | — | — | — | — |  | **untested** |
| bdc | B | primary★ | `roe_hurdle` | -1 | 0.67 | — | — | — | — | — | — |  | **untested** |
| biotech_loss | K | cross★ | `cap_years` | -1 | 0.0 | — | — | — | — | — | — |  | **untested** |
| biotech_loss | C | cross | `cycle_pos` | -1 | 0.029 | — | — | — | — | — | — |  | **untested** |
| biotech_loss | E | cross★ | `growth_share` | -1 | 1.0 | — | — | — | — | — | — |  | **untested** |
| biotech_loss | P | cross★ | `gvm` | +1 | 0.0 | — | — | — | — | — | — |  | **untested** |
| biotech_loss | C | cross★ | `norm_prem` | -1 | 0.0 | — | — | — | — | — | — |  | **untested** |
| biotech_loss | F | primary★ | `floor_pct` | +1 | 0.0 | — | — | — | — | — | — |  | **untested** |
| comm | K | cross★ | `cap_years` | -1 | 0.205 | — | — | — | — | — | — |  | **untested** |
| comm | C | cross | `cycle_pos` | -1 | 0.702 | -0.092 | -1.07 | -0.0377 | -0.71 | -0.7 | 62 |  | **none** |
| comm | E | cross★ | `growth_share` | -1 | 1.0 | 0.1072 | 1.17 | -0.0175 | -0.4 | -3.7 | 90 |  | **none** |
| comm | P | cross★ | `gvm` | +1 | 0.975 | 0.0352 | 0.31 | 0.0677 | 1.12 | +10.7 | 88 |  | **none** |
| comm | C | cross★ | `norm_prem` | -1 | 0.702 | 0.0611 | 0.38 | -0.0983 | -1.29 | -2.4 | 62 |  | **none** |
| comm | D | primary★ | `div_hurdle` | -1 | 0.432 | 0.2641 | 5.85 | 0.0066 | 0.28 | +2.6 | 36 |  | **none** |
| consdisc | K | cross★ | `cap_years` | -1 | 0.417 | 0.0794 | 1.6 | 0.0356 | 0.6 | +11.6 | 114 |  | **none** |
| consdisc | C | cross | `cycle_pos` | -1 | 0.824 | -0.0188 | -0.17 | -0.0074 | -0.15 | +6.3 | 236 |  | **none** |
| consdisc | E | cross★ | `growth_share` | -1 | 1.0 | 0.0326 | 0.35 | 0.071 | 1.13 | -6.5 | 295 |  | **none** |
| consdisc | P | cross★ | `gvm` | +1 | 0.988 | 0.123 | 1.56 | 0.0651 | 2.16 | +8.3 | 288 |  | **weak** |
| consdisc | C | cross★ | `norm_prem` | -1 | 0.824 | 0.0331 | 0.21 | 0.0401 | 0.41 | +8.4 | 236 |  | **none** |
| consdisc | G | primary★ | `graham_hurdle` | -1 | 0.648 | 0.0668 | 1.95 | 0.0885 | 1.37 | +6.3 | 191 |  | **weak** |
| developer | K | cross★ | `cap_years` | -1 | 0.17 | — | — | — | — | — | — |  | **untested** |
| developer | C | cross | `cycle_pos` | -1 | 0.71 | — | — | — | — | — | — |  | **untested** |
| developer | E | cross★ | `growth_share` | -1 | 1.0 | — | — | 0.1016 | 1.47 | -18.6 | 26 |  | **untested** |
| developer | P | cross | `gvm` | +1 | 0.775 | — | — | — | — | — | — |  | **untested** |
| developer | C | cross★ | `norm_prem` | -1 | 0.71 | — | — | — | — | — | — |  | **untested** |
| developer | P | primary★ | `mult_prem` | -1 | 0.78 | — | — | — | — | — | — |  | **untested** |
| energy | K | cross★ | `cap_years` | -1 | 0.226 | 0.2145 | 0.55 | 0.0629 | 1.34 | -0.2 | 28 |  | **weak** |
| energy | C | cross | `cycle_pos` | -1 | 0.616 | 0.0302 | 1.32 | 0.0253 | 0.59 | +1.9 | 64 |  | **none** |
| energy | E | cross★ | `growth_share` | -1 | 1.0 | -0.0333 | -0.28 | 0.0225 | 0.59 | -12.0 | 133 |  | **none** |
| energy | P | cross★ | `gvm` | +1 | 0.929 | 0.0392 | 0.28 | -0.0707 | -0.63 | +0.5 | 119 |  | **none** |
| energy | C | primary★ | `norm_prem` | -1 | 0.616 | 0.1223 | 1.39 | 0.0147 | 0.42 | -6.2 | 64 |  | **none** |
| energy | C | primary_ev | `n5_prem` | -1 | 0.941 | 0.0562 | 0.55 | -0.0007 | -0.01 | +4.6 | 125 |  | **none** |
| health | K | cross★ | `cap_years` | -1 | 0.357 | 0.0413 | 0.31 | -0.0414 | -0.34 | -27.9 | 61 |  | **none** |
| health | C | cross | `cycle_pos` | -1 | 0.622 | -0.0117 | -0.21 | 0.0234 | 0.31 | +6.6 | 131 |  | **none** |
| health | E | cross★ | `growth_share` | -1 | 1.0 | 0.0374 | 0.21 | 0.0115 | 0.31 | -14.6 | 216 |  | **none** |
| health | P | cross | `gvm` | +1 | 0.908 | 0.0839 | 1.25 | 0.0305 | 0.46 | +7.6 | 197 |  | **none** |
| health | C | cross★ | `norm_prem` | -1 | 0.622 | 0.0957 | 0.92 | 0.0909 | 1.32 | +10.8 | 131 |  | **weak** |
| health | P | primary★ | `mult_prem` | -1 | 0.915 | 0.0768 | 0.67 | 0.075 | 1.33 | +13.8 | 199 |  | **weak** |
| industrial | C | cross | `cycle_pos` | -1 | 0.773 | -0.1466 | -2.12 | -0.0041 | -0.39 | -3.5 | 327 |  | **none** |
| industrial | E | cross★ | `growth_share` | -1 | 1.0 | 0.1177 | 0.96 | 0.0002 | 0.0 | -12.3 | 446 |  | **none** |
| industrial | P | cross★ | `gvm` | +1 | 0.934 | 0.0564 | 1.14 | 0.0287 | 1.49 | +7.5 | 403 |  | **weak** |
| industrial | C | cross★ | `norm_prem` | -1 | 0.773 | 0.0065 | 0.08 | -0.0268 | -0.49 | -6.3 | 327 |  | **none** |
| industrial | K | primary★ | `cap_years` | -1 | 0.367 | -0.0171 | -0.23 | -0.0517 | -1.44 | +6.7 | 152 |  | **none** |
| insurer | K | cross★ | `cap_years` | -1 | 0.0 | — | — | — | — | — | — |  | **untested** |
| insurer | C | cross | `cycle_pos` | -1 | 0.87 | -0.045 | -1.33 | 0.0503 | 1.1 | +0.1 | 78 |  | **none** |
| insurer | E | cross★ | `growth_share` | -1 | 1.0 | 0.0155 | 0.17 | 0.0156 | 0.17 | -13.8 | 93 |  | **none** |
| insurer | P | cross | `gvm` | +1 | 0.902 | -0.0179 | -0.4 | 0.139 | 6.9 | +22.6 | 80 | ~ | **weak** |
| insurer | C | cross★ | `norm_prem` | -1 | 0.87 | -0.0068 | -0.05 | 0.1161 | 1.38 | +5.2 | 78 |  | **weak** |
| insurer | P | primary★ | `mult_prem` | -1 | 0.905 | 0.0129 | 0.12 | 0.2263 | 3.33 | +24.6 | 80 | ~ | **weak** |
| it | C | cross | `cycle_pos` | -1 | 0.55 | -0.0106 | -0.15 | 0.0003 | 0.0 | +28.5 | 230 |  | **none** |
| it | E | cross★ | `growth_share` | -1 | 1.0 | 0.0496 | 0.39 | 0.0171 | 0.31 | — | 448 |  | **none** |
| it | P | cross★ | `gvm` | +1 | 0.973 | -0.0213 | -0.42 | 0.0274 | 0.53 | +1.9 | 430 |  | **none** |
| it | C | cross★ | `norm_prem` | -1 | 0.55 | 0.0512 | 0.45 | 0.0644 | 1.65 | +10.7 | 230 |  | **weak** |
| it | K | primary★ | `cap_years` | -1 | 0.26 | -0.0195 | -0.25 | 0.05 | 0.52 | -20.0 | 106 |  | **none** |
| lender | K | cross★ | `cap_years` | -1 | 0.0 | — | — | — | — | — | — |  | **untested** |
| lender | C | cross | `cycle_pos` | -1 | 0.814 | -0.0857 | -1.22 | -0.0214 | -0.36 | -3.1 | 44 |  | **none** |
| lender | E | cross★ | `growth_share` | -1 | 1.0 | 0.0384 | 0.5 | -0.0327 | -0.38 | -17.8 | 56 |  | **none** |
| lender | P | cross★ | `gvm` | +1 | 0.747 | 0.0746 | 0.87 | 0.0631 | 0.98 | +12.4 | 40 |  | **none** |
| lender | C | cross★ | `norm_prem` | -1 | 0.821 | 0.0891 | 0.53 | 0.0908 | 1.31 | +14.6 | 44 |  | **weak** |
| lender | G | primary★ | `graham_hurdle` | -1 | 0.668 | 0.1241 | 0.93 | 0.0943 | 1.33 | +21.6 | 35 |  | **weak** |
| materials | K | cross★ | `cap_years` | -1 | 0.212 | -0.1718 | -1.28 | 0.0706 | 0.57 | +12.8 | 40 |  | **none** |
| materials | C | cross | `cycle_pos` | -1 | 0.646 | 0.2066 | 3.28 | 0.0175 | 0.24 | +4.6 | 141 |  | **none** |
| materials | E | cross★ | `growth_share` | -1 | 1.0 | -0.0815 | -0.84 | -0.0368 | -0.42 | -16.7 | 222 |  | **none** |
| materials | P | cross★ | `gvm` | +1 | 0.798 | -0.1403 | -1.49 | 0.0703 | 0.82 | +12.0 | 173 |  | **none** |
| materials | C | primary★ | `norm_prem` | -1 | 0.646 | 0.0925 | 0.54 | -0.0924 | -1.07 | -12.2 | 141 |  | **none** |
| materials | C | primary_ev | `n5_prem` | -1 | 0.792 | 0.133 | 1.18 | 0.0004 | 0.01 | -1.2 | 174 |  | **none** |
| reit | K | cross★ | `cap_years` | -1 | 0.0 | — | — | — | — | — | — |  | **untested** |
| reit | C | cross | `cycle_pos` | -1 | 0.865 | -0.1721 | -1.62 | 0.0303 | 0.42 | +1.6 | 116 |  | **none** |
| reit | E | cross★ | `growth_share` | -1 | 0.993 | 0.142 | 1.31 | 0.0262 | 1.72 | -1.5 | 136 |  | **weak** |
| reit | P | cross★ | `gvm` | +1 | 0.967 | 0.0485 | 2.39 | 0.0267 | 0.32 | +2.8 | 131 |  | **none** |
| reit | C | cross★ | `norm_prem` | -1 | 0.865 | -0.0624 | -0.32 | 0.1057 | 1.8 | +5.7 | 116 |  | **weak** |
| reit | B | primary★ | `roe_hurdle` | -1 | 0.971 | 0.1652 | 1.29 | 0.0173 | 0.55 | -2.8 | 133 |  | **none** |
| spac | K | cross★ | `cap_years` | -1 | 0.0 | — | — | — | — | — | — |  | **untested** |
| spac | C | cross | `cycle_pos` | -1 | 0.04 | — | — | — | — | — | — |  | **untested** |
| spac | E | cross★ | `growth_share` | -1 | 1.0 | — | — | — | — | — | — |  | **untested** |
| spac | P | cross★ | `gvm` | +1 | 0.0 | — | — | — | — | — | — |  | **untested** |
| spac | C | cross★ | `norm_prem` | -1 | 0.04 | — | — | — | — | — | — |  | **untested** |
| spac | F | primary★ | `floor_pct` | +1 | 0.0 | — | — | — | — | — | — |  | **untested** |
| staples | K | cross★ | `cap_years` | -1 | 0.479 | 0.1835 | 2.05 | -0.0285 | -0.43 | +0.4 | 47 |  | **none** |
| staples | C | cross | `cycle_pos` | -1 | 0.881 | -0.0101 | -0.38 | 0.1053 | 1.97 | +12.3 | 99 |  | **weak** |
| staples | E | cross★ | `growth_share` | -1 | 1.0 | 0.1112 | 0.89 | 0.0136 | 0.18 | -2.2 | 113 |  | **none** |
| staples | P | cross★ | `gvm` | +1 | 0.983 | 0.1043 | 1.55 | 0.1423 | 2.52 | +21.9 | 109 |  | **weak** |
| staples | C | cross★ | `norm_prem` | -1 | 0.881 | 0.1649 | 2.39 | 0.0519 | 1.1 | -8.6 | 99 |  | **none** |
| staples | D | primary★ | `div_hurdle` | -1 | 0.543 | 0.1105 | 1.21 | 0.0398 | 0.54 | +4.7 | 59 |  | **none** |
| utility | K | cross★ | `cap_years` | -1 | 0.116 | — | — | — | — | — | — |  | **untested** |
| utility | C | cross | `cycle_pos` | -1 | 0.896 | -0.006 | -0.09 | 0.1136 | 4.33 | +7.5 | 76 | ~ | **weak** |
| utility | E | cross★ | `growth_share` | -1 | 1.0 | 0.0193 | 0.15 | 0.088 | 2.32 | -2.4 | 84 |  | **weak** |
| utility | P | cross★ | `gvm` | +1 | 0.98 | -0.0176 | -0.17 | 0.1941 | 2.61 | +20.2 | 81 | ~ | **weak** |
| utility | C | cross★ | `norm_prem` | -1 | 0.896 | 0.0393 | 0.31 | 0.2347 | 16.27 | +19.2 | 76 | ✓ | **edge** |
| utility | D | primary★ | `div_hurdle` | -1 | 0.826 | 0.1033 | 1.86 | 0.0516 | 0.84 | -0.8 | 68 |  | **none** |

★ = the cell that decides `lens_tier[route][lens]`. BH: ✓ = passes the gate's BH at q0.10; ~ = passes only under the normal-reference sensitivity (not the gate). `untested` rows show the coverage that was measured before the year-count minimum failed.


---

*Files: `split_validate_v2.py` (`--dry` prints the frozen grid, `--fresh` ignores checkpoints) ·
`split_results_v2.json` · `split_ckpt_v2.json` · `split_validate_v2.log`. v1's fair-value run is
untouched in `split_results.json` / `SPLIT_VALIDATION.md`.*
