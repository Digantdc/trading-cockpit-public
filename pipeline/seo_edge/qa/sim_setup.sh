#!/usr/bin/env bash
# sim_setup.sh — build a local copy of what a live publish of the public pages would serve, for the view QA.
#   pipeline/seo_edge/qa/sim_setup.sh <sim_dir>
# <sim_dir> gets site/ (web_public + the page families, as deploy_public.sh would upload) and functions/ (the edge
# composer). Then:
#   node pipeline/seo_edge/qa/edge_server.mjs <sim_dir>/site "<sim_dir>/functions/[[path]].mjs" 8818
#   node pipeline/seo_edge/qa/seo_qa.mjs http://127.0.0.1:8818 <paths.txt> seo_site <out.json> --mode fresh --conc 3
#   node pipeline/seo_edge/qa/seo_qa.mjs http://127.0.0.1:8818 <paths.txt> seo_site <out.json> --mode session
# fresh = a first-time visitor from a search engine (new storage per page); session = one returning visitor going
# page to page (catches settings leaking between views). Writes nothing outside <sim_dir>: publish only reads
# state/seo/. Use the launch config edge-node-sim for the server; wrangler pages dev drops connections under load.
set -euo pipefail
D="$(cd "$(dirname "$0")/../../.." && pwd)"
E="${1:?usage: sim_setup.sh <sim_dir>}"
if [[ -e "$E" && ! -f "$E/.seo-sim" ]]; then echo "sim_setup: $E exists and is not a sim dir — refusing to replace it" >&2; exit 1; fi
rm -rf "$E"; mkdir -p "$E"; touch "$E/.seo-sim"
cp -Rc "$D/web_public" "$E/site"
cd "$D"
SEO_PAGES_LIVE=1 SEO_EDGE_DST="$E/functions" python3 pipeline/seo_pages.py publish "$E/site"
python3 pipeline/seo_public.py "$E/site"
python3 pipeline/stamp_public.py "$E/site" >/dev/null
cp "$E/functions/[[path]].js" "$E/functions/[[path]].mjs"   # node imports ES modules by extension
echo "sim_setup: $(find "$E/site" -type f | wc -l | tr -d ' ') files · routes $(cat "$E/site/_routes.json")"
