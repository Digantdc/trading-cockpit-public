# T-011 — FX / Currencies Board — Development Document

Tool ID: T-011 · Version: v1 · Owner: Digant · Date: 2026-09-03 · Tier: 4 (Low × Low)
Status: production · Code: `pipeline/engine_fx.py` · Data: `web/data/fx.json`

## 1. Purpose, business need and use
A one-board cross-rate read (27 currencies, `CURRENCIES`: AMER/APAC/EMEA, triangulated
through USD) plus per-pair momentum/range/realized-vol/stretch(z-score)/carry(2y yield
differential) stats for a Singapore/India-based trader. FX tab context only; not a screen,
not sized, feeds only M-029 (its own Trend chip, registered separately on 2026-10-26). Materiality **Low**.

## 2. Data, methodology, how built
Board quotes every currency per 1 USD, then per SGD and per INR (numeraire-first). ATR uses
TradingView's real cross OHLC bars (`data/fx_pairs_ohlc.parquet`), not a ratio of two
USD-leg highs/lows. Carry = 2-year government yield differential (`data/fx_yields.parquet`),
scaled to a 20-session hold; the board states this is the theoretical differential, smaller
after a broker's swap spread. `pipeline/engine_fx.py`: fetch each currency (TradingView
primary; `os.environ.get('ALLOW_YF') != '1'` gates Yahoo off by default) -> normalize to
"per 1 USD" -> persist to `fx_series.parquet` -> compute board + pairs table -> write
`fx.json`. SEK/DKK/NOK/PLN added 2026-08-30 ("Nordic + Warsaw markets").

## 3. The disclosed research finding
A 2020-26 per-currency-demeaned, date-clustered bootstrap (in the tab's own UI copy) found
currencies that strengthened gave back **-0.39% over the next 20 sessions (t=-6.9,
hit 43.5%)**; 52-week-strongest gave back **-0.32% (t=-4.9)**; the weak side did NOT
reliably bounce (t=1.6). **The descriptive Trend chip is disclosed as a FADE signal, not
trend-following, on this sample** — one dollar cycle, with 0.5-2% EM-cross spreads and
pegged names (VND, HKD) distorting the ATR-based ratios it partly relies on.

**Update 2026-10-26 (owner decision D-006): split.** The Trend chip is now its own rule model,
**M-029** (`models/M-029/`); this board stays a tool · calculator and declares `feeds: ["M-029"]`.
Since this section was written the estate found that **no saved script reproduces the t = −6.9
figure** (`pipeline/engine_fx_insights.py` `unreproduced`), and the pre-registered replacement test on
DXY (`fx_trend_fade_dxy`, 2004-26) is **NULL** (+0.15pp, 95% CI −0.15 to +0.47pp). M-029's card carries
the evidence and its NOT VALIDATED rating.

## 4. Limitations, classification, change log
Documentation drift: the module docstring says it "fetches ~2y of daily FX from Yahoo",
but the actual fetch is ALLOW_YF-gated and off by default — live history relies on the
persisted, TradingView-reseeded parquet; the docstring's "12x11 cross-rate matrix" figure
also predates the 27-currency board. Tool · calculator: T0/T1 fail (deterministic
statistics on observed levels); the Trend-chip fade finding is disclosed context, not an
assertion the tool itself makes — worth reconsidering at the next classification pass.
Scoring daily (`run_all.sh`); retrain n/a.

**Change log** — 2026-08-30: Nordic + Warsaw markets (SEK/DKK/NOK/PLN) added. 2026-10-26: Trend chip split out as rule model M-029 (D-006); governance only, no code change.
