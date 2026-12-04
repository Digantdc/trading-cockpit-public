# LANE fix:commodities — R5 / P0-5 + P0-7 (commodity curve archive)  · 2026-09-25 17:15 SGT
Status: DONE (pipeline). app.js copy changes are requests only, in REQUESTS_commodities_lane.json (9 anchored old→new, each matched exactly once at 17:12).

## Inherited vs this lane
- Inherited (killed 13:15 attempt, audited line by line, kept): the websocket settled-bar rule (bar ts+6h, complete once past the
  symbol's own session end + 10 min), one contract per row (max-OI month), OI floor max(1,000, 3% of front), YYYYMMDD expiry,
  12-month leg for NG/HO/RB/grains, day-count roll/yr with ±50 cap + `roll_flag` capped|short_gap, `session_date`, `delta_symbol`,
  same-session cross-check, archive upsert on (root, contract, session_date) through guarded_to_parquet (99% floor).
- This lane: roll-day base in roll_free_changes = new contract's prior close, adj.shift()−(adj−unadj). The brief's adj.diff()/unadj.shift()
  was kept on every non-roll day. CL Δ1W −2.641 → −2.695 = CLX2026's own −2.695. Also: METHOD text, 12 offline tests, a full rebuild, verification, requests.
- Originals: pipeline/fetch_commodities.py.bak_2026-09-25_mi, web/data/commodities.json.bak_2026-09-25_mi (untouched);
  inherited version snapshot state/snapshots/fetch_commodities.py.inherited-mi-1706.

## Files
pipeline/fetch_commodities.py · web/data/commodities.json (rebuilt) · data/commodity_curves.parquet (new, 294 rows, session 2026-09-24,
11 roots, every unexpired month with OI>0, 37 ws_settle + 257 scanner-derived settles) · tests/test_fetch_commodities_contracts.py (new)
· macro_insights/REQUESTS_commodities_lane.json (new).

## Before → after (feed session 2026-09-24; verified on an independent tv_ws_history pull + scanner close−change_abs, 26/26 legs agree)
| Defect | Before (.bak) | After | TradingView check |
|---|---|---|---|
| D1 NG next-session print | NG1! 3.168, Δ1D −3.91% | NGX2026 3.370, +6.88% | NGX 3.153→3.370 = +6.88%; NGV(1!) 3.023→3.297 = +9.06%; live 09-25 bar 3.255 correctly excluded |
| D1 CL / GC | CL 94.29 −0.34%; GC 4306.5 +0.20% | CL 94.61 +2.66%; GC 4298.0 −0.47% | CLX 92.16→94.61; GCZ 4318.4→4298.0 |
| D2/D7 one contract, OI | NG price NGV, OI 26,447; SB OI 84,761 | NGX OI 451,073 (via NG2!); SBH2027 18.61, OI 599,139 (via SB2!) | SBH 18.80→18.61 = −1.01% |
| D3 roll gap in Δ1W (CL) | −15.03% (09-23 run) | −2.69% | CLX 97.23 (09-17) → 94.61 = −2.695% |
| D4 gold curve noise | −3.11%/yr vs GCF2027 (OI 576) | −5.32%/yr vs GCG2027, basis +0.838% | GCG 4334.0 / GCZ 4298.0 −1 = +0.838% |
| D5 NG ×12 seasonal | −111%/yr (Nov→Dec) | NGX26→NGX27 12-month: basis +6.20%, −5.86%/yr | NGX27 3.579 |
| D5 CL | +48.9%/yr unflagged | +48.06%/yr flagged short_gap (30 d), basis −3.92% | CLZ 90.90 |
| D6 expiry | read as epoch (1970-08-23) | parsed YYYYMMDD; days_to_expiry on every leg | NGV 20260928 |
| Cross-check | spot vs live print, note hard-coded "Dec future" | same-session settle vs spot: GC +0.51, SI +0.28, CL −0.15 | within_gate true ×3 |
Brent −55 (critic 10): ICEEUR:BRN1! adjusted is +31.8 at its 320-bar minimum, so the bars this run pulls stay positive. No % change is taken on an adjusted level anywhere.

## How to run / verify
`python3 pipeline/fetch_commodities.py [--dry-run]` (~60-100 s, 57 ws symbols ≤ 80, 68 sockets sequential, 0 errors; the old script took a few seconds).
`python3 -m pytest -q tests/test_fetch_commodities_contracts.py` → 12 passed.

## Open issues / requests
- app.js copy (REQUESTS_commodities_lane.json): strip leads with un-annualised spread + legs, gate text reads within_gate, no "10-minute
  delayed", neutral chips + new `flat` state (ZC now flat), roll tooltip explains cap/short_gap, optional Spread column. Bump ?v=.
- Wiring: none new (archive is written inside the existing run_close_refresh.sh:158 step), but that step now takes ~1.5 min, not seconds.
  run_close_refresh.sh:17-19 "every bar is a true close" is still false for macro_series CL=F/GC=F: its owner should take settles
  keyed by `delta_symbol` / `session_date` (Gauges CL/GOLD Δ1D agreement, D8).
- QA (qa_checks owner): the C19 check "front ≠ curve front" can no longer fire. Add term.roll_flag / basis_pct sanity checks, and archive growth to C18.
  run_status/app.js REF_EXEMPT could drop commodities now that the envelope carries session_date.
- HG compares Z→F (serial month clears the OI floor), so it is flagged short_gap. KC/SB/CT/CL are front-next by design.
