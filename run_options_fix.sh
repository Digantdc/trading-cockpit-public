#!/usr/bin/env bash
# run_options_fix.sh — one-shot catch-up for the US options + OI tabs after an
# IB Gateway outage. Runs the parallel IBKR options engine in FULL mode (IV *and*
# fresh OI books, since the carried-forward OI snapshot went stale during the
# outage), then rebuilds and publishes the public site.
#
# Detached by design: nohup this and watch data/options_fix.log.
set -uo pipefail
DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$DIR"
PY="/Library/Frameworks/Python.framework/Versions/3.13/bin/python3"

echo "=== options fix run $(date '+%F %T %z') ==="

if ! nc -z -w 3 127.0.0.1 4001; then
  echo "ABORT: IB Gateway :4001 not reachable — nothing fetched, live snapshot untouched"
  exit 1
fi
# NOTE: nc only proves the local SOCKET is up. On 2026-08-13 this check passed while
# the Gateway's uplink to IBKR was dead (error 1100), and the run spent 14.5h
# harvesting timeouts. The real check is gateway_health_gate() inside the engine,
# which aborts on a failed clock read or contract lookup. Do not rely on this line.

# IV history first: it seeds iv_rank/iv_pctile for the options assembly, and it is
# cheap after the initial backfill (short top-up duration per symbol). Non-fatal by
# design — if it fails the options engine still runs and rv_pctile remains the read.
"$PY" "$DIR/pipeline/fetch_iv_history.py" || echo "WARN: IV history step failed — iv_rank stays null this run"

"$PY" "$DIR/pipeline/run_options_parallel.py" 3 --full
rc=$?
echo "options engine rc=$rc"

if [[ $rc -ne 0 ]]; then
  echo "ABORT: options engine failed — keeping previous options/oi.json (never-Yahoo policy)"
  exit $rc
fi

# Derived engines, in dependency order. Both read the JSON the options engine just
# wrote, so they run AFTER it and only when it succeeded. Non-fatal: the wing and
# audit tabs are additive, and a failure in either must never block publishing an
# otherwise-good options refresh.
"$PY" "$DIR/pipeline/engine_options_wings.py" || echo "WARN: wing engine failed — Wing columns stay null"
"$PY" "$DIR/pipeline/engine_options_audit.py" || echo "WARN: tag audit failed — options_audit.json not refreshed"
# Options Picks LAST: it reads options.json + oi.json + options_wings.json, so it
# needs all three current. Non-fatal like the others.
"$PY" "$DIR/pipeline/engine_options_picks.py" || echo "WARN: options picks failed — previous picks stay up"

echo "--- publishing ---"
"$DIR/deploy_public.sh"
echo "=== options fix done $(date '+%F %T %z') ==="
