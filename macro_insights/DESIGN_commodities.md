# DESIGN: 🛢 Commodities face → "Commodities → your equities" (Phase 1 design, 2026-09-25)

Inputs: `AUDIT_commodities.md` (defects D1–D14), `BENCH_commodities.md` (features F1–F12).
Probe code, raw pulls and outputs are in `scratchpad/macro_insights_probe/commodities/design/`. The build phase can reuse them as seeds:
- `fut_backadj.parquet`: 12 roots, back-adjusted, 9,000 bars
- `eq_targets2.parquet`: NSE sector indices, XME/GDX/XLB/XLI, DFII10, BCOM, KRW/IDR, EWA/EWZ
- `load.py` (roll-free return builder), `measure.py`, `robust.py`
- `PRESTATED_RULES.txt`: the rules, written before any result was seen
- `measure_out.json`, `robust_out.json`, `verify_out.json`, and `verify/` (published FRED and CBOE files)

The earlier lanes' pulls also count: `../probe_tv_symbols.parquet` and `../probe2.parquet` (unadjusted `1!`/`2!`, OVX/GVZ/VXSLV, COT2, EIA)
and `../../gauges/gauge_hist_all.parquet` (XLE, SPY, NIFTY, STI, KOSPI, USDINR/SGD, US10Y …).

## 0. The design in one paragraph
The owner holds no commodities. The face exists because commodities move the equities and currencies he does hold.
Measured on our own 2010–2026 history:
- **Commodity moves pass through to his equities in the same week, with measured, stable weights.** A 10% Brent week goes with roughly −1.1% for Indian oil-marketing stocks relative to the Nifty, −1.6% for paints, +2.6% for ONGC/OIL and +4.1% for XLE relative to SPY. Copper and gold transmit even more strongly.
- **Oil implied vol is a validated RISK flag.** When OVX, CBOE's oil-volatility index, is at or above its 3-year 80th percentile, the odds of a ≥7% dip within a month rise from 21% to 32% for XLE, from 30% to 39% for OMC stocks and from 8% to 14% for the Nifty.
- **Commodity trade calls do not survive testing.** That covers curve state, carry, momentum and COT crowding, as shown in the audit and bench demos. Oil→rupee does not survive either, at any horizon we tested.

So the face leads with an **equity-impact verdict**, then gives ranked findings with their evidence, and then a
"what today's move implies" transmission table. The futures board stays below it, with its numbers fixed (D1–D7).
It stays a Macro face, and it exports its verdict to Home.

---
## 1. Step 1: data feasibility (anonymous TradingView websocket; no Yahoo, no IBKR, nothing billed)
One socket at a time, 29 symbols in this lane (13 back-adjusted and 16 plain), with 0.5–0.6 s gaps and 0 errors. Back-adjusted bars were pulled with
`resolve_symbol {"backadjustment":"default"}`. **Session date = UTC bar timestamp + 6 h.** CME bars are stamped 22:00 UTC the
evening before, so a plain UTC date is off by one day. The last bar is the session still in progress and is dropped.

| Series (TradingView symbol) | OK | Bars | First | Latest (session) | Verified against |
|---|---|---|---|---|---|
| Back-adjusted `NYMEX:CL1!` `NG1!`, `COMEX:GC1!` `SI1!` `HG1!`, `CBOT:ZC1!` `ZS1!` `ZW1!`, `ICEUS:KC1!` `SB1!` `CT1!`, `ICEEUR:BRN1!` `BRN2!` | ✓ | 9,000 each (cap; more exists) | 1990-11 → 1991-07 | CL 94.61 (09-24) | CL 09-24 = 94.61, the settle the audit found, so it is **+2.66%**, not the feed's −0.34%. CL1! (unadjusted) vs FRED WTI Cushing spot: 2,616 days, median level gap 0.23%, weekly return corr 0.96. BRN1! vs FRED Dated Brent: weekly corr 0.91, median gap 1.6%. Today Dated Brent is 114.89 against the future's 99.25, a 16% physical premium (this is not a data fault) |
| Roll-free daily return = Δ(back-adjusted) / unadjusted close the day before | ✓ | — | — | — | Additive adjustment confirmed (bench). Returns are floored at −50% for the 2020-04-20 negative print |
| Unadjusted `1!`/`2!` (all roots), `ICEEUR:BRN1!`, `COMEX:ALI1!`, `CBOT:ZL1!/ZM1!`, `ICEUS:CC1!`, `CME:LE1!/HE1!` | ✓ | 3k–12k | 1979–2014 | — | Earlier lane. `NYMEX:RB1!`/`HO1!`/`CL7!`/`CL12!` do **not** resolve |
| `CBOE:OVX` / `CBOE:GVZ` / `CBOE:VXSLV` | ✓ | 4,867 / 4,563 / 3,090 | 2007 / 2008 / 2011 | OVX 54.45, GVZ 22.58 (09-24) | **CBOE history CSV**: 4,272 overlapping days, median difference 0.000; 5 and 2 days differ by more than 0.5%. Match exact on 09-22 (51.89 / 23.59) |
| `FRED:DFII10` (10-year real yield) | ✓ | 5,936 | 2003 | 2.76 (09-23) | **FRED CSV: exact** across 2,682 days |
| `BCOM` (bare symbol) | ✓ | 8,961 | 1991 | 144.19 | Factsheet (bench): the excess-return index |
| `NSE:CNXENERGY` / `CNXMETAL` / `CNXAUTO` / `CNXFMCG` / `CNXINFRA` | ✓ | 3.8k–7.6k | 1996–2011 | Energy 37,361 | Second TV path (`macro_series` scanner store): 556 days, median difference **0.000%** |
| `AMEX:XME` / `GDX` / `XLB` / `XLI` / `EWA` / `EWZ` | ✓ | 5.1k–7.7k | 1996–2006 | GDX 92.35 | XLB/XLI equal `benchmarks.parquet` on the latest 3 days. Older history differs because benchmarks.parquet is dividend-adjusted (corr 0.999). XME and GDX have no second path, so they are "TV only" |
| `FX_IDC:USDKRW` / `USDIDR` | ✓ | 9,000 | 1991–92 | 1,360.99 | Not independently verified: descriptive rows only |
| Stock baskets from `ohlcv.parquet`: OMC (BPCL, IOC, HINDPETRO), paints (ASIANPAINT), upstream (ONGC, OIL), metals (HINDALCO, VEDL), TITAN, INDIGO, DAL, UAL, NEM, FCX | ✓ | ~2,500 | 2016 | — | House store (TradingView). BERGEPAIDS is not in the panel. The baskets are current members only |
| `TVC:TWII` | ✗ | — | — | — | Use `TWSE:TAIEX` (re-probe) |

Caveats:
- The 2010+ window was chosen so that every target shares one period. Indian stock baskets start in 2016 (n = 557 weeks).
- Weekly Friday-to-Friday returns absorb the time-zone gap: Asia closes before the US Friday session. The table still carries a ≤1-day timing blur.

## 2. Step 2: measured evidence (rules pre-stated in `PRESTATED_RULES.txt`)
Definitions:
- **Roll-free** return: the same-contract move, with no roll gap.
- **β after market**: a regression of the target's weekly log return on the commodity's return plus the market's return (SPY for US names, Nifty for Indian ones). It reads as the % extra move per 1% commodity move, beyond what the market explains.
- **CI**: a 90% moving-block bootstrap (13-week blocks for weekly data, 6-month blocks for monthly, 63-day blocks for daily).
- **Halves**: 2010–17 vs 2018–26.
- **VALIDATED**: the CI excludes 0 and both halves share the sign.
- **PROVISIONAL**: passes that house rule but fails a stricter check (non-overlapping sampling, 95%, or multiple testing).
- Everything else is **DESCRIPTIVE ONLY**.

**M1. Transmission: same-week co-movement, not a forecast (873 weeks from 2010; Indian baskets 557 from 2016).**
| Driver → target | β after market [90% CI] | Halves | Weekly corr | Label |
|---|---|---|---|---|
| Brent → XLE (vs SPY) | **+0.41** [0.36, 0.47] | .30/.45 | .67 | VALIDATED |
| Brent → ONGC+OIL (vs Nifty) | **+0.26** [0.21, 0.31] | .22/.30 | .35 | VALIDATED |
| Brent → OMC basket BPCL/IOC/HPCL (vs Nifty) | **−0.11** [−0.21, −0.05] | −.08/−.15 | −.09 | VALIDATED |
| Brent → Asian Paints (vs Nifty) | **−0.16** [−0.19, −0.12] | −.15/−.15 | −.20 | VALIDATED |
| Brent → NSE Auto (vs Nifty) | −0.03 [−0.06, −0.00] | −.04/−.02 | .07 | VALIDATED (tiny) |
| Brent → DAL+UAL (vs SPY) | −0.09 [−0.21, −0.00] | −.04/−.19 | .08 | VALIDATED (edge of CI) |
| Brent → NSE Energy index (vs Nifty) | +0.03 [−0.01, +0.05] | .00/.04 | .16 | DESCRIPTIVE: Reliance-heavy, so the upstream and OMC effects cancel |
| Brent → STI / KOSPI / EWA (raw) | +0.11 / +0.12 / +0.24 | same sign | .28/.23/.37 | VALIDATED (risk-on co-move) |
| Brent → USDINR (raw) | −0.01 [−0.03, +0.00] | −.06/+.01 | −.07 | **DESCRIPTIVE: no oil→rupee link** |
| Brent → USDSGD | −0.03 [−0.04, −0.01] | −.06/−.01 | −.18 | VALIDATED (SGD firms with oil, i.e. risk-on) |
| Copper → XME / FCX (vs SPY) | **+0.52 / +1.06** | stable | .59/.67 | VALIDATED |
| Copper → NSE Metal (vs Nifty) / Hindalco+Vedanta | **+0.25 / +0.43** | stable | .39/.42 | VALIDATED |
| Copper → KOSPI / Nifty / EWA (raw) | +0.30 / +0.19 / +0.49 | stable | .38/.29/.52 | VALIDATED |
| Copper → USDINR / USDSGD / USDKRW | −0.08 / −0.09 / −0.14 | stable | −.32/−.43/−.37 | VALIDATED: copper up ⇒ Asian currencies up |
| Gold → GDX / NEM (vs SPY) | **+1.76 / +1.62** | stable | .80/.73 | VALIDATED |
| Gold → Titan (vs Nifty) | +0.14 [0.04, 0.23] | .27/.04 | .14 | VALIDATED (fading) |
| Gold → USDINR / USDSGD | −0.10 / −0.15 | stable | −.25/−.47 | VALIDATED (dollar-weakness co-move) |
| Gold → US10Y (bp per 100%) | −113 | stable | −.22 | VALIDATED |
| Nat-gas → XLE | +0.07 | stable | .17 | VALIDATED (small); vs India: DESCRIPTIVE |
| Sugar / wheat → NSE FMCG | ≈0 | — | ≈0 | DESCRIPTIVE: no ag→FMCG link |

**M2. A big oil month predicts equities next quarter (forecast).** Rule: CL roll-free 21-session return ≥ its trailing-5-year 80th percentile.
Monthly sampling 2008–2026, n = 222 months, of which 38–42 have the rule on.
| Outcome (next 63 sessions) | On | All | Diff [90% CI] | Halves | Label |
|---|---|---|---|---|---|
| NSE Energy − Nifty | **+3.1%** (hit 61%) | 0.0% (45%) | +3.1 [+1.0, +4.9] | +1.0/+5.2 | **PROVISIONAL**: the 95% CI holds [+0.6, +5.3], but non-overlapping quarters (n_on 13) give [−1.5, +7.2]; this is 1 of 7 oil tests; positive in 10 of 13 active years since 2012 |
| XLE − SPY | +0.5% | −1.0% | [−1.8, +5.4] | + / + | DESCRIPTIVE ONLY |
| OMC basket − Nifty | +2.5% | +0.3% | [−1.7, +5.0] | +4.3/−1.0 | DESCRIPTIVE ONLY: the textbook "OMCs lag after oil spikes" is not seen |
| Paints − Nifty / DAL+UAL − SPY | +2.8% / +2.6% | +0.2% / +1.4% | span 0 | mixed | DESCRIPTIVE ONLY |
| USDINR (M2, and M6 with a 63-day rule) | +1.2% | +1.3% | [−0.9, +0.4] | ~0 | **DESCRIPTIVE ONLY: oil does not forecast the rupee** |

**M3. Copper/gold ratio.** Same-period link: the 63-day change in Cu/Au vs the 63-day change in US10Y has corr **0.64** (quarterly, n = 75), with halves at 0.80 and 0.38.
Forecast: when Cu/Au is in its top tercile, US10Y over the next 63 days is +8 bp vs +4 bp for all periods, CI spans 0, so DESCRIPTIVE ONLY. The famous "copper/gold leads yields" claim is not supported.
Cu/Au top tercile → XLB − SPY over the next 63 days: +0.9 pp; monthly 90% CI [+0.1, +1.9]; 95% CI [−0.1, +2.0]; quarterly 95% CI [+1.1, +4.3]; halves +0.5/+1.4. **PROVISIONAL.**
Cu/Au top tercile → NSE Metal − Nifty: DESCRIPTIVE ONLY.

**M4. Oil implied vol as a risk flag.** Rule: OVX ≥ its trailing-3-year 80th percentile. Daily data from 2010, n ≈ 4,200 days, 863 of them with the rule on.
| P(≥7% dip below today's close within 21 sessions) | OVX high | All days | Diff [90% CI] | Halves | Next-21d realised vol | Label |
|---|---|---|---|---|---|---|
| XLE | **31.5%** | 21.3% | +10 [+4, +19] | +19.5/+3.0 | 33% vs 24% | VALIDATED |
| OMC basket | **38.8%** | 30.1% | +9 [+1, +19] | +6.5/+10.6 | 33% vs 29% | VALIDATED |
| Nifty | **13.8%** | 8.0% | +6 [+1, +12] | +3.1/+8.2 | 18% vs 15% | VALIDATED |
| SPY | 13.3% | 8.5% | [−0.3, +11] | +/+ | 19% vs 15% | DESCRIPTIVE (CI just touches 0) |
| NSE Energy index | 17.1% | 14.3% | spans 0 | +/− | — | DESCRIPTIVE ONLY |

**M5. Is the OVX ±range honest?** The 1-month 1-σ band implied by OVX (OVX/√12) contained the next 21-session CL move in **73.4%** of windows
(2008–2026, n = 4,529, excluding Mar–May 2020), against 68% if implied vol were fair. The halves read 72.0% and 74.8%. The median realised/implied ratio is **0.64**.
In plain English, oil options usually price a bigger move than oil actually makes (the "volatility risk premium"). VALIDATED as a
calibration fact. It is a pricing fact, not a trade call.

**Measured and not to be claimed** (earlier demos): CL curve state → XLE 63 days (audit, no edge); WTI backwardation → next quarter (CIs overlap);
cross-sectional carry and momentum (+3.4%/yr and +4.2%/yr, CIs span 0, negative after 2010); gold COT crowding (no separation).

## 3. Design

### (a) Verdict line: one sentence, computed in `engine_commodity_insights.py`
It is built from 3 regime slots, each a pure function of today's readings. The thresholds were fixed before looking (Step 2), except the regime cut-offs, which follow the M-rules.
1. **Oil slot.** Take CL's roll-free 1-month return and its 5-year percentile p, then:
   - `SHOCK UP` if p ≥ 80
   - `SHOCK DOWN` if p ≤ 20
   - else `NORMAL`

   Append "vol HIGH" if the OVX 3-year percentile is ≥ 80. The M4 flag is the one validated risk input.
2. **Metals slot.** The Cu/Au 63-day tercile gives `GROWTH PULSE` (top), `DEFENSIVE` (bottom) or `NEUTRAL`. The gold 1-month z-score (move ÷ 5-year monthly σ) is shown if |z| ≥ 1.5.
3. **Equity consequence.** Name the two most affected of the owner's exposures: the largest |β × today's 1-month driver move| among VALIDATED M1 rows, restricted to targets in his markets (US, India, SG, KR).

Template: *"Oil {slot} ({+x%} in a month, {p}th pct of 5y){, vol HIGH}; metals {slot}. Biggest read-through: {target1} {±y pp},
{target2} {±z pp}. Risk: {dip odds line if the M4 flag is on}."*
**Worked example (09-24 settles):** *"Oil SHOCK UP (+20.5% in a month, 95th pct of 5y), vol HIGH (OVX 54.5, 85th pct of 3y); metals
GROWTH PULSE (Cu/Au 78th pct) with gold −8.5% (z −1.5). Biggest read-through: XLE +8.6 pp vs SPY, ONGC/OIL +5.4 pp vs Nifty,
paints −3.3 pp. Risk: 1-month ≥7% dip odds XLE 32% (base 21%), OMCs 39% (30%), Nifty 14% (8%)."*

The colour follows the palette rule: amber when the M4 flag is on, neutral otherwise. The line never says buy or sell.

### (b) Key findings: cards, at most 5, ranked by (label strength × |today's implied effect|). Each carries a ▸ evidence drawer
Evidence block format (the same on every card):
`Rule · n (on / all) · effect on vs all · 90% CI (block bootstrap) · halves 2010–17 / 2018–26 · label · measured <date> · data <sources>`.
- **K1 Oil-vol risk (VALIDATED; shown when OVX ≥ p80).** "Oil options are pricing big swings (OVX {v}, {p}th pct). In the past, at these
  levels the chance of a ≥7% dip within a month rose to {XLE 32% vs 21%}, {OMCs 39% vs 30%}, {Nifty 14% vs 8%}." *Equity
  implication:* size new energy-user and energy-producer positions for about 1.4× normal volatility (33% vs 24% realised on XLE). This links to the Gauges risk bucket.
- **K2 Today's transmission (VALIDATED rows only).** "Brent rose 21% this month. Measured weights say that would usually mean XLE +8.6 pp vs
  SPY. XLE actually did +0.7 pp (+0.9% vs SPY +0.2%), so it has **lagged** by 7.9 pp. ONGC/OIL: implied +5.4 pp, actual +5.9 pp (priced in).
  Paints: implied −3.3, actual −4.2 (priced in). OMCs: implied −2.4, actual +2.2 (**held up**)." *Implication:* this shows where the market has and has not
  absorbed the move. The "lag" column is DESCRIPTIVE until the gap-reversion test (P2, QA-B3) is measured.
- **K3 Big-oil-month → NSE Energy (PROVISIONAL; the rule is ON today).** "After oil's strongest months, NSE Energy beat the Nifty by +3.1 pp
  over the next quarter (61% hit vs 45%, n = 38). It holds on monthly sampling but not on non-overlapping quarters, so treat it as a tilt, not a signal."
- **K4 The rupee does not trade oil (DESCRIPTIVE, anti-myth; always on).** "Oil up does NOT mean a weaker rupee in our data: weekly β −0.01, and no
  forward effect after big oil months (USDINR +1.2% vs +1.3% normally). INR moves with copper and gold instead, both of them risk-on
  and dollar-weak moves (β −0.08/−0.10)." *Implication for an SGD/INR-based investor:* do not hedge INR against oil shocks. Copper
  weakness is the better INR-risk tell. SGD firms when oil rises (β −0.03), which helps an SGD base.
- **K5 Gold miners carry leverage (VALIDATED).** "GDX moves 1.76× gold beyond the market. Gold −8.5% this month implies about −15%; GDX did −12.5%."
  *Implication:* holding a gold-miner position means holding a 1.8× gold bet. Titan's gold link (+0.14) has faded to +0.04 in 2018–26.
- **Measured and rejected (collapsed "Tested, no edge" list):** curve state → XLE; carry/momentum ranks; COT crowding; Cu/Au → yields
  (forecast); sugar/wheat → FMCG; oil → OMC underperformance next quarter. Each keeps its n and CI, so the owner sees these were tested, not skipped.

### (c) Ranked shortlist: "Where commodities touch your book today"
Up to 6 rows, sorted by |β × driver 1-month move| over VALIDATED M1 rows (plus K3 when it is on). Columns:
- Exposure (sector, basket or currency, plus 3 example tickers linking to the Company view)
- Driver
- Implied (pp)
- Actual 1M (pp)
- Gap
- Label
- Dip-odds (when M4 is on)

Example today:
1. XLE +8.6 implied / +0.7 actual
2. ONGC/OIL +5.4 / +5.9
3. Paints −3.3 / −4.2
4. OMCs −2.4 / +2.2
5. GDX −14.8 / −12.5 (vs SPY)
6. NSE Energy (K3 tilt)

It is framed as exposure, not advice. No targets, no fair value.

### (d) Columns and controls on the existing board (keep what works)
| Action | Item | Why |
|---|---|---|
| FIX | Last and Δ1D from the **settled session**: websocket daily bar, last complete session. The feed carries `session_date` | D1. Kills the next-session prints (NG −3.9% vs +9.1% true) |
| FIX | Δ1W/1M/3M/YTD from **roll-free** (back-adjusted) closes | D3 (CL Δ1W −15% vs −10.7%) |
| FIX | Front picked by expiry + OI floor. Price, Δ, OI and curve all from the SAME contract. Next month = first with OI ≥ 10% of the front | D2, D4, D6, D7 |
| ADD | `1M z` (move ÷ 5-year monthly σ) and `Pctl 5y` of the 1M move. The heat colour runs off z, not a fixed % | D13, F1 ("how unusual") |
| ADD | `Basis %` (render the existing `basis_pct`) and a `Months` label (e.g. "X26→Z26") | D5, D12 |
| DEMOTE | `Roll / yr` renamed "Carry /yr (futures holder)", moved to a collapsed "Futures detail" group with Open Int. Seasonal roots (NG, ags, softs) use the 12-month-apart spread, not ×12 | D5. It is not an equity signal |
| ADD | `Impl. vol pctl` for CL/GC/SI (OVX/GVZ/VXSLV 3-year percentile) plus the 1-σ month range in price units ("±$14.6") | F3, M5 |
| ADD (P2) | Brent row (the benchmark Asia pays), then ALI, ZL/ZM, CC, LE/HE; BCOM benchmark row, and a Δ vs BCOM column | F7, F5 |
| REMOVE | Hard-coded "inside the 2% gate" and "10-minute delayed" strip text (D9); "Front-month settlement" tooltip | Untrue |

### (e) Freshness display
- One line under the verdict: "Settled {session_date} (NY) · built {build time SGT} · base rates measured {weekly date}".
- A per-row `session_date` chip turns amber when the row is older than the root's last expected session, using the exchange calendar (ags close earlier; softs are ICE).
- If a row's price ≠ the websocket settle (the D1 condition), the row shows "next-session print" in amber, and QA goes red.
- In the global freshness indicator this feed stays in `SESSION_REF_EXEMPT` (a snapshot feed), but it is now stamped with the session date.

### (f) Placement: stay a Macro face, rename it, export the verdict
**Stay.** Macro is where the owner reads the backdrop, and the Gauges risk bucket and the FX regime sit next to it, so K1 (oil vol) and K4 (INR)
cross-reference them in one click. Would a separate "Cross-asset" tab make sense? The bench's condition for that was "only if the equity bridge (F2) ships". F2 does ship, but its
consumers are **Home and the Markets sector rows**, not a new tab. Spreading the Macro faces thinner adds navigation without adding decisions.
- Rename the face "🛢 Commodities → equities".
- Export: `commodity_verdict` (one line) into `home.json`.
- P2: a small "commodity read-through" chip on Markets rows for Energy/Materials in India and the US, reading the K2 shortlist.
- De-duplicate with Gauges: Gauges CL/GOLD rows read this feed's settled roll-free values (D8 alignment rule).

### (g) Build items
**PIPELINE**
| ID | P | Effort | Item |
|---|---|---|---|
| PL1 | P0 | M | `fetch_commodities.py`: price/Δ1D from the websocket settle (last complete session, `session_date` = ts+6h); Δ1W+ from back-adjusted closes; front = nearest expiry with OI ≥ 30% of the max-OI contract, otherwise max OI; next month with an OI floor; parse `expiration` as YYYYMMDD; OI from the front contract; 12-month-apart spread for seasonal roots; fix docstrings `:38-45, :397`. Same fix feeds `macro_series` CL=F/GC=F (D1, D8) |
| PL2 | P0 | M | `pipeline/seed_commodity_history.py` → `data/commodity_history.parquet` [symbol, date, close, close_adj]. Coverage: 11 roots plus BRN, `1!` and `2!`, unadjusted + back-adjusted, OVX/GVZ/VXSLV, BCOM, DFII10. Transmission targets: NSE CNXENERGY/METAL/AUTO/FMCG/INFRA, XLE/XME/GDX/XLB/SPY, NIFTY, STI, KOSPI, EWA, USDINR/SGD/KRW, US10Y. **Run detached with nohup, one socket, per-symbol checkpoint file, resumable.** Seed from the probe parquets first. Daily incremental pull: 10 bars |
| PL3 | P0 | S | Daily append of the scanner's dated curve (all listed months: close, OI, volume, expiry) → `data/commodity_curves.parquet`. The history compounds from today (F8) |
| PL4 | P1 | M | `pipeline/engine_commodity_insights.py` → `web/data/commodity_insights.json` (≤30 KB): verdict slots, today readings (roll-free 1M, z, percentiles, OVX/GVZ pctl, Cu/Au), K-cards, shortlist, what changed (diff against yesterday's json: slot changes, curve flips on liquid months only), `basetable`. Runs after fetch_commodities in `run_close_refresh.sh:158`, in under 5 s |
| PL5 | P1 | M | `pipeline/measure_commodity_baserates.py`: weekly (Sunday) re-measure of M1–M5 with the pre-stated rules (the `measure.py`/`robust.py` logic) → `basetable` with n, CI, halves, label and a rule hash. Labels are assigned by code, never by hand |
| PL6 | P2 | S | `commodity_verdict` into `build_home.py` → home.json |
| PL7 | P2 | M | COT2 managed-money net % OI, 3-year percentile (codes to re-probe for SI/ZS/ZW/KC/SB/CT); EIA crude/gasoline/gas surprise vs 5 years. Both DESCRIPTIVE |
| PL8 | P2 | S | Coverage: BRN row, then ALI/ZL/ZM/CC/LE/HE; re-probe RB/HO; `TWSE:TAIEX` |
| PL9 | P2 | S | Measure the K2 gap reversion (does a "lagging" exposure catch up over the next 21 sessions?) before the gap is ever called a signal |

**UI** (new module; app.js is touched only at the hook points; snapshot and md5 app.js before editing because peers edit it concurrently)
| ID | P | Effort | Item |
|---|---|---|---|
| UI1 | P1 | M | New `web/commodity_insights.js` defines `window.commodityInsightsHtml(env)`. It fetches `data/commodity_insights.json` once and renders the verdict, freshness line, K-cards (▸ evidence), shortlist, the "Tested, no edge" list and what changed (the home.js paint pattern) |
| UI2 | P1 | S | app.js:4010 `customTop: commoditiesTop` → `customTop: env => (window.commodityInsightsHtml ? window.commodityInsightsHtml(env) : '') + commoditiesTop(env)`. index.html: `<script src="commodity_insights.js?v=1">` before the app.js line (279); bump `app.js?v=` |
| UI3 | P0 | S | app.js:4709-4730 `commoditiesTop`: drop the ×12 best/worst roll headline and the hard-coded gate and "10-minute" text; state the real `within_gate` and `session_date`; keep "N of 11 in backwardation" but count liquid-month curves only |
| UI4 | P1 | S | app.js:4012-4037 columns: Last/Δ tooltips ("settled session, roll-free"), add `z_1m`, `pctl_1m`, `basis_pct`, `months`, `iv_pctl`; heat keyed on z; move Roll/yr and Open Int into a collapsed "Futures detail" group; update the desc at :4005 and the face blurb at :7993 |
| UI5 | P2 | S | Markets tab Energy/Materials chip and Home card read `commodity_insights.json` (home.js; no app.js change) |

**QA** (`pipeline/qa_checks.py`, the snapshot family at :183)
| ID | P | Effort | Check |
|---|---|---|---|
| QA1 | P0 | S | commodities.json: `session_date` present on every row and ≤ 1 expected session old. For CME roots, price == the websocket settle for that session, else RED (D1) |
| QA2 | P0 | S | Front consistency: the price contract == the curve front, and a next-month OI ≥ floor. The `find_front` WARN becomes an AMBER row, and RED if it persists ≥ 3 runs (D2, D10) |
| QA3 | P1 | S | Sanity: \|Δ1D\| > 6 × 5-year daily σ → AMBER. A roll-free Δ1W vs unadjusted gap over 3% outside a roll window → AMBER. A curve flip on a month with OI below the floor → suppress and log |
| QA4 | P1 | S | Cross-face (C14 style): Gauges CL/GOLD Δ1D == Commodities Δ1D within 0.05 pp (D8) |
| QA5 | P1 | S | commodity_insights.json: basetable older than 10 days, or a rule-hash mismatch → AMBER; the verdict slots recomputed from the feed disagree → RED; any card shown as VALIDATED whose basetable label is not VALIDATED → RED |

**Order:** PL1+UI3+QA1-2 (correctness) → PL2/PL3 seeds (detached) → PL5 → PL4 → UI1/UI2/UI4 → QA3-5 → P2s.
