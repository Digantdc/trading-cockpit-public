# DATA_CONSISTENCY_FINDINGS — Phase 1 (2026-09-01)

## Verdict

**The repaired tape is internally consistent.** Full run 2026-09-01 12:51 IST:
**1 RED · 6 AMBER · 12 OK** (19 report lines from 13 checks, 26 datasets,
~10,400 symbols, 20 markets). The single RED is the **known** SEC-family
blackout (cod_marg/cod_spread/debt_raised_pct/sbc_rev/fcf_sbc_yield at 100%
null vs a provisional 40% baseline) — the fix landed 2026-09-01 but hasn't run
through a nightly yet. Every AMBER is a genuine measured condition, not suite noise:
the IBD negative-alpha streak, four sub-30-sample scoreboards, India's
non-GICS sector taxonomy, and the mid-recovery options chain mix (20.7%).
Self-test gate: **all three archived breakage fixtures go RED — PASS.**

Suite: `pipeline/qa_checks.py` · report: `web/data/qa_report.json` · baseline:
`data/qa_baseline.json` (seeded 2026-09-01, never auto-updated) · fixtures:
`data/qa_fixtures/`. Exit 1 on any RED unless `--no-fail`. Wired into
`run_all.sh` 2026-09-04, after the rebuild and before the publish, with
`--no-fail`: advisory in the nightly, not a gate (the options family runs on its
own schedule and is legitimately RED at that hour, so gating on it would break
every night and teach everyone to ignore the line).

## The 13 checks (each keyed to a real historical failure)

| ID | What it proves | Historical failure it would have caught |
|----|----------------|------------------------------------------|
| C1 | Every market's covering datasets stamp the same session (±1 trading day), core and options families separately | options tabs at 08-15 under a green 08-30 banner |
| C2 | Envelope contract: as_of + rows + identity columns per file (26 files) | silent field renames |
| C3 | Null-rate drift vs a frozen baseline (>5pp AMBER, >10pp RED), plus row-count collapse incl. a market vanishing outright | SEC family to 0%; fx rv20 to 100% null |
| C4 | Dataset as_of vs run_status banner, cadence-tiered; flags a banner ahead of its tape | "green run, stale tape" during the Gateway wedge |
| C5 | Key uniqueness per file + valuation/fundamentals symbol drift ≤5% | duplicate-row inflation |
| C6 | Unit traps: UK ~100× pence check vs ohlcv.parquet; median mcap in [1e8,1e11] USD per market | GBX pence trap, KRW/JPY scale slips |
| C7 | Percentiles in [0,100], per-market decile uniformity, and exact monotonicity **within (US, sector) groups** (596 groups tested) | percentile/rank corruption |
| C8 | DCF identities: wacc in [0.05,0.20]; implied_x > 0; req_cagr inside its [req_g0, 100·gbar] fade band | solver/pipeline breakage |
| C9 | options.json IV provenance over **US rows with an IV** (≥50% chain+close OK, <15% RED); alphabet-clustered no_chain runs, gated on ≥40% mix | the 08-14 wedge tape (9.7% real marks) |
| C10 | Scoreboards recomputed from their own rows (n and hit-rate within 1pp); n≥30 inference floors; W1-W3 negative-alpha streaks | IBD's negative alpha shipped unflagged |
| C11 | fx_series.parquet ≥20,000 rows and ≥250 sessions per fx.json currency leg | the 27-row FX wipe of 07-19 |
| C12 | GICS-11 sector coverage per market on rotation + join coverage into fundamentals/valuation | sector-axis misfiling |
| C13 | vdict coverage per market (informational) | — |

Contract: pandas+stdlib only, read-only over `web/data/*.json`,
`data/*.parquet`, `run_status*.json`; one leaf import
(`market_calendar.is_us_session`). Runtime ~5s.

## Full-run results (2026-09-01)

**RED (1) — known, pre-nightly:**
- C3 valuation.json: SEC family 40%→100% null on US ×5 columns, every one
  tagged `[provisional baseline]`. Clears when tonight's nightly writes the
  first SEC-repaired valuation; stays RED until it actually does — by design.

**AMBER (6) — all genuine, none suite noise:**
- C9 options.json: 127 of 614 US IV rows carry chain/close provenance
  (20.7%); near_dte on 127 rows. Mid-recovery after the Gateway wedge; the
  full in-session ladder (21:35 IST) is expected to clear it.
- C10 ibd.json: **negative-alpha streak** — W1/W2/W3 median alpha vs SPY all
  below zero on `bases` (−0.75 / −1.77 / −2.46) and on `all` (−0.47 / −0.72 /
  −1.50). The tracked IBD buy-calls are subtracting value.
- C10 picks.json: inference floors — w2 n=28, w3 n=18, w4 n=5.
- C10 paper.json: inference floors — w1 n=28, w2 n=28 (w3/w4 still empty).
- C10 options_picks.json: n=6 graded. Every scoreboard hit-rate currently on
  the dashboards is a sub-30-sample anecdote.
- C12 rotation.json India: 412 of 506 rows (81%) carry a non-GICS-11 sector.

**OK (12):** C1 coherence 21 core + 19 options market cells (no family drift
post-repair); C2 all 26 envelopes; C3 17 datasets drift-free (fx.json rv20/
z90/chg* at 0% null vs 2% provisional baseline — the FX repair holds); C4 all
26 datasets fresh vs banner; C5 zero duplicate keys in 21 checks, valuation↔
fundamentals symbol drift <5%; C6 41 unit checks (UK rotation/ohlcv ratio 1.0
— both GBX pence — and all market mcap medians in band); C7 all 7 groups (0
range violations, 596 (col,sector) rank groups all |ρ|≥0.95); C8 zero
identity violations on 9,919 wacc / 4,790 implied_x / 5,415 fade-band
triples; C11 fx_series.parquet 44,226 rows × 27 currencies, every leg ≥250
sessions (min 1,638); C13 informational.

## Real inconsistencies found beyond the known breakages

1. **IBD calls subtract alpha and the tab doesn't say so** (C10 AMBER, the
   suite now does): bases W1-W3 median alpha −0.75/−1.77/−2.46, all-calls
   −0.47/−0.72/−1.50, on n=81/70/60 graded calls. Matches the picks-gap
   analysis; now flagged on every run.
2. **volume.json region-axis drift** — 18 rows off the country axis:
   BESI.AS labeled `Europe` (should be Netherlands), SIVE.ST labeled
   `Europe` (should be Sweden), and `C/PN` (a slash-class preferred) with
   region `null`. Harmless in count, but these rows silently fall off every
   per-country board and they show the volume engine resolves regions by a
   different path than rotation's.
3. **rotation.json US carries `OBX` with sector `Other`** — the only
   non-GICS US row; it escapes the sector_overrides net.
4. **India's sector taxonomy is Nifty-style, not GICS** (Capital Goods,
   Pharma & Healthcare, IT, FMCG, Auto & Ancillaries…, 412/506 rows). If
   deliberate, the GICS-grouped sector boards under-represent India by 81%
   of its names; if not, sector_overrides needs an India mapping. Owner call
   — the suite reports it as AMBER either way.
5. **vdict covers only 51% of valuation rows** (4,926 of 10,087 null);
   thinnest: Singapore 62% null, Hong Kong 61%, Korea 58%. By-construction
   conservatism (coverage gates), but worth knowing the verdict column the
   Companies tab leads with is absent on half the universe.
6. **A naming trap, not a data bug**: rotation's `rs_reg_*` / `rs_sec_*`
   read like percentile ranks but are relative returns in percent (measured
   range −102…+4,453). Only `rs_1m/3m/6m` are 0-100 ranks. The draft suite
   itself fell into this (20,435 false "range violations" before the fix).
7. **A false alarm debunked with an identity**: 294 valuation rows (JNJ,
   CVX, AMGN…) show req_cagr > 0 with req_g0 < 0. Correct arithmetic, not
   corruption: req_g0 is the fade-schedule intercept, and a negative
   intercept fading to a +4.1% terminal compounds positive. The true
   invariant — req_cagr between req_g0 and 100·gbar — holds on **5,415 of
   5,415** triples, and that is what C8 now tests.
8. **options_picks `expired` semantics**: all 12 open rows carry
   `expired=false` while 6 are graded — the engine grades by verdict
   (working/failed once sessions_since ≥ 3), not expiry. C10 recomputes it
   the engine's way; first expiries land 2026-09-04.

## What was wrong with the draft suite (fixed 2026-09-01)

- C8 asserted req_cagr/req_g0 sign agreement — wrong by construction (see
  finding 7); replaced with the fade-band identity.
- C9 measured the mix over all IV rows and RED'd below 30% — replaced with a
  US-rows-with-IV basis (the file now spans the whole optionable gate incl.
  Europe/SG whose rows are legitimately empty), RED only below 15% (the
  archived wedge tape reads 9.7%), AMBER to 50%; the alphabet-run sub-check
  gates on ≥40% mix (at partial coverage every alphabet has runs).
- C10 graded options_picks by `expired` — false RED (finding 8); now graded
  by verdict and hit-rate recomputed from pnl_if_expiry_now.
- C7 tested monotonicity on a pooled US sample (ρ 0.6-0.8 false alarms —
  `_p` is a SECTOR×MARKET rank, `_g` a sector-global rank); now tested
  within (US, sector) groups where the rank transform is exact (|ρ|≥0.95),
  via the rotation sector join. And PCTL_NAMED dropped rs_reg_*/rs_sec_*
  (finding 6).
- C3 let a market vanish silently (n_cur=0 skipped both branches); a market
  falling below 25% of baseline rows is now RED on its own.

## Baseline discipline and the one open action

`data/qa_baseline.json` was seeded on the repaired tape with two provisional
(aspirational) overrides so tomorrow can't celebrate a regression as normal:
FX rv20/z90/chg* at 2% intended null (measured 0% today), SEC family at 40%
intended null on US (measured 100% — hence today's honest RED). The baseline
is never auto-updated.

**Open action (owner):** today's options.json is a 127-chain recovery tape,
so chain-derived columns (near_dte, term_slope, skew, straddle_edge, gex…)
are baselined at today's degraded null rates. A future wedge regressing to
exactly today's level would pass C3 — C9 still catches it via the mix — but
the clean fix is a **one-time `--accept-baseline` re-seed after tonight's
first full ladder AND the first SEC-repaired nightly**, which also converts
both provisional entries to measured truth. No healthy-day chain tape exists
on disk to seed from today (the chain ledger starts on the wedge day), so
this was deliberately not guessed.

---

# Phase 2 — ② Markets vs ① Macro (2026-09-04)

Reported: **② Markets showed the US at $105.18T, ① Macro at $89T.** Both were
drawn from the same tape. Two independent causes; both fixed, both now guarded.

## 1. Cross-listings entered every board except one — $17.06T

`dup_lines.json` flags 185 lines that are a second listing of a company already
on the tape (a dual share class, or a New York ADR of a company carried at its
home market). `dropDupes` was applied at the 🌐 Countries board **only**. Every
sector board on ② Markets — Leaderboard, Fundamentals, Capital, Valuation
Models — summed them.

| | Markets (before) | Macro | After |
|---|---|---|---|
| US companies | 3,602 | 3,446 | **3,448** |
| US market cap | $105.18T | $88.91T | **$89.92T** |
| Cap/GDP | 342% | 289% | **292%** |
| Rev/GDP | 114.0% | — | **95.6%** |

The $16.27T US gap, by line: Alphabet's Class C ($4.10T) and Berkshire's B
($0.97T) beside their own A lines, then the ADRs of TSMC ($2.00T), SK hynix
($0.89T), ASML ($0.64T), Tencent ($0.51T), HSBC ($0.36T), Novartis ($0.30T) and
148 more. It fell into Communication Services (+$4.89T), Information Technology
(+$4.38T) and Financials (+$3.09T), so it moved **Wt %** as well as the totals —
Comm Services read 12.8% of the US market against a true 9.7%.

Every market was affected: US +15.5%, Hong Kong +4.9%, Canada +3.2%, Spain
+2.9%, Italy +1.6%. **$17.06T on the twenty-market total** ($164.36T → $147.30T).

**Why it survived: every JSON file involved was individually correct.**
`fetch_fundamentals.mark_duplicates()` de-duplicates the sector rows and
`market_totals` the pipeline ships (US: 3,338 names, $90.00T, 292.5%) — but no
board draws them. All of them recompute sectors in the browser out of
`rotation.json`, so the pipeline-side fix protected a file nobody reads.

**Fix** — `web/app.js`: `dropDupes` moved into `boardRows()`, which has exactly
two callers and both of them are boards. The company table never comes through
there, so a duplicate stays in the screen, the watchlist and the returns median
and is dropped only from a TOTAL — the rule as originally stated, now applied
where it can't be forgotten by the next face someone adds.

## 2. Two nominal GDPs on one tab — Taiwan, 9.4% apart

🌐 Countries divides market cap by `gdp.json`; ⚙ Gauges prints
`ECONOMICS:{ISO}GDP` off the vendor feed. Nineteen markets agree to the
rounding. **Taiwan's ECONOMICS series stops at the 2021 print** — $774.7bn
against the DGBAS 2025 figure of $855bn — so one face showed a four-year-old
economy while the other divided by the current one. Cap/GDP read 643%; it is
582%. External debt/GDP, computed against the stale level, read 34.7%; it is
31.4%.

**Fix** — `pipeline/fetch_country_macro.py`: `reconcile_gdp()` pins the level to
`gdp.json` wherever that source carries the **newer print** (never on
disagreement alone — a live vendor revision should beat a World Bank figure a
year behind). `gdp_usd_src` records which way each row resolved. The change
ladder stays on the vendor's own history, since that is the series the horizons
were measured on. `--reconcile-only` re-applies it to the file on disk without
re-running a few hundred throttled scanner calls.

## 3. Guard — C14, cross-tab identity

`pipeline/qa_checks.py` gains a 14th check, because both of these were invisible
to the other thirteen: every file passed its own envelope, null-rate, uniqueness
and unit test. What nothing tested was whether two tabs describing the same
country agreed on its size.

- **A.** `rotation.json` de-duplicated the way the browser does it, summed per
  market, within 2% of `fundamentals.json` `market_totals`. A board that stops
  de-duplicating diverges by the whole cross-listed stack (15.5% on the US), so
  2% separates a regression from the real coverage gap between the universes.
- **B.** `country_macro.json` nominal GDP within 1% of `gdp.json`, per market.

Both halves were replayed against their own bug and go RED. Full run:
**C14 OK — 40 cross-tab identity checks passed** (20 markets × 2 identities).

## Checked and NOT changed

- **`rotation.json` `regions[].cap` / `sectors[].cap`** are un-de-duplicated
  (`engine_rotation.py` sums raw). Nothing draws them — the boards take only
  `idx_*` from that block — but they are a live trap for the next reader.
- **US row still includes ADRs of companies whose home market this board does
  not carry** (Petrobras and similar). That is why Coverage vs `world_cap`
  `by_exchange` runs past 100% and is clamped; documented behaviour, not a bug.
- **Hong Kong Cap/GDP 2,366%** — arithmetically true, economically meaningless:
  HKEX is an entrepot for mainland companies. Same on both tabs, so not an
  inconsistency; Coverage is already blanked for that row.
- **Six stale ECONOMICS series** with no cross-tab twin, so out of C14's scope
  and left as-is: India `youth_unemp` (2021), Korea `govt_spend_gdp` (2023),
  Taiwan `govt_debt_gdp` (2019), Singapore `lending_rate` (2021), UK `tot`
  (2018), France `tot` (2022).

---

# Phase 2 — cross-FACE consistency (2026-09-04)

## What was reported

⓪ Home showed India at **$5.1T**; ② Markets showed **$4.94T**. The owner's point
was the right one: *"this data inconsistency reduces reliability on the data
shown"* — a platform that prints two numbers for one country under one label is
not trusted on the numbers that are right either.

## Root cause of the reported bug

**Three faces, three definitions of "market cap", one label.**

| face | what it summed | India |
|------|----------------|-------|
| ⓪ Home | `world_cap.json by_exchange` — every company quoted on that market's exchanges above $50M, no index or liquidity filter, **3,101 lines** | $5.13T |
| ② Markets / ① Macro | the tape the platform COVERS, cross-listings dropped, **1,063 rows** | $4.94T |

Neither number was wrong. They answer different questions, and only one of them
is "how big is the part of this market we carry". Home also printed the wide cap
beside the *narrow* count — `$5.1T · 1,065` described neither tape.

Fixed by making **covered, de-duplicated capitalisation the one definition of a
market's size** everywhere. `world_cap`'s exchange total survives only as the
denominator of a coverage percentage, in a tooltip that says so.

## The four bugs found underneath it

**1. `rotation.json`'s own region aggregates were never de-duplicated.**
`regions["United States"].cap` read **$106.17T against a true $89.92T (+18.1%)**
over 3,604 names against 3,448. `app.js` never read those fields — it recomputes
its own — which is exactly why it survived: the only consumer was
`build_home.py`, so the entire Home world board, heat matrix, breadth, adv/dec
and sparklines were drawn from the inflated copy. **Spain's cap-weighted 1M
carried the wrong sign** (−0.23% against +0.25%), which moved the hero KPI and
the leader/laggard ranking. Fixed in `engine_rotation.py`: aggregates now run
over `adf` (rows minus second listings); the per-row output is untouched, because
an ADR is a real security and belongs in a screen.

**2. The cross-listing rule missed every cross-listing quoted in two currencies.**
`DUP_TOL` was 1% on market cap. That is right for a dual share class (one book,
one moment) and far too tight for a cross-listing: RBC reads $294B in New York
and $289B in Toronto — 1.6% apart — so **$4.2T over ~120 lines** was booked
twice, nearly all of it the NYSE lines of Canadian and Japanese majors (RY, TD,
BMO, BNS, CM, CNQ, AEM, BN, CP, ABX, MFC, WPM, FNV, TRI, SLF; MUFG, TM, SMFG,
SONY, MFG, TAK, HMC; AZN, TTE, DB, ALC, ERIC). It is why the **United States
row measured 105% of everything its own exchanges quote** — an impossible
number the Coverage column was quietly clamping to 100%.

The window now splits by relationship, with a second condition doing the work
the tight window was doing:

* **same market → 1%** (dual share class). Adani Enterprises/Power/Ports and the
  Samsung group are same-market pairs and are untouched by construction.
* **different markets → 5%, and the two lines must share a DOMICILE.** Domicile
  is what separates a cross-listing from a group company: Siemens Ltd (India) vs
  Siemens AG, Pfizer Ltd (India) vs Pfizer Inc, Novartis India — same logoid,
  different domicile, never merged.

All 120 newly-flagged lines were hand-checked; every one is a real cross-listing.
5% is the elbow — 10% and 25% add nine lines and $0.07T. **Independent
confirmation:** US coverage against `world_cap`'s `by_exchange` denominator,
built by a completely separate `is_primary` code path, falls from an impossible
**105% to 101%**, and Canada from 102% to 99%. Known cost, one line: TradingView
files Molson Coors' NYSE line as US-domiciled and its Toronto lines as Canadian,
so the domicile guard refuses that merge and $7.6B is counted twice. Worth it.

**3. The "All twenty markets" Coverage cell clamped 105% to a confident "100%".**
The row-level rule suppresses coverage above 110% (Hong Kong runs 243% — HKEX
quotes mainland companies listed at home in Shanghai). The total ignored that:
it gated on "has a denominator", and Hong Kong *has* one, so its $10.11T
numerator sat over a $4.17T denominator it never belonged to. Both sides now sum
only the markets whose own coverage cell prints a figure. The total reads **99%**.

**4. Home and the boards disagreed on the estimator, not just the tape.**
Six separate basis mismatches, each under a label that claimed they were the same
number:

| metric | Home was | every other face | worst gap |
|--------|----------|------------------|-----------|
| heat-cell return | today's **free-float** cap, dupes in | begin-of-window **full** cap, dupes out | US Comm Svcs **−0.9% vs +5.4% — opposite signs** |
| market breadth 50d | equal-weight **headcount** | **cap-weighted** (⚖ default) | Singapore **30% vs 63%** |
| `breadth50` vs `breadth200` | headcount vs cap-weighted, **in the same tooltip** | — | Hong Kong 21pp |
| India GICS sector | a second `GICS_OF` table in `build_home` | `sector_raw` | **106 of 1,065 India rows in a different sector** |
| adv / dec | flat names bucketed into `dec` (app.js) | strict `>0` / `<0` (engine) | US 10 names |
| returns | engine rounds to 2dp, Home rounded again to 1dp | formatted once from raw | Japan 1W printed **−0.8 vs −0.9** |

All six now compute from the rows through one code path. Home's market
statistics are no longer read out of any precompute.

**5. Two second-order finds, fixed while in there.**
`countryAgg` recombined sector breadth on total sector cap rather than on the cap
that actually carried the flag, so Hong Kong's board printed 69.96 against the
70.85 the engine, Home and a one-stage recompute all agree on — 23 of its 938
names have no 50-day average yet. `CTRY_WEIGHT_BASIS` already existed for exactly
this; breadth is now wired into it (`den_b50`/`den_b200`). And `home.json
sources` did not age `world_cap`, `gdp` or `dup_lines`, so the freshness chip
could go green over a stale denominator.

## Verification

* **240 metric-market pairs** (cap, count, breadth 50/200, adv, dec, six return
  windows × 20 markets) — Home vs a browser-style recompute of the same tape:
  **0 disagreements at full precision and 0 at display precision.**
* **197 heat cells** vs the Markets sector-board method: max gap **0.05pp**
  (half a display digit).
* On screen, Full tape: India **$4.94T · 1,063 · breadth 47** on ② Markets and
  ① Macro; **$4.9T · 1,063 · 47%** on ⓪ Home. Every market matches.
* `qa_checks` C14: **100 identity checks, all OK.**

Money moved by the repairs, and it is not small: the twenty markets now total
**$144.81T over 10,610 names**, against $147.91T over 10,722 before — $3.1T of
it double-counted cross-listings, the rest the de-duplicated count.

## The guard (C14 C/D/E, extended 2026-09-04)

C1-C13 validate one file against itself or a baseline; every bug above passed all
of them, because each file was individually correct and the disagreement existed
only on screen, between two faces.

* **C14-C** — `home.json`'s world board must carry the same cap, count and
  cap-weighted 1M as the de-duplicated rotation recompute (0.5% on cap, exact on
  count, 0.075pp on the return to allow one display digit of rounding).
* **C14-D** — `rotation.json`'s own `regions[m].cap`/`.n` must equal a
  de-duplicated sum of its own rows. This is the upstream of C, and it is the
  check that would have caught bug 1 on the day it shipped.
* **C14-E** — `rotation.json` and `fundamentals.json` must agree on every FX rate
  within 0.25%. `app.js` reads `rotation.fx || fundamentals.fx`, so whichever
  envelope is in memory decides the rate; measured before both were rebuilt in
  one pass, JPY was 155.812 against 157.229 — 0.91% apart, which moves every
  local-currency market cap on a Japanese name depending only on which tab the
  user opened first.

## Known and NOT fixed — deliberate, with reasons

* **Hong Kong shows no coverage figure at all.** Our row is everything quoted on
  HKEX ($9.03T); the denominator counts companies primary or domiciled there
  ($4.17T). The ratio is 243% and means only that HKEX is an entrepot. Saying
  nothing is correct; clamping it to 100% would not be.
* **The ② Markets country board still depends on its Filtered / Full tape chip.**
  On Filtered ($50M/day) India is 35 names, not 1,063. That is the chip's whole
  purpose and it is labelled; Home is whole-tape and matches the Full tape
  setting exactly. Worth knowing before comparing a screenshot to a screenshot.
* **Home's scanner KPIs are whole-tape** ("190 true level tests") while the
  tabs they link to open on a default watchlist (S&P 500, or India during NSE
  hours), which shows 51. Both are labelled; unifying them means changing a tab
  default, which is an owner call, not a data fix.
* **`fundamentals.json market_totals`, `valuation.json sectors` and
  `rotation.json sectors` are shipped and read by nothing** — every board
  recomputes in the browser. `market_totals` is de-duplicated; the other two are
  not. Latent traps rather than live bugs; C14-A/D now pin the two that matter.
* **The options family is 4 trading days behind** (C1/C4 RED) — its own schedule,
  already flagged by the freshness banner, unrelated to this work.
* **The C3 null-rate REDs are vendor-snapshot drift, not a regression.** Verified
  by rebuilding: rotation's row-level null rates are byte-identical before and
  after (India `days_to_earnings` 20.5% both), and the baseline was seeded
  2026-09-01. Tonight's settled 06:15 run restores them.

## Files touched

`pipeline/fetch_fundamentals.py` (`DUP_TOL_XLIST`, `mark_duplicates`) ·
`pipeline/engine_rotation.py` (`_dup_symbols`, `adf`) ·
`pipeline/build_home.py` (covered cap/count, `wret`/`med`/`wbreadth`, sector
axis, precision, sources) · `pipeline/qa_checks.py` (C14 C/D/E) ·
`web/home.js` (`h2CapTip`, breadth and heat labels) ·
`web/app.js` (coverage total, adv/dec, `den_b50`/`den_b200`,
`CTRY_WEIGHT_BASIS`). Backups: `*.bak_2026-09-04_preconsistency`,
`web/data/*.bak_2026-09-04_predupefix`.

# Phase 3 — A+H companies split by share class (2026-09-17)

## What was reported
Markets → Leaderboard → Hong Kong read Communication Services 23.9% > IT 20.0% >
Consumer Discretionary 18.2% > Financials 11.0%, while TradingView's Hang Seng
heatmap shows Finance as by far the largest block.

## Why the two disagreed (measured, 2026-09-16 tape + live scanner)
| Step | Basis | #1 | Financials |
|---|---|---|---|
| TV heatmap | HSI 85 names, whole-company cap, TV taxonomy | Finance | 41.3% |
| same, GICS | TV "Finance" also holds property/REITs | Financials | 37.4% |
| same, minus our de-dupes | A+H banks/insurers → China, HSBC/StanChart → UK | Comm Svcs | 8.6% |
| board before | 799/982 HK lines, float-adjusted | Comm Svcs 23.9 | 11.0% |

- **Design (the main cause).** `mark_duplicates()` treated an A+H pair like a
  cross-listing and dropped the Hong Kong line, booking the whole company in
  China: 183 HK lines, $5.63T (54% of HK-listed cap), $3.0T of it Financials.
  TV's heatmap sizes blocks by company cap (ICBC/Tencent area 0.85 on screen vs
  0.82 in data), although only $83B of ICBC's $409B is H-shares.
- **Bug: 22 A+H companies counted twice ($366B + Sanhua).** New 2025–26 H
  listings whose H line has an empty/different logoid (Innolight, Luxshare,
  Three-Circle, Huaqin) or trades 26–58% off the A line, beyond the 5% window
  (Victory Giant, Sanhua, Lingyi). The window cannot simply widen: sister
  companies sharing a logoid sit at 20–43% gaps.
- **Bug: China Mobile (0941.HK, 4.7% of HK) had a null TV float**, filled as
  100%; the parent holds 68.79% (Annual Report 2025).
- **Bug: ONEOK's Milan line (1OKE.MI) was 4.7% of Italy** — both it and NYSE:OKE
  carry an empty logoid, which `mark_duplicates` skipped.
- **Bug: the 1% same-market window fused sister companies whenever their caps
  met** — on the 09-17 tape Adani Enterprises/Adani Ports (0.5% apart),
  Mitsubishi Estate Logistics REIT/Mitsubishi Pencil, Lotte Wellfood/LOTTE REIT,
  CSSC S&T/China Marine Information.
- `fetch_valuation.py` and `engine_attribution.py` never de-duplicated at all.

## The rule now (owner decision 2026-09-17: Hang Seng / CSI convention)
- An A+H company is split by class: the Hong Kong line counts its H-shares, the
  China line its A-shares, each at its own class float. `w_cap` (class cap ÷
  row mcap) scales mcap/mcap_ff; `w_lvl` (class shares ÷ company shares, Σ=1)
  scales revenue, earnings, debt. Class caps are TV per-line shares × close,
  scaled to the home line's company cap (TV class counts are often stale or
  omit unlisted shares). Pairs whose share data cannot carry a split (identical
  share counts on both lines, or unscaled ratio outside 0.5–1.5) fall back to
  one whole line at home — 5 today (Hua Hong, Biocytogen, BeOne, Longsys, Dtech).
- Twins: dedupe-merged HK+China pairs, plus name twins (same normalised name
  and domicile, with a "Class H" marker or a shared logoid).
- Fungible cross-listings (HSBC London/HK, ADRs, TSX/NYSE) keep the domicile
  survivor rule; ADR lines of a split company point at the Hong Kong line.
- Empty-logoid lines group on normalised name + domicile (ONEOK, 5 US/Canada miners).
- Same-market merges also need a matching name (identical, or a ≥2-word common
  prefix once class/share-type words are removed).
- Missing company-level fields on one class line are filled from its twin
  (levels copied, line-priced P/E/fwd P/E/P/B re-priced by the USD price ratio).
- `pipeline/float_overrides.py` fills TV-null floats with a sourced value
  (0941.HK = 28.7%).

## Verification (2026-09-17 rebuild)
- Hong Kong 799 → 971 lines, $4.74T → $5.50T: Financials 23.3 · Cons Disc 18.4 ·
  Comm Svcs 16.9 · IT 10.5 · Industrials 7.7.
- China $17.30T → $16.35T; coverage vs world_cap by_exchange (now also split)
  98.9%. Italy excludes 1OKE.MI ($1.26T → $1.20T, Energy 13.5 → 6.4).
- At identical prices the tape falls by $423B versus the old rule — exactly the
  removed double counts. 195 split companies: Σw_lvl = 1, Σ class caps = home
  cap, all. ICBC H $83.0B / A $326.4B; Innolight H $9.3B / A $150.7B.
- C14: 110 cross-tab identities pass under the weights.

## Guard
`qa_checks.py` **C16** (`c16_share_class_twins`, offline over
`data/identity_lines.json`): RED on an unlinked A+H pair, an undeduplicated
foreign secondary line, or broken split weights; AMBER on a ≥1%-of-market line
with a null float and no override, on fallbacks, and on splits resting on
scaled share counts (23 today, e.g. BoCom, whose 2025 A-share placement is
missing from TV's A count so its H piece reads high). Self-test fixture
`data/qa_fixtures/shareclass_prefix_2026-09-16/` goes RED with 22 pairs + 1OKE.MI.

## Known and NOT fixed
- Splits resting on scaled share counts are estimates (listed by C16 AMBER).
- ~~"Leader (1M)" picks by momentum score (HK Financials' leader was a $0.47B
  name at −26.8% 1M) — separate follow-up.~~ FIXED 2026-09-17: leader/laggard
  = best/worst 1M return among names clearing the $/day gate (board: the
  toolbar's gate, also on Full tape, never below $2M/day; `engine_rotation.
  leader_laggard`: $50M). 2026-09-16 HK at $50M: Financials 3988.HK +12.7%,
  Cons Disc 6181.HK +6.7% — browser and pipeline agree on all 10 HK picks.

## Files touched
New `pipeline/share_classes.py`, `pipeline/float_overrides.py` ·
`pipeline/fetch_fundamentals.py` · `fetch_valuation.py` · `engine_rotation.py` ·
`build_home.py` · `engine_attribution.py` · `fetch_world_cap.py` ·
`qa_checks.py` (C14 weights, C16) · `web/app.js` (`splitData`, `scaleSplit`,
`dropDupes`, `stampCapWeight`, labels) · `web/index.html` (cache-buster).
New data: `web/data/dup_lines.json` `split`/`fallback`,
`data/share_class_report.json`, `data/identity_lines.json`. Backups:
`*.bak_2026-09-17_preshareclass`.

---

# Phase 4 — the dedupe rule was reading the clock, not the company (2026-09-18)

## What was reported
A rebuild run at 22:30 IST on 2026-09-17 — mid US session, silver and gold
miners up ~6% — left ~20 US/Canada pairs unmerged and ~$120B double-counted in
US Materials (CDE/CDE.TO, EQX, AG, SVM, AYA, SKE, EXK/EDR, MDA …), and Arch
Capital's preferred line ACGLO drifted to 1.0% from ACGL. The same pairs sat
0.3–4.7% apart on the settled-close run and merged normally.

## Why (measured on two tapes of the same day)
TradingView refreshes `market_cap_basic` on a US line **through the session**
but on a Toronto line **only after the close**. So mid-session the two lines of
one company differ by that day's move, and both cap windows —
`DUP_TOL` 1% same-market, `DUP_TOL_XLIST` 5% cross-market — were testing the
clock, not identity.

Replaying the rule on a mid-session tape (09-17 14:32Z) and a settled one
(09-16 22:18Z), with identical code and identical FX:

| | old rule | |
|---|---|---|
| lines answered differently mid-session vs settled | **53** | 12 pairs swapped which line survived, moving Brookfield Infrastructure ($23B) between the US and Canada, Ferrovial ($39B) US↔Spain, Yum China ($14B) US↔Hong Kong |
| merges missed mid-session | 20 | the miners above, 5.0–8.6% apart |
| merges missed on the SETTLED run too | 10 | OVV 6.3%, TFII 5.5%, BUR vs London 7.5%, TORM vs Copenhagen 6.2%, BTE, VET, GFR, BGSI, QNC, NFGC — venues that close at different hours drift as well |

No window fixes this. Over the 460 lines that sit in such a pair, a **one-day
move exceeds 5% on 9.9% of line-days and 10% on 1.7%** (ohlcv.parquet, Sep-2024
→ Sep-2026, 228,708 line-days), so widening to 10% would still be wrong about
one day in sixty per name while loosening the guard against false merges.

**And two false merges were already live**, both on both tapes: TradingView
files Brookfield Renewable Holdings (BEPC) and Brookfield Infrastructure
Corporation (BIPC) under one logoid, `brookfield`, both domiciled "United
States", 1.5% apart — so BIPC.TO's $4.4B was deleted from Canada into a company
it is not part of; and LG Display's NYSE ADR sat 3.9% from **LG H&H** under the
logoid `lg-display` and was booked against the wrong LG company.

## The rule now
Grouping (logoid, or normalised name + domicile when the logoid is empty) is
unchanged. A pair merges on **either** test:

- **cap window** — 1% same-market / 5% cross-market, cross-market also
  requiring a shared domicile **and now a matching name** (`xlist_name_ok`:
  `same_company_name` on the description with any depositary-receipt tail and a
  leading "The" removed, so "STMicroelectronics NV Sponsored ADR RegS" still
  matches its Paris line while the two Brookfields and the two LGs do not).
- **identical TradingView share count** (`DUP_SANITY`, new) — whatever the caps
  say. One company copies one `total_shares_outstanding` onto every ordinary
  line of itself (Coeur: 1,027,930,000 both sides of the border); an ADR line
  carries the ADR-equivalent count; two different companies never agree to the
  share. Cross-market this path also demands an **identical** name token for
  token; same-market it demands that one line be a **preferred** line (ACGLO,
  ACGLN, JAL 92015.T — a preferred quotes its own price but carries the
  company's cap, refreshed after the close). `DUP_SANITY` = 25% is a data
  guard, not an identity test: past it one of the caps is wrong and the merge
  is not made silently. Residual exposure 0.086% of line-days, against 9.9%.
  - The nearest false positive is a 1:1 demerger, which starts life with the
    parent's share count: Tata Motors vs Tata Motors Passenger Vehicles, SKF
    India vs SKF India (Industrial), Aditya Birla Fashion vs Aditya Birla
    Lifestyle read 0.9969–0.99997 of the parent — near, never equal — and
    29–47% apart on cap. Exact equality plus the name test keeps them apart.
- **Hong Kong ↔ China is exempt from both new tests.** Those are A+H share
  classes, `share_classes.py` owns them, and TV's English names diverge enough
  ("GigaDevice" vs "Giga Device") that the name guard would unpair a split.

**Which line survives** is no longer "the largest", which is a coin toss when
both lines carry the same company's cap. After the domicile rule (unchanged —
TSMC stays in Taiwan): an ordinary line before a receipt/preferred/warrant →
the class carrying the most capital (shares × close at the run's one FX
snapshot), skipped when share counts are identical → TradingView's
`is_primary` → market order, then symbol. New scanner columns: `is_primary`,
`type`, `subtype` (100% populated, probed on every market endpoint).

## Verification (replay, no re-fetch; a mid-US-session rebuild cannot judge this)
- Mid-session tape: 313 → 333 duplicate lines; **21 merges added** (20 miners +
  ACGLO), 1 blocked (BEPC/BIPC.TO). Settled tape: 322 → 331; 10 added, 2
  blocked (+ LPL/LG H&H, which now pairs with LG Display).
- **Same day judged mid-session vs settled: 53 lines answered differently → 2**,
  survivor swaps 4 → 0. The two residuals are BeOne's HK/China fallback pair,
  whose home is chosen inside `share_classes.link_share_classes` by largest cap
  (untouched here — follow-up).
- Independent coverage cross-check (vs `world_cap.json` `by_exchange`, built by
  a separate `is_primary` path): US 99.96% → **99.81%** mid-session, 98.94% →
  **98.85%** settled; Canada 99.04% → 98.68% and 99.54% → 99.37%. Nothing over
  101%.
- Cap moved, mid-session: US −$121.8B, France +$18.7B (Stellantis to Paris),
  Canada −$15.1B, Norway +$9.5B (Hafnia, Himalaya, BW LPG to Oslo), Denmark
  +$3.7B (TORM); settled: US −$69.8B, Spain +$39.1B (Ferrovial to Madrid),
  Hong Kong −$14.3B (Yum China to NYSE, its primary listing).
- **A+H split bit-identical** on both tapes: 390 split lines, same symbols, max
  |Δw_cap| = |Δw_lvl| = 0, same twins, same homes, same 5 fallbacks.
- Every merge added and every merge blocked was read by hand (house rule); the
  run now prints both lists, with the cap gap on each.
- `qa_checks.py --self-test` PASS; C14 110 identities OK.

## Guard
**C16's foreign-secondary detector used the same 5% cap window and was blind to
the very failure it exists to catch** — it passed all 20 unmerged pairs. It now
fires on *caps within 5% **or** an identical share count*. On the shipped
(old-rule) tape it reports RED with those 20 lines; replayed against the new
rule on the same tape it is clean (3 A+H integrity checks OK).

## Known and NOT fixed
- BeOne's HK/China fallback still flips home by largest cap inside
  `share_classes.py` (2 lines, $39B between Hong Kong and China).
- Berkshire is now represented by BRK-B (65.8% of the capital) rather than
  BRK-A, and TradingView serves no float for the B line, so C16 lists it as a
  ≥1% null-float line; `engine_rotation` fills 100%, which for the public B
  class is closer to the truth than the A line's 99.97%.
- Molson Coors (TAP vs TPX-A/B.TO) is still counted twice: TV files the NYSE
  line as US-domiciled and the Toronto lines as Canadian, and the domicile
  guard is worth more than the $7.6B.

## Files touched
`pipeline/fetch_fundamentals.py` (COLS + `derive` + `mark_duplicates` +
`identity_lines.json` gains close/prim/typ/sub so the whole rule replays
offline) · `pipeline/qa_checks.py` (C16 foreign-secondary). `share_classes.py`
untouched. No data regenerated: the next close run picks this up.

## 2026-10-01 — the any-RED publish gate froze the public site for a week

**Finding.** Every close run from 09-23 to 10-01 logged `QA gate RED — publish BLOCKED` because the
options family had been stale since 09-15 (IB Gateway down, an owner action). `run_close_refresh.sh` and
`run_all.sh` blocked `deploy_public.sh` on *any* RED, so the public site only moved when a session
published by hand; the owner saw the Home heat map a day behind while localhost was current.
Withholding a publish never makes the public copy fresher — a stale family is already stale on the
site either way, and C4's freshness banner is the protection for that case.

**Rule now.** `qa_checks.py --publish-gate` exits 1 only for a RED outside `qa_checks.PUBLISH_ADVISORY`
(C1 as_of coherence, C3 null-rate drift, C4 staleness, C9 IV provenance, C13 verdict coverage,
C15/C18/C24 coverage and holes, C19 macro coverage). Everything else — broken envelopes, duplicates,
unit traps, identity breaks, bad prints, double-counted share classes, an FX wipe, the size cap —
still blocks, and a new check id blocks by default. The report carries `summary.gate`
(`verdict`, `blocking_red`, `advisory_red`), the close run pushes one `publish_blocked_<session>`
phone alert on a block, and `cockpit brief` prints `publish_gate=PASS|BLOCK[ids]` on its QA line.

**Files touched.** `pipeline/qa_checks.py` (PUBLISH_ADVISORY, publish_gate(), `--publish-gate`,
summary.gate, table footer) · `run_close_refresh.sh`, `run_all.sh` (flag + alert) ·
`cockpit/ops_status.py`, `cockpit/health.py` (brief line). Same day, unrelated to the gate but to the
same symptom: `engine_rotation.pin_1d_sessions()` falls back to a market's previous complete session
when its last bar is a part-day, so the Home 1D column is never blank for a market that merely opened
before the fetch (`sessions[..].live`; `web/home.js` tooltip + muted "open").
