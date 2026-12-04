#!/bin/sh
# One price engine, launched by the parallel block in run_all.sh via
# `xargs -P N -n 1`. Exists as a FILE rather than an inline `xargs -I {}`
# template because macOS xargs has a small -I replacement buffer and this
# project's absolute paths ("$HOME/Trading View/sp500-dashboard") overflow
# it — the inline form dies with "command line cannot be assembled, too long"
# before running anything. Taking the engine name as $1 keeps the command line
# short and the quoting trivial.
#
# Writes its own timing line so a parallel run keeps the same run_timings.tsv
# shape a sequential one produces, and never fails the caller: the block reports
# a non-zero rc from the log, exactly as the sequential path did.
set -u
DIR="$(cd "$(dirname "$0")/.." && pwd)"
PY="${PY:-/Library/Frameworks/Python.framework/Versions/3.13/bin/python3}"
e="$1"
t0=$(date +%s)
rc=0
"$PY" "$DIR/pipeline/$e.py" > "$DIR/logs/par_$e.log" 2>&1 || rc=$?
printf '%s\t%s\t%d\t%d\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$e" \
       "$(( $(date +%s) - t0 ))" "$rc" >> "$DIR/data/run_timings.tsv"
exit 0
