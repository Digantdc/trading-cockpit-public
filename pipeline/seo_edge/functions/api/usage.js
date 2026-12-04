/* Cloudflare Pages Function (2026-10-21): POST /api/usage receives the site usage beacon (web/usage.js) and writes
   its rows to the D1 database "cockpit-usage" (binding USAGE_DB on the Pages project digantdc-markets).
   GET /api/usage answers {ok:true, db:true} as a probe.

   It lives beside the SEO composer because pipeline/seo_pages.py installs this whole folder into
   sp500-dashboard/functions/ on every public build and names /api/usage in _routes.json (so Functions run for it).
   Read side: cockpit/usage.py → bin/cockpit usage → localhost:8799/usage. Schema: cockpit/usage_schema.sql.
   Privacy: no IP, no cookie, no user agent is stored; known crawlers (by user agent) are dropped. */

const BOT = /bot|crawl|spider|slurp|headless|lighthouse|preview|fetch|monitor|scan|curl|wget|python|java|http/i;
const ID = /^[0-9a-f]{16,32}$/;
const ROUTE = /^[a-z0-9_-]{1,24}(\/[a-z][a-z_-]{0,23})?$/;
const SQL = 'INSERT INTO ev (ts,day,uid,sid,route,secs,view,entry,ref,country,device,newu) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)';

const sgtDay = ms => new Date(ms + 8 * 3600 * 1000).toISOString().slice(0, 10);
const device = ua => (/iPad|Tablet/i.test(ua) ? 'tablet' : /Mobi|Android/i.test(ua) ? 'mobile' : 'desktop');
const clean = (s, n, re) => (typeof s === 'string' ? s.slice(0, n).replace(re, '') : '');
const empty = status => new Response(null, { status });

export async function onRequestGet({ env }) {
  return new Response(JSON.stringify({ ok: true, db: !!env.USAGE_DB }),
    { headers: { 'content-type': 'application/json', 'cache-control': 'no-store' } });
}

export async function onRequestPost({ request, env }) {
  const ua = request.headers.get('user-agent') || '';
  if (!env.USAGE_DB || BOT.test(ua)) return empty(204);
  if ((request.headers.get('content-length') | 0) > 8192) return empty(413);
  let b;
  try { b = await request.json(); } catch (e) { return empty(400); }
  if (!b || !ID.test(b.uid) || !ID.test(b.sid) || !Array.isArray(b.ev)) return empty(400);

  const now = Date.now(), ts = Math.floor(now / 1000), day = sgtDay(now);
  const country = clean(request.cf && request.cf.country, 2, /[^A-Z]/g), dev = device(ua);
  const entry = clean(b.entry, 120, /[^\w\/.-]/g), ref = clean(b.ref, 64, /[^\w.:-]/g);  // 'utm:<tag>' when there was no referrer (2026-12-04)
  const newu = b.newu === 1 ? 1 : 0;
  const rows = [];
  for (const e of b.ev.slice(0, 40)) {
    if (!e || !ROUTE.test(e.r)) continue;
    const secs = Math.max(0, Math.min(1800, e.s | 0)), view = e.v === 1 ? 1 : 0;
    if (!secs && !view) continue;
    rows.push([ts, day, b.uid, b.sid, e.r, secs, view, entry, ref, country, dev, newu]);
  }
  if (!rows.length) return empty(204);
  const stmt = env.USAGE_DB.prepare(SQL);
  try { await env.USAGE_DB.batch(rows.map(r => stmt.bind(...r))); } catch (e) { return empty(500); }
  return empty(204);
}
