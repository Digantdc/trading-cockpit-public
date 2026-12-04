#!/bin/zsh
# India-session morning refresh — 09:45 IST = 12:15 SGT, Mon–Fri
# (LaunchAgent com.digant.sp500dashboard.india; log data/cron_india.log).
#
# Why 30 min after the 09:15 IST open, not at the bell: the pre-open auction
# runs 09:00–09:08, the first minutes are price discovery, and by 09:45 the
# opening range is set and RVOL is meaningful. The US close (04:00 SGT) is
# final by then too, so this run also REPAIRS yesterday's US rows to settled
# closes — the 22:30 nightly reads them mid-session (10:30am ET partials).
#
# Scope: bars + India macro + scanner engines + India options (daily, this job
# ONLY — owner's call 2026-07-23). US IBKR options, IBD and index-constituent
# refresh stay on the 22:30 nightly (run_all.sh). Never write to the nightly's
# logs — run_status parses those.
set -e
PY="/Library/Frameworks/Python.framework/Versions/3.13/bin/python3"
DIR="$(cd "$(dirname "$0")" && pwd)"

if [[ "$FORCE_RUN" != "1" ]] && ! "$PY" "$DIR/pipeline/market_calendar.py" --check; then
  echo "SKIP: market closed — $("$PY" "$DIR/pipeline/market_calendar.py" --why)."
  exit 0
fi

# Per-command timestamps in the log. The 2026-07-29 run took 713 MINUTES (12:00 →
# 23:53 SGT) and finished rc=0, but the log carried no per-step clock so the wedged
# step could only be bracketed, not named — it sat somewhere between
# make_watchlists and engine_fx. Two lines of xtrace make the next occurrence
# self-diagnosing; the script has ~15 commands, so the extra log noise is cheap.
PS4='+ %D{%Y-%m-%d %H:%M:%S} '
setopt xtrace

"$PY" "$DIR/pipeline/fetch_today_tv.py"                      # whole universe (~8s)
"$PY" "$DIR/pipeline/tv_ws_history.py" --patch-india-macro || echo "WARN: india macro patch failed"
"$PY" "$DIR/pipeline/make_watchlists.py"
# US cash classes must NOT be stamped pre-open (see engine_macro guard);
# futures/rates/commodities/crypto are ~24h and stay live. FX is 24/5.
MACRO_TV_SKIP_CLASSES="Index/ETF,Volatility,Credit" "$PY" "$DIR/pipeline/engine_macro.py" || echo "WARN: engine_macro failed"
"$PY" "$DIR/pipeline/engine_fx.py" || echo "WARN: engine_fx failed"
"$PY" "$DIR/pipeline/engine_rotation.py" || echo "WARN: engine_rotation failed"   # sector rotation; reads panel + fresh macro/benchmark indices for the idx cols
"$PY" "$DIR/pipeline/engine_ma.py"
"$PY" "$DIR/pipeline/engine_highlow.py"
"$PY" "$DIR/pipeline/engine_swing.py"
"$PY" "$DIR/pipeline/engine_volume.py"
"$PY" "$DIR/pipeline/engine_candles.py"  || echo "WARN: engine_candles failed"
"$PY" "$DIR/pipeline/engine_chartpat.py" || echo "WARN: engine_chartpat failed"
# India options (TradingView anonymous chains, no Gateway). DAILY and ONLY here —
# this is the India dashboard's own refresh (owner's call 2026-07-23), off live
# 09:30-IST chains. Engine ships via the deferred build task 2026-07-24 20:00 SGT;
# guard keeps this a silent no-op until then, soft-fails so it never sinks the run.
if [[ -f "$DIR/pipeline/engine_options_india.py" ]]; then
  "$PY" "$DIR/pipeline/engine_options_india.py" || echo "WARN: engine_options_india failed — keeping previous options_india.json"
fi
"$PY" "$DIR/pipeline/make_spark.py"

# Publish the fresh India refresh to Cloudflare Pages so the public domain matches
# localhost after the morning run too (not just the US nightly). Self-skips cleanly
# until setup is done; never breaks the run.
"$DIR/deploy_public.sh" || echo "WARN: public deploy step errored — last live snapshot stays up"

echo "India morning refresh done $(date '+%Y-%m-%d %H:%M:%S')"
