# cockpit-deadman

A dead-man's switch for the Trading Cockpit that runs **on Cloudflare**, not
the owner's Mac — so when the Mac is asleep, off, or crashed (and every
Mac-side job, alert, and watchdog goes silent with it) the owner still gets a
phone push. It polls the public `run_status.json` the site already publishes,
decides whether the latest US trading session is more than one session
stale, and pushes via ntfy if so. It also sends one weekly reminder
("re-login to IB Gateway before Monday") in the Sunday evening SGT window.

Not yet deployed — code, config, and tests only. No Cloudflare resources have
been created; the owner has not yet created the API token.

## Files
- `worker.js` — ES module Worker. `fetch` returns the current verdict as JSON
  (manual check, no side effects). `scheduled` (cron) does the same check
  and, on alert, POSTs to ntfy — deduped via the Cache API (`caches.default`)
  so an outage re-alerts at most every 6h, and the weekly reminder fires at
  most once per 20h.
- `wrangler.toml` — name `cockpit-deadman`, cron every 2 hours, `NTFY_SERVER`
  as a plain var. `NTFY_TOPIC` is deliberately absent (see Deploy).
- `test_worker.mjs` — Node test of the pure date/holiday/staleness/reminder
  functions (no network, no Workers runtime needed).

## Why `run_status.json`'s `latest` field
It's the site's own "newest session-dated file" reference (what
`run_status.py --refresh-dates` computes and the dashboard's freshness
indicator uses) — it already excludes snapshot feeds
(`crypto`/`commodities`/`home`/`qa_report`) that always carry today's date
regardless of whether new US-session data arrived. Cleaner than `home.json`'s
`as_of` (a build timestamp, not a session date) or hand-picking one entry
from `run_status.json`'s per-tab `dates` map.

## Test
```
node --test ops/deadman-worker/test_worker.mjs
```

## Deploy (owner, once the API token exists)
```
cd ops/deadman-worker
wrangler deploy                 # needs an API token scoped to Workers Scripts:Edit
wrangler secret put NTFY_TOPIC  # paste the same topic cockpit/notify.py uses —
                                 # read it from this repo's .env (git-ignored);
                                 # do not print .env or commit the topic value
curl https://cockpit-deadman.<subdomain>.workers.dev   # verdict as JSON, no push sent
```
Rollback: `wrangler delete`.

## Cost
Workers free tier: 100,000 requests/day, cron triggers included at no extra
cost — 12 cron fires/day (every 2h) plus occasional manual checks is nothing.
