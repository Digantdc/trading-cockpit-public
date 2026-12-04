# Volume Climax scanner — frozen build contract (engine + frontend)

New dashboard tab **"Volume Climax"** for the existing local dashboard
(`sp500-dashboard`, served on http://localhost:8799). It surfaces the same
signal the user's TradingView indicator marks — **HVQ / HVY / HVE** — across the
whole universe, adds price/MA context and an *empirical* forward base-rate layer,
so the user can answer: *which stocks printed a record-volume bar in the last
3 / 6 / 9 / 12 months, at what price, near which moving average, and did that
historically lead anywhere?*

Two independent build lanes share this contract:
- **Engine** → `pipeline/engine_volume.py` → writes `web/data/volume.json`.
- **Frontend** → adds a `volume` tab to `web/index.html` + `web/app.js`.

Do not deviate from the field names / types below — they are the join between the lanes.

---

## The signal (what HVQ/HVY/HVE mean)

For a symbol's daily bars, using volume with the current bar EXCLUDED from each
prior window (`.shift(1)`):

- `qmax = volume.rolling(63).max().shift(1)`      # prior-quarter max (≈63 sessions)
- `ymax = volume.rolling(252).max().shift(1)`     # prior-year max (≈252 sessions)
- `emax = volume.shift(1).expanding().max()`      # prior all-time max

A bar is a **volume-climax event** when `volume >= qmax` (a fresh quarter-record
of volume — the base tier). Its **tier** (highest reached):
- **HVE** — `volume >= emax` (all-time record). Only call HVE if the symbol has
  `>= 400` bars of history (otherwise an early ATH is meaningless → treat as HVY).
- **HVY** — else if `volume >= ymax`.
- **HVQ** — else.

These are naturally sparse (a bar must beat *every* prior day in the window).
Emit **one row per event whose `event_date` is within the trailing 252 sessions**
(~12 months) of `as_of`. A symbol may have several rows (several events); the
frontend groups rows by symbol automatically.

Skip symbols with `< 300` bars. Use `common.load_panel()`, `load_universe()`,
`load_meta()`, `build_regime()`, `atr()`, `sma()`, `ema()`, `rvol()`,
`avg_vol_val()`, `eb_blend()`, `days_to_earnings()`, `write_json()`, `rnd()`.
Follow `engine_highlow.py` as the structural template (event collection →
history pools → active rows). Data comes only from the local parquet
(TradingView-sourced) — no network, no yfinance.

---

## Row schema (each object in `rows[]`)

**Identity — computed on the LATEST bar (not the event bar):**
| field | type | notes |
|---|---|---|
| `symbol` | str | |
| `name` | str\|null | from universe |
| `sector` | str\|null | from universe |
| `region` | str\|null | from universe; the market the base rate is pooled within |
| `close` | float | latest close, 2dp |
| `avg_vol20` | int | `common.avg_vol_val()` |
| `avg_val20` | int | avg daily $ traded, 20d |
| `days_to_earnings` | int\|null | `common.days_to_earnings()` |

**Event core — computed on the EVENT bar:**
| field | type | notes |
|---|---|---|
| `tier` | "HVQ"\|"HVY"\|"HVE" | highest tier reached (signalField) |
| `event_date` | "YYYY-MM-DD" | |
| `days_ago` | int | sessions from event bar to last bar (0 = last bar) |
| `mo_bucket` | 3\|6\|9\|12 | smallest of {3,6,9,12} whose window (63/126/189/252 sessions) contains the event |
| `rvol` | float 2dp | event volume ÷ prior-20d avg volume |
| `vol` | int | event-day raw volume (shares) |
| `dol_vol` | int | event close × event volume ($ footprint) |
| `event_price` | float 2dp | event-day close |
| `chg_pct` | float 1dp signed | event-day close vs prior close (%) |
| `gap_pct` | float 1dp signed | event-day open vs prior close (%) — news/earnings proxy |
| `close_loc` | float 2dp | (close−low)/(high−low), 0..1; 1 = closed at the high |
| `bar_type` | "accum"\|"distrib"\|"neutral" | accum if `chg_pct>0 && close_loc>=0.6`; distrib if `chg_pct<0 && close_loc<=0.4`; else neutral |

**Price/level context — on the EVENT bar (this is the "near which MA" ask):**
| field | type | notes |
|---|---|---|
| `near_ma` | str\|null | nearest MA within ±1 ATR of the event close, from {SMA20,SMA50,SMA100,SMA200,EMA10,EMA21,EMA50}; pick min abs ATR distance; null if none within 1 ATR |
| `near_ma_dist_atr` | float 2dp\|null | signed (event_close − that MA)/ATR; null if `near_ma` null |
| `trend` | "uptrend"\|"downtrend"\|"recovery"\|"rollover" | above+rising200 / below+falling200 / above+falling200 / below+rising200 (rising = SMA200 higher than 20 sessions prior) |
| `rng52w_pos` | float 0..100 | position of event close in the trailing 252d [low,high] range (0=at low, 100=at high) |

**Conviction / persistence:**
| field | type | notes |
|---|---|---|
| `n_events_12m` | int | count of this symbol's events (any tier) in the trailing 252 sessions |
| `post_rvol5` | float 2dp\|null | mean rvol over the 5 sessions AFTER the event; null if <5 bars follow |

**Empirical forward layer (validation — the house style: measured base rates):**
| field | type | notes |
|---|---|---|
| `fwd10` | float 1dp signed\|null | THIS event's own forward return % at 10 sessions (`common.fwd_outcomes`); null if not enough forward bars |
| `fwd20` | float 1dp signed\|null | same at 20 sessions |
| `pool_up20` | float 0..100\|null | market-aware EB-blended % of historical events that were higher 20 sessions later. Hierarchical prior: the `region × tier × bar_type × trend` rate (region counts exclude self) shrunk toward the global `tier × bar_type × trend` rate (M=20), then blended with this symbol's own record (M=20). Markets differ materially (Korea ~47% vs Taiwan ~61% up-20d), hence region-first pooling |
| `pool_exp20` | float 1dp signed\|null | median forward-20d move % for the region bucket (falls back to the global bucket median when the region bucket has < `REGION_EXP_MIN`=30 events) |
| `pool_n` | int | size of the region bucket backing `pool_up20` (global-bucket size only when the region bucket is absent) |
| `pool_scope` | str | region name when the region layer was used, else `"global"` (fallback) |
| `regime` | str | `common.regime_on()` at the event bar |

Pools/forward stats are built over the FULL event history (all events ever, not
just the trailing-12m ones) exactly like `engine_highlow.py`: collect every
event with its forward outcome, group for base rates, then attach the pooled
number to each active (trailing-12m) row. Only trailing-12m events become rows.

`method` (envelope footnote, 3–5 plain-English sentences): define HVQ/HVY/HVE,
the ±1 ATR MA-context, accum/distrib, and the pooled forward base rate; note it
is in-sample / survivorship-biased / not advice. Set `as_of = meta["as_of"]`.

Verification: run end-to-end, print row count, tier distribution, 3 sample rows,
and assert every `pool_up20` is null or in [0,100] and no NaN leaks into JSON.
Sanity: AAPL should have an HVY event ~June 2026 (~262M-share bar) near SMA200.

---

## Frontend contract (`web/app.js` + `web/index.html`)

**`web/index.html`** — add a nav group after the Swing group:
```html
<div class="nav-group" role="group" aria-label="Volume climax scanner">
  <span class="nav-group-label">Volume</span>
  <button class="nav-item" data-tab="volume">Volume Climax</button>
</div>
```

**`web/app.js`** — add one entry to the `TABS` object and one to `CHART_DEFAULTS`.
Reuse the existing helpers: `identityCols()`, `liquidityCols()`, `dteCol()`,
`RVOL_COL()`, `C()`, `fmtNum/fmtInt/fmtPct/fmtSignedPct/fmtSigned/fmtMoney`,
`barCell`, `prettyTag`, `esc`, `heat`. Do NOT rename shared helpers or touch
other tabs. Config shape:

```js
volume: {
  file: 'volume.json',
  title: 'Volume Climax',
  desc: '<2-3 sentence plain-English description: record-volume bars (HVQ/HVY/HVE) '
      + 'across the universe over the last 12 months, the price + moving-average context '
      + 'where each printed, whether it looked like accumulation or distribution, and the '
      + 'measured base rate for what happened next.>',
  group: true,
  signalField: 'tier', signalLabel: 'All tiers',
  hasRvol: true,
  defaultSort: { key: 'days_ago', dir: 'asc' },   // freshest climaxes first
  columns: [
    ...identityCols(),
    C('tier', 'Tier', 'HVQ = highest volume in the last quarter; HVY = highest in a year; HVE = highest ever. HVE⊃HVY⊃HVQ.', {
      render: v => { const cls={HVE:'chip-red',HVY:'chip-amber',HVQ:'chip-blue'}[v]||'chip-grey';
        return isNil(v)?'—':`<span class="chip ${cls}">${esc(v)}</span>`; },
    }),
    C('event_date', 'Date', 'Session the record-volume bar printed', { render: v=>isNil(v)?'—':esc(v) }),
    C('days_ago', 'Days Ago', 'Sessions since the volume-climax bar (0 = latest bar)', { num:true, render: fmtInt }),
    C('rvol', 'RVOL', 'Event-day volume ÷ its prior 20-day average — the size of the spike', { num:true, render:v=>fmtNum(v,2), heat:[2,2] }),
    C('vol', 'Volume', 'Raw shares traded on the event day', { num:true, render:fmtInt, hideNarrow:true }),
    C('dol_vol', '$ Vol', 'Dollar volume on the event day (close × volume) — the real institutional footprint', { num:true, render:fmtMoney }),
    C('event_price', 'Event Px', 'Closing price on the event day ($)', { num:true, render:v=>fmtNum(v,2) }),
    C('chg_pct', 'Day Chg', 'Event-day % change vs the prior close', { num:true, render:fmtSignedPct, heat:[0,3] }),
    C('gap_pct', 'Gap', 'Event-day open vs prior close (%) — large = news/earnings-driven', { num:true, render:fmtSignedPct, hideNarrow:true }),
    C('close_loc', 'Close Loc', 'Where the close sat in the day range (1 = at the high = buyers won)', { num:true, render:v=>fmtNum(v,2), hideNarrow:true }),
    C('bar_type', 'Type', 'accum = up bar closing strong; distrib = down bar closing weak; else neutral', {
      render:v=>esc(prettyTag(v)), cellClass:v=>v==='accum'?'bull':v==='distrib'?'bear':'' }),
    C('near_ma', 'Near MA', 'Which moving average the price was sitting on (within ±1 ATR) when the volume printed — e.g. SMA200', {
      render:v=>isNil(v)?'—':`<b>${esc(v)}</b>` }),
    C('near_ma_dist_atr', 'MA Dist', 'Signed distance from that MA in ATRs (+ = price above it)', { num:true, render:v=>fmtSigned(v,2) }),
    C('trend', 'Trend', 'Price vs its 200-day SMA and the 200-DMA slope at the event', {
      render:v=>isNil(v)?'—':esc(prettyTag(v)), cellClass:v=>(v==='uptrend'||v==='recovery')?'bull':(v==='downtrend'||v==='rollover')?'bear':'' }),
    C('rng52w_pos', '52w Pos', 'Where the event price sat in the trailing 52-week range (0 = at the low, 100 = at the high)', { num:true, render:v=>isNil(v)?'—':barCell(v, fmtNum(v,0)) }),
    C('n_events_12m', 'Events 12m', 'How many volume-climax bars this name printed in the last 12 months — repeats = a campaign, not a one-off', { num:true, render:fmtInt }),
    C('post_rvol5', 'Post RVOL', 'Average relative volume over the 5 sessions AFTER the event — did the interest stick?', { num:true, render:v=>fmtNum(v,2), hideNarrow:true }),
    C('fwd10', 'Fwd 10d', 'This event’s own realized 10-session forward return (%)', { num:true, render:fmtSignedPct, heat:[0,4], hideNarrow:true }),
    C('fwd20', 'Fwd 20d', 'This event’s own realized 20-session forward return (%)', { num:true, render:fmtSignedPct, heat:[0,5] }),
    C('pool_up20', 'Base Up20', 'Measured base rate: % of historically similar climax events (same tier × type × trend, blended with this name’s own record) that were higher 20 sessions later', { num:true, render:fmtPct, heat:[55,8] }),
    C('pool_exp20', 'Base Exp20', 'Median 20-session forward move (%) across those similar past events', { num:true, render:fmtSignedPct, heat:[0,3] }),
    C('pool_n', 'N', 'Number of historical events backing the base rate', { num:true, render:fmtInt, hideNarrow:true }),
    C('regime', 'Regime', 'Market regime at the event: risk_on / neutral / risk_off', { render:v=>`<span class="muted">${esc(prettyTag(v))}</span>` }),
    ...liquidityCols(),
    dteCol(),
  ],
},
```
And: `CHART_DEFAULTS.volume = ['rng52w_pos', 'fwd20'];`

Frontend testing: create `web/mock/volume.json` with ~6 synthetic rows that
exercise every column (mix of HVQ/HVY/HVE, accum/distrib, a null fwd20, an
SMA200 near_ma like the AAPL example), then load `?mock=1#volume` to verify the
tab renders, the tier dropdown filters, sorting works, and the ⓘ tooltips show.
Do NOT write `web/data/volume.json` — that belongs to the engine lane.
