#!/bin/zsh
# India-session refresh (12:00 SGT) + macOS notification banner (start + end).
#
# Mirrors run_and_notify.sh, but deliberately stays OUT of the nightly's
# web/data/run_status.json and data/last_run.log -- pipeline/run_status.py parses
# those for the S&P header badge, and the India run must not forge nightly state
# (see the note atop run_india_morning.sh). It writes its own isolated log AND
# its own isolated status record (web/data/run_status_india.json, via
# run_status.py --kind india) so the header badge can show whichever refresh ran
# most recently instead of always timestamping the 22:30 nightly.
#
# The launchd agent com.digant.sp500dashboard.india fires this EVERY day. Closed
# days (weekends, NSE holidays) are SILENT no-ops -- no banner -- via the same
# market_calendar guard the pipeline uses. run_india_morning.sh stays independently
# callable (no notifications).
setopt pipefail
PY="/Library/Frameworks/Python.framework/Versions/3.13/bin/python3"
DIR="$(cd "$(dirname "$0")" && pwd)"
RUNLOG="$DIR/data/last_india_run.log"     # isolated: never the nightly's logs
STATUS_PY="$DIR/pipeline/run_status.py"   # --kind india -> run_status_india.json

notify() {   # $1 = message (title fixed); argv-passed so emoji/quotes are safe
  /usr/bin/osascript \
    -e 'on run {msg}' \
    -e 'display notification msg with title "India Dashboard" sound name "Tink"' \
    -e 'end run' \
    "$1" >/dev/null 2>&1 || true
}

# Silent skip on closed days -- no notification on weekends / NSE holidays.
# Deliberately writes NO status record either: a skip is not a refresh, and
# stamping one would make the badge read "market closed" all weekend instead of
# keeping Friday's real result on screen.
if [[ "$FORCE_RUN" != "1" ]] && ! "$PY" "$DIR/pipeline/market_calendar.py" --check; then
  echo "SKIP: market closed -- $("$PY" "$DIR/pipeline/market_calendar.py" --why). No banner."
  exit 0
fi

source "$DIR/pipeline/run_guard.sh"

# Fast path for the 30-min retry rungs (see the plist): this pipeline runs for
# ~3 hours, and launchd starts a fresh copy the instant the running one exits if
# a slot passed meanwhile. Without this the 12:30 rung would relaunch the whole
# thing at 15:09.
if [[ "$FORCE_RUN" != "1" ]] && job_done_today india; then
  echo "SKIP: India refresh already completed today -- $(cat "$DIR/data/run_state/india_$(date +%F).done")"
  exit 0
fi

# 2026-08-12: launchd started this inside a two-second dark-wake on a sleeping
# machine. fetch_today_tv.py died on its FIRST request (socket.gaierror, no DNS),
# which left swing.json unrefreshed and cost that evening's US picks. Wait for the
# network rather than burning the day's slot on a dead one.
if ! net_wait 600 scanner.tradingview.com; then
  echo "SKIP: no network -- leaving today to the next retry rung. No banner."
  exit 75          # EX_TEMPFAIL: nothing ran, so this is not a pipeline failure
fi

START=$(date +%s)
# "running" badge first so the dashboard spins immediately; its stdout banner is
# discarded because the India-specific text below is richer.
"$PY" "$STATUS_PY" --state running --kind india --started-epoch "$START" >/dev/null 2>&1 || true
notify "India refresh started -- bars, macro, scanners & options (~30-40 min)"

# Run the pipeline: live-stream to the launchd log AND capture an isolated copy.
"$DIR/run_india_morning.sh" 2>&1 | tee "$RUNLOG"
RC=${pipestatus[1]}                        # zsh: exit status of the script, not tee

# finalize the India status record (classifies ok/warn/failed off the same log)
"$PY" "$STATUS_PY" --state auto --kind india --started-epoch "$START" \
      --rc "$RC" --log "$RUNLOG" >/dev/null 2>&1 || true

# ...and push that record to the public site. The pipeline's own deploy is its last
# step, so the copy it shipped still said "running" and markets.digantdc.com sat on
# "refreshing…" until some later job happened to re-publish. One changed file.
# Home feed (2026-09-03): one ~90KB file the Home tab paints from; rebuilt after every step that moves a source.
"$PY" "$DIR/pipeline/build_home.py" || echo "WARN: build_home failed — home.json stays at its last build"
"$DIR/deploy_public.sh" --status-only || echo "WARN: status re-publish errored — public badge may lag one run"

ELAPSED=$(( $(date +%s) - START )); MM=$(( ELAPSED / 60 )); SS=$(( ELAPSED % 60 ))
REGIME=$(grep -oE 'regime: [a-z_]+' "$RUNLOG" | tail -1 | sed 's/regime: //')

# One-line reason. Soft failures print "WARN: <step> failed ..." (run continues);
# a hard failure (set -e) leaves a Python traceback whose last line is the error.
NWARN=$(grep -c '^WARN:' "$RUNLOG")
WARN_STEPS=$(sed -nE 's/^WARN: (.*) failed.*/\1/p' "$RUNLOG" | paste -sd, -)

if [[ $RC == 0 ]]; then
  # Only a clean run stands the retry rungs down; a failure leaves the marker
  # absent so the next rung tries again.
  mark_job_done india "India refresh completed (${NWARN} warn)"
  if [[ $NWARN -eq 0 ]]; then REASON="all steps OK"; else REASON="${NWARN} soft-warn (${WARN_STEPS})"; fi
  [[ -n "$REGIME" ]] && REASON="${REASON}, regime ${REGIME}"
  notify "India refresh ✅ SUCCESS in ${MM}m${SS}s -- ${REASON} -- localhost:8799"
else
  FAILSTEP=$(grep -oE 'pipeline/[a-z0-9_]+\.py' "$RUNLOG" | tail -1); FAILSTEP=${FAILSTEP##*/}
  FAILMSG=$(grep -E '^[A-Za-z_][A-Za-z0-9_.]*(Error|Exception):' "$RUNLOG" | tail -1)
  [[ -z "$FAILMSG" ]] && FAILMSG=$(grep -v '^[[:space:]]*$' "$RUNLOG" | tail -1)
  REASON="${FAILSTEP:-pipeline}: ${FAILMSG}"
  notify "India refresh ❌ FAILED (rc=${RC}) in ${MM}m${SS}s -- ${REASON:0:150}"
fi
echo "India notify: rc=$RC elapsed=${MM}m${SS}s warns=${NWARN} regime=${REGIME:-n/a}"
exit $RC
