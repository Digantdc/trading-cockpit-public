# M-028 deep-history pull plan (for the main session to schedule detached)

Why: the G1 gate stopped the lane on 2026-10-19 (docs/INVENTORY_2026-10-19.md). 13 of 22 markets have a usable
USD target span under 15 years with the on-disk ETF proxy (14 strict): Canada, UK, Germany, France, Switzerland,
Netherlands, Italy, Spain, Sweden, Denmark, Norway, Poland, Finland (+ Australia without EWA). Two causes:
1. Their local composites sit only in data/macro_history.parquet, whose seed asked for 2,600 bars (2016-05 → now).
   The inventory marks every one "cap" (TradingView holds older bars) except OMXCOP:OMXC25, whose first bar
   2016-12-19 is the index's own launch ("vendor"), so Denmark needs a different index.
2. CAD, SEK, NOK, DKK and PLN exist only in engine_fx's fx_series (2019-06 on). GBP and CHF are covered from 2007 by
   TVC:BXY / TVC:SXY (they track 100 × USD per unit to < 0.4 %), but BXY has a bad month-end close on 2022-09-30
   (−8.6 % against engine_fx), so FX_IDC pairs are pulled for all seven.

## What (79 symbols, three lists in this folder; one anonymous websocket session each)
- `pull_phase1.txt` (43) — gate-critical: 17 composites (14 primary + 3 alternates), 7 FX_IDC pairs, 19 US-listed
  iShares country ETFs (the `etf` bridge the output needs and the price-return fallback). Not on TradingView or
  unverified, so drop if they log `symbol_error`: XETR:DAXK (price twin of XETR:DAX, which is total-return),
  OMXCOP:OMXCPI and OMXCOP:OMXC20 (Denmark alternates), OMXHEX:OMXHPI, CBOE:EDEN, CBOE:ENOR, CBOE:EFNL.
  OSL:OBX is total-return and has no known price twin: keep it flagged, or use the ETF for Norway.
- `pull_phase2.txt` (17) — the carry baseline B2: 2Y of every non-USD currency (EUR = TVC:DE02Y). TVC:NO02Y is
  not served (macro_history_seed.json `failed`), hence NO03Y + NO01Y.
- `pull_phase3.txt` (19) — features: 15 10Y tenors (curve slope) plus ECONOMICS:CNIRYY, CNINTR, CNTOT (China has
  no macro history on disk) and ECONOMICS:EUINTR (the six euro members' xxINTR series stopped at 2025-09-11).
Load: 79 websocket sessions in total, 0 IBKR requests, nothing usage-billed (TradingView anonymous socket).

## How — recommended path A (no shared-file edit; a static training store owned by M-028)
```
cd ~/"Trading View/sp500-dashboard" && mkdir -p models/M-028/data
nohup sh -c 'for p in 1 2 3; do python3 pipeline/tv_ws_history.py --bars 12000 --concurrency 2 \
  --tickers "$(paste -s -d, models/M-028/docs/pull_phase$p.txt)" --out models/M-028/data/deep_phase$p.parquet \
  > models/M-028/data/pull_phase$p.log 2>&1; done' > /dev/null 2>&1 &
```
Sequential phases, two sockets at a time; a few minutes in total. Each log ends with `wrote N rows, k/n tickers`
and a `missing:` list. Dates are the machine-local (SGT) date of each bar's timestamp, which equals the session
date for every series here (European, Canadian, US and ASX opens; FX and TVC yields open the previous evening UTC).

Then re-run the gate (exit 0 PASS, 3 STOP) and rewrite the inventory:
```
python3 models/M-028/code/inventory.py --extra models/M-028/data/deep_phase1.parquet \
  models/M-028/data/deep_phase2.parquet models/M-028/data/deep_phase3.parquet --gate \
  --md models/M-028/docs/INVENTORY_<date>.md --json models/M-028/artifacts/inventory_<date>.json
```
Read the closing lines too: the same symbol in two stores must agree (deep vs macro_history closes), and the new
FX_IDC pairs must show 0 bad days against engine_fx. PASS → start a fresh M-028 fit lane from SPEC.md
(the target is already frozen). STOP again → the markets still short stay out of v1 or use their ETF.

## Path B (only if M-028 is adopted and these series should stay live in the Macro store)
Merge `xasset_symbols_addendum.json` (75 market series, `faces: ["models"]`; ECONOMICS rows stay with
macro_history) into pipeline/xasset_symbols.json with the shared-file protocol, then run
`python3 pipeline/seed_xasset_history.py --topup --symbols <keys> --max 80` under nohup (one socket, 12,000 bars).
Cost: about 75 more symbols in every nightly `--upsert` (one extra child run a night).
Live scoring does not need path B: month-end closes since 2016 are refreshed nightly in macro_history (composites,
tenors), fx_series (all 27 currencies) and xasset_history (Asian composites, FX_IDC legs).
