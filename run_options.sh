#!/bin/zsh
# run_options.sh — the US options chain, end to end, on the US session calendar.
#
# WHY THIS EXISTS AS ITS OWN JOB (2026-08-18, owner's call).
#   Until now the raw chain was fetched at the tail of run_all.sh and the three
#   DERIVED engines (wings, tag audit, Options Picks) lived only in the manual
#   one-shot run_options_fix.sh, which is in no launchd job. So Options Picks only
#   moved when that script was run by hand: it sat at 2026-08-14 for four days
#   while every other tab was current. Bolting the derived engines onto the
#   nightly fixed the "never scheduled" half but left the real coupling in place —
#   this is US-only work, and it was riding on a 46-minute run whose other 40
#   minutes are Asia, India, FX and macro, sharing a machine with a 12:00 SGT
#   India job that ran TEN AND A HALF HOURS on 2026-08-18 and overlapped it.
#   Nothing in the chain reads an Indian row (checked: no india/NSE/.NS reference
#   in any of the three engines; India options are a separate file on a separate
#   job off live TradingView chains). So it runs on its own, on the US calendar.
#
# WHAT MAKES IT SELF-HEALING. The 4-day outage lasted 4 days because ONE attempt
# per night failed and nothing ever retried. Here a failed Gateway leaves NO done
# marker, so every later rung of the ladder tries again — the moment the Gateway
# is back the chain refreshes inside the same session, without anyone noticing it
# had broken. A success marks the session done and every remaining rung exits in
# about a second.
#
# Usage: ./run_options.sh [--no-publish]   (FORCE_RUN=1 ignores the calendar gate,
#        OPT_MODE=full forces fresh OI books instead of the --auto FAST/FULL pick)
set -uo pipefail

PY="/Library/Frameworks/Python.framework/Versions/3.13/bin/python3"
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"
source "$DIR/pipeline/run_guard.sh"

# launchd hands the job an empty HOME, which makes wrangler resolve its cache
# under "/" and fail every publish. Same fix deploy_public.sh and run_picks.sh carry.
export HOME="${HOME:-/Users/$(/usr/bin/id -un)}"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

PUBLISH=1
[[ "$*" == *--no-publish* ]] && PUBLISH=0

# The session is dated in NEW YORK, not Singapore — the retry rungs run at 00:30
# to 03:30 SGT, which is still the same US afternoon. Dating the marker locally
# would roll it over at SGT midnight and re-run a session that was already done,
# the same trap run_picks.sh documents for its own ladder.
SESSION=$(TZ=America/New_York date +%F)
MARKER="$DIR/data/run_state/options_US_${SESSION}.done"

echo "=== options run (US session $SESSION) $(date '+%Y-%m-%d %H:%M:%S %Z') ==="

# as_of (YYYY-MM-DD) of a web/data file, or "" when unreadable.
asof() { "$PY" -c 'import json,sys;print(str(json.load(open(sys.argv[1])).get("as_of",""))[:10])' "$1" 2>/dev/null || echo ""; }

# Fast path for the ladder: this session is already in the can.
# OI rule (2026-11-12): a session is only "in the can" when oi.json carries the board's date
# too. A FAST walk dates oi.json by the snapshot it carries, so a marker written over a FAST
# board left the open-interest tab a session behind and stood every later rung and the
# watchdog down on it ("1 of 65 feeds stranded: oi", 11-12). Such a run continues, for the OI.
if [[ -f "$MARKER" ]]; then
  M_BOARD=$(asof "$DIR/web/data/options.json"); M_OI=$(asof "$DIR/web/data/oi.json")
  if [[ -z "$M_OI" || -z "$M_BOARD" || ! "$M_OI" < "$M_BOARD" ]]; then
    echo "already resolved: $(cat "$MARKER")"
    exit 0
  fi
  echo "marker present but oi.json $M_OI < board $M_BOARD — continuing for the OI books"
fi

# ---- session gate -------------------------------------------------------
# WHY A PHASE, NOT A DATE (2026-08-24). This used to be `--check-us`, which only
# asks "is today a trading day". Every rung on a trading day passed it, including
# ones that land at 04:00 ET with the market shut — and because the rungs are
# pinned to a SINGAPORE wall clock while the SGT->ET offset moves an hour at the
# US DST boundary, a ladder tuned in August points at the wrong hours in December.
# Asking the question in New York makes the ladder self-aligning: the same plist
# is right all year, and rungs that fall outside the session cost milliseconds.
PHASE=$("$PY" "$DIR/pipeline/market_calendar.py" --us-phase 2>/dev/null || echo unknown)
NYNOW=$(TZ=America/New_York date '+%H:%M %Z')
if [[ "${FORCE_RUN:-0}" != "1" ]]; then
  case "$PHASE" in
    open|post) : ;;
    pre)
      echo "SKIP: US session has not opened yet (NY $NYNOW) — a later rung takes it."
      exit 0 ;;
    *)
      echo "SKIP: US market closed — $("$PY" "$DIR/pipeline/market_calendar.py" --why), NY $NYNOW."
      echo "      This job is US-only by design; Asia trading today is not its business."
      exit 0 ;;
  esac
fi
echo "US session phase: $PHASE (NY $NYNOW)"

# ---- single-runner lock -------------------------------------------------
# launchd will not start a second copy of this LABEL while one is running, but
# nothing stopped a hand-run ./run_options.sh landing on top of a live ladder
# rung: two engines against one Gateway on the same clientId, both losing. The
# denser ladder makes that collision much likelier, so it gets a real lock.
# mkdir is atomic on APFS, so the directory IS the lock; a stale one left by a
# killed run is cleared on the PID check rather than by guessing at an age.
mkdir -p "$DIR/data/run_state"
LOCK="$DIR/data/run_state/options.lock"
if ! mkdir "$LOCK" 2>/dev/null; then
  LKPID=$(cat "$LOCK/pid" 2>/dev/null || echo "")
  if [[ -n "$LKPID" ]] && kill -0 "$LKPID" 2>/dev/null; then
    echo "SKIP: another options run is live (pid $LKPID) — leaving it to finish."
    exit 0
  fi
  echo "clearing stale lock (pid ${LKPID:-unknown} is gone)"
  rm -rf "$LOCK"
  mkdir "$LOCK" 2>/dev/null || { echo "ABORT: cannot take the options lock"; exit 1; }
fi
echo $$ > "$LOCK/pid"
trap 'rm -rf "$LOCK"' EXIT INT TERM


# Hold the dark-wake window open. A deliberate divergence from run_guard.sh's
# "short jobs only" note: the late rungs fire at 01:30-03:30 SGT with the lid
# shut, and a run that dies halfway leaves no marker and burns the rest of the
# ladder. The assertion dies with this process, so it is at most one fetch long.
keep_awake_while_running

# ---- how long has this been broken --------------------------------------
# missed_sessions: consecutive US sessions, this one included, with no done
# marker. The 08-15..08-21 outage ran FOUR sessions deep before anyone looked,
# because notify_once fires once per session and four once-per-session banners
# read like four unrelated hiccups rather than one thing that has been dead all
# week. Past the second session the banner says how many sessions are gone,
# which is the part that actually makes someone go and look at the Gateway.
missed_sessions() {
  "$PY" -c '
import sys, pathlib
sys.path.insert(0, sys.argv[1])
import pandas as pd
from market_calendar import is_us_session, last_us_session
state = pathlib.Path(sys.argv[2])
# The done-marker scheme starts here. Without the floor the walk-back runs off
# the end of recorded history and reports the AGE OF THE SCHEME (15 sessions and
# counting) instead of the age of the outage (5) — a number that is wrong in the
# alarming direction. Inert after the first success, which stops the walk on its
# own marker.
EPOCH = pd.Timestamp("2026-08-18")
d, n = last_us_session(), 0
while d >= EPOCH and n < 30:
    # GLOB, not an exact name (fixed 2026-09-18). A marker renamed by hand —
    # options_US_2026-09-15.done.superseded-1140, left behind on 09-16 — is
    # invisible to an exact match, so the walk ran past a session that HAD
    # refreshed (options.json still carries 2026-09-15) all the way back to the
    # 09-04 marker and every banner since has said "9 US sessions with no
    # options refresh" over a three-session outage. A counter that overstates
    # is not the safe direction here: it is the number that is supposed to make
    # someone go and look at the Gateway, and one that is visibly wrong gets
    # discounted. A suffix on the marker for a session still means it ran.
    if list(state.glob(f"options_US_{d.date()}.done*")):
        break
    n += 1
    d -= pd.Timedelta(days=1)
    while not is_us_session(d):
        d -= pd.Timedelta(days=1)
print(n)
' "$DIR/pipeline" "$DIR/data/run_state" 2>/dev/null || echo 1
}

# fail_notify <detail> — one banner per rung once this is more than a one-off.
fail_notify() {
  local n msg
  n=$(missed_sessions)
  msg="$SESSION: $1"
  if [[ "$n" =~ '^[0-9]+$' ]] && (( n >= 2 )); then
    msg="$n US sessions with no options refresh — $1"
    # Re-arm: below two sessions this stays a single quiet banner, at or above it
    # every remaining rung says so again. It goes quiet by itself the moment a
    # run succeeds, so the noise only ever lasts as long as the outage.
    rm -f "$DIR/data/run_state/notified_options_${SESSION}"
  fi
  notify_once "options_${SESSION}" "Options chain" "$msg"
}

# tv_fallback — the TradingView IV board, for a rung where IBKR produced nothing (2026-10-13).
# WHY. The whole options family waited on the Gateway: it sat at 09-15 for 19 sessions while
# every failed rung exited with the board untouched. TradingView's anonymous options surface
# carries US chains (bid/ask, IV, greeks, 15-min delayed — and NO open interest), so the IV
# half can refresh without a Gateway: pipeline/engine_options_tv_us.py builds a candidate and
# --merge-live swaps the US rows in behind its own guards (QA-passed, >=250 rows, never over
# an IBKR snapshot of this session). OI columns stay carried from the last IBKR snapshot with
# its date beside them; oi.json and the strategy board (its liquidity verdict needs real OI)
# are left alone. No done marker is written, so later rungs still try IBKR and an IBKR
# success replaces this board. At most one pull per TV_FALLBACK_GAP_H hours, never fatal.
tv_fallback() {
  surface_step    # p2-strikes: TradingView-only, so it does not wait on the Gateway either
  local stamp="$DIR/data/run_state/options_tv_${SESSION}.stamp" gap="${TV_FALLBACK_GAP_H:-3}"
  if [[ -f "$stamp" ]] && (( $(date +%s) - $(stat -f %m "$stamp") < gap * 3600 )); then
    echo "TV fallback: board already refreshed from TradingView $(( ($(date +%s) - $(stat -f %m "$stamp")) / 60 ))m ago — skipping"
    return 0
  fi
  echo "TV fallback: IBKR produced no board this rung — pulling the US chains from TradingView"
  "$PY" "$DIR/pipeline/engine_options_tv_us.py" --merge-live --promote-raw
  local trc=$?
  if [[ $trc -ne 0 ]]; then
    echo "TV fallback: no merge (rc=$trc; 3 = a guard refused, 1 = QA failed) — board unchanged"
    return 0
  fi
  touch "$stamp"
  "$PY" "$DIR/pipeline/engine_options_wings.py" || echo "WARN: wing engine failed — Wing columns stay null"
  "$PY" "$DIR/pipeline/engine_options_picks.py" || echo "WARN: options picks failed — previous picks stay up"
  "$PY" "$DIR/pipeline/engine_option_models.py" || echo "WARN: model lab failed — models.json stays at its last date"
  "$PY" "$DIR/pipeline/engine_option_lenses.py" || echo "WARN: option lenses failed — option_lenses.json stays at its last date"
  "$PY" "$DIR/pipeline/build_options_desk.py" || echo "WARN: options desk build failed — odesk/ stays at its last build"
  "$PY" "$DIR/pipeline/build_home.py" || echo "WARN: build_home failed — home.json stays at its last build"
  "$PY" "$DIR/pipeline/run_status.py" --refresh-dates || echo "note: run_status dates refresh failed"
  if [[ "$PUBLISH" == "1" ]]; then
    PUBLISH_STRICT=1 bash "$DIR/deploy_public.sh" || echo "TV fallback: publish failed — local data is current, the live site is not"
  fi
  echo "TV fallback: options board refreshed from TradingView (IV side; OI carried from the last IBKR snapshot)"
  return 0
}

# surface_step — surface-grade chains for the vol surface (lane p2-strikes, 2026-10-23).
# WHY. The IBKR walk banks 1-3 strikes for most expiries (median name: 3 usable expiries, 21 OTM
# quotes after cleaning) — too thin for a volatility surface. TradingView returns every listed
# strike of an expiry in one POST with NO Gateway load, so pipeline/engine_surface_chains.py pulls
# 6-8 expiries x all strikes into its own dataset, data/surface_chains/<session>.parquet (no
# chain_history reader sees it), and build_vol_surfaces.py writes web/data/vol_surfaces.json.
# The engine banks only settled quotes of the panel's session (exit 2 = "not now", a later rung
# banks it); once banked it only re-joins IBKR OI. Never fatal: a failure here costs nothing else.
surface_step() {
  "$PY" "$DIR/pipeline/engine_surface_chains.py"
  local src=$?
  case $src in
    0|2) : ;;
    *) echo "WARN: surface chain pull failed (rc=$src) — data/surface_chains keeps its last session" ;;
  esac
  "$PY" "$DIR/pipeline/build_vol_surfaces.py" || echo "WARN: vol surface build failed — vol_surfaces.json stays at its last build"
  return 0
}

# The local API socket. This proves only that SOMETHING is listening — on
# 2026-08-13 it passed while the Gateway's uplink to IBKR was dead (error 1100)
# and the run spent 14.5h harvesting timeouts. gateway_health_gate() inside the
# engine is the real check; this one just fails fast and cheap.
#
# NOTE (2026-08-18): IBKR Desktop is not IB Gateway. It holds an OUTBOUND session
# to IBKR and opens no local listener unless the API is enabled in its settings,
# which is what broke this for four days. `lsof -nP -iTCP:4001 -sTCP:LISTEN` must
# show a LISTEN line; an ESTABLISHED outbound one is not the same thing.
# 2026-09-04 (W1-6): `nc -z` only answers "is anything listening", which cannot
# tell the two failure modes apart — and they need OPPOSITE remedies. DOWN means
# the process is not running and must be started. WEDGED means it IS running,
# every health probe says OK, and contract lookups hang forever with no 1102
# recovery; only a FULL owner restart clears that, and the engine's old
# "re-authenticate" advice is simply wrong for it. gateway_watch.py probes the
# socket, then tries one small bounded operation with a hard timeout, and
# classifies OK / DOWN / WEDGED / UNKNOWN — plus, since 2026-09-16, a secdef probe
# (reqSecDefOptParams on AAPL + a rotating ETF) that yields SECDEF_DEGRADED (exit 0,
# safe to fire) or SECDEF_DOWN (exit 4: TWS answers contract lookups but no secdef,
# so every uncached chain would time out — wait, do not restart-for-wedge) — with
# the evidence and the correct remedy for each. Read-only: it never restarts or
# re-authenticates anything.
"$PY" "$DIR/pipeline/gateway_watch.py"
gw_rc=$?
if [[ $gw_rc -ne 0 ]]; then
  echo "ABORT: Gateway not ready — nothing fetched, live snapshot untouched"
  sed 's/^/  /' "$DIR/data/gateway_status.json" 2>/dev/null
  # The remedy line comes from the classifier, so the alert names the right fix
  # instead of the generic one that sent past sessions chasing re-auth.
  gw_remedy=$("$PY" -c 'import json,sys;print(json.load(open(sys.argv[1])).get("remedy",""))' \
              "$DIR/data/gateway_status.json" 2>/dev/null)
  fail_notify "IB Gateway not ready (${gw_remedy:-see data/gateway_status.json}) — the ladder retries hourly"
  tv_fallback
  exit 1        # no marker on purpose: the next rung tries again
fi

# IV history first: it seeds iv_rank/iv_pctile for the options assembly, and those
# are the ONLY measured inputs the picks engine has (the direction lean is not).
# It was stranded in run_options_fix.sh too, which is why iv_history.parquet had
# not moved since 2026-08-15. Non-fatal: without it rv_pctile remains the read.
# Skip the top-up when the parquet was already refreshed this session: the step costs
# ~36 min at 4.8s/sym, and re-running it inside a re-kick after a TWS restart eats most
# of the window a freshly restarted TWS stays healthy (owner, 2026-09-16). IV_MAX_AGE_H=0
# forces the top-up.
IV_MAX_AGE_H="${IV_MAX_AGE_H:-10}"
IV_PQ="$DIR/data/iv_history.parquet"
if [[ "$IV_MAX_AGE_H" != "0" && -f "$IV_PQ" ]] && (( $(date +%s) - $(stat -f %m "$IV_PQ") < IV_MAX_AGE_H * 3600 )); then
  echo "IV history: parquet refreshed $(( ($(date +%s) - $(stat -f %m "$IV_PQ")) / 60 ))m ago — skipping the top-up (IV_MAX_AGE_H=$IV_MAX_AGE_H)"
else
  "$PY" "$DIR/pipeline/fetch_iv_history.py" || echo "WARN: IV history step failed — iv_rank stays null this run"
fi

"$PY" "$DIR/pipeline/run_options_parallel.py" 3 "--${OPT_MODE:-auto}"
rc=$?
# rc 75 = the close job rolled the panel to a new session while the workers walked; the
# chains belong to the old session. Walk once more for the new one (2026-11-12).
if [[ $rc -eq 75 ]]; then
  echo "panel rolled mid-walk — re-running the walk for the new session"
  "$PY" "$DIR/pipeline/run_options_parallel.py" 3 "--${OPT_MODE:-auto}"
  rc=$?
fi
PARTIAL=0
if [[ $rc -ne 0 ]]; then
  # ---- ASSEMBLE-ONLY fallback (2026-09-24) -------------------------------
  # WHY. A walk that dies at 300/460 used to publish nothing at all: the rc
  # carried straight to exit and an entire night of banked chains sat in the
  # checkpoint while the board kept painting a date six sessions old. Fetching
  # and assembling are separate jobs and only the first needs a Gateway — the
  # 09-16 rescue proved it by rebuilding the whole family offline. This makes
  # that rescue automatic, behind two floors so it can never quietly downgrade
  # the board into a wall of blanks.
  #
  # Gate 1 (cheap, before doing any work): how many usable US chains the merged
  # checkpoint actually holds. 09-22 banked 44 — nowhere near a board.
  # Gate 2 (precise, after the assemble): how many rows the NEW options.json
  # carries with a LIVE-CHAIN iv30, against what the outgoing board carried.
  # That is the number a reader sees, and it is not "iv30 is not null" — iv30
  # also arrives modelled off the close (iv_src=close), which would have
  # flattered a thin assemble by ~70%. If the fresh board is materially thinner
  # than the one it replaces, the old files go back and nothing is published.
  FLOOR="${OPT_ASSEMBLE_FLOOR:-250}"
  MINPCT="${OPT_ASSEMBLE_MIN_PCT:-80}"
  GUARD="$DIR/pipeline/options_assemble_guard.py"
  banked=$("$PY" "$GUARD" --chains 2>/dev/null || echo 0)
  before=$("$PY" "$GUARD" --coverage "$DIR/web/data/options.json" 2>/dev/null || echo 0)

  if (( banked < FLOOR )); then
    echo "ABORT: options engine rc=$rc — only $banked usable US chains banked (floor $FLOOR); keeping previous options/oi.json (never-Yahoo policy)"
    fail_notify "options engine failed (rc=$rc), $banked chains banked — below the $FLOOR floor, tabs stay at their last date"
    tv_fallback
    exit $rc    # no marker, so the ladder retries and keeps topping the checkpoint up
  fi

  echo "FALLBACK: engine rc=$rc but $banked usable US chains are banked (floor $FLOOR) — assembling offline"
  cp "$DIR/web/data/options.json" "$DIR/data/options.json.bak_prefallback" 2>/dev/null
  cp "$DIR/web/data/oi.json"      "$DIR/data/oi.json.bak_prefallback"      2>/dev/null
  IBKR_OPT_ASSEMBLE_ONLY=1 "$PY" "$DIR/pipeline/engine_options_ibkr.py"
  arc=$?
  after=$("$PY" "$GUARD" --coverage "$DIR/web/data/options.json" 2>/dev/null || echo 0)
  need=$(( before * MINPCT / 100 ))

  if [[ $arc -ne 0 ]] || (( after < need )); then
    # Name the actual cause. These two failures want different responses — a
    # crashed assemble is a bug to read a traceback for, a thin one is just a
    # walk that did not get far enough — and conflating them in the log costs
    # whoever reads it at 03:00 the first ten minutes of the diagnosis.
    if [[ $arc -ne 0 ]]; then
      why="the offline assemble itself failed (rc=$arc)"
    else
      why="live-chain coverage $after < $need ($MINPCT% of $before)"
    fi
    echo "FALLBACK REJECTED: $why — restoring the previous board"
    [[ -f "$DIR/data/options.json.bak_prefallback" ]] && cp "$DIR/data/options.json.bak_prefallback" "$DIR/web/data/options.json"
    [[ -f "$DIR/data/oi.json.bak_prefallback" ]]      && cp "$DIR/data/oi.json.bak_prefallback"      "$DIR/web/data/oi.json"
    fail_notify "options engine failed (rc=$rc) and $why — tabs stay at their last date"
    tv_fallback
    exit $rc
  fi

  echo "FALLBACK ACCEPTED: live-chain coverage $after vs $before previously (floor $need) — continuing to the derived engines"
  PARTIAL=1
  rc=0
fi

# Bank the day's ledger: fold the per-symbol chain snapshots the fetch above
# just wrote (data/chain_history/<day>/<SYM>.parquet) into one normalized
# row-per-contract file, data/chain_history/<day>.parquet — the append-only
# history that makes structure-level options backtests possible from here on.
# No --date on purpose: it re-merges every banked day, so a session finished
# across several rungs (or topped up after this consolidation ran) self-heals
# on the next call. Prune only deletes day DIRS >5 days old after verifying
# every row is in the ledger — the strategy engine below reads the newest day
# dir, which is never touched. Non-fatal like every derived step.
"$PY" "$DIR/pipeline/archive_chains.py" --prune-days 5 || echo "WARN: chain archive failed — per-symbol snapshots stay under data/chain_history/$SESSION/"
# Surface-grade chains + web/data/vol_surfaces.json (p2-strikes; see surface_step above). Non-fatal.
surface_step

# Derived engines, in dependency order — picks reads options + oi + wings, so it
# runs last. All three non-fatal: these tabs are additive and a failure in one
# must never cost us an otherwise-good chain refresh.
"$PY" "$DIR/pipeline/engine_options_wings.py" || echo "WARN: wing engine failed — Wing columns stay null"
"$PY" "$DIR/pipeline/engine_options_audit.py" || echo "WARN: tag audit failed — options_audit.json not refreshed"
"$PY" "$DIR/pipeline/engine_options_picks.py" || echo "WARN: options picks failed — previous picks stay up"
# Strategy board. Reads the per-strike chains banked by the walk above and needs
# no Gateway of its own, so it is safe to re-run any time without another chain
# fetch. Non-fatal like the rest: an empty board must never cost a good chain.
"$PY" "$DIR/pipeline/engine_options_strategies.py" || echo "WARN: strategy board failed — options_strategies.json stays at its last date"
# Options Desk (lane P, 2026-10-23): web/data/odesk/ = index.json + one file per focus name
# (pipeline/odesk_focus.json), read from the chain and boards written above. Files only, no Gateway. Never fatal.
"$PY" "$DIR/pipeline/build_options_desk.py" || echo "WARN: options desk build failed — odesk/ stays at its last build"
# Model Lab. Runs LAST because it reads options.json, oi.json and the raw chain that the
# steps above have just written. Never fatal: its five faces degrade to nulls one model
# at a time rather than all together, so a partial chain still fills the Pricer and Edge
# faces even when no per-contract quote book came back.
"$PY" "$DIR/pipeline/engine_option_models.py" || echo "WARN: model lab failed — models.json stays at its last date"
# Model Lab v2 lenses. Reads models.json (just written), options.json, wings, the tag
# audit and the two parquets — no Gateway of its own, ~1s. Non-fatal: a stale
# option_lenses.json is a day-old Read, a missing one is an empty tab.
"$PY" "$DIR/pipeline/engine_option_lenses.py" || echo "WARN: option lenses failed — option_lenses.json stays at its last date"

# Home feed (2026-09-03): one ~90KB file the Home tab paints from; rebuilt after every step that moves a source.
"$PY" "$DIR/pipeline/build_home.py" || echo "WARN: build_home failed — home.json stays at its last build"
# Badge dates (2026-09-16): re-read every file's as_of into run_status.json so the
# LOCAL badge stops listing the chain a session behind the files this job just
# wrote. deploy_public.sh repeats it for the published copy.
"$PY" "$DIR/pipeline/run_status.py" --refresh-dates || echo "note: run_status dates refresh failed"
mkdir -p "$DIR/data/run_state"
# A fallback assemble publishes a REAL but incomplete board, so it must not close
# the session: without a marker the remaining ladder rungs — and the watchdog —
# keep firing, each one resuming the same checkpoint, walking a few hundred more
# chains and re-assembling on top. The board improves through the session instead
# of freezing at whatever the first failure happened to leave behind.
if [[ "$PARTIAL" == "1" ]]; then
  cov=$("$PY" "$DIR/pipeline/options_assemble_guard.py" --coverage "$DIR/web/data/options.json" 2>/dev/null || echo 0)
  echo "$(date '+%Y-%m-%d %H:%M:%S') partial assemble, live-chain coverage $cov" \
    > "$DIR/data/run_state/options_partial_${SESSION}.flag"
  echo "session left OPEN on purpose: partial board (live-chain coverage $cov) — later rungs will top it up"
else
  rm -f "$DIR/data/run_state/options_partial_${SESSION}.flag"
  # Board-date guard (2026-10-17). The board is dated by the PANEL (meta.json as_of),
  # and the panel only moves when the 06:15 close job lands. On 10-16 the 23:35 rung
  # (NY 11:35, mid-session) re-assembled the 10-15 board, wrote the 10-16 marker, and
  # every later rung — and the watchdog — stood down on it: the whole family sat a
  # session behind all weekend. A marker now needs a board that carries this session.
  BOARD=$("$PY" -c 'import json,sys;print(str(json.load(open(sys.argv[1])).get("as_of",""))[:10])' \
          "$DIR/web/data/options.json" 2>/dev/null || echo "")
  TARGET=$("$PY" -c 'import sys;sys.path.insert(0,sys.argv[1]);from market_calendar import last_us_session;print(last_us_session(sys.argv[2]).date())' \
           "$DIR/pipeline" "$SESSION" 2>/dev/null || echo "$SESSION")
  OI_ASOF=$(asof "$DIR/web/data/oi.json")
  if [[ -n "$BOARD" && ! "$BOARD" < "$TARGET" && -n "$OI_ASOF" && "$OI_ASOF" < "$BOARD" ]]; then
    echo "session left OPEN on purpose: board $BOARD but oi.json $OI_ASOF (FAST walk, OI carried) — the watchdog's OI catch-up retakes it"
  elif [[ -n "$BOARD" && ! "$BOARD" < "$TARGET" ]]; then
    echo "$(date '+%Y-%m-%d %H:%M:%S') chain + picks rebuilt" > "$MARKER"
  else
    echo "session left OPEN on purpose: board dated ${BOARD:-?} < session $TARGET (panel not rolled yet) — the close job or a later rung retakes it"
  fi
fi

if [[ "$PUBLISH" == "1" ]]; then
  # Standing directive: the deploy is part of the job, never a manual follow-up.
  publish() { PUBLISH_STRICT=1 bash "$DIR/deploy_public.sh"; }
  if ! publish; then
    echo "publish failed — waiting for the network and trying once more"
    if net_wait 240 dash.cloudflare.com && publish; then
      echo "publish: succeeded on retry"
    else
      echo "publish: still failing — local data is current, the live site is not"
      notify_once "publish_options_${SESSION}" "Options chain" \
        "$SESSION: options are local-only, publish to markets.digantdc.com failed"
    fi
  fi
fi

echo "=== options done $(date '+%H:%M:%S') ==="
