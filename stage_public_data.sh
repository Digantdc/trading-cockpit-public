#!/bin/bash
# stage_public_data.sh — refresh ONLY the data files inside web_public/ (uploads nothing).
#
# Why (2026-10-13). web_public/ is the snapshot of what is live. While .deploy-hold is up nothing
# rebuilds it, so the public DATA froze together with the held code: the site sat at Fri 9 Oct
# while every nightly run kept refreshing web/data locally. This script moves the data alone:
# it builds the sanitised public copy of the working tree in a staging folder (build_public.sh's
# own steps, output redirected — so the paper book, Home track record and Macro insight private
# rows are stripped exactly as in a full build), then copies only data/, bonds/data/ and
# nation/data/ over web_public/. Code files (JS, CSS, HTML) in web_public/ are never touched.
#
# Called by deploy_public.sh when .deploy-hold carries a `data: flow` line; safe to run by hand.
# Exit 0 = web_public/ now holds tonight's data; non-zero = web_public/ left as it was.
set -euo pipefail
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

DIR="$(cd "$(dirname "$0")" && pwd)"
SNAP="$DIR/web_public"
STAGE_ROOT="$DIR/data/run_state/public_stage"
STAGE="$STAGE_ROOT/web_public"
SITE="${PUBLIC_SITE_URL:-https://markets.digantdc.com}"
# Data files that belong to a feature still under review: they stay local until it ships.
HELD_DATA=(book.json)   # alerts_feed released 2026-10-19 (owner: publish); book.json stays private
cd "$DIR"

say() { echo "stage_public_data: $*"; }

[[ -d "$SNAP/data" ]] || { say "no web_public/ snapshot to lay data over"; exit 1; }

# The snapshot must still be the live build — otherwise the upload that follows would carry more
# than data. Compared on the two files every held change touches.
for f in app.js styles.css; do
  live="$(curl -s --max-time 30 "$SITE/$f" | md5 -q)"
  if [[ "$live" != "$(md5 -q "$SNAP/$f")" ]]; then
    say "ABORT — web_public/$f is not what $SITE serves; the snapshot is not the live build"; exit 2
  fi
done

# build_public.sh with its output redirected. Each anchor must match exactly once, so a change
# to that script's first lines stops this one instead of silently building somewhere else.
if [[ "$(grep -c '^DIR="\$(cd "\$(dirname "\$0")" && pwd)"$' build_public.sh)" != 1 ||
      "$(grep -c '^OUT="\$DIR/web_public"$' build_public.sh)" != 1 ]]; then
  say "ABORT — build_public.sh changed shape; update the anchors in $0"; exit 2
fi
rm -rf "$STAGE_ROOT"; mkdir -p "$STAGE_ROOT"
sed -e "s|^DIR=\"\\\$(cd \"\\\$(dirname \"\\\$0\")\" \&\& pwd)\"\$|DIR=\"$DIR\"|" \
    -e "s|^OUT=\"\\\$DIR/web_public\"\$|OUT=\"$STAGE\"|" build_public.sh > "$STAGE_ROOT/build_stage.sh"
grep -q "^OUT=\"$STAGE\"\$" "$STAGE_ROOT/build_stage.sh" || { say "ABORT — output redirect failed"; exit 2; }
bash "$STAGE_ROOT/build_stage.sh" > "$STAGE_ROOT/build.log" 2>&1 || { say "ABORT — staging build failed (see $STAGE_ROOT/build.log)"; exit 3; }

EXCL=()
for f in "${HELD_DATA[@]}"; do EXCL+=(--exclude "$f"); done
: > "$STAGE_ROOT/changed.txt"
for sub in data bonds/data nation/data; do
  [[ -d "$STAGE/$sub" && -d "$SNAP/$sub" ]] || { say "skip $sub (missing on one side)"; continue; }
  # no --delete: a file the new build no longer writes stays as it is rather than vanishing
  # from under code that may still read it.
  rsync -ac --itemize-changes "${EXCL[@]}" "$STAGE/$sub/" "$SNAP/$sub/" \
    | grep -E '^>f' | sed "s|^[^ ]* |$sub/|" >> "$STAGE_ROOT/changed.txt" || true
done
rm -rf "$STAGE"

big="$(find "$SNAP" -type f -size +24M | sed "s|$SNAP/||" | tr '\n' ' ')"
[[ -z "$big" ]] || say "WARN over 24 MiB (the Pages cap is 25): $big"
say "OK — $(wc -l < "$STAGE_ROOT/changed.txt" | tr -d ' ') data file(s) refreshed in web_public/ (code untouched; list in data/run_state/public_stage/changed.txt)"
