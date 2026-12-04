# Options pipeline findings and next steps — 2026-09-15/16

## Outcome
- markets.digantdc.com: all 33 Model Hub entries checked. Equity-side models were current throughout.
- Options family (M-004..M-010, T-005..T-007, Option Pricer, Options Picks) was frozen at the 2026-09-04 session
  (OI at 08-31). It is now published at the 2026-09-15 session: 367 of ~445 US names with chains AND OI books.
- Model Hub card errors 19 -> 0 (M-019, M-020). QA gate reds 22 -> 6.

## Findings
1. TWS drops its IBKR uplink (Error 1100) several times per session with a clean local network path. The same
   TWS process recovered on its own twice, so "only a restart clears it" is not generally true.
2. TWS's secdef service (reqSecDefOptParams) goes dark for every name it has not cached while contract lookups
   and market data keep answering. The engine's "25 consecutive secdef timeouts = wedge" rule misread this and
   aborted every run of the session; the ladder's 0/169 record almost certainly contains many such false wedges.
3. The 100-request cap was never the trigger: zero line-limit or pacing errors across six runs.
4. QA reds on India fields and cod_marg are baseline artifacts (India universe 504 -> 1,058 names since the
   2026-09-01 seed; cod_marg 40% baseline is marked aspirational). Not model breaks.
5. swing-odds-model/code/run_daily.sh used a bash-only string compare under zsh; its settle gate never fired.

## Changes shipped
- engine_options_ibkr.py: AAPL control probe before declaring a wedge; IBKR_SECDEF_TIMEOUT / IBKR_SECDEF_TRIES;
  IBKR_OPT_NO_SWEEP=1 keeps errored names un-retried on load and skips the sweep; defaults 60 md + 39 qualify + 1.
- run_options_parallel.py: IBKR_OPT_INFLIGHT_CAP=100 budget, 3 x (25 + 7 + 1) = 99, mop-up 59 + 40 + 1 = 100,
  aborts if over; prints the budget.
- run_options.sh: IV_MAX_AGE_H (default 10h) skips the 36-min IV top-up on a re-kick.
- gateway_watch.py: secdef probe (AAPL + hourly-rotating ETF); verdicts SECDEF_DEGRADED (exit 0) and
  SECDEF_DOWN (exit 4) beside OK / WEDGED / DOWN / UNKNOWN; --skip-secdef for the old probe.
- models/M-019-rv-forecaster, models/M-020-crash-odds: cards trimmed to panel caps, class overrides recorded.
- swing-odds-model/code/run_daily.sh: `[[ a < b ]]` gate.

## Re-kick recipe that worked
1. `pipeline/gateway_watch.py` must say OK or SECDEF_DEGRADED.
2. Pre-mark names TWS will not serve as `{"error": ...}` in data/options_ibkr_checkpoint.json; rm the session marker.
3. `OPT_MODE=full FORCE_RUN=1 IBKR_OPT_NO_SWEEP=1 ./run_options.sh` assembles what is banked and publishes.

## Next steps
1. Tonight's 23:35 rung is the first unattended run under the cap and the new watchdog: check
   data/cron_options.log and data/gateway_status.json in the morning.
2. The ~75 secdef-hang names (NFLX, NEE, NOW, MSFT, NVDA, ORCL, QQQ, PEP ...): if they persist, test whether
   IB Gateway serves their secdef where TWS does not; if it does, move the API back to IB Gateway.
3. Unattended recovery: IBC relogin/restart for TWS or Gateway (owner credentials), or at least an alert when
   SECDEF_DOWN persists beyond an hour.
4. Session labelling: options as_of follows meta.json, so a post-close fetch is labelled the prior session until
   the close rebuild rolls it. Consider labelling by the New York session date.
5. QA baseline: re-seed India consensus fields and set cod_marg to its achievable rate (owner decision; the
   baseline is never auto-updated by design).
6. SEC frames cache is keyed on annual periods only; quarterly frames will not refresh until the year rolls.
   Add the newest instantaneous quarter to the cache key.
7. Model Hub governance: 5 + 6 open High observations on M-021 / M-022 remain open by design.
