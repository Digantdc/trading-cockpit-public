// Run with: node --test ops/deadman-worker/test_worker.mjs
//
// Exercises only the pure functions exported from worker.js (date/holiday/
// staleness/reminder math). Never touches fetch/caches/env, so this needs no
// Workers runtime — plain Node is enough.

import test from 'node:test';
import assert from 'node:assert/strict';
import {
  isTradingDay,
  expectedLatestSession,
  sessionsBehind,
  computeStaleness,
  isReminderWindow,
} from './worker.js';

// Build the epoch ms such that worker.js's SGT conversion (epochMs + 8h, read
// as UTC fields) reconstructs exactly the given SGT wall-clock date/time.
function sgt(y, m, d, hh = 12, mm = 0) {
  return Date.UTC(y, m - 1, d, hh, mm, 0) - 8 * 60 * 60 * 1000;
}

test('weekend is not stale (Saturday, last session was Friday)', () => {
  // Sat 2026-09-26, noon SGT; latest published session = Fri 2026-09-25.
  const now = sgt(2026, 9, 26, 12, 0);
  const r = computeStaleness('2026-09-25', now);
  assert.equal(r.stale, false);
  assert.equal(r.sessionsBehind, 0);
});

test('Friday data seen on Monday SGT morning is not stale', () => {
  // Mon 2026-09-28, 09:00 SGT (before the 21:00 gap-job cutoff) — only
  // Friday's session should be expected yet.
  const now = sgt(2026, 9, 28, 9, 0);
  const expected = expectedLatestSession(now);
  assert.equal(expected, '2026-09-25');
  const r = computeStaleness('2026-09-25', now);
  assert.equal(r.stale, false);
  assert.equal(r.sessionsBehind, 0);
});

test('2 sessions behind is stale', () => {
  // Thu 2026-10-01, 22:00 SGT (after the 21:00 cutoff) -> expected through
  // Wed 2026-09-30. Data stuck on Mon 2026-09-28 is 2 sessions behind
  // (Tue 09-29, Wed 09-30) -> stale.
  const now = sgt(2026, 10, 1, 22, 0);
  const r = computeStaleness('2026-09-28', now);
  assert.equal(r.expectedSession, '2026-09-30');
  assert.equal(r.sessionsBehind, 2);
  assert.equal(r.stale, true);
});

test('exactly 1 session behind stays within grace (not stale)', () => {
  // Tue 2026-09-29, 22:00 SGT -> expected through Mon 2026-09-28. Data at
  // Fri 2026-09-25 is exactly 1 session behind (Monday) -> grace, not stale.
  const now = sgt(2026, 9, 29, 22, 0);
  const r = computeStaleness('2026-09-25', now);
  assert.equal(r.expectedSession, '2026-09-28');
  assert.equal(r.sessionsBehind, 1);
  assert.equal(r.stale, false);
});

test('holiday is skipped when walking sessions', () => {
  // Thanksgiving 2026-11-26 (Thursday) is a hard-coded holiday.
  assert.equal(isTradingDay('2026-11-25'), true); // Wed before
  assert.equal(isTradingDay('2026-11-26'), false); // Thu holiday
  assert.equal(isTradingDay('2026-11-27'), true); // Fri after

  // Fri 2026-11-27, 22:00 SGT -> candidate cutoff is Thu 2026-11-26, which is
  // a holiday, so it must roll back to Wed 2026-11-25, not silently jump to
  // the holiday date itself.
  const now = sgt(2026, 11, 27, 22, 0);
  const expected = expectedLatestSession(now);
  assert.equal(expected, '2026-11-25');

  // Data at Tue 2026-11-24 is then exactly 1 session behind (Wed 11-25) once
  // the Thursday holiday is correctly excluded from the count.
  const r = computeStaleness('2026-11-24', now);
  assert.equal(r.sessionsBehind, 1);
  assert.equal(r.stale, false);
});

test('sessionsBehind never goes negative when latest is ahead of expected', () => {
  assert.equal(sessionsBehind('2026-09-25', '2026-09-24'), 0);
  assert.equal(sessionsBehind('2026-09-25', '2026-09-25'), 0);
});

test('reminder window: Sunday 20:00-21:59 SGT only', () => {
  assert.equal(isReminderWindow(sgt(2026, 9, 27, 20, 0)), true); // Sun 20:00
  assert.equal(isReminderWindow(sgt(2026, 9, 27, 21, 59)), true); // Sun 21:59
  assert.equal(isReminderWindow(sgt(2026, 9, 27, 19, 59)), false); // Sun, too early
  assert.equal(isReminderWindow(sgt(2026, 9, 27, 22, 0)), false); // Sun, too late
  assert.equal(isReminderWindow(sgt(2026, 9, 26, 20, 30)), false); // Saturday, not Sunday
  assert.equal(isReminderWindow(sgt(2026, 9, 28, 20, 30)), false); // Monday, not Sunday
});
