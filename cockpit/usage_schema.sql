-- Site usage events for markets.digantdc.com (D1 database "cockpit-usage", binding USAGE_DB).
-- Privacy-safe: a random browser id, no IP address, no cookie, no personal data.
-- One row per route opened (view=1) or per partial time flush on the same route (view=0).
-- Applied with: wrangler d1 execute cockpit-usage --remote --file cockpit/usage_schema.sql
CREATE TABLE IF NOT EXISTS ev (
  id INTEGER PRIMARY KEY,
  ts INTEGER NOT NULL,                    -- unix seconds, server clock
  day TEXT NOT NULL,                      -- YYYY-MM-DD in Singapore time (UTC+8)
  uid TEXT NOT NULL,                      -- random browser id (localStorage)
  sid TEXT NOT NULL,                      -- one id per page load (a session)
  route TEXT NOT NULL,                    -- normalised app route: tab or tab/sub, tickers and ids stripped
  secs INTEGER NOT NULL DEFAULT 0,        -- engaged seconds on that route (tab visible and input within 60 s)
  view INTEGER NOT NULL DEFAULT 0,        -- 1 when this row opens a route, 0 for a partial time flush
  entry TEXT NOT NULL DEFAULT '',         -- URL path the page load started on ('/' or an SEO page), first batch only
  ref TEXT NOT NULL DEFAULT '',           -- referrer host, first batch of a session only
  country TEXT NOT NULL DEFAULT '',       -- Cloudflare's two-letter country code
  device TEXT NOT NULL DEFAULT '',        -- desktop | mobile | tablet
  newu INTEGER NOT NULL DEFAULT 0         -- 1 when the browser id was created on this page load (a new person)
);
CREATE INDEX IF NOT EXISTS ev_day ON ev(day);
CREATE INDEX IF NOT EXISTS ev_uid_day ON ev(uid, day);
