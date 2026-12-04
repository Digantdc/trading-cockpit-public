# Chronological-split validation of the ◇ Models routes

Run 2026-09-02 · `valuation-models/split_validate.py` → `split_results.json` · 62 pre-registered
cells, 56 scored, runtime **2.0 s** · US company-years fy2017-2024 (22,282 rows, 3,183 symbols).

---

## Verdict

**One route survives its own gate.** Of the seven routes that carried `edge` heat off the August
full-sample study, **only banks keep it** — and it keeps it on the pair (P/TBV + 7y-normalised P/E,
test IC 0.169, t 8.9, +8.4pp/yr, BH pass), not on P/TBV alone, which collapses from t 2.59 in the
train half to **t 0.73** in the test half. Insurers, utilities, staples and consumer discretionary
demote to `weak`; **lenders and REITs demote to `none`** — Graham on lender EPS goes 0.162 → 0.057
and the REIT residual-income model goes 0.088 → **0.0001**, which is not a weakened edge, it is the
absence of one. Energy, health and industrials fall from `weak` to `none`.

On the shipping face that moves 3,684 rows into `no_edge` (3,346 → 7,030 of 10,619) and roughly
halves the `cheap` and `rich` populations. That is the intended behaviour of a gate: the August
numbers were computed on the same eight years that chose the metric, and six of them do not
reproduce out of sample.

**Consensus does not beat the best single model — it loses 13 routes to 2.** The two "wins"
(asset managers, REITs) are both statistically indistinguishable from zero (t 1.23, t 0.80). Where a
route really has an edge, averaging the ranks of every applicable model *dilutes* it: banks' best
single model measures IC 0.229 / +16.2pp against the consensus's 0.208 / +9.7pp, and utilities'
0.326 / +30.5pp against 0.288 / +27.8pp. The ◇ Models `Cons ↑` column should be read as what it is —
a dispersion and agreement read-out — and never as the route's ranking signal.

**Three findings the pre-registration says to investigate rather than act on:**

1. **Utilities' *secondary* is its best model by a distance.** 5y-normalised EV/EBITDA posts test
   IC 0.326, t 9.17, **+30.5pp/yr** — the strongest cell in the entire grid — while the shipping
   primary (dividend yield) manages 0.141 at t 1.60. Banks are the mirror image: the *secondary*
   (normalised P/E, 0.229) carries the pair while the primary (P/TBV) contributes nothing in the
   test half. **Neither ordering has been changed in the engine.** Swapping a primary for a
   secondary after reading the test half is precisely the overfit this exercise exists to prevent;
   it needs its own pre-registration, or Route B's forward evidence.
2. **◆ Capital's `Exit ×` earns heat in IT** — implied exit multiple, test IC 0.089, t 6.62, BH pass,
   with every test year positive (0.060 / 0.124 / 0.082 / 0.089). The Q5−Q1 is only **+1.8pp/yr**,
   so this is a consistent-but-tiny ordering effect, not a tradeable spread. Per
   CAPITAL_IMPROVEMENTS_SPEC §1.2 the column keeps its percentile heat *in IT*; it fails everywhere
   else (materials t 0.65, industrials t −0.23, consumer discretionary t 0.45).
3. **`Hurdle` goes significantly NEGATIVE in industrials** (test IC −0.091, t −2.46): over
   fy2021-24, industrial names whose price demanded *more* growth than they had been delivering
   outperformed. Flagged `investigate`, not sign-flipped — the pre-registration is explicit about
   this, and the honest reading is a regime fact (2021-24 rewarded priced-in growth) rather than a
   discovered short signal.

4. **Asset managers ship a secondary the engine cannot build.** `ROUTES["assetmgr"]` names
   `dcf_fv` as its secondary, but `fetch_valuation` masks the DCF on the whole Financials sector —
   3 of 323 asset-manager rows on the live tape carry an `fv_dcf_fv` at all. The cell is `untested`
   here by construction, and the route's declared second read is dead on the face. Either drop it
   or replace it with something buildable (P/B and P/CFO both compute on ~100% of the route).

**Read the t-stat with the sample size in front of you.** Each half holds four yearly ICs, so a
test-half t has three degrees of freedom. That cuts both ways: it makes BH-FDR very hard to clear
(only six of 56 cells pass at q = 0.10), and it lets a tiny but metronomic IC print a large t —
`lender / ptbv` reads t 3.68 on IC 0.051 with a **negative** Q5−Q1 of −1.9pp. t ≥ 2 alone is not a
reason to trade a cell; t ≥ 2 with a positive spread and a plausible mechanism is.

### Route tiers, before → after

| Route | Ships (primary chain) | Aug full-sample t | Aug tier | Test-half IC / t / Q5−Q1 | **New tier** |
|---|---|---:|---|---|---|
| bank | `ptbv`+`pe_n7` (pair) | 3.41 | edge | 0.169 / 8.92 / +8.4 | **edge** (kept) |
| insurer | `cca_cfo` | 3.28 | edge | 0.136 / 2.27 / +7.6 | **weak** ↓ |
| lender | `graham` | 2.27 | edge | 0.057 / 0.64 / +4.8 | **none** ↓↓ |
| reit | `rim` | 2.37 | edge | 0.000 / 0.00 / −2.0 | **none** ↓↓ |
| utility | `ddm` | 3.29 | edge | 0.141 / 1.60 / −0.8 | **weak** ↓ |
| staples | `cca_gp` | 3.70 | edge | 0.128 / 1.68 / +13.2 | **weak** ↓ |
| consdisc | `dcf_fv` | 2.32 | edge | 0.085 / 2.25 / +7.2 | **weak** ↓ |
| energy | `cca_cfo` | 1.66 | weak | 0.012 / 0.15 / +16.7 | **none** ↓ |
| health | `cca_gp` | 1.30 | weak | 0.049 / 1.28 / −1.2 | **none** ↓ |
| industrial | `dcf_fv` | 1.61 | weak | −0.085 / −1.22 / −6.7 | **none** ↓ |
| comm | `dcf_fv` | 1.95 | weak | 0.171 / 2.70 / +18.0 | **weak** (kept) |
| assetmgr | `cca_pe` | 1.11 | none | 0.096 / 0.72 / −11.2 | **none** |
| it | `dcf_fv` | 0.90 | none | 0.025 / 0.45 / −15.3 | **none** |
| materials | `dcf_fv` | 0.71 | none | −0.063 / −0.97 / −6.4 | **none** |
| biotech_loss | (flag only) | 1.09 | none | consensus −0.087 / −0.83 | **none** |
| developer | `cca_ebitda` | — | none | 0.180 / 2.18 / −13.4 ⚠ | **untested** |
| bdc | `pnav` | — | none | — | **untested** |

`untested` means the route's year-cells never reach the 25-name minimum often enough to produce the
pre-registered 6-of-8 yearly ICs — BDCs run 7-18 names a year and developers 20-29, so four of
developers' eight years are unscoreable. Both render plain, exactly as `none` does.

### Does the consensus beat the best single model?

| Route | Consensus IC / t / Q5−Q1 | Best single IC / t / Q5−Q1 | Winner |
|---|---|---|---|
| bank | 0.208 / 12.33 / +9.7 | `pe_n7` 0.229 / 7.87 / +16.2 | single |
| utility | 0.288 / 8.46 / +27.8 | `cca_ebitda_n5` 0.326 / 9.17 / +30.5 | single |
| staples | 0.095 / 1.21 / +8.9 | pair `ddm+cca_gp` 0.191 / 1.91 / +18.1 | single |
| energy | 0.034 / 0.38 / +2.4 | `ddm` 0.187 / 1.68 / +9.4 | single |
| comm | 0.023 / 0.32 / +2.0 | `dcf_fv` 0.171 / 2.70 / +18.0 | single |
| insurer | 0.082 / 0.89 / +1.3 | `cca_cfo` 0.136 / 2.27 / +7.6 | single |
| health | 0.018 / 0.72 / −14.4 | `cca_sales` 0.082 / 3.86 / +7.8 | single |
| consdisc | 0.077 / 0.71 / +3.1 | `graham` 0.100 / 1.40 / +9.2 | single |
| it | 0.061 / 1.13 / −14.2 | `cca_sales` 0.074 / 1.96 / +7.8 | single |
| lender | 0.038 / 0.74 / −0.7 | `graham` 0.057 / 0.64 / +4.8 | single |
| industrial | 0.035 / 0.36 / −6.0 | `cca_gp` 0.058 / 0.94 / −1.6 | single |
| materials | −0.044 / −0.39 / −28.0 | `cca_ebitda_n5` −0.021 / −0.17 / −24.7 | single |
| developer ⚠ | 0.083 / 1.68 / +6.3 | `cca_ebitda` 0.180 / 2.18 / −13.4 | single |
| assetmgr | 0.130 / 1.23 / +2.6 | `cca_pe` 0.096 / 0.72 / −11.2 | consensus (n.s.) |
| reit | 0.033 / 0.80 / −2.3 | `rim` 0.000 / 0.00 / −2.0 | consensus (n.s.) |

**13 – 2 against triangulation**, and both wins are inside noise. Professional practice triangulates
to build a *range*; this measures whether it also builds a *ranking*, and on this tape it does not.

---

## Method (as pre-registered, CAPITAL_IMPROVEMENTS_SPEC.md §1.1)

- **Scoring date** 30 June of fy+1 (six-month filing lag). **Forward return** 12m total return to
  30 June of fy+2 with the following year's declared dividend added back. Forward returns winsorised
  at the 0.5 / 99.5 percentiles so one meme year cannot own an IC.
- **Statistic** within-(route, fiscal-year) Spearman rank IC; the t of the **yearly** ICs is the
  date-clustered t, because non-overlapping annual windows are clustered by construction rather than
  by correction. Q5−Q1 is the same fact in points a year.
- **Split** TRAIN fy2017-2020, TEST fy2021-2024. Both halves reported; **only the test half decides.**
- **Grid frozen before scoring** — 62 cells written to `split_results.json` before the first IC ran
  (`--dry` reproduces the grid alone). Per route: the primary model, the secondary model, the pair
  where §4 recommends one (banks, utilities, staples, energy), a consensus candidate, and — on the
  five routes where the forward DCF is primary — ◆ Capital's two reverse-DCF read-outs.
- **Consensus** = the mean of the within-(route, year) percentile ranks of every applicable model's
  upside, minimum three models on a row. Within one route-year the percentile rank of a
  peer-multiple upside *is* the percentile rank of its driver yield (the peer multiple is a constant
  inside the group), so ranking the panel metric and ranking the engine's `up_*` are the same
  operation. EV-based models are masked on financial routes exactly as the engine masks them.
- **Multiplicity** Benjamini-Hochberg at q = 0.10 across all 56 scored cells, on p-values from
  Student's t with n−1 = 3 d.f. (the correct small-sample reference). `p_test_normal` /
  `bh_pass_normal` in the JSON report the same test under a normal reference — 15 cells pass there
  instead of 6. It is reported as a sensitivity and is **not** the gate.
- **Minimums** 25 names in a year-cell (verbatim from the August `score.py`); ≥ 6 of 8 yearly ICs and
  ≥ 3 of 4 in the test half, else the cell is `untested`. Cells whose thinnest scored test year is
  under 30 names are marked ⚠ and never headlined — only `developer` (26) is affected.
- **Tier** `edge` = test t ≥ 2 **and** BH pass · `weak` = t ≥ 1.3 · `none` otherwise ·
  `investigate` = t ≤ −2 (never a sign flip) · `untested` = below the minimums.

### Routing

`split_validate.py` **imports** `IND_ROUTE` / `SEC_ROUTE` / `BIOTECH_IND` from
`pipeline/engine_valuation_models.py` and replays the engine's masking sequence (industry → GICS
fallback → REIT override → SPAC shell test → loss-making biopharma), so a company-year is routed
here exactly as the live face routes the company today.

### The DCF was rebuilt, not proxied

`dcf_fv` is not in the August panel, so ◆ Capital's own engine was run historically: `forward_ev`,
`_fade_path`, `terminal_value`, `terminal_g`, `terminal_roic` and `implied_g0` are **imported** from
`pipeline/fetch_valuation.py` — the same objects the shipping reverse solve inverts. Per company-year:
revenue / FCF / EBITDA / debt from `tv_hist.pkl`'s `_fy_h` arrays; EV = market cap + debt; g₀ =
trailing 5y revenue CAGR clipped to [−5%, +25%]; 7-year explicit path; terminal bar 4%.
`dcf_up` is then **masked on every financial and Real-Estate route**, because `fetch_valuation`'s
`dcf_ok` is keyed off MASK_SECTORS and the live face populates `fv_dcf_fv` on 3 of 323 asset
managers and 0 of 222 insurers — scoring a DCF the face cannot render would be measuring a
column that does not exist. Coverage is 49.5% of all company-years, 64.5% of the 17,078
unmasked ones. The same machinery
produced `capital_hurdle` (required CAGR − trailing growth, 75.9% coverage) and `capital_exit_x`
(the implied exit multiple, 67.5%), each oriented so *lower is better* by negation.

## Biases and proxies — every one of them is ordinal-safe or stated

1. **Survivorship.** The panel is today's 3,939 US listings walked backwards; delisted and acquired
   names are absent. This trims both tails and inflates the level of every forward return. It does
   not obviously bias the *ordering* within a route-year, and every statistic here is ordinal.
2. **EBIT is proxied.** TradingView serves no operating-income history array. EBIT = net income
   grossed up at the 21% statutory rate — note the algebra collapses: NOPAT = EBIT × (1−t) is then
   exactly net income, so the real assumption is "NOPAT = net income", which ignores the interest
   add-back and understates the terminal margin on levered names. **Sensitivity check:** rebuilding
   the whole DCF with EBIT = historical EBITDA × the live sector-median EBIT/EBITDA ratio gives
   upsides that rank at Spearman **ρ = 0.758** against the shipped proxy. That is a real
   disagreement, so `dcf_fv`'s cells should be read as ±, and its failure in industrials
   (t −1.22) and materials (t −0.97) is not attributable to a proxy that correlates 0.76 with its
   alternative — but its narrow *pass* in consumer discretionary (t 2.25) is fragile.
3. **Constant beta.** Each name carries its current 5-year beta in every historical year, recovered
   from the study panel's `coe`. The audit measured rank stability under beta noise at Spearman
   0.979-0.998, and this is a rank test.
4. **WACC is a cost of equity.** rf (the US 10Y at the 30 June scoring date) + β × 5% ERP, with no
   debt weighting and no cost-of-debt term — the live engine weights them. rf is common to every
   name in a year, so within-year ordering moves only through β.
5. **EV does not net cash.** EV = market cap + total debt, as the August study built it. Every
   EV-denominated multiple is therefore understated on cash-rich names, uniformly within a year.
6. **The 10Y history is a small hard-coded dict** of approximate 30-June yields (2.85 / 2.00 / 0.66 /
   1.45 / 2.98 / 3.81 / 4.36 / 4.25%), not a pulled series.
7. **`ncav` could not be tested at all.** NCAV needs current assets and total liabilities per fiscal
   year; TradingView serves no history array for either, and the SEC frames pull covers only equity,
   goodwill and intangibles. **The biotech_loss route's below-net-cash flag is therefore unvalidated
   by this run** — it is neither confirmed nor refuted. The route's consensus candidate *was* scored
   and reads IC −0.087, t −0.83: still nothing ranks loss-making biotech.
8. **The cyclical overlay is not in the grid.** The engine swaps `dcf_fv` → `cca_ebitda_n5` on
   rows flagged `rev_vol_hi`; that is a row-level override and would have needed its own
   pre-registered cells.
9. **US only, and route-level only.** The face ships 20 markets; nothing here says anything about
   the other 19. Peer pools in the live engine are route × market; here they are route × year within
   one market.
10. **Four ICs per half.** The single largest limitation. See the verdict's last paragraph.

## Where this leaves Route B

Route A (this run) was always the provisional test. `valuation_history.parquet` snapshots all 18
metrics daily; the prospective, non-overlapping-cohort read-out (monthly cohorts, 3m/6m/12m,
Newey-West by cohort) starts reporting ~2026-11-22 and finishes 2027-09. Route A never overrules
Route B. Where the two disagree, the forward test wins.

## Files

| File | What it is |
|---|---|
| `valuation-models/split_validate.py` | the harness — `--dry` prints the frozen grid, `--fresh` ignores checkpoints |
| `valuation-models/split_results.json` | grid, split, per-cell ICs by year, cell sizes by year, BH flags, tiers |
| `valuation-models/split_ckpt.json` | per-route checkpoints so a rerun resumes |
| `valuation-models/split_validate.log` | run log with the full printed table |
| `pipeline/engine_valuation_models.py` | `load_split()` reads the results file; route + model `evidence` now come from the test half, `evidence_aug` keeps the August numbers |

---

## Full grid — all 62 cells

⚠ marks a cell whose thinnest scored test year holds fewer than 30 names. BH column: ✓ passes
Benjamini-Hochberg at q = 0.10 over the 56 scored cells, · fails, blank = not scored.

| Route | Candidate | Model | Cov | n c-y | IC full | t full | IC train | t train | **IC test** | **t test** | Q5−Q1 test | BH | Tier |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|:-:|---|
| bank | primary | `ptbv` | 0.811 | 1596 | 0.1008 | 2.15 | 0.1478 | 2.59 | **0.0539** | **0.73** | 0.2 | · | none |
| bank | secondary | `pe_n7` | 0.962 | 1892 | 0.1741 | 3.3 | 0.1194 | 1.18 | **0.2288** | **7.87** | 16.2 | ✓ | edge |
| bank | pair | `ptbv+pe_n7` | 0.784 | 1543 | 0.1952 | 5.21 | 0.2212 | 2.92 | **0.1692** | **8.92** | 8.4 | ✓ | edge |
| bank | consensus | `consensus` | 0.996 | 1959 | 0.1779 | 4.33 | 0.1479 | 1.77 | **0.208** | **12.33** | 9.7 | ✓ | edge |
| bdc | primary | `pnav` | 0.67 | 65 | — | — | — | — | **—** | **—** | — |  | untested |
| bdc | consensus | `consensus` | 0.897 | 87 | — | — | — | — | **—** | **—** | — |  | untested |
| insurer | primary | `cca_cfo` | 1.0 | 717 | 0.0908 | 1.71 | 0.046 | 0.51 | **0.1356** | **2.27** | 7.6 | · | weak |
| insurer | secondary | `ptbv` | 0.83 | 595 | 0.0297 | 0.55 | 0.0887 | 1.39 | **-0.0293** | **-0.35** | -10.2 | · | none |
| insurer | consensus | `consensus` | 0.992 | 711 | 0.0273 | 0.34 | -0.0277 | -0.19 | **0.0824** | **0.89** | 1.3 | · | none |
| assetmgr | primary | `cca_pe` | 0.999 | 703 | 0.0947 | 1.07 | 0.0933 | 0.68 | **0.0962** | **0.72** | -11.2 | · | none |
| assetmgr | secondary | `dcf_fv` | 0.0 | 0 | — | — | — | — | **—** | **—** | — |  | untested |
| assetmgr | consensus | `consensus` | 0.984 | 693 | 0.1044 | 1.21 | 0.0792 | 0.52 | **0.1297** | **1.23** | 2.6 | · | none |
| lender | primary | `graham` | 0.831 | 348 | 0.1098 | 1.31 | 0.1623 | 1.08 | **0.0574** | **0.64** | 4.8 | · | none |
| lender | secondary | `ptbv` | 0.747 | 313 | 0.0587 | 0.61 | 0.0665 | 0.32 | **0.051** | **3.68** | -1.9 | · | weak |
| lender | consensus | `consensus` | 0.981 | 411 | 0.0658 | 0.79 | 0.0937 | 0.55 | **0.038** | **0.74** | -0.7 | · | none |
| reit | primary | `rim` | 0.935 | 1005 | 0.0439 | 0.74 | 0.0876 | 0.81 | **0.0001** | **0.0** | -2.0 | · | none |
| reit | secondary | `ddm` | 0.977 | 1050 | 0.0133 | 0.16 | 0.036 | 0.21 | **-0.0095** | **-0.21** | -1.7 | · | none |
| reit | consensus | `consensus` | 0.999 | 1074 | 0.042 | 0.51 | 0.0508 | 0.3 | **0.0333** | **0.8** | -2.3 | · | none |
| developer | primary | `cca_ebitda` ⚠ | 1.0 | 200 | 0.2361 | 2.78 | — | — | **0.1804** | **2.18** | -13.4 |  | untested |
| developer | consensus | `consensus` ⚠ | 1.0 | 200 | 0.1621 | 1.85 | — | — | **0.0831** | **1.68** | 6.3 |  | untested |
| utility | primary | `ddm` | 0.896 | 596 | 0.1799 | 3.52 | 0.2192 | 3.75 | **0.1407** | **1.6** | -0.8 | · | weak |
| utility | secondary | `cca_ebitda_n5` | 0.994 | 661 | 0.1856 | 2.32 | 0.0455 | 0.37 | **0.3257** | **9.17** | 30.5 | ✓ | edge |
| utility | pair | `ddm+cca_ebitda_n5` | 0.896 | 596 | 0.2093 | 3.29 | 0.1594 | 1.4 | **0.2592** | **4.0** | 15.6 | · | weak |
| utility | consensus | `consensus` | 1.0 | 665 | 0.1778 | 2.13 | 0.0676 | 0.44 | **0.288** | **8.46** | 27.8 | ✓ | edge |
| staples | primary | `cca_gp` | 1.0 | 867 | 0.133 | 2.34 | 0.1385 | 1.43 | **0.1276** | **1.68** | 13.2 | · | weak |
| staples | secondary | `ddm` | 0.667 | 578 | 0.1289 | 2.91 | 0.1016 | 1.51 | **0.1562** | **2.42** | 5.6 | · | weak |
| staples | pair | `ddm+cca_gp` | 0.667 | 578 | 0.1828 | 3.7 | 0.1746 | 4.81 | **0.191** | **1.91** | 18.1 | · | weak |
| staples | consensus | `consensus` | 1.0 | 867 | 0.1211 | 1.78 | 0.1475 | 1.2 | **0.0946** | **1.21** | 8.9 | · | none |
| energy | primary | `cca_cfo` | 0.999 | 1038 | 0.0918 | 1.29 | 0.172 | 1.47 | **0.0116** | **0.15** | 16.7 | · | none |
| energy | secondary | `ddm` | 0.651 | 676 | 0.1759 | 1.61 | 0.1653 | 0.79 | **0.1866** | **1.68** | 9.4 | · | weak |
| energy | pair | `ddm+cca_cfo` | 0.651 | 676 | 0.1738 | 1.66 | 0.182 | 0.93 | **0.1655** | **1.46** | 13.8 | · | weak |
| energy | consensus | `consensus` | 1.0 | 1039 | 0.0647 | 1.03 | 0.0955 | 0.98 | **0.034** | **0.38** | 2.4 | · | none |
| health | primary | `cca_gp` | 0.945 | 1543 | 0.0668 | 1.31 | 0.085 | 0.83 | **0.0486** | **1.28** | -1.2 | · | none |
| health | secondary | `cca_sales` | 1.0 | 1633 | 0.0767 | 1.86 | 0.0717 | 0.83 | **0.0817** | **3.86** | 7.8 | · | weak |
| health | consensus | `consensus` | 1.0 | 1633 | 0.0378 | 0.49 | 0.0581 | 0.35 | **0.0175** | **0.72** | -14.4 | · | none |
| biotech_loss | consensus | `consensus` | 1.0 | 1508 | 0.0155 | 0.24 | 0.1182 | 2.9 | **-0.0873** | **-0.83** | -69.1 | · | none |
| biotech_loss | flag | `ncav` | — | — | — | — | — | — | **—** | **—** | — |  | untested |
| industrial | primary | `dcf_fv` | 0.733 | 2500 | 0.0098 | 0.18 | 0.1048 | 1.92 | **-0.0851** | **-1.22** | -6.7 | · | none |
| industrial | secondary | `cca_gp` | 0.999 | 3406 | 0.0736 | 1.61 | 0.0889 | 1.18 | **0.0583** | **0.94** | -1.6 | · | none |
| industrial | consensus | `consensus` | 1.0 | 3410 | 0.0713 | 1.0 | 0.1076 | 0.93 | **0.035** | **0.36** | -6.0 | · | none |
| industrial | capital | `capital_hurdle` | 0.826 | 2816 | -0.0035 | -0.07 | 0.0845 | 1.16 | **-0.0914** | **-2.46** | -14.6 | · | investigate |
| industrial | capital | `capital_exit_x` | 0.864 | 2945 | 0.0373 | 0.69 | 0.0948 | 1.55 | **-0.0202** | **-0.23** | -1.9 | · | none |
| consdisc | primary | `dcf_fv` | 0.736 | 1672 | 0.0874 | 1.81 | 0.0895 | 0.92 | **0.0853** | **2.25** | 7.2 | · | weak |
| consdisc | secondary | `graham` | 0.783 | 1780 | 0.1018 | 2.3 | 0.1041 | 1.62 | **0.0996** | **1.4** | 9.2 | · | weak |
| consdisc | consensus | `consensus` | 1.0 | 2273 | 0.0741 | 0.83 | 0.0715 | 0.45 | **0.0767** | **0.71** | 3.1 | · | none |
| consdisc | capital | `capital_hurdle` | 0.845 | 1920 | 0.0812 | 1.44 | 0.0688 | 0.62 | **0.0937** | **1.83** | 13.4 | · | weak |
| consdisc | capital | `capital_exit_x` | 0.88 | 2001 | 0.0391 | 0.65 | 0.0406 | 0.41 | **0.0375** | **0.45** | 4.1 | · | none |
| comm | primary | `dcf_fv` | 0.643 | 455 | 0.1392 | 2.27 | 0.1072 | 0.95 | **0.1712** | **2.7** | 18.0 | · | weak |
| comm | secondary | `ddm` | 0.516 | 365 | 0.1048 | 1.34 | 0.2045 | 1.85 | **0.0051** | **0.05** | 8.5 | · | none |
| comm | consensus | `consensus` | 1.0 | 708 | 0.0184 | 0.27 | 0.0139 | 0.11 | **0.0228** | **0.32** | 2.0 | · | none |
| comm | capital | `capital_hurdle` | 0.815 | 577 | 0.1162 | 1.97 | 0.0876 | 0.75 | **0.1449** | **3.24** | 15.3 | · | weak |
| comm | capital | `capital_exit_x` | 0.894 | 633 | -0.0107 | -0.22 | -0.033 | -0.41 | **0.0116** | **0.19** | 12.4 | · | none |
| it | primary | `dcf_fv` | 0.687 | 2225 | 0.0253 | 0.45 | 0.0254 | 0.24 | **0.0251** | **0.45** | -15.3 | · | none |
| it | secondary | `cca_sales` | 1.0 | 3241 | 0.0645 | 0.92 | 0.055 | 0.38 | **0.074** | **1.96** | 7.8 | · | weak |
| it | consensus | `consensus` | 1.0 | 3241 | 0.0701 | 0.92 | 0.0791 | 0.51 | **0.0611** | **1.13** | -14.2 | · | none |
| it | capital | `capital_hurdle` | 0.712 | 2306 | 0.0294 | 0.59 | 0.0347 | 0.35 | **0.0241** | **0.57** | -12.4 | · | none |
| it | capital | `capital_exit_x` | 0.711 | 2304 | 0.0813 | 1.65 | 0.0739 | 0.7 | **0.0887** | **6.62** | 1.8 | ✓ | edge |
| materials | primary | `dcf_fv` | 0.622 | 1078 | -0.0278 | -0.62 | 0.0068 | 0.1 | **-0.0625** | **-0.97** | -6.4 | · | none |
| materials | secondary | `cca_ebitda_n5` | 0.983 | 1705 | 0.0412 | 0.54 | 0.1033 | 1.05 | **-0.021** | **-0.17** | -24.7 | · | none |
| materials | consensus | `consensus` | 1.0 | 1734 | -0.0203 | -0.26 | 0.003 | 0.02 | **-0.0436** | **-0.39** | -28.0 | · | none |
| materials | capital | `capital_hurdle` | 0.7 | 1213 | -0.0108 | -0.32 | 0.0028 | 0.07 | **-0.0244** | **-0.41** | -5.5 | · | none |
| materials | capital | `capital_exit_x` | 0.765 | 1326 | -0.0283 | -0.47 | -0.0781 | -0.66 | **0.0215** | **0.65** | -3.1 | · | none |
