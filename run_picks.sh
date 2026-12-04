#!/bin/zsh
# Daily Picks — 21:00 SGT (US) / 10:45 SGT (India), Mon–Fri, plus a retry ladder
# every 30 minutes for three hours after each.
#
# WHY THIS TIME (owner asked for 9pm SGT):
#   21:00 SGT = 08:00 ET, ninety minutes before the US open. The freshest data at
#   that moment is the 06:15 SGT settled-close run from the same morning, i.e. the
#   PRIOR US close — exactly what a pre-market list should be built on. The 22:30
#   SGT job runs later and in-session, so it cannot feed this and is not wanted to:
#   picking off a half-formed intraday bar is how you end up chasing.
#
# WHY THE LADDER (2026-08-12/13): the machine sleeps with the lid shut. launchd
# fires the missed job inside a two-second dark-wake, the network is not up, and
# the run dies. The extra calendar slots are on the SAME launchd label, so macOS
# will never run two copies at once — that is the lock. Each attempt is idempotent:
# once the day is resolved it exits in about a second, so six spare slots cost
# nothing on a normal day.
#
# WHAT STOPS THE LADDER is data validity, not the clock. engine_picks refuses to
# screen once the in-session run has replaced the pre-open inputs with live
# intraday bars, and exits 0 — a decision, not a failure. Only genuinely stale
# inputs (the settled-close refresh never landed) exit non-zero and are worth
# another attempt.
#
# The screen itself lives in pipeline/engine_picks.py. This wrapper exists to
# (a) fix the launchd environment, (b) skip instantly if the day is done, and
# (c) CHAIN THE DEPLOY, so the site publishes without anyone being around.
set -uo pipefail

PY="/Library/Frameworks/Python.framework/Versions/3.13/bin/python3"
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"
source "$DIR/pipeline/run_guard.sh"

# launchd hands the job an empty HOME, which makes wrangler resolve its cache
# under "/" and fail every publish. Same fix deploy_public.sh carries.
export HOME="${HOME:-/Users/$(/usr/bin/id -un)}"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

MARKET="${MARKET:-US}"
case "$MARKET" in
  US) MKT_TZ="America/New_York" ;;
  IN) MKT_TZ="Asia/Kolkata" ;;
  *)  echo "unknown MARKET=$MARKET"; exit 2 ;;
esac
# The pick is dated in its own market's timezone, matching engine_picks.market_today.
# That keeps every rung of the ladder on ONE pick date even when a late attempt has
# crossed midnight in Singapore.
PICK_DATE=$(TZ="$MKT_TZ" date +%F)
MARKER="$DIR/data/run_state/picks_${MARKET}_${PICK_DATE}.done"

echo "=== picks run ($MARKET, pick date $PICK_DATE) $(date '+%Y-%m-%d %H:%M:%S %Z') ==="

# ---- chain the US options chain off this job (2026-08-24, owner's call) ----
# "options pick should run whenever market is open — run it with Daily Picks."
#
# PLACED BEFORE THE MARKER FAST-PATH ON PURPOSE. The obvious spot is the tail of
# the script, and it is wrong: once a pick is logged every later rung exits at the
# marker check just below, so on a normal day — where the 21:00 rung succeeds — options
# would be kickstarted exactly once, at 09:00 ET, ninety minutes before OPRA opens.
# Six in-session attempts would silently become zero. Whether the options chain
# should run has nothing to do with whether a pick was already logged, so the
# kickstart happens on EVERY rung of this ladder, done or not.
#
# NOT inline and NOT co-fired, for two more reasons:
#
#   1. THIS JOB IS PRE-MARKET BY DESIGN. Its first US rung is 21:00 SGT = 08:00 ET,
#      because a pre-open list should be built on the prior settled close. OPRA is
#      shut then. run_options.sh asks the NY clock itself (us-phase) and skips in
#      under a second while the market is closed, so the early rungs cost nothing
#      and the 21:30 SGT rung onward — after 09:30 ET — do the real work.
#   2. IT MUST NOT BLOCK THIS LABEL. A chain walk runs for hours; launchd will not
#      start a second copy of a label that is still running, so an inline call
#      would swallow Daily Picks' own 30-minute retry ladder for the rest of the
#      night. `launchctl kickstart` hands it to its OWN label, whose one-copy rule
#      also stops it racing the options ladder — on top of run_options.sh's lock.
#
# Net: options gets ~16 attempts a session (this ladder's 7 plus its own 10)
# instead of the 5 that let 2026-08-18..21 go dark. Extras are free once done.
# RETIRED 2026-09-05 (run consolidation): the kickstart block that fired the
# options ladder from every picks rung. Options now has its own three slots
# (23:35 / 04:30 / 05:30 SGT) and this script is no longer on a launchd ladder,
# so the kickstart would only add a redundant rung. run_picks.sh stays on disk
# as a hand-run tool; the scheduled path is run_close_refresh.sh.

# Fast path for the retry slots: nothing to do, and above all no 60 MB rebuild
# and re-publish of a site that is already current.
if [[ -f "$MARKER" ]]; then
  echo "already resolved: $(cat "$MARKER")"
  exit 0
fi

# Only the US run is calendar-gated on the US session; the India run has its own
# holiday calendar and is left to the engine (a no-pick day simply logs nothing).
if [[ "$MARKET" == "US" ]]; then
  if [[ "${FORCE_RUN:-0}" != "1" ]] && ! "$PY" "$DIR/pipeline/market_calendar.py" --check-us; then
    echo "SKIP: no US session on this UTC date — $("$PY" "$DIR/pipeline/market_calendar.py" --why)."
    exit 0
  fi
fi

# Short job, so hold the dark-wake window open for its duration — see run_guard.sh.
# This is not a standing "never sleep" setting; the assertion dies with this script.
keep_awake_while_running

# The screen itself reads only local files, so it runs BEFORE any network wait —
# a lost network should never cost us the pick, only the publish.
"$PY" "$DIR/pipeline/engine_picks.py" "--market=$MARKET"
rc=$?

if [[ $rc -eq 4 ]]; then
  # Stale inputs: the settled-close refresh has not landed. picks.json was still
  # rewritten (past picks re-scored), so publishing is right — but say so, once.
  echo "STALE inputs — no pick logged for $PICK_DATE; the next ladder slot will retry"
  notify_once "picks_${MARKET}_${PICK_DATE}" "Daily Picks" \
    "$MARKET $PICK_DATE: inputs stale, no pick yet — retrying every 30 min"
elif [[ $rc -ne 0 ]]; then
  echo "engine_picks failed rc=$rc — not publishing a half-written picks.json"
  notify_once "picks_${MARKET}_${PICK_DATE}" "Daily Picks" \
    "$MARKET $PICK_DATE: engine_picks failed (rc=$rc)"
  exit $rc
fi

# Home feed (2026-09-03): one ~90KB file the Home tab paints from; rebuilt after every step that moves a source.
"$PY" "$DIR/pipeline/build_home.py" || echo "WARN: build_home failed — home.json stays at its last build"
# Standing directive: the deploy is part of the job, never a manual follow-up.
# One retry, because the failure mode here is a network that is seconds from
# being up, not a broken credential (2026-08-12/13: three deploys lost that way).
publish() { PUBLISH_STRICT=1 bash "$DIR/deploy_public.sh"; }
if ! publish; then
  echo "publish failed — waiting for the network and trying once more"
  if net_wait 240 dash.cloudflare.com && publish; then
    echo "publish: succeeded on retry"
  else
    echo "publish: still failing — local data is current, the live site is not"
    notify_once "publish_${MARKET}_${PICK_DATE}" "Daily Picks" \
      "$MARKET $PICK_DATE: picks are local-only, publish to markets.digantdc.com failed"
  fi
fi

echo "=== picks done rc=$rc $(date '+%H:%M:%S') ==="
exit $rc
