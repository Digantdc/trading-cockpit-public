#!/bin/zsh
# Wraps run_all.sh with macOS Notification Center banners (start + end) and a
# machine-readable web/data/run_status.json (read by the dashboard header badge)
# plus a one-line-per-run history in data/run_summary.log.
#
# This is what the launchd agent com.digant.sp500dashboard runs. run_all.sh stays
# independently callable. Pass-through args (e.g. --skip-options) forward to it.
setopt pipefail
PY="/Library/Frameworks/Python.framework/Versions/3.13/bin/python3"
DIR="$(cd "$(dirname "$0")" && pwd)"
RUNLOG="$DIR/data/last_run.log"          # isolated log for THIS run (parsed for summary)
STATUS_PY="$DIR/pipeline/run_status.py"

notify() {   # $1 = message  (title fixed); argv-passed so emoji/quotes are safe
  /usr/bin/osascript \
    -e 'on run {msg}' \
    -e 'display notification msg with title "S&P Dashboard" sound name "Tink"' \
    -e 'end run' \
    "$1" >/dev/null 2>&1 || true
}

START=$(date +%s)

# start banner + "running" badge (dashboard shows the spinner immediately)
MSG=$("$PY" "$STATUS_PY" --state running --started-epoch "$START")
notify "$MSG"

# run the pipeline: live-stream to cron.log (launchd stdout) AND capture isolated log
"$DIR/run_all.sh" "$@" 2>&1 | tee "$RUNLOG"
RC=${pipestatus[1]}                      # zsh: exit status of run_all.sh, not tee

# finalize: classify ok/warn/failed, write status json + summary line, return banner text
MSG=$("$PY" "$STATUS_PY" --state auto --started-epoch "$START" --rc "$RC" --log "$RUNLOG")

# push the finalized record to the public site: run_all.sh's own deploy is its last
# step, still inside the run, so the copy it shipped said "running" and the live badge
# stuck on "refreshing…". Status-only re-publish = one changed file, no rebuild.
"$DIR/deploy_public.sh" --status-only || echo "WARN: status re-publish errored — public badge may lag one run"

notify "$MSG"
echo "$MSG"
exit "$RC"
