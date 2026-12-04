#!/bin/zsh
# Settled-close refresh for ALL SEVEN markets — 06:15 SGT, Tue–Sat.
#
# WHY THIS TIME (2026-08-02, owner asked for "refresh all markets daily at close
# or open or 15 min after open — pick whatever is best"):
#
# With seven markets across six timezones there is no shared open, and an
# intraday snapshot stamped as a DAILY bar is exactly what the pipeline then has
# to go back and repair. There IS, however, one moment each day when every
# market has a real settled close and none is mid-session:
#
#   Taiwan   closes 13:30 SGT      India   closes 18:00 SGT
#   Japan    closes 14:00 SGT      US/CA   close  04:00 SGT (EDT) / 05:00 (EST)
#   Korea    closes 14:30 SGT      Asia reopens   08:00 SGT
#   HK       closes 16:00 SGT
#
# 06:15 SGT sits in that window all year: >1h after the US/Canada close in both
# DST regimes (enough for the TV scanner's 15-min equity delay to settle), and
# ~1h45 before Tokyo and Seoul reopen. Every bar this run writes is a true close.
#
# Tue–Sat because a US session closing on weekday D lands at 04:00–05:00 SGT on
# D+1 — so Friday's US/Canada close is captured Saturday morning SGT. That also
# fixes a real gap: before this job, Friday's US close was left as the 22:30
# mid-session snapshot until the Monday 12:00 India run repaired it, i.e. the
# public site showed a stale intraday US number all weekend.
#
# HOW IT DIFFERS FROM THE OTHER TWO SCHEDULED JOBS — they are kept, they do
# different work:
#   22:30 SGT  run_all.sh          — US IBKR options must be read IN-SESSION
#                                    (22:30 SGT = 10:30 ET summer / 9:30 winter),
#                                    so that run's US bars are intraday by design.
#   12:00 SGT  run_india_morning   — India in-session refresh + India options.
#   06:15 SGT  THIS               — no options, no IBKR, no Gateway needed:
#                                    just settled bars + every panel engine + publish.
#
# Independently callable; FORCE_RUN=1 bypasses the calendar guard.
set -e
PY="/Library/Frameworks/Python.framework/Versions/3.13/bin/python3"
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"

source "$DIR/pipeline/run_guard.sh"
source "$DIR/pipeline/env.sh"   # SEC_CONTACT etc. — launchd inherits no login env

# WHICH CLOSE ARE WE HERE TO CAPTURE? (rewritten 2026-08-29)
#
# This used to ask `market_calendar.py --check-us` — "is TODAY (UTC) a US
# session" — and then keep a done-marker keyed on the LOCAL date. Both halves
# assumed the host clock was SGT, and the machine has since moved to IST:
#
#   06:15 SGT  = 22:15 UTC the PREVIOUS day -> UTC date is Friday -> guard passes
#   06:15 IST  = 00:45 UTC the SAME day     -> UTC date is Saturday -> guard SKIPS
#
# So every Saturday rung skipped — and Saturday is the rung this whole job exists
# for, the one that captures FRIDAY's close. Friday's US bar was left as the
# 22:30 mid-session snapshot from Friday until Tuesday, which is exactly the gap
# the header above says this job was written to close. Observed 2026-08-29:
# seven Saturday rungs, seven skips, US bars stamped 2026-08-28 holding an
# 11:07-EDT intraday price.
#
# Both questions are now asked on the NEW YORK clock, where the answer does not
# depend on where the laptop is: which US close has settled, and have we already
# captured that SESSION. Keying the marker on the session rather than the local
# date also stops the IST midnight rollover — which falls mid-US-session — from
# re-running work that is already done.
SESSION=$("$PY" "$DIR/pipeline/market_calendar.py" --last-settled-us)
MARKER="$DIR/data/run_state/close_session_${SESSION}.done"

# Retry rungs run every 30 min for three hours after 06:15 (see the plist). This
# is the fast path for all of them: two hours of work must not be repeated.
if [[ "$FORCE_RUN" != "1" && -f "$MARKER" ]]; then
  echo "SKIP: US close for $SESSION is already captured — $(cat "$MARKER")"
  echo "      Re-run anyway with FORCE_RUN=1 $0"
  exit 0
fi

# Everything below needs the TradingView scanner. On a sleeping machine launchd
# starts this inside a two-second dark-wake with no DNS, and the first fetch dies
# with "nodename nor servname provided" — which is what killed the 2026-08-12
# India run and, through it, that day's picks. Wait for the network instead.
if ! net_wait 600 scanner.tradingview.com; then
  echo "SKIP: no network — leaving today to the next retry rung."
  exit 75          # EX_TEMPFAIL: nothing was written, this is not a data failure
fi

# Hold the idle-sleep assertion for this run only (it dies with this PID). A
# deliberate divergence from run_guard.sh's "short jobs only" note, as in
# run_options.sh: without it the Mac slept between stages and the 2026-09-15,
# 09-22 and 10-03 runs stretched to 206-794 min for ~1 h of real work (pmset
# log for 10-03: 558 min asleep). Awake, the run is ~1 h, so the assertion is too.
# It cannot stop lid-shut (clamshell) sleep on battery; that needs AC + lid open.
keep_awake_while_running

# CONSOLIDATION 2026-09-05: this run now also rebuilds Home, runs qa_checks and
# publishes, all of which read the options family. Run 1 (run_options.sh, 04:30)
# can still be live when we start. Wait for its lock rather than reading a
# half-written chain — run_options.sh:88-101 creates data/run_state/options.lock
# atomically and traps it on EXIT, so a live lock means a live fetch.
OPT_LOCK="$DIR/data/run_state/options.lock"
opt_waited=0
while [[ -d "$OPT_LOCK" ]] && (( opt_waited < 2700 )); do
  OLPID=$(cat "$OPT_LOCK/pid" 2>/dev/null || echo "")
  if [[ -z "$OLPID" ]] || ! kill -0 "$OLPID" 2>/dev/null; then
    echo "options lock is stale (pid ${OLPID:-unknown} gone) — proceeding"
    break
  fi
  (( opt_waited == 0 )) && echo "waiting for the options run (pid $OLPID) to finish before rebuilding…"
  sleep 30; opt_waited=$((opt_waited + 30))
done
(( opt_waited >= 2700 )) && echo "WARN: options run still live after 45 min — rebuilding anyway"
(( opt_waited > 0 && opt_waited < 2700 )) && echo "options run cleared after ${opt_waited}s"

# Record the run so the header badge tells the truth about it. Until 2026-08-29
# this job wrote no status at all: it rebuilt thirteen datasets and left
# run_status.json describing the PREVIOUS nightly, so the badge kept counting
# freshly-rebuilt files as stale. --kind close writes the same run_status.json
# the nightly does, because the two rebuild the same board.
START=$(date +%s)
STATUS_PY="$DIR/pipeline/run_status.py"
LOGF="${LOGF:-$DIR/data/cron_close.log}"
"$PY" "$STATUS_PY" --state running --kind close --started-epoch "$START" >/dev/null 2>&1 || true

echo "=== settled-close refresh $(date '+%Y-%m-%d %H:%M %Z') — capturing the $SESSION US close ==="

# New listings / IPOs / index changes first, then bars for anything new, then the
# whole-universe close patch. These are no-ops on a day with no new names.
"$PY" pipeline/fetch_indices.py        || echo "WARN: fetch_indices failed"
"$PY" pipeline/fetch_us_universe.py    || echo "WARN: fetch_us_universe failed"
# ONE sector axis: TradingView's industry strings straddle GICS sectors, so the
# curated overrides are re-applied after every universe rebuild. Idempotent.
"$PY" pipeline/fix_sectors.py          || echo "WARN: fix_sectors failed"
# Nominal GDP per market (World Bank) for the Cap/GDP and Rev/GDP columns.
"$PY" pipeline/gdp.py                  || echo "WARN: gdp failed"
# US fundamentals/valuation snapshot for the Sector Rotation tab's Fundamentals
# toggle. One scanner call (~2s); must follow fetch_us_universe, whose us_scan.json
# supplies the GICS-11 buckets this joins to. Fundamentals move quarterly, so this
# rides the settled-close run only and is deliberately NOT in the intraday job.
"$PY" pipeline/fetch_fundamentals.py || echo "WARN: fetch_fundamentals failed"
"$PY" pipeline/fetch_valuation.py || echo "WARN: fetch_valuation failed"
# Per-face browser shards (2026-10-19, assessment Wave B2): fundamentals_face / valuation_face / valuation_scan — the
# keys the web files name, field-for-field equal to the full files (--check); the full files stay for pipeline readers.
"$PY" pipeline/build_face_shards.py       || echo "WARN: build_face_shards failed"
# Fundamentals/Valuation face shards (2026-10-17): built from the two files above but never
# scheduled, so fundamentals_face / valuation_face / valuation_scan sat a session behind.
"$PY" pipeline/build_face_shards.py || echo "WARN: build_face_shards failed"
# Statement history for Competitor Analysis ▸ Financials (2026-10-01): TradingView's _fq_h/_fy_h/_ttm_h
# arrays for the whole universe, ~45 scanner calls, ~90s, → web/data/fin/*.json (256 shards). Statements
# move quarterly, the Street estimates inside daily; a failure keeps yesterday's shards.
# 2026-11-11: US names TradingView no longer serves (takeovers, delistings) get their SEC filings first
# (data/fin_sec.json, companyfacts cached 7 days); fetch_financials keeps last good records and merges these.
"$PY" pipeline/fin_sec_backfill.py || echo "WARN: fin_sec_backfill failed"
"$PY" pipeline/fetch_financials.py || echo "WARN: fetch_financials failed"
# CONSOLIDATION: world cap reads fetch_fundamentals' FX block (run_all.sh:75-80), so it follows it.
"$PY" pipeline/fetch_world_cap.py || echo "WARN: fetch_world_cap failed"
"$PY" pipeline/engine_valuation_models.py || echo "WARN: engine_valuation_models failed"  # ◇ Models — reads valuation.json + fundamentals.json, so it must follow both
"$PY" pipeline/build_asset_floor.py || echo "WARN: build_asset_floor failed"  # ▣ Asset floor face (AF-1) — reads fundamentals + valuation_models (+ rotation.json for 12-1 momentum); stdlib, ~1s
"$PY" pipeline/build_china_access.py || echo "WARN: build_china_access failed"  # 🇨🇳 China access pill (HK / Stock Connect / institutions only) — HKEX eligible lists + dup_lines A+H pairs; keeps the last good file on failure
"$PY" pipeline/build_backlog.py || echo "WARN: build_backlog failed"  # ▤ Backlog sub-tab (2026-10-19) — SEC XBRL frames (cached; only recent quarters re-pulled) + curated ledger -> web/data/backlog.json
"$PY" pipeline/mops_tw.py crawl --budget-s 900 || echo "WARN: mops_tw crawl failed"  # Taiwan filings for the Gap board (2026-11-28) — MOPS quarterly reports, only reports not cached yet (a new season fills over ~3 nights), biggest companies first
"$PY" pipeline/build_growth_gaps.py || echo "WARN: build_growth_gaps failed"  # Earnings ▸ Growth quality + Gap board (2026-11-27, state/GAPS_STATE.md) — SEC XBRL balance-sheet frames (shares backlog_cache) + TV fin shards -> web/data/gaps/; ~170 frame calls first run, then recent quarters only
"$PY" pipeline/build_debt.py nightly --budget-s 600 || echo "WARN: build_debt failed"  # Bonds ▸ Debt & loans (2026-11-12) — SEC XBRL instruments for companies that filed since the last run + 8-K financing events + curated ledger -> web/data/debt/
"$PY" pipeline/backlog_due.py || echo "WARN: backlog_due failed"  # ▤ which ledger rows need research (new quarter reported / 8-K material agreement / private 30 d) -> state/backlog/due.json; no LLM
# fetch_ipo runs in the BACKGROUND (2026-10-14): ~8 min of waiting on 15 public feeds held up every step below it.
# Nothing between here and build_home reads data/ipo/, so it overlaps the fetches and engines; build_ipo (TradingView
# prices -> web/data/ipo.json) runs after the join, just before build_home. Its log is folded into this one there.
"$PY" pipeline/fetch_ipo.py --budget 56 > "$DIR/logs/close_fetch_ipo.log" 2>&1 &
IPO_PID=$!
"$PY" pipeline/ipo_hist_fetch.py --recent 2 > "$DIR/logs/close_ipo_hist.log" 2>&1 &   # ◈ IPO v2 (2026-10-16) — five-year history: refetch this month + last per market into data/ipo_history/ (never fatal)
IPO_HIST_PID=$!
# ◧ ETFs tab (2026-11-03) — BACKGROUND chain beside fetch_ipo: scanner snapshot (~5 s), total-return bars (--update splice,
# ≤4 TradingView sockets, self-capped 15 min since the Asian markets, 2026-11-06: ~8.7k funds) and 200 fund pages (description, top 10, exposures; new funds first, then oldest
# > 28 d; single-instance lock). etf_metrics + build_etf run after the join, beside build_ipo. Never fatal.
# + single-stock funds' stocks (2026-11-03): etf_underlyings.py names the stock each one multiplies (1 scanner
# request), fetch_etf_bars --und splices those stocks' total-return bars (~20 s nightly) -> decay vs the stock.
( "$PY" pipeline/fetch_etf_scan.py && "$PY" pipeline/fetch_etf_bars.py --update --budget-min 15; "$PY" pipeline/etf_underlyings.py && "$PY" pipeline/fetch_etf_bars.py --update --und --budget-min 3; "$PY" pipeline/fetch_etf_profiles.py --budget 200 ) > "$DIR/logs/close_etf.log" 2>&1 &
ETF_PID=$!
# ◈ IPO monitor (2026-10-13) — 15 public feeds into data/ipo/ (~45 requests, per-host gap; always exits 0; a failed feed keeps its last snapshot)
"$PY" pipeline/fetch_intl_universe.py  || echo "WARN: fetch_intl_universe failed"
"$PY" pipeline/fix_sectors.py          || echo "WARN: fix_sectors (intl pass) failed"
"$PY" pipeline/seed_history.py         || echo "WARN: seed_history failed"
"$PY" pipeline/fetch_today_tv.py       || echo "WARN: fetch_today_tv failed or thin (rc=$?)"
# Per-session coverage gate (2026-09-06). The 2026-07-16 US close was never
# written — 614 US names and all 15 benchmarks have no bar for it — and nothing
# said so for seven weeks, while every wide-pivot engine's 200-day windows went
# NaN across the hole (Moonshot's regime gate read breadth 0.44, not ~0.62).
# This compares each trailing session against the median of the 20 before it
# and shouts (WARN here + one banner) when a session sits under 90%. It never
# blocks the run: the engines below still rebuild, and the repair is a targeted
# websocket backfill (tv_ws_history.pull_daily), not a retry of this job.
COV_RC=0
"$PY" pipeline/coverage_check.py || COV_RC=$?
if [[ $COV_RC -ne 0 ]]; then
  echo "WARN: SESSION COVERAGE — coverage_check.py exit $COV_RC (3 = thin session, 2 = store unreadable). See data/run_state/coverage_report.json."
  notify_once "coverage_${SESSION}" "Close refresh" "Thin session in the bar store — see data/run_state/coverage_report.json"
fi
# Reference session calendar (2026-09-30) for QA C24: 45 daily bars of two liquid
# names per region from the TV chart websocket (~25s, anonymous, free), dated in
# each exchange's timezone. coverage_check above and C18 derive sessions from the
# store, so a session missing for a WHOLE market is invisible to them; C24 judges
# the store against this file. Never blocks: a failed pull keeps the old calendar.
"$PY" pipeline/build_session_calendar.py || echo "WARN: build_session_calendar failed"
"$PY" pipeline/tv_ws_history.py --patch-india-macro || echo "WARN: india macro patch failed"
# M-027 shadow 12m ranker (us_ranker.json + forward record); disk only, ~1s. Must run AFTER
# fetch_today_tv appends the session's bars: it dates itself by the newest US bar, so the old
# slot (beside build_asset_floor) always scored one session behind (seen 2026-11-02: 10-29 vs 10-30).
"$PY" pipeline/model_us_ranker.py --score || echo "WARN: model_us_ranker failed"

# CONSOLIDATION 2026-09-05: absorbed from run_all.sh (the 22:30 nightly, retired).
"$PY" pipeline/macro_history.py --append || echo "WARN: macro_history failed"
"$PY" pipeline/fetch_country_macro.py  || echo "WARN: fetch_country_macro failed"
"$PY" pipeline/fetch_commodities.py    || echo "WARN: fetch_commodities failed"
"$PY" pipeline/fetch_crypto.py         || echo "WARN: fetch_crypto failed"

"$PY" pipeline/make_watchlists.py      || echo "WARN: make_watchlists failed"
# US earnings-date ledger (2026-10-16, assessment Wave E2): EDGAR 8-K item 2.02 filings (SEC_CONTACT UA, cached,
# <= 8 req/s) + TV dates -> data/earnings_ledger.parquet and web/data/earnings_calendar.json (watchlist names only,
# paper-only stripped). Incremental: ~70 s / ~300 requests a night. rc 3 = partial (ledger still rebuilt), 2 = SEC blocked.
"$PY" pipeline/build_earnings_ledger.py nightly --budget-s 600 || echo "WARN: earnings_ledger rc=$? (non-fatal)"
# FX swing inputs (Macro insights 2026-09-25, fix:fx lane): trailing settled bars for
# the ATR pairs and the 2Y carry yields, one TV websocket at a time (25 + 77 symbols,
# ~35 s + ~115 s). Without them the FX face blanks ATR/carry after 5 sessions.
"$PY" pipeline/fetch_fx_swing.py --block yields --bars 20 || echo "WARN: fetch_fx_swing yields failed"
"$PY" pipeline/fetch_fx_swing.py --block pairs --bars 20  || echo "WARN: fetch_fx_swing pairs failed"
"$PY" pipeline/engine_fx.py            || echo "WARN: engine_fx failed"
# Cross-asset history store first (2026-10-16): engine_macro's Breadth (two-sided) row reads S5FI from
# data/xasset_history.parquet, which this upsert brings to the latest session (TV bars, <= 80 per child run).
"$PY" pipeline/seed_xasset_history.py --upsert --bars 20 --until-done || echo "WARN: seed_xasset_history upsert failed"
"$PY" pipeline/engine_macro.py         || echo "WARN: engine_macro failed"
# Regime score (2026-10-17): reads the cross-asset store upserted above; was never scheduled.
"$PY" pipeline/model_regime.py --score || echo "WARN: model_regime failed"
# MACRO INSIGHT LAYER (2026-09-25; macro_insights/, MACRO_INSIGHTS_STATE.md). Every
# step is soft: a failure keeps yesterday's feed (the assembler keeps each face's
# last good block, status 'stale') and never fails this run. No IBKR anywhere.
#   1. cross-asset history store: trailing TV bars for every due registry symbol
#      (pipeline/xasset_symbols.json), <= 80 per child run, chained until done.
#   2. base rates: weekly guard inside (re-measures only when > 6 days old or a
#      rule hash is new); BH across all four faces -> data/insights_basetable.json.
#   3. runs the four face engines (gauges/fx/commodities/crypto) and assembles
#      web/data/macro_insights.json (<= 150 KB) + one ledger line per face.
#   (the cross-asset upsert itself now runs BEFORE engine_macro — see above, 2026-10-16 — so the
#    Breadth (two-sided) gauge row reads the current S5FI print instead of yesterday's)
"$PY" pipeline/measure_macro_baserates.py || echo "WARN: measure_macro_baserates failed"
"$PY" pipeline/build_macro_insights.py    || echo "WARN: build_macro_insights failed"
# FINRA short interest (twice-monthly, self-skips when current) feeds engine_rotation's SI columns (2026-10-13)
# and engine_swing's — it must precede BOTH; it used to run after rotation, which kept the old settlement a day longer.
"$PY" pipeline/fetch_short_interest.py || echo "WARN: fetch_short_interest failed"
# Stopped lines (2026-11-11): ask TradingView about lines with no bar for a week that it has not ruled on yet
# (bar_repair dry run — never writes the store); engine_rotation and build_company_packs read the verdicts.
"$PY" pipeline/line_status.py --tv     || echo "WARN: line_status failed"
"$PY" pipeline/engine_rotation.py      || echo "WARN: engine_rotation failed"
# AI compute economics (moved here 2026-11-28): build_compute_econ dates compute.json by rotation.json's
# as_of, so it must follow engine_rotation — run before it, it read the PREVIOUS run's prices and the
# compute feed sat one session behind ("stranded") after every close until catch-up re-ran it.
"$PY" pipeline/build_compute_econ.py || echo "WARN: build_compute_econ failed"  # Competitor Analysis ▸ AI compute (2026-11-24) — curated neocloud ledger (state/compute/ledger.json) + rotation/fundamentals prices -> web/data/compute.json; stdlib, ~1s; keeps the last good file on a missing price feed
"$PY" pipeline/build_landscape.py || echo "WARN: build_landscape failed"  # Sector landscapes (2026-11-30): state/landscapes/*.json + prices + the AI compute reads -> web/data/landscapes.json and web/data/landscape/; after build_compute_econ, whose reads it joins; keeps the last good files on error
"$PY" pipeline/build_case.py || echo "WARN: build_case failed"  # Competitor Analysis ▸ Case (2026-11-30) — state/case/<SYM>.json + TradingView close -> web/data/case/ (live implied read, verdict); stdlib, <1s; keeps last good on error
"$PY" pipeline/build_labs.py || echo "WARN: build_labs failed"  # Competitor Analysis ▸ AI models (2026-11-30) — state/labs/labs.json + live caps -> web/data/labs.json; stdlib; keeps last good on error
"$PY" pipeline/build_commitments.py --budget-s 240 || echo "WARN: build_commitments failed"  # 360° L07 commitments (2026-11-30, DOSSIER_SPEC.md) — SEC XBRL frames: lease, purchase, rent and deposit schedules + amounts -> data/commitments.json; first run ~600 calls (2 min), then recent quarters every third day; checked against cached companyfacts, keeps the last file on a mismatch
"$PY" pipeline/build_dossier.py || echo "WARN: build_dossier failed"  # 360° dossier (2026-11-29, DOSSIER_SPEC.md) — every lens per company from the platform's own data + research lanes -> web/data/dossier/; after build_case/build_labs because it merges web/data/case/
# Return attribution (2026-10-12, assessment Wave C): market/sector/residual split of every name's 1M/3M move
# onto the Markets tab ("Own 1M/3M"). 32 s; reads the same bars + rotation universe, so it sits right behind it.
"$PY" pipeline/engine_attribution.py   || echo "WARN: engine_attribution failed"
# Moves tab (2026-11-19, MOVES_STATE.md): the "why did it move?" quant layer for every name -- 3-stage market/
# sector/industry/own split of the 1W/1M/3M move, size (sigma, own-history percentile), big-move days, valuation
# then vs now, base rates -- plus the validated research dossiers in state/mv/out -> web/data/moves/ (256 shards,
# index.json, co/). ~100 s, ~3.5 GB peak, no network; reads the rotation tape, earnings ledger, valuation history
# and fin shards refreshed above. Never fails the run: a failure keeps the last build.
"$PY" pipeline/build_moves.py          || echo "WARN: build_moves failed -- the Moves tab keeps its last build"
# M-019 realized-vol forecast, SHADOW columns on the Options Scanner (2026-10-16): HAR-RV/EWMA on the bars just
# refreshed, ~5 s; writes web/data/rv_forecast.json + its QLIKE monitor line. Decision D-008 gates promotion.
"$PY" pipeline/model_rv.py --deploy       || echo "WARN: model_rv --deploy failed"
# Macro ▦ grid + 🌐 board aggregates precomputed (2026-10-16, assessment Wave B1): a Python port of the browser
# aggregation (parity-checked cell for cell) so the Macro tab opens from a 445 KB file instead of 43 MB of tapes.
"$PY" pipeline/build_macro_grid.py        || echo "WARN: build_macro_grid failed"
# 📅 Seasonality face (2026-10-23): top up ~40 daily bars per index + FX from TradingView (anonymous socket, <=4
# sockets), then rebuild web/data/seasonality/ (index.json + one daily pack per index). ~35 s; up to ~10 min when
# TV holds a series. Never fails the run (WARN + exit 0, builds from the store). See SEASONALITY_STATE.md.
"$PY" pipeline/build_seasonality.py --append || echo "WARN: build_seasonality failed — the Seasonality face keeps its last build"
# M-026 expected earnings move + crush, SHADOW (2026-10-19): needs the earnings ledger/calendar (above) and the
# rotation tape (sector, size); ~12 s; writes web/data/earnings_moves.json read by the Options Scanner (Earn Mv) and the bell panel.
"$PY" pipeline/model_earnings_move.py --score || echo "WARN: model_earnings_move failed"
# ★ Book — the live IBKR book read against every board (2026-10-19, assessment Wave F2). PRIVATE: data/book_positions.json
# (0600) and web/data/book.json, which build_public.sh/stage_public_data.sh strip. fetch_book makes 3 read-only requests,
# no market data, and steps aside when run_options.sh holds its lock or the Gateway port is closed.
"$PY" pipeline/fetch_book.py              || echo "WARN: fetch_book failed"
"$PY" pipeline/build_book_lens.py         || echo "WARN: build_book_lens failed"
# Price engines in PARALLEL (2026-10-14). run_all.sh measured 2.7x on this block (09-08) with pipeline/run_engine.sh
# under xargs -P — never shell job control, which does nothing in a non-interactive shell (run_all.sh:174). The
# consolidated close job had gone back to one-after-another: ~26 min on 10-14. Two at a time, not run_all's three:
# each engine holds a ~4.5 GB panel once loaded (loads take turns via load_panel's flock), and the IB Gateway now
# keeps up to ~3 GB (4 GB heap) on this 16 GB Mac. ENGINE_JOBS=1 restores the sequential order.
ENGINE_JOBS="${ENGINE_JOBS:-2}"
_par_t0=$SECONDS
printf '%s\n' engine_chartpat engine_ma engine_highlow engine_volume engine_swing engine_candles \
  | PY="$PY" xargs -P "$ENGINE_JOBS" -n 1 "$DIR/pipeline/run_engine.sh"
for _e in engine_chartpat engine_ma engine_highlow engine_volume engine_swing engine_candles; do
  echo "----- ${_e} -----"; tail -25 "$DIR/logs/par_${_e}.log" 2>/dev/null
  _rc=$(awk -F'\t' -v s="$_e" '$2==s{r=$4} END{print r+0}' "$DIR/data/run_timings.tsv")
  [[ "$_rc" != "0" ]] && echo "WARN: ${_e} failed (rc=$_rc) — see logs/par_${_e}.log"
done
echo "price engines: block took $(( SECONDS - _par_t0 ))s wall-clock (${ENGINE_JOBS} at a time)"
# CONSOLIDATION: IBD bars for non-S&P names, via TWS on :4001. Must precede engine_ibd.
"$PY" pipeline/ibd_history.py          || echo "WARN: ibd_history failed"
"$PY" pipeline/engine_ibd.py           || echo "WARN: engine_ibd failed"
"$PY" pipeline/export_model_outputs.py || echo "WARN: export_model_outputs failed"
"$PY" pipeline/sync_model_docs.py     || echo "WARN: sync_model_docs failed"      # model docs -> web/data/mrm_docs/<ID>/ (2026-10-13)
# Drift monitor (2026-10-16, assessment Wave D3): PSI of every Tier 1–3 model's inputs + saved-fit score vs its
# training reference -> web/data/model_monitor.json (47 s). Runs BEFORE the Hub engine so the Hub can read it; the
# card blocks are refreshed on the 1st of the month only (--write-cards edits MODEL_CARD.json files).
if [ "$(date +%d)" = "01" ]; then
  "$PY" pipeline/monitor_psi.py --write-cards || echo "WARN: monitor_psi failed"
else
  "$PY" pipeline/monitor_psi.py               || echo "WARN: monitor_psi failed"
fi
"$PY" pipeline/engine_models.py        || echo "WARN: engine_models failed"
"$PY" pipeline/engine_paper.py         || echo "WARN: engine_paper failed"
# CONSOLIDATION 2026-09-05: absorbed from run_india_morning.sh:50-52. TradingView
# chains, no Gateway. engine_options_india.py:22,102 wants the 15:30 IST close
# SETTLED — 06:15 SGT satisfies that, the old 12:00 SGT slot did not.
if [[ -f "$DIR/pipeline/engine_options_india.py" ]]; then
  "$PY" pipeline/engine_options_india.py || echo "WARN: engine_options_india failed — keeping previous options_india.json"
fi
"$PY" pipeline/make_spark.py           || echo "WARN: make_spark failed"
# Competitor Analysis packs (2026-10-19, load-time wave 2): the slim universe index + symbol buckets the company view
# reads instead of the whole face files; needs every input above (faces, models, spark, bonds, profiles) in place.
"$PY" pipeline/build_company_packs.py  || echo "WARN: build_company_packs failed — the company view falls back to the whole files"
# Home feed (2026-09-03): one ~90KB file the Home tab paints from; rebuilt after every step that moves a source.
# CONSOLIDATION 2026-09-05: absorbed from run_picks.sh (US + IN ladders, retired).
# Both run AFTER every engine above, so the rc=4 "stale inputs" path that the old
# 21:00 / 10:45 ladders kept hitting cannot occur here — the inputs are this run's.
for _mkt in US IN; do
  # `&& … || …` keeps a non-zero exit from tripping `set -e` (line ~37) before the
  # rc=4 / failure handling below can run (found 2026-09-25, PLATFORM_BACKEND_STATE B0).
  "$PY" pipeline/engine_picks.py "--market=$_mkt" && _prc=0 || _prc=$?
  _pdate=$("$PY" pipeline/market_calendar.py --last-settled-us 2>/dev/null || date '+%F')
  if [[ $_prc -eq 4 ]]; then
    echo "WARN: engine_picks $_mkt — STALE inputs, no pick logged (unexpected in the merged run)"
    notify_once "picks_${_mkt}_${_pdate}" "Daily Picks" "$_mkt $_pdate: inputs stale, no pick logged"
  elif [[ $_prc -ne 0 ]]; then
    echo "WARN: engine_picks $_mkt failed rc=$_prc"
    notify_once "picks_${_mkt}_${_pdate}" "Daily Picks" "$_mkt $_pdate: engine_picks failed (rc=$_prc)"
  fi
done
wait "$IPO_PID" 2>/dev/null || echo "WARN: fetch_ipo failed"   # background fetch started after build_asset_floor
sed 's/^/  [fetch_ipo] /' "$DIR/logs/close_fetch_ipo.log" 2>/dev/null
"$PY" pipeline/build_ipo.py || echo "WARN: build_ipo failed"  # ◈ IPO monitor — snapshots + TradingView prices -> web/data/ipo.json (refuses to overwrite with <5 rows)
wait "$IPO_HIST_PID" 2>/dev/null || echo "WARN: ipo_hist_fetch failed"
sed 's/^/  [ipo_hist] /' "$DIR/logs/close_ipo_hist.log" 2>/dev/null
"$PY" pipeline/ipo_us_sec_names.py || echo "WARN: ipo_us_sec_names failed"  # ◈ IPO v3 (2026-10-20) — EDGAR former names flag renamed SPACs (cached; only new $10.00 US rows hit SEC)
"$PY" pipeline/build_ipo_history.py || echo "WARN: build_ipo_history failed"  # ◈ IPO v2 — history checkpoints + live feed + TradingView prices -> web/data/ipo_history.json (≤300 new bar pulls)
"$PY" pipeline/ipo_px_fetch.py --recent 5 --max-seconds 300 --overviews 15 || echo "WARN: ipo_px_fetch failed"; "$PY" pipeline/build_ipo_perf.py || echo "WARN: build_ipo_perf failed"  # ◈ IPO v3 (2026-10-20) — aftermarket bars (TradingView, ≤4 sockets, self-capped ~6 min) + Nasdaq terms -> web/data/ipo_perf.json (never fatal)
wait "$ETF_PID" 2>/dev/null || echo "WARN: etf fetch chain failed"   # ◧ ETFs — background chain started beside fetch_ipo
tail -40 "$DIR/logs/close_etf.log" 2>/dev/null | sed 's/^/  [etf] /'
"$PY" pipeline/etf_metrics.py || echo "WARN: etf_metrics failed"   # ◧ ETFs — bars -> data/etf/metrics.json + weekly.parquet (~5 s, ~1.7 GB peak)
"$PY" pipeline/build_etf.py   || echo "WARN: build_etf failed"     # ◧ ETFs — -> web/data/etf.json + etf/p/NN.json + etf/holders.json (~25 s)
# Cross-asset late retry (2026-11-08). The upsert before engine_macro runs while this job's own ETF chain holds up to four
# TradingView sockets; on 11-06 and 11-07 TV banned the IP ("banned by ip"), every child run got 0 rows, and regime.json +
# macro_insights.json stayed a session behind until a hand rerun. The ETF chain has joined by here, so try once more — a
# no-op (~2 s) unless the upsert gave up. rc 10 = new rows landed: rebuild its readers; build_home below picks them up.
XR_RC=0
"$PY" pipeline/seed_xasset_history.py --late-retry --bars 20 || XR_RC=$?
if [[ $XR_RC -eq 10 ]]; then
  echo "cross-asset late retry landed new rows — rebuilding engine_macro, regime, macro insights"
  "$PY" pipeline/engine_macro.py         || echo "WARN: engine_macro (late retry) failed"
  "$PY" pipeline/model_regime.py --score || echo "WARN: model_regime (late retry) failed"
  "$PY" pipeline/build_macro_insights.py || echo "WARN: build_macro_insights (late retry) failed"
fi
"$PY" pipeline/build_home.py           || echo "WARN: build_home failed"
# Tutorial cast (2026-10-13): the tours quote real numbers for their cast of companies; no job
# rebuilt the file, so it sat in the badge's BEHIND list from 10-08. Reads tonight's rotation /
# fundamentals / valuation, ~56 KB, idempotent.
"$PY" tutorials/build_cast.py          || echo "WARN: build_cast failed"

"$PY" "$STATUS_PY" --state auto --kind close --started-epoch "$START" \
    --rc 0 --log "$LOGF" >/dev/null 2>&1 || true

# Data-consistency gate (2026-09-04) — same suite, same rule as run_all.sh: a
# blocking RED keeps deploy_public.sh below from running (bad data must not
# reach the public site) but never stops this script — the marker still gets
# written and the retry rungs still stand down below, because every dataset
# above was already rebuilt regardless of the QA verdict.
# --publish-gate (2026-10-01): only a RED that means WRONG values blocks;
# qa_checks.PUBLISH_ADVISORY lists the ones that do not (staleness, thin
# coverage, null-rate drift). Before that, the options family going stale on
# 09-15 blocked every publish from 09-23 to 10-01 and froze the public site at
# its last hand-publish, silently. A block now also pushes one phone alert per
# session. See DATA_CONSISTENCY_FINDINGS.md.
QA_RC=0
"$PY" pipeline/qa_checks.py --publish-gate || QA_RC=$?
# The status record above was written BEFORE this QA pass, so its `dates` carried
# yesterday's qa_report stamp and the badge aged the report one session behind
# every morning (2026-09-16). Re-read the file dates now, gate verdict or not.
"$PY" "$STATUS_PY" --refresh-dates >/dev/null 2>&1 || true
if [[ $QA_RC -ne 0 ]]; then
  QA_BLOCK=$("$PY" -c "import json; g = json.load(open('$DIR/web/data/qa_report.json'))['summary'].get('gate', {}); print(' '.join(g.get('blocking_red', [])))" 2>/dev/null)
  echo "WARN: QA publish gate BLOCK (blocking RED: ${QA_BLOCK:-see qa_report.json}; qa_checks.py exit $QA_RC) — publish BLOCKED this run. See web/data/qa_report.json."
  notify_once "publish_blocked_${SESSION}" "Publish blocked" "Close run $SESSION: QA gate BLOCK (${QA_BLOCK:-see qa_report.json}) — the public site stays at its last version until a clean run or a hand publish."
else
  # Standing directive: publish when a rebuild finishes and QA is clean.
  # STRICT: a failed publish exits non-zero instead of a quiet "done", and the
  # notify_once push reaches the phone (2026-09-25).
  PUBLISH_STRICT=1 "$DIR/deploy_public.sh" || {
    echo "WARN: public deploy step errored — last live snapshot stays up"
    notify_once "publish_close_${SESSION}" "Publish failed" "Close run $SESSION: deploy_public.sh failed — the site stays at its last version. See logs."
  }
fi

# Alerts (2026-09-25, owner chose ntfy): crossings since the last committed run
# become ONE grouped phone push; paper-book-only symbols never leave the Mac
# (pipeline/alerts.py HARD SAFETY CONTRACT). Runs whatever the QA verdict: the
# qa_red / freshness rules are how a new red reaches the phone.
"$PY" pipeline/alerts.py --commit --sink ntfy || echo "WARN: alerts.py failed"
# In-app alert feed (2026-10-13): the ledger alerts.py just appended to -> web/data/alerts_feed.json.
# No job ran this, so the feed sat at 10-09 in the badge's BEHIND list. It follows alerts.py by
# construction, which is after the publish above — so re-read the file dates for the local badge.
"$PY" pipeline/export_alerts.py        || echo "WARN: export_alerts failed"
"$PY" "$STATUS_PY" --refresh-dates >/dev/null 2>&1 || true
# The publish above snapshotted the badge record BEFORE this export, so the public badge showed
# alerts_feed one session behind every morning (seen 2026-10-14). Re-publish the record alone —
# only when the gate let the data out, so the badge never claims dates the site does not hold.
if [[ $QA_RC -eq 0 ]]; then
  "$DIR/deploy_public.sh" --status-only || echo "WARN: status re-publish errored — public badge may lag one run"
fi

# Reaching here means every engine ran (individual steps are soft-warns by design),
# so the day is done and the retry rungs can stand down.
mkdir -p "$DIR/data/run_state"
echo "$(date '+%Y-%m-%d %H:%M:%S') settled-close refresh completed for the $SESSION US close" > "$MARKER"
mark_job_done close "settled-close refresh completed ($SESSION close)"

# Options catch-up (2026-10-17). The options board is dated by the panel this job just
# rolled, and every options rung (23:35 / 04:30 / 05:30) fires BEFORE it — so on its own
# the family always lands one session behind and needs someone to re-run it by hand
# (10-16 07:51 was exactly that). If the board is now older than the panel, run the
# options job here, synchronously: launchd reaps a detached child when this job exits.
# run_options.sh carries its own Gateway gate, lock, floors, TV fallback and publish.
# CLOSE_KICKS_OPTIONS=0 turns it off.
if [[ "${CLOSE_KICKS_OPTIONS:-1}" == "1" ]]; then
  read OPT_ASOF PANEL_ASOF < <("$PY" -c '
import json, sys
d = sys.argv[1]
f = lambda p: str(json.load(open(p)).get("as_of", ""))[:10] or "-"
print(f(f"{d}/web/data/options.json"), f(f"{d}/data/meta.json"))' "$DIR" 2>/dev/null || echo "- -")
  if [[ "$OPT_ASOF" != "-" && "$PANEL_ASOF" != "-" && "$OPT_ASOF" < "$PANEL_ASOF" ]]; then
    # A watchdog-fired walk may still hold the lock; run_options.sh would just SKIP on it.
    kick_waited=0
    while [[ -d "$OPT_LOCK" ]] && kill -0 "$(cat "$OPT_LOCK/pid" 2>/dev/null || echo 0)" 2>/dev/null && (( kick_waited < 5400 )); do
      sleep 60; kick_waited=$((kick_waited + 60))
    done
    echo "options board $OPT_ASOF < panel $PANEL_ASOF — running run_options.sh now (waited ${kick_waited}s for the lock)"
    FORCE_RUN=1 /bin/zsh "$DIR/run_options.sh" >> "$DIR/data/cron_options.log" 2>&1 \
      && echo "options catch-up: rc=0" || echo "WARN: options catch-up rc=$? — see data/cron_options.log"
  fi
fi
echo "=== settled-close refresh done ==="
