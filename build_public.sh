#!/usr/bin/env bash
# build_public.sh — produce web_public/ : a sanitized, no-index copy of web/ for the
# public deploy.
#
# There is no PII or P&L in the served JSON — the personal ★ watchlist lives only in
# each visitor's browser localStorage, never in web/data/*.json. So "sanitize" here
# means three light touches:
#   1. drop dev-only + backup + mock files,
#   2. drop a representative demo watchlist so the ★ tab isn't empty for a first-time
#      visitor (public tickers only, no positions),
#   3. tell search engines not to index the site (robots.txt + _headers + <meta>).
#
# Output: web_public/  (regenerated from scratch every run — safe to delete anytime).
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
SRC="$DIR/web"
OUT="$DIR/web_public"
ASSETS="$DIR/pipeline/public_assets"

[[ -d "$SRC" ]] || { echo "build_public: no web/ at $SRC" >&2; exit 1; }

rm -rf "$OUT"
mkdir -p "$OUT"

# 1. copy the site, excluding dev-only + backup + mock cruft
rsync -a \
  --exclude '*.bak' \
  --exclude '*.bak_*' \
  --exclude 'mock/' \
  --exclude 'data/book.json' \
  --exclude 'data/odesk/_local.json' \
  --exclude 'book_lens.js' \
  --exclude 'book_lens.css' \
  --exclude 'lab3d/' \
  --exclude '.DS_Store' \
  "$SRC"/ "$OUT"/

# belt-and-suspenders: nuke any backup that slipped into data/
find "$OUT/data" -name '*.bak*' -delete 2>/dev/null || true

# 2. demo watchlist seed so the ★ tab is populated for visitors
cp "$ASSETS/watchlist_seed.json" "$OUT/data/watchlist_seed.json"

# 2b. PAPER BOOK IS PRIVATE — never publish it.
# Since 2026-08-05 the paper trades live server-side in data/paper_trades.json and are
# scored into web/data/paper.json, which rsync would happily ship to Cloudflare. Those
# are real personal picks, so the public copy is replaced with an empty book: visitors
# get the same tab backed by their OWN browser localStorage (app.js falls back to that
# whenever /api/paper is absent, which it always is off-localhost).
python3 - "$OUT/data/paper.json" <<'PY'
import json, sys
p = sys.argv[1]
try:
    doc = json.load(open(p))
except Exception:
    doc = {}
doc["rows"] = []
doc["n_trades"] = 0
doc["missing_history"] = []
doc["scoreboard"] = {"n_trades": 0, "n_graded": 0, "w1": {"n": 0}, "w2": {"n": 0},
                     "w3": {"n": 0}, "w4": {"n": 0}, "now": {"n": 0},
                     "verdicts": {"working": 0, "failed": 0, "too_early": 0, "no_data": 0}}
doc["public"] = True
json.dump(doc, open(p, "w"))
PY

# 2b-i. The live IBKR book lens (web/data/book.json, 2026-10-19) is PRIVATE: the rsync excludes it above and
# this removes any copy that slipped in. pipeline/build_book_lens.py refuses to write the file unless both this
# script and stage_public_data.sh drop it.
rm -f "$OUT/data/book.json"
# …and the lens has NO public footprint at all (owner, 2026-10-19): its script and stylesheet are excluded above and
# the two tags are stripped from the public index.html, so the public site never even asks for them.
rm -f "$OUT/book_lens.js" "$OUT/book_lens.css"
sed -i '' -e '/book_lens\.css?v=/d' -e '/book_lens\.js?v=/d' "$OUT/index.html"

# 2b-ii. The Home feed (web/data/home.json, 2026-09-03) carries the paper book's
# SCOREBOARD under track.paper — aggregate numbers, but they describe the same private
# book, so the public copy drops them; the Home track-record tile self-hides on null.
python3 - "$OUT/data/home.json" <<'PY'
import json, sys
p = sys.argv[1]
try:
    doc = json.load(open(p))
except Exception:
    sys.exit(0)
if isinstance(doc.get("track"), dict):
    doc["track"]["paper"] = None
doc["public"] = True
json.dump(doc, open(p, "w"), separators=(",", ":"))
PY

# 2b-iii. MACRO INSIGHTS (2026-09-25): web/data/macro_insights.json carries a few
# rows / tables / recommendations derived from the owner's own watchlists, picks
# and holdings, each marked private:true by its face engine, and every
# recommendation names what it applies_to. The public copy drops every object
# marked private:true (at any depth) and every applies_to field, and tags the
# feed public. A feed that cannot be read is removed rather than shipped raw.
python3 - "$OUT/data/macro_insights.json" <<'PY'
import json, os, sys
p = sys.argv[1]
if not os.path.exists(p):
    sys.exit(0)
try:
    doc = json.load(open(p))
except Exception:
    os.remove(p)
    print("build_public: WARN macro_insights.json unreadable - dropped from the public copy")
    sys.exit(0)
def clean(o):
    if isinstance(o, list):
        return [clean(x) for x in o if not (isinstance(x, dict) and x.get("private") is True)]
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items()
                if k != "applies_to" and not (isinstance(v, dict) and v.get("private") is True)}
    return o
n0 = len(json.dumps(doc))
doc = clean(doc)
doc["public"] = True
json.dump(doc, open(p, "w"), separators=(",", ":"), ensure_ascii=False)
left = json.dumps(doc).count('"private": true')
print(f"build_public: macro_insights.json sanitised ({n0 // 1024} -> {len(json.dumps(doc)) // 1024} KB, private left {left})")
PY

# 2c. …but publish an ENCRYPTED copy alongside it, so the book is reachable from a
# phone or a second machine without being readable by anyone else. AES-256-GCM under a
# passphrase that never leaves this Mac; the tab decrypts in the browser. Skips cleanly
# when no passphrase is configured, leaving the empty book above as the only paper data.
python3 "$DIR/pipeline/paper_encrypt.py" || echo "WARN: paper_encrypt failed — public book stays empty"

# 3. no-index: robots.txt + Cloudflare _headers + <meta> tag in index.html
cp "$ASSETS/robots.txt" "$OUT/robots.txt"
cp "$ASSETS/_headers"   "$OUT/_headers"
if ! grep -q 'name="robots"' "$OUT/index.html"; then
  # inject right after <meta charset…> so charset stays first in <head>
  perl -0pi -e 's{(<meta charset="[^"]*">)}{$1\n<meta name="robots" content="noindex, nofollow">}i' "$OUT/index.html"
fi

# 4. NATION TRACKER (2026-09-17): the Singapore + China nation tracker
# (../sg-nation-tracker/web, official public statistics only, no personal data) is
# published as a section of the same site at /nation/. Symlinks (geo layers) are
# dereferenced, backups and the map test page dropped, the no-index meta injected,
# and a nav entry pointing at it is added to the cockpit's index.html.
NATION="$DIR/../sg-nation-tracker/web"
if [[ -d "$NATION" ]]; then
  rsync -aL --exclude '*.bak*' --exclude '.DS_Store' --exclude '_maptest*' "$NATION"/ "$OUT/nation"/
  if ! grep -q 'name="robots"' "$OUT/nation/index.html"; then
    perl -0pi -e 's{(<meta charset="[^"]*">)}{$1<meta name="robots" content="noindex, nofollow">}i' "$OUT/nation/index.html"
  fi
  if ! grep -q 'href="nation/"\|id="dash-switch"' "$OUT/index.html"; then   # the header switcher (2026-09-23) already links there
    perl -0pi -e 's{\n  </nav>}{\n  <div class="nav-group" role="group" aria-label="Nation Tracker — Singapore and China read as companies (separate section of this site)">\n    <span class="nav-group-label" title="Nation Tracker — countries read as companies">🌏</span>\n    <a class="nav-item" href="nation/" style="text-decoration:none;display:inline-block" title="Nation Tracker — Singapore and China read as companies: budget, people, ethnicity, languages, provinces and maps, official statistics only">Nation Tracker ↗</a>\n  </div>\n  </nav>}' "$OUT/index.html"
  fi
  echo "build_public: nation tracker → $OUT/nation ($(find "$OUT/nation" -type f | wc -l | tr -d ' ') files)"
else
  echo "build_public: WARN no nation tracker at $NATION — section skipped"
fi

# 5. BONDS & CREDIT (2026-09-23): the bonds dashboard (../bonds-dashboard/web — TRACE
# bond prints, ratings and issuer stocks from TradingView, no personal data, no
# positions) is published as a section of the same site at /bonds/. Same treatment
# as the nation tracker: backups dropped, the no-index meta injected, and a nav entry
# added to the cockpit's index.html. The section is refreshed whenever the cockpit
# publishes (the bonds job itself only rebuilds localhost).
BONDS="$DIR/../bonds-dashboard/web"
if [[ -d "$BONDS" ]]; then
  # data/sovereign_fixture/ = the Sovereign tab's UI test fixtures (2026-10-25, SOVEREIGN_DEBT_STATE.md): never public.
  rsync -aL --exclude '*.bak*' --exclude '.DS_Store' --exclude 'data/sovereign_fixture/' "$BONDS"/ "$OUT/bonds"/
  if ! grep -q 'name="robots"' "$OUT/bonds/index.html"; then
    perl -0pi -e 's{(<meta charset="[^"]*">)}{$1<meta name="robots" content="noindex, nofollow">}i' "$OUT/bonds/index.html"
  fi
  if ! grep -q 'href="bonds/"\|id="dash-switch"' "$OUT/index.html"; then   # the header switcher (2026-09-23) already links there
    perl -0pi -e 's{\n  </nav>}{\n  <div class="nav-group" role="group" aria-label="Bonds &amp; Credit — every issuer\x27s bonds read next to its stock (separate section of this site)">\n    <span class="nav-group-label" title="Bonds &amp; Credit — corporate bonds, spreads, ratings">💵</span>\n    <a class="nav-item" href="bonds/" style="text-decoration:none;display:inline-block" title="Bonds &amp; Credit — TRACE bond prices, yields, spreads, three-agency ratings, S&amp;P rating actions and a market-implied rating for every US issuer, read next to its stock">Bonds &amp; Credit ↗</a>\n  </div>\n  </nav>}' "$OUT/index.html"
  fi
  echo "build_public: bonds dashboard → $OUT/bonds ($(find "$OUT/bonds" -type f | wc -l | tr -d ' ') files)"
else
  echo "build_public: WARN no bonds dashboard at $BONDS — section skipped"
fi

# 6. PAGES 25 MiB FILE CAP (2026-09-25). Cloudflare Pages rejects any single file over 25 MiB and
# the whole deploy fails (wrangler still exits 0). The Model Hub feed (data/mrm_models.json) is
# written one value per line and crossed the cap at 25.9 MiB; compact separators bring it to
# 23.9 MiB. Lossless: only whitespace goes, and only in the PUBLIC copy of data files over 20 MiB.
# A file still over 24 MiB after this is shouted about — the fix then belongs in its writer.
# That writer fix landed the same day: the engine now writes the feed compact and without the
# per-pick `tracking` rows, which were 82% of it and are rendered nowhere. It is 2.6 MiB now
# (model-risk-platform MODELS_SCHEMA.md v3.2), so this step stays only as a backstop for any
# data file that grows toward the cap.
python3 - "$OUT/data" <<'PY'
import json, os, sys
d = sys.argv[1]
for fn in sorted(os.listdir(d)):
    p = os.path.join(d, fn)
    if not fn.endswith(".json") or os.path.getsize(p) <= 20 * 1024 * 1024:
        continue
    before = os.path.getsize(p)
    with open(p, encoding="utf-8") as f:
        doc = json.load(f)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(doc, f, separators=(",", ":"), ensure_ascii=False)
    after = os.path.getsize(p)
    flag = "  !! STILL NEAR THE 25 MiB PAGES CAP — shrink it at the writer" if after > 24 * 1024 * 1024 else ""
    print(f"build_public: compacted data/{fn} {before / 1048576:.1f} -> {after / 1048576:.1f} MiB{flag}")
PY

# 6b. SEARCH VISIBILITY (2026-10-19). OFF by default — the site stays no-index (step 3) until
#     .seo-index exists or SEO_INDEX=1. When ON, pipeline/seo_public.py lifts the no-index on the three
#     pages, keeps the pages.dev mirror and data JSON out of results, and writes robots.txt, sitemap.xml,
#     /about/, og-card.png and the IndexNow key file. Before step 7 so the stamp sees the final pages.
#     2026-10-20: seo_pages.py first — it copies the crawlable page families (/stock/, /markets/, /sectors/, research,
#     IPOs; generated in seo_site/, refreshed weekly) into the build within the 20,000-file budget and writes their
#     sitemaps + llms.txt; seo_public.py then writes the sitemap index and robots over them. See SEO_PAGES_STATE.md.
python3 "$DIR/pipeline/seo_pages.py" publish "$OUT" || echo "WARN: seo_pages failed — no SEO pages in this build"
python3 "$DIR/pipeline/seo_public.py" "$OUT" || echo "WARN: seo_public failed — site stays no-index"

# 7. CONTENT-ADDRESSING (2026-10-19, load-time work). Last, because hashes must be of the final bytes:
#    every data/**/*.json gets a content hash (data/_hashes.json + an inline map in each index.html that
#    web/dfetch.js reads to request data/x.json?h=<hash>), and every relative ?v=N code ref in the three
#    index.html files becomes ?v=N.<hash>. With pipeline/public_assets/_headers that lets browsers and the
#    edge keep code and data for a year while index.html alone is revalidated. See pipeline/stamp_public.py.
python3 "$DIR/pipeline/stamp_public.py" "$OUT" --code

echo "build_public: OK  →  $OUT"
printf 'build_public: size  '; du -sh "$OUT" | cut -f1
printf 'build_public: files '; find "$OUT" -type f | wc -l | tr -d ' '
