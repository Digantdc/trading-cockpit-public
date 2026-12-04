"""Descriptive statistics and figures for the M-025 development / validation documents.

  python3 models/M-025/code/report_stats.py   -> artifacts/report_stats.json, docs/fig1..fig4 *.png

Reads only artifacts written by walkforward.py / evaluate.py (no refits, no new tests).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
ART = HERE.parent / "artifacts"
DOCS = HERE.parent / "docs"
sys.path.insert(0, str(HERE))
import metrics as MX  # noqa: E402


def state_rates(df, col, labels):
    out = []
    for s in sorted(df[col].dropna().unique()):
        g = df[df[col] == s]
        out.append({"state": labels[int(s)], "days": int(len(g)), "share": round(len(g) / len(df), 4),
                    "risk_off_rate": round(float(g.y.mean()), 4), "spy_leg": round(float(g.y_spy.mean()), 4),
                    "vix_leg": round(float(g.y_vix.mean()), 4), "episodes": MX.episodes(g.y.to_numpy())})
    return out


def main():
    dev = pd.read_parquet(ART / "oos_dev.parquet")
    ho = pd.read_parquet(ART / "oos_holdout.parquet")
    rd = json.loads((ART / "results_dev.json").read_text())
    rh = json.loads((ART / "results_holdout.json").read_text())
    d = dev[(dev.label == "y") & dev.y.notna()].sort_values("date")
    h = ho[(ho.label == "y") & ho.y.notna()].sort_values("date")
    L3 = ["calm", "caution", "stress"]
    L2 = ["calm", "stress"]
    st = {"dev_hmm3_state_rates": state_rates(d, "st_M3", L3), "dev_hmm2_state_rates": state_rates(d, "st_M2", L2),
          "holdout_hmm3_state_rates": state_rates(h, "st_M3", L3),
          "dev_gmm3_state_rates": state_rates(d, "st_M5", L3)}
    for key, col in (("hmm3", "pstress_M3"), ("hmm2", "pstress_M2")):
        f = d[col].to_numpy(float)
        st[f"{key}_confidence"] = {"share_stress_prob_0_or_1": round(float(np.mean((f < 0.01) | (f > 0.99))), 4)}
    # B1 bands (deciles are in results); a 3-band view for the docs
    bands = [(0, 0.15), (0.15, 0.25), (0.25, 0.35), (0.35, 0.5), (0.5, 1.01)]
    rows = []
    for a, b in bands:
        g = d[(d.p_B1 >= a) & (d.p_B1 < b)]
        if len(g):
            lo, hi = MX.wilson(g.y.sum(), len(g))
            rows.append({"band": f"{a:.2f}-{min(b, 1):.2f}", "days": int(len(g)), "mean_p": round(float(g.p_B1.mean()), 4),
                         "observed": round(float(g.y.mean()), 4), "wilson_lo": round(lo, 4), "wilson_hi": round(hi, 4)})
    st["dev_B1_bands"] = rows
    st["dev_B1_p_range"] = [round(float(d.p_B1.min()), 4), round(float(d.p_B1.quantile(0.5)), 4),
                            round(float(d.p_B1.max()), 4)]
    # coefficient path of the champion (B1) across folds
    coefs = {}
    for fp in sorted((ART / "folds").glob("*.json")):
        j = json.loads(fp.read_text())
        b1 = j["labels"]["y"]["B1"]
        coefs[fp.stem] = {"vix_pct1y": round(b1["coef"][0], 4), "spy_ret21": round(b1["coef"][1], 4),
                          "intercept": round(b1["intercept"], 4)}
    st["B1_coef_by_fold"] = coefs
    st["sample"] = {"dev_n": int(len(d)), "dev_episodes": MX.episodes(d.y.to_numpy()),
                    "dev_nonoverlap_windows": int(len(d) // 21),
                    "holdout_n": int(len(h)), "holdout_episodes": MX.episodes(h.y.to_numpy())}
    (ART / "report_stats.json").write_text(json.dumps(st, indent=1))
    figures(d, h, rd, rh)
    print(json.dumps({k: v for k, v in st.items() if k != "B1_coef_by_fold"}, indent=1)[:4000])


def figures(d, h, rd, rh):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    DOCS.mkdir(exist_ok=True)
    col = {"B1": "#1f77b4", "M1": "#d62728", "M3": "#2ca02c", "B2": "#9467bd"}
    # 1 reliability
    fig, ax = plt.subplots(figsize=(6.4, 5.2))
    ax.plot([0, 1], [0, 1], ls="--", c="grey", lw=1)
    for v in ("B1", "M1", "M3"):
        rel = rd["pooled"]["variants"][v]["reliability"]
        xs = [r["p_mean"] for r in rel if r["n"] >= 30]
        ys = [r["obs"] for r in rel if r["n"] >= 30]
        ax.plot(xs, ys, marker="o", c=col[v], label=f"{v} (ECE {rd['pooled']['variants'][v]['ece']:.3f}, "
                                                    f"slope {rd['pooled']['variants'][v]['calib_slope']:.2f})")
    ax.set_xlabel("predicted P(risk-off within 21 sessions)")
    ax.set_ylabel("observed risk-off rate")
    ax.set_xlim(0, 0.8)
    ax.set_ylim(0, 0.8)
    ax.set_title(f"Reliability, walk-forward 2007-2023\n(n={rd['pooled']['n']:,} sessions; 0.1-wide bins with n>=30)", fontsize=10)
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(DOCS / "fig1_reliability.png", dpi=110)
    plt.close(fig)
    # 2 timeline
    allp = pd.concat([d.assign(part="dev"), h.assign(part="holdout")])
    fig, ax = plt.subplots(figsize=(11, 4))
    yy = allp.set_index("date").y
    ax.fill_between(yy.index, 0, yy.values, step="post", color="#f4b6b6", alpha=0.6, lw=0,
                    label="label = risk-off (realised 21 sessions later)")
    ax.plot(allp.date, allp.p_B1, c=col["B1"], lw=0.9, label="B1 persistence logistic (published)")
    ax.plot(allp.date, allp.p_M3, c=col["M3"], lw=0.7, alpha=0.8, label="M3 HMM-3 readout")
    ax.axvline(pd.Timestamp("2024-01-01"), c="k", lw=0.8, ls=":")
    ax.text(pd.Timestamp("2024-02-01"), 0.92, "hold-out", fontsize=8)
    ax.set_ylim(0, 1)
    ax.set_ylabel("P(risk-off, 21 sessions)")
    ax.set_title("Out-of-sample probabilities (each year scored by a model fitted only on earlier data)")
    ax.legend(fontsize=8, loc="upper left")
    fig.tight_layout()
    fig.savefig(DOCS / "fig2_timeline.png", dpi=110)
    plt.close(fig)
    # 3 transition stability
    s = rd["stability"]
    fig, axs = plt.subplots(1, 2, figsize=(10, 3.6), sharey=True)
    for ax, key, names in ((axs[0], "hmm2", ["calm", "stress"]), (axs[1], "hmm3", ["calm", "caution", "stress"])):
        dg = np.array(s[key]["diag_by_fold"])
        for i, nm in enumerate(names):
            ax.plot(s[key]["years"], dg[:, i], marker=".", label=f"{nm} (range {s[key]['diag_range'][i]:.4f})")
        ax.set_title(f"{key.upper()} stay-probability by fold (17 yearly refits)")
        ax.set_xlabel("first test year of the fold")
        ax.legend(fontsize=8)
    axs[0].set_ylabel("P(stay in state next session)")
    fig.tight_layout()
    fig.savefig(DOCS / "fig3_transition_stability.png", dpi=110)
    plt.close(fig)
    # 4 BSS by year
    py = pd.DataFrame(rd["per_year"] + rh["per_year"])
    fig, ax = plt.subplots(figsize=(11, 3.8))
    w = 0.27
    x = np.arange(len(py))
    for k, v in enumerate(("B1", "M1", "M3")):
        bss = 1 - py[f"brier_{v}"] / py["brier_B0"]
        ax.bar(x + (k - 1) * w, bss, w, color=col[v], label=v)
    ax.axhline(0, c="k", lw=0.8)
    ax.set_xticks(x)
    ax.set_xticklabels([f"{int(a)}\n{int(e)} ep" for a, e in zip(py.year, py.episodes)], fontsize=7)
    ax.set_ylabel("Brier skill vs base rate")
    ax.set_title("Brier skill by test year (2024+ = hold-out); 'ep' = risk-off episodes in the year")
    ax.legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(DOCS / "fig4_bss_by_year.png", dpi=110)
    plt.close(fig)


if __name__ == "__main__":
    main()
