# LANE fix:gauges — Gauges feed data-correctness fixes (R1-R4, R6 relabel, cross-face) · 2026-09-25 (resumed 17:00 SGT)
**Files:** `pipeline/engine_macro.py`, `pipeline/ibkr_source.py`, `pipeline/build_home.py` (want-list only), `pipeline/engine_picks.py` (regime_def stamp only),
`data/macro_series.parquet`, `web/data/macro.json` (+ `home.json` rebuilt), `tests/test_macro_us13w.py` (new). Originals: `<file>.bak_2026-09-25_mi`.
**Inherited:** the peer's 12:42 layer (tv_bar_layer, NYSE_CAL gap guard, cash_session_day, carried-stamp pruning), which was verified and kept. From the killed attempt (audited and kept):
trade-date stamping (`tv_session_date` +6h, `trade_day`, `live_day`), one-socket `pull_bars`, SETTLED_ONLY CL/GC/BTC, DJ:DJI, INDEX:BTCUSD, `--bars/--reseed`,
the IBKR v≤0 reject and opt-in fallback, the non-positive purge, the ^NSEI row drop and Home NSEI→NIFTY, the HYG/LQD label and method text, `block_asof`, `regime.def_version`, the picks `regime_def` stamp, and the test file.
**Fixed this session:**
1. BUG in the inherited code: a comment on the TV_MAP line had swallowed `^IXIC`/`^RUT`, so neither got a scanner or bar source. Restored.
2. BUG: outside NY hours the scanner's CBOE:VIX value is the next session's overnight (GTH) print. It was stamped on the settled day: VIX 15.67→15.38 and VIX/VIX3M 0.850→0.835. Now cash rows are capped at their settled session and the TV bar wins (`caps` in tv_bar_layer).
3. BTC (24/7) windows: 5D/1M/3M/52w = 7/30/91/365 calendar days, vol annualised √365. Before this, 1M was 21 days.
4. A guard drops NYSE-listed stamps dated on NYSE-closed days (15 VIX rows).
5. Retired `^NSEI` from the store. It was dead and would have frozen.
6. Full re-seed of all 33 TV-sourced gauges (`--bars 820 --reseed …`), then a normal 30-bar run to confirm idempotence.
**Store:** 29,948 → 29,187 rows (−2.5%): ^NSEI −544; bond-holiday Yahoo stamps; CL/GC/BTC live stamps; 15 VIX holiday stamps; the 800-date window shift. India NSE/BSE columns and ^GSPC unchanged (rotation-safe).
## Before → after (TradingView = websocket settled bars / scanner, checked 17:0x SGT)
| Defect | Audit (09-24 prod) | Now | TV |
|---|---|---|---|
| R3 VIX/VIX3M (regime strip) | 0.8871 (IBKR, frozen 09-01) | 0.8502 | 15.67/18.43 = 0.8502 ✓ |
| R3 VIX3M / VVIX last | 09-01 values | 18.43 / 90.57 | CBOE: 18.43 / 90.57 ✓ |
| R4 VVIX Δ1M | +90.40 pts (−1 sentinel) | +4.90 | 4.90 ✓; store min 81.89, no v≤0 |
| R4 VIX/VIX3M 52w Pos | 99.0 | 29.6 | 29.6 ✓ |
| R3 DJI | 52,054.19, Δ1D 0.00 | 51,349.98, −0.31% | scanner DJ:DJI 51,349.98 / −0.314% ✓ |
| R1/R2 US10Y Δ1D (2-session) | "+0.25" | 09-24 +0.098; now 09-25 live −0.05 | 5.110→5.208 ✓ |
| R1/R2 MOVE Δ1D | "+26%" 2-day | +9.13 pts | scanner +9.56% ≡ 95.45→104.58 ✓ |
| R1 US holes since Jul (8) | missing | 0 holes vs TV on 15 NYSE rows | 2025-01-09 = unlisted NYSE closure (TV has no bar) |
| R4 HYG/LQD basis | Yahoo-adj before 07-01 | 549/549 rows = TV unadjusted, max diff 0.0000% | ✓ |
| Cross-face CL Δ1D | +5.18 vs Commodities −0.34 | +2.66 = Commodities +2.66 | +2.658 ✓ |
| Cross-face GOLD Δ1D | −2.14 vs +0.20 | −0.47 = −0.47 | −0.472 ✓ |
| Cross-face BTC Δ1D (settled 09-24 UTC) | −2.62 | −0.01 (INDEX) | COINBASE 09-24 +0.008 → 0.014 pp ✓ |
| NIFTY duplicate | ^NSEI −1.14 vs NIFTY −1.64 | one row, NIFTY −1.64 | — |
Store vs TV ws (820 bars, 16 syms): all diffs 0.0000% except TVC:US10Y 2024 (±0.002; TV serves two alternating vintages).
## How to run / verify
`python3 pipeline/engine_macro.py` is the nightly default (30 bars, ~40 s, 33 sockets one at a time). One-time deep re-settle: `--bars 820 --reseed <tickers>`.
Tests: `python3 -m pytest -q tests/test_macro_us13w.py`. 12 pass: US13W contract, no NSEI, IBKR sentinel, trade dates, TV sources, BTC windows, VIX cap. Related suites: 52 pass. Home rebuilt: 16/16 tiles incl. NIFTY/GOLD/CL/BTC.
## Open issues
- The Crypto face 1D is the *in-progress* UTC day (−0.22 at 05:06Z), while Gauges shows the settled day, so they agree only on a settled basis. Request: add a settled `chg_1d_settled` to the Crypto face, or label its 1D "UTC day so far".
- CL/GOLD 5D/1M/YTD differ from the Commodities face (e.g. CL YTD 64.8 vs 95.0). Commodities uses roll-adjusted returns, Gauges uses unadjusted continuous (as briefed). Decide one convention (critic item 10).
- `market_calendar` does not list 2025-01-09 (NYSE closed, Carter mourning day), so Δ windows that end on that date read None. Not my file.
- QA C3 baseline for macro.json needs a re-seed: 71→70 rows, and `block_asof`, `regime.def_version`, row `asof`/`stale` were added. No new QA checks yet (G8 age/v≤0 → C18+, AMBER).
- VIX3M/VVIX have no live scanner quote. During NY hours they show the prior settled close (flagged by `asof`), not intraday.
