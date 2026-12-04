#!/bin/bash
# sync_cvw.sh — copy the Cockpit's chart-view engine into the Bonds and Nation sites (lane w1-bonds-nation, 2026-10-23).
#
# web/chart_views.js (+ .css) = CVW, the one-click secondary views (Curves · Heat map · 3D) and web/surface3d.js = S3D, the
# 3D engine, are owned by the main session and live ONLY in sp500-dashboard/web. Bonds & Credit (../bonds-dashboard/web)
# and the Nation Tracker (../sg-nation-tracker/web) are separate sites with their own web roots, so they carry byte-identical
# copies. NEVER edit a copy by hand: edit the source here, then run this script (the copies keep the same ship switch,
# CVW's PUBLIC_ON). tests/test_cvw_sync.py fails while a copy has drifted.
#
#   bash pipeline/sync_cvw.sh           # copy where different (atomic: temp file + rename), print what moved
#   bash pipeline/sync_cvw.sh --check   # exit 1 and list the drifted copies; writes nothing
#   bash pipeline/sync_cvw.sh --quiet   # copy, print only when something moved
set -u
DIR="$(cd "$(dirname "$0")/.." && pwd)"
SRC="$DIR/web"
FILES=(chart_views.js chart_views.css surface3d.js)
SITES=("$DIR/../bonds-dashboard/web" "$DIR/../sg-nation-tracker/web")
CHECK=0; QUIET=0
for a in "$@"; do
  [[ "$a" == "--check" ]] && CHECK=1
  [[ "$a" == "--quiet" ]] && QUIET=1
done
drift=0; moved=0
for site in "${SITES[@]}"; do
  [[ -d "$site" ]] || { [[ $QUIET -eq 1 ]] || echo "sync_cvw: skip (no site at $site)"; continue; }
  name="$(basename "$(dirname "$site")")"
  for f in "${FILES[@]}"; do
    src="$SRC/$f"; dst="$site/$f"
    [[ -f "$src" ]] || { echo "sync_cvw: ERROR source missing $src" >&2; exit 2; }
    if [[ -f "$dst" ]] && cmp -s "$src" "$dst"; then continue; fi
    if [[ $CHECK -eq 1 ]]; then
      echo "sync_cvw: DRIFT $name/web/$f"; drift=1; continue
    fi
    tmp="$dst.sync.$$"
    cp "$src" "$tmp" && mv -f "$tmp" "$dst" || { rm -f "$tmp"; echo "sync_cvw: ERROR copy failed $dst" >&2; exit 2; }
    echo "sync_cvw: updated $name/web/$f"; moved=$((moved + 1))
    idx="$site/index.html"   # cache buster: a copied file bumps its ?v= in that site's page (main session, 2026-10-24)
    if [[ -f "$idx" ]] && grep -q "$f?v=" "$idx"; then
      F="$f" perl -0pi -e 's/(\Q$ENV{F}\E\?v=)(\d+)/$1.($2+1)/ge' "$idx" && echo "sync_cvw: bumped ?v= of $f in $name/web/index.html"
    fi
  done
done
if [[ $CHECK -eq 1 ]]; then
  [[ $drift -eq 0 ]] && { [[ $QUIET -eq 1 ]] || echo "sync_cvw: copies match the source"; }
  exit $drift
fi
[[ $moved -eq 0 && $QUIET -eq 0 ]] && echo "sync_cvw: copies already match the source"
exit 0
