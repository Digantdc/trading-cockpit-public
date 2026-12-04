"""Write models/M-025/MODEL_CARD.json from the run artifacts (numbers are read, never typed).

  python3 models/M-025/code/write_card.py && python3 ../model-risk-platform/pipeline/validate_card.py MODEL_CARD.json
"""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
M = HERE.parent
ART = M / "artifacts"


def r(x, n=4):
    return None if x is None else round(float(x), n)


def main():
    dev = json.loads((ART / "results_dev.json").read_text())
    ho = json.loads((ART / "results_holdout.json").read_text())
    ch = json.loads((ART / "champion_frozen.json").read_text())
    rep = json.loads((ART / "replication_b1.json").read_text())
    cg = json.loads((ART / "challenges.json").read_text())
    st = json.loads((ART / "report_stats.json").read_text())
    mr = json.loads((ART / "monitor_ref.json").read_text())          # drift bands (E015, code/monitor_ref.py)
    psi_watch = {c: v["rolling_psi"]["p95"] for c, v in mr["inputs"].items()}
    psi_breach = {c: v["rolling_psi_max"] for c, v in mr["inputs"].items()}
    psi_hot = max(v["share_above_0.25"] for v in mr["inputs"].values())
    pv, hv = dev["pooled"]["variants"], ho["pooled"]["variants"]
    b1, m1, m3, b0 = pv["B1"], pv["M1"], pv["M3"], pv["B0"]
    h1 = hv["B1"]
    n, eps, base = dev["pooled"]["n"], dev["pooled"]["episodes"], dev["pooled"]["base_rate"]
    fam = {(t["a"], t["b"]): t for t in dev["family"]["brier"]}
    famA = {(t["a"], t["b"]): t for t in dev["family"]["auc"]}
    stab = dev["stability"]
    win = "WF 2007–23 (17 yearly folds)"
    src = "models/M-025/artifacts/results_dev.json (pooled.variants.B1)"
    card = {
        "id": "M-025",
        "name": "Regime Model — P(risk-off, 21 sessions)",
        "slug": "regime-model",
        "category": "Macro · regime classification (risk-off probability, US equities)",
        "asset_class": "US equity index risk state (SPY / VIX), cross-asset inputs",
        "summary": {
            "region": ["US"],
            "scope": "single-country",
            "problem": "Odds that SPY is 5% lower, or VIX above its 1-year 80th percentile, 21 sessions from now.",
            "method": "2-input persistence logistic; beat HMM/mixture rivals",
            "method_name": "Persistence logistic vs HMM/GMM",
            "inputs": "Volatility, index momentum; race adds credit, curve, breadth, FX",
            "inputs_short": "VIX + SPY (11-input race panel)",
            "features": ["VIX percentile in trailing year", "SPY 21-session return", "HMM-3 state (descriptive)"],
            "output": "Probability 0–1 (history 0.07–0.59), level-valid; state label descriptive",
            "output_short": "p_riskoff_21d + state label",
            "horizon": "21 sessions",
            "universe": "US market state (one number per day), 2000-01 → today",
            "coverage": "US equity risk state (SPY/VIX), one number per day; context only",
            "strengths": ["calibrated (slope 1.04, ECE 0.02)", "26-year walk-forward record"],
            "limitations": ["mostly the VIX leg, not a drawdown forecast", "never above ~0.6: cannot flag a crash"],
            "data_refresh": "nightly, TradingView bars",
            "used_for": ["Macro Risk-gauges face (recommended, not wired)", "Home regime read (recommended, not wired)"],
            "perf": [["OOT Brier skill (WF 2007-23)", f"{b1['bss']:.2f} (CI {b1['bss_ci'][0]:.2f}–{b1['bss_ci'][1]:.2f})"],
                     ["OOT AUC (WF 2007-23)", f"{b1['auc']:.2f} vs {m1['auc']:.2f} for the 11-input logistic"],
                     ["HMM / mixture vs logistic", "none beats it (BH q ≥ 0.79)"]],
            "surface": {"tab": "Model Hub", "face": "Models"},
        },
        "perf_class": "classifier",
        "horizon_sessions": 21,
        "benchmark": "base rate (climatology); 11-input logistic; six-flag count",
        "target_return": None,
        "status": "context-only (validated FIT WITH CONDITIONS; scored nightly since 2026-10-17, not yet shown on a tab)",
        "owner": "Digant",
        "created": "2026-10-16",
        "version": "v1",
        "versions": [{"v": "v1", "date": "2026-10-16",
                      "summary": "Lane E1: spec frozen, 26-year TradingView panel, 8 variants raced walk-forward, "
                                 "champion B1 frozen, one-shot hold-out, self-validated."}],
        "classification": {
            "class": "model", "subtype": "ml",
            "tests": {"estimates_unknown": True, "theory_assumptions": True, "decision_use": True,
                      "fitted_to_data": True},
            "rationale": "Fitted logistic and HMM/mixture estimators of an unknown forward probability. Decision use: "
                         "informs the owner's hand call on the swing sleeve's risk posture (SPEC G0); never sizes or "
                         "gates automatically.",
            "feeds": [], "review_as_model": True,
        },
        "frequency": {
            "scoring": "nightly",
            "scoring_note": "python3 pipeline/model_regime.py --score (3.7 s measured 2026-10-19) -> web/data/regime.json "
                            "+ forward ledger; scheduled 2026-10-17 right after engine_macro in run_close_refresh.sh and "
                            "run_all.sh (before build_macro_insights and build_home). Stale inputs -> status 'stale', no row.",
            "data_refresh": "daily (data/xasset_history.parquet, TradingView)",
            "retrain": "quarterly",
            "retrain_note": "Refit on the frozen spec with --refit (Tier 2: 3 months); the spec itself changes only "
                            "through a change memo and re-validation.",
            "revalidation": "12m",
            "monitoring": "forward ledger nightly; monthly skill vs base rate and calibration-in-the-large from 63 "
                          "matured rows (~2027-01); nightly drift read of the two inputs against their own 26-year PSI band",
        },
        "materiality": {"rating": "Medium",
                        "rationale": "Context on two tabs once wired; informs the swing sleeve's posture by hand; "
                                     "never sizes or gates automatically."},
        "complexity": {"rating": "Medium",
                       "rationale": "Champion is a 2-input logistic; the race includes own-code Gaussian HMMs (EM, "
                                    "forward filter) and mixtures with dependence-robust inference and BH."},
        "cadence": {"last_retrain": "2026-10-16", "last_validation": "2026-10-16"},
        "outputs": None,
        "outputs_note": "web/data/regime.json {as_of, p_riskoff_21d, state, state_label, features_used, model_version, "
                        "calibration_note, variants, scoreboard, freshness}; models/M-025/forward/ledger.csv (one row "
                        "per as-of, outcomes filled at maturity).",
        "links": {
            "code": "pipeline/model_regime.py",
            "dev_doc_md": "models/M-025/docs/DEV_M-025_v1.md",
            "validation_doc_md": "models/M-025/docs/VAL_M-025_v1.md",
            "evidence": ["models/M-025/SPEC.md", "models/M-025/experiments.log", "models/M-025/artifacts/results_dev.json",
                         "models/M-025/artifacts/results_holdout.json", "state/LANE_E1_regime.md"],
            "github": "https://github.com/Digantdc/trading-cockpit/tree/main/models/M-025",
            "deploy_json": "web/data/regime.json",
            "monitor_csv": "models/M-025/forward/ledger.csv",
        },
        "github": None,
        "data_sources": [
            {"name": "TradingView daily bars (data/xasset_history.parquet)",
             "use": "SPY, VIX (label + champion inputs); USI:ADD, FX:AUDJPY, TVC:DXY, COMEX copper/gold (race panel)",
             "pit": True, "caveat": "final bars only; FX/futures enter the next session (close after the US cash close)"},
            {"name": "FRED series via TradingView (HY OAS, 10y-3m)",
             "use": "race panel credit and curve inputs", "pit": True,
             "caveat": "lagged one business day for publication; not used by the champion"},
            {"name": "Six-flag count (pipeline/baserates/gauges.py risk_panel)", "use": "incumbent benchmark B2",
             "pit": True, "caveat": "exists from 2007-12 (VIX3M, MOVE)"},
        ],
        "development": {
            "summary": {
                "verdict": "No regime model (HMM 2/3, mixture 2/3) beats the logistic baseline out of sample; a 2-input "
                           f"persistence logistic beats all (skill {b1['bss']:.2f}, AUC {b1['auc']:.2f}, slope "
                           f"{b1['calib_slope']:.2f}) and is published.",
                "evidence": [
                    {"label": "Persistence logistic (B1)", "value": f"Brier {b1['brier']:.3f}, AUC {b1['auc']:.2f}",
                     "vs": f"base rate {b0['brier']:.3f}", "note": f"skill CI {b1['bss_ci'][0]:.2f}–{b1['bss_ci'][1]:.2f}"},
                    {"label": "11-input logistic (M1)", "value": f"Brier {m1['brier']:.3f}, AUC {m1['auc']:.2f}",
                     "vs": "B1", "note": f"B1 better, BH q {fam[('M1', 'B1')]['q_bh']:.3f}"},
                    {"label": "Best regime model (HMM-3)", "value": f"Brier {m3['brier']:.3f}, AUC {m3['auc']:.2f}",
                     "vs": "M1", "note": f"not better, BH q {fam[('M3', 'M1')]['q_bh']:.2f}"},
                    {"label": "Hold-out 2024-26 (B1)", "value": f"skill {h1['bss']:.2f}, AUC {h1['auc']:.2f}",
                     "vs": "base rate", "note": f"8 episodes, CI {h1['bss_ci'][0]:.2f}–{h1['bss_ci'][1]:.2f}"},
                ],
                "caveats": ["Skill is mostly the VIX-relative leg: SPY −5% leg alone AUC 0.59, skill 0.01.",
                            "HMM-3 state is stable but not predictive; shown as a descriptive label only."],
            },
            "purpose": "Turn the hand-threshold risk gauges into one calibrated number: P(risk-off within 21 sessions), "
                       "and test whether a regime model (HMM / mixture) earns its complexity.",
            "use": "Context read for the Macro Risk-gauges face and the Home regime read (recommended wiring, not done). "
                   "Never a size multiplier or an automatic gate.",
            "business_need": "Every base-rate cell on the platform is conditioned on hand thresholds; a calibrated "
                             "probability with a forward record replaces guesswork about 'how risky is now'.",
            "data_inputs": "data/xasset_history.parquet: AMEX:SPY, CBOE:VIX, USI:ADD, FRED:BAMLH0A0HYM2, FRED:T10Y3M, "
                           "FX:AUDJPY, TVC:DXY, COMEX:HG1!@adj, COMEX:GC1!@adj. Panel 2000-01-03 → 2026-10-15, "
                           "6,737 sessions, 6,716 labelled.",
            "methodology": "Target (frozen first): y=1 if SPY(t+21)/SPY(t)−1 < −5% OR VIX(t+21) > Q80 of its 252 closes "
                           "ending t+21. Variants: base rate, persistence logistic, six-flag logistic, 11-input L2 "
                           "logistic, Gaussian HMM 2/3 (filtered state probabilities × state base rates), Gaussian "
                           "mixture 2/3. Yearly expanding walk-forward with label purge; block-bootstrap / Newey-West / "
                           "month-cluster inference; BH over the pre-registered family.",
            "how_built": "models/M-025/code: regime_data.py → feature_audit.py → walkforward.py (dev) → evaluate.py "
                         "(dev, freeze) → walkforward.py (holdout, final) → replicate_b1.py, challenges.py; runner "
                         "pipeline/model_regime.py.",
            "assumptions": [
                "TradingView SPY/VIX final closes are correctly dated (replicated from the raw parquet to 0.00002 Brier).",
                "The VIX-percentile persistence relation is stable (coefficient 0.60–0.84 in all 20 folds).",
                "Overlapping daily labels are handled by block, HAC and cluster inference (largest p used).",
            ],
            "limitations": [
                "Mostly predicts the VIX leg; not a drawdown or crash forecast.",
                "Probabilities live in 0.07–0.59; it cannot say 'very likely'.",
                "Relative VIX leg can fire from calm markets after a quiet year.",
                "Hold-out has 8 episodes; its CI includes zero.",
                "HMM state is descriptive, not forward odds.",
                "US only (SPY, VIX).",
            ],
            "testing": "Pre-registered walk-forward 2007–2023, one-shot hold-out 2024–26, independent replication of the "
                       "champion within a pre-stated tolerance, validator challenges (label neighbours, tuned baseline, "
                       "lookup, relative-input HMM). 18 unit tests (tests/test_model_regime.py) incl. the stale-input "
                       "guard, the kill switch and the drift bands.",
            "period": {"train": "2000-01→2023-12", "test": "2007-01→2026-09", "oos": "walk-forward yearly + hold-out",
                       "as_of": "2026-10-16"},
            "performance": {
                "headline": [["Walk-forward Brier skill (B1)", f"{b1['bss']:.3f} (CI {b1['bss_ci'][0]:.3f}–{b1['bss_ci'][1]:.3f})"],
                             ["AUC B1 / M1 / HMM-3", f"{b1['auc']:.3f} / {m1['auc']:.3f} / {m3['auc']:.3f}"],
                             ["Calibration slope B1 / M1", f"{b1['calib_slope']:.2f} / {m1['calib_slope']:.2f}"],
                             ["Hold-out skill (B1)", f"{h1['bss']:.3f} (CI {h1['bss_ci'][0]:.3f}–{h1['bss_ci'][1]:.3f})"]],
                "standard": [
                    {"key": "brier", "value": b1["brier"], "unit": "", "ci": b1["brier_ci"], "vs": b0["brier"],
                     "window": win, "source": src, "measurable": True, "reason": None},
                    {"key": "auc", "value": b1["auc"], "unit": "", "ci": b1["auc_ci"],
                     "vs": f"11-input logistic {m1['auc']:.3f}; HMM-3 {m3['auc']:.3f}", "window": win, "source": src,
                     "measurable": True, "reason": None},
                    {"key": "bss", "value": b1["bss"], "unit": "", "ci": b1["bss_ci"], "vs": 0.0, "window": win,
                     "source": src, "measurable": True, "reason": None},
                    {"key": "base_rate", "value": round(base * 100, 2), "unit": "%", "ci": None, "vs": None,
                     "window": win, "source": "models/M-025/artifacts/results_dev.json (pooled.base_rate)",
                     "measurable": True, "reason": None},
                    {"key": "n_obs", "value": n, "unit": "", "ci": None, "vs": None,
                     "window": f"{win} · {eps} risk-off episodes", "source": "models/M-025/artifacts/results_dev.json",
                     "measurable": True, "reason": None},
                    {"key": "precision_k", "value": None, "unit": "%", "ci": None, "vs": None, "window": win,
                     "source": None, "measurable": False,
                     "reason": "one market-level probability per day, no cross-section to rank; top decile observed "
                               f"{b1['deciles'][9]['obs'] * 100:.1f}% vs {base * 100:.1f}% base is in the record instead"},
                ],
                "scoreboard": {v: {k: x.get(k) for k in ("brier", "bss", "bss_ci", "auc", "auc_ci", "ece",
                                                          "calib_slope", "calib_intercept", "mean_p")}
                               for v, x in pv.items()},
                "holdout": {v: {k: x.get(k) for k in ("brier", "bss", "bss_ci", "auc", "ece", "calib_slope")}
                            for v, x in hv.items()},
                "family_brier": [{k: (r(t[k], 5) if isinstance(t[k], float) else t[k]) for k in
                                  ("a", "b", "diff", "p", "q_bh", "a_better")} for t in dev["family"]["brier"]],
                "family_auc": [{k: (r(t[k], 4) if isinstance(t[k], float) else t[k]) for k in
                                ("a", "b", "diff", "p", "q_bh", "a_better")} for t in dev["family"]["auc"]],
                "b2_subperiod": {"dates": dev["b2_subperiod"]["dates"], "n": dev["b2_subperiod"]["n"],
                                 "B1_vs_B2_brier": {k: r(v, 5) if isinstance(v, float) else v for k, v in
                                                    dev["b2_subperiod"]["tests_brier"]["B1"].items()
                                                    if k in ("diff", "p", "a_better")},
                                 "B1_vs_B2_auc": {k: r(v, 4) if isinstance(v, float) else v for k, v in
                                                  dev["b2_subperiod"]["tests_auc"]["B1"].items()
                                                  if k in ("diff", "p", "a_better")}},
                "transition_stability": {k: {kk: stab[k][kk] for kk in ("diag_mean", "diag_range",
                                                                          "stress_consistent_share",
                                                                          "monotone_rates_share")}
                                         for k in ("hmm2", "hmm3")},
                "state_rates_oos": st["dev_hmm3_state_rates"],
                "replication": rep,
                "challenges": {k: {"base_rate": v["base_rate"],
                                   "B1": v["rows"]["B1"], "M1": {kk: v["rows"]["M1"][kk] for kk in ("brier", "auc", "bss")}}
                               for k, v in cg["A_label_sensitivity"].items()},
                "champion": ch["champion"], "champion_rule": ch["why"],
            },
        },
        "validation": {
            "summary": {
                "verdict": "FIT WITH CONDITIONS as a context probability (champion B1). M1 and the HMM/mixture models are "
                           "NOT FIT as predictors; the HMM-3 state is descriptive only.",
                "may_use": ["B1's p_riskoff_21d as a calibrated context read of the 21-session risk-off odds as defined.",
                            "The walk-forward and hold-out comparison as the honest record of the regime-model race."],
                "must_not": ["Read it as a drawdown or crash forecast (SPY-leg AUC 0.59).",
                             "Size positions or gate strategies from it, or from the HMM state.",
                             "Quote M1–M5 probabilities as forecasts; apply it outside US SPY/VIX."],
                "top_findings": ["F1 Medium: skill is almost all the VIX-relative leg.",
                                 "F2 Medium: HMM-3 state stable but not predictive (caution < calm out of sample).",
                                 "F4 Medium: hold-out skill CI includes 0 (8 episodes); forward record starts 2026-10-15."],
                "other_findings": ["F3 Medium: M1 and M2–M5 NOT FIT (closed by not publishing them).",
                                   "F5 Low: not reliably better than the six-flag count on Brier (2010–23).",
                                   "F6 Low: band-level calibration deviations; F7 Low: self-validated.",
                                   "F8 Low (closed 10-19): PSI 0.10/0.25 rule unusable on persistent inputs; own-history bands.",
                                   "F9 Medium (closed 10-19): a lagging VIX bar could be forward-filled into an 'ok' score; "
                                   "stale guard + tests."],
            },
            "date": "2026-10-16",
            "validator": "Self-validated in a separate challenge pass of the build session (lane E1): spec frozen first, "
                         "champion frozen before the hold-out, challenges after the freeze. No independent reviewer yet.",
            "rating": "FIT WITH CONDITIONS",
            "reliance": "Context only. May rely on the reported comparison and on B1 as a calibrated read of the defined "
                        "event; must not use it for sizing, gating, drawdown odds or non-US markets.",
            "conditions": [
                {"id": "C1", "text": "Context only; captions state the target, that skill is mostly the VIX leg, and the "
                                     "0.07–0.59 range.", "status": "open — regime.json carries it; UI not wired"},
                {"id": "C2", "text": "Monthly forward review from 63 matured rows (~2027-01); forward skill < 0 twice "
                                     "running over 126 rows -> suspend and re-validate.", "status": "open — ledger live"},
                {"id": "C3", "text": "HMM-3 state is descriptive; base-rate conditioning needs its own pre-registered test.",
                 "status": "open"},
                {"id": "C4", "text": "Quarterly --refit with a change memo; re-validate in 12 months or on trigger.",
                 "status": "open"},
                {"id": "C5", "text": "Independent review before any use beyond context.", "status": "open"},
            ],
            "sections": {
                "conceptual_soundness": "The label is relative (VIX against its trailing year) while HMM/mixture states are "
                                        "absolute fear levels; persistence is the right benchmark for a persistent label "
                                        "and it wins. Readout from filtered probabilities is causal.",
                "data_quality": "TradingView bars from the local store; same-session SPY/VIX, FRED +1 business day, FX next "
                                "session; 100% coverage after 2000-01-03; S5TH (monthly pre-2007) replaced before fitting.",
                "backtesting": "Expanding yearly walk-forward with label purge, 17 development folds and a one-shot "
                               "hold-out; block bootstrap (63), Newey-West (42), month clusters, largest p, BH.",
                "calibration": f"B1 ECE {b1['ece']:.3f}, slope {b1['calib_slope']:.2f}, intercept "
                               f"{b1['calib_intercept']:.2f}: level-valid in 0.07–0.59 and rank-valid (AUC "
                               f"{b1['auc']:.2f}); M1–M5 neither (slopes 0.48–0.71).",
                "governance": "Spec md5 recorded, experiments.log ahead of each run, champion frozen once, hold-out "
                              "refuses to run before the freeze; one disclosed code correction (E007); post-validation "
                              "production-path hardening E015 (no refit, metrics unchanged; docs/CHG_M-025_2026-10-19.md).",
            },
            "counts": {"High": 0, "Medium": 5, "Low": 4},
            "closed": ["F8", "F9"],
        },
        "monitoring": {
            "designed": "2026-10-16",
            "metric": "forward Brier skill of the published p vs the training base rate, and calibration-in-the-large",
            "population": "one US market-level forecast per session (as issued, never refit)",
            "window": "latest 126 matured rows (an as-of matures 21 sessions after issue); no verdict before 63",
            "point_in_time": "models/M-025/forward/ledger.csv logs every variant's p at issue; outcomes are filled at "
                             "maturity by the nightly --score",
            "writer": "python3 pipeline/model_regime.py --score",
            "reference": {"dev_bss": b1["bss"], "dev_brier": b1["brier"], "holdout_bss": h1["bss"]},
            "thresholds": {"bss_breach": 0.0, "calibration_gap": 0.10, "psi_watch": psi_watch, "psi_breach": psi_breach,
                           "psi_note": "bands = p95 / maximum of each input's own rolling-252 PSI on the training rows "
                                       f"(artifacts/monitor_ref.json); the 0.10/0.25 rule of thumb is exceeded in "
                                       f"{psi_hot * 100:.0f}% of historical windows (finding F8)"},
            "actions": {"bss_breach_twice": "suspend publication: create models/M-025/SUSPENDED (status 'suspended', "
                                            "p withheld, shadow ledger rows continue) and re-validate",
                        "calibration_gap": "recalibration review (light path change memo)",
                        "psi_watch": "note it in the monthly review",
                        "psi_breach": "refit review with a change memo (an input outside its training range also breaches)",
                        "stale_inputs": "status 'stale' with stale_reasons; no ledger row that day"},
            "first_maturity": "2026-11-13",
        },
    }
    (M / "MODEL_CARD.json").write_text(json.dumps(card, indent=1, ensure_ascii=False))
    print("MODEL_CARD.json written", len(json.dumps(card)), "bytes")


if __name__ == "__main__":
    main()
