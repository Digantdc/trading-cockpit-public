#!/bin/zsh
# Nightly refresh: patch today's bars, run all engines.
# Usage: ./run_all.sh [--skip-fetch] [--skip-options]
# Data policy (2026-07-06): TradingView + IBKR ONLY. yfinance stages exist as
# emergency fallback behind ALLOW_YF=1 and never run by default.
set -e
PY="/Library/Frameworks/Python.framework/Versions/3.13/bin/python3"
DIR="$(cd "$(dirname "$0")" && pwd)"

source "$DIR/pipeline/env.sh"   # SEC_CONTACT etc. — launchd inherits no login env

# Market-closed guard (2026-07-19). The launchd agent fires 22:30 every day,
# weekends included, and the run used to stamp live quotes with today's date --
# forging Sat/Sun "closes" into the FX and macro history. Weekends shut every
# venue, so there is nothing to collect: skip. US holidays deliberately still
# run, because Asia and CME futures trade and half this universe is Asian --
# the per-engine session gate suppresses the US stamps on those days.
# FORCE_RUN=1 overrides (backfills, manual re-runs, debugging).
if [[ "$FORCE_RUN" != "1" ]] && ! "$PY" "$DIR/pipeline/market_calendar.py" --check; then
  echo "SKIP: market closed — $("$PY" "$DIR/pipeline/market_calendar.py" --why). No datasets touched."
  echo "      Re-run anyway with: FORCE_RUN=1 $0 $*"
  exit 0
fi

# ---- PER-STAGE TIMING (W1-3, 2026-09-04) -----------------------------------
# The 2026-09-03 nightly ran 197 minutes and then failed, and nobody could say
# which stage owned those minutes, because the script timed nothing. A budget
# imposed without that answer would just be a guess, so this measures first:
# every stage is wrapped, its elapsed seconds and exit code are appended to
# data/run_timings.tsv, and anything over STEP_BUDGET is called out as it
# happens. Deliberately does NOT kill a slow stage — several writers here are
# not atomic, and a half-written envelope is worse than a long run. Once a few
# nights of timings exist, the real offender can be time-boxed on evidence.
STEP_LOG="$DIR/data/run_timings.tsv"
STEP_BUDGET="${STEP_BUDGET:-600}"          # seconds; a stage over this is flagged
RUN_T0=$SECONDS
[[ -f "$STEP_LOG" ]] || printf 'utc\tstage\tseconds\trc\n' > "$STEP_LOG"
step() {
  local label="$1"; shift
  local t0=$SECONDS rc=0
  # `if` around the call so `set -e` does not abort here — the caller's own
  # `|| echo WARN` (or lack of one) keeps deciding what a failure means.
  if "$@"; then rc=0; else rc=$?; fi
  local el=$(( SECONDS - t0 ))
  printf '%s\t%s\t%d\t%d\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$label" "$el" "$rc" >> "$STEP_LOG"
  if [[ $el -ge $STEP_BUDGET ]]; then
    echo "  SLOW: $label took ${el}s (over the ${STEP_BUDGET}s stage budget)"
  fi
  return $rc
}

if [[ "$*" != *--skip-fetch* ]]; then
  if [[ "$ALLOW_YF" == "1" ]]; then
    step fetch_data "$PY" "$DIR/pipeline/fetch_data.py"        # legacy yfinance full fetch
    step fetch_extras "$PY" "$DIR/pipeline/fetch_extras.py"      # legacy yfinance watchlist fetch
  fi
  step fetch_indices "$PY" "$DIR/pipeline/fetch_indices.py" || echo "WARN: fetch_indices failed"  # wiki lists, not Yahoo
  # Whole US-listed tape (2026-08-02). MUST run after fetch_indices, which rewrites
  # asia_indices.json from its own job list and would otherwise drop US_Listed/US_ADR.
  # Picks up new listings, IPOs and ADRs; seed_history then backfills their bars so
  # they reach Sector Rotation. Both are no-ops on a day with no new names.
  step fetch_us_universe "$PY" "$DIR/pipeline/fetch_us_universe.py"   || echo "WARN: fetch_us_universe failed"
  # ONE sector axis for the whole platform. universe.csv derives GICS-11 from
  # TradingView's coarser industry strings, and several of those straddle two or
  # three GICS sectors -- "Internet Software/Services" alone filed Eternal, Info
  # Edge, PB Fintech, CRISIL, Spotify, Reddit, Pinterest and Zillow as
  # Information Technology. Idempotent, so it is safe wherever it runs.
  step fix_sectors "$PY" "$DIR/pipeline/fix_sectors.py" || echo "WARN: fix_sectors failed"
  # Nominal GDP per market (World Bank, free, no key) -- the denominator behind
  # the Cap/GDP and Rev/GDP columns on the sector boards. Cached; a failure just
  # leaves those two columns blank.
  step gdp "$PY" "$DIR/pipeline/gdp.py" || echo "WARN: gdp failed"
  step fetch_fundamentals "$PY" "$DIR/pipeline/fetch_fundamentals.py" || echo "WARN: fetch_fundamentals failed"  # ▦ Fundamentals toggle — one scanner call PER MARKET (8), needs us_scan.json + tv_symbol_map.json above
  step fetch_valuation "$PY" "$DIR/pipeline/fetch_valuation.py" || echo "WARN: fetch_valuation failed"  # rotation tab's ◆ Capital toggle (scanner + SEC XBRL frames; SEC half is cached and annual)
  step build_face_shards "$PY" "$DIR/pipeline/build_face_shards.py" || echo "WARN: build_face_shards failed"  # fundamentals/valuation face shards (2026-10-17: was unscheduled)
  # World % and Coverage on the Countries board. Runs AFTER fetch_fundamentals
  # because it reads that file's FX block, so both halves of the coverage ratio
  # are converted at one rate. ~50 global pages + 20 per-market calls; the whole
  # world total moves by fractions of a percent day to day, so a failure here
  # leaves yesterday's file in place and blanks two columns rather than the tab.
  # WORLD CAP IS A WEEKLY NUMBER PAYING A NIGHTLY PRICE (2026-09-05). The first
  # instrumented nightly measured this stage at 8,497s — 2.4 hours, 25% of the
  # whole run, second only to a stalled fetch_valuation. That cost is structural
  # rather than a blip: it paginates ~50 global pages plus 20 per-market calls
  # across 29,955 companies, and it will pay it again every night.
  # What it buys moves fractions of a percent: $173.19T on 2026-09-02 against
  # $174.1T on 09-05, +0.5% in three days, which is what the comment above
  # already said. Two columns on one board are not worth 2.4 hours a night at
  # that refresh rate, so it runs when the file is older than a week (or absent)
  # and is skipped otherwise. WORLD_CAP_FORCE=1 runs it regardless.
  # The failure mode is unchanged: a skip, like a failure, leaves yesterday's
  # file in place, and every consumer already tolerates that.
  _wc="$DIR/web/data/world_cap.json"
  _wc_age_d=$(( ( $(date +%s) - $(stat -f %m "$_wc" 2>/dev/null || echo 0) ) / 86400 ))
  if [[ "${WORLD_CAP_FORCE:-0}" == "1" || ! -f "$_wc" || $_wc_age_d -ge ${WORLD_CAP_MAX_AGE_D:-7} ]]; then
    step fetch_world_cap "$PY" "$DIR/pipeline/fetch_world_cap.py" || echo "WARN: fetch_world_cap failed"
  else
    echo "  world_cap.json is ${_wc_age_d}d old (< ${WORLD_CAP_MAX_AGE_D:-7}d) — skipping the 2.4h refresh; WORLD_CAP_FORCE=1 to run it"
  fi
  step engine_valuation_models "$PY" "$DIR/pipeline/engine_valuation_models.py" || echo "WARN: engine_valuation_models failed"  # ◇ Models — reads valuation.json + fundamentals.json, so it must follow both
  step build_asset_floor "$PY" "$DIR/pipeline/build_asset_floor.py" || echo "WARN: build_asset_floor failed"  # ▣ Asset floor face (AF-1) — reads fundamentals + valuation_models (+ rotation.json for 12-1 momentum); stdlib, ~1s
  step build_china_access "$PY" "$DIR/pipeline/build_china_access.py" || echo "WARN: build_china_access failed"  # 🇨🇳 China access pill — HKEX eligible lists + dup_lines A+H pairs
  step fetch_ipo "$PY" "$DIR/pipeline/fetch_ipo.py" --budget 56 || echo "WARN: fetch_ipo failed"  # ◈ IPO monitor (2026-10-13) — 15 public feeds into data/ipo/ (always exits 0)
  step build_ipo "$PY" "$DIR/pipeline/build_ipo.py" || echo "WARN: build_ipo failed"  # ◈ IPO monitor — snapshots + TradingView prices -> web/data/ipo.json
  step ipo_hist_fetch "$PY" "$DIR/pipeline/ipo_hist_fetch.py" --recent 2 || echo "WARN: ipo_hist_fetch failed"  # ◈ IPO v2 (2026-10-16) — five-year history, this month + last (never fatal)
  step ipo_us_sec_names "$PY" "$DIR/pipeline/ipo_us_sec_names.py" || echo "WARN: ipo_us_sec_names failed"  # ◈ IPO v3 — EDGAR former names flag renamed SPACs (cached; only new $10.00 rows hit SEC)
  step build_ipo_history "$PY" "$DIR/pipeline/build_ipo_history.py" || echo "WARN: build_ipo_history failed"  # ◈ IPO v2 — -> web/data/ipo_history.json
  step ipo_px_fetch "$PY" "$DIR/pipeline/ipo_px_fetch.py" --recent 5 --max-seconds 300 --overviews 15 || echo "WARN: ipo_px_fetch failed"; step build_ipo_perf "$PY" "$DIR/pipeline/build_ipo_perf.py" || echo "WARN: build_ipo_perf failed"  # ◈ IPO v3 (2026-10-20) — aftermarket bars + Nasdaq terms -> web/data/ipo_perf.json (self-capped ~6 min, never fatal)
  step fetch_etf_scan "$PY" "$DIR/pipeline/fetch_etf_scan.py" || echo "WARN: fetch_etf_scan failed"  # ◧ ETFs tab (2026-11-03) — scanner snapshot
  step fetch_etf_bars "$PY" "$DIR/pipeline/fetch_etf_bars.py" --update --budget-min 15 || echo "WARN: fetch_etf_bars failed"  # ◧ total-return bars splice (≤15 min: US + 5 Asian markets, ~8.7k funds, 2026-11-06)
  step etf_underlyings "$PY" "$DIR/pipeline/etf_underlyings.py" || echo "WARN: etf_underlyings failed"  # ◧ single-stock funds -> the stock they multiply
  step fetch_etf_und "$PY" "$DIR/pipeline/fetch_etf_bars.py" --update --und --budget-min 3 || echo "WARN: fetch_etf_und failed"  # ◧ those stocks' total-return bars
  step fetch_etf_profiles "$PY" "$DIR/pipeline/fetch_etf_profiles.py" --budget 200 || echo "WARN: fetch_etf_profiles failed"  # ◧ 200 fund pages, oldest first
  step etf_metrics "$PY" "$DIR/pipeline/etf_metrics.py" || echo "WARN: etf_metrics failed"  # ◧ returns / risk / trend
  step build_etf "$PY" "$DIR/pipeline/build_etf.py" || echo "WARN: build_etf failed"  # ◧ -> web/data/etf.json + shards + holders
  step fetch_intl_universe "$PY" "$DIR/pipeline/fetch_intl_universe.py" || echo "WARN: fetch_intl_universe failed"
  step fix_sectors "$PY" "$DIR/pipeline/fix_sectors.py" || echo "WARN: fix_sectors (intl pass) failed"
  step seed_history "$PY" "$DIR/pipeline/seed_history.py" || echo "WARN: seed_history failed"
  step fetch_today_tv "$PY" "$DIR/pipeline/fetch_today_tv.py"      # TradingView: today's bars, whole universe (~8s)
  # India index levels (Nifty caps ladder, sectors, VIX, Sensex) via the TV chart
  # websocket — the scanner API does not serve most NSE sector indices (~30s).
  step tv_ws_history "$PY" "$DIR/pipeline/tv_ws_history.py" --patch-india-macro || echo "WARN: india macro patch failed"
  # Macro tab (2026-09-03). The history store behind every Δ column on the
  # Countries board: --append refreshes the sovereign tenors every night and
  # only those ECONOMICS series whose newest print has gone stale, so a store of
  # 700 symbols costs a couple of hundred websocket pulls rather than all of
  # them. It never raises; fetch_country_macro then reads the store for the
  # changes and writes country_macro.json (levels still ship if the store is
  # cold, with null Δ).
  step macro_history "$PY" "$DIR/pipeline/macro_history.py" --append || true
  step fetch_country_macro "$PY" "$DIR/pipeline/fetch_country_macro.py" || echo "WARN: fetch_country_macro failed"
  # Macro tab's Commodities and Crypto faces (2026-09-04, Wave 5). Two TradingView
  # scanner calls each, a few seconds, and both write through the same guarded
  # writer as the rest — a degraded fetch is quarantined rather than published over
  # a good file. Non-fatal: a failure leaves yesterday's board up and blanks nothing
  # else, because no other engine reads either file.
  step fetch_commodities "$PY" "$DIR/pipeline/fetch_commodities.py" || echo "WARN: fetch_commodities failed"
  step fetch_crypto "$PY" "$DIR/pipeline/fetch_crypto.py" || echo "WARN: fetch_crypto failed"
  # Macro insight layer inputs (2026-09-25): FX swing bars (ATR pairs + 2Y carry
  # yields) before engine_fx, and the cross-asset history store upsert (TV
  # websocket, <= 80 symbols per child run, chained). All soft.
  step fetch_fx_swing "$PY" "$DIR/pipeline/fetch_fx_swing.py" --block yields --bars 20 || echo "WARN: fetch_fx_swing yields failed"
  step fetch_fx_swing "$PY" "$DIR/pipeline/fetch_fx_swing.py" --block pairs --bars 20 || echo "WARN: fetch_fx_swing pairs failed"
  step seed_xasset_history "$PY" "$DIR/pipeline/seed_xasset_history.py" --upsert --bars 20 --until-done || echo "WARN: seed_xasset_history upsert failed"
fi
step make_watchlists "$PY" "$DIR/pipeline/make_watchlists.py"       # WL_*.txt -> web/data/watchlists.json (local parse, no fetch)
step engine_fx "$PY" "$DIR/pipeline/engine_fx.py"    || echo "WARN: engine_fx failed"
step engine_macro "$PY" "$DIR/pipeline/engine_macro.py" || echo "WARN: engine_macro failed"
step model_regime "$PY" "$DIR/pipeline/model_regime.py" --score || echo "WARN: model_regime failed"  # regime.json (2026-10-17: was unscheduled)
# Macro insight layer (2026-09-25): weekly-guarded base rates (BH across all four
# faces) then the four face engines + assembler -> web/data/macro_insights.json.
# Soft: a failed face keeps its last good block (status 'stale').
step measure_macro_baserates "$PY" "$DIR/pipeline/measure_macro_baserates.py" || echo "WARN: measure_macro_baserates failed"
step build_macro_insights "$PY" "$DIR/pipeline/build_macro_insights.py" || echo "WARN: build_macro_insights failed"
step line_status "$PY" "$DIR/pipeline/line_status.py" --tv || echo "WARN: line_status failed"   # stopped lines: TradingView verdicts for engine_rotation + build_company_packs (2026-11-11)
step engine_rotation "$PY" "$DIR/pipeline/engine_rotation.py" || echo "WARN: engine_rotation failed"   # sector-rotation / RS scanner (reads panel only)
# engine_ema / engine_fib / engine_confluence retired 2026-07-10: measured no-edge
# (EMA crosses & fib levels ≤ baseline; 2-family stacking WORSE than 1-family).
# 8×21 cross state lives on in engine_ma; swing direction lives on in engine_highlow.
# ---- THE PRICE ENGINE BLOCK, RUN IN PARALLEL (2026-09-07) -------------------
# These six read the SAME ohlcv panel and each writes ONE file of its own —
# verified: none of them reads another's output, so there is no ordering
# constraint between them and running them sequentially only serialised six
# independent CPU-bound jobs on an 8-core machine.
#
# CONCURRENCY IS CAPPED AT 3, and the cap is a MEMORY budget, not a core count.
# The first version of this comment sized it off a 1.3 GB reading and that was
# WRONG — not because the arithmetic was off but because 1.3 GB was a `ps` SNAPSHOT
# taken 56s into a run, i.e. mid-load, rather than a peak. Measured properly
# (2026-09-08, 16,338 symbols): common.load_panel() PEAKS at 7.32 GB and settles
# at 4.53 GB. Three coincident peaks is 22 GB on a 16 GB box; three steady states
# is 13.6 GB and fits. The machine swapped rather than failed, which is most of
# why the first parallel block clocked 2,748s for a chartpat that runs 512s alone.
#
# The spike is SHORT (seconds, during the load) while the compute that follows
# runs for minutes, so common.load_panel() now takes a cross-process flock and
# the three engines take turns LOADING while still computing in parallel.
# Verified: two processes starting together serialise their loads, ~11s apart.
# That is what makes a cap of 3 legitimate; without the lock it would have to be 1.
#
# Each job keeps its own timing line in run_timings.tsv and its own log, and a
# failure stays non-fatal exactly as it was — the logs are replayed into the run
# log after the block so nothing is lost to the redirect.
# PARALLEL_ENGINES=0 falls back to the sequential path.
ENGINE_JOBS="${ENGINE_JOBS:-3}"
if [[ "${PARALLEL_ENGINES:-1}" == "1" ]]; then
  echo "price engines: running 6 in parallel, ${ENGINE_JOBS} at a time"
  _par_t0=$SECONDS
  # xargs -P, NOT shell job control. The first cut of this used a
  # `while (( $(jobs -r | wc -l) >= N ))` semaphore, which SILENTLY DOES NOTHING
  # in a non-interactive nohup'd shell: job control is off, `jobs -r` prints
  # nothing, the guard reads 0 forever and all six engines launch at once.
  # Measured 2026-09-07 — six 0-byte logs with one timestamp, ~11GB of demand on
  # a 16GB box, and the whole block died together. xargs enforces the cap in the
  # kernel, needs no job control, and behaves the same under launchd.
  # Each child writes its own timing line and log; a failure stays non-fatal.
  printf '%s\n' engine_chartpat engine_ma engine_highlow \
                engine_volume engine_swing engine_candles \
  | PY="$PY" xargs -P "$ENGINE_JOBS" -n 1 "$DIR/pipeline/run_engine.sh"
  for _e in engine_chartpat engine_ma engine_highlow engine_volume engine_swing engine_candles; do
    echo "----- ${_e} -----"; tail -25 "$DIR/logs/par_${_e}.log" 2>/dev/null
    _rc=$(awk -F'\t' -v s="$_e" '$2==s{r=$4} END{print r+0}' "$STEP_LOG")
    [[ "$_rc" != "0" ]] && echo "WARN: ${_e} failed (rc=$_rc) — see logs/par_${_e}.log"
  done
  echo "price engines: block took $(( SECONDS - _par_t0 ))s wall-clock"
else
  step engine_ma "$PY" "$DIR/pipeline/engine_ma.py"
  step engine_highlow "$PY" "$DIR/pipeline/engine_highlow.py"
  step engine_swing "$PY" "$DIR/pipeline/engine_swing.py"
  step engine_volume "$PY" "$DIR/pipeline/engine_volume.py"
  step engine_candles "$PY" "$DIR/pipeline/engine_candles.py" || echo "WARN: engine_candles failed"
  step engine_chartpat "$PY" "$DIR/pipeline/engine_chartpat.py" || echo "WARN: engine_chartpat failed"
fi
step fetch_short_interest "$PY" "$DIR/pipeline/fetch_short_interest.py" || echo "WARN: fetch_short_interest failed"  # FINRA short interest, twice-monthly data (self-skips when current)
# IBD email tracker (2026-07-19). Most IBD names are outside the S&P universe, so
# they keep their own IBKR-sourced store rather than being folded into the main
# parquet — the other tabs' pools and counts stay untouched. The history step is
# incremental (a few seconds); it needs the Gateway, the scorer does not.
step ibd_history "$PY" "$DIR/pipeline/ibd_history.py" || echo "WARN: ibd_history failed (Gateway down?) — scoring on existing bars"
step engine_ibd "$PY" "$DIR/pipeline/engine_ibd.py"  || echo "WARN: engine_ibd failed"
step export_model_outputs "$PY" "$DIR/pipeline/export_model_outputs.py" || true   # models/*/export_outputs.py -> each model dir's outputs.json for the MRM feed (2026-09-03); failures are logged, never block the run
step engine_models "$PY" "$DIR/pipeline/engine_models.py" || echo "WARN: engine_models failed"   # MRM platform feed: model cards + output vintages w/ forward perf (2026-09-01)
# Paper-trade tracker (2026-07-25). My own simulated long entries, scored forward
# with the same horizon math as IBD Bases. Reads data/paper_trades.json + the main
# panel/IBD store already built above — no new data source, no Gateway needed.
step engine_paper "$PY" "$DIR/pipeline/engine_paper.py" || echo "WARN: engine_paper failed"
# US OPTIONS ARE NO LONGER PART OF THE NIGHTLY (2026-08-18, owner's call).
# They moved to run_options.sh on their own launchd ladder, gated on the US
# session calendar. The chain, the wing engine, the tag audit and Options Picks
# are US-only work — nothing in any of them reads an Indian row — and they were
# riding on a run whose other 40 minutes are Asia, India, FX and macro, on a
# machine that also runs a 12:00 SGT India job (10.5 hours on 2026-08-18, which
# overlapped this one). Being last in that queue is how Options Picks went four
# days without moving. The split also buys a retry ladder: one failed attempt a
# night is what let a dead IB Gateway go unnoticed from 2026-08-15 to 08-18.
#
# --skip-options is still accepted so existing invocations do not break; it is
# now a no-op. To refresh the chain by hand: ./run_options.sh
if [[ "$*" == *--skip-options* ]]; then
  :
fi

step make_spark "$PY" "$DIR/pipeline/make_spark.py"          # sparkline series for the frontend
step build_company_packs "$PY" "$DIR/pipeline/build_company_packs.py" || echo "WARN: build_company_packs failed — the company view falls back to the whole files"  # Competitor Analysis index + buckets (2026-10-19)
# Home feed (2026-09-03): one ~90KB file the Home tab paints from; rebuilt after every step that moves a source.
step build_home "$PY" "$DIR/pipeline/build_home.py" || echo "WARN: build_home failed — home.json stays at its last build"
step build_plab_build "$PY" "$DIR/pipeline/build_plab_build.py" || echo "WARN: build_plab_build failed — Build-out gates keep their last stock moves"  # passed gates: stock move + latest close (2026-11-29)

# Data-consistency gate (2026-09-04) — pipeline/qa_checks.py's suite (C1-C14),
# each keyed to a real historical failure of this pipeline (options tabs 17
# days behind a green banner, the 27-row FX wipe, the GBX pence trap, the
# SEC-family blackout, IBD's unflagged negative alpha, ...). Read-only over
# web/data and data/*.parquet, ~5s. Runs HERE, after every dataset above is
# rebuilt and before deploy_public.sh, so the report reflects tonight's tape.
# See DATA_CONSISTENCY_FINDINGS.md.
#
# A RED verdict BLOCKS the publish call below — bad data must not reach the
# public site — but never this script: every engine above has already written
# its file by the time this runs, so localhost review at :8799 always sees
# tonight's build regardless of the QA verdict.
# --publish-gate (2026-10-01): only a RED that means WRONG values blocks; a
# stale family (C4/C9) or thin coverage does not, because the public copy is
# already stale either way and C4's banner is the protection there. The old
# any-RED rule assumed another run would publish later in the day, but every
# run shares this gate, and the options family going stale on 09-15 blocked
# every publish from 09-23 to 10-01. qa_checks.PUBLISH_ADVISORY is the list.
QA_RC=0
"$PY" "$DIR/pipeline/qa_checks.py" --publish-gate || QA_RC=$?
if [[ $QA_RC -ne 0 ]]; then
  echo "WARN: QA publish gate BLOCK (qa_checks.py exit $QA_RC) — publish BLOCKED this run. See web/data/qa_report.json (summary.gate)."
else
  # Publish the sanitized, no-index public build to Cloudflare Pages. Self-skips
  # cleanly until the one-time setup is done (see PUBLIC_DEPLOY.md), and never breaks
  # the nightly or takes the live site down if a deploy fails.
  "$DIR/deploy_public.sh" || echo "WARN: public deploy step errored — last live snapshot stays up"
fi

# ---- where the night actually went -----------------------------------------
TOTAL_EL=$(( SECONDS - RUN_T0 ))
echo "Run took $(( TOTAL_EL / 60 ))m ${TOTAL_EL}s. Slowest stages this run:"
awk -F'\t' 'NR>1 && $3 ~ /^[0-9]+$/ {print $3"\t"$2"\t"$4}' "$STEP_LOG" \
  | tail -60 | sort -rn | head -8 \
  | awk -F'\t' '{printf "  %5ds  %-28s rc=%s\n", $1, $2, $3}'

# serve_local.py, not `python3 -m http.server`: the Paper Trades tab needs to WRITE
# its book to data/paper_trades.json, which a static file server cannot do. Normally
# it is already up under launchd (com.digant.sp500dashboard.web).
echo "Done. Local serve: python3 \"$DIR/pipeline/serve_local.py\" 8799"
