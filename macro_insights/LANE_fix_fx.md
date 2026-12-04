# LANE fix:fx — FX feed data correctness (R1 R2 R3 R6 R7) · 2026-09-25 ~17:45 SGT · DONE (wiring + app.js pending)
Inherited from the killed 13:15 attempt (audited, kept): engine_fx rebuilt on session-dated TV websocket bars (20-bar heal,
no US-holiday gate, scanner only as a 3h post-settle fallback), deep backfill `--heal-bars 1900` through
common.guarded_to_parquet, session-calendar deltas with blank+`flag` across holes, carry from macro_history 2Y via
yield_guard (spike/step), ATR/carry blank when inputs >5 sessions old, per-block `blocks.*.as_of`; fetch_fx_swing as
upsert of trailing settled bars. Added this run: 2Y−5Y **curve guard** (`_guarded_level(s, ref)`, CURVE_DEV 1.0pp; real
curves never moved >0.55pp off norm since 2024, TW 2.9pp); yields capped at the levels session (`load_yields(upto)`);
fetch_fx_swing drops in-progress yield bars and purges the 09-25 unsettled rows it wrote earlier (−14 rows, 0.1%);
tests/test_engine_fx_sessions.py (10 tests). Then ran yields (25 syms, 32s), pairs (77 syms, 115s), engine_fx (26 syms).
Files: pipeline/engine_fx.py, pipeline/fetch_fx_swing.py, data/fx_series|fx_yields|fx_pairs_ohlc.parquet, web/data/fx.json,
tests/test_engine_fx_sessions.py (new); originals *.bak_2026-09-25_mi; requests in REQUESTS_fx_lane.json.
| Defect | Before (.bak) | After | TV check (independent ws pull) |
|---|---|---|---|
| H1 missing weekdays | 68 (09-07/10/14/21/23…), 44,550 rows from 2020-02 | 0 missing; 51,288 rows, 1,903 sessions from 2019-06-11 | TV has no gaps in last 22 wkdays |
| H2 USD/KRW Δ1D 09-24 | +0.75 | −0.05 | −0.05 |
| H2 USD/JPY Δ1M | +0.43 | −0.33 | −0.33 |
| H2 USD/MXN Δ1D / USD/BRL Δ1D, Δ5D | +2.43 / +1.77, +0.74 | +1.25 / +0.48, +1.31 | +1.25 / +0.48, +1.31 |
| H2 USD/INR Δ1D,5D,1M | — | +0.22, +0.03, +0.57 | identical |
| H2 USD/SGD Δ1D | +0.34 | +0.01 | +0.01 or −0.03 (TV serves 2 closes, see issue 1) |
| H3 ATR / carry as-of | frozen 2026-09-01 | 2026-09-24 (ATR), 09-23..09-24 (carry) | carry = audit's live values: SGD 2.99, JPY 3.03, INR −1.50, KRW 0.96 |
| M1 TWD carry | 4.50 print would be used | 1.66 (09-23), row flagged | TW02Y 1.66→4.50, 5Y 1.84: re-point |
| L3 US-holiday gate | 09-07 dropped | gone; 09-07 present | |

usd_divisor (latest per ccy), all 26 vs .bak: max |Δ| 0.209%; >0.1%: NOK −0.209, PLN −0.138, CHF −0.116. Old values were
post-close scanner snapshots filed under the wrong day; new = TV settled 09-24 close (NOK 9.48953, CHF 0.82694 confirmed
by re-pull). Rotation India columns: not affected (macro_series untouched by this lane).
Consumers smoke-tested: usd_divisor for all 22 markets (rotation fx_by_region fallback), engine_macro pivot (NaN-safe:
stats_row drops NaN), build_country_lens USD/x rows, qa_checks C11 = OK (51,288 rows). fx.json keeps every old field;
nulls unchanged (atr 1 = INR/NOK, carry 3 = PKR) so C3 needs no reseed. New fields: flag, last_date, atr_as_of,
carry_as_of per row; top-level blocks, n_currencies (27), rows_per_view (26).
Run: fetch_fx_swing.py --block yields; --block pairs; engine_fx.py. Tests: pytest tests/test_engine_fx_sessions.py tests/test_unit_traps.py → 16 passed.

Open issues
1. TV's anonymous socket returns two versions of the NEWEST settled bar (USDSGD 09-24 1.27845 vs 1.27897; CHF 0.82694 vs
   0.82737; ≤0.05%). Older bars agree across pulls; the 20-bar heal re-reads them nightly so they converge.
2. The backfill replaced pre-09-01 AUD/EUR/GBP with 1/XXXUSD (the engine's legs): median 0.12% level shift vs the
   09-01 reseed; % changes unaffected beyond noise. INR/NOK has no TV symbol, so ATR stays blank.
3. Curve guard blanks carry if the 5Y (not the 2Y) is the broken print; after 5 sessions a still-broken TW02Y makes
   TWD carry blank (by design). TW10Y also re-pointed (1.92→3.34): Countries curve block, not this lane.
4. Not yet scheduled: fetch_fx_swing must run before engine_fx in the close run (wiring request) or ATR/carry blank in 5 sessions.
