# Publishing the public dashboard

The dashboard is a **static site** (`web/` = HTML/JS/CSS + `web/data/*.json`). The heavy
generator (IBKR Gateway, TradingView, parquets) stays local; only ~13 MB of JSON is
published. There is **no PII or P&L in the served files** — your ★ positions live only in
your browser's localStorage, never in the JSON.

## Private data that must never ship (read before adding a data file)

Two things are personal and are stripped or absent by design:

| What | Where it lives | How it stays private |
| --- | --- | --- |
| ★ watchlist | browser localStorage | never written to any JSON; `build_public.sh` swaps in a public demo seed |
| **Paper trades** | `data/paper_trades.json`, scored into `web/data/paper.json` | `build_public.sh` **empties `paper.json`** in `web_public/` (step 2b) |

The paper book moved server-side on **2026-08-05** so it would survive a cleared
browser and get the full pipeline scoring (α vs SPY, α vs sector, MFE/MAE). That put
real picks into `web/data/paper.json`, which rsync would otherwise have published — so
the public copy is blanked on the way out and the tab falls back to each visitor's own
localStorage book. **If you ever add another file holding personal picks, blank it in
`build_public.sh` too.** Verify after any change to that script:

```bash
python3 -c "import json;d=json.load(open('web_public/data/paper.json'));print('LEAK' if d['rows'] else 'clean')"
```

Host: **Cloudflare Pages** (free) at **markets.digantdc.dev**. No-index, link-only.

## Scripts (already wired)

| Script | What it does |
| --- | --- |
| `build_public.sh` | Builds `web_public/` from `web/`: drops backups/mock, adds a demo ★ watchlist, injects no-index (robots.txt + `_headers` + `<meta>`). |
| `deploy_public.sh` | Runs the build, then `wrangler pages deploy web_public`. Self-skips cleanly until setup is done. |
| `run_all.sh` | Calls `deploy_public.sh` at the end of every nightly, so the site re-publishes automatically. Never breaks the pipeline if a deploy fails. |

## Setup status (done 2026-07-25)

- ✅ Domain **`digantdc.com`** bought via Cloudflare Registrar (already on CF nameservers).
- ✅ `wrangler` installed + logged in as the owner’s Cloudflare account.
- ✅ Pages project **`digantdc-markets`** created; marker `.cf-pages-project` written.
- ✅ First deploy live at **https://digantdc-markets.pages.dev** (noindex verified).
- ✅ **Custom domain live:** https://markets.digantdc.com (proxied CNAME
  `markets` → `digantdc-markets.pages.dev`, valid cert, HTTP→HTTPS forced, noindex).
  Note: wrangler's OAuth token can add the Pages domain but NOT the DNS record
  (no dns_records:edit scope) — the CNAME was added manually in the DNS tab.

To reproduce from scratch: buy a domain on Cloudflare, `npm i -g wrangler && wrangler login`,
then `wrangler pages project create <name> --production-branch main`,
`echo <name> > .cf-pages-project`, `./deploy_public.sh`, and attach the custom domain.

After setup, every nightly `run_all.sh` **and** the India `run_india_morning.sh`
re-publish automatically. Mac off = last snapshot stays live (link never dead);
Mac on = data refreshes.

## Manual publish anytime
```bash
./deploy_public.sh
```

## Notes
- `web_public/` is regenerated from scratch each run — safe to delete anytime.
- To change the demo ★ watchlist, edit `pipeline/public_assets/watchlist_seed.json`.
- To point at a different domain, just repeat step 5 with the new subdomain.
