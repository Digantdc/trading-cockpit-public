// cockpit-deadman — Cloudflare Worker dead-man's switch for the Trading Cockpit.
//
// Runs on Cloudflare (not the owner's Mac) so a sleeping/off/crashed Mac still
// produces a phone push. Polls the PUBLIC run_status.json the dashboard's own
// pipeline already writes, decides whether the last published US trading
// session is more than 1 session stale, and pushes via ntfy if so. Also pushes
// a once-a-week reminder to re-login to IB Gateway before Monday's US session.
//
// Pure date/holiday/staleness helpers are exported (alongside the Workers
// `default` export) so test_worker.mjs can unit-test them with plain Node —
// they never touch `fetch`, `caches`, or `env`, so importing this module in
// Node does not require any Workers runtime.

const RUN_STATUS_URL = 'https://markets.digantdc.com/data/run_status.json';
const FETCH_TIMEOUT_MS = 15000;

const SGT_OFFSET_MS = 8 * 60 * 60 * 1000; // SGT = UTC+8, no DST
const GAP_JOB_HOUR_SGT = 21; // weekday 21:00 SGT gap job is the publish backstop

const ALERT_DEDUPE_TTL_SECONDS = 6 * 60 * 60; // 6h — outage keeps re-alerting at most every 6h
const REMINDER_DEDUPE_TTL_SECONDS = 20 * 60 * 60; // 20h — one weekly reminder per Sunday window

// --- Hard-coded NYSE holiday calendar, 2026-2027 (observed dates) -----------
// Small and deliberately not exhaustive beyond these two years; extend when
// 2028 rolls around. Source: standard NYSE holiday observance rules
// (New Year's/Independence/Christmas roll off a weekend to the nearest
// weekday; the rest are fixed nth-weekday or Good Friday).
const NYSE_HOLIDAYS = new Set([
  // 2026
  '2026-01-01', // New Year's Day
  '2026-01-19', // Martin Luther King Jr. Day
  '2026-02-16', // Washington's Birthday
  '2026-04-03', // Good Friday
  '2026-05-25', // Memorial Day
  '2026-06-19', // Juneteenth
  '2026-07-03', // Independence Day (observed, Jul 4 is a Saturday)
  '2026-09-07', // Labor Day
  '2026-11-26', // Thanksgiving Day
  '2026-12-25', // Christmas Day
  // 2027
  '2027-01-01', // New Year's Day
  '2027-01-18', // Martin Luther King Jr. Day
  '2027-02-15', // Washington's Birthday
  '2027-03-26', // Good Friday
  '2027-05-31', // Memorial Day
  '2027-06-18', // Juneteenth (observed, Jun 19 is a Saturday)
  '2027-07-05', // Independence Day (observed, Jul 4 is a Sunday)
  '2027-09-06', // Labor Day
  '2027-11-25', // Thanksgiving Day
  '2027-12-24', // Christmas Day (observed, Dec 25 is a Saturday)
]);

// --- Pure date helpers -------------------------------------------------------

/** epochMs (real UTC instant) -> SGT wall-clock parts, no Intl/timezone DB needed. */
function toSGTParts(epochMs) {
  const shifted = new Date(epochMs + SGT_OFFSET_MS);
  return {
    dateStr: shifted.toISOString().slice(0, 10),
    hour: shifted.getUTCHours(),
    minute: shifted.getUTCMinutes(),
    dow: shifted.getUTCDay(), // 0=Sun .. 6=Sat
  };
}

function addDaysToDateStr(dateStr, delta) {
  const [y, m, d] = dateStr.split('-').map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d));
  dt.setUTCDate(dt.getUTCDate() + delta);
  return dt.toISOString().slice(0, 10);
}

function dowOfDateStr(dateStr) {
  const [y, m, d] = dateStr.split('-').map(Number);
  return new Date(Date.UTC(y, m - 1, d)).getUTCDay();
}

function isUSHoliday(dateStr) {
  return NYSE_HOLIDAYS.has(dateStr);
}

/** Mon-Fri and not a hard-coded NYSE holiday. */
function isTradingDay(dateStr) {
  const dow = dowOfDateStr(dateStr);
  if (dow === 0 || dow === 6) return false;
  if (isUSHoliday(dateStr)) return false;
  return true;
}

/** Walk backwards (including dateStr itself) to the nearest trading day. */
function latestSessionOnOrBefore(dateStr) {
  let cursor = dateStr;
  for (let guard = 0; guard < 14; guard++) {
    if (isTradingDay(cursor)) return cursor;
    cursor = addDaysToDateStr(cursor, -1);
  }
  return cursor;
}

/** Next trading day strictly after dateStr. */
function nextTradingDay(dateStr) {
  let cursor = addDaysToDateStr(dateStr, 1);
  for (let guard = 0; guard < 14; guard++) {
    if (isTradingDay(cursor)) return cursor;
    cursor = addDaysToDateStr(cursor, 1);
  }
  return cursor;
}

/**
 * Given the current instant, the latest US trading session whose data the
 * platform is expected to have published by now.
 *
 * The pipeline publishes a US close (ET session date X) by ~21:00 SGT on the
 * next SGT calendar day at the latest, via the weekday 21:00 SGT gap job
 * (backstopping the QA-gated 06:15/08:15 SGT close run). So at SGT instant
 * (D, T): if T >= 21:00, session (D-1) is guaranteed out; otherwise only
 * session (D-2) is guaranteed. Either candidate then rolls back to the
 * nearest actual trading day (skipping weekends/holidays), which is what
 * makes "Friday's data, checked Monday morning SGT" resolve to Friday
 * instead of under- or over-shooting.
 */
function expectedLatestSession(epochMs) {
  const { dateStr, hour, minute } = toSGTParts(epochMs);
  const minutesOfDay = hour * 60 + minute;
  const cutoffDays = minutesOfDay >= GAP_JOB_HOUR_SGT * 60 ? 1 : 2;
  const candidate = addDaysToDateStr(dateStr, -cutoffDays);
  return latestSessionOnOrBefore(candidate);
}

/** Count US trading sessions strictly after latestStr, through expectedStr inclusive. */
function sessionsBehind(latestStr, expectedStr) {
  if (!(expectedStr > latestStr)) return 0;
  let cursor = latestStr;
  let count = 0;
  while (cursor < expectedStr && count < 1000) {
    cursor = nextTradingDay(cursor);
    count += 1;
  }
  return count;
}

/**
 * latestSessionStr: the "latest" session date the site itself last published
 * (run_status.json's `latest` field). epochMs: now.
 * Grace: only MORE THAN 1 session behind counts as stale, so a run that just
 * hasn't posted yet this cycle doesn't fire an alert.
 */
function computeStaleness(latestSessionStr, epochMs) {
  const expectedSession = expectedLatestSession(epochMs);
  const behind = sessionsBehind(latestSessionStr, expectedSession);
  return {
    latestSession: latestSessionStr,
    expectedSession,
    sessionsBehind: behind,
    stale: behind > 1,
  };
}

/** Sunday, 20:00-21:59 SGT — the weekly "re-login to IB Gateway" window. */
function isReminderWindow(epochMs) {
  const { dow, hour, minute } = toSGTParts(epochMs);
  if (dow !== 0) return false;
  const minutesOfDay = hour * 60 + minute;
  return minutesOfDay >= 20 * 60 && minutesOfDay < 22 * 60;
}

// --- Verdict (impure: fetches run_status.json) ------------------------------

function unreachableVerdict(reason, epochMs) {
  return {
    alert: true,
    state: 'unreachable',
    title: 'Cockpit site unreachable',
    message: `Could not read run_status.json: ${reason}.`,
    checkedAt: new Date(epochMs).toISOString(),
  };
}

async function buildVerdict(epochMs) {
  let data;
  try {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), FETCH_TIMEOUT_MS);
    let res;
    try {
      res = await fetch(RUN_STATUS_URL, { cache: 'no-store', signal: controller.signal });
    } finally {
      clearTimeout(timer);
    }
    if (!res.ok) {
      return unreachableVerdict(`HTTP ${res.status}`, epochMs);
    }
    data = await res.json();
  } catch (err) {
    const reason = err && err.name === 'AbortError' ? `timeout after ${FETCH_TIMEOUT_MS / 1000}s` : 'fetch error';
    return unreachableVerdict(reason, epochMs);
  }

  const latest = data && typeof data.latest === 'string' ? data.latest : null;
  if (!latest || !/^\d{4}-\d{2}-\d{2}$/.test(latest)) {
    return unreachableVerdict('run_status.json missing/malformed "latest" field', epochMs);
  }

  const staleness = computeStaleness(latest, epochMs);
  const checkedAt = new Date(epochMs).toISOString();
  if (staleness.stale) {
    return {
      alert: true,
      state: 'stale',
      title: 'Cockpit data stale',
      message: `Last published session ${staleness.latestSession}; expected through ${staleness.expectedSession} (${staleness.sessionsBehind} sessions behind).`,
      ...staleness,
      checkedAt,
    };
  }
  return {
    alert: false,
    state: 'ok',
    title: 'Cockpit data fresh',
    message: `Last published session ${staleness.latestSession}; expected through ${staleness.expectedSession}.`,
    ...staleness,
    checkedAt,
  };
}

// --- ntfy + Cache-API dedupe (Workers-only; not exercised by Node tests) ----

async function sendNtfy(env, { title, message, tags }) {
  const topic = env && env.NTFY_TOPIC;
  if (!topic) return false; // secret not set yet (pre-deploy) — no-op, not an error
  const server = (env && env.NTFY_SERVER) || 'https://ntfy.sh';
  const res = await fetch(`${server.replace(/\/+$/, '')}/`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ topic, title, message, priority: 4, tags: tags || ['warning'] }),
  });
  return res.ok;
}

/** Cache-API dedupe: true (and claims the slot) only if this key hasn't fired within ttlSeconds. */
async function claimDedupeSlot(cache, key, ttlSeconds) {
  const req = new Request(key);
  const hit = await cache.match(req);
  if (hit) return false;
  await cache.put(req, new Response('sent', { headers: { 'Cache-Control': `max-age=${ttlSeconds}` } }));
  return true;
}

async function runScheduled(env) {
  const now = Date.now();
  const cache = caches.default;
  const verdict = await buildVerdict(now);

  if (verdict.alert) {
    const claimed = await claimDedupeSlot(
      cache,
      'https://cockpit-deadman.internal/dedupe/alert',
      ALERT_DEDUPE_TTL_SECONDS
    );
    if (claimed) {
      await sendNtfy(env, { title: verdict.title, message: verdict.message, tags: ['warning'] });
    }
  }

  if (isReminderWindow(now)) {
    const claimed = await claimDedupeSlot(
      cache,
      'https://cockpit-deadman.internal/dedupe/reminder',
      REMINDER_DEDUPE_TTL_SECONDS
    );
    if (claimed) {
      await sendNtfy(env, {
        title: 'IBKR weekly re-login due',
        message: "log in to IB Gateway before Monday's US session",
        tags: ['warning'],
      });
    }
  }

  return verdict;
}

export default {
  // Manual-check endpoint: returns the current verdict as JSON. Read-only —
  // never sends ntfy and never touches the dedupe cache, so poking it doesn't
  // suppress or duplicate the cron's own alerts.
  async fetch(_request, _env, _ctx) {
    const verdict = await buildVerdict(Date.now());
    return new Response(JSON.stringify(verdict, null, 2), {
      status: 200,
      headers: { 'content-type': 'application/json' },
    });
  },

  async scheduled(_event, env, ctx) {
    ctx.waitUntil(runScheduled(env));
  },
};

// --- exports for test_worker.mjs (pure functions only) ---------------------
export {
  NYSE_HOLIDAYS,
  toSGTParts,
  addDaysToDateStr,
  isUSHoliday,
  isTradingDay,
  latestSessionOnOrBefore,
  nextTradingDay,
  expectedLatestSession,
  sessionsBehind,
  computeStaleness,
  isReminderWindow,
};
