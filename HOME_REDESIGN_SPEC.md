# Home tab redesign — "Today" cockpit spec (Lane L3)

Written 2026-09-01 against the live tape (`web/data/*.json`, engines as_of
2026-08-31, `run_status.json` latest = 2026-08-31) and `web/app.js` @ 12,381
lines. Every number below was measured with python over the live JSONs today,
not quoted from docs. READ-ONLY lane: nothing has been changed; this file is
the only artifact.

Owner's complaint: *"home just gives me a summary, no actionable insights,
data is too cluttered."*

---

## Verdict up front

**The Home page is an inventory, not an answer.** It loads ~59MB across 9
sources to paint 9 cards of top-8 lists, puts 17 buttons on screen before the
first data row, and never says "these are the N rows worth your attention
today." Worse, the flagship card is currently self-defeating: **the Levels
card ("the one confirmed edge") is ranked so that today's top 8 rows are all
momentum approaches — the kind the card's own tooltip says "breaks ~85%
mechanically" — and zero true tests.** The fix is not another card. It is one
verdict-first "Today" list (≤10 rows, sectioned by evidence band, each row
deep-linking into its tab with the ranking applied), a one-line
diff-vs-yesterday strip, and demoting everything else behind toggles.
No new predictive model is proposed, so no new edge-lab run is required —
every stat surfaced already carries its family's validation status.

---

## 1. Measured state of the page (2026-09-01)

Structure (all cites `web/app.js`): `renderHome` :9185, bands `HOME_BANDS`
:9168, cards `hcLevels` :8985 / `hcOptions` :9062 / `hcGap` :3688 / `hcSwing`
:8965 / `hcStructures` :9008 / `hcClimaxes` :9041 / `hcEma` :8940 /
`hcStretched` :9085 / `hcConfluence` :8908, signal chips `hcSignals` :8877,
guide `GUIDE_STEPS` :9107 + `guideHtml` :9126, regime `macroTopHtml` :5189.

Live tape, liquidity-gated at `DEFAULT_VAL` $50M (:9260), `hcPass` (:8749):

| family | live rows | of which card-relevant |
|---|---|---|
| highlow | 213 | 147 true tests, 66 momentum; **top-8 by `strength` = 8/8 momentum, 0 true tests** |
| options | 2,197 non-illiquid | vol-regime cells: `sell_premium` 41, `long_premium` 4, `pre_earnings_iv` 47, neutral 2,105; `straddle_edge` non-null only **47** (post-wedge partial walk), `vrp` 510 |
| gap | 30 | reversal **3**, fade 2, in_play 24, too_deep 1; `tradeable:false` right now (session `open`) |
| swing | 2,107 | 586 live setups (coiled 278 / pullback 138 / oversold 87 / breakout 83) |
| chartpat | 511 | forming 287, breakout 224 |
| volume | 155 climaxes ≤5d | HVQ 89 / HVY 42 / HVE 24 |
| ma | 2,561 live signals | env `new_count` 1,908 / `expired_count` 1,913 (whole-set only, :8887); 178 symbols with EMA cross ≤2d |
| candles | 336 | descriptor only |

Clutter, measured: **17 interactive controls before the first card** (9 guide
buttons incl. Hide, 1 `wl-pick`, 7 `hc-sig` chips), plus a 7-item regime strip;
~230 clickables page-total (9 cards × ~26: 8 rows × star/＋/link + footer).
Payload to paint Home: `HOME_SOURCES` (:8742) loads all nine files —
ma.json **24MB** + volume.json **25MB** + swing 4.7MB + options 2.4MB +
chartpat 1.6MB + candles 824KB + highlow 588KB + macro 68KB + gap 20KB ≈
**59MB**, though the two giants feed only an 8-row card each.

Cross-family ranking: none, deliberately (constraint (a)); deep-links: none —
`switchTab` :11474 writes a bare `#tab` (:11494) and the boot router :12362 /
`hashchange` :12145 route on the bare name only (`paperEncTakeUrlKey` :382 is
the sole hash-param consumer). Diff-vs-yesterday: only MA's +new/−expired.

**Stale claim found in passing:** `hcSwing`'s tip (:8966) still sells the
score decile as "backtested up-rate … 51.8–56.9%" while `PLAYBOOK.swing`
(:4886) records the edge-lab OOS sign-flip (−1.14pp train vs +2.51pp test,
p=0.48). The Home tip must be downgraded to "organizing heuristic" wording.

---

## 2. The "Today" list (the redesign's centerpiece)

One full-width card, first thing under the brief line, built by a new
`hcToday()`. **≤10 rows, sectioned by evidence band** (constraint (b): only
levels / vol-regime / gap may sit in the ★ Measured section; between-family
order is band order only, never a blended score — constraint (a)).

Row anatomy: `SYM · family chip · family's own ranking stat · measured base
rate · one-line why · →` (the → is the deep-link, §3). Alert dot ◦ reserved at
row end (§6). Rows reuse `hcSymTd` :8843.

Per-family selection rules (all behind `hcPass`):

| # | family | gate | rank by | N | base-rate column | empty-state line |
|---|---|---|---|---|---|---|
| 1 | Levels | **true tests only** — `(high & approach='below') or (low & approach='above')`, the exact predicate already in `hcLevels` :8993 | `strength` desc | 3 | `up10` (measured drift of similar events) | "Levels: no true tests today — N momentum approaches excluded." |
| 2 | Options vol-regime | `strategy==='sell_premium'` (audited cell: VRP>8 & RV%ile>60, `engine_options_audit.py` :212) | `vrp` desc | 2 | cell verdict + PROVISIONAL tag | "Options: no name clears the sell-premium cell." |
| 3 | Options long-vol | `strategy==='long_premium'` (edge>1.05 & VRP<2) | `straddle_edge` desc | 1 | same | (fold into row 2's empty-state) |
| 4 | Gap reversal | `bucket==='reversal'` only (the one 2-s.e. setup, +1.14±0.44pp; `GAP_BUCKET` :3638) | `gap_atr` desc | 2 | +1.14pp vs SPY, n=8,642 | "Gaps: nothing in the reversal band." + reuse the `env.tradeable` session warning :3701 |
| 5 | Swing (Scan section) | live setup | `score` desc | 1 | **none — labelled "heuristic, no OOS edge"** | omit row |
| 6 | Structure (Scan) | `status==='forming'` | \|`dist_trigger_atr`\| asc (nearest trigger) | 1 | none — "geometry only, 0/36" | omit row |
| 7 | Climax (Scan) | `days_ago<=5`, tier HVE/HVY only | `days_ago` asc then `dol_vol` desc | 1 | `pool_up20` | omit row |

Cap arithmetic: ★ Measured ≤8 (3+2+1+2), Scan ≤3, trimmed from the bottom
(Scan first) to hold ≤10. Measured today this yields 3 levels + 3 options
(2 sell + 1 long) + 2 gap + 3 scan = 11 → 10 after trimming the climax row.
Whole-card empty-state (never seen on today's tape, all families empty):
"Nothing passes any measured gate today — the tabs below still carry the full
scan." The card honours the Home universe selector except the gap section
(US-premarket by construction — same carve-out and comment as :3693).

Why-lines are templated from row fields, one per family, e.g. levels:
`"testing its 250d high from below — model 87% break in 10d"`; gap:
`"−4.1% gap, 1.8 ATRs, intact trend (>200d, RS 72)"`. No free text.

**Fixes the flagship bug**: with the true-test gate, today's levels top-3 is
9503.T 87.5 / ESTC 86.6 / 0939.HK 86.2 (all real tests) instead of eight
momentum rows. The existing `hcLevels` card should adopt the same
`true tests first` ordering (sort key: `trueTest desc, strength desc`) — one
line changed at :8990.

---

## 3. URL-state deep-links (Wave A, prerequisite)

Schema: `#<tab>?<k>=<v>&…&sort=<key>.<asc|desc>` with `k` ∈ `q` (search),
`wl`, `sig` (signal), `sec` (sector), `dir`, `status`, `rvol`, `val` — i.e.
exactly `FILTER_KEYS` :9282 minus stack (rare) with short aliases;
URL-encoded values. Column funnels (`state.colFilters`, Sets/ranges) are
**out of scope** — they don't round-trip through a string cheaply.

Exact changes (~60 lines total):

1. New `parseHash()` — splits `location.hash` at the first `?`, returns
   `{tab, params}`. `paperEncTakeUrlKey` :382 is untouched (its regex already
   matches `[#&?]pb=` and runs first at boot :12361).
2. Boot :12362 → `const h = parseHash(); switchTab(TABS[h.tab] ? h.tab :
   'home', h.params)`. Same two-line change in the `hashchange` listener
   :12145.
3. `switchTab(tab, params)` :11474 — after the filter swap-in at :11487 and
   before `render()`: if `params`, merge the aliased keys into
   `state.filters` (already aliased to `state.tabFilters[tab]`, see :11510),
   coerce `rvol`/`val` to Number, validate `sort.key` via `sortColOf` :9871,
   then `state.sort[tab] = {key, dir}`, then `syncFilterInputs()`. The
   existing hash write :11494 then scrubs back to bare `#tab` — deep-links
   are one-shot reads, the clean-hash behaviour and filter persistence
   (`saveTabFilters` :9330) are preserved, and nothing new is serialized on
   every filter change.
4. Home wiring: the delegated handler :11557 currently reads
   `go.dataset.tab`; extend it to prefer `go.dataset.link` (a full
   `#tab?…` string) → `location.hash = link` (the `hashchange` listener does
   the rest). Today-list rows carry e.g.
   `data-link="#highlow?q=ESTC&sort=strength.desc"` (row) and section
   headers `#options?sig=sell_premium&sort=vrp.desc` (family view, applied
   because `sig` maps to `f.signal` → `tabCfg.signalField` at :9841).

---

## 4. Diff-vs-yesterday strip

What already carries history: `ma.json` env `new_count`/`expired_count`
(whole-set only); `picks.json` rows carry `pick_date` (62 rows over 20 dates,
2026-07-29..09-01 — "new picks today" is derivable client-side);
`options_picks.json` rows carry `as_of` (08-14..08-31); pipeline-side,
`data/chain_history/<date>.parquet`. Everything else (highlow, swing, volume,
options, gap, macro regime) is a single-day snapshot — no client can diff it
without yesterday's 24MB file.

**Storage decision: a tiny pipeline-written digest, NOT localStorage.**
localStorage is per-browser (owner reviews at localhost:8799 *and* the public
mirror), empty on first visit, and records visit-time rather than session
boundaries. Instead: new `pipeline/home_digest.py`, run in the `run_all.sh` /
`run_close_refresh.sh` tail next to `run_status.py`. It reads the fresh JSONs,
rotates its previous output to `prev`, and writes
`web/data/home_digest.json` (~5–10KB):
`{as_of, prev_as_of, regime, sets:{levels_tt_top10, sellprem, longprem,
gap_rev, picks_today}, counts:{…}, diff:{entered:{…}, left:{…},
regime_change}}` — the diff is computed pipeline-side against its own prior
file, so the client just renders it. Falls back to hidden when absent
(public mirror lag, first run).

The 5 diffs worth a chip (one line under the brief, each chip deep-links):

1. **Regime flip** — `risk_on → risk_off/neutral` (today: risk_on; only shown
   on change — it re-colors every other verdict).
2. **Levels true-test entries/exits** — names entering / leaving the
   true-test top-10 (`sets.levels_tt_top10` delta).
3. **Vol-regime cell turnover** — names entering / leaving `sell_premium`
   (41-name set today) + any `long_premium` appearance (4 today; rare = news).
4. **New picks called last evening** — `picks.json` rows with
   `pick_date == max` (client-derivable already; chip → `#picks?sort=pick_date.desc`).
5. **MA +new/−expired** — already computed at :8887; **moves out of the
   header strip into this chip** (whole-set caveat kept in its tip).

---

## 5. De-clutter plan (target: <15 interactive *controls* above the fold)

"Controls" = buttons/toggles/selectors; data-row links are content. Today: 17
controls before the first card. After: ≤10 (1 wl-pick + 1 "?" + 1 regime
expand + ≤5 diff chips + 2 band toggles visible).

| change | exact touch points |
|---|---|
| **Guide behind "?"** — collapsed default for returning users; the collapsed branch already exists (:9127, styles.css :937). New default: returning = has saved filters | `state.guideHidden` init :9385 → `localStorage.getItem('dash-guide')==='1' \|\| (localStorage.getItem('dash-guide')===null && localStorage.getItem('dash-filters')!==null)`; collapsed label shrinks to a `?` chip in `guideHtml` :9128; toggle handler :11731 unchanged |
| **Signal chips folded into band headers** — the 7-chip `hcSignals` strip leaves `home-head` (:9220); Scan band header shows "swing 586 · structures 511 · climaxes 155 · MA 2,561 · EMA 178 · candles 336" as plain-text counts (click = tab) | `hcSignals` :8877 refactored to `bandCounts(id)`; `homeSections` :9176 injects into `.hb-head`; styles.css `.hc-sigs` :1036, `.hb-head` :2134 |
| **Regime strip to one line** — chip + note + `▸` expand; expanded = current 5 items. Macro tab keeps the full strip | new `hcRegimeLine()` wrapping `macroTopHtml` :5189 (do not edit it — the macro tab shares it); called from `renderHome` :9196; expand state session-only |
| **Scan band collapsed by default, Context behind a toggle** | `HOME_BANDS` :9168 gains `startOpen` per band `[true,false,false]`; `homeSections` :9176 renders a header-only band when closed; persisted `localStorage 'dash-homebands'`; new `state.homeBands` beside :9349 |
| **Lazy-load collapsed bands' sources** — the real payload win: `ensureHomeData` :8755 currently fetches all nine files; fetch only the open bands' sources (`highlow, options, gap, macro` + digest ≈ **3.1MB**) and pull `ma/volume/swing/chartpat/candles` (~56MB) on first expand | `ensureHomeData` takes the open-band source list; `HOME_SOURCES` :8742 split per band; expand handler calls it again |
| **Today card + diff strip land above the bands** | `renderHome` :9217-9222 composition; cache-busters bumped: `index.html` :200 `app.js?v=302` and :12 `styles.css?v=134` (house rule) |

Also in passing: fix the stale swing tip :8966 (§1) and re-order `hcLevels`
:8990 true-tests-first (§2).

---

## 6. Alert hooks (design only — engine is Wave C)

Where the armed state lives: a right-edge dot column on every Today row and
on the three measured-family cards (`hcCard` :8859 gains an optional
`alertKey` per row). States: `○` unarmed → click → `●` armed (Wave C adds
`▲` fired). Store: `localStorage 'dash-alerts'` =
`{ "<family>:<symbol>:<cond>": {armed_at, params} }`, e.g.
`hl:ESTC:break`, `opt:SNOW:vrp_gt_8`, `gap:*:reversal_live`. Conditions are
**family stats only** — an alert can only fire on a number its family already
validated, so alerts inherit validation and need no new model. Wave C engine
reads an exported `alerts.json` (localhost book-style probe, same pattern as
`paperInitBook` :12367); until then the dot is a bookmark, and its tooltip
says so.

---

## 7. Wireframe

```
┌ Daily brief · [S&P 500 ▾] · $50M gate · as of 2026-08-31 · [?]            ┐
│ Δ yesterday: [REGIME risk_on] [+2/−1 level tests] [+3 sell-prem] [2 picks]│
│ RISK-ON — SPY>200d, VIX subdued · ▸ detail                                │
├───────────────────────── TODAY — ranked within family ────────────────────┤
│ ★ MEASURED                                                                │
│  9503.T   Level  test 100d-high   break 87%   up10 51%    "…why"    → ○   │
│  ESTC     Level  test 250d-high   break 87%   up10 52%    "…why"    → ○   │
│  0939.HK  Level  test ath-high    break 86%   up10 52%    "…why"    → ○   │
│  SNOW     Opt    sell-prem cell   VRP +34     PROVISIONAL "…why"    → ○   │
│  FPS      Opt    sell-prem cell   VRP +32     PROVISIONAL "…why"    → ○   │
│  BE       Opt    long-prem cell   edge 1.41   PROVISIONAL "…why"    → ○   │
│  XYZ      Gap    reversal −4.1%   1.8 ATR     +1.14pp     "…why"    → ○   │
│ SCAN (no forward base rate)                                               │
│  ABC      Swing  score 8.2 (heuristic) · DEF Struct 0.2 ATR to trigger →  │
├ ▸ Scan — 586 swing · 511 structures · 155 climaxes · 178 EMA  [collapsed] ┤
├ ▸ Context — macro stretch · overlap                           [collapsed] ┤
└───────────────────────────────────────────────────────────────────────────┘
```

## 8. Build plan (1–2 sessions, ordered)

Session 1 — `touch .deploy-hold` FIRST (public mirror frozen; nightly
auto-publish honours it), then: (1) Wave A URL-state (§3); (2) `hcToday()` +
levels re-order + swing tip fix (§2); (3) guide/chips/regime de-clutter rows
1–3 of §5; (4) bump `?v=`; owner reviews at **localhost:8799**.
Session 2: (5) band collapse + lazy sources; (6) `pipeline/home_digest.py` +
diff strip (test by running it twice against two dated snapshots); (7) alert
dots + store; (8) `?v=` bump, localhost review, then owner's explicit
"publish" lifts `.deploy-hold`. Rollback = git revert of app.js/styles.css +
`?v=` bump; the digest file is additive and ignored by old clients.

## 9. ADOPT / REJECT

**ADOPT**: verdict-first ≤10-row Today list, sectioned by evidence band ·
within-family ranking on each family's own validated stat · true-test gate on
levels (top-8 today was 8/8 momentum) · vol-regime cell gates as published
(`sell_premium` VRP>8 & RV%ile>60, PROVISIONAL label kept) · gap
reversal-bucket-only rows · pipeline-written `home_digest.json` for diffs ·
one-shot URL deep-links, hash scrubbed after apply · lazy per-band loading
(59MB → 3.1MB first paint) · alert dots as bookmarks until Wave C.

**REJECT**: any blended cross-family conviction score — measured worse,
49.1% vs 54.0% up10 (:8908) · confluence-as-confirmation (correlated
evidence; 0/36 chartpat, 0/15 candle) · swing decile base rates on Home
(edge-lab OOS sign-flip; heuristic label only) · raw-`strength` ordering that
floats momentum approaches to the top of the "confirmed edge" card ·
localStorage as the diff store (per-browser, first-visit-blind) ·
client-side diffing of full JSONs (needs yesterday's 24MB ma.json) ·
serializing every filter change into the URL (scope creep; breaks the
clean-hash design) · column-funnel state in the hash (Sets/ranges) · new
cards of any kind.

**Validation routes** (house rule — every proposed model): this spec proposes
**zero new predictive models**. Levels strength = already validated; gap
reversal = +1.14±0.44, n=8,642, validated; vol-regime cells = PROVISIONAL
(full-coverage re-audit after tonight's complete ladder, per
ASSESSMENT_STATE 0.4) and labelled so on every row; swing/structure/climax
rows carry an explicit no-edge label. Any future learned row-ranker or alert
threshold goes through edge-lab standard first: chronological train/test
from 2000, date-clustered inference, BH correction — before it touches Home.
