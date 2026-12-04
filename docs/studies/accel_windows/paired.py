"""Paired test: IC(variant) - IC(current OV_1m_6m), per date, NW t. Plus stability."""
import sys, glob, warnings
warnings.filterwarnings("ignore")
import numpy as np, pandas as pd
sys.argv += [] ; OUT = sys.argv[1]; SIGS = sys.argv[2].split(",")
df = pd.concat([pd.read_parquet(f) for f in glob.glob(f"{OUT}/rows_*.parquet")])
df["period"] = np.where(df.date < "2023-01-01", "disc", "hold")
df["wk"] = df.date.dt.to_period("W")


def nw_t(x, lag):
    x = np.asarray(x, float); x = x[np.isfinite(x)]; n = len(x)
    e = x - x.mean(); s = e @ e / n
    for l in range(1, lag + 1):
        s += 2 * (1 - l / (lag + 1)) * (e[l:] @ e[:-l]) / n
    return x.mean() / np.sqrt(s / n)


us = df[(df.region == "US") & (df["sub"] == "us10m")]
ex = df[(df.region != "US") & (df["sub"] == "liq40")].groupby(
    ["sig", "h", "period", "wk"])[["ic", "q5q1"]].mean().reset_index().rename(columns={"wk": "date"})
stab = df[(df["sub"] == "liq40") & (df.h == 5)].groupby("sig").autoc.mean()
rows = []
for blk, d in (("US", us), ("exUS", ex)):
    for h in (5, 10):
        for per in ("disc", "hold"):
            x = d[(d.h == h) & (d.period == per)].pivot_table(index="date", columns="sig", values="ic")
            q = d[(d.h == h) & (d.period == per)].pivot_table(index="date", columns="sig", values="q5q1")
            for s in SIGS:
                if s not in x:
                    continue
                dif = (x[s] - x["OV_1m_6m"]).values
                rows.append((blk, h, per, s, x[s].mean(), dif.mean(), nw_t(dif, h // 5),
                             q[s].mean(), stab.get(s, np.nan)))
r = pd.DataFrame(rows, columns=["blk", "h", "per", "sig", "IC", "dIC_vs_cur", "t_d", "Q5-Q1%", "stab"])
pd.set_option("display.width", 200)
print(r.pivot_table(index="sig", columns=["blk", "h", "per"], values="IC").round(4).to_string())
print()
print(r.pivot_table(index="sig", columns=["blk", "h", "per"], values="t_d").round(1).to_string())
print()
print(r.pivot_table(index="sig", columns=["blk", "h", "per"], values="Q5-Q1%").round(2).to_string())
print("\nstability (week-to-week rank corr):", stab.reindex(SIGS).round(2).to_dict())
