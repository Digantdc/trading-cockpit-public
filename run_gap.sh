#!/bin/zsh
# Pre-open gap board — every 15 minutes, 20:00–22:45 SGT, Mon–Fri.
#
# WHY A WINDOW AND NOT A SINGLE FIRE. Unlike Daily Picks, this board has no
# "resolved for the day" state: the premarket book keeps moving, so a 20:00 read
# and a 21:15 read are different information and both are wanted. The job is
# therefore a repeating refresh, not a one-shot with a retry ladder.
#
# WHY 20:00–22:45 SGT. The premarket window that matters is 08:00–09:30 ET, and
# the feed here is `delayed_streaming_900` (15 minutes), so a run at 09:15 ET
# reads roughly the 09:00 ET state and still lands before the bell. SGT has no
# DST but ET does, so that window lands in two different SGT slots across the
# year — 20:00–21:30 SGT under EDT, 21:00–22:30 SGT under EST. Rather than teach
# launchd about US daylight saving, the job covers the union and lets
# engine_gap.session_state() label each run for what it actually is. Runs outside
# a live premarket window still write the board, flagged not-tradeable, which is
# the honest answer and is what the ⚠ banner on the card reads from.
#
# COST. One scanner call per 400 names (~4 calls) plus a publish where wrangler
# only uploads what changed. Flat-rate feed, no per-request billing.
set -uo pipefail

PY="/Library/Frameworks/Python.framework/Versions/3.13/bin/python3"
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"
source "$DIR/pipeline/run_guard.sh"

# launchd hands the job an empty HOME, which makes wrangler resolve its cache
# under "/" and fail every publish. Same fix deploy_public.sh carries.
export HOME="${HOME:-/Users/$(/usr/bin/id -un)}"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

LOG="$DIR/data/cron_gap.log"
exec >> "$LOG" 2>&1
echo "=== $(date '+%F %T %Z') run_gap start ==="

# wait for DNS/TLS rather than dying on a dark-wake with no network.
# Short budget on purpose: the next rung is only 15 minutes away, so it is better
# to give up quickly than to hold the launchd label past the next slot.
net_wait 120 scanner.tradingview.com \
  || { echo "no network after wait — giving up this rung"; exit 0; }

# already backgrounds caffeinate itself, bound to this script's PID
keep_awake_while_running

# Pre-open Gateway check (2026-10-14). The US options walk (and with it oi / options_strategies) needs IB Gateway
# logged in from the 21:30 SGT open; it is the one input only the owner can give, so ask 30 minutes ahead, once a
# day, on US trading days only (09:00 ET reads "pre"; holidays and weekends read "closed"). Never fatal.
if [[ "$("$PY" pipeline/market_calendar.py --us-phase 2>/dev/null)" == pre ]]; then
  if ! "$PY" pipeline/gateway_watch.py >/dev/null 2>&1; then
    gw_v=$("$PY" -c 'import json;print(json.load(open("data/gateway_status.json")).get("verdict","?"))' 2>/dev/null)
    echo "pre-open: IB Gateway not ready (${gw_v:-?}) — pushing a reminder"
    bin/cockpit notify send --title "IB Gateway needed by 21:30" --priority high --key "gateway-preopen-$(date +%F)" --dedupe 720 \
      --msg "Gateway is ${gw_v:-not answering}. Log in to IB Gateway before the US open so tonight's options walk can refresh oi and options_strategies." \
      || echo "pre-open: push failed"
  else
    echo "pre-open: IB Gateway OK for tonight's options walk"
  fi
fi

"$PY" pipeline/engine_gap.py
rc=$?
if [[ $rc -ne 0 ]]; then
  echo "engine_gap exited $rc — not publishing a half-written board"
  exit 0            # a bad rung is not worth a launchd failure; the next one is 15 min away
fi

PUBLISH_STRICT=1 bash deploy_public.sh || notify_once "publish_gap_$(date +%F)" "Publish failed" \
  "21:00 gap run: deploy_public.sh failed — the site stays at its last version. See logs."
echo "=== $(date '+%F %T %Z') run_gap done ==="
