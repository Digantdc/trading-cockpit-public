# Why Options Picks stopped updating — 2026-09-24

## Symptom

Model Picks → Option picks was painting 2026-09-15 data on 2026-09-24.
`web/data/options_picks.json` (and every other file in the options family:
`options.json`, `option_lenses.json`, `options_strategies.json`,
`options_wings.json`) carried `as_of: 2026-09-15`. **Six trading sessions stale.**

## The engine was never the problem

`engine_options_picks.py` only runs after `run_options_parallel.py` returns 0.
It never ran, because the chain walk never returned 0. Every abort happened
upstream of any dashboard code, at the IBKR boundary.

## Cause, by session (from `data/cron_options.log`)

| Session | What the rung said | Cause |
|---|---|---|
| 09-17 → 09-21 | `GATEWAY DOWN ... ConnectionRefusedError` on 127.0.0.1:4001 | **IB Gateway was not running** |
| 09-22 | walk reached 44/460 chains, then `25 consecutive secdef timeouts`, all 3 workers exit 1, `contract lookup for NVDA timed out` | **Gateway wedged** after the IBKR uplink flapped 25× (`error 1100/1102`) |
| 09-23 23:35 | `GATEWAY DOWN ... ConnectionRefusedError` | **IB Gateway was not running** |

**Five of six failures were simply "the Gateway was not running at the moment the
rung fired."** Not one was a bug in the pipeline.

Note on the apparent 09-16 "success": it was an **ASSEMBLE-ONLY** rescue
(`manual_options_assemble_09-16_1152.log` — "416 usable chains from checkpoint,
no network"). It re-published the 09-15 checkpoint. The chain has not actually
walked since 2026-09-15.

## The structural fault: a clock trigger for a condition-shaped problem

The ladder (`com.digant.sp500dashboard.options.plist`) fires on a Singapore wall
clock — 23:35, then 04:30, then 05:30. The Gateway's availability is uncorrelated
with those instants, so each rung is a blind draw. It has drawn badly 169 times in
18 trading days (0 completions). Adding rungs cannot fix a trigger that is asking
the wrong question.

## Fix shipped: `pipeline/options_gateway_watchdog.sh`

A permanent launchd daemon (`com.digant.sp500dashboard.optionswatch`, `KeepAlive`,
**no** `StartCalendarInterval`) that polls the *condition* and fires on it:

- fires `run_options.sh` the moment `gateway_watch.py` says the Gateway can serve
  chains, during an open/post US session, after 10:00 ET (so the opening auction's
  wide spreads never get frozen into IV30/skew/VRP as "the" number);
- respects the existing lock, the session `.done` marker and the phase gate, so it
  can never collide with a ladder rung or a hand-run — whoever takes the lock first
  wins and the other stands by;
- counts attempts **per US session** (max 3), reset on the New York date roll;
- **notifies the owner once per session** when the Gateway is DOWN or WEDGED during
  a live session. This is the signal that was missing: five sessions died on a
  stopped Gateway and produced zero banners, because the old `fail_notify` only
  fired from inside a rung that had already aborted.

Because it has no calendar entry, it also sidesteps the launchd timezone drift
affecting the calendar-scheduled jobs.

The ladder stays exactly as it is and remains the backstop.

### Proof it works

The hand-armed prototype (`logs/options_when_secdef_returns.sh`) sat through a dead
evening and fired **3 minutes** after the Gateway appeared at 00:21:33 SGT on 09-24
— converting a session the ladder had already burnt (23:35 rung: Gateway down) into
a live run.

## Residual risks (not fixed here)

1. **Only the owner can start or restart IB Gateway.** The watchdog now says so
   loudly and early, but a stopped Gateway still needs a human. Automating login
   would mean storing credentials — not done.
2. **`Error 322 ReqAccountSummary(62)`** floods the worker logs. It comes from
   ib_insync 0.9.86's own connect-time account sync re-subscribing on every
   reconnect after an `error 1100` flap, not from pipeline code. Noise, and it
   holds a request slot, but it is not what wedges the walk.
*(The third residual risk — partial walks never reaching the board — was closed
the same day; see below.)*

## Second fix: automatic ASSEMBLE-ONLY fallback with a chain floor

A walk that died at 300/460 used to publish nothing: the non-zero rc carried
straight to `exit` while a night of banked chains sat in the checkpoint and the
board kept painting a date six sessions old. Fetching and assembling are separate
jobs and only the first needs a Gateway — the 09-16 rescue proved it by rebuilding
the whole family offline. That rescue is now automatic, behind **two** floors.

**Gate 1 — cheap, before any work.** Usable US chains in the merged checkpoint
must clear `OPT_ASSEMBLE_FLOOR` (default **250**). 09-22 banked 44; that is not a
board and the fallback does not even start.

**Gate 2 — precise, after the assemble.** The *new* `options.json` must carry at
least `OPT_ASSEMBLE_MIN_PCT` (default **80**) percent of the live-chain coverage
the outgoing board carried. If it does not, `options.json` and `oi.json` are
restored from backups and nothing is published.

The metric for Gate 2 is deliberately **`iv_src == "chain"`**, not "iv30 is not
null". iv30 arrives from two places: a real per-strike quote book (`chain`) and a
value modelled off the close (`close`). On the 09-15 board that split is 211
chain / 144 close of 440 rows — so counting non-null iv30 would have flattered a
thin assemble by ~70% and let a hollow board through the guard.

**A partial board does not close the session.** When the fallback fires,
`run_options.sh` writes `data/run_state/options_partial_<session>.flag` and
deliberately withholds the `.done` marker, so the remaining ladder rungs *and* the
watchdog keep firing — each pass resumes the same checkpoint, walks a few hundred
more chains and re-assembles on top. The board improves through the session
instead of freezing at whatever the first failure left behind. The watchdog reads
that flag too, so a current-dated but thin board no longer reads as FRESH and
retires it early.

Guard logic lives in `pipeline/options_assemble_guard.py`. Verified against the
shipped block for four cases: below floor (aborts untouched), accepted partial,
rejected-too-thin (restores), and assemble-crashed (restores, and says which of
the two it was — those want different responses and conflating them in the log
costs the first ten minutes of a 03:00 diagnosis).
