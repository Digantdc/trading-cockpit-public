#!/bin/bash
# Fire the US options refresh on the CONDITION (the Gateway can serve chains)
# instead of on a wall clock, permanently.
#
# WHY THIS EXISTS (2026-09-24). The options family sat at 2026-09-15 for six
# trading sessions while the ladder fired 10 rungs a day and completed none of
# them. The post-mortem is not subtle: of the six missed sessions, FIVE died at
# the very first gate with "ConnectionRefused on 127.0.0.1:4001" — IB Gateway
# was simply not running at the instant the rung happened to fire — and the
# sixth (09-22) died when the IBKR uplink flapped 25 times mid-walk and the
# secdef service went dark. Not one failure was the engine's fault.
#
# A wall-clock ladder cannot fix that, however many rungs it grows: the Gateway's
# availability is uncorrelated with 23:35 SGT. The hand-armed prototype in
# logs/options_when_secdef_returns.sh proved the inversion works — it sat through
# a dead evening and fired 3 minutes after the Gateway appeared at 00:21. This is
# that prototype promoted to a permanent, launchd-managed daemon: no deadline, no
# global fire cap, attempts counted per US session and reset when the session
# rolls.
#
# It adds no capability and takes no new risk. run_options.sh keeps its own
# session gate, its own lock, its own session marker and its own publish step —
# this only chooses the moment. The ladder in
# com.digant.sp500dashboard.options.plist stays exactly as it is and remains the
# backstop; whichever of the two gets there first takes the lock and the other
# stands by.
#
#   status:  tail -f logs/options_watchdog.log
#   stop:    launchctl bootout gui/$UID/com.digant.sp500dashboard.optionswatch
set -uo pipefail

DIR="$(cd "$(dirname "$0")/.." && pwd)"   # project root: this script lives in pipeline/
PY="/Library/Frameworks/Python.framework/Versions/3.13/bin/python3"
LOG="$DIR/logs/options_watchdog.log"
LOCK="$DIR/data/run_state/options.lock"
MAX_FIRES_PER_SESSION=3   # each attempt can run ~2h; don't grind a sick Gateway

mkdir -p "$DIR/logs" "$DIR/data/run_state"

note()   { echo "$(date '+%F %T') $*" >> "$LOG"; }
notify() {
  osascript -e "display notification \"$1\" with title \"Options chain\"" >/dev/null 2>&1
  # Phone push over ntfy (2026-09-25) — best effort, backgrounded, deduped 6h per message.
  if [[ "${NOTIFY:-on}" != "off" && -x "$DIR/bin/cockpit" ]]; then
    ( "$DIR/bin/cockpit" notify send --title "Options chain" --msg "$1" --tags chart_with_downwards_trend \
        --key "optwatch_$(printf '%s' "$1" | cksum | cut -d' ' -f1)" --dedupe 360 >/dev/null 2>&1 & ) || true
  fi
}

# Say a thing at most once per US session. Five consecutive "Gateway is down"
# sessions produced zero banners under the old design, which is exactly why
# nobody noticed the chain had stopped moving.
said_once() {
  local key="$DIR/data/run_state/watchdog_${1}.said"
  [[ -f "$key" ]] && return 1
  echo "$(date '+%F %T')" > "$key"
  return 0
}

# The options family is current when options.json carries the newest SETTLED US
# session. Self-contained on purpose: this must stay true even if the pipeline
# modules are mid-edit by another session.
opts_state() {
  "$PY" - "$DIR" <<'PY' 2>/dev/null || echo UNKNOWN
import json, sys, datetime as dt
from zoneinfo import ZoneInfo
ny = dt.datetime.now(ZoneInfo("America/New_York"))
d = ny.date()
if ny.hour < 16:                       # today's close has not printed yet
    d -= dt.timedelta(days=1)
while d.weekday() >= 5:                # roll back over the weekend
    d -= dt.timedelta(days=1)
settled = d.isoformat()
def asof(name):
    try:
        return str(json.load(open(f"{sys.argv[1]}/web/data/{name}")).get("as_of", ""))[:10]
    except Exception:
        return ""
as_of, oi = asof("options.json"), asof("oi.json")
if not as_of:
    print("UNKNOWN"); raise SystemExit
# STALE-OI (2026-11-12): the board is current but oi.json is not — a FAST walk dated it by
# the snapshot it carried. Only a FULL walk refreshes it, so the fire below forces one.
if as_of >= settled and oi and oi < as_of:
    print(f"STALE-OI board {as_of} oi {oi} vs {settled}")
else:
    print(f"{'FRESH' if as_of >= settled else 'STALE'} {as_of} vs {settled}")
PY
}
# Has the close job rolled the panel to the settled session and finished? Until it has, any
# walk is dated by the OLD panel and cannot freshen the board (2026-11-12: the 05:28 and 06:37
# fires both walked for 11-10 while the close job was rolling the panel to 11-11, and the
# second one overlapped the close job's memory peak for an hour). Ready = the close job's
# session marker, or the panel already carrying the session with no close job running.
close_ready() {
  "$PY" - "$DIR" <<'PY' 2>/dev/null
import json, os, subprocess, sys, datetime as dt
from zoneinfo import ZoneInfo
ny = dt.datetime.now(ZoneInfo("America/New_York"))
d = ny.date()
if ny.hour < 16:
    d -= dt.timedelta(days=1)
while d.weekday() >= 5:
    d -= dt.timedelta(days=1)
s, root = d.isoformat(), sys.argv[1]
if os.path.exists(f"{root}/data/run_state/close_session_{s}.done"):
    raise SystemExit(0)
try:
    panel = str(json.load(open(f"{root}/data/meta.json")).get("as_of", ""))[:10]
except Exception:
    panel = ""
# A REAL close run only (ops/procs.py). `pgrep -f run_close_refresh.sh` also matched Claude tool shells
# looping on `while pgrep -f run_close_refresh.sh` — they matched themselves for 14 h on 2026-11-28.
sys.path.insert(0, f"{root}/ops")
from procs import job_procs
busy = bool(job_procs("run_close_refresh.sh"))
raise SystemExit(0 if panel >= s and not busy else 1)
PY
}
# Is today (New York) a US trading day? Gates the out-of-session catch-up: weekend walks
# meet SECDEF_DOWN and an assemble guard that rejects them (stranded-feeds-recovery).
ny_session_day() {
  "$PY" - "$DIR/pipeline" <<'PY' 2>/dev/null
import sys, datetime as dt
from zoneinfo import ZoneInfo
sys.path.insert(0, sys.argv[1])
import pandas as pd
from market_calendar import is_us_session
raise SystemExit(0 if is_us_session(pd.Timestamp(dt.datetime.now(ZoneInfo("America/New_York")).date())) else 1)
PY
}

note "watchdog up (pid $$) — condition-triggered, max $MAX_FIRES_PER_SESSION fires per session"
note "start state: $(opts_state)"

session=""
fires=0

while true; do
  # Attempts are counted per US SESSION, dated in New York for the same reason
  # run_options.sh dates its marker there: the retry window runs past SGT
  # midnight and a local date would reset the counter mid-session.
  now_session=$(TZ=America/New_York date +%F)
  if [[ "$now_session" != "$session" ]]; then
    session="$now_session"; fires=0
    rm -f "$DIR"/data/run_state/watchdog_*.said
    note "— US session $session —"
  fi

  # 1. Already current. Nothing to do until the next close; this is the state the
  #    daemon spends most of its life in, so it must cost nothing.
  #
  #    The one exception is a PARTIAL board. run_options.sh's assemble-only
  #    fallback publishes a real but incomplete chain stamped with the current
  #    session, so as_of alone would read FRESH and retire the daemon on a board
  #    that is still missing names. The flag it leaves says "this one can still be
  #    improved" — keep firing (the per-session cap still bounds it) so each pass
  #    resumes the same checkpoint and assembles on top of it.
  state="$(opts_state)"
  if [[ "$state" == FRESH* ]]; then
    partial="$DIR/data/run_state/options_partial_${session}.flag"
    if [[ -f "$partial" && "$fires" -lt "$MAX_FIRES_PER_SESSION" ]]; then
      said_once "partial_$session" && note "partial board published ($(cat "$partial" 2>/dev/null)) — continuing to top it up"
    else
      sleep 900; continue
    fi
  fi

  # 2. This session is already resolved (run_options.sh banked its marker, or a
  #    hand-run did). The ladder short-circuits on the same marker.
  #    Not while oi.json lags the board: that marker predates the 11-12 OI rule.
  if [[ -f "$DIR/data/run_state/options_US_${session}.done" && "$state" != STALE-OI* ]]; then sleep 900; continue; fi

  # 3. Market shut: cost-free wait, and — this matters — no Gateway contact at
  #    all. Probing a sleeping Gateway at 03:00 SGT is how you teach yourself to
  #    ignore the log.
  phase="$("$PY" "$DIR/pipeline/market_calendar.py" --us-phase 2>/dev/null || echo unknown)"
  #    EXCEPTION (2026-11-12): once the close job has landed, a board or oi.json still behind the
  #    settled session is caught up outside the session too — on a US trading day only. FULL walks
  #    that ran at 07:25-11:18 SGT (closed phase) have always worked; waiting for the 23:35 rung
  #    left oi a session behind on the site all day (10-28, 11-03, 11-07, 11-12).
  catchup=0
  case "$phase" in
    open|post) ;;
    *) if ny_session_day && close_ready; then catchup=1; else sleep 600; continue; fi ;;
  esac
  # 3b. In every phase: before the close job rolls the panel, a walk is dated by the old one.
  if ! close_ready; then
    said_once "waitclose_$session" && note "waiting for the close job to roll the panel before walking ($state)"
    sleep 300; continue
  fi

  # 4. A run is already live — a ladder rung, a hand-run, or our own last fire.
  #    Do not probe (an extra Gateway connection during a walk is exactly what
  #    the 100-request cap forbids) and do not fire (the lock would refuse us).
  if [ -d "$LOCK" ]; then
    note "options lock held by pid $(cat "$LOCK/pid" 2>/dev/null || echo '?') — standing by"
    sleep 300; continue
  fi

  # 5. Let the opening auction clear. The condition can be true at 09:30:00 ET —
  #    the half hour when spreads are widest and IV least settled. Every reading
  #    this engine publishes (IV30, skew, VRP, the gamma block) is a snapshot off
  #    those quotes and then sits there as "the" number for the day.
  nyhm=$(TZ=America/New_York date '+%H%M')
  if [ "$phase" = "open" ] && [ "$((10#$nyhm))" -lt 1000 ]; then
    sleep 300; continue
  fi

  # 6. Out of attempts for today. Keep looping (cheaply) so the session roll
  #    still resets us, but stop touching the Gateway.
  if [ "$fires" -ge "$MAX_FIRES_PER_SESSION" ]; then
    said_once "spent_$session" && {
      note "spent $MAX_FIRES_PER_SESSION attempts this session — still $state"
      notify "Options refresh failed ${MAX_FIRES_PER_SESSION}x today — still stale"
    }
    sleep 900; continue
  fi

  # 7. The gate that actually matters. Exit 0 = OK or SECDEF_DEGRADED, both of
  #    which can serve chains; 2 = DOWN (not running), 3 = WEDGED (only a full
  #    restart clears it — re-auth never has), 4 = SECDEF_DOWN (historically
  #    comes back on its own within the hour).
  if "$PY" "$DIR/pipeline/gateway_watch.py" >/dev/null 2>&1; then
    verdict="$("$PY" -c "import json;print(json.load(open('$DIR/data/gateway_status.json'))['verdict'])" 2>/dev/null || echo '?')"
    fires=$(( fires + 1 ))
    RUNENV=""
    [[ "$state" == STALE-OI* ]] && RUNENV="OPT_MODE=full"
    [[ "$catchup" == 1 ]] && RUNENV="$RUNENV FORCE_RUN=1"
    note "gateway $verdict during $phase — firing run_options.sh (attempt $fires/$MAX_FIRES_PER_SESSION) [$state]${RUNENV:+ env:$RUNENV}"
    notify "Gateway healthy — starting options refresh ($fires/$MAX_FIRES_PER_SESSION)"

    # Synchronous: the run holds the lock for its whole duration, so blocking
    # here is what keeps this loop from racing its own child.
    env $RUNENV bash "$DIR/run_options.sh" >> "$DIR/data/cron_options.log" 2>&1
    note "run_options.sh rc=$? — $(opts_state)"
    [[ "$(opts_state)" == FRESH* ]] && notify "Options chain refreshed"
    sleep 600                       # let the Gateway settle before another try
  else
    verdict="$("$PY" -c "import json;print(json.load(open('$DIR/data/gateway_status.json'))['verdict'])" 2>/dev/null || echo '?')"
    # THE SIGNAL THAT WAS MISSING. Five sessions died on "Gateway not running"
    # with no banner at all, because the old fail_notify only fired from inside
    # a rung that had already decided to abort. Only the owner can start a
    # stopped Gateway or restart a wedged one, so say it once, early, per
    # session — while the session is still live enough to save.
    if said_once "gw_${verdict}_$session"; then
      case "$verdict" in
        DOWN)    note "gateway DOWN during $phase — owner must start IB Gateway"
                 notify "IB Gateway is not running — options chain is stale, start it to refresh" ;;
        WEDGED)  note "gateway WEDGED during $phase — needs a full restart (re-auth will not clear it)"
                 notify "IB Gateway is wedged — a full RESTART is needed (re-auth will not clear it)" ;;
        *)       note "gateway $verdict during $phase — waiting" ;;
      esac
    fi
    if [[ "$catchup" == 1 ]]; then sleep 900; else sleep 180; fi
  fi
done
