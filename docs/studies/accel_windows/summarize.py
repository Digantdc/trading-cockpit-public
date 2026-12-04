"""Aggregate accel_study rows into a compact scorecard (stdout)."""
import sys, glob, warnings
warnings.filterwarnings('ignore')
import numpy as np, pandas as pd
from scipy import stats

OUT = sys.argv[1]
df = pd.concat([pd.read_parquet(f) for f in glob.glob(f"{OUT}/rows_*.parquet")])
df["period"] = np.where(df.date < "2023-01-01", "disc", "hold")
df["wk"] = df.date.dt.to_period("W")


def nw_t(x, lag):
    x = np.asarray(x, float); x = x[np.isfinite(x)]
    n = len(x)
    if n < 10:
        return np.nan
    e = x - x.mean(); s = e @ e / n
    for l in range(1, lag + 1):
        s += 2 * (1 - l / (lag + 1)) * (e[l:] @ e[:-l]) / n
    return x.mean() / np.sqrt(s / n)


def score(g, h):
    lag = 1 if h == 5 else 2
    ic = g.ic.values
    t = nw_t(ic, lag)
    return pd.Series({
        "IC": np.nanmean(ic), "t": t, "hit": np.nanmean(ic > 0) * 100,
        "Q5-Q1%": np.nanmean(g.q5q1), "t_q": nw_t(g.q5q1.values, lag),
        "Top-ex%": np.nanmean(g.topex),
        "LeadIC": np.nanmean(g.lead_ic), "t_lead": nw_t(g.lead_ic.values, lag),
        "Lead+/-%": np.nanmean(g.lead_sp), "t_lsp": nw_t(g.lead_sp.values, lag),
        "autoc": np.nanmean(g.autoc), "corr_cur": np.nanmean(g.corr_cur),
        "dates": g.ic.notna().sum()})


def pooled(d):
    # ex-US: average region stats within each week, then time-series stats
    num = ["ic", "q5q1", "topex", "lead_ic", "lead_sp", "autoc", "corr_cur"]
    return d.groupby(["sig", "h", "period", "wk"])[num].mean().reset_index()


blocks = {
    "US liquid ($10M+/day)": df[(df.region == "US") & (df["sub"] == "us10m")],
    "US $50M gate (dashboard default)": df[(df.region == "US") & (df["sub"] == "us50m")],
    "ex-US pooled (17 mkts, top-40% turnover)": pooled(df[(df.region != "US") & (df["sub"] == "liq40")]),
}
pd.set_option("display.width", 250); pd.set_option("display.max_rows", 400)
fmt = {"IC": "{:+.4f}", "t": "{:+.1f}", "hit": "{:.0f}", "Q5-Q1%": "{:+.2f}", "t_q": "{:+.1f}",
       "Top-ex%": "{:+.2f}", "LeadIC": "{:+.4f}", "t_lead": "{:+.1f}", "Lead+/-%": "{:+.2f}",
       "t_lsp": "{:+.1f}", "autoc": "{:.2f}", "corr_cur": "{:+.2f}", "dates": "{:.0f}"}
want = sys.argv[2].split(",") if len(sys.argv) > 2 else ["disc", "hold", "all"]
only = sys.argv[3] if len(sys.argv) > 3 else ""
hs = [int(x) for x in sys.argv[4].split(",")] if len(sys.argv) > 4 else [5, 10]
ac = df[(df["sub"] == "liq40") & (df.h == 5)].groupby("sig").autoc.mean()
print("week-to-week rank stability (liq40, all mkts):", ac.round(2).sort_values().to_dict())
for name, d in blocks.items():
    if only and only not in name: continue
    if len(d) == 0: continue
    for h in hs:
        for per in want:
            dd = d[d.h == h] if per == "all" else d[(d.h == h) & (d.period == per)]
            tab = dd.groupby("sig").apply(lambda g: score(g, h))
            # BH over the accel family (OV_/NO_) on the IC t-stat, two-sided
            fam = np.isfinite(tab["t"]).values  # BH across every variant tested
            p = 2 * stats.norm.sf(np.abs(tab.loc[fam, "t"]))
            tab["BH"] = ""
            if fam.sum():
                rej = stats.false_discovery_control(p) < 0.05
                tab.loc[fam, "BH"] = np.where(rej, "*", "")
            tab = tab.sort_values("IC", ascending=False)
            out = tab.drop(columns=["autoc"]).copy()
            for c, f in fmt.items():
                if c not in out: continue
                out[c] = out[c].map(lambda v, f=f: "" if pd.isna(v) else f.format(v))
            print(f"\n=== {name} | h={h}d | {per} ===")
            print(out.to_string())
