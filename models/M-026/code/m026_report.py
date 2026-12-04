"""Render artifacts/results.json as markdown tables -> artifacts/results_tables.md (every number in DEVELOPMENT.md /
VALIDATION.md is copied from this file, which is regenerated from the logged run).  python3 m026_report.py"""
from __future__ import annotations

import json

from m026_common import ART, RESULTS


def f(x, nd=3):
    if x is None:
        return "—"
    if isinstance(x, bool):
        return "yes" if x else "no"
    if isinstance(x, (int,)):
        return f"{x:,}"
    try:
        return f"{float(x):.{nd}f}"
    except (TypeError, ValueError):
        return str(x)


def pct(x, nd=1):
    return "—" if x is None else f"{100 * float(x):+.{nd}f}%"


def render(res):
    out = []
    d = res["decision"]
    out += ["## Decision (SPEC rule)", "", "| item | value |", "|---|---|"]
    out += [f"| {k} | {f(v)} |" for k, v in d.items()]
    s = res["selection"]
    out += ["", f"Stage-A selection window {s['window'][0]}..{s['window'][1]} (n={s['n']:,}): mean pinball3 "
            + ", ".join(f"{k} {v:.4f}" for k, v in s["pinball3"].items()) + f" -> champion **{s['champion']}**", ""]
    out += ["## Registered comparisons (BH family, q=0.05)", "",
            "| window | target | model | baseline | metric | n | weeks | loss model | loss base | rel. improvement "
            "[95% CI] | p | p (BH) | beats |", "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for t in res["tests"]:
        ci = t["rel_ci95"]
        out.append(f"| {t['window']} | {t['target']} | {t['model']} | {t['baseline']} | {t['metric']} | {t['n']:,} | "
                   f"{t['G_weeks']} | {f(t['loss_model'])} | {f(t['loss_base'])} | {pct(t['rel_improvement'])} "
                   f"[{pct(ci[0])}, {pct(ci[1])}] | {f(t['p'], 4)} | {f(t['p_bh'], 4)} | {'**yes**' if t['beats'] else 'no'} |")
    out += ["", "## Unregistered sensitivities (not in the BH family)", "",
            "| window | model | baseline | metric | n | loss model | loss base | rel [95% CI] | p |",
            "|---|---|---|---|---|---|---|---|---|"]
    for t in res["extra"]:
        ci = t["rel_ci95"]
        out.append(f"| {t['window']} | {t['model']} | {t['baseline']} | {t['metric']} | {t['n']:,} | {f(t['loss_model'])} "
                   f"| {f(t['loss_base'])} | {pct(t['rel_improvement'])} [{pct(ci[0])}, {pct(ci[1])}] | {f(t['p'], 4)} |")
    ib = res["iv_benchmarks_common_sample"]
    out += ["", f"## IV era 2025+: every forecast on one common sample (n={ib.get('_n_common', 0):,})", "",
            "| forecast | MAE (pp) | pinball3 | cover [q25,q75] |", "|---|---|---|---|"]
    for k, v in ib.items():
        if k.startswith("_"):
            continue
        out.append(f"| {k} | {f(v.get('MAE'))} | {f(v.get('pinball3'))} | {f(v.get('cover_q25_q75'))} |")
    out += ["", "## Per year (rows where the champion, B2 and B3 all exist)", ""]
    py = res["per_year"]
    if py:
        keys = [k for k in next(iter(py.values())).keys() if k != "n"]
        out += ["| year | n | " + " | ".join(keys) + " |", "|---|---|" + "---|" * len(keys)]
        for y, v in py.items():
            out.append(f"| {y} | {v['n']:,} | " + " | ".join(f(v[k]) for k in keys) + " |")
    b = res["bands"]
    for key in ("headline_by_year", "iv_era", "crush_iv_era"):
        out += ["", f"## Band calibration: {key}", "", "| forecast | n | cover [q25,q75] (target 0.50) | share above q50 "
                "(target 0.50) | mean y / mean q50 | by year: cover |", "|---|---|---|---|---|---|"]
        for nm, v in b.get(key, {}).items():
            by = "; ".join(f"{k}: {f(x['cover'], 2)} (n={x['n']:,})" for k, x in sorted(v.get("by", {}).items()))
            out.append(f"| {nm} | {v['n']:,} | {f(v['cover_q25_q75'])} | {f(v['share_above_q50'])} | "
                       f"{f(v['mean_y_over_mean_q50'])} | {by} |")
    for key in ("headline_champion_by_pred_quintile", "headline_champion_by_sector", "headline_champion_by_session"):
        if key in b:
            out += ["", f"### {key}", "", "| group | n | cover | above q50 |", "|---|---|---|---|"]
            for k, v in sorted(b[key].items()):
                out.append(f"| {k} | {v['n']:,} | {f(v['cover'])} | {f(v['above_q50'])} |")
    out += ["", "## Segments, headline window: champion MAE vs B2 / B3", "",
            "| segment | group | n | MAE champion | rel vs B2 | rel vs B3 |", "|---|---|---|---|---|---|"]
    for col, g in res["segments"].items():
        for k, v in g.items():
            out.append(f"| {col} | {k} | {v['n']:,} | {f(v['MAE_champion'])} | {pct(v['rel_vs_B2'])} | "
                       f"{pct(v['rel_vs_B3'])} |")
    out += ["", "## Decision-economics proxy: model / IV-excess implied (IV era 2025+)", "",
            "| model | n | weeks | Spearman IC [95% CI] | mean (B1x - y) low / mid / high tercile | low - high [95% CI] |",
            "|---|---|---|---|---|---|"]
    for m, v in res["ratio_skill"].items():
        if "spearman_ic" not in v:
            out.append(f"| {m} | {v.get('n')} | — | — | — | — |")
            continue
        t = v["mean_B1x_minus_y_by_tercile_low_mid_high"]
        out.append(f"| {m} | {v['n']:,} | {v['G_weeks']} | {f(v['spearman_ic'])} [{f(v['ic_ci95'][0])}, "
                   f"{f(v['ic_ci95'][1])}] | {f(t[0], 2)} / {f(t[1], 2)} / {f(t[2], 2)} | {f(v['spread_low_minus_high'], 2)} "
                   f"[{f(v['spread_ci95'][0], 2)}, {f(v['spread_ci95'][1], 2)}] |")
    out += ["", "## Crush (IV era 2025+): point MAE of the ratio", "", "| forecast | n | MAE | median forecast | median actual |",
            "|---|---|---|---|---|"]
    for k, v in res["crush_mae"].items():
        out.append(f"| {k} | {v['n']:,} | {f(v['MAE'], 4)} | {f(v['median_pred'])} | {f(v['median_actual'])} |")
    c = res["controls"]
    out += ["", "## Controls", "", "| fold cutoff | n train | train pinball3 (A3) | test pinball3 (A3) |", "|---|---|---|---|"]
    for r in c["train_vs_test"]:
        out.append(f"| {r['cutoff']} | {r['n_train']:,} | {f(r['train_pinball3_A3'], 4)} | {f(r['test_pinball3_A3'], 4)} |")
    sc = c["shuffle_control_2024Q1"]
    out += ["", f"Label-shuffle control, 2024Q1 (n={sc['n']:,}): A3 trained on shuffled labels pinball3 "
            f"{sc['pinball3_shuffled_A3']:.4f}; B3 {sc['pinball3_B3']:.4f}; real A3 {sc['pinball3_real_A3']:.4f}", ""]
    imp = res["importance"]
    out += ["## Feature importance", "", "| feature | OOS (fit < 2025-10-01, next 12m) | saved fit, last 12m (in-sample) |",
            "|---|---|---|"]
    ins = {r["feature"]: r for r in imp["saved_fit_on_last_12m_in_sample"]}
    for r in imp["oos_fit_before_2025-10-01_on_next_12m"]:
        q = ins.get(r["feature"], {})
        out.append(f"| {r['feature']} | {r['mean']:.4f} ± {r['sd']:.4f} | {q.get('mean', float('nan')):.4f} |")
    out += ["", "### A1 OLS standardised coefficients (log |move|, full-sample fit)", "", "| term | coef | coef x sd |",
            "|---|---|---|"]
    for r in imp["ols_A1_standardised_coef"][:20]:
        out.append(f"| {r['term']} | {r['coef']:.4f} | {r['coef_x_sd']:.4f} |")
    t = res["tuning"]
    out += ["", f"## Tuning (once; train < {t['train_end']}, validate {t['val'][0]}..{t['val'][1]}, n_train "
            f"{t['n_train']:,}, n_val {t['n_val']:,}, {t['n_trials']} trials)", "", "| # | config | val pinball3 |",
            "|---|---|---|"]
    for r in t["trials"]:
        out.append(f"| {r['i']} | {r['cfg']} | {r['val_pinball3']:.4f} |")
    out += ["", f"chosen: {t['chosen']}", ""]
    m = res["meta"]
    fs = res["final_fit"]
    out += ["## Provenance", "", f"- SPEC md5 frozen {m['spec_md5_frozen']} / now {m['spec_md5_now']}",
            f"- panel snapshot {json.dumps(m['panel']['snapshot'])}",
            f"- final fit {fs['fitted_at']}, code md5 {fs['code_md5']}, sklearn {fs['sklearn']}, seed {fs['seed']}, "
            f"rows {fs['n_rows']:,}, IV rows {fs['n_iv_rows']:,}, train through {fs['train_through']}",
            f"- runtime {m['runtime_s']} s, BH family size {m['n_tests_bh_family']}", ""]
    return "\n".join(out)


def main():
    res = json.loads(RESULTS.read_text())
    txt = "# M-026 results tables (generated from artifacts/results.json by code/m026_report.py)\n\n" + render(res)
    (ART / "results_tables.md").write_text(txt)
    print(f"wrote {ART / 'results_tables.md'} ({len(txt):,} chars)")


if __name__ == "__main__":
    main()
