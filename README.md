Public copy of the private development repository, published 2026-12-04 (history not included). Live site: https://markets.digantdc.com

# Trading Cockpit

A multi-market swing and options research platform. A Python pipeline scores roughly 16,000 listed
stocks across 22 markets every day and publishes the results as a static single-page site; every
probability it shows is a base rate measured on this data, never a textbook number.

Live, read-only and not indexed: https://markets.digantdc.com

## What is on the site

| Tab | What it shows |
|---|---|
| Home | Verdict-first summary: regime gauges, each family's validated signals, a strip per market |
| Macro | Countries board (macro series, GDP, sovereign curves), FX, risk gauges, commodities, crypto, bonds |
| Markets | Sector rotation over 22 markets, with Fundamentals, Capital (reverse DCF, ROIC vs WACC) and valuation-model faces |
| Levels | Retests of prior 100-day, 250-day and all-time highs and lows |
| Pre-open Gaps | The US premarket gap board, read before the open |
| Moving Averages | Posture against EMA 8/21/50 and SMA 100/200, with test episodes |
| Swing Scanner | Entry-readiness metrics for every name (relative strength, volatility, setup state) |
| Candlesticks | 13 candlestick patterns defined in ATR units, with measured odds |
| Chart Patterns | Multi-week patterns (flags, triangles, cups, doubles) found on an ATR zigzag |
| Volume Climax | Record-volume bars and what followed them |
| Options Scanner | US chains from IBKR and India (NSE) surfaces from TradingView: IV rank, wing pricing, model lab |
| Strategy Board | Every multi-leg structure priced off the banked chains at each expiry rung |
| Open Interest | Dealer gamma and open-interest positioning |
| Model Hub | Inventory of all 33 models and tools: tier, development and validation records, outputs tracked forward |
| Paper Trades | Simulated entries scored forward (local only; the public copy is empty) |
| Model Picks | The daily stock and option picks, logged and scored forward |
| IBD Calls | Stocks flagged in Investor's Business Daily e-mails, scored forward |

The same site also carries `/nation/` (Nation Tracker) and `/bonds/` (Bonds & Credit); `build_public.sh`
copies them in from their own checkouts when those sit next to this one.

## How it fits together

```
TradingView scanner + chart websocket ──┐
IB Gateway API (US options) ────────────┼──> pipeline/*.py ──┬──> data/      parquet + JSON stores (git-ignored)
SEC XBRL, World Bank, FINRA, Wikipedia ─┘                    └──> web/data/  one JSON per board (git-ignored)
                                                                      │
                                                                      └──> web/  static single-page app

models/<ID>/MODEL_CARD.json ──> model-risk-platform engine ──> web/data/mrm_models.json ──> Model Hub tab
```

| Path | What it holds |
|---|---|
| `pipeline/` | `fetch_*.py` pull data, `engine_*.py` build one board each, `model_*.py` are the ML models, `build_home.py` the Home feed, `qa_checks.py` the consistency gate, `serve_local.py` the local server, `data_manifest.py` the data inventory |
| `web/` | Vanilla-JS single-page app (`index.html`, `app.js`, `styles.css`, `home.js`); reads only `web/data/*.json` |
| `models/<ID>/` | One folder per model or tool: `MODEL_CARD.json` (schema v3), `DEVELOPMENT.md`, `VALIDATION.md`; four also export ranked outputs (`export_outputs.py` → `outputs.csv`) |
| `valuation-models/` | Specs, validation scripts and results behind the valuation lenses and option lenses |
| `tests/` | Offline regression suite, one test per documented past defect |
| `run_*.sh` | Scheduled wrappers; `build_public.sh` and `deploy_public.sh` build and publish the public copy |
| `*.md` (root) | Specs, audits and state notes; `SPEC.md` is the original build spec, `DATA_MANIFEST.md` the data inventory |

The Model Hub is built by the separate model-risk-platform repo. `pipeline/engine_models.py` here is a
shim that runs `../model-risk-platform/pipeline/engine_models.py` (set `MRM_ENGINE` to use another
checkout); that engine validates every card and writes `web/data/mrm_models.json` and `mrm_boot.json`.

## Data sources and licensing

- **TradingView**: the anonymous scanner API (quotes, fundamentals, universes, premarket fields, futures,
  crypto, India option surfaces) and the anonymous chart websocket (deep daily history, ECONOMICS series,
  sovereign curves). No per-request billing.
- **Interactive Brokers**: the IB Gateway API through `ib_async` for US option chains, open interest and
  implied-vol history, on flat market-data subscriptions only (no snapshot or other per-request-billed calls).
- **Official and public sources**: SEC EDGAR XBRL frames (needs a contact address, step 3), World Bank
  (GDP), FINRA (short interest), Wikipedia (index constituent lists).
- **Yahoo Finance**: a legacy fallback, gated behind `ALLOW_YF=1` and never run by default. `yfinance` is
  still in `requirements.txt` only because five modules import it at the top.

Market data is not redistributed: `data/` and `web/data/` are git-ignored (about 1.3 GB). `DATA_MANIFEST.md`
lists every file with its size, row count, as-of date and producing script; regenerate it with
`python3 pipeline/data_manifest.py`.

## Replicate in 8 steps

macOS is assumed for scheduling (launchd) and notifications; the pipeline itself is Python 3.13.

1. **Clone** this repo and, for the Model Hub, model-risk-platform beside it:
   ```
   git clone https://github.com/Digantdc/trading-cockpit.git
   git clone https://github.com/Digantdc/model-risk-platform.git
   cd trading-cockpit
   ```
2. **Install**:
   ```
   python3.13 -m venv .venv && source .venv/bin/activate
   pip install -r requirements.txt
   ```
   The `run_*.sh` wrappers call the python.org build at
   `/Library/Frameworks/Python.framework/Versions/3.13/bin/python3` (the `PY=` line near the top of each);
   point `PY` at your own interpreter if you use the venv.
3. **Configure**: `cp pipeline/env.sh.example pipeline/env.sh` and set `SEC_CONTACT` to your own e-mail
   address (the SEC refuses requests without one). `env.sh` is git-ignored.
4. **Data access**: internet access for TradingView (no account is needed for the anonymous endpoints;
   quotes carry TradingView's standard delays). For US options only: IB Gateway running and logged in on
   `127.0.0.1:4001`, API access enabled, US options market data subscribed. Everything else runs without it.
5. **First build**, which seeds the stores (the history backfill pulls about ten years per symbol and takes
   hours on a fresh machine):
   ```
   FORCE_RUN=1 ./run_close_refresh.sh
   ```
   In order it runs the universe builders (`fetch_indices`, `fetch_us_universe`, `fetch_intl_universe`,
   `fix_sectors`), fundamentals and valuation (`fetch_fundamentals`, `fetch_valuation`, `fetch_world_cap`,
   `engine_valuation_models`), price history (`seed_history`, `fetch_today_tv`, `coverage_check`), macro
   (`tv_ws_history`, `macro_history`, `fetch_country_macro`, `fetch_commodities`, `fetch_crypto`), every
   board engine, the model exports and Model Hub engine, India options, the daily picks, the Home feed,
   the QA gate and finally the publish. `FORCE_RUN=1` skips the market-calendar guard and the
   once-per-session marker. Run it while the markets you track are closed (a weekend is simplest):
   bars written mid-session are provisional until the next scheduled rebuild settles them.
6. **US options and the gap board**: `./run_options.sh` (needs the Gateway) probes the Gateway, updates IV
   history, walks the chains with three workers, archives them, then runs the derived engines (wings, tag
   audit, options picks, strategy board, model lab, option lenses) and rebuilds Home; `FORCE_RUN=1`
   ignores its US-session gate. `./run_gap.sh` builds the pre-open gap board and is meant for the US
   premarket (08:00–09:30 New York time).
7. **Serve**: `python3 pipeline/serve_local.py 8799`, then open http://127.0.0.1:8799. It is a static
   server plus a loopback-only write API for the Paper Trades tab, bound to 127.0.0.1.
8. **Publish** (optional): `./build_public.sh` writes the sanitized, no-index copy to `web_public/` (paper
   book blanked, backups dropped). `./deploy_public.sh` builds it and runs `wrangler pages deploy`; it needs
   Wrangler logged in to Cloudflare and a Pages project name in `$CF_PAGES_PROJECT` or
   `.cf-pages-project`, skips cleanly when either is missing, and publishes nothing while a
   `.deploy-hold` file exists.

`run_all.sh`, `run_picks.sh` and the `run_india_*.sh` scripts are the wrappers from before the
2026-09-05 consolidation. Their stages now run inside `run_close_refresh.sh`; the scripts remain for
manual runs.

## Scheduling

Five launchd user agents. Times are Singapore time (the machine clock); if you run elsewhere, keep the
market-relative intent in the last column.

| Job | When (SGT) | Runs | Why then |
|---|---|---|---|
| Daily rebuild | 06:15, backstop 08:15, every day | `run_close_refresh.sh` | The one window when every tracked market has settled and none is open; the calendar guard skips days with nothing new |
| US options | 23:35 Mon–Fri; 04:30 and 05:30 Tue–Sat | `run_options.sh` | 23:35 reads in-session mids; 04:30 reads settled open interest before the rebuild; 05:30 is the backstop |
| Options watchdog | always on (KeepAlive) | `pipeline/options_gateway_watchdog.sh` | Starts `run_options.sh` as soon as the Gateway can serve chains, instead of waiting for a clock |
| Pre-open gaps | 21:00 Mon–Fri | `run_gap.sh` | 09:00 New York time in summer, 08:00 in winter |
| Local server | always on (KeepAlive) | `pipeline/serve_local.py 8799` | Serves the app on 127.0.0.1:8799 |

The three scheduled jobs run `/bin/zsh <repo>/<script>`, the watchdog `/bin/bash <repo>/<script>` and the
server `python3 <repo>/pipeline/serve_local.py 8799`; every script finds its own directory. Every job is idempotent: a per-session marker in `data/run_state/` makes a repeat fire exit
in about a second, and `data/run_state/options.lock` stops the rebuild from reading a half-written chain.
launchd only reads a plist when it is bootstrapped, so after editing one run
`launchctl bootout gui/$(id -u) <plist>` and `launchctl bootstrap gui/$(id -u) <plist>`, and check the
fire times in the job's log rather than in the plist.

## Quality gate and tests

- `pipeline/qa_checks.py`: sixteen read-only consistency checks (C1–C16), each tied to a real past
  failure (a stale options family behind a green banner, the FX-history wipe, the GBX pence trap,
  share classes counted twice). It writes `web/data/qa_report.json`, and a RED verdict blocks the publish
  step of the daily rebuild. `--self-test` replays the archived broken files in `data/qa_fixtures/` and
  must come back RED.
- `tests/`: 35 offline `unittest` cases, each encoding a documented past defect. Run
  `python3 -m unittest discover -s tests -p "test_*.py" -v` (about 2 seconds; no network, no Gateway,
  no parquet reads). See `tests/README.md` for the incident behind each test.

## Model and tool index

Generated from the cards on 2026-09-24. Tier is the model-risk policy's materiality × complexity
matrix (1 = highest). Validation is the head of the card's validation rating; tools are reviewed for
correctness, not validated for predictive use.

| ID | Name | Class | Tier | Validation | Status | Card |
|---|---|---|:-:|---|---|---|
| M-002 | Capital reverse-DCF & ROIC engine | model · structural | 1 | FIT FOR LIMITED USE | production | [models/M-002/](models/M-002/) |
| M-003 | Valuation Lens Suite (8 lenses + 19 fair-value context models) | model · structural | 2 | FIT FOR LIMITED USE | production | [models/M-003/](models/M-003/) |
| M-004 | Options strategy tags (US + NSE) | model · rule | 2 | FIT FOR LIMITED USE | production | [models/M-004/](models/M-004/) |
| M-005 | Options Picks structure selector | model · rule | 2 | NOT VALIDATED (structure, direction, strikes) | production | [models/M-005/](models/M-005/) |
| M-006 | Option Lens Suite V/E/S/T/F/X | model · ml | 2 | FIT FOR LIMITED USE | production | [models/M-006/](models/M-006/) |
| M-007 | Wing pricing — SHAPE × VOL | model · ml | 3 | FIT FOR LIMITED USE | production | [models/M-007/](models/M-007/) |
| M-008 | Strategy Board — 24 structures × 4 expiry rungs | model · structural | 2 | NOT VALIDATED | research | [models/M-008/](models/M-008/) |
| M-009 | Option pricing models — Option Pricer | model · structural | 3 | FIT FOR PURPOSE | production | [models/M-009/](models/M-009/) |
| M-010 | Dealer gamma / OI positioning (GEX) | model · structural | 3 | NOT VALIDATED | production | [models/M-010/](models/M-010/) |
| M-011 | Daily Picks — Two-Track Screen | model · rule | 2 | FIT FOR LIMITED USE | production | [models/M-011/](models/M-011/) |
| M-012 | High/Low Retest Strength | model · ml | 2 | FIT FOR LIMITED USE | production | [models/M-012/](models/M-012/) |
| M-013 | Pre-open Gap Board | model · rule | 4 | FIT FOR LIMITED USE | production | [models/M-013/](models/M-013/) |
| M-014 | Swing Setup Score | model · ml | 3 | NOT RELIABLE | retired to heuristic | [models/M-014/](models/M-014/) |
| M-015 | Chart Pattern Scanner | model · rule | 4 | NOT RELIABLE | context-only | [models/M-015/](models/M-015/) |
| M-016 | Candlestick Pattern Scanner | model · rule | 4 | NOT RELIABLE | context-only | [models/M-016/](models/M-016/) |
| M-017 | Moving-Average Support/Resistance Episodes | model · rule | 4 | NOT RELIABLE | retired | [models/M-017/](models/M-017/) |
| M-018 | Volume Climax Base Rates | model · ml | 4 | NOT VALIDATED | production-context | [models/M-018/](models/M-018/) |
| M-019 | Realized-Volatility Forecaster | model · ml | 2 | FIT WITH CONDITIONS | validated-not-deployed | [models/M-019-rv-forecaster/](models/M-019-rv-forecaster/) |
| M-020 | Crash-Odds Model | model · ml | 3 | NOT RELIABLE | retired | [models/M-020-crash-odds/](models/M-020-crash-odds/) |
| T-001 | Fundamentals pipeline & composites | tool · data | 4 | tool — correctness review | production | [models/T-001/](models/T-001/) |
| T-002 | Cost-of-capital calculator (WACC / ROIC / cost of debt) | tool · calculator | 3 | FIT FOR PURPOSE | production | [models/T-002/](models/T-002/) |
| T-003 | Countries board (macro, GDP and world-cap dedupe) | tool · report | 4 | tool — correctness review | production | [models/T-003/](models/T-003/) |
| T-004 | Sector rotation & leaderboard | tool · report | 4 | tool — correctness review | production | [models/T-004/](models/T-004/) |
| T-005 | Options chain / IV / OI pipeline (IBKR + NSE) | tool · data | 3 | tool — correctness review | production | [models/T-005/](models/T-005/) |
| T-006 | Options tag audit harness | tool · report | 3 | tool — correctness review | production | [models/T-006/](models/T-006/) |
| T-007 | IV history fetch | tool · data | 4 | tool — correctness review | production | [models/T-007/](models/T-007/) |
| T-008 | IBD Scoreboard | tool · report | 4 | tool — correctness review | production | [models/T-008/](models/T-008/) |
| T-009 | Paper Trade Tracker | tool · report | 4 | tool — correctness review | production | [models/T-009/](models/T-009/) |
| T-010 | Macro Gauges | tool · data | 4 | tool — correctness review | production | [models/T-010/](models/T-010/) |
| T-011 | FX / Currencies Board | tool · calculator | 4 | tool — correctness review | production | [models/T-011/](models/T-011/) |

Three more entries on the Model Hub live in their own repos: M-001 Moonshot Odds Model
([moonshot-odds-model](https://github.com/Digantdc/moonshot-odds-model)), M-021 Swing Target Odds Model
([swing-target-odds-model](https://github.com/Digantdc/swing-target-odds-model)) and M-022 Swing
Excess-Return Ranker ([swing-excess-return-ranker](https://github.com/Digantdc/swing-excess-return-ranker)).

## Status and known gaps (2026-09-24)

- The US options family has been stale since 2026-09-15 because the IB Gateway was down; the watchdog
  refreshes it once the Gateway is back.
- QA gate on 2026-09-24: 13 RED, 11 AMBER, 17 OK of 41 checks, mostly the stale options family and
  baseline artefacts. While it is RED the daily rebuild does not publish; the site still moves through
  the gap job and successful options runs, which publish on their own.
- The run wrappers hard-code the python.org interpreter path (step 2).
- The price store mixes dividend-adjusted rows from the original seed (before 2026-07) with
  split-adjusted TradingView rows; the seam is documented in `pipeline/fetch_today_tv.py`.
- The paper book, the pick logs and the IBD e-mails are personal and are never committed (`.gitignore`).
