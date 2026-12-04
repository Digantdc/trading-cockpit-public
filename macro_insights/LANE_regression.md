# LANE regression — sweep after the Macro insight build (2026-09-25, ~19:10 SGT, read-only)

Role: cockpit-auditor. No files edited, no IBKR calls, no pipeline writes. Verified by reading files,
diffing .bak_2026-09-25_mi stores, one dry pure-file-read call into engine_picks.run_screen(), and
re-running build_public.sh's sanitiser on a scratchpad copy.

1. **home.json**: 16/16 gauges tiles non-null (NIFTY 23063.1, GOLD 4298, CL 94.61, BTC 84375.87, VIX
   15.67). `backdrop` present, 4 items (gauges/fx/commodities/crypto), all `status:ok`. PASS.
2. **engine_picks regime**: dry `run_screen('US', track='quality_dip')` (pure JSON reads, no IBKR) returns
   `regime_at_pick=risk_on`, `regime_def=2026-09-25` = macro.json's `regime.def_version`. Break recorded
   at pipeline/engine_picks.py:617-621. PASS.
3. **engine_option_models.py:64** `risk_free_rate()`: US13W row present in macro.json, last=4.186,
   stale=False. PASS.
4. **common.usd_divisor** (fx_series.parquet) vs .bak: 3/27 ccys >0.1% (NOK −0.209%, PLN −0.138%,
   CHF −0.116%) — matches LANE_fix_fx.md's documented fix (mis-filed snapshot → TV settled close), not a
   regression. **engine_rotation** India/^GSPC (macro_series.parquet) vs .bak: 0 rows >0.1% on matching
   dates; 1-2 rows dropped only at 2024-07-16/17 (pre-lookback) — rotation-safe. PASS.
5. **Cross-face Δ1D**: CL/GOLD match macro.json vs commodities.json exactly (0.00pp). BTC macro −0.01% vs
   crypto −0.22% (0.21pp) is by design (crypto's window is the in-progress UTC day, 5.11h old, vs macro's
   settled session); qa_report.json C21 = OK, documents the exception. PASS.
6. **app.js field reads**: commodities curve_state/basis/roll_yield/roll_flag are lifted from nested
   `term` at app.js:13977-13984, matching commodities.json's schema; fx.json's new asof/stale read at
   app.js:4153-4154, present on every macro.json row. No missing-field breakage found.
7. **node --check** on all 10 web/*.js: clean. index.html cache-busters: app.js 433→434, home.js 21→22,
   new macro_insights.css/js?v=1 — matches the only files touched today; untouched files kept version. PASS.
8. **build_public.sh sanitiser** (lines 85-109): re-ran on a scratchpad COPY of the live
   macro_insights.json — 0 `private:true` objects, 0 `applies_to` keys survive. Reconfirms LANE_assemble.md.
9. **qa_checks.py**: not re-run (read-only). qa_report.json (18:43:57) vs .bak_2026-09-25_mi (pre-build
   12:38): RED unchanged 15/15; every C1-C17 (id,dataset,market) triple byte-identical, 0 changed/missing.
   New rows C18-C23 only, AMBER/OK burn-in. No regression.
10. **Browser check**: no browser tool in this session's toolset — skipped. LANE_ui.md already recorded a
    headless-Chrome pass at build time (0 console errors); repeat before releasing .deploy-hold.

## Verdict
No regressions found. Items 1-9 PASS by independent recompute; every number reproduces what the
builder/verify lanes already claimed — no drift since.

## Open issues
- Item 10 needs a browser-tool session, or the main session, before .deploy-hold release.
- Nothing found needs app_js_requests/wiring_requests/registry_requests.
