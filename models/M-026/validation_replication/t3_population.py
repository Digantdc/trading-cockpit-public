"""T3 - population filters (in_pop) recomputed from raw bars for 200 random panel rows (seed 11; 100 in_pop True + 100 False)."""
import sys, json
sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
from common import *

START = int(dn(pd.Timestamp("2016-10-03")))


def derive(rows, bars, spy):
    """rows: DataFrame(symbol, reaction_date). returns DataFrame of recomputed fields + in_pop."""
    g = {s: (x["dn"].values, x["close"].values, x["volume"].values) for s, x in bars.groupby("symbol")}
    out = []
    for s, Rt in zip(rows["symbol"].values, rows["reaction_date"].values):
        R = int(dn(Rt)); i = int(np.searchsorted(spy, R))
        assert spy[i] == R
        P = int(spy[i - 1])
        d, c, v = g[s]
        jR = np.searchsorted(d, R); jP = np.searchsorted(d, P)
        hasR = jR < len(d) and d[jR] == R; hasP = jP < len(d) and d[jP] == P
        if not (hasR and hasP):
            out.append(dict(bars_ok=False)); continue
        ret = c[jR] / c[jP] - 1
        volR = v[jR]; priceP = c[jP]
        # (a) 63 own-bar window ending at T-1
        lo = max(0, jP - 62)
        dv = c[lo:jP + 1] * v[lo:jP + 1]
        fin = np.isfinite(dv)
        adv_a = float(np.median(dv[fin])) if fin.any() else np.nan
        nfin_a = int(fin.sum())
        # (b) 63 SPY-session window ending at T-1 (missing bars = NaN)
        sess = spy[max(0, i - 1 - 62): i]  # i-1 is T-1 -> slice end i exclusive
        dvb = []
        for sd in sess:
            k = np.searchsorted(d, sd)
            dvb.append(c[k] * v[k] if k < len(d) and d[k] == sd else np.nan)
        dvb = np.array(dvb); finb = np.isfinite(dvb)
        adv_b = float(np.median(dvb[finb])) if finb.any() else np.nan
        nfin_b = int(finb.sum())
        cond = dict(c_ret=abs(ret) < 1.5, c_vol=volR > 0, c_price=priceP >= 5, c_adv=(nfin_a >= 40) and (adv_a >= 2e6), c_start=R >= START)
        cond_b = (nfin_b >= 40) and (adv_b >= 2e6)
        out.append(dict(bars_ok=True, ret=ret, vol_R=volR, price=priceP, adv63=adv_a, nfin=nfin_a, adv63_sess=adv_b, nfin_sess=nfin_b, **cond,
                        in_pop_mine=all(cond.values()), in_pop_sessvariant=(cond["c_ret"] and cond["c_vol"] and cond["c_price"] and cond_b and cond["c_start"])))
    return pd.DataFrame(out, index=rows.index)


if __name__ == "__main__":
    panel = load_panel()
    rng = np.random.RandomState(11)
    iT = np.where(panel["in_pop"].values)[0]; iF = np.where(~panel["in_pop"].values)[0]
    pick = np.concatenate([rng.choice(iT, 100, replace=False), rng.choice(iF, 100, replace=False)])
    S = panel.iloc[pick].copy()
    spy = spy_dates()
    bars = read_bars(S["symbol"].unique())
    M = derive(S, bars, spy)
    D = S[["symbol", "reaction_date", "in_pop", "ret", "vol_R", "price", "adv63"]].join(M, rsuffix="_mine")
    assert D["bars_ok"].all()
    agree = (D["in_pop"].values == D["in_pop_mine"].values)
    print("sample:", len(D), "in_pop True:", int(D["in_pop"].sum()), "False:", int((~D["in_pop"]).sum()))
    print("agreement:", int(agree.sum()), "/", len(D), f"= {agree.mean() * 100:.2f}%")
    print("sess-window variant agreement:", int((D["in_pop"].values == D["in_pop_sessvariant"].values).sum()), "/", len(D))
    F = D[~D["in_pop"]]
    print("failed condition counts among in_pop False rows (mine):", {c: int((~F[c]).sum()) for c in ["c_ret", "c_vol", "c_price", "c_adv", "c_start"]})
    print("rows failing ONLY one condition:", {c: int(((~F[c]) & F[[k for k in ["c_ret", "c_vol", "c_price", "c_adv", "c_start"] if k != c]].all(axis=1)).sum()) for c in ["c_ret", "c_vol", "c_price", "c_adv", "c_start"]})
    for f, m in [("ret", "ret_mine"), ("vol_R", "vol_R_mine"), ("price", "price_mine"), ("adv63", "adv63_mine")]:
        a, b = D[f].values, D[m].values
        both = np.isfinite(a) & np.isfinite(b)
        print(f"{f}: compared {int(both.sum())}, max abs diff {np.max(np.abs(a[both] - b[both])):.3g}, max rel diff {np.max(np.abs(a[both] - b[both]) / np.maximum(np.abs(a[both]), 1e-12)):.3g}, NaN-pattern mismatches {int((np.isfinite(a) != np.isfinite(b)).sum())}")
    # distance to the adv threshold for rows near the line
    near = D[(D["adv63_mine"] / 2e6 - 1).abs() < 0.05]
    print("rows within 5% of the 2e6 ADV threshold:", len(near))
    bad = D[~agree]
    print("disagreements:\n", bad[["symbol", "reaction_date", "in_pop", "in_pop_mine", "ret", "price", "adv63", "adv63_mine", "nfin"]].to_string() if len(bad) else "none")
    D.to_csv(f"{OUT}/t3_rows.csv", index=False)
    json.dump(dict(n=len(D), agree=int(agree.sum()), rate=float(agree.mean()), passed=bool(agree.all())), open(f"{OUT}/t3_result.json", "w"), indent=1)
    print("T3", "PASS" if agree.all() else "FAIL")
