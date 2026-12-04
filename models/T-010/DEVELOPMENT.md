# T-010 — Macro Gauges — Development Document

Tool ID: T-010 · Version: v1 · Owner: Digant · Date: 2026-09-03 · Tier: 4 (Low × Low)
Status: production · Code: `pipeline/engine_macro.py` · Data: `web/data/macro.json`

## 1. Purpose, business need and use
A one-board read of risk-on/risk-off across futures, vol, credit, rates and 5 per-country
FX/index blocks (Korea, Taiwan, Japan, Hong Kong, India — dedicated India Index/Sector
blocks added 2026-07-21). The US13W rate also feeds M-009's option-pricer risk-free input.
Macro tab context for discretionary reading; not a screen, not sized on its own.
Materiality **Low**.

## 2. Data, methodology, how built
~30 instruments (`INSTRUMENTS`: ES/NQ/RTY/ZN futures; SPY/QQQ/SMH/IWM/SOX/SPX/NDX/DJI/
IXIC/RUT; VIX/VIX3M/VVIX/MOVE; HYG/LQD; US13W/02Y/05Y/10Y/30Y; CL/GOLD/DXY/BTC), fetched
primarily via TradingView (`tv_source`). Yahoo (`yfinance`) is gated behind
`os.environ.get('ALLOW_YF') == '1'` — the engine's own comment reads "never-Yahoo policy:
emergency only" — and is off by default (status shows "off"). 4 regime ratios are simple
divisions: VIX/VIX3M, SOX/NDX, HYG/LQD, SMH/SPY. India NSE sector indices are pre-patched
into a stored series (`tv_ws_history.py --patch-india-macro`) since the scanner API does
not serve most of them directly.

## 3. Limitations and correctness notes
No free daily source exists for foreign (non-US) 10Y government yields — disclosed in the
engine's own method footnote, a real coverage gap for Korea/Taiwan/Japan/HK/India rate
context. M-009's risk-free input falls back US13W -> US02Y -> 0; a silent drop to r=0 (both
sources stale) carries no visible flag on either tab. The Yahoo fallback, though correctly
gated off by default, carries no visible UI distinction from the TradingView primary if
left enabled after an emergency use.

## 4. Classification, frequency, change log
Tool · data: T0/T1 fail — restates observed market levels and simple ratios, not an
estimate of an unknown; feeds M-009's risk-free rate. Scoring daily (`run_all.sh`); retrain
n/a (no fitted parameters).

**Change log** — 2026-07-21: dedicated India Index/Sector blocks added (Nifty cap ladder,
Bank Nifty, India VIX, Sensex, 12 NSE sector indices).
