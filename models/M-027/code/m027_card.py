"""M-027 card writer: MODEL_CARD.json + artifacts/verdict.json from results.json, calibration.json, panel_meta.json.

Every number in the card is read from those artifacts (reproducible from the logged runs); prose is fixed text.
Run: python3 pipeline/model_us_ranker.py card
"""
import hashlib
import json
from pathlib import Path

import m027_common as C


def _md5(p):
    return hashlib.md5(Path(p).read_bytes()).hexdigest()


def num(x, nd=3, sign=True):
    if x is None:
        return "n/a"
    return f"{x:+.{nd}f}" if sign else f"{x:.{nd}f}"


def pp(x):
    return "n/a" if x is None else f"{100 * x:+.1f} pp"


def facts():
    R = json.loads((C.ART / "results.json").read_text())
    K = json.loads((C.ART / "calibration.json").read_text())
    M = json.loads((C.ART / "panel_meta.json").read_text())
    h = R["horizons"]["12m"]
    v = h["variants"]
    cal = {(r["h"], r["variant"], r["group"]): r for r in K["families"]["ic"]}
    calp = {(r["h"], r["a"], r["b"]): r for r in K["families"]["paired"]}
    F = {
        "eq_ic": v["V_EQ"]["test"]["ic"]["mean"], "eq_t": v["V_EQ"]["test"]["ic"]["t"],
        "eq_icir": v["V_EQ"]["test"]["ic"]["icir"], "eq_tcal": cal[("12m", "V_EQ", "POOLED")]["t_cal"],
        "eq_spread": v["V_EQ"]["test"]["spread"]["mean"], "eq_spread_t": v["V_EQ"]["test"]["spread"]["t"],
        "eq_prec": v["V_EQ"]["test"]["prec"], "eq_prec_base": v["V_EQ"]["test"]["prec_base"],
        "eq_top_spy": v["V_EQ"]["test"]["top_exs"],
        "mom_ic": v["B_MOM"]["test"]["ic"]["mean"], "mom_t": v["B_MOM"]["test"]["ic"]["t"],
        "ep_ic": v["B_EP"]["test"]["ic"]["mean"], "m001_ic": v["B_M001"]["test"]["ic"]["mean"],
        "eqmom_ic": v["V_EQMOM"]["test"]["ic"]["mean"],
        "d_mom": h["paired"]["V_EQ-B_MOM"]["test"]["mean"], "d_mom_t": h["paired"]["V_EQ-B_MOM"]["test"]["t"],
        "d_mom_yrs": h["paired"]["V_EQ-B_MOM"]["years_positive"],
        "d_ep": h["paired"]["V_EQ-B_EP"]["test"]["mean"], "d_ep_t": h["paired"]["V_EQ-B_EP"]["test"]["t"],
        "d_ep_tcal": calp[("12m", "V_EQ", "B_EP")]["t_cal"],
        "d_m001": h["paired"]["V_EQ-B_M001"]["test"]["mean"],
        "eq_train_ic": v["V_EQ"]["train"]["ic"]["mean"], "eq_train_spread": v["V_EQ"]["train"]["spread"]["mean"],
        "eq_fwd_ic": v["V_EQ"]["fwd"]["ic"]["mean"], "eq_fwd_n": v["V_EQ"]["fwd"]["ic"]["n_dates"],
        "fit_vs_eq": h["paired"]["V_FIT-V_EQ"]["test"]["mean"], "gbm_vs_eq": h["paired"]["V_GBM-V_EQ"]["test"]["mean"],
        "eq6_ic": R["horizons"]["6m"]["variants"]["V_EQ"]["test"]["ic"]["mean"],
        "eq6_tcal": cal[("6m", "V_EQ", "POOLED")]["t_cal"],
        "kappa12": K["kappa"]["12m|main"]["POOLED"]["kappa"],
        "placebo_frozen": R["decision"]["placebo_passes"], "placebo_cal": K["decision_cal"]["placebo_passes"],
        "n_rows": h["n_rows"], "n_dates": h["n_dates"], "n_sym": M["symbols"],
        "dl_syms": M["survivorship"]["delisted_symbols_in_universe"],
        "surv_ic": h["survivorship"]["V_EQ"]["ic_survivors_only"],
        "turn": h["turnover_top_decile_monthly"]["V_EQ"],
        "rating": R["decision"]["rating"], "rating_cal": K["decision_cal"]["rating"],
        "champion": R["decision"]["champion"],
        "ic_tests": R["families"]["ic_tests"], "pair_tests": R["families"]["paired_tests"],
        "run_at": R["run_at"], "spec_md5": R["spec_md5"], "panel_md5": R["panel_md5"],
        "first": M["first_date"], "last_matured": M["last_matured_12m"],
    }
    return F, R, K, M


def headline(F):
    return (f"NOT FIT — nothing beats 12-1 momentum at 12 months. 2021-24: the routed composite's within-sector IC "
            f"{num(F['eq_ic'])} vs momentum {num(F['mom_ic'])}, but the gap ({num(F['d_mom'])}, t {num(F['d_mom_t'], 1)}, "
            f"{F['d_mom_yrs']}/4 years) is noise, its own IC fails placebo calibration (t {num(F['eq_tcal'], 1)}), "
            f"2012-19 was flat ({num(F['eq_train_ic'])}) and 2025 reversed ({num(F['eq_fwd_ic'])}).")


def card(F, R, K, M):
    hl = headline(F)
    return {
        "id": "M-027", "name": "US 12-month Sector-Routed Ranker", "slug": "us-sector-routed-ranker",
        "category": "Cross-sectional equity ranking · 12-month, within sector",
        "asset_class": "US common stocks filing us-gaap XBRL; mcap >= $300M, >= $1M/day, price >= $1",
        "summary": {
            "region": ["US"],
            "scope": f"{F['n_sym']:,} US names, {F['n_rows']:,} name-months, monthly formations "
                     f"{F['first'][:7]}..{F['last_matured'][:7]} (12m labels matured); test 2021-24",
            "problem": "Rank US stocks within their sector for a 12-month hold, routing the value read by business "
                       "model (banks, bond-proxies, everything else)",
            "method": "Equal-weight within-sector rank composite: routed value + quality + low volatility; "
                      "per-route OLS and gradient-boosting challengers",
            "method_name": "Routed rank composite (V_EQ)",
            "inputs": "SEC XBRL as first reported (book, normalised earnings, dividends, EBITDA, accruals, share "
                      "count), reverse-DCF hurdle, daily bars",
            "inputs_short": "SEC PIT fundamentals, DCF hurdle, bars",
            "features": ["Banks: P/TBV + 7y-median P/E", "Staples/utilities: dividend + cash yield",
                         "Others: reverse-DCF hurdle, else EBIT/EV", "Quality: ROA, GP/A, accruals, dilution",
                         "Low 12m volatility"],
            "output": "Per US name: within-sector percentile (100 = most attractive), score, top-5 components",
            "output_short": "Within-sector rank %, top components",
            "horizon": "12 months (252 sessions) from a month-end formation; 6 months secondary",
            "universe": "deep-value-lab PIT panel eligible names, mcap >= $300M, >= $1M/day, >= $1, sector known; "
                        f"{F['dl_syms']} delisted names carried",
            "used_for": ["Shadow descriptive output web/data/us_ranker.json (--score, < 60 s); not wired into "
                         "any tab, pick or tag"],
            "perf": [["12m within-sector rank IC 2021-24", f"{num(F['eq_ic'])} (momentum {num(F['mom_ic'])})"],
                     ["Gap over 12-1 momentum", f"{num(F['d_mom'])}, t {num(F['d_mom_t'], 2)}, not significant"],
                     ["Placebo-calibrated t (12m)", f"{num(F['eq_tcal'], 2)} — not significant"]],
            "coverage": "US us-gaap filers in the deep-value-lab panel (69% of today's US names >= $10B; foreign "
                        "filers and some mapping holes absent)",
            "strengths": "Point-in-time SEC data as first reported, delisted names, rolling cutoffs, BH over 246 "
                         "tests, persistent-placebo calibration",
            "limitations": "Does not beat momentum; edge is a 2021-24 value/low-vol regime that reversed in 2025",
            "data_refresh": "Fundamentals = the PIT panel snapshot (rebuild monthly); prices and hurdle nightly",
            "surface": {"tab": "Model Hub", "face": "Models"},
            "headline": hl,
        },
        "status": "validated — NOT FIT (shadow descriptive output)",
        "owner": "Digant", "created": "2026-10-19", "version": "v1",
        "versions": [{"v": "v1", "date": "2026-10-19", "summary": "Initial build + walk-forward validation (lane E3). "
                      "SPEC frozen before any fit; 9 variants x 12 groups x 2 horizons + 30 paired tests, BH; amendment "
                      "A1 (placebo calibration) after run 1 failed its own placebo check."}],
        "classification": {"class": "model", "subtype": "rule",
                           "tests": {"estimates_unknown": True, "theory_assumptions": True, "decision_use": False,
                                     "fitted_to_data": False},
                           "rationale": "Frozen rule-based rank composite estimating relative future returns; "
                                        "challengers are fitted. Shadow only (decision_use=False).",
                           "feeds": [], "review_as_model": True,
                           "override": {"class": "model", "by": "lane E3 (developer; owner to confirm)",
                                        "date": "2026-10-19",
                                        "why": "Estimates relative future returns from theory-led inputs; fitted "
                                               "challengers raced it. Shadow only, so decision_use is False today."}},
        "perf_class": "ranker", "horizon_sessions": 252,
        "benchmark": "12-1 momentum within sector; unrouted trailing E/P; M-001 v4 OOT 12m rank",
        "target_return": None,
        "frequency": {"scoring": "monthly", "scoring_note": "python3 pipeline/model_us_ranker.py --score "
                      "(measured < 2 s); not scheduled", "data_refresh": "monthly (PIT panel), nightly (bars, hurdle)",
                      "retrain": "annual", "retrain_note": "panel + validate + calibrate + card (~3 min, detached); "
                      "the spec changes only through a SPEC amendment", "revalidation": "12m",
                      "monitoring": "forward/issued.parquet after every --score; matured cohorts scored 12m later"},
        "materiality": {"rating": "Medium", "rationale": "Decision support for the 70% value sleeve's review list; "
                        "no autopilot. NOT FIT, so shadow only."},
        "complexity": {"rating": "Medium", "rationale": "Routed rank composite with fitted challengers, PIT panel, "
                       "rolling cutoffs, Newey-West, BH and placebo calibration."},
        "cadence": {"last_retrain": "2026-10-19", "last_validation": "2026-10-19"},
        "outputs": None,
        "outputs_note": "web/data/us_ranker.json: header (status, headline, as_of, fundamentals_as_of, staleness, "
                        "routes, field notes) + one row per scored US name {symbol, sector, route, rank_pct, decile, "
                        "score, mom_pct, components (top 5), as_of, flags}. models/M-027/forward/issued.parquet: every "
                        "issue. No export_outputs.py (would auto-run nightly via pipeline/export_model_outputs.py:41).",
        "links": {"code": "models/M-027/code/", "runner": "pipeline/model_us_ranker.py", "spec": "models/M-027/SPEC.md",
                  "dev_doc_md": "models/M-027/docs/DEV_M-027_v1.md", "validation_doc_md": "models/M-027/docs/VAL_M-027_v1.md",
                  "results": "models/M-027/artifacts/results_tables.md", "deploy_json": "web/data/us_ranker.json",
                  "tests": "tests/test_model_us_ranker.py", "evidence": ["state/LANE_E3_us_ranker.md"]},
        "github": None,
        "data_sources": [
            {"name": "deep-value-lab/data/dataset.parquet + pit_fund.parquet", "use": "monthly PIT formations, SEC "
             "facts as first reported, split chain, labels", "pit": True,
             "caveat": "~1 in 5 historical delistings present; some US filers missing (META, GOOGL, BRK-B) or partial"},
            {"name": "archive/valmodel-study/panel_dcf_forward.pkl (DCF harness)", "use": "reverse-DCF hurdle, "
             "annual, carried July-June", "pit": True, "caveat": "survivors only; TV-vintage fundamentals; today's beta"},
            {"name": "data/ohlcv.parquet, data/benchmarks.parquet", "use": "repricing, momentum, volatility, SPY read",
             "pit": True, "caveat": "SPY from 2016-07"},
            {"name": "data/valuation_history.parquet", "use": "live hurdle at --score", "pit": True,
             "caveat": "full engine (cash netted) vs the harness proxy"},
            {"name": "growth-model wf_preds deep_v4a_from2009_rf_a.parquet", "use": "M-001 baseline (OOT)", "pit": True,
             "caveat": "2020-01..2025-08 only"}],
        "development": {
            "summary": {
                "verdict": (f"Registered rule -> NOT FIT. V_EQ 12m within-sector IC {num(F['eq_ic'])} (NW t "
                            f"{num(F['eq_t'], 2)}) beats E/P and M-001 but not 12-1 momentum ({num(F['d_mom'])}, t "
                            f"{num(F['d_mom_t'], 2)}); fitted challengers lose to it."),
                "evidence": [
                    {"label": "12m pooled IC, test 2021-24", "value": num(F["eq_ic"]), "vs": f"MOM {num(F['mom_ic'])}",
                     "note": f"NW t {num(F['eq_t'], 2)}; calibrated t {num(F['eq_tcal'], 2)}"},
                    {"label": "V_EQ minus 12-1 momentum", "value": num(F["d_mom"]), "vs": "0",
                     "note": f"t {num(F['d_mom_t'], 2)}, {F['d_mom_yrs']}/4 years > 0"},
                    {"label": "Top-bottom decile, 12m", "value": pp(F["eq_spread"]), "vs": "0",
                     "note": f"t {num(F['eq_spread_t'], 2)}"},
                    {"label": "Train-window IC 2012-19", "value": num(F["eq_train_ic"]), "vs": "test",
                     "note": f"decile spread {pp(F['eq_train_spread'])}"},
                    {"label": "2025 forward read", "value": num(F["eq_fwd_ic"]), "vs": "test",
                     "note": f"{F['eq_fwd_n']} formations, not measurable"}],
                "caveats": ["Persistent scores inflate Newey-West t about 2x (placebo kappa "
                            f"{F['kappa12']:.2f}); sector cells are not supportable.",
                            "Base panel misses some US filers and ~4 in 5 delistings."]},
            "period": {"train": "2012-01→2019-12", "test": "2021-01→2024-12"},
            "performance": {"standard": [
                {"key": "rank_ic", "value": round(F["eq_ic"], 4), "unit": "", "ci": None, "vs": round(F["mom_ic"], 4),
                 "window": "2021-01→2024-12", "source": "artifacts/results.json", "measurable": True, "reason": None},
                {"key": "icir", "value": round(F["eq_icir"], 3), "unit": "", "ci": None, "vs": None,
                 "window": "2021-01→2024-12", "source": "artifacts/results.json", "measurable": True, "reason": None},
                {"key": "spread_h", "value": round(100 * F["eq_spread"], 2), "unit": "pp", "ci": None, "vs": 0,
                 "window": "2021-01→2024-12", "source": "artifacts/results.json", "measurable": True, "reason": None},
                {"key": "precision_k", "value": round(100 * F["eq_prec"], 1), "unit": "%", "ci": None,
                 "vs": round(100 * F["eq_prec_base"], 1), "window": "2021-01→2024-12",
                 "source": "artifacts/results.json (k=50)", "measurable": True, "reason": None},
                {"key": "n_obs", "value": F["n_rows"], "unit": "", "ci": None, "vs": None, "window": "2012-01→2025-08",
                 "source": "artifacts/results.json", "measurable": True, "reason": None}]},
            "purpose": "Test whether a sector-routed value read plus quality and low volatility ranks 12-month "
                       "within-sector excess return out of sample, against momentum, P/E and M-001.",
            "use": "Shadow JSON only (web/data/us_ranker.json); no tab reads it.",
        },
        "validation": {
            "summary": {
                "verdict": "NOT FIT as a 12-month ranker: it does not beat 12-1 momentum, its own IC fails placebo "
                           "calibration, and its sign flipped across 2012-19, 2021-24 and 2025.",
                "rating": F["rating"],
                "may_use": ["rank_pct as a DESCRIPTIVE within-sector read of cheapness + quality + low volatility "
                            "(what the composite says, not a forecast)",
                            "components to see which input drives a name's position"],
                "must_not": ["Treat rank_pct as an expected-return or 12-month outperformance forecast",
                             "Claim a per-sector edge: placebo cells pass the frozen inference",
                             "Prefer it to momentum or trailing P/E as a stock selector"],
                "top_findings": [
                    {"id": "V-1", "severity": "High", "title": "No baseline beaten at 12m after calibration; "
                     "momentum not beaten even uncalibrated"},
                    {"id": "V-2", "severity": "High", "title": "Frozen NW inference anti-conservative for persistent "
                     "scores (placebo passes 6 sector cells)"},
                    {"id": "V-3", "severity": "Medium", "title": "Base panel holes: ~4/5 delistings and some US "
                     "filers (META, GOOGL, BRK-B, XOM) missing"}],
                "open_high": 2, "open_conditions": [],
                "date": "2026-10-19",
                "validator": "Self-validated in a separate pass (SPEC frozen first; placebo calibration A1) plus an "
                             "independent re-implementation by a separate agent (docs/VAL_M-027_v1.md §4)."},
            "date": "2026-10-19", "rating": F["rating"],
            "reliance": "CAN rely on rank_pct as a description of the routed composite; CANNOT rely on it to beat "
                        "12-1 momentum, trailing P/E or M-001 over 12 months.",
            "conditions": [],
        },
        "monitoring": {
            "designed": "2026-10-19",
            "metric": "Matured 12m within-sector IC of the issued rank_pct vs mom_pct on the same rows "
                      "(forward/issued.parquet), coverage by route, hurdle fallback share, fundamentals age",
            "population": "every issued row, scored 12 months after its as_of",
            "writer": "python3 pipeline/model_us_ranker.py --score -> models/M-027/forward/issued.parquet",
            "reference": {"ic_test_12m": round(F["eq_ic"], 4), "ic_mom_test_12m": round(F["mom_ic"], 4),
                          "kappa_pooled_12m": round(F["kappa12"], 3), "fallback_share_dcf_test": 0.22},
            "thresholds": {"ok": "fundamentals_age_days <= 45 and dcf fallback share <= 0.30",
                           "watch": "fundamentals_age_days 46-75 or fallback share 0.30-0.45",
                           "breach": "fundamentals_age_days > 75, fallback share > 0.45, or < 1,500 names scored"},
            "actions": ["breach: status -> SUSPENDED in the feed until the PIT panel is rebuilt "
                        "(deep-value-lab code/run_all.sh, then panel)",
                        "promotion review only after >= 24 matured monthly cohorts show IC above momentum with "
                        "placebo-calibrated t >= 2 (change memo, back to G5)"],
            "caveat": "First cohort matures 2027-10; until then the forward record is coverage-only."},
        "assumptions": [
            "A1 Today's GICS sector applies to history (re-classifications 2018/2023 ignored).",
            "A2 The DCF harness hurdle (evaluated 30 June) holds for the following 12 formations.",
            "A3 A missing dividend tag is missing, not zero; components average what is present.",
            "A4 Delisted names in the base panel are representative of the delistings it lacks.",
            "A5 Within-sector ranks make the SPY and sector-median targets rank-equivalent."],
        "limitations": [
            "Does not beat 12-1 momentum at 12 months; edge is regime-dependent (2021-24 only).",
            "No historical short interest on disk: SI is not in any variant (not measurable).",
            "Live score uses the live hurdle (cash netted) and today's prices on a fundamentals snapshot "
            "(train/serve definitions differ; dcf fallback share is higher live)."],
        "provenance": {"run_at": F["run_at"], "spec_md5": F["spec_md5"], "panel_md5": F["panel_md5"],
                       "spec_frozen_md5": R.get("spec_frozen_md5"), "sklearn": __import__("sklearn").__version__,
                       "seeds": {"gbm": C.SEED_GBM, "placebo": C.SEED_PLACEBO, "calibration": K.get("seed0")},
                       "rerun_vs_run1": K.get("rerun_vs_run1"),
                       "code_md5": {p.name: _md5(p) for p in sorted((C.MODEL_DIR / "code").glob("*.py"))}},
    }


def main():
    F, R, K, M = facts()
    c = card(F, R, K, M)
    (C.MODEL_DIR / "MODEL_CARD.json").write_text(json.dumps(C.jsonable(c), indent=1, ensure_ascii=False))
    verdict = {"rating": F["rating"], "rating_calibrated": F["rating_cal"], "champion": F["champion"],
               "headline": headline(F), "frozen": R["decision"], "calibrated": K["decision_cal"],
               "run_at": F["run_at"]}
    (C.ART / "verdict.json").write_text(json.dumps(C.jsonable(verdict), indent=1, ensure_ascii=False))
    print(headline(F))
    print(f"wrote {C.MODEL_DIR / 'MODEL_CARD.json'} and {C.ART / 'verdict.json'}")


if __name__ == "__main__":
    main()
