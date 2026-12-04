#!/usr/bin/env bash
# deploy_public.sh — build the sanitized public site and publish it to Cloudflare
# Pages.
#
# Safe to call from the nightly pipeline: if the tooling isn't set up yet (wrangler
# not installed, not logged in, or no project chosen) it SKIPS cleanly (exit 0) so it
# never breaks the pipeline and never takes the live site down. Once you've run the
# one-time setup, every nightly re-publishes automatically with no further changes.
#
# Project name resolution (first match wins):
#   1. $CF_PAGES_PROJECT   (env var)
#   2. <dir>/.cf-pages-project   (one-line marker file written during setup)
#
# --status-only : re-publish ONLY web/data/run_status*.json on top of the snapshot
#   already in web_public/, skipping the full rebuild. The pipelines publish as their
#   LAST step, which is still INSIDE the run — so the record they ship says
#   state="running" and the live badge read "refreshing…" forever (the wrappers write
#   the final ok/warn/failed record after the pipeline returns, too late for that
#   deploy). The wrappers now call this mode right after finalizing, which costs one
#   changed file instead of a 60 MB rebuild.
#
# Failure detection & STRICT (2026-09-25): wrangler can exit 0 on a real failure —
# e.g. a file over Pages' 25 MiB cap, or an expired OAuth token — so a non-zero
# exit isn't the only failure signal. The publish counts as FAILED if wrangler
# exits non-zero OR its own output contains an "[ERROR]" line. A failed publish
# still exits 0 by default; it only exits 3 when the run is STRICT (a --strict
# argument, PUBLISH_STRICT=1, or an interactive terminal — see the argument
# parsing and the note above the deploy command below for the exact precedence).
set -uo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"

# DEPLOY HOLD. If .deploy-hold exists, publish nothing and exit clean. Added
# 2026-08-23 so unreviewed dashboard changes cannot reach the public site on the
# next scheduled run just because the pipeline happens to fire. The nightly job
# calls this script as its last step, so without the hold any local edit is live
# within hours whether or not anyone looked at it.
#
# Release it with:  rm "$DIR/.deploy-hold"
# The file's contents are printed, so leave a note in it saying what is being held.
#
# A HOLD NEVER HOLDS DATA (owner, 2026-10-13: "always update all dashboards with latest
# data. There is no hold for it."). The hold used to publish nothing at all, so it froze
# the DATA together with the unreviewed code: the site sat at Fri 9 Oct for two sessions
# while every nightly run refreshed web/data locally. Now a hold keeps the CODE back and
# the data flows — the data files are laid over the live snapshot (stage_public_data.sh)
# and published; JS/CSS/HTML stay exactly as they are live. The one way to freeze data
# as well is a line starting `data: hold` in the note (for a held change that alters what
# an existing data file means), which restores the old publish-nothing behaviour.
DATA_ONLY=0
if [ -f "$DIR/.deploy-hold" ]; then
  if grep -qiE '^data: *hold' "$DIR/.deploy-hold"; then
    echo "deploy_public: HELD — .deploy-hold says 'data: hold', publishing nothing."
    sed 's/^/  /' "$DIR/.deploy-hold" 2>/dev/null
    echo "  release with: rm \"$DIR/.deploy-hold\""
    exit 0
  fi
  DATA_ONLY=1
  echo "deploy_public: HELD (code only) — .deploy-hold present: publishing data files, code stays as live."
  sed 's/^/  /' "$DIR/.deploy-hold" 2>/dev/null
fi
PROJECT="${CF_PAGES_PROJECT:-$(cat "$DIR/.cf-pages-project" 2>/dev/null || true)}"

# Argument and STRICT parsing (2026-09-25). Arguments may appear in any order.
#   --status-only : see the block below.
#   --data-only   : publish DATA only, exactly as under a .deploy-hold (stage_public_data.sh lays
#                   data/ over the live snapshot; JS/CSS/HTML stay as live). cockpit catchup uses it
#                   (2026-11-28) so an unattended data repair never ships a peer session's
#                   half-finished code.
#   --strict      : force STRICT on (see below), no matter what PUBLISH_STRICT is
#                   set to or whether this run is interactive.
STATUS_ONLY=0
CLI_STRICT=0
for arg in "$@"; do
  case "$arg" in
    --status-only) STATUS_ONLY=1 ;;
    --strict) CLI_STRICT=1 ;;
    --data-only) DATA_ONLY=1 ;;
  esac
done

# STRICT decides the exit code on a failed publish — see the PUBLISH_STRICT note
# above the deploy command below. Precedence: --strict always wins; otherwise
# PUBLISH_STRICT=1 forces STRICT on and PUBLISH_STRICT=0 forces it off; otherwise
# an interactive run (both stdin and stdout are a terminal) defaults to STRICT, on
# the theory that someone watching it run at a shell should see a real failure
# instead of a quiet "done.".
STRICT=0
if [[ $CLI_STRICT == 1 ]]; then
  STRICT=1
elif [[ "${PUBLISH_STRICT:-}" == "1" ]]; then
  STRICT=1
elif [[ "${PUBLISH_STRICT:-}" == "0" ]]; then
  STRICT=0
elif [[ -t 0 && -t 1 ]]; then
  STRICT=1
fi

# launchd hands the job a bare PATH (/usr/bin:/bin:/usr/sbin:/sbin) that excludes
# Homebrew, so the wrangler check below silently failed under the LaunchAgents and
# every scheduled run skipped the publish while manual terminal runs worked. Put the
# usual install prefixes back before looking.
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.npm-global/bin:$PATH"

# Keep a real HOME as a guard — `wrangler login` stored its OAuth token under
# ~/Library/Preferences/.wrangler, so a missing HOME would lose the credentials.
#
# Do NOT pre-create ~/.wrangler to "help" it: wrangler treats a legacy
# ~/.wrangler directory as its config home in preference to
# ~/Library/Preferences/.wrangler, where the token actually lives. Creating it
# orphaned the credentials and the deploy failed with "In a non-interactive
# environment ... set a CLOUDFLARE_API_TOKEN" (2026-07-30).
export HOME="${HOME:-/Users/$(/usr/bin/id -un)}"

# THE working directory matters, and launchd starts jobs in "/". None of the
# run_*.sh wrappers cd anywhere — they only capture $DIR in a subshell — so every
# scheduled publish inherited cwd=/ while manual terminal runs sat in the project.
# `wrangler pages deploy` puts its build cache in a PROJECT-RELATIVE .wrangler/cache,
# so from / it tried `mkdir /.wrangler/cache` on the read-only root and died with
# "A file or directory could not be found: Missing file or directory /.wrangler/cache".
# That is what kept the live site a day stale while localhost was current — HOME was
# a red herring, the failing run resolved its logs to /Users/... just fine (verified
# in ~/Library/Preferences/.wrangler/logs: the failing run logged `.env file not found
# at "/.env"`, the passing ones `at "<project>/.env"`). Anchor the cwd before wrangler.
cd "$DIR" || { echo "publish: cannot cd to $DIR — skipping"; exit 0; }

if ! command -v wrangler >/dev/null 2>&1; then
  echo "publish: wrangler not on PATH — skipping (setup: npm install -g wrangler && wrangler login)"
  exit 0
fi

if [[ -z "${PROJECT// }" ]]; then
  echo "publish: no Cloudflare Pages project set — skipping."
  echo "         set it once:  echo <project-name> > \"$DIR/.cf-pages-project\""
  exit 0
fi

# Re-read every dataset's as_of into the badge record before it is snapshotted
# (2026-09-16). The jobs that move datasets without owning a run record —
# run_options.sh, run_picks.sh, run_gap.sh, a manual assemble — all publish
# through here, and shipped a run_status.json whose `dates` still described the
# previous run: the live badge listed the options family a session behind files
# that were current. run_status.py is dependency-free and takes seconds; never fatal.
python3 "$DIR/pipeline/run_status.py" --refresh-dates \
  || echo "publish: dates refresh failed — badge dates may lag the files"

if [[ $STATUS_ONLY == 1 && -d "$DIR/web_public/data" ]]; then
  # patch the badge records into the existing snapshot; everything else is untouched,
  # so wrangler's hash dedupe uploads just these files.
  for f in "$DIR"/web/data/run_status*.json; do
    [[ -f "$f" ]] && cp "$f" "$DIR/web_public/data/"
  done
  echo "publish: status-only — refreshed run_status*.json in web_public/"
elif [[ $DATA_ONLY == 1 ]]; then
  # code is held: refresh the data inside the live snapshot, never rebuild it from web/
  "$DIR/stage_public_data.sh" || {
    echo "publish: FAILED — data staging failed — last live snapshot stays up."
    [[ $STRICT == 1 ]] && exit 3
    exit 0
  }
else
  [[ $STATUS_ONLY == 1 ]] && echo "publish: no web_public snapshot yet — doing a full build instead"
  "$DIR/build_public.sh" || { echo "publish: build failed — keeping last live snapshot"; exit 0; }
fi

# STRICT controls the exit code on a failed publish (see "Failure detection &
# STRICT" at the top of this file, and the argument parsing above) — 3 instead of
# the default 0. The nightly pipelines rely on the default so a bad publish never
# fails the run, but a caller that intends to RETRY the publish (run_picks.sh) has
# to be able to tell success from failure — on 2026-08-12/13 three deploys died on
# a sleeping machine's dead network and every one of them reported success.
# Self-heal (2026-09-02): wrangler uploads in 40MB batches and this network resets those
# mid-body (EPIPE/ECONNRESET — 7 failed deploys). 8MB batches publish cleanly. A wrangler
# upgrade restores the 40MB constant, so re-apply the patch whenever it is found.
# CONTENT HASHES (2026-10-19, load-time work): every publish path — full build, data-only under a hold,
# --status-only — re-stamps web_public/ right before upload, so the hash map inlined in each index.html
# matches the data files being shipped (a stale map would make browsers keep yesterday's file: the URL IS
# the version). No --code here: the code refs stay exactly as the snapshot has them, which under a hold is
# the live code. Idempotent on an unchanged snapshot. See pipeline/stamp_public.py.
if ! python3 "$DIR/pipeline/stamp_public.py" "$DIR/web_public"; then
  echo "publish: FAILED — stamp_public.py failed (hash map not refreshed) — last live snapshot stays up."
  exit $(( STRICT == 1 ? 3 : 0 ))
fi

WR_CLI="$(dirname "$(readlink -f "$(command -v wrangler)")")/../wrangler-dist/cli.js"
# 2026-12-04: 8MB batches failed three times running on a 14k-file upload (EPIPE / "other side closed"); 4MB went
# through first time (14,386 files, 894 s). Patch either constant down to 4MB.
if [ -f "$WR_CLI" ] && grep -qE 'MAX_BUCKET_SIZE = (40|8) \* 1024 \* 1024' "$WR_CLI"; then
  cp -n "$WR_CLI" "$WR_CLI.bak_40mb" 2>/dev/null || true
  perl -pi -e 's/MAX_BUCKET_SIZE = (40|8) \* 1024 \* 1024/MAX_BUCKET_SIZE = 4 * 1024 * 1024/' "$WR_CLI" \
    && echo "publish: wrangler upload batch size re-patched to 4MB (see deploy_public.sh self-heal note)"
fi

# Stream wrangler's output live (so a terminal run still shows progress) while also
# capturing it to a temp file, so a masked failure (see the top of this file) can
# be caught below. TMPDIR is a fallback to /tmp since launchd may not set it.
tmp="$(mktemp "${TMPDIR:-/tmp}/deploy_public.XXXXXX")" || tmp="${TMPDIR:-/tmp}/deploy_public.$$"
trap 'rm -f "$tmp"' EXIT

echo "publish: deploying web_public → Cloudflare Pages project '$PROJECT' …"
wrangler pages deploy "$DIR/web_public" \
  --project-name "$PROJECT" \
  --branch main \
  --commit-dirty=true \
  2>&1 | tee "$tmp"
rc="${PIPESTATUS[0]}"
error_line="$(grep -m1 '\[ERROR\]' "$tmp" || true)"

if [[ $rc -ne 0 || -n "$error_line" ]]; then
  if [[ -n "$error_line" ]]; then
    msg="$(sed -E 's/^.*\[ERROR\] ?//' <<< "$error_line")"
  else
    msg="no [ERROR] line in wrangler's output"
  fi
  echo "publish: FAILED — wrangler exited $rc: $msg — last live snapshot stays up."
  while IFS= read -r -d '' f; do
    size="$(stat -f%z "$f" 2>/dev/null || stat -c%s "$f" 2>/dev/null)"
    if [[ -n "$size" ]] && (( size > 26214400 )); then
      rel="${f#"$DIR"/web_public/}"
      mib="$(awk -v s="$size" 'BEGIN { printf "%.1f", s / 1048576 }')"
      echo "publish:   too big: $rel ($mib MiB)"
    fi
  done < <(find "$DIR/web_public" -type f -print0 2>/dev/null)
  echo "$msg" | grep -qiE 'auth|login|token|non-interactive' \
    && echo "publish:   re-auth: wrangler login"
  exit $(( STRICT == 1 ? 3 : 0 ))
fi

echo "publish: done."

# SEO pages (2026-10-20): tell the IndexNow engines (Bing, Yandex, Naver, Seznam…) which page URLs changed in this
# publish — pipeline/seo_pages.py appends them on each weekly refresh. Never fatal: the pages are live either way,
# and an undelivered list is retried on the next publish.
if [[ -f "$DIR/.seo-index" && -f "$DIR/.seo-pages-live" && -s "$DIR/state/seo/changed_urls.txt" ]]; then
  python3 "$DIR/pipeline/indexnow_ping.py" --changed "$DIR/state/seo/changed_urls.txt" \
    || echo "publish: IndexNow ping failed — retried on the next publish"
fi
