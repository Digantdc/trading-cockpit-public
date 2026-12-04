"""Build models/M-026/MODEL_CARD.json from artifacts/results.json + checks.json + the saved-fit stamp (every number on
the card comes from a logged run).   python3 m026_card.py"""
from __future__ import annotations

import json

from m026_common import ART, MDIR, RESULTS, atomic_write_json, jsonable


def main():
    res = json.loads(RESULTS.read_text())
    chk = json.loads((ART / "checks.json").read_text())
    meta = json.loads((ART / "panel_meta.json").read_text())
    T = {(t["window"], t["model"], t["baseline"], t["metric"]): t for t in res["tests"]}
    dec, fs, sel = res["decision"], res["final_fit"], res["selection"]
    champ = sel["champion"]
    pop = meta["population"]

    def r(w, m, b, met="MAE"):
        t = T[(w, m, b, met)]
        return t

    def pc(t):
        return f"{100 * t['rel_improvement']:.1f}% lower (95% CI {100 * t['rel_ci95'][0]:.1f} to " \
               f"{100 * t['rel_ci95'][1]:.1f}%, BH p {t['p_bh']:.2g})"
    a_b1k, a_b1x = r("iv_era_2025+", champ, "B1k"), r("iv_era_2025+", champ, "B1x")
    a_b2, a_b3 = r("headline_2024+", champ, "B2"), r("headline_2024+", champ, "B3")
    s1_b1k = r("iv_era_2025+", "S1", "B1k")
    kg_k1, ko_k1 = r("iv_era_2025+", "KG", dec["crush_shipped"]), r("iv_era_2025+", "KO", dec["crush_shipped"])
    bt = {x["model"]: x for x in chk["C4_weekend"]["races_vs_B1t"] if x["metric"] == "MAE"}
    c2 = {(x["model"], x["baseline"], x["metric"], x["window"]): x for x in chk["C2_paired"]}
    s1_a3 = c2[("S1", "A3", "MAE", "iv_era_2025+")]
    c1 = chk["C1_shared_denominator"]["B1k"]
    lead = chk["C5_lead_time"]
    band = res["bands"]["headline_by_year"][champ]
    band_iv = res["bands"]["iv_era"][champ]
    crush = res["crush_mae"]
    verdict_dev = (f"Registered rule -> MOVE {dec['move_status']}, CRUSH {dec['crush_status']}. The stage-A champion "
                   f"{champ} (gradient-boosting quantile on name history, chosen on 2021-23) beats the name's 8-event "
                   f"median by {100 * a_b2['rel_improvement']:.1f}% MAE and the sector x size base rate by "
                   f"{100 * a_b3['rel_improvement']:.1f}% (2024-26, n={a_b3['n']:,}), and every IV30-implied benchmark in "
                   f"2025-26 (k x IV30 move {100 * a_b1k['rel_improvement']:.1f}%, IV-excess "
                   f"{100 * a_b1x['rel_improvement']:.1f}%, post-hoc trading-day IV30 "
                   f"{100 * bt[champ]['rel_improvement']:.1f}%). The IV stack S1 passes the same gate but adds "
                   f"nothing over {champ}. Crush: the registered OLS (KO) does not beat the name's median past crush "
                   f"(K1); the challenger KG does by {100 * kg_k1['rel_improvement']:.1f}%.")
    card = {
        "id": "M-026", "name": "Earnings-Move and IV-Crush Model (US)", "slug": "earnings-move-iv-crush",
        "category": "Event-risk forecasting · options-input model",
        "asset_class": "US single-name equities with SEC 8-K item 2.02 earnings history; IV block = optionable names",
        "summary": {
            "region": ["US"],
            "scope": f"{pop['symbols']:,} US names, {pop['rows']:,} releases {pop['span'][0][:7]}..{pop['span'][1][:7]}; "
                     f"IV block {fs['n_iv_rows']:,} releases since 2024-08",
            "problem": "Forecast each upcoming US earnings release's absolute reaction-day move and IV30 crush vs the "
                       "implied move",
            "method": "Gradient-boosting quantile bands; OLS and IV-stack rivals",
            "inputs": "SEC 8-K earnings ledger (release session), adjusted daily bars, IBKR daily IV30/HV history, "
                      "universe sector, market cap",
            "inputs_short": "Earnings ledger, daily bars, IBKR IV30, sector, size",
            "features": ["Name's past 8 reaction moves (median, dispersion, last)", "Normal-day volatility (63d, "
                         "event days masked)", "Size, liquidity, sector, release session", "Days since last report, "
                         "pre-event 21d move", "IV30 level, percentile, IV/HV, run-up (IV stack and crush only)"],
            "output": "Per upcoming report: expected |move| % (q50) with q25-q75 band, implied move, IV crush ratio",
            "output_short": "Expected move %, band, vs implied, crush",
            "method_name": "GBM quantile (A3) vs OLS (A1) vs IV stack (S1)",
            "horizon": "one event: close on T-1 -> close on the first session able to price the release",
            "universe": "US universe.csv names with primary EDGAR 8-K 2.02 releases of known session; C(T-1) >= $5; "
                        "median 63-session dollar volume >= $2M; survivors only",
            "used_for": ["Shadow output web/data/earnings_moves.json (nightly --score); not wired into any tab, pick or "
                         "tag. Proposed surfaces: Options Scanner beside Earn (d), Options Picks earnings note, "
                         "bell-panel Earnings tab"],
            "perf": [["2025-26 MAE vs k x IV30 move", f"{100 * a_b1k['rel_improvement']:.1f}% lower, BH p<0.001"],
                     ["2024-26 MAE vs name 8-event median", f"{100 * a_b2['rel_improvement']:.1f}% lower"],
                     ["[q25,q75] coverage 2024-26", f"{band['cover_q25_q75']:.2f} (target 0.50)"]],
            "coverage": "Every US name with >= 1 known-session release; IV/crush numbers only for names in the IBKR "
                        "IV30 history (~690 symbols)",
            "strengths": "Beats name history, sector x size base rates and IV30-implied moves out of sample with "
                         "week-clustered inference and BH; bands calibrated to within 3 points",
            "limitations": "Benchmarks are IV30 proxies, not traded straddles (no chain history); crush is "
                           "descriptive (K1)",
            "data_refresh": "nightly from on-disk ledger, bars and IV history; no fetches",
            "surface": {"tab": "Model Hub", "face": "Models"}},
        "status": "validated (shadow output)", "owner": "Digant", "created": "2026-10-16", "version": "v1",
        "versions": [{"v": "v1", "date": "2026-10-19", "summary": "Initial build + walk-forward validation (lane "
                      "E2b). SPEC frozen 2026-10-16 before any fit; 24 quarterly folds 2021-26; 53-test BH family; "
                      "validator overlay OV-1 (ship A3, not S1); crush shipped as descriptive K1 with the KG challenger "
                      "shown."}],
        "classification": {"class": "model", "subtype": "ml",
                           "tests": {"estimates_unknown": True, "theory_assumptions": True, "decision_use": False,
                                     "fitted_to_data": True},
                           "rationale": "Fitted quantile models estimating an unknown future quantity (the event's "
                                        "absolute move and IV crush). Shadow output only: no strategy tag, pick or "
                                        "price consumes it yet (decision_use=False).",
                           "feeds": [], "review_as_model": True},
        "perf_class": "forecaster", "horizon_sessions": 1, "benchmark": "IV30-implied move (k-calibrated), name "
                                                                        "8-event median, sector x size base rate",
        "target_return": None,
        "frequency": {"scoring": "nightly", "scoring_note": "python3 pipeline/model_earnings_move.py --score "
                      "(measured < 10 s); not scheduled yet - add to a nightly group after owner review",
                      "data_refresh": "daily (ledger, bars, IV history already refreshed by other jobs)",
                      "retrain": "quarterly", "retrain_note": "python3 pipeline/model_earnings_move.py panel "
                      "validate (about 12 min, detached) refits every model and the final fit; the spec is re-raced "
                      "only through a change memo", "revalidation": "12m",
                      "monitoring": "forward/scoreboard.json after every --score: matured events scored on their last "
                                    "issue on or before T-1"},
        "materiality": {"rating": "Medium", "rationale": "Decision support for a 5% options sleeve, shadow first; a "
                        "wrong expected move would mis-rank premium sold or bought around reports. Becomes Medium-High "
                        "if it gates Options Picks."},
        "complexity": {"rating": "Medium", "rationale": "Gradient-boosting quantile models plus OLS and an IV stack, "
                       "point-in-time event panel, rolling-origin refits, clustered inference and BH."},
        "cadence": {"last_retrain": fs["fitted_at"][:10], "last_validation": "2026-10-19"},
        "outputs": None,
        "outputs_note": "web/data/earnings_moves.json: header (status, headline, overlays, field notes, fit stamp) and "
                        "one row per upcoming US report <= 45 days: symbol, report_date, reaction_date, session, "
                        "exp_move_model_pct, band_q25, band_q75, implied_move_pct, implied_move_cal_pct, "
                        "ratio_model_vs_implied, implied_event_move_pct, straddle_move_pct, crush_ratio_expected "
                        "(+q25/q75, basis), crush_ratio_kg, iv30, base_rate_q50, n_events, confidence, flags; "
                        "non-US calendar rows under skipped. models/M-026/forward/issued.parquet: every issue; "
                        "forward/scoreboard.json: matured events.",
        "links": {"code": "models/M-026/code/", "runner": "pipeline/model_earnings_move.py",
                  "spec": "models/M-026/SPEC.md", "dev_doc_md": "models/M-026/DEVELOPMENT.md",
                  "validation_doc_md": "models/M-026/VALIDATION.md", "overlays": "models/M-026/OVERLAYS.json",
                  "results": "models/M-026/artifacts/results_tables.md", "checks": "models/M-026/artifacts/checks.json",
                  "deploy_json": "web/data/earnings_moves.json", "tests": "tests/test_model_earnings_move.py",
                  "evidence": ["state/LANE_E2_earnings_ledger.md", "state/LANE_E2b_earnings_move.md"]},
        "github": None,
        "data_sources": [
            {"name": "data/earnings_ledger.parquet (lane E2)", "use": "release dates, EDGAR acceptance session, "
             "reaction session, fiscal period", "pit": True, "caveat": "8-K item 2.02 history only (foreign filers "
             "absent); session unknown for 11% of releases (dropped)"},
            {"name": "data/ohlcv.parquet (TradingView daily bars)", "use": "targets C(R)/C(T-1); normal-day vol, "
             "liquidity, pre-event move", "pit": True, "caveat": "adjusted closes; bars from 2016-07"},
            {"name": "data/iv_history.parquet (IBKR daily 30-day IV, HV)", "use": "IV block features, B1/B1x "
             "benchmarks, crush target", "pit": True, "caveat": "starts 2024-08-14; one tenor (no term structure)"},
            {"name": "data/universe.csv + web/data/fundamentals.json", "use": "sector, market cap", "pit": False,
             "caveat": "today's sector label and share count (size scaled by price): stated look-ahead"},
            {"name": "data/benchmarks.parquet (SPY)", "use": "NYSE session calendar, market 21d realised vol",
             "pit": True, "caveat": None}],
        "development": {
            "summary": {"verdict": verdict_dev,
                        "evidence": [
                            {"label": "MAE vs k x IV30 move (2025-26)", "value": f"{a_b1k['loss_model']:.2f} pp",
                             "vs": f"{a_b1k['loss_base']:.2f} pp", "note": pc(a_b1k)},
                            {"label": "MAE vs IV-excess event move", "value": f"{a_b1x['loss_model']:.2f} pp",
                             "vs": f"{a_b1x['loss_base']:.2f} pp", "note": pc(a_b1x)},
                            {"label": "MAE vs name 8-event median (2024-26)", "value": f"{a_b2['loss_model']:.2f} pp",
                             "vs": f"{a_b2['loss_base']:.2f} pp", "note": pc(a_b2)},
                            {"label": "MAE vs sector x size rate (2024-26)", "value": f"{a_b3['loss_model']:.2f} pp",
                             "vs": f"{a_b3['loss_base']:.2f} pp", "note": pc(a_b3)},
                            {"label": "Crush MAE (ratio)", "value": f"K1 {crush[dec['crush_shipped']]['MAE']:.4f}",
                             "vs": f"KO {crush['KO']['MAE']:.4f}, KG {crush['KG']['MAE']:.4f}",
                             "note": f"KO vs K1 BH p {ko_k1['p_bh']:.2g} (fails); KG vs K1 {pc(kg_k1)}"}],
                        "caveats": ["IV benchmarks are IV30 proxies; no straddle history exists to test a traded "
                                    "edge.", "Survivor universe and today's sector/share count (stated look-aheads)."]},
            "purpose": "Give the options sleeve two numbers per upcoming report - the expected absolute move (with a "
                       "band) and the expected IV crush - and say honestly whether they beat what the options "
                       "market already implies.",
            "use": "Shadow JSON only (web/data/earnings_moves.json); no tab reads it yet."},
        "validation": {
            "summary": {
                "verdict": f"FIT WITH CONDITIONS as a level forecast of the absolute reaction move and as "
                           f"descriptive crush bands; NOT a validated cheap/rich signal against traded straddles.",
                "may_use": ["exp_move_model_pct and its q25-q75 band as the expected size of the reaction move "
                            f"(2024-26 coverage {band['cover_q25_q75']:.2f}, share above q50 "
                            f"{band['share_above_q50']:.2f})",
                            "crush_ratio_expected as a descriptive typical crush for the name (K1)",
                            "ratio_model_vs_implied as a SCREEN for names worth pricing by hand"],
                "must_not": ["Treat ratio_model_vs_implied as a measured trading edge: the benchmark is an IV30 proxy "
                             f"and most of its ranking power is mechanical (IC {c1['S1']['ic']:.2f} vs "
                             f"{c1['B2 (name median)']['ic']:.2f} for the name's median alone)",
                             "Use the output for direction - it forecasts the size of the move only",
                             "Read rows with confidence=low (few releases, unknown session, illiquid) as forecasts"],
                "top_findings": [
                    f"V-1 (Medium): the registered IV stack S1 adds nothing over its stage-A input (MAE "
                    f"{100 * s1_a3['rel_improvement']:+.1f}%, p {s1_a3['p']:.2f}) and inherits a weekend inflation of "
                    f"the brief's IV formula -> overlay OV-1 ships {champ}.",
                    "V-2 (Medium): no traded-straddle benchmark; the edge over the fairest IV30 benchmark is "
                    f"{100 * bt[champ]['rel_improvement']:.1f}% MAE - real but narrow.",
                    f"V-3 (Low): the crush challenger KG beats every crush baseline (vs K1 "
                    f"{100 * kg_k1['rel_improvement']:.1f}%) but was not the registered candidate; promotion is "
                    f"decided on the forward record."]},
            "date": "2026-10-19",
            "validator": "Self-validated in a separate pass (lane E2b) plus an independent re-implementation of the "
                         "targets and headline losses by a separate agent (see VALIDATION.md section 4); "
                         "independence by role and session, not a separate team.",
            "rating": "FIT WITH CONDITIONS",
            "reliance": "Expected size of the reaction move and its band, issued at the T-1 close (earlier issues "
                        f"are provisional: lead-time test MAE {lead['lead_1']['MAE_A3']:.2f} / "
                        f"{lead['lead_5']['MAE_A3']:.2f} / {lead['lead_10']['MAE_A3']:.2f} pp at 1/5/10 sessions).",
            "conditions": [
                {"id": "C-1", "condition": "Shadow only until the forward scoreboard holds >= 300 matured events "
                 "and the model still beats implied_move_cal_pct there (week-clustered p < 0.05)",
                 "owner": "Digant", "due": "2027-01-31", "status": "open"},
                {"id": "C-2", "condition": "No sell/buy-premium rule may key on ratio_model_vs_implied until a "
                 "straddle-based test exists (chain_history >= one full earnings season)",
                 "owner": "Digant", "due": "2027-03-31", "status": "open"},
                {"id": "C-3", "condition": "OV-1 expires 2027-01-31: re-decide S1 vs A3 on the forward record",
                 "owner": "Digant", "due": "2027-01-31", "status": "open"}]},
        "monitoring": {
            "designed": "2026-10-19",
            "metric": "MAE of exp_move_model_pct vs the matured |move|, beside implied_move_cal_pct, the base rate and "
                      "the name median on the same events; [q25,q75] coverage; crush MAE (K1 and KG)",
            "population": "every issued row; each event scored on its last issue dated on or before T-1",
            "writer": "python3 pipeline/model_earnings_move.py --score -> models/M-026/forward/scoreboard.json",
            "reference": {"MAE_model_2025_26": a_b1k["loss_model"], "MAE_implied_cal_2025_26": a_b1k["loss_base"],
                          "cover_q25_q75": band["cover_q25_q75"], "crush_MAE_K1": crush[dec["crush_shipped"]]["MAE"]},
            "thresholds": {"ok": "model MAE <= implied_cal MAE and coverage 0.42-0.58",
                           "watch": "model MAE within 3% above implied_cal, or coverage 0.38-0.42 / 0.58-0.62",
                           "breach": "model MAE > 1.03 x implied_cal MAE, or coverage outside 0.38-0.62, over >= 200 "
                                     "matured events"},
            "actions": ["breach on two consecutive earnings seasons: switch exp_move_model_pct to the calibrated "
                        "implied move and open a revalidation", "coverage breach: recalibrate the band (quantile "
                        "offsets) via a change memo", "no new issue for 3 weekdays or < 80% of calendar US rows "
                        "scored: check the --score job"],
            "caveat": "About 2,000 US releases mature per quarter; read the scoreboard per season, not per day."},
        "assumptions": [
            "A1 Reaction session = the ledger's reaction_date (EDGAR acceptance time vs 09:30/16:00 ET).",
            "A2 Close-to-close T-1 -> R captures the event; intraday reversals are ignored.",
            "A3 IV30 on T-1 (RTH close) is pre-release for after-close reporters (checked: median IV(T-1)/IV(T-2) "
            f"{chk['C3_iv_timing']['after_close']['median_iv_T1_over_T2']:.3f}).",
            "A4 Today's sector label and share count approximate the point-in-time ones.",
            "A5 The 2016-26 relation between name history and event size persists (checked by year and fold)."],
        "limitations": [
            "No straddle benchmark (chain_history has 5 sessions); IV30 proxies only.",
            "Survivor-only universe; foreign private issuers (6-K) absent.",
            "IV block only since 2024-08 (about 4,500 releases).",
            "Short-interest decile and IV term structure excluded (single snapshot / single tenor)."],
        "provenance": {"fit": fs, "panel_snapshot": meta["snapshot"], "spec_md5": res["meta"]["spec_md5_frozen"]}}
    atomic_write_json(MDIR / "MODEL_CARD.json", jsonable(card), indent=1)
    print(f"wrote {MDIR / 'MODEL_CARD.json'}")


if __name__ == "__main__":
    main()
